// The desktop task record and its read side. Beside its identity a task holds
// four parts: what the host told the page (snapshot), the reviews the page
// shows (review), what the page has asked of the host (attempts) and the
// messages it states (causes). Pages, the rail and the status projections read
// a task only through these pure accessors, so stored copies can become
// derivations without touching its readers; app.js writes the parts.

import { slot } from "./read_token.js";

// A new task for a listed or admitted session summary.
export function createTaskRecord(summary, label) {
  return {
    id: summary.task_id,
    label,
    // The session the task last adopted, its live snapshot and its execution
    // session's last snapshot. sessionState is the adopted summary's state;
    // the session states, executionPhase and the control state are derived.
    snapshot: {
      sessionId: summary.session_id,
      sessionState: summary.session_state,
      sessionReleased: summary.session_released,
      taskKind: summary.task_kind,
      requestId: summary.request_id,
      planRequestId: summary.plan_request_id,
      sessionKind: summary.session_kind,
      snapshot: null,
      progressPresentation: null,
      executionSessionId: summary.session_kind === "sync-execution" ? summary.session_id : null,
      executionSnapshot: null,
      executionPresentation: null,
    },
    // What the page has asked of the host for this task. start is the Setup
    // form being composed; its startRecovery repeats form.attempt.recovery.
    attempts: {
      start: { form: null, startRecovery: null, setupRead: slot("setup-read") },
      executionAttempt: null,
      executionControlAttempt: null,
      inventoryAction: null,
      close: {
        closePending: false,
        closeRecovery: null,
        closeAwaitingTerminal: false,
        closeTerminalSeen: false,
        closeAutoConsumed: false,
        closeManualReady: false,
        closeFailed: false,
      },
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
    // pane shown, the original execution fact and the automatic-review cadence.
    review: {
      review: null,
      reviewSessionId: null,
      reviewLoading: false,
      reviewLoad: slot("plan-review-load"),
      planViewUnconfirmed: null,
      planReads: null,
      executionWindowDirty: false,
      executionWindowDemand: slot("execution-window-demand"),
      executionWindowRefreshRunning: false,
      inventoryReview: null,
      inventoryReviewSessionId: null,
      inventoryLoading: false,
      inventoryLoad: slot("inventory-review-load"),
      inventoryInvalidation: slot("inventory-invalidation"),
      inventoryOverlayDemand: slot("inventory-overlay-demand"),
      inventoryOverlayRunning: false,
      inventoryOverlayDirty: false,
      inventoryReloadAvailable: false,
      inventoryViewUnconfirmed: false,
      inventoryReads: null,
      workPane: "plan",
      pane: slot("pane"),
      originalExecutionFact: null,
      linkedVerificationStarted: false,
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
    causes: { error: null, inventoryError: null, closeMessage: null },
  };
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

// The current session's state: the adopted summary's, until the session's own
// live snapshot reports past an active summary (a terminal record arrives as
// that snapshot). A session only moves from active to terminal.
export function sessionState(task) {
  const summary = task?.snapshot.sessionState;
  const live = currentSnapshot(task);
  return summary === "active" && live !== null ? live.session_state : summary;
}

// Where the task's Plan stands toward its execution, the one owner of that
// fact; readers ask it rather than reading the Execute attempt:
// - "exists": the execution session is known, or the Plan review says the
//   selection is committed (drain.py publishes the execution start before it
//   marks the selection committed).
// - "admission-unresolved": this page sent Execute (or lost its reply) and it
//   is neither accepted nor refused.
// - "none": neither.
// The two cannot hold together: app.js records the execution session in one
// writer, which settles any Execute attempt for that Plan as accepted.
export function executionPhase(task) {
  if (executionSessionId(task) != null || planReview(task)?.summary?.selection_state === "committed") return "exists";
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
  return result.disposition === "unrun" ? "refused" : result.canceled ? "canceled"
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
export const executionAttempt = (task) => task?.attempts.executionAttempt;
export const executionControlAttempt = (task) => task?.attempts.executionControlAttempt;
export const inventoryAction = (task) => task?.attempts.inventoryAction;
export const closePending = (task) => task?.attempts.close.closePending;
export const closeRecovery = (task) => task?.attempts.close.closeRecovery;
export const closeAwaitingTerminal = (task) => task?.attempts.close.closeAwaitingTerminal;
export const closeManualReady = (task) => task?.attempts.close.closeManualReady;
export const closeFailed = (task) => task?.attempts.close.closeFailed;
export const drainUnavailable = (task) => task?.attempts.drain.drainUnavailable;
export const recoveryRetry = (task) => task?.attempts.drain.recoveryRetry;
export const recoveryRunning = (task) => task?.attempts.drain.recoveryRunning;
export const releaseRecovery = (task) => task?.attempts.drain.releaseRecovery;

// The task's reviews and how they are shown.
export const planReview = (task) => task?.review.review;
export const inventoryReview = (task) => task?.review.inventoryReview;
export const reviewSessionId = (task) => task?.review.reviewSessionId;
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
export const originalExecutionFact = (task) => task?.review.originalExecutionFact;
export const linkedVerificationStarted = (task) => task?.review.linkedVerificationStarted;
export const reviewLoading = (task) => task?.review.reviewLoading;
export const inventoryLoading = (task) => task?.review.inventoryLoading;
export const inventoryViewUnconfirmed = (task) => task?.review.inventoryViewUnconfirmed;
export const inventoryReloadAvailable = (task) => task?.review.inventoryReloadAvailable;
export const progressPresentation = (task) => task?.snapshot.progressPresentation;
export const executionPresentation = (task) => task?.snapshot.executionPresentation;

// The messages the task states.
export const error = (task) => task?.causes.error;
export const inventoryError = (task) => task?.causes.inventoryError;
export const closeMessage = (task) => task?.causes.closeMessage;
