"""Summarize capacity runs: medians per window for host, WebView2 roles and whole Job."""

from __future__ import annotations

import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path

RUNS = Path(__file__).resolve().parents[1] / "runs"
MIB = 1024 * 1024


def windows(run: Path) -> dict[str, tuple[float, float]]:
    found = {}
    for line in (run / "events.jsonl").read_text(encoding="utf-8").splitlines():
        record = json.loads(line)
        if record["kind"] == "window":
            found[record["name"]] = (record["start"], record["end"])
    return found


def summarize(run: Path) -> dict:
    samples = [json.loads(x) for x in (run / "samples.jsonl").read_text(encoding="utf-8").splitlines()]
    out = {}
    for name, (start, end) in windows(run).items():
        chosen = [s for s in samples if start <= s["t"] <= end]
        if not chosen:
            continue
        series = defaultdict(list)
        for sample in chosen:
            pythons = sorted((p for p in sample["procs"] if p["role"] == "python"), key=lambda p: p["private"])
            roles = defaultdict(lambda: {"private": 0, "threads": 0, "handles": 0, "n": 0})
            for p in sample["procs"]:
                role = p["role"]
                if role == "python":
                    role = "host" if p is pythons[-1] else "launcher"
                roles[role]["private"] += p["private"]
                roles[role]["threads"] += p["threads"]
                roles[role]["handles"] += p["handles"]
                roles[role]["n"] += 1
            for role, value in roles.items():
                for metric, number in value.items():
                    series[(role, metric)].append(number)
            series[("job", "private")].append(sum(p["private"] for p in sample["procs"]))
            series[("job", "threads")].append(sum(p["threads"] for p in sample["procs"]))
        window = {"samples": len(chosen)}
        for (role, metric), values in sorted(series.items()):
            median = statistics.median(values)
            entry = window.setdefault(role, {})
            if metric == "private":
                entry["private_mib"] = round(median / MIB, 2)
                entry["private_range_mib"] = round((max(values) - min(values)) / MIB, 2)
            else:
                entry[metric] = median
        out[name] = window
    return out


def main() -> int:
    names = sys.argv[1:] or sorted(p.name for p in RUNS.iterdir() if (p / "samples.jsonl").exists())
    table = {name: summarize(RUNS / name) for name in names}
    print(json.dumps(table, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
