(async () => {
  // Scratch Down-hold probe driver (study build/m2-loading-20261201; not product/tool code).
  const trace = globalThis.__tableLoading;
  const HOLDS = [33, 50, 33, 50, 33, 50];
  const PRESSES = 60;
  const START = 20032;
  const now = () => performance.now();
  const frame = () => new Promise((resolve) => requestAnimationFrame(() => resolve()));
  async function until(predicate, label, limit = 1800) {
    for (let index = 0; index < limit; index += 1) {
      if (trace.fatal) throw new Error(trace.fatal);
      const value = predicate();
      if (value) return value;
      await frame();
    }
    throw new Error(`hold ${label} incomplete`);
  }
  await until(() => typeof window.pywebview?.api?.dispatch === "function"
    && globalThis.__tableLoadingApp && document.querySelector("#host-status")?.textContent === "Ready", "startup readiness");
  const api = globalThis.__tableLoadingApp;
  const id = crypto.randomUUID().replaceAll("-", "");
  const native = await window.pywebview.api.dispatch(JSON.stringify({
    schema_version: 1, request_id: id, command: "plan_scale_fixture", payload: {},
  }));
  const response = JSON.parse(JSON.stringify(native.response));
  const fixture = response?.result;
  if (native.response_token !== null) await window.pywebview.api.dispatch(`ack:${native.response_token}`);
  if (response?.request_id !== id || response?.ok !== true || !fixture?.task_id) throw new Error("fixture metadata refused");
  if (api.currentTask()?.taskId !== fixture.task_id) api.selectTask(fixture.task_id);
  const component = fixture.case === "plan-base" ? "plan" : "inventory";
  const panel = () => document.querySelector(component === "plan" ? ".nami-plan-review" : ".nami-inventory-review");
  const body = () => panel()?.querySelector(component === "plan" ? ".nami-plan-review__list" : ".nami-inventory-review__list");
  const owner = () => {
    const task = api.currentTask();
    if (task?.taskId !== fixture.task_id || task.sessionId !== fixture.session_id) return null;
    return component === "plan" ? task.review : task.inventoryReview;
  };
  const coverage = () => {
    const value = trace.coverage(component, fixture);
    return value?.total === fixture.visible_rows ? value : null;
  };

  // Record every bridge command (not only window reads) while a hold is recorded.
  const commands = [];
  const byId = new Map();
  let recording = false;
  const wrap = (name, observe) => {
    const original = trace[name];
    trace[name] = function (...args) {
      try { observe(...args); } catch (_error) { /* observation only */ }
      return original.apply(this, args);
    };
  };
  wrap("submit", (attempt, request) => {
    if (!recording) return;
    let payload = null;
    try { payload = JSON.parse(request).payload ?? null; } catch (_error) { payload = null; }
    const row = {id: attempt.requestId, command: attempt.command, submitted: now(),
      offset: payload?.offset ?? null, limit: payload?.limit ?? null,
      gesture: payload?.gesture ?? null, payload_keys: payload ? Object.keys(payload) : []};
    if (payload && !("offset" in payload)) row.payload = payload;
    commands.push(row);
    byId.set(attempt.requestId, row);
  });
  wrap("native", (requestId) => { const row = byId.get(requestId); if (row) row.native_at = now(); });
  wrap("validated", (attempt, value) => {
    const row = byId.get(attempt.requestId);
    if (!row) return;
    row.validated_at = now();
    row.ok = value?.ok ?? null;
    row.disposition = value?.result?.disposition ?? null;
    row.result_offset = value?.result?.offset ?? null;
    row.result_focus_index = value?.result?.highlight_focus_visible_index ?? null;
  });
  const outstanding = () => commands.filter((row) => row.validated_at === undefined).length;

  const indexOf = new Map();
  function rowIndex(element) {
    if (!element) return null;
    const nodeId = element.dataset?.nodeId;
    if (nodeId === undefined) return null;
    return indexOf.get(nodeId) ?? null;
  }
  function state() {
    const review = owner();
    const list = body();
    for (const row of review?.window?.rows ?? []) indexOf.set(row.node_id, row.visible_index);
    const tree = list?.querySelector("[role=tree]") ?? list;
    const descendant = tree?.getAttribute?.("aria-activedescendant");
    const activeAttr = list?.querySelector('[data-node-id][data-active="true"]') ?? null;
    const highlighted = [...(list?.querySelectorAll('[data-node-id][data-highlighted="true"]') ?? [])].map(rowIndex);
    const focusRow = document.activeElement?.closest?.("[data-node-id]") ?? null;
    return {
      t: now(), scroll_top: list?.scrollTop ?? null,
      first: list ? Math.floor(list.scrollTop / 24) : null,
      active_descendant: descendant ? rowIndex(document.getElementById(descendant)) : null,
      active_attr: rowIndex(activeAttr),
      highlighted_min: highlighted.length ? Math.min(...highlighted) : null,
      highlighted_max: highlighted.length ? Math.max(...highlighted) : null,
      highlighted_count: highlighted.length,
      focus_row: rowIndex(focusRow),
      server_focus: review?.summary?.highlight_focus_visible_index ?? null,
      window_offset: review?.window?.offset ?? null,
      nav_target: review?.highlightNavigation?.target ?? null,
      highlight_pending: review?.highlightPending ?? null,
      outstanding: outstanding(), window_pending: trace.pending,
    };
  }
  function scroll(index) {
    body().scrollTop = index * 24;
    body().dispatchEvent(new Event("scroll"));
  }
  async function reset(index = 0) {
    scroll(index);
    await until(() => coverage()?.covered && trace.pending === 0, "reset coverage");
    await frame();
    await until(() => coverage()?.covered && trace.pending === 0, "reset settlement");
  }
  const holds = [];
  let profile = null;
  try {
    await until(() => coverage()?.covered && trace.pending === 0, "initial coverage");
    const initialGesture = await until(() => trace.initial, "initial read start");
    initialGesture.finished = true; // stop the hook's initial frame observer
    trace.end();
    const root = body();
    profile = {inner_width: innerWidth, inner_height: innerHeight, device_pixel_ratio: devicePixelRatio,
      viewport_height: root.clientHeight - 24, visibility_state: document.visibilityState,
      document_has_focus: document.hasFocus(), theme: document.documentElement.dataset.theme,
      reduced_motion: matchMedia("(prefers-reduced-motion: reduce)").matches};
    for (const [holdIndex, cadence] of HOLDS.entries()) {
      trace.end();
      await reset(0);
      await reset(START);
      const review = owner();
      const firstRow = [...root.querySelectorAll("[data-node-id]")]
        .find((element) => review.window.rows.find((row) => row.node_id === element.dataset.nodeId)?.visible_index === START);
      if (!firstRow) throw new Error("start row not rendered");
      firstRow.click();
      root.scrollTop = START * 24;
      await until(() => trace.pending === 0 && state().server_focus === START && !owner().highlightPending, "setup highlight");
      root.scrollTop = START * 24;
      const treeRoot = root.querySelector("[role=tree]");
      if (treeRoot) treeRoot.focus({preventScroll: true});
      else {
        // v0.1.0 Plan has no tree root: rows take roving DOM focus.
        const live = [...root.querySelectorAll("[data-node-id]")].find((element) => rowIndex(element) === START);
        live?.focus({preventScroll: true});
      }
      await until(() => {
        const value = state();
        return trace.pending === 0 && value.server_focus === START && !owner().highlightPending
          && (value.active_descendant === START || value.focus_row === START) && coverage()?.covered;
      }, "setup focus");
      await frame(); await frame();
      const setup = state();
      if (setup.first !== START) throw new Error(`setup scroll moved to ${setup.first}`);
      trace.requests.length = 0;
      commands.length = 0;
      byId.clear();
      const longtasks = [];
      const observer = new PerformanceObserver((list) => {
        for (const entry of list.getEntries()) longtasks.push({start: entry.startTime, duration: entry.duration});
      });
      try { observer.observe({type: "longtask"}); } catch (_error) { /* unsupported */ }
      const frames = [], presses = [];
      recording = true;
      let stopFrames = false;
      const sampleFrame = () => {
        if (stopFrames) return;
        frames.push(state());
        requestAnimationFrame(sampleFrame);
      };
      requestAnimationFrame(sampleFrame);
      const started = now();
      await new Promise((resolve) => {
        let index = 0;
        const press = () => {
          const target = document.activeElement;
          const at = now();
          const notCanceled = target.dispatchEvent(new KeyboardEvent("keydown",
            {key: "ArrowDown", code: "ArrowDown", bubbles: true, cancelable: true, repeat: index > 0}));
          presses.push({t: at, scheduled: started + index * cadence, handled: !notCanceled,
            target: target?.dataset?.nodeId ? "row" : (target?.getAttribute?.("role") ?? target?.tagName ?? null)});
          index += 1;
          if (index >= PRESSES) { resolve(); return; }
          setTimeout(press, Math.max(0, started + index * cadence - now()));
        };
        press();
      });
      const expected = Math.min(fixture.visible_rows - 1, START + PRESSES);
      let settledError = null;
      try {
        await until(() => {
          const value = state();
          return value.outstanding === 0 && trace.pending === 0 && value.server_focus === expected
            && (value.active_descendant === expected || value.focus_row === expected || value.active_attr === expected);
        }, "hold settlement", 900);
      } catch (error) { settledError = String(error); }
      for (let index = 0; index < 10; index += 1) await frame();
      stopFrames = true;
      recording = false;
      observer.disconnect();
      holds.push({hold: holdIndex, cadence_ms: cadence, presses_requested: PRESSES, start_index: START, expected_final: expected,
        started, setup, settled_error: settledError, presses, frames, commands: commands.map((row) => ({...row})),
        window_requests: trace.requests.map((row) => ({request_id: row.request_id, command: row.command, offset: row.payload?.offset,
          submitted: row.submitted, native_at: row.native_at, validated_at: row.validated_at, round_trip_ns: row.round_trip_ns,
          decode_ns: row.decode_ns, validation_ns: row.validation_ns, adopted: row.adopted, dom_ns: row.dom_ns ?? null})),
        longtasks});
    }
    return {samples: {complete: true, fixture, profile, holds,
      input_method: "synthetic DOM keydown (ArrowDown) dispatched on document.activeElement at a fixed setTimeout cadence; not native key repeat"}};
  } catch (error) {
    return {samples: {complete: false, fixture, profile, error: String(error).slice(0, 512), failure: trace.failure, holds}};
  } finally {
    recording = false;
    trace.restore();
  }
})()
