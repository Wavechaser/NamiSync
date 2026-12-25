"""Collect or independently validate the Segment C desktop exit workload."""

from __future__ import annotations

import argparse
from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import statistics
import subprocess
import sys
from time import monotonic_ns
import zlib

import xxhash


ROOT = Path(__file__).resolve().parents[2]
CHECKER = "tools/performance/pause_gate.py"
INPUTS = (
    "namisync", "pyproject.toml", "tools/performance/pause_probe.py", CHECKER,
    "tools/performance/bridge_event/__init__.py", "tests/interfaces/web/_headed_native.py",
    "tests/interfaces/web/_headed_evidence.py", "tests/interfaces/web/_command_catalog.py",
    "docs/INTERFACES.md", "docs/PERFORMANCE.md", "docs/DEFENSE.md",
)
ROWS, DONE = 75_001, 75_000
LIMIT_NS = 2_000_000_000
HOLDOUT = (101, 102, 103, 104, 105)
CALIBRATION = (1,)


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True, timeout=30).strip()


def _source(revision):
    _require(re.fullmatch("[0-9a-f]{40}", revision), "use the full frozen commit")
    objects = _git("rev-parse", *(f"{revision}:{path}" for path in INPUTS)).splitlines()
    source = dict(zip(INPUTS, objects, strict=True))
    _require(source[CHECKER] == _git("hash-object", CHECKER), "validator differs from frozen commit")
    return {"commit": revision, "objects": source}


def _runtime():
    import _sqlite3

    _require(Path(sys.prefix) == ROOT / ".venv" and sys.version_info[:3] == (3, 15, 2)
             and sys.maxsize == 2**63 - 1 and sqlite3.sqlite_version == "3.53.4",
             "use the reference project interpreter")
    binaries = (Path(sys.base_prefix) / "python315.dll", Path(sys.base_prefix) / "DLLs" / "zlib1.dll",
                Path(_sqlite3.__file__),
                Path(_sqlite3.__file__).with_name("sqlite3.dll"), Path(xxhash._xxhash.__file__))
    return {
        "python": sys.version, "sqlite": sqlite3.sqlite_version, "zlib": zlib.ZLIB_RUNTIME_VERSION,
        "xxhash": xxhash.VERSION, "xxhash_native": xxhash.XXHASH_VERSION,
        "sha256": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in binaries},
    }


def _profile():
    from .bridge_event import _machine

    profile = _machine((ROOT / "build").resolve())
    _require(profile["reference_profile_match"], "not on the reference machine and AC power")
    return {
        "os": profile["platform"], "edition": profile["operating_system"]["Caption"],
        "cpu": profile["processor"]["Name"], "cores": profile["processor"]["NumberOfCores"],
        "logical": profile["logical_cpu_count"], "memory_bytes": profile["physical_memory_bytes"],
        "drive": profile["repository_drive"], "disk": profile["repository_storage"]["Model"],
        "bus": profile["repository_storage"]["BusType"], "ac": profile["on_ac_power"],
    }


def _unique(pairs):
    result = dict(pairs)
    _require(len(result) == len(pairs), "duplicate JSON field")
    return result


def _same(actual, expected, label):
    # Plain Python equality would accept true and 1.0 in place of an integer.
    _require(json.dumps(actual, sort_keys=True, allow_nan=False) == json.dumps(expected, sort_keys=True), label)


def _clean(revision):
    _require(_git("rev-parse", "HEAD") == revision and not _git("status", "--porcelain"),
             "collection requires an unchanged clean checkout")


def collect(path, seeds):
    revision = _git("rev-parse", "HEAD")
    _clean(revision)
    raw = dict(schema="desktop-exit-v2", source=_source(revision), runtime=_runtime(),
               machine=_profile(), captured=datetime.now(UTC).isoformat(), launches=[])
    with path.open("x", encoding="utf-8") as output:
        for seed in seeds:
            print(f"Running seed {seed}", file=sys.stderr, flush=True)
            command = [sys.executable, "-E", "-m", "tools.performance.pause_probe", str(ROWS), str(DONE), str(seed)]
            started = monotonic_ns()
            with subprocess.Popen(command, cwd=ROOT, stdout=subprocess.PIPE, text=True) as child:
                try:
                    stdout, _ = child.communicate(timeout=1200)
                except BaseException:
                    child.kill()
                    raise
                ended = monotonic_ns()
                _require(child.returncode == 0, f"producer failed for seed {seed}")
            raw["launches"].append(dict(start_ns=started, end_ns=ended, pid=child.pid,
                                        sample=json.loads(stdout, object_pairs_hook=_unique)))
            _clean(revision)
        json.dump(raw, output, indent=2, allow_nan=False)
        output.write("\n")


def _validate_samples(launches, seeds):
    _require(type(launches) is list and len(launches) == len(seeds), "wrong sample count")
    previous = 0
    times = []
    seen = set()
    for seed, launch in zip(seeds, launches, strict=True):
        sample = launch["sample"]
        _require(launch.keys() == {"pid", "start_ns", "end_ns", "sample"} and launch["pid"] not in seen
                 and all(type(launch[k]) is int and launch[k] > 0 for k in ("pid", "start_ns", "end_ns")),
                 "invalid launch")
        seen.add(launch["pid"])
        # On this Windows profile the venv launcher spawns the interpreter.
        _require(type(sample["pid"]) is int and sample["pid"] > 0 and sample["pid"] not in seen,
                 "invalid interpreter process")
        seen.add(sample["pid"])
        measured = {k: sample[k] for k in ("start_ns", "stop_ns", "admission_ns", "close_ns", "reopen_ns", "db_bytes")}
        _require(all(type(v) is int and v > 0 for v in measured.values()), "invalid measurement")
        _require(previous < launch["start_ns"] <= sample["start_ns"] < sample["stop_ns"] <= launch["end_ns"],
                 "wrong child timer interval")
        previous = launch["end_ns"]
        elapsed = sample["stop_ns"] - sample["start_ns"]
        state = sample["before"]
        for key, pattern in (("task_id", "task-[0-9a-f]{32}"), ("session_id", "[0-9a-f]{32}"),
                             ("run_id", "[0-9a-f]{32}"), ("plan_fingerprint", "[0-9a-f]{64}")):
            _require(re.fullmatch(pattern, state[key]) and state[key] not in seen, f"invalid or repeated {key}")
            seen.add(state[key])
        _same(state, dict(task_id=state["task_id"], session_id=state["session_id"], run_id=state["run_id"],
                          plan_fingerprint=state["plan_fingerprint"], operations=ROWS, settled=DONE,
                          evidence=DONE, items=DONE), "unexpected checkpoint population")
        _same(sample, dict(**measured, elapsed_ns=elapsed, rows=ROWS, done=DONE, seed=seed,
                           pid=sample["pid"], parent_pid=launch["pid"], python=sys.version, sqlite=sqlite3.sqlite_version,
                           active=1, paused=1, unsaved=0, held=True, opening=False, resuming=False,
                           audit_gap=False, history_items=DONE, history_duplicates=0, history_rejected=0,
                           before=state, after=state), f"mismatched exit or recovery for seed {seed}")
        times.append(elapsed)
    return times


def validate(path, revision, seeds):
    raw = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique)
    profile = raw["machine"]
    _require(type(profile["memory_bytes"]) is int and 63 * 1024**3 <= profile["memory_bytes"] <= 65 * 1024**3
             and re.fullmatch(r"Windows-11-10\.0\.\d+-SP\d+", profile["os"]), "wrong Windows profile")
    _require(datetime.fromisoformat(raw["captured"]).tzinfo == UTC, "missing UTC collection time")
    _same(raw, dict(schema="desktop-exit-v2", source=_source(revision), runtime=_runtime(),
                    machine=dict(os=profile["os"], edition="Microsoft Windows 11 Pro",
                                 cpu="13th Gen Intel(R) Core(TM) i7-13700K", cores=16, logical=24,
                                 memory_bytes=profile["memory_bytes"], drive=ROOT.drive.rstrip(":"),
                                 disk="WD_BLACK SN850X 4000GB", bus="NVMe", ac=True),
                    captured=raw["captured"], launches=raw["launches"]), "wrong source, runtime, profile or schema")
    times = _validate_samples(raw["launches"], seeds)
    result = dict(commit=revision, count=len(times), min_ns=min(times), median_ns=statistics.median(times),
                  max_ns=max(times), raw_sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    if seeds == HOLDOUT:
        result.update(limit_ns=LIMIT_NS, passed=max(times) < LIMIT_NS)
    else:
        result.update(calibration=True)
    print(json.dumps(result))
    return 0 if result.get("passed", True) else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("collect", "validate"))
    parser.add_argument("path", type=Path)
    parser.add_argument("--calibration", action="store_true")
    parser.add_argument("--revision", help="full frozen commit, required for validation")
    args = parser.parse_args()
    seeds = CALIBRATION if args.calibration else HOLDOUT
    if args.action == "collect" and not args.revision:
        collect(args.path, seeds)
    elif args.action == "validate" and args.revision:
        return validate(args.path, args.revision, seeds)
    else:
        parser.error("supply --revision only and always when validating")


if __name__ == "__main__":
    raise SystemExit(main())
