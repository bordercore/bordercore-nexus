"""Extract reusable link-card metadata from public web pages."""

from urllib.parse import urljoin, urlparse

import requests
from lxml import etree, html

from django.core.exceptions import ValidationError
from django.core.validators import URLValidator
from django.utils import timezone

from lib.util import UnsafeURLError, _assert_public_host, fetch_url_safely


def public_url(value: str) -> str:
    """Validate a public HTTP(S) destination before requesting a preview."""
    URLValidator(schemes=["http", "https"])(value)
    parsed = urlparse(value)
    if parsed.username or parsed.password:
        raise ValidationError("URLs containing credentials are not supported.")
    _assert_public_host(parsed.hostname)
    return value


def display_url(value: str) -> str:
    """Allow only HTTP(S) URLs in rendered links and images, without doing I/O."""
    try:
        URLValidator(schemes=["http", "https"])(value)
        parsed = urlparse(value)
        return "" if parsed.username or parsed.password else value
    except (ValidationError, ValueError, TypeError):
        return ""


def fetch_link_preview(url: str) -> dict[str, str]:
    """Extract title, description and a representative image; never execute HTML.

    Unsafe destinations fail closed. Ordinary unavailable pages can still be
    saved by callers using the URL as their title and the screenshot fallback.
    """
    response = fetch_url_safely(
        url, headers={"User-Agent": "Bordercore/1.0"}, timeout=8,
        max_redirects=3, max_bytes=2 * 1024 * 1024,
    )
    response.raise_for_status()
    if "html" not in response.headers.get("Content-Type", "text/html").lower():
        raise ValueError("This page does not provide an HTML preview.")
    doc = html.fromstring(response.content)
    metadata: dict[str, str] = {}
    for tag in doc.xpath("//meta[@content]"):
        key = (tag.get("property") or tag.get("name") or "").lower()
        metadata.setdefault(key, tag.get("content", "").strip())
    image = metadata.get("og:image") or metadata.get("twitter:image") or ""
    image_url = display_url(urljoin(response.url, image)) if image else ""
    if image_url:
        try:
            public_url(image_url)
        except (UnsafeURLError, ValidationError, ValueError):
            image_url = ""
    return {
        "title": (metadata.get("og:title") or metadata.get("twitter:title")
                  or doc.xpath("string(//title)").strip() or url)[:1000],
        "description": (metadata.get("og:description") or metadata.get("twitter:description")
                        or metadata.get("description") or "")[:2000],
        "image_url": image_url,
        "fetched_at": timezone.now().isoformat(),
    }


PREVIEW_ERRORS = (requests.RequestException, etree.LxmlError, ValueError)
