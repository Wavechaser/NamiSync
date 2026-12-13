"""M2-B1 A7 seam check: are DWM caption buttons visible in the carved hole on
the product host's opaque appearance path?  Runs the real host.run_desktop
with an isolated data root, forces the appearance read like the materials
gate, installs NCCALCSIZE (zero top inset) and the WebView2 region hole after
the page loads, then captures the caption from the SCREEN DC.

usage: a7_probe.py --mode mica|nomaterial|highcontrast --out DIR
"""
from __future__ import annotations

import argparse
import ctypes
import json
import threading
import time
import uuid
from ctypes import wintypes
from pathlib import Path
from unittest.mock import patch

user32 = ctypes.WinDLL("user32", use_last_error=True)
comctl32 = ctypes.WinDLL("comctl32")
gdi32 = ctypes.WinDLL("gdi32")
dwmapi = ctypes.WinDLL("dwmapi")
LRESULT = ctypes.c_ssize_t
SUBCLASSPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT,
                                  ctypes.c_size_t, ctypes.c_ssize_t,
                                  ctypes.c_size_t, ctypes.c_size_t)
comctl32.SetWindowSubclass.argtypes = (wintypes.HWND, SUBCLASSPROC, ctypes.c_size_t, ctypes.c_size_t)
comctl32.DefSubclassProc.argtypes = (wintypes.HWND, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t)
comctl32.DefSubclassProc.restype = LRESULT
user32.SendMessageW.argtypes = (wintypes.HWND, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t)
user32.SendMessageW.restype = LRESULT
user32.SetWindowRgn.argtypes = (wintypes.HWND, wintypes.HANDLE, wintypes.BOOL)
gdi32.CreateRectRgn.restype = wintypes.HANDLE
gdi32.CombineRgn.argtypes = (wintypes.HANDLE, wintypes.HANDLE, wintypes.HANDLE, ctypes.c_int)
gdi32.DeleteObject.argtypes = (wintypes.HANDLE,)


class NCCALCSIZE_PARAMS(ctypes.Structure):
    _fields_ = [("rgrc", wintypes.RECT * 3), ("lppos", ctypes.c_void_p)]


class TITLEBARINFOEX(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcTitleBar", wintypes.RECT),
                ("rgstate", wintypes.DWORD * 6), ("rgrect", wintypes.RECT * 6)]


def rect_of(h):
    r = wintypes.RECT()
    user32.GetWindowRect(wintypes.HWND(h), ctypes.byref(r))
    return [r.left, r.top, r.right, r.bottom]


def titlebar(h):
    t = TITLEBARINFOEX()
    t.cbSize = ctypes.sizeof(t)
    user32.SendMessageW(h, 0x033F, 0, ctypes.addressof(t))
    return [[r.left, r.top, r.right, r.bottom] for r in t.rgrect]


def titlebar_states(h):
    t = TITLEBARINFOEX()
    t.cbSize = ctypes.sizeof(t)
    user32.SendMessageW(h, 0x033F, 0, ctypes.addressof(t))
    return [hex(s) for s in t.rgstate]


def capture(path, l, t, r, b):
    from System.Drawing import Bitmap, Graphics, Size
    from System.Drawing.Imaging import ImageFormat
    bmp = Bitmap(r - l, b - t)
    g = Graphics.FromImage(bmp)
    g.CopyFromScreen(l, t, 0, 0, Size(r - l, b - t))
    g.Dispose()
    bmp.Save(str(path), ImageFormat.Png)
    pixels = {}
    for name, (x, y) in {"left_bg": (5, 20), "mid": ((r - l) // 2, 20)}.items():
        c = bmp.GetPixel(x, y)
        pixels[name] = [c.R, c.G, c.B]
    bmp.Dispose()
    return pixels


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", required=True, choices=("mica", "nomaterial", "highcontrast"))
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    report = {"mode": args.mode}
    import faulthandler
    hang = open(out / f"hang-{args.mode}.txt", "w")
    faulthandler.dump_traceback_later(50, file=hang, exit=True)

    from namisync.interfaces.web import appearance, host
    from namisync.interfaces.web.paths import AppPaths

    original_read = appearance._WindowsAppearanceNative.read

    def read(native):
        actual = original_read(native)
        if args.mode == "nomaterial":
            return appearance.replace(actual, build=appearance._MICA_MINIMUM_BUILD - 1) \
                if hasattr(appearance, "replace") else actual
        if args.mode == "highcontrast":
            return appearance.replace(actual, high_contrast=True)
        return actual

    original_configure = host._configure_window_appearance
    state = {}

    def proc(hwnd, msg, wp, lp, uid, ref):
        try:
            if msg == 0x0083 and wp:
                p = ctypes.cast(lp, ctypes.POINTER(NCCALCSIZE_PARAMS)).contents
                top = p.rgrc[0].top
                res = comctl32.DefSubclassProc(hwnd, msg, wp, lp)
                p.rgrc[0].top = top
                return res
        except Exception as e:  # noqa: BLE001
            report.setdefault("proc_errors", []).append(repr(e))
        return comctl32.DefSubclassProc(hwnd, msg, wp, lp)

    state["proc"] = SUBCLASSPROC(proc)

    def configure(window, cosmetics=None, initial_appearance=None):
        controller = original_configure(window, cosmetics, initial_appearance)
        loaded = threading.Event()
        window.events.loaded += lambda: loaded.set()

        def worker():
            from System import Action
            try:
                loaded.wait(30)
                time.sleep(1.5)
                box = {}

                def install():
                    form = window.native
                    h = int(form.Handle.ToInt64())
                    box["hwnd"] = h
                    box["subclass"] = bool(comctl32.SetWindowSubclass(h, state["proc"], 7, 0))
                    user32.SetWindowPos(h, None, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0004 | 0x0020)
                    user32.SetWindowPos(h, wintypes.HWND(-1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)
                    box["foreground_set_early"] = bool(user32.SetForegroundWindow(h))

                window.native.Invoke(Action(install))
                time.sleep(1.0)

                def carve():
                    form = window.native
                    h = box["hwnd"]
                    wv = int(form.browser.webview.Handle.ToInt64())
                    org = wintypes.POINT()
                    user32.ClientToScreen(wv, ctypes.byref(org))
                    cr = wintypes.RECT()
                    user32.GetClientRect(wv, ctypes.byref(cr))
                    rgn = gdi32.CreateRectRgn(0, 0, cr.right, cr.bottom)
                    band = int(6 * user32.GetDpiForWindow(h) / 96)
                    hole = gdi32.CreateRectRgn(0, 0, cr.right, band)
                    gdi32.CombineRgn(rgn, rgn, hole, 4)
                    gdi32.DeleteObject(hole)
                    tb = titlebar(h)
                    box["titlebar_states"] = titlebar_states(h)
                    br = wintypes.RECT()
                    box["caption_bounds_hr"] = dwmapi.DwmGetWindowAttribute(h, 5, ctypes.byref(br), 16)
                    box["caption_bounds"] = [br.left, br.top, br.right, br.bottom]
                    if not any(any(r) for r in tb):
                        wl, wt, _, _ = rect_of(h)
                        bw = 46 * user32.GetDpiForWindow(h) / 96
                        tb = [[0, 0, 0, 0]] * 6
                        for k, i in ((2, 2), (1, 3), (0, 5)):
                            x1 = int(wl + br.right - k * bw)
                            tb = tb[:i] + [[int(x1 - bw), wt + br.top, x1, wt + br.bottom]] + tb[i + 1:]
                        box["fallback_rects"] = tb
                    for i in (2, 3, 5):
                        l, t, r, b = tb[i]
                        hole = gdi32.CreateRectRgn(l - org.x, t - org.y, r - org.x, b - org.y)
                        gdi32.CombineRgn(rgn, rgn, hole, 4)
                        gdi32.DeleteObject(hole)
                    user32.SetWindowRgn(wv, rgn, True)
                    box["titlebar"] = tb
                    box["webview_origin"] = [org.x, org.y]
                    box["window"] = rect_of(h)
                    box["form_backcolor"] = str(form.BackColor)
                    box["controller_bg"] = str(form.browser.webview.DefaultBackgroundColor)
                    v = ctypes.c_int(-1)
                    dwmapi.DwmGetWindowAttribute(h, 38, ctypes.byref(v), 4)
                    box["backdrop"] = v.value
                    awareness = user32.GetAwarenessFromDpiAwarenessContext(
                        user32.GetThreadDpiAwarenessContext())
                    box["dpi_awareness"] = awareness
                    box["dpi"] = user32.GetDpiForWindow(h)
                    user32.SetWindowPos(h, wintypes.HWND(-1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)
                    box["foreground_set"] = bool(user32.SetForegroundWindow(h))

                window.native.Invoke(Action(carve))
                report.update(box)
                time.sleep(1.5)
                l, t, r, b = report["window"]
                report["pixels"] = capture(out / f"{args.mode}-caption.png", max(l, r - 700), max(t, 0), r, max(t, 0) + 120)
                report["pixels_full"] = capture(out / f"{args.mode}-top.png", l, max(t, 0), r, max(t, 0) + 160)
            except Exception as e:  # noqa: BLE001
                report["error"] = repr(e)
            finally:
                (out / f"{args.mode}.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
                user32.PostMessageW(report.get("hwnd", 0), 0x0010, 0, 0)

        threading.Thread(target=worker, daemon=True).start()
        return controller

    token = uuid.uuid4().hex[:8]
    with patch.object(appearance._WindowsAppearanceNative, "read", read), \
            patch.object(host, "_configure_window_appearance", configure):
        code = host.run_desktop(
            AppPaths.from_root(out / f"data-{args.mode}-{token}"),
            host.DesktopInstanceIdentity(rf"Local\NamiSync.B1A7.{token}", f"NamiSync A7 {args.mode} {token}"),
            startup_error=lambda m: report.setdefault("startup_errors", []).append(m),
        )
    report["exit_code"] = code
    (out / f"{args.mode}.json").write_text(json.dumps(report, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()

