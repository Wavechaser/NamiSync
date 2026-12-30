"""Bounded, adapter-owned presentation reduction for one observed task session."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, replace
from math import exp, isfinite
from copy import deepcopy

from namisync.interfaces.task_port import TaskDeliveryUpdate
from namisync.workflows.views import PhaseResultView, SessionEventView, SessionRecordView


_RATE_HORIZON_SECONDS = 5.0
# The dispatcher control matrix (``control_decision``) restated over wire state
# names, because the drain may not import the dispatcher. A test enumerates
# every session state and both pause supports against the matrix itself.
_SESSION_STATES = frozenset({
    "pending", "running", "pausing", "paused", "canceling",
    "completed", "failed", "canceled", "refused", "interrupted",
})
_TERMINAL_STATES = frozenset({"completed", "failed", "canceled", "refused"})
_PAUSABLE_STATES = frozenset({"running"})
_RESUMABLE_STATES = frozenset({"paused", "interrupted"})
_STOPPABLE_STATES = _SESSION_STATES - _TERMINAL_STATES - {"canceling"}
# Entering RUNNING sets the session's start time; PAUSING is reached only from it.
_STARTED_STATES = frozenset({"running", "pausing"})
# Only these states do work, so only they animate unknown progress.
_WORKING_STATES = frozenset({"running", "pausing", "canceling"})


# Frequent facts a waiting read may batch briefly; every other change ends its hold.
_BATCHED_EVENTS = frozenset({"Progress", "ItemOutcome", "IntegrityOutcome"})


class ProgressPresentationError(ValueError):
    """A structurally valid Progress event conflicts with prior display facts."""


def _percent(done: str | None, total: str | None) -> float | None:
    if done is None or total is None or int(total) <= 0:
        return None
    scaled = int(done) * 1_000_000 // int(total)
    return max(0.0, min(100.0, scaled / 10_000))


def _active_item(progress: dict[str, object]) -> dict[str, object] | None:
    if progress["item_id"] is None:
        return None
    return {key: progress[key] for key in (
        "item_id", "item_type", "item_attempt_id", "item_bytes_done", "item_bytes_total",
    )}


def _same_item(left: dict[str, object], right: dict[str, object]) -> bool:
    return left["item_id"] == right["item_id"] and left["item_type"] == right["item_type"]


def _aggregate_advances(previous: dict[str, object], current: dict[str, object]) -> bool:
    if current["items_done"] < previous["items_done"] or int(current["bytes_done"]) < int(previous["bytes_done"]):
        return False
    if previous["items_total"] is not None and current["items_total"] != previous["items_total"]:
        return False
    old_total = previous["bytes_total"]
    new_total = current["bytes_total"]
    if old_total is not None and new_total is None:
        return False
    if previous["phase"] == "execute" and old_total is not None and new_total != old_total:
        return False
    return not (previous["phase"] != "execute" and old_total is not None and int(new_total) < int(old_total))


def _attempt_advances(previous: dict[str, object], current: dict[str, object]) -> bool:
    old_done = previous["item_bytes_done"]
    new_done = current["item_bytes_done"]
    if old_done is None:
        return new_done is None
    if new_done is None:
        return True
    return int(new_done) >= int(old_done) and current["item_bytes_total"] == previous["item_bytes_total"]


@dataclass(frozen=True, slots=True)
class TaskPresentationState:
    """No outcome map, browser draft, or effect authority is retained here."""

    task_id: str
    session_id: str
    revision: int = 0
    urgent_revision: int = 0
    last_reduced_sequence: int = 0
    session_state: str = "active"
    phase: str | None = None
    phase_authority: str = "unknown"
    progress: dict[str, object] | None = None
    active_item: dict[str, object] | None = None
    last_settled_operation_id: str | None = None
    last_settled_integrity_item_id: str | None = None
    aggregate_high_water: float | None = None
    item_high_water: float | None = None
    sample_at: float | None = None
    sample_bytes_done: str | None = None
    smoothed_rate: float | None = None
    throughput_bytes_per_second: float | None = None
    eta_seconds: float | None = None
    gap_first_missed_seq: int | None = None
    verify_entered: bool = False
    loss_count: int = 0
    lifecycle_changes: int = 0
    progress_inconsistent: bool = False
    terminal_result: dict[str, object] | None = None
    started_at: str | None = None
    ended_at: str | None = None
    lifecycle_state: str = "pending"
    started: bool = False
    external_wait: bool = False
    resume_notice: str | None = None
    # The session's audit-degraded latch and whether a terminal lifecycle
    # state or Terminal event was reduced (sticky, so a replayed older state
    # cannot revive the warning); see ``live_audit_degraded``.
    audit_degraded: bool = False
    terminal_observed: bool = False
    supports_pause: bool = field(kw_only=True)

    def __post_init__(self) -> None:
        if type(self.supports_pause) is not bool:
            raise TypeError("task presentation pause support must be a Boolean")

    def restore_progress(self, phase: PhaseResultView) -> TaskPresentationState:
        """Rebuild paused totals without inventing a live attempt or a speed sample."""
        progress = {
            "phase": phase.phase, "items_done": phase.items_done, "items_total": phase.items_total,
            "bytes_done": phase.bytes_done, "bytes_total": phase.bytes_total, "item_id": None,
        }
        return replace(
            self, phase=phase.phase, phase_authority="progress", progress=progress,
            aggregate_high_water=_percent(phase.bytes_done, phase.bytes_total),
            verify_entered=phase.phase == "verify", revision=self.revision + 1,
            urgent_revision=self.revision + 1,
        )

    def note_external_wait(self, waiting: bool) -> TaskPresentationState:
        if self.lifecycle_state != "pending" or self.terminal_observed or waiting == self.external_wait:
            return self
        return replace(self, external_wait=waiting, revision=self.revision + 1,
                       urgent_revision=self.revision + 1)

    @property
    def live_audit_degraded(self) -> bool:
        """Advisory: the terminal result alone decides the final audit status."""

        return (
            self.audit_degraded and self.session_state == "active"
            and self.lifecycle_state not in _TERMINAL_STATES
            and not self.terminal_observed and self.terminal_result is None
        )

    def note_audit_degraded(self) -> TaskPresentationState:
        """Latch the session's audit-degraded fact; idempotent.

        A revision is published only when the displayed value changes, so a
        fact first seen after a terminal lifecycle latches silently.
        """

        if self.audit_degraded:
            return self
        latched = replace(self, audit_degraded=True)
        if latched.live_audit_degraded == self.live_audit_degraded:
            return latched
        return replace(latched, revision=self.revision + 1, urgent_revision=self.revision + 1)

    def _clear_progress(self, *, phase: str | None = None, authority: str = "unknown") -> TaskPresentationState:
        return replace(
            self, phase=phase, phase_authority=authority, progress=None,
            active_item=None, aggregate_high_water=None, item_high_water=None,
            sample_at=None, sample_bytes_done=None, smoothed_rate=None,
            throughput_bytes_per_second=None, eta_seconds=None,
        )

    def recover_lifecycle(
        self, state: str, started: bool, resume_notice: str | None = None,
    ) -> TaskPresentationState:
        """Adopt the record read on stream replacement before its tail is reduced.

        The record is read before the replay subscription opens, so it is newer
        than every reduced event; a later StateChanged in the tail reduces over it.
        """

        if state not in _SESSION_STATES or type(started) is not bool:
            raise ValueError("recovered task lifecycle is invalid")
        if self.session_state != "active":
            return self
        if resume_notice == "recovery-uncertain":
            resume_notice = "Could not confirm the change. Reopen NamiSync to check saved work."
        recovered = replace(self, lifecycle_state=state, started=self.started or started, external_wait=False,
                            resume_notice=resume_notice,
                            terminal_observed=self.terminal_observed or state in _TERMINAL_STATES)
        if recovered == self:
            return self
        return replace(recovered, revision=self.revision + 1, urgent_revision=self.revision + 1,
                       lifecycle_changes=self.lifecycle_changes + int(self.lifecycle_state != state))

    def lose_history(self, first_missed: int) -> TaskPresentationState:
        minimum = self.gap_first_missed_seq
        return replace(
            self._clear_progress(), revision=self.revision + 1, urgent_revision=self.revision + 1,
            gap_first_missed_seq=first_missed if minimum is None else min(minimum, first_missed),
            loss_count=self.loss_count + 1, external_wait=False,
            last_settled_operation_id=None, last_settled_integrity_item_id=None,
        )

    def advance(self, update: TaskDeliveryUpdate, now: float) -> TaskPresentationState:
        """Apply one host observation; old replay cannot regress newer facts."""

        if type(update) is SessionRecordView:
            record = update
            if self.terminal_result is not None or self.session_state != "active":
                if (
                    self.session_state != record.state
                    or self.terminal_result != (None if record.result is None else asdict(record.result))
                    or self.started_at != record.started_at
                    or self.ended_at != record.ended_at
                ):
                    raise ValueError("terminal replay changed task record")
                return self
            result = record.result
            axes = None if result is None else asdict(result)
            return replace(
                self._clear_progress(), revision=self.revision + 1, urgent_revision=self.revision + 1,
                session_state=record.state, lifecycle_state=record.state, external_wait=False,
                lifecycle_changes=self.lifecycle_changes + int(self.lifecycle_state != record.state),
                verify_entered=self.verify_entered or bool(result and any(
                    phase.phase == "verify" and phase.items_done > 0 for phase in result.phases
                )),
                terminal_result=axes,
                started_at=record.started_at, ended_at=record.ended_at,
            )

        if type(update) is not SessionEventView:
            raise TypeError("task snapshot update has invalid type")
        event = update
        body = event.body
        if self.session_state != "active":
            return self
        if event.body_type == "Gap":
            missed = body["first_missed_seq"]
            minimum = missed if self.gap_first_missed_seq is None else min(missed, self.gap_first_missed_seq)
            if event.sequence <= self.last_reduced_sequence:
                if minimum == self.gap_first_missed_seq:
                    return self
                return replace(
                    self, revision=self.revision + 1, urgent_revision=self.revision + 1,
                    gap_first_missed_seq=minimum, loss_count=self.loss_count + 1,
                    sample_at=None, sample_bytes_done=None, smoothed_rate=None,
                    throughput_bytes_per_second=None, eta_seconds=None,
                )
            return self.lose_history(missed)
        if event.sequence <= self.last_reduced_sequence:
            return self
        state = replace(self, last_reduced_sequence=event.sequence)
        kind = event.body_type
        if kind == "PhaseChanged":
            phase = body["phase"]
            state = replace(state, phase_authority="phase_changed") if state.phase == phase else state._clear_progress(phase=phase, authority="phase_changed")
        elif kind == "Progress":
            try:
                state = state._advance_progress(body, now)
            except ProgressPresentationError:
                state = replace(state._clear_progress(), progress_inconsistent=True)
        elif kind in {"ItemOutcome", "IntegrityOutcome"}:
            if kind == "ItemOutcome" and body["phase"] == "execute":
                state = replace(state, last_settled_operation_id=body["item_id"])
            elif kind == "IntegrityOutcome":
                state = replace(state, last_settled_integrity_item_id=body["item_id"])
            if state.phase == body["phase"] and state.active_item is not None:
                active = state.active_item
                matches = active["item_id"] == body["item_id"] and (
                    active["item_type"] == body["item_type"] or (
                        state.phase == "verify" and kind == "IntegrityOutcome" and active["item_type"] == "operation"
                    )
                )
                if matches:
                    state = replace(state, active_item=None, item_high_water=None)
        elif kind == "StateChanged":
            value = body["state"]
            if value not in _SESSION_STATES:
                raise ValueError("task state change names an unknown state")
            state = replace(
                state, lifecycle_state=value, external_wait=False, resume_notice=None,
                lifecycle_changes=self.lifecycle_changes + int(value != self.lifecycle_state),
                started=state.started or value in _STARTED_STATES,
                terminal_observed=state.terminal_observed or value in _TERMINAL_STATES,
            )
            if value in {"running", "pausing", "paused", "canceling"}:
                state = replace(
                    state, sample_at=None,
                    sample_bytes_done=None, smoothed_rate=None,
                    throughput_bytes_per_second=None, eta_seconds=None,
                )
        elif kind == "Terminal":
            state = replace(state._clear_progress(), terminal_observed=True, external_wait=False)
        return replace(state, revision=self.revision + 1,
                       urgent_revision=self.urgent_revision if kind in _BATCHED_EVENTS else self.revision + 1,
                       verify_entered=self.verify_entered or state.phase == "verify"
                       or (kind == "IntegrityOutcome" and body["phase"] == "verify"))

    def _advance_progress(self, body: object, now: float) -> TaskPresentationState:
        progress = {key: body[key] for key in (
            "phase", "items_done", "items_total", "bytes_done", "bytes_total",
            "item_id", "item_type", "item_attempt_id", "item_bytes_done", "item_bytes_total",
        )}
        domain = self
        if self.phase is not None and progress["phase"] != self.phase:
            if self.phase_authority == "phase_changed":
                raise ProgressPresentationError("progress disagrees with reliable phase")
            domain = self._clear_progress()
        if domain.progress is not None and not _aggregate_advances(domain.progress, progress):
            raise ProgressPresentationError("progress aggregate regressed")
        active = _active_item(progress)
        previous = domain.active_item
        if active is not None:
            if previous is not None:
                old_attempt = previous["item_attempt_id"]
                new_attempt = active["item_attempt_id"]
                if _same_item(previous, active):
                    if old_attempt is not None and new_attempt is None:
                        raise ProgressPresentationError("progress attempt disappeared")
                    if old_attempt is not None and new_attempt == old_attempt and not _attempt_advances(previous, active):
                        raise ProgressPresentationError("progress attempt regressed")
                elif old_attempt is not None and new_attempt == old_attempt:
                    raise ProgressPresentationError("progress attempt changed item")
            elif domain.progress is not None and domain.progress["item_id"] is not None:
                settled = _active_item(domain.progress)
                assert settled is not None
                if _same_item(settled, active) or (
                    settled["item_attempt_id"] is not None and active["item_attempt_id"] == settled["item_attempt_id"]
                ):
                    raise ProgressPresentationError("settled progress item reactivated")
        aggregate_percent = _percent(progress["bytes_done"], progress["bytes_total"])
        item_percent = None if active is None else _percent(active["item_bytes_done"], active["item_bytes_total"])
        same_item = previous is not None and active is not None and _same_item(previous, active)
        attempt_changed = (
            same_item and previous["item_attempt_id"] is not None
            and previous["item_attempt_id"] != active["item_attempt_id"]
        )
        aggregate_high_water = (
            None if aggregate_percent is None else max(domain.aggregate_high_water or 0, aggregate_percent)
        )
        item_high_water = (
            domain.item_high_water if same_item and item_percent is None else
            None if item_percent is None else
            max(domain.item_high_water or 0, item_percent) if same_item else item_percent
        )
        reset_sample = (
            domain.sample_at is None or domain.sample_bytes_done is None
            or domain.progress is None or domain.progress["bytes_total"] != progress["bytes_total"]
            or attempt_changed
        )
        if reset_sample or now <= domain.sample_at:
            rate = None
        else:
            elapsed = now - domain.sample_at
            observed = (int(progress["bytes_done"]) - int(domain.sample_bytes_done)) / elapsed
            alpha = 1 - exp(-elapsed / _RATE_HORIZON_SECONDS)
            rate = observed if domain.smoothed_rate is None else alpha * observed + (1 - alpha) * domain.smoothed_rate
            if not isfinite(rate) or rate < 0:
                rate = None
        eta = None
        if rate is not None and rate > 0 and progress["bytes_total"] is not None:
            estimate = (int(progress["bytes_total"]) - int(progress["bytes_done"])) / rate
            eta = estimate if isfinite(estimate) and estimate >= 0 else None
        return replace(
            domain, phase=progress["phase"],
            phase_authority="phase_changed" if domain.phase_authority == "phase_changed" else "progress",
            progress=progress, active_item=active,
            aggregate_high_water=aggregate_high_water, item_high_water=item_high_water,
            sample_at=now, sample_bytes_done=progress["bytes_done"], smoothed_rate=rate,
            throughput_bytes_per_second=rate, eta_seconds=eta,
        )

    @property
    def feedback_state(self) -> str | None:
        if self.terminal_observed or self.session_state != "active":
            return None
        if self.lifecycle_state in _WORKING_STATES:
            return "running"
        if self.lifecycle_state == "paused" and self.started:
            return "paused"
        return None

    @property
    def display_percent(self) -> float | None:
        progress = self.progress
        if progress is None or progress["bytes_total"] is None:
            return None
        if int(progress["bytes_total"]) > 0:
            return self.aggregate_high_water
        if progress["bytes_total"] == "0" and progress["items_total"] is not None and progress["items_total"] > 0:
            return max(0.0, min(100.0, progress["items_done"] / progress["items_total"] * 100))
        return None

    def snapshot(self) -> dict[str, object]:
        """Return detached, bounded display facts; no retained item-result map."""

        progress = self.progress
        active = self.active_item
        item_percent = (
            self.item_high_water
            if active is not None and active["item_bytes_total"] is not None
            and int(active["item_bytes_total"]) > 0 else None
        )
        display_percent = self.display_percent
        lifecycle = self.lifecycle_state
        live = self.session_state == "active" and lifecycle not in _TERMINAL_STATES
        return {
            "wire_version": 8,
            **({"resume_notice": self.resume_notice} if live and lifecycle == "paused" and self.resume_notice else {}),
            "verify_entered": self.verify_entered,
            "loss_count": self.loss_count,
            "lifecycle_changes": self.lifecycle_changes,
            "task_id": self.task_id,
            "session_id": self.session_id,
            "revision": self.revision,
            "session_state": self.session_state,
            "lifecycle_state": lifecycle,
            "external_wait": self.external_wait,
            "phase": self.phase,
            "active_item": None if active is None else {
                "item_id": active["item_id"], "item_type": active["item_type"],
            },
            "last_settled_operation_id": self.last_settled_operation_id,
            "last_settled_integrity_item_id": self.last_settled_integrity_item_id,
            "presentation": {
                "item_percent": item_percent,
                "items_done": None if progress is None else progress["items_done"],
                "items_total": None if progress is None else progress["items_total"],
                "value": 0.0 if display_percent is None else display_percent,
                "determinate": display_percent is not None,
                "indeterminate": display_percent is None and live and lifecycle in _WORKING_STATES,
                "throughput_bytes_per_second": self.throughput_bytes_per_second,
                "eta_seconds": self.eta_seconds,
            },
            "gap_first_missed_seq": self.gap_first_missed_seq,
            "progress_inconsistent": self.progress_inconsistent,
            "live_audit_degraded": self.live_audit_degraded,
            "terminal_result": None if self.terminal_result is None else deepcopy(self.terminal_result),
            "started_at": self.started_at,
            "ended_at": self.ended_at,
            "session_progress": (
                None if not live else "continuation" if self.started else "none"
            ),
            "can_pause": live and self.supports_pause and lifecycle in _PAUSABLE_STATES,
            "can_resume": live and lifecycle in _RESUMABLE_STATES,
            "can_stop": live and lifecycle in _STOPPABLE_STATES,
        }
