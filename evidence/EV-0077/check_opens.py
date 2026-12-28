from pathlib import Path
import json, re, statistics

def require(condition, why):
    if not condition:
        raise ValueError(why)

d = json.loads(Path(__file__).with_name("opens.json").read_text())
require(re.fullmatch("[0-9a-f]{32}", d["expected"]), "instance")
sources = dict(A="4e0c32b6c17528309946f28fefef65c152847aeb111bff1a2e9b077d81e55718",
               B="d46b6dce884ac08d4c77338aa49e6f49138ce8228bef304154091389fcb54db1")
for kind, order in (("rows","ABBAAB"), ("counts","AB")):
    require([row["variant"] for row in d[kind]] == list(order), kind)
    for row in d[kind]:
        require(row["schema_sha256"] == sources[row["variant"]], "schema")
for role, expected in (("ledger", d["expected"]), ("history", [])):
    medians = []
    for v in "AB":
        rows = [r[role] for r in d["rows"] if r["variant"] == v]
        [count] = [r[role] for r in d["counts"] if r["variant"] == v]
        for r in [*rows, count]:
            require(r["first"] == expected and r["matched"] == 20, role)
        require((count["cold_builds"], count["repeat_builds"]) == ((2, 40) if v == "A" else (1, 0)), "builds")
        for field, n in (("cold_ns", 1), ("block_ns", 20)):
            require(all(type(r[field]) is int and r[field] > 0 for r in rows), field)
            ms = [r[field]/n/1e6 for r in rows]
            print(role, v, field, "median, min, max ms/open", *(round(x, 4) for x in (statistics.median(ms), min(ms), max(ms))))
        medians.append(statistics.median(ms))
    require(medians[1] < medians[0], "repeated median")
print("PASS")
