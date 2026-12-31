"""Installed-wheel headed journey for the Data page: purge and forget (M2-B3a O5), and the
databases' check, backup and restore (M2-B3b O5)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from uuid import uuid4

import pytest

import _data_headed_child as child
from _db_fixtures import seed_prunable_run
from _page_journey import installed_page
from _headed_native import clean_child_environment, require_absolute_local_test_root, scenario_deadline
from tests.conftest import HeadedInstalledWheel


_CHILD = Path(__file__).with_name("_data_headed_child.py")
# Enough locations for the table to scroll at the minimum window.
_OTHERS = 24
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
    assert measured["overflows"] == {"document": False, "panel": False, "page": False, "list": False,
                                     "place": False}, measured
    assert all(measured["controls"].values()) and all(measured["scrolled"]["controls"].values()), measured
    assert measured["beside"] is True and measured["longPath"] is True, measured
    assert measured["serials"] is True and measured["separated"] is True, measured
    assert measured["headings"] == ["Location", "Volume", "Last recorded", "Rows", "Missing", "Acknowledged"], measured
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
def test_data_page_purges_forgets_and_restores_and_history_shows_each(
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

    source, plan_target = others[0], others[1]
    (source / "new.txt").write_bytes(b"to plan")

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
    seed_prunable_run(paths.history)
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
        "--paths", json.dumps(
            {"library": str(library), "source": str(source), "target": str(plan_target)}), "--mutex", rf"Local\NamiSync.Data.{token}", "--title", title,
    )
    with installed_page(headed_installed_wheel, args, title, evidence, scenario_deadline(300.0)) as (_, initial):
        report = initial["report"]
    (evidence / "report.json").write_text(json.dumps(report, indent=1, sort_keys=True), encoding="utf-8")
    for name in child.SCREENSHOTS:
        assert report["screenshots"][name][0] > 0 and (screenshots / f"{name}.png").is_file(), name

    opened = report["opened"]
    databases_shown = report["databases"]
    assert databases_shown["in_view"] is True
    assert (opened["entrance"], opened["current"]) == ("History and Data", "page")
    assert opened["listed"] == _OTHERS + 2 and opened["notice"] == ""
    assert opened["row"][0] == str(library) and opened["row"][3:] == ["6", "0", "2"]
    assert {name: opened["counts"][name] for name in ("Rows", "Missing", "Acknowledged", "Sync pairings")} == {
        "Rows": "6", "Missing": "0", "Acknowledged": "2", "Sync pairings": "1"}
    ledger_files, history_files = (" ".join(group) for group in databases_shown["files"])
    assert "1 leftover file, safe to delete" in ledger_files and "Before update" in ledger_files
    assert "No backups" in history_files
    for group, title in zip(databases_shown["files"], ("Ledger", "History"), strict=True):
        assert group[0].startswith(title) and "Main modified " in group[0]
        assert " total · Main " in group[0] and "WAL" in group[0]
    assert all("Not checked" in group[0] and "File details" in group[0] for group in databases_shown["files"])

    checked = report["checked"]
    assert checked["notice"] == "" and checked["running"] is True
    assert all("Passed check · " in group[0] for group in checked["databases"])
    backed_up = report["backed_up"]
    assert backed_up["notice"] == "Backed up both databases."
    assert [len(backups) for backups in backed_up["backups"]] == [2, 1]
    backup = paths.ledger.with_name(backed_up["backup"])
    assert backup.is_file() and backup.name.startswith("ledger.db.backup-g1-")

    # One dialog holds the place, the count and the paired-rows warning.
    asked = report["purge_asked"]
    assert asked["open_dialogs"] == 1 and asked["cancel_focused"] is True
    assert asked["lines"] == [str(library), "2 acknowledged-missing rows · 2 file pairs"]
    assert len(asked["notes"]) == 1 and asked["notes"][0].startswith(
        "2 of these rows still have recorded file correspondence as the source side of a sync")
    purged = report["purged"]
    assert purged["notice"] == f"Purged 2 rows from {library}. History recorded the run."
    assert (purged["counts"]["Rows"], purged["counts"]["Acknowledged"]) == ("4", "0")
    assert purged["listed"] == opened["listed"] and purged["purge_offered"] is False
    assert purged["focus_on_page"] is True
    assert report["purge_history"]["runs"][0][:3] == ["Purge", "Purge completed", f"Recorded at {library}"]

    asked = report["forget_asked"]
    assert asked["open_dialogs"] == 1
    assert asked["lines"] == [str(library), "4 inventory rows · 1 sync pairing · 4 file pairs"]
    assert asked["notes"] == ["1 recorded run keeps its other side, with this location cleared."]
    forgot = report["forgot"]
    assert forgot["notice"] == f"Forgot {library} (4 rows). History recorded the run."
    assert forgot["listed"] == opened["listed"] - 1 and forgot["place"] == "No location selected"
    assert forgot["focus_on_page"] is True
    runs = report["forget_history"]["runs"]
    was = f"Recorded at {library}"  # each run's own path, its location forgotten or not
    assert runs[0][:3] == ["Forget", "Forget completed", was]
    assert runs[1][:3] == ["Purge", "Purge completed", was]

    # The open plan is named, and nothing is replaced; its close lets the restore run.
    planned = report["plan_open"]
    assert not any(str(library) in pair for pair in planned["pairs"]), "a forgotten location leaves Recents"
    for asked in (report["refusal_asked"], report["restore_asked"]):
        assert asked["open_dialogs"] == 1 and asked["cancel_focused"] is True
        assert asked["lines"][0] == "" and asked["lines"][1].startswith("Backup of ")
        assert len(asked["notes"]) == 3 and asked["notes"][1].startswith("Close every open plan")
    refused = report["refused"]
    assert f"Ledger not restored. “{planned['named']}”." in refused["notice"]
    assert "Close them, then restore again." in refused["notice"]
    assert refused["listed"] == opened["listed"] - 1 and refused["backups"] == 2 and refused["focus_on_page"] is True
    restored = report["restored"]
    assert restored["notice"] == f"Ledger restored. The previous one is kept as {restored['backups'][0]}."
    assert restored["focus_on_page"] is True
    assert restored["row"][0] == str(library) and restored["row"][3:] == ["6", "0", "2"], "purged and forgotten rows are back"
    assert restored["listed"] == opened["listed"]
    # The newest backup is the ledger the restore replaced.
    assert len(restored["backups"]) == 3 and restored["backups"][1] == backup.name
    assert paths.ledger.with_name(restored["backups"][0]).is_file()
    assert restored["asked"]["cancel_focused"]
    subject, count = restored["asked"]["lines"]
    assert subject == restored["deleted"] and not paths.history.with_name(subject).exists()
    assert count.startswith("History · ") and count.endswith(" bytes")
    assert "Not checked since restore" in restored["databases"][0][0]
    assert "Passed check · " in restored["databases"][1][0]
    assert any(str(library) in pair and str(target) in pair for pair in report["restore_recents"]["pairs"])
    runs = report["restore_history"]["runs"]
    assert runs[0][:3] == ["Restore", "Restore completed", f"Ledger restored from {backup.name}"]
    assert {"Forget", "Purge"} <= {run[0] for run in runs}, "the ledger's restore replaces no run"

    minimum = report["minimum"]
    files = report["minimum_files"]
    assert files["in_view"] is True
    assert files["notice"] == "", "a result seen is not shown on the next visit"
    assert str(paths.ledger.parent) in files["details"] and _LEFTOVER in files["details"]
    assert files["asked"]["lines"] == [_LEFTOVER, "Ledger · 2,048 bytes"]
    assert files["asked"]["cancel_focused"] and not paths.ledger.with_name(_LEFTOVER).exists()
    assert paths.ledger.with_name(_UPDATE_BACKUP).is_file()
    _assert_layout(opened["layout"], scrolls=False)  # measured; may or may not scroll
    _assert_layout(minimum["layout"], scrolls=True)
    assert minimum["layout"]["viewport"][0] <= child.MINIMUM[0] and minimum["layout"]["viewport"][1] <= child.MINIMUM[1]

    prune = report["prune_asked"]
    assert prune["initial"] == ["30", "365"] and prune["invalid"]
    assert prune["cancel_focused"] and prune["open_dialogs"] == 1
    assert "1 file detail from 1 run" in prune["lines"][1]
    assert len(prune["notes"]) == 3 and "1 detail without a change" in prune["notes"][0]
    assert "None is made now" in prune["notes"][1]
    assert prune["notes"][2] == "From now on NamiSync prunes without asking."
    assert report["pruned"]["off"] and "1 detail removed" in report["pruned"]["last"]
    assert "Removed 1 file detail from 1 run. History recorded the run." in report["pruned"]["notice"]
    assert report["pruned"]["run"][2:] == ["History", "1 detail removed"]

    # The user's files stayed intact.
    assert {path.name: path.read_bytes() for path in library.iterdir()} == library_files
    assert {path.relative_to(target): path.read_bytes() for path in target.rglob("*") if path.is_file()} == target_files
    listed = cli("locations")
    assert str(library) in json.dumps(listed, ensure_ascii=False).replace("\\\\", "\\")
