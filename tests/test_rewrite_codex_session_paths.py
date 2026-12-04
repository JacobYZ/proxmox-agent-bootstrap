from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "scripts" / "rewrite_codex_session_paths.py"
SPEC = importlib.util.spec_from_file_location("rewrite_codex_session_paths", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
MIGRATION = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = MIGRATION
SPEC.loader.exec_module(MIGRATION)


class RewriteCodexSessionPathsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.codex_home = self.root / "agentops" / ".codex"
        self.sessions = self.codex_home / "sessions" / "2026" / "07" / "23"
        self.sessions.mkdir(parents=True)
        self.state_db = self.codex_home / "state_5.sqlite"
        self.backup_root = self.root / "backups"

        self.rollout = self.sessions / "rollout-test.jsonl"
        first = {
            "timestamp": "2026-07-23T00:00:00Z",
            "type": "session_meta",
            "payload": {
                "id": "thread-1",
                "cwd": "/home/codex/homelab-iac",
            },
        }
        self.historical_line = b'{"type":"event_msg","payload":{"message":"unchanged"}}\\n'
        self.rollout.write_bytes(
            json.dumps(first, separators=(",", ":")).encode()
            + b"\n"
            + self.historical_line
        )

        with sqlite3.connect(self.state_db) as connection:
            connection.execute(
                "CREATE TABLE threads (id TEXT PRIMARY KEY, cwd TEXT, rollout_path TEXT)"
            )
            connection.execute(
                "INSERT INTO threads VALUES (?, ?, ?)",
                (
                    "thread-1",
                    "/home/codex/homelab-iac",
                    "/home/codex/.codex/sessions/2026/07/23/rollout-test.jsonl",
                ),
            )

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def arguments(self, *extra: str) -> list[str]:
        return [
            SCRIPT.name,
            "--codex-home",
            str(self.codex_home),
            "--source-home",
            "/home/codex",
            "--destination-work",
            "/home/agentops/work",
            "--backup-root",
            str(self.backup_root),
            *extra,
        ]

    def run_tool(
        self,
        *extra: str,
        active_processes: list[str] | None = None,
    ) -> tuple[int, str, str]:
        stdout = io.StringIO()
        stderr = io.StringIO()
        with (
            mock.patch.object(sys, "argv", self.arguments(*extra)),
            mock.patch.object(
                MIGRATION,
                "active_codex_processes",
                return_value=[] if active_processes is None else active_processes,
            ),
            contextlib.redirect_stdout(stdout),
            contextlib.redirect_stderr(stderr),
        ):
            result = MIGRATION.main()
        return result, stdout.getvalue(), stderr.getvalue()

    def test_path_mapper_handles_observed_source_cwds(self) -> None:
        mapper = MIGRATION.PathMapper(
            source_home=MIGRATION.PurePosixPath("/home/codex"),
            destination_work=MIGRATION.PurePosixPath("/home/agentops/work"),
            destination_codex_home=MIGRATION.PurePosixPath("/home/agentops/.codex"),
        )
        self.assertEqual(mapper.cwd("/home/codex"), "/home/agentops/work")
        self.assertEqual(mapper.cwd("/home/codex/work"), "/home/agentops/work")
        self.assertEqual(
            mapper.cwd("/home/codex/homelab-iac"),
            "/home/agentops/work/homelab-iac",
        )
        self.assertEqual(
            mapper.cwd("/home/codex/.codex"),
            "/home/agentops/.codex",
        )

    def test_dry_run_does_not_modify_data(self) -> None:
        original = self.rollout.read_bytes()
        result, stdout, stderr = self.run_tool()
        self.assertEqual(result, 0, stderr)
        self.assertIn("rollout files to rewrite: 1", stdout)
        self.assertIn("SQLite threads to rewrite: 1", stdout)
        self.assertEqual(self.rollout.read_bytes(), original)
        self.assertFalse(self.backup_root.exists())

    def test_apply_backs_up_rewrites_and_is_idempotent(self) -> None:
        result, stdout, stderr = self.run_tool("--apply")
        self.assertEqual(result, 0, stderr)
        self.assertIn("migration verification passed", stdout)

        first_line, historical = self.rollout.read_bytes().split(b"\n", 1)
        session_meta = json.loads(first_line)
        self.assertEqual(
            session_meta["payload"]["cwd"],
            "/home/agentops/work/homelab-iac",
        )
        self.assertEqual(historical, self.historical_line)

        with sqlite3.connect(self.state_db) as connection:
            row = connection.execute(
                "SELECT cwd, rollout_path FROM threads WHERE id = 'thread-1'"
            ).fetchone()
            self.assertEqual(
                row,
                (
                    "/home/agentops/work/homelab-iac",
                    str((self.codex_home / "sessions/2026/07/23/rollout-test.jsonl").resolve()),
                ),
            )
            self.assertEqual(connection.execute("PRAGMA integrity_check").fetchone(), ("ok",))

        backups = list(self.backup_root.iterdir())
        self.assertEqual(len(backups), 1)
        backup_rollout = (
            backups[0] / "sessions" / "2026" / "07" / "23" / "rollout-test.jsonl"
        )
        backup_meta = json.loads(backup_rollout.read_text().splitlines()[0])
        self.assertEqual(backup_meta["payload"]["cwd"], "/home/codex/homelab-iac")

        result, stdout, stderr = self.run_tool("--apply")
        self.assertEqual(result, 0, stderr)
        self.assertIn("nothing to change", stdout)
        self.assertEqual(len(list(self.backup_root.iterdir())), 1)

    def test_apply_refuses_active_codex_process(self) -> None:
        result, _, stderr = self.run_tool(
            "--apply",
            active_processes=["pid=123 command=codex argv0=codex"],
        )
        self.assertEqual(result, 1)
        self.assertIn("Codex processes are still running", stderr)
        self.assertFalse(self.backup_root.exists())


if __name__ == "__main__":
    unittest.main()
