"""A9 capacity driver: launch capacity_child in a kill-on-close Job, sample it, drive CDP.

Release resource method: resources.read_process every 1 s over every Job
member except the launch wrapper, plus per-process thread counts; statistic
windows are hands-off (no CDP traffic) and summarized as medians.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import shutil
import statistics
import sys
import threading
import time
import uuid
from ctypes import wintypes
from pathlib import Path

WORKTREE = Path(__file__).resolve().parents[3]
BUILD = WORKTREE / "build" / "a9-capacity"
PYTHON = Path(r"F:\GitHubRepositories\NamiSync\.venv\Scripts\python.exe")
sys.path.insert(0, str(WORKTREE))

from tools.performance import _cdp  # noqa: E402
from tools.performance.resources import read_process  # noqa: E402
from tools.performance.bridge_event import _process_metadata  # noqa: E402
from _headed_native import (  # noqa: E402  (path inserted by tools.performance.resources)
    _find_window, clean_child_environment, close_window, scenario_deadline, start_headed_process,
)


class _ThreadEntry(ctypes.Structure):
    _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ThreadID", wintypes.DWORD),
                ("th32OwnerProcessID", wintypes.DWORD), ("tpBasePri", ctypes.c_long),
                ("tpDeltaPri", ctypes.c_long), ("dwFlags", wintypes.DWORD)]


_K = ctypes.WinDLL("kernel32", use_last_error=True)
_K.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
_K.CreateToolhelp32Snapshot.argtypes = (wintypes.DWORD, wintypes.DWORD)
_K.Thread32First.argtypes = (wintypes.HANDLE, ctypes.POINTER(_ThreadEntry))
_K.Thread32Next.argtypes = (wintypes.HANDLE, ctypes.POINTER(_ThreadEntry))
_K.CloseHandle.argtypes = (wintypes.HANDLE,)


def thread_counts(pids: set[int]) -> dict[int, int]:
    snap = _K.CreateToolhelp32Snapshot(0x4, 0)
    counts = dict.fromkeys(pids, 0)
    try:
        entry = _ThreadEntry()
        entry.dwSize = ctypes.sizeof(entry)
        ok = _K.Thread32First(snap, ctypes.byref(entry))
        while ok:
            if entry.th32OwnerProcessID in counts:
                counts[entry.th32OwnerProcessID] += 1
            ok = _K.Thread32Next(snap, ctypes.byref(entry))
    finally:
        _K.CloseHandle(snap)
    return counts


class Run:
    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        self.dir = BUILD / "runs" / args.name
        self.dir.mkdir(parents=True)
        self.evidence = self.dir / "evidence"
        self.data = self.dir / "data"
        self.fixtures = self.dir / "fixtures"
        for path in (self.evidence, self.data, self.fixtures / "tiny-source", self.dir / "appdata" / "local",
                     self.dir / "appdata" / "roaming"):
            path.mkdir(parents=True)
        (self.fixtures / "tiny-source" / "one.txt").write_bytes(b"capacity\r\n")
        self.events = (self.dir / "events.jsonl").open("x", encoding="utf-8")
        self.samples = (self.dir / "samples.jsonl").open("x", encoding="utf-8")
        self.phase = "launch"
        self.roles: dict[tuple[int, int], str] = {}
        self.stop = threading.Event()
        self.started = time.perf_counter()
        self.session = None
        self.process = None
        self.failure = None

    def t(self) -> float:
        return round(time.perf_counter() - self.started, 3)

    def event(self, kind: str, **extra: object) -> None:
        record = {"t": self.t(), "kind": kind, "phase": self.phase, **extra}
        self.events.write(json.dumps(record) + "\n")
        self.events.flush()
        print(json.dumps(record)[:400], flush=True)

    def set_phase(self, phase: str) -> None:
        self.phase = phase
        self.event("phase")

    def _sample(self) -> None:
        began = time.perf_counter()
        pids = set(self.process.process_ids()) - {self.process.pid}
        threads = thread_counts(pids)
        procs = []
        for pid in sorted(pids):
            info = read_process(pid)
            if info is None:
                continue
            key = (pid, info["created"])
            if key not in self.roles:
                meta = _process_metadata(pid, root_process_id=-1)
                if meta is None:
                    continue
                # The venv python.exe is a redirector that spawns the base host; the
                # summary takes the larger python as host and the other as launcher.
                self.roles[key] = "python" if meta["image_name"].casefold() == "python.exe" else meta["command_role"]
            procs.append({"pid": pid, "role": self.roles[key], "threads": threads.get(pid, 0), **info})
        self.samples.write(json.dumps({"t": round(began - self.started, 3), "phase": self.phase,
                                       "private": sum(p["private"] for p in procs), "procs": procs}) + "\n")
        self.samples.flush()

    def _sampler(self) -> None:
        deadline = time.perf_counter()
        while not self.stop.is_set():
            try:
                self._sample()
            except Exception as error:
                self.failure = f"sampler: {type(error).__name__}: {error}"
            deadline += 1.0
            self.stop.wait(max(0.0, deadline - time.perf_counter()))

    def launch(self) -> None:
        env = clean_child_environment()
        env.pop("PYTHONHOME", None)
        env["PYTHONPATH"] = str(BUILD / f"src-{self.args.src}")
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = "--disable-features=ElasticOverscroll --remote-debugging-port=0"
        env["LOCALAPPDATA"] = str(self.dir / "appdata" / "local")
        env["APPDATA"] = str(self.dir / "appdata" / "roaming")
        token = uuid.uuid4().hex
        self.title = f"NamiSync Capacity {token}"
        command = [PYTHON, Path(__file__).with_name("capacity_child.py"), "--data-dir", self.data,
                   "--evidence", self.evidence, "--fixtures", self.fixtures,
                   "--mutex", rf"Local\NamiSync.Capacity.{token}", "--title", self.title,
                   "--tasks", str(self.args.tasks), "--state", self.args.state, "--ceiling", str(self.args.ceiling)]
        if self.args.running_source:
            command += ["--running-source", self.args.running_source]
        self.log = (self.dir / "child.log").open("xb")
        self.process = start_headed_process(command, cwd=Path(__file__).parent, environment=env,
                                            deadline=scenario_deadline(4 * 3600), stdout=self.log, stderr=self.log)
        self.thread = threading.Thread(target=self._sampler, daemon=True)
        self.thread.start()
        self.event("launched", args={k: str(v) for k, v in vars(self.args).items()})
        self.session, endpoint = _cdp.connect_page(self.data, self.process.process_ids, timeout=3600)
        self.event("devtools", **endpoint)
        self.session.call("Performance.enable")
        self.wait_for(lambda: self.js("!!document.querySelector('.nami-task-rail')"), 90, "rail")
        self.event("ready", identity=json.loads((self.evidence / "identity.json").read_text()))

    def check(self) -> None:
        if self.failure:
            raise RuntimeError(self.failure)
        if self.process.poll() is not None:
            raise RuntimeError(f"child exited {self.process.poll()}")
        failure = self.evidence / "populate-failure.json"
        if failure.exists():
            raise RuntimeError(failure.read_text())

    def wait_for(self, predicate, timeout: float, what: str):
        end = time.perf_counter() + timeout
        while time.perf_counter() < end:
            self.check()
            value = predicate()
            if value:
                return value
            time.sleep(0.5)
        raise TimeoutError(what)

    def js(self, expression: str):
        return self.session.evaluate(expression)

    def status(self) -> dict:
        for _attempt in range(20):  # the child replaces status.json; a read can race the rename
            try:
                return json.loads((self.evidence / "status.json").read_text(encoding="utf-8"))
            except FileNotFoundError:
                return {}
            except (PermissionError, json.JSONDecodeError):
                time.sleep(0.05)
        return {}

    def idle(self, name: str, seconds: float) -> None:
        self.set_phase(name)
        start = self.t()
        end = time.perf_counter() + seconds
        while time.perf_counter() < end:
            self.check()
            time.sleep(0.25)
        self.event("window", name=name, start=start, end=self.t())

    def metrics(self, label: str) -> dict:
        values = {m["name"]: m["value"] for m in self.session.call("Performance.getMetrics")["metrics"]}
        self.event("metrics", label=label, metrics=values)
        return values

    def rail(self) -> dict:
        return self.js("""(() => {
          const cards = [...document.querySelectorAll('.nami-task-rail__items .nami-task-card[data-task-label]')];
          const count = (xs) => xs.reduce((m, x) => (m[x] = (m[x] ?? 0) + 1, m), {});
          return {cards: cards.length, status: count(cards.map(c => c.dataset.status)),
                  headline: count(cards.map(c => c.dataset.headlineStatus)),
                  details: count(cards.map(c => c.querySelector('.nami-task-card__status')?.textContent ?? '')),
                  retryVisible: document.querySelectorAll('.nami-task-rail__retry:not([hidden])').length,
                  messages: [...new Set([...document.querySelectorAll('[role="alert"], [role="status"], [aria-live]')]
                    .filter(e => e.offsetParent !== null).map(e => e.textContent.trim()).filter(Boolean))].slice(0, 12)};
        })()""")

    def handle_census(self, label: str) -> dict:
        from handles import census
        pids = set(self.process.process_ids()) - {self.process.pid}
        roles = {pid: role for (pid, _created), role in self.roles.items()}
        counts = census(pids)
        out = {f"{roles.get(pid, '?')}:{pid}": types for pid, types in counts.items() if types}
        self.event("handles", label=label, census=out)
        return out

    def flush_calls(self, label: str) -> None:
        request = self.evidence / "flush-request"
        request.write_text("1")
        self.wait_for(lambda: not request.exists(), 30, "calls flush")
        shutil.copyfile(self.evidence / "calls.json", self.dir / f"calls-{label}.json")

    def close(self) -> dict:
        self.set_phase("close")
        (self.evidence / "release").write_text("1")
        if self.session is not None:
            self.session.close()
        handle = _find_window(self.title, frozenset(), process_ids=self.process.process_ids() - {self.process.pid})
        result = {"window_found": bool(handle)}
        if handle:
            close_window(handle)
        end = time.perf_counter() + 180
        while self.process.poll() is None and time.perf_counter() < end:
            time.sleep(0.2)
        grace = time.perf_counter() + 15
        while self.process.process_ids() - {self.process.pid} and time.perf_counter() < grace:
            time.sleep(0.2)
        result["exit_code"] = self.process.poll()
        result["remaining_pids"] = sorted(self.process.process_ids() - {self.process.pid})
        self.stop.set()
        self.thread.join(10)
        self.process.close_job()
        self.event("closed", **result)
        self.events.close()
        self.samples.close()
        self.log.close()
        return result


_BUTTON = ("(text) => [...document.querySelectorAll('button')].find(b => b.textContent.trim() === text"
           " && !b.hidden && b.offsetParent !== null)")


def click(run: Run, element_js: str, what: str) -> None:
    point = run.js(f"""(() => {{ const el = {element_js};
        if (!el || el.disabled || el.hidden) return null;
        el.scrollIntoView({{block: 'center', inline: 'center'}});
        const r = el.getBoundingClientRect();
        return r.width && r.height ? [r.left + r.width / 2, r.top + r.height / 2] : null; }})()""")
    if point is None:
        raise RuntimeError(f"cannot click {what}")
    for kind in ("mouseMoved", "mousePressed", "mouseReleased"):
        run.session.call("Input.dispatchMouseEvent", type=kind, x=point[0], y=point[1], button="left", clickCount=1)
    run.event("click", target=what)


_PROBE_INSTALL = """(() => {
  window.__cap = {long: [], frames: [], stop: false};
  new PerformanceObserver((list) => { for (const e of list.getEntries()) window.__cap.long.push([e.startTime, e.duration]); })
    .observe({type: 'longtask', buffered: false});
  let last = performance.now();
  const loop = (now) => { window.__cap.frames.push(now - last); last = now; if (!window.__cap.stop) requestAnimationFrame(loop); };
  requestAnimationFrame(loop);
  return true;
})()"""

_PROBE_READ = """(() => { window.__cap.stop = true; const f = window.__cap.frames.slice(1).sort((a, b) => a - b);
  const q = (p) => f.length ? f[Math.min(f.length - 1, Math.floor(p * f.length))] : null;
  return {frames: f.length, p50: q(0.5), p95: q(0.95), p99: q(0.99), max: f.length ? f[f.length - 1] : null,
          over50: f.filter(x => x > 50).length, long: window.__cap.long}; })()"""


# Lazy-review check (f4080f5c onward): unread completed plans are the designed state of every
# unselected card, so the check counts what each card claims rather than "not loaded".
_PROMPT = "Select the task to review the plan."
_CARDS = """(() => [...document.querySelectorAll('.nami-task-rail__items .nami-task-card[data-task-label]')]
  .map(c => ({label: c.dataset.taskLabel, status: c.dataset.status, current: c.getAttribute('aria-current') === 'page',
              title: c.querySelector('.nami-task-card__title')?.textContent ?? '',
              detail: c.querySelector('.nami-task-card__status')?.textContent ?? ''})))()"""


def lazy_check(run: Run) -> dict:
    cards = run.js(_CARDS)
    loaded = [c for c in cards if c["detail"].endswith("required.") or c["detail"] == "Plan is empty."]
    prompt = [c for c in cards if c["title"] == "Plan ready" and c["status"] == "plan" and c["detail"] == _PROMPT]
    completed = [c for c in cards if c["detail"] == "Completed." or c["title"] == "Completed"]
    return {"cards": len(cards), "loaded": len(loaded), "loaded_labels": [c["label"] for c in loaded][:8],
            "plan_ready_prompt": len(prompt), "completed_false": len(completed),
            "completed_labels": [c["label"] for c in completed][:8],
            "current": [c["label"] for c in cards if c["current"]],
            "current_loaded": [c["label"] for c in loaded if c["current"]],
            "other": len(cards) - len(loaded) - len(prompt)}


def review_calls(calls: dict) -> dict:
    by = calls["by_command_code"]
    return {"open_plan_view": sum(v for k, v in by.items() if k.startswith("open_plan_view:")),
            "get_plan_window": sum(v for k, v in by.items() if k.startswith("get_plan_window:"))}


_PLAN_AGAIN = ("[...document.querySelectorAll('button')].find(b => (b.textContent.trim() === 'Plan again'"
               " || b.getAttribute('aria-label') === 'Plan again') && !b.hidden && !b.disabled && b.offsetParent !== null)")
_PLAN_AGAIN_DIAG = """(() => [...document.querySelectorAll('button')].filter(b => b.textContent.trim() === 'Plan again'
  || (b.getAttribute('aria-label') ?? '').includes('Plan again') || b.dataset.action === 'plan-again')
  .map(b => ({text: b.textContent.trim(), aria: b.getAttribute('aria-label'), hidden: b.hidden, disabled: b.disabled,
              visible: b.offsetParent !== null, cls: b.className})))()"""


def settle_calls(run: Run, quiet: float = 5.0, timeout: float = 120.0) -> float:
    began = time.perf_counter()
    stable_since, last = time.perf_counter(), -1
    while time.perf_counter() - began < timeout:
        run.check()
        calls = run.status().get("calls")
        if calls != last:
            last, stable_since = calls, time.perf_counter()
        elif time.perf_counter() - stable_since >= quiet:
            break
        time.sleep(0.25)
    return round(time.perf_counter() - began - quiet, 2)


def calls_since(run: Run, label: str, since: float) -> dict:
    run.flush_calls(label)
    calls = [c for c in json.loads((run.dir / f"calls-{label}.json").read_text()) if c["s"] >= since]
    by: dict[str, int] = {}
    for c in calls:
        key = f"{c['c']}:{c['code']}"
        by[key] = by.get(key, 0) + 1
    return {"calls": len(calls), "busy": sum(1 for c in calls if c["code"] == "bridge_busy"),
            "by_command_code": dict(sorted(by.items(), key=lambda kv: -kv[1]))}


def busy_attribution(calls: list[dict]) -> dict:
    """bridge_busy by command; a refused next_events is re-issued when the same task polled earlier."""
    by: dict[str, int] = {}
    first = reissued = unknown = 0
    seen_before: dict[str, float] = {}
    for c in sorted(calls, key=lambda c: c["s"]):
        if c["code"] == "bridge_busy":
            by[c["c"]] = by.get(c["c"], 0) + 1
            if c["c"] == "next_events":
                if c.get("task") is None:
                    unknown += 1
                elif c["task"] in seen_before:
                    reissued += 1
                else:
                    first += 1
        if c["c"] == "next_events" and c.get("task") is not None:
            seen_before.setdefault(c["task"], c["s"])
    return {"busy_by_command": by, "next_events_busy_reissued": reissued, "next_events_busy_first_poll": first,
            "next_events_busy_unattributed": unknown,
            "busy_other_commands": sum(v for k, v in by.items() if k != "next_events")}


def m5_followups(run: Run) -> dict:
    """Lazy adoption check, then one selection and Plan-again rounds with their call counts."""
    adopt = calls_since(run, "m5-adopt", 0)
    out: dict = {"adopt_calls": {**adopt, **review_calls(adopt)}, "adopt_check": lazy_check(run),
                 "plan_views_after_adopt": run.status().get("plan_views")}
    run.event("m5-adopt", **out)
    # 1. Selecting an unread card loads that task's review, and only that one.
    labels = [c["label"] for c in run.js(_CARDS) if c["detail"] == _PROMPT]
    if labels:
        label = labels[len(labels) // 2]
        card = f"document.querySelector('.nami-task-card[data-task-label=\"{label}\"]')"
        since = run.status().get("t", 0)
        run.set_phase("m5-select")
        click(run, card, label)
        settle_calls(run)
        selected = calls_since(run, "m5-select", since)
        out["select_one"] = {"label": label, **selected, **review_calls(selected),
                             "card_text": run.js(f"{card}?.querySelector('.nami-task-card__status')?.textContent"),
                             "check_after": lazy_check(run), "status": run.status()}
        run.event("m5-select", **{k: v for k, v in out["select_one"].items() if k != "status"})
    # 2. Plan again on the selected task; its trailing refreshTasks must not reload unread reviews.
    rounds = []
    for index in range(run.args.m5_rounds):
        since = run.status().get("t", 0)
        run.set_phase(f"m5-retry-{index}")
        try:
            run.wait_for(lambda: run.js(f"!!({_PLAN_AGAIN})"), 30, "Plan again enabled")
            click(run, _PLAN_AGAIN, "Plan again")
        except (RuntimeError, TimeoutError) as error:
            rounds.append({"error": str(error), "buttons": run.js(_PLAN_AGAIN_DIAG)})
            break
        settled = settle_calls(run)
        replanned = calls_since(run, f"m5-retry-{index}", since)
        rounds.append({"settle_seconds": settled, **replanned, **review_calls(replanned),
                       "check_after": lazy_check(run), "rail": run.rail(), "status": run.status()})
        run.event("m5-round", **{k: v for k, v in rounds[-1].items() if k != "rail"})
    out["retry_rounds"] = rounds
    time.sleep(10)
    out["handles_after"] = run.handle_census("m5-after")
    out["status_after"] = run.status()
    return out


def scenario(run: Run) -> dict:
    args = run.args
    result: dict = {}
    run.launch()
    t_reload = run.t()  # the document loads after backend population; adoption starts now
    populated = json.loads((run.evidence / "populated.json").read_text())
    result["populated"] = {k: v for k, v in populated.items() if k != "per_task_seconds"}
    per = populated.get("per_task_seconds") or []
    if per:
        result["populated"]["per_task_median"] = statistics.median(per)
    run.event("populated", **result["populated"])
    calls_before = 0
    run.set_phase("adopt")
    # Settle: expected cards present and no new bridge calls for 5 s (long polls may stay in flight).
    stable_since, last_calls = time.perf_counter(), -1
    deadline = time.perf_counter() + args.settle_timeout
    while time.perf_counter() < deadline:
        run.check()
        status = run.status()
        cards = run.js("document.querySelectorAll('.nami-task-rail__items .nami-task-card[data-task-label]').length")
        if status.get("calls") != last_calls:
            last_calls, stable_since = status.get("calls"), time.perf_counter()
        if cards == status.get("tasks") and time.perf_counter() - stable_since >= 5:
            break
        time.sleep(0.5)
    else:
        result["settle_timeout"] = True
    result["settle_seconds"] = round(run.t() - t_reload - 5, 3)
    result["rail_after_reload"] = run.rail()
    result["status_after_reload"] = run.status()
    result["calls_reload"] = (result["status_after_reload"].get("calls", 0) - calls_before)
    run.event("settled", **{k: result[k] for k in ("settle_seconds", "rail_after_reload", "calls_reload")})
    run.flush_calls("after-adopt")
    run.idle("settled", args.window)
    result["metrics_settled"] = run.metrics("settled")
    result["rail_settled"] = run.rail()
    result["status_settled"] = run.status()
    if args.state != "live":
        result["lazy_check_settled"] = lazy_check(run)
    try:
        result["handles_settled"] = run.handle_census("settled")
    except Exception as error:  # diagnostic only; never fails the run
        result["handles_settled"] = {"error": f"{type(error).__name__}: {error}"}

    if args.m5:
        result["m5"] = m5_followups(run)

    if args.m3:
        label = f"Task {run.status().get('tasks')}"
        card = f"document.querySelector('.nami-task-card[data-task-label=\"{label}\"]')"
        run.set_phase("m3-select")
        click(run, card, label)
        execute = f"({_BUTTON})('Execute')"
        run.wait_for(lambda: run.js(f"(() => {{ const b = {execute}; return !!b && !b.disabled; }})()"), 120,
                     "Execute enabled")
        click(run, execute, "Execute")
        run.wait_for(lambda: run.js(f"{card}?.dataset.status") not in ("plan", None), 60, "execution running")
        run.event("execution-status", status=run.js(f"{card}?.dataset.status"))
        time.sleep(args.m3_warmup)
        run.set_phase("m3-window")
        run.js(_PROBE_INSTALL)
        before = run.metrics("m3-before")
        calls0 = run.status().get("calls", 0)
        run.idle("m3-window", args.m3_window)
        after = run.metrics("m3-after")
        probe = run.js(_PROBE_READ)
        still = run.js(f"{card}?.dataset.status")
        calls1 = run.status().get("calls", 0)
        delta = {k: round(after[k] - before[k], 4) for k in after if k in before}
        long = probe.pop("long")
        result["m3"] = {"delta": delta, "frames": probe, "long_tasks": len(long),
                        "long_task_ms": round(sum(d for _s, d in long), 1),
                        "long_task_max_ms": round(max((d for _s, d in long), default=0), 1),
                        "status_end": still, "bridge_calls": calls1 - calls0}
        run.event("m3", **result["m3"])
        run.flush_calls("m3")

    if args.state == "live":
        run.set_phase("live-observe")
        result["live_before_observe"] = run.status()
        run.idle("live-observe", args.live_observe)
        result["live_after_observe"] = run.status()
        result["rail_live"] = run.rail()
        run.flush_calls("live-observe")
        # User-command probe while polls hold the handler slots: select three cards.
        run.set_phase("live-probe")
        since = run.status().get("t", 0)
        total = run.status().get("tasks") or 1
        labels = [f"Task {k}" for k in sorted({2, max(2, total // 2), total})]
        for label in labels:
            click(run, f"document.querySelector('.nami-task-card[data-task-label=\"{label}\"]')", label)
            time.sleep(2)
        time.sleep(3)
        result["live_probe"] = {"labels": labels, **calls_since(run, "live-probe", since), "rail": run.rail(),
                                "setup_text": run.js("document.querySelector('.nami-setup')?.innerText?.slice(0, 400)")}
        run.event("live-probe", **{k: v for k, v in result["live_probe"].items() if k != "rail"})
        run.set_phase("live-drain")
        key0 = run.status().get("key_reads", 0)
        t0 = run.t()
        (run.evidence / "release").write_text("1")
        run.wait_for(lambda: run.status().get("live_sessions") == 0, 1800, "live sessions drained")
        drained = run.status()
        result["live_drain"] = {"seconds": round(run.t() - t0, 2), "key_reads": drained["key_reads"] - key0,
                                "key_reads_total": drained["key_reads"],
                                "key_read_seconds_total": drained["key_read_seconds"]}
        run.event("live-drain", **result["live_drain"])
        time.sleep(5)
        result["rail_after_drain"] = run.rail()
        run.flush_calls("live-drain")
        result["busy_attribution"] = busy_attribution(json.loads((run.dir / "calls-live-drain.json").read_text()))
        run.event("busy-attribution", **result["busy_attribution"])
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--name", required=True)
    parser.add_argument("--src", choices=("head", "n256", "f3b05d38"), required=True)
    parser.add_argument("--tasks", type=int, required=True)
    parser.add_argument("--state", choices=("planned", "executed", "live"), default="planned")
    parser.add_argument("--ceiling", type=int, default=0)
    parser.add_argument("--window", type=float, default=30.0)
    parser.add_argument("--settle-timeout", type=float, default=300.0)
    parser.add_argument("--running-source", default=None)
    parser.add_argument("--m3", action="store_true")
    parser.add_argument("--m5", action="store_true")
    parser.add_argument("--m5-rounds", type=int, default=2)
    parser.add_argument("--live-observe", type=float, default=60.0)
    parser.add_argument("--m3-warmup", type=float, default=3.0)
    parser.add_argument("--m3-window", type=float, default=20.0)
    args = parser.parse_args()
    run = Run(args)
    result: dict = {"name": args.name, "complete": False}
    try:
        result.update(scenario(run))
        result["complete"] = True
    except Exception as error:
        result["error"] = f"{type(error).__name__}: {error}"
        try:
            run.event("failure", error=result["error"])
            if run.session is not None:
                result["rail_at_failure"] = run.rail()
        except Exception:
            pass
    finally:
        if run.process is not None:
            result["close"] = run.close()
    (run.dir / "result.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(json.dumps({"run": args.name, "complete": result["complete"], "error": result.get("error")}))
    return 0 if result["complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
