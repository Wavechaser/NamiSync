"""Read-only validation of the synthetic executing pause comparison."""
from hashlib import sha256
from pathlib import Path
import json, sys
here=Path(__file__).resolve().parent
root=here/sys.argv[1]
def digest(p):
    return sha256(p.read_bytes()).hexdigest()
def require(condition,field):
    if not condition: raise ValueError(field)
saved=json.loads((root/'fixture.json').read_bytes())
rows=[json.loads(x) for x in (root/'samples.jsonl').read_text().splitlines()]
require(len(rows)==12 and [r['mode'] for r in rows]==['open','resume']*6,'schedule')
require([r['tag'] for r in rows]==[f'{m}-{k}{i}' for i,k in enumerate('ABBAAB',1)
                                 for m in ('open','resume')],'tags')
require(saved['state']['operations']==100000,'operations')
require(all(saved['state'][k]==99999 for k in ('items','settled','evidence')),'settlements')
require(saved['windows']=='10.0.26300' and saved['python'].startswith('3.15.2 '),'platform')
require(saved['producer']==digest(here/'reopen.py') and saved['measure']==digest(here/'measure.py'),'producer')
require(len(saved['pause'])==len(saved['state']['plan_fingerprint'])==64,'hash lengths')
report=dict(raw=digest(root/'samples.jsonl'),fixture=digest(root/'fixture.json'),validator=digest(Path(__file__)),
            order='minimum median maximum')
for i,mode in enumerate(('open','resume')):
    runs=rows[i::2]
    require([r['source'] for r in runs]==['pre37' if k=='A' else 'o37' for k in 'ABBAAB'],'order')
    for r in runs:
        require(all(r[k]==saved[k] for k in ('pause','state','probe','producer','measure','interpreter','windows','sqlite','python')),'identity')
        require(r['history']==99999 and r['peak']>=r['private']>0 and r['seconds']>0,'observations')
        require(r['registry']>=r['retained']>r['plan']>0,'object census')
        require(r['product']==(saved['product'] if r['source']=='pre37' else rows[2]['product']),'overlay')
    def pair(key):
        return [sorted(r[key] for r in runs if r['source']==name) for name in ('pre37','o37')]
    report[mode]={k:pair(k) for k in ('retained','registry','plan','private','peak','seconds')}
    for field in ('retained','plan'):
        earlier,later=report[mode][field]
        require(len(set(earlier+later))==1,field)
    earlier,later=report[mode]['seconds']
    require(later[1]<earlier[1],'latency')
base='54aa4f06301c3e34f499efbf70c73c9d6965eefe'
delta={'namisync/workflows/queued.py':'baa16a285fcdc5c1f9237f4b744f3f11e1a050ddc9005757610c246062c102b2'}
require(saved['product']==[base,{}] and rows[2]['product']==[base,delta],'product pair')
print(json.dumps(report|{'verdict':'pass'},indent=1))
