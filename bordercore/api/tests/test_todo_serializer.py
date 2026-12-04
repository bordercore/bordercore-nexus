from datetime import datetime
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from django.contrib.auth.models import User
from django.http import QueryDict
from django.utils import timezone

from api.serializers import TodoSerializer
from todo.models import Todo


@pytest.mark.parametrize("partial", [False, True])
@pytest.mark.parametrize("data, expected_date", [
    (QueryDict("name=Task&due_date="), None),
    ({"name": "Task", "due_date": None}, None),
    (QueryDict("name=Task"), "2026-05-12"),
    ({"name": "Task"}, "2026-05-12"),
    (QueryDict("name=Task&due_date=2026-06-15"), "2026-06-15"),
])
def test_update_due_date(data, expected_date, partial):
    """Blank form dates clear the date; omitted dates preserve it.

    Mock persistence so this exercises validation and update without database
    access or Elasticsearch writes.
    """
    todo = Todo(
        name="Task",
        due_date=timezone.make_aware(datetime(2026, 5, 12)),
    )
    serializer = TodoSerializer(
        todo,
        data=data,
        partial=partial,
        context={"request": SimpleNamespace(user=User())},
    )

    assert serializer.is_valid(), serializer.errors
    with patch.object(todo, "save") as save:
        updated = serializer.save()

    save.assert_called_once_with()
    actual_date = updated.due_date.date().isoformat() if updated.due_date else None
    assert actual_date == expected_date


def test_invalid_due_date_is_rejected():
    serializer = TodoSerializer(
        Todo(name="Task"),
        data=QueryDict("due_date=not-a-date"),
        partial=True,
    )

    assert not serializer.is_valid()
    assert "due_date" in serializer.errors
