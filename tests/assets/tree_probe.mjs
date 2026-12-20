import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {readFile} from "node:fs/promises";
import {dirname} from "node:path";
import {assetModules} from "./asset_modules.mjs";


class TestClassList {
  constructor() {
    this.values = new Set();
  }

  add(...values) {
    for (const value of values) {
      this.values.add(value);
    }
  }

  contains(value) {
    return this.values.has(value);
  }
}

class TestStyle {
  constructor() {
    this.values = new Map();
  }

  setProperty(name, value) {
    this.values.set(name, String(value));
  }

  getPropertyValue(name) {
    return this.values.get(name) ?? "";
  }

  set blockSize(value) {
    this.setProperty("block-size", value);
  }

  get blockSize() {
    return this.getPropertyValue("block-size");
  }
}

class TestElement {
  constructor(tagName, ownerDocument) {
    this.tagName = tagName.toUpperCase();
    this.ownerDocument = ownerDocument;
    this.children = [];
    this.classList = new TestClassList();
    this.dataset = {};
    this.style = new TestStyle();
    this.attributes = new Map();
    this.value = "";
    this.listeners = new Map();
    this.parentElement = null;
    this.scrollTop = 0;
    this.clientHeight = 0;
    this.clampScrollOnMutation = false;
  }

  addEventListener(name, listener) {
    const listeners = this.listeners.get(name) ?? [];
    listeners.push(listener);
    this.listeners.set(name, listeners);
  }

  removeEventListener(name, listener) {
    const listeners = this.listeners.get(name) ?? [];
    this.listeners.set(
      name,
      listeners.filter((candidate) => candidate !== listener),
    );
  }

  dispatch(name, event = {}) {
    if (event.target === undefined) {
      event.target = this;
    }
    event.currentTarget = this;
    for (const listener of this.listeners.get(name) ?? []) {
      listener(event);
    }
    if (!event.cancelBubble && this.parentElement !== null) {
      this.parentElement.dispatch(name, event);
    }
  }

  append(...children) {
    for (const child of children) {
      child.parentElement = this;
    }
    this.children.push(...children);
  }

  insertBefore(child, reference) {
    // Reinserting a connected node blurs focus inside it, as a browser does.
    if (child.contains(this.ownerDocument.activeElement) && child.parentElement !== null) {
      this.ownerDocument.activeElement = null;
    }
    child.remove();
    const index = reference === null ? this.children.length : this.children.indexOf(reference);
    assert.ok(index >= 0);
    this.children.splice(index, 0, child);
    child.parentElement = this;
    if (this.clampScrollOnMutation) this.scrollTop = 0;
  }

  // Like Element.moveBefore: a connected child changes place without being
  // removed, so its state and focus stay.
  moveBefore(child, reference) {
    assert.equal(child.parentElement, this);
    const index = reference === null ? this.children.length : this.children.indexOf(reference);
    assert.ok(index >= 0);
    this.children = this.children.filter((value) => value !== child);
    this.children.splice(reference === null ? this.children.length : this.children.indexOf(reference), 0, child);
    child.moveCount = (child.moveCount ?? 0) + 1;
  }

  remove() {
    if (this.parentElement === null) return;
    this.detachCount = (this.detachCount ?? 0) + 1;
    this.parentElement.children = this.parentElement.children.filter((child) => child !== this);
    if (this.parentElement.clampScrollOnMutation) this.parentElement.scrollTop = 0;
    this.parentElement = null;
  }

  replaceChildren(...children) {
    for (const child of this.children) {
      if (child.parentElement === this) {
        child.parentElement = null;
      }
    }
    for (const child of children) {
      child.parentElement = this;
    }
    this.children = [...children];
    if (this.clampScrollOnMutation) {
      this.scrollTop = 0;
    }
  }

  setAttribute(name, value) {
    this.attributes.set(name, String(value));
  }

  getAttribute(name) {
    return this.attributes.get(name) ?? null;
  }

  removeAttribute(name) {
    this.attributes.delete(name);
  }

  focus() {
    this.ownerDocument.activeElement = this;
    this.dispatch("focus");
  }

  // Like HTMLElement.click(): a disabled control dispatches nothing.
  click() {
    if (this.disabled !== true) this.dispatch("click", clickEvent());
  }

  contains(node) {
    for (let current = node; current !== null && current !== undefined; current = current.parentElement) {
      if (current === this) return true;
    }
    return false;
  }

  // Class selectors only, as column sizing uses them.
  querySelector(selector) {
    for (const child of this.children) {
      if (child.classList.contains(selector.slice(1))) return child;
      const found = child.querySelector(selector);
      if (found !== null) return found;
    }
    return null;
  }

  getBoundingClientRect() {
    return {width: 100};
  }

  // Rendered while attached under the document element with no hidden ancestor.
  checkVisibility() {
    for (let node = this; node !== null; node = node.parentElement) {
      if (node.hidden === true) return false;
      if (node === this.ownerDocument.documentElement) return true;
    }
    return false;
  }

  get textContent() {
    return this.value;
  }

  set textContent(value) {
    assert.equal(typeof value, "string");
    this.value = value;
  }
}

class TestWindow {
  constructor() {
    this.animationFrames = [];
    // Each flush is one frame, frameMs after the last on the frame clock.
    this.frameTime = 0;
    this.frameMs = 20;
    this.listeners = new Map();
    this.resizeObservers = [];
    const observers = this.resizeObservers;
    this.ResizeObserver = class {
      constructor(callback) {
        assert.equal(typeof callback, "function");
        this.callback = callback;
        this.disconnectCalls = 0;
        this.targets = new Set();
        observers.push(this);
      }

      observe(target) {
        this.targets.add(target);
      }

      disconnect() {
        this.disconnectCalls += 1;
        this.targets.clear();
      }
    };
  }

  requestAnimationFrame(callback) {
    this.animationFrames.push(callback);
    return this.animationFrames.length;
  }

  flushAnimationFrame() {
    const callbacks = this.animationFrames;
    this.animationFrames = [];
    this.frameTime += this.frameMs;
    for (const callback of callbacks) {
      callback(this.frameTime);
    }
  }

  addEventListener(name, listener) {
    this.listeners.set(name, [...(this.listeners.get(name) ?? []), listener]);
  }

  removeEventListener(name, listener) {
    this.listeners.set(name, (this.listeners.get(name) ?? []).filter((candidate) => candidate !== listener));
  }

  dispatch(name, event = {}) {
    for (const listener of [...(this.listeners.get(name) ?? [])]) listener(event);
  }

  triggerResize(target) {
    for (const observer of this.resizeObservers) {
      if (observer.targets.has(target)) {
        observer.callback([{target}], observer);
      }
    }
  }
}

class TestDocument {
  constructor() {
    this.activeElement = null;
    this.created = 0;
    this.defaultView = new TestWindow();
    this.documentElement = new TestElement("html", this);
    this.listeners = new Map();
  }

  createElement(tagName) {
    this.created += 1;
    return new TestElement(tagName, this);
  }

  // Document listeners are capture listeners; dispatch runs them directly.
  addEventListener(name, listener, options) {
    assert.deepEqual(options, {capture: true, passive: true});
    this.listeners.set(name, [...(this.listeners.get(name) ?? []), listener]);
  }

  removeEventListener(name, listener, options) {
    assert.deepEqual(options, {capture: true});
    this.listeners.set(name, (this.listeners.get(name) ?? []).filter((candidate) => candidate !== listener));
  }

  dispatch(name, event) {
    for (const listener of [...(this.listeners.get(name) ?? [])]) listener(event);
  }
}

globalThis.Element = TestElement;

const treePath = process.argv[2];
const renderPath = process.argv[3];
const fixturePath = process.argv[4];
const expectedFixtureSha256 = process.argv[5];
assert.ok(treePath, "tree module path is required");
assert.ok(renderPath, "render module path is required");
assert.ok(fixturePath, "tree fixture path is required");
assert.match(
  expectedFixtureSha256 ?? "",
  /^[0-9a-f]{64}$/u,
  "tree fixture SHA-256 is required",
);

const fixtureBytes = await readFile(fixturePath);
const fixtureSha256 = createHash("sha256").update(fixtureBytes).digest("hex");
assert.equal(fixtureSha256, expectedFixtureSha256);
const fixtureText = new TextDecoder("utf-8", {fatal: true}).decode(fixtureBytes);
const fixture = JSON.parse(fixtureText);
assertTreeFixture(fixture);
const fixtureViews = fixture.views;
const fixtureNodeIds = fixture.node_ids;

const treeSource = await readFile(treePath, "utf8");
assert.equal(treeSource.split("./render.js").length - 1, 1);
const modules = await assetModules(dirname(treePath));
const tableControllerUrl = modules.url("table_controller.js");
const dataTable = await modules.load("data_table.js");
const {createTableHeader} = dataTable;
// The component has no row-height default. This probe's geometry is drawn at
// 28 px, so its instances pass that height unless a case names another.
const ROW_H = 28;
const createTree = (root, callbacks, rowHeight = ROW_H, ...rest) =>
  dataTable.createTree(root, callbacks, rowHeight, ...rest);

assert.equal("ROW_H" in dataTable, false, "the component exports no row-height default");
assert.throws(() => dataTable.createTree(new TestDocument().createElement("div")), /tree row height/);
assert.throws(() => dataTable.createTree(new TestDocument().createElement("div"), {}), /tree row height/);
for (const height of [undefined, 0, -1, 24.5, null, "28"]) {
  assert.throws(() => dataTable.createTree(new TestDocument().createElement("div"), {}, height), /tree row height/);
}
assert.throws(() => createTree({}), /tree root must be an Element/);
assert.throws(
  () => createTree(new TestDocument().createElement("div"), {toggle: true}),
  /tree toggle callback must be a function/,
);

const requested = [];
const toggled = [];
const activated = [];
const activeChanges = [];
const document = new TestDocument();
const root = document.createElement("div");
root.ariaLabel = "Plan";
let requestedGeneration = null;
let tree;
tree = createTree(root, {
  requestIndex: (index, generation) => {
    requested.push(index);
    requestedGeneration = generation;
  },
  toggle: (...value) => toggled.push(value),
  activate: (nodeId) => activated.push(nodeId),
  activeChanged: (nodeId) => {
    activeChanges.push(nodeId);
    const activeId = root.getAttribute("aria-activedescendant");
    assert.equal(activeId === null ? null : treeItems(root).find((item) => item.id === activeId).dataset.nodeId,
      nodeId, "active identity is published after its accessible row is current");
  },
});
assert.equal(root.getAttribute("role"), "tree");
assert.equal(root.role, undefined);
assert.equal(root.tabIndex, 0);
assert.ok(root.classList.contains("nami-tree"));
assert.equal(root.style.getPropertyValue("--row-h"), "28px");
assert.equal(root.children.length, 2);
const topSpacer = root.children[0];
const bottomSpacer = root.children[1];
assertSpacer(topSpacer);
assertSpacer(bottomSpacer);

const firstGeneration = tree.beginWindowRequest();
const secondGeneration = tree.beginWindowRequest();
assert.equal(firstGeneration, 1);
assert.equal(secondGeneration, 2);

let staleReads = 0;
const unreadableWindow = new Proxy({}, {
  get() {
    staleReads += 1;
    throw new Error("stale window was read");
  },
  ownKeys() {
    staleReads += 1;
    throw new Error("stale window was enumerated");
  },
});
const measuring = process.argv[6] === "--table-loading";
const paintEvents = [];
if (measuring) {
  globalThis.performance = { now() {
    paintEvents.push("start");
    assert.equal(treeItems(root).length, 0);
    return 123;
  } };
  globalThis.__tableLoading = { dom(value, started, {generation}) {
    assert.equal(value, firstWindow);
    assert.equal(started, 123);
    assert.equal(generation, secondGeneration);
    assert.deepEqual(treeItems(root).map(item => item.dataset.nodeId), value.rows.map(row => row.node_id));
    paintEvents.push("end");
  } };
}
assert.equal(tree.commitWindow(firstGeneration, unreadableWindow), false);
assert.equal(staleReads, 0);
assert.deepEqual(paintEvents, []);

const layoutCodePoints = [
  ...Array.from({length: 0x20}, (_, index) => index),
  ...Array.from({length: 0x21}, (_, index) => 0x7f + index),
  0x00ad,
  0x061c,
  0x200b,
  0x200e,
  0x200f,
  ...Array.from({length: 0x07}, (_, index) => 0x2028 + index),
  ...Array.from({length: 0x10}, (_, index) => 0x2060 + index),
  0xfeff,
  0x27e6,
  0x27e7,
];
const layoutDisplay =
  `layout-${layoutCodePoints.map((codePoint) =>
    String.fromCodePoint(codePoint)).join("")}-end`;
const layoutRendered = `layout-${layoutCodePoints.map(
  (codePoint) => `⟦U+${codePoint.toString(16).toUpperCase().padStart(4, "0")}⟧`,
).join("")}-end`;
const activeLayoutControlPattern =
  /[\u0000-\u001f\u007f-\u009f\u00ad\u061c\u200b\u200e-\u200f\u2028-\u202e\u2060-\u206f\ufeff]/u;
const supplementalDisplay =
  "wave \u{1f30a}\ufe0f e\u0301 <img onerror=alert(1)> العربية עברית A\u200cB\u200dC \u{e0020} & \u6d77";
const supplementalLongDisplay = `${"\u6ce2".repeat(600)} end`;

const layoutFixtureRow = fixtureViews.layout_control.rows[1];
assert.equal(layoutFixtureRow.node_id, fixtureNodeIds.layout_control);
const layoutFixtureRendered = visibleFilesystemText(layoutFixtureRow.display);
const accessedFields = new Map();
const trackedContainer = new Proxy(
  fixtureViews.head.rows[1],
  {
    get(target, property, receiver) {
      if (typeof property === "string") {
        if (measuring && property === "display") assert.deepEqual(paintEvents, ["start"]);
        accessedFields.set(property, (accessedFields.get(property) ?? 0) + 1);
      }
      return Reflect.get(target, property, receiver);
    },
  },
);
const firstWindow = Object.freeze({
  ...fixtureViews.head,
  rows: Object.freeze([
    fixtureViews.head.rows[0],
    trackedContainer,
    ...fixtureViews.head.rows.slice(2),
  ]),
});
const preferred = process.argv[7] === "preferred" ? firstWindow.rows[0].node_id : null;
assert.equal(tree.commitWindow(secondGeneration, firstWindow, preferred), true);
if (measuring) {
  assert.ok(accessedFields.has("display"));
  assert.deepEqual(paintEvents, ["start", "end"]);
  console.log("paint observed");
  process.exit(0);
}
assert.deepEqual(
  [...accessedFields.keys()].sort(),
  [
    "depth", "display", "expanded", "first_child_visible_index", "node_id",
    "parent_visible_index",
    "position_in_set", "set_size", "visible_index",
  ],
);
assert.equal(root.children.length, 6);
assert.equal(topSpacer.style.blockSize, "0px");
assert.equal(
  bottomSpacer.style.blockSize,
  `${(fixtureViews.head.total - fixtureViews.head.rows.length) * ROW_H}px`,
);

let firstRows = treeItems(root);
assert.equal(firstRows.length, 4);
assert.equal(firstRows[0].dataset.nodeId, fixtureViews.head.rows[0].node_id);
assert.equal(firstRows[0].id, "nami-tree-1-row-0");
assert.equal(firstRows[0].ariaLevel, "1");
assert.equal(firstRows[0].ariaPosInSet, "1");
assert.equal(firstRows[0].ariaSetSize, "1");
assert.equal(firstRows[0].ariaExpanded, "true");
assert.equal(firstRows[0].dataset.active, undefined, "a fresh list marks no row before focus or input");
assert.equal(root.getAttribute("aria-activedescendant"), null);
assert.deepEqual(activeChanges, []);
assert.equal(root.ariaActiveDescendant, undefined);
{
  // Focus marks the first fully visible row; a scroll that is not the user's
  // marks none before it.
  const freshDocument = new TestDocument();
  const freshRoot = freshDocument.createElement("div");
  freshRoot.clientHeight = 4 * ROW_H;
  const freshChanges = [];
  const freshTree = createTree(freshRoot, {activeChanged: (nodeId) => freshChanges.push(nodeId)});
  freshTree.commitWindow(freshTree.beginWindowRequest(), fixtureWindow(0, 8));
  freshRoot.scrollTop = ROW_H / 2;
  freshRoot.dispatch("scroll");
  freshDocument.defaultView.flushAnimationFrame();
  assert.equal(freshRoot.getAttribute("aria-activedescendant"), null, "a scroll before focus marks no row");
  assert.deepEqual(freshChanges, []);
  freshRoot.focus();
  const freshRows = treeItems(freshRoot);
  assert.equal(freshRoot.getAttribute("aria-activedescendant"), freshRows[1].id,
    "focus marks the first fully visible row");
  assert.deepEqual([freshRows[0].dataset.active, freshRows[1].dataset.active], [undefined, "true"]);
  assert.equal(freshRoot.scrollTop, ROW_H / 2, "focus on a fresh list does not scroll it");
  assert.deepEqual(freshChanges, [freshRows[1].dataset.nodeId]);
  freshTree.dispose();
}
for (const [index, element] of firstRows.entries()) {
  const sourceRow = fixtureViews.head.rows[index];
  assert.equal(element.ariaLevel, String(sourceRow.depth + 1));
  assert.equal(element.ariaPosInSet, String(sourceRow.position_in_set));
  assert.equal(element.ariaSetSize, String(sourceRow.set_size));
}
assert.equal(firstRows[1].dataset.nodeId, fixtureNodeIds.projection);
assert.equal(firstRows[1].ariaExpanded, "true");
assert.equal(firstRows[2].ariaExpanded, undefined);
assert.equal(firstRows[3].dataset.nodeId, fixtureNodeIds.layout_control);
assert.equal(firstRows[3].children[1].textContent, layoutFixtureRendered);
assert.equal(
  activeLayoutControlPattern.test(firstRows[3].children[1].textContent),
  false,
);
assert.ok(
  firstRows[3].children[0].classList.contains(
    "nami-tree-row__disclosure--leaf",
  ),
);

const nextGeneration = tree.beginWindowRequest();
assert.equal(tree.commitWindow(nextGeneration, fixtureViews.next), true);
const nextRows = treeItems(root);
assert.equal(nextRows[0].dataset.nodeId, fixtureNodeIds.ordinary_unicode);
assert.equal(
  nextRows[0].children[1].textContent,
  fixtureViews.next.rows[0].display,
);
assert.equal(nextRows[1].dataset.nodeId, fixtureNodeIds.long_unicode);
assert.equal(
  nextRows[1].children[1].textContent,
  fixtureViews.next.rows[1].display,
);
const restoredHeadGeneration = tree.beginWindowRequest();
assert.equal(
  tree.commitWindow(
    restoredHeadGeneration,
    fixtureViews.head,
    fixtureViews.head.rows[0].node_id,
  ),
  true,
);
firstRows = treeItems(root);

// Disclosure owns its pointer event. A synchronous replacement from toggle
// must not bubble into the detached row and activate it a second time.
const pointerDocument = new TestDocument();
const pointerRoot = pointerDocument.createElement("div");
const pointerToggles = [];
const pointerActivations = [];
let pointerTree;
pointerTree = createTree(pointerRoot, {
  toggle: (...value) => {
    pointerToggles.push(value);
    const generation = pointerTree.beginWindowRequest();
    pointerTree.commitWindow(generation, fixtureViews.pointer_expanded);
  },
  activate: (nodeId) => pointerActivations.push(nodeId),
});
const pointerGeneration = pointerTree.beginWindowRequest();
assert.equal(
  pointerTree.commitWindow(
    pointerGeneration,
    fixtureViews.pointer_collapsed,
  ),
  true,
);
const pointerRows = treeItems(pointerRoot);
const pointerContainer = pointerRows.find(
  (element) => element.dataset.nodeId === fixtureNodeIds.projection,
);
assert.ok(pointerContainer);
dispatchClick(pointerContainer.children[0]);
assert.deepEqual(pointerToggles, [[fixtureNodeIds.projection, true]]);
assert.deepEqual(pointerActivations, []);
assert.equal(pointerDocument.activeElement, pointerRoot);
assert.equal(
  pointerRoot.getAttribute("aria-activedescendant"),
  pointerContainer.id,
);
const expandedPointerRows = treeItems(pointerRoot);
const expandedContainer = expandedPointerRows.find(
  (element) => element.dataset.nodeId === fixtureNodeIds.projection,
);
const pointerLeaf = expandedPointerRows.find(
  (element) => element.dataset.nodeId === fixtureViews.pointer_expanded.rows[2].node_id,
);
assert.ok(expandedContainer);
assert.ok(pointerLeaf);
dispatchClick(expandedContainer.children[1]);
assert.deepEqual(pointerToggles, [[fixtureNodeIds.projection, true]]);
assert.deepEqual(pointerActivations, [fixtureNodeIds.projection]);
dispatchClick(pointerLeaf.children[0]);
assert.deepEqual(pointerToggles, [[fixtureNodeIds.projection, true]]);
assert.deepEqual(pointerActivations, [fixtureNodeIds.projection]);
dispatchClick(pointerLeaf);
assert.deepEqual(pointerActivations, [
  fixtureNodeIds.projection,
  pointerLeaf.dataset.nodeId,
]);
assert.equal(
  pointerRoot.getAttribute("aria-activedescendant"),
  pointerLeaf.id,
);

const triStateRoot = new TestDocument().createElement("div");
const triStateTree = createTree(triStateRoot);
const observedExpandedStates = [];
for (const name of [
  "pointer_expanded",
  "pointer_collapsed",
  "projected_empty",
]) {
  const generation = triStateTree.beginWindowRequest();
  assert.equal(triStateTree.commitWindow(generation, fixtureViews[name]), true);
  const projection = treeItems(triStateRoot).find(
    (element) => element.dataset.nodeId === fixtureNodeIds.projection,
  );
  assert.ok(projection);
  observedExpandedStates.push(projection.ariaExpanded ?? null);
}
assert.deepEqual(observedExpandedStates, ["true", "false", null]);

const keyTreeRoot = new TestDocument().createElement("div");
const keyToggles = [];
let keyTree;
keyTree = createTree(keyTreeRoot, {
  toggle: (nodeId, expanded) => {
    keyToggles.push([nodeId, expanded]);
    const generation = keyTree.beginWindowRequest();
    keyTree.commitWindow(
      generation,
      expanded
        ? fixtureViews.pointer_expanded
        : fixtureViews.pointer_collapsed,
    );
  },
});
const keyGeneration = keyTree.beginWindowRequest();
keyTreeRoot.focus();
keyTree.commitWindow(keyGeneration, fixtureViews.pointer_collapsed);
// Focus came before any row, and a window marks none (M2-B15 D): Home marks
// the first row.
assert.equal(keyTreeRoot.getAttribute("aria-activedescendant"), null);
dispatchKey(keyTreeRoot, "Home");
dispatchKey(keyTreeRoot, "ArrowDown");
dispatchKey(keyTreeRoot, "ArrowRight");
assert.deepEqual(keyToggles, [[fixtureNodeIds.projection, true]]);
dispatchKey(keyTreeRoot, "ArrowRight");
assert.equal(
  keyTreeRoot.getAttribute("aria-activedescendant"),
  treeItems(keyTreeRoot)[2].id,
);
dispatchKey(keyTreeRoot, "ArrowLeft");
assert.equal(
  keyTreeRoot.getAttribute("aria-activedescendant"),
  treeItems(keyTreeRoot)[1].id,
);
dispatchKey(keyTreeRoot, "ArrowLeft");
assert.deepEqual(keyToggles, [
  [fixtureNodeIds.projection, true],
  [fixtureNodeIds.projection, false],
]);

// M2-B15 B1: with a highlight callback, ArrowRight to an expanded row's first
// child and ArrowLeft to a row's parent move immediately. ArrowRight on a
// collapsed row and ArrowLeft on an expanded one expand or collapse locally.
{
  const travelRoot = new TestDocument().createElement("div");
  const travelToggles = [], travelHighlights = [];
  const travelTree = createTree(travelRoot, {
    toggle: (nodeId, expanded) => travelToggles.push([nodeId, expanded]),
    highlight: (...args) => travelHighlights.push(args),
  });
  travelRoot.focus();
  const expanded = fixtureViews.pointer_expanded;
  const parent = expanded.rows.find((row) => row.node_id === fixtureNodeIds.projection);
  const child = expanded.rows.find((row) => row.visible_index === parent.first_child_visible_index);
  const itemId = (nodeId) => treeItems(travelRoot).find((item) => item.dataset.nodeId === nodeId).id;
  travelTree.commitWindow(travelTree.beginWindowRequest(), expanded, parent.node_id);
  dispatchKey(travelRoot, "ArrowRight");
  assert.deepEqual(travelHighlights, [["replace", child.node_id, true, child.visible_index, parent.visible_index]],
    "ArrowRight names the first child from the active row");
  assert.equal(travelRoot.getAttribute("aria-activedescendant"), itemId(child.node_id));
  dispatchKey(travelRoot, "ArrowLeft");
  assert.deepEqual(travelHighlights.at(-1), ["replace", parent.node_id, true, parent.visible_index, child.visible_index],
    "ArrowLeft names the parent from the active row");
  assert.equal(travelRoot.getAttribute("aria-activedescendant"), itemId(parent.node_id));
  dispatchKey(travelRoot, "ArrowLeft");
  travelTree.commitWindow(travelTree.beginWindowRequest(), fixtureViews.pointer_collapsed, parent.node_id);
  dispatchKey(travelRoot, "ArrowRight");
  assert.deepEqual([travelToggles, travelHighlights.length],
    [[[parent.node_id, false], [parent.node_id, true]], 2], "expanding and collapsing stay local");
  travelTree.dispose();
}

const thrown = new Error("toggle sentinel");
const throwingRoot = new TestDocument().createElement("div");
const throwingActivations = [];
const throwingTree = createTree(throwingRoot, {
  toggle: () => {
    throw thrown;
  },
  activate: (nodeId) => throwingActivations.push(nodeId),
});
const throwingGeneration = throwingTree.beginWindowRequest();
throwingTree.commitWindow(throwingGeneration, {
  offset: 0,
  total: 1,
  rows: [localRow(0, "throwing-container", "Throwing container", {
    container: true,
  })],
});
const throwingEvent = clickEvent();
assert.throws(
  () => treeItems(throwingRoot)[0].children[0].dispatch(
    "click",
    throwingEvent,
  ),
  (error) => error === thrown,
);
assert.equal(throwingEvent.cancelBubble, true);
assert.deepEqual(throwingActivations, []);

dispatchKey(root, "ArrowRight");
assert.equal(
  root.getAttribute("aria-activedescendant"),
  firstRows[1].id,
);
dispatchKey(root, "Enter");
assert.deepEqual(activated, [fixtureNodeIds.projection]);
dispatchKey(root, "ArrowDown");
dispatchKey(root, "ArrowDown");
assert.equal(root.getAttribute("aria-activedescendant"), firstRows[3].id);
dispatchKey(root, "Enter");
assert.deepEqual(activated, [
  fixtureNodeIds.projection,
  fixtureNodeIds.layout_control,
]);
assert.deepEqual(toggled, []);
dispatchKey(root, "End");
assert.deepEqual(requested, [fixtureViews.maximum.total - 1]);
assert.equal(
  tree.commitWindow(requestedGeneration, fixtureViews.tail),
  true,
);
assert.equal(
  topSpacer.style.blockSize,
  `${fixtureViews.tail.offset * ROW_H}px`,
);
assert.equal(bottomSpacer.style.blockSize, "0px");
assert.equal(
  root.getAttribute("aria-activedescendant"),
  treeItems(root).at(-1).id,
);
dispatchKey(root, "Home");
assert.deepEqual(requested, [fixtureViews.maximum.total - 1, 0]);
assert.equal(
  tree.commitWindow(requestedGeneration, fixtureViews.head),
  true,
);
assert.equal(
  root.getAttribute("aria-activedescendant"),
  treeItems(root)[0].id,
);

// Active-descendant navigation scrolls only the tree viewport and only when
// the complete fixed-height row falls outside it.
const viewportRoot = new TestDocument().createElement("div");
viewportRoot.clientHeight = 2 * ROW_H;
const viewportTree = createTree(viewportRoot);
const viewportGeneration = viewportTree.beginWindowRequest();
viewportTree.commitWindow(viewportGeneration, fixtureWindow(0, 4));
viewportRoot.focus();
assert.equal(viewportRoot.scrollTop, 0);
dispatchKey(viewportRoot, "ArrowDown");
assert.equal(viewportRoot.scrollTop, 0);
viewportRoot.scrollTop = ROW_H;
dispatchKey(viewportRoot, "ArrowDown");
assert.equal(viewportRoot.scrollTop, ROW_H);
dispatchKey(viewportRoot, "ArrowDown");
assert.equal(viewportRoot.scrollTop, 2 * ROW_H);
dispatchKey(viewportRoot, "Home");
assert.equal(viewportRoot.scrollTop, 0);
assert.equal(
  viewportRoot.getAttribute("aria-activedescendant"),
  treeItems(viewportRoot)[0].id,
);

const pagedRoot = new TestDocument().createElement("div");
pagedRoot.clientHeight = 2 * ROW_H;
const pagedRequests = [];
let pagedGeneration = null;
let pagedTree;
pagedTree = createTree(pagedRoot, {
  requestIndex: (index, generation) => {
    pagedRequests.push(index);
    pagedGeneration = generation;
  },
});
const pagedInitial = pagedTree.beginWindowRequest();
pagedTree.commitWindow(pagedInitial, fixtureWindow(0, 2));
dispatchKey(pagedRoot, "End");
assert.deepEqual(pagedRequests, [fixtureViews.maximum.total - 1]);
assert.equal(pagedRoot.scrollTop, 0);
assert.equal(
  pagedTree.commitWindow(pagedGeneration, fixtureViews.tail),
  true,
);
assert.equal(
  pagedRoot.getAttribute("aria-activedescendant"),
  treeItems(pagedRoot).at(-1).id,
);
assert.equal(
  pagedRoot.scrollTop,
  (fixtureViews.tail.total * ROW_H) - pagedRoot.clientHeight,
);
dispatchKey(pagedRoot, "Home");
assert.deepEqual(pagedRequests, [fixtureViews.maximum.total - 1, 0]);
assert.equal(
  pagedTree.commitWindow(pagedGeneration, fixtureWindow(0, 2)),
  true,
);
assert.equal(pagedRoot.scrollTop, 0);

// A passive viewport resize is reconciled by the same coalesced frame as
// scroll paging. Enlarging without a scroll requests the newly exposed row.
const resizeDocument = new TestDocument();
const resizeRoot = resizeDocument.createElement("div");
resizeRoot.clientHeight = 2 * ROW_H;
const resizeRequests = [];
const resizeTree = createTree(resizeRoot, {
  requestIndex: (index, generation) => {
    resizeRequests.push({index, generation});
  },
});
assert.equal(resizeDocument.defaultView.resizeObservers.length, 1);
const [resizeObserver] = resizeDocument.defaultView.resizeObservers;
assert.deepEqual([...resizeObserver.targets], [resizeRoot]);
const resizeInitial = resizeTree.beginWindowRequest();
assert.equal(
  resizeTree.commitWindow(resizeInitial, fixtureWindow(0, 2)),
  true,
);
resizeDocument.defaultView.flushAnimationFrame();
assert.deepEqual(resizeRequests, []);
assert.deepEqual(
  treeItems(resizeRoot).map((element) => element.dataset.nodeId),
  fixtureViews.maximum.rows.slice(0, 2).map((row) => row.node_id),
);
assert.equal(resizeRoot.scrollTop, 0);
resizeRoot.clientHeight = 4 * ROW_H;
resizeDocument.defaultView.triggerResize(resizeRoot);
assert.equal(resizeDocument.defaultView.animationFrames.length, 1);
resizeDocument.defaultView.flushAnimationFrame();
assert.deepEqual(resizeRequests, [{index: 3, generation: 2}]);
assert.equal(
  resizeTree.commitWindow(2, fixtureWindow(0, 4)),
  true,
);
resizeDocument.defaultView.flushAnimationFrame();
assert.deepEqual(resizeRequests, [{index: 3, generation: 2}]);
assert.deepEqual(
  treeItems(resizeRoot).map((element) => element.dataset.nodeId),
  fixtureViews.maximum.rows.slice(0, 4).map((row) => row.node_id),
);
assert.equal(resizeRoot.children[0].style.blockSize, "0px");
assert.equal(treeItems(resizeRoot).length, 4);
assert.equal(resizeRoot.scrollTop, 0);
resizeRoot.clientHeight = 8 * ROW_H;
resizeDocument.defaultView.triggerResize(resizeRoot);
assert.equal(resizeDocument.defaultView.animationFrames.length, 1);
resizeTree.dispose();
resizeTree.dispose();
assert.equal(resizeObserver.disconnectCalls, 1);
assert.deepEqual([...resizeObserver.targets], []);
for (const name of ["keydown", "scroll", "focus"]) {
  assert.deepEqual(resizeRoot.listeners.get(name), []);
}
resizeDocument.defaultView.flushAnimationFrame();
resizeDocument.defaultView.triggerResize(resizeRoot);
resizeRoot.dispatch("scroll");
resizeDocument.defaultView.flushAnimationFrame();
assert.deepEqual(resizeRequests, [{index: 3, generation: 2}]);
assert.throws(
  () => resizeTree.beginWindowRequest(),
  /controller is disposed/,
);
assert.equal(resizeTree.commitWindow(2, unreadableWindow), false);
assert.equal(staleReads, 0);

// Scroll paging is last-state-wins and owns its request generations. The
// viewport can temporarily contain only a spacer, but it must not snap back
// when refocused during that gap. The active row stays on its node through
// every scroll (M2-B15 D): marked while a rendered row holds it, in view or
// not, detached while none does, and marked again when one does.
const scrollDocument = new TestDocument();
const scrollRoot = scrollDocument.createElement("div");
scrollRoot.clientHeight = 4 * ROW_H;
const scrollRequests = [];
const scrollActiveChanges = [];
const scrollCancellations = [];
let scrollTree;
scrollTree = createTree(scrollRoot, {
  activeChanged: (nodeId) => scrollActiveChanges.push(nodeId),
  requestCancelled: (generation) => {
    assert.equal(scrollTree.commitWindow(generation, unreadableWindow), false,
      "cancellation runs only after the retired generation is inert");
    scrollCancellations.push(generation);
  },
  requestIndex: (index, generation) => {
    scrollRequests.push({index, generation});
  },
});
const scrollInitial = scrollTree.beginWindowRequest();
assert.equal(
  scrollTree.commitWindow(scrollInitial, fixtureWindow(0, 4)),
  true,
);
scrollRoot.focus();
const scrollActiveNode = fixtureWindow(0, 4).rows[0].node_id;
assert.deepEqual(scrollActiveChanges, [scrollActiveNode]);
scrollDocument.defaultView.flushAnimationFrame();
assert.deepEqual(scrollRequests, []);

scrollRoot.scrollTop = 4 * ROW_H;
scrollRoot.dispatch("scroll");
scrollRoot.scrollTop = 8 * ROW_H;
scrollRoot.dispatch("scroll");
assert.equal(scrollDocument.defaultView.animationFrames.length, 1);
scrollDocument.defaultView.flushAnimationFrame();
assert.deepEqual(scrollRequests, [{index: 11, generation: 2}]);
assert.equal(scrollRoot.getAttribute("aria-activedescendant"), treeItems(scrollRoot)[0].id,
  "a scroll keeps the active row marked while it is rendered, out of view");
assert.deepEqual(scrollActiveChanges, [scrollActiveNode], "a viewport gap keeps the active node");
scrollRoot.focus();
assert.equal(scrollRoot.scrollTop, 8 * ROW_H, "focus does not reveal the active row");
assert.equal(scrollRoot.getAttribute("aria-activedescendant"), treeItems(scrollRoot)[0].id);

scrollRoot.dispatch("scroll");
scrollDocument.defaultView.flushAnimationFrame();
assert.deepEqual(scrollRequests, [{index: 11, generation: 2}]);

scrollRoot.scrollTop = 12 * ROW_H;
scrollRoot.dispatch("scroll");
scrollDocument.defaultView.flushAnimationFrame();
assert.deepEqual(scrollRequests, [{index: 11, generation: 2}],
  "new scroll demand shares the in-flight generation");
assert.equal(scrollTree.commitWindow(2, fixtureWindow(8, 4)), false,
  "a disjoint reply cannot replace the current viewport");
scrollDocument.defaultView.flushAnimationFrame();
assert.deepEqual(scrollRequests, [
  {index: 11, generation: 2},
  {index: 15, generation: 3},
]);
assert.deepEqual(scrollCancellations, []);
assert.equal(scrollTree.commitWindow(2, unreadableWindow), false);
assert.equal(staleReads, 0);
assert.deepEqual(scrollActiveChanges, [scrollActiveNode], "stale windows cannot publish another active identity");

scrollRoot.scrollTop = 0;
scrollRoot.dispatch("scroll");
scrollDocument.defaultView.flushAnimationFrame();
assert.equal(
  scrollRoot.getAttribute("aria-activedescendant"),
  treeItems(scrollRoot)[0].id,
);
assert.deepEqual(scrollRequests, [
  {index: 11, generation: 2},
  {index: 15, generation: 3},
]);
assert.equal(scrollTree.commitWindow(3, unreadableWindow), false);
assert.deepEqual(scrollCancellations, [3], "covered return emits a cancellation without another request");
assert.equal(staleReads, 0);

scrollRoot.scrollTop = 4 * ROW_H;
scrollRoot.dispatch("scroll");
scrollDocument.defaultView.flushAnimationFrame();
const trailingRequest = scrollRequests.at(-1);
assert.deepEqual(trailingRequest, {index: 7, generation: 5});
assert.equal(
  scrollTree.commitWindow(trailingRequest.generation, fixtureWindow(4, 4)),
  true,
);
assert.equal(scrollRoot.scrollTop, 4 * ROW_H);
assert.deepEqual(scrollCancellations, [3], "successful commits do not emit cancellation");
assert.deepEqual(
  treeItems(scrollRoot).map((element) => element.dataset.nodeId),
  fixtureViews.maximum.rows.slice(4, 8).map((rowValue) => rowValue.node_id),
);
assert.equal(scrollRoot.getAttribute("aria-activedescendant"), null,
  "a scroll read marks no row in place of the active one");
assert.deepEqual(scrollActiveChanges, [scrollActiveNode]);
scrollDocument.defaultView.flushAnimationFrame();
assert.deepEqual(scrollRequests.at(-1), trailingRequest);

scrollRoot.scrollTop = 0;
scrollRoot.dispatch("scroll");
scrollDocument.defaultView.flushAnimationFrame();
const leadingRequest = scrollRequests.at(-1);
assert.deepEqual(leadingRequest, {index: 0, generation: 6});
assert.equal(
  scrollTree.commitWindow(leadingRequest.generation, fixtureWindow(0, 4)),
  true,
);
scrollDocument.defaultView.flushAnimationFrame();

// An external projection request cannot be superseded from its stale DOM.
const externalGeneration = scrollTree.beginWindowRequest();
scrollRoot.scrollTop = 20 * ROW_H;
scrollRoot.dispatch("scroll");
scrollDocument.defaultView.flushAnimationFrame();
assert.deepEqual(scrollRequests.at(-1), leadingRequest);
assert.equal(
  scrollTree.commitWindow(externalGeneration, fixtureWindow(20, 4)),
  true,
);
scrollDocument.defaultView.flushAnimationFrame();
assert.deepEqual(scrollRequests.at(-1), leadingRequest);

// A scroll frame queued before a keyboard request is stale and cannot cancel
// it. A scroll observed after a keyboard request is newer user intent.
scrollRoot.scrollTop = 24 * ROW_H;
scrollRoot.dispatch("scroll");
dispatchKey(scrollRoot, "End");
const endRequest = scrollRequests.at(-1);
assert.deepEqual(endRequest, {
  index: fixtureViews.maximum.total - 1,
  generation: 8,
});
scrollDocument.defaultView.flushAnimationFrame();
assert.equal(
  scrollTree.commitWindow(endRequest.generation, fixtureViews.tail),
  true,
);
assert.equal(scrollRoot.scrollTop, fixtureViews.tail.offset * ROW_H);
scrollDocument.defaultView.flushAnimationFrame();

const resetGeneration = scrollTree.beginWindowRequest();
assert.equal(
  scrollTree.commitWindow(resetGeneration, fixtureWindow(20, 4)),
  true,
);
scrollDocument.defaultView.flushAnimationFrame();
dispatchKey(scrollRoot, "End");
const supersededKeyboard = scrollRequests.at(-1);
scrollRoot.scrollTop = 21 * ROW_H;
scrollRoot.dispatch("scroll");
scrollDocument.defaultView.flushAnimationFrame();
const newerScroll = scrollRequests.at(-1);
assert.equal(newerScroll.index, 24);
assert.ok(newerScroll.generation > supersededKeyboard.generation);
assert.equal(
  scrollTree.commitWindow(supersededKeyboard.generation, unreadableWindow),
  false,
);
assert.equal(staleReads, 0);
assert.equal(
  scrollTree.commitWindow(newerScroll.generation, fixtureWindow(21, 4)),
  true,
);
assert.equal(scrollRoot.scrollTop, 21 * ROW_H);
// The reset window keeps the End row active off the window rather than a
// nearby row, and so does the scroll read that follows (M2-B15 D).
assert.equal(scrollRoot.getAttribute("aria-activedescendant"), null);
assert.equal(scrollActiveChanges.at(-1), fixtureViews.tail.rows.at(-1).node_id,
  "a scroll read keeps the End row active off the window");

// A scroll wholly inside the current window neither requests a page, nor
// activates a node, nor moves the active row, which stays marked out of
// view (M2-B15 D).
const coveredDocument = new TestDocument();
const coveredRoot = coveredDocument.createElement("div");
coveredRoot.clientHeight = 4 * ROW_H;
const coveredRequests = [];
const coveredActivations = [];
const coveredTree = createTree(coveredRoot, {
  requestIndex: (...value) => coveredRequests.push(value),
  activate: (...value) => coveredActivations.push(value),
});
const coveredGeneration = coveredTree.beginWindowRequest();
coveredTree.commitWindow(coveredGeneration, fixtureWindow(0, 8));
coveredRoot.focus();
coveredDocument.defaultView.flushAnimationFrame();
coveredRoot.scrollTop = 4 * ROW_H;
coveredRoot.dispatch("scroll");
coveredDocument.defaultView.flushAnimationFrame();
assert.deepEqual(coveredRequests, []);
assert.deepEqual(coveredActivations, []);
assert.equal(coveredRoot.scrollTop, 4 * ROW_H);
assert.equal(
  coveredRoot.getAttribute("aria-activedescendant"),
  treeItems(coveredRoot)[0].id,
);

// Exact and fractional viewport boundaries select only an intersected spacer.
const boundaryDocument = new TestDocument();
const boundaryRoot = boundaryDocument.createElement("div");
boundaryRoot.clientHeight = 4 * ROW_H;
const boundaryRequests = [];
const boundaryTree = createTree(boundaryRoot, {
  requestIndex: (index, generation) => {
    boundaryRequests.push({index, generation});
  },
});
const boundaryInitial = boundaryTree.beginWindowRequest();
boundaryTree.commitWindow(boundaryInitial, fixtureWindow(0, 4));
boundaryDocument.defaultView.flushAnimationFrame();
boundaryRoot.dispatch("scroll");
boundaryDocument.defaultView.flushAnimationFrame();
assert.deepEqual(boundaryRequests, []);
boundaryRoot.scrollTop = 0.25;
boundaryRoot.dispatch("scroll");
boundaryDocument.defaultView.flushAnimationFrame();
assert.deepEqual(boundaryRequests, [{index: 4, generation: 2}]);
boundaryRoot.scrollTop = 0;
boundaryRoot.dispatch("scroll");
boundaryDocument.defaultView.flushAnimationFrame();
assert.equal(boundaryTree.commitWindow(2, unreadableWindow), false);
const boundaryReset = boundaryTree.beginWindowRequest();
boundaryRoot.scrollTop = 4 * ROW_H;
boundaryTree.commitWindow(boundaryReset, fixtureWindow(4, 4));
boundaryDocument.defaultView.flushAnimationFrame();
boundaryRoot.dispatch("scroll");
boundaryDocument.defaultView.flushAnimationFrame();
assert.equal(boundaryRequests.length, 1);
boundaryRoot.scrollTop = (4 * ROW_H) - 0.25;
boundaryRoot.dispatch("scroll");
boundaryDocument.defaultView.flushAnimationFrame();
assert.deepEqual(boundaryRequests.at(-1), {index: 3, generation: 5});

// A throwing request callback leaves the old DOM and scroll position intact,
// keeps prior generations stale, and permits a later scroll retry.
const callbackError = new Error("request sentinel");
const throwingRequestDocument = new TestDocument();
const throwingRequestRoot = throwingRequestDocument.createElement("div");
throwingRequestRoot.clientHeight = 4 * ROW_H;
const throwingRequests = [];
let throwRequest = true;
const throwingRequestTree = createTree(throwingRequestRoot, {
  requestIndex: (index, generation) => {
    throwingRequests.push({index, generation});
    if (throwRequest) {
      throwRequest = false;
      throw callbackError;
    }
  },
});
const throwingRequestInitial = throwingRequestTree.beginWindowRequest();
throwingRequestTree.commitWindow(
  throwingRequestInitial,
  fixtureWindow(0, 4),
);
throwingRequestDocument.defaultView.flushAnimationFrame();
throwingRequestRoot.scrollTop = 4 * ROW_H;
throwingRequestRoot.dispatch("scroll");
const throwingFingerprint = fingerprint(throwingRequestRoot);
assert.throws(
  () => throwingRequestDocument.defaultView.flushAnimationFrame(),
  (error) => error === callbackError,
);
assert.equal(throwingRequestRoot.scrollTop, 4 * ROW_H);
assert.deepEqual(fingerprint(throwingRequestRoot), throwingFingerprint);
assert.equal(
  throwingRequestTree.commitWindow(throwingRequestInitial, unreadableWindow),
  false,
);
throwingRequestRoot.dispatch("scroll");
throwingRequestDocument.defaultView.flushAnimationFrame();
assert.deepEqual(throwingRequests, [
  {index: 7, generation: 2},
  {index: 7, generation: 3},
]);

// A malformed current response is read completely before mounted geometry or
// active state changes, and the same generation remains retryable.
const atomicDocument = new TestDocument();
const atomicRoot = atomicDocument.createElement("div");
atomicRoot.clientHeight = 2 * ROW_H;
const atomicTree = createTree(atomicRoot);
const atomicInitial = atomicTree.beginWindowRequest();
atomicTree.commitWindow(atomicInitial, fixtureWindow(0, 2));
atomicDocument.defaultView.flushAnimationFrame();
atomicRoot.scrollTop = ROW_H;
const atomicGeneration = atomicTree.beginWindowRequest();
const atomicFingerprint = fingerprint(atomicRoot);
const atomicActiveDescendant = atomicRoot.getAttribute("aria-activedescendant");
const atomicActiveFlags = treeItems(atomicRoot).map(
  (element) => element.dataset.active ?? null,
);
const malformedRow = new Proxy(fixtureViews.maximum.rows[1], {
  get(target, property, receiver) {
    if (property === "set_size") {
      throw callbackError;
    }
    return Reflect.get(target, property, receiver);
  },
});
assert.throws(
  () => atomicTree.commitWindow(atomicGeneration, {
    offset: 1,
    total: fixtureViews.maximum.total,
    rows: [malformedRow],
  }),
  (error) => error === callbackError,
);
assert.equal(atomicRoot.scrollTop, ROW_H);
assert.deepEqual(fingerprint(atomicRoot), atomicFingerprint);
assert.equal(
  atomicRoot.getAttribute("aria-activedescendant"),
  atomicActiveDescendant,
);
assert.deepEqual(
  treeItems(atomicRoot).map((element) => element.dataset.active ?? null),
  atomicActiveFlags,
);
assert.equal(
  atomicTree.commitWindow(atomicGeneration, fixtureWindow(1, 2)),
  true,
);
// Stripes follow visible_index, not DOM order, so an odd window offset keeps them.
assert.deepEqual(
  treeItems(atomicRoot).map((element) => [element.id.split("-row-")[1], element.dataset.stripe ?? null]),
  [["1", "true"], ["2", null]],
  "a window at offset 1 marks index 1 and not index 2",
);

// Enter is newer than an in-flight passive page and invalidates that response.
const intentDocument = new TestDocument();
const intentRoot = intentDocument.createElement("div");
intentRoot.clientHeight = 4 * ROW_H;
const intentRequests = [];
const intentActivations = [];
const intentTree = createTree(intentRoot, {
  requestIndex: (index, generation) => {
    intentRequests.push({index, generation});
  },
  activate: (nodeId) => intentActivations.push(nodeId),
});
const intentInitial = intentTree.beginWindowRequest();
intentTree.commitWindow(intentInitial, fixtureWindow(0, 4));
intentRoot.focus();
intentDocument.defaultView.flushAnimationFrame();
intentRoot.scrollTop = ROW_H;
intentRoot.dispatch("scroll");
intentDocument.defaultView.flushAnimationFrame();
const passiveIntentRequest = intentRequests.at(-1);
assert.equal(passiveIntentRequest.index, 4);
// The scroll left the active row, row 0, wholly out of view: Enter reveals
// it and acts on it (M2-B15 D), not on a row the scroll passed to.
dispatchKey(intentRoot, "Enter");
assert.deepEqual(intentActivations, [fixtureWindow(0, 4).rows[0].node_id]);
assert.equal(intentRoot.scrollTop, 0);
assert.equal(
  intentTree.commitWindow(passiveIntentRequest.generation, unreadableWindow),
  false,
);

// A delayed event from a rendered-key programmatic reveal cannot masquerade
// as a newer user scroll and cancel a subsequent off-window key request.
const programDocument = new TestDocument();
const programRoot = programDocument.createElement("div");
programRoot.clientHeight = 4 * ROW_H;
const programRequests = [];
const programTree = createTree(programRoot, {
  requestIndex: (index, generation) => {
    programRequests.push({index, generation});
  },
});
const programInitial = programTree.beginWindowRequest();
programTree.commitWindow(programInitial, fixtureWindow(0, 8));
programRoot.focus();
programDocument.defaultView.flushAnimationFrame();
for (let index = 0; index < 4; index += 1) {
  dispatchKey(programRoot, "ArrowDown");
}
assert.equal(programRoot.scrollTop, ROW_H);
dispatchKey(programRoot, "End");
const programKeyboard = programRequests.at(-1);
programRoot.dispatch("scroll");
programDocument.defaultView.flushAnimationFrame();
assert.deepEqual(programRequests, [programKeyboard]);
assert.equal(
  programTree.commitWindow(programKeyboard.generation, fixtureViews.tail),
  true,
);

const shortDocument = new TestDocument();
const shortRoot = shortDocument.createElement("div");
shortRoot.clientHeight = ROW_H - 1;
const shortTree = createTree(shortRoot);
const shortGeneration = shortTree.beginWindowRequest();
shortTree.commitWindow(shortGeneration, fixtureWindow(0, 1));
shortDocument.defaultView.flushAnimationFrame();
assert.equal(shortRoot.getAttribute("aria-activedescendant"), null);

// A valid narrow response is terminal for the viewport snapshot that asked
// for it. It cannot alternate missing endpoints without a newer scroll.
const narrowDocument = new TestDocument();
const narrowRoot = narrowDocument.createElement("div");
narrowRoot.clientHeight = 4 * ROW_H;
narrowRoot.clampScrollOnMutation = true;
const narrowRequests = [];
const narrowTree = createTree(narrowRoot, {
  requestIndex: (index, generation) => {
    narrowRequests.push({index, generation});
  },
});
const narrowInitial = narrowTree.beginWindowRequest();
narrowTree.commitWindow(narrowInitial, fixtureWindow(0, 4));
narrowRoot.focus();
narrowDocument.defaultView.flushAnimationFrame();
narrowRoot.scrollTop = 4 * ROW_H;
narrowRoot.dispatch("scroll");
narrowDocument.defaultView.flushAnimationFrame();
assert.deepEqual(narrowRequests, [{index: 7, generation: 2}]);
narrowRoot.dispatch("scroll");
assert.equal(narrowDocument.defaultView.animationFrames.length, 1);
assert.equal(narrowTree.commitWindow(2, fixtureWindow(7, 1)), true);
assert.equal(narrowRoot.scrollTop, 4 * ROW_H);
// The scroll read chooses no row: the active row, row 0, stays off the window
// (M2-B15 D).
assert.equal(narrowRoot.getAttribute("aria-activedescendant"), null,
  "a scroll read marks no row in place of the active one");
narrowDocument.defaultView.flushAnimationFrame();
assert.equal(narrowDocument.defaultView.animationFrames.length, 0);
narrowRoot.dispatch("scroll");
assert.equal(narrowDocument.defaultView.animationFrames.length, 0);
assert.deepEqual(narrowRequests, [{index: 7, generation: 2}]);

// Moving while an overlapping read is in flight accepts its rows immediately
// and preserves the current viewport; the active row stays on its node, off
// the window (M2-B15 D).
const movingDocument = new TestDocument();
const movingRoot = movingDocument.createElement("div");
movingRoot.clientHeight = 4 * ROW_H;
const movingRequests = [];
const movingTree = createTree(movingRoot, {
  requestIndex: (index, generation) => movingRequests.push({index, generation}),
});
movingTree.commitWindow(movingTree.beginWindowRequest(), fixtureWindow(0, 4));
movingRoot.focus();
movingDocument.defaultView.flushAnimationFrame();
movingRoot.scrollTop = 4 * ROW_H;
movingRoot.dispatch("scroll");
movingDocument.defaultView.flushAnimationFrame();
for (const index of [5, 6, 7, 8]) {
  movingRoot.scrollTop = index * ROW_H;
  movingRoot.dispatch("scroll");
  movingDocument.defaultView.flushAnimationFrame();
}
assert.equal(movingRequests.length, 1);
assert.equal(movingTree.commitWindow(movingRequests[0].generation, fixtureWindow(4, 12)), true);
assert.equal(movingRoot.scrollTop, 8 * ROW_H);
assert.equal(movingRoot.getAttribute("aria-activedescendant"), null);
movingDocument.defaultView.flushAnimationFrame();
assert.equal(movingRequests.length, 1, "a covering response needs no follow-up read");
movingRoot.scrollTop = 16 * ROW_H;
movingRoot.dispatch("scroll");
movingDocument.defaultView.flushAnimationFrame();
movingRoot.scrollTop = 18 * ROW_H;
movingRoot.dispatch("scroll");
movingDocument.defaultView.flushAnimationFrame();
assert.equal(movingRequests.length, 2);
assert.equal(movingTree.commitWindow(movingRequests[1].generation, fixtureWindow(16, 4)), true);
movingDocument.defaultView.flushAnimationFrame();
assert.equal(movingRequests.length, 3, "partial overlap is adopted then requests remaining coverage");
assert.equal(movingRequests[2].index, 21);
const movingExternal = movingTree.beginWindowRequest();
assert.equal(movingTree.finishWindowRequest(movingRequests[2].generation), false,
  "a stale failed read cannot settle a newer external request");
assert.equal(movingTree.commitWindow(movingExternal, fixtureWindow(18, 4)), true);

// Failure reconciles one newer viewport demand, but never retries at rest.
movingRoot.scrollTop = 28 * ROW_H;
movingRoot.dispatch("scroll");
movingDocument.defaultView.flushAnimationFrame();
const movingFailure = movingRequests.at(-1).generation;
movingRoot.scrollTop = 32 * ROW_H;
movingRoot.dispatch("scroll");
const beforeMovingFailure = movingRequests.length;
assert.equal(movingTree.finishWindowRequest(movingFailure), true);
movingDocument.defaultView.flushAnimationFrame();
assert.equal(movingRequests.length, beforeMovingFailure + 1,
  "a failed read reconciles demand that moved while it was running");
movingTree.finishWindowRequest(movingRequests.at(-1).generation);
movingDocument.defaultView.flushAnimationFrame();
assert.equal(movingRequests.length, beforeMovingFailure + 1,
  "unchanged failed demand remains settled");



// A changed viewport observed while that narrow response is in flight still
// receives one new last-state-wins request and can converge normally.
const changedDocument = new TestDocument();
const changedRoot = changedDocument.createElement("div");
changedRoot.clientHeight = 4 * ROW_H;
const changedRequests = [];
const changedTree = createTree(changedRoot, {
  requestIndex: (index, generation) => {
    changedRequests.push({index, generation});
  },
});
const changedInitial = changedTree.beginWindowRequest();
changedTree.commitWindow(changedInitial, fixtureWindow(0, 4));
changedDocument.defaultView.flushAnimationFrame();
changedRoot.scrollTop = 4 * ROW_H;
changedRoot.dispatch("scroll");
changedDocument.defaultView.flushAnimationFrame();
assert.deepEqual(changedRequests, [{index: 7, generation: 2}]);
changedRoot.scrollTop = 8 * ROW_H;
changedRoot.dispatch("scroll");
assert.equal(changedTree.commitWindow(2, fixtureWindow(7, 1)), false);
changedDocument.defaultView.flushAnimationFrame();
assert.deepEqual(changedRequests, [
  {index: 7, generation: 2},
  {index: 11, generation: 3},
]);
assert.equal(changedTree.commitWindow(3, fixtureWindow(8, 4)), true);
assert.equal(changedDocument.defaultView.animationFrames.length, 0);
assert.equal(changedRoot.scrollTop, 8 * ROW_H);

const unmeasuredRoot = new TestDocument().createElement("div");
unmeasuredRoot.scrollTop = 17;
const unmeasuredTree = createTree(unmeasuredRoot);
const unmeasuredGeneration = unmeasuredTree.beginWindowRequest();
unmeasuredTree.commitWindow(unmeasuredGeneration, fixtureWindow(5, 1));
// A click marks the row; an unmeasured viewport cannot reveal it.
dispatchClick(treeItems(unmeasuredRoot)[0]);
assert.equal(unmeasuredRoot.getAttribute("aria-activedescendant"), treeItems(unmeasuredRoot)[0].id);
assert.equal(unmeasuredRoot.scrollTop, 17);
unmeasuredRoot.clientHeight = ROW_H;
unmeasuredRoot.focus();
assert.equal(unmeasuredRoot.scrollTop, 17, "focus never scrolls the list to its active row (M2-B15 D)");

// A compact invocation shares every spacer, reveal and viewport calculation.
const compactDocument = new TestDocument();
const compactRoot = compactDocument.createElement("div");
compactRoot.clientHeight = 2 * 24;
const compactRequests = [];
const compactTree = createTree(compactRoot, {
  requestIndex: (index, generation) => compactRequests.push({index, generation}),
}, 24);
const compactGeneration = compactTree.beginWindowRequest();
compactTree.commitWindow(compactGeneration, fixtureWindow(0, 4));
compactRoot.focus();
compactDocument.defaultView.flushAnimationFrame();
assert.equal(compactRoot.style.getPropertyValue("--row-h"), "24px");
assert.equal(compactRoot.children.at(-1).style.blockSize, `${(fixtureWindow(0, 4).total - 4) * 24}px`);
dispatchKey(compactRoot, "ArrowDown");
dispatchKey(compactRoot, "ArrowDown");
assert.equal(compactRoot.scrollTop, 24);
// The reveal's own scroll event; the next scroll is programmatic, not manual.
compactRoot.dispatch("scroll");
compactRoot.scrollTop = 4 * 24;
compactRoot.dispatch("scroll");
compactDocument.defaultView.flushAnimationFrame();
assert.deepEqual(compactRequests, [{index: 5, generation: 2}]);
// The active row, row 2, stays marked out of view, then detached off the
// window; no scroll moves it (M2-B15 D).
assert.equal(compactRoot.getAttribute("aria-activedescendant"), treeItems(compactRoot)[2].id);
assert.equal(compactTree.commitWindow(2, fixtureWindow(4, 4)), true);
assert.equal(compactRoot.children[0].style.blockSize, `${4 * 24}px`);
assert.equal(compactRoot.scrollTop, 4 * 24);
assert.equal(compactRoot.getAttribute("aria-activedescendant"), null);
const compactStale = compactTree.beginWindowRequest();
const compactCurrent = compactTree.beginWindowRequest();
assert.equal(compactTree.commitWindow(compactStale, unreadableWindow), false);
assert.equal(compactTree.commitWindow(compactCurrent, fixtureWindow(4, 4)), true);
compactTree.dispose();

// An outer viewport keeps tree semantics while reserving the sticky header.
const outerDocument = new TestDocument();
const outerViewport = outerDocument.createElement("div");
const outerRoot = outerDocument.createElement("div");
outerViewport.append(outerRoot);
outerViewport.clientHeight = 3 * 24; // Header plus two complete rows.
outerRoot.clientHeight = 1000 * 24; // Content height is never the viewport.
const outerRequests = [];
const outerTree = createTree(outerRoot, {
  requestIndex: (index, generation) => outerRequests.push({index, generation}),
}, 24, outerViewport, 24);
outerTree.commitWindow(outerTree.beginWindowRequest(), fixtureWindow(0, 4));
outerRoot.focus();
outerDocument.defaultView.flushAnimationFrame();
dispatchKey(outerRoot, "ArrowDown");
dispatchKey(outerRoot, "ArrowDown");
assert.equal(outerViewport.scrollTop, 24, "bottom reveal reserves the header height");
assert.equal(outerRoot.scrollTop, 0, "the semantic root never scrolls");
dispatchKey(outerRoot, "Home");
assert.equal(outerViewport.scrollTop, 0, "top reveal leaves the row below the header");
// The reveal's own scroll event; the next scroll is programmatic, not manual.
outerViewport.dispatch("scroll");
outerViewport.scrollTop = 4 * 24;
outerViewport.dispatch("scroll");
outerDocument.defaultView.flushAnimationFrame();
assert.deepEqual(outerRequests, [{index: 5, generation: 2}]);
// Home's row stays marked out of view, then detached off the window (M2-B15 D).
assert.equal(outerRoot.getAttribute("aria-activedescendant"), treeItems(outerRoot)[0].id);
assert.equal(outerTree.commitWindow(2, fixtureWindow(4, 4)), true);
assert.equal(outerViewport.scrollTop, 4 * 24, "page adoption preserves outer scrolling");
assert.equal(outerRoot.getAttribute("aria-activedescendant"), null);
outerTree.dispose();
outerViewport.scrollTop = 20 * 24;
outerViewport.dispatch("scroll");
outerDocument.defaultView.flushAnimationFrame();
assert.equal(outerRequests.length, 1, "disposal detaches the outer listener");

// Passive Follow retains identity independently of the loaded window and DOM.
const passiveDocument = new TestDocument();
const passiveRoot = passiveDocument.createElement("div");
passiveRoot.clientHeight = 2 * ROW_H;
const passiveChanges = [];
const passiveTree = createTree(passiveRoot, {activeChanged: nodeId => passiveChanges.push(nodeId)});
passiveTree.commitWindow(passiveTree.beginWindowRequest(), fixtureWindow(0, 4));
passiveRoot.focus();
const retiredPassiveGeneration = passiveTree.beginWindowRequest();
const acceptedOrdinaryGeneration = passiveTree.beginWindowRequest();
assert.equal(passiveTree.commitPassiveWindow(retiredPassiveGeneration, unreadableWindow), false);
const ordinaryChangeCount = passiveChanges.length;
passiveTree.commitWindow(acceptedOrdinaryGeneration, fixtureWindow(200, 4));
assert.deepEqual([passiveRoot.getAttribute("aria-activedescendant"), passiveChanges.length], [null, ordinaryChangeCount],
  "an ordinary window without the active node keeps it, never a nearby row");
passiveTree.commitWindow(passiveTree.beginWindowRequest(), fixtureWindow(0, 4));
const passiveActive = passiveRoot.getAttribute("aria-activedescendant");
const passiveNode = treeItems(passiveRoot).find(row => row.id === passiveActive).dataset.nodeId;
const passiveChangeCount = passiveChanges.length;
passiveTree.commitPassiveWindow(passiveTree.beginWindowRequest(), fixtureWindow(0, 4));
passiveTree.setPassiveScrollOffset(2);
passiveRoot.dispatch("scroll");
passiveDocument.defaultView.flushAnimationFrame();
assert.equal(passiveRoot.getAttribute("aria-activedescendant"), passiveActive);
const retainedPassiveTop = passiveRoot.scrollTop;
passiveRoot.dispatch("focus");
assert.equal(passiveRoot.scrollTop, retainedPassiveTop,
  "passive focus restoration cannot undo a current-item reveal");
passiveTree.commitPassiveWindow(passiveTree.beginWindowRequest(), fixtureWindow(200, 4));
passiveTree.setPassiveScrollOffset(200);
passiveRoot.dispatch("scroll");
passiveDocument.defaultView.flushAnimationFrame();
assert.equal(passiveRoot.getAttribute("aria-activedescendant"), null);
assert.equal(passiveChanges.length, passiveChangeCount, "off-window publication never clears identity");
passiveTree.commitWindow(passiveTree.beginWindowRequest(), fixtureWindow(200, 4));
passiveDocument.defaultView.flushAnimationFrame();
passiveRoot.dispatch("focus");
assert.equal(passiveRoot.getAttribute("aria-activedescendant"), null,
  "off-window identity has no detached ARIA target");
const offWindowTop = passiveRoot.scrollTop;
passiveTree.cancelNavigation();
for (const key of ["Tab", "Shift", "x"]) passiveRoot.dispatch("keydown", {key});
passiveDocument.defaultView.flushAnimationFrame();
passiveRoot.dispatch("focus");
assert.equal(passiveRoot.scrollTop, offWindowTop, "focus and unrelated keys never reveal the retained row");
passiveTree.commitWindow(passiveTree.beginWindowRequest(), fixtureWindow(0, 4));
assert.equal(passiveRoot.getAttribute("aria-activedescendant"), passiveActive, "row return restores ARIA");
assert.equal(passiveChanges.length, passiveChangeCount);
passiveTree.commitWindow(passiveTree.beginWindowRequest(), {...fixtureWindow(200, 4),
  anchor_node_id:passiveNode, anchor_visible_index:17});
assert.equal(passiveRoot.getAttribute("aria-activedescendant"), null, "an exact off-window anchor retains identity");
passiveTree.commitWindow(passiveTree.beginWindowRequest(), {...fixtureWindow(200, 4),
  anchor_node_id:passiveNode, anchor_visible_index:null});
assert.equal(passiveChanges.at(-1), null, "exact view absence clears identity without a replacement");
dispatchKey(passiveRoot, "Home");
passiveTree.dispose();

// Passive Follow keeps a loaded edge target visible without an incidental read.
const followDocument = new TestDocument();
const followRoot = followDocument.createElement("div");
followRoot.clientHeight = 8 * ROW_H;
const followRequests = [];
const followTree = createTree(followRoot, {
  requestIndex: index => followRequests.push(index),
});
followTree.commitWindow(followTree.beginWindowRequest(), fixtureWindow(0, 256));
followRoot.focus();
const followActive = followRoot.getAttribute("aria-activedescendant");
followTree.commitPassiveWindow(followTree.beginWindowRequest(), fixtureWindow(0, 256));
let followHeight = followRoot.clientHeight;
let followHeightReads = 0;
Object.defineProperty(followRoot, "clientHeight", {
  get() { followHeightReads += 1; return followHeight; },
  set(value) { followHeight = value; },
});
followTree.setPassiveScrollOffset(253);
assert.equal(followHeightReads, 0, "Follow reuses measured geometry instead of forcing layout");
followRoot.dispatch("scroll");
followDocument.defaultView.flushAnimationFrame();
assert.equal(followRoot.scrollTop, 248 * ROW_H);
assert.ok(255 * ROW_H < followRoot.scrollTop + followRoot.clientHeight,
  "the last loaded target stays visible");
assert.deepEqual(followRequests, [], "loaded-edge Follow does not bypass the read cadence");
assert.equal(followRoot.getAttribute("aria-activedescendant"), followActive);
followRoot.clientHeight = 16 * ROW_H;
followDocument.defaultView.triggerResize(followRoot);
const resizedHeightReads = followHeightReads;
followTree.setPassiveScrollOffset(253);
assert.equal(followRoot.scrollTop, 240 * ROW_H, "resized viewport constrains Follow to loaded coverage");
assert.equal(followHeightReads, resizedHeightReads, "resized Follow uses observer geometry");
followRoot.clientHeight = 20 * ROW_H;
const beforeResizedFollowReads = followHeightReads;
followTree.setPassiveScrollOffset(253);
assert.equal(followHeightReads, beforeResizedFollowReads,
  "Follow does not synchronously remeasure a positive cached viewport");
followDocument.defaultView.flushAnimationFrame();
assert.equal(followRoot.scrollTop, 236 * ROW_H,
  "the existing frame reclamps Follow after resize before observer delivery");
assert.deepEqual(followRequests, [], "resizing before the Follow frame cannot request unloaded tail rows");
followRoot.clientHeight = 24 * ROW_H;
followTree.setPassiveScrollOffset(253);
followRoot.dispatch("wheel");
followRoot.scrollTop = 100 * ROW_H;
followRoot.dispatch("scroll");
followDocument.defaultView.flushAnimationFrame();
assert.equal(followRoot.scrollTop, 100 * ROW_H, "manual scrolling retires the pending Follow correction");
endGesture(followDocument);
followRoot.clientHeight = 0;
followDocument.defaultView.triggerResize(followRoot);
followRoot.clientHeight = 8 * ROW_H;
followTree.setPassiveScrollOffset(253);
assert.equal(followRoot.scrollTop, 248 * ROW_H,
  "first visible Follow measures a hidden viewport before its observer fires");
followDocument.defaultView.triggerResize(followRoot);
followTree.setPassiveScrollOffset(253);
assert.equal(followRoot.scrollTop, 248 * ROW_H, "hidden-to-visible observation restores Follow geometry");
followRoot.scrollTop = 260 * ROW_H;
followRoot.dispatch("scroll");
followDocument.defaultView.flushAnimationFrame();
assert.equal(followRequests.length, 1, "user scrolling still requests missing rows");
followTree.commitPassiveWindow(followTree.beginWindowRequest(), fixtureWindow(200, 4));
followTree.setPassiveScrollOffset(200);
followRoot.dispatch("scroll");
followDocument.defaultView.flushAnimationFrame();
assert.equal(followRoot.scrollTop, 200 * ROW_H);
assert.equal(followRequests.length, 2, "a short window still requests viewport coverage");
followTree.dispose();

// A queued passive correction never takes ownership back from newer input,
// publication, or controller retirement.
const {createTableController} = await import(tableControllerUrl);
for (const retirement of ["wheel", "keyboard", "programmatic", "request", "publication", "hidden", "reset", "dispose"]) {
  const owner = new TestDocument();
  const viewport = owner.createElement("div");
  viewport.clientHeight = 8 * ROW_H;
  const requests = [];
  const controller = createTableController(viewport, ROW_H, 0,
    {requestIndex: index => requests.push(index)});
  controller.setWindow(fixtureWindow(0, 256));
  owner.defaultView.flushAnimationFrame();
  controller.setFollowScrollTop(253 * ROW_H);
  viewport.clientHeight = 20 * ROW_H;
  if (retirement === "wheel") viewport.dispatch("wheel");
  if (retirement === "keyboard") viewport.dispatch("keydown", {key:"ArrowDown"});
  if (retirement === "programmatic") controller.setScrollTop(100 * ROW_H);
  if (retirement === "request") controller.beginWindowRequest();
  if (retirement === "publication") controller.setWindow(fixtureWindow(0, 256));
  if (retirement === "hidden") {
    viewport.clientHeight = 0;
    owner.defaultView.flushAnimationFrame();
    viewport.clientHeight = 20 * ROW_H;
    controller.schedule();
  }
  if (retirement === "reset") { controller.reset(); controller.setWindow(fixtureWindow(0, 256)); }
  if (retirement === "dispose") controller.dispose();
  viewport.scrollTop = 100 * ROW_H;
  owner.defaultView.flushAnimationFrame();
  assert.equal(viewport.scrollTop, 100 * ROW_H, `${retirement} retires the pending passive correction`);
  assert.deepEqual(requests, [], `${retirement} cannot resurrect a Follow coverage request`);
  controller.dispose();
}

// A blocked manual scroll still reports Follow override, without retiring the
// passive active identity when the callback renders or the gate later opens.
const blockedDocument = new TestDocument();
const blockedRoot = blockedDocument.createElement("div");
blockedRoot.clientHeight = 2 * ROW_H;
let interactionAllowed = true;
const blockedChanges = [], blockedScrolls = [];
const blockedTree = createTree(blockedRoot, {
  interactionAllowed:() => interactionAllowed,
  activeChanged:nodeId => blockedChanges.push(nodeId),
  manualScroll:(...bounds) => blockedScrolls.push(bounds),
});
blockedTree.commitWindow(blockedTree.beginWindowRequest(), fixtureWindow(0, 4));
blockedRoot.focus();
const blockedActive = blockedRoot.getAttribute("aria-activedescendant");
blockedTree.commitPassiveWindow(blockedTree.beginWindowRequest(), fixtureWindow(0, 4));
blockedTree.setPassiveScrollOffset(2);
blockedRoot.dispatch("scroll");
blockedDocument.defaultView.flushAnimationFrame();
assert.deepEqual(blockedScrolls, [], "programmatic reveal never reports manual override");
interactionAllowed = false;
blockedRoot.dispatch("wheel");
blockedRoot.scrollTop = 2 * ROW_H;
blockedRoot.dispatch("scroll");
assert.deepEqual(blockedScrolls, [[2, 3]], "blocked manual scroll notifies its consumer");
interactionAllowed = true;
blockedDocument.defaultView.flushAnimationFrame();
assert.equal(blockedRoot.getAttribute("aria-activedescendant"), blockedActive,
  "blocked scroll retains passive identity after the gate opens");
assert.equal(blockedChanges.length, 1);
blockedTree.dispose();

const retainedDocument = new TestDocument();
const retainedRoot = retainedDocument.createElement("div");
retainedRoot.clientHeight = 2 * ROW_H;
// Held arrows from a detached active row share a read. Shift continues from
// its pending target and retires that read.
const retainedRequests = [], retainedHighlights = [];
const retainedTree = createTree(retainedRoot, {
  requestIndex:(index, generation) => retainedRequests.push({index, generation}),
  highlight:(...args) => retainedHighlights.push(args),
});
retainedTree.commitWindow(retainedTree.beginWindowRequest(), fixtureWindow(0, 4));
retainedRoot.focus();
retainedTree.commitPassiveWindow(retainedTree.beginWindowRequest(), fixtureWindow(200, 4));
dispatchKey(retainedRoot, "ArrowDown");
dispatchKey(retainedRoot, "ArrowDown");
retainedRoot.dispatch("keydown", {key:"ArrowDown", shiftKey:true, preventDefault() {}});
assert.equal(retainedRequests.length, 1, "held Down requests a single window");
assert.deepEqual(retainedHighlights, [["replace", null, true, 1, 0], ["replace", null, true, 2, 1], ["extend", null, true, 3, 2]],
  "held arrows accumulate from the retained row, then the pending target");
assert.equal(retainedTree.commitWindow(retainedRequests[0].generation, fixtureWindow(0, 4)), false);
assert.equal(retainedRoot.getAttribute("aria-activedescendant"), null, "the active row waits for the reply");
retainedTree.commitWindow(retainedTree.beginWindowRequest(), fixtureWindow(0, 4), fixtureWindow(0, 4).rows[3].node_id);
assert.equal(retainedRoot.getAttribute("aria-activedescendant"), treeItems(retainedRoot)[3].id,
  "the reply's paint moves the active row");
dispatchKey(retainedRoot, "ArrowDown");
dispatchKey(retainedRoot, "ArrowDown");
assert.equal(retainedRequests.length, 2);
assert.equal(retainedTree.commitWindow(retainedRequests[1].generation, fixtureWindow(0, 64)), true);
await Promise.resolve();
assert.equal(retainedRoot.getAttribute("aria-activedescendant"), treeItems(retainedRoot)[5].id);
assert.deepEqual(retainedHighlights.at(-1), ["replace", fixtureViews.maximum.rows[5].node_id, true, 5, 4]);
retainedTree.dispose();

// Space during an off-window step stays with the last painted row and
// retires the pending destination before it can move focus.
{
  const root = new TestDocument().createElement("div");
  const requests = [], checks = [];
  const tree = createTree(root, {
    requestIndex: (index, generation) => requests.push({index, generation}),
    highlight: () => {},
    decorateRow: (element, row) => {
      const box = root.ownerDocument.createElement("input");
      box.type = "checkbox";
      box.click = () => checks.push(row.node_id);
      element.append(box);
    },
  });
  const loaded = fixtureWindow(0, 4);
  tree.commitWindow(tree.beginWindowRequest(), loaded, loaded.rows[2].node_id);
  dispatchKey(root, "ArrowDown");
  dispatchKey(root, "ArrowDown");
  assert.equal(requests[0].index, 4);
  dispatchKey(root, " ");
  assert.deepEqual(checks, [loaded.rows[3].node_id]);
  assert.equal(tree.commitWindow(requests[0].generation, fixtureWindow(0, 64)), false);
  assert.equal(tree.activePlace().nodeId, loaded.rows[3].node_id);
  tree.dispose();
}

// A staged mark grants range scope only with the matching summary and
// window. Leaving the range must ignore the very same server mark.
{
  const window = {highlight_revision: 3, rows: [{node_id: "folder", highlighted: true}]};
  const review = {window, summary: {highlight_revision: 3}, stagedRevision: 3};
  const choices = [];
  const callbacks = {
    onSelectionConflict: () => choices.push("refused"),
    onHighlightedSelect: () => choices.push("range"),
    onSelect: (_, row) => choices.push(row.node_id),
  };
  const check = () => dataTable.selectPaintedRow(callbacks, review, window, "folder", true);
  check();
  review.summary.highlight_revision = 4;
  check();
  review.stagedRevision = 4;
  check();
  review.stagedRevision = null;
  check();
  assert.deepEqual(choices, ["range", "refused", "refused", "folder"]);
}

// A view change can move an ordinary active row off-window without any prior Follow.
const anchoredDocument = new TestDocument();
const anchoredRoot = anchoredDocument.createElement("div");
anchoredRoot.clientHeight = 2 * ROW_H;
const anchoredChanges = [], anchoredRequests = [];
const anchoredTree = createTree(anchoredRoot, {
  activeChanged:nodeId => anchoredChanges.push(nodeId),
  requestIndex:(index, generation) => anchoredRequests.push({index, generation}),
});
anchoredTree.commitWindow(anchoredTree.beginWindowRequest(), fixtureWindow(0, 4));
anchoredRoot.focus();
const anchoredNode = anchoredChanges.at(-1);
anchoredTree.commitWindow(anchoredTree.beginWindowRequest(), {...fixtureWindow(200, 4),
  anchor_node_id:anchoredNode, anchor_visible_index:17}, null, false);
anchoredDocument.defaultView.flushAnimationFrame();
anchoredRoot.dispatch("focus");
assert.deepEqual(anchoredChanges, [anchoredNode], "positive off-window anchor survives queued reconciliation");
assert.equal(anchoredRoot.getAttribute("aria-activedescendant"), null);
assert.equal(anchoredRoot.scrollTop, 0, "focus does not reveal an admitted off-window identity");
dispatchKey(anchoredRoot, "ArrowDown");
assert.equal(anchoredRequests.at(-1).index, 18, "explicit navigation uses the newly admitted index");
anchoredTree.dispose();

// Arbitrary recycling cannot leave a stale active descendant. A reply whose
// window lacks its focus node leaves the active row as it is, detached here
// (M2-B15 D); a row key pages it in rather than acting on another row.
const recycledNode = activeChanges.at(-1);
assert.equal(recycledNode, fixtureViews.head.rows[0].node_id);
const recycledGeneration = tree.beginWindowRequest();
assert.equal(
  tree.commitWindow(
    recycledGeneration,
    fixtureViews.tail,
    "missing-preferred",
  ),
  true,
);
assert.equal(root.getAttribute("aria-activedescendant"), null,
  "a reply without its focus node marks no nearby row");
assert.equal(activeChanges.at(-1), recycledNode);
dispatchKey(root, "ArrowRight");
assert.equal(root.getAttribute("aria-activedescendant"), null);
assert.deepEqual(requested, [fixtureViews.maximum.total - 1, 0, 0], "a row key pages the active row in");

// An empty window detaches the active row and keeps its node (M2-B15 D).
const emptyGeneration = tree.beginWindowRequest();
assert.equal(tree.commitWindow(emptyGeneration, fixtureViews.empty), true);
assert.equal(root.getAttribute("aria-activedescendant"), null);
assert.equal(activeChanges.at(-1), recycledNode);
assert.equal(treeItems(root).length, 0);
root.focus();
assert.equal(root.getAttribute("aria-activedescendant"), null);
dispatchUnconsumedKey(root, "Home");
assert.deepEqual(requested, [fixtureViews.maximum.total - 1, 0, 0]);
const repopulatedGeneration = tree.beginWindowRequest();
assert.equal(
  tree.commitWindow(repopulatedGeneration, fixtureViews.head),
  true,
);
// The kept node's row returns, so it is marked again.
assert.equal(
  root.getAttribute("aria-activedescendant"),
  treeItems(root)[0].id,
);
assert.equal(activeChanges.at(-1), recycledNode);

const offWindowEmptyGeneration = tree.beginWindowRequest();
assert.equal(tree.commitWindow(offWindowEmptyGeneration, {
  offset: fixtureViews.maximum.total,
  total: fixtureViews.maximum.total,
  rows: [],
}), true);
assert.equal(root.getAttribute("aria-activedescendant"), null);
root.focus();
dispatchKey(root, "Home");
assert.deepEqual(requested, [fixtureViews.maximum.total - 1, 0, 0, 0]);
assert.equal(
  tree.commitWindow(requestedGeneration, fixtureViews.head),
  true,
);

// Travel-side prefetch keeps a single window and cannot ping-pong on its short trailing margin.
{
const edgeDocument = new TestDocument();
const edgeRoot = edgeDocument.createElement("div");
edgeRoot.clientHeight = 16 * ROW_H;
const edgeRequests = [];
const edgeCancelled = [];
const edgeTree = createTree(edgeRoot, {
  requestIndex: (index, generation, offset) => edgeRequests.push({index, generation, offset}),
  requestCancelled: (generation) => edgeCancelled.push(generation),
});
const edgeWindow = (offset, count = 256) => ({offset, total: 1000,
  rows: fixtureViews.maximum.rows.slice(0, count).map((value, index) => ({...value,
    visible_index: offset + index, parent_visible_index: null, first_child_visible_index: null}))});
edgeTree.commitWindow(edgeTree.beginWindowRequest(), edgeWindow(0));
edgeDocument.defaultView.flushAnimationFrame();
const edgeScroll = (index) => {
  edgeRoot.scrollTop = index * ROW_H;
  edgeRoot.dispatch("scroll");
  edgeDocument.defaultView.flushAnimationFrame();
};
edgeScroll(175);
assert.equal(edgeRequests.length, 0, "65 rows remaining does not prefetch");
edgeScroll(176);
assert.equal(edgeRequests.at(-1).offset, 144, "64 rows remaining prefetches with 32 behind");
edgeScroll(180);
assert.equal(edgeRequests.length, 1, "covered travel retains the useful early read");
assert.equal(edgeCancelled.length, 0);
edgeTree.commitWindow(edgeRequests.at(-1).generation, edgeWindow(144));
edgeDocument.defaultView.flushAnimationFrame();
assert.equal(edgeRequests.length, 1, "the trailing edge does not cause reverse prefetch");
edgeScroll(179);
assert.equal(edgeRequests.at(-1).offset, 0, "reverse travel places 32 rows after the viewport");
const reverseGeneration = edgeRequests.at(-1).generation;
edgeScroll(330);
assert.equal(edgeRequests.at(-1).offset, 298);
assert.ok(edgeCancelled.includes(reverseGeneration), "reversal retires stale intent");
assert.equal(edgeTree.commitWindow(reverseGeneration, edgeWindow(0)), false);
edgeTree.finishWindowRequest(edgeRequests.at(-1).generation);
const failedCount = edgeRequests.length;
edgeScroll(330);
assert.equal(edgeRequests.length, failedCount, "failed early read cannot loop at rest");
edgeScroll(331);
const shortGeneration = edgeRequests.at(-1).generation;
edgeTree.commitWindow(shortGeneration, edgeWindow(320, 12));
edgeDocument.defaultView.flushAnimationFrame();
const shortCount = edgeRequests.length;
edgeScroll(331);
assert.equal(edgeRequests.length, shortCount, "short page does not refill at rest");
edgeTree.commitWindow(edgeTree.beginWindowRequest(), edgeWindow(744, 12));
edgeScroll(984);
assert.equal(edgeRequests.at(-1).offset, 952, "a short tail window cannot pin later reads to total minus 256");
edgeTree.commitWindow(edgeRequests.at(-1).generation, edgeWindow(952, 48));
edgeDocument.defaultView.flushAnimationFrame();
const tailCount = edgeRequests.length;
edgeScroll(984);
assert.equal(edgeRequests.length, tailCount, "settled endpoint does not duplicate its read");
edgeScroll(985);
assert.equal(edgeRequests.length, tailCount, "complete tail has no further travel-side rows to prefetch");
for (const input of ["wheel", "pointerdown", "touchstart"]) {
  dispatchKey(edgeRoot, "Home");
  const keyboard = edgeRequests.at(-1);
  edgeRoot.dispatch(input);
  assert.ok(edgeCancelled.includes(keyboard.generation), `${input} immediately retires keyboard intent`);
  assert.equal(edgeTree.commitWindow(keyboard.generation, edgeWindow(0)), false);
  const external = edgeTree.beginWindowRequest();
  edgeRoot.dispatch(input);
  assert.equal(edgeTree.commitWindow(external, edgeWindow(952, 48)), true,
    `${input} preserves the existing external request policy`);
}
edgeTree.dispose();
}

const maximumGeneration = tree.beginWindowRequest();
assert.equal(
  tree.commitWindow(maximumGeneration, fixtureViews.maximum),
  true,
);
assert.equal(treeItems(root).length, 256);
assert.equal(root.children.length, 258);
assert.equal(
  treeItems(root).find(
    (element) => element.dataset.nodeId === fixtureNodeIds.layout_control,
  ).children[1].textContent,
  layoutFixtureRendered,
);
assert.equal(
  treeItems(root).find(
    (element) => element.dataset.nodeId === fixtureNodeIds.ordinary_unicode,
  ).children[1].textContent,
  fixtureViews.next.rows[0].display,
);
assert.equal(
  treeItems(root).find(
    (element) => element.dataset.nodeId === fixtureNodeIds.long_unicode,
  ).children[1].textContent,
  fixtureViews.next.rows[1].display,
);

const staleGeneration = tree.beginWindowRequest();
const committedFingerprint = fingerprint(root);
assert.equal(tree.commitWindow(maximumGeneration, unreadableWindow), false);
assert.equal(staleReads, 0);
assert.deepEqual(fingerprint(root), committedFingerprint);
assert.equal(staleGeneration, maximumGeneration + 1);

// This exhaustive vector remains deliberately renderer-local because a real
// Windows filename cannot carry every defended code point (notably NUL).
const sinkRoot = document.createElement("div");
const sinkTree = createTree(sinkRoot);
const sinkGeneration = sinkTree.beginWindowRequest();
assert.equal(sinkTree.commitWindow(sinkGeneration, {
  offset: 0,
  total: 3,
  rows: [
    localRow(0, "sink-layout", layoutDisplay),
    localRow(1, "sink-supplemental", supplementalDisplay),
    localRow(2, "sink-long", supplementalLongDisplay),
  ],
}), true);
const sinkRows = treeItems(sinkRoot);
assert.equal(sinkRows[0].children[1].textContent, layoutRendered);
assert.equal(sinkRows[1].children[1].textContent, supplementalDisplay);
assert.equal(sinkRows[2].children[1].textContent, supplementalLongDisplay);
assert.equal(
  sinkRows.some((rowElement) =>
    activeLayoutControlPattern.test(rowElement.children[1].textContent)),
  false,
);

const contextRoot = new TestDocument().createElement("div");
contextRoot.clientHeight = 42;
const contexts = [];
const contextTree = createTree(contextRoot, {context: (nodeId, event, element) => {
  event.preventDefault();
  contexts.push([nodeId, element]);
}});
contextTree.commitWindow(contextTree.beginWindowRequest(), fixtureViews.head);
contextRoot.scrollTop = 14;
const clippedRow = treeItems(contextRoot)[0];
clippedRow.dispatch("contextmenu", {preventDefault() {}, stopPropagation() {}});
assert.equal(contextRoot.scrollTop, 14, "pointer context on a clipped row must not reveal/scroll it");
assert.equal(contextRoot.getAttribute("aria-activedescendant"), clippedRow.id);
assert.equal(contexts[0][0], clippedRow.dataset.nodeId);
contextRoot.dispatch("keydown", {key: "F10", shiftKey: true, preventDefault() {}});
assert.equal(contexts[1][0], clippedRow.dataset.nodeId, "keyboard context uses the same active row");
contextTree.dispose();

// An opted-in empty window shows the page's text inside the body, between the
// spacers, and leaves it once rows return; trees without the option show none.
assert.throws(() => createTree(new TestDocument().createElement("div"), {emptyText: 1}), /tree empty text/);
const emptyRoot = new TestDocument().createElement("div");
emptyRoot.clientHeight = 2 * ROW_H;
const emptyTree = createTree(emptyRoot, {emptyText: "No items match this view."});
assert.equal(emptyRoot.children.length, 2, "the empty text waits for an empty window");
emptyTree.commitWindow(emptyTree.beginWindowRequest(), fixtureViews.empty);
assert.equal(emptyRoot.children.length, 3);
const emptyText = emptyRoot.children[1];
assert.deepEqual([emptyText.tagName, emptyText.textContent, emptyText.getAttribute("role")],
  ["P", "No items match this view.", null]);
assert.ok(emptyText.classList.contains("nami-shell__guidance"));
assertSpacer(emptyRoot.children[0]);
assertSpacer(emptyRoot.children[2]);
emptyTree.commitWindow(emptyTree.beginWindowRequest(), fixtureViews.empty);
assert.equal(emptyRoot.children.filter((child) => child === emptyText).length, 1, "repeated empty windows keep one text");
emptyTree.commitWindow(emptyTree.beginWindowRequest(), fixtureViews.head);
assert.equal(emptyText.parentElement, null, "rows replace the empty text");
assert.equal(treeItems(emptyRoot).length, fixtureViews.head.rows.length);
emptyTree.commitWindow(emptyTree.beginWindowRequest(), fixtureViews.empty);
assert.equal(emptyRoot.children[1], emptyText);
emptyTree.dispose();

// Row clicks report the pointer highlight gesture before activation, and the
// controller's only observer reports resizes to its page.
const gestureDocument = new TestDocument();
const gestureRoot = gestureDocument.createElement("div");
gestureRoot.clientHeight = 4 * ROW_H;
const gestureCalls = [];
let resizes = 0;
const gestureTree = createTree(gestureRoot, {
  highlight: (...args) => gestureCalls.push(["highlight", ...args]),
  activate: (nodeId) => gestureCalls.push(["activate", nodeId]),
  resized: () => { resizes += 1; },
});
gestureTree.commitWindow(gestureTree.beginWindowRequest(), fixtureViews.head);
const gestureRow = treeItems(gestureRoot)[1];
gestureRow.dispatch("click", {shiftKey: true});
const gestureEnd = treeItems(gestureRoot)[2];
gestureEnd.dispatch("click", {ctrlKey: true});
assert.deepEqual(gestureCalls, [
  ["highlight", "extend", gestureRow.dataset.nodeId, false, undefined, null, null], ["activate", gestureRow.dataset.nodeId],
  ["highlight", "toggle", gestureEnd.dataset.nodeId, false, undefined, 1, gestureRow.dataset.nodeId], ["activate", gestureEnd.dataset.nodeId],
]);
assert.equal(gestureDocument.defaultView.resizeObservers.length, 1);
gestureDocument.defaultView.triggerResize(gestureRoot);
assert.equal(resizes, 1);
gestureTree.dispose();
gestureDocument.defaultView.triggerResize(gestureRoot);
assert.equal(resizes, 1, "a disposed tree reports no resize");

// The header: cells, sort buttons that name their column and direction, a
// page control slot, resizers, and a rebuild after dispose that leaks nothing.
const viewListeners = new Map();
globalThis.window = {
  addEventListener: (name, listener) => viewListeners.set(name, [...(viewListeners.get(name) ?? []), listener]),
  removeEventListener: (name, listener) => viewListeners.set(name,
    (viewListeners.get(name) ?? []).filter((candidate) => candidate !== listener)),
};
globalThis.document = {documentElement: null};
globalThis.getComputedStyle = () => ({fontSize: "16px"});
const headerDocument = new TestDocument();
const headerGrid = headerDocument.createElement("div");
const headerRow = headerDocument.createElement("div");
headerGrid.append(headerRow);
const headerControl = headerDocument.createElement("input");
const headerColumns = [
  {name: "selection", label: "Selection", minimum: 2, control: headerControl},
  // Minima stay below the fake's 100 px cells so resizes are not clamped.
  {name: "name", label: "Filename", minimum: 2, sort: "filename", flexible: true},
  {name: "primary", label: "Presence", minimum: 8},
  {name: "size", label: "Size", minimum: 5, sort: "size"},
];
const sortPatches = [];
const walkTree = (element) => [element, ...element.children.flatMap(walkTree)];
const listenerCount = () => walkTree(headerRow).reduce((count, element) =>
  count + [...element.listeners.values()].reduce((sum, listeners) => sum + listeners.length, 0), 0)
  + [...viewListeners.values()].reduce((sum, listeners) => sum + listeners.length, 0);
let header = null;
const sortButton = (column) => walkTree(headerRow).find((element) => element.dataset.sortColumn === column);
let headerShape = null;
for (let round = 0; round < 4; round += 1) {
  header = createTableHeader(headerRow, headerGrid, headerColumns, (patch) => sortPatches.push(patch));
  const shape = [headerRow.children.length, listenerCount(), headerDocument.defaultView.resizeObservers.length];
  headerShape ??= shape;
  assert.deepEqual(shape, headerShape, "a rebuilt header has the same cells and listeners and no observer");
  assert.deepEqual(headerShape, [4, 8, 0], "two sort clicks and three resizers' pointer and key listeners");
  assert.ok(headerRow.classList.contains("nami-file-list__header"));
  assert.ok(headerRow.classList.contains("nami-table__header"));
  assert.equal(headerRow.getAttribute("role"), null, "the header carries no table roles");
  for (const cell of headerRow.children) {
    assert.ok(cell.classList.contains("nami-file-list__header-cell"));
    assert.deepEqual([cell.getAttribute("role"), cell.ariaSort, cell.ariaLabel], [null, undefined, undefined]);
  }
  assert.equal(headerRow.children[0].children[0], headerControl, "the page control fills its slot");
  assert.equal(headerRow.children[2].textContent, "Presence");
  const resizers = walkTree(headerRow).filter((element) => element.getAttribute("role") === "separator");
  assert.deepEqual(resizers.map((element) => [element.dataset.column, element.ariaLabel, element.tabIndex]), [
    ["selection", "Resize Selection column", 0], ["name", "Resize Filename column", 0],
    ["primary", "Resize Presence column", 0],
  ], "every column but the last has a resizer");
  header.render({sortColumn: "size", sortDirection: "descending", disabled: false});
  const size = sortButton("size");
  const name = sortButton("filename");
  assert.deepEqual([size.ariaPressed, size.ariaLabel, size.children[1].hidden, size.children[2].hidden],
    ["true", "Size, sorted descending", true, false]);
  assert.deepEqual([name.ariaPressed, name.ariaLabel, name.children[1].hidden, name.children[2].hidden],
    ["false", null, true, true]);
  assert.equal(name.children[0].textContent, "Filename");
  // A page's other view renames columns: text, sort name and resizer name.
  header.render({disabled: false, labels: {primary: "Verification", size: "Bytes"}});
  assert.deepEqual([headerRow.children[2].textContent, resizers[2].ariaLabel, resizers[2].parentElement],
    ["Verification", "Resize Verification column", headerRow.children[2]], "a relabelled text cell keeps its resizer");
  assert.deepEqual([size.children[0].textContent, size.ariaLabel], ["Bytes", "Bytes, sorted descending"]);
  header.render({disabled: false, labels: {primary: "Presence", size: "Size"}});
  assert.deepEqual([headerRow.children[2].textContent, resizers[2].ariaLabel, size.ariaLabel],
    ["Presence", "Resize Presence column", "Size, sorted descending"]);
  header.render({disabled: true});
  assert.deepEqual([size.ariaPressed, size.disabled, name.disabled], ["true", true, true],
    "disabling keeps the rendered sort");
  header.render({sortColumn: "size", sortDirection: "descending", disabled: false});
  const before = sortPatches.length;
  size.dispatch("click");
  name.dispatch("click");
  header.render({sortColumn: "filename", sortDirection: "ascending", disabled: false});
  name.dispatch("click");
  assert.deepEqual(sortPatches.slice(before), [
    {sortColumn: "path", sortDirection: "ascending"},
    {sortColumn: "filename", sortDirection: "ascending"},
    {sortColumn: "filename", sortDirection: "descending"},
  ], "each click requests one patch in the ascending, descending, default cycle");
  header.refresh();
  assert.equal(headerGrid.dataset.columnsFrozen, "true");
  assert.equal(headerGrid.style.getPropertyValue("--nami-file-column-size"), "100.000px");
  resizers[1].dispatch("keydown", {key: "ArrowRight", preventDefault() {}});
  assert.equal(resizers[1].ariaValueNow, "100");
  const columnWidth = (name) => headerGrid.style.getPropertyValue(`--nami-file-column-${name}`);
  assert.deepEqual([columnWidth("selection"), columnWidth("size")], ["100.000px", "92.000px"],
    "widening the flexible column takes width from the last column only");
  resizers[0].dispatch("keydown", {key: "ArrowLeft", preventDefault() {}});
  assert.deepEqual([columnWidth("selection"), columnWidth("size")], ["92.000px", "100.000px"],
    "narrowing a fixed column returns its width to the last column");
  resizers[0].dispatch("pointerdown", {clientX: 10, preventDefault() {}});
  assert.equal(viewListeners.get("pointermove").length, 1);
  header.dispose();
  assert.equal(headerRow.children.length, 0, "dispose releases the header cells");
  assert.equal(viewListeners.get("pointermove").length, 0, "dispose releases an active column drag");
  assert.equal(viewListeners.get("pointerup").length, 0);
}

// Plan's select-all fits the header's control slot unchanged: the page keeps
// its label, mixed state and change listener through render, refresh and a
// rebuild after dispose.
const selectAllDocument = new TestDocument();
const selectAllGrid = selectAllDocument.createElement("div");
const selectAllRow = selectAllDocument.createElement("div");
selectAllGrid.append(selectAllRow);
const selectAll = selectAllDocument.createElement("input");
selectAll.type = "checkbox";
selectAll.ariaLabel = "Select all operations in the current view";
const scopeSelections = [];
selectAll.addEventListener("change", () => scopeSelections.push(selectAll.checked));
const selectAllColumns = [
  {name: "selection", label: "Select", minimum: 2, control: selectAll},
  {name: "name", label: "Name", minimum: 2, sort: "filename", flexible: true},
  {name: "size", label: "Size", minimum: 2, sort: "size"},
];
for (let round = 0; round < 2; round += 1) {
  const selectAllHeader = createTableHeader(selectAllRow, selectAllGrid, selectAllColumns, () => {});
  Object.assign(selectAll, {checked: false, indeterminate: true, disabled: false});
  selectAllHeader.render({sortColumn: "path", sortDirection: "ascending", disabled: true});
  selectAllHeader.refresh();
  assert.equal(selectAllRow.children[0].children[0], selectAll);
  assert.deepEqual([selectAll.checked, selectAll.indeterminate, selectAll.disabled, selectAll.ariaLabel],
    [false, true, false, "Select all operations in the current view"], "the header leaves the page's control state alone");
  selectAll.checked = true;
  selectAll.dispatch("change");
  selectAllHeader.dispose();
}
assert.deepEqual(scopeSelections, [true, true]);

// In-row controls own their clicks, which neither move nor activate the row.
// A button or marked element also keeps its Enter and Space; an input keeps
// only Space, which the table never consumes. Table keys on any control still
// reach the table, so an input's Enter activates the active row.
const controlDocument = new TestDocument();
const controlRoot = controlDocument.createElement("div");
controlRoot.clientHeight = 4 * ROW_H;
const controlActivations = [];
const rowControls = new Map();
const controlTree = createTree(controlRoot, {
  activate: (nodeId) => controlActivations.push(nodeId),
  decorateRow: (element, row) => {
    const rowButton = controlDocument.createElement("button");
    const rowInput = controlDocument.createElement("input");
    const marked = controlDocument.createElement("span");
    marked.dataset.rowControl = "";
    const markedChild = controlDocument.createElement("span");
    marked.append(markedChild);
    element.append(rowButton, rowInput, marked);
    rowControls.set(row.node_id, [rowButton, rowInput, markedChild]);
  },
});
controlTree.commitWindow(controlTree.beginWindowRequest(), fixtureViews.head);
controlRoot.focus();
const controlRows = treeItems(controlRoot);
const controlActive = controlRoot.getAttribute("aria-activedescendant");
assert.equal(controlActive, controlRows[0].id);
const [rowButton, rowInput, markedChild] = rowControls.get(controlRows[1].dataset.nodeId);
for (const control of [rowButton, rowInput, markedChild]) {
  for (const key of control === rowInput ? [" "] : ["Enter", " "]) dispatchUnconsumedKey(control, key);
  controlDocument.activeElement = control;
  dispatchClick(control);
  assert.equal(controlDocument.activeElement, control, "a control click keeps its focus");
}
assert.deepEqual(controlActivations, [], "control clicks and activation keys do not activate a row");
assert.equal(controlRoot.getAttribute("aria-activedescendant"), controlActive, "control events do not move the row");
dispatchKey(rowButton, "ArrowDown");
assert.equal(controlRoot.getAttribute("aria-activedescendant"), controlRows[1].id, "arrows on a control move the row");
dispatchKey(markedChild, "ArrowUp");
assert.equal(controlRoot.getAttribute("aria-activedescendant"), controlRows[0].id);
dispatchKey(rowInput, "Enter");
assert.deepEqual(controlActivations, [controlRows[0].dataset.nodeId], "Enter on an input activates the active row");
dispatchKey(controlRoot, "ArrowDown");
dispatchKey(controlRoot, "Enter");
dispatchClick(controlRows[1].children[1]);
assert.deepEqual(controlActivations, [controlRows[0].dataset.nodeId, controlRows[1].dataset.nodeId,
  controlRows[1].dataset.nodeId]);
assert.equal(controlDocument.activeElement, controlRoot);
controlTree.dispose();

// Only the active row's in-row controls are Tab stops, through travel, reuse,
// replacement and detachment; travel from a control returns focus to the root.
// Focus that scrolls the viewport is not the user's scroll; a wheel still is.
const rovingDocument = new TestDocument();
const rovingRoot = rovingDocument.createElement("div");
rovingRoot.clientHeight = 4 * ROW_H;
const rovingOverrides = [];
let rovingReuse = true;
const rovingTree = createTree(rovingRoot, {
  decorateRow: (element) => {
    const cell = rovingDocument.createElement("span");
    cell.append(rovingDocument.createElement("input"));
    const marked = rovingDocument.createElement("span");
    marked.dataset.rowControl = "";
    element.append(rovingDocument.createElement("button"), cell, marked);
  },
  reuseRow: () => rovingReuse,
  manualScroll: (...bounds) => rovingOverrides.push(bounds),
});
const rovingControls = (row) => {
  const [button, cell, marked] = row.children.slice(-3);
  return [button, cell.children[0], marked];
};
const rovingStops = () => treeItems(rovingRoot).map((row) => rovingControls(row).map((control) => control.tabIndex));
const onlyActive = (index) => treeItems(rovingRoot).map((_, row) => Array(3).fill(row === index ? 0 : -1));
rovingTree.commitWindow(rovingTree.beginWindowRequest(), fixtureWindow(0, 8));
rovingRoot.focus();
assert.equal(rovingRoot.getAttribute("aria-activedescendant"), treeItems(rovingRoot)[0].id);
assert.deepEqual(rovingStops(), onlyActive(0), "the active row's controls are its only Tab stops");
const rovingInput = rovingControls(treeItems(rovingRoot)[0])[1];
rovingDocument.activeElement = rovingInput;
dispatchKey(rovingInput, "ArrowDown");
assert.ok(rovingDocument.activeElement === rovingRoot, "travel from a control returns focus to the root");
assert.deepEqual(rovingStops(), onlyActive(1), "the Tab stops follow the active row");
const rovingElements = treeItems(rovingRoot);
assert.equal(rovingTree.refreshWindow(fixtureWindow(0, 8)), true);
assert.ok(treeItems(rovingRoot).every((element, index) => element === rovingElements[index]));
assert.deepEqual(rovingStops(), onlyActive(1), "a reused row keeps its Tab state");
rovingReuse = false;
assert.equal(rovingTree.refreshWindow(fixtureWindow(0, 8)), true);
assert.notEqual(treeItems(rovingRoot)[1], rovingElements[1]);
assert.deepEqual(rovingStops(), onlyActive(1), "a replaced row takes the Tab state of its activity");
// A click on another row's control leaves the row inactive; the focus it
// takes makes that row the active one, so Tab stays within the list.
const focusedControl = rovingControls(treeItems(rovingRoot)[3])[1];
dispatchClick(focusedControl);
assert.deepEqual(rovingStops(), onlyActive(1), "a control's click neither moves nor activates its row");
rovingDocument.activeElement = focusedControl;
focusedControl.dispatch("focusin");
assert.deepEqual(rovingStops(), onlyActive(3), "the row holding focus is the active row");
assert.equal(rovingRoot.getAttribute("aria-activedescendant"), treeItems(rovingRoot)[3].id);
assert.equal(rovingRoot.scrollTop, 0, "focus on a control does not scroll");
rovingReuse = true;
rovingTree.commitPassiveWindow(rovingTree.beginWindowRequest(), fixtureWindow(20, 8));
assert.deepEqual(rovingStops(), Array(8).fill([-1, -1, -1]), "a detached active row leaves no Tab stop in the window");
rovingDocument.defaultView.flushAnimationFrame();
rovingRoot.dispatch("pointerdown");
rovingRoot.dispatch("focusin");
rovingRoot.scrollTop = 21 * ROW_H;
rovingRoot.dispatch("scroll");
assert.deepEqual(rovingOverrides, [], "a scroll that follows focus is not the user's");
rovingRoot.dispatch("wheel");
rovingRoot.scrollTop = 22 * ROW_H;
rovingRoot.dispatch("scroll");
assert.equal(rovingOverrides.length, 1, "a wheel scroll after focus is still the user's");
rovingTree.dispose();
{
  // Focus that makes a control's row active sends no highlight or action,
  // scrolls nothing and keeps a passive placement passive.
  const focusDocument = new TestDocument();
  const focusRoot = focusDocument.createElement("div");
  focusRoot.clientHeight = 4 * ROW_H;
  const focusCalls = [];
  const focusTree = createTree(focusRoot, {
    decorateRow: (element) => element.append(focusDocument.createElement("input")),
    highlight: (...args) => focusCalls.push(["highlight", ...args]),
    activate: (...args) => focusCalls.push(["activate", ...args]),
  });
  focusRoot.focus();
  focusTree.commitWindow(focusTree.beginWindowRequest(), fixtureWindow(0, 8));
  focusTree.commitPassiveWindow(focusTree.beginWindowRequest(), fixtureWindow(0, 8));
  const focusInput = treeItems(focusRoot)[2].children.at(-1);
  focusDocument.activeElement = focusInput;
  focusInput.dispatch("focusin");
  assert.equal(focusRoot.getAttribute("aria-activedescendant"), treeItems(focusRoot)[2].id);
  assert.deepEqual([focusCalls, focusRoot.scrollTop], [[], 0], "focus on a control sends nothing and scrolls nothing");
  dispatchKey(focusRoot, "ArrowDown");
  assert.deepEqual(focusCalls, [["highlight", "replace", fixtureWindow(0, 8).rows[3].node_id, true, 3, 2]],
    "a passive placement stays passive: the next arrow moves from the focused row");
  // With nothing placed passively, focus that moves the active row still
  // sends the next arrow from the focused row, not from the server highlight.
  dispatchClick(treeItems(focusRoot)[1]);
  assert.equal(focusRoot.getAttribute("aria-activedescendant"), treeItems(focusRoot)[1].id);
  const laterInput = treeItems(focusRoot)[3].children.at(-1);
  focusDocument.activeElement = laterInput;
  laterInput.dispatch("focusin");
  const callsBeforeArrow = focusCalls.length;
  dispatchKey(focusRoot, "ArrowDown");
  assert.deepEqual(focusCalls.slice(callsBeforeArrow), [["highlight", "replace", fixtureWindow(0, 8).rows[4].node_id, true, 4, 3]],
    "the next arrow after focus moves the active row on from the focused row");
  focusTree.dispose();
}

// Chromium rounds scroll offsets to device pixels. A keyboard reveal whose
// bottom edge is less than half a device pixel clipped still owns the next Tab.
const fractionalDocument = new TestDocument();
fractionalDocument.defaultView.devicePixelRatio = 1.75;
const fractionalRoot = fractionalDocument.createElement("div");
fractionalRoot.clientHeight = 337;
let fractionalTop = 0;
Object.defineProperty(fractionalRoot, "scrollTop", {
  get: () => fractionalTop,
  set: value => { fractionalTop = Math.round(value * 1.75) / 1.75; },
});
const fractionalHighlights = [];
const fractionalTree = createTree(fractionalRoot, {
  decorateRow: element => element.append(fractionalDocument.createElement("input")),
  highlight: (...args) => fractionalHighlights.push(args),
}, 24);
fractionalTree.commitWindow(fractionalTree.beginWindowRequest(), fixtureWindow(0, 40));
const fractionalWindow = fixtureWindow(0, 40);
const fractionalTarget = fractionalWindow.rows[14];
fractionalTree.commitWindow(fractionalTree.beginWindowRequest(), fractionalWindow, fractionalTarget.node_id);
fractionalRoot.dispatch("scroll");
fractionalDocument.defaultView.flushAnimationFrame();
assert.equal(fractionalRoot.getAttribute("aria-activedescendant"), treeItems(fractionalRoot)[14].id,
  "device-pixel rounding cannot hand Tab to the preceding row");
assert.equal(treeItems(fractionalRoot)[14].children.at(-1).tabIndex, 0);
fractionalRoot.dispatch("wheel");
fractionalRoot.scrollTop = 24 * 20;
fractionalRoot.dispatch("scroll");
fractionalDocument.defaultView.flushAnimationFrame();
assert.equal(fractionalRoot.getAttribute("aria-activedescendant"), treeItems(fractionalRoot)[14].id,
  "a wheel leaves the active row on its node");
dispatchKey(fractionalRoot, "ArrowDown");
assert.deepEqual(fractionalHighlights.at(-1), ["replace", fractionalWindow.rows[15].node_id, true, 15, 14],
  "travel after a wheel continues from the active row");
fractionalTree.dispose();
{
  // At a fractional scale the scroll extent can end less than a device pixel
  // short of the last row (BUG-0389). The active row is its node, which no
  // scroll moves (M2-B15 D), so the keys that follow act on it, partly in
  // view or wholly out of it.
  const lastDocument = new TestDocument();
  lastDocument.defaultView.devicePixelRatio = 1.75;
  const lastRoot = lastDocument.createElement("div");
  lastRoot.clientHeight = 337;
  const tail = {offset: 0, total: 40, rows: fixtureViews.maximum.rows.slice(0, 40)};
  const maximumTop = tail.total * 24 - 337 - 0.43;
  let lastTop = 0;
  Object.defineProperty(lastRoot, "scrollTop", {
    get: () => lastTop,
    set: value => { lastTop = Math.max(0, Math.min(maximumTop, Math.round(value * 1.75) / 1.75)); },
  });
  const lastCalls = [];
  const lastTree = createTree(lastRoot, {
    decorateRow: (element, row) => {
      const box = lastDocument.createElement("input");
      box.type = "checkbox";
      box.click = () => lastCalls.push(["checkbox", row.node_id]);
      element.append(box);
    },
    highlight: (...args) => lastCalls.push(["highlight", ...args]),
    activate: (...args) => lastCalls.push(["activate", ...args]),
  }, 24);
  const lastRow = tail.rows.at(-1);
  // End moves directly to the loaded last row.
  lastTree.commitWindow(lastTree.beginWindowRequest(), tail);
  lastRoot.focus();
  const fromRow = treeItems(lastRoot).findIndex((item) => item.id === lastRoot.getAttribute("aria-activedescendant"));
  dispatchKey(lastRoot, "End");
  assert.deepEqual(lastCalls.at(-1), ["highlight", "replace", lastRow.node_id, true, tail.total - 1, fromRow],
    "End names the last row");
  lastRoot.dispatch("scroll");
  lastDocument.defaultView.flushAnimationFrame();
  assert.equal(lastRoot.scrollTop, maximumTop, "the reveal stops at the clamped extent");
  const lastItem = treeItems(lastRoot).find((item) => item.dataset.nodeId === lastRow.node_id);
  assert.equal(lastRoot.getAttribute("aria-activedescendant"), lastItem.id,
    "a last row a device pixel short of the extent stays active");
  let spacePrevented = false;
  lastRoot.dispatch("keydown", {key: " ", target: lastRoot, shiftKey: false, repeat: false,
    get defaultPrevented() { return spacePrevented; },
    altKey: false, ctrlKey: false, metaKey: false, preventDefault() { spacePrevented = true; }});
  assert.equal(spacePrevented, true, "Space on the list is the table's, not a scroll");
  dispatchKey(lastRoot, "Enter");
  assert.deepEqual(lastCalls.slice(-2), [["checkbox", lastRow.node_id], ["activate", lastRow.node_id]],
    "Space and Enter act on the last row");
  // A scroll that is not the user's, such as a resize clamp.
  const nonUserScroll = (top) => {
    lastRoot.scrollTop = top;
    lastRoot.dispatch("scroll");
    lastDocument.defaultView.flushAnimationFrame();
  };
  nonUserScroll(maximumTop - 12);
  assert.equal(lastRoot.getAttribute("aria-activedescendant"), lastItem.id,
    "a non-user scroll that leaves the active row partly in view keeps it");
  nonUserScroll(maximumTop - 3 * 24);
  assert.equal(lastRoot.getAttribute("aria-activedescendant"), lastItem.id,
    "a non-user scroll that leaves the active row wholly out of view keeps it (M2-B15 D)");
  lastTree.dispose();
}

// A resize that pages a scroll window keeps the partly visible last row
// active: the scroll-kind commit re-marks the active node's own row and never
// chooses one by geometry (M2-B5 F1, M2-B15 D).
{
  const pDoc = new TestDocument();
  pDoc.defaultView.devicePixelRatio = 1.75;
  const pRoot = pDoc.createElement("div");
  pRoot.clientHeight = 337;
  const all = fixtureViews.maximum.rows;
  const extentMax = () => 256 * 24 - pRoot.clientHeight - 0.43;
  let pTop = 0;
  Object.defineProperty(pRoot, "scrollTop", {
    get: () => pTop,
    set: value => { pTop = Math.max(0, Math.min(extentMax(), Math.round(value * 1.75) / 1.75)); },
  });
  const pRequests = [];
  const pTree = createTree(pRoot, {
    requestIndex: (index, generation, start) => pRequests.push({index, generation, start}),
    highlight: () => {},
  }, 24);
  pRoot.focus();
  const pLast = all.at(-1);
  pTree.commitWindow(pTree.beginWindowRequest(), {offset: 200, total: 256, rows: all.slice(200)}, pLast.node_id);
  pRoot.dispatch("scroll");
  pDoc.defaultView.flushAnimationFrame();
  const pItem = () => treeItems(pRoot).find((item) => item.dataset.nodeId === pLast.node_id)?.id;
  assert.equal(pRoot.getAttribute("aria-activedescendant"), pItem(), "the revealed last row is active");
  assert.equal(pRequests.length, 0, "the reveal pages nothing");
  pRoot.clientHeight = 337 + 48;
  pRoot.scrollTop = pTop;
  pRoot.dispatch("scroll");
  pDoc.defaultView.triggerResize(pRoot);
  pDoc.defaultView.flushAnimationFrame();
  assert.equal(pRequests.length, 1, "the resize pages a scroll window");
  pTree.commitWindow(pRequests[0].generation, {offset: 0, total: 256, rows: all});
  assert.equal(pRoot.getAttribute("aria-activedescendant"), pItem(),
    "a scroll window committed after a resize keeps the partly visible last row active");
  pTree.dispose();
}

// A manual scroll leaves the active row on its node, detached while outside
// the rendered window. Up/Down after it continue from the active row, so a
// partly clipped active row is not skipped and Shift+arrow extends from it to
// the row beyond.
const keptDocument = new TestDocument();
const keptRoot = keptDocument.createElement("div");
keptRoot.clientHeight = 10 * ROW_H;
const keptRequests = [];
const keptHighlights = [];
const keptTree = createTree(keptRoot, {
  requestIndex: (index, generation, start) => keptRequests.push({index, generation, start}),
  decorateRow: element => element.append(keptDocument.createElement("input")),
  highlight: (...args) => keptHighlights.push(args),
});
const keptWindow = fixtureWindow(0, 64);
keptTree.commitWindow(keptTree.beginWindowRequest(), keptWindow, keptWindow.rows[3].node_id);
keptDocument.defaultView.flushAnimationFrame();
const keptActive = treeItems(keptRoot)[4].id;
const keptWheel = (top) => {
  keptRoot.dispatch("wheel");
  keptRoot.scrollTop = top;
  keptRoot.dispatch("scroll");
  keptDocument.defaultView.flushAnimationFrame();
};
const keptStops = () => treeItems(keptRoot).filter((row) => row.children.at(-1).tabIndex === 0).map((row) => row.id);
keptWheel(3 * ROW_H + 7);
assert.equal(keptRoot.getAttribute("aria-activedescendant"), treeItems(keptRoot)[3].id,
  "a wheel that partly clips the active row leaves it active");
dispatchKey(keptRoot, "ArrowDown");
assert.deepEqual(keptHighlights.at(-1), ["replace", keptWindow.rows[4].node_id, true, 4, 3],
  "Down from a partly clipped active row is not skipped past its next row");
keptRoot.dispatch("keydown", {key:"ArrowDown", shiftKey:true, altKey:false, ctrlKey:false, metaKey:false,
  defaultPrevented:false, preventDefault() {}});
assert.deepEqual(keptHighlights.at(-1), ["extend", keptWindow.rows[5].node_id, true, 5, 4],
  "Shift+Down after a wheel extends from the active row to the row beyond");
keptWheel(20 * ROW_H);
assert.equal(keptRoot.getAttribute("aria-activedescendant"), keptActive,
  "a rendered active row scrolled out of view stays active");
assert.deepEqual(keptStops(), [keptActive], "its controls remain the only Tab stops");
keptRoot.focus();
keptDocument.defaultView.flushAnimationFrame();
assert.equal(keptRoot.scrollTop, 20 * ROW_H, "focusing the list after a manual scroll does not scroll it back");
keptWheel(200 * ROW_H);
const keptScroll = keptRequests.at(-1);
assert.equal(keptTree.commitWindow(keptScroll.generation, fixtureWindow(keptScroll.start, 256 - keptScroll.start)), true);
keptDocument.defaultView.flushAnimationFrame();
assert.equal(keptRoot.getAttribute("aria-activedescendant"), null,
  "an active row outside the rendered window is detached, not moved to a visible row");
assert.deepEqual(keptStops(), [], "a detached active row leaves no Tab stop");
const keptRequestCount = keptRequests.length;
dispatchKey(keptRoot, "ArrowDown");
assert.deepEqual(keptHighlights.at(-1), ["replace", null, true, 5, 4],
  "Down with the active row detached continues from it");
assert.equal(keptRequests.length, keptRequestCount + 1, "the table requests the destination window");
keptWheel(0);
const keptReturn = keptRequests.at(-1);
assert.equal(keptTree.commitWindow(keptReturn.generation, fixtureWindow(0, 64)), true);
assert.equal(keptRoot.getAttribute("aria-activedescendant"), keptActive,
  "the active row reattaches when its node returns to the rendered window");
keptTree.dispose();

// An app-published window after a manual scroll re-establishes the active
// row's place: an anchored view change keeps the row and Down travels from
// it. An unanchored window of another view leaves the row's place unknown:
// no nearby row is marked and Down starts from the first fully visible row.
for (const anchored of [true, false]) {
  const publishedDocument = new TestDocument();
  const publishedRoot = publishedDocument.createElement("div");
  publishedRoot.clientHeight = 10 * ROW_H;
  const publishedRequests = [];
  const publishedHighlights = [];
  const publishedTree = createTree(publishedRoot, {
    requestIndex: (index, generation, start) => publishedRequests.push({index, generation, start}),
    highlight: (...args) => publishedHighlights.push(args),
  });
  const publishedWindow = {...fixtureWindow(0, 64), view_revision: 1};
  publishedTree.commitWindow(publishedTree.beginWindowRequest(), publishedWindow, publishedWindow.rows[3].node_id);
  publishedDocument.defaultView.flushAnimationFrame();
  publishedRoot.dispatch("wheel");
  publishedRoot.scrollTop = anchored ? 2 * ROW_H : 200 * ROW_H;
  publishedRoot.dispatch("scroll");
  publishedDocument.defaultView.flushAnimationFrame();
  if (anchored) {
    publishedTree.commitWindow(publishedTree.beginWindowRequest(), {...fixtureWindow(0, 64), view_revision: 2,
      anchor_node_id: publishedWindow.rows[3].node_id, anchor_visible_index: 3}, null, false);
    dispatchKey(publishedRoot, "ArrowDown");
    assert.deepEqual(publishedHighlights.at(-1), ["replace", publishedWindow.rows[4].node_id, true, 4, 3],
      "after a manual scroll and an anchored view change, Down travels from the active row");
  } else {
    const paged = publishedRequests.at(-1);
    publishedTree.commitWindow(paged.generation, {...fixtureWindow(paged.start, 64), view_revision: 1});
    assert.equal(publishedRoot.getAttribute("aria-activedescendant"), null);
    publishedTree.commitWindow(publishedTree.beginWindowRequest(), {...fixtureWindow(paged.start, 64), view_revision: 2},
      null, false);
    assert.equal(publishedRoot.getAttribute("aria-activedescendant"), null,
      "after a manual scroll, an unanchored view change marks no nearby row");
    dispatchKey(publishedRoot, "ArrowDown");
    assert.deepEqual(publishedHighlights.at(-1), ["replace", fixtureViews.maximum.rows[201].node_id, true, 201, 200],
      "after an unanchored view change, Down starts from the first fully visible row, not the old index");
  }
  publishedTree.dispose();
}

// BUG-0391: on a fresh list scrolled by a scroll that is not the user's, focus
// marks the first fully visible row and Down names the row below it; with no
// active row at all, Down lands below the first fully visible row. Neither
// pages anything in.
{
  const freshDocument = new TestDocument();
  const freshRoot = freshDocument.createElement("div");
  freshRoot.clientHeight = 10 * ROW_H;
  const freshRequests = [], freshHighlights = [];
  const freshTree = createTree(freshRoot, {
    requestIndex: (index, generation) => freshRequests.push({index, generation}),
    highlight: (...args) => freshHighlights.push(args),
  });
  const freshWindow = fixtureWindow(0, 64);
  freshTree.commitWindow(freshTree.beginWindowRequest(), freshWindow, null, false);
  freshRoot.scrollTop = 41 * ROW_H;
  freshRoot.dispatch("scroll");
  freshDocument.defaultView.flushAnimationFrame();
  assert.equal(freshRoot.getAttribute("aria-activedescendant"), null, "a fresh list marks no row before focus");
  dispatchKey(freshRoot, "ArrowDown");
  assert.deepEqual(freshHighlights.at(-1), ["replace", freshWindow.rows[42].node_id, true, 42, 41],
    "with no active row, Down lands below the first fully visible row");
  freshRoot.focus();
  assert.equal(freshRoot.getAttribute("aria-activedescendant"), treeItems(freshRoot)[42].id,
    "focus keeps the row reached locally");
  const freshRequestCount = freshRequests.length;
  dispatchKey(freshRoot, "ArrowDown");
  assert.deepEqual(freshHighlights.at(-1), ["replace", freshWindow.rows[43].node_id, true, 43, 42],
    "Down after focus names the row below the marked row");
  assert.deepEqual([freshRequests.length, freshRoot.scrollTop], [freshRequestCount, 41 * ROW_H],
    "travel pages nothing and scrolls nothing");
  assert.equal(freshRoot.getAttribute("aria-activedescendant"), treeItems(freshRoot)[43].id,
    "the active row moves in place");
  freshTree.dispose();
}

// M2-B15 B1: a window of another view carries the active node's place in it,
// as Plan's and Inventory's anchored reads do. The active row follows its
// node to the new index and stays marked when the window holds it; when the
// view no longer shows the node, no row is marked, Enter and Space act on no
// row, and travel starts from the first fully visible row.
for (const shown of [true, false]) {
  const viewDocument = new TestDocument();
  const viewRoot = viewDocument.createElement("div");
  viewRoot.clientHeight = 10 * ROW_H;
  const viewHighlights = [], viewActivations = [];
  const viewTree = createTree(viewRoot, {
    requestIndex: () => {},
    highlight: (...args) => viewHighlights.push(args),
    activate: (nodeId) => viewActivations.push(nodeId),
  });
  viewTree.commitWindow(viewTree.beginWindowRequest(), {...fixtureWindow(0, 64), view_revision: 1});
  viewRoot.focus();
  const clicked = fixtureViews.maximum.rows[3];
  treeItems(viewRoot)[3].dispatch("click", {});
  // The new view opens rows above: every row moves down by 200.
  const shifted = (offset, count, anchor) => ({offset: offset + 200, total: fixtureViews.maximum.total + 200,
    view_revision: 2, anchor_node_id: clicked.node_id, anchor_visible_index: anchor,
    rows: fixtureViews.maximum.rows.slice(offset, offset + count).map((row) => ({...row,
      visible_index: row.visible_index + 200, parent_visible_index: null, first_child_visible_index: null}))});
  if (shown) {
    viewTree.commitWindow(viewTree.beginWindowRequest(), shifted(0, 64, 203), null, false);
    assert.equal(viewRoot.getAttribute("aria-activedescendant"),
      treeItems(viewRoot).find((item) => item.dataset.nodeId === clicked.node_id).id,
      "the active row follows its node to its index in the new view and stays marked");
    dispatchKey(viewRoot, "Enter");
    assert.deepEqual(viewActivations.slice(1), [clicked.node_id], "Enter acts on the node's row");
    dispatchKey(viewRoot, "ArrowDown");
    assert.deepEqual(viewHighlights.at(-1), ["replace", fixtureViews.maximum.rows[4].node_id, true, 204, 203],
      "Down names the row below the node's new index");
  } else {
    viewTree.commitWindow(viewTree.beginWindowRequest(), shifted(100, 64, null), null, false);
    viewTree.setPassiveScrollOffset(300);
    viewDocument.defaultView.flushAnimationFrame();
    assert.equal(viewRoot.getAttribute("aria-activedescendant"), null, "a node the view no longer shows is not active");
    const highlightCount = viewHighlights.length;
    viewRoot.dispatch("keydown", {key: " ", preventDefault() {}});
    dispatchUnconsumedKey(viewRoot, "Enter");
    assert.deepEqual([viewHighlights.length, viewActivations.length, treeItems(viewRoot).some((item) => item.dataset.active)],
      [highlightCount, 1, false], "with the node gone, no row is marked and Space and Enter act on no row");
    dispatchKey(viewRoot, "ArrowDown");
    assert.deepEqual(viewHighlights.at(-1), ["replace", fixtureViews.maximum.rows[101].node_id, true, 301, 300],
      "with the node gone, Down starts from the first fully visible row");
  }
  viewTree.dispose();
}

// A row key acts only on the active node's own row. Whatever leaves the
// active index on a row that holds another node (here a reordered window that
// carries no view revision, so no other rule catches it), Enter, Space and the
// context-menu key act on no row there.
{
  const guardDocument = new TestDocument();
  const guardRoot = guardDocument.createElement("div");
  guardRoot.clientHeight = 10 * ROW_H;
  const guardActivations = [];
  const guardTree = createTree(guardRoot, {requestIndex: () => {}, highlight: () => {},
    activate: (nodeId) => guardActivations.push(nodeId), context: (nodeId) => guardActivations.push(["context", nodeId])});
  guardTree.commitWindow(guardTree.beginWindowRequest(), fixtureWindow(0, 64));
  guardRoot.focus();
  treeItems(guardRoot)[3].dispatch("click", {});
  const sorted = {offset: 0, total: fixtureViews.maximum.total,
    rows: fixtureViews.maximum.rows.slice(100, 164).map((row, index) => ({...row, visible_index: index,
      parent_visible_index: null, first_child_visible_index: null}))};
  guardTree.commitPassiveWindow(guardTree.beginWindowRequest(), sorted);
  // A repaint of the same window re-marks by node, never by the active index.
  assert.equal(guardTree.refreshWindow(sorted), true);
  assert.equal(treeItems(guardRoot).some((item) => item.dataset.active), false,
    "a repaint never marks another node's row at the active index");
  const activations = guardActivations.length;
  guardRoot.dispatch("keydown", {key: " ", preventDefault() {}});
  guardRoot.dispatch("keydown", {key: "Enter", preventDefault() {}});
  guardRoot.dispatch("keydown", {key: "ContextMenu", preventDefault() {}});
  assert.deepEqual(guardActivations.slice(activations), [],
    "a row key never acts on another node's row at the active row's index");
  assert.equal(treeItems(guardRoot).some((item) => item.dataset.active), false);
  guardTree.dispose();
}

// M2-B15 D: the active row is a node. Only the user's input in the table, a
// painted keyboard reply and a view change's anchor change it; a scroll,
// resize, Follow tick or window commit only re-marks that node's row or
// unmarks it, and focus never scrolls the list.
// Falsifiers 1 and 2: a clicked row that a resize or the page's scroll leaves
// wholly out of view stays active, and Space reveals it and toggles it alone.
for (const leave of ["resize", "page scroll"]) {
  const dDocument = new TestDocument();
  const dRoot = dDocument.createElement("div");
  dRoot.clientHeight = 6 * ROW_H;
  const dChanges = [], dBoxes = [];
  const dTree = createTree(dRoot, {
    requestIndex: () => {}, highlight: () => {}, activeChanged: (nodeId) => dChanges.push(nodeId),
    decorateRow: (element, row) => {
      const box = dDocument.createElement("input");
      box.type = "checkbox";
      box.click = () => dBoxes.push(row.node_id);
      element.append(box);
    },
  });
  const dWindow = fixtureWindow(0, 64);
  dTree.commitWindow(dTree.beginWindowRequest(), dWindow);
  treeItems(dRoot)[5].dispatch("click", {});
  const dActive = treeItems(dRoot)[5].id;
  assert.deepEqual(dChanges, [dWindow.rows[5].node_id]);
  if (leave === "resize") {
    dRoot.clientHeight = 3 * ROW_H;
    dDocument.defaultView.triggerResize(dRoot);
  } else {
    dTree.setScrollTop(20 * ROW_H);
    dRoot.dispatch("scroll");
  }
  dDocument.defaultView.flushAnimationFrame();
  assert.equal(dRoot.getAttribute("aria-activedescendant"), dActive, `${leave}: the clicked row stays active out of view`);
  assert.deepEqual(dChanges, [dWindow.rows[5].node_id], `${leave}: the active node does not change`);
  dRoot.dispatch("keydown", {key: " ", target: dRoot, shiftKey: false, repeat: false, defaultPrevented: false,
    altKey: false, ctrlKey: false, metaKey: false, preventDefault() { this.defaultPrevented = true; }});
  assert.deepEqual(dBoxes, [dWindow.rows[5].node_id], `${leave}: Space toggles only the clicked row`);
  assert.ok(dRoot.scrollTop <= 5 * ROW_H && dRoot.scrollTop + dRoot.clientHeight >= 6 * ROW_H,
    `${leave}: Space first reveals the clicked row`);
  dTree.dispose();
}
// Falsifier 4: a focused list with no active row gets none from a window, a
// wheel, a Follow tick or a resize.
{
  const dDocument = new TestDocument();
  const dRoot = dDocument.createElement("div");
  dRoot.clientHeight = 4 * ROW_H;
  const dChanges = [];
  const dTree = createTree(dRoot, {requestIndex: () => {}, highlight: () => {},
    activeChanged: (nodeId) => dChanges.push(nodeId)});
  dRoot.focus();
  dTree.commitWindow(dTree.beginWindowRequest(), fixtureWindow(0, 64));
  dDocument.defaultView.flushAnimationFrame();
  dRoot.dispatch("wheel");
  dRoot.scrollTop = 2 * ROW_H;
  dRoot.dispatch("scroll");
  endGesture(dDocument);
  dTree.setPassiveScrollOffset(10);
  dRoot.dispatch("scroll");
  dDocument.defaultView.flushAnimationFrame();
  dRoot.clientHeight = 6 * ROW_H;
  dDocument.defaultView.triggerResize(dRoot);
  dDocument.defaultView.flushAnimationFrame();
  assert.deepEqual([dRoot.getAttribute("aria-activedescendant"), dChanges], [null, []],
    "a focused list with no active row gets none from a window, a wheel, Follow or a resize");
  dTree.dispose();
}
// Falsifier 6: with its place unknown after an unanchored view change, the
// node is marked again when a scroll read renders its row, wherever that is,
// and not the row at its old index.
{
  const dDocument = new TestDocument();
  const dRoot = dDocument.createElement("div");
  dRoot.clientHeight = 10 * ROW_H;
  const dChanges = [], dRequests = [];
  const dTree = createTree(dRoot, {requestIndex: (index, generation) => dRequests.push(generation),
    activeChanged: (nodeId) => dChanges.push(nodeId)});
  const rows = fixtureViews.maximum.rows;
  dTree.commitWindow(dTree.beginWindowRequest(), {...fixtureWindow(0, 64), view_revision: 1});
  treeItems(dRoot)[3].dispatch("click", {});
  const node = rows[3].node_id;
  dTree.commitWindow(dTree.beginWindowRequest(), {...fixtureWindow(150, 64), view_revision: 2}, null, false);
  assert.equal(dRoot.getAttribute("aria-activedescendant"), null);
  // The new view swaps rows 3 and 7.
  const swapped = rows.slice(0, 64).map((row, index) => index === 3 ? {...rows[7], visible_index: 3}
    : index === 7 ? {...rows[3], visible_index: 7} : row);
  dRoot.scrollTop = ROW_H;
  dRoot.dispatch("scroll");
  dDocument.defaultView.flushAnimationFrame();
  assert.equal(dRequests.length, 1, "the scroll reads the window there");
  dTree.commitWindow(dRequests[0], {offset: 0, total: fixtureViews.maximum.total, rows: swapped, view_revision: 2});
  dDocument.defaultView.flushAnimationFrame();
  assert.equal(dRoot.getAttribute("aria-activedescendant"), treeItems(dRoot)[7].id,
    "the kept node is marked again at its new row, not at its old index");
  assert.deepEqual(dChanges, [node]);
  dTree.dispose();
}
// Falsifier 7: a restored active node, placed or not, survives focus; it is
// marked when its row renders, which neither reveals nor changes it.
for (const visibleIndex of [50, null]) {
  const dDocument = new TestDocument();
  const dRoot = dDocument.createElement("div");
  dRoot.clientHeight = 10 * ROW_H;
  const dChanges = [], dHighlights = [];
  const rows = fixtureViews.maximum.rows;
  const dTree = createTree(dRoot, {requestIndex: () => {}, highlight: (...args) => dHighlights.push(args),
    activeChanged: (nodeId) => dChanges.push(nodeId), initialActive: {nodeId: rows[50].node_id, visibleIndex}});
  dRoot.scrollTop = 2 * ROW_H;
  dTree.commitWindow(dTree.beginWindowRequest(), fixtureWindow(0, 40));
  dRoot.focus();
  assert.deepEqual([dRoot.getAttribute("aria-activedescendant"), dChanges], [null, []],
    `restored at ${visibleIndex}: focus keeps the restored node`);
  dispatchKey(dRoot, "ArrowDown");
  assert.deepEqual(dHighlights.at(-1), visibleIndex === null ? ["replace", rows[3].node_id, true, 3, 2]
    : ["replace", null, true, 51, 50], `restored at ${visibleIndex}: Down starts from its place, or the first visible row`);
  dTree.commitWindow(dTree.beginWindowRequest(), fixtureWindow(40, 40));
  assert.equal(dRoot.getAttribute("aria-activedescendant"), visibleIndex === null ? null :
    treeItems(dRoot).find((item) => item.dataset.nodeId === rows[50].node_id).id,
    `restored at ${visibleIndex}: a later window never replaces a local step`);
  assert.deepEqual([dRoot.scrollTop, dChanges], [2 * ROW_H, visibleIndex === null ? [rows[3].node_id] : []]);
  dTree.dispose();
}
// Falsifier 9: an active row that a Follow tick carries out of view is
// revealed by Enter, a reveal reported as the user's travel so the page turns
// Follow off, and Enter then acts on it.
{
  const dDocument = new TestDocument();
  const dRoot = dDocument.createElement("div");
  dRoot.clientHeight = 4 * ROW_H;
  const dOverrides = [], dActivations = [];
  const dTree = createTree(dRoot, {requestIndex: () => {}, highlight: () => {},
    activate: (nodeId) => dActivations.push(nodeId), manualScroll: (...bounds) => dOverrides.push(bounds)});
  const dWindow = fixtureWindow(0, 64);
  dTree.commitWindow(dTree.beginWindowRequest(), dWindow);
  treeItems(dRoot)[2].dispatch("click", {});
  const dActive = treeItems(dRoot)[2].id;
  dTree.setPassiveScrollOffset(20);
  dRoot.dispatch("scroll");
  dDocument.defaultView.flushAnimationFrame();
  assert.deepEqual([dRoot.getAttribute("aria-activedescendant"), dOverrides], [dActive, []],
    "Follow carries the active row out of view without moving it");
  dispatchKey(dRoot, "Enter");
  dRoot.dispatch("scroll");
  assert.deepEqual(dOverrides, [[2, 5]], "Enter's reveal is the user's travel");
  assert.deepEqual(dActivations.at(-1), dWindow.rows[2].node_id, "Enter acts on the revealed row");
  dTree.dispose();
}
// A revision bump that moves no row, such as a selection, keeps the detached
// active row's index through the anchor both pages read for it, whether the
// page commits it passively (Inventory) or not (Plan): Down still names the
// row below the active row. Unanchored, the bump leaves the place unknown and
// Down starts from the first fully visible row.
for (const [passive, anchored] of [[true, true], [false, true], [true, false], [false, false]]) {
  const sameDocument = new TestDocument();
  const sameRoot = sameDocument.createElement("div");
  sameRoot.clientHeight = 10 * ROW_H;
  const sameHighlights = [];
  const sameTree = createTree(sameRoot, {requestIndex: () => {}, highlight: (...args) => sameHighlights.push(args)});
  const at = (offset, revision) => ({offset, total: fixtureViews.maximum.total,
    rows: fixtureViews.maximum.rows.slice(offset, offset + 64), view_revision: revision});
  sameTree.commitWindow(sameTree.beginWindowRequest(), at(0, 1));
  sameRoot.focus();
  treeItems(sameRoot)[5].dispatch("click", {});
  // Follow's window detaches the active row.
  sameTree.commitPassiveWindow(sameTree.beginWindowRequest(), at(100, 1));
  sameTree.setPassiveScrollOffset(120);
  sameDocument.defaultView.flushAnimationFrame();
  const bumped = {...at(100, 2), ...(anchored
    ? {anchor_node_id: fixtureViews.maximum.rows[5].node_id, anchor_visible_index: 5} : {})};
  if (passive) sameTree.commitPassiveWindow(sameTree.beginWindowRequest(), bumped);
  else sameTree.commitWindow(sameTree.beginWindowRequest(), bumped, null, false);
  dispatchKey(sameRoot, "ArrowDown");
  assert.deepEqual(sameHighlights.at(-1), anchored ? ["replace", null, true, 6, 5]
    : ["replace", fixtureViews.maximum.rows[121].node_id, true, 121, 120],
    `a ${passive ? "passive" : "non-passive"} ${anchored ? "anchored" : "unanchored"} revision bump`);
  sameTree.dispose();
}

// After a manual scroll a row key (Enter, ArrowRight/Left, the context-menu
// key) reveals the active row first, as travel does, then acts on it once. A
// detached row is paged in through a keyboard read whose commit applies the key.
{
  const rowKeyDocument = new TestDocument();
  const rowKeyRoot = rowKeyDocument.createElement("div");
  rowKeyRoot.clientHeight = 10 * ROW_H;
  const rowKeyWindow = (offset) => ({offset, total: 300, rows: Array.from({length: 64}, (_, index) =>
    localRow(offset + index, `row-key-${offset + index}`, `Row ${offset + index}`, {container: true}))});
  const rowKeyRequests = [];
  const rowKeyCalls = [];
  const rowKeyTree = createTree(rowKeyRoot, {
    requestIndex: (index, generation, start) => rowKeyRequests.push({index, generation, start}),
    activate: (nodeId) => rowKeyCalls.push(["activate", nodeId, rowKeyRoot.scrollTop]),
    toggle: (nodeId, expanded) => rowKeyCalls.push(["toggle", nodeId, expanded, rowKeyRoot.scrollTop]),
    context: (nodeId, event, element) => {
      event.preventDefault();
      rowKeyCalls.push(["context", nodeId, element, rowKeyRoot.scrollTop]);
    },
  });
  rowKeyTree.commitWindow(rowKeyTree.beginWindowRequest(), rowKeyWindow(0), "row-key-3");
  rowKeyDocument.defaultView.flushAnimationFrame();
  const rowKeyFrame = () => {
    rowKeyRoot.dispatch("scroll");
    rowKeyDocument.defaultView.flushAnimationFrame();
  };
  const rowKeyWheel = (top) => {
    rowKeyRoot.dispatch("wheel");
    rowKeyRoot.scrollTop = top;
    rowKeyFrame();
  };
  const rowKeyElement = (nodeId) => treeItems(rowKeyRoot).find((row) => row.dataset.nodeId === nodeId);
  rowKeyWheel(20 * ROW_H);
  dispatchKey(rowKeyRoot, "Enter");
  assert.deepEqual(rowKeyCalls, [["activate", "row-key-3", 3 * ROW_H]],
    "Enter on an active row scrolled out of view reveals it, then activates it");
  rowKeyFrame();
  rowKeyWheel(20 * ROW_H);
  dispatchKey(rowKeyRoot, "ArrowRight");
  assert.deepEqual(rowKeyCalls.at(-1), ["toggle", "row-key-3", true, 3 * ROW_H],
    "ArrowRight expands a folder after revealing it");
  rowKeyFrame();
  rowKeyWheel(20 * ROW_H);
  const rowKeyCallCount = rowKeyCalls.length;
  dispatchKey(rowKeyRoot, "ContextMenu");
  assert.equal(rowKeyRoot.scrollTop, 3 * ROW_H, "the context-menu key reveals the active row");
  assert.equal(rowKeyCalls.length, rowKeyCallCount, "the menu waits for the reveal's scroll event");
  rowKeyFrame();
  assert.deepEqual(rowKeyCalls.slice(rowKeyCallCount),
    [["context", "row-key-3", rowKeyElement("row-key-3"), 3 * ROW_H]],
    "the context-menu key anchors its menu to the revealed row");
  // A newer key cancels a menu still waiting for its reveal.
  rowKeyWheel(20 * ROW_H);
  dispatchKey(rowKeyRoot, "ContextMenu");
  rowKeyRoot.dispatch("keydown", {key: "Escape", preventDefault() {}});
  rowKeyFrame();
  assert.equal(rowKeyCalls.length, rowKeyCallCount + 1, "a newer key cancels the waiting menu");
  // Detached: the active row is outside the rendered window.
  const detach = () => {
    rowKeyWheel(200 * ROW_H);
    const paged = rowKeyRequests.at(-1);
    assert.equal(rowKeyTree.commitWindow(paged.generation, rowKeyWindow(paged.start)), true);
    assert.equal(rowKeyRoot.getAttribute("aria-activedescendant"), null);
  };
  detach();
  const detachedCalls = rowKeyCalls.length;
  dispatchKey(rowKeyRoot, "Enter");
  const pageIn = rowKeyRequests.at(-1);
  assert.equal(pageIn.index, 3, "Enter on a detached active row pages it in");
  assert.equal(rowKeyCalls.length, detachedCalls, "the key waits for its row");
  assert.equal(rowKeyTree.commitWindow(pageIn.generation, rowKeyWindow(pageIn.start)), true);
  assert.equal(rowKeyCalls.length, detachedCalls, "the key acts only after the page's commit returns");
  await Promise.resolve();
  assert.deepEqual(rowKeyCalls.slice(detachedCalls), [["activate", "row-key-3", 3 * ROW_H]],
    "the paged-in row is revealed, then activated");
  assert.equal(rowKeyRoot.getAttribute("aria-activedescendant"), rowKeyElement("row-key-3").id);
  rowKeyTree.commitWindow(pageIn.generation, rowKeyWindow(pageIn.start));
  await Promise.resolve();
  rowKeyFrame();
  assert.equal(rowKeyCalls.length, detachedCalls + 1, "one Enter activates the paged-in row once");
  // A newer gesture cancels a row key still waiting for its row.
  detach();
  dispatchKey(rowKeyRoot, "Enter");
  dispatchKey(rowKeyRoot, "ArrowDown");
  const travel = rowKeyRequests.at(-1);
  assert.equal(travel.index, 4);
  rowKeyTree.commitWindow(travel.generation, rowKeyWindow(travel.start));
  rowKeyFrame();
  assert.equal(rowKeyCalls.length, detachedCalls + 1, "Down cancels the waiting Enter");
  assert.equal(rowKeyRoot.getAttribute("aria-activedescendant"), rowKeyElement("row-key-4").id);
  rowKeyTree.dispose();
}

// A row key acts only on its own row: if the paged-in index now holds another
// node, the key neither acts nor highlights that node, and the row stays detached.
{
  const movedDocument = new TestDocument();
  const movedRoot = movedDocument.createElement("div");
  movedRoot.clientHeight = 10 * ROW_H;
  const movedRequests = [];
  const movedHighlights = [];
  const movedActivations = [];
  const movedTree = createTree(movedRoot, {
    requestIndex: (index, generation, start) => movedRequests.push({index, generation, start}),
    highlight: (...args) => movedHighlights.push(args),
    activate: (nodeId) => movedActivations.push(nodeId),
  });
  const movedWindow = fixtureWindow(0, 64);
  movedTree.commitWindow(movedTree.beginWindowRequest(), movedWindow, movedWindow.rows[3].node_id);
  movedDocument.defaultView.flushAnimationFrame();
  movedRoot.dispatch("wheel");
  movedRoot.scrollTop = 200 * ROW_H;
  movedRoot.dispatch("scroll");
  movedDocument.defaultView.flushAnimationFrame();
  const movedScroll = movedRequests.at(-1);
  movedTree.commitWindow(movedScroll.generation, fixtureWindow(movedScroll.start, 64));
  assert.equal(movedRoot.getAttribute("aria-activedescendant"), null);
  const movedHighlightCount = movedHighlights.length;
  dispatchKey(movedRoot, "Enter");
  const movedPageIn = movedRequests.at(-1);
  assert.equal(movedPageIn.index, 3);
  // The row's node left index 3; the next node took its place.
  const shiftedRows = fixtureWindow(0, 65).rows;
  movedTree.commitWindow(movedPageIn.generation, {...fixtureWindow(0, 64), rows: shiftedRows.slice(0, 64)
    .map((row, index) => index >= 3 ? {...row, node_id: shiftedRows[index + 1].node_id} : row)});
  await Promise.resolve();
  assert.deepEqual(movedHighlights.slice(movedHighlightCount), [],
    "a row key never highlights another node that took its row's index");
  assert.deepEqual(movedActivations, [], "a row key never acts on another node");
  assert.equal(movedRoot.getAttribute("aria-activedescendant"), null, "the row key's own row stays detached");
  movedTree.dispose();
}

// While interaction is blocked an in-row button still owns its Enter and
// Space: the table neither consumes nor stops them, but it consumes table keys.
const blockedControlDocument = new TestDocument();
const blockedControlRoot = blockedControlDocument.createElement("div");
blockedControlRoot.clientHeight = 4 * ROW_H;
const blockedButtons = [];
const blockedControlTree = createTree(blockedControlRoot, {
  interactionAllowed: () => false,
  decorateRow: (element) => {
    const rowButton = blockedControlDocument.createElement("button");
    element.append(rowButton);
    blockedButtons.push(rowButton);
  },
});
blockedControlTree.commitWindow(blockedControlTree.beginWindowRequest(), fixtureViews.head);
const blockedKey = (key) => {
  const outcome = {prevented: false, stopped: false};
  blockedButtons[1].dispatch("keydown", {key, defaultPrevented: false, altKey: false, ctrlKey: false, metaKey: false,
    preventDefault() { outcome.prevented = true; }, stopPropagation() { outcome.stopped = true; }});
  return outcome;
};
assert.deepEqual(blockedKey(" "), {prevented: false, stopped: false}, "a blocked table leaves a button's Space alone");
assert.deepEqual(blockedKey("Enter"), {prevented: false, stopped: false}, "a blocked table leaves a button's Enter alone");
assert.deepEqual(blockedKey("ArrowDown"), {prevented: true, stopped: true}, "a blocked table still consumes table keys");
blockedControlTree.dispose();

// The page answers its own window reads: acceptsWindow admits only the current
// generation, and schedule reconciles the viewport on the next frame.
const exposedDocument = new TestDocument();
const exposedRoot = exposedDocument.createElement("div");
exposedRoot.clientHeight = 4 * ROW_H;
const exposedRequests = [];
const exposedTree = createTree(exposedRoot, {
  requestIndex: (index, generation, start) => exposedRequests.push({index, generation, start}),
});
const exposedFirst = exposedTree.beginWindowRequest();
assert.equal(exposedTree.acceptsWindow(exposedFirst, fixtureWindow(0, 8)), true);
const exposedSecond = exposedTree.beginWindowRequest();
assert.deepEqual([exposedTree.acceptsWindow(exposedFirst, fixtureWindow(0, 8)),
  exposedTree.acceptsWindow(exposedSecond, fixtureWindow(0, 8))], [false, true], "a superseded generation is refused");
exposedTree.commitWindow(exposedSecond, fixtureWindow(0, 8));
exposedDocument.defaultView.flushAnimationFrame();
exposedRoot.scrollTop = 20 * ROW_H;
assert.equal(exposedDocument.defaultView.animationFrames.length, 0, "an unobserved scroll schedules nothing");
exposedTree.schedule();
assert.equal(exposedDocument.defaultView.animationFrames.length, 1);
exposedDocument.defaultView.flushAnimationFrame();
assert.equal(exposedRequests.length, 1, "a scheduled frame reads the uncovered viewport");
assert.equal(exposedTree.acceptsWindow(exposedRequests[0].generation, fixtureWindow(0, 8)), false,
  "a scroll read refuses a window that misses the viewport");
assert.equal(exposedTree.acceptsWindow(exposedRequests[0].generation, fixtureWindow(exposedRequests[0].start, 32)), true);
exposedTree.dispose();
assert.equal(exposedTree.acceptsWindow(exposedRequests[0].generation, fixtureWindow(exposedRequests[0].start, 32)), false,
  "a disposed tree admits nothing");

// A refresh repaints the shown window's cell data in place: the same
// elements, previous is the row last painted, and the active row stays. It
// neither cancels nor answers a pending read, and refuses any other window.
const refreshDocument = new TestDocument();
const refreshRoot = refreshDocument.createElement("div");
refreshRoot.clientHeight = 4 * ROW_H;
const refreshRequests = [];
const refreshCancels = [];
const refreshActiveChanges = [];
const refreshReuse = [];
let refreshAccepts = true;
const refreshTree = createTree(refreshRoot, {
  requestIndex: (index, generation, start) => refreshRequests.push({index, generation, start}),
  requestCancelled: (generation) => refreshCancels.push(generation),
  activeChanged: (nodeId) => refreshActiveChanges.push(nodeId),
  reuseRow: (_element, row, previous) => {
    refreshReuse.push([row.tick, previous.tick]);
    return refreshAccepts;
  },
});
const refreshBase = fixtureWindow(0, 8);
const ticked = (tick) => ({...refreshBase, rows: refreshBase.rows.map((row) => ({...row, tick}))});
assert.equal(refreshTree.refreshWindow(refreshBase), false, "nothing is shown to refresh");
refreshTree.commitWindow(refreshTree.beginWindowRequest(), refreshBase);
refreshDocument.defaultView.flushAnimationFrame();
refreshRoot.focus();
const refreshElements = treeItems(refreshRoot);
const refreshFingerprint = fingerprint(refreshRoot);
assert.deepEqual(refreshActiveChanges, [refreshBase.rows[0].node_id]);
refreshReuse.length = 0;
assert.equal(refreshTree.refreshWindow(ticked(1)), true);
assert.equal(refreshTree.refreshWindow(ticked(2)), true);
assert.ok(treeItems(refreshRoot).every((element, index) => element === refreshElements[index]),
  "a refresh keeps every row element");
assert.deepEqual(fingerprint(refreshRoot), refreshFingerprint);
assert.deepEqual(refreshReuse, [...Array(8).fill([1, undefined]), ...Array(8).fill([2, 1])],
  "reuseRow receives the row last painted in the element");
refreshAccepts = false;
assert.equal(refreshTree.refreshWindow(ticked(3)), true);
const replacedRows = treeItems(refreshRoot);
assert.notEqual(replacedRows[0], refreshElements[0], "a row the page declines is rebuilt");
assert.deepEqual([replacedRows[0].dataset.active, refreshElements[0].dataset.active], ["true", undefined]);
assert.equal(refreshRoot.getAttribute("aria-activedescendant"), replacedRows[0].id);
assert.deepEqual(refreshActiveChanges, [refreshBase.rows[0].node_id], "a refresh keeps the active identity");
refreshAccepts = true;
refreshRoot.scrollTop = 20 * ROW_H;
refreshRoot.dispatch("scroll");
refreshDocument.defaultView.flushAnimationFrame();
const refreshRead = refreshRequests.at(-1);
assert.ok(refreshRead !== undefined, "scrolling past the window asks for a page");
for (const other of [fixtureWindow(1, 8), {...refreshBase, total: refreshBase.total + 1},
  {...refreshBase, rows: refreshBase.rows.slice(0, 7)},
  {...refreshBase, rows: [fixtureWindow(9, 1).rows[0], ...refreshBase.rows.slice(1)]}]) {
  assert.equal(refreshTree.refreshWindow(other), false, "a refresh cannot change the window");
}
assert.equal(refreshTree.refreshWindow(ticked(4)), true);
assert.equal(refreshRoot.scrollTop, 20 * ROW_H);
refreshDocument.defaultView.flushAnimationFrame();
assert.deepEqual([refreshRequests.at(-1), refreshCancels], [refreshRead, []],
  "a refresh neither cancels nor repeats the pending read");
assert.equal(refreshTree.commitWindow(refreshRead.generation, fixtureWindow(refreshRead.start, 32)), true,
  "the pending read lands after the refresh");
refreshTree.dispose();
assert.equal(refreshTree.refreshWindow(fixtureWindow(refreshRead.start, 32)), false);

// Follow and move-scroll set the offset after the spacers grow. The scroll is
// programmatic: no scroll read and no follow override, and an explicit one
// writes even right after a wheel. A Follow tick during the user's gesture
// writes nothing and is not kept: the gesture's end tells the page, which
// owns Follow. A page's own scroll is not the user's.
const moveDocument = new TestDocument();
const moveRoot = moveDocument.createElement("div");
moveRoot.clientHeight = 4 * ROW_H;
const moveRequests = [];
const moveOverrides = [];
const moveTree = createTree(moveRoot, {
  requestIndex: (...value) => moveRequests.push(value),
  manualScroll: (...value) => moveOverrides.push(value),
});
moveTree.commitWindow(moveTree.beginWindowRequest(), {...fixtureWindow(0, 8), total: 8});
moveDocument.defaultView.flushAnimationFrame();
moveTree.commitWindow(moveTree.beginWindowRequest(), fixtureWindow(40, 8), null, false);
assert.equal(moveRoot.children[0].style.blockSize, `${40 * ROW_H}px`, "the spacers reflect the new total first");
moveRoot.dispatch("wheel");
moveTree.setPassiveScrollOffset(42, true);
assert.equal(moveRoot.scrollTop, 42 * ROW_H, "an explicit jump writes even during the user's gesture");
moveRoot.dispatch("scroll");
moveDocument.defaultView.flushAnimationFrame();
assert.equal(moveRoot.scrollTop, 42 * ROW_H);
assert.deepEqual([moveRequests, moveOverrides], [[], []]);
endGesture(moveDocument);
await Promise.resolve();
moveRoot.dispatch("wheel");
moveTree.setPassiveScrollOffset(41);
assert.equal(moveRoot.scrollTop, 42 * ROW_H, "a Follow tick writes nothing during the user's gesture");
moveTree.setScrollTop(43 * ROW_H);
moveRoot.dispatch("scroll");
assert.deepEqual(moveOverrides, [], "a page's scroll during the user's gesture is not the user's");
endGesture(moveDocument);
await Promise.resolve();
assert.equal(moveRoot.scrollTop, 43 * ROW_H, "ending travel does not replay a skipped jump");
assert.deepEqual([moveRequests, moveOverrides], [[], []]);
moveRoot.dispatch("wheel");
moveTree.setPassiveScrollOffset(40);
moveTree.dispose();
await Promise.resolve();

// Keyboard travel that scrolls is the user's scroll: its scroll event reports
// manualScroll with the bounds it reached, as the page's Follow rule needs.
// Travel that stays in view, a keyboard request's own window and a page's
// keyboard reveal report the same way.
const travelDocument = new TestDocument();
const travelRoot = travelDocument.createElement("div");
travelRoot.clientHeight = 4 * ROW_H;
const travelOverrides = [];
let travelGeneration = null;
const travelTree = createTree(travelRoot, {
  requestIndex: (index, generation) => { travelGeneration = generation; },
  manualScroll: (...bounds) => travelOverrides.push(bounds),
});
travelTree.commitWindow(travelTree.beginWindowRequest(), fixtureWindow(0, 8));
travelRoot.focus();
for (let step = 0; step < 3; step += 1) dispatchKey(travelRoot, "ArrowDown");
travelDocument.defaultView.flushAnimationFrame();
assert.deepEqual([travelRoot.scrollTop, travelOverrides], [0, []], "travel within view is not a scroll");
dispatchKey(travelRoot, "ArrowDown");
assert.equal(travelRoot.scrollTop, ROW_H);
assert.deepEqual(travelOverrides, [], "the report waits for the scroll event");
travelRoot.dispatch("scroll");
assert.deepEqual(travelOverrides, [[1, 4]], "keyboard travel's scroll reports its bounds");
dispatchKey(travelRoot, "End");
assert.equal(travelTree.commitWindow(travelGeneration, fixtureViews.tail), true);
travelRoot.dispatch("scroll");
assert.equal(travelOverrides.length, 2, "a keyboard request's reveal is travel");
assert.equal(travelOverrides[1][1], fixtureViews.tail.total - 1);
const travelRow = fixtureWindow(40, 8).rows[6];
travelTree.commitWindow(travelTree.beginWindowRequest(), fixtureWindow(40, 8), travelRow.node_id, true);
travelRoot.dispatch("scroll");
assert.equal(travelOverrides.length, 3, "a page's keyboard reveal is travel");
assert.deepEqual(travelOverrides[2], [travelRow.visible_index, travelRow.visible_index + 3]);
// Focus and a plain window commit leave the active row where it is (M2-B15
// D): neither scrolls, so neither reports travel.
travelRoot.scrollTop = 40 * ROW_H;
travelRoot.dispatch("scroll");
travelRoot.focus();
assert.equal(travelRoot.scrollTop, 40 * ROW_H, "focus does not reveal the active row");
travelRoot.dispatch("scroll");
assert.equal(travelOverrides.length, 3, "focus is not travel");
travelRoot.scrollTop = 0;
travelRoot.dispatch("scroll");
travelTree.commitWindow(travelTree.beginWindowRequest(), fixtureWindow(40, 8), null, true);
assert.equal(travelRoot.scrollTop, 0, "the plain commit does not reveal the active row");
assert.equal(travelRoot.getAttribute("aria-activedescendant"),
  treeItems(travelRoot).find((item) => item.dataset.nodeId === travelRow.node_id).id);
travelRoot.dispatch("scroll");
assert.equal(travelOverrides.length, 3, "a plain window commit is not travel");
travelTree.dispose();

// A key marks a manual scroll only if the browser may scroll for it: after an
// arrow the table handles in view, or a row click while the list holds focus,
// a later direct scroll is the page's. A key the table leaves to the browser,
// a wheel and a pointer on the scrollbar still mark it. The viewport is the
// root itself or, as on Plan and Inventory, its ancestor.
for (const nested of [false, true]) {
  const markDocument = new TestDocument();
  const markViewport = markDocument.createElement("div");
  const markRoot = nested ? markDocument.createElement("div") : markViewport;
  if (nested) markViewport.append(markRoot);
  markViewport.clientHeight = 4 * ROW_H;
  const markOverrides = [];
  const markTree = createTree(markRoot, {manualScroll: (...bounds) => markOverrides.push(bounds)},
    ROW_H, markViewport);
  markTree.commitWindow(markTree.beginWindowRequest(), fixtureWindow(0, 8));
  markRoot.focus();
  const markKey = (key) => {
    const event = {key, defaultPrevented: false, altKey: false, ctrlKey: false, metaKey: false,
      shiftKey: false, preventDefault() { this.defaultPrevented = true; }};
    markRoot.dispatch("keydown", event);
    return event.defaultPrevented;
  };
  const markScroll = (top) => {
    markViewport.scrollTop = top;
    markViewport.dispatch("scroll");
    markDocument.defaultView.flushAnimationFrame();
  };
  assert.equal(markKey("ArrowDown"), true);
  markScroll(ROW_H);
  assert.deepEqual(markOverrides, [], `an arrow the table handles in view marks no manual scroll (nested ${nested})`);
  treeItems(markRoot)[2].dispatch("pointerdown");
  dispatchClick(treeItems(markRoot)[2]);
  assert.equal(markDocument.activeElement, markRoot);
  markScroll(2 * ROW_H);
  assert.deepEqual(markOverrides, [], `a row click on the focused list ends the pointer's mark (nested ${nested})`);
  assert.equal(markKey("PageDown"), false);
  markScroll(3 * ROW_H);
  assert.equal(markOverrides.length, 1, `a key the browser scrolls for is the user's scroll (nested ${nested})`);
  markViewport.dispatch("pointerdown");
  dispatchClick(markViewport);
  markScroll(4 * ROW_H);
  assert.equal(markOverrides.length, 2, `a pointer on the scrollbar is the user's scroll (nested ${nested})`);
  markViewport.dispatch("wheel");
  markScroll(0);
  assert.equal(markOverrides.length, 3, `a wheel is the user's scroll (nested ${nested})`);
  markTree.dispose();
}

// The user's gesture is one record: from a wheel, touch, pointer press or a
// scrolling key the table did not prevent until three frames pass with no
// scroll the table did not write and no held pointer. While it is live every
// such scroll is the user's and Follow writes nothing. The page's Follow rule
// is modeled: a manual scroll that leaves the followed row turns Follow off.
{
  const followed = 10;
  const gestureList = () => {
    const document = new TestDocument();
    const viewport = document.createElement("div");
    const root = document.createElement("div");
    viewport.append(root);
    viewport.clientHeight = 4 * ROW_H;
    const state = {follow: true, target: followed, overrides: []};
    const tree = createTree(root, {
      decorateRow: (element) => {
        const box = document.createElement("input");
        box.type = "checkbox";
        element.append(box);
      },
      manualScroll: (first, last) => {
        state.overrides.push([first, last]);
        if (state.target < first || state.target > last) state.follow = false;
      },
    }, ROW_H, viewport);
    tree.commitWindow(tree.beginWindowRequest(), fixtureWindow(0, 64));
    root.focus();
    const scroll = (top) => { viewport.scrollTop = top; viewport.dispatch("scroll"); };
    const followTick = () => { if (state.follow) tree.setPassiveScrollOffset(state.target); };
    const key = (name, target = root) => {
      const event = {key: name, defaultPrevented: false, altKey: false, ctrlKey: false, metaKey: false,
        shiftKey: false, preventDefault() { this.defaultPrevented = true; }, stopPropagation() {}};
      target.dispatch("keydown", event);
      return event.defaultPrevented;
    };
    followTick();
    viewport.dispatch("scroll");
    endGesture(document);
    assert.equal(viewport.scrollTop, followed * ROW_H);
    return {document, viewport, root, tree, state, scroll, followTick, key};
  };
  // BUG-0390: a key that scrolls nothing ends its gesture, so a later scroll
  // the table did not write is not the user's and Follow stays on.
  for (const [name, onCheckbox] of [[" ", true], ["PageDown", false]]) {
    const list = gestureList();
    const target = onCheckbox ? treeItems(list.root)[followed + 1].children.at(-1) : list.root;
    assert.equal(list.key(name, target), false);
    endGesture(list.document);
    list.scroll(30 * ROW_H);
    assert.deepEqual([list.state.overrides, list.state.follow], [[], true],
      `a ${onCheckbox ? "checkbox's Space" : "PageDown"} that scrolls nothing leaves no gesture: Follow stays on`);
    list.followTick();
    assert.equal(list.viewport.scrollTop, followed * ROW_H, "the next Follow tick writes");
    list.tree.dispose();
  }
  // BUG-0392: a key's or a wheel's scroll whose first event keeps the followed
  // row in view stays the user's through its later frames: Follow does not
  // snap back meanwhile, and turns off once the scroll leaves the row.
  for (const start of ["PageDown", "wheel"]) {
    const list = gestureList();
    if (start === "wheel") list.viewport.dispatch("wheel");
    else assert.equal(list.key(start), false);
    list.scroll(followed * ROW_H + ROW_H / 2);
    list.document.defaultView.flushAnimationFrame();
    assert.equal(list.state.follow, true, `${start}: a first scroll that keeps the followed row leaves Follow on`);
    list.followTick();
    assert.equal(list.viewport.scrollTop, followed * ROW_H + ROW_H / 2,
      `${start}: Follow writes nothing during the user's gesture`);
    list.scroll(followed * ROW_H + 4 * ROW_H);
    assert.equal(list.state.follow, false, `${start}: the gesture's later scroll leaves the row and turns Follow off`);
    endGesture(list.document);
    await Promise.resolve();
    assert.equal(list.viewport.scrollTop, followed * ROW_H + 4 * ROW_H,
      `${start}: Follow, turned off, does not snap back when the gesture ends`);
    list.tree.dispose();
  }
  // A held pointer, as on the scroll bar, keeps the gesture through frames
  // with no scroll; once released, three quiet frames end it.
  {
    const list = gestureList();
    list.viewport.dispatch("pointerdown");
    list.scroll(followed * ROW_H + ROW_H / 2);
    endGesture(list.document);
    list.scroll(followed * ROW_H + 4 * ROW_H);
    assert.equal(list.state.follow, false, "a held pointer's later scroll is the user's");
    list.document.dispatch("pointerup", {target: list.viewport});
    endGesture(list.document);
    list.scroll(0);
    assert.equal(list.state.overrides.length, 2, "a released pointer's gesture ends");
    list.tree.dispose();
  }
  // A held pointer stays held through later input, such as a wheel.
  {
    const list = gestureList();
    list.viewport.dispatch("pointerdown");
    list.viewport.dispatch("wheel");
    endGesture(list.document);
    list.scroll(followed * ROW_H + 4 * ROW_H);
    assert.equal(list.state.follow, false, "a wheel during a held press keeps the press held");
    list.tree.dispose();
  }
  // A window blur releases a press whose release the document never saw.
  {
    const list = gestureList();
    list.viewport.dispatch("pointerdown");
    list.document.defaultView.dispatch("blur");
    endGesture(list.document);
    list.scroll(followed * ROW_H + 4 * ROW_H);
    assert.deepEqual([list.state.overrides, list.state.follow], [[], true], "a window blur releases a held press");
    list.tree.dispose();
  }
  // A touch is held until touchend, not the pointercancel that starts its pan,
  // so a pan that pauses and then leaves the row turns Follow off.
  {
    const list = gestureList();
    list.viewport.dispatch("pointerdown");
    list.viewport.dispatch("touchstart");
    list.document.dispatch("pointercancel", {target: list.viewport});
    list.scroll(followed * ROW_H + ROW_H / 2);
    endGesture(list.document);
    list.followTick();
    assert.equal(list.viewport.scrollTop, followed * ROW_H + ROW_H / 2, "Follow writes nothing during a paused touch");
    list.scroll(followed * ROW_H + 4 * ROW_H);
    assert.equal(list.state.follow, false, "a paused touch pan stays the user's until touchend");
    list.document.dispatch("touchend", {target: list.viewport});
    endGesture(list.document);
    list.scroll(0);
    assert.equal(list.state.overrides.length, 2, "touchend ends the touch's gesture");
    list.tree.dispose();
  }
  // Focus ends only a key's part of the gesture: a page's focus restore during
  // a wheel leaves the wheel's later scroll the user's.
  {
    const list = gestureList();
    list.viewport.dispatch("wheel");
    list.scroll(followed * ROW_H + ROW_H / 2);
    list.document.defaultView.flushAnimationFrame();
    treeItems(list.root)[followed + 1].children.at(-1).dispatch("focusin");
    list.scroll(followed * ROW_H + 4 * ROW_H);
    assert.equal(list.state.follow, false, "focus keeps a wheel's gesture");
    list.tree.dispose();
  }
  // A smooth wheel scroll, one event a frame, stays one gesture however long
  // it runs: its last frame, leaving the row, turns Follow off.
  {
    const list = gestureList();
    list.viewport.dispatch("wheel");
    for (let frame = 1; frame <= 8; frame += 1) {
      list.scroll(followed * ROW_H + (frame === 8 ? 4 * ROW_H : frame * 2));
      list.document.defaultView.flushAnimationFrame();
    }
    assert.equal(list.state.follow, false, "a long smooth scroll stays the user's gesture");
    list.tree.dispose();
  }
  // The quiet window is at least three frames and 100 ms: short frames do not
  // shorten it, and long frames do not end it before three frames.
  for (const [frameMs, frames, label] of [[8, 8, "8 ms frames"], [60, 3, "60 ms frames"]]) {
    const list = gestureList();
    list.document.defaultView.frameMs = frameMs;
    list.viewport.dispatch("wheel");
    for (let frame = 0; frame < frames; frame += 1) list.document.defaultView.flushAnimationFrame();
    list.scroll(followed * ROW_H + 4 * ROW_H);
    assert.equal(list.state.follow, false, `the wheel's quiet window outlasts ${frames} ${label}`);
    list.tree.dispose();
  }
  // The next update may move the table after the gesture ends.
  {
    const list = gestureList();
    assert.equal(list.key(" ", treeItems(list.root)[followed].children.at(-1)), false);
    list.state.target = followed + 3;
    list.followTick();
    assert.equal(list.viewport.scrollTop, followed * ROW_H, "a Follow tick writes nothing during the gesture");
    list.state.target = followed + 5;
    endGesture(list.document);
    await Promise.resolve();
    assert.equal(list.viewport.scrollTop, followed * ROW_H, "no gesture-end catch-up");
    list.followTick();
    assert.equal(list.viewport.scrollTop, (followed + 5) * ROW_H, "a new tick can land");
    list.tree.dispose();
  }
  for (const [label, leave] of [
    ["Follow turned off", (list) => { list.state.follow = false; }],
    ["the table's travel out of view", (list) => {
      list.tree.setScrollTop(30 * ROW_H, true, true);
      list.viewport.dispatch("scroll");
    }],
  ]) {
    const list = gestureList();
    list.viewport.dispatch("wheel");
    list.scroll(followed * ROW_H - ROW_H);
    list.document.defaultView.flushAnimationFrame();
    list.state.target = followed + 1;
    list.followTick();
    leave(list);
    const top = list.viewport.scrollTop;
    endGesture(list.document);
    await Promise.resolve();
    assert.deepEqual([list.state.follow, list.viewport.scrollTop], [false, top],
      `after ${label} during the gesture, its end writes no Follow target`);
    list.tree.dispose();
  }
  // An explicit write, such as Go to current, writes during a held scroll bar
  // drag or a wheel's momentum and leaves the gesture live: the drag's or
  // momentum's later scroll is still the user's and Follow does not snap back.
  for (const start of ["pointerdown", "wheel"]) {
    const list = gestureList();
    list.viewport.dispatch(start);
    list.scroll(8 * ROW_H);
    list.document.defaultView.flushAnimationFrame();
    list.state.target = 20;
    list.tree.setPassiveScrollOffset(20, true);
    assert.equal(list.viewport.scrollTop, 20 * ROW_H, `${start}: an explicit write lands during the gesture`);
    list.viewport.dispatch("scroll");
    list.document.defaultView.flushAnimationFrame();
    assert.deepEqual([list.state.overrides, list.state.follow], [[[8, 11]], true],
      `${start}: the explicit write's own scroll is not the user's`);
    list.scroll(40 * ROW_H);
    assert.equal(list.state.follow, false, `${start}: the gesture's later scroll stays the user's and turns Follow off`);
    list.followTick();
    if (start === "pointerdown") list.document.dispatch("pointerup", {target: list.viewport});
    endGesture(list.document);
    await Promise.resolve();
    assert.equal(list.viewport.scrollTop, 40 * ROW_H, `${start}: Follow does not snap back`);
    list.tree.dispose();
  }
}

// Plain Space on the list clicks the active row's first enabled, shown
// checkbox, after the row keys' reveal; it is prevented whenever a row is
// active, marks no manual scroll, and waits while interaction is blocked.
// Shift+Space and Space on a control keep the browser's behavior.
{
  const spaceDocument = new TestDocument();
  const spaceRoot = spaceDocument.createElement("div");
  spaceRoot.clientHeight = 4 * ROW_H;
  const spaceChanges = [];
  const spaceOverrides = [];
  let spaceAllowed = true;
  const spaceTree = createTree(spaceRoot, {
    decorateRow: (element, row) => {
      const boxes = ["hidden", "shown"].map((name) => {
        const box = spaceDocument.createElement("input");
        box.type = "checkbox";
        box.hidden = name === "hidden";
        // As HTMLElement.click() on a checkbox: it toggles and fires change.
        box.click = () => { spaceChanges.push([row.node_id, name]); };
        return box;
      });
      element.append(...boxes);
    },
    interactionAllowed: () => spaceAllowed,
    manualScroll: (...bounds) => spaceOverrides.push(bounds),
  });
  const spaceKey = (target, shiftKey = false, repeat = false) => {
    const event = {key: " ", target, shiftKey, repeat, defaultPrevented: false, altKey: false, ctrlKey: false,
      metaKey: false, preventDefault() { this.defaultPrevented = true; }, stopPropagation() {}};
    target.dispatch("keydown", event);
    return event.defaultPrevented;
  };
  spaceTree.commitWindow(spaceTree.beginWindowRequest(), fixtureWindow(0, 8));
  spaceRoot.focus();
  const spaceRows = treeItems(spaceRoot);
  assert.equal(spaceKey(spaceRoot), true, "Space on the list is prevented while a row is active");
  assert.deepEqual(spaceChanges, [[spaceRows[0].dataset.nodeId, "shown"]],
    "Space clicks the active row's first enabled, shown checkbox once");
  spaceRoot.scrollTop = ROW_H;
  spaceRoot.dispatch("scroll");
  assert.deepEqual(spaceOverrides, [], "Space marks no manual scroll");
  assert.equal(spaceKey(spaceRoot, true), false, "Shift+Space keeps the browser's behavior");
  assert.equal(spaceKey(spaceRows[0].children.at(-1)), false, "an input keeps its own Space");
  assert.equal(spaceChanges.length, 1);
  spaceAllowed = false;
  assert.equal(spaceKey(spaceRoot), true, "blocked Space is consumed");
  assert.equal(spaceChanges.length, 1, "blocked Space clicks nothing");
  spaceAllowed = true;
  spaceRoot.dispatch("wheel");
  spaceRoot.scrollTop = 4 * ROW_H;
  spaceRoot.dispatch("scroll");
  endGesture(spaceDocument);
  assert.equal(spaceKey(spaceRoot), true);
  assert.equal(spaceRoot.scrollTop, 0, "Space first reveals an active row out of view");
  assert.deepEqual(spaceChanges.at(-1), [spaceRows[0].dataset.nodeId, "shown"]);
  assert.equal(spaceChanges.length, 2);
  // A held Space toggles once, as a native checkbox does: its repeats are
  // consumed and click nothing.
  assert.deepEqual([1, 2, 3].map(() => spaceKey(spaceRoot, false, true)), [true, true, true],
    "a held Space's repeats are consumed");
  assert.equal(spaceChanges.length, 2, "a held Space's repeats click nothing");
  spaceRoot.scrollTop = ROW_H;
  spaceRoot.dispatch("scroll");
  assert.equal(spaceOverrides.length, 1, "a held Space marks no manual scroll");
  spaceTree.dispose();
}

// M2-B15 C: plain Space on an active row with no enabled, shown checkbox does
// nothing: it is consumed, and neither reveals the row, highlights, nor reads.
// A detached row cannot be inspected, so it pages in (the only read) and then
// toggles only if its checkbox is toggleable. A toggleable row still toggles.
for (const variant of ["disabled", "no checkbox", "toggleable", "changed highlight", "abandoned range"]) {
  const cDocument = new TestDocument();
  const cRoot = cDocument.createElement("div");
  cRoot.clientHeight = 6 * ROW_H;
  const cClicks = [], cHighlights = [], cRequests = [], cOverrides = [];
  let conflicts = 0;
  const cWindow = (offset, highlight_revision = 1) => ({offset, total: 300, highlight_revision, rows: Array.from({length: 64}, (_, index) =>
    localRow(offset + index, `c-${offset + index}`, `Row ${offset + index}`, {}))});
  const cReview = {stagedRevision: 1};
  const cTree = createTree(cRoot, {
    viewportRecord: () => cReview,
    selectionConflict: () => { conflicts += 1; },
    requestIndex: (index, generation, start) => cRequests.push({index, generation, start}),
    highlight: (...args) => cHighlights.push(args),
    manualScroll: (...bounds) => cOverrides.push(bounds),
    decorateRow: (element, row) => {
      if (variant === "no checkbox") return;
      const box = cDocument.createElement("input");
      box.type = "checkbox";
      box.disabled = variant === "disabled";
      box.click = () => cClicks.push(row.node_id);
      element.append(box);
    },
  });
  const space = () => {
    const event = {key: " ", target: cRoot, shiftKey: false, repeat: false, defaultPrevented: false,
      altKey: false, ctrlKey: false, metaKey: false, preventDefault() { this.defaultPrevented = true; }};
    cRoot.dispatch("keydown", event);
    return event.defaultPrevented;
  };
  const cFrame = () => { cRoot.dispatch("scroll"); cDocument.defaultView.flushAnimationFrame(); };
  cTree.commitWindow(cTree.beginWindowRequest(), cWindow(0));
  treeItems(cRoot)[5].dispatch("click", {});
  cDocument.defaultView.flushAnimationFrame();
  cHighlights.length = 0;
  const toggles = variant === "toggleable" || variant === "changed highlight" || variant === "abandoned range";
  // Rendered and in view.
  assert.equal(space(), true, `${variant}: Space is consumed with a row active`);
  assert.deepEqual([cClicks.length, cHighlights.length, cRequests.length, cRoot.scrollTop],
    [toggles ? 1 : 0, 0, 0, 0], `${variant}: in view`);
  cClicks.length = 0;
  // Rendered, wholly out of view.
  cRoot.dispatch("wheel");
  cRoot.scrollTop = 20 * ROW_H;
  cFrame();
  const overrides = cOverrides.length;
  assert.equal(space(), true, `${variant}: Space is consumed out of view`);
  assert.deepEqual([cClicks.length, cHighlights.length, cRequests.length, cOverrides.length],
    [toggles ? 1 : 0, 0, 0, overrides], `${variant}: out of view`);
  assert.ok(toggles ? cRoot.scrollTop < 20 * ROW_H : cRoot.scrollTop === 20 * ROW_H,
    `${variant}: only a toggle reveals the row`);
  cClicks.length = 0;
  // Detached: outside the rendered window.
  cRoot.dispatch("wheel");
  cRoot.scrollTop = 200 * ROW_H;
  cFrame();
  const scrolled = cRequests.at(-1);
  cTree.commitWindow(scrolled.generation, cWindow(scrolled.start));
  assert.equal(cRoot.getAttribute("aria-activedescendant"), null, `${variant}: the row is detached`);
  const before = cRequests.length;
  assert.equal(space(), true, `${variant}: Space is consumed on a detached row`);
  assert.equal(cRequests.length, before + 1, `${variant}: a detached row is paged in once`);
  assert.equal(cRequests.at(-1).index, 5);
  const pageIn = cRequests.at(-1);
  const detachedOverrides = cOverrides.length;
  const changed = variant === "changed highlight" || variant === "abandoned range";
  if (variant === "abandoned range") cReview.stagedRevision = null;
  cTree.commitWindow(pageIn.generation, cWindow(pageIn.start, variant === "changed highlight" ? 2 : 1));
  await Promise.resolve();
  if (cRoot.scrollTop !== 200 * ROW_H) cRoot.dispatch("scroll");
  cDocument.defaultView.flushAnimationFrame();
  assert.deepEqual([cRoot.scrollTop, cOverrides.length - detachedOverrides],
    toggles ? [5 * ROW_H, 1] : [200 * ROW_H, 0], `${variant}: only a toggle reveals and overrides Follow`);
  assert.deepEqual(cTree.activePlace(), {nodeId: "c-5", visibleIndex: 5});
  assert.deepEqual([cClicks, cHighlights.length, conflicts],
    [toggles && !changed ? ["c-5"] : [], 0, changed ? 1 : 0], `${variant}: detached`);
  cTree.dispose();
}

// The page can change its empty text after creation, shown or not.
const changingRoot = new TestDocument().createElement("div");
const changingTree = createTree(changingRoot, {emptyText: "No items match this view."});
changingTree.setEmptyText("Plan is empty");
changingTree.commitWindow(changingTree.beginWindowRequest(), fixtureViews.empty);
const changingText = changingRoot.children[1];
assert.equal(changingText.textContent, "Plan is empty");
changingTree.setEmptyText("No items match this view.");
assert.deepEqual([changingRoot.children[1], changingText.textContent], [changingText, "No items match this view."]);
assert.throws(() => changingTree.setEmptyText(1), /tree empty text/);
assert.throws(() => createTree(new TestDocument().createElement("div")).setEmptyText("Plan is empty"), /tree empty text/);
changingTree.dispose();

// A table with an interrupt callback owns one set of document listeners, added
// on create and removed on dispose. They act only while its root is attached
// and shown, and pass the table's own Up/Down travel to it.
const pageDocument = new TestDocument();
const documentListenerCount = () => [...pageDocument.listeners.values()]
  .reduce((sum, listeners) => sum + listeners.length, 0);
const shownPage = pageDocument.createElement("section");
const hiddenPage = pageDocument.createElement("section");
hiddenPage.hidden = true;
pageDocument.documentElement.append(shownPage, hiddenPage);
const shownRoot = pageDocument.createElement("div");
const hiddenRoot = pageDocument.createElement("div");
shownRoot.clientHeight = 4 * ROW_H;
shownPage.append(shownRoot);
hiddenPage.append(hiddenRoot);
const interrupts = [];
const interruptCancels = [];
const interruptRequests = [];
assert.throws(() => createTree(shownRoot, {interrupt: true}), /tree interrupt callback/);
createTree(shownRoot).dispose();
assert.equal(documentListenerCount(), 0, "a table without the callback adds none");
let shownTree = null;
for (let round = 0; round < 3; round += 1) {
  shownTree = createTree(shownRoot, {interrupt: () => {}});
  assert.equal(documentListenerCount(), 6, "one listener per interrupt input");
  shownTree.dispose();
  assert.equal(documentListenerCount(), 0, "dispose removes them");
}
shownTree = createTree(shownRoot, {
  interrupt: (event) => interrupts.push(["shown", event.key ?? "pointer"]),
  requestIndex: (index, generation) => interruptRequests.push({index, generation}),
  requestCancelled: (generation) => interruptCancels.push(generation),
});
const hiddenTree = createTree(hiddenRoot, {interrupt: (event) => interrupts.push(["hidden", event.key ?? "pointer"])});
assert.equal(documentListenerCount(), 12);
const outsideControl = pageDocument.createElement("button");
pageDocument.documentElement.append(outsideControl);
pageDocument.dispatch("keydown", {target: outsideControl, key: "Tab"});
assert.deepEqual(interrupts, [["shown", "Tab"]], "only the shown table is interrupted");
interrupts.length = 0;
const plainKey = (target, key, fields = {}) => ({target, key, altKey: false, ctrlKey: false, metaKey: false, ...fields});
pageDocument.dispatch("keydown", plainKey(shownRoot, "ArrowDown"));
pageDocument.dispatch("keydown", plainKey(shownRoot, "ArrowUp", {shiftKey: true}));
assert.deepEqual(interrupts, [], "the table's own Up/Down travel is not an interrupt");
pageDocument.dispatch("keydown", plainKey(shownRoot, "ArrowDown", {ctrlKey: true}));
pageDocument.dispatch("keydown", plainKey(outsideControl, "ArrowDown"));
pageDocument.dispatch("keydown", plainKey(shownRoot, "Home"));
pageDocument.dispatch("wheel", {target: shownRoot});
assert.deepEqual(interrupts, [["shown", "ArrowDown"], ["shown", "ArrowDown"], ["shown", "Home"], ["shown", "pointer"]]);
shownTree.commitWindow(shownTree.beginWindowRequest(), fixtureWindow(0, 8));
shownRoot.focus();
dispatchKey(shownRoot, "End");
const pendingTravel = interruptRequests.at(-1);
assert.equal(pendingTravel.index, fixtureViews.maximum.total - 1);
interrupts.length = 0;
const inRowTarget = treeItems(shownRoot)[1].children[1];
pageDocument.dispatch("keydown", plainKey(inRowTarget, "ArrowDown"));
pageDocument.dispatch("keydown", plainKey(inRowTarget, "ArrowUp", {shiftKey: true}));
assert.deepEqual([interrupts, interruptCancels], [[], []],
  "Up/Down pressed inside a row is the table's own travel and keeps pending travel");
pageDocument.dispatch("pointerdown", {target: outsideControl});
assert.deepEqual(interruptCancels, [pendingTravel.generation], "an interrupt retires pending keyboard travel");
interrupts.length = 0;
shownPage.remove();
pageDocument.dispatch("pointerdown", {target: outsideControl});
assert.deepEqual(interrupts, [], "a detached table is not interrupted");
shownTree.dispose();
hiddenTree.dispose();
assert.equal(documentListenerCount(), 0);

// Flat and row-action tables: static row groups of instance-height rows.
{
  const flatDocument = new TestDocument();
  const make = (tag = "div") => flatDocument.createElement(tag);
  const FLAT_H = 56;
  assert.throws(() => dataTable.createTree(make(), {mode: "grid"}, FLAT_H), /table mode must be flat or row-action/);
  for (const option of ["activate", "emptyText", "requestIndex", "highlight", "initialActive", "reuseRow"]) {
    assert.throws(() => dataTable.createTree(make(), {mode: "flat", [option]: () => {}}, FLAT_H),
      new RegExp(`flat table option ${option} is not supported`));
  }
  for (const slots of [-1, 1.5, "5"]) {
    assert.throws(() => dataTable.createTree(make(), {mode: "flat", slots}, FLAT_H), /table slots/);
  }
  assert.throws(() => dataTable.createTree(make(), {mode: "flat"}), /tree row height/);
  assert.throws(() => dataTable.createTree(make(), {mode: "row-action", decorateRow: 1}, FLAT_H),
    /tree decorateRow callback must be a function/);
  assert.throws(() => dataTable.createTree(make(), {mode: "flat", rowKey: "id"}, FLAT_H),
    /tree rowKey callback must be a function/);

  const fillersOf = (root) => root.children.filter((child) => child.classList.contains("nami-data-table__row--filler"));
  const rowsOf = (root) => root.children.filter((child) => !child.classList.contains("nami-data-table__row--filler"));
  const assertFillersFollowRows = (root, rowCount, fillerCount) => {
    assert.equal(rowsOf(root).length, rowCount);
    assert.equal(fillersOf(root).length, fillerCount);
    assert.ok(root.children.slice(rowCount).every((child) => fillersOf(root).includes(child)),
      "fillers follow every row, so they never shift the rows' zebra");
    for (const filler of fillersOf(root)) {
      assert.ok(filler.classList.contains("nami-data-table__row"), "a filler shares the row height and zebra");
      assert.equal(filler.ariaHidden, "true");
      assert.equal(filler.inert, true);
      assert.equal(filler.getAttribute("role"), null);
      assert.equal(filler.children.length, 0, "a filler holds nothing to hover, press or tab to");
    }
  };

  // Flat mode, as for the batch table: zebra only, rebuilt per render, no ids.
  const batchRoot = make();
  batchRoot.clientHeight = 3 * FLAT_H;
  const decorated = [];
  const batch = dataTable.createTree(batchRoot, {
    mode: "flat", slots: 5,
    decorateRow: (element, row, kept) => {
      assert.equal(kept, false, "without rowKey no row is kept");
      decorated.push(row);
      const text = make();
      const remove = make("button");
      remove.addEventListener("click", () => decorated.push("remove"));
      element.append(text, remove);
    },
  }, FLAT_H);
  assert.deepEqual(Object.keys(batch).sort(), ["dispose", "setRows"]);
  assert.equal(batchRoot.getAttribute("role"), "rowgroup");
  assert.ok(batchRoot.classList.contains("nami-data-table"));
  assert.ok(!batchRoot.classList.contains("nami-data-table--row-action"));
  assert.ok(!batchRoot.classList.contains("nami-tree"));
  assert.equal(batchRoot.style.getPropertyValue("--row-h"), "56px");
  assert.equal(batchRoot.tabIndex, undefined, "a flat table is no list Tab stop");
  assert.equal(batchRoot.listeners.get("focus"), undefined);
  assert.equal(batchRoot.children.length, 0, "fillers come with the first render");
  batch.setRows([]);
  assertFillersFollowRows(batchRoot, 0, 5);

  const batchRows = [{name: "first"}, {name: "second"}];
  batch.setRows(batchRows);
  assertFillersFollowRows(batchRoot, 2, 3);
  assert.equal(decorated[0], batchRows[0], "decorateRow receives the page's own row");
  assert.equal(decorated[1], batchRows[1]);
  const firstBatchRows = rowsOf(batchRoot);
  for (const row of firstBatchRows) {
    assert.ok(row.classList.contains("nami-data-table__row"));
    assert.ok(!row.classList.contains("nami-tree-row"));
    assert.equal(row.getAttribute("role"), "row");
    assert.equal(row.id, undefined, "flat rows have no ids");
    assert.equal(row.dataset.nodeId, undefined);
    for (const cell of row.children) {
      assert.ok(cell.classList.contains("nami-data-table__cell"));
      assert.equal(cell.getAttribute("role"), "cell");
    }
    assert.equal(row.children[1].tabIndex, undefined, "a row's controls keep their own Tab stops");
  }
  dispatchClick(firstBatchRows[0].children[0]);
  assert.equal(decorated.includes("remove"), false, "a flat row forwards no click");
  let flatPrevented = false;
  batchRoot.dispatch("keydown", {key: "ArrowDown", preventDefault: () => { flatPrevented = true; }});
  batchRoot.dispatch("keydown", {key: "End", preventDefault: () => { flatPrevented = true; }});
  assert.equal(flatPrevented, false, "a flat table has no arrow travel");
  dispatchUnconsumedKey(firstBatchRows[0].children[1], "ArrowDown");
  dispatchUnconsumedKey(firstBatchRows[0].children[1], "Home");
  assert.ok(batchRoot.children.every((child) => child.dataset.active === undefined));
  assert.equal(batchRoot.getAttribute("aria-activedescendant"), null);

  batch.setRows(batchRows);
  assert.ok(rowsOf(batchRoot).every((row, index) => row !== firstBatchRows[index]), "without rowKey each render rebuilds");
  assert.ok(firstBatchRows.every((row) => row.parentElement === null));
  assertFillersFollowRows(batchRoot, 2, 3);
  const sixRows = Array.from({length: 6}, (_value, index) => ({name: `row-${index}`}));
  batch.setRows(sixRows);
  assertFillersFollowRows(batchRoot, 6, 0);
  batch.setRows(sixRows.slice(0, 1));
  assertFillersFollowRows(batchRoot, 1, 4);
  assert.throws(() => batch.setRows("rows"), /at most 256 rows/);
  // One window covers every row, so no scroll or resize asks for another; a
  // read would throw from the frame. The fixture's maximum window serves as
  // 256 page rows.
  const fullRows = fixtureViews.maximum.rows;
  assert.equal(fullRows.length, 256);
  assert.throws(() => batch.setRows([...fullRows, {}]), /at most 256 rows/);
  batch.setRows(fullRows);
  assertFillersFollowRows(batchRoot, 256, 0);
  flatDocument.defaultView.flushAnimationFrame();
  for (const top of [100 * FLAT_H, 253 * FLAT_H, 40 * FLAT_H, 0, 255 * FLAT_H]) {
    batchRoot.dispatch("wheel");
    batchRoot.scrollTop = top;
    batchRoot.dispatch("scroll");
    flatDocument.defaultView.flushAnimationFrame();
  }
  batchRoot.clientHeight = 9 * FLAT_H;
  flatDocument.defaultView.triggerResize(batchRoot);
  flatDocument.defaultView.flushAnimationFrame();
  batchRoot.scrollTop = 255 * FLAT_H;
  batchRoot.dispatch("scroll");
  flatDocument.defaultView.flushAnimationFrame();
  assert.equal(batchRoot.scrollTop, 255 * FLAT_H, "a render keeps the page's scroll");
  batch.setRows(fullRows.slice(0, 3));
  assert.equal(batchRoot.scrollTop, 255 * FLAT_H, "the substrate sets no scroll for a flat render");
  flatDocument.defaultView.flushAnimationFrame();

  // A commit while the table is detached and unmeasured paints on return.
  const detachedRoot = make();
  const detached = dataTable.createTree(detachedRoot, {mode: "flat", slots: 5, decorateRow: (element) => element.append(make())}, FLAT_H);
  detached.setRows([{}, {}]);
  assertFillersFollowRows(detachedRoot, 2, 3);
  make().append(detachedRoot);
  flatDocument.defaultView.flushAnimationFrame();
  assertFillersFollowRows(detachedRoot, 2, 3);
  detached.dispose();

  batch.dispose();
  assert.throws(() => batch.setRows([]), /table controller is disposed/);

  // Row-action mode, as for Recent pairs: rows are kept by key and the row's
  // button stays the action.
  const actionRoot = make();
  const actions = [];
  const decorations = [];
  const actionOf = (element) => element.children[0].children[0];
  const actionTable = dataTable.createTree(actionRoot, {
    mode: "row-action", slots: 2, rowKey: (row) => row.id,
    decorateRow: (element, row, kept) => {
      decorations.push([element, row, kept]);
      if (!kept) {
        const folders = make();
        const status = make();
        const select = make("button");
        const label = make("span");
        const other = make("button");
        select.dataset.rowAction = "";
        select.append(label);
        select.addEventListener("click", () => actions.push(element.dataset.mappingId));
        other.addEventListener("click", () => actions.push(`other-${element.dataset.mappingId}`));
        folders.append(select);
        status.append(other);
        element.append(folders, status);
      }
      element.dataset.mappingId = row.id;
      actionOf(element).disabled = !row.online;
    },
  }, FLAT_H);
  assert.ok(actionRoot.classList.contains("nami-data-table"));
  assert.ok(actionRoot.classList.contains("nami-data-table--row-action"));
  assert.equal(actionRoot.getAttribute("role"), "rowgroup");
  assert.equal(actionRoot.tabIndex, undefined);
  const pair = (id, online = true) => ({id, online});
  const rowFor = (id) => rowsOf(actionRoot).find((row) => row.dataset.mappingId === id);
  const assertKeyedRows = (ids) => assert.deepEqual(rowsOf(actionRoot).map((row) => row.dataset.mappingId), ids);
  const firstPairs = [pair("m1"), pair("m2", false), pair("m3")];
  actionTable.setRows(firstPairs);
  assertKeyedRows(["m1", "m2", "m3"]);
  assertFillersFollowRows(actionRoot, 3, 0);
  assert.deepEqual(decorations.map(([element, row, kept]) => [element.dataset.mappingId, row, kept]),
    firstPairs.map((row) => [row.id, row, false]), "decorateRow receives each new row by identity, not kept");
  const [rowA, rowB, rowC] = rowsOf(actionRoot);
  assert.equal(actionOf(rowA).dataset.rowAction, "", "the CSS keys on the row's data-row-action button");
  const stops = () => rowsOf(actionRoot).map((row) => actionOf(row).tabIndex);
  assert.deepEqual(stops(), [0, -1, -1]);
  assert.equal(rowA.getAttribute("aria-disabled"), null, "disabled paint comes from the button, not the row");

  // As Setup: a click anywhere outside the button clicks it once.
  dispatchClick(rowA.children[1]);
  assert.deepEqual(actions, ["m1"], "a click elsewhere on the row clicks its button once");
  dispatchClick(rowA);
  assert.deepEqual(actions, ["m1", "m1"]);
  dispatchClick(actionOf(rowA).children[0]);
  assert.deepEqual(actions, ["m1", "m1", "m1"], "a click inside the button acts once, never again through the row");
  dispatchClick(actionOf(rowA));
  assert.deepEqual(actions, ["m1", "m1", "m1", "m1"], "a click on the button acts once");
  dispatchClick(rowA.children[1].children[0]);
  assert.deepEqual(actions.slice(4), ["other-m1", "m1"], "any other target in the row also clicks the action");
  dispatchClick(rowB.children[1]);
  assert.equal(actions.length, 6, "a disabled action is not clicked");
  let actionPrevented = false;
  actionRoot.dispatch("keydown", {key: "ArrowDown", preventDefault: () => { actionPrevented = true; }});
  actionRoot.dispatch("keydown", {key: "Enter", preventDefault: () => { actionPrevented = true; }});
  assert.equal(actionPrevented, false, "the row group itself owns no keys");
  actionOf(rowA).focus();
  dispatchKey(actionOf(rowA), "ArrowDown");
  assert.equal(flatDocument.activeElement, actionOf(rowC), "skip a disabled row");
  dispatchClick(rowA.children[1]);
  assert.equal(actions.pop(), "m1", "a forwarded click activates without moving keyboard focus");
  assert.deepEqual(stops(), [-1, -1, 0]);
  dispatchKey(actionOf(rowC), "ArrowDown");
  assert.equal(flatDocument.activeElement, actionOf(rowC), "no wrap");
  dispatchKey(actionOf(rowC), "Home");
  assert.equal(flatDocument.activeElement, actionOf(rowA));
  dispatchKey(actionOf(rowA), "End");
  assert.equal(flatDocument.activeElement, actionOf(rowC));
  dispatchKey(actionOf(rowC), "ArrowUp");
  assert.equal(flatDocument.activeElement, actionOf(rowA));
  for (const key of ["Tab", "Enter", " ", "ArrowLeft"]) dispatchUnconsumedKey(actionOf(rowA), key);
  dispatchUnconsumedKey(rowA.children[1].children[0], "End");
  actionOf(rowA).dispatch("keydown", {key: "ArrowDown", altKey: true, preventDefault: assert.fail});
  assert.equal(flatDocument.activeElement, actionOf(rowA));
  assert.equal(actions.length, 6);

  // Keyed reuse: rows that only shift keep their element, unmoved, so focus
  // inside them survives the render.
  flatDocument.activeElement = actionOf(rowA);
  decorations.length = 0;
  const frontPairs = [pair("m0"), pair("m1"), pair("m2", false), pair("m3")];
  actionTable.setRows(frontPairs);
  assertKeyedRows(["m0", "m1", "m2", "m3"]);
  assert.deepEqual(stops(), [-1, 0, -1, -1], "a front insert preserves the Tab stop");
  assert.equal(rowFor("m1"), rowA, "a front insert keeps each shifted row");
  assert.equal(rowFor("m2"), rowB);
  assert.equal(rowFor("m3"), rowC);
  for (const row of [rowA, rowB, rowC]) assert.equal(row.detachCount, undefined, "a shifted row is never moved");
  assert.equal(flatDocument.activeElement, actionOf(rowA));
  assert.deepEqual(decorations.map(([element, row, kept]) => [element, row, kept]),
    [[rowFor("m0"), frontPairs[0], false], [rowA, frontPairs[1], true], [rowB, frontPairs[2], true], [rowC, frontPairs[3], true]],
    "a kept row is updated with the page's new row");
  const rowZero = rowFor("m0");

  actionTable.setRows([pair("m0"), pair("m1"), pair("m3")]);
  assertKeyedRows(["m0", "m1", "m3"]);
  assert.equal(rowB.parentElement, null, "a removed key drops its row");
  assert.equal(rowFor("m3"), rowC, "a middle removal keeps the rows after it");
  for (const row of [rowZero, rowA, rowC]) assert.equal(row.detachCount, undefined);

  actionTable.setRows([pair("m3"), pair("m0"), pair("m1", false)]);
  assertKeyedRows(["m3", "m0", "m1"]);
  assert.deepEqual([rowFor("m3"), rowFor("m0"), rowFor("m1")], [rowC, rowZero, rowA], "a reorder keeps every element");
  assert.equal(rowC.moveCount, 1, "only the out-of-place row moves");
  assert.equal(rowZero.detachCount, undefined);
  assert.equal(rowA.detachCount, undefined);
  assert.equal(actionOf(rowA).disabled, true, "the update hook disables a kept row");
  assert.deepEqual(stops(), [0, -1, -1], "fall back when the focused action is disabled");
  dispatchClick(rowA.children[1]);
  assert.equal(actions.length, 6, "a row disabled on update is not clicked");
  assertFillersFollowRows(actionRoot, 3, 0);

  // A reorder also moves a kept row whose index did not change ([A,B,C] to
  // [C,B,A] moves B); a move keeps the row's state and the focus inside it.
  const reorderRoot = make();
  const reorderTable = dataTable.createTree(reorderRoot, {
    mode: "row-action", rowKey: (row) => row.id,
    decorateRow: (element, row, kept) => {
      if (!kept) { const button = make("button"); button.dataset.rowAction = ""; element.append(button); }
      element.dataset.id = row.id;
    },
  }, FLAT_H);
  reorderTable.setRows([pair("a"), pair("b"), pair("c")]);
  const [rowKeptA, rowKeptB, rowKeptC] = reorderRoot.children;
  flatDocument.activeElement = rowKeptB.children[0];
  reorderTable.setRows([pair("c"), pair("b"), pair("a")]);
  assert.deepEqual(reorderRoot.children, [rowKeptC, rowKeptB, rowKeptA]);
  assert.equal(flatDocument.activeElement, rowKeptB.children[0], "a reorder keeps focus inside a moved row");
  for (const row of [rowKeptA, rowKeptB, rowKeptC]) assert.equal(row.detachCount, undefined, "a kept row is moved, not detached");
  assert.equal(rowKeptB.moveCount, 1, "a kept row moves through moveBefore");
  reorderTable.dispose();
  // Without moveBefore a kept row moves with insertBefore.
  const plainRoot = make();
  plainRoot.moveBefore = undefined;
  const plainTable = dataTable.createTree(plainRoot, {
    mode: "flat", rowKey: (row) => row.id, decorateRow: (element, row) => { element.dataset.id = row.id; },
  }, FLAT_H);
  plainTable.setRows([pair("a"), pair("b"), pair("c")]);
  const [plainA, plainB, plainC] = plainRoot.children;
  plainTable.setRows([pair("c"), pair("b"), pair("a")]);
  assert.deepEqual(plainRoot.children, [plainC, plainB, plainA], "the fallback reorders kept rows");
  assert.equal(plainB.detachCount, 1);
  plainTable.dispose();

  assert.throws(() => actionTable.setRows([pair("m3"), pair("m3")]), /table row keys must be unique/);
  assertKeyedRows(["m3", "m0", "m1"]);
  actionTable.setRows([pair("m3")]);
  assertFillersFollowRows(actionRoot, 1, 1);
  assert.equal(rowsOf(actionRoot)[0], rowC);
  actionTable.setRows([]);
  assertFillersFollowRows(actionRoot, 0, 2);
  actionTable.setRows([pair("m3")]);
  assert.notEqual(rowFor("m3"), rowC, "a key that left the table comes back as a new row");
  assert.deepEqual(stops(), [0]);
  actionTable.setRows([pair("m3", false)]);
  assert.deepEqual(stops(), [-1]);
  assertFillersFollowRows(actionRoot, 1, 1);
  actionTable.dispose();

  // Cells and the one action are settled after every update, so an update that
  // replaces cells or drops the action is not skipped.
  const settledRoot = make();
  let replaceCells = false;
  const settled = dataTable.createTree(settledRoot, {
    mode: "row-action", rowKey: (row) => row.id,
    decorateRow: (element, row) => {
      const cell = make();
      if (row.action !== false) {
        const select = make("button");
        select.dataset.rowAction = "";
        cell.append(select);
      }
      if (replaceCells || element.children.length === 0) element.replaceChildren(cell, make());
    },
  }, FLAT_H);
  settled.setRows([{id: "a"}]);
  const settledRow = settledRoot.children[0];
  const originalCells = [...settledRow.children];
  replaceCells = true;
  settled.setRows([{id: "a"}]);
  assert.equal(settledRoot.children[0], settledRow);
  assert.ok(settledRow.children.every((cell) => !originalCells.includes(cell)));
  for (const cell of settledRow.children) {
    assert.ok(cell.classList.contains("nami-data-table__cell"), "a replaced cell is settled");
    assert.equal(cell.getAttribute("role"), "cell");
  }
  assert.throws(() => settled.setRows([{id: "a", action: false}]), /one data-row-action button/,
    "an update that drops the action is rejected");
  settled.dispose();

  // Each row-action row needs exactly one data-row-action button.
  for (const [label, decorateRow] of [
    ["none", (element) => element.append(make())],
    ["two", (element) => {
      const first = make("button");
      const second = make("button");
      first.dataset.rowAction = "";
      second.dataset.rowAction = "";
      element.append(first, second);
    }],
    ["not a button", (element) => {
      const cell = make();
      cell.dataset.rowAction = "";
      element.append(cell);
    }],
  ]) {
    const invalid = dataTable.createTree(make(), {mode: "row-action", decorateRow}, FLAT_H);
    assert.throws(() => invalid.setRows([{}]), /one data-row-action button/, label);
    invalid.dispose();
  }
}

process.stdout.write(`${JSON.stringify({
  fixture_schema: fixture.schema,
  fixture_sha256: fixtureSha256,
  fixture_size: fixtureBytes.length,
})}\n`);

function localRow(index, nodeId, display, options = {}) {
  const container = options.container ?? false;
  return Object.freeze({
    node_id: nodeId,
    display,
    depth: options.depth ?? 0,
    is_container: container,
    visible_index: index,
    parent_visible_index: options.parent ?? null,
    first_child_visible_index: options.firstChild ?? null,
    position_in_set: options.position ?? 1,
    set_size: options.setSize ?? 1,
    expanded: container
      ? (options.expanded === undefined ? false : options.expanded)
      : null,
  });
}

function fixtureWindow(offset, count) {
  const rows = fixtureViews.maximum.rows.slice(offset, offset + count);
  assert.equal(rows.length, count);
  return {
    offset,
    total: fixtureViews.maximum.total,
    rows,
  };
}

function visibleFilesystemText(value) {
  return value.replace(
    /[\u0000-\u001f\u007f-\u009f\u00ad\u061c\u200b\u200e-\u200f\u2028-\u202e\u2060-\u206f\ufeff\u27e6-\u27e7]/gu,
    (character) =>
      `⟦U+${character.codePointAt(0).toString(16).toUpperCase().padStart(4, "0")}⟧`,
  );
}

function assertTreeFixture(value) {
  assert.deepEqual(Object.keys(value).sort(), ["node_ids", "schema", "views"]);
  assert.equal(value.schema, "namisync-tree-window-fixture-v1");
  assert.deepEqual(Object.keys(value.node_ids).sort(), [
    "layout_control",
    "long_unicode",
    "ordinary_unicode",
    "projection",
  ]);
  assert.equal(new Set(Object.values(value.node_ids)).size, 4);
  for (const nodeId of Object.values(value.node_ids)) {
    assert.match(nodeId, /^node-[0-9a-f]{32}$/u);
  }
  assert.deepEqual(Object.keys(value.views).sort(), [
    "empty",
    "head",
    "layout_control",
    "maximum",
    "next",
    "pointer_collapsed",
    "pointer_expanded",
    "projected_empty",
    "tail",
  ]);
  const rowKeys = [
    "blocked_reason",
    "dependency_count",
    "depth",
    "display",
    "expanded",
    "first_child_visible_index",
    "highlighted",
    "is_container",
    "move_group",
    "move_peer_id",
    "mtime_ns",
    "node_id",
    "notice",
    "operation_count",
    "operation_id",
    "operation_kind",
    "parent_visible_index",
    "position_in_set",
    "presentation_kind",
    "prior_name",
    "reason",
    "recall",
    "risk",
    "row_kind",
    "selectable_operation_count",
    "selected_operation_count",
    "selection",
    "selection_exclusion_reason",
    "set_size",
    "size",
    "visible_index",
  ];
  for (const windowValue of Object.values(value.views)) {
    assert.deepEqual(Object.keys(windowValue).sort(), [
      "disposition", "highlight_revision", "offset", "rows", "total", "view_revision",
    ]);
    assert.ok(windowValue.rows.length <= 256);
    for (const [relativeIndex, rowValue] of windowValue.rows.entries()) {
      assert.deepEqual(Object.keys(rowValue).sort(), rowKeys);
      assert.equal(rowValue.visible_index, windowValue.offset + relativeIndex);
      assert.match(rowValue.node_id, /^node-[0-9a-f]{32}$/u);
    }
  }
  assert.equal(value.views.empty.total, 0);
  assert.deepEqual(value.views.empty.rows, []);
  assert.equal(value.views.maximum.rows.length, 256);
  assert.ok(value.views.maximum.total > 256);
  assert.equal(
    value.views.tail.rows.at(-1).visible_index,
    value.views.tail.total - 1,
  );
}

// Ends the user's scroll gesture: enough frames and time pass with no scroll.
function endGesture(document) {
  for (let frame = 0; frame < 8; frame += 1) document.defaultView.flushAnimationFrame();
}

function dispatchKey(element, key) {
  const event = {
    key,
    defaultPrevented: false,
    altKey: false,
    ctrlKey: false,
    metaKey: false,
    preventDefault() {
      this.defaultPrevented = true;
    },
  };
  element.dispatch("keydown", event);
  assert.equal(event.defaultPrevented, true);
}

function dispatchUnconsumedKey(element, key) {
  let prevented = false;
  element.dispatch("keydown", {
    key,
    defaultPrevented: false,
    altKey: false,
    ctrlKey: false,
    metaKey: false,
    preventDefault() {
      prevented = true;
    },
  });
  assert.equal(prevented, false);
}

function clickEvent() {
  return {
    cancelBubble: false,
    stopPropagation() {
      this.cancelBubble = true;
    },
  };
}

function dispatchClick(element) {
  element.dispatch("click", clickEvent());
}

function assertSpacer(element) {
  assert.ok(element.classList.contains("nami-tree__spacer"));
  assert.equal(element.ariaHidden, "true");
  assert.notEqual(element.getAttribute("role"), "treeitem");
}

function treeItems(element) {
  const items = element.children.filter(
    (child) => child.getAttribute("role") === "treeitem",
  );
  for (const item of items) {
    assert.equal(item.role, undefined);
  }
  return items;
}

function fingerprint(element) {
  return element.children.map((child) => ({
    id: child.id ?? null,
    nodeId: child.dataset.nodeId ?? null,
    text: child.children.at(-1)?.textContent ?? null,
    blockSize: child.style.blockSize,
  }));
}
