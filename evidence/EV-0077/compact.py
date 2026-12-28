"""Condense terminal reports while preserving measurements and parity witnesses."""
import hashlib
import json
import re
from pathlib import Path

here = Path(__file__).resolve().parent
names = ["serial", "run1", "run2", "run3"]
durations = [json.loads(line) for line in (here/"durations.jsonl").read_text().splitlines()]
samples = [item for item in durations if item[0] in names]
if [item[0] for item in samples] != names:
    raise ValueError("run order")


def digest(items):
    return hashlib.sha256(json.dumps(sorted(items), separators=(",", ":")).encode()).hexdigest()


def reports(name):
    raw = json.loads((here/(name+".json")).read_bytes())
    result = {}
    for node, category, reason in raw:
        if node in result or category not in ("passed", "skipped"):
            raise ValueError((node, category))
        if "[WinError 1314]" in reason:
            # Only the pytest temp and optional worker prefixes vary.
            reason = re.sub(
                r"[CD]:\\\\[^']*?\\\\pytest-of-Spectrum\\\\pytest-\d+\\\\(?:popen-gw\d+\\\\)?",
                "<fixture>/", reason,
            )
        result[node] = (category, reason)
    return result


data = []
for name, code, elapsed in samples:
    results = reports(name)
    if name == "serial":
        serial = results
        retries = {}
    else:
        expected = {k for k,v in results.items() if v == (
            "skipped", "Skipped: short: the volume made no 8.3 name for the folder")}
        retries = reports(name+".retry")
        if not expected or retries.keys() != expected or set(retries.values()) != {("passed", "")}:
            raise ValueError("short name retry")
        results.update(retries)
    if results != serial:
        raise ValueError(sorted(results.items() ^ serial.items())[:10])
    skips = {node: reason for node, (status, reason) in results.items() if status == "skipped"}
    data.append(dict(name=name, exit=code, elapsed_ns=elapsed, total=len(results), skipped=len(skips),
                     recovered=len(retries), retry_sha256=digest(retries), ids_sha256=digest(results),
                     outcomes_sha256=digest(results.items())))
print(json.dumps(dict(samples=data, skips=skips), indent=2, sort_keys=True))
