"""Required witness for the rail's task groups and its filter."""

from __future__ import annotations

import json
from pathlib import Path

from _frontend_test_support import ASSET_ROOT, _node_executable, run_node_probe
from tests.workflows._settled_outcomes import settled_outcome_cases

PROJECT_ROOT = Path(__file__).parents[3]


def test_rail_groups_follow_card_colours_and_the_filter_keeps_every_task(tmp_path: Path) -> None:
    node = _node_executable()
    assert node is not None, "Node.js is required for the rail group witness"
    outcomes = tmp_path / "settled-outcomes.json"
    outcomes.write_text(json.dumps(settled_outcome_cases()), encoding="utf-8")
    completed = run_node_probe([
        str(node), str(PROJECT_ROOT / "tests/assets/rail_groups_probe.mjs"), str(PROJECT_ROOT / ASSET_ROOT), str(outcomes),
    ], timeout=10)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert completed.stdout == "ok\n"
    assert completed.stderr == ""
