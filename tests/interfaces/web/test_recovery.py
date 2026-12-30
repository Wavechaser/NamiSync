"""Saved rail and database state across a killed owner and two new owners."""

import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from unittest.mock import patch as mock_patch
from dataclasses import replace
import sqlite3
from threading import Event
from time import monotonic

import pytest

from _child_process import Child, run_child
from _db_fixtures import replace_ledger_instance
from namisync.core.events import StateChanged
from namisync.db.claims import DatabaseInUse, acquire_database_claim
from namisync.db.history import HistoryObserver
from namisync.db.recovery import DesktopRecovery, saved_work_blocks
from namisync.interfaces.service import DesktopExit, NamiSyncService
from namisync.interfaces.task_port import TaskAdmissionBusyError, TaskUnavailableError
from namisync.interfaces.web.drain import TaskRegistry
from namisync.workflows import LocationCandidate, RecoveryRefused, RecoveryUncertain
from tests.interfaces.web._drain_fixtures import (
    _open_saved_tasks, _release_terminal, _wait_terminal_snapshot, _recovery_desktop as _desktop, _queue_blocked,
)
from tests.interfaces.web._recovery_child import _pause_execution, _pause_integrity, _await_pause


_CHILD = "from tests.interfaces.web._recovery_child import run; run()"


def _paused(root, service, registry):
    source, target = root / "source", root / "target"
    source.mkdir()
    target.mkdir()
    (source / "one.txt").write_text("one")
    _, record = _pause_execution(service, registry, source, target)
    return record


def test_exit_gap_survives_late_history_commit_and_reopen(tmp_path, monkeypatch):
    paused, flushing, release = Event(), Event(), Event()
    on_event, flush = HistoryObserver.on_event, HistoryObserver.flush

    def observe(observer, envelope):
        if isinstance(envelope.body, StateChanged) and envelope.body.state == "paused":
            paused.set()
        return on_event(observer, envelope)

    def stall(observer):
        if paused.is_set():
            flushing.set()
            assert release.wait(10)
        flush(observer)

    monkeypatch.setattr(HistoryObserver, "on_event", observe)
    monkeypatch.setattr(HistoryObserver, "flush", stall)
    with _desktop(tmp_path) as (service, registry, store), ThreadPoolExecutor(1) as pool:
        saving = pool.submit(_paused, tmp_path, service, registry)
        try:
            assert flushing.wait(5)
            service.limit_exit_audit(monotonic())
            record = saving.result(2)
            saved, = store.read()
            assert saved.queue.audit_gap
        finally:
            release.set()
    with _desktop(tmp_path) as (service, registry, store):
        assert store.read()[0].queue.audit_gap
        assert len(service.get_history_items(saved.request_id).items) == 1
        registry.open_saved_task(saved.task_id, saved.session_id)
        restored = service._dispatcher.get(saved.session_id)
        assert restored.checkpoint.materialize() == record.checkpoint.materialize()
        assert registry.control_all_tasks("resume").resumed == 1
        done = _wait_terminal_snapshot(registry, saved.task_id, saved.session_id)
        assert done["session_state"] == "completed"
        result = service._dispatcher.get(saved.session_id).result
        assert result.audit == "degraded" and len(result.items) == 6
        summary = service.get_history_summary(saved.request_id)
        assert summary.item_count == 6 and summary.duplicate_item_count == 0


@pytest.mark.parametrize("failure", ["start", "timeout"])
def test_failed_pause_cannot_intercept_the_next_desktop(tmp_path, monkeypatch, failure):
    from namisync.dispatcher.event_bus import EventHub
    from tests.interfaces.web import _recovery_child

    original = EventHub.emit
    with _desktop(tmp_path / "first") as (service, registry, _):
        def no_item(*args, **kwargs):
            assert EventHub.emit is not original
            if failure == "start":
                raise RuntimeError("start refused")
            # Expire the wait before a queued session could emit its first item.
            monkeypatch.setattr(_recovery_child, "monotonic", iter((0, 60)).__next__)
            return registry.list_tasks().tasks[0]

        monkeypatch.setattr(registry, "start_execution", no_item)
        with pytest.raises(RuntimeError if failure == "start" else AssertionError,
                           match="start refused" if failure == "start" else "expected pause"):
            _paused(tmp_path / "first", service, registry)
    assert EventHub.emit is original
    monkeypatch.undo()
    with _desktop(tmp_path / "next") as (service, registry, _):
        paused = _paused(tmp_path / "next", service, registry)
        assert registry.control_all_tasks("resume").resumed == 1
        task, = registry.list_tasks().tasks
        done = _wait_terminal_snapshot(registry, task.task_id, paused.session_id)
        assert done["session_state"] == "completed"
    assert EventHub.emit is original


@pytest.mark.parametrize("action", ["stop", "close"])
def test_withdraw_held_during_bulk_open(tmp_path, monkeypatch, action):
    run_child(_CHILD, str(tmp_path), "held", "exit")
    with _desktop(tmp_path) as (service, registry, store), ThreadPoolExecutor(2) as pool:
        saved, = store.read()
        ids = saved.task_id, saved.session_id
        entered, release = Event(), Event()
        load = store.load

        def stalled(task):
            entered.set()
            assert release.wait(10)
            yield from load(task)

        monkeypatch.setattr(store, "load", stalled)
        opening = pool.submit(registry.control_all_tasks, "resume")
        try:
            assert entered.wait(5)
            if action == "stop":
                assert pool.submit(registry.control_execution, *ids, "cancel").result(5).accepted
            else:
                pool.submit(registry.request_task_close, *ids).result(5)
            _wait_terminal_snapshot(registry, *ids)
            _release_terminal(registry, *ids)
            registry.close_task(*ids)
        finally:
            release.set()
        assert opening.result(5).resumed == 0
        assert not store.read() and not service._plan_selections
        assert not registry._plan_views
        assert not list((tmp_path / "target").iterdir())


@pytest.mark.parametrize("decision", ["stay", "bulk-stay", "exit", "stop", "close"])
def test_open_stream_does_not_own_the_desktop(tmp_path, monkeypatch, decision):
    with _desktop(tmp_path) as (service, registry, store):
        _paused(tmp_path, service, registry)
        saved, = store.read()
    with _desktop(tmp_path) as (service, registry, store), ThreadPoolExecutor(3) as pool:
        entered, release = Event(), Event()
        load = store.load
        calls = []

        def stalled(task):
            with closing(load(task)) as frames:
                yield next(frames)
                calls.append(task.session_id)
                entered.set()
                assert release.wait(20)
                yield from frames

        monkeypatch.setattr(store, "load", stalled)
        ids = saved.task_id, saved.session_id
        if decision == "stay":
            opening = pool.submit(registry.control_execution, *ids, "resume")
        elif decision == "bulk-stay":
            opening = pool.submit(registry.control_all_tasks, "resume")
        else:
            opening = pool.submit(registry.open_saved_task, *ids)

        def sibling():
            assert len(registry.list_tasks().tasks) == 1
            registry.control_all_tasks("pause")
            result = registry.control_all_tasks("resume")
            assert (result.resumed, result.opening) == (0, 1)
            _pause_integrity(service, registry, tmp_path / "source")
            first, second = store.read()
            assert first.queue.opening and second.queue.held
            assert service.prepare_desktop_exit() == DesktopExit(paused=2)
            if decision == "exit":
                registry.begin_close()
            else:
                service.stay_open()
            return second

        try:
            assert entered.wait(10)
            second = pool.submit(sibling).result(10)
            if decision in ("stop", "close"):
                stop = (pool.submit(registry.request_task_close, *ids) if decision == "close"
                        else pool.submit(registry.control_execution, *ids, "cancel"))
                assert not stop.done()
        finally:
            release.set()
        if decision == "exit":
            with pytest.raises(RecoveryRefused):
                opening.result(5)
            assert not service._plan_selections
            assert not registry._plan_views
        elif decision in ("stay", "bulk-stay"):
            result = opening.result(5)
            assert not (result.accepted if decision == "stay" else result.resumed or result.opening)
            assert store.read() == (saved, second)
            assert registry.control_execution(*ids, "resume").accepted
            _wait_terminal_snapshot(registry, *ids)
        else:
            opening.result(5)
            stop.result(5)
            _wait_terminal_snapshot(registry, *ids)
            assert service._dispatcher.get(saved.session_id).state == "canceled"
        assert calls == [saved.session_id]
        assert store.read()[1] == second
    if decision == "exit":
        with _desktop(tmp_path) as (service, registry, store):
            assert store.read() == (saved, second)
            registry.open_saved_task(*ids)


@pytest.mark.parametrize("interrupt", ["shutdown", "observer"])
def test_late_review_is_never_installed(tmp_path, monkeypatch, interrupt):
    from types import SimpleNamespace
    from namisync.interfaces.web.bridge import AdmissionGranted, BridgeDispatcher
    from namisync.interfaces.web.commands import production_command_specs
    from namisync.interfaces.web.host import _desktop_close_hooks, _quiesce_desktop
    from namisync.interfaces.web.readiness import CommandPhase, ReadinessContext

    with _desktop(tmp_path) as (service, registry, store):
        _paused(tmp_path, service, registry)
        saved, = store.read()
    with _desktop(tmp_path) as (service, registry, store), ThreadPoolExecutor(2) as pool:
        commands = production_command_specs(
            picker=lambda: None, slots=SimpleNamespace(), service=service, registry=registry, cosmetics=SimpleNamespace(),
            shell_ready=lambda _: None, readiness_echo=lambda *_: True,
        )
        bridge = BridgeDispatcher(document=SimpleNamespace(require_trusted=lambda: None), commands=commands,
                                  admit=lambda _: AdmissionGranted(ReadinessContext(CommandPhase.OPEN, 0)))
        task = registry._tasks[saved.task_id]
        entered, release, waiting = Event(), Event(), Event()
        project = service._project_plan

        def stalled(*args):
            result = project(*args)
            entered.set()
            assert release.wait(15)
            return result

        monkeypatch.setattr(service, "_project_plan", stalled)
        opening = pool.submit(bridge.dispatch, json.dumps({
            "schema_version": 1, "request_id": "ab"*16, "command": "open_saved_task",
            "payload": {"task_id": saved.task_id, "session_id": saved.session_id},
        }))
        try:
            assert entered.wait(5)
            if interrupt == "shutdown":
                assert service.prepare_desktop_exit() == DesktopExit(paused=1)
                close = pool.submit(_quiesce_desktop, _desktop_close_hooks(bridge, registry, service),
                                    after_waiters_wake=waiting.set)
                assert waiting.wait(5) and not close.done()
            else:
                task.sink(task.generation).fail(saved.session_id)
        finally:
            release.set()
        if interrupt == "shutdown":
            close.result(5)
        assert not opening.result(5)["ok"]
        assert task.unopened and not task.execution_operation_results
        assert not registry._plan_views and not service._plan_selections
        runtime = service._runtime
        assert not runtime._plans and not runtime._packed_plans._plans
        assert saved.request_id not in runtime._live_executions
        assert not service._dispatcher._item_events[saved.session_id]
        assert store.read() == (saved,)


@pytest.mark.parametrize("reopen", [False, True])
@pytest.mark.parametrize("bulk", [False, True])
def test_offline_resume_keeps_run_until_explicit_retry(tmp_path, reopen, bulk):
    if reopen:
        run_child(_CHILD, str(tmp_path), "pause", "exit")
    with _desktop(tmp_path) as (service, registry, store):
        if not reopen:
            _paused(tmp_path, service, registry)
        saved, = store.read()
        prefix = service.get_history_items(saved.request_id)
        assert len(prefix.items) == 1
        source = tmp_path / "source"
        offline = tmp_path / "unmounted"
        source.rename(offline)
        if bulk:
            assert registry.control_all_tasks("resume").resumed == 1
        else:
            assert registry.control_execution(saved.task_id, saved.session_id, "resume").accepted
        blocked = _await_pause(service, saved.session_id)
        assert "original path" in blocked.stored.resume_notice and "drive letter" in blocked.stored.resume_notice
        assert store.read() == (saved,)
        assert len(list((tmp_path / "target").iterdir())) == 1
        offline.rename(source)
        assert service.get_history_items(saved.request_id) == prefix
        assert registry.control_execution(saved.task_id, saved.session_id, "resume").accepted
        _wait_terminal_snapshot(registry, saved.task_id, saved.session_id)
        record = service._dispatcher.get(saved.session_id)
        assert record.result.status == "completed" and record.started_at == saved.queue.started_at
        assert len(record.result.items) == 6
        assert service.get_history_items(saved.request_id, through_order=prefix.through_order,
                                         removed_item_count=prefix.removed_item_count) == prefix
        assert service.get_history_summary(saved.request_id).duplicate_item_count == 0


def test_paused_sync_with_replaced_drive_requires_the_original_path(tmp_path, monkeypatch):
    with _desktop(tmp_path) as (service, registry, store):
        _paused(tmp_path, service, registry)
        saved, = store.read()
        resolve = service._runtime._resource_resolver
        with monkeypatch.context() as patch:
            patch.setattr(service._runtime, "_resource_resolver",
                          lambda path: object() if path == str(tmp_path / "target") else resolve(path))
            assert registry.control_execution(saved.task_id, saved.session_id, "resume").accepted
            notice = _await_pause(service, saved.session_id).stored.resume_notice
            assert "target" in notice and "original path" in notice and "drive letter" in notice
        assert store.read() == (saved,)
        assert len(list((tmp_path / "target").iterdir())) == 1
        assert registry.control_execution(saved.task_id, saved.session_id, "resume").accepted
        _wait_terminal_snapshot(registry, saved.task_id, saved.session_id)
        assert service._dispatcher.get(saved.session_id).result.status == "completed"


@pytest.mark.parametrize("uncertain", [False, True])
def test_unconfirmed_pause_cannot_resume_without_durable_withdrawal(tmp_path, monkeypatch, uncertain):
    with _desktop(tmp_path) as (service, registry, store):
        real = store.commit

        def commit(before, after, body=None):
            if after and after[0].queue and after[0].queue.started_at:
                if uncertain:
                    real(before, after, body)
                    raise RecoveryUncertain("acknowledgement and fresh read failed")
                raise RecoveryRefused("disk full")
            real(before, after, body)

        monkeypatch.setattr(store, "commit", commit)
        record = _paused(tmp_path, service, registry)
        task, = store.read()
        assert bool(task.queue) == uncertain and record.stored.resume_notice
        assert service.prepare_desktop_exit() == DesktopExit(
            uncertain=int(uncertain), unsaved=int(not uncertain),
        )
        service.stay_open()
        if uncertain:
            for action in ("resume", "cancel"):
                with pytest.raises(RecoveryUncertain):
                    registry.control_execution(task.task_id, task.session_id, action)
                with pytest.raises(RecoveryUncertain):
                    registry.control_all_tasks(action)
            assert store.read() == (task,)
        else:
            (tmp_path / "source").rename(tmp_path / "offline")
            assert registry.control_all_tasks("resume").resumed == 1
            notice = _await_pause(service, task.session_id).stored.resume_notice
            assert "original path" in notice and "stays open" in notice
        assert len(list((tmp_path / "target").iterdir())) == 1


@pytest.mark.parametrize("prefix", ["", "integrity-"])
def test_refused_open_does_not_report_an_interrupted_open_on_restart(tmp_path, monkeypatch, prefix):
    run_child(_CHILD, str(tmp_path), prefix + "pause", "exit")
    with _desktop(tmp_path) as (service, registry, store):
        saved, = store.read()

        def unavailable(task):
            assert task.queue.opening
            raise RecoveryRefused("temporarily unavailable")

        monkeypatch.setattr(store, "load", unavailable)
        with pytest.raises(RecoveryRefused, match="temporarily unavailable"):
            registry.open_saved_task(saved.task_id, saved.session_id)
    with _desktop(tmp_path) as (service, registry, store):
        assert store.read() == (saved,)
        row, = registry.list_tasks().tasks
        assert row.restore_state != "opening"
        assert registry.control_all_tasks("resume").resumed == 1
        _wait_terminal_snapshot(registry, saved.task_id, saved.session_id)
        assert service.get_history_summary(saved.request_id).completion_status == "finalized"


@pytest.mark.parametrize("ordinal", [-1, 1], ids=["checksum", "missing-plan"])
def test_invalid_started_body_retires_without_a_terminal_or_an_execution(tmp_path, monkeypatch, ordinal):
    run_child(_CHILD, str(tmp_path), "pause", "exit")
    with _desktop(tmp_path) as (service, registry, store):
        task, = store.read()
        prefix = service.get_history_items(task.request_id)
        with closing(sqlite3.connect(store.path)) as conn:
            conn.execute("UPDATE inputs SET body=zeroblob(0) WHERE ordinal=?", (ordinal,))
            conn.commit()
        real = store.commit

        def refuse_clear(before, after, body=None):
            if after[0].queue is None:
                raise RecoveryRefused("disk full")
            real(before, after, body)

        with monkeypatch.context() as patch:
            patch.setattr(store, "commit", refuse_clear)
            with pytest.raises(RecoveryRefused, match="disk full"):
                registry.control_execution(task.task_id, task.session_id, "resume")
        assert store.read()[0].queue.opening
        with pytest.raises(RecoveryRefused, match="invalid"):
            registry.control_execution(task.task_id, task.session_id, "resume")
        assert not service._dispatcher.list()
        assert registry.list_tasks().tasks[0].restore_state == "interrupted"
        assert registry.control_all_tasks("resume").resumed == 0
        assert service.get_history_items(task.request_id) == prefix
        assert service.get_history_summary(task.request_id).completion_status == "incomplete"
        assert len(list((tmp_path / "target").iterdir())) == 1


@pytest.mark.parametrize("prefix", ["", "integrity-"])
def test_corrupt_input_page_leaves_interrupted_setup_that_can_close(tmp_path, prefix):
    [saved], before = json.loads(run_child(_CHILD, str(tmp_path), prefix + "pause", "exit"))
    app = tmp_path / "app"
    path = app / "recovery.db"
    with closing(sqlite3.connect(path)) as conn:
        size, = conn.execute("PRAGMA page_size").fetchone()
        page, = conn.execute("SELECT rootpage FROM sqlite_schema WHERE name='inputs'").fetchone()
    with path.open("r+b") as stream:
        stream.seek((page - 1) * size)
        stream.write(b"\0")
    main = app / "ledger.db"
    with acquire_database_claim(main, exclusive=True) as claim:
        assert saved_work_blocks(main, claim)
    with _desktop(tmp_path) as (service, registry, store):
        with pytest.raises(RecoveryRefused, match="Retry from Setup"):
            registry.open_saved_task(saved["task_id"], saved["session_id"])
        assert not service._dispatcher.list()
        assert store.read()[0].queue is None
    with _desktop(tmp_path) as (service, registry, store):
        row, = registry.list_tasks().tasks
        assert row.restore_state == "interrupted" and row.session_id is None
        assert registry.control_all_tasks("resume").resumed == 0
        assert registry.request_task_close(row.task_id, None).disposition == "closed"
    with acquire_database_claim(main, exclusive=True) as claim:
        assert not saved_work_blocks(main, claim)
    assert json.loads(run_child(_CHILD, str(tmp_path), prefix + "read", "exit")) == [[], before]


@pytest.mark.parametrize("ledger", ("absent", "finished", "changed", "entry"))
def test_no_resumption_without_the_original_unfinished_run(tmp_path, ledger, monkeypatch):
    if ledger == "entry":
        from tests.interfaces.web import _recovery_child
        with _desktop(tmp_path) as (service, registry, store):
            dispatch = service._dispatcher
            run_core = dispatch._run_core

            def pause_at_entry(key, *args, **kwargs):
                assert dispatch.pause(key.session_id).accepted
                return run_core(key, *args, **kwargs)

            with monkeypatch.context() as patch:
                patch.setattr(_recovery_child, "_pause_after_item",
                              lambda *args: mock_patch.object(dispatch, "_run_core", pause_at_entry))
                assert _paused(tmp_path, service, registry).stored.resume_notice
            assert store.read()[0].queue is None
    else:
        run_child(_CHILD, str(tmp_path), "pause", "exit")
        path = tmp_path / "app" / "ledger.db"
        if ledger == "changed":
            replace_ledger_instance(path)
        else:
            with closing(sqlite3.connect(path)) as conn:
                if ledger == "absent":
                    conn.execute("DELETE FROM runs")
                else:
                    conn.execute("UPDATE runs SET ended_at=started_at, filesystem_status='completed', "
                                 "recording_status='ok', finish_payload_hash=zeroblob(32)")
                conn.commit()
    with _desktop(tmp_path) as (service, registry, store):
        task, = registry.list_tasks().tasks
        assert task.restore_state == "interrupted"
        assert registry.control_all_tasks("resume").resumed == 0
        with pytest.raises(TaskUnavailableError):
            registry.control_execution(task.task_id, task.prior_session_id, "resume")
        retry = registry.start_replacement(
            task.task_id, task.prior_session_id, None, None, accept_loss=True,
            command_id="a" * 32, wire_intent=("retry",),
        )
        _wait_terminal_snapshot(registry, retry.task_id, retry.session_id)
        _release_terminal(registry, retry.task_id, retry.session_id)
        assert registry.open_plan_view(retry.task_id)["selection_state"] == "reviewing"
        assert len(list((tmp_path / "target").iterdir())) == (0 if ledger == "entry" else 1)


def test_saved_pause_keeps_the_ledger_first_bound_by_recording(tmp_path, monkeypatch):
    with _desktop(tmp_path) as (service, registry, store):
        commit = service._runtime.commit_plan

        def before_ledger(*args, **kwargs):
            request = commit(*args, **kwargs)
            execution = request.execution_set
            execution.commitment = replace(execution.commitment, ledger_instance_id=None)
            return request

        monkeypatch.setattr(service._runtime, "commit_plan", before_ledger)
        _paused(tmp_path, service, registry)
        task, = store.read()
        assert task.execution.commitment.ledger_instance_id is None
        assert service._runtime._execution_binding(task.request_id) == task.ledger_instance_id
        prefix = service.get_history_items(task.request_id)
        assert len(prefix.items) == 1
    with _desktop(tmp_path) as (service, registry, store):
        registry.open_saved_task(task.task_id, task.session_id)
        assert service._runtime._execution_binding(task.request_id) == task.ledger_instance_id
        assert registry.control_all_tasks("resume").resumed == 1
        _wait_terminal_snapshot(registry, task.task_id, task.session_id)
        assert service.get_history_summary(task.request_id).recording_status == "ok"
        assert service.get_history_items(task.request_id, through_order=prefix.through_order,
                                         removed_item_count=prefix.removed_item_count) == prefix


@pytest.mark.parametrize("transition", ("pause", "resuming", "second", "cancel", "settle"))
@pytest.mark.parametrize("side", ("before", "after", "lost", "refused"))
@pytest.mark.parametrize("integrity", [False, True], ids=["execution", "integrity"])
def test_paused_execution_commit_boundaries(tmp_path, transition, side, integrity):
    prefix = "integrity-" if integrity else ""
    if transition != "pause":
        [saved], original = json.loads(run_child(_CHILD, str(tmp_path), prefix + "pause", "exit"))
    child = Child(_CHILD, str(tmp_path), prefix + transition, side)
    try:
        receipt = json.loads(child.read())
    finally:
        child.kill()
    facts = receipt if side in ("before", "after") else receipt[1]
    first, second = [json.loads(run_child(_CHILD, str(tmp_path), prefix + "inspect", "exit")) for _ in range(2)]
    assert first == second
    [task], after, restored, state = first
    assert after == facts
    if transition != "pause":
        assert task["request_id"] == saved["request_id"] and task["session_id"] == saved["session_id"]
        assert original["files"] == facts["files"]
        if not integrity:
            assert original["target"][0] in facts["target"]
    accepted = side in ("after", "lost")
    completed = transition == "settle" or transition in ("cancel", "resuming") and side == "lost"
    resumable = (transition in ("pause", "second") and accepted
                 or transition in ("cancel", "resuming") and not accepted)
    if integrity:
        assert not facts["target"]
        assert facts["ledger"][0] == (2 if transition == "second" else 3 if completed and transition != "cancel" else 1)
    else:
        assert facts["ledger"][0] == len(facts["target"]) == (
            3 if transition in ("second", "settle") or transition == "resuming" and completed else 1
        )
    if resumable:
        assert task["queue"]["started_at"] and not task["queue"]["resuming"]
        assert state == "paused"
    else:
        assert state is None and restored == ("ready" if completed else "interrupted")
        assert task["queue"] is None or task["queue"]["resuming"]
    if transition == "settle":
        assert (task["queue"] is None) == accepted


def test_holding_a_waiting_resume_preserves_the_original_pause(tmp_path):
    [saved], _ = json.loads(run_child(_CHILD, str(tmp_path), "pause", "exit"))
    child = Child(_CHILD, str(tmp_path), "pending", "kill")
    try:
        [held], facts = json.loads(child.read())
        assert held == saved
    finally:
        child.kill()
    for _ in range(2):
        tasks, after, _, state = json.loads(run_child(_CHILD, str(tmp_path), "inspect", "exit"))
        assert tasks == [saved] and after == facts and state == "paused"


@pytest.mark.parametrize("unsaved", [False, True])
def test_exit_during_pending_resume_does_not_mark_the_pause_used(tmp_path, monkeypatch, unsaved):
    with _desktop(tmp_path) as (service, registry, store):
        if unsaved:
            def refuse(*_):
                raise RecoveryRefused("disk full")

            monkeypatch.setattr(service._recovery, "pause", refuse)
        _paused(tmp_path, service, registry)
        saved, = store.read()
        prefix = service.get_history_items(saved.request_id)
        with _queue_blocked(service) as waiting:
            assert registry.control_all_tasks("resume").resumed == 1
            assert waiting.wait(5)
            assert service.prepare_desktop_exit() == DesktopExit(
                active=1, paused=int(not unsaved), unsaved=int(unsaved),
            )
            assert service.desktop_stopping_count() == 0
            assert not registry.control_execution(saved.task_id, saved.session_id, "resume").accepted
            assert registry.control_all_tasks("resume").resumed == 0
            registry.begin_close()
            assert service.close().complete
    with _desktop(tmp_path) as (service, registry, store):
        assert store.read() == (saved,)
        assert service.get_history_summary(saved.request_id).completion_status == "incomplete"
        assert service.get_history_items(saved.request_id) == prefix
        if unsaved:
            assert registry.list_tasks().tasks[0].restore_state == "interrupted"
            assert not service._dispatcher.list()
        else:
            assert service.get_session(saved.session_id).state == "paused"
            assert service.prepare_desktop_exit() == DesktopExit(paused=1)
        assert len(list((tmp_path / "target").iterdir())) == 1


@pytest.mark.parametrize("action", ["execution", "integrity", "all"])
def test_resume_opening_a_saved_input_cannot_release_work_after_stay(tmp_path, monkeypatch, action):
    source, target = tmp_path / "source", tmp_path / "target"
    source.mkdir()
    target.mkdir()
    with _desktop(tmp_path) as (service, registry, store):
        execution, _ = _pause_execution(service, registry, source, target)
        check, _ = _pause_integrity(service, registry, source)
        saved = store.read()
    with _desktop(tmp_path) as (service, registry, store):
        entered, release = Event(), Event()
        open_input = registry._open_input

        def delayed(task, **options):
            if action == "all" and task.session_id == check.session_id:
                # The first input has already opened and released its lock.
                assert not registry._tasks[execution.task_id].unopened
                entered.set()
                assert release.wait(10)
            open_input(task, **options)
            if action != "all":
                entered.set()
                assert release.wait(10)

        def resume():
            if action == "all":
                return registry.control_all_tasks("resume").resumed
            if action == "integrity":
                return registry.control_integrity(check.task_id, check.session_id, "resume").accepted
            return registry.control_execution(execution.task_id, execution.session_id, "resume").accepted

        with monkeypatch.context() as patch, ThreadPoolExecutor(1) as pool:
            patch.setattr(registry, "_open_input", delayed)
            request = pool.submit(resume)
            try:
                assert entered.wait(10)
                assert service.prepare_desktop_exit() == DesktopExit(paused=2)
                service.stay_open()
            finally:
                release.set()
            assert not request.result(10)
        assert store.read() == saved
        assert all(service.get_session(item.session_id).state == "paused" for item in saved)
        assert registry.control_all_tasks("resume").resumed == 2
        for item in saved:
            _wait_terminal_snapshot(registry, item.task_id, item.session_id)


def test_stay_keeps_a_held_scan_and_reopens_admission(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    with _desktop(tmp_path) as (service, registry, store):
        def scan(task_id, command_id):
            return registry.start_setup_inventory(
                task_id, LocationCandidate.literal(str(source)),
                command_id=command_id, wire_intent=("scan",),
            )

        first = registry.create_task_shell("1" * 32)
        second = registry.create_task_shell("2" * 32)
        with _queue_blocked(service) as waiting:
            earlier = scan(first.task_id, "3" * 32)
            assert waiting.wait(5)
            assert service.prepare_desktop_exit() == DesktopExit(active=1, stopping=1)
            with pytest.raises(TaskAdmissionBusyError):
                scan(second.task_id, "4" * 32)
            assert [task.task_id for task in store.read()] == [first.task_id]
            service.stay_open()
        assert service.get_session(earlier.session_id).state == "paused"
        later = scan(second.task_id, "5" * 32)
        assert registry.control_all_tasks("resume").resumed == 1
        for session in (earlier, later):
            snapshot = _wait_terminal_snapshot(registry, session.task_id, session.session_id)
            assert snapshot["session_state"] == "completed"


@pytest.mark.parametrize("version", [1, 2, 3])
def test_cold_sync_reuses_only_a_verified_packed_plan(tmp_path, monkeypatch, version):
    from namisync.workflows import queued
    from tests.interfaces.web._recovery_child import _pause_after_item

    [saved], _ = json.loads(run_child(_CHILD, str(tmp_path), "pause", "exit"))
    if version < 3:
        # Recreate the original frame layout and its admission checksum.
        with closing(DesktopRecovery(tmp_path / "app" / "recovery.db")) as store:
            task, = store.read()
            marked = replace(task, queue=replace(task.queue, opening=True))
            store.commit((task,), (marked,))
            marker, *blocks = store.load(marked)
            assert marker == b"NamiSync/queue/3"
            boundary = blocks.index(b"")
            header, settled, count, results = queued._unpack(blocks[boundary + 1:])
            [(key, outcome, reason, publication)] = json.loads(settled)
            stat, digest, observed, identity = publication
            kind, size, mtime, file, nlink, attributes, created = stat
            subject = dict(kind=kind, size=size, mtime_ns=mtime, nlink=nlink,
                           metadata=dict(attributes=attributes, created_ns=created),
                           file_identity=None if file is None else dict(volume_serial=file[0], file_index=file[1]))
            recorded = None if identity is None else dict(zip(
                ("row_id", "location_id", "scope_token", "rel_path_key"), identity, strict=True))
            published = dict(subject=subject, digest=digest, observed=observed, identity=recorded)
            [item] = json.loads(results)
            progress = [header, queued.canonical_json_bytes([key, outcome, reason, published]),
                        count, queued.canonical_json_bytes(item)]
            if version == 1:
                frames = [b"NamiSync/queue/1", *queued._unpack(blocks[:boundary]), *progress]
            else:
                frames = [b"NamiSync/queue/2", *blocks[:boundary + 1], *queued._pack(iter(progress))]
            store.commit((marked,), ())
            store.commit((), (task,), frames)

    with _desktop(tmp_path) as (service, registry, store):
        if version >= 2:
            monkeypatch.setattr(queued, "_plan", lambda *_: pytest.fail("re-encoded a restored plan"))
        registry.open_saved_task(saved["task_id"], saved["session_id"])
        with _pause_after_item(service, "verify"):
            assert registry.control_all_tasks("resume").resumed == 1
            paused = _await_pause(service, saved["session_id"])
        assert not paused.stored.resume_notice
        assert not store.read()[0].queue.resuming
    [ended], facts = json.loads(run_child(_CHILD, str(tmp_path), "finish", "exit"))
    assert ended["last_run"] == saved["request_id"]
    assert facts["ledger"][0] == len(facts["target"]) == 3


@pytest.mark.parametrize("phase", ["execute", "verify", "exit"])
def test_death_during_resumed_sync_requires_retry_unless_exit_saved_a_pause(tmp_path, phase):
    [saved], original = json.loads(run_child(_CHILD, str(tmp_path), "pause", "exit"))
    child = Child(_CHILD, str(tmp_path), "interrupt", phase)
    try:
        facts = json.loads(child.read())
        identities = {name: (tmp_path / "target" / name).stat().st_ino for name in facts["target"]}
    finally:
        child.kill()
    assert facts["files"] == original["files"]
    assert facts["ledger"][0] == len(identities) == (3 if phase == "verify" else 2)
    assert facts["history"][0] == 1
    for _ in range(2):
        [task], after, restored, state = json.loads(run_child(_CHILD, str(tmp_path), "inspect", "exit"))
        assert after == facts
        assert task["request_id"] == saved["request_id"] and task["session_id"] == saved["session_id"]
        if phase == "exit":
            assert state == "paused"
        else:
            assert state is None and restored == "interrupted"

    if phase == "exit":
        [ended], final = json.loads(run_child(_CHILD, str(tmp_path), "finish", "exit"))
        assert ended["last_run"] == saved["request_id"]
        assert final["ledger"][0] == len(final["target"]) == 3 and final["history"][0] == 1
        assert json.loads(run_child(_CHILD, str(tmp_path), "read", "exit")) == [[ended], final]
    else:
        with _desktop(tmp_path) as (service, registry, store):
            row, = registry.list_tasks().tasks
            assert row.session_id is None and row.prior_session_id == saved["session_id"]
            assert registry.control_all_tasks("resume").resumed == 0
            with pytest.raises(TaskUnavailableError):
                registry.control_execution(row.task_id, row.prior_session_id, "resume")
            retry = registry.start_replacement(
                row.task_id, row.prior_session_id, None, None, accept_loss=True,
                command_id="a" * 32, wire_intent=("retry",),
            )
            _wait_terminal_snapshot(registry, retry.task_id, retry.session_id)
            _release_terminal(registry, retry.task_id, retry.session_id)
            assert registry.open_plan_view(retry.task_id)["selection_state"] == "reviewing"
            assert service.get_history_summary(saved["request_id"]).completion_status == "incomplete"
        [prior, ended], final = json.loads(run_child(_CHILD, str(tmp_path), "read", "retry"))
        assert prior["request_id"] == saved["request_id"]
        assert ended["predecessor_id"] == prior["task_id"] and ended["predecessor_run"] is None
        assert final == facts
    for name in final["target"]:
        path = tmp_path / "target" / name
        assert path.read_text() == original["files"][name]
    for name, inode in identities.items():
        assert (tmp_path / "target" / name).stat().st_ino == inode


def test_execution_and_linked_verify_survive_two_pauses_in_one_run(tmp_path, monkeypatch):
    from namisync.workflows.models import ExecutionCheckpoint

    for action, count in (("pause", 1), ("verify", 3)):
        child = Child(_CHILD, str(tmp_path), action, "kill")
        try:
            [saved], facts = json.loads(child.read())
        finally:
            child.kill()
        if action == "pause":
            first = saved
        assert saved == first
        assert saved["queue"]["started_at"] and not saved["queue"]["resuming"]
        assert facts["ledger"][0] == len(facts["target"]) == count
        for _ in range(2):
            tasks, after, _, state = json.loads(run_child(_CHILD, str(tmp_path), "inspect", "exit"))
            assert tasks == [saved] and after == facts and state == "paused"
        with _desktop(tmp_path) as (service, registry, store):
            with monkeypatch.context() as patch:
                patch.setattr(ExecutionCheckpoint, "materialize", lambda _: pytest.fail("opened for display"))
                registry.open_saved_task(saved["task_id"], saved["session_id"])
            snapshot = registry.read_task_snapshot(saved["task_id"], saved["session_id"], after_revision=None)
            assert snapshot["phase"] == ("execute" if action == "pause" else "verify")
            assert snapshot["presentation"]["items_done"] == 1
            assert snapshot["presentation"]["items_total"] == 3
            if action == "pause":
                first_copy, = facts["target"]
            else:
                # The first published file has been read back.
                sizes = {name: len(text.encode()) for name, text in facts["files"].items()}
                assert snapshot["presentation"]["value"] == pytest.approx(
                    100 * sizes[first_copy] / sum(sizes.values()), abs=0.0001,
                )
            assert snapshot["gap_first_missed_seq"] is None
            assert snapshot["session_progress"] == "continuation" and snapshot["can_resume"]
    [ended], facts = json.loads(run_child(_CHILD, str(tmp_path), "finish", "exit"))
    assert ended["queue"] is None and ended["last_run"] == first["request_id"]
    assert facts["ledger"][0] == 3 and facts["history"][0] == 1
    for name, content in facts["files"].items():
        assert (tmp_path / "target" / name).read_text() == content


@pytest.mark.parametrize("lost_store", [False, True])
def test_broken_audit_can_drop_both_claims_during_failed_shutdown_but_only_death_reopens(tmp_path, lost_store):
    app = tmp_path / "app"
    child = Child(_CHILD, str(tmp_path), "broken", "after")
    try:
        prior = child.read()
        with (acquire_database_claim(app / "ledger.db", exclusive=True),
              acquire_database_claim(app / "history.db", exclusive=True)):
            with pytest.raises(DatabaseInUse), closing(DesktopRecovery(app / "recovery.db")):
                pytest.fail("second desktop admitted")
    finally:
        child.kill()
    if lost_store:
        # Reacquire and close the app path lease after Windows retires the killed owner's handles.
        run_child(_CHILD, str(tmp_path), "read", "after")
        (app / "recovery.db").rename(app / "recovery.lost")
    first, second = [json.loads(run_child(_CHILD, str(tmp_path), "read", "after")) for _ in range(2)]
    assert first == second
    saved, facts = first
    assert facts["history"][0] == 1
    with NamiSyncService(app / "ledger.db", app / "history.db") as service:
        registry = TaskRegistry(service)
        _open_saved_tasks(service, registry, app / "recovery.db")
        before, = service.list_history()
        assert before.completion_status == "incomplete"
        if lost_store:
            assert not saved and not registry.list_tasks().tasks and not service._dispatcher.list()
            return
        assert saved[0]["session_id"] == prior and saved[0]["unresolved"]
        task, = registry.list_tasks().tasks
        assert task.restore_state == "interrupted"
        with pytest.raises(TaskUnavailableError):
            registry.control_integrity(task.task_id, prior, "resume")
        assert registry.control_all_tasks("resume").resumed == 0
        assert registry.control_all_tasks("cancel").canceling == 0
        assert registry.request_task_close(task.task_id, None).disposition == "closed"
        assert not service._dispatcher.list()
        assert service.list_history() == (before,)
        assert service.close().complete


def test_live_cli_writer_without_saved_rail_remains_unfinished_then_reports_its_own_terminal(tmp_path):
    (tmp_path / "source").mkdir()
    child = Child("from tests.interfaces.web._recovery_child import live_cli; live_cli()", str(tmp_path))
    try:
        assert child.read() == "writing"
        with NamiSyncService(tmp_path / "ledger.db", tmp_path / "history.db") as service:
            registry = TaskRegistry(service)
            _open_saved_tasks(service, registry, tmp_path / "recovery.db")
            before, = service.list_history()
            assert before.completion_status == "incomplete" and before.history_holds == "unfinished"
            assert not registry.list_tasks().tasks and not service._dispatcher.list()
            child.process.stdin.write("finish\n")
            child.process.stdin.flush()
            assert child.read() == "0"
            after, = service.list_history()
            assert after.run_token == before.run_token and after.completion_status == "finalized"
            assert not registry.list_tasks().tasks
    finally:
        child.kill()


@pytest.mark.parametrize("side", ("before", "after"))
@pytest.mark.parametrize("transition", (
    "admit", "replace", "cleanup", "close", "execute", "refresh", "check", "release",
))
def test_desktop_commit_survives_process_death(tmp_path, transition, side):
    child = Child(_CHILD, str(tmp_path), transition, side)
    try:
        before, facts = json.loads(child.read())
    finally:
        child.kill()

    opened = [json.loads(run_child(_CHILD, str(tmp_path), "read", side)) for _ in range(2)]
    assert opened[0] == opened[1]
    tasks, after = opened[0]
    assert facts == after
    assert facts["target"] == [] and facts["files"] == {"one.txt": "review me"}
    assert facts["ledger"][0] == 0
    assert facts["history"][0] == (1 if transition in ("check", "refresh", "release") else 0)
    if side == "before" and transition != "cleanup":
        assert tasks == before
    elif transition == "close":
        assert not tasks
    elif transition == "admit":
        assert len(tasks) == 1 and tasks[0]["kind"] == "sync-plan" and not tasks[0]["unresolved"]
    elif transition in ("replace", "cleanup"):
        assert tasks[-1]["predecessor_id"] == before[0]["task_id"]
        assert tasks[-1]["family_id"] == before[0]["task_id"]
        assert tasks[-1]["predecessor_session"] == before[0]["session_id"]
        assert tasks[-1]["task_id"] != before[0]["task_id"]
        if transition == "replace" or side == "before":
            assert len(tasks) == 2 and tasks[0] == {**before[0], "close_only": True}
        else:
            assert len(tasks) == 1
    elif transition == "release":
        assert tasks == [{**before[0], "unresolved": False, "last_run": before[0]["request_id"]}]
    else:
        assert len(tasks) == 1 and tasks[0]["task_id"] == before[0]["task_id"]
        assert tasks[0]["unresolved"] and tasks[0]["session_id"] != before[0]["session_id"]
        assert tasks[0]["folders"] == before[0]["folders"]
        assert tasks[0]["options"] == before[0]["options"]
        if transition == "execute":
            assert tasks[0]["request_id"] != before[0]["request_id"]
            decision = tasks[0]["execution"]
            assert decision["plan_request_id"] == before[0]["request_id"]
            assert decision["revision"] == 2
            assert decision["commitment"]["ledger_instance_id"] == tasks[0]["ledger_instance_id"]


@pytest.mark.parametrize("transition,side", [
    *((transition, side) for transition in ("hold", "withdraw", "resume", "start", "open", "clear")
      for side in ("before", "after")),
    *((transition, side) for transition in ("waiting", "held", "released") for side in ("exit", "kill")),
])
def test_saved_queue_survives_two_cold_launches_at_each_boundary(tmp_path, transition, side):
    if transition in ("open", "clear"):
        run_child(_CHILD, str(tmp_path), "held", "exit")
    if side == "exit":
        before, = json.loads(run_child(_CHILD, str(tmp_path), transition, side))
    else:
        child = Child(_CHILD, str(tmp_path), transition, side)
        try:
            before, = json.loads(child.read())
        finally:
            child.kill()
    first, second = [json.loads(run_child(_CHILD, str(tmp_path), "read", side)) for _ in range(2)]
    assert first == second
    [task], facts = first
    assert facts["ledger"][0] == 0 and facts["target"] == []
    queue = before["queue"]
    if transition in ("withdraw", "start") and side == "after":
        queue = None
    elif transition in ("hold", "resume", "start"):
        queue["held"] = (transition == "hold") == (side == "after") and transition != "start"
    elif transition in ("open", "clear"):
        queue["opening"] = (transition == "open") == (side == "after")
    assert task == {**before, "queue": queue}


def test_first_new_admission_preserves_cold_order_and_omits_drafts(tmp_path):
    child = Child(_CHILD, str(tmp_path), "replace", "after")
    try:
        child.read()
    finally:
        child.kill()

    def launch(action):
        return json.loads(run_child(_CHILD, str(tmp_path), action, "after"))

    cold, facts = launch("read")
    assert len(cold) == 2 and cold[1]["predecessor_id"] == cold[0]["task_id"]
    saved, after = launch("append")
    assert after == facts
    assert len(saved) == 3 and saved[:2] == cold
    assert launch("read") == launch("read") == [saved, facts]
