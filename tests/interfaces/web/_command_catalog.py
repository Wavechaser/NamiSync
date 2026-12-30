"""Independent exposure and policy expectations; never assembled from product specs."""

from collections.abc import Mapping
from types import MappingProxyType
from typing import NamedTuple


class CommandPolicy(NamedTuple):
    work: str
    response_policy: str
    phase: str


COMMAND_POLICY = MappingProxyType({
    "shell_ready": CommandPolicy("direct", "startup-5-seconds", "bootstrap"),
    "readiness_echo": CommandPolicy("direct", "startup-5-seconds", "bootstrap"),
    "pick_folder": CommandPolicy("direct", "interactive", "open"),
    "shell_action": CommandPolicy("direct", "interactive", "open"),
    "read_volumes": CommandPolicy("direct", "local-5-seconds", "open"),
    "read_setup": CommandPolicy("direct", "local-5-seconds", "open"),
    "edit_setup": CommandPolicy("direct", "feedback-only", "open"),
    "read_setup_defaults": CommandPolicy("direct", "local-5-seconds", "open"),
    "commit_setup_defaults": CommandPolicy("async-small", "feedback-only", "open"),
    "read_notifications": CommandPolicy("async-small", "local-5-seconds", "open"),
    "save_notifications": CommandPolicy("async-small", "feedback-only", "open"),
    "probe_recent_pairs": CommandPolicy("async-small", "local-5-seconds", "open"),
    "prepare_setup": CommandPolicy("direct", "local-5-seconds", "open"),
    "admit_location": CommandPolicy("direct", "feedback-only", "open"),
    "read_presets": CommandPolicy("direct", "local-5-seconds", "open"),
    "probe_presets": CommandPolicy("async-small", "local-5-seconds", "open"),
    "apply_preset": CommandPolicy("direct", "feedback-only", "open"),
    "save_preset": CommandPolicy("async-small", "feedback-only", "open"),
    "rename_preset": CommandPolicy("async-small", "feedback-only", "open"),
    "delete_preset": CommandPolicy("async-small", "feedback-only", "open"),
    "reorder_presets": CommandPolicy("async-small", "feedback-only", "open"),
    "recover_presets": CommandPolicy("async-small", "feedback-only", "open"),
    "list_history_runs": CommandPolicy("direct", "feedback-only", "open"),
    "read_history_run": CommandPolicy("direct", "feedback-only", "open"),
    "read_history_items": CommandPolicy("direct", "feedback-only", "open"),
    "save_history_note": CommandPolicy("direct", "feedback-only", "open"),
    "list_locations": CommandPolicy("direct", "feedback-only", "open"),
    "read_location_counts": CommandPolicy("direct", "feedback-only", "open"),
    "read_prune_days": CommandPolicy("direct", "feedback-only", "open"),
    "read_prune_status": CommandPolicy("direct", "feedback-only", "open"),
    "save_prune_days": CommandPolicy("direct", "feedback-only", "open"),
    "review_prune": CommandPolicy("direct", "feedback-only", "open"),
    "commit_prune": CommandPolicy("direct", "feedback-only", "open"),
    "review_purge": CommandPolicy("direct", "feedback-only", "open"),
    "commit_purge": CommandPolicy("direct", "feedback-only", "open"),
    "review_forget": CommandPolicy("direct", "feedback-only", "open"),
    "commit_forget": CommandPolicy("direct", "feedback-only", "open"),
    "list_database_leftovers": CommandPolicy("direct", "feedback-only", "open"),
    "check_databases": CommandPolicy("direct", "feedback-only", "open"),
    "backup_databases": CommandPolicy("direct", "feedback-only", "open"),
    "delete_database_file": CommandPolicy("direct", "feedback-only", "open"),
    "review_restore": CommandPolicy("direct", "feedback-only", "open"),
    "restore_database": CommandPolicy("direct", "feedback-only", "open"),
    "create_task": CommandPolicy("async-small", "mutation-observed", "open"),
    "list_tasks": CommandPolicy("direct", "local-5-seconds", "open"),
    "start_plan": CommandPolicy("async-small", "mutation-observed", "open"),
    "start_storage": CommandPolicy("async-small", "mutation-observed", "open"),
    "start_comparison": CommandPolicy("async-small", "mutation-observed", "open"),
    "comparison_blocker": CommandPolicy("direct", "local-5-seconds", "open"),
    "open_storage_view": CommandPolicy("direct", "local-5-seconds", "open"),
    "update_storage_view": CommandPolicy("direct", "feedback-only", "open"),
    "get_storage_window": CommandPolicy("direct", "local-5-seconds", "open"),
    "open_comparison_view": CommandPolicy("direct", "local-5-seconds", "open"),
    "update_comparison_view": CommandPolicy("direct", "feedback-only", "open"),
    "get_comparison_window": CommandPolicy("direct", "local-5-seconds", "open"),
    "get_comparison_detail": CommandPolicy("direct", "local-5-seconds", "open"),
    "review_adoption": CommandPolicy("direct", "feedback-only", "open"),
    "dismiss_adoption": CommandPolicy("direct", "feedback-only", "open"),
    "commit_adoption": CommandPolicy("direct", "feedback-only", "open"),
    "start_inventory": CommandPolicy("async-small", "mutation-observed", "open"),
    "plan_again": CommandPolicy("async-small", "mutation-observed", "open"),
    "replace_task": CommandPolicy("async-small", "mutation-observed", "open"),
    "open_plan_view": CommandPolicy("direct", "local-5-seconds", "open"),
    "open_inventory_view": CommandPolicy("direct", "local-5-seconds", "open"),
    "refresh_inventory": CommandPolicy("async-small", "mutation-observed", "open"),
    "start_inventory_integrity": CommandPolicy("async-small", "mutation-observed", "open"),
    "control_integrity": CommandPolicy("direct", "mutation-observed", "open"),
    "acknowledge_inventory": CommandPolicy("async-small", "mutation-observed", "open"),
    "restore_inventory": CommandPolicy("async-small", "mutation-observed", "open"),
    "update_inventory_view": CommandPolicy("direct", "feedback-only", "open"),
    "set_inventory_selection": CommandPolicy("direct", "feedback-only", "open"),
    "mutate_inventory_highlight": CommandPolicy("direct", "feedback-only", "open"),
    "set_inventory_highlighted_selection": CommandPolicy("direct", "feedback-only", "open"),
    "get_inventory_window": CommandPolicy("direct", "local-5-seconds", "open"),
    "get_inventory_detail": CommandPolicy("direct", "local-5-seconds", "open"),
    "update_plan_view": CommandPolicy("direct", "feedback-only", "open"),
    "get_plan_detail": CommandPolicy("direct", "local-5-seconds", "open"),
    "get_plan_window": CommandPolicy("direct", "local-5-seconds", "open"),
    "get_execution_detail": CommandPolicy("direct", "local-5-seconds", "open"),
    "reveal_plan_move": CommandPolicy("direct", "feedback-only", "open"),
    "get_inventory_anchor": CommandPolicy("direct", "local-5-seconds", "open"),
    "get_plan_anchor": CommandPolicy("direct", "local-5-seconds", "open"),
    "mutate_plan_selection": CommandPolicy("direct", "mutation-observed", "open"),
    "mutate_plan_scope": CommandPolicy("direct", "mutation-observed", "open"),
    "mutate_plan_highlight": CommandPolicy("direct", "feedback-only", "open"),
    "mutate_plan_highlighted_selection": CommandPolicy("direct", "mutation-observed", "open"),
    "start_execution": CommandPolicy("async-small", "mutation-observed", "open"),
    "control_execution": CommandPolicy("direct", "mutation-observed", "open"),
    "open_saved_task": CommandPolicy("async-small", "feedback-only", "open"),
    "cancel_task_session": CommandPolicy("direct", "mutation-observed", "open"),
    "control_all_tasks": CommandPolicy("async-small", "mutation-observed", "open"),
    "read_task_snapshot": CommandPolicy("direct", "drain-30-seconds", "open"),
    "release_terminal_session": CommandPolicy("async-small", "mutation-observed", "open"),
    "close_task": CommandPolicy("async-small", "mutation-observed", "open"),
    "close_tasks": CommandPolicy("async-small", "mutation-observed", "open"),
    "read_cosmetic_section": CommandPolicy("direct", "local-5-seconds", "open"),
    "replace_cosmetic_section": CommandPolicy("direct", "feedback-only", "open"),
})
COMMAND_NAMES = tuple(COMMAND_POLICY)
SORTED_COMMAND_NAMES = tuple(sorted(COMMAND_POLICY))


def browser_command_policy() -> dict[str, dict[str, str]]:
    return {
        name: {"response_policy": policy.response_policy}
        for name, policy in COMMAND_POLICY.items()
    }


def assert_command_catalog(actual: Mapping[str, CommandPolicy]) -> None:
    assert tuple(actual) == COMMAND_NAMES
    assert actual == COMMAND_POLICY


def assert_browser_command_policy(actual: object) -> None:
    assert actual == browser_command_policy()
