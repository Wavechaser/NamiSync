"""M2-B22: an open desktop beside another process's ledger restore.

The restored ledger gives location id 1 and row id 1 to another folder and
file, or to the same ones again. Every restore here is a real ``namisync
restore`` process on this test's own databases.
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import closing
from dataclasses import replace
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
from threading import Event
from types import SimpleNamespace
from uuid import uuid4

import pytest

import namisync.db.repositories as repositories
import namisync.workflows.inventory as inventory_workflow
import namisync.workflows.runtime as runtime_module
from namisync.core.integrity import IntegrityMode
from namisync.core.session import RunContext, SessionState
from namisync.db.repositories import LedgerRepository
from namisync.interfaces.service import NamiSyncService
from namisync.interfaces.web.bridge import AdmissionGranted, BridgeDispatcher
from namisync.interfaces.web.commands import production_command_specs
from namisync.interfaces.web.drain import TaskRegistry
from namisync.interfaces.web.readiness import CommandPhase, ReadinessContext
from namisync.interfaces.web.slots import FolderSlotTable
from namisync.workflows.runtime import LocalWorkflowRuntime

from _child_process import PROJECT_ROOT, WAIT_SECONDS
from _db_fixtures import snapshot_ledger_instance
from _inventory_fixtures import _wait_for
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
                picker=lambda: None, slots=FolderSlotTable(), service=self.service, registry=self.registry,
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

    def visibility(self) -> list[tuple]:
        """Which rows the ledger holds as missing and acknowledged, and whose they are."""

        with closing(sqlite3.connect(self.ledger)) as connection:
            return list(connection.execute(
                "SELECT inventory.id, location_id, volume_relative_path, rel_path, presence, acknowledged_at "
                "FROM inventory JOIN locations ON locations.id = location_id ORDER BY inventory.id"))

    def change_visibility(
        self, task: str, view: dict[str, object], action: str, command: str,
    ) -> dict[str, object]:
        """Acknowledge or restore every missing row of the view."""

        return self.call(f"{action}_inventory", task_id=task, request_id=view["request_id"],
                         command_id=command, expected_revision=view["view_revision"], node_id=None)

    def rows(self, task: str, view: dict[str, object]) -> dict[str, object]:
        return self.call("get_inventory_window", task_id=task, expected_revision=view["view_revision"],
                         offset=0, limit=256)

    def detail(self, task: str, view: dict[str, object], node: str) -> dict[str, object]:
        return self.call("get_inventory_detail", task_id=task, expected_revision=view["view_revision"],
                         node_id=node)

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

    def spied(scope_token, binding, resolution, *rest):
        folders.append(Path(resolution.root_path).name)
        return register_and_scan(scope_token, binding, resolution, *rest)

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
        if kind != "inventory":
            # The run published nothing, and no reload of the view could.
            assert window.call("open_inventory_view", task_id=task) == {"error": "ledger_restored"}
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


def _reused_ids(tmp_path: Path, hold: Callable[[_Window, str], None]) -> tuple[_Window, Path]:
    """A window whose ledger ``hold`` filled from ``first``, and a backup it filled from ``second``.

    Both ledgers number the location and its rows alike.
    """

    window = _Window(tmp_path)
    for name in ("first", "second"):
        (window.folders[name] / f"{name}.txt").unlink()
    empty = window.backup()
    hold(window, "second")
    backup = window.backup()
    replacement = window.visibility()
    window.restore_elsewhere(empty)
    hold(window, "first")
    assert [(row[:2], row[3]) for row in window.visibility()] == [
        (row[:2], row[3]) for row in replacement]
    assert {Path(row[2]).name for row in replacement} == {"second"}
    return window, backup


_LEAVES = ("a.txt", "b.txt", "c.txt")


def _hold_files(window: _Window, name: str) -> None:
    for leaf in _LEAVES:
        (window.folders[name] / leaf).write_text(f"{name} {leaf}", encoding="utf-8")
    _scan(window, name)


def _hold_missing(window: _Window, name: str) -> None:
    _hold_files(window, name)
    for leaf in _LEAVES:
        (window.folders[name] / leaf).unlink()
    _scan(window, name)


def _hold_acknowledged(window: _Window, name: str) -> None:
    _hold_missing(window, name)
    counts = window.service.change_missing_visibility(
        "acknowledge", 1, whole_location=True, changed_at=datetime.now(timezone.utc))
    assert counts.applied == len(_LEAVES)


def _missing_window(tmp_path: Path, action: str) -> tuple[_Window, Path]:
    """Three missing rows that ``action`` changes, in both ledgers."""

    return _reused_ids(tmp_path, _hold_missing if action == "acknowledge" else _hold_acknowledged)


_ACTIONS = ("acknowledge", "restore")


@pytest.mark.parametrize("action", _ACTIONS)
def test_a_visibility_change_never_reaches_a_row_of_the_replaced_ledger(
    tmp_path: Path, action: str,
) -> None:
    window, backup = _missing_window(tmp_path, action)
    with window.service:
        task, view = window.viewed()
        shown = window.rows(task, view)
        window.restore_elsewhere(backup)
        restored = window.visibility()

        command = uuid4().hex
        # The same command again returns its first outcome.
        replies = [window.change_visibility(task, view, action, command) for _ in range(2)]
        assert window.visibility() == restored
        assert replies == [{"error": "ledger_restored"}] * 2
        # What the view showed stays, as the record of its scan.
        assert window.call("open_inventory_view", task_id=task) == {**view, "disposition": "current"}
        assert window.rows(task, view) == shown

        # The folder chosen again shows the restored ledger, whose rows do change.
        task, view = window.viewed()
        assert view["root_path"] == str(window.folders["second"])
        changed = window.change_visibility(task, view, action, uuid4().hex)
        assert (changed["applied"], changed["disposition"]) == (3, "completed")


@pytest.mark.parametrize("action", _ACTIONS)
@pytest.mark.parametrize("confirmed", (0, 1))
def test_a_restore_during_a_visibility_change_keeps_the_rest_from_the_restored_ledger(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, action: str, confirmed: int,
) -> None:
    """The restore lands after the command's admission and ``confirmed`` of its three rows."""

    window, backup = _missing_window(tmp_path, action)
    with window.service:
        task, view = window.viewed()
        shown = window.rows(task, view)
        change, calls, restored = runtime_module.change_inventory_visibility, [], []

        def restoring(*args, **kwargs):
            if len(calls) == confirmed:
                window.restore_elsewhere(backup)
                restored.extend(window.visibility())
            calls.append(args)
            return change(*args, **kwargs)

        monkeypatch.setattr(runtime_module, "change_inventory_visibility", restoring)
        command = uuid4().hex
        result = window.change_visibility(task, view, action, command)
        assert restored and window.visibility() == restored
        assert result == {
            "task_id": task, "request_id": view["request_id"], "action": action,
            "expected_revision": view["view_revision"], "total": 3, "applied": confirmed,
            "noop": 0, "stale": 0, "conflict": 0, "unresolved_count": 3 - confirmed,
            "disposition": "ledger-replaced", "check_unanswered": False,
        }
        assert window.change_visibility(task, view, action, command) == result
        assert len(calls) == confirmed + 1
        assert window.visibility() == restored
        # The view is not rebuilt from the restored ledger.
        assert window.call("open_inventory_view", task_id=task) == {"error": "ledger_restored"}
        assert window.rows(task, view) == shown


@pytest.mark.parametrize("opened", (True, False))
@pytest.mark.parametrize("after", _AFTER)
def test_an_inventory_view_is_never_built_from_the_replaced_ledger(
    tmp_path: Path, after: str, opened: bool,
) -> None:
    """The restore lands after a scan ended and before the page, on another tab, read it."""

    window, backup = _window_and_backup(tmp_path, after)
    with window.service:
        if opened:
            task, view = window.viewed()
            shown = window.rows(task, view)
            window.finish(task, window.activity(task, view, "refresh", uuid4().hex))
        else:
            task = window.task()
            window.finish(task, window.start_inventory(task, window.choose(window.remembered())))
        window.restore_elsewhere(backup)

        for _ in range(2):
            assert window.call("open_inventory_view", task_id=task) == {"error": "ledger_restored"}
        if opened:
            assert window.rows(task, view) == shown
        else:
            assert window.call("get_inventory_window", task_id=task, expected_revision=0,
                               offset=0, limit=256) == {"error": "task_unavailable"}
        task, view = window.viewed()
        assert view["root_path"] == str(window.folders[after])


def _around(monkeypatch: pytest.MonkeyPatch, name: str, lands: str, restore: Callable[[], None],
            owner=LocalWorkflowRuntime) -> None:
    """Run ``restore`` once, just before or just after the next ``name`` read of ``owner``."""

    read = getattr(owner, name)

    def straddled(*args, **kwargs):
        monkeypatch.setattr(owner, name, read)
        if lands == "before":
            restore()
        rows = read(*args, **kwargs)
        if lands == "after":
            restore()
        return rows

    monkeypatch.setattr(owner, name, straddled)


@pytest.mark.parametrize("lands", ("before", "after"))
@pytest.mark.parametrize("read", ("list_inventory", "read_inventory_row"))
def test_an_inventory_read_in_flight_across_a_restore_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, read: str, lands: str,
) -> None:
    window, backup = _reused_ids(tmp_path, _hold_files)
    with window.service:
        task, view = window.viewed()
        shown = window.rows(task, view)
        node = next(row["node_id"] for row in shown["rows"] if row["row_id"] == "1")
        assert window.detail(task, view, node)["disposition"] == "current"
        if read == "list_inventory":
            window.finish(task, window.activity(task, view, "refresh", uuid4().hex))
        _around(monkeypatch, read, lands, lambda: window.restore_elsewhere(backup))
        # The second read starts after the restore.
        for _ in range(2):
            assert (
                window.call("open_inventory_view", task_id=task) if read == "list_inventory"
                else window.detail(task, view, node)
            ) == {"error": "ledger_restored"}
        assert window.rows(task, view) == shown


@pytest.mark.parametrize("lands", ("earlier", "before", "after"))
def test_a_check_that_recorded_no_scan_never_republishes_the_replaced_ledger(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, scanned: list[str], lands: str,
) -> None:
    """Such a check leaves the earlier scan published, which names the ledger it was read from."""

    window, backup = _reused_ids(tmp_path, _hold_files)
    with window.service:
        task, view = window.viewed()
        shown = window.rows(task, view)["rows"]

        def fail(*_args):
            raise OSError("injected")

        with monkeypatch.context() as failing:
            failing.setattr(inventory_workflow, "_register_and_scan", fail)
            result = window.finish(task, window.activity(task, view, "verify", uuid4().hex))
        assert result["filesystem"] == "failed", result
        if lands == "earlier":
            window.restore_elsewhere(backup)
        else:
            _around(monkeypatch, "list_inventory", lands, lambda: window.restore_elsewhere(backup))
        for _ in range(2):
            assert window.call("open_inventory_view", task_id=task) == {"error": "ledger_restored"}
        restored = window.records(), window.visibility()
        assert window.rows(task, view)["rows"] == shown
        scanned.clear()
        # The page sends the task's current request, whichever publication it shows.
        current = {**view, "request_id": window.registry._tasks[task].request_id}
        for kind in ("refresh", "baseline", "verify", "rebaseline"):
            assert "error" in window.activity(task, current, kind, uuid4().hex), kind
        for action in ("acknowledge", "restore"):
            assert "error" in window.change_visibility(task, current, action, uuid4().hex), action
        assert scanned == []
        assert (window.records(), window.visibility()) == restored

def _refreshed(window: _Window, task: str, name: str) -> dict[str, object]:
    """Refresh this file alone, and return the view that follows."""

    view = window.call("open_inventory_view", task_id=task)
    node = next(node.node_id for node in window.registry._inventory_views[task].projection.nodes
                if node.rel_path == name)
    window.finish(task, window.call(
        "refresh_inventory", task_id=task, request_id=view["request_id"], command_id=uuid4().hex,
        expected_revision=view["view_revision"], node_id=node))
    return window.call("open_inventory_view", task_id=task)


def _bulk_close(window: _Window, task: str) -> str:
    closed = window.call("close_tasks", tasks=[
        {"task_id": task, "session_id": window.registry._tasks[task].session_id}])
    return closed["tasks"][0]["disposition"]


@pytest.mark.parametrize("found_after", (False, True))
@pytest.mark.parametrize("restored_row", ("absent", "acknowledged"))
def test_the_replaced_ledger_never_answers_for_a_file_a_check_found_wrong(
    tmp_path: Path, restored_row: str, found_after: bool,
) -> None:
    """The restored ledger has no row of the mismatched file, or has it acknowledged as missing."""

    window = _Window(tmp_path)
    first, target = window.folders["first"], window.folders["target"]
    file, other = target / "first.txt", target / "other.txt"

    def rewrite(path: Path, text: str) -> None:
        stat = path.stat()
        path.write_text(text, encoding="utf-8")
        os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))

    with window.service:
        other.write_text("other", encoding="utf-8")
        shutil.copy2(other, first / "other.txt")
        if restored_row == "acknowledged":
            shutil.copy2(first / "first.txt", file)
            _scan(window, "target")
            file.unlink()
        _scan(window, "target")
        if restored_row == "acknowledged":
            assert window.service.change_missing_visibility(
                "acknowledge", 1, ("first.txt",), changed_at=datetime.now(timezone.utc)).applied == 1
        backup = window.backup()
        task = window.synced()
        rewrite(file, "xxxxx")
        window.finish(task, window.activity(task, window.selected_view(task), "verify", uuid4().hex))
        assert set(window.registry._tasks[task].unanswered.differing) == {"FIRST.TXT"}

        window.restore_elsewhere(backup)
        # Two views of the restored ledger, so that the second compares its own rows.
        view = _refreshed(window, task, "other.txt")
        assert _bulk_close(window, task) == "kept"
        if found_after:
            view = window.selected_view(task)
            window.finish(task, window.activity(task, view, "baseline", uuid4().hex))
            window.call("open_inventory_view", task_id=task)
            rewrite(other, "wrong")
            view = window.selected_view(task)
            window.finish(task, window.activity(task, view, "verify", uuid4().hex))
            assert "OTHER.TXT" in window.registry._tasks[task].unanswered.differing
            rewrite(other, "other")
        for _ in range(2):
            _refreshed(window, task, "other.txt")
        owed = window.registry._tasks[task].unanswered
        assert "FIRST.TXT" in owed.differing and _bulk_close(window, task) == "kept"

class _Unrecording:
    """Every ledger write of the run fails, so its results are not recorded."""

    def __init__(self, recorder) -> None:
        self._recorder = recorder

    def __getattr__(self, name: str):
        return getattr(self._recorder, name)

    def record_integrity(self, command):
        raise OSError("ledger unwritable")


def _wrap_runner(window: _Window, kind: str, wrap: Callable) -> None:
    runners, mode = window.service._runtime._integrity_deps.runners, IntegrityMode(kind)
    runners[mode] = wrap(runners[mode])


def _items(reply: dict[str, object]) -> dict[str, tuple[str, str]]:
    return {item["row_id"]: (item["result"], item["recording"])
            for item in reply.get("integrity", {"items": ()})["items"]}


@pytest.mark.parametrize("recording", ("ok", "degraded"))
@pytest.mark.parametrize("read", (True, False))
def test_an_integrity_result_never_reaches_a_row_of_the_replaced_ledger(
    tmp_path: Path, recording: str, read: bool,
) -> None:
    """Kept results stay on the rows they were for, read before the restore or not."""

    window, backup = _reused_ids(tmp_path, _hold_files)
    with window.service:
        if recording == "degraded":
            _wrap_runner(window, "baseline", lambda run: lambda selection, context, recorder: run(
                selection, context, _Unrecording(recorder)))
        task, view = window.viewed()
        window.finish(task, window.activity(task, view, "baseline", uuid4().hex))
        if read:
            view = window.call("open_inventory_view", task_id=task)
        shown = window.rows(task, view)
        assert _items(shown) == {row_id: ("baselined", recording) for row_id in ("1", "2", "3")}
        node = next(row["node_id"] for row in shown["rows"] if row["row_id"] == "1")
        window.restore_elsewhere(backup)
        restored = window.records()

        expected = {**view, "disposition": "current"} if read else {"error": "ledger_restored"}
        assert window.call("open_inventory_view", task_id=task) == expected
        # The page sends the task's current request, whichever publication it shows.
        current = {**view, "request_id": window.registry._tasks[task].request_id}
        assert window.activity(task, current, "refresh", uuid4().hex) == {"error": "ledger_restored"}
        assert window.activity(task, current, "verify", uuid4().hex) == {
            "error": "ledger_restored" if read else "task_unavailable"}
        assert window.call("open_inventory_view", task_id=task) == expected
        assert window.detail(task, view, node) == {"error": "ledger_restored"}
        assert window.rows(task, view) == shown
        assert window.records() == restored


@pytest.mark.parametrize("kind", ("inventory", "sync"))
def test_a_paused_runs_results_never_reach_a_row_of_the_replaced_ledger(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str,
) -> None:
    """Paused without its History observer, as with audit degraded, it holds no claim."""

    monkeypatch.setattr(LocalWorkflowRuntime, "audit_observer", lambda _self, _record: None)
    if kind == "inventory":
        window, backup = _reused_ids(tmp_path, _hold_files)
    else:
        window, backup, task = _synced_twice(tmp_path)
    mode = "baseline" if kind == "inventory" else "verify"
    paused, release = Event(), Event()

    def pausing(run):
        def after_first(selection, context, recorder):
            def checkpoint():
                if selection.completed_count == 1:
                    paused.set()
                    assert release.wait(WAIT_SECONDS)
                context.run.checkpoint()
            return run(selection, replace(context, run=RunContext(context.run.emit, checkpoint)), recorder)
        return after_first

    with window.service:
        if kind == "inventory":
            task, view = window.viewed()
        else:
            view = window.selected_view(task)
        _wrap_runner(window, mode, pausing)
        try:
            start = window.activity(task, view, mode, uuid4().hex)
            assert paused.wait(WAIT_SECONDS), start
            assert window.call("control_integrity", task_id=task, session_id=start["session_id"],
                               action="pause")["accepted"]
        finally:
            release.set()
        _wait_for(window.service._dispatcher, start["session_id"], SessionState.PAUSED)
        shown = window.rows(task, view)
        assert len(_items(shown)) == 1
        window.restore_elsewhere(backup)
        restored = window.records()
        assert window.rows(task, view) == shown

        assert window.call("control_integrity", task_id=task, session_id=start["session_id"],
                           action="resume")["accepted"]
        result = window.finish(task, start)
        assert result["filesystem"] == "failed" and "was paused, so it cannot resume" in result["error"]
        assert window.records() == restored
        reopened = window.call("open_inventory_view", task_id=task)
        if kind == "inventory":
            assert reopened == {"error": "ledger_restored"}
            assert _items(window.rows(task, view)) == _items(shown)
        else:
            assert reopened["disposition"] == "opened"
            assert "integrity" not in window.rows(task, reopened)


def _synced_twice(tmp_path: Path) -> tuple[_Window, Path, str]:
    """A synced task, and a backup in which its target's folder and files have the same ids."""

    window = _Window(tmp_path)
    for leaf in _LEAVES:
        (window.folders["first"] / leaf).write_text(leaf, encoding="utf-8")
    empty = window.backup()
    window.synced()
    backup = window.backup()
    replacement = window.visibility()
    for copied in window.folders["target"].iterdir():
        if copied.is_file():
            copied.unlink()
    window.restore_elsewhere(empty)
    task = window.synced()
    assert window.visibility() == replacement
    return window, backup, task


@pytest.mark.parametrize("read", (True, False))
def test_a_sync_tasks_view_of_the_restored_ledger_keeps_nothing_of_the_replaced_one(
    tmp_path: Path, read: bool, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Its target is looked up by path, so its view may be read anew, as the restored ledger's."""

    mounts = []
    prepare = LocalWorkflowRuntime.prepare_verify

    def observe_mount(runtime, request):
        mounts.append(request.selected_mount)
        return prepare(runtime, request)

    monkeypatch.setattr(LocalWorkflowRuntime, "prepare_verify", observe_mount)
    window, backup, task = _synced_twice(tmp_path)
    with window.service:
        view = window.selected_view(task)
        finished = window.activity(task, view, "verify", uuid4().hex)
        window.finish(task, finished)
        if read:
            view = window.call("open_inventory_view", task_id=task)
            assert view["scan_request_id"] == finished["request_id"]
            # A second run, so that the view is read again.
            finished = window.activity(task, view, "verify", uuid4().hex)
            window.finish(task, finished)
        assert len(_items(window.rows(task, view))) == view["selected_file_count"] == 4
        window.restore_elsewhere(backup)

        view = window.call("open_inventory_view", task_id=task)
        assert view["disposition"] == "opened"
        # Neither the old run's results, its scan's facts nor the old selection.
        shown = window.rows(task, view)
        assert "integrity" not in shown
        node = next(row["node_id"] for row in shown["rows"] if row["row_id"] is not None)
        assert "integrity" not in window.detail(task, view, node)
        assert (view["scan_request_id"], view["recall"], view["selected_file_count"]) == (None, None, 0)
        assert window.call(
            "get_inventory_anchor", task_id=task, session_id=finished["session_id"],
            expected_revision=view["view_revision"], item_id=f"{view['location_id']}:1",
        )["disposition"] == "conflict"

        # A run on it is the restored ledger's own.
        view = window.selected_view(task)
        window.finish(task, window.activity(task, view, "verify", uuid4().hex))
        # Same location id and drive. Only the intervening run on the
        # original ledger may carry the previous scan's mount.
        assert mounts[0] is mounts[-1] is None
        if read:
            assert len(mounts) == 3 and mounts[1]
        else:
            assert len(mounts) == 2
        view = window.call("open_inventory_view", task_id=task)
        assert len(_items(window.rows(task, view))) == 4


@pytest.mark.parametrize("owner, step, lands", (
    (LedgerRepository, "find_location", "before"),
    (LedgerRepository, "find_location", "after"),
    (repositories, "ledger_instance_id", "after"),
    (LedgerRepository, "get_inventory", "before"),
))
def test_a_sync_tasks_view_names_the_ledger_its_rows_were_read_from(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, owner, step: str, lands: str,
) -> None:
    """A restore at any step of the target's read never gives one ledger's rows the other's stamp.

    Only the restore's moment is injected: the read's own steps and a real child restore run.
    """

    window, backup, task = _synced_twice(tmp_path)
    with window.service:
        ledgers = {snapshot_ledger_instance(window.ledger): window.records()}
        _around(monkeypatch, step, lands, lambda: window.restore_elsewhere(backup), owner=owner)
        view = window.call("open_inventory_view", task_id=task)
        ledgers[snapshot_ledger_instance(window.ledger)] = window.records()
        assert view["disposition"] == "opened" and len(ledgers) == 2

        def observed(records) -> dict[str, datetime]:
            return {str(record[0]): datetime.fromisoformat(record[3]) for record in records
                    if len(record) == 5 and str(record[1]) == view["location_id"]}

        state = window.registry._inventory_views[task]
        shown = {node.row.row_id: node.row.last_observed_at
                 for node in state.projection.nodes if node.row is not None}
        old, new = map(observed, ledgers.values())
        assert old.keys() == new.keys() and not set(old.items()) & set(new.items())
        assert shown == observed(ledgers[state.ledger_instance])
        # Once its first lookup ran, the whole read is the old ledger's: its location id is too.
        begun = (step, lands) != ("find_location", "before")
        assert state.ledger_instance == list(ledgers)[0 if begun else 1]

@pytest.mark.parametrize("target_known", (True, False))
def test_a_sync_tasks_visibility_change_never_reaches_the_replaced_ledger(
    tmp_path: Path, target_known: bool,
) -> None:
    window = _Window(tmp_path)
    with window.service:
        backup = window.backup()
        task = window.synced()
        (window.folders["target"] / "first.txt").unlink()
        window.finish(task, window.activity(task, window.selected_view(task), "refresh", uuid4().hex))
        view = window.call("open_inventory_view", task_id=task)
        if target_known:
            backup = window.backup()
        window.restore_elsewhere(backup)
        restored = window.visibility()
        assert window.change_visibility(task, view, "acknowledge", uuid4().hex) == {
            "error": "ledger_restored"}
        assert window.visibility() == restored


def test_a_sync_tasks_view_says_why_the_restored_ledger_has_none(tmp_path: Path) -> None:
    window = _Window(tmp_path)
    with window.service:
        backup = window.backup()
        task = window.synced()
        view = window.selected_view(task)
        window.finish(task, window.activity(task, view, "refresh", uuid4().hex))
        shown = window.rows(task, view)
        window.restore_elsewhere(backup)
        for _ in range(2):
            assert window.call("open_inventory_view", task_id=task) == {"error": "ledger_restored"}
        assert window.rows(task, view) == shown
