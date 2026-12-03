// The desktop task record and its read side. Beside its identity a task holds
// four parts: what the host told the page (snapshot), the reviews the page
// shows (review), what the page has asked of the host (attempts) and the
// messages it states (causes). Pages, the rail and the status projections read
// a task only through these pure accessors, so stored copies can become
// derivations without touching its readers; app.js writes the parts.

// A new task for a listed or admitted session summary.
export function createTaskRecord(summary, label) {
  return {
    id: summary.task_id,
    label,
    // The session the task last adopted, its live snapshot and its execution
    // session's last snapshot. executionStarted, executionControlState and the
    // session state copies are stored until they become derivations.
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
      executionSessionState: null,
      executionSnapshot: null,
      executionPresentation: null,
      executionStarted: false,
      executionControlState: "running",
      executionControlRevision: 0,
    },
    // What the page has asked of the host for this task. start is the Setup
    // form being composed; its startRecovery repeats form.attempt.recovery.
    attempts: {
      start: { form: null, startRecovery: null, setupRevision: 0 },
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
      reviewRevision: 0,
      planReads: null,
      executionWindowDirty: false,
      executionWindowDirtyRevision: 0,
      executionWindowRefreshRunning: false,
      inventoryReview: null,
      inventoryReviewSessionId: null,
      inventoryLoading: false,
      inventoryRevision: 0,
      inventoryInvalidationRevision: 0,
      inventoryOverlayRevision: 0,
      inventoryOverlayRunning: false,
      inventoryOverlayDirty: false,
      inventoryReloadAvailable: false,
      inventoryViewUnconfirmed: false,
      inventoryReads: null,
      workPane: "plan",
      paneRevision: 0,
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
export const sessionState = (task) => task?.snapshot.sessionState;
export const executionSessionId = (task) => task?.snapshot.executionSessionId;
export const executionSessionState = (task) => task?.snapshot.executionSessionState;
export const executionStarted = (task) => task?.snapshot.executionStarted;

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

// The lifecycle the task's controls word: the active snapshot's; a session
// past its live lifecycle words that lifecycle; else the last live state.
export function controlState(task) {
  const active = activeSnapshot(task);
  if (active !== null) return lifecycleControlState(active);
  const current = currentSnapshot(task);
  return current?.session_progress === null ? current.lifecycle_state : task?.snapshot.executionControlState ?? null;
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
