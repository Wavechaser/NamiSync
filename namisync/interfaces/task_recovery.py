"""Service-owned desktop admission, replacement and retirement against the saved rail."""

from __future__ import annotations

from dataclasses import replace
from threading import Lock
from typing import Callable

from namisync.workflows import (
    EXECUTION_KIND, PLAN_KIND, RecoveryBrowse, RecoveryExecution, RecoveryFolder, RecoveryRefused,
    RecoveryQueue, RecoveryStore, RecoveryTask, RecoveryUncertain,
)


class TaskRecovery:
    def __init__(
        self, store: RecoveryStore, tasks: tuple[RecoveryTask, ...],
        order: Callable[[], tuple[str, ...]],
    ) -> None:
        self.store = store
        self.tasks = tasks
        self._saved = tasks
        self._order = order
        self._lock = Lock()
        self._unsaved: dict[str, tuple[str, str]] = {}
        self._uncertain = False

    def _save(self, tasks: list[RecoveryTask], body=None) -> None:
        if self._uncertain:
            raise RecoveryUncertain("Reopen NamiSync to check saved tasks.")
        desired = tuple(tasks)
        try:
            self.store.commit(self._saved, desired, body)
        except RecoveryUncertain:
            self._uncertain = True
            raise
        self.tasks = self._saved = desired

    def unsaved(self, request_id: str) -> bool:
        with self._lock:
            return any(request == request_id for request, _ in self._unsaved.values())

    def history_family(self, task_id: str) -> str:
        """Read before the dispatcher opens History, including for a new or unsaved plan."""
        with self._lock:
            return next((task.history_family for task in self.tasks if task.task_id == task_id), task_id)

    def admit(
        self, task_id: str, session_id: str, kind: str, request_id: str,
        prior_session: str | None, folders: tuple[RecoveryFolder, ...] | None,
        options: str | None, replacement: tuple[str, str, bool] | None,
        family_id: str, ledger_instance_id: str | None, execution: RecoveryExecution | None = None,
        queue: RecoveryQueue | None = None, body=None, *, browse: RecoveryBrowse | None = None,
    ) -> None:
        order = self._order()
        with self._lock:
            tasks = list(self.tasks)
            current = {task.task_id: task for task in tasks}
            if folders is None:
                old = current.get(task_id)
                if old is None or old.session_id != prior_session or old.close_only:
                    raise RecoveryRefused("The prior session is unavailable.")
                if kind == EXECUTION_KIND and (
                    execution is None or old.kind != PLAN_KIND or old.request_id != execution.plan_request_id
                ):
                    raise RecoveryRefused("The saved plan changed before execution.")
                tasks[tasks.index(old)] = replace(
                    old, kind=kind, request_id=request_id, session_id=session_id, unresolved=True,
                    family_id=family_id, ledger_instance_id=ledger_instance_id, execution=execution, queue=queue,
                )
                self._save(tasks, body)
                return
            if task_id in current or task_id in self._unsaved:
                raise RecoveryUncertain("Task identity is already in use.")
            child = RecoveryTask(
                task_id, folders, options, kind, request_id, session_id, kind != PLAN_KIND and browse is None,
                family_id=family_id, ledger_instance_id=ledger_instance_id, browse=browse,
            )
            if replacement is not None:
                old_id, old_session, retire = replacement
                old = current.get(old_id)
                if old is not None:
                    if (old.session_id != old_session or old.close_only
                            or any(task.predecessor_id == old_id for task in tasks)):
                        raise RecoveryRefused("The task to replace changed.")
                    if retire:
                        current[old_id] = replace(old, close_only=True)
                elif self._unsaved.get(old_id, (None, None))[1] != old_session:
                    raise RecoveryRefused("The task to replace is unavailable.")
                child = replace(
                    child, predecessor_id=old_id, predecessor_session=old_session,
                    predecessor_run=None if old is None else old.last_run or old.predecessor_run,
                )
            current[task_id] = child
            # Only the host orders tasks. Skip drafts and reservations whose
            # admissions have not committed, but never drop a saved identity.
            tasks = [current.pop(key) for key in order if key in current]
            if current:
                raise RecoveryRefused("The task list is incomplete.")
            try:
                self._save(tasks)
            except RecoveryRefused:
                if replacement is not None or kind != PLAN_KIND:
                    raise
                self._unsaved[task_id] = request_id, session_id

    def change_queue(self, sessions: tuple[str, ...], action: str) -> None:
        with self._lock:
            if self._uncertain:
                raise RecoveryUncertain("Reopen NamiSync to check saved tasks.")
            tasks = list(self.tasks)
            pending = set(sessions)
            for index, task in enumerate(tasks):
                if task.session_id not in pending or task.queue is None:
                    continue
                pending.remove(task.session_id)
                # Until custody and readiness a pending resume keeps its
                # original pause, even when held again.
                if task.queue.started_at is not None and action != "consume":
                    continue
                if action == "consume":
                    queue = None if task.queue.started_at is None else replace(task.queue, resuming=True)
                else:
                    queue = replace(task.queue, held=action == "hold")
                tasks[index] = replace(task, queue=queue)
            if pending:
                raise RecoveryUncertain("The saved queue changed. Reopen NamiSync.")
            if tuple(tasks) != self.tasks:
                self._save(tasks)

    def pause(self, record, items, gap, encode) -> bool:
        with self._lock:
            tasks = list(self.tasks)
            for index, task in enumerate(tasks):
                if task.session_id != record.session_id:
                    continue
                queue, body = encode(record, task, items)
                tasks[index] = replace(task, queue=replace(queue, held=True, audit_gap=gap))
                self._save(tasks, body)
                return True
            return False

    def clear(self, session_id):
        with self._lock:
            tasks = list(self.tasks)
            for index, task in enumerate(tasks):
                if task.session_id == session_id and task.queue is not None:
                    tasks[index] = replace(task, queue=None)
                    self._save(tasks)
                    return

    def open(self, saved: RecoveryTask, load):
        with self._lock:
            tasks = list(self.tasks)
            task = next((task for task in tasks if task.task_id == saved.task_id), None)
            if task is None or task.queue is None or task.queue.resuming or saved.queue is None:
                raise RecoveryRefused("Saved work is no longer available.")
            # Reconciliation may have updated the audit gap. An earlier
            # refused or interrupted open can also leave a different mark.
            queue = replace(saved.queue, audit_gap=task.queue.audit_gap, opening=task.queue.opening)
            if replace(saved, queue=queue) != task:
                raise RecoveryRefused("Saved work is no longer available.")
            marked = replace(task, queue=replace(task.queue, opening=True))
            tasks[tasks.index(task)] = marked
            self._save(tasks)
        try:
            result = load(marked)
        except RecoveryRefused:
            self.finish_open(marked)
            raise
        except Exception:
            # Stop can consume a never-started hold between two reads,
            # including before the first page or the Plan lookup.
            with self._lock:
                if not self._uncertain and not any(task is marked for task in self.tasks):
                    raise RecoveryRefused("Saved work is no longer available.") from None
            raise
        self.finish_open(marked)
        return result

    def finish_open(self, marked: RecoveryTask, *, invalid: bool = False) -> None:
        # Sibling commits retain the immutable row. A successor, even with
        # identical metadata, owns its own input and opening mark.
        with self._lock:
            tasks = list(self.tasks)
            for index, task in enumerate(tasks):
                if task is marked:
                    queue = None if invalid else replace(task.queue, opening=False)
                    tasks[index] = replace(task, queue=queue)
                    self._save(tasks)
                    return
            raise RecoveryRefused("Saved work is no longer available.")

    def release(
        self, task_id: str, session_id: str, last_run: str | None, degraded: bool,
        lost_inventory_audit: str | None,
    ) -> None:
        with self._lock:
            tasks = list(self.tasks)
            for index, task in enumerate(tasks):
                if task.task_id == task_id and task.session_id == session_id and (
                    task.unresolved or (task.browse is not None and task.browse.record)
                ):
                    tasks[index] = replace(
                        task, unresolved=False, last_run=last_run, degraded=degraded, queue=None,
                        lost_inventory_audit=lost_inventory_audit,
                        execution_ran=task.execution_ran or (task.kind == EXECUTION_KIND and last_run == task.request_id),
                    )
                    # A failed save cannot erase a run the user has seen.
                    # Carry these facts into the next successful transaction
                    # against the previous disk record.
                    self.tasks = tuple(tasks)
                    self._save(tasks)
                    return

    def retire(self, task_id: str, session_id: str, *, cleaned: bool = False) -> bool:
        """Return False when a replaced predecessor must finish its cleanup first."""
        with self._lock:
            if self._unsaved.get(task_id, (None, None))[1] == session_id:
                self._unsaved.pop(task_id)
                return True
            for task in self.tasks:
                if task.task_id == task_id:
                    if task.session_id != session_id:
                        raise RecoveryRefused("The task changed before Close.")
                    if task.close_only and not cleaned:
                        return False
                    self._save([other for other in self.tasks if other.task_id != task_id])
                    return True
            # Cleanup can be retried after the durable Close already landed.
            return True
