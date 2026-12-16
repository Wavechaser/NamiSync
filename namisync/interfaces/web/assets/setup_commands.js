import { planAgain, prepareSetup, startInventory, startPlan, StartPlanUncertainError } from "./bridge.js";
import { cause, TASK_CAPACITY } from "./causes.js";
import { closeHoldsReview, startRecovery } from "./task_record.js";
import { checkableOutcome, fixedOutcome, START_ADMISSION_REFUSALS, taskStartFailureMessage } from "./task_commands.js";

const TASK_START_REFUSED = cause("task_start_refused");

// The form rows whose folder choice a start refusal names as lapsed; only
// Create plan and Create inventory send folder choices.
function lapsedChoiceRows(code, kind) {
  if (code === "source_choice_unavailable") return ["source"];
  if (code === "target_choice_unavailable") return ["target"];
  if (code === "slot_unavailable") return kind === "inventory" ? ["source"] : ["source", "target"];
  return [];
}

function lapsedChoiceCause(rowNames, kind) {
  return cause(kind === "inventory" ? "folder_choice_unavailable"
    : rowNames.length === 2 ? "slot_unavailable" : `${rowNames[0]}_choice_unavailable`);
}

export function createSetupCommands({
  tasks, nav, currentTask, selectTask, renderTasks, refreshTasks, adoptTaskStart, loadTaskSetup,
  currentReviewTask, retainedReviewTask, renewReviewAction, listedSessionStale,
  batchRunning, originHasPendingBatch, batchTaskBlockReason,
  cloneOptions, resolvedChoice, admitRow, clearLocationChoice,
  capacity, capacityRefusal, clearFullRail, freeTaskSlot,
}) {
  // Plan again learns the child's identity only when the reply arrives.
  // Remember removals only during that wait. After a full rail of churn
  // rely on the current list instead of retaining more identities.
  function forgetPlan(task) {
    if (task.snapshot.taskKind !== "sync-plan") return;
    for (const origin of tasks.values()) {
      const attempt = origin.attempts.start.form?.attempt;
      if (!attempt?.running || !attempt.removedPlans) continue;
      if (attempt.removedPlans.size === TASK_CAPACITY) attempt.removedPlans = null;
      else attempt.removedPlans.add(task.id);
    }
  }

  function blocked(task, kind) {
    return closeHoldsReview(task) || fixedOutcome(startRecovery(task)) || batchRunning()
      || (kind !== "inventory" && originHasPendingBatch(task.id)) || batchTaskBlockReason(task.id) !== null;
  }

  function beginFormAttempt(task, form, kind) {
    if (tasks.get(task.id) !== task || task.attempts.start.form !== form || form.attempt !== null) return null;
    const attempt = { kind, sessionId: task.snapshot.sessionId, running: true, dispatched: false, recovery: null };
    form.attempt = attempt;
    form.actionMessage = null;
    renderTasks();
    return attempt;
  }

  function currentFormAttempt(task, form, attempt) {
    return tasks.get(task.id) === task && task.attempts.start.form === form && form.attempt === attempt;
  }

  function freshFormAttempt(task, form, attempt, revision) {
    return currentFormAttempt(task, form, attempt) && task.snapshot.sessionId === attempt.sessionId
      && !closeHoldsReview(task) && !attempt.dispatched && form.revision === revision;
  }

  // A named folder (Create checks its text first) with neither a choice nor a
  // candidate to check again, as a lapsed picked or applied folder is, makes
  // Create say to choose it again.
  function refuseLapsedRows(form, rowNames, kind) {
    const lapsed = rowNames.filter((rowName) => form[rowName].location === null && form[rowName].candidate === null);
    if (lapsed.length === 0) return false;
    form.actionMessage = lapsedChoiceCause(lapsed, kind);
    renderTasks();
    return true;
  }

  async function dispatchFormAttempt(task, form, attempt, submit) {
    const navigation = nav.view.token;
    const requestToken = capacity();
    const again = attempt.kind === "plan-again";
    if (again) attempt.removedPlans = new Set();
    attempt.dispatched = true;
    renderTasks();
    let result;
    try {
      result = await submit((recovery) => {
        if (!currentFormAttempt(task, form, attempt)) return;
        attempt.recovery = recovery;
        renderTasks();
      });
    } catch (error) {
      if (again && !(error instanceof StartPlanUncertainError) && error?.code !== "task_capacity") freeTaskSlot();
      if (!currentFormAttempt(task, form, attempt)) return;
      if (error instanceof StartPlanUncertainError) {
        attempt.running = false;
        renderTasks();
        return;
      }
      form.attempt = null;
      const lapsed = lapsedChoiceRows(error?.code, attempt.kind);
      for (const rowName of lapsed) clearLocationChoice(form[rowName]);
      if (lapsed.length > 0) form.revision += 1;
      form.actionMessage = lapsed.length > 0
        ? lapsedChoiceCause(lapsed, attempt.kind)
        : error?.code === "task_capacity"
        ? capacityRefusal(error, requestToken, TASK_START_REFUSED)
        : taskStartFailureMessage(error, "task_start_refused");
      renderTasks();
      if (!START_ADMISSION_REFUSALS.has(error?.code)) void loadTaskSetup(task);
      return;
    }
    if (!currentFormAttempt(task, form, attempt)) return;
    form.attempt = null;
    if (again) {
      clearFullRail();
      // A list may have shown this child already, even after Execute or Verify.
      const child = tasks.get(result.task_id);
      if (attempt.removedPlans?.has(result.task_id)) {
        renderTasks();
        return;
      }
      const needsList = !child && attempt.removedPlans === null;
      if (needsList) {
        renderTasks();
        try { await refreshTasks(true); } catch (_error) { return; }
        if (tasks.get(task.id) !== task || tasks.get(result.task_id)?.snapshot.planRequestId !== result.request_id) return;
      } else if (child?.snapshot.planRequestId !== result.request_id) adoptTaskStart(result, "sync-plan");
      if (nav.view.token === navigation && nav.location.taskId === task.id && nav.location.page === "task") {
        selectTask(result.task_id);
      }
      if (needsList) return;
    } else if (task.snapshot.sessionId === attempt.sessionId) {
      adoptTaskStart(result, attempt.kind);
    }
    renderTasks();
    try { await refreshTasks(); } catch (_error) {
      // The admitted session is already attached. The draft still needs its frozen Setup.
      if (!again && currentTask() === task) void loadTaskSetup(task);
    }
  }

  async function retryFormAttempt(form, kind) {
    const attempt = form.attempt;
    if (
      attempt === null || attempt.kind !== kind || !attempt.running ||
      !checkableOutcome(attempt.recovery) || attempt.recovery.checking
    ) return false;
    await attempt.recovery.check();
    return true;
  }

  async function startCurrent(kind) {
    const task = currentTask();
    const form = task?.attempts.start.form;
    if (!form?.editable || form.mode !== kind || blocked(task, kind)) return;
    if (form.attempt !== null) return retryFormAttempt(form, kind);
    const plan = kind === "sync-plan";
    const names = plan ? ["source", "target"] : ["source"];
    if ((plan && form.options === null) || names.some((name) => !form[name].text
        || (form[name].pending && form[name].admissionPromise === null))) return;
    if (refuseLapsedRows(form, names, kind)) return;
    const revision = form.revision;
    const options = plan ? cloneOptions(form.options) : null;
    const targetAdmission = plan ? form.target.admissionPromise : null;
    const attempt = beginFormAttempt(task, form, kind);
    if (attempt === null) return;
    const fresh = () => freshFormAttempt(task, form, attempt, revision);
    const purpose = plan ? "source" : "inventory";
    let source, target, prepared;
    try {
      source = await (form.source.admissionPromise ?? resolvedChoice(form.source, purpose)
        ?? admitRow(task, form, "source", purpose));
      if (!fresh()) return;
      if (plan) {
        target = await (targetAdmission ?? resolvedChoice(form.target, "target") ?? admitRow(task, form, "target"));
        if (!fresh() || typeof source?.choice_id !== "string" || typeof target?.choice_id !== "string") return;
        prepared = await prepareSetup(options);
        if (!fresh()) return;
        form.options = cloneOptions(prepared);
      } else if (typeof source?.choice_id !== "string") return;
      await dispatchFormAttempt(task, form, attempt, (delayed) => plan
        ? startPlan(task.id, source.choice_id, target.choice_id, prepared, delayed)
        : startInventory(task.id, source.choice_id, delayed));
    } catch (error) {
      if (attempt.dispatched) throw error;
      if (currentFormAttempt(task, form, attempt)) {
        form.actionMessage = TASK_START_REFUSED;
        void loadTaskSetup(task);
      }
    } finally {
      if (!attempt.dispatched && currentFormAttempt(task, form, attempt)) {
        form.attempt = null;
        renderTasks();
      }
    }
  }

  async function startBatchChild(task, row) {
    const sessionId = task.snapshot.sessionId;
    row.stage = "starting";
    row.message = cause("creating_plan");
    renderTasks();
    let result;
    try {
      result = await startPlan(task.id, row.sourceId, row.targetId, row.options, (recovery) => {
        if (row.state === "submitting") {
          row.recovery = recovery;
          renderTasks();
        }
      });
    } catch (error) {
      if (error instanceof StartPlanUncertainError) {
        row.state = "unknown";
        row.message = null;
      } else {
        row.state = "refused";
        row.recovery = null;
        row.message = taskStartFailureMessage(error, "batch_pair_refused");
      }
      return;
    }
    if (tasks.get(task.id) === task && task.snapshot.sessionId === sessionId) adoptTaskStart(result, "sync-plan");
    row.recovery = null;
    row.state = "created";
    row.message = cause("batch_created");
  }

  function canStartPlanAgain(task) {
    const form = task?.attempts.start.form;
    if (form?.canPlanAgain !== true || currentTask() !== task || listedSessionStale(task)
        || blocked(task, "plan-again")) return false;
    return form.attempt === null || (
      form.attempt.kind === "plan-again" && form.attempt.running &&
      checkableOutcome(form.attempt.recovery) && !form.attempt.recovery.checking
    );
  }

  async function startPlanAgain(task = currentTask()) {
    const form = task?.attempts.start.form;
    if (!canStartPlanAgain(task)) return false;
    if (form.attempt !== null) return retryFormAttempt(form, "plan-again");
    const revision = form.revision;
    const { source, target } = form.planAgainMounts;
    const attempt = beginFormAttempt(task, form, "plan-again");
    if (attempt === null || !freshFormAttempt(task, form, attempt, revision)) return false;
    await dispatchFormAttempt(task, form, attempt, (delayed) => planAgain(task.id, source, target, delayed));
    return true;
  }

  async function planAgainFromReview(review) {
    const task = currentReviewTask(review);
    if (task !== null && review.pending === "plan-again"
        && checkableOutcome(startRecovery(task))) {
      await retryFormAttempt(task.attempts.start.form, "plan-again");
      return;
    }
    if (task === null || review.pending !== null) return;
    if (!canStartPlanAgain(task)) {
      review.message = cause("plan_again_wait");
      renderTasks();
      return;
    }
    const action = renewReviewAction(review);
    review.message = cause("creating_plan");
    const dispatched = await startPlanAgain(task);
    if (retainedReviewTask(review) === task && review.action.token === action) {
      review.message = dispatched
        ? task.attempts.start.form?.actionMessage ?? null
        : cause("plan_again_wait");
      renderTasks();
    }
  }

  return {
    startCurrentPlan: () => startCurrent("sync-plan"),
    startCurrentInventory: () => startCurrent("inventory"),
    canStartPlanAgain, startPlanAgain, planAgainFromReview, startBatchChild, forgetPlan,
  };
}
