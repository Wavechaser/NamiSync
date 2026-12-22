"""Installed-wheel child process for the M2-B1 extended-frame gate.

It runs the real desktop host, observes the extended frame with read-only
Win32 queries (``WM_NCHITTEST`` by SendMessage, ``WindowFromPoint``, region and
rectangle reads) and changes window state only through ``SetWindowPos``,
``WM_SYSCOMMAND`` and ``Form.WindowState``. It sends no keyboard or mouse
input. The parent owns every verdict; this child records observations.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import sys
import threading
import time
from ctypes import wintypes
from pathlib import Path
from typing import Any, Callable

from _headed_evidence import EvidencePaths, EvidencePublisher


_WM_NCHITTEST = 0x0084
_WM_SYSCOMMAND = 0x0112
_WM_GETTITLEBARINFOEX = 0x033F
_SC_MINIMIZE = 0xF020
_SC_MAXIMIZE = 0xF030
_SC_RESTORE = 0xF120
_HWND_TOPMOST = -1
_SWP_NOSIZE = 0x0001
_SWP_NOMOVE = 0x0002
_SWP_NOZORDER = 0x0004
_SWP_NOACTIVATE = 0x0010
_STATE_SYSTEM_INVISIBLE = 0x00008000
_SETTLE_SECONDS = 0.8
_INK_THRESHOLD = 32
# Appearance reads Windows through this switch: None is the real system, and
# "nomaterial" reports a build below Mica's minimum so appearance lands opaque.
_FORCED: dict[str, str | None] = {"mode": None}
_NO_MICA_BUILD = 22000

_DOM_PROBE = r"""
(() => {
  const header = document.querySelector(".nami-shell__header");
  if (!(header instanceof HTMLElement)) {
    return JSON.stringify({ header: null });
  }
  const rect = header.getBoundingClientRect();
  const style = getComputedStyle(header);
  const strip = parseFloat(getComputedStyle(document.documentElement)
    .getPropertyValue("--caption-strip-block-size"));
  const reserve = parseFloat(style.paddingInlineEnd);
  const band = 6;
  const interactive = [];
  const selector = "a[href], button, input, select, textarea, [tabindex], [contenteditable]";
  for (const element of document.querySelectorAll(selector)) {
    const box = element.getBoundingClientRect();
    if (box.width === 0 || box.height === 0) continue;
    const underButtons = box.right > innerWidth - reserve && box.top < strip;
    const inBand = box.top < band;
    if (underButtons || inBand) {
      interactive.push({ tag: element.tagName, id: element.id, top: box.top, right: box.right });
    }
  }
  const slot = document.querySelector("#title-selector");
  const items = slot === null ? [] : [...slot.querySelectorAll(".nami-selector-bar__item")];
  const slotBox = slot?.getBoundingClientRect();
  const badge = document.querySelector(".nami-instance-badge");
  const badgeBox = badge?.getBoundingClientRect();
  const titleBox = document.querySelector(".nami-shell__header h1")?.getBoundingClientRect();
  return JSON.stringify({
    badge: badge === null ? null : {
      label: badge.getAttribute("aria-label"),
      mask: getComputedStyle(badge).getPropertyValue("mask-image"),
      display: getComputedStyle(badge).display,
      instance: document.documentElement.getAttribute("data-instance"),
      tabindex: badge.getAttribute("tabindex"),
      app_region: getComputedStyle(badge).getPropertyValue("app-region"),
      rect: { left: badgeBox.left, top: badgeBox.top, right: badgeBox.right, bottom: badgeBox.bottom },
      title_right: titleBox.right,
    },
    header: { left: rect.left, top: rect.top, right: rect.right, bottom: rect.bottom },
    app_region: style.getPropertyValue("app-region"),
    reserve,
    strip,
    viewport: { width: innerWidth, height: innerHeight },
    device_pixel_ratio: devicePixelRatio,
    interactive_in_caption: interactive,
    status: document.querySelector("#host-status")?.textContent ?? null,
    selector: {
      visible: slot !== null && !slot.hidden && slotBox.width > 0 && slotBox.height > 0,
      options: items.length,
      rect: slotBox === undefined ? null
        : { left: slotBox.left, top: slotBox.top, right: slotBox.right, bottom: slotBox.bottom },
      app_region: items.map((item) => getComputedStyle(item).getPropertyValue("app-region")),
    },
  });
})()
"""

# M2-B4: show the title strip's task function selector as a task review page
# does, through the real component the page serves. The gate's empty data root
# has no task, so the selector renders Sync (current) and Integrity
# (unavailable) into `#title-selector`. Showing and measuring run in one
# evaluation, so the shell's renderTasks cannot hide the slot in between.
_LOAD_SELECTOR = r"""
(() => {
  window.__frameGateSelector = null;
  // The longest text any cause renders stands in for the longest status line
  // (M2-B4 checkpoint review: long statuses wrapped the strip at 1024 px).
  const longest = (causes) => causes.causeCodes().map((code) => {
    try { return causes.wording(causes.cause(code)) ?? ""; } catch { return ""; }
  }).filter((text) => typeof text === "string")
    .reduce((best, text) => text.length > best.length ? text : best, "");
  Promise.all([import("/view_selector.js"), import("/causes.js")]).then(
    ([module, causes]) => {
      window.__frameGateSelector = { create: module.createViewSelector, longest: longest(causes), error: null };
    },
    (error) => { window.__frameGateSelector = { create: null, longest: "", error: String(error) }; });
  return true;
})()
"""
_SELECTOR_LOADED = r"""
(() => window.__frameGateSelector === null ? null
  : JSON.stringify({ error: window.__frameGateSelector.error }))()
"""
_SELECTOR_DOM_PROBE = r"""
(() => {
  const slot = document.querySelector("#title-selector");
  // The title must not move when the status line or the selector appears
  // (user review, 2026-12-14): measure its top bare, with status, then with
  // the selector, forcing layout each time.
  const titleTop = () => document.querySelector(".nami-shell__header h1").getBoundingClientRect().top;
  const status = document.querySelector("#host-status");
  const savedStatus = status?.textContent ?? "";
  // The shell hides the status once the host is ready: show it while measuring.
  const savedHidden = status?.hidden ?? false;
  if (slot instanceof HTMLElement) slot.hidden = true;
  if (status !== null) status.textContent = "";
  const bare = titleTop();
  if (status !== null) { status.textContent = savedStatus || "Ready."; status.hidden = false; }
  const withStatus = titleTop();
  if (slot instanceof HTMLElement) {
    const selector = window.__frameGateSelector.create("Task function", () => {});
    selector.render([
      { id: "plan", label: "Sync", available: true, current: true, reason: null },
      { id: "verify", label: "Integrity", available: false, current: false, reason: "This plan has not run yet" },
    ]);
    slot.replaceChildren(selector.element);
    slot.hidden = false;
  }
  const withSelector = titleTop();
  const longest = window.__frameGateSelector.longest;
  if (status !== null) { status.textContent = longest; status.hidden = false; }
  const records = window.__frameGateSelector.create("History and Data", () => {});
  records.render(["History", "Locations", "Database"].map((label, index) => ({
    id: label.toLowerCase(), label, available: true, current: index === 0, reason: null,
  })));
  const taskSelector = slot.firstElementChild;
  slot.replaceChildren(records.element);
  if (Math.abs(titleTop() - bare) > 0.5) throw new Error("Records selector moved the title");
  slot.replaceChildren(taskSelector);
  const header = document.querySelector(".nami-shell__header").getBoundingClientRect();
  const selectorBox = slot instanceof HTMLElement ? slot.getBoundingClientRect() : null;
  const longStatus = {
    length: longest.length,
    title_top: titleTop(),
    header_bottom: header.bottom,
    selector_top: selectorBox === null ? null : selectorBox.top,
  };
  if (status !== null) { status.textContent = savedStatus; status.hidden = savedHidden; }
  const measured = JSON.parse(PROBE);
  measured.title_tops = { bare, with_status: withStatus, with_selector: withSelector };
  measured.long_status = longStatus;
  return JSON.stringify(measured);
})()
""".replace("PROBE", _DOM_PROBE.strip())

class _TITLEBARINFOEX(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcTitleBar", wintypes.RECT),
        ("rgstate", wintypes.DWORD * 6),
        ("rgrect", wintypes.RECT * 6),
    ]


class _MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
    ]


def _user32() -> Any:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.SendMessageW.argtypes = (
        wintypes.HWND, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t,
    )
    user32.SendMessageW.restype = ctypes.c_ssize_t
    user32.WindowFromPoint.argtypes = (wintypes.POINT,)
    user32.WindowFromPoint.restype = wintypes.HWND
    user32.GetParent.argtypes = (wintypes.HWND,)
    user32.GetParent.restype = wintypes.HWND
    user32.GetAncestor.argtypes = (wintypes.HWND, wintypes.UINT)
    user32.GetAncestor.restype = wintypes.HWND
    user32.GetClassNameW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
    user32.GetWindowRect.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.RECT))
    user32.SetWindowPos.argtypes = (
        wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
        ctypes.c_int, ctypes.c_int, wintypes.UINT,
    )
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.SetForegroundWindow.argtypes = (wintypes.HWND,)
    user32.MonitorFromWindow.argtypes = (wintypes.HWND, wintypes.DWORD)
    user32.MonitorFromWindow.restype = wintypes.HMONITOR
    user32.GetMonitorInfoW.argtypes = (wintypes.HMONITOR, ctypes.POINTER(_MONITORINFO))
    user32.GetWindowRgn.argtypes = (wintypes.HWND, wintypes.HANDLE)
    user32.GetWindowRgn.restype = ctypes.c_int
    user32.GetDpiForWindow.argtypes = (wintypes.HWND,)
    user32.GetDpiForWindow.restype = wintypes.UINT
    user32.IsZoomed.argtypes = (wintypes.HWND,)
    user32.IsIconic.argtypes = (wintypes.HWND,)
    return user32


_USER32 = _user32()
_GDI32 = ctypes.WinDLL("gdi32", use_last_error=True)
_GDI32.CreateRectRgn.restype = wintypes.HANDLE
_GDI32.PtInRegion.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_int)
_GDI32.DeleteObject.argtypes = (wintypes.HANDLE,)


def _rect(hwnd: int) -> list[int]:
    rect = wintypes.RECT()
    if not _USER32.GetWindowRect(hwnd, ctypes.byref(rect)):
        raise ctypes.WinError(ctypes.get_last_error())
    return [rect.left, rect.top, rect.right, rect.bottom]


def _class_name(hwnd: int) -> str:
    buffer = ctypes.create_unicode_buffer(256)
    _USER32.GetClassNameW(hwnd, buffer, 256)
    return buffer.value


def _pack(x: int, y: int) -> int:
    return ((y & 0xFFFF) << 16) | (x & 0xFFFF)


def _hit(hwnd: int, x: int, y: int) -> int:
    return int(_USER32.SendMessageW(hwnd, _WM_NCHITTEST, 0, _pack(x, y)))


def _receiver(x: int, y: int) -> int:
    return int(_USER32.WindowFromPoint(wintypes.POINT(x, y)) or 0)


def _title_buttons(hwnd: int) -> dict[str, object]:
    info = _TITLEBARINFOEX()
    info.cbSize = ctypes.sizeof(info)
    _USER32.SendMessageW(hwnd, _WM_GETTITLEBARINFOEX, 0, ctypes.addressof(info))
    return {
        "rects": [
            [info.rgrect[index].left, info.rgrect[index].top,
             info.rgrect[index].right, info.rgrect[index].bottom]
            for index in (2, 3, 5)
        ],
        "invisible": [
            bool(info.rgstate[index] & _STATE_SYSTEM_INVISIBLE) for index in (2, 3, 5)
        ],
    }


def _work_area(hwnd: int) -> list[int]:
    info = _MONITORINFO()
    info.cbSize = ctypes.sizeof(info)
    monitor = _USER32.MonitorFromWindow(hwnd, 2)
    if not _USER32.GetMonitorInfoW(monitor, ctypes.byref(info)):
        raise ctypes.WinError(ctypes.get_last_error())
    work = info.rcWork
    return [work.left, work.top, work.right, work.bottom]


def _foreground_owner() -> dict[str, object]:
    handle = int(_USER32.GetForegroundWindow() or 0)
    pid = wintypes.DWORD()
    if handle:
        _USER32.GetWindowThreadProcessId(handle, ctypes.byref(pid))
    return {
        "class": _class_name(handle) if handle else "",
        "same_process": pid.value == os.getpid(),
    }


def _json(value: object) -> object:
    return json.loads(json.dumps(value))


class _Recorder:
    def __init__(self, evidence: EvidencePaths) -> None:
        self._publisher = EvidencePublisher(evidence)
        self._lock = threading.Lock()
        self._initial: str | None = None
        self.data: dict[str, Any] = {"schema_version": 1, "startup_errors": []}

    def startup_error(self, message: str) -> None:
        del message
        with self._lock:
            self.data["startup_errors"].append({"type": "DesktopStartupError"})

    def ready(self) -> None:
        with self._lock:
            if self._initial is None:
                self._publisher.publish_ready(_json(self.data))
                self._initial = "ready"

    def failure(self, stage: str, error: BaseException) -> None:
        with self._lock:
            if self._initial is not None:
                return
            failure = {"stage": stage, "type": type(error).__name__, "detail": str(error)[:400]}
            self._publisher.publish_failure(_json({"failure": failure, "partial": self.data}))
            self._initial = "failure"

    @property
    def settled(self) -> bool:
        with self._lock:
            return self._initial is not None

    def finish(self, exit_code: int, *, host_returned: bool) -> None:
        self._publisher.publish_final({"host_returned": host_returned, "exit_code": exit_code})


class _Gate:
    def __init__(
        self,
        window: object,
        controller: object,
        appearance: object,
        recorder: _Recorder,
    ) -> None:
        self.window = window
        self.controller = controller
        self.appearance = appearance
        self.recorder = recorder
        self.hwnd = 0
        self.webview = 0

    def ui(self, function: Callable[[], object]) -> object:
        from System import Action

        box: dict[str, object] = {}

        def run() -> None:
            try:
                box["value"] = function()
            except BaseException as error:  # noqa: BLE001 - surfaced below
                box["error"] = error

        self.window.native.Invoke(Action(run))
        if "error" in box:
            raise box["error"]  # type: ignore[misc]
        return box.get("value")

    def dom(self, script: str = _DOM_PROBE) -> dict[str, object]:
        raw = self.window.evaluate_js(script)
        value = json.loads(raw) if isinstance(raw, str) else raw
        if type(value) is not dict or value.get("header") is None:
            raise RuntimeError("packaged header is unavailable")
        return value

    def geometry(self) -> dict[str, object] | None:
        def read() -> dict[str, object] | None:
            geometry = self.controller.geometry
            if geometry is None:
                return None
            return {
                "maximized": geometry.maximized,
                "top_padding": geometry.top_padding,
                "window_size": list(geometry.window_size),
                "top_band": geometry.top_band,
                "corner": geometry.corner,
                "buttons": [[code, list(rect)] for code, rect in geometry.buttons],
                "button_source": geometry.button_source,
                "webview_origin": list(geometry.webview_origin),
                "webview_size": list(geometry.webview_size),
                "holes": [list(hole) for hole in geometry.holes()],
                "form_padding_top": int(self.window.native.Padding.Top),
            }

        return self.ui(read)  # type: ignore[return-value]

    def ink(self, rects: list[list[int]]) -> list[list[object]]:
        """Count glyph pixels at each button's center, read from the screen.

        A caption button DWM did not draw is a uniform fill there (the A7
        captures score 0); a drawn glyph differs from the dominant color.
        """

        import clr  # noqa: F401

        clr.AddReference("System.Drawing")
        from System.Drawing import Bitmap, Graphics, Size

        counts = []
        for x1, y1, x2, y2 in rects:
            half = max(4, (y2 - y1) * 3 // 10)
            cx, cy = (x1 + x2) // 2, (y1 + y2) // 2
            bitmap = Bitmap(2 * half, 2 * half)
            try:
                graphics = Graphics.FromImage(bitmap)
                try:
                    graphics.CopyFromScreen(cx - half, cy - half, 0, 0, Size(2 * half, 2 * half))
                finally:
                    graphics.Dispose()
                pixels = []
                for y in range(2 * half):
                    for x in range(2 * half):
                        color = bitmap.GetPixel(x, y)
                        pixels.append((color.R, color.G, color.B))
            finally:
                bitmap.Dispose()
            tally: dict[tuple[int, int, int], int] = {}
            for pixel in pixels:
                tally[pixel] = tally.get(pixel, 0) + 1
            dominant = max(tally, key=tally.__getitem__)
            counts.append([
                sum(
                    1 for pixel in pixels
                    if max(abs(a - b) for a, b in zip(pixel, dominant)) > _INK_THRESHOLD
                ),
                list(dominant),
            ])
        return counts

    def force_material(self, mode: str | None) -> None:
        _FORCED["mode"] = mode
        self.appearance._on_preference_changed()
        self.settle()
        self.settle()

    def stock_sample(self, label: str) -> dict[str, object]:
        # Reassert a foreground, topmost window: screen reads need it.
        self.topmost()
        hwnd = self.hwnd
        window = _rect(hwnd)
        webview = _rect(self.webview)
        title = _title_buttons(hwnd)
        info = _TITLEBARINFOEX()
        info.cbSize = ctypes.sizeof(info)
        _USER32.SendMessageW(hwnd, _WM_GETTITLEBARINFOEX, 0, ctypes.addressof(info))
        bar = info.rcTitleBar
        caption_y = (bar.top + bar.bottom) // 2
        caption_x = (window[0] + window[2]) // 2
        region = _GDI32.CreateRectRgn(0, 0, 0, 0)
        try:
            region_kind = int(_USER32.GetWindowRgn(self.webview, region))
        finally:
            _GDI32.DeleteObject(region)
        return {
            "label": label,
            "maximized": bool(_USER32.IsZoomed(hwnd)),
            "extended": bool(self.ui(lambda: self.controller.extended)),
            "geometry": self.geometry(),
            "form_padding_top": int(self.ui(lambda: self.window.native.Padding.Top)),
            "window": window,
            "webview": webview,
            "title_bar": [bar.left, bar.top, bar.right, bar.bottom],
            "title_buttons": title,
            "caption_code": _hit(hwnd, caption_x, caption_y),
            # Center and right-middle of each button. The stock procedure keeps
            # classic, narrower button geometry inside DWM's wider buttons
            # (also at 28c302a4), so only the right part is its own code.
            "button_codes": [
                [
                    _hit(hwnd, (x1 + x2) // 2, (y1 + y2) // 2),
                    _hit(hwnd, x2 - 3, (y1 + y2) // 2),
                ]
                for x1, y1, x2, y2 in title["rects"]
            ],
            "region_kind": region_kind,
            "ink": self.ink(title["rects"]),
            "foreground": int(_USER32.GetForegroundWindow() or 0) == hwnd,
            "foreground_owner": _foreground_owner(),
            "materials": list(self.recorder.data["materials"]),
        }

    def topmost(self) -> dict[str, object]:
        _USER32.SetWindowPos(
            self.hwnd, _HWND_TOPMOST, 0, 0, 0, 0, _SWP_NOMOVE | _SWP_NOSIZE,
        )
        _USER32.SetForegroundWindow(self.hwnd)
        time.sleep(0.4)
        return {"foreground": int(_USER32.GetForegroundWindow() or 0) == self.hwnd}

    def chrome_widget(self, receiver: int) -> int:
        handle = receiver
        while handle and handle != self.hwnd:
            if _class_name(handle) == "Chrome_WidgetWin_0":
                return handle
            handle = int(_USER32.GetParent(handle) or 0)
        return 0

    def sample(self, label: str, dom: dict[str, object] | None) -> dict[str, object]:
        self.topmost()
        hwnd = self.hwnd
        window = _rect(hwnd)
        webview = _rect(self.webview)
        geometry = self.geometry()
        title = _title_buttons(hwnd)
        dpi = int(_USER32.GetDpiForWindow(hwnd))
        points: list[dict[str, object]] = []
        rects = title["rects"]
        for expected, (x1, y1, x2, y2) in zip((8, 9, 20), rects):
            for name, (x, y) in (
                ("top_left", (x1, y1)),
                ("top_right", (x2 - 1, y1)),
                ("bottom_left", (x1, y2 - 1)),
                ("bottom_right", (x2 - 1, y2 - 1)),
                ("center", ((x1 + x2) // 2, (y1 + y2) // 2)),
            ):
                points.append({
                    "kind": "button", "name": name, "point": [x, y],
                    "expected": expected, "code": _hit(hwnd, x, y),
                    "receiver_is_form": _receiver(x, y) == hwnd,
                })
        if not bool(_USER32.IsZoomed(hwnd)):
            y = window[1] + 2
            for name, x, expected in (
                ("band_left", webview[0] + 4, 13),
                ("band_middle", (webview[0] + webview[2]) // 2, 12),
                ("band_right", webview[2] - 5, 14),
            ):
                points.append({
                    "kind": "band", "name": name, "point": [x, y], "expected": expected,
                    "code": _hit(hwnd, x, y), "receiver_is_form": _receiver(x, y) == hwnd,
                })
        page_points: list[dict[str, object]] = []
        if dom is not None:
            scale = float(dom["device_pixel_ratio"])
            viewport = dom["viewport"]
            header = dom["header"]
            probes = [
                ("header_drag", viewport["width"] / 2, (header["top"] + header["bottom"]) / 2, 2),
                ("header_left", 8, (header["top"] + header["bottom"]) / 2, 2),
                ("body", viewport["width"] / 2, viewport["height"] * 0.6, 1),
            ]
            if dom.get("badge") is not None:
                # M2-B4: the badge is plain text, so its center still drags.
                box = dom["badge"]["rect"]
                probes.append((
                    "badge_drag",
                    (box["left"] + box["right"]) / 2, (box["top"] + box["bottom"]) / 2, 2,
                ))
            for name, css_x, css_y, expected in probes:
                x = webview[0] + round(css_x * scale)
                y = webview[1] + round(css_y * scale)
                receiver = _receiver(x, y)
                widget = self.chrome_widget(receiver)
                page_points.append({
                    "name": name, "point": [x, y], "expected": expected,
                    "receiver_class": _class_name(receiver) if receiver else "",
                    "receiver_root_is_form": int(_USER32.GetAncestor(receiver, 2) or 0) == hwnd,
                    "widget_code": _hit(widget, x, y) if widget else None,
                    "form_code": _hit(hwnd, x, y),
                })
        region = self.region_probe(geometry, webview)
        return {
            "label": label,
            "extended": bool(self.ui(lambda: self.controller.extended)),
            "ink": self.ink(title["rects"]),
            "foreground": int(_USER32.GetForegroundWindow() or 0) == hwnd,
            "foreground_owner": _foreground_owner(),
            "dom": dom,
            "dpi": dpi,
            "maximized": bool(_USER32.IsZoomed(hwnd)),
            "window": window,
            "webview": webview,
            "work_area": _work_area(hwnd),
            "title_buttons": title,
            "geometry": geometry,
            "points": points,
            "page_points": page_points,
            "region": region,
        }

    def region_probe(self, geometry: dict[str, object] | None, webview: list[int]) -> dict[str, object]:
        region = _GDI32.CreateRectRgn(0, 0, 0, 0)
        try:
            kind = int(_USER32.GetWindowRgn(self.webview, region))
            holes_outside = []
            if geometry is not None:
                for x1, y1, x2, y2 in geometry["holes"]:
                    holes_outside.append(all(
                        not _GDI32.PtInRegion(region, x, y)
                        for x, y in ((x1, y1), (x2 - 1, y2 - 1), ((x1 + x2) // 2, (y1 + y2) // 2))
                    ))
            width, height = webview[2] - webview[0], webview[3] - webview[1]
            body_inside = bool(_GDI32.PtInRegion(region, width // 2, height // 2))
            return {"kind": kind, "holes_outside": holes_outside, "body_inside": body_inside}
        finally:
            _GDI32.DeleteObject(region)

    def settle(self) -> None:
        time.sleep(_SETTLE_SECONDS)

    def syscommand(self, command: int) -> None:
        _USER32.SendMessageW(self.hwnd, _WM_SYSCOMMAND, command, 0)
        self.settle()

    def window_state(self, name: str) -> None:
        from System.Windows.Forms import FormWindowState

        state = getattr(FormWindowState, name)
        self.ui(lambda: setattr(self.window.native, "WindowState", state))
        self.settle()

    def outer_size(self) -> list[int]:
        left, top, right, bottom = _rect(self.hwnd)
        return [right - left, bottom - top]

    def run(self) -> None:
        data = self.recorder.data
        handles = self.ui(lambda: [
            int(self.window.native.Handle.ToInt64()),
            int(self.window.native.browser.webview.Handle.ToInt64()),
        ])
        self.hwnd, self.webview = handles  # type: ignore[misc]
        deadline = time.monotonic() + 20
        while self.geometry() is None or not self.controller._extended:
            if time.monotonic() > deadline:
                raise RuntimeError("extended frame did not settle")
            time.sleep(0.2)
        dom = self.dom()
        data["dom"] = dom
        data["nonclient_enabled"] = bool(self.ui(
            lambda: self.window.native.browser.webview.CoreWebView2.Settings
            .IsNonClientRegionSupportEnabled
        ))
        data["foreground"] = self.topmost()
        data["samples"] = [self.sample("restored", dom)]
        initial = self.outer_size()
        data["initial_outer"] = initial
        data["dpi_scale"] = int(_USER32.GetDpiForWindow(self.hwnd)) / 96

        left, top, _right, _bottom = _rect(self.hwnd)
        _USER32.SetWindowPos(
            self.hwnd, None, 0, 0, initial[0] - 240, initial[1] - 160,
            _SWP_NOMOVE | _SWP_NOZORDER | _SWP_NOACTIVATE,
        )
        self.settle()
        data["samples"].append(self.sample("resized", self.dom()))
        _USER32.SetWindowPos(
            self.hwnd, None, 0, 0, initial[0], initial[1],
            _SWP_NOMOVE | _SWP_NOZORDER | _SWP_NOACTIVATE,
        )
        self.settle()
        restored = self.outer_size()
        data["restored_outer_after_resize"] = restored

        self.syscommand(_SC_MAXIMIZE)
        data["samples"].append(self.sample("maximized", self.dom()))
        self.syscommand(_SC_RESTORE)
        cycles: list[dict[str, object]] = []
        for index in range(3):
            self.syscommand(_SC_MAXIMIZE)
            maximized = bool(_USER32.IsZoomed(self.hwnd))
            self.syscommand(_SC_RESTORE)
            cycles.append({"driver": "syscommand", "index": index,
                           "maximized": maximized, "restored_outer": self.outer_size()})
        for index in range(3):
            self.window_state("Maximized")
            maximized = bool(_USER32.IsZoomed(self.hwnd))
            if index == 0:
                data["samples"].append(self.sample("maximized_state", self.dom()))
            self.window_state("Normal")
            cycles.append({"driver": "window_state", "index": index,
                           "maximized": maximized, "restored_outer": self.outer_size()})
        self.syscommand(_SC_MINIMIZE)
        minimized = bool(_USER32.IsIconic(self.hwnd))
        self.syscommand(_SC_RESTORE)
        cycles.append({"driver": "minimize", "index": 0, "maximized": minimized,
                       "restored_outer": self.outer_size()})
        data["cycles"] = cycles
        self.topmost()
        data["samples"].append(self.sample("restored_after_cycles", self.dom()))

        body = data["samples"][0]["page_points"][-1]["point"]
        timings = []
        for _ in range(200):
            start = time.perf_counter_ns()
            _hit(self.hwnd, *body)
            timings.append(time.perf_counter_ns() - start)
        timings.sort()
        data["hit_test_round_trip_us"] = {
            "median": timings[100] / 1000,
            "p99": timings[198] / 1000,
            "max": timings[-1] / 1000,
        }

        # A7: leaving Mica returns the stock caption live, and Mica restores it.
        stock: list[dict[str, object]] = []
        self.force_material("nomaterial")
        stock.append(self.stock_sample("stock_restored"))
        self.force_material(None)
        data["samples"].append(self.sample("mica_again", self.dom()))
        switches: list[dict[str, object]] = []
        self.syscommand(_SC_MAXIMIZE)
        self.force_material("nomaterial")
        stock.append(self.stock_sample("stock_maximized"))
        self.syscommand(_SC_RESTORE)
        switches.append({"direction": "to_stock", "restored_outer": self.outer_size()})
        self.syscommand(_SC_MAXIMIZE)
        self.force_material(None)
        data["samples"].append(self.sample("mica_maximized_again", self.dom()))
        self.syscommand(_SC_RESTORE)
        switches.append({"direction": "to_mica", "restored_outer": self.outer_size()})
        data["stock_samples"] = stock
        data["switch_cycles"] = switches
        self.topmost()
        data["samples"].append(self.sample("mica_restored_final", self.dom()))

        # M2-B4: the title selector shown in the strip at the minimum window
        # size (the host's 1024 x 640 logical minimum clamps the request), on
        # the extended frame and on the stock caption.
        self.window.evaluate_js(_LOAD_SELECTOR)
        deadline = time.monotonic() + 10
        while (loaded := self.window.evaluate_js(_SELECTOR_LOADED)) is None:
            if time.monotonic() > deadline:
                raise RuntimeError("view_selector.js did not load")
            time.sleep(0.1)
        if json.loads(loaded)["error"] is not None:
            raise RuntimeError(f"view_selector.js failed to load: {loaded}")
        _USER32.SetWindowPos(
            self.hwnd, None, 0, 0, 1, 1, _SWP_NOMOVE | _SWP_NOZORDER | _SWP_NOACTIVATE,
        )
        self.settle()
        data["minimum_outer"] = self.outer_size()
        data["samples"].append(self.sample("minimum_selector", self.dom(_SELECTOR_DOM_PROBE)))
        self.force_material("nomaterial")
        minimum_stock = self.stock_sample("stock_minimum_selector")
        minimum_stock["dom"] = self.dom(_SELECTOR_DOM_PROBE)
        stock.append(minimum_stock)
        self.force_material(None)
        _USER32.SetWindowPos(
            self.hwnd, None, 0, 0, initial[0], initial[1],
            _SWP_NOMOVE | _SWP_NOZORDER | _SWP_NOACTIVATE,
        )
        self.settle()
        data["handles_end"] = self.ui(lambda: [
            int(self.window.native.Handle.ToInt64()),
            int(self.window.native.browser.webview.Handle.ToInt64()),
        ])


def _install_observers(stack: Any, recorder: _Recorder) -> None:
    from dataclasses import replace
    from unittest.mock import patch

    from namisync.interfaces.web import appearance, frame, host

    data = recorder.data
    counts = {"pywebview_ready": 0, "frame_ready": 0, "before_load": 0, "load_url": 0}
    data["counts"] = counts
    data["materials"] = []
    timeline: list[dict[str, object]] = []
    data["timeline"] = timeline
    started = time.perf_counter()

    def mark(event: str, **facts: object) -> None:
        timeline.append({"event": event, "ms": round((time.perf_counter() - started) * 1000, 1), **facts})

    original_configure = host._configure_window_frame
    original_completed = frame.WindowFrameController._initialization_completed
    original_presented = frame.WindowFrameController.material_presented
    original_read = appearance._WindowsAppearanceNative.read

    def counted_completed(self, sender, args):
        counts["frame_ready"] += 1
        return original_completed(self, sender, args)

    def presented(self, material):
        original_presented(self, material)
        data["materials"].append([material, bool(self.extended)])
        mark("material", material=material, extended=bool(self.extended))

    def read(self):
        system = original_read(self)
        if _FORCED["mode"] == "nomaterial":
            return replace(system, build=_NO_MICA_BUILD)
        return system

    stack.enter_context(patch.object(
        frame.WindowFrameController, "_initialization_completed", counted_completed,
    ))
    stack.enter_context(patch.object(
        frame.WindowFrameController, "material_presented", presented,
    ))
    stack.enter_context(patch.object(appearance._WindowsAppearanceNative, "read", read))

    def configure(window: object, appearance_controller: object) -> object:
        from webview.platforms import edgechromium

        original_ready = edgechromium.EdgeChrome.on_webview_ready
        original_load = edgechromium.EdgeChrome.load_url

        def ready(self, sender, args):
            counts["pywebview_ready"] += 1
            return original_ready(self, sender, args)

        def load_url(self, url):
            counts["load_url"] += 1
            if counts["load_url"] == 1:
                data["nonclient_at_first_navigation"] = bool(
                    self.webview.CoreWebView2.Settings.IsNonClientRegionSupportEnabled
                )
            return original_load(self, url)

        stack.enter_context(patch.object(edgechromium.EdgeChrome, "on_webview_ready", ready))
        stack.enter_context(patch.object(edgechromium.EdgeChrome, "load_url", load_url))
        controller = original_configure(window, appearance_controller)

        def before_show() -> None:
            native = window.native
            data["handles_before_show"] = [
                int(native.Handle.ToInt64()),
                int(native.browser.webview.Handle.ToInt64()),
            ]
            data["frame_subclassed_before_show"] = bool(controller._subclassed)
            mark("before_show", extended=bool(controller.extended), visible=bool(native.Visible))

            def shown(_sender, _args) -> None:
                mark("form_shown", extended=bool(controller.extended))

            native.Shown += shown

        def before_load() -> None:
            counts["before_load"] += 1
            mark("before_load_after_appearance", extended=bool(controller.extended))

        loaded = threading.Event()
        window.events.before_show += before_show
        window.events.before_load += before_load
        window.events.loaded += loaded.set

        def worker() -> None:
            try:
                if not loaded.wait(30):
                    raise RuntimeError("page did not load")
                time.sleep(1.5)
                _Gate(window, controller, appearance_controller, recorder).run()
                recorder.ready()
            except BaseException as error:  # noqa: BLE001 - recorded as failure
                recorder.failure("gate", error)

        threading.Thread(target=worker, name="frame-gate", daemon=True).start()
        return controller

    stack.enter_context(patch.object(host, "_configure_window_frame", configure))


def main() -> int:
    from contextlib import ExitStack

    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", required=True, type=Path)
    parser.add_argument("--mutex", required=True)
    parser.add_argument("--title", required=True)
    parser.add_argument("--evidence-dir", required=True, type=Path)
    arguments = parser.parse_args()
    recorder = _Recorder(EvidencePaths(arguments.evidence_dir.resolve()))
    try:
        import importlib.metadata

        import namisync
        from namisync.interfaces.web import frame, host
        from namisync.interfaces.web.host import DesktopInstanceIdentity
        from namisync.interfaces.web.paths import AppPaths

        recorder.data["runtime"] = {
            "executable": str(Path(sys.executable).resolve()),
            "namisync_file": str(Path(namisync.__file__).resolve()),
            "frame_file": str(Path(frame.__file__).resolve()),
            "pywebview": importlib.metadata.version("pywebview"),
        }
        with ExitStack() as stack:
            _install_observers(stack, recorder)
            exit_code = host.run_desktop(
                AppPaths.from_root(arguments.data_dir),
                # A development instance, so the page shows its badge (M2-B4).
                DesktopInstanceIdentity(arguments.mutex, arguments.title, development=True),
                startup_error=recorder.startup_error,
            )
        if not recorder.settled:
            recorder.failure("child", RuntimeError("host returned before frame evidence"))
        recorder.finish(exit_code, host_returned=True)
        return exit_code
    except BaseException as error:
        recorder.failure("child", error)
        recorder.finish(1, host_returned=False)
        raise


if __name__ == "__main__":
    raise SystemExit(main())
