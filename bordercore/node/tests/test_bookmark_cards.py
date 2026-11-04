"""Bookmark cards: persistence, library ownership, refresh and safe fallbacks."""

import json
import uuid
from unittest.mock import Mock

import pytest
import requests

from django.urls import reverse

from accounts.tests.factories import UserFactory
from bookmark.models import Bookmark
from bookmark.tests.factories import BookmarkFactory
from lib.util import UnsafeURLError
from node.tests.factories import NodeFactory

pytestmark = pytest.mark.django_db

PREVIEW = {
    "title": "An interesting article", "description": "A useful explanation.",
    "image_url": "https://example.com/cover.jpg", "fetched_at": "2026-11-03T12:00:00Z",
}


@pytest.fixture
def setup_card(client, monkeypatch):
    user = UserFactory()
    client.force_login(user)
    node = NodeFactory(user=user)
    monkeypatch.setattr(Bookmark, "generate_cover_image", Mock())
    monkeypatch.setattr(Bookmark, "snarf_favicon", Mock())
    monkeypatch.setattr("node.bookmarks.public_url", lambda value: value)
    fetch = Mock(return_value=PREVIEW.copy())
    monkeypatch.setattr("node.bookmarks.fetch_link_preview", fetch)
    publish = Mock()
    monkeypatch.setattr("node.bookmarks.publish_bookmark_screenshot", publish)
    return node, fetch, publish


def save(client, node, **kwargs):
    return client.post(reverse("node:save_bookmark"), {"node_uuid": str(node.uuid), **kwargs})


def test_create_and_reload_rich_card(client, setup_card):
    node, fetch, _ = setup_card
    response = save(client, node, url="https://example.com/article", note="Use this for the project")
    assert response.status_code == 200
    card = json.loads(response.json()["layout"])[0][0]
    bookmark = Bookmark.objects.get(uuid=card["bookmark_uuid"])
    assert bookmark.name == PREVIEW["title"]
    assert bookmark.data["link_preview"] == PREVIEW
    assert card["bookmark"]["image_url"] == PREVIEW["image_url"]
    assert card["options"]["note"] == "Use this for the project"
    fetch.assert_called_once_with("https://example.com/article")
    node.refresh_from_db()
    assert json.loads(node.get_layout())[0][0] == card
    assert bookmark.related_nodes()[0]["uuid"] == str(node.uuid)
    response = client.get(reverse("node:detail", kwargs={"uuid": node.uuid}))
    assert response.status_code == 200
    assert response.context["layout_data"][0][0]["bookmark"]["description"] == PREVIEW["description"]


def test_attach_existing_and_reuse_url_without_overwriting_library(client, setup_card):
    node, fetch, _ = setup_card
    bookmark = BookmarkFactory(user=node.user, url="https://example.com/article", name="My library title", note="Library note", data={"link_preview": PREVIEW, "video_duration": 35})
    for params in ({"bookmark_uuid": str(bookmark.uuid)}, {"url": bookmark.url}):
        response = save(client, node, title="Card title", **params)
        assert response.status_code == 200
        assert json.loads(response.json()["layout"])[0][0]["bookmark_uuid"] == str(bookmark.uuid)
    assert Bookmark.objects.filter(user=node.user, url=bookmark.url).count() == 1
    bookmark.refresh_from_db()
    assert bookmark.name == "My library title"
    assert bookmark.note == "Library note"
    assert bookmark.data["video_duration"] == 35
    fetch.assert_not_called()


def test_edit_options_and_remove_only_detaches(client, setup_card):
    node, _, _ = setup_card
    response = save(client, node, url="https://example.com/article")
    card = json.loads(response.json()["layout"])[0][0]
    response = save(client, node, uuid=card["uuid"], display="snapshot", note="My note", description="Custom description")
    assert response.status_code == 200
    edited = json.loads(response.json()["layout"])[0][0]
    assert edited["options"]["display"] == "snapshot"
    assert edited["options"]["description"] == "Custom description"
    response = client.post(reverse("node:remove_component"), {"node_uuid": node.uuid, "uuid": card["uuid"]})
    assert response.status_code == 200
    assert Bookmark.objects.filter(uuid=card["bookmark_uuid"]).exists()
    assert all(item.get("type") != "bookmark" for col in json.loads(response.json()["layout"]) for item in col)


def test_metadata_failure_still_saves(client, setup_card):
    node, fetch, _ = setup_card
    fetch.side_effect = requests.Timeout()
    response = save(client, node, url="https://example.com/article")
    assert response.status_code == 200
    assert response.json()["warning"]
    card = json.loads(response.json()["layout"])[0][0]
    assert card["bookmark"]["name"] == "https://example.com/article"
    assert card["bookmark"]["snapshot_url"]


def test_refresh_preserves_options_and_unrelated_metadata(client, setup_card):
    node, fetch, publish = setup_card
    bookmark = BookmarkFactory(user=node.user, data={"link_preview": PREVIEW, "video_duration": 35})
    response = save(client, node, bookmark_uuid=bookmark.uuid, note="Personal note")
    card = json.loads(response.json()["layout"])[0][0]
    fetch.return_value = {**PREVIEW, "description": "Updated"}
    response = client.post(reverse("node:refresh_bookmark"), {"node_uuid": node.uuid, "uuid": card["uuid"]})
    assert response.status_code == 200
    refreshed = json.loads(response.json()["layout"])[0][0]
    assert refreshed["options"]["note"] == "Personal note"
    assert refreshed["bookmark"]["description"] == "Updated"
    assert refreshed["bookmark"]["snapshot_requested_at"]
    bookmark.refresh_from_db()
    assert bookmark.data["video_duration"] == 35
    publish.assert_called_once_with(bookmark.url, str(bookmark.uuid))


def test_failed_refresh_keeps_previous_metadata(client, setup_card):
    node, fetch, _ = setup_card
    response = save(client, node, url="https://example.com/article")
    card = json.loads(response.json()["layout"])[0][0]
    fetch.side_effect = requests.Timeout()
    response = client.post(reverse("node:refresh_bookmark"), {"node_uuid": node.uuid, "uuid": card["uuid"]})
    assert response.status_code == 200
    assert response.json()["warning"]
    assert json.loads(response.json()["layout"])[0][0]["bookmark"]["description"] == PREVIEW["description"]


def test_refresh_returns_layout_changes_made_during_fetch(client, setup_card):
    node, fetch, _ = setup_card
    response = save(client, node, url="https://example.com/article")
    card = json.loads(response.json()["layout"])[0][0]

    def fetch_while_layout_changes(url):
        node.refresh_from_db()
        node.layout[1].append({"type": "todo"})
        node.save(update_fields=["layout"])
        return PREVIEW

    fetch.side_effect = fetch_while_layout_changes
    response = client.post(reverse("node:refresh_bookmark"), {"node_uuid": node.uuid, "uuid": card["uuid"]})
    assert response.status_code == 200
    assert json.loads(response.json()["layout"])[1] == [{"type": "todo"}]


def test_foreign_node_and_bookmark_are_rejected_before_fetch(client, setup_card):
    node, fetch, _ = setup_card
    other = UserFactory(username="other-user")
    foreign_node = NodeFactory(user=other)
    foreign_bookmark = BookmarkFactory(user=other)
    assert save(client, foreign_node, url="https://example.com").status_code == 404
    assert save(client, node, bookmark_uuid=foreign_bookmark.uuid).status_code == 404
    fetch.assert_not_called()
    response = client.get(reverse("node:search_bookmarks"), {"query": foreign_bookmark.name})
    assert response.json() == []


def test_missing_and_foreign_bookmarks_never_hydrate_stale_data(client, setup_card):
    node, _, _ = setup_card
    other = UserFactory(username="other-user")
    foreign = BookmarkFactory(user=other)
    node.layout = [[{"type": "bookmark", "uuid": str(uuid.uuid4()), "bookmark_uuid": str(foreign.uuid), "bookmark": {"name": "Stale secret"}}], [], []]
    assert json.loads(node.get_layout())[0][0]["bookmark"] is None
    node.layout[0][0]["bookmark_uuid"] = str(uuid.uuid4())
    assert json.loads(node.get_layout())[0][0]["bookmark"] is None


@pytest.mark.parametrize("params", [
    {"url": "javascript:alert(1)"}, {"url": "file:///etc/passwd"},
    {"url": "https://example.com", "display": "iframe"},
    {"bookmark_uuid": "invalid"}, {"uuid": "invalid"}, {},
])
def test_invalid_input(client, setup_card, params):
    node, _, _ = setup_card
    assert save(client, node, **params).status_code == 400
    assert Bookmark.objects.count() == 0


def test_private_redirect_fails_closed(client, setup_card):
    node, fetch, _ = setup_card
    fetch.side_effect = UnsafeURLError("Private host")
    assert save(client, node, url="https://example.com/redirect").status_code == 400
    assert Bookmark.objects.count() == 0


def test_unauthenticated_requests_rejected(client, setup_card):
    node, fetch, _ = setup_card
    client.logout()
    assert save(client, node, url="https://example.com").status_code in (401, 403)
    assert client.get(reverse("node:search_bookmarks")).status_code in (401, 403)
    fetch.assert_not_called()
