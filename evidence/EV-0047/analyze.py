"""Analyze one a10 run directory: stale lifecycle window after Gap recovery.

Usage: python analyze.py <run>/out  -> writes <run>/out/summary.json and prints it.

Definitions (page clock = performance.now(), ms):
  t1(d)   response of drain d resolved in the page (bridge processing starts in
          the same task, next microtasks).
  A(d)    end of the page's application of d's response = t0 of the next
          next_events dispatch (rearmTask -> queueMicrotask -> runTaskDrain).
  Stale display: the first drain at/after the cycle's recovery drain whose
  snapshot lifecycle_state != the cycle's final record state.
  Corrected: the first later drain whose lifecycle_state == final.
  window_apply = A(corrected) - A(stale)     (applied-to-applied)
  window_t1    = t1(corrected) - t1(stale)   (response-to-response)
  paint opportunity: a requestAnimationFrame callback in (A(stale), t1(corrected)).
"""

from __future__ import annotations

import bisect
import json
import math
import sys
from pathlib import Path


def stats(values):
    values = sorted(v for v in values if v is not None)
    if not values:
        return {"n": 0}
    def rank(p):
        return values[max(0, math.ceil(p * len(values)) - 1)]
    return {"n": len(values), "min": round(values[0], 3), "p50": round(rank(0.5), 3),
            "p95": round(rank(0.95), 3), "max": round(values[-1], 3)}


def main(out: Path) -> dict:
    py = json.loads((out / "py_log.json").read_text(encoding="utf-8"))
    js = json.loads((out / "js_log.json").read_text(encoding="utf-8"))
    jd = [d for d in js["drains"] if d.get("t0") is not None]
    jd.sort(key=lambda d: d["t0"])
    by_id = {d["drain_id"]: d for d in py["drains"]}
    frames = sorted(js["frames"])
    cycles = {c["cycle"]: c for c in py["cycles"]}
    for i, d in enumerate(jd):
        d["A"] = jd[i + 1]["t0"] if i + 1 < len(jd) else None
        p = by_id.get(d["drain_id"])
        d["py"] = p
        d["cycle"] = p["cycle"] if p else None

    per_cycle = []
    for idx, c in cycles.items():
        rows = [d for d in jd if d["cycle"] == idx]
        rec = [i for i, d in enumerate(rows) if d["replay_from"] is not None]
        if not rec:
            per_cycle.append({"cycle": idx, "mode": c["mode"], "status": "no-recovery"})
            continue
        r0 = rec[0]
        final = c["final"]
        after = rows[r0:]
        first_ok = next((i for i, d in enumerate(after) if d.get("lifecycle") == final), len(after))
        stale_i = next((i for i, d in enumerate(after[:first_ok])
                        if d.get("lifecycle") not in (None, final)), None)
        row = {"cycle": idx, "mode": c["mode"], "final": final, "recoveries": len(rec),
               "recovery_lifecycle": after[0].get("lifecycle"),
               "recovery_updates": after[0].get("n"),
               "errors": [d.get("error") for d in after if d.get("error")]}
        if stale_i is None:
            row["status"] = "no-stale"
            per_cycle.append(row)
            continue
        stale = after[stale_i]
        corr_i = next((i for i in range(stale_i + 1, len(after))
                       if after[i].get("lifecycle") == final), None)
        row["stale_on_recovery_drain"] = stale_i == 0
        row["stale_lifecycle"] = stale.get("lifecycle")
        if corr_i is None:
            row["status"] = "stale-not-corrected-in-cycle"
            per_cycle.append(row)
            continue
        corr = after[corr_i]
        a_s, a_c = stale["A"], corr["A"]
        lo = bisect.bisect_right(frames, a_s)
        hi = bisect.bisect_left(frames, corr["t1"])
        row.update({
            "status": "stale",
            "drains_to_correct": corr_i - stale_i,
            "window_apply_ms": None if a_c is None else a_c - a_s,
            "window_t1_ms": corr["t1"] - stale["t1"],
            "stale_apply_ms": a_s - stale["t1"],
            "corr_apply_ms": None if a_c is None else a_c - corr["t1"],
            "corr_roundtrip_ms": corr["t1"] - corr["t0"],
            "frames_between": hi - lo,
            "first_frame_after_stale_ms": (frames[lo] - a_s) if lo < len(frames) else None,
        })
        sp, cp = stale.get("py"), corr.get("py")
        if sp and cp and "t_exit" in sp and "t_exit" in cp:
            row["py_stale_exit_to_corr_enter_ms"] = (cp["t_enter"] - sp["t_exit"]) * 1000
            row["py_corr_drain_ms"] = (cp["t_exit"] - cp["t_enter"]) * 1000
            gen = [r for r in py["recovers"] if r["cycle"] == idx]
            if gen:
                g = gen[-1]["generation"]
                offs = [o for o in py["offers"] if o["cycle"] == idx and o["gen"] == g]
                if offs:
                    row["py_tail_fully_queued_after_stale_exit_ms"] = (
                        max(o["t_exit"] for o in offs) - sp["t_exit"]) * 1000
                    row["tail_offers"] = len(offs)
        per_cycle.append(row)

    # Bridge round trips for all task-B drains (page t0->t1) and Python share.
    rt, py_share, overhead, gap_js, gap_py = [], [], [], [], []
    for i, d in enumerate(jd):
        p = d.get("py")
        if d.get("t1") is None or not p or "t_exit" not in p:
            continue
        total = d["t1"] - d["t0"]
        inside = (p["t_exit"] - p["t_enter"]) * 1000
        rt.append(total)
        py_share.append(inside)
        overhead.append(total - inside)
    for i in range(len(jd) - 1):
        a, b = jd[i], jd[i + 1]
        if a.get("t1") is not None:
            gap_js.append(b["t0"] - a["t1"])
        pa, pb = a.get("py"), b.get("py")
        if pa and pb and "t_exit" in pa:
            gap_py.append((pb["t_enter"] - pa["t_exit"]) * 1000)

    intervals = [b - a for a, b in zip(frames, frames[1:])]
    modes = sorted({c["mode"] for c in cycles.values()})
    summary = {"run": str(out), "cycles": len(cycles), "by_mode": {}}
    for mode in modes:
        rows = [r for r in per_cycle if r["mode"] == mode]
        st = [r for r in rows if r.get("status") == "stale"]
        summary["by_mode"][mode] = {
            "cycles": len(rows),
            "status_counts": {s: sum(1 for r in rows if r.get("status") == s)
                              for s in sorted({r.get("status") for r in rows})},
            "stale_on_recovery_drain": sum(1 for r in st if r.get("stale_on_recovery_drain")),
            "window_apply_ms": stats([r["window_apply_ms"] for r in st]),
            "window_t1_ms": stats([r["window_t1_ms"] for r in st]),
            "drains_to_correct": stats([r["drains_to_correct"] for r in st]),
            "frames_between": stats([r["frames_between"] for r in st]),
            "cycles_with_frame_between": sum(1 for r in st if r["frames_between"] > 0),
            "py_stale_exit_to_corr_enter_ms": stats([r.get("py_stale_exit_to_corr_enter_ms") for r in st]),
            "py_corr_drain_ms": stats([r.get("py_corr_drain_ms") for r in st]),
            "py_tail_fully_queued_after_stale_exit_ms": stats(
                [r.get("py_tail_fully_queued_after_stale_exit_ms") for r in st]),
            "stale_apply_ms": stats([r["stale_apply_ms"] for r in st]),
            "corr_apply_ms": stats([r["corr_apply_ms"] for r in st]),
            "recovery_updates": stats([r.get("recovery_updates") for r in rows]),
            "errors": sorted({e for r in rows for e in r.get("errors", [])}),
        }
    summary["bridge_roundtrip_ms_all_B_drains"] = {
        "note": "includes long-polls; see immediate subset",
        "total": stats(rt), "python_drain": stats(py_share), "outside_python": stats(overhead)}
    imm = [(t, s, o) for t, s, o in zip(rt, py_share, overhead) if s < 50]
    summary["bridge_roundtrip_ms_immediate"] = {
        "filter": "python drain duration < 50 ms (non-long-poll)",
        "total": stats([x[0] for x in imm]), "python_drain": stats([x[1] for x in imm]),
        "outside_python": stats([x[2] for x in imm])}
    summary["inter_drain_gap_ms"] = {"page_t1_to_next_t0": stats(gap_js),
                                     "python_exit_to_next_enter": stats(gap_py)}
    summary["frame_interval_ms"] = stats(intervals)
    summary["meta"] = js.get("meta")
    (out / "per_cycle.json").write_text(json.dumps(per_cycle, indent=1), encoding="utf-8")
    (out / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    return summary


if __name__ == "__main__":
    print(json.dumps(main(Path(sys.argv[1])), indent=1))
