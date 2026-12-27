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
    review: ["review", "reviewSessionId", "reviewLoading", "reviewLoad", "planViewUnconfirmed", "planReads",
      "executionWindowDirty", "executionWindowDemand", "executionWindowRefreshRunning",
      "inventoryReview", "inventoryReviewSessionId", "inventoryLoading", "inventoryLoad",
      "inventoryInvalidation", "inventoryOverlayDemand", "inventoryOverlayRunning",
      "inventoryOverlayDirty", "inventoryReloadAvailable", "inventoryViewUnconfirmed", "inventoryReads",
      "workPane", "pane"],
    "review.cadence": ["automaticReviewAt", "automaticReadAt", "automaticPaintPending", "automaticFollowPending",
      "automaticReviewDue", "automaticReviewRunning", "automaticReviewTimer"],
    causes: ["error", "inventoryError", "closeMessage", "startMessage"],
    snapshot: ["sessionId", "sessionKind", "taskKind", "folderLabels", "requestId", "planRequestId", "sessionReleased",
      "sessionState", "snapshot", "progressPresentation", "executionSessionId",
      "executionSnapshot", "executionPresentation", "originalExecutionFact", "linkedVerificationStarted",
      "endedChecks", "scanUnread", "checkUnanswered", "mismatchCleared", "predecessor", "priorSessionId", "restoreState"],
    attempts: ["close", "executionAttempt", "executionControlAttempt", "inventoryAction", "planSelection", "reviewOutcome", "stop"],
    "attempts.start": ["form", "setupRead"],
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
// record's id. executionExists is derived (task_record.js), so a fixture
// names it through its fact: true gives the task an execution session (the
// one given, else its current session while that is the execution, else a
// separate one) whose Plan review was read under it, as app.js reads it;
// false leaves it none. The key states that fact alone: a task that also
// holds an unresolved Execute admission names its execution session itself.
export function taskAssign(task, fields = {}) {
  for (const [name, value] of Object.entries(fields)) {
    if (name === "executionExists") continue;
    const field = name === "taskId" ? "id" : name;
    const group = taskFieldGroup(field);
    const owner = group === null ? task : group.split(".").reduce((part, key) => part[key], task);
    owner[field] = value;
  }
  if (fields.executionExists === true) {
    task.snapshot.executionSessionId ??= task.snapshot.sessionKind === "sync-execution"
      ? task.snapshot.sessionId ?? "execution" : "execution";
    if (task.review.reviewSessionId === undefined) task.review.reviewSessionId = task.snapshot.executionSessionId;
  } else if (fields.executionExists === false && task.snapshot.executionSessionId != null) {
    task.snapshot.executionSessionId = null;
  }
  if (fields.executionExists !== undefined
      && ["submitting", "uncertain"].includes(task.attempts?.executionAttempt?.state)) {
    throw new Error("executionExists cannot describe a task with an unresolved Execute admission");
  }
  return task;
}

// A task record holding exactly the given fields.
export function taskFixture(fields = {}) {
  return taskAssign({ snapshot: {}, review: { cadence: {} }, attempts: { start: {}, close: null, drain: {} },
    causes: {} }, fields);
}

// A copy of a task record with the given fields replaced.
export function taskWith(task, fields = {}) {
  const { attempts, review } = task;
  return taskAssign({
    ...task,
    snapshot: { ...task.snapshot },
    review: { ...review, cadence: { ...review.cadence } },
    attempts: { ...attempts, start: { ...attempts.start }, drain: { ...attempts.drain } },
    causes: { ...task.causes },
  }, fields);
}

// A wire v8 snapshot of sessionId while it is live, whose lifecycle the task's
// controls word as state (task_record.js controlState): "held" is a session
// paused before it started, and "pending" one not yet started. Capabilities
// follow the server's control matrix for that lifecycle, for a session kind
// that supports pause; it reports no progress. fields override any key.
export function liveSnapshot(sessionId, state, fields = {}) {
  const lifecycle = state === "held" ? "paused" : state;
  const progress = state === "held" || state === "pending" ? "none" : "continuation";
  return {
    wire_version: 8, task_id: `task-${sessionId}`, session_id: sessionId, revision: 1,
    verify_entered: false, loss_count: 0, lifecycle_changes: 0,
    session_state: "active", lifecycle_state: lifecycle, session_progress: progress,
    phase: null, active_item: null, last_settled_operation_id: null, last_settled_integrity_item_id: null,
    progress_inconsistent: false, live_audit_degraded: false, external_wait: false, gap_first_missed_seq: null,
    terminal_result: null, started_at: null, ended_at: null,
    can_pause: lifecycle === "running" && progress === "continuation",
    can_resume: lifecycle === "paused" || lifecycle === "interrupted",
    can_stop: lifecycle !== "canceling",
    presentation: { item_percent: null, value: 0, determinate: false, indeterminate: false,
      items_done: null, items_total: null, throughput_bytes_per_second: null, eta_seconds: null },
    ...fields,
  };
}

export function terminalSnapshot(taskId, sessionId, revision) {
  const at = "2026-08-12T00:00:00+00:00";
  return liveSnapshot(sessionId, "pending", {
    task_id: taskId, revision, session_state: "completed", lifecycle_state: "completed",
    session_progress: null, can_stop: false, started_at: at, ended_at: at,
    terminal_result: {
      headline: "success", filesystem: "completed", integrity: "verified", recording: "ok",
      audit: "ok", disposition: "ran", canceled: false, phases: [], bytes_done: "0",
      bytes_total: "0", error: null, recording_degraded_items: 0, recording_issues: [],
      omitted_detail_count: 0, presentation_omitted_detail_count: 0, review_refusal: null,
    },
  });
}
