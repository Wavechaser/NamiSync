"""The Data page's commands (M2-B3a): exact ingress, in-band states, purge and forget."""

from __future__ import annotations

from contextlib import closing
import io
import json
from pathlib import Path
import re
import sqlite3
from threading import Event, Thread
from types import SimpleNamespace

import pytest

from namisync.core.models import VolumeId
from namisync.core.scalars import MAX_SAFE_INTEGER
from namisync.db.claims import DatabaseInUse, acquire_database_claim
from namisync.db.contracts import DatabaseBusyError, DatabaseDamagedError
from namisync.db.maintenance import DatabaseLeftovers, DatabaseTemporary, MigrationBackup
from namisync.db.schema import DatabaseMigrationRequired, initialize_history, initialize_ledger
from namisync.interfaces.cli import EXIT_SUCCESS, main
from namisync.interfaces.service import NamiSyncService
from namisync.interfaces.web import commands
from namisync.interfaces.web.bridge import (
    MAX_BRIDGE_RESPONSE_JSON_BYTES,
    AdmissionGranted,
    BridgeDispatcher,
)
from namisync.interfaces.web.commands import CommandPayloadError, production_command_specs
from namisync.interfaces.web.drain import TaskRegistry
from namisync.interfaces.web.readiness import CommandPhase, ReadinessContext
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
from namisync.workflows.database_maintenance import DatabaseLeftoverListing
from namisync.workflows.models import ForgetTaskReference, HistoryRemedy, HistoryRemedyKind

from _command_catalog import COMMAND_POLICY
from _db_fixtures import NOW, replace_ledger_instance
from _frontend_test_support import ASSET_ROOT, _node_executable, run_node_probe


PROJECT_ROOT = Path(__file__).parents[3]
OPEN = ReadinessContext(CommandPhase.OPEN, 7)
TOKEN = "a" * 32
HEX = "0123456789abcdef"
WAIT_SECONDS = 20.0
DATA_COMMANDS = (
    "list_locations", "read_location_counts", "review_purge", "commit_purge",
    "review_forget", "commit_forget", "list_database_leftovers",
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


def _dispatcher(registry) -> BridgeDispatcher:
    return BridgeDispatcher(
        document=SimpleNamespace(require_trusted=lambda: None),
        commands=production_command_specs(
            picker=lambda: None, slots=FolderSlotTable(), registry=registry, cosmetics=object(),
            shell_ready=lambda _generation: None,
            readiness_echo=lambda _generation, _challenge: False,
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


def test_locations_list_by_page_and_count_one_at_a_time(tmp_path: Path) -> None:
    ledger, history = _databases(tmp_path)
    ids = [_location(ledger, f"Folder {index}") for index in range(33)]
    photos = _location(ledger, "Photos", None, present=3, acknowledged=2)
    with NamiSyncService(ledger, history) as service:
        dispatcher = _dispatcher(TaskRegistry(service))
        first = _call(dispatcher, "list_locations", {"after": None})
        assert (first["state"], first["reason"]) == ("listed", None)
        assert [row["location_id"] for row in first["page"]["locations"]] == [str(i) for i in ids[:32]]
        assert first["page"]["next_after"] == str(ids[31])
        second = _call(dispatcher, "list_locations", {"after": first["page"]["next_after"]})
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
        assert _on(dispatcher, "read_location_counts", photos) == {
            "state": "counted", "reason": None, "counts": {
                "rows": 5, "verified": 0, "unverified": 5, "modified": 0, "mismatched": 0,
                "missing": 0, "acknowledged": 2, "mappings": 0,
            },
        }
        # An id the ledger does not hold is gone, never another place.
        for command, field in (
            ("read_location_counts", "counts"), ("review_purge", "review"), ("review_forget", "review"),
        ):
            assert _on(dispatcher, command, 9_999) == {"state": "gone", "reason": None, field: None}


def test_purge_and_forget_commit_only_what_was_reviewed(tmp_path: Path) -> None:
    ledger, history = _databases(tmp_path)
    photos = _location(ledger, "Photos", present=3, acknowledged=2)
    music = _location(ledger, "Music", present=1, acknowledged=1)
    with NamiSyncService(ledger, history) as service:
        dispatcher = _dispatcher(TaskRegistry(service))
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
        dispatcher = _dispatcher(TaskRegistry(service))
        tokens = {kind: _on(dispatcher, f"review_{kind}", photos)["review"]["token"]
                  for kind in ("purge", "forget")}
    replace_ledger_instance(ledger)  # a restore: the same rows and ids, another ledger
    before = _rows(ledger)
    with NamiSyncService(ledger, history) as service:
        dispatcher = _dispatcher(TaskRegistry(service))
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
        dispatcher = _dispatcher(TaskRegistry(service))
        shell = service.create_task_shell("c" * 32, lambda _task_id: None)
        started = service.start_task_setup_plan(
            shell.task_id, LocationCandidate.literal(str(source)), LocationCandidate.literal(str(target)),
            service.read_setup_options(), command_id="d" * 32,
            signature=("start-plan", shell.task_id), delivery_factory=lambda _task: (lambda _u: None),
        )
        assert service.wait(started.start.session_id).state == "completed"
        [row] = _call(dispatcher, "list_locations", {"after": None})["page"]["locations"]
        location = int(row["location_id"])
        for kind in ("purge", "forget"):
            token = _on(dispatcher, f"review_{kind}", location)["review"]["token"]
            assert _on(dispatcher, f"commit_{kind}", location, token=token) == {
                "state": "refused", "refusal": "tasks", "task_ids": [shell.task_id],
                "other_tasks": 0, "result": None,
            }


def test_leftovers_list_beside_running_work_and_never_under_maintenance(tmp_path: Path) -> None:
    ledger, history = _databases(tmp_path)
    (tmp_path / f"ledger.db.migration-{HEX}.tmp").write_bytes(b"xx")
    (tmp_path / "history.db.backup-v8-20261125T010203456789Z").write_bytes(b"xxx")
    (tmp_path / "history.db.backup-20261125T010203456789Z").write_bytes(b"x")  # not on the page yet
    empty = {"temporary_count": 0, "temporaries": [], "update_backup_count": 0, "update_backups": []}
    found = {"databases": [
        {**empty, "role": "ledger", "state": "listed", "folder": str(tmp_path), "temporary_count": 1,
         "temporaries": [{"name": f"ledger.db.migration-{HEX}.tmp", "kind": "migration", "size": 2}]},
        {**empty, "role": "history", "state": "listed", "folder": str(tmp_path), "update_backup_count": 1,
         "update_backups": [{"name": "history.db.backup-v8-20261125T010203456789Z", "version": 8,
                             "at": "2026-11-25T01:02:03.456789+00:00", "size": 3}]},
    ]}
    with NamiSyncService(ledger, history) as service:
        dispatcher = _dispatcher(TaskRegistry(service))
        # Both databases open, and another session's shared claim held.
        assert _call(dispatcher, "list_locations", {"after": None})["state"] == "listed"
        with acquire_database_claim(ledger, exclusive=False):
            assert _call(dispatcher, "list_database_leftovers", {}) == found
        # Whoever holds the exclusive claim may be writing a temporary now.
        with acquire_database_claim(ledger, exclusive=True):
            listed = _call(dispatcher, "list_database_leftovers", {})["databases"]
        assert listed == [
            {**empty, "role": "ledger", "state": "maintenance-active", "folder": str(tmp_path)},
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
        dispatcher = _dispatcher(TaskRegistry(service))
        monkeypatch.setattr(maintenance.os, "scandir", denied)
        listed = _call(dispatcher, "list_database_leftovers", {})["databases"]
        monkeypatch.undo()
    assert [(entry["role"], entry["state"]) for entry in listed] == [
        ("ledger", "unavailable"), ("history", "listed")]


class _Registry:
    """Records calls; answers what each test gives it."""

    def __init__(self, answer: object = None) -> None:
        self.calls: list[tuple[object, ...]] = []
        self.answer = answer

    def __getattr__(self, name: str):
        def call(*args, **kwargs):
            self.calls.append((name, *args, *kwargs.values()))
            if isinstance(self.answer, BaseException):
                raise self.answer
            return self.answer

        return call


READS = (
    ("list_locations", {"after": None}, "page"),
    ("read_location_counts", {"location_id": "1"}, "counts"),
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
        purged = PurgeResultView(1, "E:\\Photos", 7, 3, history, None, None, remedy)
        forgotten = ForgetResultView(1, "E:\\Photos", 7, 1, 0, 3, 2, history, None, None, remedy)
        for command, result in (("commit_purge", purged), ("commit_forget", forgotten)):
            assert _call(_dispatcher(_Registry(result)), command, {"location_id": "1", "token": TOKEN})[
                "result"] == {"rows": 7, "history": history, "history_direction": direction}


BAD_IDS = (None, 1, True, "", "0", "01", "-1", "+1", " 1", "1\n", "1.0", "１", "1" * 20, str(MAX_SAFE_INTEGER + 1),
           "E:\\Photos", ["1"])
BAD_TOKENS = (None, 1, "", "a" * 31, "a" * 33, "A" * 32, "g" * 32, "a" * 32 + "\n")


@pytest.mark.parametrize(("command", "payload"), [
    ("list_locations", {}),
    ("list_locations", {"after": None, "limit": 5}),
    *(("list_locations", {"after": value}) for value in BAD_IDS if value is not None),
    *((command, payload) for command in ("read_location_counts", "review_purge", "review_forget")
      for payload in ({}, {"location_id": "1", "token": TOKEN}, *({"location_id": value} for value in BAD_IDS))),
    *((command, payload) for command in ("commit_purge", "commit_forget")
      for payload in ({}, {"location_id": "1"}, {"token": TOKEN},
                      {"location_id": "1", "token": TOKEN, "confirmed": True},
                      *({"location_id": value, "token": TOKEN} for value in BAD_IDS),
                      *({"location_id": "1", "token": value} for value in BAD_TOKENS))),
    ("list_database_leftovers", {"folder": "C:\\"}),
    ("list_database_leftovers", []),
])
def test_data_payloads_are_bounded_before_any_call(command: str, payload: object) -> None:
    registry = _Registry()
    with pytest.raises(CommandPayloadError):
        _dispatcher(registry)._commands[command].invoke(payload, context=OPEN)
    assert _call(_dispatcher(registry), command, payload) == {"error": "invalid_payload"}
    assert registry.calls == []


def test_the_largest_replies_fit_the_response_wall() -> None:
    path = "\\".join(["\u4e00" * 254] * 129)[:32_767].rstrip("\\")
    name = "\u4e00" * 255
    location = LedgerLocationView(MAX_SAFE_INTEGER, VolumeId("\u4e00" * 260, "NTFS"), "\u4e00" * 260, path, None,
                                  None, NOW, NOW)
    files = DatabaseLeftovers(
        "ledger",
        tuple(DatabaseTemporary(Path(name), "migration", MAX_SAFE_INTEGER) for _ in range(5_000)),
        tuple(MigrationBackup(Path(name), "ledger", 99, NOW, MAX_SAFE_INTEGER) for _ in range(5_000)),
    )
    for command, payload, value in (
        ("list_locations", {"after": None}, LedgerLocationPageView((location,) * 256, 256)),
        ("review_purge", {"location_id": "1"}, PurgeReviewView(
            1, location.volume_id, path, None, path, 1, 1, 1, "\u4e00" * 1024, TOKEN, "\u4e00" * 1024)),
        ("list_database_leftovers", {}, tuple(
            DatabaseLeftoverListing(role, Path(path), "listed", files) for role in ("ledger", "history"))),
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
                        database["update_backup_count"], len(database["update_backups"])) == (
                    5_000, 256, 5_000, 256)


def test_a_running_commit_delays_no_other_command() -> None:
    """pywebview gives each js_api call its own thread, so a commit of several
    seconds is safe only if nothing in the bridge serializes commands."""

    started, finish, answered = Event(), Event(), []

    class Registry:
        def commit_forget(self, _location, _token):
            started.set()
            assert finish.wait(WAIT_SECONDS)
            return ForgetResultView(1, "E:\\Photos", 7, 0, 0, 0, 0, "recorded", None, None, None)

        def list_history_page(self, *_args, **_kwargs):
            return HistoryRunPageView((), None)

        def read_location_counts(self, _location):
            return None

    dispatcher = _dispatcher(Registry())
    commit = Thread(target=lambda: answered.append(
        _on(dispatcher, "commit_forget", 1, token=TOKEN)))
    commit.start()
    try:
        assert started.wait(WAIT_SECONDS)
        assert _call(dispatcher, "list_history_runs",
                     {"activity_kind": None, "since": None, "until": None, "after": None})["state"] == "listed"
        assert _on(dispatcher, "read_location_counts", 2)["state"] == "gone"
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
        dispatcher = _dispatcher(TaskRegistry(service))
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
    with NamiSyncService(ledger, history) as service:
        dispatcher = _dispatcher(TaskRegistry(service))
        replies = {
            "list": _call(dispatcher, "list_locations", {"after": None}),
            "last": _call(dispatcher, "list_locations", {"after": "32"}),
            "counts": _on(dispatcher, "read_location_counts", photos),
            "gone": _on(dispatcher, "read_location_counts", 9_999),
            "purge": _on(dispatcher, "review_purge", photos),
            "forget": _on(dispatcher, "review_forget", photos),
            "files": _call(dispatcher, "list_database_leftovers", {}),
            "refused": _on(dispatcher, "commit_purge", photos, token=TOKEN),
        }
        replies["purged"] = _on(dispatcher, "commit_purge", photos, token=replies["purge"]["review"]["token"])
    assert replies["purged"]["state"] == "done"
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
    assert re.findall(r"const LOCATION_PAGE_SIZE = (\d+);", source) == [str(commands._LOCATION_PAGE_SIZE)]
    assert re.findall(r"const LEFTOVER_LIMIT = (\d+);", source) == [str(commands._LEFTOVER_LIMIT)]
    refusals = re.search(r"const LOCATION_REFUSALS = Object\.freeze\((\[[^\]]*\])\);", source)
    assert json.loads(refusals.group(1)) == [refusal.value for refusal in ForgetRefusal]
