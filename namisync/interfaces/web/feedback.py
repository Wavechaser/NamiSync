"""Window-wide progress and attention. No shell calls on task or exit threads."""

from __future__ import annotations

import time
from contextlib import suppress
from dataclasses import replace
from ctypes import WinDLL, c_void_p
from threading import Event, Lock, Thread
from typing import Callable

from namisync.interfaces.task_port import TaskSetupLocationView
from namisync.workflows.views import SessionRecordView

from .notification_preferences import SYNC_VERIFY_STARTED
from .notifications import FinishGroups, Summary, show_banner
from .taskbar import Taskbar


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
    def __init__(self, app_id: str | None = None) -> None:
        self._lock = Lock()
        self._wake = Event()
        self._closed = False
        self._background = False
        self._epoch = 0
        self._error = False
        self._last_change = 0.0
        self._attention = FinishGroups()
        self._app_id = app_id
        self._selected = frozenset()
        self._alerts = FinishGroups()
        self._alert_wake = Event()

    def select_notifications(self, kinds: frozenset[str]) -> None:
        with self._lock:
            if kinds != self._selected:
                self._selected = kinds
                self._alerts = FinishGroups()
                self._alert_wake.set()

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
        if self._app_id:
            Thread(target=self._deliver, args=(hwnd,), name="namisync-banners", daemon=True).start()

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
            self._error = False
            self._attention = FinishGroups()
            self._alerts = FinishGroups()
            self._alert_wake.set()
            self._wake.set()

    def _deactivate(self, *_args: object) -> None:
        with self._lock:
            self._background = True
            self._wake.set()

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._wake.set()
            self._alert_wake.set()

    def started(self) -> None:
        with self._lock:
            self._error = False
            self._last_change = time.monotonic()
            self._wake.set()

    def capture_verification(self, session_id: str) -> Callable[[tuple[TaskSetupLocationView, ...]], None] | None:
        with self._lock:
            if not self._background or SYNC_VERIFY_STARTED not in self._selected:
                return None
            alerts = self._alerts

        def publish(folders: tuple[TaskSetupLocationView, ...]) -> None:
            with self._lock:
                if self._closed or alerts is not self._alerts:
                    return
                labels = tuple(folder.rail_label for folder in folders)
                phase = Summary("sync-execution", total=0, started=1, folders=labels)
                alerts.add_alert(time.monotonic(), session_id, phase)
                self._alert_wake.set()

        return publish

    def capture(
        self, record: SessionRecordView, *, provisional: bool = False,
    ) -> Callable[[tuple[TaskSetupLocationView, ...]], None]:
        """Remember focus at finish even when the new task is still provisional."""
        with self._lock:
            epoch = self._epoch if self._background else None
            finished = time.monotonic()
            alerts = self._alerts if record.kind in self._selected else None
        summary = Summary.from_record(record)
        error = bool(summary.failed or summary.mismatched)

        def publish(folders: tuple[TaskSetupLocationView, ...] = ()) -> None:
            with self._lock:
                self._wake.set()
                if epoch != self._epoch or self._closed:
                    return
                if finished >= self._last_change and (error or provisional):
                    self._error = error
                    self._last_change = finished
                if error:
                    self._attention.add(finished, summary)
                if alerts is self._alerts:
                    # A provisional result becomes countable only now.
                    # Never backdate an already populated banner window.
                    # Setup may supply the folders after an early finish.
                    labels = tuple(folder.rail_label for folder in folders)
                    alerts.add_alert(time.monotonic(), record.session_id, replace(summary, folders=labels))
                    self._alert_wake.set()

        return publish

    def _deliver(self, hwnd: int) -> None:
        # Keep a stalled WinRT call independent of the taskbar and shutdown.
        foreground = WinDLL("user32").GetForegroundWindow
        foreground.restype = c_void_p
        while True:
            with self._lock:
                if self._closed:
                    return
                self._alert_wake.clear()
                alerts = self._alerts
                now = time.monotonic()
                due = alerts.take(now)
                wait = None if alerts.deadline is None else alerts.deadline - now
            if due is None:
                self._alert_wake.wait(wait)
                continue

            def current() -> bool:
                if foreground() == hwnd:
                    return False
                with self._lock:
                    return alerts is self._alerts and not self._closed

            # No retry: a failed return may already have shown the banner.
            with suppress(Exception):
                show_banner(self._app_id, due, current)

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
                    due = self._attention.take(now)
                    epoch = self._epoch
                    timeout = 0.25 if active else (5.0 if self._error else None)
                    if self._attention.deadline is not None:
                        remaining = self._attention.deadline - now
                        timeout = min(timeout, remaining) if timeout is not None else remaining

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
