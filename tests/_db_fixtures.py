from __future__ import annotations

from contextlib import closing
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
import hashlib
from pathlib import Path
import shutil
import sqlite3
from tempfile import TemporaryDirectory

from namisync.core.events import CORE_EVENT_SCHEMA_VERSION, Envelope, ItemOutcome, PhaseChanged
from namisync.core.evidence import Attestation, ContentEvidence, Outcome, Provenance
from namisync.core.models import (
    CapabilityProfile,
    EntryKind,
    FileIdentity,
    FileRecord,
    FileStat,
    MetadataSnapshot,
    Root,
    ScanResult,
    ScanScope,
    UnsupportedRecord,
    VolumeEvidence,
    VolumeId,
)
from namisync.core.pathing import normalize_relative_path
from namisync.core.planning import (
    Assignment,
    DeletionPolicy,
    FilterSet,
    OpId,
    OperationKind,
    OperationReason,
    Plan,
    PlanFingerprint,
    PlanOperation,
    PreservationPolicy,
    deterministic_operation_id,
    plan_fingerprint,
    selection_digest,
)
from namisync.core.recording import (
    HostCommand,
    LocationCommand,
    MappingCommand,
    SyncRunCommand,
    VolumeCommand,
)
from namisync.core.session import OperationResult, SessionId, SessionRecord, SessionState
from namisync.db.claims import acquire_database_claim
from namisync.db.history import HistoryContext, HistoryStore
from namisync.db.recorder import LedgerRecorder, SyncRunRecorder
from namisync.db.schema import new_instance_id
from namisync.db.timestamps import encode_utc


UTC = timezone.utc
NOW = datetime(2026, 1, 2, 3, 4, 5, 123456, tzinfo=UTC)


def replace_ledger_instance(ledger: Path) -> str:
    """Stand in for a ledger restore, which issues a new instance id.

    For cases that need only the new id, without a backup to restore from.
    Like a restore, this holds the ledger's claim exclusively, so it is
    refused while any ledger writer or admitted run's History observer is
    open, and it rewrites the id from a second connection. (Restore also
    takes History's claim; this stand-in does not, so it can reach a paused
    run admitted without an observer.)
    """

    replacement = new_instance_id()
    with acquire_database_claim(ledger, exclusive=True):
        with closing(sqlite3.connect(ledger)) as connection, connection:
            connection.execute(
                "UPDATE schema_metadata SET value = ? WHERE key = 'instance_id'",
                (replacement,),
            )
    return replacement


def add_ledger_lineage(
    ledger: Path, kind: str, instance_id: str | None, at: datetime,
) -> None:
    """Insert one lineage row directly, for a shape a test needs without a backup or restore."""

    with closing(sqlite3.connect(ledger)) as connection, connection:
        connection.execute(
            "INSERT INTO ledger_lineage(kind, instance_id, at) VALUES (?, ?, ?)",
            (kind, instance_id, encode_utc(at)),
        )


def snapshot_query(main: Path, sql: str, parameters: tuple = ()) -> list[tuple]:
    """Read a private copy of the main and its -wal, writing nothing beside it."""

    with TemporaryDirectory(dir=main.parent.parent) as scratch:
        copy = Path(scratch) / "copy.db"
        for suffix in ("", "-wal"):
            if Path(f"{main}{suffix}").exists():
                shutil.copyfile(f"{main}{suffix}", f"{copy}{suffix}")
        with closing(sqlite3.connect(copy.as_uri() + "?mode=ro", uri=True)) as connection:
            return connection.execute(sql, parameters).fetchall()


def snapshot_ledger_instance(ledger: Path) -> str:
    return snapshot_query(
        ledger, "SELECT value FROM schema_metadata WHERE key = 'instance_id'",
    )[0][0]


def maintenance_file_bytes(directory: Path) -> dict[str, bytes]:
    """Read immediate files except the persistent maintenance claim files."""

    return {
        path.name: path.read_bytes() for path in directory.iterdir()
        if path.is_file() and not path.name.endswith(".claim")
    }


def database_main_and_wal_bytes(*mains: Path) -> dict[str, bytes | None]:
    return {
        f"{main.name}{suffix}": (
            Path(f"{main}{suffix}").read_bytes() if Path(f"{main}{suffix}").exists() else None
        )
        for main in mains
        for suffix in ("", "-wal")
    }


def damage_table_pages(main: Path) -> None:
    """Overwrite the headers of pages 5-7, which the schema read never reaches.

    The WAL is folded in first and the sidecars removed, so every page is in
    the main file. Cold classification still reads the version; reading the
    tables then reports SQLITE_CORRUPT.
    """

    with closing(sqlite3.connect(main)) as connection:
        connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        page_size = connection.execute("PRAGMA page_size").fetchone()[0]
    for suffix in ("-wal", "-shm"):
        Path(f"{main}{suffix}").unlink(missing_ok=True)
    data = bytearray(main.read_bytes())
    for page in (5, 6, 7):
        data[(page - 1) * page_size:(page - 1) * page_size + 12] = b"\xff" * 12
    main.write_bytes(bytes(data))


def stored_ledger_instance(ledger: Path) -> str:
    with closing(sqlite3.connect(ledger.as_uri() + "?mode=ro", uri=True)) as connection:
        return connection.execute(
            "SELECT value FROM schema_metadata WHERE key = 'instance_id'"
        ).fetchone()[0]


def seed_prunable_run(history: Path, days: int = 60) -> None:
    """One old completed sync with an unchanged file."""
    at = datetime.now(UTC) - timedelta(days=days)
    token = f"{days:032x}"
    record = SessionRecord(
        SessionId(token), "sync-execution", SessionState.PENDING, (), b"payload", True, 1, at,
    )
    with HistoryStore(history, clock=FakeClock(at)) as store:
        with closing(store.observer(record, HistoryContext(token, "host", activity_kind="sync"))) as observer:
            item = ItemOutcome(token, "noop", "unchanged.txt", Outcome.SUCCEEDED)
            observer.on_event(Envelope(record.session_id, 1, at, CORE_EVENT_SCHEMA_VERSION, item))
            observer.finalize(OperationResult(SessionState.COMPLETED))


def seed_history_run(
    history: Path,
    run_token: str,
    *,
    ledger_instance_id: str | None,
    created_at: datetime,
    started_at: datetime | None,
) -> None:
    """Record one unfinished History run stamped with ``ledger_instance_id``."""

    record = SessionRecord(
        SessionId(hashlib.sha256(run_token.encode("utf-8")).hexdigest()[:32]), "inventory",
        SessionState.PENDING if started_at is None else SessionState.RUNNING,
        (), b"payload", False, 0, created_at, started_at=started_at,
    )
    with HistoryStore(history, clock=FakeClock(created_at)) as store:
        observer = store.observer(
            record,
            HistoryContext(run_token, "host", ledger_instance_id=ledger_instance_id),
        )
        observer.on_event(Envelope(
            record.session_id, 1, started_at or created_at,
            CORE_EVENT_SCHEMA_VERSION, PhaseChanged("inventory"),
        ))
        observer.flush()


@dataclass
class FakeClock:
    value: datetime = NOW

    def now(self) -> datetime:
        return self.value


def file_stat(
    *,
    size: int = 7,
    mtime_ns: int = 11,
    identity_index: int = 1,
    volume_serial: str = "source-serial",
) -> FileStat:
    return FileStat(
        EntryKind.FILE,
        size,
        mtime_ns,
        FileIdentity(volume_serial, identity_index),
        1,
        MetadataSnapshot(0, 3),
    )


def attestation(
    stat: FileStat,
    *,
    digest_byte: int = 1,
    provenance: Provenance = Provenance.COPY_ATTESTED,
    observed_at: datetime = NOW,
) -> Attestation:
    return Attestation(
        ContentEvidence(
            "xxh3_128",
            bytes([digest_byte]) * 16,
            stat.size,
            provenance,
            observed_at,
        ),
        stat,
    )


def operation(
    kind: OperationKind,
    *,
    source_path: str | None = "a.txt",
    target_path: str = "a.txt",
    source: FileStat | None = None,
    target: FileStat | None = None,
    intended: FileStat | None = None,
    prior_target_path: str | None = None,
    reason: OperationReason = OperationReason.SOURCE_ONLY,
) -> PlanOperation:
    op_id = deterministic_operation_id(
        kind, source_path, target_path, prior_target_path, reason
    )
    return PlanOperation(
        op_id=op_id,
        kind=kind,
        source_rel_path=source_path,
        target_rel_path=target_path,
        source_expected=source,
        target_expected=target,
        intended=intended,
        prior_target_rel_path=prior_target_path,
        prior_target_expected=target if prior_target_path else None,
        content_bytes=source.size if source is not None and kind in {
            OperationKind.COPY,
            OperationKind.UPDATE,
            OperationKind.MOVE_UPDATE,
        } else 0,
        reason=reason,
    )


def plan(operations: tuple[PlanOperation, ...]) -> Plan:
    source_volume = VolumeId("source-serial", "NTFS")
    target_volume = VolumeId("target-serial", "NTFS")
    profile = CapabilityProfile("NTFS", 100, True, False, 32_767, True, True)
    reviewed = Plan(
        source_root=Root(r"C:\source", "source"),
        target_root=Root(r"D:\target", "target"),
        source_volume_id=source_volume,
        target_volume_id=target_volume,
        source_volume_evidence=VolumeEvidence("Source"),
        target_volume_evidence=VolumeEvidence("Target"),
        source_profile=profile,
        target_profile=profile,
        source_complete=True,
        target_complete=True,
        operations=operations,
        assignment=Assignment("identity", "1", ()),
        preservation=PreservationPolicy(),
        filter_snapshot=FilterSet(),
        deletion_policy=DeletionPolicy.TRASH,
        trash_on_update=True,
        policy_fingerprint="a" * 64,
        required_volumes=frozenset({source_volume, target_volume}),
        required_bytes=sum(item.content_bytes for item in operations),
        fingerprint=PlanFingerprint("f" * 64),
    )
    return replace(reviewed, fingerprint=plan_fingerprint(reviewed))


def _scan(
    setup,
    records: tuple[FileRecord, ...],
    *,
    complete: bool = True,
    scope: ScanScope | None = None,
    unsupported: tuple[UnsupportedRecord, ...] = (),
) -> ScanResult:
    sync_plan = plan(())
    return ScanResult(
        root=sync_plan.source_root,
        volume_id=sync_plan.source_volume_id,
        volume_evidence=VolumeEvidence("Source", "C:"),
        profile=sync_plan.source_profile,
        files=records,
        directories=(),
        unsupported=unsupported,
        warnings=(),
        scope=scope or ScanScope.full(),
        complete=complete,
    )


def _file(path: str, index: int, *, size: int = 7) -> FileRecord:
    stat = file_stat(size=size, identity_index=index)
    return FileRecord(
        path,
        normalize_relative_path(path),
        stat.size,
        stat.mtime_ns,
        stat.file_identity,
        stat.nlink,
        stat.metadata,
    )


@dataclass(frozen=True)
class RecorderSetup:
    recorder: LedgerRecorder
    run: SyncRunRecorder
    host_id: int
    source_location_id: int
    target_location_id: int
    mapping_id: int
    run_token: str


def setup_recorder(
    path: Path,
    sync_plan: Plan,
    *,
    clock: FakeClock | None = None,
    run_token: str = "a" * 32,
) -> RecorderSetup:
    recorder = LedgerRecorder(path, clock=clock or FakeClock())
    host_id = recorder.ensure_host(HostCommand("host-1", "Test Host", NOW))
    source_volume = recorder.observe_volume(
        VolumeCommand(sync_plan.source_volume_id, VolumeEvidence("Source", "C:"), NOW)
    )
    target_volume = recorder.observe_volume(
        VolumeCommand(sync_plan.target_volume_id, VolumeEvidence("Target", "D:"), NOW)
    )
    source_location = recorder.ensure_location(LocationCommand(source_volume, "source", NOW))
    target_location = recorder.ensure_location(LocationCommand(target_volume, "target", NOW))
    mapping_id = recorder.ensure_mapping(
        MappingCommand(source_location, target_location, NOW)
    )
    selection = frozenset(item.op_id for item in sync_plan.operations)
    command = SyncRunCommand(
        run_token,
        host_id,
        mapping_id,
        source_location,
        target_location,
        sync_plan,
        selection,
        selection_digest(selection),
        NOW,
    )
    run = recorder.begin_sync_run(command)
    return RecorderSetup(
        recorder,
        run,
        host_id,
        source_location,
        target_location,
        mapping_id,
        run_token,
    )
