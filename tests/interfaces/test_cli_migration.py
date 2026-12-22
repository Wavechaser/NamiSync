"""CLI admission of a released v0.1.0 pair: migrate up front, or refuse with direction."""

from __future__ import annotations

from contextlib import closing
import io
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys

import pytest

import namisync.interfaces.cli as cli_module
from namisync.db.claims import acquire_database_claim
from namisync.db.contracts import probe_database_file_contract
from namisync.db.migration import migrate_database
from namisync.db.schema import (
    LEDGER_V6_INDEXES,
    DatabaseMigrationRequired,
    initialize_history,
    initialize_ledger,
)
from namisync.interfaces.cli import EXIT_FAILED, EXIT_REFUSED, EXIT_SUCCESS, main

from _child_process import WAIT_SECONDS
from _db_fixtures import damage_table_pages
from _released_fixture import carried_rows, copy_released_pair
from _v5_fixture import V5_BACKUPS, copy_v5_with_current_history


pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows file sharing and claims")


def _files(directory: Path) -> dict[str, bytes]:
    return {
        path.name: path.read_bytes() for path in directory.iterdir()
        if path.is_file() and not path.name.endswith(".claim")
    }


def _stamps(ledger: Path, history: Path) -> tuple[str, set[str | None]]:
    with closing(sqlite3.connect(ledger.as_uri() + "?mode=ro", uri=True)) as connection:
        instance_id = connection.execute(
            "SELECT value FROM schema_metadata WHERE key = 'instance_id'"
        ).fetchone()[0]
    with closing(sqlite3.connect(history.as_uri() + "?mode=ro", uri=True)) as connection:
        stamps = {row[0] for row in connection.execute("SELECT ledger_instance_id FROM history_runs")}
    return instance_id, stamps


def test_mutating_command_migrates_a_released_pair_up_front_then_proceeds(
    tmp_path: Path,
) -> None:
    root = tmp_path / "root"
    root.mkdir()
    (root / "a.txt").write_text("a", encoding="utf-8")
    ledger, history = copy_released_pair(tmp_path / "data")
    old_runs = carried_rows(history, tmp_path / "old", history=True)["history_runs"]
    stdout, stderr = io.StringIO(), io.StringIO()

    result = main(
        ["inventory", str(root), "--database", str(ledger), "--history-database", str(history)],
        stdout=stdout, stderr=stderr,
    )

    assert result == EXIT_SUCCESS, stderr.getvalue()
    notices = [line for line in stdout.getvalue().splitlines() if line.startswith("Updated")]
    backups = sorted(ledger.parent.glob("*.backup-*"))
    assert [path.name[:20] for path in backups] == ["history.db.backup-v8", "ledger.db.backup-v4-"]
    assert notices == [
        "Updated the ledger (v4) and history (v8) databases written by an earlier version of NamiSync; "
        f"backups kept at: {ledger.parent / backups[1].name}, {ledger.parent / backups[0].name}"
    ]
    instance_id, stamps = _stamps(ledger, history)
    # The released runs and the new inventory run all carry the ledger instance.
    assert stamps == {instance_id}
    assert len(carried_rows(history, tmp_path / "new", history=True)["history_runs"]) == (
        len(old_runs) + 1
    )

    stdout = io.StringIO()
    assert main(
        ["inventory", str(root), "--database", str(ledger), "--history-database", str(history)],
        stdout=stdout, stderr=io.StringIO(),
    ) == EXIT_SUCCESS
    assert "Updated" not in stdout.getvalue()
    assert len(list(ledger.parent.glob("*.backup-*"))) == 2


def _step_back_to_v5(ledger: Path) -> None:
    """Make a ledger this version wrote what ledger v5 held: v6 only added two indexes."""

    with closing(sqlite3.connect(ledger)) as connection:
        with connection:
            for statement in LEDGER_V6_INDEXES:
                connection.execute(f"DROP INDEX {statement.split()[2]}")
            connection.execute("UPDATE schema_metadata SET value = '5' WHERE key = 'schema_version'")


def test_a_commit_token_reviewed_at_v5_still_matches_after_the_upgrade(
    tmp_path: Path,
) -> None:
    source, target = tmp_path / "source", tmp_path / "target"
    source.mkdir()
    target.mkdir()
    (source / "a.txt").write_text("alpha", encoding="utf-8")
    data = tmp_path / "data"
    data.mkdir()
    ledger, history = data / "ledger.db", data / "history.db"
    databases = ["--database", str(ledger), "--history-database", str(history)]
    assert main(
        ["inventory", str(source), *databases], stdout=io.StringIO(), stderr=io.StringIO(),
    ) == EXIT_SUCCESS
    stdout = io.StringIO()
    assert main(
        ["sync", str(source), str(target), "--plan-only", *databases],
        stdout=stdout, stderr=io.StringIO(),
    ) == EXIT_SUCCESS
    (token,) = [
        line.removeprefix("Commit token: ") for line in stdout.getvalue().splitlines()
        if line.startswith("Commit token: ")
    ]
    instance_id, _ = _stamps(ledger, history)
    _step_back_to_v5(ledger)
    with pytest.raises(DatabaseMigrationRequired):
        probe_database_file_contract(ledger, history=False)
    stdout, stderr = io.StringIO(), io.StringIO()

    result = main(
        ["sync", str(source), str(target), "--commit", token, *databases],
        stdin=io.StringIO(), stdout=stdout, stderr=stderr,
    )

    assert result == EXIT_SUCCESS, (stdout.getvalue(), stderr.getvalue())
    (backup,) = data.glob("*.backup-*")
    assert re.fullmatch(r"ledger\.db\.backup-v5-\d{8}T\d{12}Z", backup.name)
    lines = stdout.getvalue().splitlines()
    assert (
        "Updated the ledger (v5) database written by an earlier version of NamiSync; "
        f"backup kept at: {backup}"
    ) in lines
    assert any(line.startswith("Commit token matches this plan and selection") for line in lines)
    assert (target / "a.txt").read_text(encoding="utf-8") == "alpha"
    assert _stamps(ledger, history)[0] == instance_id


def test_fresh_pair_runs_record_the_ledger_instance(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    ledger, history = tmp_path / "ledger.db", tmp_path / "history.db"
    for command in ("inventory", "baseline"):
        assert main(
            [command, str(root), "--database", str(ledger), "--history-database", str(history)],
            stdout=io.StringIO(), stderr=io.StringIO(),
        ) == EXIT_SUCCESS
    instance_id, stamps = _stamps(ledger, history)
    assert re.fullmatch("[0-9a-f]{32}", instance_id) and stamps == {instance_id}


def test_history_command_refuses_a_released_history_without_migrating(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    ledger, history = copy_released_pair(tmp_path / "data")
    monkeypatch.setattr(cli_module, "default_database_paths", lambda: (ledger, history))
    before = _files(ledger.parent)
    stdout, stderr = io.StringIO(), io.StringIO()

    result = main(["history", "--history-database", str(history)], stdout=stdout, stderr=stderr)

    assert result == EXIT_REFUSED
    assert stdout.getvalue() == ""
    assert stderr.getvalue().startswith("History admission refused: The history database")
    assert "Start NamiSync, or run a sync or inventory command, once" in stderr.getvalue()
    assert "delete" not in stderr.getvalue().lower()
    assert _files(ledger.parent) == before
    assert not list(ledger.parent.glob("*.backup-*"))


def test_mutating_command_refuses_a_newer_database_without_reset_guidance(
    tmp_path: Path,
) -> None:
    root = tmp_path / "root"
    root.mkdir()
    ledger = initialize_ledger(tmp_path / "ledger.db")
    history = initialize_history(tmp_path / "history.db")
    with closing(sqlite3.connect(ledger)) as connection:
        with connection:
            connection.execute("UPDATE schema_metadata SET value = '7' WHERE key = 'schema_version'")
    before = _files(tmp_path)
    stderr = io.StringIO()

    result = main(
        ["inventory", str(root), "--database", str(ledger), "--history-database", str(history)],
        stdout=io.StringIO(), stderr=stderr,
    )

    assert result == EXIT_REFUSED
    assert "Database pair refused: ledger-newer." in stderr.getvalue()
    assert "written by a newer NamiSync (schema version 7)" in stderr.getvalue()
    assert not re.search(r"delete|archive|reset", stderr.getvalue(), re.IGNORECASE)
    assert _files(tmp_path) == before


def test_a_ledger_v5_reader_calls_a_stepped_v6_ledger_newer_and_changes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """What NamiSync before M2-B21 (ledger v5) says of a ledger the v6 step wrote.

    The older reader is this one with its current ledger version set back to
    5 in every loaded module that binds it. That reader decides from the
    ``role`` and ``schema_version`` rows alone, before anything v6 added, and
    its branch is unchanged since `eb422342`: run once from that commit's
    source against a stepped ledger, it printed these same states, reasons
    and exits and changed no database file (M2-B21 O4).
    """

    root = tmp_path / "root"
    root.mkdir()
    ledger, history = copy_v5_with_current_history(tmp_path / "data")
    with acquire_database_claim(ledger, exclusive=True) as claim:
        migrate_database(ledger, history=False, claim=claim)
    before = _files(ledger.parent)
    for module in [module for name, module in sys.modules.items() if name.startswith("namisync.")]:
        if getattr(module, "LEDGER_SCHEMA_VERSION", None) == 6:
            monkeypatch.setattr(module, "LEDGER_SCHEMA_VERSION", 5)
    selected = ["--database", str(ledger), "--history-database", str(history)]
    checked, refused = io.StringIO(), io.StringIO()

    assert main(["check", *selected], stdout=checked, stderr=io.StringIO()) == EXIT_FAILED
    assert main(["inventory", str(root), *selected], stdout=io.StringIO(), stderr=refused) == (
        EXIT_REFUSED
    )

    assert checked.getvalue().startswith(
        "ledger: newer\n  - The ledger database was written by a newer NamiSync "
        "(schema version 6)."
    )
    assert "\nhistory: ok\n" in checked.getvalue()
    assert refused.getvalue().startswith(
        "Database pair refused: ledger-newer.\nThe ledger database was written by a "
        "newer NamiSync (schema version 6). Open it with that NamiSync version; "
        "this version cannot use it and leaves it unchanged."
    )
    assert _files(ledger.parent) == before


@pytest.mark.parametrize("role", ("ledger", "history"))
@pytest.mark.parametrize("damage_offset", (0, 100), ids=("not-a-database", "corrupt-catalog"))
def test_damaged_released_role_preserves_the_pair_without_reset_guidance(
    tmp_path: Path, role: str, damage_offset: int,
) -> None:
    root = tmp_path / "root"
    root.mkdir()
    ledger, history = copy_released_pair(tmp_path / "data")
    selected = history if role == "history" else ledger
    # Consolidate the selected released role before damaging its header or
    # catalog page, so a WAL page cannot mask the damaged main-file byte.
    with closing(sqlite3.connect(selected)) as connection:
        connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    data = bytearray(selected.read_bytes())
    data[damage_offset] = 0
    selected.write_bytes(data)
    before = _files(ledger.parent)
    stdout, stderr = io.StringIO(), io.StringIO()

    result = main(
        ["inventory", str(root), "--database", str(ledger), "--history-database", str(history)],
        stdout=stdout, stderr=stderr,
    )

    assert result == EXIT_REFUSED
    assert f"The {role} database is corrupt or is not a SQLite database" in stderr.getvalue()
    assert "Keep both database files and all of their sidecars for inspection" in stderr.getvalue()
    # The way forward is conditional on a backup made by this version, which a
    # released database cannot have, so it is never stated as available.
    assert "Run namisync check to see which database is affected" in stderr.getvalue()
    assert (
        f"With a backup made by namisync backup, namisync restore {role} <backup file> "
        "replaces it and keeps the damaged files beside it"
    ) in stderr.getvalue()
    assert not re.search(r"delete|archive|reset", stderr.getvalue(), re.IGNORECASE)
    assert "Updated" not in stdout.getvalue()
    assert _files(ledger.parent) == before
    assert not list(ledger.parent.glob("*.backup-*"))
    assert not list(ledger.parent.glob("namisync-db-contract-*"))


def test_mutating_command_reports_a_refused_migration_and_changes_nothing(
    tmp_path: Path,
) -> None:
    root = tmp_path / "root"
    root.mkdir()
    ledger, history = copy_released_pair(tmp_path / "data")
    before = _files(ledger.parent)
    stdout, stderr = io.StringIO(), io.StringIO()

    with acquire_database_claim(history, exclusive=False):
        result = main(
            ["inventory", str(root), "--database", str(ledger), "--history-database", str(history)],
            stdout=stdout, stderr=stderr,
        )

    assert result == EXIT_REFUSED
    assert "Updated" not in stdout.getvalue()
    assert "Database pair refused: database-in-use." in stderr.getvalue()
    assert "is in use by NamiSync work" in stderr.getvalue()
    assert "delete" not in stderr.getvalue().lower()
    assert _files(ledger.parent) == before


def _refused_inputs(tmp_path: Path, data: Path) -> dict[str, list[str]]:
    source, target = tmp_path / "source", tmp_path / "target"
    for folder in (source / "inner", target):
        folder.mkdir(parents=True)
    return {
        "inventory-relative-root": ["inventory", "relative-root"],
        "inventory-missing-root": ["inventory", str(tmp_path / "absent")],
        "inventory-root-holds-databases": ["inventory", str(data)],
        "inventory-unsafe-path": ["inventory", str(target), "--path", "..\\x"],
        "verify-unsafe-path": ["verify", str(target), "--path", "a/../b"],
        "baseline-root-holds-databases": ["baseline", str(data.parent)],
        "sync-relative-source": ["sync", "relative-source", str(target)],
        "sync-nested-roots": ["sync", str(source), str(source / "inner")],
        "sync-source-holds-databases": ["sync", str(data), str(target)],
        "sync-target-holds-databases": ["sync", str(source), str(data.parent)],
    }


@pytest.mark.parametrize("case", (
    "inventory-relative-root", "inventory-missing-root",
    "inventory-root-holds-databases", "baseline-root-holds-databases",
    "inventory-unsafe-path", "verify-unsafe-path",
    "sync-relative-source", "sync-nested-roots",
    "sync-source-holds-databases", "sync-target-holds-databases",
))
def test_refused_roots_or_placement_leave_a_released_pair_unmigrated(
    tmp_path: Path, case: str,
) -> None:
    # The pair sits in its own folder under a parent that can be a managed root.
    data = tmp_path / "managed" / "data"
    ledger, history = copy_released_pair(data)
    arguments = _refused_inputs(tmp_path, data)[case]
    before = _files(data)
    stdout, stderr = io.StringIO(), io.StringIO()

    result = main(
        [*arguments, "--database", str(ledger), "--history-database", str(history)],
        stdin=io.StringIO(""), stdout=stdout, stderr=stderr,
    )

    assert result != EXIT_SUCCESS
    assert "Updated" not in stdout.getvalue()
    assert _files(data) == before
    assert not list(data.glob("*.backup-*")) and not list(data.glob("*.tmp*"))
    assert not list(data.glob("*.claim"))


def test_failed_placement_check_never_leads_to_an_unannounced_migration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A transient failure in the pre-check lets ordinary admission run, and
    # that admission must not migrate where no notice can be printed.
    root = tmp_path / "root"
    root.mkdir()
    ledger, history = copy_released_pair(tmp_path / "data")
    before = _files(ledger.parent)
    arguments = [
        "inventory", str(root), "--database", str(ledger), "--history-database", str(history),
    ]
    monkeypatch.setattr(
        cli_module.NamiSyncService, "database_placement_admitted", lambda *_, **__: False,
    )
    stdout, stderr = io.StringIO(), io.StringIO()

    assert main(arguments, stdout=stdout, stderr=stderr) != EXIT_SUCCESS
    assert "Updated" not in stdout.getvalue()
    assert "run a sync or inventory command, once to update it" in stderr.getvalue()
    assert _files(ledger.parent) == before

    monkeypatch.undo()
    stdout = io.StringIO()
    assert main(arguments, stdout=stdout, stderr=io.StringIO()) == EXIT_SUCCESS
    assert "Updated the ledger (v4) and history (v8) databases" in stdout.getvalue()


def test_notice_names_only_the_database_that_migrated(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    data = tmp_path / "data"
    ledger = initialize_ledger(data / "ledger.db")
    history = copy_released_pair(tmp_path / "released")[1]
    for suffix in ("", "-wal", "-shm"):
        Path(f"{data / 'history.db'}{suffix}").write_bytes(Path(f"{history}{suffix}").read_bytes())
    history = data / "history.db"
    stdout = io.StringIO()

    assert main(
        ["inventory", str(root), "--database", str(ledger), "--history-database", str(history)],
        stdout=stdout, stderr=io.StringIO(),
    ) == EXIT_SUCCESS

    backup = next(data.glob("history.db.backup-v8-*"))
    assert [line for line in stdout.getvalue().splitlines() if line.startswith("Updated")] == [
        f"Updated the history (v8) database written by an earlier version of NamiSync; backup kept at: {backup}"
    ]
    assert not list(data.glob("ledger.db.backup-*"))


@pytest.mark.parametrize("released", (True, False), ids=("released", "current"))
def test_swapped_database_paths_are_refused_as_swapped_and_change_nothing(
    tmp_path: Path, released: bool,
) -> None:
    root = tmp_path / "root"
    root.mkdir()
    if released:
        ledger, history = copy_released_pair(tmp_path / "data")
    else:
        ledger = initialize_ledger(tmp_path / "data" / "ledger.db")
        history = initialize_history(tmp_path / "data" / "history.db")
    before = _files(ledger.parent)
    stdout, stderr = io.StringIO(), io.StringIO()

    result = main(
        ["inventory", str(root), "--database", str(history), "--history-database", str(ledger)],
        stdout=stdout, stderr=stderr,
    )

    assert result == EXIT_REFUSED
    assert "Database pair refused: ledger-wrong-role." in stderr.getvalue()
    assert "look swapped" in stderr.getvalue()
    assert not re.search(r"newer|delete|archive|reset", stderr.getvalue(), re.IGNORECASE)
    assert "Updated" not in stdout.getvalue()
    assert _files(ledger.parent) == before

def _isolated_process(tmp_path: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    """The real entry point with its own LOCALAPPDATA and a scratch working folder."""

    cwd = tmp_path / "cwd"
    cwd.mkdir(exist_ok=True)
    environment = dict(os.environ, LOCALAPPDATA=str(tmp_path / "localappdata"))
    return subprocess.run(
        [sys.executable, "-m", "namisync", *arguments],
        cwd=cwd, env=environment, capture_output=True, text=True, timeout=WAIT_SECONDS * 3,
    )


@pytest.mark.parametrize("version", ("v4", "v5"))
def test_a_damaged_older_ledger_is_refused_as_damaged_and_restore_recovers_it(
    tmp_path: Path, version: str,
) -> None:
    # B21 closure: SQLite's corrupt error under the update's claims was
    # "migration-unavailable" with access advice, retried forever; it is now
    # the damaged direction check gives, which leads to restore.
    root = tmp_path / "root"
    root.mkdir()
    (root / "a.txt").write_text("a", encoding="utf-8")
    if version == "v4":
        ledger, history = copy_released_pair(tmp_path / "data")
    else:
        ledger, history = copy_v5_with_current_history(tmp_path / "data", backups=True)
    damage_table_pages(ledger)
    with pytest.raises(DatabaseMigrationRequired):
        probe_database_file_contract(ledger, history=False)
    flags = ["--database", str(ledger), "--history-database", str(history)]
    main_before = ledger.read_bytes()

    refused = _isolated_process(tmp_path, "inventory", str(root), *flags)

    assert (refused.returncode, refused.stdout) == (EXIT_REFUSED, "")
    lines = refused.stderr.splitlines()
    assert lines[:2] == [
        "Database pair refused: database-damaged.",
        f"The ledger database {ledger} is damaged (DatabaseError: database disk image "
        "is malformed), so NamiSync could not update it and left it unchanged. "
        "Close every NamiSync process. Keep both database files and all of their sidecars "
        "for inspection. Run namisync check to see which database is affected."
        # No backup made by namisync backup can exist for a 0.1.0 ledger.
        + (" With a backup made by namisync backup, namisync restore ledger <backup file> "
           "replaces it and keeps the damaged files beside it." if version != "v4" else ""),
    ]
    assert "could not be safely read" not in refused.stderr
    assert ledger.read_bytes() == main_before
    assert not list(ledger.parent.glob("*.backup-v*"))
    assert not list(ledger.parent.glob("*.tmp*"))

    # Followed literally: check names the damaged ledger ...
    checked = _isolated_process(tmp_path, "check", *flags)
    assert checked.returncode == EXIT_FAILED
    meaning = (
        "  This database is damaged or cannot be read as it stands (details above). "
        "Keep its files and their -wal and -shm sidecars."
    )
    if version != "v4":
        meaning += (
            " With a backup made by namisync backup, namisync restore ledger "
            "<backup file> replaces it and keeps the damaged files beside it."
        )
    # As the update's refusal: no restore is offered for a 0.1.0 ledger.
    assert checked.stdout.splitlines()[:3] == [
        "ledger: damaged", "  - DatabaseError: database disk image is malformed", meaning,
    ]
    if version == "v4":
        return  # restore takes no 0.1.0 backup, and none of a later version exists
    # ... and restore from a backup made by namisync backup replaces it.
    saved = ledger.parent / next(
        name for name in V5_BACKUPS if name.startswith("ledger.db.backup-")
    )
    restored = _isolated_process(tmp_path, "restore", "ledger", str(saved), *flags)
    assert restored.returncode == EXIT_SUCCESS, restored.stderr
    assert list(ledger.parent.glob("ledger.db.replaced-*"))
    again = _isolated_process(tmp_path, "check", *flags)
    states = [line for line in again.stdout.splitlines() if not line.startswith(
        "  Set aside by a restore or reset, unverified: ")]
    assert (again.returncode, states) == (EXIT_SUCCESS, ["ledger: ok", "history: ok"])
    assert _isolated_process(tmp_path, "inventory", str(root), *flags).returncode == EXIT_SUCCESS


@pytest.mark.parametrize("version", ("v4", "v5"))
def test_an_older_ledger_with_dangling_references_is_refused_and_check_says_why(
    tmp_path: Path, version: str,
) -> None:
    root = tmp_path / "root"
    root.mkdir()
    if version == "v4":
        ledger, history = copy_released_pair(tmp_path / "data")
    else:
        ledger, history = copy_v5_with_current_history(tmp_path / "data")
    with closing(sqlite3.connect(ledger)) as connection:
        with connection:
            (row,) = connection.execute("SELECT min(id) FROM operations").fetchone()
            connection.execute("UPDATE operations SET run_id = 999 WHERE id = ?", (row,))
    flags = ["--database", str(ledger), "--history-database", str(history)]
    stdout, stderr = io.StringIO(), io.StringIO()

    assert main(["inventory", str(root), *flags], stdout=stdout, stderr=stderr) == EXIT_REFUSED
    assert stderr.getvalue().splitlines()[0] == "Database pair refused: database-damaged."
    assert "(foreign key violations)" in stderr.getvalue()
    assert ("namisync restore" in stderr.getvalue()) is (version != "v4")
    assert not list(ledger.parent.glob("*.backup-v*"))

    stdout = io.StringIO()
    assert main(["check", *flags], stdout=stdout, stderr=io.StringIO()) == EXIT_FAILED
    meaning = (
        "  Written by an earlier version of NamiSync, but some rows refer to rows that "
        "are not there (listed above), so NamiSync cannot update it."
    )
    # As the update's refusal: no restore is offered for a 0.1.0 ledger.
    meaning += (
        " Keep its files and their -wal and -shm sidecars." if version == "v4" else
        " With a backup made by namisync backup, namisync restore ledger <backup file> "
        "replaces it and keeps these files beside it."
    )
    assert stdout.getvalue().splitlines()[:3] == [
        "ledger: older",
        f"  - foreign key violation: operations row {row} references runs",
        meaning,
    ]
