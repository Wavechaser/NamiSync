"""Installed Browse controls, volume table, contrast and exit during a stalled read."""

from pathlib import Path
from uuid import uuid4

import pytest

from _headed_native import require_absolute_local_test_root, scenario_deadline
from _page_journey import installed_page
from tests.conftest import HeadedInstalledWheel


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
