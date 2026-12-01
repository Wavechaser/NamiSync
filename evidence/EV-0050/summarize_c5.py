"""Compact v0.1.0-vs-HEAD C5 comparison table from the two baseline reports."""
import json
import statistics
import sys
from pathlib import Path

STUDY = Path(__file__).resolve().parents[1]
GESTURES = ("initial", "sequential", "jump", "covered-return", "burst", "keyboard")
FIELDS = ("covered_ns", "paint_opportunity_ns", "settlement_ns", "uncovered_ns")


def load(build, case):
    data = json.loads((STUDY / f"c5-{build}" / f"c5-baseline-{case}.json").read_text(encoding="utf-8"))
    return data.get("observation", data)


def ms(value):
    return f"{value / 1e6:.1f}"


def triple(values):
    if not values:
        return "-"
    return f"{ms(statistics.median(values))} ({ms(min(values))}-{ms(max(values))})"


def plain(values):
    if not values:
        return "-"
    return f"{statistics.median(values):g} ({min(values):g}-{max(values):g})"


def rows(report, gesture):
    samples, requests = [], []
    per_child = []
    for child in report["children"]:
        browser = child["browser"]
        own = [row for row in browser["gestures"] if row["kind"] == gesture]
        samples.extend(own)
        per_child.append(statistics.median(row["paint_opportunity_ns"] for row in own))
        requests.extend(row for row in browser["requests"]
                        if row["gesture"] is not None and row["gesture"].rsplit("-", 1)[0] == gesture)
    return samples, requests, per_child


def main():
    out = []
    for case in ("plan-base", "inventory-base"):
        reports = {build: load(build, case) for build in ("v010", "head")}
        out.append(f"\n## {case}  (ms: median (min-max); counts: median (min-max) per gesture)")
        for gesture in GESTURES:
            out.append(f"\n### {gesture}")
            for build, report in reports.items():
                samples, requests, per_child = rows(report, gesture)
                adopted = [row for row in requests if row["adopted"]]
                parts = [f"{field[:-3]}={triple([s[field] for s in samples])}" for field in FIELDS]
                parts.append(f"requests={plain([s['request_count'] for s in samples])}")
                parts.append(f"discarded={plain([s['discarded_responses'] for s in samples])}")
                parts.append(f"max_outstanding={plain([s['maximum_outstanding'] for s in samples])}")
                parts.append(f"round_trip={triple([r['round_trip_ns'] for r in requests])}")
                parts.append(f"dom={triple([r['dom_ns'] for r in adopted])}")
                parts.append("child_paint_medians=" + "/".join(ms(v) for v in per_child))
                out.append(f"- {build}: n={len(samples)} req={len(requests)} " + "; ".join(parts))
    text = "\n".join(out)
    (STUDY / "c5-comparison.txt").write_text(text + "\n", encoding="utf-8")
    sys.stdout.write(text + "\n")


if __name__ == "__main__":
    main()

