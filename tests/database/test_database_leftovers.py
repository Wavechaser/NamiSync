"""The files NamiSync's own operations leave beside a database, found by name alone."""

from __future__ import annotations

from datetime import datetime, timezone
import os
from pathlib import Path
import subprocess

import pytest

from namisync.db.claims import acquire_database_claim
from namisync.db.maintenance import (
    DatabaseLeftovers,
    DatabaseTemporary,
    MigrationBackup,
    find_database_leftovers,
)


pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows file sharing and claims")

_HEX = "0123456789abcdef"


def _junction(link: Path, target: Path) -> None:
    environment = dict(os.environ, NAMISYNC_TEST_LINK=str(link), NAMISYNC_TEST_TARGET=str(target))
    completed = subprocess.run(
        [
            "powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
            "New-Item -ItemType Junction -Path $env:NAMISYNC_TEST_LINK "
            "-Target $env:NAMISYNC_TEST_TARGET -ErrorAction Stop | Out-Null",
        ],
        capture_output=True, text=True, env=environment,
    )
    assert completed.returncode == 0, completed.stderr


def _list(
    main: Path, other: Path, *, history: bool = False, exclusive: bool = True,
) -> DatabaseLeftovers:
    with acquire_database_claim(main, exclusive=exclusive) as claim:
        return find_database_leftovers(main, history=history, claim=claim, other=other)


def test_only_namisync_temporaries_and_update_backups_of_this_database_are_listed(
    tmp_path: Path,
) -> None:
    main, other = tmp_path / "ledger.db", tmp_path / "history.db"
    main.write_bytes(b"main")
    listed = {
        f"ledger.db.backup-{_HEX}.tmp": 1,
        f"ledger.db.create-{_HEX}.tmp": 2,
        f"ledger.db.restore-{_HEX}.tmp": 3,
        f"ledger.db.migration-{_HEX}.tmp": 4,
        # SQLite's journal of a copy killed mid-write belongs with it.
        f"ledger.db.migration-{_HEX}.tmp-journal": 5,
        "ledger.db.backup-v4-20261125T010203456789Z": 6,
        "ledger.db.backup-v5-20261219T235959000001Z": 7,
    }
    ignored = (
        "ledger.db.migration-0123456789abcde.tmp",      # 15 hex digits
        "ledger.db.migration-0123456789abcdef0.tmp",    # 17
        "ledger.db.migration-0123456789ABCDEG.tmp",     # not hex
        "ledger.db.migration-FEDCBA9876543210.tmp",     # uppercase
        "ledger.db.copy-0123456789abcdef.tmp",          # another kind
        "ledger.db.migration-0123456789abcdef.tmp.bak",  # another suffix
        "ledger.db.migration-0123456789abcdef.temp",
        "ledger.db.migration-0123456789abcdef",
        "ledger.db.migration-0123456789abcdef.tmp-old",
        "ledger.db.backup-20261219T010203456789Z",      # namisync backup's own
        "ledger.db.backup-v-20261219T010203456789Z",    # no version
        "ledger.db.backup-vx-20261219T010203456789Z",
        "ledger.db.backup-v05-20261219T010203456789Z",
        "ledger.db.backup-v5-20261319T010203456789Z",   # month 13
        "ledger.db.backup-v5-20261219T01020345678Z",    # short stamp
        "ledger.db.backup-v5-20261219T010203456789",    # no Z
        "ledger.db.backup-v5-20261219T010203456789Z.old",
        "ledger.db.backup-v5-20261219T010203456789Z-wal",
        f"history.db.migration-{_HEX}.tmp",              # the other database's
        "history.db.backup-v8-20261125T010203456789Z",
        f"ledger.db2.migration-{_HEX}.tmp",
        f"xledger.db.migration-{_HEX}.tmp",
    )
    for name, size in listed.items():
        (tmp_path / name).write_bytes(b"x" * size)
    for name in ignored:
        (tmp_path / name).write_bytes(b"x")
    (tmp_path / f"ledger.db.restore-{'1' * 16}.tmp").mkdir()
    (tmp_path / "ledger.db.backup-v5-20261219T010203456789Z.dir").mkdir()
    target = tmp_path / "elsewhere"
    target.mkdir()
    _junction(tmp_path / f"ledger.db.create-{'2' * 16}.tmp", target)
    _junction(tmp_path / "ledger.db.backup-v5-20261220T010203456789Z", target)
    before = {path.name: path.stat().st_mtime_ns for path in tmp_path.iterdir()}
    before["ledger.db.claim"] = None

    found = _list(main, other)

    assert found == DatabaseLeftovers(
        "ledger",
        (
            DatabaseTemporary(tmp_path / f"ledger.db.backup-{_HEX}.tmp", "backup", 1),
            DatabaseTemporary(tmp_path / f"ledger.db.create-{_HEX}.tmp", "create", 2),
            DatabaseTemporary(tmp_path / f"ledger.db.migration-{_HEX}.tmp", "migration", 4),
            DatabaseTemporary(
                tmp_path / f"ledger.db.migration-{_HEX}.tmp-journal", "migration", 5,
            ),
            DatabaseTemporary(tmp_path / f"ledger.db.restore-{_HEX}.tmp", "restore", 3),
        ),
        (
            MigrationBackup(
                tmp_path / "ledger.db.backup-v4-20261125T010203456789Z", "ledger", 4,
                datetime(2026, 11, 25, 1, 2, 3, 456789, tzinfo=timezone.utc), 6,
            ),
            MigrationBackup(
                tmp_path / "ledger.db.backup-v5-20261219T235959000001Z", "ledger", 5,
                datetime(2026, 12, 19, 23, 59, 59, 1, tzinfo=timezone.utc), 7,
            ),
        ),
    )
    # Never opened or changed.
    after = {path.name: path.stat().st_mtime_ns for path in tmp_path.iterdir()}
    assert {**after, "ledger.db.claim": None} == before


def test_a_file_link_named_like_a_temporary_is_never_listed(tmp_path: Path) -> None:
    main, other = tmp_path / "ledger.db", tmp_path / "history.db"
    main.write_bytes(b"main")
    target = tmp_path / "target.bin"
    target.write_bytes(b"x" * 100)
    try:
        os.symlink(target, tmp_path / f"ledger.db.migration-{_HEX}.tmp")
    except OSError:
        pytest.skip("creating a file symbolic link needs a privilege this account lacks")
    assert _list(main, other) == DatabaseLeftovers("ledger")


def test_the_other_database_named_like_one_of_this_ones_files_is_never_listed(
    tmp_path: Path,
) -> None:
    main = tmp_path / "ledger.db"
    main.write_bytes(b"main")
    other = tmp_path / "ledger.db.backup-v5-20261219T010203456789Z"
    for suffix in ("", "-wal"):
        Path(f"{other}{suffix}").write_bytes(b"history")
    temporary = tmp_path / f"ledger.db.create-{_HEX}.tmp"
    for suffix in ("", "-wal"):
        Path(f"{temporary}{suffix}").write_bytes(b"history")

    named_like_a_backup = _list(main, other)
    assert named_like_a_backup.migration_backups == ()
    assert [entry.path for entry in named_like_a_backup.temporaries] == [
        temporary, Path(f"{temporary}-wal"),
    ]
    named_like_a_temporary = _list(main, temporary)
    assert named_like_a_temporary.temporaries == ()
    assert [entry.path for entry in named_like_a_temporary.migration_backups] == [other]


def test_names_spelled_in_another_case_are_this_databases_files(tmp_path: Path) -> None:
    # Windows names are case-insensitive: a writer given --database LEDGER.DB
    # names its files after that spelling, beside the same ledger.db.
    main, other = tmp_path / "ledger.db", tmp_path / "history.db"
    main.write_bytes(b"main")
    temporary = tmp_path / f"LEDGER.DB.migration-{_HEX}.tmp"
    temporary.write_bytes(b"xx")
    backup = tmp_path / "Ledger.Db.backup-v5-20261219T010203456789Z"
    backup.write_bytes(b"xxx")

    found = _list(main, other)

    assert found.temporaries == (DatabaseTemporary(temporary, "migration", 2),)
    assert [(entry.path, entry.size) for entry in found.migration_backups] == [(backup, 3)]


def test_a_history_lists_its_own_files_with_its_role(tmp_path: Path) -> None:
    main, other = tmp_path / "history.db", tmp_path / "ledger.db"
    main.write_bytes(b"main")
    (tmp_path / "history.db.backup-v8-20261125T010203456789Z").write_bytes(b"h")
    (tmp_path / "ledger.db.backup-v4-20261125T010203456789Z").write_bytes(b"l")

    found = _list(main, other, history=True)

    assert [(backup.role, backup.version) for backup in found.migration_backups] == [
        ("history", 8),
    ]


def test_a_shared_claim_lists_what_an_exclusive_one_does(tmp_path: Path) -> None:
    main, other = tmp_path / "ledger.db", tmp_path / "history.db"
    main.write_bytes(b"main")
    temporary = tmp_path / f"ledger.db.migration-{_HEX}.tmp"
    temporary.write_bytes(b"xx")

    # Ordinary work holds the same shared claim beside it.
    with acquire_database_claim(main, exclusive=False):
        found = _list(main, other, exclusive=False)

    assert found.temporaries == (DatabaseTemporary(temporary, "migration", 2),)
    assert found == _list(main, other)


def test_a_folder_that_cannot_be_listed_is_not_an_empty_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    main, other = tmp_path / "ledger.db", tmp_path / "history.db"
    main.write_bytes(b"main")

    def denied(path):
        raise PermissionError(13, "Access is denied", str(path))

    monkeypatch.setattr(os, "scandir", denied)
    with pytest.raises(PermissionError):
        _list(main, other)


def test_listing_requires_this_databases_held_claim(tmp_path: Path) -> None:
    main, other = tmp_path / "ledger.db", tmp_path / "history.db"
    main.write_bytes(b"main")
    released = acquire_database_claim(main, exclusive=False)
    released.release()
    with acquire_database_claim(other, exclusive=True) as others:
        for claim in (released, others):
            with pytest.raises(ValueError, match="held claim"):
                find_database_leftovers(main, history=False, claim=claim, other=other)
