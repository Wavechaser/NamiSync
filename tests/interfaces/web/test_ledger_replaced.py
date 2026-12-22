"""M2-B22: an open desktop beside another process's ledger restore.

The restored ledger gives location id 1 and row id 1 to another folder and
file, or to the same ones again. Every restore here is a real ``namisync
restore`` process on this test's own databases.
"""

from __future__ import annotations

from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from types import SimpleNamespace
from uuid import uuid4

import pytest

import namisync.workflows.inventory as inventory_workflow
from namisync.interfaces.service import NamiSyncService
from namisync.interfaces.web.bridge import AdmissionGranted, BridgeDispatcher
from namisync.interfaces.web.commands import production_command_specs
from namisync.interfaces.web.drain import TaskRegistry
from namisync.interfaces.web.readiness import CommandPhase, ReadinessContext
from namisync.interfaces.web.slots import FolderSlotTable
from namisync.workflows.runtime import LocalWorkflowRuntime

from _child_process import PROJECT_ROOT, WAIT_SECONDS
from _db_fixtures import snapshot_ledger_instance
from tests.interfaces.web._drain_fixtures import (
    _release_terminal, _wait_terminal, _wait_terminal_snapshot,
)


class _Window:
    """One desktop: the real service, task registry and bridge commands."""

    def __init__(self, root: Path) -> None:
        self.root, data = root, root / "data"
        self.folders = {name: root / name for name in ("first", "second", "target")}
        for folder in (data, *self.folders.values()):
            folder.mkdir()
        for name in ("first", "second"):
            (self.folders[name] / f"{name}.txt").write_text(name, encoding="utf-8")
        self.ledger, self.history = data / "ledger.db", data / "history.db"
        self.service = NamiSyncService(self.ledger, self.history)
        assert self.service.initialize_database_contracts().state == "ready"
        assert self.service.adopt_database_contracts().state == "ready"
        self.registry = TaskRegistry(self.service)
        self.bridge = BridgeDispatcher(
            document=SimpleNamespace(require_trusted=lambda: None),
            commands=production_command_specs(
                picker=lambda: None, slots=FolderSlotTable(), registry=self.registry,
                cosmetics=object(), shell_ready=lambda _generation: None,
                readiness_echo=lambda _generation, _challenge: False,
            ),
            admit=lambda _name: AdmissionGranted(ReadinessContext(CommandPhase.OPEN, 7)),
        )

    def call(self, command: str, **payload: object) -> dict[str, object]:
        response = self.bridge.dispatch(json.dumps({
            "schema_version": 1, "request_id": uuid4().hex, "command": command, "payload": payload,
        }))
        return response["result"] if response["ok"] else {"error": response["error"]["code"]}

    def backup(self) -> Path:
        result = self.service.backup_databases()
        assert result.contract.state == "ready", result.contract
        return next(backup.path for backup in result.backups if backup.role == "ledger")

    def restore_elsewhere(self, backup: Path) -> None:
        """Restore the open ledger from another process, as the command line does."""

        before = snapshot_ledger_instance(self.ledger)
        ran = subprocess.run(
            [sys.executable, "-m", "namisync", "restore", "ledger", str(backup),
             "--database", str(self.ledger), "--history-database", str(self.history)],
            cwd=self.root, stdin=subprocess.DEVNULL, capture_output=True, text=True,
            env={**os.environ, "PYTHONPATH": str(PROJECT_ROOT),
                 "LOCALAPPDATA": str(self.root / "appdata")},
            timeout=WAIT_SECONDS * 3,
        )
        assert ran.returncode == 0, (ran.stdout, ran.stderr)
        assert snapshot_ledger_instance(self.ledger) != before

    def records(self) -> list[tuple]:
        """What the ledger holds of folders and files."""

        with closing(sqlite3.connect(self.ledger)) as connection:
            return [
                *connection.execute(
                    "SELECT id, volume_relative_path, last_seen_at FROM locations ORDER BY id"),
                *connection.execute(
                    "SELECT id, location_id, rel_path, last_observed_at, content_digest "
                    "FROM inventory ORDER BY id"),
            ]

    def remembered(self) -> dict[str, object]:
        """Location 1 as a recents list read now gives it."""

        return {"kind": "remembered_location", "location_id": "1", "selected_mount": None,
                "ledger_instance": snapshot_ledger_instance(self.ledger)}

    def choose(self, candidate: dict[str, object]) -> dict[str, object]:
        return self.call("admit_location", purpose="inventory", candidate=candidate)

    def task(self) -> str:
        return self.call("create_task", command_id=uuid4().hex)["task_id"]

    def start_inventory(self, task: str, choice: dict[str, object]) -> dict[str, object]:
        return self.call(
            "start_inventory", task_id=task, command_id=uuid4().hex, root_id=choice["choice_id"])

    def finish(self, task: str, start: dict[str, object]) -> dict[str, object]:
        """The started session's settled record."""

        assert "error" not in start, start
        _wait_terminal(self.service._dispatcher, start["session_id"])
        snapshot = _wait_terminal_snapshot(self.registry, task, start["session_id"])
        _release_terminal(self.registry, task, start["session_id"])
        return snapshot["terminal_result"]

    def viewed(self) -> tuple[str, dict[str, object]]:
        """A finished Inventory task on location 1 and its open view."""

        task = self.task()
        result = self.finish(task, self.start_inventory(task, self.choose(self.remembered())))
        assert result["filesystem"] == "completed", result
        return task, self.call("open_inventory_view", task_id=task)

    def activity(self, task: str, view: dict[str, object], kind: str, command: str) -> dict[str, object]:
        shared = {"task_id": task, "request_id": view["request_id"], "command_id": command,
                  "expected_revision": view["view_revision"]}
        if kind == "refresh":
            return self.call("refresh_inventory", **shared, node_id=None)
        return self.call("start_inventory_integrity", **shared, mode=kind,
                         accept_current_evidence=kind == "rebaseline", scope="selected")

    def last_run(self) -> dict[str, object]:
        """The newest run as History lists it."""

        return self.call("list_history_runs", activity_kind=None, since=None, until=None,
                         after=None)["page"]["runs"][0]

    def synced(self) -> str:
        """A finished sync task from ``first`` to ``target``."""

        task = self.task()
        choices = [
            self.call("admit_location", purpose=purpose, candidate={
                "kind": "literal_path", "path": str(self.folders[folder]), "selected_mount": None,
            })["choice_id"]
            for purpose, folder in (("source", "first"), ("target", "target"))
        ]
        options = self.call("read_setup", task_id=None)["snapshot"]["options"]
        plan = self.call(
            "start_plan", task_id=task, command_id=uuid4().hex, source_id=choices[0],
            target_id=choices[1], options=options)
        self.finish(task, plan)
        execution = self.registry.start_execution(
            task, request_id=plan["request_id"], expected_revision=0,
            destructive_acknowledged=False, command_id=uuid4().hex, wire_intent=("execute",))
        self.finish(task, {"session_id": execution.session_id})
        return task

    def selected_view(self, task: str) -> dict[str, object]:
        """The task's Inventory view, opened now, with every file selected."""

        view = self.call("open_inventory_view", task_id=task)
        assert "error" not in view, view
        return self.call(
            "set_inventory_selection", task_id=task, request_id=view["request_id"],
            expected_revision=view["view_revision"], node_id=None, selected=True)


@pytest.fixture
def scanned(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The folder of every scan a run made."""

    folders: list[str] = []
    register_and_scan = inventory_workflow._register_and_scan

    def spied(request_id, scope_token, binding, resolution, *rest):
        folders.append(Path(resolution.root_path).name)
        return register_and_scan(request_id, scope_token, binding, resolution, *rest)

    monkeypatch.setattr(inventory_workflow, "_register_and_scan", spied)
    return folders


# What the restore gives id 1 to: the folder the id was chosen for, or another.
_AFTER = ("first", "second")


def _scan(window: _Window, name: str) -> None:
    session = window.service.start_inventory(root_path=str(window.folders[name]))
    window.service.observe(session.session_id, lambda _update: None)
    assert window.service.wait(session.session_id).state == "completed"
    window.service.close_session(session.session_id)


def _after_bind(monkeypatch: pytest.MonkeyPatch, kind: str) -> list:
    """Holds what to run once, after a ``kind`` start's last lookup and before its run.

    Call before the service exists: it binds its dispatcher registrations.
    """

    armed: list = []
    name = "prepare_inventory" if kind in ("inventory", "refresh") else f"prepare_{kind}"
    prepare = getattr(LocalWorkflowRuntime, name)

    def prepared_then_armed(self, request):
        prepared = prepare(self, request)
        if armed:
            armed.pop()()
        return prepared

    monkeypatch.setattr(LocalWorkflowRuntime, name, prepared_then_armed)
    return armed


def _window_and_backup(tmp_path: Path, after: str) -> tuple[_Window, Path]:
    """A window whose ledger has location 1 = first, and a backup with 1 = ``after``."""

    window = _Window(tmp_path)
    empty = window.backup()
    _scan(window, after)
    backup = window.backup()
    window.restore_elsewhere(empty)
    _scan(window, "first")
    assert window.choose(window.remembered())["display"] == str(window.folders["first"])
    # A scan of either folder now would change what the restored ledger holds.
    for name in ("first", "second"):
        (window.folders[name] / "later.txt").write_text("later", encoding="utf-8")
    return window, backup


@pytest.mark.parametrize("after", _AFTER)
def test_an_inventory_start_never_binds_an_id_of_the_replaced_ledger(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, scanned: list[str], after: str,
) -> None:
    """The restore lands between the start's own admission and its last lookup."""

    window, backup = _window_and_backup(tmp_path, after)
    with window.service:
        choice = window.choose(window.remembered())
        task = window.task()
        admit = window.service._runtime.admit_location_candidate

        def admitted_then_restored(candidate):
            result = admit(candidate)
            monkeypatch.setattr(window.service._runtime, "admit_location_candidate", admit)
            window.restore_elsewhere(backup)
            return result

        monkeypatch.setattr(
            window.service._runtime, "admit_location_candidate", admitted_then_restored)
        scanned.clear()
        refused = window.start_inventory(task, choice)
        restored = window.records()

        assert refused == {"error": "ledger_restored"}
        assert scanned == []
        # The task is blank again: the old choice stays refused, a new one runs.
        assert window.start_inventory(task, choice) == {"error": "slot_unavailable"}
        assert window.records() == restored
        fresh = window.choose(window.remembered())
        assert fresh["display"] == str(window.folders[after])
        result = window.finish(task, window.start_inventory(task, fresh))
        assert result["filesystem"] == "completed", result
        assert scanned == [after]


@pytest.mark.parametrize("after", _AFTER)
@pytest.mark.parametrize("kind", ("refresh", "baseline", "verify", "rebaseline"))
def test_an_inventory_tasks_next_run_never_binds_an_id_of_the_replaced_ledger(
    tmp_path: Path, scanned: list[str], kind: str, after: str,
) -> None:
    window, backup = _window_and_backup(tmp_path, after)
    with window.service:
        task, view = window.viewed()
        assert view["selected_file_count"] == 2
        window.restore_elsewhere(backup)
        restored = window.records()
        scanned.clear()

        command = uuid4().hex
        # The same command again returns its first outcome.
        for _ in range(2):
            assert window.activity(task, view, kind, command) == {"error": "ledger_restored"}
        assert scanned == []
        assert window.records() == restored
        assert window.call("open_inventory_view", task_id=task) == {
            **view, "disposition": "current"}

        # The folder chosen again runs, and so does the next run on its own view.
        task, view = window.viewed()
        assert view["root_path"] == str(window.folders[after])
        result = window.finish(task, window.activity(task, view, kind, uuid4().hex))
        assert result["filesystem"] == "completed", result
        assert set(scanned) == {after}


@pytest.mark.parametrize("after", _AFTER)
@pytest.mark.parametrize("kind", ("inventory", "refresh", "baseline", "verify", "rebaseline"))
def test_a_run_admitted_before_a_restore_records_nothing_in_the_restored_ledger(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, scanned: list[str], kind: str, after: str,
) -> None:
    """The restore lands after the start's last lookup and before the run claims the ledger."""

    armed = _after_bind(monkeypatch, kind)
    window, backup = _window_and_backup(tmp_path, after)
    with window.service:
        restored: list[tuple] = []

        def restore() -> None:
            window.restore_elsewhere(backup)
            restored.extend(window.records())

        if kind == "inventory":
            task, choice = window.task(), window.choose(window.remembered())
            scanned.clear()
            armed.append(restore)
            start = window.start_inventory(task, choice)
        else:
            task, view = window.viewed()
            scanned.clear()
            armed.append(restore)
            start = window.activity(task, view, kind, uuid4().hex)
        result = window.finish(task, start)

        assert result["filesystem"] == "failed", result
        assert "The ledger was replaced (restored or reset) after this folder was chosen" in result["error"]
        assert scanned == []
        assert restored and window.records() == restored
        # History never reads the old ledger's id as a folder of the restored one.
        run = window.last_run()
        assert (run["current_state"], run["subject_id"], run["ledger_membership"]) == (
            "failed", "1", "earlier")
        assert run["subject_location"] == {
            "state": "unavailable", "location_id": "1", "text": None, "reason": "earlier-ledger"}


@pytest.mark.parametrize("kind", ("refresh", "verify"))
@pytest.mark.parametrize("target_known", (True, False))
def test_a_sync_tasks_inventory_never_binds_an_id_of_the_replaced_ledger(
    tmp_path: Path, scanned: list[str], kind: str, target_known: bool,
) -> None:
    """Its first Inventory run takes the id from the target rows the view read."""

    window = _Window(tmp_path)
    with window.service:
        backup = window.backup()
        task = window.synced()
        if target_known:
            backup = window.backup()
        view = window.selected_view(task)
        assert view["selected_file_count"] == 1

        window.restore_elsewhere(backup)
        restored = window.records()
        assert window.activity(task, view, kind, uuid4().hex) == {"error": "ledger_restored"}
        assert scanned == []
        assert window.records() == restored


def _synced_and_backup(tmp_path: Path, target_known: bool) -> tuple[_Window, Path, str]:
    """A synced task, and a backup without its target or with it under another id."""

    window = _Window(tmp_path)
    backup = empty = window.backup()
    if target_known:
        copied = window.folders["target"] / "first.txt"
        copied.write_text("first", encoding="utf-8")
        for name in ("second", "first", "target"):
            _scan(window, name)
        backup = window.backup()
        copied.unlink()
        window.restore_elsewhere(empty)
    return window, backup, window.synced()


@pytest.mark.parametrize("kind", ("baseline", "verify"))
@pytest.mark.parametrize("target_known", (True, False))
def test_a_sync_tasks_integrity_refused_under_the_claim_still_releases_and_closes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, scanned: list[str], kind: str, target_known: bool,
) -> None:
    """It settles as the location it started on, not as the target in the ledger open now."""

    armed = _after_bind(monkeypatch, kind)
    window, backup, task = _synced_and_backup(tmp_path, target_known)
    with window.service:
        view = window.selected_view(task)
        scanned.clear()
        armed.append(lambda: window.restore_elsewhere(backup))
        start = window.activity(task, view, kind, uuid4().hex)
        result = window.finish(task, start)
        assert result["filesystem"] == "failed", result
        assert scanned == []
        assert window.call("close_task", task_id=task, session_id=start["session_id"])["disposition"] == "closed"
        assert window.service._dispatcher.list() == ()


@pytest.mark.parametrize("kind", ("refresh", "verify"))
def test_a_sync_tasks_view_read_after_a_restore_runs_in_the_restored_ledger(
    tmp_path: Path, scanned: list[str], kind: str,
) -> None:
    """Its last scan's id belongs to the old ledger and does not stand against the view's."""

    window, backup, task = _synced_and_backup(tmp_path, True)
    with window.service:
        window.finish(task, window.activity(task, window.selected_view(task), "refresh", uuid4().hex))
        window.restore_elsewhere(backup)
        view = window.selected_view(task)
        scanned.clear()
        result = window.finish(task, window.activity(task, view, kind, uuid4().hex))
        assert result["filesystem"] == "completed", result
        assert scanned == ["target"]
