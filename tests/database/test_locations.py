"""M2-B3a O2: the ledger's location listing and per-location counts."""

from __future__ import annotations

from collections import Counter
from contextlib import closing
from itertools import product
from pathlib import Path
import sqlite3

import pytest

from namisync.core.integrity import InventoryVerificationState
from namisync.db.connections import connect_ledger_reader, connect_ledger_writer
from namisync.db.repositories import (
    INVENTORY_VERIFICATION_STATE_SQL,
    LOCATION_PAGE_SIZE,
    InventoryPresence,
    LedgerRepository,
    _inventory_snapshot,
)
from namisync.db.schema import initialize_ledger

from _db_fixtures import NOW, plan, setup_recorder


_AT = NOW.isoformat()
_INVENTORY_COLUMNS = (
    "id", "location_id", "rel_path", "rel_path_key", "entry_kind", "presence",
    "observed_size", "observed_mtime_ns", "file_identity_volume_serial",
    "file_identity_file_index", "observed_nlink", "observed_attributes",
    "observed_created_ns", "hardlink_group", "last_observed_at", "scope_token",
    "content_algorithm", "content_digest", "content_size", "hash_provenance",
    "content_observed_at", "attested_kind", "attested_size", "attested_mtime_ns",
    "attested_file_identity_volume_serial", "attested_file_identity_file_index",
    "attested_nlink", "attested_attributes", "attested_created_ns",
    "last_verified_at", "verification_invalidated_at",
    "verification_invalidated_reason", "missing_since", "acknowledged_at",
    "reappeared_at", "unsupported_reason",
)


def _every_combination(location_id: int) -> list[dict[str, object]]:
    """Every combination of the columns ``verification_state`` reads, and acknowledgement.

    Presence, entry kind, whether size and mtime were observed, the observed
    identity, the baseline (none, or every kind, size, mtime and identity
    against the observation), the invalidation and the verification time.
    The schema's CHECKs forbid some of these; the state is still compared.
    """

    observed_identities = (None, ("S1", "5"))
    baselines = [None] + list(product(
        ("file", "directory"), (10, 11), (100, 101),
        (None, ("S1", "5"), ("S2", "5"), ("S1", "6")),
    ))
    rows = []
    for number, (
        presence, entry_kind, size, mtime, identity, acknowledged, baseline,
        invalidation, verified,
    ) in enumerate(product(
        ("present", "missing", "unsupported"), ("file", "directory", "unsupported"),
        (None, 10), (None, 100), observed_identities, (None, _AT), baselines,
        (None, "metadata-drift", "hash-mismatch"), (None, _AT),
    ), start=1):
        row = dict.fromkeys(_INVENTORY_COLUMNS)
        row.update(
            id=number, location_id=location_id, rel_path=f"r{number}",
            rel_path_key=f"R{number}", entry_kind=entry_kind, presence=presence,
            observed_size=size, observed_mtime_ns=mtime, observed_nlink=1,
            observed_attributes=0, scope_token="scope", acknowledged_at=acknowledged,
            missing_since=_AT if presence == "missing" else None,
            last_verified_at=verified, verification_invalidated_at=(
                None if invalidation is None else _AT
            ),
            verification_invalidated_reason=invalidation,
        )
        if identity is not None:
            row["file_identity_volume_serial"], row["file_identity_file_index"] = identity
        if baseline is not None:
            kind, attested_size, attested_mtime, attested_identity = baseline
            row.update(
                content_algorithm="xxh3_128", content_digest=b"\x01" * 16,
                content_size=attested_size, hash_provenance="verify",
                content_observed_at=_AT, attested_kind=kind,
                attested_size=attested_size, attested_mtime_ns=attested_mtime,
                attested_nlink=1, attested_attributes=0,
            )
            if attested_identity is not None:
                (
                    row["attested_file_identity_volume_serial"],
                    row["attested_file_identity_file_index"],
                ) = attested_identity
        rows.append(row)
    return rows


def _insert_unchecked(path: Path, rows: list[dict[str, object]]) -> None:
    with closing(connect_ledger_writer(path)) as writer:
        writer.execute("PRAGMA ignore_check_constraints = ON")
        writer.execute("BEGIN IMMEDIATE")
        writer.executemany(
            f"INSERT INTO inventory({', '.join(_INVENTORY_COLUMNS)}) "
            f"VALUES ({', '.join('?' * len(_INVENTORY_COLUMNS))})",
            [tuple(row[column] for column in _INVENTORY_COLUMNS) for row in rows],
        )
        writer.commit()


def test_the_state_sql_classifies_every_combination_as_the_snapshot_does(
    tmp_path: Path,
) -> None:
    path = tmp_path / "ledger.db"
    setup = setup_recorder(path, plan(()))
    setup.recorder.close()
    location_id = setup.target_location_id
    combinations = _every_combination(location_id)
    # A row the snapshot cannot decode cannot be read at all, so it has no
    # state to agree with: an observed size on an unsupported kind.
    decodable = []
    for row in combinations:
        try:
            _inventory_snapshot(row)
        except ValueError:
            assert row["entry_kind"] == "unsupported" and row["presence"] != "unsupported"
            assert row["observed_size"] is not None and row["observed_mtime_ns"] is not None
            continue
        decodable.append(row)
    assert len(combinations) == 28_512 and len(decodable) == 26_928
    _insert_unchecked(path, decodable)

    with LedgerRepository(path) as repository:
        snapshots = repository.get_inventory(location_id)
        counts = repository.read_location_counts(location_id)
    with closing(connect_ledger_reader(path)) as reader:
        classified = {
            str(row_id): state
            for row_id, state in reader.execute(
                f"SELECT id, {INVENTORY_VERIFICATION_STATE_SQL} FROM inventory "
                "WHERE location_id = ?",
                (location_id,),
            )
        }

    expected = {row.row_id: row.verification_state.value for row in snapshots}
    assert len(expected) == len(decodable)
    assert classified == expected
    states = Counter(expected.values())
    assert set(states) == {state.value for state in InventoryVerificationState}
    missing = [row for row in snapshots if row.presence is InventoryPresence.MISSING]
    assert (
        counts.total, counts.verified, counts.unverified, counts.modified,
        counts.mismatched, counts.missing, counts.acknowledged, counts.mappings,
    ) == (
        len(snapshots), states["verified"], states["unverified"], states["modified"],
        states["mismatched"], sum(row.acknowledged_at is None for row in missing),
        sum(row.acknowledged_at is not None for row in missing), 1,
    )


def _valid_rows(location_id: int, start: int) -> list[dict[str, object]]:
    """One row in each Inventory state, each within the schema's CHECKs."""

    def row(number: int, **values: object) -> dict[str, object]:
        base = dict.fromkeys(_INVENTORY_COLUMNS)
        base.update(
            id=start + number, location_id=location_id, rel_path=f"f{number}",
            rel_path_key=f"F{number}", entry_kind="file", presence="present",
            observed_size=10, observed_mtime_ns=100, observed_nlink=1,
            observed_attributes=0, scope_token="scope",
        )
        base.update(values)
        return base

    baseline = dict(
        content_algorithm="xxh3_128", content_digest=b"\x01" * 16, content_size=10,
        hash_provenance="verify", content_observed_at=_AT, attested_kind="file",
        attested_size=10, attested_mtime_ns=100, attested_nlink=1, attested_attributes=0,
    )
    return [
        row(1, **baseline, last_verified_at=_AT),  # verified
        row(2, **baseline, last_verified_at=_AT),  # verified
        row(3),  # unverified: no baseline
        row(4, **baseline),  # unverified: never verified
        row(5, **baseline, observed_size=12, verification_invalidated_at=_AT,
            verification_invalidated_reason="metadata-drift"),  # modified
        row(6, **baseline, verification_invalidated_at=_AT,
            verification_invalidated_reason="hash-mismatch"),  # mismatched
        row(7, presence="missing", missing_since=_AT),  # missing
        row(8, presence="missing", missing_since=_AT, acknowledged_at=_AT),
        row(9, presence="missing", missing_since=_AT, acknowledged_at=_AT),
        row(10, entry_kind="directory", observed_size=None, observed_mtime_ns=None),
    ]


def test_counts_read_one_location_s_states_and_its_mappings(tmp_path: Path) -> None:
    path = tmp_path / "ledger.db"
    setup = setup_recorder(path, plan(()))
    setup.recorder.close()
    rows = _valid_rows(setup.target_location_id, 0)
    with closing(connect_ledger_writer(path)) as writer:
        writer.execute("BEGIN IMMEDIATE")
        columns = ", ".join(_INVENTORY_COLUMNS)
        marks = ", ".join("?" * len(_INVENTORY_COLUMNS))
        writer.executemany(
            f"INSERT INTO inventory({columns}) VALUES ({marks})",
            [
                tuple(row[column] for column in _INVENTORY_COLUMNS)
                for row in (
                    *rows,
                    *_valid_rows(setup.source_location_id, 100)[:3],
                )
            ],
        )
        volume_id, = writer.execute(
            "SELECT volume_id FROM locations WHERE id = ?", (setup.target_location_id,),
        ).fetchone()
        third = writer.execute(
            "INSERT INTO locations(volume_id, volume_relative_path, "
            "volume_relative_path_key, created_at, last_seen_at) "
            "VALUES (?, 'third', 'THIRD', ?, ?) RETURNING id",
            (volume_id, _AT, _AT),
        ).fetchone()[0]
        # The target is a target in one pairing and the source of another.
        writer.execute(
            "INSERT INTO mappings(source_location_id, target_location_id, created_at) "
            "VALUES (?, ?, ?)",
            (setup.target_location_id, third, _AT),
        )
        # A removed (soft-deleted) pairing is counted apart from the active ones.
        writer.execute(
            "INSERT INTO mappings(source_location_id, target_location_id, created_at, "
            "deleted_at) VALUES (?, ?, ?, ?)",
            (third, setup.target_location_id, _AT, _AT),
        )
        writer.commit()

    with LedgerRepository(path) as repository:
        target = repository.read_location_counts(setup.target_location_id)
        source = repository.read_location_counts(setup.source_location_id)
        empty = repository.read_location_counts(third)
        unknown = repository.read_location_counts(third + 1)

    assert (
        target.total, target.verified, target.unverified, target.modified,
        target.mismatched, target.missing, target.acknowledged, target.mappings,
        target.removed_mappings,
    ) == (10, 2, 6, 1, 1, 1, 2, 2, 1)
    assert (
        source.total, source.unverified, source.verified, source.mappings,
        source.removed_mappings,
    ) == (3, 1, 2, 1, 0)
    assert (
        empty.total, empty.missing, empty.acknowledged, empty.mappings,
        empty.removed_mappings,
    ) == (0, 0, 0, 1, 1)
    assert unknown is None


@pytest.mark.parametrize("count", [LOCATION_PAGE_SIZE, LOCATION_PAGE_SIZE + 1])
def test_a_full_page_says_more_follow_only_when_they_do(
    tmp_path: Path, count: int,
) -> None:
    path = initialize_ledger(tmp_path / "ledger.db")
    with closing(connect_ledger_writer(path)) as writer:
        writer.execute("BEGIN IMMEDIATE")
        volume = writer.execute(
            "INSERT INTO volumes(serial, fs_type, first_seen_at, last_seen_at) "
            "VALUES ('AAAA', 'NTFS', ?, ?) RETURNING id",
            (_AT, _AT),
        ).fetchone()[0]
        writer.executemany(
            "INSERT INTO locations(volume_id, volume_relative_path, "
            "volume_relative_path_key, created_at, last_seen_at) VALUES (?, ?, ?, ?, ?)",
            [(volume, f"f{index}", f"F{index}", _AT, _AT) for index in range(count)],
        )
        writer.commit()

    with LedgerRepository(path) as repository:
        first = repository.list_locations()
        rest = repository.list_locations(
            after_location_id=first.locations[-1].location.location_id,
        )

    assert len(first.locations) == LOCATION_PAGE_SIZE
    assert first.has_more is (count > LOCATION_PAGE_SIZE)
    assert len(rest.locations) == count - LOCATION_PAGE_SIZE and not rest.has_more


def test_the_listing_pages_every_location_by_id_without_reading_inventory(
    tmp_path: Path,
) -> None:
    path = initialize_ledger(tmp_path / "ledger.db")
    with closing(connect_ledger_writer(path)) as writer:
        writer.execute("BEGIN IMMEDIATE")
        mounted, unmounted = (
            writer.execute(
                "INSERT INTO volumes(serial, fs_type, label, device_id, first_seen_at, "
                "last_seen_at) VALUES (?, 'NTFS', ?, ?, ?, ?) RETURNING id",
                (serial, label, device, _AT, _AT),
            ).fetchone()[0]
            for serial, label, device in (("AAAA", "Backup", "E:\\"), ("BBBB", None, None))
        )
        writer.executemany(
            "INSERT INTO locations(volume_id, volume_relative_path, "
            "volume_relative_path_key, created_at, last_seen_at) VALUES (?, ?, ?, ?, ?)",
            [
                (
                    unmounted if index % 7 == 0 else mounted,
                    f"Folder {index}" if index != 1 else "",
                    f"FOLDER {index}" if index != 1 else "",
                    _AT, (NOW.replace(year=2027)).isoformat(),
                )
                for index in range(1, LOCATION_PAGE_SIZE + 45)
            ],
        )
        writer.commit()

    statements: list[str] = []
    with LedgerRepository(path, trace_callback=statements.append) as repository:
        first = repository.list_locations()
        second = repository.list_locations(
            after_location_id=first.locations[-1].location.location_id,
        )
        past = repository.list_locations(after_location_id=10_000)
        last = repository.list_locations(
            matches=lambda location, label: location.volume_relative_path == f"Folder {LOCATION_PAGE_SIZE + 44}",
        )
        filtered = repository.list_locations(
            matches=lambda location, label: label == "Backup",
        )

    assert len(first.locations) == LOCATION_PAGE_SIZE and first.has_more
    assert len(second.locations) == 44 and not second.has_more
    assert past.locations == () and not past.has_more
    assert last.locations == second.locations[-1:] and not last.has_more
    assert len(filtered.locations) == LOCATION_PAGE_SIZE and filtered.has_more
    assert all(item.volume_label == "Backup" for item in filtered.locations)
    ids = [item.location.location_id for item in (*first.locations, *second.locations)]
    assert ids == list(range(1, LOCATION_PAGE_SIZE + 45))
    root, seventh = first.locations[0], first.locations[6]
    assert root.location.volume_relative_path == "" and root.location.mount_hint == "E:\\"
    assert root.volume_label == "Backup" and root.location.volume_id.serial == "AAAA"
    assert root.created_at == NOW and root.last_seen_at == NOW.replace(year=2027)
    assert seventh.location.mount_hint is None and seventh.volume_label is None
    assert seventh.location.volume_relative_path == "Folder 7"
    assert not any("inventory" in statement for statement in statements)
