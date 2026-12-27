"""One process in a Storage, recorded comparison and adoption journey."""

import json
import os
from pathlib import Path
import sys
from threading import Event
from unittest.mock import patch
from uuid import uuid4

import pytest

from namisync.core.events import PhaseChanged
from namisync.dispatcher.event_bus import EventHub
from namisync.interfaces.service import DesktopExit
from namisync.interfaces.task_port import TaskUnavailableError
from namisync.interfaces.web.paths import AppPaths
from tests.interfaces.web._drain_fixtures import _recovery_desktop, _wait_terminal
from tests.interfaces.web._mixed_recovery_child import _finish
from tests.interfaces.web._recovery_child import _snapshot


def _compare(registry, a, b, previous=None):
    task = previous.task_id if previous else registry.create_task_shell(uuid4().hex).task_id
    session = previous.session_id if previous else None
    return registry.start_comparison(task, session, str(a), str(b), True,
        command_id=uuid4().hex, wire_intent=("comparison", task, session, str(a), str(b), True))


def _review(registry, run):
    review = registry.review_adoption(run.task_id, run.request_id, None, uuid4().hex)
    assert review["a_to_b"] == 1
    return review["token"]


def _seed(service, registry, a, b, action):
    for folder in (a, b):
        folder.mkdir()
        path = folder / "photo"
        path.write_bytes(b"abc")
        os.utime(path, (1_700_000_000, 1_700_000_000))
    baseline = service.start_baseline(root_path=str(a))
    _wait_terminal(service._dispatcher, baseline.session_id)
    service.close_session(baseline.session_id)
    (a / "new").touch()
    task = registry.create_task_shell(uuid4().hex).task_id
    storage = registry.start_storage(task, None, str(b), command_id=uuid4().hex, wire_intent=("storage", str(b)))
    _finish(registry, storage)
    registry.read_storage(task, "summary")
    row, = registry.read_storage(task, "window", expected_revision=0, offset=0, limit=10, anchor_node_id=None)["rows"]
    node = row["node_id"]
    assert registry.shell_paths("storage", task, storage.request_id, 0, node)

    if action == "between":
        recorded = Event()
        emit = EventHub.emit

        def before_b(hub, body, **kwargs):
            envelope = emit(hub, body, **kwargs)
            if isinstance(body, PhaseChanged) and body.phase == "compare-b":
                # Persist the audit prefix before the parent hashes the databases.
                assert hub._audit.flush(hub._audit_timeout) == "ok"
                recorded.set()
                Event().wait()
            return envelope

        with patch.object(EventHub, "emit", before_b):
            _compare(registry, a, b)
            assert recorded.wait(10)
        return node, None
    run = _compare(registry, a, b)
    _finish(registry, run)
    token = _review(registry, run)
    if action == "exit":
        assert service.prepare_desktop_exit() == DesktopExit()
    return node, token


def _facts(root, service, store):
    a, b = root / "a", root / "b"
    facts = _snapshot(AppPaths.from_root(root / "app"), a, b, integrity=True)
    facts["photo"] = [(path.read_text(), path.stat().st_ino) for path in (a / "photo", b / "photo")]
    facts["rail"] = [(row.task_id, row.session_id, row.request_id) for row in store.read()]
    facts["inventory"] = sorted(
        sorted(item.path for item in service.list_inventory(location.location_id))
        for location in service.list_locations().locations
    )
    return facts


def run():
    folder, action, *args = sys.argv[1:]
    root = Path(folder)
    a, b = root / "a", root / "b"
    with _recovery_desktop(root) as (service, registry, store):
        if action in ("exit", "kill", "between"):
            gesture = _seed(service, registry, a, b, action)
            print(json.dumps([_facts(root, service, store), gesture]), flush=True)
            if action != "exit":
                sys.stdin.read()
            return
        rows = registry.list_tasks().tasks
        for row, saved in zip(rows, store.read(), strict=True):
            assert row.task_id == saved.task_id and row.prior_session_id == saved.session_id
            assert row.restore_state == "ready" and row.session_id is row.request_id is None
        assert not service._dispatcher.list() and not registry.control_all_tasks("resume").resumed
        if action == "inspect":
            print(json.dumps(_facts(root, service, store)))
            return
        storage, old = store.read()
        node, token = json.loads(args[0])
        with pytest.raises(TaskUnavailableError):
            registry.shell_paths("storage", storage.task_id, storage.request_id, 0, node)
        if token:
            with pytest.raises(TaskUnavailableError):
                registry.commit_adoption(old.task_id, old.request_id, token, "a-to-b")
        else:
            assert service.get_history_summary(old.request_id).completion_status == "incomplete"
        before = _facts(root, service, store)
        run = _compare(registry, a, b, old)
        _finish(registry, run)
        fresh = _review(registry, run)
        assert fresh != token
        result = registry.commit_adoption(run.task_id, run.request_id, fresh, "a-to-b")
        assert result["adopted"] == 1 and result["recording"] == "recorded"
        print(json.dumps([before, _facts(root, service, store)]))
