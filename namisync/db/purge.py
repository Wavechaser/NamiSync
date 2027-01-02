"""Purge one location's acknowledged-missing rows: their review digest and one delete transaction.

A purge deletes exactly the inventory rows of one location that Inventory
shows as acknowledged missing (``presence = 'missing'`` with
``acknowledged_at`` set), and the file correspondence naming them, which
cascades through the v6 indexes. The location, its other rows and its sync
pairings stay. The review and the delete compute the same digest, framed as
forget's (``db.forget``), so a delete happens only for exactly the rows the
user reviewed in exactly the ledger instance they were reviewed in.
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
from .forget import FORGET_TOKEN_LENGTH, _LOCATION_SQL, _section, is_forget_token
from .repositories import INVENTORY_IN_SCOPE_SQL, LocationSnapshot
from .schema import ledger_instance_id


# The digest's version tag; a change refuses every token printed before it.
PURGE_DIGEST_VERSION = b"namisync-purge-digest-v1"
# A purge token has a forget token's form: 32 lowercase hex digits.
PURGE_TOKEN_LENGTH = FORGET_TOKEN_LENGTH
is_purge_token = is_forget_token

_ELIGIBLE = (
    f"location_id = ?1 AND presence = 'missing' AND acknowledged_at IS NOT NULL AND {INVENTORY_IN_SCOPE_SQL}"
)
_ELIGIBLE_IDS = f"SELECT id FROM inventory WHERE {_ELIGIBLE}"
_ROWS_SQL = f"""
    SELECT id, missing_since, acknowledged_at FROM inventory
     WHERE {_ELIGIBLE}
     ORDER BY id"""
# Every pair naming an eligible row on either side goes with it.
_PAIRS_SQL = f"""
    SELECT count(*) FROM mapping_correspondence
     WHERE source_inventory_id IN ({_ELIGIBLE_IDS})
        OR target_inventory_id IN ({_ELIGIBLE_IDS})"""
# Eligible rows that are a pair's source side: the planner's rename evidence.
_SOURCE_PAIRED_SQL = f"""
    SELECT count(DISTINCT source_inventory_id) FROM mapping_correspondence
     WHERE source_inventory_id IN ({_ELIGIBLE_IDS})"""


class PurgeCheck(StrEnum):
    """What a purge's in-transaction check found."""

    PURGED = "purged"
    # The location is not in this ledger (never was, or forgotten).
    UNKNOWN_LOCATION = "unknown-location"
    # The digest differs: an eligible row changed, appeared or went since
    # review, or the ledger was replaced (restored or reset) meanwhile.
    CHANGED = "changed"


@dataclass(frozen=True, slots=True)
class LocationPurgeReview:
    """One location's purge population and its token, from one read snapshot.

    ``rows`` are its acknowledged-missing rows; ``correspondence_pairs`` the
    file pairs naming them, removed with them; ``source_paired_rows`` those of
    the rows that are a pair's source side, whose pair a later sync would use
    to plan a rename as a move. ``token`` is the digest's first 32 hex digits.
    """

    ledger_instance_id: str
    location: LocationSnapshot
    rows: int
    correspondence_pairs: int
    source_paired_rows: int
    token: str


@dataclass(frozen=True, slots=True)
class LocationPurgeResult:
    check: PurgeCheck
    # The population deleted, as recomputed inside the delete transaction;
    # None unless ``check`` is PURGED.
    review: LocationPurgeReview | None = None


def review_location_purge(
    connection: sqlite3.Connection, location_id: int,
) -> LocationPurgeReview | None:
    """The location's purge population and token, or None if the ledger lacks it.

    Reads in the caller's transaction (one snapshot) and streams the rows
    into the digest, retaining none: a version tag, the action, the ledger
    instance and the location's identity as forget digests them, then
    ``(id, missing_since, acknowledged_at)`` of each eligible row in id
    order, then the counts (rows, correspondence pairs, source-paired rows).
    """

    require_safe_int(location_id, "location id")
    location = connection.execute(_LOCATION_SQL, (location_id,)).fetchone()
    if location is None:
        return None
    instance = ledger_instance_id(connection)
    digest = hashlib.sha256()
    _section(digest, b"head", (
        PURGE_DIGEST_VERSION.decode("ascii"), "purge", instance, int(location["id"]),
        location["serial"], location["fs_type"], location["volume_relative_path_key"],
        location["created_at"],
    ))
    rows = 0
    for row in connection.execute(_ROWS_SQL, (location_id,)):
        _section(digest, b"row", (int(row["id"]), row["missing_since"], row["acknowledged_at"]))
        rows += 1
    pairs = source_paired = 0
    if rows:
        pairs = int(connection.execute(_PAIRS_SQL, (location_id,)).fetchone()[0])
        source_paired = int(connection.execute(_SOURCE_PAIRED_SQL, (location_id,)).fetchone()[0])
    _section(digest, b"end", (rows, pairs, source_paired))
    return LocationPurgeReview(
        ledger_instance_id=instance,
        location=LocationSnapshot(
            location_id=int(location["id"]),
            volume_id=VolumeId(location["serial"], location["fs_type"]),
            volume_relative_path=location["volume_relative_path"],
            mount_hint=location["device_id"],
        ),
        rows=rows,
        correspondence_pairs=pairs,
        source_paired_rows=source_paired,
        token=digest.hexdigest()[:PURGE_TOKEN_LENGTH],
    )


def commit_location_purge(
    path: str | Path,
    *,
    database: DatabaseConnectionOwner,
    claim: DatabaseClaim,
    location_id: int,
    token: str,
    committing: Callable[[], None],
) -> LocationPurgeResult:
    """Delete exactly the reviewed rows in one transaction, or nothing.

    Requires the ledger's held exclusive claim, as forget does. One ``BEGIN
    IMMEDIATE`` with foreign keys on re-reads the instance and the location
    and recomputes the digest; a different token refuses with nothing
    deleted. Otherwise it deletes the location's acknowledged-missing rows
    (the correspondence naming them cascades) and commits. A kill before the
    commit leaves the ledger whole. ``committing`` is as forget's: an error
    raised before it deleted nothing, and one after it may follow a commit.
    """

    require_safe_int(location_id, "location id")
    if not is_purge_token(token):
        raise ValueError("a purge token is 32 lowercase hex digits")
    resolved = validate_database_path(path)
    require_exclusive_claim(
        claim, resolved, "purge requires the ledger's held exclusive claim",
    )
    connection = database.open_writer(resolved)
    try:
        connection.execute("BEGIN IMMEDIATE")
        try:
            review = review_location_purge(connection, location_id)
            if review is None:
                connection.rollback()
                return LocationPurgeResult(PurgeCheck.UNKNOWN_LOCATION)
            if review.token != token:
                connection.rollback()
                return LocationPurgeResult(PurgeCheck.CHANGED)
            deleted = connection.execute(
                f"DELETE FROM inventory WHERE {_ELIGIBLE}", (location_id,),
            ).rowcount
            if deleted != review.rows:
                raise sqlite3.IntegrityError("purge deleted other rows than it reviewed")
            committing()
            connection.commit()
        except BaseException:
            if connection.in_transaction:
                connection.rollback()
            raise
    finally:
        connection.close()
    return LocationPurgeResult(PurgeCheck.PURGED, review)
