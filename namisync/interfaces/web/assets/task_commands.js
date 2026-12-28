// Task list, starts, drain and custody. The bridge owns delivery and Check.
import {
  closeTask, closeTasks, controlAllTasks, createTask, listTasks, OutcomeUnavailableError, startTaskDrain,
  TaskCloseUncertainError, TaskCreateUncertainError, TerminalPresentationError, TerminalSessionReleaseError,
} from "./bridge.js";
import {
  controlState as taskControlState, createTaskRecord, observeSession, observeExecution, observeDrain,
  sessionState as taskSessionState, closeHoldsReview, closePending, closeManualReady, closeRecovery, closeRetired, startRecovery,
  admissionUncertain as taskAdmissionUncertain, admissionUnresolved as taskAdmissionUnresolved,
  executionExists as taskExecutionExists, executeAttemptOpen as taskExecuteAttemptOpen, executionSaveUncertain, observeRelease, planCommand,
  currentSnapshot, isBrowseScan, needsOpenBeforeStop,
} from "./task_record.js";
import { bulkControlAvailability, closeFinishedRule, startUnanswered, stoppableCount, taskCanStop, taskRecoveryActions } from "./task_status.js";
import { cause, causeCodes } from "./causes.js";
import { slot } from "./read_token.js";

const UNKNOWN_OUTCOME_GUIDANCE = cause("outcome_unconfirmed");

// Refusals for want of a task slot; the page words each while the rail is full.
export const FULL_RAIL_REFUSALS = new Set(["task_capacity", "task_slot_reserved"]);

// Fixed bridge refusals before session admission carry their own guidance.
export const START_ADMISSION_REFUSALS = new Set(["admission_busy", "maintenance_pending", "database_maintenance",
  "database_overlap", "comparison_database_overlap", "comparison_unavailable",
  "save_refused", "save_uncertain",
  "ledger_restoring", "ledger_restored", "inventory_capacity", ...FULL_RAIL_REFUSALS]);

export function taskStartFailureMessage(error, fallback) {
  return cause(START_ADMISSION_REFUSALS.has(error?.code) ? error.code : fallback);
}

export function fixedOutcome(recovery) {
  return recovery?.state === "fixed-unknown";
}

export function checkableOutcome(recovery) {
  return recovery?.canCheck === true;
}

export function createTaskCommands(commands) {
  const {
    tasks, nav, currentTask, renderTasks, renderHostCause, clearCapacityNotice, confirmStopAll, confirmCloseFinished, taskView, filterHides,
    resetReviewSession, adoptReviewSession, readAdoptedReview, prepareReviewClose, observeReviewUpdate,
    cancelAutomaticReview, scheduleAutomaticReview, paintAutomaticReview, refreshAfterRelease,
    readInventory, resumeReviewReads,
  } = commands;
  // The full-rail texts state a fact, so one state owns it: a full-rail
  // refusal sets it, and a freed slot or a successful start clears it. A place
  // that reports the refusal holds a cause carrying the fact's live isHeld read
  // and the place's lasting cause, so it shows the full-rail text only while the
  // fact holds. clearFullRail turns the host status idle if it shows the text. A
  // refusal that lands after a slot freed since its request went out, which the
  // capacity token shows, is stale and holds the lasting cause.
  let fullRail = null;
  let capacityToken = {};

  // replacing: the refused start would have replaced its task, not added one.
  function capacityRefusal(error, requestToken, fallback, replacing = false) {
    if (!FULL_RAIL_REFUSALS.has(error?.code) || capacityToken !== requestToken) return fallback;
    fullRail ??= {};
    const fact = fullRail;
    return cause(`${error.code}_held`, { isHeld: () => fullRail === fact, fallback,
      context: error.code === "task_capacity" && !replacing ? "start" : null });
  }

  function clearFullRail() {
    if (fullRail === null) return;
    clearCapacityNotice();
    fullRail = null;
  }

  function freeTaskSlot() {
    capacityToken = {};
    clearFullRail();
  }

  const taskMutation = slot("task-mutation");
  let createAttempt = null;
  let bulkControl = null;
  // The open Stop all dialog, or null; pause: its own Pause all request.
  let stopAll = null;
  // The open Close finished tasks dialog, or null. offered: the tasks it may close, by id,
  // with their sessions at the click; one that changes since only leaves. current: the task
  // shown then, and any shown since. The rest is what its boxes say.
  let closeFinished = null;
  let nextTaskNumber = 1;
  const TASK_RECOVERY_CODES = new Set(causeCodes("task-recovery"));

  function clearTaskRecoveryError(task) {
    if (TASK_RECOVERY_CODES.has(task.causes.error?.code)) task.causes.error = null;
  }

  function setTaskRecoveryError(task, value) {
    if (task.causes.error === null || TASK_RECOVERY_CODES.has(task.causes.error.code)) {
      task.causes.error = value;
    }
  }

  function taskArray() {
    return Array.from(tasks.values()).reverse();
  }

  // A task still listed on the Plan session it left for its execution: the host
  // refuses Close and Plan again on that session, so both wait while the page
  // reads the task list, which moves the task.
  let listedSessionRead = null;

  function listedSessionStale(task) {
    return taskExecutionExists(task) && task.snapshot.sessionKind === "sync-plan";
  }

  function readListedSession(task) {
    if (listedSessionRead !== null || tasks.get(task.id) !== task
        || (!listedSessionStale(task) && !taskAdmissionUncertain(task))) return;
    listedSessionRead = refreshTasks(true).catch(() => {}).finally(() => {
      listedSessionRead = null;
      renderTasks();
    });
    renderTasks();
  }

  // The host reconciles an uncertain Execute when the task list is read. A list
  // requested before the attempt became uncertain cannot answer for it.
  function readUncertainExecution(task) {
    taskMutation.renew();
    readListedSession(task);
  }

  function observeOriginalExecution(task, planRequestId, execution) {
    if (tasks.get(task.id) !== task || !observeExecution(task, planRequestId, execution)) return;
    commands.session.settleExecutionAdmission(task);
    if (listedSessionStale(task)) queueMicrotask(() => readListedSession(task));
  }

  // label: the replaced task's, for a task that takes its place, or null.
  function adoptTask(summary, label = null) {
    let task = tasks.get(summary.task_id);
    const refreshExecution = task !== undefined && summary.session_kind === "sync-execution"
      && task.snapshot.sessionId !== summary.session_id && taskAdmissionUnresolved(task);
    if (task === undefined) {
      task = createTaskRecord(summary, label ?? `Task ${nextTaskNumber}`);
      if (label === null) nextTaskNumber += 1;
      tasks.set(task.id, task);
    } else {
      if (label !== null) task.label = label;
      if (task.snapshot.sessionId !== summary.session_id) {
        task.attempts.drain.stopDrain?.();
        task.attempts.drain.stopDrain = null;
        resetReviewSession(task);
      }
      const before = task.snapshot;
      observeSession(task, summary);
      commands.session.observeSessionCommands(task, before);
      observeCustody(task, before);
      adoptReviewSession(task, before);
    }
    if (
      task.snapshot.sessionId !== null &&
      task.attempts.drain.stopDrain === null
    ) {
      attachTaskDrain(task);
    }
    if (isBrowseScan(task.snapshot.taskKind)) commands.setup.resumeBrowseScan(task);
    readAdoptedReview(task, refreshExecution);
    return task;
  }

  function adoptTaskStart(result, sessionKind, taskKind = sessionKind, predecessor = undefined) {
    taskMutation.renew();
    const observed = tasks.get(result.task_id);
    if (observed?.snapshot.sessionId === result.session_id) return observed;
    const retainedPlanRequestId = observed?.snapshot.taskKind === "sync-plan" ? observed.snapshot.planRequestId : null;
    return adoptTask({
      task_id: result.task_id,
      request_id: result.request_id,
      plan_request_id: retainedPlanRequestId ?? (taskKind === "sync-plan" ? result.request_id : null),
      session_id: result.session_id,
      session_kind: sessionKind,
      session_state: "active",
      session_released: false,
      task_kind: retainedPlanRequestId === null ? taskKind : "sync-plan",
      predecessor,
    });
  }

  function attachTaskDrain(task) {
    const sessionId = task.snapshot.sessionId;
    let releaseLate = false;
    task.attempts.drain.stopDrain = startTaskDrain(
      task.id,
      sessionId,
      snapshot => acceptTaskUpdate(task, sessionId, snapshot),
      (error, retry) => acceptTaskRefusal(task, sessionId, error, retry),
      {
        terminal: taskSessionState(task) !== "active",
        sessionReleased: task.snapshot.sessionReleased,
      },
      (_taskId, sessionId, ...facts) => acceptTaskRelease(task, sessionId, ...facts),
      (_taskId, sessionId) => acceptTaskRecovery(task, sessionId),
      (_taskId, sessionId, feedback) => {
        acceptTaskReleaseDelay(task, sessionId, feedback);
        if (releaseLate || !["pending", "unavailable"].includes(feedback.state)) return;
        releaseLate = true;
        readEndedSetup(task, sessionId);
      },
    );
    task.attempts.drain.drainUnavailable = false;
  }

  // An ended task's Setup is read once its release is answered, or late, so the
  // bridge's pace for releases also paces these reads when many tasks end together.
  function readEndedSetup(task, sessionId) {
    if (current(task, sessionId)) void commands.setup.loadTaskSetup(task);
  }

  function acceptTaskUpdate(task, sessionId, snapshot) {
    const before = task.snapshot;
    const previousControl = taskControlState(task);
    if (tasks.get(task.id) !== task || !observeDrain(task, sessionId, snapshot)) return;
    const paint = observeReviewUpdate(task, before, previousControl, snapshot);
    if (paint === "scheduled") return;
    if (snapshot.session_state !== "active") {
      clearRecovery(task);
      taskMutation.renew();
      commands.session.observeSessionCommands(task, before);
      renderTasks();
    } else if (paint === "rail") {
      renderTasks();
    }
    if (paint === "review") paintAutomaticReview(task);
  }

  // A list read that a task mutation overtook reads again; a caller that waits
  // for the read that lands passes awaitRestart.
  async function refreshTasks(awaitRestart = false) {
    const mutationBaseline = taskMutation.token;
    const result = await listTasks();
    if (mutationBaseline !== taskMutation.token) {
      const restart = refreshTasks(awaitRestart);
      if (awaitRestart) await restart;
      else void restart.catch(() => {});
      return;
    }
    // An accepted list also overtakes any other outstanding list.
    taskMutation.renew();
    listRecovery = {};
    const retainedIds = new Set(result.tasks.map((summary) => summary.task_id));
    for (const summary of result.tasks) {
      // A task that took another's place, now gone, keeps its label; one the
      // host kept, with the task it replaced still listed, has its own.
      const replaced = tasks.get(summary.predecessor?.task_id);
      const kept = tasks.get(summary.task_id)?.snapshot.predecessor?.kept ?? null;
      const label = replaced !== undefined && !retainedIds.has(replaced.id) && kept === null ? replaced.label : null;
      void commands.session.settleUnlistedExecution(adoptTask(summary, label));
    }
    commands.setup.settleReplacements();
    for (const [taskId, task] of tasks) {
      if (!retainedIds.has(taskId)) {
        removeTask(task);
      }
    }
    // The host's order: a new task stands where the one it replaced did.
    for (const id of retainedIds) {
      const task = tasks.get(id);
      const previous = task.snapshot.predecessor;
      if (previous?.kept === "close-failed") {
        const old = tasks.get(previous.task_id);
        if (old) noteRetirement(old, "replaced");
      }
      tasks.delete(id);
      tasks.set(id, task);
    }
    // A dropped selection moves to the task that replaced it, else falls back
    // to the newest one, as an automatic move.
    const selected = nav.location.taskId;
    const shown = selected !== null && tasks.has(selected) ? selected : tasks.size === 0 ? null
      : (commands.setup.replacedBy({ id: selected }) ?? taskArray()[0]).id;
    if (shown !== selected) nav.go({ taskId: shown, automatic: true });
    renderTasks();
    if (shown !== null) void commands.setup.loadTaskSetup(tasks.get(shown));
    void resumeReviewReads(currentTask(), shown === selected ? "refresh" : "return");
    return true;
  }

  // A child can appear and close before the receipt names it. Only a
  // removal makes an absent child's membership ambiguous.
  let removal = {};
  const removalToken = () => removal;
  // A later accepted list retires both the notice and late failures.
  let listRecovery = {};

  // message: what is known of the start while its list stays unread.
  async function reconcileCreation(message = cause("list_unread_created")) {
    const recovery = listRecovery;
    taskMutation.renew();
    try {
      await refreshTasks(true);
      return true;
    } catch {
      recovery.retry = retryTaskList;
      recovery.message = message;
      renderTasks();
      return false;
    }
  }

  async function retryTaskList() {
    if (!listRecovery.retry || listRecovery.checking) return;
    const recovery = listRecovery;
    recovery.checking = true;
    renderTasks();
    if (!await reconcileCreation(recovery.message) && listRecovery === recovery) {
      recovery.checking = false;
      renderTasks();
    }
  }

  async function createTaskShell(onDelayed) {
    const before = removal;
    let result;
    try {
      result = await createTask(onDelayed);
    } catch (error) {
      if (!(error instanceof TaskCreateUncertainError) && !FULL_RAIL_REFUSALS.has(error?.code)) freeTaskSlot();
      throw error;
    }
    clearFullRail();
    const id = result.task_id;
    if (!tasks.has(id) && before !== removal) return await reconcileCreation() ? tasks.get(id) ?? null : null;
    taskMutation.renew();
    if (tasks.has(id)) return tasks.get(id);
    return adoptTask({
      task_id: result.task_id,
      session_id: null,
      session_state: null,
      session_released: false,
      task_kind: null,
      request_id: null,
    });
  }

  function currentBlankTask(task) {
    return task !== null && tasks.get(task.id) === task && task.snapshot.taskKind === null
      && !closeHoldsReview(task);
  }

  // New task, History's Open in Setup and Plan's target space link share an
  // attempt. entry holds the folders for Setup or the Storage target, or
  // null for a blank task. report words the attempt's delays
  // and refusals, on the host status line unless History gives its own place.
  // Answers whether the task was created and handed its entry.
  async function createBlankTask(entry = null, report = renderHostCause) {
    if (createAttempt?.running) {
      // Another creation runs: Open in Setup waits for it and never checks its outcome.
      if (entry !== null) report(cause("task_create_wait"));
      else if (checkableOutcome(createAttempt.recovery)) await createAttempt.recovery.check();
      return false;
    }
    if (fixedOutcome(createAttempt?.recovery)) {
      if (entry !== null) report(UNKNOWN_OUTCOME_GUIDANCE);
      return false;
    }
    const selectionBaseline = nav.userMove;
    const attempt = {
      running: true,
      recovery: null,
      capacityToken,
    };
    createAttempt = attempt;
    let delayed = false;
    renderTasks();
    try {
      const task = await createTaskShell((recovery) => {
        if (createAttempt === attempt) {
          attempt.recovery = recovery;
          const message = recovery.message;
          if (message !== null) {
            delayed = true;
            report(message);
          } else if (delayed && recovery.state === "settled") report(cause("host_ready"));
          renderTasks();
        }
      });
      if (!currentBlankTask(task)) return false;
      if (nav.userMove === selectionBaseline) nav.go({ page: "task", taskId: task.id });
      void (entry === null ? commands.setup.loadTaskSetup(task) : commands.setup.enterFolders(task, entry));
      if (!entry?.browse) void commands.setup.loadDefaultSetup();
      if (createAttempt === attempt) createAttempt = null;
      return true;
    } catch (error) {
      if (createAttempt !== attempt) return false;
      if (error instanceof TaskCreateUncertainError) {
        attempt.running = false;
        report(attempt.recovery?.message ?? UNKNOWN_OUTCOME_GUIDANCE);
        return false;
      }
      createAttempt = null;
      report(capacityRefusal(error, attempt.capacityToken, cause("task_create_refused")));
      return false;
    } finally {
      if (createAttempt === attempt && !fixedOutcome(attempt.recovery)) createAttempt = null;
      renderTasks();
    }
  }

  // Worded at each render, for the notice outlives its request: it says the batch is
  // paused only while it is, and names a button only while that can be used.
  function bulkMessage({ action, name, batch, checks, result }) {
    if (result === null) return null;
    const control = commands.setup.batchControl();
    const ended = batch && action === "pause" && !control.halted;
    if (ended && result.code === "bulk_result" && Object.values(result.counts).every((count) => count === 0)) return null;
    return cause(result.code, { action, name, counts: result.counts ?? null, batch: batch && !ended, checks,
      usable: action === "cancel" ? stoppableCount(tasks.values()) > 0
        : action === "close" ? closeUsable(result)
        : bulkControlAvailability(tasks.values(), control)[action],
      listed: result.list !== undefined && result.list !== listRecovery });
  }

  // After a reply, whether a task it kept can be closed by its own Close; else whether
  // Close finished tasks can be used again.
  function closeUsable({ kept }) {
    return kept === undefined ? [...tasks.values()].some((task) => closeRule(task).withheld === null)
      : kept.some((id) => tasks.has(id) && taskCloseBlockReason(tasks.get(id)) === null);
  }

  const BULK_NAMES = Object.freeze({ pause: "Pause all", resume: "Resume all", cancel: "Stop all", close: "Close finished tasks" });

  function bulkAttempt(action, batch, checks) {
    const attempt = { action, name: BULK_NAMES[action], batch, checks, running: true, recovery: null, result: null,
      get message() { return bulkMessage(attempt); } };
    return attempt;
  }

  function beginBulk(attempt) {
    bulkControl = attempt;
    renderTasks();
    return (recovery) => {
      if (bulkControl !== attempt) return;
      attempt.recovery = recovery;
      renderTasks();
    };
  }

  function endBulk(attempt, result) {
    Object.assign(attempt, { result, running: false, recovery: null });
    if (bulkControl === attempt) renderTasks();
  }

  const bulkFailure = (error) => ({ code: error instanceof OutcomeUnavailableError ? "bulk_unconfirmed" : "bulk_not_run" });

  function checkBulk(action) {
    if (bulkControl.action === action && checkableOutcome(bulkControl.recovery)
        && !bulkControl.recovery.checking) return bulkControl.recovery.check();
  }

  // One bulk request at a time: the rail disables every bulk entry while it is in
  // flight, and its Check button asks here for a delayed outcome of it. The page's own
  // pair batch stops or goes on at the click, whatever the request's outcome.
  // checks: the folder checks Stop all ended with this request.
  async function controlAllRailTasks(action, checks = 0) {
    if (bulkControl?.running) {
      await checkBulk(action);
      return;
    }
    const batch = action === "pause" ? commands.setup.haltBatch()
      : action === "resume" && commands.setup.resumeBatch();
    const attempt = bulkAttempt(action, batch, checks);
    const onDelayed = beginBulk(attempt);
    let result;
    try {
      result = { code: "bulk_result", counts: await controlAllTasks(action, onDelayed) };
    } catch (error) {
      // Bulk control is safe to repeat: a second request acts only on sessions
      // that still need it, so an unconfirmed outcome guides a retry, not a reopen.
      result = bulkFailure(error);
    }
    endBulk(attempt, result);
  }

  // Its dialog could not open, so nothing was sent.
  function refuseBulk(action) {
    bulkControl = Object.assign(bulkAttempt(action, false, 0), { running: false, result: { code: "bulk_not_run" } });
    renderTasks();
  }

  // Stop all pauses everything first and always asks. Its dialog is open from the
  // click, so the page keeps no choice across Pause all's answer: only the dialog's
  // own confirm, offered once that answer is in, cancels anything.
  function stopAllTasks(returnFocus) {
    if (stopAll !== null || closeFinished !== null) return;
    // While its cancel is in flight Check comes here for that; during another request it does nothing.
    if (bulkControl?.running) return void controlAllRailTasks("cancel");
    if (stoppableCount(tasks.values()) === 0) return;
    stopAll = { pause: null };
    try {
      confirmStopAll({ view: stopAllView(), returnFocus, onCancel: () => { stopAll = null; }, onConfirm: cancelAllTasks });
    } catch (_error) {
      stopAll = null;
      refuseBulk("cancel");
      return;
    }
    void controlAllRailTasks("pause");
    stopAll.pause = bulkControl;
    // Refused before it was sent, it is already answered.
    if (!bulkControl.running) renderTasks();
  }

  function cancelAllTasks() {
    stopAll = null;
    let checks = 0;
    for (const task of tasks.values()) {
      if (taskCanStop(task) && commands.setup.abandonFolderCheck(task)) checks += 1;
    }
    void controlAllRailTasks("cancel", checks);
  }

  // What the open dialog says and offers, read again at each render, or null. Its
  // count is what this page sees; the host decides what the cancel stops.
  function stopAllView() {
    if (stopAll === null) return null;
    const { recovery, result } = stopAll.pause ?? { recovery: null, result: null };
    const count = stoppableCount(tasks.values());
    const paused = result?.code === "bulk_result";
    const delayed = result === null ? recovery?.message?.code ?? null : null;
    const pausing = result === null && delayed === null;
    const batch = commands.setup.batchControl();
    const { halted, resume, creating } = batch;
    const message = paused ? cause("stop_all_count", { count })
      : pausing ? cause("pausing_all")
      : delayed !== null ? cause("stop_all_delayed", { wait: !["outcome_pending", "outcome_unavailable"].includes(delayed),
        check: recovery.canCheck && !recovery.checking })
      : cause(result.code === "bulk_unconfirmed" ? "stop_all_unconfirmed" : "stop_all_refused", { usable: count > 0 });
    const notes = [halted ? cause("stop_all_queued", { resume }) : null,
      creating || [...tasks.values()].some(startUnanswered) ? cause("stop_all_starting") : null].filter(Boolean);
    return Object.freeze({ count, message, notes, ready: paused && count > 0,
      keepsPaused: pausing || (paused && count > 0 && (halted || somePaused(result.counts))) });
  }

  // Whether leaving the dialog keeps any task paused: one says so, or Pause all
  // counted some and one that it can have paused has not said so yet.
  function somePaused({ paused, held, already_pausing: already }) {
    return [...tasks.values()].some((task) => {
      if (["held", "paused", "pausing"].includes(taskControlState(task))) return true;
      if (paused + held + already === 0 || taskSessionState(task) !== "active") return false;
      const last = currentSnapshot(task);
      return last === null || last.can_pause || last.lifecycle_state === "pending";
    });
  }

  const closeRule = (task) => closeFinishedRule(task, taskView(task));

  // Close finished tasks always asks. What it may close is settled at the click: a task
  // that finishes while the dialog is open is not closed before its result was seen.
  function closeFinishedTasks(returnFocus) {
    if (closeFinished !== null || stopAll !== null) return;
    if (bulkControl?.running) return void checkBulk("close");
    const offered = new Map();
    for (const task of tasks.values()) {
      if (closeRule(task).withheld === null) offered.set(task.id, task.snapshot.sessionId);
    }
    if (offered.size === 0) return;
    closeFinished = { offered, current: new Set(), finished: true, "not-started": false, keep: true };
    try {
      confirmCloseFinished({ view: closeFinishedView(), returnFocus, onCancel: () => { closeFinished = null; },
        onConfirm: closeOffered,
        onChoose: (box, ticked) => {
          if (closeFinished === null) return;
          closeFinished[box] = ticked;
          renderTasks();
        } });
    } catch (_error) {
      closeFinished = null;
      refuseBulk("close");
    }
  }

  // What the open dialog says and would close, read again at each render, or null.
  function closeFinishedView() {
    if (closeFinished === null) return null;
    const { offered, current, keep } = closeFinished;
    if (nav.location.taskId !== null) current.add(nav.location.taskId);
    for (const id of offered.keys()) if (!tasks.has(id)) offered.delete(id);
    const counts = { finished: 0, "not-started": 0 };
    const left = { open: 0, canceled: 0, unanswered: 0, queued: 0, busy: 0 };
    const chosen = [];
    for (const task of tasks.values()) {
      const { group, withheld } = closeRule(task);
      if (withheld === null && offered.get(task.id) === task.snapshot.sessionId) {
        counts[group] += 1;
        if (closeFinished[group]) chosen.push(task);
      } else {
        offered.delete(task.id);
        // Of a group whose box is not ticked, nothing would close anyway.
        if (withheld === "open" || closeFinished[group]) left[withheld ?? "busy"] += 1;
      }
    }
    const proposed = keep ? chosen.filter((task) => !current.has(task.id)) : chosen;
    const some = (code, count) => count > 0 ? cause(code, { count }) : null;
    return Object.freeze({
      counts, proposed, finished: closeFinished.finished, "not-started": closeFinished["not-started"],
      // Offered only while the ticked groups would close the current task.
      keep: chosen.some((task) => current.has(task.id)) ? keep : null,
      message: proposed.length > 0 ? cause("close_count", { count: proposed.length })
        : cause(offered.size > 0 ? "close_none_chosen" : "close_nothing"),
      notes: [some("close_note_open", left.open), some("close_note_canceled", left.canceled),
        some("close_note_unanswered", left.unanswered), some("close_note_queued", left.queued),
        some("close_note_busy", left.busy), some("close_note_setup", proposed.filter((task) => closeRule(task).group === "not-started").length),
        some("close_note_hidden", proposed.filter((task) => filterHides(task.id)).length)].filter(Boolean),
    });
  }

  // The proposal is read once, here. No task is marked as closing meanwhile: the host
  // rechecks each one, and one that it finds changed stays as it is.
  async function closeOffered() {
    const proposed = closeFinishedView().proposed.map(({ id, snapshot }) => ({ task_id: id, session_id: snapshot.sessionId }));
    closeFinished = null;
    const attempt = bulkAttempt("close", false, 0);
    const onDelayed = beginBulk(attempt);
    let answered;
    try {
      answered = (await closeTasks(proposed, onDelayed)).tasks;
    } catch (error) {
      const lost = error instanceof OutcomeUnavailableError;
      // Never sent again: once read, the task list says what is still open.
      endBulk(attempt, { ...bulkFailure(error), ...lost && { list: listRecovery } });
      if (lost) await reconcileCreation(cause("list_unread_closed"));
      return;
    }
    const [closed, kept] = ["closed", "kept"].map((disposition) =>
      answered.filter((item) => item.disposition === disposition));
    const failed = answered.filter((item) => !["closed", "kept"].includes(item.disposition));
    removeClosedTasks(closed.map((item) => tasks.get(item.task_id)).filter(Boolean));
    for (const { task_id, session_id, disposition } of failed) {
      const task = tasks.get(task_id);
      // Its own Close can be tried again; a blank task may be usable as it is.
      if (session_id === null || task === undefined || !current(task, session_id)) continue;
      if (disposition === "save_refused") {
        if (task.attempts.close !== null) continue;
        task.attempts.close = { sessionId: session_id, state: "failed", recovery: null, retired: false };
        task.causes.error = cause("save_refused");
      } else {
        noteRetirement(task, "failed");
        if (disposition === "save_uncertain") noteUncertainSave(task);
      }
    }
    endBulk(attempt, { code: "bulk_result", kept: kept.map((item) => item.task_id),
      counts: { closed: closed.length, kept: kept.length, failed: failed.length } });
    if (failed.length > 0) await reconcileCreation(cause("list_unread_closed"));
  }

  // A bulk close or replacement can answer while the task's own Close is in flight.
  function noteRetirement(task, state) {
    if (task.attempts.close !== null) {
      task.attempts.close.retired = true;
      return;
    }
    prepareReviewClose(task);
    task.attempts.close = { sessionId: task.snapshot.sessionId, state, recovery: null, retired: true };
    if (state === "failed") task.causes.error = cause("close_refused");
  }

  function prepareClose(task) {
    commands.setup.prepareBatchClose(task.id);
    prepareReviewClose(task);
  }

  function noteUncertainSave(task) {
    task.attempts.close.retired = true;
    task.attempts.close.saveUncertain = true;
    task.causes.error = cause("save_uncertain");
  }

  function removeTask(task) {
    commands.session.retireSessionCommands(task);
    commands.setup.retireReplacement(task);
    commands.setup.removeBatchOrigin(task.id);
    cancelAutomaticReview(task);
    task.attempts.drain.stopDrain?.();
    removal = {};
    tasks.delete(task.id);
    freeTaskSlot();
  }

  const removeClosedTask = (task) => removeClosedTasks([task]);

  // All go before the selection moves, once, so that it never rests on one about to go.
  function removeClosedTasks(closed) {
    taskMutation.renew();
    for (const task of closed) removeTask(task);
    if (closed.some((task) => task.id === nav.location.taskId)) {
      nav.go({ taskId: tasks.size === 0 ? null : taskArray()[0].id, automatic: true });
      const task = currentTask();
      void resumeReviewReads(task);
      if (task?.snapshot.restoreState != null) void commands.setup.loadTaskSetup(task);
      if (task?.snapshot.taskKind === null && task.attempts.start.form?.mode !== "browse") void commands.setup.loadDefaultSetup();
    }
  }

  async function openTasks() {
    if (await refreshTasks()
        && tasks.size === 0 && createAttempt === null) {
      void createBlankTask();
    }
    if (!isBrowseScan(currentTask()?.snapshot.taskKind)) void commands.setup.loadDefaultSetup();
  }

  function fixedReviewForSession(task, attempt) {
    return fixedOutcome(attempt?.recovery) && task.snapshot.sessionId !== null
      && attempt.sessionId === task.snapshot.sessionId;
  }

  function taskCloseBlockReason(task) {
    if (needsOpenBeforeStop(task)) {
      return cause("close_open_pause");
    }
    if (task.attempts.close?.saveUncertain || executionSaveUncertain(task)) return cause("save_uncertain");
    if (closePending(task) && !closeManualReady(task)) {
      return closeRecovery(task)?.message ?? task.causes.closeMessage ?? cause("close_wait");
    }
    if (fixedOutcome(closeRecovery(task)) || fixedOutcome(startRecovery(task))
        || fixedOutcome(task.attempts.drain.releaseRecovery)
        || taskAdmissionUncertain(task)) return UNKNOWN_OUTCOME_GUIDANCE;
    if (task.attempts.start.form?.browse?.adopting) return cause("close_wait_review");
    if (taskExecuteAttemptOpen(task)) return cause("close_execution_in_flight");
    if (listedSessionStale(task)) return cause(listedSessionRead !== null ? "execution_refresh_delayed" : "execution_refresh_retry");
    const inventory = task.attempts.inventoryAction;
    if ((inventory?.pending || inventory?.accepted)
        && !(inventory.reviewCommand && fixedReviewForSession(task, inventory))) {
      if (fixedOutcome(inventory.recovery)) return UNKNOWN_OUTCOME_GUIDANCE;
      return cause(checkableOutcome(inventory.recovery) ? "close_check_inventory" : "close_wait_inventory");
    }
    const control = task.attempts.executionControlAttempt;
    if (control?.independent) {
      if (fixedOutcome(control.recovery) && !fixedReviewForSession(task, control)) return UNKNOWN_OUTCOME_GUIDANCE;
      if (control.pending) return checkableOutcome(control.recovery)
        ? cause("close_check_cancel")
        : cause("close_wait_cancel");
    }
    const command = planCommand(task);
    if (command && !(command === task.attempts.reviewOutcome && fixedReviewForSession(task, command))) {
      return checkableOutcome(command.recovery)
        ? cause("close_check_review")
        : cause("close_wait_review");
    }
    return commands.setup.batchTaskBlockReason(task.id);
  }

  function current(task, id) {
    return tasks.get(task.id) === task && task.snapshot.sessionId === id;
  }

  function closeRetainedTask(taskId) {
    const task = tasks.get(taskId);
    if (!task) return;
    const recovery = closeRecovery(task);
    if (checkableOutcome(recovery)) {
      if (!recovery.checking) return recovery.check();
      return;
    }
    if (taskCloseBlockReason(task) !== null) return;
    prepareClose(task);
    return sendClose(task, closeManualReady(task));
  }

  // A pending host reply permits one automatic continuation on the exact
  // terminal session. Later requests need a deliberate Retry close.
  function continuePendingClose(task) {
    const attempt = task.attempts.close;
    if (attempt?.state === "waiting" && current(task, attempt.sessionId)
        && task.snapshot.sessionReleased) return sendClose(task, true);
  }

  async function sendClose(task, continuation) {
    const released = task.snapshot.sessionReleased;
    const attempt = { sessionId: task.snapshot.sessionId, state: "sending", recovery: null, retired: closeRetired(task) };
    // A release that settles under a Close leaves the ended task's Setup unread.
    const setupUnread = continuation || !released;
    task.attempts.close = attempt;
    task.causes.closeMessage = null;
    task.causes.error = null;
    task.causes.startMessage = null;
    renderTasks();
    const owns = () => current(task, attempt.sessionId) && task.attempts.close === attempt;
    let result;
    try {
      result = await closeTask(task.id, attempt.sessionId, (recovery) => {
        if (!owns()) return;
        attempt.recovery = recovery;
        renderTasks();
      });
    } catch (error) {
      if (!owns()) return;
      if (error instanceof TaskCloseUncertainError) {
        attempt.state = "uncertain";
      } else {
        attempt.state = "failed";
        attempt.recovery = null;
        // The same refusal on a live session can be its Cancel, before retirement.
        if (released && error?.code === "task_unavailable") attempt.retired = true;
        if (error?.code === "save_uncertain" || attempt.saveUncertain) noteUncertainSave(task);
        else task.causes.error = cause(error?.code === "save_refused" ? "save_refused" : "close_refused");
        if (setupUnread && task.snapshot.sessionReleased) readEndedSetup(task, attempt.sessionId);
      }
      resumeReviewReads(task);
      renderTasks();
      return;
    }
    if (!owns()) return;
    attempt.recovery = null;
    if (result.disposition === "closed") removeClosedTask(task);
    else if (continuation) {
      attempt.state = "retry";
      task.causes.closeMessage = cause("close_pending");
    } else {
      attempt.state = "waiting";
      continuePendingClose(task);
    }
    renderTasks();
  }

  function clearRecovery(task) {
    const drain = task.attempts.drain;
    drain.recoveryRetry = null;
    drain.recoverySessionId = null;
    drain.recoveryRunning = false;
    drain.drainUnavailable = false;
    if (!checkableOutcome(drain.releaseRecovery)) clearTaskRecoveryError(task);
  }

  function observeCustody(task, previous) {
    const changed = task.snapshot.sessionId !== previous.sessionId;
    if (changed) {
      task.attempts.close = null;
      task.causes.closeMessage = null;
      if (["close_refused", "save_refused"].includes(task.causes.error?.code)) task.causes.error = null;
      task.causes.startMessage = null;
    }
    if (changed || (task.snapshot.sessionReleased && !previous.sessionReleased)) {
      // The list confirms release, but only the original reply retires native custody.
      const recovery = task.attempts.drain.releaseRecovery;
      if (checkableOutcome(recovery)) void recovery.check();
      task.attempts.drain.releaseRecovery = null;
      clearRecovery(task);
    }
    continuePendingClose(task);
  }

  function acceptTaskRefusal(task, sessionId, error, retry = null) {
    if (!current(task, sessionId)) {
      return;
    }
    const drainStopped = taskSessionState(task) === "active"
      && !(error instanceof TerminalPresentationError)
      && !(error instanceof TerminalSessionReleaseError);
    if (drainStopped) {
      task.attempts.drain.drainUnavailable = true;
      cancelAutomaticReview(task);
      // A rejected saved continuation retires its session but keeps Setup for Retry.
      if (error?.code === "task_unavailable" && task.snapshot.sessionKind === "sync-execution") {
        void refreshTasks(true).catch(() => {});
      }
      void readInventory(task, "invalidated");
    }
    if (error instanceof TerminalSessionReleaseError && error.checkable) {
      task.attempts.drain.releaseRecovery = null;
    }
    task.attempts.drain.recoveryRetry = retry ?? (typeof error?.retry === "function" ? error.retry : null);
    task.attempts.drain.recoverySessionId = sessionId;
    task.attempts.drain.recoveryRunning = false;
    if (error instanceof TerminalSessionReleaseError) readEndedSetup(task, sessionId);
    if (error instanceof TerminalSessionReleaseError && !error.checkable) {
      renderTasks();
      return;
    }
    if (drainStopped && task.snapshot.sessionKind === "sync-execution") {
      setTaskRecoveryError(task, cause("task_updates_stopped"));
    } else {
      setTaskRecoveryError(task, task.attempts.drain.recoveryRetry === null
        ? cause("task_updates_stopped_close")
        : cause("task_recovery_paused"));
    }
    renderTasks();
  }

  function acceptTaskRecovery(task, sessionId) {
    if (!current(task, sessionId)) return;
    clearRecovery(task);
    renderTasks();
    if (task.review.executionWindowDirty || task.review.inventoryOverlayDirty) scheduleAutomaticReview(task, true);
  }

  function retryTaskUpdates(taskId) {
    const task = tasks.get(taskId);
    const recovery = taskRecoveryActions(task);
    if (!recovery.retryVisible || recovery.retryDisabled) return;
    if (task !== undefined && checkableOutcome(task.attempts.drain.releaseRecovery)
        && !task.attempts.drain.releaseRecovery.checking) {
      void task.attempts.drain.releaseRecovery.check();
      return;
    }
    if (
      task === undefined || task.attempts.drain.recoveryRunning || checkableOutcome(closeRecovery(task)) ||
      task.attempts.drain.recoverySessionId !== task.snapshot.sessionId ||
      typeof task.attempts.drain.recoveryRetry !== "function"
    ) return;
    task.attempts.drain.recoveryRunning = true;
    setTaskRecoveryError(task, cause("task_updates_reconnecting"));
    renderTasks();
    try {
      if (task.attempts.drain.recoveryRetry() === false) {
        task.attempts.drain.recoveryRunning = false;
        setTaskRecoveryError(task, cause("task_updates_unavailable"));
        renderTasks();
      }
    } catch (_error) {
      task.attempts.drain.recoveryRunning = false;
      setTaskRecoveryError(task, cause("task_updates_unavailable"));
      renderTasks();
    }
  }

  function acceptTaskRelease(task, sessionId, scanUnread, checkUnanswered, mismatchCleared) {
    if (!current(task, sessionId) || !observeRelease(task, sessionId, scanUnread, checkUnanswered, mismatchCleared)) return;
    task.attempts.drain.releaseRecovery = null;
    clearRecovery(task);
    taskMutation.renew();
    continuePendingClose(task);
    if (isBrowseScan(task.snapshot.taskKind)) commands.setup.resumeBrowseScan(task);
    refreshAfterRelease(task);
    // A Close that waited for this release is sent above, and takes the task with it.
    if (!closeHoldsReview(task)) readEndedSetup(task, sessionId);
  }

  function acceptTaskReleaseDelay(task, sessionId, recovery) {
    if (!current(task, sessionId) || task.snapshot.sessionReleased) return;
    task.attempts.drain.releaseRecovery = recovery;
    task.attempts.drain.recoverySessionId = sessionId;
    renderTasks();
  }

  return {
    openTasks, taskArray, createBlankTask, controlAllRailTasks, stopAllTasks, stopAllView,
    closeFinishedTasks, closeFinishedView, refreshTasks, closeRetainedTask, retryTaskUpdates, taskCloseBlockReason, readListedSession,
    adoptTaskStart, readUncertainExecution, observeOriginalExecution,
    setupActions: {
      createTaskShell, currentBlankTask, removalToken, reconcileCreation, listedSessionStale,
      bulkControlRunning: () => bulkControl?.running === true,
      capacity: () => capacityToken, capacityRefusal, clearFullRail, freeTaskSlot, renewTaskList: () => { taskMutation.renew(); },
    },
    get listRecovery() { return listRecovery.retry ? listRecovery : null; },
    get createAttempt() { return createAttempt; },
    get bulkControl() { return bulkControl; },
  };
}
