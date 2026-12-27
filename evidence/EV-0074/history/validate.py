"""Recalculate the paired History comparison and existing release checks."""
from hashlib import sha256
import json
from pathlib import Path
from statistics import median, quantiles
import math

here = Path(__file__).resolve().parent


def require(ok, name):
    if not ok:
        raise ValueError(name)


def check_samples(samples, count):
    require(len(samples) == count and all(math.isfinite(x) and x > 0 for x in samples), "samples")
    return median(samples), quantiles(samples, n=100, method="inclusive")[94], max(samples)


data = json.loads((here / "mixed.json").read_bytes())
require(data["base"] == "760375a7" and data["python"].startswith("3.15.2 ")
        and data["sqlite"] == "3.53.4" and data["platform"] == "Windows-11-10.0.26300-SP0", "profile")
require(data["driver"] == sha256((here / "measure.py").read_bytes().replace(b"\r\n", b"\n")).hexdigest(), "driver")
sources = {"A": "390e02748248b57774209a92ce4b06fb98f859c98bf4c9cef0db464178ce9af3",
           "B": "37acc07fca366ec63f45bacce580364937e363c77c2c0a724f341f6cf794daff"}
runs = data["runs"]
require([r["label"] for r in runs] == ["A1","B1","B2","A2","A3","B3"], "order")
require(len({r["pid"] for r in runs}) == 6, "processes")
require(all(r["source"] == sources[r["label"][0]] for r in runs), "source")
require(len({r["output"] for r in runs}) == 1 and len(runs[0]["output"]) == 64, "results")
for key in ("page_ns", "detail_ns", "page_steps", "detail_steps"):
    ab = [[r[key] for r in runs if r["label"][0] == label] for label in "AB"]
    require(all(type(x) is int and x > 0 for v in ab for x in v), key)
    require(median(ab[0]) > median(ab[1]), key)
    print(key, "min/median/max", [(min(v), median(v), max(v)) for v in ab])

report = json.loads((here / "history-release.json").read_bytes())
obs = report["observation"]
require(report["status"] == obs["status"] == "complete" and obs["release_gates_applied"], "release")
fixture = obs["fixture"]
require([fixture[k] for k in ("runs","items","largest_run_items","page_size","page_samples")]
        == [50, 1000000, 100000, 256, 40], "fixture")
reads, writes = obs["readback"], obs["recording"]
for kind in ("cold", "warm"):
    seconds = reads[f"summary_{kind}_reader_seconds"]
    require(0 < seconds < 3, kind)
    print(kind, seconds)
for kind in ("event", "item"):
    key = kind + "_page"
    p50, p95, peak = check_samples(reads[key + "_samples_ms"], 40)
    require(p95 < 500 and peak < 1000 and p95 == reads[key + "_p95_ms"]
            and peak == reads[key + "_max_ms"], key)
    print(key, "ms p50/p95/max", p50, p95, peak)
require(writes["transaction_count"] == 3919 and writes["peak_pending_events"] <= 256
        and writes["peak_pending_bytes"] <= 1048576, "recording")
p50, p95, peak = check_samples(writes["transaction_samples_ms"], 3919)
require(peak < 5000 and peak == writes["transaction_max_ms"], "commit")
print("transaction ms p50/p95/max", p50, p95, peak)
