"""f3b05d38 remeasure report: per-run facts and the eager/lazy N=128 comparison (stdout JSON lines)."""

import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path

from calls import summarize as call_summary
from summarize import RUNS, summarize

MIB = 1024 * 1024


def peaks(run: Path) -> dict:
    """Whole-run maxima per role (sampled peaks are lower bounds on transient peaks)."""
    out: dict = defaultdict(lambda: {"private_mib_max": 0.0, "threads_max": 0, "handles_max": 0})
    for line in (run / "samples.jsonl").read_text(encoding="utf-8").splitlines():
        sample = json.loads(line)
        pythons = sorted((p for p in sample["procs"] if p["role"] == "python"), key=lambda p: p["private"])
        roles: dict = defaultdict(lambda: [0, 0, 0])
        for p in sample["procs"]:
            role = p["role"]
            if role == "python":
                role = "host" if p is pythons[-1] else "launcher"
            roles[role][0] += p["private"]
            roles[role][1] += p["threads"]
            roles[role][2] += p["handles"]
        for role, (private, threads, handles) in roles.items():
            entry = out[role]
            entry["private_mib_max"] = max(entry["private_mib_max"], round(private / MIB, 2))
            entry["threads_max"] = max(entry["threads_max"], threads)
            entry["handles_max"] = max(entry["handles_max"], handles)
    return {k: out[k] for k in ("host", "webview2-renderer") if k in out}


def facts(name: str) -> dict:
    run = RUNS / name
    result = json.loads((run / "result.json").read_text(encoding="utf-8"))
    windows = summarize(run)
    settled = windows.get("settled", {})
    out = {"run": name, "complete": result.get("complete"), "error": result.get("error"),
           "identity": {k: v for k, v in json.loads((run / "evidence" / "identity.json").read_text()).items()
                        if k in ("namisync_file", "task_effect_capacity", "handler_ceiling")},
           "populated": result.get("populated"),
           "settled": {role: settled.get(role) for role in ("host", "webview2-renderer", "job") if role in settled},
           "settled_samples": settled.get("samples"), "peaks": peaks(run),
           "status_settled": result.get("status_settled"), "lazy_check_settled": result.get("lazy_check_settled"),
           "close": result.get("close")}
    calls = {p.stem: call_summary(p) for p in sorted(run.glob("calls-*.json"))}
    out["calls_after_adopt"] = calls.get("calls-after-adopt")
    if "m5" in result:
        out["m5"] = {k: v for k, v in result["m5"].items() if k not in ("handles_after",)}
        for r in out["m5"].get("retry_rounds", []):
            r.pop("rail", None)
    for key in ("live_probe", "live_drain", "rail_live", "rail_after_drain", "busy_attribution",
                "live_after_observe", "m3"):
        if key in result:
            out[key] = result[key]
    if "live_probe" in out:
        out["live_probe"].pop("rail", None)
    if "m3-window" in windows:
        out["m3_window_resources"] = windows["m3-window"]
    return out


if __name__ == "__main__":
    for name in sys.argv[1:]:
        print(json.dumps(facts(name)))
