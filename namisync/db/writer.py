"""Serialized explicit SQLite transactions with bounded lock retry."""

from __future__ import annotations

import sqlite3
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import TypeVar

from .connections import DEFAULT_BUSY_TIMEOUT_MS


T = TypeVar("T")
DEFAULT_RETRY_TIMEOUT_SECONDS = 10.0


class RecordingError(RuntimeError):
    """A ledger/history transaction could not be recorded."""


class RecordingBusyError(RecordingError):
    """The database gave this writer no turn within the configured bound."""


class TokenConflictError(RecordingError):
    """An idempotency token was reused for a different immutable payload."""


def _is_busy(error: sqlite3.OperationalError) -> bool:
    code = getattr(error, "sqlite_errorcode", None)
    return type(code) is int and code & 0xFF in (
        sqlite3.SQLITE_BUSY,
        sqlite3.SQLITE_LOCKED,
    )


class SerializedWriter:
    """One in-process owner for a writable SQLite connection."""

    def __init__(
        self,
        path: str | Path,
        connect: Callable[..., sqlite3.Connection],
        *,
        busy_timeout_ms: int = DEFAULT_BUSY_TIMEOUT_MS,
        retry_timeout_seconds: float = DEFAULT_RETRY_TIMEOUT_SECONDS,
        retry_interval_seconds: float = 0.025,
        monotonic: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if retry_timeout_seconds < 0 or retry_interval_seconds < 0:
            raise ValueError("retry bounds cannot be negative")
        self.path = Path(path).resolve()
        self._connection = connect(self.path, busy_timeout_ms=busy_timeout_ms)
        self._busy_timeout_ms = int(busy_timeout_ms)
        self._retry_timeout = retry_timeout_seconds
        self._retry_interval = retry_interval_seconds
        self._monotonic = monotonic
        self._sleep = sleep
        self._lock = threading.RLock()
        self._last_turn_at = float("-inf")
        self._closed = False

    def transact(self, operation: Callable[[sqlite3.Connection], T]) -> T:
        """Commit ``operation`` in its own transaction, waiting for its turn.

        The retry bound limits how long the database gives this writer no turn,
        not how long this caller queues: it runs from the call or from the end
        of the last transaction that got SQLite's write lock, whichever is
        later. One that met only contention does not restart it, so a held
        database fails the whole queue together, not one caller after another.

        A caller's total wait has no limit while other turns keep completing:
        when its lock wait times out it rejoins at the back. A finite queue
        drains; callers that keep returning can pass it over repeatedly once
        one round of their turns takes longer than the bound.
        """

        entered_at = self._monotonic()
        while not self._lock.acquire(
            timeout=max(0.0, self._deadline(entered_at) - self._monotonic())
        ):
            if self._monotonic() >= self._deadline(entered_at):
                raise RecordingBusyError(
                    f"database remained busy for {self._retry_timeout:.3f}s"
                )
        had_turn = False
        try:
            self._require_open()
            deadline = self._deadline(entered_at)
            attempted = False
            last_busy_error: sqlite3.OperationalError | None = None
            while True:
                remaining = deadline - self._monotonic()
                if remaining <= 0 and (attempted or self._retry_timeout > 0):
                    raise RecordingBusyError(
                        f"database remained busy for {self._retry_timeout:.3f}s"
                    ) from last_busy_error
                busy_timeout_ms = min(
                    self._busy_timeout_ms,
                    max(0, int(remaining * 1_000)),
                )
                try:
                    self._connection.execute(
                        f"PRAGMA busy_timeout = {busy_timeout_ms}"
                    )
                    self._connection.execute("BEGIN IMMEDIATE")
                    had_turn = True
                    result = operation(self._connection)
                    self._connection.commit()
                    return result
                except sqlite3.OperationalError as error:
                    self._connection.rollback()
                    if not _is_busy(error):
                        raise RecordingError(str(error)) from error
                    attempted = True
                    last_busy_error = error
                    remaining = deadline - self._monotonic()
                    if remaining <= 0:
                        raise RecordingBusyError(
                            f"database remained busy for {self._retry_timeout:.3f}s"
                        ) from error
                    self._sleep(min(self._retry_interval, remaining))
                except sqlite3.Error as error:
                    self._connection.rollback()
                    raise RecordingError(str(error)) from error
                except BaseException:
                    self._connection.rollback()
                    raise
        finally:
            if had_turn:
                self._last_turn_at = self._monotonic()
            self._lock.release()

    def _deadline(self, entered_at: float) -> float:
        return max(entered_at, self._last_turn_at) + self._retry_timeout

    def flush(self) -> None:
        """Commands commit eagerly; retaining this boundary freezes the API."""

        with self._lock:
            self._require_open()
            self._connection.execute("SELECT 1").fetchone()

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._connection.close()
            self._closed = True

    def _require_open(self) -> None:
        if self._closed:
            raise RecordingError("database writer is closed")

    def __enter__(self) -> SerializedWriter:
        self._require_open()
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        self.close()
