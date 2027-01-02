"""M2-B3a O4: purge's review digest and its one delete transaction."""

from __future__ import annotations

from contextlib import closing
from pathlib import Path

import pytest

from namisync.db.claims import DatabaseInUse, acquire_database_claim
from namisync.db.connections import connect_ledger_reader, connect_ledger_writer
from namisync.db.contracts import DatabaseConnectionOwner
from namisync.db.purge import PurgeCheck, commit_location_purge, is_purge_token
from namisync.db.repositories import LedgerRepository
from namisync.db.schema import initialize_ledger

from _db_fixtures import replace_ledger_instance


STAMP = "2026-12-19T00:00:00.000000Z"
ROWS = 10
# Per location, by row index: acknowledged missing, missing not acknowledged.
ACKNOWLEDGED = {"source": (0, 1, 2, 3), "target": (9,), "other": (0, 1)}
MISSING = {"source": (4, 5), "target": (8,), "other": ()}
_TABLES = ("locations", "mappings", "inventory", "mapping_correspondence", "runs", "volumes")


def _ledger(directory: Path) -> tuple[Path, dict[str, int]]:
    """Three locations: source and target with a mapping and a pair per path,
    and an unrelated one with acknowledged-missing rows of its own."""

    ledger = directory / "ledger.db"
    initialize_ledger(ledger)
    with closing(connect_ledger_writer(ledger)) as c:
        c.execute("BEGIN IMMEDIATE")
        volume = c.execute(
            "INSERT INTO volumes(serial, fs_type, device_id, first_seen_at, last_seen_at) "
            "VALUES ('ABCD1234', 'NTFS', 'D:\\', ?, ?)", (STAMP, STAMP)).lastrowid
        ids = {}
        for name in ("source", "target", "other"):
            ids[name] = c.execute(
                "INSERT INTO locations(volume_id, volume_relative_path, volume_relative_path_key, "
                "created_at, last_seen_at) VALUES (?, ?, ?, ?, ?)",
                (volume, f"f\\{name}", f"F\\{name.upper()}", STAMP, STAMP)).lastrowid
        ids["mapping"] = c.execute(
            "INSERT INTO mappings(source_location_id, target_location_id, created_at) VALUES (?, ?, ?)",
            (ids["source"], ids["target"], STAMP)).lastrowid
        for number, name in enumerate(("source", "target", "other"), start=1):
            for i in range(ROWS):
                gone = i in ACKNOWLEDGED[name] or i in MISSING[name]
                c.execute(
                    "INSERT INTO inventory(location_id, rel_path, rel_path_key, entry_kind, presence, "
                    "observed_size, observed_mtime_ns, file_identity_volume_serial, "
                    "file_identity_file_index, observed_nlink, observed_attributes, last_observed_at, "
                    "scope_token, missing_since, acknowledged_at) "
                    "VALUES (?, ?, ?, 'file', ?, ?, ?, 'ABCD1234', ?, 1, 32, ?, 's', ?, ?)",
                    (ids[name], f"d\\f{i}.txt", f"D\\F{i}.TXT", "missing" if gone else "present",
                     i, 1_700_000_000 + i, str(number * 1000 + i), STAMP,
                     STAMP if gone else None, STAMP if i in ACKNOWLEDGED[name] else None))
        c.execute(
            "INSERT INTO mapping_correspondence(mapping_id, source_inventory_id, "
            "target_inventory_id, source_identity_volume_serial, source_identity_file_index, "
            "last_seen_at, run_token, op_token) "
            "SELECT ?, s.id, t.id, 'ABCD1234', s.file_identity_file_index, ?, 'run', 'op' "
            "FROM inventory s JOIN inventory t ON t.location_id = ? AND t.rel_path_key = s.rel_path_key "
            "WHERE s.location_id = ?", (ids["mapping"], STAMP, ids["target"], ids["source"]))
        c.execute("COMMIT")
    return ledger, ids


def _dump(ledger: Path) -> dict[str, list[tuple]]:
    with closing(connect_ledger_reader(ledger)) as c:
        return {table: [tuple(row) for row in c.execute(f"SELECT * FROM {table} ORDER BY rowid")]
                for table in _TABLES}


def _review(ledger: Path, location_id: int):
    return LedgerRepository(ledger).review_location_purge(location_id)


def _commit(ledger: Path, location_id: int, token: str):
    claim = acquire_database_claim(ledger, exclusive=True)
    try:
        return commit_location_purge(
            ledger, database=DatabaseConnectionOwner(ledger, history=False), claim=claim,
            location_id=location_id, token=token, committing=lambda: None,
        )
    finally:
        claim.release()


def _eligible_ids(ledger: Path, location_id: int) -> set[int]:
    with closing(connect_ledger_reader(ledger)) as c:
        return {int(row[0]) for row in c.execute(
            "SELECT id FROM inventory WHERE location_id = ? AND presence = 'missing' "
            "AND acknowledged_at IS NOT NULL", (location_id,))}


def test_review_counts_the_population_and_writes_nothing(tmp_path: Path) -> None:
    ledger, ids = _ledger(tmp_path)
    before = _dump(ledger)

    source = _review(ledger, ids["source"])
    target = _review(ledger, ids["target"])
    other = _review(ledger, ids["other"])

    assert (source.rows, source.correspondence_pairs, source.source_paired_rows) == (4, 4, 4)
    # A target-side row's pair goes too, but it is no pair's source side.
    assert (target.rows, target.correspondence_pairs, target.source_paired_rows) == (1, 1, 0)
    assert (other.rows, other.correspondence_pairs, other.source_paired_rows) == (2, 0, 0)
    assert source.location.volume_relative_path == "f\\source"
    assert is_purge_token(source.token)
    assert _review(ledger, ids["source"]).token == source.token, "the digest is stable"
    assert len({source.token, target.token, other.token}) == 3
    assert _review(ledger, 999) is None
    assert _dump(ledger) == before


def test_purge_and_visibility_leave_old_nested_trash_alone(tmp_path: Path) -> None:
    ledger, ids = _ledger(tmp_path)
    location = ids["source"]
    with closing(connect_ledger_writer(ledger)) as c:
        c.execute(
            r"""UPDATE inventory SET rel_path = 'f\.SyncTrash\' || rel_path,
                                    rel_path_key = 'F\.SYNCTRASH\' || rel_path_key
                 WHERE location_id = ? AND presence = 'missing'""", (location,),
        )
        c.commit()
    before = _dump(ledger)
    with LedgerRepository(ledger) as repo:
        assert repo.get_unacknowledged_missing(location) == ()
        assert repo.get_missing_row_page(location, path_key=None, after_key=None, limit=1) == ((), False)
        assert not repo.has_rows_at_or_under(location, "F", missing=True)
        assert repo.read_location_counts(location).acknowledged == 0
        review = repo.review_location_purge(location)
        assert review.rows == 0
    assert _commit(ledger, location, review.token).check is PurgeCheck.PURGED
    assert _dump(ledger) == before


def test_commit_deletes_exactly_the_acknowledged_missing_rows_and_their_pairs(tmp_path: Path) -> None:
    ledger, ids = _ledger(tmp_path)
    source = ids["source"]
    gone = _eligible_ids(ledger, source)
    before = _dump(ledger)
    review = _review(ledger, source)

    result = _commit(ledger, source, review.token)

    assert result.check is PurgeCheck.PURGED
    assert result.review == review
    after = _dump(ledger)
    assert len(gone) == 4
    # Unacknowledged missing, present and other locations' rows stay, as do
    # the locations, the mapping and every pair not naming a purged row.
    assert after["inventory"] == [row for row in before["inventory"] if row[0] not in gone]
    assert after["mapping_correspondence"] == [
        row for row in before["mapping_correspondence"] if row[1] not in gone]
    assert len(after["mapping_correspondence"]) == ROWS - 4
    for table in ("locations", "mappings", "runs", "volumes"):
        assert after[table] == before[table], table
    with closing(connect_ledger_writer(ledger)) as c:
        assert c.execute("PRAGMA foreign_key_check").fetchall() == []
        assert [tuple(row) for row in c.execute("PRAGMA integrity_check")] == [("ok",)]
    # The same token no longer matches: the reviewed rows are gone.
    assert _commit(ledger, source, review.token).check is PurgeCheck.CHANGED
    empty = _review(ledger, source)
    assert (empty.rows, empty.correspondence_pairs) == (0, 0)
    # A location with nothing to purge commits as a no-op.
    assert _commit(ledger, source, empty.token).check is PurgeCheck.PURGED
    assert _dump(ledger) == after
    assert _commit(ledger, 999, empty.token).check is PurgeCheck.UNKNOWN_LOCATION


@pytest.mark.parametrize("change", [
    "acknowledge a row", "show a row again", "a row reappears", "missing since changed",
    "acknowledged again", "a pair dropped", "a target-side pair dropped", "restore the ledger",
])
def test_a_change_since_review_refuses_and_deletes_nothing(tmp_path: Path, change: str) -> None:
    ledger, ids = _ledger(tmp_path)
    # The target's one eligible row is a pair's target side: dropping its pair
    # changes only the pair count, not the source-paired count.
    source = ids["target" if change == "a target-side pair dropped" else "source"]
    review = _review(ledger, source)
    row = "(SELECT min(id) FROM inventory WHERE location_id = ?2 AND acknowledged_at IS NOT NULL)"
    statements = {
        # Shown again, then acknowledged again: still eligible, a new stamp.
        "acknowledged again": (f"UPDATE inventory SET acknowledged_at = ?1 WHERE id = {row}",
                               ("2026-12-20T00:00:00.000000Z", source)),
        "a target-side pair dropped": (
            f"DELETE FROM mapping_correspondence WHERE target_inventory_id = {row} "
            "AND ?1 IS NOT NULL", (STAMP, source)),
        # Inventory acknowledges a missing row that was not acknowledged.
        "acknowledge a row": ("UPDATE inventory SET acknowledged_at = ?1 WHERE id = (SELECT min(id) "
                              "FROM inventory WHERE location_id = ?2 AND presence = 'missing' "
                              "AND acknowledged_at IS NULL)", (STAMP, source)),
        "show a row again": (f"UPDATE inventory SET acknowledged_at = NULL WHERE id = {row} "
                             "AND ?1 IS NOT NULL", (STAMP, source)),
        # Reconcile clears both stamps when the file is found again.
        "a row reappears": ("UPDATE inventory SET presence = 'present', missing_since = NULL, "
                            f"acknowledged_at = NULL WHERE id = {row} AND ?1 IS NOT NULL",
                            (STAMP, source)),
        "missing since changed": (f"UPDATE inventory SET missing_since = ?1 WHERE id = {row}",
                                  ("2026-12-20T00:00:00.000000Z", source)),
        "a pair dropped": (f"DELETE FROM mapping_correspondence WHERE source_inventory_id = {row} "
                           "AND ?1 IS NOT NULL", (STAMP, source)),
    }
    if change == "restore the ledger":
        replace_ledger_instance(ledger)
    else:
        with closing(connect_ledger_writer(ledger)) as c, c:
            assert c.execute(*statements[change]).rowcount == 1
    before = _dump(ledger)

    assert _commit(ledger, source, review.token).check is PurgeCheck.CHANGED
    assert _dump(ledger) == before


def test_a_rescan_of_other_rows_keeps_the_token(tmp_path: Path) -> None:
    # Only the eligible rows' identity and stamps are digested: a present row
    # rescanned since review does not refuse the purge.
    ledger, ids = _ledger(tmp_path)
    review = _review(ledger, ids["source"])
    with closing(connect_ledger_writer(ledger)) as c, c:
        c.execute("UPDATE inventory SET last_observed_at = '2026-12-20T00:00:00.000000Z' "
                  "WHERE location_id = ? AND presence = 'present'", (ids["source"],))
    assert _commit(ledger, ids["source"], review.token).check is PurgeCheck.PURGED


def test_commit_requires_the_exclusive_claim_and_a_token(tmp_path: Path) -> None:
    ledger, ids = _ledger(tmp_path)
    review = _review(ledger, ids["source"])
    before = _dump(ledger)
    shared = acquire_database_claim(ledger, exclusive=False)
    try:
        with pytest.raises(DatabaseInUse):
            acquire_database_claim(ledger, exclusive=True)
        with pytest.raises(ValueError, match="exclusive claim"):
            commit_location_purge(
                ledger, database=DatabaseConnectionOwner(ledger, history=False), claim=shared,
                location_id=ids["source"], token=review.token, committing=lambda: None,
            )
    finally:
        shared.release()
    for token in ("", review.token.upper(), review.token[:-1], 1):
        with pytest.raises(ValueError):
            _commit(ledger, ids["source"], token)
    assert _dump(ledger) == before
