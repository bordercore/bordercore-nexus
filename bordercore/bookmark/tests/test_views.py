import datetime
import json
import socket
from unittest.mock import patch
from urllib.parse import quote

import pytest
from faker import Factory as FakerFactory
from lxml.etree import ParserError
from requests import Timeout

from django import urls

from bookmark.models import Bookmark
from bookmark.tests.factories import BookmarkFactory
from lib.util import UnsafeURLError
from tag.models import TagBookmark
from tag.tests.factories import TagFactory

_LIST_FIELDS = (
    "uuid", "created", "createdYear", "url", "name", "last_response_code",
    "note", "favicon_url", "is_pinned", "tags", "thumbnail_url", "video_duration",
)

pytestmark = [pytest.mark.django_db]

faker = FakerFactory.create()


def test_bookmark_click(authenticated_client, bookmark):
    """Clicking a bookmark redirects to its URL."""
    _, client = authenticated_client()

    url = urls.reverse("bookmark:click", kwargs={"bookmark_uuid": bookmark[0].uuid})
    resp = client.get(url)

    assert resp.status_code == 302


def test_bookmark_click_records_view_on_daily(authenticated_client, bookmark):
    """Clicking a daily-tracked bookmark records the view."""
    _, client = authenticated_client()

    daily = bookmark[0]
    assert daily.daily is not None

    url = urls.reverse("bookmark:click", kwargs={"bookmark_uuid": daily.uuid})
    resp = client.get(url)

    assert resp.status_code == 302
    daily.refresh_from_db()
    assert daily.daily["viewed"] == "true"


def test_bookmark_click_does_not_flip_non_daily(authenticated_client, bookmark):
    """Clicking a non-daily bookmark must not turn it into a daily-tracked one."""
    _, client = authenticated_client()

    non_daily = bookmark[1]
    assert non_daily.daily is None

    url = urls.reverse("bookmark:click", kwargs={"bookmark_uuid": non_daily.uuid})
    resp = client.get(url)

    assert resp.status_code == 302
    non_daily.refresh_from_db()
    assert non_daily.daily is None


def test_bookmark_update(monkeypatch_bookmark, authenticated_client, bookmark):
    """Bookmark update form renders and saves changes."""
    _, client = authenticated_client()

    # The empty form
    url = urls.reverse("bookmark:update", kwargs={"uuid": bookmark[0].uuid})
    resp = client.get(url)

    assert resp.status_code == 200

    # The submitted form
    url = urls.reverse("bookmark:update", kwargs={"uuid": bookmark[0].uuid})
    resp = client.post(url, {
        "url": "https://www.bordercore.com/bookmark/",
        "name": "Sample Title Changed",
        "tags": "linux",
        "importance": "1"
    })

    updated_bookmark = Bookmark.objects.get(uuid=bookmark[0].uuid)
    assert updated_bookmark.name == "Sample Title Changed"
    assert resp.status_code == 302


def test_bookmark_update_requires_login(client, monkeypatch_bookmark, bookmark):
    """Unauthenticated user is redirected from the update view."""
    url = urls.reverse("bookmark:update", kwargs={"uuid": bookmark[0].uuid})
    resp = client.get(url)

    assert resp.status_code == 302
    assert "/accounts/login/" in resp.url


def test_bookmark_create(monkeypatch_bookmark, authenticated_client, bookmark):
    """Bookmark create form renders and creates a new bookmark."""
    _, client = authenticated_client()

    # The empty form
    url = urls.reverse("bookmark:create")
    resp = client.get(url)

    assert resp.status_code == 200

    # The submitted form
    url = urls.reverse("bookmark:create")

    resp = client.post(url, {
        "url": "https://www.bordercore.com/foo",
        "name": "Sample Title",
        "tags": "django",
        "importance": "1"
    })

    assert resp.status_code == 302


def test_create_bookmark_api(monkeypatch_bookmark, authenticated_client):
    """The JSON create API saves a bookmark with its tags and returns its ids."""
    user, client = authenticated_client()
    tag = TagFactory(user=user)

    url = urls.reverse("bookmark:api-create")
    resp = client.post(url, {
        "url": "https://www.bordercore.com/api-bookmark",
        "name": "API Bookmark",
        "tags": tag.name,
        "importance": "1",
    })

    assert resp.status_code == 200
    body = resp.json()
    assert body["name"] == "API Bookmark"

    created = Bookmark.objects.get(uuid=body["uuid"])
    assert created.user == user
    assert list(created.tags.values_list("name", flat=True)) == [tag.name]
    # The shared save path keeps the TagBookmark tracking row in sync.
    assert TagBookmark.objects.filter(bookmark=created, tag=tag).count() == 1


def test_create_bookmark_api_duplicate_url(monkeypatch_bookmark, authenticated_client):
    """Posting a duplicate URL to the create API returns a 400 with a detail."""
    user, client = authenticated_client()
    BookmarkFactory(user=user, url="https://www.bordercore.com/dupe")

    url = urls.reverse("bookmark:api-create")
    resp = client.post(url, {
        "url": "https://www.bordercore.com/dupe",
        "name": "Dupe",
        "tags": "",
        "importance": "1",
    })

    assert resp.status_code == 400
    assert "detail" in resp.json()


@pytest.mark.parametrize("title, expected", [
    ("  A page\n title  ", "A page title"),
    ("No title", "example.com"),
    ("  ", "example.com"),
    (None, "example.com"),
])
def test_create_shared_bookmark_title(monkeypatch_bookmark, authenticated_client, title, expected):
    user, client = authenticated_client()
    shared_url = "https://example.com/article"
    with patch("bookmark.views.parse_title_from_url", return_value=(shared_url, title)) as lookup:
        response = client.post(urls.reverse("bookmark:api-create"), {
            "url": shared_url, "name": "example.com", "fetch_title": "true",
        })

    assert response.status_code == 200
    lookup.assert_called_once_with(shared_url)
    created = Bookmark.objects.get(uuid=response.json()["uuid"])
    assert created.name == response.json()["name"] == expected
    assert created.url == shared_url
    assert created.user == user


@pytest.mark.parametrize("error", [Timeout(), UnsafeURLError("Private address"), ParserError("Empty page")])
def test_create_shared_bookmark_title_failure(monkeypatch_bookmark, authenticated_client, error):
    _, client = authenticated_client()
    with patch("bookmark.views.parse_title_from_url", side_effect=error):
        response = client.post(urls.reverse("bookmark:api-create"), {
            "url": "https://example.com/article", "name": "Shared title", "fetch_title": "true",
        })

    assert response.status_code == 200
    assert Bookmark.objects.get(uuid=response.json()["uuid"]).name == "Shared title"


def test_create_bookmark_title_lookup_is_opt_in(monkeypatch_bookmark, authenticated_client):
    _, client = authenticated_client()
    with patch("bookmark.views.parse_title_from_url") as lookup:
        response = client.post(urls.reverse("bookmark:api-create"), {
            "url": "https://example.com/article", "name": "Custom title",
        })

    assert response.status_code == 200
    lookup.assert_not_called()
    assert Bookmark.objects.get(uuid=response.json()["uuid"]).name == "Custom title"


def test_create_shared_bookmark_validates_before_fetching(monkeypatch_bookmark, authenticated_client):
    _, client = authenticated_client()
    with patch("bookmark.views.parse_title_from_url") as lookup:
        response = client.post(urls.reverse("bookmark:api-create"), {
            "url": "invalid", "name": "Shared title", "fetch_title": "true",
        })

    assert response.status_code == 400
    lookup.assert_not_called()


def test_bookmark_delete(monkeypatch_bookmark, authenticated_client, bookmark):
    """Deleting a bookmark redirects to the overview."""
    _, client = authenticated_client()

    url = urls.reverse("bookmark:delete", kwargs={"uuid": bookmark[0].uuid})
    resp = client.post(url)

    assert resp.status_code == 302


def test_bookmark_list(authenticated_client, bookmark):
    """Paginated bookmark list returns 200."""
    _, client = authenticated_client()

    url = urls.reverse("bookmark:get_bookmarks_by_page", kwargs={"page_number": 1})
    resp = client.get(url)

    assert resp.status_code == 200

    url = urls.reverse("bookmark:get_bookmarks_by_page", kwargs={"page_number": 2})
    resp = client.get(url)

    assert resp.status_code == 200


def test_bookmark_list_serializes_expected_fields(authenticated_client, bookmark):
    """Each bookmark in the list response carries the full field set."""
    _, client = authenticated_client()

    url = urls.reverse("bookmark:get_bookmarks_by_page", kwargs={"page_number": 1})
    resp = client.get(url)

    assert resp.status_code == 200
    items = resp.json()["bookmarks"]
    assert items
    for key in _LIST_FIELDS:
        assert key in items[0]


def test_bookmark_snarf_link(monkeypatch_bookmark, authenticated_client, bookmark):
    """Snarf link creates a bookmark and redirects."""
    _, client = authenticated_client()

    url = urls.reverse("bookmark:snarf")
    resp = client.get(f"{url}?url=http%3A%2F%2Fwww.bordercore.com%2F&name=Sample%2BTitlte")

    assert resp.status_code == 302


def test_bookmark_snarf_link_duplicate_url(monkeypatch_bookmark, authenticated_client, bookmark):
    """Snarf link with existing URL redirects to edit page with warning."""
    _, client = authenticated_client()

    url = urls.reverse("bookmark:snarf")
    encoded_url = quote(bookmark[0].url, safe="")
    resp = client.get(f"{url}?url={encoded_url}&name=Duplicate")

    assert resp.status_code == 302
    assert str(bookmark[0].uuid) in resp.url


def test_bookmark_get_tags_used_by_bookmarks(authenticated_client, bookmark):
    """Get tags used by bookmarks returns 200."""
    _, client = authenticated_client()

    url = urls.reverse("bookmark:get_tags_used_by_bookmarks")
    resp = client.get(url)

    assert resp.status_code == 200


def test_bookmark_overview(authenticated_client, bookmark):
    """Overview page renders with context data."""
    _, client = authenticated_client()

    url = urls.reverse("bookmark:overview")
    resp = client.get(url)

    assert resp.status_code == 200
    assert "pinned_tags" in resp.context
    assert "pinned_bookmarks" in resp.context
    assert "stats" in resp.context
    assert "untagged_count" in resp.context


def test_bookmark_overview_pinned_bookmarks_present(authenticated_client, bookmark):
    """Pinned bookmarks appear in the overview context with expected fields."""
    _, client = authenticated_client()

    # bookmark[2] is created with is_pinned=True by the fixture.
    pinned_uuid = str(bookmark[2].uuid)

    url = urls.reverse("bookmark:overview")
    resp = client.get(url)

    assert resp.status_code == 200
    pinned = resp.context["pinned_bookmarks"]
    by_uuid = {p["uuid"]: p for p in pinned}
    assert pinned_uuid in by_uuid
    assert by_uuid[pinned_uuid]["name"] == bookmark[2].name
    assert by_uuid[pinned_uuid]["url"] == bookmark[2].url
    assert "favicon_url" in by_uuid[pinned_uuid]


def test_bookmark_pin(authenticated_client, bookmark):
    """Pin endpoint marks the bookmark pinned and returns its display data."""
    _, client = authenticated_client()

    assert bookmark[0].is_pinned is False

    url = urls.reverse("bookmark:pin", kwargs={"uuid": bookmark[0].uuid})
    resp = client.post(url)

    assert resp.status_code == 200
    body = resp.json()
    assert body["uuid"] == str(bookmark[0].uuid)
    assert body["name"] == bookmark[0].name
    assert body["url"] == bookmark[0].url
    assert "favicon_url" in body

    bookmark[0].refresh_from_db()
    assert bookmark[0].is_pinned is True


def test_bookmark_pin_idempotent(authenticated_client, bookmark):
    """Pinning an already-pinned bookmark is a no-op and still succeeds."""
    _, client = authenticated_client()

    bookmark[0].is_pinned = True
    bookmark[0].save()

    url = urls.reverse("bookmark:pin", kwargs={"uuid": bookmark[0].uuid})
    resp = client.post(url)

    assert resp.status_code == 200
    bookmark[0].refresh_from_db()
    assert bookmark[0].is_pinned is True


def test_bookmark_unpin(authenticated_client, bookmark):
    """Unpin endpoint clears the pinned flag."""
    _, client = authenticated_client()

    bookmark[0].is_pinned = True
    bookmark[0].save()

    url = urls.reverse("bookmark:unpin", kwargs={"uuid": bookmark[0].uuid})
    resp = client.post(url)

    assert resp.status_code == 204

    bookmark[0].refresh_from_db()
    assert bookmark[0].is_pinned is False


def test_bookmark_unpin_idempotent(authenticated_client, bookmark):
    """Unpinning a non-pinned bookmark is a no-op and still succeeds."""
    _, client = authenticated_client()

    assert bookmark[0].is_pinned is False

    url = urls.reverse("bookmark:unpin", kwargs={"uuid": bookmark[0].uuid})
    resp = client.post(url)

    assert resp.status_code == 204
    bookmark[0].refresh_from_db()
    assert bookmark[0].is_pinned is False


def test_bookmark_pin_unknown_uuid(authenticated_client):
    """Pinning a bookmark UUID that doesn't exist returns 404."""
    _, client = authenticated_client()

    url = urls.reverse(
        "bookmark:pin",
        kwargs={"uuid": "00000000-0000-0000-0000-000000000000"},
    )
    resp = client.post(url)

    assert resp.status_code == 404


def test_bookmark_get_bookmarks_by_tag(authenticated_client, bookmark):
    """Bookmarks filtered by tag returns 200."""
    _, client = authenticated_client()

    url = urls.reverse("bookmark:get_bookmarks_by_tag", kwargs={"tag_filter": "django"})
    resp = client.get(url)

    assert resp.status_code == 200


def test_bookmark_list_by_tag_serializes_expected_fields(authenticated_client, bookmark):
    """The tag-filtered list response carries the same field set as the main list."""
    _, client = authenticated_client()

    url = urls.reverse("bookmark:get_bookmarks_by_tag", kwargs={"tag_filter": "django"})
    resp = client.get(url)

    assert resp.status_code == 200
    items = resp.json()["bookmarks"]
    assert items
    for key in _LIST_FIELDS:
        assert key in items[0]


def test_bookmark_sort_pinned_tags(authenticated_client, sort_order_user_tag, tag):
    """Sorting pinned tags updates position."""
    _, client = authenticated_client()

    url = urls.reverse("bookmark:sort_pinned_tags")
    resp = client.post(url, {
        "tag_id": tag[1].id,
        "new_position": 1
    })

    assert resp.status_code == 200


def test_bookmark_sort_pinned_tags_invalid_position(authenticated_client, sort_order_user_tag, tag):
    """Non-numeric position value returns 400."""
    _, client = authenticated_client()

    url = urls.reverse("bookmark:sort_pinned_tags")
    resp = client.post(url, {
        "tag_id": tag[1].id,
        "new_position": "abc"
    })

    assert resp.status_code == 400


def test_bookmark_sort_bookmarks(authenticated_client, tag, bookmark):
    """Sorting bookmarks within a tag updates position."""
    _, client = authenticated_client()

    url = urls.reverse("bookmark:sort")
    resp = client.post(url, {
        "tag": tag[0].name,
        "bookmark_uuid": bookmark[0].uuid,
        "position": 3
    })

    assert resp.status_code == 200


def test_bookmark_sort_bookmarks_invalid_position(authenticated_client, tag, bookmark):
    """Non-numeric position value returns 400."""
    _, client = authenticated_client()

    url = urls.reverse("bookmark:sort")
    resp = client.post(url, {
        "tag": tag[0].name,
        "bookmark_uuid": bookmark[0].uuid,
        "position": "abc"
    })

    assert resp.status_code == 400


def test_bookmark_add_note(authenticated_client, tag, bookmark):
    """Adding a note to a bookmark-tag association returns 200."""
    _, client = authenticated_client()

    url = urls.reverse("bookmark:add_note")
    resp = client.post(url, {
        "tag": tag[0].name,
        "bookmark_uuid": bookmark[0].uuid,
        "note": "Sample Note"
    })

    assert resp.status_code == 200


def test_bookmark_add_note_no_match_returns_404(authenticated_client, tag, bookmark):
    """Adding a note for a tag/bookmark pair with no association returns 404."""
    _, client = authenticated_client()

    url = urls.reverse("bookmark:add_note")
    resp = client.post(url, {
        "tag": tag[0].name,
        "bookmark_uuid": bookmark[3].uuid,  # bookmark_4 is not tagged with tag[0]
        "note": "Sample Note"
    })

    assert resp.status_code == 404


def test_bookmark_get_new_bookmarks_count(authenticated_client, bookmark):
    """New bookmarks count returns correct count."""
    _, client = authenticated_client()

    timestamp = datetime.datetime.now()

    url = urls.reverse("bookmark:get_new_bookmarks_count", kwargs={"timestamp": f"{timestamp:%s}"})
    resp = client.get(url)

    assert resp.status_code == 200
    assert json.loads(resp.content)["count"] == 5


def test_bookmark_get_title_from_url(authenticated_client, bookmark):
    """Get title from URL returns 200."""
    _, client = authenticated_client()

    url = urls.reverse("bookmark:get_title_from_url")
    resp = client.get(f"{url}?url=http%3A%2F%2Fwww.bordercore.com")

    assert resp.status_code == 200


def test_get_title_from_url_private_ip(authenticated_client):
    """SSRF protection blocks requests resolving to private/internal IPs."""
    _, client = authenticated_client()

    url = urls.reverse("bookmark:get_title_from_url")

    loopback = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 0))]
    with patch("lib.util.socket.getaddrinfo", return_value=loopback):
        resp = client.get(f"{url}?url=http%3A%2F%2Flocalhost%2Ftest")

    assert resp.status_code == 400
    assert "private" in json.loads(resp.content)["detail"].lower()


def test_get_title_from_url_missing_url(authenticated_client):
    """Missing URL parameter returns 400."""
    _, client = authenticated_client()

    url = urls.reverse("bookmark:get_title_from_url")
    resp = client.get(url)

    assert resp.status_code == 400


def test_add_tag(authenticated_client, monkeypatch_bookmark):
    """Adding a tag to a bookmark associates them."""
    user, client = authenticated_client()

    bookmark = BookmarkFactory(user=user)
    tag = TagFactory(user=user)

    url = urls.reverse("bookmark:add_tag")
    resp = client.post(url, {
        "bookmark_uuid": bookmark.uuid,
        "tag_id": tag.id
    })

    updated_bookmark = Bookmark.objects.get(uuid=bookmark.uuid)
    assert updated_bookmark.tags.count() == 1
    assert updated_bookmark.tags.first() == tag
    assert resp.status_code == 201


def test_add_tag_duplicate(authenticated_client, monkeypatch_bookmark):
    """Adding a tag that already exists on a bookmark returns 400."""
    user, client = authenticated_client()

    bookmark = BookmarkFactory(user=user)
    tag = TagFactory(user=user)
    bookmark.tags.add(tag)

    url = urls.reverse("bookmark:add_tag")
    resp = client.post(url, {
        "bookmark_uuid": bookmark.uuid,
        "tag_id": tag.id
    })

    assert resp.status_code == 400
    assert "detail" in json.loads(resp.content)


def test_remove_tag(authenticated_client, monkeypatch_bookmark):
    """Removing a tag disassociates it from the bookmark."""
    user, client = authenticated_client()

    bookmark = BookmarkFactory(user=user)
    tag = TagFactory(user=user)
    bookmark.tags.add(tag)

    url = urls.reverse("bookmark:remove_tag")
    resp = client.post(url, {
        "bookmark_uuid": bookmark.uuid,
        "tag_name": tag.name
    })

    updated_bookmark = Bookmark.objects.get(uuid=bookmark.uuid)
    assert updated_bookmark.tags.count() == 0
    assert resp.status_code == 204

    # Trying to remove the tag again should produce an error
    url = urls.reverse("bookmark:remove_tag")
    resp = client.post(url, {
        "bookmark_uuid": bookmark.uuid,
        "tag_name": tag.name
    })
    assert "detail" in json.loads(resp.content)
    updated_bookmark = Bookmark.objects.get(uuid=bookmark.uuid)
    assert updated_bookmark.tags.count() == 0
    assert resp.status_code == 400
