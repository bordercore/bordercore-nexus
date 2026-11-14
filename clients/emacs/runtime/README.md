# Runtime, maintenance and backup rehearsals

These tools prepare the [rollout](../../../docs/document-rollout.md). They do not
deploy code, install production packages, activate maintenance or alter Watchman.
Evidence for the 2026-11-14 run is under
`/home/jerrell/work/bordercore-runtime-readiness-2026-11-14/`.

## Runtime probe

`runtime_probe.py` imports the candidate renderer by file path, explicitly
configures an empty Django environment and local cache, and never initializes
application settings/models or a database. Run it with the intended Python
environment and runtime user:

```sh
.venv/bin/python clients/emacs/runtime/runtime_probe.py \
  --renderer bordercore/blob/document_rendering.py
```

It checks real Org rendering, headings/tables, sanitization, inert Babel/macros/
includes, host-file/environment isolation, and refusal to run without required
tools. It prints versions, hashes and results; nonzero means the runtime is not
ready. It creates only synthetic temporary files. A production run as `www-data`
is still required after separately authorized installation/staging.

The Dockerfile reproduces Ubuntu 24.04 userspace and observed Python packages.
Make a dedicated build context containing only these files (never the whole
checkout or secrets): `Dockerfile`, `runtime_probe.py`,
`bordercore/blob/document_rendering.py` and `bordercore/blob/renderers/org-export.el`.
The last two are copied into the context by basename. Build with `docker build`.

Run the image as its default `www-data` user with `--network none --read-only
--cap-drop ALL --tmpfs /tmp:rw,mode=1777,size=64m`. The default Docker namespace
restrictions caused a safe rendering failure in this rehearsal. To test nested
bubblewrap in this **disposable container only**, add
`--security-opt seccomp=unconfined --security-opt apparmor=unconfined`.
The renderer still enforces its own networkless filesystem/process sandbox.
This proves userspace compatibility, not the production kernel/AppArmor policy.

Observed packages: Emacs 29.3 (`1:29.3+1-1ubuntu2`), bubblewrap
`0.9.0-1ubuntu0.3`, util-linux `2.39.3-9ubuntu6.6`, nginx `1.24.0-2ubuntu7.19`.
Image ID and source hashes are in the private evidence directory. Recheck new
package versions rather than treating a mutable Ubuntu image tag as a pin.

Ubuntu 24.04 restricts unprivileged user namespaces; installing executables alone
does not establish that they can construct a sandbox. See the
[Ubuntu release notes](https://documentation.ubuntu.com/release-notes/24.04/).
Ubuntu supplies a `bwrap-userns-restrict` extra profile in
[`apparmor-profiles`](https://packages.ubuntu.com/noble-updates/all/apparmor-profiles/filelist).
The inspected vendor profile permits bwrap's namespace setup and denies
capabilities to its children. Its exact downloaded bytes were successfully
parsed on EC2 using `apparmor_parser --skip-kernel-load --skip-cache`; **no profile
was loaded or changed**. Runtime enforcement on EC2 remains untested.

Proposed installation scope for a later authorized action:

1. Inspect existing package/profile state and preserve any current bwrap policy.
2. Install `emacs-nox`, `bubblewrap`, `util-linux`, and `apparmor-profiles` from
   Ubuntu's supported repositories; record actual versions. No general OS upgrade.
3. Review the installed `/usr/share/apparmor/extra-profiles/bwrap-userns-restrict`
   against the prepared copy. If needed, install/enable that specific profile
   under `/etc/apparmor.d/`; do not silently overwrite a custom policy. Do not
   disable the host's user-namespace restriction globally or make bwrap setuid.
4. Run this probe as `www-data` against the staged candidate. A failure keeps the
   deployment gate closed; do not weaken the exporter to make the check pass.

## Maintenance control

`config/nginx/snippets/document-maintenance.conf` is a prepared include for the
main site's `/` and `/ws/` locations. The evidence directory contains a non-applied
patch for `config/nginx/bordercore.com` and original/proposed hashes. Install the
snippet at `/etc/nginx/snippets/bordercore-document-maintenance.conf` only as part
of an authorized change, validate the full deployed configuration with `nginx -t`,
then reload Nginx. Preserve and restore any existing configuration deliberately.

The flag `/var/lib/bordercore/maintenance.enabled` is persistent across reboots
and independent of checkout changes. During an authorized maintenance window,
create the root-owned parent directory with traversal/read access for Nginx and
a readable flag. New application requests and WebSocket handshakes receive 503
plus `Retry-After: 300`; static assets remain available. Remove the flag only
after release validation. Installing the include with no flag does not activate
maintenance. Neither preparation nor a reload drains in-flight requests,
existing WebSockets, direct internal API calls, cron jobs or workers.

`maintenance_probe.py --disposable-container` is restricted to a container.
Mount that script and the include read-only under `/opt/bordercore-probe/`, give
the `www-data` user writable `/tmp` and `/var/lib/bordercore` **tmpfs** mounts, and
run it with the rehearsal image's Python. It starts a real Nginx and synthetic
loopback upstream. All six checks passed: syntax, normal forwarding, HTTP/API/
WebSocket-handshake blocking, no upstream hits while blocked, static access,
and reopening after removal. It does not test the production TLS configuration.

## Database backup and restoration

The existing `/home/jerrell/dev/backup/backup.sh` creates nightly plain SQL gzip
files under `/home/backup/db/`. The 2026-11-14 backup failed a strict isolated
restore: it excludes `feed_feeditem` data but retains `feed_userfeeditemstate`
rows that reference the missing parents. Do not bypass foreign keys, discard
user state, or treat gzip validity as proof of restorability. The job also uses
dump-to-gzip pipelines without enabling pipefail inside `dump-postgres`; producer
failure can be hidden by a successful compressor. The job was not changed.

A separate full backup was captured with a read-only database session and no
table exclusions. Capture failures were checked before publishing the new file.
It restored successfully to PostgreSQL 16.15 (source 16.13), with all 95 COPY
table counts matching: 233,976 rows including 24,382 feed items. This is data-
and schema-restore evidence, not a full application/cloud disaster-recovery test.
File bytes, roles outside the dump and external search/embedding data still need
their respective recovery procedures. Take a fresh complete snapshot during the
cutover writer pause; today's successful snapshot is not a future cutover backup.

Repeat using an **existing** gzip dump, never a production server argument:

```sh
python3 clients/emacs/runtime/restore_backup.py \
  --dump /path/to/complete.sql.gz --output /path/to/NEW-private-evidence \
  --pg17-header-compatibility
```

This tool always creates its own PostgreSQL 16 container with no network, no host
mounts and no published ports, creates local ownership roles, streams the dump,
enforces `ON_ERROR_STOP`, compares each restored COPY table count to the source,
and removes its container. It never loads Django settings. Reports contain only
aggregate counts, hashes and migration names; logs and dumps remain private.

The source was dumped using pg_dump 17.10, which emits the PostgreSQL 17-only
`SET transaction_timeout = 0;`. The explicit compatibility option omits **only
that one session setting**, outside COPY data. It preserves the original archive
and does not skip restore errors. Prefer a PostgreSQL 16 dump client for the
eventual PostgreSQL 16 cutover capture, or retain this exact tested compatibility
step. No other SQL statements or data were removed from the successful restore.
