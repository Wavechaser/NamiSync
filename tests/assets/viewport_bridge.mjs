// Explicit collaborators for the Plan and Inventory real-app viewport fixtures.
// A new production import must be admitted here; the native linker refuses it otherwise.
import { taskProbe } from "./task_probe.mjs";

export const blank = {task_id: "task-" + "9".repeat(32), session_id: null, session_state: null,
  session_released: false, task_kind: null, request_id: null, execution_session_id: null,
  plan_request_id: null, session_kind: null};

export const viewportSetup = `export function createSetupPanel(callbacks) {
  globalThis.viewport?.panels(callbacks);
  const modeSelector = document.createElement("div");
  modeSelector.hidden = true;
  return { element: document.createElement("div"), modeSelector, render() {}, suspend() {} };
}`;

export const viewportShell = {
  "readiness.js": "export const installReadinessReceiver = () => ({ revision: () => 0, whenReceivedAfter: async () => 'ready' });",
  "rail.js": `export function createTaskRail(callbacks) {
    globalThis.viewport.rail(callbacks);
    return { element: document.createElement("nav"), render(...args) {
      globalThis.causeHolderCheck(args);
      globalThis.viewport.render(...args);
    }};
  }`,
};

const names = [
  "shellAction",
  "acknowledgeShellReady",
  "acknowledgeInventory",
  "admitLocation",
  "BridgeTransportError",
  "cancelTaskSession",
  "closeTask",
  "closeTasks",
  "controlAllTasks",
  "controlIntegrity",
  "controlExecution",
  "createTask",
  "echoReadiness",
  "editSetup",
  "replaceTask",
  "getExecutionDetail",
  "getInventoryDetail",
  "getInventoryItemAnchor",
  "getInventoryWindow",
  "getPlanAnchor",
  "getPlanDetail",
  "getPlanOperationAnchor",
  "getPlanWindow",
  "listTasks",
  "markBridgeOperational",
  "mutatePlanSelection",
  "mutatePlanScope",
  "mutatePlanHighlight",
  "mutatePlanHighlightedSelection",
  "OutcomeUnavailableError",
  "openPlanView",
  "openInventoryView",
  "pickFolder",
  "planAgain",
  "prepareSetup",
  "probeRecentPairs",
  "startComparison",
  "startStorage",
  "getStorageWindow",
  "openStorageView",
  "updateStorageView",
  "comparisonBlocker",
  "getComparisonDetail",
  "getComparisonWindow",
  "openComparisonView",
  "reviewAdoption", "commitAdoption",
  "updateComparisonView",
  "readVolumes",
  "readSetup",
  "openSavedTask",
  "refreshInventory",
  "restoreInventory",
  "revealPlanMove",
  "StartPlanUncertainError",
  "startInventory",
  "startInventoryIntegrity",
  "startExecution",
  "startPlan",
  "startTaskDrain",
  "setInventorySelection",
  "setInventoryHighlightedSelection",
  "mutateInventoryHighlight",
  "TaskCreateUncertainError",
  "TaskCloseUncertainError",
  "TerminalPresentationError",
  "TerminalSessionReleaseError",
  "whenBridgeApiReady",
  "updatePlanView",
  "updateInventoryView"
];

export function viewportBridgeSource(harnessName, listed) {
  const probe = globalThis.viewport = taskProbe();
  probe.drains = new Map();
  let startup = true;
  Object.assign(globalThis[harnessName], {
    whenBridgeApiReady: async () => {},
    acknowledgeShellReady: async () => {},
    echoReadiness: async () => ({ acknowledged: true }),
    markBridgeOperational() {},
    async listTasks() {
      if (!startup) throw new Error("post-start list unavailable");
      startup = false;
      return { tasks: [...listed, blank] };
    },
    async readSetup(taskId) {
      if (taskId !== blank.task_id && taskId != null) return new Promise(() => {});
      return { snapshot: { setup_state: "default", task_kind: null, source: null, target: null,
        options: { deletion_policy: "trash", preservation: {}, filters: [] }, plan_again: null },
        recents: { sources: [], targets: [], pairs: [] } };
    },
    startTaskDrain(id, session, update, _refuse, _options, release) {
      probe.drains.set(id, { update, release: () => release(id, session) });
      return () => probe.drains.delete(id);
    },
  });
  return names.map((name) => /^[A-Z]/.test(name)
    ? `export class ${name} extends Error {}`
    : `export const ${name} = ${(name in globalThis[harnessName]
      ? `(...args) => globalThis[${JSON.stringify(harnessName)}].${name}(...args)`
      : "() => Promise.reject(new Error('unused bridge command'))")};`).join("\n");
}
