"""Owner-scoped bookmark cards stored in node layouts."""

import uuid
from typing import Any, cast

from rest_framework import serializers
from rest_framework.decorators import api_view
from rest_framework.request import Request
from rest_framework.response import Response

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.http import Http404
from django.utils import timezone

from bookmark.models import Bookmark
from bookmark.preview import PREVIEW_ERRORS, fetch_link_preview, public_url
from bookmark.services import (publish_bookmark_screenshot,
                               save_bookmark_with_tags)
from lib.mixins import get_user_object_or_404
from lib.util import UnsafeURLError
from node.models import Node, default_layout


class BookmarkCardInput(serializers.Serializer):
    """Validate the card identity and editable presentation fields."""

    node_uuid = serializers.UUIDField()
    uuid = serializers.UUIDField(required=False)
    bookmark_uuid = serializers.UUIDField(required=False)
    url = serializers.URLField(max_length=1000, required=False)
    title = serializers.CharField(max_length=1000, allow_blank=True, default="")
    description = serializers.CharField(max_length=2000, allow_blank=True, default="")
    image_url = serializers.URLField(max_length=2000, allow_blank=True, default="")
    note = serializers.CharField(max_length=5000, allow_blank=True, default="")
    display = serializers.ChoiceField(choices=["cover", "snapshot"], default="cover")


def find_card(node: Node, component_uuid: str) -> dict[str, Any]:
    """Find a bookmark component in the already-authorized node."""
    for column in node.layout or []:
        for item in column:
            if item.get("type") == "bookmark" and item.get("uuid") == component_uuid:
                return item
    raise Http404("Bookmark card not found")


@api_view(["GET"])
def search_bookmarks(request: Request) -> Response:
    """Search only the current user's library for the card picker."""
    query = request.GET.get("query", "").strip()[:200]
    bookmarks = Bookmark.objects.filter(user=request.user)
    if query:
        bookmarks = bookmarks.filter(Q(name__icontains=query) | Q(url__icontains=query))
    return Response([
        {"uuid": str(b.uuid), "name": b.name, "url": b.url}
        for b in bookmarks.order_by("-created")[:20]
    ])


@api_view(["POST"])
def save_bookmark(request: Request) -> Response:
    """Create/attach a bookmark, or edit just this card's presentation."""
    serializer = BookmarkCardInput(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    user = cast(User, request.user)
    node = get_user_object_or_404(user, Node, uuid=data["node_uuid"])
    component_uuid = str(data["uuid"]) if data.get("uuid") else ""
    bookmark = None
    if component_uuid:
        card = find_card(node, component_uuid)
        bookmark = get_user_object_or_404(user, Bookmark, uuid=card["bookmark_uuid"])
    elif data.get("bookmark_uuid"):
        bookmark = get_user_object_or_404(user, Bookmark, uuid=data["bookmark_uuid"])
    elif data.get("url"):
        bookmark = Bookmark.objects.filter(user=user, url=data["url"]).first()
    else:
        return Response({"detail": "Paste a URL or choose a bookmark."}, status=400)

    preview = None
    warning = ""
    try:
        if data["image_url"]:
            public_url(data["image_url"])
        if not component_uuid and (bookmark is None or not (bookmark.data or {}).get("link_preview")):
            url = bookmark.url if bookmark else data["url"]
            public_url(url)
            try:
                preview = fetch_link_preview(url)
            except PREVIEW_ERRORS:
                warning = "Page details were unavailable. You can edit the card or refresh its preview later."
    except (UnsafeURLError, ValidationError, ValueError):
        return Response({"detail": "Use a public HTTP or HTTPS URL without credentials."}, status=400)

    with transaction.atomic():
        node = get_user_object_or_404(user, Node.objects.select_for_update(), uuid=data["node_uuid"])
        if bookmark is None:
            bookmark = Bookmark(
                user=user, url=data["url"],
                name=data["title"] or (preview or {}).get("title") or data["url"],
                data={"link_preview": preview, "snapshot_requested_at": timezone.now().isoformat()},
            )
            save_bookmark_with_tags(bookmark, [])
        elif preview is not None:
            bookmark = get_user_object_or_404(user, Bookmark.objects.select_for_update(), pk=bookmark.pk)
            bookmark.data = {**(bookmark.data or {}), "link_preview": preview}
            bookmark.save(update_fields=["data"])

        options = {key: data[key] for key in ("title", "description", "image_url", "note", "display")}
        if component_uuid:
            find_card(node, component_uuid)["options"] = options
        else:
            layout = node.layout or default_layout()
            layout[0].insert(0, {
                "type": "bookmark", "uuid": str(uuid.uuid4()),
                "bookmark_uuid": str(bookmark.uuid), "options": options,
            })
            node.layout = layout
        node.save(update_fields=["layout", "modified"])
    return Response({"layout": node.get_layout(), "warning": warning})


class RefreshInput(serializers.Serializer):
    """Validate the node and component identities for a refresh."""

    node_uuid = serializers.UUIDField()
    uuid = serializers.UUIDField()


@api_view(["POST"])
def refresh_bookmark(request: Request) -> Response:
    """Refresh shared page metadata and request a fresh stored screenshot."""
    serializer = RefreshInput(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    user = cast(User, request.user)
    node = get_user_object_or_404(user, Node, uuid=data["node_uuid"])
    card = find_card(node, str(data["uuid"]))
    bookmark = get_user_object_or_404(user, Bookmark, uuid=card["bookmark_uuid"])
    preview = None
    warning = ""
    try:
        public_url(bookmark.url)
        try:
            preview = fetch_link_preview(bookmark.url)
        except PREVIEW_ERRORS:
            warning = "Page details could not be refreshed. The previous details have been kept."
    except (UnsafeURLError, ValidationError, ValueError):
        return Response({"detail": "This URL cannot be previewed safely."}, status=400)

    publish_bookmark_screenshot(bookmark.url, str(bookmark.uuid))
    with transaction.atomic():
        bookmark = get_user_object_or_404(user, Bookmark.objects.select_for_update(), pk=bookmark.pk)
        bookmark.data = {
            **(bookmark.data or {}),
            "snapshot_requested_at": timezone.now().isoformat(),
        }
        if preview is not None:
            bookmark.data["link_preview"] = preview
        bookmark.save(update_fields=["data"])
    node.refresh_from_db(fields=["layout"])
    return Response({"layout": node.get_layout(), "warning": warning})
