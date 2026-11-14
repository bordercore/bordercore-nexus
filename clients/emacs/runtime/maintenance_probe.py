"""Exercise the candidate Nginx maintenance include in a disposable container.

Uses synthetic upstreams, loopback only, and /tmp plus /var/lib/bordercore tmpfs.
Must never be run on the production host: the flag path is the proposed live path.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import build_opener, ProxyHandler, Request


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--disposable-container", action="store_true", required=True)
    args = parser.parse_args()
    if not args.disposable_container or not Path("/.dockerenv").exists():
        raise RuntimeError("This test is for a disposable container only")
    flag = Path("/var/lib/bordercore/maintenance.enabled")
    if flag.exists():
        raise RuntimeError("Do not reuse an existing maintenance flag")
    calls = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_GET(self):
            calls.append(self.path)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"synthetic-upstream")

        do_POST = do_GET

    upstream = ThreadingHTTPServer(("127.0.0.1", 8081), Handler)
    threading.Thread(target=upstream.serve_forever, daemon=True).start()
    opener = build_opener(ProxyHandler({}))

    def request(path, method="GET", upgrade=False):
        headers = {"Connection": "Upgrade", "Upgrade": "websocket"} if upgrade else {}
        req = Request("http://127.0.0.1:8080" + path, method=method, headers=headers)
        try:
            response = opener.open(req, timeout=5)
        except HTTPError as error:
            response = error
        with response:
            response.read()
            return response.status, response.headers.get("Retry-After")

    with tempfile.TemporaryDirectory(prefix="bordercore-nginx-") as directory:
        root = Path(directory)
        config = root / "nginx.conf"
        config.write_text(f'''pid {root}/nginx.pid;
error_log {root}/error.log;
events {{ worker_connections 32; }}
http {{
 access_log off;
 client_body_temp_path {root}/body;
 proxy_temp_path {root}/proxy;
 fastcgi_temp_path {root}/fastcgi;
 uwsgi_temp_path {root}/uwsgi;
 scgi_temp_path {root}/scgi;
 server {{
  listen 127.0.0.1:8080;
  location /static/ {{ return 200 "static-still-available"; }}
  location / {{
   include /opt/bordercore-probe/document-maintenance.conf;
   proxy_pass http://127.0.0.1:8081;
  }}
  location /ws/ {{
   include /opt/bordercore-probe/document-maintenance.conf;
   proxy_pass http://127.0.0.1:8081;
  }}
 }}
}}
''')
        subprocess.run(["nginx", "-t", "-c", str(config)], check=True, capture_output=True)
        with (root / "process.log").open("wb") as log:
            nginx = subprocess.Popen(["nginx", "-c", str(config), "-g", "daemon off;"], stdout=log, stderr=log)
            try:
                for _ in range(50):
                    try:
                        assert request("/ready") == (200, None)
                        break
                    except OSError:
                        time.sleep(.1)
                else:
                    raise RuntimeError("Synthetic nginx did not start")
                assert request("/api/blobs/test/", "POST")[0] == 200
                assert request("/ws/blobs/", upgrade=True)[0] == 200
                before = len(calls)
                flag.write_text("disposable-probe-only\n")
                for path, method, upgrade in [("/blob/test/", "GET", False),
                                              ("/api/blobs/test/", "POST", False),
                                              ("/ws/blobs/", "GET", True)]:
                    assert request(path, method, upgrade) == (503, "300")
                assert len(calls) == before, "Maintenance request reached upstream"
                assert request("/static/example.js")[0] == 200
                flag.unlink()
                assert request("/api/blobs/test/", "POST")[0] == 200
                assert len(calls) == before + 1
                print(json.dumps({"uid": os.geteuid(), "checks": ["Nginx config syntax",
                    "normal requests reach upstream", "HTTP/API/WebSocket-handshake requests blocked with 503 and Retry-After",
                    "blocked requests never reach upstream", "static route remains available", "removing flag reopens requests"]}, indent=2))
            finally:
                flag.unlink(missing_ok=True)
                nginx.terminate()
                nginx.wait(timeout=10)
    upstream.shutdown()
    upstream.server_close()


if __name__ == "__main__":
    main()
