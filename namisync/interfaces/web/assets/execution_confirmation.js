import { renderFilesystemText, renderText } from "./render.js";

const DISMISS_EVENTS = Object.freeze([
  "pointerdown", "pointerup", "click", "dblclick", "contextmenu", "wheel",
]);

function button(label, className) {
  const element = document.createElement("button");
  element.type = "button";
  element.className = className;
  renderText(element, label);
  return element;
}

// The counted confirmation of a destructive action. presentation.least is the
// smallest count it asks about (1 unless given: a forget may remove no rows).
// show() may name what the action is on (subject, filesystem text) and add
// notes, one line each, such as a warning; both are read with the count.
// returnFocus is the control focus returns to, or a function naming it as the
// dialog ends.
export function createExecutionConfirmation(backgroundRoots, presentation = {}) {
  if (!Array.isArray(backgroundRoots)
      || backgroundRoots.length === 0
      || !backgroundRoots.every((root) => root instanceof HTMLElement)) {
    throw new TypeError("execution confirmation requires page background roots");
  }

  const id = presentation.id ?? "execution-confirmation";
  const headingText = presentation.heading ?? "Confirm destructive changes";
  const consequenceText = presentation.consequence
    ?? "These selected operations can replace or remove files. Review the count before continuing.";
  const confirmText = presentation.confirm ?? "Confirm and execute";
  const countText = presentation.count ?? ((value) =>
    `${value} selected destructive operation${value === 1 ? "" : "s"}`);
  const least = presentation.least ?? 1;
  if (typeof id !== "string" || id === "" || typeof headingText !== "string"
      || typeof consequenceText !== "string" || typeof confirmText !== "string"
      || typeof countText !== "function") {
    throw new TypeError("execution confirmation presentation is invalid");
  }

  const dialog = document.createElement("dialog");
  dialog.id = id;
  dialog.className = "nami-dialog nami-execution-confirmation";
  dialog.setAttribute("aria-labelledby", `${id}-title`);
  const describedBy = (...parts) => dialog.setAttribute(
    "aria-describedby", parts.map((part) => `${id}-${part}`).join(" "),
  );
  describedBy("consequence", "count");

  const heading = document.createElement("h2");
  heading.id = `${id}-title`;
  renderText(heading, headingText);
  const consequence = document.createElement("p");
  consequence.id = `${id}-consequence`;
  renderText(consequence, consequenceText);
  const subjectLine = document.createElement("p");
  subjectLine.id = `${id}-subject`;
  subjectLine.className = "nami-execution-confirmation__subject";
  subjectLine.hidden = true;
  const count = document.createElement("p");
  count.id = `${id}-count`;
  count.className = "nami-execution-confirmation__count";
  const noteLines = document.createElement("div");
  noteLines.id = `${id}-notes`;
  noteLines.className = "nami-execution-confirmation__notes";
  noteLines.hidden = true;
  const actions = document.createElement("div");
  actions.className = "nami-execution-confirmation__actions";
  const cancel = button("Cancel", "nami-button nami-button--secondary");
  cancel.dataset.cancelExecution = "";
  const confirm = button(confirmText, "nami-button nami-button--primary");
  confirm.dataset.confirmExecution = "";
  actions.append(cancel, confirm);
  dialog.append(heading, subjectLine, consequence, count, noteLines, actions);

  let current = null;
  let inertSnapshot = null;
  let overflowSnapshot = null;

  function restoreBackground() {
    if (inertSnapshot === null) return;
    for (const [root, inert] of inertSnapshot) root.inert = inert;
    inertSnapshot = null;
  }

  function restorePageScroll() {
    if (overflowSnapshot === null) return;
    const [value, priority] = overflowSnapshot;
    if (value === "") document.documentElement.style.removeProperty("overflow");
    else document.documentElement.style.setProperty("overflow", value, priority);
    overflowSnapshot = null;
  }

  function finishClose(state) {
    if (current !== state) return;
    dialog.close();
    delete dialog.dataset.closing;
    current = null;
    restoreBackground();
    restorePageScroll();
    const returnFocus = typeof state.returnFocus === "function" ? state.returnFocus() : state.returnFocus;
    if (
      returnFocus instanceof HTMLElement
      && returnFocus.isConnected
      && !returnFocus.disabled
    ) {
      returnFocus.focus();
    }
  }

  function closeAfterExit(state) {
    cancel.disabled = true;
    confirm.disabled = true;
    requestAnimationFrame(() => requestAnimationFrame(() => {
      if (current !== state) return;
      dialog.dataset.closing = "true";
      const finiteAnimations = dialog.getAnimations().filter((animation) => {
        const endTime = animation.effect?.getComputedTiming().endTime;
        return Number.isFinite(endTime);
      });
      if (finiteAnimations.length === 0) {
        requestAnimationFrame(() => finishClose(state));
        return;
      }
      void Promise.allSettled(finiteAnimations.map((animation) => animation.finished))
        .then(() => finishClose(state));
    }));
  }

  function settle(kind) {
    const state = current;
    if (state === null || state.settled) return;
    state.settled = true;
    try {
      if (kind === "confirm") state.onConfirm();
      else state.onCancel();
    } finally {
      closeAfterExit(state);
    }
  }

  cancel.addEventListener("click", () => settle("cancel"));
  confirm.addEventListener("click", () => settle("confirm"));
  dialog.addEventListener("cancel", (event) => {
    event.preventDefault();
    settle("cancel");
  });
  for (const name of DISMISS_EVENTS) {
    dialog.addEventListener(name, (event) => {
      if (event.target !== dialog) return;
      event.preventDefault();
      event.stopPropagation();
    });
  }
  function show({
    destructiveOperationCount, countDetail = null, subject = null, notes = [], returnFocus, onCancel, onConfirm,
  }) {
    if (
      current !== null
      || !Number.isSafeInteger(destructiveOperationCount)
      || destructiveOperationCount < least
      || !(countDetail === null || typeof countDetail === "string")
      || !(subject === null || typeof subject === "string")
      || !Array.isArray(notes) || !notes.every((note) => typeof note === "string")
      || !(returnFocus instanceof HTMLElement || typeof returnFocus === "function")
      || typeof onCancel !== "function"
      || typeof onConfirm !== "function"
    ) {
      throw new TypeError("execution confirmation request is invalid");
    }
    current = { onCancel, onConfirm, returnFocus, settled: false };
    inertSnapshot = backgroundRoots.map((root) => [root, root.inert]);
    overflowSnapshot = [
      document.documentElement.style.getPropertyValue("overflow"),
      document.documentElement.style.getPropertyPriority("overflow"),
    ];
    document.documentElement.style.setProperty("overflow", "hidden", "important");
    for (const root of backgroundRoots) root.inert = true;
    renderFilesystemText(subjectLine, subject ?? "");
    subjectLine.hidden = subject === null;
    renderText(count, countText(destructiveOperationCount, countDetail));
    noteLines.replaceChildren(...notes.map((note) => {
      const line = document.createElement("p");
      renderText(line, note);
      return line;
    }));
    noteLines.hidden = notes.length === 0;
    describedBy(...(subject === null ? [] : ["subject"]), "consequence", "count",
      ...(notes.length === 0 ? [] : ["notes"]));
    cancel.disabled = false;
    confirm.disabled = false;
    delete dialog.dataset.closing;
    try {
      dialog.showModal();
    } catch (error) {
      current = null;
      restoreBackground();
      restorePageScroll();
      throw error;
    }
    cancel.focus();
    const shown = current;
    return () => {
      if (current !== shown || shown.settled) return;
      shown.settled = true;
      closeAfterExit(shown);
    };
  }

  return Object.freeze({ element: dialog, show });
}
