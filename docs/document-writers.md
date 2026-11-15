# Document writers and cutover pause

Read-only inventory on 2026-11-14. This is a proposed cutover procedure, not
authorization to stop services or change schedules. Private evidence is under
`/home/jerrell/work/bordercore-writer-inventory-2026-11-14/`.

## Findings that affect this release

1. The workstation has a running Bordercore `manage.py runserver` on
   `0.0.0.0:8000`, using `config.settings.dev`. Those settings are production-backed.
   Stopping the EC2 application cannot stop requests to this local server.
   Include the local parent/reloader/worker in the cutover pause and verify the
   port is no longer serving Bordercore before migrating. Do not stop unrelated
   local Gunicorn processes (the observed ones belong to the expenses app).
2. The PDF-cover page-number endpoint previously called `self.save()` on a
   potentially stale Blob instance. That could replace newer document source and
   revision despite being a derived-data operation. It now locks/reloads the row,
   changes only `data`, retains other data keys and schedules the thumbnail after
   commit. Regression tests cover a stale instance, newer source/format/title,
   revision/history retention, current filename, null/populated data and rollback.
3. The live Watchman uploader remains enabled. Its timestamp-based unversioned
   PUT can overwrite AI edits on the old deployment. Retire its registration and
   live trigger before revision enforcement; wait for already spawned children.
4. API skill instructions already require the revision they read and fail closed
   when it is absent. Old tabs and other unversioned clients will need to reopen
   through the new workflow; rejected saves must not be “fixed” by adding a fresh
   token to an old full replacement.

## Writer matrix

| Entry point | What it writes | Proposed pause/drain and restart evidence |
| --- | --- | --- |
| EC2 browser, REST UUID/SHA-1, admin, GhostText, inline rename, history restore | Source/core metadata/tags; deletion can remove history | Preserve drafts, pause editing, drain in-flight requests and explicitly stop old Gunicorn/Daphne processes; accept gateway errors without changing Nginx. Confirm no old worker remains before migration/new code; reopen tabs afterward. |
| Workstation Bordercore dev server | Same production database through another HTTP listener | Pause the specific Bordercore runserver parent/reloader/worker; verify port 8000 and owning processes. Do not use the dev URL for sandbox testing. Restart only with compatible code/schema. |
| Watchman `org_to_bordercore` on `~/docs` | Timestamp-selected full PUT; can create blobs/tags | Apply the existing reviewed registration-only patch, remove that one live trigger, and wait for uploader children. Check registration hash and absence again after restart. Keep other triggers running. |
| Manual underscore/hyphen/backup uploader scripts | Same unversioned replacement behavior | Do not invoke them after cutover. Inventory found three variants under `~/dev/emacs`; only the underscore variant was registered. |
| Native Emacs client and both AI integrations | Explicit conditional API updates | Stop editing during the window; preserve local drafts. After reopen, read source/format/revision before edits and reconcile 409 responses. |
| Blob/global Tag admin, tag API, `migrate-tag`, clone and import commands | Tags fan out to document history; creation/clone/import produce new objects | Stopped web workers block web entry points; prohibit manual commands while paused. New tag/clone code uses revision services; arbitrary ORM/SQL still bypasses them. |
| PDF page/cover updates | Derived `data`, thumbnail objects | Covered by HTTP pause. New page-number code cannot replace document fields. Drain existing old requests before activation. |
| `IndexBlob` Lambda | Elasticsearch document; invokes embeddings | Current source uses rendered `search_text` when available. Deploy the packaged consumer before Org conversion; keep source and derived-read compatibility. Account for queued/retried events; an empty event-source-mapping list does not prove no SNS/direct invocation. |
| `CreateEmbeddings` Lambda | Elasticsearch vectors/chunks | Reads API content, calls OpenAI, writes search fields. Use packaged image before Org conversion. No source-document mutation found in reviewed handler. Live external-service acceptance remains pending. |
| S3 `NewS3Blob` → `CreateThumbnail` | Thumbnail S3 objects | Observed subscription differs from document indexing's `IndexBlob` SNS topic. Treat uploads/thumbnail work as external-file activity for backup consistency; do not indiscriminately disable all S3 notifications. |
| Lumen workers on workstation and EC2 | Lesson/job records, not Blob source in reviewed code | Not a document-source writer, but pause/drain if the window requires a consistent whole-database snapshot. TERM handler stops claiming jobs and allows current job to finish; both service definitions allow 920 seconds. |
| EC2 `www-data` cron | Feed/pruning, daily links, URL archive, reminders and test metrics | No scheduled source-document editor found. Coordinate these separately for a whole-DB pause; disabling cron alone does not stop already running jobs. |
| Local cron | S3→local mirror, unit/functional/coverage/data checks, weather, backups | Mirror changes local files; test runner records metrics. Not proof of document edits, but avoid concurrent tests/management jobs during cutover. Keep production-backed tests out of this project's smoke checks. |
| Ad hoc shells/SQL, other authenticated clients | Potential direct or API edits | Process/schedule inspection is point-in-time, not proof of absence. Close relevant operator sessions and repeat the bounded inventory immediately before the window. |

## Live observations

- EC2 Supervisor reported Gunicorn, Daphne, Lumen and spawn-fcgi running.
  `www-data` cron matched the six checked-in jobs. Root and Ubuntu had no crontab.
  System timer names did not identify a document uploader.
- Local Watchman, Bordercore runserver and Lumen were running. No uploader child
  was present in the captured process snapshot; that does not stop the next trigger.
  Local root's crontab was unavailable to the read-only probe.
- IndexBlob was Active, image deployment last modified 2026-10-22, timeout 360s.
  CreateEmbeddings was Active, last modified 2026-06-06, timeout 120s. Their
  resolved ECR image digests are preserved in the private JSON evidence.
- Both functions returned no event-source mappings. IndexBlob's resource policy
  permits SNS `IndexBlob` and S3 `bordercore-blobs`; the observed indexing-topic
  subscription points to IndexBlob. Actual bucket notifications pointed to
  `NewS3Blob`, whose observed subscriber was CreateThumbnail. Do not infer an
  active direct S3→IndexBlob trigger solely from its permission policy.
- No per-function async EventInvokeConfig was configured for either function.
  CreateEmbeddings returned no resource policy. Neither result establishes an
  empty queue or prevents IAM-authorized direct invocation. Nothing was invoked,
  reconfigured, stopped or deployed during inspection.

## Cutover checks to repeat

First save drafts and retire the old uploader. Stop the EC2 web workers and
pause the workstation listener; drain already running requests and uploader
children. Coordinate any broader database/file writers required for the chosen
backup boundary. Verify the selected commit/assets/images and runtime before
activation. After migration/startup, check missing/stale revision rejection,
history, both editing clients and derived search using explicitly approved test
objects. Resume compatible producers deliberately.

The first production execution still needs a concrete approved window and named
actions. This inventory does not establish deployed sandbox acceptance or retire
the uploader by itself.
