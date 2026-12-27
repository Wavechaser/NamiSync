import gc, hashlib, json, os, platform, sys, time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
label = sys.argv[1]
base = HERE / label[0]
sys.path.insert(0, str(base))
assert not sys.flags.optimize
from namisync.workflows import plan_projection
assert Path(plan_projection.__file__).is_relative_to(base)
def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b'\r\n', b'\n')).hexdigest()
report = dict(label=label, pid=os.getpid(), started=datetime.now(timezone.utc).isoformat(),
              cpu=platform.processor(), count=os.cpu_count(), platform=platform.platform(),
              python=sys.version, exe=sys.executable, machine=platform.machine(), gc=gc.isenabled(),
              seed=os.environ.get("PYTHONHASHSEED"), project=digest(Path(plan_projection.__file__)),
              common=digest(Path(__file__)), driver=digest(Path(sys.argv[0])),
              samples={}, checks={})
def timed(name, fn, *args, **kwargs):
    start = time.perf_counter_ns()
    result = fn(*args, **kwargs)
    elapsed = time.perf_counter_ns() - start
    report["samples"][name] = elapsed
    return result
def check(key, data):
    raw = data if type(data) is bytes else json.dumps(data, sort_keys=True).encode()
    path = HERE / (key + ".bin")
    if label == "A1":
        path.write_bytes(raw)
    else:
        assert raw == path.read_bytes(), key
    report["checks"][key] = hashlib.sha256(raw).hexdigest()
def inspect_view(key, order, visible, summary, windows, selection):
    fields = (*order, visible.visible_source_positions, visible.visible_index_by_source_position,
              visible.sibling_ordinals, visible.retained_direct_child_counts)
    check(key + "-buffers", b"".join(b._storage for b in fields))
    check(key + "-views", ([(len(b), b.byte_width, b.byte_length) for b in fields],
          visible.filtered_item_count, summary, windows, selection))
    report.setdefault("counts", {})[key] = [len(visible.visible_source_positions)-1, visible.filtered_item_count]
def finish(name):
    (HERE / f"{name}-{label}.json").write_text(json.dumps(report, indent=2))
    print(name, label, report["counts"], {k:round(v/1e6, 3) for k,v in report["samples"].items()},flush=True)
