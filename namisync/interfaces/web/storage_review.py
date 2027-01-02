"""A snapshot folder chart and a flat window over the current listing."""

from dataclasses import dataclass
from heapq import nsmallest
from threading import BoundedSemaphore, Lock, Thread

from namisync.interfaces.task_port import TASK_EFFECT_CAPACITY
from namisync.workflows import ShellPath, StorageSnapshot
from namisync.workflows.views import checked_path_key

from .review_view import next_revision
from .visible_sequence import visible_window_range


COLUMNS = ("filename", "size", "modified", "contents")
CHART_LEVELS = 4
CHART_FOLDERS_PER_LEVEL = 5
# A stuck native read can outlive its tab. Bound those workers across replacements.
_READS = BoundedSemaphore(TASK_EFFECT_CAPACITY)


def _listing(snapshot, index):
    if not snapshot.folders[index].listed:
        return snapshot.failed_listing(index, "unavailable")
    result = []

    def read():
        try:
            result.append(snapshot.listing(index))
        finally:
            _READS.release()

    if _READS.acquire(blocking=False):
        worker = Thread(target=read, daemon=True, name="storage-listing")
        try:
            worker.start()
        except RuntimeError:
            _READS.release()
            raise
        worker.join(4)
        if worker.is_alive():
            return snapshot.failed_listing(index, "timeout")
        return result[0] if result else snapshot.failed_listing(index, "incomplete")
    return snapshot.failed_listing(index, "busy")


def _id(index):
    return f"node-{index:032x}"


def _number(value):
    return None if value is None else str(value)


def _chart(snapshot, root):
    folders = snapshot.folders
    total = folders[root].allocated
    if not total:
        return []
    blocks = []
    parents = {root: 0}
    for depth in range(CHART_LEVELS):
        # At most 50 disjoint subtrees can meet the 2% threshold. Keep no
        # second index of the census and break cross-parent ties by position.
        candidates = []
        # Attribute gaps to the remainder only if they are outside a drawn child.
        unread = {p: int(folders[p].incomplete) for p in parents}
        for p, start in parents.items():
            for i in snapshot.child_range(p):
                d = folders[i]
                unread[p] += d.unread
                if d.allocated and d.allocated * 50 >= total:
                    candidates.append((-d.allocated, checked_path_key(d.name), d.name, start, i))
        children = {p: [] for p in parents}
        for *_, i in sorted(candidates)[:CHART_FOLDERS_PER_LEVEL]:
            d = folders[i]
            children[d.parent].append(i)
            unread[d.parent] -= d.unread

        next_parents = {}
        for p, start in parents.items():
            if depth and not children[p]:
                continue
            parent_id = None if p == root else _id(p)
            offset = start
            logical = folders[p].size
            for i in children[p]:
                d = folders[i]
                next_parents[i] = offset
                blocks.append({"node_id": _id(i), "parent_id": parent_id, "name": d.name,
                               "depth": depth, "offset": str(offset), "size": str(d.allocated),
                               "logical": str(d.size), "unread": d.unread})
                offset += d.allocated
                logical -= d.size
            remainder = start + folders[p].allocated - offset
            if remainder:
                blocks.append({"node_id": None, "parent_id": parent_id, "name": None,
                               "depth": depth, "offset": str(offset), "size": str(remainder), "logical": str(logical),
                               "unread": bool(unread[p])})
        if not next_parents:
            break
        parents = next_parents
    return blocks


@dataclass(frozen=True, slots=True)
class _Row:
    index: int
    kind: str
    name: str
    size: int | None
    logical: int | None
    modified: int | None = None
    files: int = 0
    folders: int = 0
    owned: bool = False
    cloud: bool = False
    unread: bool = False

    def value(self, column):
        if column == "contents":
            return self.files + self.folders if self.kind == "folder" and self.size is not None else None
        return self.size if column == "size" else self.modified

    def wire(self, position, total):
        return {
            "node_id": _id(self.index), "display": self.name, "depth": 0,
            "is_container": self.kind == "folder", "visible_index": position,
            "parent_visible_index": None, "first_child_visible_index": None,
            "position_in_set": position + 1, "set_size": total, "expanded": None,
            "kind": self.kind, "size": _number(self.size), "logical": _number(self.logical),
            "modified": _number(self.modified),
            "files": self.files, "folders": self.folders, "owned": self.owned,
            "cloud": self.cloud, "unread": self.unread,
        }


class StorageReview:
    def __init__(self, snapshot: StorageSnapshot):
        self.snapshot = snapshot
        self.lock = Lock()
        self.revision = 0
        self.focus = None

    def _show(self, index, column, direction):
        snapshot = self.snapshot
        retry = (index == self.focus and self.listing.error is not None
                 and (column, direction) == (self.column, self.direction))
        listing = _listing(snapshot, index) if index != self.focus or retry else self.listing
        if listing.limited:
            column, direction = "size", "descending"
        rows = []
        trash = None
        for i in listing.children:
            d = snapshot.folders[i]
            if index == 0 and d.owned and not d.skipped:
                trash = _id(i)
            rows.append(_Row(i, "skipped" if d.skipped else "folder", d.name, d.allocated, d.size, d.modified,
                             d.files, d.folders, d.owned, d.cloud, d.unread))
        start = len(snapshot.folders)
        for i, f in enumerate(listing.files, start):
            rows.append(_Row(i, "file", f.name, f.allocated, f.size, f.modified, owned=f.owned,
                             cloud=f.cloud, unread=f.allocated is None))
        descending = direction == "descending"
        rows.sort(key=lambda row: (checked_path_key(row.name), row.name),
                  reverse=column == "filename" and descending)
        if column == "filename":
            rows.sort(key=lambda row: row.kind not in ("folder", "skipped"))
        else:
            def key(row):
                value = row.value(column)
                return value is None, -value if descending and value is not None else value

            rows.sort(key=key)
        if listing.omitted_files:
            rows.append(_Row(start + len(listing.files), "omitted", "Other files",
                             listing.omitted_bytes, listing.omitted_logical, files=listing.omitted_files))
        if index != self.focus:
            self.chart_root, self.chart, self.siblings = self._layout(index)
        self.trash_node_id = trash
        self.focus, self.listing, self.rows = index, listing, rows
        self.column, self.direction = column, direction

    def _layout(self, focus):
        folders = self.snapshot.folders
        parent = folders[focus].parent
        if parent is None:
            return None, _chart(self.snapshot, focus), []
        node_id = _id(focus)
        for root in (folders[parent].parent, parent):
            if root is not None and folders[focus].allocated:
                chart = _chart(self.snapshot, root)
                if any(block["node_id"] == node_id for block in chart):
                    return self._totals(root), chart, []

        # These links sit outside the byte partition. Keep only the largest
        # measured siblings, even when none clears the parent's 2% threshold.
        candidates = (
            (-d.allocated, checked_path_key(d.name), d.name, i)
            for i in self.snapshot.child_range(parent)
            if i != focus and (d := folders[i]).allocated
        )
        siblings = [{"node_id": _id(i), "name": name, "size": str(-size), "unread": folders[i].unread}
                    for size, _, name, i in nsmallest(CHART_FOLDERS_PER_LEVEL, candidates)]
        return None, _chart(self.snapshot, focus), siblings

    def _totals(self, index):
        folder = self.snapshot.folders[index]
        volume = index == 0 and self.snapshot.volume
        return {
            "size": _number(folder.allocated), "logical": _number(folder.size), "unread": folder.unread,
            "volume": volume, "scanned": _number(self.snapshot.scanned) if volume else None,
            "capacity": _number(self.snapshot.capacity) if volume else None,
            "used": _number(self.snapshot.used) if volume else None,
        }

    def shell_paths(self, node_id):
        index = int(node_id[5:], 16)
        snapshot = self.snapshot
        auth = snapshot.root.authority
        folder = ShellPath(snapshot.path(self.focus), auth.expected_volume_id, auth.reviewed_anchor)
        if index < len(snapshot.folders):
            if snapshot.folders[index].parent != self.focus:
                return {}
            name = snapshot.folders[index].name
        else:
            name = self.listing.files[index - len(snapshot.folders)].name
        return {"item": folder.child(name)}

    def summary(self):
        if self.focus is None:
            self._show(0, "filename", "ascending")
        crumbs = []
        i = self.focus
        while i:
            d = self.snapshot.folders[i]
            crumbs.append({"node_id": _id(i), "name": d.name})
            i = d.parent
        folder = self.snapshot.folders[self.focus]
        return {
            "view_revision": self.revision, "sort_column": self.column, "sort_direction": self.direction,
            "crumbs": crumbs[::-1], "total": len(self.rows), "files": folder.files,
            "folders": folder.folders, **self._totals(self.focus), "changed": self.listing.changed,
            "link_error": self.snapshot.link_error if self.focus == 0 else None,
            "limited": self.listing.limited, "listing_error": self.listing.error,
            "chart_root": self.chart_root, "chart": self.chart, "siblings": self.siblings,
            "trash_node_id": self.trash_node_id,
        }

    def update(self, *, expected_revision, sort_column, sort_direction, focus_node_id):
        if expected_revision == self.revision:
            index = 0 if focus_node_id is None else int(focus_node_id[5:], 16)
            if index >= len(self.snapshot.folders) or self.snapshot.folders[index].skipped:
                raise ValueError("Storage folder is unavailable")
            revision = next_revision(self.revision)
            self._show(index, sort_column, sort_direction)
            self.revision = revision
        return self.summary()

    def window(self, *, expected_revision, offset, limit, anchor_node_id):
        if self.focus is None or expected_revision != self.revision:
            raise ValueError("Storage view changed")
        total = len(self.rows)
        anchor = None
        if anchor_node_id is not None:
            index = int(anchor_node_id[5:], 16)
            anchor = next((i for i, row in enumerate(self.rows) if row.index == index), None)
        rows = [self.rows[i].wire(i, total) for i in visible_window_range(total, offset, limit)]
        return {"view_revision": self.revision, "offset": offset, "total": total, "rows": rows,
                "anchor_node_id": anchor_node_id, "anchor_visible_index": anchor}
