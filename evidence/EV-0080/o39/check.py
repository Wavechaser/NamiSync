"""Check O39 source/driver identities, complete output parity and retained-size reduction."""
import hashlib
import json
import statistics
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = "360eeaec8131f437c65061f5cc53b804d3479298"
CANDIDATE = sys.argv[1] if len(sys.argv) > 1 else None


def require(test, reason):
    if not test:
        raise ValueError(reason)


def source(rev, path):
    raw = subprocess.check_output(["git", "show", rev + ":" + path]) if rev else Path(path).read_bytes()
    return hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest()


rows = [json.loads(line) for line in (HERE / "samples.jsonl").read_text().splitlines()]
require([r["case"] for r in rows] == ["repeated"]*2 + ["distinct"]*6, "cases")
require("".join(r["variant"] for r in rows) == "ABABBAAB", "schedule")
require(len({(r["pid"], r["at"]) for r in rows}) == 8, "process identities")
for key in ("runtime", "scripts", "launcher"):
    require(all(r[key] == rows[0][key] for r in rows), key)
for path in (HERE / "storage.py", HERE / "check.py", Path("evidence/EV-0080/o38/measure.py")):
    require(hashlib.sha256(path.read_bytes()).hexdigest() == rows[0]["scripts"][path.name], path)
for name in ("_headed_host_child.py", "_headed_native.py", "_headed_evidence.py"):
    require(source(BASE, "tests/interfaces/web/" + name) == rows[0]["launcher"][name], name)
runtime = rows[0]["runtime"]
require(runtime["python"].startswith("3.15.2 ") and runtime["machine"] == "AMD64"
        and runtime["build"] >= 22000 and runtime["processors"] == 24
        and runtime["drive"] == "F:" and runtime["seed"] == "7" and runtime["gc"], "profile")
for batch, names in ((rows[:2], 1201), (rows[2:], 805001)):
    output = batch[0]["outputs"]
    require(all(r["outputs"] == output for r in batch), "census and review parity")
    require(output["folders"] == 805001 and output["names"] == names and output["files"] == 804000
            and output["bytes"] == 804000*4096 and output["calls"] == 805002, "populations")
    require(not output["unread"] and not output["error"] and not output["drift"], "coverage")
native = rows[0]["native"]
require(native == rows[1]["native"], "native census and all listings")
require(native["count"] == 11 and native["files"] == 3 and native["repeated"] > 0
        and native["skipped"] == ["cloud"] and sorted(native["failed"]) == ["cloud", "partial"]
        and native["redirects"] == 1 and native["replacement"] == "unavailable", "native cases")
require(0 < rows[1]["retained"] < rows[0]["retained"], "repeated-name retained bytes")
result = {}
for label, revision in (("A", BASE), ("B", CANDIDATE)):
    group = [r for r in rows if r["variant"] == label]
    scanner = source(revision, "namisync/modules/scanner.py")
    require(all(r["base"] == BASE and r["scanner"] == scanner for r in group), label)
    unique = {}
    for metric in ("elapsed_ns", "private", "peak_commit", "peak_ws"):
        values = [r[metric] for r in group]
        require(all(type(n) is int and n > 0 for n in values), metric)
        unique[metric] = [min(values[1:]), statistics.median(values[1:]), max(values[1:])]
    repeated = {key: group[0][key] for key in ("retained", *unique)}
    result[label] = dict(repeated=repeated, distinct=unique)
print(json.dumps(dict(verdict="PASS", distinct_order="min median max", **result), indent=2))
