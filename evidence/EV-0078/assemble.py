"""Reduce successful EV-0072 checks to one state and retain every timing."""
from pathlib import Path
import json

here = Path(__file__).resolve().parent
def records(name):
    return list(map(json.loads, (here/name).read_text().splitlines()))

base = json.loads((here/"open-fixed/control.json").read_bytes())
environment, *opens, exact = records("observations.jsonl")
assert __debug__ and base["exact_full_and_resume"] and base["before"] == base["after"]
assert base["history_items"] == 90000 and base["history_duplicates"] == base["history_rejected"] == 0
assert base["held"] and not any(base[k] for k in ("opening", "resuming", "audit_gap", "unsaved"))
for row in opens:
    assert row.pop("python") == base["python"]
    assert row.pop("state") == base["before"]
    row["peak"] = row.pop("after")["peak"]
    del row["before"]
data = dict(environment=dict(environment, python=base["python"]), shared=base["before"],
            equality=json.loads((here/"equality.json").read_bytes()),
            bytes=base["db_bytes"], exact_A=base["exact_full_and_resume"], exact_B=exact,
            matched=len(opens), opens=opens, diagnostics=records("diagnostics.jsonl"),
            grouping=records("groups.jsonl"))
print(json.dumps(data, indent=2))
