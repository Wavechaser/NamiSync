"""Compare equivalent Inventory trees, with independent reference counts."""
import hashlib,json,sys
from pathlib import Path
from statistics import median
here=Path(__file__).resolve().parent
def need(condition,reason):
    if not condition: raise ValueError(reason)
def sha(name): return hashlib.sha256((here/name).read_bytes()).hexdigest()
rows=[json.loads(s) for s in (here/'peaks.jsonl').read_text().splitlines()]
need(len(rows)==12,'sample count')
out={'producer':sha('peak.py'),'checker':sha('check_peak.py'),'raw':sha('peaks.jsonl'),'order':'min, median, max'}
for j,c in enumerate(['base','information-heavy']):
    chunk=rows[6*j:6*j+6]
    need([r['tree'] for r in chunk]==['o32','o33','o33','o32','o32','o33'],'schedule')
    for r in chunk:
        need(r['case']==c and r['os']=='10.0.26300' and r['runtime'].startswith('3.15.2 '),'runtime or case')
        need(r['driver']==out['producer'] and r['product']==rows[int(r['tree']=='o33')]['product'],'driver or source')
        need(r['correct']==dict(public_rows=120000*(1+j),domain_rows=100000,synthetic_folders=20000,
              warning_rows=120000*j,evidence_rows=20000,known_bytes=700000,warning_domain_exclusion=True,
              raw_evidence_retained=True),'correctness')
        need(len(r['digest'])==64 and r['digest']==chunk[0]['digest'],'full node rollups')
        need(r['peak']>=r['private']>0 and r['seconds']>0,'counters')
    out[c]={f:[sorted(r[f] for r in chunk if r['tree']==tree) for tree in ('o32','o33')] for f in ('seconds','private','peak')}
    a,b=out[c]['peak']
    need(median(b)<median(a),'peak commit')
print(json.dumps(out|{'verdict':'pass'},indent=1))
