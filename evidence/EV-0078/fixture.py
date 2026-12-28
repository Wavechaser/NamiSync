"""Generate the shared pre-S38 pause. Also check exact Resume in this process."""
import json
from pathlib import Path
import sys
from unittest.mock import patch

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here / "before"))
from tools.performance import pause_probe as probe

assert __debug__ and Path(probe.__file__).is_relative_to(here / "before")
root = here / "open-fixed"
root.mkdir()
original = probe._state
seen = []

def capture(task, request, items):
    seen.append((request, items))
    return original(task, request, items)

with patch.object(probe, "_state", capture):
    data = probe.sample(root, 90001, 90000, 7)
assert len(seen) == 2 and seen[0] == seen[1]
seen.pop()
with probe._desktop(probe.AppPaths.from_root(root / "app")) as (service, registry):
    saved, = service._recovery.store.read()
    registry._open_input(registry._require_task(saved.task_id, saved.session_id), release=True)
    record = service._dispatcher.get(saved.session_id)
    assert record.state == "paused"
    assert (record.checkpoint.materialize(), tuple(service._dispatcher._item_events[saved.session_id])) == seen[0]
    history = service.get_history_summary(saved.request_id)
    assert history.session_id == saved.session_id and history.completion_status == "incomplete"
    assert history.item_count == 90000 and not (history.duplicate_item_count or history.rejected_event_count)
    assert not service._recovery.store.read()[0].queue.opening
data["exact_full_and_resume"] = True
(root / "control.json").write_text(json.dumps(data))
print(data["before"], data["db_bytes"], flush=True)
