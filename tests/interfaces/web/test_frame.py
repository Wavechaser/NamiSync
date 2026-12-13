"""Extended native caption: geometry, installation and window procedure."""

from __future__ import annotations

import ast
import logging
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from namisync.interfaces.web import frame
from namisync.interfaces.web.frame import (
    HTCLIENT,
    HTCLOSE,
    HTMAXBUTTON,
    HTMINBUTTON,
    HTTOP,
    HTTOPLEFT,
    HTTOPRIGHT,
    FrameObservation,
    WindowFrameController,
    frame_geometry,
    maximized_top_padding,
)

_WM_SIZE = 0x0005
_WM_WINDOWPOSCHANGED = 0x0047
_WM_NCDESTROY = 0x0082
_WM_NCCALCSIZE = 0x0083
_WM_NCHITTEST = 0x0084
_WM_NCMOUSEMOVE = 0x00A0
_WM_NCMOUSELEAVE = 0x02A2
_WM_NCLBUTTONDOWN = 0x00A1
_FRAME_HWND = 0x100
_WEBVIEW_HWND = 0x200


def _scale(dip: float, dpi: int) -> int:
    return int(dip * dpi / 96 + 0.5)


def _observation(dpi: int, *, maximized: bool) -> FrameObservation:
    """A window placed like the reference machine's, scaled to ``dpi``."""

    border = _scale(7, dpi)
    width, height = _scale(1280, dpi), _scale(800, dpi)
    if maximized:
        frame_metric = _scale(7, dpi)
        window = (-frame_metric, -frame_metric, 3840 + frame_metric, 2076 + frame_metric)
        webview = (0, 0, 3840, 2076)
        top = 0
        right = 3840
        padding = frame_metric
    else:
        window = (200, 100, 200 + width, 100 + height)
        webview = (200 + border, 100, 200 + width - border, 100 + height - border)
        top = 101
        right = 200 + width - border
        padding = 0
    button = _scale(46, dpi)
    button_height = _scale(29, dpi)
    buttons = tuple(
        (right - (3 - index) * button, top, right - (2 - index) * button, top + button_height)
        for index in range(3)
    )
    return FrameObservation(
        dpi=dpi,
        maximized=maximized,
        top_padding=padding,
        window=window,
        webview=webview,
        title_buttons=buttons,
        caption_bounds=(
            right - window[0] - 3 * button - 14,
            0,
            right - window[0],
            button_height,
        ),
    )


@pytest.mark.parametrize("dpi", (96, 144, 168, 192))
def test_restored_geometry_carves_the_band_and_buttons_from_one_snapshot(dpi: int) -> None:
    observation = _observation(dpi, maximized=False)
    geometry = frame_geometry(observation)

    band = _scale(6, dpi)
    corner = _scale(16, dpi)
    assert geometry.maximized is False
    assert geometry.top_band == band
    assert geometry.corner == corner
    assert geometry.button_source == "titlebar"
    left, top = observation.window[:2]
    assert [code for code, _rect in geometry.buttons] == [HTMINBUTTON, HTMAXBUTTON, HTCLOSE]
    expected = [
        (x1 - left, y1 - top, x2 - left, y2 - top)
        for x1, y1, x2, y2 in observation.title_buttons
    ]
    assert [rect for _code, rect in geometry.buttons] == expected

    origin_x, origin_y = geometry.webview_origin
    assert origin_y == 0
    holes = geometry.holes()
    assert holes[0] == (0, 0, geometry.webview_size[0], band)
    assert list(holes[1:]) == [
        (x1 - origin_x, y1 - origin_y, min(geometry.webview_size[0], x2 - origin_x), y2 - origin_y)
        for x1, y1, x2, y2 in expected
    ]

    # Every hole answers a non-client code; the hit test agrees with the hole.
    width = geometry.window_size[0]
    assert geometry.hit_test(1, 0, None) == HTTOPLEFT
    assert geometry.hit_test(width // 2, band - 1, None) == HTTOP
    assert geometry.hit_test(width - 1, 0, None) == HTTOPRIGHT
    assert geometry.hit_test(width // 2, band, None) is None
    for (code, (x1, y1, x2, y2)), hole in zip(geometry.buttons, holes[1:]):
        for x, y in ((x1, max(y1, band)), (x2 - 1, y2 - 1), ((x1 + x2) // 2, (y1 + y2) // 2)):
            assert geometry.hit_test(x, y, None) == code
            hole_x, hole_y = x - origin_x, y - origin_y
            assert hole[0] <= hole_x < hole[2] or x - origin_x >= geometry.webview_size[0]
            assert hole[1] <= hole_y < hole[3]
        assert geometry.hit_test(x1 - 1, (y1 + y2) // 2, None) in (None, HTMINBUTTON, HTMAXBUTTON)
        assert geometry.hit_test((x1 + x2) // 2, y2, None) is None


@pytest.mark.parametrize("dpi", (96, 144, 168, 192))
def test_maximized_geometry_has_no_band_and_offsets_the_webview(dpi: int) -> None:
    observation = _observation(dpi, maximized=True)
    geometry = frame_geometry(observation)

    assert geometry.top_band == 0
    assert geometry.top_padding == observation.top_padding
    assert geometry.webview_origin == (observation.top_padding, observation.top_padding)
    holes = geometry.holes()
    assert len(holes) == 3
    assert all(hole[1] == 0 for hole in holes)
    assert holes[-1][2] == geometry.webview_size[0]
    close = geometry.buttons[-1][1]
    # The rightmost screen pixel is the close button (EV-0043).
    assert geometry.hit_test(close[2] - 1, close[1], None) == HTCLOSE
    assert geometry.hit_test(geometry.window_size[0] // 2, geometry.webview_origin[1], None) is None


def test_dwm_button_answers_are_honored_only_inside_the_snapshot_buttons() -> None:
    geometry = frame_geometry(_observation(168, maximized=False))
    code, (x1, y1, x2, y2) = geometry.buttons[1]
    assert code == HTMAXBUTTON
    inside = ((x1 + x2) // 2, (y1 + y2) // 2)
    assert geometry.hit_test(*inside, HTCLOSE) == HTCLOSE
    assert geometry.hit_test(*inside, 2) == HTMAXBUTTON
    # The top band wins over DWM's caption-button answer there.
    assert geometry.hit_test(inside[0], 0, HTCLOSE) == HTTOP
    assert geometry.hit_test(10, geometry.top_band + 40, HTCLOSE) is None


@pytest.mark.parametrize("collapsed", (((0, 0, 0, 0),) * 3, None, "one-pixel"))
@pytest.mark.parametrize("maximized", (False, True))
def test_collapsed_title_bar_buttons_fall_back_to_dwm_bounds(collapsed, maximized: bool) -> None:
    observation = _observation(168, maximized=maximized)
    if collapsed == "one-pixel":
        collapsed = tuple((x1, y1, x2, y1 + 1) for x1, y1, x2, _y2 in observation.title_buttons)
    geometry = frame_geometry(replace(observation, title_buttons=collapsed))

    assert geometry.button_source == "caption_bounds"
    bounds = observation.caption_bounds
    width = _scale(46, 168)
    shift = observation.top_padding if maximized else 0
    assert [rect for _code, rect in geometry.buttons] == [
        (bounds[2] - (3 - index) * width, bounds[1] + shift, bounds[2] - (2 - index) * width, bounds[3] + shift)
        for index in range(3)
    ]


def test_no_button_source_leaves_only_the_band() -> None:
    observation = replace(
        _observation(96, maximized=False), title_buttons=None, caption_bounds=None,
    )
    geometry = frame_geometry(observation)
    assert geometry.buttons == ()
    assert geometry.button_source == "none"
    assert len(geometry.holes()) == 1


def test_maximized_padding_is_the_frame_metric_only_while_maximized() -> None:
    assert maximized_top_padding(True, 12) == 12
    assert maximized_top_padding(False, 12) == 0


class _Hook:
    def __init__(self) -> None:
        self.handlers: list[object] = []

    def __iadd__(self, handler):
        self.handlers.append(handler)
        return self

    def __isub__(self, handler):
        self.handlers.remove(handler)
        return self


class _Settings:
    def __init__(self, order: list[object], *, fail: bool = False) -> None:
        self._order = order
        self._fail = fail
        self._value = False

    @property
    def IsNonClientRegionSupportEnabled(self) -> bool:  # noqa: N802
        return self._value

    @IsNonClientRegionSupportEnabled.setter
    def IsNonClientRegionSupportEnabled(self, value: bool) -> None:  # noqa: N802
        if self._fail:
            raise NotImplementedError("runtime predates non-client regions")
        self._order.append(("nonclient", value))
        self._value = value


class _Control:
    def __init__(self) -> None:
        self.CoreWebView2 = None
        self.CoreWebView2InitializationCompleted = _Hook()
        self.Handle = _WEBVIEW_HWND


class _Browser:
    def __init__(self, order: list[object]) -> None:
        self.order = order
        self.webview = _Control()
        self.ready_calls = 0

    def on_webview_ready(self, sender, args) -> None:
        self.ready_calls += 1
        self.order.append(("original_ready", sender.CoreWebView2.Settings.IsNonClientRegionSupportEnabled))


class _Form:
    def __init__(self, order: list[object]) -> None:
        self.InvokeRequired = False
        self.Handle = _FRAME_HWND
        self.browser = _Browser(order)
        self.padding = 0


class _Native:
    def __init__(self, order: list[object]) -> None:
        self.order = order
        self.procedure = None
        self.guard_error: Exception | None = None
        self.subclass_error: Exception | None = None
        self.maximized = False
        self.minimized = False
        self.observation = _observation(168, maximized=False)
        self.dwm_answer: int | None = None
        self.calc_tops: dict[int, int] = {}
        self.restored_cleared = 0
        self.regions: list[tuple[int, tuple[int, int], tuple]] = []
        self.observe_error: Exception | None = None

    def window_handle(self, control: object) -> int:
        return int(control.Handle)

    def resolve(self) -> None:
        self.order.append("resolve")

    def restored_bounds_guard(self, form: object):
        if self.guard_error is not None:
            raise self.guard_error

        def clear() -> None:
            self.restored_cleared += 1

        return clear

    def subclass(self, hwnd: int, procedure) -> None:
        if self.subclass_error is not None:
            raise self.subclass_error
        self.order.append(("subclass", hwnd))
        self.procedure = procedure

    def unsubclass(self, hwnd: int) -> None:
        self.order.append(("unsubclass", hwnd))

    def default_procedure(self, hwnd, message, wparam, lparam) -> int:
        self.order.append(("default", message))
        if message == _WM_NCCALCSIZE:
            self.calc_tops[lparam] += 31
        if message == _WM_NCHITTEST:
            return HTCLIENT
        return 0

    def dwm_procedure(self, hwnd, message, wparam, lparam):
        self.order.append(("dwm", message))
        return self.dwm_answer

    def frame_changed(self, hwnd: int) -> None:
        self.order.append(("frame_changed", hwnd))

    def calc_size_top(self, lparam: int) -> int:
        return self.calc_tops[lparam]

    def set_calc_size_top(self, lparam: int, top: int) -> None:
        self.calc_tops[lparam] = top

    def is_minimized(self, hwnd: int) -> bool:
        return self.minimized

    def is_maximized(self, hwnd: int) -> bool:
        return self.maximized

    def frame_metric(self, hwnd: int) -> int:
        return 12

    def window_origin(self, hwnd: int):
        return self.observation.window[:2]

    def observe(self, hwnd, webview_hwnd, *, maximized, top_padding):
        if self.observe_error is not None:
            raise self.observe_error
        return replace(self.observation, maximized=maximized, top_padding=top_padding)

    def apply_region(self, webview_hwnd, size, holes) -> None:
        self.regions.append((webview_hwnd, size, holes))

    def clear_region(self, webview_hwnd: int) -> None:
        self.order.append(("clear_region", webview_hwnd))

    def top_padding(self, form) -> int:
        return form.padding

    def set_top_padding(self, form, value: int) -> None:
        self.order.append(("padding", value))
        form.padding = value


def _controller(**native_changes):
    order: list[object] = []
    form = _Form(order)
    window = SimpleNamespace(native=form, events=SimpleNamespace(before_show=_Hook()))
    native = _Native(order)
    for name, value in native_changes.items():
        setattr(native, name, value)
    controller = frame.configure_window_frame(window, native=native)
    return controller, window, form, native, order


def _complete_initialization(form: _Form, *, success: bool = True, fail_setting: bool = False):
    control = form.browser.webview
    control.CoreWebView2 = SimpleNamespace(
        Settings=_Settings(form.browser.order, fail=fail_setting),
    )
    args = SimpleNamespace(IsSuccess=success)
    for handler in tuple(control.CoreWebView2InitializationCompleted.handlers):
        handler(control, args)


def _show(window) -> None:
    for handler in tuple(window.events.before_show.handlers):
        handler()


def test_install_swaps_the_ready_handler_and_shows_the_stock_frame(caplog) -> None:
    controller, window, form, native, order = _controller()
    assert window.events.before_show.handlers == [controller._before_show]
    original = form.browser.on_webview_ready
    hook = form.browser.webview.CoreWebView2InitializationCompleted
    hook.handlers.append(original)

    _show(window)

    assert hook.handlers == [controller._initialization_completed]
    assert ("subclass", _FRAME_HWND) in order
    # Nothing has landed yet: the window shows with the stock caption.
    assert ("frame_changed", _FRAME_HWND) not in order
    assert controller.extended is False

    _complete_initialization(form)
    assert form.browser.ready_calls == 1
    assert order.index(("nonclient", True)) < order.index(("original_ready", True))
    assert controller.extended is False
    assert ("frame_changed", _FRAME_HWND) not in order

    with caplog.at_level(logging.INFO, logger="namisync"):
        controller.material_presented("mica")
    assert controller.extended is True
    assert controller.geometry is not None
    assert "frame.mode mode=extended" in caplog.text


@pytest.mark.parametrize(
    "fault",
    ("thread", "initialized", "handler", "restore-field"),
)
def test_preflight_failure_installs_nothing(fault: str, caplog) -> None:
    controller, window, form, native, order = _controller()
    hook = form.browser.webview.CoreWebView2InitializationCompleted
    original = form.browser.on_webview_ready
    hook.handlers.append(original)
    if fault == "thread":
        form.InvokeRequired = True
    elif fault == "initialized":
        form.browser.webview.CoreWebView2 = object()
    elif fault == "handler":
        form.browser.on_webview_ready = None
    else:
        native.guard_error = RuntimeError("field is missing")

    with caplog.at_level(logging.WARNING, logger="namisync"):
        _show(window)

    assert hook.handlers == [original]
    assert native.procedure is None
    assert "frame.mode mode=stock reason=preflight" in caplog.text
    form.InvokeRequired = False
    controller.material_presented("mica")
    assert controller.extended is False
    assert not any(
        isinstance(item, tuple) and item[0] in {"subclass", "frame_changed", "padding"}
        for item in order
    )


def test_subclass_failure_hands_the_event_back_to_pywebview(caplog) -> None:
    controller, window, form, native, order = _controller(
        subclass_error=OSError("subclass refused"),
    )
    hook = form.browser.webview.CoreWebView2InitializationCompleted
    original = form.browser.on_webview_ready
    hook.handlers.append(original)

    with caplog.at_level(logging.WARNING, logger="namisync"):
        _show(window)

    assert hook.handlers == [original]
    assert "frame.mode mode=stock reason=install" in caplog.text
    _complete_initialization(form)
    controller.material_presented("mica")
    assert form.browser.ready_calls == 1
    assert ("nonclient", True) not in order
    assert ("frame_changed", _FRAME_HWND) not in order
    assert controller.extended is False


@pytest.mark.parametrize("failure", ("setting", "initialization"))
def test_setting_write_failure_keeps_the_stock_frame_for_the_session(
    failure: str, caplog,
) -> None:
    controller, window, form, native, order = _controller()
    form.browser.webview.CoreWebView2InitializationCompleted.handlers.append(
        form.browser.on_webview_ready
    )
    _show(window)
    order.clear()

    with caplog.at_level(logging.WARNING, logger="namisync"):
        _complete_initialization(
            form,
            success=failure != "initialization",
            fail_setting=failure == "setting",
        )

    assert form.browser.ready_calls == 1
    assert order[:4] == [
        ("unsubclass", _FRAME_HWND),
        ("clear_region", _WEBVIEW_HWND),
        ("padding", 0),
        ("frame_changed", _FRAME_HWND),
    ]
    assert "frame.mode mode=stock reason=nonclient" in caplog.text
    assert controller.geometry is None
    # Mica cannot bring the frame back, and the procedure stays inert.
    order.clear()
    controller.material_presented("mica")
    assert controller.extended is False
    assert order == []
    native.calc_tops[7] = 0
    native.procedure(_FRAME_HWND, _WM_NCCALCSIZE, 1, 7)
    assert native.calc_tops[7] == 31
    assert native.procedure(_FRAME_HWND, _WM_NCHITTEST, 0, 0) == HTCLIENT
    assert ("dwm", _WM_NCHITTEST) not in order


def _installed(material: str | None = "mica"):
    controller, window, form, native, order = _controller()
    form.browser.webview.CoreWebView2InitializationCompleted.handlers.append(
        form.browser.on_webview_ready
    )
    _show(window)
    _complete_initialization(form)
    controller.material_presented(material)
    order.clear()
    return controller, form, native, order


@pytest.mark.parametrize("material", ("mica", "opaque", "degraded", None))
def test_frame_mode_follows_the_presented_material(material) -> None:
    controller, form, native, order = _installed(None)
    assert controller.extended is False
    assert order == []

    controller.material_presented(material)

    assert controller.extended is (material == "mica")
    if material == "mica":
        assert order[0] == ("frame_changed", _FRAME_HWND)
        assert len(native.regions) == 1
    else:
        assert order == []
    # A repeated identical notification changes nothing.
    order.clear()
    regions = len(native.regions)
    controller.material_presented(material)
    assert order == []
    assert len(native.regions) == regions


@pytest.mark.parametrize("material", ("opaque", "degraded", None))
def test_leaving_mica_returns_the_stock_caption_and_mica_restores_it(material, caplog) -> None:
    controller, form, native, order = _installed()
    native.procedure(_FRAME_HWND, _WM_SIZE, 0, 0)
    first = native.regions[-1]
    order.clear()

    with caplog.at_level(logging.INFO, logger="namisync"):
        controller.material_presented(material)

    assert controller.extended is False
    assert controller.geometry is None
    assert order[:3] == [
        ("clear_region", _WEBVIEW_HWND),
        ("padding", 0),
        ("frame_changed", _FRAME_HWND),
    ]
    assert "frame.mode mode=stock reason=material" in caplog.text
    # No stale snapshot answers, and the client keeps the stock caption.
    order.clear()
    left, top = native.observation.window[:2]
    assert native.procedure(_FRAME_HWND, _WM_NCHITTEST, 0, _point(left + 500, top + 2)) == HTCLIENT
    assert order == [("default", _WM_NCHITTEST)]
    native.calc_tops[3] = 0
    native.procedure(_FRAME_HWND, _WM_NCCALCSIZE, 1, 3)
    assert native.calc_tops[3] == 31
    order.clear()
    native.procedure(_FRAME_HWND, _WM_SIZE, 2, 0)
    assert native.restored_cleared == 0
    assert order == [("default", _WM_SIZE)]

    controller.material_presented("mica")
    assert controller.extended is True
    assert native.regions[-1] == first
    assert controller.geometry is not None


@pytest.mark.parametrize("state", ("maximized", "minimized"))
def test_a_switch_outside_the_normal_state_clears_winforms_restore_size(state: str) -> None:
    controller, form, native, order = _installed()
    regions = len(native.regions)
    setattr(native, state, True)
    if state == "maximized":
        native.observation = _observation(168, maximized=True)

    controller.material_presented("opaque")
    assert native.restored_cleared == 1
    controller.material_presented("mica")
    assert native.restored_cleared == 2
    if state == "maximized":
        assert form.padding == 12
        assert controller.geometry.maximized is True
    else:
        # A minimized window takes its snapshot when it is restored.
        assert controller.geometry is None
        assert len(native.regions) == regions

    setattr(native, state, False)
    native.observation = _observation(168, maximized=False)
    native.procedure(_FRAME_HWND, _WM_SIZE, 0, 0)
    assert form.padding == 0
    assert controller.geometry.maximized is False


def test_a_normal_window_switch_keeps_winforms_restore_size() -> None:
    controller, form, native, order = _installed()
    controller.material_presented("opaque")
    controller.material_presented("mica")
    assert native.restored_cleared == 0


def test_a_failed_switch_keeps_the_stock_frame_for_the_session(caplog) -> None:
    controller, form, native, order = _installed(None)
    native.observe_error = RuntimeError("observation failed")

    with caplog.at_level(logging.WARNING, logger="namisync"):
        controller.material_presented("mica")

    assert controller.extended is False
    assert "frame.mode mode=stock reason=switch" in caplog.text
    assert ("unsubclass", _FRAME_HWND) in order
    native.observe_error = None
    controller.material_presented("opaque")
    controller.material_presented("mica")
    assert controller.extended is False


def test_an_off_thread_notification_is_ignored(caplog) -> None:
    controller, form, native, order = _installed(None)
    form.InvokeRequired = True

    with caplog.at_level(logging.ERROR, logger="namisync"):
        controller.material_presented("mica")

    assert controller.extended is False
    assert order == []
    assert "frame.material_thread_invalid" in caplog.text


def test_one_region_apply_per_changed_snapshot() -> None:
    controller, form, native, order = _installed()

    native.procedure(_FRAME_HWND, _WM_SIZE, 0, 0)
    native.procedure(_FRAME_HWND, _WM_WINDOWPOSCHANGED, 0, 0)
    native.procedure(_FRAME_HWND, _WM_SIZE, 0, 0)
    assert len(native.regions) == 1
    assert native.regions[0][2] == controller.geometry.holes()

    native.observation = replace(
        native.observation,
        window=(300, 100, 300 + 2240, 1500),
        webview=(312, 100, 300 + 2228, 1488),
        title_buttons=tuple(
            (x1 + 100, y1, x2 + 100, y2) for x1, y1, x2, y2 in native.observation.title_buttons
        ),
    )
    native.procedure(_FRAME_HWND, _WM_WINDOWPOSCHANGED, 0, 0)
    assert len(native.regions) == 1  # a move keeps the window-relative snapshot

    native.observation = replace(
        native.observation, window=(300, 100, 300 + 2000, 1500), webview=(312, 100, 300 + 1988, 1488),
    )
    native.procedure(_FRAME_HWND, _WM_SIZE, 0, 0)
    assert len(native.regions) == 2
    assert native.regions[-1][1] == (1976, 1388)


def test_maximize_sets_padding_clears_restore_state_and_minimize_skips() -> None:
    controller, form, native, order = _installed()

    native.maximized = True
    native.observation = _observation(168, maximized=True)
    native.procedure(_FRAME_HWND, _WM_SIZE, 2, 0)
    assert native.restored_cleared == 1
    assert form.padding == 12
    assert controller.geometry.maximized is True
    assert controller.geometry.top_band == 0
    assert order.index(("default", _WM_SIZE)) < order.index(("padding", 12))

    native.minimized = True
    regions = len(native.regions)
    native.procedure(_FRAME_HWND, _WM_SIZE, 1, 0)
    native.procedure(_FRAME_HWND, _WM_WINDOWPOSCHANGED, 0, 0)
    assert len(native.regions) == regions
    assert form.padding == 12
    assert native.restored_cleared == 2

    native.minimized = False
    native.maximized = False
    native.observation = _observation(168, maximized=False)
    native.procedure(_FRAME_HWND, _WM_SIZE, 0, 0)
    assert form.padding == 0
    assert native.restored_cleared == 2


@pytest.mark.parametrize("maximized", (False, True))
def test_nccalcsize_keeps_the_client_top_at_the_window_top(maximized: bool) -> None:
    controller, form, native, order = _installed()
    native.maximized = maximized
    native.calc_tops[9] = -12 if maximized else 100

    native.procedure(_FRAME_HWND, _WM_NCCALCSIZE, 1, 9)

    assert native.calc_tops[9] == (-12 if maximized else 100)
    native.calc_tops[9] = 100
    native.procedure(_FRAME_HWND, _WM_NCCALCSIZE, 0, 9)
    assert native.calc_tops[9] == 131


def _point(x: int, y: int) -> int:
    return ((y & 0xFFFF) << 16) | (x & 0xFFFF)


def test_hit_test_asks_dwm_first_and_answers_from_the_snapshot() -> None:
    controller, form, native, order = _installed()
    native.procedure(_FRAME_HWND, _WM_SIZE, 0, 0)
    geometry = controller.geometry
    left, top = native.observation.window[:2]
    code, (x1, y1, x2, y2) = geometry.buttons[1]
    order.clear()

    answer = native.procedure(_FRAME_HWND, _WM_NCHITTEST, 0, _point(left + (x1 + x2) // 2, top + y2 - 2))
    assert answer == HTMAXBUTTON
    assert order[0] == ("dwm", _WM_NCHITTEST)
    assert native.procedure(_FRAME_HWND, _WM_NCHITTEST, 0, _point(left + 500, top + 2)) == HTTOP
    assert native.procedure(_FRAME_HWND, _WM_NCHITTEST, 0, _point(left + 500, top + 300)) == HTCLIENT
    assert order[-1] == ("default", _WM_NCHITTEST)
    # Negative screen coordinates (monitors left of the primary) stay signed.
    native.observation = replace(
        native.observation,
        window=(-2000, -50, 240, 1350),
        webview=(-1988, -50, 228, 1338),
        title_buttons=tuple(
            (a - 2200, b - 150, c - 2200, d - 150) for a, b, c, d in native.observation.title_buttons
        ),
    )
    native.procedure(_FRAME_HWND, _WM_SIZE, 0, 0)
    assert native.procedure(_FRAME_HWND, _WM_NCHITTEST, 0, _point(-1500, -48)) == HTTOP


def test_hover_messages_go_to_dwm_first_but_presses_keep_the_default_path() -> None:
    controller, form, native, order = _installed()
    native.dwm_answer = 0
    assert native.procedure(_FRAME_HWND, _WM_NCMOUSEMOVE, HTMAXBUTTON, 0) == 0
    assert native.procedure(_FRAME_HWND, _WM_NCMOUSELEAVE, 0, 0) == 0
    assert order == [("dwm", _WM_NCMOUSEMOVE), ("dwm", _WM_NCMOUSELEAVE)]
    order.clear()
    native.dwm_answer = None
    native.procedure(_FRAME_HWND, _WM_NCMOUSEMOVE, HTMAXBUTTON, 0)
    assert order == [("dwm", _WM_NCMOUSEMOVE), ("default", _WM_NCMOUSEMOVE)]
    order.clear()
    native.procedure(_FRAME_HWND, _WM_NCLBUTTONDOWN, HTMAXBUTTON, 0)
    assert order == [("default", _WM_NCLBUTTONDOWN)]


def test_a_raising_procedure_falls_through_and_logs_once(caplog) -> None:
    controller, form, native, order = _installed()
    native.observe_error = RuntimeError("observation failed")

    with caplog.at_level(logging.ERROR, logger="namisync"):
        assert native.procedure(_FRAME_HWND, _WM_SIZE, 0, 0) == 0
        assert native.procedure(_FRAME_HWND, _WM_SIZE, 0, 0) == 0

    assert order.count(("default", _WM_SIZE)) == 2
    assert caplog.text.count("frame.procedure_failed exception_type=RuntimeError") == 1

    def broken(*_args):
        raise RuntimeError("dwm failed")

    native.dwm_procedure = broken
    order.clear()
    assert native.procedure(_FRAME_HWND, _WM_NCHITTEST, 0, 0) == HTCLIENT
    assert order == [("default", _WM_NCHITTEST)]


def test_ncdestroy_removes_the_subclass() -> None:
    controller, form, native, order = _installed()
    native.procedure(_FRAME_HWND, _WM_NCDESTROY, 0, 0)
    assert order == [("unsubclass", _FRAME_HWND), ("default", _WM_NCDESTROY)]
    order.clear()
    native.procedure(_FRAME_HWND, _WM_NCDESTROY, 0, 0)
    assert order == [("default", _WM_NCDESTROY)]


def test_frame_writes_no_dwm_attribute_and_no_frame_extension() -> None:
    source = Path(frame.__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)
    names = {
        node.attr if isinstance(node, ast.Attribute) else node.id
        for node in ast.walk(tree)
        if isinstance(node, (ast.Attribute, ast.Name))
    }
    assert "DwmSetWindowAttribute" not in names
    assert "DwmExtendFrameIntoClientArea" not in names
    assert "DwmSetWindowAttribute" not in source
    assert "DwmExtendFrameIntoClientArea" not in source
    # Frame mode is logged only, never published to the page.
    assert "evaluate_js" not in names
    assert "post" not in names
