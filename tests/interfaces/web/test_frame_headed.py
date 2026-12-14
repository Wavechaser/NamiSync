"""Real installed-wheel headed evidence for the M2-B1 extended frame."""

from __future__ import annotations

import ast
import json
from pathlib import Path
from uuid import uuid4

import pytest

from _headed_evidence import EvidencePaths, EvidenceReader, require_host_final
from _headed_native import (
    clean_child_environment,
    close_window,
    require_absolute_local_test_root,
    scenario_deadline,
    start_headed_process,
    terminate_process_tree,
    wait_for_initial_evidence,
    wait_for_process,
    wait_for_window,
)
from tests.conftest import HeadedInstalledWheel


_CHILD = Path(__file__).with_name("_frame_gate_child.py")
_HTCLIENT = 1
_HTCAPTION = 2
_FORBIDDEN_INPUT = ("SendInput", "mouse_event", "keybd_event", "SetCursorPos")


def test_frame_gate_child_sends_no_native_input() -> None:
    tree = ast.parse(_CHILD.read_text(encoding="utf-8"))
    names = {
        node.attr if isinstance(node, ast.Attribute) else node.id
        for node in ast.walk(tree)
        if isinstance(node, (ast.Attribute, ast.Name))
    }
    assert names.isdisjoint(_FORBIDDEN_INPUT)


@pytest.fixture(scope="module")
def frame_gate_result(
    headed_installed_wheel: HeadedInstalledWheel,
    tmp_path_factory: pytest.TempPathFactory,
) -> dict[str, object]:
    root = require_absolute_local_test_root(tmp_path_factory.mktemp("frame-gate"))
    return _run_frame_gate(headed_installed_wheel, root)


def _run_frame_gate(installed: HeadedInstalledWheel, root: Path) -> dict[str, object]:
    deadline = scenario_deadline(180.0)
    data_root = require_absolute_local_test_root(root / "data")
    evidence_root = require_absolute_local_test_root(root / "evidence")
    evidence_root.mkdir()
    reader = EvidenceReader(EvidencePaths(evidence_root))
    token = uuid4().hex
    title = f"NamiSync Frame {token}"
    process = start_headed_process(
        (
            installed.python,
            _CHILD,
            "--data-dir", data_root,
            "--mutex", rf"Local\NamiSync.Frame.{token}",
            "--title", title,
            "--evidence-dir", evidence_root,
        ),
        cwd=installed.root,
        environment=clean_child_environment(),
        deadline=deadline,
    )
    try:
        window = wait_for_window(process, title, deadline=deadline)
        milestone, initial = wait_for_initial_evidence(reader, process, deadline=deadline)
        close_window(window)
        completed = wait_for_process(process, deadline=deadline)
        final = reader.read_final()
        reader.assert_consistent(require_final=milestone == "ready")
    finally:
        if process.poll() is None:
            terminate_process_tree(process, deadline=deadline)
    # Keep the receipt beside the evidence for later inspection, pass or fail.
    (root / "receipt.json").write_text(
        json.dumps({"milestone": milestone, "record": initial}, indent=1),
        encoding="utf-8",
    )
    if milestone == "failure":
        raise AssertionError(f"frame gate failed: {initial['failure']!r} (receipt {root})")
    assert final is not None
    assert require_host_final(final, exit_code=completed.returncode) is True
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert completed.stderr == ""
    result = dict(initial)
    result["receipt_root"] = str(root)
    return result


def _samples(result: dict[str, object]) -> dict[str, dict[str, object]]:
    return {sample["label"]: sample for sample in result["samples"]}


@pytest.mark.headed
def test_frame_installs_before_show_and_sets_regions_before_navigation(
    frame_gate_result: dict[str, object],
) -> None:
    result = frame_gate_result
    assert result["startup_errors"] == []
    # Point sampling is only meaningful on a foreground, unoccluded window.
    assert result["foreground"] == {"foreground": True}
    assert Path(result["runtime"]["frame_file"]).name == "frame.py"
    assert result["frame_subclassed_before_show"] is True
    assert result["nonclient_at_first_navigation"] is True
    assert result["nonclient_enabled"] is True
    # pywebview's own handler ran exactly once, through the frame's wrapper,
    # and its single navigation produced one document.
    assert result["counts"] == {
        "pywebview_ready": 1, "frame_ready": 1, "before_load": 1, "load_url": 1,
    }
    # The form and WebView2 control keep their native windows throughout.
    assert result["handles_before_show"] == result["handles_end"]


@pytest.mark.headed
def test_the_window_first_shows_stock_and_extends_when_mica_lands(
    frame_gate_result: dict[str, object],
) -> None:
    # Appearance lands its first material in pywebview's before_load, after
    # the form is shown, so the frame shows stock until Mica is presented.
    events = [entry["event"] for entry in frame_gate_result["timeline"]]
    assert events[:2] == ["before_show", "form_shown"]
    timeline = {entry["event"]: entry for entry in frame_gate_result["timeline"]}
    assert timeline["before_show"]["extended"] is False
    assert timeline["before_show"]["visible"] is False
    assert timeline["form_shown"]["extended"] is False
    first_material = next(
        entry for entry in frame_gate_result["timeline"] if entry["event"] == "material"
    )
    assert first_material == {**first_material, "material": "mica", "extended": True}
    assert first_material["ms"] > timeline["form_shown"]["ms"]
    assert timeline["before_load_after_appearance"]["extended"] is True
    assert frame_gate_result["materials"][0] == ["mica", True]


_EXTENDED_LABELS = (
    "restored", "resized", "maximized", "maximized_state", "restored_after_cycles",
    "mica_again", "mica_maximized_again", "mica_restored_final", "minimum_selector",
)
_MAXIMIZED_LABELS = {"maximized", "maximized_state", "mica_maximized_again"}
_MINIMUM_INK = 8


def _require_foreground(sample: dict[str, object]) -> None:
    # Screen reads and point routing are meaningless once another window took
    # the foreground; that is an environment failure, not a frame verdict.
    assert sample["foreground"] is True, (
        f"{sample['label']}: the gate window lost the foreground; keep the desktop "
        "idle while headed tests run"
    )


@pytest.mark.headed
@pytest.mark.parametrize("label", _EXTENDED_LABELS)
def test_caption_buttons_band_and_page_regions_route_to_the_right_owner(
    frame_gate_result: dict[str, object],
    label: str,
) -> None:
    sample = _samples(frame_gate_result)[label]
    _require_foreground(sample)
    geometry = sample["geometry"]
    assert sample["extended"] is True
    assert geometry is not None
    assert sample["maximized"] is (label in _MAXIMIZED_LABELS)
    assert geometry["maximized"] is sample["maximized"]
    # DWM draws all three buttons over Mica in the hole (the A7 control
    # captures of the opaque path score 0 here).
    assert all(count >= _MINIMUM_INK for count, _dominant in sample["ink"]), sample["ink"]

    # EV-0043's matrix: four inside corners and the center of each button.
    buttons = [point for point in sample["points"] if point["kind"] == "button"]
    assert len(buttons) == 15
    title = sample["title_buttons"]
    assert title["invisible"] == [False, False, False]
    window = sample["window"]
    for point in buttons:
        # Restored, the top resize band keeps priority over the buttons'
        # top rows, as on the stock frame.
        if point["point"][1] - window[1] < geometry["top_band"]:
            assert point["code"] in (12, 13, 14), point
        else:
            assert point["code"] == point["expected"], point
        assert point["receiver_is_form"] is True, point

    # The hole and the hit answers come from one snapshot that matches the
    # title-bar buttons Windows reports now.
    for (code, rect), native_rect, expected in zip(
        geometry["buttons"], title["rects"], (8, 9, 20)
    ):
        assert code == expected
        relative = [
            native_rect[0] - window[0], native_rect[1] - window[1],
            native_rect[2] - window[0], native_rect[3] - window[1],
        ]
        assert all(abs(a - b) <= 1 for a, b in zip(rect, relative)), (rect, relative)
    region = sample["region"]
    assert region["kind"] in (2, 3)  # SIMPLEREGION or COMPLEXREGION
    assert region["holes_outside"] and all(region["holes_outside"])
    assert region["body_inside"] is True

    band = [point for point in sample["points"] if point["kind"] == "band"]
    if sample["maximized"]:
        assert band == []
        assert geometry["top_band"] == 0
        assert sample["webview"] == sample["work_area"]
        assert geometry["form_padding_top"] == geometry["top_padding"] > 0
    else:
        assert [point["name"] for point in band] == ["band_left", "band_middle", "band_right"]
        for point in band:
            assert point["code"] == point["expected"], point
            assert point["receiver_is_form"] is True, point
        assert geometry["form_padding_top"] == 0
        assert sample["webview"][1] == window[1]

    page = {point["name"]: point for point in sample["page_points"]}
    for name in ("header_drag", "header_left"):
        assert page[name]["receiver_root_is_form"] is True
        assert page[name]["widget_code"] == _HTCAPTION, page[name]
    assert page["body"]["receiver_root_is_form"] is True
    assert page["body"]["widget_code"] == _HTCLIENT, page["body"]


@pytest.mark.headed
def test_restored_size_survives_maximize_and_minimize_cycles(
    frame_gate_result: dict[str, object],
) -> None:
    initial = frame_gate_result["initial_outer"]
    scale = frame_gate_result["dpi_scale"]
    # The 1280 x 800 logical window keeps its outer size on the new frame.
    assert initial == [int(1280 * scale), int(800 * scale)]
    assert frame_gate_result["restored_outer_after_resize"] == initial
    cycles = frame_gate_result["cycles"]
    assert [cycle["driver"] for cycle in cycles] == ["syscommand"] * 3 + ["window_state"] * 3 + ["minimize"]
    for cycle in cycles:
        assert cycle["maximized"] is True, cycle
        assert cycle["restored_outer"] == initial, cycle
    # A frame switch made while maximized restores the same outer size.
    assert frame_gate_result["switch_cycles"] == [
        {"direction": "to_stock", "restored_outer": initial},
        {"direction": "to_mica", "restored_outer": initial},
    ]


@pytest.mark.headed
@pytest.mark.parametrize("label", ("stock_restored", "stock_maximized", "stock_minimum_selector"))
def test_an_opaque_landing_returns_the_stock_caption_with_drawn_buttons(
    frame_gate_result: dict[str, object],
    label: str,
) -> None:
    sample = {item["label"]: item for item in frame_gate_result["stock_samples"]}[label]
    _require_foreground(sample)
    assert sample["materials"][-1] == ["opaque", False]
    assert sample["maximized"] is (label == "stock_maximized")
    assert sample["extended"] is False
    assert sample["geometry"] is None
    assert sample["form_padding_top"] == 0
    # No window region remains on the WebView2 control (GetWindowRgn ERROR).
    assert sample["region_kind"] == 0
    # Windows answers its own caption and buttons, and the client starts
    # below the caption.
    assert sample["caption_code"] == _HTCAPTION
    # Each button's right part answers its own code; the stock procedure's
    # classic button geometry is narrower than DWM's (as at 28c302a4).
    codes = sample["button_codes"]
    assert [right for _center, right in codes] == [8, 9, 20], codes
    assert all(center in (_HTCAPTION, 8, 9, 20) for center, _right in codes), codes
    assert sample["title_buttons"]["invisible"] == [False, False, False]
    assert sample["webview"][1] >= sample["title_bar"][3]
    assert all(count >= _MINIMUM_INK for count, _dominant in sample["ink"]), sample["ink"]


@pytest.mark.headed
def test_caption_buttons_sit_inside_the_page_reserve_and_clear_of_controls(
    frame_gate_result: dict[str, object],
) -> None:
    for label in _EXTENDED_LABELS:
        sample = _samples(frame_gate_result)[label]
        dom = sample["dom"]
        webview = sample["webview"]
        scale = sample["dpi"] / 96
        assert dom["app_region"] == "drag"
        assert dom["device_pixel_ratio"] == pytest.approx(scale)
        reserve_left = webview[2] - dom["reserve"] * scale
        strip_bottom = webview[1] + dom["strip"] * scale
        assert dom["header"]["top"] == 0
        assert dom["header"]["bottom"] >= dom["strip"]
        for rect in sample["title_buttons"]["rects"]:
            assert rect[0] >= reserve_left, (label, rect, reserve_left)
            assert rect[3] <= strip_bottom, (label, rect, strip_bottom)
        # Nothing interactive in the top resize band or under the buttons.
        assert dom["interactive_in_caption"] == [], label


@pytest.mark.headed
def test_the_development_badge_is_plain_caption_text_after_the_title_on_both_frames(
    frame_gate_result: dict[str, object],
) -> None:
    # M2-B4: the child runs a development instance, so the host marks the page
    # and the badge shows after the title, inside the strip and clear of the
    # reserve, as text that still drags the window and takes no focus. At the
    # minimum width the selector follows it on the same line.
    stock = {item["label"]: item for item in frame_gate_result["stock_samples"]}
    samples = [_samples(frame_gate_result)[label] for label in _EXTENDED_LABELS]
    doms = [(sample["label"], sample["dom"]) for sample in samples]
    doms.append(("stock_minimum_selector", stock["stock_minimum_selector"]["dom"]))
    for label, dom in doms:
        badge = dom["badge"]
        assert badge is not None, label
        assert badge["instance"] == "development", label
        assert badge["label"] == "Development", label
        assert "apps_20_regular.svg" in badge["mask"], (label, badge["mask"])
        assert badge["display"] != "none", label
        assert badge["tabindex"] is None, label
        assert badge["app_region"] != "no-drag", label
        rect = badge["rect"]
        assert rect["right"] > rect["left"] and rect["bottom"] > rect["top"], (label, rect)
        assert rect["top"] >= 6, (label, rect)
        assert rect["bottom"] <= dom["strip"], (label, rect, dom["strip"])
        assert rect["left"] >= badge["title_right"], (label, rect)
        assert rect["right"] <= dom["viewport"]["width"] - dom["reserve"], (label, rect)
        assert dom["interactive_in_caption"] == [], label
        if dom["selector"]["visible"]:
            assert rect["right"] <= dom["selector"]["rect"]["left"], (label, rect)
    for sample in samples:
        points = {point["name"]: point for point in sample["page_points"]}
        assert points["badge_drag"]["widget_code"] == _HTCAPTION, sample["label"]


@pytest.mark.headed
def test_the_title_selector_fits_the_strip_at_the_minimum_width_on_both_frames(
    frame_gate_result: dict[str, object],
) -> None:
    # M2-B4: the shown task function selector sits after the title inside the
    # 48 px strip, below the 6 px band and clear of the caption-button reserve,
    # at the host's 1024 x 640 logical minimum.
    scale = frame_gate_result["dpi_scale"]
    assert frame_gate_result["minimum_outer"] == [int(1024 * scale), int(640 * scale)]
    stock = {item["label"]: item for item in frame_gate_result["stock_samples"]}
    for sample in (_samples(frame_gate_result)["minimum_selector"], stock["stock_minimum_selector"]):
        dom = sample["dom"]
        selector = dom["selector"]
        label = sample["label"]
        assert selector["visible"] is True, label
        assert selector["options"] == 2, label
        assert selector["app_region"] == ["no-drag", "no-drag"], label
        assert dom["viewport"]["width"] <= 1024, label
        rect = selector["rect"]
        assert rect["top"] >= 6, (label, rect)
        assert rect["bottom"] <= dom["strip"], (label, rect, dom["strip"])
        assert rect["right"] <= dom["viewport"]["width"] - dom["reserve"], (label, rect)
        # Title, selector and status still fit one strip-high line.
        assert dom["header"]["bottom"] == pytest.approx(dom["strip"], abs=1), (label, dom["header"])
        assert dom["interactive_in_caption"] == [], label
        # The title stays put when the status line or the selector appears
        # (user review, 2026-12-14).
        tops = dom["title_tops"]
        assert tops["with_status"] == pytest.approx(tops["bare"], abs=0.5), (label, tops)
        assert tops["with_selector"] == pytest.approx(tops["bare"], abs=0.5), (label, tops)
        # The longest status text wraps inside its own box: the strip keeps its
        # height, the title stays put and the selector stays below the band
        # (M2-B4 checkpoint review).
        long_status = dom["long_status"]
        assert long_status["length"] > 100, (label, long_status)
        assert long_status["title_top"] == pytest.approx(tops["bare"], abs=0.5), (label, long_status)
        assert long_status["header_bottom"] == pytest.approx(dom["strip"], abs=1), (label, long_status)
        assert long_status["selector_top"] >= 6, (label, long_status)
