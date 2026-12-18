import * as record from "./task_record.js";
import { formatByteCount, formatLocalDateTime } from "./format.js";
import { wording } from "./causes.js";

const SUBJECTS = Object.freeze({
  "sync-plan": "Planning", inventory: "Inventory scan", "sync-execution": "Execution",
  baseline: "Baseline", verify: "Verification", rebaseline: "Rebaseline",
});
const TERMINAL_STATES = new Set(["completed", "failed", "canceled", "refused"]);
export const isTerminalState = (state) => TERMINAL_STATES.has(state);
// Lifecycles whose guidance is advice the status line keeps beside other messages.
const ADVICE_STATES = new Set(["pending", "held", "paused", "pausing", "canceling"]);

const ACTIVITIES = Object.freeze({
  inventory: "Scanning", baseline: "Baselining", verify: "Verifying", rebaseline: "Rebaselining",
});

// The verb for a running Inventory or integrity session; undefined for other kinds.
export function activityLabel(sessionKind) {
  return Object.prototype.hasOwnProperty.call(ACTIVITIES, sessionKind) ? ACTIVITIES[sessionKind] : undefined;
}

export function sessionSubject(sessionKind) {
  return Object.prototype.hasOwnProperty.call(SUBJECTS, sessionKind) ? SUBJECTS[sessionKind] : null;
}

// state is taskControls(task).state: a lifecycle_state worded by
// lifecycleControlState (paused before the first run reads "held";
// interrupted reads as paused), or running without a current snapshot.
// A terminal lifecycle precedes its record; report settlement without
// claiming a final result before that record arrives.
export function lifecycleTitle(state, subject) {
  const noun = subject.toLowerCase();
  switch (state) {
    case "pending": return `${subject} waiting to start`;
    case "held": return `${subject} paused, not started`;
    case "paused": return `${subject} paused`;
    case "pausing": return `Pausing ${noun}`;
    case "canceling": return `Canceling ${noun}`;
    case "completed": case "failed": case "canceled": case "refused": return `${subject} finishing`;
    default: return `${subject} in progress`;
  }
}

// The card's Pause/Resume toggle while it is usable: "pause" or "resume", else
// null while hidden or disabled. model: the render model's controls, control
// and pauseBlocked. The card and the lifecycle wording share this rule, so the
// wording never names a refused control.
export function usableToggle(model) {
  if (model.controls !== true || TERMINAL_STATES.has(model.control.state) || model.pauseBlocked === true) return null;
  return model.control.canResume ? "resume" : model.control.canPause ? "pause" : null;
}

// page carries the usable page toggle or the rail's current bulkResume, plus
// Details availability. settled means the session's final record has landed.
export function lifecycleGuidance(state, subject, page, settled = false) {
  if (settled) return page?.details === true ? "Review item results in Details." : "Results are available when the review loads.";
  const resume = (rail) => page?.bulkResume === true ? ` ${rail}` : usableToggle(page) === "resume" ? " Resume when ready." : "";
  switch (state) {
    case "pending": return `${subject} is waiting to start. It starts automatically.`;
    case "held": return `${subject} was paused before it started.${resume("Use Resume all to start it.")}`;
    case "paused": return `${subject} is paused.${resume("Use Resume all to continue.")}`;
    case "pausing": return "Pausing at the next safe checkpoint.";
    case "canceling": return "Canceling at the next safe checkpoint.";
    case "completed": case "failed": case "canceled": case "refused": return `${subject} has stopped. Waiting for its final record.`;
    default: return `${subject} is in progress.`;
  }
}

// The lifecycle guidance a page keeps beside its other status messages: a
// session waiting, held, paused, pausing or canceling. Empty otherwise.
export function lifecycleAdvice(state, subject, page) {
  return (ADVICE_STATES.has(state) || TERMINAL_STATES.has(state)) ? lifecycleGuidance(state, subject, page) : "";
}


const EXECUTION_LABELS = Object.freeze({
  succeeded: "Completed", skipped: "Skipped", failed: "Failed", canceled: "Canceled",
  deferred: "Deferred", blocked: "Blocked", verified: "Verified", baselined: "Baselined",
  mismatched: "Mismatch", modified: "Modified", missing: "Missing", unsupported: "Unsupported",
  error: "Error", "recorded-copy": "Recorded copy", "already-verified": "Already verified",
  unrecorded: "Unrecorded", superseded: "Superseded", "not-applicable": "Not applicable",
  "not-run": "Not run", incomplete: "Incomplete", degraded: "Degraded", ok: "OK",
});
export const executionLabel = (value) => Object.prototype.hasOwnProperty.call(EXECUTION_LABELS, value)
  ? EXECUTION_LABELS[value]
  : typeof value === "string"
    ? value.replaceAll("_", " ").replaceAll("-", " ").replace(/^./, (first) => first.toUpperCase())
    : "Unknown";

// The owner of what a terminal result says about its recording and audit axes,
// for every page and the rail. Each is "ok" or "degraded"; a degraded item
// recording may have left results out of the ledger, and a degraded audit
// (worded History recording) may have left some or all of the run out of
// History. Files are not affected by either.
// full: a sentence per warning for the status cards; short: the rail's words.
// Both are empty when neither axis degraded, and for a result without the axes.
const NO_WARNINGS = Object.freeze({ full: Object.freeze([]), short: Object.freeze([]) });
const AUDIT_WARNING = Object.freeze({
  full: "History recording degraded: some or all of this run may be missing from History. This does not affect your files.",
  short: "History recording degraded",
});

export function resultWarnings(result) {
  const full = [];
  const short = [];
  if (result?.recording === "degraded") {
    full.push("Item recording degraded: some item results may not be saved. This does not affect your files.");
    short.push("Item recording degraded");
  }
  if (result?.audit === "degraded") {
    full.push(AUDIT_WARNING.full);
    short.push(AUDIT_WARNING.short);
  }
  return full.length === 0 ? NO_WARNINGS : Object.freeze({ full: Object.freeze(full), short: Object.freeze(short) });
}

// The same audit warning while a run is live, in the same shape: the
// snapshot's live_audit_degraded, which the reducer clears once it sees a
// terminal state or result, so the terminal result's own axes (above) take
// over. Advisory; it words no title, tone or control. Pages read it through
// taskStatusDigest's liveWarnings.
const LIVE_AUDIT_WARNINGS = Object.freeze({
  full: Object.freeze([AUDIT_WARNING.full]), short: Object.freeze([AUDIT_WARNING.short]),
});

function liveWarnings(snapshot) {
  return snapshot?.live_audit_degraded === true ? LIVE_AUDIT_WARNINGS : NO_WARNINGS;
}

// The marker beside a run-sourced row label whose item recording was degraded:
// the ledger does not hold that result, so the label is not ledger evidence.
export const NOT_RECORDED = "Not recorded";

// The Details lines for the same two axes: the axis states, then the
// task-wide recording issues and the degraded-item count.
export function recordingAxes(result) {
  return [`Item recording: ${executionLabel(result.recording)}`, `Audit: ${executionLabel(result.audit)}`];
}

export function recordingIssues(result) {
  const issues = result.recording_issues.map((issue) => `Recording ${executionLabel(issue.reason)}${issue.detail == null ? "" : `: ${issue.detail}`}`);
  if (result.recording_degraded_items > 0) issues.push(`${result.recording_degraded_items} items have degraded recording`);
  return issues;
}

function pathValue(value) {
  return typeof value === "string" && value.trim() !== "" ? value : "-";
}

function formatRemainingTime(estimate) {
  const seconds = Math.ceil(estimate);
  const duration = [
    [Math.floor(seconds / 3600), "hour"],
    [Math.floor(seconds / 60) % 60, "minute"],
    [seconds <= 180 ? seconds % 60 : 0, "second"],
  ].filter(([count]) => count > 0)
    .map(([count, unit]) => `${count} ${unit}${count === 1 ? "" : "s"}`)
    .join(" ");
  return `${duration || "0 seconds"} remaining`;
}

// The digest's progress from a task snapshot's presentation. The reducer owns
// every value here, rate and ETA included; the browser only formats them.
export function snapshotProgress(snapshot) {
  return {
    value: snapshot.presentation.value,
    determinate: snapshot.presentation.determinate,
    indeterminate: snapshot.presentation.indeterminate,
    done: snapshot.presentation.items_done,
    total: snapshot.presentation.items_total,
    phase: snapshot.phase,
    throughputBytesPerSecond: snapshot.presentation.throughput_bytes_per_second,
    etaSeconds: snapshot.presentation.eta_seconds,
  };
}

// "N of M items" for a progress with known counts, else null.
export function itemCountsText(progress) {
  return Number.isSafeInteger(progress?.done) && Number.isSafeInteger(progress?.total)
    ? `${progress.done} of ${progress.total} items` : null;
}

const percentText = (progress) => progress?.determinate === true ? `${Math.round(progress.value)}%` : null;
const rateText = (progress) => Number.isFinite(progress?.throughputBytesPerSecond)
  ? `${formatByteCount(BigInt(Math.round(progress.throughputBytesPerSecond)))}/s` : null;
const remainingText = (progress) => Number.isFinite(progress?.etaSeconds)
  ? formatRemainingTime(progress.etaSeconds) : null;
const joinFacts = (parts) => parts.filter(Boolean).join(" · ") || null;

// The status cards' progress facts, after an optional label: counts, percent,
// rate and time remaining, each omitted while unknown; null when there is
// nothing to say. The reducer owns rate and ETA and when they clear
// (Presentation and responsiveness in DESKTOP_UI); this only formats them.
export function progressFacts(progress, label = null) {
  return joinFacts([label, itemCountsText(progress), percentText(progress), rateText(progress), remainingText(progress)]);
}

// The rail's variant of the same facts: the rail line is one elided line beside
// its own progress bar, so it drops percent and puts time remaining ahead of rate.
export function railProgressFacts(progress) {
  return joinFacts([itemCountsText(progress), remainingText(progress), rateText(progress)]);
}

export function projectActiveOperationProgress(presentation, operationId) {
  const active = presentation?.activeItem;
  if (active === null || active === undefined || active.item_id !== operationId
      || !["operation", "integrity"].includes(active.item_type)) {
    return null;
  }
  if (active.item_type === "integrity" || presentation.phase === "verify") {
    return Object.freeze({
      verification: true,
      verificationProgressPercent: presentation.itemPercent ?? undefined,
    });
  }
  return Object.freeze({
    lifecycleKey: "executing",
    progressPercent: presentation.itemPercent ?? undefined,
  });
}

// Presentation only: the dispatcher still decides every control command.
export function taskControls(task) {
  const snapshot = record.activeSnapshot(task);
  return Object.freeze({
    state: record.controlState(task),
    canPause: snapshot?.can_pause === true,
    canResume: snapshot?.can_resume === true,
    canStop: snapshot?.can_stop === true,
  });
}

// Pause all pauses running sessions and holds waiting ones; Resume all
// releases paused ones. Each button is offered while some rail task shows a
// session it would act on; the dispatcher decides at the moment of the call.
export function bulkControlAvailability(tasks) {
  let pause = false;
  let resume = false;
  for (const task of tasks) {
    const snapshot = record.activeSnapshot(task);
    if (snapshot === null) continue;
    pause ||= snapshot.can_pause || snapshot.lifecycle_state === "pending";
    resume ||= snapshot.can_resume;
  }
  return Object.freeze({ pause, resume });
}

// The rail and a page with lost observation share recovery precedence and
// action availability. A received pending Close permits observation again;
// an unresolved Close request keeps its bridge fence until its outcome lands.
export function taskRecoveryActions(task) {
  const checkRelease = record.releaseRecovery(task)?.canCheck === true;
  const checkClose = record.closePending(task) === true && record.closeRecovery(task)?.canCheck === true;
  const closeUnavailable = record.closeRecovery(task)?.state === "fixed-unknown";
  const closeInFlight = record.closePending(task) === true && !record.closeAwaitingTerminal(task) && !record.closeManualReady(task);
  const retryVisible = (checkRelease || typeof record.recoveryRetry(task) === "function")
    && !checkClose && !closeUnavailable && !closeInFlight;
  const retryDisabled = record.recoveryRunning(task) === true || record.releaseRecovery(task)?.checking === true;
  const message = record.closePending(task)
    ? checkClose ? record.closeRecovery(task).checking ? "Checking Close outcome…" : "Use Close to check outcome."
      : record.closeManualReady(task) ? "Use Retry close to check cleanup."
        : wording(record.closeRecovery(task)?.message ?? record.closeMessage(task))
          ?? (record.sessionId(task) === null ? "Closing…" : "Canceling and closing…")
    : closeUnavailable ? wording(record.closeRecovery(task).message)
    : record.releaseRecovery(task)?.message ? checkRelease
      ? record.releaseRecovery(task).checking ? "Checking outcome…" : "Use Check outcome." : wording(record.releaseRecovery(task).message)
    : record.closeFailed(task) && record.error(task) ? wording(record.error(task))
    : record.drainUnavailable(task) ? retryDisabled ? "Retrying task updates…"
      : retryVisible ? "Task updates stopped. Select Retry updates on this task." : "Task updates stopped."
    : null;
  return Object.freeze({checkRelease, checkClose, closeUnavailable, retryVisible, retryDisabled, message});
}

const CAPACITY_INTEGRITY_RESULTS = new Set(["not-run", "verified", "baselined"]);

export function isCapacityOnlyExecution(execution) {
  const result = execution?.result ?? null;
  return result !== null
    && execution.disk_capacity_failure_count > 0
    && execution.failed_operation_count === execution.disk_capacity_failure_count
    && CAPACITY_INTEGRITY_RESULTS.has(result.integrity)
    && result.recording === "ok"
    && result.audit === "ok";
}

const EMPTY_EXECUTION = Object.freeze({
  session_id: null, result: null, started_at: null, ended_at: null,
  failed_operation_count: 0, disk_capacity_failure_count: 0,
  gap: null, trash_location: null,
});

export function selectTaskExecution(task) {
  const executionSessionId = record.executionSessionId(task) ?? record.sessionId(task) ?? null;
  const snapshot = record.executionSnapshot(task) != null
    && record.executionSnapshot(task).session_id === executionSessionId
    ? record.executionSnapshot(task)
    : record.sessionKind(task) === "sync-execution" && record.snapshot(task)?.session_id === executionSessionId
      ? record.snapshot(task) : null;
  const retained = record.planReview(task)?.window?.execution ?? record.originalExecution(task);
  if (!record.executionExists(task)) {
    return { snapshot, sessionState: snapshot?.session_state ?? record.executionSessionState(task) ?? record.sessionState(task) ?? null,
      execution: EMPTY_EXECUTION };
  }
  if (snapshot === null) {
    const execution = retained !== null
      && (executionSessionId == null || retained.session_id === executionSessionId)
      ? retained : EMPTY_EXECUTION;
    return { snapshot: null, sessionState: record.executionSessionState(task) ?? null, execution };
  }
  const sameSession = retained?.session_id === snapshot.session_id;
  const terminalWindow = sameSession && retained.result != null
    && snapshot.terminal_result !== null;
  return {
    snapshot,
    sessionState: snapshot.session_state,
    execution: {
      session_id: snapshot.session_id,
      result: snapshot.terminal_result,
      started_at: snapshot.started_at,
      ended_at: snapshot.ended_at,
      failed_operation_count: terminalWindow ? retained.failed_operation_count : 0,
      disk_capacity_failure_count: terminalWindow ? retained.disk_capacity_failure_count : 0,
      trash_location: terminalWindow ? retained.trash_location ?? null : null,
      gap: sameSession ? retained.gap ?? null : null,
    },
  };
}

export function executionHeadline(result, capacityOnly = false) {
  if (result.disposition === "unrun") return "Execution did not start";
  if (capacityOnly) return "Needs target space";
  return ({
    failed: "Execution failed", partial: "Execution needs review",
    refused: "Execution did not start", mismatch: "Verification mismatch",
    canceled: "Execution canceled", "verification-incomplete": "Verification incomplete",
    degraded: "Execution completed with issues", "all-noop": "Execution completed",
    success: "Execution completed",
  })[result.headline] ?? "Execution needs review";
}

function terminalDigest(result, fallbackState) {
  if (result === null || typeof result !== "object") return null;
  if (result.disposition === "unrun") {
    return { title: executionHeadline(result), state: "error", detail: "Execution did not start. Plan again is available." };
  }
  const labels = {
    failed: "error", partial: "error", refused: "error", mismatch: "error",
    canceled: "canceled", "verification-incomplete": "degraded", degraded: "degraded",
    "all-noop": "completed", success: "completed",
  };
  const title = executionHeadline(result);
  const state = labels[result.headline] ?? "error";
  const detail = result.error ?? `${title}.`;
  return { title, state, detail, fallbackState };
}

export function planReviewRefusal(task) {
  const fact = record.currentSnapshot(task)?.terminal_result?.review_refusal;
  return record.sessionKind(task) === "sync-plan" && fact?.tree_kind === "plan" ? fact : null;
}

function planLimitDetail(fact) {
  const notices = fact.population === "informational";
  if (fact.axis === "rows") {
    return `The review exceeds ${fact.row_limit.toLocaleString("en-US")} ${notices ? "notices" : "plan items"}.`;
  }
  if (fact.axis === "logical-bytes") {
    return `The estimated space required exceeds ${BigInt(fact.byte_limit).toLocaleString("en-US")} bytes.`;
  }
  return `The review exceeds ${formatByteCount(fact.byte_limit)} of ${notices ? "notice data" : "plan data"}.`;
}

// An ended baseline, Verify or rebaseline run. Its title and state follow the
// headline, which the classifier owns (event_v5); the warnings follow the
// recording and audit axes whatever the headline, in `warnings` and after the
// detail. A "degraded" headline is a run that completed and only those axes
// degraded, so it reads completed, never incomplete.
function ordinaryTerminalDigest(result, fallbackState, mode) {
  const label = ({baseline: "Baseline", verify: "Verification", rebaseline: "Rebaseline"})[mode];
  if (label === undefined || !isTerminalState(fallbackState)) return null;
  const warnings = resultWarnings(result);
  const digest = (title, state, detail, kind = null) => ({title, state, kind, warnings,
    detail: [detail, ...warnings.full].filter(Boolean).join(" ")});
  if (result?.disposition === "unrun" || fallbackState === "refused") {
    return digest(`${label} did not start`, "error", `${label} did not start.`);
  }
  if (fallbackState === "canceled" || result?.headline === "canceled") {
    return digest(`${label} canceled`, "canceled", `${label} canceled.`);
  }
  if (fallbackState === "failed" || ["failed", "partial", "mismatch"].includes(result?.headline)) {
    return digest(`${label} needs review`, "error", result?.error ?? `${label} needs review.`);
  }
  if (mode === "verify" && result?.headline === "verification-incomplete" && result.integrity === "baselined") {
    // Degraded recording or audit keeps the title and the warnings but not the
    // baseline_created kind, which the pages read as a clean baseline.
    const clean = warnings.full.length === 0 && result.recording === "ok" && result.audit === "ok";
    return digest("Baseline created", clean ? "completed" : "degraded",
      "Files without prior checksums received new baselines, not verification. Any existing baselines matched.",
      clean ? "baseline_created" : null);
  }
  if (result?.headline === "verification-incomplete") {
    return digest(`${label} incomplete`, "degraded", result?.error ?? `${label} incomplete.`);
  }
  if (result?.headline === "degraded") {
    return digest(`${label} completed`, "degraded", result?.error ?? (warnings.full.length === 0 ? `${label} completed.` : ""));
  }
  return digest(`${label} completed`, "completed", `${label} completed.`);
}

export function terminalStatusLine(execution, sessionState = null) {
  const result = execution.result;
  if (result === null && !isTerminalState(sessionState)) return null;
  const outcome = result === null
    ? ({ completed: "Execution completed", failed: "Execution failed",
      refused: "Execution did not start", canceled: "Execution canceled" })[sessionState]
    : result.headline === "failed" ? "Execution failed"
    : result.headline === "partial" || result.headline === "mismatch" ? "Execution needs review"
      : result.headline === "refused" || result.disposition === "unrun" ? "Execution did not start"
        : result.headline === "canceled" ? "Execution canceled"
          : result.recording === "degraded" ? "Recording degraded"
            : result.headline === "success" || result.headline === "all-noop" ? "Execution OK"
              : "Execution needs review";
  const ended = Date.parse(execution.ended_at);
  const completionTime = formatLocalDateTime(ended);
  const completed = completionTime === null ? null : `Completed ${completionTime}`;
  const started = Date.parse(execution.started_at);
  const elapsed = Number.isFinite(started) && Number.isFinite(ended) && ended >= started
    ? Math.floor((ended - started) / 1000) : null;
  const duration = elapsed === null ? null
    : [elapsed >= 3600 ? `${Math.floor(elapsed / 3600)}h` : null,
      elapsed >= 60 ? `${Math.floor(elapsed % 3600 / 60)}m` : null,
      `${elapsed % 60}s`].filter(Boolean).join(" ") + " elapsed";
  return [outcome, completed, duration].filter(Boolean).join(" · ");
}

// A task error as the rail words it. A failed first read of the selected task's
// Plan review (plan_unavailable) offers Reload view on the page; selecting a
// task whose first Plan read failed reads it again.
export function taskErrorText(task, unselected = false) {
  if (!unselected || record.error(task)?.code !== "plan_unavailable") return wording(record.error(task));
  return wording(record.error(task), "rail-unread");
}

// unselected: the rail shows this task while another task or Settings is current.
// view: the task's render view from app.js (bulkResumeAvailable).
export function taskStatusDigest(task, unselected = false, view = null) {
  const summary = record.planReview(task)?.summary ?? null;
  const refusal = planReviewRefusal(task);
  const form = record.form(task) ?? null;
  // A Plan session still current after its execution exists words that
  // execution, never its own end; an execution state not yet reported words
  // the execution in progress.
  const planOutlivedByExecution = record.executionExists(task) && record.sessionKind(task) === "sync-plan";
  const snapshot = planOutlivedByExecution ? null : record.currentSnapshot(task);
  const executionState = planOutlivedByExecution ? record.executionSessionState(task) ?? "active"
    : snapshot?.session_state ?? record.sessionState(task) ?? null;
  const lifecycle = planOutlivedByExecution ? null : taskControls(task).state;
  const finalizing = executionState === "active" && TERMINAL_STATES.has(lifecycle);
  const currentExecution = record.sessionKind(task) === "sync-execution" || planOutlivedByExecution;
  const currentOrdinary = ["baseline", "verify", "rebaseline"].includes(record.sessionKind(task))
    ? record.sessionKind(task) : null;
  const selectedExecution = currentExecution ? selectTaskExecution(task) : null;
  const execution = selectedExecution?.execution ?? EMPTY_EXECUTION;
  const attempt = ["sync-plan", "inventory"].includes(form?.attempt?.kind) ? form.attempt : null;
  const checkingFolders = attempt?.running === true && !attempt.dispatched;
  const scanning = !TERMINAL_STATES.has(executionState) && record.inventoryError(task) == null && (record.sessionKind(task) === "inventory"
      || (record.taskKind(task) === "inventory" && record.sessionKind(task) == null) || attempt?.kind === "inventory")
    && (executionState === "active"
      || (attempt?.running === true && attempt.dispatched));
  // Planning has no item-level progress, but the shell can still tell us that
  // it is underway. Keep the task rail animated while the start request is
  // being admitted, while a new plan view is loading, or while an active task
  // has not produced a plan yet. Once a plan is available, an existing active
  // session is a ready-to-review plan rather than an indeterminate operation.
  const planning = !TERMINAL_STATES.has(executionState) && record.error(task) == null && record.taskKind(task) !== "inventory" && !record.executionExists(task) && (
    record.reviewLoading(task) === true
    || (summary === null && executionState === "active")
    || (["sync-plan", "plan-again"].includes(form?.attempt?.kind)
      && form.attempt.dispatched === true && form.attempt.running === true)
  );
  // A completed plan session has built its plan; its review is read only once
  // the task is selected, so an unread review states no counts or outcome.
  const unreadPlan = summary === null && !record.executionExists(task)
    && record.sessionKind(task) === "sync-plan" && executionState === "completed";
  const control = taskControls(task);
  // Pause all holds a waiting session before it starts; it is paused, not running.
  const held = control.state === "held" && record.error(task) == null && record.releaseRecovery(task)?.message == null;
  // Admitted but not yet started: queued behind other work.
  const waiting = control.state === "pending" && executionState === "active"
    && record.error(task) == null && record.releaseRecovery(task)?.message == null;
  const progress = snapshot !== null ? snapshotProgress(snapshot) : held || waiting ? { value: 0, determinate: false, indeterminate: false, phase: null }
    : checkingFolders || scanning || planning
    ? { value: 0, determinate: false, indeterminate: true, phase: "plan" }
    : (summary !== null || record.error(task) != null) && !record.executionExists(task)
      ? { value: 0, determinate: false, indeterminate: false, phase: null }
      : { value: 0, determinate: false, indeterminate: executionState === "active", phase: null };
  if (record.drainUnavailable(task) || finalizing || held || waiting || control.state === "paused") progress.indeterminate = false;
  const changing = executionState === "active" && ["pausing", "paused", "canceling"].includes(control.state);
  const activeTerminalResult = currentExecution ? execution?.result ?? null : null;
  const terminal = terminalDigest(activeTerminalResult, executionState);
  const ordinaryTerminal = ordinaryTerminalDigest(
    currentOrdinary === null ? null : snapshot?.terminal_result ?? null,
    executionState,
    currentOrdinary,
  );
  const releaseMessage = wording(record.releaseRecovery(task)?.message);
  let title = "New task";
  let state = "new";
  // A code naming a digest that a reader treats specially; null for the rest.
  let kind = null;
  // The recording and audit warnings of an ended integrity run, while its
  // result words the digest (resultWarnings).
  let warnings = NO_WARNINGS;
  // The live audit warning of the execution or integrity run the digest
  // words, until its terminal state (liveWarnings).
  let live = liveWarnings(selectedExecution !== null ? selectedExecution.snapshot
    : currentOrdinary !== null ? snapshot : null);
  if (releaseMessage !== null || record.error(task) != null) {
    [title, state] = ["Error", "error"];
  }
  else if (refusal !== null) [title, state] = ["Plan limit exceeded", "error"];
  else if (checkingFolders) [title, state] = ["Checking folders", "planning"];
  else if (attempt !== null && !attempt.running) [title, state] = ["Outcome unknown", "error"];
  else if (finalizing) [title, state] = [lifecycleTitle(lifecycle, sessionSubject(record.sessionKind(task)) ?? "Task"), "waiting"];
  else if (held) [title, state] = ["Paused, not started", "paused"];
  else if (waiting) [title, state] = ["Waiting to start", "waiting"];
  else if (changing) [title, state] = [lifecycleTitle(control.state, sessionSubject(record.sessionKind(task)) ?? "Task"),
    control.state === "paused" ? "paused" : currentOrdinary !== null ? "verifying" : currentExecution ? "executing" : "planning"];
  else if (scanning) [title, state] = ["Scanning", "planning"];
  else if (planning) [title, state] = ["Planning", "planning"];
  else if (summary !== null && !record.executionExists(task) && record.sessionKind(task) !== "inventory") [title, state] = ["Plan ready", "plan"];
  else if (unreadPlan) [title, state] = ["Plan ready", "plan"];
  else if (terminal !== null) ({ title, state } = terminal);
  else if (ordinaryTerminal !== null) ({ title, state, kind, warnings } = ordinaryTerminal);
  else if (isTerminalState(executionState)) {
    const operation = currentExecution ? "Execution" : record.taskKind(task) === "inventory" ? "Inventory scan" : null;
    title = operation === null ? ({completed: "Completed", canceled: "Canceled"})[executionState] ?? "Error"
      : `${operation} ${executionState === "refused" ? "did not start" : executionState}`;
    state = ({completed: "completed", canceled: "canceled"})[executionState] ?? "error";
  }
  else if (record.executionExists(task) && currentExecution) {
    title = progress.phase === "verify" ? "Verifying" : "Execution in progress";
    state = progress.phase === "verify" ? "verifying" : "executing";
  } else if (executionState === "active" && ["inventory", "baseline", "verify", "rebaseline"].includes(record.sessionKind(task))) {
    title = activityLabel(record.sessionKind(task));
    state = ({inventory: "planning", baseline: "verifying", verify: "verifying", rebaseline: "verifying"})[record.sessionKind(task)];
  } else if (executionState === "active") {
    title = record.taskKind(task) === "inventory" ? "Inventory" : "Planning";
    state = "planning";
  }
  // The rail's active detail: its progress facts once item counts are known.
  const progressDetail = (unknown) => {
    const facts = progress.total == null ? null : railProgressFacts(progress);
    return facts === null ? unknown : `${facts}.`;
  };
  let detail;
  if (releaseMessage !== null) detail = releaseMessage;
  else if (record.error(task) != null) detail = taskErrorText(task, unselected);
  else if (refusal !== null) detail = planLimitDetail(refusal);
  else if (attempt?.recovery?.message) detail = wording(attempt.recovery.message);
  else if (checkingFolders) detail = "Checking the selected folders before starting.";
  else if (finalizing) detail = lifecycleGuidance(lifecycle, sessionSubject(record.sessionKind(task)) ?? "Task", {});
  else if (held) detail = view?.bulkResumeAvailable === true ? "Paused before it started. Use Resume all to start it." : "Paused before it started.";
  else if (waiting) detail = "Queued behind other work; it starts automatically.";
  else if (changing) detail = lifecycleGuidance(control.state, sessionSubject(record.sessionKind(task)) ?? "Task", { bulkResume: view?.bulkResumeAvailable === true });
  else if (scanning) detail = "Inventory scan in progress.";
  else if (planning) detail = "Planning in progress.";
  else if (summary !== null && !record.executionExists(task)) detail = "Review the plan before execution.";
  else if (unreadPlan) detail = unselected && record.reviewLoading(task) !== true
    ? "Select the task to review the plan." : "Loading the plan…";
  else if (terminal !== null) detail = terminal.detail;
  else if (ordinaryTerminal !== null) detail = ordinaryTerminal.detail;
  else if (isTerminalState(executionState)) detail = `${title}.`;
  else if (summary === null && record.executionExists(task) && currentExecution) detail = progressDetail("Execution in progress.");
  else if (executionState === "active" && ["inventory", "baseline", "verify", "rebaseline"].includes(record.sessionKind(task))) detail = progressDetail("Inventory activity in progress.");
  else if (summary === null && executionState === "active") detail = record.taskKind(task) === "inventory"
    ? "Inventory in progress." : "Planning in progress.";
  else if (summary === null) detail = "Choose a source and target.";
  else if (record.executionExists(task) && currentExecution) detail = progressDetail("Execution in progress.");
  else detail = "Choose a source and target.";
  if (record.drainUnavailable(task)) {
    const recovery = taskRecoveryActions(task);
    title = recovery.closeUnavailable ? "Outcome unavailable" : "Updates unavailable";
    kind = null;
    warnings = NO_WARNINGS;
    live = NO_WARNINGS;
    state = recovery.closeUnavailable ? "unavailable" : "error";
    detail = recovery.message;
  }
  if (snapshot?.progress_inconsistent === true) {
    detail = `${detail} Some progress updates were inconsistent.`;
  }
  return Object.freeze({
    title, state, kind, warnings, liveWarnings: live, detail,
    sourcePath: pathValue(summary?.source_path ?? form?.source?.text),
    targetPath: pathValue(summary?.target_path ?? form?.target?.text),
    progress,
  });
}
