"""Bounded desktop row identities and explicit native gestures."""

from collections import OrderedDict
from threading import Lock
from uuid import uuid4

from namisync.workflows import ShellPath


class ShellRows:
    """Flat pages lack the review trees' durable node indexes."""

    def __init__(self):
        self._lock = Lock()
        self._rows = OrderedDict()

    def remember(self, paths: dict[str, ShellPath], key=None):
        key = key or uuid4().hex
        with self._lock:
            self._rows[key] = paths
            self._rows.move_to_end(key)
            # Two full database listings, including both roles and file kinds.
            if len(self._rows) > 2048:
                self._rows.popitem(last=False)
        return key

    def resolve(self, registry, row):
        if "task_id" in row:
            return registry.shell_paths(**row)
        with self._lock:
            if "key" in row:
                return self._rows.get(row["key"], {})
            return {side: self._rows[key][side] for side, key in row.items()}

    def invoke(self, registry, perform, payload):
        action, row, side = payload
        try:
            paths = self.resolve(registry, row)
            if action == "list":
                return list(paths)
            subject = paths[side]
            if action == "copy":
                path = subject.text or "\\"
            else:
                state, path = subject.check()
                if action == "check":
                    return state
                if state != ("parent" if action == "parent" else "present"):
                    return "missing" if state == "parent" else "changed" if state == "present" else state
                if self.resolve(registry, row).get(side) != subject:
                    return "changed"
        except (LookupError, ValueError):
            return [] if action == "list" else "changed"
        return "done" if perform and perform(action, path) else "failed"
