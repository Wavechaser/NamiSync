"""Build the compacted EV files for the loading / Down-hold study into build/.../promote/."""
import hashlib
import json
from pathlib import Path

STUDY = Path(__file__).resolve().parents[1]
OUT = STUDY / "promote"
OUT.mkdir(exist_ok=False)
REL = "build/m2-loading-20261201/"


def identity(path):
    data = path.read_bytes()
    return {"source": REL + path.relative_to(STUDY).as_posix(), "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def dump(name, value):
    (OUT / name).write_text(json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True) + "\n", encoding="utf-8")


# C5 summary: per build/case the collector's own aggregate statistics, per-child paint medians and identities.
c5 = {"description": "GUI-C5 table-loading baseline reports condensed: the collector's aggregate statistics (count/median/minimum/maximum per gesture, ns), per-child paint_opportunity medians, and child runtime/profile identities. Raw per-request/per-frame data dropped.", "builds": {}}
for build, commit in (("v010", "b0a3fe133745b2212b8c7d1254c317879e980f90"), ("head", "86d925d37fc2031d6f5d2a197a2deedf2e855380")):
    for case in ("plan-base", "inventory-base"):
        path = STUDY / f"c5-{build}" / f"c5-baseline-{case}.json"
        report = json.loads(path.read_text(encoding="utf-8"))
        observation = report["observation"]
        children = []
        for child in observation["children"]:
            browser = child["browser"]
            medians = {}
            for kind in ("initial", "sequential", "jump", "covered-return", "burst", "keyboard"):
                values = sorted(g["paint_opportunity_ns"] for g in browser["gestures"] if g["kind"] == kind)
                medians[kind] = values[len(values) // 2]
            children.append({"profile": browser["profile"], "runtime": child["runtime"], "headed_runtime": child["headed_runtime"],
                             "instrumentation_restored": child["instrumentation"]["restored"], "paint_opportunity_median_ns": medians})
        c5["builds"].setdefault(build, {})[case] = {"input": identity(path), "commit": commit, "status": report["status"],
            "environment": report["environment"], "statistics": observation["statistics"], "children": children}
dump("c5-summary.json", c5)

def change_points(frames, rel):
    kept, previous = [], None
    for index, f in enumerate(frames):
        key = (f["highlighted_max"], f["active_attr"], f["focus_row"], f["first"])
        if index == 0 or key != previous or index == len(frames) - 1:
            kept.append([rel(f["t"]), *key])
        previous = key
    return kept


# Hold event logs (compact): every frame (compact), every press and every bridge command, per hold, for the headline groups.
DISP = {None: 0, "current": 1, "applied": 2, "conflict": 3, "unavailable": 4}
r1 = lambda value: None if value is None else round(value, 1)
summary = {"description": "Identities of the eight raw Down-hold receipts condensed into the hold-events files: source path, size, SHA-256, child runtime and headed runtime, viewport profile, fixture case, instrumentation restoration and input method.", "receipts": {}}
for build in ("before", "after"):
    for case, cadence in (("plan-base", 33), ("inventory-base", 50)):
        holds = []
        for child in ("c1", "c2"):
            path = STUDY / f"hold-{build}" / f"hold-{case}-{child}.json"
            receipt = json.loads(path.read_text(encoding="utf-8"))
            browser = receipt["browser"]
            summary["receipts"][f"{build}/{case}-{child}"] = {"input": identity(path), "runtime": receipt["runtime"], "headed_runtime": receipt["headed_runtime"],
                "profile": browser["profile"], "fixture_case": browser["fixture"]["case"], "instrumentation_restored": receipt["instrumentation"]["restored"],
                "input_method": browser["input_method"]}
            for hold in browser["holds"]:
                if hold["cadence_ms"] != cadence:
                    continue
                t0 = hold["started"]
                rel = lambda value: r1(value - t0) if value is not None else None
                setup = hold["setup"]
                holds.append({
                    "child": child, "hold": hold["hold"], "cadence_ms": cadence, "start_index": hold["start_index"],
                    "expected_final": hold["expected_final"], "settled_error": hold["settled_error"],
                    "viewport_height": browser["profile"]["viewport_height"],
                    "setup": [setup["highlighted_max"], setup["active_attr"], setup["focus_row"], setup["first"], setup["scroll_top"]],
                    "presses": [[rel(p["t"]), rel(p["scheduled"])] for p in hold["presses"]],
                    "frame_fields": ["t", "highlighted_max", "active_attr", "focus_row", "first"],
                    "frames_note": "change points only: the first frame, every frame whose highlighted/active/focus row or first visible row differs from the previous frame, and the last frame",
                    "frame_count": len(hold["frames"]),
                    "frames": change_points(hold["frames"], rel),
                    "command_fields": ["command", "submitted", "validated", "disposition", "offset", "gesture"],
                    "commands": [[c["command"], rel(c["submitted"]), rel(c.get("validated_at")), c.get("disposition"), c["offset"],
                                  (c.get("payload") or {}).get("gesture")] for c in hold["commands"]],
                    "window_dom_ms": [r1(w["dom_ns"] / 1e6) for w in hold["window_requests"] if w.get("dom_ns")],
                    "window_reads": len(hold["window_requests"]),
                    "window_adopted": sum(1 for w in hold["window_requests"] if w.get("adopted")),
                })
        dump(f"hold-events-{case.split('-')[0]}-{cadence}ms-{build}.json", {
            "description": f"Down-hold events, {case}, {cadence} ms, build {build}: per hold the animation-frame change points (see frames_note), every synthetic key press and every bridge command; times in ms relative to hold start, rounded to 0.1 ms.",
            "holds": holds})
dump("hold-receipts.json", summary)
for path in sorted(OUT.iterdir()):
    print(path.name, path.stat().st_size)
