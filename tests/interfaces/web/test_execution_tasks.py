from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
import json
from pathlib import Path
from threading import Event, Thread, current_thread
from types import SimpleNamespace

import pytest

from namisync.core.events import Gap, ItemOutcome
from namisync.core.evidence import ContentEvidence, Outcome, Provenance, RecordingStatus
from namisync.core.execution import ItemRecordingReason
from namisync.core.integrity import IntegrityOutcome, IntegrityResult, RecordDisposition
from namisync.core.planning import OperationKind
from namisync.core.preflight import Refusal, RefusalCode, Verdict
from namisync.core.recovery import RecoveryRefused, RecoveryUncertain
from namisync.core.session import Disposition, OperationResult, SessionState
from namisync.interfaces.service import NamiSyncService
from namisync.interfaces.task_lifecycle import TASK_EFFECT_CAPACITY, TaskLifecycle
from namisync.interfaces.web.bridge import BRIDGE_SCHEMA_VERSION
from namisync.interfaces.web import drain as drain_module
from namisync.interfaces.web.drain import ObservationConflictError, TaskRegistry
from namisync.interfaces.task_port import (
    TaskIntentConflictError,
    TaskCloseView,
    TaskSessionReleaseView,
    TaskStartView,
    TaskTerminalDelivery,
    TaskSlotReservedError,
    TaskUnavailableError,
)
from namisync.workflows import (
    EXECUTION_KIND,
    ExecutionEvidenceResult,
    LocationCandidate,
    ExecutionEvidenceState,
    ExecutionEvidenceWindow,
    PlanProjection,
    PlanProjectionNode,
    PlanSortColumn,
    RetainedExecutionItemWindow,
    RetainedExecutionSummary,
    RetainedIntegrityItemWindow,
    SortDirection,
)
from namisync.workflows.views import SessionRecordView, operation_result_view
from tests.interfaces.web._drain_fixtures import (
    _Service,
    _wait_terminal_snapshot,
    _release_terminal,
    _event,
    _execution_event,
    _make_registry,
    _open_saved_tasks,
    _publish_terminal,
    _plan_selection_summary,
    _record,
    _registry,
    _start,
    _start_wire_intent,
    _wait_terminal,
)


class _ExecutionOverlayService(_Service):
    operation_id = "9" * 32
    run_id = "d" * 32

    def __init__(self) -> None:
        super().__init__()
        self.execution_sink = None
        self.execution_reads: list[tuple[str, tuple[str, ...]]] = []
        self.operation_item = ItemOutcome(
            self.operation_id,
            OperationKind.COPY,
            "copy.txt",
            Outcome.SUCCEEDED,
            detail={"message": "copied"},
        )
        self.integrity_item = IntegrityOutcome(
            self.operation_id,
            None,
            None,
            "copy.txt",
            IntegrityResult.VERIFIED,
            read_strategy=None,
            recording=RecordingStatus.OK,
            record_disposition=RecordDisposition.NOOP,
            phase="verify",
        )

    def get_plan_projection(self, request_id):
        self.projection_calls += 1
        root = PlanProjectionNode(
            "node-" + "1" * 32, "Plan", "", 0, 0, None, 2, True,
            "folder", None, None, None, None, "selected", 1, 1, 1,
            None, None, 0, "none",
        )
        operation = PlanProjectionNode(
            "node-" + "2" * 32, "copy.txt", "copy.txt", 1, 1, 0, 2,
            True, "operation", self.operation_id, "copy", None, None,
            "selected", 1, 1, 1, 4, None, 0, "none",
            presentation_kind="copy",
        )
        projection = PlanProjection(
            request_id,
            (root, operation),
            {root.node_id: 0, operation.node_id: 1},
            {self.operation_id: operation.node_id},
            frozenset({self.operation_id}),
        )
        return projection, _plan_selection_summary(required_bytes="4"), "source", "target"

    def get_plan_selection_membership(self, request_id, expected_revision):
        return frozenset({self.operation_id})

    def start_task_execution(self, task_id, request_id, **kwargs):
        self.execution_sink = kwargs["delivery_factory"](task_id)
        session_id = "b" * 32
        self.execution_sink(replace(_event(1), session_id=session_id))
        self.committed_plans.add(request_id)
        return TaskStartView(task_id, "c" * 32, session_id)

    def read_task_execution_summary(self, task_id):
        return RetainedExecutionSummary(
            task_id,
            self.run_id,
            operation_result_view(OperationResult(
                SessionState.COMPLETED,
                items=(self.operation_item, self.integrity_item),
                bytes_done=4,
                bytes_total=4,
            )),
            0,
            0,
            "target/.synctrash/" + self.run_id,
            has_successful_copied_files=True,
        )

    def read_task_execution_items(self, task_id, operation_ids):
        self.execution_reads.append(("operation", operation_ids))
        items = (self.operation_item,) if self.operation_id in operation_ids else ()
        return RetainedExecutionItemWindow(task_id, self.run_id, items)

    def read_task_integrity_items(self, task_id, operation_ids):
        self.execution_reads.append(("integrity", operation_ids))
        items = (self.integrity_item,) if self.operation_id in operation_ids else ()
        return RetainedIntegrityItemWindow(task_id, self.run_id, items)

    def read_task_execution_evidence(self, task_id, operation_ids):
        self.execution_reads.append(("evidence", operation_ids))
        results = ()
        if self.operation_id in operation_ids:
            results = (ExecutionEvidenceResult(
                self.operation_id,
                ExecutionEvidenceState.RECORDED_COPY,
                ContentEvidence(
                    "xxh3_128",
                    b"\x01" * 16,
                    4,
                    Provenance.COPY_ATTESTED,
                    datetime(2026, 1, 1, tzinfo=timezone.utc),
                ),
            ),)
        return ExecutionEvidenceWindow(self.run_id, results)


def _start_execution_overlay(
    service: _ExecutionOverlayService | None = None,
) -> tuple[TaskRegistry, _ExecutionOverlayService, TaskStartView, TaskStartView]:
    service = service or _ExecutionOverlayService()
    registry, _ = _registry(service)
    planned = _start(registry)
    _publish_terminal(registry, planned)
    _release_terminal(registry, planned.task_id, planned.session_id)
    registry.open_plan_view(planned.task_id)
    execution = registry.start_execution(
        planned.task_id,
        request_id=planned.request_id,
        expected_revision=0,
        destructive_acknowledged=False,
        command_id="5" * 32,
        wire_intent=(planned.task_id, planned.request_id, 0, False),
    )
    return registry, service, planned, execution


@pytest.mark.parametrize("refusal_origin", ["preflight", "commitment", "review-preflight"])
def test_m1_7_fast_refused_execution_reaches_task_drain_and_release(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    refusal_origin: str,
) -> None:
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    target.mkdir()
    (source / "copy.txt").write_text("copy", encoding="utf-8")
    service = NamiSyncService(tmp_path / "ledger.db", tmp_path / "history.db")
    registry = _make_registry(service, snapshot_wait=0.2)

    def refuse_execution(_review, world, **_kwargs):
        return Verdict(False, (
            Refusal(RefusalCode.INSUFFICIENT_SPACE, detail="private detail"),
            Refusal(RefusalCode.ROOT_UNAVAILABLE, detail="private root"),
            Refusal(RefusalCode.INSUFFICIENT_SPACE),
        ), world)

    if refusal_origin == "review-preflight":
        monkeypatch.setattr(service._runtime, "_deps", replace(
            service._runtime._deps, preflight=refuse_execution,
        ))

    try:
        planned = _start(
            registry,
            f"{1:032x}",
            source=str(source),
            target=str(target),
            options=service.read_setup_options(),
        )
        _wait_terminal(service._dispatcher, planned.session_id)
        _wait_terminal_snapshot(
            registry,
            planned.task_id,
            planned.session_id,
        )
        _release_terminal(registry, planned.task_id, planned.session_id)

        original_dependencies = service._runtime._deps

        if refusal_origin == "preflight":
            monkeypatch.setattr(service._runtime, "_deps", replace(
                original_dependencies, preflight=refuse_execution,
            ))
        elif refusal_origin == "commitment":
            original_commit = service._runtime.commit_plan

            def invalid_commit(*args, **kwargs):
                request = original_commit(*args, **kwargs)
                xset = request.execution_set
                xset.commitment = replace(xset.commitment, plan_fingerprint="invalid")
                return request

            monkeypatch.setattr(service._runtime, "commit_plan", invalid_commit)
        execution = registry.start_execution(
            planned.task_id,
            request_id=planned.request_id,
            expected_revision=0,
            destructive_acknowledged=False,
            command_id=f"{2:032x}",
            wire_intent=(planned.task_id, planned.request_id, 0, False),
        )
        expected_refusal = {
            "origin": "commitment" if refusal_origin == "commitment" else "preflight",
            "codes": [] if refusal_origin == "commitment" else ["insufficient_space", "root_unavailable"],
        }
        if refusal_origin == "review-preflight":
            assert execution.disposition == "preflight-refused"
            assert execution.state == "reviewing" and execution.session is None
            assert execution.refusal.origin == "preflight"
            assert list(execution.refusal.codes) == expected_refusal["codes"]
            assert registry.list_tasks().tasks[0].session_id == planned.session_id
            assert list(target.iterdir()) == []
            assert registry.open_plan_view(planned.task_id)["selection_state"] == "reviewing"
            return
        _wait_terminal(service._dispatcher, execution.session_id)
        updates = _wait_terminal_snapshot(
            registry,
            execution.task_id,
            execution.session_id,
        )
        assert updates["session_state"] == "refused"
        terminal = registry._tasks[execution.task_id].terminal_record
        assert terminal.kind == EXECUTION_KIND
        assert terminal.supports_pause is True
        assert terminal.state == "refused"
        assert terminal.result is not None
        _release_terminal(registry, execution.task_id, execution.session_id)
        summary = registry.list_tasks().tasks[0]
        assert summary.session_state == "refused"
        assert summary.session_released is True
        retained = registry.open_plan_view(planned.task_id)
        assert retained["selection_state"] == "committed"
        assert retained["execution"]["refusal"] == expected_refusal
        assert retained["execution"]["started_at"] == terminal.started_at
        assert retained["execution"]["ended_at"] is not None
        assert retained["execution"]["result"].disposition == "unrun"
        assert list(target.iterdir()) == []
        assert service.get_execution_details(execution.request_id).refusals == ()
        window = registry.get_plan_window(planned.task_id,
            expected_revision=retained["view_revision"], offset=0, limit=1)
        assert window["execution"]["refusal"] == expected_refusal
    finally:
        registry.begin_close()
        service.close(timeout=2)


def test_m1_7_execution_reuses_plan_task_and_preserves_original_start_replay() -> None:
    registry, service = _registry()
    plan_command = "4" * 32
    wire_intent = _start_wire_intent()
    plan_start = _start(registry, plan_command)
    _publish_terminal(registry, plan_start)
    _release_terminal(registry, plan_start.task_id, plan_start.session_id)

    execution = registry.start_execution(
        plan_start.task_id,
        request_id=plan_start.request_id,
        expected_revision=0,
        destructive_acknowledged=False,
        command_id="5" * 32,
        wire_intent=(plan_start.task_id, plan_start.request_id, 0, False),
    )
    summary = registry.list_tasks().tasks[0]

    assert execution == TaskStartView(plan_start.task_id, "c" * 32, "b" * 32)
    assert summary.task_id == plan_start.task_id
    assert summary.request_id == execution.request_id
    assert summary.plan_request_id == plan_start.request_id
    assert summary.session_kind == "sync-execution"
    assert summary.session_id == execution.session_id
    assert summary.session_released is False
    assert registry.replay_start(plan_command, wire_intent) == plan_start
    with pytest.raises(TaskUnavailableError):
        registry.close_task(plan_start.task_id, plan_start.session_id)
    assert service.lifecycle_calls == [
        (
            "release_task_session",
            plan_start.task_id,
            plan_start.session_id,
            TaskTerminalDelivery(
                replace(_record(), session_id=plan_start.session_id)
            ),
        )
    ]


def test_m1_7_execution_refuses_changed_request_snapshot_before_submission() -> None:
    registry, service = _registry()
    plan_start = _start(registry)
    _publish_terminal(registry, plan_start)
    _release_terminal(registry, plan_start.task_id, plan_start.session_id)

    with pytest.raises(TaskUnavailableError):
        registry.start_execution(
            plan_start.task_id,
            request_id="f" * 32,
            expected_revision=0,
            destructive_acknowledged=True,
            command_id="5" * 32,
            wire_intent=(plan_start.task_id, "f" * 32, 0, True),
        )

    assert not any(call[0] == "task-execution" for call in service.start_calls)
    task = registry._tasks[plan_start.task_id]
    assert task.request_id == plan_start.request_id
    assert task.session_id == plan_start.session_id
    assert task.session_released is True
    assert not task.transition


def test_m1_7_execution_controls_require_exact_current_task_session() -> None:
    registry, service = _registry()
    plan_start = _start(registry)
    _publish_terminal(registry, plan_start)
    _release_terminal(registry, plan_start.task_id, plan_start.session_id)
    execution = registry.start_execution(
        plan_start.task_id,
        request_id=plan_start.request_id,
        expected_revision=0,
        destructive_acknowledged=False,
        command_id="5" * 32,
        wire_intent=(plan_start.task_id, plan_start.request_id, 0, False),
    )

    paused = registry.control_execution(
        execution.task_id, execution.session_id, "pause"
    )
    resumed = registry.control_execution(
        execution.task_id, execution.session_id, "resume"
    )
    canceled = registry.control_execution(
        execution.task_id, execution.session_id, "cancel"
    )

    assert (paused.after, resumed.after, canceled.after) == (
        "paused", "running", "canceling"
    )
    with pytest.raises(TaskUnavailableError):
        registry.control_execution(
            plan_start.task_id, plan_start.session_id, "cancel"
        )
    assert [call[0] for call in service.lifecycle_calls[-3:]] == [
        "pause_task_session", "resume_task_session", "cancel_task_session"
    ]


def test_m1_8_live_execution_overlay_is_bounded_replay_exact_and_copy_safe() -> None:
    registry, service, planned, execution = _start_execution_overlay()
    assert service.execution_sink is not None
    operation = service.operation_item
    service.execution_sink(_execution_event(execution.session_id, 2, operation))
    revision_after_item = registry._tasks[planned.task_id].execution_revision
    service.execution_sink(_execution_event(execution.session_id, 3, operation))
    assert registry._tasks[planned.task_id].execution_revision == revision_after_item

    service.execution_sink(_execution_event(execution.session_id, 4, Gap(10)))
    service.execution_sink(_execution_event(execution.session_id, 5, Gap(5)))
    revision_after_extrema = registry._tasks[planned.task_id].execution_revision
    service.execution_sink(_execution_event(execution.session_id, 6, Gap(10)))
    assert registry._tasks[planned.task_id].execution_revision == revision_after_extrema

    current = registry.open_plan_view(planned.task_id)
    window = registry.get_plan_window(
        planned.task_id,
        expected_revision=current["view_revision"],
        offset=0,
        limit=2,
    )
    assert service.execution_reads == []
    assert window["execution"]["gap"] == {
        "minimum_first_missed_seq": 5,
        "maximum_first_missed_seq": 10,
    }
    assert window["rows"][0]["is_container"] is True
    compact = window["rows"][0]["execution"]["operation"]
    assert compact == {
        "result": "succeeded",
        "reason": None,
        "recording": "ok",
        "recording_reason": None,
        "detail_omitted_count": 0,
    }
    assert window["rows"][0]["execution"]["automatic_verification"] is None
    assert window["rows"][0]["execution"]["evidence"] is None
    assert registry.get_execution_detail(
        planned.task_id,
        service.operation_id,
        expected_execution_revision=window["execution"]["execution_revision"],
    )["disposition"] == "not-retained"
    assert registry.get_execution_detail(
        planned.task_id,
        service.operation_id,
        expected_execution_revision=0,
    )["disposition"] == "conflict"
    compact["result"] = "failed"
    repeated = registry.get_plan_window(
        planned.task_id,
        expected_revision=current["view_revision"],
        offset=0,
        limit=1,
    )
    assert repeated["rows"][0]["execution"]["operation"]["result"] == "succeeded"

    verification = replace(service.integrity_item, detail_omitted_count=2)
    service.execution_sink(
        _execution_event(execution.session_id, 7, verification)
    )
    with_verification = registry.get_plan_window(
        planned.task_id,
        expected_revision=current["view_revision"],
        offset=0,
        limit=1,
    )
    assert with_verification["rows"][0]["execution"] == {
        "operation": {
            "result": "succeeded", "reason": None, "recording": "ok",
            "recording_reason": None, "detail_omitted_count": 0,
        },
        "automatic_verification": {
            "result": "verified", "reason": None, "recording": "ok",
            "record_disposition": "noop", "detail_omitted_count": 2,
        },
        "evidence": None,
    }
    with_verification["rows"][0]["execution"]["automatic_verification"][
        "result"
    ] = "failed"
    repeated = registry.get_plan_window(
        planned.task_id,
        expected_revision=current["view_revision"],
        offset=0,
        limit=1,
    )
    assert repeated["rows"][0]["execution"]["automatic_verification"][
        "result"
    ] == "verified"

    before_conflict = registry._tasks[planned.task_id].execution_revision
    changed = replace(
        operation,
        outcome=Outcome.FAILED,
        reason="io-error",
        recording=RecordingStatus.DEGRADED,
        recording_reason=ItemRecordingReason.UNRECORDED_MUTATION,
    )
    with pytest.raises(ObservationConflictError, match="compact fact"):
        service.execution_sink(_execution_event(execution.session_id, 8, changed))
    forged_phase = replace(service.integrity_item, phase="baseline")
    with pytest.raises(ObservationConflictError, match="verification changed its phase"):
        service.execution_sink(
            _execution_event(execution.session_id, 9, forged_phase)
        )
    assert registry._tasks[planned.task_id].execution_revision == before_conflict
    foreign = replace(operation, item_id="8" * 32)
    with pytest.raises(ObservationConflictError, match="outside the retained Plan"):
        service.execution_sink(_execution_event(execution.session_id, 10, foreign))
    assert registry._tasks[planned.task_id].execution_revision == before_conflict


def test_m1_8_pre_execution_window_does_not_read_retained_execution() -> None:
    service = _ExecutionOverlayService()
    registry, _ = _registry(service)
    planned = _start(registry)
    _publish_terminal(registry, planned)
    _release_terminal(registry, planned.task_id, planned.session_id)
    summary = registry.open_plan_view(planned.task_id)

    window = registry.get_plan_window(
        planned.task_id,
        expected_revision=summary["view_revision"],
        offset=0,
        limit=2,
    )

    assert service.execution_reads == []
    assert window["execution"] == summary["execution"]
    rows_by_operation = {row["operation_id"]: row for row in window["rows"]}
    assert rows_by_operation[service.operation_id]["execution"] == {
        "operation": None,
        "automatic_verification": None,
        "evidence": None,
    }
    structural = drain_module._decorate_execution_window(
        {"rows": [{"operation_id": None}]},
        summary["execution"],
        {},
        {},
        {},
    )
    assert structural["rows"][0]["execution"] is None


def test_m1_8_execution_times_follow_the_matching_terminal_record() -> None:
    registry, _service, planned, execution = _start_execution_overlay()
    before = registry.open_plan_view(planned.task_id)["execution"]
    assert before["started_at"] is None
    assert before["ended_at"] is None

    _publish_terminal(registry, execution)
    delivered = registry._tasks[planned.task_id].terminal_record
    assert delivered is not None
    assert delivered.started_at is not None
    assert delivered.ended_at is not None
    assert registry.open_plan_view(planned.task_id)["execution"]["ended_at"] is None

    _release_terminal(registry, execution.task_id, execution.session_id)
    summary = registry.open_plan_view(planned.task_id)
    retained = summary["execution"]
    assert retained["started_at"] == delivered.started_at
    assert retained["ended_at"] == delivered.ended_at
    window = registry.get_plan_window(
        planned.task_id,
        expected_revision=summary["view_revision"],
        offset=0,
        limit=1,
    )
    assert window["execution"] == retained


def test_m1_8_unrun_execution_retains_completion_without_a_start() -> None:
    refused_result = operation_result_view(OperationResult(
        SessionState.REFUSED,
        disposition=Disposition.UNRUN,
    ))

    class Service(_ExecutionOverlayService):
        def read_task_execution_summary(self, task_id):
            return replace(
                super().read_task_execution_summary(task_id),
                result=refused_result,
            )

    registry, _service, planned, execution = _start_execution_overlay(Service())
    refused_record = SessionRecordView(
        execution.session_id,
        EXECUTION_KIND,
        "refused",
        True,
        "2026-01-01T00:00:00+00:00",
        None,
        "2026-01-01T00:00:03+00:00",
        refused_result,
    )
    _publish_terminal(registry, execution, refused_record)
    _release_terminal(registry, execution.task_id, execution.session_id)
    retained = registry.open_plan_view(planned.task_id)["execution"]
    assert retained["result"] == refused_result
    assert retained["started_at"] is None
    assert retained["ended_at"] == refused_record.ended_at


def test_m1_8_delivery_factory_arms_execution_before_fast_item() -> None:
    class Service(_ExecutionOverlayService):
        def start_task_execution(self, task_id, request_id, **kwargs):
            self.execution_sink = kwargs["delivery_factory"](task_id)
            session_id = "b" * 32
            self.execution_sink(
                _execution_event(session_id, 1, self.operation_item)
            )
            return TaskStartView(task_id, "c" * 32, session_id)

    registry, service, planned, _execution = _start_execution_overlay(Service())
    summary = registry.open_plan_view(planned.task_id)
    window = registry.get_plan_window(
        planned.task_id,
        expected_revision=summary["view_revision"],
        offset=0,
        limit=1,
    )
    assert window["rows"][0]["execution"]["operation"]["result"] == "succeeded"
    assert service.execution_reads == []


def test_m1_8_execution_revision_overflow_cannot_partially_publish_fact() -> None:
    registry, service, planned, execution = _start_execution_overlay()
    task = registry._tasks[planned.task_id]
    task.execution_revision = drain_module.MAX_JAVASCRIPT_SAFE_INTEGER
    assert service.execution_sink is not None
    with pytest.raises(OverflowError, match="revision is exhausted"):
        service.execution_sink(
            _execution_event(execution.session_id, 2, service.operation_item)
        )
    assert task.execution_operation_results == {}
    with pytest.raises(OverflowError, match="revision is exhausted"):
        service.execution_sink(_execution_event(execution.session_id, 3, Gap(4)))
    assert task.execution_gap_minimum is None
    assert task.execution_gap_maximum is None


def test_m1_8_retained_window_skips_full_detail_conversion_and_detail_reads_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    registry, service, planned, execution = _start_execution_overlay()
    assert service.execution_sink is not None
    service.execution_sink(_execution_event(execution.session_id, 2, Gap(6)))
    _publish_terminal(registry, execution)
    _release_terminal(registry, execution.task_id, execution.session_id)
    summary = registry.open_plan_view(planned.task_id)
    original = drain_module.result_item_view
    converted: list[object] = []

    def observe(value):
        converted.append(value)
        return original(value)

    monkeypatch.setattr(drain_module, "result_item_view", observe)
    window = registry.get_plan_window(
        planned.task_id,
        expected_revision=summary["view_revision"],
        offset=0,
        limit=1,
    )
    assert converted == []
    row = window["rows"][0]["execution"]
    assert row["operation"]["result"] == "succeeded"
    assert row["automatic_verification"]["result"] == "verified"
    assert row["evidence"]["state"] == "recorded-copy"
    assert window["execution"]["gap"] == {
        "minimum_first_missed_seq": 6,
        "maximum_first_missed_seq": 6,
    }
    assert service.execution_reads == [
        ("operation", (service.operation_id,)),
        ("integrity", (service.operation_id,)),
        ("evidence", (service.operation_id,)),
    ]
    row["operation"]["result"] = "failed"
    row["automatic_verification"]["result"] = "failed"
    row["evidence"]["state"] = "unavailable"
    row["evidence"]["content"]["digest"] = "ff" * 16
    repeated = registry.get_plan_window(
        planned.task_id,
        expected_revision=summary["view_revision"],
        offset=0,
        limit=1,
    )["rows"][0]["execution"]
    assert repeated["operation"]["result"] == "succeeded"
    assert repeated["automatic_verification"]["result"] == "verified"
    assert repeated["evidence"]["state"] == "recorded-copy"
    assert repeated["evidence"]["content"]["digest"] == "01" * 16
    detail = registry.get_execution_detail(
        planned.task_id,
        service.operation_id,
        expected_execution_revision=window["execution"]["execution_revision"],
    )
    assert converted == [service.operation_item, service.integrity_item]
    assert detail["disposition"] == "current"
    assert detail["operation"].detail == {"message": "copied"}
    assert detail["automatic_verification"].phase == "verify"
    assert detail["evidence"]["content"]["digest"] == "01" * 16


def test_m1_8_execution_release_retries_summary_capture_after_custody_release() -> None:
    class Service(_ExecutionOverlayService):
        summary_reads = 0

        def read_task_execution_summary(self, task_id):
            self.summary_reads += 1
            if self.summary_reads == 1:
                raise RuntimeError("retained summary is temporarily unavailable")
            return super().read_task_execution_summary(task_id)

    registry, service, planned, execution = _start_execution_overlay(Service())
    snapshot = _publish_terminal(registry, execution)
    with pytest.raises(RuntimeError, match="temporarily unavailable"):
        registry.release_terminal_session(execution.task_id, execution.session_id, snapshot["revision"])
    assert registry._tasks[planned.task_id].session_released is False

    released = registry.release_terminal_session(execution.task_id, execution.session_id, snapshot["revision"])
    assert released == TaskSessionReleaseView(execution.task_id, execution.session_id, mismatch_cleared=False)
    assert service.summary_reads == 2
    assert len([
        call for call in service.lifecycle_calls
        if call[0] == "release_task_session" and call[2] == execution.session_id
    ]) == 2
    assert registry.open_plan_view(planned.task_id)["execution"]["result"] is not None


def test_m1_8_retained_window_rejects_a_changed_captured_run() -> None:
    class Service(_ExecutionOverlayService):
        def read_task_execution_items(self, task_id, operation_ids):
            return replace(
                super().read_task_execution_items(task_id, operation_ids),
                run_id="e" * 32,
            )

    registry, _service, planned, execution = _start_execution_overlay(Service())
    _publish_terminal(registry, execution)
    _release_terminal(registry, execution.task_id, execution.session_id)
    summary = registry.open_plan_view(planned.task_id)
    with pytest.raises(RuntimeError, match="task binding"):
        registry.get_plan_window(
            planned.task_id,
            expected_revision=summary["view_revision"],
            offset=0,
            limit=1,
        )


def test_m1_8_live_overlay_survives_repeated_snapshot_reads() -> None:
    registry, service, planned, execution = _start_execution_overlay()
    assert service.execution_sink is not None
    service.execution_sink(
        _execution_event(execution.session_id, 2, service.operation_item)
    )
    snapshot = registry.read_task_snapshot(planned.task_id, execution.session_id, after_revision=None)
    assert registry.read_task_snapshot(planned.task_id, execution.session_id, after_revision=None) == snapshot
    summary = registry.open_plan_view(planned.task_id)
    window = registry.get_plan_window(
        planned.task_id,
        expected_revision=summary["view_revision"],
        offset=0,
        limit=1,
    )
    assert window["rows"][0]["execution"]["operation"]["result"] == "succeeded"
    assert service.execution_reads == []


def test_m1_8_retained_window_revalidates_after_outside_read() -> None:
    class Service(_ExecutionOverlayService):
        def __init__(self) -> None:
            super().__init__()
            self.read_entered = Event()
            self.allow_read = Event()

        def read_task_execution_items(self, task_id, operation_ids):
            self.read_entered.set()
            assert self.allow_read.wait(2)
            return super().read_task_execution_items(task_id, operation_ids)

    service = Service()
    registry, _service, planned, execution = _start_execution_overlay(service)
    _publish_terminal(registry, execution)
    _release_terminal(registry, execution.task_id, execution.session_id)
    summary = registry.open_plan_view(planned.task_id)
    results: list[dict[str, object]] = []
    errors: list[BaseException] = []

    def read_window() -> None:
        try:
            results.append(registry.get_plan_window(
                planned.task_id,
                expected_revision=summary["view_revision"],
                offset=0,
                limit=1,
            ))
        except BaseException as error:
            errors.append(error)

    worker = Thread(target=read_window)
    worker.start()
    assert service.read_entered.wait(1)
    changed = registry.update_plan_view(
        planned.task_id,
        expected_revision=summary["view_revision"],
        search_query="copy",
        filters=frozenset(),
        sort_column=PlanSortColumn.PATH,
        sort_direction=SortDirection.ASCENDING,
        collapse_node_id=None,
        collapsed=None,
    )
    service.allow_read.set()
    worker.join(2)
    assert not worker.is_alive()
    assert errors == []
    assert results[0]["disposition"] == "conflict"
    assert results[0]["view_revision"] == changed["view_revision"]
    assert results[0]["execution"] == changed["execution"]
    assert results[0]["rows"] == []


def test_m1_8_exact_detail_close_race_cannot_publish_stale_data() -> None:
    class Service(_ExecutionOverlayService):
        def __init__(self) -> None:
            super().__init__()
            self.read_entered = Event()
            self.allow_read = Event()

        def read_task_execution_items(self, task_id, operation_ids):
            self.read_entered.set()
            assert self.allow_read.wait(2)
            return super().read_task_execution_items(task_id, operation_ids)

    service = Service()
    registry, _service, planned, execution = _start_execution_overlay(service)
    _publish_terminal(registry, execution)
    _release_terminal(registry, execution.task_id, execution.session_id)
    summary = registry.open_plan_view(planned.task_id)
    errors: list[BaseException] = []

    def read_detail() -> None:
        try:
            registry.get_execution_detail(
                planned.task_id,
                service.operation_id,
                expected_execution_revision=summary["execution"]["execution_revision"],
            )
        except BaseException as error:
            errors.append(error)

    worker = Thread(target=read_detail)
    worker.start()
    assert service.read_entered.wait(1)
    assert registry.close_task(planned.task_id, execution.session_id) == TaskCloseView(
        planned.task_id, execution.session_id,
    )
    service.allow_read.set()
    worker.join(2)
    assert not worker.is_alive()
    assert len(errors) == 1
    assert type(errors[0]) is TaskUnavailableError


def test_m1_8_retained_window_rejects_foreign_returned_operation() -> None:
    class Service(_ExecutionOverlayService):
        def read_task_execution_items(self, task_id, operation_ids):
            foreign = replace(self.operation_item, item_id="8" * 32)
            return RetainedExecutionItemWindow(task_id, self.run_id, (foreign,))

    registry, _service, planned, execution = _start_execution_overlay(Service())
    _publish_terminal(registry, execution)
    _release_terminal(registry, execution.task_id, execution.session_id)
    summary = registry.open_plan_view(planned.task_id)
    with pytest.raises(RuntimeError, match="operation item has invalid data"):
        registry.get_plan_window(
            planned.task_id,
            expected_revision=summary["view_revision"],
            offset=0,
            limit=1,
        )


def test_exhausted_plan_view_refuses_before_execution_attachment():
    registry, service = _registry()
    plan = _start(registry)
    _publish_terminal(registry, plan)
    _release_terminal(registry, plan.task_id, plan.session_id)
    registry.open_plan_view(plan.task_id)
    view = registry._plan_views[plan.task_id]
    view.view_revision = drain_module.MAX_JAVASCRIPT_SAFE_INTEGER
    before = view.summary()
    window = view.window(expected_revision=view.view_revision, offset=0, limit=256)
    with pytest.raises(RuntimeError, match="task start failed"):
        registry.start_execution(
            plan.task_id, request_id=plan.request_id, expected_revision=0,
            destructive_acknowledged=False, command_id="5" * 32, wire_intent=("execute",),
        )
    assert not registry._tasks[plan.task_id].transition
    assert view.summary() == before
    assert view.window(expected_revision=view.view_revision, offset=0, limit=256) == window
    assert registry.open_plan_view(plan.task_id)["selection_state"] == "reviewing"
    assert registry.list_tasks().tasks[0].session_id == plan.session_id


@pytest.mark.parametrize("saved", [False, True])
def test_cached_plan_projects_direct_execution_without_task_custody(tmp_path, saved):
    source, target = tmp_path / "source", tmp_path / "target"
    source.mkdir()
    target.mkdir()
    (source / "one.txt").write_text("copy")
    with NamiSyncService(tmp_path / "ledger.db", tmp_path / "history.db") as service:
        service.initialize_database_contracts()
        registry = _make_registry(service, snapshot_wait=0.1)
        if saved:
            store = _open_saved_tasks(service, registry, tmp_path / "recovery.db")
        ids = iter(f"{index:032x}" for index in range(100, 400))
        plan = _start(registry, next(ids), source=str(source), target=str(target),
                      options=service.read_setup_options())
        _wait_terminal(service._dispatcher, plan.session_id)
        _wait_terminal_snapshot(registry, plan.task_id, plan.session_id)
        _release_terminal(registry, plan.task_id, plan.session_id)
        assert registry.open_plan_view(plan.task_id)["selection_state"] == "reviewing"
        if saved:
            token = service.issue_commit_token(plan.request_id)
            with pytest.raises(RecoveryRefused):
                service.start_execution(plan.request_id, expected_token=token)
            assert registry.open_plan_view(plan.task_id)["selection_state"] == "reviewing"
            assert store.read()[0].request_id == plan.request_id and not list(target.iterdir())
            return
        direct = service.start_execution(plan.request_id)
        _wait_terminal(service._dispatcher, direct.session_id)
        summary = registry.open_plan_view(plan.task_id)
        assert summary["selection_state"] == "committed"
        assert summary["execution"]["session_id"] is None
        retained = registry.list_tasks().tasks[0]
        assert retained.session_id == plan.session_id and retained.execution_session_id is None


@pytest.mark.parametrize("landed", [False, True])
def test_execution_uncertain_save_without_session_keeps_review_locked(tmp_path, monkeypatch, landed):
    source, target = tmp_path / "source", tmp_path / "target"
    source.mkdir()
    target.mkdir()
    (source / "one.txt").write_text("review")
    with NamiSyncService(tmp_path / "ledger.db", tmp_path / "history.db") as service:
        service.initialize_database_contracts()
        registry = TaskRegistry(service)
        store = _open_saved_tasks(service, registry, tmp_path / "recovery.db")
        plan = _start(registry, source=str(source), target=str(target))
        _wait_terminal_snapshot(registry, plan.task_id, plan.session_id)
        _release_terminal(registry, plan.task_id, plan.session_id)
        registry.open_plan_view(plan.task_id)

        def unreadable():
            raise OSError("lost readback")

        def lose_commit(conn):
            if landed:
                conn.commit()
            patch.setattr(store, "_connect", unreadable)
            raise OSError("lost commit")

        def execute():
            return registry.start_execution(
                plan.task_id, request_id=plan.request_id, expected_revision=0,
                destructive_acknowledged=False, command_id="6" * 32, wire_intent=("execute",),
            )

        with monkeypatch.context() as patch:
            patch.setattr(store, "_commit", lose_commit)
            with pytest.raises(RecoveryUncertain):
                execute()
        assert (store.read()[0].execution is not None) == landed
        row, = registry.list_tasks().tasks
        assert row.execution_session_id is None and row.session_id == plan.session_id
        assert registry.open_plan_view(plan.task_id)["selection_state"] == "save_uncertain"
        assert service.mutate_selection(plan.request_id, 0).disposition == "frozen"
        assert execute().state == "save_uncertain"
        assert not service._dispatcher.list() and not service.list_history() and not list(target.iterdir())


def test_m1_7_reopen_retains_view_identity_and_execution_commit_revision() -> None:
    registry, service = _registry()
    plan_start = _start(registry)
    _publish_terminal(registry, plan_start)
    _release_terminal(registry, plan_start.task_id, plan_start.session_id)

    opened = registry.open_plan_view(plan_start.task_id)
    changed = registry.update_plan_view(
        plan_start.task_id,
        expected_revision=opened["view_revision"],
        search_query="",
        filters=frozenset(),
        sort_column=PlanSortColumn.PATH,
        sort_direction=SortDirection.ASCENDING,
        collapse_node_id="node-" + "1" * 32,
        collapsed=True,
    )
    reopened = registry.open_plan_view(plan_start.task_id)

    assert reopened["view_revision"] == changed["view_revision"] == 1
    assert reopened["collapsed_count"] == 1
    assert service.projection_calls == 1

    execution = registry.start_execution(
        plan_start.task_id,
        request_id=plan_start.request_id,
        expected_revision=0,
        destructive_acknowledged=False,
        command_id="5" * 32,
        wire_intent=(plan_start.task_id, plan_start.request_id, 0, False),
    )
    committed = registry.open_plan_view(plan_start.task_id)
    assert committed["selection_state"] == "committed"
    assert committed["view_revision"] == 2
    assert service.projection_calls == 1
    stale = registry.get_plan_window(
        plan_start.task_id,
        expected_revision=1,
        offset=0,
        limit=1,
    )
    assert stale["disposition"] == "conflict"
    assert execution.session_id == "b" * 32


@pytest.mark.parametrize("case", ("origins-ascii", "origins-cjk", "groups-cjk", "notices-cjk"))
def test_supported_long_paths_remain_readable_through_production_plan_window(case) -> None:
    from _db_fixtures import file_stat, operation, plan
    from namisync.workflows import build_plan_projection
    from namisync.workflows.models import PlanArtifact, PlanRequest
    from namisync.interfaces.web.bridge import AdmissionGranted, BridgeDispatcher
    from namisync.interfaces.web.commands import production_command_specs
    from namisync.interfaces.web.readiness import CommandPhase, ReadinessContext

    character = "a" if case == "origins-ascii" else "一"
    prefix = (character * 254 + "\\") * 128
    group_case = case == "groups-cjk"
    notice_case = case == "notices-cjk"
    operations = tuple(
        operation(OperationKind.MOVE,
                  source_path=prefix + f"Source{index:03}.txt", source=file_stat(),
                  target_path=prefix + f"d{index:03}\\f.txt" if group_case else f"new\\f{index:03}.txt",
                  prior_target_path=f"old{index:03}.txt" if group_case else prefix + f"f{index:03}.txt",
                  target=file_stat())
        for index in range(256)
    )
    value = plan(operations)
    from namisync.core.models import ScanWarning, ScanWarningCode
    warnings = tuple(ScanWarning(ScanWarningCode.ACCESS_DENIED, prefix + "leaf.txt", "diagnostic")
                     for _ in range(256)) if notice_case else ()
    if notice_case:
        value = plan(())
    assert all(len(str(value.target_root.path) + "\\" + path) <= 32_767
               for item in operations for path in (item.target_rel_path, item.prior_target_rel_path))

    class Service(_Service):
        def get_plan_projection(self, request_id):
            artifact = PlanArtifact.from_scans(
                PlanRequest(request_id, value.source_root.path, value.target_root.path),
                SimpleNamespace(warnings=warnings, directories=(), files=(), unsupported=()), SimpleNamespace(warnings=(), directories=(), files=(), unsupported=()),
                value, Verdict(True, (), SimpleNamespace()),
            )
            return (build_plan_projection(request_id, artifact),
                    _plan_selection_summary(), r"C:\source", r"D:\target")

    registry, service = _registry(Service())
    started = _start(registry)
    _publish_terminal(registry, started)
    _release_terminal(registry, started.task_id, started.session_id)
    registry.open_plan_view(started.task_id)
    revision = 0
    if group_case:
        registry.update_plan_view(
            started.task_id, expected_revision=0, search_query="moved to",
            filters=frozenset(), sort_column=PlanSortColumn.PATH,
            sort_direction=SortDirection.ASCENDING, collapse_node_id=None, collapsed=None,
        )
        revision = 1
    commands = production_command_specs(
        picker=lambda: None, slots=SimpleNamespace(), service=service, registry=registry,
        cosmetics=SimpleNamespace(), shell_ready=lambda _: None,
        readiness_echo=lambda *_: True,
    )
    dispatcher = BridgeDispatcher(
        document=SimpleNamespace(require_trusted=lambda: None), commands=commands,
        admit=lambda _: AdmissionGranted(ReadinessContext(CommandPhase.OPEN, 0)),
    )
    payload = {"task_id": started.task_id, "expected_revision": revision,
               "offset": 0 if group_case or notice_case else 1, "limit": 256}
    response = dispatcher.dispatch(json.dumps({
        "schema_version": BRIDGE_SCHEMA_VERSION, "request_id": "a1" * 16,
        "command": "get_plan_window", "payload": payload,
    }))
    assert response["ok"] is True
    rows = response["result"]["rows"]
    assert len(rows) == 256
    assert all("prior_path" not in row for row in rows)
    if group_case:
        assert all(row["row_kind"] == "prior-group" for row in rows)
        assert all(len(row["display"].encode("utf-16-le")) // 2 <= 300 for row in rows)
        assert all(row["move_group"]["destination_display"].startswith("…\\") for row in rows)
        assert all(len(row["move_group"]["destination_display"].encode("utf-16-le")) // 2 <= 255 for row in rows)
        assert registry.get_plan_detail(started.task_id, expected_revision=revision,
                                        node_id=rows[0]["node_id"])["detail"]["move_destination_path"].startswith(prefix)
    elif notice_case:
        assert all(row["row_kind"] == "notice" for row in rows)
        assert all(len(row["display"].encode("utf-16-le")) // 2 <= 300 for row in rows)
        assert all(len(row["notice"].encode("utf-16-le")) // 2 <= 300 for row in rows)
        detail = registry.get_plan_detail(started.task_id, expected_revision=revision,
                                          node_id=rows[0]["node_id"])["detail"]
        assert detail["path"] == prefix + "leaf.txt" and detail["path_origin"] == "source"
        assert prefix in detail["notice"] and detail["notice"].endswith(" — diagnostic")
        registry.update_plan_view(
            started.task_id, expected_revision=0, search_query=prefix[:1000],
            filters=frozenset(), sort_column=PlanSortColumn.PATH,
            sort_direction=SortDirection.ASCENDING, collapse_node_id=None, collapsed=None,
        )
        assert registry.get_plan_window(started.task_id, expected_revision=1,
                                        offset=0, limit=256)["total"] == 256
        revision = 1
    else:
        operation_row = next(row for row in rows if row["operation_id"] is not None)
        detail = registry.get_plan_detail(started.task_id, expected_revision=revision,
                                          node_id=operation_row["node_id"])
        assert detail["detail"]["prior_path"].startswith(prefix)
        assert detail["detail"]["source_path"].startswith(prefix)
    stale = registry.get_plan_detail(started.task_id, expected_revision=revision + 1,
                                     node_id=rows[0]["node_id"])
    assert stale["disposition"] == "conflict" and stale["detail"] is None
    exact_response = dispatcher.dispatch(json.dumps({
        "schema_version": BRIDGE_SCHEMA_VERSION, "request_id": "b2" * 16,
        "command": "get_plan_detail", "payload": {
            "task_id": started.task_id, "expected_revision": revision,
            "node_id": rows[0]["node_id"],
        },
    }))
    assert exact_response["ok"] is True
    assert exact_response["result"]["disposition"] == "current"
    assert exact_response["result"]["detail"] == registry.get_plan_detail(
        started.task_id, expected_revision=revision, node_id=rows[0]["node_id"],
    )["detail"]


def test_new_plan_view_collapses_move_groups_and_reopen_preserves_expansion() -> None:
    from _db_fixtures import file_stat, operation, plan
    from namisync.workflows import build_plan_projection
    from namisync.workflows.models import PlanArtifact, PlanRequest

    moved = operation(OperationKind.MOVE, target_path=r"new\file.txt",
                      prior_target_path=r"old\file.txt", target=file_stat())
    value = plan((moved,))

    class Service(_Service):
        def get_plan_projection(self, request_id):
            self.projection_calls += 1
            artifact = PlanArtifact.from_scans(
                PlanRequest(request_id, value.source_root.path, value.target_root.path),
                SimpleNamespace(warnings=(), directories=(), files=(), unsupported=()), SimpleNamespace(warnings=(), directories=(), files=(), unsupported=()),
                value, Verdict(True, (), SimpleNamespace()),
            )
            return (build_plan_projection(request_id, artifact),
                    _plan_selection_summary(), "source", "target")

    registry, service = _registry(Service())
    started = _start(registry)
    _publish_terminal(registry, started)
    _release_terminal(registry, started.task_id, started.session_id)
    opened = registry.open_plan_view(started.task_id)
    assert opened["collapsed_count"] == 1
    window = registry.get_plan_window(started.task_id, expected_revision=0,
                                      offset=0, limit=256)
    group = next(row for row in window["rows"] if row["row_kind"] == "prior-group")
    assert group["expanded"] is False
    assert not any(row["row_kind"] == "prior-operation" for row in window["rows"])
    changed = registry.update_plan_view(
        started.task_id, expected_revision=0, search_query="", filters=frozenset(),
        sort_column=PlanSortColumn.PATH, sort_direction=SortDirection.ASCENDING,
        collapse_node_id=group["node_id"], collapsed=False,
    )
    reopened = registry.open_plan_view(started.task_id)
    assert reopened["view_revision"] == changed["view_revision"] == 1
    assert reopened["collapsed_count"] == 0
    assert service.projection_calls == 1
    rows = registry.get_plan_window(started.task_id, expected_revision=1,
                                   offset=0, limit=256)["rows"]
    assert any(row["row_kind"] == "prior-operation" for row in rows)


def _plan_scope_registry():
    class Service(_Service):
        def __init__(self) -> None:
            super().__init__()
            self.selected = {"1" * 32, "2" * 32}
            self.selection_revision = 0
            self.mutations = []

        def get_plan_projection(self, request_id):
            self.projection_calls += 1
            root = PlanProjectionNode(
                "node-" + "0" * 32, "Plan", "", 0, 0, None, 4, True,
                "folder", None, None, None, None, "selected", 2, 2, 2,
                None, None, 0, "none",
            )
            folder = replace(root, node_id="folder", display="Folder", position=1,
                             depth=1, parent_index=0)
            leaves = tuple(
                PlanProjectionNode(
                    "node-" + str(index) * 32, name, name, index + 1, 2, 1,
                    index + 2, False, "operation", str(index) * 32, kind,
                    None, None, "selected", 1, 1, 1, None, None, 0, "none",
                    presentation_kind=kind,
                )
                for index, (name, kind) in enumerate(
                    (("copy.txt", "copy"), ("delete.txt", "delete")), start=1
                )
            )
            nodes = (root, folder, *leaves)
            projection = PlanProjection(
                request_id, nodes, {node.node_id: node.position for node in nodes},
                {node.operation_id: node.node_id for node in leaves},
                frozenset(self.selected),
            )
            return (
                projection,
                _plan_selection_summary(revision=self.selection_revision),
                "source",
                "target",
            )

        def _preview(self):
            return SimpleNamespace(
                revision=self.selection_revision, state="reviewing",
                selected_operation_ids=tuple(self.selected),
                requires_destructive_confirmation=False,
                irreversible_update_count=0, destructive_operation_count=0,
                irreversible_operation_count=0,
                destructive_operation_counts={"update": 0, "move_update": 0,
                                              "trash": 0, "delete": 0},
                required_bytes="0",
                operations=tuple(SimpleNamespace(operation_id=identifier, reason=None)
                                 for identifier in ("1" * 32, "2" * 32)),
            )

        def mutate_selection(self, request_id, expected_revision, *, deselect,
                             reselect, command_id, intent_scope_revision,
                             intent_highlight_revision=None):
            self.mutations.append((deselect, reselect, command_id))
            assert expected_revision == self.selection_revision
            assert intent_scope_revision >= 1
            self.selected.difference_update(deselect)
            self.selected.update(reselect)
            self.selection_revision += 1
            return SimpleNamespace(disposition="applied", preview=self._preview())

        def get_plan_selection_membership(self, request_id, expected_revision):
            assert expected_revision == self.selection_revision
            return frozenset(self.selected)

    service = Service()
    registry, _ = _registry(service)
    start = _start(registry)
    _publish_terminal(registry, start)
    _release_terminal(registry, start.task_id, start.session_id)
    opened = registry.open_plan_view(start.task_id)
    return registry, service, start, opened


def test_plan_row_selection_after_leaving_a_range_ignores_host_marks() -> None:
    registry, service, start, opened = _plan_scope_registry()
    ordered = registry.update_plan_view(
        start.task_id, expected_revision=opened["view_revision"],
        search_query="", filters=frozenset(),
        sort_column=PlanSortColumn.FILENAME, sort_direction=SortDirection.DESCENDING,
        collapse_node_id=None, collapsed=None,
    )
    copy, delete = "node-" + "1" * 32, "node-" + "2" * 32
    anchor = registry.mutate_plan_highlight(
        start.task_id, expected_view_revision=ordered["view_revision"],
        expected_highlight_revision=ordered["highlight_revision"], gesture="replace", node_id=copy)
    staged = registry.mutate_plan_highlight(
        start.task_id, expected_view_revision=ordered["view_revision"],
        expected_highlight_revision=anchor["highlight_revision"], gesture="extend", node_id=delete)
    # Local travel sends no clear. Space on the other marked row uses its own scope.
    rows = registry.get_plan_window(start.task_id, expected_revision=staged["view_revision"],
                                    offset=0, limit=256)["rows"]
    assert {row["node_id"] for row in rows if row["highlighted"]} == {copy, delete}
    stale = registry.mutate_plan_selection(
        start.task_id, expected_revision=staged["selection_revision"],
        expected_view_revision=opened["view_revision"], node_id=copy, selected=False, command_id="1" * 32)
    assert stale["disposition"] == "conflict" and service.mutations == []
    changed = registry.mutate_plan_selection(
        start.task_id, expected_revision=staged["selection_revision"],
        expected_view_revision=staged["view_revision"], node_id=copy, selected=False, command_id="2" * 32)
    assert changed["disposition"] == "applied"
    assert service.mutations == [(("1" * 32,), (), "2" * 32)]
    assert service.selected == {"2" * 32}


def test_plan_scope_mutation_guards_both_revisions_and_keeps_hidden_selection() -> None:
    registry, service, start, opened = _plan_scope_registry()
    filtered = registry.update_plan_view(
        start.task_id, expected_revision=opened["view_revision"],
        search_query="", filters=frozenset({"copy"}),
        sort_column=PlanSortColumn.PATH, sort_direction=SortDirection.ASCENDING,
        collapse_node_id=None, collapsed=None,
    )
    assert filtered["selection_revision"] == 0
    assert service.mutations == []
    stale = registry.mutate_plan_scope(
        start.task_id, expected_selection_revision=0, expected_view_revision=0,
        selected=False, command_id="8" * 32,
    )
    assert stale["disposition"] == "conflict"
    assert service.mutations == []
    changed = registry.mutate_plan_scope(
        start.task_id, expected_selection_revision=0, expected_view_revision=1,
        selected=False, command_id="9" * 32,
    )
    assert changed["disposition"] == "applied"
    assert service.mutations == [(("1" * 32,), (), "9" * 32)]
    assert service.selected == {"2" * 32}
    assert changed["scope_selected_operation_count"] == 0
    stale_selection = registry.mutate_plan_scope(
        start.task_id, expected_selection_revision=0,
        expected_view_revision=changed["view_revision"],
        selected=True, command_id="a" * 32,
    )
    assert stale_selection["disposition"] == "conflict"
    assert service.selected == {"2" * 32}
    with pytest.raises(ValueError, match="synthetic Plan root"):
        registry.mutate_plan_selection(
            start.task_id, expected_revision=1,
            expected_view_revision=changed["view_revision"],
            node_id="node-" + "0" * 32, selected=True,
            command_id="b" * 32,
        )
    reset = registry.update_plan_view(
        start.task_id, expected_revision=changed["view_revision"],
        search_query="", filters=frozenset(),
        sort_column=PlanSortColumn.PATH, sort_direction=SortDirection.ASCENDING,
        collapse_node_id=None, collapsed=None,
    )
    assert reset["selection_revision"] == 1
    assert reset["selected_operation_count"] == 1
    assert service.selected == {"2" * 32}
    highlighted = registry.mutate_plan_highlight(
        start.task_id, expected_view_revision=reset["view_revision"],
        expected_highlight_revision=reset["highlight_revision"],
        gesture="replace", node_id="node-" + "1" * 32,
    )
    for revisions in (
        (reset["view_revision"], reset["highlight_revision"], 1),
        (reset["view_revision"], highlighted["highlight_revision"], 0),
        (0, highlighted["highlight_revision"], 1),
    ):
        stale = registry.mutate_plan_highlighted_selection(
            start.task_id, expected_view_revision=revisions[0],
            expected_highlight_revision=revisions[1],
            expected_selection_revision=revisions[2],
            selected=True, command_id="c" * 32,
        )
        assert stale["disposition"] == "conflict"
    assert len(service.mutations) == 1
    restored = registry.mutate_plan_highlighted_selection(
        start.task_id, expected_view_revision=reset["view_revision"],
        expected_highlight_revision=highlighted["highlight_revision"],
        expected_selection_revision=1,
        selected=True, command_id="d" * 32,
    )
    assert restored["disposition"] == "applied"
    assert service.mutations[-1] == ((), ("1" * 32,), "d" * 32)
    assert service.selected == {"1" * 32, "2" * 32}
    assert restored["highlighted_count"] == 1
    together = registry.mutate_plan_highlight(
        start.task_id, expected_view_revision=restored["view_revision"],
        expected_highlight_revision=restored["highlight_revision"],
        gesture="toggle", node_id="folder")
    changed = registry.mutate_plan_highlighted_selection(
        start.task_id, expected_view_revision=together["view_revision"],
        expected_highlight_revision=together["highlight_revision"],
        expected_selection_revision=together["selection_revision"],
        selected=False, command_id="e" * 32)
    assert service.mutations[-1] == (("1" * 32,), (), "e" * 32)
    assert service.selected == {"2" * 32}, "the adapter does not add an unhighlighted descendant"
    rows = registry.get_plan_window(start.task_id, expected_revision=changed["view_revision"],
                                    offset=0, limit=256)["rows"]
    assert next(row for row in rows if row["node_id"] == "folder")["selection"] == "mixed"


def test_m1_7_execution_publication_failure_restores_released_plan_delivery() -> None:
    class Service(_Service):
        def start_task_execution(self, task_id, request_id, **kwargs):
            kwargs["delivery_factory"](task_id)
            raise RuntimeError("dispatcher refused execution")

    service = Service()
    registry, _ = _registry(service)
    plan_start = _start(registry)
    _publish_terminal(registry, plan_start)
    _release_terminal(registry, plan_start.task_id, plan_start.session_id)
    before = registry.list_tasks().tasks[0]

    with pytest.raises(RuntimeError, match="task start failed"):
        registry.start_execution(
            plan_start.task_id,
            request_id=plan_start.request_id,
            expected_revision=0,
            destructive_acknowledged=False,
            command_id="5" * 32,
            wire_intent=(plan_start.task_id, plan_start.request_id, 0, False),
        )

    after = registry.list_tasks().tasks[0]
    assert after == before
    assert after.session_id == plan_start.session_id
    assert after.session_released is True
    assert registry._tasks[plan_start.task_id].transition is False


def test_execution_claim_losing_eligibility_after_registry_checks_is_unavailable(tmp_path) -> None:
    """A repeated release holds the session settlement while Execute passes the registry."""

    source, target = tmp_path / "source", tmp_path / "target"
    source.mkdir()
    target.mkdir()
    (source / "one.txt").write_text("execution bytes", encoding="utf-8")
    with NamiSyncService(tmp_path / "ledger.db", tmp_path / "history.db") as service:
        service.initialize_database_contracts()
        registry = _make_registry(service, snapshot_wait=0.1)
        planned = _start(registry, "1" * 32, source=str(source), target=str(target),
            options=service.read_setup_options())
        _wait_terminal(service._dispatcher, planned.session_id)
        _wait_terminal_snapshot(registry, planned.task_id, planned.session_id)
        _release_terminal(registry, planned.task_id, planned.session_id)

        settling, allow_settlement = Event(), Event()
        reconcile = service._reconcile_terminal_delivery

        def gated_reconcile(*args):
            # The repeated release now holds the lifecycle settlement claim.
            settling.set()
            assert allow_settlement.wait(5)
            return reconcile(*args)

        service._reconcile_terminal_delivery = gated_reconcile
        delivery = registry._terminal_delivery_locked(registry._tasks[planned.task_id])
        repeat = Thread(target=service.release_task_session,
            args=(planned.task_id, planned.session_id, delivery))
        repeat.start()
        try:
            assert settling.wait(5)
            with pytest.raises(TaskUnavailableError):
                registry.start_execution(planned.task_id, request_id=planned.request_id,
                    expected_revision=0, destructive_acknowledged=False,
                    command_id="2" * 32, wire_intent=("execute",))
        finally:
            allow_settlement.set()
            repeat.join(5)
        assert not repeat.is_alive()
        assert registry._tasks[planned.task_id].transition is False
        execution = registry.start_execution(planned.task_id, request_id=planned.request_id,
            expected_revision=0, destructive_acknowledged=False,
            command_id="3" * 32, wire_intent=("execute",))
        assert type(execution) is TaskStartView


def _released_real_plan(tmp_path, service):
    source, target = tmp_path / "source", tmp_path / "target"
    source.mkdir()
    target.mkdir()
    (source / "one.txt").write_text("plan bytes", encoding="utf-8")
    registry = _make_registry(service, snapshot_wait=0.1)
    planned = _start(registry, "1" * 32, source=str(source), target=str(target),
        options=service.read_setup_options())
    _wait_terminal(service._dispatcher, planned.session_id)
    _wait_terminal_snapshot(registry, planned.task_id, planned.session_id)
    _release_terminal(registry, planned.task_id, planned.session_id)
    return registry, planned, source


def test_plan_again_replay_meeting_a_pending_task_settlement_is_unavailable(tmp_path) -> None:
    """A failed close of the new task leaves its settlement pending at replay."""

    with NamiSyncService(tmp_path / "ledger.db", tmp_path / "history.db") as service:
        service.initialize_database_contracts()
        registry, planned, _ = _released_real_plan(tmp_path, service)
        wire_intent = ("plan-again", planned.task_id, None, None)
        again = registry.start_plan_again(planned.task_id, source_mount=None,
            target_mount=None, command_id="4" * 32, wire_intent=wire_intent)
        _wait_terminal(service._dispatcher, again.session_id)
        _wait_terminal_snapshot(registry, again.task_id, again.session_id)
        _release_terminal(registry, again.task_id, again.session_id)
        drop_details = service._drop_runtime_details

        def failing_drop(*_args):
            raise RuntimeError("cleanup fault after settlement confirmation")

        service._drop_runtime_details = failing_drop
        with pytest.raises(RuntimeError, match="cleanup fault"):
            registry.close_task(again.task_id, again.session_id)
        service._drop_runtime_details = drop_details
        association = service._lifecycle._sessions[again.session_id]
        assert association.settlement_target == "task"
        assert association.settlement_claim is None

        with pytest.raises(TaskUnavailableError):
            service.start_task_plan_again(planned.task_id, planned.request_id,
                source_mount=None, target_mount=None, command_id="4" * 32,
                signature=wire_intent, delivery_factory=lambda _task_id: None)
        # The registry retains its response, so the desktop replays it first.
        assert registry.start_plan_again(planned.task_id, source_mount=None,
            target_mount=None, command_id="4" * 32, wire_intent=wire_intent) == again
        assert registry.close_task(again.task_id, again.session_id) == TaskCloseView(
            again.task_id, again.session_id)


@pytest.mark.parametrize("flavour", ["setup-plan", "setup-inventory", "plan-again"])
def test_start_replay_with_changed_intent_is_an_intent_conflict(tmp_path, flavour) -> None:
    """A live start receipt refuses the same command id for another intent."""

    with NamiSyncService(tmp_path / "ledger.db", tmp_path / "history.db") as service:
        service.initialize_database_contracts()
        _, planned, source = _released_real_plan(tmp_path, service)
        changed = ("changed", flavour)
        with pytest.raises(TaskIntentConflictError):
            if flavour == "setup-plan":
                service.start_task_setup_plan(planned.task_id,
                    LocationCandidate.literal(str(source)), LocationCandidate.literal(str(source)),
                    service.read_setup_options(), command_id="1" * 32, signature=changed,
                    delivery_factory=lambda _task_id: None)
            elif flavour == "setup-inventory":
                service.start_task_setup_inventory(planned.task_id,
                    LocationCandidate.literal(str(source)), command_id="1" * 32,
                    signature=changed, delivery_factory=lambda _task_id: None)
            else:
                service.start_task_plan_again(planned.task_id, planned.request_id,
                    source_mount=None, target_mount=None, command_id="1" * 32,
                    signature=changed, delivery_factory=lambda _task_id: None)


def test_m1_7_execution_failure_before_attach_stays_raw_and_releases_the_plan() -> None:
    class Service(_Service):
        def start_task_execution(self, task_id, request_id, **kwargs):
            raise RuntimeError("claim refused before attach")

    service = Service()
    registry, _ = _registry(service)
    plan_start = _start(registry)
    _publish_terminal(registry, plan_start)
    _release_terminal(registry, plan_start.task_id, plan_start.session_id)

    with pytest.raises(RuntimeError, match="claim refused before attach"):
        registry.start_execution(
            plan_start.task_id,
            request_id=plan_start.request_id,
            expected_revision=0,
            destructive_acknowledged=False,
            command_id="5" * 32,
            wire_intent=(plan_start.task_id, plan_start.request_id, 0, False),
        )

    assert registry._tasks[plan_start.task_id].transition is False
    assert "5" * 32 not in registry._start_responses


@pytest.mark.parametrize("fault", ["attach", "read", "publish", "absent"])
def test_execution_rollback_completes_joiners_and_reconciles_original(monkeypatch, fault):
    joined = Event()
    opened = Event()
    calls = []

    class Service(_Service):
        def start_task_execution(self, task_id, request_id, **kwargs):
            calls.append(task_id)
            sink = kwargs["delivery_factory"](task_id)
            if fault != "absent":
                sink(replace(_event(1), session_id="b" * 32))
            opened.set()
            assert joined.wait(3)
            raise RuntimeError("lost start reply")

        def recover_task_execution(self, task_id, request_id, **kwargs):
            assert kwargs["command_id"] == "5" * 32
            if fault in {"read", "absent"} and not allow_recovery.is_set():
                raise RuntimeError("receipt read failed")
            if fault in {"attach", "absent"}:
                return None
            return TaskStartView(task_id, "c" * 32, "b" * 32)

    registry, _ = _registry(Service())
    plan = _start(registry)
    _publish_terminal(registry, plan)
    _release_terminal(registry, plan.task_id, plan.session_id)
    task = registry._tasks[plan.task_id]
    allow_recovery = Event()
    wait = registry._await_start_response

    def observe_join(entry):
        joined.set()
        return wait(entry)

    monkeypatch.setattr(registry, "_await_start_response", observe_join)
    if fault == "attach":
        def reject(*args, **kwargs):
            opened.set()
            assert joined.wait(3)
            raise ValueError("capture failed")
        monkeypatch.setattr(registry, "_capture_delivery", reject)
    if fault == "publish":
        publish = registry._publish_execution_start

        def interrupt(*args):
            if not allow_recovery.is_set():
                raise RuntimeError("publication unavailable")
            publish(*args)
        monkeypatch.setattr(registry, "_publish_execution_start", interrupt)

    def execute():
        return registry.start_execution(
            plan.task_id, request_id=plan.request_id, expected_revision=0,
            destructive_acknowledged=False, command_id="5" * 32, wire_intent=("execute",),
        )

    errors = []

    def caller():
        try:
            execute()
        except Exception as error:
            errors.append(error)

    owner = Thread(target=caller, daemon=True)
    joiner = Thread(target=caller, daemon=True)
    owner.start()
    assert opened.wait(3)
    joiner.start()
    owner.join(4)
    joiner.join(4)
    assert not owner.is_alive() and not joiner.is_alive()
    assert len(errors) == 2
    assert all(type(error) is RuntimeError and str(error) == "task start failed" for error in errors)
    assert errors[0] is not errors[1]
    allow_recovery.set()
    summary = registry.list_tasks().tasks[0]
    assert not task.transition
    if fault in {"attach", "absent"}:
        assert summary.session_id == plan.session_id and summary.session_released
        assert "5" * 32 not in registry._start_responses
    else:
        assert summary.session_id == "b" * 32
        assert execute().session_id == summary.session_id
        assert task.presentation_state.session_id == summary.session_id
    assert calls == [plan.task_id]


@pytest.mark.parametrize("action", ["release_terminal_session", "close_task"])
def test_prior_session_close_or_release_during_execution_recovery(action, monkeypatch):
    waiting = Event()
    refused = Event()

    class Service(_Service):
        def start_task_execution(self, task_id, request_id, **kwargs):
            worker.start()
            assert (waiting if action == "close_task" else refused).wait(3)
            kwargs["delivery_factory"](task_id)
            raise RuntimeError("lost reply")

        def recover_task_execution(self, *args, **kwargs):
            raise RuntimeError("receipt unavailable")

    registry, _ = _registry(Service())
    plan = _start(registry)
    _publish_terminal(registry, plan)
    _release_terminal(registry, plan.task_id, plan.session_id)
    revision = registry._tasks[plan.task_id].presentation_state.revision
    condition = registry._tasks[plan.task_id].condition
    wait = condition.wait

    def observe(timeout=None):
        waiting.set()
        return wait(timeout)

    def prior_session():
        if action == "close_task":
            with pytest.raises(TaskUnavailableError):
                registry.close_task(plan.task_id, plan.session_id)
        else:
            assert registry.release_terminal_session(plan.task_id, plan.session_id, revision) == (
                TaskSessionReleaseView(plan.task_id, plan.session_id)
            )
        refused.set()

    monkeypatch.setattr(condition, "wait", observe)
    worker = Thread(target=prior_session, daemon=True)
    with pytest.raises(RuntimeError, match="task start failed"):
        registry.start_execution(
            plan.task_id, request_id=plan.request_id, expected_revision=0,
            destructive_acknowledged=False, command_id="5" * 32, wire_intent=("execute",),
        )
    worker.join(3)
    assert refused.is_set()


def test_m1_7_execution_response_failure_recovers_admitted_receipt() -> None:
    class Service(_Service):
        admitted: TaskStartView | None = None

        def start_task_execution(self, task_id, request_id, **kwargs):
            sink = kwargs["delivery_factory"](task_id)
            self.admitted = TaskStartView(task_id, "c" * 32, "b" * 32)
            sink(replace(_event(1), session_id=self.admitted.session_id))
            raise RuntimeError("response was lost after admission")

        def recover_task_execution(self, *args, **kwargs):
            return self.admitted

    service = Service()
    registry, _ = _registry(service)
    plan_start = _start(registry)
    _publish_terminal(registry, plan_start)
    _release_terminal(registry, plan_start.task_id, plan_start.session_id)

    recovered = registry.start_execution(
        plan_start.task_id,
        request_id=plan_start.request_id,
        expected_revision=0,
        destructive_acknowledged=False,
        command_id="5" * 32,
        wire_intent=(plan_start.task_id, plan_start.request_id, 0, False),
    )
    summary = registry.list_tasks().tasks[0]

    assert recovered == service.admitted
    assert summary.session_id == recovered.session_id
    assert summary.session_released is False
    assert registry.start_execution(
        plan_start.task_id,
        request_id=plan_start.request_id,
        expected_revision=0,
        destructive_acknowledged=False,
        command_id="5" * 32,
        wire_intent=(plan_start.task_id, plan_start.request_id, 0, False),
    ) == recovered
    with pytest.raises(TaskIntentConflictError):
        registry.start_execution(
            plan_start.task_id,
            request_id="f" * 32,
            expected_revision=0,
            destructive_acknowledged=False,
            command_id="5" * 32,
            wire_intent=(plan_start.task_id, "f" * 32, 0, False),
        )


def test_operation_anchor_fences_session_and_view_without_reading_execution() -> None:
    registry, service, planned, execution = _start_execution_overlay()
    summary = registry.open_plan_view(planned.task_id)
    revision = summary["view_revision"]
    before_tasks = registry.list_tasks()
    before_reads = list(service.execution_reads)
    payload = {"expected_revision": revision, "operation_id": service.operation_id}
    assert registry.get_plan_operation_anchor(
        planned.task_id, session_id=execution.session_id, **payload,
    ) == {
        "disposition": "current", "view_revision": revision,
        "node_id": "node-" + "2" * 32, "index": 0,
    }
    conflict = {"disposition": "conflict", "view_revision": revision,
                "node_id": None, "index": None}
    assert registry.get_plan_operation_anchor(
        planned.task_id, session_id=planned.session_id, **payload,
    ) == conflict
    assert registry.get_plan_operation_anchor(
        planned.task_id, session_id=execution.session_id,
        expected_revision=revision + 1, operation_id=service.operation_id,
    ) == conflict
    assert registry.list_tasks() == before_tasks
    assert service.execution_reads == before_reads


def test_m1_7_close_first_fences_plan_consumers_and_execution() -> None:
    class Service(_Service):
        def __init__(self) -> None:
            super().__init__()
            self.close_entered = Event()
            self.allow_close = Event()

        def close_task(self, task_id, session_id, delivery, detach):
            self.lifecycle_calls.append(("close_task", task_id, session_id, delivery))
            self.close_entered.set()
            assert self.allow_close.wait(2)
            detach()
            return TaskCloseView(task_id, session_id)

    service = Service()
    registry, _ = _registry(service)
    plan_start = _start(registry)
    _publish_terminal(registry, plan_start)
    _release_terminal(registry, plan_start.task_id, plan_start.session_id)
    opened = registry.open_plan_view(plan_start.task_id)
    close_results: list[TaskCloseView] = []
    close_errors: list[BaseException] = []

    def close_plan() -> None:
        try:
            close_results.append(
                registry.close_task(plan_start.task_id, plan_start.session_id)
            )
        except BaseException as error:
            close_errors.append(error)

    close_thread = Thread(target=close_plan)
    close_thread.start()
    assert service.close_entered.wait(1)

    plan_calls = (
        lambda: registry.open_plan_view(plan_start.task_id),
        lambda: registry.update_plan_view(
            plan_start.task_id,
            expected_revision=opened["view_revision"],
            search_query="",
            filters=frozenset(),
            sort_column=PlanSortColumn.PATH,
            sort_direction=SortDirection.ASCENDING,
            collapse_node_id=None,
            collapsed=None,
        ),
        lambda: registry.get_plan_window(
            plan_start.task_id,
            expected_revision=opened["view_revision"],
            offset=0,
            limit=1,
        ),
        lambda: registry.get_plan_anchor(
            plan_start.task_id,
            expected_revision=opened["view_revision"],
            node_id="node-" + "1" * 32,
        ),
        lambda: registry.get_plan_operation_anchor(
            plan_start.task_id,
            session_id=plan_start.session_id,
            expected_revision=opened["view_revision"],
            operation_id="9" * 32,
        ),
        lambda: registry.mutate_plan_selection(
            plan_start.task_id,
            expected_revision=0,
            expected_view_revision=opened["view_revision"],
            node_id="node-" + "1" * 32,
            selected=False,
            command_id="6" * 32,
        ),
        lambda: registry.start_execution(
            plan_start.task_id,
            request_id=plan_start.request_id,
            expected_revision=0,
            destructive_acknowledged=False,
            command_id="5" * 32,
            wire_intent=(plan_start.task_id, plan_start.request_id, 0, False),
        ),
    )
    for call in plan_calls:
        with pytest.raises(TaskUnavailableError):
            call()

    service.allow_close.set()
    close_thread.join(2)
    assert not close_thread.is_alive()
    assert close_errors == []
    assert close_results == [TaskCloseView(plan_start.task_id, plan_start.session_id)]
    assert not any(call[0] == "task-execution" for call in service.start_calls)


def test_m1_7_reserved_execution_wins_before_close(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Service(_Service):
        def __init__(self) -> None:
            super().__init__()
            self.execution_entered = Event()
            self.allow_execution = Event()

        def start_task_execution(self, *args, **kwargs):
            self.execution_entered.set()
            assert self.allow_execution.wait(2)
            return super().start_task_execution(*args, **kwargs)

    service = Service()
    registry, _ = _registry(service)
    plan_start = _start(registry)
    _publish_terminal(registry, plan_start)
    _release_terminal(registry, plan_start.task_id, plan_start.session_id)
    task = registry._tasks[plan_start.task_id]
    close_waiting = Event()
    condition_type = type(task.condition)
    original_wait = condition_type.wait

    def observe_wait(condition, timeout=None):
        if condition is task.condition and current_thread().name == "plan-close":
            close_waiting.set()
        return original_wait(condition, timeout)

    monkeypatch.setattr(condition_type, "wait", observe_wait)
    execution_results: list[TaskStartView] = []
    execution_errors: list[BaseException] = []
    close_errors: list[BaseException] = []

    def execute() -> None:
        try:
            execution_results.append(
                registry.start_execution(
                    plan_start.task_id,
                    request_id=plan_start.request_id,
                    expected_revision=0,
                    destructive_acknowledged=False,
                    command_id="5" * 32,
                    wire_intent=(plan_start.task_id, plan_start.request_id, 0, False),
                )
            )
        except BaseException as error:
            execution_errors.append(error)

    def close_plan() -> None:
        try:
            registry.close_task(plan_start.task_id, plan_start.session_id)
        except BaseException as error:
            close_errors.append(error)

    execution_thread = Thread(target=execute)
    execution_thread.start()
    assert service.execution_entered.wait(1)
    close_thread = Thread(target=close_plan, name="plan-close")
    close_thread.start()
    assert close_waiting.wait(1)

    service.allow_execution.set()
    execution_thread.join(2)
    close_thread.join(2)

    assert not execution_thread.is_alive()
    assert not close_thread.is_alive()
    assert execution_errors == []
    assert execution_results == [
        TaskStartView(plan_start.task_id, "c" * 32, "b" * 32)
    ]
    assert len(close_errors) == 1
    assert isinstance(close_errors[0], TaskUnavailableError)
    assert not any(call[0] == "close_task" for call in service.lifecycle_calls)


def test_m1_7_close_first_refuses_fresh_plan_again_without_new_work() -> None:
    class Service(_Service):
        def start_task_plan_again(self, *args, **kwargs):
            self.start_calls.append(("plan-again", args, kwargs))
            raise AssertionError("retired Plan again reached the lifecycle")

    service = Service()
    registry, _ = _registry(service)
    plan_start = _start(registry)
    _publish_terminal(registry, plan_start)
    _release_terminal(registry, plan_start.task_id, plan_start.session_id)
    close_entered = Event()
    allow_close = Event()
    original_close = service.close_task

    def close_task(task_id, session_id, delivery, detach):
        close_entered.set()
        assert allow_close.wait(2)
        return original_close(task_id, session_id, delivery, detach)

    service.close_task = close_task
    close_results = []
    close_thread = Thread(
        target=lambda: close_results.append(
            registry.close_task(plan_start.task_id, plan_start.session_id)
        )
    )
    close_thread.start()
    assert close_entered.wait(1)

    with pytest.raises(TaskUnavailableError):
        registry.start_plan_again(
            plan_start.task_id,
            source_mount=None,
            target_mount=None,
            command_id="7" * 32,
            wire_intent=(plan_start.task_id, None, None),
        )
    assert registry._provisional == {}
    assert not any(call[0] == "plan-again" for call in service.start_calls)

    allow_close.set()
    close_thread.join(2)
    assert not close_thread.is_alive()
    assert close_results == [TaskCloseView(plan_start.task_id, plan_start.session_id)]


@pytest.mark.parametrize("fail_plan_again", (False, True))
def test_m1_7_plan_again_reservation_settles_before_close(
    monkeypatch: pytest.MonkeyPatch,
    fail_plan_again: bool,
) -> None:
    class Service(_Service):
        def __init__(self) -> None:
            super().__init__()
            self.plan_again_entered = Event()
            self.allow_plan_again = Event()

        def start_task_plan_again(
            self,
            old_task_id,
            request_id,
            *,
            command_id,
            delivery_factory,
            **_kwargs,
        ):
            self.start_calls.append(("plan-again", old_task_id, request_id))
            self.plan_again_entered.set()
            assert self.allow_plan_again.wait(2)
            if fail_plan_again:
                delivery_factory("task-" + "d" * 32)
                raise RuntimeError("Plan again failed")
            task_id = "task-" + "d" * 32
            sink = delivery_factory(task_id)
            session_id = "e" * 32
            sink(replace(_event(1), session_id=session_id))
            return TaskStartView(task_id, "f" * 32, session_id)

    service = Service()
    registry, _ = _registry(service)
    plan_start = _start(registry)
    _publish_terminal(registry, plan_start)
    _release_terminal(registry, plan_start.task_id, plan_start.session_id)
    old = registry._tasks[plan_start.task_id]
    close_waiting = Event()
    condition_type = type(old.condition)
    original_wait = condition_type.wait

    def observe_wait(condition, timeout=None):
        if condition is old.condition and current_thread().name == "plan-again-close":
            close_waiting.set()
        return original_wait(condition, timeout)

    monkeypatch.setattr(condition_type, "wait", observe_wait)
    plan_results = []
    plan_errors: list[BaseException] = []
    close_results = []

    def plan_again() -> None:
        try:
            plan_results.append(
                registry.start_plan_again(
                    plan_start.task_id,
                    source_mount=None,
                    target_mount=None,
                    command_id="7" * 32,
                    wire_intent=(plan_start.task_id, None, None),
                )
            )
        except BaseException as error:
            plan_errors.append(error)

    plan_thread = Thread(target=plan_again)
    close_thread = Thread(
        target=lambda: close_results.append(
            registry.close_task(plan_start.task_id, plan_start.session_id)
        ),
        name="plan-again-close",
    )
    plan_thread.start()
    assert service.plan_again_entered.wait(1)
    close_thread.start()
    assert close_waiting.wait(1)

    service.allow_plan_again.set()
    plan_thread.join(2)
    close_thread.join(2)

    assert not plan_thread.is_alive()
    assert not close_thread.is_alive()
    assert close_results == [TaskCloseView(plan_start.task_id, plan_start.session_id)]
    if fail_plan_again:
        assert len(plan_errors) == 1
        assert isinstance(plan_errors[0], RuntimeError)
        assert plan_results == []
        assert registry._provisional == {}
    else:
        assert plan_errors == []
        assert plan_results == [
            TaskStartView("task-" + "d" * 32, "f" * 32, "e" * 32)
        ]


def test_m1_7_exact_plan_again_replays_after_source_task_close() -> None:
    class Service(_Service):
        def start_task_plan_again(
            self,
            old_task_id,
            request_id,
            *,
            delivery_factory,
            **_kwargs,
        ):
            self.start_calls.append(("plan-again", old_task_id, request_id))
            task_id = "task-" + "d" * 32
            sink = delivery_factory(task_id)
            session_id = "e" * 32
            sink(replace(_event(1), session_id=session_id))
            return TaskStartView(task_id, "f" * 32, session_id)

    service = Service()
    registry, _ = _registry(service)
    plan_start = _start(registry)
    _publish_terminal(registry, plan_start)
    _release_terminal(registry, plan_start.task_id, plan_start.session_id)
    wire_intent = (plan_start.task_id, None, None)
    admitted = registry.start_plan_again(
        plan_start.task_id,
        source_mount=None,
        target_mount=None,
        command_id="7" * 32,
        wire_intent=wire_intent,
    )
    registry.close_task(plan_start.task_id, plan_start.session_id)

    replay = registry.start_plan_again(
        plan_start.task_id,
        source_mount=None,
        target_mount=None,
        command_id="7" * 32,
        wire_intent=wire_intent,
    )

    assert replay == admitted
    assert [call[0] for call in service.start_calls].count("plan-again") == 1


def _execute_setup_task(registry, service, root: Path, index: int, ids) -> tuple[TaskStartView, TaskStartView]:
    source, target = root / f"source-{index}", root / f"target-{index}"
    source.mkdir()
    target.mkdir()
    (source / "one.txt").write_bytes(b"x")
    shell = registry.create_task_shell(next(ids))
    planned = registry.start_setup_plan(
        shell.task_id, LocationCandidate.literal(str(source)), LocationCandidate.literal(str(target)),
        replace(service.read_setup_options(), verify_after_execute=False),
        command_id=next(ids), wire_intent=("setup-plan", index))
    _wait_terminal(service._dispatcher, planned.session_id)
    _wait_terminal_snapshot(registry, planned.task_id, planned.session_id)
    _release_terminal(registry, planned.task_id, planned.session_id)
    execution = registry.start_execution(
        planned.task_id, request_id=planned.request_id, expected_revision=0,
        destructive_acknowledged=False, command_id=next(ids), wire_intent=("execute", index))
    _wait_terminal(service._dispatcher, execution.session_id)
    _wait_terminal_snapshot(registry, planned.task_id, execution.session_id)
    _release_terminal(registry, planned.task_id, execution.session_id)
    return planned, execution


def test_executed_sync_tasks_leave_inventory_command_capacity_free(tmp_path: Path) -> None:
    ids = iter(f"{index:032x}" for index in range(1000, 100000))
    with NamiSyncService(tmp_path / "ledger.db", tmp_path / "history.db") as service:
        service.initialize_database_contracts()
        registry = _make_registry(service, snapshot_wait=0.1)
        executed = [_execute_setup_task(registry, service, tmp_path, index, ids) for index in range(26)]
        assert len(registry._start_responses) == 52

        planned, execution = executed[0]
        view = registry.open_inventory_view(planned.task_id)
        refreshed = registry.refresh_inventory(
            planned.task_id, execution.request_id, expected_revision=view["view_revision"],
            node_id=None, command_id=next(ids), wire_intent=("refresh",))
        assert refreshed.task_id == planned.task_id
        _wait_terminal(service._dispatcher, refreshed.session_id)


def test_inventory_capacity_frees_only_by_closing_a_task_that_used_inventory(tmp_path: Path) -> None:
    # The capacity message tells the user to close a task that used Refresh,
    # Verify, Baseline or missing visibility; a task without such entries
    # holds none, so closing it frees nothing.
    ids = iter(f"{index:032x}" for index in range(1000, 100000))

    def refresh(registry, service, task_id: str, request_id: str) -> TaskStartView:
        view = registry.open_inventory_view(task_id)
        started = registry.refresh_inventory(
            task_id, request_id, expected_revision=view["view_revision"], node_id=None,
            command_id=next(ids), wire_intent=("refresh", next(ids)))
        # Each Refresh independently queues for cross-worker volume custody.
        _wait_terminal(service._dispatcher, started.session_id)
        _wait_terminal_snapshot(registry, task_id, started.session_id)
        _release_terminal(registry, task_id, started.session_id)
        return started

    with NamiSyncService(tmp_path / "ledger.db", tmp_path / "history.db") as service:
        service.initialize_database_contracts()
        registry = _make_registry(service, snapshot_wait=0.1)
        (used, used_execution), (idle, _), (other, other_execution) = [
            _execute_setup_task(registry, service, tmp_path, index, ids) for index in range(3)]
        request_id = used_execution.request_id
        for _ in range(drain_module._INVENTORY_COMMAND_CAPACITY):
            request_id = refresh(registry, service, used.task_id, request_id).request_id
        with registry._condition:
            assert registry._inventory_command_count_locked() == drain_module._INVENTORY_COMMAND_CAPACITY
        with pytest.raises(drain_module.InventoryCommandCapacityError):
            refresh(registry, service, other.task_id, other_execution.request_id)

        registry.close_task(idle.task_id, registry._tasks[idle.task_id].session_id)
        with registry._condition:
            assert registry._inventory_command_count_locked() == drain_module._INVENTORY_COMMAND_CAPACITY
        with pytest.raises(drain_module.InventoryCommandCapacityError):
            refresh(registry, service, other.task_id, other_execution.request_id)

        registry.close_task(used.task_id, registry._tasks[used.task_id].session_id)
        with registry._condition:
            assert registry._inventory_command_count_locked() == 0
        assert refresh(registry, service, other.task_id, other_execution.request_id).task_id == other.task_id


def test_start_response_population_bound_pins_304() -> None:
    # Two task start and execution entries per task plus the inventory pool. A
    # replacement takes one of the same slots, so it adds none.
    assert 2 * TASK_EFFECT_CAPACITY + drain_module._INVENTORY_COMMAND_CAPACITY == 304


def test_sync_start_entries_stay_within_two_per_task_at_the_task_cap(tmp_path: Path) -> None:
    capacity = 3
    ids = iter(f"{index:032x}" for index in range(1000, 100000))
    with NamiSyncService(tmp_path / "ledger.db", tmp_path / "history.db") as service:
        service.initialize_database_contracts()
        # One slot more than the ordinary tasks fill is kept for a replacement.
        service._lifecycle = TaskLifecycle(task_capacity=capacity + 1)
        registry = _make_registry(service, snapshot_wait=0.1)
        executed = [
            _execute_setup_task(registry, service, tmp_path, index, ids)
            for index in range(capacity - 1)
        ]
        planned, execution = executed[0]
        with pytest.raises(TaskUnavailableError):
            registry.start_execution(
                planned.task_id, request_id=planned.request_id, expected_revision=0,
                destructive_acknowledged=False, command_id=next(ids), wire_intent=("execute-again",))
        again_command = next(ids)
        again = registry.start_plan_again(
            planned.task_id, source_mount=None, target_mount=None,
            command_id=again_command, wire_intent=("plan-again",))
        _wait_terminal(service._dispatcher, again.session_id)
        _wait_terminal_snapshot(registry, again.task_id, again.session_id)
        _release_terminal(registry, again.task_id, again.session_id)
        again_execution = registry.start_execution(
            again.task_id, request_id=again.request_id, expected_revision=0,
            destructive_acknowledged=False, command_id=next(ids), wire_intent=("execute-plan-again",))
        _wait_terminal(service._dispatcher, again_execution.session_id)

        with pytest.raises(TaskSlotReservedError):
            registry.create_task_shell(next(ids))
        with pytest.raises(TaskSlotReservedError):
            registry.start_plan_again(
                planned.task_id, source_mount=None, target_mount=None,
                command_id=next(ids), wire_intent=("plan-again-at-cap",))
        assert registry.replay_start(again_command, ("plan-again",)) == again
        assert len(registry._tasks) == capacity
        assert all(len(task.start_response_ids) == 2 for task in registry._tasks.values())
        assert set(registry._start_responses) == set().union(
            *(task.start_response_ids for task in registry._tasks.values()))
        assert len(registry._start_responses) == 2 * capacity
        with registry._condition:
            assert registry._inventory_command_count_locked() == 0

        view = registry.open_inventory_view(planned.task_id)
        refreshed = registry.refresh_inventory(
            planned.task_id, execution.request_id, expected_revision=view["view_revision"],
            node_id=None, command_id=next(ids), wire_intent=("refresh-at-cap",))
        _wait_terminal(service._dispatcher, refreshed.session_id)
        with registry._condition:
            assert registry._inventory_command_count_locked() == 1
