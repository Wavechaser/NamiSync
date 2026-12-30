"""Check the installed worker against Explorer with controlled desktop tasks."""

import json
from pathlib import Path
from uuid import uuid4

import pytest

from _headed_native import require_absolute_local_test_root, scenario_deadline
from _page_journey import installed_page
from tests.conftest import HeadedInstalledWheel


@pytest.mark.headed
@pytest.mark.native_desktop
def test_installed_taskbar(headed_installed_wheel: HeadedInstalledWheel, tmp_path: Path):
    root = require_absolute_local_test_root(tmp_path.resolve())
    data, evidence = root / "data", root / "evidence"
    data.mkdir()
    evidence.mkdir()
    token = uuid4().hex
    title = f"NamiSync Taskbar {token}"
    args = (
        headed_installed_wheel.python, Path(__file__).with_name("_feedback_headed_child.py"),
        "--data-dir", data, "--evidence-dir", evidence, "--screenshot-dir", evidence,
        "--paths", json.dumps({}), "--mutex", rf"Local\NamiSync.Taskbar.{token}", "--title", title,
    )
    with installed_page(headed_installed_wheel, args, title, evidence, scenario_deadline(90)) as (_, initial):
        report = initial["report"]["result"]
    assert report["minimized"]
    assert report["calls"] == [
        ["normal", 35], ["indeterminate", None], ["normal", 65],
        ["paused", None], ["error", None], True, ["none", None],
    ], report
