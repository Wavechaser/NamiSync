"""Record unverified expected checksums for reviewed comparison pairs."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from contextlib import closing
from pathlib import Path

from namisync.core.evidence import Provenance
from namisync.core.integrity import matches_expected_stat
from namisync.core.models import EntryKind, FileStat, file_stat_fact
from namisync.core.scalars import file_index_128_to_text

from .claims import DatabaseClaim, claim_path
from .connections import validate_database_path
from .contracts import DatabaseConnectionOwner
from .repositories import InventoryPresence, InventorySnapshot
from .schema import ledger_instance_id
from .timestamps import encode_utc


class LedgerChanged(ValueError):
    """A different ledger now occupies the reviewed path."""


def _present_file(row: InventorySnapshot) -> bool:
    return (
        row.presence is InventoryPresence.PRESENT
        and row.entry_kind is EntryKind.FILE
        and row.observed is not None
    )


def has_current_checksum(row: InventorySnapshot) -> bool:
    return (
        _present_file(row)
        and row.attestation is not None
        and row.invalidation is None
        and matches_expected_stat(row.attestation.subject, row.observed)
    )


def can_donate(row: InventorySnapshot) -> bool:
    return has_current_checksum(row) and row.attestation.content.provenance is not Provenance.ADOPTED


def can_receive(row: InventorySnapshot) -> bool:
    return _present_file(row) and row.attestation is None


# Both lookups use the primary key. IS compares nullable facts (in particular
# absent file identities) exactly. The recipient supplies its own full stat.
_REVIEWED_FILE = """
    id = ? AND location_id = ? AND rel_path = ? AND rel_path_key = ?
    AND scope_token = ? AND presence = 'present'
    AND (entry_kind, observed_size, observed_mtime_ns, file_identity_volume_serial,
         file_identity_file_index, observed_nlink, observed_attributes, observed_created_ns)
        IS (?, ?, ?, ?, ?, ?, ?, ?)
"""
_ADOPT = f"""
    UPDATE inventory
       SET content_algorithm = ?, content_digest = ?, content_size = observed_size,
           hash_provenance = ?, content_observed_at = ?,
           attested_kind = entry_kind, attested_size = observed_size,
           attested_mtime_ns = observed_mtime_ns,
           attested_file_identity_volume_serial = file_identity_volume_serial,
           attested_file_identity_file_index = file_identity_file_index,
           attested_nlink = observed_nlink, attested_attributes = observed_attributes,
           attested_created_ns = observed_created_ns
     WHERE {_REVIEWED_FILE} AND content_algorithm IS NULL
       AND EXISTS (
           SELECT 1 FROM inventory
            WHERE {_REVIEWED_FILE} AND verification_invalidated_at IS NULL
              AND content_algorithm = ? AND content_digest = ? AND content_size = ?
              AND hash_provenance = ? AND content_observed_at = ? AND last_verified_at IS ?
              AND (attested_kind, attested_size, attested_mtime_ns,
                   attested_file_identity_volume_serial, attested_file_identity_file_index,
                   attested_nlink, attested_attributes, attested_created_ns)
                  IS (?, ?, ?, ?, ?, ?, ?, ?)
       )
"""


def _stat(stat: FileStat) -> tuple:
    kind, size, mtime, serial, index, links, attributes, created = file_stat_fact(stat)
    return (kind.value, size, mtime, serial, None if index is None else file_index_128_to_text(index),
            links, attributes, created)


def _file(row: InventorySnapshot) -> tuple:
    return (row.row_id, row.location_id, row.rel_path, row.rel_path_key, row.scope_token,
            *_stat(row.observed))


def _updates(pairs: Iterable[tuple[InventorySnapshot, InventorySnapshot]]) -> Iterable[tuple]:
    for donor, recipient in pairs:
        if not (can_donate(donor) and can_receive(recipient)
                and donor.rel_path_key == recipient.rel_path_key
                and donor.observed.size == recipient.observed.size):
            continue
        content = donor.attestation.content
        observed_at = encode_utc(content.observed_at)
        yield (
            content.algorithm, content.digest, Provenance.ADOPTED.value, observed_at,
            *_file(recipient), *_file(donor),
            content.algorithm, content.digest, content.size, content.provenance.value, observed_at,
            None if donor.last_verified_at is None else encode_utc(donor.last_verified_at),
            *_stat(donor.attestation.subject),
        )


def commit_adoption(
    path: str | Path,
    *,
    database: DatabaseConnectionOwner,
    claim: DatabaseClaim,
    ledger_instance: str,
    pairs: Iterable[tuple[InventorySnapshot, InventorySnapshot]],
    committing: Callable[[], None],
) -> int:
    """Apply only unchanged reviewed donor/recipient pairs, returning actual writes.

    Comparison owns planner equivalence. Exact observation checks on both sides
    preserve that decision, including a tolerated timestamp difference.
    """
    resolved = validate_database_path(path)
    if not claim.held or claim.exclusive or claim.path != claim_path(resolved):
        raise ValueError("Adoption requires the ledger's held shared claim.")
    with closing(database.open_writer(resolved)) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        if ledger_instance_id(connection) != ledger_instance:
            raise LedgerChanged("The ledger changed since the comparison.")
        adopted = connection.executemany(_ADOPT, _updates(pairs)).rowcount
        committing()
    return adopted
