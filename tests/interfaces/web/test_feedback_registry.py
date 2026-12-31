from dataclasses import replace
from datetime import datetime, timezone

import pytest

from namisync.core.events import PhaseChanged, Progress, StateChanged
from namisync.core.recovery import RecoveryQueue, RecoveryTask
from namisync.core.session import SessionState
from namisync.interfaces.task_port import RestoredTask
from namisync.interfaces.web.feedback import DesktopFeedback
from tests.interfaces.web._drain_fixtures import (
    REQUEST, SESSION, _Service, _event, _execution_event, _publish_terminal,
    _record, _registry, _release_terminal, _start,
)


class _Feedback:
    def __init__(self, registry):
        self.calls = []
        registry.set_feedback(self)

    def started(self):
        self.calls.append("start")

    def capture(self, record, *, provisional):
        self.calls.append(("capture", record.kind))
        return lambda folders: self.calls.append(("finish", record.session_id, tuple(f.display for f in folders)))


def test_feedback_uses_current_phase_and_clears_before_release():
    registry, service = _registry()
    feedback = _Feedback(registry)
    plan = _start(registry)
    assert registry.feedback_progress() == (("running", None),)
    service.sink(_execution_event(SESSION, 2, Progress("scan", 1, 4, 0, 0, None)))
    assert registry.feedback_progress() == (("running", 25.0),)
    service.sink(_execution_event(SESSION, 3, PhaseChanged("plan")))
    assert registry.feedback_progress() == (("running", None),)
    service.sink(_event(4, "Terminal"))
    assert registry.feedback_progress() == ()
    assert feedback.calls == ["start"]
    service.sink(_record())
    service.sink(_record())
    _release_terminal(registry, plan.task_id, SESSION)
    assert _start(registry) == plan
    assert feedback.calls == ["start", ("capture", "sync-plan"), ("finish", SESSION, ("source", "target"))]


@pytest.mark.parametrize("early", [False, True])
def test_only_the_first_admitted_execution_verify_transition_notifies(early):
    class Execution(_Service):
        def start_task_execution(self, *args, delivery_factory, **kwargs):
            def attach(task_id):
                self.execution = delivery_factory(task_id)
                return self.execution

            result = super().start_task_execution(*args, delivery_factory=attach, **kwargs)
            if early:
                self.execution(_execution_event(result.session_id, 2, PhaseChanged("verify")))
                self.before_publication = feedback._alerts.deadline
            return result

    registry, service = _registry(Execution())
    feedback = DesktopFeedback()
    registry.set_feedback(feedback)
    feedback.select_notifications(frozenset({"sync-verify-started"}))
    feedback._deactivate()
    plan = _start(registry)
    _publish_terminal(registry, plan)
    _release_terminal(registry, plan.task_id, SESSION)
    result = registry.start_execution(
        plan.task_id, request_id=REQUEST, expected_revision=0, destructive_acknowledged=False,
        command_id="5" * 32, wire_intent=("execute",),
    )
    if early:
        assert service.before_publication is None
    else:
        service.execution(_execution_event(result.session_id, 2, PhaseChanged("verify")))
    group = feedback._alerts.take(float("inf"))
    assert group.text() == ("Sync finished · Verification started", "source → target")
    service.execution(_execution_event(result.session_id, 3, PhaseChanged("verify")))
    assert feedback._alerts.deadline is None


def test_early_execution_completion_waits_for_original_receipt():
    class LostReply(_Service):
        def start_task_execution(self, task_id, request_id, *, delivery_factory, **kwargs):
            sink = delivery_factory(task_id)
            self.admitted = replace(plan, session_id="b" * 32, request_id="c" * 32)
            sink(replace(_event(1), session_id=self.admitted.session_id))
            self.early_progress = registry.feedback_progress()
            sink(replace(_record(kind="sync-execution", supports_pause=True),
                         session_id=self.admitted.session_id))
            self.early_calls = feedback.calls.copy()
            raise RuntimeError("lost reply")

        def recover_task_execution(self, *args, **kwargs):
            return self.admitted

    registry, service = _registry(LostReply())
    feedback = _Feedback(registry)
    plan = _start(registry)
    _publish_terminal(registry, plan)
    _release_terminal(registry, plan.task_id, SESSION)
    feedback.calls.clear()
    result = registry.start_execution(
        plan.task_id, request_id=REQUEST, expected_revision=0, destructive_acknowledged=False,
        command_id="5" * 32, wire_intent=("execute",),
    )
    assert service.early_progress == ()
    assert service.early_calls == [("capture", "sync-execution")]
    assert result == registry.replay_start("5" * 32, ("execute",)) == service.admitted
    assert feedback.calls == [("capture", "sync-execution"), ("finish", result.session_id, ("source", "target"))]


def test_finish_before_setup_receipt_uses_published_folders():
    class EarlyFinish(_Service):
        def start_plan(self, *args, **kwargs):
            plan = super().start_plan(*args, **kwargs)
            self.sink(_record())
            return plan

    registry, _ = _registry(EarlyFinish())
    feedback = _Feedback(registry)
    _start(registry, source=r"D:\Photos", target=r"E:\Backup\Photos")
    assert feedback.calls == [
        ("capture", "sync-plan"), ("finish", SESSION, (r"D:\Photos", r"E:\Backup\Photos")),
    ]


def test_rolled_back_start_discards_early_finish():
    class FailedStart(_Service):
        def start_plan(self, *args, **kwargs):
            plan = super().start_plan(*args, **kwargs)
            if len(self.start_calls) == 1:
                self.sink(_record())
                raise RuntimeError("failed start")
            return plan

    registry, _ = _registry(FailedStart())
    feedback = _Feedback(registry)
    with pytest.raises(RuntimeError, match="task start failed"):
        _start(registry)
    _start(registry)
    assert feedback.calls == [("capture", "sync-plan"), "start"]


def test_reconnection_reads_terminal_result_silently():
    registry, service = _registry()
    feedback = _Feedback(registry)
    plan = _start(registry)
    service.sink.fail(SESSION)
    service.reobserve_result = _record()
    snapshot = registry.read_task_snapshot(plan.task_id, SESSION, after_revision=None)
    assert snapshot["session_state"] == "completed"
    service.sink(_record())  # Late delivery to the retired sink.
    assert feedback.calls == ["start"]
    assert registry.feedback_progress() == ()


def test_restored_pause_stays_silent_until_running_in_this_process():
    registry, service = _registry()
    feedback = _Feedback(registry)
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    task_id = "task-" + "a" * 32
    queue = RecoveryQueue(1, now, "host", None, None, 1, held=True, started_at=now)
    saved = RecoveryTask(task_id, (), None, "verify", REQUEST, SESSION, False, queue=queue)
    service.restore_tasks = lambda: (RestoredTask(saved, "inventory", (), held=True),)
    service.reobserve_result = replace(_record(terminal=False, kind="verify", supports_pause=True),
                                       state="paused", started_at=now.isoformat())
    registry.bind_recovery_order((task_id,))
    registry.restore_tasks()
    sink = service.reobserve_calls[0][1]
    assert registry.feedback_progress() == ()
    sink(_execution_event(SESSION, 1, StateChanged(SessionState.PENDING)))
    sink.external_wait(SESSION, True)
    assert feedback.calls == [] and registry.feedback_progress() == ()
    sink(_event(2))
    sink(_execution_event(SESSION, 3, Progress("verify", 0, 1, 3, 4, None)))
    assert registry.feedback_progress() == (("running", 75.0),)
    sink(_execution_event(SESSION, 4, StateChanged(SessionState.PAUSED)))
    assert registry.feedback_progress() == (("paused", 75.0),)
    assert feedback.calls == ["start"]
    registry.begin_close()
    assert registry.feedback_progress() == ()


@pytest.mark.parametrize("fault", ["started", "capture", "finish"])
def test_feedback_failure_cannot_interrupt_terminal_delivery(fault):
    class Broken(_Feedback):
        def fail(self, stage):
            if stage == fault:
                self.calls.append(stage)
                raise RuntimeError

        def started(self):
            self.fail("started")

        def capture(self, record, *, provisional):
            self.fail("capture")
            return lambda folders: self.fail("finish")

    registry, service = _registry()
    feedback = Broken(registry)
    plan = _start(registry)
    service.sink(_record())
    _release_terminal(registry, plan.task_id, SESSION)
    assert feedback.calls == [fault]
    assert registry.feedback_progress() == ()
