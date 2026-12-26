import csv
import hashlib
import json
from pathlib import Path
import statistics
import sys

root = Path('build/open-fixed')
candidate = sys.argv[1]
identities = {}
for row in csv.DictReader((root / (candidate + '.csv')).read_text(encoding='utf-8-sig').splitlines()):
    path = Path(row['Path'])
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    assert digest == row['Hash'].lower(), path
    identities[path.relative_to(Path.cwd()).as_posix()] = digest
fixture = json.loads((root/'control.json').read_text())
parity = json.loads((root/(candidate + '-parity.json')).read_text())
assert parity['full'] and parity['resume'] and parity['history']
assert fixture['before'] == fixture['after']
result = dict(baseline='d438066bcf5f4cfa41eac2a0dd1aab8997a16ffb', changed_sha256=identities,
              python=fixture['python'], sqlite=fixture['sqlite'], seed=fixture['seed'],
              fixture=fixture['before'], candidate_exact=parity)
for name in ['d438066b', candidate]:
    rows = [json.loads(line) for line in (root / (name + '.jsonl')).read_text().splitlines()]
    assert [r['mode'] for r in rows] == ['controls'] + ['full', 'resume']*3
    assert all(r['python']==fixture['python'] and r['state']==fixture['before'] for r in rows)
    control = rows[0]
    metrics = dict(controls={k:control[k] for k in ('rail','pause_all','elapsed_ns')})
    for mode in ('full','resume'):
        data = [r for r in rows if r['mode']==mode]
        elapsed = [r['elapsed_ns'] for r in data]
        peak = [r['after']['peak'] for r in data]
        metrics[mode] = dict(elapsed_ns=elapsed, median_ns=statistics.median(elapsed), peak_bytes=peak)
        print(name, mode, elapsed, statistics.median(elapsed), [round(p/2**20,2) for p in peak])
    result[name] = metrics
(root/(candidate+'-report.json')).write_text(json.dumps(result, indent=2)+'\n')
