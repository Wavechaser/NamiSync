"""Run from the repo root. Pass samples.json and the candidate commit or WORKTREE."""

import hashlib
import json
import statistics
import subprocess
import sys
from pathlib import Path

BASE = "760375a7453f0ea7db5168caf08a03bd5322f9a2"
PATHS = (
    "namisync/dispatcher/contracts.py", "namisync/dispatcher/dispatcher.py",
    "namisync/interfaces/service.py", "namisync/workflows/disk_scheduling.py",
)


def source(ref):
    result = {}
    for path in PATHS:
        if ref == "WORKTREE":
            data = Path(path).read_bytes().replace(b"\r\n", b"\n")
        else:
            data = subprocess.check_output(["git", "show", f"{ref}:{path}"])
        result[path] = hashlib.sha256(data).hexdigest()
    return result


def validate(report, candidate):
    refs = {"A": source(BASE), "B": source(candidate)}
    assert all(refs["A"][p] != refs["B"][p] for p in PATHS)
    assert report["base"] == BASE
    assert report["scripts"] == {
        name: hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
        for name in ("driver.py", "validate.py")
    }
    samples = report["samples"]
    assert [s["variant"] for s in samples] == list("ABBAAB")
    assert len({s["pid"] for s in samples}) == 6
    runtime = samples[0]["runtime"]
    assert runtime["python"] == "3.15.2" and runtime["arch"] == "AMD64"
    assert runtime["windows"].startswith("10.0.") and runtime["sqlite"] == "3.53.4"
    print("Runtime", runtime, "F:", samples[0]["facts"])
    for sample in samples:
        variant = sample["variant"]
        assert sample["runtime"] == runtime and sample["source"] == refs[variant]
        assert sample["mount"] == "F:\\" and sample["fs"] == "NTFS"
        assert sample["facts"] == samples[0]["facts"] and len(sample["facts"]) == 1
        fact = sample["facts"][0]
        assert fact["bus_type"] == 17 and fact["incurs_seek_penalty"] is False
        assert [row["tasks"] for row in sample["drains"]] == [8, 32, 64, 128]
        for row in sample["drains"]:
            n = row["tasks"]
            assert row["fifo"] is True and row["before_release"] == [0], row
            assert row["states_completed"] == row["exact_results"] == n, row
            assert type(row["ns"]) is int and row["ns"] > 0
            c = row["counts"]
            assert all(type(value) is int and value >= 0 for value in c.values())
            assert c["logical_drive_roots"] == c["changed"] == c["nonempty"] == 0, c
            assert c["requests"] == c["readings"] == c["callbacks"] >= c["passes"] >= n, c
            expected = c["callbacks" if variant == "A" else "passes"]
            assert c["disk_facts"] == c["volume_name"] == c["observe_native_volume"] == expected, c
    print("24 drains matched FIFO and every exact completed result.")
    for i, size in enumerate((8, 32, 64, 128)):
        for field in ("ns", "disk_facts", "callbacks", "passes"):
            medians = []
            for label in "AB":
                rows = [s["drains"][i] for s in samples if s["variant"] == label]
                values = [r["ns"] / 1e6 if field == "ns" else r["counts"][field] for r in rows]
                medians.append(statistics.median(values))
                print(size, "ms" if field == "ns" else field, label, "median", medians[-1],
                      "range", min(values), max(values))
            if size == 128 and field in ("ns", "disk_facts"):
                assert medians[1] < medians[0], (field, medians)
    print("PASS: lower median time and fewer median disk reads at 128 tasks.")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("validation requires assertions")
    validate(json.loads(Path(sys.argv[1]).read_text(encoding="utf8")), sys.argv[2])
