"""Check the rehearsal client cannot target production or follow redirects."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import sys
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from local_sandbox import browser_route_allowed, request


class SandboxClientTests(unittest.TestCase):
    def test_browser_gate_blocks_unrelated_actions_and_upload_routes(self):
        identity = "12546ccd-fa3e-44ba-a0f2-06227452d47c"
        for method, route in [("GET", f"/blob/{identity}/"), ("POST", f"/blob/{identity}/update/"),
                              ("POST", "/blob/preview/"), ("GET", "/static/vite/editor.js")]:
            self.assertTrue(browser_route_allowed(method, route))
        for method, route in [("POST", f"/blob/{identity}/"), ("DELETE", f"/blob/{identity}/update/"),
                              ("POST", "/blob/create/"), ("GET", f"/blob/clone/{identity}"),
                              ("POST", "/blob/update_cover_image"), ("GET", "/__admin/"),
                              ("POST", "/static/vite/editor.js")]:
            self.assertFalse(browser_route_allowed(method, route))

    def test_non_loopback_and_non_document_routes_rejected_before_network(self):
        with patch("local_sandbox.build_opener") as opener:
            for origin in ["https://www.bordercore.com", "http://example.org", "http://127.0.0.1:1234/path",
                           "http://user:pass@127.0.0.1:1234", "http://127.0.0.1:1234?next=remote"]:
                with self.assertRaises(ValueError):
                    request(origin, "dummy", "POST", "/api/blobs/", {})
            with self.assertRaises(ValueError):
                request("http://127.0.0.1:1234", "dummy", "POST", "/unrelated/", {})
            opener.assert_not_called()

    def test_redirect_is_returned_without_replaying_request(self):
        calls = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def do_POST(self):
                calls.append(self.path)
                body = b'{"detail":"redirect"}'
                self.send_response(302)
                self.send_header("Location", "/stolen/")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                calls.append(self.path)
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"{}")

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            status, body = request(f"http://127.0.0.1:{server.server_port}", "dummy", "POST", "/api/blobs/", {})
            self.assertEqual(status, 302)
            self.assertEqual(body, {"detail": "redirect"})
            self.assertEqual(calls, ["/api/blobs/"])
        finally:
            server.shutdown()
            server.server_close()
            thread.join()


if __name__ == "__main__":
    unittest.main()
