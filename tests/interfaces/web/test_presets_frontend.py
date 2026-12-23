"""Preset bridge wrappers, their exact reply validators and the presets card (M2-B13b)."""

import json
import re
from pathlib import Path

import pytest

from _command_catalog import COMMAND_POLICY
from _frontend_test_support import ASSET_ROOT, _node_executable, run_node_probe

from namisync.core.scalars import MAX_PATH_UTF16_UNITS
from namisync.db.presets import MAX_PRESET_NAME_CHARACTERS, MAX_PRESETS, PresetsState
from namisync.interfaces.web import commands
from namisync.workflows.presets import PRESET_REFUSAL_REASONS

PROJECT_ROOT = Path(__file__).parents[3]
PRESET_COMMANDS = (
    "read_presets", "probe_presets", "apply_preset", "save_preset",
    "rename_preset", "delete_preset", "reorder_presets", "recover_presets",
)


def test_preset_wrappers_build_payloads_and_validate_replies_exactly() -> None:
    node = _node_executable()
    assert node is not None, "Node.js is required for the preset bridge witness"
    work = {command: COMMAND_POLICY[command].work for command in (*PRESET_COMMANDS, "edit_setup", "replace_task")}
    completed = run_node_probe([
        str(node), str(PROJECT_ROOT / "tests/assets/preset_bridge_probe.mjs"),
        str(PROJECT_ROOT / ASSET_ROOT / "bridge.js"), json.dumps(work),
    ], timeout=20)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert completed.stdout == "ok\n"
    assert completed.stderr == ""


def test_preset_reply_vocabularies_and_bounds_match_python_owners() -> None:
    source = (PROJECT_ROOT / ASSET_ROOT / "bridge.js").read_text(encoding="utf-8")

    def frozen(name: str) -> set[str]:
        match = re.search(rf"const {name} = Object\.freeze\((\[[\s\S]*?\])\);", source)
        assert match is not None, name
        return set(json.loads(re.sub(r",\s*]", "]", match.group(1))))

    assert frozen("PRESETS_STATES") == {state.value for state in PresetsState}
    assert frozen("PRESET_REFUSALS") == PRESET_REFUSAL_REASONS
    assert f"const PRESETS_LIMIT = {MAX_PRESETS};" in source
    assert f"const PRESET_NAME_CHARACTERS = {MAX_PRESET_NAME_CHARACTERS};" in source


def test_preset_ingress_bounds_match_python_owners() -> None:
    source = (PROJECT_ROOT / ASSET_ROOT / "bridge.js").read_text(encoding="utf-8")
    assert re.findall(r"const PRESET_NAME_INGRESS_UNITS = (\d+);", source) == [
        str(commands._PRESET_NAME_INGRESS_UNITS)]
    assert re.findall(r"const PRESET_PATH_UNITS = (\d+);", source) == [str(MAX_PATH_UTF16_UNITS)]


PRESETS_SCENARIOS = (
    "store-coalescing", "availability-reuse", "listing-states", "rows-and-availability", "apply-advisory", "apply", "save",
    "edit-listing", "flags", "edit-rename", "edit-reorder", "edit-delete", "edit-states", "status-context",
    "edit-availability", "status-owner", "edit-status",
    "status-elsewhere", "failure-texts", "status-form", "name-drafts", "late-effects", "status-late", "status-host",
)


def _presets_probe(scenario: str) -> str:
    node = _node_executable()
    assert node is not None, "Node.js is required for the presets card witness"
    completed = run_node_probe([
        str(node), str(PROJECT_ROOT / "tests/assets/presets_probe.mjs"),
        str(PROJECT_ROOT / ASSET_ROOT), scenario,
    ], timeout=20)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert completed.stderr == ""
    return completed.stdout


def test_presets_scenarios_match_probe_cases() -> None:
    assert json.loads(_presets_probe("--list")) == list(PRESETS_SCENARIOS)


@pytest.mark.parametrize("scenario", PRESETS_SCENARIOS)
def test_presets_store_and_card(scenario: str) -> None:
    assert _presets_probe(scenario) == "ok\n"
