"""One desktop owner in the mixed recovery journey."""

import json
from pathlib import Path
import sys
from unittest.mock import patch

import pytest

from namisync.interfaces.service import DesktopExit, SyncPathInputError
from namisync.interfaces.web.paths import AppPaths
from tests.interfaces.web._drain_fixtures import (
    SETUP_OPTIONS, _queue_blocked, _recovery_desktop, _release_terminal, _start, _wait_terminal_snapshot,
)
from tests.interfaces.web._recovery_child import _await_pause, _pause_execution, _pause_integrity, _snapshot


def _finish(registry, task):
    ended = _wait_terminal_snapshot(registry, task.task_id, task.session_id)
    assert ended["session_state"] == "completed", ended["terminal_result"]
    _release_terminal(registry, task.task_id, task.session_id)


def _seed(root, service, registry):
    for name in ("sync", "copy", "check", "queued", "out"):
        (root / name).mkdir()
    for name in ("sync", "check", "queued"):
        (root / name / "one.txt").write_text(name)
    folders = dict(source=str(root / "queued"), target=str(root / "out"))
    _finish(registry, _start(registry, "1" * 32, **folders))
    sync = _pause_execution(service, registry, root / "sync", root / "copy")
    _await_pause(service, sync.session_id)
    check = _pause_integrity(service, registry, root / "check")
    _await_pause(service, check.session_id)
    plan = _start(registry, "2" * 32, **folders)
    _finish(registry, plan)
    with _queue_blocked(service) as waiting:
        registry.start_execution(
            plan.task_id, request_id=plan.request_id, expected_revision=0,
            destructive_acknowledged=False, command_id="3" * 32, wire_intent=("execute",),
        )
        assert waiting.wait(5)
        assert registry.control_all_tasks("pause").held == 1
    (root / "sync").rename(root / "offline")


def _facts(root, registry, store):
    saved = store.read()
    for task, row in zip(saved, registry.list_tasks().tasks, strict=True):
        assert task.task_id == row.task_id and task.session_id == (row.session_id or row.prior_session_id)
        assert row.request_id == (task.request_id if row.session_id else None)
    facts = _snapshot(AppPaths.from_root(root / "app"), root / "source", root / "target")
    assert facts["files"] == {"one.txt": "review me"} and not facts["target"]
    facts["rail"] = [(task.task_id, task.request_id, task.session_id) for task in saved]
    for name in ("offline", "sync", "copy", "check", "queued", "out"):
        folder = root / name
        if folder.exists():
            facts[name] = {p.name: (p.read_text(), p.stat().st_ino) for p in folder.iterdir()}
    return facts


def _offline_setup(service, registry, setup):
    shown = registry.read_task_setup(setup.task_id)
    assert shown.can_edit and shown.options == SETUP_OPTIONS
    with patch.object(service._runtime._mounted_volume_resolver, "mounted_volumes", return_value=()):
        draft, _ = registry.edit_task_setup(setup.task_id)
        assert draft.source.state == draft.target.state == "offline"
        with pytest.raises(SyncPathInputError):
            registry.start_replacement(
                setup.task_id, setup.session_id, None, None, accept_loss=False,
                command_id="6" * 32, wire_intent=("retry",),
            )
    assert registry.read_task_setup(setup.task_id) == shown
    draft, _ = registry.edit_task_setup(setup.task_id)
    assert draft.source.state == draft.target.state == "resolved"


def _resume(root, service, registry, store):
    saved = store.read()
    old, setup, sync, check, held = saved
    assert [row.restore_state for row in registry.list_tasks().tasks] == [
        "interrupted", "ready", None, "check", None,
    ]
    _offline_setup(service, registry, setup)
    assert store.read() == saved
    assert len(service._dispatcher.list()) == 3
    for task in (sync, check, held):
        assert service.get_session(task.session_id).state == "paused"
        registry.open_saved_task(task.task_id, task.session_id)
        view = registry.read_task_snapshot(task.task_id, task.session_id, after_revision=None)
        assert view["can_resume"] and view["can_stop"]
        assert view["session_progress"] == ("none" if task == held else "continuation")
        if task != held:
            assert view["presentation"]["items_done"] == 1
    prefixes = [service.get_history_items(task.request_id) for task in (sync, check)]
    assert all(len(page.items) == 1 for page in prefixes)
    first, = (root / "copy").iterdir()
    identity = first.stat().st_ino
    assert registry.control_all_tasks("resume").resumed == 3
    _finish(registry, check)
    _finish(registry, held)
    paused = _await_pause(service, sync.session_id)
    assert "Reconnect" in paused.stored.resume_notice
    assert service.get_history_items(sync.request_id) == prefixes[0]
    assert list((root / "copy").iterdir()) == [first]
    assert (root / "out" / "one.txt").read_text() == "queued"
    paths = {"one.txt", "two.txt", "three.txt"}
    inventory = service._runtime.list_inventory(check.queue.location_id)
    assert {row.rel_path for row in inventory if row.attestation} == paths
    (root / "offline").rename(root / "sync")
    assert registry.control_execution(sync.task_id, sync.session_id, "resume").accepted
    _finish(registry, sync)
    assert first.stat().st_ino == identity
    for task, prefix in zip((sync, check), prefixes, strict=True):
        assert service.get_history_items(task.request_id).items[:1] == prefix.items
    for task, phases, files in ((sync, ("execute", "verify"), paths), (check, ("baseline",), paths),
                               (held, ("execute",), {"one.txt"})):
        items = service.get_history_items(task.request_id).items
        assert {(row.item.phase, row.item.path) for row in items} == {
            (phase, name) for phase in phases for name in files
        }
        summary = service.get_history_summary(task.request_id)
        assert summary.completion_status == "finalized" and summary.session_id == task.session_id
        assert summary.item_count == len(items) == len(files) * len(phases)
        assert summary.duplicate_item_count == summary.rejected_event_count == 0
        assert summary.recording_status == summary.audit_status == "ok"
    retry = registry.start_replacement(
        old.task_id, old.session_id, None, None, accept_loss=True,
        command_id="7" * 32, wire_intent=("retry",),
    )
    _finish(registry, retry)
    assert registry.open_plan_view(retry.task_id)["selection_state"] == "reviewing"
    assert service.get_history_summary(old.request_id).completion_status == "incomplete"


def run():
    folder, action = sys.argv[1:]
    root = Path(folder)
    with _recovery_desktop(root) as (service, registry, store):
        if action in ("exit", "kill"):
            _seed(root, service, registry)
            if action == "exit":
                assert service.prepare_desktop_exit() == DesktopExit(paused=2, held=1)
        else:
            old = registry.list_tasks().tasks[0]
            assert old.session_id is None and old.prior_session_id == store.read()[0].session_id
        facts = _facts(root, registry, store)
        if action == "resume":
            _resume(root, service, registry, store)
            facts = [facts, _facts(root, registry, store)]
        if action == "inspect":
            rows = registry.list_tasks().tasks
            assert [row.restore_state for row in rows] == ["interrupted"] + ["ready"] * 5
            assert rows[1].predecessor.task_id == old.task_id and rows[1].predecessor.kept == "audit-degraded"
            assert not service._dispatcher.list() and not registry.control_all_tasks("resume").resumed
        print(json.dumps(facts), flush=True)
        if action == "kill":
            sys.stdin.read()
