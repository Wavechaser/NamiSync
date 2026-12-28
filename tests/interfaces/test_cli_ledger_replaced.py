"""M2-B22: one command line command beside another process's ledger restore.

The restored ledger gives the same location and row ids to another folder and
its files. Every restore here is a real ``namisync restore`` process on this
test's own databases, placed between two steps of a command run in-process.
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import closing
import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

import pytest

import namisync.db.repositories as repositories
import namisync.workflows.runtime as runtime_module
from namisync.db.repositories import LedgerRepository
from namisync.interfaces.cli import EXIT_FAILED, EXIT_MISMATCH, EXIT_REFUSED, EXIT_SUCCESS, main
from namisync.interfaces.service import NamiSyncService
from namisync.workflows.runtime import LocalWorkflowRuntime

from _child_process import Child, PROJECT_ROOT, WAIT_SECONDS
from _db_fixtures import snapshot_ledger_instance
from _maintenance_children import RESTORE
from tests.interfaces._cli_output import diagnostics


@pytest.fixture(autouse=True)
def _no_default_pair(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # A command that missed --database must not reach the user's own files.
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))


class _Pair:
    """One database pair, the commands on it, and restores by another process."""

    def __init__(self, root: Path, *folders: str) -> None:
        self.root = root
        (root / "data").mkdir()
        self.ledger, self.history = root / "data" / "ledger.db", root / "data" / "history.db"
        self.options = ("--database", str(self.ledger), "--history-database", str(self.history))
        self.folders = {name: root / name for name in folders}
        for folder in self.folders.values():
            folder.mkdir()
        with NamiSyncService(self.ledger, self.history) as service:
            assert service.initialize_database_contracts().state == "ready"
            assert service.adopt_database_contracts().state == "ready"

    def cli(self, *arguments: object, stdin: str = "") -> tuple[int, str, str]:
        output, errors = io.StringIO(), io.StringIO()
        code = main([*map(str, arguments), *self.options],
                    stdin=io.StringIO(stdin), stdout=output, stderr=errors)
        return code, output.getvalue(), errors.getvalue()

    def done(self, *arguments: object, stdin: str = "") -> str:
        code, output, errors = self.cli(*arguments, stdin=stdin)
        assert code == EXIT_SUCCESS, (output, errors)
        return output

    def backup(self) -> Path:
        backups = json.loads(self.done("backup", "--json"))["backups"]
        return Path(next(item["path"] for item in backups if item["role"] == "ledger"))

    def restore_elsewhere(self, backup: Path) -> None:
        before = snapshot_ledger_instance(self.ledger)
        ran = subprocess.run(
            [sys.executable, "-m", "namisync", "restore", "ledger", str(backup), *self.options],
            cwd=self.root, stdin=subprocess.DEVNULL, capture_output=True, text=True,
            env={**os.environ, "PYTHONPATH": str(PROJECT_ROOT)}, timeout=WAIT_SECONDS * 3,
        )
        assert ran.returncode == 0, (ran.stdout, ran.stderr)
        assert snapshot_ledger_instance(self.ledger) != before

    def query(self, database: Path, sql: str) -> list[tuple]:
        with closing(sqlite3.connect(database)) as connection:
            return connection.execute(sql).fetchall()

    def rows(self) -> list[tuple]:
        """Every row the ledger holds, whose it is, and what is recorded of it."""

        return self.query(
            self.ledger,
            "SELECT inventory.id, location_id, volume_relative_path, rel_path, presence, "
            "acknowledged_at, last_observed_at, content_digest, last_verified_at "
            "FROM inventory JOIN locations ON locations.id = location_id ORDER BY inventory.id")


def _owners(rows: list[tuple]) -> set[str]:
    return {Path(row[2]).name for row in rows}


# verify --run


def _synced_run(tmp_path: Path) -> tuple[_Pair, Path, str]:
    """A run that wrote ``target``, and a backup that gives its ids to ``other``.

    The run's copy in ``target`` is corrupted; the file of that name in
    ``other`` matches what the backup recorded of it.
    """

    pair = _Pair(tmp_path, "first", "second", "target", "other")
    for name in ("first", "second"):
        (pair.folders[name] / "a.txt").write_text(name.ljust(6), encoding="utf-8")
    empty = pair.backup()

    def sync(source: str, target: str) -> tuple[int, str]:
        pair.done("sync", pair.folders[source], pair.folders[target], stdin="execute\n")
        ((location, run),) = pair.query(
            pair.ledger, "SELECT target_location_id, run_token FROM runs WHERE activity_kind = 'sync'")
        return location, run

    reused, _run = sync("second", "other")
    pair.done("baseline", "--location-id", reused)
    backup = pair.backup()
    replacement = pair.rows()
    pair.restore_elsewhere(empty)
    location, run = sync("first", "target")
    assert location == reused
    assert [(row[:2], row[3]) for row in pair.rows() if row[1] == location] == [
        (row[:2], row[3]) for row in replacement if row[1] == location]
    copied = pair.folders["target"] / "a.txt"
    before = copied.stat()
    copied.write_text("rotten", encoding="utf-8")
    os.utime(copied, ns=(before.st_atime_ns, before.st_mtime_ns))
    return pair, backup, run


def _then(
    monkeypatch: pytest.MonkeyPatch, owner: type, name: str, action: Callable[[], None],
) -> None:
    """Run ``action`` once, after ``owner``'s first ``name`` call."""

    real, armed = getattr(owner, name), [action]

    def called_then_acted(self, *args, **kwargs):
        result = real(self, *args, **kwargs)
        if armed:
            armed.pop()()
        return result

    monkeypatch.setattr(owner, name, called_then_acted)


@pytest.mark.parametrize("machine", (False, True), ids=("text", "json"))
@pytest.mark.parametrize(("owner", "step"), (
    (LedgerRepository, "read_run_record"), (LocalWorkflowRuntime, "resolve_run_scope"),
), ids=("id-read", "scope-resolved"))
def test_verify_run_never_verifies_the_folder_a_restore_gave_its_location_id(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, owner: type, step: str, machine: bool,
) -> None:
    """The restore lands after the run's location id is read and before its verify starts."""

    pair, backup, run = _synced_run(tmp_path)
    restored: list[tuple] = []

    def restore() -> None:
        pair.restore_elsewhere(backup)
        restored.extend(pair.rows())

    _then(monkeypatch, owner, step, restore)
    runs = pair.query(pair.history, "SELECT count(*) FROM history_runs WHERE activity_kind = 'verify'")

    code, output, errors = pair.cli("verify", "--run", run, *(("--json",) if machine else ()))

    assert code == EXIT_REFUSED, (output, errors)
    expected = (
        "Verify refused: The ledger was replaced (restored or reset) while run "
        f"{run} was looked up, so the location it wrote may be another folder there.\n"
        "Nothing was verified. Run this command again.\n"
    )
    if machine:
        result = json.loads(output)
        assert (result["reason"], result["reason_detail"]) == ("admission-refused", "ledger-replaced")
        assert "".join(item["text"] + "\n" for item in result["messages"]) == expected
        assert "result" not in result
    else:
        assert (output, errors) == ("", expected)
    assert _owners(restored) == {"second", "other"} and pair.rows() == restored
    assert pair.query(
        pair.history, "SELECT count(*) FROM history_runs WHERE activity_kind = 'verify'") == runs

    # The command run again answers for the ledger there is now.
    code, output, errors = pair.cli("verify", "--run", run)
    assert code == EXIT_REFUSED, (output, errors)
    assert f"Run {run} was recorded against an earlier ledger" in errors


@pytest.mark.parametrize("machine", (False, True), ids=("text", "json"))
def test_verify_run_started_before_a_restore_checks_nothing_in_the_restored_ledger(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, machine: bool,
) -> None:
    """The restore lands after the start's folder lookup and before the run claims the ledger.

    Nothing is wrong with the ledger's path or access, so the command does not
    say to fix them.
    """

    pair, backup, run = _synced_run(tmp_path)
    restored: list[tuple] = []

    def restore() -> None:
        pair.restore_elsewhere(backup)
        restored.extend(pair.rows())

    _then(monkeypatch, LocalWorkflowRuntime, "prepare_verify", restore)

    code, output, errors = pair.cli("verify", "--run", run, *(("--json",) if machine else ()))

    assert code == EXIT_FAILED, (output, errors)
    stopped = (
        "IntegrityLedgerChanged: The ledger was replaced (restored or reset) after this "
        "folder was chosen, so this verify run checked nothing. Run this command again."
    )
    if machine:
        result = json.loads(output)
        assert "Choose the folder again" not in output
        assert result["result"]["recording"] == "degraded"
        assert result["result"]["error"] == stopped
        assert result["result"]["recording_issues"] == [
            {"reason": "recording-open-failed", "detail": stopped}]
        errors = "".join(
            item["text"] + "\n" for item in result["messages"] if item["stream"] == "stderr")
    else:
        assert "Integrity results:" not in output
        errors = diagnostics(errors)
    assert errors == f"{stopped}\n"
    assert restored and pair.rows() == restored
    code, output, errors = pair.cli("history", "--kind", "verify")
    assert "failed" in output and "(earlier ledger)" in output, (output, errors)


def test_verify_run_finds_the_corrupted_copy_when_nothing_is_restored(tmp_path: Path) -> None:
    pair, _backup, run = _synced_run(tmp_path)

    code, output, errors = pair.cli("verify", "--run", run)

    assert code == EXIT_MISMATCH, (output, errors)
    assert "Integrity results: mismatched=1\n" in output
    assert "replaced" not in output + errors


# Location starts and listings


def _two_ledgers(tmp_path: Path) -> tuple[_Pair, Path]:
    """Id 1 has one row and no mappings here, two rows and a mapping in the backup."""

    pair = _Pair(tmp_path, "first", "extra", "second", "target")
    empty = pair.backup()
    for name in ("a.txt", "other.txt"):
        (pair.folders["second"] / name).write_text(name, encoding="utf-8")
    pair.done("sync", pair.folders["second"], pair.folders["target"], stdin="execute\n")
    backup = pair.backup()
    assert len([row for row in pair.rows() if row[1] == 1]) == 2
    pair.restore_elsewhere(empty)
    (pair.folders["first"] / "a.txt").write_text("first", encoding="utf-8")
    pair.done("baseline", pair.folders["first"])
    pair.done("inventory", pair.folders["extra"])
    assert _owners(pair.rows()) == {"first"} and pair.rows()[0][1] == 1
    return pair, backup


@pytest.mark.parametrize("machine", (False, True), ids=("text", "json"))
@pytest.mark.parametrize("command", ("inventory", "baseline", "verify", "rebaseline"))
@pytest.mark.parametrize("prepared", (False, True), ids=("lookup", "before-observer"))
def test_location_start_stays_with_the_ledger_that_named_the_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, command: str, prepared: bool, machine: bool,
) -> None:
    pair, backup = _two_ledgers(tmp_path)
    stamp = snapshot_ledger_instance(pair.ledger)
    restored: list[tuple] = []

    def contents() -> list[tuple]:
        return pair.query(pair.ledger, "SELECT * FROM locations ORDER BY id") + pair.rows()

    def restore() -> None:
        pair.restore_elsewhere(backup)
        restored.extend(contents())

    if prepared:
        _then(monkeypatch, LocalWorkflowRuntime, f"prepare_{command}", restore)
    else:
        _then(monkeypatch, LedgerRepository, "get_location", restore)
    history = f"SELECT run_token, ledger_instance_id FROM history_runs WHERE activity_kind = '{command}'"
    before = set(pair.query(pair.history, history))
    args = ("--path", "a.txt", "--accept-current-evidence") if command == "rebaseline" else ()
    code, output, errors = pair.cli(command, "--location-id", 1, *args, *(("--json",) if machine else ()))

    assert code == (EXIT_FAILED if prepared else EXIT_REFUSED), (output, errors)
    assert restored and contents() == restored
    added = set(pair.query(pair.history, history)) - before
    if prepared:
        assert len(added) == 1 and added.pop()[1] == stamp
        shown = pair.done("history", "--kind", command)
        assert "failed" in shown and "(earlier ledger)" in shown
    else:
        assert not added
    if machine:
        report = json.loads(output)
        if prepared:
            assert "namisync locations" in report["result"]["error"]
        else:
            assert (report["reason"], report["reason_detail"]) == ("admission-refused", "ledger-replaced")
            assert "result" not in report
        errors = "\n".join(item["text"] for item in report["messages"])
    assert "ledger was replaced" in errors and "namisync locations" in errors
    assert "These databases were selected with --database " in errors
    assert "run None" not in errors and "fix the ledger path" not in errors


@pytest.mark.parametrize("machine", (False, True), ids=("text", "json"))
@pytest.mark.parametrize("step", ("close_session", "list_inventory"))
def test_inventory_prints_neither_rows_nor_mappings_from_a_replaced_ledger(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, machine: bool, step: str,
) -> None:
    pair, backup = _two_ledgers(tmp_path)
    _then(monkeypatch, NamiSyncService, step, lambda: pair.restore_elsewhere(backup))
    code, output, errors = pair.cli("inventory", pair.folders["first"], *(("--json",) if machine else ()))

    assert code == EXIT_FAILED, (output, errors)
    if machine:
        report = json.loads(output)
        assert (report["reason"], report["reason_detail"]) == ("could-not-finish", "ledger-replaced")
        assert report["location"]["observed_count"] == 1
        assert report["result"]["filesystem"] == "completed"
        assert report["result"]["recording"] == report["result"]["audit"] == "ok"
        assert "rows" not in report and "mappings" not in report
        errors = "\n".join(item["text"] for item in report["messages"])
    else:
        assert "observed=1" in output and "Rows:" not in output and "Mapping" not in output
    assert "other.txt" not in output and "ledger was replaced" in errors
    assert "namisync locations" in errors and "Nothing was changed" not in errors


@pytest.mark.parametrize("machine", (False, True), ids=("text", "json"))
@pytest.mark.parametrize("step", ("counts", "second-page"))
def test_locations_abandons_the_whole_list_on_restore_before_counts_or_the_next_page(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, machine: bool, step: str,
) -> None:
    pair, backup = _two_ledgers(tmp_path)
    monkeypatch.setattr(repositories, "LOCATION_PAGE_SIZE", 1)
    assert len(json.loads(pair.done("locations", "--json"))["locations"]) == 2
    if step == "counts":
        _then(monkeypatch, NamiSyncService, "list_locations", lambda: pair.restore_elsewhere(backup))
    else:
        listing = NamiSyncService.list_locations

        def between_pages(self, *, after=None):
            if after is not None:
                pair.restore_elsewhere(backup)
            return listing(self, after=after)

        monkeypatch.setattr(NamiSyncService, "list_locations", between_pages)
    code, output, errors = pair.cli("locations", *(("--json",) if machine else ()))

    assert code == EXIT_REFUSED, (output, errors)
    if machine:
        report = json.loads(output)
        assert (report["reason"], report["reason_detail"]) == ("admission-refused", "ledger-replaced")
        assert "locations" not in report
        errors = "\n".join(item["text"] for item in report["messages"])
    else:
        assert not output
    assert "ledger was replaced" in errors and "namisync locations" in errors


# missing acknowledge and missing restore


_LEAVES = ("a.txt", "b.txt", "c.txt")
_ACTIONS = ("acknowledge", "restore")
_WORDS = {"acknowledge": ("Acknowledge", "Acknowledged", "acknowledged"),
          "restore": ("Restore", "Restored", "restored")}


def _missing_rows(tmp_path: Path, action: str) -> tuple[_Pair, Path, Path]:
    """Three missing rows of ``first`` that ``action`` changes, and two backups.

    One backup gives the same location and row ids to ``second``; the other
    holds no location.
    """

    pair = _Pair(tmp_path, "first", "second")
    empty = pair.backup()

    def hold(name: str) -> None:
        folder = pair.folders[name]
        for leaf in _LEAVES:
            (folder / leaf).write_text(f"{name} {leaf}", encoding="utf-8")
        pair.done("inventory", folder)
        for leaf in _LEAVES:
            (folder / leaf).unlink()
        pair.done("inventory", folder)
        if action == "restore":
            pair.done("missing", "acknowledge", "--location-id", 1, "--all")

    hold("second")
    backup = pair.backup()
    replacement = pair.rows()
    pair.restore_elsewhere(empty)
    hold("first")
    assert [(row[:2], row[3]) for row in pair.rows()] == [(row[:2], row[3]) for row in replacement]
    assert _owners(replacement) == {"second"} and _owners(pair.rows()) == {"first"}
    return pair, backup, empty


def _changed(rows: list[tuple], action: str) -> int:
    return sum((row[5] is not None) == (action == "acknowledge") for row in rows)


def _restore_after_rows(
    monkeypatch: pytest.MonkeyPatch, pair: _Pair, backup: Path, confirmed: int, *, before_next: bool,
) -> tuple[list[tuple], list[tuple]]:
    """Restore once ``confirmed`` rows are changed; the rows just before and just after it.

    ``before_next`` places it inside the next row's change, whose id is
    already read; otherwise it lands before anything more is read.
    """

    change = runtime_module.change_inventory_visibility
    calls: list[object] = []
    replaced: list[tuple] = []
    restored: list[tuple] = []

    def restore() -> None:
        replaced.extend(pair.rows())
        pair.restore_elsewhere(backup)
        restored.extend(pair.rows())

    def changing(*args, **kwargs):
        if before_next and len(calls) == confirmed:
            restore()
        calls.append(args)
        result = change(*args, **kwargs)
        if not before_next and len(calls) == confirmed:
            restore()
        return result

    monkeypatch.setattr(runtime_module, "change_inventory_visibility", changing)
    return replaced, restored


def _expected(pair: _Pair, action: str, confirmed: int) -> str:
    title, done, participle = _WORDS[action]
    counted = (
        f"{done} {confirmed} missing row(s) before that, in the ledger that was replaced; "
        f"nothing was {participle} in the ledger there is now.\n"
        if confirmed else f"Nothing was {participle}.\n"
    )
    return (
        f"{title} stopped: The ledger was replaced (restored or reset) while this command "
        "ran, so location 1 may be another folder now.\n"
        f"{counted}"
        "Run namisync locations to find the folder's id, then run this command again with it.\n"
        "These databases were selected with --database "
    )


@pytest.mark.parametrize("action", _ACTIONS)
@pytest.mark.parametrize("confirmed", (0, 1))
def test_a_missing_change_never_reaches_a_row_of_the_restored_ledger(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, action: str, confirmed: int,
) -> None:
    """The restore lands after the row ids are read and ``confirmed`` of three are changed."""

    pair, backup, _empty = _missing_rows(tmp_path, action)
    replaced, restored = _restore_after_rows(monkeypatch, pair, backup, confirmed, before_next=True)

    code, output, errors = pair.cli("missing", action, "--location-id", 1, "--all")

    # Exit 3 says that nothing was changed.
    assert code == (EXIT_FAILED if confirmed else EXIT_REFUSED), (output, errors)
    assert output == ""
    assert errors.startswith(_expected(pair, action, confirmed)), errors
    assert _changed(replaced, action) == confirmed
    assert _owners(restored) == {"second"} and pair.rows() == restored
    assert _changed(restored, action) == 0


@pytest.mark.parametrize("action", _ACTIONS)
def test_a_missing_change_cut_short_reports_what_it_changed_as_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, action: str,
) -> None:
    pair, backup, _empty = _missing_rows(tmp_path, action)
    _restore_after_rows(monkeypatch, pair, backup, 2, before_next=True)

    code, output, _errors = pair.cli("missing", action, "--location-id", 1, "--all", "--json")

    result = json.loads(output)
    assert (code, result["reason"], result["reason_detail"]) == (
        EXIT_FAILED, "could-not-finish", "ledger-replaced")
    assert result["visibility"] == {
        "action": action, "location_id": 1, "rows": 2, "applied": 2, "noop": 0, "stale": 0,
        "conflict": 0}


@pytest.mark.parametrize("held", (True, False), ids=("id-reused", "id-unknown"))
def test_a_missing_change_never_takes_a_later_page_from_the_restored_ledger(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, held: bool,
) -> None:
    """Between pages; a restored ledger with no such rows is not the end of the scope."""

    pair, backup, empty = _missing_rows(tmp_path, "acknowledge")
    monkeypatch.setattr(runtime_module, "_MISSING_VISIBILITY_PAGE_ROWS", 1)
    _replaced, restored = _restore_after_rows(
        monkeypatch, pair, backup if held else empty, 1, before_next=False)

    code, output, errors = pair.cli("missing", "acknowledge", "--location-id", 1, "--all")

    assert code == EXIT_FAILED, (output, errors)
    assert errors.startswith(_expected(pair, "acknowledge", 1)), errors
    assert len(restored) == (3 if held else 0) and pair.rows() == restored


@pytest.mark.parametrize("action", _ACTIONS)
def test_a_missing_change_never_leaves_the_ledger_its_scope_was_checked_in(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, action: str,
) -> None:
    """The restore lands between the scope's check and the first page of its rows."""

    pair, backup, _empty = _missing_rows(tmp_path, action)
    _then(monkeypatch, LocalWorkflowRuntime, "missing_row_scope",
          lambda: pair.restore_elsewhere(backup))

    code, output, errors = pair.cli(
        "missing", action, "--location-id", 1, *(part for leaf in _LEAVES for part in ("--path", leaf)))

    assert code == EXIT_REFUSED, (output, errors)
    assert errors.startswith(_expected(pair, action, 0)), errors
    assert _owners(pair.rows()) == {"second"} and _changed(pair.rows(), action) == 0


@pytest.mark.parametrize("action", _ACTIONS)
def test_a_missing_change_stopped_by_a_running_restore_says_the_id_may_move(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, action: str,
) -> None:
    """The restore still holds the ledger, so it is unchanged when the command ends.

    Once the restore finishes, the same command would change another folder's rows.
    """

    pair, backup, _empty = _missing_rows(tmp_path, action)
    change = runtime_module.change_inventory_visibility
    calls: list[object] = []
    children: list[Child] = []

    def changing(*args, **kwargs):
        if len(calls) == 1:
            children.append(Child(
                RESTORE, str(pair.ledger), str(pair.history), "ledger", str(backup),
                "image-written", "1"))
            assert [children[0].read(), children[0].read()] == ["ready", "stopped"]
        calls.append(args)
        return change(*args, **kwargs)

    monkeypatch.setattr(runtime_module, "change_inventory_visibility", changing)
    try:
        code, output, errors = pair.cli("missing", action, "--location-id", 1, "--all")
    finally:
        for child in children:
            child.kill()

    assert (code, output) == (EXIT_FAILED, ""), (output, errors)
    assert "Could not finish: Database maintenance is in progress" in errors
    assert (
        "Some rows may have changed before it stopped. If the ledger was restored "
        "meanwhile, location 1 may be another folder now; check namisync locations first. "
        "Then run namisync missing list --location-id 1 (with --acknowledged for "
        "acknowledged rows) to see them, and run this command again.\n"
        "These databases were selected with --database "
    ) in errors, errors
    assert _owners(pair.rows()) == {"first"} and _changed(pair.rows(), action) == 1


@pytest.mark.parametrize("action", _ACTIONS)
def test_a_missing_change_applies_when_nothing_is_restored(tmp_path: Path, action: str) -> None:
    pair, _backup, _empty = _missing_rows(tmp_path, action)

    code, output, errors = pair.cli("missing", action, "--location-id", 1, "--all")

    assert (code, output, errors) == (
        EXIT_SUCCESS, f"{_WORDS[action][1]} 3 of 3 missing row(s) in location 1.\n", "")
    assert _changed(pair.rows(), action) == 3
