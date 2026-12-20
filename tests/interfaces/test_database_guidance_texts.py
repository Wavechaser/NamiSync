"""M2-B23: what each interface says to do after a database problem, word for word.

Written out, so a changed sentence must be changed here too; the command line's
are read by scripts and by users who saved them.
"""

from __future__ import annotations

import io
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

from namisync.core.session import OperationResult, SessionState
from namisync.db.maintenance import DatabaseCheck, DatabaseCheckState
from namisync.db.schema import (
    DatabaseCause, DatabaseFacts, DatabaseRoleMismatch, PeerState, SchemaResetRequired,
)
from namisync.interfaces.cli import _terminal_items
from namisync.interfaces.database_guidance import (
    DesktopGuidance,
    cli_check,
    cli_contract,
    cli_error,
    cli_history,
    cli_refusal,
    desktop_history,
)
from namisync.workflows.database_pair import (
    DatabasePairContract, DatabasePairRefusedError, DatabasePairState,
)
from namisync.workflows.models import HistoryRemedy, HistoryRemedyKind


_LEDGER, _HISTORY = Path(r"D:\N\ledger.db"), Path(r"D:\N\history.db")
_OPTIONS = r"--database 'D:\N\ledger.db' --history-database 'D:\N\history.db'"
_CHECK = f"namisync check {_OPTIONS}"
_HELP = f"namisync restore --help {_OPTIONS}"


@pytest.fixture(autouse=True)
def _no_command_beside_python(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "executable", str(tmp_path / "python.exe"))


# Reason, facts, the command line's text and the desktop's. None where no pair
# contract has the reason, so only the command line words it.
_TEXTS = (
    ("database-damaged", DatabaseFacts("ledger"),
     ("Condition. Close every NamiSync process. Keep both database files and all of their "
      "sidecars for inspection. Run namisync check to see which database is affected. "
      "With a backup made by namisync backup, namisync restore ledger <backup file> "
      "replaces it and keeps the damaged files beside it."),
     ("Condition. Close every NamiSync window and command, and keep both database files "
      "and all of their sidecars for inspection.\n\nTo see what is wrong and how to put a "
      "backup in its place, run this in PowerShell:\n" + _CHECK)),
    ("database-damaged", DatabaseFacts("history", restorable=False),
     ("Condition. Close every NamiSync process. Keep both database files and all of their "
      "sidecars for inspection. Run namisync check to see which database is affected."),
     ("Condition. Close every NamiSync window and command, and keep both database files "
      "and all of their sidecars for inspection.\n\nTo see what is wrong, run this in "
      "PowerShell:\n" + _CHECK)),
    ("ledger-is-backup", DatabaseFacts("ledger"),
     ("Condition. Put back the ledger it replaced, or restore the backup with the command "
      "namisync restore ledger <backup file>, which gives the restored ledger a new "
      "instance."),
     ("Condition. Close every NamiSync window and command, then put back the ledger it "
      "replaced, or restore a backup, which gives the restored ledger a new instance.\n\n"
      "To see what is wrong and how to put a backup in its place, run this in "
      "PowerShell:\n" + _CHECK)),
    ("database-older", DatabaseFacts("history"),
     ("Condition. Start NamiSync, or run a sync or inventory command, once to update it "
      "together with its ledger database, which is created new if it is missing; a backup "
      "of each updated database is kept beside it."),
     None),
    ("database-older", DatabaseFacts("ledger"),
     ("Condition. Start NamiSync, or run a sync or inventory command, once to update it "
      "together with its history database, which is created new if it is missing; a "
      "backup of each updated database is kept beside it."),
     None),
    ("pair-older", DatabaseFacts("ledger"),
     ("Condition. Start NamiSync, or run a sync or inventory command, once to update it; "
      "a backup of each database it updates is kept beside that database."),
     ("Condition. Close every NamiSync window and command, then start NamiSync again the "
      "same way to update it; a backup of each database it updates is kept beside that "
      "database.")),
    ("pair-older", DatabaseFacts("ledger", restoring=True),
     ("Condition. Start NamiSync, or run a sync or inventory command, once to update it, "
      "then restore the ledger if it is still needed."),
     ("Condition. Close every NamiSync window and command, then start NamiSync again the "
      "same way to update it, then restore the ledger if it is still needed.")),
    ("pair-older", DatabaseFacts("ledger", peer=PeerState.OLDER, restoring=True),
     ("Condition. Start NamiSync, or run a sync or inventory command, once to update the "
      "pair, then restore the ledger if it is still needed."),
     ("Condition. Close every NamiSync window and command, then start NamiSync again the "
      "same way to update the pair, then restore the ledger if it is still needed.")),
    ("ledger-missing", DatabaseFacts("ledger"),
     ("Condition. Start NamiSync, or run a sync or inventory command, once to create a "
      "new one; the existing History is kept, and its runs are shown as belonging to an "
      "earlier ledger."),
     ("Condition. Close every NamiSync window and command, then start NamiSync again the "
      "same way to create a new one; the existing History is kept, and its runs are shown "
      "as belonging to an earlier ledger.")),
    ("history-missing", DatabaseFacts("history"),
     ("Condition. Start NamiSync, or run a sync or inventory command, once to create a "
      "new one; the existing ledger is kept."),
     ("Condition. Close every NamiSync window and command, then start NamiSync again the "
      "same way to create a new one; the existing ledger is kept.")),
    ("ledger-missing", DatabaseFacts("ledger", peer=PeerState.OLDER),
     ("Condition. Start NamiSync, or run a sync or inventory command, once to create a "
      "new one; the existing History is kept, and its runs are shown as belonging to an "
      "earlier ledger. The existing History was written by an earlier version of NamiSync "
      "and is updated first; a backup of it is kept beside it."),
     ("Condition. Close every NamiSync window and command, then start NamiSync again the "
      "same way to create a new one; the existing History is kept, and its runs are shown "
      "as belonging to an earlier ledger. The existing History was written by an earlier "
      "version of NamiSync and is updated first; a backup of it is kept beside it.")),
    ("history-missing", DatabaseFacts("history", peer=PeerState.OLDER),
     ("Condition. Start NamiSync, or run a sync or inventory command, once to create a "
      "new one; the existing ledger is kept. The existing ledger was written by an "
      "earlier version of NamiSync and is updated first; a backup of it is kept beside it."),
     ("Condition. Close every NamiSync window and command, then start NamiSync again the "
      "same way to create a new one; the existing ledger is kept. The existing ledger was "
      "written by an earlier version of NamiSync and is updated first; a backup of it is "
      "kept beside it.")),
    ("database-unsupported", DatabaseFacts("ledger"),
     ("Condition. Close every NamiSync process, then archive or delete this database main "
      "file and all of its -wal, -shm, and -journal sidecars before restarting."),
     None),
    ("wrong-role", DatabaseFacts("ledger", cause=DatabaseCause.SWAPPED),
     ("Condition. Check the two database paths (for the command line, --database and "
      "--history-database), then start again."),
     ("Condition. NamiSync keeps its ledger at D:\\N\\ledger.db and its History at "
      "D:\\N\\history.db. Close every NamiSync window and command, put the right file "
      "back at each path, with its own -wal and -shm sidecars if it has any, then start "
      "NamiSync again the same way.")),
    ("wrong-role", DatabaseFacts("ledger"),
     ("Condition. Check the database path (for the command line, --database and "
      "--history-database), then start again."),
     ("Condition. NamiSync keeps its ledger at D:\\N\\ledger.db and its History at "
      "D:\\N\\history.db. Close every NamiSync window and command, put the right file "
      "back at each path, with its own -wal and -shm sidecars if it has any, then start "
      "NamiSync again the same way.")),
    ("history-wrong-role", DatabaseFacts("history", cause=DatabaseCause.SWAPPED, restoring=True),
     ("Condition. Check them (for the command line, --database and --history-database), "
      "then restore again."),
     ("Condition. NamiSync keeps its ledger at D:\\N\\ledger.db and its History at "
      "D:\\N\\history.db. Close every NamiSync window and command, put the right file "
      "back at each path, with its own -wal and -shm sidecars if it has any, then start "
      "NamiSync again the same way and restore again.")),
    ("target-wrong-role", DatabaseFacts("ledger", cause=DatabaseCause.SWAPPED, restoring=True),
     "Condition. Check them, then restore again.",
     ("Condition. NamiSync keeps its ledger at D:\\N\\ledger.db and its History at "
      "D:\\N\\history.db. Close every NamiSync window and command, put the right file "
      "back at each path, with its own -wal and -shm sidecars if it has any, then start "
      "NamiSync again the same way and restore again.")),
    ("restore-unconfirmed", DatabaseFacts("ledger"),
     ("Condition. It may already be restored or only partly moved; run check before using "
      "NamiSync, and keep every file beside it."),
     ("Condition. It may already be restored or only partly moved. Close every NamiSync "
      "window and command, and keep every file beside it.\n\nTo see what state the "
      "databases are in, run this in PowerShell:\n" + _CHECK)),
    ("restore-unconfirmed", DatabaseFacts("ledger", cause=DatabaseCause.SIDECARS_MOVED),
     "Condition. Run check before using NamiSync, and keep every file beside it.",
     ("Condition. Close every NamiSync window and command, and keep every file beside "
      "it.\n\nTo see what state the databases are in, run this in PowerShell:\n" + _CHECK)),
    ("ledger-contract", DatabaseFacts("ledger", path=_LEDGER, peer_path=_HISTORY),
     ("Close every NamiSync process, then archive or delete the ledger database file "
      "D:\\N\\ledger.db and its -wal, -shm, and -journal sidecars. Keep the history "
      "database D:\\N\\history.db as it is. Then start NamiSync, or run a sync or "
      "inventory command, once to create a new ledger; the existing History is kept, and "
      "its runs are shown as belonging to an earlier ledger. With a backup made by "
      "namisync backup, namisync restore ledger <backup file> replaces the ledger instead "
      "and keeps the unusable files beside it."),
     ("Condition. Close every NamiSync window and command.\n\nTo see what is wrong and "
      "how to put a backup in its place, run this in PowerShell:\n" + _CHECK
      + "\n\nTo start with a new ledger instead, archive or delete the ledger database file "
      "D:\\N\\ledger.db and its -wal, -shm, and -journal sidecars. Keep the history "
      "database D:\\N\\history.db as it is, then start NamiSync again the same way; the "
      "existing History is kept, and its runs are shown as belonging to an earlier ledger.")),
    ("history-contract",
     DatabaseFacts("history", restorable=False, peer=PeerState.OLDER, path=_HISTORY, peer_path=_LEDGER),
     ("Close every NamiSync process, then archive or delete the history database file "
      "D:\\N\\history.db and its -wal, -shm, and -journal sidecars. Keep the ledger "
      "database D:\\N\\ledger.db as it is. Then start NamiSync, or run a sync or "
      "inventory command, once to create a new history; the existing ledger is kept. The "
      "existing ledger was written by an earlier version of NamiSync and is updated "
      "first; a backup of it is kept beside it."),
     ("Condition. Close every NamiSync window and command.\n\nTo see what is wrong, run "
      "this in PowerShell:\n" + _CHECK
      + "\n\nTo start with a new history, archive or delete the history database file "
      "D:\\N\\history.db and its -wal, -shm, and -journal sidecars. Keep the ledger "
      "database D:\\N\\ledger.db as it is, then start NamiSync again the same way; the "
      "existing ledger is kept. The existing ledger was written by an earlier version of "
      "NamiSync and is updated first; a backup of it is kept beside it.")),
    ("ledger-contract",
     DatabaseFacts("ledger", peer=PeerState.UNUSABLE, path=_LEDGER, peer_path=_HISTORY),
     ("Close every NamiSync process, then archive or delete both database main files, the "
      "ledger database D:\\N\\ledger.db and the history database D:\\N\\history.db, and "
      "all of their -wal, -shm, and -journal sidecars together before restarting NamiSync."),
     ("Condition. Close every NamiSync window and command.\n\nTo see what is wrong, run "
      "this in PowerShell:\n" + _CHECK
      + "\n\nIf you have a backup NamiSync made of one of these databases, this shows how "
      "to restore it and changes nothing:\n" + _HELP
      + "\n\nTo start with new databases instead, archive or delete both files and all of "
      "their -wal, -shm, and -journal sidecars together, then start NamiSync again the "
      "same way.")),
    ("ledger-contract",
     DatabaseFacts("ledger", restorable=False, peer=PeerState.UNUSABLE, path=_LEDGER, peer_path=_HISTORY),
     ("Close every NamiSync process, then archive or delete both database main files, the "
      "ledger database D:\\N\\ledger.db and the history database D:\\N\\history.db, and "
      "all of their -wal, -shm, and -journal sidecars together before restarting NamiSync."),
     ("Condition. Close every NamiSync window and command.\n\nTo see what is wrong, run "
      "this in PowerShell:\n" + _CHECK
      + "\n\nTo start with new databases, archive or delete both files and all of their "
      "-wal, -shm, and -journal sidecars together, then start NamiSync again the same way.")),
    ("history-contract",
     DatabaseFacts("history", peer=PeerState.MISSING, path=_HISTORY, peer_path=_LEDGER),
     ("Close every NamiSync process, then archive or delete the history database file "
      "D:\\N\\history.db and its -wal, -shm, and -journal sidecars before restarting "
      "NamiSync. The ledger database is missing at D:\\N\\ledger.db; if it should be "
      "there, check that path first."),
     ("Condition. Close every NamiSync window and command. If the missing database should "
      "be there, check its path first.\n\nTo see what is wrong, run this in PowerShell:\n"
      + _CHECK
      + "\n\nIf you have a backup NamiSync made of this database, this shows how to restore "
      "it and changes nothing:\n" + _HELP
      + "\n\nTo start with new databases instead, archive or delete the history database "
      "file D:\\N\\history.db and its -wal, -shm, and -journal sidecars, then start "
      "NamiSync again the same way.")),
    ("history-contract",
     DatabaseFacts("history", restorable=False, peer=PeerState.MISSING, path=_HISTORY, peer_path=_LEDGER),
     ("Close every NamiSync process, then archive or delete the history database file "
      "D:\\N\\history.db and its -wal, -shm, and -journal sidecars before restarting "
      "NamiSync. The ledger database is missing at D:\\N\\ledger.db; if it should be "
      "there, check that path first."),
     ("Condition. Close every NamiSync window and command. If the missing database should "
      "be there, check its path first.\n\nTo see what is wrong, run this in PowerShell:\n"
      + _CHECK
      + "\n\nTo start with new databases, archive or delete the history database file "
      "D:\\N\\history.db and its -wal, -shm, and -journal sidecars, then start NamiSync "
      "again the same way.")),
    ("backup-failed", DatabaseFacts("ledger"),
     "Condition.",
     "Condition."),
    ("backup-failed", DatabaseFacts("ledger", restoring=True),
     "Condition. The ledger database was not restored.",
     "Condition. The ledger database was not restored."),
    ("backup-failed", DatabaseFacts("history", cause=DatabaseCause.FOREIGN_KEYS),
     ("Condition. Run namisync check to list the violations. With an earlier backup made "
      "by namisync backup, namisync restore history <backup file> replaces it and keeps "
      "these files beside it."),
     ("Condition. Close every NamiSync window and command.\n\nTo see what is wrong and "
      "how to put a backup in its place, run this in PowerShell:\n" + _CHECK)),
    ("backup-failed", DatabaseFacts("history", cause=DatabaseCause.DAMAGED, restoring=True),
     ("Condition. Run namisync check to see which database is affected. With an earlier "
      "backup made by namisync backup, namisync restore history <backup file> replaces it "
      "and keeps the damaged files beside it. The history database was not restored."),
     ("Condition. The history database was not restored. Close every NamiSync window and "
      "command.\n\nTo see what is wrong and how to put a backup in its place, run this in "
      "PowerShell:\n" + _CHECK)),
    ("backup-failed", DatabaseFacts("ledger", cause=DatabaseCause.UPDATE_UNWRITTEN),
     ("Condition. Check write access to that folder and its free space (updating needs a "
      "little more than the database's size beside it), then start NamiSync again."),
     ("Condition. Check write access to that folder and its free space (updating needs a "
      "little more than the database's size beside it), then start NamiSync again the "
      "same way.")),
    ("backup-failed",
     DatabaseFacts("ledger", restorable=False, cause=DatabaseCause.UPDATE_UNWRITTEN),
     ("Condition. Check write access to that folder and its free space (updating needs "
      "roughly three times the database's size beside it), then start NamiSync again."),
     ("Condition. Check write access to that folder and its free space (updating needs "
      "roughly three times the database's size beside it), then start NamiSync again the "
      "same way.")),
    ("migration-failed", DatabaseFacts("ledger"),
     ("Condition. Close every other NamiSync window and command, then start NamiSync "
      "again; if this repeats, keep both files for inspection."),
     ("Condition. Close every other NamiSync window and command, then start NamiSync "
      "again the same way; if this repeats, keep both files for inspection.")),
    ("backup-older", DatabaseFacts("ledger"),
     "Condition. Choose a later backup, such as one made by namisync backup.",
     "Condition. Choose a later backup, one NamiSync made itself."),
)


@pytest.mark.parametrize(("reason", "facts", "cli", "desktop"), _TEXTS)
def test_each_database_problem_is_worded_exactly(
    reason: str, facts: DatabaseFacts, cli: str, desktop: str | None,
) -> None:
    contract = DatabasePairContract(DatabasePairState.REFUSED, reason, facts, "Condition.")
    assert cli_refusal(contract) == cli
    assert cli_contract(contract) == {
        "state": "refused", "reason": reason, "guidance": cli,
        "reset_direction": cli if reason.endswith("-contract") else None,
    }
    assert str(cli_error(DatabasePairRefusedError(contract))) == (
        f"database pair refused ({reason}). {cli}"
    )
    if desktop is not None:
        assert DesktopGuidance(_LEDGER, _HISTORY).refusal(contract) == desktop


_CLOSE = "Close every NamiSync window and command"
_SEE = "\n\nTo see what is wrong, run this in PowerShell:\n" + _CHECK
_PUT_BACK = (
    "\n\nTo see what is wrong and how to put a backup in its place, run this in "
    "PowerShell:\n" + _CHECK
)
_UPDATE = f"{_CLOSE}, then start NamiSync again the same way to update it."
_KEEP = f"{_CLOSE}, and keep its files."


def _reset(**facts) -> DatabasePairContract:
    return DatabasePairContract(
        DatabasePairState.REFUSED, "ledger-contract", DatabaseFacts("ledger", **facts), "Condition.",
    )


# What an open window's check found, the pair's contract and the desktop's text.
_FINDINGS = (
    ("ok", {}, None, None),
    ("damaged", {"problems": ("x",)}, None, _KEEP + _PUT_BACK),
    ("damaged", {"problems": ("x",), "released": True}, None, _KEEP + _SEE),
    ("foreign-key-violations", {"problems": ("x",)}, None, _KEEP + _PUT_BACK),
    ("is-backup", {}, None, _KEEP + _PUT_BACK),
    ("missing", {}, None, f"{_CLOSE}." + _PUT_BACK),
    ("missing", {"problems": ("x",)}, None, _KEEP + _SEE),
    ("older", {}, None, _UPDATE),
    ("older", {"problems": ("x",)}, None, _KEEP + _PUT_BACK),
    ("older", {"problems": ("x",), "released": True}, None, _KEEP + _SEE),
    ("unsupported", {"problems": ("x",)}, _reset(), _KEEP + _PUT_BACK),
    ("unsupported", {"problems": ("x",)}, _reset(restorable=False), _KEEP + _SEE),
    ("unsupported", {"problems": ("x",)}, _reset(peer=PeerState.UNUSABLE), _KEEP + _SEE),
    ("unsupported", {"problems": ("x",)}, None, _KEEP + _SEE),
    ("newer", {}, None,
     f"{_CLOSE}, then use the newer version of NamiSync, which can open it."),
    ("wrong-role", {"facts": DatabaseFacts("ledger", cause=DatabaseCause.SWAPPED)}, None,
     ("NamiSync keeps its ledger at D:\\N\\ledger.db and its History at D:\\N\\history.db. "
      f"{_CLOSE}, put the right file back at each path, with its own -wal and -shm sidecars "
      "if it has any, then start NamiSync again the same way.")),
    ("unavailable", {"problems": ("x",)}, None,
     "Close any other program that uses it and check access to its file, then check again."),
)


@pytest.mark.parametrize(("state", "more", "contract", "text"), _FINDINGS)
def test_each_finding_of_a_window_s_check_is_worded_exactly(
    state: str, more: dict, contract: DatabasePairContract | None, text: str | None,
) -> None:
    check = DatabaseCheck("ledger", DatabaseCheckState(state), **more)
    guidance = DesktopGuidance(_LEDGER, _HISTORY)
    if contract is None:
        contract = DatabasePairContract(DatabasePairState.REFUSED, "database-damaged")
    assert guidance.finding(check, contract) == text
    # A page shows each line as it is, a command on one of its own.
    assert guidance.lines(text) == tuple(
        (line == _CHECK, line) for line in (text or "").split("\n") if line
    )


def test_every_state_a_check_can_find_has_a_text() -> None:
    assert {state for state, *_ in _FINDINGS} == {str(state) for state in DatabaseCheckState}


# Remedy, the command line's text and the desktop's.
_HISTORY_TEXTS = (
    ("wait",
     "Nothing needs repair: History can record again once that work ends.",
     "Nothing needs repair: History can record again once that work ends."),
    ("check",
     "Run namisync check to see what History needs before the next run.",
     ("Close NamiSync and start NamiSync again the same way: it checks its databases as "
      "it starts and, if it cannot use one, says what to do.")),
    ("create",
     ("Check History's path if it should be there; otherwise start NamiSync, or run a "
      "sync or namisync inventory ROOT, once to create a new one."),
     ("Check History's path if it should be there; otherwise close NamiSync and start "
      "NamiSync again the same way to create a new one.")),
    ("update",
     ("Close other NamiSync windows and commands, then start NamiSync, or run a sync or "
      "namisync inventory ROOT, once to update it."),
     ("Close every NamiSync window and command, then start NamiSync again the same way to "
      "update it.")),
    ("allow-folder",
     ("Correct the permissions of History's folder so NamiSync can create files in it "
      "before the next run."),
     ("Correct the permissions of History's folder so NamiSync can create files in it "
      "before the next run.")),
    ("allow-file",
     ("Make history.db writable before the next run: clear its read-only attribute, or "
      "correct its permissions."),
     ("Make history.db writable before the next run: clear its read-only attribute, or "
      "correct its permissions.")),
    ("release-file",
     "Close the program that holds history.db before the next run.",
     "Close the program that holds history.db before the next run."),
    ("free",
     ("Another program may have held History, or its disk may be full: close other "
      "programs that use it and check the disk's free space before the next run."),
     ("Another program may have held History, or its disk may be full: close other "
      "programs that use it and check the disk's free space before the next run.")),
)


def test_each_history_remedy_is_worded_exactly() -> None:
    assert [kind for kind, *_ in _HISTORY_TEXTS] == list(HistoryRemedyKind)
    for kind, cli, desktop in _HISTORY_TEXTS:
        remedy = HistoryRemedy(HistoryRemedyKind(kind), "history.db")
        assert (cli_history(remedy), desktop_history(remedy)) == (cli, desktop)
    assert (cli_history(None), desktop_history(None)) == (None, None)


def test_a_command_beside_the_program_is_named_by_its_file(tmp_path: Path) -> None:
    (tmp_path / "namisync.exe").touch()
    contract = DatabasePairContract(
        DatabasePairState.REFUSED, "database-damaged", DatabaseFacts("ledger"), "Condition.",
    )
    assert DesktopGuidance(_LEDGER, _HISTORY).refusal(contract).endswith(
        f"run this in PowerShell:\n& '{tmp_path / 'namisync.exe'}' check {_OPTIONS}\n"
        "In any command it shows, type the & and the quoted program from that line in "
        "place of the word namisync."
    )


_SWAPPED = DatabaseFacts("ledger", cause=DatabaseCause.SWAPPED)
_SWAPPED_STEP = (
    "Check the two database paths (for the command line, --database and "
    "--history-database), then start again."
)


def test_a_check_s_refusal_ends_with_its_next_step() -> None:
    swapped = DatabaseCheck("ledger", DatabaseCheckState.WRONG_ROLE, ("Swapped.",), False, _SWAPPED)
    assert cli_check(swapped) == {
        "role": "ledger", "state": "wrong-role", "released": False,
        "problems": (f"Swapped. {_SWAPPED_STEP}",),
    }
    unsupported = DatabaseCheck("ledger", DatabaseCheckState.UNSUPPORTED, ("Found.",))
    assert cli_check(unsupported)["problems"] == ("Found.",)


@pytest.mark.parametrize(("error", "text"), (
    (DatabaseRoleMismatch("Swapped.", facts=_SWAPPED), f"Swapped. {_SWAPPED_STEP}"),
    (SchemaResetRequired("Found.", facts=DatabaseFacts("history")), (
        "Found. Close every NamiSync process, then archive or delete this database main "
        "file and all of its -wal, -shm, and -journal sidecars before restarting."
    )),
))
def test_terminal_detail_that_history_refuses_says_the_next_step(
    error: Exception, text: str,
) -> None:
    class Service:
        def get_history_summary(self, _token: str):
            raise error

    errors = io.StringIO()
    record = SimpleNamespace(result=OperationResult(SessionState.COMPLETED))
    assert _terminal_items(Service(), "run", record, ["live"], errors) == ("live",)
    assert errors.getvalue().endswith(f"live items only: {type(error).__name__}: {text}\n")
