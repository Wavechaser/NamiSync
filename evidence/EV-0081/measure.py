"""One isolated desktop registry. Use with seed.py and run.py."""
import ctypes, datetime, enum, gc, hashlib, json, os, platform, sys, tracemalloc, types
from collections import Counter, deque
from dataclasses import fields, is_dataclass, replace
from pathlib import Path
from time import perf_counter

here = Path(__file__).resolve().parent
source, fixture, mode, tag = sys.argv[1:]
run = here / 'runs' / tag
run.mkdir(parents=True)
os.environ['LOCALAPPDATA'] = str(run)
sys.path[:0] = [str(here/source), str(here/source/'tests'), str(here/source/'tests/interfaces/web')]
from namisync.interfaces.service import NamiSyncService
from namisync.interfaces.web.drain import TaskRegistry
from namisync.workflows import LocationCandidate
from tests.interfaces.web._drain_fixtures import _start
from tools.performance.plan import _ProcessMemoryCountersEx
root = here / fixture
count = 100000 if fixture == 'large' else 300

def memory():
    k = ctypes.WinDLL('kernel32')
    k.GetCurrentProcess.restype = ctypes.c_void_p
    v = _ProcessMemoryCountersEx()
    v.cb = ctypes.sizeof(v)
    if not ctypes.WinDLL('psapi').GetProcessMemoryInfo(ctypes.c_void_p(k.GetCurrentProcess()), ctypes.byref(v), v.cb):
        raise ctypes.WinError()
    return v.PrivateUsage, v.PeakPagefileUsage

def size(obj):
    seen = set()
    stack = [obj]
    total = 0
    while stack:
        o = stack.pop()
        t = type(o)
        if id(o) in seen or isinstance(o, (type, enum.Enum)):
            continue
        if t not in (str, int, float, bytes, bool, type(None), bytearray, datetime.datetime, datetime.timedelta, Path,
                     tuple, list, dict, set, frozenset, types.MappingProxyType, deque, types.SimpleNamespace, types.MethodType) and not t.__module__.startswith('namisync'):
            continue
        seen.add(id(o))
        total += sys.getsizeof(o)
        if t not in (str, int, float, bytes, bool, type(None)):
            stack.extend(gc.get_referents(o))
    return total

def end(start):
    rev = None
    while True:
        p = reg.read_task_snapshot(start.task_id, start.session_id, after_revision=rev)
        rev = p['revision']
        if p['terminal_result'] is not None:
            assert p['session_state'] == 'completed', str(p)[:1500]
            reg.release_terminal_session(start.task_id, start.session_id, rev)
            return start
        assert perf_counter() - began < 7200

def digest(view):
    h = hashlib.sha256()
    nodes = view.projection.nodes
    for n in nodes:
        if inv:
            value = n.rel_path, n.row_kind, n.position, n.size, n.rollup, n.recall
        else:
            value = (n.display, n.rel_path_key, n.position, n.depth, n.parent_index, n.subtree_end, n.operation_kind,
                     n.selection, n.selected_operation_count, n.selection_exclusion_reason, n.size, n.recall, n.dependency_count)
        h.update(repr(value).encode())
    return h.hexdigest()

with NamiSyncService(run/'ledger.db', run/'history.db') as service:
    service.initialize_database_contracts()
    reg = TaskRegistry(service)
    gc.collect()
    before = memory()[0]
    began = perf_counter()
    inv = mode in ('inventory', 'checked')
    path = str(root/'source')
    if inv:
        shell = reg.create_task_shell('1'*32).task_id
        task = end(reg.start_setup_inventory(shell, LocationCandidate.literal(path), command_id='2'*32, wire_intent=('start-inventory',shell)))
        summary = reg.open_inventory_view(task.task_id)
        if mode == 'checked':
            v = reg.set_inventory_selection(shell,summary['request_id'],expected_revision=summary['view_revision'],node_id=None,selected=True)
            end(reg.start_inventory_integrity(shell,v['request_id'],expected_revision=v['view_revision'],mode='baseline',scope='selected',
                    accept_current_evidence=False,command_id='3'*32,wire_intent=('baseline',shell)))
            summary = reg.open_inventory_view(shell)
        view = reg._inventory_views[task.task_id]
        window = reg.get_inventory_window
    else:
        target = root/('repeat' if mode == 'repeat' else 'empty')
        if mode == 'executed':
            target = run/'target'
            target.mkdir()
        task = end(_start(reg,source=path,target=str(target),options=replace(service.read_setup_options(),verify_after_execute=mode=='executed')))
        summary = reg.open_plan_view(task.task_id)
        if mode == 'executed':
            print(tag,'executing',perf_counter()-began,flush=True)
            end(reg.start_execution(task.task_id, request_id=task.request_id,expected_revision=0,destructive_acknowledged=False,
                                    command_id='5'*32,wire_intent=('execute',task.task_id)))
            summary = reg.open_plan_view(task.task_id)
        view = reg._plan_views[task.task_id]
        window = reg.get_plan_window
    def read():
        return window(task.task_id,expected_revision=view.view_revision,offset=0,limit=256)
    assert len(read()['rows']) == 256
    elapsed = perf_counter() - began
    gc.collect()
    private, peak = memory()
    result = dict(mode=mode,tag=tag,source=source,files=count,rows=len(view.projection.nodes)-1,seconds=elapsed,
                  private=private,empty=before,peak=peak,pid=os.getpid(),python=sys.version,windows=platform.version())
    if mode == 'select':
        node = next(n.node_id for n in view.projection.nodes if n.operation_kind == 'copy')
        actions = []
        for i, selected in enumerate([False,True,False,True]):
            gc.collect()
            tracemalloc.start()
            t = perf_counter()
            kwargs = dict(expected_view_revision=view.view_revision,selected=selected,command_id=f'{11+i:032x}')
            if i<2:
                r = reg.mutate_plan_selection(task.task_id,expected_revision=view.selection_revision,node_id=node,**kwargs)
            else:
                r = reg.mutate_plan_scope(task.task_id,expected_selection_revision=view.selection_revision,**kwargs)
            dt = perf_counter()-t
            high = tracemalloc.get_traced_memory()[1]
            tracemalloc.stop()
            if not i:
                result['bytes'] = size(reg)
            actions.append([dt,high,view.selection_revision,len(view.projection.selected_operation_ids),digest(view)])
        result['actions']=actions
    else:
        result['bytes']=size(reg)
    result['digest']=digest(view)
    if inv:
        result['evidence']=sum(n.row is not None and n.row.attestation is not None for n in view.projection.nodes)
        t=perf_counter()
        for _ in range(100):
            read()
        result['windows']=perf_counter()-t
    else:
        a=service.get_plan(task.request_id)
        result['ops']=dict(Counter(op.kind.value for op in a.plan.operations))
        result['fingerprint']=str(a.plan.fingerprint)
    if mode=='executed':
        state=reg._tasks[task.task_id]
        result['results']=[len(state.execution_operation_results),len(state.execution_integrity_results)]
    if mode=='checked':
        result['results']=[len(reg._tasks[task.task_id].ordinary_integrity.items)]
    (run/'raw.json').write_text(json.dumps(result))
    print(tag,'done',result,flush=True)
    reg.begin_close()
