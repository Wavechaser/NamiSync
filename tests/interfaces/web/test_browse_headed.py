"""Installed Browse setup, comparison and storage journeys."""

import _winapi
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
from tests.interfaces.web._drain_fixtures import _recovery_desktop, _release_terminal, _wait_terminal, _wait_terminal_snapshot


def _browse_journey(
    installed: HeadedInstalledWheel, name: str, data: Path, evidence: Path, screenshots: Path, **paths: Path,
) -> dict:
    token = uuid4().hex
    title = f"NamiSync {name} {token}"
    args = (
        installed.python, Path(__file__).with_name(f"_{name.lower()}_headed_child.py"),
        "--data-dir", data, "--evidence-dir", evidence, "--screenshot-dir", screenshots,
        "--paths", json.dumps({key: str(path) for key, path in paths.items()}),
        "--mutex", rf"Local\NamiSync.{name}.{token}", "--title", title,
    )
    with installed_page(installed, args, title, evidence, scenario_deadline(90)) as (_, initial):
        report = initial["report"]
    assert [row["requested"] for row in report["window"]] == [[1280, 800], [1024, 640]]
    for window in report["window"]:
        assert window["outer"] == [int(value * window["scale"]) for value in window["requested"]], window
    return report


@pytest.mark.headed
@pytest.mark.background_headed
def test_browse_setup(headed_installed_wheel: HeadedInstalledWheel, tmp_path: Path) -> None:
    data, evidence, screenshots = (
        require_absolute_local_test_root(tmp_path.resolve() / name)
        for name in ("data", "evidence", "screenshots")
    )
    for folder in (data, evidence, screenshots):
        folder.mkdir()
    folder, file = tmp_path / "日本語 folder", tmp_path / "item.txt"
    folder.mkdir()
    file.touch()
    report = _browse_journey(headed_installed_wheel, "Browse", data, evidence, screenshots, folder=folder, file=file)
    assert report["source_choice"] == {"source": str(folder), "target": ""}
    assert report["refused"] == {
        "outside": True, "a": str(folder), "b": "", "highlight": "solid", "cleared": "none",
    }
    assert all(a > b for a, b in zip(report["default"]["viewport"], report["minimum"]["viewport"])), report
    for size in ("default", "minimum"):
        row = report[size]
        assert row["cards"] == ["Compare folders", "Storage"]
        assert row["fits"] and row["bar"] > 0 and 0 <= int(row["meter"]) <= 100, row
        gap, end, overlap = row["actions"]
        assert 0 < gap <= 20 and abs(end) < 1 and overlap > 0, row
        start, gap, end, overlap = row["tools"]
        assert abs(start) < 1 and 0 < gap <= 20 and abs(end) < 1 and overlap > 0, row
        width, right, left, name, top, bottom, track = row["geometry"]
        assert round(width) == 24 and right < left and name <= top < bottom <= track, row["geometry"]
        assert row["driveCount"] == 4 and row["usb"] and row["network"], row
        assert row["off"] and row["locked"] == ["Compare", "Scan"]
        assert row["draft"] == r"C:\Draft"
        assert "Browse folders and storage." in row["rail"] and r"A:C:\Draft" in row["rail"]
    narrow = report["minimum"]
    assert narrow["stalled"] and narrow["contrast"] and narrow["focus"] != "none", narrow
    assert report["default"]["columns"] >= 2 and report["intermediate"]["columns"] == narrow["columns"] == 1
    assert report["sort_options"] == {"options": 8, "visible": True, "fits": True, "width": 184}
    assert narrow["sorted"] == "Drive letter · Z to A" and narrow["letters"] == report["default"]["letters"][::-1]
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
    report = _browse_journey(headed_installed_wheel, "Comparison", data, evidence, screenshots, a=a, b=b)
    for size in ("default", "minimum"):
        result = report[size]
        assert result["send"] and result["fits"] and result["height"] >= 72 and not result["checkboxes"], result
        assert any("Case and metadata differ" in row for row in result["rows"])
        assert result["styled"], result
        assert "A recorded" in result["status"] and "B recorded" in result["status"]
    assert report["paths"] == {"immediate": True, "groups": [
        ["A", "Copy path", "Open in Explorer", "Properties"],
        ["B", "Copy path", "Open containing folder"],
    ]}
    assert report["keyboard_menu"] == {"fits": True, "focus": True}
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


@pytest.mark.headed
@pytest.mark.background_headed
def test_browse_reopen(headed_installed_wheel: HeadedInstalledWheel, tmp_path: Path) -> None:
    root = require_absolute_local_test_root(tmp_path)
    a, b = root / "A", root / "B"
    evidence, screenshots = root / "evidence", root / "screenshots"
    for folder in (a, b, evidence, screenshots):
        folder.mkdir()
    (a / "before").touch()
    with _recovery_desktop(root) as (_, registry, _store):
        for kind, paths in (("comparison", (str(a), str(b), True)), ("storage", (str(b),))):
            task = registry.create_task_shell(uuid4().hex).task_id
            run = getattr(registry, "start_" + kind)(
                task, None, *paths, command_id=uuid4().hex, wire_intent=(kind, task))
            assert _wait_terminal_snapshot(registry, task, run.session_id)["session_state"] == "completed"
            _release_terminal(registry, task, run.session_id)
    (b / "after").touch()
    report = _browse_journey(headed_installed_wheel, "Reopen", root / "app", evidence, screenshots, a=a, b=b)
    assert report["storage"] == {"path": str(b), "a": "", "record": False, "back": False}
    assert report["comparison"] == {"a": str(a), "b": str(b), "record": True, "storage": "", "back": False}
    assert report["fresh"] == {"fits": True, "recorded": True}
    assert report["draft"] == {"source": str(a), "target": str(b), "editable": True}


@pytest.mark.headed
@pytest.mark.background_headed
def test_browse_storage(headed_installed_wheel: HeadedInstalledWheel, tmp_path: Path) -> None:
    data, evidence, screenshots, root, other = (
        require_absolute_local_test_root(tmp_path.resolve() / name)
        for name in ("data", "evidence", "screenshots", "First", "Second")
    )
    for folder in (data, evidence, screenshots, root, other):
        folder.mkdir()
    (root / "nested").mkdir()
    (root / "nested" / "inside.bin").write_bytes(b"x" * (256 * 1024 - 1))
    (root / "direct.bin").write_bytes(b"y" * (64 * 1024 - 1))
    (other / "new.bin").write_bytes(b"new")
    _winapi.CreateJunction(str(root), str(other / "link"))
    wide = root.parent / "Wide"
    wide.mkdir()
    for i in range(260):
        (wide / f"empty-{i}").mkdir()
    (wide / "Zebra").mkdir()
    (wide / "Zebra" / "end.bin").write_bytes(b"end")
    # Force more path lines than the header can display even at the default width.
    studio = root.parent.joinpath(*(["Worldwide production recordings"] * 4), "Studio")
    for name, kib in {
        "Projects/Film/Camera/Day 01 extended recordings": 220, "Projects/Film/Camera/Day 02": 100,
        "Projects/Film/Audio": 90, "Projects/Film": 35, "Projects/Posters": 80,
        "Photos/2026/Coast/Originals": 120, "Photos/2026/City": 45, "Photos/2025": 75,
        "Music/Sessions/Mix": 110, "Music": 15, "Reference material and notes": 65,
        "Exports": 24, ".synctrash": 12, "": 9,
    }.items():
        directory = studio / name
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "sample.dat").write_bytes(bytes(kib * 1024))
    _winapi.CreateJunction(str(root), str(studio / "Photos" / "link"))
    report = _browse_journey(headed_installed_wheel, "Storage", data, evidence, screenshots,
                             root=root, other=other, studio=studio, wide=wide)
    chart = report["chart"]
    icicle = report["icicle"]
    assert icicle["linked"] and icicle["compact"] and icicle["labels"] == [True, True], icicle
    assert icicle["toolbar"] and icicle["clear"] and icicle["wraps"], icicle
    assert icicle["endVisible"], icicle
    assert icicle["path"] == list(studio.parts) and icicle["disabled"] == [True] * (len(studio.parts) - 1) + [False]
    assert chart["preview"] == "Projects › Film › Camera › Day 01 extended recordings"
    drive = report["drive"]
    assert drive["fit"] and drive["folded"][1:] == pytest.approx([44, 44], abs=0.1), drive
    assert drive["folded"][0] > drive["expanded"][0], drive
    assert drive["restored"] == drive["expanded"], drive
    assert drive["expanded"] == pytest.approx([sum(drive["expanded"]) * f for f in (0.35, 0.15, 0.5)], abs=2)
    assert 0 < icicle["gap"] < 25, icicle
    assert "nested" in report["keyboard"]["path"]
    assert "Studio" in icicle["root"] and icicle["accent"], icicle
    assert icicle["stepped"] == [1, 0.9, 0.8, 0.7, 0.6] and icicle["wrapped"], icicle
    black, white = "rgb(0, 0, 0)", "rgb(255, 255, 255)"
    if icicle["contrast"]:
        assert icicle["light"] == [white, white, black, black, black] and icicle["dark"] == [black] * 5, icicle
    else:
        assert icicle["fallback"], icicle
    assert icicle["wider"] and chart["sameEdge"] and chart["opacity"] > icicle["opacity"] > chart["muted"] == 0.5, chart
    assert chart["fits"] and chart["hidden"] == "true" and chart["depths"] == 5, chart
    assert chart["path"] == 4 and "Projects" in chart["match"], chart
    assert "Day 01" in report["deep"]["path"] and "sample.dat" in report["deep"]["first"]
    assert report["deep"]["root"] == "Film" and report["deep"]["depth"] == "2"
    assert ".synctrash" in report["trash"]["path"]
    assert report["trash"]["ancestor"] == "Studio" and report["trash"]["current"] == ".synctrash"
    assert report["trash"]["fit"] and len(report["trash"]["links"]) == 5 and report["projects"]["current"] == "Projects"
    assert any("Photos" in link and "Partial" in link for link in report["trash"]["links"])
    for size in ("default", "full", "minimum", "narrow"):
        result = report[size]
        assert result["fits"] and not result["bars"] and result["aligned"], result
        assert result["columns"] == ["Name", "Size", "Modified", "Contents"], result
        assert result["widths"][0] > result["widths"][1] > 0, result
        assert len(result["modified"]) == 16 and result["contents"] == "1 file, 0 folders", result
    full, minimum, narrow = report["full"], report["minimum"], report["narrow"]
    assert full["widths"][1:] == minimum["widths"][1:] == report["default"]["widths"][1:]
    assert full["widths"][0] > minimum["widths"][0], (full, minimum)
    assert abs(sum(full["widths"]) - full["available"]) <= 1, full
    assert narrow["scroll"] > 0 and narrow["reachable"], narrow
    name, size_width, modified, contents = narrow["before"]
    assert narrow["widths"] == [name + 8, size_width, modified, contents - 8], narrow
    for size in ("default", "minimum"):
        result = report[size]
        assert not result["disclosure"] and "2 files, 1 folder" in result["totals"], result
        assert "320.00 KiB" in result["totals"] and result["share"] == "80% of scanned folder", result
        assert "262143 bytes" in result["tooltip"], result
        folder_row, file_row = result["rows"]
        assert "nested" in folder_row and "256.00 KiB" in folder_row
        assert "direct.bin" in file_row and "64.00 KiB" in file_row
    assert report["minimum"]["collapsed"]
    assert report["forced_chart"] == {
        "outlined": True, "opaque": True, "neutral": True, "contrast": True, "readable": True,
    }
    assert report["minimum"]["forced"] and report["minimum"]["focus"], report["minimum"]
    assert "nested" in report["folder"]["path"] and len(report["folder"]["rows"]) == 1
    assert "direct.bin" in report["sorted"]["rows"][0] and "nested" in report["sorted"]["rows"][1]
    assert report["draft"]["a"] == str(root / "nested")
    replaced = report["replacement"]
    assert replaced["cards"] == ["Storage ready"] and len(replaced["rows"]) == 2, replaced
    assert "Not scanned" in replaced["rows"][0] and "new.bin" in replaced["rows"][1]
    assert replaced["aligned"] and replaced["tooltip"] == "link Not scanned", replaced
    assert "Some entries were skipped" in replaced["notice"]
    assert report["first_back"]["disabled"]
    assert report["setup"] == {"path": str(other), "a": str(root / "nested")}
    window = report["window_match"]
    assert window["offscreen"] and "Zebra" in window["match"] and window["away"], window
    assert "end.bin" in report["last"]["row"] and not report["last"]["highlighted"]
    paths = AppPaths.from_root(data)
    with NamiSyncService(paths.ledger, paths.history) as service:
        assert not service.list_history_page().runs and not service.list_locations().locations
