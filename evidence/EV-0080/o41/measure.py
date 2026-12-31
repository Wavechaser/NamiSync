"""O41. Fresh source host, private desktop and profile per opening pair."""
from pathlib import Path
import ctypes as c, hashlib, importlib.metadata, json, os, platform, shutil, sqlite3, sys, time, uuid
from ctypes import wintypes as w

d = Path(__file__).resolve().parent
repo = d.parents[1]
web = repo/'tests/interfaces/web'
sys.path[:0] = [str(web), str(repo)]
from _headed_native import run_suspended, scenario_deadline, close_window
from _headed_cdp import NativeCdp, on_background_page_loaded

def digest(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()

def tree(folder):
    hashes = {p.relative_to(folder).as_posix():digest(p) for p in sorted(folder.rglob('*'))
              if p.is_file() and '__pycache__' not in p.parts}
    return hashlib.sha256(json.dumps(hashes,sort_keys=True).encode()).hexdigest()

def launch(variant, folder):
    folder.mkdir()
    shutil.copytree(d/'seed',folder/'data')
    (folder/'local').mkdir()
    desktop = 'Nami-O41-'+uuid.uuid4().hex
    user = c.WinDLL('user32',use_last_error=True)
    user.CreateDesktopW.restype = w.HANDLE
    user.CreateDesktopW.argtypes = [w.LPCWSTR,w.LPCWSTR,w.LPVOID,w.DWORD,w.DWORD,w.LPVOID]
    user.CloseDesktop.argtypes = [w.HANDLE]
    handle = user.CreateDesktopW(desktop,None,None,0,0x87,None)
    if not handle: raise c.WinError(c.get_last_error())
    try:
        with open(os.devnull,'rb') as inp, (folder/'log').open('wb') as log:
            rc = run_suspended([sys.executable, str(Path(__file__).resolve()),'child',variant,str(folder)],
                cwd=d/variant, desktop=desktop, environment={**os.environ,'LOCALAPPDATA':str(folder/'local'),
                'PYTHONUTF8':'1'}, streams=(inp,log,log),deadline=scenario_deadline(65))
        if rc: raise ValueError(rc,(folder/'log').read_text(errors='replace')[-1500:])
        return json.loads((folder/'sample.json').read_text())
    finally:
        user.CloseDesktop(handle)

def profile(pid):
    from tools.performance.resources import _KERNEL, _PSAPI, _Counters, read_process
    p = read_process(pid)
    h = _KERNEL.OpenProcess(0x1010,False,pid)
    try:
        ctr = _Counters()
        ctr.cb = c.sizeof(ctr)
        if not _PSAPI.GetProcessMemoryInfo(h,c.byref(ctr),ctr.cb): raise c.WinError()
        return dict(pid=pid,created=p['created'],cpu=p['cpu_100ns'],private=p['private'],peak=ctr.PeakPagefileUsage)
    finally:
        _KERNEL.CloseHandle(h)

helpers = r"""
const sleep = ms => new Promise(done => setTimeout(done,ms));
const until = async test => {
  for (let n=0;n<600;n++) { if(test()) return; await sleep(20); }
  throw Error('timeout '+test+' '+document.body.innerText.slice(0,400));
};
const visible = e => e?.checkVisibility();
const choose = id => document.querySelector('[data-action="pane-'+id+'"]').click();
const rows = () => [...document.querySelectorAll('.nami-data__list .nami-data-table__row:not(.nami-data-table__row--filler)')];
const historyReady = () => visible(document.querySelector('.nami-history .nami-history__list .nami-data-table__row:not(.nami-data-table__row--filler)'));
"""
setup = """
await until(()=>visible(document.querySelector('.nami-setup')));
document.querySelector('.nami-task-rail__history').click();
await until(historyReady);
await sleep(500);
return {width:innerWidth,height:innerHeight,scale:devicePixelRatio};
"""
opening = """
const api = window.pywebview.api, dispatch = api.dispatch;
const commands=[], states=[], shells=new Map();
let updates=0;
const snapshot = () => rows().map(row=>{
  const b=row.querySelector('[data-row-action]');
  if(!shells.has(row.dataset.shellId)) shells.set(row.dataset.shellId,shells.size+1);
  return [shells.get(row.dataset.shellId),row.dataset.selected,b.ariaLabel,b.title,b.ariaPressed,b.tabIndex,
    ...[...row.children].map(c=>[c.textContent,c.title])];
});
api.dispatch=function(request) {
  if(request.startsWith('{')){
    const {command,payload}=JSON.parse(request);
    commands.push([command,payload]);
    if(trace && command==='read_location_counts') states.push(snapshot());
  }
  return dispatch.apply(api,arguments);
};
// Each Locations decoration writes data-selected once. Initial detached
// row writes are counted by added row, subsequent writes by attribute.
const observer=new MutationObserver(records=>{
  for(const r of records){
    if(r.type==='attributes' && r.target.matches('.nami-data__list [data-shell-id]')) updates++;
    for(const node of r.addedNodes) if(node.matches?.('.nami-data__list .nami-data-table__row[data-shell-id]')) updates++;
  }
});
if(trace) observer.observe(document.body,{subtree:true,childList:true,attributes:true,attributeFilter:['data-selected']});
if(!historyReady()) throw Error('not History');
const start=performance.now();
choose('locations');
await until(()=>rows().length===32 && rows().every(row=>row.children[3].textContent!=='…'));
const load=performance.now()-start;
await sleep(2400);
const elapsed=performance.now()-start;
observer.disconnect();
api.dispatch=dispatch;
states.push(snapshot());
return {commands,states,updates,load,elapsed,shells:shells.size};
"""

def child(variant,folder):
    from unittest.mock import patch
    sys.path.insert(0,str(d/variant))
    import namisync
    from namisync.interfaces.web import host
    from namisync.interfaces.web.paths import AppPaths
    assert Path(namisync.__file__).resolve().parent == d/variant/'namisync'
    report={'variant':variant,'source':tree(d/variant/'namisync'),'seed':tree(folder/'data')}
    retained=[]
    errors=[]
    original=host._configure_window_appearance
    def configure(window,*args,**kwargs):
        controller=original(window,*args,**kwargs)
        def close():
            close_window(window.native.Handle.ToInt64())
        def fail(error,*details):
            errors.append(str(error))
            close()
        def drive():
            core=window.native.browser.webview.CoreWebView2
            report['webview']=str(core.Environment.BrowserVersionString)
            def renderer():
                pid, = [int(p.ProcessId) for p in core.Environment.GetProcessInfos() if str(p.Kind)=='Renderer']
                return pid
            cdp=NativeCdp(window.native,core,retained,fail)
            def do(script,callback):
                def receive(value):
                    if 'error' in value: raise ValueError(value)
                    callback(value)
                cdp.evaluate('(async()=>{try{'+helpers+script+'}catch(e){return {error:String(e),stack:e.stack}}})()',receive,'drive')
            def ready(view):
                report['view']=view
                report['host_before']=profile(os.getpid())
                report['before']=profile(renderer())
                do('const trace=false;'+opening,timed)
            def timed(value):
                report['after']=profile(renderer())
                report['host_after']=profile(os.getpid())
                report['timed']=value
                do("choose('history');await until(historyReady);await sleep(500);return {}",
                   lambda _:do('const trace=true;'+opening,traced))
            def traced(value):
                report['trace']=value
                close()
            do(setup,ready)
        on_background_page_loaded(window,retained,drive,fail)
        return controller
    with patch.object(host,'_configure_window_appearance',configure):
        code=host.run_desktop(AppPaths.from_root(folder/'data'),
            host.DesktopInstanceIdentity('Local\\Nami-O41-'+uuid.uuid4().hex,'Locations comparison'),
            startup_error=errors.append)
    if errors or code or 'trace' not in report: raise ValueError(errors,code)
    for kind in ['timed','trace']:
        obs=report[kind]
        obs['state_hashes']=[hashlib.sha256(json.dumps(s).encode()).hexdigest() for s in obs['states']]
        obs['progress']=[''.join({'1':'1','…':'.'}.get(row[9][0],'?') for row in s) for s in obs['states']]
        obs['last']=[row[6][0] for row in obs['states'][-1]]
        obs['counts']=[row[0] for row in obs['states'][-1][0][9:]]
        del obs['states']
    (folder/'sample.json').write_text(json.dumps(report))

if __name__=='__main__':
    if sys.argv[1]=='child': child(sys.argv[2],Path(sys.argv[3]))
    else:
        root=d/sys.argv[1]
        root.mkdir()
        driver=['measure.py','seed.py','validate.py']
        files=[d/name for name in driver]+[web/'_headed_cdp.py',web/'_headed_native.py',repo/'tools/performance/resources.py']
        raw={'base':'6695deb05988aafd658d1072c921002f590c8a06','source':{v:tree(d/v/'namisync') for v in 'AB'},
            'data_js':{v:digest(d/v/'namisync/interfaces/web/assets/data.js') for v in 'AB'},
            'seed':tree(d/'seed'),'fixture':tree(d/'fixtures'),'producer':{p.name:digest(p) for p in files},
            'platform':platform.platform(),'windows':str(sys.getwindowsversion()),'cpu':platform.processor(),
            'python':sys.version,'executable':digest(Path(sys.executable)),'sqlite':sqlite3.sqlite_version,
            'packages':{p:importlib.metadata.version(p) for p in ['pywebview','pythonnet']},'samples':[]}
        for n,v in enumerate(sys.argv[2]):
            print(n,v,flush=True)
            raw['samples'].append(launch(v,root/f'{n}{v}'))
            (root/'raw.json').write_text(json.dumps(raw,separators=(',',':')))
