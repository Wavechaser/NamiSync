"""From repo root run with the project interpreter and a fresh build directory.

python driver.py build/o3-probe/run
Creates A and B package copies plus samples.json. Retain the samples with
this driver and validate.py. Delete the copies after comparison.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import platform
import sqlite3
import subprocess
import sys
import tarfile
from dataclasses import asdict, replace
from pathlib import Path
from threading import Event
from time import perf_counter_ns
from unittest.mock import Mock

BASE = "760375a7453f0ea7db5168caf08a03bd5322f9a2"
DELTA = (
    "namisync/dispatcher/contracts.py",
    "namisync/dispatcher/dispatcher.py",
    "namisync/interfaces/service.py",
    "namisync/workflows/disk_scheduling.py",
)
MOUNT = "F:\\"
HERE = Path(__file__).resolve()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def collect(out):
    out.mkdir()
    package = subprocess.check_output(["git", "-c", "core.autocrlf=false", "archive", BASE, "namisync"])
    for variant in "AB":
        with tarfile.open(fileobj=io.BytesIO(package)) as archive:
            archive.extractall(out / variant, filter="data")
    for path in DELTA:
        (out / "B" / path).write_bytes(Path(path).read_bytes().replace(b"\r\n", b"\n"))
    result = {
        "base": BASE,
        "scripts": {p.name: digest(p.read_bytes()) for p in (HERE, HERE.with_name("validate.py"))},
        "samples": [],
    }
    for variant in "ABBAAB":
        child = subprocess.check_output(
            [sys.executable, "-IB", HERE, "--child", out / variant], timeout=90
        )
        result["samples"].append(json.loads(child))
        (out / "samples.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf8")


class NoLease:
    def acquire(self, resources, canceled, on_external_wait=None):
        return self

    def release(self):
        pass


def sample(root):
    sys.path.insert(0, str(root))
    from namisync.core.session import OperationResult, ResourceId, SessionState
    from namisync.dispatcher import Dispatcher, PreparedSession
    from namisync.interfaces import service
    from namisync.workflows import disk_scheduling as disk
    from namisync.workflows.inventory import InventoryWorkflowRequest, LocationBinding

    for name, module in tuple(sys.modules.items()):
        if name == "namisync" or name.startswith("namisync."):
            assert Path(module.__file__).resolve().is_relative_to(root), name
    variant = root.name
    volume = disk.observe_native_volume(MOUNT).volume_id
    facts = disk.disk_facts(disk.volume_name(MOUNT))
    binding = LocationBinding(volume, "", MOUNT, (MOUNT,), False)
    registry = service._workflow_registry(Mock())
    production = registry["inventory"]
    resource = frozenset({ResourceId("volume", volume.serial)})

    def counted(function, label):
        def call(*args):
            counts[label] += 1
            value = function(*args)
            if label == "disk_facts" and value != facts:
                counts["changed"] += 1
            if label == "callbacks" and value != frozenset():
                counts["nonempty"] += 1
            return value
        return call

    for label in ("volume_name", "observe_native_volume", "logical_drive_roots", "disk_facts"):
        setattr(disk, label, counted(getattr(disk, label), label))
    if variant == "A":
        registration = replace(
            production, read_scheduling_keys=counted(production.read_scheduling_keys, "callbacks")
        )
    else:
        registration = replace(
            production,
            open_scheduling_reader=lambda: counted(production.open_scheduling_reader(), "callbacks"),
        )
    original = Dispatcher._read_scheduling_keys

    def observe_pass(requests):
        counts["passes"] += 1
        counts["requests"] += len(requests)
        readings = original(requests)
        counts["readings"] += len(readings)
        return readings

    Dispatcher._read_scheduling_keys = staticmethod(observe_pass)

    class Invocation:
        def __init__(self, request):
            self.index = int(request.request_id)

        def run(self, context):
            order.append(self.index)
            entered.set()
            if not release.wait(30):
                raise TimeoutError()
            return OperationResult(SessionState.COMPLETED)

    registration = replace(
        registration, prepare=lambda req: PreparedSession(req, resource), open=Invocation
    )
    drains = []
    for size in (8, 32, 64, 128):
        counts = dict.fromkeys(
            ("volume_name", "observe_native_volume", "disk_facts", "logical_drive_roots",
             "changed", "nonempty", "callbacks", "passes", "requests", "readings"), 0
        )
        entered, release = Event(), Event()
        order = []
        dispatcher = Dispatcher({"inventory": registration}, lock_provider=NoLease())
        try:
            ids = [
                dispatcher.submit("inventory", InventoryWorkflowRequest(str(i), binding))
                for i in range(size)
            ]
            if not entered.wait(30):
                raise TimeoutError()
            before = order.copy()
            start = perf_counter_ns()
            release.set()
            dispatcher.wait_settlement(ids[-1])
            elapsed = perf_counter_ns() - start
            observed = counts.copy()
            records = [dispatcher.get(session_id) for session_id in ids]
        finally:
            release.set()
            if not dispatcher.shutdown(30).complete:
                raise TimeoutError()
        drains.append({
            "tasks": size, "ns": elapsed, "before_release": before, "counts": observed,
            "fifo": order == list(range(size)),
            "states_completed": sum(r.state is SessionState.COMPLETED for r in records),
            "exact_results": sum(r.result == OperationResult(SessionState.COMPLETED) for r in records),
        })
    return {
        "variant": variant, "pid": os.getpid(),
        "source": {p: digest((root / p).read_bytes()) for p in DELTA},
        "runtime": {
            "python": platform.python_version(), "arch": platform.machine(),
            "windows": platform.version(), "sqlite": sqlite3.sqlite_version,
        },
        "mount": MOUNT, "fs": volume.fs_type, "facts": [asdict(f) for f in facts],
        "drains": drains,
    }


if __name__ == "__main__":
    if sys.argv[1] == "--child":
        print(json.dumps(sample(Path(sys.argv[2]).resolve())))
    else:
        collect(Path(sys.argv[1]).resolve())
