"""Native scan -> plan -> review-preflight; execution collaborators refuse."""
import argparse
import hashlib
import json
import os
import time
import uuid
from collections import Counter
from pathlib import Path

import probe
from namisync.core.events import PhaseChanged
from namisync.core.planning import MappingSnapshot, SyncOptions
from namisync.core.session import RunContext
from namisync.modules.executor import ExecutorPolicies
from namisync.modules.planner import plan
from namisync.modules.preflight import LocalObservationFileSystem, observe, preflight
from namisync.modules.scanner import WalkingScanner
from namisync.workflows.models import PlanRequest
from namisync.workflows.sync import SyncDependencies, run_plan
import namisync.workflows.sync as sync

HERE = Path(__file__).resolve().parent
p = argparse.ArgumentParser()
p.add_argument('--n', type=int, required=True)
p.add_argument('--repeats', type=int, default=3)
p.add_argument('--geometry', default='random')
p.add_argument('--label', required=True)
a = p.parse_args()
base = HERE/'fixtures'/a.label
assert base.resolve().is_relative_to(HERE.resolve())
assert not base.exists(), 'fresh fixture required'
base.mkdir(parents=True)
manifest = []
t0 = time.perf_counter()
for side, tag, count in [('source','s',a.n),('target','t',int(a.n*.3))]:
    paths, dirs = probe.tree(count, tag, a.geometry)
    root = base/side
    root.mkdir()
    for name in sorted(dirs, key=lambda path: (path.count('\\'), path)):
        (root/name).mkdir(parents=True, exist_ok=True)
    for name in paths:
        path = root/name
        with path.open('xb') as stream:
            stream.write(b'x'*100)
        stat = path.stat()
        manifest.append((str(path.relative_to(base)), stat.st_size, stat.st_mtime_ns, stat.st_ino))
generation_s = time.perf_counter()-t0
assert not (base/'source').is_relative_to(base/'target')
assert not (base/'target').is_relative_to(base/'source')
print(f'GENERATED {a.label} in {generation_s:.3f}s', flush=True)

records = []
samples = []
def refuse(*args, **kwargs):
    raise AssertionError('execution/persistence collaborator reached during read-only plan')

def timed(name, fn):
    def wrapper(*args, **kwargs):
        wall, cpu = time.perf_counter(), time.process_time()
        try:
            value = fn(*args, **kwargs)
        finally:
            records.append({'name':name,'wall_s':time.perf_counter()-wall,'cpu_s':time.process_time()-cpu})
        if name == 'planner':
            records[-1]['operations'] = len(value.operations)
            records[-1]['counts'] = dict(Counter(op.kind.value for op in value.operations))
        return value
    return wrapper

# Instrument existing collaborators without changing their behavior.
for name in ('_adopt_scanner_result', 'snapshot_mapping_snapshot', 'adopt_plan_candidate',
             'admit_retained_plan_candidate', 'derive_execution_selection',
             'adopt_plan_observed_world','adopt_plan_verdict'):
    setattr(sync, name, timed(name, getattr(sync,name)))

for repeat in range(a.repeats):
    records.clear()
    phases = []
    artifacts = []
    def emit(event):
        if isinstance(event, PhaseChanged):
            phases.append((event.phase, time.perf_counter()))
    deps = SyncDependencies(
        scanner=timed('scanner', WalkingScanner().scan), planner=timed('planner',plan),
        correspondence=refuse, observation_fs=LocalObservationFileSystem(),
        observer=timed('observer',observe), preflight=timed('preflight',preflight),
        executor=refuse, executor_policies=ExecutorPolicies(copy_backend=None), executor_fs=None,
        verifier=refuse, verifier_context=refuse, open_recording=refuse,
        save_plan=artifacts.append, save_execution_details=refuse,
        finish_existing_recording=refuse, ledger_instance=refuse, ledger_binding=refuse)
    start = time.perf_counter()
    result = run_plan(PlanRequest(uuid.uuid4().hex,str(base/'source'),str(base/'target'),SyncOptions()),
        RunContext(emit, lambda: None),deps)
    elapsed = time.perf_counter()-start
    sample = {'repeat':repeat, 'total_s':elapsed, 'calls':list(records),
        'phases':[(name,stamp-start) for name,stamp in phases],
        'status':result.status.value,'review_fact_limit':repr(result.review_fact_limit)}
    if result.status.value == 'completed':
        assert len(artifacts)==1
        artifact = artifacts[0]
        assert artifact.source_scan.complete and artifact.target_scan.complete
        assert len(artifact.source_scan.files)==a.n
        assert len(artifact.target_scan.files)==int(a.n*.3)
        sample.update(operations=len(artifact.plan.operations),
            counts=dict(Counter(op.kind.value for op in artifact.plan.operations)),
            fingerprint=artifact.plan.fingerprint,
            source_profile=repr(artifact.source_scan.profile),
            verdict_ok=artifact.verdict.ok, refusals=len(artifact.verdict.refusals))
        del artifact
    else:
        assert result.status.value == 'refused' and not artifacts, result
    samples.append(sample)
    print(json.dumps(sample),flush=True)
    del artifacts, deps

after = []
for root, dirs, files in os.walk(base):
    for name in files:
        path = Path(root)/name
        stat = path.stat()
        after.append((str(path.relative_to(base)),stat.st_size,stat.st_mtime_ns,stat.st_ino))
assert sorted(after)==sorted(manifest), 'fixture changed during planning'
receipt = {'args':vars(a),'generation_s':generation_s,'samples':samples,
    'manifest_sha256':hashlib.sha256(json.dumps(sorted(manifest)).encode()).hexdigest(),
    'fixture_unchanged':True,'fixture_files':len(manifest),
    'producer_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    'python':probe.sys.version,'revision':probe.subprocess.check_output(['git','rev-parse','HEAD'],cwd=probe.REPO,text=True).strip()}
(HERE/'results'/f'{a.label}.json').write_text(json.dumps(receipt,indent=2),encoding='utf-8')
