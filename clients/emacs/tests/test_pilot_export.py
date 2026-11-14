"""Real sandboxed export tests; no application settings or database."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pilot_export import export_gfm

BACKEND = Path(os.environ.get("BORDERCORE_TEST_GFM_BACKEND", "/home/jerrell/.emacs.d/elpa/ox-gfm-1.0/ox-gfm.el"))


@unittest.skipUnless(BACKEND.is_file(), "set BORDERCORE_TEST_GFM_BACKEND to a reviewed ox-gfm.el")
class PilotExportTests(unittest.TestCase):
    def test_representative_source_exports_without_mutation(self):
        source = b'* Heading\n| First | Second |\n|-------+--------|\n| one | two |\n#+begin_src python\nprint("example")\n#+end_src\n'
        before = bytes(source)
        result = export_gfm(source, BACKEND)
        self.assertIn("# Heading", result)
        self.assertIn("```python", result)
        self.assertIn("| First", result)
        self.assertEqual(source, before)

    def test_code_locals_includes_setup_and_macro_execution_are_disabled(self):
        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory) / "executed"
            secret = Path(directory) / "secret"
            secret.write_text("HOST_SECRET_MUST_NOT_APPEAR")
            source = f'''-*- eval: (write-region "bad" nil "{marker}") -*-
#+INCLUDE: "{secret}"
#+SETUPFILE: {secret}
#+MACRO: run (eval (progn (write-region "bad" nil "{marker}") "MACRO_EXECUTED"))
* Safe heading
{{{{{{run}}}}}}
#+begin_src emacs-lisp :exports results :results raw
(progn (write-region "bad" nil "{marker}") (concat "BABEL_" "EXECUTED"))
#+end_src
'''.encode()
            with patch.dict(os.environ, {"SECRET_PROBE": "PRIVATE_ENV_MUST_NOT_APPEAR"}):
                result = export_gfm(source, BACKEND)
            self.assertFalse(marker.exists())
            self.assertNotIn("HOST_SECRET_MUST_NOT_APPEAR", result)
            self.assertNotIn("BABEL_EXECUTED", result)
            self.assertNotIn("MACRO_EXECUTED", result)

    def test_missing_sandbox_has_no_fallback(self):
        with patch("pilot_export.shutil.which", return_value=None), patch("pilot_export.subprocess.Popen") as launch:
            with self.assertRaises(RuntimeError):
                export_gfm(b"* Text", BACKEND)
            launch.assert_not_called()

    def test_size_profile_and_timeout_limits(self):
        with self.assertRaises(ValueError):
            export_gfm(b"x" * (1024 * 1024 + 1), BACKEND)
        with self.assertRaises(ValueError):
            export_gfm(b"* Text", BACKEND, headline_levels=99)
        with self.assertRaisesRegex(RuntimeError, "time limit"):
            export_gfm(b"* Text", BACKEND, timeout=0.00001)


if __name__ == "__main__":
    unittest.main()
