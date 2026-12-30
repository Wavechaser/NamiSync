"""Desktop host composition and native lifetime primitives."""

from __future__ import annotations

import ctypes
import importlib
import importlib.resources
import json
import logging
import os
import sys
import time
from ctypes import wintypes
from dataclasses import dataclass, replace
from enum import Enum
from pathlib import Path
from threading import Event, Lock, Thread, Timer
from types import MappingProxyType
from typing import Callable, Protocol, TYPE_CHECKING

from namisync.dispatcher import retire_exception_graph

from .readiness import DesktopReadinessGate, DesktopStartupError

if TYPE_CHECKING:
    from .paths import AppPathLease, AppPaths


_ERROR_ALREADY_EXISTS = 183
_SW_RESTORE = 9
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_MAX_LONG_PATH_CHARS = 32_768
# The Windows SDK inlines GetCurrentProcessToken with this query-only handle.
_CURRENT_PROCESS_TOKEN = -4
_TOKEN_ELEVATION = 20
_TOKEN_INTEGRITY_LEVEL = 25
_WIN_MEDIUM_LABEL_SID = 67
_SECURITY_MAX_SID_SIZE = 68
_EXIT_SUCCESS = 0
_EXIT_STARTUP = 1
_ID_RETRY = 4
_MB_RETRYCANCEL = 0x00000005
_MB_ICONWARNING = 0x00000030
_MB_SETFOREGROUND = 0x00010000
_WM_CLOSE = 0x0010
_ACTIVATION_WAIT_SECONDS = 2.0
_ACTIVATION_POLL_SECONDS = 0.1
_SESSION_END_GRACE = 3.0
_SESSION_END_AUDIT_SECONDS = 1.0
_BATCH_REVIEW_SECONDS = 2.0
_MAX_BATCH_PAIRS = 48
_INSTANCE_BUSY_MESSAGE = (
    "Another NamiSync is starting or closing. Wait for it to finish, then try again."
)
_CLOSE_INCOMPLETE_CAPTION = "NamiSync - Close Incomplete"
_CLOSE_INCOMPLETE_MESSAGE = (
    "NamiSync could not finish closing safely.\n\n"
    "Choose Retry to try the orderly close again. Cancel keeps NamiSync open."
)


class _TokenMandatoryLabel(ctypes.Structure):
    _fields_ = [("sid", wintypes.LPVOID), ("attributes", wintypes.DWORD)]


def _has_standard_process_token() -> bool:
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    get_token_information = advapi32.GetTokenInformation
    get_token_information.argtypes = (
        wintypes.HANDLE,
        ctypes.c_int,
        wintypes.LPVOID,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
    )
    get_token_information.restype = wintypes.BOOL
    is_well_known_sid = advapi32.IsWellKnownSid
    is_well_known_sid.argtypes = (wintypes.LPVOID, ctypes.c_int)
    is_well_known_sid.restype = wintypes.BOOL

    returned_size = wintypes.DWORD()
    elevated = wintypes.DWORD()
    if not get_token_information(
        _CURRENT_PROCESS_TOKEN,
        _TOKEN_ELEVATION,
        ctypes.byref(elevated),
        ctypes.sizeof(elevated),
        ctypes.byref(returned_size),
    ):
        raise ctypes.WinError(ctypes.get_last_error())
    if elevated.value:
        return False

    buffer = ctypes.create_string_buffer(
        ctypes.sizeof(_TokenMandatoryLabel) + _SECURITY_MAX_SID_SIZE
    )
    if not get_token_information(
        _CURRENT_PROCESS_TOKEN,
        _TOKEN_INTEGRITY_LEVEL,
        buffer,
        len(buffer),
        ctypes.byref(returned_size),
    ):
        raise ctypes.WinError(ctypes.get_last_error())
    label = _TokenMandatoryLabel.from_buffer(buffer)
    if not label.sid:
        raise OSError("Windows did not supply a process integrity label")
    return bool(is_well_known_sid(label.sid, _WIN_MEDIUM_LABEL_SID))


class _NativeFolderPicker:
    """Late-bind the created window while using only pywebview's public API."""

    def __init__(self, webview_module: object) -> None:
        self._webview_module = webview_module
        self._window: object | None = None
        self._dialog_lock = Lock()

    def bind(self, window: object) -> None:
        if window is None:
            raise ValueError("folder picker window must be present")
        if self._window is not None:
            raise RuntimeError("folder picker window is already bound")
        self._window = window

    def __call__(self) -> list[str] | tuple[str, ...] | None:
        window = self._window
        if window is None:
            raise RuntimeError("folder picker window is not bound")
        if not self._dialog_lock.acquire(blocking=False):
            raise RuntimeError("folder picker is already active")
        webview_module = self._webview_module
        try:
            return window.create_file_dialog(
                webview_module.FileDialog.FOLDER,
                allow_multiple=False,
            )
        finally:
            self._dialog_lock.release()


@dataclass(frozen=True, slots=True)
class DesktopInstanceIdentity:
    """One injected mutex/title pair shared by holder and activator.

    ``development`` marks the development instance; the host publishes it once
    to each loaded page, which shows its development badge from it (M2-B4).
    """

    mutex_name: str
    window_title: str
    development: bool = False

    def __post_init__(self) -> None:
        if not self.mutex_name or not self.window_title:
            raise ValueError("desktop instance identity values must be non-empty")


def production_instance_identity() -> DesktopInstanceIdentity:
    """Return the fixed, version- and data-root-independent product identity."""

    return DesktopInstanceIdentity(
        mutex_name=r"Local\NamiSync.Desktop",
        window_title="NamiSync",
    )


def development_instance_identity() -> DesktopInstanceIdentity:
    """Return the identity of the default development root (M2-A1)."""

    return DesktopInstanceIdentity(
        mutex_name=r"Local\NamiSync.Development.Desktop",
        window_title="NamiSync [Development]",
        development=True,
    )


def _notification_id(identity: DesktopInstanceIdentity) -> str | None:
    # An injected desktop never inherits the user's notification registration.
    if identity == production_instance_identity():
        return "NamiSync.Desktop"
    if identity == development_instance_identity():
        return "NamiSync.Development.Desktop"
    return None


class InstanceNative(Protocol):
    def create_mutex(self, name: str) -> tuple[object, bool]: ...

    def close_handle(self, handle: object) -> None: ...

    def find_window(self, title: str) -> object | None: ...

    def window_belongs_to_current_executable(self, window: object) -> bool: ...

    def window_is_visible(self, window: object) -> bool: ...

    def window_is_minimized(self, window: object) -> bool: ...

    def restore_window(self, window: object) -> None: ...

    def foreground_window(self, window: object) -> bool: ...


class WindowsInstanceNative:
    """Win32 mutex and existing-window activation adapter."""

    def __init__(self) -> None:
        self._kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self._user32 = ctypes.WinDLL("user32", use_last_error=True)
        self._kernel32.CreateMutexW.argtypes = (
            wintypes.LPVOID,
            wintypes.BOOL,
            wintypes.LPCWSTR,
        )
        self._kernel32.CreateMutexW.restype = wintypes.HANDLE
        self._kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
        self._kernel32.CloseHandle.restype = wintypes.BOOL
        self._kernel32.OpenProcess.argtypes = (
            wintypes.DWORD,
            wintypes.BOOL,
            wintypes.DWORD,
        )
        self._kernel32.OpenProcess.restype = wintypes.HANDLE
        self._kernel32.QueryFullProcessImageNameW.argtypes = (
            wintypes.HANDLE,
            wintypes.DWORD,
            wintypes.LPWSTR,
            ctypes.POINTER(wintypes.DWORD),
        )
        self._kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
        self._user32.FindWindowW.argtypes = (wintypes.LPCWSTR, wintypes.LPCWSTR)
        self._user32.FindWindowW.restype = wintypes.HWND
        self._user32.GetWindowThreadProcessId.argtypes = (
            wintypes.HWND,
            ctypes.POINTER(wintypes.DWORD),
        )
        self._user32.GetWindowThreadProcessId.restype = wintypes.DWORD
        self._user32.IsWindowVisible.argtypes = (wintypes.HWND,)
        self._user32.IsWindowVisible.restype = wintypes.BOOL
        self._user32.IsIconic.argtypes = (wintypes.HWND,)
        self._user32.IsIconic.restype = wintypes.BOOL
        self._user32.ShowWindow.argtypes = (wintypes.HWND, ctypes.c_int)
        self._user32.ShowWindow.restype = wintypes.BOOL
        self._user32.SetForegroundWindow.argtypes = (wintypes.HWND,)
        self._user32.SetForegroundWindow.restype = wintypes.BOOL

    def create_mutex(self, name: str) -> tuple[object, bool]:
        ctypes.set_last_error(0)
        handle = self._kernel32.CreateMutexW(None, False, name)
        error = ctypes.get_last_error()
        if not handle:
            raise ctypes.WinError(error)
        return handle, error == _ERROR_ALREADY_EXISTS

    def close_handle(self, handle: object) -> None:
        if not self._kernel32.CloseHandle(handle):
            raise ctypes.WinError(ctypes.get_last_error())

    def find_window(self, title: str) -> object | None:
        window = self._user32.FindWindowW(None, title)
        return window or None

    def window_belongs_to_current_executable(self, window: object) -> bool:
        process_id = wintypes.DWORD()
        if not self._user32.GetWindowThreadProcessId(
            window,
            ctypes.byref(process_id),
        ):
            raise ctypes.WinError(ctypes.get_last_error())
        process = self._kernel32.OpenProcess(
            _PROCESS_QUERY_LIMITED_INFORMATION,
            False,
            process_id.value,
        )
        if not process:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            image = ctypes.create_unicode_buffer(_MAX_LONG_PATH_CHARS)
            size = wintypes.DWORD(len(image))
            if not self._kernel32.QueryFullProcessImageNameW(
                process,
                0,
                image,
                ctypes.byref(size),
            ):
                raise ctypes.WinError(ctypes.get_last_error())
        finally:
            self.close_handle(process)
        observed = os.path.normcase(os.path.abspath(image.value))
        expected = {
            os.path.normcase(os.path.abspath(executable))
            for executable in (
                sys.executable,
                getattr(sys, "_base_executable", sys.executable),
            )
            if isinstance(executable, str) and executable
        }
        return observed in expected

    def window_is_visible(self, window: object) -> bool:
        return bool(self._user32.IsWindowVisible(window))

    def window_is_minimized(self, window: object) -> bool:
        return bool(self._user32.IsIconic(window))

    def restore_window(self, window: object) -> None:
        self._user32.ShowWindow(window, _SW_RESTORE)

    def foreground_window(self, window: object) -> bool:
        return bool(self._user32.SetForegroundWindow(window))


class DesktopInstanceLease:
    """The primary instance's lifetime-held native mutex handle."""

    def __init__(self, handle: object, native: InstanceNative) -> None:
        self._handle = handle
        self._native = native
        self._lock = Lock()

    def close(self) -> None:
        with self._lock:
            handle = self._handle
            if handle is None:
                return
            self._native.close_handle(handle)
            self._handle = None


@dataclass(frozen=True, slots=True)
class DesktopInstanceAdmission:
    """Primary lease or typed losing-instance activation result."""

    lease: DesktopInstanceLease | None
    activated: bool
    activation_error: str | None

    @property
    def is_primary(self) -> bool:
        return self.lease is not None


def acquire_desktop_instance(
    identity: DesktopInstanceIdentity,
    *,
    native: InstanceNative | None = None,
) -> DesktopInstanceAdmission:
    """Acquire the fixed mutex or activate the window with the injected title."""

    adapter = WindowsInstanceNative() if native is None else native
    handle, already_exists = adapter.create_mutex(identity.mutex_name)
    if not already_exists:
        return DesktopInstanceAdmission(
            lease=DesktopInstanceLease(handle, adapter),
            activated=False,
            activation_error=None,
        )

    adapter.close_handle(handle)

    def shown_window() -> object | None:
        # A hidden window is not shown yet or is closing; restoring a closing
        # one would show the dying window again, so either counts as none.
        window = adapter.find_window(identity.window_title)
        if window is None or not adapter.window_is_visible(window):
            return None
        return window

    try:
        # The holder takes the mutex before it creates its window, so a
        # launch in that gap waits briefly for the window to be shown.
        deadline = time.monotonic() + _ACTIVATION_WAIT_SECONDS
        window = shown_window()
        while window is None and time.monotonic() < deadline:
            time.sleep(_ACTIVATION_POLL_SECONDS)
            window = shown_window()
        if window is None:
            # The holder may have exited during the wait: take its place.
            handle, already_exists = adapter.create_mutex(identity.mutex_name)
            if not already_exists:
                return DesktopInstanceAdmission(
                    lease=DesktopInstanceLease(handle, adapter),
                    activated=False,
                    activation_error=None,
                )
            adapter.close_handle(handle)
            return DesktopInstanceAdmission(
                lease=None,
                activated=False,
                activation_error=_INSTANCE_BUSY_MESSAGE,
            )
        if not adapter.window_belongs_to_current_executable(window):
            return DesktopInstanceAdmission(
                lease=None,
                activated=False,
                activation_error=(
                    "The existing NamiSync window could not be authenticated."
                    " Close NamiSync normally, then try again."
                ),
            )
        # SW_RESTORE also shows a hidden window and un-maximizes a maximized
        # one, so only a minimized window is restored; any other is only
        # foregrounded, even if its holder hid it after the check above.
        if adapter.window_is_minimized(window):
            adapter.restore_window(window)
        if not adapter.foreground_window(window):
            return DesktopInstanceAdmission(
                lease=None,
                activated=False,
                activation_error=(
                    "The existing NamiSync window could not be brought to the foreground."
                    " Use Alt+Tab to switch to NamiSync."
                ),
            )
    except OSError:
        return DesktopInstanceAdmission(
            lease=None,
            activated=False,
            activation_error=(
                "The existing NamiSync window could not be activated."
                " Wait a moment, then try again."
            ),
        )
    return DesktopInstanceAdmission(
        lease=None,
        activated=True,
        activation_error=None,
    )


def _schedule_startup_deadline(
    seconds: float,
    callback: Callable[[], None],
) -> Callable[[], None]:
    timer = Timer(seconds, callback)
    timer.daemon = True
    timer.start()
    return timer.cancel


class _StartupState:
    def __init__(self) -> None:
        self._lock = Lock()
        self._failure: Exception | None = None
        self._destroy_attempted = False

    @property
    def failure(self) -> Exception | None:
        with self._lock:
            return self._failure

    def refuse(self, error: Exception) -> None:
        with self._lock:
            if self._failure is None:
                self._failure = error

    def destroy_once(self, window: object) -> bool:
        with self._lock:
            if self._destroy_attempted:
                return False
            self._destroy_attempted = True
        public_error: Exception | None = None
        try:
            window.destroy()
        except Exception as error:
            public_error = error
        else:
            closed = getattr(getattr(window, "events", None), "closed", None)
            is_set = getattr(closed, "is_set", None)
            if callable(is_set):
                try:
                    closed_landed = is_set()
                except Exception as error:
                    public_error = error
                else:
                    if not closed_landed:
                        public_error = RuntimeError(
                            "public window destroy returned before closure"
                        )
        if public_error is not None:
            _log_cleanup_failure("startup.window_destroy_failed", public_error)
            try:
                _post_native_window_close(window)
            except Exception as fallback_error:
                _log_cleanup_failure(
                    "startup.native_window_close_failed",
                    fallback_error,
                )
                return False
        return True


class _StartupDatabases:
    """Run startup database work on one non-daemon worker the host joins."""

    def __init__(self, work: Callable[[], None]) -> None:
        self._work = work
        self._done = Event()
        self._failure: Exception | None = None
        self._thread: Thread | None = None

    def start(self) -> None:
        thread = Thread(
            target=self._run,
            name="namisync-startup-databases",
            daemon=False,
        )
        thread.start()
        self._thread = thread

    def _run(self) -> None:
        # Ready only when the work returns; anything else keeps readiness shut.
        failure: Exception | None = DesktopStartupError(
            "NamiSync could not finish preparing its databases"
        )
        try:
            self._work()
            failure = None
        except Exception as error:
            failure = error
        finally:
            self._failure = failure
            self._done.set()

    def wait(self) -> Exception | None:
        """Wait for the work to end; return its failure, or None when ready."""

        self._done.wait()
        return self._failure

    @property
    def failure(self) -> Exception | None:
        """The ended work's failure, without waiting; None until it ends."""

        if not self._done.is_set():
            return None
        return self._failure

    def join(self) -> None:
        thread = self._thread
        if thread is not None:
            thread.join()


# The startup notice's wording, all of it: the host writes only these fixed
# strings, chosen by phase and role, never a path or other data.
_NOTICE_STARTING_HEADING = "Starting NamiSync"
_NOTICE_UPDATING_HEADING = "Updating the databases"
_NOTICE_STATUS = MappingProxyType({
    ("checking", None): "Checking the databases…",
    ("backing-up", "ledger"): "Creating a backup of the ledger…",
    ("backing-up", "history"): "Creating a backup of History…",
    ("checking-backup", "ledger"): "Checking the backup…",
    ("checking-backup", "history"): "Checking the backup…",
    ("updating", "ledger"): "Updating the ledger…",
    ("updating", "history"): "Updating History…",
    ("checking-update", "ledger"): "Checking the updated ledger…",
    ("checking-update", "history"): "Checking the updated History…",
    ("creating", None): "Creating the databases…",
    ("creating", "ledger"): "Creating the ledger…",
    ("creating", "history"): "Creating History…",
})
_NOTICE_OPENING = "Opening NamiSync…"
_NOTICE_UPDATE_PHASES = frozenset({
    "backing-up", "checking-backup", "updating", "checking-update",
})
_NOTICE_UPDATE_ADVISORY = "NamiSync opens when the update finishes."
_NOTICE_CLOSE_AFTER_UPDATE = "NamiSync closes when the update finishes."
_NOTICE_CLOSE_AFTER_START = "NamiSync closes when startup finishes."
_NOTICE_CLOSING_HEADING = "Closing NamiSync"
_NOTICE_SELECTORS = (
    "#startup-notice",
    "#startup-notice-heading",
    "#startup-notice-status",
    "#startup-notice-advisory",
)
# Changes a line's one text node in place. Replacing the node, as pywebview's
# text setter does with textContent, leaves the accessibility tree without
# the line's text until the next layout, so the line reads empty meanwhile.
# Selector and text arrive as JSON string literals, so any wording is safe.
_NOTICE_TEXT_SCRIPT = (
    "(function(){{var e=document.querySelector({selector});if(!e)return;"
    "var t=e.firstChild;if(t&&t.nodeType===3&&!t.nextSibling)t.data={text};"
    "else e.textContent={text};}})()"
)
_UNSHOWN = object()


class _StartupNotice:
    """Show the startup database work in the page's static notice (B21 O2b).

    Every start shows it from its first loaded document until the page's
    startup removes it. Reports only record the latest state; a short-lived
    worker writes it, so neither the database worker nor the window's thread
    ever waits on the page, and a failed write changes nothing but the notice.
    """

    def __init__(self, window: object) -> None:
        self._window = window
        self._lock = Lock()
        self._presentation_lock = Lock()
        self._status: str | None = None
        self._updating = False
        self._opening = False
        self._closing = False
        self._close_status: str | None = None
        self._loaded = False
        self._retired = False
        self._elements: tuple[object, ...] | None = None
        self._shown: dict[str, object] = {}

    def report(self, phase: str, role: str | None) -> None:
        """Record the database phase now starting; unknown phases are ignored."""

        status = _NOTICE_STATUS.get((phase, role))
        if status is None:
            return
        with self._lock:
            if self._opening:
                return
            self._status = status
            if phase in _NOTICE_UPDATE_PHASES:
                self._updating = True
            shown = self._shows()
        if shown:
            self._start_render()

    def open(self) -> None:
        """The databases are ready; the page finishes opening."""

        with self._lock:
            self._opening = True
            self._status = _NOTICE_OPENING
            shown = self._shows()
        if shown:
            self._start_render()

    def request_close(self) -> None:
        """A close was requested and is held until startup finishes."""

        with self._lock:
            if self._closing:
                return
            self._closing = True
            shown = self._shows()
        if shown:
            self._start_render()

    def show_close_status(self, status: str) -> None:
        """A close held while starting is under way: say what it is doing."""

        with self._lock:
            self._close_status = status
            shown = self._shows()
        if shown:
            self._start_render()

    def loaded(self) -> None:
        """The first document has loaded: show the notice from now on."""

        with self._lock:
            if self._loaded or self._retired:
                return
            self._loaded = True
        self._start_render()

    def retire(self) -> None:
        """A replaced or opened document has no notice to write."""

        with self._lock:
            self._retired = True

    def _shows(self) -> bool:
        # Before the first load there is nothing to write; loading renders.
        return self._loaded and not self._retired

    def _view(self) -> tuple[str, str, str | None] | None:
        if self._close_status is not None:
            return _NOTICE_CLOSING_HEADING, self._close_status, None
        if self._status is None:
            return None
        updating = self._updating and not self._opening
        if self._closing:
            advisory = (
                _NOTICE_CLOSE_AFTER_UPDATE if updating else _NOTICE_CLOSE_AFTER_START
            )
        else:
            advisory = _NOTICE_UPDATE_ADVISORY if updating else None
        heading = _NOTICE_UPDATING_HEADING if updating else _NOTICE_STARTING_HEADING
        return heading, self._status, advisory

    def _start_render(self) -> None:
        try:
            Thread(
                target=self._render,
                name="namisync-startup-notice",
                daemon=True,
            ).start()
        except Exception as error:
            _log_presentation_failure("startup.notice_worker_start_failed", error)

    def _render(self) -> None:
        with self._presentation_lock:
            with self._lock:
                if not self._loaded or self._retired:
                    return
                view = self._view()
            if view is None:
                return
            try:
                self._write(*view)
            except _RendererExitedError:
                return
            except Exception as error:
                _log_presentation_failure("startup.notice_render_failed", error)

    def _write(self, heading: str, status: str, advisory: str | None) -> None:
        elements = self._elements
        if elements is None:
            elements = tuple(
                self._window.dom.get_element(selector)
                for selector in _NOTICE_SELECTORS
            )
            if any(element is None for element in elements):
                with self._lock:
                    opening = self._opening
                if opening:
                    # The databases were ready first, and the page has opened
                    # and removed its notice: nothing is left to show.
                    return
                raise RuntimeError("startup notice elements are unavailable")
            self._elements = elements
        notice, _heading, _status, advisory_element = elements
        shown = self._shown
        # The status before its heading, so no heading shows ahead of it.
        if shown.get("status", _UNSHOWN) != status:
            self._write_text(_NOTICE_SELECTORS[2], status)
            shown["status"] = status
        if shown.get("heading", _UNSHOWN) != heading:
            self._write_text(_NOTICE_SELECTORS[1], heading)
            shown["heading"] = heading
        if advisory is not None and shown.get("advisory", _UNSHOWN) != advisory:
            self._write_text(_NOTICE_SELECTORS[3], advisory)
            shown["advisory"] = advisory
        advised = advisory is not None
        if shown.get("advised", _UNSHOWN) != advised:
            advisory_element.attributes["hidden"] = None if advised else ""
            shown["advised"] = advised
        # Revealed last, so it never shows the markup's placeholder text.
        if not shown.get("revealed", False):
            notice.attributes["hidden"] = None
            shown["revealed"] = True

    def _write_text(self, selector: str, text: str) -> None:
        self._window.run_js(_NOTICE_TEXT_SCRIPT.format(
            selector=json.dumps(selector), text=json.dumps(text),
        ))


def _post_native_window_close(window: object) -> None:
    """Request the normal Win32 close path after public destruction fails."""

    native_handle = window.native.Handle
    to_int64 = getattr(native_handle, "ToInt64", None)
    handle = int(to_int64() if callable(to_int64) else native_handle)
    if handle <= 0:
        raise RuntimeError("desktop window has no native close handle")
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.PostMessageW.argtypes = (
        wintypes.HWND,
        wintypes.UINT,
        wintypes.WPARAM,
        wintypes.LPARAM,
    )
    user32.PostMessageW.restype = wintypes.BOOL
    ctypes.set_last_error(0)
    if not user32.PostMessageW(handle, _WM_CLOSE, 0, 0):
        raise ctypes.WinError(ctypes.get_last_error())


class _ClosePhase(Enum):
    STARTING = "starting"
    OPEN = "open"
    REVIEWING = "reviewing"
    CLOSING = "closing"
    RETRYABLE = "retryable"
    PROGRAMMATIC_CLOSE = "programmatic_close"
    STARTUP_REFUSED = "startup_refused"


@dataclass(frozen=True, slots=True)
class _DesktopCloseHooks:
    reject_dispatch: Callable[[], None]
    wake_waiters: Callable[[], None]
    # Unbounded: database maintenance ends before the bounded wait for its
    # handler starts. Told what it waits for, then None once that ended.
    finish_maintenance: Callable[[Callable[[str | None], None]], None]
    wait_for_handlers: Callable[[], None]


class _DesktopQuiescenceError(RuntimeError):
    """Name the failed close boundary without exposing its private cause."""

    def __init__(self, step: str) -> None:
        super().__init__(f"desktop quiescence failed during {step}")
        self.step = step


def _quiesce_desktop(
    hooks: _DesktopCloseHooks,
    *,
    after_waiters_wake: Callable[[], None] | None = None,
    maintenance_waits: Callable[[str | None], None] = lambda _work: None,
) -> None:
    """Run the one fail-closed bridge/task quiescence sequence."""

    for step, callback in (
        ("dispatch_rejection", hooks.reject_dispatch),
        ("registry_wake", hooks.wake_waiters),
        ("maintenance_wait", lambda: hooks.finish_maintenance(maintenance_waits)),
        ("handler_wait", hooks.wait_for_handlers),
    ):
        try:
            callback()
        except Exception as error:
            raise _DesktopQuiescenceError(step) from error
        if step == "registry_wake" and after_waiters_wake is not None:
            after_waiters_wake()


def _exit_question(work, pairs: int | None) -> str | None:
    if not (work.active or work.unsaved or work.uncertain) and pairs == 0:
        return None
    lines = ["Close NamiSync?"]
    if work.active:
        lines.append(f"Active tasks when you asked to close: {work.active}")
    for count, message in (
        (work.paused, "Saved for Resume"),
        (work.held, "Held for later"),
        (work.stopping, "Tasks to stop before closing"),
    ):
        if count:
            lines.append(f"{message}: {count}")
    if work.unsaved:
        lines.append(f"Unsaved pauses: {work.unsaved}. You can resume these tasks only if you stay open.")
    if work.uncertain:
        lines.append(f"Unconfirmed saves: {work.uncertain}. Reopen NamiSync to check these tasks.")
    if pairs is None:
        lines.append("Could not confirm the pair list. Unsubmitted pairs will be lost.")
    elif pairs:
        lines.append(f"Unsubmitted pairs that will be lost: {pairs}")
    lines.append("Choose No to stay open. Paused and held tasks will wait for Resume.")
    return "\n\n".join(lines)


def _exit_page(window, attempt: int, *, stay: bool = False):
    """Post the exit signal on the UI thread. A stalled renderer cannot hold exit."""
    from System import Func, Object

    control = window.native.browser.webview

    def post():
        if stay:
            control.Enabled = True
            script = f"void globalThis.namiStayOpen({attempt})"
        else:
            control.Enabled = False
            script = f"""(() => {{
              const n = globalThis.namiCloseBatch({attempt});
              return Number.isInteger(n) && n >= -1 && n <= {_MAX_BATCH_PAIRS} ? n : -2;
            }})()"""
        return control.CoreWebView2.ExecuteScriptAsync(script)

    return control.Invoke(Func[Object](post))


def _unsubmitted_pairs(window, attempt, pending) -> int | None:
    deadline = time.monotonic() + _BATCH_REVIEW_SECONDS
    while pending is not None:
        remaining = deadline - time.monotonic()
        if remaining <= 0 or not pending.Wait(int(remaining * 1000)):
            break
        raw = pending.Result
        if raw != "-1":
            if (isinstance(raw, str) and len(raw) <= 2 and raw.isascii()
                    and raw.isdecimal() and int(raw) <= _MAX_BATCH_PAIRS):
                return int(raw)
            break
        time.sleep(0.05)
        pending = _exit_page(window, attempt)
    return None


class _DesktopCloseController:
    """Veto synchronous user closes while one orderly worker owns teardown."""

    def __init__(
        self,
        window: object,
        service: object,
        hooks: _DesktopCloseHooks,
        *,
        window_title: str,
        close_appearance: Callable[[], None] | None = None,
        render_status: Callable[[object, _ClosePhase], None] | None = None,
        retry_prompt: Callable[[], bool] | None = None,
        startup_close_requested: Callable[[], None] | None = None,
        close_status: Callable[[str], None] | None = None,
        accept_close: Callable[[], None] | None = None,
    ) -> None:
        self._window = window
        self._service = service
        self._hooks = hooks
        self._close_appearance = close_appearance or (lambda: None)
        # Told, on the closing thread, of each close vetoed while starting.
        self._on_startup_close = startup_close_requested or (lambda: None)
        # Told each close status as it starts, beside the page's status line.
        self._on_close_status = close_status or (lambda _status: None)
        self._window_title = window_title
        self._render_status = (
            _render_close_status if render_status is None else render_status
        )
        self._uses_bound_status = (
            self._render_status is _ORIGINAL_CLOSE_STATUS_RENDERER
        )
        self._status_target: object | None = None
        self._retry_prompt = (
            (lambda: _show_retry_close_prompt(self._window_title))
            if retry_prompt is None
            else retry_prompt
        )
        self._lock = Lock()
        self._presentation_lock = Lock()
        self._phase = _ClosePhase.STARTING
        self._startup_close_requested = False
        self._prompt_active = False
        self._attempt_done = Event()
        self._attempt_done.set()
        self._service_shutdown_complete = False
        # The database work a close waits for, as the service names it.
        self._maintenance: str | None = None
        self._accept_close = accept_close
        self._review = 0
        self._ending = Event()
        self._prepared = Event()
        self._preparing = Lock()
        self._stopping = 0

    @property
    def service_shutdown_complete(self) -> bool:
        with self._lock:
            return self._service_shutdown_complete

    def _wait_for_attempt(self) -> None:
        self._attempt_done.wait()

    def _is_open(self) -> bool:
        with self._lock:
            return self._phase is _ClosePhase.OPEN

    def _begin_readiness_refusal(
        self,
        record_failure: Callable[[], None],
    ) -> bool | None:
        if not callable(record_failure):
            raise TypeError("readiness failure recorder must be callable")
        start_attempt = False
        with self._lock:
            if self._phase is _ClosePhase.STARTING:
                return False
            if self._phase is _ClosePhase.OPEN:
                self._phase = _ClosePhase.CLOSING
                self._attempt_done.clear()
                start_attempt = True
            elif self._phase is _ClosePhase.STARTUP_REFUSED:
                return False
            else:
                return None
        if start_attempt:
            record_failure()
            self._start_attempt()
        return True

    def _on_closing(self) -> bool | None:
        if self._ending.is_set():
            return False
        start_attempt = False
        start_prompt = False
        starting = False
        with self._lock:
            if self._phase in {
                _ClosePhase.PROGRAMMATIC_CLOSE,
                _ClosePhase.STARTUP_REFUSED,
            }:
                return None
            if self._phase is _ClosePhase.STARTING:
                self._startup_close_requested = True
                starting = True
            elif self._phase is _ClosePhase.OPEN:
                self._phase = _ClosePhase.REVIEWING if self._accept_close is not None else _ClosePhase.CLOSING
                self._attempt_done.clear()
                start_attempt = True
            elif (
                self._phase is _ClosePhase.RETRYABLE
                and not self._prompt_active
            ):
                self._prompt_active = True
                start_prompt = True
        if start_attempt:
            self._start_attempt(review=self._accept_close is not None)
        elif start_prompt:
            self._start_prompt()
        elif starting:
            try:
                self._on_startup_close()
            except Exception as error:
                _log_presentation_failure("startup.close_notice_failed", error)
        return False

    def _mark_loaded(self) -> bool:
        start_attempt = False
        opened = False
        with self._lock:
            if self._phase is _ClosePhase.STARTING:
                if self._startup_close_requested:
                    self._phase = _ClosePhase.CLOSING
                    self._attempt_done.clear()
                    start_attempt = True
                else:
                    self._phase = _ClosePhase.OPEN
                    opened = True
            elif self._phase in (_ClosePhase.OPEN, _ClosePhase.REVIEWING):
                # A replacement still needs the host's reopen guidance
                # if the user decides to keep this window.
                opened = True
        if start_attempt:
            self._start_attempt()
        return opened

    def _mark_startup_refused(self) -> bool:
        with self._lock:
            if self._phase in {
                _ClosePhase.PROGRAMMATIC_CLOSE,
                _ClosePhase.STARTUP_REFUSED,
            }:
                return False
            self._phase = _ClosePhase.STARTUP_REFUSED
            return True

    def _start_attempt(self, *, review: bool = False) -> None:
        try:
            Thread(
                target=self._run_attempt,
                args=(review,),
                name="namisync-desktop-close",
                daemon=True,
            ).start()
        except Exception as error:
            _log_cleanup_failure("shutdown.worker_start_failed", error)
            if review:
                # The next Close still needs the full decision.
                with self._lock:
                    self._phase = _ClosePhase.OPEN
                    self._attempt_done.set()
                return
            self._attempt_done.set()
            self._become_retryable()

    def _end_session(self) -> None:
        """WM_ENDSESSION(TRUE). Windows owns termination when this returns."""
        started = time.monotonic()
        self._ending.set()
        # An ordinary close may already own _preparing and be waiting on History.
        self._service.limit_exit_audit(started + _SESSION_END_AUDIT_SECONDS)

        def pause() -> None:
            with self._preparing:
                if not self._prepared.is_set():
                    try:
                        self._service.prepare_desktop_exit()
                    except Exception as error:
                        _log_cleanup_failure("shutdown.session_pause_failed", error)
                    finally:
                        self._prepared.set()

        if not self._prepared.is_set():
            Thread(target=pause, daemon=True, name="namisync-session-end").start()
            self._prepared.wait(max(0.0, started + _SESSION_END_GRACE - time.monotonic()))

    def _review_exit(self) -> bool:
        self._review += 1
        attempt = self._review
        accepted = False
        try:
            try:
                pending = _exit_page(self._window, attempt)
            except Exception as error:
                _log_presentation_failure("shutdown.batch_start_failed", error)
                pending = None
            with self._preparing:
                if self._ending.is_set():
                    return False
                work = self._service.prepare_desktop_exit()
                self._prepared.set()
            try:
                pairs = _unsubmitted_pairs(self._window, attempt, pending)
            except Exception as error:
                _log_presentation_failure("shutdown.batch_review_failed", error)
                pairs = None
            question = _exit_question(work, pairs)
            if self._ending.is_set():
                return False
            if question is not None and not _confirm_recovery_discard(self._window_title, question):
                return False
            if self._ending.is_set():
                return False
            if work.stopping:
                self._stopping = self._service.desktop_stopping_count()
            self._accept_close()
            accepted = True
            return True
        except Exception as error:
            _log_cleanup_failure("shutdown.review_failed", error)
            return False
        finally:
            if not accepted and not self._ending.is_set():
                self._prepared.clear()
                self._service.stay_open()
                try:
                    _exit_page(self._window, attempt, stay=True)
                except Exception as error:
                    _log_presentation_failure("shutdown.batch_stay_failed", error)

    def _watch_stopping(self) -> None:
        while self._stopping and not self._attempt_done.wait(0.25):
            count = self._service.desktop_stopping_count()
            if self._stopping != count:
                self._stopping = count
                self._show_status(_ClosePhase.CLOSING)

    def _run_attempt(self, review: bool = False) -> None:
        retryable = False
        if review:
            accepted = self._review_exit()
            with self._lock:
                if not accepted:
                    self._phase = _ClosePhase.OPEN
                    self._attempt_done.set()
                    return
                self._phase = _ClosePhase.CLOSING
        try:
            _quiesce_desktop(
                self._hooks,
                after_waiters_wake=lambda: self._start_status(
                    _ClosePhase.CLOSING
                ),
                maintenance_waits=self._show_maintenance,
            )
            if self._stopping:
                try:
                    Thread(target=self._watch_stopping, daemon=True, name="namisync-close-count").start()
                except Exception as error:
                    _log_presentation_failure("shutdown.count_worker_failed", error)
            shutdown = self._service.close()
            while not shutdown.complete and self._stopping and self._service.desktop_stopping_count():
                shutdown = self._service.close()
        except Exception as error:
            _log_cleanup_failure("shutdown.attempt_failed", error)
            retryable = True
        else:
            retryable = self._settle_attempt(shutdown)
        finally:
            self._attempt_done.set()
        if retryable:
            self._become_retryable()

    def _settle_attempt(self, shutdown: object) -> bool:
        if not shutdown.complete:
            logging.getLogger("namisync").error(
                "shutdown.incomplete unfinished_count=%d custody_released=%s",
                len(shutdown.unfinished),
                shutdown.custody_released,
            )
            return True

        should_destroy = False
        with self._lock:
            self._service_shutdown_complete = True
            if self._phase is not _ClosePhase.STARTUP_REFUSED:
                self._phase = _ClosePhase.PROGRAMMATIC_CLOSE
                should_destroy = True
        if not should_destroy:
            return False
        try:
            self._close_appearance()
        except Exception as error:
            _log_presentation_failure("appearance.cleanup_failed", error)
        try:
            self._window.destroy()
        except Exception as error:
            _log_cleanup_failure("shutdown.window_destroy_failed", error)
        return False

    def _become_retryable(self) -> None:
        start_prompt = False
        with self._lock:
            if self._phase is _ClosePhase.STARTUP_REFUSED or self._ending.is_set():
                return
            self._phase = _ClosePhase.RETRYABLE
            if not self._prompt_active:
                self._prompt_active = True
                start_prompt = True
        self._start_status(_ClosePhase.RETRYABLE)
        if start_prompt:
            self._start_prompt()

    def _show_maintenance(self, work: str | None) -> None:
        with self._lock:
            self._maintenance = work
        self._start_status(_ClosePhase.CLOSING)

    def _start_status(self, phase: _ClosePhase) -> None:
        try:
            self._on_close_status(_close_status_message(phase, self._maintenance, self._stopping))
        except Exception as error:
            _log_presentation_failure("shutdown.close_notice_failed", error)
        try:
            Thread(
                target=self._show_status,
                args=(phase,),
                name="namisync-close-status",
                daemon=True,
            ).start()
        except Exception as error:
            _log_cleanup_failure("shutdown.status_worker_start_failed", error)

    def _start_prompt(self) -> None:
        try:
            Thread(
                target=self._run_prompt,
                name="namisync-close-retry",
                daemon=True,
            ).start()
        except Exception as error:
            with self._lock:
                self._prompt_active = False
            _log_cleanup_failure("shutdown.retry_prompt_start_failed", error)

    def _run_prompt(self) -> None:
        retry = False
        try:
            retry = bool(self._retry_prompt())
        except Exception as error:
            _log_cleanup_failure("shutdown.retry_prompt_failed", error)

        start_attempt = False
        with self._lock:
            self._prompt_active = False
            if retry and self._phase is _ClosePhase.RETRYABLE:
                self._phase = _ClosePhase.CLOSING
                self._attempt_done.clear()
                start_attempt = True
        if start_attempt:
            self._start_attempt()
        else:
            # The user kept the window: the page may use its line again.
            self._show_status(_ClosePhase.RETRYABLE)

    def _show_status(self, phase: _ClosePhase) -> None:
        with self._presentation_lock:
            with self._lock:
                if self._phase is not phase:
                    return
                maintenance = self._maintenance
                held = phase is _ClosePhase.CLOSING or self._prompt_active
            try:
                if self._uses_bound_status:
                    status = self._status_target
                    if status is None:
                        logging.getLogger("namisync").error(
                            "shutdown.status_target_unavailable"
                        )
                        return
                    _render_close_status_target(status, phase, maintenance, held=held, stopping=self._stopping)
                else:
                    self._render_status(self._window, phase)
            except _RendererExitedError:
                return
            except Exception as error:
                _log_presentation_failure("shutdown.status_render_failed", error)

    def _bind_status_target(self) -> None:
        if not self._uses_bound_status:
            return
        try:
            status = self._window.dom.get_element("#host-status")
        except Exception as error:
            _log_presentation_failure("shutdown.status_bind_failed", error)
            status = None
        if status is None:
            logging.getLogger("namisync").error(
                "shutdown.status_target_unavailable"
            )
        with self._presentation_lock:
            self._status_target = status


def run_desktop(
    paths: AppPaths,
    identity: DesktopInstanceIdentity,
    *,
    startup_error: Callable[[str], None],
    instance_native: InstanceNative | None = None,
    index_path: str | Path | None = None,
    startup_deadline_scheduler: Callable[
        [float, Callable[[], None]], Callable[[], None]
    ] = _schedule_startup_deadline,
) -> int:
    """Run the secured headed composition and retain every native owner."""

    try:
        standard_token = _has_standard_process_token()
    except (AttributeError, OSError):
        startup_error(
            "NamiSync could not verify its Windows process permissions. "
            "Close this dialog and reopen NamiSync normally."
        )
        return _EXIT_STARTUP
    if not standard_token:
        startup_error(
            "NamiSync desktop requires standard Windows permissions. "
            "Close this dialog and reopen NamiSync normally, without Run as administrator."
        )
        return _EXIT_STARTUP

    lease: DesktopInstanceLease | None = None
    path_lease: AppPathLease | None = None
    service = None
    registry = None
    dispatcher = None
    cosmetics = None
    initial_appearance = None
    close_controller: _DesktopCloseController | None = None
    appearance_controller = None
    from .feedback import DesktopFeedback
    from .notification_preferences import NotificationPreferences

    app_id = _notification_id(identity)
    feedback = DesktopFeedback(app_id)
    document_channel = None
    startup_gate: DesktopReadinessGate | None = None
    startup_databases: _StartupDatabases | None = None
    logging_configured = False
    failure: Exception | None = None

    def close_appearance() -> None:
        nonlocal appearance_controller, document_channel
        feedback.close()
        controller = appearance_controller
        appearance_controller = None
        channel = document_channel
        document_channel = None
        if controller is not None:
            try:
                controller.close()
            except Exception as error:
                _log_presentation_failure("appearance.cleanup_failed", error)
        close_channel = getattr(channel, "close", None)
        if callable(close_channel):
            try:
                close_channel()
            except Exception as error:
                _log_presentation_failure("document_channel.cleanup_failed", error)

    try:
        admission = acquire_desktop_instance(identity, native=instance_native)
        if not admission.is_primary:
            if admission.activation_error is not None:
                startup_error(admission.activation_error)
            return _EXIT_SUCCESS
        lease = admission.lease
        if lease is None:
            raise RuntimeError("primary desktop admission did not retain its mutex")

        path_lease = paths.acquire_lease()
        _configure_logging(paths)
        logging_configured = True
        webview_module = _load_webview()
        _log_startup_dependencies()
        _prepare_webview_host(webview_module)

        # The service opens nothing until asked, so the registry, UI state,
        # commands and window are composed before any database work.
        service = _create_service(paths)
        registry = _task_registry(service)
        registry.set_feedback(feedback)
        notifications = NotificationPreferences(app_id, paths.notifications, feedback.select_notifications)
        notifications.read()
        cosmetics = _ui_state_owner(paths.ui_state)
        initial_appearance = _read_initial_appearance(cosmetics)
        startup_gate = DesktopReadinessGate(startup_deadline_scheduler)

        def acknowledge_readiness(generation: int, challenge: str) -> bool:
            channel = document_channel
            if channel is not None:
                from .document_channel import DocumentPostKind

                acknowledge = getattr(channel, "acknowledge", None)
                if callable(acknowledge):
                    acknowledge(
                        DocumentPostKind.REQUIRED,
                        (generation, challenge),
                    )
            return startup_gate.acknowledge_echo(generation, challenge)

        def acknowledge_appearance(revision: int) -> None:
            channel = document_channel
            if channel is None:
                return
            from .document_channel import DocumentPostKind

            acknowledge = getattr(channel, "acknowledge", None)
            if callable(acknowledge):
                acknowledge(DocumentPostKind.REPLACEABLE, revision)

        from .bridge import NativeFolderDrops

        document = _pending_document()
        drops = NativeFolderDrops(document, startup_gate.command_context)
        slots = _folder_slots()
        picker = _NativeFolderPicker(webview_module)

        def start_auto_prune() -> None:
            try:
                service.start_auto_prune()
            except Exception as error:
                _log_presentation_failure("history.auto_prune_start_failed", error)

        def collect() -> None:
            try:
                window.native.browser.collect_garbage()
            except Exception as error:
                _log_presentation_failure("renderer.collection_failed", error)

        def collect_when_idle() -> None:
            try:
                service.run_when_idle(collect, collection=True)
            finally:
                start_auto_prune()

        from .native_shell import perform_shell_action

        commands = _production_commands(
            shell_action=lambda action, path: perform_shell_action(window, action, path),
            picker=picker,
            take_drop=drops.take,
            slots=slots,
            registry=registry,
            service=service,
            cosmetics=cosmetics,
            notifications=notifications,
            startup_gate=startup_gate,
            readiness_echo=acknowledge_readiness,
            appearance_acknowledged=acknowledge_appearance,
            task_settled=collect_when_idle,
        )
        dispatcher = _bridge_dispatcher(document, commands, startup_gate)
        window = webview_module.create_window(
            identity.window_title,
            _desktop_index_path(index_path),
            js_api=None,
            background_color=_opaque_window_background(initial_appearance),
            transparent=False,
            width=1280,
            height=800,
            min_size=(1024, 640),
        )
        if window is None:
            raise DesktopStartupError("NamiSync could not create its desktop window")
        _expose_bridge_api(window, dispatcher)
        picker.bind(window)

        state = _StartupState()
        notice = _StartupNotice(window)

        def prepare_databases() -> None:
            try:
                notice.report("checking", None)
                def confirm_discard(message: str) -> bool:
                    return _confirm_recovery_discard(identity.window_title, message)

                publish_recovery = service.prepare_recovery(
                    paths.recovery, confirm_discard, registry.bind_recovery_order,
                )
                contract = service.validate_database_contracts()
                if contract.state in ("fresh", "incomplete", "refused"):
                    service.discard_repair_blockers(confirm_discard)
                if contract.state == "fresh":
                    notice.report("creating", None)
                    contract = service.initialize_database_contracts()
                elif contract.state in ("migration-required", "incomplete"):
                    contract, migrated, created = service.upgrade_database_contracts(
                        create=True,
                        report=notice.report,
                    )
                    if migrated:
                        # Roles and source versions only: GUI logs record no paths.
                        logging.getLogger("namisync").info(
                            "startup.databases_migrated %s",
                            " ".join(
                                f"{role}=v{version}" for role, version, _ in migrated
                            ),
                        )
                    for role, _path in created:
                        logging.getLogger("namisync").info(
                            "startup.database_created role=%s reason=missing", role,
                        )
                if contract.state == "ready":
                    publish_recovery()
                    path_lease.bind_databases()
                    notice.report("checking", None)
                    # The bound files are adopted and checked live, so the
                    # first command after opening neither classifies the pair
                    # cold again nor adopts it (B21 O2c).
                    contract = service.adopt_database_contracts()
                if contract.state != "ready":
                    direction = service.desktop_refusal(contract) or (
                        "Close NamiSync and correct the local database pair, then retry."
                    )
                    if "\n" in direction:
                        # Only commands take lines of their own. The dialog is a
                        # message box, whose text cannot be selected.
                        direction += (
                            "\n\nTo copy this message, its commands included, press Ctrl+C."
                        )
                    reason = contract.reason or contract.state
                    raise DesktopStartupError(
                        f"NamiSync database pair refused ({reason}). {direction}"
                    )
                registry.save_release = service.save_task_release
                registry.restore_tasks()
                notice.open()
            except Exception as error:
                # Kept for the dialog even when no page load can deliver it.
                state.refuse(error)
                raise

        startup_databases = _StartupDatabases(prepare_databases)
        close_hooks = _desktop_close_hooks(dispatcher, registry, service)

        def wait_for_handlers_and_databases() -> None:
            close_hooks.wait_for_handlers()
            # A replaced document opens close before the databases are
            # ready; the service never closes under their work.
            startup_databases.join()

        def accept_close() -> None:
            startup_gate.cancel()
            feedback.close()

        close_controller = _DesktopCloseController(
            window,
            service,
            _DesktopCloseHooks(
                reject_dispatch=close_hooks.reject_dispatch,
                wake_waiters=close_hooks.wake_waiters,
                finish_maintenance=close_hooks.finish_maintenance,
                wait_for_handlers=wait_for_handlers_and_databases,
            ),
            window_title=identity.window_title,
            close_appearance=close_appearance,
            startup_close_requested=notice.request_close,
            close_status=notice.show_close_status,
            accept_close=accept_close,
        )

        replacement_retired = False
        document_loads = 0

        def retire_replaced_document() -> None:
            nonlocal replacement_retired
            first_replacement = not replacement_retired
            if first_replacement:
                replacement_retired = True
                notice.retire()
                generation = startup_gate.retire_document()
            dispatcher._retire_document_responses()
            if first_replacement:
                revoke_publication = getattr(
                    appearance_controller, "_revoke_document_publication", None,
                )
                if callable(revoke_publication):
                    try:
                        revoke_publication(generation)
                    except Exception as error:
                        _log_presentation_failure(
                            "appearance.document_revoke_failed", error,
                        )
            replace_document = getattr(document_channel, "replace_document", None)
            if callable(replace_document):
                try:
                    replace_document()
                except Exception as error:
                    _log_presentation_failure(
                        "readiness.document_channel_retire_failed", error,
                    )
            if first_replacement:
                close_controller._mark_loaded()

        def refuse_startup(error: Exception) -> None:
            ordinary_close = close_controller._begin_readiness_refusal(
                lambda: state.refuse(error)
            )
            if ordinary_close is None:
                return
            if ordinary_close:
                return
            state.refuse(error)
            if not close_controller._mark_startup_refused():
                return
            for event, reject in (
                ("startup.dispatch_rejection_failed", dispatcher.begin_close),
                ("startup.registry_wake_failed", registry.begin_close),
            ):
                try:
                    reject()
                except Exception as close_error:
                    _log_cleanup_failure(event, close_error)
            close_appearance()
            state.destroy_once(window)

        def initialize_security() -> None:
            nonlocal appearance_controller
            nonlocal document_channel, document_loads
            try:
                real_url = window.real_url
                _bind_document_origin(document, real_url)
                set_replacement_handler = getattr(
                    document, "_set_replacement_handler", None,
                )
                if callable(set_replacement_handler):
                    set_replacement_handler(retire_replaced_document)

                def bind_renderer(version: str) -> None:
                    drops.attach(window, real_url)
                    _log_startup_renderer(version)

                _configure_window_security(
                    window,
                    real_url,
                    document,
                    bind_renderer,
                )
            except Exception as error:
                state.refuse(error)
                raise
            def bind_document_channel() -> None:
                nonlocal document_channel
                channel = None
                try:
                    generation = startup_gate.command_context().generation
                    revoke_publication = getattr(
                        appearance_controller,
                        "_revoke_document_publication",
                        None,
                    )
                    if document_channel is None:
                        channel = _document_channel(window)
                        dispatcher._bind_document_channel(channel)
                        bind_appearance_channel = getattr(
                            appearance_controller,
                            "_bind_document_channel",
                            None,
                        )
                        if callable(bind_appearance_channel):
                            bind_appearance_channel(channel)
                    if callable(revoke_publication):
                        revoke_publication(generation)
                    if channel is not None:
                        document_channel = channel
                        return
                    replace_document = getattr(
                        document_channel,
                        "replace_document",
                        None,
                    )
                    if callable(replace_document):
                        replace_document()
                    return
                except Exception as error:
                    close_channel = getattr(channel, "close", None)
                    if callable(close_channel):
                        try:
                            close_channel()
                        except Exception as close_error:
                            _log_presentation_failure(
                                "document_channel.cleanup_failed",
                                close_error,
                            )
                    _log_presentation_failure(
                        "readiness.document_channel_bind_failed",
                        error,
                    )
                    startup_gate.refuse(
                        DesktopStartupError(
                            "NamiSync could not bind its document channel"
                        )
                    )
                    return

            def before_document_load() -> None:
                nonlocal document_loads
                document_loads += 1
                if document_loads != 1:
                    if not replacement_retired:
                        retire_replaced_document()
                    return
                startup_gate.begin_generation()
                dispatcher._retire_document_responses()
                bind_document_channel()

            window.events.before_load += before_document_load

            def bind_feedback() -> None:
                try:
                    feedback.bind(window.native, registry)
                except Exception as error:
                    _log_presentation_failure("taskbar.configuration_failed", error)

            window.events.before_show += bind_feedback
            try:
                appearance_controller = _configure_window_appearance(
                    window,
                    cosmetics,
                    initial_appearance,
                )
            except Exception as error:
                _log_presentation_failure(
                    "appearance.configuration_failed",
                    error,
                )

                def request_surface_settlement(
                    callback: Callable[[Exception | None], None],
                ) -> None:
                    callback(None)
            else:
                request_surface_settlement = (
                    appearance_controller.request_initial_surface_settlement
                )
            try:
                # A missing custom caption degrades to the stock frame; it
                # never refuses startup.
                # The before_show handler and the appearance observer keep the
                # controller alive; the host holds no reference of its own.
                _configure_window_frame(window, appearance_controller)
            except Exception as error:
                _log_presentation_failure("frame.configuration_failed", error)

            def request_challenge_post(
                generation: int,
                challenge: str,
                callback: Callable[[Exception | None], None],
            ) -> None:
                channel = document_channel
                if channel is None:
                    raise RuntimeError("desktop document channel is unavailable")
                channel.post(
                    {
                        "kind": "namisync.readiness.v1",
                        "challenge": challenge,
                    },
                    still_current=lambda: startup_gate.recognizes_echo(
                        generation,
                        challenge,
                    ),
                    completion=callback,
                    kind=_required_document_post_kind(),
                    acknowledgment=(generation, challenge),
                )

            def open_desktop(generation: int) -> bool:
                opened = close_controller._mark_loaded()
                if not opened:
                    return False
                # The page removes its notice once open; nothing more to write.
                notice.retire()
                controller = appearance_controller
                open_publication = getattr(
                    controller,
                    "_open_document_publication",
                    None,
                )
                if callable(open_publication):
                    try:
                        publication_opened = open_publication(generation)
                    except Exception as error:
                        _log_presentation_failure(
                            "appearance.document_publication_failed",
                            error,
                        )
                    else:
                        if type(publication_opened) is not bool:
                            _log_presentation_failure(
                                "appearance.document_publication_failed",
                                TypeError(
                                    "appearance publication returned invalid data"
                                ),
                            )
                            return False
                        if not publication_opened:
                            return False
                return True

            startup_gate.bind(
                request_surface_settlement=request_surface_settlement,
                request_challenge_post=request_challenge_post,
                open_desktop=open_desktop,
                refuse_desktop=refuse_startup,
                after_open=start_auto_prune,
            )
            window.events.loaded += loaded_watchdog

        def loaded_watchdog() -> None:
            close_controller._bind_status_target()
            _publish_instance_kind(window, identity)
            if replacement_retired:
                if close_controller._mark_loaded():
                    _render_reloaded_window_status(window)
                return
            attachment_error = document.attachment_error
            if document.is_attached and attachment_error is None:
                # The page shows the database work from now until it opens.
                notice.loaded()
                # The readiness deadline starts only once the page has loaded
                # and the databases are ready; pywebview runs this handler on
                # its own thread, which waits here for the database worker.
                database_failure = startup_databases.wait()
                if database_failure is None:
                    startup_gate.native_loaded()
                else:
                    startup_gate.refuse(database_failure)
                return
            if attachment_error is None:
                error = DesktopStartupError(
                    "WebView2 security guards did not attach before page load"
                )
            else:
                error = DesktopStartupError(
                    "WebView2 security guards could not attach: "
                    f"{attachment_error}"
                )
            startup_gate.refuse(error)

        from .frame import configure_session_end

        def end_session() -> None:
            feedback.close()
            close_controller._end_session()

        configure_session_end(window, end_session)
        window.events.closing += close_controller._on_closing
        # Database work overlaps WebView2 initialization; once loaded, the
        # page shows its startup notice and the readiness gate holds commands.
        startup_databases.start()
        _start_webview(
            webview_module,
            on_initialized=initialize_security,
            storage_path=str(paths.webview2),
        )
        startup_databases.join()
        if state.failure is not None:
            raise state.failure
    except Exception as error:
        failure = error
        if logging_configured:
            try:
                _log_startup_failure(error)
            except BaseException:
                pass
    finally:
        if startup_gate is not None:
            startup_gate.cancel()
        if close_controller is not None:
            close_controller._wait_for_attempt()
        if startup_databases is not None:
            # Never close the service or release the mutex under a migration.
            startup_databases.join()
            database_failure = startup_databases.failure
            if (
                logging_configured
                and database_failure is not None
                and database_failure is not failure
            ):
                # A database failure that another failure outranked for the
                # dialog is still recorded, once, before logging closes.
                try:
                    _log_startup_failure(database_failure)
                except BaseException:
                    pass
        cleanup_failure = _finalize_primary(
            service,
            dispatcher=dispatcher,
            registry=registry,
            service_shutdown_complete=(
                close_controller.service_shutdown_complete
                if close_controller is not None
                else False
            ),
            logging_configured=logging_configured,
            log_path=paths.log_file if logging_configured else None,
            lease=lease,
            path_lease=path_lease,
            close_presentation=close_appearance,
            cosmetics=cosmetics,
        )
        if failure is None:
            failure = cleanup_failure

    if failure is not None:
        startup_error(_startup_failure_message(failure))
        return _EXIT_STARTUP
    return _EXIT_SUCCESS


def _configure_logging(paths: AppPaths) -> None:
    from .logging_config import configure_logging

    configure_logging(paths)


def _load_webview():
    return importlib.import_module("webview")


def _log_startup_dependencies() -> None:
    from .logging_config import log_startup_dependencies

    log_startup_dependencies()


def _log_startup_renderer(browser_version: str) -> None:
    from .logging_config import log_startup_renderer

    log_startup_renderer(browser_version)


def _log_startup_failure(error: Exception) -> None:
    from .logging_config import log_startup_failure

    log_startup_failure(error)


def _prepare_webview_host(webview_module: object) -> None:
    from .bridge import prepare_pywebview_host

    set_app_id = ctypes.WinDLL("shell32").SetCurrentProcessExplicitAppUserModelID
    set_app_id.argtypes = (wintypes.LPCWSTR,)
    set_app_id.restype = ctypes.c_long
    result = set_app_id("NamiSync.Desktop")
    if result < 0:
        raise OSError(f"Could not establish NamiSync shell identity: {result:#x}")
    prepare_pywebview_host(webview_module)


def _create_service(paths: AppPaths):
    from namisync.interfaces.service import NamiSyncService

    return NamiSyncService(
        paths.ledger,
        paths.history,
        settings_path=paths.settings,
    )


def _pending_document():
    from .bridge import NativeDocumentState

    return NativeDocumentState()


def _folder_slots():
    from .slots import FolderSlotTable

    return FolderSlotTable()


def _task_registry(service: object):
    from .drain import TaskRegistry

    return TaskRegistry(service)


def _ui_state_owner(path: Path):
    from namisync.interfaces.ui_state import UiStateOwner

    return UiStateOwner(path)


def _read_initial_appearance(cosmetics: object):
    try:
        return cosmetics.read_section("appearance", 1)
    except Exception as error:
        _log_presentation_failure("appearance.cosmetic_initial_read_failed", error)
        return None


def _production_commands(
    *,
    picker: object,
    slots: object,
    registry: object,
    service: object,
    cosmetics: object,
    startup_gate: DesktopReadinessGate,
    notifications: object | None = None,
    take_drop: Callable[[str], str | None] | None = None,
    readiness_echo: Callable[[int, str], bool] | None = None,
    appearance_acknowledged: Callable[[int], None] | None = None,
    task_settled: Callable[[], None] | None = None,
    shell_action=None,
):
    from .commands import production_command_specs

    commands = production_command_specs(
        shell_action=shell_action,
        picker=picker,
        take_drop=take_drop,
        slots=slots,
        registry=registry,
        service=service,
        cosmetics=cosmetics,
        notifications=notifications,
        shell_ready=startup_gate.acknowledge_shell,
        readiness_echo=(
            startup_gate.acknowledge_echo
            if readiness_echo is None
            else readiness_echo
        ),
        appearance_acknowledged=appearance_acknowledged,
    )
    if task_settled is None:
        return commands

    def after_settlement(
        handler: Callable[[object], object], settled: Callable[[object], bool],
    ):
        def invoke(payload: object) -> object:
            result = handler(payload)
            if settled(result):
                try:
                    task_settled()
                except Exception as error:
                    _log_presentation_failure("renderer.collection_failed", error)
            return result

        return invoke

    commands = dict(commands)
    for name, settled in (
        ("release_terminal_session", lambda _result: True),
        ("close_task", lambda result: result.disposition == "closed"),
        # Once for the whole command, however many tasks it closed.
        ("close_tasks", lambda result: any(
            task.disposition == "closed" for task in result.tasks
        )),
    ):
        spec = commands[name]
        commands[name] = replace(spec, handler=after_settlement(spec.handler, settled))
    return MappingProxyType(commands)


def _bridge_dispatcher(
    document: object,
    commands: object,
    startup_gate: DesktopReadinessGate,
):
    from .bridge import AdmissionGranted, AdmissionRefused, BridgeDispatcher
    from .commands import CommandSpec
    from .readiness import CommandPhase, ReadinessContext

    command_specs = dict(commands)

    def admit(name: str) -> object:
        spec = command_specs.get(name)
        if type(spec) is not CommandSpec:
            return AdmissionRefused()
        context = startup_gate.command_context()
        if (
            name == "readiness_echo"
            and type(context) is ReadinessContext
            and context.phase is CommandPhase.OPEN
        ):
            context = ReadinessContext(CommandPhase.BOOTSTRAP, context.generation)
        if (
            type(context) is not ReadinessContext
            or context.phase is not spec.phase
        ):
            return AdmissionRefused()
        return AdmissionGranted(context)

    return BridgeDispatcher(
        document=document,
        commands=command_specs,
        admit=admit,
    )


class _PywebviewCallbackRegistry(dict):
    """Keep asynchronous callbacks without unused synchronous sentinel cells."""

    def __setitem__(self, key: str, callback: object) -> None:
        if callback is not None:
            super().__setitem__(key, callback)


def _expose_bridge_api(window: object, dispatcher: object) -> None:
    """Expose only the exact RPC function through pywebview's function table."""

    if type(window._callbacks) is not dict or window._callbacks:
        raise RuntimeError("native callback registry is not empty before exposure")
    window._callbacks = _PywebviewCallbackRegistry()
    _contain_obsolete_native_returns(window, dispatcher)

    def dispatch(command_json: str) -> object:
        return dispatcher._dispatch_native(command_json)

    window.expose(dispatch)


def _contain_obsolete_native_returns(window: object, dispatcher: object) -> None:
    """Keep pywebview from returning into a retired document callback."""

    from webview.errors import JavascriptException

    evaluate = window.evaluate_js
    if not callable(evaluate):
        raise TypeError("native JavaScript evaluator must be callable")

    def evaluate_current_document(*args: object, **kwargs: object) -> object:
        generation = dispatcher._claim_native_return_generation()
        if generation is None:
            return evaluate(*args, **kwargs)
        if not dispatcher._is_document_generation_current(generation):
            return None
        try:
            return evaluate(*args, **kwargs)
        except _RendererExitedError:
            return None
        except JavascriptException as error:
            if dispatcher._is_document_generation_current(generation):
                raise
            retire_exception_graph(error)
            return None

    window.evaluate_js = evaluate_current_document


def _document_channel(window: object):
    from .document_channel import DocumentChannel

    return DocumentChannel(window.native, require_acknowledgment=True)


def _required_document_post_kind():
    from .document_channel import DocumentPostKind

    return DocumentPostKind.REQUIRED


def _desktop_close_hooks(
    dispatcher: object,
    registry: object,
    service: object,
) -> _DesktopCloseHooks:
    return _DesktopCloseHooks(
        reject_dispatch=dispatcher.begin_close,
        wake_waiters=registry.begin_close,
        finish_maintenance=service.finish_maintenance,
        wait_for_handlers=dispatcher.wait_for_handlers,
    )


def _packaged_index_path() -> str:
    package = importlib.resources.files("namisync.interfaces.web")
    return str(package / "assets" / "index.html")


def _desktop_index_path(index_path: str | Path | None) -> str:
    if index_path is None:
        return _packaged_index_path()
    from .paths import resolve_local_index_path

    return str(resolve_local_index_path(index_path))


class _RendererExitedError(RuntimeError):
    """Script delivery lost its owning WebView2 process."""


def _bind_edge_script_evaluator(browser: object, core: object) -> None:
    """Wake script callers if WebView2 loses their renderer before completion."""

    from System import Func, Object, OperationCanceledException
    from System.Threading import CancellationTokenSource

    control = browser.webview
    renderer = CancellationTokenSource()

    def process_failed(_sender: object, args: object) -> None:
        if str(args.ProcessFailedKind) in {
            "BrowserProcessExited", "RenderProcessExited",
        }:
            renderer.Cancel()

    def content_loading(_sender: object, _args: object) -> None:
        nonlocal renderer
        if renderer.IsCancellationRequested:
            renderer = CancellationTokenSource()

    def invoke_renderer(operation: Callable[[], object]) -> object:
        def start() -> object:
            token = renderer.Token
            if token.IsCancellationRequested:
                return None
            return operation(), token

        submission = control.Invoke(Func[Object](start))
        if submission is None:
            raise _RendererExitedError("the WebView2 renderer exited")
        task, token = submission
        try:
            task.Wait(token)
        except OperationCanceledException:
            if not token.IsCancellationRequested:
                raise
            raise _RendererExitedError("the WebView2 renderer exited") from None
        return task.Result

    def collect_garbage() -> None:
        invoke_renderer(lambda: core.CallDevToolsProtocolMethodAsync(
            "HeapProfiler.collectGarbage", "{}",
        ))

    def evaluate_js(script: str, parse_json: bool) -> object:
        value = json.loads(invoke_renderer(lambda: control.ExecuteScriptAsync(script)))
        if parse_json and isinstance(value, str):
            try:
                return json.loads(value)
            except (ValueError, RecursionError):
                pass
        return value

    core.ProcessFailed += process_failed
    core.ContentLoading += content_loading
    browser.evaluate_js = evaluate_js
    browser.collect_garbage = collect_garbage


def _configure_window_security(
    window: object,
    trusted_url: str,
    document: object,
    renderer_callback: Callable[[str], None],
) -> None:
    from .bridge import configure_pywebview2_security

    def bind_native_runtime(version: str) -> None:
        browser = window.native.browser
        _bind_edge_script_evaluator(browser, browser.webview.CoreWebView2)
        renderer_callback(version)

    configure_pywebview2_security(
        window,
        trusted_url,
        document=document,
        on_browser_version=bind_native_runtime,
    )


def _opaque_window_background(initial_appearance: object | None = None) -> str:
    from .appearance import opaque_window_background

    if initial_appearance is None:
        return opaque_window_background()
    return opaque_window_background(theme_mode=initial_appearance.value.theme)


def _configure_window_appearance(
    window: object,
    cosmetics: object | None = None,
    initial_appearance: object | None = None,
):
    from .appearance import configure_window_appearance

    return configure_window_appearance(
        window,
        cosmetics=cosmetics,
        initial_cosmetic=initial_appearance,
    )


def _configure_window_frame(window: object, appearance: object | None):
    from .frame import configure_window_frame

    controller = configure_window_frame(window)
    # The frame extends only while appearance presents Mica; without an
    # appearance controller it keeps the stock caption.
    if appearance is not None:
        appearance.observe_material(controller.material_presented)
    return controller


def _bind_document_origin(document: object, trusted_url: str) -> None:
    from .bridge import ExactOrigin

    document.bind_origin(ExactOrigin.from_url(trusted_url))


def _start_webview(
    webview_module: object,
    *,
    on_initialized: Callable[[], None],
    storage_path: str,
) -> None:
    from .bridge import start_edge_chromium

    start_edge_chromium(
        webview_module,
        on_initialized=on_initialized,
        storage_path=storage_path,
        icon=str(importlib.resources.files("namisync.interfaces").joinpath(
            "branding", "namisync.ico",
        )),
    )


def _render_close_status(window: object, phase: _ClosePhase) -> None:
    status = window.dom.get_element("#host-status")
    if status is None:
        raise RuntimeError("desktop close status element is unavailable")
    _render_close_status_target(status, phase)


def _publish_instance_kind(window: object, identity: DesktopInstanceIdentity) -> None:
    """Mark a development document's root once; production writes nothing.

    The page shows its development badge from this attribute alone. A failed
    write leaves the page unmarked and never changes startup.
    """

    if not identity.development:
        return
    try:
        root = window.dom.get_element("html")
        if root is None:
            raise RuntimeError("desktop document element is unavailable")
        root.attributes["data-instance"] = "development"
    except Exception as error:
        _log_presentation_failure("instance.kind_publish_failed", error)


def _render_reloaded_window_status(window: object) -> None:
    try:
        status = window.dom.get_element("#host-status")
        if status is None:
            raise RuntimeError("reloaded desktop status element is unavailable")
        _end_page_starting_state(status)
        status.text = _RELOADED_WINDOW_MESSAGE
        status.attributes["hidden"] = None
    except Exception as error:
        _log_presentation_failure("readiness.reloaded_status_failed", error)


_CLOSE_STATUS_MESSAGES = MappingProxyType({
    _ClosePhase.CLOSING: "Closing safely…",
    _ClosePhase.RETRYABLE: (
        "Close did not finish. Choose Retry in the close dialog to try again."
    ),
})


def _close_status_message(phase: _ClosePhase, maintenance: str | None = None, stopping: int = 0) -> str:
    if phase is _ClosePhase.CLOSING and maintenance is not None:
        return f"NamiSync closes when the {maintenance} finishes."
    if phase is _ClosePhase.CLOSING and stopping:
        return f"Closing: waiting for {stopping} {'task' if stopping == 1 else 'tasks'} to stop"
    try:
        return _CLOSE_STATUS_MESSAGES[phase]
    except KeyError as error:
        raise ValueError("unsupported desktop close presentation state") from error


def _render_close_status_target(
    status: object, phase: _ClosePhase, maintenance: str | None = None, *, held: bool = True, stopping: int = 0,
) -> None:
    message = _close_status_message(phase, maintenance, stopping)
    # Before the text, in place of any starting marker: while it is there the
    # page's one writer of this line leaves it alone (app.js renderHostCause).
    status.attributes["data-state"] = "closing" if held else None
    status.text = message
    status.attributes["hidden"] = None


def _end_page_starting_state(status: object) -> None:
    # index.html marks the status line while the page starts; the page's
    # startup shows its idle status only while that marker remains. Clear it
    # before writing, so the page never replaces this host text.
    status.attributes["data-state"] = None


_ORIGINAL_CLOSE_STATUS_RENDERER = _render_close_status

_RELOADED_WINDOW_MESSAGE = (
    "This NamiSync window was reloaded. Close it and reopen NamiSync. "
    "Closing waits for running work to settle; after reopening, review "
    "the folders and make a fresh plan."
)


def _confirm_recovery_discard(window_title: str, message: str) -> bool:
    user32 = ctypes.windll.user32
    owner = user32.FindWindowW(None, window_title)
    # Yes/No, default No. This consent must be possible before page readiness.
    return user32.MessageBoxW(
        owner or None, message, window_title,
        0x04 | 0x100 | _MB_ICONWARNING | _MB_SETFOREGROUND,
    ) == 6


def _show_retry_close_prompt(window_title: str) -> bool:
    user32 = ctypes.windll.user32
    owner = user32.FindWindowW(None, window_title)
    result = user32.MessageBoxW(
        owner or None,
        _CLOSE_INCOMPLETE_MESSAGE,
        _CLOSE_INCOMPLETE_CAPTION,
        _MB_RETRYCANCEL | _MB_ICONWARNING | _MB_SETFOREGROUND,
    )
    return int(result) == _ID_RETRY


def _finalize_primary(
    service: object | None,
    *,
    dispatcher: object | None,
    registry: object | None,
    service_shutdown_complete: bool,
    logging_configured: bool,
    log_path: Path | None,
    lease: DesktopInstanceLease | None,
    path_lease: object | None = None,
    close_presentation: Callable[[], None] | None = None,
    cosmetics: object | None = None,
) -> Exception | None:
    failure: Exception | None = None
    safe_to_release_owners = service is None or service_shutdown_complete
    if service is not None and not service_shutdown_complete:
        quiesced = True
        if dispatcher is not None and registry is not None:
            try:
                _quiesce_desktop(_desktop_close_hooks(dispatcher, registry, service))
            except _DesktopQuiescenceError as error:
                events = {
                    "dispatch_rejection": "startup.dispatch_rejection_failed",
                    "registry_wake": "startup.registry_wake_failed",
                    "maintenance_wait": "startup.maintenance_wait_failed",
                    "handler_wait": "startup.handler_wait_failed",
                }
                cause = error.__cause__
                if not isinstance(cause, Exception):
                    cause = error
                _log_cleanup_failure(events[error.step], cause)
                if failure is None:
                    failure = cause
                quiesced = False
        elif registry is not None:
            try:
                registry.begin_close()
            except Exception as error:
                _log_cleanup_failure("startup.registry_wake_failed", error)
                if failure is None:
                    failure = error
                quiesced = False
        if quiesced:
            try:
                shutdown = service.close()
                if not shutdown.complete:
                    logging.getLogger("namisync").error(
                        "startup.cleanup_incomplete unfinished_count=%d "
                        "custody_released=%s",
                        len(shutdown.unfinished),
                        shutdown.custody_released,
                    )
                    if failure is None:
                        failure = DesktopStartupError(
                            "NamiSync desktop cleanup did not complete"
                        )
                else:
                    safe_to_release_owners = True
            except Exception as error:
                _log_cleanup_failure("startup.service_cleanup_failed", error)
                if failure is None:
                    failure = error
    if safe_to_release_owners and close_presentation is not None:
        try:
            close_presentation()
        except Exception as error:
            _log_cleanup_failure("startup.presentation_cleanup_failed", error)
            if failure is None:
                failure = error
    if safe_to_release_owners and cosmetics is not None:
        try:
            cosmetics.close()
        except Exception as error:
            _log_cleanup_failure("startup.cosmetic_cleanup_failed", error)
            if failure is None:
                failure = error
    if logging_configured and safe_to_release_owners:
        try:
            _shutdown_logging()
        except Exception as error:
            _log_cleanup_failure(
                "startup.logging_cleanup_failed",
                error,
                log_path=log_path,
            )
            if failure is None:
                failure = error
    if path_lease is not None and safe_to_release_owners:
        try:
            path_lease.close()
        except Exception as error:
            _log_cleanup_failure(
                "startup.path_lease_cleanup_failed",
                error,
                log_path=log_path,
            )
            if failure is None:
                failure = error
    if lease is not None and safe_to_release_owners:
        try:
            lease.close()
        except Exception as error:
            _log_cleanup_failure(
                "startup.mutex_cleanup_failed",
                error,
                log_path=log_path,
            )
            if failure is None:
                failure = error
    return failure


def _shutdown_logging() -> None:
    from .logging_config import shutdown_logging

    shutdown_logging()


def _log_cleanup_failure(
    event: str,
    error: Exception,
    *,
    log_path: Path | None = None,
) -> None:
    if log_path is not None:
        from .logging_config import record_late_cleanup_failure

        record_late_cleanup_failure(log_path, event, error)
        return
    logging.getLogger("namisync").error(
        "%s exception_type=%s",
        event,
        type(error).__name__,
        exc_info=(type(error), error, error.__traceback__),
    )


def _log_presentation_failure(event: str, error: Exception) -> None:
    logging.getLogger("namisync").error(
        "%s exception_type=%s",
        event,
        type(error).__name__,
    )


def _startup_failure_message(error: Exception) -> str:
    message = str(error).strip()
    return message or "NamiSync could not start the desktop host"
