"""Export a saved Org copy to GFM inside a bounded, networkless OS sandbox.

No Django settings, user init files, source visits, or uploader hooks. The
explicitly supplied ox-gfm implementation is trusted code and fingerprinted.
"""
from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import shutil
import signal
import subprocess
import tempfile

DRIVER = Path(__file__).with_name("pilot-export.el")
MAX_SOURCE = 1024 * 1024
MAX_OUTPUT = 8 * 1024 * 1024


def export_gfm(source: bytes, backend: Path, *, timeout: float = 15, headline_levels: int = 6) -> str:
    if headline_levels not in (3, 6):
        raise ValueError("headline level profile must be 3 (legacy comparison) or 6 (new renderer)")
    if len(source) > MAX_SOURCE:
        raise ValueError("source exceeds 1 MiB")
    source.decode("utf-8")
    emacs = Path("/usr/bin/emacs").resolve()
    bwrap, prlimit = shutil.which("bwrap"), shutil.which("prlimit")
    if not bwrap or not prlimit or not emacs.is_file() or not backend.is_file():
        raise RuntimeError("Emacs, bubblewrap, prlimit, and an explicit ox-gfm backend are required")
    with tempfile.TemporaryDirectory(prefix="bordercore-pilot-export-") as directory:
        root = Path(directory)
        (root / "input.org").write_bytes(source)
        # Mount copies so a concurrent backend/driver change cannot alter this run.
        (root / "ox-gfm.el").write_bytes(backend.read_bytes())
        (root / "export.el").write_bytes(DRIVER.read_bytes())
        command = [
            prlimit, "--as=536870912", "--cpu=10", f"--fsize={MAX_OUTPUT}", "--nofile=64", "--",
            bwrap, "--die-with-parent", "--unshare-all", "--cap-drop", "ALL", "--clearenv",
            "--ro-bind", "/usr", "/usr", "--symlink", "usr/bin", "/bin",
            "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64",
            "--dev", "/dev", "--tmpfs", "/tmp", "--dir", "/work", "--chdir", "/work",
            "--setenv", "HOME", "/tmp", "--setenv", "PATH", "/usr/bin:/bin", "--setenv", "LANG", "C.UTF-8",
            "--setenv", "PILOT_HEADLINE_LEVELS", str(headline_levels),
            "--ro-bind", str(root / "input.org"), "/input.org",
            "--ro-bind", str(root / "ox-gfm.el"), "/ox-gfm.el",
            "--ro-bind", str(root / "export.el"), "/export.el",
            "--", str(emacs), "--batch", "-Q", "--load", "/export.el",
        ]
        with (root / "output").open("w+b") as output, (root / "errors").open("w+b") as errors:
            process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=output, stderr=errors,
                                       start_new_session=True, env={"PATH": "/usr/bin:/bin"})
            try:
                status = process.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait()
                raise RuntimeError("pilot export exceeded its time limit") from None
            if status:
                raise RuntimeError("pilot export failed inside the sandbox; no unsandboxed fallback")
            output.seek(0)
            raw = output.read(MAX_OUTPUT + 1)
            if len(raw) > MAX_OUTPUT:
                raise ValueError("export exceeds 8 MiB")
            return raw.decode("utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--backend", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True, help="new file outside the source directory")
    args = parser.parse_args()
    if args.source.resolve().parent in args.output.resolve().parents:
        parser.error("output must be outside the source directory")
    source = args.source.read_bytes()
    result = export_gfm(source, args.backend)
    with args.output.open("x", encoding="utf-8") as stream:
        os.chmod(args.output, 0o600)
        stream.write(result)
    print("Exported source SHA256 " + hashlib.sha256(source).hexdigest())


if __name__ == "__main__":
    main()
