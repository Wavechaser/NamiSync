"""Inventory cold construction process peaks. Timed acceptance is separate."""
import ctypes,gc,hashlib,json,os,platform,subprocess,sys,time
from pathlib import Path
here=Path(__file__).resolve().parent
if len(sys.argv)==1:
    with (here/'peaks.jsonl').open('x') as out:
        for case in ('base','information-heavy'):
            for i,k in enumerate('ABBAAB'):
                profile=here/f'peaks-{case}{i}'
                profile.mkdir()
                subprocess.run([sys.executable,'-B',__file__,case,'o32' if k=='A' else 'o33'],check=True,stdout=out,
                               env=os.environ|{'PYTHONHASHSEED':'7','LOCALAPPDATA':str(profile)})
    sys.exit()
case,tree=sys.argv[1:]
sys.path.insert(0,str(here/tree))
from tools.performance.inventory import fixture,correctness,build_inventory_projection
from tools.performance.plan import _ProcessMemoryCountersEx
rows,warnings=fixture(case)
gc.collect()
t=time.perf_counter()
p=build_inventory_projection(1,rows,warnings)
dt=time.perf_counter()-t
k=ctypes.WinDLL('kernel32')
k.GetCurrentProcess.restype=ctypes.c_void_p
v=_ProcessMemoryCountersEx()
v.cb=ctypes.sizeof(v)
if not ctypes.WinDLL('psapi').GetProcessMemoryInfo(ctypes.c_void_p(k.GetCurrentProcess()),ctypes.byref(v),v.cb):
    raise ctypes.WinError()
h=hashlib.sha256()
for n in p.nodes:
    h.update(repr((n.node_id,n.position,n.rel_path,n.parent_index,n.subtree_end,n.rollup,n.warning)).encode())
print(json.dumps(dict(case=case,product=json.loads((here/tree/'input.json').read_text()),tree=tree,pid=os.getpid(),
    runtime=sys.version,os=platform.version(),driver=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    peak=v.PeakPagefileUsage,private=v.PrivateUsage,seconds=dt,correct=correctness(p,rows,warnings,case),digest=h.hexdigest())))
