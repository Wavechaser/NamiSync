// M2-B4: the title strip's selector (view_selector.js) and its keyboard model.
// One Tab stop on the current option; arrows visit every option, wrapping, and
// activate an available one; an unavailable option is aria-disabled, never
// activates, and shows its reason in a tooltip on focus and on hover that
// describes it; Escape hides the tooltip; the reason is not a title.
import assert from "node:assert/strict";
import { FakeElement, importAsset, installFakeDom } from "./fake_dom.mjs";

const document = installFakeDom();
// As in a browser, moving focus fires blur on the element left and focus on
// the element entered.
const moveFocus = FakeElement.prototype.focus;
FakeElement.prototype.focus = function focus() {
  const previous = this.ownerDocument.activeElement;
  if (previous === this) return;
  previous?.dispatch("blur");
  moveFocus.call(this);
  this.dispatch("focus");
};
const { createViewSelector } = await importAsset(process.argv[2], "view_selector.js");
const chosen = [];
const selector = createViewSelector("Task function", (id) => chosen.push(id));
document.body.append(selector.element);
const option = (id, label, available, current, reason = null) => ({ id, label, available, current, reason });
const REASON = "This plan has not run yet";
selector.render([
  option("plan", "Sync", true, true),
  option("verify", "Integrity", false, false, REASON),
  option("browse", "Browse", true, false),
]);

const walk = (node) => [node, ...node.children.flatMap(walk)];
const group = walk(selector.element).find((node) => node.getAttribute("role") === "radiogroup");
const [sync, integrity, browse] = group.children;
const tipOf = (button) => walk(selector.element).find((node) => node.id === button.getAttribute("aria-describedby"));
const visibleTips = () => walk(selector.element).filter((node) => node.getAttribute("role") === "tooltip" && !node.hidden);
const focusOn = (button) => button.focus();
// A key pressed in the page: listeners on the document see it, as they would
// when it bubbles from an option.
const pageListeners = () => document.listeners.get("keydown") ?? [];
const pageKey = (name, target = document.activeElement) => {
  for (const listener of pageListeners()) listener({ preventDefault() {}, key: name, target });
};
const key = (target, name, modifiers = {}) => {
  group.dispatch("keydown", { key: name, target, ...modifiers });
  for (const listener of pageListeners()) listener({ preventDefault() {}, key: name, target, ...modifiers });
};

// Options in order, the current one checked; an unavailable one is
// aria-disabled, not natively disabled, and carries no title.
assert.equal(group.ariaLabel, "Task function", "the radiogroup is named");
assert.deepEqual(group.children.map((button) => [button.getAttribute("role"), button.textContent, button.ariaChecked]),
  [["radio", "Sync", "true"], ["radio", "Integrity", "false"], ["radio", "Browse", "false"]],
  "options in order, the current one checked");
assert.deepEqual(group.children.map((button) => [button.disabled, button.getAttribute("aria-disabled")]),
  [[false, null], [false, "true"], [false, null]], "an unavailable option is aria-disabled and stays focusable");
assert.deepEqual(group.children.map((button) => button.title ?? ""), ["", "", ""], "the reason is no title");
assert.deepEqual(group.children.map((button) => button.tabIndex), [0, -1, -1], "one Tab stop, on the current option");
assert.ok(group.children.every((button) => tipOf(button) !== undefined), "each option names its description");
assert.deepEqual([tipOf(integrity).getAttribute("role"), tipOf(integrity).textContent], ["tooltip", REASON],
  "the unavailable option is described by its reason");
assert.equal(tipOf(sync).textContent, "", "an available option has no reason");
assert.deepEqual(visibleTips(), [], "no tooltip shows at rest");

// An arrow reaches the unavailable option: focus moves, nothing activates,
// and its reason shows; the Tab stop stays on the current option.
focusOn(sync);
key(sync, "ArrowRight");
assert.equal(document.activeElement, integrity, "ArrowRight reaches the unavailable option");
assert.deepEqual(chosen, [], "arriving on an unavailable option does not activate it");
assert.deepEqual(visibleTips(), [tipOf(integrity)], "focus shows the unavailable option's reason");
assert.equal(tipOf(integrity).textContent, REASON);
assert.deepEqual(group.children.map((button) => button.tabIndex), [0, -1, -1], "the Tab stop stays on the current option");

// Click (and so Enter and Space, which click a button) never activates it.
integrity.dispatch("click");
key(integrity, "Enter");
key(integrity, " ");
assert.deepEqual(chosen, [], "an unavailable option does not activate on click, Enter or Space");

// Escape hides the tooltip; focus stays.
key(integrity, "Escape");
assert.deepEqual(visibleTips(), [], "Escape hides the tooltip");
assert.equal(document.activeElement, integrity, "Escape keeps focus on the option");

// Arrows visit every option, wrapping, and activate an available one as a click does.
key(integrity, "ArrowRight");
assert.equal(document.activeElement, browse);
assert.deepEqual(chosen, ["browse"], "an arrow onto an available option activates it");
assert.deepEqual(visibleTips(), [], "leaving the unavailable option hides its reason");
key(browse, "ArrowDown");
assert.equal(document.activeElement, sync, "arrows wrap forward");
key(sync, "ArrowLeft");
assert.equal(document.activeElement, browse, "arrows wrap backward");
key(browse, "ArrowUp");
assert.equal(document.activeElement, integrity, "ArrowUp reaches the unavailable option");
assert.deepEqual(chosen, ["browse", "plan", "browse"], "only available options activated");
assert.deepEqual(visibleTips(), [tipOf(integrity)], "arriving again shows the reason again");
key(integrity, "ArrowRight", { ctrlKey: true });
key(integrity, "Home");
assert.equal(document.activeElement, integrity, "modified arrows and other keys do nothing");

// Focus leaving the selector hides the reason.
const outside = document.createElement("button");
document.body.append(outside);
outside.focus();
assert.deepEqual(visibleTips(), [], "focus leaving the selector hides the reason");
focusOn(integrity);
assert.deepEqual(visibleTips(), [tipOf(integrity)]);

// Hover shows the reason too; leaving or Escape hides it.
focusOn(sync);
assert.deepEqual(visibleTips(), [], "focus elsewhere hides the reason");
integrity.dispatch("mouseenter");
assert.deepEqual(visibleTips(), [tipOf(integrity)], "hover shows the unavailable option's reason");
integrity.dispatch("mouseleave");
assert.deepEqual(visibleTips(), [], "leaving hides it");
browse.dispatch("mouseenter");
assert.deepEqual(visibleTips(), [], "an available option shows no tooltip");
browse.dispatch("mouseleave");
integrity.dispatch("mouseenter");
key(sync, "Escape");
assert.deepEqual(visibleTips(), [], "Escape hides a hovered reason");
integrity.dispatch("mouseleave");
assert.equal(pageListeners().length, 0, "no page Escape listener while no reason shows");

// The pointer resting on an available option does not hide the focused reason.
sync.dispatch("mouseenter");
focusOn(sync);
key(sync, "ArrowRight");
assert.equal(document.activeElement, integrity);
assert.deepEqual(visibleTips(), [tipOf(integrity)],
  "the focused reason shows while the pointer rests on an available option");
key(integrity, "Escape");
assert.deepEqual(visibleTips(), [], "Escape hides it with the pointer on another option");
sync.dispatch("mouseleave");

// A reason shown by hover alone hides on Escape with focus outside the selector.
outside.focus();
integrity.dispatch("mouseenter");
assert.deepEqual(visibleTips(), [tipOf(integrity)]);
pageKey("Escape");
assert.deepEqual(visibleTips(), [], "Escape hides a hover-only reason with focus outside the selector");
integrity.dispatch("mouseleave");

// A click on an available option activates it, the current one included.
sync.dispatch("click");
assert.deepEqual(chosen.at(-1), "plan", "a click activates an available option");

// A later model that makes the option available drops its reason and tooltip.
focusOn(integrity);
assert.deepEqual(visibleTips(), [tipOf(integrity)]);
selector.render([
  option("plan", "Sync", true, false),
  option("verify", "Integrity", true, true),
  option("browse", "Browse", true, false),
]);
assert.deepEqual([integrity.getAttribute("aria-disabled"), tipOf(integrity).textContent], [null, ""],
  "an option made available drops its disabled state and reason");
assert.deepEqual(visibleTips(), [], "an available option shows no tooltip");
assert.deepEqual(group.children.map((button) => button.tabIndex), [-1, 0, -1], "the Tab stop follows the current option");
assert.deepEqual(group.children, [sync, integrity, browse], "the same options are kept across renders");
process.stdout.write("ok");
