"""Storage through real task admission, delivery and the desktop command table."""

from dataclasses import replace
from threading import BoundedSemaphore, Event
from time import monotonic, sleep
from uuid import uuid4

import pytest

from namisync.interfaces.task_port import TASK_EFFECT_CAPACITY, TaskCapacityError, TaskUnavailableError
from namisync.interfaces.web.commands import CommandPayloadError, PlanningRefusedError, production_command_specs
from namisync.interfaces.web import storage_review
from namisync.interfaces.web.storage_review import StorageReview
from namisync.workflows import StorageFile, StorageListing, StorageSnapshot, storage
from tests.interfaces.web._drain_fixtures import _recovery_desktop, _release_terminal, _wait_terminal_snapshot


def _start(registry, root, old=None, command=None):
    task = old.task_id if old else registry.create_task_shell(uuid4().hex).task_id
    session = old.session_id if old else None
    return registry.start_storage(task, session, str(root), command_id=command or uuid4().hex,
                                  wire_intent=("storage", task, session, str(root)))


def _finish(registry, run, state="completed"):
    ids = run.task_id, run.session_id
    end = _wait_terminal_snapshot(registry, *ids)
    assert end["session_state"] == state, end["terminal_result"]
    _release_terminal(registry, *ids)


def _commands(registry):
    specs = production_command_specs(
        picker=lambda: None, slots=None, registry=registry, cosmetics=None,
        shell_ready=lambda _: None, readiness_echo=lambda *_: False,
    )

    def send(name, **payload):
        spec = specs[name]
        return spec.handler(spec.validate_payload(payload))

    return send


def test_storage_admission_navigation_drift_and_replacement(tmp_path, monkeypatch):
    root = tmp_path / "folder"
    sub = root / "large"
    sub.mkdir(parents=True)
    (sub / "file").write_bytes(b"four")
    (root / "abc").write_bytes(b"abc")
    (root / "empty").mkdir()
    with _recovery_desktop(tmp_path) as (service, registry, store):
        before = service.remembered_locations()
        send = _commands(registry)
        task = registry.create_task_shell(uuid4().hex).task_id
        start = dict(task_id=task, session_id=None, command_id=uuid4().hex, path=str(root))
        for invalid in ({"path": []}, {"path": "a" * 32768}, {"record": True}, {"session_id": False}):
            with pytest.raises(CommandPayloadError):
                send("start_storage", **(start | invalid))
        calls = []

        def forbidden(*args, **kwargs):
            calls.append(True)
            raise AssertionError("Storage read a database")

        with monkeypatch.context() as patch:
            for name in ("_database", "validate_database_contracts", "read_ledger_instance",
                         "remembered_locations", "recovery_admission", "_ensure_database_contracts"):
                patch.setattr(service._runtime, name, forbidden)
            run = send("start_storage", **start)
            assert send("start_storage", **start) == run
            _finish(registry, run)
            assert registry.list_tasks().tasks[0].task_kind == "storage"
            summary = send("open_storage_view", task_id=task)
            assert (summary["size"], summary["files"], summary["folders"]) == ("7", 2, 2)
            assert not summary["changed"] and not summary["volume"]
            window = dict(task_id=task, expected_revision=0, offset=0, limit=256, anchor_node_id=None)
            rows = send("get_storage_window", **window)["rows"]
            assert [row["display"] for row in rows] == ["empty", "large", "abc"]
            folder = rows[1]["node_id"]
            update = dict(task_id=task, expected_revision=0, sort_column="size",
                          sort_direction="descending", focus_node_id=None)
            for wrong in ({"sort_column": "other"}, {"expected_revision": True},
                          {"path": str(root)}, {"focus_node_id": "../outside"}):
                with pytest.raises(CommandPayloadError):
                    send("update_storage_view", **(update | wrong))
            with pytest.raises(CommandPayloadError):
                send("get_storage_window", **(window | {"limit": 257}))
            send("update_storage_view", **update)
            with pytest.raises(ValueError):
                send("get_storage_window", **window)
            ordered = send("get_storage_window", **(window | {"expected_revision": 1, "anchor_node_id": folder}))
            assert ordered["anchor_visible_index"] == 0
            assert [row["size"] for row in ordered["rows"]] == ["4", "3", "0"]
            (sub / "file").write_bytes(b"changed")
            go = update | {"focus_node_id": folder}
            assert send("update_storage_view", **go)["view_revision"] == 1
            focused = send("update_storage_view", **(go | {"expected_revision": 1}))
            assert focused["changed"] and focused["size"] == "4"
            assert send("get_storage_window", **(window | {"expected_revision": 2}))["rows"][0]["size"] == "7"
            send("update_storage_view", **(update | {"expected_revision": 2}))
            sub.rename(root / "moved")
            gone = send("update_storage_view", **(go | {"expected_revision": 3}))
            assert gone["unavailable"] and gone["size"] == "4" and gone["total"] == 0
            with pytest.raises(PlanningRefusedError):
                send("start_storage", **(start | {"session_id": run.session_id,
                     "command_id": uuid4().hex, "path": str(sub)}))
            assert send("open_storage_view", task_id=task) == gone
            with pytest.raises(TaskUnavailableError):
                registry.review_adoption(task, run.request_id, None, uuid4().hex)
            pair = send("start_comparison", task_id=task, session_id=run.session_id,
                        command_id=uuid4().hex, a=str(root), b=str(root / "empty"), record=False)
            _finish(registry, pair)
            with pytest.raises(KeyError):
                service._runtime.get_storage(run.request_id)
            command = uuid4().hex
            child = _start(registry, root, pair, command)
            assert _start(registry, root, pair, command) == child
            _finish(registry, child)
            assert not service._runtime._comparisons
            assert registry.list_tasks().tasks[0].predecessor.run_token is None
            registry.close_task(child.task_id, child.session_id)
            with pytest.raises(KeyError):
                service._runtime.get_storage(child.request_id)
            assert not calls
        assert not store.read() and service.remembered_locations() == before


def test_storage_custody_controls_and_full_rail(tmp_path, monkeypatch):
    root = tmp_path / "empty"
    root.mkdir()
    entered, proceed = Event(), Event()
    walk = storage.walk_storage

    def gate(*args):
        entered.set()
        assert proceed.wait(20)
        return walk(*args)

    monkeypatch.setattr(storage, "walk_storage", gate)
    with _recovery_desktop(tmp_path) as (_, registry, store):
        running = _start(registry, root)
        try:
            assert entered.wait(10)
            waiting = _start(registry, root)
            deadline = monotonic() + 5
            while registry.comparison_blocker(waiting.task_id, waiting.session_id) is None and monotonic() < deadline:
                sleep(0.01)
            assert registry.comparison_blocker(waiting.task_id, waiting.session_id) == running.task_id
            with pytest.raises(TaskUnavailableError):
                _start(registry, root, running)
            held = registry.control_all_tasks("pause")
            assert (held.held, held.paused, held.still_running) == (1, 0, 1)
            assert registry.control_all_tasks("resume").resumed == 1
            assert registry.control_all_tasks("cancel").canceling == 2
        finally:
            proceed.set()
        _finish(registry, running, "canceled")
        _finish(registry, waiting, "canceled")
        registry.close_task(waiting.task_id, waiting.session_id)
        ready = _start(registry, root, running)
        _finish(registry, ready)
        for _ in range(TASK_EFFECT_CAPACITY - 2):
            registry.create_task_shell(uuid4().hex)
        with pytest.raises(TaskCapacityError):
            registry.create_task_shell(uuid4().hex)
        assert registry.read_storage(ready.task_id, "summary")["size"] == "0"
        _finish(registry, _start(registry, root, ready))
        assert not store.read()


def test_storage_volume_limited_rows_and_unknown_last(tmp_path, monkeypatch):
    root = tmp_path / "empty"
    root.mkdir()
    with _recovery_desktop(tmp_path) as (service, registry, _):
        run = _start(registry, root)
        _finish(registry, run)
        snapshot = service.get_task_storage(run.task_id, run.request_id)
        listing = StorageListing((), (
            StorageFile("unknown", None, None, False, False),
            StorageFile("large", 100, 1, True, True),
        ), limited=True, omitted_files=23, omitted_bytes=27)
        monkeypatch.setattr(StorageSnapshot, "listing", lambda *_: listing)
        monkeypatch.setattr(StorageSnapshot, "volume", True)
        view = StorageReview(replace(snapshot, used=80))
        summary = view.summary()
        assert summary["limited"] and summary["sort_column"] == "size" and summary["used"] == "80"
        rows = view.window(expected_revision=0, offset=0, limit=4, anchor_node_id=None)["rows"]
        assert [row["kind"] for row in rows] == ["file", "file", "omitted", "remainder"]
        assert rows[0]["cloud"] and rows[0]["owned"] and rows[1]["unread"]
        assert rows[2]["display"] == "Other files"
        assert (rows[2]["files"], rows[2]["size"], rows[3]["size"]) == (23, "27", "80")


def test_late_native_listing_cannot_replace_a_timed_out_view(tmp_path, monkeypatch):
    root = tmp_path / "root"
    root.mkdir()
    (root / "known").write_bytes(b"abc")
    with _recovery_desktop(tmp_path) as (service, registry, _):
        run = _start(registry, root)
        _finish(registry, run)
        snapshot = service.get_task_storage(run.task_id, run.request_id)
        view = StorageReview(snapshot)
        proceed = Event()
        worker = []
        slots = BoundedSemaphore(1)
        monkeypatch.setattr(storage_review, "_READS", slots)
        original = storage_review.Thread

        class TimedOutRead(original):
            def join(self, timeout):
                assert timeout == 4
                worker.append(self)

        def stalled(*_):
            assert proceed.wait(10)
            return StorageListing((), (StorageFile("late", 10, 1, False, False),))

        monkeypatch.setattr(storage_review, "Thread", TimedOutRead)
        monkeypatch.setattr(StorageSnapshot, "listing", stalled)
        try:
            summary = view.summary()
            assert summary["unavailable"] and summary["total"] == 0 and summary["size"] == "3"
            assert StorageReview(snapshot).summary()["unavailable"] and len(worker) == 1
            registry.close_task(run.task_id, run.session_id)
        finally:
            proceed.set()
            for thread in worker:
                original.join(thread, 5)
                assert not thread.is_alive()
        assert view.summary() == summary
        assert slots.acquire(blocking=False)
