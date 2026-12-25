"""Content-extended native caption for the pinned pywebview/WebView2 host.

Three pieces work only together (M2-A2's spike, EV-0040 to EV-0044): a
``WM_NCCALCSIZE`` subclass that lets the client start at the window top, the
WebView2 non-client region setting that turns CSS ``app-region`` into native
caption hits, and a window-region hole in the WebView2 control over the top
resize band and the caption buttons, so the form itself answers those hit
tests. This module owns the frame mode, the caption-button rectangles, the
top resize band and the maximized top padding. It writes no DWM attribute and
no frame extension: caption glyphs and material belong to ``appearance``.
DWM draws the caption buttons in the hole only over Mica (A7), so the frame
follows appearance's presented material: extended while it is Mica, stock
otherwise. Any failure before the setting is confirmed, or while switching,
leaves the stock frame for the session.
"""

from __future__ import annotations

import ctypes
import logging
from ctypes import wintypes
from dataclasses import dataclass
from typing import Callable, Protocol


Rect = tuple[int, int, int, int]
WindowProcedure = Callable[[int, int, int, int], int]

TOP_RESIZE_BAND_DIP = 6
_TOP_CORNER_DIP = 16
_CAPTION_BUTTON_FALLBACK_DIP = 46
_MINIMUM_BUTTON_DIP = 16

_WM_SIZE = 0x0005
_WM_QUERYENDSESSION = 0x0011
_WM_ENDSESSION = 0x0016
_WM_SETTINGCHANGE = 0x001A
_WM_WINDOWPOSCHANGED = 0x0047
_WM_NCDESTROY = 0x0082
_WM_NCCALCSIZE = 0x0083
_WM_NCHITTEST = 0x0084
_WM_NCMOUSEMOVE = 0x00A0
_WM_NCMOUSEHOVER = 0x02A0
_WM_NCMOUSELEAVE = 0x02A2
_WM_DPICHANGED = 0x02E0
_WM_THEMECHANGED = 0x031A
_WM_GETTITLEBARINFOEX = 0x033F
_SIZE_MINIMIZED = 1
_SIZE_MAXIMIZED = 2

HTCLIENT = 1
HTMINBUTTON = 8
HTMAXBUTTON = 9
HTTOP = 12
HTTOPLEFT = 13
HTTOPRIGHT = 14
HTCLOSE = 20
_BUTTON_CODES = (HTMINBUTTON, HTMAXBUTTON, HTCLOSE)

_RECOMPUTE_MESSAGES = frozenset(
    {
        _WM_SIZE,
        _WM_DPICHANGED,
        _WM_WINDOWPOSCHANGED,
        _WM_SETTINGCHANGE,
        _WM_THEMECHANGED,
    }
)
# EV-0042 forwarded these to DwmDefWindowProc first; button presses keep the
# ordinary non-client path, which acts on the codes answered below.
_HOVER_MESSAGES = frozenset({_WM_NCMOUSEMOVE, _WM_NCMOUSEHOVER, _WM_NCMOUSELEAVE})


def _scale(dip: int, dpi: int) -> int:
    """Round a device-independent length to physical pixels (MulDiv)."""

    return (dip * dpi + 48) // 96


def maximized_top_padding(maximized: bool, frame_metric: int) -> int:
    """WinForms top padding that keeps a maximized WebView on screen (EV-0043)."""

    return frame_metric if maximized else 0


@dataclass(frozen=True, slots=True)
class FrameObservation:
    """One native reading, in physical pixels.

    ``window`` and ``webview`` are screen rectangles. ``title_buttons`` holds
    the minimize, maximize and close rectangles from ``WM_GETTITLEBARINFOEX``
    in screen coordinates, or ``None`` when Windows reported none.
    ``caption_bounds`` is ``DWMWA_CAPTION_BUTTON_BOUNDS``, window-relative.
    """

    dpi: int
    maximized: bool
    top_padding: int
    window: Rect
    webview: Rect
    title_buttons: tuple[Rect, Rect, Rect] | None
    caption_bounds: Rect | None


@dataclass(frozen=True, slots=True)
class FrameGeometry:
    """The single snapshot behind both the region hole and the hit answers.

    Coordinates are window-relative physical pixels except ``holes``, which
    are relative to the WebView2 control.
    """

    maximized: bool
    top_padding: int
    window_size: tuple[int, int]
    top_band: int
    corner: int
    buttons: tuple[tuple[int, Rect], ...]
    button_source: str
    webview_origin: tuple[int, int]
    webview_size: tuple[int, int]

    def holes(self) -> tuple[Rect, ...]:
        width, height = self.webview_size
        left, top = self.webview_origin
        candidates: list[Rect] = []
        if self.top_band > 0:
            candidates.append((0, 0, self.window_size[0], self.top_band))
        candidates.extend(rect for _code, rect in self.buttons)
        holes: list[Rect] = []
        for x1, y1, x2, y2 in candidates:
            clipped = (
                max(0, x1 - left),
                max(0, y1 - top),
                min(width, x2 - left),
                min(height, y2 - top),
            )
            if clipped[0] < clipped[2] and clipped[1] < clipped[3]:
                holes.append(clipped)
        return tuple(holes)

    def hit_test(self, x: int, y: int, dwm_code: int | None) -> int | None:
        """Answer a window-relative point inside the hole, else ``None``."""

        width = self.window_size[0]
        if self.top_band > 0 and 0 <= y < self.top_band and 0 <= x < width:
            if x < self.corner:
                return HTTOPLEFT
            if x >= width - self.corner:
                return HTTOPRIGHT
            return HTTOP
        for code, (x1, y1, x2, y2) in self.buttons:
            if x1 <= x < x2 and y1 <= y < y2:
                if dwm_code in _BUTTON_CODES:
                    return dwm_code
                return code
        return None


def frame_geometry(observation: FrameObservation) -> FrameGeometry:
    """Derive the hole and hit geometry from one observation."""

    dpi = observation.dpi
    if type(dpi) is not int or dpi <= 0:
        raise ValueError("window DPI must be a positive integer")
    wx1, wy1, wx2, wy2 = observation.window
    vx1, vy1, vx2, vy2 = observation.webview
    if wx2 <= wx1 or wy2 <= wy1:
        raise ValueError("window rectangle is empty")
    buttons, source = _button_rects(observation)
    return FrameGeometry(
        maximized=observation.maximized,
        top_padding=observation.top_padding,
        window_size=(wx2 - wx1, wy2 - wy1),
        top_band=0 if observation.maximized else _scale(TOP_RESIZE_BAND_DIP, dpi),
        corner=_scale(_TOP_CORNER_DIP, dpi),
        buttons=buttons,
        button_source=source,
        webview_origin=(vx1 - wx1, vy1 - wy1),
        webview_size=(max(0, vx2 - vx1), max(0, vy2 - vy1)),
    )


def _button_rects(
    observation: FrameObservation,
) -> tuple[tuple[tuple[int, Rect], ...], str]:
    left, top = observation.window[0], observation.window[1]
    minimum = _scale(_MINIMUM_BUTTON_DIP, observation.dpi)
    if observation.title_buttons is not None:
        rects = tuple(
            (x1 - left, y1 - top, x2 - left, y2 - top)
            for x1, y1, x2, y2 in observation.title_buttons
        )
        # Near the first show Windows can report collapsed (zero or one
        # pixel) title-bar buttons for a frame without a caption.
        if all(x2 - x1 >= minimum and y2 - y1 >= minimum for x1, y1, x2, y2 in rects):
            return tuple(zip(_BUTTON_CODES, rects)), "titlebar"
    bounds = observation.caption_bounds
    if bounds is not None and bounds[2] - bounds[0] >= minimum and bounds[3] - bounds[1] >= minimum:
        # The spike's fallback: the right edge of DWM's aggregate bounds and
        # 46 dip per button (an observation, not a documented size). While
        # maximized DWM reports them above the visible frame (EV-0043).
        width = _scale(_CAPTION_BUTTON_FALLBACK_DIP, observation.dpi)
        right = bounds[2]
        shift = observation.top_padding if observation.maximized else 0
        rects = tuple(
            (
                right - (3 - index) * width,
                bounds[1] + shift,
                right - (2 - index) * width,
                bounds[3] + shift,
            )
            for index in range(3)
        )
        return tuple(zip(_BUTTON_CODES, rects)), "caption_bounds"
    return (), "none"


class FrameNative(Protocol):
    def window_handle(self, control: object) -> int: ...

    def resolve(self) -> None: ...

    def restored_bounds_guard(self, form: object) -> Callable[[], None]: ...

    def subclass(self, hwnd: int, procedure: WindowProcedure) -> None: ...

    def unsubclass(self, hwnd: int) -> None: ...

    def default_procedure(
        self, hwnd: int, message: int, wparam: int, lparam: int,
    ) -> int: ...

    def dwm_procedure(
        self, hwnd: int, message: int, wparam: int, lparam: int,
    ) -> int | None: ...

    def frame_changed(self, hwnd: int) -> None: ...

    def calc_size_top(self, lparam: int) -> int: ...

    def set_calc_size_top(self, lparam: int, top: int) -> None: ...

    def is_minimized(self, hwnd: int) -> bool: ...

    def is_maximized(self, hwnd: int) -> bool: ...

    def frame_metric(self, hwnd: int) -> int: ...

    def window_origin(self, hwnd: int) -> tuple[int, int]: ...

    def observe(
        self, hwnd: int, webview_hwnd: int, *, maximized: bool, top_padding: int,
    ) -> FrameObservation: ...

    def apply_region(
        self, webview_hwnd: int, size: tuple[int, int], holes: tuple[Rect, ...],
    ) -> None: ...

    def clear_region(self, webview_hwnd: int) -> None: ...

    def top_padding(self, form: object) -> int: ...

    def set_top_padding(self, form: object, value: int) -> None: ...


class _FramePreflightError(RuntimeError):
    """The host cannot take the extended frame; nothing was installed."""


class WindowFrameController:
    """Install the frame and follow appearance's material on the UI thread.

    The window shows with the stock caption. The extended frame is used only
    while appearance reports Mica as its presented material; any other value
    returns the stock caption. A failed installation or setting write keeps
    the stock caption for the session.
    """

    def __init__(self, window: object, native: FrameNative) -> None:
        self._window = window
        self._native = native
        self._form: object | None = None
        self._control: object | None = None
        self._hwnd = 0
        self._original_ready: Callable[[object, object], None] | None = None
        self._guard: Callable[[], None] | None = None
        self._subclassed = False
        self._nonclient = False
        self._failed = False
        self._material: str | None = None
        self._extended = False
        self._recomputing = False
        self._geometry: FrameGeometry | None = None
        self._applied: tuple[int, FrameGeometry] | None = None
        self._reported: set[str] = set()

    @property
    def geometry(self) -> FrameGeometry | None:
        return self._geometry

    @property
    def extended(self) -> bool:
        return self._extended

    def attach(self) -> None:
        self._window.events.before_show += self._before_show

    def material_presented(self, material: str | None) -> None:
        """Appearance's presented material changed; called on the UI thread."""

        form = self._form
        if form is None:
            self._material = material
            return
        try:
            if form.InvokeRequired:
                raise RuntimeError("material notification is off the UI thread")
        except Exception as error:
            self._report_once("frame.material_thread_invalid", error)
            return
        self._material = material
        self._update_mode()

    def _before_show(self) -> None:
        try:
            form, control, original, guard = self._preflight()
        except Exception as error:
            self._failed = True
            _log_stock("preflight", error)
            return
        try:
            self._install(form, control, original, guard)
        except Exception as error:
            self._failed = True
            _log_stock("install", error)

    def _preflight(self) -> tuple[object, object, Callable, Callable[[], None]]:
        form = self._window.native
        if form is None or form.InvokeRequired:
            raise _FramePreflightError("frame must install on the UI thread")
        browser = form.browser
        control = browser.webview
        if control.CoreWebView2 is not None:
            raise _FramePreflightError("WebView2 initialized before the frame")
        original = browser.on_webview_ready
        if not callable(original):
            raise _FramePreflightError("WebView2 initialization handler is unavailable")
        self._native.resolve()
        guard = self._native.restored_bounds_guard(form)
        self._native.window_handle(form)
        self._native.window_handle(control)
        return form, control, original, guard

    def _install(
        self,
        form: object,
        control: object,
        original: Callable[[object, object], None],
        guard: Callable[[], None],
    ) -> None:
        hwnd = self._native.window_handle(form)
        control.CoreWebView2InitializationCompleted -= original
        try:
            control.CoreWebView2InitializationCompleted += self._initialization_completed
        except Exception:
            control.CoreWebView2InitializationCompleted += original
            raise
        self._original_ready = original
        self._control = control
        self._hwnd = hwnd
        self._guard = guard
        try:
            # The subclass stays inert until Mica lands, so the window first
            # shows with the stock caption.
            self._native.subclass(hwnd, self._procedure)
        except Exception:
            # Without a subclass the wrapper only forwards; hand the event
            # back to pywebview's own handler when that can be done exactly.
            try:
                control.CoreWebView2InitializationCompleted += original
            except Exception as error:
                _log_failure("frame.handler_restore_failed", error)
                raise
            self._original_ready = None
            try:
                control.CoreWebView2InitializationCompleted -= (
                    self._initialization_completed
                )
            except Exception as error:
                _log_failure("frame.handler_restore_failed", error)
            raise
        self._subclassed = True
        self._form = form

    def _initialization_completed(self, sender: object, args: object) -> None:
        original = self._original_ready
        try:
            if self._subclassed and not self._failed:
                self._enable_nonclient_regions(sender, args)
        finally:
            if original is not None:
                original(sender, args)

    def _enable_nonclient_regions(self, sender: object, args: object) -> None:
        try:
            if args.IsSuccess is not True:
                raise RuntimeError("WebView2 initialization did not succeed")
            settings = sender.CoreWebView2.Settings
            settings.IsNonClientRegionSupportEnabled = True
            if settings.IsNonClientRegionSupportEnabled is not True:
                raise RuntimeError("WebView2 non-client regions did not enable")
        except Exception as error:
            _log_stock("nonclient", error)
            self._fall_back()
            return
        self._nonclient = True
        self._update_mode()

    def _update_mode(self) -> None:
        wanted = (
            self._subclassed
            and self._nonclient
            and not self._failed
            and self._material == "mica"
        )
        if wanted == self._extended:
            return
        try:
            if wanted:
                self._switch_extended()
            else:
                self._switch_stock()
        except Exception as error:
            _log_stock("switch", error)
            self._fall_back()

    def _switch_extended(self) -> None:
        native = self._native
        # No snapshot answers until one is taken on the extended client.
        self._geometry = None
        self._applied = None
        self._extended = True
        native.frame_changed(self._hwnd)
        self._recompute(self._hwnd)
        self._clear_restored_bounds_unless_normal()
        logging.getLogger("namisync").info("frame.mode mode=extended")

    def _switch_stock(self) -> None:
        native = self._native
        self._extended = False
        self._geometry = None
        self._applied = None
        native.clear_region(native.window_handle(self._control))
        native.set_top_padding(self._form, 0)
        native.frame_changed(self._hwnd)
        self._clear_restored_bounds_unless_normal()
        logging.getLogger("namisync").info(
            "frame.mode mode=stock reason=material",
        )

    def _clear_restored_bounds_unless_normal(self) -> None:
        # WinForms saved a restored size under the other frame; Windows' own
        # placement restores the right outer size.
        hwnd = self._hwnd
        if self._native.is_maximized(hwnd) or self._native.is_minimized(hwnd):
            self._clear_restored_bounds()

    def _fall_back(self) -> None:
        self._failed = True
        self._extended = False
        self._geometry = None
        native = self._native
        steps: tuple[tuple[str, Callable[[], None]], ...] = (
            ("frame.unsubclass_failed", self._unsubclass),
            (
                "frame.region_clear_failed",
                lambda: native.clear_region(native.window_handle(self._control)),
            ),
            ("frame.padding_clear_failed", lambda: native.set_top_padding(self._form, 0)),
            ("frame.frame_change_failed", lambda: native.frame_changed(self._hwnd)),
        )
        for event, step in steps:
            try:
                step()
            except Exception as error:
                _log_failure(event, error)
        self._applied = None

    def _unsubclass(self) -> None:
        if self._subclassed:
            self._subclassed = False
            self._native.unsubclass(self._hwnd)

    def _procedure(self, hwnd: int, message: int, wparam: int, lparam: int) -> int:
        native = self._native
        result: int | None = None
        try:
            if message == _WM_NCDESTROY:
                self._extended = False
                self._geometry = None
                self._unsubclass()
            elif not self._extended:
                pass
            elif message == _WM_NCHITTEST:
                answer = self._hit_test(hwnd, message, wparam, lparam)
                if answer is not None:
                    return answer
            elif message in _HOVER_MESSAGES:
                handled = native.dwm_procedure(hwnd, message, wparam, lparam)
                if handled is not None:
                    return handled
            elif message == _WM_NCCALCSIZE and wparam:
                top = native.calc_size_top(lparam)
                result = native.default_procedure(hwnd, message, wparam, lparam)
                native.set_calc_size_top(lparam, top)
                return result
            elif message in _RECOMPUTE_MESSAGES:
                result = native.default_procedure(hwnd, message, wparam, lparam)
                if message == _WM_SIZE and wparam in (_SIZE_MINIMIZED, _SIZE_MAXIMIZED):
                    self._clear_restored_bounds()
                if not (message == _WM_SIZE and wparam == _SIZE_MINIMIZED):
                    self._recompute(hwnd)
                return result
        except Exception as error:
            self._report_once("frame.procedure_failed", error)
            if result is not None:
                return result
        return native.default_procedure(hwnd, message, wparam, lparam)

    def _hit_test(self, hwnd: int, message: int, wparam: int, lparam: int) -> int | None:
        # DwmDefWindowProc draws caption-button hover (EV-0042); it must see
        # every hit test even where the snapshot answers.
        dwm_code = self._native.dwm_procedure(hwnd, message, wparam, lparam)
        geometry = self._geometry
        if geometry is None:
            return None
        left, top = self._native.window_origin(hwnd)
        x = ctypes.c_short(lparam & 0xFFFF).value - left
        y = ctypes.c_short((lparam >> 16) & 0xFFFF).value - top
        return geometry.hit_test(x, y, dwm_code)

    def _clear_restored_bounds(self) -> None:
        # EV-0044: on leaving the normal state, WinForms saves the client size
        # and would restore it through the stock frame, growing the window on
        # every maximize or minimize cycle; Windows' own placement is right.
        guard = self._guard
        if guard is None:
            return
        try:
            guard()
        except Exception as error:
            self._report_once("frame.restore_guard_failed", error)

    def _recompute(self, hwnd: int) -> None:
        if self._recomputing or not self._extended:
            return
        native = self._native
        self._recomputing = True
        try:
            if native.is_minimized(hwnd):
                return
            maximized = native.is_maximized(hwnd)
            padding = maximized_top_padding(maximized, native.frame_metric(hwnd))
            if native.top_padding(self._form) != padding:
                native.set_top_padding(self._form, padding)
            webview_hwnd = native.window_handle(self._control)
            geometry = frame_geometry(
                native.observe(
                    hwnd,
                    webview_hwnd,
                    maximized=maximized,
                    top_padding=padding,
                )
            )
            applied = (webview_hwnd, geometry)
            if applied != self._applied:
                native.apply_region(webview_hwnd, geometry.webview_size, geometry.holes())
                self._applied = applied
            self._geometry = geometry
        finally:
            self._recomputing = False

    def _report_once(self, event: str, error: Exception) -> None:
        if event in self._reported:
            return
        self._reported.add(event)
        _log_failure(event, error)


LRESULT = ctypes.c_ssize_t
WPARAM = ctypes.c_size_t
LPARAM = ctypes.c_ssize_t
_SUBCLASSPROC = ctypes.WINFUNCTYPE(
    LRESULT,
    wintypes.HWND,
    wintypes.UINT,
    WPARAM,
    LPARAM,
    ctypes.c_size_t,
    ctypes.c_size_t,
)
_SUBCLASS_ID = 0x4E414D49  # "NAMI"
_SWP_FRAMECHANGED = 0x0001 | 0x0002 | 0x0004 | 0x0010 | 0x0020
_RGN_DIFF = 4
_SM_CYSIZEFRAME = 33
_SM_CXPADDEDBORDER = 92
_DWMWA_CAPTION_BUTTON_BOUNDS = 5
_STATE_SYSTEM_INVISIBLE = 0x00008000
_TITLEBAR_BUTTONS = (2, 3, 5)


class _NCCALCSIZE_PARAMS(ctypes.Structure):
    _fields_ = [("rgrc", wintypes.RECT * 3), ("lppos", ctypes.c_void_p)]


class _TITLEBARINFOEX(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcTitleBar", wintypes.RECT),
        ("rgstate", wintypes.DWORD * 6),
        ("rgrect", wintypes.RECT * 6),
    ]


class _WindowsFrameNative:
    """Win32 subclass, region and WinForms reflection boundary."""

    def __init__(self) -> None:
        self._callback: object | None = None
        self._resolved = False

    def resolve_subclass(self) -> None:
        comctl32 = ctypes.WinDLL("comctl32", use_last_error=True)
        comctl32.SetWindowSubclass.argtypes = (
            wintypes.HWND, _SUBCLASSPROC, ctypes.c_size_t, ctypes.c_size_t,
        )
        comctl32.SetWindowSubclass.restype = wintypes.BOOL
        comctl32.RemoveWindowSubclass.argtypes = (
            wintypes.HWND, _SUBCLASSPROC, ctypes.c_size_t,
        )
        comctl32.RemoveWindowSubclass.restype = wintypes.BOOL
        comctl32.DefSubclassProc.argtypes = (wintypes.HWND, wintypes.UINT, WPARAM, LPARAM)
        comctl32.DefSubclassProc.restype = LRESULT
        self._comctl32 = comctl32

    def resolve(self) -> None:
        if self._resolved:
            return
        self.resolve_subclass()
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
        dwmapi = ctypes.WinDLL("dwmapi")
        dwmapi.DwmDefWindowProc.argtypes = (
            wintypes.HWND, wintypes.UINT, WPARAM, LPARAM, ctypes.POINTER(LRESULT),
        )
        dwmapi.DwmDefWindowProc.restype = wintypes.BOOL
        dwmapi.DwmGetWindowAttribute.argtypes = (
            wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
        )
        dwmapi.DwmGetWindowAttribute.restype = ctypes.c_long
        user32.SendMessageW.argtypes = (wintypes.HWND, wintypes.UINT, WPARAM, LPARAM)
        user32.SendMessageW.restype = LRESULT
        user32.SetWindowPos.argtypes = (
            wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
            ctypes.c_int, ctypes.c_int, wintypes.UINT,
        )
        user32.SetWindowPos.restype = wintypes.BOOL
        user32.GetWindowRect.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.RECT))
        user32.GetWindowRect.restype = wintypes.BOOL
        user32.IsIconic.argtypes = (wintypes.HWND,)
        user32.IsIconic.restype = wintypes.BOOL
        user32.IsZoomed.argtypes = (wintypes.HWND,)
        user32.IsZoomed.restype = wintypes.BOOL
        user32.GetDpiForWindow.argtypes = (wintypes.HWND,)
        user32.GetDpiForWindow.restype = wintypes.UINT
        user32.GetSystemMetricsForDpi.argtypes = (ctypes.c_int, wintypes.UINT)
        user32.GetSystemMetricsForDpi.restype = ctypes.c_int
        user32.SetWindowRgn.argtypes = (wintypes.HWND, wintypes.HANDLE, wintypes.BOOL)
        user32.SetWindowRgn.restype = ctypes.c_int
        gdi32.CreateRectRgn.argtypes = (ctypes.c_int,) * 4
        gdi32.CreateRectRgn.restype = wintypes.HANDLE
        gdi32.CombineRgn.argtypes = (
            wintypes.HANDLE, wintypes.HANDLE, wintypes.HANDLE, ctypes.c_int,
        )
        gdi32.CombineRgn.restype = ctypes.c_int
        gdi32.DeleteObject.argtypes = (wintypes.HANDLE,)
        gdi32.DeleteObject.restype = wintypes.BOOL
        self._user32 = user32
        self._gdi32 = gdi32
        self._dwmapi = dwmapi
        self._resolved = True

    def window_handle(self, control: object) -> int:
        handle = control.Handle
        value = int(handle.ToInt64() if hasattr(handle, "ToInt64") else handle)
        if value <= 0:
            raise RuntimeError("native window handle is unavailable")
        return value

    def restored_bounds_guard(self, form: object) -> Callable[[], None]:
        # Private WinForms state on the pinned .NET Framework 4.8 runtime
        # (EV-0044). A missing or retyped field leaves the stock frame.
        import clr
        from System.Reflection import BindingFlags
        from System.Windows.Forms import BoundsSpecified, Form

        field = clr.GetClrType(Form).GetField(
            "restoredWindowBoundsSpecified",
            BindingFlags.NonPublic | BindingFlags.Instance,
        )
        if field is None or field.FieldType != clr.GetClrType(BoundsSpecified):
            raise _FramePreflightError("WinForms restore state is unavailable")
        cleared = getattr(BoundsSpecified, "None")

        def clear() -> None:
            field.SetValue(form, cleared)

        return clear

    def subclass(self, hwnd: int, procedure: WindowProcedure) -> None:
        def call(window, message, wparam, lparam, _identifier, _data):
            return procedure(int(window or 0), int(message), int(wparam), int(lparam))

        callback = _SUBCLASSPROC(call)
        if not self._comctl32.SetWindowSubclass(hwnd, callback, _SUBCLASS_ID, 0):
            raise ctypes.WinError(ctypes.get_last_error())
        self._callback = callback

    def unsubclass(self, hwnd: int) -> None:
        callback = self._callback
        if callback is None:
            return
        if not self._comctl32.RemoveWindowSubclass(hwnd, callback, _SUBCLASS_ID):
            raise ctypes.WinError(ctypes.get_last_error())

    def default_procedure(self, hwnd: int, message: int, wparam: int, lparam: int) -> int:
        return int(self._comctl32.DefSubclassProc(hwnd, message, wparam, lparam))

    def dwm_procedure(
        self, hwnd: int, message: int, wparam: int, lparam: int,
    ) -> int | None:
        result = LRESULT(0)
        if self._dwmapi.DwmDefWindowProc(
            hwnd, message, wparam, lparam, ctypes.byref(result),
        ):
            return int(result.value)
        return None

    def frame_changed(self, hwnd: int) -> None:
        if not self._user32.SetWindowPos(hwnd, None, 0, 0, 0, 0, _SWP_FRAMECHANGED):
            raise ctypes.WinError(ctypes.get_last_error())

    def calc_size_top(self, lparam: int) -> int:
        params = _NCCALCSIZE_PARAMS.from_address(lparam)
        return int(params.rgrc[0].top)

    def set_calc_size_top(self, lparam: int, top: int) -> None:
        _NCCALCSIZE_PARAMS.from_address(lparam).rgrc[0].top = top

    def is_minimized(self, hwnd: int) -> bool:
        return bool(self._user32.IsIconic(hwnd))

    def is_maximized(self, hwnd: int) -> bool:
        return bool(self._user32.IsZoomed(hwnd))

    def frame_metric(self, hwnd: int) -> int:
        dpi = self._dpi(hwnd)
        return int(
            self._user32.GetSystemMetricsForDpi(_SM_CYSIZEFRAME, dpi)
            + self._user32.GetSystemMetricsForDpi(_SM_CXPADDEDBORDER, dpi)
        )

    def window_origin(self, hwnd: int) -> tuple[int, int]:
        rect = self._rect(hwnd)
        return rect[0], rect[1]

    def observe(
        self, hwnd: int, webview_hwnd: int, *, maximized: bool, top_padding: int,
    ) -> FrameObservation:
        info = _TITLEBARINFOEX()
        info.cbSize = ctypes.sizeof(info)
        self._user32.SendMessageW(
            hwnd, _WM_GETTITLEBARINFOEX, 0, ctypes.addressof(info),
        )
        title_buttons: tuple[Rect, Rect, Rect] | None = tuple(
            (
                int(info.rgrect[index].left),
                int(info.rgrect[index].top),
                int(info.rgrect[index].right),
                int(info.rgrect[index].bottom),
            )
            for index in _TITLEBAR_BUTTONS
        )
        if any(info.rgstate[index] & _STATE_SYSTEM_INVISIBLE for index in _TITLEBAR_BUTTONS):
            title_buttons = None
        bounds = wintypes.RECT()
        caption_bounds: Rect | None = None
        if self._dwmapi.DwmGetWindowAttribute(
            hwnd,
            _DWMWA_CAPTION_BUTTON_BOUNDS,
            ctypes.byref(bounds),
            ctypes.sizeof(bounds),
        ) >= 0:
            caption_bounds = (bounds.left, bounds.top, bounds.right, bounds.bottom)
        return FrameObservation(
            dpi=self._dpi(hwnd),
            maximized=maximized,
            top_padding=top_padding,
            window=self._rect(hwnd),
            webview=self._rect(webview_hwnd),
            title_buttons=title_buttons,
            caption_bounds=caption_bounds,
        )

    def apply_region(
        self, webview_hwnd: int, size: tuple[int, int], holes: tuple[Rect, ...],
    ) -> None:
        if not holes:
            self.clear_region(webview_hwnd)
            return
        gdi32 = self._gdi32
        region = gdi32.CreateRectRgn(0, 0, size[0], size[1])
        if not region:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            for left, top, right, bottom in holes:
                hole = gdi32.CreateRectRgn(left, top, right, bottom)
                if not hole:
                    raise ctypes.WinError(ctypes.get_last_error())
                try:
                    if not gdi32.CombineRgn(region, region, hole, _RGN_DIFF):
                        raise ctypes.WinError(ctypes.get_last_error())
                finally:
                    gdi32.DeleteObject(hole)
            if not self._user32.SetWindowRgn(webview_hwnd, region, True):
                raise ctypes.WinError(ctypes.get_last_error())
        except BaseException:
            gdi32.DeleteObject(region)
            raise
        # The system owns the region after a successful SetWindowRgn.

    def clear_region(self, webview_hwnd: int) -> None:
        if not self._user32.SetWindowRgn(webview_hwnd, None, True):
            raise ctypes.WinError(ctypes.get_last_error())

    def top_padding(self, form: object) -> int:
        return int(form.Padding.Top)

    def set_top_padding(self, form: object, value: int) -> None:
        from System.Windows.Forms import Padding

        current = form.Padding
        form.Padding = Padding(current.Left, value, current.Right, current.Bottom)

    def _dpi(self, hwnd: int) -> int:
        dpi = int(self._user32.GetDpiForWindow(hwnd))
        if dpi <= 0:
            raise ctypes.WinError(ctypes.get_last_error())
        return dpi

    def _rect(self, hwnd: int) -> Rect:
        rect = wintypes.RECT()
        if not self._user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            raise ctypes.WinError(ctypes.get_last_error())
        return (rect.left, rect.top, rect.right, rect.bottom)


def configure_session_end(window: object, end_session: Callable[[], None]) -> None:
    """Keep Windows session messages out of WinForms' ordinary closing event."""

    # A distinct callback owns this subclass, including when the optional
    # caption removes its own. The before_show handler keeps it alive.
    native = _WindowsFrameNative()
    ending = False

    def procedure(hwnd: int, message: int, wparam: int, lparam: int) -> int:
        nonlocal ending
        if message == _WM_QUERYENDSESSION:
            return 1
        if message == _WM_ENDSESSION:
            if wparam and not ending:
                ending = True
                try:
                    end_session()
                except Exception as error:
                    _log_failure("shutdown.session_end_failed", error)
            return 0
        if message == _WM_NCDESTROY:
            try:
                native.unsubclass(hwnd)
            except Exception as error:
                _log_failure("shutdown.unsubclass_failed", error)
        return native.default_procedure(hwnd, message, wparam, lparam)

    def before_show() -> None:
        try:
            native.resolve_subclass()
            native.subclass(native.window_handle(window.native), procedure)
        except Exception as error:
            _log_failure("shutdown.session_hook_failed", error)

    window.events.before_show += before_show


def configure_window_frame(
    window: object,
    *,
    native: FrameNative | None = None,
) -> WindowFrameController:
    """Register the extended frame at pywebview's ``before_show`` seam."""

    controller = WindowFrameController(window, native or _WindowsFrameNative())
    controller.attach()
    return controller


def _log_stock(reason: str, error: Exception) -> None:
    logging.getLogger("namisync").warning(
        "frame.mode mode=stock reason=%s exception_type=%s",
        reason,
        type(error).__name__,
    )


def _log_failure(event: str, error: Exception) -> None:
    logging.getLogger("namisync").error(
        "%s exception_type=%s",
        event,
        type(error).__name__,
    )
