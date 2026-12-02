"""Summarize bridge call logs: counts by command/code, adoption span, peak concurrency."""

import collections
import json
import sys
from pathlib import Path

RUNS = Path(__file__).resolve().parents[1] / "runs"


def summarize(path: Path) -> dict:
    calls = json.loads(path.read_text(encoding="utf-8"))
    by = collections.Counter((c["c"], c["code"]) for c in calls)
    review = [c for c in calls if c["c"] in ("open_plan_view", "get_plan_window")]
    events = sorted([(c["s"], 1) for c in calls] + [(c["e"], -1) for c in calls])
    live = peak = 0
    for _t, step in events:
        live += step
        peak = max(peak, live)
    out = {"calls": len(calls), "busy": sum(1 for c in calls if c["code"] == "bridge_busy"),
           "peak_concurrent_dispatch": peak,
           "by_command_code": {f"{k[0]}:{k[1]}": v for k, v in sorted(by.items(), key=lambda kv: -kv[1])}}
    if review:
        out["review_span_s"] = round(max(c["e"] for c in review) - min(c["s"] for c in review), 3)
        out["review_calls"] = len(review)
        lat = sorted(c["e"] - c["s"] for c in review if c["code"] is None)
        if lat:
            out["review_latency_ms_p50_max"] = [round(lat[len(lat) // 2] * 1000, 1), round(lat[-1] * 1000, 1)]
    return out


def main() -> int:
    for name in sys.argv[1:]:
        run = RUNS / name
        for path in sorted(run.glob("calls-*.json")):
            print(name, path.stem, json.dumps(summarize(path)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
