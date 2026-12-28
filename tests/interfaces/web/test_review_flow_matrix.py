"""Shared review behavior and intended differences at the panel and bridge boundaries."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from _frontend_test_support import ASSET_ROOT, _node_executable, run_node_probe
from _review_fixtures import inventory_probe_fixture


PROJECT_ROOT = Path(__file__).parents[3]
PROBE = PROJECT_ROOT / "tests/assets/review_flow_matrix_probe.mjs"
_STORED = {"loadError": None, "message": None, "reload": "view_unavailable"}


@pytest.fixture(scope="module")
def probe_runs(tmp_path_factory: pytest.TempPathFactory) -> dict[str, dict]:
    node = _node_executable()
    assert node is not None, "Node.js is required for review flow races"
    fixture = tmp_path_factory.mktemp("review-flows") / "inventory.json"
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


@pytest.mark.parametrize("surface", ["plan", "inventory"])
@pytest.mark.parametrize("case", ["firstAway", "firstPaneFailure", "firstVerify", "firstVerifyFailure"])
def test_first_read_replies_retire_on_leaving_or_session_change(
        probe_runs: dict[str, dict], surface: str, case: str) -> None:
    assert probe_runs[surface]["witnesses"][case] == {"adopted": False, "error": None}


@pytest.mark.parametrize("surface", ["plan", "inventory"])
def test_hidden_reviews_do_not_read_and_return_reconciles_latest_changes(
        probe_runs: dict[str, dict], surface: str) -> None:
    results = probe_runs[surface]["witnesses"]
    assert results["hiddenRefresh"] == results["settingsRefresh"] == 0
    assert results["hiddenChanges"] == {
        "whileAway": [], "opens": 1, "windows": [3], "query": "latest", "revision": 3}


@pytest.mark.parametrize("surface", ["plan", "inventory"])
def test_hidden_release_is_observed_and_the_visible_return_loads_its_window(
        probe_runs: dict[str, dict], surface: str) -> None:
    assert probe_runs[surface]["witnesses"]["hiddenRelease"] == {
        "whileAway": [], "released": True, "opens": 1, "windows": [0]}


@pytest.mark.parametrize("surface", ["plan", "inventory"])
@pytest.mark.parametrize(("case", "windows"), [("cachedReturn", []), ("evictedReturn", [0])])
def test_return_reopens_the_visible_review_and_rereads_focused_detail(
        probe_runs: dict[str, dict], surface: str, case: str, windows: list[int]) -> None:
    assert probe_runs[surface]["witnesses"][case] == {
        "whileAway": [], "opens": 1, "windows": windows, "otherOpens": 0,
        "freshSummary": True, "sameWindow": not windows,
        "details": [] if windows else [True], "sameFocus": not windows}


def test_plan_return_refreshes_the_window_after_selection_changes_or_execution(
        probe_runs: dict[str, dict]) -> None:
    common = {"opens": 1, "windows": [0], "sameWindow": False}
    assert probe_runs["plan"]["witnesses"]["planCacheMiss"] == {
        "selection": {**common, "selectionRevision": 1}, "execution": {**common, "selectionRevision": 0}}


@pytest.mark.parametrize("surface", ["plan", "inventory"])
def test_a_new_open_wins_after_return_before_the_old_open_settles(
        probe_runs: dict[str, dict], surface: str) -> None:
    assert probe_runs[surface]["witnesses"]["lateFirstOpen"] == [{
        "opens": 1, "windows": [1], "newerAdopted": True, "same": True,
        "loadError": None, "reload": None, "message": None,
    }] * 2


@pytest.mark.parametrize("surface", ["plan", "inventory"])
def test_scope_actions_wait_for_a_successful_refresh_after_return(
        probe_runs: dict[str, dict], surface: str) -> None:
    assert probe_runs[surface]["witnesses"]["changedScopeAfterFailedReturn"] == {
        "pending": 0, "failed": {"sent": 0, "loads": 1, **_STORED},
        "recovered": {"loads": 2, "revision": 1, "loadError": None, "reload": None, "message": None},
        "versionsSent": [1]}


def test_prior_inventory_publication_cannot_admit_actions_after_request_changes(
        probe_runs: dict[str, dict]) -> None:
    assert probe_runs["inventory"]["witnesses"]["priorInventoryPublication"] == {
        "retainedPrior": True, "opens": 1, "windows": [0], "sent": []}


@pytest.mark.parametrize("surface", ["plan", "inventory"])
def test_a_retired_view_change_during_return_reconciles_without_replaying_the_search(
        probe_runs: dict[str, dict], surface: str) -> None:
    assert probe_runs[surface]["witnesses"]["retiredViewChangeFinishesDuringReturn"] == {
        "opens": 2, "paintedByRetiredReply": False, "searches": ["held"], "query": "held", "revision": 1}


def test_plan_return_publishes_the_current_summary_and_window_while_a_view_reply_is_held(
        probe_runs: dict[str, dict]) -> None:
    assert probe_runs["plan"]["witnesses"]["planReturnWhileAppliedViewReplyIsHeld"] == {
        "beforeReply": {"opens": 1, "windows": [1], "summary": 1, "window": 1},
        "adoptedRetiredReply": False, "searches": ["held"], "query": "held", "revision": 1}


@pytest.mark.parametrize("surface", ["plan", "inventory"])
def test_verify_retires_old_rows_and_details(probe_runs: dict[str, dict], surface: str) -> None:
    results = probe_runs[surface]["witnesses"]
    assert results["rowsAcrossVerify"] == {"rows": False, "detail": False}
    assert results["failedRefreshAcrossVerify"] == {"loadError": None, "message": None, "reload": None}


@pytest.mark.parametrize("surface", ["plan", "inventory"])
@pytest.mark.parametrize("case", [
    "viewAcrossTasks", "viewAcrossSettings", "viewAcrossPane", "viewAcrossVerify", "failedViewAcrossVerify",
])
def test_a_retired_view_change_cannot_paint_read_or_replay(
        probe_runs: dict[str, dict], surface: str, case: str) -> None:
    assert probe_runs[surface]["witnesses"][case] == {"adopted": False, "reloads": 0, "replay": []}


@pytest.mark.parametrize("surface", ["plan", "inventory"])
def test_forced_read_waits_then_recovers_a_failed_first_read(probe_runs: dict[str, dict], surface: str) -> None:
    assert probe_runs[surface]["witnesses"]["forcedReadAfterFailure"] == {
        "concurrent": 0, "reads": 1, "shown": True, "error": None}


def test_rejected_detail_and_viewport_reads_offer_their_own_retry(probe_runs: dict[str, dict]) -> None:
    assert probe_runs["plan"]["witnesses"]["rejectedReads"] == {
        "details": ["plan_detail_retry", "operation_detail_retry"], "rows": "more_rows_unavailable"}
    assert probe_runs["inventory"]["witnesses"]["rejectedReads"] == {
        "details": ["error"], "rows": "inventory_rows_unavailable"}


@pytest.mark.parametrize("surface", ["plan", "inventory"])
def test_blocked_panel_gestures_send_no_detail_window_or_view_command(probe_runs: dict[str, dict], surface: str) -> None:
    for case in ("duringClose", "inSettings", "duringView"):
        assert probe_runs[surface]["witnesses"][case] == [], case


@pytest.mark.parametrize("surface", ["plan", "inventory"])
@pytest.mark.parametrize("case, reloads", [("lateLoadAfterClose", 1), ("lateWindowAfterView", 0)])
def test_late_read_success_and_failure_leave_the_new_view_intact(
    probe_runs: dict[str, dict], surface: str, case: str, reloads: int,
) -> None:
    assert probe_runs[surface]["witnesses"][case] == [{
        "reloads": reloads, "searches": ["latest"], "query": "latest", "before": 1, "after": 1,
        "adoptedOld": False, "reload": None, "message": None,
    }] * 2


def test_a_plan_search_typed_during_a_merged_load_is_sent_after_it(probe_runs: dict[str, dict]) -> None:
    # The load merges into the shown review in place because a foreground window read holds the table.
    assert probe_runs["plan"]["witnesses"]["searchAfterMergedLoad"] == {
        "queued": "typed-during-load", "merged": True, "loading": False, "sent": True}

@pytest.mark.parametrize("surface", ("plan", "inventory"))
def test_the_newest_typed_search_wins_over_one_kept_by_a_failed_view_change(probe_runs: dict[str, dict], surface: str) -> None:
    assert probe_runs[surface]["witnesses"]["newerSearchWins"] == {
        "queued": "abc", "sent": ["abcd"], "query": "abcd", "queuedAfter": None}


@pytest.mark.parametrize("surface", ("plan", "inventory"))
def test_a_search_typed_during_a_pending_view_change_turns_follow_off(probe_runs: dict[str, dict], surface: str) -> None:
    # U5: the pending change (a collapse) keeps Follow; the search typed during it does not.
    assert probe_runs[surface]["witnesses"]["searchDuringPendingViewLeavesFollow"] == {
        "before": {"pending": "view", "follow": True}, "follow": False, "queued": "abc"}


@pytest.mark.parametrize("surface", ["plan", "inventory"])
def test_a_search_typed_during_a_load_hidden_by_settings_is_sent_on_return(
        probe_runs: dict[str, dict], surface: str) -> None:
    assert probe_runs[surface]["witnesses"]["searchAfterSettingsReturn"] == {
        "adopted": False, "queuedAtEnd": "abc", "sent": ["abc"], "queuedAfter": None, "query": "abc"}


def test_unsent_plan_search_survives_a_retired_reveal_and_failed_return(probe_runs: dict[str, dict]) -> None:
    assert probe_runs["plan"]["witnesses"]["searchDuringRevealAndFailedReturn"] == {
        "whileAway": [], "failed": {**_STORED, "searches": []}, "reveals": 1,
        "searches": ["typed during reveal"], "query": "typed during reveal", "revealed": False}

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


@pytest.mark.parametrize("surface", ("plan", "inventory"))
def test_refreshes_read_no_unconfirmed_view(probe_runs: dict[str, dict], surface: str) -> None:
    # U10 extends Plan's rule to Inventory (on 4fa530c8 a shown Inventory view was read on every refresh).
    assert probe_runs[surface]["witnesses"]["refreshesWhileUnconfirmed"] == {
        away: 0 for away in ("shown", "select-other", "settings", "close")}


def test_a_plan_view_change_failing_during_a_load_is_recovered_after_it(probe_runs: dict[str, dict]) -> None:
    assert probe_runs["plan"]["witnesses"]["failureDuringLoad"] == {
        "atFailure": {"reloads": 0, "reload": None}, "reloads": 1, "reload": None, "unconfirmed": False}


@pytest.mark.parametrize("surface", ("plan", "inventory"))
def test_a_failed_read_on_return_shows_only_reload_view(probe_runs: dict[str, dict], surface: str) -> None:
    # A running execution has no Verify pane, so its pane return is not reachable;
    # its Inventory review is not read while it runs. U9 brings Inventory in line
    # (on 4fa530c8 it showed inventory_unavailable instead).
    expected = {"shown": True, "reloads": 1, "reload": "view_unavailable", "loadError": None}
    cases = ("ended-select-other", "ended-pane") + (("active-select-other",) if surface == "plan" else ())
    assert probe_runs[surface]["witnesses"]["returnReadFails"] == {case: expected for case in cases}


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
def test_first_unread_plan_waits_for_release_and_a_released_plan_reloads(probe_runs: dict[str, dict]) -> None:
    assert probe_runs["plan"]["witnesses"]["reloadAfterFailedLoad"] == {
        "endedUnreleased": {"failed": "plan_unavailable", "reloads": 0, "shown": False},
        "onRelease": {"reloads": 1, "shown": True},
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


# Step 6 commit 2a: each witness below fails on ef864b0e.
def test_a_forced_plan_load_during_a_load_is_served_after_it(probe_runs: dict[str, dict]) -> None:
    # U6: remembered, read once when the running load settles, and the refusal it reads shows.
    assert probe_runs["plan"]["witnesses"]["forcedLoadDuringLoad"] == {
        "atRequest": 0, "reloads": 1, "message": "execution_refused"}


def test_a_plan_load_merged_in_place_states_its_refusal(probe_runs: dict[str, dict]) -> None:
    assert probe_runs["plan"]["witnesses"]["mergedLoadRefusal"] == {"merged": True, "message": "execution_refused"}


def test_a_plan_load_merged_in_place_keeps_a_message_written_during_it(probe_runs: dict[str, dict]) -> None:
    assert probe_runs["plan"]["witnesses"]["mergedKeepsMessage"] == {"merged": True, "message": "plan_view_changed"}


def test_a_failed_plan_load_opens_once(probe_runs: dict[str, dict]) -> None:
    # It reports once and marks no window for a reread that would force a second load.
    assert probe_runs["plan"]["witnesses"]["failedLoadOpensOnce"] == {"opens": 1, "reload": "view_unavailable"}


# Step 6 commit 2b (U9, U10): each witness below fails on 4fa530c8.
@pytest.mark.parametrize("surface", ("plan", "inventory"))
def test_a_stored_load_failure_shows_one_message_and_retries_only_on_return_or_reload(
        probe_runs: dict[str, dict], surface: str) -> None:
    assert probe_runs[surface]["witnesses"]["storedLoadFailure"] == {
        "failed": {"loadError": None, "reload": "view_unavailable"},
        "refreshes": 0, "onReturn": 1, "onReload": 1, "reload": None, "loadError": None}


@pytest.mark.parametrize("surface", ("plan", "inventory"))
def test_search_queued_during_a_failed_load_is_sent_once_after_reload(probe_runs: dict[str, dict], surface: str) -> None:
    assert probe_runs[surface]["witnesses"]["searchDuringFailedLoad"] == {
        "failed": {**_STORED, "queued": "typed", "sent": []}, "sent": ["typed"], "query": "typed"}


def test_a_failed_first_plan_read_retries_on_return_not_on_refresh(probe_runs: dict[str, dict]) -> None:
    # With no review retained, the load's own cause shows (U9).
    assert probe_runs["plan"]["witnesses"]["firstReadFailure"] == {
        "failed": "plan_unavailable", "refreshes": 0, "onReturn": 1, "shown": True}


def test_a_failed_reload_of_an_ended_unreleased_plan_review_shows_one_message(probe_runs: dict[str, dict]) -> None:
    assert probe_runs["plan"]["witnesses"]["endedUnreleasedReloadFails"] == {
        "reloads": 1, "loadError": None, "reload": "view_unavailable"}


@pytest.mark.parametrize("surface", ["plan", "inventory"])
@pytest.mark.parametrize("witness", ["changedOnReturn", "changedOnReload"])
def test_a_read_that_finds_a_newer_view_keeps_one_explicit_retry(
        probe_runs: dict[str, dict], surface: str, witness: str) -> None:
    assert probe_runs[surface]["witnesses"][witness] == {"failed": _STORED, "settled": _STORED}


@pytest.mark.parametrize("surface", ("plan", "inventory"))
def test_a_stored_failure_does_not_hold_back_a_new_sessions_refresh(
        probe_runs: dict[str, dict], surface: str) -> None:
    assert probe_runs[surface]["witnesses"]["newSessionAfterStoredFailure"] == {
        "reads": 1, "loadError": None, "message": None, "reload": None}


@pytest.mark.parametrize("surface", ("plan", "inventory"))
def test_a_failed_first_read_does_not_hold_back_a_new_sessions_refresh(
        probe_runs: dict[str, dict], surface: str) -> None:
    assert probe_runs[surface]["witnesses"]["firstReadFailureSessions"] == {
        "failed": f"{surface}_unavailable", "kept": False,
        "newSession": {"reads": 1, "loadError": None, "message": None, "reload": None},
        "sameSession": {"refresh": 0, "onReturn": 1}}


def test_a_highlight_mutation_lost_during_an_inventory_load_rereads_after_it(probe_runs: dict[str, dict]) -> None:
    assert probe_runs["inventory"]["witnesses"]["lostMutationDuringLoad"] == {
        "sent": True, "adoptedInvalidated": False, "readAgain": 1, "reads": 2}


def test_a_gap_under_a_shown_inventory_review_rereads_it_at_once(probe_runs: dict[str, dict]) -> None:
    # No load runs and no refresh follows: the invalidation itself reads once.
    assert probe_runs["inventory"]["witnesses"]["gapWhileShown"] == {"reads": 1, "unconfirmed": False}


def test_a_failed_first_plan_read_under_settings_waits_for_settings_to_close(probe_runs: dict[str, dict]) -> None:
    # U10: task refreshes do not read it while Settings is open; closing Settings reads it once.
    assert probe_runs["plan"]["witnesses"]["firstReadUnderSettings"] == {"refreshes": 0, "onClose": 1}


@pytest.mark.parametrize("surface", ["plan", "inventory"])
def test_fixed_unknown_close_supersedes_reload_and_blocks_return_reads(probe_runs: dict[str, dict], surface: str) -> None:
    assert probe_runs[surface]["witnesses"]["fixedClose"] == {
        "reload": "view_unavailable", "reads": 0, "notice": "outcome_unconfirmed"}
    assert probe_runs[surface]["witnesses"]["liveFixedClose"] == {
        "windows": 0, "lifecycle": "canceling", "notice": "outcome_unconfirmed"}


def test_an_inventory_view_reply_after_a_close_with_a_checkable_outcome_is_dropped(
        probe_runs: dict[str, dict]) -> None:
    # The rail no longer blocks a Close check, but the reply still cannot land.
    assert probe_runs["inventory"]["witnesses"]["viewReplyAfterFailedClose"] == {
        "closeBlocked": False, "adopted": False}


def test_a_checkable_close_outcome_holds_an_inventory_review_adopted_on_return(
        probe_runs: dict[str, dict]) -> None:
    held = {"sent": []}
    assert probe_runs["inventory"]["witnesses"]["closeOutcomeHoldsAfterReturnRead"] == {
        "withoutClose": {"returnReads": 0, "sent": ["updateInventoryView", "startInventoryIntegrity"]},
        "control": {"returnReads": 1, **held}, "storedFailure": {"returnReads": 1, **held},
        "returnReadFails": {"returnReads": 1, **held}}


def test_an_inventory_overlay_refresh_retired_by_navigation_rereads_on_return(probe_runs: dict[str, dict]) -> None:
    assert probe_runs["inventory"]["witnesses"]["overlayDemandAfterNavigation"] == {"held": True, "onReturn": 1}


def test_plan_reload_view_retires_a_delayed_view_change(probe_runs: dict[str, dict]) -> None:
    # Fails on e5d86d54: the Reload renewed the action, so the view change never
    # cleared its pending view and every later search queued behind it.
    delayed = {"pending": "view", "reload": "view_update_pending"}
    at_reload = {"reads": 1, "pending": None, "loadError": None, "reload": None, "message": None}
    settled = {"pending": None, "query": "later", "heldAdopted": False}
    assert probe_runs["plan"]["witnesses"]["reloadDuringPendingView"] == {
        "applied": {"delayed": delayed, "atReload": {**at_reload, "query": "held"}, "sent": ["later"], **settled},
        "unapplied": {"delayed": delayed, "atReload": {**at_reload, "query": ""}, "sent": ["later"], **settled},
        "typed": {"delayed": delayed, "atReload": {**at_reload, "query": "typed"}, "sent": ["typed", "later"],
                  **settled}}


def test_plan_reload_view_retires_a_delayed_move_destination_reveal(probe_runs: dict[str, dict]) -> None:
    # Fails on e5d86d54 as the view change does: the reveal's pending view stayed.
    assert probe_runs["plan"]["witnesses"]["reloadDuringDelayedReveal"] == {
        "delayed": {"pending": "view", "reload": "destination_delayed"},
        "atReload": {"reads": 1, "pending": None, "loadError": None, "reload": None, "message": None},
        "dropped": True, "sent": ["later"], "revealsAgain": 1}


def test_plan_reload_view_during_plan_again_leaves_it_its_action(probe_runs: dict[str, dict]) -> None:
    # Fails on e5d86d54: the Reload renewed the action, so Plan again's end could
    # not clear its pending marker on the review merged in place.
    assert probe_runs["plan"]["witnesses"]["reloadDuringPlanAgain"] == {
        "atStart": {"sent": 1, "reload": "view_unavailable"},
        "atReload": {"reads": 1, "merged": True, "sent": 1}, "afterRefusal": 2}


def test_a_close_during_a_plan_view_change_leaves_its_view_to_be_read_again(probe_runs: dict[str, dict]) -> None:
    # Fails on e5d86d54: after the refused Close the view change's notice stayed
    # and its view was not read again.
    settled = {"reads": 1, "pending": None, "reload": None, "message": None, "unconfirmed": False}
    assert probe_runs["plan"]["witnesses"]["closeDuringDelayedView"] == {"delayed": settled, "pending": settled}


def test_an_inventory_close_during_a_selection_keeps_its_pending_close(probe_runs: dict[str, dict]) -> None:
    # The selection reply cannot reopen the review or admit a second Close.
    assert probe_runs["inventory"]["witnesses"]["closeDuringSelection"] == {
        "atSelect": {"sent": 1, "pending": "selection"}, "closeBlocked": True, "closes": 1, "searches": []}


def test_selecting_the_task_retries_a_plan_read_that_found_the_view_changed(probe_runs: dict[str, dict]) -> None:
    expected = {
        "changed": "view_unavailable", "refreshes": 0, "reads": 1,
        "loadError": None, "reload": None, "message": None,
    }
    assert probe_runs["plan"]["witnesses"]["changedThenSelect"] == {"in-place": expected, "other": expected}


def test_plan_reads_a_failed_close_stopped_are_served_once_it_ends(probe_runs: dict[str, dict]) -> None:
    # U3: a load whose reply lands during the Close retires, and a refresh asked
    # for during it waits; each is read once when the Close fails.
    assert probe_runs["plan"]["witnesses"]["closeFailureResumes"] == {
        "loadInFlight": {"retired": True, "reloads": 1, "loading": False, "current": True},
        "refreshDuringClose": {"duringClose": 0, "reloads": 1, "shown": True}}


def test_a_verify_changes_the_card_only_by_what_the_host_said(probe_runs: dict[str, dict]) -> None:
    assert probe_runs["inventory"]["witnesses"]["factsAfterVerify"] == [
        {"released": {"planReads": 0, "card": card}, "onSync": card}
        for card in (["Verification completed", "completed"], ["Inventory scan incomplete", "degraded"])
    ]


def test_visibility_answers_files_but_the_check_keeps_its_own_words(probe_runs: dict[str, dict]) -> None:
    answered = {"answered": [0, "attention", False], "refreshed": "finished", "released": "finished"}
    assert probe_runs["inventory"]["witnesses"]["visibilityAnswer"] == [
        answered, answered, {"answered": [1, "attention", True], "refreshed": "attention", "released": "attention"},
    ]


def test_plan_read_crossing_a_release_keeps_its_execution_but_cannot_change_the_answer(probe_runs: dict[str, dict]) -> None:
    assert probe_runs["plan"]["witnesses"]["crossing"] == [
        {"read": [7, False], "released": False, "later": [8, False]},
        {"read": [7, False], "released": False, "later": [8, False]},
        {"read": [7, False], "released": False, "later": [8, False]},
        {"read": [7, True], "released": True, "later": [8, True]},
        {"read": [7, False], "released": True, "later": [8, True]},
    ]
