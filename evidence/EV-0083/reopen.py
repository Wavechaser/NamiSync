"""Save once, then reopen copies of the very same pause. Use run.py freeze first."""
from pathlib import Path
from hashlib import sha256
from time import perf_counter
from collections import deque
import ctypes, datetime, enum, gc, json, os, platform, shutil, sqlite3, subprocess, sys, types

if not __debug__: raise RuntimeError('requires assertions')
here=Path(__file__).resolve().parent
_,work,action,*args=sys.argv
folder=here/work
def digest(p):
    return sha256(p.read_bytes()).hexdigest()
if action=='run':
    with (folder/'samples.jsonl').open('x') as log:
        for i,k in enumerate('ABBAAB',1):
            for mode in ('open','resume'):
                subprocess.run([sys.executable,'-B',__file__,work,mode,args[k=='B'],f'{mode}-{k}{i}'],
                               env=os.environ|{'PYTHONHASHSEED':'7'},stdout=log,check=True)
    sys.exit()
source,argument=args
where=folder/('fixture' if action=='save' else argument)
where.mkdir(parents=True)
os.environ['LOCALAPPDATA']=str(where/'local')
sys.path.insert(0,str(here/source))
from tools.performance import pause_probe as probe
from tools.performance.plan import _ProcessMemoryCountersEx
from namisync.workflows.queued import _pause
from namisync.core.planning import plan_fingerprint
measure=(here/'measure.py').read_text()
exec(measure[measure.index('def memory('):measure.index('def end(')])
def signature(record,items):
    execution,started,delta=record.checkpoint.saved_state()
    assert plan_fingerprint(execution.plan)==execution.plan.fingerprint
    assert delta.verify_after_execute and len(execution.selection)==len(execution.plan.operations)
    h=sha256()
    for frame in _pause(execution,started,delta,items):
        h.update(len(frame).to_bytes(8,'big'))
        h.update(frame)
    return h.hexdigest()
def identities():
    return dict(product=json.loads((here/source/'input.json').read_bytes()),python=sys.version,
                windows=platform.version(),sqlite=sqlite3.sqlite_version,interpreter=digest(Path(sys.executable)),
                probe=digest(Path(probe.__file__)),producer=digest(Path(__file__)),measure=digest(here/'measure.py'))
if action=='save':
    # Use the existing producer through the actual exit, capture the original
    # before close and leave this fixture untouched after the service exits.
    text=Path(probe.__file__).read_text()
    script=text[text.index('def sample('):text.index('    closed = monotonic_ns()')]
    script+='        return before, signature(record,items)\n'
    ns=vars(probe).copy()|{'signature':signature}
    exec(script,ns)
    rows=int(argument)
    before,value=ns['sample'](where,rows,rows-1,7)
    files={p.name:digest(p) for p in (where/'app').iterdir() if p.is_file()}
    fixture=dict(state=before,pause=value,files=files,**identities())
    (folder/'fixture.json').write_text(json.dumps(fixture,indent=1))
    print(before)
    sys.exit()

fixture=json.loads((folder/'fixture.json').read_bytes())
paths=probe.AppPaths.from_root(where/'app')
shutil.copytree(folder/'fixture'/'app',paths.root)
assert {p.name:digest(p) for p in paths.root.iterdir() if p.is_file()}==fixture['files']
with probe._desktop(paths) as (service,registry):
    task,=service._recovery.store.read()
    queue=task.queue
    assert queue.started_at and queue.held and not (queue.opening or queue.resuming or queue.audit_gap)
    entry=registry._tasks[task.task_id]
    gc.collect()
    start=perf_counter()
    if action=='open':
        registry.open_saved_task(task.task_id,task.session_id)
    else:
        assert action=='resume'
        # Exactly the reconstruction in control_execution before worker dispatch.
        registry._open_input(entry,release=True)
    seconds=perf_counter()-start
    private,peak=memory()
    record=service._dispatcher.get(task.session_id)
    assert record.state=='paused' and ((task.task_id in registry._plan_views)==(action=='open'))
    items=tuple(service._dispatcher._item_events[task.session_id])
    gc.collect()
    artifact=service._runtime._plans[task.execution.plan_request_id]
    assert artifact.plan is record.checkpoint.plan
    sizes=dict(plan=size(artifact.plan),retained=size((artifact,record.checkpoint,items)),
               registry=size((registry,record.checkpoint,items)))
    value=signature(record,items)
    restored=probe._state(task,record.checkpoint.materialize(),items)
    assert value==fixture['pause'] and restored==fixture['state']
    hist=service.get_history_summary(task.request_id)
    assert hist.session_id==task.session_id and hist.completion_status=='incomplete'
    assert hist.item_count==restored['items'] and not (hist.duplicate_item_count or hist.rejected_event_count)
    assert len(entry.execution_operation_results)==hist.item_count
    print(json.dumps(dict(mode=action,tag=argument,pid=os.getpid(),source=source,private=private,peak=peak,
             seconds=seconds,history=hist.item_count,pause=value,state=restored,**sizes,**identities())))

