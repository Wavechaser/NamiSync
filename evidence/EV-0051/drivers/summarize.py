"""Validate fixture outcomes and aggregate diagnostic samples (never acceptance)."""
import hashlib
import json
import statistics
from collections import defaultdict
from pathlib import Path
import probe

here=Path(__file__).resolve().parent
results=here/'results'
groups=defaultdict(list)
checks=[]
profiles={}
native={}
excluded=['profile-mapping-miss-3000.json']
for path in sorted(results.glob('*.json')):
    if path.name in excluded:
        continue  # earlier impossible correspondence: negative diagnostic only
    data=json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(data,dict) or 'args' not in data:
        continue
    if 'samples' in data:
        if 'calibration' in path.name or 'profile' in path.name:
            continue
        assert data['fixture_unchanged']
        assert data['fixture_files']==int(data['args']['n']*1.3)
        def stats(values):
            return {'n':len(values),'median_s':statistics.median(values),'min_s':min(values),'max_s':max(values)}
        phases=defaultdict(list)
        for sample in data['samples']:
            by_name=defaultdict(float)
            for call in sample['calls']:
                by_name[call['name']]+=call['wall_s']
            for key,value in by_name.items():
                phases[key].append(value)
        native[path.stem]={'total':stats([s['total_s'] for s in data['samples']]),
            'calls':{key:stats(values) for key,values in phases.items()},
            'statuses':[s['status'] for s in data['samples']],
            'fingerprints_stable':len({s.get('fingerprint') for s in data['samples']})==1}
        continue
    if 'phases' not in data:
        continue
    a=data['args']; n=a['n']; scenario=a['scenario']
    if scenario=='rename':
        expected={'move':n}
    elif scenario=='mapping-miss':
        expected={'copy':n//2,'noop':n-n//2,'trash':n//2}
    elif scenario=='blocked':
        expected={'copy':n,'noop':n}
        assert data['selected']==n
    elif scenario=='empty-dirs':
        expected={'delete':n}
    elif scenario=='noop':
        expected={'noop':n}
    else:
        sp,sd=probe.tree(n,'s',a['geometry'],a['dirs'],a['depth'])
        tp,td=probe.tree(int(n*a['ratio']),'t',a['geometry'],a['dirs'],a['depth'])
        if scenario=='source-only':
            tp,td=[],[]
        expected={'copy':n,'mkdir':len(set(sd)-set(td))}
        if a['policy']=='trash':
            expected.update(trash=len(tp),delete=len(set(td)-set(sd)))
        expected={key:value for key,value in expected.items() if value}
    assert data['counts']==expected,(path.name,data['counts'],expected)
    assert data['operations']==sum(expected.values())
    checks.append(path.name)
    if a['profile']:
        selected=[row for row in data['profile'] if row['name'] in (
            'is_relative_path_descendant','relative_path_parent','_move_pair',
            '_same_or_descendant','relative_key_ancestors','_inside_any_region','_cleanup_indexes','_nearest_created_parent','excludes','plan_fingerprint',
            '_require_destination_assignment_fields','_snapshot_assignment')]
        profiles[path.stem]=selected

        continue
    if 'calibration' in path.name:
        continue
    key=tuple((k,a[k]) for k in ('scenario','geometry','n','ratio','dirs','depth','policy','filters'))
    groups[key].append(data)
summary=[]
for key, samples in groups.items():
    assert len({s['fingerprint'] for s in samples})==1,dict(key)
    entry={'case':dict(key),'samples':len(samples),'files':[s['args']['label']+'.json' for s in samples],
           'phases':{}}
    for phase in ('planner','adoption','selection','mapping_snapshot'):
        values=[s['phases'][phase]['wall_s'] for s in samples]
        entry['phases'][phase]={'median_s':statistics.median(values),'min_s':min(values),'max_s':max(values)}
    summary.append(entry)
out={'classification':'diagnostic only; no acceptance bounds or p95',
    'validated_sample_files':checks,'excluded_impossible_mapping_control':excluded,
    'timings':summary,'profiles':profiles,'native':native,
    'producer_hashes':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in here.glob('*.py')}}
(results/'summary.json').write_text(json.dumps(out,indent=2),encoding='utf-8')
print(f'Validated {len(checks)} fixture outcomes; {len(groups)} timing groups; {len(native)} native sizes.')
for row in summary:
    print(json.dumps({'case':row['case'],'n':row['samples'],
        'planner_s':row['phases']['planner']['median_s'],
        'adoption_s':row['phases']['adoption']['median_s'],
        'selection_s':row['phases']['selection']['median_s']}))
print(json.dumps({'native':native}))
