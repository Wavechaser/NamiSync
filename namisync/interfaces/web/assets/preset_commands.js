// One shared listing, availability probe and command boundary for presets.
import * as bridge from "./bridge.js";
import { lease, slot } from "./read_token.js";

function failureClass(error) {
  if (error instanceof bridge.BridgeCommandError) return error.code === "slot_unavailable" ? "expired" : "rejected";
  return error instanceof bridge.BridgeTransportError ? "unconfirmed" : "unsent";
}

function availability(state) {
  return state === "resolved" ? "online"
    : state === "offline" || state === "missing" ? "offline"
      : state === null ? "unknown" : "unavailable";
}

export function createPresetsStore() {
  const listeners = new Set();
  const reads = slot("presets-read");
  let listing = "idle";
  let presets = [];
  let probed = new Map();
  let running = false;
  let rereading = false;

  function notify() {
    for (const listener of listeners) {
      // A paint fault belongs to the page. Keep every other subscriber and
      // the read itself independent of it.
      try { listener(); } catch (error) { globalThis.reportError?.(error); }
    }
  }

  function refresh() {
    reads.renew();
    rereading = true;
    if (listing === "idle" || listing === "unavailable") listing = "reading";
    probed = null;
    notify();
    if (!running) void run();
  }

  // Refreshes during either request coalesce into one further read. Only
  // the latest request can publish its listing or its availability.
  async function run() {
    running = true;
    while (rereading) {
      const current = lease(reads);
      let read;
      try {
        read = await bridge.readPresets();
      } catch (_error) {
        read = { state: "unavailable", presets: [] };
      }
      if (!current()) continue;
      rereading = false;
      listing = read.state;
      presets = read.presets;
      notify();
      if (!current() || presets.length === 0) continue;

      try {
        const probe = await bridge.probePresets();
        if (current()) probed = new Map(probe.presets.map((item) => [item.name, item]));
      } catch (_error) {
        if (current()) probed = new Map();
      }
      if (current()) notify();
    }
    running = false;
  }

  // All rows are checking together. A missing result, including another
  // kind probed under the same name, leaves the location unknown.
  function locationsOf(preset) {
    const item = probed?.get(preset.name);
    const locations = preset.kind === "sync" ? ["source", "target"] : ["root"];
    return locations.map((location) => {
      const state = item?.[`${location}_state`] ?? null;
      return { location, availability: probed === null ? "checking" : availability(state), state };
    });
  }

  // Observe each dispatched write once to reconcile even an uncertain
  // result. The caller receives the original promise, independent of the
  // refresh. Synchronous validation failures never dispatch a write.
  function change(sending) {
    void sending.then(refresh, refresh);
    return sending;
  }

  return Object.freeze({
    subscribe(listener) {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    get listing() { return listing; },
    get presets() { return presets; },
    get rereading() { return rereading; },
    locationsOf,
    refresh,
    failureClass,
    apply: (name, onDelayed) => bridge.applyPreset(name, onDelayed),
    saveSync: (name, sourceId, targetId, options, onDelayed) =>
      change(bridge.saveSyncPreset(name, sourceId, targetId, options, onDelayed)),
    saveInventory: (name, rootId, onDelayed) => change(bridge.saveInventoryPreset(name, rootId, onDelayed)),
    rename: (name, newName, onDelayed) => change(bridge.renamePreset(name, newName, onDelayed)),
    remove: (name, onDelayed) => change(bridge.deletePreset(name, onDelayed)),
    recover: (onDelayed) => change(bridge.recoverPresets(onDelayed)),
  });
}
