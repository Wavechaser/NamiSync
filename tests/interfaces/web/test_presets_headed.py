"""Installed-wheel headed journey for Presets (M2-B13b): three launches, one data folder."""

from __future__ import annotations

import json
from pathlib import Path
from uuid import uuid4

import pytest

import _presets_headed_child as child
from _headed_evidence import EvidencePaths, EvidenceReader, require_host_final
from _headed_native import (
    clean_child_environment, close_window, require_absolute_local_test_root,
    scenario_deadline, start_headed_process, terminate_process_tree,
    wait_for_initial_evidence, wait_for_process, wait_for_window,
)
from tests.conftest import HeadedInstalledWheel


_CHILD = Path(__file__).with_name("_presets_headed_child.py")


def test_presets_child_keeps_the_production_host_and_never_reads_the_presets_file() -> None:
    source = _CHILD.read_text(encoding="utf-8")
    assert "host.run_desktop(" in source
    assert "_production_commands" not in source and "headed_command_extension" not in source
    # Frozen Setup is read through the bridge; the presets file is the test's alone.
    assert "bridge.readSetup(" in source
    assert "presets.json" not in source
    assert "evaluate_js" not in source and "ExecuteScriptAsync" not in source


def _launch(installed: HeadedInstalledWheel, root: Path, data: Path, phase: str,
            paths: dict[str, str]) -> dict[str, object]:
    deadline = scenario_deadline(240.0)
    evidence = require_absolute_local_test_root(root / f"evidence-{phase}")
    screenshots = require_absolute_local_test_root(root / "screenshots")
    for directory in (evidence, screenshots):
        directory.mkdir(parents=True, exist_ok=True)
    token = uuid4().hex
    title = f"NamiSync Presets {phase} {token}"
    reader = EvidenceReader(EvidencePaths(evidence))
    process = start_headed_process(
        (installed.python, _CHILD, "--phase", phase, "--data-dir", data,
         "--evidence-dir", evidence, "--screenshot-dir", screenshots,
         "--paths", json.dumps(paths), "--mutex", rf"Local\NamiSync.Presets.{token}", "--title", title),
        cwd=installed.root, environment=clean_child_environment(), deadline=deadline,
    )
    window = None
    closed = False
    try:
        window = wait_for_window(process, title, deadline=deadline)
        milestone, initial = wait_for_initial_evidence(reader, process, deadline=deadline)
        if milestone == "failure":
            pytest.fail(f"presets launch {phase} failed: {initial}")
        assert milestone == "ready"
        close_window(window)
        closed = True
        completed = wait_for_process(process, deadline=deadline)
        final = reader.read_final()
        assert final is not None and require_host_final(final, exit_code=completed.returncode)
        reader.assert_consistent(require_final=True)
        assert completed.returncode == 0
    finally:
        try:
            if window is not None and not closed and process.poll() is None:
                close_window(window)
        finally:
            terminate_process_tree(process, deadline=deadline)
    for name in child.SCREENSHOTS.get(phase, ()):
        assert (screenshots / f"{name}.png").is_file(), name
        assert initial["report"]["screenshots"][name][0] > 0, name
    return initial["report"]


def _online(row: dict[str, object]) -> bool:
    return row["availability"] == ["online", "online"]


def _flags(options: dict[str, object]) -> str:
    """The options line both presets lists show for a Sync preset saved with options."""
    switches = {**options, **options["preservation"]}
    words = ["Additive sync" if options["deletion_policy"] == "additive" else "Deleted files to trash"]
    words += [word for key, word in (
        ("verify_after_execute", "Verify execution"), ("trash_on_update", "Replaced files to trash"),
        ("preserve_created", "Preserve creation time"), ("preserve_acl", "Preserve ACLs"),
        ("propagate_source_casing", "Use source casing"),
    ) if switches[key]]
    count = len(options["filters"])
    return " · ".join([*words, "No filters" if count == 0 else "1 filter" if count == 1 else f"{count} filters"])


@pytest.mark.headed
@pytest.mark.background_headed
def test_presets_save_restart_apply_plan_rename_delete_and_recover(
    headed_installed_wheel: HeadedInstalledWheel, tmp_path: Path,
) -> None:
    from namisync.interfaces.web.paths import AppPaths

    root = require_absolute_local_test_root(tmp_path.resolve())
    data = require_absolute_local_test_root(root / "data")
    folders = {name: require_absolute_local_test_root(root / name.replace("_", "-"))
               for name in ("nightly_source", "nightly_target", "gone_source", "gone_target", "other_source")}
    for folder in folders.values():
        folder.mkdir(parents=True)
    (folders["nightly_source"] / "report.txt").write_bytes(b"NamiSync presets journey\r\n")
    data.mkdir()
    paths = {name: str(folder) for name, folder in folders.items()}

    # Launch A: Setup with non-default options and a filter saved as Nightly,
    # then a second pair saved as Gone.
    a = _launch(headed_installed_wheel, root, data, "a", paths)["save"]
    nightly = a["nightly"]
    assert nightly["source"] == {"value": paths["nightly_source"], "state": "resolved"}
    assert nightly["target"] == {"value": paths["nightly_target"], "state": "resolved"}
    assert nightly["options"]["filters"] == [child.FILTER]
    assert nightly["options"] != a["initial"]["form"]["options"], "Nightly's options are not the defaults"
    assert a["initial"]["card"]["state"] == child.SYNC_EMPTY
    assert [row["name"] for row in a["card"]["rows"]] == ["Nightly", "Gone"]
    assert a["card"]["status"] == "Saved 'Gone'."

    folders["gone_source"].rmdir()

    # Launch B: both listed after the restart; Gone is not Online and a click on
    # it changes nothing; applying Nightly replaces Setup whole; the plan freezes
    # it; a new task's edit mode renames and deletes; Setup then lists only
    # Nightly 2, still Online.
    b = _launch(headed_installed_wheel, root, data, "b", paths)
    listed = b["listed"]["card"]
    assert [row["name"] for row in listed["rows"]] == ["Nightly", "Gone"]
    shown_nightly, gone = listed["rows"]
    # The listing's flags, as saved: Nightly's non-default options and its filter.
    assert [row["flags"] for row in listed["rows"]] == [_flags(nightly["options"]), _flags(a["gone"]["options"])]
    assert "1 filter" in shown_nightly["flags"]
    assert _online(shown_nightly) and shown_nightly["select_disabled"] is False
    assert shown_nightly["row_disabled"] == "false"
    assert gone["availability"][0] == "offline" and gone["labels"][0].endswith("Offline")
    assert gone["select_disabled"] is True and gone["row_disabled"] == "true"
    assert "Source: This folder no longer exists." in gone["title"]
    for card in (listed, b["gone_clicked"]["card"], b["apply"]["card"], b["edit_confirm"]["after"]):
        for row in card["rows"]:
            selectable = row["select_disabled"] is False and row["row_disabled"] == "false"
            assert not selectable or _online(row), f"non-Online row selectable: {row}"
    assert b["gone_clicked"]["after"] == b["gone_clicked"]["before"], "clicking Gone changed Setup"

    apply = b["apply"]
    assert apply["changed"]["source"]["value"] == paths["other_source"]
    assert apply["changed"]["options"] != nightly["options"]
    assert apply["changed"]["more_open"] is False
    applied = apply["applied"]
    assert {key: applied[key] for key in ("mode", "source", "target", "options")} == {
        key: nightly[key] for key in ("mode", "source", "target", "options")
    }, "apply left Setup half-applied"
    assert applied["more_open"] is True
    assert apply["card"]["status"] == child.APPLIED
    assert "apply_preset" in apply["commands"]
    assert "admit_location" not in apply["commands"], apply["commands"]

    plan = b["plan"]
    frozen = plan["frozen"]
    assert (frozen["setup_state"], frozen["task_kind"]) == ("frozen", "sync-plan")
    assert frozen["source"]["display"] == paths["nightly_source"]
    assert frozen["target"]["display"] == paths["nightly_target"]
    assert frozen["options"] == nightly["options"], "the plan's options differ from the preset's"
    assert plan["execution"] == {"kind": "sync-execution", "state": "completed"}

    rename = b["edit_rename"]
    assert [row["name"] for row in rename["listed"]["rows"]] == ["Nightly", "Gone"]
    editing = rename["editing"]
    assert editing["editing"] is True and editing["rows"] == [], "edit mode replaces the applying rows"
    assert editing["save_enabled"] is False
    assert [row["name"] for row in editing["edit_rows"]] == ["Nightly", "Gone"]
    assert [row["flags"] for row in editing["edit_rows"]] == [row["flags"] for row in listed["rows"]]
    assert [row["actions"] for row in editing["edit_rows"]] == [
        ["Rename 'Nightly'", "Delete 'Nightly'"], ["Rename 'Gone'", "Delete 'Gone'"]]
    assert [row["renaming"] for row in rename["renaming"]["edit_rows"]] == ["Nightly 2", None]
    assert rename["renaming"]["edit_rows"][0]["actions"] == ["Save", "Cancel"]
    assert rename["focused"] is True
    change = b["edit_delete"]
    assert [row["name"] for row in change["renamed"]["edit_rows"]] == ["Nightly 2", "Gone"]
    assert change["renamed_focus"] is True, "focus follows the renamed row"
    assert change["confirming"]["edit_rows"][1]["actions"] == ["Delete 'Gone'", "Cancel"]
    assert change["cancel_focus"] is True, "the delete confirmation starts on Cancel"
    confirm = b["edit_confirm"]
    assert [row["name"] for row in confirm["deleted"]["edit_rows"]] == ["Nightly 2"]
    after = confirm["after"]
    assert after["editing"] is False and after["edit_rows"] == []
    assert [row["name"] for row in after["rows"]] == ["Nightly 2"]
    assert _online(after["rows"][0]) and after["rows"][0]["select_disabled"] is False

    # Launch C: a garbage presets file shows recovery while the recent pair
    # from launch B's plan selects and plans; recovery keeps the file and a
    # new save works.
    presets_file = AppPaths.from_root(data).settings.with_name("presets.json")
    presets_file.write_bytes(b"\x00 not presets {")
    c = _launch(headed_installed_wheel, root, data, "c", paths)
    damaged = c["damaged"]["card"]
    assert damaged["state"] == child.SYNC_DAMAGED and damaged["recover"] is True
    assert damaged["rows"] == [] and damaged["save_enabled"] is False
    assert c["damaged"]["recent"] == [{"disabled": "false", "availability": [
        ["source", "online", "Online"], ["target", "online", "Online"]]}]
    recent = c["recent_plan"]
    assert recent["selected"]["source"] == {"value": paths["nightly_source"], "state": "resolved"}
    assert recent["selected"]["target"] == {"value": paths["nightly_target"], "state": "resolved"}
    assert recent["card"]["state"] == child.SYNC_DAMAGED
    assert (recent["frozen"]["setup_state"], recent["frozen"]["task_kind"]) == ("frozen", "sync-plan")
    assert recent["frozen"]["source"]["display"] == paths["nightly_source"]
    assert recent["frozen"]["target"]["display"] == paths["nightly_target"]
    recovered = c["recover"]["card"]
    kept = list(data.glob("presets.json.damaged-*"))
    assert len(kept) == 1 and kept[0].parent == AppPaths.from_root(data).settings.parent
    assert kept[0].read_bytes() == b"\x00 not presets {"
    assert recovered["status"] == f"Kept as {kept[0].name}. The list starts empty."
    assert recovered["state"] == child.SYNC_EMPTY and recovered["recover"] is False
    saved = c["save_after"]["card"]
    assert saved["status"] == "Saved 'After recovery'."
    assert [row["name"] for row in saved["rows"]] == ["After recovery"]
