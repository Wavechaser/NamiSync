// Shared basic DOM semantics. Probes with measured focus, capture, scrolling
// or clock behavior retain their specialized doubles.
import assert from "node:assert/strict";
import { assetModules } from "./asset_modules.mjs";

class Style {
  constructor() { this.values = new Map(); }
  setProperty(name, value) { this.values.set(name, String(value)); }
  getPropertyValue(name) { return this.values.get(name) ?? ""; }
  removeProperty(name) { this.values.delete(name); }
  set blockSize(value) { this.setProperty("block-size", value); }
  get blockSize() { return this.getPropertyValue("block-size"); }
}

function classSet(owner) { return new Set(owner.className.split(/\s+/).filter(Boolean)); }

class ClassList {
  constructor(owner) { this.owner = owner; }
  add(...values) { const set = classSet(this.owner); for (const value of values) set.add(value); this.owner.className = [...set].join(" "); }
  remove(...values) { const set = classSet(this.owner); for (const value of values) set.delete(value); this.owner.className = [...set].join(" "); }
  toggle(value, force = !this.contains(value)) { if (force) this.add(value); else this.remove(value); return force; }
  contains(value) { return classSet(this.owner).has(value); }
}

// Supports the selectors product code uses: ".class", "[data-name]",
// "[data-name=value]", a bare tag name, and ".class[data-name]" compounds.
function matches(element, selector) {
  if (selector === "[role=option]") return element.getAttribute("role") === "option";
  if (/^[a-z]+$/.test(selector)) return element.tagName === selector.toUpperCase();
  const compound = /^(\.[\w-]+)(\[.+\])$/.exec(selector);
  if (compound !== null) return matches(element, compound[1]) && matches(element, compound[2]);
  if (selector.startsWith(".")) return element.classList.contains(selector.slice(1));
  const data = /^\[data-([a-z-]+)(?:="?([^"\]]*)"?)?\]$/.exec(selector);
  if (data === null) throw new Error(`fake DOM selector unsupported: ${selector}`);
  const key = data[1].replace(/-([a-z])/g, (_, letter) => letter.toUpperCase());
  return Object.hasOwn(element.dataset, key) && (data[2] === undefined || element.dataset[key] === data[2]);
}

export class FakeElement {
  constructor(tagName, ownerDocument) {
    this.tagName = tagName.toUpperCase();
    this.ownerDocument = ownerDocument;
    this.children = [];
    this.parentElement = null;
    this.className = "";
    this.classList = new ClassList(this);
    this.dataset = {};
    this.style = new Style();
    this.attributes = new Map();
    this.listeners = new Map();
    this.captureListeners = new Map();
    this._text = "";
    this.id = "";
    this.value = "";
    this.hidden = false;
    this.disabled = false;
    this.checked = false;
    this.indeterminate = false;
    this.scrollTop = 0;
    this.clientHeight = 0;
  }
  [Symbol.for("nodejs.util.inspect.custom")]() { return `FakeElement<${this.tagName} ${this.className.slice(0, 48)}>`; }
  get parentNode() { return this.parentElement; }
  get textContent() { return this._text + this.children.map((child) => child.textContent).join(""); }
  set textContent(value) {
    for (const child of this.children) child.parentElement = null;
    this.children = [];
    this._text = String(value);
  }
  append(...values) {
    for (const value of values) {
      if (value.tagName === "#FRAGMENT") { this.append(...value.children); continue; }
      value.remove();
      value.parentElement = this;
      this.children.push(value);
    }
  }
  insertBefore(value, reference) {
    value.remove();
    const index = reference === null || reference === undefined ? this.children.length : this.children.indexOf(reference);
    if (index < 0) throw new Error("insertBefore reference is not a child");
    this.children.splice(index, 0, value);
    value.parentElement = this;
  }
  replaceChildren(...values) {
    for (const child of this.children) child.parentElement = null;
    this.children = [];
    this._text = "";
    this.append(...values);
  }
  replaceWith(value) {
    const parent = this.parentElement;
    if (parent === null) return;
    value.remove();
    parent.children[parent.children.indexOf(this)] = value;
    value.parentElement = parent;
    this.parentElement = null;
  }
  remove() {
    if (this.parentElement === null) return;
    this.parentElement.children = this.parentElement.children.filter((child) => child !== this);
    this.parentElement = null;
  }
  contains(value) { return value === this || this.children.some((child) => child.contains(value)); }
  // The fake has no layout, so only a hidden element or ancestor hides it.
  checkVisibility() {
    for (let value = this; value !== null; value = value.parentElement) if (value.hidden) return false;
    return true;
  }
  closest(selector) {
    for (let node = this; node !== null; node = node.parentElement) if (matches(node, selector)) return node;
    return null;
  }
  querySelectorAll(selector) {
    return this.children.flatMap((child) => [...(matches(child, selector) ? [child] : []), ...child.querySelectorAll(selector)]);
  }
  querySelector(selector) { return this.querySelectorAll(selector)[0] ?? null; }
  setAttribute(name, value) { this.attributes.set(name, String(value)); }
  getAttribute(name) {
    const reflected = { "aria-expanded": "ariaExpanded", "aria-disabled": "ariaDisabled", "aria-checked": "ariaChecked" }[name];
    return (reflected === undefined ? undefined : this[reflected]) ?? this.attributes.get(name) ?? null;
  }
  toggleAttribute(name, force) {
    if (force) this.attributes.set(name, ""); else this.attributes.delete(name);
  }
  dispatch(name, event = {}) {
    for (const listener of this.listeners.get(name) ?? []) listener({ preventDefault() {}, target: this, ...event });
  }
  hasAttribute(name) { return this.attributes.has(name); }
  removeAttribute(name) { this.attributes.delete(name); }
  addEventListener(name, callback, options) {
    const listeners = options === true || options?.capture ? this.captureListeners : this.listeners;
    listeners.set(name, [...(listeners.get(name) ?? []), callback]);
  }
  removeEventListener(name, callback, options) {
    const listeners = options === true || options?.capture ? this.captureListeners : this.listeners;
    listeners.set(name, (listeners.get(name) ?? []).filter((item) => item !== callback));
  }
  focus() { this.ownerDocument.activeElement = this; }
  blur() { if (this.ownerDocument.activeElement === this) this.ownerDocument.activeElement = null; }
  getBoundingClientRect() { return { left: 0, top: 0, right: 100, bottom: 24, width: 100, height: 24 }; }
}

export class FakeDocument {
  constructor() {
    this.activeElement = null;
    this.hidden = false;
    this.listeners = new Map();
    this.frames = [];
    const frames = this.frames;
    const viewListeners = new Map();
    this.defaultView = {
      innerWidth: 1280, innerHeight: 800,
      addEventListener(name, callback) { viewListeners.set(name, [...(viewListeners.get(name) ?? []), callback]); },
      removeEventListener(name, callback) { viewListeners.set(name, (viewListeners.get(name) ?? []).filter((item) => item !== callback)); },
      requestAnimationFrame(callback) { frames.push(callback); return frames.length; },
      ResizeObserver: class { observe() {} unobserve() {} disconnect() {} },
    };
    this.documentElement = new FakeElement("html", this);
    this.body = new FakeElement("body", this);
    this.documentElement.append(this.body);
  }
  createElement(tagName) { return new FakeElement(tagName, this); }
  createElementNS(namespace, tagName) { return new FakeElement(tagName, this); }
  createDocumentFragment() { return new FakeElement("#fragment", this); }
  addEventListener(name, callback) { this.listeners.set(name, [...(this.listeners.get(name) ?? []), callback]); }
  removeEventListener(name, callback) { this.listeners.set(name, (this.listeners.get(name) ?? []).filter((item) => item !== callback)); }
}

// Installs one fake document as the page globals. Timers are inert so render
// paths cannot fire scheduled work or keep the probe process alive.
export function installFakeDom() {
  const document = new FakeDocument();
  Object.assign(globalThis, {
    document, window: document.defaultView,
    Element: FakeElement, HTMLElement: FakeElement, HTMLInputElement: FakeElement,
    getComputedStyle: () => ({ fontSize: "16px" }),
    setTimeout: () => 0, clearTimeout: () => {},
  });
  process.env.TZ = "UTC";
  return document;
}

const graphKey = Symbol("asset graph");

export async function importAsset(assetRoot, name, cache = new Map()) {
  if (!cache.has(graphKey)) cache.set(graphKey, assetModules(assetRoot));
  return (await cache.get(graphKey)).load(name);
}

// The review probes give focus, removal and event delivery different semantics.
export class ReviewElement {
  insertBefore(value, reference) {
    value.remove();
    const index = reference === null ? this.children.length : this.children.indexOf(reference);
    assert.ok(index >= 0);
    this.children.splice(index, 0, value);
    value.parentElement = this;
  }
  closest(selector) {
    for (let value = this; value !== null; value = value.parentElement) {
      if (value.classList.contains(selector.slice(1))) return value;
    }
    return null;
  }
  contains(value) { return value === this || this.children.some((child) => child.contains(value)); }
  checkVisibility() {
    for (let value = this; value !== null; value = value.parentElement) if (value.hidden) return false;
    return true;
  }
}

