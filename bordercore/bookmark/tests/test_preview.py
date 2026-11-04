"""Real HTML extraction and bounded, public-only preview fetches."""

from unittest.mock import Mock

import pytest
import requests

from django.core.exceptions import ValidationError

from bookmark.preview import fetch_link_preview, public_url
from lib.util import UnsafeURLError, fetch_url_safely


def test_extract_relative_og_image_and_description(monkeypatch):
    response = Mock(content=b'<html><title>Fallback</title><meta property="og:title" content="Article &amp; ideas"><meta property="og:image" content="../hero.jpg"><meta name="description" content="Useful details"></html>', url="https://example.com/articles/page", headers={"Content-Type": "text/html"})
    fetch = Mock(return_value=response)
    monkeypatch.setattr("bookmark.preview.fetch_url_safely", fetch)
    monkeypatch.setattr("bookmark.preview._assert_public_host", Mock())
    preview = fetch_link_preview("https://example.com/articles/page")
    assert preview["title"] == "Article & ideas"
    assert preview["description"] == "Useful details"
    assert preview["image_url"] == "https://example.com/hero.jpg"
    assert preview["fetched_at"]
    assert fetch.call_args.kwargs["max_bytes"] == 2 * 1024 * 1024


@pytest.mark.parametrize("image", ["javascript:alert(1)", "data:image/svg+xml,bad", "http://127.0.0.1/image.png"])
def test_unsafe_preview_images_are_discarded(monkeypatch, image):
    response = Mock(content=f'<html><title>Article</title><meta property="og:image" content="{image}"></html>'.encode(), url="https://example.com", headers={})
    monkeypatch.setattr("bookmark.preview.fetch_url_safely", Mock(return_value=response))
    monkeypatch.setattr("bookmark.preview._assert_public_host", Mock(side_effect=UnsafeURLError("Private")))
    assert fetch_link_preview("https://example.com")["image_url"] == ""


def test_twitter_fallback(monkeypatch):
    response = Mock(content=b'<html><meta name="twitter:title" content="Twitter title"><meta name="twitter:image" content="/cover.png"><meta name="twitter:description" content="Summary"></html>', url="https://example.com", headers={})
    monkeypatch.setattr("bookmark.preview.fetch_url_safely", Mock(return_value=response))
    monkeypatch.setattr("bookmark.preview._assert_public_host", Mock())
    preview = fetch_link_preview("https://example.com")
    assert preview["title"] == "Twitter title"
    assert preview["image_url"] == "https://example.com/cover.png"


def test_public_url_rejects_credentials():
    with pytest.raises(ValidationError):
        public_url("https://user:password@example.com/page")


def test_bounded_fetch_closes_oversized_response(monkeypatch):
    response = Mock(is_redirect=False, is_permanent_redirect=False)
    response.iter_content.return_value = [b"1234", b"5678"]
    session = Mock()
    session.get.return_value = response
    monkeypatch.setattr("lib.util.requests.Session", Mock(return_value=session))
    monkeypatch.setattr("lib.util._assert_public_host", Mock())
    with pytest.raises(requests.RequestException, match="too large"):
        fetch_url_safely("https://example.com", max_bytes=5)
    response.close.assert_called_once()
    assert session.get.call_args.kwargs["stream"] is True


def test_bounded_fetch_returns_content(monkeypatch):
    response = requests.Response()
    response.status_code = 200
    response.raw = Mock()
    response.iter_content = Mock(return_value=[b"hello", b" world"])
    session = Mock()
    session.get.return_value = response
    monkeypatch.setattr("lib.util.requests.Session", Mock(return_value=session))
    monkeypatch.setattr("lib.util._assert_public_host", Mock())
    assert fetch_url_safely("https://example.com", max_bytes=20).content == b"hello world"


def test_private_redirect_checked_before_request(monkeypatch):
    redirect = Mock(is_redirect=True, headers={"Location": "http://127.0.0.1/secret"})
    session = Mock()
    session.get.return_value = redirect
    monkeypatch.setattr("lib.util.requests.Session", Mock(return_value=session))
    check = Mock(side_effect=[None, UnsafeURLError("Private")])
    monkeypatch.setattr("lib.util._assert_public_host", check)
    with pytest.raises(UnsafeURLError):
        fetch_url_safely("https://example.com", max_bytes=100)
    assert session.get.call_count == 1
    redirect.close.assert_called_once()
