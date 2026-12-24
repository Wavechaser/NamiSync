"""BUG-0480: many sessions finalizing together share one History writer.

The writer's own time is a counter that only a turn or a retry advances, and
the first turn waits until every session has asked for one, so each run has the
same queue and no test sleeps.
"""

from __future__ import annotations

from contextlib import closing
from pathlib import Path
import sqlite3
from threading import Condition, Thread, get_ident

import pytest

from namisync.core.events import CORE_EVENT_SCHEMA_VERSION, Envelope, StateChanged
from namisync.core.evidence import RecordingStatus
from namisync.core.session import OperationResult, SessionId, SessionRecord, SessionState
from namisync.db.history import HistoryContext, HistoryStore
from namisync.db.schema import initialize_history
from namisync.db.writer import RecordingBusyError, RecordingError

from _db_fixtures import FakeClock, NOW


SESSIONS = 8
BOUND = 5.0
HANG_GUARD = 30


class _WriterTime:
    """The writer's clock. A thread has asked for a turn once it reads it."""

    def __init__(self) -> None:
        self.now = 0.0
        self._asked: set[int] = set()
        self._changed = Condition()

    def monotonic(self) -> float:
        with self._changed:
            self._asked.add(get_ident())
            self._changed.notify_all()
            return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds

    def wait_for_all(self) -> None:
        with self._changed:
            assert self._changed.wait_for(
                lambda: len(self._asked) == SESSIONS, HANG_GUARD
            )


class _TurnConnection:
    """The writer's real connection, with a call before and after each commit."""

    def __init__(self, connection: sqlite3.Connection, at_commit, committed) -> None:
        self._connection = connection
        self._at_commit = at_commit
        self._committed = committed
        self.turns = 0

    def __getattr__(self, name: str):
        return getattr(self._connection, name)

    def commit(self) -> None:
        self.turns += 1
        self._at_commit(self.turns)
        self._connection.commit()
        self._committed()


def _finalize_together(
    path: Path, at_commit, committed=lambda: None,
) -> tuple[dict[str, object], _WriterTime, int]:
    """Finalize every session at once; return each outcome, the time and the turns."""

    time = _WriterTime()
    outcomes: dict[str, object] = {}
    with HistoryStore(
        path, clock=FakeClock(), busy_timeout_ms=0, retry_timeout_seconds=BOUND,
    ) as store:
        writer = store._writer
        writer._monotonic, writer._sleep = time.monotonic, time.sleep
        connection = writer._connection = _TurnConnection(
            writer._connection, lambda turn: at_commit(time, turn), committed
        )
        observers = {}
        for index in range(SESSIONS):
            record = SessionRecord(
                SessionId(f"{index + 1:032x}"), "sync", SessionState.PENDING, (),
                b"opaque", True, 1, NOW,
            )
            token = f"run-{index}"
            observers[token] = store.observer(record, HistoryContext(token, "host-1"))
            observers[token].on_event(Envelope(
                record.session_id, 1, NOW, CORE_EVENT_SCHEMA_VERSION,
                StateChanged(SessionState.CANCELING),
            ))

        def finalize(token: str) -> None:
            try:
                outcomes[token] = observers[token].finalize(
                    OperationResult(SessionState.CANCELED, canceled=True)
                )
            except BaseException as error:
                outcomes[token] = error

        threads = [
            Thread(target=finalize, args=(token,), daemon=True) for token in observers
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(HANG_GUARD)
        assert len(outcomes) == SESSIONS
        for observer in observers.values():
            observer.close()
    return outcomes, time, connection.turns


def _finalized(path: Path) -> set[str]:
    with closing(sqlite3.connect(path)) as connection:
        return {
            token for (token,) in connection.execute(
                "SELECT run_token FROM history_runs WHERE terminal_payload_hash IS NOT NULL"
            )
        }


@pytest.mark.parametrize("failed_turns", [(), (3,), tuple(range(1, SESSIONS))])
def test_a_burst_longer_than_the_retry_bound_finalizes_every_session(
    tmp_path: Path, failed_turns: tuple[int, ...],
) -> None:
    def one_second(time: _WriterTime, turn: int) -> None:
        if turn == 1:
            time.wait_for_all()
        time.now += 1.0
        if turn in failed_turns:
            raise sqlite3.OperationalError("disk I/O error")

    path = tmp_path / "history.db"
    outcomes, time, turns = _finalize_together(path, one_second)

    assert time.now == SESSIONS > BOUND
    assert turns == SESSIONS
    failed = {
        token for token, outcome in outcomes.items() if isinstance(outcome, BaseException)
    }
    assert len(failed) == len(failed_turns)
    assert {type(outcomes[token]) for token in failed} <= {RecordingError}
    assert all(
        outcome is RecordingStatus.OK
        for token, outcome in outcomes.items() if token not in failed
    )
    # Only a session whose own transaction committed was told so.
    assert _finalized(path) == set(outcomes) - failed


def test_a_held_database_fails_the_whole_queue_one_bound_after_the_last_turn(
    tmp_path: Path,
) -> None:
    path = initialize_history(tmp_path / "history.db")
    with closing(
        sqlite3.connect(path, isolation_level=None, check_same_thread=False)
    ) as other:

        def three_seconds(time: _WriterTime, turn: int) -> None:
            assert turn == 1
            time.wait_for_all()
            time.now += 3.0

        outcomes, time, turns = _finalize_together(
            path, three_seconds, lambda: other.execute("BEGIN IMMEDIATE")
        )

    assert time.now == pytest.approx(3.0 + BOUND)
    assert turns == 1
    (finalized,) = _finalized(path)
    assert outcomes.pop(finalized) is RecordingStatus.OK
    assert {type(outcome) for outcome in outcomes.values()} == {RecordingBusyError}
