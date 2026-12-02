"""Validate and summarize the M2-A9e remeasure into one JSON summary.

Reads results/*.jsonl, fixtures/*.json and results/*.contention.log beside
the drivers, checks the product copies against their commits' blobs, and
writes summary.json. Exits 1 if any validation fails.
"""
import hashlib
import json
import statistics
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORK = HERE.parent
WORKTREE = WORK.parent.parent
REVISIONS = {'base': ('eaccee1e', WORK / 'base-eaccee1e'), 'candidate': ('5e466e63', WORKTREE)}
ADOPTION = ('adopt_plan_candidate', 'adopt_plan_observed_world', 'adopt_plan_verdict')
failures = []


def git(*args):
    return subprocess.check_output(['git', *args], cwd=WORKTREE, text=True)


def blob_sha1(data):
    return hashlib.sha1(b'blob %d\0' % len(data) + data).hexdigest()


def product_identity(side):
    revision, root = REVISIONS[side]
    full = git('rev-parse', revision).strip()
    expected = {}
    for line in git('ls-tree', '-r', full, 'namisync').splitlines():
        meta, path = line.split('\t', 1)
        expected[path] = meta.split()[2]
    actual = {}
    for path in (root / 'namisync').rglob('*'):
        if path.is_file() and '__pycache__' not in path.parts:
            rel = path.relative_to(root).as_posix()
            data = path.read_bytes()
            raw = blob_sha1(data)
            # Text files may be checked out with CRLF; binary files are not.
            actual[rel] = raw if raw == expected.get(rel) else blob_sha1(data.replace(b'\r\n', b'\n'))
    mismatched = sorted(p for p in expected.keys() | actual.keys() if expected.get(p) != actual.get(p))
    if mismatched:
        failures.append(f'{side} product copy differs from {revision}: {mismatched[:5]}')
    return {'revision': full, 'files': len(expected), 'matches_commit_blobs': not mismatched}


def stat(values):
    return {'n': len(values), 'median': statistics.median(values), 'min': min(values),
            'max': max(values), 'samples': values}


def split(sample):
    calls = {k: v['wall_s'] for k, v in sample['calls'].items()}
    parts = {
        'scan': calls.get('scanner', 0.0),
        'planner': calls.get('planner', 0.0),
        'adoption': sum(calls.get(name, 0.0) for name in ADOPTION),
        'review_observation': calls.get('observer', 0.0),
        'review_judgment': calls.get('preflight', 0.0),
    }
    parts['other'] = sample['total_s'] - sum(parts.values())
    parts['total'] = sample['total_s']
    return parts


identities = {side: product_identity(side) for side in REVISIONS}
changed = sorted(line for line in git('diff', '--name-only', 'eaccee1e', '5e466e63', '--', 'namisync').splitlines())
dirty = git('status', '--porcelain', '--', 'namisync').strip()
if dirty:
    failures.append(f'candidate namisync has uncommitted changes: {dirty}')

cases = {}
for path in sorted((WORK / 'results').glob('*.jsonl')):
    samples = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]
    name = path.stem
    case = {'file': path.name}
    fingerprints = {s['fingerprint'] for s in samples}
    if len(fingerprints) != 1:
        failures.append(f'{name}: fingerprints differ {fingerprints}')
    case['fingerprint'] = sorted(fingerprints)
    case['operations'] = sorted({s['operations'] for s in samples})
    case['counts'] = samples[0]['counts']
    for side in ('base', 'candidate'):
        own = [s for s in samples if s['side'] == side]
        if not own:
            failures.append(f'{name}: no {side} samples')
            continue
        if not all(s['verdict_ok'] and s['refusals'] == 0 for s in own):
            failures.append(f'{name} {side}: a verdict refused')
        trees = {s['identity']['namisync_py_tree_sha256'] for s in own}
        if len(trees) != 1:
            failures.append(f'{name} {side}: product changed between samples')
        subjects = {s['world_subjects'] for s in own}
        if side == 'candidate' and subjects != {0}:
            failures.append(f'{name}: candidate review observed subjects {subjects}')
        parts = [split(s) for s in own]
        entry = {key: stat([p[key] for p in parts]) for key in parts[0]}
        entry['world_subjects'] = sorted(subjects)
        entry['target_parents'] = sorted({s['target_parents'] for s in own})
        entry['phases'] = {phase: stat([s['phases'][phase] for s in own]) for phase in own[0]['phases']}
        entry['calls_median_s'] = {k: statistics.median(s['calls'].get(k, {'wall_s': 0.0})['wall_s'] for s in own)
                                   for k in own[0]['calls']}
        entry['call_counts'] = {k: own[0]['calls'][k]['count'] for k in own[0]['calls']}
        for key in ('length_check', 'execution_preflight'):
            if key in own[0]:
                entry[key] = [s[key] for s in own]
        entry['python'] = sorted({s['python'] for s in own})
        entry['producer_sha256'] = sorted({s['producer_sha256'] for s in own})
        case[side] = entry
    if 'base' in case and 'candidate' in case:
        case['saving_median_s'] = case['base']['total']['median'] - case['candidate']['total']['median']
    cases[name] = case

fixtures = {p.stem: json.loads(p.read_text(encoding='utf-8')) for p in sorted((WORK / 'fixtures').glob('*.json'))}
contention = {}
for path in sorted((WORK / 'results').glob('*.contention.log')):
    lines = path.read_text(encoding='utf-8').splitlines()
    contention[path.name] = {'samples': len(lines),
                             'with_other_python': [l for l in lines if 'START others=[] END others=[]' not in l]}

summary = {
    'identities': identities, 'namisync_changed_files': changed,
    'fixtures': fixtures, 'cases': cases, 'contention': contention,
    'producer_hashes': {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(HERE.iterdir()) if p.is_file()},
    'failures': failures,
}
(WORK / 'summary.json').write_text(json.dumps(summary, indent=1), encoding='utf-8')
for name, case in cases.items():
    for side in ('base', 'candidate'):
        if side in case:
            t = case[side]['total']
            print(f"{name:24s} {side:9s} n={t['n']} median={t['median']:.2f} min={t['min']:.2f} max={t['max']:.2f}")
print('FAILURES', failures)
sys.exit(1 if failures else 0)
