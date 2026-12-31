"""From the checkout root: python <record>/measure.py build/o40/run1."""
import ctypes
from collections import Counter
import dataclasses
from enum import Enum
import gc
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
from time import perf_counter
from types import MappingProxyType
import zipfile


BASE = "0aca9a97838c34100c6ef901900df153f6d8289f"
PATH = "namisync/workflows/comparison.py"
SCRIPT = Path(__file__).resolve()
STAMP = 1_700_000_000_000_000_000


def run(directory):
    directory.mkdir()
    archive = subprocess.check_output(["git", "archive", "--format=zip", BASE, "namisync"])
    with zipfile.ZipFile(io.BytesIO(archive)) as source:
        for label in ("before", "after"):
            source.extractall(directory / label)
    (directory / "after" / PATH).write_bytes(Path(PATH).read_bytes().replace(b"\r\n", b"\n"))
    with (directory / "samples.jsonl").open("x", encoding="utf8", newline="\n") as stream:
        for fixture in ("mixed", "matching", "recorded"):
            for label in ("before", "after"):
                local = directory / f"{fixture}-{label}"
                local.mkdir()
                env = dict(os.environ, PYTHONHASHSEED="17", LOCALAPPDATA=str(local),
                           TMP=str(local), TEMP=str(local), PYTHONPATH="")
                result = subprocess.check_output(
                    [sys.executable, "-B", SCRIPT, label, fixture], cwd=directory, env=env, text=True,
                )
                item = json.loads(result)
                stream.write(json.dumps(item, sort_keys=True) + "\n")
                stream.flush()
                print(fixture, label, item["bytes"], flush=True)


def scan(letter, mixed):
    from namisync.core.models import (
        CapabilityProfile, DirRecord, FileIdentity, FileRecord, MetadataSnapshot,
        Root, ScanResult, ScanScope, VolumeEvidence, VolumeId,
    )
    from namisync.core.pathing import normalize_relative_path
    volume = VolumeId("ABCD1234", "NTFS")
    files, folders = [], []
    for i in range(150 if mixed else 100):
        folder = f"d{i:03d}"
        folders.append(DirRecord(folder, normalize_relative_path(folder), STAMP, MetadataSnapshot(16, STAMP), None))
        for n in range(i * 999, (i + 1) * 999):
            if mixed and n % 3 == (2 if letter == "a" else 1):
                continue
            name = f"{folder}\\f{n:06d}.bin"
            size = n % 17 if mixed else 4096 + n
            identity = FileIdentity(volume.serial, 1_000_000 * ord(letter) + n)
            files.append(FileRecord(name, normalize_relative_path(name), size, STAMP + 0, identity, 1,
                                    MetadataSnapshot(32, STAMP - 100)))
    return ScanResult(Root("F:\\" + letter, letter), volume, VolumeEvidence("Fixture", "F:"),
                      CapabilityProfile("NTFS", 100, True, False, 32767, True, True),
                      tuple(files), tuple(folders), (), (), ScanScope.full(), True)


def ledger(scan, location, token):
    from namisync.core.models import EntryKind, FileIdentity, FileStat, MetadataSnapshot
    from namisync.db.repositories import InventoryPresence, InventorySnapshot
    from namisync.workflows.comparison import _readback
    rows = {}
    for n, file in enumerate(scan.files):
        stat = FileStat(EntryKind.FILE, int(str(file.size)), int(str(file.mtime_ns)),
                        FileIdentity(scan.volume_id.serial.encode().decode(), int(str(file.file_identity.file_index))),
                        1, MetadataSnapshot(32, int(str(file.metadata.created_ns))))
        name = file.rel_path.encode().decode()
        rows[name.upper()] = InventorySnapshot(
            str(location * 100_000 + n), location, name, name.upper(), EntryKind.FILE,
            InventoryPresence.PRESENT, stat, None, None, None, token, None, None, None, None, None,
        )
    return {f.rel_path_key: _readback(f, rows[f.rel_path_key], token) for f in scan.files}


class Context:
    def checkpoint(self):
        pass

    def emit(self, event):
        pass


def snapshot(fixture):
    from namisync.workflows import comparison as c
    request = "a" * 32
    scans = []
    evidence = []
    recording = None
    for i, letter in enumerate("ab", 1):
        value = scan(letter, fixture == "mixed")
        scans.append(value)
        if fixture == "recorded":
            evidence.append(ledger(value, i, request + ":" + letter))
    if evidence:
        bindings = tuple(c.LocationBinding(s.volume_id, s.root.path[-1], "F:\\", ("F:\\",), False, i)
                         for i, s in enumerate(scans, 1))
        recording = c.ComparisonCheckpoint(
            c.ComparisonRequest(request, *(s.root.path for s in scans), True),
            tuple(s.volume_id for s in scans), bindings, "b" * 32,
        )
    return c.merge_comparison(request, *scans, c._Admission(Context()), tuple(evidence), recording)


def retained(snap, view):
    seen, stack = set(), [snap, view]
    counts, sizes = Counter(), Counter()
    populated, absent = {}, {}
    mappings = []
    while stack:
        value = stack.pop()
        if id(value) in seen or isinstance(value, (type, Enum)):
            continue
        seen.add(id(value))
        cls = type(value)
        name = cls.__name__
        counts[name] += 1
        sizes[name] += sys.getsizeof(value)
        if cls in (str, bytes, bool, int, type(None)):
            continue
        if value is view:
            stack.append(vars(value))
        elif cls is dict:
            mappings.append(sorted(value) if value is vars(view) else {"node_ids": len(value)})
            stack.extend(value)
            stack.extend(value.values())
        elif cls is MappingProxyType:
            stack.extend(gc.get_referents(value))
        elif cls in (tuple, frozenset):
            stack.extend(value)
        elif dataclasses.is_dataclass(value) and not hasattr(value, "__dict__"):
            for key in cls.__dataclass_fields__:
                field = getattr(value, key)
                kinds = absent if field is None or (type(field) in (tuple, frozenset) and not field) else populated
                kinds.setdefault(name, set()).add(key)
                stack.append(field)
        else:
            raise TypeError(cls)
    return dict(bytes=sum(sizes.values()), counts=counts, sizes=sizes, mappings=mappings,
                populated={k: sorted(v) for k, v in populated.items()},
                absent={k: sorted(v) for k, v in absent.items()})


def outputs(snap, view):
    digest = sha256()

    def include(obj):
        digest.update(repr(obj).encode() + b"\n")

    include((snap.tree.tree_kind, snap.tree.scope_identity, snap.granularity_ns, snap.large,
             snap.unread, snap.recording, snap.roots))
    for node, row in zip(snap.tree.nodes, snap.rows, strict=True):
        include((node, row, snap.tree.position_by_node_id[node.node_id],
                 view.visible.source_position_by_node_id[node.node_id]))
        if node.position:
            include(view.detail(expected_revision=2, node_id=node.node_id))
    include(view.summary())
    include((view.order, view.visible.visible_source_positions, view.visible.visible_index_by_source_position,
             view.visible.sibling_ordinals, view.visible.retained_direct_child_counts,
             view.visible.filtered_item_count))
    for offset in range(0, len(snap.rows) - 1, 256):
        include(view.window(expected_revision=2, offset=offset, limit=256,
                            anchor_node_id=snap.tree.nodes[-1].node_id))
    return digest.hexdigest()


class Counters(ctypes.Structure):
    _fields_ = [("cb", ctypes.c_uint32), ("faults", ctypes.c_uint32),
                ("working_set_and_quota", ctypes.c_size_t * 6), ("commit", ctypes.c_size_t),
                ("peak_commit", ctypes.c_size_t), ("private", ctypes.c_size_t)]


def measure(label, fixture):
    root = Path(label).resolve()
    sys.path.insert(0, str(root))
    from namisync.interfaces.web.comparison_review import ComparisonReview
    from namisync.workflows import comparison
    if Path(comparison.__file__) != root / PATH:
        raise RuntimeError(comparison.__file__)
    start = perf_counter()
    snap = snapshot(fixture)
    view = ComparisonReview(snap)
    for revision, (column, direction) in enumerate((("a-size", "descending"), ("filename", "ascending"))):
        view.update(expected_revision=revision, search_query="", filters=frozenset(), sort_column=column,
                    sort_direction=direction, collapse_node_id=None, collapsed=None, focus_node_id=None)
    elapsed = perf_counter() - start
    gc.collect()
    counters = Counters()
    counters.cb = ctypes.sizeof(counters)
    if not ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.c_void_p(-1), ctypes.byref(counters), counters.cb):
        raise ctypes.WinError()
    data = retained(snap, view)
    modules = {n: Path(m.__file__).resolve() for n, m in tuple(sys.modules.items()) if getattr(m, "__file__", None)}
    if any(not p.is_relative_to(root) for n, p in modules.items() if n.split(".")[0] == "namisync"):
        raise ValueError("foreign product module")
    data.update(
        fixture=fixture, label=label, base=BASE, pid=os.getpid(), seed=os.environ["PYTHONHASHSEED"],
        source=sha256((root / PATH).read_bytes()).hexdigest(), producer=sha256(SCRIPT.read_bytes()).hexdigest(),
        python=sys.version, executable=sha256(Path(sys.executable).read_bytes()).hexdigest(),
        dll=sha256((Path(sys.base_prefix) / "python315.dll").read_bytes()).hexdigest(),
        third_party={n: sha256(p.read_bytes()).hexdigest() for n, p in modules.items() if "site-packages" in p.parts},
        windows=platform.platform(), architecture=platform.machine(), status=Counter(r.status for r in snap.rows[1:]),
        elapsed_s=elapsed, private=counters.private, peak_commit=counters.peak_commit,
        digest=outputs(snap, view), summary=view.summary(),
    )
    print(json.dumps(data))


if __name__ == "__main__":
    if len(sys.argv) == 2:
        run(Path(sys.argv[1]).resolve())
    else:
        measure(*sys.argv[1:])
