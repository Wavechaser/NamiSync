"""Write one M2-A9e native fixture and its manifest; check it afterwards.

`random`: EV-0051's native recipe (probe.tree, random geometry, n//50
directories): disjoint source n / target 0.3n files of 100 bytes.
`mirror`: the design lane's all-NOOP shape: identical source and target
trees of n files over --dirs directories, equal size and mtime.
"""
import argparse
import hashlib
import json
import os
import random
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
SEED = 0x4E414D49
MIRROR_MTIME_NS = 1_700_000_000_000_000_000


def tree(n, tag, dir_count=None):
    # Copied from EV-0051 drivers/probe.py tree(), random geometry only.
    count = max(1, n // 50) if dir_count is None else dir_count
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


def manifest(base):
    rows = []
    for root, dirs, files in os.walk(base):
        for name in dirs:
            rows.append((str((Path(root) / name).relative_to(base)), -1, 0, 0))
        for name in files:
            path = Path(root) / name
            st = path.stat()
            rows.append((str(path.relative_to(base)), st.st_size, st.st_mtime_ns, st.st_ino))
    rows.sort()
    return len(rows), hashlib.sha256(json.dumps(rows).encode()).hexdigest()


p = argparse.ArgumentParser()
p.add_argument('command', choices=('make', 'check'))
p.add_argument('--label', required=True)
p.add_argument('--shape', choices=('random', 'mirror'), default='random')
p.add_argument('--n', type=int)
p.add_argument('--dirs', type=int)
a = p.parse_args()
base = HERE.parent / 'fixtures' / a.label
record = HERE.parent / 'fixtures' / f'{a.label}.json'
assert base.resolve().is_relative_to(HERE.parent.resolve())

if a.command == 'make':
    assert not base.exists() and not record.exists(), 'fresh fixture required'
    base.mkdir(parents=True)
    t0 = time.perf_counter()
    if a.shape == 'random':
        sides = [('source', 's', a.n, None), ('target', 't', int(a.n * .3), None)]
    else:
        sides = [('source', 's', a.n, a.dirs), ('target', 's', a.n, a.dirs)]
    counts = {}
    for side, tag, count, dir_count in sides:
        paths, dirs = tree(count, tag, dir_count)
        root = base / side
        root.mkdir()
        for name in sorted(dirs, key=lambda path: (path.count('\\'), path)):
            (root / name).mkdir(parents=True, exist_ok=True)
        for name in paths:
            path = root / name
            with path.open('xb') as stream:
                stream.write(b'x' * 100)
            if a.shape == 'mirror':
                os.utime(path, ns=(MIRROR_MTIME_NS, MIRROR_MTIME_NS))
        counts[side] = {'files': len(paths), 'dirs': len(dirs)}
    generation_s = time.perf_counter() - t0
    entries, digest = manifest(base)
    record.write_text(json.dumps({'label': a.label, 'shape': a.shape, 'n': a.n,
        'dirs_arg': a.dirs, 'counts': counts, 'generation_s': generation_s,
        'entries': entries, 'manifest_sha256': digest,
        'producer_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest()},
        indent=1), encoding='utf-8')
    print(f'GENERATED {a.label} {counts} in {generation_s:.1f}s entries={entries}', flush=True)
else:
    expected = json.loads(record.read_text(encoding='utf-8'))
    entries, digest = manifest(base)
    ok = entries == expected['entries'] and digest == expected['manifest_sha256']
    print(f'FIXTURE_CHECK {a.label} unchanged={ok} entries={entries}', flush=True)
    raise SystemExit(0 if ok else 1)
