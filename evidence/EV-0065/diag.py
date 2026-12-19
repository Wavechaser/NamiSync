"""Scratch diagnostic (M2-B21 O4): forget of a 150,000-row location with 150,000 pairs.

Builds one ledger that reached v6 through the product's v5 -> v6 step (the
saved v5 pair copied, then ``migrate_database``), adds a mapping between two
new locations with N realistic inventory rows each and N correspondence
pairs, then for each run copies that pristine ledger to a fresh folder and
deletes one location through ``connect_ledger_writer`` (foreign keys on, WAL)
in one transaction. Times the DELETE and COMMIT, records the WAL size, and in
a separate pass counts VM steps with a progress handler (grain 1,000).
"""

import json
import os
import platform
import shutil
import sqlite3
import statistics
import subprocess
import sys
import time
from contextlib import closing
from pathlib import Path

sys.path.insert(0, r"F:\GitHubRepositories\NamiSync\tests")
from _v5_fixture import copy_v5_pair  # noqa: E402
from namisync.db.claims import acquire_database_claim  # noqa: E402
from namisync.db.connections import connect_ledger_writer  # noqa: E402
from namisync.db.migration import migrate_database  # noqa: E402

WORK = Path(r"F:\GitHubRepositories\NamiSync\build\b21-o4\diag")
N = 150_000
RUNS = 3
STAMP = "2026-12-19T00:00:00.000000Z"
FORGET = "DELETE FROM inventory WHERE location_id = ?"


def populate(path: Path) -> tuple[int, int]:
    connection = connect_ledger_writer(path)
    try:
        connection.execute("BEGIN IMMEDIATE")
        (volume,) = connection.execute("SELECT min(id) FROM volumes").fetchone()
        (host,) = connection.execute("SELECT min(id) FROM hosts").fetchone()
        ids = [
            connection.execute(
                "INSERT INTO locations(volume_id, volume_relative_path, volume_relative_path_key,"
                " created_at, last_seen_at) VALUES (?, ?, ?, ?, ?)",
                (volume, f"Scale\\{side}", f"SCALE\\{side.upper()}", STAMP, STAMP),
            ).lastrowid
            for side in ("source", "target")
        ]
        source, target = ids
        mapping = connection.execute(
            "INSERT INTO mappings(source_location_id, target_location_id, created_at)"
            " VALUES (?, ?, ?)", (source, target, STAMP),
        ).lastrowid
        for offset, location in enumerate((source, target)):
            connection.executemany(
                "INSERT INTO inventory(location_id, rel_path, rel_path_key, entry_kind, presence,"
                " observed_size, observed_mtime_ns, file_identity_volume_serial,"
                " file_identity_file_index, observed_nlink, observed_attributes,"
                " observed_created_ns, last_observed_at, observation_host_id, scope_token,"
                " content_algorithm, content_digest, content_size, hash_provenance,"
                " content_observed_at, attested_kind, attested_size, attested_mtime_ns,"
                " attested_file_identity_volume_serial, attested_file_identity_file_index,"
                " attested_nlink, attested_attributes, attested_created_ns, last_verified_at)"
                " VALUES (?, ?, ?, 'file', 'present', ?, ?, ?, ?, 1, 32, ?, ?, ?, 'scope-token',"
                " 'blake3', ?, ?, 'verified', ?, 'file', ?, ?, ?, ?, 1, 32, ?, ?)",
                (
                    (
                        location,
                        f"folder{i // 1000:03d}\\file{i:06d}.bin",
                        f"FOLDER{i // 1000:03d}\\FILE{i:06d}.BIN",
                        4096 + i, 1_700_000_000_000_000_000 + i,
                        f"{0xABCD0000 + offset:08X}", str(1_000_000 + i),
                        1_690_000_000_000_000_000 + i, STAMP, host,
                        i.to_bytes(32, "big"), 4096 + i, STAMP,
                        4096 + i, 1_700_000_000_000_000_000 + i,
                        f"{0xABCD0000 + offset:08X}", str(1_000_000 + i),
                        1_690_000_000_000_000_000 + i, STAMP,
                    )
                    for i in range(N)
                ),
            )
        connection.execute(
            "INSERT INTO mapping_correspondence(mapping_id, source_inventory_id,"
            " target_inventory_id, source_identity_volume_serial, source_identity_file_index,"
            " target_identity_volume_serial, target_identity_file_index, last_seen_at,"
            " run_token, op_token)"
            " SELECT ?, s.id, t.id, s.file_identity_volume_serial, s.file_identity_file_index,"
            " t.file_identity_volume_serial, t.file_identity_file_index, ?,"
            " 'run-token-0000000000000000', 'op-' || s.id"
            " FROM inventory AS s JOIN inventory AS t"
            " ON t.location_id = ? AND t.rel_path_key = s.rel_path_key WHERE s.location_id = ?",
            (mapping, STAMP, target, source),
        )
        connection.execute("COMMIT")
        connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        connection.close()
    return source, target


def copy_pristine(pristine: Path, run: Path) -> Path:
    if run.exists():
        shutil.rmtree(run)
    run.mkdir(parents=True)
    shutil.copyfile(pristine, run / "ledger.db")
    return run / "ledger.db"


def main() -> None:
    if WORK.exists():
        shutil.rmtree(WORK)
    ledger, _history = copy_v5_pair(WORK / "pristine")
    with acquire_database_claim(ledger, exclusive=True) as claim:
        migrate_database(ledger, history=False, claim=claim)
    for suffix in ("-wal", "-shm"):
        Path(f"{ledger}{suffix}").unlink(missing_ok=True)
    built = time.perf_counter()
    source, target = populate(ledger)
    print(f"populated in {time.perf_counter() - built:.1f} s; ledger {ledger.stat().st_size / 2**20:.1f} MiB")
    assert not Path(f"{ledger}-wal").exists() or Path(f"{ledger}-wal").stat().st_size == 0
    with closing(sqlite3.connect(ledger.as_uri() + "?mode=ro", uri=True)) as connection:
        version = connection.execute("SELECT value FROM schema_metadata WHERE key='schema_version'").fetchone()[0]
        counts = {
            "inventory": connection.execute("SELECT count(*) FROM inventory").fetchone()[0],
            "pairs": connection.execute("SELECT count(*) FROM mapping_correspondence").fetchone()[0],
        }
    print("schema", version, counts)
    results = {}
    for side, location in (("source", source), ("target", target)):
        rows = []
        for run in range(RUNS):
            path = copy_pristine(ledger, WORK / f"{side}-{run}")
            connection = connect_ledger_writer(path)
            try:
                connection.execute("BEGIN IMMEDIATE")
                started = time.perf_counter()
                deleted = connection.execute(FORGET, (location,)).rowcount
                deleting = time.perf_counter() - started
                connection.execute("COMMIT")
                total = time.perf_counter() - started
                wal = Path(f"{path}-wal").stat().st_size
                left = connection.execute("SELECT count(*) FROM mapping_correspondence").fetchone()[0]
            finally:
                connection.close()
            rows.append({"deleted": deleted, "delete_s": deleting, "total_s": total,
                         "wal_bytes": wal, "pairs_left": left})
            shutil.rmtree(path.parent)
            print(side, run, rows[-1])
        path = copy_pristine(ledger, WORK / f"{side}-steps")
        connection = connect_ledger_writer(path)
        calls = [0]

        def tick():
            calls[0] += 1
            return 0

        try:
            connection.execute("BEGIN IMMEDIATE")
            connection.set_progress_handler(tick, 1000)
            connection.execute(FORGET, (location,))
            connection.set_progress_handler(None, 0)
            connection.execute("ROLLBACK")
        finally:
            connection.close()
        shutil.rmtree(path.parent)
        results[side] = {
            "runs": rows,
            "median_total_s": statistics.median(row["total_s"] for row in rows),
            "range_total_s": [min(row["total_s"] for row in rows), max(row["total_s"] for row in rows)],
            "median_delete_s": statistics.median(row["delete_s"] for row in rows),
            "median_wal_mib": statistics.median(row["wal_bytes"] for row in rows) / 2**20,
            "vm_steps_thousands": calls[0],
        }
        print(side, {key: value for key, value in results[side].items() if key != "runs"})
    profile = {
        "os": platform.platform(),
        "python": sys.version.split()[0],
        "sqlite": sqlite3.sqlite_version,
        "cpu": platform.processor(),
        "revision": subprocess.run(["git", "-C", r"F:\GitHubRepositories\NamiSync", "rev-parse", "HEAD"],
                                   capture_output=True, text=True).stdout.strip(),
        "ledger_mib": ledger.stat().st_size / 2**20,
        "schema_version": version,
        "counts": counts,
        "n": N,
    }
    (WORK.parent / "diag-result.json").write_text(json.dumps({"profile": profile, "results": results}, indent=2))
    print(json.dumps(profile, indent=2))


main()
