"""Validate the live registry sizes and matched compact results after release."""
from pathlib import Path
from hashlib import sha256
from statistics import median
import json
here=Path(__file__).resolve().parent
def digest(p):
    return sha256((here/p).read_bytes()).hexdigest()
def need(ok,what):
    if not ok: raise ValueError(what)
data=json.loads((here/'o31.json').read_bytes())
need(data['row']=='o31' and list(data['products'])==['initial','o31'],'pair')
need(set(data['instruments'])=={'run.py','seed.py','measure.py','assemble.py'},'drivers')
for name,expected in data['instruments'].items(): need(digest(name)==expected,name)
observations=json.loads((here/'live-checked.json').read_bytes())
report={'hashes':{n:digest(n) for n in ('live_check.py','live_compare.py','live-checked.json','o31.json')},
        'order':'minimum median maximum'}
for case,counts in [('executed',(303,300)),('noauto',(303,0)),('checked',(300,0))]:
    before,after=observations[case]
    for r in (before,after):
        need((r['paths'],r['automatic'])==counts and r['revision']>0 and r['gap'] in ([None,None],False),'small subjects')
    need(before['sha256']==after['sha256'] and after['details']==6 and after['revision']>before['revision'],'small comparison')
need(set(data['samples'])=={'executed','checked'},'populations')
for mode,rows in data['samples'].items():
    need([r['source'] for r in rows]==['initial','o31','o31','initial','initial','o31'],'run order')
    for r in rows:
        need(r['mode']==mode and r['files']==100000 and r['rows']==101000,'fixture')
        need(r['digest']==rows[0]['digest'] and len(r['digest'])==64,'projection')
        need(r['python']==rows[0]['python'] and r['python'].startswith('3.15.2 '),'python')
        need(r['peak']>=r['private']>r['empty']>0 and r['seconds']>0 and r['bytes']>0,'samples')
        if mode=='executed':
            need(r['ops']=={'copy':100000,'mkdir':1000} and r['results']==[101000,100000],'execute and Verify')
            need(r['windows']=='10.0.26300','Windows')
        else:
            need(r['results']==[100000] and r['evidence']==100000 and r['windows']>0,'Baseline')
    def stats(field):
        return [sorted(r[field] for r in rows if r['source']==p) for p in data['products']]
    old,new=map(median,stats('bytes'))
    need(new<old,'retained')
    report[mode]=dict(saving=old-new,**{f:stats(f) for f in ('bytes','peak','private','seconds')})
print(json.dumps(report|{'result':'pass'},indent=1))
