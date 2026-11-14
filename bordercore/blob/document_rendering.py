"""Revision-keyed document rendering. Rendering never writes source or Blob.data.

Org requires Linux bubblewrap and prlimit; failure is closed, never an unsandboxed
fallback. Each result belongs to exactly one source/revision/renderer key, so late
renders cannot replace another revision's output. Markdown display keeps its
existing frontend renderer; this interface also supplies sanitized export HTML.
"""
from __future__ import annotations

import hashlib
import logging
import os
import re
import shutil
import signal
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import markdown
import nh3
from bs4 import BeautifulSoup

from django.conf import settings
from django.core.cache import cache
from django.utils.html import escape

RENDERER_VERSION = "document-v1"
MAX_SOURCE_BYTES = 1024 * 1024
MAX_OUTPUT_BYTES = 8 * 1024 * 1024
EXPORTER = Path(__file__).with_name("renderers") / "org-export.el"
log = logging.getLogger(__name__)


class RenderError(Exception):
    """A bounded, recoverable failure; source remains editable."""


def _org_html(source: str) -> str:
    emacs = Path(getattr(settings, "DOCUMENT_EMACS_BINARY", "/usr/bin/emacs")).resolve()
    bwrap, prlimit = shutil.which("bwrap"), shutil.which("prlimit")
    if not emacs.is_file() or not emacs.is_relative_to("/usr") or not bwrap or not prlimit:
        raise RenderError("Org rendering requires Emacs, bubblewrap, and prlimit on the server.")
    with tempfile.TemporaryDirectory(prefix="bordercore-render-") as directory:
        root = Path(directory)
        (root / "input.org").write_text(source, encoding="utf-8")
        command = [
            prlimit, "--as=536870912", "--cpu=5", f"--fsize={MAX_OUTPUT_BYTES}", "--nofile=64", "--",
            bwrap, "--die-with-parent", "--unshare-all", "--cap-drop", "ALL", "--clearenv",
            "--ro-bind", "/usr", "/usr", "--symlink", "usr/bin", "/bin",
            "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64",
            "--dev", "/dev", "--tmpfs", "/tmp", "--dir", "/work", "--chdir", "/work",
            "--setenv", "HOME", "/tmp", "--setenv", "PATH", "/usr/bin:/bin",
            "--setenv", "LANG", "C.UTF-8",
            "--ro-bind", str(root / "input.org"), "/input.org",
            "--ro-bind", str(EXPORTER), "/export.el",
            "--", str(emacs), "--batch", "-Q", "--load", "/export.el",
        ]
        # Files cap memory used by child output. A timeout kills the process
        # group, including sandbox descendants, rather than just the wrapper.
        with (root / "output").open("w+b") as output, (root / "errors").open("w+b") as errors:
            try:
                process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=output,
                                           stderr=errors, start_new_session=True, env={"PATH": "/usr/bin:/bin"})
                try:
                    returncode = process.wait(timeout=10)
                except subprocess.TimeoutExpired as exc:
                    os.killpg(process.pid, signal.SIGKILL)
                    process.wait()
                    raise RenderError("Org rendering exceeded its time limit.") from exc
            except OSError as exc:
                raise RenderError("The Org rendering sandbox could not start.") from exc
            if returncode:
                # Do not echo stderr: it can contain source or host paths.
                raise RenderError("Org rendering failed. Check the document or the server renderer setup.")
            output.seek(0)
            result = output.read(MAX_OUTPUT_BYTES + 1)
            if len(result) > MAX_OUTPUT_BYTES:
                raise RenderError("Rendered document exceeds the output limit.")
            return result.decode("utf-8")


def _sanitize_and_outline(raw_html: str) -> tuple[str, list[dict[str, Any]], str]:
    html = nh3.clean(
        raw_html,
        tags={"p", "br", "hr", "div", "span", "h1", "h2", "h3", "h4", "h5", "h6",
              "ul", "ol", "li", "dl", "dt", "dd", "strong", "b", "em", "i", "u", "s", "del",
              "pre", "code", "blockquote", "a", "img", "table", "caption", "thead", "tbody",
              "tfoot", "tr", "th", "td", "sup", "sub"},
        attributes={"*": {"id"}, "a": {"href", "title"}, "img": {"src", "alt", "title"},
                    "code": {"class"}, "pre": {"class"}, "th": {"colspan", "rowspan"},
                    "td": {"colspan", "rowspan"}},
        url_schemes={"http", "https", "mailto"},
    )
    soup = BeautifulSoup(html, "html.parser")
    nodes: list[dict[str, Any]] = []
    stack: list[tuple[int, list[dict[str, Any]]]] = [(0, nodes)]
    for index, heading in enumerate(soup.find_all(re.compile(r"^h[1-6]$")), start=1):
        level = int(heading.name[1])
        node: dict[str, Any] = {"id": index, "label": heading.get_text(" ", strip=True), "nodes": []}
        while len(stack) > 1 and stack[-1][0] >= level:
            stack.pop()
        stack[-1][1].append(node)
        stack.append((level, node["nodes"]))
        # Keep Org's own IDs for internal links and add our navigation anchor.
        anchor = soup.new_tag("a", attrs={"name": f"section_{index}"})
        heading.insert_before(anchor)
    for block in soup.find_all("pre"):
        raw_classes = block.get("class")
        classes: list[str] = raw_classes.split() if isinstance(raw_classes, str) else list(raw_classes or ())
        language = next((c[4:] for c in classes if c.startswith("src-")), None)
        if language and re.fullmatch(r"[a-zA-Z0-9_+-]+", language):
            code = soup.new_tag("code", attrs={"class": f"language-{language}"})
            code.string = block.get_text()
            block.clear()
            block.append(code)
    return str(soup), nodes, soup.get_text(" ", strip=True)


def render_document(source: str, content_format: str, *, revision: int | None = None,
                    identity: str = "preview") -> dict[str, Any]:
    """Return sanitized HTML, outline, plain text, and an explicit failure state."""
    encoded = source.encode("utf-8")
    digest = hashlib.sha256(encoded).hexdigest()
    # Runtime upgrades and exporter edits invalidate caches without schema changes.
    emacs = Path(getattr(settings, "DOCUMENT_EMACS_BINARY", "/usr/bin/emacs")).resolve()
    runtime = str(emacs.stat().st_mtime_ns) if emacs.exists() else "missing"
    version = hashlib.sha256(EXPORTER.read_bytes() + runtime.encode()).hexdigest()[:16]
    key = f"document-render:{RENDERER_VERSION}:{version}:{identity}:{revision}:{content_format}:{digest}"
    cached = cache.get(key)
    if cached is not None:
        return cached
    result: dict[str, Any] = {"revision": revision, "content_format": content_format,
                              "renderer_version": f"{RENDERER_VERSION}-{version}", "error": None}
    try:
        if len(encoded) > MAX_SOURCE_BYTES:
            raise RenderError("Document exceeds the 1 MiB rendering limit; its source is still available.")
        if content_format == "org":
            raw_html = _org_html(source) if source else ""
        elif content_format == "markdown":
            raw_html = markdown.markdown(source, extensions=["fenced_code", "tables"])
        else:
            raise RenderError("Unsupported document format.")
        result["html"], result["outline"], result["text"] = _sanitize_and_outline(raw_html)
    except (RenderError, UnicodeError) as exc:
        result.update(error=str(exc), html=f"<pre>{escape(source)}</pre>", outline=[], text=source)
        log.warning("Document render failed: format=%s revision=%s", content_format, revision)
    cache.set(key, result, timeout=30 if result["error"] else 86400)
    return result


def render_blob(blob: Any) -> dict[str, Any]:
    return render_document(blob.content, blob.content_format, revision=blob.revision,
                           identity=str(blob.uuid))


def document_text(blob: Any) -> str:
    """Keep existing Markdown consumers unchanged; supply readable Org text."""
    return render_blob(blob)["text"] if blob.content_format == "org" else blob.content
