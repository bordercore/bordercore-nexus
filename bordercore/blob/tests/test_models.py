import datetime
import io
import uuid
from datetime import timedelta
from pathlib import Path
from urllib.parse import quote_plus, urlparse

import boto3
import pytest
from faker import Factory as FakerFactory
from PIL import Image

from django.core.cache import cache
from django.test import override_settings

pytestmark = [pytest.mark.django_db]

from django.conf import settings
from django.db import IntegrityError
from django.db.models import F

from blob.models import Blob, BlobToObject, RecentlyViewedBlob
from blob.services import add_related_object
from blob.tests.factories import BlobFactory
from collection.models import Collection
from drill.tests.factories import QuestionFactory
from lib.exceptions import (NodeNotFoundError, ObjectAlreadyRelatedError,
                            RelatedObjectNotFoundError,
                            UnsupportedNodeTypeError)
from node.tests.factories import NodeFactory

faker = FakerFactory.create()


def test_node_unique_constraints(authenticated_client):
    """Test that duplicate BlobToObject entries raise IntegrityError."""

    user, _ = authenticated_client()

    node = BlobFactory.create(user=user)
    blob = BlobFactory.create(user=user)

    BlobToObject.objects.create(node=node, blob=blob)

    assert BlobToObject.objects.filter(node=node, blob=blob).exists()

    # Adding the same blob to the same node should violate a unique constraint
    with pytest.raises(IntegrityError):
        BlobToObject.objects.create(node=node, blob=blob)


def test_get_s3_key(blob_image_factory, blob_text_factory):
    """Test S3 key generation for blobs with and without files."""
    s3_key = Blob.get_s3_key(blob_image_factory[0].uuid, blob_image_factory[0].file)
    assert s3_key == f"blobs/{blob_image_factory[0].uuid}/{blob_image_factory[0].file}"

    assert blob_image_factory[0].s3_key == f"blobs/{blob_image_factory[0].uuid}/{blob_image_factory[0].file}"

    assert blob_text_factory[0].s3_key is None


def test_get_doctype(blob_image_factory, blob_note, blob_text_factory):
    """Test doctype classification for image, note, and document blobs."""

    assert blob_image_factory[0].doctype == "image"
    assert blob_note[0].doctype == "note"
    assert blob_text_factory[0].doctype == "document"


def test_get_edition_string(blob_image_factory):
    """Test edition string extraction from blob names."""

    blob_image_factory[0].name = "Introduction to Electrodynamics 4E"
    assert blob_image_factory[0].edition_string == "Fourth Edition"

    blob_image_factory[0].name = "Name"
    assert blob_image_factory[0].edition_string == ""


def test_doctype(blob_image_factory, blob_text_factory):
    """Test doctype changes based on file extension."""

    blob_image_factory[0].file = "foo.jpg"
    assert blob_image_factory[0].doctype == "image"

    blob_image_factory[0].file = "foo.pdf"
    assert blob_text_factory[0].doctype == "document"


def test_get_metadata(blob_image_factory):
    """Test metadata retrieval including URL extraction."""

    metadata, urls = blob_image_factory[0].get_metadata()

    # "Author" is guaranteed unique by the fixture, unlike the randomly
    # named MetaData entries whose 5-char names occasionally collide.
    author = blob_image_factory[0].metadata.filter(name="Author").first()
    assert metadata["Author"] == author.value

    url = blob_image_factory[0].metadata.filter(name="Url").first()
    assert urls[0]["url"] == url.value
    assert urls[0]["domain"] == urlparse(url.value).netloc


def test_has_been_modified(authenticated_client, blob_image_factory):
    """Test has_been_modified detects changes after save."""

    user, _ = authenticated_client()

    blob = BlobFactory.create(user=user)
    assert blob.has_been_modified is False

    blob.name = faker.text(max_nb_chars=10)
    blob.save()
    Blob.objects.filter(pk=blob.pk).update(created=F('created') - timedelta(seconds=2))
    blob.refresh_from_db()
    assert blob.has_been_modified is True


def test_related_blobs(authenticated_client):
    """Test related objects retrieval and reverse lookup."""

    user, _ = authenticated_client()

    blob_1 = BlobFactory.create(user=user)
    blob_2 = BlobFactory.create(user=user)

    BlobToObject.objects.create(node=blob_1, blob=blob_2)

    related_blobs = Blob.related_objects("blob", "BlobToObject", blob_1)
    assert len(related_blobs) == 1
    assert related_blobs[0]["uuid"] == blob_2.uuid

    related_blobs = BlobToObject.objects.filter(blob=blob_2)
    assert len(related_blobs) == 1
    assert related_blobs[0].node.uuid == blob_1.uuid


def test_get_content_type():
    """Test MIME type to human-readable content type mapping."""
    assert Blob.get_content_type("application/octet-stream") == "Binary"
    assert Blob.get_content_type("text/css") == ""


def test_get_parent_dir(blob_image_factory):
    """Test parent directory path generation."""
    parent_dir = blob_image_factory[0].parent_dir
    assert parent_dir == f"blobs/{blob_image_factory[0].uuid}"


def test_get_url(blob_image_factory):
    """Test URL generation for blob file access."""
    url = blob_image_factory[0].url
    assert url == f"{blob_image_factory[0].uuid}/{quote_plus(str(blob_image_factory[0].file))}"


def test_get_name(blob_image_factory):
    """Test name formatting with edition strings and filename fallback."""

    blob_image_factory[0].name = "Vaporwave Wallpaper 2E"
    assert blob_image_factory[0].get_name() == "Vaporwave Wallpaper 2E"
    assert blob_image_factory[0].get_name(remove_edition_string=True) == "Vaporwave Wallpaper"

    blob_image_factory[0].name = ""
    assert blob_image_factory[0].get_name(use_filename_if_present=True) == blob_image_factory[0].file
    assert blob_image_factory[0].get_name() == "No name"


def test_get_tags(blob_image_factory):
    """Test comma-separated tag string generation."""
    assert blob_image_factory[0].tags_string == "django, linux, video"


def test_add_related_object(authenticated_client):
    """Test adding related objects with error handling for duplicates and missing items."""

    user, _ = authenticated_client()

    question = QuestionFactory.create(user=user)
    blob = BlobFactory.create(user=user)

    response = add_related_object("drill", question.uuid, blob.uuid, user)
    assert response == {"status": "OK"}

    with pytest.raises(NodeNotFoundError, match="Node not found"):
        add_related_object("drill", uuid.uuid4(), blob.uuid, user)

    with pytest.raises(RelatedObjectNotFoundError, match="Related object not found"):
        add_related_object("drill", question.uuid, uuid.uuid4(), user)

    with pytest.raises(ObjectAlreadyRelatedError, match="That object is already related"):
        add_related_object("drill", question.uuid, blob.uuid, user)

    with pytest.raises(UnsupportedNodeTypeError, match="Unsupported node_type: invalid"):
        add_related_object("invalid", question.uuid, blob.uuid, user)


def test_get_nodes(authenticated_client, monkeypatch):
    """Test that get_nodes returns nodes referencing a blob."""

    def mock(*args, **kwargs):
        pass

    user, _ = authenticated_client()

    monkeypatch.setattr(Blob, "index_blob", mock)
    node = NodeFactory.create(user=user)
    blob = node.add_note()

    node_list = blob.get_nodes()
    assert len(node_list) == 1
    assert node in blob.get_nodes()


def test_is_pinned_note(blob_note):
    """Test is_pinned_note returns False for non-pinned notes."""
    assert blob_note[0].is_pinned_note is False


def test_get_collections(collection, blob_pdf_factory):
    """Test collections property returns associated collections."""
    assert len(blob_pdf_factory[0].collections) == 2
    assert "To Display" in [x["name"] for x in blob_pdf_factory[0].collections]


def test_get_linked_blobs(blob_pdf_factory):
    """Test collections property returns empty list for unlinked blobs."""
    assert len(blob_pdf_factory[0].collections) == 0


def test_get_date(blob_image_factory):
    """Test parsed_date returns formatted date string."""
    assert blob_image_factory[0].parsed_date == datetime.datetime.strptime(blob_image_factory[0].date, '%Y-%m-%d').strftime('%B %d, %Y')


def test_is_ingestible_file(blob_image_factory):
    """Test file ingestibility check by extension."""
    assert Blob.is_ingestible_file("file.png") is False
    assert Blob.is_ingestible_file("file.pdf") is True


def test_duration_humanized():
    """Test duration formatting from seconds to human-readable time."""
    assert Blob.get_duration_humanized(8.356) == "0:08"
    assert Blob.get_duration_humanized(18.356) == "0:18"
    assert Blob.get_duration_humanized(218.356) == "3:38"
    assert Blob.get_duration_humanized(918.356) == "15:18"
    assert Blob.get_duration_humanized(6918.356) == "1:55:18"


def test_clone(temp_blob_directory, monkeypatch_blob, blob_pdf_factory, collection):
    """Test cloning preserves metadata, tags, and collection memberships."""

    cloned_blob = blob_pdf_factory[0].clone()
    assert cloned_blob.date == blob_pdf_factory[0].date
    assert cloned_blob.tags.all().count() == blob_pdf_factory[0].tags.all().count()
    assert cloned_blob.metadata.all().count() == blob_pdf_factory[0].metadata.all().count()

    for metadata in blob_pdf_factory[0].metadata.all():
        assert metadata.name in [x.name for x in cloned_blob.metadata.all()]

    for tag in blob_pdf_factory[0].tags.all():
        assert tag in cloned_blob.tags.all()

    for c in Collection.objects.filter(collectionobject__blob__uuid=blob_pdf_factory[0].uuid):
        assert cloned_blob in [x.blob for x in c.collectionobject_set.all()]


@pytest.mark.parametrize("dimensions, thumbnail_dimensions", [
    ((1920, 1080), (640, 360)),
    ((1080, 1920), (360, 640)),
    ((320, 180), (320, 180)),
])
def test_blob_update_cover_image(blob_pdf_factory, s3_resource, s3_bucket, dimensions, thumbnail_dimensions):
    """Test cover image upload creates both large and small variants in S3."""

    source = io.BytesIO()
    Image.new("RGB", dimensions, "blue").save(source, "JPEG")
    image = source.getvalue()

    blob = blob_pdf_factory[0]
    blob.data = {"pdf_page_number": 4}
    Blob.objects.filter(pk=blob.pk).update(data=blob.data)
    old_url = blob.get_cover_url()
    cache_keys = [f"recent_blobs_{blob.user_id}_10", f"recently_viewed_{blob.user_id}"]
    for key in cache_keys:
        cache.set(key, [{"cover_url": old_url}])
    blob_pdf_factory[0].update_cover_image(image)
    blob.refresh_from_db()
    assert blob.data["pdf_page_number"] == 4
    assert blob.data["cover_version"]
    assert blob.get_cover_url() != old_url
    assert blob.get_cover_url().endswith(f"?v={blob.data['cover_version']}")
    assert blob.get_cover_url(size="small").endswith(f"?v={blob.data['cover_version']}")
    for key in cache_keys:
        assert cache.get(key) is None

    previous_version = blob.data["cover_version"]
    blob.update_cover_image(image)
    blob.refresh_from_db()
    assert blob.data["cover_version"] != previous_version

    s3 = boto3.resource("s3")
    bucket = s3.Bucket(settings.AWS_STORAGE_BUCKET_NAME)

    objects = [
        x.key
        for x in list(bucket.objects.filter(Prefix=f"blobs/{blob_pdf_factory[0].uuid}/"))
    ]

    # There should be 3 objects. The original blob plus the two cover images
    assert len(objects) == 3
    assert f"blobs/{blob_pdf_factory[0].uuid}/cover.jpg" in objects
    assert f"blobs/{blob_pdf_factory[0].uuid}/cover-large.jpg" in objects
    small = bucket.Object(f"blobs/{blob.uuid}/cover.jpg").get()
    assert Image.open(io.BytesIO(small["Body"].read())).size == thumbnail_dimensions
    assert small["Metadata"]["image-width"] == str(thumbnail_dimensions[0])
    assert small["Metadata"]["image-height"] == str(thumbnail_dimensions[1])
    large = bucket.Object(f"blobs/{blob.uuid}/cover-large.jpg").get()
    assert large["Body"].read() == image


def test_blob_rename_file(blob_pdf_factory):
    """Test renaming a blob file updates the S3 key."""

    s3 = boto3.resource("s3")
    bucket = s3.Bucket(settings.AWS_STORAGE_BUCKET_NAME)

    # Prefix the current filename so the new name is guaranteed distinct,
    # exercising the real S3 copy/delete path rather than a same-key no-op.
    old_filename = blob_pdf_factory[0].file.name
    filename = f"renamed-{old_filename}"
    blob_pdf_factory[0].rename_file(filename)

    # Verify that the blob's new filename has been changed in S3
    bucket = s3.Bucket(settings.AWS_STORAGE_BUCKET_NAME)
    key_root = f"{settings.MEDIA_ROOT}/{blob_pdf_factory[0].uuid}"
    objects = [
        x.key
        for x in list(bucket.objects.filter(Prefix=f"{key_root}/"))
    ]
    assert len(objects) == 1
    assert f"{key_root}/{filename}" in objects


def test_blob_rename_file_same_name_is_noop(blob_pdf_factory):
    """Renaming to the current filename is a no-op, not an S3 self-copy."""

    s3 = boto3.resource("s3")
    bucket = s3.Bucket(settings.AWS_STORAGE_BUCKET_NAME)

    filename = blob_pdf_factory[0].file.name
    # S3 rejects copying an object onto itself; this must not raise.
    blob_pdf_factory[0].rename_file(filename)

    key_root = f"{settings.MEDIA_ROOT}/{blob_pdf_factory[0].uuid}"
    objects = [
        x.key
        for x in list(bucket.objects.filter(Prefix=f"{key_root}/"))
    ]
    assert len(objects) == 1
    assert f"{key_root}/{filename}" in objects


def count_nodes(nodes, root_node=True):

    return (0 if root_node else 1) + sum(count_nodes(node["nodes"], False) for node in nodes)


def test_parse_nodes(blob_text_factory):
    """Test markdown heading parsing into hierarchical tree structure."""

    blob_text_factory[0].content = ""
    tree, _ = blob_text_factory[0].get_tree()
    assert count_nodes(tree) == 0

    blob_text_factory[0].content = """
    # Node 1
    """
    tree, _ = blob_text_factory[0].get_tree()
    assert count_nodes(tree) == 1
    assert tree[0]["id"] == 1
    assert tree[0]["label"] == "Node 1"
    assert tree[0]["nodes"] == []

    blob_text_factory[0].content = """
    ### Node 1
    Content
    #### Subnode 1a
    Content
    ### Node 2
    """

    tree, _ = blob_text_factory[0].get_tree()
    assert count_nodes(tree) == 3
    assert tree[0]["id"] == 1
    assert tree[0]["label"] == "Node 1"
    assert tree[0]["nodes"][0]["id"] == 2
    assert tree[0]["nodes"][0]["label"] == "Subnode 1a"
    assert tree[0]["nodes"][0]["nodes"] == []
    assert tree[1]["id"] == 3
    assert tree[1]["label"] == "Node 2"
    assert tree[1]["nodes"] == []

    blob_text_factory[0].content = """
    ## Node 1
    ### Subnode 1a
    ### Subnode 1b
    ### Subnode 1c
    ### Subnode 1d
    ## Node 2
    ## Node 3
    ### Subnode 3a
    """

    tree, _ = blob_text_factory[0].get_tree()
    assert count_nodes(tree) == 8
    assert tree[0]["id"] == 1
    assert tree[0]["label"] == "Node 1"
    assert tree[0]["nodes"][0]["id"] == 2
    assert tree[0]["nodes"][0]["label"] == "Subnode 1a"
    assert tree[0]["nodes"][0]["nodes"] == []
    assert tree[0]["nodes"][1]["id"] == 3
    assert tree[0]["nodes"][1]["label"] == "Subnode 1b"
    assert tree[0]["nodes"][1]["nodes"] == []
    assert tree[0]["nodes"][2]["id"] == 4
    assert tree[0]["nodes"][2]["label"] == "Subnode 1c"
    assert tree[0]["nodes"][2]["nodes"] == []
    assert tree[0]["nodes"][3]["id"] == 5
    assert tree[0]["nodes"][3]["label"] == "Subnode 1d"
    assert tree[0]["nodes"][3]["nodes"] == []
    assert tree[1]["id"] == 6
    assert tree[1]["label"] == "Node 2"
    assert tree[1]["nodes"] == []
    assert tree[2]["id"] == 7
    assert tree[2]["label"] == "Node 3"
    assert tree[2]["nodes"][0]["id"] == 8
    assert tree[2]["nodes"][0]["label"] == "Subnode 3a"
    assert tree[2]["nodes"][0]["nodes"] == []


def test_get_tree_does_not_mutate_content(blob_text_factory):
    """get_tree returns annotated content without mutating self.content."""
    blob = blob_text_factory[0]
    blob.content = "# Heading\nbody\n"
    original = blob.content

    tree, annotated = blob.get_tree()

    # self.content is left untouched.
    assert blob.content == original
    # The returned content carries the anchor marker the React page consumes.
    assert "%#@!1!@#%" in annotated
    assert "%#@!" not in blob.content
    assert tree[0]["label"] == "Heading"


def test_recently_viewed_blob_add(authenticated_client):
    """Test adding and deduplicating recently viewed blobs and nodes."""

    user, _ = authenticated_client()

    blob_1 = BlobFactory.create(user=user)
    blob_2 = BlobFactory.create(user=user)
    node_1 = NodeFactory.create(user=user)

    RecentlyViewedBlob.add(user=user, blob=blob_1)

    assert RecentlyViewedBlob.objects.all().count() == 1
    assert RecentlyViewedBlob.objects.all().first().blob == blob_1

    RecentlyViewedBlob.add(user=user, blob=blob_2)
    assert RecentlyViewedBlob.objects.all().count() == 2

    # Dupe check
    RecentlyViewedBlob.add(user=user, blob=blob_2)
    assert RecentlyViewedBlob.objects.all().count() == 2

    RecentlyViewedBlob.add(user=user, node=node_1)
    assert RecentlyViewedBlob.objects.all().count() == 3

    # Dupe check
    RecentlyViewedBlob.add(user=user, node=node_1)
    assert RecentlyViewedBlob.objects.all().count() == 3


@override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}})
def test_recently_viewed_add_invalidates_cache(authenticated_client, blob_text_factory):
    """RecentlyViewedBlob.add() must drop the cached recently-viewed list.

    Viewing something is the entire purpose of the list, so a stale cache here
    would hide the item the user just looked at.
    """
    user, _ = authenticated_client()

    cache_key = f"recently_viewed_{user.id}"
    cache.set(cache_key, [{"name": "stale"}], timeout=300)
    assert cache.get(cache_key) is not None

    RecentlyViewedBlob.add(user=user, blob=blob_text_factory[0])

    assert cache.get(cache_key) is None, \
        "RecentlyViewedBlob.add() should invalidate the user's recently_viewed cache"


@override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}})
def test_blob_save_invalidates_recent_blobs_cache(authenticated_client):
    """Blob.save() must delete the per-user recent_blobs cache entry."""
    user, _ = authenticated_client()

    cache_key = f"recent_blobs_{user.id}_10"
    cache.set(cache_key, [{"name": "stale"}], timeout=300)
    assert cache.get(cache_key) is not None

    viewed_key = f"recently_viewed_{user.id}"
    cache.set(viewed_key, [{"name": "stale"}], timeout=300)

    BlobFactory.create(user=user)

    assert cache.get(cache_key) is None, \
        "Blob.save() should invalidate the user's recent_blobs cache"
    assert cache.get(viewed_key) is None, \
        "Blob.save() should invalidate the user's recently_viewed cache"


@override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}})
def test_blob_delete_invalidates_recent_blobs_cache(authenticated_client, monkeypatch):
    """Blob.delete() must delete the per-user recent_blobs cache entry."""
    user, _ = authenticated_client()

    blob = BlobFactory.create(user=user)

    cache_key = f"recent_blobs_{user.id}_10"
    cache.set(cache_key, [{"name": "stale"}], timeout=300)
    assert cache.get(cache_key) is not None

    # Stub out the on_commit S3/ES cleanup so the test only exercises cache
    # invalidation without requiring real AWS credentials or Elasticsearch.
    monkeypatch.setattr("django.db.transaction.on_commit", lambda fn: None)

    blob.delete()

    assert cache.get(cache_key) is None, \
        "Blob.delete() should invalidate the user's recent_blobs cache"
