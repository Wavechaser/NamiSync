// Capture the shell's public component boundaries. Each app instance has
// its own callbacks and last paint, even when it shares the module graph.
import { readFileSync } from "node:fs";
import { join } from "node:path";

export function taskProbe() {
  let actions;
  let tasks = [];
  return {
    rail(callbacks) { actions = callbacks; },
    panels(setup, plan, settings, inventory) { this.pages = { setup, plan, settings, inventory }; },
    render(records, selected, _create, _settings, _bulk, views) {
      tasks = records;
      this.selected = selected;
      this.views = views;
    },
    task(id) { return tasks.find((task) => task.id === id); },
    select(id) { actions.onSelect(id); },
    close(id) { actions.onClose(id); },
    settings() { actions.onSettings(); },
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
