"""Validate compacted observations separately from measurement."""
from hashlib import sha256
from pathlib import Path
from statistics import median
import sys, json
here = Path(__file__).resolve().parent
def check(ok,name):
    if not ok:
        raise ValueError(name)
def validate(path):
    raw=path.read_bytes()
    d=json.loads(raw)
    for name,digest in d['instruments'].items():
        check(sha256((here/name).read_bytes()).hexdigest()==digest,name)
    per={}
    for workload, samples in d['samples'].items():
        check(len(samples)==6 and len(d['products'])==2, 'schedule')
        a,b=list(d['products'])
        check([s['source'] for s in samples]==[a,b,b,a,a,b], 'schedule')
        for s in samples:
            check(s['mode']==workload and s['files']==100000 and s['rows']==101000, 'fixture')
            check(s['python'].startswith('3.15.2 ') and s['windows']=='10.0.26300','profile')
            check(s['peak']>=s['private']>s['empty']>0 and s['seconds']>0 and s['bytes']>0,'diagnostics')
            if workload in ('first','repeat','select','executed'):
                check(s['ops']==({'update':500,'noop':99500} if workload=='repeat' else {'mkdir':1000,'copy':100000}), 'plan')
                if workload!='executed':
                    check(s['fingerprint']==samples[0]['fingerprint'],'fingerprint')
            else:
                check(s['evidence']==(0 if workload=='inventory' else 100000), 'checksum population')
            if workload=='select':
                check([v[2:4] for v in s['actions']]==[[1,100999],[2,101000],[3,0],[4,101000]],'selection')
                check([v[4] for v in s['actions']]==[v[4] for v in samples[0]['actions']], 'selection rows')
            check(len(s['digest'])==64 and s['digest']==samples[0]['digest'],'published rows')
        def figures(k):
            return [sorted(s[k] for s in samples if s['source']==label) for label in (a,b)]
        per[workload]={k:figures(k) for k in ('bytes','private','peak','seconds')}
        old,new=map(median,figures('bytes'))
        if not (d['row']=='o34c' and workload=='repeat'):
            check(new < old, 'retention')
        per[workload]['saving']=old-new
    return dict(sha256=sha256(raw).hexdigest(),result='PASS',figures=per)
for f in sys.argv[1:]:
    print(json.dumps(validate(Path(f)),indent=2))
