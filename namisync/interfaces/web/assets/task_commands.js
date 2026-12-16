// Task custody and observation recovery. The bridge owns delivery and Check.
import { closeTask, TaskCloseUncertainError, TerminalPresentationError, TerminalSessionReleaseError } from "./bridge.js";
import { sessionState as taskSessionState, closePending, closeManualReady, closeRecovery,
  startRecovery, admissionUncertain as taskAdmissionUncertain, executeAttemptOpen as taskExecuteAttemptOpen,
  observeRelease } from "./task_record.js";
import { isTerminalState, taskRecoveryActions } from "./task_status.js";
import { cause } from "./causes.js";

const UNKNOWN_OUTCOME_GUIDANCE = cause("outcome_unconfirmed");

// Fixed bridge refusals before session admission carry their own guidance.
export const START_ADMISSION_REFUSALS = new Set(["admission_busy", "maintenance_pending", "database_maintenance", "inventory_capacity", "task_capacity"]);

export function taskStartFailureMessage(error, fallback) {
  return cause(START_ADMISSION_REFUSALS.has(error?.code) ? error.code : fallback);
}

export function fixedOutcome(recovery) {
  return recovery?.state === "fixed-unknown";
}

export function checkableOutcome(recovery) {
  return recovery?.canCheck === true;
}

export function createTaskCommands({
  tasks, renderTasks, listedSessionStale, listingSession, batchTaskBlockReason,
  prepareClose, removeClosedTask, resumeReviewReads, setTaskRecoveryError, clearTaskRecoveryError,
  stopped, recovered, released,
}) {
  function fixedReviewForSession(task, attempt) {
    return fixedOutcome(attempt?.recovery) && task.snapshot.sessionId !== null
      && attempt.sessionId === task.snapshot.sessionId;
  }

  function taskCloseBlockReason(task) {
    if (closePending(task) && !closeManualReady(task)) {
      return closeRecovery(task)?.message ?? task.causes.closeMessage ?? cause("close_wait");
    }
    if (fixedOutcome(closeRecovery(task)) || fixedOutcome(startRecovery(task))
        || fixedOutcome(task.attempts.drain.releaseRecovery)
        || taskAdmissionUncertain(task)) return UNKNOWN_OUTCOME_GUIDANCE;
    if (taskExecuteAttemptOpen(task)) return cause("close_execution_in_flight");
    if (listedSessionStale(task)) return cause(listingSession() ? "execution_refresh_delayed" : "execution_refresh_retry");
    const inventory = task.attempts.inventoryAction;
    if ((inventory?.pending || inventory?.accepted)
        && !(inventory.reviewCommand && fixedReviewForSession(task, inventory))) {
      if (fixedOutcome(inventory.recovery)) return UNKNOWN_OUTCOME_GUIDANCE;
      return cause(checkableOutcome(inventory.recovery) ? "close_check_inventory" : "close_wait_inventory");
    }
    const control = task.attempts.executionControlAttempt;
    if (control?.independent) {
      if (fixedOutcome(control.recovery) && !fixedReviewForSession(task, control)) return UNKNOWN_OUTCOME_GUIDANCE;
      if (control.pending) return checkableOutcome(control.recovery)
        ? cause("close_check_cancel")
        : cause("close_wait_cancel");
    }
    if (!checkableOutcome(closeRecovery(task)) && !closeManualReady(task)
        && task.review.review !== null && task.review.review.pending !== null
        && !task.review.review.operation?.replaceable
        && !fixedReviewForSession(task, task.attempts.reviewOutcome)) {
      return checkableOutcome(task.review.review.recovery)
        || checkableOutcome(task.attempts.executionControlAttempt?.recovery)
        ? cause("close_check_review")
        : cause("close_wait_review");
    }
    return batchTaskBlockReason(task.id);
  }

  function current(task, id) {
    return tasks.get(task.id) === task && task.snapshot.sessionId === id;
  }

  function closeRetainedTask(taskId) {
    const task = tasks.get(taskId);
    if (!task) return;
    const recovery = closeRecovery(task);
    if (checkableOutcome(recovery)) {
      if (!recovery.checking) return recovery.check();
      return;
    }
    if (taskCloseBlockReason(task) !== null) return;
    prepareClose(task);
    return sendClose(task, closeManualReady(task));
  }

  // A pending host reply permits one automatic continuation on the exact
  // terminal session. Later requests need a deliberate Retry close.
  function continuePendingClose(task) {
    const attempt = task.attempts.close;
    if (attempt?.state === "waiting" && current(task, attempt.sessionId)
        && isTerminalState(taskSessionState(task))) return sendClose(task, true);
  }

  async function sendClose(task, continuation) {
    const attempt = { sessionId: task.snapshot.sessionId, state: "sending", recovery: null };
    task.attempts.close = attempt;
    task.causes.closeMessage = null;
    task.causes.error = null;
    renderTasks();
    const owns = () => current(task, attempt.sessionId) && task.attempts.close === attempt;
    let result;
    try {
      result = await closeTask(task.id, attempt.sessionId, (recovery) => {
        if (!owns()) return;
        attempt.recovery = recovery;
        renderTasks();
      });
    } catch (error) {
      if (!owns()) return;
      if (error instanceof TaskCloseUncertainError) {
        attempt.state = "uncertain";
      } else {
        attempt.state = "failed";
        attempt.recovery = null;
        task.causes.error = cause("close_refused");
      }
      resumeReviewReads(task);
      renderTasks();
      return;
    }
    if (!owns()) return;
    attempt.recovery = null;
    if (result.disposition === "closed") removeClosedTask(task);
    else if (continuation) {
      attempt.state = "retry";
      task.causes.closeMessage = cause("close_pending");
    } else {
      attempt.state = "waiting";
      continuePendingClose(task);
    }
    renderTasks();
  }

  function clearRecovery(task) {
    const drain = task.attempts.drain;
    drain.recoveryRetry = null;
    drain.recoverySessionId = null;
    drain.recoveryRunning = false;
    drain.drainUnavailable = false;
    if (!checkableOutcome(drain.releaseRecovery)) clearTaskRecoveryError(task);
  }

  function observeCustody(task, previous) {
    if (task.snapshot.sessionId !== previous.sessionId) {
      task.attempts.close = null;
      task.causes.closeMessage = null;
      task.attempts.drain.releaseRecovery = null;
      clearRecovery(task);
    } else if (task.snapshot.sessionReleased && !previous.sessionReleased) {
      task.attempts.drain.releaseRecovery = null;
      clearRecovery(task);
    }
    continuePendingClose(task);
  }

  function acceptTaskRefusal(task, sessionId, error, retry = null) {
    if (!current(task, sessionId)) {
      return;
    }
    const drainStopped = taskSessionState(task) === "active"
      && !(error instanceof TerminalPresentationError)
      && !(error instanceof TerminalSessionReleaseError);
    if (drainStopped) {
      task.attempts.drain.drainUnavailable = true;
      stopped(task);
    }
    if (error instanceof TerminalSessionReleaseError && error.checkable) {
      task.attempts.drain.releaseRecovery = null;
    }
    task.attempts.drain.recoveryRetry = retry ?? (typeof error?.retry === "function" ? error.retry : null);
    task.attempts.drain.recoverySessionId = sessionId;
    task.attempts.drain.recoveryRunning = false;
    if (error instanceof TerminalSessionReleaseError && !error.checkable) {
      renderTasks();
      return;
    }
    if (drainStopped && task.snapshot.sessionKind === "sync-execution") {
      setTaskRecoveryError(task, cause("task_updates_stopped"));
    } else {
      setTaskRecoveryError(task, task.attempts.drain.recoveryRetry === null
        ? cause("task_updates_stopped_close")
        : cause("task_recovery_paused"));
    }
    renderTasks();
  }

  function acceptTaskRecovery(task, sessionId) {
    if (!current(task, sessionId)) return;
    clearRecovery(task);
    renderTasks();
    if (task.review.executionWindowDirty || task.review.inventoryOverlayDirty) recovered(task);
  }

  function retryTaskUpdates(taskId) {
    const task = tasks.get(taskId);
    const recovery = taskRecoveryActions(task);
    if (!recovery.retryVisible || recovery.retryDisabled) return;
    if (task !== undefined && checkableOutcome(task.attempts.drain.releaseRecovery)
        && !task.attempts.drain.releaseRecovery.checking) {
      void task.attempts.drain.releaseRecovery.check();
      return;
    }
    if (
      task === undefined || task.attempts.drain.recoveryRunning || checkableOutcome(closeRecovery(task)) ||
      task.attempts.drain.recoverySessionId !== task.snapshot.sessionId ||
      typeof task.attempts.drain.recoveryRetry !== "function"
    ) return;
    task.attempts.drain.recoveryRunning = true;
    setTaskRecoveryError(task, cause("task_updates_reconnecting"));
    renderTasks();
    try {
      if (task.attempts.drain.recoveryRetry() === false) {
        task.attempts.drain.recoveryRunning = false;
        setTaskRecoveryError(task, cause("task_updates_unavailable"));
        renderTasks();
      }
    } catch (_error) {
      task.attempts.drain.recoveryRunning = false;
      setTaskRecoveryError(task, cause("task_updates_unavailable"));
      renderTasks();
    }
  }

  function acceptTaskRelease(task, sessionId) {
    if (!current(task, sessionId) || !observeRelease(task, sessionId)) return;
    task.attempts.drain.releaseRecovery = null;
    clearRecovery(task);
    released(task);
  }

  function acceptTaskReleaseDelay(task, sessionId, recovery) {
    if (!current(task, sessionId) || task.snapshot.sessionReleased) return;
    task.attempts.drain.releaseRecovery = recovery;
    task.attempts.drain.recoverySessionId = sessionId;
    renderTasks();
  }

  return { closeRetainedTask, taskCloseBlockReason, observeCustody, clearRecovery, continuePendingClose,
    acceptTaskRelease, acceptTaskReleaseDelay, acceptTaskRefusal, acceptTaskRecovery, retryTaskUpdates };
}
