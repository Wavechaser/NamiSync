// One owner for the task records that probes and the component gallery build.
// The gallery child inlines this source as a classic script after removing
// each declaration's module keyword, so the file holds only function
// declarations: no module dependencies and no top-level side effects.
//
// Probes name task fields flat when they build or patch a task; these
// functions place each one in the part of the record that task_record.js
// createTaskRecord gives it (execution_review_probe checks the two agree).

// The fields each grouped part of the record holds.
export function taskFieldGroups() {
  return {
    review: ["review", "reviewSessionId", "reviewLoading", "reviewRevision", "planReads",
      "executionWindowDirty", "executionWindowDirtyRevision", "executionWindowRefreshRunning",
      "inventoryReview", "inventoryReviewSessionId", "inventoryLoading", "inventoryRevision",
      "inventoryInvalidationRevision", "inventoryOverlayRevision", "inventoryOverlayRunning",
      "inventoryOverlayDirty", "inventoryReloadAvailable", "inventoryViewUnconfirmed", "inventoryReads",
      "workPane", "paneRevision", "originalExecutionFact", "linkedVerificationStarted"],
    "review.cadence": ["automaticReviewAt", "automaticReadAt", "automaticPaintPending", "automaticFollowPending",
      "automaticReviewDue", "automaticReviewRunning", "automaticReviewTimer"],
    causes: ["error", "inventoryError", "closeMessage"],
    snapshot: ["sessionId", "sessionKind", "taskKind", "requestId", "planRequestId", "sessionReleased",
      "sessionState", "snapshot", "progressPresentation", "executionSessionId", "executionSessionState",
      "executionSnapshot", "executionPresentation", "executionStarted", "executionControlState",
      "executionControlRevision"],
    attempts: ["executionAttempt", "executionControlAttempt", "inventoryAction"],
    "attempts.start": ["form", "startRecovery", "setupRevision"],
    "attempts.close": ["closePending", "closeRecovery", "closeAwaitingTerminal", "closeTerminalSeen",
      "closeAutoConsumed", "closeManualReady", "closeFailed"],
    "attempts.drain": ["stopDrain", "drainUnavailable", "recoveryRetry", "recoverySessionId",
      "recoveryRunning", "releaseRecovery"],
  };
}

// The part of the record that holds a field, or null for a top-level field.
export function taskFieldGroup(field) {
  for (const [group, fields] of Object.entries(taskFieldGroups())) {
    if (fields.includes(field)) return group;
  }
  return null;
}

// Sets the given flat fields in their parts of the record; taskId names the
// record's id.
export function taskAssign(task, fields = {}) {
  for (const [name, value] of Object.entries(fields)) {
    const field = name === "taskId" ? "id" : name;
    const group = taskFieldGroup(field);
    const owner = group === null ? task : group.split(".").reduce((part, key) => part[key], task);
    owner[field] = value;
  }
  return task;
}

// A task record holding exactly the given fields.
export function taskFixture(fields = {}) {
  return taskAssign({ snapshot: {}, review: { cadence: {} }, attempts: { start: {}, close: {}, drain: {} },
    causes: {} }, fields);
}

// A copy of a task record with the given fields replaced.
export function taskWith(task, fields = {}) {
  const { attempts, review } = task;
  return taskAssign({
    ...task,
    snapshot: { ...task.snapshot },
    review: { ...review, cadence: { ...review.cadence } },
    attempts: { ...attempts, start: { ...attempts.start }, close: { ...attempts.close }, drain: { ...attempts.drain } },
    causes: { ...task.causes },
  }, fields);
}
