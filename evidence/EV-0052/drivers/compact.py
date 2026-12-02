"""Compact summaries of the A9 capacity runs: reads runs/*, writes profile-summary.json and remeasure-summary.json.

Every number is derived from a run folder's result.json, events.jsonl,
samples.jsonl and calls-*.json (medians come from summarize.py) and from the
batch logs for contention. Run from this folder with the project interpreter:

    python compact.py <output-dir>
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

from calls import summarize as call_summary
from summarize import RUNS, summarize

MIB = 1024 * 1024
HERE = Path(__file__).resolve().parent


def kinds(text: str) -> list[str]:
    """Classify the other python processes a batch log listed (no command lines are kept)."""
    found = []
    for part in [p for p in text.split(" | ") if p.strip()]:
        if "pytest" in part:
            found.append("pytest")
        elif "timing" in part:
            found.append("timing script")
        elif "namisync sync" in part:
            found.append("namisync sync")
        else:
            found.append("other python")
    return found


def contention() -> dict[str, dict]:
    """Per run: other processes listed at START and at END (END exists only in the f3 batch logs)."""
    out: dict[str, dict] = {}
    for log in sorted(RUNS.glob("*.log")):
        for line in log.read_text(encoding="utf-8").splitlines():
            m = re.match(r"\S+ START (\S+) (?:waited=(\d+)s )?others=(.*)$", line)
            if m:
                out[m[1]] = {"log": log.name, "waited_s": int(m[2]) if m[2] else None,
                             "at_start": kinds(m[3]), "at_end": None}
                continue
            m = re.match(r"\S+ END (\S+) others_at_end=(.*)$", line)
            if m and m[1] in out:
                out[m[1]]["at_end"] = kinds(m[2])
    return out


def census(result: dict) -> dict:
    handles = result.get("handles_settled") or {}
    pythons = [v for k, v in handles.items() if k.startswith("python:")] if "error" not in handles else []
    if not pythons:
        return {}
    host = max(pythons, key=lambda types: sum(types.values()))
    return {"total": sum(host.values()), "Thread": host.get("Thread"), "Event": host.get("Event")}


def run_facts(name: str) -> dict:
    run = RUNS / name
    result = json.loads((run / "result.json").read_text(encoding="utf-8"))
    events = [json.loads(x) for x in (run / "events.jsonl").read_text(encoding="utf-8").splitlines()]
    args = events[0]["args"]
    ready = next(e for e in events if e["kind"] == "ready")["identity"]
    settled = summarize(run).get("settled", {})
    status = result.get("status_after_reload", {})
    details = result.get("rail_after_reload", {}).get("details", {})
    out = {
        "run": name, "complete": result.get("complete"), "tasks": int(args["tasks"]), "state": args["state"],
        "source": Path(ready["namisync_file"]).parents[1].name,
        "task_effect_capacity": ready["task_effect_capacity"], "handler_ceiling": ready["handler_ceiling"],
        "settled_samples": settled.get("samples"),
        "host_private_mib": settled.get("host", {}).get("private_mib"),
        "host_handles": settled.get("host", {}).get("handles"),
        "host_threads": settled.get("host", {}).get("threads"),
        "renderer_private_mib": settled.get("webview2-renderer", {}).get("private_mib"),
        "job_private_mib": settled.get("job", {}).get("private_mib"),
        "adoption": {k: status.get(k) for k in ("calls", "busy", "admitted_high", "inflight_high", "key_reads")},
        "rail_details_after_reload": details,
        "host_handle_census": census(result),
    }
    if "lazy_check_settled" in result:
        check = result["lazy_check_settled"]
        out["lazy_check"] = {k: check.get(k) for k in ("cards", "loaded", "plan_ready_prompt", "completed_false")}
    return out


def m3_facts(name: str) -> dict:
    run = RUNS / name
    result = json.loads((run / "result.json").read_text(encoding="utf-8"))
    window = summarize(run).get("m3-window", {})
    m3 = result["m3"]
    return {"frames": m3["frames"], "long_tasks": m3["long_tasks"], "bridge_calls": m3["bridge_calls"],
            "status_end": m3["status_end"],
            "window_host_private_mib": window.get("host", {}).get("private_mib"),
            "window_renderer_private_mib": window.get("webview2-renderer", {}).get("private_mib"),
            "window_renderer_threads": window.get("webview2-renderer", {}).get("threads")}


def m4_facts(name: str) -> dict:
    result = json.loads((RUNS / name / "result.json").read_text(encoding="utf-8"))
    before, after, drain = result["live_before_observe"], result["live_after_observe"], result["live_drain"]
    out = {"live_rail_details": result["rail_live"]["details"],
           "busy_before_observe": before["busy"], "busy_after_observe": after["busy"],
           "admitted_high": after["admitted_high"], "inflight_high": after["inflight_high"],
           "live_sessions": after["live_sessions"], "drain_seconds": drain["seconds"],
           "key_reads_total": drain["key_reads_total"], "key_read_seconds_total": drain["key_read_seconds_total"],
           "rail_after_drain": result["rail_after_drain"]["details"]}
    if "busy_attribution" in result:
        out["busy_attribution"] = result["busy_attribution"]
    if "live_probe" in result:
        probe = result["live_probe"]
        out["probe"] = {"labels": probe["labels"], "calls": probe["calls"], "busy": probe["busy"],
                        "rail_details": probe["rail"]["details"]}
    return out


def m5_facts(name: str) -> dict:
    run = RUNS / name
    result = json.loads((run / "result.json").read_text(encoding="utf-8"))
    m5 = result["m5"]
    out: dict = {}
    for key in ("unloaded_after_burst", "plan_views_after_adopt"):
        if key in m5:
            out[key] = m5[key]
    if "adopt_calls" in m5:
        out["adopt_calls"] = {k: m5["adopt_calls"][k] for k in ("calls", "busy", "by_command_code")}
    if "select_one" in m5:
        select = m5["select_one"]
        out["select_one"] = {k: select.get(k) for k in ("label", "calls", "busy", "by_command_code")}
    rounds = []
    for rnd in m5.get("retry_rounds", []):
        if "error" in rnd:
            rounds.append({"error": rnd["error"]})
            continue
        rounds.append({"calls": rnd["calls"], "busy": rnd["busy"], "open_plan_view": rnd.get("open_plan_view"),
                       "get_plan_window": rnd.get("get_plan_window"),
                       "rail_cards": rnd["rail"]["cards"], "rail_details": rnd["rail"]["details"],
                       "messages": rnd["rail"].get("messages"), "by_command_code": rnd["by_command_code"]})
    out["retry_rounds"] = rounds
    return out


def rows_facts() -> dict:
    out = {}
    for name in ("m2-planned-10k", "m2-executed-10k", "m2-planned-100k", "m2-executed-100k"):
        report = json.loads((RUNS / name / "report.json").read_text(encoding="utf-8"))
        stages = {}
        for stage in report["stages"]:
            rows = stage.get("summary_ints", {}).get("operation_count")
            stages[stage["stage"]] = {
                "private_mib": round(stage["private"] / MIB, 1), "handles": stage["handles"],
                "graph_bytes": stage["exclusive_sum"] + stage["shared"],
                "plan_seconds": stage.get("plan_seconds"), "exec_seconds": stage.get("exec_seconds"),
                "operation_count": rows}
        out[name] = {"traced": "traced_by_file" in report, "stages": stages}
    return out


def build(names: list[str], log_info: dict) -> list[dict]:
    rows = []
    for name in names:
        fact = run_facts(name)
        if "-m3-" in f"-{name}-":
            fact["m3"] = m3_facts(name)
        if name.startswith(("m4-", "f3-m4-")):
            fact["m4"] = m4_facts(name)
        if "m5" in json.loads((RUNS / name / "result.json").read_text(encoding="utf-8")):
            fact["m5"] = m5_facts(name)
        fact["contention"] = log_info.get(name)
        rows.append(fact)
    return rows


def identity(paths: list[Path]) -> dict:
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}


def main() -> int:
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    log_info = contention()
    runs = sorted(p.name for p in RUNS.iterdir() if p.is_dir() and (p / "result.json").exists())
    eager = [n for n in runs if re.match(r"m[1345]-", n)]
    lazy = [n for n in runs if n.startswith("f3-")]
    producers = identity(sorted(HERE.glob("*.py")) + sorted(HERE.glob("*.ps1")))
    profile = {"product": "60076534 (eager review loading; task cap 48, or 256 in the patched n256 copy)",
               "producer_hashes": producers, "rows_100k": rows_facts(), "runs": build(eager, log_info)}
    remeasure = {"product": "f3b05d38 (lazy review loading; task bound 128, handler ceiling 144)",
                 "producer_hashes": producers, "runs": build(lazy, log_info)}
    for name, data in (("profile-summary.json", profile), ("remeasure-summary.json", remeasure)):
        (out / name).write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(len(eager), "eager runs;", len(lazy), "lazy runs")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
