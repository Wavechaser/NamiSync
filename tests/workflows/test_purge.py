"""M2-B3a O4: purge a location's acknowledged-missing rows through the runtime."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from namisync.db.claims import acquire_database_claim
from namisync.db.connections import connect_ledger_reader
from namisync.db.history import HistoryObserver
from namisync.db.schema import initialize_history, initialize_ledger
from namisync.workflows import ForgetRefusal, HistoryLocationView, LocalWorkflowRuntime, PurgeRefused

from namisync.workflows.runtime import _purge_paired_warning

from _child_process import Child
from _db_fixtures import NOW
from _maintenance_children import HOLD


def _databases(tmp_path: Path) -> tuple[Path, Path]:
    ledger, history = tmp_path / "ledger.db", tmp_path / "history.db"
    initialize_ledger(ledger)
    initialize_history(history)
    return ledger, history


def _location(ledger: Path, relative: str) -> int:
    at = NOW.isoformat()
    with closing(sqlite3.connect(ledger)) as connection, connection:
        volume = connection.execute(
            "INSERT INTO volumes (serial, fs_type, device_id, first_seen_at, last_seen_at) "
            "VALUES (lower(hex(randomblob(4))), 'NTFS', 'E:\\', ?, ?)", (at, at),
        ).lastrowid
        return int(connection.execute(
            "INSERT INTO locations (volume_id, volume_relative_path, "
            "volume_relative_path_key, created_at, last_seen_at) VALUES (?, ?, ?, ?, ?)",
            (volume, relative, relative.casefold(), at, at),
        ).lastrowid)


def _rows(ledger: Path, location_id: int, *, present: int, acknowledged: int) -> None:
    at = NOW.isoformat()
    with closing(sqlite3.connect(ledger)) as connection, connection:
        connection.executemany(
            "INSERT INTO inventory (location_id, rel_path, rel_path_key, entry_kind, presence, "
            "last_observed_at, scope_token, missing_since, acknowledged_at) "
            "VALUES (?, ?, ?, 'file', ?, ?, 's', ?, ?)",
            [(location_id, f"p{i}", f"P{i}", "present", at, None, None) for i in range(present)]
            + [(location_id, f"m{i}", f"M{i}", "missing", at, at, at) for i in range(acknowledged)],
        )


def _inventory(ledger: Path) -> list[tuple]:
    with closing(connect_ledger_reader(ledger)) as connection:
        return [tuple(row) for row in connection.execute("SELECT * FROM inventory ORDER BY id")]


def _purge_runs(ledger: Path, history: Path) -> list:
    with closing(LocalWorkflowRuntime(ledger, history)) as runtime:
        return [run for run in runtime.list_history_page(256).runs if run.activity_kind == "purge"]


def test_purge_records_itself_and_keeps_the_location(tmp_path: Path) -> None:
    ledger, history = _databases(tmp_path)
    photos = _location(ledger, "Photos")
    _rows(ledger, photos, present=3, acknowledged=5)

    with closing(LocalWorkflowRuntime(ledger, history)) as runtime:
        review = runtime.review_purge(photos)
        assert (review.rows, review.correspondence_pairs, review.source_paired_rows,
                review.paired_warning, review.location_text, review.history_problem) == (
            5, 0, 0, None, "E:\\Photos", None)
        result = runtime.commit_purge(photos, review.token)
        assert (result.history.state, result.history.problem, result.rows) == ("recorded", None, 5)
        after = runtime.review_purge(photos)
        assert after is not None and after.rows == 0, "the location and its other rows stay"
    assert [row[2] for row in _inventory(ledger)] == ["p0", "p1", "p2"]

    [run] = _purge_runs(ledger, history)
    assert run.run_token == result.history.run
    assert (run.subject_kind, run.subject_id, run.source_context) == (
        "location", str(photos), "E:\\Photos")
    assert (run.completion_status, run.headline) == ("finalized", "success")
    assert run.subject_location == HistoryLocationView("recorded", str(photos), "E:\\Photos", None)
    assert run.unfinished is None
    assert [(p.phase, p.status, p.items_done) for p in run.phases] == [("purge", "completed", 5)]


def test_a_refused_purge_is_recorded_and_deletes_nothing(tmp_path: Path) -> None:
    ledger, history = _databases(tmp_path)
    photos = _location(ledger, "Photos")
    _rows(ledger, photos, present=1, acknowledged=2)
    with closing(LocalWorkflowRuntime(ledger, history)) as runtime:
        review = runtime.review_purge(photos)
        with closing(sqlite3.connect(ledger)) as connection, connection:
            connection.execute("UPDATE inventory SET acknowledged_at = NULL WHERE rel_path = 'm0'")
        before = _inventory(ledger)
        with pytest.raises(PurgeRefused) as refused:
            runtime.commit_purge(photos, review.token)
        assert refused.value.refusal is ForgetRefusal.CHANGED
        assert "acknowledged-missing rows are not as this token's review found them" in str(refused.value)
        assert _inventory(ledger) == before
        with pytest.raises(PurgeRefused) as unknown:
            runtime.commit_purge(999, review.token)
        assert unknown.value.refusal is ForgetRefusal.UNKNOWN_LOCATION
        assert runtime.review_purge(999) is None
    [attempt] = _purge_runs(ledger, history)  # the unknown location opened no run
    assert (attempt.headline, attempt.completion_status) == ("refused", "finalized")


def test_purge_refuses_while_another_process_holds_the_ledger(tmp_path: Path) -> None:
    ledger, history = _databases(tmp_path)
    photos = _location(ledger, "Photos")
    _rows(ledger, photos, present=1, acknowledged=2)
    before = _inventory(ledger)
    with closing(LocalWorkflowRuntime(ledger, history)) as runtime:
        review = runtime.review_purge(photos)
        child = Child(HOLD, "recorder", str(ledger), str(history))
        try:
            assert child.read() == "held"
            with pytest.raises(PurgeRefused) as refused:
                runtime.commit_purge(photos, review.token)
        finally:
            child.kill()
        assert refused.value.refusal is ForgetRefusal.LEDGER_IN_USE
        assert str(refused.value).endswith("then purge again.")
        assert _inventory(ledger) == before
        assert _purge_runs(ledger, history) == []
        assert runtime.commit_purge(photos, review.token).history.state == "recorded"


def test_purge_proceeds_when_history_cannot_record_it(tmp_path: Path) -> None:
    ledger, history = _databases(tmp_path)
    photos = _location(ledger, "Photos")
    _rows(ledger, photos, present=1, acknowledged=2)
    with closing(LocalWorkflowRuntime(ledger, history)) as runtime:
        held = acquire_database_claim(history, exclusive=True)
        try:
            review = runtime.review_purge(photos)
            assert review.history_problem == "database maintenance holds History"
            result = runtime.commit_purge(photos, review.token)
        finally:
            held.release()
        assert (result.history.state, result.history.run, result.rows) == ("not-recorded", None, 2)
        assert runtime.review_purge(photos).rows == 0
    assert _purge_runs(ledger, history) == []


def test_history_breaking_after_the_run_started_leaves_a_partial_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    ledger, history = _databases(tmp_path)
    photos = _location(ledger, "Photos")
    _rows(ledger, photos, present=1, acknowledged=2)

    def broken(self, result):
        raise sqlite3.OperationalError("disk I/O error")

    with closing(LocalWorkflowRuntime(ledger, history)) as runtime:
        review = runtime.review_purge(photos)
        monkeypatch.setattr(HistoryObserver, "finalize", broken)
        result = runtime.commit_purge(photos, review.token)
        monkeypatch.undo()
        assert result.history.state == "partial" and result.history.run is not None
        assert result.history.problem == "History could not record (OperationalError)"
        assert runtime.review_purge(photos).rows == 0, "the delete stands"
    [run] = _purge_runs(ledger, history)
    assert (run.completion_status, run.history_holds) == ("incomplete", "unfinished")
    # Nothing records which rows a purge removed, so it is never guessed.
    assert (run.unfinished.outcome, run.unfinished.text) == (
        "unknown",
        "History has no recorded end for this purge, so whether it removed its rows is not known.")
    assert run.subject_location.text == "E:\\Photos"


@pytest.mark.parametrize(("rows", "opening"), [
    (1, "1 of these rows still has recorded"), (1200, "1,200 of these rows still have recorded"),
])
def test_the_paired_warning_claims_only_what_the_ledger_knows(rows: int, opening: str) -> None:
    text = _purge_paired_warning(rows)
    assert text.startswith(f"{opening} file correspondence as the source side of a sync")
    assert "may copy a renamed file under its new name instead of moving" in text
    # Nothing about target files existing now, and no promise a sync first helps.
    assert not any(claim in text for claim in ("paired with", "Sync first", "trash"))
    assert _purge_paired_warning(0) is None
