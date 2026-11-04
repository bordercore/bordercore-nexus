"""Tag-based drill cards use current, owner-scoped review statistics."""

import json
import uuid
from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import pytest

from django.urls import reverse
from django.utils import timezone

from accounts.tests.factories import UserFactory
from drill.models import Question
from node.tests.factories import NodeFactory
from tag.models import Tag

pytestmark = pytest.mark.django_db


@pytest.fixture
def setup_drill(client):
    user = UserFactory()
    user.userprofile.drill_intervals = [1, 3, 7, 14]
    user.userprofile.save(update_fields=["drill_intervals"])
    client.force_login(user)
    node = NodeFactory(user=user)
    tag = Tag.objects.create(user=user, name="6502 opcodes")
    return user, node, tag


def add_question(user, tag, **kwargs):
    question = Question.objects.create(user=user, question="Question", answer="Answer", **kwargs)
    question.tags.add(tag)
    return question


def save(client, node, tag, **kwargs):
    return client.post(reverse("node:save_drill"), {"node_uuid": node.uuid, "tag_id": tag.pk, **kwargs})


def test_add_card_with_live_progress_and_reload(client, setup_drill):
    user, node, tag = setup_drill
    now = timezone.now()
    add_question(user, tag)  # never reviewed, due
    add_question(user, tag, last_reviewed=now - timedelta(days=2))  # overdue
    for _ in range(3):
        add_question(user, tag, last_reviewed=now, interval=timedelta(days=3))
    add_question(user, tag, is_disabled=True)
    response = save(client, node, tag)
    assert response.status_code == 200
    card = json.loads(response.json()["layout"])[0][0]
    assert card["type"] == "drill"
    assert card["tag_id"] == tag.pk
    assert card["drill"] == {
        "name": tag.name, "total": 5, "due": 2, "retained": 60,
        "intervals": [1, 3, 7, 14],
        "study_setup_url": reverse("drill:list") + "?study_tag=6502+opcodes",
        "study_url": reverse("drill:start_study_session") + "?study_method=tag&tags=6502+opcodes&filter=review",
    }
    node.refresh_from_db()
    assert "drill" not in node.layout[0][0]  # derived statistics are not the source of truth
    assert json.loads(node.get_layout())[0][0] == card
    response = client.get(reverse("node:detail", kwargs={"uuid": node.uuid}))
    assert response.context["layout_data"][0][0]["drill"] == card["drill"]


def test_change_tag_and_detach_preserve_questions(client, setup_drill):
    user, node, tag = setup_drill
    question = add_question(user, tag)
    original = json.loads(save(client, node, tag).json()["layout"])[0][0]
    replacement = Tag.objects.create(user=user, name="assembly")
    changed = save(client, node, replacement, uuid=original["uuid"])
    card = json.loads(changed.json()["layout"])[0][0]
    assert card["uuid"] == original["uuid"]
    assert card["tag_id"] == replacement.pk
    assert card["drill"]["name"] == "assembly"
    response = client.post(reverse("node:remove_component"), {"node_uuid": node.uuid, "uuid": card["uuid"]})
    assert response.status_code == 200
    assert Question.objects.filter(pk=question.pk).exists()
    assert Tag.objects.filter(pk__in=[tag.pk, replacement.pk]).count() == 2
    assert all(item.get("type") != "drill" for col in json.loads(response.json()["layout"]) for item in col)


def test_refresh_updates_stats_without_starting_session_or_changing_node(client, setup_drill):
    user, node, tag = setup_drill
    question = add_question(user, tag)
    card = json.loads(save(client, node, tag).json()["layout"])[0][0]
    node.refresh_from_db()
    modified = node.modified
    Question.objects.filter(pk=question.pk).update(last_reviewed=timezone.now(), interval=timedelta(days=7))
    response = client.get(reverse("node:drill_info"), {"node_uuid": node.uuid, "uuid": card["uuid"]})
    assert response.status_code == 200
    assert response.json()["drill"]["due"] == 0
    assert response.json()["drill"]["retained"] == 100
    assert parse_qs(urlparse(response.json()["drill"]["study_url"]).query)["filter"] == ["all"]
    node.refresh_from_db()
    assert node.modified == modified
    assert "drill_study_session" not in client.session


def test_empty_tag_is_valid_and_zero_progress(client, setup_drill):
    _, node, tag = setup_drill
    response = save(client, node, tag)
    assert response.status_code == 200
    info = json.loads(response.json()["layout"])[0][0]["drill"]
    assert (info["total"], info["due"], info["retained"]) == (0, 0, 0)
    assert info["study_url"] == reverse("drill:list")


def test_renamed_tag_and_encoded_study_link(client, setup_drill):
    user, node, tag = setup_drill
    add_question(user, tag)
    save(client, node, tag)
    tag.name = "c & assembly / cpu"
    tag.save()
    node.refresh_from_db()
    info = json.loads(node.get_layout())[0][0]["drill"]
    assert info["name"] == tag.name
    assert parse_qs(urlparse(info["study_url"]).query)["tags"] == [tag.name]


def test_deleted_tag_displays_unavailable(client, setup_drill):
    _, node, tag = setup_drill
    save(client, node, tag)
    tag.delete()
    node.refresh_from_db()
    assert json.loads(node.get_layout())[0][0]["drill"] is None


def test_foreign_tags_nodes_and_questions_are_not_exposed(client, setup_drill):
    user, node, tag = setup_drill
    other = UserFactory(username="other-owner")
    foreign_tag = Tag.objects.create(user=other, name="secret tag")
    foreign_node = NodeFactory(user=other)
    assert save(client, node, foreign_tag).status_code == 404
    assert save(client, foreign_node, tag).status_code == 404
    assert client.get(reverse("node:search_drill_tags"), {"query": "secret"}).json() == []
    add_question(other, tag)  # even malformed cross-owner associations must not count
    response = save(client, node, tag)
    assert json.loads(response.json()["layout"])[0][0]["drill"]["total"] == 0
    node.layout = [[{"type": "drill", "uuid": str(uuid.uuid4()), "tag_id": foreign_tag.pk, "drill": {"name": "stale"}}], [], []]
    assert json.loads(node.get_layout())[0][0]["drill"] is None


def test_statistics_are_batched_for_multiple_cards(setup_drill, django_assert_num_queries):
    user, node, tag = setup_drill
    add_question(user, tag)
    node.layout = [[{"type": "drill", "uuid": str(uuid.uuid4()), "tag_id": tag.pk} for _ in range(10)], [], []]
    with django_assert_num_queries(2):
        node.populate_drill_info()
    assert all(card["drill"]["due"] == 1 for card in node.layout[0])


@pytest.mark.parametrize("payload", [{}, {"tag_id": -1}, {"tag_id": "not a tag"}, {"uuid": "bad"}])
def test_invalid_input(client, setup_drill, payload):
    _, node, tag = setup_drill
    values = {"node_uuid": str(node.uuid), "tag_id": tag.pk, **payload}
    if not payload:
        del values["tag_id"]
    response = client.post(reverse("node:save_drill"), values)
    assert response.status_code == 400


def test_unknown_component_and_unauthenticated_access(client, setup_drill):
    _, node, tag = setup_drill
    missing = str(uuid.uuid4())
    assert save(client, node, tag, uuid=missing).status_code == 404
    assert client.get(reverse("node:drill_info"), {"node_uuid": node.uuid, "uuid": missing}).status_code == 404
    client.logout()
    assert save(client, node, tag).status_code in (401, 403)
    assert client.get(reverse("node:search_drill_tags")).status_code in (401, 403)


def test_study_setup_link_prefills_owned_tag_without_changing_session(client, setup_drill):
    user, node, tag = setup_drill
    tag.name = "c & assembly / cpu"
    tag.save()
    question = add_question(user, tag)
    session = client.session
    original = {"type": "tag", "tag": "existing session", "list": [str(question.uuid)], "current": str(question.uuid)}
    session["drill_study_session"] = original
    session.save()
    card = json.loads(save(client, node, tag).json()["layout"])[0][0]
    url = card["drill"]["study_setup_url"]
    assert parse_qs(urlparse(url).query) == {"study_tag": [tag.name]}
    response = client.get(url)
    assert response.status_code == 200
    assert response.context["payload"]["initialStudyTag"] == tag.name
    assert client.session["drill_study_session"] == original


def test_study_setup_ignores_missing_or_foreign_tags(client, setup_drill):
    foreign = Tag.objects.create(user=UserFactory(username="foreign-study"), name="private topic")
    for name in [foreign.name, "missing tag"]:
        response = client.get(reverse("drill:list"), {"study_tag": name})
        assert response.status_code == 200
        assert response.context["payload"]["initialStudyTag"] is None
        assert "drill_study_session" not in client.session
