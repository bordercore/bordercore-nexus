"""Restore an existing plain SQL gzip backup into a NEW networkless PostgreSQL 16.

Never connects to a supplied server or loads Django settings. All database
commands run inside this invocation's disposable container, without host mounts
or published ports. Reports contain counts/hashes, not document contents.
"""
import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import signal
import subprocess
import time


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dump", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True, help="new private evidence directory")
    parser.add_argument("--pg17-header-compatibility", action="store_true",
                        help="omit only SET transaction_timeout = 0 for PostgreSQL 16")
    parser.add_argument("--expect-feed-items-excluded", action="store_true",
                        help="validate the historical partial-backup policy, not a complete backup")
    args = parser.parse_args()
    def terminate(_signal, _frame):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, terminate)
    dump = args.dump.resolve(strict=True)
    output = args.output.resolve()
    output.mkdir(mode=0o700, exist_ok=False)
    original_hash = digest(dump)
    name = "bordercore-restore-rehearsal-" + secrets.token_hex(6)
    container = subprocess.check_output([
        "docker", "run", "--rm", "-d", "--network", "none", "--name", name,
        "--label", "bordercore.disposable-restore=true", "-e", "POSTGRES_HOST_AUTH_METHOD=trust",
        "postgres:16"], text=True).strip()
    report = {"status": "incomplete", "backup": str(dump), "backup_sha256": original_hash, "container": name,
              "production_connections": False, "normalized_transaction_timeout_lines": 0}
    try:
        info = json.loads(subprocess.check_output(["docker", "inspect", container], text=True))[0]
        assert info["HostConfig"]["NetworkMode"] == "none" and not info["HostConfig"].get("PortBindings")
        assert not info["HostConfig"].get("Binds")
        assert info["Config"]["Labels"]["bordercore.disposable-restore"] == "true"
        report["image_id"] = info["Image"]
        for _ in range(120):
            # The entrypoint's temporary initialization server is Unix-only.
            # Wait for final TCP readiness to avoid racing its shutdown.
            if subprocess.run(["docker", "exec", container, "pg_isready", "-h", "127.0.0.1", "-U", "postgres"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
                break
            time.sleep(.25)
        else:
            raise RuntimeError("Disposable restore database did not start")

        def sql(query, database="bordercore"):
            return subprocess.check_output(["docker", "exec", "-i", container, "psql", "-X", "-A", "-t",
                                            "-v", "ON_ERROR_STOP=1", "-U", "postgres", "-d", database],
                                           input=query, text=True, timeout=90).strip()

        sql("CREATE ROLE bordercore LOGIN;\nCREATE DATABASE bordercore OWNER bordercore;", "postgres")
        report["server_version"] = sql("SHOW server_version;")
        expected = {}
        active_table = None
        with (output / "restore.log").open("xb") as errors:
            os.chmod(output / "restore.log", 0o600)
            process = subprocess.Popen(["docker", "exec", "-i", container, "psql", "-X", "-v", "ON_ERROR_STOP=1",
                                        "-U", "postgres", "-d", "bordercore"], stdin=subprocess.PIPE,
                                       stdout=subprocess.DEVNULL, stderr=errors, text=True)
            try:
                with gzip.open(dump, "rt", encoding="utf-8", newline="") as source:
                    for line in source:
                        if active_table:
                            if line == "\\.\n":
                                active_table = None
                            else:
                                expected[active_table] += 1
                        elif line.startswith("COPY "):
                            match = re.fullmatch(r"COPY public\.([a-z_][a-z0-9_]*) \(.+\) FROM stdin;\n", line)
                            if not match:
                                raise RuntimeError("Unsupported COPY declaration; no guessed row counts")
                            active_table = match[1]
                            assert active_table not in expected, "Duplicate COPY section"
                            expected[active_table] = 0
                        elif args.pg17_header_compatibility and line == "SET transaction_timeout = 0;\n":
                            report["normalized_transaction_timeout_lines"] += 1
                            continue
                        process.stdin.write(line)
                assert active_table is None and expected
                process.stdin.close()
                if process.wait(timeout=300) != 0:
                    raise RuntimeError(f"Restore failed; inspect {output / 'restore.log'}")
            except BaseException:
                process.kill()
                process.wait()
                raise
        assert report["normalized_transaction_timeout_lines"] <= 1
        # Table names are restricted by the parser; no source content is SQL here.
        counts_sql = " UNION ALL ".join(
            f"SELECT '{table}', count(*)::bigint FROM public.\"{table}\"" for table in sorted(expected)) + ";"
        restored = {name: int(count) for name, count in (line.split("|") for line in sql(counts_sql).splitlines())}
        assert restored == expected, "Restored row counts differ from the dump's COPY sections"
        feed_rows = int(sql("SELECT count(*) FROM feed_feeditem;"))
        if args.expect_feed_items_excluded:
            assert feed_rows == 0, "Excluded feed rows unexpectedly present"
        else:
            assert "feed_feeditem" in restored, "A complete backup must include feed items"
        report.update(restored_table_counts=restored, copy_rows_verified=sum(restored.values()),
                      blob_migrations=sql("SELECT name FROM django_migrations WHERE app='blob' ORDER BY name;").splitlines(),
                      feed_item_rows=feed_rows, backup_unchanged=digest(dump) == original_hash)
        assert report["backup_unchanged"]
        report["status"] = "passed"
    except BaseException:
        report["status"] = "failed"
        raise
    finally:
        stopped = subprocess.run(["docker", "stop", "--time", "3", container],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
        report["owned_container_stopped"] = stopped
        with (output / "restore-verification.json").open("x") as stream:
            os.chmod(stream.name, 0o600)
            json.dump(report, stream, indent=2)
    assert report["owned_container_stopped"], "Owned restore container did not stop"
    print(json.dumps({"tables_verified": len(report["restored_table_counts"]),
                      "rows_verified": report["copy_rows_verified"], "report": str(output / "restore-verification.json")}))


if __name__ == "__main__":
    main()
