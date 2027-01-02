from __future__ import annotations

from contextlib import closing
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
import sqlite3

import pytest

import namisync.db.recorder as recorder_module
import namisync.db.repositories as repository_module
from namisync.core.evidence import Provenance
from namisync.core.integrity import (
    InventoryVerificationState,
    IntegrityMode,
    IntegrityRecordCommand,
    InventoryState,
    RecordDisposition,
    VerificationInvalidationCommand,
    VerificationInvalidationReason,
)
from namisync.core.models import (
    DirRecord,
    EntryKind,
    FileRecord,
    ScanScope,
    UnsupportedReason,
    UnsupportedRecord,
)
from namisync.core.pathing import normalize_relative_path
from namisync.core.recording import (
    InventoryCommand,
    InventoryVisibilityAction,
    InventoryVisibilityCommand,
)
from namisync.db.connections import (
    QUERY_SUBJECT_BATCH_SIZE,
    connect_ledger_reader,
    connect_ledger_writer,
)
from namisync.db.repositories import LedgerRepository
from namisync.db.writer import RecordingError
from namisync.workflows.views import inventory_row_view

from _db_fixtures import NOW, _file, _scan, attestation, plan, setup_recorder


class _ParameterRecordingConnection:
    def __init__(
        self,
        connection: sqlite3.Connection,
        calls: list[tuple[str, tuple[object, ...]]],
    ) -> None:
        self._connection = connection
        self._calls = calls

    def execute(
        self, statement: str, parameters: tuple[object, ...] = ()
    ) -> sqlite3.Cursor:
        self._calls.append((statement, tuple(parameters)))
        return self._connection.execute(statement, parameters)

    def __getattr__(self, name: str) -> object:
        return getattr(self._connection, name)


def _unsupported(path: str) -> UnsupportedRecord:
    return UnsupportedRecord(
        path,
        normalize_relative_path(path),
        UnsupportedReason.ACCESS_DENIED,
    )


def _file_with_stat(path: str, stat) -> FileRecord:
    return FileRecord(
        path,
        normalize_relative_path(path),
        stat.size,
        stat.mtime_ns,
        stat.file_identity,
        stat.nlink,
        stat.metadata,
    )


@pytest.mark.parametrize("kind, size", [(EntryKind.FILE, 79_000_000), (EntryKind.FILE, None), (EntryKind.DIRECTORY, None)])
def test_unsupported_advisory_roundtrips_without_becoming_observed_stat(tmp_path: Path, kind, size) -> None:
    setup = setup_recorder(tmp_path / "ledger.db", plan(()))
    record = UnsupportedRecord("cloud", "CLOUD", UnsupportedReason.PLACEHOLDER, kind, 0x400400, size)
    try:
        command = InventoryCommand(setup.source_location_id, setup.host_id,
                                   _scan(setup, (), unsupported=(record,)), "cloud-scan", NOW)
        assert setup.recorder.record_inventory(command).disposition is RecordDisposition.APPLIED
        assert setup.recorder.record_inventory(command).disposition is RecordDisposition.NOOP
        with LedgerRepository(setup.recorder.path) as repository:
            row, = repository.get_inventory(setup.source_location_id)
        assert row.entry_kind is kind
        assert row.presence.value == "unsupported"
        assert row.observed is None
        assert row.observed_attributes == 0x400400
        assert row.observed_size == size
        assert row.verification_state is InventoryVerificationState.UNVERIFIED
        with pytest.raises(RecordingError):
            setup.recorder.record_inventory(replace(command, scan=_scan(
                setup, (), unsupported=(replace(record, observed_attributes=0),),
            )))
        setup.recorder.record_inventory(replace(command, scope_token="unavailable", scan=_scan(
            setup, (), unsupported=(_unsupported("cloud"),),
        )))
        with LedgerRepository(setup.recorder.path) as repository:
            unavailable, = repository.get_inventory(setup.source_location_id)
        assert unavailable.entry_kind is None
        assert unavailable.observed_attributes is None
        assert unavailable.observed_size is None
        assert unavailable.observed is None
    finally:
        setup.recorder.close()
    # The normal cold reader admits the existing schema without a migration.
    with LedgerRepository(tmp_path / "ledger.db") as repository:
        assert repository.get_inventory(setup.source_location_id)[0].presence.value == "unsupported"


def test_unsupported_without_advisory_preserves_existing_receipt_projection() -> None:
    record = UnsupportedRecord("cloud", "CLOUD", UnsupportedReason.PLACEHOLDER, EntryKind.FILE)
    assert recorder_module._unsupported_record_projection(record) == {
        "rel_path": "cloud", "rel_path_key": "CLOUD", "reason": "placeholder", "kind": "file",
    }


@pytest.mark.parametrize("missing", [False, True])
def test_known_unsupported_directory_remains_an_integrity_skip_candidate(tmp_path: Path, missing) -> None:
    setup = setup_recorder(tmp_path / "ledger.db", plan(()))
    try:
        command = InventoryCommand(setup.source_location_id, setup.host_id, _scan(
            setup, (), unsupported=(UnsupportedRecord(
                "cloud", "CLOUD", UnsupportedReason.PLACEHOLDER,
                EntryKind.DIRECTORY, 0x400400,
            ),),
        ), "unsupported-dir", NOW)
        setup.recorder.record_inventory(command)
        if missing:
            setup.recorder.record_inventory(replace(command, scan=_scan(setup, ()), scope_token="absent"))
        with LedgerRepository(setup.recorder.path) as repository:
            for paths in ((), ("cloud",)):
                row, = repository.get_integrity_candidates(setup.source_location_id, IntegrityMode.BASELINE, path_keys=paths)
                assert row.observed is None
                assert row.entry_kind is EntryKind.DIRECTORY
                assert row.presence.value == ("missing" if missing else "unsupported")
    finally:
        setup.recorder.close()


@pytest.mark.parametrize("scope", [
    ScanScope.full(),
    ScanScope.subtrees(("p",)),
    ScanScope.subtrees((r"p\.synctrash",), selected_paths=(r"p\gone",)),
    ScanScope.selected((r"p\.synctrash", r"p\.synctrash\a", r"p\gone")),
])
def test_ignored_trash_does_not_infer_missing_from_older_inventory(tmp_path, scope):
    setup = setup_recorder(tmp_path / "ledger.db", plan(()))
    location = setup.source_location_id
    trash = r"p\.SyncTrash"
    old = _file(trash + r"\a", 1)
    gone = _file(r"p\gone", 2)
    directory = DirRecord(trash, normalize_relative_path(trash), old.mtime_ns, old.metadata, None)
    # Older subtree starts could enter even the trash at the root.
    root_trash = replace(directory, rel_path=".synctrash", rel_path_key=".SYNCTRASH")
    prior = replace(_scan(setup, (old, gone, _file(r".synctrash\run\old", 3)),
                          unsupported=(_unsupported(trash + r"\b"),)),
                    directories=(directory, root_trash))
    try:
        setup.recorder.record_inventory(InventoryCommand(location, setup.host_id, prior, "old", NOW))
        with closing(connect_ledger_reader(setup.recorder.path)) as reader:
            sql = "SELECT * FROM inventory WHERE rel_path_key <> ? ORDER BY id"
            before = reader.execute(sql, (gone.rel_path_key,)).fetchall()
            result = setup.recorder.record_inventory(InventoryCommand(
                location, setup.host_id, _scan(setup, (), scope=scope), "new", NOW,
            ))
            assert result.missing_count == 1
            assert reader.execute(sql, (gone.rel_path_key,)).fetchall() == before
        with LedgerRepository(setup.recorder.path) as repo:
            missing, = repo.get_unacknowledged_missing(location)
            assert missing.rel_path == gone.rel_path
            assert repo.get_inventory(location) == (missing,)
    finally:
        setup.recorder.close()


def test_older_trash_is_outside_inventory_pages_and_integrity_selections(tmp_path):
    setup = setup_recorder(tmp_path / "ledger.db", plan(()))
    location = setup.source_location_id
    old = _file(r"a\b\.SyncTrash\c", 1)
    kept = (_file(r"p\.synctrash", 2), _file(r"q\.synctrash2\file", 3))
    paths = tuple(f.rel_path for f in (old, *kept))
    try:
        setup.recorder.record_inventory(InventoryCommand(
            location, setup.host_id, _scan(setup, (old, *kept)), "old", NOW,
        ))
        with closing(connect_ledger_reader(setup.recorder.path)) as reader:
            ids = tuple(str(row[0]) for row in reader.execute("SELECT id FROM inventory ORDER BY id"))
        with LedgerRepository(setup.recorder.path) as repo:
            rows = repo.get_inventory(location)
            assert tuple(row.rel_path for row in rows) == paths[1:]
            assert repo.get_inventory(location, paths) == rows
            assert repo.get_inventory_by_row_ids(location, ids) == rows
            assert repo.get_stale_inventory(location, NOW) == rows
            assert not repo.inventory_exceeds(location, 2)
            assert repo.read_location_counts(location).total == 2
            assert not repo.has_rows_at_or_under(location, "A")
            page = repo.get_inventory_page(location, limit=2)
            assert page.rows == rows and not page.has_more
            for selection in ({}, {"path_keys": paths}, {"stale_before": NOW}, {"saved_row_ids": ids}):
                assert repo.get_integrity_candidates(location, IntegrityMode.VERIFY, **selection) == rows
            with pytest.raises(RuntimeError, match="another inventory location"):
                repo.get_integrity_candidates(
                    setup.target_location_id, IntegrityMode.VERIFY, saved_row_ids=ids[:1],
                )
    finally:
        setup.recorder.close()


def test_complete_inventory_over_33k_marks_missing_without_parameter_overflow(
    tmp_path: Path,
) -> None:
    setup = setup_recorder(tmp_path / "ledger.db", plan(()))
    records = tuple(_file(f"folder\\file-{index:05d}.bin", index) for index in range(33_010))
    try:
        first = setup.recorder.record_inventory(
            InventoryCommand(
                setup.source_location_id,
                setup.host_id,
                _scan(setup, records),
                "scope-1",
                NOW,
            )
        )
        assert first.disposition is RecordDisposition.APPLIED
        assert first.observed_count == 33_010
        assert first.missing_count == 0

        second = setup.recorder.record_inventory(
            InventoryCommand(
                setup.source_location_id,
                setup.host_id,
                _scan(setup, records[:1]),
                "scope-2",
                NOW,
            )
        )
        assert second.missing_count == 33_009

        connection = connect_ledger_reader(setup.recorder.path)
        try:
            counts = dict(
                connection.execute(
                    "SELECT presence, count(*) FROM inventory GROUP BY presence"
                ).fetchall()
            )
            assert counts == {"missing": 33_009, "present": 1}
        finally:
            connection.close()
    finally:
        setup.recorder.close()


def test_incomplete_and_offline_inventory_never_infer_missing(tmp_path: Path) -> None:
    setup = setup_recorder(tmp_path / "ledger.db", plan(()))
    records = (_file("a.txt", 1), _file("b.txt", 2))
    try:
        setup.recorder.record_inventory(
            InventoryCommand(
                setup.source_location_id,
                setup.host_id,
                _scan(setup, records),
                "complete",
                NOW,
            )
        )
        incomplete = setup.recorder.record_inventory(
            InventoryCommand(
                setup.source_location_id,
                setup.host_id,
                _scan(setup, records[:1], complete=False),
                "incomplete",
                NOW,
            )
        )
        offline = setup.recorder.record_inventory(
            InventoryCommand(
                setup.source_location_id,
                setup.host_id,
                _scan(setup, ()),
                "offline",
                NOW,
                online=False,
            )
        )
        assert incomplete.missing_count == 0
        assert offline.disposition is RecordDisposition.NOOP

        connection = connect_ledger_reader(setup.recorder.path)
        try:
            assert connection.execute(
                "SELECT count(*) FROM inventory WHERE presence = 'present'"
            ).fetchone()[0] == 2
        finally:
            connection.close()
    finally:
        setup.recorder.close()


def test_selected_inventory_reconciles_only_its_complete_scope(tmp_path: Path) -> None:
    setup = setup_recorder(tmp_path / "ledger.db", plan(()))
    seeded = tuple(_file(f"{name}.txt", index) for index, name in enumerate("ABCD", 1))
    try:
        setup.recorder.record_inventory(
            InventoryCommand(
                setup.source_location_id,
                setup.host_id,
                _scan(setup, seeded),
                "seed",
                NOW,
            )
        )
        selected = setup.recorder.record_inventory(
            InventoryCommand(
                setup.source_location_id,
                setup.host_id,
                _scan(
                    setup,
                    (seeded[0],),
                    scope=ScanScope.selected(("A.txt", "B.txt")),
                ),
                "selected",
                NOW,
            )
        )
        interrupted = setup.recorder.record_inventory(
            InventoryCommand(
                setup.source_location_id,
                setup.host_id,
                _scan(
                    setup,
                    (),
                    complete=False,
                    scope=ScanScope.selected(("C.txt", "D.txt")),
                ),
                "interrupted",
                NOW,
            )
        )
        with LedgerRepository(setup.recorder.path) as repository:
            rows = {
                row.rel_path: row.presence.value
                for row in repository.get_inventory(setup.source_location_id)
            }

        assert selected.missing_count == 1
        assert interrupted.missing_count == 0
        assert rows == {
            "A.txt": "present",
            "B.txt": "missing",
            "C.txt": "present",
            "D.txt": "present",
        }
    finally:
        setup.recorder.close()


@pytest.mark.parametrize("scope_kind", ("paths", "subtrees"))
@pytest.mark.parametrize(
    ("count", "batch_size"),
    tuple(
        (count, QUERY_SUBJECT_BATCH_SIZE)
        for count in (0, 1, 399, 400, 401, 801)
    )
    + ((801, 37),),
)
def test_exact_inventory_reconciliation_batches_every_absent_subject(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    scope_kind: str,
    count: int,
    batch_size: int,
) -> None:
    monkeypatch.setattr(recorder_module, "QUERY_SUBJECT_BATCH_SIZE", batch_size)
    parameter_calls: list[tuple[str, tuple[object, ...]]] = []
    connect = recorder_module.connect_ledger_writer

    def recording_connect(*args: object, **kwargs: object) -> object:
        return _ParameterRecordingConnection(
            connect(*args, **kwargs), parameter_calls
        )

    monkeypatch.setattr(recorder_module, "connect_ledger_writer", recording_connect)
    setup = setup_recorder(tmp_path / "ledger.db", plan(()))
    retained = _file("retained.bin", count + 1)
    subjects = tuple(
        _file(f"subject-{index:04d}.bin", index + 1) for index in range(count)
    )
    try:
        setup.recorder.record_inventory(
            InventoryCommand(
                setup.source_location_id,
                setup.host_id,
                _scan(setup, (retained, *subjects)),
                "seed",
                NOW,
            )
        )
        parameter_calls.clear()
        selected_paths = (retained.rel_path, *(row.rel_path for row in subjects))
        scope = (
            ScanScope.selected(selected_paths)
            if scope_kind == "paths"
            else ScanScope.subtrees(
                ("unobserved-tree",), selected_paths=selected_paths
            )
        )
        result = setup.recorder.record_inventory(
            InventoryCommand(
                setup.source_location_id,
                setup.host_id,
                _scan(setup, (retained,), scope=scope),
                "batched-missing",
                NOW,
            )
        )

        update_parameters = [
            parameters
            for statement, parameters in parameter_calls
            if "UPDATE inventory" in statement and "rel_path_key IN" in statement
        ]
        assert bool(update_parameters) is bool(count)
        assert all(
            len(parameters) <= batch_size + 4
            and len(parameters) - 4 <= batch_size
            for parameters in update_parameters
        )
        assert result.missing_count == count
        with LedgerRepository(setup.recorder.path) as repository:
            rows = repository.get_inventory(setup.source_location_id)
        assert {row.rel_path_key for row in rows if row.presence.value == "missing"} == {
            row.rel_path_key for row in subjects
        }
        assert {
            row.rel_path_key for row in rows if row.presence.value == "present"
        } == {retained.rel_path_key}
    finally:
        setup.recorder.close()


@pytest.mark.parametrize("scope_kind", ("paths", "subtrees"))
def test_batched_exact_inventory_reconciliation_rolls_back_all_chunks(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    scope_kind: str,
) -> None:
    successful_updates: list[tuple[object, ...]] = []
    connect = recorder_module.connect_ledger_writer

    class SuccessfulUpdateConnection(_ParameterRecordingConnection):
        def execute(
            self, statement: str, parameters: tuple[object, ...] = ()
        ) -> sqlite3.Cursor:
            cursor = self._connection.execute(statement, parameters)
            if "UPDATE inventory" in statement and "rel_path_key IN" in statement:
                successful_updates.append(tuple(parameters))
            return cursor

    def recording_connect(*args: object, **kwargs: object) -> object:
        return SuccessfulUpdateConnection(connect(*args, **kwargs), [])

    monkeypatch.setattr(recorder_module, "connect_ledger_writer", recording_connect)
    setup = setup_recorder(tmp_path / "ledger.db", plan(()))
    count = QUERY_SUBJECT_BATCH_SIZE + 1
    retained = _file("retained.bin", count + 1)
    subjects = tuple(
        _file(f"subject-{index:04d}.bin", index + 1) for index in range(count)
    )
    selected_paths = (retained.rel_path, *(row.rel_path for row in subjects))
    scope = (
        ScanScope.selected(selected_paths)
        if scope_kind == "paths"
        else ScanScope.subtrees(("unobserved-tree",), selected_paths=selected_paths)
    )
    try:
        setup.recorder.record_inventory(
            InventoryCommand(
                setup.source_location_id,
                setup.host_id,
                _scan(setup, (retained, *subjects)),
                "seed",
                NOW,
            )
        )
        writer = connect_ledger_writer(setup.recorder.path)
        try:
            writer.executescript(
                f"""CREATE TRIGGER reject_later_missing_batch
                    BEFORE UPDATE OF presence ON inventory
                    WHEN OLD.rel_path_key = '{subjects[QUERY_SUBJECT_BATCH_SIZE].rel_path_key}'
                     AND NEW.presence = 'missing'
                    BEGIN
                        SELECT RAISE(ABORT, 'reject later missing batch');
                    END;"""
            )
        finally:
            writer.close()

        successful_updates.clear()
        with pytest.raises(RecordingError, match="reject later missing batch"):
            setup.recorder.record_inventory(
                InventoryCommand(
                    setup.source_location_id,
                    setup.host_id,
                    _scan(setup, (retained,), scope=scope),
                    "rejected-batched-missing",
                    NOW,
                )
            )
        assert successful_updates

        connection = connect_ledger_reader(setup.recorder.path)
        try:
            assert connection.execute(
                """SELECT count(*) FROM inventory
                     WHERE location_id = ? AND presence = 'present'""",
                (setup.source_location_id,),
            ).fetchone()[0] == count + 1
            assert connection.execute(
                """SELECT count(*) FROM inventory
                     WHERE location_id = ? AND presence = 'missing'""",
                (setup.source_location_id,),
            ).fetchone()[0] == 0
        finally:
            connection.close()
    finally:
        setup.recorder.close()


def test_inventory_row_id_lookup_is_bounded_ordered_and_location_scoped(
    tmp_path: Path,
) -> None:
    setup = setup_recorder(tmp_path / "ledger.db", plan(()))
    records = tuple(
        _file(f"folder\\file-{index:04d}.bin", index)
        for index in range(1, 1_002)
    )
    try:
        setup.recorder.record_inventory(
            InventoryCommand(
                setup.source_location_id,
                setup.host_id,
                _scan(setup, records),
                "row-id-seed",
                NOW,
            )
        )
        with LedgerRepository(setup.recorder.path) as repository:
            rows = repository.get_inventory(setup.source_location_id)
        valid_ids = tuple(row.row_id for row in reversed(rows))
        requested = (
            valid_ids[0],
            "0",
            "01",
            "+1",
            " 1",
            valid_ids[0],
            *valid_ids[1:],
            "999999999999999999999999999999999999",
        )
        trace: list[str] = []
        with LedgerRepository(
            setup.recorder.path, trace_callback=trace.append
        ) as repository:
            selected = repository.get_inventory_by_row_ids(
                setup.source_location_id, requested
            )
            bounded_selects = [
                statement
                for statement in trace
                if "SELECT * FROM inventory" in statement
                and "AND id IN" in statement
            ]
            assert tuple(row.row_id for row in selected) == valid_ids
            assert len(bounded_selects) == 3
            # A search by location alone walks the whole location once per batch.
            for statement in bounded_selects:
                steps = [
                    row[3] for row in repository._connection.execute("EXPLAIN QUERY PLAN " + statement)
                ]
                assert any("SEARCH inventory USING INTEGER PRIMARY KEY" in step for step in steps), steps
            assert any(statement == "BEGIN" for statement in trace)
            assert any(statement == "ROLLBACK" for statement in trace)
            assert repository.get_inventory_by_row_ids(
                setup.target_location_id, (valid_ids[0],)
            ) == ()
            assert repository.get_inventory_by_row_ids(
                setup.source_location_id, ("0", "01", "+1", " 1")
            ) == ()
    finally:
        setup.recorder.close()


@pytest.mark.parametrize(
    ("count", "batch_size"),
    tuple(
        (count, QUERY_SUBJECT_BATCH_SIZE)
        for count in (0, 1, 399, 400, 401, 801)
    )
    + ((801, 37),),
)
def test_inventory_row_id_chunks_share_one_read_snapshot(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    count: int,
    batch_size: int,
) -> None:
    monkeypatch.setattr(repository_module, "QUERY_SUBJECT_BATCH_SIZE", batch_size)
    setup = setup_recorder(tmp_path / "ledger.db", plan(()))
    records = tuple(
        _file(f"file-{index:04d}.bin", index + 1) for index in range(count)
    )
    try:
        setup.recorder.record_inventory(
            InventoryCommand(
                setup.source_location_id,
                setup.host_id,
                _scan(setup, records),
                "snapshot-old",
                NOW,
            )
        )
        with LedgerRepository(setup.recorder.path) as repository:
            row_ids = tuple(
                row.row_id
                for row in repository.get_inventory(setup.source_location_id)
            )

        select_count = 0
        refreshed = False
        parameter_calls: list[tuple[str, tuple[object, ...]]] = []
        connect = repository_module.connect_ledger_reader

        def recording_connect(*args: object, **kwargs: object) -> object:
            return _ParameterRecordingConnection(
                connect(*args, **kwargs), parameter_calls
            )

        monkeypatch.setattr(
            repository_module, "connect_ledger_reader", recording_connect
        )

        def trace(statement: str) -> None:
            nonlocal select_count, refreshed
            if (
                "SELECT * FROM inventory" not in statement
                or "AND id IN" not in statement
            ):
                return
            select_count += 1
            if select_count == 2:
                setup.recorder.record_inventory(
                    InventoryCommand(
                        setup.source_location_id,
                        setup.host_id,
                        _scan(setup, records),
                        "snapshot-new",
                        NOW,
                    )
                )
                refreshed = True

        with LedgerRepository(
            setup.recorder.path, trace_callback=trace
        ) as repository:
            selected = repository.get_inventory_by_row_ids(
                setup.source_location_id, tuple(reversed(row_ids))
            )

        assert tuple(row.row_id for row in selected) == tuple(reversed(row_ids))
        id_parameters = [
            parameters
            for statement, parameters in parameter_calls
            if "SELECT * FROM inventory" in statement and "AND id IN" in statement
        ]
        assert all(len(parameters) <= batch_size + 1 for parameters in id_parameters)
        if count > batch_size:
            assert select_count >= 2
            assert refreshed is True
            assert {row.scope_token for row in selected} == {"snapshot-old"}
            with LedgerRepository(setup.recorder.path) as repository:
                assert {
                    row.scope_token
                    for row in repository.get_inventory_by_row_ids(
                        setup.source_location_id, (row_ids[-1],)
                    )
                } == {"snapshot-new"}
    finally:
        setup.recorder.close()


def test_exact_inventory_marks_absent_unsupported_subject_missing(
    tmp_path: Path,
) -> None:
    setup = setup_recorder(tmp_path / "ledger.db", plan(()))
    path = "unreadable.txt"
    try:
        setup.recorder.record_inventory(
            InventoryCommand(
                setup.source_location_id,
                setup.host_id,
                _scan(setup, (), unsupported=(_unsupported(path),)),
                "unsupported",
                NOW,
            )
        )
        refreshed = setup.recorder.record_inventory(
            InventoryCommand(
                setup.source_location_id,
                setup.host_id,
                _scan(
                    setup,
                    (),
                    scope=ScanScope.selected((path,)),
                ),
                "selected-absent",
                NOW,
            )
        )

        with LedgerRepository(setup.recorder.path) as repository:
            row = repository.get_inventory(setup.source_location_id)[0]

        assert refreshed.missing_count == 1
        assert row.presence.value == "missing"
        assert row.missing_since is not None
    finally:
        setup.recorder.close()


def test_unsupported_reappearance_sets_reappeared_marker(tmp_path: Path) -> None:
    setup = setup_recorder(tmp_path / "ledger.db", plan(()))
    path = "unreadable.txt"
    try:
        setup.recorder.record_inventory(
            InventoryCommand(
                setup.source_location_id,
                setup.host_id,
                _scan(setup, (), unsupported=(_unsupported(path),)),
                "unsupported",
                NOW,
            )
        )
        setup.recorder.record_inventory(
            InventoryCommand(
                setup.source_location_id,
                setup.host_id,
                _scan(setup, ()),
                "missing",
                NOW,
            )
        )
        setup.recorder.record_inventory(
            InventoryCommand(
                setup.source_location_id,
                setup.host_id,
                _scan(setup, (), unsupported=(_unsupported(path),)),
                "reappeared-unsupported",
                NOW,
            )
        )

        with LedgerRepository(setup.recorder.path) as repository:
            row = repository.get_inventory(setup.source_location_id)[0]

        assert row.presence.value == "unsupported"
        assert row.missing_since is None
        assert row.reappeared_at is not None
    finally:
        setup.recorder.close()


def test_missing_acknowledgement_and_restore_preserve_inventory_evidence(
    tmp_path: Path,
) -> None:
    setup = setup_recorder(tmp_path / "ledger.db", plan(()))
    row = _file("missing.txt", 1)
    try:
        setup.recorder.record_inventory(
            InventoryCommand(
                setup.source_location_id,
                setup.host_id,
                _scan(setup, (row,)),
                "present",
                NOW,
            )
        )
        setup.recorder.record_inventory(
            InventoryCommand(
                setup.source_location_id,
                setup.host_id,
                _scan(setup, ()),
                "missing",
                NOW,
            )
        )
        with LedgerRepository(setup.recorder.path) as repository:
            missing = repository.get_unacknowledged_missing(
                setup.source_location_id
            )[0]

        assert setup.recorder.change_inventory_visibility(
            InventoryVisibilityCommand(
                "ack-1",
                setup.source_location_id,
                missing.row_id,
                InventoryVisibilityAction.ACKNOWLEDGE,
                NOW,
            )
        ) is RecordDisposition.APPLIED
        with LedgerRepository(setup.recorder.path) as repository:
            assert repository.get_unacknowledged_missing(
                setup.source_location_id
            ) == ()
            acknowledged = repository.get_inventory(
                setup.source_location_id
            )[0]
        assert acknowledged.observed == row.stat

        assert setup.recorder.change_inventory_visibility(
            InventoryVisibilityCommand(
                "restore-1",
                setup.source_location_id,
                missing.row_id,
                InventoryVisibilityAction.RESTORE,
                NOW,
            )
        ) is RecordDisposition.APPLIED
        with LedgerRepository(setup.recorder.path) as repository:
            restored = repository.get_unacknowledged_missing(
                setup.source_location_id
            )[0]
        assert restored.row_id == missing.row_id
        assert restored.observed == row.stat
    finally:
        setup.recorder.close()


def test_visibility_batch_checks_identity_and_commits_once(tmp_path: Path) -> None:
    setup = setup_recorder(tmp_path / "ledger.db", plan(()))
    location = setup.source_location_id
    with setup.recorder as recorder:
        for token, rows in (("seen", (_file("a", 1), _file("b", 2))), ("gone", ())):
            recorder.record_inventory(InventoryCommand(
                location, setup.host_id, _scan(setup, rows), token, NOW,
            ))
        with LedgerRepository(recorder.path) as repository:
            instance = repository.ledger_instance_id()
            selected = repository.get_unacknowledged_missing(location)

        def commands():
            for row in selected:
                yield InventoryVisibilityCommand(
                    row.row_id, location, row.row_id, InventoryVisibilityAction.ACKNOWLEDGE, NOW,
                )

        assert recorder.change_inventory_visibility_batch("another", commands) is None
        statements = []
        recorder._writer._connection.set_trace_callback(statements.append)
        assert recorder.change_inventory_visibility_batch(instance, commands) == {"applied": 2}
        assert statements.count("BEGIN IMMEDIATE") == statements.count("COMMIT") == 1
        assert sum(line.startswith("UPDATE inventory SET acknowledged_at") for line in statements) == 2


def test_integrity_write_is_fully_conditional_and_advances_only_true_verification(
    tmp_path: Path,
) -> None:
    setup = setup_recorder(tmp_path / "ledger.db", plan(()))
    record = _file("a.txt", 1)
    expected = record.stat
    baseline = attestation(
        expected, digest_byte=3, provenance=Provenance.READBACK_ATTESTED
    )
    try:
        setup.recorder.record_inventory(
            InventoryCommand(
                setup.source_location_id,
                setup.host_id,
                _scan(setup, (record,)),
                "scope",
                NOW,
            )
        )
        connection = connect_ledger_reader(setup.recorder.path)
        try:
            row_id = str(
                connection.execute(
                    "SELECT id FROM inventory WHERE rel_path_key = 'A.TXT'"
                ).fetchone()[0]
            )
        finally:
            connection.close()

        baseline_command = IntegrityRecordCommand(
            IntegrityMode.BASELINE,
            "item-baseline",
            row_id,
            str(setup.source_location_id),
            record.rel_path_key,
            "scope",
            InventoryState.PRESENT,
            expected,
            None,
            baseline,
            False,
            False,
        )
        assert setup.recorder.record_integrity(baseline_command) is RecordDisposition.APPLIED
        assert setup.recorder.record_integrity(baseline_command) is RecordDisposition.NOOP
        # A different null-baseline request cannot overwrite newly installed evidence.
        stale_rebaseline = replace(
            baseline_command, mode=IntegrityMode.REBASELINE,
            item_id="null-rebaseline-after-baseline",
        )
        assert setup.recorder.record_integrity(stale_rebaseline) is RecordDisposition.STALE

        drifted_stats = (
            replace(expected, size=expected.size + 1),
            replace(expected, mtime_ns=expected.mtime_ns + 1),
            replace(expected, file_identity=replace(expected.file_identity, file_index=9)),
            replace(expected, nlink=2),
            replace(expected, metadata=replace(expected.metadata, attributes=2)),
            replace(expected, metadata=replace(expected.metadata, created_ns=9)),
        )
        for index, drifted in enumerate(drifted_stats):
            stale = replace(
                baseline_command,
                mode=IntegrityMode.VERIFY,
                item_id=f"stale-{index}",
                expected_stat=drifted,
                expected_baseline=baseline,
                attestation=attestation(
                    drifted,
                    digest_byte=3,
                    provenance=Provenance.VERIFY_ATTESTED,
                ),
                advances_last_verified=True,
            )
            assert setup.recorder.record_integrity(stale) is RecordDisposition.STALE

        verified = attestation(
            expected, digest_byte=3, provenance=Provenance.VERIFY_ATTESTED
        )
        verify_command = IntegrityRecordCommand(
            IntegrityMode.VERIFY,
            "item-verify",
            row_id,
            str(setup.source_location_id),
            record.rel_path_key,
            "scope",
            InventoryState.PRESENT,
            expected,
            baseline,
            verified,
            True,
            True,
        )
        assert setup.recorder.record_integrity(verify_command) is RecordDisposition.APPLIED

        connection = connect_ledger_reader(setup.recorder.path)
        try:
            row = connection.execute(
                "SELECT * FROM inventory WHERE id = ?", (row_id,)
            ).fetchone()
            assert row["hash_provenance"] == Provenance.VERIFY_ATTESTED.value
            assert row["last_verified_at"] == "2026-01-02T03:04:05.123456Z"
        finally:
            connection.close()
        matching_rebaseline = replace(
            verify_command, mode=IntegrityMode.REBASELINE,
            item_id="matching-rebaseline", expected_baseline=verified,
            advances_last_verified=False,
        )
        assert setup.recorder.record_integrity(matching_rebaseline) is RecordDisposition.APPLIED
        with LedgerRepository(setup.recorder.path) as repository:
            row = repository.get_inventory(setup.source_location_id)[0]
        assert row.last_verified_at is None
        assert row.attestation == verified
    finally:
        setup.recorder.close()


def test_verification_invalidation_is_sticky_until_guarded_positive_evidence(
    tmp_path: Path,
) -> None:
    setup = setup_recorder(tmp_path / "ledger.db", plan(()))
    original = _file("a.txt", 1)
    expected = original.stat
    try:
        setup.recorder.record_inventory(
            InventoryCommand(
                setup.source_location_id,
                setup.host_id,
                _scan(setup, (original,)),
                "scope-1",
                NOW,
            )
        )
        with LedgerRepository(setup.recorder.path) as repository:
            row = repository.get_inventory(setup.source_location_id)[0]
        baseline = attestation(
            expected,
            digest_byte=4,
            provenance=Provenance.READBACK_ATTESTED,
        )
        setup.recorder.record_integrity(
            IntegrityRecordCommand(
                IntegrityMode.BASELINE,
                "baseline",
                row.row_id,
                str(setup.source_location_id),
                row.rel_path_key,
                "scope-1",
                InventoryState.PRESENT,
                expected,
                None,
                baseline,
                False,
                False,
            )
        )
        verified = attestation(
            expected,
            digest_byte=4,
            provenance=Provenance.VERIFY_ATTESTED,
        )
        setup.recorder.record_integrity(
            IntegrityRecordCommand(
                IntegrityMode.VERIFY,
                "verify-1",
                row.row_id,
                str(setup.source_location_id),
                row.rel_path_key,
                "scope-1",
                InventoryState.PRESENT,
                expected,
                baseline,
                verified,
                True,
                False,
            )
        )

        setup.recorder.record_inventory(
            InventoryCommand(
                setup.source_location_id,
                setup.host_id,
                _scan(setup, (original,)),
                "scope-2",
                NOW,
            )
        )
        with LedgerRepository(setup.recorder.path) as repository:
            current = repository.get_inventory(setup.source_location_id)[0]
            assert repository.get_stale_inventory(
                setup.source_location_id, NOW
            ) == ()
            assert repository.get_integrity_candidates(
                setup.source_location_id, IntegrityMode.VERIFY, stale_before=NOW,
            ) == ()
            assert repository.get_integrity_candidates(
                setup.source_location_id, IntegrityMode.VERIFY,
                stale_before=NOW + timedelta(microseconds=1),
            ) == (current,)
        assert current.verification_state is InventoryVerificationState.VERIFIED
        assert current.invalidation is None

        mismatch = VerificationInvalidationCommand(
            item_id="mismatch",
            row_id=current.row_id,
            location_id=str(setup.source_location_id),
            rel_path_key=current.rel_path_key,
            scope_token="scope-2",
            expected_state=InventoryState.PRESENT,
            expected_stat=expected,
            expected_baseline=current.attestation,
            expected_invalidation=None,
            reason=VerificationInvalidationReason.HASH_MISMATCH,
            invalidated_at=NOW,
        )
        assert (
            setup.recorder.record_verification_invalidation(mismatch)
            is RecordDisposition.APPLIED
        )
        assert (
            setup.recorder.record_verification_invalidation(mismatch)
            is RecordDisposition.NOOP
        )
        setup.recorder.record_inventory(
            InventoryCommand(
                setup.source_location_id,
                setup.host_id,
                _scan(setup, (original,)),
                "scope-3",
                NOW,
            )
        )
        with LedgerRepository(setup.recorder.path) as repository:
            mismatched = repository.get_inventory(setup.source_location_id)[0]
            stale = repository.get_stale_inventory(setup.source_location_id, NOW)
        assert mismatched.verification_state is InventoryVerificationState.MISMATCHED
        assert stale == (mismatched,)
        view = inventory_row_view(mismatched)
        assert view.verification_state == "mismatched"
        assert view.verification_invalidated_at == NOW.isoformat()
        assert view.verification_invalidated_reason == "hash-mismatch"

        drifted_stat = replace(expected, size=expected.size + 1)
        drifted = _file_with_stat("a.txt", drifted_stat)
        setup.recorder.record_inventory(
            InventoryCommand(
                setup.source_location_id,
                setup.host_id,
                _scan(setup, (drifted,)),
                "scope-4",
                NOW,
            )
        )
        with LedgerRepository(setup.recorder.path) as repository:
            drifted_mismatch = repository.get_inventory(
                setup.source_location_id
            )[0]
        assert (
            drifted_mismatch.invalidation.reason
            is VerificationInvalidationReason.HASH_MISMATCH
        )
        assert (
            drifted_mismatch.verification_state
            is InventoryVerificationState.MISMATCHED
        )
        assert (
            inventory_row_view(drifted_mismatch).verification_state
            == "mismatched"
        )

        setup.recorder.record_inventory(
            InventoryCommand(
                setup.source_location_id,
                setup.host_id,
                _scan(setup, (original,)),
                "scope-5",
                NOW,
            )
        )
        with LedgerRepository(setup.recorder.path) as repository:
            still_mismatched = repository.get_inventory(
                setup.source_location_id
            )[0]
        assert (
            still_mismatched.invalidation.reason
            is VerificationInvalidationReason.HASH_MISMATCH
        )
        assert (
            still_mismatched.verification_state
            is InventoryVerificationState.MISMATCHED
        )
        downgrade = VerificationInvalidationCommand(
            item_id="metadata-after-mismatch",
            row_id=still_mismatched.row_id,
            location_id=str(setup.source_location_id),
            rel_path_key=still_mismatched.rel_path_key,
            scope_token="scope-5",
            expected_state=InventoryState.PRESENT,
            expected_stat=expected,
            expected_baseline=still_mismatched.attestation,
            expected_invalidation=still_mismatched.invalidation,
            reason=VerificationInvalidationReason.METADATA_DRIFT,
            invalidated_at=NOW,
        )
        assert (
            setup.recorder.record_verification_invalidation(downgrade)
            is RecordDisposition.APPLIED
        )
        with LedgerRepository(setup.recorder.path) as repository:
            still_mismatched = repository.get_inventory(
                setup.source_location_id
            )[0]
        assert (
            still_mismatched.invalidation.reason
            is VerificationInvalidationReason.HASH_MISMATCH
        )

        setup.recorder.record_integrity(
            IntegrityRecordCommand(
                IntegrityMode.VERIFY,
                "verify-2",
                still_mismatched.row_id,
                str(setup.source_location_id),
                still_mismatched.rel_path_key,
                "scope-5",
                InventoryState.PRESENT,
                expected,
                still_mismatched.attestation,
                verified,
                True,
                False,
                still_mismatched.invalidation,
            )
        )
        setup.recorder.record_inventory(
            InventoryCommand(
                setup.source_location_id,
                setup.host_id,
                _scan(setup, (drifted,)),
                "scope-6",
                NOW,
            )
        )
        setup.recorder.record_inventory(
            InventoryCommand(
                setup.source_location_id,
                setup.host_id,
                _scan(setup, (original,)),
                "scope-7",
                NOW,
            )
        )
        with LedgerRepository(setup.recorder.path) as repository:
            restored = repository.get_inventory(setup.source_location_id)[0]
            stale = repository.get_stale_inventory(setup.source_location_id, NOW)

        assert restored.attestation == verified
        assert restored.last_verified_at == NOW
        assert restored.invalidation is not None
        assert (
            restored.invalidation.reason
            is VerificationInvalidationReason.METADATA_DRIFT
        )
        assert restored.verification_state is InventoryVerificationState.MODIFIED
        assert stale == (restored,)

        upgrade = VerificationInvalidationCommand(
            item_id="hash-after-metadata",
            row_id=restored.row_id,
            location_id=str(setup.source_location_id),
            rel_path_key=restored.rel_path_key,
            scope_token="scope-7",
            expected_state=InventoryState.PRESENT,
            expected_stat=expected,
            expected_baseline=restored.attestation,
            expected_invalidation=restored.invalidation,
            reason=VerificationInvalidationReason.HASH_MISMATCH,
            invalidated_at=NOW,
        )
        assert (
            setup.recorder.record_verification_invalidation(upgrade)
            is RecordDisposition.APPLIED
        )
        with LedgerRepository(setup.recorder.path) as repository:
            upgraded = repository.get_inventory(setup.source_location_id)[0]
        assert upgraded.verification_state is InventoryVerificationState.MISMATCHED
        assert (
            upgraded.invalidation.reason
            is VerificationInvalidationReason.HASH_MISMATCH
        )

        setup.recorder.record_inventory(
            InventoryCommand(
                setup.source_location_id,
                setup.host_id,
                _scan(setup, ()),
                "scope-8",
                NOW,
            )
        )
        with LedgerRepository(setup.recorder.path) as repository:
            missing = repository.get_inventory(setup.source_location_id)[0]
        assert (
            missing.invalidation.reason
            is VerificationInvalidationReason.HASH_MISMATCH
        )
        assert (
            missing.verification_state
            is InventoryVerificationState.UNVERIFIED
        )
    finally:
        setup.recorder.close()


def test_late_integrity_stale_result_preserves_earlier_committed_evidence(
    tmp_path: Path,
) -> None:
    setup = setup_recorder(tmp_path / "ledger.db", plan(()))
    records = (_file("a.txt", 1), _file("b.txt", 2))
    try:
        setup.recorder.record_inventory(
            InventoryCommand(
                setup.source_location_id,
                setup.host_id,
                _scan(setup, records),
                "scope",
                NOW,
            )
        )
        connection = connect_ledger_reader(setup.recorder.path)
        try:
            ids = {
                row["rel_path_key"]: str(row["id"])
                for row in connection.execute("SELECT id, rel_path_key FROM inventory")
            }
        finally:
            connection.close()

        first = IntegrityRecordCommand(
            IntegrityMode.BASELINE,
            "first",
            ids["A.TXT"],
            str(setup.source_location_id),
            "A.TXT",
            "scope",
            InventoryState.PRESENT,
            records[0].stat,
            None,
            attestation(records[0].stat, provenance=Provenance.READBACK_ATTESTED),
            False,
            False,
        )
        stale = IntegrityRecordCommand(
            IntegrityMode.BASELINE,
            "second",
            ids["B.TXT"],
            str(setup.source_location_id),
            "B.TXT",
            "scope",
            InventoryState.PRESENT,
            replace(records[1].stat, size=999),
            None,
            attestation(
                replace(records[1].stat, size=999),
                provenance=Provenance.READBACK_ATTESTED,
            ),
            False,
            False,
        )
        assert setup.recorder.record_integrity(first) is RecordDisposition.APPLIED
        assert setup.recorder.record_integrity(stale) is RecordDisposition.STALE

        connection = connect_ledger_reader(setup.recorder.path)
        try:
            evidence = dict(
                connection.execute(
                    "SELECT rel_path_key, content_algorithm FROM inventory"
                ).fetchall()
            )
            assert evidence == {"A.TXT": "xxh3_128", "B.TXT": None}
        finally:
            connection.close()
    finally:
        setup.recorder.close()
