"""Installed-wheel headed journey for the History page, Open in Setup (M2-B6 O3) and Previous run (M2-B9b)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from uuid import uuid4

import pytest

import _history_headed_child as child
from _db_fixtures import seed_prunable_run
from _page_journey import installed_page
from _headed_native import clean_child_environment, require_absolute_local_test_root, scenario_deadline
from tests.conftest import HeadedInstalledWheel


_CHILD = Path(__file__).with_name("_history_headed_child.py")
# Enough runs before the sync for the run list to scroll at the minimum window.
_INVENTORY_RUNS = 14
# Enough items for an item page to scroll at either window size.
_FILES = 40


def test_history_child_keeps_the_production_host() -> None:
    source = "".join(path.read_text(encoding="utf-8")
                     for path in (_CHILD, _CHILD.with_name("_page_journey.py")))
    assert "host.run_desktop(" in source
    assert "_production_commands" not in source and "headed_command_extension" not in source
    assert "evaluate_js" not in source and "ExecuteScriptAsync" not in source


def _record_inventory_runs(installed: HeadedInstalledWheel, root: Path, data: Path, folder: Path) -> None:
    """Earlier History runs, recorded by the installed CLI against the journey's own databases."""
    from namisync.interfaces.web.paths import AppPaths

    paths = AppPaths.from_root(data)
    environment = clean_child_environment()
    local = require_absolute_local_test_root(root / "localappdata")
    local.mkdir(exist_ok=True)
    environment["LOCALAPPDATA"] = str(local)
    for _ in range(_INVENTORY_RUNS):
        completed = subprocess.run(
            [str(installed.python), "-m", "namisync", "inventory", str(folder),
             "--database", str(paths.ledger), "--history-database", str(paths.history), "--json"],
            cwd=root, env=environment, capture_output=True, text=True, timeout=120, check=False,
        )
        assert completed.returncode == 0, completed.stderr[-2000:]


def _assert_layout(measured: dict[str, object], view: str, *, scrolls: bool) -> None:
    """The document and the page never scroll; the shown table's body does, under
    the header, the detail bar and the pager, which all stay in view."""
    assert measured["view"] == view
    assert measured["document_overflows"] is False, measured
    assert measured["panel_overflows"] is False, measured
    assert measured["page_overflows"] is False, measured
    body = measured["body"]
    assert body["overflow_y"] == "auto"
    assert body["bottom"] <= body["pager_top"] + 1, "the table body ends above its pager"
    for facts in (measured["before"], measured["scrolled"]):
        if facts is None:
            continue
        assert facts["document_scroll"] == [0, 0]
        assert facts["header_in_view"] is True and facts["pager_in_view"] is True, measured
        if view == "detail":
            assert facts["bar_in_view"] is True and facts["open_setup_in_view"] is True, measured
    if scrolls:
        assert body["scroll_height"] > body["client_height"], measured
        assert measured["scrolled"]["body_scroll_top"] > 0, "the body is the scroll container"


@pytest.mark.headed
@pytest.mark.background_headed
def test_history_layout_and_open_in_setup_create_one_task_with_the_run_folders(
    headed_installed_wheel: HeadedInstalledWheel, tmp_path: Path,
) -> None:
    root = require_absolute_local_test_root(tmp_path.resolve())
    data = require_absolute_local_test_root(root / "data")
    evidence = require_absolute_local_test_root(root / "evidence")
    screenshots = require_absolute_local_test_root(root / "screenshots")
    folders = {name: require_absolute_local_test_root(root / name) for name in ("source", "target", "scanned")}
    for directory in (data, evidence, screenshots, *folders.values()):
        directory.mkdir(parents=True, exist_ok=True)
    for index in range(_FILES):
        (folders["source"] / f"file-{index:02}.txt").write_bytes(b"NamiSync History journey\r\n")
    (folders["scanned"] / "item.txt").write_bytes(b"scanned\r\n")
    _record_inventory_runs(headed_installed_wheel, root, data, folders["scanned"])
    from namisync.interfaces.service import NamiSyncService
    from namisync.interfaces.web.paths import AppPaths

    pair = AppPaths.from_root(data)
    seed_prunable_run(pair.history)
    with NamiSyncService(pair.ledger, pair.history) as service:
        assert service.commit_prune(service.review_prune().token).stage_one.items == 1

    paths = {"source": str(folders["source"]), "target": str(folders["target"])}
    token = uuid4().hex
    title = f"NamiSync History {token}"
    args = (
        headed_installed_wheel.python, _CHILD, "--data-dir", data,
        "--evidence-dir", evidence, "--screenshot-dir", screenshots,
        "--paths", json.dumps(paths), "--mutex", rf"Local\NamiSync.History.{token}", "--title", title,
    )
    with installed_page(headed_installed_wheel, args, title, evidence, scenario_deadline(300.0)) as (_, initial):
        report = initial["report"]
    (evidence / "report.json").write_text(json.dumps(report, indent=1, sort_keys=True), encoding="utf-8")
    for name in child.SCREENSHOTS:
        assert (screenshots / f"{name}.png").is_file(), name
        assert report["screenshots"][name][0] > 0, name

    assert report["sync"]["execution"] == "completed"
    activities = report["list_default"]["activities"]
    assert activities[0] == "Sync" and len(activities) == _INVENTORY_RUNS + 3, activities

    # Layout at the default window and at the host's minimum: only a table body scrolls.
    _assert_layout(report["list_default"]["layout"], "list", scrolls=False)  # measured; may or may not overflow
    _assert_layout(report["detail_default"]["layout"], "detail", scrolls=True)
    _assert_layout(report["detail_minimum"]["layout"], "detail", scrolls=True)
    _assert_layout(report["list_minimum"]["layout"], "list", scrolls=True)
    default, minimum = (report[name]["layout"]["viewport"] for name in ("detail_default", "detail_minimum"))
    assert minimum[0] <= child.MINIMUM[0] and minimum[1] <= child.MINIMUM[1] < default[1], (default, minimum)
    assert report["detail_default"]["folders"] == [f"Source:{paths['source']}", f"Target:{paths['target']}"]

    # Open in Setup: one new task whose draft Setup holds the run's folders,
    # checked as typed paths, the default options and the note; focus on Setup.
    opened = report["opened"]
    assert opened["added"] == 1 and opened["setups"] == ["default"], "a double click creates one task"
    shown = opened["form"]
    assert shown["mode"] == "sync-plan"
    assert shown["source"] == {"value": paths["source"], "state": "resolved"}
    assert shown["target"] == {"value": paths["target"], "state": "resolved"}
    assert shown["options"] == report["sync"]["defaults"], "every option starts at the current default"
    started = opened["started"].removeprefix("Started ").split(" · ")[0]
    assert shown["status"] == [child.NOTE.format(started=started)]
    assert shown["heading_focused"] is True, "Setup's heading takes the focus History dropped"
    assert opened["later"]["source"] == shown["source"]
    # History kept its place: the run is open again on return.
    assert report["returned"]["times"] == opened["started"]
    # A note (M2-B11): typed, saved with Enter and read back from History.
    editing = report["note_editing"]
    assert editing["pasted"] in ("before the move", "beforethe move"), "pasted lines become one line"
    assert editing["value"] == "before the move \U0001f30a"
    assert editing["caret"] == [11, 11] and editing["same"] is True, "typing keeps the field and its caret"
    assert editing["count"] == "239 characters left"
    assert editing["in_view"] is True, "the editor shows whole at the minimum window"
    _assert_layout(editing["layout"], "detail", scrolls=True)
    assert report["note_saved"] == {
        "saved": "Note:before the move \U0001f30a", "focused": True, "read": "Note:before the move \U0001f30a"}
    with NamiSyncService(pair.ledger, pair.history) as service:
        assert [run.note for run in service.list_history(100) if run.note] == ["before the move \U0001f30a"]
    assert "All recorded details pruned (1 item)" in report["pruned"]["holds"]
    assert report["pruned"]["empty"] == "Items pruned."
    assert report["pruned"]["counts"].startswith("1 item")
    # Previous run (M2-B9b): the synced task, replaced through Edit setup, leaves
    # its run in History. The new task's link opens it with Enter, Back to task
    # takes the focus and with Enter returns it to the link; from the rail or the
    # run list the same run goes back to the runs.
    assert report["replaced"] == {
        "before": False, "label": "Previous run", "name": "Previous run in History", "focused": True, "tab": 0,
        "in_view": True, "unclipped": True, "beside_details": True, "old_gone": True, "predecessor": True,
        "run_known": True, "kept": None,
    }
    assert report["previous_run_back"] == {
        "focus_on_back": True, "times": opened["started"], "folders": report["detail_default"]["folders"], "task_shown": False,
        "returned": True, "rail": [opened["started"], True, None], "listed": True}
