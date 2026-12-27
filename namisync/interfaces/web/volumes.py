"""One desktop snapshot, bounded by Windows' set of drive letters."""

from dataclasses import asdict
from threading import Lock, Thread
from time import monotonic

from namisync.workflows import ShellPath, VolumeOverview, read_volume, volume_roots


class _Read(Thread):
    def __init__(self, root: str) -> None:
        super().__init__(daemon=True, name=f"volume-{root[0]}")
        self.root = root
        self.deadline = monotonic() + 3
        self.result: VolumeOverview | None = None
        self.removed = False
        self.shell_id = None
        self.shell_volume = None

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
        del value["volume_id"]
        for key in ("free", "total"):
            if value[key] is not None:
                value[key] = str(value[key])
        return {"letter": letter, **value}


class VolumeQueries:
    """Never join a drive worker. Refresh also retains temporarily unmapped reads."""

    def __init__(self, shell_rows) -> None:
        self._shell_rows = shell_rows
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
            result = []
            for root in self._roots:
                worker = self._reads[root]
                row = worker.row()
                volume = worker.result.volume_id if row["state"] == "ready" else None
                if worker.shell_id is None or worker.shell_volume != volume:
                    worker.shell_id = self._shell_rows.remember({"item": ShellPath(root, volume)})
                    worker.shell_volume = volume
                row["shell_id"] = worker.shell_id
                result.append(row)
            return result
