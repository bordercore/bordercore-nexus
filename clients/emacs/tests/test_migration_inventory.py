"""Standalone tests: no Django, credentials, or production services."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import migration_inventory as inv

UUID = "11111111-2222-3333-4444-555555555555"
OTHER = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"


class InventoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "docs"
        self.root.mkdir()
        self.output = Path(self.temp.name) / "report"

    def fixture(self, name="sample", identity=UUID, body="* Topic\nLocal body\n"):
        org = f":PROPERTIES:\n:Uuid: {identity}\n:Title: Title\n:END:\n{body}"
        md = f":Uuid: {identity}\n:Title: Title\n\n# Topic\nLocal body\n"
        (self.root / (name + ".org")).write_text(org)
        (self.root / (name + ".md")).write_text(md)
        return org, inv.legacy_payload(md)[0]

    def test_blank_template_and_incidental_ids_are_not_identities(self):
        self.assertEqual(inv.org_header(":PROPERTIES:\n:Uuid: \n:Tags: \n:END:\n")["uuid"], [""])
        self.assertFalse(inv.valid_uuid(""))
        self.assertFalse(inv.org_header(f"* Example\n:PROPERTIES:\n:Uuid: {UUID}\n:END:"))
        self.assertFalse(inv.org_header(f"#+begin_src org\n:PROPERTIES:\n:Uuid: {UUID}\n:END:"))

    def test_observed_legacy_parser_keeps_actual_quirks(self):
        body, props, occurrences = inv.legacy_payload(
            f"-**- after-save-hook: do-not-run -**-\r\n:Uuid: {UUID}\r\n"
            f" indented text\r\n:Uuid: {OTHER}\r\nlast")
        self.assertEqual(body, " indented text\nlast")
        self.assertEqual(props["uuid"], OTHER)
        self.assertEqual(len(occurrences["uuid"]), 2)

    def test_historical_artifacts_are_distinct_from_content_changes(self):
        exported = f":Uuid: {UUID}\n\n# Topic\nLast line\n"
        body = inv.legacy_payload(exported)[0]
        self.assertEqual(inv.comparison_detail(exported, body, body), "exact_stored_payload")
        self.assertEqual(inv.comparison_detail(exported, body, body.strip()), "outer_whitespace_only")
        self.assertEqual(inv.comparison_detail(exported, body, (body + "Last line\n").strip()),
                         "matches_historical_duplicate_last_line_parser")
        self.assertEqual(inv.comparison_detail(exported, body, body + "New remote section\n"), "requires_content_review")

    def test_hooks_remain_data_and_credential_never_enters_argv(self):
        marker = Path(self.temp.name) / "must-not-exist"
        self.fixture(body=f"# Local Variables:\n# eval: (write-region \"bad\" nil \"{marker}\")\n# End:\n")
        inv.scan(self.root, self.output)
        self.assertFalse(marker.exists())
        response = subprocess.CompletedProcess([], 0, json.dumps({"uuid": UUID, "content": "text"}) + "\n200")
        with patch.object(inv.subprocess, "run", return_value=response) as run:
            inv.fetch_remote("https://example.org", UUID, "test-secret")
        self.assertNotIn("test-secret", repr(run.call_args.args[0]))
        self.assertIn('request = "GET"', run.call_args.kwargs["input"])

    def test_matching_export_is_not_source_equivalence_and_no_writes_occur(self):
        _, body = self.fixture()
        before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in self.root.iterdir()}
        calls = []
        def fetch(identity):
            calls.append(identity)
            return 200, {"uuid": identity, "content": body, "name": "Title", "tags": []}
        report = inv.scan(self.root, self.output, fetch=fetch)
        row = report["documents"][0]
        self.assertEqual(calls, [UUID])
        self.assertEqual(row["comparison"], "stored_export_payload_matches")
        self.assertEqual(row["source_export_equivalence"], "not_verified")
        self.assertIn("remote_revision_contract_unavailable", row["flags"])
        self.assertEqual(before, {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in self.root.iterdir()})
        self.assertEqual(self.output.stat().st_mode & 0o777, 0o700)
        for path in self.output.rglob("*"):
            self.assertEqual(path.stat().st_mode & 0o777, 0o700 if path.is_dir() else 0o600)

    def test_divergence_preserves_both_sides_and_metadata(self):
        org, _ = self.fixture()
        report = inv.scan(self.root, self.output, fetch=lambda identity: (200, {
            "uuid": identity, "content": "# Remote only\n", "name": "Changed title", "tags": [],
            "revision": 2, "content_format": "markdown"}))
        row = report["documents"][0]
        folder = self.output / row["snapshot"]
        self.assertEqual((folder / "local.org").read_text(), org)
        self.assertEqual((folder / "remote-source.txt").read_text(), "# Remote only\n")
        self.assertIn("+", (folder / "local-vs-remote.diff").read_text())
        self.assertTrue(row["revision_capable"])
        self.assertEqual(row["export_metadata_differences"], ["title"])

    def test_duplicate_mapping_and_mismatched_export_are_flagged(self):
        self.fixture("one")
        self.fixture("two")
        (self.root / "two.md").write_text(f":Uuid: {OTHER}\n:Uuid: {OTHER}\nOther content")
        rows = inv.scan(self.root, self.output)["documents"]
        self.assertTrue(all("duplicate_local_uuid" in row["flags"] for row in rows))
        self.assertIn("export_uuid_mismatch", rows[1]["flags"])
        self.assertIn("multiple_export_uuid_properties", rows[1]["flags"])

    def test_missing_export_missing_remote_and_orphan_markdown_are_distinct(self):
        self.fixture()
        (self.root / "sample.md").unlink()
        (self.root / "orphan.md").write_text(f":Uuid: {OTHER}\nOrphan")
        report = inv.scan(self.root, self.output, fetch=lambda identity: (404, None))
        self.assertEqual(len(report["documents"]), 2)
        self.assertEqual(report["documents"][0]["kind"], "orphan_markdown")
        self.assertIn("no_stored_markdown_export", report["documents"][1]["flags"])
        self.assertTrue(all(row["comparison"] == "remote_unavailable" for row in report["documents"]))

    def test_no_symlink_reads_and_no_output_in_watched_source(self):
        outside = Path(self.temp.name) / "outside.org"
        outside.write_text("do not capture")
        (self.root / "link.org").symlink_to(outside)
        report = inv.scan(self.root, self.output)
        self.assertEqual(report["documents"], [])
        self.assertEqual(report["skipped"][0]["path"], "link.org")
        with self.assertRaises(ValueError):
            inv.scan(self.root, self.root / "bad-output")
        self.assertFalse((self.root / "bad-output").exists())
        with self.assertRaises(FileExistsError):
            inv.scan(self.root, self.output)

    def test_remote_org_comparison_preserves_crlf_differences(self):
        org, _ = self.fixture()
        (self.root / "sample.org").write_bytes(org.replace("\n", "\r\n").encode())
        report = inv.scan(self.root, self.output, fetch=lambda identity: (200, {
            "uuid": identity, "content": org, "content_format": "org", "revision": 1}))
        self.assertEqual(report["documents"][0]["comparison"], "org_source_differs")

    def test_watchman_evidence_excludes_environment_and_secrets(self):
        result = subprocess.CompletedProcess([], 0, json.dumps({"triggers": [{
            "name": "uploader", "command": ["python3", "--token=DO-NOT-PRINT", "--file"],
            "environment": {"TOKEN": "DO-NOT-PRINT"}, "expression": ["match", "*.md"]}]}))
        with patch.object(inv.subprocess, "run", return_value=result) as run:
            evidence = inv.watchman_evidence(self.root)
        self.assertNotIn("DO-NOT-PRINT", json.dumps(evidence))
        self.assertEqual(run.call_args.args[0][1:3], ["--no-spawn", "trigger-list"])

    def test_unsafe_origins_are_rejected(self):
        for url in ["http://example.org", "https://user:pass@example.org", "https://example.org/path", "https://example.org?x=y"]:
            with self.assertRaises(ValueError):
                inv.validate_origin(url)

    def test_partial_200_response_is_not_treated_as_a_document(self):
        self.fixture()
        result = subprocess.CompletedProcess([], 28, '{"partial":\n200')
        with patch.object(inv.subprocess, "run", return_value=result):
            report = inv.scan(self.root, self.output, fetch=lambda identity: inv.fetch_remote(
                "https://example.org", identity, "dummy"))
        row = report["documents"][0]
        self.assertEqual(row["http_status"], 0)
        self.assertEqual(row["observed_http_status"], 200)
        self.assertEqual(row["comparison"], "remote_unavailable")
        self.assertEqual((self.output / row["snapshot"] / "http-error.txt").read_text(), '{"partial":')

    def test_real_transport_uses_get_only_and_does_not_follow_redirects(self):
        requests = []
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass
            def do_GET(self):
                requests.append((self.command, self.path))
                if OTHER in self.path:
                    self.send_response(302)
                    self.send_header("Location", "/stolen")
                    self.end_headers()
                else:
                    raw = json.dumps({"uuid": UUID, "content": "safe"}).encode()
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            origin = f"http://127.0.0.1:{server.server_port}"
            self.assertEqual(inv.fetch_remote(origin, UUID, "dummy")[1]["content"], "safe")
            self.assertEqual(inv.fetch_remote(origin, OTHER, "dummy"), (302, None))
            self.assertEqual(len(requests), 2)
            self.assertTrue(all(method == "GET" and path.startswith("/api/blobs/") for method, path in requests))
        finally:
            server.shutdown()
            server.server_close()
            thread.join()


if __name__ == "__main__":
    unittest.main()
