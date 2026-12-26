"""Check both openings in the same child as the original pre-close values."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import sys
from unittest.mock import patch

source = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(source))
from tools.performance import pause_probe as probe

state = probe._state
seen = []
def capture(task, request, items):
    seen.append((request, items))
    return state(task, request, items)

with TemporaryDirectory(dir='build') as folder:
    root = Path(folder).resolve()
    with patch.object(probe, '_state', capture):
        sample = probe.sample(root, 90001, 90000, 7)
    assert len(seen) == 2 and seen[0] == seen[1]
    seen.pop()
    with probe._desktop(probe.AppPaths.from_root(root / 'app')) as (service, registry):
        task, = service._recovery.store.read()
        registry._open_input(registry._require_task(task.task_id, task.session_id), release=True)
        record = service._dispatcher.get(task.session_id)
        assert record.state == 'paused'
        recovered = record.checkpoint.materialize()
        ordered = tuple(service._dispatcher._item_events[task.session_id])
        assert (recovered, ordered) == seen[0]
        assert state(task, recovered, ordered) == sample['before']
        history = service.get_history_summary(task.request_id)
        assert history.session_id == task.session_id and history.completion_status == 'incomplete'
        assert history.item_count == 90000 and not (history.duplicate_item_count or history.rejected_event_count)
        assert not service._recovery.store.read()[0].queue.opening
    print(json.dumps(dict(full=True, resume=True, history=True, **sample['before'])))
