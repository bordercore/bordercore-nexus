"""Tag-based drill components and their current spaced-repetition statistics."""

import uuid
from typing import Any, cast
from urllib.parse import urlencode

from rest_framework import serializers
from rest_framework.decorators import api_view
from rest_framework.request import Request
from rest_framework.response import Response

from django.contrib.auth.models import User
from django.db import transaction
from django.http import Http404
from django.urls import reverse

from drill.models import Question
from lib.mixins import get_user_object_or_404
from node.models import Node, default_layout
from tag.models import Tag


def populate_drill_info(node: Node) -> None:
    """Hydrate all drill cards in a node using owner-scoped batch statistics."""
    cards = [item for col in node.layout or [] for item in col if item.get("type") == "drill"]
    if not cards:
        return
    tag_ids = {item.get("tag_id") for item in cards if type(item.get("tag_id")) is int}
    tags = {tag.pk: tag for tag in Tag.objects.filter(user=node.user, pk__in=tag_ids)}
    stats = {
        row["name"]: row
        for row in Question.objects._batch_tag_progress(node.user, [tag.name for tag in tags.values()])
    }
    intervals = list(node.user.userprofile.drill_intervals or [])
    for card in cards:
        card["drill"] = None
        tag = tags.get(card.get("tag_id")) if type(card.get("tag_id")) is int else None
        if tag is None:
            continue
        row = stats[tag.name]
        study_url = reverse("drill:list")
        if row["count"]:
            study_url = reverse("drill:start_study_session") + "?" + urlencode({
                "study_method": "tag", "tags": tag.name,
                "filter": "review" if row["todo"] else "all",
            })
        card["drill"] = {
            "name": tag.name, "total": row["count"], "due": row["todo"],
            "retained": row["progress"], "intervals": intervals, "study_url": study_url,
            "study_setup_url": reverse("drill:list") + "?" + urlencode({"study_tag": tag.name}),
        }


def find_drill(node: Node, component_uuid: str) -> dict[str, Any]:
    """Find a drill component in an authorized node."""
    for column in node.layout or []:
        for item in column:
            if item.get("type") == "drill" and item.get("uuid") == component_uuid:
                return item
    raise Http404("Drill card not found")


class DrillInput(serializers.Serializer):
    """Validate an add or edit operation for a tag-based drill card."""

    node_uuid = serializers.UUIDField()
    uuid = serializers.UUIDField(required=False)
    tag_id = serializers.IntegerField(min_value=1)


@api_view(["POST"])
def save_drill(request: Request) -> Response:
    """Attach a tag-based drill or change the tag on an existing component."""
    serializer = DrillInput(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    user = cast(User, request.user)
    with transaction.atomic():
        node = get_user_object_or_404(user, Node.objects.select_for_update(), uuid=data["node_uuid"])
        tag = get_user_object_or_404(user, Tag, pk=data["tag_id"])
        if data.get("uuid"):
            find_drill(node, str(data["uuid"]))["tag_id"] = tag.pk
        else:
            layout = node.layout or default_layout()
            layout[0].insert(0, {"type": "drill", "uuid": str(uuid.uuid4()), "tag_id": tag.pk})
            node.layout = layout
        node.save(update_fields=["layout", "modified"])
    return Response({"layout": node.get_layout()})


@api_view(["GET"])
def search_drill_tags(request: Request) -> Response:
    """Offer the user's tags, including tags that do not yet have questions."""
    query = request.query_params.get("query", "").strip()[:200]
    tags = Tag.objects.filter(user=request.user, name__icontains=query).order_by("name")[:20]
    return Response([{"id": tag.pk, "name": tag.name} for tag in tags])


class DrillInfoInput(serializers.Serializer):
    """Validate the node and component identities for a statistics refresh."""

    node_uuid = serializers.UUIDField()
    uuid = serializers.UUIDField()


@api_view(["GET"])
def drill_info(request: Request) -> Response:
    """Return current statistics without changing the layout or starting a session."""
    serializer = DrillInfoInput(data=request.query_params)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    node = get_user_object_or_404(request.user, Node, uuid=data["node_uuid"])
    card = find_drill(node, str(data["uuid"]))
    populate_drill_info(node)
    return Response({"drill": card["drill"]})
