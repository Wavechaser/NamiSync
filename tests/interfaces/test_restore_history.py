"""M2-B3b outcome 4: History records each confirmed restore, and only those.

Real databases and real restores, through a service that keeps both databases
open and through the real command line, read back as a user reads them.
"""

from __future__ import annotations

from contextlib import closing
from datetime import datetime
import io
import json
import os
from pathlib import Path
import sqlite3
import stat
import subprocess
import sys
import threading
import time

import pytest

import namisync.db.maintenance as maintenance
import namisync.workflows.runtime as runtime_module
from namisync.db.history import HistoryObserver
from namisync.interfaces.cli import EXIT_FAILED, EXIT_REFUSED, EXIT_SUCCESS, main
from namisync.interfaces.service import NamiSyncService

from _child_process import PROJECT_ROOT, WAIT_SECONDS
from _db_fixtures import replace_ledger_instance, snapshot_ledger_instance, snapshot_query
from _maintenance_children import RECORDING_RESTORE
from _v5_fixture import V5_BACKUPS, copy_v5_pair


ROLES = ("ledger", "history")
BETWEEN = (
    "Any History run recorded against a ledger between then and this restore now belongs to an "
    "earlier ledger."
)
UNRECORDED_LEDGER = (
    "Ledger: not recorded (no ledger could be identified when this restore was recorded)"
)
CHECK = "Run namisync check to see what History needs before the next run."
WAIT = "Nothing needs repair: History can record again once that work ends."
UNENDED = (
    "History has no recorded end for this restore. The database had already been restored: "
    "a restore is recorded only after it is confirmed."
)


@pytest.fixture(autouse=True)
def _no_default_pair(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))


class _Pair:
    """A pair in a folder of its own with one recorded inventory, and its backups."""

    def __init__(self, root: Path) -> None:
        self.root = root
        (root / "data").mkdir()
        self.folder = root / "photos"
        self.folder.mkdir()
        (self.folder / "a.txt").write_text("alpha", encoding="utf-8")
        self.ledger, self.history = root / "data" / "ledger.db", root / "data" / "history.db"
        self.options = ("--database", str(self.ledger), "--history-database", str(self.history))
        with NamiSyncService(self.ledger, self.history) as service:
            assert service.initialize_database_contracts().state == "ready"
            session = service.start_inventory(root_path=str(self.folder))
            service.observe(session.session_id, lambda _update: None)
            assert service.wait(session.session_id).state == "completed"
            service.close_session(session.session_id)
            self.backups = {
                backup.role: backup.path for backup in service.backup_databases().backups
            }

    def main_of(self, role: str) -> Path:
        return self.ledger if role == "ledger" else self.history

    def environment(self) -> dict[str, str]:
        return {**os.environ, "PYTHONPATH": str(PROJECT_ROOT),
                "LOCALAPPDATA": str(self.root / "appdata")}

    def cli(self, *arguments: str) -> tuple[int, list[str], list[str]]:
        """One real ``namisync`` process outside the repository."""

        ran = subprocess.run(
            [sys.executable, "-m", "namisync", *arguments, *self.options], cwd=self.root,
            env=self.environment(), stdin=subprocess.DEVNULL, capture_output=True, text=True,
            timeout=WAIT_SECONDS * 3,
        )
        return ran.returncode, ran.stdout.splitlines(), ran.stderr.splitlines()

    def json(self, *arguments: str) -> dict:
        code, output, errors = self.cli(*arguments, "--json")
        result = json.loads("\n".join(output))
        assert result["exit_code"] == code, (output, errors)
        return result

    def restores(self) -> list[dict]:
        result = self.json("history", "--kind", "restore")
        assert result["exit_code"] == EXIT_SUCCESS, result
        return result["runs"]

    def detail(self, token: str) -> list[str]:
        code, output, errors = self.cli("history", token)
        assert (code, errors) == (EXIT_SUCCESS, [])
        return output


def _stamps(history: Path) -> list[str | None]:
    return [stamp for stamp, in snapshot_query(
        history,
        "SELECT ledger_instance_id FROM history_runs WHERE activity_kind = 'restore' ORDER BY id",
    )]


def _said(lines: list[str]) -> list[str]:
    """What a run's detail says of the restore, apart from its times and its ledger."""

    return [line for line in lines if line.split(":")[0] in (
        "Activity", "Restored", "Backup", "Backup cut", "Replaced database was kept at", "Subject",
        "Source", "Target", "Result", "Restore",
    )]


def _missing(main_file: Path) -> None:
    for suffix in ("", "-wal", "-shm"):
        Path(f"{main_file}{suffix}").unlink(missing_ok=True)


def _garbage(main_file: Path) -> None:
    _missing(main_file)
    main_file.write_bytes(b"not a database" * 500)


# --- each role, from both callers ----------------------------------------------------


@pytest.mark.parametrize("role", ROLES)
def test_the_command_line_records_one_run_worded_from_its_own_fields(
    tmp_path: Path, role: str,
) -> None:
    pair = _Pair(tmp_path)
    backup = pair.backups[role]
    assert pair.cli("inventory", str(pair.folder))[0] == EXIT_SUCCESS

    code, output, errors = pair.cli("restore", role, str(backup))

    assert (code, errors) == (EXIT_SUCCESS, [])
    (run,) = pair.restores()
    if role == "ledger":
        # The line on the cut is true of every run listed beside it.
        assert output[1].endswith(BETWEEN)
        assert [(listed["activity_kind"], listed["ledger_membership"])
                for listed in pair.json("history")["runs"]] == [
            ("restore", "current"), ("inventory", "earlier"), ("inventory", "current")]
    token = run["run_token"]
    assert output[0] == f"Restored the {role} from {backup}."
    assert output[-1] == f"History run: {token}"
    (kept,) = set(pair.ledger.parent.glob(f"{role}.db.backup-*Z")) - {backup}
    cut = None if role == "history" else snapshot_query(
        backup, "SELECT at FROM ledger_lineage WHERE kind = 'backup-cut'",
    )[0][0]
    cut_text = None if cut is None else datetime.fromisoformat(cut).isoformat()
    assert {key: run[key] for key in (
        "activity_kind", "subject_kind", "subject_id", "source_context", "target_context",
        "completion_status", "headline", "item_count", "phases", "ledger_membership",
        "subject_location", "unfinished", "error",
    )} == {
        "activity_kind": "restore", "subject_kind": "database",
        "subject_id": role if cut is None else f"ledger@{cut_text}",
        "source_context": str(backup), "target_context": str(kept),
        "completion_status": "finalized", "headline": "success", "item_count": 0, "phases": [],
        "ledger_membership": "current", "subject_location": None, "unfinished": None, "error": None,
    }
    assert _stamps(pair.history) == [snapshot_ledger_instance(pair.ledger)]
    detail = pair.detail(token)
    assert detail[1:3 + (cut is not None) + 1] == [
        "Activity: restore", f"Restored: {role}", f"Backup: {backup}",
        *([] if cut is None else [f"Backup cut: {cut_text}"]),
    ]
    assert f"Replaced database was kept at: {kept}" in detail
    assert not any(line.startswith(("Subject:", "Source:", "Target:")) for line in detail)
    code, listed, _errors = pair.cli("history", "--kind", "restore")
    assert code == EXIT_SUCCESS and len(listed) == 1
    assert listed[0].startswith(f"{token}  ")
    assert f"  {role} restored from {backup}" in listed[0]

    refused = pair.json("verify", "--run", token)
    assert refused["exit_code"] == EXIT_REFUSED
    assert f"Run {token} is a restore run, not a sync, so it copied no files." in "\n".join(
        message["text"] for message in refused["messages"]
    )


def test_an_open_service_records_each_role_and_reports_it(tmp_path: Path) -> None:
    pair = _Pair(tmp_path)
    with NamiSyncService(pair.ledger, pair.history) as service:
        assert service.adopt_database_contracts().state == "ready"
        assert len(service.list_history()) == 1
        ledger = service.restore_database("ledger", pair.backups["ledger"])
        assert (ledger.history.state, ledger.history.problem, ledger.history.remedy) == (
            "recorded", None, None,
        )
        # The same readers read it.
        assert [run.run_token for run in service.list_history()][0] == ledger.history.run
        # A History restored after it holds its own run and none of the replaced one's.
        history = service.restore_database("history", pair.backups["history"])
        assert history.history.state == "recorded"
        runs = service.list_history()
        assert [run.activity_kind for run in runs] == ["restore", "inventory"]
        assert runs[0].run_token == history.history.run
        assert service.backup_databases().contract.state == "ready"
        assert service.check_databases().contract.state == "ready"
        assert len(service.list_history()) == 2
    assert [run["run_token"] for run in pair.restores()] == [history.history.run]


def test_the_json_result_gains_one_field(tmp_path: Path) -> None:
    pair = _Pair(tmp_path)
    restored = pair.json("restore", "ledger", str(pair.backups["ledger"]))
    (run,) = pair.restores()
    assert restored["history"] == {
        "state": "recorded", "run": run["run_token"], "problem": None, "direction": None,
    }
    assert (restored["exit_code"], restored["reason"]) == (EXIT_SUCCESS, None)
    assert set(restored) == {
        "schema", "version", "command", "exit_code", "reason", "reason_detail", "messages",
        "pair", "restore", "kept", "history",
    }


# --- a History that cannot record ----------------------------------------------------


def _read_only(history: Path) -> None:
    os.chmod(history, stat.S_IREAD)


def _journal(history: Path) -> None:
    Path(f"{history}-journal").touch()


UNRECORDED = {
    "missing": (_missing, "History does not exist", (
        "Check History's path if it should be there; otherwise start NamiSync, or run a sync or "
        "namisync inventory ROOT, once to create a new one.")),
    "damaged": (_garbage, "History is damaged or is not a database", CHECK),
    "journal": (_journal, "History has a rollback journal beside it", CHECK),
    "read-only": (_read_only, "NamiSync cannot write to History's file history.db (PermissionError)", (
        "Close any program holding history.db. If it still cannot be written, "
        "check its read-only attribute and permissions.")),
}


@pytest.mark.parametrize("state", UNRECORDED)
def test_a_ledger_restored_beside_a_history_that_cannot_record_says_why(
    tmp_path: Path, state: str,
) -> None:
    pair = _Pair(tmp_path)
    broken, problem, direction = UNRECORDED[state]
    broken(pair.history)
    before = pair.history.read_bytes() if pair.history.exists() else None

    code, output, errors = pair.cli("restore", "ledger", str(pair.backups["ledger"]))

    assert (code, errors) == (EXIT_SUCCESS, []), output
    assert output[0] == f"Restored the ledger from {pair.backups['ledger']}."
    assert output[1].endswith(BETWEEN)
    assert output.count(
        f"History could not record this restore ({problem}). The restore stands. {direction}"
    ) == 1, output
    assert output[-1].endswith("Add the same options to any NamiSync command above.")
    assert (pair.history.read_bytes() if pair.history.exists() else None) == before
    if pair.history.exists():
        os.chmod(pair.history, stat.S_IREAD | stat.S_IWRITE)


def test_a_history_another_program_is_writing_keeps_the_restores_result(tmp_path: Path) -> None:
    pair = _Pair(tmp_path)
    with closing(sqlite3.connect(pair.history, isolation_level=None)) as holder:
        holder.execute("BEGIN IMMEDIATE")
        restored = pair.json("restore", "ledger", str(pair.backups["ledger"]))
        holder.execute("ROLLBACK")
    assert (restored["exit_code"], restored["restore"]["role"]) == (EXIT_SUCCESS, "ledger")
    history = restored["history"]
    assert (history["state"], history["run"]) == ("not-recorded", None)
    assert history["problem"] == "other work is changing History"
    assert history["direction"] == WAIT
    assert pair.restores() == []


def test_a_history_taken_by_maintenance_right_after_the_restore_is_not_waited_for(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from namisync.db.claims import acquire_database_claim

    pair = _Pair(tmp_path)
    restore = runtime_module.restore_database_from_backup
    claims = []

    def then_held(*args, **kwargs):
        result = restore(*args, **kwargs)
        claims.append(acquire_database_claim(pair.history, exclusive=True))
        return result

    monkeypatch.setattr(runtime_module, "restore_database_from_backup", then_held)
    with NamiSyncService(pair.ledger, pair.history) as service:
        restored = service.restore_database("ledger", pair.backups["ledger"])
        claims[0].release()
        assert restored.contract.state == "ready" and restored.restore is not None
        assert restored.history.state == "not-recorded"
        assert restored.history.problem == "database maintenance holds History"
        assert len(service.list_history()) == 1


def test_a_lost_end_names_the_run_and_keeps_the_restore(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    pair = _Pair(tmp_path)

    def lost(_self, _result):
        raise OSError("disk gone")

    monkeypatch.setattr(HistoryObserver, "finalize", lost)
    output, errors = io.StringIO(), io.StringIO()
    code = main(["restore", "ledger", str(pair.backups["ledger"]), *pair.options],
                stdout=output, stderr=errors)
    monkeypatch.undo()
    (run,) = pair.restores()
    assert (code, errors.getvalue()) == (EXIT_SUCCESS, "")
    assert (
        f"History run {run['run_token']} has no recorded end (History could not record (OSError)). "
        "The restore stands. Another program may have held History"
    ) in output.getvalue()
    assert run["unfinished"]["text"] == UNENDED


@pytest.mark.parametrize("role", ROLES)
def test_a_service_closing_during_a_restore_ends_after_its_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, role: str,
) -> None:
    pair = _Pair(tmp_path)
    restore = runtime_module.restore_database_from_backup
    service = NamiSyncService(pair.ledger, pair.history)
    closing = threading.Thread(target=service.close)

    def then_closing(*args, **kwargs):
        result = restore(*args, **kwargs)
        closing.start()
        # Long enough for a close that does not wait to begin ending the runtime.
        deadline = time.monotonic() + 1
        while time.monotonic() < deadline and not service._runtime._closing:
            time.sleep(0.01)
        return result

    monkeypatch.setattr(runtime_module, "restore_database_from_backup", then_closing)
    assert service.adopt_database_contracts().state == "ready"
    assert len(service.list_history()) == 1
    restored = service.restore_database(role, pair.backups[role])
    closing.join(WAIT_SECONDS)
    assert not closing.is_alive() and service._runtime._closed
    assert restored.history.state == "recorded"
    assert [run["run_token"] for run in pair.restores()] == [restored.history.run]


# --- no run for anything else ---------------------------------------------------------


@pytest.mark.parametrize("role", ROLES)
@pytest.mark.parametrize("ending", ("refused", "failed", "unconfirmed"))
def test_a_restore_that_was_not_confirmed_records_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, role: str, ending: str,
) -> None:
    pair = _Pair(tmp_path)
    runs = len(pair.json("history")["runs"])
    backup = pair.backups[role]

    def broken(*_args, **_kwargs):
        raise OSError("stopped")

    if ending == "refused":
        backup = pair.backups["history" if role == "ledger" else "ledger"]
    else:
        monkeypatch.setattr(
            maintenance, "_prepare_image" if ending == "failed" else "_confirm", broken,
        )
    output, errors = io.StringIO(), io.StringIO()
    code = main(["restore", role, str(backup), *pair.options, "--json"],
                stdout=output, stderr=errors)
    result = json.loads(output.getvalue())
    reason = {"refused": "backup-wrong-role", "failed": "restore-failed",
              "unconfirmed": "restore-unconfirmed"}[ending]
    assert (result["reason_detail"], code) == (
        reason, EXIT_REFUSED if ending == "refused" else EXIT_FAILED)
    assert (result["restore"], result["history"]) == (None, None)
    monkeypatch.undo()
    assert len(pair.json("history")["runs"]) == runs
    assert pair.restores() == []


# --- later events -----------------------------------------------------------------------


def test_a_later_restore_or_forget_leaves_what_an_earlier_run_says(tmp_path: Path) -> None:
    pair = _Pair(tmp_path)
    backup = str(pair.backups["ledger"])
    assert pair.cli("restore", "ledger", backup)[0] == EXIT_SUCCESS
    (first,) = pair.restores()
    said = _said(pair.detail(first["run_token"]))
    assert f"Backup: {backup}" in said

    def unchanged() -> None:
        assert _said(pair.detail(first["run_token"])) == said

    review = pair.json("forget", "--location-id", "1", "--review-only")["review"]
    forgot = pair.json("forget", "--location-id", "1", "--commit", review["token"])
    assert forgot["forget"]["history"] == "recorded"
    unchanged()
    # The kept file of the first is the source of the second, and is then gone.
    assert pair.cli("restore", "ledger", first["target_context"])[0] == EXIT_SUCCESS
    Path(first["target_context"]).unlink()
    runs = pair.restores()
    assert [run["source_context"] for run in runs] == [first["target_context"], backup]
    assert len({run["run_token"] for run in runs}) == 2
    assert [run["ledger_membership"] for run in runs] == ["current", "earlier"]
    unchanged()
    _missing(pair.ledger)
    unchanged()


# --- the ledger beside a restored History, and the instance a run is stamped with -------


def _shown_without_its_ledger(pair: _Pair, token: str) -> None:
    """The run says the ledger was not known then, whatever ledger there is now."""

    (listed,) = [line for line in pair.cli("history")[1] if line.startswith(token)]
    assert listed.endswith("  (ledger not recorded)"), listed
    assert [line for line in pair.detail(token) if line.startswith("Ledger:")] == [
        UNRECORDED_LEDGER]


def test_a_history_restored_while_the_ledger_is_locked_uses_its_committed_instance(
    tmp_path: Path,
) -> None:
    pair = _Pair(tmp_path)
    instance = snapshot_ledger_instance(pair.ledger)
    with closing(sqlite3.connect(pair.ledger, isolation_level=None)) as holder:
        holder.execute("BEGIN IMMEDIATE")
        holder.execute("UPDATE schema_metadata SET value = ? WHERE key = 'instance_id'", ("a" * 32,))
        restored = pair.json("restore", "history", str(pair.backups["history"]))
        holder.execute("ROLLBACK")
    assert (restored["exit_code"], restored["history"]["state"]) == (EXIT_SUCCESS, "recorded")
    assert snapshot_ledger_instance(pair.ledger) == instance
    assert _stamps(pair.history) == [instance]
    assert [(run["activity_kind"], run["ledger_membership"])
            for run in pair.json("history")["runs"]] == [
        ("restore", "current"), ("inventory", "current")]
    assert "Ledger: current" in pair.detail(restored["history"]["run"])


def test_a_history_restored_beside_no_usable_ledger_records_an_unstamped_run(
    tmp_path: Path,
) -> None:
    pair = _Pair(tmp_path)
    for breaking in (_garbage, _missing):
        breaking(pair.ledger)
        code, output, errors = pair.cli("restore", "history", str(pair.backups["history"]))
        assert (code, errors) == (EXIT_SUCCESS, []), output
        (run,) = pair.restores()
        assert f"History run: {run['run_token']}" in output
        assert run["ledger_membership"] == "unrecorded"
        assert _stamps(pair.history) == [None]
        _shown_without_its_ledger(pair, run["run_token"])
        (warning,) = pair.cli("history")[2]
        assert warning.startswith(f"Ledger membership is unknown. Could not read {pair.ledger}.")
    # A ledger restored later does not make it another ledger's.
    assert pair.cli("restore", "ledger", str(pair.backups["ledger"]))[0] == EXIT_SUCCESS
    assert [run["ledger_membership"] for run in pair.restores()] == ["current", "unrecorded"]
    _shown_without_its_ledger(pair, run["run_token"])


def test_an_older_ledger_stamps_the_run_and_its_update_keeps_it(tmp_path: Path) -> None:
    pair = _Pair(tmp_path)
    ledger, history = copy_v5_pair(tmp_path / "v5", backups=True)
    pair.ledger, pair.history = ledger, history
    pair.options = ("--database", str(ledger), "--history-database", str(history))
    instance = snapshot_ledger_instance(ledger)
    backups = {name.split(".")[0]: ledger.parent / name for name in V5_BACKUPS
               if ".db.backup-" in name and ".backup-v" not in name}

    assert pair.cli("restore", "history", str(backups["history"]))[0] == EXIT_SUCCESS
    assert _stamps(history) == [instance]
    assert pair.cli("inventory", str(pair.folder))[0] == EXIT_SUCCESS
    assert snapshot_ledger_instance(ledger) == instance
    assert [run["ledger_membership"] for run in pair.restores()] == ["current"]

    # An older ledger backup, updated in its image, is recorded as any other.
    restored = pair.json("restore", "ledger", str(backups["ledger"]))
    assert (restored["restore"]["updated_from"], restored["history"]["state"]) == (5, "recorded")
    run = pair.restores()[0]
    assert run["source_context"] == str(backups["ledger"])
    assert _stamps(history) == [instance, restored["restore"]["instance_id"]]


@pytest.mark.parametrize("role", ROLES)
def test_the_stamp_is_the_restores_own_whatever_replaces_the_ledger_next(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, role: str,
) -> None:
    pair = _Pair(tmp_path)
    restore = runtime_module.restore_database_from_backup
    at_restore = []

    def then_replaced(*args, **kwargs):
        result = restore(*args, **kwargs)
        at_restore.append(snapshot_ledger_instance(pair.ledger))
        replace_ledger_instance(pair.ledger)
        return result

    monkeypatch.setattr(runtime_module, "restore_database_from_backup", then_replaced)
    with NamiSyncService(pair.ledger, pair.history) as service:
        restored = service.restore_database(role, pair.backups[role])
        assert restored.history.state == "recorded"
    assert _stamps(pair.history) == at_restore
    assert snapshot_ledger_instance(pair.ledger) != at_restore[0]


def test_a_backup_moved_into_place_is_recorded_as_the_backup_it_is(tmp_path: Path) -> None:
    pair = _Pair(tmp_path)
    _missing(pair.ledger)
    pair.backups["ledger"].rename(pair.ledger)
    restored = pair.json("restore", "ledger", str(pair.ledger))
    moved = restored["restore"]["source_moved_to"]
    assert moved is not None
    (run,) = pair.restores()
    # Nothing was replaced, so no file is said to be kept.
    assert (run["source_context"], run["target_context"]) == (moved, None)
    assert not any("kept" in line for line in pair.detail(run["run_token"]))


# --- an end that never came ----------------------------------------------------------------


@pytest.mark.parametrize("role", ROLES)
def test_a_kill_between_opening_and_ending_the_record_leaves_a_true_run(
    tmp_path: Path, role: str,
) -> None:
    pair = _Pair(tmp_path)
    old = snapshot_ledger_instance(pair.ledger)
    child = subprocess.Popen(
        [sys.executable, "-c", RECORDING_RESTORE, "restore", role, str(pair.backups[role]),
         *pair.options],
        cwd=tmp_path, env=pair.environment(), stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    try:
        assert child.stdout.readline().strip() == "recording", child.stderr.read()
    finally:
        child.kill()
        child.communicate()
    assert [check["state"] for check in pair.json("check")["checks"]] == ["ok", "ok"]
    assert (snapshot_ledger_instance(pair.ledger) == old) == (role == "history")
    (run,) = pair.restores()
    assert (run["completion_status"], run["unfinished"]) == (
        "incomplete", {"outcome": "restored", "text": UNENDED})
    assert run["source_context"] == str(pair.backups[role])
    detail = pair.detail(run["run_token"])
    assert f"Restore: {UNENDED}" in detail
    # The text is the run's own, whatever becomes of the databases.
    _missing(pair.ledger)
    assert f"Restore: {UNENDED}" in pair.detail(run["run_token"])


@pytest.mark.parametrize("machine", (False, True))
@pytest.mark.parametrize("point", ("confirming", "recording"))
def test_an_interrupt_after_the_swap_never_says_nothing_was_changed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, point: str, machine: bool,
) -> None:
    pair = _Pair(tmp_path)
    old = snapshot_ledger_instance(pair.ledger)

    def interrupted(*_args, **_kwargs):
        raise KeyboardInterrupt

    if point == "confirming":
        monkeypatch.setattr(maintenance, "_confirm", interrupted)
    else:
        monkeypatch.setattr(HistoryObserver, "finalize", interrupted)
    output, errors = io.StringIO(), io.StringIO()
    code = main(
        ["restore", "ledger", str(pair.backups["ledger"]), *pair.options,
         *(["--json"] if machine else [])],
        stdout=output, stderr=errors,
    )
    monkeypatch.undo()
    assert code == EXIT_FAILED
    assert snapshot_ledger_instance(pair.ledger) != old
    if machine:
        result = json.loads(output.getvalue())
        assert result["reason"] == "interrupted"
        text = "\n".join(message["text"] for message in result["messages"])
    else:
        assert output.getvalue() == ""
        text = errors.getvalue()
    assert text.splitlines()[:2] == [
        "Interrupted before restore finished.",
        "The databases may have changed. Run namisync check, and keep every file beside them.",
    ]
    assert "Nothing was changed" not in text
    assert [run["completion_status"] for run in pair.restores()] == (
        [] if point == "confirming" else ["incomplete"])
