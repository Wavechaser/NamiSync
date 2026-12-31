"""python <record>/check.py <samples.jsonl>"""
from hashlib import sha256
import json
from pathlib import Path
import sys


def require(valid, message):
    if not valid:
        raise ValueError(message)


base = "0aca9a97838c34100c6ef901900df153f6d8289f"
sources = {
    "before": "375c3a202e6858c9639aba892b8a376059efb5b2663aef528c1282409211bcba",
    "after": "038100f61c48e7833d646cb5b6eb967a8bbd2c25b51d884adabb26f3d61469f4",
}
driver = "c959858cfa495dd07ae4436505ad6ded57c72958584953a91b50b51c4e3ae5e6"
script = Path(__file__)
require(sha256(script.with_name("measure.py").read_bytes()).hexdigest() == driver, "changed producer")
raw = Path(sys.argv[1]).read_bytes()
rows = [json.loads(line) for line in raw.splitlines()]
cases = ("mixed", "matching", "recorded")
require([(r["fixture"], r["label"]) for r in rows] == [(c, s) for c in cases for s in sources], "schedule")
report = {}
for before, after in zip(rows[::2], rows[1::2]):
    case = before["fixture"]
    mixed = case == "mixed"
    recorded = case == "recorded"
    count = 150_000 if mixed else 100_000
    statuses = {"same": 50100, "only-a": 49950, "only-b": 49950} if mixed else {"same": count}
    for r in (before, after):
        label = r["label"]
        require((r["base"], r["source"], r["producer"]) == (base, sources[label], driver), "source")
        require(r["architecture"] == "AMD64" and r["python"].startswith("3.15.2 ")
                and r["windows"].startswith("Windows-11") and r["seed"] == "17", "profile")
        for field in ("python", "dll", "executable", "third_party", "windows"):
            require(r[field] == rows[0][field], field)
        require(r["status"] == statuses and r["summary"] == dict(
            crumbs=[], differences=99900 if mixed else 0, filters=[], granularity_ns="100",
            large=mixed, recorded=recorded, search_query="", sort_column="filename",
            sort_direction="ascending", total=count, unread=False, view_revision=2), "result")
        require(r["mappings"] == [
            ["collapsed", "column", "direction", "filters", "focus", "order", "query",
             "revision", "snapshot", "visible"], {"node_ids": count + 1}], "indexes")
        counts = r["counts"]
        require(counts["ComparisonRow"] == counts["NodeTreeNode"] == count + 1, "row count")
        require(counts["ComparisonReview"] == counts["ComparisonSnapshot"] == 1
                and counts["CompactUnsignedIntegers"] == 6, "owners")
        require(counts.get("_RecordedFile", 0) == counts.get("FileStat", 0) ==
                (199800 if recorded else 0), "recording")
        distinct = count if label == "after" and not recorded else 200100 if mixed else 200000
        require(counts["ComparisonSide"] == distinct, "side count")
        require(set(r["sizes"]) == set(counts) and all(n > 0 for n in r["sizes"].values())
                and sum(r["sizes"].values()) == r["bytes"], "retained graph")
        require(r["peak_commit"] >= r["private"] > 0 and r["elapsed_s"] > 0, "diagnostics")
    for field in ("digest", "populated", "absent"):
        require(before[field] == after[field] and before[field], field)
    if not mixed:
        require(after["bytes"] < before["bytes"], case)
    report[case] = {"saved_bytes": before["bytes"] - after["bytes"], "output_digest": after["digest"]}
print(json.dumps({"checker": sha256(script.read_bytes()).hexdigest(), "samples": sha256(raw).hexdigest(),
                  "result": "pass", "comparisons": report}, indent=2))
