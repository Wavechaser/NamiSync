"""Compare JSON calls on the already verified immutable prefix, entirely in memory."""
from hashlib import sha256
from itertools import batched, islice
import json
from pathlib import Path
import subprocess
import sys
from time import monotonic_ns

here = Path(__file__).resolve().parent
assert __debug__
if len(sys.argv) == 1:
    with (here/"groups.jsonl").open("x") as log:
        for tag in "ABBAAB":
            out = subprocess.check_output([sys.executable, "-B", __file__, tag], text=True, timeout=180)
            print(out.strip(), file=log, flush=True)
            print(out.strip(), flush=True)
    sys.exit()

sys.path.insert(0, str(Path.cwd()))
from namisync.workflows import queued as q

def blocks():
    with (here/"prefix.bin").open("rb") as stream:
        while size := stream.read(4):
            yield stream.read(int.from_bytes(size))

frames = q._unpack(blocks())
for _ in range(2):
    binding = q._read(frames)
    for _ in range(binding["expected_mounts"]):
        q._read(frames)
header = q._read(frames)
assignments = list(islice(frames, header["assignment"]["items"]))
operations = list(frames)
assert len(operations) == header["operations"] == 90001
assert len(assignments) == header["assignment"]["items"]

def single(stream, count):
    for _ in range(count):
        yield q._read(stream)

def measure(rows, operations):
    arrays = [b"[" + b",".join(batch) + b"]" for batch in batched(rows, q._BATCH)]
    assert all(len(frame) <= q.MAX_RECOVERY_FRAME for frame in arrays)
    start = monotonic_ns()
    iterator = (single(iter(rows), len(rows)) if sys.argv[1] == "A"
                else q._records(iter(arrays), len(rows), True))
    seen = sum(1 for _ in iterator)
    elapsed = monotonic_ns()-start
    assert seen == len(rows)
    for a, b in zip(single(iter(rows), len(rows)), q._records(iter(arrays), len(rows), True), strict=True):
        assert a == b and (not operations or a["dependencies"] == 0)
    return dict(ns=elapsed, singles=len(rows), groups=len(arrays))

print(json.dumps(dict(tag=sys.argv[1], prefix=sha256((here/"prefix.bin").read_bytes()).hexdigest(),
                      assignments=measure(assignments, False), operations=measure(operations, True))))
