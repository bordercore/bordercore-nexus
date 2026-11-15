"""Standalone deployment-script checks; no Docker daemon, AWS or Django access.

Run directly with Python, avoiding the application's production-backed settings.
"""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


AWS_ROOT = Path(__file__).resolve().parents[1]
DIGEST = "sha256:" + "a" * 64
MOCK = r'''#!/usr/bin/python3
import json, os, sys
from pathlib import Path
tool = Path(sys.argv[0]).name
args = sys.argv[1:]
with open(os.environ["CALL_LOG"], "a") as log:
    log.write(json.dumps([tool, *args]) + "\n")
if " ".join([tool, *args]).startswith(os.environ.get("FAIL_AT", "NO_FAILURE")):
    sys.exit(23)
if tool == "aws":
    if args[:2] == ["ecr", "describe-images"]:
        print(os.environ.get("DIGEST", "sha256:" + "a" * 64))
    elif args[:2] == ["lambda", "get-function"]:
        if args[args.index("--query") + 1] == "Configuration.RevisionId":
            print(os.environ.get("REVISION", "observed-revision"))
        else:
            print(os.environ.get("DEPLOYED", "Active\tSuccessful\t" + os.environ["EXPECTED_URI"]).replace("{expected_uri}", os.environ["EXPECTED_URI"]))
'''


class LambdaControlTests(unittest.TestCase):
    def exercise(self, name, option, *, env=None, missing_source=False):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            app = root / "bordercore"
            target = app / "aws" / name
            (target / "lib").mkdir(parents=True)
            for source in ("lib/util.py", "lib/embeddings.py", "blob/elasticsearch_indexer.py"):
                path = app / source
                path.parent.mkdir(exist_ok=True)
                path.write_text("# synthetic shared source\n")
            if missing_source:
                (app / ("lib/util.py" if name == "index_blobs" else "lib/embeddings.py")).unlink()
            shutil.copyfile(AWS_ROOT / name / "control.sh", target / "control.sh")
            downloader = target / "download-ffmpeg.sh"
            downloader.write_text("#!/bin/bash\nexit 0\n")
            downloader.chmod(0o755)
            binary_dir = root / "bin"
            binary_dir.mkdir()
            for command in ("aws", "docker"):
                path = binary_dir / command
                path.write_text(MOCK)
                path.chmod(0o755)
            repository = "index-blob-lambda" if name == "index_blobs" else "create-embeddings-lambda"
            uri = f"192218769908.dkr.ecr.us-east-1.amazonaws.com/{repository}@{DIGEST}"
            log = root / "calls.jsonl"
            environment = {"PATH": f"{binary_dir}:/usr/bin:/bin", "HOME": str(root),
                           "CALL_LOG": str(log), "EXPECTED_URI": uri, "TAG": "reviewed-release",
                           **(env or {})}
            # An unrelated cwd verifies script-relative shared-file copying.
            result = subprocess.run(["/bin/bash", str(target / "control.sh"), *option],
                                    cwd=root, env=environment, capture_output=True, text=True)
            calls = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
            return result, calls, uri

    def test_build_pushes_selected_tag_without_deleting_existing_images(self):
        for name in ("index_blobs", "create_embeddings"):
            with self.subTest(name=name):
                result, calls, _ = self.exercise(name, ["-b"])
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual([call[:2] for call in calls],
                                 [["docker", "build"], ["docker", "tag"], ["docker", "push"]])
                self.assertTrue(calls[-1][-1].endswith(":reviewed-release"))

    def test_build_failures_stop_before_later_steps(self):
        for name in ("index_blobs", "create_embeddings"):
            for step, count in (("build", 1), ("tag", 2), ("push", 3)):
                with self.subTest(name=name, step=step):
                    result, calls, _ = self.exercise(name, ["-b"], env={"FAIL_AT": f"docker {step}"})
                    self.assertNotEqual(result.returncode, 0)
                    self.assertEqual(len(calls), count)

    def test_missing_shared_source_never_builds_or_pushes(self):
        for name in ("index_blobs", "create_embeddings"):
            with self.subTest(name=name):
                result, calls, _ = self.exercise(name, ["-b"], missing_source=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(calls, [])

    def test_update_pins_digest_checks_revision_waits_and_verifies(self):
        for name in ("index_blobs", "create_embeddings"):
            with self.subTest(name=name):
                result, calls, uri = self.exercise(name, ["-u"])
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual([call[1:3] for call in calls], [
                    ["ecr", "describe-images"], ["lambda", "get-function"],
                    ["lambda", "update-function-code"], ["lambda", "wait"],
                    ["lambda", "get-function"]])
                update = calls[2]
                self.assertEqual(update[update.index("--image-uri") + 1], uri)
                self.assertEqual(update[update.index("--revision-id") + 1], "observed-revision")
                self.assertIn("function-updated-v2", calls[3])
                self.assertIn(uri, result.stdout)

    def test_update_errors_do_not_continue_or_report_success(self):
        steps = (("aws ecr describe-images", 1), ("aws lambda get-function", 2),
                 ("aws lambda update-function-code", 3), ("aws lambda wait", 4))
        for name in ("index_blobs", "create_embeddings"):
            for step, count in steps:
                with self.subTest(name=name, step=step):
                    result, calls, _ = self.exercise(name, ["-u"], env={"FAIL_AT": step})
                    self.assertNotEqual(result.returncode, 0)
                    self.assertEqual(len(calls), count)
                    self.assertNotIn("Verified", result.stdout)

    def test_invalid_ecr_digest_or_missing_revision_prevents_update(self):
        for name in ("index_blobs", "create_embeddings"):
            for environment in ({"DIGEST": "None"}, {"DIGEST": ""}, {"REVISION": "None"}):
                with self.subTest(name=name, environment=environment):
                    result, calls, _ = self.exercise(name, ["-u"], env=environment)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertFalse(any("update-function-code" in call for call in calls))

    def test_wrong_image_or_unsuccessful_state_fails_verification(self):
        for name in ("index_blobs", "create_embeddings"):
            for deployed in ("Active\tSuccessful\twrong-image", "Pending\tSuccessful\t{expected_uri}",
                             "Active\tFailed\t{expected_uri}", ""):
                with self.subTest(name=name, deployed=deployed):
                    result, _, _ = self.exercise(name, ["-u"], env={"DEPLOYED": deployed})
                    self.assertNotEqual(result.returncode, 0)
                    self.assertNotIn("Verified", result.stdout)

    def test_invalid_invocations_have_no_side_effects(self):
        for name in ("index_blobs", "create_embeddings"):
            for options in ([], ["-b", "-u"], ["-bu"], ["--unknown"]):
                with self.subTest(name=name, options=options):
                    result, calls, _ = self.exercise(name, options)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
