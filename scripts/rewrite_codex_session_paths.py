#!/usr/bin/env python3
"""Rewrite migrated Codex rollout and SQLite paths while Codex is stopped."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import stat
import sys
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath


class MigrationError(RuntimeError):
    """Raised when the migration cannot be completed safely."""


@dataclass(frozen=True)
class PathMapper:
    source_home: PurePosixPath
    destination_work: PurePosixPath
    destination_codex_home: PurePosixPath

    def cwd(self, value: str) -> str:
        current = PurePosixPath(value)
        source_work = self.source_home / "work"

        if current in (self.source_home, source_work):
            return str(self.destination_work)

        try:
            relative = current.relative_to(self.source_home)
        except ValueError:
            return value

        if relative.parts and relative.parts[0] == ".codex":
            return str(self.destination_codex_home.joinpath(*relative.parts[1:]))
        return str(self.destination_work / relative)

    def rollout_path(self, value: str) -> str:
        current = PurePosixPath(value)
        source_codex_home = self.source_home / ".codex"
        try:
            relative = current.relative_to(source_codex_home)
        except ValueError:
            return value
        return str(self.destination_codex_home / relative)


@dataclass(frozen=True)
class RolloutChange:
    path: Path
    old_cwd: str
    new_cwd: str


def require_codex_layout(codex_home: Path) -> tuple[Path, Path]:
    sessions = codex_home / "sessions"
    state_db = codex_home / "state_5.sqlite"
    if not sessions.is_dir():
        raise MigrationError(f"sessions directory does not exist: {sessions}")
    if not state_db.is_file():
        raise MigrationError(f"state database does not exist: {state_db}")
    return sessions, state_db


def active_codex_processes() -> list[str]:
    active: list[str] = []
    proc = Path("/proc")
    if not proc.is_dir():
        return active

    for entry in proc.iterdir():
        if not entry.name.isdigit() or int(entry.name) == os.getpid():
            continue
        try:
            process_uid = entry.stat().st_uid
            command = (entry / "comm").read_text(encoding="utf-8").strip()
            raw_cmdline = (entry / "cmdline").read_bytes()
        except (FileNotFoundError, PermissionError, ProcessLookupError):
            continue

        argv0 = ""
        if raw_cmdline:
            argv0 = Path(raw_cmdline.split(b"\0", 1)[0].decode(errors="replace")).name
        if command.startswith("codex") or argv0.startswith("codex"):
            active.append(
                f"pid={entry.name} uid={process_uid} command={command} argv0={argv0}"
            )
    return sorted(active)


def load_session_meta(path: Path) -> tuple[dict[str, object], bytes]:
    with path.open("rb") as handle:
        first_line = handle.readline()
    if not first_line:
        raise MigrationError(f"empty rollout file: {path}")
    try:
        record = json.loads(first_line)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise MigrationError(f"invalid first JSONL line in {path}: {exc}") from exc
    if record.get("type") != "session_meta":
        raise MigrationError(f"first record is not session_meta: {path}")
    payload = record.get("payload")
    if not isinstance(payload, dict) or not isinstance(payload.get("cwd"), str):
        raise MigrationError(f"session_meta payload.cwd is missing or invalid: {path}")
    return record, first_line


def find_rollout_changes(sessions: Path, mapper: PathMapper) -> tuple[int, list[RolloutChange]]:
    files = sorted(sessions.rglob("rollout-*.jsonl"))
    changes: list[RolloutChange] = []
    for path in files:
        record, _ = load_session_meta(path)
        payload = record["payload"]
        assert isinstance(payload, dict)
        old_cwd = payload["cwd"]
        assert isinstance(old_cwd, str)
        new_cwd = mapper.cwd(old_cwd)
        if new_cwd != old_cwd:
            changes.append(RolloutChange(path=path, old_cwd=old_cwd, new_cwd=new_cwd))
    return len(files), changes


def sqlite_integrity(connection: sqlite3.Connection) -> None:
    result = connection.execute("PRAGMA integrity_check").fetchone()
    if result != ("ok",):
        raise MigrationError(f"SQLite integrity check failed: {result!r}")


def inspect_state_changes(state_db: Path, mapper: PathMapper) -> int:
    with sqlite3.connect(state_db) as connection:
        sqlite_integrity(connection)
        rows = connection.execute("SELECT cwd, rollout_path FROM threads").fetchall()
    return sum(
        mapper.cwd(cwd) != cwd or mapper.rollout_path(rollout_path) != rollout_path
        for cwd, rollout_path in rows
    )


def create_backup(
    codex_home: Path,
    sessions: Path,
    state_db: Path,
    backup_root: Path,
    mapper: PathMapper,
    rollout_changes: int,
    sqlite_changes: int,
) -> Path:
    backup_root.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(backup_root, 0o700)
    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S.%fZ")
    backup_dir = backup_root / timestamp
    backup_dir.mkdir(mode=0o700)

    shutil.copytree(sessions, backup_dir / "sessions", copy_function=shutil.copy2)
    backup_db = backup_dir / state_db.name
    with sqlite3.connect(state_db) as source, sqlite3.connect(backup_db) as destination:
        sqlite_integrity(source)
        source.backup(destination)
        sqlite_integrity(destination)
    os.chmod(backup_db, 0o600)

    manifest = {
        "created_at": datetime.now(UTC).isoformat(),
        "codex_home": str(codex_home),
        "source_home": str(mapper.source_home),
        "destination_work": str(mapper.destination_work),
        "rollout_changes": rollout_changes,
        "sqlite_changes": sqlite_changes,
    }
    manifest_path = backup_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    os.chmod(manifest_path, 0o600)
    return backup_dir


def rewrite_rollout(change: RolloutChange) -> None:
    original_mode = stat.S_IMODE(change.path.stat().st_mode)
    with change.path.open("rb") as source:
        first_line = source.readline()
        record = json.loads(first_line)
        payload = record["payload"]
        assert isinstance(payload, dict)
        payload["cwd"] = change.new_cwd

        descriptor, temporary_name = tempfile.mkstemp(
            dir=change.path.parent,
            prefix=f".{change.path.name}.",
            suffix=".tmp",
        )
        temporary = Path(temporary_name)
        try:
            with os.fdopen(descriptor, "wb") as destination:
                encoded = json.dumps(
                    record,
                    ensure_ascii=False,
                    separators=(",", ":"),
                ).encode("utf-8")
                destination.write(encoded + b"\n")
                shutil.copyfileobj(source, destination)
                destination.flush()
                os.fsync(destination.fileno())
            os.chmod(temporary, original_mode)
            os.replace(temporary, change.path)
        finally:
            if temporary.exists():
                temporary.unlink()


def rewrite_state(state_db: Path, mapper: PathMapper) -> int:
    changed = 0
    with sqlite3.connect(state_db) as connection:
        connection.execute("PRAGMA busy_timeout = 5000")
        sqlite_integrity(connection)
        connection.execute("BEGIN IMMEDIATE")
        rows = connection.execute("SELECT id, cwd, rollout_path FROM threads").fetchall()
        for thread_id, cwd, rollout_path in rows:
            new_cwd = mapper.cwd(cwd)
            new_rollout_path = mapper.rollout_path(rollout_path)
            if new_cwd == cwd and new_rollout_path == rollout_path:
                continue
            connection.execute(
                "UPDATE threads SET cwd = ?, rollout_path = ? WHERE id = ?",
                (new_cwd, new_rollout_path, thread_id),
            )
            changed += 1
        connection.commit()
        sqlite_integrity(connection)
        connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    return changed


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--codex-home",
        type=Path,
        default=Path.home() / ".codex",
        help="destination Codex home (default: ~/.codex)",
    )
    parser.add_argument(
        "--source-home",
        type=PurePosixPath,
        required=True,
        help="source agent home recorded in migrated sessions",
    )
    parser.add_argument(
        "--destination-work",
        type=PurePosixPath,
        required=True,
        help="destination trusted work directory",
    )
    parser.add_argument(
        "--backup-root",
        type=Path,
        help="private backup root (default: ~/.codex-migration-backups)",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="create a backup and apply changes; otherwise only report",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    codex_home = args.codex_home.expanduser().resolve()
    backup_root = (
        args.backup_root.expanduser().resolve()
        if args.backup_root
        else codex_home.parent / ".codex-migration-backups"
    )
    mapper = PathMapper(
        source_home=args.source_home,
        destination_work=args.destination_work,
        destination_codex_home=PurePosixPath(str(codex_home)),
    )

    try:
        sessions, state_db = require_codex_layout(codex_home)
        rollout_files, rollout_changes = find_rollout_changes(sessions, mapper)
        sqlite_changes = inspect_state_changes(state_db, mapper)
        print(f"rollout files inspected: {rollout_files}")
        print(f"rollout files to rewrite: {len(rollout_changes)}")
        print(f"SQLite threads to rewrite: {sqlite_changes}")

        if not args.apply:
            print("dry run only; pass --apply after stopping destination Codex")
            return 0

        active = active_codex_processes()
        if active:
            details = "\n".join(f"- {item}" for item in active)
            raise MigrationError(f"Codex processes are still running:\n{details}")

        if not rollout_changes and sqlite_changes == 0:
            print("nothing to change")
            return 0

        backup_dir = create_backup(
            codex_home,
            sessions,
            state_db,
            backup_root,
            mapper,
            len(rollout_changes),
            sqlite_changes,
        )
        print(f"backup created: {backup_dir}")

        for change in rollout_changes:
            rewrite_rollout(change)
        rewritten_threads = rewrite_state(state_db, mapper)

        _, remaining_rollouts = find_rollout_changes(sessions, mapper)
        remaining_threads = inspect_state_changes(state_db, mapper)
        if remaining_rollouts or remaining_threads:
            raise MigrationError(
                "post-migration verification found remaining source paths: "
                f"rollouts={len(remaining_rollouts)} SQLite={remaining_threads}"
            )

        print(f"rollout files rewritten: {len(rollout_changes)}")
        print(f"SQLite threads rewritten: {rewritten_threads}")
        print("migration verification passed")
        return 0
    except (MigrationError, OSError, sqlite3.Error) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
