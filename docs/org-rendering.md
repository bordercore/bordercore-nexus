# Org source and rendering

Part 3 is implemented locally. Documents can explicitly select `markdown` or
`org` through the REST API or browser form. `Blob.content` remains the source;
rendering never saves HTML into it, alters metadata, or advances its revision.
Changing the format does not convert text. Existing Markdown display keeps its
current frontend renderer. The admin keeps format read-only; use the browser/API
for a deliberate format change.

## Rendering contract

`blob.document_rendering.render_document(source, content_format, revision=...,
identity=...)` returns `html`, `outline`, `text`, `revision`, `content_format`,
`renderer_version`, and `error`. HTML is sanitized on the server. The browser
sanitizes it again before insertion. The outline contains nested `{id, label,
nodes}` entries and matching `section_N` navigation anchors. Org's own IDs are
retained for internal links, including `CUSTOM_ID` properties. Property drawers
stay in source and are hidden in normal export; they do not change Bordercore
metadata. Headings through six levels, lists, links, tables, emphasis, and inert
code blocks are supported. Code gets Prism language classes for detail views.

Org rendering runs synchronously on demand and is cached for a day. The key
includes document identity, revision, format, source SHA-256, renderer version,
exporter script hash, and the Emacs executable's modification time. Preview keys
also include the authenticated user. There is no mutable “latest render” slot:
late results belong only to their original key, so they cannot replace output
for a newer revision. No database migration or background rendering worker is
needed. Bump `RENDERER_VERSION` for changes to the Python sanitizer or system Org
libraries that do not change the exporter or Emacs executable.

On failure, stored source remains available. Detail/fullscreen show an error
and escaped source; preview reports failure without changing the draft. Failures
are cached for 30 seconds to avoid repeatedly invoking a broken exporter. Search
text falls back to the original source if rendering is unavailable, so content
remains searchable. Saving does not depend on successful rendering.

## Export sandbox and limits

Runtime requirements are Linux, Emacs with bundled Org, bubblewrap (`bwrap`), and
util-linux `prlimit`. The local integration tests use Emacs 30.2. The default
executable is `/usr/bin/emacs`; deployments may set the Django setting
`DOCUMENT_EMACS_BINARY` to another installed executable under `/usr`. Symlinks
are resolved before sandbox startup. Verify the actual deployed Emacs/Org build
in sandbox; this implementation does not install or deploy runtime packages.

Each export uses a fresh process with:

- `emacs --batch -Q`, no personal configuration, and source inserted into a
  temporary buffer rather than visited as a file; local variables/evaluation
  and startup/export hooks are disabled.
- Bubblewrap namespaces with no host network, cleared environment, no home or
  application/secrets mounts, read-only `/usr`, a minimal `/dev`, temporary
  working directories, and read-only mounts for only the source and exporter.
- Babel, macro evaluation/replacement, `BIND`, include expansion, setup-file
  reads, and link abbreviation expansion disabled. External process/network
  creation is disabled in the exporter as additional defense.
- A 1 MiB input limit, 8 MiB output/file limit, 512 MiB address-space limit,
  five-second CPU limit, and ten-second wall timeout. Timeout kills the process
  group, including descendants.

There is **no unsandboxed fallback**. A host that disallows bubblewrap namespaces
gets a readable rendering error. External file includes, setup files, macros,
Babel execution/results generation, and external bibliography processing are
outside this rendering profile. Existing literal code/results remain document
data. HTML export blocks pass through the sanitizer; scripts, styles, embeds,
event attributes, and unsafe URL schemes are removed.

These choices follow Org's documented execution/export behavior:
[code evaluation security](https://orgmode.org/manual/Code-Evaluation-Security.html),
[export settings](https://orgmode.org/manual/Export-Settings.html), and
[macro replacement](https://orgmode.org/manual/Macro-Replacement.html).
The OS sandbox is the isolation boundary; exporter settings alone are insufficient.

## Integrated paths

- UUID and SHA-1 API serializers accept explicit `content_format` changes with
  the same mandatory `expected_revision` as other edits. Source whitespace is
  preserved by serializers, browser forms, and the admin form.
- `GET /api/blobs/<uuid>/render/` and the corresponding SHA-1 route return the
  rendering contract, scoped to the document owner; rendering failure returns
  422. Ordinary reads retain original `content` and add read-only `search_text`.
- `POST /blob/preview/` accepts JSON `content` and `content_format`, requires
  login/CSRF protection, and never saves a document. Invalid payloads return 400;
  rendering failure returns 422. Oversized requests are rejected.
- Browser editing includes a source-format selector and explicit Org preview.
  Markdown insertion/template controls are hidden for Org. Preview reads the
  live textarea so GhostText edits are included. A response is discarded if the
  draft or format changed while rendering; completed previews are snapshots and
  must be refreshed after further edits.
- Detail, fullscreen, and contents navigation consume sanitized Org HTML and
  its matching outline. Browser metadata remains independent of Org keywords.
- Note/dashboard/recent-item previews and thumbnail input use readable Org text.
  The search indexer and embedding Lambda prefer API `search_text`, with a
  backward-compatible `content` fallback for older API deployments. Search/RAG
  receives plain text rather than interpreting Org as Markdown. Code remains
  searchable. Markdown source behavior is unchanged.

## Verification and rollout

Tests exercise the real sandbox/exporter with prose, nested headings, a custom
ID, links, a table, a code block, disabled execution directives, and hostile
HTML. They verify host files/environment are inaccessible, source is unchanged,
limits/timeouts fail safely, and an older render finishing last cannot replace a
newer one. HTTP tests cover exact source preservation, revision checks, owner
scoping, previews without writes, and detail/list integration. React tests cover
Org format controls, safe previews, stale responses, failures, detail/fullscreen,
and unchanged Markdown display. Visual checks use synthetic data, not production.

Rollout still requires applying migration 0042 from part 1, provisioning and
verifying the exporter runtime, deploying backend/frontend together, and deploying
the updated indexer/embedding artifacts before treating search integration as
complete. Regenerate the indexer Lambda's ignored `lib` copy through its normal
packaging process. Reindex/refresh embeddings only as an authorized rollout task.
Coordinate the obsolete Watchman uploader as described in `document-revisions.md`.
No production documents have been converted, no migration has been applied to
production, and no services or Lambdas have been deployed. The real browser and
isolated actual GhostText/Emacs bridge rehearsals have passed; personal shortcut
and focus acceptance remains pending. Part 4's [durable native Emacs client](../clients/emacs/README.md)
and part 5's reviewed three-way merging are implemented and tested locally.
The inventory and copied pilots are complete. Follow the
[rollout and recovery runbook](document-rollout.md) for deployment gates, runtime
verification, individual conversion and recovery.
