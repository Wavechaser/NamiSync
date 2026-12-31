"""Check O41 frozen identities, observations, parity, and comparison directions."""
from pathlib import Path
import hashlib, json, statistics, sys

def check(raw):
    assert __debug__
    runs=raw['samples']
    assert ''.join(s['variant'] for s in runs)=='ABBAAB'
    assert raw['base']=='6695deb05988aafd658d1072c921002f590c8a06'
    assert raw['source']['A']!=raw['source']['B'] and raw['data_js']['A']!=raw['data_js']['B']
    assert raw['producer']['validate.py']==hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    assert len({s['before']['created'] for s in runs})==6
    assert len({s['host_before']['created'] for s in runs})==6
    expected=runs[0]['trace']['state_hashes']
    commands=runs[0]['timed']['commands']
    instance=commands[1][1]['ledger_instance']
    assert commands==[['list_locations',{'after':None}]]+[
        ['read_location_counts',{'location_id':str(n),'ledger_instance':instance}] for n in range(1,33)]
    for r in runs:
        assert r['seed']==raw['seed'] and r['source']==raw['source'][r['variant']]
        assert r['webview']==runs[0]['webview'] and r['view']==runs[0]['view']
        for prefix in ['','host_']:
            before,after=r[prefix+'before'],r[prefix+'after']
            assert all(before[k]==after[k] for k in ('pid','created'))
            assert after['peak']>=before['peak']>0 and after['cpu']>before['cpu']
        for mode in ('trace','timed'):
            obs=r[mode]
            assert obs['commands']==commands and obs['shells']==32
            assert 0<obs['load'] and obs['elapsed']-obs['load']>=2399
            assert obs['counts']==['1','0','0']
            assert [Path(x).name for x in obs['last']]==[f'location-{n:02}' for n in range(1,33)]
            assert obs['progress']==['1'*n+'.'*(32-n) for n in (range(33) if mode=='trace' else [32])]
            assert obs['state_hashes']==(expected if mode=='trace' else expected[-1:])
        assert r['trace']['updates']>=64
    assert len(expected)==len(set(expected))==33
    assert all(r['trace']['updates']==2080 for r in runs if r['variant']=='A')
    results={}
    for key,extract in {
        'updates':lambda s:s['trace']['updates'],
        'renderer_cpu_ms':lambda s:(s['after']['cpu']-s['before']['cpu'])/10000,
        'load_ms':lambda s:s['timed']['load'],
        'elapsed_ms':lambda s:s['timed']['elapsed'],
        'renderer_peak_bytes':lambda s:s['after']['peak'],
        'renderer_private_bytes':lambda s:s['after']['private'],
        'host_peak_bytes':lambda s:s['host_after']['peak'],
        'host_private_bytes':lambda s:s['host_after']['private'],
    }.items():
        results[key]={}
        for v in 'AB':
            values=[extract(r) for r in runs if r['variant']==v]
            results[key][v]=[statistics.median(values),min(values),max(values)]
    for key in ['updates','renderer_cpu_ms']:
        assert results[key]['B'][0]<results[key]['A'][0], results
    return results

if __name__=='__main__':
    if not __debug__:raise RuntimeError('assertions required')
    data=Path(sys.argv[1]).read_bytes()
    print(json.dumps({'raw_sha256':hashlib.sha256(data).hexdigest(),'median_min_max':check(json.loads(data)),
        'result':'pass'},indent=2))
