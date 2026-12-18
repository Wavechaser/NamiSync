"""History run summaries show a location subject only from the run's own ledger (M2-B6)."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from namisync.core.session import OperationResult, SessionId, SessionRecord, SessionState
from namisync.db.history import HistoryContext, HistoryStore
from namisync.db.repositories import LedgerRepository
from namisync.db.schema import initialize_history, initialize_ledger
from namisync.workflows import HistoryLocationView, LocalWorkflowRuntime

from _db_fixtures import NOW, FakeClock, replace_ledger_instance, stored_ledger_instance


def _databases(tmp_path: Path) -> tuple[Path, Path]:
    ledger, history = tmp_path / "ledger.db", tmp_path / "history.db"
    initialize_ledger(ledger)
    initialize_history(history)
    return ledger, history


def _location(
    ledger: Path, relative: str, *, mount: str | None = "E:\\", serial: str | None = None,
) -> int:
    """One ledger location on its own volume, last mounted at ``mount``."""

    at = NOW.isoformat()
    with closing(sqlite3.connect(ledger)) as connection, connection:
        volume = connection.execute(
            "INSERT INTO volumes (serial, fs_type, device_id, first_seen_at, last_seen_at) "
            "VALUES (coalesce(?, lower(hex(randomblob(4)))), 'NTFS', ?, ?, ?)",
            (serial, mount, at, at),
        ).lastrowid
        return int(connection.execute(
            "INSERT INTO locations (volume_id, volume_relative_path, "
            "volume_relative_path_key, created_at, last_seen_at) VALUES (?, ?, ?, ?, ?)",
            (volume, relative, relative.casefold(), at, at),
        ).lastrowid)


def _record(history: Path, token: str, subject: str | None, *, instance: str,
            kind: str = "inventory") -> None:
    record = SessionRecord(
        SessionId(token[::-1]), "inventory", SessionState.PENDING, (), b"payload", True, 1, NOW,
    )
    with HistoryStore(history, clock=FakeClock()) as store:
        observer = store.observer(record, HistoryContext(
            token, "host", activity_kind=kind,
            subject_kind=None if subject is None else "location", subject_id=subject,
            ledger_instance_id=instance,
        ))
        observer.finalize(OperationResult(SessionState.COMPLETED))


def _token(index: int) -> str:
    return f"{index:032x}"


def _summaries(ledger: Path, history: Path) -> dict[str, object]:
    with closing(LocalWorkflowRuntime(ledger, history)) as runtime:
        page = runtime.list_history_page(256)
        single = {run.run_token: runtime.get_history_summary(run.run_token) for run in page.runs}
        listed = runtime.list_history(256)
    assert listed == page.runs
    # One rule for a page and for a single run.
    assert {run.run_token: run for run in page.runs} == single
    return {token: (run.ledger_membership, run.subject_location) for token, run in single.items()}


def test_a_current_run_shows_where_its_location_was_last_mounted(tmp_path: Path) -> None:
    ledger, history = _databases(tmp_path)
    instance = stored_ledger_instance(ledger)
    photos = _location(ledger, r"Photos\2026")
    root = _location(ledger, "", mount="F:\\")
    unmounted = _location(ledger, "Archive", mount=None)
    _record(history, _token(1), str(photos), instance=instance, kind="verify")
    _record(history, _token(2), str(root), instance=instance)
    _record(history, _token(3), str(unmounted), instance=instance)
    _record(history, _token(4), "999", instance=instance)
    _record(history, _token(5), "AC4C5542:NTFS:Photos", instance=instance)
    _record(history, _token(6), f"0{photos}", instance=instance)
    _record(history, _token(7), str(2**63), instance=instance)
    _record(history, _token(8), None, instance=instance, kind="sync")
    # Subject text is bounded before it is read as a number.
    _record(history, _token(9), "9" * 5000, instance=instance)
    # A ledger row that does not decode costs only its own run's location.
    damaged = _location(ledger, "Damaged", serial="")
    _record(history, _token(10), str(damaged), instance=instance)

    shown = _summaries(ledger, history)

    assert shown == {
        _token(1): ("current", HistoryLocationView("resolved", str(photos), r"E:\Photos\2026", None)),
        _token(2): ("current", HistoryLocationView("resolved", str(root), "F:\\", None)),
        _token(3): ("current", HistoryLocationView("unavailable", str(unmounted), None, "no-path")),
        _token(4): ("current", HistoryLocationView("unavailable", "999", None, "not-in-ledger")),
        # Only a canonical ledger id is looked up, never a path or a near-id.
        _token(5): ("current", HistoryLocationView("unavailable", None, None, "no-id")),
        _token(6): ("current", HistoryLocationView("unavailable", None, None, "no-id")),
        _token(7): ("current", HistoryLocationView("unavailable", None, None, "no-id")),
        _token(8): ("current", None),
        _token(9): ("current", HistoryLocationView("unavailable", None, None, "no-id")),
        _token(10): ("current",
                     HistoryLocationView("unavailable", str(damaged), None, "location-unreadable")),
    }


def test_a_run_of_another_ledger_is_never_resolved_against_this_one(tmp_path: Path) -> None:
    ledger, history = _databases(tmp_path)
    location = _location(ledger, "Photos")
    _record(history, _token(1), str(location), instance=stored_ledger_instance(ledger))
    # A restore issues a new instance: the same id may now name another place.
    replace_ledger_instance(ledger)
    _record(history, _token(2), str(location), instance=stored_ledger_instance(ledger))

    shown = _summaries(ledger, history)

    assert shown[_token(1)] == (
        "earlier", HistoryLocationView("unavailable", str(location), None, "earlier-ledger"))
    assert shown[_token(2)] == (
        "current", HistoryLocationView("resolved", str(location), r"E:\Photos", None))


def test_an_unreadable_ledger_leaves_history_readable_and_locations_unavailable(
    tmp_path: Path,
) -> None:
    ledger, history = _databases(tmp_path)
    location = _location(ledger, "Photos")
    _record(history, _token(1), str(location), instance=stored_ledger_instance(ledger))
    ledger.write_bytes(b"not a database" * 100)

    assert _summaries(ledger, history) == {
        _token(1): ("unknown",
                    HistoryLocationView("unavailable", str(location), None, "ledger-unavailable")),
    }


@pytest.mark.parametrize("runs", (1, 25, 256))
def test_a_page_reads_the_ledger_once_whatever_its_size(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, runs: int,
) -> None:
    ledger, history = _databases(tmp_path)
    instance = stored_ledger_instance(ledger)
    for index in range(1, runs + 1):
        _record(history, _token(index), str(_location(ledger, f"L{index}")), instance=instance)
    reads: list[int] = []
    statements: list[str] = []
    lookup = LedgerRepository.ledger_lineage_with_locations

    def counted(self, location_ids):
        ids = tuple(location_ids)
        reads.append(len(ids))
        self._connection.set_trace_callback(statements.append)
        try:
            return lookup(self, ids)
        finally:
            self._connection.set_trace_callback(None)

    monkeypatch.setattr(LedgerRepository, "ledger_lineage_with_locations", counted)
    with closing(LocalWorkflowRuntime(ledger, history)) as runtime:
        page = runtime.list_history_page(runs)

    assert len(page.runs) == runs
    assert all(run.subject_location.state == "resolved" for run in page.runs)
    assert reads == [runs]
    # One snapshot: the lineage's two reads and one bounded location query.
    assert sum("FROM locations" in statement for statement in statements) == 1
    assert statements[0] == "BEGIN" and statements[-1] == "ROLLBACK"


def test_the_lineage_location_read_is_bounded(tmp_path: Path) -> None:
    ledger, _ = _databases(tmp_path)
    with closing(LedgerRepository(ledger)) as repository:
        with pytest.raises(ValueError):
            repository.ledger_lineage_with_locations(range(1, 258))
        with pytest.raises(ValueError):
            repository.ledger_lineage_with_locations((0,))
        lineage, locations = repository.ledger_lineage_with_locations(range(1, 257))
    assert lineage.instance_id == stored_ledger_instance(ledger) and locations == {}
