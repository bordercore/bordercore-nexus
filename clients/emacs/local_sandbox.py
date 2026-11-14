"""Disposable loopback sandbox for the real Bordercore document API.

Starts its own PostgreSQL container and a credential-isolated Django worker.
Never uses production settings credentials or an existing database. Optional
browser pages exercise the real editor; cloud integrations remain disabled.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
import json
import os
import re
from pathlib import Path
import secrets
import signal
import socket
import subprocess
import sys
import time
import types
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[2]
IMAGE = "postgres:17.10-alpine"


def private_json(path: Path, value: object) -> None:
    with path.open("x", encoding="utf-8") as stream:
        os.chmod(path, 0o600)
        json.dump(value, stream, indent=2)


def source_manifest() -> dict:
    paths = sorted((REPO / "bordercore").rglob("*.py")) + [REPO / "bordercore/blob/renderers/org-export.el"]
    files = {str(p.relative_to(REPO)): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths
             if not any(part in ("node_modules", ".venv", "__pycache__") for part in p.parts)}
    digest = hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()
    return {"backend_source_sha256": digest, "files": files}


def browser_manifest() -> dict:
    """Fingerprint the actual templates, frontend sources and built assets served."""
    root = REPO / "bordercore"
    if not (root / "static/vite/.vite/manifest.json").is_file():
        raise RuntimeError("Build frontend assets with npm run vite:build first")
    paths = [p for folder in ("templates", "front-end", "static")
             for p in (root / folder).rglob("*") if p.is_file()]
    files = {str(p.relative_to(REPO)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(paths)}
    return {"browser_sha256": hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest(), "files": files}


def browser_route_allowed(method: str, path: str) -> bool:
    """Permit only document pages/preview; other real URLs exist for reversing only."""
    if method in ("GET", "HEAD") and path.startswith("/static/"):
        return True
    if method == "POST" and path == "/blob/preview/":
        return True
    if method in ("GET", "HEAD") and re.fullmatch(r"/blob/related_objects/[0-9a-fA-F-]{36}", path):
        return True
    match = re.fullmatch(r"/blob/[0-9a-fA-F-]{36}/(update/)?", path)
    return bool(match and (method in ("GET", "HEAD") or (method == "POST" and match[1])))


@contextmanager
def postgres(directory: Path):
    """Only ever create/stop a container owned by this invocation."""
    password = secrets.token_hex(24)
    name = "bordercore-doc-sandbox-" + secrets.token_hex(6)
    env_file = directory / "postgres.env"
    with env_file.open("x") as stream:
        os.chmod(env_file, 0o600)
        stream.write(f"POSTGRES_DB=bordercore_document_sandbox\nPOSTGRES_USER=postgres\nPOSTGRES_PASSWORD={password}\n")
    container = subprocess.check_output(
        ["docker", "run", "--rm", "-d", "--name", name,
         "--label", "bordercore.disposable-document-sandbox=true", "--env-file", str(env_file),
         "-p", "127.0.0.1::5432", IMAGE], text=True).strip()
    try:
        info = json.loads(subprocess.check_output(["docker", "inspect", container], text=True))[0]
        binding = info["NetworkSettings"]["Ports"]["5432/tcp"][0]
        if binding["HostIp"] != "127.0.0.1" or info["Config"]["Labels"].get("bordercore.disposable-document-sandbox") != "true":
            raise RuntimeError("unexpected database container identity or binding")
        for _ in range(80):
            if subprocess.run(["docker", "exec", container, "pg_isready", "-U", "postgres"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
                break
            time.sleep(0.25)
        else:
            raise RuntimeError("disposable PostgreSQL did not become ready")
        yield {"container_id": container, "container_name": name, "db_port": int(binding["HostPort"]),
               "db_password": password, "db_name": "bordercore_document_sandbox"}
    finally:
        subprocess.run(["docker", "stop", "--time", "3", container], check=False,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def worker(directory: Path) -> None:
    """Load production application CODE with fresh local-only configuration."""
    config = json.loads((directory / "runtime.json").read_text())
    if config["db_name"] != "bordercore_document_sandbox" or not 1024 < config["db_port"] < 65536:
        raise RuntimeError("invalid disposable database configuration")
    # The parent supplies an allowlisted environment; never inherit credentials.
    os.environ.update(AWS_ACCESS_KEY_ID="sandbox-only", AWS_SECRET_ACCESS_KEY="sandbox-only",
                      AWS_SESSION_TOKEN="sandbox-only", AWS_EC2_METADATA_DISABLED="true",
                      AWS_SHARED_CREDENTIALS_FILE="/nonexistent", AWS_CONFIG_FILE="/nonexistent",
                      OPENAI_API_KEY="sandbox-only", DJANGO_LOG_DIR=str(directory), SENTRY_DSN="")
    original_connect, original_connect_ex = socket.socket.connect, socket.socket.connect_ex

    def checked_address(address):
        if not isinstance(address, tuple) or address[:2] != ("127.0.0.1", config["db_port"]):
            raise RuntimeError("Outbound connections disabled in document sandbox")

    def connect(sock, address):
        checked_address(address)
        return original_connect(sock, address)

    def connect_ex(sock, address):
        checked_address(address)
        return original_connect_ex(sock, address)

    socket.socket.connect, socket.socket.connect_ex = connect, connect_ex
    sys.path[:0] = [str(REPO), str(REPO / "bordercore")]
    with patch("dotenv.load_dotenv"):
        from config.settings import base
    from django.conf import settings
    values = {key: value for key, value in vars(base).items() if key.isupper()}
    values.update(
        SECRET_KEY=secrets.token_hex(32), DEBUG=False,
        DATABASES={"default": {"ENGINE": "django.db.backends.postgresql", "NAME": config["db_name"],
                               "USER": "postgres", "PASSWORD": config["db_password"],
                               "HOST": "127.0.0.1", "PORT": str(config["db_port"])}},
        CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
        CHANNEL_LAYERS={"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}},
        LOGGING={"version": 1, "disable_existing_loggers": False},
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
        STORAGES={"default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
                  "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}},
        STATIC_URL="/static/", MEDIA_ROOT=str(directory / "media"), MEDIA_URL="/disabled-media/",
        COVER_URL="/disabled-media/", IMAGES_URL="/disabled-media/", MEDIA_URL_MUSIC="/disabled-media/",
        ROOT_URLCONF="document_sandbox_urls", ALLOWED_HOSTS=["127.0.0.1", "localhost"],
        AWS_STORAGE_BUCKET_NAME="document-sandbox-unused", AWS_BUCKET_NAME_MUSIC="document-sandbox-unused",
        ELASTICSEARCH_ENDPOINT="http://127.0.0.1:1", ELASTICSEARCH_INDEX="document-sandbox-unused",
        PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
    )
    settings.configure(**values)
    import django
    django.setup()
    from django.core.management import call_command
    from django.contrib.auth.models import User
    from django.db import connection
    from django.http import JsonResponse
    from django.views.decorators.csrf import ensure_csrf_cookie
    from django.urls import include, path
    from rest_framework.authtoken.models import Token
    from rest_framework.routers import SimpleRouter
    from api.views import BlobViewSet
    from blob.models import Blob

    # This narrow sandbox intentionally excludes search/cloud side effects.
    Blob.index_blob = lambda *_args, **_kwargs: None
    if config.get("browser"):
        from blob import views as blob_views
        import context_processors
        blob_views.generate_note_thumbnail = lambda *_args, **_kwargs: None
        Blob.get_elasticsearch_info = lambda *_args, **_kwargs: {"sandbox": True}
        context_processors.get_recent_blobs_service = lambda *_args, **_kwargs: ([], {})
        context_processors.get_recent_bookmarks = lambda *_args, **_kwargs: []
        context_processors.get_recently_viewed = lambda *_args, **_kwargs: []
    call_command("migrate", interactive=False, verbosity=0)
    user = User.objects.create_user(username="sandbox-editor")
    token = Token.objects.create(user=user)
    credentials = {"token": token.key, "username": user.username}
    if config.get("browser"):
        from django.contrib.sessions.backends.db import SessionStore
        session = SessionStore()
        session.update({"_auth_user_id": str(user.pk),
                        "_auth_user_backend": "django.contrib.auth.backends.ModelBackend",
                        "_auth_user_hash": user.get_session_auth_hash()})
        session.save()
        credentials["sessionid"] = session.session_key
    private_json(directory / "credentials.json", credentials)
    with connection.cursor() as cursor:
        cursor.execute("SELECT name FROM django_migrations WHERE app='blob' ORDER BY name")
        migrations = [row[0] for row in cursor.fetchall()]
    if "0042_document_revisions" not in migrations:
        raise RuntimeError("revision migration not applied in sandbox")
    manifest = source_manifest()
    private_json(directory / "source-manifest.json", manifest)
    browser_sources = browser_manifest() if config.get("browser") else None
    if browser_sources:
        private_json(directory / "browser-manifest.json", browser_sources)

    @ensure_csrf_cookie
    def health(_request):
        return JsonResponse({"environment": "disposable-local-document-api", "source_sha256": manifest["backend_source_sha256"],
                             "blob_migrations": migrations,
                             "frontend": "real-built-assets" if browser_sources else "not_served",
                             "browser_sha256": browser_sources["browser_sha256"] if browser_sources else None,
                             "disabled": ["search-indexing", "search-sidebar", "cloud-jobs", "thumbnails", "uploads"]})

    class DocumentOnlyViewSet(BlobViewSet):
        http_method_names = ["get", "post", "patch", "head", "options"]

        def create(self, request, *args, **kwargs):
            if any(key in request.data for key in ("file", "sha1sum")):
                from rest_framework.response import Response
                return Response({"detail": "File operations are disabled in this sandbox"}, status=400)
            return super().create(request, *args, **kwargs)

        def update(self, request, *args, **kwargs):
            if any(key in request.data for key in ("file", "sha1sum")):
                from rest_framework.response import Response
                return Response({"detail": "File operations are disabled in this sandbox"}, status=400)
            return super().update(request, *args, **kwargs)

    router = SimpleRouter()
    router.register("blobs", DocumentOnlyViewSet, basename="blob")
    urls = types.ModuleType("document_sandbox_urls")
    urls.urlpatterns = [path("api/", include(router.urls)), path("__sandbox__/", health)]
    if config.get("browser"):
        # Full URL names are needed by the real base template. The WSGI gate
        # below prevents dispatch to unrelated application endpoints.
        urls.urlpatterns.append(path("", include("config.urls")))
    sys.modules[urls.__name__] = urls
    from django.core.wsgi import get_wsgi_application
    from wsgiref.simple_server import make_server, WSGIServer
    from socketserver import ThreadingMixIn

    class ThreadedServer(ThreadingMixIn, WSGIServer):
        # Browsers open speculative connections; one idle connection must not
        # prevent another browser/API editor from making a concurrent request.
        daemon_threads = True
    application = get_wsgi_application()
    if config.get("browser"):
        from django.contrib.staticfiles.handlers import StaticFilesHandler
        from django.http import HttpResponseForbidden
        from django.core.handlers.wsgi import WSGIRequest
        static_application = StaticFilesHandler(application)

        def application(environ, start_response):
            route, method = environ.get("PATH_INFO", ""), environ.get("REQUEST_METHOD", "")
            api_route = route == "/__sandbox__/" or route.startswith("/api/blobs/")
            if not api_route and not browser_route_allowed(method, route):
                start_response("404 Not Found", [("Content-Type", "text/plain")])
                return [b"Route disabled in document sandbox"]
            if method == "POST" and re.fullmatch(r"/blob/[0-9a-fA-F-]{36}/update/", route):
                # Inspect a copy so multipart parsing doesn't consume the real request.
                import io
                body = environ["wsgi.input"].read(int(environ.get("CONTENT_LENGTH") or 0))
                check_env = dict(environ, **{"wsgi.input": io.BytesIO(body)})
                check = WSGIRequest(check_env)
                environ["wsgi.input"] = io.BytesIO(body)
                if check.FILES or check.POST.get("filename") or check.POST.get("sha1sum"):
                    response = HttpResponseForbidden("Uploads and file operations disabled")
                    start_response("403 Forbidden", list(response.items()))
                    return response
            return static_application(environ, start_response)

    with make_server("127.0.0.1", 0, application, server_class=ThreadedServer) as server:
        private_json(directory / "ready.json", {"origin": f"http://127.0.0.1:{server.server_port}",
                                               "source_sha256": manifest["backend_source_sha256"]})
        server.serve_forever()


def request(origin: str, token: str, method: str, path: str, data=None):
    parsed = urlsplit(origin)
    if parsed.scheme != "http" or parsed.hostname != "127.0.0.1" or parsed.path or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("sandbox requests are restricted to the loopback origin")
    if not path.startswith(("/api/blobs/", "/__sandbox__/")):
        raise ValueError("unsupported sandbox route")

    class NoRedirect(HTTPRedirectHandler):
        def redirect_request(self, *_args, **_kwargs):
            return None

    body = None if data is None else json.dumps(data).encode()
    req = Request(origin + path, data=body, method=method,
                  headers={"Authorization": "Token " + token, "Content-Type": "application/json"})
    opener = build_opener(ProxyHandler({}), NoRedirect())
    try:
        with opener.open(req, timeout=30) as response:
            return response.status, json.load(response)
    except HTTPError as error:
        with error:
            return error.code, json.load(error)


def rehearse(directory: Path, drafts: Path) -> None:
    """Create distinct sandbox copies, convert conditionally, verify stale rejection."""
    origin = json.loads((directory / "ready.json").read_text())["origin"]
    token = json.loads((directory / "credentials.json").read_text())["token"]
    status, health = request(origin, token, "GET", "/__sandbox__/")
    assert (status == 200 and health["environment"] == "disposable-local-document-api"
            and health["source_sha256"] == source_manifest()["backend_source_sha256"])
    results = []
    for folder in sorted(drafts.iterdir()):
        if not folder.is_dir() or not (folder / "proposed.org").is_file():
            continue
        remote = json.loads((folder / "remote.json").read_text())
        fields = {key: remote[key] for key in ("name", "date", "note", "importance", "is_note", "math_support", "tags") if key in remote}
        fields.update(name="[SANDBOX] " + remote["name"], content=remote["content"], content_format="markdown")
        code, initial = request(origin, token, "POST", "/api/blobs/", fields)
        assert code == 201, (folder.name, code)
        identity = initial["uuid"]
        assert identity != remote["uuid"]
        path = f"/api/blobs/{identity}/"
        source = (folder / "proposed.org").read_text().replace(remote["uuid"], identity, 1)
        code, saved = request(origin, token, "PATCH", path, {"content": source, "content_format": "org", "expected_revision": initial["revision"]})
        assert code == 200 and saved["content"] == source and saved["revision"] > initial["revision"], (folder.name, code)
        code, _ = request(origin, token, "PATCH", path, {"content": "stale overwrite", "expected_revision": initial["revision"]})
        assert code == 409, (folder.name, code)
        code, _ = request(origin, token, "PATCH", path, {"content": "unversioned legacy overwrite"})
        assert code == 400, (folder.name, code)
        code, rendered = request(origin, token, "GET", path + "render/")
        assert code == 200 and rendered["error"] is None and rendered["outline"], (folder.name, code)
        code, after = request(origin, token, "GET", path)
        assert code == 200 and after["content"] == source and after["revision"] == saved["revision"]
        code, history = request(origin, token, "GET", path + "revisions/")
        assert code == 200 and history["count"] == 2
        results.append({"name": folder.name, "original_uuid": remote["uuid"], "sandbox_uuid": identity,
                        "revision": saved["revision"], "stale_status": 409, "missing_token_status": 400,
                        "rendered": True, "history_count": history["count"], "source_preserved": True})
    assert results, "No proposed drafts found"
    private_json(directory / "rehearsal.json", {"health": health, "documents": results})
    print(json.dumps({"rehearsed": len(results), "results": str(directory / "rehearsal.json")}), flush=True)


def main() -> None:
    if len(sys.argv) == 3 and sys.argv[1] == "_serve":
        worker(Path(sys.argv[2]))
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, required=True, help="new private sandbox state directory")
    parser.add_argument("--drafts", type=Path, help="rehearse proposed copies in this directory")
    parser.add_argument("--keep-serving", action="store_true", help="serve until Ctrl-C after rehearsal")
    parser.add_argument("--emacs-smoke-test", action="store_true", help="also rehearse real Emacs conflict/merge/offline recovery")
    parser.add_argument("--browser", action="store_true", help="serve real built document pages with an isolated session")
    args = parser.parse_args()
    def terminate(_signal, _frame):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, terminate)
    if args.emacs_smoke_test and not args.drafts:
        parser.error("--emacs-smoke-test requires --drafts")
    directory = args.directory.resolve()
    directory.mkdir(mode=0o700, exist_ok=False)
    with postgres(directory) as config:
        config["browser"] = args.browser
        private_json(directory / "runtime.json", config)
        with (directory / "server.log").open("xb") as log:
            os.chmod(directory / "server.log", 0o600)
            process = subprocess.Popen([str(REPO / ".venv/bin/python"), str(Path(__file__).resolve()), "_serve", str(directory)],
                                       stdout=log, stderr=log, cwd=REPO, start_new_session=True,
                                       env={"PATH": "/usr/bin:/bin", "HOME": str(directory), "LANG": "C.UTF-8"})
            try:
                deadline = time.monotonic() + 120
                while not (directory / "ready.json").exists():
                    if process.poll() is not None or time.monotonic() > deadline:
                        raise RuntimeError(f"Sandbox startup failed; inspect {directory / 'server.log'}")
                    time.sleep(0.25)
                print((directory / "ready.json").read_text(), flush=True)
                if args.drafts:
                    rehearse(directory, args.drafts.resolve())
                if args.emacs_smoke_test:
                    subprocess.run(["emacs", "--batch", "-Q", "-L", str(Path(__file__).parent),
                                    "-l", str(Path(__file__).parent / "tests/pilot-sandbox-smoke.el")],
                                   check=True, timeout=90, env={"PATH": "/usr/bin:/bin", "HOME": str(directory),
                                                               "LANG": "C.UTF-8", "BORDERCORE_SANDBOX_DIRECTORY": str(directory)})
                if args.keep_serving or not args.drafts:
                    process.wait()
            except KeyboardInterrupt:
                pass
            finally:
                if process.poll() is None:
                    os.killpg(process.pid, signal.SIGTERM)
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        os.killpg(process.pid, signal.SIGKILL)
                        process.wait()


if __name__ == "__main__":
    main()
