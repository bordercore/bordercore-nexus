# Disposable document editing rehearsal

This runs the **real local Django document API**, revision service, migrations,
and Org renderer against a PostgreSQL container created just for this run.
It serves the document API on a randomly assigned loopback port, with optional
real browser editor/detail pages. It does
not deploy anything, reuse the development database, or load production secrets.

Search indexing/sidebar results, thumbnails, file uploads, cloud jobs, and
production infrastructure are outside this rehearsal. Their callbacks are
disabled. Browser tests use actual built assets, Django sessions and CSRF,
forms, revision services, and the Org renderer. This is local integration
evidence, not a complete deployed-environment test.

## Run a complete rehearsal

Requirements: Docker, the repository's Python virtual environment, Emacs,
curl, diffutils, bubblewrap, and prlimit. PostgreSQL uses
`postgres:17.10-alpine`; Docker may pull it if it is not present.

From the repository root:

```sh
python3 clients/emacs/local_sandbox.py \
  --directory /home/jerrell/work/bordercore-sandbox-NEW \
  --drafts /home/jerrell/work/bordercore-pilot-preparation-2026-11-14 \
  --emacs-smoke-test
```

Use a new output directory each time. Each pilot folder must contain
`remote.json` (the preserved original) and a reviewed `proposed.org`. The run:

1. Creates its own PostgreSQL container, random database password, and loopback
   database binding. No existing container/database is selected or modified.
2. Launches a Django worker with an allowlisted environment and a private HOME.
   It prevents dotenv from loading secrets, configures only its new database,
   uses fake cloud credentials and local storage/cache, and blocks Python socket
   connections except to that database. The socket guard is defense in depth,
   not an OS network namespace for the whole Django process. The renderer has
   its own networkless OS sandbox.
3. Applies migrations to the empty database and verifies
   `0042_document_revisions`. It records a hash manifest of backend Python source
   plus the renderer script. With `--browser`, a separate manifest fingerprints
   templates, frontend source, static files and built assets. `/__sandbox__/`
   identifies the running source and
   limitations; the rehearsal verifies that source hash before writes.
4. Creates fresh sandbox document UUIDs from preserved Markdown, conditionally
   converts each to proposed Org, and substitutes the sandbox UUID into the
   copied Org header. It checks history, source preservation, rendering,
   missing-revision rejection (400), and stale-write rejection (409).
5. With `--emacs-smoke-test`, opens a converted document in batch Emacs, simulates
   a second API editor, detects a conflict, applies a reviewed merge, publishes
   both edits, and reopens the cached file with network access disabled in the
   client transport.
6. Stops its worker and its own container on completion. PostgreSQL data is
   disposable; reports and local source/cache copies remain for review.

The directory contains `rehearsal.json`, `emacs-rehearsal.json` (when requested),
`source-manifest.json`, and a server log. `runtime.json`, `postgres.env`, and
`credentials.json` contain **sandbox-only** credentials and are mode 0600.
The whole directory is mode 0700. Treat the directory as private because its
snapshots/cache contain document text. It cannot be reused as an existing database.

## Try it interactively

Add `--keep-serving` to the command. The API remains live after rehearsal until
Ctrl-C. The printed origin is loopback only. In a separate, clean Emacs process,
load the client, point it at that origin, use a separate cache, and load the
sandbox credential from the private file:

```elisp
(load-file "/home/jerrell/dev/emacs/bordercore.el")
(setq bordercore-server-url "http://127.0.0.1:PRINTED_PORT"
      bordercore-directory "/home/jerrell/work/bordercore-sandbox-NEW/manual-cache/"
      bordercore-token-function
      (lambda (_origin)
        (alist-get 'token
                   (bordercore--parse
                    (bordercore--read
                     "/home/jerrell/work/bordercore-sandbox-NEW/credentials.json")))))
```

Use `M-x bordercore-open` to search for `[SANDBOX]` document titles. This
configuration is only for a clean demonstration process; normal server
credentials continue to use auth-source. `bordercore-browse` requires `--browser`
and the isolated browser session. No active Emacs configuration is changed by
the launcher.

## Real browser and GhostText checks

Build assets from this checkout with `cd bordercore && npm run vite:build`.
Start the command above with **both** `--browser --keep-serving`. The launcher
creates an authenticated session in its private `credentials.json`; visiting
`/__sandbox__/` establishes Django's CSRF cookie. Tests install that session in
a new browser context. There is no unauthenticated login shortcut. Only document
API routes, editor/detail/preview/related-object routes, and static assets are
reachable; the full URL table is available for template URL reversal but other
routes are blocked before dispatch. The server handles concurrent connections
so browser preconnections cannot block an API writer.

With Playwright installed and resolvable by Node (or set `NODE_PATH` to its
existing `node_modules` directory), run from the repository root:

```sh
node clients/emacs/tests/browser-sandbox-smoke.cjs /path/to/sandbox-directory
node clients/emacs/tests/ghosttext-sandbox-smoke.cjs /path/to/sandbox-directory \
  /path/to/installed/GhostText/version-directory \
  /path/to/atomic-chrome-package-directory \
  /path/to/websocket-package-directory
```

The browser check verifies draft preview without saving, stale saves, another
API change during review, explicit merge publication, native textarea value
changes, typing during an in-flight save, CSRF enforcement and route blocking.
It checks exact saved LF source including leading/trailing whitespace and
captures dark/light/cyberpunk and mobile screenshots. Collapse the existing
global sidebar for mobile use; its preference-saving request is intentionally
blocked in this document-only sandbox and may show a 404 toast.

The GhostText check copies the installed extension into a private profile and
adds permission for this sandbox origin only. Its JavaScript is unchanged.
The harness uses the installed bundle's options codec to set a random discovery
port, and refuses to continue if it cannot recognize/configure that codec.
A clean `emacs --batch -Q` loads the specified atomic-chrome/websocket packages
and uses real `org-mode`. The test suppresses frame display and overrides the
package's hard-coded websocket discovery response to use another unused port.
The normal 4001/64293 ports and the user's browser/Emacs processes are untouched.

Activation is scripted by injecting the real extension content script, as its
toolbar does. The check exercises actual extension/Emacs text transfer, a
concurrent API conflict, and a merged Emacs draft saved through the real browser
form. Toolbar shortcuts, frame focus, and personal configuration remain an
interactive acceptance check. Page requests are restricted to the sandbox;
the extension can additionally reach only the isolated discovery/websocket ports.

Evidence is `browser-rehearsal.json`, screenshots, and a fresh
`ghosttext-run-*/ghosttext-rehearsal.json` with `ghosttext-emacs.json` and a log.
These are private sandbox artifacts. Stop the launcher with Ctrl-C after both
checks; it stops its owned worker and PostgreSQL container. GhostText's test
closes its own browser and Emacs process in a `finally` block. Never substitute
a production origin or reuse a personal browser profile.

## Safe fresh exports

The pilot comparison exporter is separate from both the production renderer and
the old sync scripts:

```sh
python3 clients/emacs/pilot_export.py /path/to/saved-copy.org \
  --backend /home/jerrell/.emacs.d/elpa/ox-gfm-1.0/ox-gfm.el \
  --output /different/directory/new-export.md
```

The explicit `ox-gfm.el` is trusted exporter code; review it before selecting a
different implementation. The driver inserts source into a temporary buffer
under `emacs --batch -Q` inside bubblewrap. Only `/usr`, source, and exporter
copies are mounted; home/application/secrets directories and host network are
absent. Babel, file-local evaluation, includes/setup files, macro evaluation,
subprocesses, and network calls are disabled. Input, output, memory, CPU, and wall
time are bounded. There is no unsandboxed fallback.

The new-renderer comparison profile preserves headings through depth six. The
Python helper also accepts depth three for historical export comparison. Org
version differences can alter hard line breaks, nested-list numbering, and
footnote HTML without a corresponding source edit. Review those differences;
do not rewrite source merely to make generated Markdown byte-identical.

Standalone exporter checks:

```sh
BORDERCORE_TEST_GFM_BACKEND=/path/to/reviewed/ox-gfm.el \
  python3 -m unittest discover -s clients/emacs/tests -p test_pilot_export.py -v
```

These checks exercise the real sandbox, inert code/directives, ordinary tables
and code, timeouts, size limits, and refusal to run without sandbox tools.
