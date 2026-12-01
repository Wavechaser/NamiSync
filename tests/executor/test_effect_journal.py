from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path, PureWindowsPath

import pytest

import namisync.modules.executor.runtime as executor_runtime
from namisync.core.evidence import Outcome
from namisync.core.events import ItemOutcome, Progress
from namisync.core.execution import CopyDigest, ExecutionReason, ItemRecordingReason
from namisync.core.models import FileStat
from namisync.core.planning import OpId, OperationKind
from namisync.core.session import RunContext, SessionState
from namisync.modules.executor import NativeFileSystem, execute

from _executor_fixtures import (
    RUN_ID,
    FakeRecorder,
    _operation,
    _plan,
    _policies,
    _nonbyte_mutation_operation,
    _roots,
    _xset,
)


def test_effect_settlement_reducer_policy_matrix() -> None:
    PC = executor_runtime._PublicationClassification
    MC = executor_runtime._MutationClassification
    MS = executor_runtime._MutationState
    DS = executor_runtime._DurableState
    ordinary = executor_runtime._TerminalCause(
        executor_runtime._TerminalKind.ORDINARY_FAILURE,
        ExecutionReason.TARGET_DRIFT,
        "OperationFailure",
        "operation failed",
    )
    canceled = executor_runtime._TerminalCause(
        executor_runtime._TerminalKind.CANCELLATION,
        ExecutionReason.CANCELED,
        "Canceled",
        "execution canceled",
    )
    state_probe = executor_runtime._ProbeDiagnostic(
        ExecutionReason.TARGET_MISSING,
        "OperationFailure",
        "state unknown",
    )
    backup = executor_runtime._BackupVerdict(
        ".synctrash\\run\\file.bin",
        executor_runtime._BackupState.RETAINED,
        metadata="unrepaired",
    )

    def publication(
        classification: executor_runtime._PublicationClassification,
        *,
        kind: OperationKind = OperationKind.COPY,
        detail: dict[str, object] | None = None,
        target: executor_runtime._TargetState | None = None,
        retained_backup: bool = False,
        probe: executor_runtime._ProbeDiagnostic | None = None,
    ) -> executor_runtime._PublicationVerdict:
        return executor_runtime._PublicationVerdict(
            classification,
            kind,
            "file.bin",
            {} if detail is None else detail,
            target_state=target,
            backup=backup if retained_backup else None,
            probe_error=probe,
        )

    def mutation(
        classification: executor_runtime._MutationClassification,
        state: executor_runtime._MutationState,
        durable: executor_runtime._DurableState,
        *,
        kind: OperationKind = OperationKind.DELETE,
    ) -> executor_runtime._MutationVerdict:
        return executor_runtime._MutationVerdict(
            classification,
            kind,
            state,
            durable,
        )

    unchanged = mutation(MC.UNCHANGED, MS.NOT_COMMITTED, DS.TARGET_RETAINED)
    durable = mutation(MC.DURABLE, MS.COMMITTED, DS.TARGET_DELETED)
    ambiguous = mutation(
        MC.AMBIGUOUS, MS.UNVERIFIED, DS.TARGET_CHANGED_AFTER_DELETE_ATTEMPT
    )
    unreadable = mutation(MC.UNREADABLE, MS.UNVERIFIED, DS.DELETE_STATE_UNVERIFIED)
    mutation_error = "filesystem mutation may have committed before ledger settlement"
    unverified_error = (
        "filesystem mutation may have published but durable state could not be verified"
    )
    published_error = "published filesystem mutation failed before ledger settlement"
    canceled_publish = (
        "cancellation interrupted settlement of a published filesystem mutation"
    )
    canceled_mutation = (
        "cancellation interrupted settlement after a mutation attempt"
    )

    @dataclass(frozen=True, slots=True)
    class Expected:
        outcome: Outcome = Outcome.FAILED
        reason: ExecutionReason = ExecutionReason.TARGET_DRIFT
        degrade: bool = True
        publish: str | None = None
        durable: str | None = None
        sibling: str | None = None
        recording_reason: ItemRecordingReason | None = (
            ItemRecordingReason.UNRECORDED_MUTATION
        )
        recording_detail: str | None = mutation_error

    # Selected precedence axes only; operation tests retain probe and timing coverage.
    cases = [
        (
            "ordinary-retained-backup",
            ordinary,
            publication(
                PC.NOT_PUBLISHED,
                kind=OperationKind.UPDATE,
                detail={"durable_state": "misleading"},
                retained_backup=True,
            ),
            None,
            Expected(
                degrade=False,
                publish="not-published",
                durable="backup-retained",
                recording_reason=None,
                recording_detail=None,
            ),
        ),
        (
            "ordinary-unverified-plus-ambiguous",
            ordinary,
            publication(
                PC.UNVERIFIED,
                detail={"recording": "misleading", "recording_error": "misleading"},
                probe=state_probe,
            ),
            ambiguous,
            Expected(
                publish="unverified",
                durable="publication-unverified",
                sibling="target-changed-after-delete-attempt",
                recording_detail=unverified_error,
            ),
        ),
        (
            "ordinary-confirmed-suppresses-sibling",
            ordinary,
            publication(
                PC.CONFIRMED,
                target=executor_runtime._TargetState.PUBLISHED,
            ),
            unreadable,
            Expected(
                publish="published",
                durable="target-published",
                recording_detail=published_error,
            ),
        ),
        (
            "cancel-not-published",
            canceled,
            publication(PC.NOT_PUBLISHED),
            unchanged,
            Expected(
                outcome=Outcome.CANCELED,
                reason=ExecutionReason.CANCELED,
                degrade=False,
                publish="not-published",
                durable="target-not-published",
                recording_reason=None,
                recording_detail=None,
            ),
        ),
        (
            "cancel-confirmed-suppresses-sibling",
            canceled,
            publication(
                PC.CONFIRMED,
                target=executor_runtime._TargetState.PUBLISHED,
            ),
            unreadable,
            Expected(
                reason=ExecutionReason.CANCELED_AFTER_PUBLISH,
                publish="published",
                durable="target-published",
                recording_detail=canceled_publish,
            ),
        ),
        (
            "cancel-unverified-retained-backup",
            canceled,
            publication(
                PC.UNVERIFIED,
                kind=OperationKind.UPDATE,
                detail={"durable_state": "misleading"},
                retained_backup=True,
                probe=state_probe,
            ),
            None,
            Expected(
                reason=ExecutionReason.TARGET_MISSING,
                degrade=False,
                publish="unverified",
                durable="backup-retained",
                recording_reason=None,
                recording_detail=None,
            ),
        ),
        (
            "cancel-unverified-plus-mutation",
            canceled,
            publication(
                PC.UNVERIFIED,
                probe=state_probe,
            ),
            ambiguous,
            Expected(
                reason=ExecutionReason.CANCELED_AFTER_MUTATION,
                publish="unverified",
                durable="unverified",
                sibling="target-changed-after-delete-attempt",
            ),
        ),
        ("ordinary-unchanged", ordinary, None, unchanged, None),
    ]
    for name, verdict in (
        ("durable", durable),
        ("ambiguous", ambiguous),
        ("unreadable", unreadable),
    ):
        wanted = Expected(durable=verdict.durable_state.value)
        cases.append((f"ordinary-{name}", ordinary, None, verdict, wanted))

    details: dict[str, dict[str, object]] = {}
    for name, cause, published, attempted, expected in cases:
        before = None if published is None else dict(published.base_detail)
        reduction = executor_runtime._reduce_effect_settlement(
            cause,
            published,
            attempted,
        )
        if reduction is None:
            actual = None
        else:
            detail = reduction.settled.detail
            details[name] = detail
            actual = Expected(
                outcome=reduction.settled.outcome,
                reason=reduction.settled.reason,
                degrade=reduction.recording_reason is not None,
                publish=detail.get("publish_state"),
                durable=detail.get("durable_state"),
                sibling=detail.get("mutation_durable_state"),
                recording_reason=reduction.recording_reason,
                recording_detail=reduction.recording_detail,
            )
            assert reduction.settled.published_evidence is None, name
            assert reduction.recording_reason is (
                ItemRecordingReason.UNRECORDED_MUTATION
                if expected.degrade
                else None
            ), name
            assert "recording" not in detail, name
            assert "recording_error" not in detail, name
        assert actual == expected, name
        assert published is None or published.base_detail == before, name

    assert details["ordinary-unverified-plus-ambiguous"]["state_error"] == (
        "state unknown"
    )
    assert details["cancel-unverified-retained-backup"]["backup_state"] == (
        "retained"
    )
    assert details["ordinary-retained-backup"]["message"] == "operation failed"
    assert details["cancel-unverified-plus-mutation"]["message"] == (
        canceled_mutation
    )
    for name in (
        "ordinary-confirmed-suppresses-sibling",
        "cancel-confirmed-suppresses-sibling",
    ):
        assert "mutation_state" not in details[name]


class SettlementObservationFileSystem(NativeFileSystem):
    def __init__(
        self,
        observations: dict[Path, FileStat | None | Exception],
        *,
        labels: dict[Path, str] | None = None,
    ) -> None:
        self.observations = {
            os.path.normcase(os.path.normpath(str(path))): observed
            for path, observed in observations.items()
        }
        self.labels = {
            os.path.normcase(os.path.normpath(str(path))): label
            for path, label in (labels or {}).items()
        }
        self.trace: list[str] = []

    def revalidate_root(self, root: Path, **_kwargs: object) -> None:
        return None

    def resolve(self, root: Path, relative_path: str, *, must_exist: bool) -> Path:
        del must_exist
        return root.joinpath(*PureWindowsPath(relative_path).parts)

    def revalidate_trash_destination(self, *_args: object) -> None:
        self.trace.append("revalidate-backup-destination")
        return None

    def stat_path(self, path: Path) -> FileStat | None:
        key = os.path.normcase(os.path.normpath(str(path)))
        if key in self.labels:
            self.trace.append(f"stat-{self.labels[key]}")
        if key not in self.observations:
            raise AssertionError(f"unexpected settlement observation: {path}")
        observed = self.observations[key]
        if isinstance(observed, Exception):
            raise observed
        return observed


@dataclass(frozen=True, slots=True)
class PublicationObservationCase:
    id: str
    kind: OperationKind
    published: bool
    temp: str
    target: str
    classification: str
    target_state: str | None
    temp_state: str | None
    target_state_error: tuple[str, str, str] | None
    probe_error: tuple[str, str, str] | None
    probe_order: tuple[str, ...]


_PUBLICATION_OBSERVATION_CASES = (
    PublicationObservationCase("copy-published-expected", OperationKind.COPY, True, "not-probed", "prepared", "confirmed", "published", None, None, None, ("target",)),
    PublicationObservationCase("copy-published-missing", OperationKind.COPY, True, "not-probed", "absent", "confirmed", "missing-after-publish", None, None, None, ("target",)),
    PublicationObservationCase("copy-published-changed", OperationKind.COPY, True, "not-probed", "foreign", "confirmed", "changed-after-publish", None, None, None, ("target",)),
    PublicationObservationCase("copy-published-unreadable", OperationKind.COPY, True, "not-probed", "published-error", "confirmed", "unverified-after-publish", None, ("io-error", "PermissionError", "published target probe unavailable"), None, ("target",)),
    PublicationObservationCase("update-published-expected", OperationKind.UPDATE, True, "not-probed", "prepared", "confirmed", "published", None, None, None, ("target",)),
    PublicationObservationCase("update-published-missing", OperationKind.UPDATE, True, "not-probed", "absent", "confirmed", "missing-after-publish", None, None, None, ("target",)),
    PublicationObservationCase("update-published-changed", OperationKind.UPDATE, True, "not-probed", "foreign", "confirmed", "changed-after-publish", None, None, None, ("target",)),
    PublicationObservationCase("update-published-unreadable", OperationKind.UPDATE, True, "not-probed", "published-error", "confirmed", "unverified-after-publish", None, ("io-error", "PermissionError", "published target probe unavailable"), None, ("target",)),
    PublicationObservationCase("copy-unpublished-intact-absent", OperationKind.COPY, False, "prepared", "absent", "not-published", None, None, None, None, ("temp", "target")),
    PublicationObservationCase("copy-unpublished-intact-reviewed-old", OperationKind.COPY, False, "prepared", "reviewed-old", "not-published", "unexpectedly-present-before-publish", None, None, None, ("temp", "target")),
    PublicationObservationCase("copy-unpublished-intact-foreign", OperationKind.COPY, False, "prepared", "foreign", "not-published", "unexpectedly-present-before-publish", None, None, None, ("temp", "target")),
    PublicationObservationCase("update-unpublished-intact-absent", OperationKind.UPDATE, False, "prepared", "absent", "not-published", "missing-before-publish", None, None, None, ("temp", "target")),
    PublicationObservationCase("update-unpublished-intact-reviewed-old", OperationKind.UPDATE, False, "prepared", "reviewed-old", "not-published", None, None, None, None, ("temp", "target")),
    PublicationObservationCase("update-unpublished-intact-foreign", OperationKind.UPDATE, False, "prepared", "foreign", "not-published", "changed-before-publish", None, None, None, ("temp", "target")),
    PublicationObservationCase("copy-unpublished-changed-absent", OperationKind.COPY, False, "foreign", "absent", "not-published", "absent-before-publish", "changed-before-publish", None, None, ("temp", "target")),
    PublicationObservationCase("copy-unpublished-changed-reviewed-old", OperationKind.COPY, False, "foreign", "reviewed-old", "unverified", "present", "unexpected", None, ("target-drift", "OperationFailure", "cannot classify prepared versus published state during cancel settlement"), ("temp", "target")),
    PublicationObservationCase("copy-unpublished-changed-foreign", OperationKind.COPY, False, "foreign", "foreign", "unverified", "present", "unexpected", None, ("target-drift", "OperationFailure", "cannot classify prepared versus published state during cancel settlement"), ("temp", "target")),
    PublicationObservationCase("update-unpublished-changed-absent", OperationKind.UPDATE, False, "foreign", "absent", "unverified", "missing", "unexpected", None, ("target-missing", "OperationFailure", "cannot classify live versus published update during cancel settlement"), ("temp", "target")),
    PublicationObservationCase("update-unpublished-changed-reviewed-old", OperationKind.UPDATE, False, "foreign", "reviewed-old", "not-published", "retained-before-publish", "changed-before-publish", None, None, ("temp", "target")),
    PublicationObservationCase("update-unpublished-changed-foreign", OperationKind.UPDATE, False, "foreign", "foreign", "unverified", "present", "unexpected", None, ("target-drift", "OperationFailure", "cannot classify live versus published update during cancel settlement"), ("temp", "target")),
    PublicationObservationCase("copy-unpublished-missing-absent", OperationKind.COPY, False, "absent", "absent", "unverified", "missing", "missing", None, ("target-missing", "OperationFailure", "cannot classify prepared versus published state during cancel settlement"), ("temp", "target")),
    PublicationObservationCase("copy-unpublished-missing-prepared", OperationKind.COPY, False, "absent", "prepared", "confirmed", "published", None, None, None, ("temp", "target")),
    PublicationObservationCase("copy-unpublished-missing-foreign", OperationKind.COPY, False, "absent", "foreign", "confirmed", "changed-after-publish", None, None, None, ("temp", "target")),
    PublicationObservationCase("update-unpublished-missing-absent", OperationKind.UPDATE, False, "absent", "absent", "unverified", "missing", "missing", None, ("target-missing", "OperationFailure", "cannot classify live versus published update during cancel settlement"), ("temp", "target")),
    PublicationObservationCase("update-unpublished-missing-prepared", OperationKind.UPDATE, False, "absent", "prepared", "confirmed", "published", None, None, None, ("temp", "target")),
    PublicationObservationCase("update-unpublished-missing-foreign", OperationKind.UPDATE, False, "absent", "foreign", "confirmed", "changed-after-publish", None, None, None, ("temp", "target")),
    PublicationObservationCase("copy-temp-probe-error", OperationKind.COPY, False, "temp-error", "not-probed", "unverified", None, None, None, ("io-error", "PermissionError", "temp probe unavailable"), ("temp",)),
    PublicationObservationCase("copy-target-probe-error", OperationKind.COPY, False, "prepared", "target-error", "unverified", None, None, None, ("io-error", "PermissionError", "target probe unavailable"), ("temp", "target")),
    PublicationObservationCase("update-temp-probe-error", OperationKind.UPDATE, False, "temp-error", "not-probed", "unverified", None, None, None, ("io-error", "PermissionError", "temp probe unavailable"), ("temp",)),
    PublicationObservationCase("update-target-probe-error", OperationKind.UPDATE, False, "prepared", "target-error", "unverified", None, None, None, ("io-error", "PermissionError", "target probe unavailable"), ("temp", "target")),
)


def _diagnostic_facts(
    diagnostic: executor_runtime._ProbeDiagnostic | None,
) -> tuple[str, str, str] | None:
    if diagnostic is None:
        return None
    return (
        diagnostic.reason.value,
        diagnostic.type_name,
        diagnostic.message,
    )


@pytest.mark.parametrize(
    "case",
    _PUBLICATION_OBSERVATION_CASES,
    ids=lambda case: case.id,
)
def test_publication_observation_matrix(
    tmp_path: Path,
    case: PublicationObservationCase,
) -> None:
    source, target = _roots(tmp_path)
    native = NativeFileSystem()
    stats: dict[str, FileStat] = {}
    for name, content in (
        ("reviewed-old", b"reviewed-old"),
        ("prepared", b"prepared-publication"),
        ("foreign", b"foreign-publication"),
    ):
        path = source / f"{name}.bin"
        path.write_bytes(content)
        observed = native.stat(source, path.name)
        assert observed is not None
        stats[name] = observed
    assert len({stat.file_identity for stat in stats.values()}) == 3

    target_path = target / "target.bin"
    temp_path = target / "target.bin.synctmp-owned"
    prepared = executor_runtime._PreparedCopy(
        source=source / "prepared.bin",
        target=target_path,
        temp=temp_path,
        digest=CopyDigest(b"\x00" * 16, stats["prepared"].size),
        intended=stats["prepared"],
        finalized=stats["prepared"],
    )
    operation = _operation(
        1,
        case.kind,
        source_rel_path="prepared.bin",
        target_rel_path="target.bin",
        source_expected=stats["prepared"],
        target_expected=(
            stats["reviewed-old"] if case.kind is OperationKind.UPDATE else None
        ),
        intended=stats["prepared"],
    )
    xset = _xset(_plan(source, target, (operation,)))
    if case.kind is OperationKind.UPDATE:
        continuation: executor_runtime._ByteEffect = (
            executor_runtime._UpdateContinuation(
                prepared=prepared,
                prepared_stat=stats["prepared"],
                live_stat=stats["reviewed-old"],
                backup=None,
                detail={"fixture": case.id},
                published=case.published,
                published_stat=stats["prepared"],
            )
        )
    else:
        continuation = executor_runtime._CopyContinuation(
            prepared=prepared,
            prepared_stat=stats["prepared"],
            published=case.published,
            published_stat=stats["prepared"],
            detail={"fixture": case.id},
        )

    values: dict[str, FileStat | None | Exception] = {
        "absent": None,
        "reviewed-old": stats["reviewed-old"],
        "prepared": stats["prepared"],
        "foreign": stats["foreign"],
        "published-error": PermissionError("published target probe unavailable"),
        "temp-error": PermissionError("temp probe unavailable"),
        "target-error": PermissionError("target probe unavailable"),
    }
    observations: dict[Path, FileStat | None | Exception] = {}
    if case.temp != "not-probed":
        observations[temp_path] = values[case.temp]
    if case.target != "not-probed":
        observations[target_path] = values[case.target]
    fs = SettlementObservationFileSystem(
        observations,
        labels={temp_path: "temp", target_path: "target"},
    )

    verdict = executor_runtime._observe_publication(
        operation,
        continuation,
        fs,
        target,
        xset,
    )

    assert verdict.classification.value == case.classification
    assert (
        None if verdict.target_state is None else verdict.target_state.value
    ) == case.target_state
    assert (
        None if verdict.temp_state is None else verdict.temp_state.value
    ) == case.temp_state
    assert _diagnostic_facts(verdict.target_state_error) == case.target_state_error
    assert _diagnostic_facts(verdict.probe_error) == case.probe_error
    assert verdict.base_detail == {"fixture": case.id}
    assert verdict.backup is None
    assert verdict.move_update is None
    assert fs.trace == [f"stat-{probe}" for probe in case.probe_order]


def test_update_publication_observes_backup_before_temp_and_target(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    native = NativeFileSystem()
    (source / "prepared.bin").write_bytes(b"prepared-publication")
    (source / "reviewed-old.bin").write_bytes(b"reviewed-old")
    prepared_stat = native.stat(source, "prepared.bin")
    reviewed_old = native.stat(source, "reviewed-old.bin")
    assert prepared_stat is not None and reviewed_old is not None
    assert prepared_stat.file_identity != reviewed_old.file_identity

    target_path = target / "target.bin"
    temp_path = target / "target.bin.synctmp-owned"
    backup_path = target / ".synctrash" / str(RUN_ID) / "target.bin"
    prepared = executor_runtime._PreparedCopy(
        source=source / "prepared.bin",
        target=target_path,
        temp=temp_path,
        digest=CopyDigest(b"\x00" * 16, prepared_stat.size),
        intended=prepared_stat,
        finalized=prepared_stat,
    )
    continuation = executor_runtime._UpdateContinuation(
        prepared=prepared,
        prepared_stat=prepared_stat,
        live_stat=reviewed_old,
        backup=executor_runtime._UpdateBackup(
            backup_path,
            "copy",
            published_stat=reviewed_old,
        ),
        detail={},
    )
    operation = _operation(
        1,
        OperationKind.UPDATE,
        source_rel_path="prepared.bin",
        target_rel_path="target.bin",
        source_expected=prepared_stat,
        target_expected=reviewed_old,
        intended=prepared_stat,
    )
    xset = _xset(_plan(source, target, (operation,)))
    fs = SettlementObservationFileSystem(
        {
            backup_path: reviewed_old,
            temp_path: prepared_stat,
            target_path: reviewed_old,
        },
        labels={backup_path: "backup", temp_path: "temp", target_path: "target"},
    )

    verdict = executor_runtime._observe_publication(
        operation,
        continuation,
        fs,
        target,
        xset,
    )

    assert verdict.classification is executor_runtime._PublicationClassification.NOT_PUBLISHED
    assert verdict.backup is not None
    assert verdict.backup.state is executor_runtime._BackupState.RETAINED
    assert fs.trace == [
        "revalidate-backup-destination",
        "stat-backup",
        "stat-temp",
        "stat-target",
    ]


def _ordinary_settlement_cause() -> executor_runtime._TerminalCause:
    return executor_runtime._TerminalCause(
        executor_runtime._TerminalKind.ORDINARY_FAILURE,
        ExecutionReason.TARGET_DRIFT,
        "OperationFailure",
        "operation failed",
    )


def test_mutation_observer_and_reducer_cover_restored_missing_and_unreadable_states(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    reviewed_path = target / "reviewed.bin"
    reviewed_path.write_bytes(b"reviewed")
    reviewed = NativeFileSystem().stat(target, "reviewed.bin")
    assert reviewed is not None
    xset = _xset(_plan(source, target, ()))
    state = executor_runtime._ExecutionState(xset, {})
    trash_destination = target / ".synctrash" / str(RUN_ID) / "trash.bin"

    cases = (
        (
            "move-restored",
            executor_runtime._MutationAttempt(
                OperationKind.MOVE,
                target / "move-old.bin",
                reviewed,
                secondary=target / "move-new.bin",
                destination_relative="move-new.bin",
                committed=True,
            ),
            {
                target / "move-old.bin": reviewed,
                target / "move-new.bin": None,
            },
            executor_runtime._MutationClassification.DURABLE,
            executor_runtime._DurableState.SOURCE_RESTORED_AFTER_MOVE,
        ),
        (
            "trash-restored",
            executor_runtime._MutationAttempt(
                OperationKind.TRASH,
                target / "trash.bin",
                reviewed,
                secondary=trash_destination,
                destination_relative=f".synctrash\\{RUN_ID}\\trash.bin",
                trash_source_relative="trash.bin",
                committed=True,
            ),
            {
                target / "trash.bin": reviewed,
                trash_destination: None,
            },
            executor_runtime._MutationClassification.DURABLE,
            executor_runtime._DurableState.SOURCE_RESTORED_AFTER_TRASH,
        ),
        (
            "delete-restored",
            executor_runtime._MutationAttempt(
                OperationKind.DELETE,
                target / "delete.bin",
                reviewed,
                committed=True,
            ),
            {target / "delete.bin": reviewed},
            executor_runtime._MutationClassification.DURABLE,
            executor_runtime._DurableState.TARGET_RESTORED_AFTER_DELETE,
        ),
        (
            "mkdir-disappeared",
            executor_runtime._MutationAttempt(
                OperationKind.MKDIR,
                target / "folder",
                None,
                committed=True,
            ),
            {target / "folder": None},
            executor_runtime._MutationClassification.DURABLE,
            executor_runtime._DurableState.DIRECTORY_MISSING_AFTER_CREATE,
        ),
        (
            "delete-unreadable",
            executor_runtime._MutationAttempt(
                OperationKind.DELETE,
                target / "delete-unreadable.bin",
                reviewed,
            ),
            {
                target / "delete-unreadable.bin": PermissionError(
                    "delete state probe unavailable"
                )
            },
            executor_runtime._MutationClassification.UNREADABLE,
            executor_runtime._DurableState.DELETE_STATE_UNVERIFIED,
        ),
        (
            "update-unreadable",
            executor_runtime._MutationAttempt(
                OperationKind.UPDATE,
                target / "update-unreadable.bin",
                reviewed,
            ),
            {
                target / "update-unreadable.bin": PermissionError(
                    "update state probe unavailable"
                )
            },
            executor_runtime._MutationClassification.UNREADABLE,
            executor_runtime._DurableState.UPDATE_STATE_UNVERIFIED,
        ),
    )

    for name, attempt, observations, classification, durable_state in cases:
        verdict = executor_runtime._observe_mutation(
            attempt,
            SettlementObservationFileSystem(observations),
            state,
        )
        assert verdict.classification is classification, name
        assert verdict.durable_state is durable_state, name

        reduction = executor_runtime._reduce_effect_settlement(
            _ordinary_settlement_cause(),
            None,
            verdict,
        )
        assert reduction is not None, name
        assert (
            reduction.recording_reason
            is ItemRecordingReason.UNRECORDED_MUTATION
        ), name
        assert reduction.settled.outcome is Outcome.FAILED, name
        assert reduction.settled.reason is ExecutionReason.TARGET_DRIFT, name
        assert reduction.settled.detail["durable_state"] == durable_state.value, name
        assert reduction.recording_detail == (
            "filesystem mutation may have committed before ledger settlement"
        ), name
        assert "recording" not in reduction.settled.detail, name
        if classification is executor_runtime._MutationClassification.UNREADABLE:
            assert reduction.settled.detail["mutation_state"] == "unverified", name
            assert "mutation_state_error" in reduction.settled.detail, name


def test_published_target_observer_and_reducer_cover_changed_missing_and_unreadable(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    reviewed_path = target / "reviewed.bin"
    reviewed_path.write_bytes(b"reviewed")
    changed_path = target / "changed.bin"
    changed_path.write_bytes(b"changed-version")
    native = NativeFileSystem()
    reviewed = native.stat(target, "reviewed.bin")
    changed = native.stat(target, "changed.bin")
    assert reviewed is not None and changed is not None
    xset = _xset(_plan(source, target, ()))
    published_path = target / "published.bin"

    cases = (
        (
            "changed",
            changed,
            executor_runtime._TargetState.CHANGED_AFTER_PUBLISH,
            executor_runtime._DurableState.TARGET_CHANGED_AFTER_PUBLISH,
        ),
        (
            "missing",
            None,
            executor_runtime._TargetState.MISSING_AFTER_PUBLISH,
            executor_runtime._DurableState.TARGET_MISSING_AFTER_PUBLISH,
        ),
        (
            "unreadable",
            PermissionError("published target probe unavailable"),
            executor_runtime._TargetState.UNVERIFIED_AFTER_PUBLISH,
            executor_runtime._DurableState.TARGET_UNVERIFIED_AFTER_PUBLISH,
        ),
    )

    for name, observed, target_state, durable_state in cases:
        actual_state, diagnostic = executor_runtime._observe_published_target(
            published_path,
            reviewed,
            SettlementObservationFileSystem({published_path: observed}),
            xset,
            target,
        )
        assert actual_state is target_state, name
        assert (diagnostic is not None) is (name == "unreadable"), name

        publication = executor_runtime._PublicationVerdict(
            executor_runtime._PublicationClassification.CONFIRMED,
            OperationKind.COPY,
            "published.bin",
            {},
            target_state=actual_state,
            target_state_error=diagnostic,
        )
        reduction = executor_runtime._reduce_effect_settlement(
            _ordinary_settlement_cause(),
            publication,
            None,
        )
        assert reduction is not None, name
        assert (
            reduction.recording_reason
            is ItemRecordingReason.UNRECORDED_MUTATION
        ), name
        assert reduction.settled.detail["publish_state"] == "published", name
        assert reduction.settled.detail["target_state"] == target_state.value, name
        assert reduction.settled.detail["durable_state"] == durable_state.value, name
        if name == "unreadable":
            assert reduction.settled.detail["target_state_error"] == (
                "PermissionError: published target probe unavailable"
            )


def _journal_copy_effect(tmp_path: Path) -> executor_runtime._CopyContinuation:
    root = tmp_path / "journal"
    root.mkdir()
    source = root / "source.bin"
    source.write_bytes(b"journal")
    stat = NativeFileSystem().stat(root, "source.bin")
    assert stat is not None
    prepared = executor_runtime._PreparedCopy(
        source=source,
        target=root / "target.bin",
        temp=root / "target.bin.synctmp-owned",
        digest=CopyDigest(b"\x00" * 16, len(b"journal")),
        intended=stat,
        finalized=stat,
    )
    return executor_runtime._CopyContinuation(prepared, stat)


def test_effect_journal_retains_independent_channels_until_settlement(
    tmp_path: Path,
) -> None:
    op_id = OpId("1" * 32)
    journal = executor_runtime._EffectJournal()
    byte = _journal_copy_effect(tmp_path)
    mutation = executor_runtime._MutationAttempt(
        OperationKind.UPDATE,
        byte.prepared.target,
        byte.prepared_stat,
    )
    retry_error = PermissionError("retry")

    journal.claim_temporary_path(op_id, byte.prepared.temp)
    journal.install_byte(op_id, byte)
    assert journal.retain_mutation(op_id, mutation) is mutation
    journal.remember_retry_error(op_id, retry_error)

    snapshot = journal.snapshot(op_id)
    assert snapshot == executor_runtime._EffectSnapshot(
        byte=byte,
        mutation=mutation,
        retry_error=retry_error,
        temporary_path=byte.prepared.temp,
    )
    assert journal.has_retained_effect(op_id)
    with pytest.raises(RuntimeError, match="still owns"):
        journal.settle(op_id)
    with pytest.raises(RuntimeError, match="not settled"):
        journal.retire(op_id)

    assert journal.release_temporary_path(
        op_id,
        expected=byte.prepared.temp,
    ) == byte.prepared.temp
    journal.settle(op_id)
    journal.retire(op_id)
    assert journal.snapshot(op_id) == executor_runtime._EffectSnapshot()


def test_effect_journal_retry_error_and_temp_are_not_retained_effects(
    tmp_path: Path,
) -> None:
    op_id = OpId("2" * 32)
    other_op_id = OpId("3" * 32)
    temp = tmp_path / "owned.temp"
    journal = executor_runtime._EffectJournal()
    retry_error = PermissionError("retry")

    journal.remember_retry_error(op_id, retry_error)
    journal.claim_temporary_path(op_id, temp)

    assert not journal.has_retained_effect(op_id)
    assert journal.snapshot(op_id).retry_error is retry_error
    with pytest.raises(RuntimeError, match="already owns"):
        journal.claim_temporary_path(other_op_id, tmp_path / "other.temp")
    with pytest.raises(RuntimeError, match="ownership changed"):
        journal.release_temporary_path(op_id, expected=tmp_path / "wrong.temp")
    assert journal.release_temporary_path(op_id, expected=temp) == temp
    journal.settle(op_id)
    journal.retire(op_id)


def test_effect_journal_reuses_only_the_same_mutation_attempt(tmp_path: Path) -> None:
    op_id = OpId("4" * 32)
    primary = tmp_path / "primary"
    journal = executor_runtime._EffectJournal()
    retained = executor_runtime._MutationAttempt(
        OperationKind.MOVE,
        primary,
        None,
        secondary=tmp_path / "secondary",
    )
    assert journal.retain_mutation(op_id, retained) is retained
    retained.committed = True

    equivalent = executor_runtime._MutationAttempt(
        OperationKind.MOVE,
        primary,
        None,
        secondary=tmp_path / "secondary",
    )
    assert journal.retain_mutation(op_id, equivalent) is retained
    with pytest.raises(RuntimeError, match="changed during retry"):
        journal.retain_mutation(
            op_id,
            executor_runtime._MutationAttempt(
                OperationKind.MOVE,
                primary,
                None,
                secondary=tmp_path / "different",
            ),
        )
    journal.settle(op_id)
    journal.retire(op_id)


def test_effect_journal_rejects_pending_settlement_replacement() -> None:
    op_id = OpId("5" * 32)
    journal = executor_runtime._EffectJournal()
    pending = executor_runtime._Settled(
        Outcome.SUCCEEDED,
        detail={"message": "committed"},
    )

    assert journal.retain_pending_settlement(op_id, pending) is pending
    equivalent = executor_runtime._Settled(
        Outcome.SUCCEEDED,
        detail={"message": "committed"},
    )
    assert journal.retain_pending_settlement(op_id, equivalent) is pending
    assert journal.pending_settlement(op_id) is pending

    with pytest.raises(RuntimeError, match="changed before delivery"):
        journal.retain_pending_settlement(
            op_id,
            executor_runtime._Settled(Outcome.FAILED),
        )
    with pytest.raises(RuntimeError, match="not settled"):
        journal.retire(op_id)

    journal.settle(op_id)
    journal.retire(op_id)
    assert journal.pending_settlement(op_id) is None


def test_prerequisite_composition_is_closed_and_keeps_filesystem_truth() -> None:
    prerequisite = executor_runtime._RecordingPrerequisiteFailure("latest refusal")
    for outcome, reason in (
        (Outcome.FAILED, None),
        (Outcome.FAILED, ItemRecordingReason.RECORDING_PREREQUISITE_FAILED),
        (Outcome.FAILED, ItemRecordingReason.UNRECORDED_MUTATION),
        (Outcome.CANCELED, None),
        (Outcome.SUCCEEDED, ItemRecordingReason.RECORD_WRITE_FAILED),
    ):
        settled = executor_runtime._Settled(
            outcome, ExecutionReason.IO_ERROR, {"message": "filesystem truth"},
            recording_reason=reason,
            recording_detail=None if reason is None else "original detail",
        )
        actual = executor_runtime._compose_recording_cause(settled, prerequisite)
        assert actual.outcome is outcome
        assert actual.reason is settled.reason
        assert actual.detail is settled.detail
        if outcome is Outcome.FAILED and reason is not ItemRecordingReason.UNRECORDED_MUTATION:
            assert actual.recording_reason is ItemRecordingReason.RECORDING_PREREQUISITE_FAILED
            assert actual.recording_detail == "latest refusal"
        else:
            assert actual is settled

    with pytest.raises(RuntimeError, match="recording.cause"):
        executor_runtime._compose_recording_cause(
            executor_runtime._Settled(
                Outcome.FAILED,
                recording_reason=ItemRecordingReason.RECORD_WRITE_FAILED,
            ),
            prerequisite,
        )


@pytest.mark.parametrize("pending_present", [False, True])
def test_duplicate_settle_rejects_without_rewriting_or_retiring(
    tmp_path: Path, pending_present: bool
) -> None:
    source, target = _roots(tmp_path)
    operation = _nonbyte_mutation_operation(
        source, target, NativeFileSystem(), OperationKind.DELETE
    )
    xset = _xset(_plan(source, target, (operation,)))
    xset.status[operation.op_id] = Outcome.FAILED
    state = executor_runtime._ExecutionState(xset, {})
    state.effects.remember_retry_error(operation.op_id, OSError("prior"))
    pending = (
        state.effects.retain_pending_settlement(
            operation.op_id, executor_runtime._Settled(Outcome.FAILED)
        )
        if pending_present else None
    )
    events: list[object] = []
    context = RunContext(events.append, lambda: None)
    progress = executor_runtime._ProgressTracker(xset, context, _policies())

    with pytest.raises(RuntimeError, match="already settled"):
        executor_runtime._settle(
            xset, state, progress, context, operation,
            executor_runtime._Settled(
                Outcome.FAILED,
                recording_reason=ItemRecordingReason.UNRECORDED_MUTATION,
            ),
        )

    assert xset.status == {operation.op_id: Outcome.FAILED}
    assert xset.recording_reasons == {}
    assert state.effects.has_active_entry(operation.op_id)
    assert state.effects.pending_settlement(operation.op_id) is pending
    assert events == []


def test_effect_journal_retires_after_terminal_item_and_progress(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source, target = _roots(tmp_path)
    (source / "file.bin").write_bytes(b"journal-order")
    fs = NativeFileSystem()
    source_stat = fs.stat(source, "file.bin")
    assert source_stat is not None
    operation = _operation(
        1,
        OperationKind.COPY,
        source_rel_path="file.bin",
        target_rel_path="file.bin",
        source_expected=source_stat,
        target_expected=None,
        intended=source_stat,
    )
    xset = _xset(_plan(source, target, (operation,)))
    timeline: list[str] = []
    retired_journals: list[executor_runtime._EffectJournal] = []
    original_retain = executor_runtime._EffectJournal.retain_pending_settlement
    original_settle = executor_runtime._EffectJournal.settle
    original_retire = executor_runtime._EffectJournal.retire

    def tracked_retain(
        journal: executor_runtime._EffectJournal,
        op_id: OpId,
        settled: executor_runtime._Settled,
    ) -> executor_runtime._Settled:
        timeline.append("retain")
        return original_retain(journal, op_id, settled)

    def tracked_settle(
        journal: executor_runtime._EffectJournal,
        op_id: OpId,
    ) -> None:
        entry = journal._entries[op_id]
        assert not entry.settled
        timeline.append("settle")
        original_settle(journal, op_id)

    def tracked_retire(
        journal: executor_runtime._EffectJournal,
        op_id: OpId,
    ) -> None:
        assert journal._entries[op_id].settled
        timeline.append("retire")
        retired_journals.append(journal)
        original_retire(journal, op_id)

    monkeypatch.setattr(
        executor_runtime._EffectJournal,
        "retain_pending_settlement",
        tracked_retain,
    )
    monkeypatch.setattr(executor_runtime._EffectJournal, "settle", tracked_settle)
    monkeypatch.setattr(executor_runtime._EffectJournal, "retire", tracked_retire)

    def emit(body: object) -> None:
        if isinstance(body, ItemOutcome):
            timeline.append("item")
        elif isinstance(body, Progress) and body.items_done == 1:
            timeline.append("progress")

    result = execute(
        xset,
        RunContext(emit, lambda: None),
        FakeRecorder(),
        _policies(),
        fs,
    )

    assert result.status is SessionState.COMPLETED
    assert timeline[:5] == ["retain", "item", "progress", "settle", "retire"]
    assert len(retired_journals) == 1
    assert operation.op_id not in retired_journals[0]._entries
