"""Recheck the archived O1 observation without running the collection code."""
import hashlib
import json
import re
from datetime import datetime
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
PROJECT = {
    "A": "4e2d43c4a144bddc74a882e1700c3bc1c557a5bc2eaaa1af20aef3fedf2c6c15",
    "B": "6843f5ac7a37b825cef5ea761e8820563c7de43daa84004bf47f8c5afa2605c1",
}
EXPECTED = {
    "open": [150000, None], "search": [2, None], "only_a": [50100, 49950],
    "clear": [150000, None], "sort": [150000, None], "filtered": [2, 1],
}


def require(ok, label):
    if not ok:
        raise ValueError(label)


def digest(path):
    return hashlib.sha256((HERE / path).read_bytes()).hexdigest()


def check_runs(rows, labels, actions, suffixes, prefix=""):
    require([row["label"] for row in rows] == labels, "run order")
    starts = [datetime.fromisoformat(row["started"]) for row in rows]
    require(starts == sorted(set(starts)), "start times")
    require(len({row["pid"] for row in rows}) == len(rows), "process reuse")
    keys = {prefix + name + suffix for name in actions for suffix in suffixes}
    for row in rows:
        require(row["project"] == PROJECT[row["label"][0]], "product identity")
        require(list(row["samples"]) == actions, "actions")
        require(all(type(v) is int and v > 0 for v in row["samples"].values()), "duration")
        require(set(row["checks"]) == keys, "missing observations")
        require(all(re.fullmatch("[0-9a-f]{64}", v) for v in row["checks"].values()), "digest")
        require(row["checks"] == rows[0]["checks"] and row["counts"] == rows[0]["counts"],
                "output mismatch")


def validate(data):
    require(data["base"] == "71580276dbd29581f2504edb9cf7ef67e6c3719b", "base")
    require(data["machine"] == "AMD64" and data["python"].startswith("3.15.2 ")
            and data["platform"] == "Windows-11-10.0.26300-SP0" and data["count"] == 24
            and data["seed"] == "7" and data["gc"] is True, "runtime")
    require(data["common"] == digest("common.py") and data["driver"] == digest("compare.py"),
            "measurement code")
    rows = data["runs"]
    check_runs(rows, ["A1", "B1", "B2", "A2", "A3", "B3"], list(EXPECTED),
               ["-buffers", "-views"], "compare-")
    require(rows[0]["counts"] == {"compare-"+k:v for k,v in EXPECTED.items()}, "fixture")
    totals = {"A": [], "B": []}
    for row in rows:
        total = sum(row["samples"].values())
        require(total == row["total_ns"], "incorrect total")
        totals[row["label"][0]].append(total)
    require(median(totals["B"]) < median(totals["A"]), "median improvement")
    diagnostic = data["diagnostics"]
    for name, population in (("plan-base", 119999), ("plan-information-heavy", 239999),
                             ("inventory-base", 120000), ("inventory-information-heavy", 240000)):
        pair = diagnostic[name]
        actions = ["open", "search", "filter", "clear", "sort", "filtered"]
        if name.startswith("inventory"):
            actions.insert(1, "select")
        check_runs(pair, ["A1", "B1"], [name+"-"+a for a in actions], ["-buffers", "-scope", "-views"])
        require(pair[0]["counts"][name+"-open"][0] == population, "scale fixture")
        require(all(r["driver"] == digest("scale.py") for r in pair), "scale driver")
    rail = diagnostic["rail"]
    check_runs(rail, ["A1", "B1"], ["rail-True-0", "rail-False-1", "rail-False-2", "rail-True-3"], [""])
    require(all(r["driver"] == digest("rail.py") for r in rail), "rail driver")
    require(list(rail[0]["counts"].values()) == [2]*4, "rail population")
    return {k: {"min": min(v), "median": median(v), "max": max(v)} for k,v in totals.items()}


if __name__ == "__main__":
    result = validate(json.loads((HERE / "o1.json").read_bytes()))
    print(json.dumps({"raw_sha256": digest("o1.json"), "validator_sha256": digest("validate_o1.py"),
                      "compare_total_ns": result, "matched_compare_runs": 6, "matched_scale_actions": 26,
                      "matched_setup_reads_per_variant": 4}, indent=2))
