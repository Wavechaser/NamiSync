"""Installed-wheel headed evidence for the GUI Break 1 component gallery."""

from __future__ import annotations

import base64
import hashlib
import inspect
import json
import math
import re
import subprocess
import sys
import threading
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from urllib.parse import urlsplit
from uuid import uuid4

import pytest

from _command_catalog import SORTED_COMMAND_NAMES
import _component_gallery_child as component_gallery_child
from _frontend_test_support import (
    ASSET_ROOT, ICON_GLYPHS, ICON_MASK_FILES, REVIEW_SURFACE_PARTS, _node_executable, shared_part_classes,
)
from _headed_evidence import EvidencePaths, EvidenceReader, require_host_final
from tests.conftest import HeadedInstalledWheel
from namisync.interfaces.web.commands import CommandPayloadError
from namisync.interfaces.web.readiness import CommandPhase, ReadinessContext
from namisync.version import VERSION
from _headed_native import (
    clean_child_environment,
    close_window,
    require_absolute_local_test_root,
    scenario_deadline,
    start_headed_process,
    terminate_process_tree,
    wait_for_accessible_text,
    wait_for_initial_evidence,
    wait_for_process,
    wait_for_window,
)


_CHILD = Path(__file__).with_name("_component_gallery_child.py")
_SCENARIO = Path(__file__).parents[2] / "assets" / "component_gallery" / "gallery.js"
_MODES = ("light", "dark", "forced", "reduced")
_ASSET_NAMES = (
    "index.html",
    "tokens.css",
    "components.css",
    "app.css",
    "file_row.js",
    "integrity.js",
    "plan.js",
    "execution_confirmation.js",
    "about.js",
    "legal_content.js",
    "inventory_review.js",
    "table_columns.js",
    "table_controller.js",
    "view_selector.js",
    "review_details.js",
    "review_toolbar.js",
    "review_status.js",
    "review_surface.js",
)
_TEST_ONLY_MARKERS = (
    b"NAMISYNC_TEST_ONLY_COMPONENT_GALLERY_5CE45567A17F4D74",
    b"NAMISYNC_TEST_ONLY_PLAN_ROWS_45C8C53D55D34893",
    b"NAMISYNC_TEST_ONLY_INTEGRITY_ROWS_7A26DB6506CC49D8",
)
_OPEN_CONTEXT = ReadinessContext(CommandPhase.OPEN, 0)
_RECENT_MOVE_PATH = "projects\\archive\\a-long-relative-destination-that-remains-available-in-the-tooltip"
_RECENT_MOVE_DISPLAY = "…\\" + _RECENT_MOVE_PATH.rsplit("\\", 1)[-1]
_RECENT_REFUSAL_MESSAGES = (
    "Execution preflight refused. The target has insufficient free space. Free space on its drive. A source item changed after review. Resolve these issues, then restart task with Plan Again.",
    "Execution commitment is invalid. Restart task with Plan Again.",
    "Execution did not start. Restart task with Plan Again.",
)


def _recall_sample() -> dict[str, object]:
    label = "Not fully available locally. Access may retrieve content through your provider."
    return {kind: {
        "before_count": 2, "after_count": 1, "requested_filter": "recall", "matching_row": True,
        "label": label, "title": label, "role": "img", "decorative_child": "true",
        "mask": 'url("/icons/cloud_16_regular.svg")', "width": 16, "height": 16, "gap": 6,
        "no_summary_counter": True,
        "cloud_note": "",
    } for kind in ("plan", "inventory")}


def _assert_recall_advisory(value: dict[str, object]) -> None:
    samples = _recall_sample()
    for kind in ("plan", "inventory"):
        expected = samples[kind]
        variable = {"mask", "width", "height", "gap"}
        assert {key: item for key, item in value[kind].items() if key not in variable} == {
            key: item for key, item in expected.items() if key not in variable
        }
        assert "cloud_16_regular.svg" in value[kind]["mask"]
        for dimension in ("width", "height", "gap"):
            assert value[kind][dimension] == pytest.approx(expected[dimension], abs=0.1)


def test_recall_gallery_report_keeps_shape_separate_from_behavior() -> None:
    sample = _recall_sample()
    assert component_gallery_child._valid_recall_advisory(sample)
    _assert_recall_advisory(sample)
    sample["plan"]["after_count"] = 2
    assert component_gallery_child._valid_recall_advisory(sample)
    with pytest.raises(AssertionError):
        _assert_recall_advisory(sample)
    sample = _recall_sample()
    sample["inventory"]["gap"] = 2
    assert component_gallery_child._valid_recall_advisory(sample)
    with pytest.raises(AssertionError):
        _assert_recall_advisory(sample)


def _review_controls_sample() -> dict[str, object]:
    # Glyph filename, width, height, primary; names/text belong to pane probes.
    value = {kind: [[f"{glyph}_{20 if index == 0 else 16}_regular.svg", 32, 32, index == 1]
                    for index, glyph in enumerate(("navigation_location_target", "location_arrow"))]
             for kind in ("plan", "inventory")}
    value["insets"] = {kind: [32, 32] for kind in ("plan", "inventory")}
    value["actions"] = {kind: {name: [32, 32] for name in
        (("pause", "resume", "cancel") if kind == "plan" else
         ("pause", "resume", "cancel", "refresh", "baseline-menu"))} for kind in ("plan", "inventory")}
    # Go and Follow at rest/hover/press: wrapper fill, backdrop and ordinary styles.
    value["states"] = [[["rgb(255, 255, 255)", "none", True] for _ in range(3)]
                       for _ in range(2)]
    return value


def _about_notices_sample() -> dict[str, object]:
    return {"focus_contained": True, "internal_wheel": True, **{
        name: {key: True for key in ("opened", "text_exact", "selectable", "internally_scrollable", "close_fixed",
                                    "background_blocked", "no_underline", "closed", "focus_restored")}
        for name in ("license", "acknowledgements")}}


def test_about_notice_report_keeps_shape_separate_from_acceptance() -> None:
    sample = _about_notices_sample()
    assert component_gallery_child._valid_about_notices(sample)
    sample["license"]["selectable"] = False
    assert component_gallery_child._valid_about_notices(sample)
    with pytest.raises(AssertionError):
        _assert_about_notices(sample)


def _assert_about_notices(value: dict[str, object]) -> None:
    assert value == _about_notices_sample()


def _assert_review_controls(value: dict[str, object]) -> None:
    samples = _review_controls_sample()
    for kind in ("plan", "inventory"):
        for control, sample in zip(value[kind], samples[kind], strict=True):
            assert control[0] == sample[0]
            assert control[1:3] == pytest.approx(sample[1:3], abs=0.1)
            assert control[3] is sample[3]
    for kind in ("plan", "inventory"):
        assert value["insets"][kind] == pytest.approx([32, 32], abs=0.1)
        for dimensions in value["actions"][kind].values():
            assert dimensions == pytest.approx([32, 32], abs=0.1)
    for states in value["states"]:
        for background, backdrop, ordinary_styles in states:
            assert _opaque_color(background)
            assert backdrop == "none"
            assert ordinary_styles


def test_review_navigation_report_keeps_shape_separate_from_behavior() -> None:
    sample = _review_controls_sample()
    assert component_gallery_child._valid_review_controls(sample)
    _assert_review_controls(sample)
    sample["states"][0][1][0] = "rgba(255, 255, 255, 0.7)"
    assert component_gallery_child._valid_review_controls(sample)
    with pytest.raises(AssertionError):
        _assert_review_controls(sample)
    sample = _review_controls_sample()
    sample["states"][1][2][2] = False
    assert component_gallery_child._valid_review_controls(sample)
    with pytest.raises(AssertionError):
        _assert_review_controls(sample)

    for key, name in (("insets", None), ("actions", "pause")):
        sample = _review_controls_sample()
        pair = sample[key]["plan"] if name is None else sample[key]["plan"][name]
        pair[0] = 12 if name is None else 40
        assert component_gallery_child._valid_review_controls(sample)
        with pytest.raises(AssertionError):
            _assert_review_controls(sample)


def _recent_ui_sample() -> dict[str, object]:
    def action(label: str, primary: bool, disabled: bool, glyph: str) -> dict[str, object]:
        return {"label": label, "text": "", "title_alignment": 0, "plan_again_hidden": True,
                "headline_color": "rgb(0, 0, 0)", "main_color": "rgb(0, 0, 0)", "card_color": "rgb(0, 0, 0)",
                "primary": primary, "disabled": disabled, "mask": f'url("/{glyph}")'}

    return {
        "refusals": [
            {"origin": origin, "codes": codes, "message": message, "title": "Execution did not start"}
            for origin, codes, message in zip(
                ("preflight", "commitment", "other"),
                (["insufficient_space", "source_drift"], [], []),
                _RECENT_REFUSAL_MESSAGES, strict=True,
            )
        ],
        "move": {
            "destination": _RECENT_MOVE_DISPLAY, "title": f"1 item moved to {_RECENT_MOVE_DISPLAY}",
            "revealed_node": f'node-{"8" * 32}', "expanded": "true", "checkable": False,
            "prior_child_visible": True, "destination_highlighted": "true",
            "revealed_destination": f'node-{"9" * 32}', "prior_action": "Move",
            "prior_metadata": "——", "prior_selection_disabled": True,
            "initial_collapsed": True, "path_in_badge": True,
            "badge_matches_action_radius": True, "path_clipped": True,
            "moved_annotation": "moved from another folder",
            "renamed_annotation": "renamed from logo.png", "rename_action": "Rename",
            "annotations_purple": True,
            "long_origin_keeps_filename": True, "long_origin_clipped": True,
            "text_alignment": 0.0, "rename_gap": 4.0,
            "states": [{"state": state, "background": background,
                        "foreground": "rgb(51, 17, 85)", "border": "rgba(0, 0, 0, 0)",
                        "focus": "rgb(0, 0, 0) 0px 0px 0px 3px" if state == "focused" else "none",
                        "outline": "none", "outline_width": "0px", "opacity": "1", "control_opacity": "1"}
                       for state, background in (("rest", "rgb(187, 136, 238)"),
                           ("hover", "rgba(187, 136, 238, 0.902)"),
                           ("pressed", "rgba(187, 136, 238, 0.8)"),
                           ("focused", "rgb(187, 136, 238)"),
                           ("disabled", "rgb(187, 136, 238)"))],
            "hierarchy": [[0, 0, None, 1, 1, 3], [1, 1, 0, None, 1, 1],
                          [2, 0, None, 3, 2, 3], [3, 1, 2, None, 1, 1], [4, 0, None, None, 3, 3]],
            "row_indexes": ["0", "1", "2", "3", "4"],
            "message": f"Gallery preview: destination {_RECENT_MOVE_PATH} revealed. No files were changed.",
        },
        "pause": [
            action("Pause execution", False, False, "pause_16_regular.svg"),
            action("Resume execution", True, False, "play_16_filled.svg"),
            action("Pause execution", False, True, "pause_16_regular.svg"),
        ],
        "cancel": [
            action("Confirm cancellation" if armed else "Cancel execution", armed, False, f'stop_16_{"filled" if armed else "regular"}.svg')
            for armed in (False, True, False, False)
        ],
        "commands_after_arm": 2, "commands": ["pause", "resume", "cancel"], "retained_panels": 5,
        "layout": [{"panel": [0, 0, 900, 480], "status": [12, 50, 880, 70], "viewport": [12, 100, 888, 470], "horizontal_scroll": "auto", "controls": [], "rows": []} for _ in range(5)],
    }


def _assert_recent_ui(value: dict[str, object], *, forced: bool = False,
                      system_colors: dict[str, str] | None = None) -> None:
    expected = _recent_ui_sample()
    for key in ("refusals", "commands_after_arm", "commands", "retained_panels"):
        assert value[key] == expected[key], key
    move = value["move"]
    variable = {"text_alignment", "rename_gap", "states"}
    assert {key: item for key, item in move.items() if key not in variable} == {
        key: item for key, item in expected["move"].items() if key not in variable
    }, "move"
    assert move["text_alignment"] == pytest.approx(0, abs=0.5)
    assert move["rename_gap"] == pytest.approx(4, abs=0.5)
    states = move["states"]
    assert [row["state"] for row in states] == ["rest", "hover", "pressed", "focused", "disabled"]
    rest, hover, pressed, focused, disabled = states
    assert all(row["opacity"] == row["control_opacity"] == "1" for row in states)
    assert focused["background"] == disabled["background"] == rest["background"]
    assert focused["foreground"] == disabled["foreground"] == rest["foreground"]
    if forced:
        assert [rest["background"], rest["foreground"]] == [system_colors["ButtonFace"], system_colors["ButtonText"]]
        assert [hover["background"], hover["foreground"]] == [system_colors["Highlight"], system_colors["HighlightText"]]
        assert [pressed["background"], pressed["foreground"]] == [system_colors["Highlight"], system_colors["HighlightText"]]
        assert focused["outline"] == "solid" and float(focused["outline_width"].removesuffix("px")) > 0
    else:
        assert _color_rgb(rest["background"]) in {(187.0, 136.0, 238.0), (51.0, 17.0, 85.0)}
        assert all(_color_rgb(row["background"]) == _color_rgb(rest["background"]) for row in states)
        assert [_color_alpha(row["background"]) for row in states] == pytest.approx([1, 0.9, 0.8, 1, 1], abs=0.003)
        assert all(row["foreground"] == rest["foreground"] for row in states)
        assert all(_color_alpha(row["border"]) == 0 for row in states)
        assert focused["focus"] != "none"
        assert _contrast(rest["foreground"], rest["background"]) >= 4.5
    for key in ("pause", "cancel"):
        for observed, sample in zip(value[key], expected[key], strict=True):
            assert observed["text"] == "" and observed["plan_again_hidden"] is True
            assert observed["headline_color"] == observed["card_color" if forced else "main_color"]
            assert observed["title_alignment"] == pytest.approx(0, abs=1)
            assert {name: observed[name] for name in ("label", "primary", "disabled")} == {
                name: sample[name] for name in ("label", "primary", "disabled")
            }
            assert sample["mask"].split("/")[-1].rstrip('")') in observed["mask"]
    for panel in value["layout"]:
        left, top, right, bottom = panel["panel"]
        assert right > left and bottom > top
        for bounds in [panel["status"], panel["viewport"], *panel["controls"]]:
            assert bounds[0] >= left - 1 and bounds[1] >= top - 1, "recent specimen clipped"
            assert bounds[2] <= right + 1 and bounds[3] <= bottom + 1, "recent specimen clipped"
        assert panel["horizontal_scroll"] == "auto"
        for bounds in panel["rows"]:
            assert bounds[1] >= panel["viewport"][1] - 1 and bounds[3] <= panel["viewport"][3] + 1, "recent row clipped vertically"


def test_component_gallery_recent_ui_report_separates_shape_from_verdict() -> None:
    sample = _recent_ui_sample()
    assert component_gallery_child._valid_recent_ui(sample)
    _assert_recent_ui(sample)
    sample["move"]["destination_highlighted"] = "false"
    assert component_gallery_child._valid_recent_ui(sample)
    with pytest.raises(AssertionError, match="move"):
        _assert_recent_ui(sample)
    sample["move"]["unknown"] = True
    assert not component_gallery_child._valid_recent_ui(sample)
    sample = _recent_ui_sample()
    sample["layout"][0]["status"][3] = 482
    assert component_gallery_child._valid_recent_ui(sample)
    with pytest.raises(AssertionError, match="recent specimen clipped"):
        _assert_recent_ui(sample)
    sample = _recent_ui_sample()
    sample["move"]["text_alignment"] = 9.0
    assert component_gallery_child._valid_recent_ui(sample)
    with pytest.raises(AssertionError):
        _assert_recent_ui(sample)


def _presets_sample() -> dict[str, object]:
    """What each Presets specimen shows: its state and status lines and rows,
    and Edit presets as [pressed, painted with the accent fill]."""
    def card(label: str, state: str = "", status: str = "", *, recover: bool = False,
             naming: bool = False, rows: list[list[str]] | None = None) -> dict[str, object]:
        pressed = label.startswith("Setup: edit mode")
        return {"label": label, "state": state, "status": status, "recover": recover,
                "naming": naming, "edit": [pressed, pressed], "rows": rows or []}

    sync_empty = "No Sync presets yet. Set folders and options, then Save as preset."
    newer = "Saved by a newer NamiSync; left untouched."
    # A Sync row's folders cell ends with its options line; an Integrity row has none.
    plain = "Deleted files to trash · No filters"
    daily = ["Daily backup", "Source: Documents | Target: Backup\\Documents | Deleted files to trash · "
             "Verify execution · Preserve creation time · 2 filters"]
    offsite = ["Offsite copy", "Source: Projects | Target: Offsite\\Projects | Additive sync · Verify execution · "
               "Replaced files to trash · Preserve creation time · Preserve ACLs · Use source casing · 64 filters"]
    return {
        "setup": [
            card("Setup: empty (Sync)", sync_empty),
            card("Setup: empty (Integrity)", "No Integrity presets yet. Set a root folder, then Save as preset."),
            card("Setup: listed availability", rows=[
                [*daily, "Online | Online", ""],
                [*offsite, "Online | Offline", "Target: This folder no longer exists."],
                ["Laptop sync", f"Source: Users\\Public\\Desktop | Target: Laptop\\Desktop | {plain}",
                 "Checking… | Checking…", ""],
                ["Shared drive", "Source: Team | Target: Shared\\Team | Deleted files to trash · 1 filter",
                 "Unavailable | Online", "Source: This volume is mounted more than once."],
                ["Old archive", f"Source: Archive | Target: Cold\\Archive | {plain}",
                 "Could not check | Could not check",
                 "Source: Availability could not be checked. Target: Availability could not be checked."],
            ]),
            card("Setup: marked name, volume root",
                 rows=[["Report⟦U+202E⟧txt.exe", "Root: (volume root)", "Online", ""]]),
            card("Setup: Save as preset refused", status="A preset with that name already exists (names "
                 "ignore case). Choose another name, or rename or delete it with Edit presets.", naming=True,
                 rows=[[*daily, "Online | Online", ""]]),
            card("Setup: damaged", "Saved presets could not be read. Recent pairs and Create still work. "
                 "Set the damaged file aside to start a new list; it is kept, not deleted.", recover=True),
            card("Setup: after recovery", sync_empty,
                 "Kept as presets.json.damaged-20261215T093000Z. The list starts empty."),
            card("Setup: newer version", newer),
            card("Setup: unavailable", "Presets could not be read. Check that presets.json, beside "
                 "settings.json, is a readable file not in use by another program, then use Refresh."),
            card("Setup: edit mode", rows=[
                [*daily, "Rename 'Daily backup' | Delete 'Daily backup'", ""],
                [*offsite, "Rename 'Offsite copy' | Delete 'Offsite copy'", ""],
            ]),
            card("Setup: edit mode, rename open", rows=[
                [*daily, "Save | Cancel", ""],
                [*offsite, "Rename 'Offsite copy' | Delete 'Offsite copy'", ""],
            ]),
            card("Setup: edit mode, delete confirmation", rows=[
                [*daily, "Rename 'Daily backup' | Delete 'Daily backup'", ""],
                ["Delete 'Offsite copy'?", offsite[1], "Delete | Cancel", ""],
            ]),
        ],
    }


def _assert_presets(value: dict[str, object]) -> None:
    expected = _presets_sample()
    for group in ("setup",):
        assert [specimen["label"] for specimen in value[group]] == [
            specimen["label"] for specimen in expected[group]
        ], group
        for observed, sample in zip(value[group], expected[group], strict=True):
            assert observed == sample, sample["label"]


def test_component_gallery_presets_report_separates_shape_from_verdict() -> None:
    sample = _presets_sample()
    assert component_gallery_child._valid_presets(sample)
    _assert_presets(sample)
    sample["setup"][2]["rows"][3][3] = ""
    assert component_gallery_child._valid_presets(sample)
    with pytest.raises(AssertionError, match="Setup: listed availability"):
        _assert_presets(sample)
    sample = _presets_sample()
    sample["setup"][11]["rows"][1][2] = "Rename 'Offsite copy' | Delete 'Offsite copy'"
    with pytest.raises(AssertionError, match="Setup: edit mode, delete confirmation"):
        _assert_presets(sample)
    sample = _presets_sample()
    sample["setup"][9]["edit"] = [True, False]
    assert component_gallery_child._valid_presets(sample)
    with pytest.raises(AssertionError, match="Setup: edit mode"):
        _assert_presets(sample)
    for broken in (
        lambda value: value["setup"].pop(),
        lambda value: value["setup"][0].update(extra=True),
        lambda value: value["setup"][2]["rows"].append(["", "", "", ""]),
        lambda value: value["setup"][2]["rows"][0].pop(),
        lambda value: value["setup"][9].update(recover="false"),
        lambda value: value["setup"][9].update(edit=[True]),
        lambda value: value.update(other=[]),
    ):
        sample = _presets_sample()
        broken(sample)
        assert not component_gallery_child._valid_presets(sample)


def test_component_gallery_presets_use_gallery_stores_only() -> None:
    script = _SCENARIO.read_text(encoding="utf-8")
    assert 'import("/presets.js")' in script
    # Every card gets its own gallery store: never the shared store, whose
    # reads and changes reach the host's presets file.
    assert re.findall(r"createPresetsCard\((.*)\);", script) == [
        "{ onApplyPreset: () => true, onApplied: () => {}, store }",
    ]
    assert not any(name in script for name in (
        "installPresetsSettings",
        "presetsStore", "createPresetsStore", "readPresets", "probePresets", "applyPreset(",
        "saveSyncPreset", "saveInventoryPreset", "renamePreset", "deletePreset", "recoverPresets",
        "read_presets", "probe_presets", "apply_preset", "save_preset", "rename_preset",
        "delete_preset", "recover_presets",
    ))
    assert "previous?.galleryDispose();" in script


_LIFECYCLE_CASES = {
    "new": ("neutral", "text"),
    "planned": ("neutral", "text"),
    "queued": ("neutral", "text"),
    "executing": ("accent", "text"),
    "verifying": ("accent", "text"),
    "completed": ("green", "text"),
    "partial": ("yellow", "text"),
    "degraded": ("yellow", "text"),
    "incomplete": ("yellow", "text"),
    "pausing": ("accent", "text"),
    "canceling": ("accent", "text"),
    "paused": ("yellow", "text"),
    "interrupted": ("yellow", "text"),
    "canceled": ("neutral", "fill"),
    "canceled_after_publish": ("yellow", "fill"),
    "canceled_after_mutation": ("yellow", "fill"),
    "refused": ("yellow", "fill"),
    "capacity": ("yellow", "fill"),
    "failed": ("red", "fill"),
    "errored": ("red", "fill"),
}
_INTENT_CASES = {
    "copy": ("blue", "text"),
    "mkdir": ("blue", "text"),
    "move": ("purple", "text"),
    "recase": ("purple", "text"),
    "update": ("yellow", "text"),
    "move_update": ("yellow", "text"),
    "trash": ("red", "text"),
    "delete": ("red", "fill"),
    "noop": ("neutral", "text"),
    "error": ("yellow", "fill"),
    "unsupported": ("yellow", "fill"),
    "blocked": ("yellow", "fill"),
}
_INTEGRITY_CASES = {
    "verified": ("green", "text"),
    "baselined": ("green", "text"),
    "unverified": ("neutral", "text"),
    "modified": ("yellow", "text"),
    "reappeared": ("yellow", "fill"),
    "unsupported": ("yellow", "fill"),
    "canceled": ("neutral", "text"),
    "missing": ("red", "fill"),
    "mismatched": ("red", "fill"),
    "error": ("red", "fill"),
}
_MAIN_HUE_RGB = {
    "blue": "rgb(51, 170, 238)",
    "green": "rgb(51, 221, 153)",
    "yellow": "rgb(255, 170, 34)",
    "red": "rgb(238, 102, 102)",
    "purple": "rgb(136, 68, 204)",
}
_PURPLE_TEXT_RGB = {
    "light": _MAIN_HUE_RGB["purple"],
    "dark": "rgb(187, 136, 238)",
}
_BADGE_BACKGROUND_RGB = {
    "light": {
        "red": "rgb(255, 170, 204)",
        "yellow": "rgb(255, 221, 68)",
    },
    "dark": {
        "red": "rgb(85, 17, 17)",
        "yellow": "rgb(85, 51, 0)",
    },
}
_BADGE_FOREGROUND_RGB = {
    "light": {
        "red": "rgb(85, 17, 17)",
        "yellow": "rgb(85, 51, 0)",
    },
    "dark": {
        "red": _MAIN_HUE_RGB["red"],
        "yellow": _MAIN_HUE_RGB["yellow"],
    },
}
_MAIN_TEXT_CONTRAST_EXCEPTIONS = {
    ("light", "blue"),
    ("light", "green"),
    ("light", "yellow"),
    ("light", "red"),
}
_THEME_CANVAS_RGB = {
    "light": "rgb(245, 245, 245)",
    "dark": "rgb(31, 31, 31)",
}
_PLAN_ROW_CASE_KEYS = {
    "plain",
    "copy",
    "copying",
    "completed",
    "completed_noop",
    "skipped",
    "capacity",
    "update",
    "move",
    "move_update",
    "recase",
    "mkdir",
    "trash",
    "delete",
    "noop",
    "error",
    "unsupported",
    "blocked",
}
_INTEGRITY_ROW_CASE_KEYS = {
    "folder",
    "verifying",
    "completed",
    *_INTEGRITY_CASES,
}
_CONTROL_KEYS = {
    "button",
    "button_primary",
    "button_clear",
    "dropdown",
    "tri_state_checkbox",
    "progress_determinate",
    "progress_indeterminate",
    "text_input",
    "toggle",
    "toggle_off",
    "chip",
    "filter_copy",
    "filter_copy_active",
    "filter_delete",
    "filter_delete_active",
    "list_row",
    "tree_row",
    "card",
    "task_card",
    "task_card_selected",
    "task_card_current",
    "dialog",
    "context_menu",
    "segmented_control",
}
_CONTROL_STATES = {"rest", "hover", "pressed", "disabled", "focused"}
_TEXT_CONTROL_KEYS = {
    "button",
    "button_primary",
    "dropdown",
    "text_input",
    "chip",
    "filter_copy",
    "filter_copy_active",
    "filter_delete",
    "filter_delete_active",
    "list_row",
    "tree_row",
    "dialog",
    "context_menu",
    "segmented_control",
}
_SELECTED_TASK_CARD_KEYS = {
    "task_card_selected",
    "task_card_current",
}
_BOUNDARY_CONTROL_KEYS = {
    "button",
    "tri_state_checkbox",
    "text_input",
    "toggle_off",
}
_OUTLINE_FREE_CONTROL_KEYS = {
    "progress_determinate",
    "progress_indeterminate",
    "chip",
    "filter_copy",
    "filter_copy_active",
    "filter_delete",
    "filter_delete_active",
    "segmented_control",
}
_FORCED_STATIC_ACCENT_CONTROL_KEYS = {
    "button_primary",
    "filter_copy_active",
    "filter_delete_active",
    "segmented_control",
    "task_card_selected",
    "task_card_current",
}
_FORCED_STATE_COLLAPSE_CONTROL_KEYS = _FORCED_STATIC_ACCENT_CONTROL_KEYS | {
    "button_clear",
    "tri_state_checkbox",
    "toggle",
}
_ACCENT_INTERACTIVE_CONTROL_KEYS = {
    "button_primary",
    "tri_state_checkbox",
    "toggle",
    "segmented_control",
}
_CONTROL_FILL_RGB = {
    "light": {
        "rest": ((255.0, 255.0, 255.0), 0xB3 / 0xFF),
        "hover": ((249.0, 249.0, 249.0), 0x80 / 0xFF),
        "pressed": ((249.0, 249.0, 249.0), 0x4D / 0xFF),
        "disabled": ((249.0, 249.0, 249.0), 0x4D / 0xFF),
        "border": "rgb(229, 229, 229)",
    },
    "dark": {
        "rest": ((255.0, 255.0, 255.0), 0x0F / 0xFF),
        "hover": ((255.0, 255.0, 255.0), 0x15 / 0xFF),
        "pressed": ((255.0, 255.0, 255.0), 0x08 / 0xFF),
        "disabled": ((255.0, 255.0, 255.0), 0x0B / 0xFF),
        "border": "rgb(53, 53, 53)",
    },
}
_BUTTON_EDGE_ALPHA = {
    "light": {"start": 0x0F / 0xFF, "end": 0x29 / 0xFF},
    "dark": {"start": 0x18 / 0xFF, "end": 0x12 / 0xFF},
}
_CHECKBOX_STRONG_STROKE = {
    "light": ((0.0, 0.0, 0.0), 0x72 / 0xFF),
    "dark": ((255.0, 255.0, 255.0), 0x8B / 0xFF),
}
_SELECTION_HIGHLIGHT = {
    "light": ((0.0, 0.0, 0.0), 0.04, 0.02),
    "dark": ((255.0, 255.0, 255.0), 0.08, 0.04),
}
_RGB = re.compile(
    r"rgba?\(\s*([0-9.]+)(?:\s*,|\s+)\s*([0-9.]+)"
    r"(?:\s*,|\s+)\s*([0-9.]+)(?:\s*(?:,|/)\s*([0-9.]+))?\s*\)"
)


@dataclass(frozen=True, slots=True)
class _GalleryEvidence:
    installed: HeadedInstalledWheel
    root: Path
    scenario: Path
    results: dict[str, dict[str, object]]
    failures: dict[str, BaseException]

    def result(self, mode: str) -> dict[str, object]:
        if mode not in _MODES:
            raise ValueError("unknown component gallery mode")
        if mode in self.failures:
            raise self.failures[mode]
        if mode not in self.results:
            try:
                self.results[mode] = _run_gallery_mode(
                    self.installed,
                    mode=mode,
                    root=require_absolute_local_test_root(self.root / mode),
                    scenario=self.scenario,
                )
            except BaseException as error:
                self.failures[mode] = error
                raise
        return self.results[mode]


@pytest.fixture(scope="session")
def component_gallery_evidence(
    headed_installed_wheel: HeadedInstalledWheel,
    tmp_path_factory: pytest.TempPathFactory,
) -> _GalleryEvidence:
    root = require_absolute_local_test_root(
        tmp_path_factory.mktemp("component-gallery")
    )
    scenario = require_absolute_local_test_root(_SCENARIO)
    return _GalleryEvidence(headed_installed_wheel, root, scenario, {}, {})


def test_component_gallery_evidence_runs_only_requested_mode_once(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    installed = HeadedInstalledWheel(
        wheel=tmp_path / "namisync.whl",
        root=tmp_path / "installed",
        python=tmp_path / "python.exe",
        scripts=tmp_path / "Scripts",
    )
    scenario = tmp_path / "gallery.js"
    calls: list[tuple[str, Path, Path]] = []
    result = {"mode": "dark"}
    failure = RuntimeError("gallery failed after creating its root")

    def run(
        observed_installed: HeadedInstalledWheel,
        *,
        mode: str,
        root: Path,
        scenario: Path,
    ) -> dict[str, object]:
        assert observed_installed is installed
        calls.append((mode, root, scenario))
        if mode == "forced":
            root.mkdir()
            raise failure
        return result

    monkeypatch.setitem(globals(), "_run_gallery_mode", run)
    evidence = _GalleryEvidence(installed, tmp_path, scenario, {}, {})

    assert calls == []
    assert evidence.result("dark") is result
    assert evidence.result("dark") is result
    assert calls == [("dark", tmp_path / "dark", scenario)]
    assert "light" not in evidence.results
    with pytest.raises(RuntimeError) as first:
        evidence.result("forced")
    with pytest.raises(RuntimeError) as second:
        evidence.result("forced")
    assert first.value is failure
    assert second.value is failure
    assert calls == [
        ("dark", tmp_path / "dark", scenario),
        ("forced", tmp_path / "forced", scenario),
    ]


def test_installed_asset_assertion_materializes_light_baseline(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    installed = HeadedInstalledWheel(
        wheel=tmp_path / "namisync.whl",
        root=tmp_path / "installed",
        python=tmp_path / "python.exe",
        scripts=tmp_path / "Scripts",
    )
    calls: list[str] = []

    def run(*_args, mode: str, **_kwargs) -> dict[str, object]:
        calls.append(mode)
        return {"installed_assets": {}}

    class WheelValidationReached(RuntimeError):
        pass

    def stop_at_wheel(*_args, **_kwargs):
        raise WheelValidationReached

    monkeypatch.setitem(globals(), "_run_gallery_mode", run)
    monkeypatch.setattr(zipfile, "ZipFile", stop_at_wheel)
    evidence = _GalleryEvidence(
        installed,
        tmp_path / "evidence",
        tmp_path / "gallery.js",
        {},
        {},
    )

    with pytest.raises(WheelValidationReached):
        _assert_installed_assets(evidence)

    assert calls == ["light"]


def test_component_gallery_scenario_injects_real_inventory_for_raw_preview(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scenario = _SCENARIO.read_text(encoding="utf-8")
    support = str(Path(__file__).resolve().parents[2])
    prior_paths = [path for path in sys.path if path != support]
    monkeypatch.setattr(sys, "path", prior_paths.copy())

    assembled = component_gallery_child._gallery_scenario(scenario)

    assert sys.path == [*prior_paths, support]
    prefix = '"use strict";\nglobalThis.__namiGalleryInventory = '
    assert assembled.startswith(prefix)
    payload, end = json.JSONDecoder().raw_decode(assembled[len(prefix):])
    remainder = assembled[len(prefix) + end:]
    recall_prefix = ";\nglobalThis.__namiGalleryRecall = "
    assert remainder.startswith(recall_prefix)
    recall, recall_end = json.JSONDecoder().raw_decode(remainder[len(recall_prefix):])
    factory = component_gallery_child._task_fixture_script(
        component_gallery_child._TASK_FIXTURE.read_text(encoding="utf-8"))
    assert "function taskFixture(" in factory and "function taskWith(" in factory
    assert remainder[len(recall_prefix) + recall_end:] == ";\n" + factory + scenario
    for kind in ("plan", "inventory"):
        assert len(recall[kind]["default"]["window"]["rows"]) == 2
        filtered = recall[kind]["filtered"]["window"]["rows"]
        assert len(filtered) == 1 and filtered[0]["recall"] is True
    rows = payload["rows"]
    for state in ("default", "filtered"):
        assert recall["inventory"][state]["summary"]["selected_file_count"] == 2
        assert all(row["selection"] == "all" for row in recall["inventory"][state]["window"]["rows"])
    assert len(rows) == payload["summary"]["visible_row_count"] == 300
    assert [row["visible_index"] for row in rows] == list(range(300))
    assert len({row["node_id"] for row in rows}) == 300
    assert len({row["row_id"] for row in rows}) == 300
    assert len(payload["window"]["rows"]) == 256
    assert payload["window"]["total"] == 300
    assert rows[0]["recorded_checksum"] == "0123456789abcdef0123456789abcdef"
    assert payload["detail"]["observed"]["mtime_ns"] == "1000000000"
    assert payload["detail"]["row"]["last_observed_at"] == "2026-12-31T23:04:59.999999+00:00"


@pytest.mark.parametrize(
    "source",
    [
        'import { x } from "./x.mjs";\nexport function taskFixture() {}\n',
        "export const taskFixture = () => ({});\n",
        "export { taskFixture };\n",
    ],
)
def test_component_gallery_task_fixture_refuses_module_syntax(source: str) -> None:
    with pytest.raises(RuntimeError, match="only exported function declarations"):
        component_gallery_child._task_fixture_script(source)


def test_component_gallery_harness_uses_packaged_page_and_test_owned_script() -> None:
    child = _CHILD.read_text(encoding="utf-8")

    assert _SCENARIO.is_relative_to(Path(__file__).parents[2] / "assets")
    assert "importlib.resources.files" in child
    assert all(f'"{name}"' in child for name in _ASSET_NAMES)
    assert "index_path=" not in child
    assert "_execute_script_checked(" in child
    assert 'stage="scenario_injection"' in child
    assert "evaluate_js" not in child
    assert "CallDevToolsProtocolMethodAsync" in child
    assert '"Emulation.setEmulatedMedia"' in child
    assert 'protocol("DOM.enable", {}, dom_enabled)' in child
    assert 'protocol("CSS.enable", {}, css_enabled)' in child
    assert 'protocol("DOM.getDocument", {"depth": 0}, document_ready)' in child
    assert "def begin_injection_on_ui()" in child
    assert "native.BeginInvoke(injection_start)" in child
    assert "component gallery injection left the UI thread" not in child


def test_component_gallery_child_preserves_production_host_and_bridge() -> None:
    child = _CHILD.read_text(encoding="utf-8")
    script = _SCENARIO.read_text(encoding="utf-8")

    assert "from _startup_test_support import headed_command_extension" in child
    assert "headed_command_extension(" in child
    assert '"test_report": _test_report_spec(' in child
    assert "arguments.mode," in child
    assert "original_configure(" in child
    assert "host.run_desktop(" in child
    assert 'patch.object(host, "_ui_state_owner", create_seeded_ui_state)' in child
    assert 'patch.object(\n                host,\n                "_opaque_window_background"' in child
    assert "ThemeMode.LIGHT" in child
    assert "ThemeMode.DARK" in child
    assert "EvidencePublisher(" in child
    assert 'parser.add_argument("--evidence-dir"' in child
    assert 'parser.add_argument("--output"' not in child
    assert "register" not in child.casefold()
    assert "extra_commands" not in child
    assert "readCosmeticSection" in script
    assert "replaceCosmeticSection" in script
    assert re.search(r"document\.documentElement\.dataset\.theme\s*=(?!=)", script) is None


def test_component_gallery_failure_evidence_is_sanitized(tmp_path: Path) -> None:
    paths = EvidencePaths(tmp_path.resolve())
    recorder = component_gallery_child._Recorder(paths, "light")

    recorder.failure("private-stage", RuntimeError("C:\\private\\sentinel"))

    failure = EvidenceReader(paths).read_failure()
    assert failure == {
        "failure": {
            "stage": "child",
            "type": "RuntimeError",
            "step": "child",
            "reason": "child_failure",
        }
    }
    assert _sanitized_failure_record(failure) == failure["failure"]
    encoded = json.dumps(failure).casefold()
    assert "private" not in encoded
    assert "sentinel" not in encoded


@pytest.mark.parametrize("step,reason,pending", [
    ("native_minimum_request", "native_minimum_pending", "minimum_window"),
    ("about_notices", "native_wheel_pending", "wheel_about-tab"),
    ("about_notices", "native_wheel_pending", "wheel_about-scroll"),
    ("about_notices", "native_wheel_pending", "wheel_about-backdrop"),
    ("about_notices", "native_wheel_pending", "wheel_about-escape"),
    ("about_notices", "native_wheel_pending", "wheel_about-enter"),
])
def test_component_gallery_measurement_diagnostic_survives_full_failure_path(
    tmp_path: Path, step: str, reason: str, pending: str,
) -> None:
    native_snapshot = {
        "pending": pending,
        "owner_scale": 1.25,
        "minimum_width": 1280,
        "minimum_height": 800,
        "outer_width": 1280,
        "outer_height": 800,
        "client_width": 1252,
        "client_height": 732,
    }
    node = _node_executable()
    if node is None:
        pytest.skip("Node.js is unavailable")
    probe = """
const fs = require("fs");
const source = fs.readFileSync(process.argv[1], "utf8");
const prefix = source.slice(0, source.indexOf("(async () => {"));
const native = JSON.parse(process.argv[2]);
const step = process.argv[3];
const reason = process.argv[4];
global.window = {addEventListener() {}};
eval(prefix + `
if (!validNativeFailureSnapshot(native)) throw new Error("native diagnostic rejected");
const site = failureSite({name:"TypeError", stack:[
  "TypeError: private sentinel",
  "    at inventory (file:///C:/private/gallery.js:1961:5)",
  "    at render (https://private.invalid/inventory.js:43:7)",
].join(String.fromCharCode(10))});
console.log(JSON.stringify([
  buildFailureEvidence("measurement", "Error", "control_styles", "control_invariant", null, site),
  buildFailureEvidence("measurement", "Error", step, reason, native, site),
]));`);
"""
    completed = subprocess.run(
        [
            node, "-e", probe, str(_SCENARIO),
            json.dumps(native_snapshot), step, reason,
        ],
        check=True,
        timeout=10,
        capture_output=True,
        text=True,
    )
    non_native_failure, native_failure = json.loads(
        completed.stdout
    )
    assert non_native_failure["site"] == {
        "exception": "TypeError", "lines": [1960, 42],
    }
    assert "private" not in json.dumps(non_native_failure).casefold()
    assert not component_gallery_child._valid_failure_site({
        "exception": [], "lines": [],
    })
    assert not component_gallery_child._valid_failure_site({
        "exception": "Error", "lines": [True],
    })

    paths = EvidencePaths((tmp_path / "native").resolve())
    paths.root.mkdir()
    recorder = component_gallery_child._Recorder(paths, "light")
    spec = component_gallery_child._test_report_spec(
        recorder,
        lambda _targets: None,
        "light",
        read_native_diagnostic=lambda: dict(native_snapshot),
    )
    private_text = "C:\\private\\sentinel"
    with pytest.raises(CommandPayloadError, match="report is invalid"):
        spec.invoke(
            {
                "phase": "failure",
                "failure": {**non_native_failure, "detail": private_text},
            },
            context=_OPEN_CONTEXT,
        )
    with pytest.raises(CommandPayloadError, match="report is invalid"):
        spec.invoke(
            {
                "phase": "failure",
                "failure": {
                    **non_native_failure,
                    "site": {"exception": "TypeError", "lines": [42], "path": private_text},
                },
            },
            context=_OPEN_CONTEXT,
        )
    with pytest.raises(CommandPayloadError, match="report is invalid"):
        spec.invoke(
            {
                "phase": "failure",
                "failure": {**non_native_failure, "native": native_snapshot},
            },
            context=_OPEN_CONTEXT,
        )
    with pytest.raises(CommandPayloadError, match="report is invalid"):
        spec.invoke(
            {
                "phase": "failure",
                "failure": {
                    name: value
                    for name, value in native_failure.items()
                    if name != "native"
                },
            },
            context=_OPEN_CONTEXT,
        )

    assert spec.invoke(
        {"phase": "diagnostic_status"}, context=_OPEN_CONTEXT
    ) == native_snapshot
    payload = {"phase": "failure", "failure": native_failure}
    assert spec.invoke(payload, context=_OPEN_CONTEXT) == {"accepted": True}
    failure = EvidenceReader(paths).read_failure()
    assert failure == {"failure": payload["failure"]}
    assert _sanitized_failure_record(failure) == payload["failure"]
    encoded = json.dumps(failure).casefold()
    assert "private" not in encoded
    assert "sentinel" not in encoded

    non_native_paths = EvidencePaths((tmp_path / "non-native").resolve())
    non_native_paths.root.mkdir()
    non_native_spec = component_gallery_child._test_report_spec(
        component_gallery_child._Recorder(non_native_paths, "light"),
        lambda _targets: None,
        "light",
    )
    assert non_native_spec.invoke(
        {"phase": "failure", "failure": non_native_failure},
        context=_OPEN_CONTEXT,
    ) == {"accepted": True}
    non_native_evidence = EvidenceReader(non_native_paths).read_failure()
    assert non_native_evidence == {"failure": non_native_failure}
    assert _sanitized_failure_record(non_native_evidence) == non_native_failure



def test_component_gallery_write_retains_a_post_ready_failure(
    tmp_path: Path,
) -> None:
    paths = EvidencePaths(tmp_path.resolve())
    recorder = component_gallery_child._Recorder(paths, "light")
    recorder.set("report", {"phase": "complete"})
    recorder.write()

    recorder.set(
        "native_script_failure",
        {"stage": "C:\\private\\late", "type": "ScriptExecutionError"},
    )
    recorder.write()
    recorder.set("pseudo_state_failed", "discarded second failure")
    recorder.write()
    recorder.finish(0, host_returned=True)

    reader = EvidenceReader(paths)
    assert reader.read_ready() is not None
    final = reader.read_final()
    assert final == {
        "host_returned": True,
        "exit_code": 0,
        "post_ready_failure": {
            "stage": "page_setup",
            "type": "ScriptExecutionError",
            "step": "not_started",
            "reason": "stage_failure",
        },
    }
    assert "private" not in json.dumps(final).casefold()
    reader.assert_consistent(require_final=True)


def test_component_gallery_a1_keyboard_starts_on_native_ui_thread(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    system = ModuleType("System")
    setattr(system, "Action", lambda callback: callback)
    monkeypatch.setitem(sys.modules, "System", system)

    class Native:
        def __init__(self) -> None:
            self.on_ui = False
            self.queued: list[Callable[[], None]] = []

        def BeginInvoke(self, callback: Callable[[], None]) -> None:
            self.queued.append(callback)

    class Task:
        def GetAwaiter(self) -> Task:
            return self

        def OnCompleted(self, _callback: Callable[[], None]) -> None:
            pass

    class Core:
        def __init__(self, native: Native) -> None:
            self.native = native
            self.methods: list[str] = []

        def CallDevToolsProtocolMethodAsync(
            self, method: str, _parameters: str,
        ) -> Task:
            assert self.native.on_ui
            self.methods.append(method)
            return Task()

    class Recorder:
        def __init__(self) -> None:
            self.failures: list[object] = []

        def set(self, name: str, value: object) -> None:
            if name == "native_script_failure":
                self.failures.append(value)

        def write(self) -> None:
            pass

    native = Native()
    core = Core(native)
    recorder = Recorder()
    retained: list[object] = []
    component_gallery_child._schedule_a1_keyboard_capture(
        native, core, tmp_path / "a1.png", recorder, retained,
    )
    assert core.methods == []
    assert len(native.queued) == 1
    assert native.queued[0] in retained
    native.on_ui = True
    native.queued.pop()()
    assert core.methods == ["Runtime.evaluate"]
    assert recorder.failures == []


@pytest.mark.parametrize("step,method", [
    ("a1_keyboard_focus", "Runtime.evaluate"),
    ("a1_keyboard_capture-context", "Runtime.evaluate"),
])
def test_component_gallery_a1_native_failure_keeps_measurement_location(
    tmp_path: Path, step: str, method: str,
) -> None:
    paths = EvidencePaths(tmp_path.resolve())
    recorder = component_gallery_child._Recorder(paths, "light")
    recorder.set("native_script_failure", {
        "stage": "a1_keyboard", "type": "RuntimeError",
        "step": step, "method": method,
    })
    recorder.write()
    assert EvidenceReader(paths).read_failure() == {"failure": {
        "stage": "measurement", "type": "RuntimeError",
        "step": "native_minimum_keyboard", "reason": "stage_failure",
    }}


def test_component_gallery_media_modes_are_exact_and_scenario_bounded() -> None:
    source = inspect.getsource(component_gallery_child)

    assert set(component_gallery_child._MEDIA_FEATURES) == set(_MODES)
    assert dict(component_gallery_child._MEDIA_FEATURES["light"])[
        "prefers-color-scheme"
    ] == "light"
    assert dict(component_gallery_child._MEDIA_FEATURES["dark"])[
        "prefers-color-scheme"
    ] == "dark"
    assert dict(component_gallery_child._MEDIA_FEATURES["forced"])[
        "forced-colors"
    ] == "active"
    assert dict(component_gallery_child._MEDIA_FEATURES["forced"])[
        "prefers-color-scheme"
    ] == "dark"
    assert dict(component_gallery_child._MEDIA_FEATURES["reduced"])[
        "prefers-reduced-motion"
    ] == "reduce"
    assert "--data-dir" in source
    assert "--evidence-dir" in source
    assert "--scenario" in source


@pytest.mark.parametrize(
    ("mode", "theme"),
    [
        ("light", "light"),
        ("dark", "dark"),
        ("forced", "dark"),
        ("reduced", "light"),
    ],
)
def test_component_gallery_seeds_real_cosmetic_owner_before_launch(
    tmp_path: Path,
    mode: str,
    theme: str,
) -> None:
    captured: dict[str, object] = {}

    class Recorder:
        def set(self, name: str, value: object) -> None:
            captured[name] = value

    path = tmp_path / mode / "ui-state.json"
    owner = component_gallery_child._seeded_ui_state_owner(
        path,
        mode,
        Recorder(),  # type: ignore[arg-type]
    )
    try:
        snapshot = owner.read_section("appearance", 1)
        assert snapshot.revision == 1
        assert snapshot.value.theme.value == theme
    finally:
        owner.close()

    assert captured["seeded_cosmetic"] == {
        "section": "appearance",
        "value_version": 1,
        "revision": 1,
        "dirty": True,
        "value": {"theme": theme},
        "disposition": "applied",
    }
    assert json.loads(path.read_text(encoding="utf-8")) == {
        "schema_version": 1,
        "sections": {
            "appearance": {
                "value_version": 1,
                "value": {"theme": theme},
            }
        },
    }


def test_component_gallery_seed_accepts_a_persisted_same_mode_relaunch(
    tmp_path: Path,
) -> None:
    captured: dict[str, object] = {}

    class Recorder:
        def set(self, name: str, value: object) -> None:
            captured[name] = value

    path = tmp_path / "light" / "ui-state.json"
    first = component_gallery_child._seeded_ui_state_owner(
        path,
        "light",
        Recorder(),  # type: ignore[arg-type]
    )
    first.close()

    second = component_gallery_child._seeded_ui_state_owner(
        path,
        "light",
        Recorder(),  # type: ignore[arg-type]
    )
    try:
        snapshot = second.read_section("appearance", 1)
        assert snapshot.revision == 0
        assert snapshot.dirty is False
        assert snapshot.value.theme.value == "light"
    finally:
        second.close()

    assert captured["seeded_cosmetic"] == {
        "section": "appearance",
        "value_version": 1,
        "revision": 0,
        "dirty": False,
        "value": {"theme": "light"},
        "disposition": "noop",
    }


def test_component_gallery_preview_wheel_is_bounded(tmp_path: Path) -> None:
    scheduled: list[str] = []
    status = component_gallery_child._MinimumWindowStatus()
    status.publish(
        owner_scale=1.0, minimum_width=1024, minimum_height=640,
        outer_width=1280, outer_height=800, client_width=1260, client_height=760,
    )

    def schedule(target: str) -> None:
        status.set_pending(f"wheel_{target}")
        assert status.read_diagnostic()["pending"] == f"wheel_{target}"
        scheduled.append(target)

    spec = component_gallery_child._test_report_spec(
        component_gallery_child._Recorder(EvidencePaths(tmp_path.resolve()), "light"),
        lambda _targets: None, "light", schedule,
    )
    for payload in (
        {"phase": "preview_wheel", "target": "body"},
        {"phase": "preview_wheel", "target": []},
        {"phase": "preview_wheel", "target": "content", "deltaY": 999},
    ):
        with pytest.raises(CommandPayloadError):
            spec.invoke(payload, context=_OPEN_CONTEXT)
    assert scheduled == []
    targets = ("content", "backdrop", "about-tab", "about-scroll", "about-backdrop", "about-escape", "about-enter")
    for target in targets:
        payload = {"phase": "preview_wheel", "target": target}
        assert spec.invoke(payload, context=_OPEN_CONTEXT) == {"accepted": True}
        with pytest.raises(CommandPayloadError):
            spec.invoke(payload, context=_OPEN_CONTEXT)
    assert scheduled == list(targets)


def test_component_gallery_minimum_window_requires_completed_native_observation(
    tmp_path: Path,
) -> None:
    scheduled: list[bool] = []
    status: dict[str, object] = {"complete": False}
    spec = component_gallery_child._test_report_spec(
        component_gallery_child._Recorder(
            EvidencePaths(tmp_path.resolve()), "light"
        ),
        lambda _targets: None,
        "light",
        schedule_minimum_window=lambda: scheduled.append(True),
        read_minimum_window=lambda: dict(status),
    )

    with pytest.raises(CommandPayloadError, match="status is invalid"):
        spec.invoke({"phase": "minimum_window_status"}, context=_OPEN_CONTEXT)
    assert spec.invoke(
        {"phase": "minimum_window"}, context=_OPEN_CONTEXT
    ) == {"accepted": True}
    assert scheduled == [True]
    assert spec.invoke(
        {"phase": "minimum_window_status"}, context=_OPEN_CONTEXT
    ) == {"complete": False}

    status.update(
        {
            "complete": True,
            "owner_scale": 1.75,
            "minimum_width": 1792,
            "minimum_height": 1120,
            "outer_width": 1792,
            "outer_height": 1120,
            "client_width": 1769,
            "client_height": 1057,
        }
    )
    assert spec.invoke(
        {"phase": "minimum_window_status"}, context=_OPEN_CONTEXT
    ) == status
    with pytest.raises(CommandPayloadError, match="request is invalid"):
        spec.invoke({"phase": "minimum_window"}, context=_OPEN_CONTEXT)

    assert component_gallery_child._native_minimum_matches_owner_scale(
        1792, 1120, 1.75
    )
    assert not component_gallery_child._native_minimum_matches_owner_scale(
        1024, 640, 1.75
    )


def test_component_gallery_minimum_status_never_exposes_partial_snapshot() -> None:
    owner = component_gallery_child._MinimumWindowStatus()
    pending = {"complete": False}
    completed = {
        "complete": True,
        "owner_scale": 1.75,
        "minimum_width": 1792,
        "minimum_height": 1120,
        "outer_width": 1792,
        "outer_height": 1120,
        "client_width": 1769,
        "client_height": 1057,
    }
    wrong_minimum = {
        **completed,
        "minimum_width": 1024,
        "minimum_height": 640,
    }
    assert owner.read() == pending

    observed: list[dict[str, object]] = []
    stop = threading.Event()

    def read_until_stopped() -> None:
        while not stop.is_set():
            observed.append(owner.read())

    reader = threading.Thread(target=read_until_stopped)
    reader.start()
    try:
        for snapshot in (completed, wrong_minimum) * 100:
            owner.publish(**{
                name: value
                for name, value in snapshot.items()
                if name != "complete"
            })
            assert owner.read() == snapshot
    finally:
        stop.set()
        reader.join()

    assert observed
    assert all(snapshot in (pending, completed, wrong_minimum) for snapshot in observed)


@pytest.mark.parametrize("configured_minimum", ["owner", "logical"])
def test_component_gallery_minimum_window_callback_uses_native_owner(
    configured_minimum: str,
) -> None:
    class Dimensions:
        def __init__(self, width: int, height: int) -> None:
            self.Width = width
            self.Height = height

    class Native:
        def __init__(self, minimum: Dimensions) -> None:
            self._scale = 1.0
            self.MinimumSize = minimum
            self.Width = 1280
            self.Height = 800
            self.ClientSize = Dimensions(1260, 760)
            self.queued: list[Callable[[], None]] = []
            self.assignments: list[Dimensions] = []

        @property
        def Size(self) -> Dimensions:
            return Dimensions(self.Width, self.Height)

        @Size.setter
        def Size(self, value: Dimensions) -> None:
            self.assignments.append(value)
            self.Width = value.Width
            self.Height = value.Height
            self.ClientSize = Dimensions(1348, 820)

        def BeginInvoke(self, callback: Callable[[], None]) -> None:
            self.queued.append(callback)

    class Wrapper:
        def __init__(self, native: Native) -> None:
            self.native = native

        @property
        def _scale(self) -> float:
            raise AssertionError("wrapper does not own native scale")

    class Recorder:
        def __init__(self) -> None:
            self.values: dict[str, object] = {}

        def set(self, name: str, value: object) -> None:
            self.values[name] = value

    scale = 1.3337
    owner_minimum = Dimensions(int(1024 * scale), int(640 * scale))
    minimum = (
        owner_minimum
        if configured_minimum == "owner"
        else Dimensions(1024, 640)
    )
    native = Native(minimum)
    wrapper = Wrapper(native)
    retained: list[object] = []
    scheduler: dict[str, object] = {}
    status = component_gallery_child._MinimumWindowStatus()
    recorder = Recorder()
    component_gallery_child._install_minimum_window_scheduler(
        window=wrapper,
        native=native,
        action=lambda callback: callback,
        retained_delegates=retained,
        scheduler=scheduler,
        status=status,
        recorder=recorder,
    )
    assert status.read_diagnostic() == {
        "pending": "none",
        "owner_scale": 1.0,
        "minimum_width": minimum.Width,
        "minimum_height": minimum.Height,
        "outer_width": 1280,
        "outer_height": 800,
        "client_width": 1260,
        "client_height": 760,
    }
    status.set_pending("pseudo_states")
    assert status.read_diagnostic()["pending"] == "pseudo_states"
    for target in ("content", "backdrop", "about-tab", "about-scroll", "about-backdrop", "about-escape", "about-enter"):
        status.set_pending(f"wheel_{target}")
        assert status.read_diagnostic()["pending"] == f"wheel_{target}"

    schedule = scheduler["value"]
    assert callable(schedule)
    schedule()
    assert len(native.queued) == 1
    assert status.read() == {"complete": False}
    assert status.read_diagnostic()["pending"] == "minimum_window"
    native._scale = scale
    native.queued.pop(0)()

    if configured_minimum == "logical":
        assert native.assignments == []
        assert native.queued == []
        assert status.read() == {
            "complete": True,
            "owner_scale": scale,
            "minimum_width": 1024,
            "minimum_height": 640,
            "outer_width": 1280,
            "outer_height": 800,
            "client_width": 1260,
            "client_height": 760,
        }
        assert recorder.values == {}
        assert status.read_diagnostic() == {
            "pending": "none",
            **{
                name: value
                for name, value in status.read().items()
                if name != "complete"
            },
        }
        return

    assert native.assignments == [owner_minimum]
    assert len(native.queued) == 1
    assert status.read() == {"complete": False}
    native.queued.pop(0)()
    assert status.read() == {
        "complete": True,
        "owner_scale": scale,
        "minimum_width": int(1024 * scale),
        "minimum_height": int(640 * scale),
        "outer_width": int(1024 * scale),
        "outer_height": int(640 * scale),
        "client_width": 1348,
        "client_height": 820,
    }
    assert status.read_diagnostic() == {
        "pending": "none",
        **{
            name: value
            for name, value in status.read().items()
            if name != "complete"
        },
    }
    assert recorder.values["native_window_request"] == {
        "minimum": True,
        "logical_width": 1024,
        "logical_height": 640,
        "owner_scale": scale,
        "minimum_width": int(1024 * scale),
        "minimum_height": int(640 * scale),
    }


def test_component_gallery_minimum_window_js_rejects_wrong_coordinates() -> None:
    node = _node_executable()
    if node is None:
        pytest.skip("Node.js is unavailable")
    script = _SCENARIO.read_text(encoding="utf-8")
    functions = []
    for name in ("validMinimumWindowStatus", "minimumWindowSettled"):
        match = re.search(
            rf"function {name}\([^)]*\) \{{.*?\n\}}",
            script,
            re.DOTALL,
        )
        assert match is not None
        functions.append(match.group(0))
    complete = {
        "complete": True,
        "owner_scale": 1.75,
        "minimum_width": 1792,
        "minimum_height": 1120,
        "outer_width": 1792,
        "outer_height": 1120,
        "client_width": 1769,
        "client_height": 1057,
    }
    cases = [
        [complete, 1011, 604, True],
        [{**complete, "outer_width": 1800}, 1011, 604, False],
        [{**complete, "client_width": 1790}, 1011, 604, False],
        [{"complete": False}, 1011, 604, False],
    ]
    probe = "\n".join(functions) + (
        "\nconst cases = " + json.dumps(cases) + ";"
        "\nfor (const [value, width, height, expected] of cases) {"
        " if (minimumWindowSettled(value, width, height) !== expected)"
        " process.exit(1); }"
    )
    completed = subprocess.run(
        (node, "--input-type=module", "--eval", probe),
        check=False,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr


def test_component_gallery_report_parser_is_exact_and_nested(
    tmp_path: Path,
) -> None:
    def semantic(
        key: str,
        cases: dict[str, tuple[str, str]],
    ) -> dict[str, object]:
        hue, form = cases[key]
        filled = form == "fill"
        foreground = "rgb(255, 255, 255)" if filled else "rgb(0, 0, 0)"
        background = "rgb(0, 0, 0)" if filled else "rgba(0, 0, 0, 0)"
        return {
            "key": key,
            "text": key,
            "hue": hue,
            "form": form,
            "rendered_form": form,
            "icon": "info",
            "shape": "circle",
            "cue": "Visible cue",
            "visible_text": key,
            "shape_content": '"!"',
            "shape_color": "rgb(0, 0, 0)",
            "shape_display": "inline-grid",
            "shape_visibility": "visible",
            "shape_opacity": "1",
            "shape_width": 16.0,
            "shape_height": 16.0,
            "height": 18.0,
            "foreground": foreground,
            "background": background,
            "indicator": foreground,
            "border_width": "0px",
            "border_style": "none",
            "alias_foreground": foreground,
            "alias_background": background,
            "alias_indicator": foreground,
            "aliases_consumed": True,
            "large_text": False,
            "icon_color": "rgb(0, 0, 0)",
            "mask_image": 'url("http://127.0.0.1/icons/info_20_regular.svg")',
        }

    controls = [
        {
            "control": control,
            "state": state,
            "label": f"{control} {state}",
            "foreground": "rgb(0, 0, 0)",
            "background": "rgb(255, 255, 255)",
            "background_image": "none",
            "fill_background": "rgb(255, 255, 255)",
            "border": "rgb(0, 0, 0)",
            "border_width": "1px",
            "border_style": "solid",
            "border_block_start": "rgb(0, 0, 0)",
            "border_block_end": "rgb(0, 0, 0)",
            "border_block_start_width": "1px",
            "border_block_end_width": "1px",
            "root_border": "rgb(0, 0, 0)",
            "root_border_width": "1px",
            "root_border_style": "solid",
            "root_background": "rgb(255, 255, 255)",
            "boundary": "rgb(0, 0, 0)",
            "outline_width": "1px",
            "outline_color": "rgb(0, 0, 0)",
            "outline_style": "solid",
            "box_shadow": "rgb(0, 0, 0) 0px 0px 0px 2px",
            "surrounding": "rgb(255, 255, 255)",
            "visual_filter": "none",
            "opacity": "1",
            "transform": "none",
            "transition_duration": "0.1s",
            "animation_duration": "0s",
            "animation_name": "none",
            "control_width": "40px",
            "control_height": "20px",
            "thumb_background": "rgb(0, 0, 0)",
            "thumb_width": "12px",
            "thumb_height": "12px",
            "thumb_inset_block_start": "9px",
            "thumb_inset_inline_start": "3px",
            "thumb_transform": "matrix(1, 0, 0, 1, 0, -6)",
            "thumb_center_block": "10",
            "thumb_edge_start": "4",
            "thumb_edge_end": "24",
        }
        for control in component_gallery_child._CONTROL_KEYS
        for state in component_gallery_child._CONTROL_STATES
    ]
    for control in controls:
        if control["control"] == "text_input":
            control["background_image"] = (
                "linear-gradient(rgb(0, 0, 0), rgb(0, 0, 0)), "
                "linear-gradient(rgba(0, 0, 0, 0), rgba(0, 0, 0, 0))"
            )
            control["border_width"] = "1px"
            control["border_block_start_width"] = "1px"
            control["border_block_end_width"] = "1px"
    cosmetic_snapshot = {
        "section": "appearance",
        "value_version": 1,
        "revision": 1,
        "dirty": True,
        "value": {"theme": "light"},
    }
    changed_snapshot = {
        **cosmetic_snapshot,
        "revision": 2,
        "value": {"theme": "dark"},
    }
    restored_snapshot = {
        **cosmetic_snapshot,
        "revision": 3,
    }
    plan_cases = (
        "plain",
        "mkdir",
        "copy",
        "update",
        "copying",
        "completed",
        "completed_noop",
        "skipped",
        "capacity",
        "move",
        "move_update",
        "recase",
        "trash",
        "delete",
        "noop",
        "error",
        "unsupported",
        "blocked",
    )
    plan_primary = {
        "plain": ("", "", ""),
        "copying": ("lifecycle", "executing", "progress"),
        "completed": ("lifecycle", "completed", "text"),
        "completed_noop": ("lifecycle", "completed", "text"),
        "skipped": ("lifecycle", "skipped", "text"),
        "capacity": ("lifecycle", "capacity", "fill"),
        **{
            key: ("intent", key, form)
            for key, (_hue, form) in _INTENT_CASES.items()
        },
    }
    plan_rows = []
    for index, case in enumerate(plan_cases):
        tone, intent_key, form = plan_primary[case]
        filled = form == "fill"
        primary_foreground = (
            "rgb(255, 255, 255)" if filled else "rgb(0, 0, 0)"
        )
        primary_background = (
            "rgb(0, 0, 0)" if filled else "rgba(0, 0, 0, 0)"
        )
        plan_rows.append(
            {
                "case": case,
                "role": "treeitem",
                "cell_roles": [None] * 7,
                "checkbox_label": f"Select {case}",
                "checkbox_checked": False,
                "checkbox_disabled": case in {"error", "unsupported", "blocked"},
                "checkbox_indeterminate": case == "mkdir",
                "checkbox_aria_checked": "mixed" if case == "mkdir" else None,
                "checkbox_width": 16.0,
                "checkbox_height": 16.0,
                "depth": 1 if case in {"copy", "update"} else 0,
                "folder": case == "mkdir",
                "expanded": "true" if case == "mkdir" else None,
                "name": f"{case}.example",
                "size": "1 KB",
                "primary": {"completed_noop": "Completed", "skipped": "Skipped"}.get(case, case),
                "primary_tone": tone,
                "primary_key": intent_key,
                "primary_form": form,
                "secondary": (
                    "—"
                    if case in {"mkdir", "error", "unsupported", "blocked"}
                    else "12345678"
                ),
                "secondary_tone": "",
                "secondary_key": "",
                "notes": f"{case} notes",
                "background": "rgb(255, 255, 255)",
                "primary_foreground": primary_foreground,
                "primary_background": primary_background,
                "primary_height": 4.0 if form == "progress" else 18.0,
                "primary_width": 84.0 if form == "progress" else 20.0,
                "primary_cell_width": 100.0,
                "primary_cell_padding_left": 8.0,
                "primary_cell_padding_right": 8.0,
                "primary_progress_value": 42.0 if form == "progress" else None,
                "primary_progress_bar_width": (
                    35.28 if form == "progress" else 0.0
                ),
                "primary_progress_track": (
                    "rgb(255, 255, 255)" if form == "progress" else ""
                ),
                "primary_progress_fill": (
                    "rgb(0, 0, 0)" if form == "progress" else ""
                ),
                "primary_alias_foreground": primary_foreground,
                "primary_alias_background": primary_background,
                "secondary_color": "rgb(0, 0, 0)",
                "secondary_alias_color": "rgb(0, 0, 0)",
                "cell_backgrounds": ["rgba(0, 0, 0, 0)"] * 7,
                "cells_transparent": True,
                "column_lefts": [float(index) for index in range(7)],
                "name_padding_left": 24.0 if case in {"copy", "update"} else 8.0,
                "row_height": 24.0,
                "font_size": 12.0,
            }
        )

    integrity_cases = (
        "folder",
        "verified",
        "baselined",
        "verifying",
        "completed",
        "unverified",
        "modified",
        "reappeared",
        "unsupported",
        "canceled",
        "missing",
        "mismatched",
        "error",
    )
    integrity_primary = {
        "folder": ("integrity", "unverified", "text"),
        "verifying": ("lifecycle", "verifying", "progress"),
        "completed": ("lifecycle", "completed", "text"),
        **{
            key: ("integrity", key, form)
            for key, (_hue, form) in _INTEGRITY_CASES.items()
        },
    }
    integrity_rows = []
    for case in integrity_cases:
        tone, integrity_key, form = integrity_primary[case]
        filled = form == "fill"
        primary_foreground = (
            "rgb(255, 255, 255)" if filled else "rgb(0, 0, 0)"
        )
        primary_background = (
            "rgb(0, 0, 0)" if filled else "rgba(0, 0, 0, 0)"
        )
        integrity_rows.append(
            {
                "case": case,
                "role": "treeitem",
                "cell_roles": [None] * 7,
                "checkbox_label": f"Select {case}",
                "checkbox_checked": case in {"verified", "modified", "mismatched"},
                "checkbox_disabled": case in {"unsupported", "error"},
                "checkbox_indeterminate": case == "folder",
                "checkbox_aria_checked": "mixed" if case == "folder" else None,
                "checkbox_width": 16.0,
                "checkbox_height": 16.0,
                "depth": 1 if case in {"verified", "baselined"} else 0,
                "folder": case == "folder",
                "expanded": "true" if case == "folder" else None,
                "name": f"{case}.example",
                "size": "1 KB",
                "primary": case,
                "primary_tone": tone,
                "primary_key": integrity_key,
                "primary_form": form,
                "secondary": (
                    "12345678"
                    if case in {"verified", "baselined", "modified", "reappeared", "mismatched"}
                    else "—"
                ),
                "secondary_tone": "",
                "secondary_key": "",
                "notes": f"{case} notes",
                "background": "rgb(255, 255, 255)",
                "primary_foreground": primary_foreground,
                "primary_background": primary_background,
                "primary_height": 4.0 if form == "progress" else 18.0,
                "primary_width": 84.0 if form == "progress" else 20.0,
                "primary_cell_width": 100.0,
                "primary_cell_padding_left": 8.0,
                "primary_cell_padding_right": 8.0,
                "primary_progress_value": 67.0 if form == "progress" else None,
                "primary_progress_bar_width": (
                    56.28 if form == "progress" else 0.0
                ),
                "primary_progress_track": (
                    "rgb(255, 255, 255)" if form == "progress" else ""
                ),
                "primary_progress_fill": (
                    "rgb(0, 0, 0)" if form == "progress" else ""
                ),
                "primary_alias_foreground": primary_foreground,
                "primary_alias_background": primary_background,
                "secondary_color": "rgb(0, 0, 0)",
                "secondary_alias_color": "rgb(0, 0, 0)",
                "cell_backgrounds": ["rgba(0, 0, 0, 0)"] * 7,
                "cells_transparent": True,
                "column_lefts": [float(index) for index in range(7)],
                "name_padding_left": 24.0 if case in {"verified", "baselined"} else 8.0,
                "row_height": 24.0,
                "font_size": 12.0,
            }
        )

    def file_list(rows: list[dict[str, object]], headers: list[str]) -> dict[str, object]:
        result = {
            "table_role": None,
            "header_role": None,
            "body_role": "tree",
            "gallery_uses_work_area": True,
            "gallery_fills_work_area": True,
            "collapse_hides_children": True,
            "collapse_restores_children": True,
            "child_selection_selects_folder": True,
            "child_selection_restores_mixed": True,
            "master_initially_mixed": True,
            "master_selects_all": True,
            "master_deselects_all": True,
            "master_label": "Select all projected rows",
            "resize_handle_count": 5,
            "resize_handle_columns": (
                ["selection", "name", "primary", "secondary", "size"]
                if len(headers) == 7
                else ["selection", "name", "size", "primary", "secondary"]
            ),
            "resize_handle_roles": ["separator"] * 5,
            "resize_handle_labels": [
                "Resize selection column",
                "Resize Name column",
                "Resize Action column",
                "Resize status column",
                "Resize Checksum column",
            ],
            "notes_resizer_absent": True,
            "initial_layout_frozen": False,
            "normal_columns_align": True,
            "initial_column_widths": [32.0, 304.0, 80.0, 120.0, 96.0, 240.0],
            "initial_column_lefts": [0.0, 32.0, 336.0, 416.0, 536.0, 632.0],
            "initial_right": 872.0,
            "frozen_column_widths": [32.0, 304.0, 80.0, 120.0, 96.0, 240.0],
            "frozen_column_lefts": [0.0, 32.0, 336.0, 416.0, 536.0, 632.0],
            "frozen_right": 872.0,
            "frozen_layout_active": True,
            "pointer_column_widths": [32.0, 296.0, 80.0, 120.0, 96.0, 248.0],
            "pointer_column_lefts": [0.0, 32.0, 328.0, 408.0, 528.0, 624.0],
            "pointer_right": 872.0,
            "column_resize_changes_width": True,
            "resized_columns_align": True,
            "requested_pointer_delta": -8.0,
            "column_resize_delta": -8.0,
            "column_notes_delta": 8.0,
            "keyboard_column_widths": [40.0, 296.0, 80.0, 120.0, 96.0, 240.0],
            "keyboard_column_lefts": [0.0, 40.0, 336.0, 416.0, 536.0, 632.0],
            "keyboard_right": 872.0,
            "keyboard_resize_delta": 8.0,
            "keyboard_notes_delta": -8.0,
            "viewport_resize_amount": 32.0,
            "viewport_narrow_widths": [40.0, 264.0, 80.0, 120.0, 96.0, 240.0],
            "viewport_narrow_right": 840.0,
            "viewport_narrow_right_span": 840.0,
            "viewport_narrow_list_width": 850.0,
            "narrow_columns_align": True,
            "viewport_restored_widths": [40.0, 296.0, 80.0, 120.0, 96.0, 240.0],
            "viewport_restored_right": 872.0,
            "notes_minimum_widths": [40.0, 312.0, 80.0, 120.0, 96.0, 224.0],
            "name_minimum_widths": [40.0, 192.0, 80.0, 120.0, 96.0, 344.0],
            "name_minimum": 192.0,
            "notes_minimum": 224.0,
            "constrained_column_widths": [40.0, 192.0, 80.0, 120.0, 96.0, 344.0],
            "constrained_grid_width": 882.0,
            "constrained_right_span": 872.0,
            "constrained_columns_align": True,
            "header_foreground": "rgb(0, 0, 0)",
            "header_background": "rgb(255, 255, 255)",
            "header_texts": headers,
            "header_cell_roles": [None] * 6,
            "sort_button_labels": [f"{headers[1]}, sorted ascending", None, None],
            "sort_button_pressed": ["true", "false", "false"],
            "aria_sort_count": 0,
            "column_count": 6,
            "row_count": len(rows),
            "body_child_count": len(rows) + 2,
            "checkbox_count": len(rows),
            "body_ends_at_last_row": True,
            "body_height_matches_rows": True,
            "vertical_body_overflows": True,
            "vertical_columns_align": True,
            "vertical_body_below_header": True,
            "vertical_header_client_width": 566,
            "vertical_body_client_width": 566,
            "header_inline_gutter_width": 10.0,
            "body_inline_gutter_width": 10.0,
            "empty_header_client_width": 566,
            "empty_body_client_width": 566,
            "header_scrollbar_width": "10px",
            "body_scrollbar_width": "10px",
            "header_scrollbar_gutter": "stable",
            "body_scrollbar_gutter": "stable",
            "outer_scroll_amount": 48.0,
            "scroll_header_delta": -48.0,
            "scroll_body_delta": -48.0,
            "inner_horizontal_scroll_lefts": [0, 0],
            "max_scroll_header_right": 566.0,
            "max_scroll_body_right": 566.0,
            "max_scroll_viewport_right": 576.0,
            "max_scroll_header_content_right": 566.0,
            "max_scroll_body_content_right": 566.0,
            "horizontal_overflow": True,
            "overflow_x": "auto",
            "client_width": 576.0,
            "scroll_width": 882.0,
            "rows": rows,
        }
        if len(headers) == 7:
            result["resize_handle_count"] = 6
            result["resize_handle_columns"].append("modified")
            result["resize_handle_roles"].append("separator")
            result["resize_handle_labels"].append("Resize Modified column")
            result["header_cell_roles"].append(None)
            result["column_count"] = 7
            for name in (
                "initial_column_widths", "frozen_column_widths",
                "pointer_column_widths", "keyboard_column_widths",
                "viewport_narrow_widths", "viewport_restored_widths",
                "notes_minimum_widths", "name_minimum_widths",
                "constrained_column_widths",
            ):
                result[name].insert(5, 96.0)
            for name in (
                "initial_column_lefts", "frozen_column_lefts",
                "pointer_column_lefts", "keyboard_column_lefts",
            ):
                widths = result[name.replace("lefts", "widths")]
                result[name] = [sum(widths[:index]) for index in range(7)]
        return result
    report = {
        "phase": "complete",
        "mode": "light",
        "media": {
            "dark": False,
            "forced": False,
            "reduced": False,
            "hdr": False,
            "advanced_color": False,
        },
        "cosmetic": {
            "initial": dict(cosmetic_snapshot),
            "after_change": dict(changed_snapshot),
            "replacement": {
                **restored_snapshot,
                "disposition": "noop",
            },
            "final": dict(restored_snapshot),
            "page_theme": "light",
            "selector": {
                "initial_value": "light",
                "initial_disabled": False,
                "change_immediate_value": "light",
                "change_immediate_disabled": True,
                "change_settled_value": "dark",
                "change_settled_disabled": False,
                "restore_immediate_value": "dark",
                "restore_immediate_disabled": True,
                "final_value": "light",
                "final_disabled": False,
            },
        },
        "lifecycles": [
            semantic(key, _LIFECYCLE_CASES) for key in _LIFECYCLE_CASES
        ],
        "intents": [
            semantic(key, _INTENT_CASES) for key in _INTENT_CASES
        ],
        "controls": controls,
        "lifecycle_progress": [
            {
                "case": case,
                "lifecycle": lifecycle,
                "hue": hue,
                "expected_frozen": frozen,
                "motion_frozen": frozen,
                "track_background": "rgb(245, 245, 245)",
                "fill_background": {
                    "accent": "rgb(0, 103, 192)",
                    "yellow": "rgb(255, 170, 34)",
                    "neutral": "rgb(96, 94, 92)",
                }[hue],
                "animation_name": "nami-progress-indeterminate",
                "animation_duration": "1s",
                "animation_iteration_count": "infinite",
                "animation_play_state": "paused" if frozen else "running",
            }
            for case, (lifecycle, hue, frozen) in (
                component_gallery_child._LIFECYCLE_PROGRESS_CASES.items()
            )
        ],
        "control_contract": {
            "recall_advisory": _recall_sample(),
            "inventory_panel": _inventory_panel_sample(),
            "recent_ui": _recent_ui_sample(),
            "presets": _presets_sample(),
            "accent": {
                "fill": "rgb(0, 103, 192)",
                "fill_hover": "rgba(0, 103, 192, 0.9)",
                "fill_pressed": "rgba(0, 103, 192, 0.8)",
                "foreground": "rgb(255, 255, 255)",
            },
            "tri_state": {
                "aria_checked": "mixed",
                "indeterminate": True,
                "cue_content": '"−"',
                "unchecked_border": "rgba(0, 0, 0, 0.447059)",
                "unchecked_border_width": "1px",
                "mixed_background": "rgb(0, 103, 192)",
                "mixed_foreground": "rgb(255, 255, 255)",
                "mixed_border": "rgb(0, 103, 192)",
                "mixed_border_width": "1px",
                "mixed_mask": "url(\"/icons/subtract_16_regular.svg\")",
                "mixed_size": "12px 12px",
                "checked_mask": "url(\"/icons/checkmark_16_regular.svg\")",
                "checked_size": "12px 12px",
            },
            "dialog_exit": {
                "opened": True,
                "retained_while_closing": True,
                "faded": True,
                "closed": True,
            },
            "confirmation_preview": {
                "initially_closed": True,
                "opened_from_button": True,
                "background_inert": True,
                "cancel_closed": True,
                "confirm_closed": True,
                "focus_restored": True,
                "wheel_blocked": True,
            },
            "about_notices": _about_notices_sample(),
            "diagnostic_layout": [
                {
                    "case": f"{size}-{disclosure}-{population}",
                    "block_size": block_size,
                    "expanded": disclosure == "expanded",
                    "populated": population == "populated",
                    "logical_rows": 1000 if population == "populated" else 0,
                    "loaded_rows": 64 if population == "populated" else 0,
                    "disclosure_matches": True,
                    "diagnostics_visible": True,
                    "rows_overflow": True,
                    "scroll_advanced": True,
                    "window_requested": True,
                    "window_adopted": True,
                    "viewport_bounded": True,
                    "row_height": 24.0,
                    "stale_facts_cleared": True,
                    "header_aligned": True,
                    "whole_row_reachable": True,
                    "both_columns_reachable": True,
                    "collapse_focus_restored": True,
                    "table_state_preserved": True,
                    "root_fits": True,
                    "table_usable": True,
                    "hidden_descendant_exempt": True,
                    "visible_collapsed_rejected": True,
                    "no_horizontal_control_clipping": True,
                    "visible_count": 2 if disclosure == "expanded" else 0,
                    "cardinality_exact": True,
                    "issues_content_reachable": True,
                    "trash_content_reachable": True,
                    "detail_content_reachable": True,
                    "issues_keyboard_reachable": True,
                    "trash_keyboard_reachable": True,
                    "detail_keyboard_reachable": True,
                    "readable_body": True,
                    "disclosure_reachable": True,
                    "row_activation_reachable": True,
                    "placeholder_present": True,
                    "detail_matches_focused_row": True,
                    "title_action_aligned": True,
                    "status_details_same_row": True,
                    "completion_local": True,
                    "details_rectangles": [[0, 0, 600, 50], [0, 60, 600, 140],
                        [0, 150, 600, block_size], [612, 0, 932, block_size],
                        [612, 0, 932, (block_size - 12) / 3],
                        [612, (block_size - 12) / 3 + 12, 932, block_size]],
                    "central_widths": [[996, 996, 996], [600, 600, 600]],
                    "card_scroll_positions": [[0, 0, 9600, 0], [120, 0, 9600, 0], [120, 120, 9600, 0]],
                    "rem_size": 16,
                    "rail_widths": [288, 240 if size == "minimum" else 288],
                    "rail_aligned": True,
                    "header_scroll_observations": [[0, 20, 100, 0, 400,
                        400, -380, -300, 0, 400, 20, 0, 80, 0, 400]] * 3,
                    "global_content_rows": [120, 120, 120, 120, 120, 128],
                }
                for size, block_size in (("default", 640), ("minimum", 501))
                for disclosure in ("folded", "expanded")
                for population in ("empty", "populated")
            ],
            "minimum_window": {
                "default_outer_width": 1280,
                "default_outer_height": 800,
                "native_default_owner_scale": 1.75,
                "native_default_outer_width": 2240,
                "native_default_outer_height": 1400,
                "outer_width": 1024,
                "outer_height": 640,
                "inner_width": 1008,
                "inner_height": 601,
                "native_owner_scale": 1.75,
                "native_minimum_width": 1792,
                "native_minimum_height": 1120,
                "native_outer_width": 1792,
                "native_outer_height": 1120,
                "native_client_width": 1764,
                "native_client_height": 1052,
                "work_width": 1008.0,
                "work_content_width": 1008.0,
                "work_content_aligned": True,
                "work_height": 501.0,
                "review_width": 1008.0,
                "review_height": 501.0,
                "axes_wrapped": True,
                "long_trash_length": 32767,
                "keyboard_scroll_before": 0.0,
                "keyboard_scroll_after": 120.0,
                "keyboard_capture_width": 1008,
                "keyboard_capture_height": 601,
                "filter_menu": {
                    "accent_pair": True, "neutral_pair": True,
                    "active_fill": "rgb(0, 103, 192)", "inactive_fill": "rgba(255, 255, 255, 0.7)",
                    "popup_inside": True, "first_reachable": True, "end_reachable": True,
                    "rectangles": [[400, 200, 500, 232], [400, 236, 610, 450],
                                   [360, 80, 1000, 700], [406, 240, 604, 268], [406, 418, 604, 446]],
                    "internal_scroll_preserved": True, "resize_closed": True, "outside_scroll_closed": True,
                },
                "row_menu": {
                    "shared_style": True, "popup_inside": True, "committed_inert": True,
                    "escape_focus": True, "keyboard_open": True, "end_focus": True, "resize_closed": True,
                    "rectangles": [[400, 400, 600, 500], [360, 80, 1000, 700]],
                    "raw_rectangles": [[400, 400, 600, 500], [360, 80, 1000, 700]],
                },
            },
            "segmented": {
                "group_role": "radiogroup",
                "selected_role": "radio",
                "selected_checked": "true",
                "unselected_role": "radio",
                "unselected_checked": "false",
            },
            "combobox": {
                "trigger_role": "combobox",
                "popup_role": "listbox",
                "expanded": "true",
                "selected": "true",
                "option_count": 3,
                "popup_width_delta": 0.0,
                "popup_within_viewport": True,
                "selected_center_error": 0.0,
                "placement_clamped": False,
                "trigger_background_image": "linear-gradient(rgb(1, 1, 1), rgb(1, 1, 1))",
                "trigger_outline_style": "none",
                "popup_background": "rgb(255, 255, 255)",
                "popup_border": "rgba(0, 0, 0, 0.06)",
                "popup_border_width": "1px",
                "popup_shadow": "rgba(0, 0, 0, 0.22) 0px 8px 16px 0px",
                "popup_backdrop_filter": "none",
                "ordinary_option_background": "rgba(0, 0, 0, 0)",
                "selected_option_background": "rgba(0, 0, 0, 0.04)",
                "hovered_option_background": "rgba(0, 0, 0, 0.04)",
                "pressed_option_background": "rgba(0, 0, 0, 0.02)",
                "selected_pill_width": 3.0,
                "selected_pill_background": "rgb(0, 120, 212)",
            },
            "task_rail": {
                "samples": [["Execution in progress", "executing"], ["Plan ready", "plan"],
                            ["Execution completed with issues", "degraded"]],
                "headline_layout": [
                    {"layout": layout, "title": title, "rail_width": 288.0,
                     "title_lines": 2, "font_size": 14.0, "fits": True,
                     "card_height": 128.0, "baseline_card_height": 108.0,
                     "title_height": 40.0, "detail_height": 16.0}
                    for layout in ("catalog", "minimum")
                    for title in ("Execution completed with issues", "Inventory scan completed",
                                  "Verification needs review", "Verification completed")
                ],
                "card_count": 4,
                "outside_content_card": True,
                "left_of_work": True,
                "selected_count": 1,
                "current_count": 1,
                "selected_current_same_card": True,
                "transparent_boundaries": True,
                "selected_marker_width": 3.0,
                "selected_marker_height": 32.0,
                "current_marker_width": 3.0,
                "current_marker_height": 32.0,
                "rest_marker_content": "none",
                "selected_marker_background": "rgb(0, 120, 212)",
            },
            "file_list": file_list(
                plan_rows,
                ["", "Name", "Action", "Checksum", "Size", "Modified", "Notes"],
            ),
            "integrity_list": file_list(
                integrity_rows,
                ["", "Filename", "Presence", "Checksum", "Size", "Modified", "Notes"],
            ),
        },
        "motion": {
            "nonessential_max_ms": 100,
            "indeterminate_iteration_count": "infinite",
        },
        "icons": {
            "review_controls": _review_controls_sample(),
            "registry_frozen": True,
            "registry_names": ["checkmark-circle", "dismiss-circle", "warning", "info"],
            "all_registry_created": True,
            "all_current_color": True,
            "all_mask_images": True,
            "unexpected_svg_count": 0,
            "unexpected_path_count": 0,
            "sizes": [
                {"size": "sm", "width": "16px", "height": "16px"},
                {"size": "md", "width": "20px", "height": "20px"},
                {"size": "lg", "width": "24px", "height": "24px"},
            ],
            "state_samples": [
                {
                    "state": state,
                    "icon_color": "rgb(0, 0, 0)",
                    "control_color": "rgb(0, 0, 0)",
                    "control_background": "rgb(255, 255, 255)",
                    "inherits": True,
                }
                for state in component_gallery_child._CONTROL_STATES
            ],
            "mask_images": {"info": 'url("/icons/info_20_regular.svg")'},
            "mask_loads": {"info": True},
            "system_colors": {
                name: "rgb(255, 255, 255)"
                for name in component_gallery_child._SYSTEM_COLOR_NAMES
            },
        },
    }
    assert component_gallery_child._valid_complete_report(report) is True

    capacity_row = next(
        row
        for row in report["control_contract"]["file_list"]["rows"]
        if row["case"] == "capacity"
    )
    capacity_row["primary_form"] = "text"
    assert component_gallery_child._valid_plan_evidence(
        report["control_contract"]["file_list"]
    ) is False
    capacity_row["primary_form"] = "fill"

    chunk_rows = component_gallery_child._CONTROL_REPORT_CHUNK_ROWS
    part_values = [
        ("lifecycles", report["lifecycles"]),
        ("intents", report["intents"]),
        *(
            ("controls", controls[offset : offset + chunk_rows])
            for offset in range(0, len(controls), chunk_rows)
        ),
        ("lifecycle_progress", report["lifecycle_progress"]),
        ("diagnostic_layout", report["control_contract"]["diagnostic_layout"]),
        ("inventory_panel", report["control_contract"]["inventory_panel"]),
        ("about_notices", report["control_contract"]["about_notices"]),
        ("integrity_list", report["control_contract"]["integrity_list"]),
        ("control_contract", {name: value for name, value in report["control_contract"].items()
                              if name not in {"diagnostic_layout", "inventory_panel", "about_notices", "integrity_list"}}),
        ("motion", report["motion"]),
        ("icons", report["icons"]),
    ]
    assert tuple(name for name, _value in part_values) == (
        component_gallery_child._REPORT_PART_NAMES
    )
    report_root = tmp_path / "report"
    report_root.mkdir()
    report_paths = EvidencePaths(report_root.resolve())
    recorder = component_gallery_child._Recorder(report_paths, "light")
    scheduled: list[list[dict[str, object]]] = []
    minimum_window_requests: list[bool] = []
    spec = component_gallery_child._test_report_spec(
        recorder,
        scheduled.append,
        "light",
        None,
        lambda: minimum_window_requests.append(True),
    )
    pseudo_targets = component_gallery_child._expected_pseudo_targets("light")
    assert spec.invoke(
        {"phase": "prepare", "targets": pseudo_targets},
        context=_OPEN_CONTEXT,
    ) == {"accepted": True}
    assert scheduled == [pseudo_targets]
    assert spec.invoke(
        {"phase": "minimum_window"},
        context=_OPEN_CONTEXT,
    ) == {"accepted": True}
    assert minimum_window_requests == [True]
    with pytest.raises(CommandPayloadError, match="minimum window request is invalid"):
        spec.invoke({"phase": "minimum_window"}, context=_OPEN_CONTEXT)
    for sequence, (name, value) in enumerate(part_values):
        payload = {
            "phase": "part",
            "sequence": sequence,
            "name": name,
            "value": value,
        }
        envelope = {
            "schema_version": 1,
            "request_id": "0" * 32,
            "command": "test_report",
            "payload": payload,
        }
        assert len(json.dumps(envelope).encode("utf-8")) <= 65_536
        assert spec.invoke(payload, context=_OPEN_CONTEXT) == {"accepted": True}
    assert spec.invoke(
        {
            "phase": "complete",
            "mode": "light",
            "media": {
                "dark": False,
                "forced": False,
                "reduced": False,
                "hdr": False,
                "advanced_color": False,
            },
            "cosmetic": report["cosmetic"],
            "part_count": len(part_values),
        },
        context=_OPEN_CONTEXT,
    ) == {"accepted": True}
    recorded = EvidenceReader(report_paths).read_ready()
    assert recorded is not None
    assert recorded["schema_version"] == 6
    assert recorded["report"] == report

    rejected_root = tmp_path / "rejected"
    rejected_root.mkdir()
    rejected_paths = EvidencePaths(rejected_root.resolve())
    rejected = component_gallery_child._test_report_spec(
        component_gallery_child._Recorder(rejected_paths, "dark"),
        lambda _targets: None,
        "dark",
    )
    for sequence, (name, value) in enumerate(part_values):
        rejected.invoke(
            {"phase": "part", "sequence": sequence, "name": name, "value": value},
            context=_OPEN_CONTEXT,
        )
    with pytest.raises(CommandPayloadError, match="report is invalid"):
        rejected.invoke(
            {"phase": "complete", "mode": "light", "media": report["media"],
             "cosmetic": report["cosmetic"], "part_count": len(part_values)},
            context=_OPEN_CONTEXT,
        )
    assert json.loads((rejected_root / "rejected-complete-report.json").read_text(encoding="utf-8")) == report
    assert EvidenceReader(rejected_paths).read_ready() is None

    incomplete_root = tmp_path / "incomplete"
    incomplete_root.mkdir()
    incomplete = component_gallery_child._test_report_spec(
        component_gallery_child._Recorder(
            EvidencePaths(incomplete_root.resolve()),
            "light",
        ),
        lambda _targets: None,
        "light",
    )
    with pytest.raises(CommandPayloadError, match="report is invalid"):
        incomplete.invoke(
            {
                "phase": "complete",
                "mode": "light",
                "media": {
                    "dark": False,
                    "forced": False,
                    "reduced": False,
                    "hdr": False,
                    "advanced_color": False,
                },
                "cosmetic": report["cosmetic"],
                "part_count": len(part_values),
            },
            context=_OPEN_CONTEXT,
        )
    with pytest.raises(CommandPayloadError, match="report is invalid"):
        incomplete.invoke(
            {
                "phase": "part",
                "sequence": 1,
                "name": "operations",
                "value": report["intents"],
            },
            context=_OPEN_CONTEXT,
        )
    with pytest.raises(CommandPayloadError, match="report is invalid"):
        incomplete.validate_payload(
            {
                "phase": "part",
                "sequence": 2,
                "name": "controls",
                "value": controls[: chunk_rows - 1],
            }
        )

    assert (
        component_gallery_child._valid_complete_report(
            report,
            expected_mode="dark",
        )
        is False
    )

    report["media"]["unknown"] = False
    assert component_gallery_child._valid_complete_report(report) is False
    del report["media"]["unknown"]
    report["cosmetic"]["replacement"]["disposition"] = "applied"
    assert component_gallery_child._valid_complete_report(report) is False
    report["cosmetic"]["replacement"]["disposition"] = "noop"
    minimum_window = report["control_contract"]["minimum_window"]
    minimum_window["native_client_width"] += 20
    assert component_gallery_child._valid_complete_report(report) is False
    minimum_window["native_client_width"] -= 20
    minimum_window["native_minimum_height"] -= 20
    assert component_gallery_child._valid_complete_report(report) is False
    minimum_window["native_minimum_height"] += 20
    minimum_window["native_default_outer_width"] += 20
    assert component_gallery_child._valid_complete_report(report) is False
    minimum_window["native_default_outer_width"] -= 20
    minimum_window["work_content_width"] -= 20
    assert component_gallery_child._valid_complete_report(report) is False
    minimum_window["work_content_width"] += 20
    minimum_window["work_content_aligned"] = False
    assert component_gallery_child._valid_complete_report(report) is False
    minimum_window["work_content_aligned"] = True
    _assert_diagnostic_layout(report["control_contract"]["diagnostic_layout"])
    report["control_contract"]["diagnostic_layout"][0]["status_details_same_row"] = False
    assert component_gallery_child._valid_complete_report(report) is True
    with pytest.raises(AssertionError, match="status_details_same_row"):
        _assert_diagnostic_layout(report["control_contract"]["diagnostic_layout"])
    report["control_contract"]["diagnostic_layout"][0]["status_details_same_row"] = True
    report["control_contract"]["diagnostic_layout"][0]["completion_local"] = False
    assert component_gallery_child._valid_complete_report(report) is True
    with pytest.raises(AssertionError, match="completion_local"):
        _assert_diagnostic_layout(report["control_contract"]["diagnostic_layout"])
    report["control_contract"]["diagnostic_layout"][0]["completion_local"] = True
    detail_layout = report["control_contract"]["diagnostic_layout"][3]
    detail_layout["card_scroll_positions"][2][1] = 0
    assert component_gallery_child._valid_complete_report(report) is True
    with pytest.raises(AssertionError):
        _assert_diagnostic_layout(report["control_contract"]["diagnostic_layout"])
    detail_layout["card_scroll_positions"][2][1] = 120
    detail_layout["details_rectangles"][3][1] = 50
    assert component_gallery_child._valid_complete_report(report) is True
    with pytest.raises(AssertionError):
        _assert_diagnostic_layout(report["control_contract"]["diagnostic_layout"])
    detail_layout["details_rectangles"][3][1] = 0
    detail_layout["details_rectangles"][3][2] += 20
    with pytest.raises(AssertionError):
        _assert_diagnostic_layout(report["control_contract"]["diagnostic_layout"])
    detail_layout["details_rectangles"][3][2] -= 20
    detail_layout["details_rectangles"][5][1] += 8
    with pytest.raises(AssertionError):
        _assert_diagnostic_layout(report["control_contract"]["diagnostic_layout"])
    detail_layout["details_rectangles"][5][1] -= 8
    inventory_panel = report["control_contract"]["inventory_panel"]
    integrity_list = report["control_contract"]["integrity_list"]
    integrity_rows = {row["case"]: row for row in integrity_list["rows"]}
    for row in inventory_panel["labels"]:
        reference = integrity_rows[_inventory_reference_case(row["case"])]
        row["foreground"] = reference["primary_foreground"]
        row["background"] = reference["primary_background"]
    _assert_inventory_panel(inventory_panel, integrity_list, reduced=False)
    inventory_panel["details"]["column_width"] += 20
    with pytest.raises(AssertionError):
        _assert_inventory_panel(inventory_panel, integrity_list, reduced=False)
    inventory_panel["details"]["column_width"] -= 20
    inventory_panel["details"]["card_rectangles"][1][1] += 8
    with pytest.raises(AssertionError):
        _assert_inventory_panel(inventory_panel, integrity_list, reduced=False)
    inventory_panel["details"]["card_rectangles"][1][1] -= 8
    detail_layout["global_content_rows"][0] = 20
    assert component_gallery_child._valid_complete_report(report) is True
    with pytest.raises(AssertionError):
        _assert_diagnostic_layout(report["control_contract"]["diagnostic_layout"])
    detail_layout["global_content_rows"][0] = 120
    report["controls"][0]["state"] = "invented"
    assert component_gallery_child._valid_complete_report(report) is False

    boundary = controls[1]
    assert _control_boundary_contrast(boundary) == pytest.approx(21.0)
    boundary["border_width"] = "0px"
    boundary["root_border_width"] = "0px"
    with pytest.raises(AssertionError, match="no painted control boundary"):
        _control_boundary_contrast(boundary)
    boundary["border_width"] = "1px"
    boundary["root_border_width"] = "1px"
    boundary["border_style"] = "none"
    boundary["root_border_style"] = "none"
    with pytest.raises(AssertionError, match="no painted control boundary"):
        _control_boundary_contrast(boundary)


# Clones the gallery may make: specimens of single controls, never review chrome.
_GALLERY_CLONE_SOURCES = {
    "galleryMovePill": "move pill pseudo-state specimen",
    "ordinaryThemeOption": "theme option pseudo-state specimen",
    "pressedThemeOptionSource": "theme option pseudo-state specimen",
    "control": "the ordinary twin of a real surface's navigation button, outside its floating surface",
}


def _gallery_chrome_copies(script: str, owned: frozenset[str]) -> list[str]:
    """Shared review chrome the gallery builds or clones instead of rendering."""
    copies = [name for name in sorted(owned) if re.search(rf"(?<![.\w-]){re.escape(name)}(?![\w-])", script)]
    for match in re.finditer(r"([\w$\])]+)\s*\.\s*cloneNode\s*\(", script):
        if match[1] not in _GALLERY_CLONE_SOURCES:
            copies.append(f"clone of {match[1]}")
    return copies


def test_component_gallery_renders_the_real_review_surface() -> None:
    script = _SCENARIO.read_text(encoding="utf-8")
    root = Path(__file__).parents[3] / ASSET_ROOT
    owned = shared_part_classes({part: (root / part).read_text(encoding="utf-8") for part in REVIEW_SURFACE_PARTS})

    assert 'import("/review_surface.js")' in script
    assert "createReviewSurface({" in script
    assert _gallery_chrome_copies(script, owned) == []
    for fallback in (
        'planReviewPanel.element.querySelector(".nami-plan-review__plan").cloneNode(true)',
        'reference.className = "nami-card nami-plan-review__plan";',
        'preview.className = "nami-plan-review__floating-controls";',
        "panel.element.cloneNode(true)",
    ):
        assert _gallery_chrome_copies(f"{script}\n{fallback}\n", owned) != [], fallback


def test_component_gallery_script_uses_production_components_without_domain_authority() -> None:
    script = _SCENARIO.read_text(encoding="utf-8")

    assert _SELECTED_TASK_CARD_KEYS.isdisjoint(_BOUNDARY_CONTROL_KEYS)
    assert "task_card" not in _BOUNDARY_CONTROL_KEYS
    assert 'import("/bridge.js")' in script
    assert 'import("/render.js")' in script
    assert 'import("/icons.js")' in script
    assert 'import("/plan.js")' in script
    assert 'import("/integrity.js")' in script
    assert 'import("/data_table.js")' in script
    assert 'import("/rail.js")' in script
    assert 'import("/plan_review.js")' in script
    assert "const galleryRail = createTaskRail({" in script
    assert "galleryRail.render([" in script
    assert "app.append(galleryRail.element);" in script
    assert re.search(r"\bPLAN_ROW_CASES\s*,\s*decoratePlanRow\s*,", script)
    assert re.search(r"\bINTEGRITY_ROW_CASES\s*,\s*decorateIntegrityRow\s*,", script)
    fields = re.search(r"const STRING_FIELDS = Object\.freeze\((\[[\s\S]*?\])\);", script)
    assert fields is not None
    assert json.loads(re.sub(r",\s*]", "]", fields.group(1))) == [
        "presenceText", "presenceStatus", "checksumText",
    ]
    for name, expected in (
        ("INTEGRITY_KEYS", list(_INTEGRITY_CASES)),
        ("ROW_LIFECYCLE_KEYS", ["verifying", "completed"]),
    ):
        keys = re.search(rf"const {name} = Object\.freeze\(new Set\((\[[\s\S]*?\])\)\);", script)
        assert keys is not None, name
        assert json.loads(re.sub(r",\s*]", "]", keys.group(1))) == expected
    assert "ROW_LIFECYCLE_KEYS.has(rowView.lifecycleKey)" in script
    assert 'rowView.lifecycleKey === "verifying"' in script
    assert "Number.isFinite(rowView.progressPercent)" in script
    assert "rowView.progressPercent >= 0" in script
    assert "rowView.progressPercent <= 100" in script
    assert "rowView.progressPercent === undefined" in script
    assert "INTEGRITY_KEYS.has(rowView.presenceStatus)" in script
    assert 'element.classList.add("nami-file-row", "nami-inventory-row", "nami-integrity-row");' in script
    assert '"nami-inventory-row__checksum nami-integrity-row__checksum", rowView.checksumText)' in script
    assert '"integrityText"' not in script
    assert '"integrityStatus"' not in script
    assert '"nami-inventory-row__state nami-integrity-row__presence"' in script
    assert '"nami-inventory-row__checksum nami-integrity-row__checksum"' in script
    assert '"nami-integrity-row__integrity"' not in script
    assert "decorate(element, row.view);" in script
    assert "localStorage" not in script
    assert "sessionStorage" not in script
    assert not any(
        name in script
        for name in ("SyncPlan", "start_plan", "workflow", "dispatcher")
    )
    assert "window.pywebview" not in script
    assert "innerHTML" not in script


def test_component_gallery_enables_dom_before_css_pseudo_state_agent(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    system = ModuleType("System")
    setattr(system, "Action", lambda callback: callback)
    monkeypatch.setitem(sys.modules, "System", system)

    class CompletedTask:
        IsFaulted = False
        IsCanceled = False

        def __init__(self, result: str) -> None:
            self.Result = result

        def GetAwaiter(self) -> CompletedTask:
            return self

        def OnCompleted(self, callback: Callable[[], None]) -> None:
            callback()

    class Core:
        def __init__(self) -> None:
            self.methods: list[str] = []
            self.scripts: list[str] = []

        def CallDevToolsProtocolMethodAsync(
            self,
            method: str,
            _parameters: str,
        ) -> CompletedTask:
            self.methods.append(method)
            result = '{"root":{"nodeId":1}}' if method == "DOM.getDocument" else "{}"
            return CompletedTask(result)

        def ExecuteScriptAsync(self, source: str) -> CompletedTask:
            self.scripts.append(source)
            return CompletedTask("null")

    class Native:
        @staticmethod
        def BeginInvoke(callback: Callable[[], None]) -> None:
            callback()

    core = Core()
    evidence_root = tmp_path / "evidence"
    evidence_root.mkdir()
    component_gallery_child._schedule_pseudo_states(
        Native(),
        core,
        [],
        component_gallery_child._Recorder(
            EvidencePaths(evidence_root.resolve()),
            "light",
        ),
        [],
    )
    assert core.methods == [
        "DOM.enable",
        "CSS.enable",
        "DOM.getDocument",
    ]
    assert core.scripts == ["globalThis.__namiGalleryPseudoReady = true;"]


@pytest.mark.headed
@pytest.mark.background_headed
def test_br_g_46_theme_selector_reconciles_only_accepted_state(
    component_gallery_evidence: _GalleryEvidence,
) -> None:
    for mode in _MODES:
        report = component_gallery_evidence.result(mode)["report"]
        expected_theme = component_gallery_child._EXPECTED_THEME[mode]
        alternate_theme = "light" if expected_theme == "dark" else "dark"
        cosmetic = report["cosmetic"]
        assert cosmetic["selector"] == {
            "initial_value": expected_theme,
            "initial_disabled": False,
            "change_immediate_value": expected_theme,
            "change_immediate_disabled": True,
            "change_settled_value": alternate_theme,
            "change_settled_disabled": False,
            "restore_immediate_value": alternate_theme,
            "restore_immediate_disabled": True,
            "final_value": expected_theme,
            "final_disabled": False,
        }
        assert cosmetic["after_change"]["revision"] == (
            cosmetic["initial"]["revision"] + 1
        )
        assert cosmetic["replacement"]["disposition"] == "noop"
        assert cosmetic["page_theme"] == expected_theme


@pytest.mark.headed
@pytest.mark.background_headed
def test_sh_g_11_component_gallery_uses_installed_tokens_and_non_color_cues(
    component_gallery_evidence: _GalleryEvidence,
) -> None:
    light = component_gallery_evidence.result("light")["report"]
    dark = component_gallery_evidence.result("dark")["report"]
    forced = component_gallery_evidence.result("forced")["report"]
    _assert_installed_assets(component_gallery_evidence)

    media_names = ("dark", "forced", "reduced")
    assert {name: light["media"][name] for name in media_names} == {
        "dark": False,
        "forced": False,
        "reduced": False,
    }
    assert {name: dark["media"][name] for name in media_names} == {
        "dark": True,
        "forced": False,
        "reduced": False,
    }
    assert {name: forced["media"][name] for name in media_names} == {
        "dark": True,
        "forced": True,
        "reduced": False,
    }
    assert all(
        type(report["media"][name]) is bool
        for report in (light, dark, forced)
        for name in ("hdr", "advanced_color")
    )
    for report in (light, dark, forced):
        _assert_recall_advisory(report["control_contract"]["recall_advisory"])
        _assert_recent_ui(report["control_contract"]["recent_ui"], forced=report["media"]["forced"],
                          system_colors=report["icons"]["system_colors"])
        _assert_presets(report["control_contract"]["presets"])
        theme ="dark" if report["media"]["dark"] else "light"
        _assert_complete_gallery_matrix(report)
        _assert_icon_registry_evidence(
            report["icons"],
            controls=report["controls"],
            forced=report["media"]["forced"],
        )
        _assert_plan_list_evidence(
            report["control_contract"]["file_list"],
            forced=report["media"]["forced"],
            system_colors=report["icons"]["system_colors"],
            theme=theme,
        )
        _assert_integrity_list_evidence(
            report["control_contract"]["integrity_list"],
            forced=report["media"]["forced"],
            system_colors=report["icons"]["system_colors"],
            theme=theme,
        )
        assert all(
            row["aliases_consumed"] is True
            for row in (*report["lifecycles"], *report["intents"])
        )
        assert all(
            row["border_width"] == "0px"
            for row in (*report["lifecycles"], *report["intents"])
        )
        _assert_semantic_channels(report)
        _assert_lifecycle_progress(report)
    for report in (light, dark):
        for control in report["controls"]:
            if control["control"] in _OUTLINE_FREE_CONTROL_KEYS:
                assert not _painted_border(
                    control["border_width"],
                    control["border_style"],
                )
                assert not _painted_border(
                    control["root_border_width"],
                    control["root_border_style"],
                )
            if control["control"] == "button_primary":
                visible_edge = max(
                    _color_alpha(control["border_block_start"]),
                    _color_alpha(control["border_block_end"]),
                ) > 0
                assert visible_edge is (
                    control["state"] in {"rest", "hover", "focused"}
                )
            if (
                control["control"] in _TEXT_CONTROL_KEYS
                and control["control"] != "filter_delete"
                and not (
                    control["state"] in {"hover", "pressed"}
                    and control["control"] in {
                        "button_primary",
                        "filter_copy_active",
                        "filter_delete_active",
                        "segmented_control",
                    }
                )
                and control["state"] != "disabled"
            ):
                assert _foreground_contrast_on_control(control) >= 4.5
            if (
                control["control"] in _BOUNDARY_CONTROL_KEYS
                and control["state"] != "disabled"
            ):
                assert _painted_border(
                    control["border_width"],
                    control["border_style"],
                ) or _painted_border(
                    control["root_border_width"],
                    control["root_border_style"],
                )
                if control["control"] in {"tri_state_checkbox", "toggle_off"}:
                    assert _control_boundary_contrast(control) >= 3.0
                elif control["control"] == "text_input":
                    underline = _RGB.search(control["background_image"])
                    assert underline is not None
                    assert _foreground_contrast(
                        underline.group(0),
                        control["background"],
                        control["surrounding"],
                    ) >= 3.0
            if control["state"] == "focused":
                assert (
                    control["box_shadow"] != "none"
                    or control["outline_width"] not in {"0px", "0"}
                )
                focus_color = _rendered_focus_color(control)
                assert _contrast(focus_color, control["surrounding"]) >= 3.0
                if control["outline_style"] == "none":
                    focus_colors = _focus_shadow_colors(control)
                    assert len(focus_colors) == 2
                    assert _contrast(focus_colors[0], focus_colors[1]) >= 3.0
        controls_by_key = {
            key: {
                row["state"]: row
                for row in report["controls"]
                if row["control"] == key
            }
            for key in _CONTROL_KEYS
        }
        theme = "dark" if report["media"]["dark"] else "light"
        normal_button = controls_by_key["button"]
        for state in ("rest", "hover", "pressed", "disabled"):
            expected_rgb, expected_alpha = _CONTROL_FILL_RGB[theme][state]
            assert _color_rgb(normal_button[state]["background"]) == expected_rgb
            assert _color_alpha(normal_button[state]["background"]) == pytest.approx(
                expected_alpha, abs=0.002
            )
        for state in ("rest", "hover", "focused"):
            assert _color_alpha(normal_button[state]["border_block_start"]) == pytest.approx(
                _BUTTON_EDGE_ALPHA[theme]["start"], abs=0.002
            )
            assert _color_alpha(normal_button[state]["border_block_end"]) == pytest.approx(
                _BUTTON_EDGE_ALPHA[theme]["end"], abs=0.002
            )
        flat_alpha = (0x12 if theme == "dark" else 0x0F) / 0xFF
        for state in ("pressed", "disabled"):
            assert _color_alpha(
                normal_button[state]["border_block_start"]
            ) == pytest.approx(flat_alpha, abs=0.002)
            assert (
                normal_button[state]["border_block_start"]
                == normal_button[state]["border_block_end"]
            )
        primary_button = controls_by_key["button_primary"]
        for state in ("rest", "hover", "focused"):
            assert _color_rgb(primary_button[state]["border_block_start"]) == (
                255.0,
            ) * 3
            assert _color_alpha(
                primary_button[state]["border_block_start"]
            ) == pytest.approx(0x14 / 0xFF, abs=0.002)
            assert _color_rgb(primary_button[state]["border_block_end"]) == (
                0.0,
            ) * 3
            assert _color_alpha(
                primary_button[state]["border_block_end"]
            ) == pytest.approx(
                (0x23 if theme == "dark" else 0x66) / 0xFF,
                abs=0.002,
            )
        for state in ("pressed", "disabled"):
            assert _color_alpha(
                primary_button[state]["border_block_start"]
            ) == 0
            assert _color_alpha(primary_button[state]["border_block_end"]) == 0

        clear_button = controls_by_key["button_clear"]
        assert _color_alpha(clear_button["rest"]["background"]) == 0
        assert _color_alpha(clear_button["disabled"]["background"]) == 0
        assert _color_alpha(clear_button["disabled"]["border"]) == 0
        assert clear_button["hover"]["background"] != clear_button["rest"]["background"]
        assert clear_button["pressed"]["background"] != clear_button["hover"]["background"]

        toggle_sizes = {
            "rest": (12.0, 12.0, 4.0),
            "hover": (14.0, 14.0, 3.0),
            "pressed": (17.0, 14.0, 4.0),
            "disabled": (12.0, 12.0, 4.0),
            "focused": (12.0, 12.0, 4.0),
        }
        for key in ("toggle", "toggle_off"):
            rows = controls_by_key[key]
            for state, (width, height, edge) in toggle_sizes.items():
                row = rows[state]
                assert _css_pixel_width(row["control_width"]) == pytest.approx(40.0, abs=0.5)
                assert _css_pixel_width(row["control_height"]) == pytest.approx(20.0, abs=0.5)
                assert _css_pixel_width(row["thumb_width"]) == pytest.approx(width, abs=0.5)
                assert _css_pixel_width(row["thumb_height"]) == pytest.approx(height, abs=0.5)
                assert float(row["thumb_center_block"]) == pytest.approx(10.0, abs=0.5)
                active_edge = "thumb_edge_end" if key == "toggle" else "thumb_edge_start"
                assert float(row[active_edge]) == pytest.approx(edge, abs=0.5)
        assert controls_by_key["toggle"]["disabled"]["background"] != controls_by_key["toggle"]["rest"]["background"]
        assert _color_alpha(
            controls_by_key["toggle_off"]["disabled"]["background"]
        ) == 0
        toggle_off_alpha = {
            "light": {"rest": 0x06, "hover": 0x0F, "pressed": 0x18},
            "dark": {"rest": 0x19, "hover": 0x0B, "pressed": 0x12},
        }
        for state, alpha_byte in toggle_off_alpha[theme].items():
            assert _color_alpha(
                controls_by_key["toggle_off"][state]["background"]
            ) == pytest.approx(alpha_byte / 0xFF, abs=0.002)
        disabled_on_thumb = controls_by_key["toggle"]["disabled"]["thumb_background"]
        assert _color_rgb(disabled_on_thumb) == (255.0, 255.0, 255.0)
        assert _color_alpha(disabled_on_thumb) == pytest.approx(
            0x87 / 0xFF if theme == "dark" else 1.0, abs=0.002
        )
        disabled_off_thumb = controls_by_key["toggle_off"]["disabled"]["thumb_background"]
        assert _color_rgb(disabled_off_thumb) == ((255.0,) * 3 if theme == "dark" else (0.0,) * 3)
        assert _color_alpha(disabled_off_thumb) == pytest.approx(
            (0x5D if theme == "dark" else 0x5C) / 0xFF, abs=0.002
        )
        for state in _CONTROL_STATES:
            button_width = _css_pixel_width(normal_button[state]["border_width"])
            checkbox_width = _css_pixel_width(
                controls_by_key["tri_state_checkbox"][state]["border_width"]
            )
            input_width = _css_pixel_width(
                controls_by_key["text_input"][state]["border_block_start_width"]
            )
            dropdown_width = _css_pixel_width(
                controls_by_key["dropdown"][state]["border_width"]
            )
            toggle_width = _css_pixel_width(
                controls_by_key["toggle_off"][state]["border_width"]
            )
            assert button_width > 0
            assert checkbox_width == pytest.approx(button_width, abs=0.01)
            assert toggle_width == pytest.approx(button_width, abs=0.01)
            assert input_width == pytest.approx(button_width, abs=0.01)
            assert dropdown_width == pytest.approx(button_width, abs=0.01)
            input_bottom_width = _css_pixel_width(
                controls_by_key["text_input"][state]["border_block_end_width"]
            )
            assert input_bottom_width == pytest.approx(input_width, abs=0.01)
        expected_flyout_alpha = 0.2 if report["media"]["dark"] else 0.06
        assert _color_alpha(
            controls_by_key["dialog"]["rest"]["border"]
        ) == pytest.approx(expected_flyout_alpha)
        assert _color_alpha(
            controls_by_key["context_menu"]["rest"]["root_border"]
        ) == pytest.approx(expected_flyout_alpha)
        assert (
            controls_by_key["button"]["rest"]["background"]
            != controls_by_key["button_primary"]["rest"]["background"]
        )
        assert (
            controls_by_key["button_primary"]["rest"]["background"]
            == controls_by_key["segmented_control"]["rest"]["background"]
        )
        assert _contrast(
            controls_by_key["button_primary"]["rest"]["foreground"],
            controls_by_key["button_primary"]["rest"]["background"],
        ) >= 4.5
        assert controls_by_key["button_primary"]["rest"]["foreground"] == (
            controls_by_key["segmented_control"]["rest"]["foreground"]
        )
        assert controls_by_key["button_primary"]["hover"]["foreground"] == (
            controls_by_key["button_primary"]["rest"]["foreground"]
        )
        assert controls_by_key["button_primary"]["pressed"]["foreground"] == (
            controls_by_key["button_primary"]["rest"]["foreground"]
        )
        assert controls_by_key["button_primary"]["hover"]["visual_filter"] == (
            "none"
        )
        assert controls_by_key["button_primary"]["pressed"]["visual_filter"] == (
            "none"
        )
        accent = report["control_contract"]["accent"]
        accent_rgb = _color_rgb(accent["fill"])
        accent_states = {
            "rest": ("fill", 1.0),
            "hover": ("fill_hover", 0.9),
            "pressed": ("fill_pressed", 0.8),
        }
        assert controls_by_key["button_primary"]["rest"]["foreground"] == (
            accent["foreground"]
        )
        for state, (semantic_role, alpha) in accent_states.items():
            semantic_fill = accent[semantic_role]
            assert _color_rgb(semantic_fill) == pytest.approx(accent_rgb)
            assert _color_alpha(semantic_fill) == pytest.approx(alpha)
            primary_background = controls_by_key["button_primary"][state][
                "background"
            ]
            assert primary_background == semantic_fill
            for control in _ACCENT_INTERACTIVE_CONTROL_KEYS - {
                "button_primary"
            }:
                assert controls_by_key[control][state]["background"] == (
                    primary_background
                )
        tri_state = report["control_contract"]["tri_state"]
        checkbox_stroke_rgb, checkbox_stroke_alpha = _CHECKBOX_STRONG_STROKE[
            theme
        ]
        assert _color_rgb(tri_state["unchecked_border"]) == pytest.approx(
            checkbox_stroke_rgb
        )
        assert _color_alpha(tri_state["unchecked_border"]) == pytest.approx(
            checkbox_stroke_alpha,
            abs=0.001,
        )
        assert tri_state["mixed_background"] == (
            controls_by_key["button_primary"]["rest"]["background"]
        )
        assert tri_state["mixed_border"] == tri_state["mixed_background"]
        assert _css_pixel_width(
            tri_state["unchecked_border_width"]
        ) == pytest.approx(
            _css_pixel_width(normal_button["rest"]["border_width"]),
            abs=0.01,
        )
        assert _css_pixel_width(
            tri_state["mixed_border_width"]
        ) == pytest.approx(
            _css_pixel_width(tri_state["unchecked_border_width"]),
            abs=0.01,
        )
        input_states = controls_by_key["text_input"]
        text_fill_alpha = {
            "light": {
                "rest": 0xB3,
                "hover": 0x80,
                "pressed": 0x4D,
                "disabled": 0x4D,
            },
            "dark": {
                "rest": 0x0F,
                "hover": 0x15,
                "pressed": 0x08,
                "disabled": 0x0B,
            },
        }
        for state, alpha_byte in text_fill_alpha[theme].items():
            assert _color_alpha(input_states[state]["background"]) == pytest.approx(
                alpha_byte / 0xFF, abs=0.002
            )
        if theme == "light":
            assert _opaque_color(input_states["focused"]["background"])
        else:
            assert _color_rgb(input_states["focused"]["background"]) == (30.0,) * 3
            assert _color_alpha(input_states["focused"]["background"]) == pytest.approx(
                0xB3 / 0xFF, abs=0.002
            )
        if not report["media"]["forced"]:
            disabled_border_alpha = 0x12 if theme == "dark" else 0x0F
            assert _color_alpha(
                input_states["disabled"]["border_block_start"]
            ) == pytest.approx(disabled_border_alpha / 0xFF, abs=0.002)
            assert input_states["disabled"]["border_block_end"] == (
                input_states["disabled"]["border_block_start"]
            )
        assert all("inset" not in input_states[state]["box_shadow"] for state in (
            "rest",
            "hover",
            "pressed",
            "focused",
        ))
        rest_match = _RGB.search(input_states["rest"]["background_image"])
        focused_match = _RGB.search(input_states["focused"]["background_image"])
        assert rest_match is not None
        assert focused_match is not None
        rest_underline = rest_match.group(0)
        focused_underline = focused_match.group(0)
        assert focused_underline == (
            controls_by_key["button_primary"]["rest"]["background"]
        )
        assert rest_underline != focused_underline
        assert controls_by_key["button_primary"]["disabled"]["background"] == (
            controls_by_key["button"]["disabled"]["background"]
        )
        if not report["media"]["forced"]:
            assert not _opaque_color(
                controls_by_key["button"]["disabled"]["background"]
            )
        assert controls_by_key["button_primary"]["disabled"]["foreground"] == (
            controls_by_key["button"]["disabled"]["foreground"]
        )
        inactive_filter_background = controls_by_key["chip"]["rest"]["background"]
        assert controls_by_key["filter_copy"]["rest"]["background"] == (
            inactive_filter_background
        )
        assert controls_by_key["filter_delete"]["rest"]["background"] == (
            inactive_filter_background
        )
        for state in ("hover", "pressed"):
            assert controls_by_key["filter_delete"][state]["background"] == (
                controls_by_key["filter_copy"][state]["background"]
            )
        assert (
            controls_by_key["filter_delete"]["hover"]["background"]
            != controls_by_key["filter_delete"]["pressed"]["background"]
        )
        assert controls_by_key["filter_copy_active"]["rest"]["background"] == (
            _MAIN_HUE_RGB["blue"]
        )
        assert _contrast(
            controls_by_key["filter_copy_active"]["rest"]["foreground"],
            controls_by_key["filter_copy_active"]["rest"]["background"],
        ) >= 4.5
        assert controls_by_key["filter_delete_active"]["rest"]["background"] == (
            _MAIN_HUE_RGB["red"]
        )
        assert all(
            controls_by_key["filter_delete"][state]["foreground"]
            == _MAIN_HUE_RGB["red"]
            for state in {"rest", "hover", "pressed", "focused"}
        )
        semantic_intents = {row["key"]: row for row in report["intents"]}
        assert controls_by_key["filter_copy_active"]["rest"]["background"] == (
            semantic_intents["copy"]["foreground"]
        )
        assert controls_by_key["filter_delete_active"]["rest"]["foreground"] != (
            semantic_intents["delete"]["foreground"]
        )
        assert _contrast(
            controls_by_key["filter_delete_active"]["rest"]["foreground"],
            controls_by_key["filter_delete_active"]["rest"]["background"],
        ) >= 4.5
        assert controls_by_key["filter_delete"]["rest"]["foreground"] == (
            semantic_intents["trash"]["foreground"]
        )
        assert all(
            _contrast(
                controls_by_key["filter_delete_active"][state]["foreground"],
                controls_by_key["filter_delete_active"][state]["background"],
            )
            >= 4.5
            for state in {"rest", "focused"}
        )
        assert len(
            {
                controls_by_key["filter_delete_active"][state]["foreground"]
                for state in {"rest", "hover", "pressed", "focused"}
            }
        ) == 1
        for filter_key in {
            "filter_copy",
            "filter_copy_active",
            "filter_delete",
            "filter_delete_active",
        }:
            assert controls_by_key[filter_key]["disabled"]["background"] == (
                controls_by_key["chip"]["disabled"]["background"]
            )
            assert controls_by_key[filter_key]["disabled"]["foreground"] == (
                controls_by_key["chip"]["disabled"]["foreground"]
            )
        for filter_key in {"filter_copy_active", "filter_delete_active"}:
            assert all(
                controls_by_key[filter_key][state]["opacity"] == "1"
                for state in _CONTROL_STATES
            )
            assert all(
                controls_by_key[filter_key][state]["transform"] == "none"
                for state in _CONTROL_STATES
            )
            base = controls_by_key[filter_key]["rest"]["background"]
            assert controls_by_key[filter_key]["focused"]["background"] == base
            assert _color_alpha(base) == pytest.approx(1.0)
            for state, strength in (("hover", 0.9), ("pressed", 0.8)):
                interaction = controls_by_key[filter_key][state]["background"]
                assert _color_rgb(interaction) == pytest.approx(_color_rgb(base))
                assert _color_alpha(interaction) == pytest.approx(strength)
                assert controls_by_key[filter_key][state]["foreground"] == (
                    controls_by_key[filter_key]["rest"]["foreground"]
                )
        for progress_key in ("progress_determinate", "progress_indeterminate"):
            progress = controls_by_key[progress_key]
            assert progress["rest"]["background"] != progress["rest"]["fill_background"]
            assert progress["rest"]["fill_background"] == (
                controls_by_key["button_primary"]["rest"]["background"]
            )
            assert progress["hover"]["box_shadow"] == "none"
            assert progress["pressed"]["box_shadow"] == "none"
        by_control = {
            control: {
                row["state"]: row
                for row in report["controls"]
                if row["control"] == control
            }
            for control in {"task_card", *_SELECTED_TASK_CARD_KEYS}
        }
        transparent = by_control["task_card"]
        assert not _opaque_color(transparent["rest"]["background"])
        assert all(row["border_width"] == "0px" for row in transparent.values())
        card = controls_by_key["card"]
        assert len({row["background"] for row in card.values()}) == 1
        assert len({row["border"] for row in card.values()}) == 1
        assert all(
            _painted_border(row["border_width"], row["border_style"])
            for row in card.values()
        )
        assert _color_alpha(card["rest"]["background"]) == pytest.approx(
            0.05 if report["media"]["dark"] else 0.7,
            abs=0.005,
        )
        assert _color_alpha(card["rest"]["border"]) == pytest.approx(
            0.10 if report["media"]["dark"] else 0.06,
            abs=0.005,
        )
        selection_rgb, selected_alpha, pressed_alpha = _SELECTION_HIGHLIGHT[theme]
        assert _color_rgb(transparent["hover"]["background"]) == pytest.approx(
            selection_rgb
        )
        assert _color_alpha(transparent["hover"]["background"]) == pytest.approx(
            selected_alpha
        )
        assert _color_rgb(transparent["pressed"]["background"]) == pytest.approx(
            selection_rgb
        )
        assert _color_alpha(transparent["pressed"]["background"]) == pytest.approx(
            pressed_alpha
        )
        combobox = report["control_contract"]["combobox"]
        assert combobox["selected_option_background"] == (
            combobox["hovered_option_background"]
        )
        assert combobox["selected_option_background"] == (
            transparent["hover"]["background"]
        )
        assert combobox["pressed_option_background"] == (
            transparent["pressed"]["background"]
        )
        assert combobox["selected_pill_background"] == (
            controls_by_key["button_primary"]["rest"]["background"]
        )
        for control in _SELECTED_TASK_CARD_KEYS:
            selected = by_control[control]
            assert selected["rest"]["background"] == transparent["hover"]["background"]
            assert selected["focused"]["background"] == selected["rest"]["background"]
            assert selected["hover"]["background"] == selected["rest"]["background"]
            assert selected["pressed"]["background"] == transparent["pressed"]["background"]
            assert all(row["border_width"] == "0px" for row in selected.values())
    system_colors = set(forced["icons"]["system_colors"].values())
    assert system_colors
    forced_rest_controls = {
        row["control"]: row
        for row in forced["controls"]
        if row["state"] == "rest"
    }
    assert forced_rest_controls["dialog"]["border"] == (
        forced["icons"]["system_colors"]["ButtonBorder"]
    )
    assert forced_rest_controls["context_menu"]["root_border"] == (
        forced["icons"]["system_colors"]["ButtonBorder"]
    )
    for control in _FORCED_STATIC_ACCENT_CONTROL_KEYS:
        assert forced_rest_controls[control]["background"] == (
            forced["icons"]["system_colors"]["Highlight"]
        )
        assert forced_rest_controls[control]["foreground"] == (
            forced["icons"]["system_colors"]["HighlightText"]
        )
    for control in {"tri_state_checkbox", "toggle"}:
        assert forced_rest_controls[control]["background"] == (
            forced["icons"]["system_colors"]["Highlight"]
        )
    for control in forced["controls"]:
        if control["control"] in _SELECTED_TASK_CARD_KEYS:
            assert control["border_width"] == "0px"
            if control["state"] == "disabled":
                assert (
                    control["foreground"]
                    == forced["icons"]["system_colors"]["GrayText"]
                )
            else:
                assert (
                    control["background"]
                    == forced["icons"]["system_colors"]["Highlight"]
                )
                assert (
                    control["foreground"]
                    == forced["icons"]["system_colors"]["HighlightText"]
                )
                assert (
                    _contrast(control["foreground"], control["background"])
                    >= 4.5
                )
        if control["state"] == "focused":
            assert (
                control["box_shadow"] != "none"
                or (
                    control["outline_width"] not in {"0px", "0"}
                    and control["outline_style"] != "none"
                )
            ), control["control"]
            assert control["outline_color"] in system_colors
            assert (
                _contrast(control["outline_color"], control["surrounding"])
                >= 3.0
            )
    for sample in forced["icons"]["state_samples"]:
        assert sample["icon_color"] in system_colors
        surrounding = next(
            row["surrounding"]
            for row in forced["controls"]
            if row["control"] == "button" and row["state"] == sample["state"]
        )
        assert _foreground_contrast(
            sample["icon_color"],
            sample["control_background"],
            surrounding,
        ) >= 3.0


@pytest.mark.headed
@pytest.mark.background_headed
def test_sh_g_13_component_gallery_honors_reduced_motion(
    component_gallery_evidence: _GalleryEvidence,
) -> None:
    light = component_gallery_evidence.result("light")["report"]
    reduced = component_gallery_evidence.result("reduced")["report"]
    _assert_recall_advisory(reduced["control_contract"]["recall_advisory"])
    _assert_recent_ui(reduced["control_contract"]["recent_ui"])
    _assert_presets(reduced["control_contract"]["presets"])

    assert light["media"]["reduced"] is False
    assert reduced["media"]["reduced"] is True
    assert light["motion"]["nonessential_max_ms"] > 1.0
    assert light["motion"]["indeterminate_iteration_count"] == "infinite"
    assert reduced["motion"]["nonessential_max_ms"] <= 1.0
    assert reduced["motion"]["indeterminate_iteration_count"] == "1"
    _assert_complete_gallery_matrix(reduced)
    _assert_semantic_channels(reduced)
    _assert_lifecycle_progress(reduced)
    _assert_plan_list_evidence(
        reduced["control_contract"]["file_list"],
        forced=False,
        system_colors=reduced["icons"]["system_colors"],
        theme="light",
    )
    _assert_integrity_list_evidence(
        reduced["control_contract"]["integrity_list"],
        forced=False,
        system_colors=reduced["icons"]["system_colors"],
        theme="light",
    )
    reduced_controls = {
        (row["control"], row["state"]): row
        for row in reduced["controls"]
    }
    light_controls = {
        (row["control"], row["state"]): row
        for row in light["controls"]
    }
    assert all(
        _maximum_duration_ms(
            light_controls[("dialog", state)]["transition_duration"]
        ) > 1.0
        for state in _CONTROL_STATES
    )
    assert all(
        light_controls[("dialog", state)]["animation_name"]
        == "nami-dialog-enter"
        for state in _CONTROL_STATES
    )
    assert all(
        reduced_controls[("progress_indeterminate", state)]["animation_name"]
        == "none"
        for state in _CONTROL_STATES
    )
    assert all(
        reduced_controls[("dialog", state)]["animation_name"] == "none"
        for state in _CONTROL_STATES
    )


def _maximum_duration_ms(value: str) -> float:
    maximum = 0.0
    for raw in value.split(","):
        part = raw.strip()
        amount = float(part.removesuffix("ms").removesuffix("s"))
        maximum = max(maximum, amount if part.endswith("ms") else amount * 1000)
    return maximum


@pytest.mark.headed
@pytest.mark.background_headed
def test_sh_g_14_component_gallery_uses_closed_local_icon_registry(
    component_gallery_evidence: _GalleryEvidence,
) -> None:
    results = [
        component_gallery_evidence.result(mode)
        for mode in _MODES
    ]
    _assert_installed_assets(component_gallery_evidence)
    for result in results:
        report = result["report"]
        icons = report["icons"]
        _assert_icon_registry_evidence(
            icons,
            controls=report["controls"],
            forced=report["media"]["forced"],
        )
        assert {sample["state"] for sample in icons["state_samples"]} == (
            _CONTROL_STATES
        )


def _sanitized_failure_record(value: object) -> dict[str, object]:
    if type(value) is not dict or set(value) != {"failure"}:
        raise AssertionError("component gallery failure evidence is invalid")
    failure = value["failure"]
    if (
        type(failure) is not dict
        or not {"stage", "type", "step", "reason"}.issubset(failure)
        or not set(failure).issubset(
            {"stage", "type", "step", "reason", "native", "site"}
        )
        or failure.get("stage")
        not in component_gallery_child._EVIDENCE_FAILURE_STAGES
        or failure.get("type")
        not in component_gallery_child._EVIDENCE_FAILURE_TYPES
        or failure.get("step") not in component_gallery_child._FAILURE_STEPS
        or failure.get("reason") not in component_gallery_child._FAILURE_REASONS
        or (
            "site" in failure
            and not component_gallery_child._valid_failure_site(failure["site"])
        )
        or (
            failure.get("reason")
            in component_gallery_child._NATIVE_FAILURE_REASONS
            and "native" not in failure
        )
        or (
            "native" in failure
            and (
                failure["reason"]
                not in component_gallery_child._NATIVE_FAILURE_REASONS
                or not component_gallery_child._valid_native_failure_snapshot(
                    failure["native"]
                )
            )
        )
    ):
        raise AssertionError("component gallery failure evidence is invalid")
    return failure


def _run_gallery_mode(
    installed: HeadedInstalledWheel,
    *,
    mode: str,
    root: Path,
    scenario: Path,
) -> dict[str, object]:
    deadline = scenario_deadline(75.0)
    root.mkdir(parents=True)
    evidence_root = require_absolute_local_test_root(root / "evidence")
    evidence_root.mkdir()
    evidence_paths = EvidencePaths(evidence_root)
    evidence_reader = EvidenceReader(evidence_paths)
    data_root = require_absolute_local_test_root(root / "data")
    token = uuid4().hex
    title = f"NamiSync Gallery {mode} {token}"
    process = start_headed_process(
        (
            installed.python,
            _CHILD,
            "--mode",
            mode,
            "--data-dir",
            data_root,
            "--mutex",
            rf"Local\NamiSync.Gallery.{mode}.{token}",
            "--title",
            title,
            "--evidence-dir",
            evidence_root,
            "--scenario",
            scenario,
        ),
        cwd=installed.root,
        environment=clean_child_environment(),
        deadline=deadline,
    )
    try:
        window = wait_for_window(process, title, deadline=deadline)
        milestone, initial = wait_for_initial_evidence(
            evidence_reader,
            process,
            deadline=deadline,
        )
        if milestone == "ready":
            assert initial["report"]["mode"] == mode
            wait_for_accessible_text(
                window,
                f"Gallery {mode} complete",
                python=installed.python,
                deadline=deadline,
            )
        close_window(window)
        completed = wait_for_process(process, deadline=deadline)
        final = evidence_reader.read_final()
        evidence_reader.assert_consistent(require_final=milestone == "ready")
    finally:
        if process.poll() is None:
            terminate_process_tree(process, deadline=deadline)
    if final is not None:
        require_host_final(final, exit_code=completed.returncode)
    if milestone == "failure":
        failure = _sanitized_failure_record(initial)
        raise AssertionError(f"component gallery failed: {failure!r}")
    assert final is not None
    assert final["host_returned"] is True
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert completed.stdout == ""
    assert completed.stderr == ""
    result = dict(initial)
    result["exit_code"] = final["exit_code"]
    assert result["exit_code"] == 0
    assert result["schema_version"] == 6
    assert result["startup_errors"] == []
    assert result["native_window_request"] == {
        "minimum": True,
        "logical_width": 1024,
        "logical_height": 640,
        "owner_scale": result["native_window_request"]["owner_scale"],
        "minimum_width": int(
            1024 * result["native_window_request"]["owner_scale"]
        ),
        "minimum_height": int(
            640 * result["native_window_request"]["owner_scale"]
        ),
    }
    assert result["runtime"]["versions"] == {
        "namisync": VERSION,
        "pywebview": "6.2.1",
        "pythonnet": "3.2.1",
    }
    assert Path(result["runtime"]["executable"]).resolve().is_relative_to(
        installed.root.resolve()
    )
    assert Path(result["runtime"]["namisync_file"]).resolve().is_relative_to(
        installed.root.resolve()
    )
    assert result["dispatcher_type"] == (
        "namisync.interfaces.web.bridge.BridgeDispatcher"
    )
    assert result["production_command_names"] == list(SORTED_COMMAND_NAMES)
    assert result["combined_mapping_type"] == "mappingproxy"
    assert result["combined_command_names"] == sorted(
        [*result["production_command_names"], "test_report"]
    )
    expected_theme = component_gallery_child._EXPECTED_THEME[mode]
    assert result["seeded_cosmetic"] == {
        "section": "appearance",
        "value_version": 1,
        "revision": 1,
        "dirty": True,
        "value": {"theme": expected_theme},
        "disposition": "applied",
    }
    assert result["native_initial_cosmetic"] == {
        "section": "appearance",
        "value_version": 1,
        "revision": 1,
        "dirty": True,
        "value": {"theme": expected_theme},
    }
    assert result["initial_background_color"] == (
        "#1F1F1F" if expected_theme == "dark" else "#F5F5F5"
    )
    assert (
        result["report"]["cosmetic"]["initial"]["revision"]
        == 1
    )
    assert result["report"]["cosmetic"]["initial"]["value"] == {
        "theme": expected_theme
    }
    assert result["report"]["cosmetic"]["replacement"][
        "disposition"
    ] == "noop"
    assert result["report"]["cosmetic"]["selector"] == {
        "initial_value": expected_theme,
        "initial_disabled": False,
        "change_immediate_value": expected_theme,
        "change_immediate_disabled": True,
        "change_settled_value": (
            "light" if expected_theme == "dark" else "dark"
        ),
        "change_settled_disabled": False,
        "restore_immediate_value": (
            "light" if expected_theme == "dark" else "dark"
        ),
        "restore_immediate_disabled": True,
        "final_value": expected_theme,
        "final_disabled": False,
    }
    assert result["report"]["cosmetic"]["page_theme"] == expected_theme
    trusted = urlsplit(result["trusted_url"])
    assert trusted.scheme == "http"
    assert trusted.hostname in {"127.0.0.1", "localhost"}
    assert trusted.port not in {None, 80}
    assert trusted.path.endswith("/index.html")
    assert result["pseudo_state_count"] == len(
        component_gallery_child._expected_pseudo_targets(mode)
    )
    return result




def _assert_installed_assets(evidence: _GalleryEvidence) -> None:
    light = evidence.result("light")
    wheel = evidence.installed.wheel
    with zipfile.ZipFile(wheel) as archive:
        names = set(archive.namelist())
        assert not any("component_gallery" in name for name in names)
        assert not any(name.rsplit("/", 1)[-1] == "gallery.js" for name in names)
        assert all(
            marker not in archive.read(name)
            for marker in _TEST_ONLY_MARKERS
            for name in names
            if not name.endswith("/")
        )
        for mode, result in evidence.results.items():
            del mode
            for name in _ASSET_NAMES:
                record = result["installed_assets"][name]
                content = base64.b64decode(record["bytes_b64"], validate=True)
                member = f"namisync/interfaces/web/assets/{name}"
                assert member in names
                assert content == archive.read(member)
                assert hashlib.sha256(content).hexdigest() == record["sha256"]
                assert Path(record["path"]).resolve().is_relative_to(
                    evidence.installed.root.resolve()
                )
    first = light["installed_assets"]
    for result in evidence.results.values():
        for name in _ASSET_NAMES:
            assert result["installed_assets"][name]["bytes_b64"] == first[name][
                "bytes_b64"
            ]
    index = base64.b64decode(first["index.html"]["bytes_b64"]).decode("utf-8")
    assert 'href="/tokens.css"' in index
    assert 'href="/components.css"' in index
    assert index.index('href="/tokens.css"') < index.index(
        'href="/components.css"'
    )


def _assert_semantic_channels(report: dict[str, object]) -> None:
    forced = report["media"]["forced"]
    theme = "dark" if report["media"]["dark"] else "light"
    accent_fill = report["control_contract"]["accent"]["fill"]
    system_colors = report["icons"]["system_colors"]
    for channel, expected in (
        ("lifecycles", _LIFECYCLE_CASES),
        ("intents", _INTENT_CASES),
    ):
        rows = report[channel]
        assert {row["key"] for row in rows} == set(expected)
        assert len(rows) == len(expected)
        for row in rows:
            hue, form = expected[row["key"]]
            assert (row["hue"], row["form"], row["rendered_form"]) == (
                hue,
                form,
                form,
            )
            assert row["aliases_consumed"] is True
            assert row["foreground"] == row["alias_foreground"]
            assert row["background"] == row["alias_background"]
            assert row["indicator"] == row["alias_indicator"]
            assert row["shape_color"] == row["indicator"]
            assert row["icon_color"] == row["foreground"]
            assert not _painted_border(
                row["border_width"], row["border_style"]
            )
            if form == "fill":
                assert row["height"] == pytest.approx(18.0, abs=0.5)
                assert _opaque_color(row["background"])
                _assert_filled_semantic_colors(
                    theme=theme,
                    hue=hue,
                    foreground=row["foreground"],
                    background=row["background"],
                    forced=forced,
                    system_colors=system_colors,
                )
                continue

            assert not _opaque_color(row["background"])
            if forced:
                assert row["foreground"] == system_colors["CanvasText"]
                assert _contrast(
                    row["foreground"], system_colors["Canvas"]
                ) >= 4.5
            elif hue == "accent":
                assert row["foreground"] == accent_fill
                assert _contrast(
                    row["foreground"], _THEME_CANVAS_RGB[theme]
                ) >= 4.5
            elif hue in _MAIN_HUE_RGB:
                assert row["foreground"] == _expected_hue_text(theme, hue)
                _assert_main_text_contrast(
                    theme,
                    hue,
                    row["foreground"],
                    _THEME_CANVAS_RGB[theme],
                )
            else:
                assert hue == "neutral"
                assert _contrast(
                    row["foreground"], _THEME_CANVAS_RGB[theme]
                ) >= 4.5


def _assert_lifecycle_progress(report: dict[str, object]) -> None:
    rows = report["lifecycle_progress"]
    expected = component_gallery_child._LIFECYCLE_PROGRESS_CASES
    assert {row["case"] for row in rows} == set(expected)
    assert len(rows) == len(expected)
    by_case = {row["case"]: row for row in rows}
    lifecycles = {row["key"]: row for row in report["lifecycles"]}
    forced = report["media"]["forced"]
    reduced = report["media"]["reduced"]
    system_colors = report["icons"]["system_colors"]
    accent_fill = report["control_contract"]["accent"]["fill"]
    for case, (lifecycle, hue, frozen) in expected.items():
        row = by_case[case]
        assert (row["lifecycle"], row["hue"]) == (lifecycle, hue)
        assert row["expected_frozen"] is frozen
        assert row["motion_frozen"] is (frozen or reduced)
        assert row["track_background"] != row["fill_background"]
        if not forced:
            assert _color_alpha(row["track_background"]) == pytest.approx(
                (0x0F if report["media"]["dark"] else 0xB3) / 0xFF,
                abs=0.002,
            )
        if forced:
            assert row["track_background"] == system_colors["Canvas"]
            assert row["fill_background"] == system_colors["Highlight"]
        elif hue == "accent":
            assert row["fill_background"] == accent_fill
        elif hue == "yellow":
            assert row["fill_background"] == _MAIN_HUE_RGB["yellow"]
        else:
            assert hue == "neutral"
            assert row["fill_background"] == lifecycles["canceled"]["foreground"]
        if reduced:
            assert row["animation_name"] == "none"
        else:
            assert row["animation_name"] == "nami-progress-indeterminate"
            assert row["animation_iteration_count"] == "infinite"
            assert _maximum_duration_ms(row["animation_duration"]) > 0
            assert row["animation_play_state"] == (
                "paused" if frozen else "running"
            )
    if not forced:
        assert by_case["running"]["fill_background"] == (
            by_case["resumed"]["fill_background"]
        )
        assert by_case["paused"]["fill_background"] == _MAIN_HUE_RGB["yellow"]
        assert by_case["canceled"]["fill_background"] not in {
            accent_fill,
            _MAIN_HUE_RGB["yellow"],
        }


def _assert_main_text_contrast(
    theme: str,
    hue: str,
    foreground: str,
    background: str,
) -> None:
    ratio = _contrast(foreground, background)
    if (theme, hue) in _MAIN_TEXT_CONTRAST_EXCEPTIONS:
        # Main hues intentionally retain class identity as ordinary text. Their
        # icon, shape, and visible cue carry the redundant non-color channel.
        assert 1.0 < ratio < 4.5
    else:
        assert ratio >= 4.5


def _expected_hue_text(theme: str, hue: str) -> str:
    if hue == "purple":
        return _PURPLE_TEXT_RGB[theme]
    return _MAIN_HUE_RGB[hue]


def _assert_filled_semantic_colors(
    *,
    theme: str,
    hue: str,
    foreground: str,
    background: str,
    forced: bool,
    system_colors: dict[str, str],
) -> None:
    if forced:
        assert background == system_colors["Highlight"]
        assert foreground == system_colors["HighlightText"]
        return
    if hue in _BADGE_BACKGROUND_RGB[theme]:
        assert background == _BADGE_BACKGROUND_RGB[theme][hue]
        assert foreground == _BADGE_FOREGROUND_RGB[theme][hue]
        assert _contrast(foreground, background) >= 4.5
        return
    assert hue == "neutral"
    assert _contrast(foreground, background) >= 4.5


def _assert_inline_row_progress(
    row: dict[str, object],
    *,
    expected_value: float,
    forced: bool,
    system_colors: dict[str, str],
    accent_fill: str,
) -> None:
    assert row["primary_form"] == "progress"
    assert row["primary_height"] == pytest.approx(4.0, abs=0.5)
    assert row["primary_cell_padding_left"] == pytest.approx(8.0, abs=0.25)
    assert row["primary_cell_padding_right"] == pytest.approx(8.0, abs=0.25)
    assert (
        row["primary_width"]
        + row["primary_cell_padding_left"]
        + row["primary_cell_padding_right"]
    ) == pytest.approx(row["primary_cell_width"], abs=0.5)
    assert row["primary_progress_value"] == pytest.approx(expected_value)
    assert row["primary_progress_bar_width"] / row["primary_width"] * 100 == (
        pytest.approx(expected_value, abs=0.5)
    )
    assert row["primary_progress_track"] != row["primary_progress_fill"]
    assert not _opaque_color(row["primary_background"])
    if forced:
        assert row["primary_progress_track"] == system_colors["Canvas"]
        assert row["primary_progress_fill"] == system_colors["Highlight"]
    else:
        assert row["primary_progress_fill"] == accent_fill


def _assert_plan_list_evidence(
    evidence: dict[str, object],
    *,
    forced: bool,
    system_colors: dict[str, str],
    theme: str,
) -> None:
    expected_order = (
        "plain",
        "mkdir",
        "copy",
        "update",
        "copying",
        "completed",
        "completed_noop",
        "skipped",
        "capacity",
        "move",
        "move_update",
        "recase",
        "trash",
        "delete",
        "noop",
        "error",
        "unsupported",
        "blocked",
    )
    rows = _assert_file_list_evidence(
        evidence,
        expected_order=expected_order,
        expected_headers=[
            "",
            "Name",
            "Action",
            "Checksum",
            "Size",
            "Modified",
            "Notes",
        ],
        forced=forced,
        system_colors=system_colors,
    )
    assert tuple(row["case"] for row in rows) == expected_order
    by_case = {row["case"]: row for row in rows}
    assert set(by_case) == _PLAN_ROW_CASE_KEYS
    assert {
        case: (
            row["primary_tone"],
            row["primary_key"],
            row["primary_form"],
        )
        for case, row in by_case.items()
    } == {
        "plain": ("", "", ""),
        "copying": ("lifecycle", "executing", "progress"),
        "completed": ("lifecycle", "completed", "text"),
        "completed_noop": ("lifecycle", "completed", "text"),
        "skipped": ("lifecycle", "skipped", "text"),
        "capacity": ("lifecycle", "capacity", "fill"),
        **{
            key: ("intent", key, form)
            for key, (_hue, form) in _INTENT_CASES.items()
        },
    }
    assert by_case["mkdir"]["folder"] is True
    assert by_case["copy"]["folder"] is False
    assert by_case["copy"]["depth"] > by_case["mkdir"]["depth"]
    assert (
        by_case["copy"]["name_padding_left"]
        > by_case["mkdir"]["name_padding_left"]
    )
    assert by_case["copy"]["name"] == "DSC_1000.jpeg"
    assert by_case["update"]["name"] == "DSC_1001.jpeg"
    assert "\\" not in by_case["copy"]["name"]
    assert by_case["mkdir"]["checkbox_indeterminate"] is True
    assert by_case["mkdir"]["checkbox_aria_checked"] == "mixed"
    assert by_case["mkdir"]["expanded"] == "true"
    assert by_case["error"]["checkbox_disabled"] is True
    assert by_case["unsupported"]["checkbox_disabled"] is True
    assert by_case["blocked"]["checkbox_disabled"] is True
    assert by_case["completed_noop"]["primary"] == "Completed"
    assert by_case["skipped"]["primary"] == "Skipped"
    assert by_case["skipped"]["primary_foreground"] == by_case["noop"]["primary_foreground"]

    for row in rows:
        assert row["secondary"] == "—" or len(row["secondary"]) == 8
        assert row["secondary_tone"] == ""
        assert row["secondary_key"] == ""
        assert row["secondary_color"] == row["secondary_alias_color"]
        assert _contrast(row["secondary_color"], row["background"]) >= 4.5
        if row["primary_tone"] == "":
            assert row["primary_form"] == ""
            assert not _opaque_color(row["primary_background"])
            assert _contrast(
                row["primary_foreground"], row["background"]
            ) >= 4.5
            continue
        if row["primary_form"] == "progress":
            _assert_inline_row_progress(
                row,
                expected_value=42.0,
                forced=forced,
                system_colors=system_colors,
                accent_fill=row["primary_alias_foreground"],
            )
            continue
        hue, form = (
            ("neutral", "text") if row["primary_key"] == "skipped" else _LIFECYCLE_CASES[row["primary_key"]]
            if row["primary_tone"] == "lifecycle"
            else _INTENT_CASES[row["primary_key"]]
        )
        assert row["primary_form"] == form
        if forced and form != "fill":
            assert not _opaque_color(row["primary_background"])
            assert row["primary_foreground"] == system_colors["CanvasText"]
        elif form == "fill":
            _assert_filled_semantic_colors(
                theme=theme,
                hue=hue,
                foreground=row["primary_foreground"],
                background=row["primary_background"],
                forced=forced,
                system_colors=system_colors,
            )
        else:
            assert not _opaque_color(row["primary_background"])
            if hue in _MAIN_HUE_RGB:
                assert row["primary_foreground"] == _expected_hue_text(theme, hue)
                _assert_main_text_contrast(
                    theme,
                    hue,
                    row["primary_foreground"],
                    row["background"],
                )
            else:
                assert _contrast(
                    row["primary_foreground"], row["background"]
                ) >= 4.5
        if form == "fill":
            assert row["primary_height"] == pytest.approx(18.0, abs=0.5)


def _assert_integrity_list_evidence(
    evidence: dict[str, object],
    *,
    forced: bool,
    system_colors: dict[str, str],
    theme: str,
) -> None:
    expected_order = (
        "folder",
        "verified",
        "baselined",
        "verifying",
        "completed",
        "unverified",
        "modified",
        "reappeared",
        "unsupported",
        "canceled",
        "missing",
        "mismatched",
        "error",
    )
    rows = _assert_file_list_evidence(
        evidence,
        expected_order=expected_order,
        expected_headers=["", "Filename", "Presence", "Checksum", "Size", "Modified", "Notes"],
        forced=forced,
        system_colors=system_colors,
    )
    by_case = {row["case"]: row for row in rows}
    assert set(by_case) == _INTEGRITY_ROW_CASE_KEYS
    assert by_case["folder"]["checkbox_indeterminate"] is True
    assert by_case["folder"]["checkbox_aria_checked"] == "mixed"
    assert by_case["verified"]["name"] == "report.pdf"
    assert by_case["baselined"]["name"] == "draft.docx"
    assert by_case["verified"]["depth"] > by_case["folder"]["depth"]
    assert by_case["baselined"]["depth"] > by_case["folder"]["depth"]
    assert (
        by_case["reappeared"]["primary_tone"],
        by_case["reappeared"]["primary_key"],
        by_case["reappeared"]["primary_form"],
    ) == ("integrity", "reappeared", "fill")
    for row in rows:
        if row["case"] == "folder":
            tone, key = "integrity", "unverified"
        elif row["case"] in {"verifying", "completed"}:
            tone, key = "lifecycle", row["case"]
        else:
            tone, key = "integrity", row["case"]
        hue, form = (
            _LIFECYCLE_CASES[key]
            if tone == "lifecycle"
            else _INTEGRITY_CASES[key]
        )
        if row["case"] == "verifying":
            form = "progress"
        assert (row["primary_tone"], row["primary_key"]) == (tone, key)
        assert row["primary_form"] == form
        assert row["secondary_tone"] == ""
        assert row["secondary_key"] == ""
        assert row["secondary"] == "—" or len(row["secondary"]) == 8
        if form == "progress":
            _assert_inline_row_progress(
                row,
                expected_value=67.0,
                forced=forced,
                system_colors=system_colors,
                accent_fill=row["primary_alias_foreground"],
            )
        elif forced and form != "fill":
            assert not _opaque_color(row["primary_background"])
            assert row["primary_foreground"] == system_colors["CanvasText"]
        elif form == "fill":
            _assert_filled_semantic_colors(
                theme=theme,
                hue=hue,
                foreground=row["primary_foreground"],
                background=row["primary_background"],
                forced=forced,
                system_colors=system_colors,
            )
        else:
            assert not _opaque_color(row["primary_background"])
            if hue in _MAIN_HUE_RGB:
                assert row["primary_foreground"] == _expected_hue_text(theme, hue)
                _assert_main_text_contrast(
                    theme,
                    hue,
                    row["primary_foreground"],
                    row["background"],
                )
            else:
                assert _contrast(
                    row["primary_foreground"], row["background"]
                ) >= 4.5
        assert row["secondary_color"] == row["secondary_alias_color"]
        assert _contrast(row["secondary_color"], row["background"]) >= 4.5
        if form == "fill":
            assert row["primary_height"] == pytest.approx(18.0, abs=0.5)


def _assert_file_list_evidence(
    evidence: dict[str, object],
    *,
    expected_order: tuple[str, ...],
    expected_headers: list[str],
    forced: bool,
    system_colors: dict[str, str],
) -> list[dict[str, object]]:
    assert evidence["table_role"] is None
    assert evidence["header_role"] is None
    assert evidence["body_role"] == "tree"
    assert evidence["gallery_uses_work_area"] is True
    assert evidence["gallery_fills_work_area"] is True
    assert evidence["collapse_hides_children"] is True
    assert evidence["collapse_restores_children"] is True
    assert evidence["child_selection_selects_folder"] is True
    assert evidence["child_selection_restores_mixed"] is True
    assert evidence["master_initially_mixed"] is True
    assert evidence["master_selects_all"] is True
    assert evidence["master_deselects_all"] is True
    assert evidence["master_label"].startswith("Select all ")
    column_count = len(expected_headers)
    assert evidence["resize_handle_count"] == column_count - 1
    assert evidence["resize_handle_columns"] == (
        ["selection", "name", "primary", "secondary", "size"]
        if column_count == 7
        else ["selection", "name", "size", "primary", "secondary"]
    ) + (["modified"] if column_count == 7 else [])
    assert evidence["resize_handle_roles"] == ["separator"] * (column_count - 1)
    assert all(
        label.startswith("Resize ")
        for label in evidence["resize_handle_labels"]
    )
    assert evidence["notes_resizer_absent"] is True
    assert evidence["initial_layout_frozen"] is False
    assert evidence["normal_columns_align"] is True
    assert evidence["frozen_layout_active"] is True
    initial_widths = evidence["initial_column_widths"]
    initial_lefts = evidence["initial_column_lefts"]
    frozen_widths = evidence["frozen_column_widths"]
    frozen_lefts = evidence["frozen_column_lefts"]
    assert frozen_widths == pytest.approx(initial_widths, abs=0.5)
    assert frozen_lefts == pytest.approx(initial_lefts, abs=0.5)
    assert evidence["frozen_right"] == pytest.approx(
        evidence["initial_right"],
        abs=0.5,
    )

    pointer_widths = evidence["pointer_column_widths"]
    pointer_lefts = evidence["pointer_column_lefts"]
    pointer_delta = evidence["column_resize_delta"]
    assert -8.5 <= evidence["requested_pointer_delta"] < -0.5
    assert evidence["column_resize_changes_width"] is True
    assert evidence["resized_columns_align"] is True
    assert -8.5 <= pointer_delta < -0.5
    assert pointer_widths[1] - frozen_widths[1] == pytest.approx(
        pointer_delta,
        abs=0.5,
    )
    assert evidence["column_notes_delta"] == pytest.approx(
        -pointer_delta,
        abs=0.5,
    )
    notes_index = column_count - 1
    assert pointer_widths[notes_index] - frozen_widths[notes_index] == pytest.approx(
        -pointer_delta,
        abs=0.5,
    )
    for index in (0, 2, 3, 4) + ((5,) if column_count == 7 else ()):
        assert pointer_widths[index] == pytest.approx(
            frozen_widths[index],
            abs=0.5,
        )
    assert pointer_lefts[:2] == pytest.approx(frozen_lefts[:2], abs=0.5)
    for index in range(2, column_count):
        assert pointer_lefts[index] - frozen_lefts[index] == pytest.approx(
            pointer_delta,
            abs=0.5,
        )
    assert evidence["pointer_right"] == pytest.approx(
        evidence["frozen_right"],
        abs=0.5,
    )

    keyboard_widths = evidence["keyboard_column_widths"]
    keyboard_lefts = evidence["keyboard_column_lefts"]
    keyboard_delta = evidence["keyboard_resize_delta"]
    assert 0.5 < keyboard_delta <= 8.5
    assert keyboard_widths[0] - pointer_widths[0] == pytest.approx(
        keyboard_delta,
        abs=0.5,
    )
    assert evidence["keyboard_notes_delta"] == pytest.approx(
        -keyboard_delta,
        abs=0.5,
    )
    assert keyboard_widths[notes_index] - pointer_widths[notes_index] == pytest.approx(
        -keyboard_delta,
        abs=0.5,
    )
    for index in (1, 2, 3, 4):
        assert keyboard_widths[index] == pytest.approx(
            pointer_widths[index],
            abs=0.5,
        )
    assert keyboard_lefts[0] == pytest.approx(pointer_lefts[0], abs=0.5)
    for index in (1, 2, 3, 4, 5):
        assert keyboard_lefts[index] - pointer_lefts[index] == pytest.approx(
            keyboard_delta,
            abs=0.5,
        )
    assert evidence["keyboard_right"] == pytest.approx(
        evidence["pointer_right"],
        abs=0.5,
    )

    viewport_widths = evidence["viewport_narrow_widths"]
    restored_widths = evidence["viewport_restored_widths"]
    viewport_delta = evidence["viewport_resize_amount"]
    assert viewport_delta > 0
    assert viewport_widths[1] - keyboard_widths[1] == pytest.approx(
        -viewport_delta,
        abs=0.75,
    )
    for index in (0, 2, 3, 4, 5):
        assert viewport_widths[index] == pytest.approx(
            keyboard_widths[index],
            abs=0.5,
        )
    assert evidence["viewport_narrow_right_span"] == pytest.approx(
        evidence["viewport_narrow_list_width"]
        - evidence["header_inline_gutter_width"],
        abs=0.75,
    )
    assert evidence["narrow_columns_align"] is True
    assert restored_widths == pytest.approx(keyboard_widths, abs=0.5)
    assert evidence["viewport_restored_right"] == pytest.approx(
        evidence["keyboard_right"],
        abs=0.5,
    )

    notes_minimum_widths = evidence["notes_minimum_widths"]
    name_minimum_widths = evidence["name_minimum_widths"]
    assert notes_minimum_widths[notes_index] == pytest.approx(
        evidence["notes_minimum"],
        abs=0.5,
    )
    assert name_minimum_widths[1] == pytest.approx(
        evidence["name_minimum"],
        abs=0.5,
    )
    for index in (0, 2, 3, 4):
        assert name_minimum_widths[index] == pytest.approx(
            keyboard_widths[index],
            abs=0.5,
        )
    assert evidence["constrained_column_widths"] == pytest.approx(
        name_minimum_widths,
        abs=0.5,
    )
    assert evidence["constrained_grid_width"] >= (
        sum(evidence["constrained_column_widths"]) - 0.75
    )
    assert evidence["constrained_right_span"] == pytest.approx(
        evidence["scroll_width"] - evidence["header_inline_gutter_width"],
        abs=1.0,
    )
    assert evidence["constrained_columns_align"] is True
    assert _contrast(
        evidence["header_foreground"], evidence["header_background"]
    ) >= 4.5
    if forced:
        assert evidence["header_foreground"] == system_colors["HighlightText"]
        assert evidence["header_background"] == system_colors["Highlight"]
    assert evidence["header_texts"] == expected_headers
    # The header has no table roles: a sort button names its column and its
    # direction, and nothing carries aria-sort.
    assert evidence["header_cell_roles"] == [None] * column_count
    assert evidence["sort_button_labels"] == [f"{expected_headers[1]}, sorted ascending", None, None]
    assert evidence["sort_button_pressed"] == ["true", "false", "false"]
    assert evidence["aria_sort_count"] == 0
    assert evidence["column_count"] == column_count
    assert evidence["row_count"] == len(expected_order)
    assert evidence["body_child_count"] == len(expected_order) + 2
    assert evidence["checkbox_count"] == len(expected_order)
    assert evidence["body_ends_at_last_row"] is True
    assert evidence["body_height_matches_rows"] is True
    assert evidence["vertical_body_overflows"] is True
    assert evidence["vertical_columns_align"] is True
    assert evidence["vertical_body_below_header"] is True
    assert evidence["vertical_header_client_width"] == evidence["vertical_body_client_width"]
    assert evidence["header_inline_gutter_width"] == evidence["body_inline_gutter_width"]
    assert evidence["header_inline_gutter_width"] >= 0
    assert evidence["empty_header_client_width"] == evidence["vertical_header_client_width"]
    assert evidence["empty_body_client_width"] == evidence["vertical_body_client_width"]
    assert evidence["header_scrollbar_width"] == evidence["body_scrollbar_width"]
    if not forced:
        assert evidence["header_scrollbar_width"] == "10px"
    assert evidence["header_scrollbar_gutter"] == "stable"
    assert evidence["body_scrollbar_gutter"] == "stable"
    assert evidence["outer_scroll_amount"] > 0
    assert evidence["scroll_header_delta"] == pytest.approx(
        -evidence["outer_scroll_amount"], abs=0.75
    )
    assert evidence["scroll_body_delta"] == pytest.approx(
        -evidence["outer_scroll_amount"], abs=0.75
    )
    assert evidence["inner_horizontal_scroll_lefts"] == [0, 0]
    assert evidence["max_scroll_header_right"] == pytest.approx(
        evidence["max_scroll_body_right"], abs=0.75
    )
    assert evidence["max_scroll_header_right"] <= (
        evidence["max_scroll_viewport_right"] + 0.75
    )
    assert evidence["max_scroll_header_right"] <= (
        evidence["max_scroll_header_content_right"] + 0.75
    )
    assert evidence["max_scroll_body_right"] <= (
        evidence["max_scroll_body_content_right"] + 0.75
    )
    assert evidence["horizontal_overflow"] is True
    assert evidence["overflow_x"] == "auto"
    assert evidence["scroll_width"] > evidence["client_width"] > 0
    rows = evidence["rows"]
    assert tuple(row["case"] for row in rows) == expected_order
    expected_columns = rows[0]["column_lefts"]
    for row in rows:
        assert row["role"] == "treeitem"
        assert row["cell_roles"] == [None] * column_count
        assert row["checkbox_label"]
        assert row["name"]
        assert row["size"]
        assert row["primary"]
        assert row["secondary"]
        assert row["notes"]
        assert row["checkbox_width"] == pytest.approx(16.0, abs=0.5)
        assert row["checkbox_height"] == pytest.approx(16.0, abs=0.5)
        assert row["row_height"] == pytest.approx(24.0, abs=0.5)
        assert row["font_size"] == pytest.approx(12.0, abs=0.25)
        assert row["primary_height"] > 0
        assert row["primary_foreground"] == row["primary_alias_foreground"]
        assert row["primary_background"] == row["primary_alias_background"]
        assert row["cells_transparent"] is True
        assert all(
            not _opaque_color(background)
            for background in row["cell_backgrounds"]
        )
        assert row["column_lefts"] == pytest.approx(expected_columns, abs=0.5)
    if not forced:
        odd_backgrounds = {row["background"] for row in rows[::2]}
        even_backgrounds = {row["background"] for row in rows[1::2]}
        assert len(odd_backgrounds) == 1
        assert len(even_backgrounds) == 1
        assert odd_backgrounds != even_backgrounds
    return rows


def _assert_diagnostic_layout(diagnostic_layout: list[dict[str, object]]) -> None:
    assert [case["case"] for case in diagnostic_layout] == [
        "default-folded-empty", "default-folded-populated",
        "default-expanded-empty", "default-expanded-populated",
        "minimum-folded-empty", "minimum-folded-populated",
        "minimum-expanded-empty", "minimum-expanded-populated",
    ]
    assert [case["block_size"] for case in diagnostic_layout[:4]] == [640] * 4
    assert all(0 < case["block_size"] < 640 for case in diagnostic_layout[4:])
    assert [case["logical_rows"] for case in diagnostic_layout] == [0, 1000] * 4
    assert [case["loaded_rows"] for case in diagnostic_layout] == [0, 64] * 4
    for case in diagnostic_layout:
        assert case["expanded"] is ("-expanded-" in case["case"])
        assert case["populated"] is case["case"].endswith("-populated")
        assert case["visible_count"] == (2 if case["expanded"] else 0)
        assert case["row_height"] == pytest.approx(24, abs=0.5)
        for field in (
            "disclosure_matches", "diagnostics_visible", "rows_overflow",
            "scroll_advanced", "window_requested", "window_adopted",
            "viewport_bounded", "stale_facts_cleared", "header_aligned",
            "whole_row_reachable", "both_columns_reachable",
            "collapse_focus_restored", "table_state_preserved", "root_fits",
            "table_usable", "hidden_descendant_exempt",
            "visible_collapsed_rejected", "no_horizontal_control_clipping",
            "cardinality_exact", "issues_content_reachable",
            "trash_content_reachable", "detail_content_reachable",
            "issues_keyboard_reachable", "trash_keyboard_reachable",
            "detail_keyboard_reachable", "readable_body",
            "disclosure_reachable", "row_activation_reachable",
            "placeholder_present", "detail_matches_focused_row",
            "title_action_aligned", "status_details_same_row", "completion_local",
            "rail_aligned",
        ):
            assert case[field] is True, f'{case["case"]}.{field}'
        folded, expanded_widths = case["central_widths"]
        assert folded == pytest.approx([folded[0]] * 3, abs=1)
        assert expanded_widths == pytest.approx([expanded_widths[0]] * 3, abs=1)
        assert folded[0] > expanded_widths[0] > 0
        for observations in case["header_scroll_observations"]:
            _scroll, left, right, viewport_left, viewport_right = observations[10:]
            assert right > left >= viewport_left - 1
            assert right <= viewport_right + 1
        default_rail, rail = case["rail_widths"]
        assert 0 < rail <= 18 * case["rem_size"] + 1
        if case["case"].startswith("minimum"):
            assert rail < default_rail
        if case["expanded"]:
            header, summary, table, pane, global_card, item_card = case["details_rectangles"]
            assert pane[1] == pytest.approx(header[1], abs=1)
            assert pane[3] == pytest.approx(table[3], abs=1)
            assert 0 < pane[2] - pane[0] <= 20 * case["rem_size"] + 1
            assert pane[0] > max(header[2], summary[2], table[2])
            assert global_card[1] == pytest.approx(pane[1], abs=1)
            assert item_card[3] == pytest.approx(pane[3], abs=1)
            assert global_card[3] < item_card[1]
            assert global_card[0] == pytest.approx(item_card[0], abs=1)
            assert global_card[2] == pytest.approx(item_card[2], abs=1)
            assert item_card[3] - item_card[1] == pytest.approx(
                (global_card[3] - global_card[1]) * 2, abs=1,
            )
            if case["populated"]:
                issue_height, issue_scroll, trash_height, trash_scroll, issue_end, trash_start = case["global_content_rows"]
                assert issue_height > 0 and issue_height >= issue_scroll - 1
                assert trash_height > 0 and trash_height >= trash_scroll - 1
                assert issue_end <= trash_start
                before, global_scroll, item_scroll = case["card_scroll_positions"]
                assert global_scroll[0] > before[0]
                assert global_scroll[1:] == before[1:]
                assert item_scroll[1] > global_scroll[1]
                assert [item_scroll[i] for i in (0, 2, 3)] == [global_scroll[i] for i in (0, 2, 3)]


def _inventory_reference_case(name: str) -> str:
    return {"acknowledged": "missing", "reappeared-mismatch": "mismatched", "child": "verified",
            "notice": "unverified", "partial": "folder", "overflow": "folder"}.get(name, name)


def _inventory_panel_sample() -> dict[str, object]:
    cases = ("verified", "unverified", "modified", "reappeared", "unsupported", "missing", "mismatched",
             "acknowledged", "reappeared-mismatch", "folder", "child", "notice", "partial", "overflow")
    texts = ("Verified", "Unverified", "Modified", "Reappeared", "Unsupported", "Missing", "Mismatch",
             "Missing", "Mismatch", "", "Verified", "Notice", "", "")
    first_widths = [32.0, 272.0, 128.0, 112.0, 80.0, 112.0, 264.0]
    grown_widths = [32.0, 472.0, 128.0, 112.0, 80.0, 112.0, 264.0]
    manual_before = [32.0, 464.0, 128.0, 112.0, 80.0, 112.0, 272.0]
    pointer_before = [32.0, 464.0, 128.0, 112.0, 80.0, 112.0, 272.0]
    pointer_after = [32.0, 464.0, 128.0, 112.0, 88.0, 112.0, 264.0]
    clamped = [32.0, 504.0, 128.0, 112.0, 88.0, 112.0, 224.0]
    narrow = [32.0, 192.0, 128.0, 112.0, 88.0, 112.0, 224.0]
    positions = [sum(first_widths[:index]) for index in range(8)]
    typography = {}
    for name in ("header", "name", "folder", "presence", "checksum", "size", "modified", "notes"):
        style = ["Cascadia Mono" if name == "checksum" else "Segoe UI Variable", "12px",
                 "600" if name in {"header", "folder", "presence"} else "400", "16px", "rgb(0, 0, 0)"]
        typography[name] = [style, style.copy()]
    return {
        "headers": ["", "Filename", "Presence", "Checksum", "Size", "Modified", "Notes"], "checkbox_count": 65,
        "selected_state": {"stable_columns": True, "plan_accent": True, "inventory_accent": True, "plan_interactive": True, "inventory_interactive": True},
        "reload_actions_top": [True, True],
        "toolbar": {"order": ["inventory-refresh", "inventory-baseline", "inventory-baseline-menu", "inventory-verify"],
                    "labels": ["", "Baseline", "", "Verify"],
                    "names": ["Refresh inventory", "Baseline", "More baseline actions", "Verify"],
                    "primary": [False, False, False, True],
                    "rectangles": [[500, 0, 532, 32], [540, 0, 620, 32], [619, 0, 651, 32], [659, 0, 729, 32]],
                    "selected_refresh_absent": True, "refresh_glyph": "arrow_clockwise_16_regular.svg"},
        "item_progress": {"value":"60", "ratio":0.6, "height":4.0, "row_retained":True,
                          "focus_retained":True, "notes_clear":True, "result_in_presence":True},
        "switcher": [{"text": "Sync", "selected": "false", "disabled": True},
                     {"text": "Integrity", "selected": "true", "disabled": False}],
        "labels": [{"case": name, "text": text, "foreground": "rgb(0, 0, 0)",
                    "background": "rgba(0, 0, 0, 0)", "height": 18.0}
                   for name, text in zip(cases, texts, strict=True)],
        "checksum": {"text": "01234567", "title": "Stored baseline checksum: 0123456789abcdef0123456789abcdef", "absent": "—"},
        "timestamps": {"modified": "1970-01-01 00:00", "subject": "1970-01-01 00:00",
                       "observed": "2026-12-31 23:04", "expected_modified": "1970-01-01 00:00",
                       "expected_observed": "2026-12-31 23:04"},
        "first_widths": first_widths, "row_widths": first_widths.copy(),
        "grown_widths": grown_widths, "manual_before": manual_before, "manual_after": grown_widths.copy(),
        "header_positions": [[positions[index], 100.0, positions[index + 1], 124.0] for index in range(7)],
        "row_positions": [[positions[index], 124.0, positions[index + 1], 148.0] for index in range(7)],
        "status_rectangles": [[0.0, 0.0, 400.0, 32.0], [500.0, 0.0, 920.0, 32.0],
                              [0.0, 40.0, 500.0, 56.0], [0.0, 60.0, 500.0, 76.0], [850.0, 46.0, 920.0, 70.0]],
        "setup_heights": [[74.0, 74.0], [74.0, 74.0]],
        "status": {"single_line": True, "two_detail_lines": True, "loading_same_line": True, "active_animation": "nami-progress-indeterminate",
                   "active_indeterminate": True, "terminal_animation": "none", "terminal_track_visible": True,
                   "track_height": 8.0, "terminal_value": "0%"},
        "scroll_owners": {"outer_x": "auto", "outer_y": "auto", "header_position": "sticky", "body_x": "visible", "body_y": "visible"},
        "tail_geometry": {"header": [0.0, 100.0, 920.0, 124.0], "row": [0.0, 376.0, 920.0, 400.0],
                          "viewport": [0.0, 100.0, 930.0, 410.0], "client_height": 300.0,
                          "scroll_top": 6924.0, "columns_aligned": True},
        "details": {"initially_hidden": True, "expanded": True, "root_height": 640.0, "column_height": 640.0,
                    "root_width": 1200.0, "column_width": 320.0, "global_overflow": "auto", "item_overflow": "auto",
                    "card_rectangles": [[880.0, 0.0, 1200.0, 628 / 3], [880.0, 628 / 3 + 12, 1200.0, 640.0]], "rem_size": 16.0,
                    "placeholder": True, "focus_restored": True,
                    "text_selection": {"card_labels_blocked": True, "detail_exact": True,
                                       "copy_event_exact": True, "editable_input": True, "task_details_selectable": True}},
        "refresh_on_status": True, "root_fits": True, "viewport_height": 300.0,
        "viewport_scroll_height": 7200.0, "adopted_offset": 218, "window_requests": [218], "row_height": 24.0,
        "appearance": {"typography": typography, "zebra": ["rgb(250, 250, 250)", "rgb(255, 255, 255)"],
            "reference_zebra": ["rgb(250, 250, 250)", "rgb(255, 255, 255)"], "transparent_cells": True,
            "checkboxes": [{"disabled": index == 12, "checked": False, "mixed": False,
                            "width": 16.0, "height": 16.0, "background": "rgb(255, 255, 255)",
                            "border": "rgb(128, 128, 128)"} for index in range(65)],
            "reference_checkbox": ["rgb(255, 255, 255)", "rgb(128, 128, 128)"],
            "active_colors": ["rgb(255, 255, 255)", "rgb(0, 0, 0)"],
            "active_node_id": "1",
            "active_text_colors": ["rgb(255, 255, 255)"] * 6,
            "active_filled_presence": {"node_id": "4", "colors": ["rgb(255, 255, 255)", "rgb(0, 0, 0)"]},
            "notes": [""] * 7 + ["Acknowledged", "", "", "", "Cannot read this item.", "Partial size", "Size overflow"],
            "name_indent": [8.0, 24.0],
            "chevrons": [[0.707107, -0.707107, 0.707107, 0.707107, 5.59375, 1.5] * 2,
                         [0.707107, 0.707107, -0.707107, 0.707107, 5.59375, 1.5] * 2]},
        "resizing": {"pointer_before": pointer_before, "pointer_after": pointer_after,
            "notes_minimum": clamped, "clamped_widths": clamped.copy(), "overflow": {
                "client_width": 640.0, "scroll_width": 888.0, "widths": narrow,
                "edges_aligned": True, "last_header_right": 640.0, "last_row_right": 640.0, "viewport_right": 640.0}},
    }


def _assert_inventory_panel(evidence: dict[str, object], integrity: dict[str, object], *, reduced: bool, forced: bool = False,
                            system_colors: dict[str, str] | None = None) -> None:
    assert component_gallery_child._valid_inventory_panel(evidence)
    assert evidence["headers"] == ["", "Filename", "Presence", "Checksum", "Size", "Modified", "Notes"]
    assert evidence["checkbox_count"] == 65
    assert evidence["selected_state"] == {"stable_columns": True, "plan_accent": True, "inventory_accent": True, "plan_interactive": True, "inventory_interactive": True}
    assert evidence["reload_actions_top"] == [True, True]
    toolbar = evidence["toolbar"]
    toolbar_expected = _inventory_panel_sample()["toolbar"]
    for key in ("order", "labels", "names", "primary", "selected_refresh_absent"):
        assert toolbar[key] == toolbar_expected[key], key
    assert "arrow_clockwise_16_regular.svg" in toolbar["refresh_glyph"]
    refresh, baseline, dropdown, verify = toolbar["rectangles"]
    assert refresh[2] <= baseline[0] and dropdown[2] <= verify[0]
    assert dropdown[0] == pytest.approx(baseline[2] - 1, abs=0.5), "split button stays joined"
    assert all(bounds[1] == pytest.approx(refresh[1], abs=0.5) for bounds in (baseline, dropdown, verify))
    item_progress = evidence["item_progress"]
    assert item_progress["value"] == "60"
    assert item_progress["ratio"] == pytest.approx(0.6, abs=0.02)
    assert item_progress["height"] == pytest.approx(4, abs=0.5)
    assert all(item_progress[key] for key in ("row_retained", "focus_retained", "notes_clear", "result_in_presence"))
    assert evidence["switcher"] == [
        {"text": "Sync", "selected": "false", "disabled": True},
        {"text": "Integrity", "selected": "true", "disabled": False},
    ]
    assert evidence["row_widths"] == pytest.approx(evidence["first_widths"], abs=1)
    for header, row in zip(evidence["header_positions"], evidence["row_positions"], strict=True):
        assert [row[0], row[2]] == pytest.approx([header[0], header[2]], abs=1)
    assert evidence["scroll_owners"] == {"outer_x": "auto", "outer_y": "auto", "header_position": "sticky", "body_x": "visible", "body_y": "visible"}
    tail = evidence["tail_geometry"]
    assert tail["scroll_top"] > 0 and tail["columns_aligned"] is True
    assert tail["header"][1] == pytest.approx(tail["viewport"][1], abs=1)
    assert tail["row"][1] >= tail["header"][3] - 1
    assert tail["row"][3] == pytest.approx(tail["viewport"][1] + tail["client_height"], abs=1)
    title, actions, facts, status_line, toggle = evidence["status_rectangles"]
    assert (title[1] + title[3]) / 2 == pytest.approx((actions[1] + actions[3]) / 2, abs=1)
    assert (facts[1] + status_line[3]) / 2 == pytest.approx((toggle[1] + toggle[3]) / 2, abs=1)
    assert status_line[1] >= facts[3]
    assert status_line[0] == pytest.approx(facts[0], abs=1)
    assert title[2] <= actions[0] and max(facts[2], status_line[2]) <= toggle[0]
    for inventory_height, plan_height in evidence["setup_heights"]:
        assert inventory_height == pytest.approx(plan_height, abs=1)
    status = evidence["status"]
    for key in ("single_line", "two_detail_lines", "loading_same_line", "active_indeterminate", "terminal_track_visible"):
        assert status[key] is True
    assert status["active_animation"] == ("none" if reduced else "nami-progress-indeterminate")
    assert status["terminal_animation"] == "none"
    assert status["track_height"] == pytest.approx(8, abs=0.5)
    assert status["terminal_value"] == "0%"
    assert evidence["grown_widths"][1] > evidence["first_widths"][1]
    for index in (0, 2, 3, 4, 5, 6):
        assert evidence["grown_widths"][index] == pytest.approx(evidence["first_widths"][index], abs=1)
    before, after = evidence["manual_before"], evidence["manual_after"]
    assert after[1] - before[1] == pytest.approx(8, abs=1)
    assert before[6] - after[6] == pytest.approx(8, abs=1)
    for index in (0, 2, 3, 4, 5):
        assert after[index] == pytest.approx(before[index], abs=1)
    assert evidence["checksum"] == _inventory_panel_sample()["checksum"]
    timestamps = evidence["timestamps"]
    assert timestamps["modified"] == timestamps["expected_modified"]
    assert timestamps["subject"] == timestamps["expected_modified"]
    assert timestamps["observed"] == timestamps["expected_observed"]
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}", timestamps["modified"])
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}", timestamps["observed"])
    specimen = {row["case"]: row for row in integrity["rows"]}
    appearance = evidence["appearance"]
    assert appearance["active_node_id"] == "1"
    for node_id, row in enumerate(evidence["labels"], start=1):
        reference = specimen[_inventory_reference_case(row["case"])]
        assert bool(row["text"]) == (row["case"] not in {"folder", "partial", "overflow"})
        expected_foreground = (
            system_colors["HighlightText"]
            if forced and str(node_id) == appearance["active_node_id"] and reference["primary_form"] != "fill"
            else reference["primary_foreground"]
        )
        assert row["foreground"] == expected_foreground
        assert row["background"] == reference["primary_background"]
        if reference["primary_form"] == "fill":
            assert row["height"] == pytest.approx(18, abs=0.5)
    assert [row["text"] for row in evidence["labels"]] == [
        "Verified", "Unverified", "Modified", "Reappeared", "Unsupported", "Missing", "Mismatch",
        "Missing", "Mismatch", "", "Verified", "Notice", "", "",
    ]
    assert appearance["active_filled_presence"]["node_id"] == "4"
    if forced:
        assert appearance["active_colors"] == [system_colors["HighlightText"], system_colors["Highlight"]]
        assert _contrast(*appearance["active_colors"]) >= 4.5
        assert appearance["active_text_colors"] == [system_colors["HighlightText"]] * 6
        assert appearance["active_filled_presence"]["colors"] == [system_colors["HighlightText"], system_colors["Highlight"]]
    for name, (actual, reference) in appearance["typography"].items():
        assert actual == reference, (name, actual, reference)
        assert actual[1] == "12px" and actual[3] == "16px"
        assert actual[2] == ("600" if name in {"header", "folder", "presence"} else "400")
    assert appearance["zebra"] == appearance["reference_zebra"]
    assert appearance["transparent_cells"] is True
    assert len(appearance["checkboxes"]) == evidence["checkbox_count"]
    for index, checkbox in enumerate(appearance["checkboxes"]):
        assert checkbox["disabled"] is (index == 12)
        assert not checkbox["checked"] and not checkbox["mixed"]
        assert [checkbox["width"], checkbox["height"]] == pytest.approx([16, 16], abs=0.5)
        if checkbox["disabled"]:
            assert [checkbox["background"], checkbox["border"]] == appearance["reference_checkbox"]
    assert appearance["notes"] == _inventory_panel_sample()["appearance"]["notes"]
    assert appearance["name_indent"] == pytest.approx([8, 24], abs=0.5)
    for index, geometry in enumerate(appearance["chevrons"]):
        assert geometry[:6] == pytest.approx(geometry[6:], abs=0.0001)
        assert geometry[:4] == pytest.approx(
            [0.707107, -0.707107, 0.707107, 0.707107] if index == 0
            else [0.707107, 0.707107, -0.707107, 0.707107], abs=0.0001)
    resizing = evidence["resizing"]
    before, after = resizing["pointer_before"], resizing["pointer_after"]
    assert after[4] - before[4] == pytest.approx(8, abs=1)
    assert before[6] - after[6] == pytest.approx(8, abs=1)
    for index in (0, 1, 2, 3, 5):
        assert after[index] == pytest.approx(before[index], abs=1)
    assert resizing["clamped_widths"] == pytest.approx(resizing["notes_minimum"], abs=1)
    overflow = resizing["overflow"]
    assert overflow["scroll_width"] > overflow["client_width"]
    assert overflow["edges_aligned"] is True
    assert overflow["last_header_right"] == pytest.approx(overflow["last_row_right"], abs=1)
    assert overflow["last_header_right"] <= overflow["viewport_right"] + 1
    for index in (0, 2, 3, 4, 5, 6):
        assert overflow["widths"][index] == pytest.approx(resizing["clamped_widths"][index], abs=1)
    details = evidence["details"]
    for key in ("initially_hidden", "expanded", "placeholder", "focus_restored"):
        assert details[key] is True
    assert all(details["text_selection"].values())
    assert details["column_height"] == pytest.approx(details["root_height"], abs=1)
    assert 0 < details["column_width"] <= min(20 * details["rem_size"], details["root_width"] * 0.4) + 1
    global_card, item_card = details["card_rectangles"]
    assert global_card[3] < item_card[1]
    assert item_card[3] - item_card[1] == pytest.approx(
        (global_card[3] - global_card[1]) * 2, abs=1,
    )
    assert details["global_overflow"] == details["item_overflow"] == "auto"
    assert evidence["refresh_on_status"] is True and evidence["root_fits"] is True
    assert resizing["notes_minimum"][6] == pytest.approx(14 * details["rem_size"], abs=1)
    assert overflow["widths"][1] == pytest.approx(12 * details["rem_size"], abs=1)
    assert 24 <= evidence["viewport_height"] < evidence["viewport_scroll_height"]
    assert evidence["window_requests"] and evidence["adopted_offset"] > 0
    assert evidence["row_height"] == pytest.approx(24, abs=0.5)


def _assert_complete_gallery_matrix(report: dict[str, object]) -> None:
    assert set(report) == {
        "phase",
        "mode",
        "media",
        "cosmetic",
        "lifecycles",
        "intents",
        "controls",
        "lifecycle_progress",
        "control_contract",
        "motion",
        "icons",
    }
    lifecycles = report["lifecycles"]
    intents = report["intents"]
    controls = report["controls"]
    assert {
        row["key"]: (row["hue"], row["form"])
        for row in lifecycles
    } == _LIFECYCLE_CASES
    assert {
        row["key"]: (row["hue"], row["form"])
        for row in intents
    } == _INTENT_CASES
    assert {
        row["case"]: (
            row["lifecycle"],
            row["hue"],
            row["expected_frozen"],
        )
        for row in report["lifecycle_progress"]
    } == component_gallery_child._LIFECYCLE_PROGRESS_CASES
    assert {(row["control"], row["state"]) for row in controls} == {
        (control, state)
        for control in _CONTROL_KEYS
        for state in _CONTROL_STATES
    }
    assert len(lifecycles) == len(_LIFECYCLE_CASES)
    assert len(intents) == len(_INTENT_CASES)
    assert len(controls) == len(_CONTROL_KEYS) * len(_CONTROL_STATES)
    accent = report["control_contract"]["accent"]
    assert set(accent) == {"fill", "fill_hover", "fill_pressed", "foreground"}
    assert all(type(color) is str and color for color in accent.values())
    for row in (*lifecycles, *intents):
        assert row["text"]
        assert row["icon"]
        assert row["shape"]
        assert row["cue"]
        assert row["visible_text"]
        assert row["text"] in row["visible_text"]
        assert row["cue"] in row["visible_text"]
        assert row["shape_content"] not in {"", "none", "normal"}
        assert row["shape_display"] != "none"
        assert row["shape_visibility"] == "visible"
        assert float(row["shape_opacity"]) > 0
        assert row["shape_width"] > 0
        assert row["shape_height"] > 0
        assert row["rendered_form"] == row["form"]
        assert row["aliases_consumed"] is True
        assert row["foreground"] == row["alias_foreground"]
        assert row["background"] == row["alias_background"]
        assert row["indicator"] == row["alias_indicator"]
        assert not _painted_border(row["border_width"], row["border_style"])
        assert not _opaque_color(row["background"]) == (row["form"] == "text")
        if row["form"] == "fill":
            assert row["height"] == pytest.approx(18.0, abs=0.5)
    tri_state = report["control_contract"]["tri_state"]
    assert tri_state["aria_checked"] == "mixed"
    assert tri_state["indeterminate"] is True
    assert tri_state["cue_content"] not in {"", "none", "normal"}
    unchecked_width = _css_pixel_width(tri_state["unchecked_border_width"])
    mixed_width = _css_pixel_width(tri_state["mixed_border_width"])
    assert unchecked_width > 0
    assert mixed_width == pytest.approx(unchecked_width, abs=0.01)
    assert report["control_contract"]["dialog_exit"] == {
        "opened": True,
        "retained_while_closing": True,
        "faded": True,
        "closed": True,
    }
    _assert_about_notices(report["control_contract"]["about_notices"])
    assert report["control_contract"]["confirmation_preview"] == {
        "initially_closed": True,
        "opened_from_button": True,
        "background_inert": True,
        "cancel_closed": True,
        "confirm_closed": True,
        "focus_restored": True,
        "wheel_blocked": True,
    }
    _assert_diagnostic_layout(report["control_contract"]["diagnostic_layout"])
    _assert_inventory_panel(report["control_contract"]["inventory_panel"], report["control_contract"]["integrity_list"],
                            reduced=report["media"]["reduced"], forced=report["media"]["forced"],
                            system_colors=report["icons"]["system_colors"])
    minimum_window = report["control_contract"]["minimum_window"]
    filter_menu = minimum_window["filter_menu"]
    assert all(filter_menu[key] is True for key in (
        "accent_pair", "neutral_pair", "popup_inside", "first_reachable", "end_reachable",
        "internal_scroll_preserved", "resize_closed", "outside_scroll_closed",
    )), filter_menu
    row_menu = minimum_window["row_menu"]
    assert all(row_menu[key] is True for key in (
        "shared_style", "popup_inside", "committed_inert", "escape_focus",
        "keyboard_open", "end_focus", "resize_closed",
    )), row_menu
    for observed, raw in zip(row_menu["rectangles"], row_menu["raw_rectangles"], strict=True):
        assert observed == pytest.approx(raw, rel=0, abs=0.0005)
    menu_edges, work_edges = row_menu["rectangles"]
    assert menu_edges[0] >= work_edges[0] and menu_edges[2] <= work_edges[2]
    assert menu_edges[1] >= work_edges[1] and menu_edges[3] <= work_edges[3]
    assert minimum_window["long_trash_length"] == 32767
    assert minimum_window["keyboard_scroll_after"] > minimum_window["keyboard_scroll_before"]
    assert minimum_window["keyboard_capture_width"] > 0
    assert minimum_window["keyboard_capture_height"] > 0
    assert minimum_window["axes_wrapped"] is True
    assert minimum_window["work_width"] <= minimum_window["inner_width"]
    assert minimum_window["work_content_width"] <= minimum_window["work_width"]
    assert minimum_window["work_content_aligned"] is True
    assert minimum_window["review_width"] == pytest.approx(
        minimum_window["work_content_width"], abs=1,
    )
    assert minimum_window["review_height"] == pytest.approx(
        minimum_window["work_height"], abs=1,
    )
    assert minimum_window["native_minimum_width"] == pytest.approx(
        int(1024 * minimum_window["native_owner_scale"]), abs=1,
    )
    assert minimum_window["native_minimum_height"] == pytest.approx(
        int(640 * minimum_window["native_owner_scale"]), abs=1,
    )
    assert minimum_window["native_outer_width"] == pytest.approx(
        minimum_window["native_minimum_width"], abs=1,
    )
    assert minimum_window["native_outer_height"] == pytest.approx(
        minimum_window["native_minimum_height"], abs=1,
    )
    assert minimum_window["native_client_width"] / minimum_window[
        "native_owner_scale"
    ] == pytest.approx(minimum_window["inner_width"], abs=2)
    assert minimum_window["native_client_height"] / minimum_window[
        "native_owner_scale"
    ] == pytest.approx(minimum_window["inner_height"], abs=2)
    assert minimum_window["default_outer_width"] > 0
    assert minimum_window["default_outer_height"] > 0
    assert minimum_window["native_default_outer_width"] == pytest.approx(
        1280 * minimum_window["native_default_owner_scale"], abs=2,
    )
    assert minimum_window["native_default_outer_height"] == pytest.approx(
        800 * minimum_window["native_default_owner_scale"], abs=2,
    )
    assert minimum_window["outer_width"] >= minimum_window["inner_width"]
    assert minimum_window["outer_height"] >= minimum_window["inner_height"]
    assert report["control_contract"]["segmented"] == {
        "group_role": "radiogroup",
        "selected_role": "radio",
        "selected_checked": "true",
        "unselected_role": "radio",
        "unselected_checked": "false",
    }
    combobox = report["control_contract"]["combobox"]
    task_rail = report["control_contract"]["task_rail"]
    headline_layout = task_rail["headline_layout"]
    assert [(row["layout"], row["title"]) for row in headline_layout] == [
        (layout, title) for layout in ("catalog", "minimum")
        for title in ("Execution completed with issues", "Inventory scan completed",
                      "Verification needs review", "Verification completed")
    ]
    assert all(row["font_size"] == 14 and row["title_lines"] >= 1
               and row["fits"]
               for row in headline_layout)
    assert task_rail == {
        "samples": [["Execution in progress", "executing"], ["Plan ready", "plan"],
                    ["Execution completed with issues", "degraded"]],
        "headline_layout": headline_layout,
        "card_count": 4,
        "outside_content_card": True,
        "left_of_work": True,
        "selected_count": 1,
        "current_count": 1,
        "selected_current_same_card": True,
        "transparent_boundaries": True,
        "selected_marker_width": 3.0,
        "selected_marker_height": 32.0,
        "current_marker_width": 3.0,
        "current_marker_height": 32.0,
        "rest_marker_content": "none",
        "selected_marker_background": combobox["selected_pill_background"],
    }
    assert combobox["trigger_role"] == "combobox"
    assert combobox["popup_role"] == "listbox"
    assert combobox["expanded"] == "true"
    assert combobox["selected"] == "true"
    assert combobox["option_count"] == 3
    assert combobox["popup_width_delta"] == pytest.approx(0.0, abs=0.5)
    assert combobox["popup_within_viewport"] is True
    assert combobox["placement_clamped"] or (
        combobox["selected_center_error"] == pytest.approx(0.0, abs=1.0)
    )
    assert combobox["trigger_outline_style"] == "none"
    popup_border_width = float(
        combobox["popup_border_width"].removesuffix("px")
    )
    assert 0 < popup_border_width <= 1.0
    assert combobox["selected_pill_width"] == pytest.approx(3.0, abs=0.5)
    if report["media"]["forced"]:
        system_colors = report["icons"]["system_colors"]
        assert combobox["trigger_background_image"] == "none"
        assert combobox["popup_background"] == system_colors["Canvas"]
        assert combobox["popup_border"] == system_colors["ButtonBorder"]
        assert combobox["popup_shadow"] == "none"
        assert combobox["popup_backdrop_filter"] == "none"
        assert combobox["ordinary_option_background"] == system_colors["Canvas"]
        assert combobox["selected_option_background"] == system_colors["Highlight"]
        assert combobox["hovered_option_background"] == system_colors["Highlight"]
        assert combobox["pressed_option_background"] == system_colors["Highlight"]
    else:
        assert not _opaque_color(combobox["ordinary_option_background"])
        assert combobox["trigger_background_image"] == "none"
        assert _opaque_color(combobox["popup_background"])
        assert combobox["selected_option_background"] == (
            combobox["hovered_option_background"]
        )
        assert combobox["pressed_option_background"] != (
            combobox["selected_option_background"]
        )
        expected_stroke_alpha = 0.2 if report["media"]["dark"] else 0.06
        assert _color_alpha(combobox["popup_border"]) == pytest.approx(
            expected_stroke_alpha
        )
        if report["media"]["dark"] and (
            report["media"]["hdr"] or report["media"]["advanced_color"]
        ):
            assert combobox["popup_shadow"] == "none"
        else:
            assert combobox["popup_shadow"] != "none"
        assert combobox["popup_backdrop_filter"] == "none"
    for control in _CONTROL_KEYS:
        rows = {
            row["state"]: row
            for row in controls
            if row["control"] == control
        }
        rest = _control_signature(rows["rest"])
        for state in _CONTROL_STATES - {"rest"}:
            assert rows[state]["label"]
            if (
                control in {"progress_determinate", "progress_indeterminate"}
                and state in {"hover", "pressed"}
            ):
                continue
            if control == "card":
                continue
            if (
                report["media"]["forced"]
                and control == "dropdown"
                and state in {"hover", "pressed"}
            ):
                continue
            if (
                report["media"]["forced"]
                and control in _FORCED_STATE_COLLAPSE_CONTROL_KEYS
                and (
                    state in {"hover", "pressed"}
                    or (
                        control in _SELECTED_TASK_CARD_KEYS
                        and state == "focused"
                    )
                )
            ):
                continue
            if control in _SELECTED_TASK_CARD_KEYS and state == "hover":
                continue
            assert _control_signature(rows[state]) != rest, (control, state)


def _control_signature(row: dict[str, str]) -> tuple[str, ...]:
    return tuple(
        row[name]
        for name in (
            "foreground",
            "background",
            "fill_background",
            "border",
            "border_width",
            "border_style",
            "root_border",
            "root_border_width",
            "root_border_style",
            "root_background",
            "boundary",
            "outline_width",
            "outline_color",
            "outline_style",
            "box_shadow",
            "visual_filter",
            "opacity",
            "transform",
        )
    )


def _control_boundary_contrast(row: dict[str, str]) -> float:
    painted = [
        row[color]
        for color, width, style in (
            ("border", "border_width", "border_style"),
            (
                "root_border",
                "root_border_width",
                "root_border_style",
            ),
        )
        if _painted_border(row[width], row[style])
    ]
    assert painted, f"no painted control boundary: {row!r}"
    return max(
        _composited_contrast(color, row["surrounding"])
        for color in painted
    )


def _painted_border(width: str, style: str) -> bool:
    widths = _expand_css_sides(width)
    styles = _expand_css_sides(style)
    return any(
        (float(side_width.removesuffix("px")) > 0)
        and side_style not in {"none", "hidden"}
        for side_width, side_style in zip(widths, styles, strict=True)
    )


def _css_pixel_width(value: str) -> float:
    assert value.endswith("px")
    width = float(value.removesuffix("px"))
    assert math.isfinite(width)
    return width


def _expand_css_sides(value: str) -> tuple[str, str, str, str]:
    parts = value.split()
    assert 1 <= len(parts) <= 4, f"invalid computed border value: {value!r}"
    if len(parts) == 1:
        return (parts[0],) * 4
    if len(parts) == 2:
        return (parts[0], parts[1], parts[0], parts[1])
    if len(parts) == 3:
        return (parts[0], parts[1], parts[2], parts[1])
    return tuple(parts)


def _rendered_focus_color(row: dict[str, str]) -> str:
    if (
        row["outline_style"] != "none"
        and row["outline_width"] not in {"0", "0px"}
    ):
        return row["outline_color"]
    matches = list(_RGB.finditer(row["box_shadow"]))
    assert matches, f"focused control has no rendered ring: {row!r}"
    match = matches[-1]
    geometry = tuple(
        float(value)
        for value in re.findall(
            r"(-?[0-9]+(?:\.[0-9]+)?)px",
            row["box_shadow"][match.end() :],
        )
    )
    assert geometry and any(
        not math.isclose(value, 0.0) for value in geometry
    ), f"focused control has zero-size rendered ring: {row!r}"
    return match.group(0)


def _focus_shadow_colors(row: dict[str, str]) -> list[str]:
    return _shadow_colors(row, inset=False)


def _inset_shadow_colors(row: dict[str, str]) -> list[str]:
    return _shadow_colors(row, inset=True)


def _shadow_colors(row: dict[str, str], *, inset: bool) -> list[str]:
    value = row["box_shadow"]
    matches = list(_RGB.finditer(value))
    return [
        match.group(0)
        for index, match in enumerate(matches)
        if (
            "inset"
            in value[
                match.end() : (
                    matches[index + 1].start()
                    if index + 1 < len(matches)
                    else len(value)
                )
            ]
        )
        is inset
    ]


def _opaque_color(value: str) -> bool:
    match = _RGB.fullmatch(value)
    if match is None:
        return False
    return match.group(4) is None or math.isclose(float(match.group(4)), 1.0)


def _color_alpha(value: str) -> float:
    match = _RGB.fullmatch(value)
    assert match is not None, value
    return 1.0 if match.group(4) is None else float(match.group(4))


def _color_rgb(value: str) -> tuple[float, float, float]:
    match = _RGB.fullmatch(value)
    assert match is not None, value
    return tuple(float(match.group(index)) for index in range(1, 4))


def _composited_contrast(foreground: str, background: str) -> float:
    alpha = _color_alpha(foreground)
    foreground_rgb = tuple(channel / 255.0 for channel in _color_rgb(foreground))
    background_rgb = _rgb(background)
    composite = tuple(
        source * alpha + base * (1.0 - alpha)
        for source, base in zip(foreground_rgb, background_rgb, strict=True)
    )
    low, high = sorted((_luminance(composite), _luminance(background_rgb)))
    return (high + 0.05) / (low + 0.05)


def _foreground_contrast_on_control(row: dict[str, str]) -> float:
    return _foreground_contrast(
        row["foreground"], row["background"], row["surrounding"]
    )


def _foreground_contrast(
    foreground_color: str,
    background_color: str,
    surrounding_color: str,
) -> float:
    surrounding = _rgb(surrounding_color)
    background_alpha = _color_alpha(background_color)
    background_source = tuple(
        channel / 255.0 for channel in _color_rgb(background_color)
    )
    background = tuple(
        source * background_alpha + base * (1.0 - background_alpha)
        for source, base in zip(background_source, surrounding, strict=True)
    )
    foreground_alpha = _color_alpha(foreground_color)
    foreground_source = tuple(
        channel / 255.0 for channel in _color_rgb(foreground_color)
    )
    foreground = tuple(
        source * foreground_alpha + base * (1.0 - foreground_alpha)
        for source, base in zip(foreground_source, background, strict=True)
    )
    low, high = sorted((_luminance(foreground), _luminance(background)))
    return (high + 0.05) / (low + 0.05)


def _assert_icon_registry_evidence(
    icons: dict[str, object],
    *,
    controls: list[dict[str, str]],
    forced: bool,
) -> None:
    _assert_review_controls(icons["review_controls"])
    assert icons["registry_frozen"] is True
    expected_names = set(ICON_GLYPHS)
    assert set(icons["registry_names"]) == expected_names
    assert len(icons["registry_names"]) == len(expected_names)
    assert icons["all_registry_created"] is True
    assert icons["all_current_color"] is True
    assert icons["all_mask_images"] is True
    assert icons["unexpected_svg_count"] == 0
    assert icons["unexpected_path_count"] == 0
    assert icons["sizes"] == [
        {"size": "sm", "width": "16px", "height": "16px"},
        {"size": "md", "width": "20px", "height": "20px"},
        {"size": "lg", "width": "24px", "height": "24px"},
    ]
    assert {sample["state"] for sample in icons["state_samples"]} == (
        _CONTROL_STATES
    )
    if forced:
        samples = {
            sample["state"]: sample for sample in icons["state_samples"]
        }
        assert all(
            samples[state]["inherits"] is True
            for state in {"rest", "disabled", "focused"}
        )
        for state in {"hover", "pressed"}:
            assert (
                samples[state]["icon_color"]
                == icons["system_colors"]["HighlightText"]
            )
            assert (
                samples[state]["control_background"]
                == icons["system_colors"]["Highlight"]
            )
    else:
        assert all(
            sample["inherits"] is True
            for sample in icons["state_samples"]
        )
    # Inactive controls are exempt from non-text contrast; their currentColor
    # inheritance and fixed local mask remain required above.
    button_surroundings = {
        row["state"]: row["surrounding"]
        for row in controls
        if row["control"] == "button"
    }
    assert all(
        _foreground_contrast(
            sample["icon_color"],
            sample["control_background"],
            button_surroundings[sample["state"]],
        ) >= 3.0
        for sample in icons["state_samples"]
        if sample["state"] != "disabled"
    )
    expected_files = ICON_MASK_FILES
    assert set(icons["mask_images"]) == set(expected_files)
    assert icons["mask_loads"] == dict.fromkeys(expected_files, True)
    for name, filename in expected_files.items():
        match = re.fullmatch(
            r'''url\(["']?([^"')]+)["']?\)''',
            icons["mask_images"][name],
        )
        assert match is not None
        assert match.group(1).endswith(f"/{filename}")


def _contrast(first: str, second: str) -> float:
    bright = _luminance(_rgb(first))
    dark = _luminance(_rgb(second))
    high, low = max(bright, dark), min(bright, dark)
    return (high + 0.05) / (low + 0.05)


def _rgb(value: str) -> tuple[float, float, float]:
    match = _RGB.fullmatch(value)
    assert match is not None, f"computed color is not opaque RGB: {value!r}"
    alpha = 1.0 if match.group(4) is None else float(match.group(4))
    assert math.isclose(alpha, 1.0)
    return tuple(float(match.group(index)) / 255.0 for index in range(1, 4))


def _luminance(value: tuple[float, float, float]) -> float:
    def linear(channel: float) -> float:
        if channel <= 0.04045:
            return channel / 12.92
        return ((channel + 0.055) / 1.055) ** 2.4

    red, green, blue = (linear(channel) for channel in value)
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue
