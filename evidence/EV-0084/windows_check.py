"""Validate observed O44 Inventory windows without importing either product."""
from hashlib import sha256
from pathlib import Path
import json

here = Path(__file__).resolve().parent
raw = here / "windows.jsonl"
base = "54aa4f06301c3e34f499efbf70c73c9d6965eefe"
delta = {"namisync/interfaces/web/inventory_review.py":
         "4497af26e8b59fd4847d1b5a2b084ae081760217854845aca3b413d0433fc23c"}
cases = {"base": 0, "information-heavy": 120000}

def digest(path):
    return sha256(path.read_bytes()).hexdigest()

def require(ok, field):
    if not ok:
        raise ValueError(field)

rows = [json.loads(line) for line in raw.read_bytes().splitlines()]
schedule = [(i, "pre37" if k == "A" else "o44", case)
            for i, k in enumerate("ABBAAB", 1) for case in cases]
require([(r["index"], r["source"], r["case"]) for r in rows] == schedule, "schedule")
for r in rows:
    require(r["product"] == [base, {} if r["source"] == "pre37" else delta], "source")
    require(r["python"].startswith("3.15.2 ") and r["windows"] == "10.0.26300", "runtime")
    require(r["interpreter"] == "15602729911d32e3ec40ba144bca6b720a12176436c867fface126a4d5dccb20", "interpreter")
    require(r["fixture"] == "69e7d75f41c197efc8b4b93e4e31583d61f9cab645898456b35a31d5a85751ef", "fixture")
    require(r["producer"] == digest(here / "windows.py") and r["measure"] == digest(here / "measure.py"), "producer")
    require(r["reads"] == 200 and 0 < r["ms"] < float("inf"), "timing")
    require(r["peak"] >= r["private"] > 0 and r["retained"] > 0, "memory")
    require(len(bytes.fromhex(r["wire"])) == 32, "wire digest")
    warnings = cases[r["case"]]
    require(r["facts"] == dict(public_rows=120000+warnings, domain_rows=100000, synthetic_folders=20000,
            warning_rows=warnings, evidence_rows=20000, known_bytes=700000,
            warning_domain_exclusion=True, raw_evidence_retained=True), "population")

report = dict(raw=digest(raw), validator=digest(Path(__file__)), order="minimum median maximum")
for case in cases:
    runs = [r for r in rows if r["case"] == case]
    require(len({r["wire"] for r in runs}) == 1, "ordered summary and windows")
    require(len({r["retained"] for r in runs}) == 1, "retention")
    values = {k: [sorted(r[k] for r in runs if r["source"] == name) for name in ("pre37", "o44")]
              for k in ("ms", "retained", "private", "peak")}
    require(values["ms"][1][1] < values["ms"][0][1], "latency")
    report[case] = values | {"wire": runs[0]["wire"]}
print(json.dumps(report | {"verdict": "pass"}, indent=1))
