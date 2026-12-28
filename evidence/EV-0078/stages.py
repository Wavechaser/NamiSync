"""Separate diagnostic child. Arguments match open_measure.py up to tag, then mode."""
from contextlib import ExitStack
from pathlib import Path
import sys
import json
from time import monotonic_ns
from unittest.mock import patch
from open_measure import measure, sources, tag

assert __debug__ and tag == "B"
sys.path.insert(0, str(sources))
from namisync.workflows import queued, runtime
from namisync.interfaces.service import NamiSyncService
from namisync.interfaces.web.drain import TaskRegistry

spans = {}
def observe(owner, name, *, static=False):
    original = getattr(owner, name)
    def timed(*args, **kwargs):
        start = monotonic_ns()
        result = original(*args, **kwargs)
        end = monotonic_ns()
        assert name not in spans
        spans[name] = start, end
        return result
    return patch.object(owner, name, staticmethod(timed) if static else timed)

mode = sys.argv[3]
prefixes = []
remember = queued.PackedPlans.remember
def capture(self, key, request, plan, excluded, prefix):
    prefixes.append(prefix)
    return remember(self, key, request, plan, excluded, prefix)

with ExitStack() as stack:
    stack.enter_context(patch.object(queued.PackedPlans, "remember", capture))
    for owner, names in (
        (runtime.LocalWorkflowRuntime, ["load_input"]),
        (runtime, ["decode_input"]),
        (queued, ["_execution", "Plan", "plan_fingerprint", "derive_execution_selection", "_resume"]),
        (NamiSyncService, ["_project_plan"]),
    ):
        for name in names:
            stack.enter_context(observe(owner, name))
    stack.enter_context(observe(TaskRegistry, "_plan_view", static=True))
    data = measure(mode)
assert ("_plan_view" in spans) == ("_project_plan" in spans) == (mode == "full")
assert spans["_execution"][0] < spans["Plan"][0] < spans["_resume"][0]
prefix, = prefixes
assert prefix.blocks and sum(map(len, prefix.blocks)) == prefix.size
path = Path(__file__).with_name("prefix.bin")
packed = b"".join(len(b).to_bytes(4) + b for b in prefix.blocks)
if mode == "full":
    path.write_bytes(packed)
else:
    assert packed == path.read_bytes()
start = min(t for t,_ in spans.values())
print(json.dumps(dict(mode=mode, elapsed_ns=data["elapsed_ns"],
                      spans={k:[a-start,b-start] for k,(a,b) in spans.items()})))
