import * as bridge from "./bridge.js";

export function createThemeCommands({ render, onOutcomeStatus = () => {} }) {
  // Each open has a distinct identity. Keep the last confirmed choice visible
  // while a new read takes authority, even if that read fails.
  let current = null;
  let confirmed = null;
  let closed = false;
  let pendingReplacements = 0;

  function show(disabled) {
    render(confirmed?.value.theme ?? "system", disabled);
  }

  function invalidate() {
    current = null;
    show(true);
  }

  async function open(appliedPresentationRevision = null) {
    if (closed) return false;
    const state = { ready: false, desired: null, replacing: false };
    current = state;
    show(true);
    try {
      const snapshot = await bridge.readCosmeticSection(appliedPresentationRevision);
      if (current !== state) return false;
      confirmed = snapshot;
      state.ready = true;
      show(false);
      onOutcomeStatus(pendingReplacements > 0
        ? "Current theme loaded. An earlier change may still finish; refresh to check again."
        : null, pendingReplacements > 0);
      return true;
    } catch {
      return false;
    }
  }

  async function replaceDesiredThemes(state) {
    state.replacing = true;
    pendingReplacements += 1;
    try {
      while (current === state && state.desired !== null) {
        const theme = state.desired;
        state.desired = null;
        if (theme === confirmed.value.theme) continue;
        let result;
        try {
          result = await bridge.replaceCosmeticSection(confirmed.revision, theme, () => {
            if (current === state) {
              onOutcomeStatus("Theme change is still pending. Refresh to read the current theme.", true);
            }
          });
        } catch {
          if (current === state) {
            onOutcomeStatus("Theme response unavailable. Refresh to read the current theme.", true);
            await open();
          }
          return;
        }
        if (current !== state) return;
        if (result.revision < confirmed.revision
            || (result.revision === confirmed.revision && result.value.theme !== confirmed.value.theme)) {
          state.ready = false;
          return;
        }
        confirmed = result;
        onOutcomeStatus(null, false);
        if (result.disposition === "conflict") return;
        if (state.desired !== null) show(true);
      }
    } finally {
      pendingReplacements -= 1;
      state.replacing = false;
      state.desired = null;
      if (current === state) show(!state.ready);
    }
  }

  return Object.freeze({
    choose(theme) {
      const state = current;
      show(true);
      if (!state?.ready) return;
      state.desired = theme;
      if (theme !== null && !state.replacing) void replaceDesiredThemes(state);
    },
    open,
    async refresh(appliedPresentationRevision = null) {
      return current !== null && open(appliedPresentationRevision);
    },
    invalidate,
    close() {
      if (closed) return;
      closed = true;
      invalidate();
    },
  });
}
