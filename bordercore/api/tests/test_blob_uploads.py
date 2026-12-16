"""Multipart blob creation, with S3 mocked and no real uploaded documents."""

import hashlib
from unittest.mock import Mock

import pytest
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from django.conf import settings
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from api.serializers import BlobSha1sumSerializer
from blob.models import Blob
from tag.models import Tag

pytestmark = pytest.mark.django_db

FILE_BYTES = b"%PDF-1.4\nSynthetic upload test bytes\n%%EOF\n"


@pytest.fixture
def upload_client(s3_bucket, monkeypatch):
    user = User.objects.create_user(username="upload-owner")
    client = APIClient()
    token = Token.objects.create(user=user)
    client.credentials(HTTP_AUTHORIZATION=f"Token {token.key}")
    monkeypatch.setattr(Blob, "index_blob", Mock())
    return user, client


def upload(client, **fields):
    return client.post(reverse("blob-list"), {
        "file": SimpleUploadedFile("manual.pdf", FILE_BYTES, "application/pdf"),
        **fields,
    }, format="multipart")


def test_upload_stores_bytes_and_records_metadata(
    upload_client, s3_resource, django_capture_on_commit_callbacks,
):
    user, client = upload_client
    with django_capture_on_commit_callbacks(execute=True):
        response = upload(client, name="Camera manual", note="Official manual",
                          tags=["manuals", "webcams"], sha1sum="untrusted-checksum")
    assert response.status_code == 201, response.data
    blob = Blob.objects.get(uuid=response.data["uuid"])
    assert blob.user == user
    assert not blob.is_note
    assert blob.name == "Camera manual"
    assert blob.note == "Official manual"
    assert response.data["file"] == "manual.pdf"
    assert blob.sha1sum == hashlib.sha1(FILE_BYTES).hexdigest()
    stored = s3_resource.Object(settings.AWS_STORAGE_BUCKET_NAME, blob.s3_key)
    assert stored.get()["Body"].read() == FILE_BYTES
    assert stored.metadata["file-modified"] == str(int(blob.created.timestamp()))
    assert stored.content_type == "application/pdf"
    assert sorted(response.data["tags"]) == ["manuals", "webcams"]
    assert response.data["revision"] == 1
    assert blob.revisions.get(revision=1).snapshot["name"] == "Camera manual"
    Blob.index_blob.assert_called_once()
    detail = client.get(reverse("blob-detail", kwargs={"uuid": blob.uuid}))
    assert detail.status_code == 200
    assert detail.data["file"] == "manual.pdf"


def test_duplicate_rejected_before_storage_or_tags(upload_client, monkeypatch):
    user, client = upload_client
    assert upload(client).status_code == 201
    save = Mock(side_effect=AssertionError("Duplicate must not reach storage"))
    monkeypatch.setattr(Blob._meta.get_field("file").storage, "save", save)
    response = upload(client, tags=["unwanted"])
    assert response.status_code == 400
    assert "already exists" in str(response.data["file"])
    assert Blob.objects.filter(user=user).count() == 1
    assert not Tag.objects.filter(name="unwanted").exists()
    save.assert_not_called()


def test_other_owner_can_upload_same_bytes(upload_client):
    user, client = upload_client
    original = upload(client)
    other = User.objects.create_user(username="other-upload-owner")
    client.force_authenticate(other)
    response = upload(client)
    assert response.status_code == 201, response.data
    assert response.data["uuid"] != original.data["uuid"]
    assert Blob.objects.get(uuid=response.data["uuid"]).user == other
    detail = client.get(reverse("blob-detail", kwargs={"uuid": original.data["uuid"]}))
    assert detail.status_code == 404


@pytest.mark.parametrize("filename,data,extra,error", [
    ("empty.pdf", b"", {}, "file"),
    ("cover.jpg", FILE_BYTES, {}, "file"),
    ("cover-large.jpg", FILE_BYTES, {}, "file"),
    ("cover-small.jpg", FILE_BYTES, {}, "file"),
    ("manual.pdf", FILE_BYTES, {"is_note": True}, "is_note"),
])
def test_invalid_upload_has_no_side_effects(upload_client, monkeypatch, filename, data, extra, error):
    _, client = upload_client
    save = Mock(side_effect=AssertionError("Invalid input must not reach storage"))
    monkeypatch.setattr(Blob._meta.get_field("file").storage, "save", save)
    response = upload(client, file=SimpleUploadedFile(filename, data), tags=["unwanted"], **extra)
    assert response.status_code == 400
    assert error in response.data
    assert not Blob.objects.exists()
    assert not Tag.objects.filter(name="unwanted").exists()
    save.assert_not_called()


@pytest.mark.parametrize("method", ["patch", "put"])
def test_file_replacement_is_rejected(upload_client, monkeypatch, method):
    _, client = upload_client
    created = upload(client)
    blob = Blob.objects.get(uuid=created.data["uuid"])
    save = Mock(side_effect=AssertionError("Replacement must not reach storage"))
    monkeypatch.setattr(Blob._meta.get_field("file").storage, "save", save)
    response = getattr(client, method)(reverse("blob-detail", kwargs={"uuid": blob.uuid}), {
        "file": SimpleUploadedFile("replacement.pdf", b"different bytes"),
        "expected_revision": blob.revision,
        "name": "Unwanted change",
    }, format="multipart")
    assert response.status_code == 400
    assert "only supported when creating" in str(response.data["file"])
    blob.refresh_from_db()
    assert blob.file.name == "manual.pdf"
    assert blob.name != "Unwanted change"
    assert blob.revision == 1
    save.assert_not_called()


def test_upload_requires_authentication(upload_client):
    _, client = upload_client
    client.credentials()
    response = upload(client)
    assert response.status_code in (401, 403)
    assert not Blob.objects.exists()


def test_json_file_path_cannot_upload_server_file(upload_client):
    _, client = upload_client
    response = client.post(reverse("blob-list"), {"file": "/etc/passwd"}, format="json")
    assert response.status_code == 400
    assert "file" in response.data
    assert not Blob.objects.exists()


def test_metadata_edits_still_require_current_revision(upload_client):
    _, client = upload_client
    created = upload(client)
    url = reverse("blob-detail", kwargs={"uuid": created.data["uuid"]})
    assert client.patch(url, {"name": "No revision"}, format="json").status_code == 400
    updated = client.patch(url, {"name": "Updated", "expected_revision": 1}, format="multipart")
    assert updated.status_code == 200, updated.data
    assert updated.data["revision"] == 2
    assert updated.data["file"] == "manual.pdf"
    assert client.patch(url, {"name": "Stale", "expected_revision": 1}, format="json").status_code == 409


def test_json_note_creation_remains_supported(upload_client):
    user, client = upload_client
    response = client.post(reverse("blob-list"), {
        "name": "Note", "is_note": True, "content": "  body\n", "tags": ["notes"],
    }, format="json")
    assert response.status_code == 201, response.data
    blob = Blob.objects.get(uuid=response.data["uuid"])
    assert blob.user == user
    assert blob.is_note
    assert not blob.file
    assert blob.content == "  body\n"
    assert response.data["file"] == BlobSha1sumSerializer(blob).data["file"]
