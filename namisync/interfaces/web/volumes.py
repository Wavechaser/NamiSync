"""One desktop snapshot, bounded by Windows' set of drive letters."""

from dataclasses import asdict
from threading import Lock, Thread
from time import monotonic

from namisync.workflows import VolumeOverview, read_volume, volume_roots


class _Read(Thread):
    def __init__(self, root: str) -> None:
        super().__init__(daemon=True, name=f"volume-{root[0]}")
        self.root = root
        self.deadline = monotonic() + 3
        self.result: VolumeOverview | None = None
        self.removed = False

    def run(self) -> None:
        try:
            self.result = read_volume(self.root)
        except OSError:
            pass

    def row(self) -> dict[str, object]:
        letter = self.root[0]
        if self.is_alive() or self.removed:
            return {"letter": letter, "state": "reading" if monotonic() < self.deadline else "late"}
        if self.result is None:
            return {"letter": letter, "state": "unknown"}
        value = asdict(self.result)
        for key in ("free", "total"):
            if value[key] is not None:
                value[key] = str(value[key])
        return {"letter": letter, **value}


class VolumeQueries:
    """Never join a drive worker. Refresh also retains temporarily unmapped reads."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._reads: dict[str, _Read] = {}
        self._roots: tuple[str, ...] = ()

    def snapshot(self, refresh: bool) -> list[dict[str, object]]:
        with self._lock:
            if refresh:
                self._roots = volume_roots()
                for root, worker in self._reads.items():
                    if root not in self._roots:
                        worker.removed = True
            for root in self._roots:
                current = self._reads.get(root)
                if current is None or ((refresh or current.removed) and not current.is_alive()):
                    worker = _Read(root)
                    worker.start()
                    self._reads[root] = worker
            return [self._reads[root].row() for root in self._roots]
