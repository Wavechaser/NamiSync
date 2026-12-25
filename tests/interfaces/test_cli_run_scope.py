from __future__ import annotations

import io
import json
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from tests.interfaces._cli_output import diagnostics

from namisync.core.events import CORE_EVENT_SCHEMA_VERSION, Envelope, ItemOutcome
from namisync.core.evidence import Outcome, RecordingStatus
from namisync.core.session import OperationResult, SessionId, SessionRecord, SessionState
from namisync.db.history import HistoryContext, HistoryStore
from namisync.db.schema import initialize_history, initialize_ledger
from namisync.interfaces.cli import (
    EXIT_FAILED,
    EXIT_MISMATCH,
    EXIT_REFUSED,
    EXIT_SUCCESS,
    EXIT_USAGE,
    main,
)
from namisync.interfaces.service import NamiSyncService
from namisync.workflows import execution_review
from namisync.workflows import runtime as runtime_module
from namisync.workflows.database_maintenance import (
    backup_database_pair,
    restore_database_from_backup,
)

from _db_fixtures import NOW, FakeClock, stored_ledger_instance
from tests.interfaces._location_cli import run_printed_command


def _cli(*arguments: str, stdin: str = "") -> tuple[int, str, str]:
    stdout = io.StringIO()
    stderr = io.StringIO()
    code = main(
        list(arguments), stdin=io.StringIO(stdin), stdout=stdout, stderr=stderr
    )
    return code, stdout.getvalue(), diagnostics(stderr.getvalue())


def _databases(tmp_path: Path) -> tuple[str, ...]:
    return (
        "--database", str(tmp_path / "ledger.db"),
        "--history-database", str(tmp_path / "history.db"),
    )


def _roots(tmp_path: Path, *names: str) -> tuple[Path, Path]:
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    target.mkdir()
    for name in names:
        (source / name).write_text(f"{name} content", encoding="utf-8")
    return source, target


def _sync(source: Path, target: Path, databases: tuple[str, ...]) -> str:
    """Execute one reviewed sync that keeps target-only files; return its run."""

    before = _runs(Path(databases[3]))
    code, output, errors = _cli(
        "sync", str(source), str(target), "--deletion-policy", "additive",
        *databases, stdin="execute\n",
    )
    assert code == EXIT_SUCCESS, (output, errors)
    (run,) = [token for token, kind in _runs(Path(databases[3]))[len(before):] if kind == "sync"]
    return run


def _runs(history: Path) -> list[tuple[str, str]]:
    if not history.exists():
        return []
    with closing(sqlite3.connect(history.as_uri() + "?mode=ro", uri=True)) as connection:
        return [
            (str(token), str(kind))
            for token, kind in connection.execute(
                "SELECT run_token, activity_kind FROM history_runs ORDER BY id"
            )
        ]


def _target_location(ledger: Path, run: str) -> int:
    with closing(sqlite3.connect(ledger.as_uri() + "?mode=ro", uri=True)) as connection:
        (location_id,) = connection.execute(
            "SELECT target_location_id FROM runs WHERE run_token = ?", (run,)
        ).fetchone()
    return int(location_id)


def _inventory_rows(ledger: Path) -> list[tuple]:
    with closing(sqlite3.connect(ledger.as_uri() + "?mode=ro", uri=True)) as connection:
        return connection.execute("SELECT * FROM inventory ORDER BY id").fetchall()


def _ledger_runs(ledger: Path) -> int:
    with closing(sqlite3.connect(ledger.as_uri() + "?mode=ro", uri=True)) as connection:
        return connection.execute("SELECT count(*) FROM runs").fetchone()[0]


def _touch(path: Path, text: str) -> None:
    # A different size, so verify sees a modified file whatever the clock does.
    path.write_text(text, encoding="utf-8")
    later = path.stat().st_mtime_ns + 5_000_000_000
    os.utime(path, ns=(later, later))


@pytest.fixture
def no_session(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_args, **_kwargs):
        raise AssertionError("a refused run scope started a verify session")

    monkeypatch.setattr(NamiSyncService, "start_verify", refuse)


def _craft_history(
    history: Path,
    run_token: str,
    *,
    target: Path,
    ledger_instance_id: str,
    copied: tuple[str, ...],
    finalize: bool,
    audit: RecordingStatus = RecordingStatus.DEGRADED,
) -> None:
    """Record one sync run's History directly: its copies, finalized or not."""

    record = SessionRecord(
        SessionId("c" * 32), "sync-execution", SessionState.PENDING, (),
        b"payload", True, 1, NOW,
    )
    items = tuple(
        ItemOutcome(f"{index:032x}", "copy", path, Outcome.SUCCEEDED)
        for index, path in enumerate(copied, start=1)
    )
    with HistoryStore(history, clock=FakeClock()) as store:
        observer = store.observer(
            record,
            HistoryContext(
                run_token,
                "host",
                activity_kind="sync",
                source_context=str(target.with_name("source")),
                target_context=str(target),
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


def _corrupt(path: Path) -> None:
    """Change one byte and keep the size and times, so only a hash can tell."""

    before = path.stat()
    data = bytearray(path.read_bytes())
    data[0] ^= 0x01
    path.write_bytes(bytes(data))
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))


def test_pruned_run_keeps_exact_copy_scope_until_last_details_go(tmp_path):
    folder = tmp_path / "Jane's [1]"
    folder.mkdir()
    source, target = _roots(folder, "unchanged")
    databases = _databases(folder)
    _sync(source, target, databases)
    (source / "new").write_text("added")
    run = _sync(source, target, databases)
    clock = FakeClock(datetime.now(timezone.utc) + timedelta(days=60))
    with closing(runtime_module.LocalWorkflowRuntime(databases[1], databases[3], clock=clock)) as runtime:
        scope = runtime.resolve_run_scope(run)
        assert scope.copied_paths == ("new",)
        runtime.commit_prune(runtime.review_prune().token)
        assert runtime.resolve_run_scope(run) == scope
        code, out, err = _cli("history", run, *databases, "--json")
        assert code == 0, (out, err)
        assert len(json.loads(out)["items"]) == 1
        assert _cli("verify", "--run", run, *databases)[0] == 0
        clock.value += timedelta(days=365)
        runtime.commit_prune(runtime.review_prune().token)
        removed = runtime.get_history_summary(run).pruned_at
        code, out, err = _cli("verify", "--run", run, *databases)
        assert code == EXIT_REFUSED and f"pruned on {removed.astimezone().date()}" in err
        command = err.split("`")[1]
        assert command == f"namisync verify --location-id {scope.location_id}"
        options = err.split("These databases were selected with ")[1].split(". Add the same")[0]
        assert "verified=2" in run_printed_command(tmp_path, f"{command} {options}")


def test_verify_run_hashes_only_the_files_that_run_copied(tmp_path: Path) -> None:
    source, target = _roots(tmp_path, "a.txt", "b.txt", "c.txt")
    (target / "other.txt").write_text("unrelated", encoding="utf-8")
    databases = _databases(tmp_path)
    code, output, errors = _cli("baseline", str(target), *databases)
    assert code == EXIT_SUCCESS, (output, errors)
    run = _sync(source, target, databases)
    _touch(target / "a.txt", "changed after the run")
    _corrupt(target / "b.txt")
    _corrupt(target / "other.txt")

    code, output, errors = _cli("verify", "--run", run, *databases)

    assert code == EXIT_MISMATCH, (output, errors)
    location_id = _target_location(tmp_path / "ledger.db", run)
    assert (
        f"Verifying the 3 file(s) run {run} copied into location {location_id} "
        f"(its target was {target} when it ran).\n"
    ) in output
    assert "Inventory refresh: scope=selected=a.txt,b.txt,c.txt;" in output
    assert "Integrity results: mismatched=1, modified=1, verified=1\n" in output
    assert "  verify/integrity a.txt: modified (stat-changed);" in output
    assert "  verify/integrity b.txt: mismatched" in output
    assert "  verify/integrity c.txt: verified;" in output
    assert "other.txt" not in output + errors
    # The wider command hashes the unrelated file and finds it changed.
    code, whole, _errors = _cli("verify", str(target), *databases)
    assert code == EXIT_MISMATCH
    assert "  verify/integrity other.txt: mismatched" in whole


def test_verify_run_binds_the_ledgers_location_not_historys_target_text(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path, "a.txt")
    other = tmp_path / "other"
    other.mkdir()
    (other / "a.txt").write_text("a different folder", encoding="utf-8")
    databases = _databases(tmp_path)
    code, output, errors = _cli("baseline", str(other), *databases)
    assert code == EXIT_SUCCESS, (output, errors)
    run = _sync(source, target, databases)
    ledger = tmp_path / "ledger.db"
    # History names a path that now holds another baselined folder, as a
    # re-lettered or replaced volume would; the ledger recorded the run's.
    moved = tmp_path / "moved-history.db"
    _craft_history(
        moved, run, target=other,
        ledger_instance_id=stored_ledger_instance(ledger),
        copied=("a.txt",), finalize=True, audit=RecordingStatus.OK,
    )
    _corrupt(other / "a.txt")

    code, output, errors = _cli(
        "verify", "--run", run,
        "--database", str(ledger), "--history-database", str(moved),
    )

    assert code == EXIT_SUCCESS, (output, errors)
    assert (
        f"copied into location {_target_location(ledger, run)} "
        f"(its target was {other} when it ran).\n"
    ) in output
    assert "Integrity results: verified=1\n" in output
    assert "mismatched" not in output
    # The other folder was not verified: verify it and it is still a mismatch.
    code, whole, _errors = _cli("verify", str(other), *databases)
    assert code == EXIT_MISMATCH
    assert "  verify/integrity a.txt: mismatched" in whole


def test_verify_run_refuses_a_run_whose_location_the_ledger_never_recorded(
    tmp_path: Path, no_session: None
) -> None:
    other = tmp_path / "other"
    other.mkdir()
    (other / "a.txt").write_text("not this run's", encoding="utf-8")
    databases = _databases(tmp_path)
    code, output, errors = _cli("baseline", str(other), *databases)
    assert code == EXIT_SUCCESS, (output, errors)
    ledger = tmp_path / "ledger.db"
    _craft_history(
        tmp_path / "history.db", "pathless", target=other,
        ledger_instance_id=stored_ledger_instance(ledger),
        copied=("a.txt",), finalize=True, audit=RecordingStatus.OK,
    )
    rows = _inventory_rows(ledger)

    code, output, errors = _cli("verify", "--run", "pathless", *databases)

    assert code == EXIT_REFUSED, (output, errors)
    assert output == ""
    assert errors.startswith(
        "Verify refused: This ledger does not say which location run pathless "
        "wrote, so its copies cannot be found safely. The location may have been "
        "forgotten since.\n"
        "Nothing was verified. To verify a whole location, run `namisync verify "
        "ROOT`.\n"
        f"History recorded this run's target as {other}; check that the path "
        "still names that location before using it.\n"
    )
    assert _inventory_rows(ledger) == rows


def test_a_run_with_more_copies_than_one_verify_selects_is_refused_whole(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source, target = _roots(tmp_path, "a.txt", "b.txt")
    databases = _databases(tmp_path)
    run = _sync(source, target, databases)
    monkeypatch.setattr(execution_review, "INTEGRITY_CANDIDATE_ROW_LIMIT", 1)
    monkeypatch.setattr(runtime_module, "INTEGRITY_CANDIDATE_ROW_LIMIT", 1)

    def refuse(*_args, **_kwargs):
        raise AssertionError("a refused run scope started a verify session")

    monkeypatch.setattr(NamiSyncService, "start_verify", refuse)

    code, output, errors = _cli("verify", "--run", run, *databases)

    assert code == EXIT_REFUSED, (output, errors)
    assert output == ""
    location_id = _target_location(tmp_path / "ledger.db", run)
    assert errors.startswith(
        f"Verify refused: Run {run} copied 2 files, more than the 1 one verify can "
        "check; none were left out to fit.\n"
        "Nothing was verified, and no single verify can check this run. "
        f"`namisync verify --location-id {location_id} --path FILE` checks only "
        "the exact files named, each with its own --path, up to 1 per command.\n"
    )


@pytest.mark.parametrize("finalize", (True, False), ids=("finalized", "prefix-only"))
def test_a_degraded_audit_refuses_and_says_how_much_history_holds(
    tmp_path: Path, no_session: None, finalize: bool
) -> None:
    source, target = _roots(tmp_path, "a.txt", "b.txt", "c.txt")
    databases = _databases(tmp_path)
    run = _sync(source, target, databases)
    ledger = tmp_path / "ledger.db"
    degraded = tmp_path / "degraded-history.db"
    _craft_history(
        degraded, run, target=target,
        ledger_instance_id=stored_ledger_instance(ledger),
        copied=("a.txt", "b.txt"), finalize=finalize,
    )
    ledger_runs = _ledger_runs(ledger)
    paired = ("--database", str(ledger), "--history-database", str(degraded))

    code, output, errors = _cli("verify", "--run", run, *paired)

    assert code == EXIT_REFUSED, (output, errors)
    assert output == ""
    if finalize:
        reason = (
            f"Verify refused: History's record of run {run} is incomplete (its "
            "audit was degraded): History has 2 of this run's 3 copies. Verifying "
            "only those would leave the rest unchecked.\n"
        )
    else:
        # The ledger finished the run but History has not: it may still be.
        reason = (
            f"Verify refused: History has not finished recording run {run}, though "
            "the ledger has: History has 2 of this run's 3 copies so far. If the "
            "run ended moments ago, try again shortly; if this persists, History's "
            "record of it is incomplete.\n"
        )
    assert errors.startswith(
        reason
        + "Nothing was verified. To verify the whole destination, run `namisync "
        f"verify --location-id {_target_location(ledger, run)}`.\n"
    )
    assert "Add the same options to any NamiSync command above." in errors
    assert _runs(degraded) == [(run, "sync")]
    assert _ledger_runs(ledger) == ledger_runs


def test_a_degraded_audit_the_ledger_did_not_record_names_no_total(
    tmp_path: Path, no_session: None
) -> None:
    _source, target = _roots(tmp_path)
    ledger = tmp_path / "ledger.db"
    history = tmp_path / "history.db"
    initialize_ledger(ledger)
    _craft_history(
        history, "unrecorded", target=target,
        ledger_instance_id=stored_ledger_instance(ledger),
        copied=("a.txt",), finalize=True,
    )

    code, output, errors = _cli("verify", "--run", "unrecorded", *_databases(tmp_path))

    assert code == EXIT_REFUSED, (output, errors)
    assert errors.startswith(
        "Verify refused: History's record of run unrecorded is incomplete (its "
        "audit was degraded): History has 1 of this run's copies, and the ledger "
        "did not record how many it made in all. Verifying only those would "
        "leave the rest unchecked.\n"
    )


def test_an_unfinished_run_refuses_and_starts_nothing(
    tmp_path: Path, no_session: None
) -> None:
    _source, target = _roots(tmp_path)
    ledger = tmp_path / "ledger.db"
    history = tmp_path / "history.db"
    initialize_ledger(ledger)
    initialize_history(history)
    _craft_history(
        history, "still-running", target=target,
        ledger_instance_id=stored_ledger_instance(ledger),
        copied=("a.txt",), finalize=False,
    )

    code, output, errors = _cli("verify", "--run", "still-running", *_databases(tmp_path))

    assert code == EXIT_REFUSED, (output, errors)
    assert errors.startswith(
        "Verify refused: Run still-running has not finished, or it stopped before "
        "History or the ledger recorded its end, so History cannot say which "
        "files it copied.\n"
        "Nothing was verified. To verify a whole location, run `namisync verify "
        "ROOT`.\n"
        f"History recorded this run's target as {target}; check that the path "
        "still names that location before using it.\n"
    )
    assert _runs(history) == [("still-running", "sync")]
    assert _ledger_runs(ledger) == 0


def test_a_run_against_an_earlier_ledger_refuses(
    tmp_path: Path, no_session: None
) -> None:
    source, target = _roots(tmp_path, "a.txt")
    ledger = tmp_path / "ledger.db"
    history = tmp_path / "history.db"
    initialize_ledger(ledger)
    initialize_history(history)
    backup = backup_database_pair(ledger, history, clock=FakeClock()).backups[0].path
    databases = _databases(tmp_path)
    run = _sync(source, target, databases)
    restored = restore_database_from_backup(
        ledger, history, "ledger", backup,
        clock=FakeClock(datetime(2026, 1, 2, 3, 4, 6, tzinfo=timezone.utc)),
    )
    assert restored.restore is not None, restored.contract
    runs = _runs(history)

    code, output, errors = _cli("verify", "--run", run, *databases)

    assert code == EXIT_REFUSED, (output, errors)
    assert errors.startswith(
        f"Verify refused: Run {run} was recorded against an earlier ledger (it was "
        "restored or reset, or another database was given), so this ledger holds "
        "no evidence of its copies.\n"
        "Nothing was verified. To verify a whole location, run `namisync verify "
        "ROOT`.\n"
        f"History recorded this run's target as {target}; check that the path "
        "still names that location before using it.\n"
    )
    assert _runs(history) == runs
    assert _ledger_runs(ledger) == 0


def test_an_unknown_run_refuses_and_creates_no_database(
    tmp_path: Path, no_session: None
) -> None:
    code, output, errors = _cli("verify", "--run", "no-such-run", *_databases(tmp_path))

    assert code == EXIT_REFUSED, (output, errors)
    assert errors.startswith(
        "Verify refused: History has no run named no-such-run. Runs are listed by "
        "`namisync history`, with the same database options.\n"
        "Nothing was verified. To verify a whole location, run `namisync verify "
        "ROOT`.\n"
    )
    assert not (tmp_path / "ledger.db").exists()
    assert not (tmp_path / "history.db").exists()


def test_a_run_that_is_not_a_sync_refuses(tmp_path: Path, no_session: None) -> None:
    _source, target = _roots(tmp_path)
    (target / "kept.txt").write_text("kept", encoding="utf-8")
    databases = _databases(tmp_path)
    code, output, errors = _baseline(target, databases)
    assert code == EXIT_SUCCESS, (output, errors)
    ((run, kind),) = _runs(tmp_path / "history.db")
    assert kind == "baseline"

    code, output, errors = _cli("verify", "--run", run, *databases)

    assert code == EXIT_REFUSED, (output, errors)
    assert errors.startswith(
        f"Verify refused: Run {run} is a baseline run, not a sync, so it copied no "
        "files.\n"
    )
    assert len(_runs(tmp_path / "history.db")) == 1


def _baseline(target: Path, databases: tuple[str, ...]) -> tuple[int, str, str]:
    return _cli("baseline", str(target), *databases)


def test_verify_stops_if_pruning_changes_the_run_during_read(tmp_path, monkeypatch, no_session):
    source, target = _roots(tmp_path, "a.txt")
    databases = _databases(tmp_path)
    run = _sync(source, target, databases)
    original = runtime_module.HistoryRepository.get_item_page

    def prune_first(reader, *args, **kwargs):
        clock = FakeClock(datetime.now(timezone.utc) + timedelta(days=400))
        with closing(runtime_module.LocalWorkflowRuntime(databases[1], databases[3], clock=clock)) as runtime:
            runtime.commit_prune(runtime.review_prune().token)
        return original(reader, *args, **kwargs)

    monkeypatch.setattr(runtime_module.HistoryRepository, "get_item_page", prune_first)
    code, _, errors = _cli("verify", "--run", run, *databases)
    assert code == 4 and "History changed while the run was read" in errors
    assert "Nothing was verified" in errors and "again" in errors and "watermark" not in errors


def test_a_sync_run_that_copied_nothing_has_nothing_to_verify(
    tmp_path: Path, no_session: None
) -> None:
    source, target = _roots(tmp_path, "a.txt")
    databases = _databases(tmp_path)
    _sync(source, target, databases)
    all_noop = _sync(source, target, databases)
    runs = _runs(tmp_path / "history.db")

    code, output, errors = _cli("verify", "--run", all_noop, *databases)

    assert code == EXIT_SUCCESS, (output, errors)
    assert output == f"Nothing to verify: run {all_noop} copied no files.\n"
    assert errors == ""
    assert _runs(tmp_path / "history.db") == runs

    clock = FakeClock(datetime.now(timezone.utc) + timedelta(days=60))
    with closing(runtime_module.LocalWorkflowRuntime(databases[1], databases[3], clock=clock)) as runtime:
        runtime.commit_prune(runtime.review_prune().token)
        summary = runtime.get_history_summary(all_noop)
        assert summary.prune_stage == 1 and summary.held_item_count == 0
    assert _cli("verify", "--run", all_noop, *databases) == (code, output, errors)


@pytest.mark.parametrize(
    "scope",
    (("ROOT",), ("--location-id", "1"), ("--path", "a.txt")),
    ids=("root", "location-id", "path"),
)
def test_run_with_another_scope_is_a_usage_error(
    tmp_path: Path, scope: tuple[str, ...]
) -> None:
    scope = tuple(str(tmp_path) if value == "ROOT" else value for value in scope)

    code, output, errors = _cli("verify", "--run", "any", *scope, *_databases(tmp_path))

    assert code == EXIT_USAGE
    assert output == ""
    assert errors == (
        "Input error: --run cannot be combined with ROOT, --location-id or --path.\n"
        "The run names its target and the files it copied; give --run RUN alone, "
        "or ROOT or --location-id ID with any --path.\n"
    )
    assert not (tmp_path / "ledger.db").exists()


@pytest.mark.parametrize("error", (OSError, ValueError, KeyError, sqlite3.DatabaseError))
def test_a_run_that_cannot_be_read_could_not_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, no_session: None, error: type
) -> None:
    source, target = _roots(tmp_path, "a.txt")
    databases = _databases(tmp_path)
    run = _sync(source, target, databases)

    def unreadable(_runtime, _run_token, **_kwargs):
        raise error("ledger unreadable")

    monkeypatch.setattr(runtime_module.LocalWorkflowRuntime, "resolve_run_scope", unreadable)

    code, output, errors = _cli("verify", "--run", run, *databases)

    assert code == EXIT_FAILED, (output, errors)
    assert output == ""
    assert errors.startswith("Verify could not start: ")
    assert "ledger unreadable" in errors


def test_an_empty_run_is_a_usage_error(tmp_path: Path) -> None:
    code, output, errors = _cli("verify", "--run", "", *_databases(tmp_path))

    assert code == EXIT_USAGE
    assert output == ""
    assert errors == (
        "Input error: --run needs a run token.\n"
        "Copy the run token from `namisync history` and retry.\n"
    )
    assert not (tmp_path / "ledger.db").exists()
    assert not (tmp_path / "history.db").exists()


def test_real_process_entry_verifies_a_run(tmp_path: Path) -> None:
    source, target = _roots(tmp_path, "payload.txt")
    databases = _databases(tmp_path)
    run = _sync(source, target, databases)

    completed = subprocess.run(
        [sys.executable, "-m", "namisync", "verify", "--run", run, *databases],
        cwd=Path(__file__).parents[2],
        stdin=subprocess.DEVNULL,
        text=True,
        capture_output=True,
        check=False,
    )

    assert completed.returncode == EXIT_SUCCESS, (completed.stdout, completed.stderr)
    assert f"Verifying the 1 file(s) run {run} copied into location " in completed.stdout
