// Shared exact bridge double for task-shell and isolated bulk-control witnesses.
export const taskShellBridgeSource = `
  export class BridgeCommandError extends Error {
    constructor(code, message) { super(message); this.code = code; }
  }
  export class BridgeTransportError extends Error {}
  export class OutcomeUnavailableError extends BridgeTransportError {
    constructor(retry, checkable = true) { super(); this.retry = retry; this.checkable = checkable; }
  }
  export class StartPlanUncertainError extends BridgeTransportError {
    constructor(retry, checkable = true) { super(); this.retry = retry; this.checkable = checkable; }
  }
  export class TaskCreateUncertainError extends BridgeTransportError {
    constructor(retry, checkable = true) { super(); this.retry = retry; this.checkable = checkable; }
  }
  export class TaskCloseUncertainError extends BridgeTransportError {
    constructor(retry, checkable = true) { super(); this.retry = retry; this.checkable = checkable; }
  }
  export class TerminalPresentationError extends BridgeTransportError {}
  export class TerminalSessionReleaseError extends BridgeTransportError {}
  export const acknowledgeShellReady = () => Promise.resolve({ acknowledged: true });
  export const echoReadiness = () => Promise.resolve({ acknowledged: true });
  export const whenBridgeApiReady = () => Promise.resolve();
  export const markBridgeOperational = () => {};
  export const createTask = (...args) => globalThis.taskHarness.createTask(...args);
  export const closeTask = (...args) => globalThis.taskHarness.closeTask(...args);
  export const closeTasks = (...args) => globalThis.taskHarness.closeTasks(...args);
  export const listTasks = () => globalThis.taskHarness.listTasks();
  export const controlAllTasks = (...args) => globalThis.taskHarness.controlAllTasks(...args);
  export const cancelTaskSession = (...args) => globalThis.taskHarness.cancelTaskSession(...args);
  export const controlExecution = (...args) => globalThis.taskHarness.controlExecution(...args);
  export const getPlanAnchor = (...args) => globalThis.taskHarness.getPlanAnchor(...args);
  export const revealPlanMove = (...args) => globalThis.taskHarness.revealPlanMove(...args);
  export const getPlanOperationAnchor = (...args) => globalThis.taskHarness.getPlanOperationAnchor(...args);
  export const getPlanWindow = (...args) => globalThis.taskHarness.getPlanWindow(...args);
  export const getExecutionDetail = (...args) => globalThis.taskHarness.getExecutionDetail(...args);
  export const getPlanDetail = (...args) => globalThis.taskHarness.getPlanDetail(...args);
  export const mutateInventoryHighlight = () => Promise.reject(new Error("unused inventory highlight"));
  export const setInventoryHighlightedSelection = () => Promise.reject(new Error("unused inventory selection"));
  export const openInventoryView = () => Promise.reject(new Error("unused inventory read"));
  export const updateInventoryView = () => Promise.reject(new Error("unused inventory read"));
  export const shellAction = () => { throw new Error("unexpected shell action"); };
  export const getInventoryWindow = () => Promise.reject(new Error("unused inventory read"));
  export const getInventoryDetail = () => Promise.reject(new Error("unused inventory read"));
  export const getInventoryItemAnchor = () => Promise.reject(new Error("unused inventory anchor"));
  export const refreshInventory = () => Promise.reject(new Error("unused inventory action"));
  export const acknowledgeInventory = () => Promise.reject(new Error("unused inventory action"));
  export const restoreInventory = () => Promise.reject(new Error("unused inventory action"));
  export const mutatePlanSelection = (...args) => globalThis.taskHarness.mutatePlanSelection(...args);
  export const mutatePlanHighlightedSelection = (...args) => globalThis.taskHarness.mutatePlanHighlightedSelection(...args);
  export const openPlanView = (...args) => globalThis.taskHarness.openPlanView(...args);
  export const editSetup = (...args) => globalThis.taskHarness.editSetup(...args);
  export const readSetup = (...args) => globalThis.taskHarness.readSetup(...args);
  export const openSavedTask = (...args) => globalThis.taskHarness.openSavedTask(...args);
  export const admitLocation = () => Promise.reject(new BridgeTransportError());
  export const pickFolder = () => Promise.reject(new BridgeTransportError());
  export const prepareSetup = () => Promise.reject(new BridgeTransportError());
  export const startPlan = () => Promise.reject(new BridgeTransportError());
  export const startInventory = () => Promise.reject(new BridgeTransportError());
  export const startExecution = (...args) => globalThis.taskHarness.startExecution(...args);
  export const planAgain = (...args) => globalThis.taskHarness.planAgain(...args);
export const replaceTask = (...args) => globalThis.taskHarness.replaceTask(...args);
  export const startTaskDrain = (...args) => globalThis.taskHarness.startTaskDrain(...args);
  export const updatePlanView = (...args) => globalThis.taskHarness.updatePlanView(...args);
  export const mutatePlanHighlight = (...args) => globalThis.taskHarness.mutatePlanHighlight(...args);
  export const controlIntegrity = (...args) => globalThis.taskHarness.controlIntegrity(...args);
  export const mutatePlanScope = (...args) => globalThis.taskHarness.mutatePlanScope(...args);
  export const probeRecentPairs = () => { throw new Error("unused probeRecentPairs"); };
  export const startComparison = () => { throw new Error("unused startComparison"); };
  export const startStorage = () => { throw new Error("unused startStorage"); };
  export const getStorageWindow = () => { throw new Error("unused getStorageWindow"); };
  export const openStorageView = () => { throw new Error("unused openStorageView"); };
  export const updateStorageView = () => { throw new Error("unused updateStorageView"); };
  export const comparisonBlocker = () => { throw new Error("unused comparisonBlocker"); };
  export const getComparisonDetail = () => { throw new Error("unused getComparisonDetail"); };
  export const getComparisonWindow = () => { throw new Error("unused getComparisonWindow"); };
  export const openComparisonView = () => { throw new Error("unused openComparisonView"); };
  export const reviewAdoption = () => { throw new Error("unused reviewAdoption"); };
  export const commitAdoption = () => { throw new Error("unused commitAdoption"); };
  export const updateComparisonView = () => { throw new Error("unused updateComparisonView"); };
  export const readVolumes = () => { throw new Error("unused readVolumes"); };
  export const startInventoryIntegrity = () => { throw new Error("unused startInventoryIntegrity"); };
  export const setInventorySelection = () => { throw new Error("unused setInventorySelection"); };
`;
