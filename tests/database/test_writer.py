from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from namisync.db.writer import RecordingBusyError, RecordingError, SerializedWriter


@pytest.mark.parametrize("committed", [False, True])
def test_only_active_transaction_can_confirm_rollback_after_commit_error(
    tmp_path: Path, committed: bool,
) -> None:
    class NotCommitted(RecordingError):
        pass

    class LostReply(sqlite3.Connection):
        def commit(self):
            if not committed:
                raise sqlite3.OperationalError("commit failed")
            super().commit()
            error = sqlite3.OperationalError("lost commit reply")
            error.sqlite_errorcode = sqlite3.SQLITE_BUSY
            raise error

    path = tmp_path / "ledger.db"
    connection = sqlite3.connect(path, factory=LostReply)
    connection.execute("CREATE TABLE changes (n INTEGER)")
    with SerializedWriter(path, lambda path, **kwargs: connection) as writer:
        with pytest.raises(RecordingError) as caught:
            writer.transact(lambda db: db.execute("INSERT INTO changes VALUES (1)"),
                            not_committed=NotCommitted)
        assert isinstance(caught.value, NotCommitted) is not committed
        assert connection.execute("SELECT n FROM changes").fetchall() == ([(1,)] if committed else [])


class _FakeClock:
    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


class _BusyConnection:
    def __init__(
        self,
        clock: _FakeClock,
        *,
        message: str = "database is locked",
        error_code: int = sqlite3.SQLITE_BUSY | (2 << 8),
    ) -> None:
        self._clock = clock
        self._message = message
        self._error_code = error_code
        self.begin_times: list[float] = []
        self.busy_timeouts: list[int] = []
        self.closed = False

    def execute(self, statement: str):
        if statement.startswith("PRAGMA busy_timeout = "):
            self.busy_timeouts.append(int(statement.rsplit(" ", 1)[-1]))
            return self
        assert statement == "BEGIN IMMEDIATE"
        self.begin_times.append(self._clock.now)
        error = sqlite3.OperationalError(self._message)
        error.sqlite_errorcode = self._error_code
        raise error

    def rollback(self) -> None:
        pass

    def close(self) -> None:
        self.closed = True


@pytest.mark.parametrize(
    "error_code",
    [
        sqlite3.SQLITE_BUSY | (2 << 8),
        sqlite3.SQLITE_LOCKED | (3 << 8),
    ],
)
def test_writer_caps_busy_wait_and_sleep_to_one_retry_deadline(
    tmp_path: Path,
    error_code: int,
) -> None:
    clock = _FakeClock()
    connection = _BusyConnection(clock, error_code=error_code)
    writer = SerializedWriter(
        tmp_path / "ledger.db",
        lambda path, *, busy_timeout_ms: connection,
        busy_timeout_ms=5_000,
        retry_timeout_seconds=0.1,
        retry_interval_seconds=1.0,
        monotonic=clock.monotonic,
        sleep=clock.sleep,
    )

    with pytest.raises(RecordingBusyError):
        writer.transact(lambda database: None)

    assert connection.begin_times == [0.0]
    assert connection.busy_timeouts == [100]
    assert clock.sleeps == [pytest.approx(0.1)]
    writer.close()
    assert connection.closed


@pytest.mark.parametrize("turns", [0, 3])
def test_a_wait_for_the_in_process_lock_ends_one_bound_after_the_last_turn(
    tmp_path: Path, turns: int,
) -> None:
    class UnavailableLock:
        """Another caller's turn ends halfway through each of the first waits."""

        def __init__(self) -> None:
            self.timeouts: list[float] = []
            self.last_turn_at = 0.0

        def acquire(self, *, timeout: float) -> bool:
            self.timeouts.append(timeout)
            if len(self.timeouts) <= turns:
                self.last_turn_at = clock.now + timeout / 2
                writer._last_turn_at = self.last_turn_at
            clock.now += timeout
            return False

        def release(self) -> None:
            raise AssertionError("an unacquired lock cannot be released")

    clock = _FakeClock()
    connection = _BusyConnection(clock)
    writer = SerializedWriter(
        tmp_path / "ledger.db",
        lambda path, *, busy_timeout_ms: connection,
        retry_timeout_seconds=0.1,
        monotonic=clock.monotonic,
    )
    lock = UnavailableLock()
    original_lock = writer._lock
    writer._lock = lock
    try:
        with pytest.raises(RecordingBusyError):
            writer.transact(lambda database: None)

        assert len(lock.timeouts) == turns + 1
        assert clock.now == pytest.approx(lock.last_turn_at + 0.1)
        assert connection.begin_times == []
    finally:
        writer._lock = original_lock
        writer.close()


def test_writer_does_not_retry_non_contention_error_with_busy_word(
    tmp_path: Path,
) -> None:
    clock = _FakeClock()
    connection = _BusyConnection(
        clock,
        message="no such table: busy_jobs",
        error_code=sqlite3.SQLITE_ERROR,
    )
    writer = SerializedWriter(
        tmp_path / "ledger.db",
        lambda path, *, busy_timeout_ms: connection,
        retry_timeout_seconds=1.0,
        monotonic=clock.monotonic,
        sleep=clock.sleep,
    )
    try:
        with pytest.raises(RecordingError, match="no such table: busy_jobs"):
            writer.transact(lambda database: None)

        assert connection.begin_times == [0.0]
        assert clock.sleeps == []
    finally:
        writer.close()


def test_writer_does_not_begin_after_positive_budget_expires_in_lock_wait(
    tmp_path: Path,
) -> None:
    class DeadlineLock:
        def __init__(self, clock: _FakeClock) -> None:
            self._clock = clock
            self.released = False

        def acquire(self, *, timeout: float) -> bool:
            assert timeout == pytest.approx(0.1)
            self._clock.now += timeout
            return True

        def release(self) -> None:
            self.released = True

    clock = _FakeClock()
    connection = _BusyConnection(clock)
    writer = SerializedWriter(
        tmp_path / "ledger.db",
        lambda path, *, busy_timeout_ms: connection,
        retry_timeout_seconds=0.1,
        monotonic=clock.monotonic,
    )
    lock = DeadlineLock(clock)
    original_lock = writer._lock
    writer._lock = lock
    try:
        with pytest.raises(RecordingBusyError):
            writer.transact(lambda database: None)

        assert lock.released
        assert connection.begin_times == []
    finally:
        writer._lock = original_lock
        writer.close()


def test_zero_retry_budget_still_allows_one_immediate_attempt(
    tmp_path: Path,
) -> None:
    writer = SerializedWriter(
        tmp_path / "ledger.db",
        lambda path, *, busy_timeout_ms: sqlite3.connect(
            path,
            isolation_level=None,
        ),
        retry_timeout_seconds=0,
    )
    try:
        assert writer.transact(
            lambda database: database.execute("SELECT 1").fetchone()[0]
        ) == 1
    finally:
        writer.close()
