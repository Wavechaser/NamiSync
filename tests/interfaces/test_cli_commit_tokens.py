from __future__ import annotations

import _winapi
import io
import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

import pytest

from tests.interfaces._cli_output import diagnostics

from namisync.db.schema import initialize_history, initialize_ledger
from namisync.interfaces.cli import (
    EXIT_REFUSED,
    EXIT_SUCCESS,
    EXIT_USAGE,
    main,
)
from namisync.interfaces.service import NamiSyncService
from namisync.workflows.database_maintenance import (
    backup_database_pair,
    restore_database_from_backup,
)

from _db_fixtures import FakeClock


_TOKEN_LINE = "Commit token: "
_PROMPT = "Type 'execute'"


class _NoInput(io.StringIO):
    def readline(self, *args) -> str:
        raise AssertionError("the command read standard input")


def _sync(
    source: Path,
    target: Path,
    ledger: Path,
    history: Path,
    *extra: str,
    stdin: io.StringIO | None = None,
) -> tuple[int, str, str]:
    stdout = io.StringIO()
    stderr = io.StringIO()
    code = main(
        [
            "sync",
            str(source),
            str(target),
            *extra,
            "--database",
            str(ledger),
            "--history-database",
            str(history),
        ],
        stdin=_NoInput() if stdin is None else stdin,
        stdout=stdout,
        stderr=stderr,
    )
    return code, stdout.getvalue(), diagnostics(stderr.getvalue())


def _token(output: str) -> str:
    (line,) = [line for line in output.splitlines() if line.startswith(_TOKEN_LINE)]
    return line.removeprefix(_TOKEN_LINE)


def _pair(tmp_path: Path) -> tuple[Path, Path, Path, Path]:
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    target.mkdir()
    return source, target, tmp_path / "ledger.db", tmp_path / "history.db"


def _bytes(*roots: Path) -> dict[str, bytes]:
    """Every file's bytes under the given roots, or the given files."""

    found: dict[str, bytes] = {}
    for root in roots:
        paths = (root,) if root.is_file() else tuple(root.rglob("*"))
        for path in paths:
            if path.is_file():
                found[str(path)] = path.read_bytes()
    return found


def _run_count(history: Path) -> int:
    with NamiSyncService(history.with_name("ledger.db"), history) as service:
        return len(service.list_history(10))


def test_plan_only_prints_one_token_without_prompting_or_writing(
    tmp_path: Path,
) -> None:
    source, target, ledger, history = _pair(tmp_path)
    (source / "a.txt").write_text("alpha", encoding="utf-8")

    code, output, errors = _sync(source, target, ledger, history, "--plan-only")

    assert code == EXIT_SUCCESS, (output, errors)
    assert _token(output).startswith("ns1.")
    assert _PROMPT not in output
    assert "--commit" in output.splitlines()[-1]
    assert list(target.iterdir()) == []
    # A fresh pair stays absent through planning, as it does at a declined prompt.
    assert not ledger.exists()
    assert not history.exists()


@pytest.mark.parametrize("closed", [False, True])
def test_unreadable_confirmation_leaves_sync_uncommitted(tmp_path: Path, closed: bool) -> None:
    source, target, ledger, history = _pair(tmp_path)
    (source / "a.txt").write_text("alpha")
    with io.TextIOWrapper(io.BytesIO(b"execute\xff\n"), encoding="utf-8") as stream:
        if closed:
            stream.close()
        code, output, errors = _sync(source, target, ledger, history, stdin=stream)
    assert "Type 'execute'" in output and code == EXIT_USAGE
    assert "could not read confirmation" in errors
    assert not list(target.iterdir()) and not ledger.exists() and not history.exists()


def test_commit_with_the_reviewed_token_executes_without_prompting(
    tmp_path: Path,
) -> None:
    source, target, ledger, history = _pair(tmp_path)
    (source / "a.txt").write_text("alpha", encoding="utf-8")
    _code, planned, _errors = _sync(source, target, ledger, history, "--plan-only")
    token = _token(planned)

    code, output, errors = _sync(source, target, ledger, history, "--commit", token)

    assert code == EXIT_SUCCESS, (output, errors)
    assert _PROMPT not in output
    assert _TOKEN_LINE not in output
    assert "Fingerprint: " in output
    assert (
        "Commit token matches this plan and selection; executing 1 reviewed "
        "operation(s).\n"
    ) in output
    assert "headline=success" in output
    assert (target / "a.txt").read_text(encoding="utf-8") == "alpha"
    assert _run_count(history) == 1


def test_a_committed_token_cannot_run_again(tmp_path: Path) -> None:
    source, target, ledger, history = _pair(tmp_path)
    (source / "a.txt").write_text("alpha", encoding="utf-8")
    initialize_ledger(ledger)
    initialize_history(history)
    _code, planned, _errors = _sync(source, target, ledger, history, "--plan-only")
    token = _token(planned)
    first = _sync(source, target, ledger, history, "--commit", token)
    assert first[0] == EXIT_SUCCESS, first
    before = _bytes(target, ledger, history)

    code, output, errors = _sync(source, target, ledger, history, "--commit", token)

    assert code == EXIT_REFUSED, (output, errors)
    assert errors.startswith("Commit refused: The plan changed since it was reviewed")
    assert _bytes(target, ledger, history) == before
    assert _run_count(history) == 1


def test_commit_refuses_a_tree_changed_since_review(tmp_path: Path) -> None:
    source, target, ledger, history = _pair(tmp_path)
    (source / "a.txt").write_text("alpha", encoding="utf-8")
    seeded = _sync(source, target, ledger, history, stdin=io.StringIO("execute\n"))
    assert seeded[0] == EXIT_SUCCESS, seeded
    (source / "b.txt").write_text("bravo", encoding="utf-8")
    _code, planned, _errors = _sync(source, target, ledger, history, "--plan-only")
    token = _token(planned)
    (source / "c.txt").write_text("charlie", encoding="utf-8")
    runs = _run_count(history)
    before = _bytes(target, ledger, history)

    code, output, errors = _sync(source, target, ledger, history, "--commit", token)

    reviewed = token.split(".")[1][:12]
    assert code == EXIT_REFUSED, (output, errors)
    assert errors.startswith(
        "Commit refused: The plan changed since it was reviewed, or its roots "
        "were typed differently or its plan options were not given the same "
        f"way (reviewed {reviewed}, now "
    )
    assert errors.endswith(
        "Nothing was executed. Run the same sync command with --plan-only to "
        "review the current plan, then commit its token.\n"
    )
    assert "Fingerprint: " in output
    assert "Execution:" not in output
    assert _bytes(target, ledger, history) == before
    assert sorted(path.name for path in target.iterdir()) == ["a.txt"]
    assert _run_count(history) == runs


@pytest.mark.parametrize(
    ("count", "message"),
    (
        (
            1,
            "The plan matches, but this command selects 2 operation(s) and you "
            "reviewed 1.",
        ),
        (
            2,
            "The plan matches, and this command selects the same number of "
            "operations (2), but a different set.",
        ),
    ),
    ids=("count-differs", "same-count-other-set"),
)
def test_commit_refuses_another_selection_of_the_same_plan(
    tmp_path: Path, count: int, message: str
) -> None:
    source, target, ledger, history = _pair(tmp_path)
    (source / "a.txt").write_text("alpha", encoding="utf-8")
    (source / "b.txt").write_text("bravo", encoding="utf-8")
    _code, planned, _errors = _sync(source, target, ledger, history, "--plan-only")
    version, fingerprint, _digest, ledger_id, _count = _token(planned).split(".")
    # An edited token names another set; test_cli_selection.py covers the flags.
    edited = ".".join((version, fingerprint, "ab" * 32, ledger_id, str(count)))

    code, output, errors = _sync(source, target, ledger, history, "--commit", edited)

    assert code == EXIT_REFUSED, (output, errors)
    assert errors.startswith(f"Commit refused: {message}\n")
    assert list(target.iterdir()) == []
    assert not ledger.exists()
    assert not history.exists()


def test_commit_refuses_after_the_ledger_is_replaced(tmp_path: Path) -> None:
    source, target, ledger, history = _pair(tmp_path)
    (source / "a.txt").write_text("alpha", encoding="utf-8")
    initialize_ledger(ledger)
    initialize_history(history)
    backup = backup_database_pair(ledger, history, clock=FakeClock()).backups[0].path
    _code, planned, _errors = _sync(source, target, ledger, history, "--plan-only")
    assert "A manual file copy can retain the same ledger instance." in planned
    token = _token(planned)
    restored = restore_database_from_backup(
        ledger, history, "ledger", backup,
        clock=FakeClock(datetime(2026, 1, 2, 3, 4, 6, tzinfo=timezone.utc)),
    )
    assert restored.restore is not None, restored.contract
    before = _bytes(target, ledger, history)

    code, output, errors = _sync(source, target, ledger, history, "--commit", token)

    assert code == EXIT_REFUSED, (output, errors)
    assert errors.startswith(
        "Commit refused: The ledger instance differs from the one reviewed, so the plan cannot run.\n"
    )
    assert list(target.iterdir()) == []
    assert _bytes(target, ledger, history) == before
    with closing(sqlite3.connect(ledger)) as connection:
        assert connection.execute("SELECT count(*) FROM runs").fetchone() == (0,)
    assert _run_count(history) == 0


def test_plan_only_and_commit_together_is_a_usage_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source, target, ledger, history = _pair(tmp_path)
    token = "ns1." + "a" * 64 + "." + "b" * 64 + ".-.1"

    code, output, _errors = _sync(
        source, target, ledger, history, "--plan-only", "--commit", token
    )

    assert code == EXIT_USAGE
    assert output == ""
    assert "not allowed with argument" in capsys.readouterr().err
    assert not ledger.exists()


@pytest.mark.parametrize(
    ("token", "reason"),
    (
        ("C:\\private\u202e\\secret", "not a commit token NamiSync printed"),
        ("ns1.private-secret", "not a commit token NamiSync printed"),
        ("ns2.private-secret", "a commit token from another NamiSync version"),
    ),
)
def test_an_unreadable_token_is_a_usage_error_that_does_not_echo_it(
    tmp_path: Path, token: str, reason: str
) -> None:
    source, target, ledger, history = _pair(tmp_path)

    code, output, errors = _sync(source, target, ledger, history, "--commit", token)

    assert code == EXIT_USAGE
    assert output == ""
    assert errors == (
        f"Input error: the --commit value is {reason}.\n"
        "Copy the token that `namisync sync SOURCE TARGET --plan-only` printed, "
        "or run that command again.\n"
    )
    assert not ledger.exists()


@pytest.mark.parametrize("mode", ((), ("--plan-only",)))
def test_a_fully_blocked_plan_neither_prompts_nor_issues_a_token(
    tmp_path: Path, mode: tuple[str, ...]
) -> None:
    source, target, ledger, history = _pair(tmp_path)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    _winapi.CreateJunction(str(elsewhere), str(source / "link"))

    code, output, errors = _sync(source, target, ledger, history, *mode)

    assert code == EXIT_REFUSED, (output, errors)
    assert "BLOCKED=unsupported" in output
    assert _PROMPT not in output
    assert _TOKEN_LINE not in output
    assert errors == (
        "Nothing can run: every operation in this plan is blocked or deferred. "
        "Resolve the listed exclusions, then plan again.\n"
    )
    assert list(target.iterdir()) == []
    assert not ledger.exists()


@pytest.mark.parametrize("mode", ((), ("--plan-only",)))
def test_a_plan_with_nothing_to_do_neither_prompts_nor_issues_a_token(
    tmp_path: Path, mode: tuple[str, ...]
) -> None:
    source, target, ledger, history = _pair(tmp_path)

    code, output, errors = _sync(source, target, ledger, history, *mode)

    assert code == EXIT_SUCCESS, (output, errors)
    assert "Operations: none" in output
    assert _PROMPT not in output
    assert _TOKEN_LINE not in output
    assert output.endswith(
        "Nothing to do: this plan has no operations. Run the same sync command "
        "again after the source changes.\n"
    )
    assert errors == ""
    assert not ledger.exists()


def test_an_all_noop_plan_still_runs_to_record_its_correspondence(
    tmp_path: Path,
) -> None:
    source, target, ledger, history = _pair(tmp_path)
    (source / "a.txt").write_text("alpha", encoding="utf-8")
    seeded = _sync(source, target, ledger, history, stdin=io.StringIO("execute\n"))
    assert seeded[0] == EXIT_SUCCESS, seeded

    _code, planned, _errors = _sync(source, target, ledger, history, "--plan-only")
    code, output, errors = _sync(
        source, target, ledger, history, "--commit", _token(planned)
    )

    assert "Operations: noop=1" in planned
    assert code == EXIT_SUCCESS, (output, errors)
    assert "headline=all-noop" in output
    assert _run_count(history) == 2


def test_real_process_entry_points_plan_then_commit(tmp_path: Path) -> None:
    console = Path(sys.executable).with_name("namisync.exe")
    entry_points = (
        [sys.executable, "-m", "namisync"],
        [str(console)],
    )
    for index, prefix in enumerate(entry_points):
        case = tmp_path / str(index)
        case.mkdir()
        source, target, ledger, history = _pair(case)
        (source / "payload.txt").write_text("real argv", encoding="utf-8")
        databases = ["--database", str(ledger), "--history-database", str(history)]

        planned = subprocess.run(
            [*prefix, "sync", str(source), str(target), "--plan-only", *databases],
            cwd=Path(__file__).parents[2],
            stdin=subprocess.DEVNULL,
            text=True,
            capture_output=True,
            check=False,
        )
        assert planned.returncode == EXIT_SUCCESS, (planned.stdout, planned.stderr)
        committed = subprocess.run(
            [
                *prefix, "sync", str(source), str(target),
                "--commit", _token(planned.stdout), *databases,
            ],
            cwd=Path(__file__).parents[2],
            stdin=subprocess.DEVNULL,
            text=True,
            capture_output=True,
            check=False,
        )

        assert _PROMPT not in planned.stdout
        assert committed.returncode == EXIT_SUCCESS, (committed.stdout, committed.stderr)
        assert (target / "payload.txt").read_text(encoding="utf-8") == "real argv"
