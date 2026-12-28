"""Check identical objects across revisions and paths on the one shared pause."""
import copyreg
import json
from pathlib import Path
import pickle
import subprocess
import sys
from types import MappingProxyType

here = Path(__file__).resolve().parent
baseline = len(sys.argv) > 1
source = here / "before" if baseline else Path.cwd()
sys.path.insert(0, str(source))
from tools.performance import pause_probe as probe

assert __debug__ and Path(probe.__file__).is_relative_to(source)
root = here / "open-fixed"
expected = json.loads((root/"control.json").read_bytes())["before"]

def restore(release):
    with probe._desktop(probe.AppPaths.from_root(root/"app")) as (service, registry):
        saved, = service._recovery.store.read()
        ids = saved.task_id, saved.session_id
        if release:
            registry._open_input(registry._require_task(*ids), release=True)
        else:
            registry.open_saved_task(*ids)
        assert (saved.task_id in registry._plan_views) == (not release)
        record = service._dispatcher.get(saved.session_id)
        assert record.state == "paused" and not service._recovery.store.read()[0].queue.opening
        checkpoint = record.checkpoint.materialize()
        items = tuple(service._dispatcher._item_events[saved.session_id])
        assert probe._state(saved, checkpoint, items) == expected
        history = service.get_history_summary(saved.request_id)
        assert history.session_id == saved.session_id and history.completion_status == "incomplete"
        assert history.item_count == 90000 and not (history.duplicate_item_count or history.rejected_event_count)
        return checkpoint, items, history

if baseline:
    # Mapping proxies in private derived indexes are not picklable.
    copyreg.pickle(MappingProxyType, lambda proxy: (dict, (dict(proxy),)))
    original = restore(False)
    assert restore(True) == original
    pickle.dump(original, sys.stdout.buffer)
else:
    # Only consume the immediate trusted child, never a file or an external input.
    original = pickle.loads(subprocess.check_output([sys.executable, "-B", __file__, "A"], timeout=300))
    assert restore(False) == original
    assert restore(True) == original
    print(json.dumps(dict(full=True, resume=True, history=True, shared=expected)))
