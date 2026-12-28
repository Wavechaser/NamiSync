"""Desktop composition stopped at a real SQLite commit, or started cold with no work."""

from contextlib import closing, contextmanager
from dataclasses import asdict, replace
from hashlib import sha256
import io
import json
from pathlib import Path
import sqlite3
import sys
from threading import Event
from time import monotonic, sleep

from namisync.core.session import Canceled, ResultItem
from namisync.dispatcher.event_bus import EventHub
from namisync.db.claims import DatabaseInUse
from namisync.db.history import HistoryObserver
from namisync.interfaces.service import NamiSyncService
from namisync.interfaces.web.drain import TaskRegistry
from namisync.interfaces.web.paths import AppPaths
from namisync.workflows import LocationCandidate

from tests.interfaces.web._drain_fixtures import SETUP_OPTIONS, _release_terminal, _start, _wait_terminal_snapshot


def _pause_execution(service, registry, source, target, *, plan_id="4" * 32, command_id="8" * 32):
    (source / "two.txt").write_text("two")
    (source / "three.txt").write_text("three")
    old = _start(registry, plan_id, source=str(source), target=str(target),
                 options=replace(SETUP_OPTIONS, verify_after_execute=True))
    _wait_terminal_snapshot(registry, old.task_id, old.session_id)
    _release_terminal(registry, old.task_id, old.session_id)
    with _pause_after_item(service, "execute"):
        run = registry.start_execution(
            old.task_id, request_id=old.request_id, expected_revision=0,
            destructive_acknowledged=False, command_id=command_id, wire_intent=("execute",),
        )
        return run, _await_pause(service, run.session_id)


def _pause_integrity(service, registry, source, mode="baseline"):
    (source / "two.txt").write_text("two")
    (source / "three.txt").write_text("three")
    shell = registry.create_task_shell("5" * 32)
    scan = registry.start_setup_inventory(
        shell.task_id, LocationCandidate.literal(str(source)),
        command_id="6" * 32, wire_intent=("scan",),
    )
    _wait_terminal_snapshot(registry, scan.task_id, scan.session_id)
    _release_terminal(registry, scan.task_id, scan.session_id)
    view = registry.open_inventory_view(scan.task_id)
    with _pause_after_item(service, mode):
        run = registry.start_inventory_integrity(
            scan.task_id, scan.request_id, expected_revision=view["view_revision"],
            mode=mode, accept_current_evidence=mode == "rebaseline",
            command_id="a" * 32, wire_intent=("check",),
        )
        return run, _await_pause(service, run.session_id)


@contextmanager
def _pause_after_item(service, phase):
    emit = EventHub.emit

    def pause(hub, body, **kwargs):
        envelope = emit(hub, body, **kwargs)
        # A worker can retain this bound method after a failed wait.
        if EventHub.emit is pause and isinstance(body, ResultItem) and body.phase == phase:
            EventHub.emit = emit
            assert service.pause(envelope.session_id).accepted
        return envelope

    EventHub.emit = pause
    try:
        yield
    finally:
        EventHub.emit = emit


def _await_pause(service, key):
    deadline = monotonic() + 10
    while monotonic() < deadline:
        record = service._dispatcher.get(key)
        assert record.result is None, record.result
        if record.state == "paused":
            # A refused start publishes PAUSED after updating the record.
            # Wait for its History flush before hashing both databases.
            with service._dispatcher._publication_lock_for(key):
                return service._dispatcher.get(key)
        sleep(0.01)
    raise AssertionError("expected pause")


def _interrupt_resumed_copy(service, registry, run, phase, snapshot):
    """Stop in the worker after publication, or at the resulting exit decision."""
    emit = EventHub.emit
    published = Event()

    def block(hub, body, **kwargs):
        envelope = emit(hub, body, **kwargs)
        if isinstance(body, ResultItem) and body.phase == ("verify" if phase == "verify" else "execute"):
            EventHub.emit = emit
            # Keep the timed audit flush from racing the pre-kill snapshot.
            assert hub._audit.flush(hub._audit_timeout) == "ok"
            published.set()
            deadline = monotonic() + 15
            while service._dispatcher.get(run.session_id).state != "pausing":
                assert monotonic() < deadline
                sleep(0.01)
        return envelope

    EventHub.emit = block
    assert registry.control_execution(run.task_id, run.session_id, "resume").accepted
    assert published.wait(10)
    if phase == "exit":
        decision = service.prepare_desktop_exit()
        assert decision.active == decision.paused == 1 and not decision.unsaved
    print(json.dumps(snapshot()), flush=True)
    sys.stdin.read()


def _cut(store, transition, side, snapshot):
    original = store.commit
    reached = Event()

    def commit(before, after, body=None):
        prior = before[0].queue if before else None
        queue = after[0].queue
        if queue is not None and queue.started_at and (prior is None or prior.resuming and not queue.resuming):
            change = "pause" if prior is None else "second"
        elif prior and prior.started_at and queue and queue.resuming and not prior.resuming:
            change = transition if transition in ("resuming", "cancel") else "use"
        elif prior and prior.resuming and queue is None:
            change = "settle"
        else:
            change = None
        if change == transition:
            store._commit = stop
        original(before, after, body)

    def stop(conn):
        reached.set()
        del store._commit
        if side in ("after", "lost"):
            conn.commit()
        if side in ("lost", "refused"):
            raise OSError("simulated commit error")
        print(json.dumps(snapshot()), flush=True)
        sys.stdin.read()

    store.commit = commit
    return reached


def _fail(message):
    raise AssertionError(message)


def _snapshot(paths, source, target, integrity=False):
    def database(path, table):
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as conn:
            count = conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
            return [count, sha256("\n".join(conn.iterdump()).encode()).hexdigest()]

    return {
        "ledger": database(paths.ledger, "inventory WHERE content_digest IS NOT NULL" if integrity else "operations"),
        "history": database(paths.history, "history_runs"),
        "files": {p.name: p.read_text() for p in source.iterdir()},
        "target": sorted(p.name for p in target.iterdir()),
    }


def live_cli():
    from namisync.interfaces.cli import main

    root = Path(sys.argv[1])
    finalize = HistoryObserver.finalize

    def wait_for_desktop(observer, result):
        observer.flush()
        print("writing", flush=True)
        sys.stdin.readline()
        return finalize(observer, result)

    HistoryObserver.finalize = wait_for_desktop
    code = main([
        "inventory", str(root / "source"), "--database", str(root / "ledger.db"),
        "--history-database", str(root / "history.db"), "--json",
    ], stdin=io.StringIO(), stdout=io.StringIO(), stderr=io.StringIO())
    print(code, flush=True)


def _broken_audit(service, registry, source):
    from namisync.workflows import runtime

    scanning, stopped = Event(), Event()
    write = HistoryObserver.on_event

    def break_after_prefix(observer, envelope):
        write(observer, envelope)
        observer.flush()
        raise OSError("broken History writer")

    def hold_scan(*args, **kwargs):
        scanning.set()
        stopped.wait(30)
        raise AssertionError("expected process death")

    HistoryObserver.on_event = break_after_prefix
    # Stop at workflow entry, before the scanner takes a separate ledger claim.
    runtime._InventoryInvocation.run = hold_scan
    shell = registry.create_task_shell("5" * 32)
    session = registry.start_setup_inventory(
        shell.task_id, LocationCandidate.literal(str(source)),
        command_id="6" * 32, wire_intent=("scan",),
    )
    assert scanning.wait(5)
    assert service._dispatcher._hubs[session.session_id]._audit._closed.wait(5)
    assert not service.close(timeout=0.05).complete
    print(session.session_id, flush=True)
    sys.stdin.read()


def run():
    folder, scenario, side = sys.argv[1:]
    integrity = scenario.startswith("integrity-")
    scenario = scenario.removeprefix("integrity-")
    root = Path(folder)
    paths = AppPaths.from_root(root / "app")
    source, target = root / "source", root / "target"
    reopen = scenario in ("read", "append", "open", "clear", "verify", "finish", "inspect",
                          "resuming", "cancel", "settle", "second", "pending", "interrupt")
    if not reopen:
        source.mkdir()
        target.mkdir()
        (source / "one.txt").write_text("review me")
    with closing(paths.acquire_lease()) as lease, NamiSyncService(paths.ledger, paths.history) as service:
        registry = TaskRegistry(service)
        deadline = monotonic() + 5
        while True:
            try:
                publish = service.prepare_recovery(paths.recovery, _fail, registry.bind_recovery_order)
                break
            except DatabaseInUse:
                if monotonic() > deadline:
                    raise
                sleep(0.02)
        if not reopen:
            service.initialize_database_contracts()
        publish()
        lease.bind_databases()
        assert service.adopt_database_contracts().state == "ready"
        registry.save_release = service.save_task_release
        registry.restore_tasks()
        store = service._recovery.store
        if scenario == "interrupt":
            run, = store.read()
            return _interrupt_resumed_copy(service, registry, run, side, lambda: _snapshot(paths, source, target))
        if scenario == "broken":
            _broken_audit(service, registry, source)
            raise AssertionError("expected process death")

        def rail():
            tasks = [asdict(task) for task in store.read()]
            for task in tasks:
                if task["queue"] is not None:
                    task["queue"]["created_at"] = task["queue"]["created_at"].isoformat()
                    if task["queue"]["started_at"] is not None:
                        task["queue"]["started_at"] = task["queue"]["started_at"].isoformat()
                if task["execution"] is not None:
                    commitment = task["execution"]["commitment"]
                    commitment["selection_digest"] = commitment["selection_digest"].hex()
                    commitment["committed_at"] = commitment["committed_at"].isoformat()
            return tasks

        if scenario in ("pause", "verify", "finish", "inspect", "resuming", "cancel", "settle", "second", "pending"):
            fault = side in ("before", "after", "refused", "lost")
            if fault:
                reached = _cut(store, scenario, side, lambda: _snapshot(paths, source, target, integrity))
            record = None
            if scenario == "pause":
                run, record = (_pause_integrity(service, registry, source) if integrity
                               else _pause_execution(service, registry, source, target))
            else:
                run, = store.read()
            if scenario == "inspect":
                row, = registry.list_tasks().tasks
                state = service._dispatcher.get(row.session_id).state if row.session_id else None
                print(json.dumps([rail(), _snapshot(paths, source, target, integrity), row.restore_state, state]))
                return
            if scenario == "pending":
                entered = Event()

                class Busy:
                    def acquire(self, resources, canceled, on_external_wait=None):
                        entered.set()
                        while not canceled():
                            sleep(0.01)
                        raise Canceled()

                service._dispatcher._lock_provider = Busy()
                assert registry.control_all_tasks("resume").resumed == 1
                assert entered.wait(5)
                assert registry.control_all_tasks("pause").paused == 1
            if scenario in ("verify", "second"):
                with _pause_after_item(service, "baseline" if integrity else "verify"):
                    control = registry.control_integrity if integrity else registry.control_execution
                    assert control(run.task_id, run.session_id, "resume").accepted
                    record = _await_pause(service, run.session_id)
            if scenario in ("finish", "settle", "resuming"):
                assert registry.control_all_tasks("resume").resumed == 1
            if scenario == "cancel":
                assert registry.control_all_tasks("cancel").canceling == (side != "refused")
            if scenario in ("finish", "settle", "resuming", "cancel") and not (
                side == "refused" and scenario != "settle"
            ):
                _wait_terminal_snapshot(registry, run.task_id, run.session_id)
                record = service._dispatcher.get(run.session_id)
                assert record.result.status == ("canceled" if scenario == "cancel" else "completed"), record.result
                assert record.result.audit == "ok", record.result
                assert len(record.result.items) == (1 if scenario == "cancel" else 3 if integrity else 6)
                if scenario == "finish":
                    _release_terminal(registry, run.task_id, run.session_id)
            else:
                if record is None:
                    record = _await_pause(service, run.session_id)
                assert bool(record.stored.resume_notice) == (side == "refused" and scenario != "cancel")
            assert not fault or reached.is_set()
            print(json.dumps([rail(), _snapshot(paths, source, target, integrity)]), flush=True)
            if side == "kill" or fault:
                sys.stdin.read()
            return

        if scenario in ("read", "append"):
            assert registry.recovery_order() == tuple(task.task_id for task in store.read())
            listed = registry.list_tasks().tasks
            assert tuple(row.task_id for row in listed) == registry.recovery_order()
            runs = service.list_history()
            for task, row in zip(store.read(), listed, strict=True):
                if task.queue:
                    assert row.session_id == task.session_id and row.request_id == task.request_id
                    record = service._dispatcher.get(row.session_id)
                    assert record.state == "paused" and record.started_at is None
                    assert not service._runtime._plans
                    continue
                terminal = any(run.run_token == task.request_id and run.completion_status == "finalized"
                               for run in runs)
                assert row.restore_state == (
                    "close-only" if task.close_only else "interrupted" if task.unresolved and not terminal else "ready"
                )
                assert row.session_id is row.request_id is row.session_state is row.plan_request_id is None
                assert row.execution_session_id is None
                assert row.prior_session_id == task.session_id and not row.session_released
                assert row.task_kind == ("inventory" if task.options is None else "sync-plan")
                setup = registry.read_task_setup(row.task_id)
                assert setup.can_edit == (row.restore_state in ("ready", "interrupted"))
                assert service._runtime.recovery_options(setup.options) == task.options
                assert (None if row.predecessor is None else row.predecessor.task_id) == task.predecessor_id
                if row.predecessor is not None:
                    assert row.predecessor.run_token == task.predecessor_run
                    if side == "retry":
                        assert row.predecessor.kept == "audit-degraded"
                    else:
                        assert row.predecessor.kept == ("close-failed" if row.predecessor.task_id in registry.recovery_order() else None)
            assert len(service._dispatcher.list()) == sum(task.queue is not None for task in store.read())
            assert not service._lifecycle._start_receipts
            if scenario == "append":
                draft = registry.create_task_shell("4" * 32)
                new = _start(registry, source=str(source), target=str(target))
                _wait_terminal_snapshot(registry, new.task_id, new.session_id)
                _release_terminal(registry, new.task_id, new.session_id)
                assert registry.recovery_order()[-2:] == (draft.task_id, new.task_id)
                assert store.read()[-1].task_id == new.task_id
            print(json.dumps([rail(), _snapshot(paths, source, target, integrity)]))
            return

        def interrupt(conn):
            if side == "after":
                conn.commit()
            print(json.dumps(before), flush=True)
            sys.stdin.read()

        if scenario in ("open", "clear"):
            before = rail()
            def on_open(conn):
                if scenario == "clear":
                    conn.commit()
                    store._commit = interrupt
                else:
                    interrupt(conn)
            store._commit = on_open
            registry.open_plan_view(before[0]["task_id"])
            raise AssertionError("expected process death")

        if scenario in ("refresh", "check", "release"):
            shell = registry.create_task_shell("5" * 32)
            old = registry.start_setup_inventory(
                shell.task_id, LocationCandidate.literal(str(source)),
                command_id="6" * 32, wire_intent=("scan",),
            )
        elif scenario != "admit":
            old = _start(registry, source=str(source), target=str(target))
        if scenario != "admit":
            _wait_terminal_snapshot(registry, old.task_id, old.session_id)
            if scenario != "release":
                _release_terminal(registry, old.task_id, old.session_id)

        before = rail()
        if scenario in ("hold", "withdraw", "resume", "start", "waiting", "held", "released"):
            entered = Event()
            provider = service._dispatcher._lock_provider

            class Busy:
                def acquire(self, resources, canceled, on_external_wait=None):
                    entered.set()
                    while not canceled():
                        sleep(0.01)
                    raise Canceled()

            service._dispatcher._lock_provider = Busy()
            run = registry.start_execution(
                old.task_id, request_id=old.request_id, expected_revision=0,
                destructive_acknowledged=False, command_id="8" * 32, wire_intent=("execute",),
            )
            assert entered.wait(5)
            if scenario not in ("waiting", "hold"):
                assert registry.control_all_tasks("pause").held == 1
                entered.clear()
            if scenario in ("start", "released"):
                if scenario == "start":
                    # The release and its used mark are two separate commits.
                    def release(conn):
                        conn.commit()
                        store._commit = interrupt
                    store._commit = release
                    service._dispatcher._lock_provider = provider
                    before = rail()
                assert registry.control_all_tasks("resume").resumed == 1
                if scenario == "start":
                    Event().wait(60)
                    raise AssertionError("expected used mark")
                assert entered.wait(5)
            before = rail()
            assert before[0]["session_id"] == run.session_id
            if scenario in ("waiting", "held", "released"):
                print(json.dumps(before), flush=True)
                if side == "kill":
                    sys.stdin.read()
                return
            store._commit = interrupt
            registry.control_all_tasks({"hold": "pause", "withdraw": "cancel", "resume": "resume"}[scenario])
            raise AssertionError("expected process death")
        commits = 0

        def stop(conn):
            nonlocal commits
            commits += 1
            if scenario == "cleanup" and commits == 1:
                conn.commit()
                return
            if side == "after":
                conn.commit()
            print(json.dumps([before, _snapshot(paths, source, target)]), flush=True)
            sys.stdin.read()

        store._commit = stop
        if scenario == "admit":
            _start(registry, source=str(source), target=str(target))
        elif scenario == "close":
            registry.request_task_close(old.task_id, old.session_id)
        elif scenario == "release":
            _release_terminal(registry, old.task_id, old.session_id)
        elif scenario in ("replace", "cleanup"):
            registry.start_replacement(
                old.task_id, old.session_id, None, None, accept_loss=True,
                command_id="7" * 32, wire_intent=("retry",),
            )
        elif scenario == "execute":
            operation, = service._runtime.get_plan(old.request_id).plan.operations
            service.mutate_selection(old.request_id, 0, deselect=(operation.op_id,))
            service.mutate_selection(old.request_id, 1, reselect=(operation.op_id,))
            assert rail() == before
            registry.start_execution(
                old.task_id, request_id=old.request_id, expected_revision=2,
                destructive_acknowledged=False, command_id="8" * 32, wire_intent=("execute",),
            )
        else:
            view = registry.open_inventory_view(old.task_id)
            if scenario == "refresh":
                registry.refresh_inventory(
                    old.task_id, old.request_id, expected_revision=view["view_revision"],
                    node_id=None, command_id="9" * 32, wire_intent=("refresh",),
                )
            else:
                view = registry.set_inventory_selection(
                    old.task_id, old.request_id, expected_revision=view["view_revision"],
                    node_id=None, selected=True,
                )
                registry.start_inventory_integrity(
                    old.task_id, old.request_id, expected_revision=view["view_revision"],
                    mode="baseline", accept_current_evidence=False,
                    command_id="a" * 32, wire_intent=("check",),
                )
        raise AssertionError("the requested commit was never reached")
