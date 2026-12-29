from __future__ import annotations
from namisync.workflows import RecallSummary

import os
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from shutil import copy2
from threading import Event, Lock, Thread
from time import monotonic, sleep
from types import SimpleNamespace
from weakref import ref

import pytest

import namisync.interfaces.service as service_module
import namisync.workflows.sync as sync_workflow_module
import namisync.workflows.selection as selection_module
from namisync.core.integrity import RecordDisposition
from namisync.core.models import EntryKind, ScanWarning, ScanWarningCode, VolumeId
from namisync.core.pathing import to_extended_length_path
from namisync.core.planning import (
    BlockedReason, DeletionPolicy, FilterSet, OperationKind, OperationReason,
    PreservationPolicy, SyncOptions,
)
from namisync.core.preflight import Verdict
from namisync.core.session import OperationResult, SessionId, SessionRecord, SessionState
from namisync.db.repositories import InventoryPresence, InventorySnapshot
from namisync.dispatcher import SessionNotFound
from namisync.interfaces.service import (
    CommandIdConflictError,
    ExecutionAdmissionView,
    ExecutionSession,
    NamiSyncService,
    SyncPathInputError,
)
from namisync.interfaces.task_port import (
    TaskStartOutcome, TaskTerminalDelivery,
)
from namisync.interfaces.task_lifecycle import (
    LifecycleAssociationError,
    TaskLifecycle,
)
from namisync.workflows.node_tree import (
    NodeTreeKind,
    NodeTreeMember,
    build_node_tree,
)
from namisync.workflows import (
    InventoryRequest, InventoryDetails,
    LocationBinding, LocationCandidate, LocationCandidateResult,
    LocationCandidateState, PlanRequest, VolumeResolution,
    VolumeResolutionState,
)
from namisync.workflows.models import PlanArtifact
from namisync.workflows.views import (
    PreservationSettingsView, SetupOptionsView, session_record_view,
)

from _service_fixtures import make_service
from _db_fixtures import NOW, file_stat, operation, plan


REQUEST_ID = f"{1:032x}"
PLAN_SESSION_ID = f"{90_001:032x}"


def _opaque_id(value: int) -> str:
    return f"{value:032x}"


def _install_plan_effect(
    lifecycle: TaskLifecycle,
    request_id: str,
    session_id: str,
) -> None:
    admission = lifecycle.begin_admission(
        "plan",
        None,
        (),
    )
    lifecycle.attach_session(admission, session_id)
    lifecycle.publish_start(admission, session_id, request_id)


def _artifact(plan_value):
    return SimpleNamespace(
        plan=plan_value,
        request=SimpleNamespace(verify_after_execute=False),
        verdict=Verdict(True, (), SimpleNamespace()),
    )


def _projection_artifact(plan_value) -> PlanArtifact:
    return PlanArtifact(
        PlanRequest(
            REQUEST_ID,
            plan_value.source_root.path,
            plan_value.target_root.path,
        ),
        SimpleNamespace(warnings=(), directories=(), files=(), unsupported=()),
        SimpleNamespace(warnings=(), directories=(), files=(), unsupported=()),
        plan_value,
        Verdict(True, (), SimpleNamespace()),
    )


class _PlanRuntime:
    def __init__(self, artifact) -> None:
        self.artifact = artifact
        self.commits: list[tuple[str, bool, frozenset[str]]] = []
        self.selection_decisions: list[object] = []

    def get_plan(self, request_id: str):
        return self.artifact

    def get_plan_review(
        self,
        request_id: str,
        *,
        user_deselected: frozenset[str] = frozenset(),
        expected_artifact=None,
        selection_decision=None,
    ):
        if expected_artifact is not None and expected_artifact is not self.artifact:
            raise ValueError("plan changed before review projection")
        return SimpleNamespace(user_deselected=user_deselected, decision=selection_decision)

    def commit_plan(
        self,
        request_id: str,
        *,
        verify_after_execute: bool = False,
        user_deselected: frozenset[str] = frozenset(),
        expected_artifact=None,
        selection_decision=None,
        expected_token=None,
    ):
        assert expected_artifact is self.artifact
        assert selection_decision is not None
        assert selection_decision.selection
        self.selection_decisions.append(selection_decision)
        self.commits.append(
            (request_id, verify_after_execute, user_deselected)
        )
        return SimpleNamespace(
            execution_set=SimpleNamespace(
                run_id=f"{len(self.commits):032x}",
            )
        )


class _Dispatcher:
    def __init__(self) -> None:
        self.submissions: list[tuple[str, object]] = []
        self.closed: list[str] = []

    def submit(self, kind: str, request: object, *, attach=None) -> str:
        self.submissions.append((kind, request))
        session_id = _opaque_id(91_000 + len(self.submissions))
        if attach is not None:
            attach(session_id, SimpleNamespace(close=lambda: None))
        return session_id

    def close(self, session_id: str) -> None:
        self.closed.append(session_id)


def _service(runtime, dispatcher=None) -> NamiSyncService:
    if not hasattr(runtime, "drop_execution_details"):
        runtime.drop_execution_details = lambda _run_id: None
    if not hasattr(runtime, "drop_inventory_details"):
        runtime.drop_inventory_details = lambda _request_id: None
    if not hasattr(runtime, "close"):
        runtime.close = lambda: None
    service = make_service(
        runtime=runtime,
        dispatcher=dispatcher or _Dispatcher(),
        observer=SimpleNamespace(
            adopt=lambda _session_id, _sink, _stream: None,
            release=lambda _session_id: None,
            close=lambda: None,
        ),
    )
    if isinstance(runtime, _PlanRuntime):
        _install_plan_effect(
            service._lifecycle,
            REQUEST_ID,
            PLAN_SESSION_ID,
        )
    return service


def _released_task_plan_service(runtime, dispatcher=None):
    service = _service(runtime, dispatcher)
    lifecycle = TaskLifecycle()
    service._lifecycle = lifecycle
    plan_command = _opaque_id(90_010)
    signature = ("source", "target", None)
    task = lifecycle.begin_task_start(plan_command, signature)
    admission = lifecycle.begin_admission(
        "task-plan",
        plan_command,
        signature,
        task_id=task.task_id,
    )
    lifecycle.attach_session(admission, PLAN_SESSION_ID)
    _association, receipt = lifecycle.publish_start(
        admission,
        PLAN_SESSION_ID,
        REQUEST_ID,
    )
    settlement = lifecycle.begin_settlement(
        PLAN_SESSION_ID,
        task_id=task.task_id,
        close_task=False,
    )
    work = lifecycle.confirm_settlement(
        settlement,
        terminal_digest=b"p" * 32,
        dispatcher_truth_observed=True,
    )
    lifecycle.complete_settlement(work)
    return service, task.task_id, plan_command, signature, receipt


def _inventory_row(
    row_id: str,
    path: str,
    *,
    kind: EntryKind = EntryKind.FILE,
    presence: InventoryPresence = InventoryPresence.PRESENT,
) -> InventorySnapshot:
    return InventorySnapshot(
        row_id=row_id,
        location_id=7,
        rel_path=path,
        rel_path_key=path.upper(),
        entry_kind=kind,
        presence=presence,
        observed=file_stat(),
        attestation=None,
        last_observed_at=NOW,
        last_verified_at=None,
        scope_token="scope",
        missing_since=NOW if presence is InventoryPresence.MISSING else None,
        acknowledged_at=None,
        reappeared_at=None,
        unsupported_reason=None,
        hardlink_group=None,
    )


def test_br_g_13_replan_discards_selection_even_with_identical_operation_ids() -> None:
    copied = operation(
        OperationKind.UPDATE,
        source=file_stat(),
        target=file_stat(identity_index=2),
        intended=file_stat(),
    )
    plan_value = plan((copied,))
    runtime = _PlanRuntime(_artifact(plan_value))
    service = _service(runtime)

    initial = service.preview_selection(REQUEST_ID)
    changed = service.mutate_selection(
        REQUEST_ID,
        0,
        deselect=(str(copied.op_id),),
        command_id=_opaque_id(101),
    ).preview
    runtime.artifact = _artifact(plan_value)
    replanned = service.preview_selection(REQUEST_ID)
    replayed = service.mutate_selection(
        REQUEST_ID,
        0,
        deselect=(str(copied.op_id),),
        command_id=_opaque_id(101),
    )
    stale_mutation = service.mutate_selection(
        REQUEST_ID,
        changed.revision,
        deselect=(str(copied.op_id),),
        command_id=_opaque_id(102),
    )
    stale_execution = service.start_execution(
        REQUEST_ID,
        expected_revision=changed.revision,
        destructive_acknowledged=True,
    )

    assert changed.revision == 1
    assert changed.selection_digest != initial.selection_digest
    assert replanned.revision > changed.revision
    assert replanned.user_deselected == ()
    assert replanned.selection_digest == initial.selection_digest
    with pytest.raises(ValueError, match="selection changed"):
        service.get_plan_review(REQUEST_ID, expected_revision=initial.revision)
    with pytest.raises(ValueError, match="selection changed"):
        service.issue_commit_token(REQUEST_ID, expected_revision=initial.revision)
    assert replayed.disposition == "noop"
    assert replayed.preview.user_deselected == ()
    assert stale_mutation.disposition == "conflict"
    assert isinstance(stale_execution, ExecutionAdmissionView)
    assert stale_execution.disposition == "conflict"
    assert runtime.commits == []


def test_unchanged_selection_request_cannot_preview_a_replacement() -> None:
    value = plan((operation(OperationKind.COPY, source=file_stat()),))
    runtime = _PlanRuntime(_artifact(value))
    service = _service(runtime)

    def replace_after_resolution(request_id, request, **kwargs):
        deselect = selection_module.resolve_selection_request(runtime.artifact.plan, request)
        assert not deselect
        runtime.artifact = _artifact(value)
        return deselect

    runtime.resolve_selection = replace_after_resolution
    with pytest.raises(ValueError, match="conflict"):
        service.apply_selection_request(
            REQUEST_ID, selection_module.SelectionRequest(select_kinds=frozenset({"copy"})),
        )


def test_br_g_13_mutation_racing_replan_returns_the_current_artifact() -> None:
    copied = operation(OperationKind.COPY, source=file_stat())
    plan_value = plan((copied,))
    first_artifact = _artifact(plan_value)
    runtime = _PlanRuntime(first_artifact)
    service = _service(runtime)
    service.preview_selection(REQUEST_ID)
    entered = Event()
    release = Event()
    original_resolve = service._resolve_plan_selection_ids

    def delayed_resolve(request_id, current_plan, identifiers):
        entered.set()
        assert release.wait(2)
        return original_resolve(request_id, current_plan, identifiers)

    service._resolve_plan_selection_ids = delayed_resolve
    responses: list[object] = []
    errors: list[Exception] = []

    def mutate() -> None:
        try:
            responses.append(
                service.mutate_selection(
                    REQUEST_ID,
                    0,
                    deselect=(str(copied.op_id),),
                    command_id=_opaque_id(103),
                )
            )
        except Exception as error:
            errors.append(error)

    worker = Thread(target=mutate)
    worker.start()
    assert entered.wait(1)
    runtime.artifact = _artifact(plan_value)
    release.set()
    worker.join(2)

    assert not worker.is_alive()
    assert errors == []
    response = responses[0]
    assert response.disposition == "conflict"
    assert response.preview.revision == 2
    assert response.preview.user_deselected == ()


def test_br_g_13_review_projection_is_bound_to_the_selected_plan_artifact() -> None:
    copied = operation(OperationKind.COPY, source=file_stat())
    runtime = _PlanRuntime(_artifact(plan((copied,))))
    service = _service(runtime)
    service.mutate_selection(
        REQUEST_ID,
        0,
        deselect=(str(copied.op_id),),
    )

    original_get_plan_review = runtime.get_plan_review

    def replan_before_projection(request_id: str, **kwargs):
        runtime.artifact = _artifact(plan((copied,)))
        return original_get_plan_review(request_id, **kwargs)

    runtime.get_plan_review = replan_before_projection

    with pytest.raises(ValueError, match="plan changed before review"):
        service.get_plan_review(REQUEST_ID)


def test_br_g_11_service_executes_nonempty_noop_plan_as_all_noop(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    target.mkdir()
    (source / "same.bin").write_bytes(b"same")
    copy2(source / "same.bin", target / "same.bin")
    service = NamiSyncService(
        tmp_path / "ledger.db",
        tmp_path / "history.db",
    )

    def terminal(session_id: str):
        deadline = monotonic() + 3
        while monotonic() < deadline:
            record = service.get_session(session_id)
            if record.result is not None:
                return record
            sleep(0.01)
        raise AssertionError("session did not finish")

    try:
        planned = service.start_plan(str(source), str(target))
        assert terminal(planned.session_id).state == "completed"
        review = service.get_plan_review(planned.request_id)
        assert review.operations
        assert {item.kind for item in review.operations} == {"noop"}

        started = service.start_execution(planned.request_id)
        assert isinstance(started, ExecutionSession)
        completed = terminal(started.session_id)

        assert completed.result is not None
        assert completed.result.headline == "all-noop"
        retained = service._dispatcher.get(started.session_id)
        assert retained.result is not None
        assert retained.result.items
    finally:
        service.close()


@pytest.mark.skipif(os.name != "nt", reason="Windows extended-length paths")
def test_service_plan_entry_accepts_deep_roots_and_retains_logical_paths(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "source-root" / ("s" * 90) / ("t" * 90)
    target = tmp_path / "target-root" / ("u" * 90) / ("v" * 90)
    assert len(str(source)) > 260
    assert len(str(target)) > 260
    os.makedirs(to_extended_length_path(str(source)))
    os.makedirs(to_extended_length_path(str(target)))
    with open(
        to_extended_length_path(str(source / "payload.bin")), "wb"
    ) as stream:
        stream.write(b"service entry long path")
    converted: list[str] = []
    real_convert = sync_workflow_module.to_extended_length_path

    def recording_convert(path: str) -> str:
        native = real_convert(path)
        converted.append(native)
        return native

    monkeypatch.setattr(
        sync_workflow_module,
        "to_extended_length_path",
        recording_convert,
    )

    service = NamiSyncService(
        tmp_path / "ledger.db",
        tmp_path / "history.db",
    )
    try:
        planned = service.start_plan(str(source), str(target))
        deadline = monotonic() + 3
        while monotonic() < deadline:
            record = service.get_session(planned.session_id)
            if record.result is not None:
                break
            sleep(0.01)
        else:
            raise AssertionError("plan session did not finish")

        assert record.state == "completed"
        artifact = service._runtime.get_plan(planned.request_id)
        assert artifact is not None
        assert artifact.plan.source_root.path == str(source)
        assert artifact.plan.target_root.path == str(target)
        assert not artifact.plan.source_root.path.startswith("\\\\?\\")
        assert not artifact.plan.target_root.path.startswith("\\\\?\\")
        assert to_extended_length_path(str(source)) in converted
        assert to_extended_length_path(str(target)) in converted
    finally:
        service.close()


@pytest.mark.skipif(os.name != "nt", reason="Windows extended-length paths")
def test_service_missing_deep_root_error_does_not_expose_native_prefix(
    tmp_path: Path,
) -> None:
    source = (
        tmp_path / "missing-source" / ("s" * 90) / ("t" * 90)
    )
    target = tmp_path / "target-root" / ("u" * 90) / ("v" * 90)
    assert len(str(source)) > 260
    assert len(str(target)) > 260
    os.makedirs(to_extended_length_path(str(target)))
    service = NamiSyncService(
        tmp_path / "ledger.db",
        tmp_path / "history.db",
    )
    try:
        with pytest.raises(SyncPathInputError) as captured:
            service.start_plan(str(source), str(target))
    finally:
        service.close()

    detail = str(captured.value)
    assert "missing-source" in detail
    assert "\\\\?\\" not in detail


def test_service_path_refusal_releases_the_validation_error_graph(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class PrivatePayload:
        __slots__ = ("__weakref__",)

    payload_references: list[object] = []
    validation_errors: list[ValueError] = []

    def refuse_paths(source: str, target: str) -> tuple[Path, Path]:
        del source, target
        frame_payload = PrivatePayload()
        cause_payload = PrivatePayload()
        payload_references.extend((ref(frame_payload), ref(cause_payload)))
        cause = OSError("private native cause")
        cause.payload = cause_payload
        error = ValueError("private invalid root")
        validation_errors.append(error)
        raise error from cause

    service = _service(SimpleNamespace())
    monkeypatch.setattr(service._runtime, "admit_plan_locations", refuse_paths)

    with pytest.raises(SyncPathInputError) as captured:
        service.start_plan("source", "target")

    assert str(captured.value) == "private invalid root"
    assert captured.value.__cause__ is None
    assert captured.value.__context__ is None
    assert validation_errors[0].__traceback__ is None
    assert validation_errors[0].__cause__ is None
    assert validation_errors[0].__context__ is None
    assert payload_references
    assert all(reference() is None for reference in payload_references)


def test_br_g_11_service_refuses_an_all_skipped_selection_before_admission() -> None:
    copied = operation(OperationKind.COPY, source=file_stat())
    dispatcher = _Dispatcher()
    service = _service(
        _PlanRuntime(_artifact(plan((copied,)))),
        dispatcher,
    )
    service.mutate_selection(
        REQUEST_ID,
        0,
        deselect=(str(copied.op_id),),
    )

    with pytest.raises(ValueError, match="Nothing is selected"):
        service.start_execution(REQUEST_ID, expected_revision=1)
    assert dispatcher.submissions == []


def test_br_g_14_revision_conflict_noop_and_digest_cycle_are_distinct() -> None:
    copied = operation(OperationKind.COPY, source=file_stat())
    service = _service(_PlanRuntime(_artifact(plan((copied,)))))
    original = service.preview_selection(REQUEST_ID)

    first = service.mutate_selection(
        REQUEST_ID,
        0,
        deselect=(str(copied.op_id),),
    )
    stale = service.mutate_selection(
        REQUEST_ID,
        0,
        reselect=(str(copied.op_id),),
    )
    accepted_noop = service.mutate_selection(
        REQUEST_ID,
        1,
        deselect=(str(copied.op_id),),
    )
    restored = service.mutate_selection(
        REQUEST_ID,
        2,
        reselect=(str(copied.op_id),),
    )

    assert (first.disposition, first.revision) == ("applied", 1)
    assert (stale.disposition, stale.revision) == ("conflict", 1)
    assert accepted_noop.revision == 2
    assert accepted_noop.preview.selection_digest == (
        first.preview.selection_digest
    )
    assert restored.revision == 3
    assert restored.preview.selection_digest == original.selection_digest


def test_selection_decision_is_revision_bound_reused_and_released(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first = operation(
        OperationKind.COPY,
        source_path="first.txt",
        target_path="first.txt",
        source=file_stat(identity_index=301),
    )
    second = operation(
        OperationKind.COPY,
        source_path="second.txt",
        target_path="second.txt",
        source=file_stat(identity_index=302),
    )
    runtime = _PlanRuntime(_artifact(plan((first, second))))
    service = _service(runtime)

    initial = service.preview_selection(REQUEST_ID)
    initial_state = service._plan_selections[REQUEST_ID]
    initial_decision = initial_state.selection_decision
    assert initial_decision is not None
    assert initial.selection_digest == initial_decision.selection_digest.hex()
    assert (
        service.get_plan_selection_membership(REQUEST_ID, initial.revision)
        is initial_decision.selection
    )
    with monkeypatch.context() as patch:
        patch.setattr(
            selection_module,
            "selection_digest",
            lambda *_args: pytest.fail("retained selection was rehashed"),
        )
        assert service.preview_selection(REQUEST_ID) is not initial
    assert initial_state.selection_decision is initial_decision

    changed = service.mutate_selection(
        REQUEST_ID,
        initial.revision,
        deselect=(str(first.op_id),),
    ).preview
    changed_decision = initial_state.selection_decision
    assert changed_decision is not None and changed_decision is not initial_decision
    assert changed.selection_digest == changed_decision.selection_digest.hex()
    assert changed_decision.selection_digest != initial_decision.selection_digest
    review = service.get_plan_review(REQUEST_ID, expected_revision=changed.revision)
    assert review.decision is changed_decision
    assert (
        service.get_plan_selection_membership(REQUEST_ID, changed.revision)
        is changed_decision.selection
    )
    with pytest.raises(ValueError, match="selection changed"):
        service.get_plan_selection_membership(REQUEST_ID, initial.revision)

    runtime.artifact = _artifact(plan((first, second)))
    replaced = service.preview_selection(REQUEST_ID)
    replacement_state = service._plan_selections[REQUEST_ID]
    assert replacement_state is not initial_state
    assert replacement_state.selection_decision is not changed_decision
    assert replaced.revision > changed.revision
    assert replaced.selection_digest == replacement_state.selection_decision.selection_digest.hex()

    runtime.drop_plan = lambda request_id: None
    service.drop_plan(REQUEST_ID)
    assert REQUEST_ID not in service._plan_selections


def test_plan_projection_reuses_complete_retained_decision_at_each_revision(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    selected = operation(
        OperationKind.UPDATE,
        source_path="selected.txt",
        target_path="selected.txt",
        source=file_stat(size=13, identity_index=303),
        target=file_stat(size=5, identity_index=304),
    )
    user_excluded = operation(
        OperationKind.COPY,
        source_path="excluded.txt",
        target_path="excluded.txt",
        source=file_stat(size=17, identity_index=305),
    )
    blocked = replace(
        operation(
            OperationKind.COPY,
            source_path="blocked.txt",
            target_path="blocked.txt",
            source=file_stat(size=19, identity_index=306),
        ),
        blocked_reason=BlockedReason.UNSUPPORTED,
    )
    dependent = replace(
        operation(
            OperationKind.COPY,
            source_path="dependent.txt",
            target_path="dependent.txt",
            source=file_stat(size=23, identity_index=307),
        ),
        dependencies=(blocked.op_id,),
    )
    artifact = _projection_artifact(
        replace(
            plan((selected, user_excluded, blocked, dependent)),
            trash_on_update=False,
        )
    )
    service = _service(_PlanRuntime(artifact))

    with monkeypatch.context() as patcher:
        patcher.setattr(
            service, "_selection_preview_locked",
            lambda *args: pytest.fail("desktop projection built a full preview"),
        )
        initial_projection, initial_summary, _, _ = service.get_plan_projection(
            REQUEST_ID
        )
    state = service._plan_selections[REQUEST_ID]
    initial_decision = state.selection_decision
    assert initial_decision is not None
    assert initial_projection.selected_operation_ids is initial_decision.selection
    assert set(initial_decision.selection) == {selected.op_id, user_excluded.op_id}
    assert tuple(
        (item.op_id, item.outcome.value, item.reason)
        for item in initial_decision.exclusions
    ) == (
        (blocked.op_id, "blocked", "unsupported"),
        (dependent.op_id, "deferred", "blocked-dependency"),
    )
    assert initial_decision.exclusions[0].detail == {}
    assert initial_decision.exclusions[1].detail == {
        "excluded_dependencies": (str(blocked.op_id),),
    }
    assert initial_decision.selection | {
        item.op_id for item in initial_decision.exclusions
    } == {item.op_id for item in artifact.plan.operations}
    assert (
        initial_decision.destructive_operation_counts.update,
        initial_decision.destructive_operation_counts.move_update,
        initial_decision.destructive_operation_counts.trash,
        initial_decision.destructive_operation_counts.delete,
    ) == (1, 0, 0, 0)
    assert initial_decision.irreversible_update_count == 1
    assert initial_decision.required_bytes == "30"
    assert initial_summary.revision == 0
    assert initial_summary.state == "reviewing"
    assert initial_summary.requires_destructive_confirmation
    assert initial_summary.irreversible_update_count == 1
    assert initial_summary.destructive_operation_count == 1
    assert initial_summary.irreversible_operation_count == 1
    assert dict(initial_summary.destructive_operation_counts) == {
        "update": 1, "move_update": 0, "trash": 0, "delete": 0,
    }
    assert initial_summary.required_bytes == "30"
    assert not hasattr(initial_summary, "operations")
    with pytest.raises(TypeError):
        initial_summary.destructive_operation_counts["update"] = 0
    another_preview = service.preview_selection(REQUEST_ID)
    assert len(another_preview.operations) == 4

    changed = service.mutate_selection(
        REQUEST_ID,
        initial_summary.revision,
        deselect=(str(user_excluded.op_id),),
    ).preview
    changed_decision = state.selection_decision
    assert changed_decision is not None and changed_decision is not initial_decision
    with monkeypatch.context() as patcher:
        patcher.setattr(
            service, "_selection_preview_locked",
            lambda *args: pytest.fail("desktop projection built a full preview"),
        )
        changed_projection, projected_summary, _, _ = service.get_plan_projection(
            REQUEST_ID
        )

    assert projected_summary.revision == changed.revision
    with pytest.raises(service_module.TaskUnavailableError):
        service.get_plan_selection_phase(REQUEST_ID, initial_summary.revision)
    assert service.get_plan_selection_phase(REQUEST_ID, changed.revision) == projected_summary.state
    assert changed_projection.selected_operation_ids is changed_decision.selection
    assert changed_decision.selection == frozenset({selected.op_id})
    assert tuple(
        (item.op_id, item.outcome.value, item.reason)
        for item in changed_decision.exclusions
    ) == (
        (user_excluded.op_id, "skipped", "user-deselected"),
        (blocked.op_id, "blocked", "unsupported"),
        (dependent.op_id, "deferred", "blocked-dependency"),
    )
    assert tuple(item.detail for item in changed_decision.exclusions) == (
        {},
        {},
        {"excluded_dependencies": (str(blocked.op_id),)},
    )
    assert changed_decision.selection | {
        item.op_id for item in changed_decision.exclusions
    } == {item.op_id for item in artifact.plan.operations}
    assert changed_decision.destructive_operation_count == 1
    assert changed_decision.irreversible_operation_count == 1
    assert changed_decision.requires_destructive_confirmation
    assert changed_decision.required_bytes == "13"
    assert projected_summary.required_bytes == "13"
    assert projected_summary.destructive_operation_count == 1
    assert projected_summary.irreversible_operation_count == 1
    assert projected_summary.requires_destructive_confirmation
    assert len(changed.operations) == 4


def test_service_rename_projection_preserves_selection_and_operation_truth() -> None:
    from namisync.interfaces.web.plan_review import PlanReviewState
    from namisync.workflows import PlanSortColumn, SortDirection

    renamed = operation(OperationKind.MOVE, target_path=r"folder\renamed.txt",
                        prior_target_path=r"folder\old.txt", target=file_stat())
    recased = operation(OperationKind.RECASE, target_path=r"folder\case.txt",
                        prior_target_path=r"folder\CASE.txt", target=file_stat())
    moved = operation(OperationKind.MOVE, target_path=r"folder\moved.txt",
                      prior_target_path=r"other\moved.txt", target=file_stat())
    updated = operation(OperationKind.MOVE_UPDATE, target_path=r"folder\updated.txt",
                        prior_target_path=r"folder\before.txt",
                        source=file_stat(size=13), target=file_stat(size=7))
    artifact = _projection_artifact(plan((renamed, recased, moved, updated)))
    runtime = _PlanRuntime(artifact)
    service = _service(runtime)
    projection, summary, source, target = service.get_plan_projection(REQUEST_ID)
    view = PlanReviewState("task-" + "1" * 32, REQUEST_ID, projection,
                           summary.revision, source, target)
    filtered = view.update(expected_revision=0, search_query="",
                           filters=frozenset({"rename"}),
                           sort_column=PlanSortColumn.PATH,
                           sort_direction=SortDirection.ASCENDING,
                           collapse_node_id=None, collapsed=None)
    scope = view.selection_scope(expected_view_revision=filtered["view_revision"],
                                 expected_selection_revision=summary.revision)
    assert set(scope) == {str(renamed.op_id), str(recased.op_id)}
    changed = service.mutate_selection(REQUEST_ID, summary.revision,
                                       deselect=scope).preview
    after, after_summary, _, _ = service.get_plan_projection(REQUEST_ID)
    assert after_summary.revision == changed.revision
    assert after.selected_operation_ids == frozenset({moved.op_id, updated.op_id})
    assert after_summary.required_bytes == summary.required_bytes == "13"
    assert dict(after_summary.destructive_operation_counts) == dict(summary.destructive_operation_counts)
    assert {node.presentation_kind for node in after.nodes
            if node.operation_id in scope} == {"rename"}
    assert {node.operation_kind for node in after.nodes
            if node.operation_id in scope} == {"move", "recase"}
    assert runtime.artifact is artifact
    assert artifact.plan.operations == (renamed, recased, moved, updated)


def test_plan_projection_refuses_artifact_replacement_during_build(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    copied = operation(OperationKind.COPY, source=file_stat())
    runtime = _PlanRuntime(_projection_artifact(plan((copied,))))
    service = _service(runtime)
    build = service_module.build_plan_projection

    def replace_artifact(*args, **kwargs):
        projection = build(*args, **kwargs)
        runtime.artifact = _projection_artifact(plan((copied,)))
        return projection

    monkeypatch.setattr(service_module, "build_plan_projection", replace_artifact)
    with pytest.raises(ValueError, match="plan changed before review projection"):
        service.get_plan_projection(REQUEST_ID)


def test_plan_projection_refuses_selection_change_during_build(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    copied = operation(OperationKind.COPY, source=file_stat())
    service = _service(_PlanRuntime(_projection_artifact(plan((copied,)))))
    build = service_module.build_plan_projection

    def change_selection(*args, **kwargs):
        projection = build(*args, **kwargs)
        changed = service.mutate_selection(
            REQUEST_ID, 0, deselect=(str(copied.op_id),)
        )
        assert changed.disposition == "applied"
        return projection

    monkeypatch.setattr(service_module, "build_plan_projection", change_selection)
    with pytest.raises(ValueError, match="selection changed before review projection"):
        service.get_plan_projection(REQUEST_ID)


def test_service_close_releases_retained_selection_decision() -> None:
    copied = operation(
        OperationKind.COPY,
        source=file_stat(identity_index=308),
    )
    dispatcher = _Dispatcher()
    dispatcher.shutdown = lambda *, timeout: SimpleNamespace(
        complete=True,
        unfinished=(),
        custody_released=True,
    )
    service = _service(
        _PlanRuntime(_artifact(plan((copied,)))),
        dispatcher,
    )
    service.preview_selection(REQUEST_ID)
    retained = service._plan_selections[REQUEST_ID].selection_decision

    closed = service.close()

    assert closed.complete
    assert retained is not None
    assert service._plan_selections == {}


def test_execution_reuses_the_exact_preview_selection_decision() -> None:
    copied = operation(OperationKind.COPY, source=file_stat(identity_index=303))
    runtime = _PlanRuntime(_artifact(plan((copied,))))
    service = _service(runtime)

    preview = service.preview_selection(REQUEST_ID)
    retained = service._plan_selections[REQUEST_ID].selection_decision
    started = service.start_execution(
        REQUEST_ID,
        expected_revision=preview.revision,
    )

    assert isinstance(started, ExecutionSession)
    assert runtime.selection_decisions == [retained]


def test_br_g_15_admission_failure_unfreezes_selection() -> None:
    noop = operation(
        OperationKind.NOOP,
        reason=OperationReason.METADATA_MATCH,
    )
    runtime = _PlanRuntime(_artifact(plan((noop,))))

    class FailingDispatcher(_Dispatcher):
        def submit(self, kind: str, request: object, *, attach=None) -> str:
            raise RuntimeError("admission failed")

    failed_service = _service(runtime, FailingDispatcher())
    with pytest.raises(RuntimeError, match="admission failed"):
        failed_service.start_execution(REQUEST_ID, expected_revision=0)
    assert failed_service.preview_selection(REQUEST_ID).state == "reviewing"


def test_m1_7_task_execution_admission_failure_restores_plan_task_for_retry() -> None:
    noop = operation(
        OperationKind.NOOP,
        reason=OperationReason.METADATA_MATCH,
    )
    runtime = _PlanRuntime(_artifact(plan((noop,))))

    class FailOnceDispatcher(_Dispatcher):
        def __init__(self) -> None:
            super().__init__()
            self.fail = True

        def submit(self, kind: str, request: object, *, attach=None) -> str:
            if self.fail:
                self.fail = False
                raise RuntimeError("admission failed")
            return super().submit(kind, request, attach=attach)

    dispatcher = FailOnceDispatcher()
    service, task_id, plan_command, signature, plan_receipt = (
        _released_task_plan_service(runtime, dispatcher)
    )
    execution_command = _opaque_id(90_011)

    with pytest.raises(RuntimeError, match="admission failed"):
        service.start_task_execution(
            task_id,
            REQUEST_ID,
            expected_revision=0,
            destructive_acknowledged=False,
            command_id=execution_command,
            delivery_factory=lambda _task_id: lambda _update: None,
        )

    retained = service._lifecycle._tasks[task_id]
    assert retained.session_id == PLAN_SESSION_ID
    assert retained.start_kind is None
    assert service.preview_selection(REQUEST_ID).state == "reviewing"
    assert service._lifecycle.replay_start(
        plan_command,
        "task-plan",
        signature,
    ) == plan_receipt

    retried = service.start_task_execution(
        task_id,
        REQUEST_ID,
        expected_revision=0,
        destructive_acknowledged=False,
        command_id=execution_command,
        delivery_factory=lambda _task_id: lambda _update: None,
    )
    assert retried.task_id == task_id
    assert retried.session_id != PLAN_SESSION_ID
    assert service.preview_selection(REQUEST_ID).state == "committed"
    assert service.recover_task_execution(
        task_id,
        REQUEST_ID,
        expected_revision=0,
        destructive_acknowledged=False,
        command_id=execution_command,
    ) == retried


def test_m1_7_task_execution_preflight_failure_releases_followup_claim() -> None:
    noop = operation(
        OperationKind.NOOP,
        reason=OperationReason.METADATA_MATCH,
    )
    runtime = _PlanRuntime(_artifact(plan((noop,))))
    service, task_id, _command, _signature, _receipt = (
        _released_task_plan_service(runtime)
    )
    runtime.artifact = None

    with pytest.raises(AttributeError):
        service.start_task_execution(
            task_id,
            REQUEST_ID,
            expected_revision=0,
            destructive_acknowledged=False,
            command_id=_opaque_id(90_012),
            delivery_factory=lambda _task_id: lambda _update: None,
        )

    retained = service._lifecycle._tasks[task_id]
    assert retained.session_id == PLAN_SESSION_ID
    assert retained.start_kind is None


def test_task_execution_declined_preflight_releases_followup_claim() -> None:
    noop = operation(
        OperationKind.NOOP,
        reason=OperationReason.METADATA_MATCH,
    )
    runtime = _PlanRuntime(_artifact(plan((noop,))))
    service, task_id, _command, _signature, _receipt = (
        _released_task_plan_service(runtime)
    )

    declined = service.start_task_execution(
        task_id,
        REQUEST_ID,
        expected_revision=5,
        destructive_acknowledged=False,
        command_id=_opaque_id(90_013),
        delivery_factory=lambda _task_id: pytest.fail("declined start attached"),
    )

    assert type(declined) is ExecutionAdmissionView
    assert declined.disposition == "conflict"
    retained = service._lifecycle._tasks[task_id]
    assert retained.session_id == PLAN_SESSION_ID
    assert retained.start_command_id is None
    assert retained.start_kind is None
    assert service._plan_selections[REQUEST_ID].phase == "reviewing"


@pytest.mark.parametrize("task_wins", [True, False])
def test_execution_routes_contend_for_one_reviewed_selection(task_wins) -> None:
    noop = operation(OperationKind.NOOP, reason=OperationReason.METADATA_MATCH)
    runtime = _PlanRuntime(_artifact(plan((noop,))))
    entered, release = Event(), Event()

    class BlockingDispatcher(_Dispatcher):
        def submit(self, kind, request, *, attach=None):
            session_id = super().submit(kind, request, attach=attach)
            entered.set()
            assert release.wait(5)
            return session_id

    dispatcher = BlockingDispatcher()
    service, task_id, *_ = _released_task_plan_service(runtime, dispatcher)
    attached = []

    def task():
        return service.start_task_execution(
            task_id, REQUEST_ID, expected_revision=0, destructive_acknowledged=False,
            command_id=_opaque_id(90_014),
            delivery_factory=lambda owner: attached.append(owner) or (lambda update: None),
        )

    def direct():
        return service.start_execution(REQUEST_ID, command_id=_opaque_id(90_015))

    winner, loser = (task, direct) if task_wins else (direct, task)
    results = []
    thread = Thread(target=lambda: results.append(winner()))
    thread.start()
    try:
        assert entered.wait(2)
        assert loser().disposition == "in-flight"
        assert service.mutate_selection(REQUEST_ID, 0).disposition == "in-flight"
    finally:
        release.set()
        thread.join(5)
    assert not thread.is_alive()
    assert winner() == results[0]
    declined = loser()
    assert declined.disposition == "frozen"
    assert declined.session.session_id == results[0].session_id
    assert attached == ([task_id] if task_wins else [])
    retained = service._lifecycle._tasks[task_id]
    assert retained.execution_session_id == (results[0].session_id if task_wins else None)
    assert retained.session_id == (results[0].session_id if task_wins else PLAN_SESSION_ID)
    assert len(runtime.commits) == len(dispatcher.submissions) == 1


@pytest.mark.parametrize("task_route", [True, False])
def test_execution_admission_survives_lost_publication_reply(monkeypatch, task_route) -> None:
    noop = operation(OperationKind.NOOP, reason=OperationReason.METADATA_MATCH)
    dispatcher = _Dispatcher()
    service, task_id, *_ = _released_task_plan_service(
        _PlanRuntime(_artifact(plan((noop,)))), dispatcher
    )
    publish = service._lifecycle.publish_start

    def interrupted(*args, **kwargs):
        publish(*args, **kwargs)
        raise KeyboardInterrupt

    monkeypatch.setattr(service._lifecycle, "publish_start", interrupted)
    command = _opaque_id(90_016)
    with pytest.raises(KeyboardInterrupt):
        if task_route:
            service.start_task_execution(
                task_id, REQUEST_ID, expected_revision=0, destructive_acknowledged=False,
                command_id=command, delivery_factory=lambda owner: lambda update: None,
            )
        else:
            service.start_execution(REQUEST_ID, command_id=command)

    assert service.preview_selection(REQUEST_ID).state == "committed"
    frozen = service.start_execution(REQUEST_ID)
    assert frozen.disposition == "frozen"
    if task_route:
        recovered = service.recover_task_execution(
            task_id, REQUEST_ID, expected_revision=0, destructive_acknowledged=False,
            command_id=command,
        )
        assert recovered.session_id == frozen.session.session_id
    else:
        assert service.start_execution(REQUEST_ID, command_id=command) == frozen.session
    assert len(dispatcher.submissions) == 1


def test_br_g_21_commitment_states_are_named_and_always_resolve() -> None:
    noop = operation(
        OperationKind.NOOP,
        reason=OperationReason.METADATA_MATCH,
    )
    entered = Event()
    release = Event()

    class BlockingDispatcher(_Dispatcher):
        def submit(self, kind: str, request: object, *, attach=None) -> str:
            self.submissions.append((kind, request))
            if attach is not None:
                attach(_opaque_id(92_001), SimpleNamespace(close=lambda: None))
            entered.set()
            assert release.wait(2)
            return _opaque_id(92_001)

    dispatcher = BlockingDispatcher()
    service = _service(_PlanRuntime(_artifact(plan((noop,)))), dispatcher)
    returned: list[object] = []
    thread = Thread(
        target=lambda: returned.append(
            service.start_execution(REQUEST_ID, expected_revision=0)
        )
    )
    thread.start()
    assert entered.wait(1)

    duplicate = service.start_execution(REQUEST_ID, expected_revision=0)
    late_mutation = service.mutate_selection(REQUEST_ID, 0)
    release.set()
    thread.join(2)

    assert isinstance(duplicate, ExecutionAdmissionView)
    assert duplicate.disposition == "in-flight"
    assert late_mutation.disposition == "in-flight"
    assert len(dispatcher.submissions) == 1
    assert isinstance(returned[0], ExecutionSession)
    frozen = service.mutate_selection(REQUEST_ID, 0)
    assert frozen.disposition == "frozen"


def test_br_g_16_retry_receipts_apply_mutations_and_multirow_changes_once() -> None:
    copied = operation(OperationKind.COPY, source=file_stat())
    runtime = _PlanRuntime(_artifact(plan((copied,))))
    service = _service(runtime)

    first = service.mutate_selection(
        REQUEST_ID,
        0,
        deselect=(str(copied.op_id),),
        command_id=_opaque_id(201),
    )
    replay = service.mutate_selection(
        REQUEST_ID,
        0,
        deselect=(str(copied.op_id),),
        command_id=_opaque_id(201),
    )

    assert (first.disposition, replay.disposition) == ("applied", "noop")
    assert replay.revision == 1

    rows = (_inventory_row("row-a", "a.bin"), _inventory_row("row-b", "b.bin"))
    seen: set[str] = set()

    class VisibilityRuntime:
        def list_inventory(self, location_id: int):
            assert location_id == 7
            return rows

        def acknowledge_inventory(
            self,
            command_id: str,
            location_id: int,
            row_id: str,
            *,
            changed_at: datetime,
        ) -> RecordDisposition:
            assert location_id == 7
            assert changed_at == NOW
            if command_id in seen:
                return RecordDisposition.NOOP
            seen.add(command_id)
            return RecordDisposition.APPLIED

    visibility_service = _service(VisibilityRuntime())
    applied = visibility_service.acknowledge_inventory(
        _opaque_id(202),
        7,
        ("row-b", "row-a", "row-a"),
        changed_at=NOW,
    )
    noops = visibility_service.acknowledge_inventory(
        _opaque_id(202),
        7,
        ("row-a", "row-b"),
        changed_at=NOW,
    )
    assert [item.disposition for item in applied] == ["applied", "applied"]
    assert [item.disposition for item in noops] == ["noop", "noop"]
    assert len(seen) == 2

    dispatcher = _Dispatcher()
    session_service = _service(SimpleNamespace(), dispatcher)
    admitted = session_service.start_inventory(
        root_path="F:\\library",
        command_id=_opaque_id(203),
    )
    repeated = session_service.start_inventory(
        root_path="F:\\library",
        command_id=_opaque_id(203),
    )
    assert admitted == repeated
    assert len(dispatcher.submissions) == 1
    session_service.close_session(admitted.session_id)
    assert session_service._lifecycle.replay_start(
        _opaque_id(203),
        "inventory",
        ("F:\\library", None, (), None, None),
    ) is None


def test_br_g_16_receipt_identity_mismatches_use_the_exact_typed_boundary() -> None:
    copied = operation(OperationKind.COPY, source=file_stat())
    selection_service = _service(_PlanRuntime(_artifact(plan((copied,)))))
    selection_service.mutate_selection(
        REQUEST_ID,
        0,
        deselect=(str(copied.op_id),),
        command_id=_opaque_id(204),
    )
    with pytest.raises(CommandIdConflictError, match="selection mutation"):
        selection_service.mutate_selection(
            REQUEST_ID,
            0,
            reselect=(str(copied.op_id),),
            command_id=_opaque_id(204),
        )

    scoped_service = _service(_PlanRuntime(_artifact(plan((copied,)))))
    scoped_service.mutate_selection(
        REQUEST_ID, 0, deselect=(str(copied.op_id),),
        command_id=_opaque_id(206), intent_scope_revision=3,
    )
    with pytest.raises(CommandIdConflictError, match="selection mutation"):
        scoped_service.mutate_selection(
            REQUEST_ID, 0, deselect=(str(copied.op_id),),
            command_id=_opaque_id(206), intent_scope_revision=4,
        )

    session_service = _service(SimpleNamespace())
    session_service.start_inventory(
        root_path="F:\\source-a",
        command_id=_opaque_id(205),
    )
    with pytest.raises(CommandIdConflictError, match="different command"):
        session_service.start_inventory(
            root_path="F:\\source-b",
            command_id=_opaque_id(205),
        )

    rows = (_inventory_row("row-a", "a.bin"), _inventory_row("row-b", "b.bin"))

    class VisibilityRuntime:
        def list_inventory(self, location_id: int):
            assert location_id == 7
            return rows

        def acknowledge_inventory(
            self,
            command_id: str,
            location_id: int,
            row_id: str,
            *,
            changed_at: datetime,
        ) -> RecordDisposition:
            del command_id, location_id, row_id, changed_at
            return RecordDisposition.APPLIED

    visibility_service = _service(VisibilityRuntime())
    visibility_service.acknowledge_inventory(
        "visibility-conflict",
        7,
        ("row-a",),
        changed_at=NOW,
    )
    with pytest.raises(CommandIdConflictError, match="different gesture"):
        visibility_service.acknowledge_inventory(
            "visibility-conflict",
            7,
            ("row-b",),
            changed_at=NOW,
        )


def test_br_g_16_concurrent_session_retry_admits_exactly_one_session() -> None:
    entered = Event()
    second_submission = Event()
    release = Event()
    submission_lock = Lock()

    class BlockingDispatcher(_Dispatcher):
        def submit(self, kind: str, request: object, *, attach=None) -> str:
            with submission_lock:
                self.submissions.append((kind, request))
                session_id = _opaque_id(93_000 + len(self.submissions))
                if len(self.submissions) == 1:
                    entered.set()
                else:
                    second_submission.set()
            if attach is not None:
                attach(session_id, SimpleNamespace(close=lambda: None))
            assert release.wait(2)
            return session_id

    dispatcher = BlockingDispatcher()
    service = _service(SimpleNamespace(), dispatcher)
    returned: list[object] = []
    errors: list[Exception] = []

    def submit() -> None:
        try:
            returned.append(
                service.start_inventory(
                    root_path="F:\\library",
                    command_id=_opaque_id(206),
                )
            )
        except Exception as error:
            errors.append(error)

    first = Thread(target=submit)
    second = Thread(target=submit)
    first.start()
    assert entered.wait(1)
    second.start()
    assert not second_submission.wait(0.1)
    release.set()
    first.join(2)
    second.join(2)

    assert not first.is_alive()
    assert not second.is_alive()
    assert errors == []
    assert len(dispatcher.submissions) == 1
    assert len(returned) == 2
    assert returned[0] == returned[1]


def test_br_g_16_execution_command_id_is_single_flight_across_plans() -> None:
    entered = Event()
    second_submission = Event()
    release = Event()
    submission_lock = Lock()

    class BlockingDispatcher(_Dispatcher):
        def submit(self, kind: str, request: object, *, attach=None) -> str:
            with submission_lock:
                self.submissions.append((kind, request))
                session_id = _opaque_id(94_000 + len(self.submissions))
                if len(self.submissions) == 1:
                    entered.set()
                else:
                    second_submission.set()
            if attach is not None:
                attach(session_id, SimpleNamespace(close=lambda: None))
            assert release.wait(2)
            return session_id

    runtime = _PlanRuntime(
        _artifact(plan((operation(OperationKind.NOOP),)))
    )
    dispatcher = BlockingDispatcher()
    service = _service(runtime, dispatcher)
    first_request_id = _opaque_id(301)
    second_request_id = _opaque_id(302)
    _install_plan_effect(
        service._lifecycle,
        first_request_id,
        _opaque_id(94_101),
    )
    _install_plan_effect(
        service._lifecycle,
        second_request_id,
        _opaque_id(94_102),
    )
    returned: list[object] = []
    errors: list[Exception] = []

    def submit(request_id: str) -> None:
        try:
            returned.append(
                service.start_execution(
                    request_id,
                    command_id=_opaque_id(207),
                )
            )
        except Exception as error:
            errors.append(error)

    first = Thread(target=submit, args=(first_request_id,))
    second = Thread(target=submit, args=(second_request_id,))
    first.start()
    assert entered.wait(1)
    second.start()
    assert not second_submission.wait(0.1)
    release.set()
    first.join(2)
    second.join(2)

    assert not first.is_alive()
    assert not second.is_alive()
    assert len(dispatcher.submissions) == 1
    assert len(returned) == 1
    assert len(errors) == 1
    assert "different command" in str(errors[0])


def test_br_g_16_id_retry_replays_before_mutable_inventory_resolution() -> None:
    rows = [_inventory_row("row-a", "a.bin")]

    class Runtime:
        def list_inventory(self, location_id: int):
            assert location_id == 7
            return tuple(rows)

    dispatcher = _Dispatcher()
    service = _service(Runtime(), dispatcher)
    first = service.start_inventory(
        location_id=7,
        selected_ids=("row-a",),
        command_id=_opaque_id(208),
    )
    rows.clear()
    replay = service.start_inventory(
        location_id=7,
        selected_ids=("row-a",),
        command_id=_opaque_id(208),
    )

    assert replay == first
    assert len(dispatcher.submissions) == 1


def test_br_g_16_plan_retry_replays_before_paths_are_revalidated(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    target.mkdir()

    class Runtime:
        def create_plan_request(
            self,
            request_id: str,
            source_path: str,
            target_path: str,
            *,
            deletion_policy: str | None,
        ):
            return SimpleNamespace(
                request_id=request_id,
                source_path=source_path,
                target_path=target_path,
                deletion_policy=deletion_policy,
            )

    dispatcher = _Dispatcher()
    service = _service(Runtime(), dispatcher)
    first = service.start_plan(
        str(source),
        str(target),
        command_id=_opaque_id(209),
    )
    source.rmdir()

    def unexpected_candidate_probe(*_args):
        pytest.fail("a receipted plan must replay without candidate admission")

    service._runtime.admit_plan_locations = unexpected_candidate_probe

    replay = service.start_plan(
        str(source),
        str(target),
        command_id=_opaque_id(209),
    )

    assert replay == first
    assert len(dispatcher.submissions) == 1


def test_task_plan_receipt_replay_does_not_recreate_delivery_or_observation(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    target.mkdir()
    binding = LocationBinding(
        VolumeId("replay", "NTFS"), "replay", "C:\\", ("C:\\",), False
    )
    options = SetupOptionsView(
        (), "additive", True, PreservationSettingsView(False, True, False), False, False,
    )

    class Runtime:
        def prepare_setup_options(self, value):
            return value

        def admit_location_candidate(self, candidate):
            return LocationCandidateResult(
                candidate,
                LocationCandidateState.RESOLVED,
                binding,
                candidate.path,
                ("C:\\",),
            )

        def create_plan_request(
            self,
            request_id: str,
            source_path: str,
            target_path: str,
            **kwargs,
        ):
            return SimpleNamespace(
                request_id=request_id,
                source_path=source_path,
                target_path=target_path,
                **kwargs,
            )

    class Dispatcher:
        def __init__(self) -> None:
            self.submissions = []

        def submit(self, kind: str, request: object, *, attach=None) -> str:
            self.submissions.append((kind, request, attach))
            if attach is not None:
                attach(_opaque_id(95_001), object())
            return _opaque_id(95_001)

    class Observer:
        def __init__(self) -> None:
            self.adoptions = []

        def adopt(self, session_id, sink, stream):
            self.adoptions.append((session_id, sink, stream))
            return lambda: None

        def unsubscribe(self, session_id):
            del session_id

    dispatcher = Dispatcher()
    observer = Observer()
    service = _service(Runtime(), dispatcher)
    service._observer = observer
    first_sink = lambda _update: None
    factory_calls: list[tuple[str, str]] = []

    def first_factory(task_id: str):
        factory_calls.append(("first", task_id))
        return first_sink

    def replay_factory(task_id: str):
        factory_calls.append(("replay", task_id))
        return lambda _update: None

    shell = service.create_task_shell(_opaque_id(209), lambda _task_id: None)
    signature = ("start-plan", shell.task_id, "source", "target")

    def start(delivery_factory):
        return service.start_task_setup_plan(
            shell.task_id,
            LocationCandidate.literal(str(source)),
            LocationCandidate.literal(str(target)),
            options,
            command_id=_opaque_id(210),
            signature=signature,
            delivery_factory=delivery_factory,
        )

    first = start(first_factory)

    def unexpected_candidate_probe(*_args):
        pytest.fail("a receipted task must replay without candidate admission")

    service._runtime.admit_location_candidate = unexpected_candidate_probe
    replay = start(replay_factory)

    assert replay == first.start
    assert len(dispatcher.submissions) == 1
    assert len(observer.adoptions) == 1
    assert observer.adoptions[0][0] == _opaque_id(95_001)
    assert observer.adoptions[0][1] is first_sink
    assert factory_calls == [("first", shell.task_id)]


def test_setup_plan_failure_after_claim_restores_the_shell_for_retry(
    tmp_path: Path,
) -> None:
    binding = LocationBinding(
        VolumeId("retry", "NTFS"), "retry", "C:\\", ("C:\\",), False
    )
    options = SetupOptionsView(
        (), "additive", True, PreservationSettingsView(False, True, False), False, False,
    )

    class Runtime:
        fail = True

        def prepare_setup_options(self, value):
            return value

        def admit_location_candidate(self, candidate):
            return LocationCandidateResult(
                candidate, LocationCandidateState.RESOLVED, binding,
                candidate.path, ("C:\\",),
            )

        def create_plan_request(self, request_id, source_path, target_path, **kwargs):
            if self.fail:
                raise RuntimeError("plan request failed")
            return SimpleNamespace(
                request_id=request_id, source_path=source_path,
                target_path=target_path, **kwargs,
            )

    class Dispatcher:
        def __init__(self) -> None:
            self.submissions = []

        def submit(self, kind: str, request: object, *, attach=None) -> str:
            self.submissions.append((kind, request))
            if attach is not None:
                attach(_opaque_id(95_101), object())
            return _opaque_id(95_101)

    class Observer:
        def adopt(self, session_id, sink, stream):
            del session_id, sink, stream
            return lambda: None

        def unsubscribe(self, session_id):
            del session_id

    runtime = Runtime()
    dispatcher = Dispatcher()
    service = _service(runtime, dispatcher)
    service._observer = Observer()
    shell = service.create_task_shell(_opaque_id(211), lambda _task_id: None)
    source = tmp_path / "source"
    target = tmp_path / "target"
    command_id = _opaque_id(212)
    signature = ("start-plan", shell.task_id, "source", "target")

    def start():
        return service.start_task_setup_plan(
            shell.task_id,
            LocationCandidate.literal(str(source)),
            LocationCandidate.literal(str(target)),
            options,
            command_id=command_id,
            signature=signature,
            delivery_factory=lambda _task_id: (lambda _update: None),
        )

    with pytest.raises(RuntimeError, match="plan request failed"):
        start()
    retained = service._lifecycle._tasks[shell.task_id]
    assert retained.start_command_id is None
    assert dispatcher.submissions == []

    runtime.fail = False
    started = start()
    assert type(started) is TaskStartOutcome
    assert started.start.task_id == shell.task_id
    assert len(dispatcher.submissions) == 1


_TASK_SETUP = service_module._TaskSetup(
    "sync-plan",
    (
        service_module._AdmittedFolder(VolumeId("source", "NTFS"), "src"),
        service_module._AdmittedFolder(VolumeId("target", "NTFS"), "dst"),
    ),
    SetupOptionsView(
        ("*.tmp",), "additive", False,
        PreservationSettingsView(False, False, True), True, True,
    ),
)


@pytest.mark.parametrize(
    ("states", "expected_states"),
    [
        ((VolumeResolutionState.RESOLVED, VolumeResolutionState.RESOLVED), ("resolved", "resolved")),
        ((VolumeResolutionState.OFFLINE, VolumeResolutionState.AMBIGUOUS), ("offline", "ambiguous")),
        ((VolumeResolutionState.ROOT_MISSING, VolumeResolutionState.ROOT_UNAVAILABLE), ("missing", "unavailable")),
        (None, None),
    ],
)
def test_task_setup_reads_its_own_record_and_the_plan_only_for_where_to_look(
    states: tuple[VolumeResolutionState, VolumeResolutionState] | None,
    expected_states: tuple[str, str] | None,
) -> None:
    # The plan names other folders and options, and ledger ids: a second copy,
    # which a reader that consulted it would show.
    request = PlanRequest(
        REQUEST_ID, r"C:\other-src", r"D:\other-dst", SyncOptions(),
        LocationBinding(VolumeId("other-source", "NTFS"), "other-src", "C:\\", ("C:\\",), False, 7),
        LocationBinding(VolumeId("other-target", "NTFS"), "other-dst", "D:\\", ("D:\\",), False, 8),
        False,
    )
    expected = [
        LocationBinding(VolumeId("source", "NTFS"), "src", "C:\\", ("C:\\",), False),
        LocationBinding(VolumeId("target", "NTFS"), "dst", "D:\\", ("D:\\",), False),
    ]
    resolved: list[LocationBinding] = []

    class Runtime(_PlanRuntime):
        def read_setup_options(self):
            pytest.fail("frozen Plan Setup must not reread current defaults")

        def get_plan(self, request_id):
            assert request_id == REQUEST_ID
            if states is None:
                raise KeyError(request_id)  # canceled or failed before its plan
            return self.artifact

        def resolve_reviewed_location(self, binding):
            index = len(resolved)
            resolved.append(binding)
            return VolumeResolution(
                states[index], binding,
                root_path=binding.selected_mount + binding.volume_relative_path if states[index] is VolumeResolutionState.RESOLVED else None,
                selected_mount=binding.selected_mount if states[index] is VolumeResolutionState.RESOLVED else None,
                candidates=("C:\\", "E:\\") if index == 0 else ("D:\\",),
            )

    runtime = Runtime(SimpleNamespace(request=request))
    dispatcher = _Dispatcher()
    service = _service(runtime, dispatcher)
    service._lifecycle.task_setup = lambda task_id: (_TASK_SETUP, REQUEST_ID)
    snapshot = service.read_task_setup("task-" + "a" * 32)

    assert snapshot.task_kind == "sync-plan"
    assert snapshot.options == _TASK_SETUP.options
    if expected_states is None:
        assert snapshot.plan_again is None
        assert resolved == []
    else:
        readiness = snapshot.plan_again
        assert readiness is not None
        assert (readiness.source_state, readiness.target_state) == expected_states
        assert readiness.source_candidates == ("C:\\", "E:\\")
        assert readiness.target_candidates == ("D:\\",)
        assert resolved == expected
    assert dispatcher.submissions == []


def test_m1_6_plan_again_preserves_frozen_setup_and_resets_selection() -> None:
    copied = operation(OperationKind.COPY, source=file_stat())
    plan_value = plan((copied,))
    source_binding = LocationBinding(
        VolumeId("source", "NTFS"), "src", "C:\\", ("C:\\",), False, 7
    )
    target_binding = LocationBinding(
        VolumeId("target", "NTFS"), "dst", "D:\\", ("D:\\",), False, 8
    )
    old_options = SyncOptions(
        deletion_policy=DeletionPolicy.ADDITIVE,
        preservation=PreservationPolicy(False, False, True),
        filters=FilterSet(("*.tmp",)),
        trash_on_update=False,
        propagate_source_casing=True,
    )
    # Of the reviewed plan only its mounts are used: these folders and options
    # differ from the task's record, which the new plan must follow.
    old_request = PlanRequest(
        REQUEST_ID, "C:\\other", "D:\\other", SyncOptions(),
        replace(source_binding, volume_id=VolumeId("other", "NTFS")),
        replace(target_binding, volume_relative_path="other"), False,
    )

    class Runtime(_PlanRuntime):
        def __init__(self):
            super().__init__(SimpleNamespace(plan=plan_value, request=old_request))
            self.artifacts = {REQUEST_ID: self.artifact}
            self.created = []
            self.default_reads = 0

        def read_setup_options(self):
            self.default_reads += 1
            return SetupOptionsView(
                (),
                "trash",
                True,
                PreservationSettingsView(False, True, False),
                False,
                False,
            )

        def get_plan(self, request_id):
            return self.artifacts[request_id]

        def resolve_reviewed_location(self, binding, *, selected_mount=None):
            del selected_mount
            return VolumeResolution(
                VolumeResolutionState.RESOLVED,
                binding,
                binding.selected_mount + binding.volume_relative_path,
                binding.selected_mount,
                candidates=binding.expected_mounts,
            )

        def create_plan_request(self, request_id, source_path, target_path, **kwargs):
            request = PlanRequest(
                request_id, source_path, target_path, kwargs["options"],
                kwargs["source_binding"], kwargs["target_binding"],
                kwargs["verify_after_execute"],
            )
            self.created.append(request)
            self.artifacts[request_id] = SimpleNamespace(plan=plan_value, request=request)
            return request

    class Observer:
        def adopt(self, session_id, sink, stream):
            del session_id, sink, stream
            return lambda: None
        def release(self, session_id):
            del session_id
        def close(self):
            pass

    runtime = Runtime()
    dispatcher = _Dispatcher()
    service = _service(runtime, dispatcher)
    service._observer = Observer()
    service._lifecycle.task_setup = lambda task_id: (_TASK_SETUP, REQUEST_ID)
    changed_defaults = service.read_setup_options()
    assert changed_defaults.deletion_policy == "trash"
    assert changed_defaults != _TASK_SETUP.options
    service.mutate_selection(
        REQUEST_ID,
        0,
        deselect=(str(copied.op_id),),
    )
    old_selection = service.preview_selection(REQUEST_ID)
    assert old_selection.user_deselected == (str(copied.op_id),)

    started = service.start_task_plan_again(
        "task-" + "a" * 32,
        REQUEST_ID,
        source_mount=None,
        target_mount=None,
        command_id=_opaque_id(301),
        signature=("plan-again", REQUEST_ID),
        delivery_factory=lambda _task_id: (lambda _update: None),
    )

    assert type(started) is TaskStartOutcome
    assert started.start.task_id != "task-" + "a" * 32
    assert started.start.session_id != PLAN_SESSION_ID
    request = runtime.created[0]
    assert request.request_id == started.start.request_id != REQUEST_ID
    assert request.options == old_options
    assert request.verify_after_execute
    for binding, reviewed in (
        (request.source_binding, source_binding), (request.target_binding, target_binding),
    ):
        assert binding.volume_id == reviewed.volume_id
        assert binding.volume_relative_path == reviewed.volume_relative_path
        assert binding.location_id is None  # no ledger id is remembered (M2-B22)
    assert runtime.default_reads == 1
    assert service.preview_selection(REQUEST_ID) == old_selection
    fresh = service.preview_selection(request.request_id)
    assert fresh.selected_operation_ids == (str(copied.op_id),)
    assert fresh.user_deselected == ()
    assert fresh.revision == 0

    del runtime.artifacts[REQUEST_ID]
    runtime.resolve_reviewed_location = lambda *_args, **_kwargs: pytest.fail(
        "equal replay must precede reviewed-artifact and native resolution"
    )
    replay = service.start_task_plan_again(
        "task-" + "a" * 32,
        REQUEST_ID,
        source_mount=None,
        target_mount=None,
        command_id=_opaque_id(301),
        signature=("plan-again", REQUEST_ID),
        delivery_factory=lambda _task_id: pytest.fail(
            "equal replay must not recreate delivery"
        ),
    )
    assert replay == started.start
    assert len(dispatcher.submissions) == 1
    assert runtime.default_reads == 1


@pytest.mark.parametrize("has_details", [False, True])
def test_m1_6_task_inventory_has_no_plan_and_retires_exact_details(has_details) -> None:
    root = r"C:\inventory"
    binding = LocationBinding(
        VolumeId("inventory", "NTFS"), "inventory", "C:\\", ("C:\\",), False
    )

    class Runtime:
        def __init__(self):
            self.dropped = []
            self.inventory_reads = []

        def admit_location_candidate(self, candidate):
            return LocationCandidateResult(
                candidate, LocationCandidateState.RESOLVED, binding, root, ("C:\\",)
            )

        def retire_inventory_integrity(self, task_id):
            pass

        def retire_captured_execution_review(self, task_id):
            pass

        def drop_inventory_details(self, request_id):
            self.dropped.append(request_id)

        def get_inventory_details(self, request_id):
            if not has_details:
                raise KeyError(request_id)
            return InventoryDetails(request_id, VolumeResolution(
                VolumeResolutionState.RESOLVED, binding, root, "C:\\",
            ), location_id=1, observed_count=1, complete=False, recall=RecallSummary())

        def list_inventory(self, location_id):
            self.inventory_reads.append(location_id)
            return ()

        def require_ledger_instance(self, expected):
            assert self.inventory_reads == [1]

        def drop_execution_details(self, run_id):
            pytest.fail(f"inventory must not own execution details: {run_id}")

        def close(self):
            pass

    class Dispatcher(_Dispatcher):
        record = None

        def get(self, session_id):
            assert self.record is not None
            assert str(self.record.session_id) == session_id
            return self.record

        def shutdown(self, timeout):
            del timeout
            return SimpleNamespace(complete=True, unfinished=(), custody_released=True)

    class Observer:
        def adopt(self, session_id, sink, stream):
            del session_id, sink, stream
            return lambda: None
        def release(self, session_id):
            del session_id
        def close(self):
            pass

    runtime = Runtime()
    dispatcher = Dispatcher()
    service = _service(runtime, dispatcher)
    service._observer = Observer()
    shell = service.create_task_shell(_opaque_id(310), lambda _task_id: None)
    started = service.start_task_setup_inventory(
        shell.task_id,
        LocationCandidate.literal(root),
        command_id=_opaque_id(311),
        signature=("inventory", "root-choice"),
        delivery_factory=lambda _task_id: (lambda _update: None),
    )
    assert type(started) is TaskStartOutcome
    assert service._lifecycle._plans == {}
    assert service._plan_selections == {}
    request = dispatcher.submissions[0][1]
    assert type(request) is InventoryRequest
    assert request == InventoryRequest(
        request_id=started.start.request_id,
        root_path=root,
        selected_mount="C:\\",
    )
    assert not hasattr(request, "source_path")
    assert not hasattr(request, "target_path")

    dispatcher.record = SessionRecord(
        session_id=SessionId(started.start.session_id),
        kind="inventory",
        state=SessionState.COMPLETED,
        resources=(),
        checkpoint=None,
        supports_pause=False,
        admission_order=1,
        created_at=NOW,
        started_at=NOW,
        ended_at=NOW,
        result=OperationResult(SessionState.COMPLETED),
    )
    service.release_task_session(
        shell.task_id,
        started.start.session_id,
        TaskTerminalDelivery(session_record_view(dispatcher.record)),
    )
    assert runtime.dropped == [started.start.request_id]
    assert dispatcher.closed == [started.start.session_id]
    assert runtime.inventory_reads == []  # release captures metadata, never a projection
    if has_details:
        projection, details = service.get_task_inventory_projection(shell.task_id, started.start.request_id)
        assert projection.location_id == 1 and not details.complete
        assert runtime.inventory_reads == [1]
    else:
        with pytest.raises(service_module.TaskUnavailableError):
            service.get_task_inventory_projection(shell.task_id, started.start.request_id)
    service.close_task(shell.task_id, started.start.session_id,
                       TaskTerminalDelivery(session_record_view(dispatcher.record)),
                       lambda: None)
    assert service._task_inventory_details == {}

def test_br_g_16_shutdown_does_not_repopulate_a_late_session_receipt() -> None:
    entered = Event()
    release = Event()

    class Dispatcher(_Dispatcher):
        def submit(self, kind: str, request: object, *, attach=None) -> str:
            self.submissions.append((kind, request))
            if attach is not None:
                attach(_opaque_id(96_001), SimpleNamespace(close=lambda: None))
            entered.set()
            assert release.wait(2)
            return _opaque_id(96_001)

        def shutdown(self, timeout: float):
            return SimpleNamespace(
                complete=True,
                unfinished=(),
                custody_released=True,
            )

    runtime = SimpleNamespace(close=lambda: None)
    dispatcher = Dispatcher()
    service = _service(runtime, dispatcher)
    service._observer = SimpleNamespace(
        close=lambda: None,
        release=lambda _session_id: None,
    )
    errors: list[Exception] = []

    def submit() -> None:
        try:
            service.start_inventory(
                root_path="F:\\library",
                command_id="late-refresh",
            )
        except Exception as error:
            errors.append(error)

    worker = Thread(target=submit)
    worker.start()
    assert entered.wait(1)
    service.close()
    release.set()
    worker.join(2)

    assert not worker.is_alive()
    assert len(errors) == 1
    assert type(errors[0]) is LifecycleAssociationError
    assert str(errors[0]) == "admission token is retired"
    assert service._lifecycle._start_receipts == {}
    assert service._lifecycle._admissions == {}
    assert service._lifecycle._sessions == {}


def test_br_g_16_close_and_retry_do_not_replay_a_closed_session() -> None:
    close_entered = Event()
    close_release = Event()

    class RetainingDispatcher(_Dispatcher):
        def __init__(self) -> None:
            super().__init__()
            self.sessions: set[str] = set()

        def submit(self, kind: str, request: object, *, attach=None) -> str:
            session_id = super().submit(kind, request, attach=attach)
            self.sessions.add(session_id)
            return session_id

        def get(self, session_id: str):
            if session_id not in self.sessions:
                raise SessionNotFound(session_id)
            return SimpleNamespace(session_id=session_id)

        def close(self, session_id: str) -> None:
            if session_id not in self.sessions:
                raise SessionNotFound(session_id)
            self.sessions.remove(session_id)
            close_entered.set()
            assert close_release.wait(2)
            super().close(session_id)

    dispatcher = RetainingDispatcher()
    service = _service(SimpleNamespace(), dispatcher)
    first = service.start_inventory(
        root_path="F:\\library",
        command_id="refresh-retry",
    )
    closed: list[bool] = []
    replayed: list[object] = []
    closer = Thread(
        target=lambda: (
            service.close_session(first.session_id),
            closed.append(True),
        )
    )
    retry = Thread(
        target=lambda: replayed.append(
            service.start_inventory(
                root_path="F:\\library",
                command_id="refresh-retry",
            )
        )
    )

    closer.start()
    assert close_entered.wait(1)
    retry.start()
    assert not replayed
    close_release.set()
    closer.join(2)
    retry.join(2)

    assert not closer.is_alive()
    assert not retry.is_alive()
    assert closed == [True]
    assert replayed[0] != first
    assert replayed[0].session_id in dispatcher.sessions
    assert len(dispatcher.submissions) == 2


@pytest.mark.parametrize("lost", ["before", "after", "dispatcher"])
@pytest.mark.parametrize("execute", [False, True])
def test_desktop_task_publication_recovers_the_original_receipt(tmp_path, monkeypatch, lost, execute):
    from namisync.interfaces.web.drain import TaskRegistry
    from tests.interfaces.web._drain_fixtures import _release_terminal, _start, _wait_terminal_snapshot

    source, target = tmp_path / "source", tmp_path / "target"
    source.mkdir()
    target.mkdir()
    (source / "copy.txt").write_text("original")
    with NamiSyncService(tmp_path / "ledger.db", tmp_path / "history.db") as service:
        registry = TaskRegistry(service)
        publish = service.prepare_recovery(
            tmp_path / "recovery.db", pytest.fail, registry.bind_recovery_order,
        )
        service.initialize_database_contracts()
        publish()
        assert service.adopt_database_contracts().state == "ready"
        def start_plan():
            return _start(registry, source=str(source), target=str(target))

        if execute:
            plan = start_plan()
            _wait_terminal_snapshot(registry, plan.task_id, plan.session_id)
            _release_terminal(registry, plan.task_id, plan.session_id)
            def start():
                return registry.start_execution(
                    plan.task_id, request_id=plan.request_id, expected_revision=0,
                    destructive_acknowledged=False, command_id="9" * 32, wire_intent=("execute",),
                )
        else:
            start = start_plan
        owner, method = ((service._dispatcher, "submit") if lost == "dispatcher"
                         else (service._lifecycle, "publish_start"))
        original = getattr(owner, method)
        calls = []
        def interrupt(*args, **kwargs):
            calls.append(True)
            if lost != "before":
                original(*args, **kwargs)
            raise OSError("lost publication")
        monkeypatch.setattr(owner, method, interrupt)
        started = start()
        assert start() == started
        assert calls == [True]
        assert not service._lifecycle._admissions
        assert len(service._dispatcher.list()) == 1
        assert _wait_terminal_snapshot(registry, started.task_id, started.session_id)["session_state"] == "completed"
        _release_terminal(registry, started.task_id, started.session_id)
        saved, = service._recovery.store.read()
        assert (saved.task_id, saved.request_id, saved.session_id) == (
            started.task_id, started.request_id, started.session_id,
        )
        if execute:
            assert saved.execution.plan_request_id == plan.request_id
            assert service.preview_selection(plan.request_id).state == "committed"
            assert (target / "copy.txt").read_text() == "original"
            assert [row.run_token for row in service.list_history()] == [started.request_id]


def test_task_receipt_publication_does_not_reread_dispatcher_after_attach(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    target.mkdir()

    binding = LocationBinding(
        VolumeId("receipt", "NTFS"), "receipt", "C:\\", ("C:\\",), False
    )
    options = SetupOptionsView(
        (), "additive", True, PreservationSettingsView(False, True, False), False, False,
    )

    class Runtime:
        def prepare_setup_options(self, value):
            return value

        def admit_location_candidate(self, candidate):
            return LocationCandidateResult(
                candidate,
                LocationCandidateState.RESOLVED,
                binding,
                candidate.path,
                ("C:\\",),
            )

        def create_plan_request(
            self,
            request_id: str,
            source_path: str,
            target_path: str,
            **kwargs,
        ):
            return SimpleNamespace(
                request_id=request_id,
                source_path=source_path,
                target_path=target_path,
                **kwargs,
            )

    class Dispatcher(_Dispatcher):
        def get(self, session_id: str):
            del session_id
            raise RuntimeError("post-publication lookup is forbidden")

    delivery_tasks: list[str] = []
    service = _service(Runtime(), Dispatcher())
    service._observer = SimpleNamespace(
        adopt=lambda session_id, _sink, _stream: None,
    )

    def delivery_factory(task_id: str):
        delivery_tasks.append(task_id)
        return lambda _update: None

    shell = service.create_task_shell(_opaque_id(211), lambda _task_id: None)
    outcome = service.start_task_setup_plan(
        shell.task_id,
        LocationCandidate.literal(str(source)),
        LocationCandidate.literal(str(target)),
        options,
        command_id=_opaque_id(212),
        signature=("start-plan", shell.task_id, "source", "target"),
        delivery_factory=delivery_factory,
    )
    started = outcome.start

    assert started.session_id == _opaque_id(91_001)
    assert delivery_tasks == [started.task_id]
    association = service._lifecycle.require_session(
        started.session_id,
        task_id=started.task_id,
    )
    assert association.session_id == started.session_id


def test_task_setup_start_admits_each_folder_once_and_refuses_nested_folders(
    tmp_path: Path,
) -> None:
    binding = LocationBinding(
        VolumeId("receipt", "NTFS"), "receipt", "C:\\", ("C:\\",), False
    )
    options = SetupOptionsView(
        (), "additive", True, PreservationSettingsView(False, True, False), False, False,
    )
    admitted: list[str] = []

    class Runtime:
        def prepare_setup_options(self, value):
            return value

        def admit_location_candidate(self, candidate):
            admitted.append(candidate.path)
            return LocationCandidateResult(
                candidate, LocationCandidateState.RESOLVED, binding,
                candidate.path, ("C:\\",),
            )

    service = _service(Runtime(), _Dispatcher())
    shell = service.create_task_shell(_opaque_id(213), lambda _task_id: None)
    source = str(tmp_path / "source")
    nested = str(tmp_path / "source" / "inside")

    with pytest.raises(SyncPathInputError, match="distinct, non-nested"):
        service.start_task_setup_plan(
            shell.task_id,
            LocationCandidate.literal(source),
            LocationCandidate.literal(nested),
            options,
            command_id=_opaque_id(214),
            signature=("start-plan", shell.task_id, "source", "target"),
            delivery_factory=lambda _task_id: lambda _update: None,
        )

    assert admitted == [source, nested]


def test_br_g_17_omitted_revision_is_limited_to_pristine_cli_selection() -> None:
    noop = operation(
        OperationKind.NOOP,
        reason=OperationReason.METADATA_MATCH,
    )
    pristine = _service(_PlanRuntime(_artifact(plan((noop,)))))
    assert isinstance(pristine.start_execution(REQUEST_ID), ExecutionSession)

    copied = operation(OperationKind.COPY, source=file_stat())
    edited = _service(_PlanRuntime(_artifact(plan((copied,)))))
    edited.mutate_selection(
        REQUEST_ID,
        0,
        deselect=(str(copied.op_id),),
    )
    refused = edited.start_execution(REQUEST_ID)
    assert isinstance(refused, ExecutionAdmissionView)
    assert refused.disposition == "conflict"


@pytest.mark.parametrize("summary", [None, RecallSummary(1, 7), RecallSummary(1, 2**53 + 1),
                                    RecallSummary(2, None, True), RecallSummary(2, 7, False, True)])
def test_inventory_recall_service_view_uses_exact_safe_wire_scalars(summary):
    from namisync.core.models import VolumeId
    from namisync.workflows import InventoryDetails, LocationBinding, VolumeResolution, VolumeResolutionState
    from namisync.interfaces.web.bridge import snapshot_bridge_response_result
    binding = LocationBinding(VolumeId("test", "NTFS"), "", "C:\\", ("C:\\",), False, location_id=1)
    details = InventoryDetails("refresh", VolumeResolution(VolumeResolutionState.RESOLVED, binding, r"C:\root", "C:\\"),
                               recall=summary)
    service = _service(SimpleNamespace(get_inventory_details=lambda _: details))
    view = service.get_inventory_details("refresh")
    wire = snapshot_bridge_response_result(view, "1" * 32)
    assert wire.recall == (None if summary is None else {
        "file_count": summary.file_count, "size": None if summary.size is None else str(summary.size),
        "size_overflow": summary.size_overflow, "size_partial": summary.size_partial})


def test_br_g_18_typed_scan_warnings_reach_inventory_details_view() -> None:
    details = SimpleNamespace(
        request_id="refresh",
        ledger_instance=None,
        resolution=SimpleNamespace(
            state=SimpleNamespace(value="resolved"),
            root_path="F:\\library",
            binding=SimpleNamespace(
                location_id=7,
                selected_mount="F:\\",
                explicit_ambiguity_choice=False,
            ),
            candidates=("F:\\",),
            detail=None,
        ),
        location_id=7,
        selected_paths=("private",),
        observed_count=0,
        missing_count=0,
        complete=False,
        recall=RecallSummary(),
        warnings=(
            ScanWarning(
                ScanWarningCode.ROOT_UNAVAILABLE,
                "private",
                "access denied",
            ),
        ),
    )
    service = _service(
        SimpleNamespace(get_inventory_details=lambda _request_id: details)
    )

    view = service.get_inventory_details("refresh")

    assert not view.complete
    assert [
        (warning.code, warning.path, warning.detail)
        for warning in view.warnings
    ] == [("root_unavailable", "private", "access denied")]


def test_m1_7_confirmation_uses_all_effective_destructive_operations() -> None:
    update = operation(
        OperationKind.UPDATE,
        source=file_stat(),
        target=file_stat(identity_index=2),
        intended=file_stat(),
    )
    move_update = operation(
        OperationKind.MOVE_UPDATE,
        source_path="new.bin",
        target_path="new.bin",
        prior_target_path="old.bin",
        source=file_stat(identity_index=3),
        target=file_stat(identity_index=4),
        intended=file_stat(identity_index=3),
        reason=OperationReason.IDENTITY_RENAME_CHANGED,
    )
    trash = operation(
        OperationKind.TRASH,
        source_path=None,
        target_path="trash.bin",
        target=file_stat(identity_index=5),
        reason=OperationReason.TARGET_ONLY,
    )
    delete = operation(
        OperationKind.DELETE,
        source_path=None,
        target_path="old-folder",
        reason=OperationReason.DIRECTORY_CLEANUP,
    )
    copy = operation(
        OperationKind.COPY,
        source_path="copy.bin",
        target_path="copy.bin",
        source=file_stat(size=11, identity_index=6),
    )
    plan_value = replace(
        plan((update, move_update, trash, delete, copy)),
        trash_on_update=False,
    )
    admission_service = _service(_PlanRuntime(_artifact(plan_value)))
    with pytest.raises(TypeError, match="must be a bool"):
        admission_service.start_execution(
            REQUEST_ID,
            expected_revision=0,
            destructive_acknowledged="false",
        )
    required = admission_service.start_execution(
        REQUEST_ID,
        expected_revision=0,
    )
    admitted = admission_service.start_execution(
        REQUEST_ID,
        expected_revision=0,
        destructive_acknowledged=True,
    )

    assert isinstance(required, ExecutionAdmissionView)
    assert required.disposition == "confirmation-required"
    assert isinstance(admitted, ExecutionSession)

    service = _service(_PlanRuntime(_artifact(plan_value)))

    before = service.preview_selection(REQUEST_ID)
    after = service.mutate_selection(
        REQUEST_ID,
        0,
        deselect=(str(update.op_id),),
    ).preview
    nondestructive = service.mutate_selection(
        REQUEST_ID,
        after.revision,
        deselect=(
            str(move_update.op_id),
            str(trash.op_id),
            str(delete.op_id),
        ),
    ).preview

    assert before.requires_destructive_confirmation
    assert before.irreversible_update_count == 1
    assert before.destructive_operation_count == 4
    assert dict(before.destructive_operation_counts) == {
        "update": 1,
        "move_update": 1,
        "trash": 1,
        "delete": 1,
    }
    assert before.irreversible_operation_count == 2
    assert before.destructive_operation_count == sum(
        before.destructive_operation_counts.values()
    )
    assert before.required_bytes == "25"
    assert after.requires_destructive_confirmation
    assert after.irreversible_update_count == 0
    assert after.destructive_operation_count == 3
    assert dict(after.destructive_operation_counts) == {
        "update": 0,
        "move_update": 1,
        "trash": 1,
        "delete": 1,
    }
    assert after.irreversible_operation_count == 1
    assert after.required_bytes == "18"
    assert not nondestructive.requires_destructive_confirmation
    assert nondestructive.destructive_operation_count == 0
    assert dict(nondestructive.destructive_operation_counts) == {
        "update": 0,
        "move_update": 0,
        "trash": 0,
        "delete": 0,
    }
    assert nondestructive.irreversible_operation_count == 0
    assert nondestructive.required_bytes == "11"


def test_br_g_24_folder_mutation_uses_full_subtree_not_collapsed_rows() -> None:
    folder = operation(
        OperationKind.MKDIR,
        source_path="Folder",
        target_path="Folder",
        reason=OperationReason.REQUIRED_DIRECTORY,
    )
    first = operation(
        OperationKind.COPY,
        source_path=r"Folder\A\one.bin",
        target_path=r"Folder\A\one.bin",
        source=file_stat(identity_index=1),
    )
    second = operation(
        OperationKind.COPY,
        source_path=r"Folder\B\two.bin",
        target_path=r"Folder\B\two.bin",
        source=file_stat(identity_index=2),
    )
    plan_value = plan((folder, first, second))
    service = _service(_PlanRuntime(_artifact(plan_value)))
    tree = service._plan_tree(REQUEST_ID, plan_value)
    folder_id = next(node.node_id for node in tree.nodes if node.rel_path_key == "FOLDER")

    changed = service.mutate_selection(
        REQUEST_ID,
        0,
        deselect=(folder_id,),
    ).preview

    assert changed.selected_operation_ids == ()
    assert set(changed.user_deselected) == {
        str(folder.op_id),
        str(first.op_id),
        str(second.op_id),
    }
    assert tree.node_for_id(folder_id).subtree_member_count == 3


def test_leaf_resolution_skips_folder_wide_selection_derivation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    folder = operation(
        OperationKind.MKDIR,
        source_path="Folder",
        target_path="Folder",
        reason=OperationReason.REQUIRED_DIRECTORY,
    )
    leaf = operation(
        OperationKind.COPY,
        source_path=r"Folder\one.bin",
        target_path=r"Folder\one.bin",
        source=file_stat(identity_index=1),
    )
    plan_value = plan((folder, leaf))
    service = _service(_PlanRuntime(_artifact(plan_value)))
    with monkeypatch.context() as patcher:
        patcher.setattr(
            service_module,
            "derive_execution_selection",
            lambda *args, **kwargs: pytest.fail("leaf resolution derived folder membership"),
        )
        assert service._resolve_plan_selection_ids(
            REQUEST_ID, plan_value, (str(leaf.op_id),)
        ) == (str(leaf.op_id),)

    folder_id = next(node.node_id for node in service._plan_tree(REQUEST_ID, plan_value).nodes
        if node.rel_path_key == "FOLDER")
    assert set(
        service._resolve_plan_selection_ids(REQUEST_ID, plan_value, (folder_id,))
    ) == {str(folder.op_id), str(leaf.op_id)}


def test_br_g_24_folder_mutation_skips_safety_disabled_descendants() -> None:
    folder = operation(
        OperationKind.MKDIR,
        source_path="Folder",
        target_path="Folder",
        reason=OperationReason.REQUIRED_DIRECTORY,
    )
    selectable = operation(
        OperationKind.COPY,
        source_path=r"Folder\selectable.bin",
        target_path=r"Folder\selectable.bin",
        source=file_stat(identity_index=1),
    )
    blocked = replace(
        operation(
            OperationKind.COPY,
            source_path=r"Folder\blocked.bin",
            target_path=r"Folder\blocked.bin",
            source=file_stat(identity_index=2),
        ),
        blocked_reason=BlockedReason.UNSUPPORTED,
    )
    plan_value = plan((folder, selectable, blocked))
    service = _service(_PlanRuntime(_artifact(plan_value)))
    tree = service._plan_tree(REQUEST_ID, plan_value)

    changed = service.mutate_selection(
        REQUEST_ID,
        0,
        deselect=(next(node.node_id for node in tree.nodes if node.rel_path_key == "FOLDER"),),
    ).preview

    assert set(changed.user_deselected) == {
        str(folder.op_id),
        str(selectable.op_id),
    }
    blocked_view = next(
        item
        for item in changed.operations
        if item.operation_id == str(blocked.op_id)
    )
    assert not blocked_view.selected
    assert blocked_view.reason == "unsupported"


def test_br_g_1_and_29_opaque_location_ids_union_freeze_and_refuse_foreign() -> None:
    rows = (
        _inventory_row("folder-row", "Folder", kind=EntryKind.DIRECTORY),
        _inventory_row("child-row", r"Folder\child.bin"),
        _inventory_row("outside-row", "outside.bin"),
        _inventory_row(
            "hostile-row",
            r"100%_]\item.bin",
        ),
    )

    visibility_calls: list[tuple[str, str]] = []

    class Runtime:
        def list_inventory(self, location_id: int, selected_paths=()):
            assert location_id == 7
            return rows

        def list_unacknowledged_missing(self, location_id: int):
            return (rows[2],)

        def list_stale_inventory(
            self,
            location_id: int,
            verified_before: datetime,
        ):
            return (rows[3],)

        def acknowledge_inventory(
            self,
            command_id: str,
            location_id: int,
            row_id: str,
            *,
            changed_at: datetime,
        ) -> RecordDisposition:
            visibility_calls.append(("acknowledge", row_id))
            return RecordDisposition.APPLIED

        def restore_inventory(
            self,
            command_id: str,
            location_id: int,
            row_id: str,
            *,
            changed_at: datetime,
        ) -> RecordDisposition:
            visibility_calls.append(("restore", row_id))
            return RecordDisposition.APPLIED

    dispatcher = _Dispatcher()
    service = _service(Runtime(), dispatcher)
    tree = build_node_tree(
        tree_kind=NodeTreeKind.INVENTORY,
        scope_identity="7",
        members=(
            NodeTreeMember(
                row.row_id,
                row.rel_path,
                row.rel_path_key,
                row.entry_kind is EntryKind.DIRECTORY,
            )
            for row in rows
        ),
    )
    folder_id = next(node.node_id for node in tree.nodes if node.rel_path_key == "FOLDER")
    hostile_id = next(node.node_id for node in tree.nodes if node.rel_path_key == r"100%_]\ITEM.BIN")

    service.start_inventory(
        location_id=7,
        selected_ids=(folder_id, "outside-row"),
    )
    service.start_baseline(location_id=7, selected_ids=(folder_id,))
    service.start_verify(
        location_id=7,
        selected_ids=(folder_id, hostile_id),
    )
    service.start_rebaseline(location_id=7, selected_ids=(folder_id,), accept_current_evidence=True)

    refresh = dispatcher.submissions[0][1]
    assert refresh.subtree_roots == ("Folder",)
    assert refresh.selected_paths == ("outside.bin",)
    for _, request in dispatcher.submissions[1:]:
        assert set(request.selected_paths) >= {
            "Folder",
            r"Folder\child.bin",
        }
    assert service.list_unacknowledged_missing(7)[0].row_id == "outside-row"
    assert service.list_stale_inventory(7, NOW)[0].row_id == "hostile-row"
    assert service.acknowledge_inventory(
        "ack-row",
        7,
        ("outside-row",),
        changed_at=NOW,
    )[0].disposition == "applied"
    assert service.restore_inventory(
        "restore-row",
        7,
        ("outside-row",),
        changed_at=NOW,
    )[0].disposition == "applied"
    assert visibility_calls == [
        ("acknowledge", "outside-row"),
        ("restore", "outside-row"),
    ]

    foreign_tree = build_node_tree(
        tree_kind=NodeTreeKind.INVENTORY,
        scope_identity="8",
        members=(
            NodeTreeMember(
                "foreign-row",
                "Folder",
                "FOLDER",
                True,
            ),
        ),
    )
    with pytest.raises(ValueError, match="does not belong to location"):
        service.start_verify(
            location_id=7,
            selected_ids=(foreign_tree.nodes[0].node_id,),
        )
    with pytest.raises(ValueError, match="require selected ids"):
        service.start_inventory(location_id=7, selected_ids=())


def test_br_g_29_folder_verify_continues_past_one_unreadable_frozen_subject(
    tmp_path: Path,
) -> None:
    from namisync.core.evidence import RecordingStatus
    from namisync.core.integrity import (
        IntegrityMode,
        IntegrityOutcome,
        IntegrityResult,
        IntegrityRunResult,
        InventoryState,
    )
    from namisync.core.models import (
        ScanResult,
        UnsupportedReason,
        UnsupportedRecord,
        VolumeEvidence,
    )
    from namisync.interfaces.service import SessionObserver, _dispatcher
    from _inventory_fixtures import (
        PROFILE,
        VOLUME_ID,
        _Resolver,
        _Scanner,
        _file,
        _runtime,
        _wait_for,
    )

    mount = tmp_path / "mount"
    (mount / "managed" / "Folder").mkdir(parents=True)
    readable = _file(r"Folder\readable.bin", 1)
    private = _file(r"Folder\private.bin", 2)

    class PartialScanner(_Scanner):
        def __call__(
            self,
            root,
            ignores,
            context,
            scope,
            *,
            trusted_anchor=None,
            population_admission=None,
        ):
            if not self.calls:
                return super().__call__(
                    root,
                    ignores,
                    context,
                    scope,
                    trusted_anchor=trusted_anchor,
                    population_admission=population_admission,
                )
            self.calls.append(scope)
            if population_admission is not None:
                population_admission.require_source_rows(2)
                population_admission.require_informational_source_rows(1)
            return ScanResult(
                root,
                VOLUME_ID,
                VolumeEvidence("Runtime", str(mount)),
                PROFILE,
                (readable,),
                (),
                (
                    UnsupportedRecord(
                        private.rel_path,
                        private.rel_path_key,
                        UnsupportedReason.ACCESS_DENIED,
                    ),
                ),
                (
                    ScanWarning(
                        ScanWarningCode.ACCESS_DENIED,
                        private.rel_path,
                        "denied",
                    ),
                ),
                scope,
                False,
            )

    scanner = PartialScanner(mount, (readable, private))
    runner_items: list[tuple[str, str]] = []

    def verify_runner(selection, context, recorder):
        del recorder
        runner_items.extend(
            (item.display_path, item.expected_state.value)
            for item in selection.items
        )
        outcomes = tuple(
            IntegrityOutcome(
                item_id=item.item_id,
                row_id=item.row_id,
                location_id=item.location_id,
                path=item.display_path,
                phase=IntegrityMode.VERIFY.value,
                result=(
                    IntegrityResult.UNSUPPORTED
                    if item.expected_state is InventoryState.UNSUPPORTED
                    else IntegrityResult.VERIFIED
                ),
            )
            for item in selection.items
        )
        for item, outcome in zip(selection.items, outcomes, strict=True):
            size = 0 if item.expected_stat is None else item.expected_stat.size
            selection.note_bytes_processed(size)
            context.run.emit(outcome)
            selection.mark_completed(item.item_id, size)
        return IntegrityRunResult(
            outcomes,
            RecordingStatus.OK,
        )

    runtime, location_id = _runtime(
        tmp_path,
        _Resolver(mount),
        scanner,
        {IntegrityMode.VERIFY: verify_runner},
    )
    service = _service(runtime, _dispatcher(runtime))
    service._observer = SessionObserver(service._dispatcher)
    try:
        seeded = service.start_inventory(location_id=location_id)
        assert (
            _wait_for(
                service._dispatcher,
                seeded.session_id,
                SessionState.COMPLETED,
            ).result
            is not None
        )
        rows = service.list_inventory(location_id)
        tree = build_node_tree(
            tree_kind=NodeTreeKind.INVENTORY,
            scope_identity=str(location_id),
            members=(
                NodeTreeMember(
                    row.row_id,
                    row.path,
                    row.path_key,
                    row.entry_kind == "directory",
                )
                for row in rows
            ),
        )
        folder_id = next(node.node_id for node in tree.nodes if node.rel_path_key == "FOLDER")

        started = service.start_verify(
            location_id=location_id,
            selected_ids=(folder_id,),
        )
        completed = _wait_for(
            service._dispatcher,
            started.session_id,
            SessionState.COMPLETED,
        )

        assert completed.result is not None
        assert completed.result.recording is RecordingStatus.OK
        assert runner_items == [
            (r"Folder\private.bin", "unsupported"),
            (r"Folder\readable.bin", "present"),
        ]
        assert [
            (item.path, item.result)
            for item in completed.result.items
        ] == [
            (r"Folder\private.bin", "unsupported"),
            (r"Folder\readable.bin", "verified"),
        ], completed.result
        facade_result = service.get_session(started.session_id).result
        assert facade_result is not None
        assert facade_result.headline == "verification-incomplete"
    finally:
        service.close()
