"""Installed-wheel headed journey for the Data page's purge and forget (M2-B3a O5)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from uuid import uuid4

import pytest

import _data_headed_child as child
from _page_journey import installed_page
from _headed_native import clean_child_environment, require_absolute_local_test_root, scenario_deadline
from tests.conftest import HeadedInstalledWheel


_CHILD = Path(__file__).with_name("_data_headed_child.py")
# Enough locations for the table to scroll at the minimum window.
_OTHERS = 12
_LEFTOVER = "ledger.db.migration-0123456789abcdef.tmp"
_UPDATE_BACKUP = "ledger.db.backup-v5-20261219T010203456789Z"


def _cli(installed: HeadedInstalledWheel, root: Path, databases: tuple[str, ...], *arguments: str) -> dict:
    """The installed CLI against the journey's own databases and LOCALAPPDATA."""

    environment = clean_child_environment()
    local = require_absolute_local_test_root(root / "localappdata")
    local.mkdir(exist_ok=True)
    environment["LOCALAPPDATA"] = str(local)
    completed = subprocess.run(
        [str(installed.python), "-m", "namisync", *arguments, *databases, "--json"],
        cwd=root, env=environment, capture_output=True, text=True, timeout=120, check=False,
    )
    assert completed.returncode == 0, completed.stdout[-2000:] + completed.stderr[-2000:]
    return json.loads(completed.stdout)


def _assert_layout(measured: dict[str, object], *, scrolls: bool) -> None:
    assert measured["overflows"] == {"document": False, "panel": False, "page": False, "place": False}, measured
    assert all(measured["controls"].values()) and all(measured["scrolled"]["controls"].values()), measured
    assert measured["files"]["in_view"] is True, measured
    body = measured["body"]
    assert body["scroll_width"] <= body["client_width"], measured
    # Every location here shares a long parent: each row still shows its own
    # folder whole, and the start of the path.
    leaves = [leaf for leaf, whole in measured["leaves"] if whole]
    assert len(set(leaves)) == body["rows"] and measured["lead"] > 0, measured
    # A table squeezed to nothing would keep every control in view too.
    assert body["client_height"] >= 80, measured
    if scrolls:
        assert body["scroll_height"] > body["client_height"] and measured["scrolled"]["top"] > 0, measured


@pytest.mark.headed
@pytest.mark.background_headed
def test_data_page_purges_and_forgets_a_location_and_history_shows_both(
    headed_installed_wheel: HeadedInstalledWheel, tmp_path: Path,
) -> None:
    from namisync.interfaces.web.paths import AppPaths

    root = require_absolute_local_test_root(tmp_path.resolve())
    data, evidence, screenshots, library, target = (
        require_absolute_local_test_root(root / name)
        for name in ("data", "evidence", "screenshots", "library", "target"))
    others = [require_absolute_local_test_root(root / f"folder-{index:02}") for index in range(_OTHERS)]
    for directory in (data, evidence, screenshots, library, target, *others):
        directory.mkdir(parents=True)
    for index in range(6):
        (library / f"file-{index}.txt").write_bytes(b"NamiSync Data journey\r\n")

    # A synced pair whose source then lost two files, seen and acknowledged.
    paths = AppPaths.from_root(data)
    databases = ("--database", str(paths.ledger), "--history-database", str(paths.history))

    def cli(*arguments: str) -> dict:
        return _cli(headed_installed_wheel, root, databases, *arguments)

    planned = cli("sync", str(library), str(target), "--plan-only")
    cli("sync", str(library), str(target), "--commit", planned["token"])
    for folder in others:
        cli("inventory", str(folder))
    for index in (0, 1):
        (library / f"file-{index}.txt").unlink()
    location = str(cli("inventory", str(library))["location"]["location_id"])
    cli("missing", "acknowledge", "--location-id", location, "--all")
    (paths.ledger.parent / _LEFTOVER).write_bytes(b"x" * 2048)
    (paths.ledger.parent / _UPDATE_BACKUP).write_bytes(b"x" * 4096)
    library_files = {path.name: path.read_bytes() for path in library.iterdir()}
    target_files = {path.relative_to(target): path.read_bytes() for path in target.rglob("*") if path.is_file()}

    token = uuid4().hex
    title = f"NamiSync Data {token}"
    args = (
        headed_installed_wheel.python, _CHILD, "--data-dir", data,
        "--evidence-dir", evidence, "--screenshot-dir", screenshots,
        "--paths", json.dumps({"library": str(library)}), "--mutex", rf"Local\NamiSync.Data.{token}", "--title", title,
    )
    with installed_page(headed_installed_wheel, args, title, evidence, scenario_deadline(300.0)) as (_, initial):
        report = initial["report"]
    (evidence / "report.json").write_text(json.dumps(report, indent=1, sort_keys=True), encoding="utf-8")
    for name in child.SCREENSHOTS:
        assert report["screenshots"][name][0] > 0 and (screenshots / f"{name}.png").is_file(), name

    opened = report["opened"]
    assert (opened["entrance"], opened["current"]) == ("History and Data", "page")
    assert opened["listed"] == _OTHERS + 2 and opened["notice"] == ""
    assert opened["row"][0] == str(library) and opened["row"][3:] == ["6", "0", "2"]
    assert {name: opened["counts"][name] for name in ("Rows", "Missing", "Acknowledged", "Sync pairings")} == {
        "Rows": "6", "Missing": "0", "Acknowledged": "2", "Sync pairings": "1"}
    files = " ".join(opened["files"])
    assert _LEFTOVER in files and _UPDATE_BACKUP in files and "version 5" in files

    # One dialog holds the place, the count and the paired-rows warning.
    asked = report["purge_asked"]
    assert asked["open_dialogs"] == 1 and asked["cancel_focused"] is True
    assert asked["lines"] == [str(library), "2 acknowledged-missing rows · 2 file pairs"]
    assert len(asked["notes"]) == 1 and asked["notes"][0].startswith(
        "2 of these rows still have recorded file correspondence as the source side of a sync")
    purged = report["purged"]
    assert purged["notice"] == f"Purged 2 rows from {library}. History lists the run."
    assert (purged["counts"]["Rows"], purged["counts"]["Acknowledged"]) == ("4", "0")
    assert purged["listed"] == opened["listed"] and purged["purge_offered"] is False
    assert purged["focus_on_page"] is True
    assert report["purge_history"]["runs"][0][:3] == ["Purge", "Purge completed", f"Recorded at {library}"]

    minimum = report["minimum"]
    assert minimum["notice"] == "", "a result seen is not shown on the next visit"
    _assert_layout(opened["layout"], scrolls=False)  # measured; may or may not scroll
    _assert_layout(minimum["layout"], scrolls=True)
    assert minimum["layout"]["viewport"][0] <= child.MINIMUM[0] and minimum["layout"]["viewport"][1] <= child.MINIMUM[1]

    asked = report["forget_asked"]
    assert asked["open_dialogs"] == 1
    assert asked["lines"] == [str(library), "4 inventory rows · 1 sync pairing · 4 file pairs"]
    assert asked["notes"] == ["1 recorded run keeps its other side, with this location cleared."]
    forgot = report["forgot"]
    assert forgot["notice"] == f"Forgot {library} (4 rows). History lists the run."
    assert forgot["listed"] == opened["listed"] - 1 and forgot["place"] == "No location selected"
    assert forgot["focus_on_page"] is True
    runs = report["forget_history"]["runs"]
    was = f"Recorded at {library}"  # each run's own path, its location forgotten or not
    assert runs[0][:3] == ["Forget", "Forget completed", was]
    assert runs[1][:3] == ["Purge", "Purge completed", was]

    # The ledger alone changed, and only for that location.
    assert {path.name: path.read_bytes() for path in library.iterdir()} == library_files
    assert {path.relative_to(target): path.read_bytes() for path in target.rglob("*") if path.is_file()} == target_files
    listed = cli("locations")
    assert str(library) not in json.dumps(listed, ensure_ascii=False).replace("\\\\", "\\")
