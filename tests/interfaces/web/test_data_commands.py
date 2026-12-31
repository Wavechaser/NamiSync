"""The Data page's commands (M2-B3a, M2-B3b): exact ingress, in-band states, purge and
forget, and the databases' check, backup and restore."""

from __future__ import annotations

from contextlib import closing
from dataclasses import replace
import io
import json
from pathlib import Path
import re
import sqlite3
from threading import Event, Thread
from time import monotonic, sleep
from types import SimpleNamespace
from unittest.mock import ANY
from uuid import uuid4

import pytest

from namisync.core.models import VolumeId
from namisync.core.recovery import RecoveryFolder, RecoveryQueue, RecoveryTask
from namisync.core.scalars import MAX_SAFE_INTEGER, MAX_SIGNED_64
from namisync.db.claims import DatabaseInUse, acquire_database_claim
from namisync.db.contracts import DatabaseBusyError, DatabaseDamagedError
from namisync.db.maintenance import (
    CurrentDatabaseFiles,
    DatabaseArchive, DatabaseCheckState, DatabaseLeftovers, DatabaseTemporary, MaintenanceBackup, MigrationBackup,
    rotate_backups,
)
from namisync.db.recovery import DesktopRecovery
from namisync.db.schema import DatabaseMigrationRequired, initialize_history, initialize_ledger
from namisync.interfaces.cli import EXIT_SUCCESS, main
from namisync.interfaces.service import NamiSyncService, SemanticSettingsPatchView
from namisync.interfaces.web import commands
from namisync.interfaces.web.bridge import (
    MAX_BRIDGE_RESPONSE_JSON_BYTES,
    AdmissionGranted,
    BridgeDispatcher,
)
from namisync.interfaces.web.commands import CommandPayloadError
from namisync.interfaces.web.drain import TaskRegistry
from namisync.interfaces.web.host import _production_commands
from namisync.interfaces.web.readiness import CommandPhase, DesktopReadinessGate, ReadinessContext
from namisync.interfaces.web.slots import FolderSlotTable
from namisync.workflows import (
    ForgetRefusal,
    ForgetRefused,
    ForgetResultView,
    HistoryRunPageView,
    LedgerLocationPageView,
    LedgerLocationView,
    LocationCandidate,
    PurgeRefused,
    PurgeResultView,
    PurgeReviewView,
)
from namisync.workflows.database_maintenance import DatabaseLeftoverListing, DatabasePairBackup, RestoreReview
from namisync.workflows.database_pair import DatabasePairContract, DatabasePairState
from namisync.workflows.models import ForgetTaskReference, HistoryRemedy, HistoryRemedyKind, MaintenanceRecord

from _command_catalog import COMMAND_POLICY
from _db_fixtures import NOW, replace_ledger_instance, seed_prunable_run
from _frontend_test_support import ASSET_ROOT, _node_executable, run_node_probe


PROJECT_ROOT = Path(__file__).parents[3]
OPEN = ReadinessContext(CommandPhase.OPEN, 7)
TOKEN = "a" * 32
HEX = "0123456789abcdef"
WAIT_SECONDS = 20.0
DATA_COMMANDS = (
    "list_locations", "read_location_counts", "review_purge", "commit_purge",
    "review_forget", "commit_forget", "list_database_leftovers", "check_databases", "backup_databases",
    "review_restore", "restore_database", "delete_database_file",
    "read_prune_days", "read_prune_status", "save_prune_days", "review_prune", "commit_prune",
)


def _databases(directory: Path) -> tuple[Path, Path]:
    directory.mkdir(parents=True, exist_ok=True)
    ledger, history = directory / "ledger.db", directory / "history.db"
    initialize_ledger(ledger)
    initialize_history(history)
    return ledger, history


def _location(
    ledger: Path, relative: str, mount: str | None = "E:\\", *, present: int = 0, acknowledged: int = 0,
) -> int:
    """One ledger location on its own volume, with rows Inventory calls unverified."""

    at = NOW.isoformat()
    with closing(sqlite3.connect(ledger)) as connection, connection:
        volume = connection.execute(
            "INSERT INTO volumes (serial, fs_type, device_id, label, first_seen_at, last_seen_at) "
            "VALUES (upper(hex(randomblob(4))), 'NTFS', ?, 'Archive', ?, ?)", (mount, at, at),
        ).lastrowid
        location = int(connection.execute(
            "INSERT INTO locations (volume_id, volume_relative_path, volume_relative_path_key, "
            "created_at, last_seen_at) VALUES (?, ?, ?, ?, ?)",
            (volume, relative, relative.upper(), at, at),
        ).lastrowid)
        connection.executemany(
            "INSERT INTO inventory (location_id, rel_path, rel_path_key, entry_kind, presence, "
            "last_observed_at, scope_token, missing_since, acknowledged_at) "
            "VALUES (?, ?, ?, 'file', ?, ?, 's', ?, ?)",
            [(location, f"p{i}", f"P{i}", "present", at, None, None) for i in range(present)]
            + [(location, f"m{i}", f"M{i}", "missing", at, at, at) for i in range(acknowledged)],
        )
    return location


def _rows(ledger: Path) -> list[tuple]:
    with closing(sqlite3.connect(ledger)) as connection:
        return connection.execute("SELECT location_id, rel_path FROM inventory ORDER BY id").fetchall()


def _dispatcher(service, slots: FolderSlotTable | None = None) -> BridgeDispatcher:
    return BridgeDispatcher(
        document=SimpleNamespace(require_trusted=lambda: None),
        commands=_production_commands(
            picker=lambda: None, slots=slots or FolderSlotTable(),
            service=service, registry=TaskRegistry(service), cosmetics=object(),
            startup_gate=DesktopReadinessGate(lambda _seconds, _callback: lambda: None),
        ),
        admit=lambda _name: AdmissionGranted(OPEN),
    )


def _call(dispatcher: BridgeDispatcher, command: str, payload: object) -> dict[str, object]:
    """One real request through envelope admission, ingress, handler and projection."""

    response = dispatcher.dispatch(json.dumps({
        "schema_version": 1, "request_id": "a1" * 16, "command": command, "payload": payload,
    }))
    return response["result"] if response["ok"] else {"error": response["error"]["code"]}


def _on(dispatcher: BridgeDispatcher, command: str, location: int, **more: object) -> dict[str, object]:
    return _call(dispatcher, command, {"location_id": str(location), **more})


def test_location_search_matches_the_recorded_path_and_volume(tmp_path: Path) -> None:
    ledger, history = _databases(tmp_path)
    first = _location(ledger, "Archive")
    second = _location(ledger, "Straße%_[]", None)
    third = _location(ledger, "Backup")
    with closing(sqlite3.connect(ledger)) as db, db:
        for location, label, serial in (
            (first, None, "11111111"), (second, "Ärchive", "ABCDEF01"), (third, "Archive", "33333333"),
        ):
            db.execute(
                "UPDATE volumes SET label = ?, serial = ? WHERE id = (SELECT volume_id FROM locations WHERE id = ?)",
                (label, serial, location),
            )
    with NamiSyncService(ledger, history) as service:
        dispatcher = _dispatcher(service)

        def ids(query: str) -> list[int]:
            result = _call(dispatcher, "list_locations", {"after": None, "query": query})
            return [int(row["location_id"]) for row in result["page"]["locations"]]

        assert ids("archive") == [first, third]
        assert ids("PATH: Archive") == [first]
        assert ids("vol:Archive") == [third]
        assert ids("VoLuMe: ärchive abc") == [second]
        assert ids("vol:1111") == [first]
        assert ids("bcde") == [second]
        assert ids("path:bcde") == []  # Unmounted display includes the serial, but the path does not.
        assert ids(r"e:\ar") == [first]
        assert ids("path:strasse%_[]") == [second]
        assert ids("%") == [second]
        assert ids("vol:") == [first, second, third]


def test_locations_list_by_page_and_count_one_at_a_time(tmp_path: Path) -> None:
    ledger, history = _databases(tmp_path)
    ids = [_location(ledger, f"Folder {index}") for index in range(33)]
    photos = _location(ledger, "Photos", None, present=3, acknowledged=2)
    with NamiSyncService(ledger, history) as service:
        dispatcher = _dispatcher(service)
        first = _call(dispatcher, "list_locations", {"after": None})
        instance = first["page"]["ledger_instance"]
        assert instance == service.read_ledger_instance()
        matched = _call(dispatcher, "list_locations", {"after": None, "query": "Folder"})["page"]
        assert matched["next_after"] == str(ids[31])
        tail = _call(dispatcher, "list_locations", {
            "after": matched["next_after"], "query": "Folder", "ledger_instance": matched["ledger_instance"],
        })["page"]
        assert [row["location_id"] for row in tail["locations"]] == [str(ids[32])]
        assert tail["next_after"] is None
        [match] = _call(dispatcher, "list_locations", {"after": None, "query": "photos"})["page"]["locations"]
        assert match["location_id"] == str(photos)
        assert (first["state"], first["reason"]) == ("listed", None)
        assert [row["location_id"] for row in first["page"]["locations"]] == [str(i) for i in ids[:32]]
        assert first["page"]["next_after"] == str(ids[31])
        second = _call(dispatcher, "list_locations", {"after": first["page"]["next_after"], "ledger_instance": instance})
        assert second["page"]["ledger_instance"] == instance
        assert second["page"]["next_after"] is None
        assert [row["text"] for row in second["page"]["locations"]][0] == "E:\\Folder 32"
        row = second["page"]["locations"][1]
        assert (row["location_id"], row["volume_label"], row["last_recorded_at"]) == (
            str(photos), "Archive", "2026-01-02T03:04:05.123456+00:00")
        # A listed location reads exactly as its reviews name it: the page never
        # confirms a review naming anything else (data_commands.js).
        assert row["text"] == f"Photos on volume {row['volume_serial']}"
        for listed in (first["page"]["locations"][0], row):
            for command in ("review_purge", "review_forget"):
                review = _on(dispatcher, command, int(listed["location_id"]))["review"]
                assert review["text"] == listed["text"]
        assert _on(dispatcher, "read_location_counts", photos, ledger_instance=instance) == {
            "state": "counted", "reason": None, "counts": {
                "rows": 5, "verified": 0, "unverified": 5, "modified": 0, "mismatched": 0,
                "missing": 0, "acknowledged": 2, "mappings": 0,
            },
        }
        # An id the ledger does not hold is gone, never another place.
        for command, field in (
            ("read_location_counts", "counts"), ("review_purge", "review"), ("review_forget", "review"),
        ):
            more = {"ledger_instance": instance} if field == "counts" else {}
            assert _on(dispatcher, command, 9_999, **more) == {"state": "gone", "reason": None, field: None}


def test_restore_reusing_a_location_id_invalidates_counts_and_cursor(tmp_path: Path) -> None:
    service, ledger, _ = _open_pair(tmp_path)
    with service:
        dispatcher = _dispatcher(service)
        location = _location(ledger, "Restored", present=3)
        assert _call(dispatcher, "backup_databases", {})["state"] == "done"
        [backup] = _backups(dispatcher, "ledger")
        with closing(sqlite3.connect(ledger)) as db, db:
            db.execute("UPDATE locations SET volume_relative_path='Other', volume_relative_path_key='OTHER'")
            db.execute("DELETE FROM inventory")
        for i in range(32):
            _location(ledger, f"Folder {i}")
        first = _call(dispatcher, "list_locations", {"after": None})["page"]
        previous = first["ledger_instance"]
        assert first["locations"][0]["text"] == r"E:\Other" and first["next_after"] == "32"
        assert _on(dispatcher, "read_location_counts", location, ledger_instance=previous)["counts"]["rows"] == 0
        assert _restore(dispatcher, "ledger", backup)["state"] == "done"

        for old_id in (location, 33):
            assert _on(dispatcher, "read_location_counts", old_id, ledger_instance=previous) == {
                "state": "replaced", "reason": None, "counts": None}
        assert _call(dispatcher, "list_locations", {"after": first["next_after"], "ledger_instance": previous}) == {
            "state": "replaced", "reason": None, "page": None}
        fresh = _call(dispatcher, "list_locations", {"after": None})["page"]
        assert fresh["ledger_instance"] != previous
        assert fresh["locations"][0]["text"] == r"E:\Restored"
        assert _on(dispatcher, "read_location_counts", location, ledger_instance=fresh["ledger_instance"])[
            "counts"]["rows"] == 3


@pytest.mark.parametrize(("command", "field"), [("list_locations", "page"), ("read_location_counts", "counts")])
def test_ledger_replaced_during_location_read(tmp_path: Path, monkeypatch, command, field) -> None:
    ledger, history = _databases(tmp_path)
    location = _location(ledger, "Photos", present=1)
    with NamiSyncService(ledger, history) as service:
        dispatcher = _dispatcher(service)
        payload = {"after": None} if field == "page" else {
            "location_id": str(location), "ledger_instance": service.read_ledger_instance()}
        read = getattr(service, command)

        def replace_during_read(*args, **kwargs):
            result = read(*args, **kwargs)
            replace_ledger_instance(ledger)
            return result

        monkeypatch.setattr(service, command, replace_during_read)
        assert _call(dispatcher, command, payload) == {"state": "replaced", "reason": None, field: None}


def test_purge_and_forget_commit_only_what_was_reviewed(tmp_path: Path) -> None:
    ledger, history = _databases(tmp_path)
    photos = _location(ledger, "Photos", present=3, acknowledged=2)
    music = _location(ledger, "Music", present=1, acknowledged=1)
    with NamiSyncService(ledger, history) as service:
        dispatcher = _dispatcher(service)
        purge = _on(dispatcher, "review_purge", photos)["review"]
        forget = _on(dispatcher, "review_forget", photos)["review"]
        assert purge == {
            "text": "E:\\Photos", "rows": 2, "correspondence_pairs": 0, "paired_warning": None,
            "history_problem": None, "token": purge["token"],
        }
        assert forget == {
            "text": "E:\\Photos", "rows": 5, "mappings": 0, "removed_mappings": 0,
            "correspondence_pairs": 0, "run_rows": 0, "history_problem": None, "token": forget["token"],
        }
        before = _rows(ledger)
        changed = {"state": "refused", "refusal": "changed", "task_ids": [], "other_tasks": 0, "result": None}
        # Another location's, the other action's and a made-up token delete nothing.
        for command, location, token in (
            ("commit_purge", music, purge["token"]), ("commit_forget", music, forget["token"]),
            ("commit_purge", photos, forget["token"]), ("commit_forget", photos, purge["token"]),
            ("commit_purge", photos, TOKEN),
        ):
            assert _on(dispatcher, command, location, token=token) == changed, (command, location)
        assert _on(dispatcher, "commit_forget", 9_999, token=forget["token"]) == {
            **changed, "refusal": "unknown-location"}
        assert _rows(ledger) == before
        assert _on(dispatcher, "commit_purge", photos, token=purge["token"]) == {
            "state": "done", "refusal": None, "task_ids": [], "other_tasks": 0,
            "result": {"rows": 2, "history": "recorded", "history_direction": None},
        }
        assert [path for location, path in _rows(ledger) if location == photos] == ["p0", "p1", "p2"]
        # The forget was reviewed before the purge changed the location.
        assert _on(dispatcher, "commit_forget", photos, token=forget["token"]) == changed
        token = _on(dispatcher, "review_forget", photos)["review"]["token"]
        assert _on(dispatcher, "commit_forget", photos, token=token)["result"] == {
            "rows": 3, "history": "recorded", "history_direction": None}
        assert _rows(ledger) == [(music, "p0"), (music, "m0")]
        runs = _call(dispatcher, "list_history_runs",
                     {"activity_kind": "purge", "since": None, "until": None, "after": None})
        # The purge shows the path it recorded, its location forgotten since; the
        # refused ones are recorded too.
        completed = [run for run in runs["page"]["runs"] if run["headline"] == "success"]
        assert [run["subject_location"] for run in completed] == [
            {"state": "recorded", "location_id": str(photos), "text": "E:\\Photos", "reason": None}]


def test_a_token_reviewed_in_another_ledger_deletes_nothing(tmp_path: Path) -> None:
    ledger, history = _databases(tmp_path)
    photos = _location(ledger, "Photos", present=1, acknowledged=1)
    with NamiSyncService(ledger, history) as service:
        dispatcher = _dispatcher(service)
        tokens = {kind: _on(dispatcher, f"review_{kind}", photos)["review"]["token"]
                  for kind in ("purge", "forget")}
    replace_ledger_instance(ledger)  # a restore: the same rows and ids, another ledger
    before = _rows(ledger)
    with NamiSyncService(ledger, history) as service:
        dispatcher = _dispatcher(service)
        for kind, token in tokens.items():
            assert _on(dispatcher, f"commit_{kind}", photos, token=token)["refusal"] == "changed"
    assert _rows(ledger) == before


def test_a_location_an_open_task_uses_names_that_task(tmp_path: Path) -> None:
    ledger, history = _databases(tmp_path / "data")
    source, target = tmp_path / "source", tmp_path / "target"
    source.mkdir()
    target.mkdir()
    assert main(["inventory", str(source), "--database", str(ledger), "--history-database", str(history)],
                stdin=io.StringIO(), stdout=io.StringIO(), stderr=io.StringIO()) == EXIT_SUCCESS
    with NamiSyncService(ledger, history) as service:
        dispatcher = _dispatcher(service)
        started = _start(
            dispatcher, "start_plan",
            source_id=_choose(dispatcher, "source", {"kind": "literal_path", "path": str(source)})["choice_id"],
            target_id=_choose(dispatcher, "target", {"kind": "literal_path", "path": str(target)})["choice_id"],
        )
        assert service.wait(started["session_id"]).state == "completed"
        task_id = started["task_id"]
        [row] = _call(dispatcher, "list_locations", {"after": None})["page"]["locations"]
        location = int(row["location_id"])
        for kind in ("purge", "forget"):
            token = _on(dispatcher, f"review_{kind}", location)["review"]["token"]
            assert _on(dispatcher, f"commit_{kind}", location, token=token) == {
                "state": "refused", "refusal": "tasks", "task_ids": [task_id],
                "other_tasks": 0, "result": None,
            }
        # A plan stops no check or backup, and a ledger restore, which it does stop, names it.
        assert _call(dispatcher, "check_databases", {})["state"] == "checked"
        assert _call(dispatcher, "backup_databases", {})["state"] == "done"
        [name] = _backups(dispatcher, "ledger")
        assert _restore(dispatcher, "ledger", name) == {
            "state": "refused", "reason": "tasks", "task_ids": [task_id], "other_tasks": 0,
            "guidance": [{"command": False, "text": "1 open task(s) in this window use the ledger. "
                          "Close them, then restore again."}],
            "kept": None, "history": None,
        }
        # A plan no task shows is only counted.
        session = service.start_plan(str(source), str(target))
        deadline = monotonic() + 10
        while service.get_session(session.session_id).result is None:
            assert monotonic() < deadline, "the plan did not finish"
            sleep(0.01)
        refused = _restore(dispatcher, "ledger", name)
        assert (refused["reason"], refused["task_ids"], refused["other_tasks"]) == ("tasks", [task_id], 1)


def test_leftovers_list_beside_running_work_and_never_under_maintenance(tmp_path: Path) -> None:
    ledger, history = _databases(tmp_path)
    (tmp_path / f"ledger.db.migration-{HEX}.tmp").write_bytes(b"xx")
    (tmp_path / "history.db.backup-v8-20261125T010203456789Z").write_bytes(b"xxx")
    (tmp_path / "history.db.backup-20261126T010203456789Z").write_bytes(b"x")
    (tmp_path / "history.db.backup-g10-20261121T010203456789Z").write_bytes(b"x")
    (tmp_path / "history.db.backup-yesterday").write_bytes(b"x")  # no name NamiSync gives
    empty = {"temporary_count": 0, "temporaries": [], "backup_count": 0, "backups": []}
    found = {"databases": [
        {**empty, "role": "ledger", "state": "listed", "folder": str(tmp_path), "name": "ledger.db",
         "temporary_count": 1,
         "temporaries": [{"name": f"ledger.db.migration-{HEX}.tmp", "kind": "migration", "size": 2, "shell_id": ANY, "deletion": ANY}]},
        {**empty, "role": "history", "state": "listed", "folder": str(tmp_path), "name": "history.db",
         "backup_count": 3, "backups": [
             {"name": "history.db.backup-g10-20261121T010203456789Z", "archive": False, "version": None,
              "at": "2026-11-21T01:02:03.456789+00:00", "size": 1, "shell_id": ANY, "deletion": ANY},
             {"name": "history.db.backup-20261126T010203456789Z", "archive": False, "version": None,
              "at": "2026-11-26T01:02:03.456789+00:00", "size": 1, "shell_id": ANY, "deletion": ANY},
             {"name": "history.db.backup-v8-20261125T010203456789Z", "archive": False, "version": 8,
              "at": "2026-11-25T01:02:03.456789+00:00", "size": 3, "shell_id": ANY, "deletion": None}]},
    ]}
    with NamiSyncService(ledger, history) as service:
        dispatcher = _dispatcher(service)
        # Both databases open, and another session's shared claim held.
        assert _call(dispatcher, "list_locations", {"after": None})["state"] == "listed"
        for database, main in zip(found["databases"], (ledger, history)):
            wal = Path(f"{main}-wal")
            database["current"] = {
                "size": str(main.stat().st_size),
                "mtime_ns": str(main.stat().st_mtime_ns),
                "wal_size": str(wal.stat().st_size) if wal.exists() else "missing",
            }
        with acquire_database_claim(ledger, exclusive=False):
            assert _call(dispatcher, "list_database_leftovers", {}) == found
        # Whoever holds the exclusive claim may be writing a temporary now.
        with acquire_database_claim(ledger, exclusive=True):
            listed = _call(dispatcher, "list_database_leftovers", {})["databases"]
        assert listed == [
            {**empty, "role": "ledger", "state": "maintenance-active", "folder": str(tmp_path),
             "name": "ledger.db", "current": None},
            found["databases"][1],
        ]
        assert _call(dispatcher, "list_database_leftovers", {}) == found


def test_a_folder_that_cannot_be_listed_is_unavailable_never_clean(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    import namisync.db.maintenance as maintenance

    (tmp_path / "h").mkdir()
    ledger, history = tmp_path / "ledger.db", tmp_path / "h" / "history.db"
    scandir = maintenance.os.scandir

    def denied(path):
        if Path(path) == tmp_path:
            raise PermissionError(13, "Access is denied", str(path))
        return scandir(path)

    with NamiSyncService(ledger, history) as service:
        dispatcher = _dispatcher(service)
        monkeypatch.setattr(maintenance.os, "scandir", denied)
        listed = _call(dispatcher, "list_database_leftovers", {})["databases"]
        monkeypatch.undo()
    assert [(entry["role"], entry["state"]) for entry in listed] == [
        ("ledger", "unavailable"), ("history", "listed")]
    assert listed[0]["current"] is None
    assert listed[1]["current"] == {"size": "missing", "mtime_ns": None, "wal_size": "missing"}


# --- the databases' own actions (M2-B3b) -----------------------------------------


def _open_pair(directory: Path) -> tuple[NamiSyncService, Path, Path]:
    """A service as the desktop holds it, over a new pair it has open."""

    directory.mkdir(parents=True, exist_ok=True)
    ledger, history = directory / "ledger.db", directory / "history.db"
    service = NamiSyncService(ledger, history)
    assert service.initialize_database_contracts().state == "ready"
    assert service.adopt_database_contracts().state == "ready"
    service.list_locations(), service.list_history()
    return service, ledger, history


def _backups(dispatcher: BridgeDispatcher, role: str) -> list[str]:
    databases = _call(dispatcher, "list_database_leftovers", {})["databases"]
    return [backup["name"] for database in databases if database["role"] == role
            for backup in database["backups"]]


def _restore(dispatcher: BridgeDispatcher, role: str, name: str) -> dict[str, object]:
    return _call(dispatcher, "restore_database", {"role": role, "backup": name})


def test_the_databases_are_checked_backed_up_and_restored_by_listed_name(tmp_path: Path, monkeypatch) -> None:
    from namisync.db import settings
    service, ledger, history = _open_pair(tmp_path)
    with service:
        dispatcher = _dispatcher(service)
        _location(ledger, "Before")
        assert _call(dispatcher, "check_databases", {}) == {"state": "checked", "databases": [
            {"role": role, "state": "ok", "guidance": []} for role in ("ledger", "history")]}
        assert _call(dispatcher, "backup_databases", {}) == {
            "state": "done", "reason": None, "guidance": [], "backed_up": ["ledger", "history"],
            "removed": 0, "not_removed": [], "unlisted": []}
        [name] = _backups(dispatcher, "ledger")
        reviewed = _call(dispatcher, "review_restore", {"role": "ledger", "backup": name})
        [listed] = _call(dispatcher, "list_database_leftovers", {})["databases"][0]["backups"]
        assert listed.pop("deletion")
        assert len(listed.pop("shell_id")) == 32
        assert reviewed == {"state": "reviewed", "review": {**listed, "history_problem": None}}
        _location(ledger, "After")

        restored = _restore(dispatcher, "ledger", name)

        [kept, source] = _backups(dispatcher, "ledger")
        assert source == name and restored == {
            "state": "done", "reason": None, "guidance": [], "task_ids": [], "other_tasks": 0,
            "kept": kept, "history": {"state": "recorded", "problem": None, "direction": None}}
        assert [row["text"] for row in _call(dispatcher, "list_locations", {"after": None})["page"]["locations"]] == [
            "E:\\Before"]
        runs = _call(dispatcher, "list_history_runs",
                     {"activity_kind": None, "since": None, "until": None, "after": None})["page"]["runs"]
        assert [run["activity_kind"] for run in runs] == ["restore"]

        [name] = _backups(dispatcher, "history")
        assert _call(dispatcher, "review_restore", {"role": "history", "backup": name})["state"] == "reviewed"
        store = settings.SemanticSettingsStore(service.settings_path)
        store.set_auto_prune((30, 365))
        assert _restore(dispatcher, "history", name)["auto_prune_disabled"] is True
        assert not service.read_settings().auto_prune

        def fail_write(path, payload):
            raise PermissionError(path)

        store.set_auto_prune((30, 365))
        monkeypatch.setattr(settings, "_atomic_write", fail_write)
        result = _restore(dispatcher, "history", name)
        assert result["state"] == "done" and result["auto_prune_disabled"] is False
        assert service.read_settings().auto_prune


@pytest.mark.parametrize("role", ["ledger", "history"])
def test_reset_archive_restores_only_by_exact_listed_name(tmp_path, role):
    ledger, history = _databases(tmp_path)
    with NamiSyncService(ledger, history) as service:
        archive = service.reset_database(role, lambda review: review.token).reset.kept
        dispatcher = _dispatcher(service)
        files = _call(dispatcher, "list_database_leftovers", {})["databases"][int(role == "history")]
        [row] = files["backups"]
        assert row["archive"] is True
        assert (files["backup_count"], row["name"], row["deletion"]) == (1, archive.name, None)
        payload = {"role": role, "backup": archive.name}
        assert _call(dispatcher, "review_restore", payload)["review"]["size"] == archive.stat().st_size
        assert _restore(dispatcher, role, archive.name)["state"] == "done"
        assert archive.exists()
        archive.rename(tmp_path / "moved")
        assert _call(dispatcher, "review_restore", payload)["state"] == "gone"
        assert _restore(dispatcher, role, archive.name)["reason"] == "backup-gone"


def test_prune_days_preserve_the_other_windows_edit(tmp_path):
    ledger, history = _databases(tmp_path)
    with NamiSyncService(ledger, history) as service:
        dispatcher = _dispatcher(service)
        assert _call(dispatcher, "read_prune_days", {})["changes_days"] == 365
        service.save_changed_settings(SemanticSettingsPatchView(), changes_days=90)
        assert _call(dispatcher, "save_prune_days", {"all_details_days": 20}) == {
            "all_details_days": 20, "changes_days": 90,
        }
        assert _call(dispatcher, "save_prune_days", {"all_details_days": 100}) == {
            "state": "conflict", "days": {"all_details_days": 20, "changes_days": 90},
        }


@pytest.mark.parametrize("change", ["other-window", "cli", "failed", "compaction", "empty", "save", "empty-save"])
def test_auto_prune_requires_completion_and_the_same_saved_pair(tmp_path, monkeypatch, change):
    from namisync.db import prune
    from namisync.db.settings import SemanticSettingsStore
    from tests.interfaces._location_cli import _databases as options, _real

    ledger, history = _databases(tmp_path)
    if change not in ("empty", "empty-save"):
        seed_prunable_run(history)
    with NamiSyncService(ledger, history) as first, NamiSyncService(ledger, history) as second:
        dispatcher = _dispatcher(first)
        days = _call(dispatcher, "read_prune_days", {})
        review = _call(dispatcher, "review_prune", days)["review"]
        assert not first.read_settings().auto_prune
        original = SemanticSettingsStore.set_auto_prune

        def intervene(store, confirmed):
            if confirmed and change in ("save", "empty-save"):
                raise PermissionError("settings.json")
            if confirmed and change == "other-window":
                second.save_changed_settings(SemanticSettingsPatchView(), changes_days=500)
            if confirmed and change == "cli":
                assert _real(tmp_path, "settings", "set", "all_details_days", "10", *options(tmp_path))[0] == 0
            return original(store, confirmed)

        def fail(*args):
            raise sqlite3.OperationalError("full")

        monkeypatch.setattr(SemanticSettingsStore, "set_auto_prune", intervene)
        if change == "failed":
            monkeypatch.setattr(prune, "_remove_run", fail)
        if change == "compaction":
            monkeypatch.setattr(prune, "_compact", fail)
        payload = {"token": review["token"], "enable": days}
        with acquire_database_claim(history, exclusive=False):
            assert _call(dispatcher, "commit_prune", payload)["reason"] == "history-in-use"
        assert not second.read_settings().auto_prune
        result = _call(dispatcher, "commit_prune", payload)
        enabled = change in ("empty", "compaction")
        assert result["enabled"] == second.read_settings().auto_prune == enabled
        assert result["settings_failed"] == (change in ("save", "empty-save"))
        if change == "save":
            assert result["stage_one"]["items"] == 1 and result["history"] == "recorded"
        assert result["compact_failed"] == (change == "compaction")
        assert result["state"] == ("stopped" if change == "failed" else "done")
        status = _call(dispatcher, "read_prune_status", {})
        assert status["auto_prune"] == enabled
        assert (status["last"] is None) == (change in ("empty", "empty-save", "failed"))
        if enabled:
            monkeypatch.setattr(first._runtime, "last_pruned", fail)
            status = _call(dispatcher, "read_prune_status", {})
            assert status["auto_prune"] and status["last"] is None
            _call(dispatcher, "save_prune_days", {"auto_prune": False})
            assert not second.read_settings().auto_prune
            assert _real(tmp_path, "settings", "set", "auto_prune", "true", *options(tmp_path))[0] == 2
            assert not first.read_settings().auto_prune


def test_prune_guidance_for_unusable_settings(tmp_path):
    ledger, history = _databases(tmp_path)
    seed_prunable_run(history)
    with NamiSyncService(ledger, history) as service:
        dispatcher = _dispatcher(service)
        days = _call(dispatcher, "read_prune_days", {})
        token = _call(dispatcher, "review_prune", days)["review"]["token"]
        (tmp_path / "settings.json").write_text("{", encoding="utf-8")
        for command, payload in (("read_prune_days", {}), ("save_prune_days", {"all_details_days": 2}),
                                 ("review_prune", days), ("commit_prune", {"token": token})):
            result = _call(dispatcher, command, payload)
            assert result["reason"] == "settings-unavailable"
            assert "settings.json beside the ledger database cannot be used" in result["direction"]


def test_prune_guidance_for_a_damaged_run(tmp_path):
    ledger, history = _databases(tmp_path)
    seed_prunable_run(history)
    with NamiSyncService(ledger, history) as service:
        dispatcher = _dispatcher(service)
        days = _call(dispatcher, "read_prune_days", {})
        token = _call(dispatcher, "review_prune", days)["review"]["token"]
        with closing(sqlite3.connect(history)) as db, db:
            triggers = db.execute(
                "SELECT name, sql FROM sqlite_schema WHERE type='trigger' AND tbl_name='history_runs'"
            ).fetchall()
            for name, _ in triggers:
                db.execute(f'DROP TRIGGER "{name}"')
            db.execute("UPDATE history_runs SET terminal_payload_hash = zeroblob(length(terminal_payload_hash))")
            for _, sql in triggers:
                db.execute(sql)
        assert _call(dispatcher, "review_prune", days)["reason"] == "damaged-run"
        assert _call(dispatcher, "commit_prune", {"token": token})["reason"] == "damaged-run"
        from namisync.db.settings import SemanticSettingsStore
        SemanticSettingsStore(service.settings_path).set_auto_prune((30, 365))
        service.start_auto_prune()
        deadline = monotonic() + 10
        while service._pruning:
            assert monotonic() < deadline
            sleep(0.005)
        status = _call(dispatcher, "read_prune_status", {})
        assert status["stopped"]["reason"] == "damaged-run" and status["last"] is None
        root = tmp_path / "source"
        root.mkdir()
        session = service.start_inventory(root_path=str(root))
        service.observe(session.session_id, lambda _update: None)
        assert service.wait(session.session_id).state == "completed"
        service.close_session(session.session_id)
        service.start_auto_prune()
        assert not service._pruning
        assert _call(dispatcher, "read_prune_status", {}) == status
        assert _call(dispatcher, "review_prune", days)["reason"] == "damaged-run"


def test_prune_uses_saved_days_and_rechecks_history(tmp_path):
    ledger, history = _databases(tmp_path)
    seed_prunable_run(history)
    with NamiSyncService(ledger, history) as service:
        dispatcher = _dispatcher(service)
        days = _call(dispatcher, "read_prune_days", {})
        review = _call(dispatcher, "review_prune", days)["review"]
        assert review["stage_one"] == {"items": 1, "runs": 1}
        payload = {"token": review["token"]}
        with acquire_database_claim(history, exclusive=False):
            assert _call(dispatcher, "commit_prune", payload)["reason"] == "history-in-use"
        changed = {"all_details_days": 1, "changes_days": 1}
        _call(dispatcher, "save_prune_days", {"all_details_days": 1})
        assert _call(dispatcher, "save_prune_days", {"changes_days": 1}) == changed
        assert service.read_settings().changes_days == 1
        assert _call(dispatcher, "review_prune", days)["reason"] == "changed"
        assert _call(dispatcher, "commit_prune", payload)["reason"] == "changed"
        with acquire_database_claim(history, exclusive=True):
            refused = _call(dispatcher, "review_prune", changed)
            assert refused["reason"] == "history-in-use" and refused["direction"] is None
        assert _call(dispatcher, "review_prune", changed)["review"]["stage_two"]["items"] == 1


def test_delete_rechecks_the_selected_backup_under_its_claim(tmp_path: Path) -> None:
    service, ledger, history = _open_pair(tmp_path)
    with service:
        dispatcher = _dispatcher(service)
        service.backup_databases()
        source = _backups(dispatcher, "ledger")[0]
        kept = _restore(dispatcher, "ledger", source)["kept"]

        def selection():
            files = _call(dispatcher, "list_database_leftovers", {})["databases"][0]
            assert files["backups"][0]["name"] == kept
            return {"role": "ledger", "token": files["backups"][0]["deletion"]}

        selected = selection()
        with acquire_database_claim(ledger, exclusive=False):
            assert _call(dispatcher, "delete_database_file", selected) == {"state": "database-in-use"}
        assert service.delete_database_file("history", selected["token"]) == "gone"
        target = tmp_path / kept
        replacement = tmp_path / "replacement"
        replacement.write_bytes(target.read_bytes())
        replacement.replace(target)
        assert _call(dispatcher, "delete_database_file", selected) == {"state": "gone"}
        current = selection()
        assert _call(dispatcher, "delete_database_file", current) == {"state": "done"}
        assert _call(dispatcher, "delete_database_file", current) == {"state": "gone"}
        assert not target.exists() and _backups(dispatcher, "ledger") == [source]
        assert ledger.exists() and history.exists() and len(_backups(dispatcher, "history")) == 1


def test_delete_excludes_live_peer_links_and_legacy_case_mismatch(tmp_path: Path) -> None:
    ledger = tmp_path / "ledger.db"
    peer = tmp_path / "ledger.db.backup-g1-20261121T010203456789Z"
    peer.write_bytes(b"live")
    legacy = tmp_path / "Ledger.db.backup-20261121T010203456789Z"
    legacy.write_bytes(b"legacy")
    link = tmp_path / "ledger.db.backup-g2-20261121T010203456789Z"
    link.hardlink_to(peer)
    with NamiSyncService(ledger, peer) as service:
        backups = service.list_database_leftovers()[0].files.maintenance_backups
        assert [(item.path.name, item.deletion) for item in backups] == [(link.name, None), (legacy.name, None)]
        assert service.delete_database_file("ledger", TOKEN) == "gone"
        assert peer.read_bytes() == link.read_bytes() == b"live"


def test_temporary_deletion_refreshes_after_denial_and_removes_only_one_file(tmp_path: Path) -> None:
    service, ledger, history = _open_pair(tmp_path)
    target = tmp_path / f"history.db.create-{HEX}.tmp"
    journal = Path(f"{target}-journal")
    neighbor = Path(f"{target}.other")
    for path in (target, journal, neighbor):
        path.write_bytes(b"test")
    with service:
        dispatcher = _dispatcher(service)

        def listed():
            files = _call(dispatcher, "list_database_leftovers", {})["databases"][1]
            return {item["name"]: item["deletion"] for item in files["temporaries"]}

        before = listed()
        assert before.keys() == {target.name, journal.name}
        selected = {"role": "history", "token": before[target.name]}
        with target.open("rb"):
            assert _call(dispatcher, "delete_database_file", selected) == {"state": "unavailable"}
            assert listed() == before
        assert _call(dispatcher, "delete_database_file", selected) == {"state": "done"}
        assert listed() == {journal.name: before[journal.name]}
        assert not target.exists() and journal.read_bytes() == neighbor.read_bytes() == b"test"
        assert ledger.exists() and history.exists()


def test_a_restore_opens_only_what_the_listing_names(tmp_path: Path) -> None:
    service, ledger, history = _open_pair(tmp_path / "data")
    with service:
        dispatcher = _dispatcher(service)
        _call(dispatcher, "backup_databases", {})
        [ours], [theirs] = _backups(dispatcher, "ledger"), _backups(dispatcher, "history")
        real = ledger.with_name(ours).read_bytes()
        # Another name's grammar, the other role's backup, a folder and a file removed since.
        (ledger.parent / "other.db.backup-20261125T010203456789Z").write_bytes(real)
        folder = ledger.with_name("ledger.db.backup-20261125T010203456789Z")
        folder.mkdir()
        removed = "ledger.db.backup-20261124T010203456789Z"
        before = _rows(ledger)
        for name in ("other.db.backup-20261125T010203456789Z", theirs, folder.name, removed):
            for command, gone in (
                ("review_restore", {"state": "gone", "review": None}),
                ("restore_database", {"state": "refused", "reason": "backup-gone", "task_ids": [],
                                      "other_tasks": 0, "kept": None, "history": None}),
            ):
                reply = _call(dispatcher, command, {"role": "ledger", "backup": name})
                assert {key: reply[key] for key in gone} == gone, (command, name)
        assert _rows(ledger) == before and _backups(dispatcher, "ledger") == [ours]
        with acquire_database_claim(ledger, exclusive=True):
            assert _call(dispatcher, "review_restore", {"role": "ledger", "backup": ours}) == {
                "state": "maintenance-active", "review": None}
            assert _restore(dispatcher, "ledger", ours)["reason"] == "database-in-use"
            assert _call(dispatcher, "check_databases", {}) == {"state": "in-use", "databases": []}
            assert _call(dispatcher, "backup_databases", {})["reason"] == "database-in-use"


def test_each_unusable_backup_is_refused_with_restores_own_reason(tmp_path: Path) -> None:
    service, ledger, history = _open_pair(tmp_path)
    with service:
        dispatcher = _dispatcher(service)
        _call(dispatcher, "backup_databases", {})
        [ours], [theirs] = _backups(dispatcher, "ledger"), _backups(dispatcher, "history")
        ours, theirs = (ledger.with_name(name).read_bytes() for name in (ours, theirs))
        name = "ledger.db.backup-v5-20261125T010203456789Z"

        def newer(path: Path) -> None:
            path.write_bytes(ours)
            with closing(sqlite3.connect(path, isolation_level=None)) as connection:
                connection.execute("UPDATE schema_metadata SET value = '99' WHERE key = 'schema_version'")

        for reason, write in (
            ("backup-damaged", lambda path: path.write_bytes(b"x" * 4096)),
            ("backup-wrong-role", lambda path: path.write_bytes(theirs)),
            ("backup-newer", newer),
        ):
            write(ledger.with_name(name))
            refused = _restore(dispatcher, "ledger", name)
            assert (refused["state"], refused["reason"], refused["kept"], refused["history"]) == (
                "refused", reason, None, None), refused


def test_a_database_that_fails_its_check_gets_its_restore_as_a_command(tmp_path: Path) -> None:
    service, ledger, history = _open_pair(tmp_path / "it's \u202e here")
    with service:
        dispatcher = _dispatcher(service)
        _call(dispatcher, "backup_databases", {})
        [name] = _backups(dispatcher, "ledger")
        with closing(sqlite3.connect(ledger, isolation_level=None)) as connection:
            connection.execute("PRAGMA foreign_keys = OFF")
            connection.execute("INSERT INTO mappings(source_location_id, target_location_id, created_at) "
                               "VALUES (1000, 2000, '2026-01-01T00:00:00.000000Z')")
        before = {path.name for path in ledger.parent.iterdir()}
        guidance = service.desktop_guidance()

        [found, beside] = _call(dispatcher, "check_databases", {})["databases"]

        assert (found["state"], beside) == (
            "foreign-key-violations", {"role": "history", "state": "ok", "guidance": []})
        assert [line["text"] for line in found["guidance"] if line["command"]] == [guidance.command("check")]
        refused = _restore(dispatcher, "ledger", name)
        # The exact text, its hidden character included: only that reaches the files.
        assert (refused["reason"], refused["guidance"]) == ("target-held-open", [
            {"command": True, "text": guidance.restore_command("ledger", ledger.with_name(name))}])
        assert "\u202e" in refused["guidance"][0]["text"]
        backup = _call(dispatcher, "backup_databases", {})
        assert (backup["state"], backup["reason"], backup["backed_up"]) == ("refused", "backup-failed", [])
        assert any(line["command"] for line in backup["guidance"])
        assert {path.name for path in ledger.parent.iterdir()} == before


def _choose(dispatcher: BridgeDispatcher, purpose: str, candidate: dict[str, object]) -> dict[str, object]:
    return _call(dispatcher, "admit_location", {
        "purpose": purpose, "candidate": {**candidate, "selected_mount": None}})


def _start(dispatcher: BridgeDispatcher, command: str, **choices: str) -> dict[str, object]:
    task = _call(dispatcher, "create_task", {"command_id": uuid4().hex})["task_id"]
    more = {"options": _call(dispatcher, "read_setup", {"task_id": None})["snapshot"]["options"]
            } if command == "start_plan" else {}
    reply = _call(dispatcher, command, {"task_id": task, "command_id": uuid4().hex, **choices, **more})
    assert ("session_id" in reply) is ("error" not in reply)
    return reply


def test_an_id_of_the_replaced_ledger_reaches_no_folder_and_no_start(tmp_path: Path) -> None:
    """Two ledgers whose id 2 names different folders, and one window across their restore."""

    service, ledger, history = _open_pair(tmp_path / "data")
    folders = {name: tmp_path / name for name in ("source", "first", "second")}
    for folder in folders.values():
        folder.mkdir()
    databases = ["--database", str(ledger), "--history-database", str(history)]

    def sync(target: str) -> None:
        output = io.StringIO()
        pair = ["sync", str(folders["source"]), str(folders[target])]
        assert main([*pair, "--plan-only", "--json", *databases], stdin=io.StringIO(), stdout=output,
                    stderr=io.StringIO()) == EXIT_SUCCESS
        assert main([*pair, "--commit", json.loads(output.getvalue())["token"], *databases],
                    stdin=io.StringIO(), stdout=io.StringIO(), stderr=io.StringIO()) == EXIT_SUCCESS

    with service:
        dispatcher = _dispatcher(service)

        def recent_target() -> dict[str, object]:
            [target] = _call(dispatcher, "read_setup", {"task_id": None})["recents"]["targets"]
            return {"kind": "remembered_location", **{
                key: target[key] for key in ("location_id", "ledger_instance")}}

        (folders["source"] / "a.txt").write_text("a", encoding="utf-8")
        _call(dispatcher, "backup_databases", {})
        [empty] = _backups(dispatcher, "ledger")
        sync("first")
        first = recent_target()
        kept = _restore(dispatcher, "ledger", empty)["kept"]
        sync("second")
        second = recent_target()
        assert (first["location_id"], second["location_id"]) == ("2", "2")
        assert first["ledger_instance"] != second["ledger_instance"]

        typed = _choose(dispatcher, "source", {"kind": "literal_path", "path": str(folders["source"])})
        slots = {purpose: _choose(dispatcher, purpose, second) for purpose in ("source", "target", "inventory")}
        assert {choice["display"] for choice in slots.values()} == {str(folders["second"])}
        slots = {purpose: choice["choice_id"] for purpose, choice in slots.items()}

        assert _restore(dispatcher, "ledger", kept)["state"] == "done"

        # Admitted after the restore: refused, whatever that id names now.
        third = recent_target()
        assert third["location_id"] == "2"
        for candidate in (first, second):
            for purpose in ("source", "target", "inventory"):
                assert _choose(dispatcher, purpose, candidate) == {"error": "slot_unavailable"}
        # Admitted before it: each start and each saved preset is refused, naming what lapsed.
        assert _start(dispatcher, "start_plan", source_id=typed["choice_id"], target_id=slots["target"]) == {
            "error": "target_choice_unavailable"}
        assert _start(dispatcher, "start_plan", source_id=slots["source"], target_id=slots["target"]) == {
            "error": "slot_unavailable"}
        assert _start(dispatcher, "start_inventory", root_id=slots["inventory"]) == {"error": "slot_unavailable"}
        assert _call(dispatcher, "save_preset", {
            "kind": "inventory", "name": "Old", "root_id": slots["inventory"],
        }) == {"error": "slot_unavailable"}
        assert _call(dispatcher, "read_presets", {})["presets"] == []
        # The same folder chosen again, and the typed one untouched, start.
        chosen = _choose(dispatcher, "target", third)
        assert chosen["display"] == str(folders["first"])
        assert "session_id" in _start(
            dispatcher, "start_plan", source_id=typed["choice_id"], target_id=chosen["choice_id"])


def test_a_drive_chosen_for_a_remembered_folder_keeps_its_ledger(tmp_path: Path) -> None:
    service, ledger, _history = _open_pair(tmp_path / "data")
    folder = tmp_path / "folder"
    folder.mkdir()
    with service:
        # The folder's volume, mounted twice under one identity.
        runtime = service._runtime
        one_drive = runtime._mounted_volume_resolver

        class TwoDrives:
            probe_root = staticmethod(one_drive.probe_root)

            def mounted_volumes(self, volume_id, hints=()):
                [volume] = one_drive.mounted_volumes(volume_id, hints=hints)
                return (volume, replace(volume, mount_path="Q:\\"))

        binding = service.admit_location_candidate(LocationCandidate.literal(str(folder))).binding
        location = _location(ledger, binding.volume_relative_path, binding.selected_mount)
        with closing(sqlite3.connect(ledger)) as connection, connection:
            connection.execute("UPDATE volumes SET serial = ?, fs_type = ?",
                               (binding.volume_id.serial, binding.volume_id.fs_type))
        runtime._mounted_volume_resolver = TwoDrives()
        slots = FolderSlotTable()
        dispatcher = _dispatcher(service, slots)
        _call(dispatcher, "backup_databases", {})
        [backup] = _backups(dispatcher, "ledger")
        instance = service.remembered_locations().ledger_instance
        remembered = {"kind": "remembered_location", "location_id": str(location), "ledger_instance": instance}

        asked = _choose(dispatcher, "inventory", remembered)
        assert (asked["state"], asked["choice_id"], asked["candidates"]) == (
            "ambiguous", None, [binding.selected_mount, "Q:\\"])

        # The page sends the folder again with its drive. A continuation, which only
        # Browse makes today, names the retained folder instead.
        candidate = LocationCandidate.remembered(location, ledger_instance=instance)
        continuation = slots.store_continuation(
            candidate, service.admit_location_candidate(candidate), purpose="inventory", admit=lambda _id, kept: kept)

        def sent_again() -> dict[str, object]:
            return _call(dispatcher, "admit_location", {"purpose": "inventory", "candidate": {
                **remembered, "selected_mount": binding.selected_mount}})

        def continued() -> dict[str, object]:
            return _call(dispatcher, "admit_location", {
                "purpose": "inventory", "continuation_id": continuation, "mount_index": 0})

        chosen = []
        for choose in (sent_again, continued):
            reply = choose()
            assert (reply["state"], reply["display"]) == ("resolved", str(folder))
            candidate = slots.resolve(reply["choice_id"], purpose="inventory")
            assert (candidate.selected_mount, candidate.ledger_instance) == (binding.selected_mount, instance)
            chosen.append(reply["choice_id"])

        assert _restore(dispatcher, "ledger", backup)["state"] == "done"
        for choose in (sent_again, continued):
            assert choose() == {"error": "slot_unavailable"}
        for choice_id in chosen:
            assert _start(dispatcher, "start_inventory", root_id=choice_id) == {"error": "slot_unavailable"}


def test_a_restore_that_fails_midway_is_unknown() -> None:
    backup = "ledger.db.backup-20261125T010203456789Z"
    for role in ("ledger", "history"):
        registry = _Registry(sqlite3.OperationalError("disk I/O error"))
        assert _call(_dispatcher(registry), "restore_database", {"role": role, "backup": backup}) == {
            "error": "internal_error"}
    for command in ("check_databases", "backup_databases"):
        assert _call(_dispatcher(_Registry(RuntimeError("closed"))), command, {}) == {"error": "internal_error"}


def test_a_backup_says_what_it_made_and_what_it_could_not_remove(tmp_path: Path) -> None:
    ready = DatabasePairContract(DatabasePairState.READY)
    left = tuple((tmp_path / f"ledger.db.backup-{index}", "in use") for index in range(300))
    reply = _call(_dispatcher(_Registry(DatabasePairBackup(ready, (), (tmp_path,) * 4, left))), "backup_databases", {})
    assert (reply["state"], reply["removed"], len(reply["not_removed"]), reply["not_removed"][0]) == (
        "done", 4, 256, "ledger.db.backup-0")


@pytest.mark.parametrize("role", ["ledger", "history"])
def test_a_folder_that_could_not_be_listed_names_no_file_to_remove(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, role: str,
) -> None:
    service, _ledger, _history = _open_pair(tmp_path)
    with service:
        dispatcher = _dispatcher(service)
        real = rotate_backups

        def rotate(path, **options):
            with monkeypatch.context() as patch:
                if path.name == f"{role}.db":
                    patch.setattr("namisync.db.maintenance.os.scandir", _denied)
                return real(path, **options)

        monkeypatch.setattr("namisync.workflows.database_maintenance.rotate_backups", rotate)
        reply = _call(dispatcher, "backup_databases", {})
    assert (reply["state"], reply["removed"], reply["not_removed"], reply["unlisted"]) == ("done", 0, [], [role])


def _denied(_path: object) -> None:
    raise PermissionError("denied")


class _Registry:
    """Records calls; answers what each test gives it."""

    def __init__(self, answer: object = None) -> None:
        self.calls: list[tuple[object, ...]] = []
        self.answer = answer

    def read_ledger_instance(self):
        self.calls.append(("read_ledger_instance",))
        return TOKEN

    def __getattr__(self, name: str):
        def call(*args, **kwargs):
            self.calls.append((name, *args, *kwargs.values()))
            if isinstance(self.answer, BaseException):
                raise self.answer
            return self.answer

        return call


READS = (
    ("list_locations", {"after": None}, "page"),
    ("read_location_counts", {"location_id": "1", "ledger_instance": TOKEN}, "counts"),
    ("review_purge", {"location_id": "1"}, "review"),
    ("review_forget", {"location_id": "1"}, "review"),
)


@pytest.mark.parametrize(("error", "reason"), [
    (DatabaseBusyError("x"), "busy"),
    (DatabaseInUse("in use", Path("ledger.db")), "busy"),
    (DatabaseDamagedError("x"), "damaged"),
    (DatabaseMigrationRequired("x"), "admission-refused"),
    (PermissionError("denied"), "unavailable"),
])
def test_each_unreadable_reason_is_in_band(error: Exception, reason: str) -> None:
    for command, payload, field in READS:
        assert _call(_dispatcher(_Registry(error)), command, payload) == {
            "state": "unreadable", "reason": reason, field: None}


def test_data_reports_damage_found_after_schema_admission(tmp_path: Path) -> None:
    ledger, history = _databases(tmp_path)
    _location(ledger, "Photos")
    with closing(sqlite3.connect(ledger)) as db:
        page, = db.execute("SELECT rootpage FROM sqlite_schema WHERE name='locations'").fetchone()
        size, = db.execute("PRAGMA page_size").fetchone()
    # Leave the schema intact. Only reading the locations table sees damage.
    with ledger.open("r+b") as file:
        file.seek((page - 1) * size)
        file.write(b"\x00")
    with NamiSyncService(ledger, history) as service:
        with pytest.raises(sqlite3.DatabaseError) as error:
            service.list_locations()
        assert error.value.sqlite_errorcode & 0xff == sqlite3.SQLITE_CORRUPT
        dispatcher = _dispatcher(service)
        assert _call(dispatcher, "list_locations", {"after": None}) == {
            "state": "unreadable", "reason": "damaged", "page": None}


def test_a_commit_that_fails_midway_is_never_reported_as_a_refusal() -> None:
    # Only a typed refusal says nothing was deleted; the page treats any other
    # failure as unknown and looks again.
    for command in ("commit_purge", "commit_forget"):
        for error in (DatabaseBusyError("x"), sqlite3.OperationalError("disk I/O error"), RuntimeError("closed")):
            assert _call(_dispatcher(_Registry(error)), command,
                         {"location_id": "1", "token": TOKEN}) == {"error": "internal_error"}


def test_refusals_and_history_states_cross_exactly() -> None:
    task = "task-" + "1" * 32
    references = (ForgetTaskReference(task, "plan"), ForgetTaskReference(task, "inventory"),
                  ForgetTaskReference(None, "plan"))
    for command, refused in (("commit_purge", PurgeRefused), ("commit_forget", ForgetRefused)):
        registry = _Registry(refused(ForgetRefusal.TASKS, 1, r"C:\secret wording", references))
        assert _call(_dispatcher(registry), command, {"location_id": "1", "token": TOKEN}) == {
            "state": "refused", "refusal": "tasks", "task_ids": [task], "other_tasks": 1, "result": None}
        assert registry.calls == [(command, 1, TOKEN)]
    for history in ("recorded", "partial", "not-recorded"):
        remedy = None if history == "recorded" else HistoryRemedy(HistoryRemedyKind.WAIT)
        direction = None if remedy is None else (
            "Nothing needs repair: History can record again once that work ends."
        )
        record = MaintenanceRecord(history, None, None, remedy)
        purged = PurgeResultView(1, "E:\\Photos", 7, 3, record)
        forgotten = ForgetResultView(1, "E:\\Photos", 7, 1, 0, 3, 2, record)
        for command, result in (("commit_purge", purged), ("commit_forget", forgotten)):
            assert _call(_dispatcher(_Registry(result)), command, {"location_id": "1", "token": TOKEN})[
                "result"] == {"rows": 7, "history": history, "history_direction": direction}


BAD_IDS = (None, 1, True, "", "0", "01", "-1", "+1", " 1", "1\n", "1.0", "１", "1" * 20, str(MAX_SAFE_INTEGER + 1),
           "E:\\Photos", ["1"])
BAD_TOKENS = (None, 1, "", "a" * 31, "a" * 33, "A" * 32, "g" * 32, "a" * 32 + "\n")
STAMP = ".backup-20261125T010203456789Z"
BACKUP = f"ledger.db{STAMP}"
BAD_BACKUPS = (
    None, 1, "", STAMP, "ledger.db", "ledger.db.backup-20261125", f"{BACKUP}\n", f"{BACKUP} ", f"{BACKUP}-wal",
    f"C:\\Data\\{BACKUP}", f"..\\{BACKUP}", f"../{BACKUP}", f"{BACKUP}:stream", f"ledger.db:x{STAMP}",
    "ledger.db.backup-v0-20261125T010203456789Z", "ledger.db.restore-0123456789abcdef.tmp",
    "x" * 255 + STAMP, [BACKUP], "../ledger.db.archive-20261125T010203456789Z",
    "ledger.db.archive-20261125T010203456789Z-wal",
)


@pytest.mark.parametrize(("command", "payload"), [
    ("read_prune_days", {"extra": 1}),
    ("read_prune_status", {"extra": 1}),
    ("save_prune_days", {"auto_prune": True}),
    ("commit_prune", {"token": TOKEN, "enable": True}),
    *(("commit_prune", payload) for payload in (
        {}, {"token": TOKEN, "confirmed": True}, *({"token": token} for token in BAD_TOKENS))),
    *(("save_prune_days", payload) for payload in (
        {}, {"all_details_days": 1, "changes_days": 365}, {"unexpected": 1},
        {"changes_days": 18251}, {"all_details_days": False}, {"changes_days": 1.5}, {"all_details_days": 0},
    )),
    *(("review_prune", payload) for payload in ({}, {"all_details_days": 1}, {"all_details_days": 1, "changes_days": 2, "x": None},
                      *({"all_details_days": a, "changes_days": b}
                        for a, b in ((0, 1), (1, 18251), (True, 1), (2, 1), ("1", 2), (1, 1.5))))),
    ("list_locations", {}),
    ("list_locations", {"after": None, "limit": 5}),
    *(("list_locations", {"after": None, "query": query}) for query in (None, [], 2)),
    ("list_locations", {"after": "1"}),
    ("read_location_counts", {"location_id": "1"}),
    *((command, {key: value, "ledger_instance": TOKEN}) for command, key in (
        ("list_locations", "after"), ("read_location_counts", "location_id")) for value in BAD_IDS),
    *((command, {key: "1", "ledger_instance": value}) for command, key in (
        ("list_locations", "after"), ("read_location_counts", "location_id")) for value in BAD_TOKENS),
    *((command, payload) for command in ("read_location_counts", "review_purge", "review_forget")
      for payload in ({}, {"location_id": "1", "token": TOKEN}, *({"location_id": value} for value in BAD_IDS))),
    *((command, payload) for command in ("commit_purge", "commit_forget")
      for payload in ({}, {"location_id": "1"}, {"token": TOKEN},
                      {"location_id": "1", "token": TOKEN, "confirmed": True},
                      *({"location_id": value, "token": TOKEN} for value in BAD_IDS),
                      *({"location_id": "1", "token": value} for value in BAD_TOKENS))),
    *((command, payload) for command in ("list_database_leftovers", "check_databases", "backup_databases")
      for payload in ({"folder": "C:\\"}, {"role": "ledger"}, [], None)),
    *(("delete_database_file", payload) for payload in (
        {}, {"role": "ledger", "token": TOKEN, "path": BACKUP}, {"role": "both", "token": TOKEN},
        *({"role": "history", "token": token} for token in BAD_TOKENS))),
    *((command, payload) for command in ("review_restore", "restore_database") for payload in (
        {}, {"role": "ledger"}, {"backup": BACKUP}, {"role": "ledger", "backup": BACKUP, "confirmed": True},
        *({"role": role, "backup": BACKUP} for role in (None, "", "Ledger", "both", ["ledger"])),
        *({"role": "ledger", "backup": value} for value in BAD_BACKUPS))),
])
def test_data_payloads_are_bounded_before_any_call(command: str, payload: object) -> None:
    registry = _Registry()
    with pytest.raises(CommandPayloadError):
        _dispatcher(registry)._commands[command].invoke(payload, context=OPEN)
    assert _call(_dispatcher(registry), command, payload) == {"error": "invalid_payload"}
    assert registry.calls == []


def test_location_query_bound_before_dispatch_independent_of_the_envelope_wall() -> None:
    registry = _Registry()
    command = _dispatcher(registry)._commands["list_locations"]
    for invalid in ("é" * 32_769, "\ud800"):
        with pytest.raises(CommandPayloadError):
            command.invoke({"after": None, "query": invalid}, context=OPEN)
    assert registry.calls == []


def test_the_largest_replies_fit_the_response_wall() -> None:
    path = "\\".join(["\u4e00" * 254] * 129)[:32_767].rstrip("\\")
    name = "\u4e00" * 255
    current = CurrentDatabaseFiles(MAX_SIGNED_64, MAX_SIGNED_64, MAX_SIGNED_64)
    location = LedgerLocationView(MAX_SAFE_INTEGER, VolumeId("\u4e00" * 260, "NTFS"), "\u4e00" * 260, path, None,
                                  None, NOW, NOW)
    files = DatabaseLeftovers(
        "ledger",
        tuple(DatabaseTemporary(Path(name), "migration", MAX_SAFE_INTEGER, TOKEN) for _ in range(5_000)),
        tuple(MigrationBackup(Path(name), "ledger", 99, NOW, MAX_SAFE_INTEGER) for _ in range(2_500)),
        tuple(MaintenanceBackup(Path(name), NOW, MAX_SAFE_INTEGER, deletion=TOKEN) for _ in range(2_500)),
        tuple(DatabaseArchive(Path(name), NOW, MAX_SAFE_INTEGER) for _ in range(500)),
    )
    for command, payload, value in (
        ("list_locations", {"after": None}, LedgerLocationPageView((location,) * 256, 256)),
        ("review_purge", {"location_id": "1"}, PurgeReviewView(
            1, location.volume_id, path, None, path, 1, 1, 1, "\u4e00" * 1024, TOKEN, "\u4e00" * 1024)),
        ("list_database_leftovers", {}, tuple(
            DatabaseLeftoverListing(role, Path(path), "listed", files, name, current) for role in ("ledger", "history"))),
    ):
        result = _call(_dispatcher(_Registry(value)), command, payload)
        assert "error" not in result, (command, result)
        encoded = json.dumps(
            {"schema_version": 1, "request_id": "0" * 32, "ok": True, "result": result},
            ensure_ascii=False, sort_keys=True, separators=(",", ":"),
        ).encode()
        assert len(encoded) <= MAX_BRIDGE_RESPONSE_JSON_BYTES, (command, len(encoded))
        if command == "list_database_leftovers":
            for database in result["databases"]:
                assert (database["temporary_count"], len(database["temporaries"]),
                        database["backup_count"], len(database["backups"])) == (
                    5_000, 256, 5_500, 256)


def test_a_running_commit_delays_no_other_command() -> None:
    """pywebview gives each js_api call its own thread, so a commit of several
    seconds is safe only if nothing in the bridge serializes commands."""

    started, finish, answered = Event(), Event(), []

    class Registry:
        def commit_forget(self, _location, _token):
            started.set()
            assert finish.wait(WAIT_SECONDS)
            return ForgetResultView(1, "E:\\Photos", 7, 0, 0, 0, 0, MaintenanceRecord("recorded", None, None, None))

        def list_history_page(self, *_args, **_kwargs):
            return HistoryRunPageView((), None)

        def read_location_counts(self, _location):
            return None

        def require_ledger_instance(self, expected):
            assert expected == TOKEN

    dispatcher = _dispatcher(Registry())
    commit = Thread(target=lambda: answered.append(
        _on(dispatcher, "commit_forget", 1, token=TOKEN)))
    commit.start()
    try:
        assert started.wait(WAIT_SECONDS)
        assert _call(dispatcher, "list_history_runs",
                     {"activity_kind": None, "since": None, "until": None, "after": None})["state"] == "listed"
        assert _on(dispatcher, "read_location_counts", 2, ledger_instance=TOKEN)["state"] == "gone"
        assert answered == []
    finally:
        finish.set()
        commit.join(WAIT_SECONDS)
    assert answered[0]["state"] == "done"


@pytest.mark.parametrize("action", ("forget", "purge"))
def test_a_listing_never_refuses_this_windows_own_action(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, action: str,
) -> None:
    """The page lists leftovers as it opens, so a forget or purge may meet that
    listing's shared claim: it waits for the listing instead of refusing as in use."""

    import namisync.workflows.database_maintenance as maintenance

    ledger, history = _databases(tmp_path)
    photos = _location(ledger, "Photos", present=2, acknowledged=1)
    listing, release, answered = Event(), Event(), []
    find = maintenance.find_database_leftovers

    def slow(main, **kwargs):
        listing.set()
        assert release.wait(WAIT_SECONDS)
        return find(main, **kwargs)

    monkeypatch.setattr(maintenance, "find_database_leftovers", slow)
    with NamiSyncService(ledger, history) as service:
        dispatcher = _dispatcher(service)
        token = _on(dispatcher, f"review_{action}", photos)["review"]["token"]
        files = Thread(target=lambda: _call(dispatcher, "list_database_leftovers", {}))
        files.start()
        assert listing.wait(WAIT_SECONDS)
        commit = Thread(target=lambda: answered.append(_on(dispatcher, f"commit_{action}", photos, token=token)))
        commit.start()
        commit.join(0.3)
        waited = commit.is_alive()
        release.set()
        commit.join(WAIT_SECONDS)
        files.join(WAIT_SECONDS)
    assert waited and answered[0]["state"] == "done", answered


def test_data_wrappers_build_payloads_and_validate_replies_exactly(tmp_path: Path) -> None:
    node = _node_executable()
    assert node is not None, "Node.js is required for the Data bridge witness"
    # Real replies through the production specs, so the browser's validators are
    # checked against what Python sends.
    ledger, history = _databases(tmp_path)
    for index in range(32):
        _location(ledger, f"Folder {index}")
    photos = _location(ledger, "Photos", None, present=3, acknowledged=2)
    (tmp_path / f"ledger.db.create-{HEX}.tmp").write_bytes(b"xx")
    (tmp_path / "ledger.db.backup-v5-20261219T010203456789Z").write_bytes(b"xxx")
    unsound = _open_pair(tmp_path / "unsound")
    with unsound[0] as service:
        dispatcher = _dispatcher(service)
        _call(dispatcher, "backup_databases", {})
        with closing(sqlite3.connect(unsound[1], isolation_level=None)) as connection:
            connection.execute("PRAGMA foreign_keys = OFF")
            connection.execute("INSERT INTO mappings(source_location_id, target_location_id, created_at) "
                               "VALUES (1000, 2000, '2026-01-01T00:00:00.000000Z')")
        databases = {
            "unsound": _call(dispatcher, "check_databases", {}),
            "notBackedUp": _call(dispatcher, "backup_databases", {}),
            "heldOpen": _restore(dispatcher, "ledger", _backups(dispatcher, "ledger")[0]),
            "backupGone": _restore(dispatcher, "ledger", BACKUP),
        }
    with NamiSyncService(ledger, history) as service:
        dispatcher = _dispatcher(service)
        first = _call(dispatcher, "list_locations", {"after": None})
        instance = first["page"]["ledger_instance"]
        replies = {
            "list": first,
            "last": _call(dispatcher, "list_locations", {"after": "32", "ledger_instance": instance}),
            "counts": _on(dispatcher, "read_location_counts", photos, ledger_instance=instance),
            "gone": _on(dispatcher, "read_location_counts", 9_999, ledger_instance=instance),
            "oldCounts": _on(dispatcher, "read_location_counts", photos, ledger_instance=TOKEN),
            "oldPage": _call(dispatcher, "list_locations", {"after": "32", "ledger_instance": TOKEN}),
            "purge": _on(dispatcher, "review_purge", photos),
            "forget": _on(dispatcher, "review_forget", photos),
            "files": _call(dispatcher, "list_database_leftovers", {}),
            "refused": _on(dispatcher, "commit_purge", photos, token=TOKEN),
        }
        seed_prunable_run(history)
        seed_prunable_run(history, 400)
        replies["days"] = _call(dispatcher, "read_prune_days", {})
        replies["saved"] = _call(dispatcher, "save_prune_days", dict(all_details_days=20))
        replies["prune"] = _call(dispatcher, "review_prune", replies["saved"])
        replies["pruned"] = _call(dispatcher, "commit_prune", {"token": replies["prune"]["review"]["token"]})
        assert replies["pruned"]["history"] == "recorded"
        replies["status"] = _call(dispatcher, "read_prune_status", {})
        replies["purged"] = _on(dispatcher, "commit_purge", photos, token=replies["purge"]["review"]["token"])
        replies |= databases | {
            "checked": _call(dispatcher, "check_databases", {}),
            "backedUp": _call(dispatcher, "backup_databases", {}),
        }
        name = _backups(dispatcher, "ledger")[0]
        replies |= {
            "files": _call(dispatcher, "list_database_leftovers", {}),
            "reviewed": _call(dispatcher, "review_restore", {"role": "ledger", "backup": name}),
            "restored": _restore(dispatcher, "ledger", name),
        }
        replies["restoreTasks"] = {**replies["restored"], "state": "refused", "reason": "tasks",
                                   "task_ids": ["task-" + "1" * 32], "kept": None, "history": None}
        # An unfinished saved task with no session in this window blocks either restore.
        with closing(DesktopRecovery(tmp_path / "recovery.db")) as store:
            store.prepare(lambda task: None, pytest.fail)
            store.publish()
            task = RecoveryTask(
                "task-" + TOKEN, (RecoveryFolder(VolumeId("1", "NTFS"), ""),),
                None, "verify", "2" * 32, "3" * 32, True, ledger_instance_id="4" * 32,
                queue=RecoveryQueue(1, NOW, "host", None, None, 1, held=True, started_at=NOW),
            )
            store.commit((), (task,), [b"input"])
            replies["savedWork"] = {}
            for database in replies["files"]["databases"]:
                role = database["role"]
                backups = _backups(dispatcher, role)
                replies["savedWork"][role] = _restore(dispatcher, role, database["backups"][0]["name"])
                reset = service.reset_database(role, pytest.fail)
                assert reset.contract.reason == "tasks" and "Saved work" in reset.contract.guidance
                assert reset.reset is reset.history is reset.kept is None
                assert _backups(dispatcher, role) == backups
            assert store.read() == (task,)
    assert [replies[key]["state"] for key in ("purged", "backedUp", "restored")] == ["done"] * 3
    assert replies["heldOpen"]["reason"] == "target-held-open"
    fixture = tmp_path / "data_replies.json"
    fixture.write_text(json.dumps({
        "location": str(photos), "replies": replies,
        "work": {command: COMMAND_POLICY[command].work for command in DATA_COMMANDS},
    }), encoding="utf-8")
    completed = run_node_probe([
        str(node), str(PROJECT_ROOT / "tests/assets/data_bridge_probe.mjs"),
        str(PROJECT_ROOT / ASSET_ROOT / "bridge.js"), str(fixture),
    ], timeout=20)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert (completed.stdout, completed.stderr) == ("ok\n", "")


def test_data_bounds_and_vocabularies_match_python_owners() -> None:
    source = (PROJECT_ROOT / ASSET_ROOT / "bridge.js").read_text(encoding="utf-8")
    assert re.findall(r"const MAX_KEEP_DAYS = (\d+);", source) == [str(commands.MAX_KEEP_DAYS)]
    assert re.findall(r"const LOCATION_PAGE_SIZE = (\d+);", source) == [str(commands._LOCATION_PAGE_SIZE)]
    assert re.findall(r"const LEFTOVER_LIMIT = (\d+);", source) == [str(commands._LEFTOVER_LIMIT)]
    states = re.search(r"const CHECK_STATES = Object\.freeze\((\[[^\]]*\])\);", source)
    assert sorted(json.loads(states.group(1))) == sorted(state.value for state in DatabaseCheckState)
    refusals = re.search(r"const LOCATION_REFUSALS = Object\.freeze\((\[[^\]]*\])\);", source)
    assert json.loads(refusals.group(1)) == [refusal.value for refusal in ForgetRefusal]
