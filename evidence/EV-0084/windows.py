"""O44 Inventory review measurements on frozen products, with separate wire parity."""
from collections import deque
from hashlib import sha256
from pathlib import Path
from time import perf_counter
import ctypes, datetime, enum, gc, json, os, platform, subprocess, sys, types

if not __debug__:
    raise RuntimeError("requires assertions")
here = Path(__file__).resolve().parent
if sys.argv[1] == "run":
    with (here / "windows.jsonl").open("x") as log:
        for i, key in enumerate("ABBAAB", 1):
            for case in ("base", "information-heavy"):
                subprocess.run([sys.executable, "-B", __file__, "pre37" if key == "A" else "o44", case, str(i)],
                               env=os.environ | {"PYTHONHASHSEED": "7"}, stdout=log, check=True)
    sys.exit()

source, case, index = sys.argv[1:]
sys.path.insert(0, str(here / source))
from tools.performance import inventory as fixture
from tools.performance.plan import _ProcessMemoryCountersEx
from namisync.interfaces.web import inventory_review as review

def digest(path):
    return sha256(Path(path).read_bytes()).hexdigest()

measure = (here / "measure.py").read_text()
exec(measure[measure.index("def memory("):measure.index("def end(")])
rows, warnings = fixture.fixture(case)
projection = fixture.build_inventory_projection(1, rows, warnings)
view = review.InventoryReviewState("task-" + "1" * 32, "2" * 32, projection, r"C:\root", True, len(rows), 0)
summary = view.summary()
total = summary["visible_row_count"]
assert total == fixture.CASES[case][0]
def read(offset):
    return view.window(expected_revision=view.view_revision, offset=offset, limit=256)

first = read(0)
assert len(first["rows"]) == 256
gc.collect()
count = 200
start = perf_counter()
for _ in range(count):
    read(0)
ms = (perf_counter() - start) * 1000 / count
private, peak = memory()
gc.collect()
retained = size((view, summary, first))
facts = fixture.correctness(projection, rows, warnings, case)
wire = sha256()
def update(value):
    wire.update(json.dumps(value, allow_nan=False, separators=(",", ":")).encode() + b"\n")
update(summary)
for offset in range(0, total, 256):
    reply = read(offset)
    assert reply["offset"] == offset and reply["total"] == total
    assert len(reply["rows"]) == min(total - offset, 256)
    if offset == 0:
        assert reply == first and reply["rows"][0]["rollup"] is not first["rows"][0]["rollup"]
    update(reply)
for module in (review, fixture):
    assert Path(module.__file__).is_relative_to(here / source)
print(json.dumps(dict(source=source, index=int(index), case=case, facts=facts, wire=wire.hexdigest(),
    product=json.loads((here / source / "input.json").read_bytes()), python=sys.version, pid=os.getpid(),
    windows=platform.version(), interpreter=digest(sys.executable), producer=digest(__file__),
    measure=digest(here / "measure.py"), fixture=digest(fixture.__file__),
    reads=count, ms=ms, retained=retained, private=private, peak=peak)))
