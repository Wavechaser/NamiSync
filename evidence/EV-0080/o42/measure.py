"""Run from checkout root: python <record>/measure.py build/o42/run1"""
import ctypes
import gc
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import platform
import runpy
import subprocess
import sys
from time import perf_counter_ns
from zipfile import ZipFile


BASE = "a8718ebac3f90fa1694de76eb4a5fef37e43ee41"
PRODUCT = "namisync/interfaces/web/comparison_review.py"
FIXTURE = "evidence/EV-0080/o40/measure.py"
SCRIPT = Path(__file__).resolve()


def run(directory):
    directory.mkdir()
    source = subprocess.check_output(["git", "archive", "--format=zip", BASE, "namisync", FIXTURE])
    with ZipFile(io.BytesIO(source)) as archive:
        for label in "AB":
            archive.extractall(directory / label)
    (directory / "B" / PRODUCT).write_bytes(Path(PRODUCT).read_bytes().replace(b"\r\n", b"\n"))
    with (directory / "samples.jsonl").open("x", encoding="utf8", newline="\n") as stream:
        for i, label in enumerate("ABBAAB"):
            local = directory / f"{i}-{label}"
            local.mkdir()
            result = subprocess.check_output(
                [sys.executable, "-B", SCRIPT, "observe", label], cwd=directory,
                env=dict(os.environ, PYTHONHASHSEED="17", PYTHONPATH="", LOCALAPPDATA=str(local),
                         TEMP=str(local), TMP=str(local)), text=True,
            )
            stream.write(json.dumps(json.loads(result), sort_keys=True) + "\n")
            stream.flush()
            print(i, label, flush=True)


def digest(value):
    return sha256(value.read_bytes()).hexdigest()


def observe(view):
    nodes = view.snapshot.tree.nodes
    revision = view.revision
    visible = view.visible
    buffers = (*view.order, visible.visible_source_positions, visible.visible_index_by_source_position,
               visible.sibling_ordinals, visible.retained_direct_child_counts)
    summary = view.summary()
    pages, details = sha256(), sha256()
    for offset in (0, max(0, summary["total"] - 4)):
        page = view.window(expected_revision=revision, offset=offset, limit=4, anchor_node_id=nodes[-1].node_id)
        pages.update(repr(page).encode())
        for row in page["rows"]:
            detail = view.detail(expected_revision=revision, node_id=row["node_id"])
            details.update(repr(detail).encode())
    return dict(summary=summary, buffers=[sha256(b._storage).hexdigest() for b in buffers],
                widths=[b.byte_width for b in buffers], lengths=list(map(len, buffers)),
                filtered=visible.filtered_item_count, anchor=page["anchor_visible_index"],
                windows=pages.hexdigest(), details=details.hexdigest())


def measure(label):
    root = Path(label).resolve()
    sys.path.insert(0, str(root))
    helpers = runpy.run_path(str(root / FIXTURE))
    from namisync.interfaces.web import comparison_review
    if Path(comparison_review.__file__) != root / PRODUCT:
        raise ValueError("unexpected product")
    snapshot = helpers["snapshot"]("mixed")
    gc.collect()
    start = perf_counter_ns()
    view = comparison_review.ComparisonReview(snapshot)
    opened = perf_counter_ns() - start
    gc.collect()
    memory = helpers["Counters"]()
    memory.cb = ctypes.sizeof(memory)
    if not ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.c_void_p(-1), ctypes.byref(memory), memory.cb):
        raise ctypes.WinError()
    data = helpers["retained"](snapshot, view)
    observations = [observe(view)]
    last_folder = snapshot.tree.nodes[snapshot.tree.nodes[-1].parent_index].node_id
    default = dict(search_query="", filters=frozenset(), sort_column="filename", sort_direction="ascending",
                   collapse_node_id=None, collapsed=None, focus_node_id=None)
    search = dict(search_query="F149848")
    only_a = dict(filters=frozenset({"only-a"}))
    by_size = dict(sort_column="a-size", sort_direction="descending")
    times = []
    for changes in (search, only_a, {}, by_size, by_size | search | only_a, {},
                    dict(collapse_node_id=last_folder, collapsed=True), dict(focus_node_id=last_folder),
                    dict(collapse_node_id=last_folder, collapsed=False)):
        start = perf_counter_ns()
        view.update(expected_revision=view.revision, **(default | changes))
        times.append(perf_counter_ns() - start)
        observations.append(observe(view))
    modules = {n: Path(m.__file__).resolve() for n, m in tuple(sys.modules.items()) if getattr(m, "__file__", None)}
    if any(not p.is_relative_to(root) for n, p in modules.items() if n.split(".")[0] == "namisync"):
        raise ValueError("foreign product module")
    data.update(label=label, base=BASE, pid=os.getpid(), seed=os.environ["PYTHONHASHSEED"],
                source=digest(root / PRODUCT), fixture=digest(root / FIXTURE), producer=digest(SCRIPT),
                python=sys.version, executable=digest(Path(sys.executable)),
                dll=digest(Path(sys.base_prefix) / "python315.dll"),
                third_party={n: digest(p) for n, p in modules.items() if "site-packages" in p.parts},
                windows=platform.platform(), architecture=platform.machine(), opened_ns=opened, updates_ns=times,
                private=memory.private, peak_commit=memory.peak_commit, observations=observations)
    print(json.dumps(data))


if __name__ == "__main__":
    if len(sys.argv) == 2:
        run(Path(sys.argv[1]).resolve())
    else:
        measure(sys.argv[2])
