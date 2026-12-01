"""Diagnostic old-vs-new medians from the investigation and remeasure summaries."""
import json
from pathlib import Path

here = Path(__file__).resolve().parent
old = json.loads(Path(r'F:\GitHubRepositories\NamiSync\build\a9-planner-investigation\results\summary.json').read_text(encoding='utf-8'))
new = json.loads((here / 'results' / 'summary.json').read_text(encoding='utf-8'))


def key(case):
    return tuple(sorted(case.items()))


old_rows = {key(r['case']): r for r in old['timings']}
print('| case | n | phase | base s | A9 s |')
print('| --- | --- | --- | --- | --- |')
for row in sorted(new['timings'], key=lambda r: (r['case']['scenario'], r['case']['geometry'], r['case']['n'], r['case']['policy'])):
    base = old_rows.get(key(row['case']))
    c = row['case']
    name = f"{c['scenario']}/{c['geometry']}/{c['policy']}"
    for phase in ('planner', 'selection'):
        b = f"{base['phases'][phase]['median_s']:.3f}" if base else '-'
        print(f"| {name} | {c['n']} | {phase} | {b} | {row['phases'][phase]['median_s']:.3f} |")
print()
print('| native | phase | base s | A9 s |')
print('| --- | --- | --- | --- |')
for label, data in sorted(new['native'].items()):
    base = old['native'].get(label)
    for phase in ['total', *sorted(data['calls'])]:
        cur = data['total'] if phase == 'total' else data['calls'][phase]
        ref = (base['total'] if phase == 'total' else base['calls'].get(phase)) if base else None
        b = f"{ref['median_s']:.3f}" if ref else '-'
        print(f"| {label} | {phase} | {b} | {cur['median_s']:.3f} |")
print()
for label, rows in sorted(new['profiles'].items()):
    print(label, [(r['name'], r.get('calls'), round(r['cumulative_seconds'], 3)) for r in rows])
