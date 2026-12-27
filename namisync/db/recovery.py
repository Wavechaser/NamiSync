"""Single-owner desktop recovery and the side-effect-free maintenance veto."""

from __future__ import annotations

from contextlib import closing
from dataclasses import asdict, replace
from datetime import datetime
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
from threading import Lock
from typing import Callable, Iterable, Iterator
from uuid import uuid4

from namisync.core.execution import Commitment
from namisync.core.models import VolumeId
from namisync.core.pathing import fold_path_text, validate_relative_path
from namisync.core.place_identity import same_place
from namisync.core.recovery import (
    MAX_RECOVERY_TASKS, RecoveryExecution, RecoveryFolder, RecoveryRefused, RecoveryTask, RecoveryUncertain,
    MAX_RECOVERY_FRAME, RecoveryBrowse, RecoveryQueue,
)
from namisync.core.scalars import require_safe_int, require_utf16_path

from .claims import DatabaseClaim, acquire_database_claim, require_exclusive_claim
from .connections import validate_database_path


RECOVERY_NAME = "recovery.db"
# Two UTF-16 paths and a filter set, even when JSON-escaped.
_TASK_BYTES = 1024 * 1024
_SCHEMA = "CREATE TABLE tasks (position INTEGER PRIMARY KEY, body BLOB NOT NULL)"
_STORE = "CREATE TABLE owner (identity BLOB NOT NULL)"
_INPUTS = ("CREATE TABLE inputs (session TEXT, ordinal INTEGER, body BLOB NOT NULL, "
           "PRIMARY KEY(session,ordinal)) WITHOUT ROWID")
_VERSION = 2
# Bound lock time and buffering for both tiny legacy frames and large blocks.
_READ_FRAMES = 1024
_READ_BYTES = 4 * 1024 * 1024
_ID = re.compile("[0-9a-f]{32}")
_TASK = re.compile("task-[0-9a-f]{32}")


class RecoveryRejected(ValueError):
    """An image was read but is not a supported set of saved tasks."""


def recovery_path(main: Path) -> Path | None:
    """An override of either desktop main reaches that main's own store."""

    main = validate_database_path(main)
    if any(same_place(main, main.parent / name) for name in ("ledger.db", "history.db")):
        return main.parent / RECOVERY_NAME
    return None


def _exists(path: Path) -> bool:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise OSError("The saved task files must be separate local files.")
    return True


def _present(path: Path, *, writer: bool) -> bool:
    present = _exists(path)
    for suffix in ("-wal", "-shm", "-journal"):
        if _exists(Path(f"{path}{suffix}")):
            if not present or not writer or suffix != "-journal":
                raise OSError("The saved task database has unsettled sidecars.")
    if present:
        # Even a mode=ro SQLite open of a WAL database can create sidecars.
        with path.open("rb") as stream:
            header = stream.read(20)
        if header.startswith(b"SQLite format 3\0") and header[18:] != b"\1\1":
            raise RecoveryRejected("Unsupported saved task database format.")
    return present


def _encode(task: RecoveryTask) -> bytes:
    data = asdict(task)
    if task.browse is None:
        del data["browse"]
    if task.family_id is None:
        # Preserve the exact bytes covered by older queued input checksums.
        del data["family_id"]
    if task.queue is None:
        del data["queue"]
    else:
        data["queue"]["created_at"] = task.queue.created_at.isoformat()
        if task.queue.started_at is None:
            del data["queue"]["started_at"], data["queue"]["resuming"]
        else:
            data["queue"]["started_at"] = task.queue.started_at.isoformat()
    if task.ledger_instance_id is None:
        # The first format predates admission stamps.
        del data["ledger_instance_id"]
    if not task.execution_ran:
        del data["execution_ran"]
    if task.execution is None:
        del data["execution"]
    else:
        commitment = data["execution"]["commitment"]
        commitment["selection_digest"] = commitment["selection_digest"].hex()
        commitment["committed_at"] = commitment["committed_at"].isoformat()
    body = json.dumps(data, separators=(",", ":"), ensure_ascii=False).encode()
    if len(body) > _TASK_BYTES:
        raise ValueError("saved task exceeds its size limit")
    return body


def _decode(body: bytes) -> RecoveryTask:
    data = json.loads(body.decode())
    data["folders"] = tuple(
        RecoveryFolder(VolumeId(**folder["volume_id"]), folder["relative_path"])
        for folder in data["folders"]
    )
    if "browse" in data:
        browse = data["browse"]
        paths = browse["paths"]
        if (type(paths) is not list or len(paths) not in (1, 2)
                or not all(require_utf16_path(path, "Browse folder") for path in paths)
                or type(browse["record"]) is not bool):
            raise ValueError("invalid saved Browse input")
        data["browse"] = RecoveryBrowse(tuple(paths), browse["record"])
    if "execution" in data:
        execution = data["execution"]
        commitment = execution["commitment"]
        commitment["selection_digest"] = bytes.fromhex(commitment["selection_digest"])
        commitment["committed_at"] = datetime.fromisoformat(commitment["committed_at"])
        execution["commitment"] = Commitment(**commitment)
        require_safe_int(execution["revision"], "selection revision")
        if (not _ID.fullmatch(execution["plan_request_id"])
                or not re.fullmatch("[0-9a-f]{64}", commitment["plan_fingerprint"])
                or type(execution["verify_after_execute"]) is not bool):
            raise ValueError("invalid saved execution")
        data["execution"] = RecoveryExecution(**execution)
    if "queue" in data:
        queue = data["queue"]
        queue["created_at"] = datetime.fromisoformat(queue["created_at"])
        if "started_at" in queue:
            queue["started_at"] = datetime.fromisoformat(queue["started_at"])
        value = RecoveryQueue(**queue)
        if value.started_at is not None and (
            value.started_at.utcoffset() is None or value.started_at.utcoffset().total_seconds()
            or type(value.resuming) is not bool or (value.resuming and value.opening)
        ):
            raise ValueError("invalid pause")
        require_safe_int(value.order, "queue order")
        if (not data["unresolved"] or data["close_only"] or not data.get("ledger_instance_id")
                or value.created_at.utcoffset() is None or value.created_at.utcoffset().total_seconds()
                or type(value.host_key) is not str or not value.host_key
                or any(type(flag) is not bool for flag in (value.held, value.opening, value.audit_gap))):
            raise ValueError("invalid saved queue")
        if data.get("execution") is not None:
            require_utf16_path(value.source, "source")
            require_utf16_path(value.target, "target")
            if value.location_id is not None:
                raise ValueError("invalid saved execution scope")
        else:
            require_safe_int(value.location_id, "location")
            if not value.location_id or value.source is not None or value.target is not None:
                raise ValueError("invalid saved integrity scope")
        data["queue"] = value
    task = RecoveryTask(**data)
    if task.browse is not None and (
        task.folders or task.options is not None or task.queue is not None or task.unresolved
        or task.execution is not None or task.ledger_instance_id is not None or task.lost_inventory_audit is not None
        or (task.last_run is not None and (not task.browse.record or task.last_run != task.request_id))
        or (task.degraded and not task.browse.record)
    ):
        raise ValueError("invalid saved Browse task")
    if (not _TASK.fullmatch(task.task_id) or not _ID.fullmatch(task.request_id)
            or (task.family_id is not None and not _TASK.fullmatch(task.family_id))
            or not _ID.fullmatch(task.session_id)
            or any(type(flag) is not bool for flag in (task.unresolved, task.close_only, task.degraded, task.execution_ran))
            or (task.execution_ran and (task.last_run is None or task.options is None))
            or task.lost_inventory_audit not in (None, "scan", "check")
            or (task.predecessor_id is None) != (task.predecessor_session is None)
            or (task.predecessor_id is not None and not _TASK.fullmatch(task.predecessor_id))
            or task.task_id == task.predecessor_id
            or any(token is not None and not _ID.fullmatch(token) for token in (
                task.predecessor_session, task.predecessor_run, task.last_run, task.ledger_instance_id,
            ))
            or type(task.kind) is not str
            or (task.browse is None and len(task.folders) != (1 if task.options is None else 2))
            or (task.options is not None and type(task.options) is not str)
            or any(validate_relative_path(f.relative_path, allow_root=True) != f.relative_path
                   for f in task.folders)
            or _encode(task) != body):
        raise ValueError("invalid saved task")
    return task


def _tasks(conn: sqlite3.Connection) -> Iterator[RecoveryTask]:
    conn.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, _TASK_BYTES + 1024)
    conn.execute("PRAGMA trusted_schema=OFF")
    version, = conn.execute("PRAGMA user_version").fetchone()
    schema = conn.execute("SELECT sql FROM sqlite_schema ORDER BY rowid LIMIT 4").fetchall()
    if (version, schema) not in ((1, [(_SCHEMA,)]), (_VERSION, [(_SCHEMA,), (_STORE,), (_INPUTS,)])):
        raise RecoveryRejected("Unsupported saved task database schema.")
    if version == _VERSION and conn.execute(
        "SELECT typeof(identity),length(identity) FROM owner LIMIT 2"
    ).fetchall() != [("blob", 16)]:
        raise RecoveryRejected("Invalid saved task owner.")
    seen = set()
    orders = set()
    for index, (position, body) in enumerate(conn.execute(
        "SELECT position,body FROM tasks ORDER BY position"
    )):
        try:
            if index >= MAX_RECOVERY_TASKS or index != position:
                raise ValueError("invalid rail position")
            task = _decode(body)
            if task.queue is not None:
                if version == 1 or task.queue.order in orders:
                    raise ValueError("invalid queue order")
                orders.add(task.queue.order)
            if task.task_id in seen:
                raise ValueError("duplicate task")
            seen.add(task.task_id)
        except (TypeError, ValueError, KeyError, AttributeError, RecursionError) as error:
            raise RecoveryRejected("Invalid saved task record.") from error
        yield task


def _blocks(task: RecoveryTask, location: tuple[VolumeId, str] | None) -> bool:
    if location is None:
        return task.queue is not None and not task.queue.resuming
    return location is not None and task.unresolved and any(
        (folder.volume_id, fold_path_text(folder.relative_path)) == location for folder in task.folders
    )


def saved_work_blocks(
    main: Path, claim: DatabaseClaim, *, location: tuple[VolumeId, str] | None = None,
) -> bool:
    """One private read under the affected main's claim. Never open a writer."""

    require_exclusive_claim(claim, main, "maintenance needs the database's exclusive claim")
    path = recovery_path(main)
    if path is None:
        return False
    try:
        if not _present(path, writer=False):
            return False
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=0)) as conn:
            conn.execute("BEGIN")
            return any(_blocks(task, location) for task in _tasks(conn))
    except (OSError, sqlite3.Error, RecoveryRejected) as error:
        raise OSError(
            "Saved tasks could not be checked. They must be checked in the desktop app first."
        ) from error


def _add_inputs(conn: sqlite3.Connection) -> None:
    conn.execute(_STORE)
    conn.execute("INSERT INTO owner VALUES (?)", (uuid4().bytes,))
    conn.execute(_INPUTS)
    conn.execute(f"PRAGMA user_version={_VERSION}")


def _checksum(conn: sqlite3.Connection, task: RecoveryTask):
    identity, = conn.execute("SELECT identity FROM owner").fetchone()
    admitted = replace(task, queue=replace(task.queue, held=False, opening=False, audit_gap=False, resuming=False))
    return sha256(b"NamiSync queued input v1\0" + identity + _encode(admitted))


def _create(path: Path) -> None:
    with closing(sqlite3.connect(path, timeout=0)) as conn:
        conn.execute("BEGIN")
        conn.execute(_SCHEMA)
        _add_inputs(conn)
        conn.commit()


def _image(path: Path) -> tuple[int, int, bytes]:
    with path.open("rb") as stream:
        info = os.fstat(stream.fileno())
        return info.st_dev, info.st_ino, file_digest(stream, "sha256").digest()


def _write_tasks(
    conn: sqlite3.Connection, expected: tuple[RecoveryTask, ...], desired: tuple[RecoveryTask, ...],
) -> None:
    conn.execute("DELETE FROM tasks WHERE position >= ?", (len(desired),))
    conn.executemany(
        "INSERT OR REPLACE INTO tasks VALUES (?,?)",
        ((i, _encode(task)) for i, task in enumerate(desired)
         if i >= len(expected) or expected[i] != task),
    )
    if tuple(_tasks(conn)) != desired:
        raise ValueError("saved task round trip failed")


def _replace_image(path: Path, image: tuple[int, int, bytes], desired: tuple[RecoveryTask, ...]) -> None:
    temporary = path.with_name(f"{RECOVERY_NAME}.{uuid4().hex}.tmp")
    try:
        _create(temporary)
        if desired:
            with closing(sqlite3.connect(temporary, timeout=0)) as conn:
                _write_tasks(conn, (), desired)
                conn.commit()
        if image != _image(path) or any(_exists(Path(f"{path}{s}")) for s in ("-wal", "-shm", "-journal")):
            raise RecoveryRejected("The saved task database changed during review.")
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


class DesktopRecovery:
    """The owner claim outlives every connection, including a rejected open."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = Lock()
        _exists(Path(f"{path}.claim"))
        _exists(path)
        self._owner = acquire_database_claim(path, exclusive=True)
        self._missing = False

    def close(self) -> None:
        with self._lock:
            self._owner.release()

    def _connect(self) -> sqlite3.Connection:
        if not self._owner.held:
            raise RuntimeError("saved task owner is closed")
        return sqlite3.connect(self.path.as_uri() + "?mode=rw", uri=True, timeout=0)

    def publish(self) -> None:
        """Only a ready pair needs a new store. Never overwrite a late arrival."""

        if not self._missing:
            return
        root = self.path.parent
        with (
            acquire_database_claim(root / "ledger.db", exclusive=False),
            acquire_database_claim(root / "history.db", exclusive=False),
        ):
            temporary = self.path.with_name(f"{RECOVERY_NAME}.{uuid4().hex}.tmp")
            try:
                _create(temporary)
                temporary.rename(self.path)
                self._missing = False
            finally:
                temporary.unlink(missing_ok=True)

    def prepare(
        self, validate: Callable[[RecoveryTask], None], confirm: Callable[[], bool],
    ) -> tuple[RecoveryTask, ...]:
        """Inspect before pair creation. Only proven damage or rejection allows discard."""

        root = self.path.parent
        with (
            acquire_database_claim(root / "ledger.db", exclusive=False),
            acquire_database_claim(root / "history.db", exclusive=False),
        ):
            try:
                if not _present(self.path, writer=True):
                    self._missing = True
                    return ()
                tasks = self.read()
                for task in tasks:
                    validate(task)
                return tasks
            except sqlite3.Error as error:
                if getattr(error, "sqlite_errorcode", -1) & 255 not in (
                    sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB, sqlite3.SQLITE_TOOBIG,
                ):
                    raise
            except RecoveryRejected:
                pass
            if any(_exists(Path(f"{self.path}{s}")) for s in ("-wal", "-shm", "-journal")):
                raise OSError("Cannot discard a saved task database with unsettled sidecars.")
            image = _image(self.path)
            if not confirm():
                raise RecoveryRejected("Saved tasks were left unchanged.")
            _replace_image(self.path, image, ())
            return ()

    def discard_blockers(self, confirm: Callable[[], bool]) -> None:
        """For a broken pair only. Recheck the reviewed set in the transaction."""

        if self._missing:
            return
        expected = self.read()
        remaining = tuple(task for task in expected if not _blocks(task, None))
        if expected == remaining:
            return
        if not confirm():
            raise RecoveryRefused("Saved tasks were left unchanged.")
        self.commit(expected, remaining)

    def read(self) -> tuple[RecoveryTask, ...]:
        with self._lock, closing(self._connect()) as conn:
            conn.execute("BEGIN")
            return tuple(_tasks(conn))

    def _retire_damaged(
        self, expected: tuple[RecoveryTask, ...], desired: tuple[RecoveryTask, ...],
    ) -> None:
        # The failed DELETE may have rolled back the whole transaction.
        # Keep other sessions' inputs in place until the last one retires.
        if not _present(self.path, writer=False):
            raise RecoveryUncertain("Saved tasks changed during review.")
        with closing(self._connect()) as conn:
            conn.execute("BEGIN IMMEDIATE")
            if tuple(_tasks(conn)) != expected:
                raise RecoveryUncertain("Saved tasks changed during review.")
            if any(task.queue is not None for task in desired):
                _write_tasks(conn, expected, desired)
                self._commit(conn)
                return
            image = _image(self.path)
        _replace_image(self.path, image, desired)

    def commit(
        self, expected: tuple[RecoveryTask, ...], desired: tuple[RecoveryTask, ...],
        body: Iterable[bytes] | None = None,
    ) -> None:
        if len(desired) > MAX_RECOVERY_TASKS:
            raise RecoveryRefused("Saved task capacity is exhausted.")
        with self._lock:
            try:
                with closing(self._connect()) as conn:
                    conn.execute("BEGIN IMMEDIATE")
                    if tuple(_tasks(conn)) != expected:
                        raise RecoveryUncertain("Saved tasks changed during review.")
                    before = {task.session_id: task for task in expected if task.queue is not None}
                    after = {task.session_id: task for task in desired if task.queue is not None}
                    if before or after:
                        if conn.execute("PRAGMA user_version").fetchone() == (1,):
                            _add_inputs(conn)
                        replaced = {key for key in before.keys() & after.keys()
                                    if before[key].queue.resuming and not after[key].queue.resuming}
                        try:
                            if not after:
                                # Also remove any previously unreachable frames.
                                conn.execute("DELETE FROM inputs")
                            else:
                                for session in (before.keys() - after.keys()) | replaced:
                                    conn.execute("DELETE FROM inputs WHERE session=?", (session,))
                        except sqlite3.Error as error:
                            if (getattr(error, "sqlite_errorcode", -1) & 255 != sqlite3.SQLITE_CORRUPT
                                    or replaced or after.keys() - before.keys()):
                                raise
                            conn.close()
                            return self._retire_damaged(expected, desired)
                        for session in (after.keys() - before.keys()) | replaced:
                            if body is None:
                                raise ValueError("missing saved input")
                            digest = _checksum(conn, after[session])
                            for ordinal, frame in enumerate(body):
                                if len(frame) > MAX_RECOVERY_FRAME:
                                    raise ValueError("saved input exceeds its frame limit")
                                digest.update(len(frame).to_bytes(4))
                                digest.update(frame)
                                conn.execute("INSERT INTO inputs VALUES (?,?,?)", (session, ordinal, frame))
                            conn.execute("INSERT INTO inputs VALUES (?,-1,?)", (session, digest.digest()))
                    _write_tasks(conn, expected, desired)
                    self._commit(conn)
            except (sqlite3.Error, OSError, ValueError) as error:
                # The failed connection is closed first. A fresh owner read
                # distinguishes a refusal from a lost acknowledgement.
                try:
                    with closing(self._connect()) as check:
                        check.execute("BEGIN")
                        current = tuple(_tasks(check))
                except (sqlite3.Error, OSError, ValueError):
                    current = None
                if current == desired:
                    return
                if current == expected:
                    raise RecoveryRefused("Could not save the task change. Try again.") from error
                raise RecoveryUncertain("Could not confirm the saved task change.") from error

    def load(self, task: RecoveryTask) -> Iterator[bytes]:
        """Read a marked input in short transactions. Only exhaustion verifies it."""
        index = 0
        done = False
        try:
            while not done:
                reading_input = False
                frames = []
                size = 0
                with self._lock, closing(self._connect()) as conn, closing(conn.cursor()) as rows:
                    conn.execute("BEGIN")
                    if not task.queue.opening or task not in tuple(_tasks(conn)):
                        raise RecoveryUncertain("Saved work changed while opening.")
                    conn.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, MAX_RECOVERY_FRAME + 1024)
                    if not index:
                        digest = _checksum(conn, task)
                        reading_input = True
                        rows.execute(
                            "SELECT ordinal,body FROM inputs WHERE session=? ORDER BY ordinal", (task.session_id,),
                        )
                        receipt = next(rows, None)
                    else:
                        reading_input = True
                        rows.execute(
                            "SELECT ordinal,body FROM inputs WHERE session=? AND ordinal>? ORDER BY ordinal",
                            (task.session_id, index - 1),
                        )
                    for ordinal, frame in rows:
                        if ordinal != index or type(frame) is not bytes or len(frame) > MAX_RECOVERY_FRAME:
                            raise ValueError("invalid saved input frame")
                        frames.append(frame)
                        index += 1
                        size += len(frame)
                        if size >= _READ_BYTES or len(frames) >= _READ_FRAMES:
                            break
                    else:
                        done = True
                for frame in frames:
                    digest.update(len(frame).to_bytes(4))
                    digest.update(frame)
                    yield frame
            if receipt != (-1, digest.digest()):
                raise ValueError("saved input is missing or changed")
        except (sqlite3.Error, OSError) as error:
            if reading_input and getattr(error, "sqlite_errorcode", -1) & 255 == sqlite3.SQLITE_CORRUPT:
                raise ValueError("corrupt saved input") from error
            if getattr(error, "sqlite_errorcode", None) == sqlite3.SQLITE_TOOBIG:
                raise ValueError("oversized saved input") from error
            raise RecoveryRefused("Could not read saved work. Try again.") from error

    @staticmethod
    def _commit(conn: sqlite3.Connection) -> None:
        conn.commit()
