from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from threading import Condition, Event, Thread
from time import monotonic, sleep
from types import MappingProxyType

from namisync.core.events import (
    CORE_EVENT_SCHEMA_VERSION,
    Envelope,
    Gap,
    Progress,
    StateChanged,
    Terminal,
    TerminalSummary,
)
from namisync.core.session import OperationResult, SessionId, SessionState
from namisync.dispatcher import Dispatcher
from namisync.interfaces import service as service_module
from namisync.interfaces.service import PlanSession
from namisync.interfaces.web.bridge import (
    BridgeResponseTooLargeError,
    _admit_task_drain_response_prefix,
    _consume_task_drain_response,
    _peek_task_drain_response,
)
from namisync.interfaces.web import drain as drain_module
from namisync.interfaces.web.drain import TaskRegistry
from namisync.interfaces.task_port import (
    _PlanSelectionSummary,
    TaskCloseView,
    TaskDrainView,
    TaskSessionReleaseView,
    TaskSetupLocationView,
    TaskSetupSnapshotView,
    TaskShellView,
    TaskStartOutcome,
    TaskStartView,
)
from namisync.workflows import (
    EXECUTION_KIND,
    ExecutionEvidenceWindow,
    LocationCandidate,
    PLAN_KIND,
    PlanProjection,
    PlanProjectionNode,
    RetainedExecutionItemWindow,
    RetainedExecutionSummary,
    RetainedIntegrityItemWindow,
)
from namisync.workflows.views import (
    PreservationSettingsView,
    SessionEventView,
    SessionRecordView,
    SetupOptionsView,
    operation_result_view,
    session_event_view,
)


REQUEST = "1" * 32


SETUP_OPTIONS = SetupOptionsView(
    (),
    "trash",
    True,
    PreservationSettingsView(False, True, False),
    False,
    False,
)


SESSION = "2" * 32


DRAIN = "3" * 32


def _plan_selection_summary(
    *, revision: int = 0, required_bytes: str = "0"
) -> _PlanSelectionSummary:
    return _PlanSelectionSummary(
        revision=revision,
        state="reviewing",
        requires_destructive_confirmation=False,
        irreversible_update_count=0,
        destructive_operation_count=0,
        irreversible_operation_count=0,
        destructive_operation_counts=MappingProxyType(
            {"update": 0, "move_update": 0, "trash": 0, "delete": 0}
        ),
        required_bytes=required_bytes,
    )


class _ManualClock:
    def __init__(self) -> None:
        self._condition = Condition()
        self._value = 0.0
        self._calls = 0

    def __call__(self) -> float:
        with self._condition:
            self._calls += 1
            self._condition.notify_all()
            return self._value

    @property
    def calls(self) -> int:
        with self._condition:
            return self._calls

    def advance_to(self, value: float) -> None:
        with self._condition:
            if value < self._value:
                raise ValueError("manual clock cannot move backward")
            self._value = value

    def wait_for_calls(self, expected: int) -> None:
        deadline = monotonic() + 1
        with self._condition:
            while self._calls < expected:
                remaining = deadline - monotonic()
                assert remaining > 0
                self._condition.wait(remaining)


def _event(sequence: int, body_type: str = "StateChanged") -> SessionEventView:
    bodies = {
        "StateChanged": StateChanged(SessionState.RUNNING),
        "Progress": Progress("execute", 0, None, 0, None, None),
        "Gap": Gap(1),
        "Terminal": Terminal(
            TerminalSummary.from_result(OperationResult(SessionState.COMPLETED))
        ),
    }
    return session_event_view(Envelope(
        SessionId(SESSION),
        sequence,
        datetime(2026, 1, 1, tzinfo=timezone.utc),
        CORE_EVENT_SCHEMA_VERSION,
        bodies[body_type],
    ))


def _execution_event(
    session_id: str,
    sequence: int,
    body: object,
) -> SessionEventView:
    return session_event_view(Envelope(
        SessionId(session_id),
        sequence,
        datetime(2026, 1, 1, tzinfo=timezone.utc),
        CORE_EVENT_SCHEMA_VERSION,
        body,
    ))


def _record(
    *,
    terminal: bool = True,
    kind: str = PLAN_KIND,
    supports_pause: bool = False,
) -> SessionRecordView:
    return SessionRecordView(
        SESSION,
        kind,
        "completed" if terminal else "pending",
        supports_pause,
        "2026-01-01T00:00:00+00:00",
        None,
        "2026-01-01T00:00:00+00:00" if terminal else None,
        operation_result_view(OperationResult(SessionState.COMPLETED))
        if terminal else None,
    )


class _Service:
    def __init__(
        self,
        *,
        task_token: Callable[[], str] | None = None,
    ) -> None:
        self.sink = None
        self.start_calls = []
        self.committed_plans = set()
        self.reobserve_calls = []
        self.lifecycle_calls = []
        self.shells: dict[str, str] = {}
        self._task_token = task_token or (lambda: "a" * 32)
        self.start_entered = Event()
        self.release_start = Event()
        self.release_start.set()
        self.reobserve_entered = Event()
        self.release_reobserve = Event()
        self.release_reobserve.set()
        self.reobserve_result = _record(terminal=False)
        self.projection_calls = 0

    def create_task_shell(self, command_id, delivery_factory):
        task_id = self.shells.get(command_id)
        if task_id is None:
            task_id = f"task-{self._task_token()}"
            self.shells[command_id] = task_id
        delivery_factory(task_id)
        return TaskShellView(task_id)

    def close_task_shell(self, task_id, detach):
        self.lifecycle_calls.append(("close_task_shell", task_id))
        detach()
        return TaskShellView(task_id)

    def cancel_task_session(self, task_id, session_id):
        self.lifecycle_calls.append(("cancel_task_session", task_id, session_id))
        return service_module.ControlView(
            "accepted", session_id, "running", "canceling", "", True
        )

    def pause_task_session(self, task_id, session_id):
        self.lifecycle_calls.append(("pause_task_session", task_id, session_id))
        return service_module.ControlView(
            "accepted", session_id, "running", "paused", "", True
        )

    def resume_task_session(self, task_id, session_id):
        self.lifecycle_calls.append(("resume_task_session", task_id, session_id))
        return service_module.ControlView(
            "accepted", session_id, "paused", "running", "", True
        )

    def pause_all_task_sessions(self):
        self.lifecycle_calls.append(("pause_all_task_sessions",))
        return service_module.BulkControlView(1, 2, 0, 0, 0)

    def resume_all_task_sessions(self):
        self.lifecycle_calls.append(("resume_all_task_sessions",))
        return service_module.BulkControlView(0, 0, 0, 0, 3)

    def start_task_setup_plan(
        self,
        task_id,
        source,
        target,
        options,
        *,
        command_id,
        signature,
        delivery_factory,
    ):
        del signature
        sink = delivery_factory(task_id)
        candidate = self.start_plan(
            source.path,
            target.path,
            deletion_policy=options.deletion_policy,
            command_id=command_id,
            observation_sink=sink,
        )
        return TaskStartOutcome(
            TaskStartView(task_id, candidate.request_id, candidate.session_id),
            _setup_snapshot(source.path, target.path, options),
        )

    def start_plan(self, source, target, **kwargs):
        self.start_calls.append(
            (
                source,
                target,
                {
                    "deletion_policy": kwargs["deletion_policy"],
                    "command_id": kwargs["command_id"],
                },
            )
        )
        self.sink = kwargs["observation_sink"]
        self.sink(_event(1))
        self.start_entered.set()
        assert self.release_start.wait(2)
        return PlanSession(REQUEST, SESSION)

    def start_task_execution(
        self,
        task_id,
        request_id,
        *,
        expected_revision,
        destructive_acknowledged,
        command_id,
        delivery_factory,
    ):
        self.start_calls.append(
            (
                "task-execution",
                task_id,
                request_id,
                expected_revision,
                destructive_acknowledged,
                command_id,
            )
        )
        sink = delivery_factory(task_id)
        session_id = "b" * 32
        sink(replace(_event(1), session_id=session_id))
        self.committed_plans.add(request_id)
        return TaskStartView(task_id, "c" * 32, session_id)

    def recover_task_execution(self, *args, **kwargs):
        return None

    def get_plan_selection_phase(self, request_id, expected_revision):
        return "committed" if request_id in self.committed_plans else "reviewing"

    def get_plan_projection(self, request_id):
        self.projection_calls += 1
        root = PlanProjectionNode(
            node_id="node-" + "1" * 32,
            display="Plan",
            rel_path_key="",
            position=0,
            depth=0,
            parent_index=None,
            subtree_end=1,
            is_container=True,
            row_kind="folder",
            operation_id=None,
            operation_kind=None,
            reason=None,
            blocked_reason=None,
            selection="disabled",
            selectable_operation_count=0,
            selected_operation_count=0,
            operation_count=0,
            size=None,
            mtime_ns=None,
            dependency_count=0,
            risk="none",
        )
        projection = PlanProjection(
            request_id,
            (root,),
            {root.node_id: 0},
            {},
            frozenset(),
        )
        return projection, _plan_selection_summary(), "source", "target"

    def get_plan_selection_membership(self, request_id, expected_revision):
        assert request_id
        assert expected_revision == 0
        return frozenset()

    def reobserve_task(self, task_id, session_id, sink, from_sequence):
        assert task_id.startswith("task-")
        return self.reobserve(session_id, sink, from_sequence)

    def reobserve(self, session_id, sink, from_sequence):
        self.reobserve_calls.append((session_id, sink, from_sequence))
        self.reobserve_entered.set()
        assert self.release_reobserve.wait(2)
        return self.reobserve_result

    def release_task_session(self, task_id, session_id, delivery):
        self.lifecycle_calls.append(
            ("release_task_session", task_id, session_id, delivery)
        )
        return TaskSessionReleaseView(task_id, session_id)

    def read_task_execution_summary(self, task_id):
        return RetainedExecutionSummary(
            task_id,
            "d" * 32,
            operation_result_view(OperationResult(SessionState.COMPLETED)),
            0,
            0,
            "target/.synctrash/" + "d" * 32,
            has_successful_copied_files=False,
        )

    def read_task_execution_items(self, task_id, operation_ids):
        return RetainedExecutionItemWindow(task_id, "d" * 32, ())

    def read_task_integrity_items(self, task_id, operation_ids):
        return RetainedIntegrityItemWindow(task_id, "d" * 32, ())

    def read_task_execution_evidence(self, task_id, operation_ids):
        return ExecutionEvidenceWindow("d" * 32, ())

    def close_task(self, task_id, session_id, delivery, detach):
        self.lifecycle_calls.append(("close_task", task_id, session_id, delivery))
        detach()
        return TaskCloseView(task_id, session_id)


def _make_registry(lifecycle, **kwargs) -> TaskRegistry:
    return TaskRegistry(
        lifecycle,
        response_codec=drain_module._TaskDrainResponseCodec(
            BridgeResponseTooLargeError,
            _admit_task_drain_response_prefix,
            _peek_task_drain_response,
            _consume_task_drain_response,
        ),
        **kwargs,
    )


def _registry(
    service=None,
    *,
    clock=monotonic,
    drain_wait=0.2,
    progress_linger=drain_module._PROGRESS_LINGER_SECONDS,
):
    service = service or _Service()
    return _make_registry(
        service,
        clock=clock,
        drain_wait=drain_wait,
        progress_linger=progress_linger,
    ), service


@dataclass
class _ProgressWait:
    clock: _ManualClock
    registry: TaskRegistry
    service: _Service
    task_id: str
    baseline_calls: int
    thread: Thread
    done: Event
    results: list[TaskDrainView]
    errors: list[BaseException]

    def finish(self) -> TaskDrainView:
        assert self.done.wait(1)
        self.thread.join(1)
        assert not self.errors
        assert len(self.results) == 1
        return self.results[0]

    def stop(self) -> None:
        if self.thread.is_alive():
            self.registry.begin_close()
            self.thread.join(1)


@contextmanager
def _progress_wait(
    *,
    drain_wait: float = 25.0,
    progress_linger: float = 10.0,
    progress_sequence: int | None = 2,
) -> Iterator[_ProgressWait]:
    clock = _ManualClock()
    registry, service = _registry(
        clock=clock,
        drain_wait=drain_wait,
        progress_linger=progress_linger,
    )
    start = _start(registry)
    registry.drain(start.task_id, SESSION, DRAIN, replay_from=None)
    if progress_sequence is not None:
        service.sink(_event(progress_sequence, "Progress"))
    baseline_calls = clock.calls
    done = Event()
    results: list[TaskDrainView] = []
    errors: list[BaseException] = []

    def drain() -> None:
        try:
            results.append(
                registry.drain(
                    start.task_id,
                    SESSION,
                    "5" * 32,
                    replay_from=None,
                )
            )
        except BaseException as error:
            errors.append(error)
        finally:
            done.set()

    thread = Thread(target=drain)
    thread.start()
    waiting = _ProgressWait(
        clock,
        registry,
        service,
        start.task_id,
        baseline_calls,
        thread,
        done,
        results,
        errors,
    )
    try:
        clock.wait_for_calls(baseline_calls + 2)
        yield waiting
    finally:
        waiting.stop()


def _setup_snapshot(
    source: str,
    target: str,
    options: SetupOptionsView,
) -> TaskSetupSnapshotView:
    return TaskSetupSnapshotView(
        "frozen",
        "sync-plan",
        TaskSetupLocationView(source, None),
        TaskSetupLocationView(target, None),
        None,
        options,
    )


def _shell_command_id(command_id: str) -> str:
    return f"{int(command_id, 16) ^ (1 << 127):032x}"


def _start_wire_intent(
    source: str = "source",
    target: str = "target",
    options: SetupOptionsView = SETUP_OPTIONS,
) -> tuple[object, ...]:
    return ("start-plan", source, target, options.deletion_policy)


def _start(
    registry: TaskRegistry,
    command_id: str = "4" * 32,
    *,
    source: str = "source",
    target: str = "target",
    options: SetupOptionsView = SETUP_OPTIONS,
) -> TaskStartView:
    """Start a plan through the desktop Setup path: replay, shell, attach."""

    wire_intent = _start_wire_intent(source, target, options)
    replay = registry.replay_start(command_id, wire_intent)
    if replay is not None:
        return replay
    shell = registry.create_task_shell(_shell_command_id(command_id))
    return registry.start_setup_plan(
        shell.task_id,
        LocationCandidate.literal(source),
        LocationCandidate.literal(target),
        options,
        command_id=command_id,
        wire_intent=wire_intent,
    )


def _wait_terminal(dispatcher: Dispatcher, session_id: str) -> None:
    deadline = monotonic() + 5
    while monotonic() < deadline:
        record = dispatcher.get(session_id)
        if record.result is not None:
            return
        sleep(0.005)
    raise AssertionError(f"session did not reach terminal truth: {session_id}")


def _drain_until_record(
    registry: TaskRegistry,
    task_id: str,
    session_id: str,
    drain_ids,
):
    updates = []
    for _ in range(8):
        batch = registry.drain(
            task_id,
            session_id,
            next(drain_ids),
            replay_from=None,
        )
        updates.extend(batch.updates)
        if any(update.update_type == "record" for update in batch.updates):
            return updates
    raise AssertionError("terminal task record was not drained")


def _mark_terminal_drained(
    registry: TaskRegistry,
    start,
    terminal_record: SessionRecordView | None = None,
) -> None:
    task = registry._tasks[start.task_id]
    with task.condition:
        execution = task.execution_session_id == start.session_id
        task.terminal_record = terminal_record or replace(
            _record(
                kind=EXECUTION_KIND if execution else PLAN_KIND,
                supports_pause=execution,
            ),
            session_id=start.session_id,
            started_at="2026-01-01T00:00:00+00:00" if execution else None,
        )
        task.terminal_pending = True
        task.condition.notify_all()
    for index in range(2):
        drained = registry.drain(
            start.task_id,
            start.session_id,
            DRAIN if index == 0 else "9" * 32,
            replay_from=None,
        )
        if any(update.update_type == "record" for update in drained.updates):
            return
        assert drained.updates and drained.updates[-1].event.body_type == "Gap"
    raise AssertionError("terminal task record was not drained")


def _inventory_read_registry(*, selected_paths=(), subtree_roots=(), path="one.txt"):
    from namisync.core.models import EntryKind, VolumeId, ScanWarning, ScanWarningCode
    from namisync.db.repositories import InventoryPresence, InventorySnapshot
    from namisync.workflows import (RecallSummary, InventoryDetails, LocationBinding, VolumeResolution,
        VolumeResolutionState, build_inventory_projection)
    from namisync.workflows.views import inventory_current_detail
    from _db_fixtures import NOW, file_stat, attestation

    stat = file_stat(identity_index=1)
    from namisync.core.pathing import normalize_relative_path
    row = InventorySnapshot("1", 1, path, normalize_relative_path(path), EntryKind.FILE, InventoryPresence.PRESENT,
        stat, attestation(stat), NOW, NOW, "scope", None, None, None, None, None)
    projection = build_inventory_projection(1, (row,), (
        ScanWarning(ScanWarningCode.ACCESS_DENIED, "warning", "unreadable"),))
    binding = LocationBinding(VolumeId("test", "NTFS"), "", "C:\\", ("C:\\",), False, location_id=1)
    details = InventoryDetails(REQUEST, VolumeResolution(VolumeResolutionState.RESOLVED,
        binding, r"C:\root", "C:\\"), location_id=1, observed_count=1, complete=False,
        selected_paths=selected_paths, subtree_roots=subtree_roots, recall=RecallSummary())
    class Service(_Service):
        def __init__(self):
            super().__init__()
            self.detail = inventory_current_detail(row)
            self.detail_calls = []
            self.before_detail = lambda: None
        def get_task_inventory_projection(self, task_id, request_id):
            self.projection_calls += 1
            assert request_id == REQUEST
            return projection, details
        def read_inventory_detail(self, location_id, row_id):
            self.detail_calls.append((location_id, row_id))
            self.before_detail()
            return self.detail
    registry, service = _registry(Service())
    start = _start(registry)
    registry._tasks[start.task_id].task_kind = "inventory"
    _mark_terminal_drained(registry, start, replace(_record(kind="inventory", supports_pause=False), session_id=start.session_id))
    return registry, service, start, projection
