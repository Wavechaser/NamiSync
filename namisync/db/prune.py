"""Review and remove finalized History details under History's maintenance claim."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime, timezone
from enum import StrEnum
import hashlib
from pathlib import Path
import sqlite3

from .claims import DatabaseClaim, require_exclusive_claim
from .connections import validate_database_path
from .contracts import DatabaseConnectionOwner
from .forget import FORGET_TOKEN_LENGTH, _section, is_forget_token
from .history import (
    HistoryIntegrityError,
    _WATERMARK_COLUMNS,
    _load_phase_snapshots,
    _validate_physical_watermarks,
    _validate_terminal_snapshot,
)
from .timestamps import decode_utc, encode_utc


PRUNE_TOKEN_LENGTH = FORGET_TOKEN_LENGTH
is_prune_token = is_forget_token
_BATCH_RUNS = 32
_BATCH_RECEIPTS = 5_000

# Decide once on the canonical receipt, including for links to it. Stage
# two also removes full duplicates whose representative is hash-only.
_REMOVALS = """
    SELECT e.event_seq, e.item_order, e.receipt_hash
      FROM history_events AS e
      JOIN history_events AS item
        ON item.run_id = e.run_id
       AND item.event_seq = COALESCE(e.duplicate_of_seq, e.event_seq)
     WHERE e.run_id = ?1 AND (
        (?2 = 2 AND (item.item_order IS NOT NULL OR e.event_disposition = 'duplicate'))
        OR (?2 = 1 AND item.item_order IS NOT NULL AND item.recording = 'ok' AND (
            (item.item_type = 'operation'
             AND item.kind IN ('copy','update','move','move_update','recase',
                               'trash','delete','mkdir','noop')
             AND (item.result IN ('skipped','canceled','deferred')
                  OR (item.result = 'succeeded' AND item.kind IN ('noop','mkdir'))))
            OR (item.item_type = 'integrity' AND item.kind = 'integrity'
                AND item.result IN ('verified','baselined','canceled'))
        ))
     )
     ORDER BY e.event_seq"""


@dataclass(frozen=True, slots=True)
class PruneStage:
    runs: int = 0
    items: int = 0
    receipts: int = 0
    oldest_end: datetime | None = None
    newest_end: datetime | None = None

    def add(self, ended_at: str, items: int, receipts: int) -> PruneStage:
        end = decode_utc(ended_at)
        return PruneStage(
            self.runs + 1, self.items + items, self.receipts + receipts,
            min(self.oldest_end or end, end), max(self.newest_end or end, end),
        )


@dataclass(frozen=True, slots=True)
class HistoryPruneReview:
    stage_one: PruneStage
    stage_two: PruneStage
    token: str
    reclaimable_bytes: int


def dated_prune_token(digest: str, cutoff_a: datetime, cutoff_b: datetime) -> str:
    """Bind the user's two dates even when no run crosses a cutoff."""
    material = f"prune-history:{cutoff_a.isoformat()}:{cutoff_b.isoformat()}:{digest}"
    return hashlib.sha256(material.encode("ascii")).hexdigest()[:PRUNE_TOKEN_LENGTH]


class PruneCheck(StrEnum):
    CHANGED = "changed"
    PRUNED = "pruned"
    FAILED = "failed"
    INTERRUPTED = "interrupted"


@dataclass(frozen=True, slots=True)
class HistoryPruneResult:
    check: PruneCheck
    stage_one: PruneStage = PruneStage()
    stage_two: PruneStage = PruneStage()
    compacted: bool = False
    error: str | None = None


def _batches(
    connection: sqlite3.Connection, cutoff_a: datetime, cutoff_b: datetime,
    *, after: int = 0, through: int = 2**63 - 1,
) -> Iterator[list[sqlite3.Row]]:
    a, b = encode_utc(cutoff_a), encode_utc(cutoff_b)
    if b > a:
        raise ValueError("stage two cutoff must not be later than stage one")
    while rows := connection.execute(
        """SELECT run.id, run.last_committed_seq
              FROM history_runs AS run
             WHERE id > ?2 AND id <= ?5 AND terminal_payload_hash IS NOT NULL
               AND item_count > 0 AND ended_at < ?3
               AND NOT EXISTS (
                   SELECT 1 FROM history_prune_marks
                    WHERE run_id = run.id
                      AND (stage = 2 OR run.ended_at >= ?1)
               )
             ORDER BY id LIMIT ?4""",
        (b, after, a, _BATCH_RUNS, through),
    ).fetchall():
        # Lossy progress leaves sequence gaps, so this bounds all receipts
        # without counting them. Never split a run across transactions.
        start = receipts = 0
        for index, row in enumerate(rows):
            count = row["last_committed_seq"]
            if index > start and receipts + count > _BATCH_RECEIPTS:
                yield _runs(connection, rows[start:index], b)
                start, receipts = index, 0
            receipts += count
        yield _runs(connection, rows[start:], b)
        after = rows[-1]["id"]


def _runs(connection: sqlite3.Connection, rows: list[sqlite3.Row], b: str) -> list[sqlite3.Row]:
    # Watermarks can scan held receipts. Load only the runs inside the budget.
    keys = tuple(row["id"] for row in rows)
    placeholders = ",".join("?" for _ in keys)
    return connection.execute(
        f"""SELECT run.*, {_WATERMARK_COLUMNS}, CASE WHEN ended_at < ? THEN 2 ELSE 1 END AS stage
              FROM history_runs AS run WHERE id IN ({placeholders}) ORDER BY id""",
        (b, *keys),
    ).fetchall()


def _validate_batch(connection: sqlite3.Connection, batch: list[sqlite3.Row]) -> None:
    phases = _load_phase_snapshots(connection, tuple(run["id"] for run in batch))
    for run in batch:
        _validate_terminal_snapshot(run, tuple(phases[run["id"]]))
        _validate_physical_watermarks(run)


def review_history_prune(
    connection: sqlite3.Connection, cutoff_a: datetime, cutoff_b: datetime,
) -> HistoryPruneReview:
    """Stream both populations in one snapshot, joining a caller's read if held."""

    own = not connection.in_transaction
    if own:
        connection.execute("BEGIN")
    try:
        digest = hashlib.sha256()
        _section(digest, b"head", ("namisync-prune-digest-v1",))
        totals = [PruneStage(), PruneStage()]
        for batch in _batches(connection, cutoff_a, cutoff_b):
            _validate_batch(connection, batch)
            for run in batch:
                key, stage = run["id"], run["stage"]
                items = receipts = 0
                for seq, order, receipt_hash in connection.execute(_REMOVALS, (key, stage)):
                    if not receipts:
                        _section(digest, b"run", (
                            stage, key, run["run_token"], run["ended_at"],
                        ))
                    _section(digest, b"receipt", (seq, order, receipt_hash))
                    receipts += 1
                    items += order is not None
                if receipts:
                    _section(digest, b"end", (items, receipts))
                    totals[stage - 1] = totals[stage - 1].add(run["ended_at"], items, receipts)
        free_pages = connection.execute("PRAGMA freelist_count").fetchone()[0]
        page_size = connection.execute("PRAGMA page_size").fetchone()[0]
        return HistoryPruneReview(
            *totals, digest.hexdigest()[:PRUNE_TOKEN_LENGTH], free_pages * page_size,
        )
    finally:
        if own:
            connection.rollback()


def _remove_run(connection: sqlite3.Connection, run: sqlite3.Row) -> tuple[int, int]:
    key, stage = run["id"], run["stage"]
    connection.execute("DELETE FROM removed")
    connection.execute(
        f"INSERT INTO removed SELECT event_seq, item_order FROM ({_REMOVALS})", (key, stage),
    )
    items, receipts = connection.execute("SELECT count(item_order), count(*) FROM removed").fetchone()
    if not receipts:
        return 0, 0
    connection.execute(
        "INSERT INTO history_prune_marks VALUES (?, ?, ?, ?)",
        (key, stage, encode_utc(datetime.now(timezone.utc)), items),
    )
    connection.execute(
        """INSERT INTO history_prune_counts
           SELECT run_id, ?, item_type, phase, kind, result, reason, count(*)
             FROM history_events
            WHERE run_id = ? AND item_order IS NOT NULL
              AND event_seq IN (SELECT event_seq FROM removed)
            GROUP BY item_type, phase, kind, result, reason""",
        (stage, key),
    )
    deleted = connection.execute(
        "DELETE FROM history_events WHERE run_id = ? AND event_seq IN (SELECT event_seq FROM removed)",
        (key,),
    ).rowcount
    if deleted != receipts:
        raise sqlite3.IntegrityError("history prune receipt count changed")
    # The self-reference includes run_id. Only links in this run can have
    # lost a parent. Check surviving children once using the parent's PK.
    if connection.execute(
        """SELECT 1 FROM history_events AS child
            WHERE run_id = ? AND duplicate_of_seq IS NOT NULL AND NOT EXISTS (
                SELECT 1 FROM history_events AS parent
                 WHERE parent.run_id = child.run_id AND parent.event_seq = child.duplicate_of_seq
            ) LIMIT 1""",
        (key,),
    ).fetchone():
        raise sqlite3.IntegrityError("history prune left a dangling receipt")
    row = connection.execute(
        f"SELECT run.*, {_WATERMARK_COLUMNS} FROM history_runs AS run WHERE id = ?", (key,),
    ).fetchone()
    _validate_physical_watermarks(row)
    return items, deleted


def _prepare_removals(connection: sqlite3.Connection) -> None:
    # SQLite would scan every child for each parent deleted. Check surviving
    # links once per run instead. Only compaction needs a temporary folder.
    connection.setconfig(sqlite3.SQLITE_DBCONFIG_ENABLE_TRIGGER, False)
    connection.setconfig(sqlite3.SQLITE_DBCONFIG_ENABLE_FKEY, False)
    connection.execute("PRAGMA temp_store = MEMORY")
    connection.execute(
        "CREATE TEMP TABLE removed(event_seq INTEGER PRIMARY KEY, item_order INTEGER)"
    )


def _remove_batch(
    connection: sqlite3.Connection, batch: list[sqlite3.Row], totals: list[PruneStage],
) -> list[PruneStage]:
    pending = totals.copy()
    for run in batch:
        items, receipts = _remove_run(connection, run)
        if receipts:
            index = run["stage"] - 1
            pending[index] = pending[index].add(run["ended_at"], items, receipts)
    return pending


def auto_prune_batch(
    path: Path, *, database: DatabaseConnectionOwner, claim: DatabaseClaim,
    cutoff_a: datetime, cutoff_b: datetime, after: int,
) -> int | None:
    """Return the last examined run id, including runs with no removals, or None at EOF."""

    resolved = validate_database_path(path)
    require_exclusive_claim(claim, resolved, "prune requires History's held exclusive claim")
    database.require_role(resolved, history=True)
    with closing(database.open_writer(resolved, busy_timeout_ms=0)) as connection:
        # Bound the scan even across years of ineligible or already marked runs.
        ids = connection.execute(
            "SELECT id FROM history_runs WHERE id > ? ORDER BY id LIMIT ?", (after, _BATCH_RUNS),
        ).fetchall()
        if not ids:
            return None
        through = ids[-1][0]
        batch = next(_batches(connection, cutoff_a, cutoff_b, after=after, through=through), None)
        if batch is None:
            return through
        _validate_batch(connection, batch)
        _prepare_removals(connection)
        connection.execute("BEGIN IMMEDIATE")
        _remove_batch(connection, batch, [PruneStage(), PruneStage()])
        connection.commit()
        return batch[-1]["id"]


def last_pruned(connection: sqlite3.Connection) -> tuple[date, int] | None:
    """Group UTC marks by the local day of the most recent one."""

    latest = None
    items = 0
    for stamp, count in connection.execute("SELECT pruned_at, items FROM history_prune_marks"):
        day = decode_utc(stamp).astimezone().date()
        if latest is None or day > latest:
            latest, items = day, count
        elif day == latest:
            items += count
    return None if latest is None else (latest, items)


def _compact(connection: sqlite3.Connection) -> None:
    connection.execute("PRAGMA busy_timeout = 0")
    connection.execute("VACUUM")
    # A reader elsewhere can only delay this. A later checkpoint returns the space.
    connection.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()


def _finish_prune(
    connection: sqlite3.Connection, stage_one: PruneStage, stage_two: PruneStage,
) -> HistoryPruneResult:
    try:
        _compact(connection)
    except KeyboardInterrupt:
        return HistoryPruneResult(
            PruneCheck.INTERRUPTED, stage_one, stage_two, error="Compaction was interrupted.",
        )
    except (sqlite3.Error, OSError) as error:
        return HistoryPruneResult(PruneCheck.PRUNED, stage_one, stage_two, error=str(error))
    return HistoryPruneResult(PruneCheck.PRUNED, stage_one, stage_two, compacted=True)


def commit_history_prune(
    path: str | Path, *, database: DatabaseConnectionOwner, claim: DatabaseClaim,
    cutoff_a: datetime, cutoff_b: datetime, token: str,
    bind_dates: bool = False, compact_empty: bool = True,
    committing: Callable[[HistoryPruneReview], None] | None = None,
) -> HistoryPruneResult:
    """The exclusive claim excludes writers across review, commits and compaction."""

    if not is_prune_token(token):
        raise ValueError("a prune token is 32 lowercase hex digits")
    resolved = validate_database_path(path)
    require_exclusive_claim(claim, resolved, "prune requires History's held exclusive claim")
    database.require_role(resolved, history=True)
    with closing(database.open_writer(resolved)) as connection:
        review = review_history_prune(connection, cutoff_a, cutoff_b)
        expected = dated_prune_token(review.token, cutoff_a, cutoff_b) if bind_dates else review.token
        if expected != token:
            return HistoryPruneResult(PruneCheck.CHANGED)
        if not (review.stage_one.runs or review.stage_two.runs):
            if compact_empty and review.reclaimable_bytes:
                if committing is not None:
                    committing(review)
                return _finish_prune(connection, review.stage_one, review.stage_two)
            return HistoryPruneResult(PruneCheck.PRUNED)
        totals = [PruneStage(), PruneStage()]
        try:
            _prepare_removals(connection)
            for batch in _batches(connection, cutoff_a, cutoff_b):
                connection.execute("BEGIN IMMEDIATE")
                pending = _remove_batch(connection, batch, totals)
                if committing is not None:
                    committing(review)
                try:
                    connection.commit()
                    totals = pending
                except KeyboardInterrupt:
                    # A signal can arrive as COMMIT returns, before totals advance.
                    if not connection.in_transaction:
                        totals = pending
                    raise
            connection.execute("PRAGMA temp_store = DEFAULT")
            return _finish_prune(connection, *totals)
        except KeyboardInterrupt:
            connection.rollback()
            return HistoryPruneResult(PruneCheck.INTERRUPTED, *totals, error="Pruning was interrupted.")
        except (sqlite3.Error, HistoryIntegrityError, OSError) as error:
            connection.rollback()
            return HistoryPruneResult(PruneCheck.FAILED, *totals, error=str(error))
