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

  setAttribute(name, value) { this[name] = value; }
  removeAttribute(name) { if (name === "aria-valuenow") this.ariaValueNow = null; else delete this[name]; }
}
