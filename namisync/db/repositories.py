"""Typed read-only snapshots over the main ledger."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Callable, Iterable, Iterator

from namisync.core.evidence import (
    Attestation,
    ContentEvidence,
    Outcome,
    Provenance,
    RecordingStatus,
)
from namisync.core.integrity import (
    INTEGRITY_CANDIDATE_ROW_LIMIT,
    IntegrityCandidateLimitError,
    IntegrityCandidateLimitExceeded,
    IntegrityMode,
    InventoryVerificationState,
    VerificationInvalidation,
    VerificationInvalidationReason,
)
from namisync.core.models import (
    SYNC_TRASH_KEY,
    EntryKind,
    FileIdentity,
    FileStat,
    MetadataSnapshot,
    VolumeId,
)
from namisync.core.pathing import normalize_relative_path
from namisync.core.planning import COPY_LIKE_KINDS, MappingPair, MappingSnapshot
from namisync.core.review import (
    MAX_PLAN_REVIEW_ROWS,
    exceeds_population_wall,
)
from namisync.core.scalars import (
    MAX_SIGNED_64,
    file_index_128_from_text,
    file_index_128_to_text,
    require_safe_int,
    scalar_64_from_text,
)

from .connections import (
    DEFAULT_BUSY_TIMEOUT_MS,
    QUERY_SUBJECT_BATCH_SIZE,
    connect_ledger_reader,
    validate_database_path,
)
from .contracts import DatabaseConnectionOwner, require_database_file_contract
from .history import MAX_HISTORY_PAGE_SIZE
from .schema import ledger_instance_id, validate_ledger_reader_contract
from .timestamps import decode_utc, encode_utc

# Locations one lineage read may look up for display: a History page's most.
MAX_LINEAGE_LOCATIONS = MAX_HISTORY_PAGE_SIZE


def _display_location(row: sqlite3.Row) -> LocationSnapshot | None:
    try:
        return LocationSnapshot(
            location_id=int(row["id"]),
            volume_id=VolumeId(row["serial"], row["fs_type"]),
            volume_relative_path=row["volume_relative_path"],
            mount_hint=row["device_id"],
        )
    except (TypeError, ValueError):
        return None


class InventoryPresence(StrEnum):
    PRESENT = "present"
    MISSING = "missing"
    UNSUPPORTED = "unsupported"


INVENTORY_POPULATION_ROW_LIMIT = MAX_PLAN_REVIEW_ROWS
# The most rows one inventory page reads, whatever its caller asks for.
INVENTORY_PAGE_ROW_LIMIT = 10_000
# The locations one page of the ledger's location listing holds.
LOCATION_PAGE_SIZE = 256
RECENT_SYNC_ACTIVITY_LIMIT = 5

# Older scans could enter nested trash or start a subtree inside root trash.
# Apply the scan boundary before any page or population limit.
INVENTORY_IN_SCOPE_SQL = rf"""(
    rel_path_key <> '{SYNC_TRASH_KEY}'
    AND rel_path_key NOT GLOB '{SYNC_TRASH_KEY}\*'
    AND instr(rel_path_key, '\{SYNC_TRASH_KEY}\') = 0
    AND (entry_kind <> 'directory' OR rel_path_key NOT GLOB '*\{SYNC_TRASH_KEY}')
)"""

# One inventory row's verification state, from the columns
# ``InventorySnapshot.verification_state`` reads and in its order: a row that
# is not present, has no complete observation or has no baseline is
# unverified; a hash mismatch is mismatched; a baseline stat that disagrees
# with the observation, or any other invalidation, is modified; a baseline
# never verified is unverified. tests/database proves the two agree on every
# combination of those columns.
INVENTORY_VERIFICATION_STATE_SQL = """CASE
    WHEN presence <> 'present'
      OR observed_size IS NULL
      OR observed_mtime_ns IS NULL
      OR content_algorithm IS NULL
        THEN 'unverified'
    WHEN verification_invalidated_at IS NOT NULL
     AND verification_invalidated_reason = 'hash-mismatch'
        THEN 'mismatched'
    WHEN attested_kind IS NOT entry_kind
      OR attested_size IS NOT observed_size
      OR attested_mtime_ns IS NOT observed_mtime_ns
      OR (
          attested_file_identity_volume_serial IS NOT NULL
          AND (
              attested_file_identity_volume_serial IS NOT file_identity_volume_serial
              OR attested_file_identity_file_index IS NOT file_identity_file_index
          )
      )
      OR verification_invalidated_at IS NOT NULL
        THEN 'modified'
    WHEN last_verified_at IS NULL
        THEN 'unverified'
    ELSE 'verified'
END"""
EXECUTION_EVIDENCE_SUBJECT_LIMIT = 256


class InventoryCursorError(ValueError):
    """An inventory page cursor that is not a row of the location read."""


class InventoryPopulationLimitError(ValueError):
    """Raised before a general inventory read retains its first excess row."""

    def __init__(self) -> None:
        super().__init__("inventory population exceeds the review row limit")


class ExecutionEvidenceSubjectLimitError(ValueError):
    """Raised before an execution-evidence read starts SQL work."""

    def __init__(self) -> None:
        super().__init__("execution evidence subjects exceed the 256-item limit")


@dataclass(frozen=True, slots=True)
class ExecutionEvidenceKey:
    operation_token: str
    target_path_key: str

    def __post_init__(self) -> None:
        if type(self.operation_token) is not str or not self.operation_token:
            raise ValueError("execution evidence operation token is required")
        if type(self.target_path_key) is not str:
            raise TypeError("execution evidence target key must be text")
        if normalize_relative_path(self.target_path_key) != self.target_path_key:
            raise ValueError("execution evidence target key must be canonical")


@dataclass(frozen=True, slots=True)
class LedgerCut:
    """History runs of ``instance_id`` that started before ``cut_at`` belong here."""

    instance_id: str
    cut_at: datetime


@dataclass(frozen=True, slots=True)
class LedgerLineage:
    """The ledger's instance and the backup cuts of its ancestors, one snapshot."""

    instance_id: str
    cuts: tuple[LedgerCut, ...]


@dataclass(frozen=True, slots=True)
class ExecutionEvidenceRunFact:
    run_token: str
    activity_kind: str
    target_location_id: int | None


@dataclass(frozen=True, slots=True)
class ExecutionEvidenceReceiptFact:
    operation_token: str
    kind: str
    target_path_key: str
    outcome: str


@dataclass(frozen=True, slots=True)
class ExecutionEvidenceSnapshot:
    run: ExecutionEvidenceRunFact | None
    receipts: tuple[ExecutionEvidenceReceiptFact, ...]
    inventory: tuple[InventorySnapshot, ...]


@dataclass(frozen=True, slots=True)
class LedgerRunRecord:
    """What the ledger recorded of one sync run, in one snapshot.

    ``target_location_id`` is the location the run wrote (None if the ledger
    did not record it). ``copied_count`` counts its recorded successful
    ``COPY_LIKE_KINDS`` operations; it is the run's whole count only when
    the run is ``finished`` with ``recording_ok``.
    """

    target_location_id: int | None
    finished: bool
    recording_ok: bool
    copied_count: int


@dataclass(frozen=True, slots=True)
class InventorySnapshot:
    row_id: str
    location_id: int
    rel_path: str
    rel_path_key: str
    entry_kind: EntryKind | None
    presence: InventoryPresence
    observed: FileStat | None
    attestation: Attestation | None
    last_observed_at: datetime | None
    last_verified_at: datetime | None
    scope_token: str
    missing_since: datetime | None
    acknowledged_at: datetime | None
    reappeared_at: datetime | None
    unsupported_reason: str | None
    hardlink_group: str | None
    invalidation: VerificationInvalidation | None = None
    observed_attributes: int | None = None
    observed_size: int | None = None

    @property
    def verification_state(self) -> InventoryVerificationState:
        if (
            self.presence is not InventoryPresence.PRESENT
            or self.observed is None
            or self.attestation is None
        ):
            return InventoryVerificationState.UNVERIFIED
        if (
            self.invalidation is not None
            and self.invalidation.reason
            is VerificationInvalidationReason.HASH_MISMATCH
        ):
            return InventoryVerificationState.MISMATCHED
        baseline = self.attestation.subject
        observed = self.observed
        if (
            baseline.kind is not observed.kind
            or baseline.size != observed.size
            or baseline.mtime_ns != observed.mtime_ns
            or (
                baseline.file_identity is not None
                and baseline.file_identity != observed.file_identity
            )
        ):
            return InventoryVerificationState.MODIFIED
        if self.invalidation is not None:
            return InventoryVerificationState.MODIFIED
        if self.last_verified_at is None:
            return InventoryVerificationState.UNVERIFIED
        return InventoryVerificationState.VERIFIED


@dataclass(frozen=True, slots=True)
class InventoryPage:
    """One page of a location's rows in path-key order, read in one snapshot."""

    location: LocationSnapshot
    rows: tuple[InventorySnapshot, ...]
    has_more: bool


@dataclass(frozen=True, slots=True)
class MappingLookup:
    mapping_id: int
    source_location_id: int
    target_location_id: int
    snapshot: MappingSnapshot


@dataclass(frozen=True, slots=True)
class LocationSnapshot:
    location_id: int
    volume_id: VolumeId
    volume_relative_path: str
    mount_hint: str | None


@dataclass(frozen=True, slots=True)
class RecentLocationSnapshot:
    location: LocationSnapshot
    started_at: datetime


@dataclass(frozen=True, slots=True)
class RecentPairSnapshot:
    mapping_id: int
    source: LocationSnapshot
    target: LocationSnapshot
    started_at: datetime


@dataclass(frozen=True, slots=True)
class RecentSyncActivitySnapshot:
    sources: tuple[RecentLocationSnapshot, ...]
    targets: tuple[RecentLocationSnapshot, ...]
    pairs: tuple[RecentPairSnapshot, ...]
    instance_id: str  # the ledger instance these location ids belong to


@dataclass(frozen=True, slots=True)
class LedgerLocationSnapshot:
    """One location the ledger holds: when it was first and last recorded."""

    location: LocationSnapshot
    volume_label: str | None
    created_at: datetime
    last_seen_at: datetime


@dataclass(frozen=True, slots=True)
class LedgerLocationPage:
    """One page of the ledger's locations by id; ``has_more`` when more follow."""

    locations: tuple[LedgerLocationSnapshot, ...]
    has_more: bool


@dataclass(frozen=True, slots=True)
class LocationCounts:
    """One location's inventory rows by Inventory's states, and its mappings.

    ``verified``, ``unverified``, ``modified`` and ``mismatched`` partition
    ``total`` by ``InventorySnapshot.verification_state``. ``missing`` counts
    the missing rows not acknowledged and ``acknowledged`` the acknowledged
    ones (purge's population); like Inventory's facets they overlap the
    states (a missing row is unverified). ``mappings`` counts the active
    mappings naming the location as source or target, and
    ``removed_mappings`` the soft-deleted ones (``deleted_at`` set).
    """

    location_id: int
    total: int
    verified: int
    unverified: int
    modified: int
    mismatched: int
    missing: int
    acknowledged: int
    mappings: int
    removed_mappings: int


_RECENT_LOCATION_SQL = """
    SELECT location.id AS {role}_location_id,
           location.volume_relative_path AS {role}_relative_path,
           volume.serial AS {role}_serial,
           volume.fs_type AS {role}_fs_type,
           volume.device_id AS {role}_mount_hint,
           max(run.started_at) AS recent_started_at
      FROM runs AS run
      JOIN mappings AS mapping
        ON mapping.id = run.mapping_id
       AND mapping.deleted_at IS NULL
       AND mapping.source_location_id = run.source_location_id
       AND mapping.target_location_id = run.target_location_id
      JOIN locations AS location
        ON location.id = run.{role}_location_id
      JOIN volumes AS volume ON volume.id = location.volume_id
     WHERE run.activity_kind = 'sync'
     GROUP BY location.id
     ORDER BY recent_started_at DESC, location.id ASC
     LIMIT ?
"""

_RECENT_PAIR_SQL = """
    SELECT mapping.id AS mapping_id,
           source.id AS source_location_id,
           source.volume_relative_path AS source_relative_path,
           source_volume.serial AS source_serial,
           source_volume.fs_type AS source_fs_type,
           source_volume.device_id AS source_mount_hint,
           target.id AS target_location_id,
           target.volume_relative_path AS target_relative_path,
           target_volume.serial AS target_serial,
           target_volume.fs_type AS target_fs_type,
           target_volume.device_id AS target_mount_hint,
           max(run.started_at) AS recent_started_at
      FROM runs AS run
      JOIN mappings AS mapping
        ON mapping.id = run.mapping_id
       AND mapping.deleted_at IS NULL
       AND mapping.source_location_id = run.source_location_id
       AND mapping.target_location_id = run.target_location_id
      JOIN locations AS source ON source.id = mapping.source_location_id
      JOIN volumes AS source_volume ON source_volume.id = source.volume_id
      JOIN locations AS target ON target.id = mapping.target_location_id
      JOIN volumes AS target_volume ON target_volume.id = target.volume_id
     WHERE run.activity_kind = 'sync'
     GROUP BY mapping.id
     ORDER BY recent_started_at DESC, mapping.id ASC
     LIMIT ?
"""


def _recent_location(row: sqlite3.Row, role: str) -> LocationSnapshot:
    return LocationSnapshot(
        location_id=int(row[f"{role}_location_id"]),
        volume_id=VolumeId(
            row[f"{role}_serial"],
            row[f"{role}_fs_type"],
        ),
        volume_relative_path=row[f"{role}_relative_path"],
        mount_hint=row[f"{role}_mount_hint"],
    )


class _InventoryScalars:
    """Keep just the last value per repeated column in this read batch."""

    def __init__(self) -> None:
        self._text: dict[str, str] = {}
        self._times: dict[str, datetime] = {}

    def text(self, column: str, value: str) -> str:
        if self._text.get(column) != value:
            self._text[column] = value
        return self._text[column]

    def serial(self, value: str | None) -> str | None:
        return None if value is None else self.text("volume_serial", value)

    def time(self, column: str, raw: str) -> datetime:
        value = decode_utc(raw)
        if self._times.get(column) != value:
            self._times[column] = value
        return self._times[column]

    def optional_time(self, row: sqlite3.Row, column: str) -> datetime | None:
        raw = row[column]
        return None if raw is None else self.time(column, raw)


def _identity(serial: str | None, index: str | None) -> FileIdentity | None:
    if (serial is None) != (index is None):
        raise ValueError("stored file identity columns disagree")
    if serial is None:
        return None
    assert index is not None
    return FileIdentity(serial, file_index_128_from_text(index))


def _identity_query_values(
    identities: Iterable[FileIdentity],
) -> tuple[tuple[str, str], ...]:
    values: set[FileIdentity] = set()
    for occurrence, identity in enumerate(identities):
        if exceeds_population_wall(
            occurrence + 1,
            limit=INVENTORY_POPULATION_ROW_LIMIT,
            field_name="inventory identity occurrences",
        ):
            raise InventoryPopulationLimitError()
        values.add(identity)
    ordered = list(values)
    del values
    ordered.sort()
    return tuple(
        (identity.volume_serial, file_index_128_to_text(identity.file_index))
        for identity in ordered
    )


def _bounded_normalized_path_keys(
    paths: Iterable[str],
    *,
    limit: int,
    limit_error: Callable[[], ValueError],
    checkpoint: Callable[[], None] | None = None,
) -> tuple[str, ...]:
    keys: set[str] = set()
    for occurrence, path in enumerate(paths):
        if checkpoint is not None and occurrence % QUERY_SUBJECT_BATCH_SIZE == 0:
            checkpoint()
        if exceeds_population_wall(
            occurrence + 1,
            limit=limit,
            field_name="inventory path occurrences",
        ):
            raise limit_error()
        keys.add(normalize_relative_path(path))
    ordered = list(keys)
    del keys
    ordered.sort()
    return tuple(ordered)


def _mapping_pair(row: sqlite3.Row) -> MappingPair:
    return MappingPair(
        source_rel_path_key=normalize_relative_path(row["source_rel_path_key"]),
        target_rel_path=row["target_rel_path"],
        target_rel_path_key=normalize_relative_path(row["target_rel_path_key"]),
        source_identity=FileIdentity(
            row["source_identity_volume_serial"],
            file_index_128_from_text(row["source_identity_file_index"]),
        ),
        target_identity=_identity(
            row["target_identity_volume_serial"],
            row["target_identity_file_index"],
        ),
    )


def _observed_stat(row: sqlite3.Row, scalars: _InventoryScalars) -> FileStat | None:
    if row["presence"] == InventoryPresence.UNSUPPORTED.value:
        return None
    if row["observed_size"] is None or row["observed_mtime_ns"] is None:
        return None
    return FileStat(
        EntryKind(row["entry_kind"]),
        int(row["observed_size"]),
        int(row["observed_mtime_ns"]),
        _identity(
            scalars.serial(row["file_identity_volume_serial"]),
            row["file_identity_file_index"],
        ),
        int(row["observed_nlink"]),
        MetadataSnapshot(
            int(row["observed_attributes"]), row["observed_created_ns"]
        ),
    )


def _attestation(
    row: sqlite3.Row, observed: FileStat | None, scalars: _InventoryScalars,
) -> Attestation | None:
    if row["content_algorithm"] is None:
        return None
    subject = FileStat(
        EntryKind(row["attested_kind"]),
        int(row["attested_size"]),
        int(row["attested_mtime_ns"]),
        _identity(
            scalars.serial(row["attested_file_identity_volume_serial"]),
            row["attested_file_identity_file_index"],
        ),
        int(row["attested_nlink"]),
        MetadataSnapshot(
            int(row["attested_attributes"]), row["attested_created_ns"]
        ),
    )
    content = ContentEvidence(
        scalars.text("content_algorithm", str(row["content_algorithm"])),
        bytes(row["content_digest"]),
        int(row["content_size"]),
        Provenance(row["hash_provenance"]),
        scalars.time("content_observed_at", row["content_observed_at"]),
    )
    # Verification ignores some metadata. Sharing requires the entire stat.
    if observed is not None and subject == observed:
        subject = observed
    return Attestation(content, subject)


def _inventory_snapshot(
    row: sqlite3.Row, scalars: _InventoryScalars | None = None,
) -> InventorySnapshot:
    if scalars is None:
        scalars = _InventoryScalars()
    kind = None if row["entry_kind"] == "unsupported" else EntryKind(row["entry_kind"])
    return InventorySnapshot(
        row_id=str(row["id"]),
        location_id=int(row["location_id"]),
        rel_path=str(row["rel_path"]),
        rel_path_key=str(row["rel_path_key"]),
        entry_kind=kind,
        presence=InventoryPresence(row["presence"]),
        observed=(observed := _observed_stat(row, scalars)),
        attestation=_attestation(row, observed, scalars),
        last_observed_at=scalars.optional_time(row, "last_observed_at"),
        last_verified_at=scalars.optional_time(row, "last_verified_at"),
        scope_token=scalars.text("scope_token", str(row["scope_token"])),
        missing_since=scalars.optional_time(row, "missing_since"),
        acknowledged_at=scalars.optional_time(row, "acknowledged_at"),
        reappeared_at=scalars.optional_time(row, "reappeared_at"),
        unsupported_reason=row["unsupported_reason"],
        hardlink_group=row["hardlink_group"],
        observed_attributes=row["observed_attributes"],
        observed_size=row["observed_size"],
        invalidation=(
            None
            if row["verification_invalidated_at"] is None
            else VerificationInvalidation(
                scalars.time(
                    "verification_invalidated_at", row["verification_invalidated_at"]
                ),
                VerificationInvalidationReason(
                    row["verification_invalidated_reason"]
                ),
            )
        ),
    )


def _integrity_row_limit_error() -> IntegrityCandidateLimitError:
    return IntegrityCandidateLimitError(IntegrityCandidateLimitExceeded.rows())


def _append_inventory_snapshots(
    snapshots: list[InventorySnapshot],
    rows: Iterable[sqlite3.Row],
) -> None:
    scalars = _InventoryScalars()
    for row in rows:
        if exceeds_population_wall(
            len(snapshots) + 1,
            limit=INVENTORY_POPULATION_ROW_LIMIT,
            field_name="inventory returned rows",
        ):
            raise InventoryPopulationLimitError()
        snapshots.append(_inventory_snapshot(row, scalars))


def _key_scope_clauses(path_key: str) -> list[tuple[str, tuple[str, ...]]]:
    """A path key, then every key under it, as two key ranges in key order.

    A key under ``k`` starts ``k\\``, and ``]`` follows ``\\``, so the keys
    from ``k\\`` up to ``k]`` are exactly those; siblings such as ``k.txt``
    fall outside both ranges.
    """

    return [
        ("rel_path_key = ?", (path_key,)),
        ("rel_path_key >= ? AND rel_path_key < ?", (path_key + "\\", path_key + "]")),
    ]


def _bounded_integrity_path_keys(paths: Iterable[str]) -> tuple[str, ...]:
    return _bounded_normalized_path_keys(
        paths,
        limit=INTEGRITY_CANDIDATE_ROW_LIMIT,
        limit_error=_integrity_row_limit_error,
    )


def _bounded_integrity_row_ids(row_ids: Iterable[str]) -> tuple[str, ...]:
    requested: dict[str, None] = {}
    for occurrence, row_id in enumerate(row_ids):
        if exceeds_population_wall(
            occurrence + 1,
            limit=INTEGRITY_CANDIDATE_ROW_LIMIT,
            field_name="integrity row-id occurrences",
        ):
            raise _integrity_row_limit_error()
        if not scalar_64_from_text(row_id, "integrity inventory row id"):
            raise ValueError("integrity inventory row id must be positive")
        if row_id in requested:
            raise ValueError("integrity inventory row ids must be unique")
        requested[row_id] = None
    return tuple(requested)


def _integrity_eligibility_sql(mode: IntegrityMode) -> str:
    if mode is IntegrityMode.BASELINE:
        return "content_algorithm IS NULL"
    return "1"


def _append_integrity_candidates(
    candidates: list[InventorySnapshot],
    rows: Iterable[sqlite3.Row],
) -> None:
    scalars = _InventoryScalars()
    for row in rows:
        if exceeds_population_wall(
            len(candidates) + 1,
            limit=INTEGRITY_CANDIDATE_ROW_LIMIT,
            field_name="integrity returned rows",
        ):
            raise _integrity_row_limit_error()
        candidates.append(_inventory_snapshot(row, scalars))


class LedgerRepository:
    """Read-only ledger queries with bounded path selection batches."""

    def __init__(
        self,
        path: str | Path,
        *,
        busy_timeout_ms: int = DEFAULT_BUSY_TIMEOUT_MS,
        trace_callback: Callable[[str], None] | None = None,
        database: DatabaseConnectionOwner | None = None,
    ) -> None:
        self.path = validate_database_path(path)
        if database is None:
            require_database_file_contract(self.path, history=False)
        else:
            database.require_role(self.path, history=False)
        connect = connect_ledger_reader if database is None else database.open_reader
        self._connection = connect(
            self.path, busy_timeout_ms=busy_timeout_ms
        )
        try:
            validate_ledger_reader_contract(self._connection)
        except BaseException:
            self._connection.close()
            raise
        if trace_callback is not None:
            self._connection.set_trace_callback(trace_callback)

    def ledger_instance_id(self) -> str:
        """The admitted ledger's canonical instance id."""

        return ledger_instance_id(self._connection)

    def ledger_lineage(self) -> LedgerLineage:
        """The instance id and its ancestors' backup cuts in one read snapshot."""

        self._connection.execute("BEGIN")
        try:
            return self._lineage()
        finally:
            self._connection.rollback()

    def ledger_lineage_with_locations(
        self, location_ids: Iterable[int],
    ) -> tuple[LedgerLineage, dict[int, LocationSnapshot | None]]:
        """The lineage and these locations, for display, in one read snapshot.

        At most ``MAX_LINEAGE_LOCATIONS`` distinct ids, one bounded query; an
        id the ledger does not hold is absent from the result, and one whose
        row does not decode maps to None without failing the others.
        """

        ids = tuple(sorted(set(location_ids)))
        if len(ids) > MAX_LINEAGE_LOCATIONS or any(
            type(value) is not int or not 0 < value <= MAX_SIGNED_64 for value in ids
        ):
            raise ValueError("lineage locations require at most 256 positive ledger ids")
        self._connection.execute("BEGIN")
        try:
            lineage = self._lineage()
            rows = () if not ids else self._connection.execute(
                f"""SELECT location.id, location.volume_relative_path,
                           volume.serial, volume.fs_type, volume.device_id
                      FROM locations AS location
                      JOIN volumes AS volume ON volume.id = location.volume_id
                     WHERE location.id IN ({", ".join("?" * len(ids))})""",
                ids,
            ).fetchall()
        finally:
            self._connection.rollback()
        return lineage, {int(row["id"]): _display_location(row) for row in rows}

    def _lineage(self) -> LedgerLineage:
        instance_id = ledger_instance_id(self._connection)
        cuts = tuple(
            LedgerCut(str(row[0]), decode_utc(row[1]))
            for row in self._connection.execute(
                "SELECT instance_id, at FROM ledger_lineage "
                "WHERE kind = 'backup-cut' ORDER BY at, id"
            )
        )
        return LedgerLineage(instance_id, cuts)

    def get_inventory(
        self,
        location_id: int,
        path_keys: Iterable[str] | None = None,
        *,
        checkpoint: Callable[[], None] | None = None,
    ) -> tuple[InventorySnapshot, ...]:
        """For path selections, poll between batches without splitting the snapshot."""
        snapshots: list[InventorySnapshot] = []
        if path_keys is None:
            cursor = self._connection.execute(
                f"""SELECT * FROM inventory
                     WHERE location_id = ? AND {INVENTORY_IN_SCOPE_SQL}
                     ORDER BY rel_path_key, id
                     LIMIT ?""",
                (location_id, INVENTORY_POPULATION_ROW_LIMIT + 1),
            )
            _append_inventory_snapshots(snapshots, cursor)
        else:
            keys = _bounded_normalized_path_keys(
                path_keys,
                limit=INVENTORY_POPULATION_ROW_LIMIT,
                limit_error=InventoryPopulationLimitError,
                checkpoint=checkpoint,
            )
            if keys:
                self._connection.execute("BEGIN")
                try:
                    for start in range(0, len(keys), QUERY_SUBJECT_BATCH_SIZE):
                        if checkpoint is not None:
                            checkpoint()
                        chunk = keys[start : start + QUERY_SUBJECT_BATCH_SIZE]
                        placeholders = ",".join("?" for _ in chunk)
                        cursor = self._connection.execute(
                            f"""SELECT * FROM inventory
                                  WHERE location_id = ?
                                    AND rel_path_key IN ({placeholders})
                                    AND {INVENTORY_IN_SCOPE_SQL}
                                  ORDER BY rel_path_key, id
                                  LIMIT ?""",
                            (
                                location_id,
                                *chunk,
                                INVENTORY_POPULATION_ROW_LIMIT + 1,
                            ),
                        )
                        _append_inventory_snapshots(snapshots, cursor)
                finally:
                    self._connection.rollback()
            del keys
        return tuple(snapshots)

    def read_execution_evidence(
        self,
        run_token: str,
        subjects: tuple[ExecutionEvidenceKey, ...],
    ) -> ExecutionEvidenceSnapshot:
        """Read one bounded operation window and current target evidence atomically."""

        if type(run_token) is not str or not run_token:
            raise ValueError("execution evidence run token is required")
        if type(subjects) is not tuple:
            raise TypeError("execution evidence subjects must be an exact tuple")
        if len(subjects) > EXECUTION_EVIDENCE_SUBJECT_LIMIT:
            raise ExecutionEvidenceSubjectLimitError()
        for subject in subjects:
            if type(subject) is not ExecutionEvidenceKey:
                raise TypeError("execution evidence subject has the wrong type")
        if not subjects:
            return ExecutionEvidenceSnapshot(None, (), ())

        operation_tokens = tuple(dict.fromkeys(
            subject.operation_token for subject in subjects
        ))
        target_keys = tuple(sorted({subject.target_path_key for subject in subjects}))
        self._connection.execute("BEGIN")
        try:
            run_row = self._connection.execute(
                """SELECT id, run_token, activity_kind, target_location_id
                     FROM runs
                    WHERE run_token = ?""",
                (run_token,),
            ).fetchone()
            if run_row is None:
                return ExecutionEvidenceSnapshot(None, (), ())

            run_id = int(run_row["id"])
            target_location_id = (
                None
                if run_row["target_location_id"] is None
                else int(run_row["target_location_id"])
            )
            operation_placeholders = ",".join("?" for _ in operation_tokens)
            receipt_rows = self._connection.execute(
                f"""SELECT op_token, kind, target_rel_path, outcome
                       FROM operations
                      WHERE run_id = ?
                        AND op_token IN ({operation_placeholders})
                      ORDER BY id""",
                (run_id, *operation_tokens),
            ).fetchall()

            inventory: tuple[InventorySnapshot, ...] = ()
            if target_location_id is not None:
                target_placeholders = ",".join("?" for _ in target_keys)
                scalars = _InventoryScalars()
                inventory = tuple(
                    _inventory_snapshot(row, scalars)
                    for row in self._connection.execute(
                        f"""SELECT * FROM inventory
                              WHERE location_id = ?
                                AND rel_path_key IN ({target_placeholders})
                                AND {INVENTORY_IN_SCOPE_SQL}
                              ORDER BY rel_path_key, id""",
                        (target_location_id, *target_keys),
                    )
                )
            return ExecutionEvidenceSnapshot(
                ExecutionEvidenceRunFact(
                    str(run_row["run_token"]),
                    str(run_row["activity_kind"]),
                    target_location_id,
                ),
                tuple(
                    ExecutionEvidenceReceiptFact(
                        str(row["op_token"]),
                        str(row["kind"]),
                        normalize_relative_path(str(row["target_rel_path"])),
                        str(row["outcome"]),
                    )
                    for row in receipt_rows
                ),
                inventory,
            )
        finally:
            self._connection.rollback()

    def read_run_record(self, run_token: str) -> LedgerRunRecord | None:
        """The ledger's record of one sync run, or None if it has none."""

        if type(run_token) is not str or not run_token:
            raise ValueError("run token is required")
        kinds = tuple(sorted(kind.value for kind in COPY_LIKE_KINDS))
        self._connection.execute("BEGIN")
        try:
            run_row = self._connection.execute(
                """SELECT id, target_location_id,
                          finish_payload_hash IS NOT NULL AS finished,
                          recording_status
                     FROM runs
                    WHERE run_token = ? AND activity_kind = 'sync'""",
                (run_token,),
            ).fetchone()
            if run_row is None:
                return None
            (copied_count,) = self._connection.execute(
                f"""SELECT count(*) FROM operations
                     WHERE run_id = ? AND outcome = ?
                       AND kind IN ({",".join("?" for _ in kinds)})""",
                (int(run_row["id"]), Outcome.SUCCEEDED.value, *kinds),
            ).fetchone()
            return LedgerRunRecord(
                target_location_id=(
                    None
                    if run_row["target_location_id"] is None
                    else int(run_row["target_location_id"])
                ),
                finished=bool(run_row["finished"]),
                recording_ok=run_row["recording_status"] == RecordingStatus.OK.value,
                copied_count=int(copied_count),
            )
        finally:
            self._connection.rollback()

    def get_inventory_by_row_ids(
        self, location_id: int, row_ids: Iterable[str]
    ) -> tuple[InventorySnapshot, ...]:
        """Return location-owned rows in first-requested canonical ID order."""

        requested_keys: dict[str, None] = {}
        for occurrence, row_id in enumerate(row_ids):
            if exceeds_population_wall(
                occurrence + 1,
                limit=INVENTORY_POPULATION_ROW_LIMIT,
                field_name="inventory row-id occurrences",
            ):
                raise InventoryPopulationLimitError()
            if (
                not isinstance(row_id, str)
                or not row_id.isascii()
                or not row_id.isdecimal()
                or row_id.startswith("0")
                or row_id in requested_keys
            ):
                continue
            requested_keys[row_id] = None
        requested = tuple(requested_keys)
        del requested_keys

        rows_by_id: dict[str, InventorySnapshot] = {}
        if requested:
            scalars = _InventoryScalars()
            self._connection.execute("BEGIN")
            try:
                for start in range(0, len(requested), QUERY_SUBJECT_BATCH_SIZE):
                    chunk = requested[start : start + QUERY_SUBJECT_BATCH_SIZE]
                    placeholders = ",".join("?" for _ in chunk)
                    # Keep rowid seeks. A location index can rescan every row for each batch.
                    for row in self._connection.execute(
                        f"""SELECT * FROM inventory NOT INDEXED
                              WHERE location_id = ?
                                AND id IN ({placeholders})
                                AND {INVENTORY_IN_SCOPE_SQL}""",
                        (location_id, *chunk),
                    ):
                        if exceeds_population_wall(
                            len(rows_by_id) + 1,
                            limit=INVENTORY_POPULATION_ROW_LIMIT,
                            field_name="inventory returned rows",
                        ):
                            raise InventoryPopulationLimitError()
                        snapshot = _inventory_snapshot(row, scalars)
                        rows_by_id[snapshot.row_id] = snapshot
            finally:
                self._connection.rollback()
        return tuple(
            rows_by_id[row_id] for row_id in requested if row_id in rows_by_id
        )

    def get_integrity_candidates(
        self,
        location_id: int,
        mode: IntegrityMode,
        *,
        path_keys: Iterable[str] = (),
        stale_before: datetime | None = None,
        saved_row_ids: Iterable[str] | None = None,
    ) -> tuple[InventorySnapshot, ...]:
        """Read one complete, bounded integrity population from one snapshot."""

        if not isinstance(mode, IntegrityMode):
            raise TypeError("integrity candidate mode has the wrong type")
        paths = _bounded_integrity_path_keys(path_keys)
        saved = None if saved_row_ids is None else _bounded_integrity_row_ids(saved_row_ids)
        if saved is not None and (paths or stale_before is not None):
            raise ValueError("saved integrity selection cannot combine query scopes")
        if paths and stale_before is not None:
            raise ValueError("integrity path and stale scopes are mutually exclusive")

        self._connection.execute("BEGIN")
        try:
            if saved is not None:
                return self._saved_integrity_candidates(location_id, saved)
            if stale_before is not None:
                return self._stale_integrity_candidates(location_id, mode, stale_before)
            return self._fresh_integrity_candidates(location_id, mode, paths)
        finally:
            self._connection.rollback()

    def _fresh_integrity_candidates(
        self,
        location_id: int,
        mode: IntegrityMode,
        path_keys: tuple[str, ...],
    ) -> tuple[InventorySnapshot, ...]:
        predicate = _integrity_eligibility_sql(mode)
        candidates: list[InventorySnapshot] = []
        if not path_keys:
            cursor = self._connection.execute(
                f"""SELECT * FROM inventory
                      WHERE location_id = ?
                        AND (entry_kind <> 'directory' OR unsupported_reason IS NOT NULL)
                        AND {INVENTORY_IN_SCOPE_SQL}
                        AND {predicate}
                      ORDER BY rel_path_key, id
                      LIMIT ?""",
                (location_id, INTEGRITY_CANDIDATE_ROW_LIMIT + 1),
            )
            _append_integrity_candidates(candidates, cursor)
            return tuple(candidates)

        for start in range(0, len(path_keys), QUERY_SUBJECT_BATCH_SIZE):
            chunk = path_keys[start : start + QUERY_SUBJECT_BATCH_SIZE]
            placeholders = ",".join("?" for _ in chunk)
            cursor = self._connection.execute(
                f"""SELECT * FROM inventory
                      WHERE location_id = ?
                        AND rel_path_key IN ({placeholders})
                        AND (entry_kind <> 'directory' OR unsupported_reason IS NOT NULL)
                        AND {INVENTORY_IN_SCOPE_SQL}
                        AND {predicate}
                      ORDER BY rel_path_key, id
                      LIMIT ?""",
                (
                    location_id,
                    *chunk,
                    INTEGRITY_CANDIDATE_ROW_LIMIT + 1,
                ),
            )
            _append_integrity_candidates(candidates, cursor)
        return tuple(candidates)

    def _saved_integrity_candidates(
        self,
        location_id: int,
        row_ids: tuple[str, ...],
    ) -> tuple[InventorySnapshot, ...]:
        rows_by_id: dict[str, InventorySnapshot] = {}
        scalars = _InventoryScalars()
        for start in range(0, len(row_ids), QUERY_SUBJECT_BATCH_SIZE):
            chunk = row_ids[start : start + QUERY_SUBJECT_BATCH_SIZE]
            placeholders = ",".join("?" for _ in chunk)
            # Still return foreign ids for the ownership check below.
            cursor = self._connection.execute(
                f"""SELECT * FROM inventory
                      WHERE id IN ({placeholders})
                        AND (location_id <> ? OR {INVENTORY_IN_SCOPE_SQL})
                      LIMIT ?""",
                (*chunk, location_id, INTEGRITY_CANDIDATE_ROW_LIMIT + 1),
            )
            for row in cursor:
                if row["location_id"] != location_id:
                    raise RuntimeError(
                        "saved integrity selection references another inventory location"
                    )
                rows_by_id[str(row["id"])] = _inventory_snapshot(row, scalars)
        return tuple(rows_by_id[row_id] for row_id in row_ids if row_id in rows_by_id)

    def _stale_integrity_candidates(
        self,
        location_id: int,
        mode: IntegrityMode,
        stale_before: datetime,
    ) -> tuple[InventorySnapshot, ...]:
        predicate = _integrity_eligibility_sql(mode)
        cursor = self._connection.execute(
            f"""SELECT * FROM inventory
                  WHERE location_id = ?
                    AND presence = 'present'
                    AND entry_kind = 'file'
                    AND {INVENTORY_IN_SCOPE_SQL}
                    AND {predicate}
                    AND (
                        content_algorithm IS NULL
                        OR last_verified_at IS NULL
                        OR last_verified_at < ?
                        OR verification_invalidated_at IS NOT NULL
                        OR attested_kind IS NOT entry_kind
                        OR attested_size IS NOT observed_size
                        OR attested_mtime_ns IS NOT observed_mtime_ns
                        OR (
                            attested_file_identity_volume_serial IS NOT NULL
                            AND (
                                attested_file_identity_volume_serial
                                    IS NOT file_identity_volume_serial
                                OR attested_file_identity_file_index
                                    IS NOT file_identity_file_index
                            )
                        )
                    )
                  ORDER BY rel_path_key, id
                  LIMIT ?""",
            (
                location_id,
                encode_utc(stale_before),
                INTEGRITY_CANDIDATE_ROW_LIMIT + 1,
            ),
        )
        candidates: list[InventorySnapshot] = []
        _append_integrity_candidates(candidates, cursor)
        return tuple(candidates)

    def get_location(self, location_id: int) -> LocationSnapshot:
        row = self._connection.execute(
            """SELECT location.id, location.volume_relative_path,
                      volume.serial, volume.fs_type, volume.device_id
                 FROM locations AS location
                 JOIN volumes AS volume ON volume.id = location.volume_id
                WHERE location.id = ?""",
            (location_id,),
        ).fetchone()
        if row is None:
            raise KeyError(location_id)
        return LocationSnapshot(
            location_id=int(row["id"]),
            volume_id=VolumeId(row["serial"], row["fs_type"]),
            volume_relative_path=row["volume_relative_path"],
            mount_hint=row["device_id"],
        )

    def list_locations(
        self, *, after_location_id: int | None = None,
        matches: Callable[[LocationSnapshot, str | None], bool] | None = None,
    ) -> LedgerLocationPage:
        """At most ``LOCATION_PAGE_SIZE`` locations in id order, after a location id.

        One range of the locations' primary key, each joined to its volume,
        so a page costs the same whatever the inventory holds. Location ids
        only grow within a ledger instance, so a page's last id continues
        the listing; a location removed between pages is simply absent.
        Stream past nonmatches within the same read, stopping at one extra match.
        """

        if after_location_id is not None:
            require_safe_int(after_location_id, "location listing cursor")
        rows = self._connection.execute(
            """SELECT location.id, location.volume_relative_path,
                      location.created_at, location.last_seen_at,
                      volume.serial, volume.fs_type, volume.label, volume.device_id
                 FROM locations AS location
                 JOIN volumes AS volume ON volume.id = location.volume_id
                WHERE location.id > ?
                ORDER BY location.id""",
            (0 if after_location_id is None else after_location_id,),
        )
        page: list[LedgerLocationSnapshot] = []
        for row in rows:
            location = LocationSnapshot(
                location_id=int(row["id"]),
                volume_id=VolumeId(row["serial"], row["fs_type"]),
                volume_relative_path=row["volume_relative_path"],
                mount_hint=row["device_id"],
            )
            if matches is not None and not matches(location, row["label"]):
                continue
            if len(page) == LOCATION_PAGE_SIZE:
                return LedgerLocationPage(tuple(page), True)
            page.append(LedgerLocationSnapshot(
                location, row["label"], decode_utc(row["created_at"]), decode_utc(row["last_seen_at"]),
            ))
        return LedgerLocationPage(tuple(page), False)

    def review_location_forget(self, location_id: int):
        """Forget's population and token for one location in one read snapshot,
        or None for a location the ledger does not hold (``db.forget``)."""

        # Deferred: db.forget builds on this module's snapshots.
        from .forget import review_location_forget

        self._connection.execute("BEGIN")
        try:
            return review_location_forget(self._connection, location_id)
        finally:
            self._connection.rollback()

    def review_location_purge(self, location_id: int):
        """Purge's population and token for one location in one read snapshot,
        or None for a location the ledger does not hold (``db.purge``)."""

        from .purge import review_location_purge

        self._connection.execute("BEGIN")
        try:
            return review_location_purge(self._connection, location_id)
        finally:
            self._connection.rollback()

    def read_forget_subject(self, location_id: int):
        """A location's identity and path key, reading no inventory; None if absent."""

        from .forget import read_forget_subject

        self._connection.execute("BEGIN")
        try:
            return read_forget_subject(self._connection, location_id)
        finally:
            self._connection.rollback()

    def inventory_exceeds(self, location_id: int, rows: int) -> bool:
        """Bound a prior-population hint to one location's first rows + 1 keys."""
        require_safe_int(location_id, "location id")
        require_safe_int(rows, "inventory rows")
        return self._connection.execute(
            f"SELECT 1 FROM inventory WHERE location_id = ? AND {INVENTORY_IN_SCOPE_SQL} LIMIT 1 OFFSET ?",
            (location_id, rows),
        ).fetchone() is not None

    def read_location_counts(self, location_id: int) -> LocationCounts | None:
        """One location's rows by Inventory's states and its mappings, in one snapshot.

        Reads every inventory row of the location once, through an index
        range led by ``location_id``, never another location's; the mapping
        counts scan the ``mappings`` table, which no index serves for either
        side and which holds one row per pairing ever made. None for a
        location the ledger does not hold (or no longer holds).
        """

        require_safe_int(location_id, "location id")
        self._connection.execute("BEGIN")
        try:
            if self._connection.execute(
                "SELECT 1 FROM locations WHERE id = ?", (location_id,),
            ).fetchone() is None:
                return None
            counts = self._connection.execute(
                f"""SELECT count(*) AS total,
                           count(*) FILTER (WHERE state = 'verified') AS verified,
                           count(*) FILTER (WHERE state = 'unverified') AS unverified,
                           count(*) FILTER (WHERE state = 'modified') AS modified,
                           count(*) FILTER (WHERE state = 'mismatched') AS mismatched,
                           count(*) FILTER (
                               WHERE presence = 'missing' AND acknowledged_at IS NULL
                           ) AS missing,
                           count(*) FILTER (
                               WHERE presence = 'missing' AND acknowledged_at IS NOT NULL
                           ) AS acknowledged
                      FROM (
                          SELECT {INVENTORY_VERIFICATION_STATE_SQL} AS state,
                                 presence, acknowledged_at
                            FROM inventory
                           WHERE location_id = ?
                             AND {INVENTORY_IN_SCOPE_SQL}
                      )""",
                (location_id,),
            ).fetchone()
            mappings, removed_mappings = self._connection.execute(
                """SELECT count(*) FILTER (WHERE deleted_at IS NULL),
                          count(*) FILTER (WHERE deleted_at IS NOT NULL)
                     FROM mappings
                    WHERE source_location_id = ? OR target_location_id = ?""",
                (location_id, location_id),
            ).fetchone()
        finally:
            self._connection.rollback()
        return LocationCounts(
            location_id,
            int(counts["total"]),
            int(counts["verified"]),
            int(counts["unverified"]),
            int(counts["modified"]),
            int(counts["mismatched"]),
            int(counts["missing"]),
            int(counts["acknowledged"]),
            int(mappings),
            int(removed_mappings),
        )

    def get_recent_sync_activity(self) -> RecentSyncActivitySnapshot:
        """Return the bounded active-mapping recents from one read snapshot."""

        self._connection.execute("BEGIN")
        try:
            sources = tuple(
                RecentLocationSnapshot(
                    _recent_location(row, "source"),
                    decode_utc(row["recent_started_at"]),
                )
                for row in self._connection.execute(
                    _RECENT_LOCATION_SQL.format(role="source"),
                    (RECENT_SYNC_ACTIVITY_LIMIT,),
                )
            )
            targets = tuple(
                RecentLocationSnapshot(
                    _recent_location(row, "target"),
                    decode_utc(row["recent_started_at"]),
                )
                for row in self._connection.execute(
                    _RECENT_LOCATION_SQL.format(role="target"),
                    (RECENT_SYNC_ACTIVITY_LIMIT,),
                )
            )
            pairs = tuple(
                RecentPairSnapshot(
                    int(row["mapping_id"]),
                    _recent_location(row, "source"),
                    _recent_location(row, "target"),
                    decode_utc(row["recent_started_at"]),
                )
                for row in self._connection.execute(
                    _RECENT_PAIR_SQL,
                    (RECENT_SYNC_ACTIVITY_LIMIT,),
                )
            )
            return RecentSyncActivitySnapshot(
                sources, targets, pairs, ledger_instance_id(self._connection),
            )
        finally:
            self._connection.rollback()

    def find_location(
        self, volume_id: VolumeId, volume_relative_path: str
    ) -> LocationSnapshot | None:
        key = normalize_relative_path(volume_relative_path, allow_root=True)
        row = self._connection.execute(
            """SELECT location.id, location.volume_relative_path, volume.device_id
                 FROM locations AS location
                 JOIN volumes AS volume ON volume.id = location.volume_id
                WHERE volume.serial = ? AND volume.fs_type = ?
                  AND location.volume_relative_path_key = ?""",
            (volume_id.serial, volume_id.fs_type, key),
        ).fetchone()
        if row is None:
            return None
        return LocationSnapshot(
            location_id=int(row["id"]),
            volume_id=volume_id,
            volume_relative_path=row["volume_relative_path"],
            mount_hint=row["device_id"],
        )

    def get_inventory_at(
        self, volume_id: VolumeId, volume_relative_path: str
    ) -> tuple[str, int, tuple[InventorySnapshot, ...]] | None:
        """The location at a path as (ledger instance id, location id, its rows).

        One read snapshot, so the ids are that ledger's. None if the ledger
        holds no such location.
        """

        self._connection.execute("BEGIN")
        try:
            location = self.find_location(volume_id, volume_relative_path)
            if location is None:
                return None
            return (
                ledger_instance_id(self._connection),
                location.location_id,
                self.get_inventory(location.location_id),
            )
        finally:
            self._connection.rollback()

    def get_stale_inventory(
        self, location_id: int, verified_before: datetime
    ) -> tuple[InventorySnapshot, ...]:
        cursor = self._connection.execute(
            f"""SELECT * FROM inventory
                WHERE location_id = ?
                  AND presence = 'present'
                  AND entry_kind = 'file'
                  AND {INVENTORY_IN_SCOPE_SQL}
                  AND (
                      content_algorithm IS NULL
                      OR last_verified_at IS NULL
                      OR last_verified_at < ?
                      OR verification_invalidated_at IS NOT NULL
                      OR attested_kind IS NOT entry_kind
                      OR attested_size IS NOT observed_size
                      OR attested_mtime_ns IS NOT observed_mtime_ns
                      OR (
                          attested_file_identity_volume_serial IS NOT NULL
                          AND (
                              attested_file_identity_volume_serial
                                  IS NOT file_identity_volume_serial
                              OR attested_file_identity_file_index
                                  IS NOT file_identity_file_index
                          )
                      )
                  )
                ORDER BY rel_path_key, id
                LIMIT ?""",
            (
                location_id,
                encode_utc(verified_before),
                INVENTORY_POPULATION_ROW_LIMIT + 1,
            ),
        )
        snapshots: list[InventorySnapshot] = []
        _append_inventory_snapshots(snapshots, cursor)
        return tuple(snapshots)

    def get_unacknowledged_missing(
        self, location_id: int
    ) -> tuple[InventorySnapshot, ...]:
        cursor = self._connection.execute(
            f"""SELECT * FROM inventory
                WHERE location_id = ? AND presence = 'missing'
                  AND acknowledged_at IS NULL
                  AND {INVENTORY_IN_SCOPE_SQL}
                ORDER BY rel_path_key, id
                LIMIT ?""",
            (location_id, INVENTORY_POPULATION_ROW_LIMIT + 1),
        )
        snapshots: list[InventorySnapshot] = []
        _append_inventory_snapshots(snapshots, cursor)
        return tuple(snapshots)

    def get_inventory_page(
        self,
        location_id: int,
        *,
        limit: int,
        after_row_id: int | None = None,
        missing: bool = False,
        acknowledged: bool = False,
    ) -> InventoryPage:
        """Read at most ``limit`` rows of one location after a row, by path key.

        The cursor is a row of the location: the page holds the rows whose
        path key follows that row's key as it is now. Rows added, removed or
        changed elsewhere in between do not move it; a cursor row deleted in
        between is refused, and one whose key changed continues after its new
        key, so rows can be skipped or repeated. ``missing`` reads only missing
        rows, unacknowledged ones or, with ``acknowledged``, acknowledged ones.
        The location's unique path-key index (or, for missing rows,
        ``inventory_location_presence_idx``) orders and bounds the read.
        ``KeyError`` for an unknown location; ``InventoryCursorError`` for a
        cursor row the location does not hold.
        """

        require_safe_int(location_id, "inventory location id")
        if type(limit) is not int or not 1 <= limit <= INVENTORY_PAGE_ROW_LIMIT:
            raise ValueError(
                f"inventory page limit must be between 1 and {INVENTORY_PAGE_ROW_LIMIT}"
            )
        if after_row_id is not None:
            require_safe_int(after_row_id, "inventory page cursor")
        if type(missing) is not bool or type(acknowledged) is not bool:
            raise TypeError("inventory page filters must be bools")
        if acknowledged and not missing:
            raise ValueError("acknowledged rows are read only among missing rows")
        clauses = ["location_id = ?", INVENTORY_IN_SCOPE_SQL]
        parameters: list[object] = [location_id]
        if missing:
            clauses.append("presence = 'missing'")
            clauses.append(
                "acknowledged_at IS NOT NULL" if acknowledged else "acknowledged_at IS NULL"
            )
        self._connection.execute("BEGIN")
        try:
            location = self.get_location(location_id)
            if after_row_id is not None:
                cursor_row = self._connection.execute(
                    f"""SELECT rel_path_key FROM inventory
                         WHERE id = ? AND location_id = ? AND {INVENTORY_IN_SCOPE_SQL}""",
                    (after_row_id, location_id),
                ).fetchone()
                if cursor_row is None:
                    raise InventoryCursorError(
                        f"row {after_row_id} is not a row of location {location_id}"
                    )
                clauses.append("rel_path_key > ?")
                parameters.append(str(cursor_row["rel_path_key"]))
            rows = self._connection.execute(
                f"""SELECT * FROM inventory
                     WHERE {" AND ".join(clauses)}
                     ORDER BY rel_path_key
                     LIMIT ?""",
                (*parameters, limit + 1),
            ).fetchall()
        finally:
            self._connection.rollback()
        scalars = _InventoryScalars()
        return InventoryPage(
            location,
            tuple(_inventory_snapshot(row, scalars) for row in rows[:limit]),
            len(rows) > limit,
        )

    def has_rows_at_or_under(
        self, location_id: int, path_key: str, *, missing: bool = False,
    ) -> bool:
        """Whether the location holds a row at ``path_key`` or under it (``missing`` ones only).

        Two probes of the path-key range, each stopping at its first row.
        """

        presence = " AND presence = 'missing'" if missing else ""
        return any(
            self._connection.execute(
                f"""SELECT 1 FROM inventory WHERE location_id = ?{presence}
                       AND {clause} AND {INVENTORY_IN_SCOPE_SQL} LIMIT 1""",
                (location_id, *bounds),
            ).fetchone() is not None
            for clause, bounds in _key_scope_clauses(path_key)
        )

    def get_missing_row_page(
        self,
        location_id: int,
        *,
        path_key: str | None,
        after_key: str | None,
        limit: int,
    ) -> tuple[tuple[tuple[str, str], ...], bool]:
        """Missing rows at or under ``path_key`` (or anywhere), by key after ``after_key``.

        Returns at most ``limit`` (row id, path key) pairs, acknowledged or not,
        and whether more follow. Each page is one range of
        ``inventory_location_presence_idx``, so no read holds more than a page.
        """

        with self.missing_row_snapshot():
            return self._missing_page(location_id, path_key, after_key, limit)

    @contextmanager
    def missing_row_snapshot(self) -> Iterator[str]:
        """Pin the ledger and missing-row membership before waiting for the writer."""
        self._connection.execute("BEGIN")
        try:
            yield self.ledger_instance_id()
        finally:
            self._connection.rollback()

    def missing_row_ids(
        self, location_id: int, keys: tuple[str | None, ...], *, limit: int,
    ) -> Iterator[str]:
        """Walk disjoint key ranges inside the caller's missing-row snapshot."""
        for key in keys:
            after = None
            while True:
                rows, more = self._missing_page(location_id, key, after, limit)
                for row_id, after in rows:
                    yield row_id
                if not more:
                    break

    def _missing_page(
        self, location_id: int, path_key: str | None, after_key: str | None, limit: int,
    ) -> tuple[tuple[tuple[str, str], ...], bool]:
        if type(limit) is not int or not 1 <= limit <= INVENTORY_PAGE_ROW_LIMIT:
            raise ValueError(
                f"missing row page limit must be between 1 and {INVENTORY_PAGE_ROW_LIMIT}"
            )
        scopes = [("1", ())] if path_key is None else _key_scope_clauses(path_key)
        found: list[tuple[str, str]] = []
        for clause, bounds in scopes:
            after = "" if after_key is None else " AND rel_path_key > ?"
            found.extend(
                (str(row["id"]), str(row["rel_path_key"]))
                for row in self._connection.execute(
                    f"""SELECT id, rel_path_key FROM inventory
                         WHERE location_id = ? AND presence = 'missing'
                           AND {clause}{after}
                           AND {INVENTORY_IN_SCOPE_SQL}
                         ORDER BY rel_path_key
                         LIMIT ?""",
                    (
                        location_id, *bounds,
                        *(() if after_key is None else (after_key,)),
                        limit + 1 - len(found),
                    ),
                )
            )
            if len(found) > limit:
                break
        return tuple(found[:limit]), len(found) > limit

    def find_current_mapping(
        self,
        source_volume: VolumeId,
        source_relative_root: str,
        target_volume: VolumeId,
        target_relative_root: str,
        *,
        target_path_keys: Iterable[str],
        source_identities: Iterable[FileIdentity],
        target_identities: Iterable[FileIdentity],
    ) -> MappingLookup | None:
        """Return correspondence for current scans; their link facts govern moves."""

        source_key = normalize_relative_path(source_relative_root, allow_root=True)
        target_key = normalize_relative_path(target_relative_root, allow_root=True)
        current_target_keys = _bounded_normalized_path_keys(
            target_path_keys,
            limit=INVENTORY_POPULATION_ROW_LIMIT,
            limit_error=InventoryPopulationLimitError,
        )
        current_source_identities = _identity_query_values(source_identities)
        current_target_identities = _identity_query_values(target_identities)
        source_identity_values = frozenset(current_source_identities)
        target_identity_values = frozenset(current_target_identities)

        self._connection.execute("BEGIN")
        try:
            row = self._connection.execute(
                """SELECT mapping.id, mapping.source_location_id,
                          mapping.target_location_id
                     FROM mappings AS mapping
                     JOIN locations AS source_location
                       ON source_location.id = mapping.source_location_id
                     JOIN volumes AS source_volume
                       ON source_volume.id = source_location.volume_id
                     JOIN locations AS target_location
                       ON target_location.id = mapping.target_location_id
                     JOIN volumes AS target_volume
                       ON target_volume.id = target_location.volume_id
                    WHERE mapping.deleted_at IS NULL
                      AND source_volume.serial = ? AND source_volume.fs_type = ?
                      AND source_location.volume_relative_path_key = ?
                      AND target_volume.serial = ? AND target_volume.fs_type = ?
                      AND target_location.volume_relative_path_key = ?
                    ORDER BY mapping.id
                    LIMIT 1""",
                (
                    source_volume.serial,
                    source_volume.fs_type,
                    source_key,
                    target_volume.serial,
                    target_volume.fs_type,
                    target_key,
                ),
            ).fetchone()
            if row is None:
                return None

            mapping_id = int(row["id"])
            source_location_id = int(row["source_location_id"])
            target_location_id = int(row["target_location_id"])
            pairs: list[MappingPair] = []
            if current_target_keys and source_identity_values:
                for start in range(0, len(current_target_keys), QUERY_SUBJECT_BATCH_SIZE):
                    chunk = current_target_keys[start : start + QUERY_SUBJECT_BATCH_SIZE]
                    placeholders = ",".join("?" for _ in chunk)
                    cursor = self._connection.execute(
                        f"""SELECT source.rel_path_key AS source_rel_path_key,
                                   target.rel_path AS target_rel_path,
                                   target.rel_path_key AS target_rel_path_key,
                                   pair.source_identity_volume_serial,
                                   pair.source_identity_file_index,
                                   pair.target_identity_volume_serial,
                                   pair.target_identity_file_index
                              FROM mapping_correspondence AS pair
                              JOIN inventory AS source
                                ON source.id = pair.source_inventory_id
                             JOIN inventory AS target
                                ON target.id = pair.target_inventory_id
                             WHERE pair.mapping_id = ?
                               AND pair.target_inventory_id IN (
                                   SELECT current_target.id
                                     FROM inventory AS current_target
                                    WHERE current_target.location_id = ?
                                      AND current_target.rel_path_key
                                          IN ({placeholders})
                               )
                             ORDER BY source.rel_path_key, target.rel_path_key""",
                        (mapping_id, target_location_id, *chunk),
                    )
                    for pair_row in cursor:
                        pair = _mapping_pair(pair_row)
                        stored_source_identity = (
                            pair.source_identity.volume_serial,
                            file_index_128_to_text(pair.source_identity.file_index),
                        )
                        if stored_source_identity not in source_identity_values:
                            continue
                        stored_target_identity = (
                            None
                            if pair.target_identity is None
                            else (
                                pair.target_identity.volume_serial,
                                file_index_128_to_text(
                                    pair.target_identity.file_index
                                ),
                            )
                        )
                        if stored_target_identity is not None and (
                            stored_target_identity not in target_identity_values
                        ):
                            continue
                        pairs.append(pair)
            pairs.sort(
                key=lambda pair: (
                    pair.source_rel_path_key,
                    pair.target_rel_path_key,
                )
            )
            return MappingLookup(
                mapping_id=mapping_id,
                source_location_id=source_location_id,
                target_location_id=target_location_id,
                snapshot=MappingSnapshot(
                    source_volume_id=source_volume,
                    target_volume_id=target_volume,
                    pairs=tuple(pairs),
                    ambiguous_source_keys=frozenset(),
                    # Retained inventory aliases are history, not concurrent links.
                    disqualified_source_identities=frozenset(),
                    disqualified_target_identities=frozenset(),
                ),
            )
        finally:
            self._connection.rollback()

    def mapping_ids_for_location(self, location_id: int) -> tuple[int, ...]:
        return tuple(
            int(row[0])
            for row in self._connection.execute(
                """SELECT id FROM mappings
                    WHERE deleted_at IS NULL
                      AND (source_location_id = ? OR target_location_id = ?)
                    ORDER BY id""",
                (location_id, location_id),
            )
        )

    def close(self) -> None:
        self._connection.close()

    def __enter__(self) -> LedgerRepository:
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        self.close()
