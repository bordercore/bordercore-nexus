#!/usr/bin/env python3
"""Read-only Org/Markdown migration inventory; never imports Django or uploaders.

Remote access is opt-in and uses GET only. Existing exports are inspected as
data: no Emacs, file-local hooks, Babel, Watchman mutations, or conversion runs.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import difflib
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
from urllib.parse import urlsplit
import uuid

MAX_BYTES = 16 * 1024 * 1024
PROPERTY = re.compile(r"^:([^:]*):\s+(.*)")
IGNORE = re.compile(r"-\*\*- |^#\+OPTIONS:|^:PROPERTIES:|^:END:")
FIELDS = "uuid,name,content,content_format,revision,modified,date,note,tags,is_note,importance,math_support"


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def read_regular(path: Path) -> tuple[bytes, dict]:
    """Bounded, non-following read; flag a source that changes during capture."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        before = os.fstat(stream.fileno())
        if not stat.S_ISREG(before.st_mode) or before.st_size > MAX_BYTES:
            raise ValueError("not a regular file or exceeds 16 MiB")
        raw = stream.read(MAX_BYTES + 1)
        after = os.fstat(stream.fileno())
    if len(raw) > MAX_BYTES or (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise ValueError("file changed during capture or exceeds 16 MiB")
    return raw, {"sha256": digest(raw), "bytes": len(raw), "mtime_ns": after.st_mtime_ns}


def write_private(path: Path, raw: bytes) -> None:
    with path.open("xb") as stream:
        os.chmod(path, 0o600)
        stream.write(raw)


def write_json(path: Path, value: object) -> None:
    write_private(path, (json.dumps(value, indent=2, ensure_ascii=False) + "\n").encode())


def valid_uuid(value: str) -> str | None:
    try:
        parsed = str(uuid.UUID(value))
        return parsed if parsed == value.lower() else None
    except (ValueError, AttributeError):
        return None


def org_header(text: str) -> dict[str, list[str]]:
    """Only the top-level property drawer before the first heading is identity."""
    values: dict[str, list[str]] = defaultdict(list)
    drawer = False
    for line in text.splitlines():
        if re.match(r"^\*+\s|^#\+begin_", line, re.I):
            break
        if line.upper() == ":PROPERTIES:":
            drawer = True
        elif drawer and line.upper() == ":END:":
            break
        elif drawer:
            match = re.match(r"^:([^:]+):[ \t]*(.*)$", line)
            if match:
                values[match[1].lower()].append(match[2].strip())
    return dict(values)


def legacy_payload(text: str) -> tuple[str, dict[str, str], dict[str, list[str]]]:
    """Reproduce the observed underscore uploader's text parser, without running it.

    Its property regex is deliberately broad and the last occurrence wins. That
    behavior is evidence to report, not a trustworthy document identity parser.
    """
    lines = []
    properties = {}
    occurrences: dict[str, list[str]] = defaultdict(list)
    # The uploader opens in universal-newline mode with errors='replace'.
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    for raw in text.splitlines(keepends=True):
        if IGNORE.search(raw.strip()):
            continue
        match = PROPERTY.search(raw.rstrip("\n"))
        if match:
            key, value = match[1].lower(), match[2]
            properties[key] = value
            occurrences[key].append(value)
        else:
            lines.append(raw)
    return "".join(lines), properties, dict(occurrences)


def features(text: str) -> dict:
    patterns = {
        "headings": r"^\*+ ", "table_rows": r"^[ \t]*\|",
        "source_blocks": r"^[ \t]*#\+begin_src\b", "property_drawers": r"^[ \t]*:PROPERTIES:",
        "includes_or_setup": r"^[ \t]*#\+(?:include|setupfile):",
        "local_file_links": r"\[\[file:", "file_local_hooks": r"after-save-hook|\beval:",
    }
    return {key: len(re.findall(pattern, text, re.M | re.I)) for key, pattern in patterns.items()}


def comparison_detail(export_text: str, payload: str, remote: str) -> str:
    """Recognize exact historical parser artifacts without calling them safe edits."""
    if payload == remote:
        return "exact_stored_payload"
    if payload.strip() == remote.strip():
        return "outer_whitespace_only"
    # The older hyphen-named uploader stripped lines before property matching
    # and appended its final raw line a second time via a for/else block.
    lines = export_text.replace("\r\n", "\n").replace("\r", "\n").splitlines(keepends=True)
    historic = "".join(line for line in lines if not IGNORE.search(line.strip())
                       and not PROPERTY.search(line.strip()))
    if lines and (historic + lines[-1]).strip() == remote.strip():
        return "matches_historical_duplicate_last_line_parser"
    return "requires_content_review"


def validate_origin(server: str) -> str:
    parts = urlsplit(server)
    if (parts.username or parts.password or parts.query or parts.fragment or parts.path not in ("", "/")
            or not parts.hostname or (parts.scheme != "https" and not
                                      (parts.scheme == "http" and parts.hostname in ("127.0.0.1", "localhost", "::1")))):
        raise ValueError("use an HTTPS origin; HTTP is allowed only on loopback")
    return server.rstrip("/")


def curl_quote(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"').replace("\r", "\\r").replace("\n", "\\n") + '"'


def fetch_remote(server: str, identity: str, token: str) -> tuple[int, dict | None]:
    """One bounded GET, no redirects/curlrc, token only in stdin, never argv."""
    server = validate_origin(server)
    if not valid_uuid(identity) or not token or "\n" in token or "\r" in token:
        raise ValueError("invalid UUID or credential")
    config = f'url = {curl_quote(server + "/api/blobs/" + identity + "/?fields=" + FIELDS)}\n'
    config += f'header = {curl_quote("Authorization: Token " + token)}\nrequest = "GET"\n'
    result = subprocess.run(
        ["curl", "-q", "--fail-with-body", "--silent", "--show-error", "--proto", "=https,http",
         "--max-time", "25", "--connect-timeout", "10", "--max-filesize", str(MAX_BYTES),
         "--write-out", "\n%{http_code}", "--config", "-"],
        input=config, text=True, encoding="utf-8", capture_output=True, timeout=30,
    )
    body, _, status_text = result.stdout.rpartition("\n")
    status = int(status_text) if status_text.isdigit() else 0
    if result.returncode not in (0, 22):
        return 0, {"error_response": body, "observed_http_status": status}
    if status != 200:
        # Retain server error bodies privately, not in the human-facing report.
        return status, {"error_response": body} if body else None
    data = json.loads(body)
    if not isinstance(data, dict) or data.get("uuid") != identity or not isinstance(data.get("content"), str):
        raise ValueError("API returned an invalid document identity or source")
    return status, {key: data[key] for key in FIELDS.split(",") if key in data}


def watchman_evidence(root: Path) -> dict:
    """Inspect only existing triggers; never spawn or mutate Watchman."""
    try:
        result = subprocess.run(["watchman", "--no-spawn", "trigger-list", str(root)],
                                capture_output=True, text=True, timeout=10)
        data = json.loads(result.stdout)
        if result.returncode or "error" in data:
            return {"status": "unavailable"}
        triggers = []
        for trigger in data.get("triggers", []):
            command = trigger.get("command", [])
            # Never persist the trigger environment or arbitrary command args.
            scripts = [arg for arg in command if arg.startswith("/") and arg.endswith(".py")]
            row = {"name": trigger.get("name"), "expression": trigger.get("expression"),
                   "executable": Path(command[0]).name if command else None,
                   "scripts": scripts, "known_flags": [arg for arg in command if arg in ("--verbose", "--file", "--dir", "-v")],
                   "append_files": trigger.get("append_files"), "script_hashes": {}}
            for script in scripts:
                try:
                    row["script_hashes"][script] = read_regular(Path(script))[1]["sha256"]
                except (OSError, ValueError):
                    row["script_hashes"][script] = "unreadable"
            triggers.append(row)
        return {"status": "inspected", "triggers": triggers}
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return {"status": "unavailable"}


def scan(root: Path, output: Path, *, fetch=None, watchman=False) -> dict:
    root, output = root.resolve(), output.resolve()
    if not root.is_dir() or output == root or root in output.parents:
        raise ValueError("source must be a directory and output must be outside it")
    output.mkdir(mode=0o700, parents=False, exist_ok=False)
    (output / "snapshots").mkdir(mode=0o700)
    rows = []
    skipped = []
    paths = []
    for directory, subdirs, files in os.walk(root, followlinks=False):
        subdirs[:] = sorted(d for d in subdirs if not (Path(directory) / d).is_symlink())
        for name in sorted(files):
            path = Path(directory) / name
            if path.suffix.lower() in (".org", ".md"):
                paths.append(path)
    path_set = set(paths)
    for path in sorted(paths):
        if path.suffix.lower() == ".md" and path.with_suffix(".org") in path_set:
            continue
        relative = str(path.relative_to(root))
        folder = output / "snapshots" / digest(relative.encode())[:20]
        row = {"path": relative, "kind": "org" if path.suffix.lower() == ".org" else "orphan_markdown",
               "flags": [], "comparison": "not_checked", "source_export_equivalence": "not_verified"}
        try:
            raw, info = read_regular(path)
            text = raw.decode("utf-8")
        except (OSError, ValueError, UnicodeError) as error:
            skipped.append({"path": relative, "reason": type(error).__name__})
            continue
        folder.mkdir(mode=0o700)
        write_private(folder / ("local.org" if row["kind"] == "org" else "local.md"), raw)
        row.update(local=info, snapshot=str(folder.relative_to(output)), features=features(text))
        header = org_header(text) if row["kind"] == "org" else {}
        ids = header.get("uuid", [])
        identity = valid_uuid(ids[0]) if len(ids) == 1 else None
        if row["kind"] == "org" and not identity:
            row["flags"].append("invalid_or_missing_top_level_uuid")
        row["header"] = header
        export_path = path.with_suffix(".md")
        payload = None
        if export_path.is_file():
            try:
                export_raw, export_info = read_regular(export_path)
                payload, properties, occurrences = legacy_payload(export_raw.decode("utf-8", errors="replace"))
                write_private(folder / "stored-export.md", export_raw)
                write_private(folder / "legacy-payload.md", payload.encode())
                row.update(export=export_info, export_properties=properties)
                export_uuid = valid_uuid(properties.get("uuid", ""))
                row["export_uuid"] = export_uuid
                if row["kind"] == "orphan_markdown":
                    identity = export_uuid
                elif export_uuid != identity:
                    row["flags"].append("export_uuid_mismatch")
                if len(occurrences.get("uuid", [])) > 1:
                    row["flags"].append("multiple_export_uuid_properties")
                if info["mtime_ns"] > export_info["mtime_ns"] and row["kind"] == "org":
                    row["flags"].append("org_newer_than_stored_export")
            except (OSError, ValueError) as error:
                row["flags"].append("unreadable_export:" + type(error).__name__)
        else:
            row["flags"].append("no_stored_markdown_export")
        row["uuid"] = identity
        rows.append(row)

    owners: dict[str, list[str]] = defaultdict(list)
    for row in rows:
        if row["uuid"]:
            owners[row["uuid"]].append(row["path"])
    remote_cache = {}
    if fetch:
        for identity in sorted(owners):
            try:
                remote_cache[identity] = fetch(identity)
            except (OSError, ValueError, subprocess.TimeoutExpired):
                remote_cache[identity] = (0, None)
    for row in rows:
        identity = row["uuid"]
        folder = output / row["snapshot"]
        if identity and len(owners[identity]) > 1:
            row["flags"].append("duplicate_local_uuid")
        if identity not in remote_cache:
            continue
        status, remote = remote_cache[identity]
        row["http_status"] = status
        if status != 200 or remote is None:
            row["comparison"] = "remote_unavailable"
            if remote and "observed_http_status" in remote:
                row["observed_http_status"] = remote["observed_http_status"]
            if remote and "error_response" in remote:
                write_private(folder / "http-error.txt", remote["error_response"].encode())
            continue
        write_json(folder / "remote.json", remote)
        write_private(folder / "remote-source.txt", remote["content"].encode())
        revision = remote.get("revision")
        row["remote"] = {k: remote.get(k) for k in ("name", "revision", "content_format", "modified")}
        row["remote"]["sha256"] = digest(remote["content"].encode())
        row["revision_capable"] = type(revision) is int and revision > 0 and remote.get("content_format") in ("org", "markdown")
        if not row["revision_capable"]:
            row["flags"].append("remote_revision_contract_unavailable")
        if remote.get("content_format") == "org" and row["kind"] == "org":
            compared = (folder / "local.org").read_bytes().decode("utf-8")
            label = "org_source"
        elif remote.get("content_format") in (None, "markdown") and (folder / "legacy-payload.md").exists():
            compared = (folder / "legacy-payload.md").read_bytes().decode("utf-8")
            label = "stored_export_payload"
        else:
            row["comparison"] = "no_comparable_source"
            continue
        row["comparison"] = label + ("_matches" if compared == remote["content"] else "_differs")
        if label == "stored_export_payload":
            row["comparison_detail"] = comparison_detail(
                (folder / "stored-export.md").read_bytes().decode("utf-8", errors="replace"), compared, remote["content"])
        if compared != remote["content"]:
            diff = difflib.unified_diff(
                compared.splitlines(keepends=True), remote["content"].splitlines(keepends=True),
                fromfile=label, tofile="remote_source")
            write_private(folder / "local-vs-remote.diff", "".join(
                line if line.endswith("\n") else line + "\n\\ No newline at end of file\n"
                for line in diff).encode())
        properties = row.get("export_properties", {})
        drift = []
        if "title" in properties and properties["title"] != remote.get("name"):
            drift.append("title")
        if "tags" in properties:
            tags = {tag.strip() for tag in re.split(r"[;,]", properties["tags"]) if tag.strip()}
            if tags != set(remote.get("tags") or []):
                drift.append("tags")
        row["export_metadata_differences"] = drift
    report = {"created_utc": datetime.now(timezone.utc).isoformat(), "root": str(root),
              "tool_sha256": digest(Path(__file__).read_bytes()),
              "policy": "Read-only observations; no row is authorization or proof that migration is safe.",
              "comparison_basis": "Stored Markdown interpreted with the observed underscore uploader's parser; never a fresh Org export.",
              "watchman": watchman_evidence(root) if watchman else {"status": "not_requested"},
              "summary": dict(Counter(row["comparison"] for row in rows)),
              "difference_details": dict(Counter(row["comparison_detail"] for row in rows if "comparison_detail" in row)),
              "documents": rows, "skipped": skipped}
    write_json(output / "inventory.json", report)
    write_private(output / "report.md", markdown_report(report).encode())
    return report


def markdown_report(report: dict) -> str:
    def cell(value):
        return str(value or "—").replace("|", "\\|").replace("\n", " ").replace("\r", " ")
    lines = ["# Bordercore migration inventory", "", f"Captured: {report['created_utc']}", "",
             report["policy"], "", report["comparison_basis"], "",
             "A match does not establish that current Org source includes all remote edits. Timestamps are advisory only.",
             "No exports, hooks, uploaders, or document writes were executed. Snapshots contain private source text.", "",
             "## Counts", ""]
    lines.extend(f"- {key}: {value}" for key, value in sorted(report["summary"].items()))
    lines.extend(f"- Difference detail — {key}: {value}" for key, value in sorted(report["difference_details"].items()))
    lines += [f"- Skipped/unreadable files: {len(report['skipped'])}", "", "## Active uploader evidence", "",
              "Only selected trigger fields are retained; trigger environments are excluded.", "",
              "```json", json.dumps(report["watchman"], indent=2), "```", "", "## Documents", "",
              "| Local file | UUID | Comparison | Review flags | Snapshots |", "| --- | --- | --- | --- | --- |"]
    for row in report["documents"]:
        flags = row["flags"] + row.get("export_metadata_differences", []) + ([row["comparison_detail"]] if "comparison_detail" in row else [])
        lines.append(f"| {cell(row['path'])} | {cell(row['uuid'])} | {row['comparison']} | {cell(', '.join(flags))} | [files]({row['snapshot']}/) |")
    lines += ["", "## Before any pilot writes", "",
              "1. Verify the intended backend/frontend revision and renderer are deployed in sandbox.",
              "2. Select representative prose, tables, code, and heavier Org documents; review both stored copies and metadata.",
              "3. Produce a safe fresh export/comparison before claiming source equivalence; never run embedded upload hooks.",
              "4. Reconcile differences without assuming a common ancestor or attributing them to AI from timestamps.",
              "5. Disable/exclude the actual legacy upload route for each chosen document before conversion.",
              "6. Re-read current remote source/revision before a separately authorized conditional migration.", ""]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path, help="new private directory outside source root")
    parser.add_argument("--watchman", action="store_true", help="inspect existing trigger definitions")
    parser.add_argument("--fetch-remote", action="store_true", help="GET identified documents; never write")
    parser.add_argument("--server", default="https://www.bordercore.com")
    parser.add_argument("--secrets-file", type=Path, help="read DRF_TOKEN_JERRELL without sourcing the file; production origin only")
    args = parser.parse_args()
    server = validate_origin(args.server)
    fetch = None
    if args.fetch_remote:
        token = os.environ.get("BORDERCORE_API_TOKEN", "")
        if args.secrets_file:
            if server != "https://www.bordercore.com":
                parser.error("production secrets may only be used with https://www.bordercore.com")
            for line in args.secrets_file.read_text().splitlines():
                if line.startswith("DRF_TOKEN_JERRELL="):
                    token = line.partition("=")[2].strip().strip("\"'")
                    break
        if not token:
            parser.error("set BORDERCORE_API_TOKEN or supply --secrets-file")
        fetch = lambda identity: fetch_remote(server, identity, token)
    report = scan(args.root, args.output, fetch=fetch, watchman=args.watchman)
    print(json.dumps({"output": str(args.output), "documents": len(report["documents"]),
                      "summary": report["summary"], "skipped": len(report["skipped"])}))


if __name__ == "__main__":
    main()
