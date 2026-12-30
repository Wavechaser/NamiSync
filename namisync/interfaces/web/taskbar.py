"""Windows taskbar feedback owned by a single desktop worker thread."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from uuid import UUID


_CLSID_TASKBAR_LIST = UUID("56fdf344-fd6d-11d0-958a-006097c9a090").bytes_le
_IID_ITASKBAR_LIST3 = UUID("ea1afb91-9e28-4b86-90e9-9e9f8a5eefaf").bytes_le
_COINIT_MULTITHREADED = 0
_CLSCTX_INPROC_SERVER = 1

# ITaskbarList3 vtable in ShObjIdl_core.h, including inherited methods.
# ctypes supplies the interface pointer and raises OSError on failed HRESULTs.
_release = ctypes.WINFUNCTYPE(wintypes.ULONG)(2, "Release")
_hr_init = ctypes.WINFUNCTYPE(ctypes.HRESULT)(3, "HrInit")
_set_value = ctypes.WINFUNCTYPE(
    ctypes.HRESULT, wintypes.HWND, ctypes.c_ulonglong, ctypes.c_ulonglong
)(9, "SetProgressValue")
_set_state = ctypes.WINFUNCTYPE(ctypes.HRESULT, wintypes.HWND, wintypes.DWORD)(
    10, "SetProgressState"
)
_TBPF = {"none": 0, "indeterminate": 1, "normal": 2, "error": 4, "paused": 8}
_FLASHW_TRAY = 2
_FLASHW_STOP = 0


class _FlashInfo(ctypes.Structure):
    _fields_ = (
        ("cbSize", wintypes.UINT),
        ("hwnd", wintypes.HWND),
        ("dwFlags", wintypes.DWORD),
        ("uCount", wintypes.UINT),
        ("dwTimeout", wintypes.DWORD),
    )


class Taskbar:
    def __init__(self, hwnd: int) -> None:
        self._hwnd = hwnd
        self._flash = ctypes.WinDLL("user32").FlashWindowEx
        self._flash.argtypes = (ctypes.POINTER(_FlashInfo),)
        self._flash.restype = wintypes.BOOL
        self._ole = ctypes.OleDLL("ole32")
        self._ole.CoInitializeEx.argtypes = (ctypes.c_void_p, wintypes.DWORD)
        self._ole.CoCreateInstance.argtypes = (
            ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD,
            ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p),
        )
        self._ole.CoUninitialize.argtypes = ()
        self._ole.CoUninitialize.restype = None
        self._initialized = False
        self._interface = ctypes.c_void_p()

    def _connect(self) -> None:
        self._ole.CoInitializeEx(None, _COINIT_MULTITHREADED)
        self._initialized = True
        self._ole.CoCreateInstance(
            _CLSID_TASKBAR_LIST, None, _CLSCTX_INPROC_SERVER,
            _IID_ITASKBAR_LIST3, ctypes.byref(self._interface),
        )
        _hr_init(self._interface)

    def progress(self, state: str, percent: float | None) -> None:
        try:
            if not self._interface:
                self._connect()
            if state in ("paused", "error") and percent is None:
                # Windows supplies a generic indicator when leaving indeterminate.
                _set_state(self._interface, self._hwnd, _TBPF["indeterminate"])
            _set_state(self._interface, self._hwnd, _TBPF[state])
            if percent is not None and state in ("normal", "paused", "error"):
                _set_value(self._interface, self._hwnd, round(percent * 100), 10_000)
        except OSError:
            # The next refresh can reconnect after an Explorer restart.
            self.close()
            raise

    def flash(self, active: bool) -> None:
        info = _FlashInfo(
            ctypes.sizeof(_FlashInfo), self._hwnd,
            _FLASHW_TRAY if active else _FLASHW_STOP, int(active), 0,
        )
        # The return value reports the previous caption state, including False.
        self._flash(ctypes.byref(info))

    def close(self) -> None:
        if self._interface:
            _release(self._interface)
            self._interface = ctypes.c_void_p()
        if self._initialized:
            self._ole.CoUninitialize()
            self._initialized = False
