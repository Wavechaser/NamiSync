"""Required witnesses for the rail's Close finished tasks."""

from __future__ import annotations

import json
from pathlib import Path

from _frontend_test_support import ASSET_ROOT, _node_executable, run_node_probe
from tests.workflows._settled_outcomes import settled_outcome_cases

PROJECT_ROOT = Path(__file__).parents[3]


def _run(*arguments: str) -> None:
    node = _node_executable()
    assert node is not None, "Node.js is required for the Close finished tasks witness"
    completed = run_node_probe([
        str(node), str(PROJECT_ROOT / "tests/assets/close_finished_probe.mjs"), str(PROJECT_ROOT / ASSET_ROOT), *arguments,
    ], timeout=10)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert completed.stdout == "ok\n"
    assert completed.stderr == ""


def test_close_finished_dialog_sends_one_proposal_and_reports_its_answer() -> None:
    _run("app")


def test_the_page_proposes_what_the_host_calls_settled(tmp_path: Path) -> None:
    outcomes = tmp_path / "settled-outcomes.json"
    outcomes.write_text(json.dumps(settled_outcome_cases()), encoding="utf-8")
    _run("parity", str(outcomes))
