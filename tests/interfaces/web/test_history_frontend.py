"""The History page: its owner, view and SH-G-9 traversal (M2-B6)."""

import json
import re
from pathlib import Path

import pytest

from _frontend_test_support import ASSET_ROOT, _node_executable, run_node_probe

PROJECT_ROOT = Path(__file__).parents[3]
HISTORY_SCENARIOS = ("list", "stale", "detail", "states", "wording", "hostile", "delayed", "focus", "fromTask", "related", "originEnds", "unfinishedSync", "setup", "bounded", "pruned", "note", "noteRuns", "noteHeld", "noteGone", "dates")


def _history_probe(scenario: str) -> str:
    node = _node_executable()
    assert node is not None, "Node.js is required for the History page witness"
    completed = run_node_probe([
        str(node), str(PROJECT_ROOT / "tests/assets/history_probe.mjs"),
        str(PROJECT_ROOT / ASSET_ROOT), scenario,
    ], timeout=20)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert completed.stderr == ""
    return completed.stdout


def test_history_scenarios_match_probe_cases() -> None:
    assert json.loads(_history_probe("--list")) == list(HISTORY_SCENARIOS)


@pytest.mark.parametrize("scenario", HISTORY_SCENARIOS)
def test_history_page(scenario: str) -> None:
    assert _history_probe(scenario) == "ok\n"


def _rule(css: str, selector: str) -> dict[str, str]:
    match = re.search(rf"(?m)(?<!,\n)^{re.escape(selector)}\s*\{{([^}}]*)\}}", css)
    assert match is not None, selector
    return {name.strip(): value.strip() for name, value in
            (line.split(":", 1) for line in match.group(1).split(";") if ":" in line)}


def test_history_tables_scroll_inside_the_page() -> None:
    """The page fills the work panel, which does not scroll; each table takes
    the remaining height and scrolls inside its body, as the review pages do,
    so the filter, Refresh, Back and both pagers stay in view; the summary
    shrinks and scrolls inside itself before the table goes below its
    minimum, as Plan's summary row does. A static witness only: no test here
    measures real layout."""
    assets = PROJECT_ROOT / ASSET_ROOT
    app = (assets / "app.css").read_text(encoding="utf-8")
    components = (assets / "components.css").read_text(encoding="utf-8")
    source = (assets / "history.js").read_text(encoding="utf-8")
    parts = (assets / "page_parts.js").read_text(encoding="utf-8")
    assert _rule(app, ".nami-work-panel:has(.nami-plan-review)") == {"overflow": "hidden"}
    assert _rule(app, ".nami-work-panel:has(.nami-history)") == {"overflow": "hidden"}
    assert _rule(app, ".nami-work-panel__body")["block-size"] == "100%"
    assert _rule(app, ".nami-history")["block-size"] == "100%"
    shared = _rule(app, ".nami-history,\n.nami-history__list,\n.nami-history__detail")
    assert shared["display"] == "flex" and shared["flex-direction"] == "column" and shared["min-block-size"] == "0"
    assert _rule(app, ".nami-history__list,\n.nami-history__detail") == {"flex": "1 1 0"}
    viewport = _rule(app, ".nami-history__viewport")
    assert viewport["flex"] == "1 1 0" and viewport["grid-template-rows"] == "minmax(0, 1fr)"
    assert _rule(app, ".nami-history__table")["min-block-size"] == "0"
    summary = _rule(app, ".nami-history__summary")
    assert summary["flex"] == "0 1 auto" and summary["overflow"] == "auto" and "max-block-size" in summary
    assert _rule(components, ".nami-table-layout")["grid-template-rows"] == "auto minmax(0, 1fr)"
    assert _rule(components, ".nami-table__body")["overflow-y"] == "auto"
    # Both tables are that layout, each under its own scrolling body.
    assert 'element("div", `nami-table nami-table-layout nami-history__table ${modifier}`)' in parts
    assert 'element("div", "nami-table__body")' in parts
    assert source.count("pageTable(") == 2
