"""Taskbar Win32 and COM calls without changing any real window."""

import ctypes
from unittest.mock import ANY, Mock, call

import pytest

from namisync.interfaces.web import taskbar


_HWND = 0x100000002


@pytest.fixture
def shell(monkeypatch):
    def create(_clsid, _outer, _context, _iid, output):
        ctypes.cast(output, ctypes.POINTER(ctypes.c_void_p))[0] = 123

    shell = Mock()
    shell.CoCreateInstance.side_effect = create
    monkeypatch.setattr(ctypes, "OleDLL", lambda name: shell)
    monkeypatch.setattr(ctypes, "WinDLL", lambda name: shell)
    monkeypatch.setattr(taskbar, "_hr_init", shell.HrInit)
    monkeypatch.setattr(taskbar, "_set_state", shell.SetProgressState)
    monkeypatch.setattr(taskbar, "_set_value", shell.SetProgressValue)
    monkeypatch.setattr(taskbar, "_release", shell.Release)
    return shell


def test_progress_reuses_one_interface_and_clears_blocking_states(shell):
    shell.CoInitializeEx.return_value = 1  # S_FALSE still needs CoUninitialize.
    bar = taskbar.Taskbar(_HWND)
    bar.progress("indeterminate", None)
    bar.progress("paused", None)
    bar.progress("paused", 20.25)
    bar.progress("normal", 25)
    bar.progress("error", None)
    bar.progress("none", None)
    bar.close()
    bar.close()

    interface = shell.HrInit.call_args.args[0]
    assert interface.value == 123
    assert shell.method_calls == [
        call.CoInitializeEx(None, 0),
        call.CoCreateInstance(ANY, None, 1, ANY, ANY),
        call.HrInit(interface),
        call.SetProgressState(interface, _HWND, 1),
        call.SetProgressState(interface, _HWND, 1),
        call.SetProgressState(interface, _HWND, 8),
        call.SetProgressState(interface, _HWND, 8),
        call.SetProgressValue(interface, _HWND, 2025, 10_000),
        call.SetProgressState(interface, _HWND, 2),
        call.SetProgressValue(interface, _HWND, 2500, 10_000),
        call.SetProgressState(interface, _HWND, 1),
        call.SetProgressState(interface, _HWND, 4),
        call.SetProgressState(interface, _HWND, 0),
        call.Release(interface),
        call.CoUninitialize(),
    ]


@pytest.mark.parametrize(
    "failure, releases, uninitializes",
    [
        ("CoInitializeEx", 0, 0),
        ("CoCreateInstance", 0, 1),
        ("HrInit", 1, 1),
        ("SetProgressState", 1, 1),
        ("SetProgressValue", 1, 1),
    ],
)
def test_failed_com_call_releases_only_owned_resources_and_reconnects(
    shell, failure, releases, uninitializes
):
    bar = taskbar.Taskbar(_HWND)
    method = getattr(shell, failure)
    original = method.side_effect
    method.side_effect = OSError("unavailable")
    with pytest.raises(OSError, match="unavailable"):
        bar.progress("normal", 60)
    assert shell.Release.call_count == releases
    assert shell.CoUninitialize.call_count == uninitializes

    method.side_effect = original
    bar.progress("normal", 65)
    shell.SetProgressValue.assert_called_with(ANY, _HWND, 6500, 10_000)
    assert shell.CoInitializeEx.call_count == 2
    bar.close()


def test_flash_once_and_stop_need_no_com_or_activation(shell):
    shell.FlashWindowEx.return_value = False
    bar = taskbar.Taskbar(_HWND)
    bar.flash(True)
    bar.flash(False)
    bar.close()
    assert shell.method_calls == [call.FlashWindowEx(ANY), call.FlashWindowEx(ANY)]
    for invocation, flags, count in zip(shell.FlashWindowEx.call_args_list, (2, 0), (1, 0)):
        info = ctypes.cast(invocation.args[0], ctypes.POINTER(taskbar._FlashInfo)).contents
        assert (info.cbSize, info.hwnd) == (32, _HWND)
        assert (info.dwFlags, info.uCount, info.dwTimeout) == (flags, count, 0)
