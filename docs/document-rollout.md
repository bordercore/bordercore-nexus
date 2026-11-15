# Revision-protected document rollout and recovery

Prepared 2026-11-14; execution update 2026-11-15. **Jerrell authorized the revised
cutover step by step. Step 1 (EC2 Org runtime installation and isolation probe) is
complete.** Application services stayed running; no application deployment,
production migration, Watchman change or document conversion has been executed.
The standing production Azure permission rule also applies if any Azure resource becomes involved; the
Bordercore paths inspected here use EC2, Supervisor, and AWS Lambda.

## Decision and scope

Retire the **whole legacy automatic uploader** before enabling mandatory revision
checks. Migrate document formats individually afterward, beginning with CAP.
Revision enforcement applies to all existing documents, including Markdown.
Excluding only the four pilots would leave every other legacy update failing.
The old script can also create tags before its document update is rejected and
can create a document after a 404. Rejection alone is not a substitute for
retiring that writer.

Keep non-migrated documents in Markdown and edit them through the protected
browser/GhostText or native client. Local Org edits in the old directory can
still be retained, but they will **not publish automatically**; reconcile them
before later conversion. Do not teach the old uploader to fetch a fresh token
and then replace the server from stale local source.

Use a planned service outage for the first enforcement release. Stop/drain the
old application workers and other identified writers before deployment and
migration. Leave Nginx unchanged, accepting temporary gateway errors while
Gunicorn/Daphne are stopped. Starting the new services restores public access
immediately; ordinary editing remains paused by agreement during acceptance.

**Preparation update (2026-11-14):** [Runtime/maintenance/restore tools](../clients/emacs/runtime/README.md)
now provide an Ubuntu 24.04 userspace rehearsal, an application-user exporter
probe, a non-applied maintenance-control rehearsal and an isolated restore test.
The Nginx proposal is historical only and was removed from the active rollout at
Jerrell’s request on November 15.
The vendor AppArmor profile passed initial parse-only validation. On November 15,
step 1 installed the runtime and loaded the profile on EC2; the actual exporter
and isolation probe passed as `www-data` without restarting application services.
The nightly partial backup failed foreign-key restoration; a separate complete
read-only dump restored successfully with all 95 table counts matching. Use a
fresh complete snapshot during the cutover pause, not the defective partial dump.

**Deployment plan revision (2026-11-15):** Use the existing Makefile and server
hook unchanged. During this cutover, stop workers before `make deploy`, verify
code/assets, apply migration 0042, then explicitly start services. See the
[current command packet](/home/jerrell/work/bordercore-cutover-2026-11-15/README.md).
This revised sequence still needs an isolated rehearsal.

## Observed deployment, and missing evidence

Read-only EC2 inspection on 2026-11-14 found:

| Item | Observation / required action |
| --- | --- |
| Running checkout | SSH alias `ec2`, `/var/www/django/bordercore`, branch `master`; HEAD `bdc11e34f0ab44b1aa36de8a242082e0654624e5`; no tracked diff reported |
| Candidate | Local `feature/blob-document-revisions`; the release manifest must name the reviewed commit and hashes for source, browser assets, Emacs client and Lambda contexts |
| Actual Git receiver | `/home/git/bordercore.git/hooks/post-receive` pulls `master`, reloads Gunicorn and restarts Daphne; no migration step |
| Services | Supervisor `gunicorn`, `daphne`, `lumen` running; identify other scheduled/in-flight writers before the window |
| Python packages | As `www-data`: Django 5.2.17, nh3 0.3.3, Markdown 3.8.1, BeautifulSoup 4.14.3 |
| Org runtime | Neither `emacs` nor `bwrap` found in application-user PATH; `prlimit` available. Provision and verify as `www-data` before Org use |
| Feature files | Migration 0042 and Org exporter absent from deployed checkout; database migration state was **not** queried |
| Static deployment | `make vite`/`vite_ec2` writes production assets with `rsync --delete` and copies manifests; it is not a local build command |
| Full deployment | Use existing `make deploy` for assets and `git push bordercore master`, with web workers explicitly stopped; migrate before starting them |
| Cloud artifacts | `IndexBlob` and `CreateEmbeddings` need the changed code; deployed digests and trigger behavior have not been inspected |
| Backup | Nightly dumps found on the workstation under `/home/backup/db`; partial dump fails FK restoration. A separate complete read-only dump passed isolated PostgreSQL 16 restoration; see the runtime/restore notes. Fresh cutover capture and external file recovery remain required |
| Rollback release | No prior revision-protected release exists yet. The observed old commit is a historical artifact, **not** a safe writable rollback target |

These observations are point-in-time, not proof of future deployment state. The
private [cutover packet](/home/jerrell/work/bordercore-cutover-2026-11-14/cutover-packet.json)
records pilot UUIDs, proposal hashes and Watchman source hashes. Null release,
backup and revision fields are intentional stop conditions, not defaults.

## 1. Prepare the release and prove the target environment

1. Review and commit the intended backend, frontend, migration, exporter, Emacs
   client and cloud changes. Preserve unrelated local work. Record the exact
   release SHA, dependency lock hash, frontend manifest/assets and exporter hash.
   Do not assume pushing `master` includes the feature branch or untracked files.
2. Build locally with `npm run vite:build` from `bordercore/`. Preserve matching
   templates, manifests and all referenced assets as one release artifact.
   Preserve the currently deployed assets separately; `rsync --delete` removes
   files that old browser tabs may still reference.
3. Prepare Linux Emacs with Org, bubblewrap and prlimit for the target OS. Verify
   the configured executable resolves beneath `/usr`. Test the real exporter as
   the application user with its actual namespace/AppArmor restrictions, CPU,
   memory and timeout limits. A binary-presence check alone is insufficient.
   Keep the sandbox requirement; there is no unsandboxed export fallback.
4. Prepare a clean deployment checkout on `master` containing the reviewed
   feature; `make deploy` pushes that ref regardless of the current branch. Record
   the final SHA and validate the resulting build, preserving unrelated work.
   Rehearse the existing Makefile path with workers explicitly stopped, followed
   by migration and explicit startup. No Git bundle or alternate activation path
   is needed. Do not copy secrets into release archives or evidence.
5. Repeat the [isolated rehearsal](../clients/emacs/SANDBOX.md) against this exact
   release. For deployed sandbox acceptance, explicitly establish separate DB,
   storage, cache, search index and credentials. `config.settings.dev` and an SSH
   host named “sandbox” do not establish isolation. Record the running SHA and
   asset digest; staging is not sandbox evidence.
6. Inventory all writers: browser/API clients, both AI integrations, the legacy
   uploader and any manual invocations, scheduled commands, maintenance/tag jobs,
   workers and cloud callbacks. Record how each is paused/drained/restarted or
   proved unable to change document state during the transition. The generic
   direct ORM/SQL bypass is not fixed by the API contract.
7. Establish a consistent production backup and **test restoration in isolation**.
   Retain source/core metadata/tags, arbitrary metadata, relationships, file
   references, current code/assets and service configuration. Revision snapshots
   do not cover arbitrary metadata rows, relationships or file bytes. Fill in the
   exact approved backup/restore operations and verify credentials without logging
   them. Do not perform an exploratory production restore.

## 2. Rehearse the personal editing workflow in sandbox

The automated native Emacs, real browser and actual GhostText bridge rehearsals
passed. Toolbar shortcuts, window focus and personal global hooks still need a
short interactive acceptance pass on **sandbox copies**:

1. Open a copied Org document through `bordercore-open-uuid`, with a dedicated
   sandbox cache and credentials. Start with `bordercore-auto-push` set to `nil`.
   Save locally; publish explicitly with `C-c b p` and inspect history.
2. Open its real browser edit page, verify source format is Org, activate the
   user's GhostText shortcut, and select `M-x org-mode` in the external buffer.
   Save back through the browser. For Markdown, use Markdown mode instead.
   GhostText 26.5.12 sends the host/port to atomic-chrome, not the document UUID
   or source format; a site-wide “all Bordercore is Org” rule is inappropriate.
3. Have an authorized second API editor update the same sandbox document. The
   old Emacs/browser save must conflict without losing the draft. Review both
   edits and publish the merge. Repeat once with another edit during review.
4. Reopen a native cached file offline, retain an edit, then reconnect and push.
   Check global save hooks do not invoke the legacy export/uploader on this cache.
5. Verify Org detail, preview, contents links, fullscreen, code, table and footnote
   display. Verify search and embedding consumers against isolated infrastructure;
   those cloud integrations were disabled in the existing local rehearsal.

## 3. Retire the old writer before the application transition

This phase changes the user's active synchronization behavior and is part of the
separately authorized cutover, **not an action taken while preparing this plan**.

The current registration is in `/home/jerrell/dev/watchman/watchman-util.sh`.
`~/.config/systemd/user/watchman.service` runs it on every start/restart. The live
trigger is `org_to_bordercore` on `/home/jerrell/docs`, invoking
`/home/jerrell/dev/emacs/sync_org_to_bordercore.py` for Markdown files.

1. Preserve the latest registration source, live `trigger-list` result, unit,
   uploader scripts and local Org/Markdown files. Compare source hashes with the
   packet; regenerate the proposal if the registration changed.
2. Apply only the reviewed removal in
   [watchman-disable.patch](/home/jerrell/work/bordercore-cutover-2026-11-14/watchman-disable.patch).
   The [proposed script](/home/jerrell/work/bordercore-cutover-2026-11-14/watchman-util.proposed.sh)
   retains the other trigger registrations. Persist the retirement first so an
   automatic daemon restart cannot re-create the upload trigger.
3. Remove only the live trigger with this **future mutation**:

   ```sh
   watchman --no-spawn --no-local trigger-del /home/jerrell/docs org_to_bordercore
   ```

   Inspect the returned JSON for errors and verify absence with `trigger-list`.
   Do not stop the whole Watchman service or run the whole registration script:
   both affect unrelated triggers. Removing registration does not prove a child
   uploader already running has finished; inspect/drain those processes and stop
   manual invocations before taking the final remote snapshots.
4. Re-read remote documents after the old writer is quiescent. Preserve current
   local edits and new remote changes; the earlier inventory is not a cutover
   snapshot. Do not use source/export modification time as proof of ancestry.
5. Existing non-migrated Org files may retain their export hook temporarily, but
   exports no longer publish. For each migrated file, remove the reviewed hook
   during its working-file handoff and retire that old file from editing. A
   later Watchman restart verification must show the old trigger stays absent.

## 4. Deploy enforcement with no unguarded writer window

Before execution, the release record must name the candidate SHA/artifacts,
backup, service stop/start actions, writer drain procedure, runtime
installation and any cloud changes being authorized. Do not infer authorization
to deploy from acceptance of this document.

1. Pause editing and drain in-flight requests/jobs. Accept a planned outage with
   gateway errors; do not install a Nginx maintenance response. Stop
   Supervisor-managed Django processes as required by the
   writer inventory so no old worker can write during/after migration. Account
   for `lumen`'s configured 920-second graceful-stop allowance; do not kill active
   work merely to meet an invented short window. Pause relevant scheduled jobs,
   not unrelated services indiscriminately.
2. Capture the final consistent backup and code/static/service recovery record.
   With Gunicorn, Daphne and Lumen explicitly STOPPED and old workers gone, run
   `make deploy` from the reviewed clean `master` checkout with the correct
   `BORDERCORE_HOME`. This builds/uploads assets and pushes through the normal
   receiver. Recheck that the hook only signals existing processes: it must not
   start stopped workers. Verify the server SHA and rebuilt asset hashes
   independently of push success, and keep workers stopped. Provision the
   verified Org runtime and frozen Python environment in the approved sequence.
3. From candidate code with explicitly verified production settings/DB identity,
   inspect `showmigrations blob --plan` and the migration plan. Apply
   `migrate blob 0042_document_revisions` only if that is the reviewed unapplied
   set; unexpected dependencies or later applied migrations require revising the
   plan. Never run bare local `manage.py` as a test. Migration 0042 adds format
   and revision columns plus history; it does not convert existing content or
   eagerly create baseline snapshots.
4. After migration succeeds, explicitly start fresh Gunicorn/Daphne on the
   candidate; the Makefile already installed matching assets/manifests. Resume
   other workers only at the planned resumption step. Reconcile environment and dependency
   versions; an ordinary HUP does not rerun `bin/gunicorn_start` or its dependency
   sync. Verify old workers are gone and code/templates/assets match before
   startup. Starting the new web workers restores public traffic immediately;
   no separate Nginx gate exists during acceptance.
5. Verify migration state, release SHA, worker start times and asset hashes. The
   temporary local `/__sandbox__/` identity endpoint is **not** a production
   feature. API `revision` fields prove capability, not exact deployed commit.
6. Use an explicitly authorized disposable production smoke document only if the
   release authorization includes its creation/edits and side effects. Otherwise
   keep write-test evidence in sandbox and use production read/runtime checks.
   Verify missing-token 400, stale-token 409, valid save/history, real Org rendering
   and matching browser assets before opening ordinary editing. Never test a
   stale overwrite on a real pilot before confirming the deployed protection.
7. Resume editing only with revision-aware browser/API/AI clients; reload old
   browser tabs so they obtain current fields/assets. Verify both AI integrations
   read format/revision and preserve intervening edits. Old clients may fail with
   400; do not relax the guard to accommodate them. Keep the old uploader retired.

## 5. Deploy the derived-content consumers before Org migration

Use each Lambda's existing `control.sh` from the reviewed release checkout.
Run `-b` to copy canonical shared code, build and push; validate the resulting
images before running `-u` to activate them. Use the same explicit release `TAG`
for both invocations. IndexBlob's control script refreshes its ignored shared
indexer; CreateEmbeddings refreshes its shared embedding library. The broader
SAM `deploy.sh` path is unnecessary for these code-only updates.

The updated control scripts fail on command errors. Activation resolves the tag
to an immutable digest, uses the observed Lambda revision ID, waits for completion,
and verifies Active/Successful state and the resolved image. Record build/image
hashes and previous function versions; independently compare the activated digest
with the validated build. Rebuilt images need fresh network-disabled consumer
checks; earlier archived-image tests alone do not validate them.

`control.sh -b` pushes to ECR and `control.sh -u` changes live Lambda code. Execute
these only within the authorized release. Do not use `-r` with production
credentials as a sandbox test. Verify both consumers prefer API `search_text`,
retain legacy fallback and respect intentional empty text. After activation,
verify indexing/retrieval and embeddings for the approved smoke document. Record
whether a named refresh is needed; API success alone does not prove callbacks
finished. There is no durable callback retry queue in this feature. Do not run a
global reindex or embedding refresh as an incidental migration step.

## 6. Convert one pilot and hand off its working file

Order: CAP → XPath → CSS → machine learning, expanding only after each succeeds.
Preserve original production UUIDs; sandbox rehearsal UUIDs are never migration
targets. The packet points to the original identities and reviewed proposal files.

1. Require deployed revision protection, successful runtime/search acceptance,
   disabled legacy registration/live trigger, a recovery snapshot and explicit
   authorization for this named conversion. Start with CAP, not a bulk loop.
2. GET the current document and retain **complete** source, format, revision and
   metadata. Reconcile differences against both the preserved remote snapshot and
   latest local Org file. The proposed file removes only the old export hook; it
   is not automatically current. Review remote AI additions and local edits since
   preparation, then hash the final Org source. Keep the original UUID drawer.
3. Freeze that reviewed proposal and send only the intended fields:

   ```json
   {"expected_revision": 42, "content_format": "org", "content": "<reviewed exact Org source>"}
   ```

   Here `42` is illustrative: use the revision read for **this** reconciliation.
   Do not replay `proposed-metadata.json` or derive title/tags/date from Org
   keywords. Keep tokens out of process arguments/logs and send payloads from a
   private file using the revision-aware API workflow.
4. On 409, preserve the proposal and reconcile the new remote changes before
   another attempt; never merely replace the number. On a timeout/lost response,
   GET first and compare actual source, format and history with the submitted
   proposal. Stop if the outcome is ambiguous; do not create a second document.
   A 404 is not permission to recreate the UUID.
5. Verify returned UUID, exact source hash, `content_format`, revision advance,
   unchanged unrelated metadata/tags, and history containing the immediate
   pre-conversion Markdown state and converted Org state. Existing prior history
   is retained; do not assume history count is exactly two.
6. Load `bordercore` before visiting managed files. With the approved production
   auth-source entry, correct origin and a cache outside `/home/jerrell/docs`,
   call `M-x bordercore-open-uuid`. This fetches an ordinary managed `document.org`
   and creates its journal. **There is no adopt/register-existing-file command.**
   Do not hand-create a journal, move the old file into the cache, or replace its
   base revision. If an older cache already exists, reopen and refresh it through
   the normal conflict workflow; opening a cached UUID does not fetch automatically.
7. Compare the managed source with the verified server state. Start with explicit
   push only. Preserve the former Org/export copies in a private archive outside
   watched roots, remove their old per-file hook as reviewed, and retire old edit
   bookmarks. Update any agenda/Org links deliberately; enumerate dependencies
   before moving a legacy file. Use the managed file as the working copy.
8. Verify rendering, contents links, browser/GhostText editing, native Emacs
   save/refresh, one authorized AI edit/conflict/merge, history and pilot search
   results. Record each resulting revision. Keep the pilot small until personal
   interactive acceptance is complete; then advance to the next document.

## Recovery: preserve protection, history, and newer edits

| Failure point | Recovery |
| --- | --- |
| Before application transition | Leave source/proposals unchanged. Replan; retirement of the uploader may remain in place while editing through the existing browser. Do not silently resume stale uploads |
| Migration/startup failure | Keep application workers stopped, capture logs/state, and repair forward. Returning to old code is allowed only with writes still blocked. Do not reverse 0042 or drop history |
| Enforcement live, no Org converted | Prefer a corrected guarded build. Old code remains unsafe for writable rollback, even if every source is still Markdown |
| Org renderer failure | Source stays intact; retain escaped-source/API/native editing and fix runtime. Do not remove sandboxing or automatically convert documents |
| Search/embedding failure | Retain source and revision; inspect callback failures and retry only the named derived job after approval. Do not repeat the source write to trigger work |
| Conversion returned no response | GET source/format/history before deciding whether any retry is necessary |
| Emacs conflict or interrupted merge | Preserve the whole cache, journal, saved drafts and unsaved recovery files. Use refresh/comparison/reviewed merge; do not edit revision numbers or delete the journal |
| Need to return a pilot to Markdown | Preserve current Org and history, re-read current revision, compose reviewed Markdown retaining edits since conversion, then conditional PATCH **only content/format**. Keep UUID and latest unrelated metadata |
| Full snapshot restoration explicitly requested | Inspect the snapshot and latest document first. POST to `revisions/<n>/restore/` with current `expected_revision`; it restores source **and core metadata/tags** as a new revision. A 409 requires renewed review; no automatic retry |
| Suspected widespread data loss | Freeze writers and preserve evidence. Use the verified backup/disaster-recovery procedure with an explicit plan for post-backup edits; no automatic whole-database restore |

Even when no intervening source edit occurred, reverting to pre-conversion
Markdown can omit local additions deliberately introduced at conversion. Review
that loss explicitly. Restoring an old snapshot is not a format converter.
After a format rollback, refresh native clients and reopen browser tabs so stale
Org drafts encounter a conflict rather than being published as Markdown. Keep the
legacy uploader disabled across every rollback path.

## Completion record and next work

Record authorization scope, release/asset/exporter/cloud digests, backup and restore
test, migration result, service identities, Watchman before/after hashes and
trigger lists, each document's before/after source hashes/revisions, client/search
acceptance and cleanup. Never record credentials. Keep packet content private.

Personal sandbox acceptance is complete. Next, finalize the reviewed release
metadata and rehearse the revised Makefile/service-stop sequence; validate rebuilt
Lambda images before activation. Runtime packages and the Bubblewrap profile are
installed and verified on EC2. Nginx changes are excluded. The full database restore
procedure is verified; refresh the complete snapshot during cutover. Changes to
the nightly backup job remain outside this rollout.
The checked-in runbook and prepared Watchman patch do not themselves authorize
any production operation. Existing local integration evidence is summarized in
[the browser/GhostText report](/home/jerrell/work/bordercore-browser-complete-2026-11-14/review.md).
