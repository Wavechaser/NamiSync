// One shared listing, availability probe and command boundary for presets.
import * as bridge from "./bridge.js";
import { lease, slot } from "./read_token.js";

function failureClass(error, action) {
  if (error instanceof bridge.BridgeCommandError) {
    if (action === "save" && ["source_choice_changed", "target_choice_changed", "inventory_choice_changed"].includes(error.code)) {
      return "choiceChanged";
    }
    return error.code === "slot_unavailable" ? "expired" : "rejected";
  }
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
  let checking = false;
  let running = false;
  let rereading = false;

  function notify() {
    for (const listener of listeners) {
      // A paint fault belongs to the page. Keep every other subscriber and
      // the read itself independent of it.
      try { listener(); } catch (error) { globalThis.reportError?.(error); }
    }
  }

  function read() {
    reads.renew();
    rereading = true;
    if (listing === "idle" || listing === "unavailable") listing = "reading";
    notify();
    if (!running) void run();
  }

  function refresh() {
    probed = new Map();
    read();
  }

  // Keep checks independent of reads. A slow drive cannot hold up a
  // write's reconciliation. Renames and task switches reuse pending checks.
  async function run() {
    running = true;
    while (rereading) {
      const current = lease(reads);
      let result;
      try {
        result = await bridge.readPresets();
      } catch (_error) {
        result = { state: "unavailable", presets: [] };
      }
      if (!current()) continue;
      rereading = false;
      listing = result.state;
      presets = result.presets;
      if (listing === "ready") {
        const keys = new Set(presets.map(item => item.folders_key));
        for (const key of probed.keys()) if (!keys.has(key)) probed.delete(key);
        if (presets.some(item => !probed.has(item.folders_key))) {
          probed = new Map(presets.map(item => [item.folders_key, undefined]));
          if (!checking) void check(probed);
        }
      }
      notify();
    }
    running = false;
  }

  async function check(pending) {
    checking = true;
    let rows;
    try {
      rows = (await bridge.probePresets()).presets;
    } catch (_error) {
      rows = [];
    }
    checking = false;
    if (pending !== probed) {
      if (probed.size) void check(probed);
      return;
    }
    for (const key of pending.keys()) pending.set(key, null);
    for (const row of rows) if (pending.has(row.folders_key)) pending.set(row.folders_key, row);
    notify();
  }

  function locationsOf(preset) {
    const item = probed.get(preset.folders_key);
    const locations = preset.kind === "sync" ? ["source", "target"] : ["root"];
    return locations.map((location) => {
      const state = item?.[`${location}_state`] ?? null;
      return {
        location, availability: item === undefined ? "checking" : availability(state), state,
        volume_serial: preset[`${location}_serial`], volume_label: item?.[`${location}_label`] ?? null,
      };
    });
  }

  // Observe each dispatched write once to reconcile even an uncertain
  // result. The caller receives the original promise, independent of the
  // refresh. Synchronous validation failures never dispatch a write.
  function change(sending) {
    void sending.then(read, read);
    return sending;
  }

  return Object.freeze({
    subscribe(listener) {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    get listing() { return listing; },
    get presets() { return presets; },
    locationsOf,
    read,
    refresh,
    failureClass,
    apply: (name, onDelayed) => bridge.applyPreset(name, onDelayed),
    saveSync: (name, sourceId, targetId, options, onDelayed) =>
      change(bridge.saveSyncPreset(name, sourceId, targetId, options, onDelayed)),
    saveInventory: (name, rootId, onDelayed) => change(bridge.saveInventoryPreset(name, rootId, onDelayed)),
    rename: (name, newName, onDelayed) => change(bridge.renamePreset(name, newName, onDelayed)),
    remove: (name, onDelayed) => change(bridge.deletePreset(name, onDelayed)),
    reorder: (kind, names, fromIndex, toIndex, onDelayed) =>
      change(bridge.reorderPresets(kind, names, fromIndex, toIndex, onDelayed)),
    recover: (onDelayed) => change(bridge.recoverPresets(onDelayed)),
  });
}
