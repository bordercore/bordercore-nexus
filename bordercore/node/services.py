"""
Node services.

Provides helpers for querying a user's nodes and maintaining their layout
structure.
"""
from typing import Any
from uuid import UUID

from django.apps import apps
from django.db import transaction
from django.db.models import Case, Count, F, IntegerField, Q, When, Window
from django.db.models.functions import RowNumber
from django.db.models.query import QuerySet


def _layout_uuid(item: dict[str, Any], key: str) -> str:
    """Return the normalized UUID stored under ``key``, or "" if it is invalid."""
    try:
        return str(UUID(str(item.get(key, ""))))
    except ValueError:
        return ""


# Layout component type -> content-count bucket for items placed directly on a node.
DIRECT_CONTENT_TYPES = {"image": "images", "bookmark": "bookmarks", "note": "notes", "drill": "drills"}


def populate_node_content_counts(nodes: QuerySet, user: Any) -> None:
    """Attach per-type ``content_counts`` to each node for the list page rings.

    Direct image, bookmark, note and drill components count once each.
    Collection members count by kind: image files as images, bookmarks as
    bookmarks and note blobs as notes; other files have no bucket. Todos come
    from the ``todo_count`` annotation. One aggregate query covers every
    referenced collection, and only the owner's objects are counted.
    """
    from collection.models import CollectionObject
    from lib.util import IMAGE_EXTENSIONS

    node_collections = {
        node.pk: {
            uuid for col in node.layout or [] for item in col
            if item.get("type") == "collection" and (uuid := _layout_uuid(item, "uuid"))
        }
        for node in nodes
    }
    collection_ids = set().union(*node_collections.values()) if node_collections else set()

    member_counts: dict[str, dict[str, int]] = {}
    if collection_ids:
        image_regex = r"\.(" + "|".join(sorted(IMAGE_EXTENSIONS)) + r")$"
        rows = CollectionObject.objects.filter(
            collection__user=user, collection__uuid__in=collection_ids,
        ).order_by().values("collection__uuid").annotate(
            images=Count("pk", filter=Q(blob__user=user, blob__is_note=False, blob__file__iregex=image_regex)),
            bookmarks=Count("pk", filter=Q(bookmark__user=user)),
            notes=Count("pk", filter=Q(blob__user=user, blob__is_note=True)),
        )
        for row in rows:
            member_counts[str(row["collection__uuid"])] = row

    for node in nodes:
        counts = {"images": 0, "bookmarks": 0, "notes": 0, "drills": 0, "todos": node.todo_count}
        for col in node.layout or []:
            for item in col:
                if bucket := DIRECT_CONTENT_TYPES.get(item.get("type", "")):
                    counts[bucket] += 1
        for collection_uuid in node_collections[node.pk]:
            if members := member_counts.get(collection_uuid):
                for bucket in ("images", "bookmarks", "notes"):
                    counts[bucket] += members[bucket]
        node.content_counts = counts


def populate_node_backgrounds(nodes: QuerySet, user: Any) -> None:
    """Choose stable member previews in bulk without fetching any remote pages.

    Prefer direct media, then direct bookmarks, then collection members. Keep
    a few alternatives so a missing thumbnail does not leave a broken image.
    All referenced objects must belong to the node owner.
    """
    from blob.models import Blob
    from bookmark.models import Bookmark
    from bookmark.preview import display_url
    from collection.models import CollectionObject

    reference = _layout_uuid

    items = [item for node in nodes for col in node.layout or [] for item in col]
    image_ids = {reference(item, "image_uuid") for item in items if item.get("type") == "image"} - {""}
    bookmark_ids = {reference(item, "bookmark_uuid") for item in items if item.get("type") == "bookmark"} - {""}
    collection_ids = {reference(item, "uuid") for item in items if item.get("type") == "collection"} - {""}
    images = {str(b.uuid): b for b in Blob.objects.filter(user=user, uuid__in=image_ids).only("uuid", "file", "data")}
    bookmarks = {str(b.uuid): b for b in Bookmark.objects.filter(user=user, uuid__in=bookmark_ids).only("uuid", "url", "data")}

    def bookmark_images(bookmark: Bookmark, options: dict[str, Any]) -> list[str]:
        preview = (bookmark.data or {}).get("link_preview") or {}
        covers = [options.get("image_url", ""), preview.get("image_url", "")]
        if options.get("display") == "snapshot":
            covers.insert(0, bookmark.cover_url)
        return [url for value in [*covers, bookmark.thumbnail_url, bookmark.cover_url] if (url := display_url(value))]

    # At most three members per collection, independent of collection size.
    members = CollectionObject.objects.filter(
        collection__user=user, collection__uuid__in=collection_ids,
    ).filter(
        (Q(blob__user=user) & ~Q(blob__file="")) | Q(bookmark__user=user)
    ).annotate(
        preview_rank=Window(
            expression=RowNumber(), partition_by=[F("collection_id")],
            order_by=[
                Case(When(blob__isnull=False, then=0), default=1, output_field=IntegerField()).asc(),
                F("sort_order").asc(), F("pk").asc(),
            ],
        )
    ).filter(preview_rank__lte=3).select_related("collection", "blob", "bookmark").only(
        "collection__uuid", "blob__uuid", "blob__file", "blob__data",
        "bookmark__uuid", "bookmark__url", "bookmark__data",
    ).order_by("collection_id", "preview_rank")
    collection_images: dict[str, list[str]] = {}
    for member in members:
        if member.collection is None:
            continue
        if member.blob:
            urls = [member.blob.get_cover_url(size="small")]
        elif member.bookmark:
            urls = bookmark_images(member.bookmark, {})
        else:
            continue
        collection_images.setdefault(str(member.collection.uuid), []).extend(urls)

    for node in nodes:
        candidates: list[str] = []
        layout_items = [item for col in node.layout or [] for item in col]
        for item in layout_items:
            if item.get("type") == "image" and (blob := images.get(reference(item, "image_uuid"))):
                candidates.append(blob.get_cover_url(size="small"))
        for item in layout_items:
            if item.get("type") == "bookmark" and (bookmark := bookmarks.get(reference(item, "bookmark_uuid"))):
                candidates.extend(bookmark_images(bookmark, item.get("options") or {}))
        for item in layout_items:
            if item.get("type") == "collection":
                candidates.extend(collection_images.get(reference(item, "uuid"), []))
        node.background_images = list(dict.fromkeys(candidates))[:5]


def get_node_list(user: Any) -> QuerySet:
    """Return the user's nodes with counts and representative member images.

    The queryset is eagerly evaluated to compute ``collection_count``
    from each node's JSON layout in Python.

    Args:
        user: Authenticated user instance used to filter nodes.

    Returns:
        An evaluated queryset of nodes annotated with ``todo_count``,
        ``collection_count``, ``background_images`` and ``content_counts``,
        ordered by most recently modified.
    """

    Node = apps.get_model("node", "Node")

    nodes = Node.objects.filter(
        user=user
    ).annotate(
        todo_count=Count("todos")
    ).order_by(
        "-is_pinned",
        "-modified",
    )

    for node in nodes:
        node.collection_count = len([
            True
            for sublist in node.layout or []
            for val in sublist
            if "uuid" in val
            and val["type"] == "collection"
        ])

    populate_node_backgrounds(nodes, user)
    populate_node_content_counts(nodes, user)
    return nodes


def delete_note_from_nodes(user: Any, note_uuid: UUID | str) -> None:
    """Remove a deleted note from all node layouts for the user.

    This cleans up references to the note's UUID inside each node's
    layout structure.

    Args:
        user: Authenticated user instance used to filter nodes.
        note_uuid: UUID of the note to remove (as a UUID or string).
    """

    Node = apps.get_model("node", "Node")

    with transaction.atomic():
        for node in Node.objects.filter(user=user):
            changed = False
            layout = node.layout or []
            for i, col in enumerate(layout):
                temp_layout = [x for x in col if "uuid" not in x or x["uuid"] != str(note_uuid)]
                if layout[i] != temp_layout:
                    changed = True
                layout[i] = temp_layout

            if changed:
                node.layout = layout
                node.save()
