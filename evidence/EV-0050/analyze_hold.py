"""Derive Down-hold metrics from scratch hold-probe receipts (study build/m2-loading-20261201)."""
import json
import statistics
import sys
from collections import Counter
from pathlib import Path

STUDY = Path(__file__).resolve().parents[1]


def med(values):
    values = [v for v in values if v is not None]
    if not values:
        return "-"
    return f"{statistics.median(values):.1f} ({min(values):.1f}-{max(values):.1f}) n={len(values)}"


def visible(frame):
    # What the user sees as the moving highlight: the rendered highlighted row, else the active row.
    for name in ("highlighted_max", "active_attr", "active_descendant", "focus_row"):
        if frame.get(name) is not None:
            return frame[name]
    return None


def analyze_hold(hold, viewport_height):
    start = hold["start_index"]
    last_full = start + int(viewport_height // 24) - 1
    setup_top = hold["setup"]["scroll_top"]
    presses = hold["presses"]
    frames = hold["frames"]
    commands = hold["commands"]
    targets = [start + index + 1 for index in range(len(presses))]
    # Visible moves.
    moves = []
    previous = visible(hold["setup"])
    for frame in frames:
        value = visible(frame)
        if value is not None and previous is not None and value != previous:
            moves.append({"t": frame["t"], "from": previous, "to": value, "jump": value - previous,
                          "scrolled": frame["scroll_top"] != setup_top})
        if value is not None:
            previous = value
    # Per-press latency to the first frame whose visible index reaches the press target.
    latencies = {"mid": [], "scroll": []}
    for press, target in zip(presses, targets):
        frame = next((f for f in frames if f["t"] >= press["t"] and (visible(f) or -1) >= target), None)
        phase = "mid" if target <= last_full else "scroll"
        latencies[phase].append(None if frame is None else frame["t"] - press["t"])
    phases = {"mid": [m for m in moves if m["to"] <= last_full], "scroll": [m for m in moves if m["to"] > last_full]}
    first_scroll = next((f["t"] for f in frames if f["scroll_top"] != setup_top), None)
    result = {"cadence_ms": hold["cadence_ms"], "settled_error": hold["settled_error"],
              "final_visible": visible(frames[-1]) if frames else None, "expected_final": hold["expected_final"],
              "presses": len(presses), "handled": sum(p["handled"] for p in presses),
              "press_target": Counter(p["target"] for p in presses),
              "input_cadence_actual": [b["t"] - a["t"] for a, b in zip(presses, presses[1:])],
              "press_end": presses[-1]["t"] - hold["started"], "first_scroll": None if first_scroll is None else first_scroll - hold["started"],
              "phases": {}}
    for phase, phase_moves in phases.items():
        mid_presses = [t for t in targets if (t <= last_full) == (phase == "mid")]
        intervals = [b["t"] - a["t"] for a, b in zip(phase_moves, phase_moves[1:])]
        result["phases"][phase] = {"presses": len(mid_presses), "moves": len(phase_moves),
                                   "jumps": [m["jump"] for m in phase_moves], "intervals": intervals,
                                   "latency": latencies[phase]}
    # RPCs split at the first visible scroll.
    split = first_scroll if first_scroll is not None else float("inf")
    for phase, chooser in (("mid", lambda c: c["submitted"] < split), ("scroll", lambda c: c["submitted"] >= split)):
        chosen = [c for c in commands if chooser(c)]
        result["phases"][phase]["commands"] = Counter(c["command"] for c in chosen)
        result["phases"][phase]["round_trip"] = {name: [c["validated_at"] - c["submitted"] for c in chosen
                                                         if c["command"] == name and c.get("validated_at") is not None]
                                                  for name in {c["command"] for c in chosen}}
        window_offsets = [c["offset"] for c in chosen if c["offset"] is not None]
        result["phases"][phase]["window_offsets"] = window_offsets
    result["dom_ms"] = [r["dom_ns"] / 1e6 for r in hold["window_requests"] if r.get("dom_ns")]
    result["window_adopted"] = sum(1 for r in hold["window_requests"] if r.get("adopted"))
    result["window_total"] = len(hold["window_requests"])
    result["longtasks"] = [round(x["duration"], 1) for x in hold["longtasks"]]
    return result


def main(paths):
    lines = []
    by_group = {}
    for path in paths:
        receipt = json.loads(Path(path).read_text(encoding="utf-8"))
        browser = receipt["browser"]
        viewport = browser["profile"]["viewport_height"]
        for hold in browser["holds"]:
            key = (Path(path).parent.name, browser["fixture"]["case"], hold["cadence_ms"])
            by_group.setdefault(key, []).append(analyze_hold(hold, viewport))
    for (build, case, cadence), holds in sorted(by_group.items()):
        lines.append(f"\n## {build} {case} cadence={cadence}ms holds={len(holds)}")
        lines.append("  settled: " + ", ".join(str(h["settled_error"] is None) for h in holds)
                     + "; final/expected: " + ", ".join(f"{h['final_visible']}/{h['expected_final']}" for h in holds)
                     + "; handled: " + ", ".join(str(h["handled"]) for h in holds)
                     + "; key target: " + ", ".join(str(dict(h["press_target"])) for h in holds))
        lines.append("  actual input cadence ms: " + med([v for h in holds for v in h["input_cadence_actual"]])
                     + "; presses end ms: " + med([h["press_end"] for h in holds])
                     + "; first scroll ms: " + med([h["first_scroll"] for h in holds]))
        for phase in ("mid", "scroll"):
            phases = [h["phases"][phase] for h in holds]
            commands = Counter()
            for p in phases:
                commands.update(p["commands"])
            presses = sum(p["presses"] for p in phases)
            moves = sum(p["moves"] for p in phases)
            lines.append(f"  [{phase}] presses={presses} visible_moves={moves} (moves/press={moves / max(presses, 1):.2f})")
            lines.append(f"    jump rows: {med([j for p in phases for j in p['jumps']])}; jump histogram: {dict(sorted(Counter(j for p in phases for j in p['jumps']).items()))}")
            lines.append(f"    interval between visible moves ms: {med([v for p in phases for v in p['intervals']])}")
            lines.append(f"    keydown->visible latency ms: {med([v for p in phases for v in p['latency']])}; unreached={sum(v is None for p in phases for v in p['latency'])}")
            lines.append(f"    commands (all holds): {dict(commands)}; per press: " + ", ".join(f"{k}={v / max(presses, 1):.2f}" for k, v in commands.items()))
            names = sorted({n for p in phases for n in p["round_trip"]})
            for name in names:
                lines.append(f"    round trip {name} ms: {med([v for p in phases for v in p['round_trip'].get(name, [])])}")
        lines.append(f"  window reads adopted/total: {sum(h['window_adopted'] for h in holds)}/{sum(h['window_total'] for h in holds)}; dom ms per adopted window: {med([v for h in holds for v in h['dom_ms']])}")
        lines.append(f"  long tasks (>50ms) per hold: {[len(h['longtasks']) for h in holds]}; durations: {med([v for h in holds for v in h['longtasks']])}")
    text = "\n".join(lines)
    sys.stdout.write(text + "\n")
    return text


if __name__ == "__main__":
    output = main(sys.argv[1:])
