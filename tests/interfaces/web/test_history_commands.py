"""History read commands (M2-B6 O1): exact ingress, in-band reader states, bounds."""

from __future__ import annotations

import _winapi
import json
import re
import shutil
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta
import sqlite3
from contextlib import closing
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import pytest

from namisync.core.events import CORE_EVENT_SCHEMA_VERSION, Envelope, ItemOutcome, StateChanged
from namisync.core.evidence import Outcome, RecordingStatus
from namisync.core.integrity import IntegrityMode, IntegrityOutcome, IntegrityResult
from namisync.core.scalars import MAX_SAFE_INTEGER
from namisync.core.session import (
    OperationResult,
    PhaseResult,
    PhaseStatus,
    SessionId,
    SessionRecord,
    SessionState,
)
from namisync.db.claims import (
    DatabaseInUse, DatabaseMaintenanceActive, hold_maintenance_claims,
)
from namisync.db.contracts import DatabaseBusyError, DatabaseDamagedError, DatabaseMissingError
from namisync.db.history import HistoryContext, HistoryIntegrityError, HistoryObserver, HistoryStore
from namisync.db.maintenance import backup_database, restore_database
from namisync.db.schema import (
    HISTORY_NOTE_CHARACTERS,
    DatabaseAdmissionError,
    DatabaseFacts,
    DatabaseMigrationRequired,
    DatabaseNewerVersion,
    DatabaseRoleMismatch,
    LedgerIsBackup,
    SchemaResetRequired,
    initialize_history,
    initialize_ledger,
)
from namisync.interfaces.database_guidance import desktop_history
from namisync.interfaces.service import NamiSyncService
from namisync.interfaces.web import commands
from namisync.interfaces.web.bridge import (
    MAX_BRIDGE_RESPONSE_JSON_BYTES,
    AdmissionGranted,
    BridgeDispatcher,
)
from namisync.interfaces.web.commands import CommandPayloadError, production_command_specs
from namisync.interfaces.web.drain import TaskRegistry
from namisync.interfaces.web.host import _desktop_close_hooks, _quiesce_desktop
from namisync.interfaces.web.readiness import CommandPhase, ReadinessContext
from namisync.interfaces.web.slots import FolderSlotTable
from namisync.workflows import HISTORY_ACTIVITY_KINDS
from namisync.workflows.models import (
    HistoryItemPageView,
    HistoryItemView,
    HistoryLocationView,
    HistoryRunPageView,
    HistoryRunSummaryView,
    UnfinishedRunView,
)
from namisync.workflows.views import (
    OperationItemView,
    PhaseResultView,
    RecordingIssueView,
)

from namisync.workflows.database_pair import upgrade_database_pair

from _command_catalog import COMMAND_POLICY
from _db_fixtures import NOW, FakeClock, replace_ledger_instance, stored_ledger_instance
from _released_fixture import copy_released_pair
from _frontend_test_support import ASSET_ROOT, _node_executable, run_node_probe
from tests.interfaces.web._drain_fixtures import _release_terminal, _wait_terminal_snapshot

PROJECT_ROOT = Path(__file__).parents[3]
OPEN = ReadinessContext(CommandPhase.OPEN, 7)
HISTORY_COMMANDS = ("list_history_runs", "read_history_run", "read_history_items", "save_history_note")
WHOLE, PREFIX, OPEN_RUN, VERIFY_RUN = ("1" * 32, "2" * 32, "3" * 32, "4" * 32)


def _record_run(
    history: Path,
    run_token: str,
    items: tuple[object, ...],
    *,
    ledger_instance_id: str,
    activity_kind: str = "sync",
    finalize: bool = True,
    audit: RecordingStatus = RecordingStatus.OK,
) -> None:
    record = SessionRecord(
        SessionId(run_token[::-1]), "sync-execution", SessionState.PENDING, (),
        b"payload", True, 1, NOW,
    )
    with HistoryStore(history, clock=FakeClock()) as store:
        observer = store.observer(
            record,
            HistoryContext(
                run_token, "host", activity_kind=activity_kind,
                source_context=r"C:\source", target_context=r"D:\target",
                ledger_instance_id=ledger_instance_id,
            ),
        )
        for sequence, item in enumerate(items, start=1):
            observer.on_event(
                Envelope(record.session_id, sequence, NOW, CORE_EVENT_SCHEMA_VERSION, item)
            )
        if finalize:
            observer.finalize(OperationResult(SessionState.COMPLETED, audit=audit, items=items))
        else:
            observer.flush()


def _copies(count: int, prefix: str = "f") -> tuple[ItemOutcome, ...]:
    return tuple(
        ItemOutcome(f"{index:032x}", "copy", f"{prefix}{index}.txt", Outcome.SUCCEEDED)
        for index in range(1, count + 1)
    )


def _databases(tmp_path: Path) -> tuple[Path, Path]:
    tmp_path.mkdir(parents=True, exist_ok=True)
    ledger, history = tmp_path / "ledger.db", tmp_path / "history.db"
    initialize_ledger(ledger)
    initialize_history(history)
    return ledger, history


def _seeded(tmp_path: Path) -> tuple[Path, Path]:
    """A whole run, a prefix (degraded audit), an unfinished run and a verify run."""

    ledger, history = _databases(tmp_path)
    instance = stored_ledger_instance(ledger)
    _record_run(history, WHOLE, _copies(3), ledger_instance_id=instance)
    _record_run(history, PREFIX, _copies(2), ledger_instance_id=instance,
                audit=RecordingStatus.DEGRADED)
    _record_run(history, OPEN_RUN, _copies(2), ledger_instance_id=instance, finalize=False)
    verified = tuple(
        IntegrityOutcome(
            item_id=f"7:{index}", row_id=str(index), location_id="7", path=f"v{index}.bin",
            result=IntegrityResult.VERIFIED, phase=IntegrityMode.VERIFY.value,
        )
        for index in (1, 2)
    )
    _record_run(history, VERIFY_RUN, verified, ledger_instance_id=instance,
                activity_kind="verify")
    return ledger, history


def _dispatcher(registry, shell_action=None) -> BridgeDispatcher:
    specs = production_command_specs(
        picker=lambda: None,
        slots=FolderSlotTable(), shell_action=shell_action,
        registry=registry,
        cosmetics=object(),
        shell_ready=lambda _generation: None,
        readiness_echo=lambda _generation, _challenge: False,
    )
    return BridgeDispatcher(
        document=SimpleNamespace(require_trusted=lambda: None),
        commands=specs,
        admit=lambda _name: AdmissionGranted(OPEN),
    )


def _call(dispatcher: BridgeDispatcher, command: str, payload: object) -> dict[str, object]:
    """One real request through envelope admission, ingress, handler and projection."""

    response = dispatcher.dispatch(json.dumps({
        "schema_version": 1, "request_id": "a1" * 16, "command": command, "payload": payload,
    }))
    if not response["ok"]:
        return {"error": response["error"]["code"]}
    return response["result"]


def _list(dispatcher, kind=None, after=None, since=None, until=None):
    return _call(dispatcher, "list_history_runs",
                 {"activity_kind": kind, "since": since, "until": until, "after": after})


def _items(dispatcher, token, after=0, through=None, removed=0):
    return _call(dispatcher, "read_history_items", {
        "run_token": token, "after_order": after, "through_order": through,
        "removed_item_count": None if through is None else removed,
    })


def _save(dispatcher, token, expected, note):
    return _call(dispatcher, "save_history_note", {
        "run_token": token, "expected_note": expected, "note": note,
    })


def test_history_reads_compose_over_a_real_history(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    ledger, history = _seeded(tmp_path)
    monkeypatch.setattr(commands, "_HISTORY_RUN_PAGE_SIZE", 2)
    monkeypatch.setattr(commands, "_HISTORY_ITEM_PAGE_SIZE", 2)
    with NamiSyncService(ledger, history) as service:
        dispatcher = _dispatcher(TaskRegistry(service))

        first = _list(dispatcher)
        assert (first["state"], first["reason"]) == ("listed", None)
        # Newest first: the run recorded last leads.
        assert [run["run_token"] for run in first["page"]["runs"]] == [VERIFY_RUN, OPEN_RUN]
        cursor = first["page"]["next_cursor"]
        assert re.fullmatch(commands._HISTORY_CURSOR, cursor)
        second = _list(dispatcher, after=cursor)
        assert [run["run_token"] for run in second["page"]["runs"]] == [PREFIX, WHOLE]
        assert second["page"]["next_cursor"] is None
        verify = _list(dispatcher, kind="verify")["page"]
        assert [run["run_token"] for run in verify["runs"]] == [VERIFY_RUN]
        # Every run started at NOW (03:04:05.123456): since keeps its own
        # millisecond, until is exclusive, and the cursor pages inside both.
        tokens = lambda reply: [run["run_token"] for run in reply["page"]["runs"]]
        assert tokens(_list(dispatcher, kind=["inventory", "verify"])) == [VERIFY_RUN]
        kinds = ["sync", "verify"]
        mixed = _list(dispatcher, kind=kinds)
        assert tokens(mixed) == [VERIFY_RUN, OPEN_RUN]
        assert tokens(_list(dispatcher, kind=kinds, after=mixed["page"]["next_cursor"])) == [PREFIX, WHOLE]
        bounded = _list(dispatcher, since="2026-01-02T03:04:05.123Z",
                        until="2026-01-02T03:04:05.124Z")
        assert tokens(bounded) == [VERIFY_RUN, OPEN_RUN]
        assert tokens(_list(dispatcher, after=bounded["page"]["next_cursor"],
                            since="2026-01-02T03:04:05.123Z",
                            until="2026-01-02T03:04:05.124Z")) == [PREFIX, WHOLE]
        assert tokens(_list(dispatcher, kind="verify", until="2026-01-02T03:04:05.124Z")) == [
            VERIFY_RUN]
        assert tokens(_list(dispatcher, until="2026-01-02T03:04:05.123Z")) == []
        assert tokens(_list(dispatcher, since="2026-01-02T03:04:05.124Z")) == []

        # What History holds of each run: the run-scope rule, on the summary.
        holds = {}
        for token in (WHOLE, PREFIX, OPEN_RUN, VERIFY_RUN):
            read = _call(dispatcher, "read_history_run", {"run_token": token})
            assert (read["state"], read["reason"], read["run"]["run_token"]) == ("found", None, token)
            holds[token] = (read["run"]["history_holds"], read["run"]["headline"])
        assert holds[WHOLE][0] == holds[VERIFY_RUN][0] == "whole"
        assert holds[PREFIX][0] == "prefix"
        assert holds[OPEN_RUN] == ("unfinished", "incomplete")
        assert _call(dispatcher, "read_history_run", {"run_token": "5" * 32}) == {
            "state": "unknown-run", "reason": None, "run": None,
        }

        # One traversal: the first page captures the watermark, later pages echo it.
        page = _items(dispatcher, WHOLE)
        assert (page["state"], page["reason"]) == ("listed", None)
        assert (page["page"]["through_order"], page["page"]["next_after_order"],
                page["page"]["has_more"]) == (3, 2, True)
        rest = _items(dispatcher, WHOLE, 2, 3)["page"]
        assert ([entry["item"]["path"] for entry in rest["items"]], rest["has_more"]) == (
            ["f3.txt"], False)
        integrity = _items(dispatcher, VERIFY_RUN)["page"]["items"]
        assert [entry["item"]["item_id"] for entry in integrity] == ["7:1", "7:2"]
        unfinished = _items(dispatcher, OPEN_RUN)["page"]
        assert (unfinished["through_order"], unfinished["has_more"]) == (2, False)
        assert _items(dispatcher, "5" * 32) == {"state": "unknown-run", "reason": None, "page": None}


@pytest.mark.parametrize("replacement", ("shorter", "vanished"))
def test_a_held_watermark_history_no_longer_holds_ends_the_traversal(
    tmp_path: Path, replacement: str,
) -> None:
    ledger, history = _seeded(tmp_path / "before")
    with NamiSyncService(ledger, history) as service:
        held = _items(_dispatcher(TaskRegistry(service)), WHOLE)["page"]["through_order"]
    assert held == 3

    # History replaced under the page: the run holds less, or is gone.
    other_ledger, other = _databases(tmp_path / "after")
    if replacement == "shorter":
        _record_run(other, WHOLE, _copies(1), ledger_instance_id=stored_ledger_instance(other_ledger))
    shutil.copyfile(other, history)
    with NamiSyncService(ledger, history) as service:
        dispatcher = _dispatcher(TaskRegistry(service))
        assert _items(dispatcher, WHOLE, 1, held) == {
            "state": "run-changed", "reason": None, "page": None,
        }
        # A fresh traversal sees what History holds now.
        fresh = _items(dispatcher, WHOLE)
        if replacement == "shorter":
            assert fresh["page"]["through_order"] == 1
        else:
            assert fresh["state"] == "unknown-run"


def test_prune_or_restore_between_pages_ends_the_traversal(tmp_path):
    ledger, history = _databases(tmp_path)
    instance = stored_ledger_instance(ledger)
    items = _copies(35)
    noop = replace(items[0], kind="noop")
    _record_run(history, WHOLE, (noop, *items[1:]), ledger_instance_id=instance)
    _record_run(history, PREFIX, (noop,), ledger_instance_id=instance, audit=RecordingStatus.DEGRADED)
    with hold_maintenance_claims(ledger, history) as claims:
        backup = backup_database(history, history=True, claim=claims.history, now=NOW)
    with NamiSyncService(ledger, history) as service:
        service._runtime.clock = FakeClock(NOW + timedelta(days=40))
        calls = []
        dispatcher = _dispatcher(TaskRegistry(service), lambda *args: calls.append(args) or True)
        first = _items(dispatcher, WHOLE)["page"]
        assert first["through_order"] == 35
        result = service.commit_prune(service.review_prune().token)
        assert result.history.state == "recorded" and result.compacted
        assert _items(dispatcher, WHOLE, 32, 35)["state"] == "run-changed"
        recorded = {"side": "item", "row": {"key": first["items"][0]["shell_id"]}}
        assert _call(dispatcher, "shell_action", dict(recorded, action="explore")) == "unknown"
        assert _call(dispatcher, "shell_action", dict(recorded, action="copy")) == "done"
        assert calls == [("copy", "f1.txt")]
        fresh = _items(dispatcher, WHOLE)["page"]
        assert (fresh["through_order"], fresh["removed_item_count"]) == (34, 1)
        assert len(_items(dispatcher, WHOLE, 32, 34, 1)["page"]["items"]) == 2
        assert fresh["items"][0]["item"]["path"] == "f2.txt"
        scope = service._runtime.resolve_run_scope(PREFIX)
        assert scope.refusal == "degraded-audit" and scope.history_copies == 0
        assert _items(dispatcher, PREFIX)["page"]["through_order"] == 0

        # The restored run still reaches the held watermark, but renumbers it.
        with hold_maintenance_claims(ledger, history) as claims:
            restore_database(
                history, backup, history=True, claim=claims.history,
                now=NOW + timedelta(days=41), other=ledger,
            )
        assert _items(dispatcher, WHOLE, 32, 34, 1) == {
            "state": "run-changed", "reason": None, "page": None,
        }


def test_absent_history_lists_nothing_and_knows_no_run(tmp_path: Path) -> None:
    ledger = tmp_path / "ledger.db"
    initialize_ledger(ledger)
    history = tmp_path / "history.db"
    with NamiSyncService(ledger, history) as service:
        dispatcher = _dispatcher(TaskRegistry(service))
        assert _list(dispatcher) == {
            "state": "listed", "reason": None, "page": {"runs": [], "next_cursor": None},
        }
        assert _call(dispatcher, "read_history_run", {"run_token": WHOLE})["state"] == "unknown-run"
        assert _items(dispatcher, WHOLE)["state"] == "unknown-run"
        assert _items(dispatcher, WHOLE, 0, 3)["state"] == "run-changed"
    assert not history.exists()


def test_an_unreadable_ledger_leaves_the_list_readable(tmp_path: Path) -> None:
    ledger, history = _seeded(tmp_path)
    ledger.write_bytes(b"not a database" * 100)
    with NamiSyncService(ledger, history) as service:
        listed = _list(_dispatcher(TaskRegistry(service)))
    assert listed["state"] == "listed"
    assert {run["ledger_membership"] for run in listed["page"]["runs"]} == {"unknown"}


def test_damaged_or_refused_history_is_unreadable_with_a_bounded_reason(tmp_path: Path) -> None:
    ledger, history = _seeded(tmp_path / "damaged")
    with closing(sqlite3.connect(history)) as connection, connection:
        # The unfinished run's stored prefix hash no longer covers its counts.
        connection.execute("UPDATE history_runs SET succeeded_count = 99 WHERE run_token = ?",
                           (OPEN_RUN,))
    with NamiSyncService(ledger, history) as service:
        dispatcher = _dispatcher(TaskRegistry(service))
        for read in (
            _list(dispatcher),
            _call(dispatcher, "read_history_run", {"run_token": OPEN_RUN}),
            _items(dispatcher, OPEN_RUN),
        ):
            assert (read["state"], read["reason"]) == ("unreadable", "damaged")
            assert set(read) == {"state", "reason", "page" if "page" in read else "run"}

    ledger, history = _databases(tmp_path / "refused")
    history.write_bytes(b"not a database" * 100)
    with NamiSyncService(ledger, history) as service:
        refused = _list(_dispatcher(TaskRegistry(service)))
    assert refused == {"state": "unreadable", "reason": "damaged", "page": None}


@pytest.mark.parametrize("cursor", (
    "5@2026-13-01T00:00:00.000000Z",  # well formed, but no month 13
    f"{MAX_SAFE_INTEGER + 1}@2026-01-01T00:00:00.000000Z",
))
def test_a_well_formed_cursor_the_reader_cannot_place_is_refused_in_band(
    tmp_path: Path, cursor: str,
) -> None:
    ledger, history = _seeded(tmp_path)
    with NamiSyncService(ledger, history) as service:
        refused = _list(_dispatcher(TaskRegistry(service)), after=cursor)
    assert refused == {"state": "cursor-invalid", "reason": None, "page": None}


def _note_replies(directory: Path) -> dict[str, dict[str, object]]:
    """One real reply of each way a note's save ends, by its state or reason."""

    ledger, history = _seeded(directory)
    replies: dict[str, dict[str, object]] = {}
    with NamiSyncService(ledger, history) as service:
        dispatcher = _dispatcher(TaskRegistry(service))
        replies["saved"] = _save(dispatcher, WHOLE, None, "  one line \u2028 数据 ")
        assert _call(dispatcher, "read_history_run", {"run_token": WHOLE})["run"]["note"] == (
            "one line \u2028 数据")
        replies["changed"] = _save(dispatcher, WHOLE, "something else", "mine")
        replies["removed"] = _save(dispatcher, WHOLE, "one line \u2028 数据", "")
        replies["changed-to-none"] = _save(dispatcher, WHOLE, "one line \u2028 数据", "mine")
        # An unfinished run takes one too; null is no note.
        assert _save(dispatcher, OPEN_RUN, None, "x")["note"] == "x"
        assert _save(dispatcher, OPEN_RUN, "x", None) == replies["removed"]
        replies["unknown-run"] = _save(dispatcher, "5" * 32, None, "mine")
        replies["note-invalid"] = _save(dispatcher, WHOLE, None, "two\nlines")
        # The store trims before it counts, so padding inside the ingress bound
        # is its to accept, and one character too many is its to refuse.
        assert _save(dispatcher, VERIFY_RUN, None, "x" * 257) == replies["note-invalid"]
        assert _save(dispatcher, VERIFY_RUN, None, "x" * 256 + " " * 768)["note"] == "x" * 256
        with hold_maintenance_claims(ledger, history):
            replies["history-in-use"] = _save(dispatcher, WHOLE, None, "mine")
        history.chmod(0o444)
        try:
            replies["history-unavailable"] = _save(dispatcher, WHOLE, None, "mine")
        finally:
            history.chmod(0o666)
        assert _call(dispatcher, "read_history_run", {"run_token": WHOLE})["run"]["note"] is None
    return replies


def test_a_notes_save_answers_every_outcome_in_band(tmp_path: Path) -> None:
    def reply(state, note=None, reason=None, direction=None):
        return {"state": state, "note": note, "reason": reason, "direction": direction}

    replies = _note_replies(tmp_path)
    unavailable = replies.pop("history-unavailable")
    assert replies == {
        "saved": reply("saved", "one line \u2028 数据"),
        "changed": reply("changed", "one line \u2028 数据"),
        "removed": reply("saved"),
        "changed-to-none": reply("changed"),
        "unknown-run": reply("unknown-run"),
        "note-invalid": reply("refused", reason="note-invalid"),
        "history-in-use": reply(
            "refused", reason="history-in-use",
            direction=desktop_history(SimpleNamespace(kind="wait", file=None)),
        ),
    }
    assert unavailable == reply(
        "refused", reason="history-unavailable", direction=unavailable["direction"])
    assert "read-only attribute" in unavailable["direction"]


def test_an_unshared_history_claim_does_not_imply_a_permissions_problem(tmp_path: Path) -> None:
    ledger, history = tmp_path / "ledger.db", tmp_path / "history.db"
    initialize_ledger(ledger)
    initialize_history(history)
    with NamiSyncService(ledger, history) as service:
        dispatcher = _dispatcher(TaskRegistry(service))
        Path(f"{history}.claim").touch()
        held = _winapi.CreateFile(
            f"{history}.claim", _winapi.GENERIC_READ, 0, 0, _winapi.OPEN_EXISTING, 0, 0)
        try:
            refused = _save(dispatcher, WHOLE, None, "x")
        finally:
            _winapi.CloseHandle(held)
        assert refused["reason"] == "history-unavailable"
        assert "Close any program holding history.db.claim" in refused["direction"]
        assert _save(dispatcher, WHOLE, None, "x")["state"] == "unknown-run"


def test_a_missing_history_knows_no_run_to_note_and_is_not_created(tmp_path: Path) -> None:
    ledger = tmp_path / "ledger.db"
    initialize_ledger(ledger)
    with NamiSyncService(ledger, tmp_path / "history.db") as service:
        assert _save(_dispatcher(TaskRegistry(service)), WHOLE, None, "x")["state"] == "unknown-run"
    assert not (tmp_path / "history.db").exists()


def test_a_waiting_save_delays_no_other_command_and_close_waits_for_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    ledger, history = _seeded(tmp_path)
    writing = Event()
    write = HistoryStore.save_note

    def save_note(*args):
        writing.set()
        return write(*args)

    monkeypatch.setattr(HistoryStore, "save_note", save_note)
    service = NamiSyncService(ledger, history)
    registry = TaskRegistry(service)
    dispatcher = _dispatcher(registry)
    # The page has read the run it edits.
    assert _call(dispatcher, "read_history_run", {"run_token": WHOLE})["state"] == "found"
    with ThreadPoolExecutor(2) as pool, closing(sqlite3.connect(history, isolation_level=None)) as other:
        other.execute("BEGIN IMMEDIATE")
        try:
            save = pool.submit(_save, dispatcher, WHOLE, None, "kept")
            assert writing.wait(10)
            # Another program holds History: the save waits on its own thread,
            # and reads answer beside it.
            assert _call(dispatcher, "read_history_run", {"run_token": WHOLE})["run"]["note"] is None
            assert _list(dispatcher)["state"] == "listed"
            assert not save.done()
            close = pool.submit(
                _quiesce_desktop, _desktop_close_hooks(dispatcher, registry, service))
            while dispatcher._accepting:
                assert not close.done()
            assert _save(dispatcher, OPEN_RUN, None, "late") == {"error": "bridge_unavailable"}
            assert not save.done() and not close.done()
        finally:
            other.execute("ROLLBACK")
        close.result(20)
        # Closing waited, so the admitted save was answered, not cut off.
        assert save.done() and save.result()["note"] == "kept"
    assert service.close().complete
    assert _save(dispatcher, OPEN_RUN, None, "late") == {"error": "bridge_unavailable"}


class _Registry:
    """Records reads; answers what each test gives it."""

    def __init__(self, error: BaseException | None = None) -> None:
        self.calls: list[tuple[object, ...]] = []
        self.error = error

    def _answer(self, value):
        if self.error is not None:
            raise self.error
        return value

    def list_history_page(self, limit, *, activity_kind, since, until, after):
        self.calls.append(("list", limit, activity_kind, since, until, after))
        return self._answer(HistoryRunPageView((), None))

    def get_history_summary(self, run_token):
        self.calls.append(("summary", run_token))
        return self._answer(None)

    def get_history_items(
        self, run_token, *, after_order, through_order, removed_item_count, limit,
    ):
        self.calls.append(
            ("items", run_token, after_order, through_order, removed_item_count, limit))
        return self._answer(HistoryItemPageView(run_token, 0, 0, 0, False, ()))

    def save_history_note(self, run_token, expected, note):
        self.calls.append(("note", run_token, expected, note))
        return self._answer(None)


def test_page_sizes_are_the_adapters_never_the_browsers() -> None:
    registry = _Registry()
    dispatcher = _dispatcher(registry)
    _list(dispatcher, "sync", "1@2026-01-02T03:04:05.123456Z")
    _list(dispatcher, list(HISTORY_ACTIVITY_KINDS))
    _list(dispatcher, since="2026-03-08T08:00:00.000Z", until="2026-03-09T07:00:00.000Z")
    _items(dispatcher, WHOLE)
    _items(dispatcher, WHOLE, 32, 70, 5)
    assert registry.calls == [
        ("list", 25, "sync", None, None, "1@2026-01-02T03:04:05.123456Z"),
        ("list", 25, HISTORY_ACTIVITY_KINDS, None, None, None),
        # The bounds reach the reader as aware UTC instants.
        ("list", 25, None, datetime(2026, 3, 8, 8, tzinfo=UTC),
         datetime(2026, 3, 9, 7, tzinfo=UTC), None),
        ("items", WHOLE, 0, None, None, 32),
        ("items", WHOLE, 32, 70, 5, 32),
    ]


def test_an_unexpected_failure_stays_internal_error() -> None:
    dispatcher = _dispatcher(_Registry(RuntimeError("closed")))
    for command, payload in (
        ("list_history_runs", {"activity_kind": None, "since": None, "until": None, "after": None}),
        ("read_history_run", {"run_token": WHOLE}),
        ("read_history_items", {"run_token": WHOLE, "after_order": 0, "through_order": None,
                                "removed_item_count": None}),
        ("save_history_note", {"run_token": WHOLE, "expected_note": None, "note": "x"}),
    ):
        assert _call(dispatcher, command, payload) == {"error": "internal_error"}


@pytest.mark.parametrize(("error", "reason"), [
    (DatabaseBusyError("x"), "busy"),
    (DatabaseInUse("in use", Path("history.db")), "busy"),
    (DatabaseMaintenanceActive("maintenance", Path("history.db")), "busy"),
    (DatabaseDamagedError("x"), "damaged"),
    (HistoryIntegrityError("x"), "damaged"),
    (DatabaseMissingError(DatabaseFacts("history"), ()), "admission-refused"),
    (DatabaseMigrationRequired("x"), "admission-refused"),
    (DatabaseNewerVersion("x"), "admission-refused"),
    (SchemaResetRequired("x"), "admission-refused"),
    (LedgerIsBackup("x"), "admission-refused"),
    (DatabaseRoleMismatch("x"), "admission-refused"),
    # Any other refusal, a file another process holds locked among them, is
    # never worded as needing repair (B6 checkpoint review).
    (DatabaseAdmissionError("x"), "unavailable"),
    (sqlite3.OperationalError("disk I/O error"), "unavailable"),
    (PermissionError("denied"), "unavailable"),
])
def test_each_unreadable_reason_says_what_to_do_next(error: Exception, reason: str) -> None:
    assert reason in commands.HISTORY_UNREADABLE_REASONS
    dispatcher = _dispatcher(_Registry(error))
    for command, payload, field in (
        ("list_history_runs", {"activity_kind": None, "since": None, "until": None, "after": None}, "page"),
        ("read_history_run", {"run_token": WHOLE}, "run"),
        ("read_history_items", {"run_token": WHOLE, "after_order": 0, "through_order": 3,
                                "removed_item_count": 0}, "page"),
    ):
        assert _call(dispatcher, command, payload) == {
            "state": "unreadable", "reason": reason, field: None,
        }


def test_a_refused_watermark_history_still_holds_is_not_a_run_change() -> None:
    class Refusing(_Registry):
        # The held read is refused, yet History still holds the watermark.
        def get_history_items(
            self, run_token, *, after_order, through_order, removed_item_count, limit,
        ):
            self.calls.append(
                ("items", run_token, after_order, through_order, removed_item_count, limit))
            if through_order is not None:
                raise ValueError("not a run change")
            return HistoryItemPageView(run_token, 70, 5, 1, True, ())

    registry = Refusing()
    assert _items(_dispatcher(registry), WHOLE, 32, 70, 5) == {"error": "internal_error"}
    # Confirmed with the one-item page that captures today's counts.
    assert registry.calls == [
        ("items", WHOLE, 32, 70, 5, 32), ("items", WHOLE, 0, None, None, 1),
    ]


TOKEN = "a" * 32
CURSOR = "12@2026-01-02T03:04:05.123456Z"
BAD_BOUNDS = (
    "", 0, 1767323045123, True, [], "2026-03-08", "2026-03-08T08:00:00Z",
    "2026-03-08T08:00:00.000000Z", "2026-03-08T08:00:00.000+00:00", "2026-03-08T08:00:00.000",
    "2026-03-08T08:00:00.000z", "2026-03-08 08:00:00.000Z", "+002026-03-08T08:00:00.000Z",
    "2026-02-30T00:00:00.000Z", "2026-13-01T00:00:00.000Z", "0000-01-01T00:00:00.000Z",
    "2026-03-08T24:00:00.000Z", "2026-03-08T23:59:60.000Z", "２026-03-08T08:00:00.000Z",
    "2026-03-08T08:00:00.000Z\n", "2026-03-08T08:00:00.000Z" + "x" * 64,
)


@pytest.mark.parametrize(("command", "payload"), [
    ("list_history_runs", {}),
    ("list_history_runs", {"activity_kind": None}),
    ("list_history_runs", {"activity_kind": None, "since": None, "until": None, "after": None, "limit": 5}),
    ("list_history_runs", {"activity_kind": "plan", "since": None, "until": None, "after": None}),
    ("list_history_runs", {"activity_kind": "SYNC", "since": None, "until": None, "after": None}),
    ("list_history_runs", {"activity_kind": 1, "since": None, "until": None, "after": None}),
    *(("list_history_runs", {"activity_kind": kinds, "since": None, "until": None, "after": None})
      for kinds in ([], ["sync"], ["sync", "sync"], ["sync", "plan"], ["sync", []],
                    [*HISTORY_ACTIVITY_KINDS, "sync"])),
    ("list_history_runs", {"activity_kind": None, "since": None, "until": None, "after": ""}),
    ("list_history_runs", {"activity_kind": None, "since": None, "until": None, "after": 12}),
    ("list_history_runs", {"activity_kind": None, "since": None, "until": None, "after": "0@2026-01-02T03:04:05.123456Z"}),
    ("list_history_runs", {"activity_kind": None, "since": None, "until": None, "after": "012@2026-01-02T03:04:05.123456Z"}),
    ("list_history_runs", {"activity_kind": None, "since": None, "until": None, "after": "12@2026-01-02"}),
    ("list_history_runs", {"activity_kind": None, "since": None, "until": None, "after": "12@2026-01-02T03:04:05.123Z"}),
    ("list_history_runs", {"activity_kind": None, "since": None, "until": None, "after": "１2@2026-01-02T03:04:05.123456Z"}),
    ("list_history_runs", {"activity_kind": None, "since": None, "until": None, "after": "1" * 17 + "@2026-01-02T03:04:05Z"}),
    ("list_history_runs", {"activity_kind": None, "since": None, "until": None, "after": CURSOR + "\n"}),
    ("list_history_runs", {"activity_kind": None, "since": None, "until": None, "after": CURSOR + "x" * 64}),
    # A time bound: only toISOString()'s UTC form, a real instant, a nonempty range.
    ("list_history_runs", {"activity_kind": None, "after": None, "since": None}),
    ("list_history_runs", {"activity_kind": None, "after": None, "until": None}),
    *(("list_history_runs", {"activity_kind": None, "after": None, "since": bound, "until": None})
      for bound in BAD_BOUNDS),
    *(("list_history_runs", {"activity_kind": None, "after": None, "since": None, "until": bound})
      for bound in BAD_BOUNDS),
    ("list_history_runs", {"activity_kind": None, "after": None,
                           "since": "2026-03-09T07:00:00.000Z", "until": "2026-03-09T07:00:00.000Z"}),
    ("list_history_runs", {"activity_kind": None, "after": None,
                           "since": "2026-03-09T07:00:00.001Z", "until": "2026-03-09T07:00:00.000Z"}),
    ("read_history_run", {}),
    ("read_history_run", {"run_token": TOKEN, "read_ledger": False}),
    ("read_history_run", {"run_token": TOKEN.upper()}),
    ("read_history_run", {"run_token": TOKEN[:31]}),
    ("read_history_run", {"run_token": TOKEN + "a"}),
    ("read_history_run", {"run_token": "slot-" + TOKEN}),
    ("read_history_run", {"run_token": None}),
    ("read_history_items", {"run_token": TOKEN, "after_order": 0}),
    ("read_history_items", {"run_token": TOKEN, "after_order": 0, "through_order": None}),
    *(("read_history_items", {"run_token": TOKEN, "after_order": 0, "through_order": None,
                              "removed_item_count": None, **change}) for change in (
        {"limit": 9}, {"run_token": "run"}, {"after_order": 2}, {"after_order": "0"},
        {"removed_item_count": 0})),
    *(("read_history_items", {"run_token": TOKEN, "after_order": 0, "through_order": 3,
                              "removed_item_count": 0, **change}) for change in (
        {"after_order": -1}, {"after_order": True}, {"after_order": 1.0}, {"after_order": 4},
        {"through_order": False}, {"through_order": MAX_SAFE_INTEGER + 1},
        {"removed_item_count": None}, {"removed_item_count": -1}, {"removed_item_count": False},
        {"removed_item_count": 1.0}, {"removed_item_count": MAX_SAFE_INTEGER + 1})),
    ("save_history_note", {}),
    ("save_history_note", {"run_token": TOKEN, "note": "x"}),
    ("save_history_note", {"run_token": TOKEN, "expected_note": None}),
    ("save_history_note", {"expected_note": None, "note": "x"}),
    *(("save_history_note", {"run_token": TOKEN, "expected_note": None, "note": "x", **change}) for change in (
        {"force": True}, {"run_token": None}, {"run_token": "run-1"}, {"run_token": TOKEN.upper()},
        {"run_token": TOKEN[:31]}, {"run_token": TOKEN + "\n"}, {"run_token": "\ud800" * 32},
        {"run_token": "\uff11" * 32})),
    *(("save_history_note", {"run_token": TOKEN, "expected_note": None, "note": None, field: text})
      for field in ("expected_note", "note")
      for text in (7, True, ["x"], {}, "x" * 1025, "\U0001f30a" * 513, "\ud800", "a\udc00b")),
])
def test_history_payloads_are_bounded_before_any_read(command: str, payload: object) -> None:
    registry = _Registry()
    with pytest.raises(CommandPayloadError):
        _dispatcher(registry)._commands[command].invoke(payload, context=OPEN)
    assert _call(_dispatcher(registry), command, payload) == {"error": "invalid_payload"}
    assert registry.calls == []


def test_a_note_within_the_ingress_bound_reaches_the_store_as_sent() -> None:
    # 1,024 UTF-16 units each, and nothing trimmed or judged on the way.
    registry = _Registry(RuntimeError("stop"))
    expected, note = "\U0001f30a" * 512, " \n" * 512
    _save(_dispatcher(registry), TOKEN, expected, note)
    _save(_dispatcher(registry), TOKEN, None, "")
    assert registry.calls == [("note", TOKEN, expected, note), ("note", TOKEN, None, "")]


def test_the_largest_pages_fit_the_response_wall() -> None:
    # The longest path: three UTF-8 bytes a unit, no character JSON escapes.
    path = "\\".join(["\u4e00" * 254] * 129)[:32_767].rstrip("\\")
    text = "\u4e00" * 341  # 1,023 UTF-8 bytes, the History text bound
    phase = PhaseResultView(text, "failed", 1, 2, "1", "2", text)
    summary = HistoryRunSummaryView(
        run_token=TOKEN, session_id=TOKEN, activity_kind="sync", subject_kind=None,
        subject_id=None, source_context=path, target_context=path, created_at=NOW,
        started_at=NOW, ended_at=NOW, completion_status="finalized", current_state="failed",
        current_phase=text, last_committed_seq=MAX_SAFE_INTEGER, item_count=MAX_SAFE_INTEGER,
        held_item_count=MAX_SAFE_INTEGER, removed_item_count=0, prune_stage=None, pruned_at=None,
        duplicate_item_count=MAX_SAFE_INTEGER, rejected_event_count=MAX_SAFE_INTEGER,
        last_committed_at=NOW, filesystem_status="failed", recording_status="degraded",
        audit_status="degraded", disposition="ran", canceled=False, integrity_status="incomplete",
        headline="failed", bytes_done="9223372036854775807", bytes_total="9223372036854775807",
        recording_degraded_items=MAX_SAFE_INTEGER,
        recording_issues=tuple(RecordingIssueView(f"reason-{index}", text) for index in range(5)),
        omitted_detail_count=MAX_SAFE_INTEGER, review_refusal=None,
        succeeded_count=MAX_SAFE_INTEGER, skipped_count=MAX_SAFE_INTEGER,
        failed_count=MAX_SAFE_INTEGER, canceled_count=MAX_SAFE_INTEGER,
        deferred_count=MAX_SAFE_INTEGER, blocked_count=MAX_SAFE_INTEGER,
        phases=(phase, phase, phase), error=f"{text}: {text}", ledger_membership="unknown",
        history_holds="prefix", subject_location=None, unfinished=None,
        note="\U0001f30a" * HISTORY_NOTE_CHARACTERS,
    )
    # A location run has no contexts: its subject or its location's text is
    # the one long path it carries.
    unidentified = replace(
        summary, activity_kind="verify", source_context=None, target_context=None,
        subject_kind="location", subject_id=path,
        subject_location=HistoryLocationView("unavailable", None, None, "no-id"),
    )
    located = replace(
        unidentified, subject_id=str(2**63 - 1),
        subject_location=HistoryLocationView("resolved", str(2**63 - 1), path, None),
    )
    # A recorded place carries its subject's path and its own bounded text.
    volume_text = "\u4e00" * 260
    recorded = replace(
        unidentified, subject_id=f"{volume_text}:{volume_text}:{path}",
        subject_location=HistoryLocationView("recorded", None, path, None),
    )
    # A forget carries its recorded path twice, and the longest verdict.
    maintained = replace(
        located, activity_kind="forget", source_context=path,
        subject_location=HistoryLocationView("recorded", str(2**63 - 1), path, None),
        unfinished=UnfinishedRunView("unknown", text),
    )
    item = OperationItemView(
        "operation", "execute", TOKEN, "move_update", path, "failed", "io-error",
        {"prior_path": path, "message": text}, "degraded", "record-write-failed", text,
        MAX_SAFE_INTEGER,
    )
    cursor = f"{MAX_SAFE_INTEGER}@2026-01-02T03:04:05.123456Z"
    pages = tuple(
        ("list_history_runs", {"activity_kind": None, "since": None, "until": None, "after": None},
         HistoryRunPageView((run,) * 25, cursor))
        for run in (summary, unidentified, located, recorded, maintained)
    ) + (
        ("read_history_items", {"run_token": TOKEN, "after_order": 0, "through_order": None,
                                "removed_item_count": None},
         HistoryItemPageView(TOKEN, MAX_SAFE_INTEGER, MAX_SAFE_INTEGER, 32, True, tuple(
             HistoryItemView(index, index, item) for index in range(1, 33)))),
    )
    for command, payload, value in pages:
        registry = _Registry()
        registry._answer = lambda _value, value=value: value
        response = _call(_dispatcher(registry), command, payload)
        assert response.get("state") == "listed", (command, response)
        encoded = json.dumps(
            {"schema_version": 1, "request_id": "0" * 32, "ok": True, "result": response},
            ensure_ascii=False, sort_keys=True, separators=(",", ":"),
        ).encode()
        assert len(encoded) <= MAX_BRIDGE_RESPONSE_JSON_BYTES, (command, len(encoded))


def _ledger_location(ledger: Path, relative: str, mount: str | None, serial: str | None = None) -> str:
    at = NOW.isoformat()
    with closing(sqlite3.connect(ledger)) as connection, connection:
        volume = connection.execute(
            "INSERT INTO volumes (serial, fs_type, device_id, first_seen_at, last_seen_at) "
            "VALUES (coalesce(?, lower(hex(randomblob(4)))), 'NTFS', ?, ?, ?)",
            (serial, mount, at, at),
        ).lastrowid
        return str(connection.execute(
            "INSERT INTO locations (volume_id, volume_relative_path, "
            "volume_relative_path_key, created_at, last_seen_at) VALUES (?, ?, ?, ?, ?)",
            (volume, relative, relative.casefold(), at, at),
        ).lastrowid)


def _record_location_run(history: Path, token: str, subject: str, instance: str) -> None:
    record = SessionRecord(
        SessionId(token[::-1]), "inventory", SessionState.PENDING, (), b"payload", True, 1, NOW,
    )
    with HistoryStore(history, clock=FakeClock()) as store:
        store.observer(record, HistoryContext(
            token, "host", activity_kind="inventory", subject_kind="location",
            subject_id=subject, ledger_instance_id=instance,
        )).finalize(OperationResult(SessionState.COMPLETED))


def _located_replies(directory: Path) -> dict[str, object]:
    """Run lists showing each location state, from the commands over real databases."""

    ledger, history = _databases(directory)
    earlier = stored_ledger_instance(ledger)
    photos = _ledger_location(ledger, "Photos", "E:\\")
    _record_location_run(history, "6" * 32, photos, earlier)
    replace_ledger_instance(ledger)  # a restore: run 6 is now another ledger's
    instance = stored_ledger_instance(ledger)
    _record_location_run(history, "7" * 32, photos, instance)
    _record_location_run(history, "8" * 32, "999", instance)
    _record_location_run(history, "9" * 32, _ledger_location(ledger, "Archive", None), instance)
    # A volume key and path, as a run started from a folder path records it.
    _record_location_run(history, "a" * 32, r"5E36F328:NTFS:Users\me\loc4", instance)
    _record_location_run(history, "b" * 32, _ledger_location(ledger, "Bad", "G:\\", ""), instance)
    _record_location_run(history, "c" * 32, "Photos", instance)
    # A location forget removed (M2-B3a): its run and the forget's own run.
    gone = _ledger_location(ledger, "Gone", "F:\\")
    _record_location_run(history, "e" * 32, gone, instance)
    with NamiSyncService(ledger, history) as service:
        forgot = service.commit_forget(int(gone), service.review_forget(int(gone)).token)
        listed = _list(_dispatcher(TaskRegistry(service)))
    assert forgot.history.state == "recorded"
    runs = {run["run_token"]: run for run in listed["page"]["runs"]}
    assert runs.pop(forgot.history.run)["subject_location"] == {
        "state": "recorded", "location_id": gone, "text": r"F:\Gone", "reason": None}
    locations = {token[0]: run["subject_location"] for token, run in runs.items()}
    assert {key: (value["state"], value["reason"]) for key, value in locations.items()} == {
        "6": ("unavailable", "earlier-ledger"), "7": ("resolved", None),
        "8": ("unavailable", "not-in-ledger"), "9": ("unavailable", "no-path"),
        "a": ("recorded", None), "b": ("unavailable", "location-unreadable"),
        "c": ("unavailable", "no-id"), "e": ("forgotten", None),
    }
    assert locations["7"]["text"] == r"E:\Photos"
    assert locations["e"]["text"] == r"F:\Gone"
    assert locations["a"] == {"state": "recorded", "location_id": None,
                              "text": r"Users\me\loc4 on volume 5E36F328", "reason": None}
    ledger.write_bytes(b"not a database" * 100)
    with NamiSyncService(ledger, history) as service:
        unreadable = _list(_dispatcher(TaskRegistry(service)))
    assert {(run["subject_location"]["state"], run["subject_location"]["reason"])
            for run in unreadable["page"]["runs"]} == {
        ("unavailable", "ledger-unavailable"), ("unavailable", "no-id"), ("recorded", None)}
    # The forget's recorded path needs no ledger.
    assert [run["subject_location"]["text"] for run in unreadable["page"]["runs"]
            if run["activity_kind"] == "forget"] == [r"F:\Gone"]
    return {"list": listed, "unreadable_ledger": unreadable}


PURGE_RUN, FORGET_RUN, FORGET_OPEN = ("d" * 32, "e" * 32, "f" * 32)
COUNT_RUNS = {PURGE_RUN: ("purge", 5000), FORGET_RUN: ("forget", 7), FORGET_OPEN: ("forget", 0)}


def _record_count_runs(history: Path, ledger: Path, instance: str) -> None:
    """Item-less purge and forget runs as the observer writes them: the count is a phase."""

    photos = _ledger_location(ledger, "Photos", "E:\\")
    for token, (kind, count) in COUNT_RUNS.items():
        record = SessionRecord(
            SessionId(token[::-1]), kind, SessionState.PENDING, (), b"payload", True, 1, NOW,
        )
        with HistoryStore(history, clock=FakeClock()) as store:
            observer = store.observer(record, HistoryContext(
                token, "host", activity_kind=kind, subject_kind="location",
                subject_id=photos, source_context="E:\\Photos", ledger_instance_id=instance,
            ))
            if token == FORGET_OPEN:
                observer.on_event(Envelope(record.session_id, 1, NOW, CORE_EVENT_SCHEMA_VERSION,
                                           StateChanged(SessionState.RUNNING)))
                observer.flush()
                continue
            observer.finalize(OperationResult(
                SessionState.COMPLETED,
                phases=(PhaseResult(kind, PhaseStatus.COMPLETED, count, count, 0, 0),),
            ))


def test_purge_and_forget_runs_are_readable_through_the_history_commands(tmp_path: Path) -> None:
    ledger, history = _databases(tmp_path)
    _record_count_runs(history, ledger, stored_ledger_instance(ledger))
    with NamiSyncService(ledger, history) as service:
        dispatcher = _dispatcher(TaskRegistry(service))
        assert {kind for kind, _ in COUNT_RUNS.values()} <= set(HISTORY_ACTIVITY_KINDS)
        for kind, expected in (("purge", [PURGE_RUN]), ("forget", [FORGET_OPEN, FORGET_RUN])):
            reply = _list(dispatcher, kind=kind)
            assert (reply["state"], reply["reason"]) == ("listed", None), kind
            assert [run["run_token"] for run in reply["page"]["runs"]] == expected
        assert len(_list(dispatcher)["page"]["runs"]) == 3
        for token, (kind, count) in COUNT_RUNS.items():
            run = _call(dispatcher, "read_history_run", {"run_token": token})["run"]
            assert (run["activity_kind"], run["subject_kind"], run["item_count"]) == (kind, "location", 0)
            assert run["subject_location"] == {
                "state": "recorded", "location_id": run["subject_id"], "text": "E:\\Photos", "reason": None}
            if token == FORGET_OPEN:
                assert run["unfinished"]["outcome"] == "unknown"
                assert run["unfinished"]["text"].endswith("whether it removed the location is not known.")
                assert (run["completion_status"], run["history_holds"], run["headline"]) == (
                    "incomplete", "unfinished", "incomplete")
                assert run["phases"] == []
            else:
                assert (run["completion_status"], run["history_holds"], run["unfinished"]) == (
                    "finalized", "whole", None)
                assert [(p["phase"], p["status"], p["items_done"]) for p in run["phases"]] == [
                    (kind, "completed", count)]
            items = _items(dispatcher, token)
            assert (items["state"], items["page"]["items"]) == ("listed", [])

    replace_ledger_instance(ledger)
    with NamiSyncService(ledger, history) as service:
        run = _call(_dispatcher(TaskRegistry(service)), "read_history_run", {"run_token": FORGET_OPEN})["run"]
        assert run["ledger_membership"] == "earlier"
        assert run["unfinished"]["outcome"] == "unknown"


def _reset_replies(directory: Path) -> dict[str, object]:
    ledger, history = _databases(directory)
    for suffix in ("", "-wal", "-shm"):
        Path(f"{ledger}{suffix}").unlink(missing_ok=True)
    with NamiSyncService(ledger, history) as service:
        no_ledger = service.reset_database("history", lambda review: review.token)
        service.upgrade_database_contracts(create=True)
        finished = service.reset_database("ledger", lambda review: review.token)
        with pytest.MonkeyPatch.context() as patch:
            def lost(_self, _result):
                raise OSError("disk gone")
            patch.setattr(HistoryObserver, "finalize", lost)
            unfinished = service.reset_database("ledger", lambda review: review.token)
        reply = _list(_dispatcher(TaskRegistry(service)), kind="reset")
    runs = reply["page"]["runs"]
    assert [run["source_context"] for run in runs] == [
        str(result.reset.kept) for result in (unfinished, finished, no_ledger)
    ]
    assert [run["ledger_membership"] for run in runs] == ["current", "earlier", "unrecorded"]
    assert runs[0]["unfinished"]["outcome"] == "reset"
    assert "already been reset" in runs[0]["unfinished"]["text"]
    return reply


def _restored_replies(directory: Path) -> dict[str, object]:
    """Restore runs (M2-B3b) of each role, from real restores: whole, and one with no end."""

    ledger, history = _databases(directory)
    with NamiSyncService(ledger, history) as service:
        assert service.adopt_database_contracts().state == "ready"
        backups = {backup.role: str(backup.path) for backup in service.backup_databases().backups}
        of_history = service.restore_database("history", backups["history"])
        of_ledger = service.restore_database("ledger", backups["ledger"])
        with pytest.MonkeyPatch.context() as patch:
            def lost(_self, _result):
                raise OSError("disk gone")
            patch.setattr(HistoryObserver, "finalize", lost)
            unended = service.restore_database("ledger", of_ledger.restore.kept)
        assert [of_history.history.state, of_ledger.history.state, unended.history.state] == [
            "recorded", "recorded", "partial"]
        assert unended.contract.state == "ready" and unended.history.problem == (
            "History could not record (OSError)")
        dispatcher = _dispatcher(TaskRegistry(service))
        restores = _list(dispatcher, kind="restore")
        assert restores == _list(dispatcher)
        tokens = [result.history.run for result in (unended, of_ledger, of_history)]
        runs = {run["run_token"]: run for run in restores["page"]["runs"]}
        assert list(runs) == tokens
        cut = of_ledger.restore.cut_at.isoformat()
        assert [(run["subject_kind"], run["subject_id"], run["source_context"], run["target_context"],
                 run["subject_location"], run["headline"], run["ledger_membership"], run["unfinished"])
                for run in runs.values()] == [
            ("database", f"ledger@{unended.restore.cut_at.isoformat()}", str(of_ledger.restore.kept),
             str(unended.restore.kept), None, "incomplete", "current", {
                 "outcome": "restored",
                 "text": "History has no recorded end for this restore. The database had already been "
                         "restored: a restore is recorded only after it is confirmed."}),
            ("database", f"ledger@{cut}", backups["ledger"], str(of_ledger.restore.kept),
             None, "success", "earlier", None),
            # Recorded beside the ledger the last restore returned to, before that was cut.
            ("database", "history", backups["history"], str(of_history.restore.kept),
             None, "success", "current", None),
        ]
        for token in tokens:
            assert _call(dispatcher, "read_history_run", {"run_token": token})["run"] == runs[token]
        items = _items(dispatcher, tokens[1])
        assert items["page"]["items"] == []
    for suffix in ("", "-wal", "-shm"):
        Path(f"{ledger}{suffix}").unlink(missing_ok=True)
    with NamiSyncService(ledger, history) as service:
        service.restore_database("history", of_history.restore.kept)
        service.restore_database("ledger", backups["ledger"])
        beside_none = _list(_dispatcher(TaskRegistry(service)))
    assert [run["ledger_membership"] for run in beside_none["page"]["runs"]] == [
        "current", "unrecorded"]
    return {"list": restores, "items": items, "beside_none": beside_none}


RANGE = {"since": "2026-01-02T03:04:05.123Z", "until": "2026-01-02T03:04:05.124Z"}


def test_history_wrappers_build_payloads_and_validate_replies_exactly(tmp_path: Path) -> None:
    node = _node_executable()
    assert node is not None, "Node.js is required for the History bridge witness"
    # Real replies, from a real History through the production specs, so the
    # browser's validators are checked against what Python actually sends.
    ledger, history = _seeded(tmp_path)
    with NamiSyncService(ledger, history) as service:
        # Notes at the bound in characters that are two UTF-16 units each, and
        # with an edge character JavaScript's trim() strips and Python's keeps.
        notes = {WHOLE: "\U0001f30a" * HISTORY_NOTE_CHARACTERS, VERIFY_RUN: "\ufeffnote\ufeff"}
        for token, note in notes.items():
            assert service.save_history_note(token, None, note).note == note
        dispatcher = _dispatcher(TaskRegistry(service))
        replies = {
            "list": _list(dispatcher),
            "verify_list": _list(dispatcher, kind="verify"),
            # Every seeded run starts at NOW, 03:04:05.123456.
            "bounded": {"range": RANGE, "list": _list(dispatcher, **RANGE)},
            "runs": {token: _call(dispatcher, "read_history_run", {"run_token": token})
                     for token in (WHOLE, PREFIX, OPEN_RUN, VERIFY_RUN)},
            "items": {token: _items(dispatcher, token) for token in (WHOLE, OPEN_RUN, VERIFY_RUN)},
        }
        assert {run["run_token"]: run["note"] for run in replies["list"]["page"]["runs"]} == {
            PREFIX: None, OPEN_RUN: None, **notes}
        assert replies["runs"][WHOLE]["run"]["note"] == notes[WHOLE]
        service._runtime.clock = FakeClock(NOW + timedelta(days=400))
        service.commit_prune(service.review_prune().token)
        replies["pruned"] = _list(dispatcher)
    # And every run the released v0.1.0 History holds, once migrated: each
    # kind, location subjects and integrity items of every phase.
    ledger, history = copy_released_pair(tmp_path / "released")
    assert upgrade_database_pair(ledger, history, create=True).contract.reason is None
    with NamiSyncService(ledger, history) as service:
        dispatcher = _dispatcher(TaskRegistry(service))
        released = _list(dispatcher)
        assert len(released["page"]["runs"]) == 15
        replies["released"] = {"list": released, "items": [
            _items(dispatcher, run["run_token"]) for run in released["page"]["runs"]
        ]}
    pair_ledger, pair_history = _databases(tmp_path / "pair")
    with NamiSyncService(pair_ledger, pair_history) as service:
        registry = TaskRegistry(service)
        a, b = tmp_path / "A", tmp_path / "B"
        a.mkdir()
        b.mkdir()
        task = registry.create_task_shell("7" * 32)
        run = registry.start_comparison(
            task.task_id, None, str(a), str(b), True, command_id="8" * 32,
            wire_intent=("comparison", task.task_id, None, str(a), str(b), True),
        )
        _wait_terminal_snapshot(registry, run.task_id, run.session_id)
        _release_terminal(registry, run.task_id, run.session_id)
        dispatcher = _dispatcher(registry)
        replies["comparison"] = {
            "list": _list(dispatcher, "comparison"),
            "detail": _call(dispatcher, "read_history_run", {"run_token": run.request_id}),
        }
        registry.close_task(run.task_id, run.session_id)
        registry.begin_close()
    replies["located"] = _located_replies(tmp_path / "located")
    counted_ledger, counted_history = _databases(tmp_path / "counted")
    _record_count_runs(counted_history, counted_ledger, stored_ledger_instance(counted_ledger))
    with NamiSyncService(counted_ledger, counted_history) as service:
        dispatcher = _dispatcher(TaskRegistry(service))
        replies["counted"] = {
            "list": _list(dispatcher),
            "purge_list": _list(dispatcher, kind="purge"),
            "forget_list": _list(dispatcher, kind="forget"),
            "runs": {token: _call(dispatcher, "read_history_run", {"run_token": token})
                     for token in COUNT_RUNS},
            "items": {token: _items(dispatcher, token) for token in COUNT_RUNS},
        }
    replies["restored"] = _restored_replies(tmp_path / "restored")
    replies["reset"] = _reset_replies(tmp_path / "reset")
    replies["notes"] = _note_replies(tmp_path / "notes")
    fixture = tmp_path / "history_replies.json"
    fixture.write_text(json.dumps({
        "tokens": {"whole": WHOLE, "prefix": PREFIX, "open": OPEN_RUN, "verify": VERIFY_RUN,
                   "purge": PURGE_RUN, "forget": FORGET_RUN, "forget_open": FORGET_OPEN},
        "replies": replies,
        "work": {command: COMMAND_POLICY[command].work for command in HISTORY_COMMANDS},
    }), encoding="utf-8")
    completed = run_node_probe([
        str(node), str(PROJECT_ROOT / "tests/assets/history_bridge_probe.mjs"),
        str(PROJECT_ROOT / ASSET_ROOT / "bridge.js"), str(fixture),
    ], timeout=20)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert completed.stdout == "ok\n"
    assert completed.stderr == ""

    rendered = run_node_probe([
        str(node), str(PROJECT_ROOT / "tests/assets/history_probe.mjs"),
        str(PROJECT_ROOT / ASSET_ROOT), "--reset", str(fixture),
    ], timeout=20)
    assert rendered.returncode == 0, rendered.stdout + rendered.stderr
    assert rendered.stdout == "ok\n" and rendered.stderr == ""


def test_history_reply_vocabularies_and_bounds_match_python_owners() -> None:
    source = (PROJECT_ROOT / ASSET_ROOT / "bridge.js").read_text(encoding="utf-8")

    def frozen(name: str) -> list[str]:
        match = re.search(rf"const {name} = Object\.freeze\((\[[^\]]*\])\);", source)
        assert match is not None, name
        return json.loads(match.group(1))

    assert frozen("HISTORY_ACTIVITY_KINDS") == list(HISTORY_ACTIVITY_KINDS)
    assert frozen("HISTORY_UNREADABLE_REASONS") == list(commands.HISTORY_UNREADABLE_REASONS)
    assert f"const HISTORY_NOTE_CHARACTERS = {HISTORY_NOTE_CHARACTERS};" in source
    assert f"const HISTORY_NOTE_INGRESS_UNITS = {commands._NOTE_INGRESS_UNITS};" in source
    assert re.findall(r"const HISTORY_RUN_PAGE_SIZE = (\d+);", source) == [
        str(commands._HISTORY_RUN_PAGE_SIZE)]
    assert re.findall(r"const HISTORY_ITEM_PAGE_SIZE = (\d+);", source) == [
        str(commands._HISTORY_ITEM_PAGE_SIZE)]
    assert f"/^{commands._HISTORY_CURSOR.pattern}$/;" in source.replace("\n  /^", "/^")
    assert f"/^{commands._HISTORY_INSTANT.pattern}$/;" in source.replace("\n  /^", "/^")
