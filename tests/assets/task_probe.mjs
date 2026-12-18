// Capture the shell's public component boundaries. Each app instance has
// its own callbacks and last paint, even when it shares the module graph.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { liveSnapshot } from "./task_fixture.mjs";

export function pageSnapshots() {
  const revisions = new Map();
  return (taskId, sessionId, facts = {}) => {
    const key = `${taskId}:${sessionId}`;
    const revision = (revisions.get(key) ?? 0) + 1;
    revisions.set(key, revision);
    const live = (facts.session_state ?? "active") === "active";
    const lifecycle = live ? facts.lifecycle_state ?? "pending" : facts.session_state;
    // These page scenarios include kinds that cannot pause while running.
    const snapshot = liveSnapshot(sessionId, live ? lifecycle : "pending");
    return {
      ...snapshot, task_id: taskId, revision, lifecycle_state: lifecycle,
      verify_entered: facts.phase === "verify" || facts.last_settled_integrity_item_id != null,
      presentation: { ...snapshot.presentation, indeterminate: true },
      session_progress: live ? snapshot.session_progress : null,
      can_pause: false, can_stop: live && snapshot.can_stop,
      ...facts,
    };
  };
}

export async function turns(count = 12) {
  for (let index = 0; index < count; index += 1) await Promise.resolve();
}

export function observedRail(railModules) {
  return `import { createTaskRail as createRail } from ${JSON.stringify(railModules.url("rail.js"))};
    export function createTaskRail(callbacks) {
      const probe = globalThis.probe;
      probe.rail(callbacks);
      const rail = createRail(callbacks);
      return { ...rail, render(...args) { probe.render(...args); globalThis.causeHolderCheck(args); rail.render(...args); } };
    }`;
}

export function assertReviewProjection(review) {
  for (const field of ["pending", "recovery", "outcomeAction"]) {
    const descriptor = Object.getOwnPropertyDescriptor(review, field);
    assert.equal(typeof descriptor?.get, "function", field);
    assert.equal(descriptor.set, undefined, field);
  }
}

export function taskProbe() {
  let actions;
  let tasks = [];
  return {
    rail(callbacks) { actions = callbacks; },
    panels(setup, plan, settings, inventory) { this.pages = { setup, plan, settings, inventory }; },
    render(records, selected, _create, page, _bulk, views) {
      tasks = records;
      this.selected = selected;
      this.page = page;
      this.views = views;
    },
    task(id) { return tasks.find((task) => task.id === id); },
    select(id) { actions.onSelect(id); },
    close(id) { actions.onClose(id); },
    settings() { actions.onSettings(); },
    history() { actions.onHistory(); },
  };
}

// Match the bridge's public surface even when a caller moves out of app.js.
export function bridgeDouble(callExpression, assetRoot = process.argv[2]) {
  const source = readFileSync(join(assetRoot, "bridge.js"), "utf8");
  return Array.from(source.matchAll(/^export (?:async )?(function|class) (\w+)/gm),
    ([, kind, name]) => kind === "class"
      ? `export class ${name} extends Error {}`
      : `export const ${name} = (...args) => ${callExpression}("${name}", args);`).join("\n");
}
