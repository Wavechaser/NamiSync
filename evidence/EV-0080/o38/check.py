"""Validate O38 samples against the predeclared schedule and both product trees."""
import hashlib
import json
import statistics
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = "0aca9a97838c34100c6ef901900df153f6d8289f"
CANDIDATE = sys.argv[1] if len(sys.argv) > 1 else None


def require(test, name):
    if not test:
        raise ValueError(name)


def source(rev, path):
    raw = subprocess.check_output(["git", "show", rev + ":" + path]) if rev else Path(path).read_bytes()
    return hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest()


rows = [json.loads(line) for line in (HERE / "samples.jsonl").read_text().splitlines()]
require("".join(r["variant"] for r in rows) == "ABBAAB", "sequence")
require(len({r["pid"] for r in rows}) == 6, "fresh children")
for key in ("runtime", "scripts", "launcher", "large", "edge", "live"):
    require(all(r[key] == rows[0][key] for r in rows), key)
sample = rows[0]
for name in ("measure.py", "check.py"):
    require(hashlib.sha256((HERE / name).read_bytes()).hexdigest() == sample["scripts"][name], name)
for name in ("_headed_host_child.py", "_headed_native.py", "_headed_evidence.py"):
    require(source(BASE, "tests/interfaces/web/" + name) == sample["launcher"][name], name)
runtime = sample["runtime"]
require(runtime["python"].startswith("3.15.2 ") and runtime["machine"] == "AMD64"
        and runtime["build"] >= 22000 and runtime["processors"] == 24
        and runtime["drive"] == "F:" and runtime["seed"] == "7" and runtime["gc"], "profile")
large, edge, live = sample["large"], sample["edge"], sample["live"]
require(large["focus"] == [*range(11), 402500, 805000], "focus")
require(large["positions"] == [1000] + [1200]*10 + [0, 0], "wide")
require(large["blocks"][0] == 16 and sum(large["context"]) == 5, "level limits")
require(edge["focus"] == list(range(16)), "edge focus")
require(edge["positions"] == [6, 2, 2, 0, 0, 1, 1, 1, 0, 0, 0, 0, 0, 1, 1, 0], "edge children")
require(edge["blocks"][:7] == [9, 9, 9, 0, 0, 0, 1] and not edge["context"][6], "zoom")
require(live["folders"] == 2073 and live["files"] == 2072 and live["errors"] == [None]*3
        and live["drift"] == [False]*3 and live["children"] == [1, 2048, 0]
        and live["direct"] == [0, 1, 1], "live census")
result = {}
for label, revision in (("A", BASE), ("B", CANDIDATE)):
    group = [r for r in rows if r["variant"] == label]
    code = {p: source(revision, p) for p in ("namisync/modules/scanner.py", "namisync/workflows/storage.py",
                                               "namisync/interfaces/web/storage_review.py")}
    require(all(r["base"] == BASE and r["folders"] == 805001 and r["code"] == code for r in group), label)
    require(group[0]["retained"] > 0, "retention")
    result[label] = dict(retained=group[0]["retained"])
    for metric in ("navigation_ns", "live_ns", "private", "peak_commit", "peak_ws"):
        values = [r[metric] for r in group]
        require(all(type(n) is int and n > 0 for n in values), metric)
        result[label][metric] = [min(values), statistics.median(values), max(values)]
require(result["B"]["navigation_ns"][1] < result["A"]["navigation_ns"][1], "navigation median")
print(json.dumps(dict(verdict="PASS", order="min median max", **result), indent=2))
