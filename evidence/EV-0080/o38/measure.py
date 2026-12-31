"""O38. Run in a fresh build/ subdirectory of the candidate checkout."""
import ctypes
import gc
import hashlib
import json
import os
import platform
import sqlite3
import subprocess
import sys
import zipfile
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from time import perf_counter_ns
from types import CodeType, ModuleType

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BASE = "0aca9a97838c34100c6ef901900df153f6d8289f"
FILES = ["namisync/" + p for p in (
    "modules/scanner.py", "workflows/storage.py", "interfaces/web/storage_review.py")]
LIVE = HERE / "live"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def collect():
    os.environ["LOCALAPPDATA"] = str(HERE)
    web = ROOT / "tests/interfaces/web"
    sys.path.insert(0, str(web))
    from _headed_native import clean_child_environment, scenario_deadline, start_headed_process, wait_for_process

    # Both product trees are isolated from all concurrent edits.
    archive = HERE / "base.zip"
    subprocess.run(["git", "archive", "-o", str(archive), BASE, "namisync"], cwd=ROOT, check=True)
    with zipfile.ZipFile(archive) as product:
        for label in "AB":
            (HERE / label).mkdir()
            product.extractall(HERE / label)
    for path in FILES:
        (HERE / "B" / path).write_bytes((ROOT / path).read_bytes().replace(b"\r\n", b"\n"))

    # Same isolated fixture, identities and file metadata for all six children.
    LIVE.mkdir()
    folder = LIVE
    for i in range(24):
        folder = folder / f"d{i}"
        folder.mkdir()
        (folder / "雪").write_bytes(bytes(i))
    for i in range(2048):
        leaf = folder / f"s{i:04}"
        leaf.mkdir()
        (leaf / "雪").write_bytes(bytes(i % 251))
    with (HERE / "samples.jsonl").open("x", encoding="utf-8", newline="\n") as output:
        for i, label in enumerate("ABBAAB"):
            cwd = HERE / f"{i}-{label}"
            cwd.mkdir()
            env = clean_child_environment()
            env.update(LOCALAPPDATA=str(cwd), PYTHONHASHSEED="7")
            deadline = scenario_deadline(120)
            process = start_headed_process([sys.executable, "-B", str(HERE / "measure.py"), label, str(i)],
                                           cwd=cwd, environment=env, deadline=deadline)
            result = wait_for_process(process, deadline=deadline)
            if result.returncode:
                raise RuntimeError(result.stderr[-2500:])
            sample = json.loads((cwd / "sample.json").read_bytes())
            print(json.dumps(sample), file=output, flush=True)
            print(i, label, sample["navigation_ns"], sample["live_ns"], flush=True)


def memory():
    class Counters(ctypes.Structure):
        _fields_ = [("cb", ctypes.c_uint32), ("faults", ctypes.c_uint32)] + [
            (name, ctypes.c_size_t) for name in
            ("peak_ws", "ws", "qp", "q", "qnp", "qn", "commit", "peak_commit", "private")]

    counters = Counters()
    counters.cb = ctypes.sizeof(counters)
    if not ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.c_void_p(-1), ctypes.byref(counters), counters.cb):
        raise ctypes.WinError()
    return dict(private=counters.private, peak_commit=counters.peak_commit, peak_ws=counters.peak_ws)


def retained(*roots):
    gc.collect()
    seen, pending, total = set(), list(roots), 0
    while pending:
        item = pending.pop()
        if id(item) in seen or isinstance(item, (type, CodeType, ModuleType, Enum)):
            continue
        seen.add(id(item))
        total += sys.getsizeof(item)
        pending.extend(gc.get_referents(item))
    return total


def observe(label, sequence):
    tree = HERE / label
    sys.path.insert(0, str(tree))
    from namisync.core.root_authority import RootAuthority
    from namisync.modules import scanner
    from namisync.workflows import storage
    from namisync.interfaces.web import storage_review

    for name, module in tuple(sys.modules.items()):
        if name.startswith("namisync.") and not Path(module.__file__).resolve().is_relative_to(tree):
            raise ValueError(name)
    report = dict(variant=label, pid=os.getpid(), at=datetime.now(timezone.utc).isoformat(),
                  base=BASE, code={path: digest((tree / path).read_bytes().replace(b"\r\n", b"\n")) for path in FILES},
                  scripts={p: digest((HERE / p).read_bytes()) for p in ["measure.py", "check.py"]},
                  launcher={p: digest((ROOT / "tests/interfaces/web" / p).read_bytes().replace(b"\r\n", b"\n"))
                            for p in ["_headed_host_child.py", "_headed_native.py", "_headed_evidence.py"]},
                  runtime=dict(python=sys.version, sqlite=sqlite3.sqlite_version, windows=platform.platform(),
                               build=sys.getwindowsversion().build, machine=platform.machine(),
                               processors=os.cpu_count(), cpu=platform.processor(), drive=HERE.drive,
                               seed=os.environ["PYTHONHASHSEED"], gc=gc.isenabled(),
                               exe=digest(Path(sys._base_executable).read_bytes())))

    # In-memory drive only. No admission of, or reads on, the host drive root.
    root = scanner.StorageRoot(RootAuthority(HERE.anchor), None)

    def node(parent, name, size, count=0, children=0, **flags):
        return storage.StorageFolder(parent, name, None, False, False, listed=size is not None,
                                     allocated=size, size=size, files=count, folders=children,
                                     direct_bytes=size or 0 if not children else 0,
                                     direct_allocated=size or 0 if not children else 0,
                                     direct_files=count if not children else 0, **flags)

    def large():
        heavy = (1199 + 600) * 1024
        total = heavy * 10 + 990 * 800
        yield node(None, HERE.anchor, total, 804000, 805000)
        for p in range(1, 1001):
            n = 1200 if p <= 10 else 800
            yield node(0, f"p{1000-p:04}", heavy if p <= 10 else 800, n, n)
        for p in range(1, 1001):
            for j in range(1200 if p <= 10 else 800):
                size = (600 if not j else 1) * 1024 if p <= 10 else 1
                yield node(p, f"file-{j:04}", size, 1)

    def navigation(view, indices):
        # Both trees retain a tuple of child positions on listing failures.
        return [(view.snapshot.failed_listing(i, "busy").children, view._layout(i)) for i in indices]

    def record(name, indices, outputs):
        raw = json.dumps(outputs, sort_keys=True).encode()
        report[name] = dict(sha256=digest(raw), positions=[len(r[0]) for r in outputs],
                            blocks=[len(r[1][1]) for r in outputs], focus=indices,
                            context=[r[1][0] is not None for r in outputs])

    snapshot = storage.StorageSnapshot(root, tuple(large()), 23_000_000, 32_000_000, 0)
    view = storage_review.StorageReview(snapshot)
    n = len(snapshot.folders)
    report["folders"] = n
    indices = [0, *range(1, 11), n // 2, n - 1]
    gc.collect()
    start = perf_counter_ns()
    outputs = navigation(view, indices)
    report["navigation_ns"] = perf_counter_ns() - start
    report.update(memory())
    record("large", indices, outputs)
    if sequence in ("0", "1"):
        from unittest.mock import patch
        with patch.object(storage_review, "_listing", lambda s, i: s.failed_listing(i, "busy")):
            view.summary()
        report["retained"] = retained(snapshot, view)

    # Across-parent ties, threshold, hidden focus, deep chain, empty, skipped,
    # unlisted parent with one queued child and readable ancestors with partial totals.
    edge = (node(None, HERE.anchor, 100, 6, 15, unread=True),
            node(0, "z", 40, 2, 5), node(0, "a", 40, 2, 2),
            node(0, "empty", 0), node(0, "skip", None, skipped=True, unread=True, incomplete=True),
            node(0, "partial", None, 1, 1, unread=True, incomplete=True),
            node(0, "tiny", 1, 1, 1),
            node(1, "equal", 25, 1, 3), node(1, "small", 15, 1),
            node(2, "equal", 25, 1), node(2, "small", 15, 1),
            node(5, "measured", 19, 1), node(6, "zoom", 1, 1),
            node(7, "deeper", 25, 1, 2), node(13, "last", 25, 1, 1), node(14, "below", 25, 1))
    small = storage_review.StorageReview(storage.StorageSnapshot(root, edge, 140, 200, 0))
    record("edge", list(range(len(edge))), navigation(small, range(len(edge))))
    live = storage._snapshot(scanner.storage_root(str(LIVE)), lambda: None)
    start = perf_counter_ns()
    listings = [live.listing(i) for i in (0, 24, len(live.folders)-1)]
    report["live_ns"] = perf_counter_ns() - start
    report["live"] = dict(folders=len(live.folders), files=live.folders[0].files,
                          sha256=digest(repr((live, listings)).encode()),
                          children=[len(r.children) for r in listings], direct=[len(r.files) for r in listings],
                          errors=[r.error for r in listings], drift=[r.changed for r in listings])
    Path("sample.json").write_text(json.dumps(report))


if __name__ == "__main__":
    if len(sys.argv) == 1:
        collect()
    else:
        observe(*sys.argv[1:])
