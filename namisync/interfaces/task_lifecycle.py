"""Private application ownership for task and session lifecycle effects."""

from __future__ import annotations

from contextlib import nullcontext
from dataclasses import dataclass, field
from hashlib import sha256
import re
from threading import Condition, Lock
from time import monotonic
from typing import Callable, Literal
from uuid import uuid4

from namisync.interfaces.task_port import RestoredTask, TASK_EFFECT_CAPACITY


IDLE_MAINTENANCE_ADMISSION_TIMEOUT_SECONDS = 5.0
_OPAQUE_ID = re.compile(r"[0-9a-f]{32}")
_ANY_TASK = object()
_PLAN_EFFECT_KINDS = frozenset({"plan", "task-plan"})
_TASK_EFFECT_KINDS = frozenset({
    "task-execution",
    "task-inventory",
    "task-integrity",
})
_AUXILIARY_TASK_EFFECT_KINDS = frozenset({
    "task-inventory",
    "task-integrity",
})
_PLANLESS_INVENTORY_EFFECT_KINDS = frozenset({
    "task-inventory",
    "task-integrity",
})


class LifecycleReceiptConflictError(ValueError):
    """A lifecycle command id was reused for a different effect."""


class LifecycleAssociationError(LookupError):
    """A session or task does not name one live application association."""


class LifecycleTaskCapacityError(RuntimeError):
    """The bounded application task-effect set is full."""


class LifecycleTaskSlotReservedError(LifecycleTaskCapacityError):
    """Only the slot kept for replacing a task is left."""


class LifecycleTaskStartPendingError(RuntimeError):
    """A same-command task start still awaits its cleanup; the set is not full."""


class LifecycleMaintenanceTimeoutError(TimeoutError):
    """Admission waited too long for idle maintenance to settle."""


@dataclass(frozen=True, slots=True)
class StartReceipt:
    kind: str
    signature: tuple[object, ...]
    request_id: str
    session_id: str
    task_id: str | None


@dataclass(frozen=True, slots=True)
class TaskStartClaim:
    task_id: str
    replay: StartReceipt | None
    attached_shell: bool = False


@dataclass(frozen=True, slots=True)
class TaskShellClaim:
    task_id: str
    replay: bool


@dataclass(frozen=True, slots=True)
class AdmissionToken:
    identity: int


@dataclass(frozen=True, slots=True)
class AssociationToken:
    session_id: str
    identity: int


@dataclass(frozen=True, slots=True)
class PlanToken:
    request_id: str
    identity: int


@dataclass(frozen=True, slots=True)
class PlanMutationClaim:
    token: PlanToken
    claim_id: int
    replay: bool
    command_id: str | None
    signature: tuple[object, ...]


@dataclass(frozen=True, slots=True)
class PlanRetirementClaim:
    token: PlanToken
    claim_id: int


@dataclass(frozen=True, slots=True)
class ObservationClaim:
    token: AssociationToken
    claim_id: int


@dataclass(frozen=True, slots=True)
class SettlementClaim:
    token: AssociationToken
    claim_id: int
    close_task: bool


@dataclass(frozen=True, slots=True)
class AdmissionRollbackClaim:
    token: AdmissionToken
    claim_id: int
    session_id: str | None
    detail_owner: tuple[str, str] | None


@dataclass(frozen=True, slots=True)
class SettlementWork:
    claim: SettlementClaim
    session_id: str
    detail_owner: tuple[str, str] | None
    plan_token: PlanToken | None
    replay: bool


@dataclass(frozen=True, slots=True)
class SettlementBinding:
    task_id: str | None
    kind: str
    plan_token: PlanToken | None


@dataclass(slots=True)
class _TaskEffect:
    task_id: str
    command_id: str | None
    signature: tuple[object, ...]
    session_id: str | None = None
    admission_identity: int | None = None
    start_failed: bool = False
    # Its creation or its first start succeeded, so it outlives a failed start.
    published: bool = False
    start_command_id: str | None = None
    start_signature: tuple[object, ...] | None = None
    start_kind: str | None = None
    plan_token: PlanToken | None = None
    retirement_claim_id: int | None = None
    retiring: bool = False
    inventory_start_command_ids: set[str] = field(default_factory=set)
    execution_session_id: str | None = None
    # The service's record of the folders and options the task's first session
    # was admitted with; opaque here, and gone with the task.
    setup: object | None = None
    restored: RestoredTask | None = None


@dataclass(slots=True)
class _PlanEffect:
    identity: int
    request_id: str
    session_id: str
    mutation_receipts: dict[str, tuple[object, ...]]
    mutation_claim: PlanMutationClaim | None = None
    retirement_claim: PlanRetirementClaim | None = None


@dataclass(slots=True)
class _SessionAssociation:
    identity: int
    kind: str
    command_id: str | None
    signature: tuple[object, ...]
    task_id: str | None
    session_id: str | None
    detail_owner: tuple[str, str] | None = None
    rollback_claim: AdmissionRollbackClaim | None = None
    observation_claim: ObservationClaim | None = None
    request_id: str | None = None
    plan_token: PlanToken | None = None
    terminal_digest: bytes | None = None
    settlement_target: Literal["session", "task"] | None = None
    session_released: bool = False
    settlement_claim: SettlementClaim | None = None
    prior_session_id: str | None = None


class TaskLifecycle:
    """Own receipts, exact association, and logical lifecycle settlement.

    This aggregate never calls an adapter, observer, dispatcher, or runtime.
    Callers perform retry-safe physical cleanup outside the condition.
    """

    def __init__(
        self,
        *,
        task_capacity: int = TASK_EFFECT_CAPACITY,
    ) -> None:
        if isinstance(task_capacity, bool) or type(task_capacity) is not int:
            raise TypeError("task capacity must be an integer")
        if task_capacity <= 0 or task_capacity > TASK_EFFECT_CAPACITY:
            raise ValueError(
                f"task capacity must be between 1 and {TASK_EFFECT_CAPACITY}"
            )
        self._task_capacity = task_capacity
        self._condition = Condition(Lock())
        self._command_locks = tuple(Lock() for _ in range(64))
        self._start_receipts: dict[str, StartReceipt] = {}
        self._plans: dict[str, _PlanEffect] = {}
        self._admissions: dict[int, _SessionAssociation] = {}
        self._sessions: dict[str, _SessionAssociation] = {}
        self._tasks: dict[str, _TaskEffect] = {}
        # Retired tasks whose slots still count against capacity.
        self._retired_slots: set[str] = set()
        self._next_identity = 0
        self._next_claim_id = 0
        self._closed = False
        self._idle_maintenance = False
        self._waiting_admissions = 0

    def begin_idle_maintenance(self) -> bool:
        """Reserve a worker-free interval without calling outside this aggregate."""

        with self._condition:
            if (self._closed or self._idle_maintenance or self._admissions or self._waiting_admissions
                    or any(not association.session_released
                           for association in self._sessions.values())):
                return False
            self._idle_maintenance = True
            return True

    def end_idle_maintenance(self) -> None:
        with self._condition:
            self._idle_maintenance = False
            self._condition.notify_all()

    def command_guard(self, command_id: str | None):
        self._require_open()
        if command_id is None:
            return nullcontext()
        self._require_command_id(command_id)
        digest = sha256(
            command_id.encode("utf-8", errors="surrogatepass")
        ).digest()
        return self._command_locks[
            int.from_bytes(digest[:2], "big") % len(self._command_locks)
        ]

    def _require_open(self) -> None:
        with self._condition:
            if self._closed:
                raise RuntimeError("service is closed")

    def replay_start(
        self,
        command_id: str | None,
        kind: str,
        signature: tuple[object, ...],
    ) -> StartReceipt | None:
        self._require_signature(signature)
        if command_id is None:
            return None
        self._require_command_id(command_id)
        with self._condition:
            while True:
                if self._closed:
                    raise RuntimeError("service is closed")
                receipt = self._start_receipts.get(command_id)
                if receipt is None:
                    return None
                if receipt.kind != kind or receipt.signature != signature:
                    raise LifecycleReceiptConflictError(
                        "command_id was reused for a different command"
                    )
                association = self._sessions.get(receipt.session_id)
                if association is None:
                    task = self._tasks.get(receipt.task_id)
                    if (receipt.kind in _TASK_EFFECT_KINDS and task is not None
                            and command_id in task.inventory_start_command_ids
                            and not task.retiring and task.retirement_claim_id is None):
                        return receipt
                    self._start_receipts.pop(command_id, None)
                    return None
                if (
                    association.command_id != command_id
                    or association.request_id != receipt.request_id
                    or association.task_id != receipt.task_id
                ):
                    raise RuntimeError(
                        "start receipt belongs to another association"
                    )
                settlement = association.settlement_claim
                blocks_replay = (
                    receipt.task_id is None
                    and (
                        settlement is not None
                        or association.settlement_target is not None
                    )
                ) or (
                    receipt.task_id is not None
                    and (
                        (
                            settlement is not None
                            and settlement.close_task
                        )
                        or association.settlement_target == "task"
                    )
                )
                if not blocks_replay:
                    return receipt
                if settlement is None:
                    raise LifecycleAssociationError(
                        "session settlement remains pending"
                    )
                self._condition.wait()

    def _begin_start(
        self,
        command_id: str,
        kind: str,
        signature: tuple[object, ...],
        eligible: Callable[[], _TaskEffect],
        *,
        task_id: str | None = None,
        request_id: str | None = None,
        attached_shell: bool = False,
    ) -> TaskStartClaim:
        """Claim one task start: shared prefix, the caller's flavour predicate,
        shared suffix. ``eligible`` runs under the condition and returns the
        target task; a new-task predicate returns an uninserted minted task.
        """

        self._require_command_id(command_id)
        if type(kind) is not str or not kind:
            raise ValueError("task start kind must be a nonempty string")
        if request_id is not None:
            self._require_opaque_id(
                request_id,
                "inventory request id"
                if kind in _AUXILIARY_TASK_EFFECT_KINDS
                else "plan request id",
            )
        self._require_signature(signature)
        replay = self.replay_start(command_id, kind, signature)
        if replay is not None:
            if replay.task_id is None or (
                task_id is not None and replay.task_id != task_id
            ):
                raise LifecycleReceiptConflictError(
                    "task command replay belongs to another task"
                )
            return TaskStartClaim(replay.task_id, replay, attached_shell)
        with self._condition:
            if self._closed:
                raise RuntimeError("service is closed")
            # Command-id facts precede task eligibility, as replay does: a
            # failed start whose cleanup is deferred keeps its id stamped.
            holder = next(
                (
                    other
                    for other in self._tasks.values()
                    if other.start_command_id == command_id
                ),
                None,
            )
            # A new task (no task_id) whose holder is this command's own
            # pending task is left to the new-task predicate's cleanup check.
            if holder is not None and not (
                task_id is None and holder.command_id == command_id
            ):
                raise LifecycleReceiptConflictError(
                    "command_id was reused for a different task start"
                )
            task = eligible()
            self._tasks[task.task_id] = task
            task.start_command_id = command_id
            task.start_signature = signature
            task.start_kind = kind
            task.start_failed = False
            return TaskStartClaim(task.task_id, None, attached_shell)

    def _new_task_locked(
        self, command_id: str, signature: tuple[object, ...],
        *, replacement: bool = False,
    ) -> _TaskEffect:
        """Mint an uninserted task; the shared suffix inserts it."""

        if any(task.command_id == command_id for task in self._tasks.values()):
            raise LifecycleTaskStartPendingError(
                "task start cleanup remains pending"
            )
        self._require_free_slot_locked(replacement=replacement)
        return _TaskEffect(self._mint_task_id_locked(), command_id, signature)

    def _blank_shell_locked(self, task_id: str) -> _TaskEffect:
        task = self._tasks.get(task_id)
        if (
            task is None
            or task.signature != ("task-shell",)
            or not task.published
            or task.session_id is not None
            or task.admission_identity is not None
            or task.start_command_id is not None
        ):
            raise LifecycleAssociationError("task shell is unavailable")
        return task

    def _plan_followup_locked(
        self, task_id: str, request_id: str, kind: str,
    ) -> _TaskEffect:
        """Admit the sole M1 follow-up session of one released plan task.

        A published execution refuses every later claim; only an exact
        receipt replays it. A start that fails before publication is retryable.
        """

        task = self._tasks.get(task_id)
        plan = self._plans.get(request_id)
        association = (
            None
            if task is None or task.session_id is None
            else self._sessions.get(task.session_id)
        )
        if (
            task is None
            or plan is None
            or task.retirement_claim_id is not None
            or task.retiring
            or task.plan_token != self._plan_token(plan)
            or association is None
            or association.plan_token != task.plan_token
            or not association.session_released
            or association.terminal_digest is None
            or association.settlement_claim is not None
            or task.admission_identity is not None
            or task.start_kind == kind
            or task.execution_session_id is not None
        ):
            raise LifecycleAssociationError("task follow-up is unavailable")
        return task

    def _inventory_activity_locked(
        self, task_id: str, request_id: str,
    ) -> _TaskEffect:
        """Admit a fresh scan or integrity session after the exact prior release."""

        task = self._tasks.get(task_id)
        prior = None if task is None else self._sessions.get(task.session_id)
        if (task is None or prior is None or prior.kind not in _TASK_EFFECT_KINDS
                or prior.request_id != request_id or not prior.session_released
                or prior.terminal_digest is None or prior.settlement_claim is not None
                or prior.observation_claim is not None
                or (task.plan_token is not None and prior.plan_token != task.plan_token) or task.retiring
                or task.retirement_claim_id is not None or task.admission_identity is not None
                or (task.start_command_id is not None
                    and task.start_command_id not in self._start_receipts)):
            raise LifecycleAssociationError("inventory refresh is unavailable")
        return task

    def _replacement_locked(
        self, old_task_id: str, session_id: str, command_id: str,
        signature: tuple[object, ...],
    ) -> _TaskEffect:
        """Mint the task that replaces one whose latest session is released.

        The replaced task is only checked: it stays until its own Close.
        """

        task = self._tasks.get(old_task_id)
        if task is not None and task.restored is not None:
            if not task.restored.can_restart or task.restored.saved.session_id != session_id:
                raise LifecycleAssociationError("task cannot be replaced")
            return self._new_task_locked(command_id, signature, replacement=True)
        latest = None if task is None else self._sessions.get(task.session_id)
        if (task is None or latest is None or task.setup is None
                or task.session_id != session_id or not latest.session_released
                or latest.terminal_digest is None or latest.settlement_claim is not None
                or latest.observation_claim is not None or task.retiring
                or task.retirement_claim_id is not None or task.admission_identity is not None
                or (task.start_command_id is not None
                    and task.start_command_id not in self._start_receipts)):
            raise LifecycleAssociationError("task cannot be replaced")
        return self._new_task_locked(command_id, signature, replacement=True)

    def begin_task_replacement(
        self,
        old_task_id: str,
        session_id: str,
        command_id: str,
        kind: str,
        signature: tuple[object, ...],
    ) -> TaskStartClaim:
        """Claim the first session of a new task that replaces a finished one."""

        return self._begin_start(
            command_id, kind, signature,
            lambda: self._replacement_locked(
                old_task_id, session_id, command_id, signature,
            ),
        )

    def begin_task_start(
        self,
        command_id: str,
        signature: tuple[object, ...],
    ) -> TaskStartClaim:
        return self._begin_start(
            command_id, "task-plan", signature,
            lambda: self._new_task_locked(command_id, signature),
        )

    def begin_task_shell_start(
        self,
        task_id: str,
        command_id: str,
        kind: str,
        signature: tuple[object, ...],
    ) -> TaskStartClaim:
        """Atomically claim the first session of one published blank task."""

        return self._begin_start(
            command_id, kind, signature,
            lambda: self._blank_shell_locked(task_id),
            task_id=task_id, attached_shell=True,
        )

    def begin_task_followup(
        self,
        task_id: str,
        request_id: str,
        command_id: str,
        kind: str,
        signature: tuple[object, ...],
    ) -> TaskStartClaim:
        """Claim the sole M1 follow-up session of one released plan task."""

        if kind != "task-execution":
            raise ValueError("task follow-up kind is unavailable")
        return self._begin_start(
            command_id, kind, signature,
            lambda: self._plan_followup_locked(task_id, request_id, kind),
            task_id=task_id, request_id=request_id,
        )

    def abort_task_start(self, task_id: str) -> None:
        with self._condition:
            task = self._tasks.get(task_id)
            if task is None:
                return
            task.start_failed = True
            if task.admission_identity is None and (
                task.session_id is None
                or (
                    task.plan_token is not None
                    and task.start_kind == "task-execution"
                )
                or task.start_kind in _AUXILIARY_TASK_EFFECT_KINDS
            ):
                self._finish_failed_task_start_locked(task)
            self._condition.notify_all()

    def begin_task_inventory_refresh(
        self, task_id: str, request_id: str, command_id: str,
        signature: tuple[object, ...],
    ) -> TaskStartClaim:
        """Claim a fresh scan after the exact prior inventory release."""
        return self._begin_start(
            command_id, "task-inventory", signature,
            lambda: self._inventory_activity_locked(task_id, request_id),
            task_id=task_id, request_id=request_id,
        )

    def begin_task_inventory_integrity(
        self, task_id: str, request_id: str, command_id: str,
        signature: tuple[object, ...],
    ) -> TaskStartClaim:
        return self._begin_start(
            command_id, "task-integrity", signature,
            lambda: self._inventory_activity_locked(task_id, request_id),
            task_id=task_id, request_id=request_id,
        )

    def begin_inventory_visibility(self, task_id: str, request_id: str) -> ObservationClaim:
        """Hold a released inventory association until its visibility work settles."""
        with self._condition:
            task = self._tasks.get(task_id)
            association = None if task is None else self._sessions.get(task.session_id)
            if (self._closed or task is None or association is None
                    or association.kind not in _TASK_EFFECT_KINDS or association.request_id != request_id
                    or not association.session_released or association.terminal_digest is None
                    or association.settlement_claim is not None or association.observation_claim is not None
                    or task.admission_identity is not None or task.retiring
                    or task.retirement_claim_id is not None
                    or (task.start_command_id is not None and task.start_command_id not in self._start_receipts)):
                raise LifecycleAssociationError("inventory visibility is unavailable")
            claim = ObservationClaim(self._association_token(association), self._mint_claim_id_locked())
            association.observation_claim = claim
            return claim

    def begin_task_shell(self, command_id: str) -> TaskShellClaim:
        """Reserve or replay one process-live task without domain work."""

        self._require_command_id(command_id)
        signature = ("task-shell",)
        with self._condition:
            if self._closed:
                raise RuntimeError("service is closed")
            if command_id in self._start_receipts:
                raise LifecycleReceiptConflictError(
                    "command_id was reused for a different command"
                )
            for task in self._tasks.values():
                if task.command_id != command_id:
                    continue
                if task.signature != signature or not task.published:
                    raise LifecycleReceiptConflictError(
                        "command_id was reused for a different command"
                    )
                if task.session_id is not None or task.admission_identity is not None:
                    raise LifecycleAssociationError("task shell is unavailable")
                return TaskShellClaim(task.task_id, True)
            self._require_free_slot_locked()
            task_id = self._mint_task_id_locked()
            self._tasks[task_id] = _TaskEffect(
                task_id,
                command_id,
                signature,
            )
            return TaskShellClaim(task_id, False)

    def complete_task_shell(self, claim: TaskShellClaim) -> None:
        if claim.replay:
            return
        with self._condition:
            task = self._tasks.get(claim.task_id)
            if (
                task is None
                or task.signature != ("task-shell",)
                or task.published
                or task.session_id is not None
                or task.admission_identity is not None
                or task.start_command_id is not None
            ):
                raise LifecycleAssociationError("task shell claim is stale")
            task.published = True
            self._condition.notify_all()

    def abort_task_shell(self, claim: TaskShellClaim) -> None:
        if claim.replay:
            return
        with self._condition:
            task = self._tasks.get(claim.task_id)
            if (
                task is not None
                and task.signature == ("task-shell",)
                and not task.published
                and task.session_id is None
                and task.admission_identity is None
            ):
                self._release_slot_locked(claim.task_id)

    def restore_task(self, restored: RestoredTask, setup: object) -> None:
        """Count a cold Setup and adopt any original session without a fresh start."""

        with self._condition:
            task_id = restored.saved.task_id
            if self._closed or task_id in self._tasks or task_id in self._retired_slots:
                raise LifecycleAssociationError("task cannot be reopened")
            self._require_free_slot_locked(replacement=True)
            self._tasks[task_id] = task = _TaskEffect(
                task_id, None, ("restored",), published=True, setup=setup, restored=restored,
            )
            if restored.held:
                saved = restored.saved
                task.restored = None
                task.session_id = saved.session_id
                if saved.execution is not None:
                    request_id = saved.execution.plan_request_id
                    self._next_identity += 1
                    plan = _PlanEffect(self._next_identity, request_id, saved.session_id, {})
                    self._plans[request_id] = plan
                    task.plan_token = self._plan_token(plan)
                    task.execution_session_id = saved.session_id
                self._next_identity += 1
                self._sessions[saved.session_id] = _SessionAssociation(
                    self._next_identity, "task-execution" if saved.execution else "task-integrity",
                    None, ("restored",), task_id, saved.session_id,
                    ("execution" if saved.execution else "inventory", saved.request_id),
                    request_id=saved.request_id, plan_token=task.plan_token,
                )

    def interrupt_saved_task(self, restored: RestoredTask) -> None:
        """Retire the cold association without inventing a run outcome."""
        saved = restored.saved
        with self._condition:
            task = self._tasks[saved.task_id]
            if task.session_id != saved.session_id or task.signature != ("restored",):
                raise LifecycleAssociationError("saved task changed")
            self._sessions.pop(saved.session_id)
            if task.plan_token is not None:
                self._plans.pop(task.plan_token.request_id)
            task.session_id = task.execution_session_id = task.plan_token = None
            task.restored = restored

    def close_restored_task(
        self, task_id: str, prior_session_id: str, retire: Callable[[], None],
    ) -> None:
        with self._condition:
            task = self._tasks.get(task_id)
            if (self._closed or task is None or task.restored is None
                    or task.restored.saved.session_id != prior_session_id):
                raise LifecycleAssociationError("restored task is unavailable")
        retire()
        with self._condition:
            if self._tasks.get(task_id) is task:
                self._retire_task_locked(task_id)

    def close_task_shell(self, task_id: str) -> None:
        """Retire one exact published task that never owned a session; its slot stays counted."""

        if type(task_id) is not str or re.fullmatch(r"task-[0-9a-f]{32}", task_id) is None:
            raise LifecycleAssociationError("task shell is unavailable")
        with self._condition:
            if self._closed:
                raise LifecycleAssociationError("task shell is unavailable")
            task = self._tasks.get(task_id)
            if (
                task is None
                or task.signature != ("task-shell",)
                or not task.published
                or task.session_id is not None
                or task.admission_identity is not None
                or task.start_command_id is not None
            ):
                raise LifecycleAssociationError("task shell is unavailable")
            self._retire_task_locked(task_id)

    def release_task_slot(self, task_id: str) -> None:
        """Free one retired task's slot."""

        with self._condition:
            if task_id in self._retired_slots:
                self._release_slot_locked(task_id)

    def request_tasks(self, request_ids: tuple[str, ...]) -> dict[str, str]:
        """Each of these requests or sessions that a live task holds, to that task.

        A task holds its current plan's request, and the id and request of
        each session published for it; a session not yet published has no
        request here, so its request maps to no task.
        """

        wanted = set(request_ids)
        with self._condition:
            found = {
                name: association.task_id
                for session_id, association in self._sessions.items()
                for name in (session_id, association.request_id)
                if name in wanted
                and association.task_id is not None
                and association.task_id in self._tasks
            }
            for task_id, task in self._tasks.items():
                if task.plan_token is not None and task.plan_token.request_id in wanted:
                    found[task.plan_token.request_id] = task_id
            return found

    def require_plan(self, request_id: str) -> PlanToken:
        """Return the token installed by an admitted plan start."""

        self._require_opaque_id(request_id, "plan request id")
        with self._condition:
            if self._closed:
                raise RuntimeError("service is closed")
            plan = self._plans.get(request_id)
            if plan is None:
                raise LifecycleAssociationError("plan token is retired")
            identity = plan.identity
            while plan.retirement_claim is not None:
                self._condition.wait()
                if self._closed:
                    raise RuntimeError("service is closed")
                plan = self._plans.get(request_id)
                if plan is None or plan.identity != identity:
                    raise LifecycleAssociationError("plan token is retired")
            return self._plan_token(plan)

    def begin_plan_mutation(
        self,
        token: PlanToken,
        command_id: str | None,
        signature: tuple[object, ...],
    ) -> PlanMutationClaim:
        self._require_signature(signature)
        if command_id is not None:
            self._require_command_id(command_id)
        with self._condition:
            if self._closed:
                raise RuntimeError("service is closed")
            plan = self._plan_locked(token)
            while (
                plan.retirement_claim is not None
                or plan.mutation_claim is not None
            ):
                self._condition.wait()
                if self._closed:
                    raise RuntimeError("service is closed")
                plan = self._plan_locked(token)
            if command_id is not None:
                prior = plan.mutation_receipts.get(command_id)
                if prior is not None:
                    if prior != signature:
                        raise LifecycleReceiptConflictError(
                            "command_id was reused for a different "
                            "selection mutation"
                        )
                    return PlanMutationClaim(
                        token,
                        0,
                        True,
                        command_id,
                        signature,
                    )
            claim = PlanMutationClaim(
                token,
                self._mint_claim_id_locked(),
                False,
                command_id,
                signature,
            )
            plan.mutation_claim = claim
            return claim

    def complete_plan_mutation(self, claim: PlanMutationClaim) -> None:
        if claim.replay:
            raise RuntimeError("replayed mutation has no effect claim")
        with self._condition:
            plan = self._plan_mutation_claim_locked(claim)
            if claim.command_id is not None:
                prior = plan.mutation_receipts.get(claim.command_id)
                if prior is not None and prior != claim.signature:
                    raise LifecycleReceiptConflictError(
                        "command_id raced with a different selection mutation"
                    )
                plan.mutation_receipts[claim.command_id] = claim.signature
            plan.mutation_claim = None
            self._condition.notify_all()

    def abandon_plan_mutation(self, claim: PlanMutationClaim) -> None:
        if claim.replay:
            return
        with self._condition:
            plan = self._plans.get(claim.token.request_id)
            if (
                plan is None
                or plan.identity != claim.token.identity
                or plan.mutation_claim != claim
            ):
                return
            plan.mutation_claim = None
            self._condition.notify_all()

    def begin_plan_retirement(
        self,
        token: PlanToken,
    ) -> PlanRetirementClaim | None:
        """Reserve the exact plan, or report that its token is retired."""

        with self._condition:
            if self._closed:
                raise RuntimeError("service is closed")
            plan = self._plans.get(token.request_id)
            while (
                plan is not None
                and plan.identity == token.identity
                and plan.retirement_claim is not None
            ):
                self._condition.wait()
                if self._closed:
                    raise RuntimeError("service is closed")
                plan = self._plans.get(token.request_id)
            if plan is None or plan.identity != token.identity:
                return None
            return self._reserve_plan_retirement_locked(plan)

    def complete_plan_retirement(self, claim: PlanRetirementClaim) -> None:
        with self._condition:
            plan = self._plans.get(claim.token.request_id)
            if plan is None:
                return
            self._validate_plan_retirement_locked(plan, claim)
            self._plans.pop(claim.token.request_id, None)
            self._condition.notify_all()

    def abandon_plan_retirement(self, claim: PlanRetirementClaim) -> None:
        with self._condition:
            plan = self._plans.get(claim.token.request_id)
            if (
                plan is None
                or plan.identity != claim.token.identity
                or plan.retirement_claim != claim
            ):
                return
            plan.retirement_claim = None
            self._condition.notify_all()

    def begin_admission(
        self,
        kind: str,
        command_id: str | None,
        signature: tuple[object, ...],
        *,
        task_id: str | None = None,
        detail_owner: tuple[str, str] | None = None,
    ) -> AdmissionToken:
        if type(kind) is not str or not kind:
            raise ValueError("effect kind must be a nonempty string")
        if command_id is not None:
            self._require_command_id(command_id)
        self._require_signature(signature)
        if detail_owner is not None and (
            type(detail_owner) is not tuple
            or len(detail_owner) != 2
            or any(type(part) is not str for part in detail_owner)
        ):
            raise TypeError("detail owner must be an exact string pair")
        with self._condition:
            deadline = monotonic() + IDLE_MAINTENANCE_ADMISSION_TIMEOUT_SECONDS
            while self._idle_maintenance and not self._closed:
                remaining = deadline - monotonic()
                if remaining <= 0:
                    raise LifecycleMaintenanceTimeoutError("idle maintenance is pending")
                self._waiting_admissions += 1
                try:
                    self._condition.wait(remaining)
                finally:
                    self._waiting_admissions -= 1
            if self._closed:
                raise RuntimeError("service is closed")
            prior_session_id: str | None = None
            if task_id is not None:
                task = self._tasks.get(task_id)
                if (
                    task is None
                    or task.admission_identity is not None
                    or task.retirement_claim_id is not None
                    or task.retiring
                ):
                    raise LifecycleAssociationError(
                        "task is unavailable for admission"
                    )
                if task.session_id is not None:
                    prior = self._sessions.get(task.session_id)
                    if (
                        kind not in _TASK_EFFECT_KINDS
                        or prior is None
                        or not prior.session_released
                        or prior.terminal_digest is None
                        or (kind == "task-execution" and task.plan_token is None)
                        or (kind in _AUXILIARY_TASK_EFFECT_KINDS
                            and (prior.kind not in _TASK_EFFECT_KINDS
                                 or (task.plan_token is None and prior.kind not in _PLANLESS_INVENTORY_EFFECT_KINDS)
                                 or (task.plan_token is not None and prior.plan_token != task.plan_token)
                                 or prior.settlement_claim is not None or prior.observation_claim is not None))
                    ):
                        raise LifecycleAssociationError(
                            "task is unavailable for admission"
                        )
                    prior_session_id = task.session_id
                if (
                    task.start_command_id != command_id
                    or task.start_signature != signature
                    or task.start_kind != kind
                ):
                    raise LifecycleReceiptConflictError(
                        "task admission does not match its effect"
                    )
            self._next_identity += 1
            admission = _SessionAssociation(
                self._next_identity,
                kind,
                command_id,
                signature,
                task_id,
                None,
                detail_owner,
                prior_session_id=prior_session_id,
            )
            self._admissions[admission.identity] = admission
            if task_id is not None:
                task.admission_identity = admission.identity
            return AdmissionToken(admission.identity)

    def attach_session(
        self,
        token: AdmissionToken,
        session_id: str,
    ) -> AssociationToken:
        self._require_opaque_id(session_id, "session id")
        with self._condition:
            if self._closed:
                raise RuntimeError("service is closed")
            admission = self._admission_locked(token)
            if admission.rollback_claim is not None:
                raise LifecycleAssociationError("admission rollback is pending")
            if admission.session_id is not None:
                if admission.session_id == session_id:
                    return self._association_token(admission)
                raise RuntimeError("admission already has a session")
            if session_id in self._sessions:
                raise RuntimeError("dispatcher reused a session id")
            task = self._task_for_admission_locked(admission)
            admission.session_id = session_id
            if task is not None:
                task.session_id = session_id
            self._sessions[session_id] = admission
            self._condition.notify_all()
            return self._association_token(admission)

    def stage_start(self, token: AdmissionToken, session_id: str, request_id: str) -> str | None:
        """Check everything a desktop start needs before committing its recovery entry."""

        self._require_opaque_id(request_id, "request id")
        with self._condition:
            admission = self._admission_locked(token)
            task = self._task_for_association_locked(admission)
            if (self._closed or task is None or admission.session_id != session_id
                    or admission.rollback_claim is not None or task.admission_identity != token.identity
                    or admission.command_id in self._start_receipts
                    or (admission.kind in _PLAN_EFFECT_KINDS and request_id in self._plans)
                    or (admission.kind == "task-execution" and task.plan_token is None)):
                raise LifecycleAssociationError("task admission is stale")
            return admission.prior_session_id

    def publish_start(
        self, token: AdmissionToken, session_id: str, request_id: str, *,
        setup: object | None = None, committed: bool = False,
    ) -> tuple[AssociationToken, StartReceipt]:
        return self._publish_start(token, session_id, request_id, setup=setup, committed=committed)

    def recover_committed_start(
        self, token: AdmissionToken, session_id: str, request_id: str, setup: object | None,
    ) -> StartReceipt:
        """Complete or read back this exact staged association without resubmitting it."""
        return self._publish_start(token, session_id, request_id, setup=setup, committed=True)[1]

    def _publish_start(
        self,
        token: AdmissionToken,
        session_id: str,
        request_id: str,
        *,
        setup: object | None = None,
        committed: bool = False,
    ) -> tuple[AssociationToken, StartReceipt]:
        self._require_opaque_id(session_id, "session id")
        self._require_opaque_id(request_id, "request id")
        with self._condition:
            admission = self._admissions.get(token.identity)
            if admission is None:
                association = self._sessions.get(session_id)
                if (
                    association is not None
                    and association.identity == token.identity
                    and association.request_id == request_id
                ):
                    receipt = StartReceipt(
                        association.kind,
                        association.signature,
                        request_id,
                        session_id,
                        association.task_id,
                    )
                    if association.command_id is not None:
                        if self._start_receipts.get(
                            association.command_id
                        ) != receipt:
                            raise LifecycleAssociationError(
                                "published start receipt is unavailable"
                            )
                    return self._association_token(association), receipt
                raise LifecycleAssociationError("admission token is retired")
            if admission.rollback_claim is not None:
                raise LifecycleAssociationError("admission rollback is pending")
            if admission.session_id != session_id:
                raise LifecycleAssociationError(
                    "dispatcher published another admission session"
                )
            if self._closed and not committed:
                task = self._task_for_association_locked(admission)
                if task is not None:
                    task.start_failed = True
                raise RuntimeError("service is closed")
            receipt = StartReceipt(
                admission.kind,
                admission.signature,
                request_id,
                session_id,
                admission.task_id,
            )
            if admission.command_id is not None:
                existing = self._start_receipts.get(admission.command_id)
                if existing is not None and existing != receipt:
                    raise LifecycleReceiptConflictError(
                        "command_id raced with a different admitted session"
                    )
            task = self._task_for_association_locked(admission)
            if admission.kind in _PLAN_EFFECT_KINDS:
                # Plan request IDs are minted fresh by the service. Another
                # session under this ID is a collision, not a retirement
                # waiter or a reusable key.
                plan = self._plans.get(request_id)
                if plan is None:
                    self._next_identity += 1
                    plan = _PlanEffect(
                        self._next_identity,
                        request_id,
                        session_id,
                        {},
                    )
                    self._plans[request_id] = plan
                elif plan.session_id != session_id:
                    raise RuntimeError("plan request id was reused")
                admission.plan_token = self._plan_token(plan)
                if task is not None:
                    task.plan_token = admission.plan_token
            elif admission.kind == "task-execution":
                if task is None or task.plan_token is None:
                    raise RuntimeError("task execution lost its reviewed plan")
                admission.plan_token = task.plan_token
                task.execution_session_id = session_id
            elif admission.kind in _AUXILIARY_TASK_EFFECT_KINDS and task is not None and task.plan_token is not None:
                admission.plan_token = task.plan_token
            admission.request_id = request_id
            if admission.command_id is not None:
                self._start_receipts[admission.command_id] = receipt
            if task is not None:
                task.published = True
                task.admission_identity = None
                if setup is not None:
                    task.setup = setup
                if admission.kind in _AUXILIARY_TASK_EFFECT_KINDS:
                    assert admission.command_id is not None
                    task.inventory_start_command_ids.add(admission.command_id)
                    if admission.prior_session_id is not None:
                        prior = self._sessions[admission.prior_session_id]
                        if prior.command_id is not None:
                            task.inventory_start_command_ids.add(prior.command_id)
                        self._sessions.pop(admission.prior_session_id, None)
            self._admissions.pop(admission.identity, None)
            self._condition.notify_all()
            return self._association_token(admission), receipt

    def task_setup(self, task_id: str) -> tuple[object, str | None]:
        """A started task's Setup record, and its current plan's request."""

        with self._condition:
            task = self._tasks.get(task_id)
            if task is None or task.setup is None:
                raise LifecycleAssociationError("task Setup is unavailable")
            return task.setup, (
                None if task.plan_token is None else task.plan_token.request_id
            )

    def begin_admission_rollback(
        self,
        token: AdmissionToken,
    ) -> AdmissionRollbackClaim | None:
        with self._condition:
            admission = self._admissions.get(token.identity)
            while admission is not None and admission.rollback_claim is not None:
                self._condition.wait()
                if self._closed:
                    raise RuntimeError("service is closed")
                admission = self._admissions.get(token.identity)
            if admission is None:
                return None
            claim = AdmissionRollbackClaim(
                token,
                self._mint_claim_id_locked(),
                admission.session_id,
                admission.detail_owner,
            )
            admission.rollback_claim = claim
            return claim

    def complete_admission_rollback(
        self,
        claim: AdmissionRollbackClaim,
    ) -> None:
        with self._condition:
            admission = self._admissions.get(claim.token.identity)
            if admission is None:
                return
            admission = self._admission_rollback_claim_locked(claim)
            if admission.session_id is not None:
                self._retire_unpublished_association_locked(admission)
            self._retire_admission_locked(admission)
            self._condition.notify_all()

    def abandon_admission_rollback(
        self,
        claim: AdmissionRollbackClaim,
    ) -> None:
        with self._condition:
            admission = self._admissions.get(claim.token.identity)
            if (
                admission is None
                or admission.rollback_claim != claim
            ):
                return
            admission.rollback_claim = None
            self._condition.notify_all()

    def require_session(
        self,
        session_id: str,
        *,
        task_id: str | None | object = _ANY_TASK,
        live: bool = True,
    ) -> AssociationToken:
        with self._condition:
            if self._closed and live:
                raise LifecycleAssociationError("session is unavailable")
            association = self._sessions.get(session_id)
            self._validate_association_locked(
                association,
                task_id=task_id,
                require_live=live,
            )
            assert association is not None
            return self._association_token(association)

    def begin_observation(
        self,
        session_id: str,
        *,
        task_id: str | None | object = _ANY_TASK,
    ) -> ObservationClaim:
        with self._condition:
            if self._closed:
                raise LifecycleAssociationError("session is unavailable")
            association = self._sessions.get(session_id)
            self._validate_association_locked(
                association,
                task_id=task_id,
                require_live=True,
            )
            assert association is not None
            identity = association.identity
            while association.observation_claim is not None:
                self._condition.wait()
                if self._closed:
                    raise LifecycleAssociationError("session is unavailable")
                association = self._sessions.get(session_id)
                if association is None or association.identity != identity:
                    raise LifecycleAssociationError("session is unavailable")
                self._validate_association_locked(
                    association,
                    task_id=task_id,
                    require_live=True,
                )
                if association.settlement_claim is not None:
                    raise LifecycleAssociationError("session is retired")
            if association.settlement_claim is not None:
                raise LifecycleAssociationError("session is retired")
            claim_id = self._mint_claim_id_locked()
            claim = ObservationClaim(
                self._association_token(association),
                claim_id,
            )
            association.observation_claim = claim
            return claim

    def end_observation(self, claim: ObservationClaim) -> None:
        with self._condition:
            association = self._sessions.get(claim.token.session_id)
            if (
                association is None
                or association.identity != claim.token.identity
                or association.observation_claim != claim
            ):
                return
            association.observation_claim = None
            self._condition.notify_all()

    def begin_settlement(
        self,
        session_id: str,
        *,
        task_id: str | None | object = _ANY_TASK,
        close_task: bool,
    ) -> SettlementClaim:
        if type(close_task) is not bool:
            raise TypeError("close_task must be a bool")
        with self._condition:
            if self._closed:
                raise LifecycleAssociationError("session is unavailable")
            association = self._sessions.get(session_id)
            self._validate_association_locked(
                association,
                task_id=task_id,
                require_live=False,
            )
            assert association is not None
            identity = association.identity
            while True:
                if self._closed:
                    raise LifecycleAssociationError("session is unavailable")
                association = self._sessions.get(session_id)
                if association is None or association.identity != identity:
                    raise LifecycleAssociationError("session is unavailable")
                self._validate_association_locked(
                    association,
                    task_id=task_id,
                    require_live=False,
                )
                if association.settlement_claim is not None:
                    self._condition.wait()
                    continue
                if close_task and association.task_id is None:
                    raise LifecycleAssociationError("direct session has no task")
                if not close_task:
                    break
                task = self._tasks.get(association.task_id)
                if task is None or task.session_id != association.session_id:
                    raise LifecycleAssociationError(
                        "task close names a superseded session"
                    )
                if (
                    association.kind in _PLAN_EFFECT_KINDS
                    and task.start_kind == "task-execution"
                    and (
                        task.session_id == association.session_id
                        or task.admission_identity is not None
                    )
                ):
                    self._condition.wait()
                    continue
                break
            if not close_task and association.settlement_target == "task":
                raise LifecycleAssociationError("task close remains pending")
            if (
                close_task
                and association.task_id is not None
                and self._tasks[association.task_id].retirement_claim_id is not None
            ):
                raise RuntimeError("task retirement is already reserved")
            claim = SettlementClaim(
                self._association_token(association),
                self._mint_claim_id_locked(),
                close_task,
            )
            association.settlement_claim = claim
            if close_task:
                assert association.task_id is not None
                task = self._tasks[association.task_id]
                task.retirement_claim_id = claim.claim_id
            try:
                while association.observation_claim is not None:
                    self._condition.wait()
                    if self._closed:
                        raise LifecycleAssociationError(
                            "session is unavailable"
                        )
                    current = self._sessions.get(session_id)
                    if current is not association:
                        raise LifecycleAssociationError(
                            "session is unavailable"
                        )
            except BaseException:
                if association.settlement_claim == claim:
                    association.settlement_claim = None
                    if close_task and association.task_id is not None:
                        task = self._tasks.get(association.task_id)
                        if (
                            task is not None
                            and task.retirement_claim_id == claim.claim_id
                        ):
                            task.retirement_claim_id = None
                    self._condition.notify_all()
                raise
            return claim

    def confirm_settlement(
        self,
        claim: SettlementClaim,
        *,
        terminal_digest: bytes | None = None,
        dispatcher_truth_observed: bool = False,
    ) -> SettlementWork:
        with self._condition:
            association = self._settlement_claim_locked(claim)
            if type(dispatcher_truth_observed) is not bool:
                raise TypeError("dispatcher_truth_observed must be a bool")
            if self._closed:
                raise LifecycleAssociationError("session is unavailable")
            if (
                claim.close_task
                and association.kind in _PLAN_EFFECT_KINDS
                and association.plan_token is None
            ):
                raise RuntimeError("task plan identity is unavailable")
            self._reconcile_terminal_locked(
                association,
                terminal_digest=terminal_digest,
                dispatcher_truth_observed=dispatcher_truth_observed,
            )
            if claim.close_task:
                assert association.task_id is not None
                task = self._tasks.get(association.task_id)
                if task is None or task.retirement_claim_id != claim.claim_id:
                    raise LifecycleAssociationError(
                        "task retirement claim is stale"
                    )
                task.retiring = True
                association.settlement_target = "task"
            elif association.settlement_target is None:
                association.settlement_target = "session"
            replay = (
                not claim.close_task
                and association.task_id is not None
                and association.session_released
            )
            return SettlementWork(
                claim,
                claim.token.session_id,
                association.detail_owner,
                association.plan_token if claim.close_task else None,
                replay,
            )

    def complete_settlement(self, work: SettlementWork) -> None:
        with self._condition:
            association = self._settlement_claim_locked(work.claim)
            target = "task" if work.claim.close_task else "session"
            replay = (
                not work.claim.close_task
                and association.task_id is not None
                and association.session_released
            )
            expected = SettlementWork(
                work.claim,
                work.claim.token.session_id,
                association.detail_owner,
                association.plan_token if work.claim.close_task else None,
                replay,
            )
            if work != expected:
                raise LifecycleAssociationError("settlement work is stale")
            if association.settlement_target != target:
                raise RuntimeError("session settlement target is not sealed")
            if association.task_id is None:
                if association.terminal_digest is not None:
                    raise RuntimeError("direct session has terminal delivery state")
            elif association.terminal_digest is None:
                raise RuntimeError("task terminal truth is unavailable")
            if work.replay:
                association.settlement_claim = None
                self._condition.notify_all()
                return
            if work.claim.close_task:
                token = association.plan_token
                if work.plan_token != token:
                    raise RuntimeError("task plan identity changed")
                if token is not None:
                    plan = self._plans.get(token.request_id)
                    if plan is not None and plan.identity == token.identity:
                        raise RuntimeError("plan retirement remains pending")
                self._retire_association_locked(association)
            elif association.task_id is None:
                self._retire_association_locked(association)
            else:
                association.session_released = True
                association.settlement_claim = None
            self._condition.notify_all()

    def abandon_settlement(self, claim: SettlementClaim, *, save_refused: bool = False) -> None:
        with self._condition:
            association = self._sessions.get(claim.token.session_id)
            if (
                association is None
                or association.identity != claim.token.identity
                or association.settlement_claim != claim
            ):
                return
            association.settlement_claim = None
            if claim.close_task and association.task_id is not None:
                task = self._tasks.get(association.task_id)
                if (
                    task is not None
                    and task.retirement_claim_id == claim.claim_id
                ):
                    task.retirement_claim_id = None
                    if save_refused:
                        task.retiring = False
                        association.settlement_target = "session" if association.session_released else None
            self._condition.notify_all()

    def settlement_binding(self, work: SettlementWork) -> SettlementBinding:
        """Return the exact association sealed by confirmed settlement work."""

        with self._condition:
            association = self._settlement_claim_locked(work.claim)
            expected = SettlementWork(
                work.claim,
                work.claim.token.session_id,
                association.detail_owner,
                association.plan_token if work.claim.close_task else None,
                not work.claim.close_task
                and association.task_id is not None
                and association.session_released,
            )
            if work != expected:
                raise LifecycleAssociationError("settlement work is stale")
            return SettlementBinding(
                association.task_id,
                association.kind,
                association.plan_token,
            )

    def close(self) -> None:
        with self._condition:
            self._closed = True
            self._condition.notify_all()

    def retire_all(self) -> None:
        with self._condition:
            self._start_receipts.clear()
            self._plans.clear()
            self._admissions.clear()
            self._sessions.clear()
            for task_id in (*self._tasks, *self._retired_slots):
                self._release_slot_locked(task_id)
            self._condition.notify_all()

    @staticmethod
    def _reconcile_terminal_locked(
        association: _SessionAssociation,
        *,
        terminal_digest: bytes | None,
        dispatcher_truth_observed: bool,
    ) -> None:
        if association.task_id is None:
            if terminal_digest is not None or dispatcher_truth_observed:
                raise RuntimeError(
                    "direct session settlement has no adapter terminal fact"
                )
            return
        if type(terminal_digest) is not bytes or len(terminal_digest) != 32:
            raise RuntimeError(
                "delivered terminal truth disagrees with dispatcher truth"
            )
        if dispatcher_truth_observed:
            if association.terminal_digest is None:
                association.terminal_digest = terminal_digest
            elif association.terminal_digest != terminal_digest:
                raise RuntimeError(
                    "delivered terminal truth disagrees with dispatcher truth"
                )
            return
        if association.terminal_digest != terminal_digest:
            raise RuntimeError(
                "delivered terminal truth disagrees with dispatcher truth"
            )

    def _settlement_claim_locked(
        self,
        claim: SettlementClaim,
    ) -> _SessionAssociation:
        association = self._association_locked(claim.token)
        if association.settlement_claim != claim:
            raise LifecycleAssociationError("settlement claim is stale")
        return association

    def _admission_locked(self, token: AdmissionToken) -> _SessionAssociation:
        admission = self._admissions.get(token.identity)
        if admission is None:
            raise LifecycleAssociationError("admission token is retired")
        return admission

    def _admission_rollback_claim_locked(
        self,
        claim: AdmissionRollbackClaim,
    ) -> _SessionAssociation:
        admission = self._admission_locked(claim.token)
        if admission.rollback_claim != claim:
            raise LifecycleAssociationError("admission rollback claim is stale")
        if (
            admission.session_id != claim.session_id
            or admission.detail_owner != claim.detail_owner
        ):
            raise LifecycleAssociationError("admission rollback subject changed")
        return admission

    def _plan_locked(self, token: PlanToken) -> _PlanEffect:
        plan = self._plans.get(token.request_id)
        if plan is None or plan.identity != token.identity:
            raise LifecycleAssociationError("plan token is retired")
        return plan

    def _plan_mutation_claim_locked(
        self,
        claim: PlanMutationClaim,
    ) -> _PlanEffect:
        plan = self._plan_locked(claim.token)
        if (
            plan.mutation_claim != claim
        ):
            raise LifecycleAssociationError("plan mutation claim is stale")
        return plan

    def _reserve_plan_retirement_locked(
        self,
        plan: _PlanEffect,
    ) -> PlanRetirementClaim:
        if plan.retirement_claim is not None:
            raise RuntimeError("plan retirement is already reserved")
        claim_id = self._mint_claim_id_locked()
        claim = PlanRetirementClaim(self._plan_token(plan), claim_id)
        plan.retirement_claim = claim
        try:
            while plan.mutation_claim is not None:
                self._condition.wait()
                if self._closed:
                    raise RuntimeError("service is closed")
                current = self._plans.get(plan.request_id)
                if current is not plan:
                    raise LifecycleAssociationError("plan token is retired")
            return claim
        except BaseException:
            if (
                self._plans.get(plan.request_id) is plan
                and plan.retirement_claim == claim
            ):
                plan.retirement_claim = None
                self._condition.notify_all()
            raise

    @staticmethod
    def _validate_plan_retirement_locked(
        plan: _PlanEffect,
        claim: PlanRetirementClaim,
    ) -> None:
        if (
            plan.identity != claim.token.identity
            or plan.retirement_claim != claim
        ):
            raise LifecycleAssociationError("plan retirement claim is stale")

    def _association_locked(
        self,
        token: AssociationToken,
    ) -> _SessionAssociation:
        association = self._sessions.get(token.session_id)
        if association is None or association.identity != token.identity:
            raise LifecycleAssociationError("session association is stale")
        return association

    def _validate_association_locked(
        self,
        association: _SessionAssociation | None,
        *,
        task_id: str | None | object,
        require_live: bool,
    ) -> None:
        if (
            association is None
            or self._admissions.get(association.identity) is association
        ):
            raise LifecycleAssociationError("session is unavailable")
        if task_id is not _ANY_TASK and association.task_id != task_id:
            raise LifecycleAssociationError("task/session association is invalid")
        if require_live and association.settlement_target is not None:
            raise LifecycleAssociationError("session is retired")

    def _retire_unpublished_association_locked(
        self,
        association: _SessionAssociation,
    ) -> None:
        assert association.session_id is not None
        if self._sessions.get(association.session_id) is not association:
            raise LifecycleAssociationError("session association is stale")
        task = self._task_for_association_locked(association)
        self._sessions.pop(association.session_id)
        if task is not None:
            task.session_id = association.prior_session_id
            if task.start_failed:
                self._finish_failed_task_start_locked(task)

    def _retire_admission_locked(
        self,
        admission: _SessionAssociation,
    ) -> None:
        if self._admissions.get(admission.identity) is admission:
            self._admissions.pop(admission.identity, None)
        task = (
            None
            if admission.task_id is None
            else self._tasks.get(admission.task_id)
        )
        if task is not None:
            if task.admission_identity != admission.identity:
                raise LifecycleAssociationError("task admission is stale")
            task.admission_identity = None
            if task.start_failed and (task.session_id is None or task.start_kind in _AUXILIARY_TASK_EFFECT_KINDS):
                self._finish_failed_task_start_locked(task)

    def _retire_association_locked(
        self,
        association: _SessionAssociation,
    ) -> None:
        assert association.session_id is not None
        if self._sessions.get(association.session_id) is not association:
            raise LifecycleAssociationError("session association is stale")
        task = self._task_for_association_locked(association)
        retired = tuple(
            candidate
            for candidate in self._sessions.values()
            if candidate.task_id == association.task_id
        ) if task is not None else (association,)
        for candidate in retired:
            if candidate.session_id is not None:
                self._sessions.pop(candidate.session_id, None)
            if candidate.command_id is not None:
                self._start_receipts.pop(candidate.command_id, None)
        if task is not None:
            for command_id in task.inventory_start_command_ids:
                self._start_receipts.pop(command_id, None)
            self._retire_task_locked(task.task_id)

    def _task_for_association_locked(
        self,
        association: _SessionAssociation,
    ) -> _TaskEffect | None:
        if association.task_id is None:
            return None
        task = self._tasks.get(association.task_id)
        if task is None or task.session_id != association.session_id:
            raise LifecycleAssociationError("task/session association is stale")
        return task

    def _task_for_admission_locked(
        self,
        admission: _SessionAssociation,
    ) -> _TaskEffect | None:
        if admission.task_id is None:
            return None
        task = self._tasks.get(admission.task_id)
        if (
            task is None
            or task.admission_identity != admission.identity
        ):
            raise LifecycleAssociationError("task admission is stale")
        return task

    @staticmethod
    def _association_token(
        association: _SessionAssociation,
    ) -> AssociationToken:
        if association.session_id is None:
            raise LifecycleAssociationError("admission has no session")
        return AssociationToken(association.session_id, association.identity)

    @staticmethod
    def _plan_token(plan: _PlanEffect) -> PlanToken:
        return PlanToken(plan.request_id, plan.identity)

    def _mint_claim_id_locked(self) -> int:
        self._next_claim_id += 1
        return self._next_claim_id

    def _mint_task_id_locked(self) -> str:
        while True:
            token = uuid4().hex
            task_id = f"task-{token}"
            if task_id not in self._tasks and task_id not in self._retired_slots:
                return task_id

    def _require_free_slot_locked(self, *, replacement: bool = False) -> None:
        """Admit a new task to a free slot; the last one is for a replacement only."""

        occupied = len(self._tasks) + len(self._retired_slots)
        if occupied >= self._task_capacity:
            raise LifecycleTaskCapacityError("task capacity is exhausted")
        if not replacement and occupied == self._task_capacity - 1:
            raise LifecycleTaskSlotReservedError(
                "the last task slot is kept for a replacement"
            )

    def _retire_task_locked(self, task_id: str) -> None:
        """Remove a task while its slot stays counted."""

        self._release_slot_locked(task_id)
        self._retired_slots.add(task_id)

    def _release_slot_locked(self, task_id: str) -> None:
        """The only removal of a task slot."""

        self._tasks.pop(task_id, None)
        self._retired_slots.discard(task_id)
        self._condition.notify_all()

    def _finish_failed_task_start_locked(self, task: _TaskEffect) -> None:
        if task.published:
            task.start_command_id = None
            task.start_signature = None
            task.start_kind = None
            task.start_failed = False
            return
        self._release_slot_locked(task.task_id)

    @staticmethod
    def _require_command_id(command_id: str) -> None:
        if type(command_id) is not str or not command_id:
            raise ValueError("command_id must be nonempty")

    @staticmethod
    def _require_signature(signature: tuple[object, ...]) -> None:
        if type(signature) is not tuple:
            raise TypeError("lifecycle signature must be an exact tuple")
        pending = list(signature)
        while pending:
            value = pending.pop()
            if type(value) is tuple:
                pending.extend(value)
            elif type(value) not in {str, int, bool, type(None)}:
                raise TypeError(
                    "lifecycle signature values must be immutable scalars"
                )

    @staticmethod
    def _require_opaque_id(value: str, label: str) -> None:
        if type(value) is not str or _OPAQUE_ID.fullmatch(value) is None:
            raise ValueError(f"{label} must be 32 lowercase hex digits")


__all__ = [
    "AdmissionRollbackClaim",
    "AdmissionToken",
    "AssociationToken",
    "LifecycleAssociationError",
    "LifecycleReceiptConflictError",
    "LifecycleTaskCapacityError",
    "LifecycleTaskSlotReservedError",
    "LifecycleTaskStartPendingError",
    "ObservationClaim",
    "PlanMutationClaim",
    "PlanRetirementClaim",
    "PlanToken",
    "SettlementClaim",
    "SettlementWork",
    "StartReceipt",
    "TASK_EFFECT_CAPACITY",
    "TaskLifecycle",
    "TaskStartClaim",
]
