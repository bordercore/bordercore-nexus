import datetime
import json
from pathlib import Path

import factory
import pytest

from django import urls
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db.models import signals
from django.test import Client

from accounts.tests.factories import TEST_PASSWORD, UserFactory
from music.models import Album, Playlist, Song, SongSource
from music.tests.factories import AlbumFactory, ArtistFactory

pytestmark = [pytest.mark.django_db]


@pytest.fixture
def monkeypatch_song(monkeypatch):
    """Prevent the song object from interacting with Elasticsearch."""

    def mock(*args, **kwargs):
        pass

    monkeypatch.setattr(Song, "delete", mock)


@pytest.fixture
def other_user_client():
    """Create a second authenticated user with their own client."""
    user = UserFactory(username="otheruser")
    client = Client()
    client.login(username="otheruser", password=TEST_PASSWORD)
    return user, client


def test_music_list(authenticated_client, song):
    """Test the main music list page renders successfully."""
    _, client = authenticated_client()

    url = urls.reverse("music:list")
    resp = client.get(url)

    assert resp.status_code == 200


@factory.django.mute_signals(signals.post_save)
def test_music_song_update(authenticated_client, song, song_source):
    """Test updating a song's metadata."""
    _, client = authenticated_client()

    # The submitted form
    url = urls.reverse("music:update", kwargs={"uuid": song[1].uuid})
    resp = client.post(url, {
        "Go": "Update",
        "artist": "Artist Changed",
        "title": "Title Changed",
        "source": song_source.id,
        "tags": "django"
    })

    assert resp.status_code == 302

    url = urls.reverse("music:update", kwargs={"uuid": song[1].uuid})
    resp = client.post(url, {
        "Go": "Delete",
        "tags": ""
    })

    assert resp.status_code == 200


def test_music_artist_list(authenticated_client, song):
    """Test the artist list page renders successfully."""
    _, client = authenticated_client()

    url = urls.reverse("music:artist_list")
    resp = client.get(url)

    assert resp.status_code == 200


def test_music_album_list(authenticated_client, song):
    """Test the album list page renders successfully."""
    _, client = authenticated_client()

    url = urls.reverse("music:album_list")
    resp = client.get(url)

    assert resp.status_code == 200


def test_music_album_detail(authenticated_client, song):
    """Test the album detail page renders successfully."""
    _, client = authenticated_client()

    url = urls.reverse("music:album_detail", kwargs={"uuid": song[1].album.uuid})
    resp = client.get(url)

    assert resp.status_code == 200


def test_music_album_detail_song_play_stats(authenticated_client, song):
    """Test that album detail songs include play count and last-played time."""
    _, client = authenticated_client()

    played_at = datetime.datetime(2026, 8, 1, 12, 0, 0, tzinfo=datetime.timezone.utc)
    Song.objects.filter(pk=song[1].pk).update(
        times_played=3,
        last_time_played=played_at,
    )

    url = urls.reverse("music:album_detail", kwargs={"uuid": song[1].album.uuid})
    resp = client.get(url)

    assert resp.status_code == 200
    song_data = resp.context["song_list"][0]
    assert song_data["times_played"] == 3
    assert song_data["last_time_played"] == played_at.isoformat()


def test_music_album_detail_song_never_played(authenticated_client, song):
    """Test that never-played songs serialize null play stats."""
    _, client = authenticated_client()

    url = urls.reverse("music:album_detail", kwargs={"uuid": song[1].album.uuid})
    resp = client.get(url)

    assert resp.status_code == 200
    song_data = resp.context["song_list"][0]
    assert song_data["times_played"] == 0
    assert song_data["last_time_played"] is None


def test_music_album_update(authenticated_client, song):
    """Test updating an album's metadata and tags."""
    _, client = authenticated_client()

    url = urls.reverse("music:album_update", kwargs={"uuid": song[1].album.uuid})
    resp = client.post(url, {
        "title": "New Album Title",
        "artist": "New Artist",
        "year": "2013",
        "note": "New Note",
        "tags": "django",
    })

    assert resp.status_code == 302

    updated_album = Album.objects.get(uuid=song[1].album.uuid)
    assert updated_album.title == "New Album Title"
    assert updated_album.artist.name == "New Artist"
    assert updated_album.year == 2013
    assert updated_album.note == "New Note"
    assert "django" in [x.name for x in updated_album.tags.all()]


def test_music_album_update_other_user(authenticated_client):
    """A user cannot edit another user's album (owner-scoped)."""
    other_user = UserFactory(username="otheruser")
    album = AlbumFactory(user=other_user)
    original_title = album.title

    _, client = authenticated_client()
    url = urls.reverse("music:album_update", kwargs={"uuid": album.uuid})
    resp = client.post(url, {
        "title": "Hijacked",
        "artist": "X",
        "year": "2020",
    })

    assert resp.status_code == 404
    album.refresh_from_db()
    assert album.title == original_title


def test_music_artist_detail(authenticated_client, song):
    """Test the artist detail page renders successfully."""
    _, client = authenticated_client()

    url = urls.reverse("music:artist_detail", kwargs={"uuid": song[1].artist.uuid})
    resp = client.get(url)

    assert resp.status_code == 200


@factory.django.mute_signals(signals.post_save)
def test_music_create(s3_resource, s3_bucket, authenticated_client, song_source):
    """Test creating a new song with file upload."""
    user, client = authenticated_client()

    # The empty form
    url = urls.reverse("music:create")
    resp = client.get(url)

    assert resp.status_code == 200

    # Adding a new song
    mp3 = Path(__file__).parent / "resources/Mysterious Lights.mp3"

    with open(mp3, "rb") as f:
        song_blob = f.read()

    url = urls.reverse("music:create")

    song_upload = SimpleUploadedFile(mp3.name, song_blob)
    resp = client.post(url, {
        "song": song_upload,
        "artist": "Bryan Teoh",
        "title": "Mysterious Lights",
        "album_name": "FreePD Music",
        "original_release_year": "",
        "source": song_source.id,
        "year": 2020,
        "tags": "synthwave",
        "Go": "Create"
    })

    assert resp.status_code == 302


@factory.django.mute_signals(signals.pre_delete)
def test_music_delete(monkeypatch_song, authenticated_client, song):
    """Test deleting a song."""
    _, client = authenticated_client()

    url = urls.reverse("music:delete", kwargs={"uuid": song[0].uuid})
    resp = client.post(url)

    assert resp.status_code == 302


def test_music_recent_songs(authenticated_client, song):
    """Test the recent songs endpoint returns successfully."""
    _, client = authenticated_client()

    url = urls.reverse("music:recent_songs")
    resp = client.get(url)

    assert resp.status_code == 200


def test_music_search_tag(authenticated_client, song, tag):
    """Test tag search returns matching songs and albums."""
    _, client = authenticated_client()

    url = urls.reverse("music:search_tag")
    resp = client.get(f"{url}?tag={tag[0].name}")

    assert resp.status_code == 200
    assert "songs_json" in resp.context
    assert "albums_json" in resp.context
    assert resp.context["tag_name"] == tag[0].name

    # Verify that the tagged song appears in results
    song_list = resp.context["song_list"]
    song_uuids = [s["uuid"] for s in song_list]
    assert str(song[0].uuid) in song_uuids


def test_mark_song_as_listened_to(authenticated_client, song):
    """Test marking a song as listened to."""
    _, client = authenticated_client()

    url = urls.reverse(
        "mark_song_as_listened_to",
        kwargs={"song_uuid": song[0].uuid}
    )
    resp = client.post(url)

    assert resp.status_code == 200


def test_music_playlist_detail(authenticated_client, playlist):
    """Test the playlist detail page renders successfully."""
    _, client = authenticated_client()

    url = urls.reverse("music:playlist_detail", kwargs={"uuid": playlist[0].uuid})
    resp = client.get(url)

    assert resp.status_code == 200


def test_extract_playlist_parameters_shared_shape():
    """Create and Update share this helper, so sort_by survives and
    exclude_albums is a boolean (regression: update used to drop sort_by)."""
    from django.http import QueryDict

    from music.views import _extract_playlist_parameters

    post = QueryDict(mutable=True)
    post.update({
        "tag": "ambient",
        "start_year": "1990",
        "sort_by": "rating",
        "rating": "",  # empty values are dropped
        "exclude_albums": "true",
    })

    params = _extract_playlist_parameters(post)

    assert params["tag"] == "ambient"
    assert params["start_year"] == "1990"
    assert params["sort_by"] == "rating"
    assert "rating" not in params
    assert params["exclude_albums"] is True


def test_music_playlist_create(authenticated_client, song):
    """Test creating a new playlist."""
    _, client = authenticated_client()

    url = urls.reverse("music:playlist_create")

    resp = client.post(url, {
        "name": "Test Playlist",
        "type": "manual",
        "tag": "django",
    })

    assert resp.status_code == 302


def test_music_playlist_update(authenticated_client, playlist):
    """Test updating a playlist's metadata."""
    _, client = authenticated_client()

    url = urls.reverse("music:playlist_update", kwargs={"uuid": playlist[0].uuid})
    resp = client.post(url, {
        "name": "Test Playlist New Name",
        "note": "New Note",
        "type": "manual",
        "tag": "django",
    })

    assert resp.status_code == 302

    updated_playlist = Playlist.objects.get(uuid=playlist[0].uuid)
    assert updated_playlist.name == "Test Playlist New Name"
    assert updated_playlist.note == "New Note"


def test_music_playlist_delete(authenticated_client, playlist):
    """Test deleting a playlist."""
    _, client = authenticated_client()

    url = urls.reverse("music:delete_playlist", kwargs={"uuid": playlist[0].uuid})
    resp = client.post(url, {
        "Go": "Confirm"
    })

    assert resp.status_code == 302


def test_music_get_playlist(authenticated_client, playlist):
    """Test retrieving playlist contents via API."""
    _, client = authenticated_client()

    url = urls.reverse("music:get_playlist", kwargs={"playlist_uuid": playlist[0].uuid})
    resp = client.get(url)
    assert resp.status_code == 200

    url = urls.reverse("music:get_playlist", kwargs={"playlist_uuid": playlist[1].uuid})
    resp = client.get(url)
    assert resp.status_code == 200


def test_music_get_playlist_includes_song_play_stats(authenticated_client, playlist):
    """Test that playlist songs include play count and last-played time."""
    _, client = authenticated_client()
    playlist_item = playlist[0].playlistitem_set.first()
    played_at = datetime.datetime(2026, 8, 1, 12, 0, 0, tzinfo=datetime.timezone.utc)
    Song.objects.filter(pk=playlist_item.song_id).update(
        times_played=4,
        last_time_played=played_at,
    )

    url = urls.reverse("music:get_playlist", kwargs={"playlist_uuid": playlist[0].uuid})
    response = client.get(url)

    assert response.status_code == 200
    songs_by_uuid = {song["uuid"]: song for song in response.json()["playlistitems"]}
    song_data = songs_by_uuid[str(playlist_item.song.uuid)]
    assert song_data["times_played"] == 4
    assert song_data["last_time_played"] == played_at.isoformat()


def test_music_sort_playlist(authenticated_client, playlist):
    """Test reordering a song within a playlist."""
    _, client = authenticated_client()

    url = urls.reverse("music:sort_playlist")
    resp = client.post(url, {
        "playlistitem_uuid": playlist[0].playlistitem_set.order_by("sort_order")[0].uuid,
        "position": 2
    })

    assert resp.status_code == 200


def test_music_search_playlists(authenticated_client, playlist):
    """Test searching playlists by name."""
    _, client = authenticated_client()

    url = urls.reverse("music:search_playlists")
    resp = client.get(f"{url}?query=playlist")

    assert resp.status_code == 200
    assert len(resp.json()) == 1
    assert resp.json()[0]["uuid"] == str(playlist[0].uuid)


def test_music_add_to_playlist(authenticated_client, playlist, song):
    """Test adding a song to a playlist."""
    _, client = authenticated_client()

    url = urls.reverse("music:add_to_playlist")
    resp = client.post(url, {
        "playlist_uuid": playlist[0].uuid,
        "song_uuid": song[2].uuid
    })

    assert resp.status_code == 201
    assert resp.json()["action"] == "added"


def test_music_dupe_song_checker(authenticated_client, song):
    """Test duplicate song detection endpoint."""
    _, client = authenticated_client()

    url = urls.reverse("music:dupe_song_checker")
    resp = client.get(f"{url}?artist=New+Artist&title=New+Title")

    assert resp.status_code == 200
    assert resp.json()["dupes"] == []

    resp = client.get(f"{url}?artist={song[0].artist}&title={song[0].title}")

    assert resp.status_code == 200
    response = resp.json()
    assert response["dupes"][0]["title"] == song[0].title
    assert response["dupes"][0]["uuid"] == str(song[0].uuid)


def test_music_recent_albums(authenticated_client):
    """Test paginated recent albums endpoint."""
    user, client = authenticated_client()

    artist = ArtistFactory(user=user)
    albums = AlbumFactory.create_batch(20, artist=artist, user=user)

    url = urls.reverse("music:recent_albums", kwargs={"page_number": 1})
    resp = client.get(url)

    assert resp.status_code == 200
    album_list = resp.json()["album_list"]
    assert len(album_list) == 9
    assert str(albums[-1].uuid) in [x["uuid"] for x in album_list]
    assert str(albums[0].uuid) not in [x["uuid"] for x in album_list]

    url = urls.reverse("music:recent_albums", kwargs={"page_number": 3})
    resp = client.get(url)

    assert resp.status_code == 200
    album_list = resp.json()["album_list"]
    assert len(album_list) == 2
    assert str(albums[-1].uuid) not in [x["uuid"] for x in album_list]
    assert str(albums[0].uuid) in [x["uuid"] for x in album_list]


def test_music_set_song_rating(authenticated_client, song):
    """Test setting a valid song rating."""
    _, client = authenticated_client()

    url = urls.reverse("music:set_song_rating")
    resp = client.post(url, {
        "song_uuid": song[0].uuid,
        "rating": 3
    })

    assert resp.status_code == 200

    updated_song = Song.objects.get(uuid=song[0].uuid)
    assert updated_song.rating == 3


# ---------------------------------------------------------------------------
# Negative / validation tests for API endpoints
# ---------------------------------------------------------------------------


def test_set_song_rating_invalid_value(authenticated_client, song):
    """Test that a non-numeric rating returns 400."""
    _, client = authenticated_client()

    url = urls.reverse("music:set_song_rating")
    resp = client.post(url, {"song_uuid": song[0].uuid, "rating": "abc"})

    assert resp.status_code == 400
    assert "detail" in resp.json()


def test_set_song_rating_out_of_range(authenticated_client, song):
    """Test that a rating outside 1-5 returns 400."""
    _, client = authenticated_client()

    url = urls.reverse("music:set_song_rating")

    resp = client.post(url, {"song_uuid": song[0].uuid, "rating": 0})
    assert resp.status_code == 400

    resp = client.post(url, {"song_uuid": song[0].uuid, "rating": 6})
    assert resp.status_code == 400


def test_set_song_rating_clear(authenticated_client, song):
    """Test that an empty rating clears the value to None."""
    _, client = authenticated_client()

    url = urls.reverse("music:set_song_rating")
    resp = client.post(url, {"song_uuid": song[0].uuid, "rating": ""})

    assert resp.status_code == 200
    updated_song = Song.objects.get(uuid=song[0].uuid)
    assert updated_song.rating is None


def test_sort_playlist_invalid_position(authenticated_client, playlist):
    """Test that a non-numeric position returns 400."""
    _, client = authenticated_client()

    url = urls.reverse("music:sort_playlist")
    resp = client.post(url, {
        "playlistitem_uuid": playlist[0].playlistitem_set.order_by("sort_order")[0].uuid,
        "position": "abc"
    })

    assert resp.status_code == 400
    assert "detail" in resp.json()


def test_search_tag_without_param(authenticated_client):
    """Test that the tag search page handles missing tag parameter gracefully."""
    _, client = authenticated_client()

    url = urls.reverse("music:search_tag")
    resp = client.get(url)

    assert resp.status_code == 200


# ---------------------------------------------------------------------------
# Authorization / user-scoping tests
# ---------------------------------------------------------------------------


def test_playlist_detail_blocked_for_other_user(authenticated_client, other_user_client, playlist):
    """Test that a user cannot view another user's playlist."""
    _, other_client = other_user_client

    url = urls.reverse("music:playlist_detail", kwargs={"uuid": playlist[0].uuid})
    resp = other_client.get(url)

    assert resp.status_code == 404


def test_playlist_update_blocked_for_other_user(authenticated_client, other_user_client, playlist):
    """Test that a user cannot update another user's playlist."""
    _, other_client = other_user_client

    url = urls.reverse("music:playlist_update", kwargs={"uuid": playlist[0].uuid})
    resp = other_client.post(url, {
        "name": "Hijacked",
        "type": "manual",
    })

    assert resp.status_code == 404


def test_album_detail_blocked_for_other_user(authenticated_client, other_user_client, song):
    """Test that a user cannot view another user's album."""
    _, other_client = other_user_client

    url = urls.reverse("music:album_detail", kwargs={"uuid": song[1].album.uuid})
    resp = other_client.get(url)

    assert resp.status_code == 404


def test_song_update_blocked_for_other_user(authenticated_client, other_user_client, song):
    """Test that a user cannot update another user's song."""
    _, other_client = other_user_client

    url = urls.reverse("music:update", kwargs={"uuid": song[1].uuid})
    resp = other_client.get(url)

    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# add_album_from_zipfile streaming
# ---------------------------------------------------------------------------


def _read_ndjson(streaming_response):
    body = b"".join(streaming_response.streaming_content).decode("utf-8")
    return [json.loads(line) for line in body.splitlines() if line]


def test_add_album_from_zipfile_streams_progress(
    s3_resource, s3_bucket, authenticated_client, song_source
):
    """Streaming view emits start, per-song progress, and a final done event."""
    _, client = authenticated_client()
    source = SongSource.objects.get(name=SongSource.DEFAULT)

    album_zip = Path(__file__).parent / "resources/test-album.zip"
    with open(album_zip, "rb") as f:
        zipfile_blob = f.read()

    url = urls.reverse("music:add_album_from_zipfile")
    resp = client.post(url, {
        "zipfile": SimpleUploadedFile("test-album.zip", zipfile_blob),
        "artist": "U2",
        "source": source.id,
        "tags": "rock",
        "songListChanges": "{}",
    })

    assert resp.status_code == 200
    assert resp["Content-Type"] == "application/x-ndjson"

    events = _read_ndjson(resp)
    assert events[0] == {"type": "start", "total": 2}
    progress = [e for e in events if e["type"] == "progress"]
    assert [e["current"] for e in progress] == [1, 2]
    assert all(e["total"] == 2 for e in progress)
    assert events[-1]["type"] == "done"
    assert events[-1]["url"].startswith("/music/album/")


def test_add_album_from_zipfile_streams_error_on_failure(
    s3_resource, s3_bucket, authenticated_client, song_source, monkeypatch
):
    """Mid-stream S3 failure ends the stream with an error event, status 200."""
    _, client = authenticated_client()
    source = SongSource.objects.get(name=SongSource.DEFAULT)

    def raise_on_upload(self, song_bytes):
        raise RuntimeError("S3 boom")

    monkeypatch.setattr(Song, "upload_song_media_to_s3", raise_on_upload)

    album_zip = Path(__file__).parent / "resources/test-album.zip"
    with open(album_zip, "rb") as f:
        zipfile_blob = f.read()

    url = urls.reverse("music:add_album_from_zipfile")
    resp = client.post(url, {
        "zipfile": SimpleUploadedFile("test-album.zip", zipfile_blob),
        "artist": "U2",
        "source": source.id,
        "songListChanges": "{}",
    })

    assert resp.status_code == 200
    events = _read_ndjson(resp)
    assert events[0]["type"] == "start"
    assert events[-1] == {"type": "error", "detail": "S3 boom"}
    assert Album.objects.count() == 0


def test_add_album_from_zipfile_missing_zip_returns_400(
    authenticated_client, song_source
):
    """Pre-stream validation: missing zipfile returns a 400 JSON response."""
    _, client = authenticated_client()
    source = SongSource.objects.get(name=SongSource.DEFAULT)

    url = urls.reverse("music:add_album_from_zipfile")
    resp = client.post(url, {"artist": "U2", "source": source.id})

    assert resp.status_code == 400
    assert "detail" in resp.json()


def test_recent_songs_includes_album_rating_plays(authenticated_client):
    from django.urls import reverse

    from music.models import Listen
    from music.tests.factories import SongFactory

    user, client = authenticated_client()
    song_no_album = SongFactory.create(user=user, album=None, rating=5)
    song_with_listens = SongFactory.create(user=user, album=None, rating=3)
    Listen.objects.create(user=user, song=song_with_listens)
    Listen.objects.create(user=user, song=song_with_listens)

    response = client.get(reverse("music:recent_songs"))
    assert response.status_code == 200
    songs_by_uuid = {str(s["uuid"]): s for s in response.json()["song_list"]}

    s_a = songs_by_uuid[str(song_no_album.uuid)]
    assert "album_title" in s_a
    assert s_a["album_title"] is None
    assert s_a["rating"] == 5
    assert s_a["plays"] == 0

    s_b = songs_by_uuid[str(song_with_listens.uuid)]
    assert s_b["plays"] == 2
    assert s_b["rating"] == 3


def test_recent_songs_includes_play_stats(authenticated_client):
    from django.urls import reverse

    from music.tests.factories import SongFactory

    user, client = authenticated_client()
    played_at = datetime.datetime(2026, 8, 1, 12, 0, 0, tzinfo=datetime.timezone.utc)
    song_played = SongFactory.create(user=user, album=None)
    Song.objects.filter(pk=song_played.pk).update(
        times_played=4,
        last_time_played=played_at,
    )
    song_unplayed = SongFactory.create(user=user, album=None)

    response = client.get(reverse("music:recent_songs"))
    assert response.status_code == 200
    songs_by_uuid = {str(s["uuid"]): s for s in response.json()["song_list"]}

    assert songs_by_uuid[str(song_played.uuid)]["times_played"] == 4
    assert songs_by_uuid[str(song_played.uuid)]["last_time_played"] == played_at.isoformat()
    assert songs_by_uuid[str(song_unplayed.uuid)]["times_played"] == 0
    assert songs_by_uuid[str(song_unplayed.uuid)]["last_time_played"] is None


def test_music_artist_detail_song_play_stats(authenticated_client, song_source):
    """Test that artist detail songs include play count and last-played time."""
    from music.tests.factories import SongFactory

    user, client = authenticated_client()

    # The artist detail song list only contains songs without an album
    artist_song = SongFactory.create(user=user, album=None)
    played_at = datetime.datetime(2026, 8, 2, 9, 30, 0, tzinfo=datetime.timezone.utc)
    Song.objects.filter(pk=artist_song.pk).update(
        times_played=7,
        last_time_played=played_at,
    )

    url = urls.reverse("music:artist_detail", kwargs={"uuid": artist_song.artist.uuid})
    resp = client.get(url)

    assert resp.status_code == 200
    songs_by_uuid = {s["uuid"]: s for s in resp.context["song_list"]}
    song_data = songs_by_uuid[str(artist_song.uuid)]
    assert song_data["times_played"] == 7
    assert song_data["last_time_played"] == played_at.isoformat()


def test_music_list_passes_dashboard_stats(authenticated_client):
    from django.urls import reverse

    from music.tests.factories import SongFactory

    user, client = authenticated_client()
    SongFactory.create(user=user)
    response = client.get(reverse("music:list"))
    assert response.status_code == 200
    assert b"data-dashboard-stats" in response.content


def test_music_list_playlists_have_type_and_parameters(authenticated_client):
    import json

    from django.urls import reverse

    from music.tests.factories import PlaylistFactory, SongFactory

    user, client = authenticated_client()
    SongFactory.create(user=user)
    p = PlaylistFactory.create(user=user, type="smart", parameters={"tag": "ambient"})

    response = client.get(reverse("music:list"))
    assert response.status_code == 200
    body = response.content.decode()
    needle = 'data-playlists="'
    start = body.index(needle) + len(needle)
    end = body.index('"', start)
    raw = body[start:end].replace("&quot;", '"')
    playlists = json.loads(raw)
    smart = next((pl for pl in playlists if pl["uuid"] == str(p.uuid)), None)
    assert smart is not None
    assert smart["type"] == "smart"
    assert smart["parameters"] == {"tag": "ambient"}


def test_update_artist_image_from_url(authenticated_client, song, monkeypatch):
    """Posting an image_url delegates to the URL-fetch service and returns 200."""
    _, client = authenticated_client()
    artist = song[1].artist

    captured = {}
    monkeypatch.setattr(
        "music.views.upload_artist_image_from_url",
        lambda uuid, url: captured.update(uuid=uuid, url=url),
    )

    url = urls.reverse("music:update_artist_image")
    resp = client.post(url, {
        "artist_uuid": str(artist.uuid),
        "image_url": "https://example.com/pic.jpg",
    })

    assert resp.status_code == 200
    assert captured == {"uuid": str(artist.uuid), "url": "https://example.com/pic.jpg"}


def test_update_artist_image_from_url_rejects_unsafe(authenticated_client, song, monkeypatch):
    """An unsafe URL (SSRF guard tripped) returns a 400 rather than 500."""
    from lib.util import UnsafeURLError

    _, client = authenticated_client()
    artist = song[1].artist

    def raise_unsafe(uuid, url):
        raise UnsafeURLError("blocked")

    monkeypatch.setattr("music.views.upload_artist_image_from_url", raise_unsafe)

    url = urls.reverse("music:update_artist_image")
    resp = client.post(url, {
        "artist_uuid": str(artist.uuid),
        "image_url": "http://169.254.169.254/latest/meta-data/",
    })

    assert resp.status_code == 400


def test_update_artist_image_requires_image_or_url(authenticated_client, song):
    """Posting neither a file nor a URL returns a 400."""
    _, client = authenticated_client()
    artist = song[1].artist

    url = urls.reverse("music:update_artist_image")
    resp = client.post(url, {"artist_uuid": str(artist.uuid)})

    assert resp.status_code == 400
