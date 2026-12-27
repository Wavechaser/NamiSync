"""Every way a task's session can end, and whether it leaves the user nothing to do.

``settled_outcome_cases`` is JSON-ready. The page decides by its own rule which
tasks it may offer to close together, and a probe of that rule reads this table.

The table is the whole product of the axes below, less what no session can be:
a plan or a scan finds nothing about a file, only an execution copies, it checks
nothing if its copy was canceled, and a session that never ran found nothing. The answer is stated from what happened,
never from the headline the product derives.
"""

from __future__ import annotations

from dataclasses import asdict
from itertools import product

from namisync.core.events import ItemOutcome
from namisync.core.evidence import Outcome, RecordingStatus
from namisync.core.execution import TaskRecordingIssue, TaskRecordingIssueReason
from namisync.core.integrity import (
    IntegrityMode, IntegrityOutcome, IntegrityReason, IntegrityResult,
)
from namisync.core.session import (
    Disposition, OperationResult, PhaseResult, PhaseStatus, SessionState,
)
from namisync.workflows.views import operation_result_view


CHECKS = ("baseline", "verify", "rebaseline")
KINDS = ("sync-plan", "comparison", "storage", "inventory", "sync-execution", *CHECKS)
# Name: status, canceled. The last two are executions whose verification was canceled.
ENDINGS = {
    "completed": (SessionState.COMPLETED, False),
    "canceled": (SessionState.CANCELED, True),
    "failed": (SessionState.FAILED, False),
    "refused": (SessionState.REFUSED, False),
    "completed-verification-canceled": (SessionState.COMPLETED, True),
    "failed-verification-canceled": (SessionState.FAILED, True),
}
COPIES = {
    "copied": ("copy", Outcome.SUCCEEDED),
    "noop": ("noop", Outcome.SKIPPED),
    "copy-canceled": ("copy", Outcome.CANCELED),
    "copy-failed": ("copy", Outcome.FAILED),
    "copy-blocked": ("copy", Outcome.BLOCKED),
    "copy-deferred": ("copy", Outcome.DEFERRED),
}
# What was found of the files checked; the second file was stopped at or changed.
FOUND = {
    **{result.value: (result,) for result in IntegrityResult},
    "verified-then-canceled": (IntegrityResult.VERIFIED, IntegrityResult.CANCELED),
    "error-then-canceled": (IntegrityResult.ERROR, IntegrityResult.CANCELED),
    "modified-then-canceled": (IntegrityResult.MODIFIED, IntegrityResult.CANCELED),
    "missing-then-canceled": (IntegrityResult.MISSING, IntegrityResult.CANCELED),
    "baselined-and-modified": (IntegrityResult.BASELINED, IntegrityResult.MODIFIED),
}
_OK, _DEGRADED = RecordingStatus.OK, RecordingStatus.DEGRADED


def _can_end_so(kind: str, ending: str, ran: bool, found: str) -> bool:
    if ending.endswith("verification-canceled") and kind != "sync-execution":
        return False
    if not ran:
        # A completed session ran; a verification is canceled only after the copy.
        return found == "nothing" and ending in {"canceled", "failed", "refused"}
    if ending == "refused":
        return False
    if found == "nothing" or kind in CHECKS:
        return found not in COPIES and found != "verification-incomplete"
    if kind != "sync-execution" or (found == "copy-canceled" and ending != "canceled"):
        return False
    return ending != "canceled" or found in COPIES


def _leaves_nothing_to_do(kind: str, ending: str, found: str, clean: bool) -> bool:
    if not clean:
        return False  # The task may hold the only account of it.
    if ending == "canceled":
        # A check stopped part way cannot say whether it had met an error.
        return found in {"nothing", "copied", "noop", "copy-canceled", "verified", "baselined"}
    if ending != "completed" or kind == "sync-plan":
        return False  # A completed plan awaits its review.
    # An execution that only took a baseline never compared what it copied.
    return found in {"nothing", "copied", "noop", "verified"} or (
        found == "baselined" and kind in CHECKS)


def _result(kind: str, ending: str, ran: bool, found: str, recording, audit) -> OperationResult:
    status, canceled = ENDINGS[ending]
    items: tuple[object, ...] = ()
    if found in COPIES:
        operation, outcome = COPIES[found]
        items = (ItemOutcome("operation", operation, "file.bin", outcome),)
    elif found in FOUND:
        mode = IntegrityMode(kind) if kind in CHECKS else IntegrityMode.VERIFY
        items = tuple(IntegrityOutcome(
            f"integrity-{index}", f"row-{index}", "location", f"file-{index}.bin", result,
            IntegrityReason.HASH_MISMATCH if result is IntegrityResult.MISMATCHED else None,
            phase=mode.value) for index, result in enumerate(FOUND[found]))
    phases = {}
    if ending.endswith("verification-canceled"):
        phases = {"execute": PhaseStatus(status.value), "verify": PhaseStatus.CANCELED}
    elif found == "verification-incomplete":
        phases = {"verify": PhaseStatus.INCOMPLETE}
    return OperationResult(
        status, canceled=canceled, items=items, recording=recording, audit=audit,
        disposition=Disposition.RAN if ran else Disposition.UNRUN,
        phases=tuple(PhaseResult(name, phase, 0, 1, 0, 1) for name, phase in phases.items()),
        recording_issues=() if recording is _OK else (
            TaskRecordingIssue(TaskRecordingIssueReason.FINAL_FLUSH_FAILED),))


def settled_outcome_cases() -> list[dict[str, object]]:
    """Every reachable combination: the facts the page also has, and the answer."""

    return [
        {
            "name": ":".join((kind, ending, "ran" if ran else "unrun", found,
                              f"recording-{recording.value}", f"audit-{audit.value}")),
            "kind": kind,
            "state": "canceled" if ENDINGS[ending][1] else ENDINGS[ending][0].value,
            "result": asdict(operation_result_view(_result(kind, ending, ran, found, recording, audit))),
            "settled": _leaves_nothing_to_do(kind, ending, found, recording is _OK and audit is _OK),
        }
        for kind, ending, ran, found, recording, audit in product(
            KINDS, ENDINGS, (True, False), ("nothing", *COPIES, *FOUND, "verification-incomplete"),
            (_OK, _DEGRADED), (_OK, _DEGRADED))
        if _can_end_so(kind, ending, ran, found)
    ]
