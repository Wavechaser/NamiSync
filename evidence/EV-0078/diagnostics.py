"""Supplement the shared observations only after all regular runs pass."""
import json
from pathlib import Path
import subprocess
import sys

here = Path(__file__).resolve().parent
assert __debug__
assert len((here/"observations.jsonl").read_text().splitlines()) == 16
with (here/"diagnostics.jsonl").open("x") as log:
    for mode in ("full", "resume"):
        command = [sys.executable, "-B", str(here/"stages.py"), ".", "B", mode]
        result = subprocess.check_output(command, text=True, timeout=240)
        print(result.strip(), file=log, flush=True)
        print(result.strip(), flush=True)
    for tag, root in (("A", here/"before"), ("B", Path.cwd())):
        command = [sys.executable, "-B", str(here/"open_command.py"), str(root), tag]
        result = subprocess.check_output(command, text=True, timeout=240)
        print(result.strip(), file=log, flush=True)
        print(result.strip(), flush=True)
