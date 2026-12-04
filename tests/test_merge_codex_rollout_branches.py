from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "scripts" / "merge_codex_rollout_branches.py"
SPEC = importlib.util.spec_from_file_location("merge_codex_rollout_branches", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
MERGER = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = MERGER
SPEC.loader.exec_module(MERGER)


def line(timestamp: str, message: str) -> bytes:
    record = {
        "timestamp": timestamp,
        "type": "event_msg",
        "payload": {"message": message},
    }
    return json.dumps(record, separators=(",", ":")).encode() + b"\n"


class MergeCodexRolloutBranchesTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.source = self.root / "source.jsonl"
        self.destination = self.root / "destination.jsonl"
        self.backups = self.root / "backups"

        source_meta = {
            "timestamp": "2026-07-23T00:00:00Z",
            "type": "session_meta",
            "payload": {"id": "thread-1", "cwd": "/home/codex"},
        }
        destination_meta = {
            "timestamp": "2026-07-23T00:00:00Z",
            "type": "session_meta",
            "payload": {"id": "thread-1", "cwd": "/home/agentops/work"},
        }
        self.source_meta = (
            json.dumps(source_meta, separators=(",", ":")).encode() + b"\n"
        )
        self.destination_meta = (
            json.dumps(destination_meta, separators=(",", ":")).encode() + b"\n"
        )
        self.common = line("2026-07-23T01:00:00Z", "common")
        self.source_tail = line("2026-07-23T02:00:00Z", "node-a")
        self.destination_tail = line("2026-07-24T01:00:00Z", "pve")
        self.source.write_bytes(self.source_meta + self.common + self.source_tail)
        self.destination.write_bytes(
            self.destination_meta + self.common + self.destination_tail
        )

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def run_tool(
        self,
        *extra: str,
        active_processes: list[str] | None = None,
    ) -> tuple[int, str, str]:
        arguments = [
            SCRIPT.name,
            "--source",
            str(self.source),
            "--destination",
            str(self.destination),
            "--backup-root",
            str(self.backups),
            *extra,
        ]
        stdout = io.StringIO()
        stderr = io.StringIO()
        with (
            mock.patch.object(sys, "argv", arguments),
            mock.patch.object(
                MERGER,
                "active_codex_processes",
                return_value=[] if active_processes is None else active_processes,
            ),
            contextlib.redirect_stdout(stdout),
            contextlib.redirect_stderr(stderr),
        ):
            result = MERGER.main()
        return result, stdout.getvalue(), stderr.getvalue()

    def test_dry_run_reports_both_tails_without_modifying_destination(self) -> None:
        original = self.destination.read_bytes()
        result, stdout, stderr = self.run_tool()
        self.assertEqual(result, 0, stderr)
        self.assertIn("common body lines: 1", stdout)
        self.assertIn("source tail lines: 1", stdout)
        self.assertIn("destination tail lines: 1", stdout)
        self.assertEqual(self.destination.read_bytes(), original)
        self.assertFalse(self.backups.exists())

    def test_apply_merges_chronologically_backs_up_and_is_idempotent(self) -> None:
        original_destination = self.destination.read_bytes()
        result, stdout, stderr = self.run_tool("--apply")
        self.assertEqual(result, 0, stderr)
        self.assertIn("merge verification passed", stdout)
        self.assertEqual(
            self.destination.read_bytes(),
            self.destination_meta
            + self.common
            + self.source_tail
            + self.destination_tail,
        )

        backup = next(self.backups.iterdir())
        self.assertEqual(
            (backup / "destination.jsonl").read_bytes(),
            original_destination,
        )
        self.assertEqual((backup / "source.jsonl").read_bytes(), self.source.read_bytes())

        result, stdout, stderr = self.run_tool("--apply")
        self.assertEqual(result, 0, stderr)
        self.assertIn("nothing to change", stdout)
        self.assertEqual(len(list(self.backups.iterdir())), 1)

    def test_apply_refuses_active_codex_process(self) -> None:
        original = self.destination.read_bytes()
        result, _, stderr = self.run_tool(
            "--apply",
            active_processes=["pid=123 command=codex argv0=codex"],
        )
        self.assertEqual(result, 1)
        self.assertIn("Codex processes are still running", stderr)
        self.assertEqual(self.destination.read_bytes(), original)
        self.assertFalse(self.backups.exists())

    def test_rejects_reverse_tail_order(self) -> None:
        self.source.write_bytes(
            self.source_meta
            + self.common
            + line("2026-07-25T02:00:00Z", "late node-a")
        )
        result, _, stderr = self.run_tool()
        self.assertEqual(result, 1)
        self.assertIn("chronological merge is unsafe", stderr)


if __name__ == "__main__":
    unittest.main()
