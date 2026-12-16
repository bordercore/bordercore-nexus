"""Document history and conditional edits, tested against a disposable database."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import Mock, patch

import pytest
from rest_framework.test import APIClient

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.management import CommandError, call_command
from django.db import (IntegrityError, close_old_connections, connection,
                       transaction)
from django.urls import reverse

from blob.document_revisions import (RevisionConflict, document_edit,
                                     record_initial_revision,
                                     restore_document_revision,
                                     update_document)
from blob.models import Blob, BlobRevision
from tag.models import Tag

pytestmark = pytest.mark.django_db


@pytest.fixture
def author():
    return User.objects.create_user(username="revision-author")


@pytest.fixture
def document(author):
    blob = Blob.objects.create(user=author, content="original", name="Title", is_note=True)
    blob.tags.add(Tag.objects.create(user=author, name="initial"))
    return blob


@pytest.fixture(autouse=True)
def no_external_work(monkeypatch):
    monkeypatch.setattr(Blob, "index_blob", Mock())
    monkeypatch.setattr("blob.views.generate_note_thumbnail", Mock())


def edit(blob, author, changes, revision=1):
    return update_document(blob, expected_revision=revision, changes=changes,
                           author=author, client="test", summary="Test edit")


def test_baseline_and_partial_update_preserve_metadata(document, author):
    updated = edit(document, author, {"content": "AI edit"})
    assert updated.revision == 2
    assert updated.name == "Title"
    assert list(updated.tags.values_list("name", flat=True)) == ["initial"]
    baseline, latest = list(updated.revisions.order_by("revision"))
    assert baseline.snapshot["content"] == "original"
    assert baseline.snapshot["content_format"] == "markdown"
    assert baseline.author is None
    assert latest.snapshot["content"] == "AI edit"
    assert latest.author == author
    assert latest.client == "test"
    assert latest.summary == "Test edit"


def test_stale_edit_cannot_overwrite_content_or_create_tags(document, author):
    edit(document, author, {"content": "AI edit"})
    with pytest.raises(RevisionConflict) as exc:
        edit(document, author, {"content": "stale Emacs", "tags": ["unwanted"]})
    assert exc.value.current_revision == 2
    document.refresh_from_db()
    assert document.content == "AI edit"
    assert not Tag.objects.filter(name="unwanted").exists()
    assert document.revisions.count() == 2


@pytest.mark.parametrize("data", [None, {"cover_version": "new-cover", "other": "retained"}])
def test_pdf_cover_page_cannot_overwrite_newer_document(
    document, author, data, django_capture_on_commit_callbacks,
):
    stale = Blob.objects.get(pk=document.pk)
    updated = edit(document, author, {"content": "* AI edit", "content_format": "org", "name": "New title"})
    Blob.objects.filter(pk=document.pk).update(data=data, file="new-file.pdf")
    with patch("blob.services.invoke_create_thumbnail") as thumbnail, \
            patch.object(Blob, "save", side_effect=AssertionError("Must not save a stale document")), \
            django_capture_on_commit_callbacks(execute=True):
        stale.update_page_number(3)
        thumbnail.assert_not_called()
    document.refresh_from_db()
    assert (document.content, document.content_format, document.name) == ("* AI edit", "org", "New title")
    assert document.revision == updated.revision == 2
    assert document.modified == updated.modified
    assert document.revisions.count() == 2
    assert document.revisions.get(revision=2).snapshot["content"] == document.content
    assert document.data == {**(data or {}), "pdf_page_number": 3}
    assert thumbnail.call_args.args[1:] == (str(document.uuid), "new-file.pdf", 3)
    thumbnail.assert_called_once()


def test_pdf_cover_page_rollback_does_not_schedule_thumbnail(document, django_capture_on_commit_callbacks):
    with patch("blob.services.invoke_create_thumbnail") as thumbnail, \
            django_capture_on_commit_callbacks(execute=True), pytest.raises(RuntimeError):
        with transaction.atomic():
            document.update_page_number(3)
            raise RuntimeError("Roll back cover change")
    document.refresh_from_db()
    assert not document.data or "pdf_page_number" not in document.data
    assert document.revision == 1
    assert not document.revisions.exists()
    thumbnail.assert_not_called()


def test_tags_and_format_are_snapshotted_together(document, author):
    updated = edit(document, author, {"tags": ["new", "new"], "content_format": "org", "content": "* Heading"})
    snapshot = updated.revisions.get(revision=2).snapshot
    assert snapshot["tags"] == ["new"]
    assert snapshot["content_format"] == "org"
    assert snapshot["content"] == "* Heading"


def test_tag_only_edit_updates_revision_and_modified(document, author):
    previous_modified = document.modified
    updated = edit(document, author, {"tags": []})
    assert updated.revision == 2
    assert updated.modified > previous_modified
    assert updated.revisions.get(revision=2).snapshot["tags"] == []


def test_noop_and_derived_updates_do_not_advance_revision(document, author):
    updated = edit(document, author, {"content": "original", "tags": ["initial"]})
    assert updated.revision == 1
    with document_edit(updated, expected_revision=1, author=author, client="test") as current:
        current.data = {"cover_version": "derived"}
        current.save(update_fields=["data"])
    assert updated.revision == 1
    assert updated.revisions.count() == 1
    Blob.index_blob.assert_not_called()


def test_snapshot_failure_rolls_back_source_tags_revision_and_baseline(document, author):
    from blob import document_revisions
    original_record = document_revisions._record

    def fail_second(blob, *args):
        if blob.revision == 2:
            raise RuntimeError("snapshot failed")
        return original_record(blob, *args)

    with patch.object(document_revisions, "_record", side_effect=fail_second):
        with pytest.raises(RuntimeError, match="snapshot failed"):
            edit(document, author, {"content": "changed", "tags": ["new"]})
    document.refresh_from_db()
    assert document.content == "original"
    assert document.revision == 1
    assert list(document.tags.values_list("name", flat=True)) == ["initial"]
    assert not document.revisions.exists()
    assert not Tag.objects.filter(name="new").exists()
    Blob.index_blob.assert_not_called()


def test_indexing_waits_for_outer_commit(document, author, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True) as callbacks:
        with transaction.atomic():
            edit(document, author, {"content": "changed"})
            Blob.index_blob.assert_not_called()
        Blob.index_blob.assert_not_called()
    assert len(callbacks) == 1
    Blob.index_blob.assert_called_once_with(file_changed=False, new_blob=False)


def test_outer_rollback_discards_history_and_indexing(document, author, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True) as callbacks:
        with pytest.raises(RuntimeError):
            with transaction.atomic():
                edit(document, author, {"content": "changed"})
                raise RuntimeError("abort outer transaction")
    document.refresh_from_db()
    assert document.content == "original"
    assert document.revision == 1
    assert not document.revisions.exists()
    assert callbacks == []


def test_restore_appends_revision_and_preserves_derived_state(document, author):
    updated = edit(document, author, {"content": "changed", "tags": ["new"]})
    Blob.objects.filter(pk=document.pk).update(data={"cover_version": "keep"})
    restored = restore_document_revision(updated, revision=1, expected_revision=2, author=author, client="test")
    assert restored.revision == 3
    assert restored.content == "original"
    assert restored.data == {"cover_version": "keep"}
    assert restored.revisions.get(revision=2).snapshot["content"] == "changed"
    assert restored.revisions.get(revision=3).summary == "Restore revision 1"
    with pytest.raises(RevisionConflict):
        restore_document_revision(restored, revision=2, expected_revision=2, author=author, client="test")


def test_restore_cannot_take_snapshot_from_another_blob(document, author):
    edit(document, author, {"content": "changed"})
    other = Blob.objects.create(user=author)
    with pytest.raises(BlobRevision.DoesNotExist):
        restore_document_revision(other, revision=2, expected_revision=1, author=author, client="test")


def test_revision_snapshots_cannot_be_changed_or_deleted(document, author):
    edit(document, author, {"content": "changed"})
    historical = document.revisions.get(revision=1)
    historical.snapshot["content"] = "tampered"
    with pytest.raises(ValidationError):
        historical.save()
    with pytest.raises(ValidationError):
        document.revisions.filter(revision=1).update(snapshot={})
    with pytest.raises(ValidationError):
        historical.delete()
    with pytest.raises(ValidationError):
        document.revisions.all().delete()
    historical.refresh_from_db()
    assert historical.snapshot["content"] == "original"


def test_duplicate_revision_fails_database_constraint(document, author):
    record_initial_revision(document, author=author, client="test")
    with pytest.raises(IntegrityError), transaction.atomic():
        BlobRevision.objects.create(blob=document, revision=1, snapshot={})


def test_deleting_parent_blob_removes_its_history(document, author):
    edit(document, author, {"content": "changed"})
    blob_id = document.pk
    document.delete()
    assert not BlobRevision.objects.filter(blob_id=blob_id).exists()


def test_clone_preserves_format_and_starts_its_own_history(document, author):
    current = edit(document, author, {"content_format": "org", "content": "* Heading"})
    clone = current.clone(include_collections=False)
    assert clone.content_format == "org"
    assert clone.revision == 1
    assert clone.revisions.get().snapshot["content"] == "* Heading"
    assert clone.revisions.get().snapshot["tags"] == ["initial"]


def test_admin_edit_records_one_revision_including_tags(document, author, client):
    author.is_staff = True
    author.is_superuser = True
    author.save(update_fields=["is_staff", "is_superuser"])
    client.force_login(author)
    tag = Tag.objects.create(user=author, name="admin-tag")
    response = client.post(reverse("admin:blob_blob_change", args=[document.pk]), {
        "expected_revision": 1, "content": "admin edit", "name": "Title", "tags": [tag.pk],
        "importance": 1, "is_note": "on", "is_indexed": "on", "user": author.pk, "_save": "Save",
    })
    assert response.status_code == 302, response.context["adminform"].form.errors
    latest = document.revisions.get(revision=2)
    assert latest.snapshot["content"] == "admin edit"
    assert latest.snapshot["tags"] == ["admin-tag"]
    assert latest.author == author
    assert latest.client == "django-admin"


def test_revision_cannot_be_manually_changed_inside_service(document, author):
    with pytest.raises(ValidationError):
        with document_edit(document, expected_revision=1, author=author, client="test") as current:
            current.revision = 99
            current.save(update_fields=["revision"])
    document.refresh_from_db()
    assert document.revision == 1
    assert not document.revisions.exists()


@pytest.mark.parametrize("revision", [None, 0, -1, True, "1"])
def test_invalid_revision_is_rejected(document, author, revision):
    with pytest.raises(ValidationError):
        edit(document, author, {"content": "changed"}, revision=revision)
    assert not document.revisions.exists()


@pytest.mark.parametrize("changes", [{"revision": 9}, {"content_format": "html"}, {"tags": "bad"}])
def test_invalid_changes_roll_back(document, author, changes):
    with pytest.raises(ValidationError):
        edit(document, author, changes)
    assert not document.revisions.exists()


def test_rest_create_and_patch_track_author_and_tags(author):
    api = APIClient()
    api.force_authenticate(author)
    response = api.post(reverse("blob-list"), {
        "content": "created", "is_note": True, "tags": ["created-tag"],
    }, format="json")
    assert response.status_code == 201, response.data
    blob = Blob.objects.get(uuid=response.data["uuid"])
    assert response.data["revision"] == 1
    assert blob.revisions.get().snapshot["tags"] == ["created-tag"]
    response = api.patch(reverse("blob-detail", kwargs={"uuid": blob.uuid}), {"expected_revision": 1, "content": "updated"}, format="json")
    assert response.status_code == 200, response.data
    assert response.data["revision"] == 2
    assert blob.revisions.get(revision=2).author == author


def test_sha_lookup_update_also_tracks_revisions(document, author):
    Blob.objects.filter(pk=document.pk).update(sha1sum="a" * 40)
    api = APIClient()
    api.force_authenticate(author)
    response = api.patch(reverse("sha1sum-detail", kwargs={"sha1sum": "a" * 40}), {"expected_revision": 1, "content": "sha edit"}, format="json")
    assert response.status_code == 200, response.data
    assert response.data["revision"] == 2
    assert document.revisions.get(revision=2).client == "rest-api-sha1"


def test_rest_preserves_owner_access_control(document):
    other = User.objects.create_user(username="other-revision-user")
    api = APIClient()
    api.force_authenticate(other)
    response = api.patch(reverse("blob-detail", kwargs={"uuid": document.uuid}), {"content": "wrong"}, format="json")
    assert response.status_code == 404
    assert not document.revisions.exists()


def test_browser_form_records_source_and_tags(document, author, client):
    client.force_login(author)
    response = client.post(reverse("blob:update", kwargs={"uuid": document.uuid}), {
        "expected_revision": 1, "content": "browser edit", "name": "Title", "tags": "browser-tag", "is_note": "on",
    })
    assert response.status_code == 200, response.content
    snapshot = document.revisions.get(revision=2)
    assert snapshot.snapshot["content"] == "browser edit"
    assert snapshot.snapshot["tags"] == ["browser-tag"]
    assert snapshot.author == author


@pytest.mark.django_db(transaction=True)
def test_concurrent_editors_have_exactly_one_winner(document, author):
    if connection.vendor != "postgresql":
        pytest.skip("Requires PostgreSQL row locks")
    barrier = Barrier(2)

    def save(text):
        close_old_connections()
        try:
            local = Blob.objects.get(pk=document.pk)
            actor = User.objects.get(pk=author.pk)
            barrier.wait(timeout=10)
            try:
                return edit(local, actor, {"content": text}).revision
            except RevisionConflict:
                return "conflict"
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(save, ["Emacs", "AI"]))
    assert results.count(2) == 1
    assert results.count("conflict") == 1
    document.refresh_from_db()
    assert document.revision == 2
    assert document.content in ["Emacs", "AI"]
    assert document.revisions.count() == 2


@pytest.mark.parametrize("lookup", ["blob-detail", "sha1sum-detail"])
@pytest.mark.parametrize("token", [None, True, 1.5, "1.0", -1])
def test_api_rejects_missing_or_invalid_editor_token(document, author, lookup, token):
    document.sha1sum = "b" * 40
    document.save(update_fields=["sha1sum"])
    api = APIClient()
    api.force_authenticate(author)
    kwargs = {"uuid": document.uuid} if lookup == "blob-detail" else {"sha1sum": document.sha1sum}
    response = api.patch(reverse(lookup, kwargs=kwargs), {
        "content": "stale", "expected_revision": token,
    }, format="json")
    assert response.status_code == 400
    document.refresh_from_db()
    assert document.content == "original"
    assert not document.revisions.exists()


@pytest.mark.parametrize("method", ["patch", "put"])
def test_api_stale_and_filtered_writes_cannot_bypass_token(document, author, method):
    api = APIClient()
    api.force_authenticate(author)
    edit(document, author, {"content": "AI change"})
    url = reverse("blob-detail", kwargs={"uuid": document.uuid}) + "?fields=name"
    response = getattr(api, method)(url, {"expected_revision": 1, "content": "stale", "tags": ["unwanted"]}, format="json")
    assert response.status_code == 409
    assert response.data["revision"] == 2
    document.refresh_from_db()
    assert document.content == "AI change"
    assert not Tag.objects.filter(name="unwanted").exists()
    missing = getattr(api, method)(url, {"content": "legacy upload"}, format="json")
    assert missing.status_code == 400


def test_browser_conflict_precedes_tag_creation_or_file_writes(document, author, client):
    client.force_login(author)
    edit(document, author, {"content": "AI change"})
    url = reverse("blob:update", kwargs={"uuid": document.uuid})
    with patch.object(Blob, "rename_file") as rename:
        response = client.post(url, {"expected_revision": 1, "content": "stale", "tags": "orphan", "filename": "changed.txt"})
    assert response.status_code == 409
    rename.assert_not_called()
    assert not Tag.objects.filter(name="orphan").exists()
    assert client.post(url, {"content": "old uploader", "tags": "orphan"}).status_code == 400


def test_inline_rename_requires_opening_revision(document, author):
    api = APIClient()
    api.force_authenticate(author)
    url = reverse("blob:rename", kwargs={"uuid": document.uuid})
    assert api.post(url, {"name": "new"}).status_code == 400
    assert api.post(url, {"expected_revision": 1, "name": "new"}).data["revision"] == 2
    assert api.post(url, {"expected_revision": 1, "name": "stale"}).status_code == 409


def test_history_and_restore_are_scoped_and_conditional(document, author):
    api = APIClient()
    api.force_authenticate(author)
    edit(document, author, {"content": "changed"})
    root = reverse("blob-detail", kwargs={"uuid": document.uuid}) + "revisions/"
    response = api.get(root)
    assert response.status_code == 200
    rows = response.data["results"] if isinstance(response.data, dict) else response.data
    assert [row["revision"] for row in rows] == [2, 1]
    assert all("snapshot" not in row for row in rows)
    assert api.get(root + "1/").data["snapshot"]["content"] == "original"
    assert api.post(root + "1/restore/", {}, format="json").status_code == 400
    assert api.post(root + "1/restore/", {"expected_revision": 1}, format="json").status_code == 409
    restored = api.post(root + "1/restore/", {"expected_revision": 2}, format="json")
    assert restored.status_code == 200, restored.data
    assert restored.data["revision"] == 3
    assert restored.data["content"] == "original"
    assert document.revisions.get(revision=2).snapshot["content"] == "changed"
    api.force_authenticate(User.objects.create_user(username="history-intruder"))
    assert api.get(root).status_code == 404
    assert api.get(root + "1/").status_code == 404
    assert api.post(root + "1/restore/", {"expected_revision": 3}, format="json").status_code == 404


def test_stale_admin_form_preserves_input_and_remote_source(document, author, client):
    author.is_staff = author.is_superuser = True
    author.save(update_fields=["is_staff", "is_superuser"])
    client.force_login(author)
    edit(document, author, {"content": "AI change"})
    response = client.post(reverse("admin:blob_blob_change", args=[document.pk]), {
        "expected_revision": 1, "content": "admin draft", "name": "Title", "importance": 1,
    })
    assert response.status_code == 200
    form = response.context["adminform"].form
    assert form.errors
    assert form["content"].value() == "admin draft"
    document.refresh_from_db()
    assert document.content == "AI change"


def test_global_tag_rename_and_bulk_delete_revision_every_document(document, author):
    other = Blob.objects.create(user=author, content="other")
    tag = document.tags.get()
    other.tags.add(tag)
    tag.name = "renamed"
    tag.save(revision_author=author)
    for blob in (document, other):
        blob.refresh_from_db()
        assert blob.revision == 2
        assert blob.revisions.get(revision=1).snapshot["tags"] == ["initial"]
        assert blob.revisions.get(revision=2).snapshot["tags"] == ["renamed"]
        assert blob.revisions.get(revision=2).author == author
        with pytest.raises(RevisionConflict):
            edit(blob, author, {"content": "stale"})
    Tag.objects.filter(pk=tag.pk).delete()
    for blob in (document, other):
        blob.refresh_from_db()
        assert blob.revision == 3
        assert blob.revisions.get(revision=3).snapshot["tags"] == []


def test_tag_identity_bulk_update_is_rejected(document):
    with pytest.raises(ValidationError):
        document.tags.all().update(name="bypass")


@pytest.mark.parametrize("dry_run", [False, True])
def test_tag_migration_tracks_all_documents_and_rolls_back_dry_run(document, author, dry_run):
    other = Blob.objects.create(user=author, content="second")
    source = document.tags.get()
    other.tags.add(source)
    Tag.objects.create(user=author, name="target")
    options = dict(tag_source="initial", tag_target="target", username=author.username, dry_run=dry_run)
    if dry_run:
        with pytest.raises(CommandError, match="Dry run"):
            call_command("migrate-tag", **options)
    else:
        call_command("migrate-tag", **options)
    for blob in (document, other):
        blob.refresh_from_db()
        assert blob.revision == (1 if dry_run else 2)
        assert list(blob.tags.values_list("name", flat=True)) == (["initial"] if dry_run else ["target"])
        assert blob.revisions.count() == (0 if dry_run else 2)


def test_global_tag_failure_rolls_back_all_document_histories(document, author):
    other = Blob.objects.create(user=author)
    tag = document.tags.get()
    other.tags.add(tag)
    with patch("blob.document_revisions._record", side_effect=RuntimeError("history unavailable")):
        tag.name = "failed"
        with pytest.raises(RuntimeError):
            tag.save(revision_author=author)
    tag.refresh_from_db()
    assert tag.name == "initial"
    assert not BlobRevision.objects.exists()


def test_tag_api_rename_and_delete_attribute_document_history(document, author):
    api = APIClient()
    api.force_authenticate(author)
    tag = document.tags.get()
    url = reverse("tag-detail", kwargs={"pk": tag.pk})
    response = api.patch(url, {"name": "api-renamed"}, format="json")
    assert response.status_code == 200, response.data
    assert document.revisions.get(revision=2).author == author
    assert api.delete(url).status_code == 204
    assert document.revisions.get(revision=3).author == author


@pytest.mark.django_db(transaction=True)
def test_tag_rename_and_document_edit_serialize_consistently(document, author):
    if connection.vendor != "postgresql":
        pytest.skip("Requires PostgreSQL locks")
    barrier = Barrier(2)
    tag_id = document.tags.get().pk

    def run(rename):
        close_old_connections()
        try:
            actor = User.objects.get(pk=author.pk)
            local = Blob.objects.get(pk=document.pk)
            barrier.wait(timeout=10)
            if rename:
                tag = Tag.objects.get(pk=tag_id)
                tag.name = "concurrent-tag"
                tag.save(revision_author=actor)
            else:
                try:
                    edit(local, actor, {"content": "concurrent source"})
                except RevisionConflict:
                    pass
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(run, [True, False]))
    document.refresh_from_db()
    latest = document.revisions.get(revision=document.revision).snapshot
    assert latest["tags"] == ["concurrent-tag"]
    assert latest["content"] == document.content
    assert document.revisions.count() == document.revision


def test_title_search_for_emacs_is_owner_scoped_and_supports_field_filtering(document, author):
    document.name = "Org deployment notes"
    document.save(update_fields=["name"])
    Blob.objects.create(user=author, name="Unrelated title")
    other = User.objects.create_user(username="other-search-owner")
    Blob.objects.create(user=other, name="Private Org deployment notes")
    api = APIClient()
    api.force_authenticate(author)
    response = api.get(reverse("blob-list"), {"search": "deployment", "fields": "uuid,name", "limit": 50})
    assert response.status_code == 200
    assert response.data["count"] == 1
    assert response.data["results"] == [{"uuid": str(document.uuid), "name": "Org deployment notes"}]
