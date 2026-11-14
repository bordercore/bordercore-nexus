"""Atomic document edits and history, independent of the HTTP transport.

Callers authorize access before entering this service. Every protected edit
must supply the revision its changes were based on. HTTP update adapters require
the token from the client; they never substitute a freshly fetched revision.
File bytes, arbitrary MetaData rows, relationships, and derived Blob.data values
are outside the document snapshot; restoration never changes them.
"""

from contextlib import ExitStack, contextmanager
from typing import Any, Iterator

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Field
from django.utils import timezone

from blob.models import Blob, BlobRevision
from tag.models import Tag

DOCUMENT_FIELDS = (
    "content", "content_format", "name", "date", "note", "importance",
    "is_note", "math_support", "is_indexed",
)


class RevisionConflict(Exception):
    """The edit was prepared against a superseded document revision."""

    def __init__(self, current_revision: int) -> None:
        self.current_revision = current_revision
        super().__init__("This document has changed. Fetch it again before saving.")


def document_snapshot(blob: Blob) -> dict[str, Any]:
    """Capture source and editable metadata, with stable tag ordering."""
    return {
        **{field: getattr(blob, field) for field in DOCUMENT_FIELDS},
        "tags": sorted(blob.tags.values_list("name", flat=True)),
    }


def _record(blob: Blob, snapshot: dict[str, Any], author: User | None,
            client: str, summary: str) -> BlobRevision:
    return BlobRevision.objects.create(
        blob=blob, revision=blob.revision, snapshot=snapshot,
        author=author, client=client, summary=summary,
    )


def record_initial_revision(blob: Blob, *, author: User | None = None,
                            client: str = "", summary: str = "") -> None:
    """Record a completed creation, including tags, in its caller's transaction.

    Also usable to bootstrap an existing document. An unknown historical author
    must be left null rather than attributed to whoever makes the next edit.
    """
    with transaction.atomic():
        _lock_owner(blob)
        current = Blob.objects.select_for_update().get(pk=blob.pk)
        if not current.revisions.filter(revision=current.revision).exists():
            _record(current, document_snapshot(current), author, client, summary)


def parse_expected_revision(value: Any) -> int:
    """Accept positive integer JSON values or integer form strings only."""
    if isinstance(value, str) and len(value) <= 19 and value.isascii() and value.isdigit():
        value = int(value)
    if type(value) is not int or not 0 < value <= 9223372036854775807:
        raise ValidationError("expected_revision is required and must be a positive integer.")
    return value


@contextmanager
def tag_document_edits(tag: Tag, *, author: User | None, operation: str) -> Iterator[None]:
    """Serialize tag identity changes with all document writes for its owner."""
    with transaction.atomic(), ExitStack() as stack:
        User.objects.select_for_update().get(pk=tag.user_id)
        for blob in Blob.objects.filter(tags=tag).order_by("pk"):
            stack.enter_context(document_edit(
                blob, expected_revision=blob.revision, author=author,
                client="global-tag", summary=f"{operation} tag {tag.name}", system=author is None,
            ))
        yield


def _lock_owner(blob: Blob) -> None:
    """Use the same lock order for document edits and tag fan-out."""
    owner_id = Blob.objects.values_list("user_id", flat=True).get(pk=blob.pk)
    User.objects.select_for_update().get(pk=owner_id)


@contextmanager
def document_edit(blob: Blob, *, expected_revision: int, author: User | None,
                  client: str, summary: str = "", schedule_index: bool = True,
                  system: bool = False) -> Iterator[Blob]:
    """Lock, validate, snapshot and commit one logical edit, including tags.

    The yielded object is freshly loaded under the lock. Adapters that also
    handle file uploads may persist their validated model inside this boundary.
    No-op and derived-only writes do not advance the document revision.
    """
    if type(expected_revision) is not int or expected_revision < 1:
        raise ValidationError("expected_revision must be a positive integer.")
    if not (system and author is None) and (not author or not author.is_authenticated or author.pk is None):
        raise ValidationError("An authenticated author is required.")
    if len(client) > 100:
        raise ValidationError("client must be at most 100 characters.")

    with transaction.atomic():
        _lock_owner(blob)
        current = Blob.objects.select_for_update().get(pk=blob.pk)
        if current.revision != expected_revision:
            raise RevisionConflict(current.revision)
        before = document_snapshot(current)
        if not current.revisions.filter(revision=current.revision).exists():
            _record(current, before, None, "baseline", "State before revision tracking")

        yield current

        current.refresh_from_db()
        if current.revision != expected_revision:
            raise ValidationError("Only the document edit service may advance the revision.")
        after = document_snapshot(current)
        if after != before:
            current.revision += 1
            current.modified = timezone.now()
            Blob.objects.filter(pk=current.pk).update(revision=current.revision, modified=current.modified)
            _record(current, after, author, client, summary)
            # Callback failures must not report a committed edit as failed.
            if schedule_index:
                transaction.on_commit(
                    lambda: current.index_blob(file_changed=False, new_blob=False), robust=True
                )
        blob.revision = current.revision


def update_document(blob: Blob, *, expected_revision: int, changes: dict[str, Any],
                    author: User, client: str, summary: str = "") -> Blob:
    """Apply only explicitly supplied document fields and optional tag names."""
    unknown = changes.keys() - {*DOCUMENT_FIELDS, "tags"}
    if unknown:
        raise ValidationError(f"Unsupported document fields: {', '.join(sorted(unknown))}")
    with document_edit(blob, expected_revision=expected_revision, author=author,
                       client=client, summary=summary) as current:
        fields = [field for field in DOCUMENT_FIELDS if field in changes]
        changed_fields = []
        for field in fields:
            model_field = current._meta.get_field(field)
            assert isinstance(model_field, Field)
            value = model_field.clean(changes[field], current)
            if getattr(current, field) != value:
                changed_fields.append(field)
            setattr(current, field, value)
        if changed_fields:
            current.save(update_fields=[*changed_fields, "modified"])
        if "tags" in changes:
            names = changes["tags"]
            if not isinstance(names, list) or any(not isinstance(name, str) for name in names):
                raise ValidationError("tags must be a list of names.")
            tags = [Tag.objects.get_or_create(user=current.user, name=name)[0]
                    for name in sorted({name.strip() for name in names if name.strip()})]
            current.tags.set(tags)
    return current


def restore_document_revision(blob: Blob, *, revision: int, expected_revision: int,
                              author: User, client: str) -> Blob:
    """Restore a snapshot belonging to this blob as a new conditional edit."""
    historical = blob.revisions.get(revision=revision)
    return update_document(
        blob, expected_revision=expected_revision, changes=historical.snapshot,
        author=author, client=client, summary=f"Restore revision {revision}",
    )
