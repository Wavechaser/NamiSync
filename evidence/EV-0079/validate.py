from pathlib import Path
import json
import statistics
import sys
import hashlib
import subprocess

root = Path(__file__).resolve().parent
data = []
for mode, name in zip(("elapsed", "peak"), sys.argv[1:], strict=True):
    batch = [json.loads(line) for line in (root / (name + ".jsonl")).read_text().splitlines()]
    assert "".join(r["variant"] for r in batch) == "ABBAAB"
    assert all(r["mode"] == mode and r["rows"] == 100000 for r in batch)
    data.extend(batch)
assert len({r["pid"] for r in data}) == len(data) == 12
for key in ("plan", "selection", "runtime"):
    assert len({r[key] for r in data}) == 1
    print(key, data[0][key])
medians = {}
for variant in ("A", "B"):
    pop = [r for r in data if r["variant"] == variant]
    print(variant, pop[0]["sources"])
    revision = "85656e2a" if variant == "A" else "ce937c42"
    assert set(pop[0]["sources"]) == {"core.execution", "db.recorder", "db.writer", "workflows.sync", "workflows.runtime"}
    for module, digest in pop[0]["sources"].items():
        file = "namisync/" + module.replace(".", "/") + ".py"
        raw = subprocess.check_output(["git", "show", revision + ":" + file])
        assert hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest() == digest
    for r in pop:
        assert r["sources"] == pop[0]["sources"]
        assert set(r["samples"]) == {"start", "resume"}
        assert r["samples"]["start"]["receipt"] == r["samples"]["resume"]["receipt"]
        assert r["samples"]["start"]["row"] == r["samples"]["resume"]["row"]
        for item in r["samples"].values():
            assert item["value"] > 0
            receipt = bytes.fromhex(item["receipt"])
            if variant == "A":
                assert len(receipt) == 32
                assert item["calls"] == {"plan_fingerprint": 1, "plan_projection": 1}
            else:
                assert len(receipt) == 33 and receipt[0] == 1
                assert item["calls"] == {"plan_fingerprint": 1}
    for mode in ("elapsed", "peak"):
        for phase in ("start", "resume"):
            values = [r["samples"][phase]["value"] for r in pop if r["mode"] == mode]
            assert len(values) == 3
            print(variant, mode, phase, values, statistics.median(values))
            medians[variant, mode, phase] = statistics.median(values)
for mode in ("elapsed", "peak"):
    for phase in ("start", "resume"):
        assert medians["B", mode, phase] < medians["A", mode, phase], (mode, phase)
print("PASS")
