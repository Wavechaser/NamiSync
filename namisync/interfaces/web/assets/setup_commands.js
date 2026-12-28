import {
  admitLocation, editSetup, pickFolder, planAgain, prepareSetup, probeRecentPairs, readVolumes,
  getStorageWindow, openStorageView, startStorage, updateStorageView,
  commitAdoption, comparisonBlocker, getComparisonDetail, getComparisonWindow, openComparisonView, reviewAdoption, updateComparisonView,
  openSavedTask, readSetup, replaceTask, startComparison, startInventory, startPlan, StartPlanUncertainError, TaskCreateUncertainError,
} from "./bridge.js";
import { cause } from "./causes.js";
import {
  closeHoldsReview, executionSaveUncertain, inventoryAction, planCommand, predecessor, replacement, startRecovery,
  canOpenSavedTask, drainUnavailable, isBrowseScan, sessionReleased, sessionState as taskSessionState, stopAttempt,
} from "./task_record.js";
import { keptNotice, restartOffers, restoredGuidance, startAgainNotice, stopTarget } from "./task_status.js";
import { checkableOutcome, fixedOutcome, FULL_RAIL_REFUSALS, START_ADMISSION_REFUSALS, taskStartFailureMessage } from "./task_commands.js";

const TASK_START_REFUSED = cause("task_start_refused");
const REPLACE_REFUSED = cause("replace_refused");

// The form rows whose folder choice a start refusal names as lapsed; only
// Create plan and Create inventory send folder choices.
function changedChoice(code) {
  return code === "source_choice_changed" || code === "target_choice_changed" || code === "inventory_choice_changed";
}

function lapsedChoiceRows(code, kind) {
  if (code === "source_choice_unavailable") return ["source"];
  if (code === "target_choice_unavailable") return ["target"];
  if (code === "slot_unavailable") return kind === "inventory" ? ["source"] : ["source", "target"];
  return [];
}

// What a queued pair says when its admission or its start was refused.
function pairRefusal(error) {
  if (changedChoice(error?.code)) return cause(error.code);
  const lapsed = lapsedChoiceRows(error?.code, "sync-plan");
  return lapsed.length > 0 ? lapsedChoiceCause(lapsed, "sync-plan")
    : taskStartFailureMessage(error, "batch_pair_refused");
}

function lapsedChoiceCause(rowNames, kind) {
  return cause(kind === "inventory" ? "folder_choice_unavailable"
    : rowNames.length === 2 ? "slot_unavailable" : `${rowNames[0]}_choice_unavailable`);
}

export function createSetupCommands({
  tasks, nav, currentTask, selectTask, renderTasks, refreshTasks, adoptTaskStart,
  createTaskShell, currentBlankTask, removalToken, reconcileCreation, bulkControlRunning,
  currentReviewTask, retainedReviewTask, renewReviewAction, listedSessionStale,
  capacity, capacityRefusal, clearFullRail, freeTaskSlot, renewTaskList, confirmReplacement, stopBrowseScan,
}) {
  let defaultSetup = null;
  let defaultRead = null;
  let recentPairAvailability = Object.create(null);
  let recentPairProbeRunning = false;
  let recentPairProbePending = false;
  // halted: the run Pause all stopped, kept until Resume all restarts it. The page
  // has one batch at a time, running or halted.
  const batch = { rows: [], running: null, halted: null };
  let pendingPair = null;
  const addingPair = form => pendingPair?.form === form && pendingPair.revision === form.revision;
  const batchRunning = () => batch.running !== null;

  const batchFull = () => batch.rows.length >= 48;
  const batchUnknown = id => batch.rows.some(row => row.originTaskId === id && row.state === "unknown");

  // A pair whose task is not being created yet.
  const unsentRow = (row) => row?.state === "queued"
    || (row?.state === "submitting" && row.stage === "preparing");

  const hasUnsent = (run) => run.rows.some((row) => batch.rows.includes(row) && unsentRow(row));

  // The halted run while it still has pairs to create, else null. An origin whose
  // Close is unknown for good can never go on, so its run holds no other batch.
  function haltedBatch() {
    const run = batch.halted;
    return run !== null && hasUnsent(run)
      && tasks.get(run.originTaskId)?.attempts.close?.state !== "uncertain" ? run : null;
  }

  // Stop the running batch before its next pair; answers whether this call did. It
  // is false for a batch already halted too, so false does not mean there is none.
  // An immediate fact of this page: only resumeBatch ends it, never a reply.
  function haltBatch() {
    if (!batchControl().pause) return false;
    batch.halted = batch.running;
    return true;
  }

  // Desktop exit asks about all origins. Halting keeps pairs in preparation unsent,
  // but a child already being created still gets its one start attempt.
  function closeBatch() {
    const adding = pendingPair !== null;
    pendingPair = null;
    if (haltBatch() || adding) renderTasks();
    if (batchControl().creating) return -1;
    let count = 0;
    for (const row of batch.rows) {
      if (row.state === "created") continue;
      // A lost Create reply could leave only a blank task. A lost Start
      // reply needs the task list to establish that its plan was admitted.
      if (row.state === "unknown" && row.stage === "starting") {
        if (tasks.get(row.taskId)?.snapshot.taskKind === "sync-plan") continue;
        return -2;
      }
      count += 1;
    }
    return count;
  }

  // Continue the halted batch from its own task; answers whether it does. A run
  // still finishing the pair it had started goes on to the next one.
  function resumeBatch() {
    const run = haltedBatch();
    if (run === null || !canRunBatch(tasks.get(run.originTaskId))) return false;
    batch.halted = null;
    // The host checks the original choices at start. A new lookup by letter
    // could silently substitute a different drive after a pause.
    if (!batchRunning()) void startPairBatch(tasks.get(run.originTaskId));
    return true;
  }

  // What Pause all and Resume all can do to the batch now, whether it is halted, and
  // whether a pair's task is being created, which no halt stops.
  function batchControl() {
    const run = haltedBatch();
    return Object.freeze({
      pause: batchRunning() && batch.halted !== batch.running && hasUnsent(batch.running),
      resume: run !== null && canRunBatch(tasks.get(run.originTaskId)),
      halted: run !== null,
      creating: batch.running?.row?.state === "submitting" && !unsentRow(batch.running.row),
    });
  }

  // What a task's page says of the halted batch, or null: its own task always,
  // another only while its own pairs wait for it. Resume all is named while usable.
  function batchPausedMessage(id) {
    const run = haltedBatch();
    if (run === null) return null;
    const resume = batchControl().resume && !bulkControlRunning();
    if (run.originTaskId === id) return cause("batch_paused", { resume });
    return batch.rows.some((row) => row.originTaskId === id && row.state === "queued")
      ? cause("batch_paused_elsewhere", { origin: tasks.get(run.originTaskId)?.label ?? null, resume }) : null;
  }

  function batchCheck(id) {
    const row = batch.running?.originTaskId === id ? batch.running.row : null;
    return row?.state === "submitting" && checkableOutcome(row.recovery) && !row.recovery.checking
      ? row.recovery : null;
  }

  // Edit setup (M2-B9a): the one unsaved draft of a started task's Setup. The
  // host's record fills it once, its folders found afresh; the edits live only
  // in its form, and the draft ends with the page that shows it, however the
  // user leaves. The task's own form, session and review are never touched. A
  // draft sent to replace the task is an attempt of that task, not the draft's.
  let draft = null;
  const openDraft = () => draft !== null && draft.view === nav.view.token ? draft : null;
  const formOf = (task) => openDraft()?.task === task ? draft.form : task.attempts.start.form;

  function canEditSetup(task) {
    const form = task.attempts.start.form;
    const action = inventoryAction(task);
    return restartOffers(task).editSetup && form.attempt === null && !closeHoldsReview(task) && !listedSessionStale(task)
      && planCommand(task) === null && !action?.pending && !action?.accepted && replacedBy(task) === null;
  }

  // The listed task that replaced this one, or null. The host replaces a task once.
  function replacedBy(task) {
    for (const value of tasks.values()) if (predecessor(value)?.task_id === task.id) return value;
    return null;
  }

  function draftForm(task, snapshot, fields) {
    const form = Object.assign(createForm(
      { source: null, target: null, root: null, plan_again: null, ...snapshot, setup_state: "frozen" },
      defaultSetup?.recents ?? { sources: [], targets: [], pairs: [] },
    ), { draft: true, artifactReady: false, canPlanAgain: false }, fields);
    return Object.defineProperty(form, "attempt", { get: () => replacement(task) });
  }

  async function openSetupDraft(task, returnFocus = null) {
    if (currentTask() !== task || nav.location.page !== "task" || !canEditSetup(task)) return;
    // Shown as the task has it, and locked, until its folders are found.
    const { setup } = task.attempts.start.form;
    task.causes.startMessage = null;
    nav.go({ page: "draft" });
    const opened = draft = { task, returnFocus, view: nav.view.token,
      form: draftForm(task, { ...setup, plan_again: null }, { editable: false, actionMessage: cause("setup_draft_opening") }) };
    renderTasks();
    void loadDefaultSetup();
    const say = (code) => {
      if (openDraft() !== opened) return;
      opened.form.actionMessage = cause(code);
      renderTasks();
    };
    let result;
    try {
      result = await editSetup(task.id, () => say("setup_draft_pending"));
    } catch (_error) {
      say("setup_draft_unavailable");
      return;
    }
    if (openDraft() !== opened) return;
    const form = draftForm(task, { task_kind: result.task_kind, options: result.options }, { editable: true });
    acceptLocation(form.source, result.source ?? result.root);
    if (result.target !== null) acceptLocation(form.target, result.target);
    opened.form = form;
    renderTasks();
  }

  // Back: the task returns as it does from any other page.
  function closeSetupDraft() {
    const closed = openDraft();
    if (closed === null) return;
    selectTask(closed.task.id);
    closed.returnFocus?.focus();
  }

  function setupDraft() {
    const { task, form } = openDraft();
    return { form, view: setupView(task, form) };
  }

  // A draft can open before the host has released its task's session, and start only after.
  const canRestartSaved = task => ["ready", "interrupted"].includes(task?.snapshot.restoreState);
  const startWaits = (task, form) => form.draft === true && !canRestartSaved(task) && !sessionReleased(task);

  function setupView(task, form = task.attempts.start.form) {
    const syncBatchOwner = form.editable && !form.draft && form.mode === "sync-plan";
    const originPending = syncBatchOwner && originHasPendingBatch(task.id);
    const batchBlockReason = batchTaskBlockReason(task.id);
    const restored = !form.draft && task.snapshot.restoreState != null && task.snapshot.restoreState !== "check";
    const replaced = (restored || isBrowseScan(form.setup.task_kind)) && replacedBy(task) !== null;
    return Object.freeze({
      replaced,
      restored: restored ? {
        opening: canOpenSavedTask(task),
        guidance: restoredGuidance(task, replaced),
        offered: canRestartSaved(task) && !replaced,
        interrupted: task.snapshot.restoreState === "interrupted",
        canEdit: canEditSetup(task),
        canStart: canRetry(task),
        kept: keptNotice(task, tasks),
      } : null,
      sessionState: taskSessionState(task),
      browseBlock: browseBlock(task),
      startRecovery: startRecovery(task),
      startNotice: !restored && replacement(task) === null && form.mode !== "browse" ? null : startAgainNotice(task),
      startWaits: startWaits(task, form),
      recentPairAvailability,
      batchRunning: batchRunning(),
      addingPair: addingPair(form),
      canCheckBatch: syncBatchOwner && batchCheck(task.id) !== null,
      batch: syncBatchOwner
        ? batch.rows.filter((row) => row.originTaskId === task.id)
        : [],
      batchFull: syncBatchOwner && batchFull(),
      batchUnknown: syncBatchOwner && batchUnknown(task.id),
      batchHalted: syncBatchOwner && haltedBatch() !== null,
      modeLocked: haltedBatch()?.originTaskId === task.id,
      originPending,
      batchPending: originPending || batchBlockReason !== null,
      batchMessage: syncBatchOwner ? batchTaskStartMessage(task.id) ?? batchPausedMessage(task.id)
        : batchBlockReason === null ? null
          : batchTaskStartMessage(task.id)
            ?? cause("batch_return_to_sync"),
      closePending: closeHoldsReview(task) || fixedOutcome(startRecovery(task)) || Boolean(form.browse?.adopting),
    });
  }

  function cloneOptions(options) {
    return {
      filters: [...options.filters],
      deletion_policy: options.deletion_policy,
      trash_on_update: options.trash_on_update,
      preservation: { ...options.preservation },
      propagate_source_casing: options.propagate_source_casing,
      verify_after_execute: options.verify_after_execute,
    };
  }

  function cloneCandidate(candidate) {
    return candidate === null ? null : { ...candidate };
  }

  function cloneLocation(location) {
    return location === null ? null : {
      ...location,
      candidates: [...location.candidates],
    };
  }

  function snapshotLocationRow(row) {
    return {
      text: row.text,
      location: cloneLocation(row.location),
      candidate: cloneCandidate(row.candidate),
      continuationId: row.continuationId,
      mountIndex: row.mountIndex,
      revision: row.revision,
      admissionRevision: row.admissionRevision,
      pending: false,
      admissionPromise: null,
    };
  }

  // A frozen snapshot's folders are shown and never sent again, so no form starts
  // with a candidate.
  function createForm(snapshot, recents) {
    const root = (value) => ({
      text: value?.display ?? "",
      location: value === null ? null : {
        purpose: null,
        state: "resolved",
        choice_id: null,
        continuation_id: null,
        detail: null,
      },
      candidate: null,
      continuationId: null,
      mountIndex: null,
      revision: 0,
      admissionRevision: 0,
      pending: false,
      admissionPromise: null,
    });
    const inventory = snapshot.task_kind === "inventory";
    const comparison = snapshot.task_kind === "comparison";
    const storage = snapshot.task_kind === "storage";
    return {
      setup: { ...snapshot, recents },
      options: snapshot.options === null ? null : cloneOptions(snapshot.options),
      source: root(inventory ? snapshot.root : snapshot.source),
      target: root(snapshot.target),
      editable: snapshot.setup_state === "default" && snapshot.task_kind === null,
      mode: comparison || storage ? "browse" : inventory ? "inventory" : "sync-plan",
      browse: { a: comparison ? snapshot.source.display : "", b: comparison ? snapshot.target.display : "",
        record: comparison && snapshot.record, storage: storage ? snapshot.root.display : "",
        home: !comparison && !storage, actionMessage: null },
      revision: 0,
      attempt: null,
      actionMessage: null,
      // Open in Setup's note: { message, revision }, shown while the form is at that revision.
      origin: null,
      artifactReady: snapshot.setup_state === "frozen" && snapshot.task_kind === "sync-plan"
        && snapshot.plan_again !== null,
      canPlanAgain: snapshot.plan_again !== null,
      planAgainMounts: { source: null, target: null },
    };
  }

  // A replacement gets the other card's draft, never the previous snapshot or navigation.
  const browseDrafts = new WeakMap();

  async function loadTaskSetup(task) {
    if (task === undefined || tasks.get(task.id) !== task) return;
    // Browse submissions are immutable. A replacement gets its own task.
    if (isBrowseScan(task.attempts.start.form?.setup.task_kind)) return;
    const revision = task.attempts.start.setupRead.renew();
    try {
      const result = await readSetup(task.id);
      if (tasks.get(task.id) !== task || task.attempts.start.setupRead.token !== revision) return;
      const recovered = task.causes.error?.code === "setup_unreadable";
      if (recovered) task.causes.error = null;
      const retained = task.attempts.start.form;
      if (retained?.attempt != null) {
        if (recovered) renderTasks();
        return;
      }
      if (
        retained !== null && retained.editable &&
        result.snapshot.setup_state === "default" && result.snapshot.task_kind === null
      ) {
        retained.setup = { ...result.snapshot, recents: retained.setup.recents };
        retained.canPlanAgain = result.snapshot.plan_again !== null;
        task.attempts.start.form = retained;
      } else {
        task.attempts.start.form = createForm(
          result.snapshot,
          defaultSetup?.recents ?? { sources: [], targets: [], pairs: [] },
        );
      }
      const draft = browseDrafts.get(task) ?? retained?.browse;
      if (isBrowseScan(result.snapshot.task_kind) && draft) {
        const {a, b, record, storage} = draft;
        Object.assign(task.attempts.start.form.browse, result.snapshot.task_kind === "storage" ? {a, b, record} : {storage});
        browseDrafts.delete(task);
      }
      applyEntry(task);
      renderTasks();
    } catch (_error) {
      if (tasks.get(task.id) === task && task.attempts.start.setupRead.token === revision) {
        task.causes.error ??= cause("setup_unreadable");
        renderTasks();
      }
    }
  }

  function samePair(a, b) {
    return a.mapping_id === b.mapping_id && a.source.location_id === b.source.location_id
      && a.target.location_id === b.target.location_id && a.source.ledger_instance === b.source.ledger_instance;
  }

  // Read again after a ledger restore too (M2-B3b, M2-B22). A choice already made from
  // the recents read before it needs no clearing: it names the ledger it came
  // from, and using it is refused (lapseChoice).
  async function loadDefaultSetup() {
    const read = {};
    defaultRead = read;
    try {
      const result = await readSetup();
      if (read !== defaultRead) return;
      const previous = defaultSetup?.recents.pairs ?? [];
      defaultSetup = result;
      for (const task of tasks.values()) {
        if (task.attempts.start.form === null && task.snapshot.taskKind === null) {
          void loadTaskSetup(task);
        } else if (task.attempts.start.form?.editable) {
          task.attempts.start.form.setup = { ...task.attempts.start.form.setup, recents: defaultSetup.recents };
        }
      }
      const editing = openDraft()?.form;
      if (editing) editing.setup = { ...editing.setup, recents: defaultSetup.recents };
      const pairs = result.recents.pairs;
      if (pairs.some(pair => !previous.some(old => samePair(pair, old)))) refreshRecentPairs();
      else {
        // An unchanged or shorter list can still use the probe in flight.
        for (const old of previous) {
          if (!pairs.some(pair => samePair(pair, old))) delete recentPairAvailability[old.mapping_id];
        }
        renderTasks();
      }
    } catch (_error) {
      // Task-specific reads retain the existing action-guiding error path.
    }
  }

  function refreshRecentPairs() {
    recentPairAvailability = Object.create(null);
    for (const pair of defaultSetup?.recents.pairs ?? []) {
      recentPairAvailability[pair.mapping_id] = { source: "checking", target: "checking" };
    }
    renderTasks();
    recentPairProbePending = true;
    void runRecentPairProbe();
  }

  async function runRecentPairProbe() {
    if (recentPairProbeRunning || !recentPairProbePending) return;
    recentPairProbePending = false;
    const recents = defaultSetup?.recents;
    if (recents === undefined || recents.pairs.length === 0) return;
    recentPairProbeRunning = true;
    const availability = recentPairAvailability;
    const current = () => availability === recentPairAvailability;
    try {
      const result = await probeRecentPairs();
      if (!current()) return;
      for (const pair of defaultSetup.recents.pairs) {
        // Ids name the listed folders only in the ledger the list was read from.
        const observed = result.ledger_instance === pair.source.ledger_instance
          ? result.pairs.find((item) => item.mapping_id === pair.mapping_id
            && item.source_id === pair.source.location_id && item.target_id === pair.target.location_id)
          : undefined;
        const endpointState = (state) => state === "resolved" ? "online"
          : state === "offline" || state === "missing" ? "offline"
            : state === undefined ? "unknown" : "unavailable";
        recentPairAvailability[pair.mapping_id] = {
          source: endpointState(observed?.source_state),
          target: endpointState(observed?.target_state),
        };
      }
      // Another process replaced the ledger: nothing listed can be chosen, so read the list again.
      if (recents.pairs[0].source.ledger_instance !== result.ledger_instance) void loadDefaultSetup();
    } catch (_error) {
      if (current()) {
        for (const pair of defaultSetup.recents.pairs) {
          recentPairAvailability[pair.mapping_id] = { source: "unknown", target: "unknown" };
        }
      }
    } finally {
      recentPairProbeRunning = false;
      if (current()) renderTasks();
      if (recentPairProbePending) void runRecentPairProbe();
    }
  }

  function currentForm() {
    const task = currentTask();
    return task === null ? null : formOf(task);
  }

  function formIsEditable(form) {
    return form !== null && form.editable && form.attempt === null;
  }

  function originHasPendingBatch(taskId) {
    return batch.rows.some((row) => row.originTaskId === taskId
      && ["queued", "submitting", "unknown"].includes(row.state));
  }

  function admittingRow(taskId) {
    const run = batch.running;
    return run?.originTaskId === taskId && run.row?.stage === "preparing" ? run.row : null;
  }

  function prepareBatchClose(taskId) {
    const row = admittingRow(taskId);
    if (row === null) return;
    batch.rows = batch.rows.filter(value => value !== row);
    batch.running.cancelled = true;
    row.abandonAdmission?.();
  }

  // Only their origin's page shows its pairs, so they go with it. One whose own
  // task has a start outstanding still holds that task's Close.
  function removeBatchOrigin(taskId) {
    batch.rows = batch.rows.filter((row) => row.originTaskId !== taskId
      || (row.taskId !== null && ["submitting", "unknown"].includes(row.state)));
  }

  function batchTaskBlockReason(taskId) {
    const pendingFolderRow = admittingRow(taskId);
    if (batch.running?.originTaskId === taskId && pendingFolderRow === null) {
      return cause("close_batch_active");
    }
    const retained = batch.rows.find((row) => ["submitting", "unknown"].includes(row.state)
      && row !== pendingFolderRow && (row.originTaskId === taskId || row.taskId === taskId));
    return retained === undefined
      ? null
      : cause("close_batch_pair");
  }

  // What the pairs naming a task, as their origin or their child, still have open:
  // an unknown outcome, a start being made, or pairs not sent yet, which hold no Close.
  function batchTaskState(taskId) {
    const states = batch.rows.filter((row) => row.originTaskId === taskId || row.taskId === taskId)
      .map((row) => row.state);
    if (batch.running?.originTaskId === taskId) states.push("submitting");
    return ["unknown", "submitting", "queued"].find((state) => states.includes(state)) ?? null;
  }

  function batchTaskStartMessage(taskId) {
    const row = batch.rows.find((value) => ["submitting", "unknown"].includes(value.state)
      && value.taskId === taskId && value.originTaskId !== taskId);
    if (row !== undefined) {
      const origin = tasks.get(row.originTaskId);
      return cause("batch_elsewhere", { origin: origin?.label ?? null });
    }
    return null;
  }

  async function addCurrentPair() {
    const task = currentTask();
    const form = task?.attempts.start.form ?? null;
    const eligible = () => task !== null && currentForm() === form && formIsEditable(form)
      && !closeHoldsReview(task) && !fixedOutcome(startRecovery(task))
      && form.mode === "sync-plan" && !form.draft && form.options !== null
      && !batchRunning() && !batchUnknown(task.id) && !batchFull();
    if (!eligible() || addingPair(form)) return;
    const names = ["source", "target"];
    if (names.some(name => !form[name].text || (form[name].pending && !form[name].admissionPromise))
        || refuseLapsedRows(form, names, "sync-plan")) return;
    if (names.some(name => !resolvedChoice(form[name], name))) {
      const attempt = { form, revision: form.revision };
      pendingPair = attempt;
      renderTasks();
      await Promise.allSettled(names.map(name => resolvedChoice(form[name], name)
        ?? admitRow(task, form, name)));
      if (pendingPair !== attempt) return;
      pendingPair = null;
      renderTasks();
      if (!eligible() || form.revision !== attempt.revision || names.some(name => !resolvedChoice(form[name], name))) return;
    }
    batch.rows.push({
      originTaskId: task.id,
      source: snapshotLocationRow(form.source),
      target: snapshotLocationRow(form.target),
      state: "queued",
      stage: null,
      recovery: null,
      taskId: null,
      options: cloneOptions(form.options),
      snapshot: null,
      recents: null,
      message: cause("batch_ready"),
    });
    renderTasks();
  }

  function removeBatchRow(row) {
    if (!unsentRow(row)) return;
    const index = batch.rows.indexOf(row);
    if (index < 0 || row.originTaskId !== nav.location.taskId) return;
    batch.rows.splice(index, 1);
    row.abandonAdmission?.();
    renderTasks();
  }

  function clearBatchResults() {
    if (nav.location.taskId === null) return;
    batch.rows = batch.rows.filter((row) => row.originTaskId !== nav.location.taskId
      || !["created", "refused", "stopped"].includes(row.state));
    renderTasks();
  }

  function installBatchForm(task, row) {
    row.taskId = task.id;
    task.attempts.start.form = createForm(row.snapshot, row.recents);
    task.attempts.start.form.source = snapshotLocationRow(row.source);
    task.attempts.start.form.target = snapshotLocationRow(row.target);
    task.attempts.start.form.options = cloneOptions(row.options);
  }

  async function startBatchRow(row, context) {
    let requestToken = null;
    try {
      row.state = "submitting";
      row.stage = "preparing";
      row.message = cause("batch_preparing");
      const abandoned = new Promise(resolve => { row.abandonAdmission = () => resolve(null); });
      renderTasks();
      let options;
      try { options = await Promise.race([prepareSetup(cloneOptions(row.options)), abandoned]); }
      finally { row.abandonAdmission = null; }
      if (!context.contains(row)) return;
      if (!context.canSubmit() || context.halted()) {
        Object.assign(row, { state: "queued", stage: null, message: cause("batch_ready") });
        return;
      }
      row.options = cloneOptions(options);
      row.snapshot = context.snapshot;
      row.recents = context.recents;
      row.stage = "creating";
      row.message = cause("batch_creating_task");
      renderTasks();
      requestToken = capacity();
      const task = await createTaskShell((recovery) => {
        if (row.state === "submitting") {
          row.recovery = recovery;
          renderTasks();
        }
      });
      row.recovery = null;
      const form = task?.attempts.start.form;
      if (!currentBlankTask(task) || (form && (!formIsEditable(form) || form.revision !== 0))) {
        row.state = "stopped";
        row.message = cause("batch_child_changed");
        return;
      }
      installBatchForm(task, row);
      if (!context.canSubmit()) {
        row.state = "stopped";
        row.message = cause("batch_blank_retained");
        void refreshTasks();
        return;
      }
      await startBatchChild(task, row);
    } catch (error) {
      if (error instanceof TaskCreateUncertainError) {
        row.state = "unknown";
        row.message = null;
      } else {
        const fallback = cause("batch_pair_refused");
        row.state = "refused";
        row.recovery = null;
        row.message = FULL_RAIL_REFUSALS.has(error?.code)
          ? capacityRefusal(error, requestToken, fallback)
          : pairRefusal(error);
      }
    }
  }

  function canRunBatch(task) {
    const form = task?.attempts.start.form ?? null;
    return form !== null && !closeHoldsReview(task) && !fixedOutcome(startRecovery(task))
      && formIsEditable(form) && form.mode === "sync-plan";
  }

  // Create batch, on the current task: also Check for the pair being created.
  async function createPairBatch() {
    const task = currentTask();
    if (batchRunning()) {
      if (task !== null) await batchCheck(task.id)?.check();
      return;
    }
    if (task === null || haltedBatch() !== null || batchUnknown(task.id)) return;
    await startPairBatch(task);
  }

  // task: the batch's origin, which need not be the current task.
  async function startPairBatch(task) {
    if (!canRunBatch(task)) return;
    const { form } = task.attempts.start;
    const rows = batch.rows.filter((row) => row.originTaskId === task.id
      && row.state === "queued");
    if (rows.length === 0 || rows.some(row => row.options === null)) return;
    const owner = { originTaskId: task.id, rows, cancelled: false };
    const context = {
      snapshot: form.setup,
      recents: defaultSetup?.recents ?? form.setup.recents,
      contains: (row) => batch.rows.includes(row),
      canSubmit: () => !owner.cancelled
        && tasks.get(task.id) === task && !closeHoldsReview(task) && !fixedOutcome(startRecovery(task)),
      halted: () => batch.halted === owner,
    };
    batch.running = owner;
    // The note says nothing was started, which ends here.
    if (form.actionMessage?.code === "folder_check_canceled") form.actionMessage = null;
    renderTasks();
    try {
      for (const row of rows) {
        if (owner.cancelled || context.halted()) break;
        if (!batch.rows.includes(row)) continue;
        if (row.state !== "queued") continue;
        owner.row = row;
        await startBatchRow(row, context);
        renderTasks();
      }
    } finally {
      batch.running = null;
      renderTasks();
    }
    try { await refreshTasks(); } catch (_error) {
      // Each admitted child already retains its identity and current task drain.
    }
  }

  let pickerPending = false;

  function locationPurpose(form, rowName) {
    return rowName === "source" && form.mode === "inventory" ? "inventory" : rowName;
  }

  function clearLocationChoice(row) {
    row.changed = null;
    row.location = null;
    row.continuationId = null;
    row.mountIndex = null;
    row.admissionRevision += 1;
    row.pending = false;
    row.admissionPromise = null;
  }

  function editMode(mode) {
    const form = currentForm();
    if (!formIsEditable(form) || form.draft || !["sync-plan", "inventory", "browse"].includes(mode)
      || form.mode === mode || batchRunning() || closeHoldsReview(currentTask())
      || haltedBatch()?.originTaskId === currentTask().id) return;
    if (mode === "browse") form.browse.from = form.mode;
    form.browse.actionMessage = null;
    const previous = form.mode === "browse" ? form.browse.from : form.mode;
    form.mode = mode;
    form.revision += 1;
    if (mode !== "browse" && mode !== previous) {
      form.source.revision += 1;
      const changed = form.source.changed;
      clearLocationChoice(form.source);
      if (changed) form.source.changed = mode === "inventory" ? "inventory_choice_changed" : "source_choice_changed";
    }
    form.actionMessage = null;
    renderTasks();
  }

  function browseEditable(form) {
    return form?.mode === "browse" && form.attempt === null && !closeHoldsReview(currentTask()) && !batchRunning();
  }

  function browseHome(home) {
    const form = currentForm();
    if (!isBrowseScan(form?.setup.task_kind) || form.browse.adopting) return;
    form.browse.home = home;
    form.revision += 1;
    renderTasks();
  }

  function swapBrowse() {
    const form = currentForm();
    if (!browseEditable(form)) return;
    const {a, b} = form.browse;
    form.browse.b = a;
    editBrowse("a", b);
  }

  function compare(rescan = false) {
    const form = currentForm();
    const {a, b, record} = rescan
      ? {a: form.setup.source.display, b: form.setup.target.display, record: form.setup.record}
      : form.browse;
    if (a && b) return submitBrowse({kind:"comparison", a, b, record});
  }

  function scanStorage(path = currentForm().browse.storage) {
    if (path) return submitBrowse({kind:"storage", path});
  }

  function startBrowse(task, sessionId, scan, delayed) {
    return scan.kind === "storage" ? startStorage(task.id, sessionId, scan.path, delayed)
      : startComparison(task.id, sessionId, scan.a, scan.b, scan.record, delayed);
  }

  // A held scan may never release if its Cancel fails or cannot be sent.
  // Keep the draft editable until a replacement can own the stop or follow it.
  function browseBlock(task) {
    if (!isBrowseScan(task.snapshot.taskKind) || taskSessionState(task) !== "active") return null;
    if (drainUnavailable(task)) return cause("task_updates_stopped");
    const stop = stopAttempt(task);
    return stop?.pending && !stop.superseded ? cause("browse_cancel_pending") : null;
  }

  async function submitBrowse(scan, task = currentTask()) {
    const form = task === null ? null : formOf(task);
    if (form?.mode !== "browse" || form.browse.adopting) return;
    if (form.attempt !== null) return retryFormAttempt(form, form.attempt.kind);
    if (blocked(task, scan.kind)) return;
    form.browse.actionMessage = null;
    if (task.snapshot.taskKind === null) {
      const attempt = beginFormAttempt(task, form, scan.kind);
      if (attempt) await dispatchFormAttempt(task, form, attempt, delayed => startBrowse(task, null, scan, delayed));
      return;
    }
    if (!isBrowseScan(task.snapshot.taskKind) || replacedBy(task) !== null
        || task.snapshot.restoreState === "close-only" || browseBlock(task)) return;
    const cancel = stopTarget(task)?.canStop;
    const attempt = beginFormAttempt(task, form, "replace");
    if (!attempt) return;
    attempt.scan = scan;
    attempt.view = nav.view.token;
    if (!canRestartSaved(task) && !sessionReleased(task)) {
      attempt.waiting = attempt.dispatched = true;
      renderTasks();
      if (cancel) {
        await stopBrowseScan(task);
        if (currentFormAttempt(task, form, attempt) && task.attempts.stop?.refusal && attempt.waiting) {
          form.attempt = null;
          form.browse.actionMessage = task.attempts.stop.refusal;
          renderTasks();
        }
      }
      return;
    }
    await sendReplacement(task, attempt, null, null);
  }

  function resumeBrowseScan(task) {
    const attempt = replacement(task);
    if (attempt?.waiting && sessionReleased(task) && !closeHoldsReview(task)) {
      attempt.waiting = false;
      void sendReplacement(task, attempt, null, null);
    }
  }

  function editBrowse(name, text) {
    const form = currentForm();
    if (!browseEditable(form)) return;
    form.browse[name] = text;
    form.revision += 1;
    form.browse.actionMessage = null;
    const causes = currentTask().causes;
    const code = causes.startMessage?.code;
    if (name !== "storage" && (code === "comparison_database_overlap" || code === "comparison_unavailable")) {
      causes.startMessage = null;
    }
    renderTasks();
  }

  function dropRefusal(result) {
    return cause(result === false ? "drop_file" : "drop_folder");
  }

  async function pickBrowse(name, files) {
    const form = currentForm();
    if (pickerPending || !browseEditable(form)) return;
    const view = nav.view.token;
    const revision = form.revision;
    const current = () => nav.view.token === view && currentForm() === form && form.revision === revision
      && browseEditable(form);
    pickerPending = true;
    try {
      const path = await pickFolder("browse", files);
      if (!current()) return;
      if (typeof path === "string") editBrowse(name, path);
      else if (files) {
        form.browse.actionMessage = dropRefusal(path);
        renderTasks();
      }
    } catch {
      if (current()) {
        form.browse.actionMessage = cause("folder_unconfirmed");
        renderTasks();
      }
    } finally {
      pickerPending = false;
    }
  }

  // Typed text: a literal path to check, never a choice.
  function typeLocation(row, text) {
    row.text = text;
    clearLocationChoice(row);
    row.candidate = text ? { kind: "literal_path", path: text, selected_mount: null } : null;
    row.revision += 1;
  }

  function editLocation(purpose, text) {
    const form = currentForm();
    if (!formIsEditable(form)) return;
    typeLocation(form[purpose], text);
    form.revision += 1;
    form.actionMessage = null;
    renderTasks();
  }

  // History's Open in Setup (M2-B6 O3): a sync run's recorded folders for a new
  // task, held until its default Setup is read. They are entered as typed text
  // and checked as a paste is, so ordinary admission alone decides them; the
  // options stay the defaults that read gave. Nothing else of the run is used.
  const entries = new WeakMap();

  function enterFolders(task, entry) {
    entries.set(task, entry);
    return loadTaskSetup(task);
  }

  // Only an untouched editable form takes the entry. A list read can show
  // the task before create answers. Never overwrite an edit or scan it.
  function applyEntry(task) {
    const entry = entries.get(task);
    const form = task.attempts.start.form;
    if (entry === undefined || form === null) return;
    entries.delete(task);
    if (!formIsEditable(form) || form.revision !== 0) return;
    if (entry.storage) {
      form.mode = "browse";
      form.browse.storage = entry.storage;
      form.revision += 1;
      if (batchRunning()) form.browse.actionMessage = cause("storage_after_batch");
      else void submitBrowse({kind:"storage", path:entry.storage}, task);
      return;
    }
    typeLocation(form.source, entry.source);
    typeLocation(form.target, entry.target);
    form.revision += 1;
    if (entry.browse) {
      form.origin = {message: cause("setup_from_browse"), revision: form.revision};
      return;
    }
    form.origin = { message: cause("setup_from_history", { when: entry.when }), revision: form.revision };
    for (const rowName of ["source", "target"]) admitRow(task, form, rowName)?.catch(() => {});
  }

  function acceptLocation(row, result) {
    row.changed = null;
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
    return () => tasks.get(task.id) === task && formOf(task) === form
      && row.revision === revision && row.admissionRevision === admission;
  }

  function admitRow(task, form, rowName, purpose = rowName) {
    const row = form[rowName];
    if (row.admissionPromise !== null) return row.admissionPromise;
    if (!row.text || row.candidate === null || row.pending) return null;
    const candidate = row.candidate;
    const current = beginAdmission(task, form, row);
    let notice;
    row.admissionPromise = (async () => {
      try {
        const result = await Promise.resolve().then(() => admitLocation(purpose, candidate, () => {
          if (!current()) return;
          notice = cause("folder_pending");
          form.actionMessage = notice;
          renderTasks();
        }));
        if (!current()) return null;
        acceptLocation(row, result);
        return result;
      } catch (error) {
        if (current() && !lapseChoice(form, rowName, error)) form.actionMessage = cause("folder_unconfirmed_review");
        throw error;
      } finally {
        if (current()) {
          if (form.actionMessage === notice) form.actionMessage = null;
          row.pending = false;
          row.admissionPromise = null;
          renderTasks();
        }
      }
    })();
    renderTasks();
    return row.admissionPromise;
  }

  // The service no longer takes this choice, however often it is sent: the text
  // stays, and the folder has to be chosen again.
  function lapseChoice(form, rowName, error) {
    if (error?.code !== "slot_unavailable") return false;
    Object.assign(form[rowName], { location: null, candidate: null, continuationId: null, mountIndex: null });
    return refuseLapsedRows(form, form.mode === "inventory" ? ["source"] : ["source", "target"], form.mode);
  }

  async function validateLocation(purpose, explicit = false) {
    const task = currentTask();
    const form = currentForm();
    if (task === null || !formIsEditable(form)) return;
    if (resolvedChoice(form[purpose], locationPurpose(form, purpose)) !== null) return;
    if (form[purpose].changed) {
      if (!explicit || !form[purpose].candidate) return;
      form[purpose].changed = null;
      form.actionMessage = null;
    }
    // admitRow reports the check failure. Only Create needs its rejection.
    await admitRow(task, form, purpose, locationPurpose(form, purpose))?.catch(() => {});
  }

  async function pickLocation(purpose, files) {
    const task = currentTask();
    const form = currentForm();
    if (task === null || !formIsEditable(form) || pickerPending) return;
    pickerPending = true;
    const row = form[purpose];
    const admissionPurpose = locationPurpose(form, purpose);
    const view = nav.view.token;
    const prior = {
      location: row.location,
      candidate: row.candidate,
      continuationId: row.continuationId,
      mountIndex: row.mountIndex,
    };
    row.revision += 1;
    const formRevision = ++form.revision;
    const current = beginAdmission(task, form, row);
    if (!files) {
      row.location = null;
      row.candidate = null;
      row.continuationId = null;
      row.mountIndex = null;
    }
    const applicable = () => current() && form.revision === formRevision
      && (!files || (nav.view.token === view && currentForm() === form && formIsEditable(form)));
    renderTasks();
    try {
      const result = await pickFolder(admissionPurpose, files);
      if (!applicable()) return;
      if (files && !["resolved", "ambiguous"].includes(result?.state)) {
        form.actionMessage = dropRefusal(result);
      } else if (result === null) Object.assign(row, prior);
      else {
        row.candidate = null;
        acceptLocation(row, result);
        row.text = result.display ?? "";
        form.actionMessage = null;
      }
    } catch (_error) {
      if (current() && (!files || applicable())) {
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
    row.candidate = {
      kind: "remembered_location", location_id: recent.location_id,
      ledger_instance: recent.ledger_instance, selected_mount: null,
    };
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

  const setupPageShown = () => nav.location.page === "task" || openDraft() !== null;

  async function chooseRecentPair(pair, origin) {
    const task = currentTask();
    const form = currentForm();
    if (!setupPageShown() || task === null || form !== origin
      || !formIsEditable(form) || form.mode !== "sync-plan" || batchRunning()
      || closeHoldsReview(task) || fixedOutcome(startRecovery(task))) return;
    const current = form.setup.recents.pairs.find(item => samePair(item, pair));
    if (!current) return;
    useRecent(form.source, current.source);
    useRecent(form.target, current.target);
    form.actionMessage = null;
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
    const form = currentForm();
    const mode = application.preset.kind === "sync" ? "sync-plan" : "inventory";
    if (
      !setupPageShown() || task === null || form !== origin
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
    const form = currentForm();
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
    const mount = row.location.candidates[mountIndex];
    const selection = typeof continuationId === "string"
      ? { continuation_id: continuationId, mount_index: mountIndex }
      : { ...candidate, selected_mount: mount };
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
        // Checked again, the folder is found there without asking.
        if (candidate !== null && result.state === "resolved") row.candidate = { ...candidate, selected_mount: mount };
      }
    } catch (error) {
      if (current() && !lapseChoice(form, rowName, error)) {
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

  function choosePlanAgainMount(purpose, mount) {
    const form = currentForm();
    if (form === null || !form.canPlanAgain || form.attempt !== null) return;
    form.planAgainMounts[purpose] = mount;
    form.revision += 1;
    renderTasks();
  }

  function blocked(task, kind) {
    return closeHoldsReview(task) || executionSaveUncertain(task) || fixedOutcome(startRecovery(task)) || batchRunning()
      || (kind !== "inventory" && originHasPendingBatch(task.id)) || batchTaskBlockReason(task.id) !== null;
  }

  // opened: the Edit setup draft a replacement's Setup comes from, or null.
  function beginFormAttempt(task, form, kind, opened = null) {
    if (tasks.get(task.id) !== task || task.attempts.start.form !== form || form.attempt !== null) return null;
    const attempt = { kind, sessionId: task.snapshot.sessionId, running: true, dispatched: false, recovery: null, opened };
    form.attempt = attempt;
    form.actionMessage = null;
    task.causes.startMessage = null;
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

  // A named folder with neither a choice nor a candidate to check again, as a
  // lapsed one is, makes Create say to choose it again.
  function refuseLapsedRows(form, rowNames, kind) {
    const changed = rowNames.find(name => form[name].changed);
    if (changed) {
      form.actionMessage = cause(form[changed].changed);
      renderTasks();
      return true;
    }
    const lapsed = rowNames.filter((rowName) => form[rowName].text
      && form[rowName].location === null && form[rowName].candidate === null);
    if (lapsed.length === 0) return false;
    form.actionMessage = lapsedChoiceCause(lapsed, kind);
    renderTasks();
    return true;
  }

  function onChoiceChanged(form, code) {
    const row = form[code === "target_choice_changed" ? "target" : "source"];
    clearLocationChoice(row);
    row.changed = code;
    form.revision += 1;
    form.actionMessage = cause(code);
    renderTasks();
  }

  // What a form says of its refused start; a lapsed choice is dropped, the edits stay.
  function refuseForm(form, kind, error, requestToken) {
    if (changedChoice(error?.code)) return onChoiceChanged(form, error.code);
    const lapsed = lapsedChoiceRows(error?.code, kind);
    for (const rowName of lapsed) {
      const row = form[rowName];
      clearLocationChoice(row);
      // Typed text is checked again; a remembered folder has to be chosen again.
      if (row.candidate?.kind === "remembered_location") row.candidate = null;
    }
    if (lapsed.length > 0) form.revision += 1;
    form.actionMessage = lapsed.length > 0
      ? lapsedChoiceCause(lapsed, kind)
      : FULL_RAIL_REFUSALS.has(error?.code)
      ? capacityRefusal(error, requestToken, TASK_START_REFUSED, form.draft === true)
      : taskStartFailureMessage(error, "task_start_refused");
  }

  async function dispatchFormAttempt(task, form, attempt, submit) {
    const navigation = nav.view.token;
    const requestToken = capacity();
    const again = attempt.kind === "plan-again";
    const before = again ? removalToken() : null;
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
      if (again && !(error instanceof StartPlanUncertainError) && !FULL_RAIL_REFUSALS.has(error?.code)) freeTaskSlot();
      if (!currentFormAttempt(task, form, attempt)) return;
      if (error instanceof StartPlanUncertainError) {
        attempt.running = false;
        renderTasks();
        if (isBrowseScan(attempt.kind)) await refreshTaskList();
        return;
      }
      form.attempt = null;
      if (isBrowseScan(attempt.kind)) {
        form.browse.actionMessage = taskStartFailureMessage(error, attempt.kind === "storage" ? "storage_refused" : "compare_refused");
        renderTasks();
        return;
      }
      refuseForm(form, attempt.kind, error, requestToken);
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
      const needsList = child ? child.snapshot.planRequestId !== result.request_id : before !== removalToken();
      if (needsList) {
        renderTasks();
        if (!await reconcileCreation() || tasks.get(task.id) !== task
            || tasks.get(result.task_id)?.snapshot.planRequestId !== result.request_id) return;
      } else if (!child) adoptTaskStart(result, "sync-plan");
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

  // Stop before the start is sent: the attempt ends here, so nothing sends it.
  function abandonFolderCheck(task) {
    const form = task.attempts.start.form;
    if (form === null || form.attempt === null || form.attempt.dispatched) return false;
    const { opened } = form.attempt;
    form.attempt = null;
    (opened?.form ?? form).actionMessage = cause("folder_check_canceled");
    renderTasks();
    return true;
  }

  // Leaving a draft whose folders are still being checked cancels its start too.
  function leaveSetupDraft(taskId) {
    const task = tasks.get(taskId);
    if (!task || !openDraft() || replacement(task)?.dispatched !== false) return;
    task.attempts.start.form.attempt = null;
    task.causes.startMessage = cause("folder_check_canceled");
  }

  function canRetry(task) {
    return canEditSetup(task) && !blocked(task, task.snapshot.taskKind)
      && (canRestartSaved(task) || restartOffers(task).retry);
  }

  async function retryTask(task, returnFocus) {
    if (currentTask() !== task || nav.location.page !== "task" || !canRetry(task)) return;
    const attempt = beginFormAttempt(task, task.attempts.start.form, "replace");
    if (attempt !== null) await sendReplacement(task, attempt, null, returnFocus);
  }

  async function checkReplacement(task) {
    if (replacement(task) !== null) await retryFormAttempt(task.attempts.start.form, "replace");
  }

  // Send the host the start that replaces the task: its own Setup's, or that of
  // the draft (attempt.opened) it came from. Only the task list says whether the
  // old task closed, so an answer is followed by a read of it.
  async function sendReplacement(task, attempt, setup, returnFocus, acceptLoss = false) {
    const { form } = task.attempts.start;
    const owned = () => currentFormAttempt(task, form, attempt);
    const requestToken = capacity();
    if (!attempt.scan) attempt.view = nav.view.token;
    attempt.dispatched = true;
    renderTasks();
    let result;
    try {
      const delayed = recovery => {
        if (!owned()) return;
        attempt.recovery = recovery;
        renderTasks();
      };
      const prior = attempt.sessionId ?? task.snapshot.priorSessionId;
      result = attempt.scan
        ? await startBrowse(task, prior, attempt.scan, delayed)
        : await replaceTask(task.id, prior, setup, acceptLoss, delayed);
    } catch (error) {
      const uncertain = error instanceof StartPlanUncertainError;
      if (!uncertain && !FULL_RAIL_REFUSALS.has(error?.code)) freeTaskSlot();
      if (!owned()) return;
      if (uncertain) {
        // The host has finished the command, so the next list says what it did.
        attempt.running = false;
        renderTasks();
        await refreshTaskList();
        return;
      }
      refuseReplacement(task, attempt, error, requestToken);
      if (error?.code === "task_unavailable") await refreshTaskList();
      return;
    }
    if (result.disposition !== undefined) {
      if (owned()) askReplacement(task, attempt, setup, returnFocus);
      return;
    }
    // The list settles the attempt (settleReplacements). Unread, it leaves what
    // the receipt says: a new task, which no list has shown while the attempt stands.
    if (await reconcileCreation(cause("list_unread_replaced"))) {
      if (owned()) form.attempt = null;
      renderTasks();
      return;
    }
    if (!owned()) return;
    adoptTaskStart(result, attempt.scan?.kind ?? task.snapshot.taskKind, undefined, { task_id: task.id, run_token: null, kept: null });
    standAfter(task, tasks.get(result.task_id));
    settleReplacements();
    renderTasks();
  }

  const refreshTaskList = () => {
    renewTaskList();
    return refreshTasks(true).catch(() => {});
  };

  function standAfter(task, child) {
    const ordered = [...tasks.values()].filter((value) => value !== child);
    ordered.splice(ordered.indexOf(task) + 1, 0, child);
    tasks.clear();
    for (const value of ordered) tasks.set(value.id, value);
  }

  // The user is asked where they are: a page they have left asks nothing, and
  // says instead that nothing was started.
  function askReplacement(task, attempt, setup, returnFocus) {
    const { form } = task.attempts.start;
    const owned = () => currentFormAttempt(task, form, attempt);
    const refuse = () => {
      form.attempt = null;
      sayReplacement(task, attempt, cause("replace_unconfirmed", { action: attempt.opened === null ? "Retry" : "Edit setup" }));
      renderTasks();
    };
    // Asked as the reply arrives, and again if the question waits behind another dialog.
    const here = () => {
      if (nav.view.token === attempt.view) return true;
      refuse();
      return false;
    };
    if (!here()) return;
    attempt.confirming = true;
    attempt.recovery = null;
    renderTasks();
    try {
      attempt.dismiss = confirmReplacement({
        destructiveOperationCount: 0,
        returnFocus,
        onTurn: here,
        onCancel: () => {
          if (!owned()) return;
          form.attempt = null;
          renderTasks();
        },
        onConfirm: () => {
          if (!owned()) return;
          attempt.confirming = false;
          void sendReplacement(task, attempt, setup, returnFocus, true);
        },
      });
    } catch (_error) {
      refuse();
    }
  }

  function retireReplacement(task) {
    replacement(task)?.dismiss?.();
  }

  // A start that did not happen says so in its draft while that is open, whose
  // own start tries again, else on the task, as value.
  function sayReplacement(task, { opened }, value) {
    if (opened !== null && openDraft() === opened) opened.form.actionMessage = TASK_START_REFUSED;
    else task.causes.startMessage = value;
  }

  function refuseReplacement(task, attempt, error, requestToken) {
    const { opened } = attempt;
    task.attempts.start.form.attempt = null;
    if (opened !== null && openDraft() === opened) refuseForm(opened.form, opened.form.mode, error, requestToken);
    else {
      const { code } = error ?? {};
      const folders = code === "planning_refused" || changedChoice(code) || lapsedChoiceRows(code, "sync-plan").length > 0;
      task.causes.startMessage = FULL_RAIL_REFUSALS.has(code) ? capacityRefusal(error, requestToken, REPLACE_REFUSED, true)
        : code === "ledger_restored" ? cause("replace_ledger_restored")
        : START_ADMISSION_REFUSALS.has(code) ? cause(code)
        : attempt.scan ? cause(attempt.scan.kind === "storage" ? "storage_refused" : "compare_refused")
        : opened !== null ? cause("replace_draft_refused")
        : folders ? cause("replace_folders") : REPLACE_REFUSED;
    }
    renderTasks();
  }

  // An accepted task list answers for a replacement whose reply is late or lost:
  // a listed task names this one as replaced, or, once the host has finished the
  // command, none does and nothing was started. The new task opens where the
  // user still waits for it.
  function settleReplacements() {
    for (const task of [...tasks.values()]) {
      const form = task.attempts.start.form;
      if (isBrowseScan(form?.attempt?.kind) && !form.attempt.running) {
        const kind = form.attempt.kind;
        form.attempt = null;
        if (task.snapshot.taskKind === null) form.browse.actionMessage = cause(kind === "storage" ? "storage_refused" : "compare_refused");
        else void loadTaskSetup(task);
      }
      const attempt = replacement(task);
      if (attempt === null || !attempt.dispatched || attempt.waiting) continue;
      const child = replacedBy(task);
      if (child !== null) {
        if (attempt.scan) {
          const {a, b, record, storage} = form.browse;
          browseDrafts.set(child, {a, b, record, storage});
        }
        task.attempts.start.form.attempt = null;
        if (nav.view.token === attempt.view) selectTask(child.id);
      } else if (!attempt.running) {
        task.attempts.start.form.attempt = null;
        sayReplacement(task, attempt, attempt.opened === null ? REPLACE_REFUSED : cause("replace_draft_refused"));
      }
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

  async function startCurrent(kind, returnFocus = null) {
    // On an open Edit setup draft this replaces the draft's task; the attempt is
    // the task's own.
    const task = currentTask();
    const opened = openDraft();
    const own = task?.attempts.start.form;
    const form = opened?.form ?? own;
    if (!form?.editable || form.mode !== kind || blocked(task, kind)) return;
    if (form.attempt !== null) return retryFormAttempt(form, opened === null ? kind : "replace");
    if (opened !== null && (startWaits(task, form) || !canEditSetup(task))) return;
    const plan = kind === "sync-plan";
    const names = plan ? ["source", "target"] : ["source"];
    if ((plan && form.options === null) || names.some((name) => !form[name].text
        || (form[name].pending && form[name].admissionPromise === null))) return;
    if (refuseLapsedRows(form, names, kind)) return;
    const revision = form.revision;
    const options = plan ? cloneOptions(form.options) : null;
    const targetAdmission = plan ? form.target.admissionPromise : null;
    form.actionMessage = null;
    const attempt = beginFormAttempt(task, own, opened === null ? kind : "replace", opened);
    if (attempt === null) return;
    // Leaving a draft ends its attempt (leaveSetupDraft), so what is fresh is still open.
    const fresh = () => freshFormAttempt(task, own, attempt, own.revision) && form.revision === revision;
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
      if (opened !== null) {
        await sendReplacement(task, attempt, plan
          ? { source_id: source.choice_id, target_id: target.choice_id, options: cloneOptions(prepared) }
          : { root_id: source.choice_id }, returnFocus);
        return;
      }
      await dispatchFormAttempt(task, form, attempt, (delayed) => plan
        ? startPlan(task.id, source.choice_id, target.choice_id, prepared, delayed)
        : startInventory(task.id, source.choice_id, delayed));
    } catch (error) {
      if (attempt.dispatched) throw error;
      if (currentFormAttempt(task, own, attempt)) {
        // A lapsed choice said so as its check was refused.
        if (error?.code !== "slot_unavailable") form.actionMessage = TASK_START_REFUSED;
        void loadTaskSetup(task);
      }
    } finally {
      if (!attempt.dispatched && currentFormAttempt(task, own, attempt)) {
        own.attempt = null;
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
      result = await startPlan(task.id, row.source.location.choice_id, row.target.location.choice_id, row.options, (recovery) => {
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
        row.message = pairRefusal(error);
        const form = task.attempts.start.form;
        if (form && form.revision === 0 && (changedChoice(error?.code) || lapsedChoiceRows(error?.code, "sync-plan").length)) {
          refuseForm(form, "sync-plan", error);
        }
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
    setupView, loadDefaultSetup, loadTaskSetup, enterFolders, prepareBatchClose, removeBatchOrigin,
    batchTaskBlockReason, batchTaskState, canStartPlanAgain, planAgainFromReview, abandonFolderCheck,
    haltBatch, resumeBatch, batchControl, batchPausedMessage, closeBatch,
    canEditSetup, openSetupDraft, setupDraft, leaveSetupDraft,
    canRetry, retryTask, checkReplacement, replacedBy, retireReplacement, settleReplacements,
    resumeBrowseScan,
    setupCallbacks: {
      pickerBusy: () => pickerPending,
      readVolumes, editBrowse, pickBrowse, swapBrowse, compare, scanStorage, browseHome, renderTasks,
      getStorageWindow, openStorageView, updateStorageView,
      commitAdoption, comparisonBlocker, getComparisonDetail, getComparisonWindow, openComparisonView, reviewAdoption, updateComparisonView,
      onEdit: editLocation,
      onValidate: validateLocation,
      onChoiceChanged,
      onPick: pickLocation,
      onRecent: chooseRecentLocation,
      onRecentPair: chooseRecentPair,
      onApplyPreset: applyPreset,
      onRefreshRecents: refreshRecentPairs,
      onMode: editMode,
      onOption: editOption,
      onAddFilter: addFilter,
      onRemoveFilter: removeFilter,
      onMount: chooseMount,
      onPlanAgainMount: choosePlanAgainMount,
      onStartPlan: (returnFocus) => { void startCurrent("sync-plan", returnFocus); },
      onStartInventory: (returnFocus) => { void startCurrent("inventory", returnFocus); },
      onCancelCheck: () => { abandonFolderCheck(currentTask()); },
      onAddPair: addCurrentPair,
      onRemoveBatchRow: removeBatchRow,
      onClearBatchResults: clearBatchResults,
      onStartBatch: () => { void createPairBatch(); },
      onPlanAgain: async (button) => {
        const task = currentTask();
        if (task?.snapshot.restoreState === "opening") {
          if (!canOpenSavedTask(task)) return;
          button.disabled = true;
          try {
            await openSavedTask(task.id, task.snapshot.sessionId);
            await refreshTasks(true);
          } catch {
            if (currentTask() === task) task.causes.error = cause("setup_unreadable");
          } finally {
            renderTasks();
          }
          return;
        }
        if (!canRestartSaved(task)) void startPlanAgain();
        else if (replacement(task) !== null) void checkReplacement(task);
        else void retryTask(task, button);
      },
      onEditRestored: (button) => { void openSetupDraft(currentTask(), button); },
      onCloseDraft: closeSetupDraft,
    },
  };
}
