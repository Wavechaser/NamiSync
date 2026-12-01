"""Recompute the Down-hold headline metrics from the hold-events-*.json files of EV-0050.

Usage: python recompute_headlines.py [RECORD_DIR]. Same rules as the study's
compare_hold.py over the raw receipts; frames are the retained change points.
"""
import json
import math
import statistics
import sys
from collections import Counter
from pathlib import Path


def pct(values, q):
    values = sorted(values)
    return values[max(0, math.ceil(q * len(values)) - 1)] if values else None


def stat(values):
    values = [v for v in values if v is not None]
    if not values:
        return "-"
    return f"median {statistics.median(values):.1f}, p95 {pct(values, 0.95):.1f}, max {max(values):.1f} (n={len(values)})"


def value(frame, marker):
    _, highlighted, active, focus, _first = frame
    if marker == "highlight":
        return highlighted
    return active if active is not None else focus


def metrics(hold, marker):
    start, frames, presses = hold["start_index"], hold["frames"], hold["presses"]
    last_full = start + int(hold["viewport_height"] // 24) - 1
    setup = hold["setup"]
    previous = setup[0] if marker == "highlight" else (setup[1] if setup[1] is not None else setup[2])
    moves = []
    for frame in frames:
        current = value(frame, marker)
        if current is not None and previous is not None and current != previous:
            moves.append((frame[0], current - previous, current))
        if current is not None:
            previous = current
    final, final_at = previous, None
    for frame in frames:
        final_at = (final_at or frame[0]) if value(frame, marker) == final else None
    latencies = []
    for index, (pressed, _scheduled) in enumerate(presses):
        hit = next((f[0] for f in frames if f[0] >= pressed and (value(f, marker) or -1) >= start + index + 1), None)
        latencies.append(None if hit is None else hit - pressed)
    mutations = [c for c in hold["commands"] if "highlight" in c[0]]
    return {"intervals": [b[0] - a[0] for a, b in zip(moves, moves[1:])],
            "mid": [b[0] - a[0] for a, b in zip(moves, moves[1:]) if b[2] <= last_full],
            "scroll": [b[0] - a[0] for a, b in zip(moves, moves[1:]) if b[2] > last_full],
            "hops": [m[1] for m in moves], "presses": len(presses), "final": final,
            "lost": hold["expected_final"] - final, "release": None if final_at is None else final_at - presses[-1][0],
            "latency": latencies, "conflicts": sum(c[3] == "conflict" for c in mutations), "mutations": len(mutations),
            "reads": hold["window_reads"], "adopted": hold["window_adopted"], "dom": hold["window_dom_ms"],
            "details": sum("detail" in c[0] for c in hold["commands"]), "settled": hold["settled_error"] is None}


def main(root):
    lines = []
    for name in ("plan-33ms-before", "plan-33ms-after", "inventory-50ms-before", "inventory-50ms-after"):
        holds = json.loads((root / f"hold-events-{name}.json").read_text(encoding="utf-8"))["holds"]
        for marker in ("highlight", "active") if name.startswith("inventory") else ("highlight",):
            rows = [metrics(hold, marker) for hold in holds]
            presses = sum(r["presses"] for r in rows)
            moves = sum(len(r["hops"]) for r in rows)
            lines += [f"## {name} marker={marker} holds={len(rows)}",
                      f"  settled {sum(r['settled'] for r in rows)}/{len(rows)}; final rows {[r['final'] for r in rows]}; presses lost per hold {[r['lost'] for r in rows]}",
                      f"  paint interval ms: all {stat([v for r in rows for v in r['intervals']])}",
                      f"    mid-list {stat([v for r in rows for v in r['mid']])}; scrolling {stat([v for r in rows for v in r['scroll']])}",
                      f"  rows per paint: {stat([v for r in rows for v in r['hops']])}; histogram {dict(sorted(Counter(v for r in rows for v in r['hops']).items()))}",
                      f"  paints per press {moves / presses:.2f} ({moves}/{presses}); window reads adopted {sum(r['adopted'] for r in rows)}/{sum(r['reads'] for r in rows)}",
                      f"  keydown->painted ms: {stat([v for r in rows for v in r['latency']])}; unreached {sum(v is None for r in rows for v in r['latency'])}",
                      f"  last key -> final row painted ms: {stat([r['release'] for r in rows])}",
                      f"  highlight mutations per hold {[r['mutations'] for r in rows]}; conflicts per hold {[r['conflicts'] for r in rows]}",
                      f"  DOM ms per adopted window {stat([v for r in rows for v in r['dom']])}",
                      f"  Details reads per hold {[r['details'] for r in rows]}"]
            trips = {}
            for hold in holds:
                for command, submitted, validated, *_ in hold["commands"]:
                    if validated is not None:
                        trips.setdefault(command, []).append(validated - submitted)
            lines += [f"  round trip ms {command}: {stat(values)}" for command, values in sorted(trips.items())]
    print("\n".join(lines))


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent)
