"""Run finite diagnostic matrices serially in fresh, bounded child processes."""
import argparse
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
p = argparse.ArgumentParser()
p.add_argument('matrix', choices=['baseline', 'variants', 'profiles'])
a = p.parse_args()
cases = []
if a.matrix == 'baseline':
    for repeat in range(3):
        for n in (1000, 3000, 10000, 30000):
            for geometry in ('grouped', 'random'):
                cases.append((f'{geometry}-{n}-r{repeat}', ['--n', str(n), '--geometry', geometry]))
elif a.matrix == 'variants':
    for repeat in range(3):
        for n in (1000, 3000, 10000):
            for scenario in ('source-only', 'noop', 'rename', 'mapping-miss', 'blocked'):
                cases.append((f'{scenario}-{n}-r{repeat}', ['--n', str(n), '--scenario', scenario]))
        for n in (250, 500, 1000):
            cases.append((f'empty-dirs-{n}-r{repeat}', ['--n',str(n),'--scenario','empty-dirs']))
    for n in (10000, 30000, 100000):
        for scenario, extra in [('flat', ['--geometry','flat']), ('additive', ['--policy','additive']), ('source-only-large', ['--scenario','source-only'])]:
            cases.append((f'{scenario}-{n}', ['--n', str(n), *extra]))
elif a.matrix == 'profiles':
    for scenario, n, extra in [
        ('disjoint', 10000, []), ('disjoint', 10000, ['--geometry','random']),
        ('rename',3000,[]), ('mapping-miss',3000,[]), ('empty-dirs',1000,[]),
        ('blocked',3000,[]), ('source-only',10000,[])]:
        label = f'profile-{scenario}-{n}' + ('-random' if extra else '')
        if scenario == 'mapping-miss':
            label += '-valid'
        cases.append((label, ['--scenario',scenario,'--n',str(n),'--profile',*extra]))

for label, arguments in cases:
    command = [sys.executable, '-B', str(HERE/'probe.py'), '--label',label, *arguments]
    print('START ' + label, flush=True)
    try:
        child = subprocess.run(command, text=True, capture_output=True, timeout=600, cwd=HERE.parent.parent)
        print(child.stdout[-6000:], end='', flush=True)
        if child.returncode:
            print(child.stderr[-6000:], flush=True)
            (HERE/'results'/f'{label}-failure.json').write_text(json.dumps({'command': command, 'returncode': child.returncode, 'stderr':child.stderr[-6000:]}))
            raise SystemExit(child.returncode)
    except subprocess.TimeoutExpired:
        (HERE/'results'/f'{label}-timeout.json').write_text(json.dumps({'command':command,'timeout_s':600}))
        print('TIMEOUT ' + label, flush=True)
