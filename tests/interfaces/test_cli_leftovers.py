"""`namisync check` reports what interrupted operations left and the backups updates kept.

Real child processes are stopped inside an update or a restore and killed, then
the real entry point checks the pair. The report never changes the exit code.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import io
import os
from pathlib import Path
import re
import subprocess
import sys

import pytest

from namisync.interfaces.cli import EXIT_FAILED, EXIT_SUCCESS, _size_text, main
from namisync.workflows.database_maintenance import backup_database_pair
from namisync.workflows.database_pair import (
    DatabasePairState,
    initialize_database_pair,
    upgrade_database_pair,
)

from _child_process import WAIT_SECONDS, Child
from _v5_fixture import copy_v5_with_current_history


pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows file sharing and claims")

# Stops ``module.name`` before or after its nth call, inside an update or a
# ledger restore, and waits there to be killed.
_STOPPED = r"""
import importlib, os, sys, time
from datetime import datetime, timezone

module_name, name, nth, when, operation, ledger, history, *rest = sys.argv[1:]
module = os if module_name == "os" else importlib.import_module(module_name)
original = getattr(module, name)
calls = [0]


def hang():
    print("stopped", flush=True)
    time.sleep(120)


def wrapped(*args, **kwargs):
    calls[0] += 1
    if when == "before" and calls[0] == int(nth):
        hang()
    result = original(*args, **kwargs)
    if when == "after" and calls[0] == int(nth):
        hang()
    return result


setattr(module, name, wrapped)


class Clock:
    def now(self):
        return datetime.now(timezone.utc)


print("ready", flush=True)
if operation == "upgrade":
    from namisync.workflows.database_pair import upgrade_database_pair
    upgrade_database_pair(ledger, history, create=True)
else:
    from namisync.workflows.database_maintenance import restore_database_from_backup
    restore_database_from_backup(ledger, history, "ledger", rest[0], clock=Clock())
print("finished", flush=True)
"""


class _Clock:
    def now(self) -> datetime:
        return datetime.now(timezone.utc)


def _check(tmp_path: Path, ledger: Path, history: Path) -> subprocess.CompletedProcess[str]:
    """The real entry point, with its own LOCALAPPDATA and a scratch working folder."""

    cwd = tmp_path / "cwd"
    cwd.mkdir(exist_ok=True)
    environment = dict(os.environ, LOCALAPPDATA=str(tmp_path / "localappdata"))
    return subprocess.run(
        [
            sys.executable, "-m", "namisync", "check",
            "--database", str(ledger), "--history-database", str(history),
        ],
        cwd=cwd, env=environment, capture_output=True, text=True, timeout=WAIT_SECONDS * 3,
    )


def _check_eventually(tmp_path: Path, ledger: Path, history: Path):
    # A killed holder's claims can outlive it briefly on Windows.
    deadline = datetime.now() + timedelta(seconds=WAIT_SECONDS)
    while True:
        checked = _check(tmp_path, ledger, history)
        if "database-in-use" not in checked.stderr or datetime.now() > deadline:
            return checked


def _stop_and_kill(*arguments: str) -> None:
    child = Child(_STOPPED, *arguments)
    try:
        assert child.read() == "ready"
        assert child.read() == "stopped"
    finally:
        child.kill()


def _abandoned(path: Path) -> str:
    return (
        f"  Left by an interrupted NamiSync operation and never used: {path} "
        f"({_size_text(path.stat().st_size)}). Delete it to reclaim the space; nothing "
        "will use it."
    )


def _kept(path: Path, version: int) -> str:
    stamp = re.fullmatch(r".+\.backup-v\d+-(\d{8}T\d{12})Z", path.name)[1]
    at = datetime.strptime(stamp, "%Y%m%dT%H%M%S%f")
    return (
        f"(version {version}, {at:%Y-%m-%d %H:%M:%S} UTC, "
        f"{_size_text(path.stat().st_size)})"
    )


def test_an_update_killed_mid_backup_leaves_a_temporary_check_reports(tmp_path: Path) -> None:
    ledger, history = copy_v5_with_current_history(tmp_path / "data")
    _stop_and_kill("os", "rename", "1", "before", "upgrade", str(ledger), str(history))
    (temporary,) = ledger.parent.glob("ledger.db.migration-*.tmp")
    assert temporary.stat().st_size > 0

    checked = _check_eventually(tmp_path, ledger, history)

    # Older, as without the temporary: the report changes no exit code.
    assert checked.returncode == EXIT_FAILED, checked.stderr
    lines = checked.stdout.splitlines()
    assert lines[0] == "ledger: older"
    assert lines[2] == _abandoned(temporary)
    assert lines[3] == "history: ok"

    started = datetime.now(timezone.utc)
    upgraded = upgrade_database_pair(ledger, history, create=True)
    assert upgraded.contract.state is DatabasePairState.READY
    (backup,) = upgraded.backups
    checked = _check(tmp_path, ledger, history)

    assert checked.returncode == EXIT_SUCCESS, checked.stderr
    assert checked.stdout.splitlines() == [
        "ledger: ok",
        _abandoned(temporary),
        f"  Kept from updates, never removed automatically: {backup} {_kept(backup, 5)}",
        "history: ok",
    ]
    # The time shown is the update's, parsed from the name it was given.
    stamp = re.fullmatch(r"ledger\.db\.backup-v5-(\d{8}T\d{12})Z", backup.name)[1]
    at = datetime.strptime(stamp, "%Y%m%dT%H%M%S%f").replace(tzinfo=timezone.utc)
    assert started - timedelta(seconds=1) <= at <= datetime.now(timezone.utc)


def test_repeated_killed_starts_keep_one_update_backup_each_and_check_lists_both(
    tmp_path: Path,
) -> None:
    ledger, history = copy_v5_with_current_history(tmp_path / "data")
    for _ in range(2):
        _stop_and_kill(
            "namisync.db.migration", "_publish_backup", "1", "after", "upgrade",
            str(ledger), str(history),
        )
    backups = sorted(ledger.parent.glob("ledger.db.backup-v5-*"))
    assert len(backups) == 2

    checked = _check_eventually(tmp_path, ledger, history)

    assert checked.returncode == EXIT_FAILED, checked.stderr
    total = _size_text(sum(backup.stat().st_size for backup in backups))
    assert checked.stdout.splitlines()[2:5] == [
        f"  Kept from updates, never removed automatically (2 backups, {total} in all):",
        *(f"    {backup} {_kept(backup, 5)}" for backup in backups),
    ]
    # Facts only: whether one is the only copy of anything cannot be told.
    assert checked.stdout.splitlines()[5] == "history: ok"


@pytest.mark.parametrize(("module", "name", "nth", "when", "kind"), [
    # The pre-restore backup's copy, before it is published.
    ("os", "rename", "1", "before", "backup"),
    # The restore image, once written and before it replaces the ledger.
    ("namisync.db.maintenance", "_prepare_image", "1", "after", "restore"),
], ids=("pre-restore-backup", "image"))
def test_a_restore_killed_midway_leaves_a_temporary_check_reports(
    tmp_path: Path, module: str, name: str, nth: str, when: str, kind: str,
) -> None:
    data = tmp_path / "data"
    ledger, history = data / "ledger.db", data / "history.db"
    assert initialize_database_pair(ledger, history).state is DatabasePairState.READY
    (backup, _history_backup) = (
        entry.path for entry in backup_database_pair(ledger, history, clock=_Clock()).backups
    )
    _stop_and_kill(module, name, nth, when, "restore", str(ledger), str(history), str(backup))
    (temporary,) = data.glob(f"ledger.db.{kind}-*.tmp")

    checked = _check_eventually(tmp_path, ledger, history)

    assert checked.returncode == EXIT_SUCCESS, checked.stderr
    assert checked.stdout.splitlines() == ["ledger: ok", _abandoned(temporary), "history: ok"]


def test_check_prints_nothing_extra_without_leftovers_or_for_namisync_backups(
    tmp_path: Path,
) -> None:
    data = tmp_path / "data"
    ledger, history = data / "ledger.db", data / "history.db"
    assert initialize_database_pair(ledger, history).state is DatabasePairState.READY
    backup_database_pair(ledger, history, clock=_Clock())

    checked = _check(tmp_path, ledger, history)

    assert list(data.glob("ledger.db.backup-*"))
    assert (checked.returncode, checked.stdout, checked.stderr) == (
        EXIT_SUCCESS, "ledger: ok\nhistory: ok\n", "",
    )


def test_without_databases_the_leftovers_are_shown_under_their_role(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir()
    ledger, history = data / "ledger.db", data / "history.db"
    temporary = data / "history.db.create-0123456789abcdef.tmp"
    temporary.write_bytes(b"x" * 10)
    stdout = io.StringIO()

    assert main(
        ["check", "--database", str(ledger), "--history-database", str(history)],
        stdout=stdout, stderr=io.StringIO(),
    ) == EXIT_SUCCESS

    assert stdout.getvalue().splitlines()[2:] == ["history:", _abandoned(temporary)]


@pytest.mark.parametrize(("size", "text"), [
    (0, "0 bytes"), (1, "1 byte"), (1023, "1023 bytes"), (1024, "1.0 KB"),
    (1_048_575, "1.0 MB"), (1_048_576, "1.0 MB"), (1_073_741_823, "1.0 GB"),
    (1024 ** 4 - 1, "1.0 TB"), (5 * 1024 ** 4, "5.0 TB"),
])
def test_sizes_round_into_the_next_unit_rather_than_show_1024(size: int, text: str) -> None:
    assert _size_text(size) == text
