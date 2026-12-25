// Session commands own their submissions until an original reply or a
// matching observation settles them. Navigation only changes the visible review.
import {
  acknowledgeInventory, cancelTaskSession, controlExecution, controlIntegrity, OutcomeUnavailableError,
  refreshInventory, restoreInventory, startExecution, startInventoryIntegrity, StartPlanUncertainError,
} from "./bridge.js";
import {
  admissionUncertain as taskAdmissionUncertain, admissionUnresolved as taskAdmissionUnresolved,
  closeHoldsReview, controlState as taskControlState, observeVisibility,
  executeAttemptOpen as taskExecuteAttemptOpen, executionExists as taskExecutionExists,
  executionControlsCurrent, originalExecution, planCommand, planScopeReady, selectionCommitted, sessionState as taskSessionState, startRecovery,
} from "./task_record.js";
import { stopTarget, taskControls } from "./task_status.js";
import { checkableOutcome, fixedOutcome, taskStartFailureMessage } from "./task_commands.js";
import { cause } from "./causes.js";

function inventoryCommandId() {
  const bytes = new Uint8Array(16);
  globalThis.crypto.getRandomValues(bytes);
  return Array.from(bytes, (value) => value.toString(16).padStart(2, "0")).join("");
}

// The page's labels for the two visibility actions name the result.
function inventoryResultMessage(result, unconfirmed = false) {
  const label = result.action === "acknowledge" ? "Acknowledge missing" : "Restore visibility";
  return cause("inventory_result", { label, applied: result.applied, noop: result.noop,
    stale: result.stale, conflict: result.conflict, unresolved: result.unresolved_count,
    total: result.total, replaced: result.disposition === "ledger-replaced", unconfirmed });
}

export function createSessionCommands({
  ownsTask, renderTasks, currentReviewTask, currentInventoryTask, taskShown,
  executionConfirmation, rebaselineConfirmation, adoptTaskStart, refreshTasks, renewTaskList,
  followEligible, executionRefusalMessage, renewReviewAction, retainReviewOutcome,
  cancelReviewWindow, retireInventoryDetail, invalidateInventoryReview,
  readInventory, readPlan, readUncertainExecution, flushInventorySearch, abandonFolderCheck,
}) {
  function ownedAttemptRecovery(attempt, stillOwned, present = null) {
    return (recovery) => {
      if (!stillOwned()) return;
      attempt.recovery = recovery;
      present?.(recovery);
      renderTasks();
    };
  }

  function canCancelAfterFixedReviewOutcome(task) {
    const attempt = task.attempts.executionControlAttempt;
    const outcome = task.attempts.reviewOutcome;
    return fixedOutcome(outcome?.recovery) && outcome.sessionId === task.snapshot.sessionId
      && outcome.actionName !== "cancel"
      && taskExecutionExists(task) && taskSessionState(task) === "active"
      && task.snapshot.sessionId !== null && task.snapshot.sessionKind === "sync-execution"
      && !task.attempts.drain.drainUnavailable && !closeHoldsReview(task) && !fixedOutcome(startRecovery(task))
      && !fixedOutcome(task.attempts.drain.releaseRecovery) && !taskExecuteAttemptOpen(task)
      && taskControls(task).canStop
      && (attempt === null || (!attempt.pending && !checkableOutcome(attempt.recovery)
        && !(attempt.independent && (fixedOutcome(attempt.recovery) || attempt.accepted))));
  }

  // A receipt and a host observation can both answer the same submission.
  function settleExecutionAdmission(task) {
    const attempt = task.attempts.executionAttempt;
    if (attempt !== null && attempt.requestId === task.snapshot.planRequestId) {
      task.attempts.executionAttempt = null;
      attempt.dismiss?.();
      const review = task.review.review;
      if (review !== null) review.message = null;
    }
  }

  function holdUnconfirmedSave(attempt) {
    attempt.state = "save_uncertain";
    attempt.recovery = null;
    renderTasks();
  }

  // A list without a session cannot distinguish a refused save from an
  // unconfirmed commit. Keep the attempt until the Plan answers too.
  async function settleUnlistedExecution(task) {
    if (!taskAdmissionUncertain(task)) return;
    const attempt = task.attempts.executionAttempt;
    if (await readPlan(task) !== "adopted" || !ownsTask(task)) return;
    if (task.attempts.executionAttempt !== attempt) return;
    const review = task.review.review;
    if (review?.summary.selection_state === "save_uncertain") return holdUnconfirmedSave(attempt);
    settleExecutionAdmission(task);
    if (review !== null && !selectionCommitted(task) && review.pending === null) {
      review.message = cause("execution_not_started");
    }
    renderTasks();
  }

  function retireSessionCommands(task) {
    task.attempts.executionAttempt?.dismiss?.();
    task.attempts.inventoryAction?.dismiss?.();
    task.attempts.executionAttempt = null;
    task.attempts.inventoryAction = null;
    task.attempts.executionControlAttempt = null;
    task.attempts.stop = null;
  }

  // Stop a folder check, scan or planning; the task and its Setup stay. A folder
  // check ends here, so its start is never sent; a known session is asked to cancel.
  async function stopTask(task) {
    if (!ownsTask(task) || stopTarget(task)?.canStop !== true || abandonFolderCheck(task)) return;
    const { sessionId } = task.snapshot;
    const attempt = { actionName: "cancel", pending: true, accepted: false, superseded: false,
      refusal: null, recovery: null };
    const stillOwned = () => ownsTask(task) && task.attempts.stop === attempt;
    task.attempts.stop = attempt;
    try {
      const request = cancelTaskSession(task.id, sessionId, ownedAttemptRecovery(attempt, stillOwned));
      // The page says Cancel was requested only once it has been.
      renderTasks();
      const result = await request;
      if (!stillOwned()) return;
      attempt.pending = false;
      attempt.recovery = null;
      attempt.accepted = result.accepted;
      // Not accepted means the session ended or is already canceling, which its live status says.
      if (!result.accepted || attempt.superseded) task.attempts.stop = null;
    } catch (error) {
      if (!stillOwned()) return;
      attempt.pending = false;
      attempt.recovery = null;
      // The live status already says what a superseded request did.
      if (attempt.superseded) task.attempts.stop = null;
      else attempt.refusal = error instanceof OutcomeUnavailableError ? cause("stop_unconfirmed")
        : cause("control_refused", { action: "cancel" });
    }
    renderTasks();
  }

  async function checkStopOutcome(task) {
    const attempt = task.attempts.stop;
    if (!ownsTask(task) || !checkableOutcome(attempt?.recovery) || attempt.recovery.checking) return;
    try {
      await attempt.recovery.check();
    } catch (_error) {
      // The live recovery handle retains the original outcome.
    } finally {
      if (ownsTask(task) && task.attempts.stop === attempt) renderTasks();
    }
  }

  function observeStop(task, changed, ended, controlState) {
    const { stop } = task.attempts;
    if (stop === null) return;
    // A stop belongs to the session it was sent to, never to the task's next one.
    if (changed || ended) task.attempts.stop = null;
    else if (controlState !== null && !["pending", "held", "running"].includes(controlState)) {
      // The live lifecycle now says what the request did.
      if (stop.pending) stop.superseded = true;
      else task.attempts.stop = null;
    }
  }

  function observeSessionCommands(task, before, controlState = null) {
    const changed = before.sessionId !== task.snapshot.sessionId;
    const ended = taskSessionState(task) !== "active";
    observeStop(task, changed, ended, controlState);
    const { executionAttempt, executionControlAttempt: control, inventoryAction } = task.attempts;
    if (executionAttempt && task.snapshot.executionSessionId !== null
        && executionAttempt.requestId === task.snapshot.planRequestId) {
      settleExecutionAdmission(task);
    } else if (changed && executionAttempt) {
      task.attempts.executionAttempt = null;
      executionAttempt.dismiss?.();
    }
    if (changed && inventoryAction?.kind === "refresh") {
      // The listed session now supplies status. A delayed receipt cannot
      // move the task back to a different session or announce a new scan.
      inventoryAction.pending = false;
      inventoryAction.message = null;
      inventoryAction.recovery = null;
    } else if (changed || (inventoryAction?.kind === "integrity-control" && (ended || controlState !== null))) {
      task.attempts.inventoryAction = null;
      inventoryAction?.dismiss?.();
      if (inventoryAction?.kind === "integrity-start" && task.review.inventoryReview?.queuedSearchQuery != null) {
        flushInventorySearch(task);
        void readInventory(task, "refresh");
      }
    }
    // A refused independent Cancel can leave the controls before the
    // original Pause or Resume outcome reaches its session boundary.
    const outcome = task.attempts.reviewOutcome;
    if (outcome?.sessionId === before.sessionId && (changed || (ended && outcome.actionName !== "selection"))) {
      task.attempts.reviewOutcome = null;
    }
    if (!control || control.sessionId !== before.sessionId) return;
    if (changed || ended) {
      task.attempts.executionControlAttempt = null;
    } else if (controlState !== null) {
      // A lifecycle may return to the state at submission. A retained
      // acceptance still fences an independent Cancel after that round trip.
      control.liveMoved = controlState !== control.controlState;
      if (!control.pending && !checkableOutcome(control.recovery) && !fixedOutcome(control.recovery)
          && !(control.independent && control.accepted)) task.attempts.executionControlAttempt = null;
      else control.superseded = true;
    }
  }

  async function executeReviewedPlan(review, returnFocus) {
    const task = currentReviewTask(review);
    if (task !== null && taskAdmissionUnresolved(task)) {
      const attempt = task.attempts.executionAttempt;
      if (checkableOutcome(attempt.recovery) && !attempt.recovery.checking) await attempt.recovery.check();
      return;
    }
    if (
      task === null || closeHoldsReview(task) || review.pending !== null
      // An accepted execution is never requested again, whatever summary is shown.
      || !planScopeReady(task) || selectionCommitted(task)
      || taskExecuteAttemptOpen(task)
    ) return;
    const attempt = {
      review,
      taskId: task.id,
      requestId: review.summary.request_id,
      selectionRevision: review.summary.selection_revision,
      destructiveAcknowledged: review.summary.requires_destructive_confirmation,
      destructiveOperationCount: review.summary.destructive_operation_count,
      recovery: null,
      submissionStarted: false,
      state: review.summary.requires_destructive_confirmation ? "confirming" : "submitting",
    };
    task.attempts.executionAttempt = attempt;
    task.causes.startMessage = null;
    review.message = attempt.state === "confirming"
      ? cause("confirm_destructive")
      : cause("execution_starting");
    renderTasks();
    if (attempt.state === "confirming") {
      try {
        attempt.dismiss = executionConfirmation.show({
          destructiveOperationCount: attempt.destructiveOperationCount,
          returnFocus,
          onCancel: () => cancelReviewedExecution(task, attempt),
          onConfirm: () => { void submitReviewedExecution(task, attempt); },
        });
      } catch (_error) {
        task.attempts.executionAttempt = null;
        review.message = cause("confirmation_unavailable");
        renderTasks();
      }
      return;
    }
    await submitReviewedExecution(task, attempt);
  }

  function cancelReviewedExecution(task, attempt) {
    if (task.attempts.executionAttempt !== attempt || attempt.state !== "confirming") return;
    task.attempts.executionAttempt = null;
    if (task.review.review === attempt.review) {
      attempt.review.message = null;
    }
    renderTasks();
  }

  function reportExecutionRefusal(task, message) {
    task.attempts.executionAttempt = null;
    task.review.review.message = message;
    renderTasks();
  }

  async function submitReviewedExecution(task, attempt) {
    if (
      !ownsTask(task) || task.attempts.executionAttempt !== attempt
      || !["confirming", "submitting"].includes(attempt.state)
    ) return;
    if (attempt.submissionStarted) return;
    if (!planScopeReady(task) || task.review.review !== attempt.review
        || attempt.review.summary.request_id !== attempt.requestId
        || attempt.review.summary.selection_revision !== attempt.selectionRevision) {
      reportExecutionRefusal(task, cause("selection_changed_elsewhere"));
      return;
    }
    const submit = () => startExecution(
      attempt.taskId,
      attempt.requestId,
      attempt.selectionRevision,
      attempt.destructiveAcknowledged,
      ownedAttemptRecovery(attempt, () => ownsTask(task) && task.attempts.executionAttempt === attempt),
    );
    attempt.submissionStarted = true;
    attempt.state = "submitting";
    if (task.review.review !== null) {
      task.review.review.message = attempt.destructiveAcknowledged
        ? cause("execution_confirmed_starting")
        : cause("execution_starting");
    }
    renderTasks();
    try {
      const result = await submit();
      if (!ownsTask(task) || task.attempts.executionAttempt !== attempt) return;
      if (typeof result.task_id === "string") {
        adoptTaskStart(result, "sync-execution", "sync-plan");
        task.review.reviewSessionId = result.session_id;
        if (task.review.review === attempt.review && attempt.review.follow !== null) {
          attempt.review.follow.eligible = followEligible(attempt.review);
          attempt.review.follow.enabled = attempt.review.follow.eligible;
          attempt.review.follow.reads.renew();
          attempt.review.follow.anchorKey = null;
          attempt.review.follow.anchorIndex = null;
        }
        renderTasks();
        return;
      }
      if (result.state === "save_uncertain") return holdUnconfirmedSave(attempt);
      if (result.disposition === "preflight-refused") {
        reportExecutionRefusal(task, executionRefusalMessage(result.refusal));
        return;
      }
      reportExecutionRefusal(task, result.disposition === "confirmation-required"
        ? cause("confirmation_mismatch")
        : result.disposition === "conflict"
          ? cause("selection_changed_execute")
          : cause("execution_admission_running"));
      await readPlan(task);
    } catch (error) {
      if (!ownsTask(task) || task.attempts.executionAttempt !== attempt) return;
      const currentReview = task.review.review;
      if (error?.code === "save_uncertain") {
        holdUnconfirmedSave(attempt);
      } else if (error instanceof StartPlanUncertainError) {
        attempt.state = "uncertain";
        if (currentReview !== null) currentReview.message = null;
        readUncertainExecution(task);
        renderTasks();
      } else {
        reportExecutionRefusal(task, taskStartFailureMessage(error, (currentReview ?? attempt.review).summary.preflight_ready
          ? "execution_not_started" : "plan_refused"));
      }
    }
  }

  async function retryIndependentCancelOutcome(task, attempt) {
    if (task.attempts.executionControlAttempt !== attempt || fixedOutcome(attempt.recovery)
        || task.snapshot.sessionId !== attempt.sessionId || taskSessionState(task) !== "active") return;
    if (checkableOutcome(attempt.recovery)) await attempt.recovery.check();
  }

  async function controlReviewedExecution(review, actionName) {
    const task = currentReviewTask(review);
    const independentCancel = task !== null && actionName === "cancel"
      && canCancelAfterFixedReviewOutcome(task);
    if (
      task === null || !taskShown(task) || closeHoldsReview(task)
      || ((review?.pending ?? planCommand(task)) !== null && !independentCancel)
      || !taskExecutionExists(task) || task.snapshot.sessionKind !== "sync-execution"
      || taskSessionState(task) !== "active" || task.snapshot.sessionId === null
      || !executionControlsCurrent(task) || task.attempts.executionControlAttempt?.pending
      || (fixedOutcome(task.attempts.executionControlAttempt?.recovery) && !independentCancel)
    ) return;
    if (review !== null) renewReviewAction(review);
    const sessionId = task.snapshot.sessionId;
    const attempt = {
      sessionId,
      actionName,
      pending: true,
      refusal: null,
      recovery: null,
      independent: independentCancel,
      accepted: false,
      superseded: false,
      controlState: taskControlState(task),
      liveMoved: false,
    };
    task.attempts.executionControlAttempt = attempt;
    renderTasks();
    const stillOwned = () => ownsTask(task)
      && task.snapshot.sessionId === sessionId && task.attempts.executionControlAttempt === attempt;
    try {
      const result = await controlExecution(task.id, sessionId, actionName,
        ownedAttemptRecovery(attempt, stillOwned));
      if (!stillOwned() || taskSessionState(task) !== "active" || task.attempts.drain.drainUnavailable) return;
      if (result.accepted) attempt.accepted = true;
      else if (!attempt.liveMoved) attempt.refusal = cause("control_not_accepted", { action: actionName, detail: result.detail });
    } catch (error) {
      if (
        stillOwned() && taskSessionState(task) === "active" && !task.attempts.drain.drainUnavailable
        && (independentCancel || error instanceof OutcomeUnavailableError
          || !attempt.liveMoved)
      ) {
        if (independentCancel && error instanceof OutcomeUnavailableError) {
          attempt.refusal = null;
        } else if (!independentCancel && retainReviewOutcome(task, error, attempt)) {
          attempt.refusal = null;
        } else {
          attempt.refusal = cause("control_refused", { action: actionName });
        }
      }
    } finally {
      if (stillOwned()) {
        attempt.pending = false;
        renderTasks();
      }
    }
  }

  function inventoryIntegrityEligible(task, review, allowedAttempt = null, scope = "selected") {
    return currentInventoryTask(review) === task && !closeHoldsReview(task) && !task.review.inventoryLoading
      && (task.attempts.inventoryAction === null || task.attempts.inventoryAction === allowedAttempt
        || (!task.attempts.inventoryAction.pending && !task.attempts.inventoryAction.accepted))
      && review.pending === null
      && (task.snapshot.taskKind === "inventory" || task.snapshot.taskKind === "sync-plan")
      && (scope !== "copied" || (task.snapshot.taskKind === "sync-plan" && taskExecutionExists(task)
        && originalExecution(task) !== null && originalExecution(task).has_successful_copied_files !== false))
      && task.snapshot.sessionReleased && taskSessionState(task) !== "active" && !task.review.inventoryViewUnconfirmed
      && review.summary.request_id === task.snapshot.requestId
      && (scope === "copied" || review.summary.selected_file_count > 0);
  }

  function cancelInventoryIntegrityStart(task, attempt) {
    if (task.attempts.inventoryAction !== attempt || attempt.kind !== "integrity-start") return;
    task.attempts.inventoryAction = null;
    renderTasks();
    flushInventorySearch(task);
  }

  async function startInventoryIntegrityAction(review, mode, returnFocus, scope = "selected") {
    const task = currentInventoryTask(review);
    if (task === null || !inventoryIntegrityEligible(task, review, null, scope)
        || !["baseline", "verify", "rebaseline"].includes(mode)) return;
    const attempt = {
      kind: "integrity-start", mode, scope, review, taskId: task.id,
      requestId: review.summary.request_id, revision: review.summary.view_revision,
      selectedCount: review.summary.selected_file_count, commandId: inventoryCommandId(),
      hiddenSelectedCount: review.summary.hidden_selected_file_count,
      pending: true, recovery: null, submissionStarted: false,
      message: mode === "rebaseline" ? cause("integrity_confirm_rebaseline")
        : cause("integrity_starting", { mode }),
    };
    task.attempts.inventoryAction = attempt;
    task.causes.startMessage = null;
    renderTasks();
    if (mode !== "rebaseline") {
      await submitInventoryIntegrity(task, attempt);
      return;
    }
    try {
      attempt.dismiss = rebaselineConfirmation.show({
        destructiveOperationCount: attempt.selectedCount,
        countDetail: `${attempt.hiddenSelectedCount} hidden by filters or search`,
        returnFocus,
        onCancel: () => cancelInventoryIntegrityStart(task, attempt),
        onConfirm: () => { void submitInventoryIntegrity(task, attempt); },
      });
    } catch (_error) {
      cancelInventoryIntegrityStart(task, attempt);
      if (task.review.inventoryReview === review) {
        review.message = cause("rebaseline_unavailable");
        renderTasks();
      }
    }
  }

  async function submitInventoryIntegrity(task, attempt) {
    if (!ownsTask(task) || task.attempts.inventoryAction !== attempt || attempt.submissionStarted) return;
    const review = task.review.inventoryReview;
    if (review !== attempt.review || !inventoryIntegrityEligible(task, review, attempt, attempt.scope)
        || review.summary.request_id !== attempt.requestId
        || review.summary.view_revision !== attempt.revision
        || (attempt.scope === "selected" && (review.summary.selected_file_count !== attempt.selectedCount
          || review.summary.hidden_selected_file_count !== attempt.hiddenSelectedCount))) {
      task.attempts.inventoryAction = null;
      if (review !== null) review.message = cause("selection_changed_reloading");
      renderTasks();
      if (review !== null || taskShown(task)) void readInventory(task, "invalidated");
      return;
    }
    attempt.submissionStarted = true;
    attempt.message = cause("integrity_starting", { mode: attempt.mode });
    renderTasks();
    const stillOwned = () => ownsTask(task) && task.attempts.inventoryAction === attempt;
    try {
      const result = await startInventoryIntegrity(task.id, attempt.requestId, attempt.commandId,
        attempt.revision, attempt.mode, attempt.mode === "rebaseline",
        ownedAttemptRecovery(attempt, stillOwned, (recovery) => {
          attempt.message = recovery.message;
        }), attempt.scope);
      if (!stillOwned()) return;
      adoptTaskStart(result, attempt.mode, task.snapshot.taskKind);
      review.message = null;
      renderTasks();
      try { await refreshTasks(); } catch (_error) {
        // The admitted session and attached drain already own current status.
      }
    } catch (error) {
      if (!stillOwned()) return;
      if (error instanceof StartPlanUncertainError || error instanceof OutcomeUnavailableError) {
        attempt.message = attempt.recovery?.message ?? cause("integrity_waiting");
      } else {
        attempt.pending = false;
        attempt.recovery = null;
        attempt.message = taskStartFailureMessage(error, attempt.scope === "copied"
          ? "verification_not_started" : "integrity_not_started");
        review.message = attempt.message;
        task.attempts.inventoryAction = null;
        if (task.review.inventoryReview?.queuedSearchQuery != null) void readInventory(task, "invalidated");
      }
      renderTasks();
    }
  }

  async function controlInventoryIntegrity(review, actionName) {
    const task = currentInventoryTask(review);
    if (task === null || closeHoldsReview(task) || task.attempts.inventoryAction?.pending || task.attempts.inventoryAction?.accepted
        || review?.pending != null || task.attempts.drain.drainUnavailable
        || taskSessionState(task) !== "active" || task.snapshot.sessionId === null
        || !["baseline", "verify", "rebaseline"].includes(task.snapshot.sessionKind)
        || !["pause", "resume", "cancel"].includes(actionName)) return;
    const attempt = { kind: "integrity-control", reviewCommand: true, sessionId: task.snapshot.sessionId, actionName,
      pending: true, accepted: false, recovery: null, refusal: null };
    task.attempts.inventoryAction = attempt;
    renderTasks();
    const stillOwned = () => ownsTask(task) && task.snapshot.sessionId === attempt.sessionId
      && task.attempts.inventoryAction === attempt;
    try {
      const result = await controlIntegrity(task.id, attempt.sessionId, actionName,
        ownedAttemptRecovery(attempt, stillOwned));
      if (!stillOwned()) return;
      attempt.pending = false;
      attempt.accepted = result.accepted;
      attempt.refusal = result.accepted ? null : cause("control_not_accepted", { action: actionName, detail: result.detail });
    } catch (error) {
      if (!stillOwned()) return;
      attempt.pending = error instanceof OutcomeUnavailableError;
      attempt.refusal = attempt.pending ? null
        : cause("control_refused", { action: actionName });
    } finally {
      if (stillOwned()) renderTasks();
    }
  }

  async function checkInventoryOutcome(task) {
    const attempt = task.attempts.inventoryAction;
    if (!ownsTask(task) || !attempt?.pending
        || !checkableOutcome(attempt.recovery) || attempt.recovery.checking) return;
    renderTasks();
    try {
      await attempt.recovery.check();
    } catch (_error) {
      // The live recovery handle retains the original outcome.
    } finally {
      if (ownsTask(task) && task.attempts.inventoryAction === attempt) renderTasks();
    }
  }

  function inventoryActionEligible(task, review, kind, nodeId) {
    if (task === null || currentInventoryTask(review) !== task || task.review.inventoryLoading
        || task.attempts.inventoryAction?.pending || task.attempts.inventoryAction?.accepted
        || (kind !== "refresh" && task.review.inventoryViewUnconfirmed) || review.pending !== null
        || !task.snapshot.sessionReleased || taskSessionState(task) === "active"
        || closeHoldsReview(task)) return false;
    if (nodeId !== null) {
      const row = review.window.rows.find((value) => value.node_id === nodeId)
        ?? (review.detail?.row?.node_id === nodeId ? review.detail.row : null)
        ?? (kind === "refresh" && review.activeRefreshTarget?.node_id === nodeId
          && review.activeRefreshTarget.viewRevision === review.summary.view_revision
          && review.activeRefreshTarget.publication === review.summary.request_id ? review.activeRefreshTarget : null);
      if (row === null || row.warning !== null) return false;
    }
    return kind === "refresh" || review.summary.request_id === task.snapshot.requestId;
  }

  async function runInventoryAction(review, kind, nodeId) {
    const task = currentInventoryTask(review);
    if (!inventoryActionEligible(task, review, kind, nodeId)) return;
    const attempt = {
      kind, sessionId: task.snapshot.sessionId, requestId: task.snapshot.requestId, revision: review.summary.view_revision,
      nodeId, commandId: inventoryCommandId(), review, reviewCommand: kind !== "refresh",
      pending: true, recovery: null,
      message: kind === "refresh" ? cause("inventory_scan_starting") : cause("visibility_updating"),
    };
    task.attempts.inventoryAction = attempt;
    task.causes.startMessage = null;
    const { requestId, revision } = attempt;
    cancelReviewWindow(review);
    retireInventoryDetail(review);
    renderTasks();
    const stillOwned = () => ownsTask(task) && task.attempts.inventoryAction === attempt
      && task.snapshot.sessionId === attempt.sessionId;
    const attachRecovery = ownedAttemptRecovery(attempt, stillOwned, () => {
      attempt.message = attempt.recovery?.message ?? cause("inventory_waiting");
    });
    const onDelayed = (recovery) => attachRecovery(
      typeof recovery?.check === "function" ? recovery : attempt.recovery,
    );
    try {
      const result = kind === "refresh"
        ? await refreshInventory(task.id, requestId, attempt.commandId, revision, nodeId, onDelayed)
        : await (kind === "acknowledge" ? acknowledgeInventory : restoreInventory)(
          task.id, requestId, attempt.commandId, revision, nodeId, onDelayed);
      if (!stillOwned()) return;
      attempt.pending = false;
      attempt.recovery = null;
      if (kind === "refresh") {
        adoptTaskStart(result, "inventory");
        attempt.message = null;
        renderTasks();
        try { await refreshTasks(); } catch (_error) {
          // The admitted identity and its live drain already own current task status.
        }
      } else {
        observeVisibility(task, result.check_unanswered);
        renewTaskList();
        attempt.message = inventoryResultMessage(result);
        invalidateInventoryReview(task);
        if (taskShown(task) && task.snapshot.requestId === requestId) {
          const read = await readInventory(task, "invalidated");
          if (stillOwned() && read !== "adopted") attempt.message = inventoryResultMessage(result, true);
        }
      }
    } catch (error) {
      if (!stillOwned()) return;
      if (error instanceof StartPlanUncertainError || error instanceof OutcomeUnavailableError) {
        attempt.pending = true;
        attempt.message = attempt.recovery?.message ?? cause("outcome_unconfirmed");
      } else {
        attempt.pending = false;
        attempt.recovery = null;
        attempt.message = taskStartFailureMessage(error, kind === "refresh"
          ? "inventory_refresh_refused" : "visibility_refused");
      }
    } finally {
      if (stillOwned()) renderTasks();
    }
  }

  return {
    executeReviewedPlan, controlReviewedExecution, retryIndependentCancelOutcome,
    canCancelAfterFixedReviewOutcome, settleExecutionAdmission, settleUnlistedExecution,
    startInventoryIntegrityAction, controlInventoryIntegrity, checkInventoryOutcome, runInventoryAction,
    observeSessionCommands, retireSessionCommands, stopTask, checkStopOutcome,
  };
}
