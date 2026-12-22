from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import timedelta
from pathlib import Path

import pytest

from namisync.core.events import CORE_EVENT_SCHEMA_VERSION, Envelope, ItemOutcome
from namisync.core.evidence import Outcome, RecordingStatus
from namisync.core.session import OperationResult, SessionId, SessionRecord, SessionState
from namisync.db.claims import hold_maintenance_claims
from namisync.db.history import HistoryContext, HistoryRepository, HistoryStore
from namisync.db.maintenance import backup_database, restore_database
from namisync.db.schema import initialize_history, initialize_ledger
from namisync.workflows import LocalWorkflowRuntime, RunScope, RunScopeRefusal
from namisync.workflows import execution_review
from namisync.workflows import runtime as runtime_module

from _db_fixtures import NOW, FakeClock, stored_ledger_instance


def _record_run(
    history: Path,
    run_token: str,
    items: tuple[ItemOutcome, ...],
    *,
    ledger_instance_id: str,
    activity_kind: str = "sync",
    finalize: bool = True,
    audit: RecordingStatus = RecordingStatus.OK,
) -> None:
    record = SessionRecord(
        SessionId("d" * 32), "sync-execution", SessionState.PENDING, (),
        b"payload", True, 1, NOW,
    )
    with HistoryStore(history, clock=FakeClock()) as store:
        observer = store.observer(
            record,
            HistoryContext(
                run_token, "host", activity_kind=activity_kind,
                source_context=r"C:\source", target_context=r"D:\target",
                ledger_instance_id=ledger_instance_id,
            ),
        )
        for sequence, item in enumerate(items, start=1):
            observer.on_event(
                Envelope(record.session_id, sequence, NOW, CORE_EVENT_SCHEMA_VERSION, item)
            )
        if finalize:
            observer.finalize(OperationResult(SessionState.COMPLETED, audit=audit, items=items))
        else:
            observer.flush()


def _record_ledger_run(
    ledger: Path,
    run_token: str,
    *,
    operations: tuple[tuple[str, str], ...] = (),
    finished: bool = True,
) -> int:
    """Record one sync run in the ledger, writing a target location; return its id."""

    at = NOW.isoformat()
    with closing(sqlite3.connect(ledger)) as connection, connection:
        connection.execute(
            "INSERT INTO volumes (serial, fs_type, first_seen_at, last_seen_at) "
            "VALUES ('SERIAL', 'NTFS', ?, ?)", (at, at),
        )
        location_id = connection.execute(
            "INSERT INTO locations (volume_id, volume_relative_path, "
            "volume_relative_path_key, created_at, last_seen_at) "
            "VALUES (1, 'target', 'target', ?, ?)", (at, at),
        ).lastrowid
        connection.execute(
            "INSERT INTO hosts (host_key, display_name, first_seen_at, last_seen_at) "
            "VALUES ('host', 'host', ?, ?)", (at, at),
        )
        run_id = connection.execute(
            "INSERT INTO runs (run_token, activity_kind, host_id, target_location_id, "
            "started_at, recording_status, start_payload_hash, finish_payload_hash) "
            "VALUES (?, 'sync', 1, ?, ?, 'ok', x'00', ?)",
            (run_token, location_id, at, b"\x01" if finished else None),
        ).lastrowid
        for index, (kind, outcome) in enumerate(operations):
            connection.execute(
                "INSERT INTO operations (run_id, op_token, kind, target_rel_path, "
                "outcome, recorded_at, payload_hash) VALUES (?, ?, ?, ?, ?, ?, x'00')",
                (run_id, f"op-{index}", kind, f"f{index}.txt", outcome, at),
            )
    return int(location_id)


def _runtime_scope(ledger: Path, history: Path, run_token: str) -> RunScope:
    with closing(LocalWorkflowRuntime(ledger, history)) as runtime:
        return runtime.resolve_run_scope(run_token)


def _databases(tmp_path: Path) -> tuple[Path, Path]:
    ledger = tmp_path / "ledger.db"
    history = tmp_path / "history.db"
    initialize_ledger(ledger)
    initialize_history(history)
    return ledger, history


def _copies(*paths: str) -> tuple[ItemOutcome, ...]:
    return tuple(
        ItemOutcome(f"{index:032x}", "copy", path, Outcome.SUCCEEDED)
        for index, path in enumerate(paths, start=1)
    )


def test_run_scope_is_exactly_the_successful_copy_update_and_move_update_targets(
    tmp_path: Path,
) -> None:
    ledger, history = _databases(tmp_path)
    outcomes = (
        ("copy", r"sub\Copied.txt", Outcome.SUCCEEDED),
        ("update", "updated.txt", Outcome.SUCCEEDED),
        ("move_update", "moved-and-updated.txt", Outcome.SUCCEEDED),
        ("copy", "failed.txt", Outcome.FAILED),
        ("copy", "blocked.txt", Outcome.BLOCKED),
        ("move", "moved.txt", Outcome.SUCCEEDED),
        ("recase", "RECASED.txt", Outcome.SUCCEEDED),
        ("trash", "trashed.txt", Outcome.SUCCEEDED),
        ("noop", "same.txt", Outcome.SKIPPED),
        ("mkdir", "folder", Outcome.SUCCEEDED),
    )
    items = tuple(
        ItemOutcome(f"{index:032x}", kind, path, outcome)
        for index, (kind, path, outcome) in enumerate(outcomes, start=1)
    )
    _record_run(history, "run", items, ledger_instance_id=stored_ledger_instance(ledger))
    location_id = _record_ledger_run(ledger, "run")

    scope = _runtime_scope(ledger, history, "run")

    assert scope == RunScope(
        "run", None, "sync", r"D:\target", location_id,
        ("moved-and-updated.txt", r"sub\Copied.txt", "updated.txt"),
    )


def test_run_scope_refuses_a_run_history_marks_as_another_ledgers(tmp_path: Path) -> None:
    ledger, history = _databases(tmp_path)
    _record_run(history, "elsewhere", _copies("a.txt"), ledger_instance_id="e" * 32)

    scope = _runtime_scope(ledger, history, "elsewhere")

    assert scope.refusal is RunScopeRefusal.EARLIER_LEDGER
    assert scope.copied_paths == ()
    assert scope.location_id is None
    assert scope.history_copies is None


def test_run_scope_refuses_a_run_whose_location_the_ledger_did_not_record(
    tmp_path: Path,
) -> None:
    ledger, history = _databases(tmp_path)
    _record_run(history, "pathless", _copies("a.txt"), ledger_instance_id=stored_ledger_instance(ledger))

    scope = _runtime_scope(ledger, history, "pathless")

    # History's target text alone never names where to verify.
    assert scope == RunScope(
        "pathless", RunScopeRefusal.TARGET_UNRECORDED, "sync", r"D:\target"
    )


def test_run_scope_refuses_more_copies_than_one_verify_selects_and_counts_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ledger, history = _databases(tmp_path)
    _record_run(
        history, "large", _copies("a.txt", "b.txt", "B.TXT", "c.txt"),
        ledger_instance_id=stored_ledger_instance(ledger),
    )
    location_id = _record_ledger_run(ledger, "large")
    monkeypatch.setattr(execution_review, "INTEGRITY_CANDIDATE_ROW_LIMIT", 2)
    monkeypatch.setattr(runtime_module, "INTEGRITY_CANDIDATE_ROW_LIMIT", 2)

    scope = _runtime_scope(ledger, history, "large")

    # Distinct target paths, as a selected scope would count them; none dropped.
    assert scope == RunScope(
        "large", RunScopeRefusal.TOO_MANY_COPIES, "sync", r"D:\target", location_id,
        history_copies=3, copy_limit=2,
    )


@pytest.mark.parametrize("finalize", (True, False), ids=("degraded", "history-unfinished"))
def test_run_scope_counts_the_ledgers_copy_like_successes_for_an_incomplete_history(
    tmp_path: Path, finalize: bool
) -> None:
    ledger, history = _databases(tmp_path)
    _record_run(
        history, "partial", _copies("a.txt"),
        ledger_instance_id=stored_ledger_instance(ledger),
        finalize=finalize, audit=RecordingStatus.DEGRADED,
    )
    location_id = _record_ledger_run(
        ledger, "partial",
        operations=(
            ("copy", "succeeded"),
            ("update", "succeeded"),
            ("move_update", "succeeded"),
            ("move", "succeeded"),
            ("trash", "succeeded"),
            ("noop", "skipped"),
        ),
    )

    scope = _runtime_scope(ledger, history, "partial")

    assert scope == RunScope(
        "partial", RunScopeRefusal.DEGRADED_AUDIT, "sync", r"D:\target", location_id,
        history_copies=1, run_copies=3, history_finished=finalize,
    )
    assert not scope.history_holds_every_copy


def test_run_scope_never_narrows_when_a_restore_undoes_pruning_during_the_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    ledger, history = _databases(tmp_path)
    noop = ItemOutcome("a" * 32, "noop", "same.txt", Outcome.SUCCEEDED)
    _record_run(
        history, "run", (noop, *_copies("first.txt", "second.txt")),
        ledger_instance_id=stored_ledger_instance(ledger),
    )
    _record_ledger_run(ledger, "run")
    with hold_maintenance_claims(ledger, history) as claims:
        backup = backup_database(history, history=True, claim=claims.history, now=NOW)
    later = NOW + timedelta(days=40)
    with closing(LocalWorkflowRuntime(ledger, history, clock=FakeClock(later))) as runtime:
        runtime.commit_prune(runtime.review_prune().token)
    copied = ("first.txt", "second.txt")
    assert _runtime_scope(ledger, history, "run").copied_paths == copied
    read = HistoryRepository.get_item_page

    def restore_first(reader, *args, **kwargs):
        monkeypatch.setattr(HistoryRepository, "get_item_page", read)
        with hold_maintenance_claims(ledger, history) as claims:
            restore_database(
                history, backup, history=True, claim=claims.history, now=later, other=ledger,
            )
        return read(reader, *args, **kwargs)

    monkeypatch.setattr(HistoryRepository, "get_item_page", restore_first)
    with pytest.raises(RuntimeError, match="Nothing was verified. Run the command again"):
        _runtime_scope(ledger, history, "run")
    assert _runtime_scope(ledger, history, "run").copied_paths == copied
