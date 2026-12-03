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

// Sets the given flat fields in their parts of the record.
export function taskAssign(task, fields = {}) {
  for (const [field, value] of Object.entries(fields)) {
    const group = taskFieldGroup(field);
    const owner = group === null ? task : group.split(".").reduce((part, key) => part[key], task);
    owner[field] = value;
  }
  return task;
}

// A task record holding exactly the given fields.
export function taskFixture(fields = {}) {
  return taskAssign({ snapshot: {}, attempts: { start: {}, close: {}, drain: {} } }, fields);
}

// A copy of a task record with the given fields replaced.
export function taskWith(task, fields = {}) {
  const { attempts } = task;
  return taskAssign({
    ...task,
    snapshot: { ...task.snapshot },
    attempts: { ...attempts, start: { ...attempts.start }, close: { ...attempts.close }, drain: { ...attempts.drain } },
  }, fields);
}
