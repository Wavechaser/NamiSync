import { admitLocation, pickFolder, planAgain, prepareSetup, startInventory, startPlan, StartPlanUncertainError } from "./bridge.js";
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
  cloneOptions, currentForm, formIsEditable, pairAvailability,
  capacity, capacityRefusal, clearFullRail, freeTaskSlot,
}) {
  let pickerPending = false;

  function locationPurpose(form, rowName) {
    return rowName === "source" && form.mode === "inventory" ? "inventory" : rowName;
  }

  function clearLocationChoice(row) {
    row.location = null;
    row.continuationId = null;
    row.mountIndex = null;
    row.admissionRevision += 1;
    row.pending = false;
    row.admissionPromise = null;
  }

  function editMode(mode) {
    const form = currentForm();
    if (!formIsEditable(form) || !["sync-plan", "inventory"].includes(mode) || form.mode === mode) return;
    form.mode = mode;
    form.revision += 1;
    form.source.revision += 1;
    clearLocationChoice(form.source);
    form.actionMessage = null;
    renderTasks();
  }

  function editLocation(purpose, text) {
    const form = currentForm();
    if (!formIsEditable(form)) return;
    const row = form[purpose];
    row.text = text;
    clearLocationChoice(row);
    row.candidate = text ? { kind: "literal_path", path: text, selected_mount: null } : null;
    row.revision += 1;
    form.revision += 1;
    form.actionMessage = null;
    renderTasks();
  }

  function acceptLocation(row, result) {
    row.location = result;
    row.continuationId = result.continuation_id;
    row.mountIndex = null;
    if (result.display !== null) row.text = result.display;
  }

  function resolvedChoice(row, purpose) {
    return row.location?.purpose === purpose && typeof row.location.choice_id === "string"
      ? row.location
      : null;
  }

  // Rechecking a field replaces its choice without editing its text.
  // Picker and mount also guard the whole form before installing a choice.
  function beginAdmission(task, form, row) {
    const revision = row.revision;
    const admission = ++row.admissionRevision;
    row.pending = true;
    row.admissionPromise = null;
    return () => tasks.get(task.id) === task && task.attempts.start.form === form
      && row.revision === revision && row.admissionRevision === admission;
  }

  function admitRow(task, form, rowName, purpose = rowName) {
    const row = form[rowName];
    if (row.admissionPromise !== null) return row.admissionPromise;
    if (!row.text || row.candidate === null || row.pending) return null;
    const candidate = row.candidate;
    const current = beginAdmission(task, form, row);
    row.admissionPromise = (async () => {
      try {
        const result = await Promise.resolve().then(() => admitLocation(purpose, candidate, () => {
          if (!current()) return;
          form.actionMessage = cause("folder_pending");
          renderTasks();
        }));
        if (!current()) return null;
        acceptLocation(row, result);
        return result;
      } catch (error) {
        if (current()) form.actionMessage = cause("folder_unconfirmed_review");
        throw error;
      } finally {
        if (current()) {
          row.pending = false;
          row.admissionPromise = null;
          renderTasks();
        }
      }
    })();
    renderTasks();
    return row.admissionPromise;
  }

  async function validateLocation(purpose) {
    const task = currentTask();
    const form = task?.attempts.start.form;
    if (task === null || !formIsEditable(form)) return;
    // admitRow reports the check failure. Only Create needs its rejection.
    await admitRow(task, form, purpose, locationPurpose(form, purpose))?.catch(() => {});
  }

  async function pickLocation(purpose) {
    const task = currentTask();
    const form = task?.attempts.start.form;
    if (task === null || !formIsEditable(form) || pickerPending) return;
    pickerPending = true;
    const row = form[purpose];
    const admissionPurpose = locationPurpose(form, purpose);
    const prior = {
      location: row.location,
      candidate: row.candidate,
      continuationId: row.continuationId,
      mountIndex: row.mountIndex,
    };
    row.revision += 1;
    const formRevision = ++form.revision;
    const current = beginAdmission(task, form, row);
    row.location = null;
    row.candidate = null;
    row.continuationId = null;
    row.mountIndex = null;
    renderTasks();
    try {
      const result = await pickFolder(admissionPurpose);
      if (!current() || form.revision !== formRevision) return;
      if (result === null) Object.assign(row, prior);
      else {
        acceptLocation(row, result);
        row.text = result.display ?? "";
        form.actionMessage = null;
      }
    } catch (_error) {
      if (current()) {
        if (form.revision === formRevision) Object.assign(row, prior);
        form.actionMessage = cause("folder_unconfirmed");
      }
    } finally {
      pickerPending = false;
      if (current() && form[purpose] === row) {
        row.pending = false;
        renderTasks();
      }
    }
  }

  function useRecent(row, recent) {
    row.text = recent.display;
    clearLocationChoice(row);
    row.candidate = { kind: "remembered_location", location_id: recent.location_id, selected_mount: null };
    row.revision += 1;
  }

  function chooseRecentLocation(purpose, recent) {
    const form = currentForm();
    if (!formIsEditable(form)) return;
    useRecent(form[purpose], recent);
    form.revision += 1;
    renderTasks();
    return validateLocation(purpose);
  }

  async function chooseRecentPair(pair) {
    const task = currentTask();
    const form = task?.attempts.start.form;
    if (task === null || !formIsEditable(form) || form.mode !== "sync-plan") return;
    const availability = pairAvailability(pair.mapping_id);
    if (batchRunning() || availability?.source !== "online" || availability?.target !== "online"
      || !form.setup.recents.pairs.some((item) => item.mapping_id === pair.mapping_id
        && item.source.location_id === pair.source.location_id
        && item.target.location_id === pair.target.location_id)) return;
    useRecent(form.source, pair.source);
    useRecent(form.target, pair.target);
    form.revision += 1;
    renderTasks();
    await Promise.allSettled([
      admitRow(task, form, "source", "source"),
      admitRow(task, form, "target", "target"),
    ]);
  }

  // A validated preset application (M2-B13b): its server-minted resolved choices
  // become the folders, as an admitted choice is installed, and a Sync preset's
  // options replace every option, all at once. Returns false, changing nothing,
  // when Setup cannot take it: frozen, starting, closing, a batch running, or
  // another task type.
  function applyPreset(application, origin) {
    const task = currentTask();
    const form = task?.attempts.start.form;
    const mode = application.preset.kind === "sync" ? "sync-plan" : "inventory";
    if (
      nav.location.page !== "task" || task === null || form !== origin
      || !formIsEditable(form) || form.mode !== mode || batchRunning()
      || closeHoldsReview(task) || fixedOutcome(startRecovery(task))
      || (mode === "sync-plan" && form.options === null)
    ) return false;
    const options = mode === "sync-plan" ? cloneOptions(application.options) : null;
    const choices = mode === "sync-plan"
      ? [["source", application.source], ["target", application.target]]
      : [["source", application.root]];
    for (const [rowName, choice] of choices) {
      const row = form[rowName];
      clearLocationChoice(row);
      row.candidate = null;
      acceptLocation(row, choice);
      row.text = choice.display ?? "";
      row.revision += 1;
    }
    if (options !== null) form.options = options;
    form.revision += 1;
    form.actionMessage = null;
    renderTasks();
    return true;
  }

  function editOption(key, value) {
    const form = currentForm();
    if (!formIsEditable(form) || form.options === null) return;
    if (key in form.options) form.options[key] = value;
    else if (key in form.options.preservation) form.options.preservation[key] = value;
    form.revision += 1;
    renderTasks();
  }

  function addFilter(value) {
    const form = currentForm();
    if (!formIsEditable(form) || form.options === null || value.length === 0) return;
    form.options.filters.push(value);
    form.revision += 1;
    renderTasks();
  }

  function removeFilter(index) {
    const form = currentForm();
    if (!formIsEditable(form) || form.options === null) return;
    form.options.filters.splice(index, 1);
    form.revision += 1;
    renderTasks();
  }

  async function chooseMount(rowName, mountIndex) {
    const task = currentTask();
    const form = task?.attempts.start.form;
    if (task === null || !formIsEditable(form)) return;
    const row = form[rowName];
    const purpose = locationPurpose(form, rowName);
    if (
      row.location?.state !== "ambiguous" ||
      !Number.isSafeInteger(mountIndex) ||
      mountIndex < 0 ||
      mountIndex >= row.location.candidates.length
    ) return;
    const continuationId = row.continuationId;
    const candidate = row.candidate;
    if (typeof continuationId !== "string" && candidate === null) return;
    const selection = typeof continuationId === "string"
      ? { continuation_id: continuationId, mount_index: mountIndex }
      : { ...candidate, selected_mount: row.location.candidates[mountIndex] };
    row.revision += 1;
    const formRevision = ++form.revision;
    const current = beginAdmission(task, form, row);
    row.mountIndex = mountIndex;
    renderTasks();
    try {
      const result = await admitLocation(purpose, selection, () => {
        if (!current()) return;
        form.actionMessage = cause("mount_pending");
        renderTasks();
      });
      if (current() && form.revision === formRevision
          && row.continuationId === continuationId && row.mountIndex === mountIndex) {
        acceptLocation(row, result);
      }
    } catch (_error) {
      if (current()) {
        row.mountIndex = null;
        form.actionMessage = cause("mount_unconfirmed");
      }
    } finally {
      if (current()) {
        row.pending = false;
        renderTasks();
      }
    }
  }

  async function admitBatchRow(row, purpose, batchRow) {
    const accepted = resolvedChoice(row, purpose);
    if (accepted !== null) return accepted;
    if (!row.text || row.candidate === null) return null;
    const revision = row.revision;
    const abandoned = new Promise((resolve) => {
      batchRow.abandonAdmission = () => resolve(null);
    });
    const admission = admitLocation(purpose, row.candidate, () => {
      if (batchRow.state === "submitting") {
        batchRow.message = cause("batch_folder_delayed");
        renderTasks();
      }
    });
    let result;
    try { result = await Promise.race([admission, abandoned]); }
    finally { batchRow.abandonAdmission = null; }
    if (result === null) return null;
    if (row.revision !== revision) return null;
    acceptLocation(row, result);
    return result;
  }

  function choosePlanAgainMount(purpose, mount) {
    const form = currentForm();
    if (form === null || !form.canPlanAgain || form.attempt !== null) return;
    form.planAgainMounts[purpose] = mount;
    form.revision += 1;
    renderTasks();
  }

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
    editLocation, validateLocation, pickLocation, chooseRecentLocation, chooseRecentPair, applyPreset,
    editMode, editOption, addFilter, removeFilter, chooseMount, choosePlanAgainMount, admitBatchRow,
    startCurrentPlan: () => startCurrent("sync-plan"),
    startCurrentInventory: () => startCurrent("inventory"),
    canStartPlanAgain, startPlanAgain, planAgainFromReview, startBatchChild, forgetPlan,
  };
}
