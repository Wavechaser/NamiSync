"""Validate aggregate parity and end-to-end times separately from collection."""
import json
from pathlib import Path
import statistics


def require(condition, message):
    if not condition:
        raise ValueError(message)


data = json.loads(Path(__file__).with_name("suite.json").read_bytes())
samples = data["samples"]
require([s["name"] for s in samples] == ["serial", "run1", "run2", "run3"], "order")
base, *runs = samples
for item in samples:
    require(item["exit"] == 0 and type(item["elapsed_ns"]) is int and item["elapsed_ns"] > 0, "completion")
    require(item["total"] == 12101 and item["skipped"] == len(data["skips"]) == 6, "population")
    for key in ("ids_sha256", "outcomes_sha256"):
        require(len(item[key]) == 64 and item[key] == base[key], key)
require(base["recovered"] == 0, "serial")
for run in runs:
    require(run["recovered"] == 11 and run["retry_sha256"] == runs[0]["retry_sha256"], "retries")
    require(run["elapsed_ns"] < base["elapsed_ns"], "faster")
times = [r["elapsed_ns"]/1e9 for r in runs]
print("Serial seconds", base["elapsed_ns"]/1e9)
print("Runner seconds", times, "median", statistics.median(times))
print("PASS: all three faster with equal ID and outcome digests, 12095 passed and 6 skipped.")
