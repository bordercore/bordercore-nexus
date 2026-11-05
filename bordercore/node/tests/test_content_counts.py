"""Node list content counts drive the per-type rings on the list page."""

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


@pytest.fixture(autouse=True)
def no_cover_generation(monkeypatch):
    monkeypatch.setattr(Bookmark, "generate_cover_image", Mock())


def component(kind, **kwargs):
    return {"type": kind, "uuid": str(uuid.uuid4()), **kwargs}


def listed(user, node):
    return next(n for n in get_node_list(user) if n.pk == node.pk)


def test_direct_components_and_todos_are_counted():
    user = UserFactory()
    node = NodeFactory(user=user, layout=[
        [component("image"), component("image"), component("bookmark")],
        [component("note"), component("drill"), component("quote"), component("node")],
        [{"type": "todo"}],
    ])
    counts = listed(user, node).content_counts
    assert counts == {"images": 2, "bookmarks": 1, "notes": 1, "drills": 1, "todos": 0}


def test_collection_members_count_by_kind():
    user = UserFactory()
    blobs = Blob.objects.bulk_create([
        Blob(user=user, file="a.jpg"),
        Blob(user=user, file="b.PNG"),
        Blob(user=user, file="paper.pdf"),
        Blob(user=user, is_note=True),
    ])
    bookmark = BookmarkFactory(user=user)
    collection = Collection.objects.create(user=user, name="Mixed")
    CollectionObject.objects.bulk_create(
        [CollectionObject(collection=collection, blob=b, sort_order=i) for i, b in enumerate(blobs)]
        + [CollectionObject(collection=collection, bookmark=bookmark, sort_order=len(blobs))]
    )
    node = NodeFactory(user=user, layout=[[{"type": "collection", "uuid": str(collection.uuid)}, component("image")], [], []])
    counts = listed(user, node).content_counts
    # The PDF has no ring bucket and is not counted.
    assert counts == {"images": 3, "bookmarks": 1, "notes": 1, "drills": 0, "todos": 0}


def test_foreign_collections_and_members_are_excluded():
    user = UserFactory()
    other = UserFactory(username="other-owner")
    foreign_collection = Collection.objects.create(user=other, name="Private")
    foreign_blob = Blob.objects.bulk_create([Blob(user=other, file="secret.jpg")])[0]
    CollectionObject.objects.bulk_create([CollectionObject(collection=foreign_collection, blob=foreign_blob, sort_order=0)])
    own_collection = Collection.objects.create(user=user, name="Mine")
    CollectionObject.objects.bulk_create([CollectionObject(collection=own_collection, blob=foreign_blob, sort_order=0)])
    node = NodeFactory(user=user, layout=[[
        {"type": "collection", "uuid": str(foreign_collection.uuid)},
        {"type": "collection", "uuid": str(own_collection.uuid)},
    ], [], []])
    assert sum(listed(user, node).content_counts.values()) == 0


def test_empty_and_null_layouts_have_zero_counts():
    user = UserFactory()
    NodeFactory(user=user, layout=None)
    NodeFactory(user=user, layout=[[{"type": "collection", "uuid": "invalid"}], [], []])
    assert all(sum(n.content_counts.values()) == 0 for n in get_node_list(user))


def test_list_page_serializes_content_counts(client):
    user = UserFactory()
    node = NodeFactory(user=user, layout=[[component("note"), component("drill")], [], []])
    client.force_login(user)
    response = client.get(reverse("node:list"))
    assert response.status_code == 200
    data = next(n for n in response.context["node_list_data"] if n["uuid"] == str(node.uuid))
    assert data["content_counts"] == {"images": 0, "bookmarks": 0, "notes": 1, "drills": 1, "todos": 0}
