"""Exercise validation boundaries with copies, never changing measured samples."""
from pathlib import Path
import json, shutil, subprocess, sys

here = Path(__file__).resolve().parent
where = here / ("controls-" + sys.argv[1])
where.mkdir()
if sys.argv[1] == "saved":
    source, raw = "reopen_check.py", "pause43/samples.jsonl"
    (where / "pause43").mkdir()
    files = ["reopen.py", "pause43/fixture.json"]
    cmd = [sys.executable, "-O", where / source, "pause43"]
    faults = [("pause", "identity"), ("plan","plan"), ("retained","retained"), ("seconds","latency")]
else:
    source, raw = "windows_check.py", "windows.jsonl"
    files = ["windows.py"]
    cmd = [sys.executable, "-O", where / source]
    faults = [("wire","ordered summary and windows"), ("retained","retention"), ("ms","latency")]
for name in files + [source, "measure.py"]:
    shutil.copyfile(here / name, where / name)
for field, expected in faults + [("pid", None)]:
    rows = list(map(json.loads,(here / raw).read_bytes().splitlines()))
    if field in ("wire","pause"):
        rows[2][field] = "0" * 64
    elif field in ("ms","seconds"):
        for i in (2,4,10):
            rows[i][field] = 100
    else:
        rows[2][field] += 1
    (where / raw).write_text("".join(json.dumps(r) + "\n" for r in rows))
    result = subprocess.run(cmd, capture_output=True, text=True)
    if expected is None:
        if result.returncode or json.loads(result.stdout)["verdict"] != "pass":
            raise RuntimeError(result.stderr[-500:])
    elif not result.returncode or not result.stderr.rstrip().endswith("ValueError: " + expected):
        raise RuntimeError((expected,result.stderr[-500:]))
    print(field, expected or "pass")
