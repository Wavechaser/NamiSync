"""M2-B9b: a new task started in place of a finished one, from the desktop command down."""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import fields, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Barrier, Event, Lock, Thread
from time import monotonic, sleep
from types import SimpleNamespace

import pytest

from namisync.core.evidence import RecordingStatus
from namisync.core.events import ItemOutcome
from namisync.core.preflight import Refusal, RefusalCode, Verdict
from namisync.core.recovery import RecoveryRefused, RecoveryUncertain
from namisync.core.session import RunContext
from namisync.db.claims import acquire_database_claim, hold_maintenance_claims
from namisync.dispatcher import SessionCleanupPending
from namisync.interfaces.service import DesktopExit, NamiSyncService
from namisync.interfaces.task_lifecycle import TASK_EFFECT_CAPACITY
from namisync.interfaces.task_port import (
    TaskAdmissionBusyError, TaskDatabaseMaintenanceError, TaskPredecessorView, TaskUnavailableError,
)
from namisync.interfaces.web.bridge import AdmissionGranted, BridgeDispatcher
from namisync.interfaces.web.commands import production_command_specs
from namisync.interfaces.web.drain import TaskRegistry
from namisync.interfaces.web.readiness import CommandPhase, ReadinessContext
from namisync.interfaces.web.slots import FolderSlotTable
from namisync.modules.scanner import WalkingScanner
from namisync.workflows import LocationCandidate

from _db_fixtures import FakeClock
from tests.interfaces.web._drain_fixtures import (
    SETUP_OPTIONS, _open_saved_tasks, _release_terminal, _start, _wait_terminal_snapshot,
)


WAIT_SECONDS = 20.0
OPTIONS = replace(SETUP_OPTIONS, filters=("*.tmp",), deletion_policy="additive", trash_on_update=False)


class _Gate:
    """Holds the next pass through a step until the test lets it go."""

    def __init__(self) -> None:
        self.entered, self.go = Event(), Event()

    def __call__(self) -> None:
        self.entered.set()
        assert self.go.wait(WAIT_SECONDS)


class _FailingHistory:
    """History that loses every event of a session but still settles it."""

    def __init__(self, observer) -> None:
        self._observer = observer

    def on_event(self, _envelope) -> RecordingStatus:
        raise OSError("history write failed")

    def __getattr__(self, name: str):
        return getattr(self._observer, name)


class _Desktop:
    """The desktop's host side over real databases, driven through its bridge."""

    def __init__(self, folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.source, self.target = folder / "source", folder / "target"
        self.source.mkdir()
        self.target.mkdir()
        for name in ("a.txt", "b.txt"):
            (self.source / name).write_text(name, encoding="utf-8")
        self.ledger, self.history = folder / "ledger.db", folder / "history.db"
        self.ids = iter(f"{index:032x}" for index in range(0x1000, 0x100000))
        # What the next scans do before they scan; the runtime takes its scanner here.
        self.before_scan: Callable[[], None] = lambda: None
        scan = WalkingScanner.scan

        def scanned(*args, **kwargs):
            self.before_scan()
            return scan(*args, **kwargs)

        monkeypatch.setattr(WalkingScanner, "scan", scanned)
        self.open()

    def open(self):
        self.service = NamiSyncService(self.ledger, self.history)
        self.service.initialize_database_contracts()
        self.registry = TaskRegistry(self.service)
        self.lifecycle = self.service._lifecycle
        self.runtime = self.service._runtime
        # The session kinds whose History now fails.
        self.degraded: set[str] = set()
        history = self.service._dispatcher._audit_factory

        def audit(record):
            observer = history(record)
            return _FailingHistory(observer) if record.kind in self.degraded else observer

        self.service._dispatcher._audit_factory = audit
        self.slots = FolderSlotTable()
        self.bridge = BridgeDispatcher(
            document=SimpleNamespace(require_trusted=lambda: None),
            commands=production_command_specs(
                picker=lambda: None, slots=self.slots, service=self.service, registry=self.registry, cosmetics=object(),
                shell_ready=lambda _generation: None, readiness_echo=lambda _generation, _challenge: False,
            ),
            admit=lambda _name: AdmissionGranted(ReadinessContext(CommandPhase.OPEN, 7)),
        )

    def request(self, command: str, payload: object) -> dict[str, object]:
        return self.bridge.dispatch(json.dumps({
            "schema_version": 1, "request_id": "a1" * 16, "command": command, "payload": payload,
        }))

    def call(self, command: str, payload: object) -> dict[str, object]:
        response = self.request(command, payload)
        return response["result"] if response["ok"] else {"error": response["error"]["code"]}

    def begin_plan(self):
        return _start(self.registry, next(self.ids), source=str(self.source), target=str(self.target),
                      options=OPTIONS)

    def begin_scan(self):
        shell = self.registry.create_task_shell(next(self.ids))
        return self.registry.start_setup_inventory(
            shell.task_id, LocationCandidate.literal(str(self.source)),
            command_id=next(self.ids), wire_intent=("start-inventory", shell.task_id))

    def begin_execution(self, plan):
        return self.registry.start_execution(
            plan.task_id, request_id=plan.request_id, expected_revision=0, destructive_acknowledged=False,
            command_id=next(self.ids), wire_intent=("execute", plan.task_id))

    def begin_integrity(self, start, mode: str = "baseline"):
        view = self.call("open_inventory_view", {"task_id": start.task_id})
        view = self.call("set_inventory_selection", {
            "task_id": start.task_id, "request_id": view["request_id"],
            "expected_revision": view["view_revision"], "node_id": None, "selected": True})
        return self.registry.start_inventory_integrity(
            start.task_id, start.request_id, expected_revision=view["view_revision"], mode=mode,
            accept_current_evidence=False, scope="selected", command_id=next(self.ids), wire_intent=(mode,))

    def begin_refresh(self, start):
        view = self.call("open_inventory_view", {"task_id": start.task_id})
        return self.registry.refresh_inventory(
            start.task_id, view["request_id"], expected_revision=view["view_revision"], node_id=None,
            command_id=next(self.ids), wire_intent=("refresh", start.task_id))

    def ended(self, start) -> str:
        """The session's outcome, once the page released it as a finished one."""

        state = _wait_terminal_snapshot(self.registry, start.task_id, start.session_id)["session_state"]
        _release_terminal(self.registry, start.task_id, start.session_id)
        return state

    def planned(self):
        start = self.begin_plan()
        assert self.ended(start) == "completed"
        return start

    def scanned(self):
        start = self.begin_scan()
        assert self.ended(start) == "completed"
        return start

    def executed(self):
        execution = self.begin_execution(self.planned())
        assert self.ended(execution) == "completed"
        return execution

    def deselect(self, start) -> None:
        """Deselect every item of the plan, as the user would."""

        view = self.call("open_plan_view", {"task_id": start.task_id})
        changed = self.call("mutate_plan_scope", {
            "task_id": start.task_id, "command_id": next(self.ids),
            "expected_view_revision": view["view_revision"],
            "expected_selection_revision": view["selection_revision"], "selected": False})
        assert changed["disposition"] == "applied"

    def reselect(self, start) -> None:
        view = self.call("open_plan_view", {"task_id": start.task_id})
        changed = self.call("mutate_plan_scope", {
            "task_id": start.task_id, "command_id": next(self.ids),
            "expected_view_revision": view["view_revision"],
            "expected_selection_revision": view["selection_revision"], "selected": True})
        assert changed["disposition"] == "applied"

    def draft(self, start) -> dict[str, object]:
        """The Setup an edited draft would send, with nothing edited."""

        setup = self.call("edit_setup", {"task_id": start.task_id})
        if setup["root"] is not None:
            return {"root_id": setup["root"]["choice_id"]}
        return {"source_id": setup["source"]["choice_id"], "target_id": setup["target"]["choice_id"],
                "options": setup["options"]}

    def payload(self, start, **changes: object) -> dict[str, object]:
        return {"command_id": next(self.ids), "task_id": start.task_id, "session_id": start.session_id,
                "setup": None, "accept_loss": False, **changes}

    def replace(self, start, **changes: object):
        result = self.call("replace_task", self.payload(start, **changes))
        return result if "error" in result or "disposition" in result else SimpleNamespace(**result)

    def route(self, start):
        """The route a replacement would fix now, its reservation left out."""

        with self.registry._condition:
            task = self.registry._tasks[start.task_id]
            with task.condition:
                return self.registry._replaceable_locked(task, start.session_id, None)

    def listed(self) -> dict[str, object]:
        return {task.task_id: task for task in self.registry.list_tasks().tasks}

    def close(self, start) -> str:
        return self.registry.request_task_close(start.task_id, start.session_id).disposition

    def fill(self, occupied: int) -> list[str]:
        """Blank tasks up to this many occupied slots."""

        return [self.registry.create_task_shell(next(self.ids)).task_id
                for _ in range(occupied - self.occupied())]

    def occupied(self) -> int:
        return len(self.lifecycle._tasks) + len(self.lifecycle._retired_slots)

    def facts(self, start) -> tuple[object, ...]:
        """Everything a refused replacement must leave as it was."""

        task, lifecycle = self.registry._tasks[start.task_id], self.lifecycle
        plan = task.plan_request_id
        return (
            self.registry.list_tasks(),
            None if plan is None else (self.service.preview_selection(plan), self.runtime.get_plan(plan)),
            # Worded now: these objects change in place.
            *(repr(value) for value in (
                task, lifecycle._tasks, lifecycle._sessions, lifecycle._start_receipts, lifecycle._retired_slots,
                lifecycle._admissions, lifecycle._plans, self.service._dispatcher._leases,
                self.registry._start_responses, self.registry._provisional, self.registry._close_receipts,
            )),
            self.service.list_history(),
        )


@pytest.fixture
def desktop(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    value = _Desktop(tmp_path, monkeypatch)
    try:
        yield value
    finally:
        value.registry.begin_close()
        value.service.close()


@pytest.fixture
def durable(desktop):
    desktop.store = _open_saved_tasks(desktop.service, desktop.registry, desktop.ledger.with_name("recovery.db"))
    return desktop


def _reopen(desktop):
    desktop.registry.begin_close()
    desktop.service.close()
    desktop.open()
    desktop.store = _open_saved_tasks(desktop.service, desktop.registry, desktop.ledger.with_name("recovery.db"))


def _assert_related_runs(service, *runs):
    tokens = [None, *(run.request_id for run in runs), None]
    for index, run in enumerate(runs, start=1):
        detail = service.get_history_summary(run.request_id)
        assert detail.earlier_related_run == tokens[index - 1]
        assert detail.later_related_run == tokens[index + 1]


def test_related_runs_cross_an_unexecuted_replacement_and_survive_losing_saved_tasks(durable):
    d = durable
    first = d.executed()
    (d.source / "independent.txt").write_text("second")
    again = _then(d, d.registry.start_plan_again(
        first.task_id, source_mount=None, target_mount=None,
        command_id=next(d.ids), wire_intent=("plan-again", first.task_id),
    ))
    independent = _then(d, d.begin_execution(again))
    refresh = _then(d, d.begin_refresh(first))
    middle = _then(d, d.replace(refresh))
    _reopen(d)
    (d.source / "third.txt").write_text("third")
    last = _then(d, d.replace(middle))
    assert d.listed()[last.task_id].predecessor == TaskPredecessorView(middle.task_id, first.request_id, None)
    final = _then(d, d.begin_execution(last))
    assert d.close(final) == "closed"
    # The independent task is still saved when the recovery image is lost.
    d.registry.begin_close()
    assert d.service.close().complete
    d.store.path.rename(d.store.path.with_suffix(".lost"))
    _reopen(d)
    assert not d.listed()
    assert {row.run_token for row in d.service.list_history()} == {
        first.request_id, independent.request_id, refresh.request_id, final.request_id,
    }
    _assert_related_runs(d.service, first, refresh, final)
    _assert_related_runs(d.service, independent)


def test_a_refused_inventory_replacement_opens_history_but_creates_no_link(durable, monkeypatch):
    d = durable
    scan = d.scanned()
    refresh = _then(d, d.begin_refresh(scan))
    check = _then(d, d.begin_integrity(refresh))
    opened = []
    audit = d.service._dispatcher._audit_factory

    def observe(record):
        observer = audit(record)
        opened.append(record.checkpoint.request_id)
        return observer

    with monkeypatch.context() as patch:
        patch.setattr(d.service._dispatcher, "_audit_factory", observe)
        patch.setattr(d.store, "_commit", _save_fails)
        assert d.replace(check) == {"error": "save_refused"}
    refused, = opened
    with pytest.raises(KeyError):
        d.service.get_history_summary(refused)
    _assert_related_runs(d.service, scan, refresh, check)
    other = d.scanned()
    child = _then(d, d.replace(check))
    assert d.close(child) == d.close(other) == "closed"
    assert not d.store.read()
    _assert_related_runs(d.service, scan, refresh, check, child)
    _assert_related_runs(d.service, other)


@pytest.mark.parametrize("changed", [False, True])
def test_restored_planning_starts_from_defaults_without_an_old_selection(durable, monkeypatch, changed):
    d = durable
    plan = d.planned()
    before = d.store.read()
    with monkeypatch.context() as patch:
        patch.setattr(d.store, "commit", lambda *_: pytest.fail("selection saved"))
        d.deselect(plan)
    if changed:
        (d.source / "fresh.txt").write_text("new")
    _reopen(d)
    assert d.occupied() == 1 and not d.lifecycle._sessions and not d.lifecycle._plans
    summary, = d.call("list_tasks", {})["tasks"]
    assert summary["restore_state"] == "ready" and summary["prior_session_id"] == plan.session_id
    assert d.replace(plan, session_id="f" * 32) == {"error": "task_unavailable"}
    with monkeypatch.context() as patch:
        patch.setattr(d.store, "_commit", _save_fails)
        assert d.replace(plan) == {"error": "save_refused"}
    assert d.store.read() == before and d.occupied() == 1
    assert not d.service._dispatcher.list()
    payload = d.payload(plan)
    child = d.call("replace_task", payload)
    assert d.call("replace_task", payload) == child
    fresh = SimpleNamespace(**child)
    assert d.ended(fresh) == "completed"
    assert list(d.listed()) == [fresh.task_id]
    assert d.runtime.recovered_options(d.store.read()[0]) == OPTIONS
    assert fresh.request_id != plan.request_id
    preview = d.service.preview_selection(fresh.request_id)
    assert preview.revision == 0 and preview.state == "reviewing"
    assert len(preview.selected_operation_ids) == (3 if changed else 2)
    assert not d.service._plan_selections[fresh.request_id].user_deselected
    assert not list(d.target.iterdir())


def test_only_the_live_plan_blocks_ledger_replacement(durable):
    d = durable
    backup = next(b.path for b in d.service.backup_databases().backups if b.role == "ledger")
    plan = d.planned()
    assert d.service.restore_database("ledger", backup).contract.reason == "tasks"
    _reopen(d)
    assert d.listed()[plan.task_id].restore_state == "ready"
    assert d.service.restore_database("ledger", backup).restore is not None
    fresh = _then(d, d.replace(plan))
    assert fresh.request_id != plan.request_id and not list(d.target.iterdir())


def test_restored_sync_after_an_inventory_refresh_plans_instead_of_scanning(durable):
    d = durable
    execution = d.executed()
    scan = _then(d, d.begin_refresh(execution))
    _reopen(d)
    assert d.listed()[scan.task_id].task_kind == "sync-plan"
    fresh = _then(d, d.replace(scan, setup=d.draft(scan)))
    row = d.listed()[fresh.task_id]
    assert row.session_kind == "sync-plan" and row.predecessor.run_token == execution.request_id
    assert d.runtime.recovered_options(d.store.read()[0]) == OPTIONS


@pytest.mark.parametrize("scope,path", [("item", "a.txt"), ("folder", "nested")])
def test_reopened_inventory_uses_the_whole_folder_after_a_narrow_refresh(durable, scope, path):
    from namisync.core.pathing import normalize_relative_path

    d = durable
    (d.source / "nested").mkdir()
    (d.source / "nested" / "third.txt").write_text("third")
    scan = d.scanned()
    view = d.registry.open_inventory_view(scan.task_id)
    projection = d.registry._inventory_views[scan.task_id].projection
    node = projection.nodes[projection.position_by_path_key[normalize_relative_path(path)]]
    narrow = _then(d, d.registry.refresh_inventory(
        scan.task_id, scan.request_id, expected_revision=view["view_revision"], node_id=node.node_id,
        command_id=next(d.ids), wire_intent=("refresh", node.node_id),
    ))
    assert d.registry.open_inventory_view(scan.task_id)["scan_scope"] == {"kind": scope, "path": path}
    _reopen(d)
    assert not d.service._dispatcher.list()
    (d.source / "outside.txt").write_text("added since restart")
    fresh = _then(d, d.replace(narrow))
    view = d.registry.open_inventory_view(fresh.task_id)
    assert view["scan_scope"] == {"kind": "location", "path": None}
    assert view["selected_file_count"] == 4


def test_reopened_rail_preserves_reverse_starts_and_the_last_replacement_slot(durable):
    d = durable
    first, second = d.fill(2)
    tasks = []
    for task_id in (second, first):
        scan = _degraded(d, "inventory", lambda: d.registry.start_setup_inventory(
            task_id, LocationCandidate.literal(str(d.source)),
            command_id=next(d.ids), wire_intent=("scan", task_id),
        ))
        tasks.append(_then(d, scan))
    _reopen(d)
    assert list(d.listed()) == [first, second]
    with pytest.raises(TaskUnavailableError):
        d.registry.start_setup_inventory(
            first, LocationCandidate.literal(str(d.source)), command_id=next(d.ids), wire_intent=("scan", first),
        )
    d.fill(TASK_EFFECT_CAPACITY - 1)
    assert d.call("create_task", {"command_id": next(d.ids)}) == {"error": "task_slot_reserved"}
    child = _then(d, d.replace(tasks[1]))
    assert d.occupied() == TASK_EFFECT_CAPACITY
    assert d.replace(tasks[0]) == {"error": "task_capacity"}
    _reopen(d)
    assert list(d.listed()) == [first, child.task_id, second]
    assert d.listed()[child.task_id].predecessor == TaskPredecessorView(first, tasks[1].request_id, "audit-degraded")
    assert d.replace(tasks[1]) == {"error": "task_unavailable"}
    assert d.registry.request_task_close(child.task_id, None).disposition == "closed"
    assert d.ended(d.replace(tasks[1])) == "completed"


@pytest.mark.parametrize("change", [
    {"request_id": "a" * 32}, {"session_id": "b" * 32}, {"kind": "verify"},
    {"ledger_instance_id": "c" * 32}, "unreadable",
])
def test_contradictory_or_unreadable_history_blocks_edit_and_retry(durable, monkeypatch, change):
    from namisync.db.history import HistoryRepository

    d = durable
    scan = d.begin_scan()
    with monkeypatch.context() as patch:
        patch.setattr(d.store, "_commit", _save_fails)
        assert d.ended(scan) == "completed"
    old = d.store.read()
    if change == "unreadable":
        def busy(*args):
            raise OSError("read failed")
        monkeypatch.setattr(HistoryRepository, "read_attempts", busy)
    else:
        d.store.commit(old, (replace(old[0], **change),))
    _reopen(d)
    assert d.listed()[scan.task_id].restore_state == "unknown"
    assert d.call("edit_setup", {"task_id": scan.task_id}) == {"error": "task_unavailable"}
    assert d.replace(scan, session_id=d.store.read()[0].session_id) == {"error": "task_unavailable"}
    assert not d.service._dispatcher.list()
    assert d.registry.request_task_close(scan.task_id, None).disposition == "closed"
    assert not d.store.read()


@pytest.mark.parametrize("legacy", [True, False])
def test_late_terminal_after_failed_release_uses_admission_stamp_and_its_own_run(durable, monkeypatch, legacy):
    d = durable
    scan = d.scanned()
    check = d.begin_integrity(scan)
    # The first start now has its own mandatory save. Fail only the terminal release.
    _wait_terminal_snapshot(d.registry, check.task_id, check.session_id)
    before = d.store.read()
    assert before[0].last_run == scan.request_id
    assert before[0].ledger_instance_id == d.service.read_ledger_instance()
    with monkeypatch.context() as patch:
        patch.setattr(d.store, "_commit", _save_fails)
        assert d.ended(check) == "completed"
    if legacy:
        d.store.commit(before, (replace(before[0], ledger_instance_id=None),))
    old = d.store.read()
    _reopen(d)
    assert d.store.read() == old
    assert d.listed()[scan.task_id].restore_state == "ready"
    child = _then(d, d.replace(check))
    assert d.listed()[child.task_id].predecessor.run_token == check.request_id
    _reopen(d)
    assert d.listed()[child.task_id].predecessor.run_token == check.request_id


def test_failed_release_after_degraded_scan_and_canceled_refresh_preserves_predecessor(durable, monkeypatch):
    d = durable
    scan = _then(d, _degraded(d, "inventory", d.begin_scan))
    before = d.store.read()
    def fail_release():
        started = d.begin_refresh(scan)
        monkeypatch.setattr(d.store, "_commit", _save_fails)
        return started

    canceled = _stopped(d, fail_release)
    saved, = d.store.read()
    assert saved.unresolved and saved.degraded and saved.last_run == before[0].last_run == scan.request_id
    _reopen(d)
    assert d.listed()[scan.task_id].restore_state == "ready"
    child = _then(d, d.replace(canceled))
    _reopen(d)
    parent = d.listed()[child.task_id].predecessor
    assert parent.kept == "audit-degraded" and parent.run_token == scan.request_id


@pytest.mark.parametrize("role", ["history", "ledger"])
def test_reopen_after_database_restore_uses_attempt_not_prior_run_or_current_ledger(durable, monkeypatch, role):
    d = durable
    execution = d.executed()
    backup = next(b.path for b in d.service.backup_databases().backups if b.role == role)
    scan = d.begin_refresh(execution)
    with monkeypatch.context() as patch:
        patch.setattr(d.store, "_commit", _save_fails)
        assert d.ended(scan) == "completed"
    old, = d.store.read()
    assert old.unresolved and old.request_id == scan.request_id and old.last_run == execution.request_id
    d.registry.begin_close()
    assert d.service.close().complete
    with NamiSyncService(d.ledger, d.history) as service:
        assert service.restore_database(role, backup).contract.state == "ready"
    _reopen(d)
    assert not d.service._dispatcher.list()
    task = d.listed()[scan.task_id]
    if role == "history":
        assert task.restore_state == "interrupted"
        assert not any(run.run_token == scan.request_id for run in d.service.list_history())
    else:
        assert old.ledger_instance_id != d.service.read_ledger_instance()
        assert task.restore_state == "ready"
    assert task.task_kind == "sync-plan" and d.draft(scan)["options"]
    child = _then(d, d.replace(scan))
    assert d.listed()[child.task_id].session_kind == "sync-plan"
    assert child.session_id != scan.session_id and child.request_id != execution.request_id
    _reopen(d)
    predecessor = d.listed()[child.task_id].predecessor
    assert predecessor.run_token == execution.request_id
    assert predecessor.kept == ("audit-degraded" if role == "history" else None)


@pytest.mark.parametrize("earlier_refresh", [False, True, "legacy"])
def test_cold_sync_after_unrun_execution_links_the_latest_scan(durable, monkeypatch, earlier_refresh):
    d = durable
    d.executed()
    (d.source / "new.txt").write_text("later")
    plan = d.planned()
    with _folders_busy(d) as blocker:
        prior = _unrun(d, plan, "queued")
        assert d.ended(prior) == "canceled"
    assert d.ended(blocker) == "completed"
    if earlier_refresh:
        prior = _then(d, d.begin_refresh(prior))
    scan = d.begin_refresh(prior)
    with monkeypatch.context() as patch:
        patch.setattr(d.store, "_commit", _save_fails)
        assert d.ended(scan) == "completed"
    assert d.route(scan).run_token == scan.request_id
    if earlier_refresh == "legacy":
        saved = d.store.read()
        d.store.commit(saved, tuple(
            replace(row, ledger_instance_id=None) if row.task_id == plan.task_id else row for row in saved
        ))
    _reopen(d)
    child = _then(d, d.replace(scan))
    assert d.listed()[child.task_id].predecessor.run_token == scan.request_id


def test_reopened_held_check_keeps_execution_as_previous_run(durable):
    from tests.interfaces.web._drain_fixtures import _queue_blocked

    d = durable
    execution = d.executed()
    with _queue_blocked(d.service):
        check = d.begin_integrity(execution, "verify")
        assert d.registry.control_all_tasks("pause").held == 1
    _reopen(d)
    view = d.registry.open_inventory_view(check.task_id)
    revision = view["view_revision"]
    window = d.registry.get_inventory_window(check.task_id, expected_revision=revision, offset=0, limit=32)
    row = window["rows"][0]
    subject = d.registry.shell_paths("inventory", check.task_id, view["request_id"], revision, row["node_id"])
    assert subject["item"].check() == ("present", str(d.target / row["display"]))
    assert d.registry.control_all_tasks("resume").resumed == 1
    assert d.ended(check) == "completed"
    assert d.store.read()[0].last_run == execution.request_id
    _reopen(d)
    child = _then(d, d.replace(check))
    assert d.listed()[child.task_id].predecessor.run_token == execution.request_id
    _assert_related_runs(d.service, execution, check)


def test_close_waits_for_the_reopened_replacement_and_reuses_its_receipt(durable):
    d = durable
    old = d.planned()
    _reopen(d)
    finish = _held_replacement(d, d.payload(old))
    thread, join = _later(lambda: d.registry.request_task_close(old.task_id, None))
    thread.join(0.1)
    waiting = thread.is_alive()
    child = SimpleNamespace(**finish())
    assert waiting and join().disposition == "closed"
    assert d.ended(child) == "completed"
    assert list(d.listed()) == [child.task_id]


def test_failed_cleanup_of_a_reopened_predecessor_stays_close_only(durable, monkeypatch):
    d = durable
    old = d.planned()
    _reopen(d)
    with monkeypatch.context() as patch:
        patch.setattr(d.service._recovery, "retire", lambda *_args, **_kwargs: _save_fails())
        child = _then(d, d.replace(old))
    for _ in range(2):
        assert d.listed()[old.task_id].restore_state == "close-only"
        assert d.listed()[child.task_id].predecessor.kept == "close-failed"
        assert d.replace(old) == {"error": "task_unavailable"}
        _reopen(d)
    assert d.registry.request_task_close(old.task_id, None).disposition == "closed"
    assert d.listed()[child.task_id].predecessor.kept is None


def _save_fails(*args):
    raise OSError("full")


@pytest.mark.parametrize("role", ["ledger", "history"])
def test_recovery_admission_names_maintenance_and_preserves_the_plan(durable, role):
    d = durable
    plan = d.planned()
    before = d.store.read()
    with acquire_database_claim(getattr(d, role), exclusive=True):
        assert d.replace(plan) == {"error": "database_maintenance"}
        assert d.call("start_execution", {
            "task_id": plan.task_id, "request_id": plan.request_id, "command_id": next(d.ids),
            "expected_revision": 0, "destructive_acknowledged": False,
        }) == {"error": "database_maintenance"}
        assert d.store.read() == before
    assert d.service.preview_selection(plan.request_id).state == "reviewing"
    assert d.ended(d.replace(plan)) == "completed"


@pytest.mark.parametrize("bulk", [False, True])
def test_refused_close_leaves_the_saved_task_usable(durable, monkeypatch, bulk):
    d = durable
    plan = d.executed() if bulk else d.planned()
    before = d.store.read()
    with monkeypatch.context() as patch:
        patch.setattr(d.store, "_commit", _save_fails)
        if bulk:
            result = d.registry.close_tasks(((plan.task_id, plan.session_id),))
            assert result.tasks[0].disposition == "save_refused"
        else:
            with pytest.raises(RecoveryRefused):
                d.close(plan)
        assert d.store.read() == before
    assert d.draft(plan)["options"] is not None
    assert d.ended(d.replace(plan) if bulk else d.begin_execution(plan)) == "completed"


@pytest.mark.parametrize("bulk", [False, True])
def test_unconfirmed_close_keeps_the_task_blocked_and_reports_uncertainty(durable, monkeypatch, bulk):
    d = durable
    task = d.executed()
    identity = {"task_id": task.task_id, "session_id": task.session_id}

    def uncertain(*args):
        raise RecoveryUncertain("offline")

    monkeypatch.setattr(d.store, "commit", uncertain)
    if bulk:
        assert d.call("close_tasks", {"tasks": [identity]}) == {
            "tasks": [{**identity, "disposition": "save_uncertain"}],
        }
    else:
        assert d.call("close_task", identity) == {"error": "save_uncertain"}
    assert task.task_id in d.listed()
    assert "error" in d.call("edit_setup", {"task_id": task.task_id})


def test_saved_rail_reserves_plan_again_before_late_publication(durable, monkeypatch):
    d = durable
    first, second = d.planned(), d.planned()
    blank, = d.fill(3)
    gate, submit = _Gate(), d.service._dispatcher.submit

    def held(*args, **kwargs):
        result = submit(*args, **kwargs)
        if not gate.entered.is_set():
            gate()
        return result

    def again(plan):
        return d.registry.start_plan_again(
            plan.task_id, source_mount=None, target_mount=None,
            command_id=next(d.ids), wire_intent=("plan-again", plan.task_id),
        )

    monkeypatch.setattr(d.service._dispatcher, "submit", held)
    _, join = _later(lambda: again(first))
    try:
        assert gate.entered.wait(WAIT_SECONDS)
        scan = d.registry.start_setup_inventory(
            blank, LocationCandidate.literal(str(d.source)),
            command_id=next(d.ids), wire_intent=("start-inventory", blank),
        )
        assert d.ended(scan) == "completed"
        later = again(second)
        assert d.ended(later) == "completed"
        assert list(d.listed()) == [first.task_id, second.task_id, blank, later.task_id]
        assert d.store.read()[2].task_id == blank
    finally:
        gate.go.set()
    earlier = join()
    assert d.ended(earlier) == "completed"
    assert list(d.listed()) == [task.task_id for task in d.store.read()] == [
        first.task_id, second.task_id, blank, earlier.task_id, later.task_id,
    ]


def test_lost_acknowledgements_leave_one_task_then_none(durable, monkeypatch):
    d = durable
    def lost(conn):
        conn.commit()
        raise OSError("lost acknowledgement")
    monkeypatch.setattr(d.store, "_commit", lost)
    original = d.planned()
    child = d.replace(original)
    assert d.ended(child) == "completed"
    assert [task.task_id for task in d.store.read()] == [child.task_id]
    assert d.close(child) == "closed"
    assert not d.store.read()


def test_only_a_new_plan_can_finish_in_memory(durable, monkeypatch):
    d = durable
    with monkeypatch.context() as patch:
        patch.setattr(d.store, "_commit", _save_fails)
        plan = d.begin_plan()
        snapshot = _wait_terminal_snapshot(d.registry, plan.task_id, plan.session_id)
        assert snapshot["unsaved"] is True and snapshot["session_state"] == "completed"
        _release_terminal(d.registry, plan.task_id, plan.session_id)
        with pytest.raises(RecoveryRefused):
            d.begin_scan()
        assert d.replace(plan) == {"error": "save_refused"}
    assert d.store.read() == ()
    with pytest.raises(RecoveryRefused):
        d.begin_execution(plan)
    assert not list(d.target.iterdir())
    assert d.close(plan) == "closed"


def test_replacement_and_execution_never_fall_back_to_memory(durable, monkeypatch):
    d = durable
    plan = d.planned()
    d.deselect(plan)
    before = d.store.read()
    with monkeypatch.context() as patch:
        patch.setattr(d.store, "_commit", _save_fails)
        assert d.replace(plan, accept_loss=True) == {"error": "save_refused"}
        assert d.registry.recovery_order() == (plan.task_id,)
        assert d.service.preview_selection(plan.request_id).revision == 1
        d.reselect(plan)
        with pytest.raises(RecoveryRefused):
            d.registry.start_execution(
                plan.task_id, request_id=plan.request_id, expected_revision=2,
                destructive_acknowledged=False, command_id=next(d.ids), wire_intent=("execute",),
            )
        assert d.service.preview_selection(plan.request_id).state == "reviewing"
        assert not list(d.target.iterdir())
        assert d.store.read() == before
    child = d.replace(plan)
    assert d.ended(child) == "completed"
    assert [task.task_id for task in d.store.read()] == [child.task_id]
    assert d.registry.recovery_order() == (child.task_id,)


def test_incomplete_host_order_cannot_drop_a_saved_task(durable, monkeypatch):
    d = durable
    plan = d.planned()
    before = d.store.read()
    monkeypatch.setattr(d.service._recovery, "_order", lambda: d.registry.recovery_order()[1:])
    assert d.replace(plan) == {"error": "save_refused"}
    assert d.store.read() == before
    assert d.registry.recovery_order() == (plan.task_id,)


def test_saved_rail_uses_host_order_and_original_setup_across_every_followup(durable):
    d = durable
    first, blank = d.fill(2)
    execution = d.executed()
    scan = d.registry.start_setup_inventory(
        first, LocationCandidate.literal(str(d.source)),
        command_id=next(d.ids), wire_intent=("start-inventory", first),
    )
    assert d.ended(scan) == "completed"
    a, b = d.store.read()
    assert (a.task_id, b.task_id) == (first, execution.task_id)
    assert b.kind == "sync-execution" and b.last_run == execution.request_id
    assert d.runtime.recovered_options(b) == OPTIONS
    assert a.options is None and not a.unresolved and not b.unresolved
    for begin in (d.begin_refresh, d.begin_integrity):
        scan = begin(scan)
        pending, untouched = d.store.read()
        assert pending.unresolved and pending.request_id == scan.request_id
        assert pending.folders == a.folders and pending.options is None and untouched == b
        assert d.ended(scan) == "completed"
    assert d.store.read()[0].last_run == scan.request_id
    assert d.close(scan) == "closed"
    assert d.store.read() == (b,)
    assert blank in d.listed()


@pytest.mark.parametrize("release_fails", [False, True])
def test_saved_degraded_run_survives_a_canceled_scan_and_replacement(
    durable, monkeypatch, release_fails,
):
    d = durable
    scan = _degraded(d, "inventory", d.begin_scan)
    with monkeypatch.context() as patch:
        if release_fails:
            patch.setattr(d.store, "_commit", _save_fails)
        assert d.ended(scan) == "completed"
    assert d.store.read()[0].unresolved == release_fails
    canceled = _stopped(d, lambda: d.begin_refresh(scan))
    child = d.replace(canceled)
    assert d.ended(child) == "completed"
    old, saved = d.store.read()
    assert old.degraded and old.last_run == scan.request_id and not old.close_only
    assert saved.predecessor_id == old.task_id and saved.predecessor_run == scan.request_id
    assert saved.predecessor_session == canceled.session_id


def test_replacing_a_retained_task_again_keeps_one_rail_order(durable):
    d = durable
    retained = _then(d, _degraded(d, "inventory", d.begin_scan))
    child = _then(d, d.replace(retained))
    grandchild = _then(d, d.replace(child))
    assert list(d.listed()) == [retained.task_id, grandchild.task_id]
    latest = _then(d, d.replace(retained))
    expected = [retained.task_id, latest.task_id, grandchild.task_id]
    assert [task.task_id for task in d.store.read()] == expected
    assert d.store.read()[-1].predecessor_id == child.task_id
    assert list(d.listed()) == expected


def test_close_must_save_and_can_retry_after_a_failed_retirement(durable, monkeypatch):
    d = durable
    old = d.planned()
    with monkeypatch.context() as patch:
        patch.setattr(d.runtime, "drop_plan", _fail)
        child = d.replace(old)
        assert d.ended(child) == "completed"
    predecessor, successor = d.store.read()
    assert predecessor.close_only and successor.predecessor_id == old.task_id
    assert d.listed()[child.task_id].predecessor.kept == "close-failed"
    with monkeypatch.context() as patch:
        patch.setattr(d.store, "_commit", _save_fails)
        with pytest.raises(RecoveryRefused):
            d.close(old)
        assert "error" in d.call("edit_setup", {"task_id": old.task_id})
        with pytest.raises(RecoveryRefused):
            d.close(child)
        assert child.task_id in d.listed()
    assert d.close(child) == "closed"
    assert d.store.read() == (predecessor,)
    assert d.close(old) == "closed"
    assert d.store.read() == ()


def test_uncertain_commit_blocks_replay_and_never_starts(durable, monkeypatch):
    d = durable
    def uncertain(*args):
        raise RecoveryUncertain("offline")
    monkeypatch.setattr(d.store, "commit", uncertain)
    with pytest.raises(RecoveryUncertain):
        d.begin_plan()
    with pytest.raises(RecoveryUncertain):
        d.begin_scan()
    assert not d.service._dispatcher.list() and d.store.read() == ()


def _fail(*_args, **_kwargs):
    raise OSError("injected")


def _stopped(desktop: _Desktop, begin):
    """Start, and stop the session while its first scan is held."""

    desktop.before_scan = gate = _Gate()
    try:
        start = begin()
        assert gate.entered.wait(WAIT_SECONDS)
        assert desktop.call("cancel_task_session", {
            "task_id": start.task_id, "session_id": start.session_id})["accepted"] is True
    finally:
        desktop.before_scan = lambda: None
        gate.go.set()
    assert desktop.ended(start) == "canceled"
    return start


def _failed(desktop: _Desktop, begin):
    desktop.before_scan = _fail
    start = begin()
    assert desktop.ended(start) == "failed"
    desktop.before_scan = lambda: None
    return start


def _refused_execution(desktop: _Desktop, plan):
    """An execution its own preflight refused: it changed nothing."""

    real = desktop.runtime._deps
    refusing = replace(real, preflight=lambda _review, world, **_kwargs: Verdict(
        False, (Refusal(RefusalCode.INSUFFICIENT_SPACE),), world))
    commit = desktop.runtime.commit_plan

    def committed(*args, **kwargs):
        request = commit(*args, **kwargs)
        desktop.runtime._deps = refusing
        return request

    desktop.runtime.commit_plan = committed
    try:
        execution = desktop.begin_execution(plan)
        assert desktop.ended(execution) == "refused"
    finally:
        del desktop.runtime.commit_plan
        desktop.runtime._deps = real
    return execution


def _canceled_run(desktop: _Desktop, begin, command: str):
    """An execution or a check canceled once it had started its work."""

    runtime, gate = desktop.runtime, _Gate()
    sync, integrity = runtime._deps, runtime._integrity_deps

    def held(step):
        def run(*args, **kwargs):
            gate()
            return step(*args, **kwargs)
        return run

    runtime._deps = replace(sync, executor=held(sync.executor))
    runtime._integrity_deps = replace(
        integrity, runners={mode: held(step) for mode, step in integrity.runners.items()})
    try:
        start = begin()
        assert gate.entered.wait(WAIT_SECONDS)
        assert desktop.call(command, {
            "task_id": start.task_id, "session_id": start.session_id, "action": "cancel"})["accepted"] is True
    finally:
        gate.go.set()
        runtime._deps, runtime._integrity_deps = sync, integrity
    assert desktop.ended(start) == "canceled"
    assert desktop.registry._tasks[start.task_id].terminal_record.result.disposition == "ran"
    return start


def _refused_beside_an_earlier_run(desktop: _Desktop):
    """A refused execution whose target another task's run already inventoried."""

    desktop.executed()
    (desktop.source / "c.txt").write_text("c", encoding="utf-8")
    return _refused_execution(desktop, desktop.planned())


def _degraded(desktop: _Desktop, kind: str, begin):
    desktop.degraded.add(kind)
    try:
        return begin()
    finally:
        desktop.degraded.clear()


def _then(desktop: _Desktop, start):
    assert desktop.ended(start) == "completed"
    return start


# Each finished task: how it came to be, the History run its replacement links
# to (its last request, its last run or none), and whether it is kept.
_ROUTES = {
    "planned": (lambda d: d.planned(), None, False),
    "plan-canceled": (lambda d: _stopped(d, d.begin_plan), None, False),
    "plan-failed": (lambda d: _failed(d, d.begin_plan), None, False),
    "plan-with-degraded-audit": (lambda d: _degraded(d, "sync-plan", d.planned), None, False),
    "execution-refused": (lambda d: _refused_execution(d, d.planned()), None, False),
    "scan-canceled": (lambda d: _stopped(d, d.begin_scan), None, False),
    "executed": (lambda d: d.executed(), "run", False),
    "executed-after-degraded-plan": (
        lambda d: _then(d, d.begin_execution(_degraded(d, "sync-plan", d.planned))), "run", False),
    "execution-with-degraded-audit": (lambda d: _degraded(d, "sync-execution", d.executed), "run", True),
    "execution-canceled-with-degraded-audit": (
        lambda d: _degraded(d, "sync-execution", lambda: _canceled_run(
            d, lambda: d.begin_execution(d.planned()), "control_execution")), "run", True),
    "scanned": (lambda d: d.scanned(), "request", False),
    "scan-failed": (lambda d: _failed(d, d.begin_scan), "request", False),
    "scan-with-degraded-audit": (lambda d: _degraded(d, "inventory", d.scanned), "request", True),
    "baselined": (lambda d: _then(d, d.begin_integrity(d.scanned())), "request", False),
    "baseline-with-degraded-audit": (
        lambda d: _degraded(d, "baseline", lambda: _then(d, d.begin_integrity(d.scanned()))), "request", True),
    "baseline-canceled": (
        lambda d: _canceled_run(d, lambda: d.begin_integrity(d.scanned()), "control_integrity"), "request", False),
    "executed-then-verified-with-degraded-audit": (
        lambda d: _degraded(d, "verify", lambda: _then(d, d.begin_integrity(d.executed(), "verify"))), "run", True),
    "execution-refused-then-baselined": (
        lambda d: _then(d, d.begin_integrity(_refused_beside_an_earlier_run(d))), "request", False),
}


@pytest.mark.parametrize("name", _ROUTES)
def test_what_a_task_ran_decides_its_link_and_whether_it_is_kept(desktop: _Desktop, name: str) -> None:
    begin, link, kept = _ROUTES[name]
    old = begin(desktop)
    ran = desktop.registry._tasks[old.task_id]
    token = {
        None: lambda: None, "request": lambda: old.request_id, "run": lambda: ran.execution_summary.run_id,
    }[link]()
    route = desktop.route(old)
    assert (route.task_id, route.session_id) == (old.task_id, old.session_id)
    assert (route.run_token, route.reason) == (token, "audit-degraded" if kept else None)
    # Pruning either kind of History changes nothing: the route reads none.
    clock = desktop.runtime.clock
    for days in (40, 400):
        desktop.runtime.clock = FakeClock(datetime.now(timezone.utc) + timedelta(days=days))
        assert desktop.service.commit_prune(desktop.service.review_prune().token).check == "pruned"
        assert desktop.route(old) == route
    desktop.runtime.clock = clock

    before, slots = desktop.registry._tasks[old.task_id], desktop.occupied()
    child = desktop.replace(old)
    assert child.task_id != old.task_id
    listed = desktop.listed()
    assert listed[child.task_id].predecessor == TaskPredecessorView(
        old.task_id, token, "audit-degraded" if kept else None)
    # The kind never changes, and the child has the shape of its own kind.
    kind = before.task_kind
    assert (listed[child.task_id].task_kind, listed[child.task_id].session_kind) == (kind, kind)
    assert listed[child.task_id].plan_request_id == (child.request_id if kind == "sync-plan" else None)
    assert (old.task_id in listed) is kept
    assert desktop.occupied() == slots + kept
    if kept:
        assert not before.transition and not before.retiring
        if before.plan_request_id is not None:
            assert desktop.runtime.get_plan(before.plan_request_id) is not None
        # Kept, it cannot be replaced again while its replacement lives.
        assert desktop.replace(old) == {"error": "task_unavailable"}
    assert desktop.close(old) == "closed"
    assert desktop.listed()[child.task_id].predecessor == TaskPredecessorView(old.task_id, token, None)
    assert desktop.ended(child) == "completed"


def test_a_canceled_scan_has_no_link_even_when_its_audit_is_degraded(desktop: _Desktop) -> None:
    start = _degraded(desktop, "inventory", lambda: _stopped(desktop, desktop.begin_scan))
    assert desktop.registry._tasks[start.task_id].terminal_record.result.audit == "degraded"
    route = desktop.route(start)
    assert (route.run_token, route.reason) == (None, None)


def _checked_before_it_ran(desktop: _Desktop, start):
    """A check canceled while it still waits for another task's scan."""

    desktop.call("open_inventory_view", {"task_id": start.task_id})
    desktop.before_scan = gate = _Gate()
    try:
        blocker = desktop.begin_scan()
        assert gate.entered.wait(WAIT_SECONDS)
        check = desktop.begin_integrity(start)
        assert desktop.registry.control_integrity(check.task_id, check.session_id, "cancel").accepted
        assert desktop.ended(check) == "canceled"
    finally:
        desktop.before_scan = lambda: None
        gate.go.set()
    desktop.ended(blocker)
    result = desktop.registry._tasks[check.task_id].terminal_record.result
    assert result.disposition == "unrun"
    return check


@pytest.mark.parametrize("first", ("sound", "degraded"))
@pytest.mark.parametrize("then", ("refresh", "refresh-canceled", "check", "check-that-never-ran"))
def test_a_later_session_does_not_make_the_task_forget_a_run(desktop: _Desktop, first: str, then: str) -> None:
    scan = desktop.scanned() if first == "sound" else _degraded(desktop, "inventory", desktop.scanned)
    last, ran = {
        "refresh": lambda: (_then(desktop, desktop.begin_refresh(scan)), True),
        "refresh-canceled": lambda: (_stopped(desktop, lambda: desktop.begin_refresh(scan)), False),
        "check": lambda: (_then(desktop, desktop.begin_integrity(scan)), True),
        "check-that-never-ran": lambda: (_checked_before_it_ran(desktop, scan), False),
    }[then]()
    token = last.request_id if ran else scan.request_id
    kept = "audit-degraded" if first == "degraded" else None
    child = desktop.replace(last)
    assert desktop.listed()[child.task_id].predecessor == TaskPredecessorView(scan.task_id, token, kept)
    desktop.ended(child)


def test_a_check_dropped_from_the_view_is_still_counted(desktop: _Desktop) -> None:
    # A view of a replaced ledger drops the check it can no longer name.
    check = _degraded(desktop, "baseline", lambda: _then(desktop, desktop.begin_integrity(desktop.scanned())))
    refresh = _then(desktop, desktop.begin_refresh(check))
    desktop.registry._tasks[check.task_id].ordinary_integrity = None
    route = desktop.route(refresh)
    assert (route.run_token, route.reason) == (refresh.request_id, "audit-degraded")


def test_a_check_after_an_execution_leaves_the_link_to_it(desktop: _Desktop) -> None:
    run = _degraded(desktop, "sync-execution", desktop.executed)
    token = desktop.registry._tasks[run.task_id].execution_summary.run_id
    check = _then(desktop, desktop.begin_integrity(run, "verify"))
    route = desktop.route(check)
    assert (route.run_token, route.reason) == (token, "audit-degraded")


def test_a_task_that_never_ran_passes_its_predecessors_link_on(desktop: _Desktop) -> None:
    first = desktop.executed()
    run = desktop.registry._tasks[first.task_id].execution_summary.run_id
    second = desktop.replace(first)
    desktop.ended(second)
    third = desktop.replace(second)
    desktop.ended(third)
    assert desktop.listed()[third.task_id].predecessor == TaskPredecessorView(second.task_id, run, None)
    # Once one runs, the next link is its own.
    execution = desktop.begin_execution(third)
    assert desktop.ended(execution) == "completed"
    fourth = desktop.replace(execution)
    link = desktop.listed()[fourth.task_id].predecessor
    assert link.task_id == third.task_id and link.run_token not in {None, run}
    desktop.ended(fourth)


def test_a_replacement_takes_the_place_of_the_task_it_replaces(desktop: _Desktop) -> None:
    first, second = desktop.fill(1)[0], desktop.scanned()
    third = desktop.fill(3)[-1]
    child = desktop.replace(second)
    assert list(desktop.listed()) == [first, child.task_id, third]
    desktop.ended(child)

    kept = _degraded(desktop, "inventory", desktop.scanned)
    fifth = desktop.fill(5)[-1]
    other = desktop.replace(kept)
    assert list(desktop.listed()) == [first, child.task_id, third, kept.task_id, other.task_id, fifth]
    desktop.ended(other)


@pytest.mark.parametrize("kind", ("sync", "inventory"))
def test_retry_finds_the_recorded_folders_again_and_starts_a_record_of_its_own(
    desktop: _Desktop, kind: str,
) -> None:
    old = desktop.planned() if kind == "sync" else desktop.scanned()
    record = desktop.lifecycle.task_setup(old.task_id)[0]
    sought, admit = [], desktop.runtime.admit_saved_location
    desktop.runtime.admit_saved_location = lambda *folder: sought.append(folder) or admit(*folder)

    child = desktop.replace(old)
    assert sought == [(folder.volume_id, folder.relative_path) for folder in record.folders]
    renewed = desktop.lifecycle.task_setup(child.task_id)[0]
    assert renewed == record and renewed is not record
    assert [field.name for field in fields(renewed.folders[0])] == ["volume_id", "relative_path"]
    assert desktop.ended(child) == "completed"
    if kind == "sync":
        request = desktop.runtime.get_plan(child.request_id).request
        assert (request.source_path, request.target_path) == (str(desktop.source), str(desktop.target))
        assert request.options.filters.patterns == ("*.tmp",)


_UNSUCCESSFUL = {
    "plan-canceled": lambda desktop: _stopped(desktop, desktop.begin_plan),
    "plan-failed": lambda desktop: _failed(desktop, desktop.begin_plan),
    "execution-refused": lambda desktop: _refused_execution(desktop, desktop.planned()),
    "scan-canceled": lambda desktop: _stopped(desktop, desktop.begin_scan),
    "scan-failed": lambda desktop: _failed(desktop, desktop.begin_scan),
}


@pytest.mark.parametrize("name", _UNSUCCESSFUL)
def test_retry_serves_every_attempt_the_page_offers_it_for(desktop: _Desktop, name: str) -> None:
    """The page offers Retry beside Edit setup, which can_edit offers, and names a missing folder itself."""

    old = _UNSUCCESSFUL[name](desktop)
    assert desktop.call("read_setup", {"task_id": old.task_id})["snapshot"]["can_edit"] is True
    if name.startswith("scan"):
        # No scan was published, so no later read of this session finds one.
        assert desktop.call("open_inventory_view", {"task_id": old.task_id}) == {"error": "task_unavailable"}
    undo = _missing(desktop)
    before = desktop.registry.list_tasks()
    assert desktop.call("replace_task", desktop.payload(old)) == {"error": "planning_refused"}
    assert desktop.registry.list_tasks() == before
    undo()
    child = desktop.replace(old)
    assert desktop.ended(child) == "completed"
    assert list(desktop.listed()) == [child.task_id]


def test_a_sync_draft_starts_with_its_own_folders_and_options(desktop: _Desktop) -> None:
    old = desktop.planned()
    draft = desktop.draft(old)
    draft["options"] = {**draft["options"], "filters": ["*.log"], "verify_after_execute": True}
    child = desktop.replace(old, setup=draft)
    assert desktop.ended(child) == "completed"
    request = desktop.runtime.get_plan(child.request_id).request
    assert request.options.filters.patterns == ("*.log",) and request.verify_after_execute
    shown = desktop.call("read_setup", {"task_id": child.task_id})["snapshot"]
    assert (shown["setup_state"], shown["source"]["display"], shown["target"]["display"]) == (
        "frozen", str(desktop.source), str(desktop.target))
    assert shown["options"]["filters"] == ["*.log"]


def test_an_inventory_draft_starts_with_its_own_folder(desktop: _Desktop) -> None:
    old = desktop.scanned()
    child = desktop.replace(old, setup=desktop.draft(old))
    assert desktop.ended(child) == "completed"
    summary = desktop.listed()[child.task_id]
    assert (summary.task_kind, summary.session_kind, summary.plan_request_id) == ("inventory", "inventory", None)
    assert desktop.call("open_inventory_view", {"task_id": child.task_id})["request_id"] == child.request_id


@pytest.mark.parametrize(("accept", "change", "asks"), (
    (False, "none", False), (True, "none", False), (False, "changed", True), (True, "changed", False),
    (False, "changed-back", False), (False, "committed", False),
))
@pytest.mark.parametrize("setup", ("retry", "draft"))
def test_only_a_changed_uncommitted_selection_asks_before_it_is_lost(
    desktop: _Desktop, setup: str, accept: bool, change: str, asks: bool,
) -> None:
    old = desktop.planned()
    if change == "committed":
        view = desktop.call("open_plan_view", {"task_id": old.task_id})
        row = next(row for row in desktop.call("get_plan_window", {
            "task_id": old.task_id, "expected_revision": view["view_revision"], "offset": 0, "limit": 256,
        })["rows"] if row["display"] == "a.txt")
        changed = desktop.registry.mutate_plan_selection(
            old.task_id, expected_revision=0, expected_view_revision=view["view_revision"],
            node_id=row["node_id"], selected=False, command_id=next(desktop.ids))
        assert changed["disposition"] == "applied"
        old = desktop.registry.start_execution(
            old.task_id, request_id=old.request_id, expected_revision=1, destructive_acknowledged=False,
            command_id=next(desktop.ids), wire_intent=("execute", old.task_id))
        assert desktop.ended(old) == "completed"
        assert (desktop.target / "b.txt").exists() and not (desktop.target / "a.txt").exists()
    elif change != "none":
        desktop.deselect(old)
        if change == "changed-back":
            desktop.reselect(old)
    chosen = {} if setup == "retry" else {"setup": desktop.draft(old)}
    before = desktop.facts(old)
    result = desktop.replace(old, accept_loss=accept, **chosen)
    if not asks:
        assert desktop.ended(result) == "completed"
        return
    # The shape an execution's own confirmation has.
    assert result == {"disposition": "confirmation-required", "revision": 1, "state": "reviewing",
                      "session": None, "refusal": None}
    assert desktop.facts(old) == before
    # The same request, confirmed, goes ahead.
    assert desktop.ended(desktop.replace(old, accept_loss=True, **chosen)) == "completed"


def test_an_inventory_task_has_no_selection_to_lose(desktop: _Desktop) -> None:
    old = desktop.begin_integrity(desktop.scanned())
    desktop.ended(old)
    assert desktop.ended(desktop.replace(old)) == "completed"


def _maintenance(desktop: _Desktop):
    claims = hold_maintenance_claims(desktop.ledger, desktop.history)
    claims.__enter__()
    return lambda: claims.__exit__(None, None, None)


def _patched(owner_name: str, name: str, call):
    def inject(desktop: _Desktop):
        owner = desktop
        for part in owner_name.split("."):
            owner = getattr(owner, part)
        setattr(owner, name, call)
        return lambda: delattr(owner, name)
    return inject


def _busy(*_args, **_kwargs):
    raise SessionCleanupPending("busy")


def _full(desktop: _Desktop):
    capacity, desktop.lifecycle._task_capacity = desktop.lifecycle._task_capacity, desktop.occupied()
    return lambda: setattr(desktop.lifecycle, "_task_capacity", capacity)


def _missing(desktop: _Desktop):
    moved = desktop.source.rename(desktop.source.with_name("moved"))
    return lambda: moved.rename(desktop.source)


def _claimed(desktop: _Desktop):
    association = next(iter(desktop.lifecycle._sessions.values()))
    association.observation_claim = "f" * 32
    return lambda: setattr(association, "observation_claim", None)


@pytest.mark.parametrize(("inject", "code"), (
    pytest.param(_missing, "planning_refused", id="step-4-folder-missing"),
    pytest.param(_patched("runtime", "admit_saved_location", _fail), "internal_error", id="step-4-fault"),
    pytest.param(_claimed, "task_unavailable", id="step-5-lifecycle-refuses"),
    pytest.param(_full, "task_capacity", id="step-5-no-slot"),
    pytest.param(_patched("runtime", "create_plan_request", _fail), "internal_error", id="step-6-build-fault"),
    pytest.param(_patched("service._dispatcher", "submit", _busy), "admission_busy", id="step-7-busy"),
    pytest.param(_maintenance, "database_maintenance", id="step-7-maintenance"),
    pytest.param(_patched("service._observer", "adopt", _fail), "internal_error", id="step-7-attach-fault"),
    pytest.param(_patched("runtime", "drop_plan", _fail), "internal_error", id="step-7-retirement-fault"),
))
def test_a_refused_replacement_leaves_the_old_task_as_it_was(desktop: _Desktop, inject, code: str) -> None:
    # Database maintenance refuses scans; the rest refuse this plan with its selection.
    old = desktop.scanned() if inject is _maintenance else desktop.planned()
    if inject is not _maintenance:
        desktop.deselect(old)
    payload = desktop.payload(old, accept_loss=True)
    before = desktop.facts(old)
    undo = inject(desktop)
    try:
        assert desktop.call("replace_task", payload) == {"error": code}
    finally:
        undo()
    assert desktop.facts(old) == before
    # Nothing replays: the same command starts the replacement now.
    child = SimpleNamespace(**desktop.call("replace_task", payload))
    assert desktop.ended(child) == "completed"
    assert set(desktop.listed()) == {child.task_id}

# Where the replaced plan goes.


@pytest.mark.parametrize(("action", "refusal"), (
    # Maintenance refuses no plan.
    ("plan-again", "busy"), ("execute", "busy"), ("execute", "maintenance"), ("refresh", "busy"),
    ("refresh", "maintenance"), ("baseline", "busy"), ("baseline", "maintenance"), ("verify", "busy"),
    ("verify", "maintenance"),
))
def test_a_replacement_outlives_its_refused_follow_up(desktop: _Desktop, action: str, refusal: str) -> None:
    sync = action in {"plan-again", "execute"}
    child = desktop.replace(desktop.planned() if sync else desktop.scanned())
    assert desktop.ended(child) == "completed"
    if action == "verify":
        child = _then(desktop, desktop.begin_integrity(child))
    start = {
        "plan-again": lambda: desktop.registry.start_plan_again(
            child.task_id, source_mount=None, target_mount=None,
            command_id=next(desktop.ids), wire_intent=("plan-again", child.task_id)),
        "execute": lambda: desktop.begin_execution(child),
        "refresh": lambda: desktop.begin_refresh(child),
        "baseline": lambda: desktop.begin_integrity(child),
        "verify": lambda: desktop.begin_integrity(child, "verify"),
    }[action]
    listed, effects = desktop.registry.list_tasks(), set(desktop.lifecycle._tasks)
    undo = _maintenance(desktop) if refusal == "maintenance" else _patched(
        "service._dispatcher", "submit", _busy)(desktop)
    try:
        with pytest.raises((TaskAdmissionBusyError, TaskDatabaseMaintenanceError)):
            start()
    finally:
        undo()
    # The refusal costs neither the task nor its slot, and nothing it could do.
    assert desktop.registry.list_tasks() == listed and desktop.occupied() == 1
    assert set(desktop.lifecycle._tasks) == effects == {child.task_id}
    assert "error" not in desktop.call("edit_setup", {"task_id": child.task_id})
    again = start()
    assert desktop.ended(again) == "completed"
    if action == "plan-again":
        assert desktop.close(again) == "closed"
        again = child
    assert desktop.close(again) == "closed"
    assert desktop.listed() == {} and desktop.occupied() == 0


def test_the_replaced_plan_is_gone_before_the_new_one_can_be_saved(desktop: _Desktop) -> None:
    old = desktop.planned()
    assert desktop.runtime.get_plan(old.request_id) is not None
    held, saved = [], Event()
    save, submit = desktop.runtime.save_plan, desktop.service._dispatcher.submit

    def saving(artifact):
        try:
            desktop.runtime.get_plan(old.request_id)
            held.append(True)
        except KeyError:
            held.append(False)
        save(artifact)
        saved.set()

    def submitted(*args, **kwargs):
        # The fastest plan there is: saved before its own admission returns.
        session_id = submit(*args, **kwargs)
        assert saved.wait(WAIT_SECONDS)
        return session_id

    desktop.runtime._deps = replace(desktop.runtime._deps, save_plan=saving)
    desktop.service._dispatcher.submit = submitted
    child = desktop.replace(old)
    assert held == [False]
    assert desktop.ended(child) == "completed"


def test_a_kept_task_keeps_its_plan(desktop: _Desktop) -> None:
    old = _degraded(desktop, "sync-execution", desktop.executed)
    task = desktop.registry._tasks[old.task_id]
    desktop.ended(desktop.replace(old))
    assert desktop.service.preview_selection(task.plan_request_id).state == "committed"
    assert desktop.call("open_plan_view", {"task_id": old.task_id})["execution"]["result"]["audit"] == "degraded"


# A lost reply, and repeats of one command.


def test_a_repeated_command_gives_the_one_child_back(desktop: _Desktop) -> None:
    old = desktop.planned()
    submitted, submit = [], desktop.service._dispatcher.submit
    desktop.service._dispatcher.submit = lambda *args, **kwargs: submitted.append(args[0]) or submit(*args, **kwargs)
    payload = desktop.payload(old, setup=desktop.draft(old))
    first = desktop.call("replace_task", payload)
    # The reply was lost: the old task and the folder choices are gone, the start is not.
    assert old.task_id not in desktop.listed()
    desktop.slots._entries.clear()
    for _ in range(3):
        assert desktop.call("replace_task", payload) == first
    assert submitted == ["sync-plan"]
    assert desktop.listed()[first["task_id"]].predecessor.task_id == old.task_id
    # Its other uses are another intent.
    for changed in ({"setup": None}, {"session_id": "f" * 32}, {"task_id": f"task-{'f' * 32}"},
                    {"setup": {**payload["setup"], "options": {**payload["setup"]["options"], "filters": []}}}):
        assert desktop.call("replace_task", {**payload, **changed}) == {"error": "command_conflict"}
    child = SimpleNamespace(**first)
    assert desktop.ended(child) == "completed"
    assert desktop.call("replace_task", payload) == first
    assert desktop.close(child) == "closed"
    # The start's response goes with the child that owned it.
    assert desktop.call("replace_task", payload) == {"error": "slot_unavailable"}
    assert submitted == ["sync-plan"]


def _held_replacement(desktop: _Desktop, payload: dict[str, object]):
    """A replacement held while it finds its folders, on its own thread."""

    gate, admit, results = _Gate(), desktop.runtime.admit_saved_location, []

    def held(*folder):
        if not gate.entered.is_set():
            gate()
        return admit(*folder)

    desktop.runtime.admit_saved_location = held
    thread = Thread(target=lambda: results.append(desktop.call("replace_task", payload)))
    thread.start()
    assert gate.entered.wait(WAIT_SECONDS)

    def finish() -> dict[str, object]:
        gate.go.set()
        thread.join(WAIT_SECONDS)
        assert not thread.is_alive()
        return results[0]

    return finish


def _later(call):
    """Run on another thread; the caller joins."""

    results: list[object] = []
    thread = Thread(target=lambda: results.append(call()))
    thread.start()

    def join():
        thread.join(WAIT_SECONDS)
        assert not thread.is_alive()
        return results[0]

    return thread, join


@pytest.mark.parametrize("refused", (False, True))
def test_a_repeat_while_the_first_still_prepares_waits_for_it(desktop: _Desktop, refused: bool) -> None:
    old = desktop.planned()
    payload = desktop.payload(old)
    finish = _held_replacement(desktop, payload)
    thread, join = _later(lambda: desktop.call("replace_task", payload))
    thread.join(0.1)
    assert thread.is_alive()
    if refused:
        moved = desktop.source.rename(desktop.source.with_name("moved"))
    first, second = finish(), join()
    if refused:
        # The repeat tries for itself, and finds the same missing folder.
        assert first == second == {"error": "planning_refused"}
        moved.rename(desktop.source)
        assert list(desktop.listed()) == [old.task_id]
        return
    assert first == second and list(desktop.listed()) == [first["task_id"]]
    desktop.ended(SimpleNamespace(**first))


# Races for one task.


def test_execute_commits_the_confirmed_revision_even_when_its_digest_repeats(durable, monkeypatch):
    d = durable
    (d.target / "a.txt").write_text("old content")
    plan = _start(d.registry, next(d.ids), source=str(d.source), target=str(d.target),
                  options=replace(OPTIONS, verify_after_execute=True))
    assert d.ended(plan) == "completed"
    initial = d.service.preview_selection(plan.request_id)
    before = d.store.read()
    d.deselect(plan)
    d.reselect(plan)
    current = d.service.preview_selection(plan.request_id)
    assert current.selection_digest == initial.selection_digest and current.revision == 2
    assert current.requires_destructive_confirmation

    def execute(revision, acknowledge):
        return d.call("start_execution", {
            "task_id": plan.task_id, "request_id": plan.request_id, "command_id": next(d.ids),
            "expected_revision": revision, "destructive_acknowledged": acknowledge,
        })

    assert execute(0, True)["disposition"] == "conflict"
    assert execute(2, False)["disposition"] == "confirmation-required"
    assert d.store.read() == before
    gate = _Gate()

    def lose_ack(conn):
        gate()
        conn.commit()
        raise OSError("lost acknowledgement")

    with monkeypatch.context() as patch:
        patch.setattr(d.store, "_commit", lose_ack)
        _, join = _later(lambda: execute(2, True))
        try:
            assert gate.entered.wait(WAIT_SECONDS)
            assert d.replace(plan) == {"error": "task_unavailable"}
            with pytest.raises(TaskUnavailableError):
                d.close(plan)
            assert execute(2, True) == {"error": "task_unavailable"}
            assert d.service.mutate_selection(
                plan.request_id, 2, deselect=current.selected_operation_ids,
            ).disposition == "in-flight"
            assert (d.target / "a.txt").read_text() == "old content"
        finally:
            gate.go.set()
        run = SimpleNamespace(**join())
    saved, = d.store.read()
    decision = saved.execution
    assert (saved.task_id, saved.session_id, saved.request_id) == (plan.task_id, run.session_id, run.request_id)
    assert decision.plan_request_id == plan.request_id and decision.revision == 2 and decision.verify_after_execute
    assert decision.commitment.selection_digest.hex() == current.selection_digest
    assert decision.commitment.plan_fingerprint == d.runtime.get_plan(plan.request_id).plan.fingerprint
    assert d.ended(run) == "completed"
    assert (d.target / "a.txt").read_text() == "a.txt"
    assert d.service.preview_selection(plan.request_id).state == "committed"
    assert [row.run_token for row in d.service.list_history()] == [run.request_id]
    for _ in range(2):
        _reopen(d)
        assert d.store.read()[0].execution == decision
        assert d.listed()[run.task_id].execution_session_id is None
        assert not d.service._dispatcher.list()
        assert [row.run_token for row in d.service.list_history()] == [run.request_id]


def test_a_second_replacement_and_an_execution_are_refused_while_one_runs(desktop: _Desktop) -> None:
    old = desktop.planned()
    finish = _held_replacement(desktop, desktop.payload(old))
    assert desktop.replace(old) == {"error": "task_unavailable"}
    with pytest.raises(TaskUnavailableError):
        desktop.begin_execution(old)
    assert desktop.call("mutate_plan_scope", {
        "task_id": old.task_id, "command_id": next(desktop.ids), "expected_view_revision": 1,
        "expected_selection_revision": 0, "selected": False}) == {"error": "task_unavailable"}
    child = SimpleNamespace(**finish())
    assert list(desktop.listed()) == [child.task_id]
    assert list(desktop.target.iterdir()) == []
    assert desktop.ended(child) == "completed"


@pytest.mark.parametrize("outcome", ("replaced", "refused", "kept"))
def test_a_close_waits_for_the_replacement_and_then_answers_closed(desktop: _Desktop, outcome: str) -> None:
    old = (_degraded(desktop, "sync-execution", desktop.executed) if outcome == "kept" else desktop.planned())
    finish = _held_replacement(desktop, desktop.payload(old))
    thread, join = _later(lambda: desktop.close(old))
    thread.join(0.1)
    assert thread.is_alive() and old.task_id in desktop.listed()
    if outcome == "refused":
        moved = desktop.source.rename(desktop.source.with_name("moved"))
    result = finish()
    assert join() == "closed"
    if outcome == "refused":
        moved.rename(desktop.source)
        assert result == {"error": "planning_refused"} and desktop.listed() == {}
        return
    assert set(desktop.listed()) == {result["task_id"]}
    assert desktop.close(old) == "closed"
    desktop.ended(SimpleNamespace(**result))


def test_a_close_or_an_execution_that_came_first_refuses_the_replacement(desktop: _Desktop) -> None:
    old = desktop.planned()
    gate, close = _Gate(), desktop.service.close_task

    def closing(*args):
        gate()
        return close(*args)

    desktop.service.close_task = closing
    _thread, join = _later(lambda: desktop.close(old))
    assert gate.entered.wait(WAIT_SECONDS)
    assert desktop.replace(old) == {"error": "task_unavailable"}
    gate.go.set()
    assert join() == "closed" and desktop.listed() == {}
    # Closed, it is gone.
    assert desktop.replace(old) == {"error": "task_unavailable"}

    planned = desktop.planned()
    execution = desktop.begin_execution(planned)
    assert desktop.ended(execution) == "completed"
    # The page still shows the planning session: the bound session id refuses.
    assert desktop.replace(planned) == {"error": "task_unavailable"}
    assert desktop.ended(desktop.replace(execution)) == "completed"


# The full rail: one count, whose last slot is kept for a replacement.


def test_the_last_slot_is_only_for_a_replacement(desktop: _Desktop) -> None:
    old = desktop.scanned()
    blank = desktop.fill(TASK_EFFECT_CAPACITY - 2)[0]
    create = lambda: desktop.call("create_task", {"command_id": next(desktop.ids)})

    # 126 taken: both are admitted, and a replacement leaves the count as it was.
    old = desktop.replace(old)
    desktop.ended(old)
    assert desktop.occupied() == 126
    assert "task_id" in create()
    # 127 taken: an ordinary task is refused, a replacement is not.
    assert create() == {"error": "task_slot_reserved"}
    kept = _degraded(desktop, "inventory", lambda: _then(desktop, desktop.replace(old)))
    assert desktop.occupied() == 127 and create() == {"error": "task_slot_reserved"}
    # Kept beside its replacement, it holds the last slot.
    child = desktop.replace(kept)
    desktop.ended(child)
    assert desktop.occupied() == TASK_EFFECT_CAPACITY == len(desktop.listed())
    assert create() == {"error": "task_capacity"}
    assert desktop.replace(child) == {"error": "task_capacity"}
    # A Close gives the slot back, to a replacement first.
    assert desktop.close(kept) == "closed"
    assert create() == {"error": "task_slot_reserved"}
    child = desktop.replace(child)
    desktop.ended(child)
    assert desktop.registry.request_task_close(blank, None).disposition == "closed"
    assert "task_id" in create()
    assert create() == {"error": "task_slot_reserved"}


def test_two_replacements_share_the_one_kept_slot(desktop: _Desktop) -> None:
    first, second = desktop.scanned(), desktop.scanned()
    desktop.fill(TASK_EFFECT_CAPACITY - 1)
    gate, drop = _Gate(), desktop.registry._drop_task

    def detaching(*args):
        gate()
        drop(*args)

    # The first replacement started; the task it replaced is not detached yet.
    desktop.registry._drop_task = detaching
    _thread, join = _later(lambda: desktop.replace(first))
    assert gate.entered.wait(WAIT_SECONDS)
    assert desktop.occupied() == TASK_EFFECT_CAPACITY
    before = repr(desktop.registry._tasks[second.task_id])
    assert desktop.replace(second) == {"error": "task_capacity"}
    assert repr(desktop.registry._tasks[second.task_id]) == before
    assert desktop.call("create_task", {"command_id": next(desktop.ids)}) == {"error": "task_capacity"}
    del desktop.registry._drop_task
    gate.go.set()
    desktop.ended(join())
    assert desktop.occupied() == TASK_EFFECT_CAPACITY - 1
    desktop.ended(desktop.replace(second))
    assert desktop.occupied() == TASK_EFFECT_CAPACITY - 1


# The old task's own Close fails.


def test_a_failed_close_keeps_both_tasks_and_leaves_the_old_one_its_close(
    desktop: _Desktop, caplog: pytest.LogCaptureFixture,
) -> None:
    old = desktop.executed()
    run = desktop.registry._tasks[old.task_id].execution_summary.run_id
    desktop.service.close_task = _fail
    child = desktop.replace(old)
    del desktop.service.close_task
    assert "a replaced task could not be closed" in caplog.text
    assert list(desktop.listed()) == [old.task_id, child.task_id]
    assert desktop.listed()[child.task_id].predecessor == TaskPredecessorView(old.task_id, run, "close-failed")
    assert desktop.ended(child) == "completed"
    assert not desktop.registry._tasks[old.task_id].transition
    assert desktop.replace(old) == {"error": "task_unavailable"}
    with pytest.raises(TaskUnavailableError):
        desktop.registry.start_plan_again(old.task_id, source_mount=None, target_mount=None,
                                          command_id=next(desktop.ids), wire_intent=("again",))
    assert desktop.close(old) == "closed"
    assert desktop.listed()[child.task_id].predecessor == TaskPredecessorView(old.task_id, run, None)
    assert desktop.occupied() == 1


# A commitment that has not run: its Cancel comes first, then the replacement (M2-B9d).


@contextmanager
def _folders_busy(desktop: _Desktop):
    """Another task scans the source folder, so an execution waits its turn."""

    desktop.before_scan = gate = _Gate()
    try:
        scan = desktop.begin_scan()
        assert gate.entered.wait(WAIT_SECONDS)
        desktop.before_scan = lambda: None
        yield scan
    finally:
        desktop.before_scan = lambda: None
        gate.go.set()


def _state(desktop: _Desktop, start) -> str:
    return desktop.service._dispatcher.get(start.session_id).state.value


def _control(desktop: _Desktop, start, action: str) -> dict[str, object]:
    return desktop.call("control_execution", {
        "task_id": start.task_id, "session_id": start.session_id, "action": action})


def _unrun(desktop: _Desktop, plan, wait: str):
    """An execution canceled while it waited in the queue, or while Pause all held it."""

    run = desktop.begin_execution(plan)
    assert _state(desktop, run) == "pending"
    if wait == "held":
        assert desktop.call("control_all_tasks", {"action": "pause"})["held"] == 1
        assert _state(desktop, run) == "paused"
    assert _control(desktop, run, "cancel")["accepted"] is True
    # It ends at once: the other task still has the folder.
    _wait_terminal_snapshot(desktop.registry, run.task_id, run.session_id)
    return run


def _sync_history(desktop: _Desktop) -> list[object]:
    return [run for run in desktop.service.list_history() if run.activity_kind == "sync"]


def _saved_execution(d):
    plan = d.planned()
    with _folders_busy(d) as scan:
        run = d.begin_execution(plan)
        assert d.registry.control_all_tasks("pause").held == 1
    assert d.ended(scan) == "completed"
    _reopen(d)
    return plan, run


@pytest.mark.parametrize("stay", [False, True])
def test_exit_holds_a_commitment_but_only_confirm_stops_scans(durable, stay):
    d = durable
    plan = d.planned()
    with _folders_busy(d) as running:
        run = d.begin_execution(plan)
        pending = d.begin_scan()
        before = d.store.read()
        assert d.service.prepare_desktop_exit() == DesktopExit(active=3, held=1, stopping=2)
        assert _state(d, running) == "running"
        assert _state(d, run) == _state(d, pending) == "paused"
        assert d.store.read() == before
        if stay:
            d.service.stay_open()
        else:
            d.registry.begin_close()
            _, finish = _later(d.service.close)
            _until(lambda: _state(d, running) == "canceling" and _state(d, pending) == "canceled")
            _until(lambda: d.service.desktop_stopping_count() == 1)
    if stay:
        assert d.ended(running) == "completed"
        assert _state(d, run) == _state(d, pending) == "paused"
        assert d.registry.control_all_tasks("resume").resumed == 2
        assert d.ended(pending) == "completed"
    else:
        assert finish().complete and d.service.desktop_stopping_count() == 0
        _reopen(d)
        assert d.service.prepare_desktop_exit() == DesktopExit(held=1)
        d.service.stay_open()
        assert not list(d.target.iterdir())
        assert d.registry.control_all_tasks("resume").resumed == 1
    assert d.ended(run) == "completed"
    assert [row.run_token for row in _sync_history(d)] == [run.request_id]


def test_saved_queue_carries_a_missing_history_prefix_across_a_second_hold(durable):
    from tests.interfaces.web._drain_fixtures import _queue_blocked

    d = durable
    d.degraded.add("sync-execution")
    _, run = _saved_execution(d)
    assert not _sync_history(d)
    with _queue_blocked(d.service) as entered:
        assert d.registry.control_all_tasks("resume").resumed == 1
        assert entered.wait(5)
        assert d.registry.control_all_tasks("pause").held == 1
    assert _sync_history(d)[0].run_token == run.request_id
    _reopen(d)
    assert d.registry.control_all_tasks("resume").resumed == 1
    assert d.ended(run) == "completed"
    audit, = _sync_history(d)
    assert audit.run_token == run.request_id and audit.audit_status == "degraded"
    refresh = _then(d, d.begin_refresh(run))
    _assert_related_runs(d.service, run, refresh)


@pytest.mark.parametrize("evidence", ("context", "ledger", "read", "observer", "recorded", "started", "terminal"))
def test_saved_queue_requires_both_matching_databases_before_publishing(durable, monkeypatch, evidence):
    from namisync.db.repositories import LedgerRepository
    from namisync.db.history import HistoryStore, HistoryRepository

    d = durable
    _, run = _saved_execution(d)
    if evidence == "context":
        before = d.store.read()
        changed = replace(before[0], queue=replace(before[0].queue, host_key="different"))
        d.store.commit(before, (changed, *before[1:]))
    elif evidence == "ledger":
        monkeypatch.setattr(LedgerRepository, "ledger_instance_id", lambda _: "c"*32)
    elif evidence == "read":
        monkeypatch.setattr(LedgerRepository, "read_run_record", _save_fails)
    elif evidence == "observer":
        monkeypatch.setattr(HistoryStore, "observer", _save_fails)
    elif evidence == "started":
        read = HistoryRepository.read_attempts
        def started(*args):
            return tuple(replace(row, started_at=datetime.now(timezone.utc)) if row.run_token == run.request_id
                         else row for row in read(*args))
        monkeypatch.setattr(HistoryRepository, "read_attempts", started)
    elif evidence == "terminal":
        before = d.store.read()
        marked = replace(before[0], queue=replace(before[0].queue, opening=True))
        d.store.commit(before, (marked, *before[1:]))
        body = tuple(d.store.load(marked))
        d.store.commit((marked, *before[1:]), before)
        assert d.registry.control_all_tasks("cancel").canceling == 1
        assert d.ended(run) == "canceled"
        d.store.commit(d.store.read(), before, body)
    else:
        monkeypatch.setattr(LedgerRepository, "read_run_record", lambda *_: object())
    _reopen(d)
    row = d.listed()[run.task_id]
    assert row.session_id is None and row.restore_state == (
        "unknown" if evidence in ("read", "observer") else "ready" if evidence == "terminal" else "interrupted"
    )
    assert d.registry.control_all_tasks("resume").resumed == 0
    assert not d.service._dispatcher.list() and not list(d.target.iterdir())


def test_saved_queue_release_uses_admission_order_and_reconciles_lost_acks(durable, monkeypatch):
    from tests.interfaces.web._drain_fixtures import _queue_blocked

    d = durable
    earlier, later = d.planned(), d.planned()
    with _folders_busy(d) as scan:
        first, second = d.begin_execution(later), d.begin_execution(earlier)
        assert d.registry.control_all_tasks("pause").held == 2
    assert d.ended(scan) == "completed"
    _reopen(d)
    assert tuple(d.listed())[:2] == (second.task_id, first.task_id)
    def lose_ack(conn):
        conn.commit()
        raise OSError("ack")
    monkeypatch.setattr(d.store, "_commit", lose_ack)
    with _queue_blocked(d.service) as entered:
        assert d.registry.control_all_tasks("resume").resumed == 2
        assert entered.wait(5)
        assert tuple(d.service._dispatcher._current_workers) == (first.session_id,)
        assert d.registry.control_all_tasks("cancel").canceling == 2
        assert not any(task.queue for task in d.store.read())
    for run in (first, second):
        assert d.ended(run) == "canceled"
    _reopen(d)
    assert not d.service._dispatcher.list() and not list(d.target.iterdir())


@pytest.mark.parametrize("action", ("open", "close", "retry"))
def test_interrupted_open_skips_body_and_resume_all_can_run_a_sibling(durable, action, monkeypatch):
    d = durable
    _, first = _saved_execution(d)
    _, sibling = _saved_execution(d)
    entered = []

    def interrupt(request_id, state, artifact, checkpoint):
        entered.append(request_id)
        raise OSError("projection interrupted")

    with monkeypatch.context() as patch:
        patch.setattr(d.service, "_project_plan", interrupt)
        with pytest.raises(OSError):
            d.registry.open_plan_view(first.task_id)
    assert len(entered) == 1
    _reopen(d)
    assert d.listed()[first.task_id].restore_state == "opening"
    with pytest.raises(RecoveryRefused):
        d.registry.open_plan_view(first.task_id)
    assert not d.runtime._plans
    if action == "open":
        d.registry.open_saved_task(first.task_id, first.session_id)
        assert d.listed()[first.task_id].restore_state is None
        assert d.registry.open_plan_view(first.task_id)["selection_state"] == "committed"
        assert d.registry.control_execution(first.task_id, first.session_id, "cancel").accepted
    else:
        assert d.registry.request_task_close(first.task_id, first.session_id).disposition == "pending"
    assert d.ended(first) == "canceled"
    if action == "retry":
        assert d.ended(d.replace(first)) == "completed"
    else:
        assert d.registry.request_task_close(first.task_id, first.session_id).disposition == "closed"
    assert d.registry.control_all_tasks("resume").resumed == 1
    assert d.ended(sibling) == "completed"


@pytest.mark.parametrize("role", ("history", "ledger"))
def test_saved_queue_blocks_maintenance_online_and_after_exit_until_withdrawal(durable, role):
    from namisync.db.claims import DatabaseInUse
    from namisync.db.recovery import saved_work_blocks

    d = durable
    _, run = _saved_execution(d)
    main = getattr(d, role)
    with pytest.raises(DatabaseInUse), acquire_database_claim(main, exclusive=True):
        pytest.fail("held work lost its database claim")
    d.registry.begin_close()
    assert d.service.close().complete
    with acquire_database_claim(main, exclusive=True) as claim:
        assert saved_work_blocks(main, claim)
    d.open()
    d.store = _open_saved_tasks(d.service, d.registry, d.ledger.with_name("recovery.db"))
    assert d.registry.control_all_tasks("cancel").canceling == 1
    assert d.ended(run) == "canceled"
    with acquire_database_claim(main, exclusive=True) as claim:
        assert not saved_work_blocks(main, claim)


@pytest.mark.parametrize("mode", ("execute", "baseline", "verify", "rebaseline"))
@pytest.mark.parametrize("action", ("open", "resume", "stop"))
def test_saved_queue_restores_only_the_original_held_session(durable, mode, action):
    d = durable
    original = d.planned() if mode == "execute" else d.scanned()
    with _folders_busy(d) as scan:
        if mode == "execute":
            run = d.begin_execution(original)
        else:
            view = d.registry.open_inventory_view(original.task_id)
            view = d.registry.set_inventory_selection(
                original.task_id, original.request_id, expected_revision=view["view_revision"],
                node_id=None, selected=True,
            )
            run = d.registry.start_inventory_integrity(
                original.task_id, original.request_id, expected_revision=view["view_revision"],
                mode=mode, accept_current_evidence=mode == "rebaseline",
                command_id=next(d.ids), wire_intent=(mode,),
            )
        assert d.registry.control_all_tasks("pause").held == 1
    assert d.ended(scan) == "completed"
    for _ in range(2):
        _reopen(d)
        assert _state(d, run) == "paused"
        assert not d.runtime._plans and not list(d.target.iterdir())
        assert d.listed()[run.task_id].session_id == run.session_id
    if action == "open":
        if mode == "execute":
            assert d.registry.open_plan_view(run.task_id)["selection_state"] == "committed"
        else:
            d.registry.read_task_setup(run.task_id)
            assert d.registry.open_inventory_view(run.task_id)["request_id"] == run.request_id
        assert _state(d, run) == "paused"
    if action == "stop":
        assert d.registry.control_all_tasks("cancel").canceling == 1
        assert not d.runtime._plans
    else:
        assert d.registry.control_all_tasks("resume").resumed == 1
    assert d.ended(run) == ("canceled" if action == "stop" else "completed")
    assert d.registry.request_task_close(run.task_id, run.session_id).disposition == "closed"
    _reopen(d)
    assert not d.service._dispatcher.list()
    rows = [row for row in d.service.list_history() if row.run_token == run.request_id]
    assert len(rows) == 1 and rows[0].completion_status == "finalized"
    assert rows[0].session_id == run.session_id
    assert rows[0].audit_status == "ok"
    assert bool(list(d.target.iterdir())) == (mode == "execute" and action != "stop")


@pytest.mark.parametrize("how", ("retry", "draft"))
@pytest.mark.parametrize("wait", ("queued", "held"))
def test_a_commitment_canceled_before_it_ran_is_replaced(desktop: _Desktop, wait: str, how: str) -> None:
    plan = desktop.planned()
    with _folders_busy(desktop) as scan:
        run = _unrun(desktop, plan, wait)
        # Not before the host has released it.
        assert desktop.replace(run) == {"error": "task_unavailable"}
        assert desktop.ended(run) == "canceled"
        rows = _sync_history(desktop)
        assert [(row.session_id, row.completion_status, row.current_state, row.disposition, row.canceled,
                 row.item_count, row.audit_status, row.started_at) for row in rows] == [
            (run.session_id, "finalized", "canceled", "unrun", True, 0, "ok", None)]
        chosen = {}
        if how == "draft":
            draft = desktop.draft(run)
            draft["options"] = {**draft["options"], "filters": ["*.log"]}
            chosen = {"setup": draft}
        child = desktop.replace(run, **chosen)
        listed = desktop.listed()
        assert set(listed) == {scan.task_id, child.task_id}
        # It never ran, so there is no Previous run to link to.
        assert listed[child.task_id].predecessor == TaskPredecessorView(run.task_id, None, None)
    assert desktop.ended(child) == "completed"
    request = desktop.runtime.get_plan(child.request_id).request
    assert request.options.filters.patterns == (("*.log",) if how == "draft" else ("*.tmp",))
    assert _sync_history(desktop) == rows
    assert list(desktop.target.iterdir()) == []
    desktop.ended(scan)


@pytest.mark.parametrize("wait", ("queued", "held"))
def test_a_refused_retry_leaves_a_canceled_commitment_readable_and_spent(durable, wait: str) -> None:
    desktop = durable
    plan = desktop.planned()
    with _folders_busy(desktop) as scan:
        run = _unrun(desktop, plan, wait)
        assert desktop.ended(run) == "canceled"
        saved = next(item for item in desktop.store.read() if item.task_id == plan.task_id)
        assert saved.execution.plan_request_id == plan.request_id and not saved.unresolved
        assert saved.request_id == run.request_id and not saved.execution_ran
        before = desktop.facts(run)
        undo = _missing(desktop)
        try:
            assert desktop.replace(run) == {"error": "planning_refused"}
        finally:
            undo()
        assert desktop.facts(run) == before
        view = desktop.call("open_plan_view", {"task_id": run.task_id})
        assert (view["selection_state"], view["selected_operation_count"]) == ("committed", 2)
        rows = desktop.call("get_plan_window", {
            "task_id": run.task_id, "expected_revision": view["view_revision"], "offset": 0, "limit": 256})["rows"]
        assert {"a.txt", "b.txt"} <= {row["display"] for row in rows}
        # Spent: neither its selection nor its execution can be used again.
        assert desktop.call("mutate_plan_scope", {
            "task_id": run.task_id, "command_id": next(desktop.ids), "expected_view_revision": view["view_revision"],
            "expected_selection_revision": view["selection_revision"], "selected": False})["disposition"] == "frozen"
        assert desktop.call("start_execution", {
            "task_id": run.task_id, "request_id": plan.request_id, "command_id": next(desktop.ids),
            "expected_revision": view["selection_revision"], "destructive_acknowledged": False,
        }) == {"error": "task_unavailable"}
        assert desktop.facts(run)[-1] == before[-1]
        child = desktop.replace(run)
        assert set(desktop.listed()) == {scan.task_id, child.task_id}
    assert (desktop.ended(child), desktop.ended(scan)) == ("completed", "completed")
    assert list(desktop.target.iterdir()) == []


@pytest.mark.parametrize("rival", ("resume", "resume-all"))
def test_no_replacement_starts_before_a_raced_cancel_has_settled(desktop: _Desktop, rival: str) -> None:
    lock, running, faults, accepted = Lock(), [], [], []
    replacing, released = Event(), Event()
    real, submit = desktop.runtime._deps, desktop.service._dispatcher.submit

    def executing(*args, **kwargs):
        with lock:
            running.append(1)
            if len(running) > 1:
                faults.append("two executions at once")
        try:
            return real.executor(*args, **kwargs)
        finally:
            with lock:
                running.pop()

    def scanning() -> None:
        with lock:
            if running:
                faults.append("the replacement ran beside the old execution")

    def submitted(kind, *args, **kwargs):
        if replacing.is_set():
            accepted.append(kind)
            if not released.is_set():
                faults.append("a replacement was accepted before the old session was released")
        return submit(kind, *args, **kwargs)

    # Which of the two is sent first, and by how much.
    leads = (0.0, 0.002, 0.01, -0.002, -0.01, 0.005)
    desktop.service._dispatcher.submit = submitted
    for lead in leads:
        for path in desktop.target.iterdir():
            if path.is_file():
                path.unlink()
        plan = desktop.planned()
        with _folders_busy(desktop) as scan:
            run = desktop.begin_execution(plan)
            assert desktop.call("control_all_tasks", {"action": "pause"})["held"] == 1
        desktop.ended(scan)
        assert desktop.close(scan) == "closed"
        desktop.before_scan = scanning
        desktop.runtime._deps = replace(real, executor=executing)
        start = Barrier(3)

        def cancel() -> object:
            start.wait(WAIT_SECONDS)
            sleep(max(lead, 0.0))
            return _control(desktop, run, "cancel")

        def resume() -> object:
            start.wait(WAIT_SECONDS)
            sleep(max(-lead, 0.0))
            return (_control(desktop, run, "resume") if rival == "resume"
                    else desktop.call("control_all_tasks", {"action": "resume"}))

        def replacement() -> object:
            start.wait(WAIT_SECONDS)
            deadline = monotonic() + WAIT_SECONDS
            while monotonic() < deadline:
                result = desktop.replace(run)
                if type(result) is SimpleNamespace:
                    return result
                assert result == {"error": "task_unavailable"}
                sleep(0.001)
            raise AssertionError("no replacement was accepted")

        released.clear()
        accepted.clear()
        replacing.set()
        joins = [_later(call)[1] for call in (cancel, resume, replacement)]
        state = _wait_terminal_snapshot(desktop.registry, run.task_id, run.session_id)["session_state"]
        assert state in {"canceled", "completed"}
        released.set()
        _release_terminal(desktop.registry, run.task_id, run.session_id)
        child = [join() for join in joins][-1]
        replacing.clear()
        assert desktop.ended(child) == "completed"
        desktop.runtime._deps, desktop.before_scan = real, lambda: None
        assert faults == []
        # Seen by the check above, once.
        assert len(accepted) == 1
        assert set(desktop.listed()) == {child.task_id}
        row = _sync_history(desktop)[0]
        assert (row.session_id, row.completion_status, row.current_state) == (run.session_id, "finalized", state)
        if row.disposition == "unrun":
            assert not any(path.is_file() for path in desktop.target.iterdir())
        assert desktop.close(child) == "closed"
    assert len(_sync_history(desktop)) == len(leads)


# What cannot be replaced.


@contextmanager
def _no_folder_is_looked_at(desktop: _Desktop):
    """An ineligible task is refused before its folders are sought."""

    desktop.runtime.admit_saved_location = _fail
    try:
        yield
    finally:
        del desktop.runtime.admit_saved_location


def test_a_session_that_has_not_ended_is_not_replaced(desktop: _Desktop) -> None:
    ready = desktop.planned()
    desktop.before_scan = gate = _Gate()
    running = desktop.begin_scan()
    try:
        assert gate.entered.wait(WAIT_SECONDS)
        # The folder is busy: this run waits, and Pause all then holds it.
        queued = desktop.begin_execution(ready)
        state = lambda start: desktop.service._dispatcher.get(start.session_id).state.value
        assert (state(running), state(queued)) == ("running", "pending")
        for start in (running, queued):
            assert desktop.replace(start) == {"error": "task_unavailable"}
        assert desktop.call("control_all_tasks", {"action": "pause"})["held"] == 1
        assert state(queued) == "paused"
        assert desktop.replace(queued) == {"error": "task_unavailable"}
        assert desktop.call("control_all_tasks", {"action": "resume"})["resumed"] == 1
    finally:
        desktop.before_scan = lambda: None
        gate.go.set()
    # Ended but not released is not enough either.
    _wait_terminal_snapshot(desktop.registry, running.task_id, running.session_id)
    with _no_folder_is_looked_at(desktop):
        assert desktop.replace(running) == {"error": "task_unavailable"}
    assert (desktop.ended(running), desktop.ended(queued)) == ("completed", "completed")
    assert set(desktop.listed()) == {ready.task_id, running.task_id}


@contextmanager
def _after_first_file(desktop: _Desktop, plan):
    """Hold the next checkpoint until the user requests a pause or exit."""

    real, gate, settled = desktop.runtime._deps, _Gate(), []

    def executor(selection, context, *args):
        def emit(body) -> None:
            if type(body) is ItemOutcome:
                settled.append(body)
            context.emit(body)

        def checkpoint() -> None:
            if settled and not gate.entered.is_set():
                gate()
            context.checkpoint()

        return real.executor(selection, RunContext(emit, checkpoint), *args)

    desktop.runtime._deps = replace(real, executor=executor)
    try:
        run = desktop.begin_execution(plan)
        assert gate.entered.wait(WAIT_SECONDS)
        yield run
    finally:
        gate.go.set()
        desktop.runtime._deps = real


def _until(condition: Callable[[], bool]) -> None:
    deadline = monotonic() + WAIT_SECONDS
    while not condition():
        assert monotonic() < deadline
        sleep(0.005)


@pytest.mark.parametrize("refused", [False, True])
def test_exit_saves_a_running_execution_once_before_reporting(durable, monkeypatch, refused):
    d = durable
    writes = []
    with _after_first_file(d, d.planned()) as run:
        commit = d.store.commit

        def save(before, after, body=None):
            writes.append(after)
            if refused:
                raise RecoveryRefused("disk full")
            commit(before, after, body)

        monkeypatch.setattr(d.store, "commit", save)
        preparing, finish = _later(d.service.prepare_desktop_exit)
        _until(lambda: _state(d, run) == "pausing")
        assert preparing.is_alive() and not writes
    assert finish() == DesktopExit(active=1, paused=int(not refused), unsaved=int(refused))
    assert _state(d, run) == "paused"
    _reopen(d)
    assert len(writes) == 1 and writes[0][0].queue.started_at is not None
    assert [path.name for path in d.target.iterdir() if path.is_file()] == ["a.txt"]
    assert d.service.get_history_summary(run.request_id).completion_status == "incomplete"
    if refused:
        assert d.listed()[run.task_id].restore_state == "interrupted"
        assert d.registry.control_all_tasks("resume").resumed == 0
    else:
        assert d.registry.control_all_tasks("resume").resumed == 1
        assert d.ended(run) == "completed"
        assert [row.run_token for row in _sync_history(d)] == [run.request_id]
        assert sorted(path.name for path in d.target.iterdir() if path.is_file()) == ["a.txt", "b.txt"]


def test_a_paused_run_is_neither_edited_nor_replaced(desktop: _Desktop) -> None:
    plan = desktop.planned()
    draft = desktop.draft(plan)
    with _after_first_file(desktop, plan) as run:
        assert _control(desktop, run, "pause")["accepted"] is True
    _until(lambda: _state(desktop, run) == "paused")
    assert [path.name for path in desktop.target.iterdir() if path.is_file()] == ["a.txt"]
    refused = {"error": "task_unavailable"}

    def refuses_everything() -> None:
        listed = desktop.registry.list_tasks()
        assert desktop.call("read_setup", {"task_id": run.task_id})["snapshot"]["can_edit"] is False
        assert desktop.call("edit_setup", {"task_id": run.task_id}) == refused
        with _no_folder_is_looked_at(desktop):
            for changes in ({}, {"setup": draft}, {"accept_loss": True}, {"setup": draft, "accept_loss": True}):
                assert desktop.replace(run, **changes) == refused, changes
        assert desktop.registry.list_tasks() == listed

    refuses_everything()
    assert _state(desktop, run) == "paused"
    with _folders_busy(desktop) as scan:
        # Resumed while another task has the folder, it waits in the queue again.
        assert _control(desktop, run, "resume")["accepted"] is True
        assert _state(desktop, run) == "pending"
        refuses_everything()
        assert _state(desktop, run) == "pending"
    # The refusals cost the run nothing.
    assert (desktop.ended(run), desktop.ended(scan)) == ("completed", "completed")
    assert sorted(path.name for path in desktop.target.iterdir() if path.is_file()) == ["a.txt", "b.txt"]


def test_an_unknown_blank_or_stale_task_is_not_replaced(desktop: _Desktop) -> None:
    old = desktop.scanned()
    blank = desktop.fill(2)[-1]
    refused = {"error": "task_unavailable"}
    with _no_folder_is_looked_at(desktop):
        assert desktop.replace(old, task_id=f"task-{'f' * 32}") == refused
        assert desktop.replace(old, task_id=blank) == refused
        assert desktop.replace(old, session_id="f" * 32) == refused
    assert set(desktop.listed()) == {old.task_id, blank}


@pytest.mark.parametrize("kind", ("sync", "inventory"))
def test_a_setup_of_the_other_kind_is_refused(desktop: _Desktop, kind: str) -> None:
    plan, scan = desktop.planned(), desktop.scanned()
    old, other = (plan, scan) if kind == "sync" else (scan, plan)
    before = desktop.facts(old)
    assert desktop.replace(old, setup=desktop.draft(other)) == {"error": "task_unavailable"}
    assert desktop.facts(old) == before


def test_a_run_whose_start_is_unresolved_is_not_replaced(desktop: _Desktop) -> None:
    plan = desktop.planned()
    start, recover = desktop.service.start_task_execution, desktop.service.recover_task_execution

    def lost(*args, **kwargs):
        start(*args, **kwargs)
        raise OSError("reply lost")

    desktop.service.start_task_execution = lost
    desktop.service.recover_task_execution = _fail
    with pytest.raises(Exception):
        desktop.begin_execution(plan)
    assert desktop.registry._tasks[plan.task_id].transition
    assert desktop.call("replace_task", desktop.payload(plan)) == {"error": "task_unavailable"}
    desktop.service.recover_task_execution = recover
    desktop.registry.list_tasks()


def test_a_task_changing_its_missing_files_is_not_replaced(desktop: _Desktop) -> None:
    old = desktop.scanned()
    task = desktop.registry._tasks[old.task_id]
    task.transition = task.inventory_visibility_pending = True
    assert desktop.replace(old) == {"error": "task_unavailable"}
    task.transition = task.inventory_visibility_pending = False
    assert desktop.ended(desktop.replace(old)) == "completed"


# A control that comes after the end.


def test_a_control_for_a_closed_task_says_it_has_finished(desktop: _Desktop) -> None:
    run = desktop.executed()
    scan = desktop.begin_integrity(desktop.scanned())
    desktop.ended(scan)
    for command, start, action in (
        ("control_execution", run, {"action": "pause"}), ("control_integrity", scan, {"action": "cancel"}),
        ("cancel_task_session", run, {}), ("cancel_task_session", scan, {}),
    ):
        payload = {"task_id": start.task_id, "session_id": start.session_id, **action}
        if action:
            # Listed, a control of another session is still refused.
            assert desktop.call(command, {**payload, "session_id": "f" * 32}) == {"error": "task_unavailable"}
    # So is a control of a session the task has gone on from, though it retains that check.
    refresh = _then(desktop, desktop.begin_refresh(scan))
    reached = []
    desktop.service.cancel_task_session = lambda *args: reached.append(args)
    assert desktop.call("control_integrity", {
        "task_id": scan.task_id, "session_id": scan.session_id, "action": "cancel"}) == {"error": "task_unavailable"}
    assert reached == []
    del desktop.service.cancel_task_session
    # And one of a task's own session, once that is released.
    assert desktop.call("control_execution", {
        "task_id": run.task_id, "session_id": run.session_id, "action": "cancel"}) == {"error": "task_unavailable"}
    scan = refresh
    for start in (run, scan):
        assert desktop.close(start) == "closed"
    for command, start, action in (
        ("control_execution", run, {"action": "pause"}), ("control_integrity", scan, {"action": "cancel"}),
        ("cancel_task_session", run, {}), ("cancel_task_session", scan, {}),
    ):
        assert desktop.call(command, {
            "task_id": start.task_id, "session_id": start.session_id, **action,
        }) == {"code": "not-found", "session_id": start.session_id, "before": None, "after": None,
               "detail": "This task has already finished.", "accepted": False}


# Ingress.


def test_the_request_is_validated_whole_before_anything_is_looked_up(desktop: _Desktop) -> None:
    old = desktop.planned()
    draft, good = desktop.draft(old), desktop.payload(old)
    touched = []
    desktop.registry.replay_start = lambda *args: touched.append(args)
    without = lambda value, name: {key: item for key, item in value.items() if key != name}
    root = {"root_id": draft["source_id"]}
    bad = [
        None, [], [good], {}, {**good, "extra": 1}, *(without(good, name) for name in good),
        *({**good, name: value} for name, value in (
            ("command_id", None), ("command_id", "1"), ("task_id", old.session_id), ("task_id", 1),
            ("session_id", old.task_id), ("session_id", "F" * 32), ("accept_loss", None), ("accept_loss", 1),
            ("accept_loss", "true"), ("setup", False), ("setup", []), ("setup", {}), ("setup", "retry"))),
        *({**good, "setup": setup} for setup in (
            {**draft, "extra": 1}, *(without(draft, name) for name in draft), {**draft, **root},
            {**root, "options": draft["options"]}, {**draft, "source_id": None}, {**draft, "target_id": "C:\\"},
            {"root_id": None}, {"root_id": "C:\\"}, {**draft, "options": None}, {**draft, "options": {}},
            {**draft, "options": {**draft["options"], "deletion_policy": "erase"}},
            {**draft, "options": {**draft["options"], "filters": ["*.x"] * 100_000}},
        )),
    ]
    codes = Counter(desktop.call("replace_task", payload)["error"] for payload in bad)
    assert touched == []
    assert set(codes) <= {"invalid_payload", "request_too_large"} and codes["request_too_large"] <= 1
    assert codes.total() == len(bad)


def test_an_expired_folder_choice_is_named(desktop: _Desktop) -> None:
    old, scan = desktop.planned(), desktop.scanned()
    draft = desktop.draft(old)
    before = desktop.facts(old)
    gone = f"{draft['source_id'][:-32]}{'0' * 32}"
    for change, code in (({"source_id": gone}, "source_choice_unavailable"),
                         ({"target_id": gone}, "target_choice_unavailable"),
                         ({"source_id": gone, "target_id": gone}, "slot_unavailable")):
        assert desktop.replace(old, setup={**draft, **change}) == {"error": code}
    assert desktop.facts(old) == before
    assert desktop.replace(scan, setup={"root_id": gone}) == {"error": "slot_unavailable"}


def test_a_replacement_names_the_choices_a_restored_ledger_took(desktop: _Desktop) -> None:
    old, scan = desktop.planned(), desktop.scanned()
    draft, before = desktop.draft(old), desktop.facts(old)

    def remembered(purpose: str, ledger: str) -> str:
        return desktop.slots.store(
            LocationCandidate.remembered(1, ledger_instance=ledger * 32), purpose=purpose)[0]

    source, target = remembered("source", "e"), remembered("target", "e")
    for change, code in (
        ({"source_id": source}, "source_choice_unavailable"), ({"target_id": target}, "target_choice_unavailable"),
        ({"source_id": source, "target_id": target}, "slot_unavailable"),
        ({"source_id": source, "target_id": remembered("target", "f")}, "source_choice_unavailable"),
    ):
        assert desktop.replace(old, setup={**draft, **change}) == {"error": code}
    assert desktop.facts(old) == before
    assert desktop.replace(scan, setup={"root_id": remembered("inventory", "e")}) == {"error": "slot_unavailable"}
