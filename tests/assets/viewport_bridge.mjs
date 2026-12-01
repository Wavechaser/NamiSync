// Explicit collaborators for the Plan and Inventory real-app viewport fixtures.
// A new production import must be admitted here; the native linker refuses it otherwise.
const names = [
  "acknowledgeShellReady",
  "acknowledgeInventory",
  "admitLocation",
  "BridgeTransportError",
  "closeTask",
  "controlAllTasks",
  "controlIntegrity",
  "controlExecution",
  "createTask",
  "echoReadiness",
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
  "readSetup",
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

export function viewportBridgeSource(harnessName) {
  const functions = { whenBridgeApiReady: "() => new Promise(() => {})",
    readSetup: "() => new Promise(() => {})", startTaskDrain: "() => () => {}" };
  return names.map((name) => /^[A-Z]/.test(name)
    ? `export class ${name} extends Error {}`
    : `export const ${name} = ${functions[name] ?? (name in globalThis[harnessName]
      ? `(...args) => globalThis[${JSON.stringify(harnessName)}].${name}(...args)`
      : "() => Promise.reject(new Error('unused bridge command'))")};`).join("\n");
}
