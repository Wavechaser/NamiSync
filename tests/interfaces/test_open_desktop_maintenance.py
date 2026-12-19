"""M2-B3b: check, backup and restore from a service that has both databases open."""

from __future__ import annotations

import base64
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from itertools import count
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
from threading import Event, Lock, Thread

import pytest

import namisync.db.maintenance as maintenance
import namisync.workflows.database_maintenance as pair_maintenance
import namisync.workflows.runtime as runtime_module
from namisync.core.session import SessionAdmissionRefused
from namisync.db.claims import DatabaseMaintenanceActive, acquire_database_claim
from namisync.interfaces.service import NamiSyncService
from namisync.interfaces.task_port import TaskTerminalDelivery
from namisync.interfaces.web.paths import WindowsPathLeaseNative
from namisync.workflows import LocationCandidate
from namisync.workflows.runtime import LocalWorkflowRuntime, default_database_paths

from _child_process import PROJECT_ROOT, WAIT_SECONDS, Child
from _db_fixtures import maintenance_file_bytes, snapshot_ledger_instance
from _maintenance_children import OPEN_SERVICE_RESTORE


_BEING_RESTORED = "The ledger is being restored in this window. Try again when it finishes."
_COMMANDS = count(1)


def _command() -> str:
    return f"{next(_COMMANDS):032x}"


class _Desktop:
    """A service as an open desktop holds it: files pinned, owners adopted, readers used."""

    def __init__(self, root: Path) -> None:
        self.data = root / "data"
        self.source, self.target, self.other = (root / name for name in ("source", "target", "other"))
        for folder in (self.data, self.source, self.target, self.other):
            folder.mkdir()
        (self.source / "a.txt").write_text("alpha", encoding="utf-8")
        (self.other / "o.txt").write_text("omega", encoding="utf-8")
        self.ledger, self.history = self.data / "ledger.db", self.data / "history.db"
        self.service = NamiSyncService(self.ledger, self.history)
        assert self.service.initialize_database_contracts().state == "ready"
        self._native = WindowsPathLeaseNative()
        self._pins = [
            self._native.open(path, directory=False) for path in (self.ledger, self.history)
        ]
        assert self.service.adopt_database_contracts().state == "ready"
        # A recorded scan opens the History writer and both readers.
        self.updates: list[object] = []
        self.scan(self.source)
        assert self.locations() == ["source"]
        assert len(self.service.list_history()) == 1

    def close(self) -> None:
        self.service.close()
        for pin in self._pins:
            self._native.close(pin)

    def scan(self, root: Path) -> None:
        """One recorded inventory that leaves nothing open in the window."""

        session = self.service.start_inventory(root_path=str(root))
        self.service.observe(session.session_id, lambda _update: None)
        assert self.service.wait(session.session_id).state == "completed"
        self.service.close_session(session.session_id)

    def locations(self) -> list[str]:
        return [
            Path(row.volume_relative_path).name for row in self.service.list_locations().locations
        ]

    def backup(self) -> dict[str, Path]:
        result = self.service.backup_databases()
        assert result.contract.state == "ready", result.contract
        return {backup.role: backup.path for backup in result.backups}

    def shell(self) -> str:
        return self.service.create_task_shell(_command(), lambda _task_id: None).task_id

    def start_plan(self, task_id: str):
        return self.service.start_task_setup_plan(
            task_id, LocationCandidate.literal(str(self.source)),
            LocationCandidate.literal(str(self.target)), self.service.read_setup_options(),
            command_id=_command(), signature=("start-plan", task_id),
            delivery_factory=lambda _task: self.updates.append,
        ).start

    def start_inventory(self, task_id: str, root: LocationCandidate):
        return self.service.start_task_setup_inventory(
            task_id, root, command_id=_command(), signature=("inventory", task_id),
            delivery_factory=lambda _task: self.updates.append,
        ).start

    def delivery(self, session_id: str) -> TaskTerminalDelivery:
        mine = [update for update in self.updates if update.session_id == session_id]
        terminal = [update for update in mine if getattr(update, "body_type", "") == "Terminal"]
        record = [update for update in mine if type(update).__name__ == "SessionRecordView"][-1]
        return TaskTerminalDelivery(record, terminal[-1] if terminal else None)

    def release(self, task_id: str, session_id: str) -> None:
        assert self.service.wait(session_id).state == "completed"
        self.service.release_task_session(task_id, session_id, self.delivery(session_id))

    def close_task(self, task_id: str, session_id: str) -> None:
        self.service.close_task(
            task_id, session_id, self.delivery(session_id), lambda: None,
        )

    def files(self) -> dict[str, bytes | None]:
        # Any reader may rewrite the shared memory beside a database.
        return {
            name: None if name.endswith("-shm") else data
            for name, data in maintenance_file_bytes(self.data).items()
        }


@pytest.fixture
def desktop(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    opened = _Desktop(tmp_path)
    try:
        yield opened
    finally:
        opened.close()


def _tasks(result) -> list[tuple[str | None, str]]:
    assert result.contract.reason == "tasks", result.contract
    return [(task.task_id, task.kind) for task in result.tasks]


class _HeldRestore:
    """One real restore held between two copy steps, its transaction open."""

    def __init__(self, desktop: _Desktop, monkeypatch: pytest.MonkeyPatch, role: str, backup: Path) -> None:
        self.reached, self.release, self.result = Event(), Event(), None
        checked = maintenance._copy_progress

        def progress(status, remaining, total):
            checked(status, remaining, total)
            if remaining and not self.reached.is_set():
                self.reached.set()
                assert self.release.wait(WAIT_SECONDS)

        monkeypatch.setattr(maintenance, "_COPY_PAGES", 1)
        monkeypatch.setattr(maintenance, "_copy_progress", progress)

        def restore() -> None:
            self.result = desktop.service.restore_database(role, backup)

        self._thread = Thread(target=restore)

    def __enter__(self) -> _HeldRestore:
        self._thread.start()
        assert self.reached.wait(WAIT_SECONDS)
        return self

    def __exit__(self, *_exc) -> None:
        self.release.set()
        self._thread.join(WAIT_SECONDS)
        assert not self._thread.is_alive()


def _bounded(call):
    """The call's outcome, or a failure when it waits for the held restore."""

    with ThreadPoolExecutor(1) as pool:
        try:
            return pool.submit(call).result(timeout=5)
        except TimeoutError:
            return "blocked"
        except Exception as error:
            return error


# --- in place, with everything open -----------------------------------------------


def test_check_backup_and_both_restores_run_while_the_service_has_both_open(
    desktop: _Desktop,
) -> None:
    service = desktop.service
    checked = service.check_databases()
    assert [str(check.state) for check in checked.checks] == ["ok", "ok"]
    backups = desktop.backup()
    old = snapshot_ledger_instance(desktop.ledger)
    desktop.scan(desktop.other)
    assert desktop.locations() == ["source", "other"]
    assert len(service.list_history()) == 2

    restored = service.restore_database("ledger", backups["ledger"])
    assert restored.contract.state == "ready", restored.contract
    assert restored.restore.kept_as == "backup"
    assert restored.restore.instance_id != old
    # The same readers read the restored content; History only gained the restore.
    assert desktop.locations() == ["source"]
    assert [run.activity_kind for run in service.list_history()] == [
        "restore", "inventory", "inventory"]

    restored = service.restore_database("history", backups["history"])
    assert restored.contract.state == "ready", restored.contract
    assert [run.activity_kind for run in service.list_history()] == ["restore", "inventory"]
    # And the next work records in both.
    desktop.scan(desktop.other)
    assert desktop.locations() == ["source", "other"]
    assert len(service.list_history()) == 3


# --- the window's own ledger references -------------------------------------------


def test_a_ledger_restore_refuses_while_the_window_holds_anything_read_from_it(
    desktop: _Desktop,
) -> None:
    service = desktop.service
    backups = desktop.backup()
    desktop.scan(desktop.other)
    planned, viewed, verified, unsettled = (desktop.shell() for _ in range(4))
    plan = desktop.start_plan(planned)
    desktop.release(planned, plan.session_id)
    view = desktop.start_inventory(viewed, LocationCandidate.literal(str(desktop.other)))
    desktop.release(viewed, view.session_id)
    base = desktop.start_inventory(verified, LocationCandidate.literal(str(desktop.source)))
    desktop.release(verified, base.session_id)
    location = service.list_locations().locations[0].location_id
    integrity = service.start_task_inventory_integrity(
        verified, base.request_id, location_id=location, selected_paths=("a.txt",),
        mode="baseline", accept_current_evidence=False, command_id=_command(),
        signature=("baseline", verified), delivery_factory=lambda _task: desktop.updates.append,
    )
    desktop.release(verified, integrity.session_id)
    finished = desktop.start_inventory(unsettled, LocationCandidate.literal(str(desktop.other)))
    assert service.wait(finished.session_id).state == "completed"

    before = desktop.files()
    refused = service.restore_database("ledger", backups["ledger"])
    assert (refused.contract.state, refused.contract.reason, refused.restore, refused.kept) == (
        "refused", "tasks", None, None,
    )
    assert sorted(_tasks(refused)) == sorted([
        (planned, "plan"), (viewed, "inventory"), (verified, "baseline"), (unsettled, "inventory"),
    ])
    assert refused.contract.guidance == (
        "4 open task(s) in this window use the ledger. Close them, then restore again."
    )
    assert desktop.files() == before

    # Plans and views are no reason to refuse the others.
    assert service.check_databases().contract.state == "ready"
    assert service.backup_databases().contract.state == "ready"
    assert service.restore_database("history", backups["history"]).contract.state == "ready"

    for task_id, session_id in (
        (planned, plan.session_id), (viewed, view.session_id),
        (verified, integrity.session_id),
    ):
        desktop.close_task(task_id, session_id)
    assert _tasks(service.restore_database("ledger", backups["ledger"])) == [(unsettled, "inventory")]
    desktop.close_task(unsettled, finished.session_id)
    assert desktop.locations() == ["source", "other"]
    restored = service.restore_database("ledger", backups["ledger"])
    assert restored.contract.state == "ready", restored.contract
    assert desktop.locations() == ["source"]


def test_a_view_that_resolved_no_location_does_not_refuse_a_ledger_restore(
    desktop: _Desktop, monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = desktop.service
    backup = desktop.backup()["ledger"]
    run_inventory = runtime_module.run_inventory

    def gone(request, ctx, deps):
        desktop.other.rename(desktop.other.with_name("moved"))
        return run_inventory(request, ctx, deps)

    monkeypatch.setattr(runtime_module, "run_inventory", gone)
    task = desktop.shell()
    view = desktop.start_inventory(task, LocationCandidate.literal(str(desktop.other)))
    assert service.wait(view.session_id).state == "refused"
    # Held by the runtime, then settled into its task.
    details = service._runtime._inventory_details[view.request_id]
    assert details.location_id is None
    assert service.restore_database("ledger", backup).contract.state == "ready"
    service.release_task_session(task, view.session_id, desktop.delivery(view.session_id))
    assert service._task_inventory_details[task] == (view.request_id, details)
    assert service.restore_database("ledger", backup).contract.state == "ready"


def test_a_ledger_restore_names_this_windows_running_work_and_a_history_restore_is_in_use(
    desktop: _Desktop, monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = desktop.service
    backups = desktop.backup()
    task = desktop.shell()
    plan = desktop.start_plan(task)
    desktop.release(task, plan.session_id)
    reached, release = Event(), Event()
    opened = service._runtime._deps.open_recording

    def held(*args, **kwargs):
        reached.set()
        assert release.wait(WAIT_SECONDS)
        return opened(*args, **kwargs)

    object.__setattr__(service._runtime._deps, "open_recording", held)
    started = service.start_task_execution(
        task, plan.request_id,
        expected_revision=service.preview_selection(plan.request_id).revision,
        destructive_acknowledged=True, command_id=_command(),
        delivery_factory=lambda _task: desktop.updates.append,
    )
    try:
        assert reached.wait(WAIT_SECONDS)
        before = desktop.files()
        refused = service.restore_database("ledger", backups["ledger"])
        assert _tasks(refused) == [(task, "sync")]
        refused = service.restore_database("history", backups["history"])
        assert (refused.contract.reason, refused.tasks) == ("database-in-use", ())
        assert desktop.files() == before
    finally:
        release.set()
    assert service.wait(started.session_id).state == "completed"
    # Ended, the task still shows what it recorded: its plan holds it.
    desktop.release(task, started.session_id)
    assert _tasks(service.restore_database("ledger", backups["ledger"])) == [(task, "plan")]


def test_another_process_holding_the_ledger_is_still_in_use(desktop: _Desktop) -> None:
    backups = desktop.backup()
    with acquire_database_claim(desktop.ledger, exclusive=False):
        refused = desktop.service.restore_database("ledger", backups["ledger"])
    assert (refused.contract.reason, refused.tasks) == ("database-in-use", ())


# --- during a held restore ---------------------------------------------------------


def test_reads_and_admissions_do_not_wait_for_a_held_restore(
    desktop: _Desktop, monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = desktop.service
    backups = desktop.backup()
    desktop.scan(desktop.other)
    location = service.list_locations().locations[0].location_id
    with _HeldRestore(desktop, monkeypatch, "ledger", backups["ledger"]) as held:
        # Readers see the ledger as it was, whole, until the one commit.
        assert _bounded(desktop.locations) == ["source", "other"]
        assert len(_bounded(service.list_history)) == 2
        assert _bounded(service.remembered_locations) == service.remembered_locations()
        assert _bounded(service.validate_database_contracts).state == "ready"
        assert _bounded(lambda: service.review_forget(location)).history_problem == (
            "database maintenance holds History"
        )
        admitted = _bounded(lambda: service.admit_location_candidate(
            LocationCandidate.remembered(location),
        ))
        assert admitted.root_path == str(desktop.source)
        for start in (
            lambda: service.start_plan(str(desktop.source), str(desktop.target)),
            lambda: service.start_inventory(root_path=str(desktop.source)),
            lambda: service.start_inventory(location_id=location),
        ):
            refused = _bounded(start)
            assert (type(refused), str(refused)) == (SessionAdmissionRefused, _BEING_RESTORED)
        rows = service.list_inventory(location)
        written = _bounded(lambda: service.acknowledge_inventory(
            _command(), location, (rows[0].row_id,), changed_at=service._runtime.clock.now(),
        ))
        assert type(written) is DatabaseMaintenanceActive, written
    assert held.result.contract.state == "ready", held.result.contract
    assert desktop.locations() == ["source"]
    # Every kind starts again.
    desktop.scan(desktop.other)
    plan = service.start_plan(str(desktop.source), str(desktop.target))
    service.observe(plan.session_id, lambda _update: None)
    assert service.wait(plan.session_id).state == "completed"
    service.unsubscribe(plan.session_id)


def test_history_reads_stay_whole_during_a_held_history_restore(
    desktop: _Desktop, monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = desktop.service
    backups = desktop.backup()
    desktop.scan(desktop.other)
    with _HeldRestore(desktop, monkeypatch, "history", backups["history"]) as held:
        runs = _bounded(service.list_history)
        assert len(runs) == 2
        assert _bounded(lambda: service.get_history_summary(runs[0].run_token)) == runs[0]
        # No gate for History: its claim refuses work that would record.
        refused = _bounded(lambda: service.start_inventory(root_path=str(desktop.source)))
        assert type(refused) is SessionAdmissionRefused
        assert "Database maintenance is in progress" in str(refused)
    assert held.result.contract.state == "ready", held.result.contract
    assert [run.activity_kind for run in service.list_history()] == ["restore", "inventory"]


def test_closing_the_service_waits_for_a_held_restore(
    desktop: _Desktop, monkeypatch: pytest.MonkeyPatch,
) -> None:
    backups = desktop.backup()
    with _HeldRestore(desktop, monkeypatch, "ledger", backups["ledger"]) as held:
        closing_service = Thread(target=desktop.service.close)
        closing_service.start()
        closing_service.join(0.5)
        waited = closing_service.is_alive()
    closing_service.join(WAIT_SECONDS)
    assert waited and not closing_service.is_alive()
    assert held.result.contract.state == "ready", held.result.contract
    with pytest.raises(RuntimeError):
        desktop.service.restore_database("ledger", backups["ledger"])


# --- a target that would have to be set aside ---------------------------------------


def _damage(path: Path, role: str) -> None:
    """A foreign key violation, which no backup of the database would restore."""

    with closing(sqlite3.connect(path, isolation_level=None)) as connection:
        connection.execute("PRAGMA foreign_keys = OFF")
        connection.execute(
            "INSERT INTO mappings(source_location_id, target_location_id, created_at) "
            "VALUES (1000, 2000, '2026-01-01T00:00:00.000000Z')" if role == "ledger" else
            "INSERT INTO history_phases(run_id, phase_order, phase, status, items_done, "
            "bytes_done) VALUES (999, 0, 'scan', 'completed', 0, 0)"
        )


# ``namisync`` as the installed console script runs it.
_CONSOLE_SCRIPT = (
    "function namisync { & $env:NAMISYNC_TEST_PYTHON -m namisync @args }\n"
    "%s\nexit $LASTEXITCODE"
)


@pytest.mark.parametrize("role", ("ledger", "history"))
def test_a_restore_that_must_set_the_open_database_aside_gives_the_line_that_does_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, role: str,
) -> None:
    """The window's databases are not the default pair, which a line naming no
    database would replace, and their folder is one PowerShell can misread."""

    pwsh = shutil.which("pwsh")
    if pwsh is None:
        pytest.skip("pwsh is not on PATH")
    appdata = tmp_path / "appdata"
    monkeypatch.setenv("LOCALAPPDATA", str(appdata))
    default_ledger, default_history = default_database_paths()
    assert default_ledger.is_relative_to(appdata)
    with NamiSyncService(default_ledger, default_history) as service:
        assert service.initialize_database_contracts().state == "ready"
    default = maintenance_file_bytes(default_ledger.parent)
    assert {"ledger.db", "history.db"} <= set(default)

    root = tmp_path / "it's $HOME here"
    root.mkdir()
    desktop = _Desktop(root)
    try:
        backup = desktop.backup()[role]
        desktop.scan(desktop.other)
        path = desktop.ledger if role == "ledger" else desktop.history
        _damage(path, role)
        before = desktop.files()
        refused = desktop.service.restore_database(role, backup)
        assert (refused.contract.state, refused.contract.reason, refused.restore, refused.kept) == (
            "refused", "target-held-open", None, None,
        )
        assert refused.contract.guidance == (
            f"The {role} database {path} did not pass its check, so restoring moves its files "
            "aside first, and NamiSync cannot do that while it has the database open. Close "
            "NamiSync, then restore this backup from the command line."
        )
        data = str(desktop.data).replace("'", "''")
        assert refused.command == (
            f"namisync restore {role} '{data}\\{backup.relative_to(desktop.data)}' "
            f"--database '{data}\\ledger.db' --history-database '{data}\\history.db'"
        )
        assert desktop.files() == before
    finally:
        desktop.close()

    outside = tmp_path / "cwd"
    outside.mkdir()
    ran = subprocess.run(
        [pwsh, "-NoProfile", "-NonInteractive", "-EncodedCommand", base64.b64encode(
            (_CONSOLE_SCRIPT % refused.command).encode("utf-16-le"),
        ).decode("ascii")],
        cwd=outside,
        env={**os.environ, "PYTHONPATH": str(PROJECT_ROOT), "NAMISYNC_TEST_PYTHON": sys.executable},
        stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=WAIT_SECONDS * 6,
    )
    assert ran.returncode == 0, (ran.stdout, ran.stderr)
    assert maintenance_file_bytes(default_ledger.parent) == default
    with NamiSyncService(desktop.ledger, desktop.history) as service:
        assert [str(check.state) for check in service.check_databases().checks] == ["ok", "ok"]
        assert (len(service.list_locations().locations), len(service.list_history())) == (
            # With the restore's own run.
            (1, 3) if role == "ledger" else (2, 2)
        )


@pytest.mark.parametrize("held", ("neither", "the other"))
@pytest.mark.parametrize("role", ("ledger", "history"))
def test_a_service_that_does_not_hold_the_database_may_set_it_aside(
    tmp_path: Path, role: str, held: str,
) -> None:
    desktop = _Desktop(tmp_path)
    try:
        backup = desktop.backup()[role]
    finally:
        desktop.close()
    _damage(desktop.ledger if role == "ledger" else desktop.history, role)
    with NamiSyncService(desktop.ledger, desktop.history) as service:
        if held == "the other":
            service._runtime._database(history=role == "ledger")
        restored = service.restore_database(role, backup)
        assert restored.contract.state == "ready", restored.contract
        assert (restored.restore.kept_as, restored.command) == ("replaced", None)


# --- a start racing a ledger restore ------------------------------------------------


@pytest.mark.parametrize("point", ("admitting", "planning", "retained"))
def test_a_plan_started_before_a_ledger_restore_makes_it_refuse(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, point: str,
) -> None:
    seen: list = []
    armed: list = []
    prepare_plan, save_plan = LocalWorkflowRuntime.prepare_plan, LocalWorkflowRuntime.save_plan

    def restore() -> None:
        if armed:
            desktop, backup = armed
            before = desktop.files()
            seen.append(_tasks(desktop.service.restore_database("ledger", backup)))
            assert desktop.files() == before

    def admitting(self, request):
        if point == "admitting":
            restore()
        return prepare_plan(self, request)

    def saving(self, artifact):
        if point == "planning":
            restore()
        return save_plan(self, artifact)

    # Before the service binds its dispatcher registrations.
    monkeypatch.setattr(LocalWorkflowRuntime, "prepare_plan", admitting)
    monkeypatch.setattr(LocalWorkflowRuntime, "save_plan", saving)
    desktop = _Desktop(tmp_path)
    try:
        armed.extend((desktop, desktop.backup()["ledger"]))
        task = desktop.shell()
        plan = desktop.start_plan(task)
        assert desktop.service.wait(plan.session_id).state == "completed"
        if point == "retained":
            restore()
        # A plan being admitted is in no task yet.
        assert seen == [[(None if point == "admitting" else task, "plan")]]
    finally:
        desktop.close()


@pytest.mark.parametrize("kind", ("inventory", "verify", "sync"))
def test_a_start_past_the_gate_and_not_yet_admitted_blocks_a_ledger_restore(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str,
) -> None:
    """Its location is resolved, it is in no session and it holds no claim."""

    seen: list = []
    armed: list = []
    name = {"inventory": "prepare_inventory", "verify": "prepare_verify", "sync": "prepare_execution"}[kind]
    prepare = getattr(LocalWorkflowRuntime, name)

    def prepared_then_restore(self, request):
        prepared = prepare(self, request)
        if armed:
            seen.append(_tasks(armed[0].restore_database("ledger", armed[1])))
        return prepared

    # Before the service binds its dispatcher registrations.
    monkeypatch.setattr(LocalWorkflowRuntime, name, prepared_then_restore)
    desktop = _Desktop(tmp_path)
    service = desktop.service
    try:
        backup = desktop.backup()["ledger"]
        location = service.list_locations().locations[0].location_id
        if kind == "sync":
            plan = service.start_plan(str(desktop.source), str(desktop.target))
            service.observe(plan.session_id, lambda _update: None)
            assert service.wait(plan.session_id).state == "completed"
        armed.extend((service, backup))
        if kind == "inventory":
            started = service.start_inventory(location_id=location)
        elif kind == "verify":
            started = service.start_verify(location_id=location, selected_paths=("a.txt",))
        else:
            started = service.start_execution(
                plan.request_id,
                expected_revision=service.preview_selection(plan.request_id).revision,
                destructive_acknowledged=True,
            )
        # A sync's plan blocks as well, on its own.
        assert seen == [[(None, kind), *([(None, "plan")] if kind == "sync" else [])]]
        service.observe(started.session_id, lambda _update: None)
        assert service.wait(started.session_id).state == "completed"
    finally:
        desktop.close()


@pytest.mark.parametrize("ending", ("restored", "unconfirmed", "raised"))
@pytest.mark.parametrize("kind", ("plan", "inventory"))
def test_a_start_that_read_the_ledger_before_a_restore_never_runs_after_it(
    desktop: _Desktop, monkeypatch: pytest.MonkeyPatch, kind: str, ending: str,
) -> None:
    """The whole restore fits between a start resolving its location and its
    admission: the id it read may name another location now, also when the
    restore ended without saying that it replaced the ledger."""

    service = desktop.service
    backups = desktop.backup()
    desktop.scan(desktop.other)
    location = service.list_locations().locations[1].location_id
    admit = service._runtime.admit_location_candidate
    restore = pair_maintenance.restore_database
    restored: list = []

    def restore_then_end(*args, **kwargs):
        result = restore(*args, **kwargs)
        if ending == "unconfirmed":
            raise maintenance.DatabaseRestoreFailed("ended early", desktop.ledger, unconfirmed=True)
        if ending == "raised":
            raise RuntimeError("ended early")
        return result

    def admit_then_restore(candidate):
        result = admit(candidate)
        if not restored:
            try:
                ended = service.restore_database("ledger", backups["ledger"]).contract
                restored.append(ended.reason or ended.state)
            except RuntimeError as error:
                restored.append(str(error))
        return result

    monkeypatch.setattr(pair_maintenance, "restore_database", restore_then_end)

    monkeypatch.setattr(service._runtime, "admit_location_candidate", admit_then_restore)
    task = desktop.shell()
    with pytest.raises(SessionAdmissionRefused) as refused:
        if kind == "plan":
            desktop.start_plan(task)
        else:
            desktop.start_inventory(task, LocationCandidate.remembered(location))
    assert str(refused.value) == (
        "The ledger was restored in this window while this was starting. "
        "Choose the folder again, then start again."
    )
    assert restored == [
        {"restored": "ready", "unconfirmed": "restore-unconfirmed", "raised": "ended early"}[ending]
    ]
    assert desktop.locations() == ["source"]
    # The task is blank again and starts from the restored ledger.
    started = (
        desktop.start_plan(task) if kind == "plan"
        else desktop.start_inventory(task, LocationCandidate.literal(str(desktop.other)))
    )
    assert service.wait(started.session_id).state == "completed"


# --- the window's own claims --------------------------------------------------------


def test_this_windows_maintenance_never_refuses_because_of_itself(
    desktop: _Desktop, monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = desktop.service
    backups = desktop.backup()
    desktop.scan(desktop.other)
    desktop.scan(desktop.target)
    _source, other, target = (row.location_id for row in service.list_locations().locations)
    tokens = (service.review_forget(other).token, service.review_purge(target).token)
    # Each call holds its claims long enough for every other to meet them.
    running, overlapping, guard = [0], [0], Lock()

    def slow(original):
        def wrapped(*args, **kwargs):
            with guard:
                running[0] += 1
                overlapping[0] = max(overlapping[0], running[0])
            try:
                Event().wait(0.1)
                return original(*args, **kwargs)
            finally:
                with guard:
                    running[0] -= 1
        return wrapped

    for name in ("check_database", "find_database_leftovers"):
        monkeypatch.setattr(pair_maintenance, name, slow(getattr(pair_maintenance, name)))
    calls = (
        lambda: service.commit_forget(other, tokens[0]).history,
        lambda: service.commit_purge(target, tokens[1]).history,
        lambda: {listing.state for listing in service.list_database_leftovers()},
        lambda: service.check_databases().contract.reason,
        lambda: service.backup_databases().contract.reason,
        lambda: service.restore_database("history", backups["history"]).contract.reason,
    )
    with ThreadPoolExecutor(len(calls)) as pool:
        started = [pool.submit(call) for call in calls]
        results = [future.result(WAIT_SECONDS) for future in started]
    assert results == ["recorded", "recorded", {"listed"}, None, None, None]
    assert overlapping[0] == 1


# --- a kill --------------------------------------------------------------------------


@pytest.mark.parametrize("stage", ("mid-copy", "committed"))
def test_a_kill_inside_a_running_services_restore_leaves_a_whole_ledger(
    tmp_path: Path, stage: str,
) -> None:
    desktop = _Desktop(tmp_path)
    try:
        backup = desktop.backup()["ledger"]
        desktop.scan(desktop.other)
    finally:
        desktop.close()
    old = snapshot_ledger_instance(desktop.ledger)
    child = Child(
        OPEN_SERVICE_RESTORE, str(desktop.ledger), str(desktop.history), str(backup), stage,
    )
    try:
        assert child.read() == f"open {old}"
        assert child.read() == "stopped"
    finally:
        child.kill()

    with NamiSyncService(desktop.ledger, desktop.history) as service:
        assert service.validate_database_contracts().state == "ready"
        assert service.adopt_database_contracts().state == "ready"
        assert [str(check.state) for check in service.check_databases().checks] == ["ok", "ok"]
        names = [Path(row.volume_relative_path).name for row in service.list_locations().locations]
        new = snapshot_ledger_instance(desktop.ledger)
        assert (names, new == old) == (
            (["source", "other"], True) if stage == "mid-copy" else (["source"], False)
        )
        # The next restore finishes whatever the killed one left.
        assert service.restore_database("ledger", backup).contract.state == "ready"
        assert [
            Path(row.volume_relative_path).name for row in service.list_locations().locations
        ] == ["source"]
