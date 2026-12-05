"""Plan and Inventory review flows, cell by cell (M2-A13c).

review_flow_matrix_probe.mjs meets each review flow on each surface with each
boundary. A reply cell holds the flow's bridge reply, applies the boundary,
then delivers the reply as a success or a failure; its outcome joins adopt or
retire with any of reread, reload, notice (a message shown now), latent (one
stored while not shown), pending and queued. An entry cell
applies the boundary first, then starts the flow: sent or refused.

GOLDEN is the expected outcome of every cell on each surface, so any change of
behaviour, shared by both surfaces or not, is a deliberate edit here. ALLOWED
is derived from it: each Plan/Inventory difference is tagged intended or
finding with its reason, and must agree with GOLDEN.

Scope. Boundaries are composites: select-other, Settings and pane renew the
navigation token, and Close and a session change renew other tokens too, so
the matrix does not witness single guard conjuncts, nor selection or Settings
writes made without a navigation bump (U4). The background refreshes
(refreshExecutionWindow, refreshInventoryOverlay) are outside it; first-load
is the review load with no review read yet.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from _frontend_test_support import ASSET_ROOT, _node_executable, run_node_probe
from _review_fixtures import inventory_probe_fixture


PROJECT_ROOT = Path(__file__).parents[3]
PROBE = PROJECT_ROOT / "tests/assets/review_flow_matrix_probe.mjs"
MODES = ("success", "failure", "entry")

GOLDEN_TABLE = """
surface   flow             boundary     success        failure              entry
plan      load             none         adopt          retire+notice        sent
plan      load             select-other adopt          retire               sent
plan      load             settings     adopt          retire               sent
plan      load             pane         retire         retire               refused
plan      load             close        adopt          retire+notice        sent
plan      load             newer-action adopt+pending  retire+notice+queued sent
plan      load             session      adopt          retire+notice        sent
plan      load             newer-read   adopt          retire+notice        refused
plan      first-load       none         adopt          retire+notice        n/a
plan      first-load       select-other adopt          retire               n/a
plan      first-load       settings     adopt          retire+latent        n/a
plan      first-load       pane         retire         retire+latent        n/a
plan      first-load       close        adopt          retire+notice        n/a
plan      first-load       newer-action n/a            n/a                  n/a
plan      first-load       session      adopt          retire               n/a
plan      first-load       newer-read   adopt          retire+notice        n/a
plan      window           none         adopt          retire+notice        sent
plan      window           select-other retire         retire               refused
plan      window           settings     retire         retire               refused
plan      window           pane         retire         retire               refused
plan      window           close        retire         retire               refused
plan      window           newer-action retire+pending retire+pending       refused
plan      window           session      retire         retire               sent
plan      window           newer-read   retire+reread  retire+reread        refused
plan      detail           none         adopt          retire+notice        sent
plan      detail           select-other retire         retire               refused
plan      detail           settings     retire         retire               refused
plan      detail           pane         retire         retire               refused
plan      detail           close        retire         retire               refused
plan      detail           newer-action retire+pending retire+pending       refused
plan      detail           session      retire         retire               sent
plan      detail           newer-read   retire         retire               sent
plan      execution-detail none         adopt          retire+notice        sent
plan      execution-detail select-other retire         retire               refused
plan      execution-detail settings     retire         retire               refused
plan      execution-detail pane         retire         retire               refused
plan      execution-detail close        retire         retire               refused
plan      execution-detail newer-action retire+pending retire+pending       refused
plan      execution-detail session      retire         retire               sent
plan      execution-detail newer-read   retire         retire               sent
plan      view             none         adopt          retire+reload        sent
plan      view             select-other adopt          retire               refused
plan      view             settings     adopt          retire               refused
plan      view             pane         adopt          retire               refused
plan      view             close        retire         retire               refused
plan      view             newer-action n/a            n/a                  refused
plan      view             session      adopt          retire+reload        sent
plan      view             newer-read   adopt+reread   retire+reread+reload refused
inventory load             none         adopt          retire+notice        sent
inventory load             select-other retire         retire               refused
inventory load             settings     retire         retire               refused
inventory load             pane         retire         retire               refused
inventory load             close        retire         retire               refused
inventory load             newer-action adopt+pending  retire+notice+queued sent
inventory load             session      retire         retire               sent
inventory load             newer-read   adopt+reread   retire+reread        refused
inventory first-load       none         adopt          retire+notice        n/a
inventory first-load       select-other retire         retire               n/a
inventory first-load       settings     retire         retire               n/a
inventory first-load       pane         retire         retire               n/a
inventory first-load       close        retire         retire               n/a
inventory first-load       newer-action n/a            n/a                  n/a
inventory first-load       session      retire         retire               n/a
inventory first-load       newer-read   adopt+reread   retire+reread        n/a
inventory window           none         adopt          retire+notice        sent
inventory window           select-other retire         retire               refused
inventory window           settings     retire         retire               refused
inventory window           pane         retire         retire               refused
inventory window           close        retire         retire               refused
inventory window           newer-action retire+pending retire+pending       refused
inventory window           session      retire         retire               sent
inventory window           newer-read   retire+reread  retire+reread        refused
inventory detail           none         adopt          retire+notice        sent
inventory detail           select-other retire         retire               refused
inventory detail           settings     retire         retire               refused
inventory detail           pane         retire         retire               refused
inventory detail           close        retire         retire               refused
inventory detail           newer-action retire+pending retire+pending       refused
inventory detail           session      retire         retire               sent
inventory detail           newer-read   retire         retire               sent
inventory view             none         adopt          retire+reload        sent
inventory view             select-other retire         retire               refused
inventory view             settings     retire         retire               refused
inventory view             pane         retire         retire               refused
inventory view             close        retire         retire               refused
inventory view             newer-action n/a            n/a                  refused
inventory view             session      retire         retire               sent
inventory view             newer-read   adopt+reread   retire+reread+reload refused
"""


def _golden() -> dict[tuple[str, str, str, str], str]:
    rows = [line.split() for line in GOLDEN_TABLE.strip().splitlines()[1:]]
    return {(surface, flow, boundary, mode): outcome
            for surface, flow, boundary, *outcomes in rows for mode, outcome in zip(MODES, outcomes)}


GOLDEN = _golden()
# Plan's execution detail pairs with Inventory's one detail read.
PAIRS = {"execution-detail": "detail"}

_INPUTS = "M2_PLAN A13c, Inputs from A13b step 11"
_EXECUTION = ("the Plan review belongs to its execution: loadPlanReview guards executionSessionId and "
              "changePlanView the retained task and action, so a new verify session leaves the load and "
              "the view change current; Plan's window, detail and execution detail check "
              "task.snapshot.sessionId and retire, as Inventory's do")
_FIRST_READ = "loadPlanReview: a review is first read only for the selected task; a read one keeps its refreshes"
# (Plan flow, boundary, mode) -> the two outcomes, tag and reason.
ALLOWED: dict[tuple[str, str, str], dict[str, str]] = {
    ("load", "select-other", "success"): {"plan": "adopt", "inventory": "retire", "tag": "intended",
        "reason": f"{_INPUTS}: a successful Plan review load checks the pane only while its task is "
                  "selected, and not navigation or Settings"},
    ("load", "select-other", "entry"): {"plan": "sent", "inventory": "refused", "tag": "intended",
        "reason": _FIRST_READ},
    ("load", "settings", "success"): {"plan": "adopt", "inventory": "retire", "tag": "intended",
        "reason": f"{_INPUTS}: a successful Plan review load does not check Settings"},
    ("load", "settings", "entry"): {"plan": "sent", "inventory": "refused", "tag": "intended",
        "reason": _FIRST_READ},
    ("load", "close", "success"): {"plan": "adopt", "inventory": "retire", "tag": "finding",
        "reason": "U3: the Plan review load must stop when a reply lands during a pending Close"},
    ("load", "close", "failure"): {"plan": "retire+notice", "inventory": "retire", "tag": "finding",
        "reason": "U3: the failed load reports during a pending Close; its failure disposition checks "
                  "Settings but not Close"},
    ("load", "close", "entry"): {"plan": "sent", "inventory": "refused", "tag": "finding",
        "reason": "U3: the Plan review load must not start while a Close is pending"},
    ("load", "session", "success"): {"plan": "adopt", "inventory": "retire", "tag": "intended",
        "reason": _EXECUTION},
    ("load", "session", "failure"): {"plan": "retire+notice", "inventory": "retire", "tag": "intended",
        "reason": _EXECUTION},
    ("load", "newer-read", "success"): {"plan": "adopt", "inventory": "adopt+reread", "tag": "finding",
        "reason": "U6: a forced Plan load requested during a load is dropped; Inventory remembers it"},
    ("load", "newer-read", "failure"): {"plan": "retire+notice", "inventory": "retire+reread",
        "tag": "finding", "reason": "U6: the dropped forced Plan load leaves the failure shown"},
    ("first-load", "select-other", "success"): {"plan": "adopt", "inventory": "retire", "tag": "intended",
        "reason": f"{_INPUTS}: a successful Plan review load does not check navigation"},
    ("first-load", "settings", "success"): {"plan": "adopt", "inventory": "retire", "tag": "intended",
        "reason": f"{_INPUTS}: a successful Plan review load does not check Settings"},
    ("first-load", "pane", "failure"): {"plan": "retire+latent", "inventory": "retire", "tag": "intended",
        "reason": "loadPlanReview: a failed first read reports while its task stays selected, "
                  "whichever pane is shown"},
    ("first-load", "settings", "failure"): {"plan": "retire+latent", "inventory": "retire", "tag": "finding",
        "reason": "a failed first Plan read stores plan_unavailable while Settings is open: its disposition "
                  "(reviewOwner === null) checks only selection (step 7: Plan load failure while Settings "
                  "is open)"},
    ("first-load", "close", "success"): {"plan": "adopt", "inventory": "retire", "tag": "finding",
        "reason": "U3: the Plan review load must stop when a reply lands during a pending Close"},
    ("first-load", "close", "failure"): {"plan": "retire+notice", "inventory": "retire", "tag": "finding",
        "reason": "U3: the failed first read reports during a pending Close"},
    ("first-load", "session", "success"): {"plan": "adopt", "inventory": "retire", "tag": "intended",
        "reason": _EXECUTION},
    ("first-load", "newer-read", "success"): {"plan": "adopt", "inventory": "adopt+reread",
        "tag": "finding", "reason": "U6: a forced Plan load requested during a load is dropped"},
    ("first-load", "newer-read", "failure"): {"plan": "retire+notice", "inventory": "retire+reread",
        "tag": "finding", "reason": "U6: the dropped forced Plan load leaves the failure shown"},
    ("view", "select-other", "success"): {"plan": "adopt", "inventory": "retire", "tag": "intended",
        "reason": "U7: a Plan view change carries on after the user navigates away"},
    ("view", "settings", "success"): {"plan": "adopt", "inventory": "retire", "tag": "intended",
        "reason": "U7: a Plan view change carries on after the user opens Settings"},
    ("view", "pane", "success"): {"plan": "adopt", "inventory": "retire", "tag": "intended",
        "reason": "U7: a Plan view change carries on after the user switches pane"},
    ("view", "session", "success"): {"plan": "adopt", "inventory": "retire", "tag": "intended",
        "reason": f"{_EXECUTION}; the view change checks the retained task and action"},
    ("view", "session", "failure"): {"plan": "retire+reload", "inventory": "retire", "tag": "intended",
        "reason": f"{_EXECUTION}; the Plan change carries on, so its failure reads the shown review again (U8)"},
}


@pytest.fixture(scope="module")
def probe_runs(tmp_path_factory: pytest.TempPathFactory) -> dict[str, dict]:
    node = _node_executable()
    assert node is not None, "Node.js is required for the review flow matrix"
    fixture = tmp_path_factory.mktemp("flow-matrix") / "inventory.json"
    fixture.write_text(json.dumps(inventory_probe_fixture()), encoding="utf-8")
    runs = {}
    for surface in ("plan", "inventory"):
        completed = run_node_probe([
            str(node), str(PROBE), str(PROJECT_ROOT / ASSET_ROOT), str(fixture), surface,
        ], timeout=60)
        assert completed.returncode == 0, completed.stdout + completed.stderr
        assert completed.stderr == ""
        result = json.loads(completed.stdout)
        assert result["unhandled"] == [], result["unhandled"]
        runs[surface] = result
    return runs


@pytest.fixture(scope="module")
def matrix(probe_runs: dict[str, dict]) -> dict[tuple[str, str, str, str], dict]:
    return {(surface, cell["flow"], cell["boundary"], cell["mode"]): cell
            for surface, result in probe_runs.items() for cell in result["cells"]}


def test_every_cell_matches_the_golden_table(matrix: dict[tuple[str, str, str, str], dict]) -> None:
    observed = {key: cell["outcome"] for key, cell in matrix.items()}
    changed = {key: (GOLDEN.get(key), value) for key, value in observed.items() if GOLDEN.get(key) != value}
    missing = set(GOLDEN) - set(observed)
    assert (changed, missing) == ({}, set()), (
        "flow outcomes differ from GOLDEN_TABLE: changed holds (expected, observed); "
        "edit the table only for an intended change, with ALLOWED")
    assert all(cell["reason"] for cell in matrix.values() if cell["outcome"] == "n/a")


def test_plan_and_inventory_differ_only_as_allowed() -> None:
    assert all(entry["tag"] in {"intended", "finding"} and entry["reason"] for entry in ALLOWED.values())
    differences = {}
    for (surface, flow, boundary, mode), plan in GOLDEN.items():
        if surface != "plan":
            continue
        inventory = GOLDEN[("inventory", PAIRS.get(flow, flow), boundary, mode)]
        if plan != inventory:
            differences[(flow, boundary, mode)] = (plan, inventory)
    allowed = {key: (entry["plan"], entry["inventory"]) for key, entry in ALLOWED.items()}
    unlisted = {key: value for key, value in differences.items() if allowed.get(key) != value}
    stale = {key: value for key, value in allowed.items() if differences.get(key) != value}
    assert (unlisted, stale) == ({}, {}), (
        "GOLDEN_TABLE differences between Plan and Inventory disagree with ALLOWED: unlisted holds "
        "(plan, inventory) differences to tag; stale holds entries the table no longer shows")


def test_a_plan_search_typed_during_a_merged_load_is_sent_after_it(probe_runs: dict[str, dict]) -> None:
    # The load merges into the shown review in place because a foreground window read holds the table.
    assert probe_runs["plan"]["witnesses"]["searchAfterMergedLoad"] == {
        "queued": "typed-during-load", "merged": True, "loading": False, "sent": True}

@pytest.mark.parametrize("surface", ("plan", "inventory"))
def test_the_newest_typed_search_wins_over_one_kept_by_a_failed_view_change(probe_runs: dict[str, dict], surface: str) -> None:
    assert probe_runs[surface]["witnesses"]["newerSearchWins"] == {
        "queued": "abc", "sent": ["abcd"], "query": "abcd", "queuedAfter": None}


@pytest.mark.parametrize("surface", ("plan", "inventory"))
def test_a_search_typed_during_a_load_hidden_by_settings_is_sent_on_return(probe_runs: dict[str, dict], surface: str) -> None:
    assert probe_runs[surface]["witnesses"]["searchAfterSettingsReturn"] == {
        "queuedAtEnd": "abc", "sent": ["abc"], "queuedAfter": None, "query": "abc"}

@pytest.mark.parametrize("surface", ("plan", "inventory"))
def test_a_failed_view_change_reloads_once_without_a_message(probe_runs: dict[str, dict], surface: str) -> None:
    # U8: the automatic reload confirms the view, then the search typed meanwhile is sent.
    assert probe_runs[surface]["witnesses"]["viewFailureReloads"] == {
        "reloads": 1, "sent": ["abc"], "reload": None, "message": None, "loadError": None,
        "queued": None, "query": "abc"}


@pytest.mark.parametrize("surface", ("plan", "inventory"))
def test_reload_view_appears_only_when_the_automatic_reload_fails(probe_runs: dict[str, dict], surface: str) -> None:
    # Reload view is the one message: it replaces the failed load's own error.
    assert probe_runs[surface]["witnesses"]["viewFailureReloadFails"] == {
        "reloads": 1, "sent": [], "reload": "view_unavailable", "message": None, "loadError": None,
        "queued": "abc", "query": ""}


@pytest.mark.parametrize(("surface", "delayed"), (("plan", "view_update_pending"), ("inventory", "view_delayed")))
def test_a_delayed_notice_ends_when_its_failed_view_change_is_recovered(
        probe_runs: dict[str, dict], surface: str, delayed: str) -> None:
    assert probe_runs[surface]["witnesses"]["delayedThenFailed"] == {
        "delayed": delayed, "reloads": 1, "reload": None}


def test_plan_refreshes_read_no_unconfirmed_view(probe_runs: dict[str, dict]) -> None:
    assert probe_runs["plan"]["witnesses"]["refreshesWhileUnconfirmed"] == {
        away: 0 for away in ("shown", "select-other", "settings", "close")}


def test_a_plan_view_change_failing_during_a_load_is_recovered_after_it(probe_runs: dict[str, dict]) -> None:
    assert probe_runs["plan"]["witnesses"]["failureDuringLoad"] == {
        "atFailure": {"reloads": 0, "reload": None}, "reloads": 1, "reload": None, "unconfirmed": False}


def test_a_failed_plan_read_on_return_shows_only_reload_view(probe_runs: dict[str, dict]) -> None:
    # A running execution has no Verify pane, so its pane return is not reachable.
    expected = {"shown": True, "reloads": 1, "reload": "view_unavailable", "loadError": None}
    assert probe_runs["plan"]["witnesses"]["returnReadFails"] == {
        case: expected for case in ("ended-select-other", "ended-pane", "active-select-other")}


def test_a_pane_bounce_during_plan_recovery_ends_confirmed(probe_runs: dict[str, dict]) -> None:
    # The bounced load drops its reply; the read the return starts confirms the view.
    assert probe_runs["plan"]["witnesses"]["paneBounceDuringRecovery"] == {
        "reloads": 2, "sent": ["abc"], "reload": None, "unconfirmed": False}


def test_a_plan_view_change_lost_after_the_host_applied_it_reads_once(probe_runs: dict[str, dict]) -> None:
    # The recovery read fails under the change's own foreground; it marks no stale window to reread.
    assert probe_runs["plan"]["witnesses"]["staleWindowFailure"] == {
        "reloads": 1, "reload": "view_unavailable", "loadError": None}

@pytest.mark.parametrize("surface", ("plan", "inventory"))
def test_a_view_change_failing_while_away_reloads_on_return(probe_runs: dict[str, dict], surface: str) -> None:
    expected = {"loadsAway": 0, "loadsOnReturn": 1, "sent": ["abc"], "reload": None}
    assert probe_runs[surface]["witnesses"]["viewFailureWhileAway"] == {
        away: expected for away in ("select-other", "settings", "pane")}

# M2-A13c step 6, the review read owner. Each witness below except the ended
# unreleased Reload and the session-changed return fails on base (0a512f03);
# those two pin base behaviour the owner first broke.
def test_plan_reload_after_a_failed_load_reads_once(probe_runs: dict[str, dict]) -> None:
    assert probe_runs["plan"]["witnesses"]["reloadAfterFailedLoad"] == {
        "endedUnreleased": {"failed": "plan_unavailable", "reloads": 1, "shown": True},
        "endedReleased": {"reloads": 1, "reload": None}}


def test_returning_to_an_unreleased_plan_task_recovers_its_view(probe_runs: dict[str, dict]) -> None:
    assert probe_runs["plan"]["witnesses"]["returnRecoversUnreleased"] == {"reloads": 1, "unconfirmed": False}


def test_a_plan_first_load_retired_by_a_pane_switch_reads_on_return(probe_runs: dict[str, dict]) -> None:
    assert probe_runs["plan"]["witnesses"]["paneBackAfterRetiredFirstLoad"] == {
        "retired": True, "reloads": 1, "shown": True}


def test_a_plan_return_recovery_after_a_session_change_shows_only_reload_view(probe_runs: dict[str, dict]) -> None:
    assert probe_runs["plan"]["witnesses"]["returnRecoveryAfterSessionChange"] == {
        "reloads": 1, "loadError": None, "reload": "view_unavailable"}


def test_plan_reload_view_merged_in_place_says_nothing(probe_runs: dict[str, dict]) -> None:
    assert probe_runs["plan"]["witnesses"]["retryMergedInPlace"] == {
        "before": "view_unavailable", "reloads": 1, "merged": True, "reload": None}
