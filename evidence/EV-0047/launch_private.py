"""Run a10_child.py on a fresh private (non-input) Win32 desktop.

Same pattern as tools/desktop/headed_background.py: private desktop without
SWITCHDESKTOP, child started suspended, admitted to the kill-on-close headed Job
before resuming. Only the child command differs (the measurement child instead
of pytest).
"""

from __future__ import annotations

import ctypes
import msvcrt
import os
import subprocess
import sys
from contextlib import ExitStack
from ctypes import wintypes
from pathlib import Path
from uuid import uuid4

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tests" / "interfaces" / "web"))
sys.path.insert(0, str(REPO / "tools" / "desktop"))

from headed_background import _ProcessInfo, _StartupInfo  # noqa: E402


def main() -> int:
    from _headed_native import create_headed_job

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    user = ctypes.WinDLL("user32", use_last_error=True)
    user.CreateDesktopW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.LPVOID,
                                    wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID]
    user.CreateDesktopW.restype = wintypes.HANDLE
    user.CloseDesktop.argtypes = [wintypes.HANDLE]
    kernel.CreateProcessW.argtypes = [
        wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.LPVOID, wintypes.LPVOID, wintypes.BOOL,
        wintypes.DWORD, wintypes.LPVOID, wintypes.LPCWSTR,
        ctypes.POINTER(_StartupInfo), ctypes.POINTER(_ProcessInfo),
    ]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
    kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    kernel.ResumeThread.argtypes = [wintypes.HANDLE]
    kernel.ResumeThread.restype = wintypes.DWORD

    desktop_name = f"NamiSyncA10-{uuid4().hex}"
    desktop = user.CreateDesktopW(desktop_name, None, None, 0, 0x0087, None)
    if not desktop:
        raise ctypes.WinError(ctypes.get_last_error())
    with ExitStack() as handles:
        handles.callback(user.CloseDesktop, desktop)
        startup = _StartupInfo(cb=ctypes.sizeof(_StartupInfo), desktop=desktop_name)
        process = _ProcessInfo()
        job = create_headed_job()
        handles.callback(kernel.CloseHandle, job)

        def close_process():
            if process.process:
                if kernel.WaitForSingleObject(process.process, 0) == 258:
                    kernel.TerminateProcess(process.process, 1)
                kernel.CloseHandle(process.process)
            if process.thread:
                kernel.CloseHandle(process.thread)

        handles.callback(close_process)
        child = Path(__file__).with_name("a10_child.py")
        args = [sys.executable, "-X", "utf8", str(child), *sys.argv[1:]]
        command = ctypes.create_unicode_buffer(subprocess.list2cmdline(args))
        with ExitStack() as pipes:
            for name in ("stdin", "stdout", "stderr"):
                fd = os.dup(getattr(sys, name).fileno())
                pipes.callback(os.close, fd)
                os.set_inheritable(fd, True)
                setattr(startup, name, msvcrt.get_osfhandle(fd))
            startup.flags = subprocess.STARTF_USESTDHANDLES
            if not kernel.CreateProcessW(sys.executable, command, None, None, True,
                                         subprocess.CREATE_NO_WINDOW | 0x4, None,
                                         str(Path(__file__).parent),
                                         ctypes.byref(startup), ctypes.byref(process)):
                raise ctypes.WinError(ctypes.get_last_error())
        if not kernel.AssignProcessToJobObject(job, process.process):
            raise ctypes.WinError(ctypes.get_last_error())
        if kernel.ResumeThread(process.thread) == 0xFFFFFFFF:
            raise ctypes.WinError(ctypes.get_last_error())
        while (wait := kernel.WaitForSingleObject(process.process, 250)) == 258:
            pass
        if wait != 0:
            raise ctypes.WinError(ctypes.get_last_error())
        code = wintypes.DWORD()
        if not kernel.GetExitCodeProcess(process.process, ctypes.byref(code)):
            raise ctypes.WinError(ctypes.get_last_error())
        return code.value


if __name__ == "__main__":
    raise SystemExit(main())
