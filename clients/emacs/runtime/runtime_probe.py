"""Probe the actual renderer without importing application settings or a database.

Run with the intended runtime user. Only synthetic source and temporary files
are used; failure never disables isolation. Optional --renderer points to the
candidate's blob/document_rendering.py, which imports no application models.
"""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--renderer", type=Path, default=Path(__file__).with_name("document_rendering.py"))
    args = parser.parse_args()
    from django.conf import settings
    if settings.configured:
        raise RuntimeError("Run in a fresh process without application settings")
    settings.configure(SECRET_KEY="synthetic-probe-only", CACHES={"default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache"}})
    spec = importlib.util.spec_from_file_location("isolated_document_renderer", args.renderer.resolve())
    rendering = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rendering)
    report = {"uid": os.geteuid(), "renderer_sha256": hashlib.sha256(args.renderer.read_bytes()).hexdigest(),
              "exporter_sha256": hashlib.sha256(rendering.EXPORTER.read_bytes()).hexdigest(),
              "commands": {name: shutil.which(name) for name in ("emacs", "bwrap", "prlimit")}, "checks": []}
    for name in ("emacs", "bwrap", "prlimit"):
        if report["commands"][name]:
            report[name + "_version"] = subprocess.check_output([report["commands"][name], "--version"], text=True).splitlines()[0]
    with tempfile.TemporaryDirectory(prefix="bordercore-runtime-probe-") as directory:
        private = Path(directory) / "host-only.txt"
        private.write_text("HOST_PRIVATE_MARKER")
        marker = Path(directory) / "must-not-exist"
        source = f'''* Runtime check
Some *bold* text.
| Name | Count |
|------+-------|
| A    |     2 |
#+INCLUDE: "{private}"
#+MACRO: attack (eval (concat "EXECUTED" "_MACRO"))
{{{{{{attack}}}}}}
#+begin_src emacs-lisp :exports results :eval yes
(progn (write-region "bad" nil "{marker}") (concat "EXECUTED" "_BABEL"))
#+end_src
#+begin_export html
<script>alert(1)</script><p>Safe HTML</p>
#+end_export
'''
        result = rendering.render_document(source, "org", revision=1)
        report["render_error"] = result["error"]
        if result["error"]:
            print(json.dumps(report, indent=2))
            raise SystemExit(1)
        assert result["outline"][0]["label"] == "Runtime check"
        assert "<table" in result["html"] and "Safe HTML" in result["html"]
        assert not marker.exists()
        for forbidden in ("HOST_PRIVATE_MARKER", "EXECUTED_MACRO", "EXECUTED_BABEL", "<script"):
            assert forbidden not in result["html"], forbidden
        report["checks"].append("real Org rendering, table, outline and sanitization")
        report["checks"].append("includes, macro evaluation and Babel execution disabled")
        # Exercise the same sandbox boundary with a synthetic exporter probe.
        # The normal exporter is restored before checking the missing-tool path.
        exporter = rendering.EXPORTER
        boundary = Path(directory) / "boundary.el"
        boundary.write_text(f'(princ (format "%S %S" (file-exists-p "{private}") (getenv "BORDERCORE_PROBE_SECRET")))')
        rendering.EXPORTER = boundary
        os.environ["BORDERCORE_PROBE_SECRET"] = "synthetic-private-value"
        try:
            assert rendering._org_html("* Probe") == "nil nil"
        finally:
            rendering.EXPORTER = exporter
            os.environ.pop("BORDERCORE_PROBE_SECRET", None)
        report["checks"].append("host temporary file and environment absent inside exporter")
        settings.DOCUMENT_EMACS_BINARY = "/nonexistent/emacs"
        try:
            rendering._org_html("* Refuse")
        except rendering.RenderError:
            report["checks"].append("missing runtime fails closed")
        else:
            raise AssertionError("Missing runtime did not fail closed")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
