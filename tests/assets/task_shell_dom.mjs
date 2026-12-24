// The task-shell and bulk witnesses use these same deliberately small DOM semantics.
import assert from "node:assert/strict";
class ClassList {
  constructor() { this.values = new Set(); }
  add(...values) { for (const value of values) this.values.add(value); }
  toggle(value, force = !this.values.has(value)) {
    if (force) this.values.add(value);
    else this.values.delete(value);
    return force;
  }
}

// Inline custom properties, as the progress painter sets them.
class Style {
  constructor() { this.values = new Map(); }
  setProperty(name, value) { this.values.set(name, String(value)); }
  getPropertyValue(name) { return this.values.get(name) ?? ""; }
}

export class ElementFake {
  [Symbol.for("nodejs.util.inspect.custom")]() {
    return `ElementFake<${this.tagName.slice(0, 24)}>`;
  }
  constructor(tagName, textContent = "") {
    this.tagName = tagName.toUpperCase();
    this.textContent = textContent;
    this.children = [];
    this.parentNode = null;
    this.classList = new ClassList();
    this.dataset = {};
    this.style = new Style();
    this.listeners = new Map();
    this.disabled = false;
  }

  append(...values) {
    for (const value of values) {
      value.remove?.();
      value.parentNode = this;
      this.children.push(value);
    }
  }

  insertBefore(value, next) {
    value.remove();
    const index = next === null ? this.children.length : this.children.indexOf(next);
    assert.ok(index >= 0, "insertion reference is a child");
    value.parentNode = this;
    this.children.splice(index, 0, value);
  }

  replaceChildren(...values) {
    for (const child of this.children) child.parentNode = null;
    this.children = [];
    this.append(...values);
  }

  remove() {
    if (this.parentNode === null) return;
    this.parentNode.children = this.parentNode.children.filter((item) => item !== this);
    this.parentNode = null;
  }

  addEventListener(name, callback) {
    const callbacks = this.listeners.get(name) ?? [];
    callbacks.push(callback);
    this.listeners.set(name, callbacks);
  }

  click() {
    if (this.disabled) return;
    for (const callback of this.listeners.get("click") ?? []) callback();
  }

  // name: with a key, and the element the focus goes to on focusout.
  dispatch(name, event = {}) {
    for (const callback of this.listeners.get(name) ?? []) callback({ target: this, preventDefault() {}, ...event });
  }

  removeEventListener(name, callback) {
    this.listeners.set(name, (this.listeners.get(name) ?? []).filter((item) => item !== callback));
  }

  focus() { document.activeElement = this; }
  contains(value) { return walk(this).includes(value); }
  closest() { return null; }
  getBoundingClientRect() { return { left: 0, top: 0, right: 100, bottom: 32, width: 100, height: 32 }; }

  setAttribute(name, value) { this[name] = value; }
  removeAttribute(name) { if (name === "aria-valuenow") this.ariaValueNow = null; else delete this[name]; }
}

export function installTaskShell() {
  globalThis.HTMLElement = ElementFake;
  globalThis.HTMLSelectElement = ElementFake;
  const app = new ElementFake("main");
  const status = new ElementFake("p", "Starting...");
  // index.html marks the status line while the page starts.
  status.dataset = { state: "starting" };

  const settings = new ElementFake("div");
  const themeOptions = new ElementFake("div");
  // index.html's title strip slot for the task function selector.
  const titleSelector = new ElementFake("div");
  titleSelector.hidden = true;
  const body = new ElementFake("body");
  const slots = new Map([
    ["#app", app], ["#host-status", status], ["#settings-view", settings],
    ["#title-selector", titleSelector], ["#theme-options", themeOptions],
    ["#theme-mode", new ElementFake("div")], ["#theme-refresh", new ElementFake("button")],
    ["#theme-outcome-status", new ElementFake("div")],
  ]);
  const events = new ElementFake("events"), view = new ElementFake("view");
  view.innerHeight = 800;
  globalThis.document = {
    addEventListener: (...value) => events.addEventListener(...value),
    removeEventListener: (...value) => events.removeEventListener(...value),
    dispatch: (...value) => events.dispatch(...value),
    defaultView: view,
    documentElement: new ElementFake("html"), body,
    createElement(tagName) { return new ElementFake(tagName); },
    querySelector(selector) { return slots.get(selector) ?? null; },
  };
  globalThis.window = { chrome: { webview: {} }, listeners: new Map(),
    addEventListener: ElementFake.prototype.addEventListener };
  return { app, status, settings, titleSelector };
}

export function walk(root) {
  return [root, ...root.children.flatMap(walk)];
}
