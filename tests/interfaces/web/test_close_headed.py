"""Installed-wheel headed journey: closing the window during a restore (M2-B3b O6)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from uuid import uuid4

import pytest

from _page_journey import installed_page
from _headed_native import clean_child_environment, require_absolute_local_test_root, scenario_deadline
from tests.conftest import HeadedInstalledWheel


_CHILD = Path(__file__).with_name("_close_headed_child.py")
# In place of the bridge's 35 s for a handler at close; the restore is held longer.
_HANDLER_BOUND = 1.0
_WAITS = "NamiSync closes when the restore finishes."


@pytest.mark.headed
@pytest.mark.background_headed
def test_the_window_waits_for_its_restore_says_so_and_closes_by_itself(
    headed_installed_wheel: HeadedInstalledWheel, tmp_path: Path,
) -> None:
    from namisync.interfaces.web.paths import AppPaths

    root = require_absolute_local_test_root(tmp_path.resolve())
    data, evidence, local, kept, later = (
        root / name for name in ("data", "evidence", "localappdata", "kept", "later"))
    for directory in (data, evidence, local, kept, later):
        directory.mkdir(parents=True)
    paths = AppPaths.from_root(data)
    environment = {**clean_child_environment(), "LOCALAPPDATA": str(local)}

    def cli(*arguments: str) -> dict:
        """The installed CLI against the journey's own databases."""

        completed = subprocess.run(
            [str(headed_installed_wheel.python), "-m", "namisync", *arguments,
             "--database", str(paths.ledger), "--history-database", str(paths.history), "--json"],
            cwd=root, env=environment, capture_output=True, text=True, timeout=120, check=False,
        )
        assert completed.returncode == 0, completed.stdout[-2000:] + completed.stderr[-2000:]
        return json.loads(completed.stdout)

    cli("inventory", str(kept))
    cli("backup")
    (backup,) = data.glob("ledger.db.backup-*")
    cli("inventory", str(later))

    token = uuid4().hex
    title = f"NamiSync Close {token}"
    screenshot = evidence / "closing.png"
    args = (
        headed_installed_wheel.python, _CHILD, "--data-dir", data, "--evidence-dir", evidence,
        "--screenshot", screenshot, "--backup", backup, "--handler-bound", str(_HANDLER_BOUND),
        "--mutex", rf"Local\NamiSync.Close.{token}", "--title", title,
    )
    # Leaving the journey posts the third close request, which ends the restore,
    # and requires that the window then closes and the host returns.
    with installed_page(headed_installed_wheel, args, title, evidence, scenario_deadline(150.0)) as (_, initial):
        report = initial["report"]
        (evidence / "report.json").write_text(json.dumps(report, indent=1, sort_keys=True), encoding="utf-8")
        for name in ("waiting", "asked_again"):
            observed = report[name]
            assert (observed["first"], observed["later"]) == (_WAITS, _WAITS), report
            assert observed["shown"] is True and observed["in_view"] is True, report
        assert report["waiting"]["frames"] > 10, "the window kept drawing"
        assert report["restoring"] is True
        assert report["capture"][0] > 0 and screenshot.is_file()

    log = paths.log_file.read_text(encoding="utf-8")
    assert "shutdown.attempt_failed" not in log and "shutdown.complete" in log, log
    cli("check")
    locations = json.dumps(cli("locations"), ensure_ascii=False)
    assert "kept" in locations and "later" not in locations
    (restored,) = cli("history", "--kind", "restore")["runs"]
    assert restored["current_state"] == "completed", restored
