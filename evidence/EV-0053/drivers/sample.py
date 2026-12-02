"""One fresh-process native scan -> plan -> review sample (M2-A9e remeasure).

Instrumented like EV-0051 drivers/native.py: run_plan with the native
scanner, planner, observer and preflight; every execution and persistence
collaborator refuses. The product is imported from --repo only.

--attribute additionally times the observation filesystem's methods, times
the review's destination length check on the reviewed plan, and runs
execution-mode observe + preflight once on that plan (read-only).
"""
import argparse
import hashlib
import json
import os
import sys
import time
import uuid
from collections import Counter
from pathlib import Path

p = argparse.ArgumentParser()
p.add_argument('--repo', required=True)
p.add_argument('--fixture', required=True)
p.add_argument('--side', required=True, choices=('base', 'candidate'))
p.add_argument('--label', required=True)
p.add_argument('--out', required=True)
p.add_argument('--source-files', type=int, required=True)
p.add_argument('--target-files', type=int, required=True)
p.add_argument('--attribute', action='store_true')
a = p.parse_args()

REPO = Path(a.repo).resolve()
sys.path.insert(0, str(REPO))
import namisync  # noqa: E402

assert Path(namisync.__file__).resolve().is_relative_to(REPO), namisync.__file__

from namisync.core.events import PhaseChanged  # noqa: E402
from namisync.core.execution import ExecutionReview  # noqa: E402
from namisync.core.planning import OperationKind, SyncOptions  # noqa: E402
from namisync.core.pathing import join_under_root  # noqa: E402
from namisync.core.session import RunContext  # noqa: E402
from namisync.modules.executor import ExecutorPolicies  # noqa: E402
from namisync.modules.planner import plan  # noqa: E402
from namisync.modules.preflight import LocalObservationFileSystem, observe, preflight  # noqa: E402
from namisync.modules.scanner import WalkingScanner  # noqa: E402
from namisync.workflows.models import PlanRequest  # noqa: E402
from namisync.workflows.selection import derive_execution_selection  # noqa: E402
from namisync.workflows.sync import SyncDependencies, run_plan  # noqa: E402
import namisync.workflows.sync as sync  # noqa: E402


def normalized_sha(path):
    return hashlib.sha256(path.read_bytes().replace(b'\r\n', b'\n')).hexdigest()


package = REPO / 'namisync'
tree_rows = sorted((str(f.relative_to(package)), normalized_sha(f)) for f in package.rglob('*.py'))
identity = {
    'repo': str(REPO),
    'namisync_py_tree_sha256': hashlib.sha256(json.dumps(tree_rows).encode()).hexdigest(),
    'namisync_py_files': len(tree_rows),
    'preflight_py_sha256': normalized_sha(package / 'modules' / 'preflight.py'),
}

records = []


def refuse(*args, **kwargs):
    raise AssertionError('execution/persistence collaborator reached during read-only plan')


def timed(name, fn):
    def wrapper(*args, **kwargs):
        wall, cpu = time.perf_counter(), time.process_time()
        try:
            return fn(*args, **kwargs)
        finally:
            records.append({'name': name, 'wall_s': time.perf_counter() - wall,
                            'cpu_s': time.process_time() - cpu})
    return wrapper


for name in ('_adopt_scanner_result', 'admit_retained_plan_scan', 'snapshot_mapping_snapshot',
             'adopt_plan_candidate', 'admit_retained_plan_candidate', 'derive_execution_selection',
             'adopt_plan_observed_world', 'admit_retained_plan_observed_world',
             'adopt_plan_verdict', 'admit_retained_plan_verdict'):
    setattr(sync, name, timed(name, getattr(sync, name)))


class TimedFS(LocalObservationFileSystem):
    pass


if a.attribute:
    for method in ('observe_root', 'stat', 'free_space', 'reclaimable_temp_bytes', 'observe_trash'):
        setattr(TimedFS, method, timed('fs.' + method, getattr(LocalObservationFileSystem, method)))

fixture = Path(a.fixture).resolve()
phases = []
artifacts = []


def emit(event):
    if isinstance(event, PhaseChanged):
        phases.append((event.phase, time.perf_counter()))


fs = TimedFS()
deps = SyncDependencies(
    scanner=timed('scanner', WalkingScanner().scan), planner=timed('planner', plan),
    correspondence=refuse, observation_fs=fs,
    observer=timed('observer', observe), preflight=timed('preflight', preflight),
    executor=refuse, executor_policies=ExecutorPolicies(copy_backend=None), executor_fs=None,
    verifier=refuse, verifier_context=refuse, open_recording=refuse,
    save_plan=artifacts.append, save_execution_details=refuse,
    finish_existing_recording=refuse, ledger_instance=refuse, ledger_binding=refuse)
start = time.perf_counter()
result = run_plan(PlanRequest(uuid.uuid4().hex, str(fixture / 'source'), str(fixture / 'target'), SyncOptions()),
                  RunContext(emit, lambda: None), deps)
end = time.perf_counter()
assert result.status.value == 'completed', result
assert len(artifacts) == 1
artifact = artifacts[0]
assert artifact.source_scan.complete and artifact.target_scan.complete
assert len(artifact.source_scan.files) == a.source_files
assert len(artifact.target_scan.files) == a.target_files

calls = {}
for record in records:
    entry = calls.setdefault(record['name'], {'count': 0, 'wall_s': 0.0, 'cpu_s': 0.0})
    entry['count'] += 1
    entry['wall_s'] += record['wall_s']
    entry['cpu_s'] += record['cpu_s']
marks = phases + [('end', end)]
operations = artifact.plan.operations
sample = {
    'label': a.label, 'side': a.side, 'total_s': end - start, 'calls': calls,
    'phases': {marks[i][0]: marks[i + 1][1] - marks[i][1] for i in range(len(phases))},
    'operations': len(operations),
    'counts': dict(Counter(op.kind.value for op in operations)),
    'fingerprint': artifact.plan.fingerprint,
    'verdict_ok': artifact.verdict.ok, 'refusals': len(artifact.verdict.refusals),
    'world_subjects': len(artifact.verdict.observed.stats),
    'target_parents': len(artifact.verdict.observed.target_parent_paths),
    'identity': identity,
}

if a.attribute:
    # The candidate's review length check, as written in preflight(), alone.
    root_path = artifact.plan.target_root.path
    max_path = artifact.plan.target_profile.max_path
    t0 = time.perf_counter()
    over = 0
    changed = 0
    for operation in operations:
        if operation.kind is not OperationKind.NOOP:
            changed += 1
            if len(join_under_root(root_path, operation.target_rel_path)) > max_path:
                over += 1
    sample['length_check'] = {'wall_s': time.perf_counter() - t0, 'changed': changed, 'over': over}

    # Execution-mode observe + preflight on the reviewed plan (read-only).
    records.clear()
    selection = derive_execution_selection(artifact.plan).selection
    review = ExecutionReview(artifact.plan, selection, uuid.uuid4().hex, {})
    t0 = time.perf_counter()
    world = observe(review, fs)
    t1 = time.perf_counter()
    verdict = preflight(review, world)
    t2 = time.perf_counter()
    fs_calls = {}
    for record in records:
        entry = fs_calls.setdefault(record['name'], {'count': 0, 'wall_s': 0.0})
        entry['count'] += 1
        entry['wall_s'] += record['wall_s']
    sample['execution_preflight'] = {
        'observe_s': t1 - t0, 'preflight_s': t2 - t1, 'world_subjects': len(world.stats),
        'verdict_ok': verdict.ok, 'refusals': len(verdict.refusals), 'calls': fs_calls}

sample['python'] = sys.version
sample['producer_sha256'] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
with open(a.out, 'a', encoding='utf-8') as stream:
    stream.write(json.dumps(sample) + '\n')
print(json.dumps({k: sample[k] for k in ('label', 'side', 'total_s', 'operations', 'verdict_ok',
                                         'world_subjects')}), flush=True)
