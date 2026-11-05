"""Node list previews are stable, owner scoped, and fetched in bulk."""

import uuid
from unittest.mock import Mock

import pytest

from django.urls import reverse

from accounts.tests.factories import UserFactory
from blob.models import Blob
from bookmark.models import Bookmark
from bookmark.tests.factories import BookmarkFactory
from collection.models import Collection, CollectionObject
from node.services import get_node_list
from node.tests.factories import NodeFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def members(monkeypatch):
    user = UserFactory()
    monkeypatch.setattr(Bookmark, "generate_cover_image", Mock())
    image = Blob.objects.bulk_create([Blob(user=user, file="landscape.jpg")])[0]
    bookmark = BookmarkFactory(user=user, data={"link_preview": {"image_url": "https://example.com/cover.jpg"}})
    collection = Collection.objects.create(user=user, name="Inspiration")
    CollectionObject.objects.bulk_create([CollectionObject(collection=collection, blob=image, sort_order=1)])
    return user, image, bookmark, collection


def item(kind, member, **kwargs):
    return {"type": kind, "uuid": str(member.uuid) if kind == "collection" else str(uuid.uuid4()), f"{kind}_uuid": str(member.uuid), **kwargs}


def test_direct_media_precedes_bookmark_and_collection(members, django_assert_num_queries):
    user, image, bookmark, collection = members
    node = NodeFactory(user=user, layout=[[item("bookmark", bookmark)], [item("image", image)], [item("collection", collection)]])
    # Node query + media + bookmarks + bounded collection members + member
    # content counts, no per-node queries.
    with django_assert_num_queries(5):
        listed = list(get_node_list(user))
    result = next(n for n in listed if n.pk == node.pk)
    assert result.background_images[0] == image.get_cover_url(size="small")
    assert result.background_images[1] == "https://example.com/cover.jpg"
    assert result.background_images.count(image.get_cover_url(size="small")) == 1
    assert result.collection_count == 1
    assert list(get_node_list(user))[0].background_images == result.background_images


def test_bookmark_custom_cover_and_screenshot_fallback(members):
    user, _, bookmark, _ = members
    NodeFactory(user=user, layout=[[item("bookmark", bookmark, options={"image_url": "https://example.com/custom.jpg"})], [], []])
    backgrounds = list(get_node_list(user))[0].background_images
    assert backgrounds[:2] == ["https://example.com/custom.jpg", "https://example.com/cover.jpg"]
    assert bookmark.cover_url in backgrounds
    assert bookmark.thumbnail_url in backgrounds


def test_snapshot_preference_is_respected(members):
    user, _, bookmark, _ = members
    NodeFactory(user=user, layout=[[item("bookmark", bookmark, options={"display": "snapshot"})], [], []])
    assert list(get_node_list(user))[0].background_images[0] == bookmark.cover_url


def test_collection_only_uses_member_image_and_bookmark(members):
    user, image, bookmark, collection = members
    CollectionObject.objects.bulk_create([CollectionObject(collection=collection, bookmark=bookmark, sort_order=0)])
    NodeFactory(user=user, layout=[[item("collection", collection)], [], []])
    backgrounds = list(get_node_list(user))[0].background_images
    assert backgrounds[0] == image.get_cover_url(size="small")
    assert "https://example.com/cover.jpg" in backgrounds


def test_queries_do_not_grow_with_node_or_collection_size(members, django_assert_num_queries):
    user, image, bookmark, collection = members
    extra = Blob.objects.bulk_create([Blob(user=user, file=f"image-{i}.jpg") for i in range(10)])
    CollectionObject.objects.bulk_create([CollectionObject(collection=collection, blob=b, sort_order=i + 2) for i, b in enumerate(extra)])
    for _ in range(6):
        NodeFactory(user=user, layout=[[item("image", image), item("bookmark", bookmark), item("collection", collection)], [], []])
    with django_assert_num_queries(5):
        results = list(get_node_list(user))
    assert all(len(n.background_images) <= 5 for n in results)
    assert all(extra[-1].get_cover_url(size="small") not in n.background_images for n in results)


def test_foreign_references_and_collection_members_are_excluded(members):
    user, _, _, collection = members
    other = UserFactory(username="other-owner")
    foreign_image = Blob.objects.bulk_create([Blob(user=other, file="secret.jpg")])[0]
    foreign_bookmark = BookmarkFactory(user=other)
    foreign_collection = Collection.objects.create(user=other, name="Private")
    CollectionObject.objects.filter(collection=collection).delete()
    CollectionObject.objects.bulk_create([CollectionObject(collection=collection, blob=foreign_image, sort_order=1)])
    NodeFactory(user=user, layout=[[
        item("image", foreign_image), item("bookmark", foreign_bookmark, options={"image_url": "https://example.com/secret.jpg"}),
        item("collection", foreign_collection), item("collection", collection),
    ], [], []])
    assert list(get_node_list(user))[0].background_images == []


def test_null_layout_and_deleted_references_have_no_image(members):
    user, _, _, _ = members
    NodeFactory(user=user, layout=None)
    NodeFactory(user=user, layout=[[{"type": "image", "image_uuid": "invalid"}, {"type": "bookmark", "bookmark_uuid": str(uuid.uuid4())}], [], []])
    assert all(n.background_images == [] for n in get_node_list(user))


def test_list_page_serializes_backgrounds(client, members):
    user, image, _, _ = members
    node = NodeFactory(user=user, layout=[[item("image", image)], [], []])
    client.force_login(user)
    response = client.get(reverse("node:list"))
    assert response.status_code == 200
    listed = next(n for n in response.context["node_list_data"] if n["uuid"] == str(node.uuid))
    assert listed["background_images"] == [image.get_cover_url(size="small")]
