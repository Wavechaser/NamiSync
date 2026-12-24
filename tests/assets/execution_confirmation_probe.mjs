import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";

class ElementFake {
  constructor(tagName, ownerDocument) {
    this.tagName = tagName.toUpperCase();
    this.ownerDocument = ownerDocument;
    this.children = [];
    this.parentElement = null;
    this.listeners = new Map();
    this.attributes = new Map();
    this.dataset = {};
    this.textContent = "";
    this.disabled = false;
    this.inert = false;
    this.isConnected = true;
    this.open = false;
    this.animations = [];
    this.style = new StyleFake();
  }

  append(...values) {
    for (const value of values) {
      value.parentElement = this;
      this.children.push(value);
    }
  }

  replaceChildren(...values) {
    this.children = [];
    this.append(...values);
  }

  addEventListener(name, callback, options = {}) {
    const listeners = this.listeners.get(name) ?? [];
    listeners.push({ callback, once: options.once === true });
    this.listeners.set(name, listeners);
  }

  removeEventListener(name, callback) {
    this.listeners.set(
      name,
      (this.listeners.get(name) ?? []).filter((entry) => entry.callback !== callback),
    );
  }

  dispatch(name, target = this, fields = {}) {
    const event = {
      target,
      currentTarget: this,
      defaultPrevented: false,
      propagationStopped: false,
      ...fields,
      preventDefault() { this.defaultPrevented = true; },
      stopPropagation() { this.propagationStopped = true; },
    };
    const retained = [];
    for (const entry of this.listeners.get(name) ?? []) {
      entry.callback(event);
      if (!entry.once) retained.push(entry);
    }
    this.listeners.set(name, retained);
    return event;
  }

  setAttribute(name, value) { this.attributes.set(name, String(value)); }

  showModal() { this.open = true; }
  close() { this.open = false; }
  focus() { this.ownerDocument.activeElement = this; }
  getAnimations() { return this.animations; }
}

class DocumentFake {
  constructor() {
    this.activeElement = null;
    this.documentElement = new ElementFake("html", this);
    this.body = new ElementFake("body", this);
  }
  createElement(tagName) { return new ElementFake(tagName, this); }
}

class StyleFake {
  constructor() { this.values = new Map(); }
  getPropertyValue(name) { return this.values.get(name)?.value ?? ""; }
  getPropertyPriority(name) { return this.values.get(name)?.priority ?? ""; }
  setProperty(name, value, priority = "") {
    this.values.set(name, { value: String(value), priority: String(priority) });
  }
  removeProperty(name) { this.values.delete(name); }
}

globalThis.HTMLElement = ElementFake;
globalThis.document = new DocumentFake();
const animationFrames = [];
globalThis.requestAnimationFrame = (callback) => { animationFrames.push(callback); };

function frame() {
  const callbacks = animationFrames.splice(0);
  for (const callback of callbacks) callback();
}

function moduleUrl(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

const renderUrl = moduleUrl(
  "export const renderText = (element, text) => { element.textContent = text; };\n"
    + "export const renderFilesystemText = (element, text) => { element.textContent = `path:${text}`; };\n"
    + "export const updateText = (element, text) => { if (element.textContent !== text) element.textContent = text; };",
);
const source = (await readFile(process.argv[2], "utf8"))
  .replace("./render.js", renderUrl);
const { createExecutionConfirmation } = await import(moduleUrl(source));

const app = document.createElement("main");
const popup = document.createElement("div");
const trigger = document.createElement("button");
document.activeElement = trigger;
const confirmation = createExecutionConfirmation([app, popup]);
document.body.append(confirmation.element);
const dialog = confirmation.element;
const cancel = findByDataset(dialog, "cancelExecution");
const confirm = findByDataset(dialog, "confirmExecution");

let canceled = 0;
let confirmed = 0;
document.documentElement.style.setProperty("overflow", "clip", "important");
let finishEntrance;
dialog.animations = [{
  effect: { getComputedTiming: () => ({ endTime: 200 }) },
  finished: new Promise((resolve) => { finishEntrance = resolve; }),
}];
confirmation.show({
  destructiveOperationCount: 2,
  returnFocus: trigger,
  onCancel: () => { canceled += 1; },
  onConfirm: () => { confirmed += 1; },
});
assert.equal(dialog.tagName, "DIALOG");
assert.equal(dialog.open, true);
assert.equal(app.inert, true);
assert.equal(popup.inert, true);
assert.equal(document.activeElement, cancel, "Cancel receives initial focus");
assert.equal(document.documentElement.style.getPropertyValue("overflow"), "hidden");
assert.equal(document.documentElement.style.getPropertyPriority("overflow"), "important");
assert.ok(walk(dialog).some((item) => item.textContent === "2 selected destructive operations"));

for (const name of ["pointerdown", "pointerup", "click", "dblclick", "contextmenu", "wheel"]) {
  const event = dialog.dispatch(name);
  assert.equal(event.defaultPrevented, true, `${name} is consumed on the smoke`);
  assert.equal(event.propagationStopped, true, `${name} cannot reach the page`);
}
const consequenceContent = walk(dialog).find(
  (item) => item.id === "execution-confirmation-consequence",
);
const contentWheel = dialog.dispatch("wheel", consequenceContent);
assert.equal(contentWheel.defaultPrevented, false, "dialog content keeps native wheel scrolling");
assert.equal(canceled, 0);
assert.equal(confirmed, 0);
assert.equal(dialog.open, true);

const escape = dialog.dispatch("cancel");
assert.equal(escape.defaultPrevented, true);
assert.equal(canceled, 1);
assert.equal(dialog.open, true, "the native modal remains open through its exit state");
assert.equal(app.inert, true, "the page remains inert through dialog closing");
frame();
frame();
assert.equal(dialog.dataset.closing, "true");
dialog.dispatch("transitionend", dialog, { propertyName: "transform" });
assert.equal(dialog.open, true, "an unrelated transition cannot release the smoke");
finishEntrance();
await Promise.resolve();
await Promise.resolve();
assert.equal(dialog.open, false);
assert.equal(app.inert, false);
assert.equal(popup.inert, false);
assert.equal(document.activeElement, trigger, "focus returns after native close");
assert.equal(document.documentElement.style.getPropertyValue("overflow"), "clip");
assert.equal(document.documentElement.style.getPropertyPriority("overflow"), "important");

document.activeElement = trigger;
let finishExit;
dialog.animations = [{
  effect: { getComputedTiming: () => ({ endTime: 200 }) },
  finished: new Promise((resolve) => { finishExit = resolve; }),
}];
confirmation.show({
  destructiveOperationCount: 1,
  returnFocus: trigger,
  onCancel: () => { canceled += 1; },
  onConfirm: () => { confirmed += 1; },
});
confirm.dispatch("click");
confirm.dispatch("click");
assert.equal(confirmed, 1, "double activation submits once");
assert.equal(canceled, 1);
assert.equal(dialog.open, true);
assert.equal(dialog.dispatch("pointerdown").defaultPrevented, true);
frame();
frame();
finishExit();
await Promise.resolve();
await Promise.resolve();
assert.equal(dialog.open, false);
assert.equal(document.activeElement, trigger);

const rebaseline = createExecutionConfirmation([app, popup], {
  id: "rebaseline-confirmation", heading: "Confirm Rebaseline",
  consequence: "Replace evidence for all selected files.", confirm: "Confirm Rebaseline",
  count: (value, detail) => `${value} selected files · ${detail}`,
});
document.body.append(rebaseline.element);
rebaseline.show({destructiveOperationCount:3, countDetail:"2 hidden by filters or search",
  returnFocus:trigger, onCancel:() => { canceled += 1; }, onConfirm:() => { confirmed += 1; }});
assert.equal(rebaseline.element.id, "rebaseline-confirmation");
assert.equal(walk(rebaseline.element).find(item => item.id === "rebaseline-confirmation-count").textContent,
  "3 selected files · 2 hidden by filters or search");
findByDataset(rebaseline.element, "cancelExecution").dispatch("click");
frame(); frame(); frame();
assert.equal(rebaseline.element.open, false);

// One dialog may name what it acts on, ask about none (least 0) and carry
// warning lines, all read with the count; the next showing starts clean.
const forget = createExecutionConfirmation([app, popup], { id: "forget-confirmation", least: 0,
  count: (value, detail) => `${value} rows · ${detail}` });
document.body.append(forget.element);
const part = (name) => walk(forget.element).find((item) => item.id === `forget-confirmation-${name}`);
const asked = { onCancel() {}, onConfirm() {}, countDetail: "no pairs" };
let endFocus = trigger;
forget.show({ ...asked, destructiveOperationCount: 0, subject: "E:\\Photos", notes: ["First.", "Second."],
  returnFocus: () => endFocus });
assert.deepEqual(forget.element.children.map((item) => item.id).filter(Boolean),
  ["title", "subject", "consequence", "count", "notes"].map((name) => `forget-confirmation-${name}`));
assert.equal(part("subject").textContent, "path:E:\\Photos", "the subject is rendered as filesystem text");
assert.equal(part("count").textContent, "0 rows · no pairs");
assert.deepEqual(part("notes").children.map((line) => line.textContent), ["First.", "Second."]);
assert.deepEqual([part("subject").hidden, part("notes").hidden], [false, false]);
assert.equal(forget.element.attributes.get("aria-describedby"),
  ["subject", "consequence", "count", "notes"].map((name) => `forget-confirmation-${name}`).join(" "));
// The control to return to is chosen as the dialog ends, not as it opens.
endFocus = document.createElement("button");
findByDataset(forget.element, "cancelExecution").dispatch("click");
frame(); frame(); frame();
assert.equal(document.activeElement, endFocus);
forget.show({ ...asked, destructiveOperationCount: 4, returnFocus: trigger });
assert.deepEqual([part("subject").hidden, part("notes").hidden, part("notes").children.length], [true, true, 0]);
assert.equal(forget.element.attributes.get("aria-describedby"), "forget-confirmation-consequence forget-confirmation-count");
findByDataset(forget.element, "cancelExecution").dispatch("click");
frame(); frame(); frame();
for (const bad of [{ destructiveOperationCount: -1 }, { subject: 3 }, { notes: "First." }, { notes: [null] }, { returnFocus: null }]) {
  assert.throws(() => forget.show({ ...asked, destructiveOperationCount: 1, returnFocus: trigger, ...bad }), TypeError);
}
assert.throws(() => confirmation.show({ ...asked, destructiveOperationCount: 0, returnFocus: trigger }), TypeError,
  "a confirmation without least asks about at least one");

// A live dialog is restated while it is open; its confirm stays withheld until ready.
let stopped = 0, left = 0;
const live = createExecutionConfirmation([app, popup], { id: "live-confirmation", least: 0, live: true, confirm: "Stop all",
  count: (_value, detail) => detail });
document.body.append(live.element);
const livePart = (name) => walk(live.element).find((item) => item.id === `live-confirmation-${name}`);
const liveConfirm = findByDataset(live.element, "confirmExecution"), liveDismiss = findByDataset(live.element, "cancelExecution");
const waiting = { destructiveOperationCount: 0, countDetail: "Pausing", ready: false, dismiss: "Keep paused" };
live.update(waiting);
assert.equal(livePart("count").textContent, "", "a closed dialog is not restated");
const openLive = () => live.show({ ...waiting, returnFocus: trigger, onCancel: () => { left += 1; }, onConfirm: () => { stopped += 1; } });
openLive();
assert.equal(livePart("count").attributes.get("role"), "status");
assert.deepEqual([liveConfirm.disabled, liveDismiss.textContent, document.activeElement === liveDismiss], [true, "Keep paused", true]);
liveConfirm.dispatch("click");
assert.deepEqual([stopped, live.element.open], [0, true]);
live.update({ destructiveOperationCount: 2, countDetail: "Two", notes: ["Queued."], dismiss: "Keep paused" });
assert.deepEqual([livePart("count").textContent, livePart("notes").children[0].textContent, liveConfirm.disabled], ["Two", "Queued.", false]);
const [note] = livePart("notes").children;
let writes = 0;
Object.defineProperty(livePart("count"), "textContent", { configurable: true, get: () => "Two", set: () => { writes += 1; } });
live.update({ destructiveOperationCount: 2, countDetail: "Two", notes: ["Queued."], dismiss: "Keep paused" });
assert.deepEqual([writes, livePart("notes").children[0] === note], [0, true], "an unchanged text is not announced again");
delete livePart("count").textContent;
liveConfirm.focus();
live.update({ ...waiting, countDetail: "None", dismiss: "Close" });
assert.deepEqual([liveConfirm.disabled, document.activeElement === liveDismiss, liveDismiss.textContent], [true, true, "Close"]);
live.update({ destructiveOperationCount: 1, countDetail: "One" });
liveConfirm.dispatch("click");
live.update({ ...waiting, countDetail: "Late" });
assert.deepEqual([stopped, left, livePart("count").textContent === "Late"], [1, 0, false], "one that is ending keeps what it said");
frame(); frame(); frame();
openLive();
live.element.dispatch("cancel");
frame(); frame(); frame();
assert.deepEqual([stopped, left], [1, 1]);
assert.throws(() => live.update({ ...waiting, ready: 1 }), TypeError);
assert.throws(() => confirmation.update({ destructiveOperationCount: 1 }), /update is invalid/, "only a live dialog is restated");

// A pointer confirms only with a press that began while the button was ready.
const ready = { destructiveOperationCount: 2, countDetail: "Two" };
const point = (detail = 1) => liveConfirm.dispatch("click", liveConfirm, { detail });
const presses = () => { liveConfirm.dispatch("pointerdown"); };
const leave = () => { live.element.dispatch("cancel"); frame(); frame(); frame(); };
stopped = 0;
openLive();
live.update(ready);
point();
assert.deepEqual([stopped, live.element.open], [0, true], "a press on the disabled button, of which the page hears nothing");
live.update(waiting);
presses();
live.update(ready);
point();
assert.equal(stopped, 0, "a press on the disabled button, released once it is ready");
presses();
live.update(waiting);
live.update(ready);
point();
assert.equal(stopped, 0, "it was withdrawn during the press");
presses();
point(2);
assert.equal(stopped, 0, "the second click of a double-click");
presses();
live.update({ ...ready, countDetail: "Two again" });
point();
assert.equal(stopped, 1, "a press while ready");
frame(); frame(); frame();
openLive();
live.update(ready);
liveConfirm.dispatch("click", liveConfirm, { detail: 0 });
assert.equal(stopped, 2, "a key has no press to wait for");
frame(); frame(); frame();
openLive();
for (const [key, repeat, held] of [["Enter", true, true], [" ", true, true], ["Enter", false, false], [" ", false, false], ["Tab", true, false]]) {
  assert.equal(live.element.dispatch("keydown", liveDismiss, { key, repeat }).defaultPrevented, held, `${key} ${repeat}`);
}
leave();

// One confirmation shows at a time: the next waits until the first has closed, whichever
// kind either is, and the page behind comes back once after the last.
const page = () => [app.inert, popup.inert, document.documentElement.style.getPropertyValue("overflow")];
const HELD = [true, true, "hidden"], FREE = [false, false, "clip"];
const second = document.createElement("button");
const kinds = { live: [live, ready], execution: [confirmation, { destructiveOperationCount: 1 }] };
for (const [first, next] of [["live", "execution"], ["execution", "live"]]) {
  for (const exit of [false, true]) {
    for (const answer of ["cancelExecution", "confirmExecution"]) {
      const said = [];
      const ask = (kind, returnFocus) => kinds[kind][0].show({ ...kinds[kind][1], returnFocus,
        onCancel: () => said.push(`${kind} cancel`), onConfirm: () => said.push(`${kind} confirm`) });
      const end = (kind) => findByDataset(kinds[kind][0].element, answer).dispatch("click");
      const opened = () => [first, next].map((kind) => kinds[kind][0].element.open);
      kinds.execution[0].element.animations = [];
      ask(first, trigger);
      if (exit) end(first);
      ask(next, second);
      frame();
      end(next);
      assert.deepEqual([opened(), page()], [[true, false], HELD], "one that waits cannot be answered");
      if (!exit) end(first);
      assert.equal(opened()[1], false);
      frame(); frame(); frame();
      assert.deepEqual([opened(), page(), said.length], [[false, true], HELD, 1], "nothing is answered for it");
      assert.equal(document.activeElement, findByDataset(kinds[next][0].element, "cancelExecution"));
      end(next);
      frame(); frame(); frame();
      const verb = answer === "cancelExecution" ? "cancel" : "confirm";
      assert.deepEqual([opened(), page(), said], [[false, false], FREE, [`${first} ${verb}`, `${next} ${verb}`]]);
      assert.equal(document.activeElement, second);
    }
  }
}
// While it waits it is restated, or withdrawn by its owner, without being shown.
const silent = { onCancel: () => assert.fail("not canceled"), onConfirm: () => assert.fail("not confirmed"), returnFocus: trigger };
let withdraw = confirmation.show({ ...silent, onCancel() {}, destructiveOperationCount: 1 });
live.show({ ...waiting, ...silent, onCancel() {} });
live.update(ready);
withdraw();
frame(); frame(); frame();
assert.deepEqual([livePart("count").textContent, liveConfirm.disabled], ["Two", false]);
withdraw = confirmation.show({ ...silent, destructiveOperationCount: 1 });
withdraw();
withdraw();
leave();
assert.deepEqual([dialog.open, page()], [false, FREE], "a withdrawn one never opens");
// Those that wait open in the order asked for, and none is lost. onTurn is asked as
// its turn comes: one that says false never opens, and the next takes the turn.
const queue = [[confirmation, "execution"], [rebaseline, "rebaseline"], [forget, "forget"]];
for (const skipped of [null, "execution", "rebaseline", "forget"]) {
  const shown = [], asked = [], ended = [];
  live.show({ ...waiting, ...silent, onCancel() {} });
  for (const [owner, name] of queue) {
    owner.show({ ...silent, destructiveOperationCount: 1, onCancel: () => ended.push(name),
      onTurn: () => { asked.push(name); return name !== skipped; } });
  }
  assert.deepEqual([asked, queue.map(([owner]) => owner.element.open)], [[], [false, false, false]]);
  live.element.dispatch("cancel");
  frame(); frame(); frame();
  for (let turn = queue.filter(([owner]) => owner.element.open); turn.length > 0; turn = queue.filter(([owner]) => owner.element.open)) {
    assert.equal(turn.length, 1, "one at a time");
    shown.push(turn[0][1]);
    turn[0][0].element.dispatch("cancel");
    frame(); frame(); frame();
  }
  const kept = queue.map(([, name]) => name).filter((name) => name !== skipped);
  assert.deepEqual([shown, asked, ended, page()], [kept, queue.map(([, name]) => name), kept, FREE]);
}
confirmation.show({ ...silent, onCancel() {}, destructiveOperationCount: 1 });
// One that cannot open once its turn comes is answered as canceled, and strands nothing.
let refused = 0;
live.element.showModal = () => { throw new Error("native modal unavailable"); };
live.show({ ...waiting, ...silent, onCancel: () => { refused += 1; } });
dialog.dispatch("cancel");
frame(); frame(); frame();
assert.deepEqual([refused, page()], [1, FREE]);
delete live.element.showModal;

dialog.animations = [];
confirmation.show({
  destructiveOperationCount: 1,
  returnFocus: trigger,
  onCancel: () => { throw new Error("test callback failure"); },
  onConfirm: () => { confirmed += 1; },
});
assert.throws(() => cancel.dispatch("click"), /test callback failure/);
frame();
frame();
assert.equal(dialog.open, true, "zero-motion exit still keeps the modal through a frame");
frame();
assert.equal(dialog.open, false, "callback failure cannot strand the inert page");
assert.equal(app.inert, false);

const retired = {
  destructiveOperationCount: 1, returnFocus: trigger,
  onCancel: () => assert.fail("host settlement cannot cancel"),
  onConfirm: () => assert.fail("host settlement cannot submit"),
};
const dismiss = confirmation.show(retired);
dismiss();
confirm.dispatch("click");
frame(); frame(); frame();
assert.equal(dialog.open, false);
assert.equal(app.inert, false);
assert.equal(document.activeElement, trigger);
const dismissNext = confirmation.show(retired);
dismiss();
frame(); frame(); frame();
assert.equal(dialog.open, true, "late settlement belongs to its own dialog");
dismissNext();
frame(); frame(); frame();

dialog.showModal = () => { throw new Error("native modal unavailable"); };
assert.throws(() => confirmation.show({
  destructiveOperationCount: 1,
  returnFocus: trigger,
  onCancel: () => { canceled += 1; },
  onConfirm: () => { confirmed += 1; },
}), /native modal unavailable/);
assert.equal(app.inert, false, "failed native admission restores the page immediately");
assert.equal(popup.inert, false);
assert.equal(document.documentElement.style.getPropertyValue("overflow"), "clip");
assert.equal(document.documentElement.style.getPropertyPriority("overflow"), "important");

function walk(root) {
  return [root, ...root.children.flatMap(walk)];
}

function findByDataset(root, name) {
  const found = walk(root).find((item) => Object.hasOwn(item.dataset, name));
  assert.ok(found, `missing ${name}`);
  return found;
}

process.stdout.write("ok");
