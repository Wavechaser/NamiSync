"""Ordinary evidence for the exact Slice 2 command policy table."""

from __future__ import annotations

import inspect
import json
import threading
import time
from collections.abc import Mapping
from dataclasses import FrozenInstanceError, dataclass, fields, is_dataclass, replace
from datetime import datetime, timezone
from enum import Enum, StrEnum
from pathlib import Path
from types import MappingProxyType, SimpleNamespace
from typing import get_args, get_type_hints

import pytest

from _bridge_result_support import dispatch_result

import namisync.interfaces.web.bridge as bridge_module
from namisync.interfaces.web import volumes
from namisync.core.session import OperationResult, SessionState
from namisync.core.models import VolumeId
from namisync.core.events import (
    DeliveryClass,
    delivery_class,
    envelope_from_dict,
)
from namisync.interfaces import service as service_module
from namisync.interfaces.ui_state import (
    MAX_JAVASCRIPT_SAFE_INTEGER,
    AppearanceValue,
    CosmeticDisposition,
    CosmeticReplaceResult,
    CosmeticSectionSnapshot,
    ThemeMode,
)
from namisync.interfaces.service import (
    CommandIdConflictError,
    ExecutionAdmissionView,
    ExecutionSession,
    PlanSession,
    SessionRecordView,
    SyncPathInputError,
    PreservationSettingsView,
    SetupOptionsView,
)
from namisync.interfaces.web.bridge import (
    AdmissionGranted,
    BridgeDispatcher,
    BridgeResponseTooLargeError,
    snapshot_bridge_response_result,
)
from namisync.interfaces.web.commands import (
    ADAPTER_PUBLIC_VIEW_DATACLASSES,
    CommandAdmissionError,
    CommandConflictError,
    CommandPayloadError,
    CommandResponsePolicy,
    CommandWork,
    PickerUnavailableError,
    PlanningRefusedError,
    PUBLIC_VIEW_DATACLASSES,
    SERVICE_PUBLIC_VIEW_DATACLASSES,
    production_command_specs,
)
from namisync.interfaces.web.drain import (
    TaskCloseRequestView,
    TaskCloseView,
    TaskIntentConflictError,
    TaskListView,
    TaskPredecessorView,
    TaskRegistry,
    TaskSessionReleaseView,
    TaskShellView,
    TaskStartView,
    TaskSummaryView,
    TaskSetupSnapshotView,
)
from namisync.interfaces.web.slots import FolderSlotTable, SlotUnavailableError
from namisync.interfaces.web.task_snapshot import TaskPresentationState
from namisync.interfaces.task_port import (
    TASK_EFFECT_CAPACITY, BulkTaskCloseItemView, BulkTaskCloseView, TaskSetupLocationView,
)
from namisync.interfaces.web.readiness import CommandPhase, ReadinessContext
from namisync.workflows import (
    BASELINE_KIND,
    EXECUTION_KIND,
    INVENTORY_KIND,
    PLAN_KIND,
    REBASELINE_KIND,
    VERIFY_KIND,
    LocationBinding,
    LocationCandidate,
    LocationCandidateResult,
    LocationCandidateState,
    RememberedLocations,
    RememberedLocation,
    RememberedPair,
    VolumeResolution,
    VolumeResolutionState,
)
from namisync.workflows.models import HistoryEventPageView, HistoryEventView
from namisync.workflows.views import (
    PhaseResultView, RecordingIssueView, ReviewFactLimitView, SessionEventView,
    operation_result_view,
)
from tests.interfaces.web._public_view_witnesses import (
    PUBLIC_VIEW_WITNESSES,
    iter_public_view_witnesses,
)
from _service_fixtures import make_service
from _command_catalog import (
    COMMAND_POLICY, CommandPolicy, assert_command_catalog, assert_browser_command_policy,
)


SOURCE_ID = "slot-11111111111111111111111111111111"
TARGET_ID = "slot-22222222222222222222222222222222"
COMMAND_ID = "a3" * 16
TASK_ID = "task-" + "3" * 32
LEDGER = "c" * 32
SESSION_ID = "5" * 32


def _task_snapshot(task_id: str = TASK_ID, session_id: str = SESSION_ID) -> dict[str, object]:
    return TaskPresentationState(task_id, session_id, supports_pause=False).snapshot()

BOOTSTRAP_CONTEXT = ReadinessContext(CommandPhase.BOOTSTRAP, 7)
OPEN_CONTEXT = ReadinessContext(CommandPhase.OPEN, 7)
SETUP_OPTIONS = SetupOptionsView(
    (),
    "trash",
    True,
    PreservationSettingsView(False, True, False),
    False,
    False,
)
SETUP_OPTIONS_SIGNATURE = (
    (),
    "trash",
    True,
    (False, True, False),
    False,
    False,
)


def _setup_options_payload() -> dict[str, object]:
    return {
        "filters": [],
        "deletion_policy": "trash",
        "trash_on_update": True,
        "preservation": {
            "preserve_ads": False,
            "preserve_created": True,
            "preserve_acl": False,
        },
        "propagate_source_casing": False,
        "verify_after_execute": False,
    }


def _invoke(spec, payload: object, *, context: object = OPEN_CONTEXT) -> object:
    return spec.invoke(payload, context=context)


def test_setup_defaults_commands_read_and_commit_only_explicit_fields() -> None:
    service = _Service()
    commands = production_command_specs(
        picker=lambda: None, slots=_Slots(), service=service, registry=service,
        cosmetics=_Cosmetics(), shell_ready=lambda _generation: None,
        readiness_echo=lambda _generation, _challenge: False,
    )
    expected = _setup_options_payload()
    assert _invoke(commands["read_setup_defaults"], {}) == expected
    assert _invoke(commands["commit_setup_defaults"], {"patch": {
        "filters": ["*.tmp"], "preserve_created": False, "verify_after_execute": True,
    }}) == expected
    patch = service.calls[-1][1]
    assert patch.filters == ("*.tmp",)
    assert patch.preserve_created is False
    assert patch.verify_after_execute is True
    assert patch.preserve_acl is None
    assert patch.preservation is None
    assert patch.deletion_policy is None


def test_setup_defaults_commands_compose_through_real_registry_and_store(tmp_path: Path) -> None:
    with service_module.NamiSyncService(tmp_path / "ledger.db", tmp_path / "history.db") as service:
        registry = TaskRegistry(service)
        commands = production_command_specs(
            picker=lambda: None, slots=_Slots(), service=service, registry=registry,
            cosmetics=_Cosmetics(), shell_ready=lambda _generation: None,
            readiness_echo=lambda _generation, _challenge: False,
        )
        saved = _invoke(commands["commit_setup_defaults"], {"patch": {
            "verify_after_execute": True, "preserve_created": False,
        }})
        assert saved["verify_after_execute"] is True
        assert saved["preservation"] == {
            "preserve_ads": False, "preserve_created": False, "preserve_acl": False,
        }
        assert _invoke(commands["read_setup_defaults"], {}) == saved
        assert (tmp_path / "settings.json").is_file()
        assert registry.list_tasks().tasks == ()


@pytest.mark.parametrize("patch", [
    {}, {"preserve_ads": False}, {"preservation": {}}, {"verify_after_execute": 1},
    {"verify_after_execute": None}, {"filters": None}, {"filters": ["x"] * 65},
    {"filters": ["x" * 1025]}, {"filters": ["x" * 1024] * 17},
    {"filters": [""]}, {"filters": ["\ud800"]}, {"deletion_policy": "mirror"},
    {"preserve_acl": "true"}, {"trash_on_update": 0},
])
def test_setup_defaults_commands_reject_invalid_patch_before_service(patch: object) -> None:
    service = _Service()
    commands = production_command_specs(
        picker=lambda: None, slots=_Slots(), service=service, registry=service,
        cosmetics=_Cosmetics(), shell_ready=lambda _generation: None,
        readiness_echo=lambda _generation, _challenge: False,
    )
    with pytest.raises(CommandPayloadError):
        _invoke(commands["commit_setup_defaults"], {"patch": patch})
    assert service.calls == []


@pytest.mark.parametrize("task_id", [None, TASK_ID])
def test_read_setup_routes_default_and_task_snapshots_without_start_effects(
    monkeypatch: pytest.MonkeyPatch, task_id: str | None,
) -> None:
    commands, slots, service = _commands()
    reads: list[object] = []
    frozen = TaskSetupSnapshotView(
        "frozen", "sync-plan",
        TaskSetupLocationView(r"C:\source"),
        TaskSetupLocationView(r"D:\target"), None, SETUP_OPTIONS, can_edit=True,
    )

    def defaults():
        reads.append("defaults")
        return SETUP_OPTIONS

    def recents():
        reads.append("recents")
        return RememberedLocations((), (), (), LEDGER)

    def task_setup(value):
        reads.append(value)
        return frozen

    monkeypatch.setattr(service, "read_setup_options", defaults)
    monkeypatch.setattr(service, "remembered_locations", recents)
    monkeypatch.setattr(service, "read_task_setup", task_setup)

    result = _invoke(commands["read_setup"], {"task_id": task_id})

    assert result == {
        "task_id": task_id,
        "snapshot": {
            "setup_state": "default" if task_id is None else "frozen",
            "task_kind": None if task_id is None else "sync-plan",
            "source": None if task_id is None else {"display": r"C:\source"},
            "target": None if task_id is None else {"display": r"D:\target"},
            "root": None,
            "options": _setup_options_payload(), "plan_again": None,
            "can_edit": task_id is not None,
        },
        "recents": {"sources": [], "targets": [], "pairs": []} if task_id is None else None,
    }
    assert reads == (["defaults", "recents"] if task_id is None else [TASK_ID])
    assert slots.stored == []
    assert service.calls == []


def test_prepare_setup_returns_canonical_service_options_without_start_effects(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    commands, slots, service = _commands()
    prepared: list[SetupOptionsView] = []
    canonical = replace(SETUP_OPTIONS, filters=("canonical/*",), verify_after_execute=True)

    def prepare(value):
        prepared.append(value)
        return canonical

    monkeypatch.setattr(service, "prepare_setup_options", prepare)
    result = _invoke(commands["prepare_setup"], {"options": _setup_options_payload()})

    assert prepared == [SETUP_OPTIONS]
    assert result == {**_setup_options_payload(), "filters": ["canonical/*"], "verify_after_execute": True}
    assert slots.stored == []
    assert service.calls == []


@pytest.mark.parametrize("error_type", [TypeError, ValueError])
def test_prepare_setup_translates_service_refusal_without_start_effects(
    monkeypatch: pytest.MonkeyPatch, error_type: type[Exception],
) -> None:
    commands, slots, service = _commands()
    prepared: list[SetupOptionsView] = []
    error = error_type("unsupported Setup options")

    def prepare(value):
        prepared.append(value)
        raise error

    monkeypatch.setattr(service, "prepare_setup_options", prepare)
    with pytest.raises(PlanningRefusedError, match="Setup options were refused") as raised:
        _invoke(commands["prepare_setup"], {"options": _setup_options_payload()})

    assert raised.value.__cause__ is error
    assert prepared == [SETUP_OPTIONS]
    assert slots.stored == []
    assert service.calls == []


class _Slots:
    def __init__(self) -> None:
        self.stored: list[tuple[str, str]] = []
        self.resolved: list[tuple[str, str]] = []

    def store(self, candidate, *, purpose: str, display=None) -> tuple[str, str]:
        self.stored.append((candidate, purpose))
        slot_id = SOURCE_ID if purpose == "source" else TARGET_ID
        return slot_id, display or f"Selected {purpose} \U0001f30a"

    def resolve_pair(self, source_id: str, target_id: str) -> tuple[LocationCandidate, LocationCandidate]:
        self.resolved.append((source_id, target_id))
        return LocationCandidate.literal(r"C:\private\source"), LocationCandidate.literal(r"D:\private\target")

    def resolve(self, slot_id: str, *, purpose: str):
        return LocationCandidate.literal(r"C:\private\inventory")


class _Service:
    def __init__(self) -> None:
        self.calls: list[tuple[object, ...]] = []
        self.replays: list[tuple[object, ...]] = []

    def create_task_shell(self, command_id: str) -> TaskShellView:
        self.calls.append(("create", command_id))
        return TaskShellView(TASK_ID)

    def list_tasks(self) -> TaskListView:
        self.calls.append(("list",))
        return TaskListView(())

    def read_setup_options(self):
        return SETUP_OPTIONS

    def commit_setup_defaults(self, patch):
        self.calls.append(("commit-defaults", patch))
        return SETUP_OPTIONS

    def prepare_setup_options(self, value):
        return value

    def remembered_locations(self):
        return RememberedLocations((), (), (), LEDGER)

    def admit_location_candidate(self, candidate):
        path = candidate.path or r"C:\remembered"
        return LocationCandidateResult(
            candidate,
            LocationCandidateState.RESOLVED,
            LocationBinding(
                VolumeId("serial", "NTFS"),
                "",
                path,
                (path,),
                False,
                candidate.location_id,
            ),
            path,
        )

    def read_task_setup(self, task_id):
        return TaskSetupSnapshotView("default", None, None, None, None, SETUP_OPTIONS)

    def replay_start(
        self,
        command_id: str,
        wire_intent: tuple[str, str, str | None],
    ) -> TaskStartView | None:
        self.replays.append((command_id, wire_intent))
        return None

    def start_setup_plan(
        self,
        task_id,
        source: str,
        target: str,
        options,
        *,
        command_id: str | None = None,
        wire_intent=None,
    ) -> TaskStartView:
        self.calls.append(
            (task_id, source, target, options, command_id, wire_intent)
        )
        return TaskStartView(
            task_id=TASK_ID,
            request_id="4" * 32,
            session_id="5" * 32,
        )

    def start_setup_inventory(
        self,
        task_id,
        root,
        *,
        command_id,
        wire_intent,
    ):
        self.calls.append(
            ("inventory", task_id, root, command_id, wire_intent)
        )
        return TaskStartView(task_id, "4" * 32, "5" * 32)

    def start_plan_again(
        self,
        task_id,
        *,
        source_mount,
        target_mount,
        command_id,
        wire_intent,
    ):
        self.calls.append(
            (
                "plan-again",
                task_id,
                source_mount,
                target_mount,
                command_id,
                wire_intent,
            )
        )
        return TaskStartView("task-" + "4" * 32, "6" * 32, "7" * 32)

    def open_plan_view(self, task_id):
        self.calls.append(("open-plan-view", task_id))
        return {"disposition": "opened", "task_id": task_id}

    def open_inventory_view(self, task_id):
        self.calls.append(("open-inventory-view", task_id))
        return {"disposition": "opened", "task_id": task_id}

    def refresh_inventory(self, task_id, request_id, **kwargs):
        self.calls.append(("refresh-inventory", task_id, request_id, kwargs))
        return TaskStartView(task_id, "6" * 32, "7" * 32)

    def start_inventory_integrity(self, task_id, request_id, **kwargs):
        self.calls.append(("inventory-integrity", task_id, request_id, kwargs))
        return TaskStartView(task_id, "6" * 32, "7" * 32)

    def control_integrity(self, task_id, session_id, action):
        return self.control_execution(task_id, session_id, action)

    def change_inventory_visibility(self, task_id, request_id, **kwargs):
        self.calls.append(("inventory-visibility", task_id, request_id, kwargs))
        return {"task_id": task_id, "request_id": request_id, "action": kwargs["action"],
            "expected_revision": kwargs["expected_revision"], "total": 0, "applied": 0,
            "noop": 0, "stale": 0, "conflict": 0, "unresolved_count": 0, "disposition": "completed",
            "check_unanswered": False}

    def update_inventory_view(self, task_id, **kwargs):
        self.calls.append(("update-inventory-view", task_id, kwargs))
        return {"disposition": "current", "task_id": task_id}

    def set_inventory_selection(self, task_id, request_id, **kwargs):
        self.calls.append(("inventory-selection", task_id, request_id, kwargs))
        return {"disposition": "current", "task_id": task_id}

    def mutate_inventory_highlight(self, task_id, **kwargs):
        self.calls.append(("inventory-highlight", task_id, kwargs))
        return {"disposition": "current"}

    def set_inventory_highlighted_selection(self, task_id, request_id, **kwargs):
        self.calls.append(("inventory-highlighted-selection", task_id, request_id, kwargs))
        return {"disposition": "current"}

    def get_inventory_window(self, task_id, **kwargs):
        self.calls.append(("get-inventory-window", task_id, kwargs))
        return {"disposition": "current", "rows": []}

    def get_inventory_detail(self, task_id, **kwargs):
        self.calls.append(("get-inventory-detail", task_id, kwargs))
        return {"disposition": "current", "detail": None}

    def update_plan_view(self, task_id, **kwargs):
        self.calls.append(("update-plan-view", task_id, kwargs))
        return {"disposition": "applied", "task_id": task_id}

    def get_plan_window(self, task_id, **kwargs):
        self.calls.append(("get-plan-window", task_id, kwargs))
        return {"disposition": "current", "rows": []}

    def get_plan_detail(self, task_id, **kwargs):
        self.calls.append(("get-plan-detail", task_id, kwargs))
        return {"disposition": "current", "view_revision": kwargs["expected_revision"],
                "node_id": kwargs["node_id"], "detail": None}

    def get_execution_detail(self, task_id, operation_id, **kwargs):
        self.calls.append(("get-execution-detail", task_id, operation_id, kwargs))
        return {
            "disposition": "not-retained",
            "execution_revision": kwargs["expected_execution_revision"],
            "operation_id": operation_id,
            "operation": None,
            "automatic_verification": None,
            "evidence": None,
        }

    def get_plan_anchor(self, task_id, **kwargs):
        self.calls.append(("get-plan-anchor", task_id, kwargs))
        return {"disposition": "current", "node_id": kwargs["node_id"], "index": 0}

    def get_inventory_anchor(self, task_id, **kwargs):
        self.calls.append(("get-inventory-anchor", task_id, kwargs))
        return {"disposition": "current", "view_revision": kwargs["expected_revision"],
                "node_id": "node-" + "9" * 32, "index": 17}

    def reveal_plan_move(self, task_id, **kwargs):
        self.calls.append(("reveal-plan-move", task_id, kwargs))
        return {"summary": {"disposition": "applied"}, "node_id": kwargs["node_id"], "index": 0}

    def get_plan_operation_anchor(self, task_id, **kwargs):
        self.calls.append(("get-plan-operation-anchor", task_id, kwargs))
        return {"disposition": "current", "view_revision": kwargs["expected_revision"],
                "node_id": "node-" + "9" * 32, "index": 17}

    def mutate_plan_selection(self, task_id, **kwargs):
        self.calls.append(("mutate-plan-selection", task_id, kwargs))
        return {"disposition": "applied", "task_id": task_id}

    def mutate_plan_scope(self, task_id, **kwargs):
        self.calls.append(("mutate-plan-scope", task_id, kwargs))
        return {"disposition": "applied", "task_id": task_id}

    def mutate_plan_highlight(self, task_id, **kwargs):
        self.calls.append(("mutate-plan-highlight", task_id, kwargs))
        return {"disposition": "applied", "task_id": task_id}

    def mutate_plan_highlighted_selection(self, task_id, **kwargs):
        self.calls.append(("mutate-plan-highlighted-selection", task_id, kwargs))
        return {"disposition": "applied", "task_id": task_id}

    def start_execution(self, task_id, **kwargs):
        self.calls.append(("start-execution", task_id, kwargs))
        return ExecutionAdmissionView("confirmation-required", 0, "reviewing")

    def control_execution(self, task_id, session_id, action):
        self.calls.append(("control-execution", task_id, session_id, action))
        return service_module.ControlView(
            "accepted", session_id, "running", "paused", "", True
        )

    def cancel_task_session(self, task_id, session_id):
        self.calls.append(("cancel-task-session", task_id, session_id))
        return service_module.ControlView(
            "accepted", session_id, "running", "canceling", "", True
        )

    def control_all_tasks(self, action):
        self.calls.append(("control-all-tasks", action))
        if action == "pause":
            return service_module.BulkControlView(1, 2, 3, 4, 0, 0)
        if action == "cancel":
            return service_module.BulkControlView(0, 0, 0, 0, 0, 6)
        return service_module.BulkControlView(0, 0, 0, 0, 5, 0, 2)

    def read_task_snapshot(self, task_id, session_id, *, after_revision):
        self.calls.append(("snapshot", task_id, session_id, after_revision))
        return _task_snapshot(task_id, session_id)

    def request_task_close(
        self,
        task_id: str,
        session_id: str | None,
    ) -> TaskCloseRequestView:
        self.calls.append(("close", task_id, session_id))
        return TaskCloseRequestView(task_id, session_id, "closed")

    def close_tasks(self, proposed) -> BulkTaskCloseView:
        self.calls.append(("close-tasks", proposed))
        return BulkTaskCloseView(tuple(
            BulkTaskCloseItemView(task_id, session_id, "kept") for task_id, session_id in proposed
        ))

    def release_terminal_session(
        self,
        task_id: str,
        session_id: str,
        terminal_revision: int,
    ) -> TaskSessionReleaseView:
        self.calls.append(("release", task_id, session_id, terminal_revision))
        return TaskSessionReleaseView(task_id, session_id)


class _Cosmetics:
    def __init__(
        self,
        *,
        read_result: object | None = None,
        replace_result: object | None = None,
    ) -> None:
        self.calls: list[tuple[object, ...]] = []
        self.read_result = (
            CosmeticSectionSnapshot(
                "appearance",
                1,
                0,
                False,
                AppearanceValue(),
            )
            if read_result is None
            else read_result
        )
        self.replace_result = (
            CosmeticReplaceResult(
                "appearance",
                1,
                1,
                True,
                AppearanceValue(ThemeMode.DARK),
                CosmeticDisposition.APPLIED,
            )
            if replace_result is None
            else replace_result
        )

    def read_section(
        self,
        section: str,
        value_version: int,
    ) -> CosmeticSectionSnapshot:
        self.calls.append(("read", section, value_version))
        return self.read_result  # type: ignore[return-value]

    def replace_section(
        self,
        section: str,
        value_version: int,
        expected_revision: int,
        value: AppearanceValue,
    ) -> CosmeticReplaceResult:
        self.calls.append(
            (
                "replace",
                section,
                value_version,
                expected_revision,
                value,
            )
        )
        return self.replace_result  # type: ignore[return-value]


def _commands(*, picker=lambda: None, take_drop=None, notifications=None):
    slots = _Slots()
    service = _Service()
    return (
        production_command_specs(
            picker=picker,
            take_drop=take_drop,
            notifications=notifications,
            slots=slots,
            service=service,
            registry=service,
            cosmetics=_Cosmetics(),
            shell_ready=lambda _generation: None,
            readiness_echo=lambda _generation, _challenge: False,
        ),
        slots,
        service,
    )


@pytest.mark.parametrize("issue", [None, "registration", "selection", "save"])
def test_notification_commands_return_the_owner_state_and_change_only_one_choice(issue) -> None:
    kinds = ["sync-execution", "baseline", "verify", "rebaseline",
             "sync-plan", "inventory", "comparison", "storage", "sync-verify-started"]
    state = {"enabled": False, "kinds": kinds[::-1], "issue": issue}
    expected = {**state, "kinds": kinds}
    changes = []

    def save(patch):
        changes.append(patch)
        return state

    commands, _, service = _commands(notifications=SimpleNamespace(read=lambda: state, save=save))
    assert _invoke(commands["read_notifications"], {}) == expected
    assert changes == []
    assert _invoke(commands["save_notifications"], {"enabled": True}) == expected
    assert _invoke(commands["save_notifications"], {"kinds": kinds[::-1]}) == expected
    assert _invoke(commands["save_notifications"], {"kinds": []}) == expected
    assert changes == [{"enabled": True}, {"kinds": kinds}, {"kinds": []}]
    assert service.calls == []


def test_notification_commands_refuse_invalid_requests_before_accessing_preferences() -> None:
    commands, _, _ = _commands(notifications=SimpleNamespace(read=pytest.fail, save=pytest.fail))
    with pytest.raises(CommandPayloadError):
        _invoke(commands["read_notifications"], {"enabled": False})
    for invalid in (
        None, {}, {"enabled": 1}, {"enabled": "false"}, {"enabled": True, "kinds": []},
        {"enabled": False, "command_id": COMMAND_ID}, {"issue": None}, {"kinds": "verify"},
        {"kinds": ["verify", "verify"]}, {"kinds": ["unknown"]}, {"kinds": [[]]},
    ):
        with pytest.raises(CommandPayloadError):
            _invoke(commands["save_notifications"], invalid)


@pytest.mark.parametrize("command,payload", [("read_notifications", {}), ("save_notifications", {"enabled": False})])
def test_notification_commands_require_the_owner_and_an_exact_response(command, payload) -> None:
    commands, _, _ = _commands()
    with pytest.raises(CommandAdmissionError):
        _invoke(commands[command], payload)
    state = {"enabled": False, "kinds": [], "issue": None}
    for invalid in (
        {"enabled": False, "kinds": []}, {**state, "path": "private"}, {**state, "enabled": 0},
        {**state, "issue": "unknown"}, {**state, "kinds": ["storage", "storage"]},
        {**state, "kinds": [None]},
    ):
        owner = SimpleNamespace(read=lambda: invalid, save=lambda patch: invalid)
        commands, _, _ = _commands(notifications=owner)
        with pytest.raises(TypeError, match="invalid notification preferences"):
            _invoke(commands[command], payload)


def test_move_reveal_command_routes_only_compact_revisioned_group_identity() -> None:
    commands, _, registry = _commands()
    payload = {"task_id": "task-" + "1" * 32, "expected_revision": 4, "node_id": "node-" + "2" * 32}
    result = _invoke(commands["reveal_plan_move"], payload)
    assert result["index"] == 0
    assert registry.calls[-1] == ("reveal-plan-move", payload["task_id"], {
        "expected_revision": 4, "node_id": payload["node_id"],
    })
    for invalid in [{**payload, "command_id": "3" * 32}, {**payload, "expected_revision": True},
                    {**payload, "node_id": r"destination\file"},
                    {"task_id": payload["task_id"], "expected_revision": 4, "operation_id": "4" * 32, "session_id": "5" * 32}]:
        with pytest.raises(CommandPayloadError):
            _invoke(commands["reveal_plan_move"], invalid)


def _command_policy_projection(commands):
    return {
        name: CommandPolicy(*(getattr(spec, field).value for field in CommandPolicy._fields))
        for name, spec in commands.items()
    }


def test_br_g_32_production_command_table_is_exact_immutable_and_policy_complete() -> None:
    commands, _, _ = _commands()

    assert_command_catalog(_command_policy_projection(commands))
    for name, spec in commands.items():
        assert spec.work is CommandWork(COMMAND_POLICY[name].work), name
        assert spec.phase is CommandPhase(COMMAND_POLICY[name].phase), name
    assert "test_report" not in commands
    with pytest.raises(TypeError):
        commands["future_command"] = commands["pick_folder"]  # type: ignore[index]
    with pytest.raises(FrozenInstanceError):
        commands["pick_folder"].work = CommandWork.ASYNC_SMALL  # type: ignore[misc]


@pytest.mark.parametrize("corruption", ("unknown", "missing", "order"))
def test_independent_command_catalog_rejects_exposure_drift(corruption: str) -> None:
    commands, _, _ = _commands()
    actual = _command_policy_projection(commands)
    if corruption == "unknown":
        actual["future_command"] = actual["pick_folder"]
    elif corruption == "missing":
        del actual["pick_folder"]
    else:
        actual = dict(reversed(tuple(actual.items())))
    with pytest.raises(AssertionError):
        assert_command_catalog(actual)


@pytest.mark.parametrize("field", CommandPolicy._fields)
def test_independent_command_catalog_rejects_policy_drift(field: str) -> None:
    commands, _, _ = _commands()
    original = getattr(commands["pick_folder"], field)
    alternative = next(value for value in type(original) if value != original)
    changed = {**commands, "pick_folder": replace(commands["pick_folder"], **{field: alternative})}
    with pytest.raises(AssertionError):
        assert_command_catalog(_command_policy_projection(changed))


def test_independent_catalog_rejects_coordinated_native_and_browser_policy_drift() -> None:
    commands, _, _ = _commands()
    changed = {**commands, "pick_folder": replace(commands["pick_folder"],
        response_policy=CommandResponsePolicy.LOCAL_5_SECONDS)}
    browser = {
        name: {"response_policy": spec.response_policy.value}
        for name, spec in changed.items()
    }
    assert browser["pick_folder"]["response_policy"] == changed["pick_folder"].response_policy.value
    with pytest.raises(AssertionError):
        assert_command_catalog(_command_policy_projection(changed))
    with pytest.raises(AssertionError):
        assert_browser_command_policy(browser)


def test_operation_anchor_request_is_exact_read_only_and_session_bound() -> None:
    commands, _slots, service = _commands()
    spec = commands["get_plan_anchor"]
    payload = {
        "task_id": TASK_ID, "session_id": SESSION_ID,
        "expected_revision": 3, "operation_id": "8" * 32,
    }
    assert _invoke(spec, payload) == {
        "disposition": "current", "view_revision": 3,
        "node_id": "node-" + "9" * 32, "index": 17,
    }
    assert service.calls == [("get-plan-operation-anchor", TASK_ID, {
        "session_id": SESSION_ID, "expected_revision": 3, "operation_id": "8" * 32,
    })]
    invalid = [
        {**payload, "node_id": "node-" + "9" * 32},
        {key: value for key, value in payload.items() if key != "session_id"},
        {**payload, "session_id": "invalid"},
        {**payload, "operation_id": "node-" + "8" * 32},
        {**payload, "expected_revision": True},
        {**payload, "expected_revision": -1},
    ]
    for value in invalid:
        with pytest.raises(CommandPayloadError):
            _invoke(spec, value)
    assert len(service.calls) == 1


def test_inventory_anchor_is_bounded_exact_read_only_and_session_bound():
    commands, _, authority = _commands()
    spec = commands["get_inventory_anchor"]
    payload = {"task_id": TASK_ID, "session_id": SESSION_ID, "expected_revision": 3, "item_id": "1:2"}
    assert _invoke(spec, payload)["index"] == 17
    boundary_payload = {**payload, "item_id": "é" * 512}
    assert _invoke(spec, boundary_payload)["index"] == 17
    for invalid in ({**payload, "command_id": "a" * 32}, {**payload, "node_id": "node-" + "9" * 32},
                    {**payload, "session_id": "foreign"}, {**payload, "expected_revision": True},
                    {**payload, "item_id": ""}, {**payload, "item_id": "x" * 1025},
                    {**payload, "item_id": "é" * 512 + "x"},
                    {**payload, "item_id": "\ud800"},
                    {key: value for key, value in payload.items() if key != "item_id"}):
        with pytest.raises(CommandPayloadError):
            _invoke(spec, invalid)
    assert authority.calls == [("get-inventory-anchor", TASK_ID, {
        "session_id": SESSION_ID, "expected_revision": 3, "item_id": "1:2"}),
        ("get-inventory-anchor", TASK_ID, {
            "session_id": SESSION_ID, "expected_revision": 3, "item_id": "é" * 512})]


def test_inventory_read_commands_validate_before_reaching_task_authority() -> None:
    commands, _, authority = _commands()
    node_id = "node-" + "9" * 32
    payloads = {
        "open_inventory_view": {"task_id": TASK_ID},
        "update_inventory_view": {"task_id": TASK_ID, "expected_revision": 0,
            "search_query": "literal ß", "filters": ["missing", "acknowledged"],
            "sort_column": "mtime", "sort_direction": "descending",
            "collapse_node_id": None, "collapsed": None},
        "get_inventory_window": {"task_id": TASK_ID, "expected_revision": 0, "offset": 0, "limit": 256},
        "get_inventory_detail": {"task_id": TASK_ID, "expected_revision": 0, "node_id": node_id},
    }
    for command, payload in payloads.items():
        _invoke(commands[command], payload)
        with pytest.raises(CommandPayloadError):
            _invoke(commands[command], {**payload, "command_id": COMMAND_ID})
    assert len(authority.calls) == 4
    for patch in ({"filters": ["copy"]}, {"filters": ["missing", "missing"]},
                  {"search_query": "x" * 65_537}, {"sort_column": "path", "sort_direction": "descending"},
                  {"expected_revision": True}, {"collapse_node_id": node_id}):
        with pytest.raises(CommandPayloadError):
            _invoke(commands["update_inventory_view"], {**payloads["update_inventory_view"], **patch})
    with pytest.raises(CommandPayloadError):
        _invoke(commands["get_inventory_window"], {**payloads["get_inventory_window"], "limit": 257})
    assert len(authority.calls) == 4


def test_inventory_window_accepts_only_bounded_optional_node_nomination():
    commands, _, authority = _commands()
    payload = {"task_id": TASK_ID, "expected_revision": 0, "offset": 0, "limit": 1}
    node_id = "node-" + "9" * 32
    _invoke(commands["get_inventory_window"], {**payload, "anchor_node_id": node_id})
    assert authority.calls[-1][2]["anchor_node_id"] == node_id
    before = len(authority.calls)
    for anchor in (True, 1, "foreign", "node-" + "f" * 33, "node-" + "F" * 32):
        with pytest.raises(CommandPayloadError):
            _invoke(commands["get_inventory_window"], {**payload, "anchor_node_id": anchor})
    with pytest.raises(CommandPayloadError):
        _invoke(commands["get_plan_window"], {**payload, "anchor_node_id": node_id})
    assert len(authority.calls) == before


def test_inventory_refresh_command_has_exact_original_intent_and_bounded_node_ingress():
    commands, _, authority = _commands()
    request_id = "8" * 32
    payload = {"task_id": TASK_ID, "request_id": request_id,
               "command_id": COMMAND_ID, "expected_revision": 4, "node_id": None}
    result = _invoke(commands["refresh_inventory"], payload)
    assert result.task_id == TASK_ID
    assert authority.calls[0][0] == "refresh-inventory"
    assert authority.calls[0][3]["wire_intent"] == (
        "inventory-refresh", TASK_ID, request_id, 4, None)
    for patch in ({"node_id": "warning-" + "1" * 32}, {"request_id": "foreign"},
                  {"expected_revision": True}, {"expected_revision": 1 << 53},
                  {"command_id": None}, {"location_id": "1"}, {"selected_paths": ["injected"]}):
        with pytest.raises(CommandPayloadError):
            _invoke(commands["refresh_inventory"], {**payload, **patch})
    assert len(authority.calls) == 1


def test_inventory_selection_command_validates_complete_gesture_before_authority():
    commands, _, authority = _commands()
    payload = {"task_id": TASK_ID, "request_id": "8" * 32,
               "expected_revision": 4, "node_id": None, "selected": True}
    spec = commands["set_inventory_selection"]
    assert _invoke(spec, payload)["disposition"] == "current"
    assert authority.calls == [("inventory-selection", TASK_ID, "8" * 32,
        {"expected_revision": 4, "node_id": None, "selected": True})]
    for patch in ({"selected": 1}, {"selected": None}, {"expected_revision": True},
                  {"expected_revision": -1}, {"expected_revision": 1 << 53},
                  {"node_id": "warning-" + "9" * 32}, {"request_id": "foreign"},
                  {"row_ids": ["1"]}, {"command_id": COMMAND_ID}):
        with pytest.raises(CommandPayloadError):
            _invoke(spec, {**payload, **patch})
    assert len(authority.calls) == 1


def test_inventory_highlight_commands_admit_only_compact_revisioned_gestures():
    commands, _, authority = _commands()
    highlight = {"task_id": TASK_ID, "expected_view_revision": 4,
        "expected_highlight_revision": 2, "gesture": "extend", "node_id": "node-" + "9" * 32}
    _invoke(commands["mutate_inventory_highlight"], highlight)
    assert authority.calls[-1] == ("inventory-highlight", TASK_ID,
        {key: value for key, value in highlight.items() if key != "task_id"})
    selected = {"task_id": TASK_ID, "request_id": "8" * 32, "expected_revision": 4,
        "expected_highlight_revision": 2, "selected": True}
    _invoke(commands["set_inventory_highlighted_selection"], selected)
    assert authority.calls[-1] == ("inventory-highlighted-selection", TASK_ID, "8" * 32,
        {key: value for key, value in selected.items() if key not in {"task_id", "request_id"}})
    for patch in ({"expected_highlight_revision": True}, {"expected_highlight_revision": -1},
                  {"expected_highlight_revision": 1 << 53}, {"selected": 1}, {"node_ids": []},
                  {"command_id": COMMAND_ID}, {"request_id": "foreign"}):
        with pytest.raises(CommandPayloadError):
            _invoke(commands["set_inventory_highlighted_selection"], selected | patch)
    assert len(authority.calls) == 2


@pytest.mark.parametrize("command,action", [("acknowledge_inventory", "acknowledge"), ("restore_inventory", "restore")])
def test_inventory_visibility_commands_bind_exact_original_intent_before_authority(command, action):
    commands, _, authority = _commands()
    request_id = "8" * 32
    payload = {"task_id": TASK_ID, "request_id": request_id, "command_id": COMMAND_ID,
               "expected_revision": 4, "node_id": "node-" + "9" * 32}
    assert _invoke(commands[command], payload)["action"] == action
    assert authority.calls[0][3]["wire_intent"] == (
        "inventory-visibility", action, TASK_ID, request_id, 4, payload["node_id"])
    for patch in ({"node_id": "warning-" + "9" * 32}, {"row_ids": ["1"]},
                  {"changed_at": "client-time"}, {"expected_revision": True}, {"request_id": "foreign"}):
        with pytest.raises(CommandPayloadError):
            _invoke(commands[command], {**payload, **patch})
    assert len(authority.calls) == 1


def test_m1_7_plan_commands_validate_and_reach_task_authority() -> None:
    commands, _slots, service = _commands()
    node_id = "node-" + "9" * 32

    opened = _invoke(commands["open_plan_view"], {"task_id": TASK_ID})
    updated = _invoke(
        commands["update_plan_view"],
        {
            "task_id": TASK_ID,
            "expected_revision": 0,
            "search_query": "ßeta",
            "filters": ["copy", "blocked"],
            "sort_column": "size",
            "sort_direction": "descending",
            "collapse_node_id": node_id,
            "collapsed": True,
        },
    )
    window = _invoke(
        commands["get_plan_window"],
        {"task_id": TASK_ID, "expected_revision": 1, "offset": 0, "limit": 256},
    )
    detail = _invoke(
        commands["get_execution_detail"],
        {
            "task_id": TASK_ID,
            "operation_id": "8" * 32,
            "expected_execution_revision": 2,
        },
    )
    plan_detail = _invoke(commands["get_plan_detail"], {
        "task_id": TASK_ID, "expected_revision": 1, "node_id": node_id,
    })
    anchor = _invoke(
        commands["get_plan_anchor"],
        {"task_id": TASK_ID, "expected_revision": 1, "node_id": node_id},
    )
    mutation = _invoke(
        commands["mutate_plan_selection"],
        {
            "task_id": TASK_ID,
            "command_id": COMMAND_ID,
            "expected_selection_revision": 0,
            "expected_view_revision": 1,
            "node_id": node_id,
            "selected": False,
        },
    )
    scope_mutation = _invoke(
        commands["mutate_plan_scope"],
        {
            "task_id": TASK_ID,
            "command_id": "c5" * 16,
            "expected_view_revision": 1,
            "expected_selection_revision": 1,
            "selected": False,
        },
    )
    execution = _invoke(
        commands["start_execution"],
        {
            "task_id": TASK_ID,
            "request_id": "4" * 32,
            "command_id": "b4" * 16,
            "expected_revision": 1,
            "destructive_acknowledged": False,
        },
    )
    control = _invoke(
        commands["control_execution"],
        {"task_id": TASK_ID, "session_id": SESSION_ID, "action": "pause"},
    )

    assert opened["disposition"] == "opened"
    assert updated["disposition"] == "applied"
    assert window["rows"] == []
    assert detail["disposition"] == "not-retained"
    assert plan_detail["node_id"] == node_id
    assert anchor["node_id"] == node_id
    assert mutation["disposition"] == "applied"
    assert scope_mutation["disposition"] == "applied"
    assert execution.disposition == "confirmation-required"
    assert service.calls[-2] == (
        "start-execution",
        TASK_ID,
        {
            "request_id": "4" * 32,
            "expected_revision": 1,
            "destructive_acknowledged": False,
            "command_id": "b4" * 16,
            "wire_intent": (
                "start-execution",
                TASK_ID,
                "4" * 32,
                1,
                False,
            ),
        },
    )
    assert control.accepted is True
    assert [call[0] for call in service.calls] == [
        "open-plan-view",
        "update-plan-view",
        "get-plan-window",
        "get-execution-detail",
        "get-plan-detail",
        "get-plan-anchor",
        "mutate-plan-selection",
        "mutate-plan-scope",
        "start-execution",
        "control-execution",
    ]


@pytest.mark.parametrize(
    ("command", "payload"),
    (
        ("get_plan_window", {"task_id": TASK_ID, "expected_revision": 0, "offset": 0, "limit": 257}),
        ("get_plan_detail", {"task_id": TASK_ID, "expected_revision": True, "node_id": "node-" + "9" * 32}),
        ("get_plan_detail", {"task_id": TASK_ID, "expected_revision": 0, "node_id": "foreign"}),
        ("get_plan_detail", {"task_id": TASK_ID, "expected_revision": 0, "node_id": "node-" + "9" * 32, "path": "private"}),
        ("get_execution_detail", {"task_id": TASK_ID, "operation_id": "bad", "expected_execution_revision": 0}),
        ("update_plan_view", {"task_id": TASK_ID, "expected_revision": 0, "search_query": "x", "filters": [], "sort_column": "path", "sort_direction": "descending", "collapse_node_id": None, "collapsed": None}),
        ("mutate_plan_selection", {"task_id": TASK_ID, "command_id": COMMAND_ID, "expected_revision": 0, "node_id": "bad", "selected": False}),
        (
            "start_execution",
            {
                "task_id": TASK_ID,
                "command_id": COMMAND_ID,
                "expected_revision": 0,
                "destructive_acknowledged": True,
            },
        ),
    ),
)
def test_m1_7_plan_commands_refuse_unbounded_or_noncanonical_payloads(command, payload) -> None:
    commands, _slots, _service = _commands()
    with pytest.raises(CommandPayloadError):
        _invoke(commands[command], payload)


def test_execute_requires_command_id_and_revision_and_list_tasks_rejects_both() -> None:
    commands, _, registry = _commands()
    payload = {
        "task_id": TASK_ID, "request_id": "4" * 32, "command_id": COMMAND_ID,
        "expected_revision": 1, "destructive_acknowledged": False,
    }
    for field in ("command_id", "expected_revision"):
        missing = {key: value for key, value in payload.items() if key != field}
        for invalid in (missing, {**payload, field: True}):
            with pytest.raises(CommandPayloadError):
                _invoke(commands["start_execution"], invalid)
        with pytest.raises(CommandPayloadError):
            _invoke(commands["list_tasks"], {field: payload[field]})
    assert registry.calls == []


def test_plan_filter_contract_admits_rename_and_rejects_retired_recase() -> None:
    commands, _slots, service = _commands()
    payload = {
        "task_id": TASK_ID, "expected_revision": 0, "search_query": "",
        "filters": ["rename"], "sort_column": "path",
        "sort_direction": "ascending", "collapse_node_id": None, "collapsed": None,
    }
    _invoke(commands["update_plan_view"], payload)
    assert service.calls[-1][2]["filters"] == frozenset({"rename"})
    before = len(service.calls)
    with pytest.raises(CommandPayloadError):
        _invoke(commands["update_plan_view"], {**payload, "filters": ["recase"]})
    assert len(service.calls) == before


def test_plan_scope_command_has_constant_size_and_refuses_operation_id_lists() -> None:
    import json

    commands, _slots, service = _commands()
    payload = {
        "task_id": TASK_ID, "command_id": COMMAND_ID,
        "expected_view_revision": 7, "expected_selection_revision": 4,
        "selected": False,
    }
    assert len(json.dumps(payload).encode("utf-8")) < 256
    assert _invoke(commands["mutate_plan_scope"], payload)["disposition"] == "applied"
    assert service.calls[-1][2]["expected_selection_revision"] == 4
    with pytest.raises(CommandPayloadError):
        _invoke(commands["mutate_plan_scope"], {
            **payload, "operation_ids": ["1" * 32] * 300,
        })
    with pytest.raises(CommandPayloadError):
        _invoke(commands["mutate_plan_scope"], {
            **payload, "expected_view_revision": -1,
        })


def test_plan_highlight_command_is_bounded_and_revisioned() -> None:
    import json

    commands, _slots, service = _commands()
    node_id = "node-" + "4" * 32
    payload = {
        "task_id": TASK_ID, "expected_view_revision": 7,
        "expected_highlight_revision": 4, "gesture": "extend",
        "node_id": node_id,
    }
    assert len(json.dumps(payload).encode("utf-8")) < 256
    assert _invoke(commands["mutate_plan_highlight"], payload)["disposition"] == "applied"
    assert service.calls[-1][2]["expected_highlight_revision"] == 4
    for invalid in (
        {**payload, "node_ids": [node_id] * 300},
        {**payload, "expected_highlight_revision": -1},
        {**payload, "gesture": "clear"},
        {**payload, "node_id": None},
    ):
        with pytest.raises(CommandPayloadError):
            _invoke(commands["mutate_plan_highlight"], invalid)
    assert _invoke(commands["mutate_plan_highlight"], {
        **payload, "gesture": "clear", "node_id": None,
    })["disposition"] == "applied"


def test_plan_highlighted_selection_command_is_bounded_and_revisioned() -> None:
    import json

    commands, _slots, service = _commands()
    payload = {
        "task_id": TASK_ID, "command_id": COMMAND_ID,
        "expected_view_revision": 7, "expected_highlight_revision": 4,
        "expected_selection_revision": 3, "selected": True,
    }
    assert len(json.dumps(payload).encode("utf-8")) < 256
    assert _invoke(commands["mutate_plan_highlighted_selection"], payload)["disposition"] == "applied"
    assert service.calls[-1][2]["expected_highlight_revision"] == 4
    with pytest.raises(CommandPayloadError):
        _invoke(commands["mutate_plan_highlighted_selection"], {
            **payload, "operation_ids": ["1" * 32] * 300,
        })


@pytest.mark.parametrize(
    "result",
    (
        object(),
        service_module.ControlView(
            "accepted", "9" * 32, "running", "paused", "", True
        ),
    ),
)
def test_m1_7_control_execution_refuses_malformed_registry_result(result) -> None:
    class Registry(_Service):
        def control_execution(self, task_id, session_id, action):
            self.calls.append(("control-execution", task_id, session_id, action))
            return result

    registry = Registry()
    commands = production_command_specs(
        picker=lambda: None,
        slots=_Slots(),
        service=object(),
        registry=registry,
        cosmetics=_Cosmetics(),
        shell_ready=lambda _generation: None,
        readiness_echo=lambda _generation, _challenge: False,
    )

    with pytest.raises(RuntimeError, match="invalid control data"):
        _invoke(
            commands["control_execution"],
            {"task_id": TASK_ID, "session_id": SESSION_ID, "action": "pause"},
        )
    assert registry.calls == [
        ("control-execution", TASK_ID, SESSION_ID, "pause")
    ]


def test_cancel_task_session_command_is_bounded_and_answers_a_late_stop(monkeypatch) -> None:
    commands, _slots, service = _commands()
    spec = commands["cancel_task_session"]
    payload = {"task_id": TASK_ID, "session_id": SESSION_ID}
    accepted = dispatch_result(_invoke(spec, payload))["result"]
    assert (accepted["session_id"], accepted["after"], accepted["accepted"]) == (SESSION_ID, "canceling", True)
    assert service.calls == [("cancel-task-session", TASK_ID, SESSION_ID)]

    for bad in ({}, {"task_id": TASK_ID}, {**payload, "action": "cancel"}, {**payload, "task_id": SESSION_ID},
                {**payload, "session_id": SESSION_ID + "0"}, {**payload, "session_id": None}, [payload]):
        with pytest.raises(CommandPayloadError):
            _invoke(spec, bad)
    assert len(service.calls) == 1

    monkeypatch.setattr(service, "cancel_task_session", lambda *_args: None)
    assert dispatch_result(_invoke(spec, payload))["result"] == {
        "code": "not-found", "session_id": SESSION_ID, "before": None, "after": None,
        "detail": "This task has already finished.", "accepted": False,
    }
    for result in (object(), service_module.ControlView("accepted", "9" * 32, "running", "canceling", "", True)):
        monkeypatch.setattr(service, "cancel_task_session", lambda *_args, _result=result: _result)
        with pytest.raises(RuntimeError, match="invalid control data"):
            _invoke(spec, payload)


def test_bulk_control_command_is_bounded_and_returns_exact_counts() -> None:
    commands, _slots, service = _commands()
    spec = commands["control_all_tasks"]
    assert spec.work is CommandWork.ASYNC_SMALL

    assert dispatch_result(_invoke(spec, {"action": "pause"}))["result"] == {
        "paused": 1, "held": 2, "already_pausing": 3, "still_running": 4, "resumed": 0,
        "canceling": 0, "opening": 0,
    }
    assert dispatch_result(_invoke(spec, {"action": "resume"}))["result"] == {
        "paused": 0, "held": 0, "already_pausing": 0, "still_running": 0, "resumed": 5,
        "canceling": 0, "opening": 2,
    }
    assert dispatch_result(_invoke(spec, {"action": "cancel"}))["result"] == {
        "paused": 0, "held": 0, "already_pausing": 0, "still_running": 0, "resumed": 0,
        "canceling": 6, "opening": 0,
    }
    before = len(service.calls)
    for invalid in (
        {}, {"action": "stop"}, {"action": "Pause"}, {"action": None}, {"action": ["cancel"]},
        {"action": "pause", "task_id": TASK_ID}, ["pause"],
        {"action": "cancel", "command_id": COMMAND_ID},
    ):
        with pytest.raises(CommandPayloadError):
            _invoke(spec, invalid)
    assert len(service.calls) == before
    assert service.calls[-3:] == [
        ("control-all-tasks", action) for action in ("pause", "resume", "cancel")
    ]


@pytest.mark.parametrize(
    ("action", "result"),
    (
        ("pause", object()),
        ("pause", service_module.BulkControlView(0, 0, 0, 0, 1, 0)),
        ("resume", service_module.BulkControlView(0, 1, 0, 0, 1, 0)),
        ("pause", service_module.BulkControlView(1, 0, 0, 0, 0, 1)),
        ("resume", service_module.BulkControlView(0, 0, 0, 0, 1, 1)),
        ("cancel", service_module.BulkControlView(1, 0, 0, 0, 0, 1)),
        ("cancel", service_module.BulkControlView(0, 1, 0, 0, 0, 1)),
        ("cancel", service_module.BulkControlView(0, 0, 1, 0, 0, 1)),
        ("cancel", service_module.BulkControlView(0, 0, 0, 1, 0, 1)),
        ("cancel", service_module.BulkControlView(0, 0, 0, 0, 1, 1)),
        ("pause", service_module.BulkControlView(1, 0, 0, 0, 0, 0, 1)),
        ("cancel", service_module.BulkControlView(0, 0, 0, 0, 0, 1, 1)),
        ("resume", service_module.BulkControlView(0, 0, 0, 0, 1, 0, -1)),
        ("pause", service_module.BulkControlView(-1, 0, 0, 0, 0, 0)),
        ("pause", service_module.BulkControlView(True, 0, 0, 0, 0, 0)),
        ("resume", service_module.BulkControlView(0, 0, 0, 0, MAX_JAVASCRIPT_SAFE_INTEGER + 1, 0)),
        ("cancel", service_module.BulkControlView(0, 0, 0, 0, 0, -1)),
        ("cancel", service_module.BulkControlView(0, 0, 0, 0, 0, MAX_JAVASCRIPT_SAFE_INTEGER + 1)),
    ),
)
def test_bulk_control_command_refuses_malformed_registry_result(action, result) -> None:
    class Registry(_Service):
        def control_all_tasks(self, requested):
            self.calls.append(("control-all-tasks", requested))
            return result

    registry = Registry()
    commands = production_command_specs(
        picker=lambda: None,
        slots=_Slots(),
        service=object(),
        registry=registry,
        cosmetics=_Cosmetics(),
        shell_ready=lambda _generation: None,
        readiness_echo=lambda _generation, _challenge: False,
    )

    with pytest.raises(RuntimeError, match="invalid bulk control data"):
        _invoke(commands["control_all_tasks"], {"action": action})
    assert registry.calls == [("control-all-tasks", action)]


def _dispatch_close_tasks(tasks: object, **extra: object):
    """Send one bulk close as the page would, and return the answer and the registry."""

    commands, _slots, service = _commands()
    dispatcher = BridgeDispatcher(
        document=SimpleNamespace(require_trusted=lambda: None), commands=commands,
        admit=lambda _name: AdmissionGranted(OPEN_CONTEXT))
    raw = json.dumps({"schema_version": 1, "request_id": "a1" * 16, "command": "close_tasks",
                      "payload": {"tasks": tasks, **extra}})
    return dispatcher.dispatch(raw), service, raw


def test_bulk_close_carries_every_listed_task_within_both_message_bounds() -> None:
    tasks = [{"task_id": f"task-{index:032x}", "session_id": f"{index:032x}" if index % 2 else None}
             for index in range(TASK_EFFECT_CAPACITY)]
    response, service, raw = _dispatch_close_tasks(tasks)

    assert response["result"] == {"tasks": [{**task, "disposition": "kept"} for task in tasks]}
    assert service.calls == [("close-tasks", tuple((task["task_id"], task["session_id"]) for task in tasks))]
    assert len(raw.encode()) < 65_536 and len(json.dumps(response).encode()) < 65_536


@pytest.mark.parametrize("tasks", [
    None, {}, [], "task", [None], [[TASK_ID, SESSION_ID]],
    [{"task_id": TASK_ID}], [{"session_id": None}],
    [{"task_id": TASK_ID, "session_id": None, "accept_loss": True}],
    [{"task_id": SESSION_ID, "session_id": None}], [{"task_id": 1, "session_id": None}],
    [{"task_id": TASK_ID, "session_id": TASK_ID}], [{"task_id": TASK_ID, "session_id": ""}],
    [{"task_id": TASK_ID, "session_id": 0}], [{"task_id": TASK_ID, "session_id": False}],
    [{"task_id": [TASK_ID], "session_id": None}],
    # A valid task does not carry an invalid one, nor a second proposal for itself.
    [{"task_id": TASK_ID, "session_id": None}, {"task_id": "task-x", "session_id": None}],
    [{"task_id": TASK_ID, "session_id": None}, {"task_id": TASK_ID, "session_id": SESSION_ID}],
    [{"task_id": f"task-{index:032x}", "session_id": None} for index in range(TASK_EFFECT_CAPACITY + 1)],
])
def test_bulk_close_refuses_a_malformed_request_before_the_registry(tasks) -> None:
    response, service, _raw = _dispatch_close_tasks(tasks)
    assert response["ok"] is False and response["error"]["code"] == "invalid_payload"
    assert service.calls == []


def test_bulk_close_refuses_extra_fields_and_an_oversized_request() -> None:
    tasks = [{"task_id": TASK_ID, "session_id": None}]
    for extra in ({"command_id": COMMAND_ID}, {"revision": 0}):
        response, service, _raw = _dispatch_close_tasks(tasks, **extra)
        assert response["error"]["code"] == "invalid_payload" and service.calls == []
    oversized = [{"task_id": f"task-{index:032x}", "session_id": f"{index:032x}"} for index in range(700)]
    response, service, raw = _dispatch_close_tasks(oversized)
    assert len(raw.encode()) > 65_536
    assert response["error"]["code"] == "request_too_large" and service.calls == []


@pytest.mark.parametrize("result", [
    object(),
    SimpleNamespace(tasks=()),
    BulkTaskCloseView(()),
    BulkTaskCloseView([BulkTaskCloseItemView(TASK_ID, SESSION_ID, "closed")]),
    BulkTaskCloseView((SimpleNamespace(task_id=TASK_ID, session_id=SESSION_ID, disposition="closed"),)),
    BulkTaskCloseView((BulkTaskCloseItemView("task-" + "9" * 32, SESSION_ID, "closed"),)),
    BulkTaskCloseView((BulkTaskCloseItemView(TASK_ID, None, "closed"),)),
    BulkTaskCloseView((BulkTaskCloseItemView(TASK_ID, SESSION_ID, "closed"),) * 2),
])
def test_bulk_close_refuses_invalid_or_mismatched_registry_result(result) -> None:
    commands, _slots, service = _commands()
    service.close_tasks = lambda _proposed: result
    with pytest.raises(RuntimeError, match="invalid bulk close data"):
        _invoke(commands["close_tasks"], {"tasks": [{"task_id": TASK_ID, "session_id": SESSION_ID}]})


def test_bulk_close_item_admits_save_errors_only_for_started_tasks() -> None:
    for disposition in ("save_refused", "save_uncertain"):
        BulkTaskCloseItemView(TASK_ID, SESSION_ID, disposition)
        with pytest.raises(ValueError):
            BulkTaskCloseItemView(TASK_ID, None, disposition)
    for disposition in ("pending", "canceled", None):
        with pytest.raises(ValueError):
            BulkTaskCloseItemView(TASK_ID, SESSION_ID, disposition)


def test_async_small_real_command_projections_have_exact_bounded_completion_shapes() -> None:
    commands, _, _ = _commands()
    cases = (
        (
            "create_task",
            {"command_id": COMMAND_ID},
            {"task_id": TASK_ID},
            345,
        ),
        (
            "start_plan",
            {
                "task_id": TASK_ID,
                "command_id": COMMAND_ID,
                "source_id": SOURCE_ID,
                "target_id": TARGET_ID,
                "options": _setup_options_payload(),
            },
            {
                "task_id": TASK_ID,
                "request_id": "4" * 32,
                "session_id": "5" * 32,
            },
            441,
        ),
        (
            "release_terminal_session",
            {"task_id": TASK_ID, "session_id": SESSION_ID, "terminal_revision": 1},
            {"task_id": TASK_ID, "session_id": SESSION_ID, "scan_unread": False, "check_unanswered": False,
             "mismatch_cleared": None},
            462,
        ),
        (
            "close_task",
            {"task_id": TASK_ID, "session_id": SESSION_ID},
            {
                "task_id": TASK_ID,
                "session_id": SESSION_ID,
                "disposition": "closed",
            },
            416,
        ),
    )

    for name, payload, expected, expected_bytes in cases:
        projected = dispatch_result(_invoke(commands[name], payload))["result"]
        assert projected == expected
        envelope = {
            "kind": "namisync.command-completion.v1",
            "phase": "completion",
            "generation": MAX_JAVASCRIPT_SAFE_INTEGER,
            "request_id": "f" * 32,
            "completion_token": "f" * 32,
            "response": {
                "schema_version": 1,
                "request_id": "f" * 32,
                "ok": True,
                "result": projected,
            },
        }
        encoded = json.dumps(
            envelope,
            ensure_ascii=True,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )

        assert len(encoded.encode("utf-8")) == expected_bytes
        assert len(encoded.encode("utf-8")) <= 65_536


def test_br_g_32_command_composition_is_constructor_only() -> None:
    signature = inspect.signature(production_command_specs)
    source = inspect.getsource(
        __import__(
            "namisync.interfaces.web.commands",
            fromlist=["commands"],
        )
    )

    assert tuple(signature.parameters) == (
        "picker",
        "slots",
        "registry",
        "service",
        "cosmetics",
        "shell_ready",
        "readiness_echo",
        "appearance_acknowledged",
        "shell_action",
        "take_drop",
        "notifications",
    )
    assert all(
        parameter.kind is inspect.Parameter.KEYWORD_ONLY
        for parameter in signature.parameters.values()
    )
    assert "extra_commands" not in source
    assert "register" not in source
    assert "test_report" not in source

    assert (
        signature.parameters["shell_ready"].default is inspect.Parameter.empty
    )
    assert (
        signature.parameters["readiness_echo"].default
        is inspect.Parameter.empty
    )
    assert signature.parameters["appearance_acknowledged"].default is None
    assert signature.parameters["notifications"].default is None
    assert signature.parameters["cosmetics"].default is inspect.Parameter.empty
    assert signature.parameters["service"].default is inspect.Parameter.empty


def test_br_g_46_cosmetic_rows_use_only_the_typed_cosmetic_authority() -> None:
    cosmetics = _Cosmetics(
        read_result=CosmeticSectionSnapshot(
            "appearance",
            1,
            7,
            True,
            AppearanceValue(ThemeMode.LIGHT),
        ),
        replace_result=CosmeticReplaceResult(
            "appearance",
            1,
            7,
            True,
            AppearanceValue(ThemeMode.LIGHT),
            CosmeticDisposition.CONFLICT,
        ),
    )
    slots = _Slots()
    service = _Service()
    commands = production_command_specs(
        picker=lambda: None,
        slots=slots,
        service=service,
        registry=service,
        cosmetics=cosmetics,
        shell_ready=lambda _generation: None,
        readiness_echo=lambda _generation, _challenge: False,
    )

    assert _invoke(
        commands["read_cosmetic_section"],
        {
            "section": "appearance",
            "value_version": 1,
            "applied_presentation_revision": None,
        },
    ) == {
        "section": "appearance",
        "value_version": 1,
        "revision": 7,
        "dirty": True,
        "value": {"theme": "light"},
    }
    assert _invoke(
        commands["replace_cosmetic_section"],
        {
            "section": "appearance",
            "value_version": 1,
            "expected_revision": 6,
            "value": {"theme": "dark"},
        },
    ) == {
        "section": "appearance",
        "value_version": 1,
        "revision": 7,
        "dirty": True,
        "value": {"theme": "light"},
        "disposition": "conflict",
    }
    assert cosmetics.calls == [
        ("read", "appearance", 1),
        (
            "replace",
            "appearance",
            1,
            6,
            AppearanceValue(ThemeMode.DARK),
        ),
    ]
    assert slots.stored == []
    assert slots.resolved == []
    assert service.calls == []
    assert service.replays == []


def test_read_cosmetic_section_reports_only_an_exact_applied_revision() -> None:
    acknowledgments: list[int] = []
    commands = production_command_specs(
        picker=lambda: None,
        slots=_Slots(),
        service=object(),
        registry=_Service(),
        cosmetics=_Cosmetics(),
        shell_ready=lambda _generation: None,
        readiness_echo=lambda _generation, _challenge: False,
        appearance_acknowledged=acknowledgments.append,
    )

    for revision in (23, MAX_JAVASCRIPT_SAFE_INTEGER, None):
        _invoke(
            commands["read_cosmetic_section"],
            {
                "section": "appearance",
                "value_version": 1,
                "applied_presentation_revision": revision,
            },
        )

    assert acknowledgments == [23, MAX_JAVASCRIPT_SAFE_INTEGER]


@pytest.mark.parametrize(
    ("theme", "expected_revision"),
    [
        ("system", 0),
        ("light", 1),
        ("dark", 9_007_199_254_740_991),
    ],
)
def test_br_g_46_replace_cosmetic_section_accepts_exact_v1_values(
    theme: str,
    expected_revision: int,
) -> None:
    cosmetics = _Cosmetics()
    commands = production_command_specs(
        picker=lambda: None,
        slots=_Slots(),
        service=object(),
        registry=_Service(),
        cosmetics=cosmetics,
        shell_ready=lambda _generation: None,
        readiness_echo=lambda _generation, _challenge: False,
    )

    _invoke(
        commands["replace_cosmetic_section"],
        {
            "section": "appearance",
            "value_version": 1,
            "expected_revision": expected_revision,
            "value": {"theme": theme},
        },
    )

    assert cosmetics.calls == [
        (
            "replace",
            "appearance",
            1,
            expected_revision,
            AppearanceValue(ThemeMode(theme)),
        )
    ]


class _PayloadDict(dict[object, object]):
    pass


@pytest.mark.parametrize(
    "payload",
    [
        None,
        [],
        {},
        {"section": "appearance"},
        {"section": "appearance", "value_version": 1, "extra": None},
        {"section": "other", "value_version": 1},
        {"section": 1, "value_version": 1},
        {"section": "appearance", "value_version": True},
        {"section": "appearance", "value_version": 1.0},
        {"section": "appearance", "value_version": 2},
        {
            "section": "appearance",
            "value_version": 1,
            "applied_presentation_revision": True,
        },
        {
            "section": "appearance",
            "value_version": 1,
            "applied_presentation_revision": -1,
        },
        {
            "section": "appearance",
            "value_version": 1,
            "applied_presentation_revision": (
                MAX_JAVASCRIPT_SAFE_INTEGER + 1
            ),
        },
        _PayloadDict(section="appearance", value_version=1),
    ],
)
def test_br_g_46_read_cosmetic_section_rejects_non_exact_payloads(
    payload: object,
) -> None:
    commands, _, _ = _commands()

    with pytest.raises(CommandPayloadError):
        _invoke(commands["read_cosmetic_section"], payload)


@pytest.mark.parametrize(
    "payload",
    [
        None,
        [],
        {},
        {
            "section": "appearance",
            "value_version": 1,
            "expected_revision": 0,
        },
        {
            "section": "appearance",
            "value_version": 1,
            "expected_revision": 0,
            "value": {"theme": "system"},
            "extra": None,
        },
        {
            "section": "other",
            "value_version": 1,
            "expected_revision": 0,
            "value": {"theme": "system"},
        },
        {
            "section": "appearance",
            "value_version": True,
            "expected_revision": 0,
            "value": {"theme": "system"},
        },
        {
            "section": "appearance",
            "value_version": 1,
            "expected_revision": True,
            "value": {"theme": "system"},
        },
        {
            "section": "appearance",
            "value_version": 1,
            "expected_revision": -1,
            "value": {"theme": "system"},
        },
        {
            "section": "appearance",
            "value_version": 1,
            "expected_revision": 1.0,
            "value": {"theme": "system"},
        },
        {
            "section": "appearance",
            "value_version": 1,
            "expected_revision": 9_007_199_254_740_992,
            "value": {"theme": "system"},
        },
        {
            "section": "appearance",
            "value_version": 1,
            "expected_revision": 0,
            "value": None,
        },
        {
            "section": "appearance",
            "value_version": 1,
            "expected_revision": 0,
            "value": {},
        },
        {
            "section": "appearance",
            "value_version": 1,
            "expected_revision": 0,
            "value": {"theme": "system", "extra": None},
        },
        {
            "section": "appearance",
            "value_version": 1,
            "expected_revision": 0,
            "value": {"theme": "SYSTEM"},
        },
        {
            "section": "appearance",
            "value_version": 1,
            "expected_revision": 0,
            "value": {"theme": 1},
        },
        {
            "section": "appearance",
            "value_version": 1,
            "expected_revision": 0,
            "value": _PayloadDict(theme="system"),
        },
        _PayloadDict(
            section="appearance",
            value_version=1,
            expected_revision=0,
            value={"theme": "system"},
        ),
    ],
)
def test_br_g_46_replace_cosmetic_section_rejects_non_exact_payloads(
    payload: object,
) -> None:
    commands, _, _ = _commands()

    with pytest.raises(CommandPayloadError):
        _invoke(commands["replace_cosmetic_section"], payload)


@pytest.mark.parametrize(
    ("command", "result"),
    [
        (
            "read_cosmetic_section",
            CosmeticReplaceResult(
                "appearance",
                1,
                0,
                False,
                AppearanceValue(),
                CosmeticDisposition.NOOP,
            ),
        ),
        (
            "read_cosmetic_section",
            CosmeticSectionSnapshot(
                "appearance",
                1,
                True,  # type: ignore[arg-type]
                False,
                AppearanceValue(),
            ),
        ),
        (
            "read_cosmetic_section",
            CosmeticSectionSnapshot(
                "appearance",
                1,
                9_007_199_254_740_992,
                False,
                AppearanceValue(),
            ),
        ),
        (
            "read_cosmetic_section",
            CosmeticSectionSnapshot(
                "other",
                1,
                0,
                False,
                AppearanceValue(),
            ),
        ),
        (
            "read_cosmetic_section",
            CosmeticSectionSnapshot(
                "appearance",
                1,
                0,
                0,  # type: ignore[arg-type]
                AppearanceValue(),
            ),
        ),
        (
            "replace_cosmetic_section",
            CosmeticSectionSnapshot(
                "appearance",
                1,
                0,
                False,
                AppearanceValue(),
            ),
        ),
        (
            "replace_cosmetic_section",
            CosmeticReplaceResult(
                "appearance",
                1,
                0,
                False,
                AppearanceValue(),
                "noop",  # type: ignore[arg-type]
            ),
        ),
    ],
)
def test_br_g_46_cosmetic_rows_reject_invalid_authority_results(
    command: str,
    result: object,
) -> None:
    cosmetics = _Cosmetics(
        read_result=result,
        replace_result=result,
    )
    commands = production_command_specs(
        picker=lambda: None,
        slots=_Slots(),
        service=object(),
        registry=_Service(),
        cosmetics=cosmetics,
        shell_ready=lambda _generation: None,
        readiness_echo=lambda _generation, _challenge: False,
    )
    payload = (
        {
            "section": "appearance",
            "value_version": 1,
            "applied_presentation_revision": None,
        }
        if command == "read_cosmetic_section"
        else {
            "section": "appearance",
            "value_version": 1,
            "expected_revision": 0,
            "value": {"theme": "system"},
        }
    )

    with pytest.raises(RuntimeError, match="invalid data"):
        _invoke(commands[command], payload)


@pytest.mark.parametrize(
    ("command", "payload"),
    [
        (
            "read_cosmetic_section",
            {
                "section": "appearance",
                "value_version": 1,
                "applied_presentation_revision": None,
            },
        ),
        (
            "replace_cosmetic_section",
            {
                "section": "appearance",
                "value_version": 1,
                "expected_revision": 0,
                "value": {"theme": "system"},
            },
        ),
    ],
)
def test_br_g_46_cosmetic_rows_are_open_phase_only(
    command: str,
    payload: object,
) -> None:
    cosmetics = _Cosmetics()
    commands = production_command_specs(
        picker=lambda: None,
        slots=_Slots(),
        service=object(),
        registry=_Service(),
        cosmetics=cosmetics,
        shell_ready=lambda _generation: None,
        readiness_echo=lambda _generation, _challenge: False,
    )

    with pytest.raises(CommandAdmissionError):
        _invoke(commands[command], payload, context=BOOTSTRAP_CONTEXT)
    assert cosmetics.calls == []


def test_shell_ready_requires_its_exact_context_and_empty_payload() -> None:
    acknowledgements: list[str] = []
    commands = production_command_specs(
        picker=lambda: None,
        slots=_Slots(),
        service=object(),
        registry=_Service(),
        cosmetics=_Cosmetics(),
        shell_ready=lambda generation: acknowledgements.append(str(generation)),
        readiness_echo=lambda _generation, _challenge: False,
    )

    assert _invoke(
        commands["shell_ready"],
        {},
        context=BOOTSTRAP_CONTEXT,
    ) == {
        "acknowledged": True
    }
    assert acknowledgements == ["7"]
    with pytest.raises(CommandAdmissionError, match="readiness context"):
        _invoke(commands["shell_ready"], {})
    for payload in ({"unexpected": True}, [], None):
        with pytest.raises(CommandPayloadError):
            _invoke(
                commands["shell_ready"],
                payload,
                context=BOOTSTRAP_CONTEXT,
            )
    assert acknowledgements == ["7"]


def test_readiness_echo_requires_exact_context_and_challenge() -> None:
    echoes: list[tuple[int, str]] = []

    def echo(generation: int, challenge: str) -> bool:
        echoes.append((generation, challenge))
        return len(echoes) > 1

    commands = production_command_specs(
        picker=lambda: None,
        slots=_Slots(),
        service=object(),
        registry=_Service(),
        cosmetics=_Cosmetics(),
        shell_ready=lambda _generation: None,
        readiness_echo=echo,
    )
    challenge = "a3" * 16

    assert _invoke(
        commands["readiness_echo"],
        {"challenge": challenge},
        context=BOOTSTRAP_CONTEXT,
    ) == {"acknowledged": False}
    assert _invoke(
        commands["readiness_echo"],
        {"challenge": challenge},
        context=BOOTSTRAP_CONTEXT,
    ) == {"acknowledged": True}
    assert echoes == [(7, challenge), (7, challenge)]

    with pytest.raises(CommandAdmissionError, match="readiness context"):
        _invoke(commands["readiness_echo"], {"challenge": challenge})
    for payload in (
        {},
        {"challenge": "A" * 32},
        {"challenge": "a" * 31},
        {"challenge": challenge, "unexpected": True},
        {"challenge": 7},
    ):
        with pytest.raises(CommandPayloadError):
            _invoke(
                commands["readiness_echo"],
                payload,
                context=BOOTSTRAP_CONTEXT,
            )
    assert echoes == [(7, challenge), (7, challenge)]


def test_readiness_echo_refuses_non_boolean_callback_result() -> None:
    commands = production_command_specs(
        picker=lambda: None,
        slots=_Slots(),
        service=object(),
        registry=_Service(),
        cosmetics=_Cosmetics(),
        shell_ready=lambda _generation: None,
        readiness_echo=lambda _generation, _challenge: 1,  # type: ignore[return-value]
    )

    with pytest.raises(TypeError, match="returned invalid data"):
        _invoke(
            commands["readiness_echo"],
            {"challenge": "b" * 32},
            context=BOOTSTRAP_CONTEXT,
        )


def test_br_g_32_folder_picker_returns_only_opaque_presentation_data() -> None:
    private_path = r"C:\Users\Someone\secret <folder>"
    commands, slots, _ = _commands(picker=lambda: (private_path,))

    result = _invoke(commands["pick_folder"], {"purpose": "source"})

    assert result == {
        "purpose": "source",
        "state": "resolved",
        "choice_id": SOURCE_ID,
        "continuation_id": None,
        "display": private_path,
        "location_id": None,
        "candidates": [],
        "detail": None,
    }
    chosen = replace(LocationCandidate.literal(private_path), expected_location=(VolumeId("serial", "NTFS"), ""))
    assert slots.stored == [(chosen, "source")]


def test_br_g_32_folder_picker_cancel_creates_no_slot() -> None:
    commands, slots, _ = _commands(picker=lambda: None)

    assert _invoke(commands["pick_folder"], {"purpose": "target"}) is None
    assert slots.stored == []


def test_folder_drop_reuses_picker_admission_and_keeps_browse_text_only(tmp_path: Path) -> None:
    folder = tmp_path / "写真"
    folder.mkdir()
    payload = {"purpose": "browse", "drop_id": "ab" * 16}
    commands, slots, service = _commands(
        picker=lambda: pytest.fail("drop opened the picker"),
        take_drop={payload["drop_id"]: str(folder)}.get,
    )
    pick = commands["pick_folder"]
    assert _invoke(pick, payload) == str(folder)
    assert not service.calls and not slots.stored
    picker, expected, _ = _commands(picker=lambda: (str(folder),))
    assert _invoke(pick, payload | {"purpose": "source"}) == _invoke(
        picker["pick_folder"], {"purpose": "source"},
    )
    assert slots.stored == expected.stored and len(slots.stored) == 1


def test_folder_drop_refuses_files_missing_paths_and_bad_tokens(tmp_path: Path) -> None:
    file = tmp_path / "file"
    file.touch()
    paths = {"a" * 32: str(file), "b" * 32: str(tmp_path / "gone")}
    commands, slots, service = _commands(
        picker=lambda: pytest.fail("drop opened the picker"), take_drop=paths.get,
    )
    pick = commands["pick_folder"]
    for purpose in ("source", "target", "inventory", "browse"):
        assert _invoke(pick, {"purpose": purpose, "drop_id": "a" * 32}) is False
        assert _invoke(pick, {"purpose": purpose, "drop_id": "b" * 32}) is None
        assert _invoke(pick, {"purpose": purpose, "drop_id": "c" * 32}) is None
    for token in (None, True, 1, "", "a" * 31, "A" * 32, "g" * 32, "a" * 33):
        with pytest.raises(CommandPayloadError):
            _invoke(pick, {"purpose": "source", "drop_id": token})
    assert not slots.stored and not service.calls


def test_comparison_admits_two_paths_and_only_folder_view_gestures() -> None:
    commands, slots, registry = _commands()
    task = "task-" + "1" * 32
    payload = {"task_id": task, "session_id": None, "command_id": "a" * 32, "a": r"C:\A", "b": r"D:\B", "record": True}
    receipt = TaskStartView(task, "b" * 32, "c" * 32)

    def start(*args, **kw):
        registry.calls.append((args, kw))
        return receipt

    registry.start_comparison = start
    spec = commands["start_comparison"]
    for bad in ({"a": None}, {"b": "bad\x00"}, {"b": "🌊" * 16384}, {"a": {"location_id": 1}},
                {"session_id": "unknown"}, {"record": 1}, {"record": None}, {"source_id": "slot-" + "2" * 32}):
        with pytest.raises(CommandPayloadError):
            _invoke(spec, payload | bad)
    assert not registry.calls and not slots.stored
    assert _invoke(spec, payload) == receipt
    assert registry.calls[0][0] == (task, None, payload["a"], payload["b"], True)
    assert registry.calls[0][1]["wire_intent"] == ("comparison", *registry.calls[0][0])
    view = {"task_id": task, "expected_revision": 3, "search_query": "", "filters": ["differences"],
            "sort_column": "b-modified", "sort_direction": "descending", "focus_node_id": None,
            "collapse_node_id": None, "collapsed": None}
    registry.read_comparison = lambda **kw: kw
    spec = commands["update_comparison_view"]
    for bad in ({"filters": ["copy"]}, {"sort_column": "path"}, {"focus_node_id": r"C:\A"},
                {"collapsed": True}, {"expected_revision": True}, {"selected": True}):
        with pytest.raises(CommandPayloadError):
            _invoke(spec, view | bad)
    assert _invoke(spec, view) == view | {"action": "update", "filters": frozenset({"differences"})}


def test_browse_picks_only_text_and_never_admits_a_folder() -> None:
    commands, slots, service = _commands(picker=lambda: [r"C:\Photos"])
    service.admit_location_candidate = lambda _: pytest.fail("Browse admitted a location")
    assert _invoke(commands["pick_folder"], {"purpose": "browse"}) == r"C:\Photos"
    assert not slots.stored and not service.calls
    invalid, _, _ = _commands(picker=lambda: ["🌊" * 16384])
    with pytest.raises(PickerUnavailableError):
        _invoke(invalid["pick_folder"], {"purpose": "browse"})


def test_drive_menu_never_opens_a_different_card_under_the_same_letter(monkeypatch):
    from namisync.workflows import shell_paths

    commands, _, _ = _commands()
    old = VolumeId("12345678", "exFAT")
    new = VolumeId("87654321", "exFAT")
    monkeypatch.setattr(volumes, "volume_roots", lambda: ("S:\\",))
    monkeypatch.setattr(volumes, "read_volume", lambda _:
                        volumes.VolumeOverview("SD", "exFAT", "removable", None, 3, 10, "ready", old))
    row, = _invoke(commands["read_volumes"], {"refresh": True})
    deadline = time.monotonic() + 5
    while row["state"] == "reading" and time.monotonic() < deadline:
        time.sleep(0.01)
        row, = _invoke(commands["read_volumes"], {"refresh": False})
    assert row["state"] == "ready"
    assert _invoke(commands["read_volumes"], {"refresh": False}) == [row]
    seen = []
    monkeypatch.setattr(shell_paths, "logical_drive_roots", lambda: ("S:\\",))

    def check(authority):
        seen.append(authority.expected_volume_id)
        if authority.expected_volume_id != new:
            raise OSError("volume changed")

    monkeypatch.setattr(shell_paths, "volume_name", lambda _: "local")
    monkeypatch.setattr(shell_paths, "admit_root", check)
    request = {"row": {"key": row["shell_id"]}, "action": "explore", "side": "item"}
    assert _invoke(commands["shell_action"], request) == "offline"
    assert seen and set(seen) == {old}


@pytest.mark.parametrize("remapped", [False, True])
def test_volume_snapshot_retains_one_blocked_query_through_refresh(monkeypatch, remapped):
    commands, slots, registry = _commands()
    roots = ("C:\\", "N:\\")
    clock = 0
    waiting = threading.Event()
    release = threading.Event()
    workers = []

    def read(root):
        label = "Local"
        if root == "N:\\":
            workers.append(threading.current_thread())
            label = "Original" if len(workers) == 1 else "Replacement"
            waiting.set()
            release.wait(10)
        return volumes.VolumeOverview(label, "NTFS", "network" if root == "N:\\" else "SSD",
                                      None, 123, 2**54, "ready")

    monkeypatch.setattr(volumes, "volume_roots", lambda: roots)
    monkeypatch.setattr(volumes, "read_volume", read)
    monkeypatch.setattr(volumes, "monotonic", lambda: clock)

    def snapshot(refresh=False):
        rows = _invoke(commands["read_volumes"], {"refresh": refresh})
        for row in rows:
            assert len(row.pop("shell_id")) == 32
        return rows

    def ready(index):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            row = snapshot()[index]
            if row["state"] == "ready":
                return row
            time.sleep(0.01)
        pytest.fail("drive did not finish")

    try:
        assert snapshot() == []
        assert snapshot(True)[1] == {"letter": "N", "state": "reading"}
        assert waiting.wait(5) and workers[0].daemon
        assert ready(0)["total"] == str(2**54)
        clock = 2.999
        assert snapshot(True)[1]["state"] == "reading"
        clock = 3
        assert snapshot(True)[1] == {"letter": "N", "state": "late"}
        if remapped:
            roots = ("C:\\",)
            assert len(snapshot(True)) == 1
            roots = ("C:\\", "N:\\")
            assert snapshot(True)[1]["state"] == "late"
        assert len(workers) == 1
    finally:
        release.set()
    assert ready(1)["label"] == ("Replacement" if remapped else "Original")
    assert len(workers) == (2 if remapped else 1)
    assert not slots.stored and not registry.calls


def test_probe_recent_pairs_deduplicates_bounded_locations_and_projects_raw_states(
) -> None:
    used_at = datetime(2026, 9, 11, tzinfo=timezone.utc)
    locations = tuple(
        RememberedLocation(
            index,
            VolumeId(f"volume-{index}", "NTFS"),
            f"folder-{index}",
            f"{chr(64 + index)}:\\",
            used_at,
        )
        for index in range(1, 11)
    )
    target_indexes = (5, 5, 7, 8, 9)
    pairs = tuple(
        RememberedPair(index, locations[index - 1], locations[target_index], used_at)
        for index, target_index in enumerate(target_indexes, start=1)
    )
    projected_states = (
        LocationCandidateState.RESOLVED,
        LocationCandidateState.OFFLINE,
        LocationCandidateState.AMBIGUOUS,
        LocationCandidateState.MISSING,
        LocationCandidateState.NOT_DIRECTORY,
        LocationCandidateState.REPARSE,
        LocationCandidateState.PLACEHOLDER,
        LocationCandidateState.REMOTE,
        LocationCandidateState.UNSUPPORTED_VOLUME,
        LocationCandidateState.UNAVAILABLE,
    )

    class Service(_Service):
        def __init__(self) -> None:
            super().__init__()
            self.admissions: list[LocationCandidate] = []

        def remembered_locations(self):
            return RememberedLocations((), (), pairs, LEDGER)

        def admit_location_candidate(self, candidate):
            self.admissions.append(candidate)
            state = projected_states[candidate.location_id - 1]
            if state is not LocationCandidateState.RESOLVED:
                return LocationCandidateResult(candidate, state)
            return super().admit_location_candidate(candidate)

    service = Service()
    slots = _Slots()
    commands = production_command_specs(
        picker=lambda: None,
        slots=slots,
        service=service,
        registry=service,
        cosmetics=_Cosmetics(),
        shell_ready=lambda _generation: None,
        readiness_echo=lambda _generation, _challenge: False,
    )

    assert _invoke(commands["probe_recent_pairs"], {}) == {
        "ledger_instance": LEDGER,
        "pairs": [
            {
                "mapping_id": str(index),
                "source_id": str(index),
                "target_id": str(target_indexes[index - 1] + 1),
                "source_state": projected_states[index - 1].value,
                "target_state": projected_states[target_indexes[index - 1]].value,
            }
            for index in range(1, 6)
        ]
    }
    assert service.admissions == [
        LocationCandidate.remembered(index, ledger_instance=LEDGER)
        for index in (1, 6, 2, 3, 8, 4, 9, 5, 10)
    ]
    assert slots.stored == []
    assert slots.resolved == []


@pytest.mark.parametrize("payload", [None, [], {"unexpected": None}])
def test_probe_recent_pairs_rejects_nonempty_or_nonobject_payload(
    payload: object,
) -> None:
    commands, _, service = _commands()

    with pytest.raises(CommandPayloadError, match="probe_recent_pairs payload"):
        _invoke(commands["probe_recent_pairs"], payload)

    assert service.calls == []


def test_br_g_32_ambiguous_picker_requires_opaque_fresh_continuation(
    monkeypatch,
) -> None:
    candidate = LocationCandidate.literal(r"C:\private\source")
    first_binding = LocationBinding(
        VolumeId("serial", "NTFS"),
        "folder",
        "C:\\",
        ("C:\\", "D:\\"),
        True,
    )
    candidates = first_binding.expected_mounts
    first_resolution = VolumeResolution(
        VolumeResolutionState.AMBIGUOUS,
        first_binding,
        candidates=candidates,
        detail="Choose a current mount",
    )

    class Service(_Service):
        def __init__(self) -> None:
            super().__init__()
            self.admissions = []
            self.changed = False

        def admit_location_candidate(self, value):
            self.admissions.append(value)
            if value.selected_mount is None:
                return LocationCandidateResult(
                    value,
                    LocationCandidateState.AMBIGUOUS,
                    first_binding,
                    None,
                    candidates,
                    "Choose a current mount",
                    first_resolution,
                )
            return LocationCandidateResult(
                value,
                LocationCandidateState.RESOLVED,
                LocationBinding(
                    first_binding.volume_id,
                    first_binding.volume_relative_path,
                    value.selected_mount,
                    candidates,
                    False,
                ),
                value.selected_mount + "folder",
                candidates,
            )

    service = Service()
    slots = FolderSlotTable(token=iter(("1" * 32, "2" * 32)).__next__)
    admitted_containers = []
    snapshot_response = bridge_module.snapshot_bridge_response_result

    def capture_admission(value, request_id, maximum_json_bytes=None):
        admitted_containers.append(value)
        if maximum_json_bytes is None:
            return snapshot_response(value, request_id)
        return snapshot_response(value, request_id, maximum_json_bytes)

    monkeypatch.setattr(
        bridge_module,
        "snapshot_bridge_response_result",
        capture_admission,
    )
    commands = production_command_specs(
        picker=lambda: (candidate.path,),
        slots=slots,
        service=service,
        registry=service,
        cosmetics=_Cosmetics(),
        shell_ready=lambda _generation: None,
        readiness_echo=lambda _generation, _challenge: False,
    )

    ambiguous = _invoke(commands["pick_folder"], {"purpose": "source"})
    assert ambiguous["choice_id"] is None
    assert ambiguous["continuation_id"] == "slot-" + "1" * 32
    assert len(admitted_containers) == 1
    admitted_container = admitted_containers[0]
    assert set(admitted_container) == {"continuation", "response"}
    assert admitted_container["response"] == ambiguous
    assert set(admitted_container["continuation"]) == {
        "candidate", "binding", "candidates",
    }
    resolved = _invoke(
        commands["admit_location"],
        {
            "purpose": "source",
            "continuation_id": ambiguous["continuation_id"],
            "mount_index": 1,
        },
    )
    assert resolved["state"] == "resolved"
    assert resolved["choice_id"] == "slot-" + "2" * 32
    assert resolved["continuation_id"] is None
    chosen = slots.resolve(resolved["choice_id"], purpose="source")
    assert chosen.expected_location == (first_binding.volume_id, first_binding.volume_relative_path)
    assert chosen.selected_mount == first_binding.expected_mounts[1]
    assert service.admissions == [
        candidate,
        LocationCandidate.literal(candidate.path, selected_mount="D:\\"),
    ]
    service.changed = True

    original = service.admit_location_candidate

    def changed_mount_admission(value):
        result = original(value)
        if value.selected_mount is None:
            return result
        changed_mount = "D:\\" if value.selected_mount == "C:\\" else "C:\\"
        return LocationCandidateResult(
            value,
            LocationCandidateState.RESOLVED,
            LocationBinding(
                first_binding.volume_id,
                first_binding.volume_relative_path,
                changed_mount,
                candidates,
                False,
            ),
            changed_mount + "folder",
            candidates,
        )
    service.admit_location_candidate = changed_mount_admission
    changed = _invoke(
        commands["admit_location"],
        {
            "purpose": "source",
            "continuation_id": ambiguous["continuation_id"],
            "mount_index": 0,
        },
    )
    assert changed["state"] == "changed"
    assert changed["choice_id"] is None
    assert changed["continuation_id"] is None

    def ambiguous_admission(value):
        return LocationCandidateResult(
            value,
            LocationCandidateState.AMBIGUOUS,
            first_binding,
            None,
            candidates,
            "Choose a current mount",
            first_resolution,
        )

    service.admit_location_candidate = ambiguous_admission
    still_ambiguous = _invoke(
        commands["admit_location"],
        {
            "purpose": "source",
            "continuation_id": ambiguous["continuation_id"],
            "mount_index": 0,
        },
    )
    assert still_ambiguous["state"] == "ambiguous"
    assert still_ambiguous["choice_id"] is None
    assert still_ambiguous["continuation_id"] is None

    reordered = ("D:\\", "C:\\")
    reordered_binding = LocationBinding(
        first_binding.volume_id,
        first_binding.volume_relative_path,
        reordered[0],
        reordered,
        True,
    )
    reordered_resolution = VolumeResolution(
        VolumeResolutionState.AMBIGUOUS,
        reordered_binding,
        candidates=reordered,
        detail="Choose a current mount",
    )
    service.admit_location_candidate = lambda value: LocationCandidateResult(
        value,
        LocationCandidateState.AMBIGUOUS,
        reordered_binding,
        None,
        reordered,
        "Choose a current mount",
        reordered_resolution,
    )
    changed_order = _invoke(
        commands["admit_location"],
        {
            "purpose": "source",
            "continuation_id": ambiguous["continuation_id"],
            "mount_index": 0,
        },
    )
    assert changed_order["state"] == "changed"
    assert changed_order["candidates"] == list(reordered)

    offline_resolution = VolumeResolution(
        VolumeResolutionState.OFFLINE,
        first_binding,
        candidates=(),
        detail="recorded volume is not mounted",
    )
    service.admit_location_candidate = lambda value: LocationCandidateResult(
        value,
        LocationCandidateState.OFFLINE,
        first_binding,
        None,
        (),
        "recorded volume is not mounted",
        offline_resolution,
    )
    disappeared = _invoke(
        commands["admit_location"],
        {
            "purpose": "source",
            "continuation_id": ambiguous["continuation_id"],
            "mount_index": 0,
        },
    )
    assert disappeared["state"] == "offline"
    assert disappeared["candidates"] == []


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {
            "candidate": {
                "kind": "literal_path",
                "path": r"C:\source",
                "selected_mount": None,
            },
        },
        {"purpose": "source"},
        {
            "purpose": "source",
            "continuation_id": SOURCE_ID,
            "mount_index": 0,
            "unexpected": None,
        },
    ],
)
def test_br_g_32_admit_location_validates_exact_keys_before_indexing(
    payload: object,
) -> None:
    commands, _, service = _commands()

    with pytest.raises(CommandPayloadError, match="admit_location payload"):
        _invoke(commands["admit_location"], payload)

    assert service.calls == []


@pytest.mark.parametrize(
    ("candidate", "expected"),
    [
        (
            {"kind": "literal_path", "path": r"C:\typed 🌊", "selected_mount": None},
            LocationCandidate.literal(r"C:\typed 🌊"),
        ),
        (
            {"kind": "remembered_location", "location_id": "1", "ledger_instance": LEDGER, "selected_mount": None},
            LocationCandidate.remembered(1, ledger_instance=LEDGER),
        ),
        (
            {"kind": "remembered_location", "location_id": str(MAX_JAVASCRIPT_SAFE_INTEGER), "ledger_instance": LEDGER, "selected_mount": None},
            LocationCandidate.remembered(MAX_JAVASCRIPT_SAFE_INTEGER, ledger_instance=LEDGER),
        ),
    ],
)
def test_admit_location_routes_valid_typed_candidates_before_storing_choice(
    monkeypatch: pytest.MonkeyPatch,
    candidate: dict[str, object],
    expected: LocationCandidate,
) -> None:
    commands, slots, service = _commands()
    admitted: list[LocationCandidate] = []
    admit = service.admit_location_candidate

    def record_admission(value: LocationCandidate) -> LocationCandidateResult:
        admitted.append(value)
        assert slots.stored == []
        return admit(value)

    monkeypatch.setattr(service, "admit_location_candidate", record_admission)

    result = _invoke(
        commands["admit_location"],
        {"purpose": "source", "candidate": candidate},
    )

    assert admitted == [expected]
    chosen = expected if expected.path is None else replace(expected, expected_location=(VolumeId("serial", "NTFS"), ""))
    assert slots.stored == [(chosen, "source")]
    assert result == {
        "purpose": "source",
        "state": "resolved",
        "choice_id": SOURCE_ID,
        "continuation_id": None,
        "display": expected.path or r"C:\remembered",
        "location_id": None if expected.location_id is None else str(expected.location_id),
        "candidates": [],
        "detail": None,
    }


@pytest.mark.parametrize(
    "candidate",
    [
        None,
        [],
        {},
        {"kind": "unknown", "path": r"C:\source", "selected_mount": None},
        {"kind": True, "path": r"C:\source", "selected_mount": None},
        {"kind": "literal_path", "path": r"C:\source"},
        {"kind": "literal_path", "path": r"C:\source", "selected_mount": None, "extra": None},
        {"kind": "literal_path", "path": r"C:\source", "selected_mount": None, "expected_location": ["serial", ""]},
        {"kind": "literal_path", "path": None, "selected_mount": None},
        {"kind": "literal_path", "path": "", "selected_mount": None},
        {"kind": "literal_path", "path": "\ud800", "selected_mount": None},
        {"kind": "remembered_location", "location_id": "1"},
        {"kind": "remembered_location", "location_id": "1", "ledger_instance": LEDGER, "selected_mount": None, "extra": None},
        {"kind": "remembered_location", "location_id": "1", "selected_mount": None},
        *(
            {"kind": "remembered_location", "location_id": "1", "ledger_instance": value, "selected_mount": None}
            for value in (None, "", "a" * 31, "A" * 32, "a" * 33, "g" * 32, 1, True)
        ),
        *(
            {"kind": "remembered_location", "location_id": value, "ledger_instance": LEDGER, "selected_mount": None}
            for value in ("0", "-1", "01", "+1", " 1", "1 ", "١", str(MAX_JAVASCRIPT_SAFE_INTEGER + 1), str((1 << 63) - 1), str(1 << 63), 1, True, None)
        ),
    ],
)
def test_admit_location_rejects_nested_candidates_before_admission_or_slot_effects(
    monkeypatch: pytest.MonkeyPatch,
    candidate: object,
) -> None:
    commands, slots, service = _commands()
    admitted: list[object] = []
    monkeypatch.setattr(service, "admit_location_candidate", admitted.append)

    with pytest.raises(CommandPayloadError, match="admit_location payload"):
        _invoke(
            commands["admit_location"],
            {"purpose": "source", "candidate": candidate},
        )

    assert admitted == []
    assert slots.stored == []
    assert service.calls == []


def test_br_g_32_synthetic_escape_projection_admits_combined_size_before_eviction() -> None:
    mount_paths = tuple(
        "\x01" * 32_765 + f"{index:02d}"
        for index in range(27)
    )
    candidate = LocationCandidate.literal(r"C:\private\source")
    binding = LocationBinding(
        VolumeId("serial", "NTFS"),
        "folder",
        mount_paths[0],
        mount_paths,
        True,
    )
    resolution = VolumeResolution(
        VolumeResolutionState.AMBIGUOUS,
        binding,
        candidates=mount_paths,
        detail="Choose a current mount",
    )
    result = LocationCandidateResult(
        candidate,
        LocationCandidateState.AMBIGUOUS,
        binding,
        None,
        mount_paths,
        "Choose a current mount",
        resolution,
    )
    public_choice = {
        "purpose": "source",
        "state": "ambiguous",
        "choice_id": None,
        "continuation_id": "slot-" + f"{32:032x}",
        "display": candidate.path,
        "location_id": None,
        "candidates": list(mount_paths),
        "detail": "Choose a current mount",
    }
    assert snapshot_bridge_response_result(public_choice, "0" * 32) == public_choice

    class Service(_Service):
        def admit_location_candidate(self, value):
            assert value == candidate
            return result

    tokens = iter(f"{index:032x}" for index in range(256))
    slots = FolderSlotTable(token=tokens.__next__)
    retained = {
        slots.store(LocationCandidate.literal(f"path-{index}"), purpose="source")[0]
        for index in range(128)  # a full slot table
    }
    commands = production_command_specs(
        picker=lambda: (candidate.path,),
        slots=slots,
        registry=object(),
        service=Service(),
        cosmetics=_Cosmetics(),
        shell_ready=lambda _generation: None,
        readiness_echo=lambda _generation, _challenge: False,
    )

    with pytest.raises(BridgeResponseTooLargeError):
        _invoke(commands["pick_folder"], {"purpose": "source"})

    assert set(slots._entries) == retained


@pytest.mark.parametrize(
    "selected",
    ["C:\\bare", (), ("one", "two"), (7,), ("\ud800",)],
)
def test_br_g_32_folder_picker_refuses_invalid_native_results(
    selected: object,
) -> None:
    commands, slots, _ = _commands(picker=lambda: selected)  # type: ignore[arg-type]

    with pytest.raises(PickerUnavailableError):
        _invoke(commands["pick_folder"], {"purpose": "source"})

    assert slots.stored == []


def test_br_g_32_folder_picker_exception_is_typed_without_storing_a_slot() -> None:
    private_detail = "C:\\private\\picker failure"

    def refuse():
        raise OSError(private_detail)

    commands, slots, _ = _commands(picker=refuse)

    with pytest.raises(PickerUnavailableError) as captured:
        _invoke(commands["pick_folder"], {"purpose": "source"})

    assert private_detail not in str(captured.value)
    assert slots.stored == []


def test_br_g_32_folder_picker_system_exit_cannot_cross_the_command_boundary() -> None:
    def refuse():
        raise SystemExit("private native termination detail")

    commands, slots, _ = _commands(picker=refuse)

    with pytest.raises(PickerUnavailableError) as captured:
        _invoke(commands["pick_folder"], {"purpose": "source"})

    assert "private" not in str(captured.value)
    assert slots.stored == []


@pytest.mark.parametrize(
    "stored",
    [
        ("not-a-slot", "display"),
        (SOURCE_ID, "\ud800"),
        (SOURCE_ID, 7),
    ],
)
def test_br_g_32_folder_picker_refuses_invalid_slot_authority_results(
    stored: object,
) -> None:
    class InvalidSlots(_Slots):
        def store(self, candidate, *, purpose: str, display=None):
            del candidate, purpose, display
            return stored

    slots = InvalidSlots()
    commands = production_command_specs(
        picker=lambda: (r"C:\private",),
        slots=slots,
        registry=object(),
        service=_Service(),
        cosmetics=_Cosmetics(),
        shell_ready=lambda _generation: None,
        readiness_echo=lambda _generation, _challenge: False,
    )

    with pytest.raises(RuntimeError, match="slot authority"):
        _invoke(commands["pick_folder"], {"purpose": "source"})


def test_br_g_32_start_plan_resolves_slots_and_delegates_once() -> None:
    commands, slots, service = _commands()
    payload = {
        "task_id": TASK_ID,
        "command_id": COMMAND_ID,
        "source_id": SOURCE_ID,
        "target_id": TARGET_ID,
        "options": _setup_options_payload(),
    }

    result = _invoke(commands["start_plan"], payload)

    assert result == TaskStartView(
        task_id=TASK_ID,
        request_id="4" * 32,
        session_id="5" * 32,
    )
    assert slots.resolved == [(SOURCE_ID, TARGET_ID)]
    assert service.replays == [
        (
            COMMAND_ID,
            (
                "start-plan",
                TASK_ID,
                SOURCE_ID,
                TARGET_ID,
                SETUP_OPTIONS_SIGNATURE,
            ),
        )
    ]
    assert service.calls == [
        (
            TASK_ID,
            LocationCandidate.literal(r"C:\private\source"),
            LocationCandidate.literal(r"D:\private\target"),
            SETUP_OPTIONS,
            COMMAND_ID,
            (
                "start-plan",
                TASK_ID,
                SOURCE_ID,
                TARGET_ID,
                SETUP_OPTIONS_SIGNATURE,
            ),
        )
    ]
    assert "private" not in repr(payload)


def test_br_g_32_real_task_commands_use_domain_blind_scalar_signatures() -> None:
    class Runtime:
        def __init__(self) -> None:
            self.artifacts: dict[str, object] = {}

        def prepare_setup_options(self, value):
            value.__post_init__()
            return value

        def admit_location_candidate(self, candidate):
            assert candidate.path is not None
            root = candidate.path
            mount = root[:3]
            binding = LocationBinding(
                VolumeId(root[0].lower(), "NTFS"),
                root[3:],
                mount,
                (mount,),
                False,
            )
            return LocationCandidateResult(
                candidate,
                LocationCandidateState.RESOLVED,
                binding,
                root,
                (mount,),
            )

        def admit_plan_locations(self, source, target):
            return source, target

        def create_plan_request(
            self,
            request_id,
            source_path,
            target_path,
            **values,
        ):
            request = SimpleNamespace(
                request_id=request_id,
                source_path=source_path,
                target_path=target_path,
                options=values["options"],
                source_binding=values["source_binding"],
                target_binding=values["target_binding"],
                verify_after_execute=values["verify_after_execute"],
            )
            self.artifacts[request_id] = SimpleNamespace(request=request)
            return request

        def get_plan(self, request_id):
            return self.artifacts[request_id]

        def resolve_reviewed_location(self, binding, *, selected_mount=None):
            mount = selected_mount or binding.selected_mount
            return VolumeResolution(
                VolumeResolutionState.RESOLVED,
                binding,
                mount + binding.volume_relative_path,
                mount,
                candidates=binding.expected_mounts,
            )

        def drop_execution_details(self, _run_id):
            pass

        def drop_inventory_details(self, _request_id):
            pass

        def close(self):
            pass

    class Dispatcher:
        def __init__(self) -> None:
            self.submissions: list[tuple[str, object]] = []

        def submit(self, kind, request, *, attach=None):
            self.submissions.append((kind, request))
            session_id = f"{700 + len(self.submissions):032x}"
            if attach is not None:
                attach(session_id, SimpleNamespace(close=lambda: None))
            return session_id

    class Observer:
        def adopt(self, _session_id, _sink, _stream):
            return lambda: None

        def release(self, _session_id):
            pass

        def close(self):
            pass

    runtime = Runtime()
    dispatcher = Dispatcher()
    service = make_service(
        runtime=runtime,
        dispatcher=dispatcher,
        observer=Observer(),
    )
    registry = TaskRegistry(service)
    slot_tokens = iter(f"{value:032x}" for value in range(1, 20))
    slots = FolderSlotTable(token=slot_tokens.__next__)
    commands = production_command_specs(
        picker=lambda: None,
        slots=slots,
        service=service,
        registry=registry,
        cosmetics=_Cosmetics(),
        shell_ready=lambda _generation: None,
        readiness_echo=lambda _generation, _challenge: False,
    )

    plan_shell = _invoke(
        commands["create_task"], {"command_id": "b1" * 16}
    )
    source_id, _ = slots.store(
        LocationCandidate.literal(r"C:\source"), purpose="source"
    )
    target_id, _ = slots.store(
        LocationCandidate.literal(r"D:\target"), purpose="target"
    )
    options = {
        "filters": ["a/*", "b/*"],
        "deletion_policy": "additive",
        "trash_on_update": False,
        "preservation": {
            "preserve_ads": False,
            "preserve_created": False,
            "preserve_acl": True,
        },
        "propagate_source_casing": True,
        "verify_after_execute": True,
    }
    plan_payload = {
        "task_id": plan_shell.task_id,
        "command_id": "b2" * 16,
        "source_id": source_id,
        "target_id": target_id,
        "options": options,
    }
    plan_signature = (
        "start-plan",
        plan_shell.task_id,
        source_id,
        target_id,
        (
            ("a/*", "b/*"),
            "additive",
            False,
            (False, False, True),
            True,
            True,
        ),
    )
    planned = _invoke(commands["start_plan"], plan_payload)
    assert _invoke(commands["start_plan"], plan_payload) == planned
    assert service._lifecycle.replay_start(
        "b2" * 16, "task-plan", plan_signature
    ).task_id == plan_shell.task_id
    with pytest.raises(CommandConflictError):
        _invoke(
            commands["start_plan"],
            {
                **plan_payload,
                "options": {**options, "verify_after_execute": False},
            },
        )

    inventory_shell = _invoke(
        commands["create_task"], {"command_id": "b3" * 16}
    )
    root_id, _ = slots.store(
        LocationCandidate.literal(r"E:\inventory"), purpose="inventory"
    )
    inventory_signature = (
        "start-inventory",
        inventory_shell.task_id,
        root_id,
    )
    inventoried = _invoke(
        commands["start_inventory"],
        {
            "task_id": inventory_shell.task_id,
            "command_id": "b4" * 16,
            "root_id": root_id,
        },
    )
    assert inventoried.task_id == inventory_shell.task_id
    assert service._lifecycle.replay_start(
        "b4" * 16, "task-inventory", inventory_signature
    ).task_id == inventory_shell.task_id
    other_root_id, _ = slots.store(
        LocationCandidate.literal(r"F:\other"), purpose="inventory"
    )
    for changed in (
        {"root_id": other_root_id},
        {"task_id": plan_shell.task_id},
    ):
        with pytest.raises(CommandConflictError):
            _invoke(
                commands["start_inventory"],
                {
                    "task_id": inventory_shell.task_id,
                    "command_id": "b4" * 16,
                    "root_id": root_id,
                    **changed,
                },
            )

    plan_again_signature = (
        "plan-again",
        plan_shell.task_id,
        None,
        None,
    )
    replanned = _invoke(
        commands["plan_again"],
        {
            "task_id": plan_shell.task_id,
            "command_id": "b5" * 16,
            "source_mount": None,
            "target_mount": None,
        },
    )
    assert replanned.task_id != plan_shell.task_id
    assert service._lifecycle.replay_start(
        "b5" * 16, "task-plan", plan_again_signature
    ).task_id == replanned.task_id
    assert [kind for kind, _request in dispatcher.submissions] == [
        "sync-plan",
        "inventory",
        "sync-plan",
    ]


@pytest.mark.parametrize(
    "payload",
    [
        {
            "task_id": TASK_ID,
            "source_id": SOURCE_ID,
            "target_id": TARGET_ID,
            "options": _setup_options_payload(),
        },
        {
            "task_id": TASK_ID,
            "command_id": COMMAND_ID,
            "source_id": SOURCE_ID,
            "target_id": TARGET_ID,
            "options": _setup_options_payload(),
            "revision": 0,
        },
    ],
)
def test_br_g_32_start_plan_requires_command_id_and_forbids_revision(
    payload: dict[str, object],
) -> None:
    commands, slots, registry = _commands()

    with pytest.raises(CommandPayloadError):
        _invoke(commands["start_plan"], payload)

    assert slots.resolved == []
    assert registry.replays == []
    assert registry.calls == []


@pytest.mark.parametrize("retirement", ["expiry", "eviction"])
def test_br_g_32_start_plan_replays_before_volatile_slots_are_resolved(
    retirement: str,
) -> None:
    class Clock:
        now = 0.0

        def __call__(self) -> float:
            return self.now

    class Service(_Service):
        def __init__(self) -> None:
            super().__init__()
            self.retained = None
            self.intent = None

        def replay_start(self, command_id, wire_intent):
            self.replays.append((command_id, wire_intent))
            if self.intent is not None and wire_intent != self.intent:
                raise TaskIntentConflictError("task command intent conflicts")
            return self.retained

        def start_setup_plan(
            self,
            task_id,
            source,
            target,
            options,
            *,
            command_id,
            wire_intent,
        ):
            self.calls.append((task_id, source, target, options, command_id))
            self.intent = wire_intent
            self.retained = TaskStartView(task_id, "8" * 32, "9" * 32)
            return self.retained

    clock = Clock()
    slot_tokens = iter(f"{value:032x}" for value in range(1, 200))
    slots = FolderSlotTable(clock=clock, token=lambda: next(slot_tokens))
    source_id, _ = slots.store(
        LocationCandidate.literal(r"C:\source"), purpose="source"
    )
    target_id, _ = slots.store(
        LocationCandidate.literal(r"D:\target"), purpose="target"
    )
    service = Service()
    commands = production_command_specs(
        picker=lambda: None,
        slots=slots,
        service=service,
        registry=service,
        cosmetics=_Cosmetics(),
        shell_ready=lambda _generation: None,
        readiness_echo=lambda _generation, _challenge: False,
    )
    payload = {
        "task_id": TASK_ID,
        "command_id": COMMAND_ID,
        "source_id": source_id,
        "target_id": target_id,
        "options": _setup_options_payload(),
    }

    lost_response = _invoke(commands["start_plan"], payload)
    if retirement == "expiry":
        clock.now = 1_801.0
    else:
        for value in range(128):  # the slot table's capacity
            purpose = "source" if value % 2 == 0 else "target"
            slots.store(
                LocationCandidate.literal(f"C:\\replacement-{value}"),
                purpose=purpose,
            )
    with pytest.raises(SlotUnavailableError):
        slots.resolve_pair(source_id, target_id)

    replay = _invoke(commands["start_plan"], payload)

    assert replay == lost_response
    assert service.calls == [
        (
            TASK_ID,
            LocationCandidate.literal(r"C:\source"),
            LocationCandidate.literal(r"D:\target"),
            SETUP_OPTIONS,
            COMMAND_ID,
        )
    ]
    with pytest.raises(CommandConflictError):
        _invoke(
            commands["start_plan"],
            {**payload, "options": {**_setup_options_payload(), "filters": ["x"]}},
        )


def test_snapshot_read_delegates_exact_identity_and_revision() -> None:
    commands, slots, registry = _commands()
    result = _invoke(commands["read_task_snapshot"],
        {"task_id": TASK_ID, "session_id": SESSION_ID, "after_revision": 0})
    assert result == _task_snapshot()
    assert registry.calls == [("snapshot", TASK_ID, SESSION_ID, 0)]
    assert slots.resolved == []


def test_task_close_delegates_exact_authority_and_echoes_identity() -> None:
    commands, slots, registry = _commands()

    result = _invoke(commands["close_task"],
        {"task_id": TASK_ID, "session_id": SESSION_ID}
    )

    assert result == TaskCloseRequestView(TASK_ID, SESSION_ID, "closed")
    assert registry.calls == [("close", TASK_ID, SESSION_ID)]
    assert slots.resolved == []


def test_task_shell_create_list_and_close_use_no_domain_identity() -> None:
    commands, slots, registry = _commands()

    created = _invoke(commands["create_task"], {"command_id": COMMAND_ID})
    listed = _invoke(commands["list_tasks"], {})
    closed = _invoke(
        commands["close_task"],
        {"task_id": TASK_ID, "session_id": None},
    )

    assert created == TaskShellView(TASK_ID)
    assert listed == TaskListView(())
    assert closed == TaskCloseRequestView(TASK_ID, None, "closed")
    assert registry.calls == [
        ("create", COMMAND_ID),
        ("list",),
        ("close", TASK_ID, None),
    ]
    assert registry.replays == []
    assert slots.resolved == []


def test_terminal_session_release_delegates_and_echoes_exact_identity() -> None:
    commands, slots, registry = _commands()

    result = _invoke(commands["release_terminal_session"],
        {"task_id": TASK_ID, "session_id": SESSION_ID, "terminal_revision": 1}
    )

    assert result == TaskSessionReleaseView(TASK_ID, SESSION_ID)
    assert registry.calls == [("release", TASK_ID, SESSION_ID, 1)]
    assert slots.resolved == []


@pytest.mark.parametrize(
    "result",
    [
        object(),
        TaskSessionReleaseView("task-" + "9" * 32, SESSION_ID),
        TaskSessionReleaseView(TASK_ID, "9" * 32),
    ],
)
def test_terminal_session_release_refuses_mismatched_registry_result(
    result: object,
) -> None:
    class InvalidRegistry(_Service):
        def release_terminal_session(self, *args: object) -> object:
            del args
            return result

    commands = production_command_specs(
        picker=lambda: None,
        slots=_Slots(),
        service=object(),
        registry=InvalidRegistry(),
        cosmetics=_Cosmetics(),
        shell_ready=lambda _generation: None,
        readiness_echo=lambda _generation, _challenge: False,
    )

    with pytest.raises(RuntimeError, match="invalid release data"):
        _invoke(commands["release_terminal_session"],
            {"task_id": TASK_ID, "session_id": SESSION_ID, "terminal_revision": 1}
        )


@pytest.mark.parametrize(
    "result",
    [
        object(),
        TaskCloseRequestView("task-" + "9" * 32, SESSION_ID, "closed"),
        TaskCloseRequestView(TASK_ID, "9" * 32, "closed"),
    ],
)
def test_task_close_refuses_invalid_or_mismatched_registry_result(
    result: object,
) -> None:
    class InvalidRegistry(_Service):
        def request_task_close(self, *args: object) -> object:
            del args
            return result

    commands = production_command_specs(
        picker=lambda: None,
        slots=_Slots(),
        service=object(),
        registry=InvalidRegistry(),
        cosmetics=_Cosmetics(),
        shell_ready=lambda _generation: None,
        readiness_echo=lambda _generation, _challenge: False,
    )

    with pytest.raises(RuntimeError, match="invalid close data"):
        _invoke(commands["close_task"],
            {"task_id": TASK_ID, "session_id": SESSION_ID}
        )


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {
            "task_id": TASK_ID,
            "session_id": SESSION_ID,
            "after_revision": None,
            "cursor": 1,
        },
        {
            "task_id": SESSION_ID,
            "session_id": SESSION_ID,
            "after_revision": None,
        },
        {
            "task_id": TASK_ID,
            "session_id": "task-" + "5" * 32,
            "after_revision": None,
        },
        *[
            {
                "task_id": TASK_ID,
                "session_id": SESSION_ID,
                "after_revision": value,
            }
            for value in (False, 2**53, -1, 1.5, "1")
        ],
    ],
)
def test_br_g_33_read_task_snapshot_refuses_nonexact_payloads(payload: object) -> None:
    commands, _slots, registry = _commands()

    with pytest.raises(CommandPayloadError):
        _invoke(commands["read_task_snapshot"], payload)

    assert registry.calls == []


@pytest.mark.parametrize(
    "result",
    [
        object(),
        _task_snapshot("task-" + "9" * 32),
        _task_snapshot(session_id="9" * 32),
        dict(_task_snapshot(), wire_version=5),
        dict(_task_snapshot(), wire_version=6),
        dict(_task_snapshot(), wire_version=7),
        dict(_task_snapshot(), revision=True),
        dict(_task_snapshot(), revision=2**53),
    ],
)
def test_br_g_33_read_task_snapshot_refuses_invalid_or_mismatched_registry_result(
    result: object,
) -> None:
    class InvalidRegistry(_Service):
        def read_task_snapshot(self, *args: object, **kwargs: object) -> object:
            del args, kwargs
            return result

    commands = production_command_specs(
        picker=lambda: None,
        slots=_Slots(),
        service=object(),
        registry=InvalidRegistry(),
        cosmetics=_Cosmetics(),
        shell_ready=lambda _generation: None,
        readiness_echo=lambda _generation, _challenge: False,
    )

    with pytest.raises(RuntimeError, match="invalid snapshot data"):
        _invoke(commands["read_task_snapshot"],
            {
                "task_id": TASK_ID,
                "session_id": SESSION_ID,
                "after_revision": None,
            }
        )


@pytest.mark.parametrize(
    ("service_error", "adapter_error"),
    [
        (CommandIdConflictError("private conflict"), CommandConflictError),
        (TaskIntentConflictError("private task conflict"), CommandConflictError),
        (SyncPathInputError("C:\\private\\bad root"), PlanningRefusedError),
    ],
)
def test_br_g_32_start_plan_maps_only_typed_service_refusals(
    service_error: Exception,
    adapter_error: type[Exception],
) -> None:
    class RefusingService(_Service):
        def start_setup_plan(self, *args: object, **kwargs: object) -> PlanSession:
            del args, kwargs
            raise service_error

    commands = production_command_specs(
        picker=lambda: None,
        slots=_Slots(),
        service=object(),
        registry=RefusingService(),
        cosmetics=_Cosmetics(),
        shell_ready=lambda _generation: None,
        readiness_echo=lambda _generation, _challenge: False,
    )

    with pytest.raises(adapter_error) as captured:
        _invoke(commands["start_plan"],
            {
                "task_id": TASK_ID,
                "command_id": COMMAND_ID,
                "source_id": SOURCE_ID,
                "target_id": TARGET_ID,
                "options": _setup_options_payload(),
            }
        )

    assert "private" not in str(captured.value)


def test_br_g_32_start_plan_does_not_reclassify_incidental_value_error() -> None:
    class BrokenService(_Service):
        def start_setup_plan(self, *args: object, **kwargs: object) -> PlanSession:
            del args, kwargs
            raise ValueError("incidental implementation defect")

    commands = production_command_specs(
        picker=lambda: None,
        slots=_Slots(),
        service=object(),
        registry=BrokenService(),
        cosmetics=_Cosmetics(),
        shell_ready=lambda _generation: None,
        readiness_echo=lambda _generation, _challenge: False,
    )

    with pytest.raises(ValueError, match="incidental implementation defect"):
        _invoke(commands["start_plan"],
            {
                "task_id": TASK_ID,
                "command_id": COMMAND_ID,
                "source_id": SOURCE_ID,
                "target_id": TARGET_ID,
                "options": _setup_options_payload(),
            }
        )


@pytest.mark.parametrize(
    "result",
    [
        ExecutionSession(run_id="6" * 32, session_id="7" * 32),
        PlanSession(request_id="4" * 32, session_id="5" * 32),
        SimpleNamespace(
            task_id=TASK_ID,
            request_id="4" * 32,
            session_id="5" * 32,
        ),
    ],
)
def test_br_g_32_start_plan_refuses_invalid_service_result_schema(
    result: object,
) -> None:
    class InvalidService(_Service):
        def start_setup_plan(self, *args: object, **kwargs: object):
            del args, kwargs
            return result

    commands = production_command_specs(
        picker=lambda: None,
        slots=_Slots(),
        service=object(),
        registry=InvalidService(),
        cosmetics=_Cosmetics(),
        shell_ready=lambda _generation: None,
        readiness_echo=lambda _generation, _challenge: False,
    )

    with pytest.raises(RuntimeError, match="invalid data"):
        _invoke(commands["start_plan"],
                {
                    "task_id": TASK_ID,
                    "command_id": COMMAND_ID,
                    "source_id": SOURCE_ID,
                    "target_id": TARGET_ID,
                    "options": _setup_options_payload(),
            }
        )


@pytest.mark.parametrize(
    ("command", "payload"),
    [
        ("pick_folder", {}),
        ("pick_folder", {"purpose": "source", "path": r"C:\forged"}),
        ("pick_folder", {"purpose": "other"}),
        ("read_volumes", {}),
        ("read_volumes", {"refresh": 1}),
        ("read_volumes", {"refresh": True, "root": "N:\\"}),
        ("start_plan", {}),
        (
            "start_plan",
            {
                "command_id": COMMAND_ID.upper(),
                "source_id": SOURCE_ID,
                "target_id": TARGET_ID,
                "deletion_policy": None,
            },
        ),
        ("close_task", {}),
        ("release_terminal_session", {}),
        (
            "release_terminal_session",
            {"task_id": TASK_ID, "session_id": SESSION_ID, "extra": True},
        ),
        (
            "release_terminal_session",
            {"task_id": SESSION_ID, "session_id": SESSION_ID},
        ),
        (
            "release_terminal_session",
            {"task_id": TASK_ID, "session_id": TASK_ID},
        ),
        (
            "close_task",
            {"task_id": TASK_ID, "session_id": SESSION_ID, "extra": True},
        ),
        (
            "close_task",
            {"task_id": SESSION_ID, "session_id": SESSION_ID},
        ),
        (
            "close_task",
            {"task_id": TASK_ID, "session_id": TASK_ID},
        ),
        (
            "start_plan",
            {
                "command_id": COMMAND_ID,
                "source_id": r"C:\forged",
                "target_id": TARGET_ID,
                "deletion_policy": None,
            },
        ),
        (
            "start_plan",
            {
                "command_id": COMMAND_ID,
                "source_id": SOURCE_ID,
                "target_id": TARGET_ID,
                "deletion_policy": "mirror",
            },
        ),
        (
            "start_plan",
            {
                "command_id": COMMAND_ID,
                "source_id": SOURCE_ID,
                "target_id": TARGET_ID,
                "deletion_policy": "trash",
                "revision": 0,
            },
        ),
    ],
)
def test_br_g_32_payload_validators_reject_unknown_fields_and_authority(
    command: str,
    payload: object,
) -> None:
    commands, slots, service = _commands()

    with pytest.raises(CommandPayloadError):
        _invoke(commands[command], payload)

    assert slots.stored == []
    assert slots.resolved == []
    assert service.calls == []


class _State(StrEnum):
    READY = "ready"


@dataclass(frozen=True, slots=True)
class _NestedEnumAnnotation:
    states: list[_State | None]


@dataclass(frozen=True, slots=True)
class _UnapprovedLookalike:
    label: str


def _annotation_enum_types(annotation: object) -> set[type[Enum]]:
    if isinstance(annotation, type) and issubclass(annotation, Enum):
        return {annotation}

    enum_types: set[type[Enum]] = set()
    for argument in get_args(annotation):
        enum_types.update(_annotation_enum_types(argument))
    return enum_types


def _value_enum_types(value: object) -> set[type[Enum]]:
    if isinstance(value, Enum):
        return {type(value)}
    if is_dataclass(value) and not isinstance(value, type):
        enum_types: set[type[Enum]] = set()
        for field in fields(value):
            enum_types.update(_value_enum_types(getattr(value, field.name)))
        return enum_types
    if isinstance(value, Mapping):
        enum_types = set()
        for key, item in value.items():
            enum_types.update(_value_enum_types(key))
            enum_types.update(_value_enum_types(item))
        return enum_types
    if isinstance(value, (list, tuple)):
        enum_types = set()
        for item in value:
            enum_types.update(_value_enum_types(item))
        return enum_types
    return set()


def test_br_g_32_public_view_codec_manifest_is_recursive_and_json_native() -> None:
    view = MappingProxyType(
        {
            "admission": ExecutionAdmissionView(
                disposition="accepted",
                revision=3,
                state="running",
                session=ExecutionSession(run_id="6" * 32, session_id="7" * 32),
            ),
            "sessions": (PlanSession("8" * 32, "9" * 32),),
            "at": datetime(2026, 8, 12, 9, 30, tzinfo=timezone.utc),
        }
    )

    encoded = dispatch_result(view)["result"]
    assert encoded == {
        "admission": {
            "disposition": "accepted",
            "revision": 3,
            "state": "running",
            "session": {"run_id": "6" * 32, "session_id": "7" * 32},
            "refusal": None,
        },
        "sessions": [
            {
                "request_id": "8" * 32,
                "session_id": "9" * 32,
            }
        ],
        "at": "2026-08-12T09:30:00+00:00",
    }
    assert json.loads(json.dumps(encoded, ensure_ascii=False)) == encoded


def test_br_g_32_public_view_codec_manifest_tracks_service_exports() -> None:
    exported_dataclasses = {
        getattr(service_module, name)
        for name in service_module.__all__
        if isinstance(getattr(service_module, name), type)
        and is_dataclass(getattr(service_module, name))
    }

    assert SERVICE_PUBLIC_VIEW_DATACLASSES == exported_dataclasses
    assert SERVICE_PUBLIC_VIEW_DATACLASSES <= PUBLIC_VIEW_DATACLASSES


def test_br_g_32_public_view_witness_table_keys_are_exact_and_manual() -> None:
    witnesses = iter_public_view_witnesses()

    assert set(PUBLIC_VIEW_WITNESSES) == PUBLIC_VIEW_DATACLASSES
    assert len({witness.label for witness in witnesses}) == len(witnesses)
    for approved_type, typed_witnesses in PUBLIC_VIEW_WITNESSES.items():
        assert typed_witnesses
        assert all(type(witness.value) is approved_type for witness in typed_witnesses)
        for witness in typed_witnesses:
            encoded = json.dumps(
                witness.expected,
                ensure_ascii=False,
                allow_nan=False,
            )
            assert json.loads(encoded) == witness.expected


def test_history_event_witnesses_are_supported_reliable_row_contracts() -> None:
    events = tuple(
        witness.value for witness in PUBLIC_VIEW_WITNESSES[HistoryEventView]
    )
    page = PUBLIC_VIEW_WITNESSES[HistoryEventPageView][0].value

    assert {event.schema_version for event in events} == {5}
    assert page.events == events
    assert tuple(event.sequence for event in page.events) == (9, 10)
    assert len({event.sequence for event in page.events}) == len(page.events)
    assert page.next_after_seq == page.events[-1].sequence
    assert page.next_after_seq <= page.through_seq
    assert not page.has_more
    for event in events:
        assert event.body_type in {
            "StateChanged",
            "PhaseChanged",
            "ItemOutcome",
            "IntegrityOutcome",
            "Gap",
        }
        assert len(event.payload_hash) == 64
        assert len(event.receipt_hash) == 64
        assert set(event.payload_hash + event.receipt_hash) <= set(
            "0123456789abcdef"
        )
        if event.body is None:
            assert event.disposition == "rejected"
            assert event.duplicate_of_seq is None
            assert event.rejection_reason == "event-too-large"
            continue
        decoded = envelope_from_dict(
            {
                "session_id": event.session_id,
                "seq": event.sequence,
                "at": event.at,
                "schema_version": event.schema_version,
                "body_type": event.body_type,
                    "body": dict(event.body),
            }
        )
        assert delivery_class(decoded.body) is DeliveryClass.RELIABLE
        assert event.disposition in {"recorded", "duplicate"}
        assert event.rejection_reason is None
        if event.disposition == "recorded":
            assert event.duplicate_of_seq is None
        else:
            assert event.duplicate_of_seq is not None
            assert 0 < event.duplicate_of_seq < event.sequence


def test_br_g_32_public_view_enum_manifest_matches_resolved_annotations() -> None:
    annotated_enum_types: set[type[Enum]] = set()
    for view_type in PUBLIC_VIEW_DATACLASSES:
        for annotation in get_type_hints(view_type).values():
            annotated_enum_types.update(_annotation_enum_types(annotation))

    assert not annotated_enum_types


def test_br_g_32_public_view_enum_annotation_walker_is_recursive() -> None:
    annotation = get_type_hints(_NestedEnumAnnotation)["states"]

    assert _annotation_enum_types(annotation) == {_State}


def test_br_g_32_public_view_enum_manifest_matches_manual_witnesses() -> None:
    witnessed_enum_types: set[type[Enum]] = set()
    for witness in iter_public_view_witnesses():
        witnessed_enum_types.update(_value_enum_types(witness.value))

    assert not witnessed_enum_types


def test_reopened_summary_has_a_prior_identity_and_no_live_or_review_state():
    label = TaskSetupLocationView("a" * 260 + "📂" * 260).rail_label
    assert label == "a" * 255 + "…" + "📂" * 256
    row = TaskSummaryView(TASK_ID, None, None, False, PLAN_KIND, prior_session_id=SESSION_ID,
                          restore_state="ready", folder_labels=(label, "right"))
    for invalid in ((), ("a",), ("", "b"), (label + "a", "b")):
        with pytest.raises(ValueError):
            replace(row, folder_labels=invalid)
    for field, value in (
        ("session_id", SESSION_ID), ("request_id", "9" * 32), ("session_released", True),
        ("task_kind", None), ("restore_state", "lost"), ("prior_session_id", None),
        ("session_state", "completed"), ("scan_unread", True), ("mismatch_cleared", False),
    ):
        with pytest.raises(RuntimeError if field == "prior_session_id" else ValueError):
            replace(row, **{field: value})


@pytest.mark.parametrize("kind", ["storage", "comparison"])
def test_reopened_browse_summary_has_no_session_or_unknown_outcome(kind):
    row = TaskSummaryView(TASK_ID, None, None, False, kind, prior_session_id=SESSION_ID, restore_state="ready",
                          folder_labels=("folder",) if kind == "storage" else ("a", "b"))
    replace(row, restore_state="close-only")
    for state in ("interrupted", "unknown", "opening", "check"):
        with pytest.raises(ValueError):
            replace(row, restore_state=state)
    with pytest.raises(ValueError):
        replace(row, session_kind=kind)


def test_task_summary_accepts_complete_task_and_session_kind_domains() -> None:
    for session_kind, original in (
        (PLAN_KIND, None),
        (INVENTORY_KIND, "9" * 32),
        (EXECUTION_KIND, SESSION_ID),
        (BASELINE_KIND, "9" * 32),
        (VERIFY_KIND, "9" * 32),
        (REBASELINE_KIND, "9" * 32),
    ):
        TaskSummaryView(
            TASK_ID,
            SESSION_ID,
            "active",
            False,
            PLAN_KIND,
            "6" * 32,
            "7" * 32,
            session_kind,
            original,
        )
    TaskSummaryView(
        TASK_ID,
        SESSION_ID,
        "active",
        False,
        INVENTORY_KIND,
        "6" * 32,
        None,
        INVENTORY_KIND,
    )
    with pytest.raises(ValueError, match="task summary kind"):
        TaskSummaryView(
            TASK_ID,
            SESSION_ID,
            "active",
            False,
            "invented",
            "6" * 32,
            None,
            INVENTORY_KIND,
        )
    with pytest.raises(ValueError, match="session kind"):
        TaskSummaryView(
            TASK_ID,
            SESSION_ID,
            "active",
            False,
            PLAN_KIND,
            "6" * 32,
            "7" * 32,
            "invented",
        )


@pytest.mark.parametrize("fact,state", [("scan_unread", "scan state"), ("check_unanswered", "check state")])
def test_a_task_view_refuses_a_scan_or_check_state_that_is_not_one(fact, state) -> None:
    TaskSummaryView(TASK_ID, None, None, False, INVENTORY_KIND, "6" * 32, **{fact: True})
    with pytest.raises(ValueError, match=state):
        TaskSummaryView(TASK_ID, None, None, False, **{fact: True})
    with pytest.raises(TypeError, match=state):
        TaskSummaryView(TASK_ID, None, None, False, INVENTORY_KIND, "6" * 32, **{fact: 1})
    with pytest.raises(TypeError, match=state):
        TaskSessionReleaseView(TASK_ID, SESSION_ID, **{fact: 1})


def test_a_task_view_refuses_a_mismatch_state_that_is_not_one() -> None:
    for cleared in (None, False, True):
        TaskSummaryView(TASK_ID, None, None, False, PLAN_KIND, "6" * 32, "7" * 32, mismatch_cleared=cleared)
    for kind in ((), (INVENTORY_KIND, "6" * 32)):
        with pytest.raises(ValueError, match="mismatch state"):
            TaskSummaryView(TASK_ID, None, None, False, *kind, mismatch_cleared=False)
    with pytest.raises(TypeError, match="mismatch state"):
        TaskSummaryView(TASK_ID, None, None, False, PLAN_KIND, "6" * 32, "7" * 32, mismatch_cleared=1)
    with pytest.raises(TypeError, match="mismatch state"):
        TaskSessionReleaseView(TASK_ID, SESSION_ID, mismatch_cleared=1)


@pytest.mark.parametrize("task_kind,session_kind,original", [
    (PLAN_KIND, PLAN_KIND, SESSION_ID),
    (PLAN_KIND, EXECUTION_KIND, None),
    (PLAN_KIND, EXECUTION_KIND, "9" * 32),
    (PLAN_KIND, VERIFY_KIND, None),
    (PLAN_KIND, VERIFY_KIND, SESSION_ID),
    (INVENTORY_KIND, VERIFY_KIND, "9" * 32),
    (INVENTORY_KIND, EXECUTION_KIND, None),
])
def test_task_summary_rejects_mismatched_execution_identity(task_kind, session_kind, original):
    with pytest.raises(ValueError, match="execution identity"):
        TaskSummaryView(
            TASK_ID, SESSION_ID, "completed", True, task_kind, "6" * 32,
            "7" * 32 if task_kind == PLAN_KIND else None, session_kind, original,
        )


def test_br_g_33_codec_approves_only_exact_adapter_task_views() -> None:
    assert ADAPTER_PUBLIC_VIEW_DATACLASSES == {
        TaskStartView,
        TaskShellView,
        TaskPredecessorView,
        TaskSummaryView,
        TaskListView,
        BulkTaskCloseItemView,
        BulkTaskCloseView,
        TaskCloseRequestView,
        TaskCloseView,
        TaskSessionReleaseView,
    }
    assert dispatch_result(_task_snapshot())["result"] == _task_snapshot()


@pytest.mark.parametrize(
    "value",
    [
        Path(r"C:\must-not-cross"),
        b"bytes",
        {1: "non-string key"},
        float("inf"),
        "\ud800",
        datetime(2026, 8, 12, 9, 30),
        _State.READY,
        _UnapprovedLookalike("same fields are not enough"),
    ],
)
def test_br_g_32_public_view_codec_refuses_non_wire_values(value: object) -> None:
    assert dispatch_result(value)["error"]["code"] == "internal_error"


def test_br_g_32_public_view_codec_refuses_recursive_containers() -> None:
    recursive: list[object] = []
    recursive.append(recursive)

    assert dispatch_result(recursive)["error"]["code"] == "internal_error"


def _valid_task_record() -> SessionRecordView:
    return SessionRecordView(
        SESSION_ID, PLAN_KIND, "completed", False,
        "2026-08-12T10:00:00+00:00", None, "2026-08-12T10:00:00+00:00",
        operation_result_view(OperationResult(SessionState.COMPLETED)),
    )


def _invalid_task_update_views():
    event = SessionEventView(
        SESSION_ID, 1, "2026-08-12T10:00:00+00:00", 5,
        "StateChanged", {"state": "running"},
    )
    record = _valid_task_record()
    return [
        replace(event, sequence=True),
        replace(event, sequence=0),
        replace(event, session_id="1" * 32),
        replace(record, result=None),
        replace(record, state="pending", ended_at=None, result=None),
        replace(record, session_id="1" * 32),
        replace(record, state="failed"),
        replace(record, result=replace(record.result, bytes_done=0)),
        object(),
    ]


@pytest.mark.parametrize("update", _invalid_task_update_views())
def test_invalid_observations_are_refused_before_reduction(update) -> None:
    from namisync.interfaces.task_port import _validate_task_observation

    with pytest.raises((TypeError, ValueError)):
        _validate_task_observation(update, expected_session_id=SESSION_ID)


@pytest.mark.parametrize("changes", [
    {"headline": "invented"}, {"filesystem": "running"},
    {"integrity": "invented"}, {"recording": "degraded"}, {"audit": "invented"},
    {"disposition": "invented"}, {"canceled": 0}, {"bytes_done": 0},
    {"bytes_total": "01"}, {"bytes_done": "1", "bytes_total": "0"},
    {"error": "\ud800"}, {"error": "x" * 1025},
    {"phases": []}, {"phases": (object(),)},
    {"phases": (PhaseResultView("execute", "completed", 0, 0, 0, "0", None),)},
    {"phases": (PhaseResultView("execute", "completed", 0, 0, "0", "0", None),) * 2},
    {"recording_degraded_items": True},
    {"recording_issues": []}, {"recording_issues": (object(),)},
    {"recording_issues": (RecordingIssueView("invented", None),)},
    {"omitted_detail_count": -1}, {"presentation_omitted_detail_count": True},
    {"review_refusal": object()},
    {"review_refusal": ReviewFactLimitView(
        "review-row-limit", "plan", "review", "rows", 1, None,
    )},
    {"canceled": True},
])
def test_result_view_serializer_rejects_malformed_typed_facts(changes) -> None:
    result = replace(_valid_task_record().result, **changes)
    assert dispatch_result(result)["error"]["code"] == "internal_error"


@pytest.mark.parametrize("changes", [
    {"session_id": "bad"}, {"kind": ""}, {"state": "invented"},
    {"supports_pause": 0}, {"created_at": "2026-08-12T10:00:00Z"},
    {"started_at": "bad"}, {"ended_at": None}, {"result": object()},
    {"state": "failed"},
])
def test_generic_record_serializer_rejects_malformed_facts(changes) -> None:
    assert dispatch_result(replace(_valid_task_record(), **changes))["error"]["code"] == "internal_error"


def test_generic_record_serializer_preserves_result_free_snapshots() -> None:
    record = replace(_valid_task_record(), result=None)
    assert dispatch_result(record)["result"]["result"] is None
    pending = replace(record, state="pending", ended_at=None)
    assert dispatch_result(pending)["result"]["state"] == "pending"


def test_ordinary_integrity_commands_bound_complete_intent_before_registry():
    commands, _, authority = _commands()
    payload = {"task_id": TASK_ID, "request_id": "8" * 32, "command_id": COMMAND_ID,
               "expected_revision": 4, "mode": "rebaseline", "accept_current_evidence": True, "scope": "selected"}
    result = _invoke(commands["start_inventory_integrity"], payload)
    assert result.request_id == "6" * 32
    assert authority.calls[-1][3]["wire_intent"] == (
        "inventory-integrity", TASK_ID, "8" * 32, 4, "rebaseline", True, "selected")
    for patch in ({"scope": "copied"}, {"scope": []}, {"scope": "all"}, {"mode": "manual-verify"}, {"mode": []}, {"accept_current_evidence": 1},
                  {"accept_current_evidence": False}, {"expected_revision": True},
                  {"expected_revision": 2**53}, {"request_id": "x" * 33}, {"selected_paths": []}):
        with pytest.raises(CommandPayloadError):
            _invoke(commands["start_inventory_integrity"], {**payload, **patch})
    assert len(authority.calls) == 1
    copied = {**payload, "mode": "verify", "accept_current_evidence": False, "scope": "copied"}
    _invoke(commands["start_inventory_integrity"], copied)
    assert authority.calls[-1][3]["scope"] == "copied"
    assert authority.calls[-1][3]["wire_intent"][-1] == "copied"
    with pytest.raises(CommandPayloadError):
        _invoke(commands["start_inventory_integrity"], {key: value for key, value in copied.items() if key != "scope"})
    for action in ("pause", "resume", "cancel"):
        result = _invoke(commands["control_integrity"], {"task_id": TASK_ID, "session_id": "7" * 32, "action": action})
        assert result.session_id == "7" * 32
