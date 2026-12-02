"""A9 capacity child: one headed host whose registry is populated from the backend.

Runs under PYTHONPATH pointing at a disposable package copy (src-head or
src-n256). Harness-only instrumentation: bridge dispatch log, handler
high-water, key-reader count, optional handler ceiling. No product file is
changed by this script; patches are in-process on the disposable copy.
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
import time
import uuid
from contextlib import ExitStack
from dataclasses import replace
from pathlib import Path

WORKTREE = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(WORKTREE / "tests" / "interfaces" / "web"))

from _startup_test_support import headed_command_extension  # noqa: E402


def _hex() -> str:
    return uuid.uuid4().hex


class Recorder:
    def __init__(self, evidence: Path) -> None:
        self.evidence = evidence
        self.lock = threading.Lock()
        self.calls: list[dict] = []
        self.inflight = 0
        self.inflight_high = 0
        self.admitted_high = 0
        self.busy = 0
        self.key_reads = 0
        self.key_read_seconds = 0.0
        self.t0 = time.perf_counter()
        self.bridge = None
        self.registry = None
        self.gate_open = False
        self.stop = threading.Event()

    def t(self) -> float:
        return round(time.perf_counter() - self.t0, 4)

    def status(self, **extra: object) -> None:
        with self.lock:
            data = {"t": self.t(), "calls": len(self.calls), "inflight": self.inflight,
                    "inflight_high": self.inflight_high, "admitted_high": self.admitted_high,
                    "admitted_now": getattr(self.bridge, "_admitted", None), "busy": self.busy,
                    "key_reads": self.key_reads, "key_read_seconds": round(self.key_read_seconds, 4),
                    "tasks": None if self.registry is None else len(self.registry._tasks),
                    "live_sessions": None if self.registry is None else sum(
                        1 for task in list(self.registry._tasks.values())
                        if task.session_id is not None and task.terminal_record is None),
                    "plan_views": None if self.registry is None else len(self.registry._plan_views),
                    "gate_open": self.gate_open, **extra}
        tmp = self.evidence / "status.tmp"
        tmp.write_text(json.dumps(data), encoding="utf-8")
        tmp.replace(self.evidence / "status.json")

    def flush_calls(self) -> None:
        with self.lock:
            calls = list(self.calls)
        (self.evidence / "calls.json").write_text(json.dumps(calls), encoding="utf-8")


def instrument(recorder: Recorder, ceiling: int) -> None:
    from namisync.interfaces.web import bridge as bridge_module
    from namisync.interfaces import service as service_module

    if ceiling:
        bridge_module._MAX_ADMITTED_HANDLERS = ceiling
    cls = bridge_module.BridgeDispatcher
    original_dispatch = cls._dispatch
    original_reserve = cls._reserve_handler

    def reserve(self, *args, **kwargs):
        result = original_reserve(self, *args, **kwargs)
        with recorder.lock:
            recorder.bridge = self
            if result is None:
                recorder.admitted_high = max(recorder.admitted_high, self._admitted)
            elif result == "bridge_busy":
                recorder.busy += 1
        return result

    def dispatch(self, command_json, **kwargs):
        task_id = None
        try:
            parsed = json.loads(command_json)
            command = parsed.get("command")
            # Harness attribution only: the task a command names, wherever the envelope puts it.
            for value in (parsed, *(v for v in parsed.values() if isinstance(v, dict))):
                if isinstance(value.get("task_id"), str):
                    task_id = value["task_id"]
                    break
        except Exception:
            command = None
        start = recorder.t()
        with recorder.lock:
            recorder.inflight += 1
            recorder.inflight_high = max(recorder.inflight_high, recorder.inflight)
        response = None
        try:
            response = original_dispatch(self, command_json, **kwargs)
            return response
        finally:
            end = recorder.t()
            if type(response) is dict:
                code = None if response.get("ok") else (response.get("error") or {}).get("code")
            else:
                code = type(response).__name__
            with recorder.lock:
                recorder.inflight -= 1
                recorder.calls.append({"c": command, "s": start, "e": end, "code": code, "task": task_id})

    cls._reserve_handler = reserve
    cls._dispatch = dispatch

    original_reader = service_module.read_disk_scheduling_keys

    def counted_reader(checkpoint):
        began = time.perf_counter()
        try:
            return original_reader(checkpoint)
        finally:
            with recorder.lock:
                recorder.key_reads += 1
                recorder.key_read_seconds += time.perf_counter() - began

    service_module.read_disk_scheduling_keys = counted_reader


class Populator:
    def __init__(self, args: argparse.Namespace, recorder: Recorder) -> None:
        self.args = args
        self.recorder = recorder
        self.registry = None
        self.gate = threading.Event()
        self.gate_entered = threading.Event()
        self.report: dict = {}

    def bind(self, registry: object) -> None:
        self.registry = registry
        self.recorder.registry = registry
        if self.args.state == "live":
            runtime = registry._lifecycle._runtime
            original = runtime._inventory_deps
            calls = {"n": 0}
            lock = threading.Lock()

            def gated_scan(*a, **k):
                with lock:
                    calls["n"] += 1
                self.gate_entered.set()
                if not self.gate.wait(600):
                    raise RuntimeError("capacity gate timed out")
                return original.scanner(*a, **k)

            runtime._inventory_deps = replace(original, scanner=gated_scan)
            self.scan_calls = calls
        # Populate before the document loads: the host refuses page reloads, so the
        # renderer adopts every task through its one initial refreshTasks.
        self._run()
        threading.Thread(target=self._await_release, name="capacity-release", daemon=True).start()

    def _await_release(self) -> None:
        while not (self.recorder.evidence / "release").exists():
            time.sleep(0.2)
        self.recorder.status()
        self.recorder.gate_open = True
        self.gate.set()

    def _drain_record(self, task_id: str, session_id: str) -> None:
        deadline = time.monotonic() + 600
        while time.monotonic() < deadline:
            batch = self.registry.drain(task_id, session_id, _hex(), replay_from=None)
            if any(update.update_type == "record" for update in batch.updates):
                return
        raise RuntimeError("terminal record not drained")

    def _run(self) -> None:
        from namisync.workflows import LocationCandidate

        evidence = self.recorder.evidence
        try:
            registry = self.registry
            fixtures = Path(self.args.fixtures)
            source = fixtures / "tiny-source"
            options = replace(registry.read_setup_options(), verify_after_execute=False)
            began = time.perf_counter()
            per_task = []
            for index in range(self.args.tasks):
                t0 = time.perf_counter()
                shell = registry.create_task_shell(_hex())
                if self.args.state == "live":
                    folder = fixtures / "live" / f"f{index:04}"
                    folder.mkdir(parents=True, exist_ok=True)
                    (folder / "item.txt").write_bytes(b"x")
                    registry.start_setup_inventory(shell.task_id, LocationCandidate.literal(str(folder)),
                                                   command_id=_hex(), wire_intent=("cap-live", index))
                    if index == 0 and not self.gate_entered.wait(30):
                        raise RuntimeError("first gated scan did not enter")
                else:
                    target = fixtures / "targets" / f"t{index:04}"
                    target.mkdir(parents=True, exist_ok=False)
                    planned = registry.start_setup_plan(
                        shell.task_id, LocationCandidate.literal(str(source)), LocationCandidate.literal(str(target)),
                        options, command_id=_hex(), wire_intent=("cap-plan", index))
                    self._drain_record(planned.task_id, planned.session_id)
                    registry.release_terminal_session(planned.task_id, planned.session_id)
                    if self.args.state == "executed":
                        execution = registry.start_execution(
                            planned.task_id, request_id=planned.request_id, expected_revision=0,
                            destructive_acknowledged=False, command_id=_hex(), wire_intent=("cap-exec", index))
                        self._drain_record(planned.task_id, execution.session_id)
                        registry.release_terminal_session(planned.task_id, execution.session_id)
                per_task.append(round(time.perf_counter() - t0, 4))
                if index % 16 == 0:
                    self.recorder.status(populating=index + 1)
            if self.args.running_source:
                shell = registry.create_task_shell(_hex())
                target = fixtures / "targets" / "running"
                target.mkdir(parents=True, exist_ok=False)
                planned = registry.start_setup_plan(
                    shell.task_id, LocationCandidate.literal(self.args.running_source),
                    LocationCandidate.literal(str(target)),
                    replace(options, verify_after_execute=True), command_id=_hex(), wire_intent=("cap-run",))
                self._drain_record(planned.task_id, planned.session_id)
                registry.release_terminal_session(planned.task_id, planned.session_id)
                self.report["running_task_id"] = planned.task_id
            with registry._condition:
                entries = len(registry._start_responses)
                tasks = len(registry._tasks)
                inventory_entries = registry._inventory_command_count_locked()
            self.report.update({"populate_seconds": round(time.perf_counter() - began, 3),
                                "per_task_seconds": per_task, "tasks": tasks,
                                "start_response_entries": entries, "inventory_command_entries": inventory_entries})
            (evidence / "populated.json").write_text(json.dumps(self.report), encoding="utf-8")
        except BaseException as error:
            self.gate.set()
            (evidence / "populate-failure.json").write_text(
                json.dumps({"error": f"{type(error).__name__}: {error}"}), encoding="utf-8")


def status_loop(recorder: Recorder) -> None:
    request = recorder.evidence / "flush-request"
    while not recorder.stop.wait(0.5):
        try:
            if request.exists():
                recorder.flush_calls()
                request.unlink()
            recorder.status()
        except Exception:
            pass


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--fixtures", type=Path, required=True)
    parser.add_argument("--mutex", required=True)
    parser.add_argument("--title", required=True)
    parser.add_argument("--tasks", type=int, default=0)
    parser.add_argument("--state", choices=("planned", "executed", "live"), default="planned")
    parser.add_argument("--ceiling", type=int, default=0)
    parser.add_argument("--running-source", default=None)
    args = parser.parse_args()
    evidence = args.evidence
    recorder = Recorder(evidence)

    import importlib.metadata
    import namisync
    from namisync.interfaces import task_lifecycle
    from namisync.interfaces.web import bridge as bridge_module

    instrument(recorder, args.ceiling)
    (evidence / "identity.json").write_text(json.dumps({
        "executable": sys.executable, "namisync_file": namisync.__file__,
        "task_effect_capacity": task_lifecycle.TASK_EFFECT_CAPACITY,
        "handler_ceiling": bridge_module._MAX_ADMITTED_HANDLERS,
        "assets_dir": str(Path(bridge_module.__file__).with_name("assets")),
        "versions": {n: importlib.metadata.version(n) for n in ("pywebview", "pythonnet")},
        "args": {k: str(v) for k, v in vars(args).items()}}, indent=1), encoding="utf-8")

    from namisync.interfaces.web import host
    from namisync.interfaces.web.host import DesktopInstanceIdentity
    from namisync.interfaces.web.paths import AppPaths

    populator = Populator(args, recorder)

    def extension(_document, registry):
        populator.bind(registry)
        return {}

    threading.Thread(target=status_loop, args=(recorder,), daemon=True).start()
    code = 1
    try:
        with ExitStack() as stack:
            stack.enter_context(headed_command_extension(host, extension))
            code = host.run_desktop(AppPaths.from_root(args.data_dir),
                                    DesktopInstanceIdentity(args.mutex, args.title),
                                    startup_error=lambda message: (evidence / "startup-error.txt").write_text(
                                        str(message), encoding="utf-8"))
    finally:
        populator.gate.set()
        recorder.stop.set()
        recorder.flush_calls()
        (evidence / "final.json").write_text(json.dumps({"exit_code": code}), encoding="utf-8")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
