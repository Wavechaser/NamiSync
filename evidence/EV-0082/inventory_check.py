"""Check both Inventory readbacks, including the Baseline ledger's identity."""
import hashlib,json,sys
from pathlib import Path
from statistics import median
here=Path(__file__).resolve().parent
def need(ok,field):
    if not ok: raise ValueError(field)
def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
raw=Path(sys.argv[1])
data=json.loads(raw.read_bytes())
need(set(data['samples'])=={'inventory','seeded'},'modes')
need(data['row'] in ('o32','o33'),'owner')
for f,digest in data['instruments'].items():
    need(sha(here/f)==digest,f)
need(set(data['instruments'])=={'measure.py','seed.py','run.py','assemble.py','seeded.py'},'instruments')
need(len(data['products'])==2,'source pair')
a,b=data['products']
report={'raw':sha(raw),'checker':sha(Path(__file__)),'order':'min median max','measurements':{}}
for mode,rows in data['samples'].items():
    need([s['source'] for s in rows]==[a,b,b,a,a,b],'schedule')
    for s in rows:
        need(s['files']==100000 and s['rows']==101000 and s['mode']==mode,'population')
        need(s['evidence']==(100000 if mode=='seeded' else 0),'evidence')
        need(s['digest']==rows[0]['digest'] and len(s['digest'])==64,'row parity')
        if mode=='seeded':
            need(s['seed']==rows[0]['seed'] and len(s['seed'])==64,'initial ledger')
        need(s['python'].startswith('3.15.2 ') and s['python']==rows[0]['python'],'runtime')
        need(s['peak']>=s['private']>s['empty']>0 and s['seconds']>0 and s['windows']>0,'samples')
    def stats(key):
        return [sorted(s[key] for s in rows if s['source']==label) for label in (a,b)]
    sizes=stats('bytes')
    need(median(sizes[1])<median(sizes[0]),'retention')
    report['measurements'][mode]={key:stats(key) for key in ('bytes','private','peak','seconds','windows')}
print(json.dumps(report|{'status':'pass'},indent=1))
