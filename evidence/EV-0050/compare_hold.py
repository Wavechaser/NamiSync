"""Before/after Down-hold comparison metrics (study build/m2-loading-20261201)."""
import json
import math
import statistics
import sys
from collections import Counter
from pathlib import Path


def pct(values, q):
    values = sorted(v for v in values if v is not None)
    if not values:
        return None
    return values[max(0, math.ceil(q * len(values)) - 1)]


def stat(values):
    values = [v for v in values if v is not None]
    if not values:
        return "-"
    return f"median {statistics.median(values):.1f}, p95 {pct(values, 0.95):.1f}, max {max(values):.1f} (n={len(values)})"


def value_of(frame, marker):
    if marker == "highlight":
        return frame["highlighted_max"]
    return frame["active_attr"] if frame["active_attr"] is not None else frame["focus_row"]


def hold_metrics(hold, viewport_height, marker):
    start, presses, frames = hold["start_index"], hold["presses"], hold["frames"]
    last_full = start + int(viewport_height // 24) - 1
    expected = hold["expected_final"]
    previous = value_of(hold["setup"], marker)
    moves = []
    for frame in frames:
        value = value_of(frame, marker)
        if value is not None and previous is not None and value != previous:
            moves.append((frame["t"], value - previous, value))
        if value is not None:
            previous = value
    final = previous
    release = presses[-1]["t"]
    final_frame = None
    for frame in frames:
        if value_of(frame, marker) == final:
            final_frame = final_frame or frame["t"]
        else:
            final_frame = None
    latencies = []
    for index, press in enumerate(presses):
        target = start + index + 1
        hit = next((f["t"] for f in frames if f["t"] >= press["t"] and (value_of(f, marker) or -1) >= target), None)
        latencies.append(None if hit is None else hit - press["t"])
    commands = hold["commands"]
    mutations = [c for c in commands if "highlight" in c["command"]]
    return {
        "moves": moves, "intervals": [b[0] - a[0] for a, b in zip(moves, moves[1:])],
        "intervals_mid": [b[0] - a[0] for a, b in zip(moves, moves[1:]) if b[2] <= last_full],
        "intervals_scroll": [b[0] - a[0] for a, b in zip(moves, moves[1:]) if b[2] > last_full],
        "hops": [m[1] for m in moves], "presses": len(presses), "final": final, "expected": expected,
        "lost": expected - final if final is not None else None,
        "release_to_final": None if final_frame is None else final_frame - release,
        "latency": latencies,
        "conflicts": sum(c.get("disposition") == "conflict" for c in mutations),
        "mutations": len(mutations),
        "mutation_kinds": Counter((c.get("payload") or {}).get("gesture") for c in mutations),
        "reads": len(hold["window_requests"]), "adopted": sum(1 for r in hold["window_requests"] if r.get("adopted")),
        "dom": [r["dom_ns"] / 1e6 for r in hold["window_requests"] if r.get("dom_ns")],
        "details": sum("detail" in c["command"] for c in commands),
        "settled": hold["settled_error"] is None,
    }


def main(groups):
    out = []
    for label, case, cadence, marker, paths in groups:
        holds = []
        for path in paths:
            browser = json.loads(Path(path).read_text(encoding="utf-8"))["browser"]
            vh = browser["profile"]["viewport_height"]
            holds += [hold_metrics(h, vh, marker) for h in browser["holds"] if h["cadence_ms"] == cadence]
        presses = sum(h["presses"] for h in holds)
        moves = sum(len(h["moves"]) for h in holds)
        hops = Counter(x for h in holds for x in h["hops"])
        out.append(f"\n## {label} {case} {cadence}ms marker={marker} holds={len(holds)} ({', '.join(Path(p).name for p in paths)})")
        out.append(f"  settled {sum(h['settled'] for h in holds)}/{len(holds)}; final rows {[h['final'] for h in holds]} expected {holds[0]['expected']}; presses lost per hold {[h['lost'] for h in holds]}")
        out.append(f"  paint interval ms: all {stat([v for h in holds for v in h['intervals']])}")
        out.append(f"    mid-list {stat([v for h in holds for v in h['intervals_mid']])}; scrolling {stat([v for h in holds for v in h['intervals_scroll']])}")
        out.append(f"  rows per paint: {stat([x for h in holds for x in h['hops']])}; histogram {dict(sorted(hops.items()))}")
        out.append(f"  paints per press {moves / max(presses, 1):.2f} ({moves}/{presses}); window reads adopted {sum(h['adopted'] for h in holds)}/{sum(h['reads'] for h in holds)}")
        out.append(f"  keydown->painted ms: {stat([v for h in holds for v in h['latency']])}; unreached {sum(v is None for h in holds for v in h['latency'])}")
        out.append(f"  last key -> final row painted ms: {stat([h['release_to_final'] for h in holds])}; per hold {[None if h['release_to_final'] is None else round(h['release_to_final'], 1) for h in holds]}")
        out.append(f"  highlight mutations per hold {[h['mutations'] for h in holds]}; conflicts per hold {[h['conflicts'] for h in holds]}; kinds {dict(sum((h['mutation_kinds'] for h in holds), Counter()))}")
        out.append(f"  window reads per hold {[h['reads'] for h in holds]}; DOM ms per adopted window {stat([v for h in holds for v in h['dom']])}")
        out.append(f"  Details reads per hold {[h['details'] for h in holds]}")
    text = "\n".join(out) + "\n"
    sys.stdout.write(text)
    return text


if __name__ == "__main__":
    study = Path(__file__).resolve().parents[1]
    p = lambda *names: [str(study / n) for n in names]
    groups = []
    for label in ("before", "after"):
        groups.append((label, "plan-base", 33, "highlight", p(f"hold-{label}/hold-plan-base-c1.json", f"hold-{label}/hold-plan-base-c2.json")))
    for label in ("before", "after"):
        for marker in ("highlight", "active"):
            groups.append((label, "inventory-base", 50, marker, p(f"hold-{label}/hold-inventory-base-c1.json", f"hold-{label}/hold-inventory-base-c2.json")))
    for label in ("before", "after"):
        groups.append((label, "plan-base", 50, "highlight", p(f"hold-{label}/hold-plan-base-c1.json", f"hold-{label}/hold-plan-base-c2.json")))
        groups.append((label, "inventory-base", 33, "highlight", p(f"hold-{label}/hold-inventory-base-c1.json", f"hold-{label}/hold-inventory-base-c2.json")))
    text = main(groups)
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text(text, encoding="utf-8")
