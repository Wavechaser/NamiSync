export function renderText(element, text) {
  if (!(element instanceof Element)) {
    throw new TypeError("renderText target must be an Element");
  }
  if (typeof text !== "string") {
    throw new TypeError("renderText value must be a string");
  }
  element.textContent = text;
}

// Render memoization: writes an element's text only when it differs from what
// this helper last wrote there, so unchanged text is not rewritten or
// re-announced. filesystem renders it as filesystem text. Returns whether it
// wrote.
const renderedText = new WeakMap();
export function updateText(element, text, filesystem = false) {
  const previous = renderedText.get(element);
  if (previous?.text === text && previous.filesystem === filesystem) return false;
  renderedText.set(element, { text, filesystem });
  if (filesystem) renderFilesystemText(element, text);
  else renderText(element, text);
  return true;
}

// A status line from its parts: the non-empty texts, each once, in order.
export function joinDistinctText(parts) {
  return [...new Set(parts.filter(Boolean))].join(" ");
}

export function element(tag, className = "") {
  const value = document.createElement(tag);
  value.className = className;
  return value;
}

export function formatLocalDateTime(value) {
  if (typeof value !== "string" && typeof value !== "number") return null;
  const date = new Date(value);
  if (!Number.isFinite(date.getTime())) return null;
  const pad = (part) => String(part).padStart(2, "0");
  return `${String(date.getFullYear()).padStart(4, "0")}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

export function formatFilesystemPath(root, relativePath) {
  if (relativePath === null || root === null || root === undefined || root === "") return relativePath;
  if (relativePath === "") return root;
  return `${root}${/[\\/]$/.test(root) ? "" : "\\"}${relativePath}`;
}

const BYTE_UNITS = Object.freeze(["B", "KiB", "MiB", "GiB", "TiB", "PiB", "EiB"]);

function byteCountInteger(value) {
  if (typeof value === "bigint") {
    if (value < 0n) throw new RangeError("byte count must be non-negative");
    return value;
  }
  if (typeof value === "number") {
    if (!Number.isSafeInteger(value) || value < 0) {
      throw new RangeError("byte count must be a non-negative safe integer");
    }
    return BigInt(value);
  }
  if (typeof value !== "string" || !/^\d+$/.test(value)) {
    throw new TypeError("byte count must be a decimal integer");
  }
  return BigInt(value);
}

export function formatByteCount(value) {
  const bytes = byteCountInteger(value);
  let unitIndex = 0;
  let unit = 1n;
  while (unitIndex < BYTE_UNITS.length - 1 && bytes >= unit * 1024n) {
    unit *= 1024n;
    unitIndex += 1;
  }
  if (unitIndex === 0) return `${bytes} B`;

  while (true) {
    const scale = 100n;
    const rounded = (bytes * scale + unit / 2n) / unit;
    const integer = rounded / scale;

    if (rounded >= 1024n * scale && unitIndex < BYTE_UNITS.length - 1) {
      unit *= 1024n;
      unitIndex += 1;
      continue;
    }

    const fraction = `.${(rounded % scale).toString().padStart(2, "0")}`;
    return `${integer}${fraction} ${BYTE_UNITS[unitIndex]}`;
  }
}

const FILESYSTEM_LAYOUT_CONTROL =
  /[\u0000-\u001f\u007f-\u009f\u00ad\u061c\u200b\u200e-\u200f\u2028-\u202e\u2060-\u206f\ufeff\u27e6-\u27e7]/gu;

// Filesystem text as shown: layout and control characters become visible codes.
export function visibleFilesystemText(text) {
  if (typeof text !== "string") {
    throw new TypeError("renderFilesystemText value must be a string");
  }
  return text.replace(FILESYSTEM_LAYOUT_CONTROL, (character) =>
    `⟦U+${character.codePointAt(0).toString(16).toUpperCase().padStart(4, "0")}⟧`
  );
}

export function renderFilesystemText(element, text) {
  renderText(element, visibleFilesystemText(text));
}
