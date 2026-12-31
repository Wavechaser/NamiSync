"""Pair maintenance under both exclusive claims: refusals, kills, readers, a desktop.

Restore trials run the real workflow in a child process that stops at a named
stage and is killed from here; every trial then finds the old or the new
database, never a mix, and a rerun finishes.
"""

from __future__ import annotations

from contextlib import closing
from datetime import datetime, timedelta, timezone
import io
import os
from pathlib import Path
import sqlite3
from threading import Thread
from time import monotonic, sleep

import pytest

import namisync.db.maintenance as maintenance
from namisync.core.planning import OperationKind
from namisync.db.claims import DatabaseClaim, hold_maintenance_claims
from namisync.db.contracts import DatabaseDamagedError, probe_database_file_contract
from namisync.db.maintenance import DatabaseCheckState, backup_database
from namisync.db.migration import _BackupVerificationFailed
from namisync.db.schema import HISTORY_SCHEMA_VERSION, DatabaseCause, DatabaseFacts, PeerState
from namisync.core.session import SessionAdmissionRefused
from namisync.interfaces.cli import EXIT_REFUSED, EXIT_SUCCESS, main
from namisync.interfaces.service import NamiSyncService
from namisync.workflows.database_maintenance import (
    backup_database_pair,
    check_database_pair,
    delete_listed_file,
    list_pair_leftovers,
    restore_database_from_backup,
)
from namisync.workflows.database_pair import (
    DatabasePairState,
    upgrade_database_pair,
    initialize_database_pair,
    validate_database_pair,
)
from namisync.workflows.runtime import LocalWorkflowRuntime

from _child_process import WAIT_SECONDS, Child, run_child
from _db_fixtures import NOW, file_stat, operation, plan, seed_history_run, setup_recorder
from _db_fixtures import database_main_and_wal_bytes as _bytes
from _db_fixtures import (
    maintenance_file_bytes as _files,
    snapshot_ledger_instance as _instance,
    snapshot_query as _query,
)
from _maintenance_children import DESKTOP as _DESKTOP, HOLD as _HOLD, RESTORE as _RESTORE
from _place_aliases import ALIAS_KINDS, PlaceAliases
from _released_fixture import copy_released_pair
from _v5_fixture import V5_BACKUPS, copy_v5_pair, copy_v5_with_current_history


pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows file sharing and claims")

UTC = timezone.utc
_T1 = datetime(2026, 11, 25, 9, 0, tzinfo=UTC)
_READ_INSTANCE = r"""
import sqlite3, sys
connection = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
print(connection.execute("SELECT value FROM schema_metadata WHERE key = 'instance_id'").fetchone()[0])
"""


class _Clock:
    def __init__(self, value: datetime | None = None) -> None:
        self.value = value

    def now(self) -> datetime:
        return self.value or datetime.now(UTC)


def _pair(directory: Path) -> tuple[Path, Path]:
    ledger, history = directory / "ledger.db", directory / "history.db"
    assert initialize_database_pair(ledger, history).state is DatabasePairState.READY
    copy = operation(OperationKind.COPY, source=file_stat(), target=None)
    setup_recorder(ledger, plan((copy,))).recorder.close()
    seed_history_run(
        history, "seeded", ledger_instance_id=_instance(ledger), created_at=NOW, started_at=NOW,
    )
    return ledger, history


@pytest.mark.parametrize("role", ["ledger", "history"])
def test_live_restore_refuses_unreadable_store_but_backup_and_check_work(tmp_path, role):
    ledger, history = _pair(tmp_path)
    recovery = tmp_path / "recovery.db"
    recovery.mkdir()
    with NamiSyncService(ledger, history) as service:
        assert service.adopt_database_contracts().state == "ready"
        assert service.check_databases().contract.state is DatabasePairState.READY
        backup = _backup(ledger, history)[role]
        result = restore_database_from_backup(
            ledger, history, role, backup, clock=_Clock(), held_open=True,
        )
        assert result.contract.reason == "restore-failed"
        assert "Saved tasks" in result.contract.guidance
        assert recovery.is_dir()


def test_recovery_placement_and_output_share_identity(tmp_path):
    ledger, history = _pair(tmp_path)
    with closing(LocalWorkflowRuntime(ledger, history)) as runtime:
        for suffix in ("", "-wal", "-shm", "-journal", ".claim"):
            artifact = tmp_path / ("recovery.db" + suffix)
            with pytest.raises(ValueError, match="recovery"):
                runtime.validate_plan_output_path(artifact, str(tmp_path / "a"), str(tmp_path / "b"))
            with pytest.raises(ValueError, match="recovery"):
                NamiSyncService(ledger, artifact)
            assert not artifact.exists()
        target = tmp_path / "recovery.db"
        target.touch()
        alias = tmp_path / "alias"
        alias.hardlink_to(target)
        with pytest.raises(ValueError, match="recovery"):
            runtime.validate_plan_output_path(alias, str(tmp_path / "a"), str(tmp_path / "b"))


def _add_run(ledger: Path) -> None:
    copy = operation(OperationKind.COPY, source=file_stat(identity_index=9), target=None)
    setup_recorder(ledger, plan((copy,)), run_token="b" * 32).recorder.close()


def _backup(ledger: Path, history: Path, *, clock: _Clock | None = None):
    result = backup_database_pair(ledger, history, clock=clock or _Clock())
    assert result.contract.state is DatabasePairState.READY, result.contract
    return {backup.role: backup.path for backup in result.backups}


def _eventually(operation):
    # A killed holder's locks and handles may outlive it briefly on Windows.
    deadline = monotonic() + WAIT_SECONDS
    while True:
        result = operation()
        if getattr(getattr(result, "contract", None), "reason", None) != "database-in-use":
            return result
        if monotonic() > deadline:
            return result
        sleep(0.05)


def _read_instance_eventually(ledger: Path) -> str:
    deadline = monotonic() + WAIT_SECONDS
    while True:
        try:
            with closing(sqlite3.connect(ledger.as_uri() + "?mode=ro", uri=True)) as connection:
                return connection.execute(
                    "SELECT value FROM schema_metadata WHERE key = 'instance_id'"
                ).fetchone()[0]
        except sqlite3.OperationalError:
            # SQLITE_IOERR_TRUNCATE while a killed process's -shm handle lingers.
            if monotonic() > deadline:
                raise
            sleep(0.05)


# --- claims ------------------------------------------------------------------


@pytest.mark.parametrize("kind", ("recorder", "observer"))
def test_maintenance_refuses_while_a_writer_holds_a_shared_claim(
    tmp_path: Path, kind: str,
) -> None:
    ledger, history = _pair(tmp_path)
    backup = _backup(ledger, history)["ledger"]
    child = Child(_HOLD, kind, str(ledger), str(history))
    try:
        assert child.read() == "held"
        before = _bytes(ledger, history)
        files = sorted(path.name for path in tmp_path.iterdir())
        results = (
            check_database_pair(ledger, history),
            backup_database_pair(ledger, history, clock=_Clock()),
            restore_database_from_backup(ledger, history, "ledger", backup, clock=_Clock()),
        )
        for result in results:
            assert result.contract.state is DatabasePairState.REFUSED
            assert result.contract.reason == "database-in-use"
            assert "in use by NamiSync work" in result.contract.guidance
        assert results[0].checks == ()
        assert results[1].backups == ()
        assert results[2].restore is None
        assert _bytes(ledger, history) == before
        assert sorted(path.name for path in tmp_path.iterdir()) == files
    finally:
        child.kill()
    assert _eventually(lambda: check_database_pair(ledger, history)).contract.state is (
        DatabasePairState.READY
    )


# --- check and backup ----------------------------------------------------------


@pytest.mark.parametrize(("ledger_name", "history_name", "role", "suffix"), [
    ("collision.db", "collision.db.claim", "history", ".claim"),
    ("COLLISION.db.claim", "collision.DB", "ledger", ".claim"),
    ("x.db", "x.db-wal", "history", "-wal"),
    ("x.db-shm", "x.db", "ledger", "-shm"),
    ("x.db", "x.db-journal", "history", "-journal"),
])
def test_a_database_at_the_other_ones_claim_or_sidecar_path_is_refused_before_any_file(
    tmp_path: Path, ledger_name: str, history_name: str, role: str, suffix: str,
) -> None:
    # External review (third A4): check took the ledger's claim at the History
    # path and so created a zero-byte History main. As a sidecar, the History
    # file would be overwritten by the ledger's SQLite.
    ledger, history = tmp_path / ledger_name, tmp_path / history_name
    calls = (
        lambda: check_database_pair(ledger, history),
        lambda: backup_database_pair(ledger, history, clock=_Clock()),
        lambda: restore_database_from_backup(
            ledger, history, "history", tmp_path / "absent", clock=_Clock(),
        ),
        lambda: validate_database_pair(ledger, history),
        lambda: upgrade_database_pair(ledger, history, create=True),
        lambda: initialize_database_pair(ledger, history),
        lambda: NamiSyncService(ledger, history),
    )
    for call in calls:
        with pytest.raises(
            ValueError, match=f"the {role} database path .* database's {suffix} file",
        ):
            call()
    assert list(tmp_path.iterdir()) == []


def _pair_calls(ledger: Path, history: Path, absent: Path) -> tuple:
    return (
        lambda: check_database_pair(ledger, history),
        lambda: backup_database_pair(ledger, history, clock=_Clock()),
        lambda: restore_database_from_backup(ledger, history, "history", absent, clock=_Clock()),
        lambda: validate_database_pair(ledger, history),
        lambda: upgrade_database_pair(ledger, history, create=True),
        lambda: initialize_database_pair(ledger, history),
        lambda: NamiSyncService(ledger, history),
    )


@pytest.mark.parametrize("kind", (*ALIAS_KINDS, "hard-link"))
def test_one_file_by_two_spellings_is_refused_as_the_pair_before_any_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str,
) -> None:
    # M2-B16: the pair compared spellings, so the ledger and History as one
    # file through ``\\?\`` or an admin share were admitted and refused late
    # as "in use", leaving a claim file behind.
    aliases = PlaceAliases(tmp_path, monkeypatch)
    ledger = aliases.home / "pair.db"
    if kind == "hard-link":
        ledger.write_bytes(b"")
        history = aliases.hard_link(ledger)
    else:
        history = Path(aliases.spell(kind, ledger))
    before = sorted(str(path) for path in tmp_path.rglob("*"))
    for call in _pair_calls(ledger, history, tmp_path / "absent"):
        with pytest.raises(ValueError, match="ledger and history databases must use distinct paths"):
            call()
    assert sorted(str(path) for path in tmp_path.rglob("*")) == before


@pytest.mark.parametrize("suffix", ("", ".claim", "-wal", "-shm", "-journal"))
def test_database_files_cannot_be_folders_for_the_peer(tmp_path: Path, suffix: str) -> None:
    main = tmp_path / "data" / "pair.db"
    nested = main.parent / f"PAIR.db{suffix}" / "sub" / "other.db"
    for ledger, history in ((main, nested), (nested, main)):
        for call in _pair_calls(ledger, history, tmp_path / "absent"):
            with pytest.raises(ValueError, match="folder"):
                call()
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("name", (
    "settings.json", "presets.json", "recovery.db", "recovery.db.claim",
    "recovery.db-wal", "recovery.db-shm", "recovery.db-journal",
))
@pytest.mark.parametrize("existing", (False, True))
def test_companion_file_cannot_be_a_folder_through_an_alias(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str, existing: bool,
) -> None:
    aliases = PlaceAliases(tmp_path, monkeypatch)
    member = aliases.home / name
    if existing:
        member.write_bytes(b"keep")
    main = aliases.home / "main.db"
    nested = Path(aliases.spell("junction", aliases.home / name.upper())) / "sub" / "peer.db"
    before = sorted(aliases.home.iterdir())
    for call in _pair_calls(main, nested, tmp_path / "absent"):
        with pytest.raises(ValueError, match="folder"):
            call()
    if name.startswith("recovery.db"):
        with pytest.raises(ValueError, match="folder"):
            initialize_database_pair(nested, main)
    assert sorted(aliases.home.iterdir()) == before
    if existing:
        assert member.read_bytes() == b"keep"


def test_names_ntfs_keeps_distinct_are_admitted_as_a_pair(tmp_path: Path) -> None:
    # Pins an M2-B16 decision: Path equality (str.lower) equated ``k.db`` and
    # ``K.db`` with U+212A KELVIN SIGN, so the pair was refused; NTFS keeps
    # them as two files, and identity admits them.
    ledger, history = tmp_path / "k.db", tmp_path / "K.db"
    assert ledger == history
    with NamiSyncService(ledger, history):
        pass
    assert validate_database_pair(ledger, history).state is DatabasePairState.FRESH
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("kind", ALIAS_KINDS)
def test_a_database_at_an_alias_of_the_other_ones_sidecar_is_refused_before_any_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str,
) -> None:
    aliases = PlaceAliases(tmp_path, monkeypatch)
    ledger = aliases.home / "pair.db"
    for suffix in (".claim", "-wal", "-shm", "-journal"):
        history = Path(aliases.spell(kind, aliases.home / f"PAIR.DB{suffix.upper()}"))
        for call in _pair_calls(ledger, history, tmp_path / "absent"):
            with pytest.raises(
                ValueError, match=f"the history database path .* database's {suffix} file",
            ):
                call()
    assert sorted(path.name for path in aliases.home.iterdir()) == ["sub"]


def test_check_reports_every_role_in_any_pair_state(tmp_path: Path) -> None:
    ledger, history = _pair(tmp_path)
    result = check_database_pair(ledger, history)
    assert result.contract.state is DatabasePairState.READY
    assert [(check.role, check.state) for check in result.checks] == [
        ("ledger", DatabaseCheckState.OK), ("history", DatabaseCheckState.OK),
    ]
    for suffix in ("", "-wal", "-shm"):
        Path(f"{ledger}{suffix}").unlink(missing_ok=True)
    result = check_database_pair(ledger, history)
    assert (result.contract.state, result.contract.reason) == (
        DatabasePairState.INCOMPLETE, "ledger-missing",
    )
    assert [(check.role, check.state) for check in result.checks] == [
        ("ledger", DatabaseCheckState.MISSING), ("history", DatabaseCheckState.OK),
    ]
    # A stray sidecar where the ledger was is still an inconsistent pair.
    Path(f"{ledger}-wal").write_bytes(b"")
    result = check_database_pair(ledger, history)
    assert (result.contract.state, result.contract.reason) == (
        DatabasePairState.REFUSED, "inconsistent-pair",
    )
    assert [(check.role, check.state) for check in result.checks] == [
        ("ledger", DatabaseCheckState.MISSING), ("history", DatabaseCheckState.OK),
    ]
    assert result.checks[0].problems == ("ledger.db-wal is present without its database",)


def test_backup_requires_a_ready_pair_and_writes_nothing_otherwise(tmp_path: Path) -> None:
    ledger, history = copy_released_pair(tmp_path / "data")
    before = _files(ledger.parent)
    result = backup_database_pair(ledger, history, clock=_Clock())
    assert (result.contract.state, result.contract.reason) == (
        DatabasePairState.MIGRATION_REQUIRED, "pair-older",
    )
    assert result.backups == ()
    assert _files(ledger.parent) == before


@pytest.mark.parametrize("missing", ("ledger", "history"))
def test_backup_refuses_an_incomplete_pair_with_the_completion_direction(
    tmp_path: Path, missing: str,
) -> None:
    ledger, history = _pair(tmp_path)
    for suffix in ("", "-wal", "-shm"):
        Path(f"{ledger if missing == 'ledger' else history}{suffix}").unlink(missing_ok=True)
    before = _files(tmp_path)
    result = backup_database_pair(ledger, history, clock=_Clock())
    assert (result.contract.state, result.contract.reason) == (
        DatabasePairState.INCOMPLETE, f"{missing}-missing",
    )
    assert result.contract.facts == DatabaseFacts(missing)
    assert result.backups == ()
    assert _files(tmp_path) == before


def test_restore_then_backup_after_clock_rollback_preserves_previous_ledger(tmp_path: Path) -> None:
    ledger, history = _pair(tmp_path)
    copies = [
        _backup(ledger, history, clock=_Clock(_T1 + timedelta(minutes=i)))["ledger"]
        for i in range(3)
    ]
    _add_run(ledger)
    clock = _Clock(_T1 - timedelta(days=1))
    result = restore_database_from_backup(ledger, history, "ledger", copies[0], clock=clock)
    kept = result.restore.kept
    previous = kept.read_bytes()

    clock.value += timedelta(minutes=1)
    latest = _backup(ledger, history, clock=clock)["ledger"]
    assert kept.read_bytes() == previous
    listed = list_pair_leftovers(ledger, history)[0].files.maintenance_backups
    assert [item.path for item in listed] == [latest, kept, copies[2]]


def test_equal_timestamps_rotate_by_numeric_generation(tmp_path: Path) -> None:
    ledger, history = _pair(tmp_path)
    for generation in (6, 7):
        (tmp_path / f"LEDGER.DB.backup-g{generation}-20261125T090000000000Z").touch()
    # A matching name advances the number even when it cannot enter rotation.
    folder = tmp_path / "LEDGER.DB.backup-g8-20261125T090000000000Z"
    folder.mkdir()
    clock = _Clock(_T1)
    for _ in range(2):
        _backup(ledger, history, clock=clock)
    listed = list_pair_leftovers(ledger, history)[0].files.maintenance_backups
    assert [item.generation for item in listed] == [10, 9, 7]
    assert folder.is_dir()


def test_delete_stops_at_close_and_never_reports_a_late_failure_as_refusal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    ledger, history = _pair(tmp_path)
    with closing(LocalWorkflowRuntime(ledger, history)) as runtime:
        runtime.backup_databases()
        [backup] = runtime.list_database_leftovers()[0].files.maintenance_backups
    with pytest.raises(RuntimeError, match="closed"):
        runtime.delete_database_file("ledger", backup.deletion)
    assert backup.path.exists()
    release = DatabaseClaim.release

    def late_failure(claim):
        release(claim)
        raise OSError("unlock failed")

    with closing(LocalWorkflowRuntime(ledger, history)) as runtime, monkeypatch.context() as patch:
        patch.setattr(DatabaseClaim, "release", late_failure)
        with pytest.raises(OSError, match="unlock failed"):
            runtime.delete_database_file("ledger", backup.deletion)
    assert not backup.path.exists()


def test_backups_rotate_to_three_and_leave_migration_backups(tmp_path: Path) -> None:
    ledger, history = copy_released_pair(tmp_path / "data")
    migrated = upgrade_database_pair(ledger, history, create=True).backups
    assert len(migrated) == 2
    published = []
    for minute in range(5):
        result = backup_database_pair(
            ledger, history, clock=_Clock(_T1 + timedelta(minutes=minute)),
        )
        assert result.contract.state is DatabasePairState.READY
        assert result.removal_failures == ()
        published.append(result)
    assert [len(result.removed) for result in published] == [0, 0, 0, 2, 2]
    for role in ("ledger", "history"):
        assert sorted(path.name for path in ledger.parent.glob(f"{role}.db.backup-g*")) == [
            f"{role}.db.backup-g{minute + 1}-20261125T09{minute:02d}00000000Z" for minute in (2, 3, 4)
        ]
    assert all(path.exists() for path in migrated)


def test_rotation_never_removes_a_live_database_named_like_a_backup(tmp_path: Path) -> None:
    # A valid custom History path that matches the ledger's backup pattern,
    # with a generation above any of the ledger backups.
    ledger = tmp_path / "ledger.db"
    history = tmp_path / "ledger.db.backup-g99-20200101T000000000000Z"
    assert initialize_database_pair(ledger, history).state is DatabasePairState.READY
    history_bytes = history.read_bytes()

    for minute in range(5):
        result = backup_database_pair(
            ledger, history, clock=_Clock(_T1 + timedelta(minutes=minute)),
        )
        assert result.contract.state is DatabasePairState.READY, result.contract
        assert history not in result.removed and result.removal_failures == ()

    assert history.read_bytes() == history_bytes
    # History is not counted toward the three kept ledger backups.
    assert sorted(path.name for path in tmp_path.glob("ledger.db.backup-g?-2026*")) == [
        f"ledger.db.backup-g{minute + 1}-20261125T09{minute:02d}00000000Z" for minute in (2, 3, 4)
    ]
    assert check_database_pair(ledger, history).contract.state is DatabasePairState.READY


def test_a_failed_history_backup_keeps_the_ledger_backup_and_rotates_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    ledger, history = _pair(tmp_path)
    for minute in range(3):
        _backup(ledger, history, clock=_Clock(_T1 + timedelta(minutes=minute)))
    before = sorted(path.name for path in tmp_path.glob("*.backup-*"))
    verify = maintenance._verify_backup

    def reject_history(copy, *, history, **keywords):
        if history:
            raise _BackupVerificationFailed("the backup failed its integrity check")
        verify(copy, history=history, **keywords)

    monkeypatch.setattr(maintenance, "_verify_backup", reject_history)
    result = backup_database_pair(ledger, history, clock=_Clock(_T1 + timedelta(hours=1)))

    assert (result.contract.state, result.contract.reason) == (
        DatabasePairState.REFUSED, "backup-failed",
    )
    assert [backup.role for backup in result.backups] == ["ledger"]
    assert result.removed == ()
    assert sorted(path.name for path in tmp_path.glob("*.backup-*")) == sorted(
        [*before, result.backups[0].path.name]
    )


def _dangle(main: Path, *, history: bool = False) -> None:
    """Leave one row that refers to a row that is not there."""

    with closing(sqlite3.connect(main, isolation_level=None)) as connection:
        connection.execute("PRAGMA foreign_keys = OFF")
        if history:
            connection.execute(
                "INSERT INTO history_phases(run_id, phase_order, phase, status, "
                "items_done, bytes_done) VALUES (999, 0, 'scan', 'completed', 0, 0)"
            )
        else:
            connection.execute(
                "INSERT INTO mappings(source_location_id, target_location_id, created_at) "
                "VALUES (1000, 2000, '2026-01-01T00:00:00.000000Z')"
            )


def test_backups_of_a_ledger_with_a_dangling_reference_never_displace_restorable_ones(
    tmp_path: Path,
) -> None:
    # The review's reproduction: three backups after a dangling foreign key
    # used to rotate out every backup that restore accepts.
    ledger, history = _pair(tmp_path)
    good = [
        _backup(ledger, history, clock=_Clock(_T1 + timedelta(minutes=minute)))["ledger"]
        for minute in range(3)
    ]
    _dangle(ledger)
    assert check_database_pair(ledger, history).checks[0].state is (
        DatabaseCheckState.FOREIGN_KEY_VIOLATIONS
    )
    before = sorted(path.name for path in tmp_path.glob("*.backup-*"))

    for hour in range(1, 4):
        result = backup_database_pair(ledger, history, clock=_Clock(_T1 + timedelta(hours=hour)))
        assert (result.contract.state, result.contract.reason) == (
            DatabasePairState.REFUSED, "backup-failed",
        )
        assert "foreign key violations" in result.contract.guidance
        assert (result.backups, result.removed) == ((), ())
    assert sorted(path.name for path in tmp_path.glob("*.backup-*")) == before

    # Each kept backup still restores; the first sets the violating ledger aside.
    for index, backup in enumerate(good):
        restored = restore_database_from_backup(
            ledger, history, "ledger", backup, clock=_Clock(_T1 + timedelta(hours=5 + index)),
        )
        assert restored.contract.state is DatabasePairState.READY, restored.contract
        assert restored.restore.kept_as == ("replaced" if index == 0 else "backup")
    assert check_database_pair(ledger, history).checks[0].state is DatabaseCheckState.OK


def test_a_history_with_a_dangling_reference_keeps_the_ledger_backup_and_rotates_nothing(
    tmp_path: Path,
) -> None:
    ledger, history = _pair(tmp_path)
    for minute in range(3):
        _backup(ledger, history, clock=_Clock(_T1 + timedelta(minutes=minute)))
    before = sorted(path.name for path in tmp_path.glob("*.backup-*"))
    _dangle(history, history=True)

    result = backup_database_pair(ledger, history, clock=_Clock(_T1 + timedelta(hours=1)))

    assert (result.contract.state, result.contract.reason) == (
        DatabasePairState.REFUSED, "backup-failed",
    )
    assert "The history database" in result.contract.guidance
    assert "foreign key violations" in result.contract.guidance
    assert [backup.role for backup in result.backups] == ["ledger"]
    assert result.removed == ()
    assert sorted(path.name for path in tmp_path.glob("*.backup-*")) == sorted(
        [*before, result.backups[0].path.name]
    )


# --- restore refusals ----------------------------------------------------------


def _refusal_sources(tmp_path: Path, ledger: Path, history: Path) -> dict[str, tuple[str, Path]]:
    released = tmp_path / "released"
    old_ledger, old_history = copy_released_pair(released)
    migrated = upgrade_database_pair(old_ledger, old_history, create=True).backups
    v4 = next(path for path in migrated if path.name.startswith("ledger"))
    v8 = next(path for path in migrated if path.name.startswith("history"))
    backups = _backup(ledger, history)
    damaged = tmp_path / "damaged.backup"
    data = bytearray(backups["ledger"].read_bytes())
    data[100:612] = b"\xa5" * 512
    damaged.write_bytes(bytes(data))
    unstamped = tmp_path / "unstamped.db"
    with closing(sqlite3.connect(ledger.as_uri() + "?mode=ro", uri=True)) as source:
        with closing(sqlite3.connect(unstamped)) as copy:
            source.backup(copy)
            copy.execute("PRAGMA journal_mode = DELETE")
    return {
        "backup-older": ("ledger", v4),
        "backup-older-history": ("history", v8),
        "backup-wrong-role": ("ledger", backups["history"]),
        "backup-wrong-role-history": ("history", backups["ledger"]),
        "backup-damaged": ("ledger", damaged),
        "backup-unstamped": ("ledger", unstamped),
        "backup-unavailable": ("ledger", tmp_path / "absent.backup"),
    }


def test_restore_refusals_leave_both_databases_byte_identical(tmp_path: Path) -> None:
    ledger, history = _pair(tmp_path / "data")
    sources = _refusal_sources(tmp_path, ledger, history)
    before = _bytes(ledger, history)
    files = _files(ledger.parent)

    for expected, (role, source) in sources.items():
        result = restore_database_from_backup(ledger, history, role, source, clock=_Clock())
        assert result.contract.state is DatabasePairState.REFUSED, expected
        assert result.contract.reason == expected.removesuffix("-history"), result.contract
        # The result says nothing changed; the guidance does not repeat it.
        assert (result.restore, result.kept) == (None, None), expected
        assert "Nothing was changed" not in result.contract.guidance, expected
        assert result.restore is None
        assert _bytes(ledger, history) == before, expected
        assert _files(ledger.parent) == files, expected
    older = restore_database_from_backup(
        ledger, history, "ledger", sources["backup-older"][1], clock=_Clock(),
    ).contract.guidance
    assert "is a NamiSync 0.1.0 ledger database" in older
    assert "the way back to NamiSync 0.1.0" in older

    # Swapped paths. For a ledger the pair rule sees History's path holding a
    # ledger first; History's own target check sees the other role.
    backups = _backup(ledger, history)
    swapped = restore_database_from_backup(
        history, ledger, "ledger", backups["ledger"], clock=_Clock(),
    )
    assert (swapped.contract.reason, swapped.restore) == ("history-wrong-role", None)
    swapped = restore_database_from_backup(
        history, ledger, "history", backups["history"], clock=_Clock(),
    )
    assert (swapped.contract.reason, swapped.restore) == ("target-wrong-role", None)
    assert _bytes(ledger, history) == before
    # Sidecars without a main.
    for suffix in ("", "-shm"):
        Path(f"{history}{suffix}").unlink(missing_ok=True)
    Path(f"{history}-wal").write_bytes(b"")
    inconsistent = restore_database_from_backup(
        ledger, history, "history", _backup_history_elsewhere(tmp_path), clock=_Clock(),
    )
    assert inconsistent.contract.reason == "target-inconsistent"
    assert Path(f"{history}-wal").read_bytes() == b"" and not history.exists()


def test_a_restore_that_cannot_be_confirmed_is_never_reported_unchanged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    ledger, history = _pair(tmp_path)
    backup = _backup(ledger, history)["ledger"]

    def unreadable(*_arguments, **_keywords):
        raise OSError("read back failed")

    monkeypatch.setattr(maintenance, "_confirm", unreadable)
    result = restore_database_from_backup(ledger, history, "ledger", backup, clock=_Clock())

    assert (result.contract.state, result.contract.reason) == (
        DatabasePairState.REFUSED, "restore-unconfirmed",
    )
    assert "could not be confirmed" in result.contract.guidance
    assert result.contract.facts == DatabaseFacts("ledger")
    assert "nothing was restored" not in result.contract.guidance.lower()
    assert result.restore is None
    assert not list(tmp_path.glob("*.restore-*"))


def _backup_history_elsewhere(tmp_path: Path) -> Path:
    other_ledger, other_history = _pair(tmp_path / "other")
    return _backup(other_ledger, other_history)["history"]


def _upgraded_v5_pair(directory: Path) -> tuple[Path, Path, Path]:
    """The saved v5 pair updated to v7, and one of its saved v5 ledger backups."""

    ledger, history = copy_v5_pair(directory, backups=True)
    saved = directory / next(name for name in V5_BACKUPS if name.startswith("ledger.db.backup-"))
    upgraded = upgrade_database_pair(ledger, history, create=True)
    assert upgraded.contract.state is DatabasePairState.READY
    return ledger, history, saved


def test_restore_sources_it_cannot_update_are_refused_and_change_nothing(
    tmp_path: Path,
) -> None:
    ledger, history, _saved = _upgraded_v5_pair(tmp_path / "data")
    # A plain copy of a live v5 ledger records no cut naming itself.
    v5_ledger = copy_v5_pair(tmp_path / "v5")[0]
    unstamped = tmp_path / "unstamped-v5.db"
    with closing(sqlite3.connect(v5_ledger.as_uri() + "?mode=ro", uri=True)) as source:
        with closing(sqlite3.connect(unstamped)) as copy:
            source.backup(copy)
            copy.execute("PRAGMA journal_mode = DELETE")
    assert _query(unstamped, "SELECT value FROM schema_metadata WHERE key = 'schema_version'") == [
        ("5",),
    ]
    released = upgrade_database_pair(
        *copy_released_pair(tmp_path / "released"), create=True,
    ).backups
    v4 = next(path for path in released if path.name.startswith("ledger"))
    v8 = next(path for path in released if path.name.startswith("history"))
    newer = tmp_path / "newer.db"
    newer.write_bytes(_backup(ledger, history)["ledger"].read_bytes())
    with closing(sqlite3.connect(newer)) as connection, connection:
        connection.execute("UPDATE schema_metadata SET value = '8' WHERE key = 'schema_version'")
    before = _bytes(ledger, history)
    files = _files(ledger.parent)

    for reason, role, source, says in (
        ("backup-unstamped", "ledger", unstamped, "does not record the backup it is"),
        ("backup-older", "ledger", v4, "is a NamiSync 0.1.0 ledger database"),
        ("backup-older", "history", v8, "is a NamiSync 0.1.0 history database"),
        ("backup-newer", "ledger", newer, "written by a newer NamiSync"),
    ):
        result = restore_database_from_backup(ledger, history, role, source, clock=_Clock())
        assert (result.contract.state, result.contract.reason) == (
            DatabasePairState.REFUSED, reason,
        ), source
        assert says in result.contract.guidance, result.contract.guidance
        # The old text claimed every older file was an update's backup.
        assert "kept by an update" not in result.contract.guidance
        assert (result.restore, result.kept) == (None, None)
        assert _bytes(ledger, history) == before, source
        assert _files(ledger.parent) == files, source


# --- restore kill trials -------------------------------------------------------


def _state(ledger: Path, old: str, backup_instance: str) -> str:
    """Name what the live ledger holds; anything else fails the trial.

    Right after a kill the dead child's -shm locks can linger briefly, so a
    read that fails for any reason other than SQLite damage is retried within
    a bound; the verdict itself stays strict.
    """

    deadline = monotonic() + WAIT_SECONDS
    while True:
        if not ledger.exists():
            return "missing"
        try:
            probe_database_file_contract(ledger, history=False)
            break
        except DatabaseDamagedError:
            return "unusable"
        except Exception:
            if monotonic() > deadline:
                raise
            sleep(0.05)
    instance = _instance(ledger)
    runs = _query(ledger, "SELECT run_token FROM runs ORDER BY 1")
    lineage = _query(ledger, "SELECT instance_id FROM ledger_lineage")
    if instance == old and len(runs) == 2 and lineage == []:
        return "old"
    if instance not in (old, backup_instance) and len(runs) == 1 and lineage == [(old,)]:
        return "new"
    pytest.fail(f"mixed ledger: {instance=} {runs=} {lineage=}")


def _stop_child(ledger: Path, history: Path, backup: Path, stage: str, nth: int = 0) -> Child:
    child = Child(_RESTORE, str(ledger), str(history), "ledger", str(backup), stage, str(nth))
    assert child.read() == "ready"
    assert child.read() == "stopped"
    return child


_IN_PLACE = {"backed-up": "old", "image-written": "old", "mid-copy": "old", "committed": "new"}


@pytest.mark.parametrize("stage", tuple(_IN_PLACE))
def test_killed_reset_has_a_whole_ledger_and_a_restorable_archive(tmp_path: Path, stage: str) -> None:
    ledger, history = _pair(tmp_path)
    old = _instance(ledger)
    rows = _query(ledger, "SELECT * FROM locations")
    child = Child(_RESTORE, str(ledger), str(history), "ledger", "", stage, "0")
    try:
        assert child.read() == "ready"
        assert child.read() == "stopped"
    finally:
        child.kill()
    checked = _eventually(lambda: check_database_pair(ledger, history))
    assert checked.checks[0].state == "ok"
    assert (_instance(ledger) == old) == (_IN_PLACE[stage] == "old")
    assert rows and _query(ledger, "SELECT * FROM locations") == (rows if _IN_PLACE[stage] == "old" else [])
    archive, = checked.files[0].archives
    recovered = restore_database_from_backup(ledger, history, "ledger", archive, clock=_Clock())
    assert recovered.restore and _query(ledger, "SELECT * FROM locations") == rows


@pytest.mark.parametrize("stage", tuple(_IN_PLACE))
def test_killed_in_place_restore_leaves_old_or_new_and_a_rerun_finishes(
    tmp_path: Path, stage: str,
) -> None:
    ledger, history = _pair(tmp_path)
    old = _instance(ledger)
    backup = _backup(ledger, history)["ledger"]
    _add_run(ledger)
    root = tmp_path / "root"
    root.mkdir()
    arguments = [
        "inventory", str(root), "--database", str(ledger), "--history-database", str(history),
    ]
    # A window opened before maintenance, its ledger and History readers admitted.
    service = NamiSyncService(ledger, history)
    try:
        assert [run.run_token for run in service.list_history(10)] == ["seeded"]
        child = _stop_child(ledger, history, backup, stage)
        try:
            before = _bytes(ledger, history)
            # New work is refused at admission while maintenance holds the claims.
            with pytest.raises(SessionAdmissionRefused, match="maintenance is in progress"):
                service.start_inventory(root_path=str(root))
            stderr = io.StringIO()
            assert main(arguments, stdout=io.StringIO(), stderr=stderr) == EXIT_REFUSED
            assert stderr.getvalue().startswith(
                "Inventory refused: Database maintenance is in progress"
            ), stderr.getvalue()
            if stage == "mid-copy":
                # Readers keep the old ledger while the copy is uncommitted.
                assert run_child(_READ_INSTANCE, str(ledger)) == old
            assert _bytes(ledger, history) == before
            assert not os.path.lexists(Path(f"{ledger}-journal"))
        finally:
            child.kill()
    finally:
        service.close()

    assert _state(ledger, old, old) == _IN_PLACE[stage]
    if stage == "mid-copy":
        assert _read_instance_eventually(ledger) == old
    temporaries = sorted(path.name for path in tmp_path.glob("ledger.db.restore-*.tmp"))
    assert len(temporaries) == (0 if stage == "backed-up" else 1)
    pre_restore = sorted(path.name for path in tmp_path.glob("ledger.db.backup-*"))
    assert len(pre_restore) == 2

    result = _eventually(lambda: restore_database_from_backup(
        ledger, history, "ledger", backup, clock=_Clock(),
    ))
    assert result.contract.state is DatabasePairState.READY, result.contract
    assert result.restore.kept_as == "backup"
    assert _state(ledger, old, old) == "new"
    assert _instance(ledger) == result.restore.instance_id
    # A crash's temporary is neither removed nor reused.
    assert sorted(path.name for path in tmp_path.glob("ledger.db.restore-*.tmp")) == temporaries
    assert main(arguments, stdout=io.StringIO(), stderr=io.StringIO()) == EXIT_SUCCESS


def _damage_with_sidecars(ledger: Path) -> dict[str, bytes]:
    connection = sqlite3.connect(ledger, isolation_level=None)
    connection.execute("PRAGMA wal_autocheckpoint = 0")
    connection.execute("UPDATE hosts SET display_name = 'after backup'")
    connection.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, True)
    connection.close()
    data = bytearray(ledger.read_bytes())
    data[100:612] = b"\xa5" * 512
    ledger.write_bytes(bytes(data))
    files = {suffix: Path(f"{ledger}{suffix}").read_bytes() for suffix in ("", "-wal", "-shm")}
    assert files["-wal"]
    return files


# rename calls: the main, -wal, -shm, then the image into place.
@pytest.mark.parametrize("nth", (1, 2, 3, 4))
def test_killed_reset_keeps_every_damaged_file_where_check_can_find_it(tmp_path: Path, nth: int) -> None:
    ledger, history = _pair(tmp_path)
    files = _damage_with_sidecars(ledger)
    child = Child(_RESTORE, str(ledger), str(history), "ledger", "", "renamed", str(nth))
    try:
        assert child.read() == "ready"
        assert child.read() == "stopped"
    finally:
        child.kill()
    checked = _eventually(lambda: check_database_pair(ledger, history))
    kept = checked.files[0].set_aside
    assert len(kept) == min(nth, 3)
    for index, suffix in enumerate(("", "-wal", "-shm"), 1):
        path = Path(f"{ledger}{suffix}") if nth < index else next(
            path for path in kept if path.name.endswith(f"Z{suffix}")
        )
        assert path.read_bytes() == files[suffix]
    if nth == 4:
        assert checked.checks[0].state == "ok" and not _query(ledger, "SELECT * FROM locations")


_SET_ASIDE = {
    "image-written": (0, "unusable", ()),
    "main-aside": (1, "missing", ("",)),
    "wal-aside": (2, "missing", ("", "-wal")),
    "sidecars-aside": (3, "missing", ("", "-wal", "-shm")),
    "published": (4, "new", ("", "-wal", "-shm")),
}


@pytest.mark.parametrize("stage", tuple(_SET_ASIDE))
def test_killed_set_aside_restore_keeps_the_damaged_set_and_a_rerun_finishes(
    tmp_path: Path, stage: str,
) -> None:
    ledger, history = _pair(tmp_path)
    old = _instance(ledger)
    backup = _backup(ledger, history)["ledger"]
    _add_run(ledger)
    damaged = _damage_with_sidecars(ledger)
    nth, expected, moved = _SET_ASIDE[stage]
    child = _stop_child(
        ledger, history, backup, "image-written" if stage == "image-written" else "renamed", nth,
    )
    child.kill()

    assert _state(ledger, old, old) == expected
    aside = sorted(tmp_path.glob("ledger.db.replaced-*Z"))
    if moved:
        stamp = next(iter({
            path.name.removeprefix("ledger.db.replaced-")[:22]
            for path in tmp_path.glob("ledger.db.replaced-*")
        }))
        kept = tmp_path / f"ledger.db.replaced-{stamp}"
        assert {
            suffix: Path(f"{kept}{suffix}").read_bytes() for suffix in moved
        } == {suffix: damaged[suffix] for suffix in moved}
    else:
        assert aside == []
    if expected != "new":
        assert {
            suffix: Path(f"{ledger}{suffix}").read_bytes()
            for suffix in ("", "-wal", "-shm") if suffix not in moved
        } == {suffix: damaged[suffix] for suffix in damaged if suffix not in moved}

    originals = []
    if 0 < nth < 3:
        refused = _eventually(lambda: restore_database_from_backup(
            ledger, history, "ledger", backup, clock=_Clock(),
        ))
        assert refused.contract.reason == "target-inconsistent"
        for suffix in reversed(moved):
            Path(f"{ledger}{suffix}").write_bytes(Path(f"{kept}{suffix}").read_bytes())
            originals.append(damaged[suffix])

    result = _eventually(lambda: restore_database_from_backup(
        ledger, history, "ledger", backup, clock=_Clock(),
    ))
    assert result.contract.state is DatabasePairState.READY, result.contract
    assert _state(ledger, old, old) == "new"
    # Every damaged file is kept together.
    kept_files = sorted(
        path.read_bytes() for path in tmp_path.glob("ledger.db.replaced-*")
    )
    assert kept_files == sorted([*damaged.values(), *originals])


@pytest.mark.parametrize("stage", ("image-written", "published"))
def test_killed_restore_into_a_missing_ledger_leaves_none_or_new(
    tmp_path: Path, stage: str,
) -> None:
    ledger, history = _pair(tmp_path)
    old = _instance(ledger)
    backup = _backup(ledger, history)["ledger"]
    _add_run(ledger)
    for suffix in ("", "-wal", "-shm"):
        Path(f"{ledger}{suffix}").unlink(missing_ok=True)
    child = _stop_child(
        ledger, history, backup, "image-written" if stage == "image-written" else "renamed", 1,
    )
    child.kill()

    assert _state(ledger, old, old) == ("missing" if stage == "image-written" else "new")
    result = _eventually(lambda: restore_database_from_backup(
        ledger, history, "ledger", backup, clock=_Clock(),
    ))
    assert result.contract.state is DatabasePairState.READY, result.contract
    assert _state(ledger, old, old) == "new"


@pytest.mark.parametrize("target", ("in-place", "set-aside"))
def test_killed_inside_the_image_step_leaves_the_live_ledger_and_a_rerun_finishes(
    tmp_path: Path, target: str,
) -> None:
    ledger, history, saved = _upgraded_v5_pair(tmp_path)
    old = _instance(ledger)
    if target == "set-aside":
        _damage_with_sidecars(ledger)
    live = _bytes(ledger)
    child = _stop_child(ledger, history, saved, "image-stepped")
    try:
        # The image's transaction is open: its rollback journal is beside it.
        assert len(list(tmp_path.glob("ledger.db.restore-*.tmp-journal"))) == 1
    finally:
        child.kill()

    after = _bytes(ledger)
    assert after["ledger.db"] == live["ledger.db"]
    # An in-place restore's pre-restore backup reads through a read-only
    # connection, which may leave an empty -wal and never changes one.
    assert after["ledger.db-wal"] in (live["ledger.db-wal"], *((b"",) if target == "in-place" else ()))
    if target == "in-place":
        assert _state_of_v7(ledger) == (old, "7")
    temporaries = sorted(path.name for path in tmp_path.glob("ledger.db.restore-*"))
    assert len(temporaries) == 2

    result = _eventually(lambda: restore_database_from_backup(
        ledger, history, "ledger", saved, clock=_Clock(),
    ))
    assert result.contract.state is DatabasePairState.READY, result.contract
    assert result.restore.updated_from == 5
    assert _state_of_v7(ledger) == (result.restore.instance_id, "7")
    assert result.restore.instance_id != old
    # A crash's temporary is neither removed nor reused.
    assert sorted(path.name for path in tmp_path.glob("ledger.db.restore-*")) == temporaries


def _state_of_v7(ledger: Path) -> tuple[str, str]:
    return (
        _instance(ledger),
        _query(ledger, "SELECT value FROM schema_metadata WHERE key = 'schema_version'")[0][0],
    )


# --- beside a desktop ----------------------------------------------------------


def test_in_place_restore_runs_beside_an_idle_desktop_that_then_reads_the_new_ledger(
    tmp_path: Path,
) -> None:
    ledger, history = _pair(tmp_path)
    old = _instance(ledger)
    backup = _backup(ledger, history)["ledger"]
    _add_run(ledger)
    desktop = Child(_DESKTOP, str(ledger), str(history))
    try:
        assert desktop.read() == f"held {old}"
        result = restore_database_from_backup(ledger, history, "ledger", backup, clock=_Clock())
        assert result.contract.state is DatabasePairState.READY, result.contract
        assert result.restore.kept_as == "backup"
        assert desktop.process.stdin is not None
        desktop.process.stdin.write("read\n")
        desktop.process.stdin.flush()
        # The same owner validates the same main file, and its idle
        # repository now reads the new instance.
        assert desktop.read() == f"instance {result.restore.instance_id}"
    finally:
        desktop.kill()
    assert _state(ledger, old, old) == "new"


def test_set_aside_restore_refuses_while_a_desktop_pins_the_damaged_ledger(
    tmp_path: Path,
) -> None:
    ledger, history = _pair(tmp_path)
    backup = _backup(ledger, history)["ledger"]
    _damage_with_sidecars(ledger)
    files = _files(tmp_path)
    pin = Child(_HOLD, "pin", str(ledger), str(history))
    try:
        assert pin.read() == "held"
        result = restore_database_from_backup(ledger, history, "ledger", backup, clock=_Clock())
        assert (result.contract.state, result.contract.reason) == (
            DatabasePairState.REFUSED, "database-in-use",
        )
        assert result.restore is None
        assert _files(tmp_path) == files
    finally:
        pin.kill()
    result = _eventually(lambda: restore_database_from_backup(
        ledger, history, "ledger", backup, clock=_Clock(),
    ))
    assert result.restore.kept_as == "replaced"


# --- lineage -------------------------------------------------------------------


def _membership(ledger: Path, history: Path) -> dict[str, str]:
    with closing(LocalWorkflowRuntime(ledger, history)) as runtime:
        return {run.run_token: run.ledger_membership for run in runtime.list_history(50)}


def test_runs_of_both_ancestors_stay_current_through_two_restores(tmp_path: Path) -> None:
    ledger, history = _pair(tmp_path)
    a = _instance(ledger)
    t1 = datetime(2026, 11, 25, 9, 0, tzinfo=UTC)
    t3 = datetime(2026, 11, 25, 11, 0, tzinfo=UTC)
    seed_history_run(history, "a-before", ledger_instance_id=a,
                     created_at=t1 - timedelta(hours=1), started_at=t1 - timedelta(hours=1))
    backup_a = _backup(ledger, history, clock=_Clock(t1))["ledger"]
    seed_history_run(history, "a-after", ledger_instance_id=a,
                     created_at=t1 + timedelta(minutes=5), started_at=t1 + timedelta(minutes=5))

    first = restore_database_from_backup(ledger, history, "ledger", backup_a, clock=_Clock(
        t1 + timedelta(minutes=30),
    ))
    b = first.restore.instance_id
    seed_history_run(history, "b-before", ledger_instance_id=b,
                     created_at=t3 - timedelta(minutes=10), started_at=t3 - timedelta(minutes=10))
    backup_b = _backup(ledger, history, clock=_Clock(t3))["ledger"]
    seed_history_run(history, "b-after", ledger_instance_id=b,
                     created_at=t3 + timedelta(minutes=5), started_at=t3 + timedelta(minutes=5))

    second = restore_database_from_backup(ledger, history, "ledger", backup_b, clock=_Clock(
        t3 + timedelta(minutes=30),
    ))
    c = second.restore.instance_id
    assert len({a, b, c}) == 3
    assert (second.restore.restored_instance_id, second.restore.cut_at) == (b, t3)
    assert _query(ledger, "SELECT instance_id, at FROM ledger_lineage ORDER BY id") == [
        (a, "2026-11-25T09:00:00.000000Z"), (b, "2026-11-25T11:00:00.000000Z"),
    ]
    assert _membership(ledger, history) == {
        "seeded": "current",
        "a-before": "current",
        "a-after": "earlier",
        "b-before": "current",
        "b-after": "earlier",
    }


# --- the pair rule for a ledger restore ------------------------------------------


def _released_runs(history: Path) -> set[str]:
    return {row[0] for row in _query(history, "SELECT run_token FROM history_runs")}


def test_a_healthy_v0_1_0_pair_is_updated_before_its_ledger_is_restored(tmp_path: Path) -> None:
    # Advice, not protection: replacing a readable 0.1.0 ledger with a
    # current backup is almost certainly a mistake.
    ledger, history = copy_released_pair(tmp_path / "data")
    other_backup = _backup(*_pair(tmp_path / "other"))["ledger"]
    files = _files(ledger.parent)

    refused = restore_database_from_backup(
        ledger, history, "ledger", other_backup, clock=_Clock(),
    )

    assert (refused.contract.state, refused.contract.reason) == (
        DatabasePairState.REFUSED, "pair-older",
    )
    assert refused.contract.facts == DatabaseFacts("ledger", peer=PeerState.OLDER, restoring=True)
    assert "Nothing was changed" not in refused.contract.guidance
    assert (refused.restore, refused.kept) == (None, None)
    assert _files(ledger.parent) == files

    # Updating the pair first stamps the 0.1.0 runs with the migrated ledger;
    # after the restore they belong to an earlier ledger.
    assert upgrade_database_pair(ledger, history, create=True).contract.state is DatabasePairState.READY
    released = _released_runs(history)
    restored = restore_database_from_backup(
        ledger, history, "ledger", other_backup, clock=_Clock(),
    )
    assert restored.contract.state is DatabasePairState.READY, restored.contract
    assert restored.restore.kept_as == "backup"
    membership = _membership(ledger, history)
    assert set(membership) == released and len(released) == 15
    assert set(membership.values()) == {"earlier"}


def test_a_healthy_v5_ledger_beside_a_current_history_is_updated_before_it_is_restored(
    tmp_path: Path,
) -> None:
    # The advisory pair-older widened (M2-B21): History is current, only the
    # ledger needs updating, and the guidance says so.
    ledger, history = copy_v5_with_current_history(tmp_path / "data", backups=True)
    saved = ledger.parent / next(
        name for name in V5_BACKUPS if name.startswith("ledger.db.backup-")
    )
    other_backup = _backup(*_pair(tmp_path / "other"))["ledger"]
    assert [check.state for check in check_database_pair(ledger, history).checks] == [
        DatabaseCheckState.OLDER, DatabaseCheckState.OK,
    ]
    files = _files(ledger.parent)

    for source in (other_backup, saved):
        refused = restore_database_from_backup(ledger, history, "ledger", source, clock=_Clock())
        assert (refused.contract.state, refused.contract.reason) == (
            DatabasePairState.REFUSED, "pair-older",
        ), refused.contract
        guidance = refused.contract.guidance
        assert guidance.startswith("The ledger was written by an earlier NamiSync"), guidance
        assert "History" not in guidance
        assert refused.contract.facts == DatabaseFacts("ledger", restoring=True)
        assert (refused.restore, refused.kept) == (None, None)
        assert _files(ledger.parent) == files

    assert upgrade_database_pair(ledger, history, create=True).contract.state is (
        DatabasePairState.READY
    )
    restored = restore_database_from_backup(ledger, history, "ledger", saved, clock=_Clock())
    assert restored.contract.state is DatabasePairState.READY, restored.contract
    assert (restored.restore.kept_as, restored.restore.updated_from) == ("backup", 5)


def test_a_restore_beside_a_current_history_runs_no_extra_integrity_pass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Review of O3: the widened rule ran a full check of the ledger whenever
    # History was ok, beside restore's own check of its target.
    ledger, history = _pair(tmp_path)
    backup = _backup(ledger, history)["ledger"]
    problems = maintenance._problems
    passes: list[int] = []

    def counted(connection):
        passes.append(1)
        return problems(connection)

    monkeypatch.setattr(maintenance, "_problems", counted)
    result = restore_database_from_backup(ledger, history, "ledger", backup, clock=_Clock())

    assert result.contract.state is DatabasePairState.READY, result.contract
    # History's check for the pair rule, then restore's check of its target.
    assert len(passes) == 2


@pytest.mark.parametrize("ledger_shape", ("damaged", "missing"))
def test_an_unusable_ledger_is_restored_beside_an_older_history(
    tmp_path: Path, ledger_shape: str,
) -> None:
    ledger, history = copy_released_pair(tmp_path / "data")
    other_backup = _backup(*_pair(tmp_path / "other"))["ledger"]
    # v0.1.0 keeps its committed pages in the -wal, so damage reaches the main
    # only without it.
    for suffix in ("-wal", "-shm") if ledger_shape == "damaged" else ("", "-wal", "-shm"):
        Path(f"{ledger}{suffix}").unlink(missing_ok=True)
    if ledger_shape == "damaged":
        data = bytearray(ledger.read_bytes())
        data[100:612] = b"\xa5" * 512
        ledger.write_bytes(bytes(data))

    restored = restore_database_from_backup(
        ledger, history, "ledger", other_backup, clock=_Clock(),
    )

    assert restored.restore is not None, restored.contract
    assert restored.restore.kept_as == ("replaced" if ledger_shape == "damaged" else None)
    assert (restored.contract.state, restored.contract.reason) == (
        DatabasePairState.MIGRATION_REQUIRED, "history-older",
    )
    assert "At least one database of this pair" in restored.contract.guidance


def test_with_both_roles_damaged_the_ledger_can_be_restored_first(tmp_path: Path) -> None:
    ledger, history = _pair(tmp_path / "data")
    backups = _backup(ledger, history)
    for main in (ledger, history):
        data = bytearray(main.read_bytes())
        data[100:612] = b"\xa5" * 512
        main.write_bytes(bytes(data))

    first = restore_database_from_backup(ledger, history, "ledger", backups["ledger"], clock=_Clock())
    assert first.restore is not None and first.restore.kept_as == "replaced", first.contract
    assert (first.contract.state, first.contract.reason) == (
        DatabasePairState.REFUSED, "database-damaged",
    )
    second = restore_database_from_backup(
        ledger, history, "history", backups["history"], clock=_Clock(),
    )
    assert second.restore is not None and second.restore.kept_as == "replaced", second.contract
    assert second.contract.state is DatabasePairState.READY, second.contract
    checked = check_database_pair(ledger, history)
    assert [check.state for check in checked.checks] == [DatabaseCheckState.OK] * 2


def _history_beside(history: Path, shape: str, tmp_path: Path) -> None:
    if shape == "newer":
        with closing(sqlite3.connect(history)) as connection, connection:
            connection.execute(
                f"UPDATE schema_metadata SET value = '{HISTORY_SCHEMA_VERSION + 1}' WHERE key = 'schema_version'"
            )
    elif shape == "wrong-role":
        other_ledger = _pair(tmp_path / "wrong")[0]
        for suffix in ("", "-wal", "-shm"):
            Path(f"{history}{suffix}").unlink(missing_ok=True)
        with closing(sqlite3.connect(other_ledger.as_uri() + "?mode=ro", uri=True)) as source:
            with closing(sqlite3.connect(history)) as copy:
                source.backup(copy)
    elif shape == "damaged":
        data = bytearray(history.read_bytes())
        data[100:612] = b"\xa5" * 512
        history.write_bytes(bytes(data))
    elif shape == "sidecars-only":
        for suffix in ("", "-shm"):
            Path(f"{history}{suffix}").unlink(missing_ok=True)
        Path(f"{history}-wal").write_bytes(b"")
    elif shape == "missing":
        for suffix in ("", "-wal", "-shm"):
            Path(f"{history}{suffix}").unlink(missing_ok=True)


@pytest.mark.parametrize(("shape", "reason"), [
    ("newer", "history-newer"),
    ("wrong-role", "history-wrong-role"),
    ("damaged", None),
    ("sidecars-only", None),
    ("missing", None),
])
def test_a_ledger_restore_is_refused_only_beside_a_newer_or_misplaced_history(
    tmp_path: Path, shape: str, reason: str | None,
) -> None:
    ledger, history = _pair(tmp_path / "data")
    backup = _backup(ledger, history)["ledger"]
    _history_beside(history, shape, tmp_path)
    files = _files(ledger.parent)

    result = restore_database_from_backup(ledger, history, "ledger", backup, clock=_Clock())

    if reason is None:
        assert result.restore is not None and result.restore.kept_as == "backup"
        if shape == "missing":
            # The restored ledger stands alone until the pair is completed.
            assert (result.contract.state, result.contract.reason) == (
                DatabasePairState.INCOMPLETE, "history-missing",
            )
            completion = upgrade_database_pair(ledger, history, create=True)
            assert completion.contract.state is DatabasePairState.READY
            assert [database.role for database in completion.created] == ["history"]
        return
    assert (result.contract.reason, result.restore, result.kept) == (reason, None, None)
    assert "Nothing was changed" not in result.contract.guidance
    assert _files(ledger.parent) == files


def test_history_is_restored_beside_a_v0_1_0_ledger_and_joins_nothing(tmp_path: Path) -> None:
    # A restored History is already stamped; the ledger's later update issues
    # a new instance that none of its runs carry.
    ledger, history = copy_released_pair(tmp_path / "data")
    other_backup = _backup(*_pair(tmp_path / "other"))["history"]

    result = restore_database_from_backup(
        ledger, history, "history", other_backup, clock=_Clock(),
    )

    assert result.restore is not None and result.restore.kept_as == "replaced"
    assert (result.contract.state, result.contract.reason) == (
        DatabasePairState.MIGRATION_REQUIRED, "ledger-older",
    )
    assert upgrade_database_pair(ledger, history, create=True).contract.state is DatabasePairState.READY
    assert _membership(ledger, history) == {"seeded": "earlier"}


def test_history_restored_where_the_ledger_is_missing_gains_a_new_ledger(
    tmp_path: Path,
) -> None:
    ledger, history = _pair(tmp_path / "data")
    backup = _backup(ledger, history)["history"]
    for suffix in ("", "-wal", "-shm"):
        Path(f"{ledger}{suffix}").unlink(missing_ok=True)

    result = restore_database_from_backup(ledger, history, "history", backup, clock=_Clock())

    assert result.restore is not None and result.restore.kept_as == "backup"
    assert (result.contract.state, result.contract.reason) == (
        DatabasePairState.INCOMPLETE, "ledger-missing",
    )
    completion = upgrade_database_pair(ledger, history, create=True)
    assert completion.contract.state is DatabasePairState.READY
    assert [database.role for database in completion.created] == ["ledger"]
    assert _query(ledger, "SELECT kind, instance_id FROM ledger_lineage") == [
        ("replaced-missing", None),
    ]
    assert _membership(ledger, history) == {"seeded": "earlier"}


# --- failures after the point of no return ---------------------------------------


@pytest.mark.parametrize("at", ("first-step", "final-step"))
def test_an_in_place_copy_failure_is_unconfirmed_never_unchanged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, at: str,
) -> None:
    ledger, history = _pair(tmp_path)
    old = _instance(ledger)
    backup = _backup(ledger, history)["ledger"]
    _add_run(ledger)
    monkeypatch.setattr(maintenance, "_COPY_PAGES", 1)

    def failing(status: int, remaining: int, total: int) -> None:
        # The final step's callback runs after its commit.
        if (remaining == 0) == (at == "final-step"):
            raise RuntimeError("copy step failed")

    monkeypatch.setattr(maintenance, "_copy_progress", failing)
    result = restore_database_from_backup(ledger, history, "ledger", backup, clock=_Clock())

    assert (result.contract.state, result.contract.reason) == (
        DatabasePairState.REFUSED, "restore-unconfirmed",
    )
    assert "could not be confirmed" in result.contract.guidance
    assert "nothing was restored" not in result.contract.guidance.lower()
    assert result.kept is not None and result.kept.exists()
    assert str(result.kept) not in result.contract.guidance
    assert _state(ledger, old, old) == ("new" if at == "final-step" else "old")


@pytest.mark.parametrize("failure,rollback", [
    ("", None), ("-wal", None), ("-shm", None), ("-shm", "-wal"), ("-shm", ""),
])
def test_a_set_aside_failure_keeps_every_file_and_only_failed_rollback_is_unconfirmed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str, rollback: str | None,
) -> None:
    ledger, history = _pair(tmp_path)
    backup = _backup(ledger, history)["ledger"]
    damaged = _damage_with_sidecars(ledger)
    kept = ledger.with_name("ledger.db.replaced-20261125T090000000000Z")
    rename = os.rename
    moved = []

    def refused(source, destination) -> None:
        if source == Path(f"{ledger}{failure}") or (
            rollback is not None and source == Path(f"{kept}{rollback}")
        ):
            raise OSError(32, "The process cannot access the file")
        rename(source, destination)
        moved.append(destination)

    monkeypatch.setattr(os, "rename", refused)
    result = restore_database_from_backup(
        ledger, history, "ledger", backup, clock=_Clock(_T1),
    )
    assert not list(tmp_path.glob("*.restore-*"))
    if rollback is None:
        assert result.contract.reason == "restore-failed" and result.kept is None
        assert (moved[-1] == ledger if failure else not moved)
    else:
        assert result.contract.reason == "restore-unconfirmed" and result.kept == kept
        assert result.contract.facts == DatabaseFacts("ledger", cause=DatabaseCause.SET_ASIDE_INCOMPLETE)
    for suffix, data in damaged.items():
        aside = rollback is not None and suffix in ("", rollback)
        actual = Path(f"{kept if aside else ledger}{suffix}")
        assert actual.read_bytes() == data
        assert not Path(f"{ledger if aside else kept}{suffix}").exists()
        if rollback is not None:
            assert str(actual) in result.contract.guidance


def test_a_handle_opened_while_the_image_is_prepared_refuses_with_nothing_moved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    import _winapi

    ledger, history = _pair(tmp_path)
    backup = _backup(ledger, history)["ledger"]
    _damage_with_sidecars(ledger)
    files = _files(tmp_path)
    prepare = maintenance._prepare_image
    handles: list[int] = []

    def prepare_then_open(*arguments, **keywords) -> None:
        prepare(*arguments, **keywords)
        # As a desktop starting now would pin the main: no delete sharing.
        handles.append(_winapi.CreateFile(
            str(ledger), _winapi.GENERIC_READ, 0x1 | 0x2, 0, _winapi.OPEN_EXISTING, 0, 0,
        ))

    monkeypatch.setattr(maintenance, "_prepare_image", prepare_then_open)
    try:
        result = restore_database_from_backup(
            ledger, history, "ledger", backup, clock=_Clock(),
        )
    finally:
        for handle in handles:
            _winapi.CloseHandle(handle)

    assert handles, "the stop point was not reached"
    assert (result.contract.reason, result.restore) == ("database-in-use", None)
    assert _files(tmp_path) == files
    assert not list(tmp_path.glob("ledger.db.replaced-*"))


@pytest.mark.parametrize("already_writing", (False, True))
def test_a_lock_holder_aborts_the_in_place_copy_without_waiting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, already_writing: bool,
) -> None:
    ledger, history = _pair(tmp_path)
    old = _instance(ledger)
    backup = _backup(ledger, history)["ledger"]
    _add_run(ledger)
    prepare = maintenance._prepare_image
    writers: list[sqlite3.Connection] = []
    locked: dict[str, bytes | None] = {}

    def lock() -> None:
        writer = sqlite3.connect(ledger, isolation_level=None, check_same_thread=False)
        writer.execute("BEGIN IMMEDIATE")
        writers.append(writer)
        locked.update(_bytes(ledger))

    def prepare_then_lock(*arguments, **keywords) -> None:
        prepare(*arguments, **keywords)
        lock()

    if already_writing:
        lock()
    else:
        monkeypatch.setattr(maintenance, "_prepare_image", prepare_then_lock)
    outcome: list = []
    worker = Thread(target=lambda: outcome.append(restore_database_from_backup(
        ledger, history, "ledger", backup, clock=_Clock(),
    )), daemon=True)
    worker.start()
    worker.join(10.0)
    waited = worker.is_alive()
    for writer in writers:
        writer.rollback()
    worker.join(WAIT_SECONDS)
    for writer in writers:
        writer.close()

    assert not waited, "the in-place copy waited for another writer's lock"
    (result,) = outcome
    assert (result.contract.reason, result.restore) == ("database-in-use", None)
    assert result.kept is not None and result.kept.exists()
    assert str(result.kept) not in result.contract.guidance
    # The main is untouched and the aborted copy left no frames; the lock
    # holder's empty -wal goes when it closes.
    after = _bytes(ledger)
    assert after["ledger.db"] == locked["ledger.db"]
    assert after["ledger.db-wal"] in (locked["ledger.db-wal"], None)
    assert locked["ledger.db-wal"] in (None, b"")
    assert _state(ledger, old, old) == "old"


# --- rename publication never replaces a file --------------------------------------


def test_restore_into_a_missing_slot_never_replaces_a_file_that_appeared(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    ledger, history = _pair(tmp_path)
    backup = _backup(ledger, history)["ledger"]
    for suffix in ("", "-wal", "-shm"):
        Path(f"{ledger}{suffix}").unlink(missing_ok=True)
    prepare = maintenance._prepare_image

    def prepare_then_occupy(*arguments, **keywords) -> None:
        prepare(*arguments, **keywords)
        ledger.write_bytes(b"appeared meanwhile")

    monkeypatch.setattr(maintenance, "_prepare_image", prepare_then_occupy)
    result = restore_database_from_backup(ledger, history, "ledger", backup, clock=_Clock())

    assert (result.contract.reason, result.restore) == ("restore-failed", None)
    assert ledger.read_bytes() == b"appeared meanwhile"
    assert not list(tmp_path.glob("*.restore-*"))


def test_set_aside_never_replaces_a_file_at_a_replaced_name(tmp_path: Path) -> None:
    ledger, history = _pair(tmp_path)
    backup = _backup(ledger, history)["ledger"]
    damaged = _damage_with_sidecars(ledger)
    occupied = Path(f"{ledger}.replaced-20261125T090000000000Z-wal")
    occupied.write_bytes(b"someone else's")

    result = restore_database_from_backup(
        ledger, history, "ledger", backup, clock=_Clock(_T1),
    )

    assert (result.contract.reason, result.restore) == ("restore-failed", None)
    assert occupied.read_bytes() == b"someone else's"
    assert {
        suffix: Path(f"{ledger}{suffix}").read_bytes() for suffix in damaged
    } == damaged


def test_the_image_never_replaces_a_file_that_took_the_main_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    ledger, history = _pair(tmp_path)
    backup = _backup(ledger, history)["ledger"]
    damaged = _damage_with_sidecars(ledger)
    set_aside = maintenance._set_aside

    def set_aside_then_occupy(path, replaced, moved) -> None:
        set_aside(path, replaced, moved)
        path.write_bytes(b"appeared meanwhile")

    monkeypatch.setattr(maintenance, "_set_aside", set_aside_then_occupy)
    result = restore_database_from_backup(
        ledger, history, "ledger", backup, clock=_Clock(_T1),
    )

    assert result.contract.reason == "restore-unconfirmed"
    assert ledger.read_bytes() == b"appeared meanwhile"
    kept = ledger.with_name("ledger.db.replaced-20261125T090000000000Z")
    assert {
        suffix: Path(f"{kept}{suffix}").read_bytes() for suffix in damaged
    } == damaged


# --- a History kill trial ----------------------------------------------------------


def test_killed_history_restore_mid_copy_leaves_the_old_history(tmp_path: Path) -> None:
    ledger, history = _pair(tmp_path)
    backup = _backup(ledger, history)["history"]
    seed_history_run(history, "later", ledger_instance_id=_instance(ledger),
                     created_at=NOW, started_at=NOW)
    child = Child(_RESTORE, str(ledger), str(history), "history", str(backup), "mid-copy", "0")
    try:
        assert child.read() == "ready"
        assert child.read() == "stopped"
    finally:
        child.kill()

    assert _query(history, "SELECT run_token FROM history_runs ORDER BY 1") == [
        ("later",), ("seeded",),
    ]
    result = _eventually(lambda: restore_database_from_backup(
        ledger, history, "history", backup, clock=_Clock(),
    ))
    assert result.contract.state is DatabasePairState.READY, result.contract
    assert _query(history, "SELECT run_token FROM history_runs") == [("seeded",)]


# --- leftovers listed beside running work --------------------------------------


def test_listing_reports_main_and_wal_independently_without_opening_a_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    ledger, history = tmp_path / "l.db", tmp_path / "h.db"
    wal = tmp_path / "l.db-wal"
    ledger.write_bytes(b"main")
    wal.write_bytes(b"wal")
    (tmp_path / "h.db-wal").touch()
    backup = tmp_path / "l.db.backup-20261219T010203456789Z"
    backup.write_bytes(b"backup")
    monkeypatch.setattr(sqlite3, "connect", lambda *a, **kw: pytest.fail("opened a database"))
    modified = ledger.stat().st_mtime_ns
    first, second = list_pair_leftovers(ledger, history)
    assert first.current == maintenance.CurrentDatabaseFiles(4, modified, 3)
    assert second.current == maintenance.CurrentDatabaseFiles("missing", None, 0)
    assert not history.exists()

    wal.unlink()
    (tmp_path / "h.db-wal").unlink()
    (tmp_path / "h.db-wal").mkdir()
    lstat = Path.lstat

    def deny_main(path):
        if path == ledger:
            raise PermissionError("unavailable")
        return lstat(path)

    monkeypatch.setattr(Path, "lstat", deny_main)
    first, second = list_pair_leftovers(ledger, history)
    assert first.current == maintenance.CurrentDatabaseFiles("unavailable", None, "missing")
    assert first.files.maintenance_backups[0].path == backup
    assert second.current == maintenance.CurrentDatabaseFiles("missing", None, "unavailable")


def _temporaries(ledger: Path, history: Path) -> list[tuple[str, list[str]]]:
    return [
        (listing.state, [entry.kind for entry in listing.files.temporaries] if listing.files else [])
        for listing in list_pair_leftovers(ledger, history)
    ]


@pytest.mark.parametrize(("stage", "kind"), (("backed-up", None), ("image-written", "restore")))
def test_a_temporary_is_listed_only_once_its_writer_is_gone(
    tmp_path: Path, stage: str, kind: str | None,
) -> None:
    """Under shared claims: a live restore's image is never offered as a
    leftover, and is listed once the process that could finish it is dead."""

    ledger, history = _pair(tmp_path)
    backup = _backup(ledger, history)["ledger"]
    abandoned = tmp_path / "ledger.db.create-0123456789abcdef.tmp"
    abandoned.write_bytes(b"old")
    [selected] = list_pair_leftovers(ledger, history)[0].files.temporaries
    child = Child(_RESTORE, str(ledger), str(history), "ledger", str(backup), stage, "0")
    try:
        assert child.read() == "ready"
        assert child.read() == "stopped"
        written = [path.name for path in tmp_path.glob("ledger.db.restore-*.tmp")]
        assert len(written) == (0 if kind is None else 1)
        assert _temporaries(ledger, history) == [("maintenance-active", []), ("maintenance-active", [])]
        assert delete_listed_file(ledger, history, "ledger", selected.deletion) == "database-in-use"
        assert abandoned.read_bytes() == b"old"
    finally:
        child.kill()

    deadline = monotonic() + WAIT_SECONDS
    while (listed := _temporaries(ledger, history))[0][0] != "listed" and monotonic() < deadline:
        sleep(0.05)  # a killed holder's claim may outlive it briefly
    assert listed == [("listed", ["create"] if kind is None else ["create", kind]), ("listed", [])]
    assert delete_listed_file(ledger, history, "ledger", selected.deletion) == "done"
    assert _temporaries(ledger, history) == [("listed", [] if kind is None else [kind]), ("listed", [])]


def test_check_has_no_files_entry_for_a_folder_it_could_not_list(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An empty entry would say that nothing is there; the checks still stand."""

    import namisync.workflows.database_maintenance as maintenance

    ledger, history = _pair(tmp_path)
    find = maintenance.find_database_leftovers

    def denied(main, **kwargs):
        if not kwargs["history"]:
            raise PermissionError(13, "Access is denied", str(main))
        return find(main, **kwargs)

    monkeypatch.setattr(maintenance, "find_database_leftovers", denied)
    result = check_database_pair(ledger, history)
    assert result.contract.state is DatabasePairState.READY
    assert [check.role for check in result.checks] == ["ledger", "history"]
    assert [entry.role for entry in result.files] == ["history"]


def test_listing_leftovers_refuses_no_task_and_creates_no_folder(tmp_path: Path) -> None:
    ledger, history = _pair(tmp_path)
    holder = Child(_HOLD, "recorder", str(ledger), str(history))
    try:
        assert holder.read() == "held"  # a running sync's recorder, in another process
        assert _temporaries(ledger, history) == [("listed", []), ("listed", [])]
    finally:
        holder.kill()
    absent = tmp_path / "absent"
    assert [listing.state for listing in list_pair_leftovers(absent / "l.db", absent / "h.db")] == [
        "unavailable", "unavailable"]
    assert not absent.exists()
