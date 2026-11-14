"""Disposable loopback Bordercore API for Emacs demos/tests; never uses Django.

All state is in memory. Ctrl-C resets it. Token: demo-only. The control endpoint
simulates another editor or a lost response, and is deliberately loopback-only.
"""
import argparse
import copy
import json
import socket
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

UUID = "11111111-2222-3333-4444-555555555555"
INITIAL = {
    "uuid": UUID, "revision": 1, "content_format": "org",
    "content": "* Bordercore demo\nEdit this in Org-mode, then save.\n",
    "name": "Disposable Emacs demo", "date": "2026-11-13", "note": "",
    "tags": ["demo"], "importance": 0, "is_note": True, "math_support": False,
}


class Handler(BaseHTTPRequestHandler):
    document = copy.deepcopy(INITIAL)
    history = {1: copy.deepcopy(INITIAL)}
    drop_next_patch = False
    redirected_requests = 0

    def log_message(self, *_args):
        pass

    def reply(self, status, body):
        raw = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def authorized(self):
        if self.headers.get("Authorization") != "Token demo-only":
            self.reply(401, {"detail": "Use the demo-only token"})
            return False
        return True

    def do_GET(self):
        if self.path == "/__control__/stolen":
            type(self).redirected_requests += 1
            return self.reply(200, {})
        if not self.authorized():
            return
        path = urlsplit(self.path).path
        if path == "/api/blobs/redirect/":
            self.send_response(302)
            self.send_header("Location", "/__control__/stolen")
            self.end_headers()
            return
        if path == "/api/blobs/":
            query = parse_qs(urlsplit(self.path).query).get("search", [""])[0].lower()
            rows = [self.document] if query in self.document["name"].lower() else []
            return self.reply(200, {"count": len(rows), "next": None, "results": rows})
        if path == f"/api/blobs/{UUID}/":
            return self.reply(200, self.document)
        if path == f"/api/blobs/{UUID}/revisions/":
            return self.reply(200, {"next": None, "results": [
                {"revision": r, "created": "local demo", "summary": "Demo edit"} for r in sorted(self.history, reverse=True)]})
        prefix = f"/api/blobs/{UUID}/revisions/"
        if path.startswith(prefix):
            try:
                revision = int(path[len(prefix):].strip("/"))
                return self.reply(200, {"revision": revision, "snapshot": self.history[revision]})
            except (ValueError, KeyError):
                pass
        self.reply(404, {"detail": "Not found"})

    def do_POST(self):
        if self.path != "/__control__/":
            return self.reply(404, {})
        payload = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
        if payload.get("action") == "ai-edit":
            type(self).document = {**self.document, "content": payload.get("content", "* AI update\nAdded by another editor.\n"),
                                   "revision": self.document["revision"] + 1}
            self.history[self.document["revision"]] = copy.deepcopy(self.document)
        elif payload.get("action") == "drop-next-patch":
            type(self).drop_next_patch = True
        self.reply(200, {"revision": self.document["revision"], "redirected_requests": self.redirected_requests})

    def do_PATCH(self):
        if not self.authorized():
            return
        if self.path != f"/api/blobs/{UUID}/":
            return self.reply(404, {})
        payload = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
        if payload.pop("expected_revision", None) != self.document["revision"]:
            return self.reply(409, {"detail": "Document changed", "revision": self.document["revision"]})
        if payload:
            type(self).document = {**self.document, **payload, "revision": self.document["revision"] + 1}
            self.history[self.document["revision"]] = copy.deepcopy(self.document)
        if self.drop_next_patch:
            type(self).drop_next_patch = False
            self.connection.shutdown(socket.SHUT_RDWR)
            self.connection.close()
            return
        self.reply(200, self.document)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8766)
    args = parser.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(json.dumps({"port": server.server_port, "uuid": UUID}), flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
