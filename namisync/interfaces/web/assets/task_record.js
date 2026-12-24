// The desktop task record and its read side. Beside its identity a task holds
// four parts: what the host told the page (snapshot), the reviews the page
// shows (review), what the page has asked of the host (attempts) and the
// messages it states (causes). Pages, the rail and the status projections read
// a task only through these pure accessors, so stored copies can become
// derivations without touching its readers.

import { slot } from "./read_token.js";

// Only these transitions publish observations. A retained render can read
// the record, but cannot replace its facts or mutate a previous publication.
const observations = new WeakMap();
const NO_CHECKS = Object.freeze([]);

function publish(task, changes) {
  observations.set(task, Object.freeze({ ...observations.get(task), ...changes }));
}

export function observeSession(task, summary) {
  const previous = task.snapshot;
  const same = previous && previous.sessionId === summary.session_id;
  const samePlan = previous && previous.planRequestId === summary.plan_request_id;
  const executionId = summary.execution_session_id
    ?? (summary.session_kind === "sync-execution" ? summary.session_id
      : samePlan ? previous.executionSessionId : null);
  const keepExecution = samePlan && previous.executionSessionId === executionId;
  const state = same && sessionState(task) !== "active" ? sessionState(task) : summary.session_state;
  const keepLive = same && (state === "active" || previous.snapshot?.session_state !== "active");
  const keepExecutionLive = keepExecution && (previous.executionSnapshot?.session_state !== "active"
    || (summary.session_id === executionId && state === "active"));
  publish(task, {
    sessionId: summary.session_id,
    sessionState: state,
    sessionReleased: Boolean(same && previous.sessionReleased) || summary.session_released,
    taskKind: summary.task_kind,
    requestId: summary.request_id,
    planRequestId: summary.plan_request_id,
    sessionKind: summary.session_kind,
    snapshot: keepLive ? previous.snapshot : null,
    progressPresentation: keepLive ? previous.progressPresentation : null,
    executionSessionId: executionId,
    executionSnapshot: keepExecutionLive ? previous.executionSnapshot : null,
    executionPresentation: keepExecutionLive ? previous.executionPresentation : null,
    originalExecutionFact: keepExecution ? previous.originalExecutionFact : null,
    linkedVerificationStarted: keepExecution ? previous.linkedVerificationStarted : false,
    endedChecks: previous?.endedChecks ?? NO_CHECKS,
    // About the task, not its session; a start's receipt does not say.
    scanUnread: summary.scan_unread ?? previous?.scanUnread ?? false,
    // The task this one replaced, as of the last list read; a start's receipt names none.
    predecessor: summary.predecessor === undefined ? previous?.predecessor ?? null : summary.predecessor,
  });
}

// A Plan publication can identify the original execution before the list
// catches up. It never changes which session the task currently holds.
export function observeExecution(task, planId, execution) {
  const facts = task.snapshot;
  if (facts.planRequestId !== planId || execution?.session_id == null
      || (facts.executionSessionId != null && facts.executionSessionId !== execution.session_id)) return false;
  const previous = originalExecution(task);
  if (previous && (previous.execution_revision >= execution.execution_revision
      || (previous.result != null && execution.result == null))) return false;
  publish(task, { executionSessionId: execution.session_id,
    originalExecutionFact: { planRequestId: planId, execution } });
  return true;
}

// Whether an ended check has nothing to keep: it succeeded without taking a file,
// or was canceled before it had found anything.
function checkFoundNothing(result) {
  return result.headline === "success" ? result.integrity === "not-run"
    : result.headline === "canceled" && !["modified", "missing"].includes(result.integrity)
      && result.recording !== "degraded" && result.audit !== "degraded";
}

// Whether a check answers the task's checks before it: it completed and took files,
// whichever they were. The one place to read the host's word on that instead.
const answersEarlierChecks = (state, result) => state === "completed" && result.integrity !== "not-run";

export function observeDrain(task, id, value) {
  const facts = task.snapshot;
  if (facts.sessionId !== id || value.session_id !== id
      || (value.session_state === "active" && sessionState(task) !== "active")) return false;
  const progressPresentation = {
    phase: value.phase,
    activeItem: value.active_item,
    itemPercent: value.presentation.item_percent,
    lastSettledOperationId: value.last_settled_operation_id,
    lastSettledIntegrityItemId: value.last_settled_integrity_item_id,
  };
  const changes = { snapshot: value, progressPresentation };
  if (facts.sessionKind === "sync-execution") {
    changes.executionSnapshot = value;
    changes.executionPresentation = progressPresentation;
    if (value.verify_entered) changes.linkedVerificationStarted = true;
  }
  const result = value.terminal_result;
  const checked = ["baseline", "verify", "rebaseline"].includes(facts.sessionKind);
  // A new mismatch reopens the execution's, before the Plan is read again to say so.
  if (checked && result?.integrity === "mismatch" && facts.originalExecutionFact?.execution.mismatch_cleared) {
    changes.originalExecutionFact = { ...facts.originalExecutionFact,
      execution: { ...facts.originalExecutionFact.execution, mismatch_cleared: false } };
  }
  // One that answers none is kept beside them only for what it found itself.
  if (checked && result?.disposition === "ran" && !checkFoundNothing(result)) {
    const check = Object.freeze({ sessionId: id, kind: facts.sessionKind, state: value.session_state, result });
    changes.endedChecks = Object.freeze([check, ...answersEarlierChecks(value.session_state, result) ? []
      : facts.endedChecks.filter((earlier) => earlier.sessionId !== id)]);
  }
  publish(task, changes);
  return true;
}

export function observeRelease(task, id, scanUnread = task.snapshot.scanUnread) {
  if (task.snapshot.sessionId !== id) return false;
  publish(task, { sessionReleased: true, scanUnread });
  return true;
}

// A new task for a listed or admitted session summary.
export function createTaskRecord(summary, label) {
  const task = {
    id: summary.task_id,
    label,
    get snapshot() { return observations.get(this); },
    attempts: {
      start: { form: null, setupRead: slot("setup-read") },
      executionAttempt: null,
      executionControlAttempt: null,
      planSelection: null,
      reviewOutcome: null,
      inventoryAction: null,
      stop: null,
      close: null,
      drain: {
        stopDrain: null,
        drainUnavailable: false,
        recoveryRetry: null,
        recoverySessionId: null,
        recoveryRunning: false,
        releaseRecovery: null,
      },
    },
    // The Plan and Integrity reviews with their sessions and table reads, the
    // pane shown and the automatic-review cadence.
    review: {
      review: null,
      reviewSessionId: null,
      reviewLoad: { running: false },
      get reviewLoading() { return this.reviewLoad.running; },
      planViewUnconfirmed: null,
      planReads: null,
      executionWindowDirty: false,
      executionWindowDemand: slot("execution-window-demand"),
      executionWindowRefreshRunning: false,
      inventoryReview: null,
      inventoryReviewSessionId: null,
      inventoryLoad: { running: false },
      get inventoryLoading() { return this.inventoryLoad.running; },
      inventoryInvalidation: slot("inventory-invalidation"),
      inventoryOverlayDemand: slot("inventory-overlay-demand"),
      inventoryOverlayRunning: false,
      inventoryOverlayDirty: false,
      inventoryReloadAvailable: false,
      inventoryViewUnconfirmed: false,
      inventoryReads: null,
      workPane: "plan",
      pane: slot("pane"),
      cadence: {
        automaticReviewAt: null,
        automaticReadAt: null,
        automaticPaintPending: false,
        automaticFollowPending: false,
        automaticReviewDue: null,
        automaticReviewRunning: false,
        automaticReviewTimer: null,
      },
    },
    // The messages the task states, each null or a cause; pages word them.
    causes: { error: null, inventoryError: null, closeMessage: null, startMessage: null },
  };
  observeSession(task, summary);
  return task;
}

// Identity.
export const taskId = (task) => task?.id;
export const taskLabel = (task) => task?.label;

// The session the task last adopted.
export const sessionId = (task) => task?.snapshot.sessionId;
export const sessionKind = (task) => task?.snapshot.sessionKind;
export const taskKind = (task) => task?.snapshot.taskKind;
export const requestId = (task) => task?.snapshot.requestId;
export const planRequestId = (task) => task?.snapshot.planRequestId;
export const sessionReleased = (task) => task?.snapshot.sessionReleased;
export const executionSessionId = (task) => task?.snapshot.executionSessionId;
export const predecessor = (task) => task?.snapshot.predecessor ?? null;

// The current session's state: the adopted summary's, until the session's own
// live snapshot reports past an active summary (a terminal record arrives as
// that snapshot). A session only moves from active to terminal.
export function sessionState(task) {
  const summary = task?.snapshot.sessionState;
  const live = currentSnapshot(task);
  return summary === "active" && live !== null ? live.session_state : summary;
}

// A direct winner commits the selection without starting a desktop session.
export function executionPhase(task) {
  if (executionSessionId(task) != null) return "exists";
  return ["submitting", "uncertain"].includes(executionAttempt(task)?.state) ? "admission-unresolved" : "none";
}
export const executionExists = (task) => executionPhase(task) === "exists";
export const admissionUnresolved = (task) => executionPhase(task) === "admission-unresolved";
// An unresolved admission whose reply cannot be recovered.
export const admissionUncertain = (task) => admissionUnresolved(task) && executionAttempt(task).state === "uncertain";
// An Execute attempt holds the review: an unresolved admission, or a
// destructive confirmation not yet sent.
export const executeAttemptOpen = (task) => admissionUnresolved(task) || executionAttempt(task)?.state === "confirming";

// The Plan selection can no longer change: an execution exists, or the
// review's summary is past reviewing.
export function selectionCommitted(task) {
  return executionExists(task) || planReview(task)?.summary?.selection_state !== "reviewing";
}

// The original execution as the Plan view last reported it, while it belongs
// to the task's Plan and execution session.
export function originalExecution(task) {
  const fact = originalExecutionFact(task);
  const execution = fact != null && fact.planRequestId === planRequestId(task) ? fact.execution : null;
  return execution !== null && executionSessionId(task) != null
    && execution.session_id === executionSessionId(task) ? execution : null;
}

// The execution session's state. It is a separate fact from sessionState:
// the execution session outlives later Verify or Plan sessions of the task.
// While it is the current session, its state; after, the state its reported
// result implies (task_status reads its last snapshot first).
export function executionSessionState(task) {
  if (sessionKind(task) === "sync-execution") return sessionState(task);
  const result = originalExecution(task)?.result ?? null;
  if (result === null) return null;
  return result.canceled ? "canceled" : result.disposition === "unrun" ? "refused"
    : ["failed", "partial", "mismatch", "refused"].includes(result.headline) ? "failed" : "completed";
}

// The last live snapshot received for the task, and the last one received for
// its execution session.
export const snapshot = (task) => task?.snapshot.snapshot;
export const executionSnapshot = (task) => task?.snapshot.executionSnapshot;

// The live snapshot when it belongs to the task's current session.
export function currentSnapshot(task) {
  const value = snapshot(task);
  return value != null && value.session_id === sessionId(task) ? value : null;
}

// The current session's snapshot while it is active and reports progress;
// null while task updates are unavailable.
export function activeSnapshot(task) {
  const value = currentSnapshot(task);
  return !drainUnavailable(task) && value?.session_state === "active" && value.session_progress != null
    ? value : null;
}

// Words the wire lifecycle; session_progress tells a session paused before it
// started (held) from one paused after work. Interrupted keeps the paused
// wording until it has its own.
export function lifecycleControlState(value) {
  const lifecycle = value.lifecycle_state;
  if (lifecycle === "paused" || lifecycle === "interrupted") {
    return value.session_progress === "none" ? "held" : "paused";
  }
  return lifecycle;
}

// Cancel belongs to one lifecycle, even when the next snapshot returns to Running.
export function controlOwner(task) {
  return `${taskId(task)}\u0000${sessionId(task)}\u0000${currentSnapshot(task)?.lifecycle_changes ?? 0}`;
}

// The lifecycle the task's controls word, derived from the current session's
// snapshot: running before its first one; a session past its live lifecycle
// words that lifecycle; else the live lifecycle.
export function controlState(task) {
  const current = currentSnapshot(task);
  if (current === null) return "running";
  return current.session_progress === null ? current.lifecycle_state : lifecycleControlState(current);
}

// What the page has asked of the host: the Setup form being composed, the
// execution, its controls, the Integrity action, close and the update drain.
export const form = (task) => task?.attempts.start.form;
// Whether the host opens an Edit setup draft of this task, as of the last Setup
// read; a session started since then ends that.
export const setupEditable = (task) => form(task)?.setup?.can_edit === true && sessionState(task) !== "active";
export const executionAttempt = (task) => task?.attempts.executionAttempt;
export const executionControlAttempt = (task) => task?.attempts.executionControlAttempt;
export const inventoryAction = (task) => task?.attempts.inventoryAction;
export const stopAttempt = (task) => task?.attempts.stop ?? null;
export const startRecovery = (task) => task?.attempts.start.form?.attempt?.recovery ?? null;
// The attempt to start a finished task again in its place: Retry, or its Edit
// setup draft sent. The task holds it, so it outlives the draft's page.
export function replacement(task) {
  const attempt = task?.attempts.start.form?.attempt;
  return attempt?.kind === "replace" ? attempt : null;
}
// Which request a page's Check asks about, words and is enabled for when a start and its
// session's cancel both miss their reply: the start while it can be checked, else the cancel.
export const checksStop = (task, start) => start?.canCheck !== true && stopAttempt(task)?.recovery != null;
export const closePending = (task) => ["sending", "waiting", "retry"].includes(task?.attempts.close?.state);
export const closeRecovery = (task) => task?.attempts.close?.recovery ?? null;
export const closeAwaitingTerminal = (task) => task?.attempts.close?.state === "waiting";
export const closeManualReady = (task) => task?.attempts.close?.state === "retry";
export const closeFailed = (task) => ["failed", "retry"].includes(task?.attempts.close?.state);
export const closeHoldsReview = (task) => closePending(task) || task?.attempts.close?.state === "uncertain";

// The command holding Plan actions, even without a loaded review. An
// independent Cancel can coexist with the original fixed outcome.
export function planCommand(task) {
  const { start, executionAttempt, reviewOutcome, planSelection, executionControlAttempt: control } = task.attempts;
  const again = start.form?.attempt;
  if (again?.kind === "replace" || (again?.kind === "plan-again" && again.running)) return again;
  return executionAttempt ?? reviewOutcome ?? planSelection
    ?? (control?.pending && !control.independent && control.sessionId === sessionId(task) ? control : null);
}

export function planCommandRecovery(task) {
  const control = executionControlAttempt(task);
  return control?.independent && control.recovery?.canCheck ? control.recovery : planCommand(task)?.recovery;
}

export function bindReview(task, review) {
  const plan = () => task.review.review === review;
  return Object.defineProperties(review, {
    pending: { get() {
      if (closeHoldsReview(task)) return "close";
      const start = task.attempts.start.form?.attempt;
      // Unlike Plan again, a replacement acts on this task, so its unknown outcome holds too.
      if (start?.kind === "replace" || (start?.kind === "plan-again" && start.running)) return start.kind;
      if (plan()) {
        const execution = task.attempts.executionAttempt;
        if (execution) return execution.state === "confirming" ? "confirmation"
          : execution.state === "uncertain" ? "outcome" : "execute";
        if (task.attempts.reviewOutcome) return "outcome";
        const command = planCommand(task);
        if (command) return command.actionName;
      }
      return review.operation?.kind ?? null;
    } },
    recovery: { get() {
      const command = plan() ? planCommand(task) : null;
      return command?.actionName ? command.recovery ?? null : null;
    } },
    outcomeAction: { get() { return plan() ? task.attempts.reviewOutcome?.actionName ?? null : null; } },
  });
}
export const drainUnavailable = (task) => task?.attempts.drain.drainUnavailable;
export const recoveryRetry = (task) => task?.attempts.drain.recoveryRetry;
export const recoveryRunning = (task) => task?.attempts.drain.recoveryRunning;
export const releaseRecovery = (task) => task?.attempts.drain.releaseRecovery;

// The task's reviews and how they are shown.
export const planReview = (task) => task?.review.review;
export const inventoryReview = (task) => task?.review.inventoryReview;
export const workPane = (task) => task?.review.workPane;
// A Sync task's own run not yet released: its Integrity shows on the Plan page
// as linked verification rather than on the Integrity page.
export const linkedRun = (task) => sessionKind(task) === "sync-execution" && !sessionReleased(task);
// The task function the task shows, "plan" (Sync) or "verify" (Integrity): an
// Inventory task shows Integrity; a Sync task shows the pane it asked for, but
// Integrity only for a linked run or once its execution exists. The work panel
// shows its page and the title strip's selector marks it current.
export function shownFunction(task) {
  if ((taskKind(task) ?? form(task)?.attempt?.kind) === "inventory") return "verify";
  return workPane(task) === "verify" && (linkedRun(task) || executionExists(task)) ? "verify" : "plan";
}
export const originalExecutionFact = (task) => task?.snapshot.originalExecutionFact;
export const linkedVerificationStarted = (task) => task?.snapshot.linkedVerificationStarted;
// Whether a later Verify cleared the execution's mismatch: the host's word, known
// only from a Plan read since. Unknown is false.
export const mismatchCleared = (task) => originalExecution(task)?.mismatch_cleared === true;
// Whether a completed scan of the task left something unread that no later scan of
// the whole location has read: the host's word, as of its last list or release reply.
export const scanUnread = (task) => task?.snapshot.scanUnread === true;
// The task's standalone checks that no later one has answered, newest first, each
// {sessionId, kind, state, result}: the last that completed and took files, and
// those since that did not but had something to report.
export const endedChecks = (task) => task?.snapshot.endedChecks ?? NO_CHECKS;
export const reviewLoading = (task) => task?.review.reviewLoading;
export function executionControlsCurrent(task) {
  const reviewed = task?.review.reviewSessionId;
  return !drainUnavailable(task) && (reviewed == null || reviewed === executionSessionId(task));
}
export const planScopeReady = (task) => !reviewLoading(task) && !task?.review.planViewUnconfirmed;
export const inventoryLoading = (task) => task?.review.inventoryLoading;
export const inventoryViewUnconfirmed = (task) => task?.review.inventoryViewUnconfirmed;
export const inventoryReloadAvailable = (task) => task?.review.inventoryReloadAvailable;
export const progressPresentation = (task) => task?.snapshot.progressPresentation;
export const executionPresentation = (task) => task?.snapshot.executionPresentation;

// The messages the task states.
export const error = (task) => task?.causes.error;
export const inventoryError = (task) => task?.causes.inventoryError;
export const closeMessage = (task) => task?.causes.closeMessage;
// Why the task was not started again: its last Retry or submitted draft's refusal.
export const startMessage = (task) => task?.causes.startMessage ?? null;
