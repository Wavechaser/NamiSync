"""Forget one ledger location: its review digest and its one delete transaction.

A forget removes everything the ledger holds about one location: its
inventory rows, the sync pairings (mappings) naming it, active or removed,
with their file correspondence, and the location row; the ledger's run rows
keep their other side with the forgotten reference cleared. The review and the
delete compute the same digest, so a delete happens only for exactly the
population the user reviewed in exactly the ledger instance it was reviewed
in. Location, mapping and inventory ids are never reused within one ledger
instance, and every restore mints a new instance, so the instance id in the
digest makes a token reviewed before a restore fail closed.
"""

from __future__ import annotations

import hashlib
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from namisync.core.models import VolumeId
from namisync.core.scalars import require_safe_int

from .claims import DatabaseClaim, require_exclusive_claim
from .connections import validate_database_path
from .contracts import DatabaseConnectionOwner
from .repositories import LocationSnapshot
from .schema import ledger_instance_id


# The digest's version tag; a change refuses every token printed before it.
FORGET_DIGEST_VERSION = b"namisync-forget-digest-v1"
# A token is the digest's first 32 lowercase hex digits (128 bits).
FORGET_TOKEN_LENGTH = 32

_LOCATION_SQL = """
    SELECT location.id, location.volume_relative_path,
           location.volume_relative_path_key, location.created_at,
           volume.serial, volume.fs_type, volume.device_id
      FROM locations AS location
      JOIN volumes AS volume ON volume.id = location.volume_id
     WHERE location.id = ?"""
_MAPPINGS_SQL = """
    SELECT * FROM mappings
     WHERE source_location_id = ?1 OR target_location_id = ?1
     ORDER BY id"""
_RUNS_SQL = """
    SELECT id FROM runs
     WHERE source_location_id = ?1 OR target_location_id = ?1
        OR mapping_id IN (
            SELECT id FROM mappings
             WHERE source_location_id = ?1 OR target_location_id = ?1
        )
     ORDER BY id"""
# Correspondence rows always join a mapping's own two locations (the table's
# triggers), so a location's pairs are exactly its mappings' pairs; the
# primary key, led by mapping_id, serves this count.
_PAIRS_SQL = """
    SELECT count(*) FROM mapping_correspondence
     WHERE mapping_id IN (
         SELECT id FROM mappings
          WHERE source_location_id = ?1 OR target_location_id = ?1
     )"""


class ForgetCheck(StrEnum):
    """What a forget's in-transaction check found."""

    FORGOTTEN = "forgotten"
    # The location is not in this ledger (never was, or already forgotten).
    UNKNOWN_LOCATION = "unknown-location"
    # The digest differs: the location's rows, pairings or runs changed since
    # review, or the ledger was replaced (restored or reset) meanwhile.
    CHANGED = "changed"


@dataclass(frozen=True, slots=True)
class LocationForgetReview:
    """One location's forget population and its token, from one read snapshot.

    ``inventory_rows`` are the location's rows; ``mappings`` and
    ``removed_mappings`` the active and soft-deleted pairings naming it;
    ``correspondence_pairs`` the file pairs those pairings hold, removed with
    them; ``run_rows`` the ledger runs whose reference to the location or its
    pairings is cleared, keeping their other side. ``token`` is the digest's
    first 32 hex digits.
    """

    ledger_instance_id: str
    location: LocationSnapshot
    created_at: str
    inventory_rows: int
    mappings: int
    removed_mappings: int
    correspondence_pairs: int
    run_rows: int
    token: str


@dataclass(frozen=True, slots=True)
class LocationForgetResult:
    check: ForgetCheck
    # The population deleted, as recomputed inside the delete transaction;
    # None unless ``check`` is FORGOTTEN.
    review: LocationForgetReview | None = None


@dataclass(frozen=True, slots=True)
class ForgetSubject:
    """A location's identity as forget names it: its row, and its path key."""

    location: LocationSnapshot
    volume_relative_path_key: str


def read_forget_subject(
    connection: sqlite3.Connection, location_id: int,
) -> ForgetSubject | None:
    """The location's identity, reading no inventory; None if the ledger lacks it."""

    require_safe_int(location_id, "location id")
    row = connection.execute(_LOCATION_SQL, (location_id,)).fetchone()
    if row is None:
        return None
    return ForgetSubject(
        LocationSnapshot(
            location_id=int(row["id"]),
            volume_id=VolumeId(row["serial"], row["fs_type"]),
            volume_relative_path=row["volume_relative_path"],
            mount_hint=row["device_id"],
        ),
        row["volume_relative_path_key"],
    )


def is_forget_token(value: object) -> bool:
    """Whether ``value`` has a forget token's form: 32 lowercase hex digits."""

    return (
        type(value) is str
        and len(value) == FORGET_TOKEN_LENGTH
        and not value.strip("0123456789abcdef")
    )


def review_location_forget(
    connection: sqlite3.Connection, location_id: int,
) -> LocationForgetReview | None:
    """The location's forget population and token, or None if the ledger lacks it.

    Reads in the caller's transaction (one snapshot) and streams every row
    into the digest, retaining none: the digest covers a version tag, the
    action, the ledger instance, the location's identity (volume serial and
    filesystem, path key, creation time), every column of every inventory row
    in id order, every column of each pairing naming the location (active and
    removed) in id order, the ids of the run rows to clear, and the
    correspondence pair count.
    """

    require_safe_int(location_id, "location id")
    location = connection.execute(_LOCATION_SQL, (location_id,)).fetchone()
    if location is None:
        return None
    instance = ledger_instance_id(connection)
    digest = hashlib.sha256()
    _section(digest, b"head", (
        FORGET_DIGEST_VERSION.decode("ascii"), "forget", instance, int(location["id"]),
        location["serial"], location["fs_type"], location["volume_relative_path_key"],
        location["created_at"],
    ))
    inventory_rows = 0
    for row in connection.execute(
        "SELECT * FROM inventory WHERE location_id = ? ORDER BY id", (location_id,),
    ):
        _section(digest, b"row", tuple(row))
        inventory_rows += 1
    mappings = removed_mappings = 0
    for row in connection.execute(_MAPPINGS_SQL, (location_id,)):
        _section(digest, b"map", tuple(row))
        if row["deleted_at"] is None:
            mappings += 1
        else:
            removed_mappings += 1
    run_rows = 0
    for row in connection.execute(_RUNS_SQL, (location_id,)):
        _section(digest, b"run", (int(row["id"]),))
        run_rows += 1
    pairs = int(connection.execute(_PAIRS_SQL, (location_id,)).fetchone()[0])
    _section(digest, b"end", (inventory_rows, mappings, removed_mappings, run_rows, pairs))
    return LocationForgetReview(
        ledger_instance_id=instance,
        location=LocationSnapshot(
            location_id=int(location["id"]),
            volume_id=VolumeId(location["serial"], location["fs_type"]),
            volume_relative_path=location["volume_relative_path"],
            mount_hint=location["device_id"],
        ),
        created_at=location["created_at"],
        inventory_rows=inventory_rows,
        mappings=mappings,
        removed_mappings=removed_mappings,
        correspondence_pairs=pairs,
        run_rows=run_rows,
        token=digest.hexdigest()[:FORGET_TOKEN_LENGTH],
    )


def commit_location_forget(
    path: str | Path,
    *,
    database: DatabaseConnectionOwner,
    claim: DatabaseClaim,
    location_id: int,
    token: str,
    committing: Callable[[], None],
) -> LocationForgetResult:
    """Delete exactly the reviewed population in one transaction, or nothing.

    Requires the ledger's held exclusive claim, so no admitted session or
    recorder in any process writes or keeps a run's ledger beside it. One
    ``BEGIN IMMEDIATE`` with foreign keys on re-reads the instance and the
    location and recomputes the digest; a different token refuses with
    nothing deleted. Otherwise it clears ``runs.mapping_id`` for the
    location's pairings and ``runs.source_location_id`` and
    ``runs.target_location_id`` equal to it (none cascades), deletes the
    pairings (their correspondence cascades), the inventory rows (any
    correspondence naming them cascades through the v6 indexes), then the
    location, and commits. A kill before the commit leaves the ledger whole.

    ``committing`` is called just before the commit. An error raised before
    it deleted nothing; one raised after it, such as an interrupt seen once
    SQLite returns, may follow a delete that committed.
    """

    require_safe_int(location_id, "location id")
    if not is_forget_token(token):
        raise ValueError("a forget token is 32 lowercase hex digits")
    resolved = validate_database_path(path)
    require_exclusive_claim(
        claim, resolved, "forget requires the ledger's held exclusive claim",
    )
    connection = database.open_writer(resolved)
    try:
        connection.execute("BEGIN IMMEDIATE")
        try:
            review = review_location_forget(connection, location_id)
            if review is None:
                connection.rollback()
                return LocationForgetResult(ForgetCheck.UNKNOWN_LOCATION)
            if review.token != token:
                connection.rollback()
                return LocationForgetResult(ForgetCheck.CHANGED)
            mapping_ids = "SELECT id FROM mappings WHERE source_location_id = ?1 OR target_location_id = ?1"
            connection.execute(
                f"UPDATE runs SET mapping_id = NULL WHERE mapping_id IN ({mapping_ids})",
                (location_id,),
            )
            connection.execute(
                "UPDATE runs SET source_location_id = NULL WHERE source_location_id = ?",
                (location_id,),
            )
            connection.execute(
                "UPDATE runs SET target_location_id = NULL WHERE target_location_id = ?",
                (location_id,),
            )
            connection.execute(
                "DELETE FROM mappings WHERE source_location_id = ?1 OR target_location_id = ?1",
                (location_id,),
            )
            connection.execute("DELETE FROM inventory WHERE location_id = ?", (location_id,))
            deleted = connection.execute(
                "DELETE FROM locations WHERE id = ?", (location_id,),
            ).rowcount
            if deleted != 1:
                raise sqlite3.IntegrityError("forget deleted no location row")
            committing()
            connection.commit()
        except BaseException:
            if connection.in_transaction:
                connection.rollback()
            raise
    finally:
        connection.close()
    return LocationForgetResult(ForgetCheck.FORGOTTEN, review)


def _section(digest, tag: bytes, values: tuple[object, ...]) -> None:
    # repr of a tuple of SQLite values (None, int, float, str, bytes) is a
    # Python literal, so it is injective; the tag and length frame each one.
    text = repr(values).encode("utf-8", "surrogatepass")
    digest.update(tag + len(text).to_bytes(8, "big") + text)
