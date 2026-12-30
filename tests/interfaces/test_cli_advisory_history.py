"""M2-B3a O7: forget and purge need the ledger alone; History only advises.

Each broken History is a real file state met by the real commands, and is left
exactly as it was found.
"""

from __future__ import annotations

import io
import os
import shutil
import sqlite3
import stat
import _winapi
from contextlib import closing
from pathlib import Path
from typing import Callable

import pytest

from namisync.db.claims import acquire_database_claim
from namisync.db.schema import LEDGER_SCHEMA_VERSION, initialize_history, initialize_ledger
from namisync.interfaces.cli import (
    EXIT_DEGRADED,
    EXIT_FAILED,
    EXIT_REFUSED,
    EXIT_SUCCESS,
    EXIT_USAGE,
)
from namisync.interfaces.service import NamiSyncService

from tests.interfaces._location_cli import (
    _cli, _json, _texts, run_printed_command, seed_acknowledged_location,
)
from _released_fixture import copy_released_pair


KINDS = ("forget", "purge")
CHECK = "Run namisync check to see what History needs before the next run."


@pytest.fixture(autouse=True)
def _no_default_pair(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # A command that missed --database must not reach the user's own files.
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))


def _pair(tmp_path: Path) -> tuple[Path, Path, tuple[str, ...]]:
    """A pair in two folders, with one location holding an acknowledged-missing row."""

    (tmp_path / "l").mkdir()
    (tmp_path / "h").mkdir()
    ledger, history = tmp_path / "l" / "ledger.db", tmp_path / "h" / "history.db"
    initialize_ledger(ledger)
    initialize_history(history)
    seed_acknowledged_location(ledger)
    return ledger, history, (
        "--database", str(ledger), "--history-database", str(history), "--location-id", "1")


@pytest.mark.parametrize("kind", KINDS)
def test_review_warns_but_only_commit_checks_saved_work(tmp_path, monkeypatch, kind):
    ledger, _, selected = _pair(tmp_path)
    checked = []

    def blocked(main, claim, *, location):
        assert main == ledger and claim.held and claim.exclusive
        checked.append(location[1])
        return True

    monkeypatch.setattr("namisync.workflows.runtime.saved_work_blocks", blocked)
    code, review = _json(kind, *selected, "--review-only")
    assert code == EXIT_SUCCESS and not checked
    assert "Unfinished saved work using this location can block commit." in _texts(review)
    code, refused = _json(kind, *selected, "--commit", review["review"]["token"])
    assert code == EXIT_REFUSED and checked == ["photos"]
    assert "Saved work uses location 1" in _texts(refused)
    assert _counts(ledger) == (1, 1)


def _counts(ledger: Path) -> tuple[int, int]:
    with closing(sqlite3.connect(ledger)) as c:
        return tuple(c.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                     for table in ("locations", "inventory"))


def _files(folder: Path) -> dict[str, bytes | None]:
    return {path.name: path.read_bytes() if path.is_file() else None for path in folder.iterdir()}


def _missing(history: Path) -> None:
    for path in history.parent.iterdir():
        path.unlink()


def _garbage(history: Path) -> None:
    _missing(history)
    history.write_bytes(b"not a database" * 500)


def _empty(history: Path) -> None:
    _missing(history)
    history.write_bytes(b"")


def _foreign(history: Path) -> None:
    _missing(history)
    with closing(sqlite3.connect(history)) as c, c:
        c.execute("CREATE TABLE mine (x)")
        c.execute("INSERT INTO mine VALUES ('kept')")


def _a_ledger(history: Path) -> None:
    _missing(history)
    initialize_ledger(history)


def _newer(history: Path) -> None:
    with closing(sqlite3.connect(history)) as c:
        with c:
            c.execute("UPDATE schema_metadata SET value = '99' WHERE key = 'schema_version'")
        c.execute("PRAGMA wal_checkpoint(TRUNCATE)")


def _read_only(history: Path) -> None:
    os.chmod(history, stat.S_IREAD)


def _a_folder(history: Path) -> None:
    _missing(history)
    history.mkdir()


def _leftovers(history: Path) -> None:
    _missing(history)
    Path(f"{history}-wal").write_bytes(b"left")


def _claim_read_only(history: Path) -> None:
    with acquire_database_claim(history, exclusive=True):
        pass
    os.chmod(f"{history}.claim", stat.S_IREAD)


WRITABLE = ("Close any program holding {}. If it still cannot be written, "
            "check its read-only attribute and permissions.")
# Each state, why History cannot record, and what to do about exactly that.
BROKEN: dict[str, tuple[Callable[[Path], None], str, str]] = {
    "missing": (_missing, "History does not exist",
                "Check History's path if it should be there; otherwise start NamiSync, or run a "
                "sync or namisync inventory ROOT, once to create a new one."),
    "garbage": (_garbage, "History is damaged or is not a database", CHECK),
    "empty": (_empty, "History's file is not a History database this NamiSync can use", CHECK),
    "foreign": (_foreign, "History's file is not a History database this NamiSync can use", CHECK),
    "ledger": (_a_ledger, "History's path holds a ledger database", CHECK),
    "newer": (_newer, "History was written by a newer version of NamiSync", CHECK),
    "folder": (_a_folder, "what is at History's path is not a file", CHECK),
    "leftovers": (_leftovers, "History is missing, but files beside it may hold its records", CHECK),
    "read-only": (_read_only, "NamiSync cannot write to History's file history.db (PermissionError)",
                  WRITABLE.format("history.db")),
    "claim-read-only": (
        _claim_read_only,
        "NamiSync cannot write to History's file history.db.claim (PermissionError)",
        WRITABLE.format("history.db.claim")),
}


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("state", BROKEN)
def test_a_broken_history_warns_and_the_action_proceeds(
    tmp_path: Path, kind: str, state: str,
) -> None:
    ledger, history, selected = _pair(tmp_path)
    broken, problem, direction = BROKEN[state]
    broken(history)
    before = _files(history.parent)

    code, review, errors = _cli(kind, *selected, stdin=io.StringIO(f"{kind}\n"))

    assert code == EXIT_DEGRADED, (review, errors)
    warning = (f"  Warning: History cannot record this {kind} now ({problem}); it still proceeds if "
               "you confirm, and History will not list it.")
    assert review.splitlines().count(warning) == 1, review
    assert "History did not record it." in review
    assert errors.splitlines()[:2] == [
        f"History could not record this {kind} ({problem}).",
        f"The {kind} stands. {direction}",
    ]
    assert "Add the same options to any NamiSync command above." in errors
    assert _counts(ledger) == ((0, 0) if kind == "forget" else (1, 0))
    # Nothing is created for History, and whatever is there is byte-identical.
    assert _files(history.parent) == before
    for path in history.parent.iterdir():
        os.chmod(path, stat.S_IREAD | stat.S_IWRITE)


@pytest.mark.parametrize("state", ["missing", "garbage", "read-only"])
def test_the_json_commit_says_the_same_and_keeps_the_exit(tmp_path: Path, state: str) -> None:
    ledger, history, selected = _pair(tmp_path)
    broken, problem, direction = BROKEN[state]
    broken(history)
    code, reviewed = _json("forget", *selected, "--review-only")
    assert (code, reviewed["review"]["history_problem"]) == (EXIT_SUCCESS, problem)
    code, forgot = _json("forget", *selected, "--commit", reviewed["review"]["token"])
    assert (code, forgot["reason"], forgot["reason_detail"]) == (
        EXIT_DEGRADED, "history-degraded", "not-recorded")
    assert {key: forgot["forget"][key] for key in (
        "history", "history_run", "history_problem", "history_direction")} == {
        "history": "not-recorded", "history_run": None, "history_problem": problem,
        "history_direction": direction}
    assert _counts(ledger) == (0, 0)
    if history.exists():
        os.chmod(history, stat.S_IREAD | stat.S_IWRITE)


def test_a_history_held_in_maintenance_warns_and_needs_no_repair(tmp_path: Path) -> None:
    ledger, history, selected = _pair(tmp_path)
    with acquire_database_claim(history, exclusive=True):
        code, review, errors = _cli("purge", *selected, stdin=io.StringIO("purge\n"))
    assert code == EXIT_DEGRADED, (review, errors)
    assert "cannot record this purge now (database maintenance holds History)" in review
    assert "The purge stands. Nothing needs repair: History can record again once that work ends." in errors
    assert "namisync check" not in errors.replace("any NamiSync command", "")
    assert _counts(ledger) == (1, 0)


def test_the_check_direction_is_given_only_where_check_finds_something(tmp_path: Path) -> None:
    for state, (broken, _problem, direction) in BROKEN.items():
        root = tmp_path / state
        root.mkdir()
        _ledger, history, selected = _pair(root)
        broken(history)
        code, checked = _json("check", *selected[:4])
        if direction == CHECK:
            assert code != EXIT_SUCCESS, (state, _texts(checked))
        elif state == "read-only":
            # The case that misled: check reads a read-only History and finds it ok.
            assert code == EXIT_SUCCESS, _texts(checked)
        for path in history.parent.iterdir():
            os.chmod(path, stat.S_IREAD | stat.S_IWRITE)


@pytest.mark.parametrize("kind", KINDS)
def test_a_history_path_naming_the_ledger_is_still_a_configuration_error(
    tmp_path: Path, kind: str,
) -> None:
    ledger, _history, _selected = _pair(tmp_path)
    before = _counts(ledger)
    code, refused = _json(kind, "--location-id", "1", "--database", str(ledger),
                          "--history-database", str(ledger), "--review-only")
    assert (code, refused["reason"]) == (EXIT_USAGE, "configuration")
    assert _counts(ledger) == before


def _ledger_garbage(ledger: Path) -> None:
    for suffix in ("-wal", "-shm"):
        Path(f"{ledger}{suffix}").unlink(missing_ok=True)
    ledger.write_bytes(b"not a database" * 500)


def _ledger_newer(ledger: Path) -> None:
    _newer(ledger)


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("history_broken", [False, True])
@pytest.mark.parametrize("damage", [_ledger_garbage, _ledger_newer])
def test_a_ledger_that_cannot_be_used_is_refused_whatever_history_is(
    tmp_path: Path, kind: str, history_broken: bool, damage: Callable[[Path], None],
) -> None:
    ledger, history, selected = _pair(tmp_path)
    damage(ledger)
    if history_broken:
        _garbage(history)
    before = _files(ledger.parent), _files(history.parent)
    code, refused = _json(kind, *selected, "--review-only")
    assert (code, refused["reason"]) == (EXIT_REFUSED, "database-pair-refused"), _texts(refused)
    assert (_files(ledger.parent), _files(history.parent)) == before


def test_a_ledger_in_maintenance_is_refused_beside_a_broken_history(tmp_path: Path) -> None:
    ledger, history, selected = _pair(tmp_path)
    _garbage(history)
    with acquire_database_claim(ledger, exclusive=True):
        code, refused = _json("forget", *selected, "--review-only")
    assert (code, refused["reason"], refused["reason_detail"]) == (
        EXIT_REFUSED, "database-pair-refused", "database-in-use")


def _version(database: Path) -> str:
    with closing(sqlite3.connect(database)) as c:
        return c.execute("SELECT value FROM schema_metadata WHERE key = 'schema_version'").fetchone()[0]


def test_an_older_pair_is_still_updated_together(tmp_path: Path) -> None:
    ledger, history = copy_released_pair(tmp_path / "data")
    code, reviewed = _json("forget", "--location-id", "1", "--review-only", "--database", str(ledger),
                           "--history-database", str(history))
    assert code == EXIT_SUCCESS, reviewed
    assert [database["role"] for database in reviewed["databases"]["migrated"]] == ["ledger", "history"]
    assert reviewed["review"]["history_problem"] is None


IN_USE = (
    "Database {} is in use by NamiSync work in this or another process. Wait for running tasks "
    "to finish, close other NamiSync windows and commands, then retry."
)
# An older ledger whose update cannot run: the reason and its one direction.
OLDER_REFUSED = {
    "ledger-held": ("database-in-use", IN_USE),
    "history-held": ("database-in-use", IN_USE),
    "ledger-open": ("database-in-use", (
        "Database {} is open in another NamiSync process, possibly an earlier version, so it "
        "cannot be updated now. Close every other NamiSync window and command, then start this "
        "again.")),
    "ledger-read-only": ("migration-unavailable", (
        "Database files could not be safely read. Check access permissions and the database files "
        "and sidecars; preserve them for inspection before retrying. (OperationalError: disk I/O "
        "error)")),
    "history-damaged": ("database-damaged", (
        "The history database is corrupt or is not a SQLite database. Close every NamiSync "
        "process. Keep both database files and all of their sidecars for inspection. Run namisync "
        "check to see which database is affected. With a backup made by namisync backup, namisync "
        "restore history <backup file> replaces it and keeps the damaged files beside it.")),
    "history-missing": ("history-missing", (
        "The history database is missing. A --location-id command does not create it, because no "
        "root is given to check its path against. Run a sync or namisync inventory ROOT, or start "
        "NamiSync, once to create it, then try again. Nothing was changed.")),
}


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("state", OLDER_REFUSED)
def test_an_older_ledger_that_cannot_be_updated_is_refused_for_its_own_reason(
    tmp_path: Path, kind: str, state: str,
) -> None:
    ledger, history = copy_released_pair(tmp_path / "data")
    role, _, problem = state.partition("-")
    named = ledger if role == "ledger" else history
    if problem in ("damaged", "missing"):
        for suffix in ("", "-wal", "-shm"):
            Path(f"{history}{suffix}").unlink()
    if problem == "damaged":
        history.write_bytes(b"not a database" * 500)
    before = ledger.read_bytes()
    held = None
    if problem == "held":
        held = acquire_database_claim(named, exclusive=False)
    elif problem == "open":
        held = open(named, "rb")  # as an older window: it takes no claim
    elif problem == "read-only":
        os.chmod(named, stat.S_IREAD)
    try:
        code, output, errors = _cli(
            kind, "--location-id", "1", "--database", str(ledger), "--history-database", str(history))
    finally:
        os.chmod(ledger, stat.S_IREAD | stat.S_IWRITE)
        if held is not None:
            held.release() if problem == "held" else held.close()
    reason, direction = OLDER_REFUSED[state]
    # Nothing is added: what else is printed only repeats the paths selected.
    assert (code, output, errors.splitlines()) == (EXIT_REFUSED, "", [
        f"Database pair refused: {reason}.",
        direction.format(named),
        f"These databases were selected with --database '{ledger}' --history-database '{history}'. "
        "Add the same options to any NamiSync command above.",
    ])
    assert ledger.read_bytes() == before


def test_a_history_only_the_user_can_update_warns_beside_a_current_ledger(tmp_path: Path) -> None:
    # A History an earlier version wrote, held open by another program, so the
    # pair's update cannot run: the current ledger is still usable.
    ledger, history, selected = _pair(tmp_path)
    _missing(history)
    _released, old = copy_released_pair(tmp_path / "old")
    for suffix in ("", "-wal", "-shm"):
        shutil.copyfile(f"{old}{suffix}", f"{history}{suffix}")
    with open(history, "rb"):  # shares no delete, as an open SQLite connection
        code, forgot, errors = _cli("forget", *selected, stdin=io.StringIO("forget\n"))
    assert code == EXIT_DEGRADED, (forgot, errors)
    assert "cannot record this forget now (History was written by an earlier version of NamiSync)" in forgot
    assert _counts(ledger) == (0, 0)
    assert _version(ledger) == str(LEDGER_SCHEMA_VERSION)


def test_an_unknown_location_is_directed_to_the_locations_list(tmp_path: Path) -> None:
    _ledger, _history, selected = _pair(tmp_path)
    expected = (
        "Unknown location: 77. The ledger holds no location with this id.\n"
        "Check --location-id and --database: namisync locations lists every location the ledger "
        "holds, with its id.\n"
    )
    databases = selected[:4]
    for command in (*KINDS, "inventory", "baseline", "verify"):
        options = ("--review-only",) if command in KINDS else ()
        code, _output, errors = _cli(command, *databases, "--location-id", "77", *options)
        assert (code, errors) == (EXIT_USAGE, expected), command


def test_recent_does_not_deny_the_syncs_a_forget_cleared(tmp_path: Path) -> None:
    source, target = tmp_path / "source", tmp_path / "target"
    source.mkdir()
    target.mkdir()
    (source / "a.txt").write_text("alpha", encoding="utf-8")
    databases = ("--database", str(tmp_path / "ledger.db"), "--history-database", str(tmp_path / "history.db"))
    code, planned = _json("sync", str(source), str(target), "--plan-only", *databases)
    code, synced = _json("sync", str(source), str(target), "--commit", planned["token"], *databases)
    assert code == EXIT_SUCCESS, synced
    run = synced["run"]["run_token"] if "run" in synced else _json("history", *databases)[1]["runs"][0]["run_token"]
    code, forgot, errors = _cli("forget", "--location-id", "2", *databases, stdin=io.StringIO("forget\n"))
    assert code == EXIT_SUCCESS, errors

    code, recent, _errors = _cli("recent", *databases)
    assert (code, recent) == (EXIT_SUCCESS, (
        "No recent locations: the ledger lists no sync between two locations it still holds. Syncs "
        "of a location forgotten since are not listed; namisync locations lists every location the "
        "ledger holds.\n"))
    code, _output, errors = _cli("verify", "--run", run, *databases)
    assert code == EXIT_REFUSED
    assert errors.startswith(
        f"Verify refused: This ledger does not say which location run {run} wrote, so its copies "
        "cannot be found safely. The location may have been forgotten since.\n"
        "Nothing was verified. To verify a whole location, run `namisync verify ROOT`.\n")
    # That direction works: the folder is recorded again and verified.
    code, _output, errors = _cli("inventory", str(target), *databases)
    assert code == EXIT_SUCCESS, errors


def test_an_unshared_history_claim_can_be_retried_after_release(tmp_path: Path) -> None:
    ledger, history, selected = _pair(tmp_path)
    with acquire_database_claim(history, exclusive=True):
        pass
    held = _winapi.CreateFile(
        f"{history}.claim", _winapi.GENERIC_READ, 0, 0, _winapi.OPEN_EXISTING, 0, 0)
    try:
        code, review, errors = _cli("forget", *selected, stdin=io.StringIO("forget\n"))
    finally:
        _winapi.CloseHandle(held)
    assert code == EXIT_DEGRADED and "History did not record it" in review
    assert "Close any program holding history.db.claim" in errors
    with acquire_database_claim(history, exclusive=True):
        pass


def test_another_program_holding_historys_file_is_named(tmp_path: Path) -> None:
    ledger, history, selected = _pair(tmp_path)
    held = _winapi.CreateFile(
        str(history), _winapi.GENERIC_READ, 0, 0, _winapi.OPEN_EXISTING, 0, 0)  # shares nothing
    try:
        code, review, errors = _cli("forget", *selected, stdin=io.StringIO("forget\n"))
    finally:
        _winapi.CloseHandle(held)
    assert code == EXIT_DEGRADED, (review, errors)
    assert "cannot record this forget now (another program holds History's file history.db)" in review
    assert "The forget stands. Close the program that holds history.db before the next run.\n" in errors
    assert _counts(ledger) == (0, 0)


@pytest.mark.parametrize("kind", KINDS)
def test_review_retries_keep_the_selected_databases(tmp_path: Path, kind: str) -> None:
    ledger, history, selected = _pair(tmp_path)
    # The same id names another folder on the default ledger.
    other = tmp_path / "other"
    other.mkdir()
    assert _json("inventory", str(other))[0] == EXIT_SUCCESS
    command = (f"namisync {kind} --location-id 1 --database '{ledger}' "
               f"--history-database '{history}' --review-only")
    for flags, expected in [((), EXIT_USAGE), (("--commit", "bad"), EXIT_USAGE),
                            (("--commit", "0" * 32), EXIT_REFUSED)]:
        code, report = _json(kind, *selected, *flags)
        assert code == expected and command in _texts(report)
        if flags:
            code, _, errors = _cli(kind, *selected, *flags)
            assert code == expected and command in errors
    assert "Photos" in run_printed_command(tmp_path, command)
    assert _counts(ledger) == (1, 1)


@pytest.mark.parametrize("option", ["--database", "--history-database"])
def test_review_retry_keeps_a_single_override_without_inventing_the_other(tmp_path, option):
    path = tmp_path / "Pat's ledger.db"
    code, result = _json("forget", "--location-id", "1", option, str(path))
    assert code == EXIT_USAGE
    quoted = str(path).replace("'", "''")
    assert f"namisync forget --location-id 1 {option} '{quoted}' --review-only" in _texts(result)
    assert not path.exists()


@pytest.mark.parametrize("machine", [False, True])
@pytest.mark.parametrize("kind", KINDS)
def test_an_interrupted_commit_says_how_to_find_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str, machine: bool,
) -> None:
    ledger, history, selected = _pair(tmp_path)
    _code, reviewed = _json(kind, *selected, "--review-only")
    commit = getattr(NamiSyncService, f"commit_{kind}")

    def interrupted(self, *arguments):
        commit(self, *arguments)
        raise KeyboardInterrupt

    monkeypatch.setattr(NamiSyncService, f"commit_{kind}", interrupted)
    arguments = (kind, *selected, "--commit", reviewed["review"]["token"])
    if machine:
        code, ended = _json(*arguments)
        assert (ended["reason"], ended["reason_detail"]) == ("interrupted", None)
        errors = _texts(ended)
    else:
        code, _output, errors = _cli(*arguments)
    assert code == EXIT_FAILED
    assert f"Interrupted before {kind} finished." in errors
    assert (f"namisync {kind} --location-id 1 --database '{ledger}' "
            f"--history-database '{history}' --review-only to see whether") in errors
    assert "unless the delete committed" in errors
    assert _counts(ledger) == ((0, 0) if kind == "forget" else (1, 0))
