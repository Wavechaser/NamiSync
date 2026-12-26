"""Installed Browse controls, volume table, contrast and exit during a stalled read."""

import json
import shutil
from pathlib import Path
from uuid import uuid4

import pytest

from _headed_native import require_absolute_local_test_root, scenario_deadline
from _page_journey import installed_page
from tests.conftest import HeadedInstalledWheel
from namisync.interfaces.service import NamiSyncService
from namisync.interfaces.web.paths import AppPaths
from tests.interfaces.web._drain_fixtures import _wait_terminal


@pytest.mark.headed
@pytest.mark.background_headed
def test_browse_setup(headed_installed_wheel: HeadedInstalledWheel, tmp_path: Path) -> None:
    data, evidence, screenshots = (
        require_absolute_local_test_root(tmp_path.resolve() / name)
        for name in ("data", "evidence", "screenshots")
    )
    for folder in (data, evidence, screenshots):
        folder.mkdir()
    token = uuid4().hex
    title = f"NamiSync Browse {token}"
    args = (
        headed_installed_wheel.python, Path(__file__).with_name("_browse_headed_child.py"),
        "--data-dir", data, "--evidence-dir", evidence, "--screenshot-dir", screenshots,
        "--paths", "{}", "--mutex", rf"Local\NamiSync.Browse.{token}", "--title", title,
    )
    with installed_page(headed_installed_wheel, args, title, evidence, scenario_deadline(90)) as (_, initial):
        report = initial["report"]
    assert [row["requested"] for row in report["window"]] == [[1280, 800], [1024, 640]]
    for window in report["window"]:
        assert window["outer"] == [int(value * window["scale"]) for value in window["requested"]], window
    assert all(a > b for a, b in zip(report["default"]["viewport"], report["minimum"]["viewport"])), report
    for size in ("default", "minimum"):
        row = report[size]
        assert row["cards"] == ["Compare folders", "Storage"]
        assert row["fits"] and row["bar"] > 0 and 0 <= int(row["meter"]) <= 100, row
        assert row["headings"] == ["Volume", "Space", "Type", "Connection", "Filesystem"]
        assert row["off"] and row["locked"] == ["Compare", "Scan"]
        assert row["draft"] == r"C:\Draft"
        assert "Browse folders and storage." in row["rail"] and r"A:C:\Draft" in row["rail"]
    narrow = report["minimum"]
    assert narrow["stalled"] and narrow["contrast"] and narrow["focus"] != "none", narrow
    assert narrow["sorted"] == "Space, sorted ascending"
    assert report["cleared"] == {"focus": "setup-a-path", "value": ""}


@pytest.mark.headed
@pytest.mark.background_headed
def test_browse_comparison(headed_installed_wheel: HeadedInstalledWheel, tmp_path: Path) -> None:
    data, evidence, screenshots, a, b = (
        require_absolute_local_test_root(tmp_path.resolve() / name)
        for name in ("data", "evidence", "screenshots", "A", "B")
    )
    for folder in (data, evidence, screenshots, a, b):
        folder.mkdir()
    (a / "alone").mkdir()
    (a / "alone" / "child").touch()
    (a / "pair").mkdir()
    (b / "pair").mkdir()
    (b / "pair" / "same").write_bytes(b"expected")
    shutil.copy2(b / "pair" / "same", a / "pair" / "same")
    paths = AppPaths.from_root(data)
    with NamiSyncService(paths.ledger, paths.history) as service:
        seed = service.start_baseline(root_path=str(b))
        _wait_terminal(service._dispatcher, seed.session_id)
        service.close_session(seed.session_id)
    (a / "file.txt").write_text("a")
    (b / "File.txt").write_text("other")
    (b / "other").touch()
    token = uuid4().hex
    title = f"NamiSync Comparison {token}"
    args = (
        headed_installed_wheel.python, Path(__file__).with_name("_comparison_headed_child.py"),
        "--data-dir", data, "--evidence-dir", evidence, "--screenshot-dir", screenshots,
        "--paths", json.dumps({"a": str(a), "b": str(b)}),
        "--mutex", rf"Local\NamiSync.Comparison.{token}", "--title", title,
    )
    with installed_page(headed_installed_wheel, args, title, evidence, scenario_deadline(90)) as (_, initial):
        report = initial["report"]
    assert [row["requested"] for row in report["window"]] == [[1280, 800], [1024, 640]]
    for window in report["window"]:
        assert window["outer"] == [int(value * window["scale"]) for value in window["requested"]], window
    for size in ("default", "minimum"):
        result = report[size]
        assert result["send"] and result["fits"] and result["height"] >= 72 and not result["checkboxes"], result
        assert any("Case and metadata differ" in row for row in result["rows"])
        assert "A recorded" in result["status"] and "B recorded" in result["status"]
    assert "Only in A, 1 item" in report["default"]["rows"][0]
    assert "alone" in report["folder"]["path"] and "child" in report["folder"]["rows"][0]
    assert report["minimum"]["forced"] and "File.txt" in report["minimum"]["details"]
    assert report["minimum"]["details"].count("Missing") == 2
    assert "recorded" not in report["off"]["status"]
    assert "B → A" in report["review"]["text"] and "1 eligible" in report["review"]["text"]
    assert all(str(root / "pair") in report["folder_review"]["text"] for root in (a, b))
    assert "1 of 1 adopted" in report["history"]["text"]
    assert report["review"]["fits"] and report["off"]["no_adoption"]
    assert "Skipped 0" in report["adopted"]["text"]
    with NamiSyncService(paths.ledger, paths.history) as service:
        adoption, run, baseline = service.list_history_page().runs
        assert baseline.activity_kind == "baseline"
        assert adoption.activity_kind == "adoption" and adoption.phases[0].items_done == 1
        assert (run.activity_kind, run.source_context, run.target_context) == ("comparison", str(a), str(b))
        assert [p.status for p in run.phases] == ["completed", "completed"]
        assert len(service.list_locations().locations) == 2
    draft = report["draft"]
    assert draft["source"] == str(a) and draft["target"] == str(b) and draft["editable"]
    assert sorted(draft["cards"]) == ["Comparison ready", "New task"], draft
