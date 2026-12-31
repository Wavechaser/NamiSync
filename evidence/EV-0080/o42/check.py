"""Run python <record>/check.py <samples.jsonl>"""
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import sys


def require(condition, label):
    if not condition:
        raise ValueError(label)


script = Path(__file__)
driver = "2e800ae091980f44783acd78afaa282897e3f3a36ac709d1cb9bce1a8a5aed69"
# The Windows Git archive uses CRLF for A. B is the LF-normalized overlay.
sources = {"A": "d75ae03355c9108f174ebc0240bcf94f8063b66e4218149c6db64d575f740fe4",
           "B": "a5199f217a908a71fb782f4ef7aced712a00013170e96fcf3feb07f69017c2cb"}
require(sha256(script.with_name("measure.py").read_bytes()).hexdigest() == driver, "driver")
raw = Path(sys.argv[1]).read_bytes()
samples = [json.loads(line) for line in raw.splitlines()]
require([r["label"] for r in samples] == list("ABBAAB"), "schedule")
require(len({r["pid"] for r in samples}) == 6, "fresh children")
for r in samples:
    require(r["base"] == "a8718ebac3f90fa1694de76eb4a5fef37e43ee41" and
            r["producer"] == driver and r["source"] == sources[r["label"]] and
            r["fixture"] == "c959858cfa495dd07ae4436505ad6ded57c72958584953a91b50b51c4e3ae5e6", "inputs")
    require(r["python"].startswith("3.15.2 ") and r["windows"].startswith("Windows-11")
            and r["architecture"] == "AMD64" and r["seed"] == "17", "profile")
    for key in ("python", "dll", "executable", "windows", "third_party", "observations"):
        require(r[key] == samples[0][key], key)
    require(r["opened_ns"] > 0 and len(r["updates_ns"]) == 9 and min(r["updates_ns"]) > 0, "timing")
    require(r["peak_commit"] >= r["private"] > 0 and r["bytes"] == sum(r["sizes"].values()), "memory")
    require(r["counts"]["ComparisonSnapshot"] == r["counts"]["ComparisonReview"] == 1 and
            r["counts"]["ComparisonRow"] == r["counts"]["NodeTreeNode"] == 150001, "loaded graph")

states = samples[0]["observations"]
totals = [150000, 2, 50100, 150000, 150000, 2, 150000, 149001, 999, 150000]
require([s["summary"]["total"] for s in states] == totals, "visible counts")
require([s["filtered"] for s in states] == [None, None, 49950, None, None, 1, None, None, 999, None],
        "filtered counts")
require(states[0]["anchor"] == states[-1]["anchor"] == 149999 and states[7]["anchor"] is None
        and states[8]["anchor"] == 998, "anchor")
for i, state in enumerate(states):
    summary = state["summary"]
    require(summary["view_revision"] == i and summary["large"] and not summary["recorded"], "revision")
    require((summary["sort_column"], summary["sort_direction"]) ==
            (("a-size", "descending") if i in (4, 5) else ("filename", "ascending")), "sort")
    require(summary["search_query"] == ("F149848" if i in (1, 5) else "")
            and summary["filters"] == (["only-a"] if i in (2, 5) else []), "gesture")
    require(state["lengths"][:2] == [150001, 150001] and len(state["buffers"]) == 6, "buffers")
    require(all(len(d) == 64 for d in [*state["buffers"], state["windows"], state["details"]]), "digests")
    if i not in (4, 5):
        require(state["buffers"][0] == state["buffers"][1] == states[0]["buffers"][0], "default ranks")
require(states[0]["buffers"] == states[6]["buffers"] == states[-1]["buffers"], "return to default")
require(states[0]["buffers"][0] != states[4]["buffers"][0], "alternate order")

report = {}
for label in sources:
    group = [r for r in samples if r["label"] == label]
    report[label] = {}
    for key in ("opened_ns", "bytes", "private", "peak_commit"):
        values = [r[key] for r in group]
        report[label][key] = [min(values), median(values), max(values)]
require(report["B"]["opened_ns"][1] < report["A"]["opened_ns"][1], "opening median")
print(json.dumps(dict(checker=sha256(script.read_bytes()).hexdigest(), samples=sha256(raw).hexdigest(),
                      result="pass", matched_states=len(states), min_median_max=report), indent=2))
