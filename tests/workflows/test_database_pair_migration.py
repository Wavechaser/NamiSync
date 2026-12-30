"""Pair migration of the released v0.1.0 and saved v5 fixtures: data kept, kills, refusals.

Every pair is a copy of ``tests/assets/v0_1_0/`` or ``tests/assets/v5_pair/``. Concurrency and death use
real child processes that run the real migration and are killed from the
parent once their own script reports the stage it stopped at.
"""

from __future__ import annotations

from contextlib import closing
from dataclasses import replace
from datetime import timedelta
import os
from pathlib import Path
import re
import shutil
import sqlite3
from time import monotonic, sleep

import pytest

import namisync.db.history as history_module
import namisync.db.migration as migration
import namisync.db.schema as schema_module
from namisync.core.planning import OperationKind, selection_digest
from namisync.core.recording import SyncRunCommand
from namisync.db.contracts import DatabaseConnectionOwner, probe_database_file_contract
from namisync.db.history import HistoryRepository
from namisync.db.recorder import LedgerRecorder
from namisync.db.schema import (
    HISTORY_SCHEMA_VERSION,
    HISTORY_FORMATS,
    LEDGER_FORMATS,
    LEDGER_SCHEMA_VERSION,
    RELEASED_HISTORY_SCHEMA_VERSION,
    DatabaseMigrationRequired,
    initialize_history,
    initialize_ledger,
)
from namisync.db.writer import TokenConflictError
from namisync.core.formats import FORMAT_VERSIONS
import namisync.workflows.database_pair as database_pair
from namisync.workflows.database_pair import (
    DatabaseFacts,
    PeerState,
    DatabasePairContract,
    DatabasePairRefusedError,
    DatabasePairState,
    upgrade_database_pair,
    ensure_database_pair,
    validate_database_pair,
)
from namisync.workflows.runtime import LocalWorkflowRuntime

from _child_process import WAIT_SECONDS, Child
from _db_fixtures import NOW, FakeClock, attestation, file_stat, operation, plan, setup_recorder
from _db_fixtures import database_main_and_wal_bytes as _bytes
from _released_fixture import (
    carried_rows,
    copy_released_pair,
    copy_released_role,
    released_columns,
)
from _v5_fixture import V5_BACKUPS, copy_v5_pair, v5_rows


pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows file sharing and claims")

_BACKUP = re.compile(r"(ledger|history)\.db\.backup-v(4|8)-\d{8}T\d{12}Z")
_INSTANCE = re.compile("[0-9a-f]{32}")
_ROLES = (("ledger", False), ("history", True))
_INTERRUPTED = r"""
import os, sys, time
import namisync.db.migration as migration
import namisync.workflows.database_pair as pair

ledger, history, stage, role = sys.argv[1:5]
if sys.argv[5:] == ["spill"]:
    # A one-page cache spills the step's uncommitted pages into the WAL, so
    # a kill leaves uncommitted frames there for the next opener to discard.
    open_exclusive = migration._open_exclusive

    def spilling(path):
        connection = open_exclusive(path)
        connection.execute("PRAGMA cache_size = 1")
        return connection

    migration._open_exclusive = spilling


def hang():
    print("stopped", flush=True)
    time.sleep(120)


def stop(module, name, nth, *, after):
    original = getattr(module, name)
    calls = [0]

    def wrapped(*args, **kwargs):
        calls[0] += 1
        if not after and calls[0] == nth:
            hang()
        result = original(*args, **kwargs)
        if after and calls[0] == nth:
            hang()
        return result

    setattr(module, name, wrapped)


once = 1 if role == "ledger" else 2
if stage == "backup-written":
    stop(os, "rename", once, after=False)
elif stage == "backup-published":
    stop(migration, "_publish_backup", once, after=True)
elif stage == "renamed":
    stop(migration, "_rename_aside", once, after=True)
elif stage == "created":
    stop(migration, "_create_tables", once, after=True)
elif stage == "mid-copy":
    stop(migration, "_copy_table", 2 if role == "ledger" else 12, after=True)
elif stage == "imported":
    # Inside the chain: the 0.1.0 import has run, the v6 step not yet.
    stop(migration, "_kept_state", 1, after=False)
elif stage == "stepped":
    # Inside the chain: the v6 step has run, its post-conditions not yet.
    stop(migration, "_require_kept", 1, after=False)
elif stage == "copied":
    stop(migration, "_verify", once, after=False)
elif stage == "committed":
    stop(migration, "_commit", once, after=True)
elif stage == "between":
    stop(pair, "migrate_database", 2, after=False)
print("ready", flush=True)
result = pair.upgrade_database_pair(ledger, history, create=True)
print("finished " + result.contract.state, flush=True)
"""
_HOLD = r"""
import sqlite3, sys
from pathlib import Path
kind, target = sys.argv[1:3]
if kind in ("shared-claim", "exclusive-claim"):
    from namisync.db.claims import acquire_database_claim
    held = acquire_database_claim(target, exclusive=kind == "exclusive-claim")
elif kind == "sqlite-reader":
    held = sqlite3.connect(target)
    held.execute("SELECT count(*) FROM schema_metadata").fetchall()
else:
    from namisync.interfaces.web.paths import WindowsPathLeaseNative
    held = WindowsPathLeaseNative().open(Path(target), directory=False)
print("held", flush=True)
sys.stdin.read()
"""


def _entries(directory: Path) -> dict[str, bytes]:
    return {path.name: path.read_bytes() for path in directory.iterdir()}


def _classify(main: Path, *, history: bool) -> str:
    try:
        probe_database_file_contract(main, history=history)
    except DatabaseMigrationRequired:
        return "older"
    return "current"


def _rows(ledger: Path, history: Path, scratch: Path) -> dict[str, dict[str, list[tuple]]]:
    return {
        role: carried_rows(main, scratch / role, history=is_history)
        for (role, is_history), main in zip(_ROLES, (ledger, history))
    }


def _runtime_contract(ledger: Path, history: Path):
    with closing(LocalWorkflowRuntime(ledger, history)) as runtime:
        return runtime.validate_database_contracts()


def _metadata(main: Path) -> dict[str, str]:
    with closing(sqlite3.connect(main.as_uri() + "?mode=ro", uri=True)) as connection:
        return dict(connection.execute("SELECT key, value FROM schema_metadata"))


def _migrate_eventually(ledger: Path, history: Path):
    # A killed holder's locks and handles may outlive it briefly on Windows.
    deadline = monotonic() + WAIT_SECONDS
    while True:
        result = upgrade_database_pair(ledger, history, create=True)
        if result.contract.reason != "database-in-use" or monotonic() > deadline:
            return result
        sleep(0.05)


def _assert_migrated(ledger: Path, history: Path, *, stamped: bool = True) -> str:
    assert _classify(ledger, history=False) == "current"
    assert _classify(history, history=True) == "current"
    ledger_metadata = _metadata(ledger)
    instance_id = ledger_metadata.pop("instance_id")
    assert _INSTANCE.fullmatch(instance_id)
    assert ledger_metadata == {
        "role": "ledger", "schema_version": str(LEDGER_SCHEMA_VERSION),
        **{f"format.{name}": str(FORMAT_VERSIONS[name]) for name in LEDGER_FORMATS},
    }
    assert _metadata(history) == {
        "role": "history", "schema_version": str(HISTORY_SCHEMA_VERSION),
        **{f"format.{name}": str(FORMAT_VERSIONS[name]) for name in HISTORY_FORMATS},
    }
    with closing(sqlite3.connect(history.as_uri() + "?mode=ro", uri=True)) as connection:
        stamps = {row[0] for row in connection.execute("SELECT ledger_instance_id FROM history_runs")}
    assert stamps == ({instance_id} if stamped else {None})
    return instance_id


def test_released_pair_migrates_with_every_row_and_id_kept(tmp_path: Path) -> None:
    ledger, history = copy_released_pair(tmp_path / "data")
    old = _rows(ledger, history, tmp_path / "old")

    result = upgrade_database_pair(ledger, history, create=True)

    assert result.contract.state is DatabasePairState.READY
    assert sorted(path.parent for path in result.backups) == [ledger.parent] * 2
    assert sorted(_BACKUP.fullmatch(path.name).group(1) for path in result.backups) == [
        "history", "ledger",
    ]
    assert _rows(ledger, history, tmp_path / "new") == old
    # The committed WAL was folded into the main file; v0.1.0's stale -shm
    # stays for SQLite to reinitialize at the next ordinary open.
    assert not Path(f"{ledger}-wal").exists() and not Path(f"{history}-wal").exists()
    assert Path(f"{ledger}-shm").exists() and Path(f"{history}-shm").exists()
    instance_id = _assert_migrated(ledger, history)
    with closing(sqlite3.connect(ledger.as_uri() + "?mode=ro&immutable=1", uri=True)) as connection:
        assert dict(connection.execute("SELECT name, seq FROM sqlite_sequence")) == {
            table: max(row[0] for row in old["ledger"][table])
            for table in ("locations", "mappings", "inventory")
        }

    with closing(LocalWorkflowRuntime(ledger, history)) as runtime:
        assert runtime.validate_database_contracts().state is DatabasePairState.READY
        assert len(runtime.list_history(50)) == len(old["history"]["history_runs"])
        with runtime._ledger_read() as repository:
            assert repository.ledger_instance_id() == instance_id
            # Each carried row pairs a value with its type: index 2 is location_id.
            location_id = old["ledger"]["inventory"][0][2]
            assert len(repository.get_inventory(location_id)) == sum(
                1 for row in old["ledger"]["inventory"] if row[2] == location_id
            )

    before = _entries(ledger.parent)
    again = upgrade_database_pair(ledger, history, create=True)
    assert (again.contract.state, again.backups) == (DatabasePairState.READY, ())
    assert _entries(ledger.parent) == before

    highest = max(row[0] for row in old["ledger"]["locations"])
    with closing(sqlite3.connect(ledger, isolation_level=None)) as connection:
        connection.execute("PRAGMA foreign_keys = OFF")
        connection.execute("DELETE FROM locations WHERE id = ?", (highest,))
        replacement = connection.execute(
            "INSERT INTO locations(volume_id, volume_relative_path, "
            "volume_relative_path_key, created_at, last_seen_at) "
            "SELECT volume_id, 'new', 'NEW', created_at, last_seen_at FROM locations "
            "LIMIT 1 RETURNING id"
        ).fetchone()[0]
    assert replacement > highest


def test_migrated_history_pages_and_every_stored_hash_still_verifies(tmp_path: Path) -> None:
    ledger, history = copy_released_pair(tmp_path / "data")
    assert upgrade_database_pair(ledger, history, create=True).contract.state is DatabasePairState.READY

    with HistoryRepository(history) as repository:
        summaries = repository.list_summaries(50)
        assert len(summaries) == 15
        for summary in summaries:
            assert repository.get_summary(summary.run_token).run_token == summary.run_token
            items, after, held = 0, 0, {}
            while True:
                page = repository.get_item_page(summary.run_token, after_order=after, **held)
                held = dict(
                    through_order=page.through_order, removed_item_count=page.removed_item_count,
                )
                items += len(page.items)
                if not page.has_more:
                    break
                after = page.next_after_order
            assert items == summary.item_count
            after = 0
            while True:
                event_page = repository.get_event_page(summary.run_token, after_seq=after)
                if not event_page.has_more:
                    break
                after = event_page.next_after_seq

    with closing(sqlite3.connect(history.as_uri() + "?mode=ro&immutable=1", uri=True)) as connection:
        connection.row_factory = sqlite3.Row
        runs = connection.execute("SELECT * FROM history_runs ORDER BY id").fetchall()
        assert len(runs) == 15
        for run in runs:
            history_module._validate_context_snapshot(run)
            history_module._validate_prefix_snapshot(run)
            chain = history_module._EMPTY_EVENT_CHAIN
            for event in connection.execute(
                "SELECT * FROM history_events WHERE run_id = ? ORDER BY event_seq", (run["id"],),
            ):
                receipt = history_module._validated_receipt(event)
                chain = history_module._advance_event_chain(chain, receipt.receipt_hash)
            assert chain == bytes(run["event_chain_hash"])


def _released_shape_ledger(
    directory: Path, recorded: Path, reference: Path, columns: dict[str, tuple[str, ...]],
) -> Path:
    """A ledger built from the released DDL, carrying rows a recorder wrote."""

    with closing(sqlite3.connect(reference.as_uri() + "?mode=ro", uri=True)) as source:
        ddl = [row[0] for row in source.execute(
            "SELECT sql FROM sqlite_schema WHERE sql IS NOT NULL ORDER BY rowid"
        )]
        markers = source.execute("SELECT key, value FROM schema_metadata").fetchall()
    target = directory / "ledger.db"
    with closing(sqlite3.connect(target, isolation_level=None)) as connection:
        assert connection.execute("PRAGMA journal_mode = WAL").fetchone()[0] == "wal"
        connection.execute("ATTACH DATABASE ? AS recorded", (str(recorded),))
        connection.execute("BEGIN")
        for statement in ddl:
            connection.execute(statement)
        connection.executemany("INSERT INTO schema_metadata(key, value) VALUES (?, ?)", markers)
        for table, table_columns in columns.items():
            listed = ", ".join(table_columns)
            connection.execute(
                f"INSERT INTO main.{table}({listed}) SELECT {listed} FROM recorded.{table}"
            )
        connection.execute("COMMIT")
        connection.execute("DETACH DATABASE recorded")
    return target


def test_recorder_replays_existing_run_and_operation_tokens_after_migration(
    tmp_path: Path,
) -> None:
    source = file_stat(identity_index=1)
    published = file_stat(identity_index=2, volume_serial="target-serial")
    copy = operation(OperationKind.COPY, source=source, target=None, intended=published)
    sync_plan = plan((copy,))
    evidence = attestation(published)
    (tmp_path / "recorded").mkdir()
    setup = setup_recorder(tmp_path / "recorded" / "ledger.db", sync_plan)
    try:
        identity = setup.run.record_copied(copy.op_id, evidence)
        run_row_id = setup.run._run_row_id
    finally:
        setup.recorder.close()
    selection = frozenset({copy.op_id})
    command = SyncRunCommand(
        setup.run_token, setup.host_id, setup.mapping_id, setup.source_location_id,
        setup.target_location_id, sync_plan, selection, selection_digest(selection), NOW,
    )
    # This released shape must contain the pre-tag full-plan digest (85656e2a).
    legacy = bytes.fromhex("9d7fb0b4a27c5feace3eee545d5fb3a6fbe7d037f5ed96b7de2d7993f6642b4c")
    with closing(sqlite3.connect(setup.recorder.path)) as connection, connection:
        assert connection.execute(
            "UPDATE runs SET start_payload_hash = ? WHERE id = ?", (legacy, run_row_id),
        ).rowcount == 1
    data = tmp_path / "data"
    data.mkdir()
    ledger = _released_shape_ledger(
        data, setup.recorder.path,
        copy_released_role(tmp_path / "reference", history=False),
        released_columns(tmp_path / "columns", history=False),
    )
    history = copy_released_role(data, history=True)
    with pytest.raises(DatabaseMigrationRequired):
        probe_database_file_contract(ledger, history=False)

    assert upgrade_database_pair(ledger, history, create=True).contract.state is DatabasePairState.READY
    assert carried_rows(ledger, tmp_path / "migrated", history=False) == carried_rows(
        setup.recorder.path, tmp_path / "recorded-rows", history=False,
    )

    recorder = LedgerRecorder(ledger, clock=FakeClock())
    try:
        before = carried_rows(ledger, tmp_path / "before", history=False)
        replayed = recorder.begin_sync_run(command)
        assert replayed._run_row_id == run_row_id
        assert replayed.record_copied(copy.op_id, evidence) == identity
        assert carried_rows(ledger, tmp_path / "after", history=False) == before
        with pytest.raises(TokenConflictError):
            recorder.begin_sync_run(replace(command, started_at=NOW + timedelta(microseconds=1)))
    finally:
        recorder.close()


_KILL_STAGES = [
    *((stage, role) for role in ("ledger", "history") for stage in (
        "backup-written", "backup-published", "renamed", "created",
        "mid-copy", "copied", "committed",
    )),
    ("imported", "ledger"),
    ("stepped", "ledger"),
    ("between", "ledger"),
]


@pytest.mark.parametrize(("stage", "role"), _KILL_STAGES)
def test_killed_migration_leaves_old_or_new_and_the_next_call_finishes(
    tmp_path: Path, stage: str, role: str,
) -> None:
    ledger, history = copy_released_pair(tmp_path / "data")
    old = _rows(ledger, history, tmp_path / "old")
    child = Child(_INTERRUPTED, str(ledger), str(history), stage, role)
    try:
        assert child.read() == "ready"
        assert child.read() == "stopped"
    finally:
        child.kill()

    ledger_done = role == "history" or stage in {"committed", "between"}
    history_done = role == "history" and stage == "committed"
    assert _classify(ledger, history=False) == ("current" if ledger_done else "older")
    assert _classify(history, history=True) == ("current" if history_done else "older")
    assert _rows(ledger, history, tmp_path / "killed") == old
    temporaries = sorted(path.name for path in ledger.parent.glob("*.migration-*.tmp"))
    assert len(temporaries) == (1 if stage == "backup-written" else 0)

    result = _migrate_eventually(ledger, history)

    assert result.contract.state is DatabasePairState.READY
    assert all(_BACKUP.fullmatch(path.name) for path in result.backups)
    assert _rows(ledger, history, tmp_path / "finished") == old
    # History is stamped only by the call that migrated its ledger: a pair the
    # kill left with the ledger done and History not finishes unstamped.
    _assert_migrated(ledger, history, stamped=history_done or not ledger_done)
    # A crash's temporary is neither removed nor taken for a backup.
    assert sorted(path.name for path in ledger.parent.glob("*.migration-*.tmp")) == temporaries


def _topology(main: Path) -> list[tuple]:
    with closing(sqlite3.connect(main.as_uri() + "?mode=ro", uri=True)) as connection:
        return schema_module._without_statistics(schema_module._schema_topology(connection))


def _ledger_facts(ledger: Path) -> dict[str, object]:
    with closing(sqlite3.connect(ledger.as_uri() + "?mode=ro", uri=True)) as connection:
        return {
            "instance": connection.execute(
                "SELECT value FROM schema_metadata WHERE key = 'instance_id'"
            ).fetchone()[0],
            "lineage": connection.execute("SELECT * FROM ledger_lineage ORDER BY id").fetchall(),
            "sequence": connection.execute(
                "SELECT name, seq FROM sqlite_sequence ORDER BY name"
            ).fetchall(),
        }


def test_the_saved_v5_pair_reaches_v7_through_startup_migration(tmp_path: Path) -> None:
    ledger, history = copy_v5_pair(tmp_path / "data")
    rows = v5_rows(ledger, tmp_path / "before", history=False)
    facts = _ledger_facts(ledger)
    history_rows = v5_rows(history, tmp_path / "history-before", history=True)
    with closing(sqlite3.connect(history.as_uri() + "?mode=ro", uri=True)) as connection:
        stamps = dict(connection.execute("SELECT run_token, ledger_instance_id FROM history_runs"))

    result = upgrade_database_pair(ledger, history, create=True)

    assert result.contract.state is DatabasePairState.READY
    assert [(database.role, database.source_version) for database in result.migrated] == [
        ("ledger", 5), ("history", 9),
    ]
    assert re.fullmatch(r"ledger\.db\.backup-v5-\d{8}T\d{12}Z", result.backups[0].name)
    assert re.fullmatch(r"history\.db\.backup-v9-\d{8}T\d{12}Z", result.backups[1].name)
    assert sorted(ledger.parent.glob("*.backup-v*")) == sorted(result.backups)
    assert v5_rows(history, tmp_path / "history-after", history=True) == history_rows
    assert _metadata(ledger)["schema_version"] == str(LEDGER_SCHEMA_VERSION) == "7"
    assert v5_rows(ledger, tmp_path / "after", history=False) == rows
    assert _ledger_facts(ledger) == facts
    assert _topology(ledger) == _topology(initialize_ledger(tmp_path / "fresh" / "ledger.db"))
    # The same instance and lineage, so the runs recorded with it are still
    # the current ledger's and every run is judged as before.
    with closing(LocalWorkflowRuntime(ledger, history)) as runtime:
        memberships = {
            run.run_token: run.ledger_membership for run in runtime.list_history(50)
        }
    assert memberships.keys() == stamps.keys() and "unknown" not in memberships.values()
    assert {
        token for token, stamp in stamps.items() if stamp == facts["instance"]
    } <= {token for token, membership in memberships.items() if membership == "current"}
    before = _entries(ledger.parent)
    again = upgrade_database_pair(ledger, history, create=True)
    assert (again.contract.state, again.backups) == (DatabasePairState.READY, ())
    assert _entries(ledger.parent) == before


def test_a_released_ledger_runs_every_step_in_one_transaction_with_one_backup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    ledger, history = copy_released_pair(tmp_path / "data")
    calls: list[tuple[str, int, int]] = []
    minted: list[str] = []
    run_steps, mint = migration.run_steps, migration.new_instance_id

    def recorded_steps(connection, role, source, target, context):
        assert connection.in_transaction
        calls.append((role, source, target))
        return run_steps(connection, role, source, target, context)

    def recorded_mint() -> str:
        minted.append(mint())
        return minted[-1]

    monkeypatch.setattr(migration, "run_steps", recorded_steps)
    monkeypatch.setattr(migration, "new_instance_id", recorded_mint)

    result = upgrade_database_pair(ledger, history, create=True)

    assert result.contract.state is DatabasePairState.READY
    assert calls == [("ledger", 4, LEDGER_SCHEMA_VERSION), ("history", 8, HISTORY_SCHEMA_VERSION)]
    # Minted once by the 0.1.0 import, kept by later steps, stamped on History.
    assert minted == [_assert_migrated(ledger, history)]
    assert sorted(
        (database.role, database.source_version) for database in result.migrated
    ) == [("history", 8), ("ledger", 4)]
    assert sorted(path.name.split("-")[1] for path in ledger.parent.glob("*.backup-v*")) == [
        "v4", "v8",
    ]


def test_a_v5_backup_copied_into_place_refuses_the_pair_before_any_backup(
    tmp_path: Path,
) -> None:
    ledger, history = copy_v5_pair(tmp_path / "data", backups=True)
    saved = next(name for name in V5_BACKUPS if name.startswith("ledger.db.backup-"))
    for suffix in ("-wal", "-shm"):
        Path(f"{ledger}{suffix}").unlink()
    shutil.copyfile(ledger.parent / saved, ledger)
    before = _entries(ledger.parent)

    result = upgrade_database_pair(ledger, history, create=True)

    assert (result.contract.state, result.contract.reason) == (
        DatabasePairState.REFUSED, "ledger-is-backup",
    )
    assert "backup copied into place" in result.contract.guidance
    assert result.migrated == ()
    assert _entries(ledger.parent) == before


_V5_KILL_STAGES = ("backup-written", "backup-published", "stepped", "copied", "committed")


@pytest.mark.parametrize("stage", _V5_KILL_STAGES)
def test_killed_v5_migration_leaves_v5_or_v7_and_the_next_call_finishes(
    tmp_path: Path, stage: str,
) -> None:
    ledger, history = copy_v5_pair(tmp_path / "data")
    rows = v5_rows(ledger, tmp_path / "old", history=False)
    facts = _ledger_facts(ledger)
    history_files = _bytes(history)
    history_rows = v5_rows(history, tmp_path / "history-old", history=True)
    wal = Path(f"{ledger}-wal")
    wal_before = wal.stat().st_size
    child = Child(_INTERRUPTED, str(ledger), str(history), stage, "ledger", "spill")
    try:
        assert child.read() == "ready"
        assert child.read() == "stopped"
        if stage in ("stepped", "copied"):
            # The uncommitted step's pages reached the WAL before the kill.
            assert wal.stat().st_size > wal_before
    finally:
        child.kill()

    # Whole v5 or whole v7, never neither.
    assert _classify(ledger, history=False) == ("current" if stage == "committed" else "older")
    assert _metadata(ledger)["schema_version"] == ("7" if stage == "committed" else "5")
    assert v5_rows(ledger, tmp_path / "killed", history=False) == rows
    assert _ledger_facts(ledger) == facts
    assert _bytes(history) == history_files

    result = _migrate_eventually(ledger, history)

    assert result.contract.state is DatabasePairState.READY
    assert v5_rows(ledger, tmp_path / "finished", history=False) == rows
    assert _ledger_facts(ledger) == facts
    assert v5_rows(history, tmp_path / "history", history=True) == history_rows
    assert _topology(ledger) == _topology(initialize_ledger(tmp_path / "fresh" / "ledger.db"))


@pytest.mark.parametrize(("kind", "held_role"), [
    ("shared-claim", "ledger"),
    ("exclusive-claim", "history"),
    ("sqlite-reader", "ledger"),
    ("desktop-pin", "ledger"),
    ("sqlite-reader", "history"),
    ("desktop-pin", "history"),
])
def test_migration_refuses_while_another_process_holds_either_database(
    tmp_path: Path, kind: str, held_role: str,
) -> None:
    ledger, history = copy_released_pair(tmp_path / "data")
    old = _rows(ledger, history, tmp_path / "old")
    held = ledger if held_role == "ledger" else history
    child = Child(_HOLD, kind, str(held))
    try:
        assert child.read() == "held"
        before = _bytes(ledger, history)
        result = upgrade_database_pair(ledger, history, create=True)
        assert result.contract.state is DatabasePairState.REFUSED
        assert result.contract.reason == "database-in-use"
        assert "delete" not in result.contract.guidance.lower()
        assert "in use" in result.contract.guidance or "open in another" in result.contract.guidance
        # Claims refuse before any file is touched, and both main files are
        # probed before either migrates: a holder of either one leaves both
        # databases byte-identical, with no backup.
        assert _bytes(ledger, history) == before
        assert _classify(history, history=True) == "older"
        assert _classify(ledger, history=False) == "older"
        assert result.migrated == ()
        assert not list(ledger.parent.glob("*.backup-*"))
        assert _rows(ledger, history, tmp_path / "refused") == old
    finally:
        child.kill()

    assert _migrate_eventually(ledger, history).contract.state is DatabasePairState.READY
    assert _rows(ledger, history, tmp_path / "finished") == old
    _assert_migrated(ledger, history)


def test_classifying_released_and_migrated_pairs_writes_nothing(tmp_path: Path) -> None:
    ledger, history = copy_released_pair(tmp_path / "data")
    before = _entries(ledger.parent)
    for classify in (
        lambda: validate_database_pair(ledger, history),
        lambda: _runtime_contract(ledger, history),
    ):
        contract = classify()
        assert (contract.state, contract.reason) == (
            DatabasePairState.MIGRATION_REQUIRED, "pair-older",
        )
        assert contract.facts == DatabaseFacts("ledger")
        assert _entries(ledger.parent) == before
    assert not list(ledger.parent.glob("*.claim"))

    assert upgrade_database_pair(ledger, history, create=True).contract.state is DatabasePairState.READY
    migrated = _entries(ledger.parent)
    assert validate_database_pair(ledger, history).state is DatabasePairState.READY
    assert _entries(ledger.parent) == migrated


@pytest.mark.parametrize("newer", ("schema-version", "format-row"))
def test_newer_role_refuses_pair_admission_without_reset_or_change(
    tmp_path: Path, newer: str,
) -> None:
    # The older ledger beside a newer history must not migrate either.
    data = tmp_path / "data"
    ledger = copy_released_role(data, history=False)
    history = initialize_history(data / "history.db")
    with closing(sqlite3.connect(history)) as connection:
        with connection:
            connection.execute(*(
                (f"UPDATE schema_metadata SET value = '{HISTORY_SCHEMA_VERSION + 1}' WHERE key = 'schema_version'",)
                if newer == "schema-version" else
                ("UPDATE schema_metadata SET value = ? WHERE key = 'format.event'",
                 (str(FORMAT_VERSIONS["event"] + 1),))
            ))
    before = {name: value for name, value in _entries(data).items() if not name.endswith(".claim")}

    contract = validate_database_pair(ledger, history)
    assert (contract.state, contract.reason) == (DatabasePairState.REFUSED, "history-newer")
    assert "newer NamiSync" in contract.guidance
    assert not re.search(r"delete|archive|reset", contract.guidance, re.IGNORECASE)
    assert {name: value for name, value in _entries(data).items() if not name.endswith(".claim")} == before

    with pytest.raises(DatabasePairRefusedError, match="newer NamiSync"):
        ensure_database_pair(ledger, history)
    migration = upgrade_database_pair(ledger, history, create=True)
    assert (migration.contract, migration.backups) == (contract, ())
    assert _classify(ledger, history=False) == "older"
    assert {name: value for name, value in _entries(data).items() if not name.endswith(".claim")} == before


@pytest.mark.parametrize("other", ("newer", "swapped"))
def test_reset_required_ledger_never_brings_reset_advice_to_a_newer_or_misplaced_history(
    tmp_path: Path, other: str,
) -> None:
    # A ledger that needs a reset must not hide what the history beside it is:
    # a newer or misplaced one is not usable, so the reset direction cannot
    # keep it.
    data = tmp_path / "data"
    ledger = initialize_ledger(data / "ledger.db")
    history = (
        initialize_history(data / "history.db") if other == "newer"
        else initialize_ledger(data / "history.db")
    )
    with closing(sqlite3.connect(ledger)) as connection:
        with connection:
            connection.execute("DELETE FROM schema_metadata WHERE key = 'format.numeric'")
    if other == "newer":
        with closing(sqlite3.connect(history)) as connection:
            with connection:
                connection.execute(
                    f"UPDATE schema_metadata SET value = '{HISTORY_SCHEMA_VERSION + 1}' WHERE key = 'schema_version'"
                )
    before = {name: value for name, value in _entries(data).items() if not name.endswith(".claim")}

    for classify in (
        lambda: validate_database_pair(ledger, history),
        lambda: _runtime_contract(ledger, history),
    ):
        contract = classify()
        assert (contract.state, contract.reason) == (
            DatabasePairState.REFUSED,
            "history-newer" if other == "newer" else "history-wrong-role",
        )
        assert not re.search(r"delete|archive|reset", contract.guidance, re.IGNORECASE)
    with pytest.raises(DatabasePairRefusedError) as raised:
        ensure_database_pair(ledger, history)
    assert not re.search(r"delete|archive|reset", str(raised.value), re.IGNORECASE)
    assert {
        name: value for name, value in _entries(data).items() if not name.endswith(".claim")
    } == before

    # With an ordinary history beside it, the same ledger still gets its reset,
    # which keeps that history.
    history.unlink()
    initialize_history(history)
    contract = validate_database_pair(ledger, history)
    assert (contract.state, contract.reason) == (DatabasePairState.REFUSED, "ledger-contract")
    assert contract.facts == DatabaseFacts(
        "ledger", path=ledger.resolve(), peer_path=history.resolve(),
    )


@pytest.mark.parametrize("other", ("newer", "swapped"))
def test_ledger_refusal_is_the_same_alone_or_beside_an_unusable_history(
    tmp_path: Path, other: str,
) -> None:
    ledger, history = tmp_path / "ledger.db", tmp_path / "history.db"
    if other == "newer":
        initialize_ledger(ledger)
        with closing(sqlite3.connect(ledger)) as connection:
            with connection:
                connection.execute(
                    "UPDATE schema_metadata SET value = ? WHERE key = 'schema_version'",
                    (str(LEDGER_SCHEMA_VERSION + 1),),
                )
    else:
        initialize_history(ledger)
    lone = validate_database_pair(ledger, history)
    assert lone.state is DatabasePairState.REFUSED
    assert lone.reason == ("ledger-newer" if other == "newer" else "ledger-wrong-role")
    assert not re.search(r"delete|archive|reset", lone.guidance, re.IGNORECASE)
    assert not history.exists()

    history.touch()
    before = _bytes(ledger, history)
    assert validate_database_pair(ledger, history) == lone
    assert _runtime_contract(ledger, history) == lone
    assert _bytes(ledger, history) == before


def test_two_unusable_databases_are_restorable_while_a_backup_can_replace_one(
    tmp_path: Path,
) -> None:
    # Every backup of this ledger carries its path-key stamp, so none replaces
    # it; one of History does.
    ledger = initialize_ledger(tmp_path / "ledger.db")
    history = initialize_history(tmp_path / "history.db")
    for main, statement in (
        (ledger, "UPDATE schema_metadata SET value = '1' WHERE key = 'format.path-key'"),
        (history, "DELETE FROM schema_metadata WHERE key = 'format.numeric'"),
    ):
        with closing(sqlite3.connect(main)) as connection, connection:
            assert connection.execute(statement).rowcount == 1
    facts = validate_database_pair(ledger, history).facts
    assert (facts.peer, facts.restorable) == (PeerState.UNUSABLE, True)


def test_both_reset_verdicts_are_rechecked_before_the_both_files_direction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Both need a reset when first read; History's marker is restored before
    # the final recheck, so the direction to discard both must not be given.
    data = tmp_path / "data"
    ledger = initialize_ledger(data / "ledger.db")
    history = initialize_history(data / "history.db")
    markers = {}
    for main in (ledger, history):
        with closing(sqlite3.connect(main)) as connection:
            with connection:
                markers[main] = connection.execute(
                    "SELECT key, value FROM schema_metadata WHERE key = 'format.numeric'"
                ).fetchone()
                connection.execute("DELETE FROM schema_metadata WHERE key = 'format.numeric'")
    both = validate_database_pair(ledger, history).facts
    assert both.peer is PeerState.UNUSABLE

    probe = database_pair.probe_database_file_contract
    probed: list[bool] = []
    history_path = history

    def restoring_probe(path: Path, *, history: bool):
        # The ledger's recheck, after both first reads: History is fixed now.
        if not history and probed == [False, True]:
            with closing(sqlite3.connect(history_path)) as connection:
                with connection:
                    connection.execute(
                        "INSERT INTO schema_metadata VALUES (?, ?)", markers[history_path],
                    )
        probed.append(history)
        return probe(path, history=history)

    monkeypatch.setattr(database_pair, "probe_database_file_contract", restoring_probe)
    contract = validate_database_pair(ledger, history)

    assert (contract.state, contract.reason) == (DatabasePairState.REFUSED, "ledger-contract")
    # History's recheck saw the change and the classification repeated.
    assert probed[:4] == [False, True, False, True] and len(probed) > 4
    assert contract.facts == replace(both, peer=None)


def test_reset_verdict_that_no_longer_holds_is_not_returned(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The ledger's marker is restored while history is being read, as another
    # process finishing its own write would: the pair is healthy by the answer.
    data = tmp_path / "data"
    ledger = initialize_ledger(data / "ledger.db")
    history = initialize_history(data / "history.db")
    with closing(sqlite3.connect(ledger)) as connection:
        with connection:
            marker = connection.execute(
                "SELECT key, value FROM schema_metadata WHERE key = 'format.numeric'"
            ).fetchone()
            connection.execute("DELETE FROM schema_metadata WHERE key = 'format.numeric'")
    assert validate_database_pair(ledger, history).reason == "ledger-contract"

    probe = database_pair.probe_database_file_contract
    restored: list[bool] = []

    def restoring_probe(path: Path, *, history: bool):
        if history and not restored:
            restored.append(True)
            with closing(sqlite3.connect(ledger)) as connection:
                with connection:
                    connection.execute("INSERT INTO schema_metadata VALUES (?, ?)", marker)
        return probe(path, history=history)

    monkeypatch.setattr(database_pair, "probe_database_file_contract", restoring_probe)
    contract = validate_database_pair(ledger, history)
    assert restored and contract == DatabasePairContract(DatabasePairState.READY)

    # The same role replaced by an older database is reported as that.
    monkeypatch.undo()
    released = copy_released_role(tmp_path / "released", history=False)
    with closing(sqlite3.connect(ledger)) as connection:
        with connection:
            connection.execute("DELETE FROM schema_metadata WHERE key = 'format.numeric'")
    replaced: list[bool] = []

    def replacing_probe(path: Path, *, history: bool):
        if history and not replaced:
            replaced.append(True)
            for suffix in ("", "-wal", "-shm"):
                source = Path(f"{released}{suffix}")
                if source.exists():
                    Path(f"{ledger}{suffix}").write_bytes(source.read_bytes())
        return probe(path, history=history)

    monkeypatch.setattr(database_pair, "probe_database_file_contract", replacing_probe)
    contract = validate_database_pair(ledger, history)
    assert replaced and (contract.state, contract.reason) == (
        DatabasePairState.MIGRATION_REQUIRED, "ledger-older",
    )


def test_planning_refuses_a_pair_that_still_needs_migration(tmp_path: Path) -> None:
    ledger, history = copy_released_pair(tmp_path / "data")
    for name in ("source", "target"):
        (tmp_path / name).mkdir()
    before = _entries(ledger.parent)
    with closing(LocalWorkflowRuntime(ledger, history)) as runtime:
        request = runtime.create_plan_request(
            "request-1", str(tmp_path / "source"), str(tmp_path / "target"),
        )
        with pytest.raises(DatabasePairRefusedError, match="so the pair must be updated before use") as raised:
            runtime.prepare_plan(request)
    assert raised.value.contract.state is DatabasePairState.MIGRATION_REQUIRED
    assert _entries(ledger.parent) == before


def test_ensure_never_migrates_and_the_explicit_call_does(tmp_path: Path) -> None:
    # Admission that migrated would do it with no caller to report the backups.
    data = tmp_path / "data"
    ledger = initialize_ledger(data / "ledger.db")
    history = copy_released_role(data, history=True)
    owner = DatabaseConnectionOwner(ledger, history=False)
    try:
        before = _bytes(ledger, history)
        with pytest.raises(DatabasePairRefusedError, match="so the pair must be updated before use"):
            ensure_database_pair(ledger, history, ledger_database=owner)
    finally:
        owner.close()
    with pytest.raises(DatabasePairRefusedError, match="so the pair must be updated before use") as raised:
        ensure_database_pair(ledger, history)
    assert raised.value.contract.state is DatabasePairState.MIGRATION_REQUIRED
    assert _bytes(ledger, history) == before
    assert not list(data.glob("*.backup-*"))

    old = carried_rows(history, tmp_path / "old", history=True)
    result = upgrade_database_pair(ledger, history, create=True)
    assert result.contract.state is DatabasePairState.READY
    assert [database.role for database in result.migrated] == ["history"]
    assert ensure_database_pair(ledger, history).state is DatabasePairState.READY
    assert carried_rows(history, tmp_path / "new", history=True) == old


@pytest.mark.parametrize("released", (True, False), ids=("released", "current"))
def test_swapped_pair_is_refused_as_swapped_and_nothing_is_written(
    tmp_path: Path, released: bool,
) -> None:
    data = tmp_path / "data"
    if released:
        ledger, history = copy_released_pair(data)
    else:
        ledger = initialize_ledger(data / "ledger.db")
        history = initialize_history(data / "history.db")
    before = {name: value for name, value in _entries(data).items() if not name.endswith(".claim")}

    for classify in (
        lambda: validate_database_pair(history, ledger),
        lambda: _runtime_contract(history, ledger),
    ):
        contract = classify()
        assert (contract.state, contract.reason) == (DatabasePairState.REFUSED, "ledger-wrong-role")
        assert "look swapped" in contract.guidance
        assert not re.search(r"newer|delete|archive|reset", contract.guidance, re.IGNORECASE)
    with pytest.raises(DatabasePairRefusedError, match="look swapped"):
        ensure_database_pair(history, ledger)
    assert {
        name: value for name, value in _entries(data).items() if not name.endswith(".claim")
    } == before


# --- the stamp decision -------------------------------------------------------
# A 0.1.0 History's runs are stamped only when the same upgrade call migrated
# its ledger from 0.1.0. The supported input is the pair in place, migrated by
# one call; the kill trials above cover a pair interrupted between the ledger
# and History, which finishes unstamped.


def test_a_released_pair_stamps_its_history_with_the_ledger_migrated_beside_it(
    tmp_path: Path,
) -> None:
    ledger, history = copy_released_pair(tmp_path / "data")

    result = upgrade_database_pair(ledger, history, create=True)

    assert result.contract.state is DatabasePairState.READY
    assert [database.role for database in result.migrated] == ["ledger", "history"]
    _assert_migrated(ledger, history)
    with closing(LocalWorkflowRuntime(ledger, history)) as runtime:
        assert {run.ledger_membership for run in runtime.list_history(50)} == {"current"}
    # The decision is a fact of that call; the ledger keeps no record of it.
    with closing(sqlite3.connect(ledger.as_uri() + "?mode=ro", uri=True)) as connection:
        assert connection.execute("SELECT count(*) FROM ledger_lineage").fetchone() == (0,)


def test_a_released_history_beside_a_later_ledger_migration_stays_unstamped(
    tmp_path: Path,
) -> None:
    # The ledger migrates in the same call, but from v5, not from 0.1.0.
    ledger, _history = copy_v5_pair(tmp_path / "data")
    history = copy_released_role(tmp_path / "data", history=True)
    instance_id = _metadata(ledger)["instance_id"]

    result = upgrade_database_pair(ledger, history, create=True)

    assert result.contract.state is DatabasePairState.READY
    assert [(database.role, database.source_version) for database in result.migrated] == [
        ("ledger", 5), ("history", RELEASED_HISTORY_SCHEMA_VERSION),
    ]
    assert _metadata(ledger)["instance_id"] == instance_id
    assert _classify(history, history=True) == "current"
    with closing(sqlite3.connect(history.as_uri() + "?mode=ro", uri=True)) as connection:
        stamps = [row[0] for row in connection.execute("SELECT ledger_instance_id FROM history_runs")]
    assert stamps and set(stamps) == {None}


# B21 O2b: the phases a startup upgrade reports, for the desktop's notice.
_CHECKING = ("checking", None)


def _phases(role: str) -> list[tuple[str, str | None]]:
    return [
        ("backing-up", role), ("checking-backup", role),
        ("updating", role), ("checking-update", role),
    ]


def _recorded(reported: list[tuple[str, str | None]]):
    return lambda phase, role: reported.append((phase.value, role))


def test_the_saved_v5_pair_reports_each_phase_of_its_upgrade_in_order(tmp_path: Path) -> None:
    ledger, history = copy_v5_pair(tmp_path / "data")
    reported: list[tuple[str, str | None]] = []

    result = upgrade_database_pair(ledger, history, create=True, report=_recorded(reported))

    assert result.contract.state is DatabasePairState.READY
    assert reported == [_CHECKING, _CHECKING, *_phases("ledger"), *_phases("history"), _CHECKING]
    reported.clear()
    upgrade_database_pair(ledger, history, create=True, report=_recorded(reported))
    assert reported == [_CHECKING]


def test_a_released_pair_reports_both_databases_phases_in_order(tmp_path: Path) -> None:
    ledger, history = copy_released_pair(tmp_path / "data")
    reported: list[tuple[str, str | None]] = []

    result = upgrade_database_pair(ledger, history, create=True, report=_recorded(reported))

    assert result.contract.state is DatabasePairState.READY
    assert reported == [
        _CHECKING, _CHECKING, *_phases("ledger"), *_phases("history"), _CHECKING,
    ]


def test_a_raising_reporter_changes_neither_the_result_nor_any_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from datetime import datetime, timezone

    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)

    # The backup's name and cut carry the time; freeze it so both runs match.
    monkeypatch.setattr(migration, "datetime", Frozen)
    calls: list[str] = []

    def raising(phase, _role) -> None:
        calls.append(phase.value)
        raise RuntimeError("reporter failure")

    outcomes = []
    for name, report in (("quiet", None), ("raising", raising)):
        ledger, history = copy_v5_pair(tmp_path / name)
        result = upgrade_database_pair(ledger, history, create=True, report=report)
        outcomes.append((
            result.contract,
            [(item.role, item.source_version, item.backup.name) for item in result.migrated],
            result.created,
            _entries(ledger.parent),
        ))

    assert len(calls) == 11
    assert outcomes[1] == outcomes[0]
    assert outcomes[0][0].state is DatabasePairState.READY
