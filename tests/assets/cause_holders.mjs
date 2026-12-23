// The probe-time cause invariant (M2-A13b): after every render, each message
// holder the page passes to the rail is null or a frozen cause from the table,
// never text. It walks the task records, each task's per-render view, the bulk
// control and the create attempt rather than trust a list of holder paths.
// Every key of a task's causes part is a holder too.
const HOLDER_KEYS = new Set(["message", "actionMessage", "closeBlockReason", "batchMessage", "refusal"]);
// Host data and table reads, never page messages. snapshot covers both the host's
// snapshot and the task record's snapshot part, which holds only host facts and
// page bookkeeping.
const WIRE_KEYS = new Set(["snapshot", "executionSnapshot", "summary", "window", "response", "rows",
  "detailResponse", "options", "location", "candidates", "result", "execution"]);

function plain(value) {
  if (value === null || typeof value !== "object") return false;
  const prototype = Object.getPrototypeOf(value);
  return prototype === Object.prototype || prototype === null || Array.isArray(value);
}

// The codes whose params carry a live function (causes.js `lapses`): isHeld,
// beside a fallback that is itself a table cause.
const LIVE_CODES = new Set(["task_capacity_held", "task_slot_reserved_held"]);

function hasFunction(value) {
  if (typeof value === "function") return true;
  return value !== null && typeof value === "object" && Object.values(value).some(hasFunction);
}

function isTableCause(value, codes) {
  if (!(plain(value) && Object.isFrozen(value) && Object.keys(value).sort().join() === "code,params"
    && codes.has(value.code) && Object.isFrozen(value.params))) return false;
  if (!LIVE_CODES.has(value.code)) return !hasFunction(value.params);
  const { isHeld, fallback, ...rest } = value.params;
  return typeof isHeld === "function" && isTableCause(fallback, codes) && !hasFunction(rest);
}

export function assertCauseHolders(roots, causeCodes) {
  const codes = new Set(causeCodes);
  const seen = new WeakSet();
  const problems = [];
  const check = (value, path) => {
    if (value != null && !isTableCause(value, codes)) {
      problems.push(`${path} holds ${typeof value === "string" ? JSON.stringify(value.slice(0, 60)) : typeof value}`);
    }
  };
  const walk = (value, path, inCauses) => {
    if (value instanceof Map) {
      for (const [key, item] of value) walk(item, `${path}[${key}]`, false);
      return;
    }
    if (!plain(value) || seen.has(value)) return;
    seen.add(value);
    for (const key of Object.keys(value)) {
      const item = value[key];
      const where = `${path}.${key}`;
      if (inCauses || HOLDER_KEYS.has(key)) {
        check(item, where);
        continue;
      }
      if (WIRE_KEYS.has(key) || typeof item === "function") continue;
      walk(item, where, key === "causes");
    }
  };
  roots.forEach((root, index) => walk(root, `render[${index}]`, false));
  if (problems.length > 0) throw new Error(`message holders must be null or a table cause:\n${problems.slice(0, 8).join("\n")}`);
}

// The probes' rail render calls this check. App code can swallow a render's
// exception, so a violation ends the probe at once with its report.
export function installCauseHolderCheck(causeCodes) {
  globalThis.causeHolderCheck = (roots) => {
    try {
      assertCauseHolders(roots, causeCodes);
    } catch (error) {
      process.stderr.write(`${error.stack}\n`);
      process.exit(1);
    }
  };
}
