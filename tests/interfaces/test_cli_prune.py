"""Reviewed pruning through real History, claims, child processes and the CLI."""

import io
import json
from contextlib import closing
from datetime import datetime, timedelta, timezone
import sqlite3
import subprocess
import sys

import pytest

from namisync.core.events import CORE_EVENT_SCHEMA_VERSION, Envelope, ItemOutcome
from namisync.core.evidence import Outcome
from namisync.core.session import OperationResult, SessionId, SessionRecord, SessionState
from namisync.db import prune
from namisync.db.claims import acquire_database_claim
from namisync.db.history import HistoryContext, HistoryStore
from namisync.db.schema import initialize_history

from _child_process import Child
from _db_fixtures import FakeClock, snapshot_query
from _released_fixture import copy_released_pair
from tests.interfaces._location_cli import (
    _cli, _databases, _environment, _json, _real, _texts, run_printed_command,
)


def _seed(folder, number=1, *, days=60, count=1, copy=False):
    end = datetime.now(timezone.utc) - timedelta(days=days)
    record = SessionRecord(
        SessionId(f"{number:032x}"), "sync", SessionState.PENDING, (), b"payload", True, 1, end,
    )
    with HistoryStore(folder / "history.db", clock=FakeClock(end)) as store:
        with closing(store.observer(record, HistoryContext(str(number), "host"))) as observer:
            for seq in range(1, count + 1):
                kind = "copy" if copy and seq == 1 else "noop"
                item = ItemOutcome(f"{seq:032x}", kind, str(seq), Outcome.SUCCEEDED)
                observer.on_event(Envelope(record.session_id, seq, end, CORE_EVENT_SCHEMA_VERSION, item))
            observer.finalize(OperationResult(SessionState.COMPLETED))


def test_review_and_pasted_commit_on_history_alone(tmp_path):
    folder = tmp_path / "Jane's files [1]"
    folder.mkdir()
    _seed(folder, count=2, copy=True)
    _seed(folder, 2, days=400, copy=True)
    options = _databases(folder)
    for key, value in (("changes-days", "500"), ("all-details-days", "100")):
        assert _real(tmp_path, "settings", "set", key, value, *options)[0] == 0
    settings = folder / "settings.json"
    saved = settings.read_bytes()
    assert _json("prune-history", "--review-only", *options)[1]["reason"] == "nothing-to-do"
    code, refused = _json("settings", "set", "changes_days", "99", *options)
    assert code == 2 and "lower all_details_days" in _texts(refused)
    overrides = ("--all-details-days", "10", "--changes-days", "300")
    code, review = _real(tmp_path, "prune-history", "--review-only", *overrides, *options)
    assert code == 0, review
    assert review["review"]["stage_one"]["items"] == review["review"]["stage_two"]["items"] == 1
    assert "headline and counts" in _texts(review) and "except from a backup" in _texts(review)
    code, human, _ = _cli("prune-history", "--review-only", *overrides, *options)
    command = human.split("To commit this review, run ")[1].strip()
    assert code == 0 and command == _texts(review).split("To commit this review, run ")[1]
    assert not (folder / "ledger.db").exists()
    (folder / "ledger.db").write_bytes(b"broken")
    with acquire_database_claim(folder / "ledger.db", exclusive=True):
        output = run_printed_command(tmp_path, command)
        sentence = "Removed 1 detail without a change from 1 run and all 1 remaining detail from 1 run."
        assert sentence in output and "History run:" in output
    assert settings.read_bytes() == saved
    assert (folder / "ledger.db").read_bytes() == b"broken"
    assert _json("prune-history", "--commit", review["review"]["token"], *overrides, *options)[0] == 3
    assert _json("prune-history", "--review-only", *overrides, *options)[1]["reason"] == "nothing-to-do"
    for run, stage, held in (("1", 1, 1), ("2", 2, 0)):
        code, detail = _real(tmp_path, "history", run, *options)
        summary = detail["run"]
        assert code == 0 and summary["prune_stage"] == stage and summary["pruned_at"]
        assert summary["held_item_count"] == len(detail["items"]) == held
        assert summary["removed_item_count"] == 1
        assert "Pruned" in _texts(detail)
    assert _cli("history", *options)[1].count("Pruned") == 2
    listing = _cli("history", "--kind", "prune", *options)[1]
    assert sentence in listing and "ledger" not in listing.lower()


@pytest.mark.parametrize(("state", "direction"), [
    ("missing", "create a new one"), ("older", "update it"),
    ("newer", "namisync check"), ("damaged", "namisync check"),
])
def test_history_refusals_use_recorders_directions(tmp_path, state, direction):
    path = tmp_path / "history.db"
    if state == "older":
        copy_released_pair(tmp_path)
    elif state == "newer":
        initialize_history(path)
        with closing(sqlite3.connect(path)) as connection, connection:
            connection.execute(
                "UPDATE schema_metadata SET value = CAST(value + 1 AS TEXT) WHERE key = 'schema_version'"
            )
    elif state == "damaged":
        path.write_bytes(b"damaged")
    before = path.read_bytes() if path.exists() else None
    code, result = _json("prune-history", "--review-only", *_databases(tmp_path))
    assert code == 3 and direction in _texts(result) and "Nothing was changed" in _texts(result)
    assert (path.read_bytes() if path.exists() else None) == before


@pytest.mark.parametrize(
    "obstacle", ["claim-folder", "claim-junction", "parent", "parent-extended", "held"],
)
def test_prune_review_names_the_actual_access_problem(tmp_path, monkeypatch, request, obstacle):
    from contextlib import nullcontext
    from namisync.db import claims

    _seed(tmp_path)
    history = tmp_path / "history.db"
    claim = tmp_path / "history.db.claim"
    options = _databases(tmp_path)
    if obstacle == "parent-extended":
        options = (*options[:-1], "\\\\?\\" + str(history))
    before = history.read_bytes()
    if obstacle.startswith("claim-"):
        claim.unlink(missing_ok=True)
        if obstacle == "claim-junction":
            import _winapi

            _winapi.CreateJunction(str(tmp_path), str(claim))
            request.addfinalizer(claim.rmdir)
        else:
            claim.mkdir()
    elif obstacle.startswith("parent"):
        access = claims._require_access

        def deny_parent(path, *args):
            if path == history.parent:
                raise PermissionError(13, "denied", str(path))
            return access(path, *args)

        monkeypatch.setattr(claims, "_require_access", deny_parent)
    with acquire_database_claim(history, exclusive=True) if obstacle == "held" else nullcontext():
        args = ("prune-history", "--review-only", *options)
        code, _, text = _cli(*args)
        machine_code, result = _json(*args)
    assert code == machine_code == 3
    assert (result["reason"], result["reason_detail"]) == ("prune-refused", "history-unavailable")
    assert not result.get("review")
    for message in (text, _texts(result)):
        assert "Nothing was changed." in message
        assert ("database maintenance holds History" in message) == (obstacle == "held")
        assert ("cannot create files in History's folder" in message) == obstacle.startswith("parent")
        if obstacle.startswith("claim-"):
            assert "history.db.claim" in message and "writable file" in message
    assert history.read_bytes() == before


@pytest.mark.parametrize("closed", [False, True])
def test_unreadable_confirmation_preserves_history(tmp_path, closed):
    _seed(tmp_path)
    with io.TextIOWrapper(io.BytesIO(b"prune\xff\n"), encoding="utf-8") as stream:
        if closed:
            stream.close()
        code, output, errors = _cli("prune-history", *_databases(tmp_path), stdin=stream)
    assert "Type 'prune'" in output
    assert code == 2 and "could not read confirmation" in errors
    assert _json("history", "1", *_databases(tmp_path))[1]["run"]["held_item_count"] == 1


@pytest.mark.parametrize("answer, expected", [(b"prune\xff\n", 2), ("保留\n".encode(), 0), (b"", 0)])
def test_piped_confirmation_distinguishes_invalid_bytes_from_decline(tmp_path, answer, expected):
    _seed(tmp_path)
    child = subprocess.run(
        [sys.executable, "-m", "namisync", "prune-history", *_databases(tmp_path)],
        cwd=tmp_path, env={**_environment(tmp_path), "PYTHONIOENCODING": "utf-8:surrogateescape"},
        input=answer, capture_output=True, timeout=30,
    )
    assert b"Type 'prune'" in child.stdout
    assert child.returncode == expected, child.stderr
    assert (b"could not read confirmation" in child.stderr) == (expected == 2)
    assert _json("history", "1", *_databases(tmp_path))[1]["run"]["held_item_count"] == 1


def test_no_consent_or_history_in_use_leaves_everything_held(tmp_path):
    _seed(tmp_path)
    args = ("prune-history", *_databases(tmp_path))

    class Interrupt:
        def readline(self):
            raise KeyboardInterrupt

    assert "Nothing was changed" in _cli(*args, stdin=Interrupt())[2]
    assert "Type 'prune'" in _cli(*args, stdin=io.StringIO("purge\n"))[1]
    assert _json(*args)[0] == _json(*args, "--commit", "bad")[0] == 2
    assert _json(*args, "--review-only", "--changes-days", "1")[0] == 2
    with acquire_database_claim(tmp_path / "history.db", exclusive=False):
        code, _, result = _cli(*args, stdin=io.StringIO("prune\n"))
        assert code == 3 and "using History" in result
    assert _json("history", "1", *_databases(tmp_path))[1]["run"]["held_item_count"] == 1
    assert not (tmp_path / "ledger.db").exists()


@pytest.mark.parametrize("damaged", [False, True])
def test_settings_changed_at_confirmation_never_suggest_a_partial_prune(tmp_path, damaged):
    _seed(tmp_path)
    options = _databases(tmp_path)

    class Confirm:
        def readline(self):
            if damaged:
                (tmp_path / "settings.json").write_text("{")
            else:
                assert _cli("settings", "set", "all-details-days", "50", *options)[0] == 0
            return "prune\n"

    code, _, errors = _cli("prune-history", "--changes-days", "40", *options, stdin=Confirm())
    assert "Nothing was changed" in errors and "may have been removed" not in errors
    assert code == 2 and "--review-only" not in errors
    if not damaged:
        assert "--all-details-days" in errors and "--changes-days" in errors
    assert _json("history", "1", *options)[1]["run"]["held_item_count"] == 1


@pytest.mark.parametrize("failure", [MemoryError(), sqlite3.OperationalError("disk full")])
def test_first_batch_failure_does_not_suggest_removals(tmp_path, monkeypatch, failure):
    _seed(tmp_path)

    def fail(connection, run):
        raise failure

    monkeypatch.setattr(prune, "_remove_run", fail)
    options = _databases(tmp_path)
    code, _, errors = _cli("prune-history", *options, stdin=io.StringIO("prune\n"))
    assert code == 4 and "Nothing was changed" in errors and "--review-only" not in errors
    assert not _json("history", "--kind", "prune", *options)[1]["runs"]
    assert _json("history", "1", *options)[1]["run"]["held_item_count"] == 1


def test_partial_prune_records_only_whole_committed_batches(tmp_path, monkeypatch):
    _seed(tmp_path)
    _seed(tmp_path, 2)
    remove = prune._remove_run

    def fail_second(connection, run):
        if run["id"] == 2:
            raise sqlite3.OperationalError("disk full")
        return remove(connection, run)

    monkeypatch.setattr(prune, "_BATCH_RUNS", 1)
    monkeypatch.setattr(prune, "_remove_run", fail_second)
    options = _databases(tmp_path)
    code, out, err = _cli("prune-history", *options, stdin=io.StringIO("prune\n"))
    assert code == 4 and "stopped before" in err and "History run:" in out, (out, err)
    token = out.split("History run: ")[1].split()[0]
    run = _json("history", token, *options)[1]["run"]
    assert run["filesystem_status"] == "failed"
    assert (run["phases"][0]["items_done"], run["phases"][0]["items_total"]) == (1, 2)
    assert "stopped before" in run["source_context"]


def test_compaction_only_after_failure_records_no_extra_run(tmp_path, monkeypatch):
    _seed(tmp_path, count=100)
    options = _databases(tmp_path)

    def full(connection):
        raise sqlite3.OperationalError("disk full")

    with monkeypatch.context() as change:
        change.setattr(prune, "_compact", full)
        code, out, err = _cli("prune-history", *options, stdin=io.StringIO("prune\n"))
        assert code == 4 and "compaction failed" in err and "Removed 100" in out
    run, = _json("history", "--kind", "prune", *options)[1]["runs"]
    assert run["filesystem_status"] == "completed" and "Compaction failed" in run["source_context"]
    code, review = _real(tmp_path, "prune-history", "--review-only", *options)
    assert code == 0 and "Nothing to prune" in _texts(review) and "reclaim" in _texts(review)
    code, result = _real(tmp_path, "prune-history", "--commit", review["review"]["token"], *options)
    assert code == 0 and result["prune"]["compacted"] and result["prune"]["history"] is None
    assert len(snapshot_query(tmp_path / "history.db", "SELECT id FROM history_runs")) == 2


def test_recording_failure_does_not_undo_removed_details(tmp_path, monkeypatch):
    _seed(tmp_path)

    def unavailable(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(HistoryStore, "observer", unavailable)
    options = _databases(tmp_path)
    token = _json("prune-history", "--review-only", *options)[1]["review"]["token"]
    code, report = _json("prune-history", "--commit", token, *options)
    assert code == 7 and "could not record" in _texts(report) and "Removed 1" in _texts(report)
    recording = report["prune"]["history"]
    assert set(recording) == {"state", "run", "problem", "direction"}
    assert recording["state"] == "not-recorded" and recording["direction"] in _texts(report)
    assert _json("history", "1", *options)[1]["run"]["held_item_count"] == 0


_INTERRUPT = """
import ctypes, sys, time
from namisync.db import prune
from namisync.interfaces.cli import main

kernel = ctypes.WinDLL("kernel32")
assert kernel.SetConsoleCtrlHandler(None, False)
def interrupt(connection):
    # This child has its own console. Deliver a real Ctrl+C only there.
    assert kernel.GenerateConsoleCtrlEvent(0, 0)
    time.sleep(5)
    raise AssertionError("Ctrl+C was not delivered")

prune._BATCH_RUNS = 1
remove = prune._remove_run
def second(connection, run):
    removed = remove(connection, run)
    if run["id"] == 2:
        interrupt(connection)
    return removed

where = sys.argv.pop(1)
if where == "record":
    from namisync.workflows.runtime import _MaintenanceRecording
    _MaintenanceRecording.end = lambda self, result: interrupt(None)
elif where == "compact":
    prune._compact = interrupt
else:
    prune._remove_run = second
sys.exit(main())
"""


@pytest.mark.parametrize(("where", "done"), [("batch", 1), ("compact", 2), ("record", 2)])
def test_console_interrupt_records_committed_details_only(tmp_path, where, done):
    _seed(tmp_path)
    _seed(tmp_path, 2)
    options = _databases(tmp_path)
    token = _json("prune-history", "--review-only", *options)[1]["review"]["token"]
    startup = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW)
    child = subprocess.run(
        [sys.executable, "-c", _INTERRUPT, where, "prune-history", "--commit", token, *options, "--json"],
        creationflags=subprocess.CREATE_NEW_CONSOLE, startupinfo=startup,
        cwd=tmp_path, env=_environment(tmp_path), capture_output=True, timeout=30,
    )
    assert child.returncode == 4, child.stderr
    report = json.loads(child.stdout)
    assert report["reason"] == "interrupted"
    assert f"Removed {done} detail" in _texts(report)
    assert len(snapshot_query(tmp_path / "history.db", "SELECT * FROM history_prune_marks")) == done
    run, = _json("history", "--kind", "prune", *options)[1]["runs"]
    assert f"Removed {done} detail" in run["source_context"]
    if where == "record":
        assert run["completion_status"] == "incomplete" and not run["phases"]
        assert "recording was interrupted" in _texts(report)
    else:
        assert run["filesystem_status"] == "failed" and "interrupt" in run["source_context"].lower()
        assert run["phases"][0]["items_done"] == done


_PAUSE = """
import sys, time
from namisync.db import prune
from namisync.interfaces.cli import main
prune._BATCH_RUNS = 1
remove = prune._remove_run
def pause(connection, run):
    result = remove(connection, run)
    if run["id"] == 2:
        print("inside", flush=True)
        time.sleep(60)
    return result
prune._remove_run = pause
sys.exit(main())
"""


def test_killed_command_leaves_a_reviewable_remainder(tmp_path):
    _seed(tmp_path)
    _seed(tmp_path, 2)
    options = _databases(tmp_path)
    code, review = _real(tmp_path, "prune-history", "--review-only", *options)
    token = review["review"]["token"]
    child = Child(_PAUSE, "prune-history", "--commit", token, *options, "--json")
    try:
        assert child.read() == "inside"
    finally:
        child.kill()
    code, stale = _real(tmp_path, "prune-history", "--commit", token, *options)
    assert code == 3 and stale["reason_detail"] == "changed", stale
    assert stale["review"]["stage_one"]["items"] == 1
    assert not _json("history", "--kind", "prune", *options)[1]["runs"]
    assert _real(tmp_path, "prune-history", "--commit", stale["review"]["token"], *options)[0] == 0
    assert _json("history", "2", *options)[1]["run"]["held_item_count"] == 0
