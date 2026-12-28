// Plans start directly on this page without a pair queue.
globalThis.namiCloseBatch = () => 0;
const nativeAddEventListener = window.addEventListener.bind(window);
const nativeRemoveEventListener = window.removeEventListener.bind(window);
const readyListeners = new Set();
window.addEventListener = (name, handler, options) => {
  if (name === "pywebviewready") {
    readyListeners.add(handler);
  }
  return nativeAddEventListener(name, handler, options);
};
window.removeEventListener = (name, handler, options) => {
  if (name === "pywebviewready") {
    readyListeners.delete(handler);
  }
  return nativeRemoveEventListener(name, handler, options);
};

const nativeSetTimeout = globalThis.setTimeout.bind(globalThis);
const nativeClearTimeout = globalThis.clearTimeout.bind(globalThis);
const activeTimers = new Set();
const timerFaults = {
  start_plan: { armed: 0, fired: 0 },
  main_drain: { armed: 0, fired: 0 },
};
let timerFaultPhase = null;
let startPlanStartupTimer = null;
let startPlanStartupFired = 0;
globalThis.setTimeout = (callback, milliseconds, ...args) => {
  const startup = timerFaultPhase === "start_plan_startup" && milliseconds === 5000;
  const fault = timerFaultPhase === "start_plan_feedback" && milliseconds === 5000
    ? timerFaults.start_plan
    : timerFaultPhase === "main_drain" && milliseconds === 30000
      ? timerFaults.main_drain : null;
  const targeted = fault !== undefined && fault !== null && fault.armed === 0 ? fault : null;
  if (targeted !== null) targeted.armed += 1;
  let token;
  token = nativeSetTimeout(() => {
    activeTimers.delete(token);
    if (startup) {
      startPlanStartupTimer = null;
      startPlanStartupFired += 1;
    }
    if (targeted !== null) targeted.fired += 1;
    callback(...args);
  }, targeted === null ? milliseconds : 500);
  if (startup) startPlanStartupTimer = token;
  activeTimers.add(token);
  return token;
};
globalThis.clearTimeout = (token) => {
  activeTimers.delete(token);
  if (token === startPlanStartupTimer) startPlanStartupTimer = null;
  return nativeClearTimeout(token);
};

const [bridge, bootstrapModule, renderModule] = await Promise.all([
  import("./bridge.js"),
  import("./bootstrap_test_bridge.js"),
  import("./render.js"),
]);
const {
  closeTask,
  createTask,
  dispatchInteractive,
  pickFolder,
  startPlan,
  startTaskDrain,
} = bridge;
const { bootstrapTestBridge, installTestBridgeReadiness } = bootstrapModule;
installTestBridgeReadiness();
await bootstrapTestBridge();
const { renderText } = renderModule;

const REPORT_COMMAND = "test_report";
const BASE_OPTIONS = Object.freeze({
  filters: Object.freeze([]),
  deletion_policy: "trash",
  trash_on_update: true,
  preservation: Object.freeze({
    preserve_ads: false,
    preserve_created: true,
    preserve_acl: false,
  }),
  propagate_source_casing: false,
  verify_after_execute: false,
});
let browserStage = "bootstrap";
const status = document.querySelector("#status");
const hostileTarget = document.querySelector("#hostile-text");
const nestedTarget = document.querySelector("#nested-text");

function exactObject(value, keys) {
  if (
    value === null ||
    typeof value !== "object" ||
    Array.isArray(value) ||
    Object.getPrototypeOf(value) !== Object.prototype
  ) {
    return false;
  }
  const actual = Object.keys(value);
  return actual.length === keys.length && keys.every((key) => actual.includes(key));
}

function validBootstrap(value) {
  return exactObject(value, ["corpus"]) && typeof value.corpus === "string";
}

function validAccepted(value) {
  return exactObject(value, ["accepted"]) && value.accepted === true;
}

function readSnapshot(plan, revision) {
  return dispatchInteractive(
    "read_task_snapshot",
    Object.freeze({task_id: plan.task_id, session_id: plan.session_id, after_revision: revision}),
    value => value.task_id === plan.task_id && value.session_id === plan.session_id
      && value.wire_version === 8 && Number.isSafeInteger(value.revision),
  );
}

function validDrainProbe(value) {
  return (
    exactObject(value, ["drain_entered", "drain_exited", "drain_settled"]) &&
    typeof value.drain_entered === "boolean" &&
    typeof value.drain_exited === "boolean" &&
    typeof value.drain_settled === "boolean"
  );
}

function validGateStatus(value) {
  return (
    exactObject(value, [
      "release_calls",
      "close_calls",
      "interactive_failures",
      "malformed_attempts",
    ]) &&
    Object.values(value).every(Number.isSafeInteger)
  );
}

function requireGate(condition, message) {
  if (!condition) {
    throw new Error(message);
  }
}

async function waitFor(predicate, message, timeoutMs = 12000) {
  const deadline = performance.now() + timeoutMs;
  while (!predicate()) {
    if (performance.now() >= deadline) {
      throw new Error(message);
    }
    await new Promise((resolve) => setTimeout(resolve, 10));
  }
}

async function probeRawPrivateReceiverNames() {
  const attempts = [
    ["_document._record", ["https://attacker.invalid/"]],
    ["_commands.clear", []],
    ["dispatch.__self__._document._record", ["https://attacker.invalid/"]],
  ];
  for (let index = 0; index < attempts.length; index += 1) {
    const [name, params] = attempts[index];
    window.chrome.webview.postMessage([
      name,
      JSON.stringify(params),
      `raw-private-${index}`,
    ]);
  }
  await new Promise((resolve) => setTimeout(resolve, 200));
}

async function report(payload, validator) {
  return dispatchInteractive(REPORT_COMMAND, Object.freeze(payload), validator);
}

async function startTestPlan(sourceId, targetId, deletionPolicy = "trash") {
  const task = await createTask();
  return startPlan(task.task_id, sourceId, targetId, {
    ...BASE_OPTIONS,
    deletion_policy: deletionPolicy,
  });
}

async function proveConcurrentDrain(sourceId, targetId) {
  const plan = await startTestPlan(sourceId, targetId, "additive");
  let drainSettled = false;
  for (let index = 0; index < 2; index += 1) {
    void readSnapshot(plan, 0).then(
      () => { drainSettled = true; },
      () => { drainSettled = true; },
    );
  }
  for (let attempt = 0; attempt < 50; attempt += 1) {
    const probe = await report(
      { phase: "drain_probe", drain_settled: drainSettled },
      validDrainProbe,
    );
    if (probe.drain_entered || probe.drain_exited || drainSettled) {
      if (probe.drain_exited || probe.drain_settled || !probe.drain_entered) {
        throw new Error("read_task_snapshot was not concurrent with the report RPC");
      }
      return;
    }
    await new Promise((resolve) => setTimeout(resolve, 20));
  }
  throw new Error("read_task_snapshot did not enter its long poll");
}

async function proveBrowserGate(sourceId, targetId) {
  browserStage = "interactive-single-attempt";
  let interactiveRefusal;
  try {
    await report({ phase: "interactive_failure" }, () => true);
  } catch (error) {
    interactiveRefusal = { name: error.name, code: error.code };
  }
  requireGate(
    interactiveRefusal?.name === "BridgeCommandError" &&
      interactiveRefusal.code === "internal_error",
    "interactive command did not fail exactly once",
  );

  await report({ phase: "arm_start_uncertainty" }, validAccepted);
  browserStage = "start-plan-uncertainty";
  const mainTask = await createTask();
  let mainStart;
  let pendingFeedbackSeen = false;
  timerFaultPhase = "start_plan_startup";
  try {
    mainStart = startPlan(mainTask.task_id, sourceId, targetId, BASE_OPTIONS,
      (recovery) => {
        if (recovery.state === "pending" && recovery.canCheck) pendingFeedbackSeen = true;
      });
    timerFaultPhase = "start_plan_feedback";
    await waitFor(() => timerFaults.start_plan.armed === 1, "start_plan feedback was not armed");
  } finally {
    timerFaultPhase = null;
  }
  const mainPlan = await mainStart;
  requireGate(pendingFeedbackSeen, "start_plan pending feedback was not observed");
  requireGate(startPlanStartupTimer === null && startPlanStartupFired === 0,
    "start_plan startup deadline did not clear before feedback");

  const mainAccepted = [];
  const mainRefusals = [];
  const callbackReleaseOrder = [];
  let terminalSnapshot;
  let stopMain;
  timerFaultPhase = "main_drain";
  try {
    stopMain = startTaskDrain(
      mainPlan.task_id,
      mainPlan.session_id,
      snapshot => {
        if (snapshot.terminal_result !== null) {
          if (!terminalSnapshot) {
            terminalSnapshot = snapshot;
            callbackReleaseOrder.push("failed");
            throw new Error("injected terminal render failure");
          }
          requireGate(snapshot === terminalSnapshot && Object.isFrozen(snapshot.terminal_result),
            "terminal presentation changed during retry");
          callbackReleaseOrder.push("presented");
        }
        mainAccepted.push(snapshot);
      },
      (error) => mainRefusals.push(error),
    );
    await waitFor(() => timerFaults.main_drain.armed === 1, "main drain deadline was not armed");
  } finally {
    timerFaultPhase = null;
  }
  browserStage = "stale-snapshot-timeout";
  await waitFor(() => mainAccepted.length === 1, "timed-out read did not recover");
  requireGate(mainAccepted[0].phase === "execute" && mainAccepted[0].loss_count === 0,
    "initial snapshot lost progress");
  browserStage = "host-loss";
  await report({ phase: "emit_gap" }, validAccepted);
  await waitFor(() => mainAccepted.at(-1)?.phase && mainAccepted.at(-1).loss_count === 1,
    "snapshot missed upstream loss");
  renderText(nestedTarget, mainAccepted.at(-1).phase);
  browserStage = "terminal-presentation-recovery";
  await report({ phase: "finish_main" }, validAccepted);
  await waitFor(() => mainRefusals.length === 1, "lost final read did not reach render");
  requireGate(mainRefusals[0].name === "TerminalPresentationError", "unexpected terminal failure");
  const pending = await closeTask(mainPlan.task_id, mainPlan.session_id);
  requireGate(pending.disposition === "pending", "Close detached an unacknowledged terminal");
  const held = await readSnapshot(mainPlan, terminalSnapshot.revision);
  requireGate(held.revision === terminalSnapshot.revision && held.terminal_result.bytes_done === "7",
    "Close or lost read consumed terminal result");
  const beforeRetry = await report({ phase: "status" }, validGateStatus);
  requireGate(beforeRetry.release_calls === 0 && beforeRetry.close_calls === 0,
    "terminal presentation failure spent native custody");
  mainRefusals[0].retry();

  let lifecycle = await report({ phase: "status" }, validGateStatus);
  browserStage = "terminal-session-release";
  for (let attempt = 0; lifecycle.release_calls < 1 && attempt < 100; attempt += 1) {
    await new Promise((resolve) => setTimeout(resolve, 10));
    lifecycle = await report({ phase: "status" }, validGateStatus);
  }
  requireGate(lifecycle.release_calls >= 1, "terminal session was not released");
  requireGate(lifecycle.close_calls === 0, "automatic release closed the task");
  callbackReleaseOrder.push("release");
  const automaticCloseCalls = lifecycle.close_calls;
  await closeTask(mainPlan.task_id, mainPlan.session_id);

  let replacementRegistration = false;
  const stopReplacement = startTaskDrain(
    mainPlan.task_id,
    mainPlan.session_id,
    () => {},
    () => {},
  );
  replacementRegistration = true;
  stopReplacement();

  const busyAccepted = [];
  const busyRefusals = [];
  const busyPlan = await startTestPlan(sourceId, targetId);
  browserStage = "finite-busy-recovery";
  const stopBusy = startTaskDrain(
    busyPlan.task_id,
    busyPlan.session_id,
    snapshot => busyAccepted.push(snapshot),
    (error) => busyRefusals.push({ name: error.name, code: error.code ?? null }),
  );
  await waitFor(
    () => busyAccepted.some(snapshot => snapshot.terminal_result !== null),
    "finite bridge busy recovery did not converge",
  );
  requireGate(busyRefusals.length === 0, "busy recovery became terminal");
  lifecycle = await report({ phase: "status" }, validGateStatus);
  for (let attempt = 0; lifecycle.release_calls < 2 && attempt < 100; attempt += 1) {
    await new Promise((resolve) => setTimeout(resolve, 10));
    lifecycle = await report({ phase: "status" }, validGateStatus);
  }
  requireGate(lifecycle.release_calls >= 2, "busy task session was not released");
  await closeTask(busyPlan.task_id, busyPlan.session_id);

  const malformedAccepted = [];
  const malformedRefusals = [];
  const malformedPlan = await startTestPlan(sourceId, targetId);
  browserStage = "finite-malformed-recovery";
  const stopMalformed = startTaskDrain(
    malformedPlan.task_id,
    malformedPlan.session_id,
    snapshot => malformedAccepted.push(snapshot),
    (error) => malformedRefusals.push(error),
  );
  await waitFor(
    () => malformedRefusals.length === 1,
    "malformed response budget did not terminate",
  );
  requireGate(
    malformedAccepted.length === 0 &&
      malformedRefusals[0].name === "BridgeTransportError",
    "malformed response escaped its fixed refusal",
  );
  const malformedRefusal = { name: malformedRefusals[0].name };
  stopMalformed();
  const stopMalformedReplacement = startTaskDrain(
    malformedPlan.task_id,
    malformedPlan.session_id,
    () => {},
    () => {},
  );
  stopMalformedReplacement();

  stopMain();
  stopBusy();
  browserStage = "task-listener-timer-cleanup";
  await waitFor(
    () => readyListeners.size === 1 && activeTimers.size === 0,
    "bridge tasks left listeners or timers behind",
  );

  return {
    accepted_states: mainAccepted.map(snapshot => snapshot.session_state),
    accepted_revisions: mainAccepted.map(snapshot => snapshot.revision),
    callback_release_order: callbackReleaseOrder,
    automatic_close_calls: automaticCloseCalls,
    busy_refusals: busyRefusals,
    timer_faults: timerFaults,
    cleanup: {
      active_timers: activeTimers.size,
      ready_listeners: readyListeners.size,
    },
    interactive_refusal: interactiveRefusal,
    malformed_refusal: malformedRefusal,
    nested_dom: {
      observed: nestedTarget.textContent,
      element_children: nestedTarget.children.length,
      image_count: nestedTarget.querySelectorAll("img").length,
      hostile_marker_defined: globalThis.__namiHostileMarker !== undefined,
    },
    terminal_snapshot: terminalSnapshot,
    replacement_registration: replacementRegistration,
  };
}

async function pickSourceWithOpenMenu() {
  const { createRowMenu } = await import("./row_menu.js");
  const owner = document.createElement("section");
  const anchor = document.createElement("button");
  owner.append(anchor);
  document.body.append(owner);
  const menu = createRowMenu(owner);
  let blurred = false;
  const onBlur = (event) => { blurred ||= event.isTrusted; };
  window.addEventListener("blur", onBlur);
  try {
    menu.open(new Event("keydown"), anchor, anchor, [
      {id: "test-action", label: "Test action", run() {}},
    ], () => true);
    const popup = owner.querySelector('[role="menu"]');
    const open = !popup.hidden && document.hasFocus() && popup.contains(document.activeElement);
    const source = await pickFolder("source");
    return { source, dismissed: open && blurred && popup.hidden };
  } finally {
    window.removeEventListener("blur", onBlur);
    menu.dispose();
    owner.remove();
  }
}

async function run() {
  browserStage = "private-receiver-probe";
  await probeRawPrivateReceiverNames();
  browserStage = "hostile-bootstrap";
  const bootstrap = await report({ phase: "hostile" }, validBootstrap);
  const initialScriptCount = document.scripts.length;
  renderText(hostileTarget, bootstrap.corpus);

  const { source, dismissed } = await pickSourceWithOpenMenu();
  const target = await pickFolder("target");
  if (source === null || target === null) {
    throw new Error("native folder selection was cancelled");
  }
  const plan = await startTestPlan(source.choice_id, target.choice_id);
  browserStage = "browser-gate";
  const browserGate = await proveBrowserGate(source.choice_id, target.choice_id);
  await proveConcurrentDrain(source.choice_id, target.choice_id);
  browserStage = "final-report";
  await report(
    {
      phase: "complete",
      observed: hostileTarget.textContent,
      source_id: source.choice_id,
      picker_dismissed_menu: dismissed,
      target_id: target.choice_id,
      source_keys: Object.keys(source).sort(),
      target_keys: Object.keys(target).sort(),
      source_display: source.display,
      target_display: target.display,
      plan,
      browser_gate: browserGate,
      dom: {
        element_children: hostileTarget.children.length,
        script_count_before: initialScriptCount,
        script_count_after: document.scripts.length,
        image_count: hostileTarget.querySelectorAll("img").length,
        hostile_marker_defined: globalThis.__namiHostileMarker !== undefined,
      },
    },
    validAccepted,
  );
  renderText(status, "Transport gate complete");
}

run().catch(async (error) => {
  try {
    await report(
      {
        phase: "browser_failure",
        stage: browserStage,
        type: typeof error?.name === "string" ? error.name : "Error",
      },
      validAccepted,
    );
  } catch (_reportError) {
    // The native hard deadline remains the final containment boundary.
  }
  renderText(status, "Transport gate failed");
});
