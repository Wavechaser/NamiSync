"""Exercise the session hook only on a message-only HWND owned by this test."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from types import SimpleNamespace

import pytest

from namisync.interfaces.web import frame


_HWND_MESSAGE = -3
_WM_CLOSE = 0x0010
_WM_QUERYENDSESSION = 0x0011
_WM_ENDSESSION = 0x0016
_ENDSESSION_LOGOFF = 0x80000000


@pytest.fixture
def private_window():
    from webview.event import Event

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.CreateWindowExW.argtypes = (
        wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, ctypes.c_void_p,
    )
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.DestroyWindow.argtypes = (wintypes.HWND,)
    user32.DestroyWindow.restype = wintypes.BOOL
    user32.SendMessageW.argtypes = (
        wintypes.HWND, wintypes.UINT, frame.WPARAM, frame.LPARAM,
    )
    user32.SendMessageW.restype = frame.LRESULT
    hwnd = user32.CreateWindowExW(
        0, "STATIC", None, 0, 0, 0, 0, 0, _HWND_MESSAGE, None, None, None,
    )
    if not hwnd:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        window = SimpleNamespace(native=SimpleNamespace(Handle=hwnd, InvokeRequired=False))
        window.events = SimpleNamespace(before_show=Event(window, should_lock=True))
        # Stand in for the WinForms closing procedure. A leaked query would
        # veto shutdown, and a leaked end would also reach ordinary Close.
        forwarded = []
        form = frame._WindowsFrameNative()
        form.resolve_subclass()

        def closing(handle, message, wparam, lparam):
            if message in (_WM_CLOSE, _WM_QUERYENDSESSION, _WM_ENDSESSION):
                forwarded.append(message)
                return 0
            return form.default_procedure(handle, message, wparam, lparam)

        form.subclass(hwnd, closing)

        def send(message, wparam=0, lparam=0):
            return user32.SendMessageW(hwnd, message, wparam, lparam)

        yield window, send, forwarded
    finally:
        assert user32.DestroyWindow(hwnd)


def test_canceled_logoff_leaves_normal_close_in_place_on_stock_frame(private_window):
    window, send, forwarded = private_window
    ended = []
    frame.configure_session_end(window, lambda: ended.append(True))
    # No WebView2 control. Caption preflight takes its stock fallback.
    frame.configure_window_frame(window)
    window.events.before_show.set()

    assert send(_WM_QUERYENDSESSION, 0, _ENDSESSION_LOGOFF) == 1
    assert send(_WM_ENDSESSION, 0, _ENDSESSION_LOGOFF) == 0
    assert not ended
    assert not forwarded
    send(_WM_CLOSE)
    assert forwarded == [_WM_CLOSE]
    assert not ended


def test_confirmed_shutdown_enters_the_host_once_even_on_reentry(private_window):
    window, send, forwarded = private_window
    ended = []

    def end_session():
        ended.append(True)
        if len(ended) == 1:
            send(_WM_ENDSESSION, 1)

    frame.configure_session_end(window, end_session)
    window.events.before_show.set()

    assert send(_WM_QUERYENDSESSION) == 1
    assert not ended
    assert send(_WM_ENDSESSION, 1) == 0
    assert send(_WM_ENDSESSION, 1) == 0
    assert ended == [True]
    assert not forwarded


def test_failed_installation_is_logged_and_leaves_normal_close(private_window, caplog, monkeypatch):
    window, send, forwarded = private_window

    def unavailable(*_args):
        raise OSError("unavailable")

    monkeypatch.setattr(frame._WindowsFrameNative, "subclass", unavailable)
    frame.configure_session_end(window, lambda: pytest.fail("unexpected shutdown"))
    window.events.before_show.set()
    assert "shutdown.session_hook_failed exception_type=OSError" in caplog.text
    send(_WM_CLOSE)
    assert forwarded == [_WM_CLOSE]
