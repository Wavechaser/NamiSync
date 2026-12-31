import * as record from "./task_record.js";
import { formatByteCount, formatLocalDateTime } from "./format.js";
import { cardWording, cause, wording } from "./causes.js";

const SUBJECTS = Object.freeze({
  "sync-plan": "Planning", comparison: "Comparison", storage: "Storage scan", adoption: "Checksum adoption",
  inventory: "Inventory scan", "sync-execution": "Execution",
  baseline: "Baseline", verify: "Verification", rebaseline: "Rebaseline",
  purge: "Purge", forget: "Forget", restore: "Restore", reset: "Reset", prune: "Prune",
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

// Whether the card's Cancel is usable: the rule that enables it. model as above,
// with cancelBlocked.
export function usableCancel(model) {
  return model.controls === true && !TERMINAL_STATES.has(model.control.state) && model.cancelBlocked !== true
    && model.control.canStop === true;
}

// How to change the setup of an execution that waits or is paused, while its Cancel is usable
// and has not been accepted already (attempt: the task's control request).
export function changeSetupAdvice(model, attempt) {
  const canceled = attempt?.actionName === "cancel" && attempt.accepted && !attempt.superseded;
  return ["pending", "held", "paused"].includes(model.control.state) && usableCancel(model) && !canceled
    ? "To change its setup, select Cancel execution first." : "";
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
const NO_ADVICE = Object.freeze([]);
const AUDIT_WARNING = Object.freeze({
  full: "History recording degraded: some or all of this run may be missing from History. This does not affect your files.",
  short: "History recording degraded",
});

export function comparisonRecording(result) {
  if (!result) return "Inventory outcome unknown.";
  const side = name => {
    const phase = result.phases.find(value => value.phase === "inventory-" + name);
    if (phase?.status === "completed") return "recorded";
    if (phase?.status === "incomplete" || result.disposition === "unrun") return "not recorded";
    return "unconfirmed";
  };
  return `Inventory · A ${side("a")} · B ${side("b")}.`;
}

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
  const audit = snapshot?.live_audit_degraded === true ? LIVE_AUDIT_WARNINGS : NO_WARNINGS;
  if (!snapshot?.resume_notice) return audit;
  return Object.freeze({
    full: Object.freeze([snapshot.resume_notice, ...audit.full]),
    short: Object.freeze([snapshot.resume_notice.replace(/\.$/, ""), ...audit.short]),
  });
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

// A progress bar's lifecycle cue (components.css data-lifecycle): a paused or
// held run's bar is paused, a canceled session's is canceled, a pausing or
// canceling one says so; null keeps the active fill.
export function progressLifecycle(controlState, sessionState) {
  if (sessionState === "canceled") return "canceled";
  if (controlState === "paused" || controlState === "held") return "paused";
  return controlState === "pausing" || controlState === "canceling" ? controlState : null;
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

// The rail's time remaining, compact: whole seconds rounded up, seconds shown
// under three minutes, hours with minutes from an hour ("20s", "1min 10s",
// "5min", "2h 30m").
function compactRemainingTime(estimate) {
  const seconds = Math.ceil(estimate);
  if (seconds < 60) return `${seconds}s`;
  if (seconds < 3600) {
    const minutes = Math.floor(seconds / 60);
    return seconds < 180 && seconds % 60 > 0 ? `${minutes}min ${seconds % 60}s` : `${minutes}min`;
  }
  const minutes = Math.floor(seconds / 60) % 60;
  return `${Math.floor(seconds / 3600)}h${minutes > 0 ? ` ${minutes}m` : ""}`;
}

// The rail's variant of the same facts: the rail has its own progress bar,
// so it drops percent and the word "items", and puts a
// compact time remaining ahead of rate ("3 of 10 · 1min 5s · 1.50 KiB/s").
export function railProgressFacts(progress) {
  const counts = Number.isSafeInteger(progress?.done) && Number.isSafeInteger(progress?.total)
    ? `${progress.done} of ${progress.total}` : null;
  const remaining = Number.isFinite(progress?.etaSeconds) ? compactRemainingTime(progress.etaSeconds) : null;
  return joinFacts([counts, remaining, rateText(progress)]);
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
    canStop: snapshot?.can_stop === true && !record.needsOpenBeforeStop(task),
  });
}

// The folder check, scan or planning whose Cancel the page offers, named as its
// subject, or null. A folder check can always be abandoned. Once its start is sent,
// nothing is offered until a session is known. An active session can stop from the
// moment it is named; its own snapshot, once here, says when it no longer can.
export function stopTarget(task) {
  const kinds = ["sync-plan", "inventory", "comparison", "storage"];
  let subject;
  if (record.sessionId(task) == null) {
    const attempt = record.form(task)?.attempt;
    if (attempt?.running !== true || attempt.dispatched || !kinds.includes(attempt.kind)) return null;
    subject = "Folder check";
  } else {
    const kind = record.sessionKind(task);
    if (!kinds.includes(kind) || record.sessionState(task) !== "active") return null;
    subject = sessionSubject(kind);
  }
  return Object.freeze({ subject, canStop: taskCanStop(task) });
}

// Whether a Close or a Cancel this page sent is already ending the task.
function ending(task) {
  const stop = record.stopAttempt(task);
  return record.closeHoldsReview(task) || stop?.pending === true || stop?.accepted === true;
}

// Whether the task's updates stopped with its session last known active. Its own
// controls are withheld, but a bulk request reaches it like any other.
const unobserved = (task) => record.drainUnavailable(task) && record.sessionState(task) === "active" && !ending(task);

// Whether a task of any kind can stop now: a folder check
// whose start is not sent (an Edit setup draft's too), or an active session, by its
// own snapshot once here, that no Close or earlier Cancel already ends.
export function taskCanStop(task) {
  const check = record.form(task)?.attempt;
  if (ending(task)) return false;
  if (check != null && !check.dispatched) return true;
  if (record.sessionId(task) == null || record.sessionState(task) !== "active") return false;
  return record.currentSnapshot(task) === null ? !record.drainUnavailable(task) : taskControls(task).canStop;
}

// What Stop all counts: also a task whose updates stopped, unless its last snapshot
// said it could not stop.
export const stoppableCount = (tasks) => [...tasks].filter((task) => taskCanStop(task)
  || (unobserved(task) && record.currentSnapshot(task)?.can_stop !== false)).length;

// A start this page has sent whose session it does not know yet: Stop all neither
// counts it nor is sure to reach it.
export function startUnanswered(task) {
  const start = record.form(task)?.attempt;
  const action = record.inventoryAction(task);
  return record.sessionState(task) !== "active" && ((start?.dispatched === true && start.running && !start.confirming)
    || record.executionAttempt(task)?.state === "submitting"
    || (action?.pending === true && (action.kind === "refresh" || action.submissionStarted === true)));
}

// Pause all pauses running sessions and holds waiting ones; Resume all
// releases paused ones. Each button is offered while some rail task shows a
// session it would act on; the dispatcher decides at the moment of the call. An active
// task whose first snapshot has not come offers both, for only that says its state. So
// does one whose updates stopped, for it may have paused or resumed unseen, unless its
// last snapshot was of work that cannot pause.
// batch: what they can do to the page's pair batch, which no session shows
// (setup_commands.js batchControl), or null.
export function bulkControlAvailability(tasks, batch = null) {
  let pause = batch?.pause === true;
  let resume = batch?.resume === true;
  for (const task of tasks) {
    if (record.restoreState(task) === "opening") continue;
    const last = record.currentSnapshot(task);
    if (last === null ? record.sessionState(task) === "active" && !ending(task)
      : unobserved(task) && (last.can_pause || last.can_resume || ["pending", "pausing"].includes(last.lifecycle_state))) {
      pause = resume = true;
    }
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
export function taskRecoveryActions(task, compact = false) {
  const messageText = compact ? cardWording : wording;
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
        : messageText(record.closeRecovery(task)?.message ?? record.closeMessage(task))
          ?? (record.sessionState(task) === "active" ? "Canceling and closing…" : "Closing…")
    : closeUnavailable ? messageText(record.closeRecovery(task).message)
    : record.releaseRecovery(task)?.message ? checkRelease
      ? record.releaseRecovery(task).checking ? "Checking outcome…" : "Use Check outcome." : messageText(record.releaseRecovery(task).message)
    : record.closeFailed(task) && record.error(task) ? messageText(record.error(task))
    : record.drainUnavailable(task) ? retryDisabled ? "Retrying task updates…"
      : retryVisible ? compact ? "Select Retry updates." : "Task updates stopped. Select Retry updates on this task." : "Task updates stopped."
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
      refusal: terminalWindow ? retained.refusal : null,
      trash_location: terminalWindow ? retained.trash_location ?? null : null,
      gap: sameSession ? retained.gap ?? null : null,
    },
  };
}

// Whether the user canceled a run before it started. Any other run that never ran was
// refused, or failed first.
export const canceledUnrun = (result) => result?.disposition === "unrun" && result.headline === "canceled";

export function executionHeadline(result, capacityOnly = false) {
  if (result.disposition === "unrun" && !canceledUnrun(result)) return "Execution did not start";
  if (capacityOnly) return "Needs target space";
  return ({
    failed: "Execution failed", partial: "Execution needs review",
    refused: "Execution did not start", mismatch: "Verification mismatch",
    canceled: "Execution canceled", "verification-incomplete": "Verification incomplete",
    degraded: "Execution completed with issues", "all-noop": "Execution completed",
    success: "Execution completed",
  })[result.headline] ?? "Execution needs review";
}

const BASELINE_CREATED = "Files without prior checksums received new baselines, not verification. Any existing baselines matched.";

// What a canceled check had found of its files by then, which its headline does not
// say. A mismatch has its own headline; an incomplete check cannot tell a file it
// could not read from the one the cancel stopped at, so it says nothing.
const CANCELED_FINDINGS = Object.freeze({
  modified: "A checked file had been modified.", missing: "A checked file was missing.",
});

// What an ended run says, for every surface: one statement per run, whatever
// session or view now shows it. result: the run's terminal result (null when
// unknown); kind: its session kind; state: its terminal lifecycle state. Null
// for a run that has not ended, or an execution without its result.
// title and state (the tone) follow the headline, which the classifier owns
// (event_v5); warnings follow the recording and audit axes whatever the
// headline, and the tone is never completed or canceled while there are any. A
// cancel is no finding of its own: the run keeps what it had found by then
// (CANCELED_FINDINGS). detail is the headline's sentence, that finding, then the
// full warnings. advice: lines a page keeps beside its other messages (a Verify
// that created baselines, a canceled check's finding, the result's error). line:
// the rail's short form, without repeating the headline above it.
// For a page whose current session is a
// later one, last names this run and when it ended (endedAt, when known), so
// what it found reads as that run's, not the file's current condition;
// lastOutcome adds its outcome, and earlier attributes its warnings to it.
// kind is "baseline_created" only for a created baseline with both axes ok.
// restart: the action the task's page offers to start it again, or null.
// actions: false for a surface that offers no action on the run (History), so
// no sentence points to one; such a statement also carries notes, its
// sentences for a list: the headline's, the full warnings and the advice, each
// once (an error or created baselines can be both the sentence and advice),
// leaving out a sentence that only restates the title.
export function endedRunStatement(result, kind, state, endedAt = null, { actions = true, restart = null } = {}) {
  const subject = sessionSubject(kind);
  if (subject === null || kind === "sync-plan") return null;
  const value = result !== null && typeof result === "object" ? result : null;
  if (kind === "sync-execution" ? value === null : !isTerminalState(state)) return null;
  const warnings = resultWarnings(value);
  const [title, headlineState, sentence, code = null, outcome = title, restates = false] =
    endedRunHeadline(value, kind, state, subject, warnings, actions, restart);
  const found = headlineState === "canceled" ? CANCELED_FINDINGS[value?.integrity] ?? null : null;
  const tone = ["completed", "canceled"].includes(headlineState) && (warnings.full.length > 0 || found !== null)
    ? "degraded" : headlineState;
  const advice = [kind === "verify" && value?.integrity === "baselined" ? BASELINE_CREATED : null, found,
    kind === "sync-execution" ? null : value?.error].filter(Boolean);
  const last = lastRunLabel(kind, endedAt);
  return Object.freeze({
    title, state: tone, kind: code, warnings, advice: Object.freeze(advice),
    detail: [sentence, found, ...warnings.full].filter(Boolean).join(" "),
    line: warningLine(warnings),
    last,
    lastOutcome: `${last}: ${outcome}`,
    earlier: warnings.short.length === 0 ? null
      : `${last}: ${warnings.short.join(", ")}. This does not affect your files.`,
    ...(actions ? {} : { notes: Object.freeze([...new Set([restates ? null : sentence, ...warnings.full, ...advice]
      .filter(Boolean))]) }),
  });
}

function warningLine(warnings) {
  return warnings.short.length === 2 ? "Item & History recording degraded."
    : warnings.short.length === 1 ? `${warnings.short[0]}.` : null;
}

// The one name for an ended run that a later session follows: what it found
// is that run's dated observation, not the file's current condition.
export function lastRunLabel(kind, endedAt = null) {
  const subject = sessionSubject(kind);
  if (subject === null) return null;
  const ended = formatLocalDateTime(endedAt);
  return `Last ${subject.toLowerCase()}${ended === null ? "" : ` (ended ${ended})`}`;
}

// [title, tone, sentence, code, outcome, restates] from the headline alone;
// outcome is the title without its subject, for the last run's name (default:
// the title); restates is true when the sentence only says the title again,
// so a surface that shows both can leave it out. A "degraded" headline is a
// run that completed and only its axes degraded, so it reads completed.
function endedRunHeadline(result, kind, state, subject, warnings, actions, restart) {
  if (kind === "comparison") {
    if (result?.phases.some(p => p.phase === "coverage" && p.status === "incomplete")) {
      return ["Comparison incomplete", "degraded", "Some entries could not be read."];
    }
    const title = state === "completed" ? "Comparison completed" : "Comparison incomplete";
    return [title, state === "failed" || state === "refused" ? "error" : state, `${subject} ${state}.`,
      undefined, undefined, state === "completed"];
  }
  if (kind === "sync-execution") {
    const again = restart === null ? "" : ` ${restart} is available.`;
    if (canceledUnrun(result)) {
      return [executionHeadline(result), "canceled", `Execution canceled before it started.${again}`];
    }
    if (result.disposition === "unrun") {
      return [executionHeadline(result), "error",
        actions ? `Execution did not start.${again}`
          : result.error ?? "Execution did not start."];
    }
    const labels = {
      failed: "error", partial: "error", refused: "error", mismatch: "error",
      canceled: "canceled", "verification-incomplete": "degraded", degraded: "degraded",
      "all-noop": "completed", success: "completed",
    };
    const title = executionHeadline(result);
    const error = result.error ?? null;
    return [title, labels[result.headline] ?? "error", error ?? `${title}.`, undefined, undefined, error === null];
  }
  if (kind === "inventory") {
    const title = `${subject} ${state === "refused" ? "did not start" : state}`;
    return [title, ({completed: "completed", canceled: "canceled"})[state] ?? "error", `${title}.`,
      undefined, undefined, true];
  }
  const run = (outcome, tone, sentence, restates) =>
    [`${subject} ${outcome}`, tone, sentence, null, outcome, restates];
  // The title's own sentence, unless the run's error says more.
  const own = (outcome, tone) => {
    const error = result?.error ?? null;
    return run(outcome, tone, error ?? `${subject} ${outcome}.`, error === null);
  };
  if (canceledUnrun(result)) {
    return run("canceled", "canceled", `${subject} canceled before it started.`, false);
  }
  if (result?.disposition === "unrun" || state === "refused") {
    return run("did not start", "error", `${subject} did not start.`, true);
  }
  // Before the cancel: a canceled run keeps what it had found.
  if (state === "failed" || ["failed", "partial", "mismatch"].includes(result?.headline)) {
    return state === "canceled"
      ? run("needs review", "error", `${subject} needs review. It was canceled before it finished.`, false)
      : own("needs review", "error");
  }
  if (state === "canceled" || result?.headline === "canceled") {
    return run("canceled", "canceled", `${subject} canceled.`, true);
  }
  if (kind === "verify" && result?.headline === "verification-incomplete" && result.integrity === "baselined") {
    return ["Baseline created", "completed", BASELINE_CREATED,
      warnings.full.length === 0 ? "baseline_created" : null, undefined, false];
  }
  if (result?.headline === "verification-incomplete") {
    return own("incomplete", "degraded");
  }
  if (result?.headline === "degraded") {
    return run("completed", "completed", result?.error ?? (warnings.full.length === 0 ? `${subject} completed.` : ""),
      (result?.error ?? null) === null);
  }
  return run("completed", "completed", `${subject} completed.`, true);
}

export function planReviewRefusal(task) {
  const fact = record.currentSnapshot(task)?.terminal_result?.review_refusal;
  return record.sessionKind(task) === "sync-plan" && fact?.tree_kind === "plan" ? fact : null;
}

// How a plan session that saved no plan ended, so there is none to read; else null.
export const planningEnded = (task) => record.sessionKind(task) === "sync-plan" && !record.executionExists(task)
  && ["canceled", "failed", "refused"].includes(record.sessionState(task)) ? record.sessionState(task) : null;

// Whether the task's last attempt did not do what was asked, so Retry starts it
// again. An Inventory task: a scan that ended without one, while none is
// recorded; later scans and checks run again in the task and replace nothing. A
// Sync task: its execution, else its planning, whatever Verify followed. An
// execution that was canceled, refused or never ran, failed or did only part
// counts, a canceled one also when its headline is the mismatch it had found; one
// that finished and found a mismatch, or whose recording degraded, does not.
// Without its result, its state says, when that is known.
function lastAttemptUnsuccessful(task) {
  if (record.restoreState(task) === "check") return ["canceled", "failed", "refused"].includes(record.sessionState(task));
  if (record.taskKind(task) === "inventory") {
    return record.sessionKind(task) === "inventory" && ["canceled", "failed", "refused"].includes(record.sessionState(task))
      && record.inventoryReview(task) == null && !record.inventoryLoading(task) && !record.inventoryError(task);
  }
  if (!record.executionExists(task)) return planningEnded(task) !== null;
  const { sessionState, execution: { result } } = selectTaskExecution(task);
  if (result === null) return isTerminalState(sessionState) && sessionState !== "completed";
  return result.disposition === "unrun" || result.canceled === true || ["failed", "partial", "refused"].includes(result.headline);
}

// The ways its page offers to start the task again, for its buttons and for
// every text that names one. The host replaces only a task whose session it has
// released. replaced: a listed task already replaced this one, so only Plan
// again, which starts another task, is left.
export function restartOffers(task, replaced = false) {
  // The interrupted-load page offers only Open anyway and Close. A late
  // Setup read after Stop cannot turn it into a fresh-start page.
  if (record.restoreState(task) === "opening") {
    return Object.freeze({ editSetup: false, retry: false, planAgain: false });
  }
  const editSetup = !replaced && record.setupEditable(task);
  return Object.freeze({
    editSetup, retry: editSetup && record.sessionReleased(task) === true && lastAttemptUnsuccessful(task),
    planAgain: record.form(task)?.canPlanAgain === true,
  });
}

export function restoredGuidance(task, replaced, compact = false) {
  const state = record.restoreState(task);
  if (state === "opening") {
    if (record.canOpenSavedTask(task) && record.needsOpenBeforeStop(task)) {
      return compact ? cardWording(cause("close_open_pause"))
        : "This paused run did not finish opening. Stop all skips it. Select Open anyway before resuming or stopping it.";
    }
    if (record.canOpenSavedTask(task)) return compact ? "Select Open anyway or Close."
      : "This task did not finish opening. Open anyway to try again, or close the task.";
    if (record.sessionState(task) === "canceled") return "Canceled before starting.";
    const lifecycle = record.controlState(task);
    if (lifecycle === "canceling" || TERMINAL_STATES.has(lifecycle)) {
      if (compact) return endingLine(lifecycle);
      return lifecycleGuidance(lifecycle, sessionSubject(record.sessionKind(task)), {});
    }
    return "Checking task status…";
  }
  if (state === "unknown") return compact ? "Check History before closing."
    : "The previous run's outcome is unknown. Starting again is unavailable. Check History before closing this task.";
  if (state === "close-only") return compact ? "Replaced. Select Close." : "This task was replaced. Select Close to finish removing it.";
  if (state === "interrupted" && !replaced) {
    if (compact) return record.taskKind(task) === "inventory" ? "Retry scans the whole folder." : "Retry creates a new plan.";
    return record.taskKind(task) === "inventory"
      ? "The scan or check was interrupted. Its outcome is unknown. Retry scans the entire saved folder."
      : "Work was interrupted. The outcome is unknown. Retry starts a fresh plan for review.";
  }
  if (replaced) return compact ? "Replaced. History may have gaps." : "This task was replaced but kept because History may be incomplete.";
  if (record.taskKind(task) === "comparison") {
    const choice = record.form(task)?.browse.record;
    if (compact) return choice == null ? "Select Compare to rescan." : `Compare again · Recording ${choice ? "on" : "off"}`;
    const status = choice == null ? "" : choice ? "Recording is on. " : "Recording is off. ";
    return status + "Select Compare to scan both folders again.";
  }
  if (record.taskKind(task) === "storage") return compact ? "Select Scan to rescan." : "Select Scan to check storage again.";
  if (compact) return record.taskKind(task) === "inventory" ? "Full scan checks the whole folder." : "Plan again for a fresh review.";
  return record.taskKind(task) === "inventory"
    ? "Full scan checks the entire saved folder."
    : "Plan again starts a fresh review with the default selections.";
}

// How to go on from an attempt that left nothing to review, while it is offered.
export function restartAdvice(task, offers) {
  if (!offers.retry) return "";
  return record.taskKind(task) === "inventory" ? "Select Retry to scan this folder again, or Edit setup to change it first."
    : "Select Retry to plan these folders again, or Edit setup to change them first.";
}

// What the task says of being started again: the attempt under way, until the
// host's own notice about its reply says more, else why the last one was refused.
export function startAgainNotice(task) {
  const attempt = record.replacement(task);
  if (attempt === null) return record.startMessage(task);
  if (attempt.confirming) return cause("replace_confirm");
  if (attempt.scan) return attempt.recovery?.message ?? cause(attempt.waiting ? "compare_waiting"
    : attempt.scan.kind === "storage" ? "storage_starting" : "compare_starting");
  return attempt.recovery?.message ?? cause(!attempt.dispatched ? "batch_checking"
    : record.taskKind(task) === "inventory" ? "inventory_scan_starting" : "creating_plan");
}

// Why the task this one replaced is still listed, or null. kept is the last
// list's word, and ends with that task.
export function keptNotice(task, tasks) {
  const previous = record.predecessor(task);
  if (previous === null || previous.kept === null || !tasks.has(previous.task_id)) return null;
  return cause(previous.kept === "audit-degraded" ? "replace_kept_audit" : "replace_kept_close");
}

// A fixed unknown Close or a retired task takes precedence over review directions.
export function unclosedNotice(task, successor, blockReason) {
  const recovery = record.closeRecovery(task);
  if (recovery?.state === "fixed-unknown") return recovery.message;
  if (!record.closeRetired(task)) return null;
  if (blockReason !== null) return blockReason;
  const retry = record.closeFailed(task);
  if (retry && record.predecessor(successor)?.kept !== "close-failed") return cause("close_refused");
  return cause("replace_unclosed", { action: retry ? "Retry close" : "Close" });
}

// A cause as the task's page or card words it: one that directs to a control
// names what is offered. sync: the text shows on the Sync page.
export function taskWording(task, value, replaced = false, sync = true) {
  const offers = restartOffers(task, replaced);
  return wording(value, value?.code === "execution_refused" && offers.retry ? "retry"
    : value?.code !== "ledger_restored" ? null
      : !offers.editSetup ? "review" : record.taskKind(task) === "sync-plan" && !sync ? "edit-setup-sync" : "edit-setup");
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

// The ended integrity run the task's inventory review keeps (its released
// window context): that run's own dated account, read here only for what the
// run said, never as current evidence about its files.
function keptIntegrityRun(task) {
  const value = record.inventoryReview(task)?.window?.integrity ?? null;
  return value?.complete === true && value.result != null ? value : null;
}

export function terminalStatusLine(execution, sessionState = null) {
  const result = execution.result;
  if (result === null && !isTerminalState(sessionState)) return null;
  const outcome = result === null
    ? ({ completed: "Execution completed", failed: "Execution failed",
      refused: "Execution did not start", canceled: "Execution canceled" })[sessionState]
    : result.headline === "failed" ? "Execution failed"
    : result.headline === "partial" || result.headline === "mismatch" ? "Execution needs review"
      : result.headline === "canceled" ? "Execution canceled"
        : result.headline === "refused" || result.disposition === "unrun" ? "Execution did not start"
          : result.recording === "degraded" ? "Recording degraded"
            : result.headline === "success" || result.headline === "all-noop" ? "Execution OK"
              : "Execution needs review";
  return [outcome, completionText(execution.started_at, execution.ended_at,
    endedOutcome(result, sessionState))].filter(Boolean).join(" · ");
}

// How an ended session ended: its result says, or its state while no result is
// known. A view of one phase gets null when that phase ended another way.
export function endedOutcome(result, sessionState, phase = null) {
  const outcome = result?.canceled ? "canceled" : result?.filesystem ?? sessionState;
  return phase === null || phase.status === outcome ? outcome : null;
}

// An ended session's time line, "Completed yyyy-MM-DD HH:mm · 1m 5s elapsed",
// from its record's start and end; null without an end, and no elapsed time
// without a valid start. The first word is its outcome (endedOutcome), or Ended.
export function completionText(startedAt, endedAt, outcome) {
  const ended = Date.parse(endedAt);
  const completionTime = formatLocalDateTime(ended);
  if (completionTime === null) return null;
  const started = Date.parse(startedAt);
  const elapsed = Number.isFinite(started) && Number.isFinite(ended) && ended >= started
    ? Math.floor((ended - started) / 1000) : null;
  const duration = elapsed === null ? null
    : [elapsed >= 3600 ? `${Math.floor(elapsed / 3600)}h` : null,
      elapsed >= 60 ? `${Math.floor(elapsed % 3600 / 60)}m` : null,
      `${elapsed % 60}s`].filter(Boolean).join(" ") + " elapsed";
  const word = ({ completed: "Completed", failed: "Failed", canceled: "Canceled" })[outcome] ?? "Ended";
  return [`${word} ${completionTime}`, duration].filter(Boolean).join(" · ");
}

// A sync execution's linked verification as a title: its verify phase's
// outcome read with the run's integrity. Plan's linked Verify view and the
// Integrity pane both read it; null when the run had no verify phase.
export function linkedVerifyOutcome(result) {
  const verifyPhase = result?.phases?.find(phase => phase.phase === "verify");
  if (verifyPhase == null) return null;
  const outcome = verifyPhase.status === "completed"
    ? result.integrity === "mismatch" ? "mismatch"
      : ["verified", "baselined"].includes(result.integrity) ? "completed" : "incomplete"
    : verifyPhase.status ?? "incomplete";
  const title = ({completed: "Verification completed", failed: "Verification failed",
    canceled: "Verification canceled", incomplete: "Verification incomplete", mismatch: "Verification mismatch"})[outcome]
    ?? "Verification needs review";
  return {outcome, title, phase: verifyPhase};
}

// Selecting a task retries its Plan only if it opens on the Plan page.
// Linked verification is on that same page.
export function taskErrorText(task, unselected = false, compact = false) {
  const error = record.error(task);
  const context = error?.code !== "plan_unavailable" ? null : !record.executionPaneVisible(task)
    ? "rail-sync" : unselected ? "rail-unread" : null;
  return compact ? cardWording(error, context) : wording(error, context);
}

function endingLine(state) {
  return state === "canceling" || state === "pausing" ? "At the next safe checkpoint." : "Waiting for the final record.";
}

// unselected: the rail shows this task while another task or Settings is current.
// view: the task's render view from app.js (bulkResumeAvailable, batchPaused).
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
  const attempt = ["sync-plan", "inventory", "comparison", "storage"].includes(form?.attempt?.kind) ? form.attempt : null;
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
  const scanKind = record.sessionKind(task) ?? attempt?.kind;
  const storage = (scanKind ?? record.taskKind(task)) === "storage";
  const browseScan = record.isBrowseScan(scanKind);
  const planning = !browseScan && !TERMINAL_STATES.has(executionState) && record.error(task) == null && record.taskKind(task) !== "inventory" && !record.executionExists(task) && (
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
  // Pending covers both local scheduling and a volume held in another process.
  const waiting = control.state === "pending" && executionState === "active"
    && record.error(task) == null && record.releaseRecovery(task)?.message == null;
  const externalWait = waiting && snapshot?.external_wait === true;
  const progress = snapshot !== null ? snapshotProgress(snapshot) : held || waiting ? { value: 0, determinate: false, indeterminate: false, phase: null }
    : checkingFolders || scanning || planning || (browseScan && !TERMINAL_STATES.has(executionState))
    ? { value: 0, determinate: false, indeterminate: true, phase: "plan" }
    : (summary !== null || record.error(task) != null) && !record.executionExists(task)
      ? { value: 0, determinate: false, indeterminate: false, phase: null }
      : { value: 0, determinate: false, indeterminate: executionState === "active", phase: null };
  if (record.drainUnavailable(task) || finalizing || held || waiting || control.state === "paused"
      || record.error(task) != null) progress.indeterminate = false;
  progress.lifecycle = progressLifecycle(control.state, executionState);
  const changing = executionState === "active" && ["pausing", "paused", "canceling"].includes(control.state);
  const activeTerminalResult = currentExecution ? execution?.result ?? null : null;
  const offers = restartOffers(task, view?.replaced === true);
  const terminal = currentExecution ? endedRunStatement(activeTerminalResult, "sync-execution", executionState, null,
    { restart: offers.retry ? "Retry" : offers.planAgain ? "Plan again" : null }) : null;
  // An ended integrity run says what its kept result says; the snapshot serves
  // the run until its release. A scan has only its snapshot.
  const kept = keptIntegrityRun(task);
  const currentKept = kept !== null && kept.session_id === record.sessionId(task) ? kept : null;
  const ordinaryTerminal = currentOrdinary !== null || record.sessionKind(task) === "inventory"
    ? endedRunStatement(currentKept?.result ?? snapshot?.terminal_result ?? null, record.sessionKind(task), executionState)
    : null;
  // An ended integrity run that a later session now follows (a scan or a Sync
  // session; a new integrity start retires it): its warnings, attributed to it.
  const earlierRun = kept !== null && currentKept === null && currentOrdinary === null
    ? endedRunStatement(kept.result, kept.mode, kept.outcome, kept.ended_at ?? null) : null;
  const releaseMessage = wording(record.releaseRecovery(task)?.message);
  let title = "New task";
  let state = "new";
  const browse = form?.mode === "browse" ? form.browse : null;
  const labels = record.folderLabels(task);
  const restored = record.restoreState(task);
  // A code naming a digest that a reader treats specially; null for the rest.
  let kind = null;
  // The recording and audit warnings of the ended run whose statement words
  // the digest (endedRunStatement), and its advice and rail line.
  let warnings = NO_WARNINGS;
  let advice = NO_ADVICE;
  let line = null;
  let earlier = earlierRun?.earlier ?? null;
  // The live audit warning of the execution or integrity run the digest
  // words, until its terminal state (liveWarnings).
  let live = liveWarnings(selectedExecution !== null ? selectedExecution.snapshot
    : currentOrdinary !== null ? snapshot : null);
  if (releaseMessage !== null || record.error(task) != null) {
    [title, state] = ["Error", "error"];
  }
  else if (refusal !== null) [title, state] = ["Plan limit exceeded", "error"];
  else if (restored === "unknown") [title, state] = ["Outcome unknown", "attention"];
  else if (record.canOpenSavedTask(task)) [title, state] = ["Could not open task", "attention"];
  else if (restored === "opening" && snapshot === null && executionState === "active") [title, state] = ["Checking task status", "waiting"];
  else if (restored === "interrupted") [title, state] = ["Interrupted · outcome unknown", "attention"];
  else if (restored === "close-only") [title, state] = ["Close needed", "attention"];
  else if (restored === "ready") title = storage ? "Saved storage setup"
    : record.taskKind(task) === "comparison" ? "Saved comparison"
    : record.taskKind(task) === "inventory" ? "Saved inventory" : "Saved Sync setup";
  else if (checkingFolders) [title, state] = ["Checking folders", "planning"];
  // A start whose reply is lost for good is unknown only until its session is known.
  else if (attempt !== null && !attempt.running && record.sessionId(task) == null) [title, state] = ["Outcome unknown", "error"];
  else if (finalizing) [title, state] = [lifecycleTitle(lifecycle, sessionSubject(record.sessionKind(task)) ?? "Task"), "waiting"];
  else if (held) [title, state] = ["Paused, not started", "paused"];
  else if (waiting) [title, state] = [externalWait ? "Waiting for volume" : "Waiting to start", "waiting"];
  else if (changing) [title, state] = [lifecycleTitle(control.state, sessionSubject(record.sessionKind(task)) ?? "Task"),
    control.state === "paused" ? "paused" : currentOrdinary !== null ? "verifying" : currentExecution ? "executing" : "planning"];
  else if (browseScan && !isTerminalState(executionState)) [title, state] = [storage ? "Scanning storage" : "Comparing folders", "planning"];
  else if (browseScan) {
    warnings = resultWarnings(snapshot?.terminal_result);
    const subject = storage ? "Storage" : "Comparison";
    title = subject + (executionState === "completed" && !record.scanUnread(task) ? " ready"
      : executionState === "canceled" && (storage || !form?.setup.record) ? " canceled" : " incomplete");
    state = ["failed", "refused"].includes(executionState) ? "error"
      : record.scanUnread(task) || warnings.full.length ? "degraded" : executionState;
  }
  else if (scanning) [title, state] = ["Scanning", "planning"];
  else if (planning) [title, state] = ["Planning", "planning"];
  else if (summary !== null && !record.executionExists(task) && record.sessionKind(task) !== "inventory") [title, state] = ["Plan ready", "plan"];
  else if (unreadPlan) [title, state] = ["Plan ready", "plan"];
  else if (planningEnded(task) !== null) {
    [title, state] = ({ canceled: ["Planning canceled", "canceled"],
      failed: ["Planning failed", "error"], refused: ["Planning did not start", "error"] })[planningEnded(task)];
    // As any canceled run (endedRunStatement), it keeps its warnings.
    if (state === "canceled") warnings = resultWarnings(snapshot?.terminal_result);
    if (warnings.full.length > 0) [state, line] = ["degraded", warningLine(warnings)];
  }
  else if (terminal !== null) ({ title, state, kind, warnings, advice, line } = terminal);
  else if (ordinaryTerminal !== null) ({ title, state, kind, warnings, advice, line } = ordinaryTerminal);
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
  else if (refusal !== null) {
    detail = planLimitDetail(refusal);
    line = refusal.axis === "logical-bytes" ? "Estimated size exceeds limit."
      : refusal.population === "informational" ? "Notices exceed limit." : "Plan too large.";
  }
  else if (restored !== null && restored !== "check") {
    detail = restoredGuidance(task, view?.replaced);
    line = restoredGuidance(task, view?.replaced, true);
  }
  else if (attempt?.recovery?.message) {
    detail = wording(attempt.recovery.message);
    line = cardWording(attempt.recovery.message);
  }
  else if (checkingFolders) [detail, line] = ["Checking the selected folders before starting.", "Checking folder access…"];
  else if (finalizing) [detail, line] = [lifecycleGuidance(lifecycle, sessionSubject(record.sessionKind(task)) ?? "Task", {}), endingLine(lifecycle)];
  else if (held) [detail, line] = view?.bulkResumeAvailable === true
    ? ["Paused before it started. Use Resume all to start it.", "Use Resume all to start."]
    : ["Paused before it started.", null];
  else if (externalWait) [detail, line] = ["Another NamiSync process is using this volume. Work starts automatically when it’s free.",
    "Another NamiSync is using it."];
  else if (waiting) [detail, line] = ["Queued behind other work; it starts automatically.", "Starts automatically."];
  else if (changing) {
    detail = lifecycleGuidance(control.state, sessionSubject(record.sessionKind(task)) ?? "Task", { bulkResume: view?.bulkResumeAvailable === true });
    line = control.state === "paused" ? view?.bulkResumeAvailable === true ? "Use Resume all to continue." : null
      : endingLine(control.state);
  }
  else if (browseScan && record.scanUnread(task)) detail = "Some entries could not be read.";
  else if (browseScan) {
    const message = snapshot?.terminal_result?.error ?? (executionState === "canceled"
      ? "Canceled. Rescan or go back to Browse." : storage
      ? executionState === "completed" ? "Review the storage totals." : isTerminalState(executionState)
        ? "Couldn’t scan this location. Choose an available local folder or drive." : "Scanning storage."
      : executionState === "completed"
      ? "Review the metadata differences." : snapshot?.phase === "compare-b" ? "Scanning folder B." : "Scanning folders.");
    detail = !storage && form?.setup.record && ["canceled", "failed", "refused"].includes(executionState)
      ? `Comparison incomplete. ${message}` : message;
    if (executionState === "canceled") line = !storage && form?.setup.record
      ? "Canceled. Rescan or use Browse." : "Rescan or return to Browse.";
    else if (storage && !snapshot?.terminal_result?.error && ["failed", "refused"].includes(executionState)) {
      line = "Choose a local folder or drive.";
    }
  }
  else if (scanning) detail = "Inventory scan in progress.";
  else if (planning) detail = "Planning in progress.";
  else if (summary !== null && !record.executionExists(task)) detail = "Review the plan before execution.";
  else if (unreadPlan) detail = unselected && record.reviewLoading(task) !== true
    ? "Select the task to review the plan." : "Loading the plan…";
  else if (planningEnded(task) !== null) detail = [snapshot?.terminal_result?.error, "No plan was created.", ...warnings.full]
    .filter(Boolean).join(" ");
  else if (terminal !== null) detail = terminal.detail;
  else if (ordinaryTerminal !== null) {
    detail = ordinaryTerminal.detail;
    if (executionState === "canceled") {
      const result = currentKept?.result ?? snapshot?.terminal_result;
      const finding = CANCELED_FINDINGS[result?.integrity];
      const canceled = canceledUnrun(result) ? "Canceled before starting."
        : ordinaryTerminal.state === "error" ? "Canceled before finishing." : finding;
      if (canceled) line = [canceled, line].filter(Boolean).join(" ");
    }
  }
  else if (isTerminalState(executionState)) detail = `${title}.`;
  else if (summary === null && record.executionExists(task) && currentExecution) detail = progressDetail("Execution in progress.");
  else if (executionState === "active" && ["inventory", "baseline", "verify", "rebaseline"].includes(record.sessionKind(task))) detail = progressDetail("Inventory activity in progress.");
  else if (summary === null && executionState === "active") detail = record.taskKind(task) === "inventory"
    ? "Inventory in progress." : "Planning in progress.";
  else if (browse) detail = "Browse folders and storage.";
  else if (summary === null) detail = "Choose a source and target.";
  else if (record.executionExists(task) && currentExecution) detail = progressDetail("Execution in progress.");
  else detail = "Choose a source and target.";
  // The batch on this task's own Setup, or one its pairs wait for.
  if (state === "new" && view?.batchPaused != null) {
    detail = wording(view.batchPaused);
    line = cardWording(view.batchPaused);
  }
  if (record.drainUnavailable(task)) {
    const recovery = taskRecoveryActions(task);
    title = recovery.closeUnavailable ? "Outcome unavailable" : "Updates unavailable";
    kind = null;
    warnings = NO_WARNINGS;
    advice = NO_ADVICE;
    line = null;
    earlier = null;
    live = NO_WARNINGS;
    state = recovery.closeUnavailable ? "unavailable" : "error";
    detail = recovery.message;
  }
  if (snapshot?.progress_inconsistent === true) {
    line = [line ?? (snapshot.terminal_result?.error ? null : detail), "Inconsistent progress."].filter(Boolean).join(" ");
    detail = `${detail} Some progress updates were inconsistent.`;
  }
  return Object.freeze({
    title, state, kind, warnings, advice, line, earlier, liveWarnings: live, detail,
    browse: Boolean(browse) || record.taskKind(task) === "comparison",
    singleFolder: storage || record.taskKind(task) === "inventory" || form?.mode === "inventory",
    sourcePath: pathValue(storage ? form?.setup.root?.display ?? browse?.storage ?? labels?.[0]
      : form?.setup?.task_kind === "comparison" ? form.setup.source.display
        : browse?.a ?? summary?.source_path ?? form?.source?.text ?? labels?.[0]),
    targetPath: pathValue(form?.setup?.task_kind === "comparison" ? form.setup.target.display
      : browse?.b ?? summary?.target_path ?? form?.target?.text ?? labels?.[1]),
    progress,
  });
}

// What the card says of a task whose scans left something unread. It holds for all
// that the host counts: what a scan could not list or open, what vanished under it, and
// names the inventory cannot hold or tell apart.
const SCAN_UNREAD = Object.freeze({ title: "Inventory scan incomplete", state: "degraded", warnings: NO_WARNINGS,
  line: "Some items couldn’t be scanned.", detail: "Part of this location could not be scanned." });
const scannedUnread = (task) => record.scanUnread(task) && record.sessionKind(task) === "inventory"
  && record.sessionState(task) === "completed";

// A completed scan's digest with that finding, which its result cannot show.
function scanDigest(task, digest) {
  if (!scannedUnread(task) || !["completed", "degraded"].includes(digest.state)) return digest;
  return { ...digest, title: SCAN_UNREAD.title, state: SCAN_UNREAD.state,
    line: [SCAN_UNREAD.line, digest.line].filter(Boolean).join(" "),
    detail: [SCAN_UNREAD.detail, ...digest.warnings.full].join(" ") };
}

// A completed check whose files are answered, with only its lost History audit left.
const historyLost = (result) => ({ ...result, headline: "degraded", integrity: "verified", recording: "ok" });

// What an earlier run of the task found that no later one has answered, for the
// card alone: the task's pages word their own session. Null while the current
// session has not ended, or has a finding of its own at least as bad: over a yellow
// one only a red one stands, and the line then ends in the yellow one's own words.
// A failed, partial or refused execution, or one left incomplete or with a degraded
// recording or audit, stands for good, as only a new run answers it. A mismatch stands
// until the host says that a Verify cleared it (mismatchCleared). The record holds
// the checks that still stand (endedChecks) and the task's unread scan (scanUnread).
function heldFinding(task, digest) {
  if (!["completed", "canceled", "degraded"].includes(digest.state)) return null;
  const found = record.endedChecks(task).map(({ result, kind, state, answered }) =>
    endedRunStatement(answered && state === "completed" ? historyLost(result) : result, kind, state));
  const { sessionState, execution } = selectTaskExecution(task);
  const run = endedRunStatement(execution.result, "sync-execution", sessionState);
  if (run !== null && !record.mismatchCleared(task)) found.unshift(run);
  if (record.scanUnread(task)) found.push(SCAN_UNREAD);
  const held = found.find((run) => run.state === "error")
    ?? (digest.state === "degraded" ? undefined : found.find((run) => run.state === "degraded"));
  if (held === undefined) return null;
  const { headline, integrity } = record.currentSnapshot(task)?.terminal_result ?? {};
  const canceled = record.sessionState(task) === "canceled";
  const later = `A later ${sessionSubject(record.sessionKind(task)).toLowerCase()} ${canceled ? "was canceled"
    : headline === "verification-incomplete" && integrity !== "baselined" ? "was incomplete" : "completed"}`;
  const own = [canceled ? CANCELED_FINDINGS[integrity] : null, scannedUnread(task) ? SCAN_UNREAD.detail : null].filter(Boolean);
  const short = held.warnings.short.length === 0 ? "" : `${held.warnings.short.join(" · ")}. `;
  return { title: held.title, state: held.state, kind: null,
    line: [`${short}${[later, ...digest.warnings.short].join(" · ")}.`, ...own].join(" "),
    detail: [held.detail, `${later}.`, ...own, ...digest.warnings.full].join(" ") };
}

// The digest as the rail's card shows it.
export function railDigest(task, unselected = false, view = null) {
  const digest = scanDigest(task, taskStatusDigest(task, unselected, view));
  return Object.freeze({ ...digest, ...heldFinding(task, digest) });
}

// The colour of a task's card title (app.css data-headline-status): the
// digest's state, unless a failed read, a missing result or an unknown Close
// says otherwise. taskGroup reads it too, so a card and its group agree.
export function cardTone(task, digest) {
  if (taskRecoveryActions(task).closeUnavailable) return "unavailable";
  if (record.drainUnavailable(task)) return digest.state;
  if (record.taskKind(task) === "inventory" || record.workPane(task) === "verify") {
    return record.inventoryError(task) ? "attention" : digest.state;
  }
  if (record.planReview(task) == null) return record.error(task) ? "attention" : digest.state;
  if (record.executionExists(task) && record.sessionKind(task) === "sync-execution") {
    const { sessionState, execution } = selectTaskExecution(task);
    if (isTerminalState(sessionState) && execution.result === null) return "error";
  }
  return digest.state;
}

// The rail filter's groups, in menu order. Every task is in exactly one.
export const TASK_GROUPS = Object.freeze([
  ["attention", "Needs attention"], ["ready", "Ready for review"], ["active", "Active"],
  ["finished", "Finished"], ["not-started", "Not started"],
].map(Object.freeze));
// Finished is a green card, or the gray one of a run the user canceled with nothing
// found by then: only a cancel ends a session canceled, and any other stop ends it
// failed or refused.
const TONE_GROUPS = Object.freeze({
  new: "not-started", plan: "ready", completed: "finished", canceled: "finished",
  planning: "active", waiting: "active", paused: "active", executing: "active", verifying: "active",
  attention: "attention", degraded: "attention", error: "attention", unavailable: "attention",
});

// An Acknowledge or Restore whose outcome nobody can confirm. Close stays open
// then, so closeBlockReason does not say it.
function visibilityUnknown(task) {
  const action = record.inventoryAction(task);
  return ["acknowledge", "restore"].includes(action?.kind) && action.recovery?.state === "fixed-unknown";
}

// A task's group, from its card's tone. What only the page knows can move a task
// into Needs attention: a failed Inventory read, a Close that failed or must be
// retried, and an outcome nobody can confirm. An unknown Plan selection change is
// none: it touches only the review. The start of a batch pair, which no card shows yet,
// makes its origin and its child Active while they are Not started.
// view: the task's render view from app.js.
export function taskGroup(task, view = null, digest = railDigest(task, true, view)) {
  if (record.inventoryError(task) != null || record.closeFailed(task) || view?.unclosedNotice != null
    || view?.closeBlockReason?.code === "outcome_unconfirmed" || view?.batchState === "unknown"
    || visibilityUnknown(task)) return "attention";
  const group = TONE_GROUPS[cardTone(task, digest)];
  return group === "not-started" && view?.batchState === "submitting" ? "active" : group;
}

// Whether a run was canceled part way through checking files. Its result cannot say
// whether it had met an error, so the host keeps its task (INTERFACES.md, Closing several tasks).
const stoppedChecking = (result) => result?.headline === "canceled" && result.integrity === "incomplete";

// A task's group, and why Close finished tasks does not propose the task, or null when it
// does: "open" for any other group than Finished and Not started, "queued" for unsent batch
// pairs, "busy" while anything of the task is under way, "canceled" for a check stopped part
// way, "unanswered" for a file still to check. The host decides on each task proposed.
export function closeFinishedRule(task, view = null, digest = undefined) {
  const group = taskGroup(task, view, digest);
  let withheld = null;
  if (record.restoreState(task) !== null || !["finished", "not-started"].includes(group)) withheld = "open";
  else if (view?.batchState === "queued") withheld = "queued";
  else if (view?.closeBlockReason != null || view?.batchState != null || startUnanswered(task)
    || (record.sessionId(task) != null && record.sessionReleased(task) !== true)) withheld = "busy";
  else if (stoppedChecking(record.currentSnapshot(task)?.terminal_result)
    || stoppedChecking(selectTaskExecution(task).execution.result)) withheld = "canceled";
  else if (record.checkUnanswered(task)) withheld = "unanswered";
  return Object.freeze({ group, withheld });
}
