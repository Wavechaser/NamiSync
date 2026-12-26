"""One transaction for the reviewed Inventory rows, without a file read."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
import sqlite3
from threading import Barrier

import pytest

from namisync.core.evidence import Provenance
from namisync.core.integrity import IntegrityMode, InventoryVerificationState
from namisync.db.adoption import (
    LedgerChanged, can_donate, can_receive, commit_adoption, has_current_checksum,
)
from namisync.db.claims import acquire_database_claim
from namisync.db.contracts import DatabaseConnectionOwner
from namisync.db.repositories import LedgerRepository
from namisync.db.schema import initialize_ledger


@pytest.fixture
def ledger(tmp_path: Path):
    path = initialize_ledger(tmp_path / "ledger.db")
    with closing(sqlite3.connect(path)) as connection, connection:
        stamp = "2026-12-26T00:00:00.000000Z"
        connection.execute(
            "INSERT INTO volumes(serial, fs_type, first_seen_at, last_seen_at) "
            "VALUES ('ABCD1234', 'NTFS', ?, ?)", (stamp, stamp),
        )
        for location, name in enumerate(("A", "B", "C"), 1):
            connection.execute(
                "INSERT INTO locations(volume_id, volume_relative_path, volume_relative_path_key, "
                "created_at, last_seen_at) VALUES (1, ?, ?, ?, ?)", (name, name, stamp, stamp),
            )
            for key in ("FILE", "OTHER"):
                connection.execute(
                    """INSERT INTO inventory(location_id, rel_path, rel_path_key, entry_kind,
                           presence, scope_token, observed_size, observed_mtime_ns, observed_nlink,
                           observed_attributes, observed_created_ns, file_identity_volume_serial,
                           file_identity_file_index)
                       VALUES (?, ?, ?, 'file', 'present', ?, 3, ?, 1, 0, ?, 'ABCD1234', ?)""",
                    (location, key.lower() if name == "B" else key, key, name * 32,
                     100 + location, location, str(2**100 + location * 10 + len(key))),
                )
            if name != "B":
                connection.execute(
                    """UPDATE inventory SET content_algorithm = 'xxh3_128', content_digest = ?,
                           content_size = 3, hash_provenance = 'verify', content_observed_at = ?,
                           last_verified_at = ?, attested_kind = 'file', attested_size = 3,
                           attested_mtime_ns = observed_mtime_ns, attested_nlink = 1,
                           attested_attributes = 0, attested_created_ns = observed_created_ns,
                           attested_file_identity_volume_serial = file_identity_volume_serial,
                           attested_file_identity_file_index = file_identity_file_index
                       WHERE location_id = ?""",
                    (name.encode() * 16, stamp, stamp, location),
                )
    with closing(DatabaseConnectionOwner(path, history=False)) as owner:
        with LedgerRepository(path, database=owner) as repository:
            yield owner, repository


def _commit(owner, instance, pairs, committing=lambda: None):
    with acquire_database_claim(owner.path, exclusive=False) as claim:
        return commit_adoption(owner.path, database=owner, claim=claim,
                               ledger_instance=instance, pairs=pairs, committing=committing)


def test_tolerated_mtime_and_case_use_the_recipients_exact_subject(ledger) -> None:
    owner, repository = ledger
    source = repository.get_inventory(1)
    target = repository.get_inventory(2)
    assert can_donate(source[0]) and can_receive(target[0])
    assert _commit(owner, repository.ledger_instance_id(), [(source[0], target[0])]) == 1

    assert repository.get_inventory(1) == source
    adopted, untouched = repository.get_inventory(2)
    assert untouched == target[1]
    assert adopted.attestation.subject == target[0].observed != source[0].observed
    assert adopted.attestation.content.digest == source[0].attestation.content.digest
    assert adopted.attestation.content.observed_at == source[0].attestation.content.observed_at
    assert adopted.attestation.content.provenance is Provenance.ADOPTED
    assert adopted.last_verified_at is None
    assert adopted.verification_state is InventoryVerificationState.UNVERIFIED
    assert has_current_checksum(adopted)
    assert not can_donate(adopted) and not can_receive(adopted)
    assert repository.get_integrity_candidates(2, IntegrityMode.BASELINE) == (untouched,)
    assert repository.get_integrity_candidates(2, IntegrityMode.VERIFY) == (adopted, untouched)


@pytest.mark.parametrize(("location", "change"), [
    (1, "scope_token = 'sync'"),
    (2, "scope_token = 'scan'"),
    (1, "rel_path = 'File'"),
    (2, "observed_mtime_ns = observed_mtime_ns + 1"),
    (1, "observed_created_ns = NULL"),
    (2, "file_identity_file_index = '7'"),
    (2, "presence = 'missing'"),
    (1, "content_digest = zeroblob(16)"),
    (1, "content_observed_at = '2026-12-26T00:01:00.000000Z'"),
    (1, "attested_nlink = 2"),
    (1, "verification_invalidated_reason = 'hash-mismatch', "
        "verification_invalidated_at = '2026-12-26T00:01:00.000000Z'"),
])
def test_changed_pair_skipped_without_losing_unchanged_pair(ledger, location, change) -> None:
    owner, repository = ledger
    pairs = tuple(zip(repository.get_inventory(1), repository.get_inventory(2), strict=True))
    with closing(owner.open_writer(owner.path)) as writer:
        writer.execute(f"UPDATE inventory SET {change} WHERE location_id = ? AND rel_path_key = 'FILE'",
                       (location,))
    assert _commit(owner, repository.ledger_instance_id(), pairs) == 1
    changed, stable = repository.get_inventory(2)
    assert changed.attestation is None
    assert stable.attestation.content.provenance is Provenance.ADOPTED


def test_refusal_and_interrupted_transaction_leave_both_recipients_empty(ledger) -> None:
    owner, repository = ledger
    target = repository.get_inventory(2)
    pairs = tuple(zip(repository.get_inventory(1), target, strict=True))
    with pytest.raises(LedgerChanged):
        _commit(owner, "0" * 32, pairs)

    def interrupt():
        raise InterruptedError

    with pytest.raises(InterruptedError):
        _commit(owner, repository.ledger_instance_id(), pairs, interrupt)
    assert repository.get_inventory(2) == target


def test_competing_confirmations_only_one_donor_wins(ledger) -> None:
    owner, repository = ledger
    instance = repository.ledger_instance_id()
    recipient = repository.get_inventory(2)[0]
    barrier = Barrier(2, timeout=10)

    def compete(donor):
        with acquire_database_claim(owner.path, exclusive=False) as claim:
            barrier.wait()
            return commit_adoption(owner.path, database=owner, claim=claim,
                                   ledger_instance=instance, pairs=[(donor, recipient)],
                                   committing=lambda: None)

    donors = [repository.get_inventory(side)[0] for side in (1, 3)]
    with ThreadPoolExecutor(2) as workers:
        results = list(workers.map(compete, donors))
    assert sorted(results) == [0, 1]
    winner = donors[results.index(1)]
    adopted = repository.get_inventory(2)[0]
    assert adopted.attestation.content.digest == winner.attestation.content.digest
