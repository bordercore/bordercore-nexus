"""Bounded HealthKit uploads using the ZIP importer's validation and identities."""
from typing import Any
from uuid import UUID

from django.contrib.auth.models import User
from django.db import transaction
from django.utils import timezone

from . import apple_health as apple
from .models import ImportBatch
from .services import fail, lock_user, source_for

MAX_RECORDS = 500
MAX_SOURCES = 1000


def pairs(value: Any, *, allow_empty: bool = False) -> set[tuple[str, str]]:
    if not isinstance(value, list) or len(value) > MAX_SOURCES or (not value and not allow_empty):
        fail("Choose at least one tracker and source to import.")
    result = set()
    for item in value:
        if (not isinstance(item, dict) or set(item) != {"kind", "source"}
                or not isinstance(item["kind"], str) or item["kind"] not in apple.HEALTH_KINDS
                or not isinstance(item["source"], str) or not item["source"].startswith("Apple Health · ")
                or not len("Apple Health · ") < len(item["source"]) <= 100):
            fail("Invalid Apple Health tracker or source.")
        result.add((item["kind"], item["source"]))
    return result


def parse_records(records: Any, selection: set[tuple[str, str]]) -> list[dict[str, Any]]:
    if not isinstance(records, list) or not 1 <= len(records) <= MAX_RECORDS:
        fail("Upload between 1 and 500 HealthKit records per request.")
    parser = apple.HealthParser()
    allowed = {"type", "value", "unit", "sourceName", "startDate", "endDate", "timezone"}
    for record in records:
        if (not isinstance(record, dict) or set(record) - allowed
                or any(not isinstance(v, str) or len(v) > 1000 for v in record.values())
                or record.get("type") not in apple.TYPES):
            fail("Invalid HealthKit record.")
        kind = apple.TYPES[record["type"]]
        kind = "blood-pressure" if kind in {"systolic", "diastolic"} else kind
        if (kind, apple.source_name(record.get("sourceName", ""))) not in selection:
            fail("A record belongs to an unselected tracker or source.")
        parser.record(record)
    rows, warnings = parser.finish()
    if warnings["incomplete_pressure"] or warnings["ambiguous_pressure"]:
        fail("Upload complete, unambiguous blood pressure pairs in the same request.")
    return rows


@transaction.atomic
def upload(user: User, data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        fail("Expected a HealthKit import object.")
    selection = pairs(data.get("selection"))
    available = pairs(data.get("available"))
    if not selection <= available:
        fail("Choose sources from the available trackers.")
    try:
        session = str(UUID(data.get("session_id", "")))
    except (ValueError, TypeError, AttributeError):
        fail("Invalid import session.")
    complete = data.get("complete", False)
    if not isinstance(complete, bool):
        fail("Invalid completion flag.")
    rows = [] if complete else parse_records(data.get("records"), selection)
    if complete and data.get("records", []) != []:
        fail("Finish the import separately from uploading records.")
    lock_user(user)
    source = source_for(user, "Apple Health")
    if complete:
        # A new session can remember changed choices even if every reading was
        # already imported. Replaying an old completion cannot roll them back.
        digest = apple.fingerprint(["healthkit-complete", session])
        receipt, _ = ImportBatch.objects.get_or_create(user=user, source=source, kind="apple-health",
            digest=digest)
        if receipt.committed_at:
            return receipt.result
        preferences = (apple.remembered_selection(user) - available) | selection
        chunks = ImportBatch.objects.filter(user=user, kind="apple-health-device",
            result__device_session=session, committed_at__isnull=False)
        results = list(chunks.values_list("result", flat=True))
        receipt.result = {"imported": sum(r["imported"] for r in results),
            "skipped": sum(r["skipped"] for r in results), "summary": [], "warnings": {},
            "selection": apple.selection_data(preferences), "device_session": session}
        receipt.committed_at = timezone.now()
        receipt.save(update_fields=["result", "committed_at"])
        return receipt.result
    # Session plus content is an idempotency key for retrying a lost response.
    batch, _ = ImportBatch.objects.get_or_create(user=user, source=source, kind="apple-health-device",
        digest=apple.fingerprint([session, rows]), defaults={"rows": rows})
    result = apple.commit(user, batch)
    if "device_session" not in result:
        result["device_session"] = session
        batch.result = result
        batch.save(update_fields=["result"])
    return result
