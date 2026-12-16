"""The phone and ZIP must share identities and account-level source choices."""
from uuid import uuid4

import pytest
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from django.contrib.auth.models import User

from quantified_self import apple_health, healthkit
from quantified_self.models import (BloodPressureReading, ImportBatch,
                                    StepReading, WeightReading)

from .test_apple_health import export, pressure, record
from .test_sleep import apple_sleep

ENDPOINT = "/quantified-self/apple-health/device/"


@pytest.fixture
def owner(db):
    return User.objects.create_user(username="healthkit-owner")


@pytest.fixture
def client(owner):
    client = APIClient()
    token = Token.objects.create(user=owner)
    client.credentials(HTTP_AUTHORIZATION=f"Token {token.key}")
    return client


def pair(kind="weight", source="Scale"):
    return {"kind": kind, "source": apple_health.source_name(source)}


def payload(records=None, **kwargs):
    return {"session_id": str(uuid4()), "selection": [pair()], "available": [pair()],
            "records": [record()] if records is None else records, "complete": False, **kwargs}


def finish(client, data):
    return client.post(ENDPOINT, {**data, "records": [], "complete": True}, format="json")


def zip_import(owner, records, selection):
    preview = apple_health.preview(owner, export(records))
    return apple_health.commit(owner, ImportBatch.objects.get(uuid=preview["uuid"]), selection=selection)


def test_token_authenticated_upload_and_retries(client, owner):
    data = payload()
    first = client.post(ENDPOINT, data, format="json")
    assert first.status_code == 200
    assert first.json()["imported"] == 1
    assert client.post(ENDPOINT, data, format="json").json() == first.json()
    assert WeightReading.objects.count() == 1
    assert not apple_health.remembered_selection(owner)  # not until completion
    completed = finish(client, data)
    assert completed.status_code == 200
    assert completed.json()["imported"] == 1
    assert completed.json()["selection"] == [pair()]
    assert client.get(ENDPOINT).json()["selection"] == [pair()]
    assert completed["Cache-Control"] == "no-store"
    assert finish(client, data).json() == completed.json()


def test_zip_and_device_deduplicate_in_both_directions(client, owner):
    zip_import(owner, [record()], [pair()])
    response = client.post(ENDPOINT, payload(), format="json")
    assert response.json()["skipped"] == 1
    assert response.json()["imported"] == 0
    client.post(ENDPOINT, payload([record(value="181")]), format="json")
    assert zip_import(owner, [record(value="181")], [pair()])["skipped"] == 1
    assert WeightReading.objects.count() == 2


def test_canonical_units_and_utc_match_zip():
    selected = {("weight", apple_health.source_name("Scale"))}
    from_zip, _ = apple_health.parse_zip(export([record()]))
    phone = record(value="81.6466266", unit="kg", stamp="2025-01-10T12:00:00Z")
    from_phone = healthkit.parse_records([phone], selected)
    assert from_zip[0]["data"]["external_id"] == from_phone[0]["data"]["external_id"]


def test_steps_sleep_cardiac_and_pressure_share_zip_identities():
    records = [record("StepCount", "123", "count", "Watch"),
               record("RestingHeartRate", "61", "count/min", "Watch"),
               record("HeartRateVariabilitySDNN", "34.125", "ms", "Watch"),
               apple_sleep(), *pressure()]
    zip_rows, _ = apple_health.parse_zip(export(records))
    selected = {(r["kind"], r["data"]["source"]) for r in zip_rows}
    assert healthkit.parse_records(records, selected) == zip_rows


def test_device_preferences_replace_present_choices_preserve_absent_and_reach_web(client, owner):
    zip_import(owner, [record(), record(source="Other"), apple_sleep()],
               [pair(), pair("sleep", "Watch")])
    data = payload([record(source="Other")], selection=[pair(source="Other")],
                   available=[pair(), pair(source="Other")])
    assert client.post(ENDPOINT, data, format="json").status_code == 200
    finish(client, data)
    expected = {("weight", apple_health.source_name("Other")), ("sleep", apple_health.source_name("Watch"))}
    assert apple_health.remembered_selection(owner) == expected
    preview = apple_health.preview(owner, export([record(), record(source="Other"), record(source="New")]))
    assert preview["selection"] == apple_health.selection_data(expected)
    assert pair(source="New") not in preview["selection"]
    # A web import becomes the next defaults read by iOS.
    zip_import(owner, [record(value="182"), record(source="Other", value="182")], [pair()])
    assert client.get(ENDPOINT).json()["selection"] == apple_health.selection_data({
        ("weight", apple_health.source_name("Scale")), ("sleep", apple_health.source_name("Watch"))})


def test_no_new_samples_can_still_save_choices_and_old_completion_cannot_revert(client, owner):
    first = payload([], available=[pair(), pair(source="Other")])
    assert finish(client, first).status_code == 200
    second = payload([], selection=[pair(source="Other")], available=first["available"])
    assert finish(client, second).status_code == 200
    finish(client, first)
    assert client.get(ENDPOINT).json()["selection"] == [pair(source="Other")]
    assert not WeightReading.objects.exists()


@pytest.mark.parametrize("changes", [
    {"selection": []}, {"selection": None}, {"available": []},
    {"selection": [pair(source="Unlisted")]}, {"session_id": "bad"},
    {"complete": "true"}, {"records": []}, {"records": [record()] * 501},
    {"records": [record(source="Unselected")]}, {"records": [record(value="nan")]},
    {"records": [{"type": []}]}, {"records": [record(), record(value="-5")]},
])
def test_invalid_payload_is_atomic_and_does_not_change_preferences(client, owner, changes):
    response = client.post(ENDPOINT, payload(**changes), format="json")
    assert response.status_code == 400
    assert not WeightReading.objects.exists()
    assert not ImportBatch.objects.exists()
    assert not apple_health.remembered_selection(owner)


def test_pressure_pair_must_be_uploaded_together(client):
    data = payload(pressure(), selection=[pair("blood-pressure", "OMRON")], available=[pair("blood-pressure", "OMRON")])
    broken = {**data, "records": pressure()[:1]}
    assert client.post(ENDPOINT, broken, format="json").status_code == 400
    assert not BloodPressureReading.objects.exists()
    assert client.post(ENDPOINT, data, format="json").json()["imported"] == 1


def test_other_account_cannot_see_choices_or_deduplicate_against_owner(client, owner):
    data = payload()
    client.post(ENDPOINT, data, format="json")
    finish(client, data)
    other = User.objects.create_user(username="healthkit-other")
    client.force_authenticate(other)
    assert client.get(ENDPOINT).json()["selection"] == []
    assert client.post(ENDPOINT, data, format="json").json()["imported"] == 1
    assert WeightReading.objects.filter(user=other).count() == 1
    assert WeightReading.objects.filter(user=owner).count() == 1


def test_authentication_is_required(db):
    client = APIClient()
    assert client.get(ENDPOINT).status_code in (401, 403)
    assert client.post(ENDPOINT, payload(), format="json").status_code in (401, 403)
    assert not ImportBatch.objects.exists()
