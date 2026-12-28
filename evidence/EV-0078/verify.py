"""Recalculate the O4 diagnostics. No speed or memory limit applies."""
import json
from pathlib import Path
from statistics import median

def require(check, reason):
    if not check:
        raise ValueError(reason)

def stats(samples):
    return " / ".join(f"{x:.4f}" for x in (min(samples), median(samples), max(samples)))

d = json.loads(Path(__file__).with_name("samples.json").read_bytes())
env = d["environment"]
require(env["os"] == "Windows-11-10.0.26300-SP0" and env["sqlite"] == "3.53.4"
        and env["python"].startswith("3.15.2 "), "environment")
require(d["exact_A"] and d["equality"]["shared"] == d["shared"], "same fixture")
for key in ("full", "resume", "history"):
    require(d["exact_B"][key] and d["equality"][key], key)
for state in (d["shared"], d["exact_B"]):
    require(state["operations"] == 90001 and state["settled"] == state["evidence"] == state["items"] == 90000, "state")
rows = d["opens"]
require(len(rows) == d["matched"] == len({r["pid"] for r in rows}) == 14, "children")
require([(r["tag"],r["mode"]) for r in rows] ==
        [(t,m) for t in "ABBAAB" for m in ("full","resume")] + [(t,"controls") for t in "AB"], "order")
print("Minimum / median / maximum")
for mode in ("full", "resume"):
    for tag in "AB":
        group = [r for r in rows if r["mode"] == mode and r["tag"] == tag]
        require(all(r["elapsed_ns"] > 0 and r["peak"] > 0 for r in group), mode)
        print(mode, tag, "s", stats([r["elapsed_ns"]/1e9 for r in group]),
              "peak MiB", stats([r["peak"]/2**20 for r in group]))
for r in rows[-2:]:
    for name in ("rail", "pause_all"):
        c = r[name]
        require(0 < c["offset_ns"] < c["offset_ns"]+c["elapsed_ns"] == c["completion_ns"] < r["elapsed_ns"], name)
        print(name, r["tag"], "ms elapsed, completion", c["elapsed_ns"]/1e6, c["completion_ns"]/1e6)
full, resume, a, b = d["diagnostics"]
for row, mode in ((full, "full"), (resume, "resume")):
    s = row["spans"]
    require(row["mode"] == mode and all(0 <= x < y <= row["elapsed_ns"] for x,y in s.values()), "stages")
    require(("_project_plan" in s) == ("_plan_view" in s) == (mode == "full"), "review")
    print(mode, "s", {k:round((y-x)/1e9,4) for k,(x,y) in s.items()})
    print("before Plan s", (s["Plan"][0]-s["_execution"][0])/1e9)
for r,t in ((a,"A"), (b,"B")):
    require(r["revision"] == t and r["accepted"], "Resume")
    print(t, "through acceptance s", r["elapsed_ns"]/1e9)
groups = d["grouping"]
require([r["tag"] for r in groups] == list("ABBAAB") and len({r["prefix"] for r in groups}) == 1, "prefix")
for r in groups:
    for key in ("assignments","operations"):
        require(r[key]["singles"] == 90001 and r[key]["groups"] == 1407 and r[key]["ns"] > 0, key)
for t in "AB":
    print(t, "JSON s", stats([(r["assignments"]["ns"]+r["operations"]["ns"])/1e9 for r in groups if r["tag"] == t]))
print("PASS")
