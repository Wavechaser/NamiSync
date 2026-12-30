from pathlib import Path
import json
import os
import sys
build = Path(__file__).resolve().parent
os.environ["LOCALAPPDATA"] = str(build)
root = build.parents[1]
sys.path.insert(0, str(root))
sys.path.insert(0, str(root / "tests" / "interfaces" / "web"))
from _headed_native import clean_child_environment, scenario_deadline, start_headed_process, wait_for_process

assert (build / "before/namisync").is_dir()
mode, rows, sequence, name = sys.argv[1:]
assert mode in ("elapsed", "peak")
assert set(sequence) <= set("AB")
out = build / (name + ".jsonl")
with out.open("x") as stream:
    for index, variant in enumerate(sequence):
        cwd = build / f"{name}-{index}-{variant}"
        cwd.mkdir()
        env = clean_child_environment()
        env["PYTHONPATH"] = str(root)
        env["LOCALAPPDATA"] = str(cwd)
        deadline = scenario_deadline(300)
        command = [sys.executable, "-B", str(build / "observe.py"), variant, mode, rows,
                   "--output", str(cwd / "receipt.json")]
        process = start_headed_process(command, cwd=cwd, environment=env, deadline=deadline)
        completed = wait_for_process(process, deadline=deadline)
        if completed.returncode:
            raise RuntimeError(completed.stderr)
        result = json.loads((cwd / "receipt.json").read_bytes())
        print(json.dumps(result), file=stream, flush=True)
        print(variant, mode, result["samples"], flush=True)
