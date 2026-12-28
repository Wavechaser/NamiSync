from pathlib import Path
import json, os, subprocess, sys, time

here = Path(__file__).resolve().parent
for name in sys.argv[1:]:
    if name == "serial":
        command = ["-m", "pytest", "-q", "-rfEs", "--no-fold-skipped"]
    elif name == "smoke":
        command = [str(here / "smoke.py"), "--fast-root", r"D:\namisync-suite-temp"]
    else:
        command = ["-m", "tools.repo.ordinary", "--fast-root", r"D:\namisync-suite-temp"]
    env = dict(os.environ, PYTEST_PLUGINS="build.o67.outcomes", O6_RESULT=str(here/(name+".json")))
    with (here/(name+".log")).open("xb") as log:
        start = time.perf_counter_ns()
        result = subprocess.run([sys.executable, *command], env=env, stdout=log, stderr=subprocess.STDOUT)
        elapsed = time.perf_counter_ns()-start
    print(name, result.returncode, elapsed/1e9, flush=True)
    with (here/"durations.jsonl").open("a") as f:
        print(json.dumps([name, result.returncode, elapsed]), file=f)
    result.check_returncode()
