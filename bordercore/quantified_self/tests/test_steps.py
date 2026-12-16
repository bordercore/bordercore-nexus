"""Step samples add within sources, never across devices or repeated exports."""
from datetime import date

import pytest
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient

from django.contrib.auth.models import User

from quantified_self import apple_health, imports, steps
from quantified_self.models import ImportBatch, StepReading
from quantified_self.services import normalize, save_record

from .test_apple_health import export, record


@pytest.fixture
def owner(db):
    return User.objects.create_user(username="steps-owner")


def sample(value="120", source="Watch", stamp="2025-01-10 08:00:00 -0500", **extra):
    return record("StepCount", value, "count", source, stamp, **extra)


@pytest.mark.parametrize("value", ["-1", "1.5", "NaN", "Infinity", "1000000", "", "True"])
def test_reject_invalid_steps(value):
    with pytest.raises(ValidationError):
        normalize("steps", {"date": "2025-01-10", "value": value})


def test_import_preserves_intervals_timezone_and_identity():
    first = sample(endDate="2025-01-10 08:05:00 -0500")
    longer = sample(endDate="2025-01-10 08:10:00 -0500")
    rows, warnings = apple_health.parse_zip(export([first, first, longer, sample("0")]))
    assert len(rows) == 3 and warnings["repeated_entries"] == 1
    assert {r["data"]["end"] for r in rows} == {"2025-01-10T13:05:00+00:00", "2025-01-10T13:10:00+00:00", "2025-01-10T13:00:00+00:00"}
    assert all(r["data"]["date"] == "2025-01-10" for r in rows)
    rows, _ = apple_health.parse_zip(export([sample(stamp="2025-01-10 23:59:00 -0500", endDate="2025-01-11 00:04:00 -0500")]))
    assert rows[0]["data"]["date"] == "2025-01-10"  # entire interval belongs to its start day
    rows, _ = apple_health.parse_zip(export([sample(stamp="2025-01-10 23:30:00 -0500")], metadata={"HKTimeZone": "Europe/London"}))
    assert rows[0]["data"]["date"] == "2025-01-11"


@pytest.mark.parametrize("extra", [{"unit": "km"}, {"value": "2.5"}, {"value": "-1"}, {"endDate": "2025-01-10 07:59:00 -0500"}])
def test_invalid_apple_steps(extra):
    with pytest.raises(ValidationError):
        apple_health.parse_zip(export([{**sample(), **extra}]))


def test_selected_import_and_overlapping_exports_preserve_corrections(owner):
    readings = [record(), sample(), sample(source="Phone")]
    preview = apple_health.preview(owner, export(readings))
    group = next(g for g in preview["groups"] if g["kind"] == "steps" and g["source"].endswith("Watch"))
    assert group["new"] == 1
    selection = [{"kind": "steps", "source": group["source"]}]
    batch = ImportBatch.objects.get(uuid=preview["uuid"])
    assert apple_health.commit(owner, batch, selection=selection)["imported"] == 1
    assert StepReading.objects.count() == 1
    row = StepReading.objects.get()
    save_record(owner, "steps", {"date": "2025-01-10", "value": "100", "excluded": True}, instance=row)
    preview = apple_health.preview(owner, export([*readings, sample("200", stamp="2025-01-11 08:00:00 -0500")]))
    result = apple_health.commit(owner, ImportBatch.objects.get(uuid=preview["uuid"]))
    assert (result["imported"], result["skipped"]) == (3, 1)
    row.refresh_from_db()
    assert row.value == 100 and row.excluded


def test_daily_totals_missing_zero_sources_and_lookback(owner):
    def add(day, value, source="Watch", **extra):
        return save_record(owner, "steps", {"date": day, "value": str(value), "source": source, **extra})[0]
    add("2025-01-01", 100)
    add("2025-01-01", 200)
    phone = add("2025-01-01", 250, "Phone")
    add("2025-01-01", 9999, excluded=True)
    add("2025-01-05", 500, "Phone")
    add("2025-01-08", 0)
    other = User.objects.create_user(username="steps-other")
    private, _ = save_record(other, "steps", {"date": "2025-01-01", "value": "999", "source": "Private"})
    data = steps.dashboard(owner, date(2025, 1, 1), date(2025, 1, 8))
    assert [d["steps"] for d in data["days"]] == [300, None, None, None, 500, None, None, 0]
    assert data["days"][6]["trend"] == 400
    assert data["days"][7]["trend"] == 250
    assert data["summary"] == {"days": 3, "total": 800, "mean": 266.7, "latest": data["days"][-1]}
    assert len(data["sources"]) == 2
    narrow = steps.dashboard(owner, date(2025, 1, 5), date(2025, 1, 5))
    assert narrow["days"][0]["trend"] == 400
    selected = steps.dashboard(owner, date(2025, 1, 1), date(2025, 1, 8), str(phone.source_id))
    assert selected["days"][0]["steps"] == 250
    assert selected["days"][-1]["steps"] is None
    with pytest.raises(ValidationError):
        steps.dashboard(owner, date(2025, 1, 1), date(2025, 1, 8), str(private.source_id))


def test_api_permissions_validation_and_csv_roundtrip(owner):
    client = APIClient()
    assert client.get("/quantified-self/steps/summary/").status_code in (401, 403)
    client.force_authenticate(owner)
    url = "/quantified-self/steps/records/"
    payload = {"date": "2025-01-10", "time": "08:00:00", "value": "120", "unit": "count", "end": "2025-01-10T13:05:00Z"}
    response = client.post(url, payload, format="json")
    assert response.status_code == 201
    detail = f'{url}{response.json()["uuid"]}/'
    assert client.put(detail, {**payload, "value": "130"}, format="json").status_code == 200
    assert client.patch(detail, {"excluded": True}, format="json").status_code == 200
    query = "start=2025-01-10&end=2025-01-10"
    content = client.get(f"/quantified-self/steps/export/?{query}").content
    preview = imports.preview(owner, "steps", "CSV", content)
    assert preview["rows"][0]["data"]["end"] == "2025-01-10T13:05:00+00:00"
    assert preview["rows"][0]["data"]["value"] == "130"
    assert client.get(f"/quantified-self/steps/summary/?{query}").json()["summary"]["days"] == 0
    assert client.post(url, {**payload, "unit": "km"}, format="json").status_code == 400
    assert client.post(url, {**payload, "end": "2025-01-10T12:00:00Z"}, format="json").status_code == 400
    client.force_authenticate(User.objects.create_user(username="steps-api-other"))
    assert client.delete(detail).status_code == 404
    assert client.get(f'{url}?{query}').json()["count"] == 0


def test_excluding_last_sample_keeps_source_available(owner):
    row, _ = save_record(owner, "steps", {"date": "2025-01-10", "value": "100", "source": "Watch", "excluded": True})
    data = steps.dashboard(owner, date(2025, 1, 10), date(2025, 1, 10), str(row.source_id))
    assert data["sources"] == [{"id": row.source_id, "name": "Watch"}]
    assert data["days"][0]["steps"] is None
