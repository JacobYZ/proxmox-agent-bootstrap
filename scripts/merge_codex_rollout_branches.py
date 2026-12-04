#!/usr/bin/env python3
"""Merge a quiesced source rollout tail into a continued destination rollout."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import stat
import sys
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path


class MergeError(RuntimeError):
    """Raised when rollout branches cannot be merged safely."""


@dataclass(frozen=True)
class Rollout:
    path: Path
    lines: list[bytes]
    records: list[dict[str, object]]
    thread_id: str


@dataclass(frozen=True)
class MergePlan:
    common_body_lines: int
    source_tail_lines: int
    destination_tail_lines: int
    merged_lines: list[bytes]
    already_merged: bool


def active_codex_processes() -> list[str]:
    active: list[str] = []
    proc = Path("/proc")
    if not proc.is_dir():
        return active

    for entry in proc.iterdir():
        if not entry.name.isdigit() or int(entry.name) == os.getpid():
            continue
        try:
            command = (entry / "comm").read_text(encoding="utf-8").strip()
            raw_cmdline = (entry / "cmdline").read_bytes()
        except (FileNotFoundError, PermissionError, ProcessLookupError):
            continue

        argv0 = ""
        if raw_cmdline:
            argv0 = Path(raw_cmdline.split(b"\0", 1)[0].decode(errors="replace")).name
        if command.startswith("codex") or argv0.startswith("codex"):
            active.append(f"pid={entry.name} command={command} argv0={argv0}")
    return sorted(active)


def read_rollout(path: Path) -> Rollout:
    if not path.is_file():
        raise MergeError(f"rollout does not exist: {path}")

    raw = path.read_bytes()
    if not raw:
        raise MergeError(f"rollout is empty: {path}")
    if not raw.endswith(b"\n"):
        raise MergeError(f"rollout does not end with a newline: {path}")

    lines = raw.splitlines(keepends=True)
    records: list[dict[str, object]] = []
    for line_number, line in enumerate(lines, start=1):
        try:
            record = json.loads(line)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise MergeError(
                f"invalid JSON at {path}:{line_number}: {exc}"
            ) from exc
        if not isinstance(record, dict):
            raise MergeError(f"record is not an object at {path}:{line_number}")
        records.append(record)

    first = records[0]
    payload = first.get("payload")
    if first.get("type") != "session_meta" or not isinstance(payload, dict):
        raise MergeError(f"first record is not session_meta: {path}")
    thread_id = payload.get("id")
    if not isinstance(thread_id, str) or not thread_id:
        raise MergeError(f"session_meta payload.id is missing: {path}")
    return Rollout(path=path, lines=lines, records=records, thread_id=thread_id)


def timestamp(record: dict[str, object]) -> datetime | None:
    value = record.get("timestamp")
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed


def plan_merge(source: Rollout, destination: Rollout) -> MergePlan:
    if source.path == destination.path:
        raise MergeError("source and destination must be different files")
    if source.thread_id != destination.thread_id:
        raise MergeError(
            "rollout thread IDs differ: "
            f"source={source.thread_id} destination={destination.thread_id}"
        )

    source_body = source.lines[1:]
    destination_body = destination.lines[1:]
    common = 0
    for source_line, destination_line in zip(source_body, destination_body):
        if source_line != destination_line:
            break
        common += 1

    if common == len(source_body):
        return MergePlan(
            common_body_lines=common,
            source_tail_lines=0,
            destination_tail_lines=len(destination_body) - common,
            merged_lines=destination.lines,
            already_merged=True,
        )

    source_tail = source_body[common:]
    destination_tail = destination_body[common:]
    if source_tail and destination_tail:
        source_timestamps = [
            value
            for record in source.records[common + 1 :]
            if (value := timestamp(record)) is not None
        ]
        destination_timestamps = [
            value
            for record in destination.records[common + 1 :]
            if (value := timestamp(record)) is not None
        ]
        if not source_timestamps or not destination_timestamps:
            raise MergeError("cannot establish chronological order for both tails")
        if max(source_timestamps) > min(destination_timestamps):
            raise MergeError(
                "source tail overlaps or follows destination tail; "
                "automatic chronological merge is unsafe"
            )

    merged = [destination.lines[0], *source_body, *destination_tail]
    return MergePlan(
        common_body_lines=common,
        source_tail_lines=len(source_tail),
        destination_tail_lines=len(destination_tail),
        merged_lines=merged,
        already_merged=False,
    )


def create_backup(
    source: Rollout,
    destination: Rollout,
    backup_root: Path,
    plan: MergePlan,
) -> Path:
    backup_root.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(backup_root, 0o700)
    timestamp_value = datetime.now(UTC).strftime("%Y%m%dT%H%M%S.%fZ")
    backup_dir = backup_root / timestamp_value
    backup_dir.mkdir(mode=0o700)

    source_backup = backup_dir / "source.jsonl"
    destination_backup = backup_dir / "destination.jsonl"
    shutil.copy2(source.path, source_backup)
    shutil.copy2(destination.path, destination_backup)
    os.chmod(source_backup, 0o600)
    os.chmod(destination_backup, 0o600)

    manifest = {
        "created_at": datetime.now(UTC).isoformat(),
        "thread_id": source.thread_id,
        "source": str(source.path),
        "destination": str(destination.path),
        "common_body_lines": plan.common_body_lines,
        "source_tail_lines": plan.source_tail_lines,
        "destination_tail_lines": plan.destination_tail_lines,
        "merged_line_count": len(plan.merged_lines),
    }
    manifest_path = backup_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    os.chmod(manifest_path, 0o600)
    return backup_dir


def atomic_replace(destination: Path, lines: list[bytes]) -> None:
    original = destination.stat()
    descriptor, temporary_name = tempfile.mkstemp(
        dir=destination.parent,
        prefix=f".{destination.name}.",
        suffix=".tmp",
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.writelines(lines)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary, stat.S_IMODE(original.st_mode))
        os.chown(temporary, original.st_uid, original.st_gid)
        os.replace(temporary, destination)
        directory_descriptor = os.open(destination.parent, os.O_DIRECTORY)
        try:
            os.fsync(directory_descriptor)
        finally:
            os.close(directory_descriptor)
    finally:
        if temporary.exists():
            temporary.unlink()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--destination", type=Path, required=True)
    parser.add_argument(
        "--backup-root",
        type=Path,
        default=Path.home() / ".codex-migration-backups" / "branch-merges",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="back up and merge; otherwise report the proposed merge",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        source = read_rollout(args.source.expanduser().resolve())
        destination = read_rollout(args.destination.expanduser().resolve())
        plan = plan_merge(source, destination)
        print(f"thread id: {source.thread_id}")
        print(f"common body lines: {plan.common_body_lines}")
        print(f"source tail lines: {plan.source_tail_lines}")
        print(f"destination tail lines: {plan.destination_tail_lines}")
        print(f"merged lines: {len(plan.merged_lines)}")

        if plan.already_merged:
            print("source history is already present in destination; nothing to change")
            return 0
        if not args.apply:
            print("dry run only; pass --apply after stopping all Codex processes")
            return 0

        active = active_codex_processes()
        if active:
            raise MergeError(
                "Codex processes are still running:\n" + "\n".join(active)
            )

        backup_dir = create_backup(
            source,
            destination,
            args.backup_root.expanduser().resolve(),
            plan,
        )
        atomic_replace(destination.path, plan.merged_lines)

        merged = read_rollout(destination.path)
        verification = plan_merge(source, merged)
        if not verification.already_merged:
            raise MergeError("post-merge verification did not find source history")
        if merged.lines != plan.merged_lines:
            raise MergeError("post-merge destination differs from planned bytes")

        print(f"backup: {backup_dir}")
        print("merge verification passed")
        return 0
    except (MergeError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
