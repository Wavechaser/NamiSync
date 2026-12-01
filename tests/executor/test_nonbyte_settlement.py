from __future__ import annotations

from dataclasses import dataclass, replace
import os
from pathlib import Path

import pytest

import namisync.modules.executor.runtime as executor_runtime
from namisync.core.evidence import Outcome, RecordingStatus
from namisync.core.events import ItemOutcome, Progress
from namisync.core.execution import (
    ExecutionReason,
    ExecutionSet,
    ItemRecordingReason,
    TaskRecordingIssueReason,
)
from namisync.core.models import FileStat
from namisync.core.planning import OpId, OperationKind, OperationReason, PlanOperation
from namisync.core.session import Canceled, PauseRequested, RunContext, SessionState
from namisync.modules.executor import BoundedFailurePolicy, NativeFileSystem, execute

from _executor_fixtures import (
    RUN_ID,
    FakeRecorder,
    _item_outcome,
    _make_readonly,
    _operation,
    _plan,
    _policies,
    _recorder_names,
    _nonbyte_mutation_operation,
    _readonly_update_setup,
    _roots,
    _run,
    _sharing_violation,
    _xset,
)


class NonByteMutationFaultFileSystem(NativeFileSystem):
    def __init__(
        self,
        primitive: str,
        *,
        commit: bool,
        sharing: bool = False,
    ) -> None:
        self.primitive = primitive
        self.commit = commit
        self.sharing = sharing
        self.faults = 0
        self.drift_after_flush = False

    def _fault(self) -> None:
        self.faults += 1
        error = OSError("injected mutation fault")
        if self.sharing:
            error.winerror = 32  # type: ignore[attr-defined]
        raise error

    def rename_new(self, source: Path, target: Path) -> None:
        if self.primitive != "rename":
            return super().rename_new(source, target)
        if self.commit:
            super().rename_new(source, target)
        self._fault()

    def remove_file(self, path: Path) -> None:
        if self.primitive != "remove-file":
            return super().remove_file(path)
        if self.commit:
            super().remove_file(path)
        self._fault()

    def remove_directory(self, path: Path) -> None:
        if self.primitive != "remove-directory":
            return super().remove_directory(path)
        if self.commit:
            super().remove_directory(path)
        self._fault()

    def mkdir_new(self, path: Path) -> None:
        if self.primitive != "mkdir":
            return super().mkdir_new(path)
        if self.commit:
            super().mkdir_new(path)
        self._fault()

    def flush_directory(self, path: Path) -> bool:
        if self.primitive == "flush-directory-drift":
            self.drift_after_flush = True
            self._fault()
        if self.primitive != "flush-directory":
            return super().flush_directory(path)
        self._fault()

    def stat_path(self, path: Path) -> FileStat | None:
        result = super().stat_path(path)
        if (
            self.drift_after_flush
            and path.name == "new.bin"
            and result is not None
        ):
            return replace(result, size=result.size + 1)
        return result


@dataclass(frozen=True)
class _NonByteMutationCase:
    test_id: str
    kind: OperationKind
    primitive: str
    directory_delete: bool
    mutation_state: str
    durable_state: str
    precommit_id: str | None


_NONBYTE_MUTATION_CASES = (
    _NonByteMutationCase(
        "move", OperationKind.MOVE, "rename", False,
        "committed", "target-renamed", "move",
    ),
    _NonByteMutationCase(
        "recase", OperationKind.RECASE, "rename", False,
        "unverified", "recase-state-unverified", None,
    ),
    _NonByteMutationCase(
        "move-durability", OperationKind.MOVE, "flush-directory-drift", False,
        "committed", "move-state-ambiguous", None,
    ),
    _NonByteMutationCase(
        "recase-durability", OperationKind.RECASE, "flush-directory", False,
        "committed", "recase-state-unverified", None,
    ),
    _NonByteMutationCase(
        "trash", OperationKind.TRASH, "rename", False,
        "committed", "target-trashed", None,
    ),
    _NonByteMutationCase(
        "delete-file", OperationKind.DELETE, "remove-file", False,
        "committed", "target-deleted", "delete",
    ),
    _NonByteMutationCase(
        "delete-directory", OperationKind.DELETE, "remove-directory", True,
        "committed", "target-deleted", None,
    ),
    _NonByteMutationCase(
        "mkdir", OperationKind.MKDIR, "mkdir", False,
        "unverified", "directory-present-after-create-attempt", "mkdir",
    ),
)


_COMMITTED_NONBYTE_CASES = tuple(
    pytest.param(
        case.kind,
        case.primitive,
        case.directory_delete,
        case.mutation_state,
        case.durable_state,
        id=case.test_id,
    )
    for case in _NONBYTE_MUTATION_CASES
)


_PRECOMMIT_NONBYTE_CASES = tuple(
    pytest.param(case.kind, case.primitive, id=case.precommit_id)
    for case in _NONBYTE_MUTATION_CASES
    if case.precommit_id is not None
)


@pytest.mark.parametrize(
    ("kind", "primitive", "directory_delete", "mutation_state", "durable_state"),
    _COMMITTED_NONBYTE_CASES,
)
def test_nonbyte_commit_then_raise_degrades_unrecorded_mutation(
    tmp_path: Path,
    kind: OperationKind,
    primitive: str,
    directory_delete: bool,
    mutation_state: str,
    durable_state: str,
) -> None:
    source, target = _roots(tmp_path)
    fs = NonByteMutationFaultFileSystem(primitive, commit=True)
    operation = _nonbyte_mutation_operation(
        source,
        target,
        fs,
        kind,
        directory_delete=directory_delete,
    )
    xset = _xset(_plan(source, target, (operation,)))

    result, events, recorder = _run(xset, fs=fs)

    item = _item_outcome(events)
    assert result.status is SessionState.FAILED
    assert item.detail["mutation_state"] == mutation_state
    assert item.detail["durable_state"] == durable_state
    assert recorder.calls == []
    assert xset.published_evidence == {}
    assert xset.recording_reasons == {
        operation.op_id: ItemRecordingReason.UNRECORDED_MUTATION
    }
    assert xset.recording_issues == ()
    if kind is OperationKind.MOVE:
        assert not (target / "old.bin").exists()
        assert (target / "new.bin").read_bytes() == b"reviewed"
    elif kind is OperationKind.RECASE:
        assert [path.name for path in target.iterdir()] == ["KEEP.txt"]
    elif kind is OperationKind.TRASH:
        assert not (target / "old.bin").exists()
        assert (target / ".synctrash" / str(RUN_ID) / "old.bin").exists()
    elif kind is OperationKind.DELETE:
        assert not (target / operation.target_rel_path).exists()
    else:
        assert (target / "folder").is_dir()


@pytest.mark.parametrize(
    ("kind", "primitive"),
    _PRECOMMIT_NONBYTE_CASES,
)
def test_nonbyte_precommit_failure_keeps_recording_ok_when_state_is_unchanged(
    tmp_path: Path,
    kind: OperationKind,
    primitive: str,
) -> None:
    source, target = _roots(tmp_path)
    fs = NonByteMutationFaultFileSystem(primitive, commit=False)
    operation = _nonbyte_mutation_operation(source, target, fs, kind)
    xset = _xset(_plan(source, target, (operation,)))

    result, events, recorder = _run(xset, fs=fs)

    item = _item_outcome(events)
    assert result.status is SessionState.FAILED
    assert "durable_state" not in item.detail
    assert recorder.calls == []
    assert xset.published_evidence == {}
    assert xset.recording_reasons == {}
    assert xset.recording_issues == ()
    if kind is OperationKind.MOVE:
        assert (target / "old.bin").exists()
        assert not (target / "new.bin").exists()
    elif kind is OperationKind.DELETE:
        assert (target / "old.bin").exists()
    else:
        assert not (target / "folder").exists()


class DestinationAppearedRenameFileSystem(NativeFileSystem):
    def rename_new(self, source: Path, target: Path) -> None:
        target.write_bytes(b"foreign")
        raise FileExistsError(target)


def test_move_failure_with_retained_source_and_occupied_destination_is_ambiguous(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    fs = DestinationAppearedRenameFileSystem()
    operation = _nonbyte_mutation_operation(source, target, fs, OperationKind.MOVE)
    xset = _xset(_plan(source, target, (operation,)))

    result, events, recorder = _run(xset, fs=fs)

    item = _item_outcome(events)
    assert result.status is SessionState.FAILED
    assert result.recording is RecordingStatus.DEGRADED
    assert item.reason == "destination-occupied"
    assert item.detail["source_state"] == "reviewed"
    assert item.detail["destination_state"] == "changed"
    assert item.detail["durable_state"] == "move-state-ambiguous"
    assert recorder.calls == []
    assert (target / "old.bin").read_bytes() == b"reviewed"
    assert (target / "new.bin").read_bytes() == b"foreign"


class PostMoveDurabilityDriftFileSystem(NativeFileSystem):
    def __init__(self, moved: Path) -> None:
        self.moved = moved
        self.faulted = False

    def flush_directory(self, path: Path) -> bool:
        if not self.faulted and self.moved.exists():
            self.moved.unlink()
            self.moved.write_bytes(b"foreign")
            self.faulted = True
            raise PermissionError("injected post-move durability fault")
        return super().flush_directory(path)


def test_committed_move_failure_probes_current_durable_state(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    fs = PostMoveDurabilityDriftFileSystem(target / "new.bin")
    operation = _nonbyte_mutation_operation(source, target, fs, OperationKind.MOVE)
    xset = _xset(_plan(source, target, (operation,)))

    result, events, recorder = _run(xset, fs=fs)

    item = _item_outcome(events)
    assert fs.faulted
    assert result.status is SessionState.FAILED
    assert result.recording is RecordingStatus.DEGRADED
    assert item.detail["mutation_state"] == "committed"
    assert item.detail["source_state"] == "absent"
    assert item.detail["destination_state"] == "changed"
    assert item.detail["durable_state"] == "move-state-ambiguous"
    assert recorder.calls == []
    assert not (target / "old.bin").exists()
    assert (target / "new.bin").read_bytes() == b"foreign"


def test_nonbyte_sharing_retry_retains_committed_mutation_state(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    fs = NonByteMutationFaultFileSystem("rename", commit=True, sharing=True)
    operation = _nonbyte_mutation_operation(source, target, fs, OperationKind.MOVE)
    xset = _xset(_plan(source, target, (operation,)))

    result, events, recorder = _run(
        xset,
        fs=fs,
        policies=_policies(
            failure=BoundedFailurePolicy(retries=1),
            max_retries=1,
        ),
    )

    item = _item_outcome(events)
    assert fs.faults == 1
    assert result.status is SessionState.FAILED
    assert result.recording is RecordingStatus.DEGRADED
    assert item.detail["mutation_state"] == "committed"
    assert item.detail["durable_state"] == "target-renamed"
    assert recorder.calls == []
    assert xset.published_evidence == {}
    assert not (target / "old.bin").exists()
    assert (target / "new.bin").read_bytes() == b"reviewed"


@pytest.mark.parametrize(
    ("escape_stage", "sharing", "expected_reason", "escaped_message"),
    (
        ("policy", False, "io-error", "injected failure-policy escape"),
        (
            "sleep",
            True,
            "sharing-violation",
            "injected retry-sleep escape",
        ),
    ),
)
def test_collaborator_escape_settles_committed_move_from_original_error(
    tmp_path: Path,
    escape_stage: str,
    sharing: bool,
    expected_reason: str,
    escaped_message: str,
) -> None:
    source, target = _roots(tmp_path)
    fs = NonByteMutationFaultFileSystem("rename", commit=True, sharing=sharing)
    operation = _nonbyte_mutation_operation(source, target, fs, OperationKind.MOVE)
    xset = _xset(_plan(source, target, (operation,)))
    recorder = FakeRecorder()
    events: list[object] = []

    class RaisingFailurePolicy:
        def on_item_failed(self, _operation, _error, _attempt):
            raise RuntimeError(escaped_message)

    def failing_sleep(_delay: float) -> None:
        raise RuntimeError(escaped_message)

    policies = _policies(
        failure=(
            RaisingFailurePolicy()
            if escape_stage == "policy"
            else BoundedFailurePolicy(retries=1)
        ),
        max_retries=1,
        sleep=failing_sleep if escape_stage == "sleep" else lambda _delay: None,
    )

    with pytest.raises(RuntimeError, match=escaped_message):
        execute(
            xset,
            RunContext(events.append, lambda: None),
            recorder,
            policies,
            fs,
        )

    item = _item_outcome(events)
    assert xset.status == {operation.op_id: Outcome.FAILED}
    assert xset.recording is RecordingStatus.DEGRADED
    assert item.reason == expected_reason
    assert item.detail["error_type"] == "OSError"
    assert item.detail["message"] == "injected mutation fault"
    assert item.detail["mutation_state"] == "committed"
    assert item.detail["durable_state"] == "target-renamed"
    assert recorder.calls == []
    assert recorder.flushes == 2
    assert not (target / "old.bin").exists()
    assert (target / "new.bin").read_bytes() == b"reviewed"


@pytest.mark.parametrize("pending_present", [False, True])
def test_backstop_validation_failure_preserves_original_error_and_journal(
    tmp_path: Path, pending_present: bool
) -> None:
    source, target = _roots(tmp_path)
    fs = NativeFileSystem()
    operation = _nonbyte_mutation_operation(
        source, target, fs, OperationKind.DELETE
    )
    xset = _xset(_plan(source, target, (operation,)))
    xset.status[operation.op_id] = Outcome.FAILED
    state = executor_runtime._ExecutionState(xset, {})
    state.effects.remember_retry_error(operation.op_id, OSError("prior retry"))
    pending = None
    if pending_present:
        pending = state.effects.retain_pending_settlement(
            operation.op_id,
            executor_runtime._Settled(
                Outcome.FAILED,
                recording_reason=ItemRecordingReason.RECORDING_PREREQUISITE_FAILED,
                recording_detail="flush refused",
            ),
        )
    before = state.effects.snapshot(operation.op_id)
    events: list[object] = []
    context = RunContext(events.append, lambda: None)
    progress = executor_runtime._ProgressTracker(xset, context, _policies())
    primary = RuntimeError("original external error")

    with pytest.raises(RuntimeError) as caught:
        try:
            raise primary
        except RuntimeError as escaped:
            executor_runtime._backstop_operation(
                xset, context, fs, target, state, progress, operation, escaped
            )
            raise

    assert caught.value is primary
    assert len(primary.__notes__) == 1
    assert "accepted settlement" in primary.__notes__[0]
    assert state.effects.has_active_entry(operation.op_id)
    assert state.effects.snapshot(operation.op_id) == before
    assert state.effects.pending_settlement(operation.op_id) is pending
    assert xset.status == {operation.op_id: Outcome.FAILED}
    assert xset.recording_reasons == {}
    assert xset.published_evidence == {}
    assert events == []
    assert (target / "old.bin").read_bytes() == b"reviewed"


def test_backstop_retry_error_and_validation_failure_preserve_pending(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    fs = NativeFileSystem()
    operation = _nonbyte_mutation_operation(
        source, target, fs, OperationKind.DELETE
    )
    xset = _xset(_plan(source, target, (operation,)))
    state = executor_runtime._ExecutionState(xset, {})
    state.effects.set_recording_prerequisite_failure(
        operation.op_id, executor_runtime._RecordingPrerequisiteFailure("refused")
    )
    state.effects.remember_retry_error(
        operation.op_id,
        executor_runtime.OperationFailure(ExecutionReason.RECORDER_FAILED, "retry refused"),
    )
    events: list[object] = []
    offered: list[executor_runtime._Settled] = []
    secondary = OSError("progress failed after acceptance")
    primary = RuntimeError("original external error")

    def emit(event: object) -> None:
        events.append(event)
        if isinstance(event, ItemOutcome):
            pending = state.effects.pending_settlement(operation.op_id)
            assert pending is not None
            offered.append(pending)
        if isinstance(event, Progress) and event.items_done == 1:
            del xset.recording_reasons[operation.op_id]
            raise secondary

    context = RunContext(emit, lambda: None)
    progress = executor_runtime._ProgressTracker(xset, context, _policies())
    progress.start(operation)
    with pytest.raises(RuntimeError) as caught:
        try:
            raise primary
        except RuntimeError as escaped:
            executor_runtime._backstop_operation(
                xset, context, fs, target, state, progress, operation, escaped
            )
            raise

    assert caught.value is primary
    assert len(primary.__notes__) == 2
    assert "progress failed after acceptance" in primary.__notes__[0]
    assert "accepted settlement" in primary.__notes__[1]
    item = _item_outcome(events)
    assert item.reason == ExecutionReason.RECORDER_FAILED.value
    assert item.detail["message"] == "retry refused"
    assert item.recording_reason is ItemRecordingReason.RECORDING_PREREQUISITE_FAILED
    assert item.recording_detail == "refused"
    assert len(offered) == 1
    assert state.effects.pending_settlement(operation.op_id) is offered[0]
    assert state.effects.has_active_entry(operation.op_id)
    assert xset.status == {operation.op_id: Outcome.FAILED}
    assert xset.recording_reasons == {}
    assert (target / "old.bin").read_bytes() == b"reviewed"


def test_accepted_prerequisite_backstop_preserves_external_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source, target = _roots(tmp_path)
    fs = NativeFileSystem()
    operation = _nonbyte_mutation_operation(
        source, target, fs, OperationKind.DELETE
    )
    xset = _xset(_plan(source, target, (operation,)))
    events: list[object] = []
    retired: list[executor_runtime._EffectJournal] = []
    original_retire = executor_runtime._EffectJournal.retire
    primary = OSError("accepted item progress failed")

    class LongRefusalRecorder(FakeRecorder):
        def flush(self) -> None:
            self.flushes += 1
            if self.flushes == 1:
                raise RuntimeError("x" * 1_025)

    def retire(journal: executor_runtime._EffectJournal, op_id: OpId) -> None:
        pending = journal.pending_settlement(op_id)
        assert pending is not None
        assert pending.recording_reason is (
            ItemRecordingReason.RECORDING_PREREQUISITE_FAILED
        )
        retired.append(journal)
        original_retire(journal, op_id)

    def emit(event: object) -> None:
        events.append(event)
        if isinstance(event, Progress) and event.items_done == 1:
            raise primary

    monkeypatch.setattr(executor_runtime._EffectJournal, "retire", retire)
    with pytest.raises(OSError) as caught:
        execute(
            xset, RunContext(emit, lambda: None), LongRefusalRecorder(), _policies(), fs
        )

    assert caught.value is primary
    item = _item_outcome(events)
    assert item.recording_reason is ItemRecordingReason.RECORDING_PREREQUISITE_FAILED
    assert item.recording_detail is None
    assert item.detail_omitted_count == 1
    assert xset.status == {operation.op_id: Outcome.FAILED}
    assert xset.recording_reasons == {
        operation.op_id: ItemRecordingReason.RECORDING_PREREQUISITE_FAILED
    }
    assert len(retired) == 1
    assert not retired[0].has_active_entry(operation.op_id)
    assert all("accepted settlement" not in note for note in primary.__notes__)
    assert (target / "old.bin").read_bytes() == b"reviewed"


def test_checkpoint_exception_finalizes_pending_mkdir_before_propagating(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    fs = NativeFileSystem()
    mkdir = _nonbyte_mutation_operation(source, target, fs, OperationKind.MKDIR)
    (source / "later.bin").write_bytes(b"later")
    (target / "later.bin").write_bytes(b"later")
    source_stat = fs.stat(source, "later.bin")
    target_stat = fs.stat(target, "later.bin")
    assert source_stat is not None and target_stat is not None
    later = _operation(
        2,
        OperationKind.NOOP,
        source_rel_path="later.bin",
        target_rel_path="later.bin",
        source_expected=source_stat,
        target_expected=target_stat,
        intended=source_stat,
    )
    xset = _xset(_plan(source, target, (mkdir, later)))
    recorder = FakeRecorder()
    events: list[object] = []
    checkpoints = 0

    def checkpoint() -> None:
        nonlocal checkpoints
        checkpoints += 1
        if checkpoints == 2:
            raise RuntimeError("injected checkpoint infrastructure escape")

    with pytest.raises(RuntimeError, match="checkpoint infrastructure"):
        execute(
            xset,
            RunContext(events.append, checkpoint),
            recorder,
            _policies(),
            fs,
        )

    item = _item_outcome(events)
    assert xset.status == {mkdir.op_id: Outcome.SUCCEEDED}
    assert item.item_id == str(mkdir.op_id)
    assert item.outcome is Outcome.SUCCEEDED
    assert _recorder_names(recorder) == ["mkdir"]
    assert recorder.flushes == 1
    assert (target / "folder").is_dir()
    assert (target / "later.bin").read_bytes() == b"later"


@pytest.mark.parametrize("reject_persistently", [False, True])
def test_deferred_mkdir_replays_success_after_reliable_sink_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    reject_persistently: bool,
) -> None:
    source, target = _roots(tmp_path)
    fs = NativeFileSystem()
    operation = _nonbyte_mutation_operation(source, target, fs, OperationKind.MKDIR)
    xset = _xset(_plan(source, target, (operation,)))
    recorder = FakeRecorder()
    retained: list[
        tuple[executor_runtime._EffectJournal, executor_runtime._Settled]
    ] = []
    retired: list[OpId] = []
    original_retain = executor_runtime._EffectJournal.retain_pending_settlement
    original_retire = executor_runtime._EffectJournal.retire

    def tracked_retain(
        journal: executor_runtime._EffectJournal,
        op_id: OpId,
        settled: executor_runtime._Settled,
    ) -> executor_runtime._Settled:
        value = original_retain(journal, op_id, settled)
        retained.append((journal, value))
        return value

    def tracked_retire(
        journal: executor_runtime._EffectJournal,
        op_id: OpId,
    ) -> None:
        original_retire(journal, op_id)
        retired.append(op_id)

    monkeypatch.setattr(
        executor_runtime._EffectJournal,
        "retain_pending_settlement",
        tracked_retain,
    )
    monkeypatch.setattr(executor_runtime._EffectJournal, "retire", tracked_retire)
    attempted_items: list[ItemOutcome] = []
    accepted_items: list[ItemOutcome] = []
    progress: list[Progress] = []
    original = OSError("reliable mkdir outcome sink failed")
    secondary = OSError("reliable mkdir outcome sink still failed")

    def emit(body: object) -> None:
        if isinstance(body, ItemOutcome):
            attempted_items.append(body)
            if len(attempted_items) == 1:
                raise original
            if reject_persistently:
                raise secondary
            accepted_items.append(body)
        elif isinstance(body, Progress):
            progress.append(body)

    with pytest.raises(OSError) as raised:
        execute(
            xset,
            RunContext(emit, lambda: None),
            recorder,
            _policies(),
            fs,
        )

    assert raised.value is original
    assert len(attempted_items) == 2
    assert attempted_items[1] == attempted_items[0]
    assert attempted_items[0].outcome is Outcome.SUCCEEDED
    assert attempted_items[0].recording is RecordingStatus.OK
    assert attempted_items[0].recording_reason is None
    assert len(retained) == 2
    journal, pending = retained[0]
    retry_journal, retry_pending = retained[1]
    assert retry_journal is journal
    assert retry_pending is pending
    assert pending.outcome is Outcome.SUCCEEDED
    assert pending.recording_reason is None
    assert pending.published_evidence is None
    assert _recorder_names(recorder) == ["mkdir"]
    assert (target / "folder").is_dir()
    assert xset.published_evidence == {}
    assert xset.recording_reasons == {}

    if reject_persistently:
        assert accepted_items == []
        assert xset.status == {}
        assert retired == []
        assert journal.has_active_entry(operation.op_id)
        assert journal.pending_settlement(operation.op_id) is pending
    else:
        assert accepted_items == [attempted_items[1]]
        assert xset.status == {operation.op_id: Outcome.SUCCEEDED}
        assert retired == [operation.op_id]
        assert not journal.has_active_entry(operation.op_id)
    assert progress
    assert (progress[-1].items_done, progress[-1].items_total) == (
        0 if reject_persistently else 1,
        1,
    )
    assert progress[-1].item_id is None


def test_persistent_item_event_failure_retains_nonbyte_settlement(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source, target = _roots(tmp_path)
    fs = NativeFileSystem()
    operation = _nonbyte_mutation_operation(source, target, fs, OperationKind.MOVE)
    xset = _xset(_plan(source, target, (operation,)))
    recorder = FakeRecorder()
    retained: list[
        tuple[executor_runtime._EffectJournal, executor_runtime._Settled]
    ] = []
    retired: list[OpId] = []
    original_retain = executor_runtime._EffectJournal.retain_pending_settlement
    original_retire = executor_runtime._EffectJournal.retire

    def tracked_retain(
        journal: executor_runtime._EffectJournal,
        op_id: OpId,
        settled: executor_runtime._Settled,
    ) -> executor_runtime._Settled:
        value = original_retain(journal, op_id, settled)
        retained.append((journal, value))
        return value

    def tracked_retire(
        journal: executor_runtime._EffectJournal,
        op_id: OpId,
    ) -> None:
        original_retire(journal, op_id)
        retired.append(op_id)

    monkeypatch.setattr(
        executor_runtime._EffectJournal,
        "retain_pending_settlement",
        tracked_retain,
    )
    monkeypatch.setattr(executor_runtime._EffectJournal, "retire", tracked_retire)

    attempts = 0

    def emit(event: object) -> None:
        nonlocal attempts
        if isinstance(event, ItemOutcome):
            attempts += 1
            raise RuntimeError("injected item-event escape")

    with pytest.raises(RuntimeError, match="item-event escape"):
        execute(
            xset,
            RunContext(emit, lambda: None),
            recorder,
            _policies(),
            fs,
        )

    assert xset.status == {}
    assert attempts == 2
    assert _recorder_names(recorder) == ["moved"]
    assert recorder.flushes == 2
    assert retired == []
    assert len(retained) == 2
    journal, pending = retained[0]
    retry_journal, retry_pending = retained[1]
    assert retry_journal is journal
    assert retry_pending is pending
    assert journal.has_active_entry(operation.op_id)
    assert journal.pending_settlement(operation.op_id) is pending
    assert pending.outcome is Outcome.SUCCEEDED
    assert pending.published_evidence is None
    assert not (target / "old.bin").exists()
    assert (target / "new.bin").read_bytes() == b"reviewed"


def test_cancel_during_nonbyte_retry_settles_committed_mutation(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    fs = NonByteMutationFaultFileSystem("rename", commit=True, sharing=True)
    operation = _nonbyte_mutation_operation(source, target, fs, OperationKind.MOVE)
    xset = _xset(_plan(source, target, (operation,)))
    recorder = FakeRecorder()
    events: list[object] = []
    checkpoints = 0

    def checkpoint() -> None:
        nonlocal checkpoints
        checkpoints += 1
        if checkpoints == 2:
            raise Canceled()

    with pytest.raises(Canceled):
        execute(
            xset,
            RunContext(events.append, checkpoint),
            recorder,
            _policies(),
            fs,
        )

    item = _item_outcome(events)
    assert fs.faults == 1
    assert item.outcome is Outcome.FAILED
    assert item.detail["durable_state"] == "target-renamed"
    assert recorder.calls == []
    assert xset.published_evidence == {}
    assert not (target / "old.bin").exists()
    assert (target / "new.bin").read_bytes() == b"reviewed"


def test_pause_during_nonbyte_retry_settles_committed_mutation_before_pausing(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    fs = NonByteMutationFaultFileSystem("rename", commit=True, sharing=True)
    operation = _nonbyte_mutation_operation(source, target, fs, OperationKind.MOVE)
    xset = _xset(_plan(source, target, (operation,)))
    recorder = FakeRecorder()
    events: list[object] = []
    checkpoints = 0

    def checkpoint() -> None:
        nonlocal checkpoints
        checkpoints += 1
        if checkpoints == 2:
            raise PauseRequested()

    with pytest.raises(PauseRequested):
        execute(
            xset,
            RunContext(events.append, checkpoint),
            recorder,
            _policies(),
            fs,
        )

    item = _item_outcome(events)
    assert fs.faults == 1
    assert item.outcome is Outcome.FAILED
    assert item.detail["mutation_state"] == "committed"
    assert item.detail["durable_state"] == "target-renamed"
    assert xset.recording is RecordingStatus.DEGRADED
    assert recorder.calls == []
    assert xset.published_evidence == {}
    assert not (target / "old.bin").exists()
    assert (target / "new.bin").read_bytes() == b"reviewed"


class NonByteMutationProbeFailureFileSystem(NonByteMutationFaultFileSystem):
    def stat_path(self, path: Path) -> FileStat | None:
        if self.faults:
            raise PermissionError("injected mutation-state probe failure")
        return super().stat_path(path)


def test_nonbyte_probe_failure_conservatively_degrades_recording(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    fs = NonByteMutationProbeFailureFileSystem("rename", commit=False)
    operation = _nonbyte_mutation_operation(source, target, fs, OperationKind.MOVE)
    xset = _xset(_plan(source, target, (operation,)))

    result, events, recorder = _run(xset, fs=fs)

    item = _item_outcome(events)
    assert result.status is SessionState.FAILED
    assert item.detail["mutation_state"] == "unverified"
    assert item.detail["durable_state"] == "move-state-unverified"
    assert "PermissionError" in item.detail["mutation_state_error"]
    assert recorder.calls == []
    assert xset.published_evidence == {}
    assert (target / "old.bin").read_bytes() == b"reviewed"
    assert not (target / "new.bin").exists()


class CreatedDirectoryMetadataFailureFileSystem(NativeFileSystem):
    def __init__(self, target: Path) -> None:
        self.target = target

    def apply_metadata(self, path: Path, *args, **kwargs) -> None:
        if path == self.target:
            raise PermissionError("injected created-directory metadata failure")
        super().apply_metadata(path, *args, **kwargs)


def test_mkdir_deferred_metadata_failure_degrades_created_directory(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    fs = CreatedDirectoryMetadataFailureFileSystem(target / "folder")
    operation = _nonbyte_mutation_operation(source, target, fs, OperationKind.MKDIR)
    xset = _xset(_plan(source, target, (operation,)))

    result, events, recorder = _run(xset, fs=fs)

    item = _item_outcome(events)
    assert result.status is SessionState.FAILED
    assert result.recording is RecordingStatus.DEGRADED
    assert item.detail["mutation_state"] == "committed"
    assert item.detail["durable_state"] == "directory-created"
    assert (target / "folder").is_dir()
    assert recorder.calls == []
    assert xset.published_evidence == {}


class ResumedDirectoryRestoreFileSystem(NativeFileSystem):
    def __init__(self, directory: Path, *, failure: str | None) -> None:
        self.directory = directory
        self.failure = failure
        self.restore_attempts = 0

    def apply_metadata(self, path: Path, *args, **kwargs) -> None:
        if path == self.directory:
            self.restore_attempts += 1
            if self.failure == "before":
                raise PermissionError("injected resumed-directory restore failure")
        super().apply_metadata(path, *args, **kwargs)
        if path == self.directory and self.failure == "after":
            raise PermissionError("injected post-restore failure")


def _resumed_directory_execution(
    source: Path,
    target: Path,
    fs: NativeFileSystem,
) -> tuple[ExecutionSet, PlanOperation, PlanOperation, FileStat]:
    source_directory = source / "folder"
    source_directory.mkdir()
    (source_directory / "child.bin").write_bytes(b"child")
    os.utime(source_directory, ns=(1_000_000_000, 1_000_000_000))
    (target / "folder").mkdir()
    directory_stat = fs.stat(source, "folder")
    child_stat = fs.stat(source, "folder\\child.bin")
    assert directory_stat is not None and child_stat is not None
    mkdir = _operation(
        1,
        OperationKind.MKDIR,
        source_rel_path="folder",
        target_rel_path="folder",
        source_expected=directory_stat,
        target_expected=None,
        intended=directory_stat,
        reason=OperationReason.REQUIRED_DIRECTORY,
    )
    copy = _operation(
        2,
        OperationKind.COPY,
        source_rel_path="folder\\child.bin",
        target_rel_path="folder\\child.bin",
        source_expected=child_stat,
        target_expected=None,
        intended=child_stat,
        dependencies=(mkdir.op_id,),
    )
    xset = _xset(_plan(source, target, (mkdir, copy)))
    xset.status[mkdir.op_id] = Outcome.SUCCEEDED
    return xset, mkdir, copy, directory_stat


def test_resumed_directory_restore_failure_degrades_recording(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    directory = target / "folder"
    fs = ResumedDirectoryRestoreFileSystem(directory, failure="before")
    xset, mkdir, copy, _ = _resumed_directory_execution(source, target, fs)

    result, _, recorder = _run(xset, fs=fs)

    assert fs.restore_attempts == 1
    assert result.status is SessionState.FAILED
    assert result.recording is RecordingStatus.DEGRADED
    assert xset.status[mkdir.op_id] is Outcome.SUCCEEDED
    assert xset.status[copy.op_id] is Outcome.SUCCEEDED
    assert xset.recording_reasons == {}
    assert tuple(issue.reason for issue in xset.recording_issues) == (
        TaskRecordingIssueReason.POST_SETTLEMENT_STATE_DIVERGED,
    )
    assert _recorder_names(recorder) == ["copied"]


def test_resumed_directory_restore_then_raise_keeps_recording_truth(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    directory = target / "folder"
    fs = ResumedDirectoryRestoreFileSystem(directory, failure="after")
    xset, _, _, _ = _resumed_directory_execution(source, target, fs)

    result, _, recorder = _run(xset, fs=fs)

    assert fs.restore_attempts == 1
    assert result.status is SessionState.FAILED
    assert result.recording is RecordingStatus.OK
    assert xset.recording_reasons == {}
    assert xset.recording_issues == ()
    assert _recorder_names(recorder) == ["copied"]


def test_cancel_restores_resumed_directory_metadata_before_unwind(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    directory = target / "folder"
    fs = ResumedDirectoryRestoreFileSystem(directory, failure=None)
    xset, mkdir, copy, intended = _resumed_directory_execution(source, target, fs)
    recorder = FakeRecorder()
    events: list[object] = []

    def checkpoint() -> None:
        raise Canceled()

    with pytest.raises(Canceled):
        execute(
            xset,
            RunContext(events.append, checkpoint),
            recorder,
            _policies(),
            fs,
        )

    restored = fs.stat(target, "folder")
    assert restored is not None
    assert fs.restore_attempts == 1
    assert restored.mtime_ns == intended.mtime_ns
    assert xset.recording is RecordingStatus.OK
    assert xset.status[mkdir.op_id] is Outcome.SUCCEEDED
    assert xset.status[copy.op_id] is Outcome.CANCELED
    assert recorder.calls == []


class ReadonlyReplaceFailureFileSystem(NativeFileSystem):
    def __init__(
        self,
        target: Path,
        *,
        fail_restore: bool,
        fail_probe: bool = False,
        commit_replace: bool = False,
    ) -> None:
        self.target = target
        self.fail_restore = fail_restore
        self.fail_probe = fail_probe
        self.commit_replace = commit_replace
        self.probe_failure_armed = False
        self.restore_attempts = 0

    def replace(self, temp: Path, target: Path) -> None:
        if self.commit_replace:
            super().replace(temp, target)
        raise PermissionError("injected replace failure")

    def apply_metadata(self, path: Path, *args, **kwargs) -> None:
        if path == self.target and kwargs.get("apply_readonly"):
            self.restore_attempts += 1
            if self.fail_restore:
                self.probe_failure_armed = self.fail_probe
                raise PermissionError("injected readonly restoration failure")
        super().apply_metadata(path, *args, **kwargs)

    def stat_path(self, path: Path) -> FileStat | None:
        if path == self.target and self.probe_failure_armed:
            self.probe_failure_armed = False
            raise PermissionError("ordinary publication-state probe unavailable")
        return super().stat_path(path)


class CanceledReadonlyProbeFileSystem(NativeFileSystem):
    def __init__(
        self,
        target: Path,
        *,
        fail_restore: bool,
        commit_replace: bool = False,
    ) -> None:
        self.target = target
        self.fail_restore = fail_restore
        self.commit_replace = commit_replace
        self.restore_attempts = 0
        self.probe_failures = 0

    def replace(self, temp: Path, target: Path) -> None:
        if self.commit_replace:
            super().replace(temp, target)
        raise _sharing_violation("injected replace sharing failure")

    def apply_metadata(self, path: Path, *args, **kwargs) -> None:
        if path == self.target and kwargs.get("apply_readonly"):
            self.restore_attempts += 1
            if self.fail_restore:
                raise _sharing_violation(
                    "injected readonly restoration sharing failure"
                )
        super().apply_metadata(path, *args, **kwargs)

    def stat_path(self, path: Path) -> FileStat | None:
        if path == self.target and self.probe_failures:
            self.probe_failures -= 1
            raise PermissionError("cancel publication-state probe unavailable")
        return super().stat_path(path)


@pytest.mark.parametrize(
    ("fail_restore", "fail_probe", "commit_replace", "retain_backup"),
    (
        (False, False, False, False),
        (True, False, False, False),
        (True, True, False, False),
        (False, False, True, False),
        (True, False, False, True),
        (False, False, True, True),
    ),
    ids=(
        "restored",
        "restore-failed",
        "restore-and-probe-failed",
        "published",
        "restore-failed-with-backup",
        "published-with-backup",
    ),
)
def test_failed_readonly_update_reports_durable_truth(
    tmp_path: Path,
    fail_restore: bool,
    fail_probe: bool,
    commit_replace: bool,
    retain_backup: bool,
) -> None:
    target, live, setup_fs, fs, xset = _readonly_update_setup(
        tmp_path,
        lambda path: ReadonlyReplaceFailureFileSystem(
            path,
            fail_restore=fail_restore,
            fail_probe=fail_probe,
            commit_replace=commit_replace,
        ),
        retain_backup=retain_backup,
    )

    result, events, recorder = _run(xset, fs=fs)

    item = _item_outcome(events)
    restored = fs.stat(target, "readonly.bin")
    assert restored is not None
    assert fs.restore_attempts == (0 if commit_replace else 1)
    assert result.status is SessionState.FAILED
    assert live.read_bytes() == (
        b"new-version" if commit_replace else b"old-version"
    )
    assert recorder.calls == []
    assert xset.published_evidence == {}
    assert not fs.probe_failure_armed
    if commit_replace:
        assert item.outcome is Outcome.FAILED
        assert item.reason == "io-error"
        assert result.recording is RecordingStatus.DEGRADED
        assert not restored.metadata.attributes & 1
        assert item.detail["publish_state"] == "published"
        assert item.detail["target_state"] == "published"
        assert item.detail["durable_state"] == (
            "target-published-with-backup"
            if retain_backup
            else "target-published"
        )
        assert "mutation_state" not in item.detail
        assert "mutation_durable_state" not in item.detail
        if retain_backup:
            assert item.detail["backup_state"] == "retained"
            assert item.detail["backup_path"] == (
                f".synctrash\\{RUN_ID}\\readonly.bin"
            )
    elif fail_probe:
        assert item.outcome is Outcome.FAILED
        assert item.reason == "io-error"
        assert result.recording is RecordingStatus.DEGRADED
        assert not restored.metadata.attributes & 1
        assert dict(item.detail) == {
            "error_type": "PermissionError",
            "message": "injected readonly restoration failure",
            "publish_state": "unverified",
            "published_path": "readonly.bin",
            "durable_state": "publication-unverified",
            "state_error_type": "PermissionError",
            "state_error": "ordinary publication-state probe unavailable",
            "mutation_state": "unverified",
            "mutation_durable_state": "target-metadata-changed-before-publish",
        }
        assert item.recording is RecordingStatus.DEGRADED
        assert item.recording_reason is ItemRecordingReason.UNRECORDED_MUTATION
        assert item.recording_detail == (
            "filesystem mutation may have published but durable state "
            "could not be verified"
        )
    elif fail_restore:
        assert result.recording is RecordingStatus.DEGRADED
        assert not restored.metadata.attributes & 1
        assert item.detail["publish_state"] == "not-published"
        assert item.detail["mutation_state"] == "unverified"
        if retain_backup:
            backup = target / ".synctrash" / str(RUN_ID) / "readonly.bin"
            assert backup.read_bytes() == b"old-version"
            assert item.detail["backup"] == "hardlink"
            assert item.detail["backup_state"] == "retained"
            assert item.detail["backup_metadata"] == "unrepaired"
            assert item.detail["backup_path"] == (
                f".synctrash\\{RUN_ID}\\readonly.bin"
            )
            assert item.detail["durable_state"] == "backup-retained"
            assert item.detail["mutation_durable_state"] == (
                "target-metadata-changed-before-publish"
            )
            assert item.recording is RecordingStatus.DEGRADED
            assert (
                item.recording_reason
                is ItemRecordingReason.UNRECORDED_MUTATION
            )
            assert item.recording_detail == (
                "filesystem mutation may have committed before ledger settlement"
            )
            assert "published_path" not in item.detail
            assert not list(target.glob("*.synctmp-*"))
        else:
            assert item.detail["durable_state"] == (
                "target-metadata-changed-before-publish"
            )
    else:
        assert result.recording is RecordingStatus.OK
        assert restored.metadata.attributes & 1
        assert "durable_state" not in item.detail


@pytest.mark.parametrize(
    ("fail_restore", "commit_replace", "retain_backup"),
    (
        (False, False, False),
        (True, False, False),
        (False, True, False),
        (True, False, True),
        (False, True, True),
    ),
    ids=(
        "restored",
        "restore-failed",
        "published",
        "restore-failed-with-backup",
        "published-with-backup",
    ),
)
def test_cancel_composes_byte_and_readonly_mutation_state(
    tmp_path: Path,
    fail_restore: bool,
    commit_replace: bool,
    retain_backup: bool,
) -> None:
    target, live, setup_fs, fs, xset = _readonly_update_setup(
        tmp_path,
        lambda path: CanceledReadonlyProbeFileSystem(
            path,
            fail_restore=fail_restore,
            commit_replace=commit_replace,
        ),
        retain_backup=retain_backup,
    )
    recorder = FakeRecorder()
    cancel_requested = False
    events: list[object] = []

    def sleep(_delay: float) -> None:
        nonlocal cancel_requested
        if not commit_replace and not retain_backup:
            fs.probe_failures = 1
        cancel_requested = True

    def checkpoint() -> None:
        if cancel_requested:
            raise Canceled()

    with pytest.raises(Canceled):
        execute(
            xset,
            RunContext(events.append, checkpoint),
            recorder,
            _policies(sleep=sleep),
            fs,
        )

    item = _item_outcome(events)
    observed = setup_fs.stat(target, "readonly.bin")
    assert observed is not None
    assert fs.probe_failures == 0
    assert item.outcome is Outcome.FAILED
    assert recorder.calls == []
    assert xset.published_evidence == {}
    assert not list(target.glob("*.synctmp-*"))
    if commit_replace:
        assert fs.restore_attempts == 0
        assert item.reason == "canceled-after-publish"
        assert item.detail["publish_state"] == "published"
        assert item.detail["durable_state"] == (
            "target-published-with-backup"
            if retain_backup
            else "target-published"
        )
        assert "mutation_state" not in item.detail
        assert "mutation_durable_state" not in item.detail
        assert xset.recording is RecordingStatus.DEGRADED
        assert live.read_bytes() == b"new-version"
        assert not observed.metadata.attributes & 1
        if retain_backup:
            assert item.detail["backup_state"] == "retained"
            assert item.detail["backup_path"] == (
                f".synctrash\\{RUN_ID}\\readonly.bin"
            )
    elif fail_restore:
        assert fs.restore_attempts == 1
        assert item.reason == "canceled-after-mutation"
        assert xset.recording is RecordingStatus.DEGRADED
        assert not observed.metadata.attributes & 1
        assert item.detail["mutation_state"] == "unverified"
        assert item.detail["mutation_durable_state"] == (
            "target-metadata-changed-before-publish"
        )
        assert item.recording is RecordingStatus.DEGRADED
        assert item.recording_reason is ItemRecordingReason.UNRECORDED_MUTATION
        if retain_backup:
            backup = target / ".synctrash" / str(RUN_ID) / "readonly.bin"
            assert backup.read_bytes() == b"old-version"
            assert item.detail["backup"] == "hardlink"
            assert item.detail["backup_state"] == "retained"
            assert item.detail["backup_metadata"] == "unrepaired"
            assert item.detail["backup_path"] == (
                f".synctrash\\{RUN_ID}\\readonly.bin"
            )
            assert item.detail["durable_state"] == "backup-retained"
    else:
        assert fs.restore_attempts == 1
        assert item.reason == "io-error"
        assert xset.recording is RecordingStatus.OK
        assert observed.metadata.attributes & 1
        assert "mutation_state" not in item.detail
        assert "mutation_durable_state" not in item.detail
        assert "recording" not in item.detail
    if not commit_replace:
        if retain_backup:
            assert item.detail["publish_state"] == "not-published"
            assert item.detail["durable_state"] == "backup-retained"
            assert "state_error_type" not in item.detail
            assert "state_error" not in item.detail
        else:
            assert item.detail["publish_state"] == "unverified"
            assert item.detail["durable_state"] == "unverified"
            assert item.detail["state_error_type"] == "PermissionError"
            assert item.detail["state_error"] == (
                "cancel publication-state probe unavailable"
            )
        assert live.read_bytes() == b"old-version"


class FailingReadonlyDeleteFileSystem(NativeFileSystem):
    def __init__(self, target: Path, *, fail_restore: bool) -> None:
        self.target = target
        self.fail_restore = fail_restore
        self.restore_attempts = 0

    def remove_file(self, path: Path) -> None:
        raise PermissionError("injected delete failure")

    def apply_metadata(self, path: Path, *args, **kwargs) -> None:
        if path == self.target and kwargs.get("apply_readonly"):
            self.restore_attempts += 1
            if self.fail_restore:
                raise PermissionError("injected readonly restoration failure")
        super().apply_metadata(path, *args, **kwargs)


@pytest.mark.parametrize("fail_restore", [False, True], ids=("restored", "restore-failed"))
def test_failed_readonly_delete_reports_restoration_truth(
    tmp_path: Path,
    fail_restore: bool,
) -> None:
    source, target = _roots(tmp_path)
    live = target / "readonly.bin"
    live.write_bytes(b"keep")
    setup_fs = NativeFileSystem()
    expected = setup_fs.stat(target, "readonly.bin")
    assert expected is not None
    _make_readonly(setup_fs, live, expected)
    fs = FailingReadonlyDeleteFileSystem(live, fail_restore=fail_restore)
    expected = fs.stat(target, "readonly.bin")
    assert expected is not None
    operation = _operation(
        1,
        OperationKind.DELETE,
        source_rel_path=None,
        target_rel_path="readonly.bin",
        source_expected=None,
        target_expected=expected,
        intended=None,
    )
    xset = _xset(_plan(source, target, (operation,)))

    result, events, recorder = _run(xset, fs=fs)

    item = _item_outcome(events)
    restored = fs.stat(target, "readonly.bin")
    assert result.status is SessionState.FAILED
    assert live.read_bytes() == b"keep"
    assert restored is not None
    assert fs.restore_attempts == 1
    assert recorder.calls == []
    assert xset.published_evidence == {}
    if fail_restore:
        assert result.recording is RecordingStatus.DEGRADED
        assert not restored.metadata.attributes & 1
        assert item.detail["mutation_state"] == "unverified"
        assert item.detail["durable_state"] == "target-changed-after-delete-attempt"
    else:
        assert result.recording is RecordingStatus.OK
        assert restored.metadata.attributes & 1
        assert "durable_state" not in item.detail
