"""M2-B23: database guidance has one owner for each interface, and its commands work."""

from __future__ import annotations

import ast
from contextlib import closing
import io
from pathlib import Path
import re
import sqlite3

import pytest

from namisync.db import maintenance
from namisync.db.migration import _BackupVerificationFailed
from namisync.db.schema import DatabaseCause
from namisync.interfaces.cli import EXIT_FAILED, main
from namisync.interfaces.powershell import powershell_quoted
from namisync.interfaces.service import NamiSyncService
from namisync.interfaces.web.commands import _unreadable_reason

from _child_process import PROJECT_ROOT
from _db_fixtures import damage_table_pages, maintenance_file_bytes
from _desktop_commands import DefaultPair, commands_in, install, printed_command


class _Pair:
    """A pair beside no default one, with a backup of each database."""

    def __init__(self, root: Path) -> None:
        data = root / "it's $HOME here"
        data.mkdir(parents=True)
        self.ledger, self.history = data / "ledger.db", data / "history.db"
        with self.service() as service:
            assert service.initialize_database_contracts().state == "ready"
            self.backups = {
                backup.role: backup.path for backup in service.backup_databases().backups
            }

    def service(self) -> NamiSyncService:
        return NamiSyncService(self.ledger, self.history)

    def main(self, role: str) -> Path:
        return self.ledger if role == "ledger" else self.history

    def replace_main(self, role: str, content: bytes) -> None:
        for suffix in ("-wal", "-shm"):
            Path(f"{self.main(role)}{suffix}").unlink(missing_ok=True)
        self.main(role).write_bytes(content)

    def execute(self, role: str, statement: str) -> None:
        with closing(sqlite3.connect(self.main(role), isolation_level=None)) as connection:
            connection.execute("PRAGMA foreign_keys = OFF")
            connection.execute(statement)


def _dangle(pair: _Pair, role: str) -> None:
    pair.execute(role, (
        "INSERT INTO mappings(source_location_id, target_location_id, created_at) "
        "VALUES (1000, 2000, '2026-01-01T00:00:00.000000Z')" if role == "ledger" else
        "INSERT INTO history_phases(run_id, phase_order, phase, status, items_done, "
        "bytes_done) VALUES (999, 0, 'scan', 'completed', 0, 0)"
    ))


def _refused_as_opened(pair: _Pair, role: str, break_it) -> str:
    break_it(pair, role)
    with pair.service() as service:
        return service.desktop_refusal(service.validate_database_contracts())


def _damaged(pair: _Pair, role: str) -> str:
    return _refused_as_opened(pair, role, lambda *_: pair.replace_main(role, b"not SQLite" * 99))


def _is_backup(pair: _Pair, role: str) -> str:
    return _refused_as_opened(
        pair, role, lambda *_: pair.replace_main(role, pair.backups[role].read_bytes()),
    )


def _unusable(pair: _Pair, role: str) -> str:
    return _refused_as_opened(pair, role, lambda *_: pair.execute(
        role, "DELETE FROM schema_metadata WHERE key = 'format.numeric'",
    ))


def _both_unusable(pair: _Pair, _role: str) -> str:
    _unusable(pair, "history")
    return _unusable(pair, "ledger")


def _lone_unusable(pair: _Pair, role: str) -> str:
    other = "history" if role == "ledger" else "ledger"
    for suffix in ("", "-wal", "-shm"):
        Path(f"{pair.main(other)}{suffix}").unlink(missing_ok=True)
    return _unusable(pair, role)


def _backup_failed(pair: _Pair, role: str, break_it, cause: DatabaseCause) -> str:
    break_it(pair, role)
    with pair.service() as service:
        contract = service.backup_databases().contract
        assert (contract.reason, contract.facts.cause) == ("backup-failed", cause), contract
        return service.desktop_refusal(contract)


def _dangling_backup(pair: _Pair, role: str) -> str:
    return _backup_failed(pair, role, _dangle, DatabaseCause.FOREIGN_KEYS)


def _damaged_backup(pair: _Pair, role: str) -> str:
    return _backup_failed(
        pair, role, lambda *_: damage_table_pages(pair.main(role)), DatabaseCause.DAMAGED,
    )


def _held_open(pair: _Pair, role: str) -> str:
    with pair.service() as service:
        assert service.adopt_database_contracts().state == "ready"
        _dangle(pair, role)
        refused = service.restore_database(role, pair.backups[role])
        assert refused.contract.reason == "target-held-open", refused.contract
        return f"{service.desktop_refusal(refused.contract)}\n{refused.command}"


def _unconfirmed(pair: _Pair, role: str) -> str:
    def unread(*_unused, **_keywords):
        raise OSError("read back failed")

    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(maintenance, "_confirm", unread)
        with pair.service() as service:
            refused = service.restore_database(role, pair.backups[role]).contract
            assert refused.reason == "restore-unconfirmed"
            return service.desktop_refusal(refused)


_PUT_BACK = "To see what is wrong and how to put a backup in its place, run this in PowerShell:\n"
# Check says nothing of a backup here, so the desktop does not promise that it does.
_SEE = "To see what is wrong, run this in PowerShell:\n"
_STATE = "To see what state the databases are in, run this in PowerShell:\n"
_CHECKED = (
    ("damaged", "ledger", _damaged, _PUT_BACK),
    ("damaged", "history", _damaged, _PUT_BACK),
    ("is-backup", "ledger", _is_backup, _PUT_BACK),
    ("unusable", "ledger", _unusable, _PUT_BACK),
    ("unusable", "history", _unusable, _PUT_BACK),
    ("both-unusable", "ledger", _both_unusable, _SEE),
    ("lone-unusable", "ledger", _lone_unusable, _SEE),
    ("lone-unusable", "history", _lone_unusable, _SEE),
    ("backup-of-violations", "ledger", _dangling_backup, _PUT_BACK),
    ("backup-of-violations", "history", _dangling_backup, _PUT_BACK),
    ("backup-of-damage", "ledger", _damaged_backup, _PUT_BACK),
    ("unconfirmed", "ledger", _unconfirmed, _STATE),
)


def _both_damaged(pair: _Pair) -> None:
    for role in ("ledger", "history"):
        pair.replace_main(role, b"not SQLite" * 99)


def _drop_role(pair: _Pair, role: str) -> None:
    for suffix in ("", "-wal", "-shm"):
        Path(f"{pair.main(role)}{suffix}").unlink(missing_ok=True)


@pytest.mark.parametrize("break_it", (
    lambda pair: pair.replace_main("ledger", b"not SQLite" * 99),
    lambda pair: damage_table_pages(pair.ledger),
    lambda pair: _dangle(pair, "ledger"),
    lambda pair: _drop_role(pair, "history"),
    lambda pair: pair.replace_main("ledger", pair.backups["ledger"].read_bytes()),
    lambda pair: _unusable(pair, "history"),
    _both_damaged,
    lambda pair: _both_unusable(pair, "ledger"),
    lambda pair: _lone_unusable(pair, "ledger"),
), ids=("damaged", "damaged-pages", "violations", "missing", "is-backup", "unusable", "both-damaged",
        "both-unusable", "lone-unusable"))
def test_the_check_a_window_s_finding_shows_says_how_to_restore_where_it_promises(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, break_it,
) -> None:
    default = DefaultPair(tmp_path, monkeypatch)
    pair = _Pair(tmp_path)
    with pair.service() as service:
        assert service.adopt_database_contracts().state == "ready"
    break_it(pair)
    with monkeypatch.context() as patched:
        install(tmp_path, patched, "venv")
        with pair.service() as service:
            checked = service.check_databases()
            guidance = service.desktop_guidance()
            texts = {check.role: guidance.finding(check, checked.contract) for check in checked.checks}
    unsound = {role: text for role, text in texts.items() if text is not None}
    assert unsound
    for role, text in unsound.items():
        (command,) = commands_in(text)
        assert [line for is_command, line in guidance.lines(text) if is_command] == [command]
        ran = default.run(command)
        assert ran.returncode == EXIT_FAILED
        assert (f"namisync restore {role} <backup file>" in ran.stdout) is (_PUT_BACK in text), (
            role, text, ran.stdout)


_INSTALLED = pytest.mark.parametrize("installed", ("venv", "packaged", "on-path"))
_IN_PLACE = (
    "\nIn any command it shows, type the & and the quoted program from that line in place "
    "of the word namisync."
)


@_INSTALLED
@pytest.mark.parametrize(
    ("role", "shown", "purpose"), [condition[1:] for condition in _CHECKED],
    ids=[f"{name}-{role}" for name, role, *_ in _CHECKED],
)
def test_what_the_desktop_shows_first_changes_neither_pair(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, role: str, shown, purpose: str,
    installed: str,
) -> None:
    default = DefaultPair(tmp_path, monkeypatch)
    pair = _Pair(tmp_path)
    with monkeypatch.context() as patched:
        program = install(tmp_path, patched, installed)
        text = shown(pair, role)

    check, *helps = commands_in(text)
    assert check.startswith(f"{program} check --database ") and purpose + check in text, text
    assert (check + _IN_PLACE in text) is (installed != "on-path")
    # Only where check does not say how to restore does another command.
    assert [command.startswith(f"{program} restore --help ") for command in helps] == (
        [True] if purpose is _SEE else []
    ), text
    # Nobody is told to discard a database before a backup could replace it.
    discard = text.find("archive or delete")
    assert (discard != -1) is ("unusable" in shown.__name__)
    assert discard == -1 or all(text.index(command) < discard for command in (check, *helps))
    before = maintenance_file_bytes(pair.ledger.parent)
    ran = default.run(check)
    # It read this pair, so it found the problem, except one read back wrongly.
    assert ran.returncode == (0 if shown is _unconfirmed else EXIT_FAILED), ran
    if shown is not _unconfirmed:
        restore = f"namisync restore {role} <backup file>"
        assert (restore in ran.stdout) is (purpose is _PUT_BACK), ran.stdout
        assert powershell_quoted(pair.main(role)) in ran.stdout
    for command in helps:
        told = default.run(command)
        assert told.returncode == 0 and "{ledger,history} BACKUP" in told.stdout, told
    assert maintenance_file_bytes(pair.ledger.parent) == before


@pytest.mark.parametrize("shown", (_both_unusable, _lone_unusable))
def test_a_backup_replaces_each_database_the_desktop_says_it_may(tmp_path: Path, shown) -> None:
    pair = _Pair(tmp_path)
    assert "If you have a backup NamiSync made of" in shown(pair, "ledger")
    for role in ("ledger", "history"):
        # As the help it shows says: the role, the backup and both databases.
        assert main([
            "restore", role, str(pair.backups[role]), "--database", str(pair.ledger),
            "--history-database", str(pair.history),
        ], stdout=io.StringIO(), stderr=io.StringIO()) == 0
    with pair.service() as service:
        assert service.adopt_database_contracts().state == "ready"


@_INSTALLED
def test_a_damaged_ledger_is_restored_by_following_check_from_either_interface(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, installed: str,
) -> None:
    default = DefaultPair(tmp_path, monkeypatch)
    pair = _Pair(tmp_path)
    with monkeypatch.context() as patched:
        install(tmp_path, patched, installed)
        (from_desktop,) = commands_in(_damaged(pair, "ledger"))
    before = maintenance_file_bytes(pair.ledger.parent)
    refused = default.run(from_desktop.replace(" check ", " backup ", 1))
    from_cli = printed_command(refused.stderr, "namisync check", from_desktop)
    checked = [default.run(command) for command in (from_desktop, from_cli)]
    assert maintenance_file_bytes(pair.ledger.parent) == before
    assert checked[0].stdout == checked[1].stdout

    ran = default.run(printed_command(
        checked[0].stdout, "namisync restore ledger <backup file>", from_desktop,
        pair.backups["ledger"],
    ))

    assert ran.returncode == 0, ran
    with pair.service() as service:
        assert [str(check.state) for check in service.check_databases().checks] == ["ok", "ok"]
        assert service.adopt_database_contracts().state == "ready"


@_INSTALLED
@pytest.mark.parametrize("role", ("ledger", "history"))
def test_a_database_held_open_is_restored_by_the_command_the_desktop_shows(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, role: str, installed: str,
) -> None:
    default = DefaultPair(tmp_path, monkeypatch)
    pair = _Pair(tmp_path)
    with monkeypatch.context() as patched:
        program = install(tmp_path, patched, installed)
        (command,) = commands_in(_held_open(pair, role))
    assert command.startswith(
        f"{program} restore {role} {powershell_quoted(pair.backups[role])} "
    )
    assert default.run(command).returncode == 0
    with pair.service() as service:
        assert service.adopt_database_contracts().state == "ready"


def test_a_restore_whose_own_backup_fails_says_the_ledger_was_not_restored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    pair = _Pair(tmp_path)

    def unverified(*_unused, **_keywords):
        raise _BackupVerificationFailed("the backup failed its integrity check")

    monkeypatch.setattr(maintenance, "_verify_backup", unverified)
    out, err = io.StringIO(), io.StringIO()
    assert main([
        "restore", "ledger", str(pair.backups["ledger"]), "--database", str(pair.ledger),
        "--history-database", str(pair.history),
    ], stdout=out, stderr=err) != 0
    with pair.service() as service:
        refused = service.restore_database("ledger", pair.backups["ledger"]).contract
        shown = service.desktop_refusal(refused)
    assert refused.reason == "backup-failed"
    for text in (err.getvalue(), shown):
        assert "The ledger database was not restored." in text


def test_swapped_files_are_put_back_by_following_the_desktop(tmp_path: Path) -> None:
    pair = _Pair(tmp_path)
    aside = pair.ledger.with_name("aside")

    def swap(*_unused) -> None:
        for source, target in (
            (pair.ledger, aside), (pair.history, pair.ledger), (aside, pair.history),
        ):
            for suffix in ("", "-wal", "-shm"):
                if Path(f"{source}{suffix}").exists():
                    Path(f"{source}{suffix}").rename(f"{target}{suffix}")

    text = _refused_as_opened(pair, "ledger", swap)
    assert "look swapped. " in text and commands_in(text) == []
    assert f"its ledger at {pair.ledger} and its History at {pair.history}." in text
    assert "put the right file back at each path" in text and "--" not in text
    swap()
    with pair.service() as service:
        assert service.adopt_database_contracts().state == "ready"


def _page_reason(read) -> str | None:
    with pytest.raises(Exception) as raised:
        read()
    return _unreadable_reason(raised.value)


@pytest.mark.parametrize(("role", "break_it"), (
    ("history", lambda pair: pair.execute(
        "history", "UPDATE schema_metadata SET value = '99' WHERE key = 'schema_version'",
    )),
    ("history", lambda pair: pair.execute(
        "history", "UPDATE schema_metadata SET value = 'ledger' WHERE key = 'role'",
    )),
    ("history", lambda pair: _unusable(pair, "history")),
    ("ledger", lambda pair: _is_backup(pair, "ledger")),
), ids=("newer", "wrong-role", "unusable", "is-backup"))
def test_starting_again_refuses_what_a_page_calls_not_admitted(
    tmp_path: Path, role: str, break_it,
) -> None:
    # The pages say that starting says what to do; only a page reads records.
    pair = _Pair(tmp_path)
    break_it(pair)
    with pair.service() as service:
        read = service.list_history if role == "history" else service.list_locations
        assert _page_reason(read) == "admission-refused"
    with pair.service() as service:
        assert service.validate_database_contracts().state == "refused"


def test_damaged_records_are_seen_by_the_page_and_not_at_start(tmp_path: Path) -> None:
    pair = _Pair(tmp_path)
    with pair.service() as service:
        # Leaves a recorded run.
        assert service.restore_database("ledger", pair.backups["ledger"]).restore is not None
    with closing(sqlite3.connect(pair.history, isolation_level=None)) as connection:
        triggers = connection.execute(
            "SELECT name, sql FROM sqlite_schema WHERE type = 'trigger' AND tbl_name = 'history_runs'"
        ).fetchall()
        for name, _sql in triggers:
            connection.execute(f"DROP TRIGGER {name}")
        connection.execute("UPDATE history_runs SET started_at = '0'")
        for _name, sql in triggers:
            connection.execute(sql)
    with pair.service() as service:
        assert service.adopt_database_contracts().state == "ready"
        assert _page_reason(service.list_history) == "damaged"
    with pair.service() as service:
        # So the page names a backup beside the check, which may find nothing.
        assert [str(check.state) for check in service.check_databases().checks] == ["ok", "ok"]


_COMMAND = re.compile(r"\bnamisync [a-z]|\b[Rr]un check\b")
_START = re.compile(r"\b(?:re)?(?:start(?:ing)?|open(?:ing)?) NamiSync\b", re.IGNORECASE)
# Page texts that rightly say so: the page failed, not a database.
_PAGE_FAILED = re.compile(
    r"NamiSync to (?:review (?:its )?current state|load a compatible desktop page)"
    r"|Renderer maintenance is still pending"
)


def _strings(path: Path) -> list[str]:
    """The string constants of a module, without its docstrings."""

    tree = ast.parse(path.read_text(encoding="utf-8"))
    docstrings = {
        id(node.body[0].value) for node in ast.walk(tree)
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
        and node.body and isinstance(node.body[0], ast.Expr)
    }
    return [
        node.value for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
        and id(node) not in docstrings
    ]


def test_only_the_interfaces_name_a_command_or_tell_the_user_to_start_namisync() -> None:
    """A drift guard, not acceptance: it knows these phrases, whole in one literal."""

    modules = [
        path for layer in ("core", "modules", "db", "workflows", "dispatcher")
        for path in (PROJECT_ROOT / "namisync" / layer).rglob("*.py")
    ]
    web = PROJECT_ROOT / "namisync/interfaces/web"
    scripts = sorted((web / "assets").rglob("*.js"))
    assert len(modules) > 50 and len(scripts) > 20
    found = [
        (path.name, text) for path in (*modules, web / "commands.py") for text in _strings(path)
        if _COMMAND.search(text) or _START.search(text)
    ]
    found += [
        (path.name, line.strip()) for path in scripts
        for line in path.read_text(encoding="utf-8").splitlines()
        if not line.lstrip().startswith(("//", "*", "/*"))
        and (_COMMAND.search(line) or _START.search(line) and not _PAGE_FAILED.search(line))
    ]
    assert found == []
