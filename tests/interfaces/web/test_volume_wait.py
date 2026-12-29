"""A CLI plan and a desktop plan contend on one Windows volume."""

from __future__ import annotations

import json
from threading import Event
from time import monotonic

import pytest

from namisync.dispatcher import WindowsNamedMutexProvider
from namisync.interfaces.cli import EXIT_CANCELED, EXIT_SUCCESS
from namisync.interfaces.service import NamiSyncService
from namisync.workflows import LocalWorkflowRuntime
from _child_process import Child
from tests.interfaces.web._drain_fixtures import _make_registry, _start, _wait_terminal_snapshot


_CLI = """
import io, sys
from pathlib import Path
from namisync.dispatcher import WindowsNamedMutexProvider
from namisync.interfaces.cli import main
from namisync.interfaces.service import NamiSyncService
from namisync.workflows import LocalWorkflowRuntime

root, mode = Path(sys.argv[1]), sys.argv[2]
name = WindowsNamedMutexProvider.mutex_name
WindowsNamedMutexProvider.mutex_name = staticmethod(lambda resource: name(resource) + root.name)
if mode == "hold":
    original = LocalWorkflowRuntime.open_plan
    def hold(self, checkpoint):
        print("holding", flush=True)
        sys.stdin.readline()
        return original(self, checkpoint)
    LocalWorkflowRuntime.open_plan = hold
elif mode == "cancel":
    original = NamiSyncService.wait
    def interrupt(self, session_id):
        NamiSyncService.wait = original
        sys.stdin.readline()
        raise KeyboardInterrupt
    NamiSyncService.wait = interrupt

output = io.StringIO()
code = main(["sync", str(root / "source"), str(root / "target"), "--plan-only",
             *(["--json"] if mode == "json" else []),
             "--database", str(root / "cli.db"), "--history-database", str(root / "cli-history.db")],
            stdout=output, stderr=sys.stdout)
assert "another NamiSync process" not in output.getvalue()
print("done", flush=True)
raise SystemExit(code)
"""


@pytest.fixture
def desktop(tmp_path, monkeypatch):
    # Keep the real volume keys, but isolate these waits from parallel suites.
    name = WindowsNamedMutexProvider.mutex_name
    monkeypatch.setattr(WindowsNamedMutexProvider, "mutex_name",
                        staticmethod(lambda resource: name(resource) + tmp_path.name))
    (tmp_path / "source").mkdir()
    (tmp_path / "source" / "file").write_bytes(b"data")
    (tmp_path / "target").mkdir()

    def start(service, registry, command="1"):
        return _start(registry, command * 32, source=str(tmp_path / "source"),
                      target=str(tmp_path / "target"), options=service.read_setup_options())

    return start


def _until(registry, start, lifecycle, waiting):
    revision = None
    deadline = monotonic() + 5
    while monotonic() < deadline:
        snapshot = registry.read_task_snapshot(start.task_id, start.session_id, after_revision=revision)
        if snapshot["lifecycle_state"] == lifecycle and snapshot["external_wait"] is waiting:
            return snapshot
        revision = snapshot["revision"]
    raise AssertionError(f"expected {lifecycle}, external wait {waiting}")


@pytest.mark.parametrize("cancel", [False, True])
def test_desktop_waits_for_cli_exit_or_cancels(tmp_path, desktop, cancel):
    peer = Child(_CLI, str(tmp_path), "hold")
    try:
        assert peer.read() == "holding"
        with NamiSyncService(tmp_path / "ledger.db", tmp_path / "history.db") as service:
            registry = _make_registry(service, snapshot_wait=0.1)
            start = desktop(service, registry)
            pending = _until(registry, start, "pending", True)
            assert pending["can_stop"] and not pending["can_resume"]
            assert registry.control_all_tasks("pause").held == 1
            _until(registry, start, "paused", False)
            assert registry.control_all_tasks("resume").resumed == 1
            _until(registry, start, "pending", True)
            if cancel:
                registry.cancel_task_session(start.task_id, start.session_id)
            else:
                peer.kill()
            ended = _wait_terminal_snapshot(registry, start.task_id, start.session_id)
            assert ended["external_wait"] is False
            assert ended["session_state"] == ("canceled" if cancel else "completed")
            if cancel:
                assert ended["started_at"] is None and peer.process.poll() is None
            registry.begin_close()
    finally:
        peer.kill()


@pytest.mark.parametrize("mode", ["release", "cancel", "json"])
def test_cli_waits_for_desktop_release_or_cancels(tmp_path, monkeypatch, desktop, mode):
    entered, release = Event(), Event()
    original = LocalWorkflowRuntime.open_plan

    def hold(self, checkpoint):
        entered.set()
        assert release.wait(30)
        return original(self, checkpoint)

    monkeypatch.setattr(LocalWorkflowRuntime, "open_plan", hold)
    with NamiSyncService(tmp_path / "ledger.db", tmp_path / "history.db") as service:
        registry = _make_registry(service, snapshot_wait=0.1)
        first = desktop(service, registry)
        assert entered.wait(5)
        peer = Child(_CLI, str(tmp_path), mode)
        try:
            if mode == "json":
                pending = json.loads(peer.read())
                assert pending["type"] == "event" and pending["body"] == {"state": "pending"}
                assert json.loads(peer.read()) == {
                    "type": "wait", "session_id": pending["session_id"], "reason": "another-process",
                }
            else:
                assert "another NamiSync process" in peer.read()
            local = desktop(service, registry, "2")
            _until(registry, local, "pending", False)
            if mode == "cancel":
                peer.process.stdin.close()
                assert peer.process.wait(5) == EXIT_CANCELED
            release.set()
            if mode != "cancel":
                assert peer.process.wait(10) == EXIT_SUCCESS
            while (line := peer.read()) != "done":
                if mode == "json":
                    assert json.loads(line)["type"] == "event"
                else:
                    assert "another NamiSync process" not in line
            for start in (first, local):
                ended = _wait_terminal_snapshot(registry, start.task_id, start.session_id)
                assert ended["session_state"] == "completed"
        finally:
            release.set()
            peer.kill()
            registry.begin_close()
