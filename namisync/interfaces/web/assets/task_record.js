// The read side of a desktop task. Pages, the rail and the status projections
// read a task only through these pure accessors, so the record can regroup and
// stored copies can become derivations without touching its readers. Writers
// in app.js still set the fields these accessors read.

// Identity.
export const taskId = (task) => task?.taskId;
export const taskLabel = (task) => task?.label;

// The session the task last adopted.
export const sessionId = (task) => task?.sessionId;
export const sessionKind = (task) => task?.sessionKind;
export const taskKind = (task) => task?.taskKind;
export const requestId = (task) => task?.requestId;
export const planRequestId = (task) => task?.planRequestId;
export const sessionReleased = (task) => task?.sessionReleased;
export const sessionState = (task) => task?.sessionState;
export const executionSessionId = (task) => task?.executionSessionId;
export const executionSessionState = (task) => task?.executionSessionState;
export const executionStarted = (task) => task?.executionStarted;

// The last live snapshot received for the task, and the last one received for
// its execution session.
export const snapshot = (task) => task?.snapshot;
export const executionSnapshot = (task) => task?.executionSnapshot;

// The live snapshot when it belongs to the task's current session.
export function currentSnapshot(task) {
  return task?.snapshot != null && task.snapshot.session_id === task.sessionId ? task.snapshot : null;
}

// The current session's snapshot while it is active and reports progress;
// null while task updates are unavailable.
export function activeSnapshot(task) {
  const value = currentSnapshot(task);
  return !task?.drainUnavailable && value?.session_state === "active" && value.session_progress != null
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
  return current?.session_progress === null ? current.lifecycle_state : task?.executionControlState ?? null;
}

// The task's reviews and how they are shown.
export const planReview = (task) => task?.review;
export const inventoryReview = (task) => task?.inventoryReview;
export const reviewSessionId = (task) => task?.reviewSessionId;
export const workPane = (task) => task?.workPane;
export const originalExecutionFact = (task) => task?.originalExecutionFact;
export const linkedVerificationStarted = (task) => task?.linkedVerificationStarted;
export const reviewLoading = (task) => task?.reviewLoading;
export const inventoryLoading = (task) => task?.inventoryLoading;
export const inventoryViewUnconfirmed = (task) => task?.inventoryViewUnconfirmed;
export const inventoryReloadAvailable = (task) => task?.inventoryReloadAvailable;
export const progressPresentation = (task) => task?.progressPresentation;
export const executionPresentation = (task) => task?.executionPresentation;
