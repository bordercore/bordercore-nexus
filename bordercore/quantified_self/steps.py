"""Daily step totals retain sources; separate devices are never added together."""
from collections import defaultdict
from datetime import date, timedelta
from statistics import mean
from typing import Any

from django.contrib.auth.models import User
from django.db.models import Count, Sum

from .models import StepReading
from .services import ZONE, fail


def dashboard(user: User, start: date, end: date, source: str = "") -> dict[str, Any]:
    query = StepReading.objects.filter(user=user)
    sources = list(query.order_by("source__name").values("source_id", "source__name").distinct())
    available = [{"id": s["source_id"], "name": s["source__name"]} for s in sources]
    if source:
        if source not in {str(s["id"]) for s in available}:
            fail("Choose an available step source.")
        query = query.filter(source_id=int(source))
    grouped = query.filter(excluded=False, date__range=(start - timedelta(days=6), end)).order_by().values(
        "date", "source_id", "source__name").annotate(total=Sum("value"), samples=Count("id"))
    candidates: dict[date, list[dict[str, Any]]] = defaultdict(list)
    for row in grouped:
        candidates[row["date"]].append(row)
    # Deterministic ties; highest daily source avoids inflating totals from
    # phone/watch copies without pretending to reproduce HealthKit's priorities.
    selected = {day: sorted(rows, key=lambda r: (-r["total"], r["source__name"]))[0]
                for day, rows in candidates.items()}
    days: list[dict[str, Any]] = []
    cursor = start
    while cursor <= end:
        selected_row = selected.get(cursor)
        window = [selected[d]["total"] for i in range(7)
                  if (d := cursor - timedelta(days=i)) in selected]
        days.append({"date": cursor.isoformat(), "steps": selected_row["total"] if selected_row else None,
                     "trend": round(mean(window), 1) if window else None,
                     "source": selected_row["source__name"] if selected_row else None,
                     "samples": selected_row["samples"] if selected_row else 0})
        cursor += timedelta(days=1)
    recorded = [day for day in days if day["steps"] is not None]
    return {"days": days, "sources": available, "source": source, "timezone": ZONE,
            "summary": {"days": len(recorded), "total": sum(d["steps"] for d in recorded),
                        "mean": round(mean([d["steps"] for d in recorded]), 1) if recorded else None,
                        "latest": recorded[-1] if recorded else None}}
