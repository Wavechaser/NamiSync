"""Independently runnable Setup form and application behavior scenarios."""
import json
from pathlib import Path

import pytest

from _frontend_test_support import ASSET_ROOT, _node_executable, run_node_probe

PROJECT_ROOT = Path(__file__).parents[3]


def _probe(probe: str, scenario: str, *, timeout: float) -> str:
    node = _node_executable()
    if node is None:
        pytest.skip("Node.js is unavailable for the Setup probe")
    completed = run_node_probe([
        str(node), str(PROJECT_ROOT / "tests/assets" / probe),
        str(PROJECT_ROOT / ASSET_ROOT), scenario,
    ], timeout=timeout)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert completed.stderr == ""
    return completed.stdout


def _run(probe: str, scenario: str, *, timeout: float) -> None:
    assert _probe(probe, scenario, timeout=timeout) == "ok\n"


SETUP_FORM_SCENARIOS = (
    "draft",
    "ambiguous-folder",
    "feedback-and-mount",
    "recent-pairs",
    "recent-navigation",
    "options",
    "admission-controls",
    "batch-controls",
    "edit-and-freeze",
    "callback-sequence",
    "presets-card-placement",
    "presets-card-availability",
    "presets-card-damaged",
    "history-origin",
)
SETUP_APP_SCENARIOS = (
    "navigation-retains-draft",
    "create-from-null-selection",
    "recent-pair-probe-coalescing",
    "recent-pairs-reload-when-setup-opens",
    "ledger-restored-probe",
    "ledger-restored-draft",
    "ledger-restored-typed-and-inventory",
    "ledger-restored-remembered-root",
    "ledger-restored-cancelled-browse",
    "ledger-restored-drive-choice",
    "ledger-restored-queued-pairs",
    "ledger-restored-checked-pair",
    "history-restored",
    "create-check-original",
    "create-fixed-unknown",
    "clear-own-batch",
    "close-pending-fence",
    "close-fixed-unknown",
    "page-wide-batch-cap",
    "batch-origin-ownership",
    "sync-batch-retained-in-inventory",
    "blur-admission-sync-plan-resolved",
    "blur-admission-sync-plan-unresolved",
    "blur-admission-sync-plan-missing",
    "blur-admission-sync-plan-rejected",
    "blur-admission-sync-plan-edited",
    "blur-admission-inventory-resolved",
    "blur-admission-inventory-unresolved",
    "blur-admission-inventory-missing",
    "blur-admission-inventory-rejected",
    "blur-admission-inventory-edited",
    "pair-refusal-no-recheck",
    "sync-admission-refusal",
    "queued-snapshot-drops-live-admission",
    "batch-ignores-live-blur-source",
    "batch-ignores-live-blur-target",
    "gesture-and-retry-owner",
    "picker-cancel-preserves-choice",
    "plan-fixed-unknown",
    "stale-edit-reply",
    "frozen-inventory",
    "frozen-plan",
    "frozen-plan-session-active",
    "frozen-plan-session-failed",
    "mixed-batch-recovery",
    "serial-batch",
    "form-owner",
    "batch-owner",
    "removed-later-row",
    "option-snapshot-canonicalization",
    "abandoned-batch-admission-remove",
    "abandoned-batch-admission-close",
    "stale-picker-option-edit",
    "maintenance-refusal-inventory-admission_busy",
    "maintenance-refusal-sync-plan-admission_busy",
    "maintenance-refusal-inventory-maintenance_pending",
    "maintenance-refusal-sync-plan-maintenance_pending",
    "maintenance-refusal-plan-again-maintenance_pending",
    "maintenance-refusal-inventory-database_maintenance",
    "maintenance-refusal-inventory-ledger_restoring",
    "maintenance-refusal-sync-plan-ledger_restored",
    "maintenance-refusal-plan-again-task_capacity",
    "maintenance-refusal-plan-again-task_slot_reserved",
    "admitted-start-inventory-failed",
    "admitted-start-inventory-stale",
    "admitted-start-sync-plan-failed",
    "admitted-start-sync-plan-stale",
    "plan-again",
    "plan-again-mismatch",
    "plan-again-advanced",
    "late-create-closed",
    "late-create-active",
    "late-create-batch-draft",
    "delayed-plan-again-closed",
    "delayed-plan-again-settings",
    "delayed-plan-again-task",
    "batch-reconcile-edited",
    "batch-reconcile-closed",
    "batch-reconcile-failed",
    "batch-start-failed",
    "batch-start-stale",
    "batch-maintenance-refusal",
    "batch-capacity-refusal",
    "host-closing-line",
    "rail-full-create-close",
    "rail-full-create-refresh",
    "rail-full-plan-again-close",
    "rail-full-plan-again-refresh",
    "rail-full-batch-close",
    "rail-full-batch-refresh",
    "rail-full-start-refused-plan-again",
    "rail-full-start-refused-create",
    "rail-full-start-refused-batch",
    "rail-full-start-uncertain-plan-again",
    "rail-full-guarded-restore",
    "rail-full-two-facts",
    "rail-full-success-plan-again",
    "rail-full-success-batch",
    "edit-setup-sync",
    "edit-setup-inventory",
    "edit-setup-no-ledger-id",
    "edit-setup-late-back",
    "edit-setup-late-settings",
    "edit-setup-late-task",
    "edit-setup-late-reopened",
    "edit-setup-late-close",
    "edit-setup-late-check",
    "edit-setup-unavailable",
    "edit-setup-offered",
    "apply-preset-sync-start",
    "apply-preset-inventory-start",
    "apply-preset-frozen",
    "apply-preset-batch-running",
    "apply-preset-close-pending",
    "apply-preset-kind-mismatch",
    "apply-preset-recovery-fences",
    "apply-preset-during-picker",
    "apply-preset-no-options",
    "apply-preset-no-half-apply",
    "lapsed-choice-source_choice_unavailable",
    "lapsed-choice-target_choice_unavailable",
    "lapsed-choice-slot_unavailable",
    "lapsed-choice-typed-rechecks",
    "lapsed-choice-inventory",
    "lapsed-second-create-preset",
    "lapsed-second-create-picker",
    "lapsed-second-create-preset-both",
    "lapsed-second-create-inventory",
    "lapsed-choice-other-refusal",
    "history-open-in-setup",
    "history-open-in-setup-edited",
    "history-open-in-setup-mode-switched",
    "history-open-in-setup-refused",
    "stop-checking-sync-plan-source",
    "stop-checking-sync-plan-target",
    "stop-checking-sync-plan-options",
    "start-delayed-sync-plan",
    "start-lost-sync-plan",
    "start-unknown-sync-plan",
    "start-refused-sync-plan-admission_busy",
    "start-refused-sync-plan-bridge_busy",
    "start-recovered-active-sync-plan-reply-lost",
    "start-recovered-finished-sync-plan-reply-lost",
    "start-recovered-active-sync-plan-list-lost",
    "start-recovered-finished-sync-plan-list-lost",
    "start-recovered-active-sync-plan-list-unknown",
    "start-recovered-finished-sync-plan-list-unknown",
    "stop-session-sync-plan",
    "stop-check-sync-plan",
    "stop-next-session-sync-plan",
    "stop-canceled-view-sync-plan",
    "stop-late-sync-plan",
    "stop-checking-inventory-inventory",
    "start-delayed-inventory",
    "start-lost-inventory",
    "start-unknown-inventory",
    "start-refused-inventory-admission_busy",
    "start-refused-inventory-bridge_busy",
    "start-recovered-active-inventory-reply-lost",
    "start-recovered-finished-inventory-reply-lost",
    "start-recovered-active-inventory-list-lost",
    "start-recovered-finished-inventory-list-lost",
    "start-recovered-active-inventory-list-unknown",
    "start-recovered-finished-inventory-list-unknown",
    "stop-session-inventory",
    "stop-check-inventory",
    "stop-next-session-inventory",
    "stop-canceled-view-inventory",
    "stop-late-inventory",
    "stop-checking-note-batch",
)


@pytest.mark.supplemental_node
@pytest.mark.parametrize(("probe", "scenarios", "timeout"), (
    ("setup_probe.mjs", SETUP_FORM_SCENARIOS, 10),
    ("setup_app_probe.mjs", SETUP_APP_SCENARIOS, 20),
))
def test_setup_scenario_parameters_match_probe_cases(
    probe: str, scenarios: tuple[str, ...], timeout: float,
) -> None:
    listed = json.loads(_probe(probe, "--list", timeout=timeout))

    assert listed == list(scenarios)


@pytest.mark.supplemental_node
@pytest.mark.parametrize("scenario", SETUP_FORM_SCENARIOS)
def test_setup_form(scenario: str) -> None:
    _run("setup_probe.mjs", scenario, timeout=10)


@pytest.mark.supplemental_node
@pytest.mark.parametrize("scenario", SETUP_APP_SCENARIOS)
def test_setup_app(scenario: str) -> None:
    _run("setup_app_probe.mjs", scenario, timeout=20)
