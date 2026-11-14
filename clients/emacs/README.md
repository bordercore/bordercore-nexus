# Bordercore Emacs client

Edit Bordercore's original Org or Markdown source in ordinary local files. A
save writes the local file first, then asynchronously submits changed fields
against the revision you actually read. AI and browser edits use that same
revision contract.

Parts 1–5 are implemented locally; the backend migration and application have
not been deployed. Start with the disposable demo below. A server that does not
return source format and revision is rejected before creating a local cache.
Guided conflict resolution includes saved drafts, Ediff, and reviewed automatic
merges. A [read-only migration inventory](MIGRATION.md) and
[disposable API/Emacs/browser/GhostText rehearsal](SANDBOX.md) are available and
have passed locally. The [rollout and recovery runbook](../../docs/document-rollout.md)
records deployment prerequisites and file handoff. Production cutover and
personal toolbar/shortcut acceptance remain pending.

## Try it without a Bordercore account

Requirements: Emacs 28.1 or newer with Org, Python 3, `curl`, and GNU diffutils
(`diff` and `diff3`) on PATH. The
demo uses only loopback HTTP and in-memory data; it does not load Django,
production credentials, or your normal Emacs configuration.

From the repository root, start the disposable server in one terminal:

```sh
python3 clients/emacs/tests/demo_server.py
```

In another terminal, from the same directory:

```sh
emacs -Q -l "$PWD/clients/emacs/bordercore.el" \
  --eval '(setq bordercore-server-url "http://127.0.0.1:8766"
                bordercore-directory (make-temp-file "bordercore-demo-" t)
                bordercore-token-function (lambda (_server) "demo-only"))' \
  --eval '(bordercore-open-uuid "11111111-2222-3333-4444-555555555555")'
```

Edit the Org buffer, then `C-x C-s`. The mode line should settle at
`BC:synced`. Use `C-c b h` to inspect history. To simulate an AI edit while
the document is open:

```sh
curl --silent http://127.0.0.1:8766/__control__/ \
  -H 'Content-Type: application/json' \
  --data '{"action":"ai-edit","content":"* Bordercore demo\nAn AI added this sentence.\n"}'
```

`C-c b r` adopts that text if your buffer is clean. To see a conflict instead,
edit your local buffer before refreshing or saving. The client keeps your text,
shows `BC:conflict`, and `C-c b c` opens read-only BASE/LOCAL/REMOTE comparisons.
To resolve it, use `C-c b s`. Review the separate merge draft, combine the two
versions, and remove the conflict markers. `C-c C-m` opens the merged metadata;
`C-c C-s` returns to source. `C-c C-c` applies the reviewed result locally,
then `C-c b p` publishes it. See the merge workflow below for Ediff and recovery.

To simulate a save that commits but loses its response, issue this before
saving another local edit:

```sh
curl --silent http://127.0.0.1:8766/__control__/ \
  -H 'Content-Type: application/json' --data '{"action":"drop-next-patch"}'
```

The mode line reports `BC:check outcome`. `C-c b p` checks the server first
and recognizes the committed save without resubmitting it. For a restart test,
note `bordercore-directory` with `C-h v`, quit Emacs, and reopen with that same
directory instead of creating another temporary directory. Do not restart the
in-memory server during that test.

The demo has no browser document page, so `bordercore-browse` is for a real
Bordercore server. Stop the demo with Ctrl-C; its remote history disappears.
Local demo files stay in the temporary directory until you remove them.

## Configure after sandbox deployment

Load the package **before visiting cached source files**:

```elisp
(add-to-list 'load-path "/home/jerrell/dev/django/bordercore/clients/emacs")
(require 'bordercore)
;; Set this to the verified sandbox origin for the first live pilot.
(setq bordercore-server-url "https://YOUR-SANDBOX-HOST")
```

The local convenience path `/home/jerrell/dev/emacs/bordercore.el` points to
this tracked package. No active Emacs init or old uploader is changed by
installing the package.

Credentials come from `auth-source`, using the server host, port, and login
`bordercore`. For example, add an entry through your encrypted
`~/.authinfo.gpg` credential store (replace the placeholder):

```text
machine YOUR-SANDBOX-HOST port 443 login bordercore password YOUR_API_TOKEN
```

The eventual production entry would use `www.bordercore.com` and port `443`.
Do not put real tokens in Lisp configuration, documents, or journals. The
transport passes credentials and request bodies to curl through stdin, disables
curlrc, and does not follow redirects. HTTPS is required except for loopback.

Org documents use `org-mode`. Install `markdown-mode` for Markdown documents:
the client prefers `gfm-mode`, then `markdown-mode`, and falls back to
`text-mode` if neither is available. Org keywords remain document source;
title and tags are edited explicitly as metadata.

## Everyday commands

| Command | Key in managed source | Behavior |
| --- | --- | --- |
| `bordercore-open` | `M-x` | Choose an offline cached document, enter a UUID, or search server titles |
| `bordercore-open-uuid` | `M-x` | Open a specific UUID; cached files open without a network request |
| Save buffer | `C-x C-s` | Save locally, then attempt synchronization |
| `bordercore-push` | `C-c b p` | Save and submit pending changes, or check an uncertain outcome |
| `bordercore-refresh` | `C-c b r` | Fetch the current version without discarding local edits |
| `bordercore-history` | `C-c b h` | Inspect historical source; prefix `C-u` compares it with local source |
| `bordercore-browse` | `C-c b b` | Open the document's web page |
| `bordercore-edit-metadata` | `C-c b m` | Edit JSON metadata; `C-c C-c` stages it locally, then push from the source buffer |
| `bordercore-show-conflict` | `C-c b c` | Inspect read-only three-way source and metadata comparisons |
| `bordercore-resolve` | `C-c b s` | Open/resume a saved merge draft; prefix `C-u` starts a fresh draft |

Set `bordercore-auto-push` to `nil` for explicit uploads only. No request runs
merely because you reopen a cached file. The client does not create documents,
restore history, or initiate a source format change. A merge uses the remote
document's format and requires explicit format review if it changed.

| Mode-line state | Meaning |
| --- | --- |
| `synced` | Local source and staged metadata match the last confirmed server version |
| `unsaved` | The buffer has edits not saved locally |
| `saved/pending` | Saved source or staged metadata still needs synchronization |
| `syncing` | A request is running; you may keep editing |
| `check outcome` | A submitted save may have committed; fetch before any retry |
| `conflict` | Another version needs reconciliation; writes are blocked |
| `finish merge` | A local merge was interrupted; reopen the document to recover it before syncing |

`synced` is not a promise that another editor has made no newer changes; refresh
to check. Typing or saving during a request stays local and pending after that
request completes. Use `bordercore-push` to send the newer saved changes; they
are not silently included in the earlier request. Normal Emacs auto-save and
backup settings govern recovery of **unsaved** typing.

## Review and resolve conflicts

1. From the conflicted source, `C-c b s` saves your current local text and opens
   a separate, durable draft. Non-overlapping lines combine using `diff3`;
   overlaps show `LOCAL`, `BASE`, and `REMOTE` conflict markers. Even a clean
   automatic merge must be reviewed and explicitly applied.
2. Edit the draft directly, use the enabled `smerge-mode`, or press `C-c C-e`
   for Ediff. Ediff A is read-only LOCAL, B is read-only REMOTE, and C is the
   editable draft. Copy selected differences into C (`ac` or `bc` in Ediff's
   control buffer), or edit it normally. Quit Ediff before applying. The original
   BASE remains available through `C-c b c` in the managed source buffer.
3. Press `C-c C-m` to review metadata. Independent changes combine field by
   field. Overlapping edits produce a `CONFLICT` object containing base, local,
   and remote values; replace that entire object with your chosen value of the
   field's original JSON type. Tags are resolved as a whole list, so a deletion
   is not silently undone by a union. `C-c C-s` returns to the source draft.
4. `C-x C-s` saves either draft locally without syncing. `C-c C-c` saves both
   drafts, rejects remaining text markers or unresolved metadata, and applies
   the reviewed result to your managed local document. It does **not** upload.
5. Inspect the result, then `C-c b p` uploads against the captured REMOTE
   revision. A newer server edit returns another conflict; start another merge
   with your reviewed result as LOCAL. Ordinary later source saves also follow
   `bordercore-auto-push`.

If the original source, staged metadata, or captured remote snapshot changes
during review, applying the old draft is refused. Return to the managed source
and use `C-u C-c b s` to start a fresh draft; the old files are retained so you
can copy useful reviewed edits across. Merely closing the draft leaves the
original conflict untouched. After restarting Emacs, reopen the managed source
and use `C-c b s` to resume the saved draft. Unsaved draft typing uses ordinary
Emacs auto-save recovery.

If the remote source format changed, the client does not automatically combine
different syntaxes. It shows all three versions and asks you to confirm that
your reviewed result is valid in the remote format before applying it. It does
not automatically convert Org to Markdown or Markdown to Org.

Merge sessions live in private `merge-…/` directories beside `state.json`, with
`context.json` (original snapshots), `source`, and `metadata.json`. They remain
after successful application as local recovery copies; there is no automatic
archive cleanup yet. Do not edit `context.json` or repurpose a draft as the
managed source file.

Applying writes a prepared transition to the journal before replacing source
or advancing the base. If interrupted, reopening completes that exact transition
locally. If an external edit appeared meanwhile, recovery stops and preserves
all copies for manual review. No request is sent while a transition is pending.

## Files and recovery

The default root is `bordercore/` beneath `user-emacs-directory`:

```text
<cache>/<SHA256(server-origin)>/<UUID>/
  document.org  (or document.md)
  state.json
```

Source is a normal UTF-8 file suitable for navigation, backups, and explicitly
adding to Org agenda files. The private journal records server identity, exact
base revision/source/metadata, staged metadata, a submitted snapshot, and any
remote conflict. Source and journal have mode 0600; each document directory has
mode 0700. Cache and backup files contain private document text, not credentials.

File-local variables/evaluation are suppressed for cached documents when this
package is loaded. This prevents old embedded upload hooks from being activated
by opening server source. Your normal global Emacs hooks still apply. Load the
package before opening these files and do not configure a global legacy uploader
to watch this cache.

The initial source filename stays stable if the server later changes the
document's format; the saved format selects the correct major mode on reopen.
Do not move or rename managed files or hand-edit the journal. Journals are locked
while open, and externally changed journals stop synchronization.

A pending request is journaled before transmission. After a network failure or
process restart, push first performs a GET. If the submitted changes are present,
it acknowledges them; if the server still exactly matches the original base,
it keeps the local edit pending for a subsequent explicit push. Other outcomes
become conflicts. A remote deletion or access failure preserves the local file
and never recreates the server document automatically.

On a conflict, retain the entire directory. Do not delete the journal or replace
its revision number to force a save: doing so loses the common ancestor needed
for reconciliation. Use the reviewed merge workflow above. A corrupted or
partial cache also fails closed; preserve all files for recovery.

## Validation

From the repository root:

```sh
emacs --batch -Q -L clients/emacs \
  -f batch-byte-compile clients/emacs/bordercore.el clients/emacs/bordercore-merge.el
emacs --batch -Q -L clients/emacs \
  -l clients/emacs/tests/bordercore-test.el \
  -l clients/emacs/tests/bordercore-merge-test.el \
  -l clients/emacs/tests/bordercore-http-test.el \
  -f ert-run-tests-batch-and-exit
```

Tests use disposable files, queued fake responses, and real curl against the
loopback server. They include real diff3 and Ediff, interrupted merge application,
repeated server races, and a separate Emacs process killed mid-request and
reopened from its durable journal. No production data or credentials are used.
The Django owner-scoped title-search test belongs to the isolated backend suite;
never run it using the repository's production-backed default database settings.
