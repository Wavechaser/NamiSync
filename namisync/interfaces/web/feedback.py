"""Window-wide progress and attention. No shell calls on task or exit threads."""

from __future__ import annotations

import time
from contextlib import suppress
from ctypes import WinDLL, c_void_p
from threading import Event, Lock, Thread
from typing import Callable

from namisync.workflows.views import SessionRecordView

from .taskbar import Taskbar


_ATTENTION = frozenset({"sync-execution", "baseline", "verify", "rebaseline"})
_GROUP_SECONDS = 2.0
Progress = tuple[str, float | None]


def _progress(active: tuple[Progress, ...], error: bool) -> Progress:
    if not active:
        return ("error" if error else "none", None)
    running = [percent for state, percent in active if state == "running"]
    if not running:
        return "paused", active[0][1] if len(active) == 1 else None
    if len(running) == 1 and running[0] is not None:
        return "normal", running[0]
    return "indeterminate", None


class DesktopFeedback:
    def __init__(self) -> None:
        self._lock = Lock()
        self._wake = Event()
        self._closed = False
        self._background = False
        self._epoch = 0
        self._error = False
        self._last_change = 0.0
        self._flashed_until = 0.0
        self._flash_at: float | None = None
        self._flash_due = False

    def bind(self, native: object, registry: object) -> None:
        hwnd = native.Handle.ToInt64()
        # Windows can show us inactive. Minimizing that window will not
        # produce a Deactivate event, since it never had focus.
        self._deactivate()
        native.Activated += self._activate
        native.Deactivate += self._deactivate
        native.Resize += self._resize
        Thread(
            target=self._run, args=(hwnd, registry.feedback_progress),
            name="namisync-taskbar", daemon=True,
        ).start()

    def _resize(self, native: object, _event: object) -> None:
        if int(native.WindowState) == 1:  # FormWindowState.Minimized
            self._deactivate()

    def _activate(self, *_args: object, sampled: bool = False) -> None:
        with self._lock:
            # WinForms events or task delivery during the native read
            # supersede that sample and have already requested another.
            if sampled and (not self._background or self._wake.is_set()):
                return
            self._background = False
            self._epoch += 1
            self._error = self._flash_due = False
            self._flash_at = None
            self._wake.set()

    def _deactivate(self, *_args: object) -> None:
        with self._lock:
            self._background = True
            self._wake.set()

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._wake.set()

    def started(self) -> None:
        with self._lock:
            self._error = False
            self._last_change = time.monotonic()
            self._wake.set()

    def capture(self, record: SessionRecordView, *, provisional: bool = False) -> Callable[[], None]:
        """Remember focus at finish even when the new task is still provisional."""
        with self._lock:
            epoch = self._epoch if self._background else None
            finished = time.monotonic()
        result = record.result
        error = record.state in {"failed", "refused"} or (
            result is not None and (
                result.headline in {"failed", "refused", "partial"}
                or result.integrity == "mismatch"
            )
        )
        attention = error or record.kind in _ATTENTION

        def publish() -> None:
            with self._lock:
                self._wake.set()
                if epoch != self._epoch or self._closed:
                    return
                if finished >= self._last_change and (error or provisional):
                    self._error = error
                    self._last_change = finished
                if attention and finished >= self._flashed_until:
                    if self._flash_at is not None and finished >= self._flash_at:
                        self._flash_due = True
                        self._flashed_until = self._flash_at
                        self._flash_at = None
                    if self._flash_at is None:
                        self._flash_at = finished + _GROUP_SECONDS
                    elif finished + 2 * _GROUP_SECONDS <= self._flash_at:
                        # A recovered receipt belongs entirely before the
                        # pending group. Don't consume the newer deadline.
                        self._flash_due = True
                        self._flashed_until = finished + _GROUP_SECONDS
                    else:
                        self._flash_at = min(self._flash_at, finished + _GROUP_SECONDS)

        return publish

    def _run(self, hwnd: int, sample: Callable[[], tuple[Progress, ...]]) -> None:
        foreground = WinDLL("user32").GetForegroundWindow
        foreground.restype = c_void_p
        bar = Taskbar(hwnd)
        shown = ("none", None)
        flashed = None
        refresh = 0.0
        try:
            while True:
                self._wake.clear()
                with self._lock:
                    if self._closed:
                        break
                # Never enter the registry under the feedback lock. Delivery
                # takes these locks in the opposite order.
                active = sample()
                now = time.monotonic()
                if foreground() == hwnd:
                    self._activate(sampled=True)
                with self._lock:
                    if self._closed:
                        break
                    progress = _progress(active, self._error)
                    if self._flash_at is not None and now >= self._flash_at:
                        self._flash_due = True
                        self._flashed_until = self._flash_at
                        self._flash_at = None
                    due, self._flash_due = self._flash_due, False
                    epoch = self._epoch
                    timeout = 0.25 if active else (5.0 if self._error else None)
                    if self._flash_at is not None:
                        timeout = min(timeout or _GROUP_SECONDS, self._flash_at - now)

                if progress != shown or (progress[0] != "none" and now >= refresh):
                    try:
                        bar.progress(*progress)
                        shown, refresh = progress, now + 5
                    except OSError:
                        # State may have changed before Windows refused the value.
                        shown = ("unknown", None)
                        timeout = min(timeout or 1, 1)
                try:
                    if flashed is not None and flashed != epoch:
                        bar.flash(False)
                        flashed = None
                    if due and foreground() != hwnd:
                        with self._lock:
                            current = epoch == self._epoch and not self._closed
                        if current:
                            bar.flash(True)
                            flashed = epoch
                except OSError:
                    pass
                self._wake.wait(timeout)
        finally:
            with suppress(OSError):
                if flashed is not None:
                    bar.flash(False)
            with suppress(OSError):
                if shown[0] != "none":
                    bar.progress("none", None)
            bar.close()
