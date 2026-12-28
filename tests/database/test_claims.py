from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from dataclasses import replace
import sqlite3
import ctypes
import os
from pathlib import Path
from queue import Empty, Queue
import signal
import subprocess
import sys
from threading import Thread
from time import monotonic, sleep
from typing import Iterator

import pytest

import namisync.db.claims as claims_module
import namisync.db.recovery as recovery_module
from namisync.core.models import VolumeId
from namisync.core.recovery import RecoveryBrowse, RecoveryFolder, RecoveryRefused, RecoveryTask, RecoveryUncertain
from namisync.db.recovery import DesktopRecovery, RecoveryRejected, saved_work_blocks
from namisync.core.events import CORE_EVENT_SCHEMA_VERSION, Envelope, StateChanged
from namisync.core.session import (
    OperationResult,
    SessionId,
    SessionRecord,
    SessionState,
)
from namisync.db.claims import (
    DatabaseClaimRefused,
    DatabaseInUse,
    DatabaseMaintenanceActive,
    acquire_database_claim,
    claim_path,
    hold_maintenance_claims,
    require_database_writable,
)
from namisync.db.contracts import (
    DatabaseConnectionOwner,
    probe_database_file_contract,
)
from namisync.db.history import HistoryContext, HistoryRepository, HistoryStore
from namisync.db.recorder import LedgerRecorder
from namisync.db.repositories import LedgerRepository
from namisync.db.schema import DatabaseAdmissionError, initialize_history, initialize_ledger
from namisync.db.writer import RecordingError, TokenConflictError
from namisync.workflows.database_pair import (
    DatabasePairState,
    initialize_database_pair,
    validate_database_pair,
)

from _db_fixtures import FakeClock, NOW


pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows LockFileEx claims")

_PROJECT_ROOT = Path(__file__).parents[2]
_WAIT_SECONDS = 10.0


def test_recovery_owner_is_exclusive_across_aliases_and_released_on_death(tmp_path):
    path = tmp_path / "recovery.db"
    child = _Process("""
from pathlib import Path
import sys
from namisync.db.recovery import DesktopRecovery
owner = DesktopRecovery(Path(sys.argv[1]))
print('owned', flush=True)
sys.stdin.read()
""", str(path))
    try:
        assert child.read() == "owned"
        with pytest.raises(DatabaseInUse):
            DesktopRecovery(tmp_path / "RECOVERY.DB")
        assert not path.exists()
    finally:
        child.kill()
    _eventually_exclusive(path)
    with closing(DesktopRecovery(path)) as owner:
        owner.prepare(lambda task: None, pytest.fail)
        owner.publish()
        assert owner.read() == ()
        with pytest.raises(DatabaseInUse):
            DesktopRecovery(path)


def test_recovery_only_the_owner_repairs_and_confirms_the_same_image(tmp_path):
    path = tmp_path / "recovery.db"
    path.write_bytes(b"damaged")
    with closing(DesktopRecovery(path)) as owner:
        with pytest.raises(RecoveryRejected):
            owner.prepare(lambda task: None, lambda: False)
        assert path.read_bytes() == b"damaged"

        def changed():
            path.write_bytes(b"another image")
            return True

        with pytest.raises(RecoveryRejected, match="changed"):
            owner.prepare(lambda task: None, changed)
        assert path.read_bytes() == b"another image"
        owner.prepare(lambda task: None, lambda: True)
        assert owner.read() == ()


def test_commit_reconciles_exact_state_or_keeps_uncertainty(tmp_path, monkeypatch):
    path = tmp_path / "recovery.db"
    task = RecoveryTask("task-" + "1"*32, (RecoveryFolder(VolumeId("1", "NTFS"), ""),),
                        None, "inventory", "2"*32, "3"*32, True)
    with closing(DesktopRecovery(path)) as owner:
        owner.prepare(lambda task: None, pytest.fail)
        owner.publish()
        def fail(conn):
            raise sqlite3.OperationalError("disk full")

        def lose_ack(conn):
            conn.commit()
            raise OSError("ack")

        monkeypatch.setattr(owner, "_commit", fail)
        with pytest.raises(RecoveryRefused):
            owner.commit((), (task,))
        assert owner.read() == ()
        monkeypatch.setattr(owner, "_commit", lose_ack)
        owner.commit((), (task,))
        assert owner.read() == (task,)
        with pytest.raises(RecoveryUncertain):
            owner.commit((), (replace(task, unresolved=False),))
        owner.commit((task,), ())
        assert owner.read() == ()


@pytest.mark.parametrize("change", ["owner", "frame", "oversize", "revision"])
def test_queue_frames_belong_only_to_the_exact_admission_and_store(tmp_path, change):
    from namisync.core.recovery import MAX_RECOVERY_FRAME, RecoveryQueue
    path = tmp_path / "recovery.db"
    queue = RecoveryQueue(3, NOW, "host", None, None, 1, opening=True)
    task = RecoveryTask("task-" + "1"*32, (RecoveryFolder(VolumeId("1", "NTFS"), ""),),
                        None, "verify", "2"*32, "3"*32, True, ledger_instance_id="4"*32, queue=queue)
    with closing(DesktopRecovery(path)) as store:
        store.prepare(lambda item: None, pytest.fail)
        store.publish()
        store.commit((), (task,), [b"first", b"second"])
        # The original queued format has no family field, even as JSON null.
        with closing(sqlite3.connect(path)) as conn:
            assert b'"family_id"' not in conn.execute("SELECT body FROM tasks").fetchone()[0]
        assert store.read()[0].history_family == task.task_id
        assert tuple(store.load(task)) == (b"first", b"second")
        if change == "revision":
            revised = replace(task, queue=replace(queue, order=4))
            store.commit((task,), (revised,))
            task = revised
        else:
            with closing(sqlite3.connect(path)) as conn:
                if change == "owner":
                    conn.execute("UPDATE owner SET identity=randomblob(16)")
                else:
                    length = 4 if change == "frame" else MAX_RECOVERY_FRAME + 8192
                    conn.execute("UPDATE inputs SET body=zeroblob(?) WHERE ordinal=1", (length,))
                conn.commit()
        assert store.read() == (task,)
        with pytest.raises(ValueError):
            tuple(store.load(task))
        store.commit((task,), ())
        with closing(sqlite3.connect(path)) as conn:
            assert conn.execute("SELECT count(*) FROM inputs").fetchone() == (0,)


def test_second_pause_replaces_the_input_atomically_for_the_same_session(tmp_path):
    from namisync.core.recovery import RecoveryQueue
    queue = RecoveryQueue(3, NOW, "host", None, None, 1, held=True, started_at=NOW)
    task = RecoveryTask("task-" + "1"*32, (RecoveryFolder(VolumeId("1", "NTFS"), ""),),
                        None, "verify", "2"*32, "3"*32, True, ledger_instance_id="4"*32, queue=queue)
    with closing(DesktopRecovery(tmp_path / "recovery.db")) as store:
        store.prepare(lambda item: None, pytest.fail)
        store.publish()
        store.commit((), (task,), [b"first", b"old suffix"])
        with acquire_database_claim(tmp_path / "ledger.db", exclusive=True) as claim:
            assert saved_work_blocks(tmp_path / "ledger.db", claim)
            used = replace(task, queue=replace(queue, resuming=True))
            store.commit((task,), (used,))
            assert not saved_work_blocks(tmp_path / "ledger.db", claim)
            with pytest.raises(RecoveryRefused):
                store.commit((used,), (task,))
            assert store.read() == (used,)
            store.commit((used,), (task,), [b"second"])
            assert saved_work_blocks(tmp_path / "ledger.db", claim)
            opened = replace(task, queue=replace(queue, opening=True))
            store.commit((task,), (opened,))
            assert tuple(store.load(opened)) == (b"second",)


def _damage_first_input_page(path):
    with closing(sqlite3.connect(path)) as conn:
        size, = conn.execute("PRAGMA page_size").fetchone()
        page, = conn.execute("SELECT rootpage FROM sqlite_schema WHERE name='inputs'").fetchone()
    with path.open("r+b") as stream:
        # Follow the leftmost child of each interior index page to the first session.
        while True:
            offset = (page - 1) * size
            stream.seek(offset)
            data = stream.read(size)
            if data[0] == 10:
                break
            assert data[0] == 2
            first = int.from_bytes(data[12:14])
            page = int.from_bytes(data[first:first + 4])
        stream.seek(offset)
        stream.write(b"\0")


@pytest.fixture
def opened_pause():
    from namisync.core.recovery import RecoveryQueue
    queue = RecoveryQueue(3, NOW, "host", None, None, 1, held=True, started_at=NOW, opening=True)
    return RecoveryTask("task-" + "1"*32, (RecoveryFolder(VolumeId("1", "NTFS"), ""),),
                        None, "verify", "2"*32, "3"*32, True, ledger_instance_id="4"*32, queue=queue)


def test_browse_record_is_separate_from_bound_setup_and_old_queue_checksums(tmp_path, opened_pause):
    browse = RecoveryBrowse((str(tmp_path), str(tmp_path / "B")), False)
    task = RecoveryTask("task-" + "5"*32, (), None, "comparison", "6"*32, "7"*32, False, browse=browse)
    with closing(DesktopRecovery(tmp_path / "recovery.db")) as store:
        store.prepare(lambda item: None, pytest.fail)
        store.publish()
        store.commit((), (opened_pause,), [b"legacy"])
        store.commit((opened_pause,), (task, opened_pause))
        assert store.read() == (task, opened_pause)
        with closing(sqlite3.connect(store.path)) as conn:
            assert b'"browse"' not in conn.execute("SELECT body FROM tasks WHERE position=1").fetchone()[0]
        assert tuple(store.load(opened_pause)) == (b"legacy",)
        for invalid in (
            replace(task, folders=opened_pause.folders), replace(task, options="{}"),
            replace(task, unresolved=True), replace(task, last_run=task.request_id),
            replace(task, browse=replace(browse, record=1)),
            replace(task, browse=RecoveryBrowse((), False)),
            replace(task, browse=RecoveryBrowse(("",), False)),
            replace(task, browse=RecoveryBrowse(("X\0Y",), False)),
            replace(task, browse=RecoveryBrowse(("𐐀" * 16384,), False)),
            replace(opened_pause, browse=browse),
        ):
            with pytest.raises(RecoveryRefused):
                store.commit((task, opened_pause), (invalid,))
        assert tuple(store.load(opened_pause)) == (b"legacy",)


def test_sibling_can_commit_between_saved_input_frames(tmp_path, opened_pause):
    task = opened_pause
    other = replace(task, task_id="task-" + "5"*32, session_id="6"*32, request_id="7"*32,
                    queue=replace(task.queue, order=4))
    body = tuple(index.to_bytes(4) for index in range(2300))
    with closing(DesktopRecovery(tmp_path / "recovery.db")) as store:
        store.prepare(lambda item: None, pytest.fail)
        store.publish()
        store.commit((), (task,), body)
        with ThreadPoolExecutor(1) as pool, closing(store.load(task)) as frames:
            assert next(frames) == body[0]
            pool.submit(store.commit, (task,), (task, other), [b"other"]).result(timeout=3)
            assert tuple(frames) == body[1:]
        assert tuple(store.load(other)) == (b"other",)


def test_read_window_cannot_skip_an_invalid_ordinal(tmp_path, opened_pause, monkeypatch):
    monkeypatch.setattr(recovery_module, "_READ_FRAMES", 1)
    with closing(DesktopRecovery(tmp_path / "recovery.db")) as store:
        store.prepare(lambda item: None, pytest.fail)
        store.publish()
        store.commit((), (opened_pause,), [b"head", b"tail"])
        with closing(sqlite3.connect(store.path)) as conn:
            conn.execute("INSERT INTO inputs VALUES (?,0.5,?)", (opened_pause.session_id, b"extra"))
            conn.commit()
        with pytest.raises(ValueError, match="invalid saved input frame"):
            tuple(store.load(opened_pause))


def test_read_window_keeps_the_initial_checksum(tmp_path, opened_pause, monkeypatch):
    task = opened_pause
    monkeypatch.setattr(recovery_module, "_READ_BYTES", 4)
    with closing(DesktopRecovery(tmp_path / "recovery.db")) as store:
        store.prepare(lambda item: None, pytest.fail)
        store.publish()
        store.commit((), (task,), [b"head", b"old"])
        with closing(store.load(task)) as frames:
            assert next(frames) == b"head"
            used = replace(task, queue=replace(task.queue, resuming=True, opening=False))
            store.commit((task,), (used,))
            store.commit((used,), (task,), [b"head", b"new"])
            with pytest.raises(ValueError, match="missing or changed"):
                tuple(frames)
        assert tuple(store.load(task)) == (b"head", b"new")


def test_retire_damaged_input_preserves_readable_sibling_until_its_own_retirement(tmp_path, opened_pause):
    task = opened_pause
    other = replace(task, task_id="task-" + "5"*32, session_id="6"*32, request_id="7"*32,
                    queue=replace(task.queue, order=4))
    retired = replace(task, queue=None)
    with closing(DesktopRecovery(tmp_path / "recovery.db")) as store:
        store.prepare(lambda item: None, pytest.fail)
        store.publish()
        store.commit((), (task,), [b"a"*600] * 30)
        store.commit((task,), (task, other), [b"other"])
        _damage_first_input_page(store.path)
        with pytest.raises(ValueError) as damaged:
            tuple(store.load(task))
        assert damaged.value.__cause__.sqlite_errorcode & 255 == sqlite3.SQLITE_CORRUPT
        assert tuple(store.load(other)) == (b"other",)
        store.commit((task, other), (retired, other))
        assert store.read() == (retired, other)
        assert tuple(store.load(other)) == (b"other",)
        store.commit((retired, other), (retired,))
        assert store.read() == (retired,)
        with closing(sqlite3.connect(store.path)) as conn:
            assert conn.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        store.commit((retired,), (retired, other), [b"fresh"])
        assert tuple(store.load(other)) == (b"fresh",)


def test_refused_input_access_never_retires_or_repairs_a_pause(tmp_path, opened_pause, monkeypatch):
    with closing(DesktopRecovery(tmp_path / "recovery.db")) as store:
        store.prepare(lambda item: None, pytest.fail)
        store.publish()
        store.commit((), (opened_pause,), [b"first"])
        connect = store._connect

        def refused():
            conn = connect()
            conn.set_authorizer(lambda action, table, *args:
                                sqlite3.SQLITE_DENY if table == "inputs" else sqlite3.SQLITE_OK)
            return conn

        with monkeypatch.context() as patch:
            patch.setattr(store, "_connect", refused)
            with pytest.raises(RecoveryRefused, match="read"):
                tuple(store.load(opened_pause))
            with pytest.raises(RecoveryRefused, match="save"):
                store.commit((opened_pause,), ())
        assert store.read() == (opened_pause,)
        assert tuple(store.load(opened_pause)) == (b"first",)


@pytest.mark.parametrize("failure", ("changed", "sidecar", "replace", "lost_ack"))
def test_damaged_input_repair_confirms_the_same_store_and_reconciles_commit(
    tmp_path, opened_pause, monkeypatch, failure,
):
    path = tmp_path / "recovery.db"
    before, after = (opened_pause,), (replace(opened_pause, queue=None),)
    with closing(DesktopRecovery(path)) as store:
        store.prepare(lambda item: None, pytest.fail)
        store.publish()
        store.commit((), before, [b"first"])
        _damage_first_input_page(path)
        original = path.read_bytes()
        create, rename = recovery_module._create, os.replace
        attempted = []

        def interfere(temporary):
            create(temporary)
            attempted.append(temporary)
            if failure == "changed":
                path.write_bytes(original + b"changed")
            if failure == "sidecar":
                (tmp_path / "recovery.db-shm").touch()

        def replace_image(source, target):
            assert failure in ("replace", "lost_ack")
            if failure == "lost_ack":
                rename(source, target)
            raise OSError("replacement refused or acknowledgement lost")

        monkeypatch.setattr(recovery_module, "_create", interfere)
        monkeypatch.setattr(os, "replace", replace_image)
        if failure == "lost_ack":
            store.commit(before, after)
            assert store.read() == after
        else:
            with pytest.raises(RecoveryRefused):
                store.commit(before, after)
            assert path.read_bytes() == original + (b"changed" if failure == "changed" else b"")
            assert store.read() == before
        assert len(attempted) == 1 and not attempted[0].exists()


def test_maintenance_never_creates_or_repairs_recovery(tmp_path):
    path = tmp_path / "recovery.db"
    main = tmp_path / "history.db"
    with acquire_database_claim(main, exclusive=True) as claim:
        assert not saved_work_blocks(main, claim)
        assert not list(tmp_path.glob("recovery*"))
    with closing(DesktopRecovery(path)) as owner:
        owner.prepare(lambda task: None, pytest.fail)
        owner.publish()
    with acquire_database_claim(main, exclusive=True) as claim:
        with closing(sqlite3.connect(path)) as writer:
            writer.execute("BEGIN EXCLUSIVE")
            with pytest.raises(OSError):
                saved_work_blocks(main, claim)
        journal = Path(f"{path}-journal")
        journal.write_bytes(b"hot")
        with pytest.raises(OSError):
            saved_work_blocks(main, claim)
        assert journal.read_bytes() == b"hot"
        journal.unlink()
        with closing(sqlite3.connect(path)) as writer:
            assert writer.execute("PRAGMA journal_mode=WAL").fetchone() == ("wal",)
        with pytest.raises(OSError):
            saved_work_blocks(main, claim)
        assert not list(tmp_path.glob("recovery.db-*"))


_HOLDER = """
import sys
from namisync.db.claims import DatabaseClaimRefused, acquire_database_claim
try:
    claim = acquire_database_claim(sys.argv[1], exclusive=sys.argv[2] == "exclusive")
except DatabaseClaimRefused as error:
    print("refused " + type(error).__name__, flush=True)
    sys.exit(0)
print("acquired", flush=True)
sys.stdin.readline()
claim.release()
print("released", flush=True)
sys.stdin.read()
"""
_SLEEPING_HOLDER = """
import sys, time
from namisync.db.claims import acquire_database_claim
claim = acquire_database_claim(sys.argv[1], exclusive=False)
print("acquired", flush=True)
time.sleep(60)
"""
_SPAWNING_HOLDER = """
import subprocess, sys
from namisync.db.claims import acquire_database_claim
claim = acquire_database_claim(sys.argv[1], exclusive=True)
child = subprocess.Popen(
    [sys.executable, "-c", sys.argv[3], sys.argv[2]],
    stdin=subprocess.DEVNULL, close_fds=False,
)
print(f"grandchild {child.pid}", flush=True)
sys.stdin.read()
"""


class _Process:
    """A claim-holding child with pipe-synchronized, bounded reads."""

    def __init__(self, *arguments: str) -> None:
        self.process = subprocess.Popen(
            [sys.executable, "-c", *arguments],
            cwd=_PROJECT_ROOT,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        self._lines: Queue[str] = Queue()
        Thread(target=self._pump, daemon=True).start()

    def _pump(self) -> None:
        assert self.process.stdout is not None
        for line in self.process.stdout:
            self._lines.put(line.strip())

    def read(self) -> str:
        try:
            return self._lines.get(timeout=_WAIT_SECONDS)
        except Empty:
            pytest.fail("claim child did not answer within the bound")

    def release(self) -> None:
        assert self.process.stdin is not None
        self.process.stdin.write("release\n")
        self.process.stdin.flush()
        assert self.read() == "released"

    def kill(self) -> None:
        if self.process.poll() is None:
            self.process.kill()
        self.process.wait(_WAIT_SECONDS)


@contextmanager
def _holder(main: Path, mode: str, *, expect: str = "acquired") -> Iterator[_Process]:
    child = _Process(_HOLDER, str(main), mode)
    try:
        assert child.read() == expect
        yield child
    finally:
        child.kill()


def _eventually_exclusive(main: Path) -> None:
    # Windows may unlock a dead holder's range slightly after the process exits.
    deadline = monotonic() + _WAIT_SECONDS
    while True:
        try:
            acquire_database_claim(main, exclusive=True).release()
            return
        except DatabaseInUse:
            if monotonic() >= deadline:
                raise
            sleep(0.02)


def _record(session_id: str = "1" * 32) -> SessionRecord:
    return SessionRecord(
        SessionId(session_id), "sync", SessionState.PENDING, (), b"opaque", True, 1, NOW,
    )


def _paused(record: SessionRecord) -> Envelope:
    # A pause is a flush barrier, so the observer writes its run row here.
    return Envelope(
        record.session_id, 1, NOW, CORE_EVENT_SCHEMA_VERSION,
        StateChanged(SessionState.PAUSED),
    )


def _sqlite_artifacts(main: Path) -> list[Path]:
    return [
        Path(f"{main}{suffix}") for suffix in ("", "-wal", "-shm", "-journal")
        if os.path.lexists(f"{main}{suffix}")
    ]


def test_refusals_are_typed_database_admission_errors() -> None:
    assert issubclass(DatabaseClaimRefused, DatabaseAdmissionError)
    assert issubclass(DatabaseMaintenanceActive, DatabaseClaimRefused)
    assert issubclass(DatabaseInUse, DatabaseClaimRefused)
    assert not issubclass(DatabaseMaintenanceActive, DatabaseInUse)
    assert not issubclass(DatabaseInUse, DatabaseMaintenanceActive)


def test_two_processes_hold_shared_claims_together(tmp_path: Path) -> None:
    main = tmp_path / "ledger.db"
    with _holder(main, "shared"), _holder(main, "shared"):
        with pytest.raises(DatabaseInUse, match="in use by NamiSync work") as refused:
            acquire_database_claim(main, exclusive=True)
        assert refused.value.path == main
    assert claim_path(main).is_file()
    assert _sqlite_artifacts(main) == []


def test_exclusive_is_refused_under_a_shared_holder_and_granted_after_release(
    tmp_path: Path,
) -> None:
    main = tmp_path / "ledger.db"
    with _holder(main, "shared") as holder:
        with pytest.raises(DatabaseInUse):
            acquire_database_claim(main, exclusive=True)
        holder.release()
        claim = acquire_database_claim(main, exclusive=True)
        try:
            assert claim.exclusive
        finally:
            claim.release()


def test_shared_is_refused_without_waiting_under_an_exclusive_holder(tmp_path: Path) -> None:
    main = tmp_path / "history.db"
    with _holder(main, "exclusive"):
        # A waiting acquisition would block forever; bound it so a regression
        # fails instead of hanging the suite.
        outcome: list[BaseException] = []

        def acquire() -> None:
            try:
                acquire_database_claim(main, exclusive=False).release()
            except BaseException as error:
                outcome.append(error)

        attempt = Thread(target=acquire, daemon=True)
        attempt.start()
        attempt.join(2.0)
        assert not attempt.is_alive(), "a shared claim waited for the exclusive holder"
        assert len(outcome) == 1 and isinstance(outcome[0], DatabaseMaintenanceActive)
        assert "refused, not queued" in str(outcome[0])
        with _holder(main, "shared", expect="refused DatabaseMaintenanceActive"):
            pass
        with _holder(main, "exclusive", expect="refused DatabaseInUse"):
            pass


@pytest.mark.parametrize("mode", ["shared", "exclusive"])
def test_a_killed_holder_releases_its_claim(tmp_path: Path, mode: str) -> None:
    main = tmp_path / "ledger.db"
    with _holder(main, mode) as holder:
        with pytest.raises(DatabaseInUse):
            acquire_database_claim(main, exclusive=True)
        holder.kill()
        _eventually_exclusive(main)


def test_a_claim_handle_is_not_inheritable(tmp_path: Path) -> None:
    with acquire_database_claim(tmp_path / "ledger.db", exclusive=True) as claim:
        assert not os.get_inheritable(claim._file.fileno())


def test_a_claim_dies_with_its_holder_while_the_holders_child_lives(
    tmp_path: Path,
) -> None:
    held, witness = tmp_path / "ledger.db", tmp_path / "witness.db"
    parent = _Process(_SPAWNING_HOLDER, str(held), str(witness), _SLEEPING_HOLDER)
    grandchild_pid: int | None = None
    try:
        first, second = sorted((parent.read(), parent.read()))
        assert second.startswith("grandchild ")
        assert first == "acquired"
        grandchild_pid = int(second.split()[1])
        parent.kill()
        # The grandchild, spawned with handle inheritance enabled, is proven alive
        # by its witness claim, yet the dead holder's claim is free. Windows drops
        # a process's range lock when that process's handle closes even if an
        # inherited duplicate stays open, so this does not detect inheritance;
        # test_a_claim_handle_is_not_inheritable does.
        _eventually_exclusive(held)
        with pytest.raises(DatabaseInUse):
            acquire_database_claim(witness, exclusive=True)
    finally:
        parent.kill()
        if grandchild_pid is not None:
            try:
                os.kill(grandchild_pid, signal.SIGTERM)
            except OSError:
                pass


def test_two_claims_in_one_process_conflict_like_two_processes(tmp_path: Path) -> None:
    main = tmp_path / "ledger.db"
    first = acquire_database_claim(main, exclusive=False)
    second = acquire_database_claim(main, exclusive=False)
    with pytest.raises(DatabaseInUse):
        acquire_database_claim(main, exclusive=True)
    first.release()
    with pytest.raises(DatabaseInUse):
        acquire_database_claim(main, exclusive=True)
    second.release()
    second.release()
    with acquire_database_claim(main, exclusive=True):
        with pytest.raises(DatabaseMaintenanceActive):
            acquire_database_claim(main, exclusive=False)
        with pytest.raises(DatabaseInUse):
            acquire_database_claim(main, exclusive=True)
    acquire_database_claim(main, exclusive=False).release()


def test_recorder_holds_its_claim_exactly_for_its_connection_life(tmp_path: Path) -> None:
    ledger = tmp_path / "ledger.db"
    recorder = LedgerRecorder(ledger, clock=FakeClock())
    with pytest.raises(DatabaseInUse):
        acquire_database_claim(ledger, exclusive=True)
    recorder.close()
    acquire_database_claim(ledger, exclusive=True).release()
    with LedgerRecorder(ledger, clock=FakeClock()):
        with pytest.raises(DatabaseInUse):
            acquire_database_claim(ledger, exclusive=True)
    acquire_database_claim(ledger, exclusive=True).release()

    owner = DatabaseConnectionOwner(ledger, history=False)
    try:
        with LedgerRecorder(ledger, clock=FakeClock(), database=owner):
            with pytest.raises(DatabaseInUse):
                acquire_database_claim(ledger, exclusive=True)
        acquire_database_claim(ledger, exclusive=True).release()
    finally:
        owner.close()


def test_recorder_construction_failures_release_or_never_take_the_claim(
    tmp_path: Path,
) -> None:
    ledger = initialize_ledger(tmp_path / "ledger.db")
    # The retained traceback still references the half-built recorder, so only
    # an explicit release frees the claim here.
    with pytest.raises(ValueError, match="retry bounds") as failed:
        LedgerRecorder(ledger, clock=FakeClock(), retry_timeout_seconds=-1)
    acquire_database_claim(ledger, exclusive=True).release()
    del failed

    with _holder(ledger, "exclusive"):
        with pytest.raises(DatabaseMaintenanceActive, match="maintenance is in progress"):
            LedgerRecorder(ledger, clock=FakeClock())
    _eventually_exclusive(ledger)
    with LedgerRecorder(ledger, clock=FakeClock()):
        pass


def test_history_observer_holds_the_claim_from_construction_to_close(
    tmp_path: Path,
) -> None:
    path = tmp_path / "history.db"
    record = _record()
    with HistoryStore(path, clock=FakeClock()) as store:
        acquire_database_claim(path, exclusive=True).release()
        observer = store.observer(record, HistoryContext("run-claim", "host-1"))
        with pytest.raises(DatabaseInUse):
            acquire_database_claim(path, exclusive=True)
        observer.on_event(_paused(record))
        with pytest.raises(DatabaseInUse):
            acquire_database_claim(path, exclusive=True)
        observer.finalize(OperationResult(SessionState.COMPLETED))
        with pytest.raises(DatabaseInUse):
            acquire_database_claim(path, exclusive=True)
        observer.close()
        acquire_database_claim(path, exclusive=True).release()

        second = store.observer(_record("2" * 32), HistoryContext("run-second", "host-1"))
        with pytest.raises(DatabaseInUse):
            acquire_database_claim(path, exclusive=True)
        second.close()
        acquire_database_claim(path, exclusive=True).release()

        with _holder(path, "exclusive"):
            with pytest.raises(DatabaseMaintenanceActive):
                store.observer(_record("3" * 32), HistoryContext("run-refused", "host-1"))
        _eventually_exclusive(path)

    with HistoryRepository(path) as repository:
        assert repository.get_summary("run-claim").current_state is SessionState.COMPLETED
        with pytest.raises(KeyError):
            repository.get_summary("run-refused")


def test_history_observer_construction_failure_releases_its_claim(tmp_path: Path) -> None:
    path = tmp_path / "history.db"
    with HistoryStore(path, clock=FakeClock()) as store:
        record = _record()
        first = store.observer(record, HistoryContext("run-token", "host-1"))
        first.on_event(_paused(record))
        first.close()
        with pytest.raises(TokenConflictError, match="context changed") as failed:
            store.observer(_record("2" * 32), HistoryContext("run-token", "host-2"))
        acquire_database_claim(path, exclusive=True).release()
        del failed


@pytest.mark.parametrize("history", [False, True])
def test_schema_creation_is_refused_under_any_claim_and_leaves_no_database(
    tmp_path: Path, history: bool,
) -> None:
    main = tmp_path / ("history.db" if history else "ledger.db")
    initialize = initialize_history if history else initialize_ledger
    for mode in ("shared", "exclusive"):
        with _holder(main, mode):
            with pytest.raises(DatabaseInUse):
                initialize(main)
            assert _sqlite_artifacts(main) == []
    _eventually_exclusive(main)
    assert initialize(main) == main
    acquire_database_claim(main, exclusive=True).release()


def test_pair_creation_under_a_claim_retracts_its_reservations(tmp_path: Path) -> None:
    ledger, history = tmp_path / "ledger.db", tmp_path / "history.db"
    with _holder(history, "shared"):
        # Raised as itself once cleanup completed, so admission can report it.
        with pytest.raises(DatabaseInUse):
            initialize_database_pair(ledger, history)
        assert _sqlite_artifacts(ledger) == _sqlite_artifacts(history) == []
    assert validate_database_pair(ledger, history).state is DatabasePairState.FRESH


def test_maintenance_claims_take_both_databases_ledger_first(tmp_path: Path) -> None:
    ledger, history = tmp_path / "ledger.db", tmp_path / "history.db"
    with hold_maintenance_claims(ledger, history):
        for main in (ledger, history):
            with pytest.raises(DatabaseMaintenanceActive):
                acquire_database_claim(main, exclusive=False)
    for main in (ledger, history):
        acquire_database_claim(main, exclusive=False).release()

    with _holder(history, "shared"):
        with pytest.raises(DatabaseInUse) as refused:
            with hold_maintenance_claims(ledger, history):
                pytest.fail("maintenance ran under a History writer")
        acquire_database_claim(ledger, exclusive=True).release()
        del refused

    with _holder(ledger, "shared"):
        with pytest.raises(DatabaseInUse):
            with hold_maintenance_claims(ledger, history):
                pytest.fail("maintenance ran under a ledger writer")
        acquire_database_claim(history, exclusive=True).release()


def test_read_only_classification_never_creates_a_claim_file(tmp_path: Path) -> None:
    ledger, history = tmp_path / "ledger.db", tmp_path / "history.db"
    initialize_database_pair(ledger, history)
    for main in (ledger, history):
        claim_path(main).unlink()

    assert validate_database_pair(ledger, history).state is DatabasePairState.READY
    probe_database_file_contract(ledger, history=False)
    probe_database_file_contract(history, history=True)
    owners = (
        DatabaseConnectionOwner(ledger, history=False),
        DatabaseConnectionOwner(history, history=True),
    )
    try:
        assert validate_database_pair(
            ledger, history, ledger_database=owners[0], history_database=owners[1],
        ).state is DatabasePairState.READY
        owners[0].open_reader(ledger).close()
    finally:
        for owner in owners:
            owner.close()
    with LedgerRepository(ledger) as repository:
        repository.get_recent_sync_activity()
    with HistoryRepository(history) as repository:
        repository.list_summaries(1)

    assert not claim_path(ledger).exists()
    assert not claim_path(history).exists()


def test_claims_resolve_every_spelling_of_one_main_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    with acquire_database_claim("ledger.db", exclusive=False) as claim:
        assert claim.path == tmp_path / "ledger.db.claim"
        with pytest.raises(DatabaseInUse) as refused:
            acquire_database_claim(f"{tmp_path}/ledger.db".replace("\\", "/"), exclusive=True)
        assert refused.value.path == tmp_path / "ledger.db"


@pytest.mark.parametrize("shape", ["claim-directory", "missing-parent"])
def test_an_unopenable_claim_file_is_an_os_error_not_a_refusal(
    tmp_path: Path, shape: str,
) -> None:
    main = tmp_path / ("ledger.db" if shape == "claim-directory" else "absent/ledger.db")
    if shape == "claim-directory":
        claim_path(main).mkdir()
    before = sorted(path.relative_to(tmp_path) for path in tmp_path.rglob("*"))
    for exclusive in (False, True):
        with pytest.raises(OSError) as raised:
            acquire_database_claim(main, exclusive=exclusive)
        assert not isinstance(raised.value, DatabaseClaimRefused)
    assert sorted(path.relative_to(tmp_path) for path in tmp_path.rglob("*")) == before


def test_a_lock_failure_other_than_contention_is_not_a_refusal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    main = tmp_path / "ledger.db"
    real = claims_module._bindings()

    class FailingLock:
        UnlockFileEx = real.UnlockFileEx

        @staticmethod
        def LockFileEx(*_arguments) -> int:
            ctypes.set_last_error(5)  # ERROR_ACCESS_DENIED
            return 0

    monkeypatch.setattr(claims_module, "_kernel32", FailingLock())
    for exclusive in (False, True):
        with pytest.raises(OSError) as raised:
            acquire_database_claim(main, exclusive=exclusive)
        assert not isinstance(raised.value, DatabaseClaimRefused)
        assert raised.value.winerror == 5
    monkeypatch.setattr(claims_module, "_kernel32", real)
    acquire_database_claim(main, exclusive=True).release()


def test_a_recorder_keeps_its_claim_until_its_writer_really_closes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    ledger = tmp_path / "ledger.db"
    recorder = LedgerRecorder(ledger, clock=FakeClock())
    writer_close = recorder._writer.close
    failures = [OSError("writer close failed")]

    def close_once_failing() -> None:
        if failures:
            raise failures.pop()
        writer_close()

    monkeypatch.setattr(recorder._writer, "close", close_once_failing)
    with pytest.raises(OSError, match="writer close failed"):
        recorder.close()
    with pytest.raises(DatabaseInUse):
        acquire_database_claim(ledger, exclusive=True)
    recorder.close()
    acquire_database_claim(ledger, exclusive=True).release()


def test_an_observer_releases_its_claim_when_its_final_flush_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "history.db"
    record = _record()
    with HistoryStore(path, clock=FakeClock()) as store:
        observer = store.observer(record, HistoryContext("run-flush", "host-1"))
        observer.on_event(Envelope(
            record.session_id, 1, NOW, CORE_EVENT_SCHEMA_VERSION,
            StateChanged(SessionState.RUNNING),
        ))
        assert observer.pending_event_count == 1

        def fail_transaction(_operation):
            raise RecordingError("final flush failed")

        monkeypatch.setattr(store._writer, "transact", fail_transaction)
        with pytest.raises(RecordingError, match="final flush failed"):
            observer.close()
        acquire_database_claim(path, exclusive=True).release()


def _folder_state(folder: Path) -> dict[str, tuple[bytes, int]]:
    return {path.name: (path.read_bytes(), path.stat().st_mtime_ns) for path in folder.iterdir()}


@pytest.mark.parametrize("suffix", [None, "", ".claim", "-wal", "-shm"])
def test_the_writability_probe_names_what_is_denied_and_writes_nothing(
    tmp_path: Path, suffix: str | None,
) -> None:
    history = tmp_path / "history.db"
    initialize_history(history)
    for name in (".claim", "-wal", "-shm"):
        Path(f"{history}{name}").touch()
    before = _folder_state(tmp_path)
    if suffix is None:
        require_database_writable(history)
    else:
        denied = Path(f"{history}{suffix}")
        os.chmod(denied, 0o444)
        try:
            with pytest.raises(PermissionError) as error:
                require_database_writable(history)
        finally:
            os.chmod(denied, 0o666)
        assert Path(error.value.filename).name == denied.name
    assert _folder_state(tmp_path) == before


def test_the_writability_probe_asks_for_new_files_only_when_one_is_needed(tmp_path: Path) -> None:
    folder = tmp_path / "data"
    folder.mkdir()
    history = folder / "history.db"
    initialize_history(history)
    rule = f"{os.environ['USERNAME']}:(WD,AD)"

    def icacls(*arguments: str) -> None:
        subprocess.run(["icacls", str(folder), *arguments], check=True, capture_output=True, timeout=30)

    for name in (".claim", "-wal", "-shm"):
        Path(f"{history}{name}").touch()
    icacls("/deny", rule)
    try:
        require_database_writable(history)  # every file is there already
        Path(f"{history}-shm").unlink()
        before = _folder_state(folder)
        with pytest.raises(PermissionError) as error:
            require_database_writable(history)
        assert Path(error.value.filename).name == "data"
        assert _folder_state(folder) == before
    finally:
        icacls("/remove:d", os.environ["USERNAME"])
    require_database_writable(history)


def test_the_writability_probe_creates_no_missing_database(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        require_database_writable(tmp_path / "history.db")
    assert list(tmp_path.iterdir()) == []
