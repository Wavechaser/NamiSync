"""Required independent rail and application bulk-control witnesses."""
from pathlib import Path

import pytest

from _frontend_test_support import ASSET_ROOT, _node_executable, run_node_probe

PROJECT_ROOT = Path(__file__).parents[3]


@pytest.mark.parametrize("scenario", ("rail", "app", "stop"))
def test_bulk_controls(scenario: str) -> None:
    node = _node_executable()
    assert node is not None, "Node.js is required for the bulk-control witness"
    completed = run_node_probe([
        str(node), str(PROJECT_ROOT / "tests/assets/bulk_controls_probe.mjs"),
        str(PROJECT_ROOT / ASSET_ROOT), scenario,
    ], timeout=10)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert completed.stdout == "ok\n"
    assert completed.stderr == ""
