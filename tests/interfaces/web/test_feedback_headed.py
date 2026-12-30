"""Check the installed worker against Explorer with controlled desktop tasks."""

import json
import winreg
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
        ["paused", None], ["none", None], ["error", None], True, ["none", None],
    ], report


@pytest.mark.headed
@pytest.mark.native_desktop
def test_installed_completion_banner(headed_installed_wheel: HeadedInstalledWheel, tmp_path: Path):
    """Visible banner witness. The API return alone cannot establish visibility."""
    root = require_absolute_local_test_root(tmp_path.resolve())
    data, evidence = root / "data", root / "evidence"
    data.mkdir()
    evidence.mkdir()
    token = uuid4().hex
    app_id = f"NamiSync.Test.{token}"
    key = rf"Software\Classes\AppUserModelId\{app_id}"
    title = f"NamiSync notification test {token}"
    args = (
        headed_installed_wheel.python, Path(__file__).with_name("_notifications_headed_child.py"),
        "--data-dir", data, "--evidence-dir", evidence, "--screenshot-dir", evidence,
        "--paths", json.dumps({"id": app_id}), "--mutex", rf"Local\{app_id}", "--title", title,
    )
    with pytest.raises(FileNotFoundError):
        winreg.OpenKey(winreg.HKEY_CURRENT_USER, key)
    try:
        with installed_page(headed_installed_wheel, args, title, evidence, scenario_deadline(90)) as (_, initial):
            report = initial["report"]
        defaults = ["sync-execution", "baseline", "verify", "rebaseline"]
        assert report["settings"] == {
            "defaults": defaults, "off": True, "saved": defaults + ["storage"], "overflow": False,
        }
        assert json.loads((data / "notifications.json").read_text()) == defaults + ["storage"]
        assert report["disable"] == {"off": True}
        with pytest.raises(FileNotFoundError):
            winreg.OpenKey(winreg.HKEY_CURRENT_USER, key)
        assert report["result"] == {"sent": True}, report["result"]
    finally:
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
        except FileNotFoundError:
            pass
