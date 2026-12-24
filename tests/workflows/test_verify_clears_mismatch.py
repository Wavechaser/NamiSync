from __future__ import annotations

from dataclasses import replace

import pytest

from namisync.core.events import ItemOutcome
from namisync.core.evidence import Outcome, RecordingStatus
from namisync.core.execution import TaskRecordingIssue, TaskRecordingIssueReason
from namisync.core.integrity import IntegrityOutcome, IntegrityReason, IntegrityResult
from namisync.core.session import OperationResult, PhaseResult, PhaseStatus, SessionState
from namisync.workflows.views import (
    SessionRecordView, operation_result_view, result_item_view, verify_clears_mismatch,
)


VERIFIED, MISMATCHED = IntegrityResult.VERIFIED, IntegrityResult.MISMATCHED
OTHERS = [result for result in IntegrityResult if result not in (VERIFIED, MISMATCHED)]


def _items(files: dict[str, IntegrityResult], phase: str = "verify") -> tuple[IntegrityOutcome, ...]:
    return tuple(IntegrityOutcome(
        f"item-{index}", f"row-{index}", "1", path, result,
        IntegrityReason.HASH_MISMATCH if result is MISMATCHED else None, phase=phase,
    ) for index, (path, result) in enumerate(files.items()))


def _record(kind: str, result: OperationResult) -> SessionRecordView:
    return SessionRecordView(
        "2" * 32, kind, "canceled" if result.canceled else result.status.value, True,
        "2026-01-01T00:00:00+00:00", None, "2026-01-01T00:00:00+00:00", operation_result_view(result))


def _execution(files: dict[str, IntegrityResult], **changes) -> OperationResult:
    return replace(OperationResult(
        SessionState.COMPLETED, items=_items(files),
        phases=(PhaseResult("execute", PhaseStatus.COMPLETED, 1, 1, 1, 1),
                PhaseResult("verify", PhaseStatus.COMPLETED, 1, 1, 1, 1))), **changes)


def _clears(execution: OperationResult, checked: dict[str, IntegrityResult], *,
            kind: str = "verify", found=None, **changes) -> bool:
    check = replace(OperationResult(SessionState.COMPLETED, items=_items(checked, kind)), **changes)
    return verify_clears_mismatch(
        _record("sync-execution", execution),
        (item for item in execution.items if type(item) is IntegrityOutcome) if found is None else found,
        _record(kind, check), tuple(result_item_view(item) for item in check.items))


def test_a_check_clears_it_only_if_it_verified_every_mismatched_file() -> None:
    execution = _execution({"Sub\\a.txt": MISMATCHED, "b.txt": MISMATCHED, "c.txt": VERIFIED})
    assert _clears(execution, {"Sub\\a.txt": VERIFIED, "b.txt": VERIFIED})
    assert _clears(execution, {"SUB\\A.TXT": VERIFIED, "B.txt": VERIFIED, "d.txt": VERIFIED})
    # A new file may take its first baseline.
    assert _clears(execution, {"Sub\\a.txt": VERIFIED, "b.txt": VERIFIED, "d.txt": IntegrityResult.BASELINED})
    for checked in ({"b.txt": VERIFIED}, {"c.txt": VERIFIED}, {},
                    {"Sub\\a.txt": VERIFIED, "b.txt": IntegrityResult.BASELINED}):
        assert not _clears(execution, checked)


@pytest.mark.parametrize("kind", ["baseline", "rebaseline"])
def test_a_check_that_only_accepts_bytes_clears_nothing(kind: str) -> None:
    assert not _clears(_execution({"a.txt": MISMATCHED}), {"a.txt": IntegrityResult.BASELINED}, kind=kind)


@pytest.mark.parametrize("result", [MISMATCHED, *(
    result for result in OTHERS if result is not IntegrityResult.BASELINED)])
def test_a_check_that_found_something_clears_nothing(result: IntegrityResult) -> None:
    assert not _clears(_execution({"a.txt": MISMATCHED}), {"a.txt": VERIFIED, "b.txt": result})


@pytest.mark.parametrize("changes", [
    {"status": SessionState.CANCELED, "canceled": True}, {"status": SessionState.FAILED},
    {"recording": RecordingStatus.DEGRADED, "recording_issues": (
        TaskRecordingIssue(TaskRecordingIssueReason.FINAL_FLUSH_FAILED),)},
    {"audit": RecordingStatus.DEGRADED},
], ids=["canceled", "failed", "recording", "audit"])
def test_an_unsettled_or_canceled_check_clears_nothing(changes) -> None:
    assert not _clears(_execution({"a.txt": MISMATCHED}), {"a.txt": VERIFIED}, **changes)


def test_only_the_mismatch_of_a_sync_is_cleared() -> None:
    found = {"a.txt": MISMATCHED}
    sound = _execution(found)
    copy = ItemOutcome("copy", "copy", "c.txt", Outcome.BLOCKED)
    phases = {status: (sound.phases[0], replace(sound.phases[1], status=status)) for status in PhaseStatus}
    assert _clears(sound, {"a.txt": VERIFIED})
    for name, execution in {
        "failed": replace(sound, status=SessionState.FAILED),
        "partial": replace(sound, items=(*sound.items, copy)),
        "canceled": replace(sound, canceled=True, phases=phases[PhaseStatus.CANCELED]),
        "recording": replace(sound, recording=RecordingStatus.DEGRADED, recording_issues=(
            TaskRecordingIssue(TaskRecordingIssueReason.FINAL_FLUSH_FAILED),)),
        "audit": replace(sound, audit=RecordingStatus.DEGRADED),
        "no verification": replace(sound, phases=sound.phases[:1]),
        **{f"verification {status}": replace(sound, phases=phases[status])
           for status in PhaseStatus if status is not PhaseStatus.COMPLETED},
        **{f"another file {result}": _execution({**found, "b.txt": result}) for result in OTHERS},
        "nothing found": _execution({"a.txt": VERIFIED}),
    }.items():
        assert not _clears(execution, {"a.txt": VERIFIED, "b.txt": VERIFIED}), name
    verify = _record("verify", OperationResult(SessionState.COMPLETED))
    assert not verify_clears_mismatch(replace(_record("sync-execution", sound), result=None), (), verify, ())


def test_a_mismatch_that_no_file_accounts_for_is_not_cleared() -> None:
    assert not _clears(_execution({"a.txt": MISMATCHED}), {"a.txt": VERIFIED}, found=())


def test_the_files_are_read_only_if_the_outcomes_leave_it_to_them() -> None:
    def unread():
        raise AssertionError("read")
        yield

    assert not _clears(_execution({"a.txt": VERIFIED}), {"a.txt": VERIFIED}, found=unread())
    assert not _clears(_execution({"a.txt": MISMATCHED}), {"a.txt": MISMATCHED}, found=unread())