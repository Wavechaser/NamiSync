"""The Data page: its owner, view, confirmations and outcomes (M2-B3a)."""

import json
import re
from pathlib import Path

import pytest

from _frontend_test_support import ASSET_ROOT, _node_executable, run_node_probe

PROJECT_ROOT = Path(__file__).parents[3]
DATA_SCENARIOS = (
    "list", "stale", "states", "purge", "forget", "outcomes", "leave", "recount", "recount_on_return", "paths",
    "files", "focus", "hostile",
)


def _data_probe(scenario: str) -> str:
    node = _node_executable()
    assert node is not None, "Node.js is required for the Data page witness"
    completed = run_node_probe([
        str(node), str(PROJECT_ROOT / "tests/assets/data_probe.mjs"),
        str(PROJECT_ROOT / ASSET_ROOT), scenario,
    ], timeout=20)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert completed.stderr == ""
    return completed.stdout


def test_data_scenarios_match_probe_cases() -> None:
    assert json.loads(_data_probe("--list")) == list(DATA_SCENARIOS)


@pytest.mark.parametrize("scenario", DATA_SCENARIOS)
def test_data_page(scenario: str) -> None:
    assert _data_probe(scenario) == "ok\n"


def _rule(css: str, selector: str) -> dict[str, str]:
    match = re.search(rf"(?m)(?<!,\n)^{re.escape(selector)}\s*\{{([^}}]*)\}}", css)
    assert match is not None, selector
    return {name.strip(): value.strip() for name, value in
            (line.split(":", 1) for line in match.group(1).split(";") if ":" in line)}


def test_data_controls_stay_in_view_while_the_table_and_files_scroll() -> None:
    """The page fills the work panel, which does not scroll; only the location
    table's body and the file list do. A static witness only: the installed
    journey (test_data_headed.py) measures real layout."""
    app = (PROJECT_ROOT / ASSET_ROOT / "app.css").read_text(encoding="utf-8")
    source = (PROJECT_ROOT / ASSET_ROOT / "data.js").read_text(encoding="utf-8")
    assert _rule(app, ".nami-work-panel:has(.nami-data)") == {"overflow": "hidden"}
    assert _rule(app, ".nami-data")["block-size"] == "100%"
    shared = _rule(app, ".nami-data,\n.nami-data__list")
    assert shared["display"] == "flex" and shared["flex-direction"] == "column" and shared["min-block-size"] == "0"
    assert _rule(app, ".nami-data__list") == {"flex": "1 1 0"}
    assert _rule(app, ".nami-data__location")["flex"] == "none"
    files = _rule(app, ".nami-data__files")
    assert files["flex"] == "0 1 auto" and files["overflow"] == "auto" and "max-block-size" in files
    # The table is the frame History's tables use (test_history_frontend.py).
    assert source.count("pageTable(") == 1
    assert "<select" not in source and 'element("select"' not in source
