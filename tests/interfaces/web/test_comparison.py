"""Real Browse scans through the same rail, release and recovery owners as Setup."""

from dataclasses import replace
from threading import Event
from time import monotonic, sleep
from uuid import uuid4

import pytest

from namisync.core.models import ScanWarning, ScanWarningCode
from namisync.interfaces.service import NamiSyncService
from namisync.interfaces.task_lifecycle import TASK_EFFECT_CAPACITY
from namisync.interfaces.task_port import TaskCapacityError, TaskUnavailableError
from namisync.interfaces.web.drain import TaskRegistry
from tests.interfaces.web._drain_fixtures import (
    _recovery_desktop, _release_terminal, _wait_terminal_snapshot,
)


def _start(registry, a, b, old=None, command=None):
    task = old.task_id if old else registry.create_task_shell(uuid4().hex).task_id
    session = old.session_id if old else None
    return registry.start_comparison(task, session, str(a), str(b),
        command_id=command or uuid4().hex, wire_intent=("comparison", task, session, str(a), str(b)))


def _finish(registry, run, state="completed"):
    ids = run.task_id, run.session_id
    end = _wait_terminal_snapshot(registry, *ids)
    assert end["session_state"] == state, end["terminal_result"]
    _release_terminal(registry, *ids)


def test_comparison_without_databases(tmp_path):
    a, b = tmp_path / "A", tmp_path / "B"
    a.mkdir()
    b.mkdir()
    (a / "File").write_text("one")
    (b / "file").write_text("longer")
    (a / "solo").mkdir()
    (a / "solo" / "child").touch()
    with NamiSyncService(tmp_path / "ledger.db", tmp_path / "history.db") as service:
        registry = TaskRegistry(service)
        try:
            run = _start(registry, a, b)
            _finish(registry, run)
            assert registry.list_tasks().tasks[0].task_kind == "comparison"
            setup = registry.read_task_setup(run.task_id)
            assert (setup.source.display, setup.target.display) == (str(a), str(b))
            result = service.get_task_comparison(run.task_id, run.request_id)
            assert [row.status for row in result.rows[1:]] == ["case-differs", "only-a", "only-a"]
            assert result.rows[0].differences == 3
            registry.close_task(run.task_id, run.session_id)
            assert not service._runtime._comparisons
        finally:
            registry.begin_close()
    assert not (tmp_path / "ledger.db").exists()
    assert not (tmp_path / "history.db").exists()


def test_recovery_desktop_comparison_replacement(tmp_path, monkeypatch):
    a, b = tmp_path / "A", tmp_path / "B"
    a.mkdir()
    b.mkdir()
    (a / "File").touch()
    with _recovery_desktop(tmp_path) as (service, registry, store):
        before = service.remembered_locations()
        calls = []

        def forbidden(*args, **kwargs):
            calls.append(True)
            raise AssertionError("comparison read a database")

        with monkeypatch.context() as patch:
            for name in ("_database", "validate_database_contracts", "read_ledger_instance",
                         "remembered_locations", "recovery_admission", "_ensure_database_contracts"):
                patch.setattr(service._runtime, name, forbidden)
            run = _start(registry, a, b)
            _finish(registry, run)
            assert not store.read()
            command = uuid4().hex
            child = _start(registry, b, a, run, command)
            assert _start(registry, b, a, run, command) == child
            _finish(registry, child)
            task, = registry.list_tasks().tasks
            assert task.predecessor.run_token is None
            assert service.get_task_comparison(child.task_id, child.request_id).rows[1].status == "only-b"
            registry.close_task(child.task_id, child.session_id)
            assert not service._runtime._comparisons and not calls
        assert not store.read() and service.remembered_locations() == before


def test_comparison_waiting_held_cancel_and_replace_only_after_release(tmp_path, monkeypatch):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    first, proceed = Event(), Event()
    with _recovery_desktop(tmp_path) as (service, registry, store):
        scanner = service._runtime._scanner
        scan = scanner.scan

        def gate(*args, **kwargs):
            first.set()
            assert proceed.wait(20)
            return scan(*args, **kwargs)

        monkeypatch.setattr(scanner, "scan", gate)
        running = _start(registry, a, b)
        try:
            assert first.wait(10)
            waiting = _start(registry, b, a)
            deadline = monotonic() + 5
            while registry.comparison_blocker(waiting.task_id, waiting.session_id) is None and monotonic() < deadline:
                sleep(0.01)
            assert registry.comparison_blocker(waiting.task_id, waiting.session_id) == running.task_id
            with pytest.raises(TaskUnavailableError):
                _start(registry, a, b, running)
            paused = registry.control_all_tasks("pause")
            assert paused.held == 1 and paused.paused == 0 and paused.still_running == 1
            assert not store.read()
            assert registry.control_all_tasks("resume").resumed == 1
            assert registry.control_all_tasks("cancel").canceling == 2
        finally:
            proceed.set()
        _finish(registry, running, "canceled")
        _finish(registry, waiting, "canceled")
        successor = _start(registry, a, b, running)
        _finish(registry, successor)
        result = registry.close_tasks(tuple((t.task_id, t.session_id) for t in (waiting, successor)))
        assert [item.disposition for item in result.tasks] == ["closed", "closed"]
        assert not service._runtime._comparisons and not store.read()


def test_external_volume_wait_is_not_a_link_to_another_task(tmp_path, monkeypatch):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    proceed = Event()
    with _recovery_desktop(tmp_path) as (service, registry, store):
        provider = service._dispatcher._lock_provider
        acquire = provider.acquire

        def blocked(resources, canceled, on_external_wait=None):
            on_external_wait()
            assert proceed.wait(20)
            return acquire(resources, canceled, on_external_wait)

        monkeypatch.setattr(provider, "acquire", blocked)
        run = _start(registry, a, b)
        try:
            deadline = monotonic() + 5
            revision = None
            while monotonic() < deadline:
                snap = registry.read_task_snapshot(run.task_id, run.session_id, after_revision=revision)
                if snap["external_wait"]:
                    break
                revision = snap["revision"]
            assert snap["external_wait"]
            assert registry.comparison_blocker(run.task_id, run.session_id) is None
        finally:
            proceed.set()
        _finish(registry, run)
        assert not store.read()


def test_full_rail_refuses_handoff_and_failed_replacement_keeps_snapshot(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    (a / "only").touch()
    with _recovery_desktop(tmp_path) as (service, registry, store):
        run = _start(registry, a, b)
        _finish(registry, run)
        summary = registry.read_comparison(run.task_id, "summary")
        assert summary["differences"] == 1
        (a / "only").unlink()
        with pytest.raises(RuntimeError, match="task start failed"):
            _start(registry, a, b / "missing", run)
        assert registry.read_comparison(run.task_id, "summary") == summary
        for _ in range(TASK_EFFECT_CAPACITY - 2):
            registry.create_task_shell(uuid4().hex)
        with pytest.raises(TaskCapacityError):
            registry.create_task_shell(uuid4().hex)
        assert registry.read_comparison(run.task_id, "summary") == summary
        fresh = _start(registry, a, b, run)
        _finish(registry, fresh)
        assert registry.read_comparison(fresh.task_id, "summary")["differences"] == 0
        assert not store.read()


def test_comparison_view_is_snapshot_scoped_and_revision_checked(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    (a / "only").mkdir()
    (a / "only" / "child").touch()
    (a / "first").write_bytes(b"x")
    (a / "second").write_bytes(b"xx")
    (b / "missing").touch()
    with _recovery_desktop(tmp_path) as (_, registry, _):
        run = _start(registry, a, b)
        _finish(registry, run)

        def read(action, **kw):
            return registry.read_comparison(run.task_id, action, **kw)

        def update(revision, **kw):
            settings = dict(search_query="", filters=frozenset(), sort_column="a-size",
                            sort_direction="descending", collapse_node_id=None, collapsed=None, focus_node_id=None)
            return read("update", expected_revision=revision, **(settings | kw))

        def window(revision, anchor=None):
            return read("window", expected_revision=revision, offset=0, limit=256, anchor_node_id=anchor)

        assert read("summary")["total"] == 4
        page = window(0)
        first, missing, only, second = page["rows"]
        assert only["items"] == 1 and only["expanded"] is False
        (a / "first").unlink()
        assert update(0)["view_revision"] == 1
        assert update(0, filters=["only-b"])["view_revision"] == 1
        for action, kw in (("window", dict(offset=0, limit=1, anchor_node_id=None)), ("detail", dict(node_id=first["node_id"]))):
            with pytest.raises(ValueError):
                read(action, expected_revision=0, **kw)
        sorted_page = window(1, first["node_id"])
        assert sorted_page["anchor_visible_index"] == 1
        assert sorted_page["rows"] == [second | {"visible_index": 0, "position_in_set": 1},
                                       first | {"visible_index": 1, "position_in_set": 2},
                                       missing | {"visible_index": 2, "position_in_set": 3},
                                       only | {"visible_index": 3, "position_in_set": 4}]
        detail = read("detail", expected_revision=1, node_id=first["node_id"])
        assert detail["a"]["size"] == "1" and detail["b"] is None
        assert update(1, filters=["only-b"])["total"] == 1
        assert window(2, first["node_id"])["anchor_visible_index"] is None
        assert update(2, focus_node_id=only["node_id"])["total"] == 1
        child, = window(3)["rows"]
        assert child["display"] == "child" and child["depth"] == 0
        assert update(3, collapse_node_id=only["node_id"], collapsed=False, search_query="child")["total"] == 2
        assert [row["display"] for row in window(4)["rows"]] == ["only", "child"]


def test_close_finished_keeps_unread_comparison_before_view_open(tmp_path, monkeypatch):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    (b / "opposite").touch()
    with _recovery_desktop(tmp_path) as (service, registry, store):
        scanner = service._runtime._scanner
        scan = scanner.scan

        def incomplete(root, *args, **kwargs):
            result = scan(root, *args, **kwargs)
            if root.path == str(a):
                return replace(result, complete=False, warnings=(ScanWarning(ScanWarningCode.ENUMERATION_ERROR, ""),))
            return result

        monkeypatch.setattr(scanner, "scan", incomplete)
        run = _start(registry, a, b)
        _finish(registry, run)
        assert registry.list_tasks().tasks[0].scan_unread
        result = registry.close_tasks(((run.task_id, run.session_id),))
        assert result.tasks[0].disposition == "kept"
        assert registry.read_comparison(run.task_id, "summary")["unread"]
        registry.close_task(run.task_id, run.session_id)
        assert not service._runtime._comparisons and not store.read()
