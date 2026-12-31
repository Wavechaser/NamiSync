"""Installed-wheel headed journeys for the rail's Actions menu, a commitment it holds, and many scans ending together."""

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
@pytest.mark.parametrize("route", ["execution", "stop"])
def test_installed_open_anyway_keeps_execution_held_until_resume_all(
    headed_installed_wheel: HeadedInstalledWheel, tmp_path: Path, route: str,
) -> None:
    from _child_process import Child, run_child
    from namisync.interfaces.service import NamiSyncService
    from namisync.interfaces.web.paths import AppPaths

    root = require_absolute_local_test_root(tmp_path.resolve())
    fixture = "from tests.interfaces.web._recovery_child import run; run()"
    saved, = json.loads(run_child(fixture, str(root), "held", "exit"))
    opening = Child(fixture, str(root), "open", "after")
    try:
        assert json.loads(opening.read()) == [saved]
    finally:
        opening.kill()
    run_child(fixture, str(root), "read", "after")
    assert not list((root / "target").iterdir())
    evidence = root / "evidence"
    evidence.mkdir()
    token = uuid4().hex
    title = f"NamiSync Restored {token}"
    args = (
        headed_installed_wheel.python, _CHILD, "--data-dir", root / "app", "--evidence-dir", evidence,
        "--source", root / "source", "--screenshot", evidence / "unused.png", "--restored", route,
        "--mutex", rf"Local\NamiSync.Restored.{token}", "--title", title,
    )
    with installed_page(headed_installed_wheel, args, title, evidence, scenario_deadline(180.0)) as (_, initial):
        if route == "stop":
            stopped = initial["report"]["stopped"]
            assert not list((root / "target").iterdir())
            assert stopped == {"offered": False, "directed": False, "canceled": True,
                               "status": "Canceled before starting."}
            return
        held = initial["report"]["held"]
        assert held["blocked"] and held["toggle"] == "Resume execution"
        assert held["task_count"] == 1 and not held["retry"]
    assert (root / "target" / "one.txt").read_text() == "review me"
    paths = AppPaths.from_root(root / "app")
    with NamiSyncService(paths.ledger, paths.history) as service:
        run, = service.list_history()
        assert (run.session_id, run.run_token) == (saved["session_id"], saved["request_id"])
        assert run.completion_status == "finalized" and run.current_state == "completed"


@pytest.mark.headed
@pytest.mark.background_headed
def test_installed_restored_verify_copied_on_sync_has_its_own_resume(
    headed_installed_wheel: HeadedInstalledWheel, tmp_path: Path,
) -> None:
    from namisync.interfaces.service import NamiSyncService
    from namisync.interfaces.web.drain import TaskRegistry
    from namisync.interfaces.web.paths import AppPaths
    from tests.interfaces.web._drain_fixtures import (
        _open_saved_tasks, _queue_blocked, _release_terminal, _start, _wait_terminal_snapshot,
    )

    root = require_absolute_local_test_root(tmp_path.resolve())
    data, evidence, source, target = (root / name for name in ("data", "evidence", "source", "target"))
    for folder in (data, evidence, source, target):
        folder.mkdir()
    (source / "one.txt").write_text("check this copy")
    paths = AppPaths.from_root(data)
    with NamiSyncService(paths.ledger, paths.history) as service:
        service.initialize_database_contracts()
        registry = TaskRegistry(service)
        _open_saved_tasks(service, registry, paths.recovery)
        plan = _start(registry, source=str(source), target=str(target))
        _wait_terminal_snapshot(registry, plan.task_id, plan.session_id)
        _release_terminal(registry, plan.task_id, plan.session_id)
        run = registry.start_execution(
            plan.task_id, request_id=plan.request_id, expected_revision=0,
            destructive_acknowledged=False, command_id="6" * 32, wire_intent=("execute",),
        )
        _wait_terminal_snapshot(registry, run.task_id, run.session_id)
        _release_terminal(registry, run.task_id, run.session_id)
        view = registry.open_inventory_view(run.task_id)
        with _queue_blocked(service) as entered:
            check = registry.start_inventory_integrity(
                run.task_id, run.request_id, expected_revision=view["view_revision"],
                mode="verify", scope="copied", accept_current_evidence=False,
                command_id="7" * 32, wire_intent=("verify",),
            )
            assert entered.wait(5)
            assert registry.control_all_tasks("pause").held == 1
        registry.begin_close()

    token = uuid4().hex
    title = f"NamiSync Restored Verify {token}"
    args = (
        headed_installed_wheel.python, _CHILD, "--data-dir", data, "--evidence-dir", evidence,
        "--source", source, "--screenshot", evidence / "unused.png", "--restored", "check",
        "--mutex", rf"Local\NamiSync.Check.{token}", "--title", title,
    )
    with installed_page(headed_installed_wheel, args, title, evidence, scenario_deadline(180.0)) as (_, initial):
        assert initial["report"]["verification"] == {
            "label": "Resume verification", "count": 1, "menu": ["Show details"], "offered": [],
        }
    with NamiSyncService(paths.ledger, paths.history) as service:
        verified, = (row for row in service.list_history() if row.activity_kind == "verify")
        assert verified.session_id == check.session_id and verified.run_token == check.request_id
        assert verified.current_state == "completed" and verified.item_count == 1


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
        # Right-clicking the second task or the gap below the first leaves the first task current.
        for opened in (report["pause-all_menu"], report["resume-all_menu"]):
            assert (opened["menuOpen"], opened["focused"], opened["selected"]) == (True, "new-task", 0)
            assert opened["entries"] == ["new-task", "pause-all", "resume-all", "stop-all", "close-finished"]
            assert opened["reasonsDimmed"] is True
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
        zero = dict.fromkeys(("paused", "held", "already_pausing", "still_running", "resumed", "canceling", "opening"), 0)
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

    # The widest count fits beside the two icon buttons at every zoom.
    for zoom in child.HEADER_ZOOMS:
        header = report[f"header_{round(zoom * 100)}"]
        assert (evidence / f"rail-header-{round(zoom * 100)}.png").is_file()
        assert header == {
            "within": [True] * 3, "whole": True, "apart": True, "create_top_right": True,
            "filter_left": True, "actions_right": True, "chevron_only": True, "ignored": True,
            "menus": [{"within": True, "gap": 2, "aligned": True, "fits": True, "closed": True}] * 2,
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
    assert menu["items"] == [["Pause all", "false"], ["Resume all. Nothing can be resumed now.", "true"], ["Stop all", "false"],
                             ["Close finished tasks", "false"]]
    assert (menu["focused"], menu["reason"]) == ("pause-all", "Nothing can be resumed now.")
    assert menu["right"] and menu["dimmed"]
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
    zero = dict.fromkeys(("paused", "held", "already_pausing", "still_running", "resumed", "canceling", "opening"), 0)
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


@pytest.mark.headed
@pytest.mark.background_headed
def test_close_finished_tasks_closes_what_the_host_finds_settled_and_keeps_the_rest(
    headed_installed_wheel: HeadedInstalledWheel, tmp_path: Path,
) -> None:
    root = require_absolute_local_test_root(tmp_path.resolve())
    evidence, data, source, target = (
        require_absolute_local_test_root(root / name) for name in ("evidence", "data", "source", "target"))
    for directory in (evidence, data, target):
        directory.mkdir(parents=True, exist_ok=True)
    token = uuid4().hex
    title = f"NamiSync Close Finished {token}"
    args = (
        headed_installed_wheel.python, _CHILD, "--data-dir", data, "--evidence-dir", evidence,
        "--source", source, "--screenshot", evidence / "unused.png", "--close-finished", target,
        "--mutex", rf"Local\NamiSync.CloseFinished.{token}", "--title", title,
    )
    with installed_page(headed_installed_wheel, args, title, evidence, scenario_deadline(180.0)) as (_, initial):
        report = initial["report"]
    (evidence / "report.json").write_text(json.dumps(report, indent=1, sort_keys=True), encoding="utf-8")
    host = json.loads((evidence / "close-finished.json").read_text(encoding="utf-8"))
    for name in child.CLOSE_SCREENSHOTS:
        assert (evidence / f"{name}.png").is_file(), name

    # Every scan is hidden by the filter and still counted; Task 3 is the current one.
    active = "Tasks that are active, ready for review or need attention stay open."
    hidden = "This includes tasks hidden by the filter."
    opened, noted = report["opened"], report["noted"]
    assert opened["selected"] == "Task 3"
    assert opened["boxes"] == [["Finished (4)", True], ["Not started (1)", False], ["Keep the current task", True]]
    assert (opened["count"], opened["ready"], opened["focused"]) == ("3 tasks can be closed.", True, "Cancel")
    assert opened["notes"] == [active, hidden]
    assert [report[f"tabbed_{index}"]["focused"] for index in range(1, 5)] == [
        "Close tasks", "not-started", "keep", "Cancel"]
    assert noted["boxes"][1] == ["Not started (1)", True] and noted["count"] == "4 tasks can be closed."
    assert noted["notes"] == [
        active, "Closing a task that has not started discards the folders and settings entered in it.", hidden]
    for shown in (opened, noted):
        assert shown["window"][0] <= 1024 and shown["window"][1] <= 640
        assert (shown["dialog_within"], shown["text_within"], shown["scrolls"]) == (True, True, False)

    # One request; the task the host kept and the current one are still there, and nothing moved.
    kept, closed = report["kept"], report["closed"]
    assert kept["titles"] == {
        "Task 1": "Plan ready", "Task 3": "Inventory scan completed", "Task 4": "Inventory scan completed"}
    assert kept["notice"] == (
        "Closed 3 tasks. 1 was kept open. A task is kept when closing it could lose something you may need, "
        "or when it is busy or has changed. You can still close it on its own.")
    assert (kept["selected"], kept["focused"], kept["within"]) == ("Task 3", "action-menu", True)
    # Then both go, and the plan left is selected.
    assert report["all_ticked"]["count"] == "2 tasks can be closed."
    assert closed == {"titles": {"Task 1": "Plan ready"}, "notice": "Closed 2 tasks.", "selected": "Task 1"}
    assert report["nothing"] == {"name": "Close finished tasks. Nothing to close.", "disabled": "true"}

    first, second = host["closes"]
    sessions = [[item["task_id"], item["session_id"]] for item in host["sessions"]]
    assert sorted(item for item in first["proposed"] if item[1] is not None) == sorted(sessions[index] for index in (0, 2, 3))
    assert sorted(first["answered"]) == ["closed", "closed", "closed", "kept"]
    assert first["answered"][first["proposed"].index(sessions[2])] == "kept"
    assert sorted(second["proposed"]) == sorted([sessions[1], sessions[2]]) and second["answered"] == ["closed"] * 2

    # The files stay, and so does what History recorded of the closed tasks.
    assert sorted(path.name for path in source.rglob("*.txt")) == ["item.txt"] * len(child.CLOSE_SCANS)
    from namisync.interfaces.service import NamiSyncService
    from namisync.interfaces.web.paths import AppPaths

    paths = AppPaths.from_root(data)
    with NamiSyncService(paths.ledger, paths.history) as service:
        runs = [run for run in service.list_history() if run.activity_kind == "inventory"]
    assert [run.current_state for run in runs] == ["completed"] * len(child.CLOSE_SCANS)


@pytest.mark.headed
@pytest.mark.background_headed
def test_full_rail_replaces_stops_and_closes_finished_tasks(
    headed_installed_wheel: HeadedInstalledWheel, tmp_path: Path,
) -> None:
    root = require_absolute_local_test_root(tmp_path.resolve())
    evidence, data, source, target = (
        require_absolute_local_test_root(root / name) for name in ("evidence", "data", "source", "target"))
    for directory in (evidence, data, target):
        directory.mkdir(parents=True, exist_ok=True)
    token = uuid4().hex
    title = f"NamiSync Full Rail {token}"
    args = (
        headed_installed_wheel.python, _CHILD, "--data-dir", data, "--evidence-dir", evidence,
        "--source", source, "--screenshot", evidence / "unused.png", "--full-rail", target,
        "--mutex", rf"Local\NamiSync.FullRail.{token}", "--title", title,
    )
    with installed_page(headed_installed_wheel, args, title, evidence, scenario_deadline(180.0)) as (_, initial):
        report = initial["report"]
    (evidence / "report.json").write_text(json.dumps(report, indent=1, sort_keys=True), encoding="utf-8")
    host = json.loads((evidence / "full-rail.json").read_text(encoding="utf-8"))

    # Registry order is oldest first. A detached task still occupies a slot.
    for step in ("full", "refused", "replaced", "drained", "settled", "reconciled", "created"):
        assert sorted(host[step]["slots"]) == sorted(task[0] for task in host[step]["tasks"]), step
    full = host["full"]["tasks"]
    labels = [f"Task {number}" for number in range(127, 0, -1)]
    assert len(full) == 127 and report["full"]["labels"] == labels
    assert [full[index][2:] for index in (0, 2, 125)] == [["completed", True], ["completed", True], ["canceled", True]]
    assert full[-1][1:3] == [None, None] and report["full"]["titles"]["Task 127"] == "New task"
    assert report["refused"] == {
        "labels": labels, "message": "The last of 128 task slots is kept for replacing a task. Close a finished task, then try again."}
    assert host["refused"] == host["full"]

    replaced = host["replaced"]["tasks"]
    assert report["replaced"] == {"labels": labels, "selected": "page"}
    assert replaced[:125] == full[:125] and replaced[126:] == full[126:]
    assert replaced[125][0] != full[125][0] and replaced[125][1] != full[125][1]
    first, second = host["peaks"]
    assert sorted(first) == sorted(host["full"]["slots"] + [replaced[125][0]])

    # Stop all pauses again before counting, then sends just one cancel.
    zero = dict.fromkeys(("paused", "held", "already_pausing", "still_running", "resumed", "canceling", "opening"), 0)
    pause = {"action": "pause", "result": {**zero, "held": 123, "still_running": 1}}
    assert host["controls"] == [
        pause, {"action": "resume", "result": {**zero, "resumed": 123}},
        pause, {"action": "cancel", "result": {**zero, "canceling": 124}},
    ]
    assert report["paused"]["notice"] == "Held 123; 1 cannot pause and keeps running."
    assert report["resumed"]["notice"] == "Resumed 123."
    assert report["stopping"]["count"] == "124 tasks can be stopped."
    assert report["stopped"]["notice"] == "Cancel requested for 124 tasks."
    assert host["interactive"] > 8 and report["interactive"]["title"] == "Plan ready"

    # Only the stalled release is still outstanding on the host. Both cards need Check outcome.
    assert report["drained"]["offered"] == [
        [f"Check release outcome for Task {number}", "Check outcome", "Use Check outcome."] for number in (6, 5)]
    assert host["dropped"] and set(host["checks"]) == {"held", "lost"}
    assert [item[:2] for item in host["drained"]["tasks"] if item[1] and not item[3]] == [replaced[4][:2]]
    settled = host["settled"]["tasks"]
    assert [item[:2] for item in settled] == [item[:2] for item in replaced]
    assert all(item[2:] == ["canceled", True] for item in [settled[1], *settled[3:126]])
    assert report["checked"]["shown"] == ["Task 3"]

    proposal = report["proposed"]
    assert proposal["selected"] == "Task 3" and proposal["count"] == "125 tasks can be closed."
    assert proposal["boxes"] == [["Finished (125)", True], ["Not started (1)", False]]
    assert "This includes tasks hidden by the filter." in proposal["notes"]
    assert host["commands"] == [
        "create_task", "replace_task", *(["control_all_tasks"] * 4), "close_tasks", "list_tasks", "create_task"]
    expected = [item[:2] for item in (*settled[:2], *settled[3:126])]
    assert sorted([item["task_id"], item["session_id"]] for item in host["proposal"]) == sorted(expected)
    # The proposal is stale when Close runs. The old ID is gone and its replacement was never proposed.
    assert host["answer"] == [{**item, "disposition": "closed"} for item in host["proposal"]]
    survivor = host["survivor"]
    assert survivor[0] not in host["replaced"]["slots"]
    assert sorted(second) == sorted(host["replaced"]["slots"] + [survivor[0]])
    remaining = host["reconciled"]["tasks"]
    assert remaining == [settled[2], [*survivor, "completed", True], settled[-1]]
    assert report["reconciled"] == {
        "labels": ["Task 127", "Task 126", "Task 3"],
        "titles": {"Task 3": "Plan ready", "Task 126": "Inventory scan completed", "Task 127": "New task"},
        "notice": "Close finished tasks could not be confirmed. The list shows the tasks that are still open.",
    }
    releases = [item[:2] for item in full[:-1]] + [[full[1][0], host["plan"]], replaced[125][:2], survivor]
    assert sorted([item["task_id"], item["session_id"]] for item in host["releases"]) == sorted(releases)
    created = host["created"]["tasks"]
    assert created[:-1] == remaining and created[-1][1:3] == [None, None]
    assert report["done"]["count"] == len(created) == 4
    assert report["created"]["labels"] == ["Task 128", *report["reconciled"]["labels"]]
    assert report["created"]["titles"]["Task 128"] == "New task"

    assert all((source / name / "item.txt").read_bytes() == child._BYTES for name in child.FULL_SCANS)
    assert (root / "finished/item.txt").read_bytes() == child._BYTES
    assert (root / "finished/keep.txt").read_bytes() == (root / "copy/keep.txt").read_bytes() == b"original"
    assert [file.name for file in (root / "copy").iterdir()] == ["keep.txt"]
    assert not list(target.iterdir())
    from namisync.interfaces.service import NamiSyncService
    from namisync.interfaces.web.paths import AppPaths

    paths = AppPaths.from_root(data)
    with NamiSyncService(paths.ledger, paths.history) as service:
        history = child._FullRail.history(service)
    assert {item[1] for item in expected} <= {row[1] for row in host["history"]}
    assert all(row in history for row in host["history"])
