# Document revisions and conditional editing

Parts 1–3 of the Bordercore/Emacs redesign add source format, immutable
snapshots, and conditional saves across REST, browser forms, inline rename, and
the Django admin. An update must include the revision the editor actually read.
A missing or invalid token returns 400; a stale token returns 409 without saving.
These changes are implemented and tested locally, not deployed.

## Stored state

`Blob.content` remains source. `content_format` defaults to `markdown`; `org`
is available through explicit API/browser format selection. Admin format remains
read-only. See [Org rendering](org-rendering.md) for the sandbox and supported profile. `revision` starts at 1 and is not directly
editable by clients.

`BlobRevision` stores a full JSON snapshot of `content`, `content_format`,
`name`, `date`, `note`, `importance`, `is_note`, `math_support`, `is_indexed`,
and sorted tag names. Snapshot numbers are unique per blob. Attribution includes
an author, client label, timestamp, and optional summary. Labels do not grant
permissions. Existing documents get a baseline snapshot lazily before their
first tracked edit; its author is unknown, not the next editor. No bulk content
rewrite or history backfill is performed by the schema migration.

File bytes, SHA-1, arbitrary `MetaData` rows, collection/node relationships,
and derived `Blob.data` values are outside the document snapshot. Restoring a
document does not restore those resources. Snapshot timestamps record when the
snapshot was captured, not a reconstructed original authorship time.

Snapshots reject instance saves/deletes and queryset updates/deletes. Database
constraints enforce unique positive revision numbers. These are application-level
immutability controls, not a tamper-proof audit store against raw SQL or privileged
database operators. Deleting the parent blob deletes its history too.

## HTTP contract

Read the document, retain its source and `revision`, then submit only the intended
changes plus that revision:

```http
PATCH /api/blobs/<uuid>/
Content-Type: application/json

{"expected_revision": 42, "content": "Edited source"}
```

Both UUID (`/api/blobs/<uuid>/`) and SHA-1 (`/api/sha1sums/<sha1sum>/`)
lookup routes require `expected_revision` for PUT/PATCH. It must be a positive
integer; JSON booleans, fractions, nulls, and missing values are rejected. HTML
forms may supply an integer string. Successful REST updates return the document
and its resulting revision. Browser saves return its UUID and revision. Creating
a new document does not need a token. `?fields=...` cannot disable write checks.

A 409 response contains `detail` and the current `revision`. Fetch the latest
source and reconcile the intended change with intervening edits before retrying.
Never attach a new revision number to stale replacement content. Network failure
may happen after a commit; re-read before deciding whether to retry.

The following suffixes work on both lookup routes and inherit document ownership
and access controls:

| Method and suffix | Result |
| --- | --- |
| `GET revisions/` | Paginated revision metadata, without full source snapshots |
| `GET revisions/<number>/` | One snapshot with attribution and timestamp |
| `POST revisions/<number>/restore/` | Conditional restore, requiring `expected_revision` |

Restoration applies the snapshot as a new edit without deleting intervening
history. Restoring an identical snapshot is a no-op. A stale restore is rejected;
the caller must review intervening changes before another attempt. Documents that
have not yet had a tracked edit may have an empty history until their baseline is
captured.

## Browser and AI behavior

The edit form retains the revision loaded when the page opened. On conflict it
keeps the draft, disables saving, and fetches current source and metadata for
comparison. The user merges changes into the draft and explicitly acknowledges
the comparison before saving against that displayed revision. Another intervening
update produces another conflict. Failure to load the comparison keeps saving
disabled and offers a retry. This is manual reconciliation, not automatic merging.

GhostText uses the same textarea/save route. Saving reads the textarea's live DOM
value and synchronizes React state so extension edits survive conflict rerenders.
For existing documents, typing into that textarea during a successful save leaves
the newer draft open and unsaved, based on the returned revision. Browser forms
normalize multipart CRLF line endings back to LF without stripping spaces or
blank lines; JSON API source is preserved as submitted. Real-browser and isolated
GhostText/Emacs round trips are covered by the [sandbox rehearsal](../clients/emacs/SANDBOX.md).
The personal toolbar/shortcut and window-focus workflow remains an interactive
rollout check. Django admin conflicts also preserve the bound form for correction.

Both local `bordercore-api` skills require reading source, format, and revision
before writing, preserving format, and reconciling on 409. They permit at most
three unambiguous edit attempts and stop for semantic conflicts. They fail closed
if the deployed API does not yet return a revision. Restoration requires an
explicit request and does not automatically retry over intervening edits.

## Service contract and locking

Callers authorize access to the blob before invoking the service:

```python
from blob.document_revisions import update_document

updated = update_document(
    blob,
    expected_revision=base_revision,
    changes={"content": edited_source},
    author=request.user,
    client="emacs",
    summary="Update deployment instructions",
)
```

The service locks the owning user, then the blob row, validates the expected
revision, captures any missing baseline, applies only explicit fields, and commits
the new state and snapshot together. Tags belong to the same transaction. A stale
revision raises `RevisionConflict` before document/tag mutation. No-op and
derived-only changes do not advance the revision. Rollback discards after-commit
callbacks.

The owner lock serializes supported document changes with global tag changes.
This deliberately trades parallel saves by one owner for simple, consistent tag
snapshots. Document ownership cannot be reassigned through the API/admin.
Global tag rename/delete locks affected documents in primary-key order and
creates a revision for each changed document in one transaction. API/admin calls
attribute the actor; system operations with no actor record a null author and
`global-tag` client. Bulk tag identity updates are rejected; queryset deletion
uses the same revision hooks. Direct through-table and raw SQL writes remain
unsupported bypasses and must not be used for document edits.

`document_edit` supplies the transaction boundary to form and serializer paths,
including file handling. `record_initial_revision` records a completed creation
after its tags are assigned. Its caller keeps creation and snapshot in one
transaction. `restore_document_revision` applies a snapshot belonging to the
supplied blob through the same service.

Indexing and browser thumbnail generation run after commit. Callback failures
are logged without reporting an already committed save as failed. A durable retry
queue is not implemented here. Org rendering runs on demand with immutable
revision/source/version cache keys; it does not publish mutable background output.

## Write-path audit

| Path | Treatment |
| --- | --- |
| REST UUID and SHA-1 updates | Mandatory client token, atomic snapshots, indexing after commit |
| Browser create/update | Initial snapshot on create; token checked before update validation, tag creation, or uploads |
| Inline title rename | Mandatory token; response updates the page's revision |
| Django Blob admin | Hidden loaded revision; scalar fields and tags captured together; stale bound form retained |
| `Blob.clone` | Copies format, starts independent history, indexes after commit |
| Revision restoration | Owner-scoped conditional REST endpoint and shared service |
| URL importers and collection file uploads | Create new objects; lazy baseline before first tracked document edit |
| Cover image, indexing, embedding jobs | Derived outputs; no editing revision |
| Legacy Emacs upload scripts | Unversioned updates rejected once this backend is deployed |
| `blob/management/commands/migrate-tag.py` | All affected documents revised; dry-run rolls back snapshots and changes |
| Global Tag rename/delete (API/admin/system) | Atomic fan-out with owner/document locks and actor attribution |
| Direct ORM/shell/bulk document writes | Must adopt the service; no generic model signal interception |

## Validation and rollout

The focused revision suite covers baseline capture, attribution, partial fields,
tags, restoration, no-ops, immutable snapshots, rollback, callbacks, mandatory
tokens, both REST routes, browser/admin draft protection, clone behavior, global
tag fan-out, maintenance dry-run, and real PostgreSQL concurrency. Browser tests
cover comparison/retry failure, repeated conflicts, GhostText-style DOM edits,
and source changes during a save. Visual checks use synthetic documents in all
three themes and at mobile width, not live production documents.

Use an isolated database and mocked storage. The repository's default local
database and buckets are production. Development tests use a disposable
PostgreSQL 17 container, fake AWS credentials, Moto, and a Python socket guard
that rejects external connections. Production settings/secrets are not loaded.

The [rollout and recovery runbook](document-rollout.md) now specifies the
deployment sequence, retirement of the whole unversioned uploader, per-document
conversion, working-file handoff and recovery. Before rollout:

1. Apply migration `0042_document_revisions` before running the changed application
   against the deployment database. Deploy frontend and backend together.
2. Disable the old Watchman uploader globally before mandatory revision enforcement. Its
   unversioned writes will be rejected; do not add a token-only workaround to it.
3. Reload older browser tabs; old forms without tokens fail validation. Keep
   unsaved drafts before reloading. Verify both AI clients read revision fields.
4. Verify the intended revision in sandbox, then smoke-test browser/API races,
   a real GhostText session, history/restore, and obsolete uploader rejection.
5. Obtain required production authorization before production migration/deployment.

No production migration, deployment, or document mutation has been performed as
part of this implementation. Part 3 adds controlled Org rendering, and part 4
adds a [durable native Emacs client](../clients/emacs/README.md), both implemented
and tested locally. Part 5 adds durable reviewed merge drafts, source and metadata
reconciliation, and revision-checked publishing. Migration inventory and the
sandbox pilot follow afterward.
