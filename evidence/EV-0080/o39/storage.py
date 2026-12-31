"""O39 comparison at 360eeaec with only the scanner replaced in B.

Copy storage.py and check.py to a fresh build/subdirectory in the candidate
checkout. Run the project interpreter -B on storage.py and then check.py.
To validate retained samples directly, pass the product commit to check.py.

Fixed graph: each fresh child constructs the same classes in the same order
from fixed-width ASCII names, timestamps, IDs and file totals. A single fresh
pair at hash seed 7 suffices for the identity-deduplicated retained byte
count. It excludes allocator overhead and uses no native observations.
Only lower retained bytes on repeated names and matching results decide
this comparison. Time and process memory through the first review summary
are diagnostics. Observe the distinct-name peak in six fresh children.

Count the full snapshot and current review, including the root authority,
volume and identity, every folder field, direct/subtree bytes and counts,
root usage/capacity, zero correction, focused child tuple, folder rows,
chart block maps and review state. All directories are ordinary and listed.
No skips, unread coverage, ownership, clouds, errors, drift, live files at
root, omitted rows, ancestor context or trash. No file IDs or name indexes
are retained separately. Native replacement, hard links, synthetic cloud
and partial reads use a separate small fixture after memory collection.
"""
import gc
import hashlib
import json
import os
import platform
import sqlite3
import subprocess
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter_ns
from types import SimpleNamespace
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BASE = "360eeaec8131f437c65061f5cc53b804d3479298"
SCANNER = "namisync/modules/scanner.py"
TOOLS = ROOT / "evidence/EV-0080/o38"
LIVE = HERE / "live"
sys.path.insert(0, str(TOOLS))
from measure import memory, retained, digest


def source(path):
    return path.read_bytes().replace(b"\r\n", b"\n")


def collect():
    os.environ["LOCALAPPDATA"] = str(HERE)
    sys.path.insert(0, str(ROOT / "tests/interfaces/web"))
    from _headed_native import clean_child_environment, scenario_deadline, start_headed_process, wait_for_process

    archive = HERE / "product.zip"
    subprocess.run(["git", "archive", "-o", str(archive), BASE, "namisync"], cwd=ROOT, check=True)
    with zipfile.ZipFile(archive) as product:
        for variant in "AB":
            (HERE / variant).mkdir()
            product.extractall(HERE / variant)
    (HERE / "B" / SCANNER).write_bytes(source(ROOT / SCANNER))
    LIVE.mkdir()
    for folder in ("a/Shared", "b/Shared", "c/shared", ".synctrash", "partial/queued", "cloud"):
        (LIVE / folder).mkdir(parents=True)
    (LIVE / "a/Shared/first").write_bytes(bytes(8192))
    (LIVE / "b/Shared/second").hardlink_to(LIVE / "a/Shared/first")
    (LIVE / "cloud/hidden").write_bytes(b"hidden")
    (LIVE / "partial/queued/read").write_bytes(b"queued")
    with (HERE / "samples.jsonl").open("x", encoding="utf-8", newline="\n") as output:
        for case, sequence in (("repeated", "AB"), ("distinct", "ABBAAB")):
            for index, variant in enumerate(sequence):
                cwd = HERE / f"{case}-{index}-{variant}"
                cwd.mkdir()
                env = clean_child_environment()
                env.update(LOCALAPPDATA=str(cwd), PYTHONHASHSEED="7")
                deadline = scenario_deadline(180)
                command = [sys.executable, "-B", str(HERE / "storage.py"), case, variant]
                process = start_headed_process(command, cwd=cwd, environment=env, deadline=deadline)
                result = wait_for_process(process, deadline=deadline)
                if result.returncode:
                    raise RuntimeError(result.stderr[-2500:])
                sample = json.loads((cwd / "sample.json").read_bytes())
                print(json.dumps(sample), file=output, flush=True)
                print(case, variant, sample.get("retained"), sample["peak_commit"], sample["elapsed_ns"], flush=True)


def census(snapshot):
    # Compare every field, expanding the new compact identity with the root serial.
    stream = hashlib.sha256()
    serial = snapshot.root.identity.volume_serial
    stream.update(repr((snapshot.root, snapshot.used, snapshot.capacity,
                        snapshot.repeated_bytes, snapshot.link_error)).encode())
    for d in snapshot.folders:
        if hasattr(d, "file_index"):
            pair = None if d.file_index is None else (serial, d.file_index)
        else:
            pair = None if d.identity is None else (d.identity.volume_serial, d.identity.file_index)
        stream.update(repr((d.parent, d.name, d.modified, d.owned, d.cloud, pair, d.direct_files,
                            d.direct_bytes, d.direct_allocated, d.listed, d.incomplete, d.skipped,
                            d.size, d.allocated, d.files, d.folders, d.unread)).encode())
    return stream.hexdigest()


def native(scanner, storage):
    original = scanner._storage_page
    entries = scanner._StorageReader.entries
    opened = scanner._StorageReader._open
    redirected = []

    def page(*args):
        for name, flags, *rest in original(*args):
            if name == "cloud":
                flags |= scanner.FILE_ATTRIBUTE_OFFLINE
            yield name, flags, *rest

    def failed(self, path, identity):
        yield from entries(self, path, identity)
        if path == str(LIVE / "partial"):
            raise PermissionError(path)

    def replacement(self, path):
        if path == str(LIVE / "a/Shared"):
            redirected.append(path)
            path = str(LIVE / "b/Shared")
        return opened(self, path)

    with (patch.object(scanner, "_storage_page", page),
          patch.object(scanner._StorageReader, "entries", failed),
          patch.object(scanner.StorageRoot, "volume", True)):
        snap = storage._snapshot(scanner.storage_root(str(LIVE)), lambda: None)
        listings = [snap.listing(i) for i in range(len(snap.folders))]
        target = next(i for i in range(len(snap.folders)) if snap.path(i) == str(LIVE / "a/Shared"))
        with patch.object(scanner._StorageReader, "_open", replacement):
            changed = snap.listing(target)
    return dict(census=census(snap), listings=digest(repr((listings, changed)).encode()),
                count=len(snap.folders), skipped=[d.name for d in snap.folders if d.skipped and d.cloud],
                failed=[d.name for d, row in zip(snap.folders, listings) if row.error],
                repeated=snap.repeated_bytes, files=snap.folders[0].files,
                redirects=len(redirected), replacement=changed.error)


def run(case, variant):
    tree = HERE / variant
    sys.path.insert(0, str(tree))
    from namisync.modules import scanner
    from namisync.workflows import storage
    from namisync.interfaces.web.storage_review import StorageReview

    for name, module in tuple(sys.modules.items()):
        if name.startswith("namisync.") and not Path(module.__file__).resolve().is_relative_to(tree):
            raise ValueError(name)
    report = dict(case=case, variant=variant, base=BASE, pid=os.getpid(), at=datetime.now(timezone.utc).isoformat(),
                  scanner=digest(source(tree / SCANNER)),
                  scripts={p.name: digest(p.read_bytes()) for p in (HERE / "storage.py", HERE / "check.py",
                                                                    TOOLS / "measure.py")},
                  launcher={p: digest(source(ROOT / "tests/interfaces/web" / p))
                            for p in ["_headed_host_child.py", "_headed_native.py", "_headed_evidence.py"]},
                  runtime=dict(python=sys.version, sqlite=sqlite3.sqlite_version, windows=platform.platform(),
                               build=sys.getwindowsversion().build, machine=platform.machine(),
                               processors=os.cpu_count(), cpu=platform.processor(), drive=HERE.drive,
                               seed=os.environ["PYTHONHASHSEED"], gc=gc.isenabled(),
                               exe=digest(Path(sys._base_executable).read_bytes())))
    volume = scanner.VolumeId("A1B2C3D4", "NTFS")
    root = scanner.StorageRoot(scanner.RootAuthority(HERE.anchor, HERE.anchor, volume),
                               scanner.FileIdentity(volume.serial, 1 << 127))
    calls = 0

    def entries(self, path, expected):
        nonlocal calls
        p = calls % 805001
        calls += 1
        index = expected.file_index if isinstance(expected, scanner.FileIdentity) else expected
        if index != (1 << 127) + p:
            raise RuntimeError((index, p))
        if p > 1000:
            yield "leaf", False, 4096, 4096, 100, False, False, None
            return
        if not p:
            start, width = 1, 1000
        elif p <= 10:
            start, width = 1001 + 1200*(p-1), 1200
        else:
            start, width = 13001 + 800*(p-11), 800
        for j in range(width):
            position = start + j
            name = f"dir-{j if case == 'repeated' else position:06}"
            yield name, True, None, None, 1700000000000000000 + 100*position, False, False, (1 << 127) + position

    def disk(path):
        return SimpleNamespace(total=10**10, free=10**9)

    with patch.object(storage, "drive_info", disk):
        with (patch.object(scanner, "_check_storage_root", lambda *a: SimpleNamespace(filesystem_flags=0)),
              patch.object(scanner._StorageReader, "entries", entries)):
            gc.collect()
            start = perf_counter_ns()
            snap = storage._snapshot(root, lambda: None)
            review = StorageReview(snap)
            summary = review.summary()
            report["elapsed_ns"] = perf_counter_ns() - start
            report.update(memory())
        if case == "repeated":
            report["retained"] = retained(snap, review)
            report["native"] = native(scanner, storage)
    report["outputs"] = dict(census=census(snap), review=digest(repr((summary, review.listing, review.rows)).encode()),
                             folders=len(snap.folders), files=snap.folders[0].files, calls=calls,
                             unread=snap.unread, error=review.listing.error, drift=review.listing.changed,
                             bytes=snap.folders[0].allocated, names=len({d.name for d in snap.folders}))
    Path("sample.json").write_text(json.dumps(report))


if __name__ == "__main__":
    collect() if len(sys.argv) == 1 else run(*sys.argv[1:])
