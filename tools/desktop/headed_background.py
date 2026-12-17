"""Run the page-directed headed tests on a fresh, non-input Windows desktop."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from pathlib import Path
import sys
from uuid import uuid4


def main() -> int:
    repo = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(repo / "tests" / "interfaces" / "web"))
    from _headed_native import run_suspended

    user = ctypes.WinDLL("user32", use_last_error=True)
    user.CreateDesktopW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.LPVOID,
                                    wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID]
    user.CreateDesktopW.restype = wintypes.HANDLE
    user.CloseDesktop.argtypes = [wintypes.HANDLE]

    desktop_name = f"NamiSyncTests-{uuid4().hex}"
    # CREATEWINDOW, CREATEMENU, READOBJECTS and WRITEOBJECTS; no SWITCHDESKTOP.
    desktop = user.CreateDesktopW(desktop_name, None, None, 0, 0x0087, None)
    if not desktop:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        args = [sys.executable, "-m", "pytest", "-q", "-o", "addopts=", "-m", "background_headed"]
        return run_suspended(args, cwd=repo, streams=(sys.stdin, sys.stdout, sys.stderr), desktop=desktop_name)
    finally:
        user.CloseDesktop(desktop)


if __name__ == "__main__":
    raise SystemExit(main())
