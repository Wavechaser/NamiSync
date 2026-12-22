"""Shared CLI and real-process checks for reviewed location maintenance."""

from __future__ import annotations

import base64
import io
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

from namisync.db.connections import connect_ledger_reader
from namisync.interfaces.cli import EXIT_REFUSED, EXIT_SUCCESS, main

from _child_process import Child, WAIT_SECONDS
from _db_fixtures import NOW
from _maintenance_children import HOLD


_REPOSITORY = Path(__file__).parents[2]
_TABLES = ("locations", "mappings", "inventory", "mapping_correspondence", "runs")


class _NoInput(io.StringIO):
    def readline(self, *args) -> str:
        raise AssertionError("the command read standard input")


def _cli(*arguments: str, stdin: io.StringIO | None = None) -> tuple[int, str, str]:
    stdout, stderr = io.StringIO(), io.StringIO()
    code = main(list(arguments), stdin=stdin or _NoInput(), stdout=stdout, stderr=stderr)
    return code, stdout.getvalue(), stderr.getvalue()


def _json(*arguments: str) -> tuple[int, dict]:
    code, output, errors = _cli(*arguments, "--json")
    result = json.loads(output)
    assert result["exit_code"] == code, (output, errors)
    return code, result


def _environment(tmp_path: Path) -> dict[str, str]:
    environment = dict(os.environ)
    environment["PYTHONPATH"] = str(_REPOSITORY)
    environment["LOCALAPPDATA"] = str(tmp_path / "appdata")
    return environment


def _real(tmp_path: Path, *arguments: str) -> tuple[int, dict]:
    """One real ``namisync`` process outside the repository, with --json."""

    completed = subprocess.run(
        [sys.executable, "-m", "namisync", *arguments, "--json"],
        cwd=tmp_path, env=_environment(tmp_path), stdin=subprocess.DEVNULL,
        capture_output=True, check=False, timeout=60,
    )
    result = json.loads(completed.stdout.decode("ascii"))
    assert result["exit_code"] == completed.returncode
    return completed.returncode, result


def _databases(tmp_path: Path) -> tuple[str, ...]:
    return ("--database", str(tmp_path / "ledger.db"),
            "--history-database", str(tmp_path / "history.db"))


def run_printed_command(tmp_path: Path, command: str) -> str:
    """Run a printed NamiSync command as pasted against the temporary pair."""
    assert command.startswith("namisync ") and "--database " in command and "--history-database " in command
    environment = _environment(tmp_path)
    environment["PATH"] = str(Path(sys.executable).parent) + os.pathsep + environment["PATH"]
    process = subprocess.run(
        [shutil.which("pwsh") or "powershell", "-NoProfile", "-NonInteractive", "-Command", command],
        cwd=tmp_path, capture_output=True, env=environment, timeout=60,
    )
    assert process.returncode == 0, (process.stdout, process.stderr)
    return process.stdout.decode("utf-8", errors="replace")


def run_recovery_commands(tmp_path: Path, text: str) -> str:
    """Run the printed copies and the check as pasted, outside the database folder."""
    commands = [line for line in text.splitlines() if line.startswith(("Copy-Item ", "namisync check "))]
    assert len(commands) >= 2 and commands[-1].startswith("namisync check "), text
    assert all(line.startswith("Copy-Item -LiteralPath ") for line in commands[:-1])
    script = "\n".join([
        "$ProgressPreference = 'SilentlyContinue'", "$ErrorActionPreference = 'Stop'",
        *commands, "exit $LASTEXITCODE",
    ])
    environment = _environment(tmp_path)
    environment["PATH"] = str(Path(sys.executable).parent) + os.pathsep + environment["PATH"]
    environment["PYTHONUTF8"] = "1"
    result = subprocess.run(
        [shutil.which("pwsh") or "powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand",
         base64.b64encode(script.encode("utf-16-le")).decode("ascii")],
        env=environment, cwd=tmp_path, stdin=subprocess.DEVNULL, capture_output=True, timeout=60,
    )
    assert result.returncode in (0, 4) and not result.stderr, (result.returncode, result.stderr[:1000])
    return result.stdout.decode("utf-8")


def _texts(result: dict) -> str:
    return "\n".join(message["text"] for message in result["messages"])


def seed_acknowledged_location(ledger: Path) -> None:
    at = NOW.isoformat()
    with closing(sqlite3.connect(ledger)) as c, c:
        c.execute("INSERT INTO volumes (serial, fs_type, device_id, first_seen_at, last_seen_at) "
                  "VALUES ('AB12', 'NTFS', 'E:\\', ?, ?)", (at, at))
        c.execute("INSERT INTO locations (volume_id, volume_relative_path, volume_relative_path_key, "
                  "created_at, last_seen_at) VALUES (1, 'Photos', 'photos', ?, ?)", (at, at))
        c.execute("INSERT INTO inventory (location_id, rel_path, rel_path_key, entry_kind, presence, "
                  "last_observed_at, scope_token, missing_since, acknowledged_at) "
                  "VALUES (1, 'a', 'A', 'file', 'missing', ?, 's', ?, ?)", (at, at, at))


def _dump(tmp_path: Path) -> dict[str, list[tuple]]:
    with closing(connect_ledger_reader(tmp_path / "ledger.db")) as c:
        return {table: [tuple(row) for row in c.execute(f"SELECT * FROM {table} ORDER BY rowid")]
                for table in _TABLES}


def check_restore_invalidates(tmp_path, kind, location, databases):
    code, backup = _real(tmp_path, "backup", *databases)
    assert code == EXIT_SUCCESS, backup
    ledger_backup = next(item["path"] for item in backup["backups"] if item["role"] == "ledger")
    code, reviewed = _real(tmp_path, kind, "--location-id", location, "--review-only", *databases)
    assert code == EXIT_SUCCESS, reviewed
    if kind == "purge":
        assert reviewed["review"]["rows"] == 1
    code, restored = _real(tmp_path, "restore", "ledger", ledger_backup, *databases)
    assert code == EXIT_SUCCESS, restored
    before = _dump(tmp_path)
    assert any(str(row[0]) == location for row in before["locations"]), "the restore kept it"

    code, refused = _real(tmp_path, kind, "--location-id", location, "--commit",
                          reviewed["review"]["token"], *databases)

    assert (code, refused["reason"], refused["reason_detail"]) == (
        EXIT_REFUSED, f"{kind}-refused", "changed")
    assert "the ledger was restored or replaced" in _texts(refused)
    assert _dump(tmp_path) == before
    # A fresh review of the restored ledger commits.
    code, fresh = _real(tmp_path, kind, "--location-id", location, "--review-only", *databases)
    assert fresh["review"]["token"] != reviewed["review"]["token"]
    code, committed = _real(tmp_path, kind, "--location-id", location, "--commit",
                         fresh["review"]["token"], *databases)
    assert code == EXIT_SUCCESS, committed


def check_contention(tmp_path, kind, location, databases):
    code, reviewed = _json(kind, "--location-id", location, "--review-only", *databases)
    before = _dump(tmp_path)
    child = Child(HOLD, "recorder", str(tmp_path / "ledger.db"), str(tmp_path / "history.db"))
    try:
        assert child.read() == "held"
        code, refused = _json(kind, "--location-id", location, "--commit",
                              reviewed["review"]["token"], *databases)
        # Read while the holder lives: after a kill this process's next
        # read-only open may meet the holder's WAL unrecovered.
        after = _dump(tmp_path)
    finally:
        child.kill()
    assert (code, refused["reason"], refused["reason_detail"]) == (
        EXIT_REFUSED, f"{kind}-refused", "ledger-in-use")
    assert f"{kind.capitalize()} refused: Other NamiSync work is using the ledger" in _texts(refused)
    assert after == before


_KILLED_INSIDE = r"""
import sys, time
import namisync.db.contracts as contracts

original = contracts.DatabaseConnectionOwner.open_writer


def open_writer(self, path, *args, **kwargs):
    connection = original(self, path, *args, **kwargs)

    def trace(statement):
        # Both transactions reach this after matching the digest.
        if statement.lstrip().startswith("DELETE FROM inventory"):
            print("inside", flush=True)
            time.sleep(120)

    connection.set_trace_callback(trace)
    return connection


contracts.DatabaseConnectionOwner.open_writer = open_writer
from namisync.interfaces.cli import main
sys.exit(main(sys.argv[1:]))
"""


def kill_during_delete(tmp_path, kind, location, databases):
    code, reviewed = _real(tmp_path, kind, "--location-id", location, "--review-only", *databases)
    token = reviewed["review"]["token"]
    before = _dump(tmp_path)
    process = subprocess.Popen(
        [sys.executable, "-c", _KILLED_INSIDE, kind, "--location-id", location,
         "--commit", token, *databases],
        cwd=tmp_path, env=_environment(tmp_path), stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    try:
        lines = []
        while (line := process.stdout.readline()) and line.strip() != "inside":
            lines.append(line)
        assert line.strip() == "inside", (lines, process.stderr.read())
    finally:
        process.kill()
        process.wait(WAIT_SECONDS)

    # The next open, a fresh process as the user's next command, sees the
    # whole old ledger: the digest over every row it covers is unchanged.
    code, fresh = _real(tmp_path, kind, "--location-id", location, "--review-only", *databases)
    assert (code, fresh["review"]["token"]) == (EXIT_SUCCESS, token)
    assert _dump(tmp_path) == before
    return token
