"""Run one fresh process from workflow execution through real SQLite entry."""
from collections import Counter
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
import gc
import json
import os
import sqlite3
import sys
import time
import tracemalloc

variant, mode, rows, _, path = sys.argv[1:]
rows = int(rows)
scratch = Path.cwd()
os.environ["LOCALAPPDATA"] = str(scratch)
build = Path(__file__).resolve().parent
root = build.parents[1]
source = build / "before" if variant == "A" else root
sys.path[:0] = [str(source), str(root / "tests")]
from namisync.core.execution import Commitment, ExecutionSet, validated_run_id
from namisync.core.planning import plan_fingerprint, plan_projection, selection_digest
from namisync.core.preflight import Verdict
from namisync.core.session import RunContext, PauseRequested
from namisync.workflows.runtime import LocalWorkflowRuntime
from namisync.workflows.models import ExecutionRequest, ExecuteContinuation
from tests.workflows._post_execution_fixtures import _operation, _observed_world
from _db_fixtures import NOW, plan, FakeClock

sources = {}
for module in ("core.execution", "db.recorder", "db.writer", "workflows.sync", "workflows.runtime"):
    file = Path(sys.modules["namisync." + module].__file__).resolve()
    assert file.is_relative_to(source / "namisync")
    sources[module] = sha256(file.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
operations = tuple(_operation(i, 4096) for i in range(rows))
reviewed = plan(operations)
selection = frozenset(op.op_id for op in operations)
commitment = Commitment(reviewed.fingerprint, selection_digest(selection), NOW)
xset = ExecutionSet(reviewed, selection, validated_run_id("a" * 32), commitment=commitment)
assert len(operations) == len(selection) == rows
request = ExecutionRequest(ExecuteContinuation(xset))
calls = Counter()
def count(code, offset):
    calls[code.co_name] += 1
monitor = sys.monitoring
monitor.use_tool_id(3, "opening")
monitor.register_callback(3, monitor.events.PY_START, count)
for fn in (plan_fingerprint, plan_projection):
    monitor.set_local_events(3, fn.__code__, monitor.events.PY_START)

samples = {}
ledger = scratch / "ledger.db"
runtime = LocalWorkflowRuntime(ledger, scratch / "history.db", host_key="probe", host_name="probe",
                               settings_path=scratch / "settings.json", clock=FakeClock())
world = _observed_world()
def opening(spec):
    with runtime._open_recording(spec) as recording:
        measured = (time.perf_counter_ns() - start if mode == "elapsed"
                    else tracemalloc.get_traced_memory()[1])
        if mode == "peak":
            tracemalloc.stop()
        samples[phase] = {"value": measured, "calls": dict(calls),
                          "row": recording.recorder._run_row_id}
        raise PauseRequested()
runtime._deps = replace(runtime._deps, observer=lambda *_: world,
                        preflight=lambda review, observed: Verdict(True, (), observed),
                        open_recording=opening)
ctx = RunContext(lambda body: None, lambda: None)
try:
    checkpoint = runtime.prepare_execution(request).checkpoint
    for phase in ("start", "resume"):
        invocation = runtime.open_execution(checkpoint)
        gc.collect()
        calls.clear()
        if mode == "peak":
            tracemalloc.start()
        start = time.perf_counter_ns()
        try:
            result = invocation.run(ctx)
        except PauseRequested:
            assert phase in samples
        else:
            raise RuntimeError(str(result.error))
        checkpoint = invocation.snapshot()
        with sqlite3.connect(ledger) as db:
            (row_id, receipt, ended, fingerprint, digest), = db.execute(
                "SELECT id, start_payload_hash, ended_at, plan_fingerprint, selection_digest FROM runs"
            ).fetchall()
            assert row_id == samples[phase]["row"] and ended is None
            assert fingerprint == reviewed.fingerprint and digest == commitment.selection_digest
            assert not db.execute("SELECT 1 FROM operations").fetchall()
            samples[phase]["receipt"] = receipt.hex()
        db.close()
finally:
    runtime.close()
Path(path).write_text(json.dumps(dict(variant=variant, mode=mode, rows=rows,
    pid=os.getpid(), runtime=sys.version, sources=sources, samples=samples,
    plan=reviewed.fingerprint, selection=commitment.selection_digest.hex())))
