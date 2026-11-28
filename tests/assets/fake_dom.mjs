// Minimal fake DOM and asset loader for new Node probes. Older probes keep
// their own fakes (M2-A6a non-goal); add only what a new probe exercises.
import { readFile } from "node:fs/promises";
import { join } from "node:path";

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

// Supports the selectors product code uses: ".class", "[data-name]" and "[data-name=value]".
function matches(element, selector) {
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
  closest(selector) {
    for (let node = this; node !== null; node = node.parentElement) if (matches(node, selector)) return node;
    return null;
  }
  querySelectorAll(selector) {
    return this.children.flatMap((child) => [...(matches(child, selector) ? [child] : []), ...child.querySelectorAll(selector)]);
  }
  querySelector(selector) { return this.querySelectorAll(selector)[0] ?? null; }
  setAttribute(name, value) { this.attributes.set(name, String(value)); }
  getAttribute(name) { return this.attributes.get(name) ?? null; }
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

class FakeDocument {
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

const moduleUrl = (source) => `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;

// Data URLs cannot resolve relative imports, so each packaged asset's
// "./name.js" imports are rewritten to the dependency's own data URL. One
// cache per probe keeps a single instance of every shared module.
function assetUrl(assetRoot, name, cache) {
  if (!cache.has(name)) {
    cache.set(name, (async () => {
      let source = await readFile(join(assetRoot, name), "utf8");
      for (const dependency of new Set([...source.matchAll(/from\s+"\.\/([a-z_]+\.js)"/g)].map((match) => match[1]))) {
        source = source.replaceAll(`"./${dependency}"`, `"${await assetUrl(assetRoot, dependency, cache)}"`);
      }
      return moduleUrl(source);
    })());
  }
  return cache.get(name);
}

export async function importAsset(assetRoot, name, cache = new Map()) {
  return import(await assetUrl(assetRoot, name, cache));
}

