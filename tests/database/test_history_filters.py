"""The filtered History reader: kind, lower time bound and a stable cursor."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from namisync.core.events import CORE_EVENT_SCHEMA_VERSION, Envelope, ItemOutcome
from namisync.core.evidence import Outcome
from namisync.core.session import SessionId, SessionRecord, SessionState
from namisync.db.history import (
    HistoryContext,
    HistoryRepository,
    HistoryStore,
    HistorySummaryCursor,
)

from _db_fixtures import FakeClock, NOW


# (run token, activity kind, minutes after NOW)
_RUNS = (
    ("sync-0", "sync", 0),
    ("inventory-1", "inventory", 1),
    ("sync-2", "sync", 2),
    ("verify-3", "verify", 3),
    ("sync-4", "sync", 4),
    ("sync-4b", "sync", 4),
)


def _add_run(store: HistoryStore, clock: FakeClock, index: int, token: str, kind: str) -> None:
    record = SessionRecord(
        SessionId(f"{index:032x}"), kind, SessionState.PENDING, (),
        b"opaque", True, 1, clock.value,
    )
    observer = store.observer(record, HistoryContext(token, "host-1"))
    observer.on_event(Envelope(
        record.session_id, 1, clock.value, CORE_EVENT_SCHEMA_VERSION,
        ItemOutcome("1" * 32, "copy", "a.bin", Outcome.SUCCEEDED),
    ))
    observer.close()


def _history(path: Path) -> None:
    clock = FakeClock()
    with HistoryStore(path, clock=clock) as store:
        for index, (token, kind, minutes) in enumerate(_RUNS, start=1):
            clock.value = NOW + timedelta(minutes=minutes)
            _add_run(store, clock, index, token, kind)


def _tokens(page) -> list[str]:
    return [summary.run_token for summary in page.summaries]


def test_pages_filter_by_kind_and_since_and_resume_by_cursor(tmp_path: Path) -> None:
    path = tmp_path / "history.db"
    _history(path)

    with HistoryRepository(path) as repository:
        first = repository.list_summary_page(2, activity_kind="sync")
        assert _tokens(first) == ["sync-4b", "sync-4"]
        assert first.next_cursor is not None
        # The cursor is text a command line can carry back.
        resumed = HistorySummaryCursor.parse(first.next_cursor.text())
        second = repository.list_summary_page(2, activity_kind="sync", after=resumed)
        assert _tokens(second) == ["sync-2", "sync-0"]
        assert second.next_cursor is None

        since = repository.list_summary_page(
            50, since=NOW + timedelta(minutes=2),
        )
        assert _tokens(since) == ["sync-4b", "sync-4", "verify-3", "sync-2"]
        assert since.next_cursor is None

        both = repository.list_summary_page(
            1, activity_kind="sync", since=NOW + timedelta(minutes=1),
        )
        assert _tokens(both) == ["sync-4b"]
        rest = repository.list_summary_page(
            50, activity_kind="sync", since=NOW + timedelta(minutes=1),
            after=both.next_cursor,
        )
        assert _tokens(rest) == ["sync-4", "sync-2"]

        kinds = ("sync", "inventory")
        mixed = repository.list_summary_page(3, activity_kind=kinds, since=NOW + timedelta(minutes=1))
        assert _tokens(mixed) == ["sync-4b", "sync-4", "sync-2"]
        assert mixed.next_cursor is not None
        more = repository.list_summary_page(
            3, activity_kind=kinds, since=NOW + timedelta(minutes=1), after=mixed.next_cursor,
        )
        assert _tokens(more) == ["inventory-1"]
        assert more.next_cursor is None

        assert _tokens(repository.list_summary_page(50, activity_kind="baseline")) == []
        # The unfiltered reader is the same query: list_summaries is its page.
        assert repository.list_summaries(50) == repository.list_summary_page(50).summaries


def test_since_and_until_bound_a_half_open_range_that_pages_without_gaps(
    tmp_path: Path,
) -> None:
    """Runs exactly at either midnight, a microsecond either side, and two at
    one time straddling a page boundary: ``since`` keeps its own instant,
    ``until`` does not, and every page size walks the range once."""

    midnight = datetime(2026, 3, 8, 8, tzinfo=UTC)  # a local midnight, in UTC
    next_midnight = datetime(2026, 3, 9, 7, tzinfo=UTC)  # 23 hours later (DST)
    tick = timedelta(microseconds=1)
    runs = (
        ("before", midnight - tick),
        ("at-since", midnight),
        ("noon-a", midnight + timedelta(hours=4)),
        ("noon-b", midnight + timedelta(hours=4)),
        ("last", next_midnight - tick),
        ("at-until", next_midnight),
        ("after", next_midnight + tick),
    )
    path = tmp_path / "history.db"
    clock = FakeClock()
    with HistoryStore(path, clock=clock) as store:
        for index, (token, at) in enumerate(runs, start=1):
            clock.value = at
            _add_run(store, clock, index, token, "sync")

    inside = ["last", "noon-b", "noon-a", "at-since"]
    with HistoryRepository(path) as repository:
        whole = repository.list_summary_page(50, since=midnight, until=next_midnight)
        assert (_tokens(whole), whole.next_cursor) == (inside, None)
        assert _tokens(repository.list_summary_page(50, until=next_midnight)) == [
            "last", "noon-b", "noon-a", "at-since", "before"]
        assert _tokens(repository.list_summary_page(
            50, activity_kind="inventory", since=midnight, until=next_midnight)) == []
        for size in (1, 2, 3, 4):
            walked: list[str] = []
            after = None
            while True:
                page = repository.list_summary_page(
                    size, since=midnight, until=next_midnight, after=after,
                )
                walked.extend(_tokens(page))
                if page.next_cursor is None:
                    break
                after = page.next_cursor
            assert walked == inside, size


def test_a_cursor_is_stable_while_newer_runs_arrive(tmp_path: Path) -> None:
    path = tmp_path / "history.db"
    _history(path)
    with HistoryRepository(path) as repository:
        first = repository.list_summary_page(3)
    assert _tokens(first) == ["sync-4b", "sync-4", "verify-3"]

    clock = FakeClock(NOW + timedelta(hours=1))
    with HistoryStore(path, clock=clock) as store:
        _add_run(store, clock, 99, "newest", "sync")

    with HistoryRepository(path) as repository:
        after = repository.list_summary_page(50, after=first.next_cursor)
        newest = repository.list_summary_page(1)
    assert _tokens(after) == ["sync-2", "inventory-1", "sync-0"]
    assert _tokens(newest) == ["newest"]


@pytest.mark.parametrize(
    "text",
    (
        "", "7", "@2026-01-02T03:04:05.123456Z", "0@2026-01-02T03:04:05.123456Z",
        "07@2026-01-02T03:04:05.123456Z", "7@yesterday", "7@2026-01-02T03:04:05",
        "７@2026-01-02T03:04:05.123456Z", "7@" + "9" * 70,
    ),
)
def test_a_cursor_that_no_page_returned_is_refused(text: str) -> None:
    with pytest.raises(ValueError):
        HistorySummaryCursor.parse(text)


def test_the_time_bounds_read_the_start_time_index(tmp_path: Path) -> None:
    path = tmp_path / "history.db"
    _history(path)
    cursor = HistorySummaryCursor("2026-01-02T03:06:05.123456Z", 3)
    with closing(sqlite3.connect(path)) as connection:
        plan = connection.execute(
            """EXPLAIN QUERY PLAN
               SELECT * FROM history_runs
                WHERE activity_kind IN (?) AND COALESCE(started_at, created_at) >= ?
                  AND (COALESCE(started_at, created_at), id) < (?, ?)
                ORDER BY COALESCE(started_at, created_at) DESC, id DESC LIMIT 3""",
            ("sync", "2026-01-02T03:04:05.123456Z", cursor.occurred_at, cursor.run_id),
        ).fetchall()
        # Both bounds, as list_summary_page writes them: one index range.
        bounded = connection.execute(
            """EXPLAIN QUERY PLAN
               SELECT * FROM history_runs
                WHERE activity_kind IN (?, ?) AND COALESCE(started_at, created_at) >= ?
                  AND COALESCE(started_at, created_at) < ?
                  AND (COALESCE(started_at, created_at), id) < (?, ?)
                ORDER BY COALESCE(started_at, created_at) DESC, id DESC LIMIT 3""",
            ("sync", "verify", "2026-01-02T03:04:05.123456Z", "2026-01-02T03:08:05.123456Z",
             cursor.occurred_at, cursor.run_id),
        ).fetchall()
    details = " ".join(str(row[-1]) for row in plan)
    assert "history_runs_started_idx" in details
    assert "TEMP B-TREE" not in details
    bounded_details = " ".join(str(row[-1]) for row in bounded)
    assert "history_runs_started_idx (<expr>>? AND <expr><?)" in bounded_details
    assert "TEMP B-TREE" not in bounded_details


def test_bad_filters_are_refused(tmp_path: Path) -> None:
    path = tmp_path / "history.db"
    _history(path)
    with HistoryRepository(path) as repository:
        with pytest.raises(ValueError):
            repository.list_summary_page(0)
        with pytest.raises(ValueError):
            repository.list_summary_page(257)
        with pytest.raises(ValueError):
            repository.list_summary_page(1, activity_kind="")
        with pytest.raises(TypeError):
            repository.list_summary_page(1, since="2026-01-01")
        with pytest.raises(TypeError):
            repository.list_summary_page(1, until="2026-01-01")
        for until in (NOW, NOW - timedelta(microseconds=1)):
            with pytest.raises(ValueError):
                repository.list_summary_page(1, since=NOW, until=until)
        with pytest.raises(TypeError):
            repository.list_summary_page(1, after="7@2026-01-02T03:04:05.123456Z")
