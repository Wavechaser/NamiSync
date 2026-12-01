import { usableToggle, sessionSubject, lifecycleTitle, lifecycleGuidance, lifecycleAdvice } from "./task_status.js";
export { sessionSubject, lifecycleTitle, lifecycleGuidance, lifecycleAdvice };
import { createIcon } from "./icons.js";
import { renderFilesystemText, renderText } from "./render.js";

// The review status card shared by the Plan and Inventory reviews: title,
// control cluster, facts and status line beside the page's Details toggle,
// then progress. Pages supply the strings, facts, page actions and callbacks;
// this module owns the card's structure and control rules. task_status.js
// supplies the shared lifecycle wording.
//
// Control rules:
// - One Pause/Resume toggle. It offers Resume while the snapshot has
//   can_resume, otherwise Pause; it is usable only while can_pause or
//   can_resume holds, and Cancel only while can_stop holds. The dispatcher
//   still decides every request.
// - Cancel arms first (a second click within five seconds confirms) for
//   sessions of a kind that supports pause, because canceling discards a run
//   the user could have paused instead. The kind decides, not the momentary
//   can_pause, which is false while pending, pausing or paused even though
//   Cancel still discards resumable work. Other kinds stop on one click.
//   Expiry, a lifecycle/subject change, owner replacement, an unavailable or hidden
//   Cancel, submission and dispose disarm it.
// - Controls appear only for the session the page controls and never once its
//   lifecycle is terminal, even before the session record lands.
// - Check outcome and Reload view are separate outcome controls; a lost
//   request outcome and a lost view response can need both at once.

// The server's fixed per-kind pause support (task_port.py
// _TASK_RECORD_PAUSE_SUPPORT; bridge.js TASK_SESSION_PAUSE_SUPPORT validates it).
const PAUSABLE_KINDS = new Set(["sync-execution", "baseline", "verify", "rebaseline"]);
const TERMINAL_STATES = new Set(["completed", "failed", "canceled", "refused"]);
const CANCEL_CONFIRM_MS = 5000;
const CHECK_OUTCOME_LABEL = "Check outcome";
const RELOAD_LABEL = "Reload view";

export const VIEW_PENDING_MESSAGE = "Updating view…";
export const NO_MATCH_MESSAGE = "No items match this view.";
export function viewUnavailableMessage(reloadLabel) {
  return `View response unavailable. Select ${reloadLabel} to retry.`;
}

// Facts for an active session while its page's view loads: the lifecycle
// status line already states the activity, so only item counts and the
// digest's inconsistent-progress note add to it.
export function loadingFacts(task, progress) {
  const snapshot = task?.snapshot?.session_id === task?.sessionId ? task.snapshot : null;
  return [Number.isSafeInteger(progress?.done) && Number.isSafeInteger(progress?.total)
    ? `${progress.done} of ${progress.total} items.` : null,
  snapshot?.progress_inconsistent === true ? "Some progress updates were inconsistent." : null,
  ].filter(Boolean).join(" ") || null;
}

// app.js's message for a control request awaiting its reply.
export function controlRequest(actionName) {
  return `${actionName[0].toUpperCase()}${actionName.slice(1)} requested…`;
}

// Control notices come from the retained attempt, never a copied lifecycle string.
// An accepted request shows until the live lifecycle moves past it (superseded).
export function controlNotice(attempt, check = true) {
  if (attempt == null) return null;
  if (attempt.recovery?.message) {
    return attempt.recovery.canCheck === true && !check
      ? "The original request outcome is still unavailable." : attempt.recovery.message;
  }
  if (attempt.pending || (attempt.accepted && !attempt.superseded)) return controlRequest(attempt.actionName);
  return attempt.refusal ?? null;
}

export function recoveryNotice(recovery, enabled) {
  if (!recovery?.message) return null;
  return recovery.canCheck === true && !enabled
    ? "The original request outcome is still unavailable." : recovery.message;
}

function iconButton(action, control, icons) {
  const value = document.createElement("button");
  value.type = "button";
  value.dataset.action = action;
  value.dataset.control = control;
  for (const icon of icons) value.append(icon);
  return value;
}

function outcomeButton(action, control, label) {
  const value = document.createElement("button");
  value.type = "button";
  value.className = "nami-button nami-button--secondary";
  value.dataset.action = action;
  value.dataset.control = control;
  value.hidden = true;
  renderText(value, label);
  return value;
}

// actions: data-action names { pause, resume, cancel, check, reload }.
// leading: page actions before the controls; trailing: page actions after
// them, before the outcome controls. meta: page elements after the status line.
// filesystemStatus renders the status line as filesystem text.
// onControl(action) receives "pause", "resume" or "cancel";
// onOutcome(mode, control) receives "check" or "reload".
export function createReviewStatus({ actions, leading = [], trailing = [], meta = [], clusterClass = "",
  filesystemStatus = false, onControl, onOutcome }) {
  const element = document.createElement("div");
  element.className = "nami-card nami-plan-review__summary";
  const header = document.createElement("div");
  header.className = "nami-plan-review__actions";
  const title = document.createElement("p");
  title.className = "nami-plan-review__status-title";
  title.setAttribute("role", "status");
  title.tabIndex = -1;
  const cluster = document.createElement("div");
  cluster.className = `nami-plan-review__action-buttons${clusterClass === "" ? "" : ` ${clusterClass}`}`;
  const pauseIcon = createIcon(document, "pause", "sm");
  const playIcon = createIcon(document, "play-filled", "sm");
  const toggle = iconButton(actions.pause, "pause-resume", [pauseIcon, playIcon]);
  const stopIcon = createIcon(document, "stop", "sm");
  const filledStopIcon = createIcon(document, "stop-filled", "sm");
  const cancel = iconButton(actions.cancel, "cancel", [stopIcon, filledStopIcon]);
  const check = outcomeButton(actions.check, "check", CHECK_OUTCOME_LABEL);
  const reload = outcomeButton(actions.reload, "reload", RELOAD_LABEL);
  const controls = document.createElement("div");
  controls.className = "nami-plan-review__control-group";
  controls.append(toggle, cancel);
  const primary = document.createElement("div");
  primary.className = "nami-plan-review__control-group";
  primary.append(...trailing, check, reload);
  cluster.append(...leading, controls, primary);
  header.append(title, cluster);
  const statusMeta = document.createElement("div");
  statusMeta.className = "nami-plan-review__status-meta";
  const facts = document.createElement("p");
  facts.className = "nami-shell__guidance nami-plan-review__status-summary";
  const status = document.createElement("p");
  status.className = "nami-shell__guidance nami-plan-review__status";
  status.setAttribute("role", "status");
  status.ariaLive = "polite";
  statusMeta.append(facts, status, ...meta);
  const progress = document.createElement("div");
  progress.className = "nami-progress nami-plan-review__progress";
  progress.ariaHidden = "true";
  const progressBar = document.createElement("div");
  progressBar.className = "nami-progress__bar";
  progress.append(progressBar);
  element.append(header, statusMeta, progress);

  const rendered = new WeakMap();
  function paintText(node, value, filesystem = false) {
    const previous = rendered.get(node);
    if (previous?.value === value && previous.filesystem === filesystem) return;
    rendered.set(node, { value, filesystem });
    if (filesystem) renderFilesystemText(node, value);
    else renderText(node, value);
  }

  let owner;
  let state = null;
  let arms = false;
  let noun = null;
  let toggleAction = "pause";
  let deadline = null;
  let armedState = null;
  let timer = null;
  function paintCancel() {
    const armed = deadline !== null;
    cancel.className = `nami-button nami-button--${armed ? "primary" : "secondary"} nami-button--icon`;
    stopIcon.hidden = armed;
    filledStopIcon.hidden = !armed;
    cancel.ariaPressed = arms ? String(armed) : null;
    const label = noun === null ? "Cancel" : `Cancel ${noun}`;
    cancel.ariaLabel = armed ? "Confirm cancellation" : label;
    cancel.title = armed ? `Click Cancel again within 5 seconds to stop ${noun ?? "this activity"}.` : label;
  }
  function disarm() {
    if (timer !== null) clearTimeout(timer);
    timer = null;
    deadline = null;
    armedState = null;
    paintCancel();
  }
  function paintToggle(resume) {
    toggleAction = resume ? "resume" : "pause";
    toggle.dataset.action = resume ? actions.resume : actions.pause;
    const label = `${resume ? "Resume" : "Pause"}${noun === null ? "" : ` ${noun}`}`;
    toggle.ariaLabel = label;
    toggle.title = label;
    toggle.className = `nami-button nami-button--${resume ? "primary" : "secondary"} nami-button--icon`;
    toggle.ariaPressed = String(resume);
    pauseIcon.hidden = resume;
    playIcon.hidden = !resume;
  }
  paintToggle(false);
  paintCancel();
  controls.hidden = true;
  toggle.disabled = true;
  cancel.disabled = true;

  toggle.addEventListener("click", () => {
    if (!toggle.disabled && !controls.hidden) onControl(toggleAction);
  });
  cancel.addEventListener("click", () => {
    if (cancel.disabled || controls.hidden) return;
    if (!arms) {
      onControl("cancel");
      return;
    }
    if (deadline !== null && performance.now() < deadline) {
      disarm();
      onControl("cancel");
      return;
    }
    disarm();
    deadline = performance.now() + CANCEL_CONFIRM_MS;
    armedState = state;
    timer = setTimeout(disarm, CANCEL_CONFIRM_MS);
    paintCancel();
  });
  check.addEventListener("click", () => { if (!check.hidden && !check.disabled) onOutcome("check", check); });
  reload.addEventListener("click", () => { if (!reload.hidden && !reload.disabled) onOutcome("reload", reload); });

  // model: owner (a change disarms Cancel), sessionKind, subject, controls
  // (the page shows this session's controls), control (taskControls(task)),
  // pauseBlocked/cancelBlocked (the page's own reasons to refuse), check and
  // reload (null hides the outcome control, else { disabled }), title, facts
  // (null hides them), factsTitle, status, tone, and progress
  // ({ value, indeterminate, hidden, lifecycle }).
  function render(model) {
    const control = model.control;
    const shown = model.controls === true && !TERMINAL_STATES.has(control.state);
    const nextNoun = shown && typeof model.subject === "string" ? model.subject.toLowerCase() : null;
    if (model.owner !== owner || noun !== nextNoun) disarm();
    owner = model.owner;
    state = control.state;
    arms = PAUSABLE_KINDS.has(model.sessionKind);
    noun = nextNoun;
    controls.hidden = !shown;
    paintToggle(control.canResume);
    toggle.disabled = usableToggle(model) === null;
    cancel.disabled = !shown || model.cancelBlocked === true || !control.canStop;
    if (!arms || controls.hidden || cancel.disabled || (armedState !== null && armedState !== state)
        || (deadline !== null && performance.now() >= deadline)) disarm();
    else paintCancel();
    for (const [button, value] of [[check, model.check], [reload, model.reload]]) {
      button.hidden = value == null;
      button.disabled = value?.disabled === true;
    }
    paintText(title, model.title);
    const factsText = model.facts ?? "";
    paintText(facts, factsText);
    facts.hidden = factsText === "";
    facts.title = model.factsTitle ?? "";
    paintText(status, model.status, filesystemStatus);
    element.dataset.status = model.tone;
    const bar = model.progress;
    progress.hidden = bar.hidden === true;
    if (bar.lifecycle === undefined) delete progress.dataset.lifecycle;
    else progress.dataset.lifecycle = bar.lifecycle;
    progress.className = `nami-progress nami-plan-review__progress${bar.indeterminate ? " nami-progress--indeterminate" : ""}`;
    progressBar.style.setProperty("--nami-progress-value", `${bar.value}%`);
  }

  function dispose() {
    disarm();
    owner = undefined;
    state = null;
  }

  return Object.freeze({ element, title, status, render, dispose });
}
