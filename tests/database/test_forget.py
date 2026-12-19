"""M2-B3a O3: forget's review digest and its one delete transaction."""

from __future__ import annotations

from contextlib import closing
from pathlib import Path

import pytest

from namisync.db.claims import DatabaseInUse, acquire_database_claim
from namisync.db.connections import connect_ledger_reader, connect_ledger_writer
from namisync.db.contracts import DatabaseConnectionOwner
from namisync.db.forget import (
    ForgetCheck,
    commit_location_forget,
    is_forget_token,
)
from namisync.db.repositories import LedgerRepository
from namisync.db.schema import initialize_ledger

from _db_fixtures import replace_ledger_instance


STAMP = "2026-12-19T00:00:00.000000Z"
ROWS = 40
_TABLES = ("locations", "mappings", "inventory", "mapping_correspondence", "runs", "volumes")


def _ledger(directory: Path) -> tuple[Path, dict[str, int]]:
    """Four locations: a pair (source, target) with an active mapping, a
    removed mapping from target to other, and an unrelated location; runs
    naming each side. The target is the one forgotten."""

    ledger = directory / "ledger.db"
    initialize_ledger(ledger)
    with closing(connect_ledger_writer(ledger)) as c:
        c.execute("BEGIN IMMEDIATE")
        c.execute("INSERT INTO hosts(host_key, display_name, first_seen_at, last_seen_at) "
                  "VALUES ('h', 'h', ?, ?)", (STAMP, STAMP))
        volume = c.execute(
            "INSERT INTO volumes(serial, fs_type, device_id, first_seen_at, last_seen_at) "
            "VALUES ('ABCD1234', 'NTFS', 'D:\\', ?, ?)", (STAMP, STAMP)).lastrowid
        ids = {}
        for name in ("source", "target", "other", "alone"):
            ids[name] = c.execute(
                "INSERT INTO locations(volume_id, volume_relative_path, volume_relative_path_key, "
                "created_at, last_seen_at) VALUES (?, ?, ?, ?, ?)",
                (volume, f"f\\{name}", f"F\\{name.upper()}", STAMP, STAMP)).lastrowid
        ids["mapping"] = c.execute(
            "INSERT INTO mappings(source_location_id, target_location_id, created_at) VALUES (?, ?, ?)",
            (ids["source"], ids["target"], STAMP)).lastrowid
        ids["removed"] = c.execute(
            "INSERT INTO mappings(source_location_id, target_location_id, created_at, deleted_at) "
            "VALUES (?, ?, ?, ?)", (ids["target"], ids["other"], STAMP, STAMP)).lastrowid
        ids["kept"] = c.execute(
            "INSERT INTO mappings(source_location_id, target_location_id, created_at) VALUES (?, ?, ?)",
            (ids["source"], ids["other"], STAMP)).lastrowid
        for number, name in enumerate(("source", "target", "other", "alone"), start=1):
            c.executemany(
                "INSERT INTO inventory(location_id, rel_path, rel_path_key, entry_kind, presence, "
                "observed_size, observed_mtime_ns, file_identity_volume_serial, "
                "file_identity_file_index, observed_nlink, observed_attributes, last_observed_at, "
                "scope_token) VALUES (?, ?, ?, 'file', 'present', ?, ?, 'ABCD1234', ?, 1, 32, ?, 's')",
                ((ids[name], f"d\\f{i}.txt", f"D\\F{i}.TXT", i, 1_700_000_000 + i,
                  str(number * 1000 + i), STAMP) for i in range(ROWS)))
        for mapping, target in (("mapping", "target"), ("kept", "other")):
            c.execute(
                "INSERT INTO mapping_correspondence(mapping_id, source_inventory_id, "
                "target_inventory_id, source_identity_volume_serial, source_identity_file_index, "
                "last_seen_at, run_token, op_token) "
                "SELECT ?, s.id, t.id, 'ABCD1234', s.file_identity_file_index, ?, 'run', 'op' "
                "FROM inventory s JOIN inventory t ON t.location_id = ? AND t.rel_path_key = s.rel_path_key "
                "WHERE s.location_id = ?", (ids[mapping], STAMP, ids[target], ids["source"]))
        runs = (
            ("r1", ids["mapping"], ids["source"], ids["target"]),
            ("r2", ids["removed"], ids["target"], ids["other"]),
            ("r3", ids["kept"], ids["source"], ids["other"]),
            ("r4", None, None, ids["target"]),
            ("r5", None, ids["alone"], None),
        )
        for token, mapping, source, target in runs:
            c.execute(
                "INSERT INTO runs(run_token, activity_kind, host_id, mapping_id, source_location_id, "
                "target_location_id, started_at, start_payload_hash) VALUES (?, 'sync', 1, ?, ?, ?, ?, x'00')",
                (token, mapping, source, target, STAMP))
        c.execute("COMMIT")
    return ledger, ids


def _dump(ledger: Path) -> dict[str, list[tuple]]:
    with closing(connect_ledger_reader(ledger)) as c:
        return {table: [tuple(row) for row in c.execute(f"SELECT * FROM {table} ORDER BY rowid")]
                for table in _TABLES}


def _review(ledger: Path, location_id: int):
    return LedgerRepository(ledger).review_location_forget(location_id)


def _commit(ledger: Path, location_id: int, token: str):
    claim = acquire_database_claim(ledger, exclusive=True)
    try:
        return commit_location_forget(
            ledger, database=DatabaseConnectionOwner(ledger, history=False), claim=claim,
            location_id=location_id, token=token, committing=lambda: None,
        )
    finally:
        claim.release()


def test_review_counts_the_population_and_writes_nothing(tmp_path: Path) -> None:
    ledger, ids = _ledger(tmp_path)
    before = _dump(ledger)

    review = _review(ledger, ids["target"])

    assert (review.inventory_rows, review.mappings, review.removed_mappings,
            review.correspondence_pairs, review.run_rows) == (ROWS, 1, 1, ROWS, 3)
    assert review.location.volume_relative_path == "f\\target"
    assert is_forget_token(review.token)
    assert _review(ledger, ids["target"]).token == review.token, "the digest is stable"
    assert _review(ledger, ids["source"]).token != review.token
    assert _review(ledger, 999) is None
    assert _dump(ledger) == before


def test_commit_deletes_exactly_the_location_and_keeps_every_other_row(tmp_path: Path) -> None:
    ledger, ids = _ledger(tmp_path)
    target = ids["target"]
    before = _dump(ledger)
    review = _review(ledger, target)

    result = _commit(ledger, target, review.token)

    assert result.check is ForgetCheck.FORGOTTEN
    assert result.review == review
    after = _dump(ledger)
    gone_mappings = {ids["mapping"], ids["removed"]}
    target_rows = {row[0] for row in before["inventory"] if row[1] == target}
    assert after["locations"] == [row for row in before["locations"] if row[0] != target]
    assert after["mappings"] == [row for row in before["mappings"] if row[0] not in gone_mappings]
    assert after["inventory"] == [row for row in before["inventory"] if row[1] != target]
    assert after["mapping_correspondence"] == [
        row for row in before["mapping_correspondence"] if row[0] not in gone_mappings]
    assert len(after["mapping_correspondence"]) == ROWS, "the kept pairing's pairs stay"
    assert not target_rows & {row[0] for row in after["inventory"]}
    assert after["volumes"] == before["volumes"]
    # Each run keeps its other side, with the forgotten references cleared.
    runs = {row[1]: (row[4], row[5], row[6]) for row in after["runs"]}
    assert runs == {
        "r1": (None, ids["source"], None),
        "r2": (None, None, ids["other"]),
        "r3": (ids["kept"], ids["source"], ids["other"]),
        "r4": (None, None, None),
        "r5": (None, ids["alone"], None),
    }
    with closing(connect_ledger_writer(ledger)) as c:
        assert c.execute("PRAGMA foreign_key_check").fetchall() == []
        assert [tuple(row) for row in c.execute("PRAGMA integrity_check")] == [("ok",)]
        # Ids are never reused: a new location, pairing and row get fresh ids.
        c.execute("BEGIN IMMEDIATE")
        location = c.execute(
            "INSERT INTO locations(volume_id, volume_relative_path, volume_relative_path_key, "
            "created_at, last_seen_at) VALUES (1, 'n', 'N', ?, ?)", (STAMP, STAMP)).lastrowid
        mapping = c.execute(
            "INSERT INTO mappings(source_location_id, target_location_id, created_at) VALUES (?, ?, ?)",
            (ids["source"], location, STAMP)).lastrowid
        row = c.execute(
            "INSERT INTO inventory(location_id, rel_path, rel_path_key, entry_kind, presence, "
            "last_observed_at, scope_token) VALUES (?, 'x', 'X', 'file', 'present', ?, 's')",
            (location, STAMP)).lastrowid
        c.execute("COMMIT")
    assert location > ids["alone"] and mapping > ids["kept"]
    assert row > max(row[0] for row in before["inventory"])
    assert _review(ledger, target) is None
    assert _commit(ledger, target, review.token).check is ForgetCheck.UNKNOWN_LOCATION


@pytest.mark.parametrize("change", [
    "acknowledge a row", "rescan a row", "add a row", "remove a pairing", "drop a pair",
    "add a run", "restore the ledger",
])
def test_a_change_since_review_refuses_and_deletes_nothing(tmp_path: Path, change: str) -> None:
    ledger, ids = _ledger(tmp_path)
    target = ids["target"]
    review = _review(ledger, target)
    statements = {
        "acknowledge a row": ("UPDATE inventory SET presence = 'missing', missing_since = ?1, "
                              "acknowledged_at = ?1 WHERE id = (SELECT min(id) FROM inventory "
                              "WHERE location_id = ?2)", (STAMP, target)),
        "rescan a row": ("UPDATE inventory SET last_observed_at = '2026-12-20T00:00:00.000000Z' "
                         "WHERE id = (SELECT max(id) FROM inventory WHERE location_id = ?)", (target,)),
        "add a row": ("INSERT INTO inventory(location_id, rel_path, rel_path_key, entry_kind, presence, "
                      "last_observed_at, scope_token) VALUES (?, 'new', 'NEW', 'file', 'present', ?, 's')",
                      (target, STAMP)),
        "remove a pairing": ("UPDATE mappings SET deleted_at = ? WHERE id = ?", (STAMP, ids["mapping"])),
        "drop a pair": ("DELETE FROM mapping_correspondence WHERE rowid = (SELECT min(rowid) "
                       "FROM mapping_correspondence WHERE mapping_id = ?)", (ids["mapping"],)),
        "add a run": ("INSERT INTO runs(run_token, activity_kind, host_id, target_location_id, "
                      "started_at, start_payload_hash) VALUES ('r9', 'sync', 1, ?, ?, x'00')",
                      (target, STAMP)),
    }
    if change == "restore the ledger":
        replace_ledger_instance(ledger)
    else:
        with closing(connect_ledger_writer(ledger)) as c, c:
            c.execute(*statements[change])
    before = _dump(ledger)

    assert _commit(ledger, target, review.token).check is ForgetCheck.CHANGED
    assert _dump(ledger) == before


def test_commit_requires_the_exclusive_claim_and_a_token(tmp_path: Path) -> None:
    ledger, ids = _ledger(tmp_path)
    review = _review(ledger, ids["target"])
    before = _dump(ledger)
    shared = acquire_database_claim(ledger, exclusive=False)
    try:
        with pytest.raises(DatabaseInUse):
            acquire_database_claim(ledger, exclusive=True)
        with pytest.raises(ValueError, match="exclusive claim"):
            commit_location_forget(
                ledger, database=DatabaseConnectionOwner(ledger, history=False), claim=shared,
                location_id=ids["target"], token=review.token, committing=lambda: None,
            )
    finally:
        shared.release()
    for token in ("", review.token.upper(), review.token[:-1], 1):
        with pytest.raises(ValueError):
            _commit(ledger, ids["target"], token)
    assert _dump(ledger) == before
