"""Run at repo root: python build/open_measure.py <source-root> <tag> full resume controls ..."""
from concurrent.futures import ThreadPoolExecutor
import ctypes
import json
from pathlib import Path
import subprocess
import sys
from threading import Event
from time import monotonic_ns
from unittest.mock import patch

root = Path(__file__).resolve().parent / 'open-fixed'
sources = Path(sys.argv[1]).resolve()
tag = sys.argv[2]

def memory():
    class Counters(ctypes.Structure):
        _fields_ = [('size',ctypes.c_uint),('faults',ctypes.c_uint)] + [
            (name, ctypes.c_size_t)
            for name in 'peak current peakPaged paged peakNonPaged nonPaged page peakPage'.split()
        ]
    counters = Counters()
    counters.size = ctypes.sizeof(counters)
    if not ctypes.windll.psapi.GetProcessMemoryInfo(
        ctypes.c_void_p(-1), ctypes.byref(counters), counters.size
    ):
        raise ctypes.WinError()
    return dict(peak=counters.peak, current=counters.current)

def measure(mode):
    sys.path.insert(0, str(sources))
    from tools.performance import pause_probe as probe
    import namisync
    assert Path(namisync.__file__).is_relative_to(sources)
    fixture = json.loads((root / 'control.json').read_text())
    paths = probe.AppPaths.from_root(root / 'app')
    result = dict(mode=mode, python=sys.version, tag=tag)
    with probe._desktop(paths) as (service, registry):
        task, = service._recovery.store.read()
        assert task.queue.held and not (task.queue.opening or task.queue.resuming or task.queue.audit_gap)
        ids = task.task_id, task.session_id
        state = registry._require_task(*ids)
        def open_task():
            if mode == 'resume':
                registry._open_input(state, release=True)
            else:
                registry.open_saved_task(*ids)
        result['before'] = memory()
        if mode == 'controls':
            store = type(service._recovery.store)
            original = store.load
            reading = Event()
            def load(*args, **kwargs):
                for frame in original(*args, **kwargs):
                    reading.set()
                    yield frame
            def control(name, callback):
                assert reading.wait(120)
                start = monotonic_ns()
                callback()
                end = monotonic_ns()
                result[name] = dict(offset_ns=start-t0, elapsed_ns=end-start, completion_ns=end-t0)
            with patch.object(store, 'load', load), ThreadPoolExecutor(2) as pool:
                rail = pool.submit(control, 'rail', registry.list_tasks)
                pause = pool.submit(control, 'pause_all', lambda:registry.control_all_tasks('pause'))
                t0 = monotonic_ns()
                open_task()
                result['elapsed_ns'] = monotonic_ns()-t0
                rail.result()
                pause.result()
        else:
            t0 = monotonic_ns()
            open_task()
            result['elapsed_ns'] = monotonic_ns()-t0
        result['after'] = memory()
        record = service._dispatcher.get(task.session_id)
        assert record.state == 'paused'
        recovered = record.checkpoint.materialize()
        ordered = tuple(service._dispatcher._item_events[task.session_id])
        result['state'] = probe._state(task, recovered, ordered)
        assert result['state'] == fixture['before'] == fixture['after']
        history = service.get_history_summary(task.request_id)
        assert history.session_id == task.session_id and history.completion_status == 'incomplete'
        assert history.item_count == 90000 and not (history.duplicate_item_count or history.rejected_event_count)
        assert not service._recovery.store.read()[0].queue.opening
    return result

if __name__ == '__main__':
    if sys.argv[3] == 'child':
        print(json.dumps(measure(sys.argv[4])))
    else:
        output = root / (tag + '.jsonl')
        with output.open('x') as report:
            for mode in sys.argv[3:]:
                line = subprocess.check_output(
                    [sys.executable,__file__,str(sources),tag,'child',mode], text=True,timeout=240,
                )
                data = json.loads(line)
                print(line.strip(),file=report,flush=True)
                print(data['mode'], data['elapsed_ns']/1e9, data['after']['peak']/2**20,
                      data.get('rail'), data.get('pause_all'), flush=True)
