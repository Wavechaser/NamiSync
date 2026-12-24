import { createExecutionConfirmation } from "./execution_confirmation.js";
import { element, updateText } from "./render.js";
import { wording } from "./causes.js";

// The Close finished tasks dialog: the shared confirmation with a box per group it can close
// and one that keeps the current task. view (task_commands.js closeFinishedView) says what
// they show, and onChoose takes a box's change.
export function createCloseFinishedConfirmation(backgroundRoots) {
  const choices = element("div", "nami-execution-confirmation__choices");
  let choose = null;

  function choice(name) {
    const label = element("label", "nami-execution-confirmation__choice");
    const input = element("input", "nami-checkbox");
    input.type = "checkbox";
    input.dataset.choice = name;
    input.addEventListener("change", () => choose(name, input.checked));
    const text = element("span");
    label.append(input, text);
    choices.append(label);
    return { label, input, text };
  }

  const groups = [["finished", "Finished"], ["not-started", "Not started"]].map(([name, caption]) => ({ name, caption, ...choice(name) }));
  const keep = choice("keep");

  const confirmation = createExecutionConfirmation(backgroundRoots, {
    id: "close-finished-confirmation",
    heading: "Close finished tasks",
    consequence: "Closing removes a task from the list, with its plan and results. Your files and History do not change.",
    confirm: "Close tasks",
    count: (_value, message) => message,
    least: 0,
    live: true,
    content: choices,
  });

  function text(view) {
    for (const { name, caption, input, text: value } of groups) {
      input.checked = view[name];
      updateText(value, `${caption} (${view.counts[name]})`);
    }
    // Hidden, it would drop the focus it holds.
    if (view.keep === null && document.activeElement === keep.input) groups[0].input.focus();
    keep.label.hidden = view.keep === null;
    updateText(keep.text, "Keep the current task");
    keep.input.checked = view.keep === true;
    return { destructiveOperationCount: view.proposed.length, countDetail: wording(view.message),
      notes: view.notes.map((note) => wording(note)), ready: view.proposed.length > 0 };
  }

  return Object.freeze({
    element: confirmation.element,
    show({ view, onChoose, ...request }) {
      choose = onChoose;
      return confirmation.show({ ...text(view), ...request });
    },
    update(view) { confirmation.update(text(view)); },
  });
}