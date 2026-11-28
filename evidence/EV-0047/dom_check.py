"""For stale cycles: did the rail DOM actually switch to the stale state, and was a frame due?

Usage: python dom_check.py <run>/out  -> prints JSON and writes dom_check.json.
Task 2 is the queued task B; data-status 'waiting' == pending, 'paused' == paused.
"""

from __future__ import annotations

import bisect
import json
import sys
from pathlib import Path

STATUS = {"waiting": "pending", "paused": "paused"}


def main(out: Path) -> dict:
    per = json.loads((out / "per_cycle.json").read_text(encoding="utf-8"))
    js = json.loads((out / "js_log.json").read_text(encoding="utf-8"))
    frames = sorted(js["frames"])
    jd = sorted((d for d in js["drains"] if d.get("t0") is not None), key=lambda d: d["t0"])
    py = json.loads((out / "py_log.json").read_text(encoding="utf-8"))
    by_id = {d["drain_id"]: d for d in py["drains"]}
    dom = [(e["t"], next((STATUS.get(c[1]) for c in e["cards"] if c[0] == "Task 2"), None))
           for e in js["dom"]]
    dom_t = [t for t, _ in dom]

    def shown_at(t):
        i = bisect.bisect_right(dom_t, t) - 1
        return dom[i][1] if i >= 0 else None

    rows = []
    for row in per:
        if row.get("status") != "stale":
            continue
        cyc = [d for d in jd if by_id.get(d["drain_id"], {}).get("cycle") == row["cycle"]]
        rec = next(d for d in cyc if d["replay_from"] is not None)
        idx = jd.index(rec)
        a_stale = jd[idx + 1]["t0"]
        corr = next(d for d in jd[idx + 1:] if d.get("lifecycle") == row["final"])
        a_corr = jd[jd.index(corr) + 1]["t0"]
        before = shown_at(rec["t1"] - 0.05)
        during = shown_at(a_stale + 0.05)
        after = shown_at(a_corr + 0.05)
        lo = bisect.bisect_right(frames, a_stale)
        hi = bisect.bisect_left(frames, corr["t1"])
        rows.append({"cycle": row["cycle"], "final": row["final"], "stale": row["stale_lifecycle"],
                     "shown_before_recovery": before, "shown_after_stale_apply": during,
                     "shown_after_corr_apply": after,
                     "visible_flip": before != row["stale_lifecycle"] and during == row["stale_lifecycle"],
                     "frames_between": hi - lo, "window_apply_ms": a_corr - a_stale})
    flips = [r for r in rows if r["visible_flip"]]
    result = {
        "stale_cycles": len(rows),
        "dom_shows_stale_after_apply": sum(r["shown_after_stale_apply"] == r["stale"] for r in rows),
        "dom_correct_after_corr_apply": sum(r["shown_after_corr_apply"] == r["final"] for r in rows),
        "visible_flip_cycles": len(flips),
        "visible_flip_with_frame_between": sum(r["frames_between"] > 0 for r in flips),
        "stale_equal_to_pre_recovery_display": sum(r["shown_before_recovery"] == r["stale"] for r in rows),
    }
    (out / "dom_check.json").write_text(json.dumps({"summary": result, "rows": rows}, indent=1),
                                        encoding="utf-8")
    return result


if __name__ == "__main__":
    print(json.dumps(main(Path(sys.argv[1])), indent=1))
