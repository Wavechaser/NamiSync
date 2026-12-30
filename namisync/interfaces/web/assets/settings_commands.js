import * as bridge from "./bridge.js";

export function createNotificationCommands(render) {
  let current = null;
  let pending = null;

  async function update(change = null) {
    if (pending !== null) return;
    if (change && (!current || current.issue === "registration"
        || (current.issue === "selection" && change.enabled))) return;
    const attempt = {};
    pending = attempt;
    render(current, true, change ? "Saving notifications…" : "Reading notifications…");
    let message = "";
    try {
      current = change ? await bridge.saveNotifications(change, () => {
        if (pending === attempt) render(current, true, "Waiting for confirmation…");
      }) : await bridge.readNotifications();
      if (current.issue === "registration") {
        message = "Windows notification registration could not be confirmed. Refresh to check again.";
      } else if (current.issue === "selection") {
        const failed = change && change.enabled !== current.enabled;
        message = (failed ? "The change could not be confirmed. " : "")
          + "Run types could not be read. Defaults are shown. Save these choices or select other run types.";
      } else if (current.issue === "save") {
        message = "The change was not saved. Current notification settings are shown.";
      } else if (current.enabled && !current.kinds.length) {
        message = "Select a run type to receive notifications.";
      }
    } catch {
      current = null;
      message = change
        ? "The change could not be confirmed. Refresh to check current settings."
        : "Notification settings could not be read. Refresh to try again.";
    } finally {
      pending = null;
      render(current, false, message);
    }
  }

  return Object.freeze({ open: () => update(), save: update });
}

function flatOptions(value) {
  return {
    filters: value.filters, deletion_policy: value.deletion_policy,
    trash_on_update: value.trash_on_update,
    preserve_created: value.preservation.preserve_created,
    preserve_acl: value.preservation.preserve_acl,
    propagate_source_casing: value.propagate_source_casing,
    verify_after_execute: value.verify_after_execute,
  };
}

function same(left, right) {
  return Array.isArray(left) ? left.length === right.length
    && left.every((value, index) => value === right[index]) : left === right;
}

export function createSettingsCommands(render) {
  let baseline = null;
  let patch = {};
  let pending = null;
  let recovery = null;

  const editable = () => baseline !== null && pending === null && recovery === null;
  const dirty = () => Object.keys(patch).length > 0;
  const canSave = () => editable() && dirty();
  const filters = () => patch.filters ?? baseline?.filters ?? [];

  function publish(message = "") {
    render({
      draft: { ...baseline, ...patch, filters: [...filters()] },
      enabled: editable(),
      canSave: canSave(),
      recovery: recovery !== null,
      pending: pending !== null,
      statusText: message || (dirty() ? "Unsaved changes." : ""),
    });
  }

  // Keep only overrides, including when a read now matches a local edit.
  function updatePatch(values) {
    patch = Object.fromEntries(Object.entries(values)
      .filter(([key, value]) => !same(value, baseline[key])));
  }

  function edit(key, value) {
    if (!editable()) return false;
    updatePatch({ ...patch, [key]: value });
    publish();
    return true;
  }

  async function open() {
    if (pending !== null) return;
    pending = "read";
    publish("Reading Setup defaults…");
    let message;
    try {
      baseline = flatOptions(await bridge.readSetupDefaults());
      updatePatch(patch);
      message = recovery === "save"
        ? "Current defaults loaded. The earlier save outcome could not be confirmed. Review your changes before saving."
        : "";
      recovery = null;
    } catch {
      recovery ??= "read";
      message = "Defaults could not be read. Read current defaults to retry.";
    } finally {
      pending = null;
      publish(message);
    }
  }

  async function save() {
    if (!canSave()) return;
    const attempt = {};
    pending = attempt;
    publish("Saving defaults…");
    let message;
    try {
      const result = await bridge.commitSetupDefaults(patch, () => {
        if (pending === attempt) publish("Saving defaults is taking longer. Waiting for confirmation…");
      });
      baseline = flatOptions(result);
      patch = {};
      message = "Defaults saved. New tasks will use these choices.";
    } catch (error) {
      if (error instanceof bridge.BridgeTransportError) recovery = "save";
      message = recovery
        ? "Save outcome could not be confirmed. Read current defaults before saving again."
        : "Defaults were not saved. Check your filters and try Save defaults again.";
    } finally {
      pending = null;
      publish(message);
    }
  }

  publish("Open Settings to load Setup defaults.");
  return Object.freeze({
    open, save, edit,
    addFilter: (value) => value.length > 0 && edit("filters", [...filters(), value]),
    removeFilter: (index) => edit("filters", filters().filter((_, position) => position !== index)),
  });
}
