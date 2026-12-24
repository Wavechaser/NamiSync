from __future__ import annotations

from dataclasses import replace

import pytest

from namisync.core.evidence import RecordingStatus
from namisync.core.execution import TaskRecordingIssue, TaskRecordingIssueReason
from namisync.core.integrity import IntegrityOutcome, IntegrityReason, IntegrityResult
from namisync.core.models import EntryKind, UnsupportedReason
from namisync.core.pathing import normalize_relative_path, validate_relative_path
from namisync.core.review import MAX_PLAN_REVIEW_ROWS
from namisync.core.session import Disposition, OperationResult, SessionState
from namisync.db.repositories import InventoryPresence, InventorySnapshot
from namisync.workflows import build_inventory_projection
from namisync.workflows.views import (
    SessionRecordView, UnansweredFiles, operation_result_view, result_item_view,
    unanswered_after_check, unanswered_in_inventory,
)

from _db_fixtures import NOW


VERIFIED, BASELINED, MISMATCHED = (
    IntegrityResult.VERIFIED, IntegrityResult.BASELINED, IntegrityResult.MISMATCHED)
MODIFIED, MISSING = IntegrityResult.MODIFIED, IntegrityResult.MISSING
NOTHING = UnansweredFiles()
CANCELED = {"status": SessionState.CANCELED, "canceled": True}
DEGRADED = {"recording": RecordingStatus.DEGRADED, "recording_issues": (
    TaskRecordingIssue(TaskRecordingIssueReason.FINAL_FLUSH_FAILED),)}


LEDGER, RESTORED = "a" * 32, "b" * 32


def _owed(differing: str = "", unjudged: str = "", ledger: str = LEDGER) -> UnansweredFiles:
    return UnansweredFiles(dict.fromkeys(differing.split(), ledger), dict.fromkeys(unjudged.split(), ledger))


def _after(owed: UnansweredFiles, checked: dict[str, IntegrityResult], *, kind: str = "verify",
           asked: str | None = None, ledger: str = LEDGER, **changes) -> UnansweredFiles:
    """What is owed after a check of these files, or of those ``asked`` by path key."""

    items = tuple(IntegrityOutcome(
        f"item-{index}", f"row-{index}", "1", path, result,
        IntegrityReason.HASH_MISMATCH if result is MISMATCHED else None, phase=kind,
    ) for index, (path, result) in enumerate(checked.items()))
    result = OperationResult(**{"status": SessionState.COMPLETED, "items": items, **changes})
    record = SessionRecordView(
        "2" * 32, kind, "canceled" if result.canceled else result.status.value, True,
        "2026-01-01T00:00:00+00:00", None, "2026-01-01T00:00:00+00:00", operation_result_view(result))
    return unanswered_after_check(
        owed, record, tuple(result_item_view(item) for item in items),
        frozenset(map(normalize_relative_path, checked) if asked is None else asked.split()), ledger)


@pytest.mark.parametrize("kind", ["verify", "baseline", "rebaseline"])
@pytest.mark.parametrize("result", list(IntegrityResult))
def test_a_check_owes_each_file_it_did_not_find_sound(kind: str, result: IntegrityResult) -> None:
    owed = _after(NOTHING, {"Sub\\a.txt": result, "b.txt": VERIFIED if kind == "verify" else BASELINED}, kind=kind)
    if result in (VERIFIED, BASELINED):
        assert owed == NOTHING and not owed
    elif result is MISMATCHED or (kind == "verify" and result in (MODIFIED, MISSING)):
        assert owed == _owed("SUB\\A.TXT") and owed
    else:
        # No check compared this one.
        assert owed == _owed(unjudged="SUB\\A.TXT") and owed


def test_only_a_verify_answers_a_file_that_differed() -> None:
    owed = _owed("A.TXT B.TXT")
    assert _after(owed, {"c.txt": VERIFIED}) == owed
    assert _after(owed, {"a.txt": BASELINED}, kind="rebaseline") == owed
    assert _after(owed, {"a.txt": BASELINED, "b.txt": BASELINED}, kind="baseline") == owed
    # A Verify gives a file without a baseline its first one, and compares nothing.
    assert _after(owed, {"a.txt": BASELINED, "b.txt": VERIFIED}) == _owed("A.TXT")
    # Answers add up, whatever the case of the name.
    assert _after(_after(owed, {"A.txt": VERIFIED}), {"b.TXT": VERIFIED}) == NOTHING


@pytest.mark.parametrize("kind,result", [
    ("verify", VERIFIED), ("verify", BASELINED), ("baseline", BASELINED), ("rebaseline", BASELINED)])
def test_any_sound_check_of_it_answers_a_file_that_none_had_judged(kind: str, result: IntegrityResult) -> None:
    assert _after(_owed(unjudged="A.TXT B.TXT"), {"a.txt": result}, kind=kind) == _owed(unjudged="B.TXT")


def test_a_file_may_both_differ_and_be_unjudged() -> None:
    both = _after(_owed("A.TXT"), {"a.txt": MISSING}, kind="rebaseline")
    assert both == _owed("A.TXT", "A.TXT")
    assert _after(both, {"a.txt": BASELINED}, kind="rebaseline") == _owed("A.TXT")
    assert _after(both, {"a.txt": VERIFIED}) == NOTHING


def test_a_check_that_found_something_answers_nothing() -> None:
    assert _after(_owed("A.TXT", "C.TXT"), {"a.txt": VERIFIED, "b.txt": MODIFIED, "c.txt": VERIFIED}) == _owed(
        "A.TXT B.TXT", "C.TXT")
    assert _after(_owed("A.TXT"), {"a.txt": MISMATCHED}) == _owed("A.TXT")


def test_a_check_that_failed_owes_what_it_was_asked_to_judge() -> None:
    failed = {"asked": "A.TXT B.TXT C.TXT", "status": SessionState.FAILED}
    assert _after(NOTHING, {}, **failed) == _owed(unjudged="A.TXT B.TXT C.TXT")
    assert _after(_owed("D.TXT"), {"a.txt": VERIFIED, "b.txt": MISMATCHED}, **failed) == _owed(
        "D.TXT B.TXT", "C.TXT")
    # One that completed leaves out only a file the inventory no longer lists.
    assert _after(NOTHING, {"b.txt": MISMATCHED}, asked="A.TXT B.TXT") == _owed("B.TXT")


@pytest.mark.parametrize("ending", [{}, CANCELED], ids=["completed", "canceled"])
def test_a_check_that_lost_its_recording_owes_even_what_it_verified(ending) -> None:
    assert _after(
        NOTHING, {"a.txt": VERIFIED, "b.txt": MISMATCHED}, asked="A.TXT B.TXT C.TXT", **ending, **DEGRADED,
    ) == _owed("B.TXT", "A.TXT C.TXT")


def test_a_canceled_check_answers_nothing_and_owes_only_if_it_met_something() -> None:
    owed = _owed("A.TXT", "B.TXT")
    assert _after(owed, {}, **CANCELED) == owed
    assert _after(owed, {"a.txt": VERIFIED, "b.txt": VERIFIED}, asked="A.TXT B.TXT C.TXT", **CANCELED) == owed
    assert _after(NOTHING, {"a.txt": VERIFIED, "b.txt": IntegrityResult.CANCELED},
                  asked="A.TXT B.TXT C.TXT", **CANCELED) == _owed(unjudged="B.TXT C.TXT")


@pytest.mark.parametrize("result", [
    {"status": SessionState.REFUSED, "disposition": Disposition.UNRUN},
    {**CANCELED, "disposition": Disposition.UNRUN}], ids=["refused", "canceled"])
def test_a_check_that_never_ran_changes_nothing(result) -> None:
    owed = _owed("A.TXT")
    assert _after(owed, {}, asked="A.TXT B.TXT", **result) == owed


def test_a_file_keeps_the_ledger_of_the_check_that_last_left_it_so() -> None:
    older = _owed("A.TXT B.TXT", "C.TXT D.TXT")
    again = _after(older, {"a.txt": MISMATCHED, "c.txt": IntegrityResult.ERROR, "e.txt": MISSING}, ledger=RESTORED)
    assert again == UnansweredFiles({"A.TXT": RESTORED, "B.TXT": LEDGER, "E.TXT": RESTORED},
                                    {"C.TXT": RESTORED, "D.TXT": LEDGER})
    # What it reported is owed on its ledger, for the other cause too.
    crossed = _after(older, {"a.txt": IntegrityResult.ERROR, "c.txt": MISSING}, ledger=RESTORED)
    assert crossed == UnansweredFiles({"A.TXT": RESTORED, "B.TXT": LEDGER, "C.TXT": RESTORED},
                                      {"A.TXT": RESTORED, "C.TXT": RESTORED, "D.TXT": LEDGER})
    # A check that reached no file has judged none anew.
    failed = _after(older, {}, asked="A.TXT C.TXT E.TXT", ledger=RESTORED, status=SessionState.FAILED)
    assert failed == UnansweredFiles(
        older.differing, {"A.TXT": RESTORED, "C.TXT": LEDGER, "D.TXT": LEDGER, "E.TXT": RESTORED})
    # A check reads the file itself, so its ledger does not matter.
    assert _after(older, dict.fromkeys(("a.txt", "b.txt", "c.txt", "d.txt"), VERIFIED), ledger=RESTORED) == NOTHING


def _row(row_id: str, path: str, **changes) -> InventorySnapshot:
    return replace(InventorySnapshot(
        row_id, 1, validate_relative_path(path), normalize_relative_path(path), EntryKind.FILE,
        InventoryPresence.PRESENT, None, None, NOW, None, "scope", None, None, None, None, None,
    ), **changes)


def _inventory(*rows: InventorySnapshot):
    return build_inventory_projection(1, rows)


GONE = {"presence": InventoryPresence.MISSING, "missing_since": NOW}
BEFORE = _inventory(_row("1", "sub\\a.txt"), _row("2", "b.txt"))
A = _owed("SUB\\A.TXT")


@pytest.mark.parametrize("name,rows,owed", [
    ("unchanged", (_row("1", "sub\\a.txt"),), A),
    ("renamed in case", (_row("1", "sub\\A.TXT"),), A),
    ("missing", (_row("1", "sub\\a.txt", **GONE),), A),
    ("missing, acknowledged", (_row("1", "sub\\a.txt", **GONE, acknowledged_at=NOW),), NOTHING),
    ("purged", (), NOTHING),
    ("purged, its folder still there", (_row("3", "sub\\c.txt"),), NOTHING),
    ("purged, and a new file there", (_row("3", "sub\\a.txt"),), A),
    ("now a folder", (_row("1", "sub\\a.txt", entry_kind=EntryKind.DIRECTORY),), NOTHING),
    ("moved by a sync", (_row("1", "c.txt"),), _owed("C.TXT")),
    ("moved by a sync, and a new file there", (_row("1", "c.txt"), _row("3", "sub\\a.txt")), _owed("C.TXT")),
])
def test_the_inventory_answers_only_for_a_file_that_is_gone(name: str, rows, owed: UnansweredFiles) -> None:
    now = _inventory(*rows, _row("2", "b.txt"))
    assert unanswered_in_inventory(A, BEFORE, now, LEDGER) == owed, name
    unjudged = UnansweredFiles(unjudged=A.differing)
    assert unanswered_in_inventory(unjudged, BEFORE, now, LEDGER) == UnansweredFiles(unjudged=owed.differing), name
    # The rows of another ledger are no news of it.
    assert unanswered_in_inventory(A, BEFORE, now, RESTORED) == A, name


def test_a_moved_file_never_hides_one_that_another_ledger_owes() -> None:
    owed = UnansweredFiles({"SUB\\A.TXT": LEDGER, "C.TXT": RESTORED})
    now = _inventory(_row("1", "c.txt"))
    assert unanswered_in_inventory(owed, BEFORE, now, LEDGER) == _owed("C.TXT", ledger=RESTORED)


@pytest.mark.parametrize("reason", list(UnsupportedReason))
def test_a_link_or_cloud_placeholder_that_no_check_can_judge_is_not_owed(reason: UnsupportedReason) -> None:
    now = _inventory(_row("1", "sub\\a.txt", entry_kind=None, presence=InventoryPresence.UNSUPPORTED,
                          unsupported_reason=reason.value))
    never = reason in (UnsupportedReason.PLACEHOLDER, UnsupportedReason.REPARSE_POINT)
    unjudged = UnansweredFiles(unjudged=A.differing)
    assert unanswered_in_inventory(unjudged, BEFORE, now, LEDGER) == (NOTHING if never else unjudged)
    assert unanswered_in_inventory(A, BEFORE, now, LEDGER) == A


def test_the_most_files_a_check_can_have_are_each_counted() -> None:
    names = [f"folder-{index % 500}\\file-{index}.bin" for index in range(MAX_PLAN_REVIEW_ROWS)]
    owed = _after(NOTHING, dict.fromkeys(names, MISMATCHED))
    assert len(owed.differing) == MAX_PLAN_REVIEW_ROWS
    assert _after(owed, dict.fromkeys(names[1:], VERIFIED)) == _owed("FOLDER-0\\FILE-0.BIN")
