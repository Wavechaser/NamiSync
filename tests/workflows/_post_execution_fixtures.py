from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from time import monotonic, sleep
from types import SimpleNamespace
from weakref import ref

from namisync.core.events import ItemOutcome
from namisync.core.evidence import (
    Attestation,
    ContentEvidence,
    Outcome,
    Provenance,
    RecordingStatus,
)
from namisync.core.execution import (
    Commitment,
    ExecutionSet,
    ItemRecordingReason,
    PublishedCopyEvidence,
    RecordedCopyIdentity,
    RecordingSpec,
    validated_run_id,
)
from namisync.core.integrity import (
    IntegrityOutcome,
    IntegrityReason,
    IntegrityResult,
    IntegrityRunResult,
    PostCopyCandidate,
    PostCopyRecordIdentity,
    PostCopySelection,
    ReadStrategy,
    RecordDisposition,
    VerifierContext,
)
from namisync.core.models import (
    CapabilityProfile,
    EntryKind,
    FileStat,
    MetadataSnapshot,
    Root,
)
from namisync.core.planning import (
    Assignment,
    DeletionPolicy,
    FilterSet,
    OpId,
    OperationKind,
    OperationReason,
    Plan,
    PlanFingerprint,
    PlanOperation,
    PreservationPolicy,
    plan_fingerprint,
    selection_digest,
)
from namisync.core.pathing import normalize_relative_path
from namisync.core.preflight import ObservedWorld, Verdict
from namisync.core.session import PhaseResult, PhaseStatus, RunContext, SessionState
from namisync.dispatcher import Dispatcher
from namisync.workflows.models import VerifyContinuation


NOW = datetime(2026, 7, 25, tzinfo=timezone.utc)


class _PrivateWorkflowFrameValue:
    pass


def _raise_with_private_workflow_frame(
    error: BaseException,
    references: list[ref[_PrivateWorkflowFrameValue]],
) -> None:
    private = _PrivateWorkflowFrameValue()
    references.append(ref(private))
    raise error


def _stat(size: int, mtime_ns: int = 10) -> FileStat:
    return FileStat(
        EntryKind.FILE,
        size,
        mtime_ns,
        None,
        1,
        MetadataSnapshot(0, None),
    )


def _operation(index: int, size: int = 5) -> PlanOperation:
    intended = _stat(size, 10 + index)
    return PlanOperation(
        op_id=OpId(f"{index:032x}"),
        kind=OperationKind.COPY,
        source_rel_path=f"file-{index}.bin",
        target_rel_path=f"file-{index}.bin",
        source_expected=intended,
        target_expected=None,
        intended=intended,
        content_bytes=size,
        reason=OperationReason.SOURCE_ONLY,
    )


def _plan(*operations: PlanOperation) -> Plan:
    profile = CapabilityProfile("NTFS", 100, True, False, 32767, True, True)
    placeholder = Plan(
        source_root=Root(r"C:\source", "source"),
        target_root=Root(r"D:\target", "target"),
        source_volume_id=None,
        target_volume_id=None,
        source_volume_evidence=None,
        target_volume_evidence=None,
        source_profile=profile,
        target_profile=profile,
        source_complete=True,
        target_complete=True,
        operations=tuple(operations),
        assignment=Assignment("identity", "1", ()),
        preservation=PreservationPolicy(),
        filter_snapshot=FilterSet(),
        deletion_policy=DeletionPolicy.TRASH,
        trash_on_update=True,
        policy_fingerprint="a" * 64,
        required_volumes=frozenset(),
        required_bytes=sum(operation.content_bytes for operation in operations),
        fingerprint=PlanFingerprint("0" * 64),
    )
    return replace(placeholder, fingerprint=plan_fingerprint(placeholder))


def _execution_set(*operations: PlanOperation) -> ExecutionSet:
    plan = _plan(*operations)
    selection = frozenset(operation.op_id for operation in operations)
    return ExecutionSet(
        plan,
        selection,
        validated_run_id("a" * 32),
        commitment=Commitment(
            plan.fingerprint,
            selection_digest(selection),
            NOW,
        ),
    )


def _evidence(
    operation: PlanOperation,
    *,
    recorded: bool = True,
    scope_token: str = "a" * 32,
) -> PublishedCopyEvidence:
    assert operation.intended is not None
    attestation = Attestation(
        ContentEvidence(
            "xxh3_128",
            bytes([int(str(operation.op_id)[-1], 16)]) * 16,
            operation.content_bytes,
            Provenance.COPY_ATTESTED,
            NOW,
        ),
        operation.intended,
    )
    identity = (
        RecordedCopyIdentity(
            row_id=str(int(str(operation.op_id), 16)),
            location_id="9",
            scope_token=scope_token,
            rel_path_key=normalize_relative_path(operation.target_rel_path),
        )
        if recorded
        else None
    )
    return PublishedCopyEvidence(attestation, identity)


def _verify_continuation_fixture(
    *operations: PlanOperation,
) -> VerifyContinuation:
    xset = _execution_set(*operations)
    candidates: list[PostCopyCandidate] = []
    for operation in operations:
        evidence = _evidence(operation)
        xset.status[operation.op_id] = Outcome.SUCCEEDED
        xset.published_evidence[operation.op_id] = evidence
        identity = evidence.recorded_identity
        assert identity is not None
        candidates.append(
            PostCopyCandidate(
                item_id=str(operation.op_id),
                root=Path(xset.plan.target_root.path),
                display_path=operation.target_rel_path,
                expected_stat=evidence.attestation.subject,
                copy_attestation=evidence.attestation,
                recorded_identity=PostCopyRecordIdentity(
                    identity.row_id,
                    identity.location_id,
                    identity.scope_token,
                    identity.rel_path_key,
                ),
            )
        )
    return VerifyContinuation(
        execution_set=xset,
        candidates=PostCopySelection(tuple(candidates)),
        filesystem_status=SessionState.COMPLETED,
        recording=RecordingStatus.OK,
        execute_phase=PhaseResult(
            "execute",
            PhaseStatus.COMPLETED,
            len(operations),
            len(operations),
            sum(operation.content_bytes for operation in operations),
            sum(operation.content_bytes for operation in operations),
        ),
    )


def _settle(
    xset: ExecutionSet,
    context: RunContext,
    operation: PlanOperation,
    *,
    outcome: Outcome = Outcome.SUCCEEDED,
    evidence: PublishedCopyEvidence | None = None,
    recording_reason: ItemRecordingReason | None = None,
) -> ItemOutcome:
    item = ItemOutcome(
        str(operation.op_id),
        operation.kind.value,
        operation.target_rel_path,
        outcome,
        recording=(
            RecordingStatus.DEGRADED
            if recording_reason is not None
            else RecordingStatus.OK
        ),
        recording_reason=recording_reason,
    )
    context.emit(item)
    if evidence is not None:
        xset.published_evidence[operation.op_id] = evidence
    xset.status[operation.op_id] = outcome
    if recording_reason is not None:
        xset.note_item_recording_failure(operation.op_id, recording_reason)
    return item


def _integrity_outcome(
    candidate: PostCopyCandidate,
    *,
    recording: RecordingStatus = RecordingStatus.OK,
    disposition: RecordDisposition | None = RecordDisposition.APPLIED,
) -> IntegrityOutcome:
    identity = candidate.recorded_identity
    return IntegrityOutcome(
        item_id=candidate.item_id,
        row_id=None if identity is None else identity.row_id,
        location_id=None if identity is None else identity.location_id,
        path=candidate.display_path,
        result=IntegrityResult.VERIFIED,
        reason=(
            IntegrityReason.RECORDING_ERROR
            if identity is None
            else (
                IntegrityReason.RECORDING_STALE
                if disposition is RecordDisposition.STALE
                else None
            )
        ),
        read_strategy=ReadStrategy.WINDOWS_UNBUFFERED,
        recording=recording,
        record_disposition=disposition if identity is not None else None,
    )


class _Recording:
    def __init__(
        self,
        *,
        finish_fails: bool = False,
        enter_fails: bool = False,
        exit_fails: bool = False,
    ) -> None:
        self.recorder = object()
        self.finish_fails = finish_fails
        self.enter_fails = enter_fails
        self.exit_fails = exit_fails
        self.finishes: list[tuple[SessionState, RecordingStatus]] = []

    def __enter__(self):
        if self.enter_fails:
            raise OSError("recording enter failed")
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        if self.exit_fails:
            raise OSError("recording exit failed")
        return None

    def finish(
        self,
        status: SessionState,
        recording: RecordingStatus,
    ) -> None:
        self.finishes.append((status, recording))
        if self.finish_fails:
            raise RuntimeError("finish failed")


class _FileSystem:
    def remove_orphaned_temps(self, *args) -> None:
        return None


def _observed_world() -> ObservedWorld:
    return ObservedWorld(
        {},
        {},
        frozenset(),
        {},
        None,
        0,
        None,
        NOW,
    )


def _deps(
    *,
    executor,
    verifier,
    recordings: list[_Recording],
    verdict: Verdict | None = None,
    finished_existing: list[tuple[SessionState, RecordingStatus]] | None = None,
):
    world = _observed_world()

    def finish_existing_recording(
        _spec: RecordingSpec,
        status: SessionState,
        recording: RecordingStatus,
    ) -> None:
        if finished_existing is not None:
            finished_existing.append((status, recording))

    return SimpleNamespace(
        save_execution_details=lambda value: None,
        observer=lambda *args: world,
        observation_fs=object(),
        preflight=lambda review, observed: (
            replace(verdict, observed=observed)
            if verdict is not None
            else Verdict(True, (), observed)
        ),
        open_recording=lambda _spec: (
            recordings.append(_Recording()) or recordings[-1]
        ),
        executor=executor,
        executor_policies=object(),
        executor_fs=_FileSystem(),
        verifier=verifier,
        verifier_context=lambda run: VerifierContext(
            run=run,
            clock=SimpleNamespace(now=lambda: NOW),
            hasher_factory=lambda: None,
        ),
        finish_existing_recording=finish_existing_recording,
    )


def _verify_all(selection, context, recorder) -> IntegrityRunResult:
    del recorder
    outcomes: list[IntegrityOutcome] = []
    for candidate in selection.pending:
        selection.note_bytes_processed(candidate.expected_stat.size)
        outcome = _integrity_outcome(
            candidate,
            recording=(
                RecordingStatus.OK
                if candidate.recorded_identity is not None
                else RecordingStatus.DEGRADED
            ),
        )
        context.run.emit(outcome)
        selection.mark_completed(candidate.item_id, candidate.expected_stat.size)
        outcomes.append(outcome)
    recording = (
        RecordingStatus.DEGRADED
        if any(item.recording is RecordingStatus.DEGRADED for item in outcomes)
        else RecordingStatus.OK
    )
    return IntegrityRunResult(tuple(outcomes), recording)


def _wait_for_session(
    dispatcher: Dispatcher,
    session_id,
    state: SessionState,
    timeout: float = 2.0,
):
    deadline = monotonic() + timeout
    while monotonic() < deadline:
        record = dispatcher.get(session_id)
        if record.state is state and (
            state
            not in {
                SessionState.COMPLETED,
                SessionState.FAILED,
                SessionState.CANCELED,
                SessionState.REFUSED,
            }
            or record.result is not None
        ):
            return record
        sleep(0.005)
    raise AssertionError(
        f"session did not reach {state}: {dispatcher.get(session_id)}"
    )


class _UnrenderableRecordingError(RuntimeError):
    def __init__(self, diagnostic: str = "str") -> None:
        super().__init__("recorder failed")
        self.diagnostic = diagnostic

    def __str__(self) -> str:
        if self.diagnostic == "str":
            raise ValueError("recording message unavailable")
        return super().__str__()

    @property
    def filename(self) -> str:
        raise ValueError("recording filename unavailable")
