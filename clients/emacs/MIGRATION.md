# Read-only migration inventory

Run `migration_inventory.py` without Django or the old upload scripts. It scans
regular Org files and Markdown files without a same-stem Org file, identifies
top-level UUID properties, saves private snapshots, and flags ambiguous mappings.
It never exports source, evaluates file-local variables, runs Babel, uploads,
creates tags, or changes Watchman. Symlinks, invalid UTF-8 source, and files over
16 MiB are skipped and recorded. Existing Markdown exports are treated as data.

From the repository root, local inspection only:

```sh
python3 clients/emacs/migration_inventory.py \
  --root /home/jerrell/docs \
  --output /home/jerrell/work/bordercore-inventory-NEW
```

Add `--watchman` to read existing trigger definitions using `--no-spawn
trigger-list`. It keeps selected command fields and script hashes, excluding
trigger environments and arbitrary arguments. It does not prove which trigger
last ran or whether its uploads succeeded. Registration scripts and service
units should also be inspected before disabling a route permanently.

To read mapped documents from Bordercore, add:

```sh
  --fetch-remote \
  --secrets-file /home/jerrell/dev/django/bordercore/config/settings/secrets.env
```

This reads only `DRF_TOKEN_JERRELL`, without sourcing the secrets file. That
credential-file option is restricted to `https://www.bordercore.com`. For a
different verified sandbox origin, use `--server` and supply its credential
through `BORDERCORE_API_TOKEN`. Credentials travel to curl through stdin, not
process arguments or report files. Requests are bounded GETs, with no redirects,
curlrc, automatic writes, or list-wide remote discovery.

The output directory must be new and outside the source tree, with an existing
parent. The report includes Markdown and JSON, exact local/remote snapshots,
source hashes and timestamps, and diffs. Directories are mode 0700 and files
0600. These artifacts contain private document content and should stay local.
Do not place them under a source watcher that could upload them.

## Interpreting the report

- UUIDs come from the leading Org property drawer, not incidental document
  references or example code. Duplicate mappings and exported UUID mismatches
  are flagged. Orphan Markdown uses the legacy parser's final UUID property;
  that is uploader evidence, not proof of intended ownership.
- A Markdown comparison reconstructs the **stored export's** payload using the
  observed `sync_org_to_bordercore.py` parser. It is not a fresh export of today's
  Org source. Changing the uploader requires rechecking this parser assumption.
- Exact source equality, outer whitespace, and exact reproduction of the older
  hyphen-named uploader's duplicated-final-line behavior are distinguished.
  Matching that historical signature is evidence of a possible artifact, not
  permission to delete it or proof that the local Org file is current.
- Other differences need content review. A diff alone cannot attribute changes
  to AI, infer a common ancestor, or decide which version is authoritative.
- Timestamps are advisory; a newer Org file flags a possibly stale export.
  An older timestamp never establishes source equivalence.
- Missing source format/revision fields block migration writes. A 404 may mean
  deletion or lack of access; it does not authorize automatic recreation.
- All snapshots are individual observations, not a globally atomic backup.
  Re-read the server immediately before any separately authorized conditional
  migration and retain/reconcile new changes.

After inventory, select a small set covering prose, code, tables, and heavier
Org. Prepare safe fresh exports and reconcile differences in **separate files**.
Verify the intended application revision and renderer in sandbox, then run the
live editing pilot there. Before any actual document conversion, exclude its
legacy route both in the running trigger and its persisted registration source,
preserve original files, and remove its old per-file upload/export hook.

The inventory does not implement migration writes or register existing files in
the new Emacs cache. Those steps remain explicit future work. Do not load
production-backed Django settings to perform an inventory.

The [pilot exporter and disposable rehearsal](SANDBOX.md) prepare separate
proposed sources and exercise conditional conversion, rendering, native Emacs,
real browser conflicts, and the actual GhostText/Emacs bridge using new sandbox
identities. See the [rollout and recovery runbook](../../docs/document-rollout.md)
for production gates and the working-file handoff. Revision enforcement affects
every document, so the plan retires the whole unversioned uploader first, then
converts formats individually. Production execution remains pending.

## Tests

```sh
python3 -m unittest discover -s clients/emacs/tests -p test_migration_inventory.py -v
```

Tests use temporary directories and a loopback HTTP server. They cover read-only
capture, parser behavior, mappings, private permissions, divergence, credential
handling, and refusal to follow redirects. No production database is involved.
