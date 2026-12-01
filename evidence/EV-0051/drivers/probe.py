"""Temporary read-only planner diagnostics; no execution or product mutation."""
from __future__ import annotations

import argparse
import cProfile
import gc
import hashlib
import json
import os
import platform
import pstats
import random
import sqlite3
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
sys.path.insert(0, str(REPO))
sys.dont_write_bytecode = True

from namisync.core.models import (CapabilityProfile, DirRecord, EntryKind,
    FileIdentity, FileRecord, MetadataSnapshot, Root, ScanResult, ScanScope,
    UnsupportedReason, UnsupportedRecord, VolumeEvidence, VolumeId)
from namisync.core.pathing import normalize_relative_path
from namisync.core.planning import (DeletionPolicy, FilterSet, MappingPair,
    MappingSnapshot, SyncOptions)
from namisync.core.review import PlanReviewProducerAdmission
from namisync.modules.planner import plan, adopt_plan_candidate, snapshot_mapping_snapshot
from namisync.workflows.selection import derive_execution_selection

META = MetadataSnapshot(0, 100)
PROFILE = CapabilityProfile('NTFS', 100, True, False, 32767, True, True)
SEED = 0x4E414D49

def file(path, i, volume):
    return FileRecord(path, normalize_relative_path(path), 100, 1000,
                      FileIdentity(volume.serial, i + 1), 1, META)

def directory(path):
    return DirRecord(path, normalize_relative_path(path, allow_root=True), 500, META, None)

def scan(side, paths, dirs, unsupported=()):
    volume = VolumeId(side, 'NTFS')
    return ScanResult(Root(str(HERE / 'fixtures' / side), side), volume,
        VolumeEvidence(device_id=side), PROFILE,
        tuple(file(path, i, volume) for i, path in enumerate(paths)),
        tuple(directory(path) for path in ('', *dirs)), tuple(unsupported), (),
        ScanScope.full(), not unsupported)

def tree(n, tag, geometry, dir_count=None, depth=1):
    if geometry == 'flat':
        return [f'{tag}{i:06d}.dat' for i in range(n)], []
    count = max(1, n // 50) if dir_count is None else dir_count
    if geometry == 'random':
        rng = random.Random(SEED + (tag == 't'))
        dirs = ['']
        for i in range(count):
            parent = dirs[rng.randrange(len(dirs))]
            if parent.count('\\') >= 6:
                parent = ''
            dirs.append((parent + '\\' if parent else '') + f'd{i:05d}')
        paths = []
        for i in range(n):
            parent = dirs[rng.randrange(len(dirs))]
            paths.append((parent + '\\' if parent else '') + f'{tag}{i:06d}.dat')
            rng.randrange(0, 513)  # reproduce the A2 directory/size draw sequence
        return paths, dirs[1:]
    prefix = '\\'.join(f'level{j:02d}' for j in range(depth - 1))
    base = prefix + '\\' if prefix else ''
    dirs = [base + f'{tag}dir{i:05d}' for i in range(count)]
    parents = ['\\'.join(prefix.split('\\')[:i]) for i in range(1, depth)]
    return [dirs[i % count] + f'\\{tag}{i:06d}.dat' for i in range(n)], parents + dirs

def fixture(a):
    shape = 'flat' if a.scenario in ('rename', 'mapping-miss', 'blocked') else a.geometry
    sp, sd = tree(a.n, 's', shape, a.dirs, a.depth)
    tn = int(a.n * a.ratio)
    tp, td = tree(tn, 't', shape, a.dirs, a.depth)
    unsupported = ()
    if a.scenario == 'source-only':
        tp, td = [], []
    elif a.scenario == 'noop':
        tp, td = sp, sd
    elif a.scenario == 'empty-dirs':
        sp, sd, tp = [], [], []
        td = [f'old{i:06d}' for i in range(a.n)]
    elif a.scenario == 'blocked':
        tp, td = [], []
        unsupported = tuple(UnsupportedRecord(f'blocked{i:06d}', f'BLOCKED{i:06d}',
            UnsupportedReason.PLACEHOLDER, EntryKind.FILE) for i in range(a.n))
    elif a.scenario in ('rename', 'mapping-miss'):
        tp, td = tree(a.n, 't', 'flat')
        if a.scenario == 'mapping-miss':
            tp[a.n//2:] = sp[a.n//2:]
    s = scan('source', sp, sd, unsupported)
    t = scan('target', tp, td)
    pairs = ()
    if a.scenario in ('rename', 'mapping-miss'):
        pairs = tuple(MappingPair(f'OLD{i:06d}.DAT', target.rel_path,
            target.rel_path_key, source.file_identity, target.file_identity)
            for i, (source, target) in enumerate(zip(s.files, t.files))
            if a.scenario == 'rename' or i >= a.n//2)
    mapping = MappingSnapshot(s.volume_id, t.volume_id, pairs)
    options = SyncOptions(deletion_policy=DeletionPolicy(a.policy),
                          filters=FilterSet(tuple(f'*.unused{i}' for i in range(a.filters))))
    identity = hashlib.sha256(json.dumps({
        'source': sp, 'source_dirs': sd, 'target': tp, 'target_dirs': td,
        'scenario': a.scenario, 'options': [a.policy, a.filters], 'seed': SEED,
    }, sort_keys=True).encode()).hexdigest()
    return s, t, mapping, options, identity

def profile_rows(prof):
    stats = pstats.Stats(prof)
    rows = []
    for (filename, line, name), (primitive, calls, own, cumulative, callers) in stats.stats.items():
        rows.append(dict(file=filename, line=line, name=name, calls=calls,
                         own_seconds=own, cumulative_seconds=cumulative))
    return sorted(rows, key=lambda r: r['cumulative_seconds'], reverse=True)

def run(a):
    start = time.perf_counter()
    s, t, mapping, options, identity = fixture(a)
    setup = time.perf_counter() - start
    gc.collect()
    admission = PlanReviewProducerAdmission()
    prof = cProfile.Profile() if a.profile else None
    phases = {}
    def timed(name, fn):
        wall, cpu = time.perf_counter(), time.process_time()
        result = fn()
        phases[name] = {'wall_s': time.perf_counter()-wall, 'cpu_s': time.process_time()-cpu}
        return result
    if prof:
        prof.enable()
    mapping = timed('mapping_snapshot', lambda: snapshot_mapping_snapshot(mapping, review_admission=admission))
    value = timed('planner', lambda: plan(s, t, mapping, options, review_admission=admission))
    adopted = timed('adoption', lambda: adopt_plan_candidate(value, s, t, options, review_admission=admission))
    selection = timed('selection', lambda: derive_execution_selection(adopted))
    if prof:
        prof.disable()
    counts = dict(Counter(op.kind.value for op in value.operations))
    assert adopted is value
    assert len({op.op_id for op in value.operations}) == len(value.operations)
    known = set()
    for op in value.operations:
        assert all(dep in known for dep in op.dependencies), 'dependency ordering'
        known.add(op.op_id)
    assert len(value.assignment.items) == len(s.files)
    if a.scenario == 'rename':
        assert counts == {'move': a.n}, counts
    if a.scenario == 'noop':
        assert counts == {'noop': a.n}, counts
    result = dict(args=vars(a), fixture_sha256=identity, setup_s=setup,
        source_files=len(s.files), source_dirs=len(s.directories)-1,
        target_files=len(t.files), target_dirs=len(t.directories)-1,
        mapping_pairs=len(mapping.pairs), operations=len(value.operations),
        dependencies=sum(len(op.dependencies) for op in value.operations),
        counts=counts, selected=len(selection.selection), phases=phases,
        fingerprint=value.fingerprint, profile=profile_rows(prof) if prof else None,
        identity=dict(python=sys.version, executable=sys.executable, sqlite=sqlite3.sqlite_version,
            platform=platform.platform(), logical_cpus=os.cpu_count(),
            cpu=platform.processor(), revision=subprocess.check_output(['git','rev-parse','HEAD'],cwd=REPO,text=True).strip(),
            producer_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()))
    destination = HERE / 'results' / f'{a.label}.json'
    destination.parent.mkdir(exist_ok=True)
    destination.write_text(json.dumps(result, indent=2), encoding='utf-8')
    print(json.dumps({k: result[k] for k in ('args','counts','phases','dependencies')}), flush=True)

if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--scenario', default='disjoint', choices=['disjoint','source-only','noop','rename','mapping-miss','empty-dirs','blocked'])
    p.add_argument('--geometry', default='grouped', choices=['flat','grouped','random'])
    p.add_argument('--n', type=int, default=1000)
    p.add_argument('--ratio', type=float, default=.3)
    p.add_argument('--dirs', type=int)
    p.add_argument('--depth', type=int, default=1)
    p.add_argument('--policy', default='trash', choices=['trash','additive'])
    p.add_argument('--filters', type=int, default=0)
    p.add_argument('--profile', action='store_true')
    p.add_argument('--label', required=True)
    run(p.parse_args())
