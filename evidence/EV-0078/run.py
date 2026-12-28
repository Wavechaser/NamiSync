"""Run from the repository root, copying EV-0072 scripts alongside this file."""
import json
from pathlib import Path
import platform
import sqlite3
import subprocess
import sys

here = Path(__file__).resolve().parent
fixed = here / "open-fixed"
sources = {"A": here / "before", "B": Path.cwd()}

def child(script, tag, *args):
    cmd = [sys.executable, "-B", str(here/script), str(sources[tag]), tag, *args]
    with subprocess.Popen(cmd, text=True, stdout=subprocess.PIPE) as process:
        out, _ = process.communicate(timeout=600)
        if process.returncode:
            raise SystemExit(process.returncode)
        result = json.loads(out)
        return dict(result, pid=process.pid)

assert __debug__
with (here/"observations.jsonl").open("x") as log:
    def save(result):
        print(json.dumps(result), file=log, flush=True)
        print(result.get("tag"), result.get("mode"), result.get("elapsed_ns"), flush=True)
    save(dict(mode="environment", os=platform.platform(), sqlite=sqlite3.sqlite_version))
    for tag in "ABBAAB":
        for mode in ("full", "resume"):
            save(child("open_measure.py", tag, "child", mode))
    for tag in "AB":
        save(child("open_measure.py", tag, "child", "controls"))
    save(dict(mode="exact", tag="B", **child("open_parity.py", "B")))
