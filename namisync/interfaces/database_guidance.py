"""The next step after a database or History problem, worded once for each interface.

The layers below state a condition and carry typed facts (``DatabaseFacts``,
``HistoryRemedy``) with its reason code; none names a ``namisync`` command or
tells the user to start NamiSync, because neither is right in every interface.
``cli_*`` word the command line's directions, which name its commands bare: the
command repeats its own database options below them. ``DesktopGuidance`` and
``desktop_history`` word the desktop's, where a command names both databases
and runs as it is pasted.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import sys

from namisync.interfaces.powershell import powershell_quoted


SETTINGS_UNAVAILABLE = (
    "settings.json beside the ledger database cannot be used. Correct it, or "
    "move it aside to use the default settings; NamiSync writes it again only "
    "when settings are saved."
)


# What becomes of the other database once a missing one is created.
_KEPT_BESIDE_NEW = {
    "ledger": (
        "the existing History is kept, and its runs are shown as belonging to an "
        "earlier ledger."
    ),
    "history": "the existing ledger is kept.",
}
_OLDER = ("ledger-older", "history-older", "pair-older")
_MISSING = ("ledger-missing", "history-missing")
# The refusals whose guidance is to discard a database.
RESET_REASONS = ("ledger-contract", "history-contract")
_WRONG_ROLE = ("wrong-role", "ledger-wrong-role", "history-wrong-role", "target-wrong-role")


def _kept_beside_new(facts) -> str:
    kept = _KEPT_BESIDE_NEW[facts.role]
    if facts.peer != "older":
        return kept
    return (
        f"{kept} The existing {'History' if facts.role == 'ledger' else 'ledger'} was "
        "written by an earlier version of NamiSync and is updated first; a backup of "
        "it is kept beside it."
    )


def _update_space(facts) -> str:
    # Only the 0.1.0 database, the one no backup restores, is rebuilt inside
    # its WAL; a later one changes in place and needs little beyond the backup.
    space = "a little more than" if facts.restorable else "roughly three times"
    return (
        "Check write access to that folder and its free space (updating needs "
        f"{space} the database's size beside it)"
    )


def _restored_nothing(facts) -> str | None:
    return f"The {facts.role} database was not restored." if facts.restoring else None


def _joined(*sentences: str | None) -> str:
    return " ".join(sentence for sentence in sentences if sentence)


def _neutral_history(remedy) -> str | None:
    """A History direction that is the same in every interface, or None."""

    return {
        "wait": "Nothing needs repair: History can record again once that work ends.",
        "allow-folder": (
            "Correct the permissions of History's folder so NamiSync can create files "
            "in it before the next run."
        ),
        "allow-file": (
            f"Close any program holding {remedy.file}. If it still cannot be written, "
            "check its read-only attribute and permissions."
        ),
        "file-required": f"Check that the path for {remedy.file} is free or holds a writable file.",
        "release-file": f"Close the program that holds {remedy.file} before the next run.",
        "free": (
            "Another program may have held History, or its disk may be full: close "
            "other programs that use it and check the disk's free space before the "
            "next run."
        ),
    }.get(remedy.kind)


CLAIM_ACCESS = (
    "Close any program holding a .claim file beside either database. Check that "
    "both folders are writable and each .claim path is free or holds a writable file."
)


# --- the command line ----------------------------------------------------------

_START = "Start NamiSync, or run a sync or inventory command, once"
_BACKUP_IN_PLACE = (
    "Close every NamiSync process and keep the ledger and its sidecars together. "
    "Use a separate backup with namisync restore ledger <backup file>. "
    "If you moved your only backup here, copy the intact backup file to a new name "
    "with no -wal or -journal beside it and restore from that copy. "
    "If unsure which files belong together, keep them for inspection."
)


def cli_missing_for_run(role: str) -> str:
    return (
        "Use the original database pair for this run. A new database cannot recover "
        f"its records. If you have a {role} backup containing them, use "
        f"namisync restore {role} <backup file>."
    )


def cli_refusal(contract) -> str | None:
    """A pair contract's condition and the command line's next step."""

    direction = _cli_direction(contract.reason, contract.facts)
    if direction is not None and contract.reason in RESET_REASONS:
        return direction  # It names the databases itself.
    return _joined(contract.guidance, direction) or None


def cli_error(error: BaseException) -> str:
    """A typed error's message and, for a database problem, its next step."""

    contract = getattr(error, "contract", None)
    if contract is not None:
        return f"database pair refused ({contract.reason}). {cli_refusal(contract)}"
    return _joined(str(error), _cli_direction(
        getattr(error, "reason", None), getattr(error, "facts", None),
    ))


def cli_check(check) -> dict[str, object]:
    """One database check's ``--json`` fields."""

    return {
        "role": check.role,
        "state": check.state,
        "problems": cli_problems(check),
        "released": check.released,
    }


def cli_check_meaning(check, *, pair_decides: bool) -> str | None:
    """One role's next step when the command also knows whether a Pair line follows."""

    role, state = check.role, check.state
    if state == "foreign-key-violations":
        return (
            "SQLite's integrity check passed, but some rows refer to rows that "
            "are not there (listed above). NamiSync still opens it, but namisync "
            "backup refuses it, so a copy of it cannot displace a backup that "
            "restores. With an earlier backup made by namisync backup, namisync "
            f"restore {role} <backup file> replaces it and keeps these files "
            "beside it."
        )
    if state == "missing":
        return (
            f"There is no {role} database at this path. If the other database is "
            "healthy, start NamiSync, or run a sync or inventory command, once to "
            f"create a new one, or put a backup back with namisync restore {role} "
            "<backup file>."
        )
    # No backup made by namisync backup can exist for a NamiSync 0.1.0
    # database, so restore is not offered for one (as the update's refusal).
    if state == "damaged":
        meaning = (
            "This database is damaged or cannot be read as it stands (details "
            "above). Keep its files and their -wal and -shm sidecars."
        )
        if check.released:
            return meaning
        return (
            f"{meaning} With a backup made by namisync backup, namisync restore "
            f"{role} <backup file> replaces it and keeps the damaged files beside it."
        )
    if state == "older" and check.problems:
        # Only foreign key violations are listed beside an older state; the
        # update refuses such a database as damaged rather than update it.
        meaning = (
            "Written by an earlier version of NamiSync, but some rows refer to rows "
            "that are not there (listed above), so NamiSync cannot update it."
        )
        if check.released:
            return f"{meaning} Keep its files and their -wal and -shm sidecars."
        return (
            f"{meaning} With a backup made by namisync backup, namisync restore "
            f"{role} <backup file> replaces it and keeps these files beside it."
        )
    if state == "older":
        return (
            "Written by an earlier version of NamiSync. NamiSync updates it, keeping a backup "
            "beside it, the next time you start NamiSync or run a sync or "
            "inventory command."
        )
    if state == "newer":
        return "Written by a newer NamiSync. Use that version; this one will not change it."
    if state == "wrong-role":
        return (
            "This path holds the other kind of database. The paths given as "
            "--database and --history-database look swapped; check them."
        )
    if state == "unsupported":
        found = (
            "This NamiSync cannot use or update this database; the lines above "
            "say what was found."
        )
        if pair_decides:
            return found
        # The pair names no reset beside a peer it could not classify as usable.
        return (
            f"{found} Deal with the other database first, as its lines say, then "
            "run namisync check again: it then says whether a reset is needed and "
            "which database it discards."
        )
    if state == "is-backup":
        return (
            "NamiSync will not use a backup as the live ledger. " + _BACKUP_IN_PLACE
        )
    if state == "unavailable":
        return (
            "The database could not be read just now. Close other NamiSync "
            "windows and commands, check access to the file, then run "
            "namisync check again."
        )
    return None


def cli_problems(check) -> tuple[str, ...]:
    """What a check found; a refusal that carries facts ends with its next step."""

    direction = _cli_direction(check.state, check.facts)
    if check.state == "missing" and direction:
        return (*check.problems, direction)
    return check.problems if direction is None else (_joined(*check.problems, direction),)


def cli_contract(contract) -> dict[str, object]:
    """A pair contract's ``--json`` fields."""

    guidance = cli_refusal(contract)
    return {
        "state": contract.state,
        "reason": contract.reason,
        "reset_direction": guidance if contract.reason in RESET_REASONS else None,
        "guidance": guidance,
    }


def cli_history(remedy) -> str | None:
    if remedy is None:
        return None
    return _neutral_history(remedy) or {
        "check": "Run namisync check to see what History needs before the next run.",
        "create": (
            "Check History's path if it should be there; otherwise start NamiSync, or "
            "run a sync or namisync inventory ROOT, once to create a new one."
        ),
        "update": (
            "Close other NamiSync windows and commands, then start NamiSync, or run a "
            "sync or namisync inventory ROOT, once to update it."
        ),
    }[remedy.kind]


def cli_recovery(facts) -> str:
    """What to do with the files beside a missing database.

    One possible set, copied in the database owner's order, then a backup
    instead where nothing is in its way. None is named when the match is in
    doubt.
    """
    restore = (
        f"Or restore a backup instead with namisync restore {facts.role} <backup file>.",
    ) if facts.restorable else ()
    if not facts.recovery_copies:
        return "\n".join((
            "Files beside it may hold its records. Keep them for inspection.", *restore,
        ))
    ledger, history = facts.path, facts.peer_path
    if facts.role == "history":
        ledger, history = history, ledger
    copies = [
        f"Copy-Item -LiteralPath {powershell_quoted(source)} -Destination {powershell_quoted(destination)}"
        for source, destination in facts.recovery_copies
    ]
    return "\n".join((
        "If a restore or reset was interrupted, close NamiSync. The newest kept file may be "
        "the original. These commands leave the kept files unchanged.",
        f"Run the PowerShell commands in order, and only while the {facts.role} database is "
        "still missing. Stop if any copy fails. The final check already names both databases. Run it before anything else opens them.",
        *copies,
        f"namisync check --database {powershell_quoted(ledger)} --history-database {powershell_quoted(history)}",
        *restore,
    ))


def _cli_direction(reason: str | None, facts) -> str | None:
    if reason == "inconsistent-pair":
        return "Keep every file, and run namisync check to see which files need attention."
    if facts is None:
        return None
    if reason in ("missing", "target-inconsistent", "target-missing"):
        return cli_recovery(facts)
    role = facts.role
    restore = f"namisync restore {role} <backup file>"
    if reason == "database-damaged":
        return _joined(
            "Close every NamiSync process. Keep both database files and all of their "
            "sidecars for inspection. Run namisync check to see which database is "
            "affected.",
            f"With a backup made by namisync backup, {restore} replaces it and keeps "
            "the damaged files beside it." if facts.restorable else None,
        )
    if reason == "ledger-is-backup":
        return _BACKUP_IN_PLACE
    if reason == "database-older":
        return (
            "If an update is already running, wait for it to finish and retry. "
            f"Otherwise, start NamiSync or run a sync or inventory command once to update it together with its "
            f"{'history' if role == 'ledger' else 'ledger'} database, which is created "
            "new if it is missing; a backup of each updated database is kept beside it."
        )
    if reason in _OLDER:
        if facts.restoring:
            return (
                f"{_START} to update {'the pair' if facts.peer == 'older' else 'it'}, then "
                "restore the ledger if it is still needed."
            )
        return (
            f"{_START} to update it; a backup of each database it updates is kept "
            "beside that database."
        )
    if reason in _MISSING:
        return f"{_START} to create a new one; {_kept_beside_new(facts)}"
    if reason == "database-unsupported":
        return (
            "Close every NamiSync process, then archive or delete this database main "
            "file and all of its -wal, -shm, and -journal sidecars before restarting."
        )
    if reason in _WRONG_ROLE:
        if reason == "target-wrong-role":
            return "Check them, then restore again."
        options = "(for the command line, --database and --history-database)"
        if facts.restoring:
            return f"Check them {options}, then restore again."
        which = "two database paths" if facts.cause == "swapped" else "database path"
        return f"Check the {which} {options}, then start again."
    if reason == "restore-unconfirmed":
        if facts.cause == "set-aside-incomplete":
            return "Run check before using NamiSync, and keep every file beside it."
        return (
            "It may already be restored or only partly moved; run check before using "
            "NamiSync, and keep every file beside it."
        )
    if reason in RESET_REASONS:
        if facts.peer == "unusable":
            return (
                "Close every NamiSync process, then archive or delete both database main "
                f"files, the ledger database {facts.path} and the history database "
                f"{facts.peer_path}, and all of their -wal, -shm, and -journal sidecars "
                "together before restarting NamiSync."
            )
        other = "ledger" if role == "history" else "history"
        discard = (
            f"Close every NamiSync process, then archive or delete the {role} database "
            f"file {facts.path} and its -wal, -shm, and -journal sidecars"
        )
        if facts.peer == "missing":
            return (
                f"{discard} before restarting NamiSync. The {other} database is missing at "
                f"{facts.peer_path}; if it should be there, check that path first."
            )
        return _joined(
            f"{discard}. Keep the {other} database {facts.peer_path} as it is.",
            "Then start NamiSync, or run a sync or inventory command, once to create a "
            f"new {role}; {_kept_beside_new(facts)}",
            f"With a backup made by namisync backup, {restore} replaces the {role} "
            "instead and keeps the unusable files beside it." if facts.restorable else None,
        )
    if reason == "backup-failed":
        if facts.cause == "claim-access":
            return CLAIM_ACCESS
        if facts.cause == "update-unwritten":
            return f"{_update_space(facts)}, then start NamiSync again."
        direction = {
            "foreign-keys": (
                "Run namisync check to list the violations. With an earlier backup made "
                f"by namisync backup, {restore} replaces it and keeps these files beside it."
            ),
            "damaged": (
                "Run namisync check to see which database is affected. With an earlier "
                f"backup made by namisync backup, {restore} replaces it and keeps the "
                "damaged files beside it."
            ),
        }.get(facts.cause)
        return _joined(direction, _restored_nothing(facts))
    if reason == "migration-failed":
        return (
            "Close every other NamiSync window and command, then start NamiSync again; "
            "if this repeats, keep both files for inspection."
        )
    if reason == "backup-older":
        return "Choose a later backup, such as one made by namisync backup."
    return None


# --- the desktop ---------------------------------------------------------------

_CLOSE = "Close every NamiSync window and command"
# Started as it was, a window opened on its own data folder opens that one again.
_START_AGAIN = "start NamiSync again the same way"
_SEE = "To see what is wrong"


def desktop_history(remedy) -> str | None:
    """What lets History record again, for a window that has the databases open."""

    if remedy is None:
        return None
    return _neutral_history(remedy) or {
        # Starting checks both databases and, when it cannot use one, says what
        # to do with commands that name it.
        "check": (
            f"Close NamiSync and {_START_AGAIN}: it checks its databases as it starts "
            "and, if it cannot use one, says what to do."
        ),
        "create": (
            "Check History's path if it should be there; otherwise close NamiSync and "
            f"{_START_AGAIN} to create a new one."
        ),
        "update": f"{_CLOSE}, then {_START_AGAIN} to update it.",
    }[remedy.kind]


@dataclass(frozen=True, slots=True)
class DesktopGuidance:
    """The desktop's directions for one pair, and the one composer of a command.

    Check diagnoses the selected pair. The user chooses any backup.
    """

    ledger: Path
    history: Path

    def command(self, *words: str) -> str:
        """A ``namisync`` line that runs as pasted, from any folder, on this pair.

        It always names both databases: without them it would reach the default
        pair.
        """

        return " ".join((
            self._program(), *words,
            "--database", powershell_quoted(self.ledger),
            "--history-database", powershell_quoted(self.history),
        ))

    def _program(self) -> str:
        console = self._console()
        return "namisync" if console is None else f"& {powershell_quoted(console)}"

    @staticmethod
    def _console() -> Path | None:
        """The command's file where it is beside this program, as in a venv or a package.

        Its folder is seldom on PATH there, so its bare name would not be found.
        """

        console = Path(sys.executable).with_name("namisync.exe")
        return console if console.is_file() else None

    def restore_command(self, role: str, backup: Path) -> str:
        return self.command("restore", role, powershell_quoted(backup))

    def refusal(self, contract) -> str:
        """A pair contract's condition and next step, each command on a line of its own."""

        step = None if contract.facts is None else self._direction(contract.reason, contract.facts)
        if contract.reason in ("inconsistent-pair", "target-inconsistent"):
            step = f"{_CLOSE}, and keep every file.{self._check()}"
        return _joined(contract.guidance, step)

    def finding(self, check) -> str | None:
        if check.state == "ok":
            return None
        if check.state == "wrong-role":
            return self._direction(check.state, check.facts)
        if check.state == "newer":
            return f"{_CLOSE}, then use the newer version of NamiSync, which can open it."
        if check.state == "unavailable":
            return (
                "Close any other program that uses it and check access to its file, then "
                "check again."
            )
        if check.state == "older" and not check.problems:
            return f"{_CLOSE}, then {_START_AGAIN} to update it."
        keep = "" if check.state == "missing" and check.facts is None else ", and keep its files"
        return f"{_CLOSE}{keep}.{self._check()}"

    def lines(self, text: str | None) -> tuple[tuple[bool, str], ...]:
        """A direction's lines, each with whether it is a command to run as it stands."""

        program = f"{self._program()} "
        return tuple(
            (line.startswith(program), line) for line in (text or "").split("\n") if line
        )

    def _direction(self, reason: str, facts) -> str | None:
        if reason == "database-damaged":
            return (
                f"{_CLOSE}, and keep both database files and all of their sidecars for "
                f"inspection.{self._check()}"
            )
        if reason == "ledger-is-backup":
            return (
                f"{_CLOSE} and keep the ledger and its sidecars together. "
                f"Check how to restore from a separate backup.{self._check()}"
            )
        if reason in _WRONG_ROLE:
            return (
                f"NamiSync keeps its ledger at {self.ledger} and its History at "
                f"{self.history}. {_CLOSE}, put the right file back at each path, with its "
                f"own -wal and -shm sidecars if it has any, then {_START_AGAIN}"
                f"{' and restore again' if facts.restoring else ''}."
            )
        if reason == "restore-unconfirmed":
            return _joined(
                None if facts.cause == "set-aside-incomplete"
                else "It may already be restored or only partly moved.",
                f"{_CLOSE}, and keep every file beside it."
                f"{self._check('To see what state the databases are in')}",
            )
        if reason in _OLDER:
            if facts.restoring:
                return (
                    f"{_CLOSE}, then {_START_AGAIN} to update "
                    f"{'the pair' if facts.peer == 'older' else 'it'}, then restore the ledger "
                    "if it is still needed."
                )
            return (
                f"{_CLOSE}, then {_START_AGAIN} to update it; a backup of each database "
                "it updates is kept beside that database."
            )
        if reason in _MISSING:
            return (
                f"{_CLOSE}, then {_START_AGAIN} to create a new one; "
                f"{_kept_beside_new(facts)}"
            )
        if reason in RESET_REASONS:
            return self._unusable(facts)
        if reason == "backup-failed":
            if facts.cause == "claim-access":
                return CLAIM_ACCESS
            if facts.cause == "update-unwritten":
                return f"{_update_space(facts)}, then {_START_AGAIN}."
            return _joined(
                _restored_nothing(facts),
                f"{_CLOSE}.{self._check()}"
                if facts.cause in ("foreign-keys", "damaged") else None,
            )
        if reason == "migration-failed":
            return (
                f"Close every other NamiSync window and command, then {_START_AGAIN}; if "
                "this repeats, keep both files for inspection."
            )
        if reason == "backup-older":
            return "Choose a later backup, one NamiSync made itself."
        return None

    def _check(self, purpose: str = _SEE) -> str:
        text = f"\n\n{purpose}, run this in PowerShell:\n{self.command('check')}"
        if self._console() is None:
            return text
        # The command line's own texts name its commands bare.
        return (
            f"{text}\nIn any command it shows, type the & and the quoted program from that "
            "line in place of the word namisync."
        )

    def _unusable(self, facts) -> str:
        """Check first, then any backup, then how to start over: a backup may replace it."""

        role, sidecars = facts.role, "-wal, -shm, and -journal sidecars"
        one = f"the {role} database file {facts.path} and its {sidecars}"
        instead = " instead" if facts.restorable else ""
        if facts.peer not in ("unusable", "missing"):
            other = "ledger" if role == "history" else "history"
            return (
                f"{_CLOSE}.{self._check()}\n\n"
                f"To start with a new {role}{instead}, archive or delete {one}. Keep the "
                f"{other} database {facts.peer_path} as it is, then {_START_AGAIN}; "
                f"{_kept_beside_new(facts)}"
            )
        both = facts.peer == "unusable"
        path = "" if both else " If the missing database should be there, check its path first."
        backup = (
            f"\n\nIf you have a backup NamiSync made of "
            f"{'one of these databases' if both else 'this database'}, this shows how to "
            f"restore it and changes nothing:\n{self.command('restore', '--help')}"
        ) if facts.restorable else ""
        return (
            f"{_CLOSE}.{path}{self._check()}{backup}\n\n"
            f"To start with new databases{instead}, archive or delete "
            f"{f'both files and all of their {sidecars} together' if both else one}, then "
            f"{_START_AGAIN}."
        )
