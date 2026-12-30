"""Run a ten-file Sync on a disposable root, holding History after result nine."""
from dataclasses import replace
import json
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
from threading import Event, Timer
from time import monotonic, monotonic_ns, sleep
from unittest.mock import patch

source = Path(sys.argv[1]).resolve()
sys.path[:0] = [str(source), str(source/"tests"), str(source/"tests/interfaces/web")]
from namisync.core.session import ResultItem
from namisync.dispatcher.event_bus import EventHub
from namisync.interfaces.web import host
from tests.interfaces.web._drain_fixtures import (
    _recovery_desktop, _start, _wait_terminal_snapshot, _release_terminal, SETUP_OPTIONS,
)
from tests.interfaces.web._recovery_child import _await_pause

assert __debug__ and Path(host.__file__).is_relative_to(source)

def trial(root, mode, delay):
    src, dst = root/"source", root/"target"
    src.mkdir()
    dst.mkdir()
    for i in range(10):
        (src/f"{i}.raw").write_bytes(bytes([i+7])*4096)
    data = dict(mode=mode, delay=delay)
    ready = Event()
    emit = EventHub.emit
    seen, verified = [], []
    def intercept(hub, body, **kw):
        result = emit(hub, body, **kw)
        if isinstance(body, ResultItem) and body.phase == "verify":
            verified.append(body.item_id)
        if isinstance(body, ResultItem) and body.phase == "execute":
            seen.append(body)
            if len(seen) == 9:
                ready.set()
                until = monotonic()+20
                while service._dispatcher.get(result.session_id).state != "pausing":
                    assert monotonic() < until
                    sleep(.001)
        return result
    lock = None
    timer = None
    try:
        with _recovery_desktop(root) as (service, registry, store):
            plan = _start(registry, source=str(src), target=str(dst),
                          options=replace(SETUP_OPTIONS, verify_after_execute=True))
            _wait_terminal_snapshot(registry, plan.task_id, plan.session_id)
            _release_terminal(registry, plan.task_id, plan.session_id)
            with patch.object(EventHub, "emit", intercept):
                run = registry.start_execution(plan.task_id, request_id=plan.request_id, expected_revision=0,
                    destructive_acknowledged=False, command_id="8"*32, wire_intent=("execute",))
                assert ready.wait(30)
                dispatcher = service._dispatcher
                pump = dispatcher._hubs[run.session_id]._audit
                save, flush = dispatcher._save_pause, pump.flush
                def mark(name, fn):
                    def call(*args, **kwargs):
                        value = fn(*args, **kwargs)
                        data[name] = monotonic_ns()-t0
                        return value
                    return call
                controller = host._DesktopCloseController(None, service, None, window_title="test", accept_close=lambda:None)
                controller._mark_loaded()
                if delay:
                    lock = sqlite3.connect(root/"app/history.db", check_same_thread=False)
                    lock.execute("BEGIN IMMEDIATE")
                    timer = Timer(delay, lock.rollback)
                with patch.object(dispatcher, "_save_pause", mark("save_ns",save)), patch.object(pump,"flush",mark("flush_ns",flush)):
                    t0 = monotonic_ns()
                    if timer:
                        timer.start()
                    if mode == "end":
                        controller._end_session()
                    elif mode == "pause":
                        assert service.pause(run.session_id).accepted
                    else:
                        assert service.prepare_desktop_exit().paused == 1
                    data["return_ns"] = monotonic_ns()-t0
                    paused = _await_pause(service, run.session_id)
                    assert paused.stored.resume_notice is None
                task, = store.read()
                data["gap"] = task.queue.audit_gap
                original = paused.checkpoint.materialize()
                items = tuple(dispatcher._item_events[run.session_id])
                assert len(items) == len(seen) == 9
                files = {p.name:p.stat().st_ino for p in dst.glob("*.raw")}
                assert len(files) == 9
        data["disposed_ns"] = monotonic_ns()-t0
    finally:
        if timer:
            timer.cancel()
            timer.join()
        if lock:
            lock.close()
    with _recovery_desktop(root) as (service, registry, store):
        saved, = store.read()
        assert saved.queue.held and saved.queue.audit_gap == data["gap"]
        registry.open_saved_task(run.task_id, run.session_id)
        dispatcher = service._dispatcher
        assert dispatcher.get(run.session_id).checkpoint.materialize() == original
        assert tuple(dispatcher._item_events[run.session_id]) == items
        with patch.object(EventHub, "emit", intercept):
            assert registry.control_all_tasks("resume").resumed == 1
            finished = _wait_terminal_snapshot(registry, run.task_id, run.session_id)
        assert finished["session_state"] == "completed", finished["terminal_result"]
        assert [item.item_id for item in seen] == [op.op_id for op in original.execution_set.plan.operations]
        assert len(seen) == len(set(verified)) == len(verified) == 10
        assert all((dst/name).stat().st_ino == inode for name,inode in files.items())
        assert all((dst/p.name).read_bytes() == p.read_bytes() for p in src.glob("*.raw"))
        summary = service.get_history_summary(run.request_id)
        assert not (summary.duplicate_item_count or summary.rejected_event_count)
        data.update(exact=True, copies=len(seen), verified=len(verified), history=summary.item_count)
    return data

for case in sys.argv[2:]:
    mode, delay = case.split("/")
    with TemporaryDirectory(dir=Path(__file__).resolve().parent) as temp:
        print(json.dumps(trial(Path(temp),mode,float(delay))), flush=True)
