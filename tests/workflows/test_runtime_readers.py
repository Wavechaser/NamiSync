from __future__ import annotations

from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
import os
from pathlib import Path
import sqlite3
from threading import Event, Lock, Thread

import pytest

import namisync.db.history as history_module
import namisync.db.contracts as contracts_module
import namisync.db.repositories as repositories_module
import namisync.db.schema as schema_module
import namisync.workflows.runtime as runtime_module
from namisync.core.events import CORE_EVENT_SCHEMA_VERSION, Envelope, PhaseChanged
from namisync.core.planning import OperationKind, OperationReason
from namisync.core.session import SessionId, SessionRecord, SessionState
from namisync.db.connections import (
    connect_history_reader, connect_history_writer, connect_ledger_reader, connect_ledger_writer,
)
from namisync.db.history import HistoryContext, HistoryRepository, HistoryStore
from namisync.db.prune import HistoryPruneResult, PruneCheck, PruneStage
from namisync.db.repositories import LedgerRepository
from namisync.db.recorder import LedgerRecorder
from namisync.db.schema import DatabaseAdmissionError, SchemaResetRequired, initialize_history, initialize_ledger
from namisync.interfaces.service import NamiSyncService
from namisync.workflows.runtime import LocalWorkflowRuntime, prune_removals
from namisync.workflows.models import PlanRequest

from _db_fixtures import FakeClock, NOW, file_stat, operation, plan, setup_recorder
from _place_aliases import admin_share


@pytest.mark.parametrize("role", ["ledger", "history"])
@pytest.mark.parametrize("activity", ["reader", "writer"])
def test_live_pair_admission_allows_sqlite_activity_during_schema_check(
    runtime: LocalWorkflowRuntime, monkeypatch: pytest.MonkeyPatch, role: str, activity: str,
) -> None:
    import namisync.db.contracts as contracts

    runtime.initialize_database_contracts()
    runtime.list_inventory(1)
    runtime.list_history()
    path = runtime.ledger_path if role == "ledger" else runtime.history_path
    writer = (connect_ledger_writer if role == "ledger" else connect_history_writer)(path)
    reader = (connect_ledger_reader if role == "ledger" else connect_history_reader)(path)
    validator_name = f"validate_{role}_reader_contract"
    original = getattr(contracts, validator_name)
    commits = []

    def validate(connection):
        original(connection)
        if activity == "writer":
            writer.execute(f"PRAGMA user_version = {len(commits) + 1}")
        else:
            reader.execute("SELECT count(*) FROM schema_metadata").fetchone()
        commits.append(True)

    monkeypatch.setattr(contracts, validator_name, validate)
    monkeypatch.setattr(runtime, "_resources_for_paths", lambda *_: ())
    request = PlanRequest(
        "plan-with-live-database", str(path.parent / "source"), str(path.parent / "target"),
    )
    try:
        for _ in range(3):
            writer.execute(f"PRAGMA user_version = {len(commits) + 100}")
            assert runtime.prepare_plan(request).checkpoint.request_id == request.request_id
        assert len(commits) >= 3
    finally:
        reader.close()
        writer.close()


def test_runtime_retries_failed_role_owner_close_without_reopening(
    runtime: LocalWorkflowRuntime, monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime.initialize_database_contracts()
    runtime.list_inventory(1)
    runtime.list_history()
    owner = runtime._history_database
    assert owner is not None
    close = owner.close
    attempts = []

    def fail_once():
        attempts.append(True)
        if len(attempts) == 1:
            raise OSError("role owner close failed")
        close()

    monkeypatch.setattr(owner, "close", fail_once)
    with pytest.raises(OSError, match="role owner close failed"):
        runtime.close()
    assert runtime._history_database is owner
    assert runtime._ledger_database is not None
    with pytest.raises(RuntimeError, match="workflow runtime is closed"):
        runtime.list_history()
    with pytest.raises(PermissionError):
        runtime.history_path.rename(runtime.history_path.with_suffix(".replacement"))
    runtime.close()
    assert len(attempts) == 2
    assert runtime._history_database is None
    assert runtime._ledger_database is None


@pytest.mark.parametrize("role", ["ledger", "history"])
@pytest.mark.parametrize("damage", ["marker", "topology", "journal", "identity"])
def test_live_database_damage_refuses_before_writer_configuration(
    runtime: LocalWorkflowRuntime, monkeypatch: pytest.MonkeyPatch,
    role: str, damage: str,
) -> None:
    runtime.initialize_database_contracts()
    _read(runtime, role)
    database = runtime._database(history=role == "history")
    path = database.path
    if damage in ("marker", "topology"):
        with closing(sqlite3.connect(path, isolation_level=None)) as connection:
            connection.execute(
                "UPDATE schema_metadata SET value = 'wrong' WHERE key = 'format.numeric'"
                if damage == "marker" else "CREATE TABLE unexpected(value)"
            )
    elif damage == "journal":
        Path(f"{path}-journal").write_bytes(b"external journal")
    else:
        identity = database._main_identity()
        monkeypatch.setattr(database, "_main_identity", lambda: (identity[0], identity[1] + 1, identity[2]))

    def unexpected_writer(*args, **kwargs):
        pytest.fail("writer configuration ran after live admission refusal")

    monkeypatch.setattr(contracts_module, f"connect_{role}_writer", unexpected_writer)
    contract = runtime.validate_database_contracts()
    assert contract.state == "refused"
    assert contract.reason.endswith("-contract") == (damage in {"marker", "topology"})
    with pytest.raises(SchemaResetRequired if damage in {"marker", "topology"} else DatabaseAdmissionError):
        (LedgerRecorder if role == "ledger" else HistoryStore)(
            path, clock=FakeClock(), database=database,
        )
    assert not database._connection.in_transaction


def test_live_connection_owner_requires_its_path_and_role(runtime: LocalWorkflowRuntime) -> None:
    runtime.initialize_database_contracts()
    database = runtime._database()
    with pytest.raises(ValueError, match="path and role"):
        HistoryRepository(runtime.history_path, database=database)
    with pytest.raises(ValueError, match="path and role"):
        LedgerRepository(runtime.history_path, database=database)
    with pytest.raises(ValueError, match="path and role"):
        HistoryStore(runtime.ledger_path, clock=FakeClock(), database=database)
    with pytest.raises(ValueError, match="path and role"):
        LedgerRecorder(runtime.history_path, clock=FakeClock(), database=database)


def test_live_writer_keeps_managed_root_placement_guard(runtime: LocalWorkflowRuntime) -> None:
    runtime.initialize_database_contracts()
    database = runtime._database()
    with pytest.raises(ValueError, match="outside managed root"):
        LedgerRecorder(
            runtime.ledger_path, clock=FakeClock(), database=database,
            managed_roots=(runtime.ledger_path.parent,),
        )


@pytest.mark.parametrize("role", ["ledger", "history", "settings"])
def test_a_store_inside_a_root_through_an_admin_share_is_refused_before_any_file(
    tmp_path: Path, role: str,
) -> None:
    # M2-B16: placement compared spellings, so a store spelled through
    # ``\\localhost\C$`` was admitted inside the root and created there.
    source, target, data = tmp_path / "source", tmp_path / "target", tmp_path / "data"
    for folder in (source, target, data):
        folder.mkdir()
    (source / "a.txt").write_text("alpha", encoding="utf-8")
    share = admin_share(target)
    if not os.path.isdir(share):
        pytest.skip(f"admin share {admin_share(target.anchor)} unreachable")
    paths = {"ledger": data / "ledger.db", "history": data / "history.db",
             "settings": data / "settings.json"}
    paths[role] = Path(share) / paths[role].name
    if role != "settings":
        # UNC database paths now fail at configuration. An extended drive
        # spelling still reaches the managed-root placement check.
        with pytest.raises(ValueError, match="local drive paths"):
            LocalWorkflowRuntime(paths["ledger"], paths["history"])
        paths[role] = Path("\\\\?\\" + str(target)) / paths[role].name
    runtime = LocalWorkflowRuntime(
        paths["ledger"], paths["history"], settings_path=paths["settings"],
    )
    try:
        request = runtime.create_plan_request("aliased-store", str(source), str(target))
        with pytest.raises(ValueError, match="outside managed root"):
            runtime.prepare_plan(request)
    finally:
        runtime.close()
    assert list(target.iterdir()) == []


@pytest.mark.parametrize("role", ["ledger", "history"])
def test_owned_database_main_is_pinned_until_runtime_close(
    runtime: LocalWorkflowRuntime, role: str,
) -> None:
    runtime.initialize_database_contracts()
    _read(runtime, role)
    path = runtime.history_path if role == "history" else runtime.ledger_path
    with pytest.raises(PermissionError):
        path.rename(path.with_suffix(".replacement"))
    runtime.close()
    renamed = path.rename(path.with_suffix(".replacement"))
    assert renamed.is_file()


@pytest.mark.parametrize("owned_role", ["ledger", "history"])
def test_pair_admission_combines_live_owner_with_cold_peer(
    runtime: LocalWorkflowRuntime, monkeypatch: pytest.MonkeyPatch, owned_role: str,
) -> None:
    runtime.initialize_database_contracts()
    _read(runtime, owned_role)
    cold_role = "history" if owned_role == "ledger" else "ledger"
    cold_path = runtime.history_path if cold_role == "history" else runtime.ledger_path
    owner = runtime._database(history=owned_role == "history")
    with closing(owner.open_writer(owner.path)) as writer:
        original = contracts_module._validate_connection
        calls = []

        def validate(path, validator, *, immutable):
            original(path, validator, immutable=immutable)
            writer.execute("PRAGMA user_version = 7")
            calls.append(path)

        monkeypatch.setattr(contracts_module, "_validate_connection", validate)
        assert runtime.validate_database_contracts().state == "ready"
        assert calls == [cold_path]


def _count_main_reads(monkeypatch: pytest.MonkeyPatch, *mains: Path) -> list[str]:
    """Record each cold full read of a database main file (sidecars excluded)."""

    names = {path.name for path in mains}
    reads: list[str] = []
    original = contracts_module._read_artifact

    def read(path, destination=None, *, expected=None):
        if Path(path).name in names:
            reads.append(Path(path).name)
        return original(path, destination, expected=expected)

    monkeypatch.setattr(contracts_module, "_read_artifact", read)
    return reads


@pytest.mark.parametrize("change", ["none", "ledger-backup-copy", "history-newer"])
def test_adoption_validates_the_pair_live_or_returns_the_cold_result(
    runtime: LocalWorkflowRuntime, monkeypatch: pytest.MonkeyPatch, change: str,
) -> None:
    # B21 O2c: the desktop adopts both owners after binding a ready pair.
    from _db_fixtures import add_ledger_lineage, stored_ledger_instance

    runtime.initialize_database_contracts()
    if change == "ledger-backup-copy":
        add_ledger_lineage(
            runtime.ledger_path, "backup-cut", stored_ledger_instance(runtime.ledger_path), NOW,
        )
    elif change == "history-newer":
        with closing(sqlite3.connect(runtime.history_path)) as connection:
            with connection:
                connection.execute(
                    f"UPDATE schema_metadata SET value = '{schema_module.HISTORY_SCHEMA_VERSION + 1}' WHERE key = 'schema_version'"
                )
    files = {
        path.name: path.read_bytes() for path in runtime.ledger_path.parent.iterdir()
        if path.is_file() and path.name.startswith(("ledger.db", "history.db"))
        and not path.name.endswith(".claim")
    }
    cold = runtime.validate_database_contracts()
    reads = _count_main_reads(monkeypatch, runtime.ledger_path, runtime.history_path)

    assert runtime.adopt_database_contracts() == cold
    if change == "none":
        assert cold.state == "ready"
        # One cold file check per owner (snapshot and recheck), no pair classification.
        assert sorted(reads) == ["history.db"] * 2 + ["ledger.db"] * 2
        assert runtime._ledger_database is not None
        assert runtime._history_database is not None
        reads.clear()
        assert runtime.validate_database_contracts() == cold
        runtime.list_inventory(1)
        runtime.list_history()
        assert reads == []
    else:
        assert cold.reason == {
            "ledger-backup-copy": "ledger-is-backup", "history-newer": "history-newer",
        }[change]
        # Nothing adopted is kept for a refused pair.
        assert runtime._ledger_database is None
        assert runtime._history_database is None
        after = {
            path.name: path.read_bytes() for path in runtime.ledger_path.parent.iterdir()
            if path.is_file() and path.name.startswith(("ledger.db", "history.db"))
            and not path.name.endswith(".claim")
        }
        assert {name: after[name] for name in files} == files
        # A ledger adopted before its History was refused keeps the empty
        # sidecars its read-only connection made, as after any first read.
        created = {name: after[name] for name in after.keys() - files.keys()}
        assert created == (
            {"ledger.db-wal": b"", "ledger.db-shm": created.get("ledger.db-shm")}
            if change == "history-newer" else {}
        )


@pytest.mark.parametrize("change", ["journal", "history-newer"])
def test_adoption_whose_live_pair_check_refuses_returns_the_cold_result(
    runtime: LocalWorkflowRuntime, monkeypatch: pytest.MonkeyPatch, change: str,
) -> None:
    # B21 O2c: both owners adopt, then the pair changes before the live check.
    from namisync.workflows.database_pair import classify_database_pair

    runtime.initialize_database_contracts()
    construct = contracts_module.DatabaseConnectionOwner.__init__

    def owner(self, path, *, history):
        construct(self, path, history=history)
        if not history:
            return
        if change == "journal":
            Path(f"{runtime.ledger_path}-journal").write_bytes(b"external journal")
        else:
            with closing(sqlite3.connect(runtime.history_path)) as connection:
                with connection:
                    connection.execute(
                        f"UPDATE schema_metadata SET value = '{schema_module.HISTORY_SCHEMA_VERSION + 1}' WHERE key = 'schema_version'"
                    )

    monkeypatch.setattr(contracts_module.DatabaseConnectionOwner, "__init__", owner)

    contract = runtime.adopt_database_contracts()

    assert runtime._ledger_database is None
    assert runtime._history_database is None
    # What the desktop's dialog is built from: the cold classification's own.
    assert contract == classify_database_pair(runtime.ledger_path, runtime.history_path)
    assert contract.reason == {
        "journal": "inconsistent-pair", "history-newer": "history-newer",
    }[change]


@pytest.mark.parametrize("journal", [False, True])
def test_busy_live_pair_check_keeps_any_cold_refusal(
    runtime: LocalWorkflowRuntime, monkeypatch: pytest.MonkeyPatch, journal: bool,
) -> None:
    runtime.initialize_database_contracts()
    validate = contracts_module.DatabaseConnectionOwner.validate

    def validate_until_both_adopted(owner):
        if runtime._history_database is None:
            return validate(owner)
        if journal:
            Path(f"{runtime.history_path}-journal").touch()
        raise contracts_module.DatabaseBusyError("Live reader busy.")

    monkeypatch.setattr(contracts_module.DatabaseConnectionOwner, "validate", validate_until_both_adopted)
    contract = runtime.adopt_database_contracts()
    assert contract.state == "refused"
    assert contract.reason == ("inconsistent-pair" if journal else "database-busy")
    assert runtime._ledger_database is runtime._history_database is None


def test_runtime_cold_classification_and_plan_remain_noncreating(
    runtime: LocalWorkflowRuntime, monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert runtime.validate_database_contracts().state == "fresh"
    monkeypatch.setattr(runtime, "_resources_for_paths", lambda *_: ())
    request = PlanRequest(
        "fresh-plan", str(runtime.ledger_path.parent / "source"),
        str(runtime.ledger_path.parent / "target"),
    )
    assert runtime.prepare_plan(request).checkpoint.request_id == request.request_id
    assert not runtime.ledger_path.exists()
    assert not runtime.history_path.exists()
    assert runtime._ledger_database is None
    assert runtime._history_database is None


def test_retired_reader_reopen_rechecks_live_contract(runtime: LocalWorkflowRuntime) -> None:
    _seed_history(runtime.history_path)
    runtime.list_history()
    with pytest.raises(KeyError):
        runtime.get_history_summary("missing")
    assert runtime._history_reader is None
    with closing(sqlite3.connect(runtime.history_path, isolation_level=None)) as writer:
        writer.execute("UPDATE schema_metadata SET value = 'wrong' WHERE key = 'format.numeric'")
    with pytest.raises(SchemaResetRequired):
        runtime.list_history()
    assert runtime._history_reader is None


@dataclass
class _ReaderCalls:
    admissions: list[Path] = field(default_factory=list)
    opened: list[LedgerRepository | HistoryRepository] = field(default_factory=list)
    closed: list[LedgerRepository | HistoryRepository] = field(default_factory=list)


@pytest.fixture
def readers(monkeypatch: pytest.MonkeyPatch) -> dict[str, _ReaderCalls]:
    calls = {role: _ReaderCalls() for role in ("ledger", "history")}
    database_owner = runtime_module.DatabaseConnectionOwner

    def adopt(path, *, history):
        calls["history" if history else "ledger"].admissions.append(Path(path))
        return database_owner(path, history=history)

    monkeypatch.setattr(runtime_module, "DatabaseConnectionOwner", adopt)

    def install(role, repository_type, owner) -> None:
        require = owner.require_database_file_contract

        def admit(path, *, history):
            calls[role].admissions.append(Path(path))
            return require(path, history=history)

        def construct(*args, **kwargs):
            repository = repository_type(*args, **kwargs)
            calls[role].opened.append(repository)
            close = repository.close

            def close_counted() -> None:
                calls[role].closed.append(repository)
                close()

            monkeypatch.setattr(repository, "close", close_counted)
            return repository

        monkeypatch.setattr(owner, "require_database_file_contract", admit)
        monkeypatch.setattr(runtime_module, repository_type.__name__, construct)

    install("ledger", LedgerRepository, repositories_module)
    install("history", HistoryRepository, history_module)
    return calls


@pytest.fixture
def runtime(tmp_path: Path):
    value = LocalWorkflowRuntime(
        tmp_path / "ledger.db", tmp_path / "history.db", clock=FakeClock()
    )
    try:
        yield value
    finally:
        thread, done, errors = _thread(value.close)
        thread.join(2)
        assert done.is_set(), "runtime reader cleanup did not finish"
        assert not errors, f"runtime reader cleanup failed: {errors}"


def test_prune_removals_name_only_the_details_removed():
    first = PruneStage(runs=12, items=104233)
    second = PruneStage(runs=3, items=340)
    assert prune_removals(HistoryPruneResult(PruneCheck.PRUNED, first, second)) == (
        "Removed 104,233 details without a change from 12 runs and all 340 remaining details from 3 runs."
    )
    assert prune_removals(HistoryPruneResult(PruneCheck.PRUNED, first)) == (
        "Removed 104,233 details without a change from 12 runs."
    )
    assert prune_removals(HistoryPruneResult(PruneCheck.PRUNED, stage_two=second)) == (
        "Removed all 340 remaining details from 3 runs."
    )


def test_prune_review_uses_local_calendar_days_and_expires_at_midnight(runtime):
    initialize_history(runtime.history_path)
    # No runs cross either cutoff, so only the date can invalidate the review.
    midnight = datetime(2026, 3, 9)
    runtime.clock.value = midnight.astimezone(UTC)
    review = runtime.review_prune(all_details_days=1, changes_days=18250)
    assert review.all_details_before == datetime(2026, 3, 8).astimezone(UTC)
    assert review.changes_before == (midnight - timedelta(days=18250)).astimezone(UTC)
    runtime.clock.value = midnight.replace(hour=23, minute=59).astimezone(UTC)
    assert runtime.review_prune(all_details_days=1, changes_days=18250) == review
    runtime.clock.value += timedelta(minutes=1)
    with pytest.raises(runtime_module.PruneRefused, match="differ"):
        runtime.commit_prune(review.token, all_details_days=1, changes_days=18250)
    assert not runtime.ledger_path.exists()


def _record() -> SessionRecord:
    return SessionRecord(
        SessionId("a" * 32), "inventory", SessionState.RUNNING, (),
        b"payload", False, 0, NOW, started_at=NOW,
    )


def _event(record: SessionRecord, sequence: int) -> Envelope:
    return Envelope(
        record.session_id, sequence, NOW, CORE_EVENT_SCHEMA_VERSION,
        PhaseChanged("inventory"),
    )


def _seed_history(path: Path) -> None:
    record = _record()
    with HistoryStore(path, clock=FakeClock()) as store:
        observer = store.observer(record, HistoryContext("reader-run", "host"))
        for sequence in range(1, 6):
            observer.on_event(_event(record, sequence))
        observer.flush()


def _make_database(path: Path, role: str, page_size: int = 4096) -> None:
    script = schema_module._schema_script(role == "history")
    with closing(sqlite3.connect(path, isolation_level=None)) as connection:
        connection.execute(f"PRAGMA page_size = {page_size}")
        connection.executescript(script)
        assert connection.execute("PRAGMA page_size").fetchone()[0] == page_size
        assert connection.execute("PRAGMA journal_mode = WAL").fetchone()[0] == "wal"
    if role == "history":
        _seed_history(path)


def _reads(runtime: LocalWorkflowRuntime, role: str) -> tuple[Callable[[], object], ...]:
    if role == "ledger":
        return (
            lambda: runtime.list_inventory(1, ("file.txt",)),
            lambda: runtime.mapping_ids_for_location(1),
            lambda: runtime.list_stale_inventory(1, NOW),
            lambda: runtime.list_unacknowledged_missing(1),
        )
    return (
        lambda: runtime.list_history(),
        lambda: runtime.get_history_summary("reader-run"),
        lambda: runtime.get_history_items("reader-run"),
        lambda: runtime.get_history_events("reader-run"),
    )


def _read(runtime: LocalWorkflowRuntime, role: str) -> object:
    return runtime.list_inventory(1) if role == "ledger" else runtime.list_history()


def _thread(call: Callable[[], object]) -> tuple[Thread, Event, list[BaseException]]:
    done = Event()
    errors: list[BaseException] = []

    def run() -> None:
        try:
            call()
        except BaseException as error:
            errors.append(error)
        finally:
            done.set()

    thread = Thread(target=run, daemon=True)
    thread.start()
    return thread, done, errors


def _observe_second_lock_attempt(
    runtime: LocalWorkflowRuntime, role: str, monkeypatch: pytest.MonkeyPatch,
) -> Event:
    attempted = Event()
    role_lock = getattr(runtime, f"_{role}_reader_lock")
    count_lock = Lock()
    count = 0

    class ObservedLock:
        def __enter__(self):
            nonlocal count
            with count_lock:
                count += 1
                if count == 2:
                    attempted.set()
            role_lock.acquire()
            return self

        def __exit__(self, *args) -> None:
            role_lock.release()

    monkeypatch.setattr(runtime, f"_{role}_reader_lock", ObservedLock())
    return attempted


@pytest.mark.parametrize("role", ["ledger", "history"])
@pytest.mark.parametrize("page_size", [1024, 8192])
@pytest.mark.parametrize("with_wal", [False, True], ids=["no-sidecars", "wal"])
def test_repeated_runtime_reads_admit_once_per_owned_handle(
    runtime: LocalWorkflowRuntime, readers: dict[str, _ReaderCalls],
    role: str, page_size: int, with_wal: bool,
) -> None:
    path = runtime.ledger_path if role == "ledger" else runtime.history_path
    _make_database(path, role, page_size)
    writer = None
    if with_wal:
        connect = connect_ledger_writer if role == "ledger" else connect_history_writer
        writer = connect(path)
        writer.execute("PRAGMA user_version = 99")
        assert Path(f"{path}-wal").stat().st_size > 0
    else:
        assert not Path(f"{path}-wal").exists()
        assert not Path(f"{path}-shm").exists()
    try:
        for _ in range(3):
            for read in _reads(runtime, role):
                read()
            assert readers[role].admissions == [path]
            assert len(readers[role].opened) == 1
            assert readers[role].closed == []
            assert not readers[role].opened[0]._connection.in_transaction

        runtime.close()
        assert readers[role].closed == readers[role].opened
        with closing(LocalWorkflowRuntime(runtime.ledger_path, runtime.history_path)) as reopened:
            _reads(reopened, role)[0]()
            assert readers[role].admissions == [path, path]
        assert readers[role].closed == readers[role].opened

        repository_type = LedgerRepository if role == "ledger" else HistoryRepository
        with repository_type(path):
            assert readers[role].admissions == [path, path, path]
    finally:
        runtime.close()
        if writer is not None:
            writer.close()


def test_service_history_summary_and_pages_share_one_admitted_reader(
    tmp_path: Path, readers: dict[str, _ReaderCalls],
) -> None:
    history = tmp_path / "history.db"
    _seed_history(history)
    with NamiSyncService(tmp_path / "ledger.db", history) as service:
        assert service.get_history_summary("reader-run").run_token == "reader-run"
        after = 0
        sequences = []
        for _ in range(3):
            page = service.get_history_events("reader-run", after_seq=after, limit=2)
            sequences.extend(event.sequence for event in page.events)
            after = page.next_after_seq
        assert sequences == [1, 2, 3, 4, 5]
        assert not page.has_more
        assert service.get_history_items("reader-run").items == ()
        assert len(service.list_history()) == 1
        assert readers["history"].admissions == [history]
    assert readers["history"].closed == readers["history"].opened


def test_retained_ledger_reader_observes_later_commits(
    runtime: LocalWorkflowRuntime, readers: dict[str, _ReaderCalls],
) -> None:
    source = file_stat(identity_index=51)
    target = file_stat(identity_index=52, volume_serial="target-serial")
    noop = operation(
        OperationKind.NOOP, source=source, target=target, intended=target,
        reason=OperationReason.METADATA_MATCH,
    )
    setup = setup_recorder(runtime.ledger_path, plan((noop,)))
    try:
        assert runtime.list_inventory(setup.target_location_id) == ()
        setup.run.record_noop(noop.op_id, source, target)
        rows = runtime.list_inventory(setup.target_location_id)
        assert len(rows) == 1
        assert rows[0].observed == target
        assert readers["ledger"].admissions == [runtime.ledger_path]
        assert not readers["ledger"].opened[0]._connection.in_transaction
    finally:
        setup.recorder.close()


def test_retained_history_reader_ends_each_request_transaction(
    runtime: LocalWorkflowRuntime, readers: dict[str, _ReaderCalls],
) -> None:
    record = _record()
    with HistoryStore(runtime.history_path, clock=FakeClock()) as store:
        observer = store.observer(record, HistoryContext("reader-run", "host"))
        observer.on_event(_event(record, 1))
        observer.flush()
        first = runtime.get_history_events("reader-run")
        observer.on_event(_event(record, 2))
        observer.flush()
        second = runtime.get_history_events("reader-run", after_seq=first.next_after_seq)
        assert [event.sequence for event in first.events] == [1]
        assert [event.sequence for event in second.events] == [2]
        assert second.through_seq == 2
        assert readers["history"].admissions == [runtime.history_path]
        assert not readers["history"].opened[0]._connection.in_transaction


@pytest.mark.parametrize("role", ["ledger", "history"])
def test_failed_reader_admission_leaves_no_handle_and_retry_admits_fully(
    runtime: LocalWorkflowRuntime, readers: dict[str, _ReaderCalls], role: str,
) -> None:
    path = runtime.ledger_path if role == "ledger" else runtime.history_path
    path.write_bytes(b"not a database")
    with pytest.raises(contracts_module.DatabaseDamagedError):
        _read(runtime, role)
    assert readers[role].opened == []
    assert readers[role].closed == []
    path.unlink()
    initialize = initialize_ledger if role == "ledger" else initialize_history
    initialize(path)
    assert _read(runtime, role) == ()
    assert readers[role].admissions == [path, path]
    assert len(readers[role].opened) == 1


@pytest.mark.parametrize("role", ["ledger", "history"])
def test_post_open_contract_refusal_closes_the_allocated_connection_before_retry(
    runtime: LocalWorkflowRuntime, readers: dict[str, _ReaderCalls],
    monkeypatch: pytest.MonkeyPatch, role: str,
) -> None:
    path = runtime.ledger_path if role == "ledger" else runtime.history_path
    _make_database(path, role)
    owner = repositories_module if role == "ledger" else history_module
    validate_name = f"validate_{role}_reader_contract"
    connect = contracts_module.DatabaseConnectionOwner.open_reader
    validate = getattr(owner, validate_name)
    connections = []
    failure = SchemaResetRequired("post-open contract refusal")
    refused = False

    def track_connection(database, *args, **kwargs):
        connection = connect(database, *args, **kwargs)
        connections.append(connection)
        return connection

    def refuse_once(connection) -> None:
        nonlocal refused
        if not refused:
            refused = True
            raise failure
        validate(connection)

    monkeypatch.setattr(contracts_module.DatabaseConnectionOwner, "open_reader", track_connection)
    monkeypatch.setattr(owner, validate_name, refuse_once)
    with pytest.raises(SchemaResetRequired) as raised:
        _read(runtime, role)
    assert raised.value is failure
    assert readers[role].opened == []
    assert len(connections) == 1
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        connections[0].execute("SELECT 1")
    _read(runtime, role)
    assert len(connections) == 2
    assert readers[role].admissions == [path]
    assert len(readers[role].opened) == 1


@pytest.mark.parametrize("role", ["ledger", "history"])
def test_new_runtime_refuses_an_incompatible_database_after_prior_owner_closed(
    runtime: LocalWorkflowRuntime, readers: dict[str, _ReaderCalls], role: str,
) -> None:
    path = runtime.ledger_path if role == "ledger" else runtime.history_path
    _make_database(path, role)
    _read(runtime, role)
    runtime.close()
    with closing(sqlite3.connect(path, isolation_level=None)) as writer:
        writer.execute(
            "UPDATE schema_metadata SET value = 'incompatible' WHERE key = 'format.numeric'"
        )
    before = path.read_bytes()
    with closing(LocalWorkflowRuntime(runtime.ledger_path, runtime.history_path)) as reopened:
        with pytest.raises(SchemaResetRequired):
            _read(reopened, role)
    assert readers[role].admissions == [path, path]
    assert len(readers[role].opened) == 1
    assert readers[role].closed == readers[role].opened
    assert path.read_bytes() == before


def test_missing_history_does_not_create_or_cache_an_absent_database(
    runtime: LocalWorkflowRuntime, readers: dict[str, _ReaderCalls],
) -> None:
    assert runtime.list_history() == ()
    for read in _reads(runtime, "history")[1:]:
        with pytest.raises(KeyError, match="reader-run"):
            read()
    assert not runtime.history_path.exists()
    assert readers["history"].admissions == []
    _seed_history(runtime.history_path)
    assert len(runtime.list_history()) == 1
    assert readers["history"].admissions == [runtime.history_path]


def test_closed_runtime_refuses_history_even_when_database_is_absent(
    runtime: LocalWorkflowRuntime, readers: dict[str, _ReaderCalls],
) -> None:
    runtime.close()
    for read in _reads(runtime, "history"):
        with pytest.raises(RuntimeError, match="workflow runtime is closed"):
            read()
    assert readers["history"].admissions == []


@pytest.mark.parametrize("role", ["ledger", "history"])
def test_reader_lock_covers_the_whole_query(
    runtime: LocalWorkflowRuntime, readers: dict[str, _ReaderCalls],
    monkeypatch: pytest.MonkeyPatch, role: str,
) -> None:
    path = runtime.ledger_path if role == "ledger" else runtime.history_path
    _make_database(path, role)
    repository_type = LedgerRepository if role == "ledger" else HistoryRepository
    method_name = "get_inventory" if role == "ledger" else "list_summaries"
    original = getattr(repository_type, method_name)
    entered = Event()
    second_entered = Event()
    release = Event()
    count_lock = Lock()
    count = 0
    attempted = _observe_second_lock_attempt(runtime, role, monkeypatch)

    def blocked(repository, *args, **kwargs):
        nonlocal count
        with count_lock:
            count += 1
            ordinal = count
        if ordinal == 1:
            entered.set()
            assert release.wait(2)
        else:
            second_entered.set()
        return original(repository, *args, **kwargs)

    monkeypatch.setattr(repository_type, method_name, blocked)
    threads = [_thread(lambda: _read(runtime, role))]
    try:
        assert entered.wait(2)
        threads.append(_thread(lambda: _read(runtime, role)))
        assert attempted.wait(2)
        assert not second_entered.wait(0.1)
    finally:
        release.set()
        for thread, _, _ in threads:
            thread.join(2)
    assert all(done.is_set() and not errors for _, done, errors in threads)
    assert second_entered.is_set()
    assert len(readers[role].opened) == 1


def test_ledger_query_does_not_hold_the_history_reader_lock(
    runtime: LocalWorkflowRuntime, monkeypatch: pytest.MonkeyPatch,
) -> None:
    initialize_ledger(runtime.ledger_path)
    initialize_history(runtime.history_path)
    entered = Event()
    release = Event()
    original = LedgerRepository.get_inventory

    def blocked(repository, *args, **kwargs):
        entered.set()
        assert release.wait(2)
        return original(repository, *args, **kwargs)

    monkeypatch.setattr(LedgerRepository, "get_inventory", blocked)
    threads = [_thread(lambda: runtime.list_inventory(1))]
    try:
        assert entered.wait(2)
        threads.append(_thread(runtime.list_history))
        assert threads[-1][1].wait(2)
        assert threads[-1][2] == []
        assert not threads[0][1].is_set()
    finally:
        release.set()
        for thread, _, _ in threads:
            thread.join(2)
    assert all(done.is_set() and not errors for _, done, errors in threads)


@pytest.mark.parametrize("role", ["ledger", "history"])
def test_close_quiesces_queued_reads_and_waits_for_the_active_query(
    runtime: LocalWorkflowRuntime, readers: dict[str, _ReaderCalls],
    monkeypatch: pytest.MonkeyPatch, role: str,
) -> None:
    path = runtime.ledger_path if role == "ledger" else runtime.history_path
    _make_database(path, role)
    entered = Event()
    release = Event()
    queued = _observe_second_lock_attempt(runtime, role, monkeypatch)
    store_closed = Event()
    repository_type = LedgerRepository if role == "ledger" else HistoryRepository
    method_name = "get_inventory" if role == "ledger" else "list_summaries"
    original = getattr(repository_type, method_name)

    class Store:
        def close(self) -> None:
            store_closed.set()

    runtime._history_store = Store()

    def blocked(repository, *args, **kwargs):
        entered.set()
        assert release.wait(2)
        return original(repository, *args, **kwargs)

    monkeypatch.setattr(repository_type, method_name, blocked)
    threads = [_thread(lambda: _read(runtime, role))]
    try:
        assert entered.wait(2)
        threads.append(_thread(lambda: _read(runtime, role)))
        assert queued.wait(2)
        threads.append(_thread(runtime.close))
        assert store_closed.wait(2)
        assert not threads[2][1].wait(0.1)
    finally:
        release.set()
        for thread, _, _ in threads:
            thread.join(2)
    assert all(done.is_set() for _, done, _ in threads)
    assert threads[0][2] == []
    assert threads[2][2] == []
    assert len(threads[1][2]) == 1
    assert isinstance(threads[1][2][0], RuntimeError)
    assert str(threads[1][2][0]) == "workflow runtime is closed"
    assert len(readers[role].opened) == 1
    assert readers[role].closed == readers[role].opened


@pytest.mark.parametrize("role", ["ledger", "history"])
def test_close_waits_for_a_real_reader_constructor_and_closes_its_late_handle(
    runtime: LocalWorkflowRuntime, readers: dict[str, _ReaderCalls],
    monkeypatch: pytest.MonkeyPatch, role: str,
) -> None:
    path = runtime.ledger_path if role == "ledger" else runtime.history_path
    _make_database(path, role)
    entered = Event()
    release = Event()
    store_closed = Event()
    name = "LedgerRepository" if role == "ledger" else "HistoryRepository"
    construct = getattr(runtime_module, name)

    def blocked_constructor(*args, **kwargs):
        reader = construct(*args, **kwargs)
        entered.set()
        assert release.wait(2)
        return reader

    class Store:
        def close(self) -> None:
            store_closed.set()

    runtime._history_store = Store()
    monkeypatch.setattr(runtime_module, name, blocked_constructor)
    threads = [_thread(lambda: _read(runtime, role))]
    try:
        assert entered.wait(2)
        threads.append(_thread(runtime.close))
        assert store_closed.wait(2)
        assert not threads[1][1].wait(0.1)
        assert len(readers[role].opened) == 1
        assert readers[role].closed == []
    finally:
        release.set()
        for thread, _, _ in threads:
            thread.join(2)
    assert all(done.is_set() and not errors for _, done, errors in threads)
    assert readers[role].closed == readers[role].opened
    with pytest.raises(RuntimeError, match="workflow runtime is closed"):
        _read(runtime, role)


@pytest.mark.parametrize("role", ["ledger", "history"])
def test_failed_close_retains_ownership_and_cannot_reopen_a_partial_reader(
    runtime: LocalWorkflowRuntime, readers: dict[str, _ReaderCalls],
    monkeypatch: pytest.MonkeyPatch, role: str,
) -> None:
    initialize_ledger(runtime.ledger_path)
    initialize_history(runtime.history_path)
    runtime.list_inventory(1)
    runtime.list_history()
    reader = readers[role].opened[0]
    close = reader.close
    attempts = 0
    failure = OSError("reader close failed")

    def partial_close() -> None:
        nonlocal attempts
        attempts += 1
        close()
        if attempts == 1:
            raise failure

    monkeypatch.setattr(reader, "close", partial_close)
    with pytest.raises(OSError) as raised:
        runtime.close()
    assert raised.value is failure
    assert not runtime._closed
    for selected_role in ("ledger", "history"):
        with pytest.raises(RuntimeError, match="workflow runtime is closed"):
            _read(runtime, selected_role)
        assert len(readers[selected_role].opened) == 1
    runtime.close()
    runtime.close()
    assert runtime._closed
    assert attempts == 2
    peer = "history" if role == "ledger" else "ledger"
    assert readers[peer].closed == readers[peer].opened
    assert readers[role].closed == [reader, reader]


def test_query_failure_retires_reader_and_reopens_through_live_owner(
    runtime: LocalWorkflowRuntime, readers: dict[str, _ReaderCalls],
) -> None:
    _seed_history(runtime.history_path)
    assert len(runtime.list_history()) == 1
    with pytest.raises(KeyError, match="unknown"):
        runtime.get_history_summary("unknown")
    assert readers["history"].closed == [readers["history"].opened[0]]
    assert len(runtime.list_history()) == 1
    assert len(readers["history"].opened) == 2
    assert readers["history"].admissions == [runtime.history_path]


@pytest.mark.parametrize("close_failure", [False, True])
def test_failed_read_rollback_retires_the_open_transaction(
    runtime: LocalWorkflowRuntime, readers: dict[str, _ReaderCalls],
    monkeypatch: pytest.MonkeyPatch, close_failure: bool,
) -> None:
    initialize_history(runtime.history_path)
    runtime.list_history()
    reader = readers["history"].opened[0]
    failure = OSError("read rollback failed")
    original = HistoryRepository._end_read
    failed = False
    close = reader.close
    close_attempts = 0

    def partial_close() -> None:
        nonlocal close_attempts
        close_attempts += 1
        close()
        if close_failure and close_attempts == 1:
            raise OSError("reader retirement close failed")

    def fail_once(repository) -> None:
        nonlocal failed
        if not failed:
            failed = True
            assert repository._connection.in_transaction
            raise failure
        original(repository)

    monkeypatch.setattr(HistoryRepository, "_end_read", fail_once)
    monkeypatch.setattr(reader, "close", partial_close)
    with pytest.raises(OSError) as raised:
        runtime.get_history_summary("unknown")
    assert raised.value is failure
    assert isinstance(failure.__context__, KeyError)
    assert failure.__context__.args == ("unknown",)
    assert readers["history"].closed == [reader]
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        reader._connection.execute("SELECT 1")
    if close_failure:
        assert "runtime database reader close was incomplete" in failure.__notes__
        with pytest.raises(RuntimeError, match="workflow runtime is closed"):
            runtime.list_history()
        runtime.close()
        with closing(LocalWorkflowRuntime(runtime.ledger_path, runtime.history_path)) as reopened:
            assert reopened.list_history() == ()
        assert close_attempts == 2
    else:
        assert runtime.list_history() == ()
    assert len(readers["history"].opened) == 2
    assert readers["history"].admissions == [runtime.history_path] * (2 if close_failure else 1)


@pytest.mark.parametrize("role", ["ledger", "history"])
@pytest.mark.parametrize(
    ("query_control", "close_control"), [(False, False), (True, False), (False, True), (True, True)]
)
def test_query_and_retirement_close_failure_preserve_error_and_handle_ownership(
    runtime: LocalWorkflowRuntime, readers: dict[str, _ReaderCalls],
    monkeypatch: pytest.MonkeyPatch, role: str, query_control: bool, close_control: bool,
) -> None:
    path = runtime.ledger_path if role == "ledger" else runtime.history_path
    _make_database(path, role)
    _read(runtime, role)
    reader = readers[role].opened[0]
    close = reader.close
    query_error = KeyboardInterrupt() if query_control else ValueError("query failed")
    close_error = SystemExit(23) if close_control else OSError("close failed")
    attempts = 0

    def failed_query(*args, **kwargs):
        raise query_error

    def partial_close() -> None:
        nonlocal attempts
        attempts += 1
        close()
        if attempts == 1:
            raise close_error

    repository_type = LedgerRepository if role == "ledger" else HistoryRepository
    method_name = "get_inventory" if role == "ledger" else "list_summaries"
    monkeypatch.setattr(repository_type, method_name, failed_query)
    monkeypatch.setattr(reader, "close", partial_close)
    expected = close_error if close_control and not query_control else query_error
    with pytest.raises(type(expected)) as raised:
        _read(runtime, role)
    assert raised.value is expected
    if expected is query_error:
        assert "runtime database reader close was incomplete" in expected.__notes__
    else:
        assert expected.__cause__ is query_error
    with pytest.raises(RuntimeError, match="workflow runtime is closed"):
        _read(runtime, role)
    assert len(readers[role].opened) == 1
    assert readers[role].closed == [reader]
    runtime.close()
    assert attempts == 2
    assert readers[role].closed == [reader, reader]


def test_quiescing_runtime_cannot_recreate_history_writer_after_close_failure(
    runtime: LocalWorkflowRuntime, monkeypatch: pytest.MonkeyPatch,
) -> None:
    attempts = 0

    class Store:
        def close(self) -> None:
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise OSError("writer close failed")

    store = Store()
    runtime._history_store = store
    with pytest.raises(OSError, match="writer close failed"):
        runtime.close()
    assert not runtime._closed
    assert runtime._history_store is store
    with pytest.raises(RuntimeError, match="workflow runtime is closed"):
        runtime._ensure_history_store(())
    runtime.close()
    assert attempts == 2
    assert runtime._history_store is None


def test_reader_close_failure_cannot_recreate_a_successfully_closed_history_store(
    runtime: LocalWorkflowRuntime, readers: dict[str, _ReaderCalls],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    initialize_ledger(runtime.ledger_path)
    runtime.list_inventory(1)
    reader = readers["ledger"].opened[0]
    close = reader.close
    attempts = 0
    stores_closed = []

    class Store:
        def close(self) -> None:
            stores_closed.append(self)

    store = Store()
    runtime._history_store = store

    def partial_close() -> None:
        nonlocal attempts
        attempts += 1
        close()
        if attempts == 1:
            raise OSError("reader close failed")

    def forbidden_store(*args, **kwargs):
        raise AssertionError("quiescing runtime recreated a history writer")

    monkeypatch.setattr(reader, "close", partial_close)
    monkeypatch.setattr(runtime_module, "HistoryStore", forbidden_store)
    with pytest.raises(OSError, match="reader close failed"):
        runtime.close()
    assert runtime._history_store is None
    with pytest.raises(RuntimeError, match="workflow runtime is closed"):
        runtime._ensure_history_store(())
    assert not runtime.history_path.exists()
    runtime.close()
    assert stores_closed == [store]
    assert attempts == 2
