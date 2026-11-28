"""A10 measurement child: stale lifecycle window after Gap recovery, real headed app.

Test-only observation. No product file is changed: the child monkeypatches
TaskRegistry/_TaskState methods in its own process to log timings and, in
"forced" cycles, to hold the replay observer after the first stale-state event
until the recovery drain has returned (the remaining tail is released at that
instant, so the forced cycles bound the case "tail queued right after the
recovery snapshot was computed").
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
import traceback
from contextlib import ExitStack
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tests" / "interfaces" / "web"))

from _headed_cdp import NativeCdp, on_background_page_loaded  # noqa: E402
from _startup_test_support import headed_command_extension  # noqa: E402

PERF = time.perf_counter


class Control:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.task_b: str | None = None
        self.session_b: str | None = None
        # gap creation gate
        self.gap_block = False
        self.gap_blocked = threading.Event()
        self.gap_release = threading.Event()
        # forced-prefix gate
        self.forced = False
        self.final_state: str | None = None
        self.recovery_generation: int | None = None
        self.block_rest = False
        self.prefix_ready = threading.Event()
        self.rest_release = threading.Event()
        self.cycle = -1
        self.recovery_seen = False
        self.cycle_done = threading.Event()
        # logs
        self.offers: list[dict] = []
        self.offer_errors: list[dict] = []
        self.drains: list[dict] = []
        self.recovers: list[dict] = []
        self.cycles: list[dict] = []
        self.local = threading.local()


CTL = Control()


def install_patches() -> None:
    from namisync.interfaces.web import drain as drain_mod

    state_cls = drain_mod._TaskState
    registry_cls = drain_mod.TaskRegistry
    orig_offer = state_cls._offer
    orig_sink = state_cls.sink
    orig_recover = registry_cls._recover
    orig_drain = registry_cls._drain_admitted

    def sink(self, generation):
        if getattr(CTL.local, "in_recover", False) and self.task_id == CTL.task_b:
            CTL.recovery_generation = generation
        return orig_sink(self, generation)

    def offer(self, generation, update):
        if self.task_id != CTL.task_b:
            return orig_offer(self, generation, update)
        body_type = getattr(update, "body_type", "record")
        state = None
        if body_type == "StateChanged":
            state = update.body["state"]
        elif body_type == "Gap":
            state = update.body["first_missed_seq"]
        seq = getattr(update, "sequence", None)
        if CTL.gap_block:
            CTL.gap_blocked.set()
            CTL.gap_release.wait(10)
        forced_here = CTL.forced and generation == CTL.recovery_generation
        if forced_here and CTL.block_rest:
            CTL.rest_release.wait(5)
        t_enter = PERF()
        try:
            orig_offer(self, generation, update)
        except BaseException as error:
            CTL.offer_errors.append({'cycle': CTL.cycle, 'gen': generation, 'seq': seq, 'type': body_type, 'error': type(error).__name__, 'message': str(error)[:200], 't': PERF()})
            raise
        t_exit = PERF()
        CTL.offers.append({"cycle": CTL.cycle, "gen": generation, "seq": seq,
                           "type": body_type, "state": state,
                           "t_enter": t_enter, "t_exit": t_exit})
        if (forced_here and not CTL.block_rest and body_type == "StateChanged"
                and state != CTL.final_state):
            CTL.block_rest = True
            CTL.prefix_ready.set()

    def recover(self, task, session_id, replay_from):
        if task.task_id != CTL.task_b:
            return orig_recover(self, task, session_id, replay_from)
        CTL.local.in_recover = True
        t0 = PERF()
        try:
            result = orig_recover(self, task, session_id, replay_from)
        finally:
            CTL.local.in_recover = False
        t1 = PERF()
        waited = None
        if CTL.forced:
            waited = CTL.prefix_ready.wait(2)
        CTL.recovers.append({"cycle": CTL.cycle, "t_enter": t0, "t_exit": t1,
                             "t_after_wait": PERF(), "prefix_ready": waited,
                             "generation": CTL.recovery_generation,
                             "replay_from": replay_from})
        return result

    def drained(self, task_id, session_id, drain_id, *, replay_from, response_codec):
        if task_id != CTL.task_b:
            return orig_drain(self, task_id, session_id, drain_id,
                              replay_from=replay_from, response_codec=response_codec)
        t_enter = PERF()
        entry = {"cycle": CTL.cycle, "drain_id": drain_id, "replay_from": replay_from,
                 "t_enter": t_enter, "final": CTL.final_state, "forced": CTL.forced}
        CTL.drains.append(entry)
        try:
            admitted = orig_drain(self, task_id, session_id, drain_id,
                                  replay_from=replay_from, response_codec=response_codec)
        except BaseException as error:
            entry["t_exit"] = PERF()
            entry["error"] = type(error).__name__
            if replay_from is not None:
                CTL.rest_release.set()
            raise
        t_exit = PERF()
        if replay_from is not None and CTL.forced:
            CTL.rest_release.set()
        entry["t_exit"] = t_exit
        try:
            view = response_codec.peek(admitted)
            entry["lifecycle"] = view.snapshot["lifecycle_state"]
            items = []
            for update in view.updates:
                event = getattr(update, "event", None)
                if event is None:
                    items.append(["record"])
                else:
                    extra = None
                    if event.body_type == "StateChanged":
                        extra = event.body["state"]
                    elif event.body_type == "Gap":
                        extra = event.body["first_missed_seq"]
                    items.append([event.sequence, event.body_type, extra])
            entry["updates"] = items
        except BaseException as error:  # observation only
            entry["peek_error"] = repr(error)
        if replay_from is not None:
            CTL.recovery_seen = True
        if CTL.recovery_seen and entry.get("lifecycle") == CTL.final_state:
            CTL.cycle_done.set()
        return admitted

    state_cls._offer = offer
    state_cls.sink = sink
    registry_cls._recover = recover
    registry_cls._drain_admitted = drained


class Scans:
    def __init__(self, source: Path) -> None:
        self.source = source
        self.entered = threading.Event()
        self.release = threading.Event()
        self.calls = 0
        self.lock = threading.Lock()
        self.sessions: list[dict] = []
        self.registry = None

    def bind(self, registry) -> None:
        from namisync.workflows import LocationCandidate

        self.registry = registry
        self.source.mkdir(parents=True, exist_ok=True)
        runtime = registry._lifecycle._runtime
        original = runtime._inventory_deps

        def gated(*args, **kwargs):
            with self.lock:
                self.calls += 1
                first = self.calls == 1
            if first:
                self.entered.set()
                self.release.wait(3600)
            return original.scanner(*args, **kwargs)

        runtime._inventory_deps = replace(original, scanner=gated)
        for index, name in enumerate(("running-a", "queued-b")):
            folder = self.source / name
            folder.mkdir(exist_ok=True)
            (folder / "item.txt").write_bytes(b"a10 fixture\r\n")
            shell = registry.create_task_shell(f"{index + 1:x}" * 32)
            started = registry.start_setup_inventory(
                shell.task_id, LocationCandidate.literal(str(folder)),
                command_id=f"{index + 4:x}" * 32, wire_intent=("a10", str(folder)),
            )
            self.sessions.append({"task_id": started.task_id,
                                  "session_id": started.session_id, "name": name})
            if index == 0 and not self.entered.wait(10):
                raise RuntimeError("first scan did not enter")
        CTL.task_b = self.sessions[1]["task_id"]
        CTL.session_b = self.sessions[1]["session_id"]


JS_INSTALL = r"""
(() => {
  const TASK = %TASK%;
  const api = window.pywebview && window.pywebview.api;
  if (!api || typeof api.dispatch !== 'function') return {ok: false, reason: 'no api'};
  const orig = api.dispatch;
  const st = {drains: [], frames: [], dom: [], installed_at: performance.now()};
  window.__a10 = st;
  const wrapped = function (request) {
    let parsed = null;
    try { parsed = JSON.parse(request); } catch (_e) { parsed = null; }
    const t0 = performance.now();
    const p = orig.apply(this, arguments);
    if (!parsed || parsed.command !== 'next_events' || parsed.payload.task_id !== TASK) return p;
    const entry = {t0, drain_id: parsed.payload.drain_id, replay_from: parsed.payload.replay_from, t1: null};
    st.drains.push(entry);
    return Promise.resolve(p).then((native) => {
      entry.t1 = performance.now();
      const r = native && native.response;
      entry.ok = r ? r.ok : null;
      entry.error = r && r.error ? r.error.code : null;
      const res = r && r.result;
      if (res) {
        entry.lifecycle = res.snapshot ? res.snapshot.lifecycle_state : null;
        entry.n = res.updates.length;
      }
      queueMicrotask(() => { entry.t1_micro = performance.now(); });
      setTimeout(() => { entry.t1_task = performance.now(); }, 0);
      return native;
    }, (err) => { entry.t1 = performance.now(); entry.rejected = String(err && err.name); throw err; });
  };
  api.dispatch = wrapped;
  const writable = api.dispatch === wrapped;
  const tick = () => { st.frames.push(performance.now()); requestAnimationFrame(tick); };
  requestAnimationFrame(tick);
  const cards = () => [...document.querySelectorAll('[data-task-label]')].map((c) => [
    c.dataset.taskLabel ?? null, c.dataset.status ?? null, c.dataset.headlineStatus ?? null,
    c.closest('.nami-task-card')?.querySelector('.nami-task-card__title')?.textContent ?? null,
    c.closest('.nami-task-card')?.querySelector('.nami-task-card__status')?.textContent ?? null,
  ]);
  let last = JSON.stringify(cards());
  st.dom.push({t: performance.now(), cards: cards()});
  const mo = new MutationObserver(() => {
    const now = JSON.stringify(cards());
    if (now !== last) { last = now; st.dom.push({t: performance.now(), cards: JSON.parse(now)}); }
  });
  mo.observe(document.body, {subtree: true, childList: true, characterData: true, attributes: true});
  return {ok: true, writable, visibility: document.visibilityState, focus: document.hasFocus(),
          cards: cards(), now: performance.now()};
})()
"""


def _spin(stop: threading.Event) -> None:
    """Pure-Python CPU load: GIL contention only (synthetic, labelled loaded)."""
    x = 0
    while not stop.is_set():
        for i in range(2000):
            x = (x * 31 + i) % 1000003


class Driver:
    def __init__(self, window, scans: Scans, out: Path, args) -> None:
        self.window = window
        self.scans = scans
        self.out = out
        self.args = args
        self.retained: list[object] = []
        self.cdp = None
        self.error = None

    def on_ui(self, fn) -> None:
        from System import Action
        action = Action(fn)
        self.retained.append(action)
        self.window.native.BeginInvoke(action)

    def evaluate(self, expression: str, timeout: float = 60.0):
        box: dict = {}
        done = threading.Event()

        def fail(error, _task, step, _method):
            box["error"] = f"{type(error).__name__}: {error} at {step}"
            done.set()

        def run():
            if self.cdp is None:
                native = self.window.native
                self.cdp = NativeCdp(native, native.browser.webview.CoreWebView2,
                                     self.retained, fail)
            self.cdp.evaluate(expression, lambda v: (box.__setitem__("v", v), done.set()), "eval")

        self.on_ui(run)
        if not done.wait(timeout):
            raise TimeoutError("evaluate timed out")
        if "error" in box:
            raise RuntimeError(box["error"])
        return box.get("v")

    def begin(self) -> None:
        threading.Thread(target=self.run_safe, name="a10-driver", daemon=True).start()

    def run_safe(self) -> None:
        try:
            self.run()
        except BaseException:
            self.error = traceback.format_exc()
            (self.out / "driver_error.txt").write_text(self.error, encoding="utf-8")
        finally:
            self.finish()

    def wait_cards(self) -> None:
        expr = ("(async () => { for (let i = 0; i < 1600; i += 1) {"
                " const n = document.querySelectorAll('[data-task-label]').length;"
                " if (n >= 2) return n; await new Promise((r) => setTimeout(r, 25)); }"
                " return -1; })()")
        value = self.evaluate(expr, 60)
        if value != 2:
            raise RuntimeError(f"cards not ready: {value}")

    def run(self) -> None:
        from namisync.core.session import SessionState

        self.wait_cards()
        time.sleep(1.0)
        install = self.evaluate(JS_INSTALL.replace("%TASK%", json.dumps(CTL.task_b)))
        (self.out / "js_install.json").write_text(json.dumps(install, indent=1), encoding="utf-8")
        if not install or not install.get("ok") or not install.get("writable"):
            raise RuntimeError(f"hook install failed: {install}")
        # baseline frame rate for 2 s
        time.sleep(2.0)
        baseline = self.evaluate("(() => ({frames: window.__a10.frames.length,"
                                 " visibility: document.visibilityState, now: performance.now(),"
                                 " installed: window.__a10.installed_at}))()")
        (self.out / "js_baseline.json").write_text(json.dumps(baseline, indent=1), encoding="utf-8")

        dispatcher = self.scans.registry._lifecycle._dispatcher
        plan = (["natural"] * self.args.natural + ["loaded"] * self.args.loaded
                + ["forced"] * self.args.forced + ["forced_loaded"] * self.args.forced_loaded)
        for index, mode in enumerate(plan):
            self.cycle(index, mode, dispatcher, SessionState)
        time.sleep(0.5)
        self.collect()

    def cycle(self, index: int, mode: str, dispatcher, SessionState) -> None:
        sid = CTL.session_b
        CTL.cycle = index
        CTL.forced = mode.startswith("forced")
        CTL.final_state = None
        CTL.recovery_generation = None
        CTL.block_rest = False
        CTL.prefix_ready.clear()
        CTL.rest_release.clear()
        CTL.recovery_seen = False
        CTL.cycle_done.clear()
        CTL.gap_blocked.clear()
        CTL.gap_release.clear()
        stop_busy = threading.Event()
        start_state = dispatcher.get(sid).state.value
        toggles = 80 if index % 2 == 0 else 79
        t_start = PERF()
        CTL.gap_block = True
        for _ in range(toggles):
            if dispatcher.get(sid).state is SessionState.PAUSED:
                dispatcher.resume_all()
            else:
                dispatcher.pause_all()
            if _ == 0:
                CTL.gap_blocked.wait(2)
        final = dispatcher.get(sid).state.value
        CTL.final_state = final
        t_toggled = PERF()
        if "loaded" in mode:
            # GIL load only around recovery (toggling under load is very slow).
            for _ in range(self.args.busy_threads):
                threading.Thread(target=_spin, args=(stop_busy,), daemon=True).start()
            time.sleep(0.05)
        CTL.gap_block = False
        CTL.gap_release.set()
        done = CTL.cycle_done.wait(15)
        t_done = PERF()
        stop_busy.set()
        CTL.cycles.append({"cycle": index, "mode": mode, "start_state": start_state,
                           "toggles": toggles, "final": final, "done": done,
                           "t_start": t_start, "t_toggled": t_toggled, "t_done": t_done,
                           "gap_blocked": CTL.gap_blocked.is_set()})
        with (self.out / "progress.log").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(CTL.cycles[-1]) + "\n")
        time.sleep(0.3)

    def collect(self) -> None:
        count = self.evaluate("window.__a10.drains.length")
        drains = []
        for start in range(0, count, 500):
            drains.extend(self.evaluate(f"window.__a10.drains.slice({start}, {start + 500})"))
        frames = self.evaluate("window.__a10.frames")
        dom = self.evaluate("window.__a10.dom")
        meta = self.evaluate("(() => ({visibility: document.visibilityState, focus: document.hasFocus(),"
                             " ua: navigator.userAgent, dpr: window.devicePixelRatio,"
                             " w: innerWidth, h: innerHeight}))()")
        (self.out / "js_log.json").write_text(json.dumps(
            {"drains": drains, "frames": frames, "dom": dom, "meta": meta}), encoding="utf-8")

    def finish(self) -> None:
        (self.out / "py_log.json").write_text(json.dumps({
            "task_b": CTL.task_b, "session_b": CTL.session_b,
            "offers": CTL.offers, "drains": CTL.drains, "recovers": CTL.recovers,
            "cycles": CTL.cycles, "driver_error": self.error, "offer_errors": CTL.offer_errors,
        }), encoding="utf-8")
        self.scans.release.set()
        (self.out / "done.flag").write_text("done", encoding="utf-8")
        # Leave the process; the private-desktop launcher's kill-on-close Job reaps WebView2.
        time.sleep(0.5)
        os._exit(0 if self.error is None else 3)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", required=True, type=Path)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--natural", type=int, default=150)
    parser.add_argument("--forced", type=int, default=60)
    parser.add_argument("--loaded", type=int, default=0)
    parser.add_argument("--forced-loaded", type=int, default=0)
    parser.add_argument("--busy-threads", type=int, default=2)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    import faulthandler
    global _FH
    _FH = (args.out / 'stacks.log').open('w', encoding='utf-8')
    faulthandler.dump_traceback_later(120, repeat=True, file=_FH)
    install_patches()

    from namisync.interfaces.web import host
    from namisync.interfaces.web.host import DesktopInstanceIdentity
    from namisync.interfaces.web.paths import AppPaths

    scans = Scans(args.source)
    original = host._configure_window_appearance
    holder: dict = {}

    def extension(_document, registry):
        scans.bind(registry)
        return {}

    def configure(window, *a, **k):
        controller = original(window, *a, **k)
        driver = Driver(window, scans, args.out, args)
        holder["driver"] = driver
        on_background_page_loaded(window, driver.retained, driver.begin,
                                  lambda error: (args.out / "startup_error.txt").write_text(repr(error)))
        return controller

    token = os.urandom(8).hex()
    try:
        with ExitStack() as stack:
            stack.enter_context(headed_command_extension(host, extension))
            stack.enter_context(patch.object(host, "_configure_window_appearance", configure))
            code = host.run_desktop(
                AppPaths.from_root(args.data_dir),
                DesktopInstanceIdentity(rf"Local\NamiSync.A10.{token}", f"NamiSync A10 {token}"),
                startup_error=lambda message: (args.out / "startup_error.txt").write_text(str(message)),
            )
    finally:
        scans.release.set()
    return code


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except BaseException:
        out = Path(sys.argv[sys.argv.index("--out") + 1]) if "--out" in sys.argv else Path(".")
        (out / "child_error.txt").write_text(traceback.format_exc(), encoding="utf-8")
        raise
