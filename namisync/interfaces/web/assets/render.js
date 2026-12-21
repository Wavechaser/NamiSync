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

export const volumeLabel = (location) => location.volume_label ? `${location.volume_label} ` : "";
export const volumeText = (location) => volumeLabel(location) + location.volume_serial;

export function formatFilesystemPath(root, relativePath) {
  if (relativePath === null || root === null || root === undefined || root === "") return relativePath;
  if (relativePath === "") return root;
  return `${root}${/[\\/]$/.test(root) ? "" : "\\"}${relativePath}`;
}

const FILESYSTEM_LAYOUT_CONTROL =
  /[\u0000-\u001f\u007f-\u009f\u00ad\u061c\u200b\u200e-\u200f\u2028-\u202e\u2060-\u206f\ufeff\u27e6-\u27e7]/gu;

// Whether filesystem text holds a character that does not show as itself.
export function hidesCharacters(text) {
  return text.search(FILESYSTEM_LAYOUT_CONTROL) !== -1;
}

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

// The persistent progress bars' one painter (the task rail and the status
// card on Plan and Integrity). bar: { value, indeterminate, lifecycle }; key
// names whose progress the bar shows, so a different subject never animates
// from the last one's value. A rising value glides linearly over the time
// since the last change (clamped), so steady updates read as steady motion one
// update behind the reported value; a falling value or a new subject jumps.
// Reduced motion keeps the instant transition components.css gives it.
const PROGRESS_STEP_MIN_MS = 50;
const PROGRESS_STEP_MAX_MS = 400;
const paintedProgress = new WeakMap();
export function paintProgress(progress, bar, key = null) {
  progress.classList.toggle("nami-progress--indeterminate", bar.indeterminate === true);
  if (bar.lifecycle == null) delete progress.dataset.lifecycle;
  else progress.dataset.lifecycle = bar.lifecycle;
  const previous = paintedProgress.get(progress);
  if (previous?.value === bar.value && previous.key === key) return;
  const now = performance.now();
  const step = previous !== undefined && previous.key === key && bar.value > previous.value
    ? Math.min(PROGRESS_STEP_MAX_MS, Math.max(PROGRESS_STEP_MIN_MS, now - previous.at)) : 0;
  paintedProgress.set(progress, { value: bar.value, key, at: now });
  progress.style.setProperty("--nami-progress-step", `${Math.round(step)}ms`);
  progress.style.setProperty("--nami-progress-value", `${bar.value}%`);
}
