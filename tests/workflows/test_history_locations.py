"""History run summaries show a location subject only from the run's own ledger (M2-B6)."""

from __future__ import annotations

import os
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from namisync.core.session import OperationResult, SessionId, SessionRecord, SessionState
from namisync.db.history import HistoryContext, HistoryStore
from namisync.db.repositories import LedgerRepository
from namisync.db.schema import initialize_history, initialize_ledger
from namisync.dispatcher import Dispatcher, InProcessResourceLockProvider
from namisync.interfaces.service import _workflow_registry
from namisync.workflows import HistoryLocationView, LocalWorkflowRuntime
from namisync.workflows.inventory import InventoryRequest
from namisync.workflows.runtime import INVENTORY_KIND

from _db_fixtures import NOW, FakeClock, replace_ledger_instance, stored_ledger_instance
from _inventory_fixtures import _wait_for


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
    _record(history, _token(5), "AC4C5542:NTFS:Photos:2026", instance=instance)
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


def _shown_subjects(tmp_path: Path, subjects: list[str], *, ledger_readable: bool = True):
    ledger, history = _databases(tmp_path)
    instance = stored_ledger_instance(ledger)
    for index, subject in enumerate(subjects, start=1):
        _record(history, _token(index), subject, instance=instance)
    if not ledger_readable:
        ledger.write_bytes(b"not a database" * 100)
    shown = _summaries(ledger, history)
    return [shown[_token(index)][1] for index in range(1, len(subjects) + 1)]


def test_a_volume_key_subject_shows_the_place_the_run_recorded(tmp_path: Path) -> None:
    recorded = _shown_subjects(tmp_path, [
        "AC4C5542:NTFS:Photos",
        r"5E36F328:NTFS:Users\me\loc4",
        "5E36F328:REFS:.",
        "5e36f328:UNKNOWN:Caf\u00e9\\\u202eevil<b>",
    ])

    # Display only, from the subject alone: no ledger id and no lookup.
    assert recorded == [
        HistoryLocationView("recorded", None, "Photos on volume AC4C5542", None),
        HistoryLocationView("recorded", None, r"Users\me\loc4 on volume 5E36F328", None),
        HistoryLocationView("recorded", None, "the root of volume 5E36F328", None),
        HistoryLocationView("recorded", None, "Caf\u00e9\\\u202eevil<b> on volume 5e36f328", None),
    ]


def test_a_volume_key_subject_needs_no_ledger(tmp_path: Path) -> None:
    assert _shown_subjects(tmp_path, ["AC4C5542:NTFS:Photos"], ledger_readable=False) == [
        HistoryLocationView("recorded", None, "Photos on volume AC4C5542", None),
    ]


@pytest.mark.parametrize("subject", (
    "Photos",  # no volume key
    ":NTFS:Photos",  # no serial
    "AC4C5542::Photos",  # no filesystem
    "AC4C5542:NTFS:",  # the encoder writes the root as "."
    "AC:4C5542:NTFS:Photos",  # a colon in the key: which part is the serial?
    r"AC4C5542:NTFS:..\Photos",
    r"AC4C5542:NTFS:\Photos",
    "AC4C5542:NTFS:Photos/2026",  # not the canonical separator
    r"AC4C5542:NTFS:Photos\\2026",
    "AC4C5542:NTFS:Photos.",
    "AC4C5542:NTFS:CON",
    "AC4C5542:NTFS:a\x00b",
    "A" * 261 + ":NTFS:Photos",  # a serial past the volume text bound
    "AC4C5542:NTFS:" + "\\".join(["p" * 200] * 164),  # past the path bound
    "AC4C5542:NTFS:" + "\\".join(["p" * 254] * 128) + "\\" + "q" * 120,  # text past it
))
def test_a_subject_that_does_not_decode_stays_without_an_id(tmp_path: Path, subject: str) -> None:
    assert _shown_subjects(tmp_path, [subject]) == [
        HistoryLocationView("unavailable", None, None, "no-id"),
    ]


@pytest.mark.skipif(os.name != "nt", reason="native volume identity is Windows-only")
def test_a_run_started_from_a_folder_path_shows_where_it_recorded(tmp_path: Path) -> None:
    root = tmp_path / "managed"
    root.mkdir()
    (root / "a.txt").write_bytes(b"a")
    runtime = LocalWorkflowRuntime(
        tmp_path / "ledger.db", tmp_path / "history.db",
        clock=FakeClock(), host_key="host", host_name="Host",
    )
    dispatcher = Dispatcher(
        _workflow_registry(runtime), lock_provider=InProcessResourceLockProvider(),
        clock=FakeClock(), audit_observer_factory=runtime.audit_observer,
    )
    try:
        # A path request, as the CLI sends one, binds no ledger id.
        request = InventoryRequest("from-a-folder-path", root_path=str(root))
        binding = runtime.prepare_inventory(request).checkpoint.binding
        assert binding.location_id is None
        session_id = dispatcher.submit(INVENTORY_KIND, request)
        _wait_for(dispatcher, session_id, SessionState.COMPLETED)
        summary = runtime.get_history_summary("from-a-folder-path")
    finally:
        assert dispatcher.shutdown().complete
        runtime.close()

    volume, relative = binding.volume_id, binding.volume_relative_path
    assert relative and str(root).endswith(relative)
    assert summary.subject_id == f"{volume.serial}:{volume.fs_type}:{relative}"
    assert summary.subject_location == HistoryLocationView(
        "recorded", None, f"{relative} on volume {volume.serial}", None)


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
