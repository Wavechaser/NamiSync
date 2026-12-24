import { renderFilesystemText, renderText, updateText } from "./render.js";

const DISMISS_EVENTS = Object.freeze([
  "pointerdown", "pointerup", "click", "dblclick", "contextmenu", "wheel",
]);

// One confirmation shows at a time. One asked for while another is open, or still
// closing, waits until that has closed: it never appears under a pointer aimed at
// the other. So the page behind is saved once, by the dialog that opens, and
// restored as it closes. background: that save, or null while none shows.
let background = null;
const waiting = [];

function holdBackground(roots) {
  const { style } = document.documentElement;
  background = { roots: roots.map((root) => [root, root.inert]),
    overflow: [style.getPropertyValue("overflow"), style.getPropertyPriority("overflow")] };
  style.setProperty("overflow", "hidden", "important");
  for (const root of roots) root.inert = true;
}

function releaseBackground() {
  const { roots, overflow: [value, priority] } = background;
  background = null;
  for (const [root, inert] of roots) root.inert = inert;
  if (value === "") document.documentElement.style.removeProperty("overflow");
  else document.documentElement.style.setProperty("overflow", value, priority);
}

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
// dialog ends. presentation.live is for a dialog whose text changes while it is
// open: update() then restates its count, notes, dismiss label and whether it can
// be confirmed yet (ready), and the count is announced.
// presentation.content is an element of the caller's, such as choices, shown before the
// count; the caller keeps it up to date.
// onTurn is asked as one that waited is about to open: false, and it never does.
// show() returns what ends the dialog, or its wait to open, with neither answer.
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
  const live = presentation.live === true;
  const least = presentation.least ?? 1;
  const content = presentation.content ?? null;
  if (typeof id !== "string" || id === "" || typeof headingText !== "string"
      || typeof consequenceText !== "string" || typeof confirmText !== "string"
      || typeof countText !== "function" || !(content === null || content instanceof HTMLElement)) {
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
  if (live) count.setAttribute("role", "status");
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
  dialog.append(heading, subjectLine, consequence, ...content === null ? [] : [content], count, noteLines, actions);

  let current = null;

  function finishClose(state) {
    if (current !== state) return;
    dialog.close();
    delete dialog.dataset.closing;
    current = null;
    releaseBackground();
    const returnFocus = typeof state.returnFocus === "function" ? state.returnFocus() : state.returnFocus;
    if (
      returnFocus instanceof HTMLElement
      && returnFocus.isConnected
      && !returnFocus.disabled
    ) {
      returnFocus.focus();
    }
    while (background === null && waiting.length > 0) waiting.shift()();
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
    if (state === null || state.open !== null || state.settled || (kind === "confirm" && !state.ready)) return;
    state.settled = true;
    try {
      if (kind === "confirm") state.onConfirm();
      else state.onCancel();
    } finally {
      closeAfterExit(state);
    }
  }

  cancel.addEventListener("click", () => settle("cancel"));
  // A pointer confirms only with a press that began while the button was ready, and
  // not with the second click of a double-click, whose first answered another dialog.
  // A disabled button holds no focus, so no key press can begin on it.
  confirm.addEventListener("pointerdown", () => { if (current !== null) current.pressed = current.ready; });
  confirm.addEventListener("click", (event) => {
    if (event?.detail > 1 || (event?.detail === 1 && !current?.pressed)) return;
    settle("confirm");
  });
  dialog.addEventListener("cancel", (event) => {
    event.preventDefault();
    settle("cancel");
  });
  // A key still held from the press that opened the dialog answers nothing.
  dialog.addEventListener("keydown", (event) => {
    if (event.repeat && ["Enter", " "].includes(event.key)) event.preventDefault();
  });
  for (const name of DISMISS_EVENTS) {
    dialog.addEventListener(name, (event) => {
      if (event.target !== dialog) return;
      event.preventDefault();
      event.stopPropagation();
    });
  }

  function validText({ destructiveOperationCount, countDetail = null, notes = [], ready = true, dismiss = "Cancel" }) {
    return Number.isSafeInteger(destructiveOperationCount) && destructiveOperationCount >= least
      && (countDetail === null || typeof countDetail === "string")
      && Array.isArray(notes) && notes.every((note) => typeof note === "string")
      && typeof ready === "boolean" && typeof dismiss === "string";
  }

  // An unchanged text is not written again, so it is not announced again.
  function paint(state, { destructiveOperationCount, countDetail = null, notes = [], ready = true, dismiss = "Cancel" }) {
    updateText(count, countText(destructiveOperationCount, countDetail));
    updateText(cancel, dismiss);
    if (state.notes === null || state.notes.join("\n") !== notes.join("\n")) {
      state.notes = [...notes];
      noteLines.replaceChildren(...notes.map((note) => {
        const line = document.createElement("p");
        renderText(line, note);
        return line;
      }));
      noteLines.hidden = notes.length === 0;
      describedBy(...(state.subject === null ? [] : ["subject"]), "consequence", "count",
        ...(notes.length === 0 ? [] : ["notes"]));
    }
    state.ready = ready;
    if (!ready) state.pressed = false;
    // A disabled button drops the focus it holds.
    if (!ready && document.activeElement === confirm) cancel.focus();
    confirm.disabled = !ready;
  }

  // Restates the open dialog, or what one still waiting will open with; one that is
  // ending keeps what it said.
  function update(request) {
    if (!live || !validText(request)) throw new TypeError("execution confirmation update is invalid");
    if (current === null || current.settled) return;
    current.text = request;
    if (current.open === null) paint(current, request);
  }

  function open(state) {
    state.open = null;
    holdBackground(backgroundRoots);
    renderFilesystemText(subjectLine, state.subject ?? "");
    subjectLine.hidden = state.subject === null;
    paint(state, state.text);
    cancel.disabled = false;
    delete dialog.dataset.closing;
    try {
      dialog.showModal();
    } catch (error) {
      current = null;
      releaseBackground();
      throw error;
    }
    cancel.focus();
  }

  function show({ subject = null, returnFocus, onCancel, onConfirm, onTurn = () => true, ...text }) {
    if (
      current !== null
      || !validText(text)
      || !(subject === null || typeof subject === "string")
      || !(returnFocus instanceof HTMLElement || typeof returnFocus === "function")
      || typeof onCancel !== "function"
      || typeof onConfirm !== "function"
    ) {
      throw new TypeError("execution confirmation request is invalid");
    }
    // open: what shows it once the dialog in front has closed; null once shown.
    const state = { onCancel, onConfirm, returnFocus, subject, text, notes: null,
      ready: false, pressed: false, settled: false, open: null };
    current = state;
    if (background === null) open(state);
    else {
      state.open = () => {
        if (!onTurn()) {
          current = null;
          return;
        }
        try { open(state); } catch (_error) { onCancel(); }
      };
      waiting.push(state.open);
    }
    return () => {
      if (current !== state || state.settled) return;
      state.settled = true;
      if (state.open === null) {
        closeAfterExit(state);
        return;
      }
      waiting.splice(waiting.indexOf(state.open), 1);
      current = null;
    };
  }

  return Object.freeze({ element: dialog, show, update });
}
