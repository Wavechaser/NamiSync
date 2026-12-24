"""Installed-wheel headed journeys for the rail's Pause all, Resume all and Stop all, a commitment it holds, and many scans ending together."""

from __future__ import annotations

import json
from pathlib import Path
from uuid import uuid4

import pytest

import _task_rail_bulk_headed_child as child
from _page_journey import installed_page
from _headed_native import require_absolute_local_test_root, scenario_deadline
from tests.conftest import HeadedInstalledWheel


_CHILD = Path(__file__).with_name("_task_rail_bulk_headed_child.py")


@pytest.mark.headed
@pytest.mark.background_headed
def test_installed_rail_pause_all_holds_queued_tasks_and_resume_all_completes_them(
    headed_installed_wheel: HeadedInstalledWheel, tmp_path: Path,
) -> None:
    deadline = scenario_deadline(180.0)
    root = require_absolute_local_test_root(tmp_path.resolve())
    evidence = require_absolute_local_test_root(root / "evidence")
    data = require_absolute_local_test_root(root / "data")
    source = require_absolute_local_test_root(root / "source")
    screenshot = require_absolute_local_test_root(evidence / "rail-bulk-held.png")
    for directory in (evidence, data):
        directory.mkdir(parents=True, exist_ok=True)
    token = uuid4().hex
    title = f"NamiSync Rail Bulk {token}"
    args = (
        headed_installed_wheel.python, _CHILD, "--data-dir", data,
        "--evidence-dir", evidence, "--source", source, "--screenshot", screenshot,
        "--mutex", rf"Local\NamiSync.RailBulk.{token}", "--title", title,
    )
    with installed_page(headed_installed_wheel, args, title, evidence, deadline) as (_, initial):
        report = initial["report"]

        # One scan runs behind a gate; two same-volume scans queue behind it.
        queued = report["queued"]
        assert queued["pauseEnabled"] is True and queued["resumeEnabled"] is False
        assert (queued["pauseName"], queued["resumeName"]) == ("Pause all", "Resume all. Nothing can be resumed now.")
        # The menu opens at its first entry; the entry pressed closes it and hands the focus back.
        opened = report["pause-all_menu"]
        assert (opened["menuOpen"], opened["focused"]) == (True, "pause-all")
        assert queued["noticeRole"] == "status"
        assert queued["notice"] == ""

        # Pause all holds the queued scans and reports the running scan that
        # cannot pause; held tasks read as not started.
        held = report["held"]
        assert held["notice"] == child._HELD_NOTICE
        assert (held["menuOpen"], held["focused"]) == (False, "action-menu")
        assert sorted(held["titles"]).count(child._HELD_TITLE) == 2
        assert held["statuses"].count("Paused before it started. Use Resume all to start it.") == 2
        assert held["resumeEnabled"] is True
        assert held["pauseEnabled"] is False, "only a scan that cannot pause remains"
        assert report["capture_dimensions"][0] > 0 and screenshot.is_file()

        # Resume all releases both; nothing is labelled paused while they wait.
        resumed = report["resumed"]
        assert resumed["notice"] == child._RESUMED_NOTICE
        assert not any("paused" in (value or "").casefold() for value in resumed["titles"])
        assert report["queue_before_release"]["scanner_calls"] == 1, "held scans did not start early"

        # Under the Active filter each scan leaves the rail as it finishes; the
        # card with the focus stays until the focus leaves it. The first shows
        # throughout: it is the current task.
        assert report["filtered"]["shown"] == [True] * 3 and report["filtered"]["hiddenLine"] == ""
        completed = report["completed"]
        assert completed["titles"] == [child._COMPLETED_TITLE] * 3
        assert completed["shown"] == [True, False, True]
        assert completed["hiddenLine"] == "1 task hidden by the filter."
        assert report["left"]["shown"] == [True, False, False]
        assert report["left"]["hiddenLine"] == "2 tasks hidden by the filter."
        # Exactly one bulk request per press; a duplicate or extra request fails here.
        zero = dict.fromkeys(("paused", "held", "already_pausing", "still_running", "resumed", "canceling"), 0)
        assert report["queue"]["controls"] == [
            {"action": "pause", "result": {**zero, "held": 2, "still_running": 1}},
            {"action": "resume", "result": {**zero, "resumed": 2}},
        ]
        assert report["queue"]["scanner_calls"] == 3
        assert len(report["queue"]["sessions"]) == 3


@pytest.mark.headed
@pytest.mark.background_headed
def test_a_held_execution_is_canceled_and_its_edited_setup_replaces_the_task(
    headed_installed_wheel: HeadedInstalledWheel, tmp_path: Path,
) -> None:
    root = require_absolute_local_test_root(tmp_path.resolve())
    evidence, data, source, target = (
        require_absolute_local_test_root(root / name) for name in ("evidence", "data", "source", "target"))
    for directory in (evidence, data, target):
        directory.mkdir(parents=True, exist_ok=True)
    token = uuid4().hex
    title = f"NamiSync Commitment {token}"
    args = (
        headed_installed_wheel.python, _CHILD, "--data-dir", data, "--evidence-dir", evidence,
        "--source", source, "--screenshot", evidence / "unused.png", "--commitment", target,
        "--mutex", rf"Local\NamiSync.Commitment.{token}", "--title", title,
    )
    with installed_page(headed_installed_wheel, args, title, evidence, scenario_deadline(180.0)) as (_, initial):
        report = initial["report"]
    (evidence / "report.json").write_text(json.dumps(report, indent=1, sort_keys=True), encoding="utf-8")
    for name in child.COMMITMENT_SCREENSHOTS:
        assert (evidence / f"{name}.png").is_file(), name

    change = "To change its setup, select Cancel execution first."
    queued, held, canceled = report["queued"], report["held"], report["canceled"]
    assert queued["status"] == f"Execution is waiting to start. It starts automatically. {change}"
    assert (queued["cancel"], queued["toggle"]) == ("Cancel execution", None)
    assert held["status"] == f"Execution was paused before it started. Resume when ready. {change}"
    assert (held["cancel"], held["toggle"]) == ("Cancel execution", "Resume execution")
    for waiting in (queued, held):
        assert not waiting["retry"] and not waiting["edit_setup"]
    # The first click only arms.
    assert (canceled["armed"]["title"], canceled["armed"]["cancel"]) == (held["title"], "Confirm cancellation")
    assert canceled["title"] == "Execution canceled"
    assert canceled["status"] == "Select Retry to plan these folders again, or Edit setup to change them first."
    assert canceled["edit_setup"] is True and canceled["cancel"] is None

    # Keyboard only, at the smallest window: ArrowUp opens the filter at its last
    # item, and the next one reaches Finished, which holds no task.
    opened = report["filter_open"]
    assert opened["focused"] == "finished"
    assert opened["items"] == ["All 2", "Needs attention 0", "Ready for review 0", "Active 2", "Finished 0", "Not started 0"]
    assert (opened["shown"], opened["name"]) == (["Task 1"], "Filter, 1 of 2 tasks shown"), "the current task always shows"
    assert opened["unclipped"] is True and opened["one_line"] is True
    assert opened["window"][0] <= 1024 and opened["window"][1] <= 640
    assert report["filter_closed"] == {"hidden": True, "focused": "filter-menu"}

    # The header fits at every zoom of that window. Where the rail is too narrow for one
    # row, the filter goes under Actions; New task stays at the top right.
    for zoom in child.HEADER_ZOOMS:
        header = report[f"header_{round(zoom * 100)}"]
        assert (evidence / f"rail-header-{round(zoom * 100)}.png").is_file()
        assert header == {
            "within": [True] * 3, "whole": True, "apart": True, "create_top_right": True,
            "filter_below": zoom in (1.15, 1.25, 1.3),
            "menus": [{"within": True, "gap": 2, "fits": True, "closed": True}] * 2,
        }, zoom

    # The edited Setup's task stands where the old one did, and plans with the change.
    replaced, planned = report["replaced"], report["planned"]
    assert replaced["additive"] == [False, True] and planned["additive"] is True
    for after in (replaced, planned):
        assert (after["place"], after["task_count"], after["selected"]) == (queued["place"], queued["task_count"], True)
    assert list(target.iterdir()) == []

    from namisync.interfaces.service import NamiSyncService
    from namisync.interfaces.web.paths import AppPaths

    paths = AppPaths.from_root(data)
    with NamiSyncService(paths.ledger, paths.history) as service:
        runs = [run for run in service.list_history() if run.activity_kind == "sync"]
    assert [(run.current_state, run.disposition, run.item_count) for run in runs] == [("canceled", "unrun", 0)]


@pytest.mark.headed
@pytest.mark.background_headed
def test_scans_canceled_together_all_release_although_the_host_refuses_some_as_busy(
    headed_installed_wheel: HeadedInstalledWheel, tmp_path: Path,
) -> None:
    root = require_absolute_local_test_root(tmp_path.resolve())
    evidence, data, source = (require_absolute_local_test_root(root / name) for name in ("evidence", "data", "source"))
    for directory in (evidence, data):
        directory.mkdir(parents=True, exist_ok=True)
    token = uuid4().hex
    title = f"NamiSync Burst {token}"
    args = (
        headed_installed_wheel.python, _CHILD, "--data-dir", data, "--evidence-dir", evidence,
        "--source", source, "--screenshot", evidence / "unused.png", "--burst",
        "--mutex", rf"Local\NamiSync.Burst.{token}", "--title", title,
    )
    with installed_page(headed_installed_wheel, args, title, evidence, scenario_deadline(180.0)) as (_, initial):
        report = initial["report"]
    host = json.loads((evidence / "burst.json").read_text(encoding="utf-8"))

    # Only the held release asks for anything, and only while it is held. A
    # refused one never does, not even briefly.
    canceled, settled = report["canceled"]["cards"], report["settled"]
    assert [card["recovery"] for card in canceled] == ["Check outcome"] + [None] * 11
    assert canceled[0]["status"] == "Use Check outcome."
    assert not any("Retry" in (text or "") or "could not" in (text or "") for text in settled["seen"])
    # Each task's Setup was read after its release, so its card names its folder.
    for card, folder in zip(settled["cards"], reversed(child.BURST_FOLDERS), strict=True):
        assert folder in card["paths"], card

    # The host saw each session's release once; the refused ones came again.
    assert len(host["refused"]) == child.BURST_REFUSED
    assert sorted(host["released"]) == sorted(host["sessions"])


@pytest.mark.headed
@pytest.mark.background_headed
def test_stop_all_keeps_everything_paused_until_confirmed_and_then_cancels_it(
    headed_installed_wheel: HeadedInstalledWheel, tmp_path: Path,
) -> None:
    root = require_absolute_local_test_root(tmp_path.resolve())
    evidence, data, source, targets = (
        require_absolute_local_test_root(root / name) for name in ("evidence", "data", "source", "targets"))
    for directory in (evidence, data, targets):
        directory.mkdir(parents=True, exist_ok=True)
    token = uuid4().hex
    title = f"NamiSync Stop All {token}"
    args = (
        headed_installed_wheel.python, _CHILD, "--data-dir", data, "--evidence-dir", evidence,
        "--source", source, "--screenshot", evidence / "unused.png", "--stop-all", targets,
        "--mutex", rf"Local\NamiSync.StopAll.{token}", "--title", title,
    )
    with installed_page(headed_installed_wheel, args, title, evidence, scenario_deadline(180.0)) as (_, initial):
        report = initial["report"]
    (evidence / "report.json").write_text(json.dumps(report, indent=1, sort_keys=True), encoding="utf-8")
    host = json.loads((evidence / "stop-all.json").read_text(encoding="utf-8"))
    for name in child.STOP_ALL_SCREENSHOTS:
        assert (evidence / f"{name}.png").is_file(), name

    # Open: a scan that cannot pause, one waiting behind it and three executions are counted.
    counted, dropped, kept = report["counted"], report["dropped"], report["kept"]
    assert (counted["count"], counted["dismiss"], counted["notes"]) == ("5 tasks can be stopped.", "Keep paused", [])
    # The scan ends while it is open: it is counted no more and keeps its result.
    assert dropped["ready"] is True and dropped["titles"]["Task 4"] == "Inventory scan completed"
    # Left with Escape, all the others stay held, and the focus is back on the menu's trigger.
    held = {"Task 1": "Paused, not started", "Task 2": "Paused, not started",
            "Task 3": "Paused, not started", "Task 4": "Inventory scan completed", "Task 5": "Paused, not started"}
    assert kept["titles"] == held
    assert kept["bulk"] == {"Pause all": False, "Resume all": True, "Stop all": True}
    assert kept["focused"] == "Actions"
    assert report["resumed"]["notice"] == "Resumed 4."

    # Again, inside the first copy, in the smallest window and with every task to stop filtered out.
    menu, smallest, canceled = report["menu_smallest"], report["counted_smallest"], report["canceled"]
    assert menu["items"] == [["Pause all", "false"], ["Resume all. Nothing can be resumed now.", "true"], ["Stop all", "false"]]
    assert (menu["focused"], menu["reason"], menu["left"]) == ("pause-all", "Nothing can be resumed now.", 0)
    assert menu["unclipped"] is True and menu["reached"] is True and menu["fits"] is True
    assert smallest["window"][0] <= 1024 and smallest["window"][1] <= 640
    assert smallest["count"] == "3 tasks can be stopped."
    assert smallest["hidden"].endswith("hidden by the filter.")
    assert smallest["header_within"] == [True] * 3 and smallest["header_row"] == 1
    assert (smallest["dialog_within"], smallest["text_within"], smallest["scrolls"]) == (True, True, False)
    assert canceled["notice"] == "Cancel requested for 3 tasks."
    assert canceled["titles"] == {
        "Task 1": "Execution canceled", "Task 2": "Execution canceled", "Task 3": "Execution canceled",
        "Task 4": "Inventory scan completed", "Task 5": "Inventory scan completed"}
    # Nothing read canceled before the cancel was asked for.
    for notice, titles in canceled["seen"]:
        if any("ancel" in title for title in titles.values()):
            assert notice in ("Requesting cancel…", "Cancel requested for 3 tasks."), titles
    zero = dict.fromkeys(("paused", "held", "already_pausing", "still_running", "resumed", "canceling"), 0)
    assert host["controls"] == [
        {"action": "pause", "result": {**zero, "held": 4, "still_running": 1}},
        {"action": "resume", "result": {**zero, "resumed": 4}},
        {"action": "pause", "result": {**zero, "held": 2, "already_pausing": 0, "paused": 1}},
        {"action": "cancel", "result": {**zero, "canceling": 3}},
    ]

    # The copy keeps what it had published and publishes no more; the others wrote nothing.
    first, *others = (targets / name for name in child.STOP_ALL_COPIES)
    assert 0 < len(host["copied"]) < child.STOP_ALL_FILES
    assert sorted(path.relative_to(first).as_posix() for path in first.rglob("*") if path.is_file()) == host["copied"]
    assert [list(target.iterdir()) for target in others] == [[], []]
