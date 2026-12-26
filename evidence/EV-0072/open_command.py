"""Time a Resume through acceptance. Hold worker custody until re-paused."""
import json
import sys
from threading import Event
from time import monotonic_ns
from open_measure import memory, root, sources, tag

sys.path.insert(0, str(sources))
from namisync.core.session import Canceled
from tools.performance import pause_probe as probe


class Busy:
    entered = Event()

    def acquire(self, resources, canceled, on_external_wait=None):
        self.entered.set()
        while not canceled():
            Event().wait(0.01)
        raise Canceled()


with probe._desktop(probe.AppPaths.from_root(root / 'app')) as (service, registry):
    saved, = service._recovery.store.read()
    assert saved.queue.held and not (saved.queue.opening or saved.queue.resuming)
    service._dispatcher._lock_provider = Busy()
    start = monotonic_ns()
    result = registry.control_execution(saved.task_id, saved.session_id, 'resume')
    elapsed = monotonic_ns() - start
    peak = memory()['peak']
    assert result.accepted and Busy.entered.wait(10)
    assert service.prepare_desktop_exit() == probe.DesktopExit(active=1, paused=1)
    assert service._recovery.store.read() == (saved,)
    record = service._dispatcher.get(saved.session_id)
    assert record.state == 'paused'
    history = service.get_history_summary(saved.request_id)
    assert history.completion_status == 'incomplete' and history.item_count == 90000
    assert not (history.duplicate_item_count or history.rejected_event_count)
    assert probe._state(saved, record.checkpoint.materialize(),
                        service._dispatcher._item_events[saved.session_id]) == json.loads(
                            (root / 'control.json').read_text())['before']
print(json.dumps(dict(revision=tag, elapsed_ns=elapsed, peak_bytes=peak, accepted=True)))
