"""Required witness for the rail's task groups and its filter."""

from __future__ import annotations

from pathlib import Path

from _frontend_test_support import ASSET_ROOT, _node_executable, run_node_probe

PROJECT_ROOT = Path(__file__).parents[3]


def test_rail_groups_follow_card_colours_and_the_filter_keeps_every_task() -> None:
    node = _node_executable()
    assert node is not None, "Node.js is required for the rail group witness"
    completed = run_node_probe([
        str(node), str(PROJECT_ROOT / "tests/assets/rail_groups_probe.mjs"), str(PROJECT_ROOT / ASSET_ROOT),
    ], timeout=10)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert completed.stdout == "ok\n"
    assert completed.stderr == ""
