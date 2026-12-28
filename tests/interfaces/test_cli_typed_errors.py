"""M2-B17 witnesses: a typed error reaches the command line with its own meaning.

Each fails on the base the row started from (``b2335de0``), where a broad or
mismatched handler gave it another reason, exit or guidance; the control
passes on both. The drift guard is ``test_cli_error_owner.py``.
"""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from tests.interfaces._location_cli import _databases

import namisync.db.repositories as repositories
from namisync.db.repositories import InventoryPopulationLimitError
from namisync.db.schema import initialize_ledger
from namisync.dispatcher import SessionNotFound
from namisync.interfaces.cli import (
    EXIT_FAILED,
    EXIT_REFUSED,
    EXIT_USAGE,
    main,
)
from namisync.interfaces.service import NamiSyncService
import namisync.workflows.database_maintenance as database_maintenance


class _NoInput(io.StringIO):
    def readline(self, *args) -> str:
        raise AssertionError("the command read standard input")


def _cli(*arguments: str, stdin: io.StringIO | None = None) -> tuple[int, str, str]:
    stdout, stderr = io.StringIO(), io.StringIO()
    code = main(
        list(arguments), stdin=stdin or _NoInput(), stdout=stdout, stderr=stderr,
    )
    return code, stdout.getvalue(), stderr.getvalue()


def _ended(machine: bool, *arguments: str, stdin: io.StringIO | None = None):
    """(exit, human text, result object or None) for one command."""

    code, output, errors = _cli(*arguments, *(("--json",) if machine else ()), stdin=stdin)
    if not machine:
        return code, output + errors, None
    result = json.loads(output)
    assert result["exit_code"] == code
    return code, "\n".join(message["text"] for message in result["messages"]), result


def _roots(tmp_path: Path) -> tuple[Path, Path]:
    source, target = tmp_path / "source", tmp_path / "target"
    source.mkdir()
    target.mkdir()
    (source / "a.txt").write_text("alpha", encoding="utf-8")
    return source, target


_MODES = pytest.mark.parametrize("machine", [False, True], ids=["text", "json"])


@_MODES
def test_a_pair_refused_at_plan_start_is_a_refusal_not_a_start_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, machine: bool,
) -> None:
    # The pair turns refused after the command's own pair check: here a lone
    # ledger the check did not complete, as when another process removed History.
    source, target = _roots(tmp_path)
    initialize_ledger(tmp_path / "ledger.db")
    monkeypatch.setattr(
        NamiSyncService, "database_placement_admitted", lambda *_, **__: False,
    )

    code, text, result = _ended(
        machine, "sync", str(source), str(target), "--plan-only", *_databases(tmp_path),
    )

    assert code == EXIT_REFUSED, text
    assert "Refused: database pair refused (history-missing)." in text
    assert "Nothing was planned." in text
    assert "could not start" not in text
    if result is not None:
        assert (result["reason"], result["reason_detail"]) == (
            "database-pair-refused", "history-missing",
        )
    assert not (tmp_path / "history.db").exists()
    assert list(target.iterdir()) == []


@_MODES
@pytest.mark.parametrize("error", [
    RuntimeError("details unreadable"), InventoryPopulationLimitError(),
], ids=["untyped", "typed"])
def test_an_error_reading_execution_details_after_the_run_is_not_never_started(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, machine: bool, error: Exception,
) -> None:
    # Injected: an execution's details are its own retained record, so no
    # natural trigger is known; the shape is any error after the run settled.
    source, target = _roots(tmp_path)
    databases = _databases(tmp_path)
    if machine:
        code, text, planned = _ended(
            True, "sync", str(source), str(target), "--plan-only", *databases,
        )
        assert code == 0, text
        arguments = ("--commit", planned["token"])
    else:
        arguments = ()

    def unreadable(*_args, **_kwargs):
        raise error

    monkeypatch.setattr(NamiSyncService, "get_execution_details", unreadable)

    code, text, result = _ended(
        machine, "sync", str(source), str(target), *arguments, *databases,
        stdin=None if machine else io.StringIO("execute\n"),
    )

    assert code == EXIT_FAILED, text
    assert (target / "a.txt").read_text(encoding="utf-8") == "alpha"  # it ran
    assert "could not start" not in text
    assert "Refused" not in text
    assert "Execution finished (headline=success), but its details could not be read" in text
    if result is not None:
        assert result["reason"] == "could-not-finish"
        assert result["result"]["headline"] == "success"
        if isinstance(error, InventoryPopulationLimitError):
            assert result["reason_detail"] == "population-limit"


@_MODES
def test_a_lost_plan_observation_is_not_a_plan_that_did_not_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, machine: bool,
) -> None:
    source, target = _roots(tmp_path)

    def lost(*_args, **_kwargs):
        raise RuntimeError("observation lost")

    monkeypatch.setattr(NamiSyncService, "observe", lost)

    code, text, result = _ended(
        machine, "sync", str(source), str(target), "--plan-only", *_databases(tmp_path),
    )

    assert code == EXIT_FAILED, text
    assert "Planning did not settle: observation lost" in text
    assert "could not start" not in text
    if result is not None:
        assert result["reason"] == "did-not-settle"


@_MODES
def test_a_typed_error_after_a_backup_writes_says_the_databases_may_have_changed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, machine: bool,
) -> None:
    # Control: true on the base too. A typed refusal met after the backups
    # were published (injected into rotation) cannot say nothing was changed.
    root = tmp_path / "root"
    root.mkdir()
    code, text, _ = _ended(False, "inventory", str(root), *_databases(tmp_path))
    assert code == 0, text

    def rotate(*_args, **_kwargs):
        raise InventoryPopulationLimitError()

    monkeypatch.setattr(database_maintenance, "rotate_backups", rotate)

    code, text, result = _ended(machine, "backup", *_databases(tmp_path))

    assert code == EXIT_FAILED, text
    assert "The databases may have changed." in text
    assert "Nothing was changed" not in text
    assert list(tmp_path.glob("ledger.db.backup-*")), "the backup was written first"
    if result is not None:
        assert result["reason"] == "could-not-finish"


class _ClosedPipe(io.StringIO):
    def write(self, text: str) -> int:
        raise BrokenPipeError(32, "The pipe has been ended")


def test_a_closed_stdout_after_a_backup_writes_does_not_say_nothing_changed(
    tmp_path: Path,
) -> None:
    # Text mode only: under --json stdout is buffered. The backup files are
    # published before its summary is printed to the closed pipe.
    root = tmp_path / "root"
    root.mkdir()
    code, text, _ = _ended(False, "inventory", str(root), *_databases(tmp_path))
    assert code == 0, text
    stderr = io.StringIO()

    code = main(
        ["backup", *_databases(tmp_path)],
        stdin=_NoInput(), stdout=_ClosedPipe(), stderr=stderr,
    )

    assert list(tmp_path.glob("ledger.db.backup-*")), "the backup was written first"
    assert code == EXIT_FAILED, stderr.getvalue()
    assert "The databases may have changed." in stderr.getvalue()
    assert "Nothing was changed" not in stderr.getvalue()
    assert "could not start" not in stderr.getvalue()


@_MODES
def test_an_untyped_failure_during_a_backup_still_says_it_may_have_changed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, machine: bool,
) -> None:
    # Control, as before M2-B17.
    def midway(*_args, **_kwargs):
        raise RuntimeError("copy failed midway")

    monkeypatch.setattr(NamiSyncService, "backup_databases", midway)

    code, text, result = _ended(machine, "backup", *_databases(tmp_path))

    assert code == EXIT_FAILED, text
    assert "The databases may have changed." in text
    assert "Nothing was changed" not in text
    if result is not None:
        assert result["reason"] == "could-not-finish"


@_MODES
def test_a_typed_error_after_the_session_ends_with_a_message_not_a_traceback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, machine: bool,
) -> None:
    root = tmp_path / "root"
    root.mkdir()
    for name in ("a.txt", "b.txt"):
        (root / name).write_text(name, encoding="utf-8")
    # Listing the rows the inventory recorded meets the population limit.
    monkeypatch.setattr(repositories, "INVENTORY_POPULATION_ROW_LIMIT", 1)

    code, text, result = _ended(machine, "inventory", str(root), *_databases(tmp_path))

    # The inventory recorded its rows, so this is no refusal: it could not finish.
    assert code == EXIT_FAILED, text
    assert "Could not finish: inventory population exceeds the review row limit" in text
    assert "Refused" not in text
    assert "Nothing was" not in text
    assert "Its session had already finished" in text
    if result is not None:
        assert (result["reason"], result["reason_detail"]) == (
            "could-not-finish", "population-limit",
        )
        assert result["result"]["headline"] == "success"


@_MODES
def test_a_missing_dispatcher_session_is_not_an_unknown_location(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, machine: bool,
) -> None:
    root = tmp_path / "root"
    root.mkdir()

    def lost(*_args, **_kwargs):
        raise SessionNotFound("0123456789abcdef")

    monkeypatch.setattr(NamiSyncService, "start_inventory", lost)

    code, text, result = _ended(machine, "inventory", str(root), *_databases(tmp_path))

    assert code == EXIT_FAILED, text
    assert "Unknown location" not in text
    assert "Session not found" in text
    assert text.lower().count("not known") == 1
    if result is not None:
        assert result["reason"] == "did-not-settle"


@_MODES
@pytest.mark.parametrize("command", [
    ("settings", "show"), ("settings", "set", "deletion_policy", "additive"),
    ("prune-history", "--review-only"),
])
def test_deeply_nested_settings_refuse_before_changes(tmp_path, machine, command):
    settings = tmp_path / "settings.json"
    payload = b"[" * 60_000
    settings.write_bytes(payload)
    code, text, result = _ended(machine, *command, *_databases(tmp_path))
    assert code == EXIT_USAGE, text
    assert "Configuration error: settings.json is nested too deeply" in text
    assert "settings.json beside the ledger database cannot be used" in text
    if command[1] == "set":
        assert "If the file is readable and valid, run namisync settings show with the same database options" in text
    else:
        assert "Nothing was changed." in text
    if result is not None:
        assert result["reason"] == "configuration"
    assert settings.read_bytes() == payload
    assert not (tmp_path / "ledger.db").exists() and not (tmp_path / "history.db").exists()


@_MODES
@pytest.mark.parametrize(("payload", "detail"), [
    (b"{not json", "is not valid UTF-8 JSON"),
    (b'{"schema_version":' + b"9" * 5_000 + b"}", "contains an invalid value"),
    (b"[" * 60_000, "is nested too deeply"),
], ids=["syntax", "oversized-integer", "nesting"])
def test_malformed_settings_give_configuration_guidance(
    tmp_path: Path, machine: bool, payload: bytes, detail: str,
) -> None:
    source, target = _roots(tmp_path)
    settings = tmp_path / "settings.json"
    settings.write_bytes(payload)

    code, text, result = _ended(
        machine, "sync", str(source), str(target), "--plan-only", *_databases(tmp_path),
    )

    assert code == EXIT_USAGE, text
    assert f"Configuration error: settings.json {detail}" in text
    assert "settings.json beside the ledger database cannot be used" in text
    assert "roots" not in text
    assert "Nothing was planned." in text
    if result is not None:
        assert result["reason"] == "configuration"
    assert settings.read_bytes() == payload
    assert list(target.iterdir()) == []


@_MODES
def test_planning_reports_settings_access_failure(tmp_path: Path, machine: bool) -> None:
    source, target = _roots(tmp_path)
    settings = tmp_path / "settings.json"
    settings.mkdir()

    code, text, result = _ended(
        machine, "sync", str(source), str(target), "--plan-only", *_databases(tmp_path),
    )

    assert code == EXIT_FAILED, text
    assert "Settings could not be read" in text and "settings.json" in text
    assert "Use accessible roots" not in text
    assert "Nothing was planned." in text
    if result is not None:
        assert (result["reason"], result["reason_detail"]) == (
            "could-not-finish", "settings-read",
        )
    assert list(settings.iterdir()) == []
    assert not (tmp_path / "ledger.db").exists()
    assert not (tmp_path / "history.db").exists()
    assert list(target.iterdir()) == []
