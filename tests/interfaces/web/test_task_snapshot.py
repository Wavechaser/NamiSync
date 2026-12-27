"""Independent presentation facts for host-owned observations."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone

import pytest

from namisync.core.evidence import Outcome, RecordingStatus
from namisync.core.events import (
    CORE_EVENT_SCHEMA_VERSION, Envelope, Gap, ItemOutcome, PhaseChanged, Progress,
    StateChanged,
)
from namisync.core.execution import TaskRecordingIssue, TaskRecordingIssueReason
from namisync.core.integrity import IntegrityOutcome, IntegrityResult
from namisync.core.session import (
    OperationResult, PhaseResult, PhaseStatus, SessionId, SessionState,
)
from namisync.interfaces.web.task_snapshot import TaskPresentationState
from namisync.interfaces.task_port import TaskSummaryView
from namisync.workflows.views import (
    PhaseResultView, SessionEventView, SessionRecordView, operation_result_view, session_event_view,
)


TASK = "task-" + "1" * 32
SESSION = "2" * 32
ITEM_A = "operation-" + "a" * 32
ITEM_B = "operation-" + "b" * 32
ATTEMPT_A = "a" * 32
ATTEMPT_B = "b" * 32


def test_interrupted_task_has_no_session_or_progress_authority():
    task = TaskSummaryView(TASK, None, None, False, "sync-plan", prior_session_id=SESSION,
                           restore_state="interrupted", folder_labels=("left", "right"))
    assert task.session_id is task.session_state is task.execution_session_id is None
    for change in (dict(session_id=SESSION, session_state="active"), dict(session_released=True),
                   dict(request_id=ATTEMPT_A), dict(execution_session_id=SESSION)):
        with pytest.raises(ValueError):
            replace(task, **change)


def _event(sequence: int, body: object) -> SessionEventView:
    return session_event_view(Envelope(
        SessionId(SESSION), sequence,
        datetime(2026, 1, 1, tzinfo=timezone.utc),
        CORE_EVENT_SCHEMA_VERSION, body,
    ))


def test_restored_verification_shows_saved_work_before_new_progress():
    paused = _state().recover_lifecycle("paused", True)
    phase = PhaseResultView("verify", "incomplete", 2, 3, "100", "400", None)
    restored = paused.restore_progress(phase)
    snapshot = restored.snapshot()
    assert snapshot["verify_entered"] and snapshot["phase"] == "verify"
    assert snapshot["presentation"]["value"] == 25
    assert snapshot["presentation"]["items_done"] == 2
    assert snapshot["presentation"]["eta_seconds"] is None
    assert snapshot["active_item"] is None and restored.last_reduced_sequence == 0
    assert restored.urgent_revision > paused.revision


def test_pause_notice_is_limited_to_the_current_pause():
    uncertain = _state().recover_lifecycle("paused", True, "recovery-uncertain")
    assert "Reopen NamiSync" in uncertain.snapshot()["resume_notice"]
    paused = _state().recover_lifecycle("paused", True, "Reconnect the drive.")
    assert paused.snapshot()["resume_notice"] == "Reconnect the drive."
    assert paused.snapshot()["session_progress"] == "continuation"
    pending = paused.advance(_event(1, StateChanged(SessionState.PENDING)), 1)
    assert "resume_notice" not in pending.snapshot()
    assert "resume_notice" not in pending.recover_lifecycle("paused", True).snapshot()


def _progress(
    *, done: int, total: int | None = 100, item: str | None = None,
    attempt: str | None = None, item_done: int | None = None,
    item_total: int | None = None, phase: str = "execute",
    items_done: int = 0, items_total: int | None = 2,
) -> Progress:
    return Progress(
        phase, items_done, items_total, done, total, None,
        item, "operation" if item is not None else None,
        attempt, item_done, item_total,
    )


def _state() -> TaskPresentationState:
    return TaskPresentationState(TASK, SESSION, supports_pause=True)


def test_external_wait_changes_no_progress_or_controls_and_ends_with_pending():
    state = _state().advance(_event(1, StateChanged(SessionState.RUNNING)), 0)
    state = state.advance(_event(2, _progress(done=20)), 1)
    assert state.note_external_wait(True) is state
    for seq, lifecycle in enumerate((SessionState.PAUSING, SessionState.PAUSED, SessionState.PENDING), 3):
        state = state.advance(_event(seq, StateChanged(lifecycle)), seq)
    waiting = state.note_external_wait(True)
    assert waiting.snapshot() == {**state.snapshot(), "external_wait": True, "revision": state.revision + 1}
    assert waiting.urgent_revision == waiting.revision
    assert waiting.note_external_wait(True) is waiting
    assert not waiting.note_external_wait(False).snapshot()["external_wait"]
    for lifecycle in (SessionState.PAUSED, SessionState.CANCELING, SessionState.RUNNING):
        after = waiting.advance(_event(6, StateChanged(lifecycle)), 6)
        assert not after.snapshot()["external_wait"]
        assert after.note_external_wait(True) is after
        assert not waiting.recover_lifecycle(lifecycle.value, True).snapshot()["external_wait"]


def test_reliable_phase_rejects_disagreement_and_gap_allows_self_described_tail() -> None:
    state = _state().advance(_event(1, PhaseChanged("execute")), 0)
    state = state.advance(_event(2, _progress(done=10)), 1)
    assert state.phase_authority == "phase_changed"
    conflict = state.advance(_event(3, _progress(done=20, phase="verify")), 2)
    assert conflict.snapshot()["progress_inconsistent"] is True
    assert conflict.snapshot()["phase"] is None
    assert conflict.snapshot()["presentation"]["throughput_bytes_per_second"] is None

    state = state.advance(_event(3, Gap(3)), 2)
    after_gap = state.snapshot()
    assert after_gap["gap_first_missed_seq"] == 3
    assert state.progress is None
    assert after_gap["presentation"]["throughput_bytes_per_second"] is None
    state = state.advance(_event(4, _progress(done=5, phase="verify")), 3)
    assert state.snapshot()["phase"] == "verify"
    assert state.phase_authority == "progress"
    assert state.snapshot()["gap_first_missed_seq"] == 3


def test_attempt_advancement_high_water_and_lossy_directory_handoff() -> None:
    state = _state().advance(_event(1, _progress(
        done=20, item=ITEM_A, attempt=ATTEMPT_A, item_done=20, item_total=50,
    )), 0)
    state = state.advance(_event(2, _progress(
        done=40, item=ITEM_A, attempt=ATTEMPT_A, item_done=40, item_total=50,
    )), 1)
    attempt_conflict = state.advance(_event(3, _progress(
        done=40, item=ITEM_A, attempt=ATTEMPT_A, item_done=30, item_total=50,
    )), 2)
    assert attempt_conflict.progress_inconsistent
    assert attempt_conflict.progress is None
    aggregate_conflict = state.advance(_event(3, _progress(
        done=39, item=ITEM_A, attempt=ATTEMPT_A, item_done=39, item_total=50,
    )), 2)
    assert aggregate_conflict.progress_inconsistent
    assert aggregate_conflict.progress is None

    # Retrying the same item may reset its attempt counter, while its visible
    # item high water and the aggregate high water remain stable.
    state = state.advance(_event(3, _progress(
        done=40, item=ITEM_A, attempt=ATTEMPT_B, item_done=0, item_total=50,
    )), 2)
    assert state.snapshot()["presentation"]["item_percent"] == 80.0
    assert state.snapshot()["presentation"]["value"] == 40.0
    changed_item = state.advance(_event(4, _progress(
        done=40, item=ITEM_B, attempt=ATTEMPT_B, item_done=0, item_total=50,
    )), 3)
    assert changed_item.progress_inconsistent

    # The inactive directory snapshot can be coalesced away. A new identity
    # with its own attempt is a display handoff, not an inferred settlement.
    state = state.advance(_event(4, _progress(
        done=40, item=ITEM_B, attempt=ATTEMPT_A, item_done=0, item_total=50,
    )), 3)
    assert state.snapshot()["active_item"]["item_id"] == ITEM_B
    assert state.snapshot()["gap_first_missed_seq"] is None
    state = state.advance(_event(
        5, ItemOutcome(ITEM_B, "copy", "directory.bin", Outcome.SUCCEEDED),
    ), 4)
    assert state.snapshot()["active_item"] is None
    reactivated = state.advance(_event(6, _progress(
        done=40, item=ITEM_B, attempt=ATTEMPT_A, item_done=0, item_total=50,
    )), 5)
    assert reactivated.progress_inconsistent
    assert reactivated.active_item is None


def test_large_byte_counters_stay_exact_decimal_strings() -> None:
    large = 9_007_199_254_740_993
    state = _state().advance(_event(1, _progress(
        done=large, total=large + 2, item=ITEM_A, attempt=ATTEMPT_A,
        item_done=large, item_total=large + 2,
    )), 0)
    snapshot = state.snapshot()
    assert state.progress["bytes_done"] == str(large)
    assert state.progress["bytes_total"] == str(large + 2)
    assert state.active_item["item_bytes_done"] == str(large)
    assert snapshot["active_item"] == {"item_id": ITEM_A, "item_type": "operation"}
    state = state.advance(_event(2, _progress(
        done=large + 2, total=large + 2,
    )), 1)
    assert state.snapshot()["presentation"]["value"] == 100.0


def test_settled_operation_cursor_survives_lossy_progress_verification_and_terminal() -> None:
    state = _state().advance(_event(1, _progress(done=0, item=ITEM_A)), 0)
    state = state.advance(_event(
        2, ItemOutcome(ITEM_A, "noop", "same-a.bin", Outcome.SKIPPED, reason="noop"),
    ), 1)
    # The next operation's Progress may be throttled away; reliable outcomes
    # still identify the last processed operation without claiming it is active.
    latest = _event(
        3, ItemOutcome(ITEM_B, "noop", "same-b.bin", Outcome.SKIPPED, reason="noop"),
    )
    state = state.advance(latest, 2)
    assert state.snapshot()["last_settled_operation_id"] == ITEM_B
    assert state.snapshot()["active_item"] is None
    assert state.advance(_event(
        2, ItemOutcome(ITEM_A, "noop", "same-a.bin", Outcome.SKIPPED, reason="noop"),
    ), 3) == state
    state = state.advance(_event(4, PhaseChanged("verify")), 4)
    assert state.snapshot()["last_settled_operation_id"] == ITEM_B
    state = state.advance(_record(), 5)
    assert state.snapshot()["last_settled_operation_id"] == ITEM_B
    assert state.snapshot()["active_item"] is None
    assert state.advance(latest, 6) == state


def test_gap_clears_settled_operation_cursor_until_a_new_reliable_outcome() -> None:
    first = _event(1, ItemOutcome(ITEM_A, "noop", "same.bin", Outcome.SKIPPED, reason="noop"))
    state = _state().advance(first, 0)
    state = state.advance(_event(2, Gap(2)), 1)
    assert state.snapshot()["last_settled_operation_id"] is None
    state = state.advance(_event(3, _progress(done=0, phase="verify", item=ITEM_B)), 2)
    assert state.snapshot()["last_settled_operation_id"] is None
    state = state.advance(_event(
        4, ItemOutcome(ITEM_B, "noop", "latest.bin", Outcome.SKIPPED, reason="noop"),
    ), 3)
    assert state.snapshot()["last_settled_operation_id"] == ITEM_B
    assert _state().snapshot()["last_settled_operation_id"] is None


@pytest.mark.parametrize("phase,first,latest", [
    ("verify", ITEM_A, ITEM_B),
    ("verify", "location:1", "location:2"),
    ("baseline", "location:1", "location:2"),
    ("rebaseline", "location:1", "location:2"),
])
def test_integrity_cursor_uses_reliable_outcomes_without_active_progress(
    phase: str, first: str, latest: str,
) -> None:
    state = _state().advance(_event(
        1, ItemOutcome(ITEM_A, "noop", "same.bin", Outcome.SKIPPED, reason="noop"),
    ), 0)
    state = state.advance(_event(2, PhaseChanged(phase)), 0)

    def outcome(sequence: int, item: str) -> SessionEventView:
        return _event(sequence, IntegrityOutcome(
            item, None, None, "fast.bin", IntegrityResult.VERIFIED, phase=phase,
        ))

    state = state.advance(outcome(3, first), 0).advance(outcome(4, latest), 0)
    snapshot = state.snapshot()
    assert snapshot["active_item"] is None
    assert snapshot["last_settled_operation_id"] == ITEM_A
    assert snapshot["last_settled_integrity_item_id"] == latest
    assert state.advance(outcome(3, first), 0) is state
    replay_gap = state.advance(_event(3, Gap(3)), 0)
    assert replay_gap.snapshot()["last_settled_integrity_item_id"] == latest
    cleared = state.advance(_event(5, Gap(5)), 0)
    assert cleared.snapshot()["last_settled_integrity_item_id"] is None
    assert cleared.advance(outcome(6, first), 0).snapshot()["last_settled_integrity_item_id"] == first
    terminal = state.advance(_record(), 0)
    assert terminal.snapshot()["last_settled_integrity_item_id"] == latest
    assert terminal.snapshot()["active_item"] is None
    assert _state().snapshot()["last_settled_integrity_item_id"] is None


def test_monotonic_rate_and_eta_reset_on_pause_attempt_gap_and_terminal() -> None:
    state = _state().advance(_event(1, _progress(
        done=0, item=ITEM_A, attempt=ATTEMPT_A, item_done=0, item_total=100,
    )), 0)
    state = state.advance(_event(2, _progress(
        done=20, item=ITEM_A, attempt=ATTEMPT_A, item_done=20, item_total=100,
    )), 2)
    presentation = state.snapshot()["presentation"]
    assert presentation["throughput_bytes_per_second"] == pytest.approx(10.0)
    assert presentation["eta_seconds"] == pytest.approx(8.0)

    state = state.advance(_event(3, StateChanged(SessionState.PAUSED)), 3)
    assert state.snapshot()["presentation"]["throughput_bytes_per_second"] is None
    state = state.advance(_event(4, StateChanged(SessionState.RUNNING)), 4)
    state = state.advance(_event(5, _progress(
        done=30, item=ITEM_A, attempt=ATTEMPT_A, item_done=30, item_total=100,
    )), 5)
    assert state.snapshot()["presentation"]["eta_seconds"] is None
    state = state.advance(_event(6, _progress(
        done=40, item=ITEM_A, attempt=ATTEMPT_A, item_done=40, item_total=100,
    )), 7)
    assert state.snapshot()["presentation"]["throughput_bytes_per_second"] == pytest.approx(5.0)

    state = state.advance(_event(7, _progress(
        done=40, item=ITEM_A, attempt=ATTEMPT_B, item_done=0, item_total=100,
    )), 8)
    assert state.snapshot()["presentation"]["eta_seconds"] is None
    state = state.advance(_event(8, Gap(8)), 9)
    assert state.snapshot()["presentation"]["throughput_bytes_per_second"] is None
    state = state.advance(_record(), 10)
    assert state.snapshot()["phase"] is None
    assert state.snapshot()["presentation"]["eta_seconds"] is None


def test_aggregate_rate_continues_across_item_handoffs_and_outcomes() -> None:
    item_c = "operation-" + "c" * 32
    state = _state().advance(_event(1, _progress(
        done=0, item=ITEM_A, items_total=10,
    )), 0)
    state = state.advance(_event(2, _progress(
        done=10, item=ITEM_A, attempt=ATTEMPT_A, item_done=10, item_total=10,
        items_total=10,
    )), 1)
    presentation = state.snapshot()["presentation"]
    assert presentation["throughput_bytes_per_second"] == pytest.approx(10.0)
    assert presentation["eta_seconds"] == pytest.approx(9.0)

    state = state.advance(_event(3, _progress(
        done=20, item=ITEM_B, attempt=ATTEMPT_B, item_done=10, item_total=10,
        items_done=1, items_total=10,
    )), 2)
    presentation = state.snapshot()["presentation"]
    assert presentation["throughput_bytes_per_second"] == pytest.approx(10.0)
    assert presentation["eta_seconds"] == pytest.approx(8.0)

    state = state.advance(_event(
        4, ItemOutcome(ITEM_B, "copy", "second.bin", Outcome.SUCCEEDED),
    ), 2.5)
    after_outcome = state.snapshot()["presentation"]
    assert after_outcome["throughput_bytes_per_second"] == presentation["throughput_bytes_per_second"]
    assert after_outcome["eta_seconds"] == presentation["eta_seconds"]
    state = state.advance(_event(5, _progress(
        done=30, item=item_c, attempt="c" * 32, item_done=10, item_total=10,
        items_done=2, items_total=10,
    )), 3)
    presentation = state.snapshot()["presentation"]
    assert presentation["throughput_bytes_per_second"] == pytest.approx(10.0)
    assert presentation["eta_seconds"] == pytest.approx(7.0)


def test_replay_of_old_prefix_keeps_newer_native_revision_and_rate() -> None:
    first = _event(1, _progress(done=10))
    second = _event(2, _progress(done=30))
    state = _state().advance(first, 1).advance(second, 3)
    ahead = state.snapshot()
    replayed = state.advance(first, 100).advance(second, 101)
    assert replayed is state
    assert replayed.snapshot() == ahead
    replayed = replayed.advance(_event(1, Gap(1)), 102)
    assert replayed.progress["bytes_done"] == "30"
    assert replayed.snapshot()["gap_first_missed_seq"] == 1
    assert replayed.snapshot()["presentation"]["throughput_bytes_per_second"] is None
    state = replayed.advance(_event(3, _progress(done=40)), 5)
    assert state.progress["bytes_done"] == "40"
    assert state.snapshot()["revision"] > ahead["revision"]


def _record() -> SessionRecordView:
    result = OperationResult(
        SessionState.FAILED,
        recording=RecordingStatus.DEGRADED,
        audit=RecordingStatus.DEGRADED,
        items=(ItemOutcome(ITEM_A, "copy", "file.bin", Outcome.FAILED),),
        phases=(PhaseResult("execute", PhaseStatus.FAILED, 0, 1, 0, 100),),
        bytes_done=0,
        bytes_total=100,
        recording_issues=(TaskRecordingIssue(TaskRecordingIssueReason.FINAL_FLUSH_FAILED),),
    )
    return SessionRecordView(
        SESSION, "sync-execution", "failed", True,
        "2026-01-01T00:00:00+00:00", "2026-01-01T00:00:01+00:00",
        "2026-01-01T00:00:02+00:00", operation_result_view(result),
    )


def test_gap_and_terminal_preserve_independent_axes_without_item_completeness() -> None:
    state = _state().advance(_event(1, Gap(1)), 0)
    state = state.advance(_record(), 1)
    snapshot = state.snapshot()
    result = snapshot["terminal_result"]
    assert snapshot["session_state"] == "failed"
    assert snapshot["gap_first_missed_seq"] == 1
    assert result["filesystem"] == "failed"
    assert result["recording"] == "degraded"
    assert result["audit"] == "degraded"
    assert len(result["phases"]) == 1
    assert len(result["recording_issues"]) == 1
    assert "items" not in result
    assert snapshot["active_item"] is None
    assert snapshot["ended_at"] == "2026-01-01T00:00:02+00:00"


def test_published_snapshot_detaches_progress_and_nested_terminal_facts() -> None:
    state = _state().advance(_event(1, _progress(
        done=10, item=ITEM_A, attempt=ATTEMPT_A, item_done=10, item_total=100,
    )), 0)
    published = state.snapshot()
    published["presentation"]["items_done"] = 999
    published["active_item"]["item_id"] = "foreign"
    fresh = state.snapshot()
    assert fresh["presentation"]["items_done"] == 0
    assert fresh["active_item"]["item_id"] == ITEM_A

    state = state.advance(_record(), 1)
    published = state.snapshot()
    published["terminal_result"]["phases"][0]["status"] = "completed"
    published["terminal_result"]["recording_issues"][0]["reason"] = "changed"
    fresh = state.snapshot()
    assert fresh["terminal_result"]["phases"][0]["status"] == "failed"
    assert fresh["terminal_result"]["recording_issues"][0]["reason"] != "changed"


def test_sampling_preserves_verify_entry_repeated_losses_and_control_round_trip() -> None:
    state = _state().advance(_event(1, StateChanged(SessionState.RUNNING)), 0)
    before = state.snapshot()
    for sequence, body in enumerate((
        StateChanged(SessionState.PAUSED), StateChanged(SessionState.RUNNING),
        PhaseChanged("verify"), Gap(4), Gap(4),
    ), start=2):
        state = state.advance(_event(sequence, body), 1)
    after = state.advance(_record(), 2).snapshot()
    assert after["verify_entered"] and after["phase"] is None
    assert after["loss_count"] == 2 and after["gap_first_missed_seq"] == 4
    assert state.lifecycle_state == before["lifecycle_state"]
    assert state.lifecycle_changes == before["lifecycle_changes"] + 2
    assert after["lifecycle_changes"] == state.lifecycle_changes + 1


def test_terminal_zero_item_phase_alone_does_not_prove_verify_entry() -> None:
    record = _record()
    phase = replace(record.result.phases[0], phase="verify")
    for count in (0, 1):
        result = replace(record.result, phases=(replace(phase, items_done=count),))
        terminal = replace(record, result=result)
        assert _state().advance(terminal, 0).snapshot()["verify_entered"] is bool(count)


def test_progress_conflict_is_sticky_but_terminal_replay_mismatch_stays_strict() -> None:
    state = _state().advance(_event(1, _progress(done=20)), 1)
    state = state.advance(_event(2, _progress(done=10)), 2)
    assert state.progress_inconsistent
    assert state.last_reduced_sequence == 2
    assert state.snapshot()["progress_inconsistent"] is True
    assert state.snapshot()["presentation"]["determinate"] is False
    state = state.advance(_record(), 3)
    assert state.snapshot()["terminal_result"] is not None
    assert state.snapshot()["progress_inconsistent"] is True

    changed = replace(
        _record(),
        ended_at="2026-01-01T00:00:03+00:00",
    )
    with pytest.raises(ValueError, match="terminal replay changed"):
        state.advance(changed, 4)


def _capabilities(snapshot: dict[str, object]) -> tuple[object, ...]:
    return (
        snapshot["session_progress"], snapshot["can_pause"],
        snapshot["can_resume"], snapshot["can_stop"],
    )


@pytest.mark.parametrize("supports_pause", (True, False))
@pytest.mark.parametrize("state", tuple(SessionState))
def test_capabilities_agree_with_the_dispatcher_control_matrix(
    state: SessionState, supports_pause: bool,
) -> None:
    from namisync.core.session import is_terminal
    from namisync.dispatcher import ControlAction, ControlCode
    from namisync.dispatcher.contracts import control_decision

    def accepted(action: ControlAction) -> bool:
        return control_decision(action, state, supports_pause) is ControlCode.ACCEPTED

    reduced = TaskPresentationState(
        TASK, SESSION, supports_pause=supports_pause,
    ).advance(_event(1, StateChanged(state)), 0)
    snapshot = reduced.snapshot()

    assert snapshot["wire_version"] == 8
    assert "control_state" not in snapshot
    assert snapshot["lifecycle_state"] == state.value
    assert snapshot["can_pause"] is accepted(ControlAction.PAUSE)
    assert snapshot["can_resume"] is accepted(ControlAction.RESUME)
    assert snapshot["can_stop"] is accepted(ControlAction.CANCEL)
    started = state in {SessionState.RUNNING, SessionState.PAUSING}
    assert snapshot["session_progress"] == (
        None if is_terminal(state) else "continuation" if started else "none"
    )


def test_progress_follows_the_start_time_through_hold_pause_and_resume() -> None:
    fresh = _state()
    assert _capabilities(fresh.snapshot()) == ("none", False, False, True)
    assert fresh.snapshot()["lifecycle_state"] == "pending"

    held = fresh.advance(_event(1, StateChanged(SessionState.PENDING)), 0)
    held = held.advance(_event(2, StateChanged(SessionState.PAUSED)), 0)
    assert _capabilities(held.snapshot()) == ("none", False, True, True)
    assert held.snapshot()["lifecycle_state"] == "paused"

    released = held.advance(_event(3, StateChanged(SessionState.PENDING)), 0)
    assert _capabilities(released.snapshot()) == ("none", False, False, True)
    assert released.snapshot()["lifecycle_state"] == "pending"
    running = released.advance(_event(4, StateChanged(SessionState.RUNNING)), 0)
    assert _capabilities(running.snapshot()) == ("continuation", True, False, True)
    pausing = running.advance(_event(5, StateChanged(SessionState.PAUSING)), 0)
    assert _capabilities(pausing.snapshot()) == ("continuation", False, False, True)
    paused = pausing.advance(_event(6, StateChanged(SessionState.PAUSED)), 0)
    assert _capabilities(paused.snapshot()) == ("continuation", False, True, True)
    # A resumed run waiting in pending keeps its continuation, also when held again.
    pending = paused.advance(_event(7, StateChanged(SessionState.PENDING)), 0)
    assert _capabilities(pending.snapshot()) == ("continuation", False, False, True)
    assert pending.snapshot()["lifecycle_state"] == "pending"
    rehold = pending.advance(_event(8, StateChanged(SessionState.PAUSED)), 0)
    assert _capabilities(rehold.snapshot()) == ("continuation", False, True, True)
    canceling = rehold.advance(_event(9, StateChanged(SessionState.CANCELING)), 0)
    assert _capabilities(canceling.snapshot()) == ("continuation", False, False, False)

    unpausable = TaskPresentationState(TASK, SESSION, supports_pause=False).advance(
        _event(1, StateChanged(SessionState.RUNNING)), 0,
    )
    assert _capabilities(unpausable.snapshot()) == ("continuation", False, False, True)

    terminal = running.advance(_record(), 1)
    assert terminal.snapshot()["session_state"] == "failed"
    assert _capabilities(terminal.snapshot()) == (None, False, False, False)


def test_pause_support_is_an_exact_boolean() -> None:
    with pytest.raises(TypeError, match="pause support"):
        TaskPresentationState(TASK, SESSION, supports_pause=1)
    with pytest.raises(TypeError):
        TaskPresentationState(TASK, SESSION)


def test_recovered_lifecycle_is_monotonic_in_start_and_inert_after_terminal() -> None:
    fresh = _state()
    recovered = fresh.recover_lifecycle("running", True)
    assert _capabilities(recovered.snapshot()) == ("continuation", True, False, True)
    assert recovered.revision == fresh.revision + 1
    assert recovered.recover_lifecycle("running", True) is recovered
    # A record without a start time never clears an observed start.
    assert recovered.recover_lifecycle("paused", False).snapshot()["session_progress"] == "continuation"
    with pytest.raises(ValueError, match="recovered task lifecycle"):
        fresh.recover_lifecycle("stopped", False)
    with pytest.raises(ValueError, match="recovered task lifecycle"):
        fresh.recover_lifecycle("running", 1)
    terminal = recovered.advance(_record(), 1)
    assert terminal.recover_lifecycle("running", True) is terminal
    assert terminal.snapshot()["lifecycle_state"] == "failed"


def test_gap_recovery_alone_brings_the_wire_lifecycle_to_the_record() -> None:
    # A released run: paused after work, then resumed into pending; the Gap
    # swallows its RUNNING and recovery reads the running record.
    state = _state()
    for sequence, value in enumerate((
        SessionState.PENDING, SessionState.RUNNING, SessionState.PAUSING,
        SessionState.PAUSED, SessionState.PENDING,
    ), start=1):
        state = state.advance(_event(sequence, StateChanged(value)), 0)
    assert state.snapshot()["lifecycle_state"] == "pending"
    state = state.advance(_event(6, Gap(6)), 0)
    assert state.snapshot()["lifecycle_state"] == "pending"

    recovered = state.recover_lifecycle("running", True).snapshot()

    assert recovered["lifecycle_state"] == "running"
    assert _capabilities(recovered) == ("continuation", True, False, True)
    # A pause settled behind the Gap is not left reading as running either.
    paused = state.recover_lifecycle("paused", True).snapshot()
    assert paused["lifecycle_state"] == "paused"
    assert _capabilities(paused) == ("continuation", False, True, True)


@pytest.mark.parametrize(
    ("value", "indeterminate"),
    (
        ("pending", False), ("running", True), ("pausing", True), ("paused", False),
        ("canceling", True), ("interrupted", False), ("completed", False),
    ),
)
def test_unknown_progress_animates_only_while_the_lifecycle_works(
    value: str, indeterminate: bool,
) -> None:
    state = _state().advance(_event(1, StateChanged(SessionState(value))), 0)
    assert state.snapshot()["presentation"]["indeterminate"] is indeterminate


def _terminal_event(sequence: int) -> SessionEventView:
    # The reducer reads only the body type of a Terminal event.
    return SessionEventView(
        SESSION, sequence, "2026-01-01T00:00:02+00:00",
        CORE_EVENT_SCHEMA_VERSION, "Terminal", {},
    )


def test_live_audit_latch_publishes_one_revision_and_survives_loss() -> None:
    running = _state().advance(_event(1, StateChanged(SessionState.RUNNING)), 0)
    assert running.snapshot()["live_audit_degraded"] is False

    latched = running.note_audit_degraded()
    assert latched.snapshot()["live_audit_degraded"] is True
    assert (latched.revision, latched.urgent_revision) == (running.revision + 1, running.revision + 1)
    assert latched.note_audit_degraded() is latched

    lost = latched.lose_history(2).advance(_event(3, Gap(2)), 0)
    lost = lost.advance(_event(4, _progress(done=10)), 1)
    lost = lost.advance(_event(5, PhaseChanged("verify")), 2)
    assert lost.snapshot()["live_audit_degraded"] is True
    assert lost.recover_lifecycle("running", True).snapshot()["live_audit_degraded"] is True
    paused = lost.advance(_event(6, StateChanged(SessionState.PAUSED)), 3)
    assert paused.snapshot()["live_audit_degraded"] is True


@pytest.mark.parametrize("end", ("lifecycle", "recovered", "terminal-event", "record"))
def test_live_audit_warning_ends_with_any_terminal_fact(end: str) -> None:
    latched = _state().advance(
        _event(1, StateChanged(SessionState.RUNNING)), 0,
    ).note_audit_degraded()
    if end == "lifecycle":
        ended = latched.advance(_event(2, StateChanged(SessionState.COMPLETED)), 0)
    elif end == "recovered":
        ended = latched.recover_lifecycle("canceled", True)
    elif end == "terminal-event":
        # A Terminal replayed past a Gap that swallowed the terminal state.
        ended = latched.advance(_event(2, Gap(2)), 0).advance(_terminal_event(3), 0)
        assert ended.lifecycle_state == "running"
    else:
        ended = latched.advance(_record(), 0)
    assert ended.snapshot()["live_audit_degraded"] is False
    if end in ("lifecycle", "recovered"):
        # The tail may replay an older non-terminal state over a terminal one.
        replayed = ended.advance(_event(3, StateChanged(SessionState.PAUSED)), 0)
        assert replayed.lifecycle_state == "paused"
        assert replayed.snapshot()["live_audit_degraded"] is False
    if end == "record":
        assert ended.snapshot()["terminal_result"]["audit"] == "degraded"
        # Once the result arrives the page reads only its audit axis.
        healthy = replace(_record(), result=replace(_record().result, audit="ok"))
        assert latched.advance(healthy, 0).snapshot()["terminal_result"]["audit"] == "ok"
        assert latched.advance(healthy, 0).snapshot()["live_audit_degraded"] is False


def test_live_audit_fact_after_a_terminal_state_latches_without_a_revision() -> None:
    finishing = _state().advance(_event(1, StateChanged(SessionState.COMPLETED)), 0)
    latched = finishing.note_audit_degraded()
    assert latched.audit_degraded
    assert latched.revision == finishing.revision
    assert latched.snapshot() == finishing.snapshot()
    observed = _state().advance(_terminal_event(1), 0)
    assert observed.note_audit_degraded().revision == observed.revision
    ended = _state().advance(_record(), 0)
    assert ended.note_audit_degraded().snapshot() == ended.snapshot()


def test_new_session_presentation_starts_without_the_live_audit_warning() -> None:
    _state().note_audit_degraded()
    assert _state().snapshot()["live_audit_degraded"] is False
