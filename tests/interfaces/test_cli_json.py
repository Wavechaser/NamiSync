from __future__ import annotations

import _winapi
import io
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.interfaces._location_cli import _databases

from _place_aliases import PlaceAliases, admin_share
from namisync.core.planning import FilterSet
from namisync.db.contracts import DatabaseBusyError
from namisync.db.settings import SemanticSettingsPatch, SemanticSettingsStore
from namisync.interfaces import cli
from namisync.interfaces.cli import (
    EXIT_FAILED,
    EXIT_REFUSED,
    EXIT_SUCCESS,
    EXIT_USAGE,
    main,
)
from namisync.interfaces.service import NamiSyncService


# A right-to-left override and a C1 control (NEL), both legal in NTFS names.
_BIDI = "bidi\u202eright.txt"
_C1 = "next\x85line.txt"


class _NoInput(io.StringIO):
    def readline(self, *args) -> str:
        raise AssertionError("the command read standard input")


def _cli(*arguments: str) -> tuple[int, str, str]:
    stdout = io.StringIO()
    stderr = io.StringIO()
    code = main(list(arguments), stdin=_NoInput(), stdout=stdout, stderr=stderr)
    return code, stdout.getvalue(), stderr.getvalue()


def _result(code: int, output: str, errors: str) -> dict:
    """The one result object, after checking both streams are machine output."""

    # ASCII-escaped JSON: no raw control, bidirectional or other non-ASCII text.
    assert output.isascii() and errors.isascii(), (output, errors)
    assert output.endswith("\n") and output.count("\n") == 1, output
    result = json.loads(output)
    assert type(result) is dict
    assert result["schema"] == "namisync.result"
    assert result["version"] == 1
    assert result["exit_code"] == code
    waiting = set()
    for line in errors.splitlines():
        event = json.loads(line)
        if event["type"] == "wait":
            session = event["session_id"]
            assert event == {"type": "wait", "session_id": session, "reason": "another-process"}
            assert session not in waiting
            waiting.add(session)
            continue
        assert event["type"] == "event"
        assert type(event["schema_version"]) is int
    return result


def _json(*arguments: str) -> tuple[int, dict, str]:
    code, output, errors = _cli(*arguments)
    return code, _result(code, output, errors), errors


def _roots(tmp_path: Path) -> tuple[Path, Path]:
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    target.mkdir()
    return source, target


def _texts(result: dict) -> str:
    return "\n".join(message["text"] for message in result["messages"])


def test_sync_plan_only_then_commit_keeps_hostile_names_exact(tmp_path: Path) -> None:
    source, target = _roots(tmp_path)
    (source / _BIDI).write_text("bidi", encoding="utf-8")
    (source / _C1).write_text("c1", encoding="utf-8")
    (target / "old.txt").write_text("old", encoding="utf-8")
    operations = tmp_path / "operations.jsonl"
    databases = _databases(tmp_path)

    code, planned, events = _json(
        "sync", str(source), str(target), "--json", "--plan-only",
        "--operations-file", str(operations), *databases,
    )

    assert code == EXIT_SUCCESS, planned
    assert planned["command"] == "sync" and planned["reason"] is None
    review = planned["review"]
    assert review["readiness"] == "ready"
    assert review["operation_count"] == 3
    assert review["operations_by_kind"] == {
        "copy": {"count": 2, "bytes": "6"}, "trash": {"count": 1, "bytes": "0"},
    }
    assert review["selection"] == {
        "runnable": 3, "blocked": 0, "deferred": 0, "skipped": 0, "exclusions": [],
    }
    destructive = review["destructive"]
    assert destructive["counts"]["trash"] == destructive["total"] == 1
    assert [op["target_path"] for op in destructive["operations"]] == ["old.txt"]
    assert destructive["omitted"] == 0
    assert planned["token"].startswith("ns1.")
    assert planned["operations_file"] == {"path": str(operations), "operations": 3}
    lines = operations.read_text(encoding="ascii").splitlines()
    assert len(lines) == review["operation_count"]
    assert {json.loads(line)["target_path"] for line in lines} == {
        _BIDI, _C1, "old.txt",
    }
    assert all(json.loads(line)["operation_id"] for line in lines)
    assert events, "the plan session's events reach standard error"
    assert list(target.iterdir()) == [target / "old.txt"]

    code, committed, _events = _json(
        "sync", str(source), str(target), "--json", "--commit", planned["token"],
        *databases,
    )

    assert code == EXIT_SUCCESS, committed
    assert committed["commit"] == {"outcome": "match", "executing": 3}
    assert committed["result"]["headline"] == "success"
    paths = {item["path"] for item in committed["execution"]["items"]}
    assert paths == {_BIDI, _C1, "old.txt"}
    assert (target / _BIDI).read_text(encoding="utf-8") == "bidi"
    # Human text in messages is exact too: no [U+XXXX] markers under --json.
    assert "[U+" not in _texts(committed)


@pytest.mark.parametrize("saved", [False, True])
@pytest.mark.parametrize("verify", [False, True])
def test_sync_commit_verifies_only_on_request_despite_saved_setting_change(
    tmp_path: Path, saved: bool, verify: bool,
) -> None:
    source, target = _roots(tmp_path)
    (source / "one.bin").write_bytes(b"payload")
    settings = SemanticSettingsStore(tmp_path / "settings.json")
    sync = ("sync", str(source), str(target), "--json", *_databases(tmp_path))
    settings.commit(SemanticSettingsPatch(verify_after_execute=saved))
    assert settings.read().verify_after_execute is saved
    code, planned, _ = _json(*sync, "--plan-only")
    assert code == EXIT_SUCCESS, planned

    settings.commit(SemanticSettingsPatch(verify_after_execute=not saved))
    assert settings.read().verify_after_execute is not saved
    flags = ("--verify-after-copy",) if verify else ()
    code, committed, _ = _json(*sync, "--commit", planned["token"], *flags)
    assert code == EXIT_SUCCESS, committed
    assert committed["commit"] == {"outcome": "match", "executing": 1}
    assert (target / "one.bin").read_bytes() == b"payload"
    result = committed["result"]
    assert result["integrity"] == ("verified" if verify else "not-run")
    assert [(p["phase"], p["status"]) for p in result["phases"]] == (
        [("execute", "completed"), ("verify", "completed")] if verify else []
    )


def test_sync_json_needs_plan_only_or_commit_and_reads_no_input(tmp_path: Path) -> None:
    source, target = _roots(tmp_path)
    (source / "a.txt").write_text("alpha", encoding="utf-8")

    code, result, _events = _json(
        "sync", str(source), str(target), "--json", *_databases(tmp_path),
    )

    assert code == EXIT_USAGE
    assert (result["reason"], result["reason_detail"]) == (
        "usage", "json-needs-plan-only-or-commit",
    )
    assert "--plan-only or --commit" in _texts(result)
    assert not (tmp_path / "ledger.db").exists()
    assert list(target.iterdir()) == []


def test_sync_json_refusals_and_usage_errors_are_one_result(tmp_path: Path) -> None:
    source, target = _roots(tmp_path)
    (source / "a.txt").write_text("alpha", encoding="utf-8")
    databases = _databases(tmp_path)
    _code, planned, _events = _json(
        "sync", str(source), str(target), "--json", "--plan-only", *databases,
    )
    (source / "b.txt").write_text("bravo", encoding="utf-8")

    code, refused, _events = _json(
        "sync", str(source), str(target), "--json", "--commit", planned["token"],
        *databases,
    )

    assert code == EXIT_REFUSED
    assert (refused["reason"], refused["reason_detail"]) == (
        "commit-mismatch", "plan-fingerprint",
    )
    assert refused["commit"]["outcome"] == "mismatch"
    assert refused["commit"]["reviewed"]["plan_fingerprint"] == planned["review"]["fingerprint"]
    assert "Commit refused: The plan changed" in _texts(refused)
    assert list(target.iterdir()) == []

    code, unreadable, _events = _json(
        "sync", str(source), str(target), "--json", "--commit", "ns1.secret",
        *databases,
    )
    assert code == EXIT_USAGE
    assert unreadable["reason_detail"] == "commit-token-unreadable"
    assert "secret" not in _texts(unreadable)

    code, usage, _events = _json("sync", "--json", "--plan-only", str(source))
    assert code == EXIT_USAGE
    assert usage["reason"] == "usage" and usage["command"] == "sync"
    assert "the following arguments are required" in _texts(usage)


def test_a_fully_blocked_plan_reports_its_exclusions_and_no_token(tmp_path: Path) -> None:
    source, target = _roots(tmp_path)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    _winapi.CreateJunction(str(elsewhere), str(source / "link"))
    operations = tmp_path / "ops.jsonl"

    code, result, _events = _json(
        "sync", str(source), str(target), "--json", "--plan-only",
        "--operations-file", str(operations), *_databases(tmp_path),
    )

    assert code == EXIT_REFUSED
    assert result["reason"] == "nothing-can-run"
    assert result["review"]["readiness"] == "nothing-can-run"
    assert result["review"]["selection"] == {
        "runnable": 0, "blocked": 1, "deferred": 0, "skipped": 0,
        "exclusions": [{"outcome": "blocked", "reason": "unsupported", "count": 1}],
    }
    assert "token" not in result
    assert result["operations_file"]["operations"] == 1
    assert len(operations.read_text(encoding="ascii").splitlines()) == 1


@pytest.mark.parametrize(
    "place",
    ("in-source", "in-target", "ledger", "ledger-wal", "history-claim", "settings"),
)
def test_operations_file_inside_a_root_or_on_a_database_is_refused(
    tmp_path: Path, place: str,
) -> None:
    source, target = _roots(tmp_path)
    (source / "a.txt").write_text("alpha", encoding="utf-8")
    path = {
        "in-source": source / "ops.jsonl",
        "in-target": target / "nested" / ".." / "ops.jsonl",
        "ledger": tmp_path / "LEDGER.db",
        "ledger-wal": tmp_path / "ledger.db-wal",
        "history-claim": tmp_path / "history.db.claim",
        "settings": tmp_path / "settings.json",
    }[place]

    code, result, _events = _json(
        "sync", str(source), str(target), "--json", "--plan-only",
        "--operations-file", str(path), *_databases(tmp_path),
    )

    assert code == EXIT_USAGE, result
    assert (result["reason"], result["reason_detail"]) == (
        "input", "operations-file-refused",
    )
    assert "operations_file" not in result and "token" not in result
    assert not Path(str(path)).exists()
    assert sorted(entry.name for entry in tmp_path.iterdir()) == ["source", "target"]


def test_operations_file_needs_json_plan_only(tmp_path: Path) -> None:
    source, target = _roots(tmp_path)
    path = tmp_path / "ops.jsonl"

    code, output, errors = _cli(
        "sync", str(source), str(target), "--plan-only",
        "--operations-file", str(path), *_databases(tmp_path),
    )
    assert code == EXIT_USAGE
    assert output == ""
    assert errors.startswith("Input error: --operations-file needs --json and --plan-only.\n")

    code, result, _events = _json(
        "sync", str(source), str(target), "--json", "--commit", "ns1.x",
        "--operations-file", str(path), *_databases(tmp_path),
    )
    assert code == EXIT_USAGE
    assert result["reason_detail"] == "operations-file-needs-json-plan-only"
    assert not path.exists()


def test_destructive_operations_are_listed_up_to_the_bound(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(cli, "REVIEW_DESTRUCTIVE_LIST_BOUND", 2)
    source, target = _roots(tmp_path)
    for name in ("a.txt", "b.txt", "c.txt"):
        (target / name).write_text(name, encoding="utf-8")
    operations = tmp_path / "ops.jsonl"

    code, result, _events = _json(
        "sync", str(source), str(target), "--json", "--plan-only",
        "--deletion-policy", "trash", "--operations-file", str(operations),
        *_databases(tmp_path),
    )

    assert code == EXIT_SUCCESS, result
    destructive = result["review"]["destructive"]
    assert destructive["total"] == 3 and destructive["bound"] == 2
    assert [op["target_path"] for op in destructive["operations"]] == ["a.txt", "b.txt"]
    assert destructive["omitted"] == 1
    trashed = [
        json.loads(line) for line in operations.read_text(encoding="ascii").splitlines()
    ]
    assert [op["target_path"] for op in trashed if op["kind"] == "trash"] == [
        "a.txt", "b.txt", "c.txt",
    ]


def test_location_commands_report_results_refusals_and_usage(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    (root / _BIDI).write_text("bidi", encoding="utf-8")
    (root / _C1).write_text("c1", encoding="utf-8")
    databases = _databases(tmp_path)

    code, inventory, _events = _json("inventory", str(root), "--json", *databases)
    assert code == EXIT_SUCCESS, inventory
    assert inventory["result"]["headline"] in {"success", "all-noop"}
    assert {row["path"] for row in inventory["rows"]} == {_BIDI, _C1}
    location_id = inventory["location"]["location_id"]

    code, baseline, _events = _json("baseline", str(root), "--json", *databases)
    assert code == EXIT_SUCCESS, baseline
    code, verify, _events = _json(
        "verify", "--location-id", str(location_id), "--json", *databases,
    )
    assert code == EXIT_SUCCESS, verify
    assert {item["path"] for item in verify["items"]} == {_BIDI, _C1}

    code, unknown, _events = _json("verify", "--run", "no-such-run", "--json", *databases)
    assert code == EXIT_REFUSED
    assert (unknown["reason"], unknown["reason_detail"]) == ("run-scope-refused", "unknown-run")
    assert unknown["run_scope"]["refusal"] == "unknown-run"

    code, selector, _events = _json("inventory", "--json", *databases)
    assert code == EXIT_USAGE
    assert selector["reason_detail"] == "location-selector"

    code, usage, _events = _json("rebaseline", str(root), "--json", *databases)
    assert code == EXIT_USAGE
    assert (usage["command"], usage["reason"]) == ("rebaseline", "usage")


def test_history_reports_runs_detail_and_refusals(tmp_path: Path) -> None:
    source, target = _roots(tmp_path)
    (source / _BIDI).write_text("bidi", encoding="utf-8")
    databases = _databases(tmp_path)
    _code, planned, _events = _json(
        "sync", str(source), str(target), "--json", "--plan-only", *databases,
    )
    _code, committed, _events = _json(
        "sync", str(source), str(target), "--json", "--commit", planned["token"],
        *databases,
    )
    run = committed["execution"]["run"]

    code, listing, _events = _json("history", "--json", *databases)
    assert code == EXIT_SUCCESS
    assert [entry["run_token"] for entry in listing["runs"]] == [run]
    assert listing["runs"][0]["earlier_related_run"] is None
    assert listing["runs"][0]["later_related_run"] is None

    code, detail, _events = _json("history", run, "--json", *databases)
    assert code == EXIT_SUCCESS
    assert detail["run"]["headline"] == "success"
    assert detail["run"]["earlier_related_run"] is None
    assert detail["run"]["later_related_run"] is None
    assert [entry["item"]["path"] for entry in detail["items"]] == [_BIDI]

    code, unknown, _events = _json("history", "nope", "--json", *databases)
    assert code == EXIT_USAGE and unknown["reason"] == "unknown-run"

    code, usage, _events = _json("history", "--json", "--limit", "0", *databases)
    assert code == EXIT_USAGE and usage["reason"] == "usage"


@pytest.mark.parametrize(("command", "detail"), [
    (("restore", "ledger", "absent.db"), "backup-not-a-file"),
    (("reset", "ledger"), "json-needs-review-only-or-commit"),
    (("reset", "ledger", "--commit", "bad"), "reset-token-unreadable"),
])
def test_maintenance_rejects_invalid_input_before_service_creation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, command, detail,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cli, "NamiSyncService", lambda *_: pytest.fail("service created"))
    code, result, _ = _json(*command, "--json", *_databases(tmp_path))
    assert code == EXIT_USAGE
    assert result["reason_detail"] == detail


def test_maintenance_commands_report_results_and_refusals(tmp_path: Path) -> None:
    databases = _databases(tmp_path)

    code, empty, _events = _json("check", "--json", *databases)
    assert code == EXIT_SUCCESS and empty["reason"] == "no-databases"
    code, nothing, _events = _json("backup", "--json", *databases)
    assert code == EXIT_REFUSED and nothing["reason"] == "no-databases"
    code, missing, _events = _json(
        "restore", "ledger", str(tmp_path / "none.db"), "--json", *databases,
    )
    assert code == EXIT_USAGE and missing["reason_detail"] == "backup-not-a-file"

    root = tmp_path / "root"
    root.mkdir()
    assert _json("inventory", str(root), "--json", *databases)[0] == EXIT_SUCCESS
    code, checked, _events = _json("check", "--json", *databases)
    assert code == EXIT_SUCCESS
    assert [(entry["role"], entry["state"]) for entry in checked["checks"]] == [
        ("ledger", "ok"), ("history", "ok"),
    ]
    code, backed, _events = _json("backup", "--json", *databases)
    assert code == EXIT_SUCCESS
    backup = next(entry["path"] for entry in backed["backups"] if entry["role"] == "ledger")
    code, restored, _events = _json("restore", "ledger", backup, "--json", *databases)
    assert code == EXIT_SUCCESS, restored
    assert restored["restore"]["role"] == "ledger"
    # The backups themselves are not in check's files.
    code, checked, _events = _json("check", "--json", *databases)
    assert code == EXIT_SUCCESS
    assert checked["files"] == [
        {"role": role, "temporaries": [], "migration_backups": [], "archives": [], "set_aside": []}
        for role in ("ledger", "history")
    ]

    code, usage, _events = _json("check", "--json", "--bogus")
    assert code == EXIT_USAGE and usage["command"] == "check"


def test_rejected_vectors_and_help_are_one_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    code, refused, _events = _json("sync", "--json", "x" * 70_000)
    assert code == EXIT_USAGE
    assert refused["reason"] == "invalid-request"
    assert _texts(refused) == "Invalid command request."

    monkeypatch.setenv("FORCE_COLOR", "1")
    code, helped, _events = _json("verify", "--json", "--help")
    assert code == EXIT_SUCCESS and helped["reason"] == "help"
    assert "--run RUN" in _texts(helped)
    assert "\x1b" not in _texts(helped)


def test_text_that_is_not_unicode_is_refused_not_emitted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    def unreadable(*_args, **_kwargs):
        raise RuntimeError("history at C:\\lone\udc80surrogate is unreadable")

    monkeypatch.setattr(NamiSyncService, "list_history_page", unreadable)

    code, result, _events = _json("history", "--json", *_databases(tmp_path))

    assert code == EXIT_FAILED
    assert result["reason"] == "history-unreadable"
    assert result["text_refused"] is True
    assert result["messages"] == []


def test_real_process_plan_only_json(tmp_path: Path) -> None:
    source, target = _roots(tmp_path)
    (source / _BIDI).write_text("real argv", encoding="utf-8")

    completed = subprocess.run(
        [
            sys.executable, "-m", "namisync", "sync", str(source), str(target),
            "--json", "--plan-only", *_databases(tmp_path),
        ],
        cwd=Path(__file__).parents[2],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=False,
    )

    output = completed.stdout.decode("ascii")
    errors = completed.stderr.decode("ascii")
    result = _result(completed.returncode, output, errors)
    assert completed.returncode == EXIT_SUCCESS, (output, errors)
    assert result["review"]["destructive"]["total"] == 0
    assert result["token"].startswith("ns1.")
    assert errors, "events reach standard error"


# M2-B12c review F1/F2: the operations file's place is decided by identity
# (core.place_identity), so no spelling of a database file, settings.json or
# a place inside a root is written.
_SPELLINGS = ("extended", "extended-unc", "localhost", "127.0.0.1", "case", "short")


def _tree(home: Path) -> dict[str, bytes]:
    return {
        str(path.relative_to(home)): path.read_bytes()
        for path in sorted(home.rglob("*")) if path.is_file()
    }


@pytest.fixture(scope="module")
def aliased_pair(tmp_path_factory: pytest.TempPathFactory):
    """A long-named folder holding both roots, a used database pair and settings."""

    patch = pytest.MonkeyPatch()
    aliases = PlaceAliases(tmp_path_factory.mktemp("aliased"), patch)
    home = aliases.home
    source, target = home / "source", home / "target"
    source.mkdir()
    target.mkdir()
    (source / "a.txt").write_text("alpha", encoding="utf-8")
    databases = (
        "--database", str(home / "ledger.db"), "--history-database", str(home / "history.db"),
    )
    code, planned, _events = _json(
        "sync", str(source), str(target), "--json", "--plan-only", *databases,
    )
    assert code == EXIT_SUCCESS, planned
    code, committed, _events = _json(
        "sync", str(source), str(target), "--json", "--commit", planned["token"], *databases,
    )
    assert code == EXIT_SUCCESS, committed
    SemanticSettingsStore(home / "settings.json").commit(
        SemanticSettingsPatch(filters=FilterSet(("*.tmp",)))
    )
    yield aliases, source, target, databases
    patch.undo()


def _refused_without_a_write(aliased_pair, path: str) -> dict:
    aliases, source, target, databases = aliased_pair
    before = _tree(aliases.home)

    code, result, _events = _json(
        "sync", str(source), str(target), "--json", "--plan-only",
        "--operations-file", path, *databases,
    )

    assert code == EXIT_USAGE, result
    assert (result["reason"], result["reason_detail"]) == (
        "input", "operations-file-refused",
    )
    assert "operations_file" not in result and "token" not in result
    assert _tree(aliases.home) == before, "a file was written, replaced or created"
    return result


@pytest.mark.parametrize("spelling", _SPELLINGS)
@pytest.mark.parametrize(
    "name",
    ("history.db", "history.db-wal", "history.db.claim", "ledger.db", "settings.json"),
)
def test_operations_file_on_any_spelling_of_a_database_file_is_refused(
    aliased_pair, name: str, spelling: str,
) -> None:
    aliases = aliased_pair[0]
    path = aliases.spell(spelling, aliases.home / name)
    assert (aliases.home / name).exists()

    result = _refused_without_a_write(aliased_pair, path)

    role = "settings file" if name == "settings.json" else name.split(".")[0]
    assert role in _texts(result)


@pytest.mark.parametrize("spelling", ("localhost", "127.0.0.1", "extended-unc"))
@pytest.mark.parametrize("root", ("source", "target"))
def test_operations_file_inside_a_root_through_an_admin_share_is_refused(
    aliased_pair, root: str, spelling: str,
) -> None:
    aliases = aliased_pair[0]
    path = aliases.spell(spelling, aliases.home / root / "ops.jsonl")

    result = _refused_without_a_write(aliased_pair, path)

    assert f"inside the {root} root" in _texts(result)


@pytest.mark.parametrize(
    ("place", "says"),
    (
        ("nul", "Windows device"),
        ("target-nul", "Windows device"),
        ("stream", "stream"),
        ("folder", "is a folder"),
        ("missing-folder", "does not exist"),
    ),
)
def test_operations_file_refusals_say_what_the_path_is(
    tmp_path: Path, place: str, says: str,
) -> None:
    source, target = _roots(tmp_path)
    (tmp_path / "folder").mkdir()
    path = {
        "nul": tmp_path / "nul",
        "target-nul": target / "nul",
        "stream": tmp_path / "ops.jsonl:alt",
        "folder": tmp_path / "folder",
        "missing-folder": tmp_path / "missing" / "ops.jsonl",
    }[place]

    code, result, _events = _json(
        "sync", str(source), str(target), "--json", "--plan-only",
        "--operations-file", str(path), *_databases(tmp_path),
    )

    assert code == EXIT_USAGE, result
    assert result["reason_detail"] == "operations-file-refused"
    text = _texts(result)
    assert says in text and "inside the" not in text, text
    assert sorted(entry.name for entry in tmp_path.iterdir()) == ["folder", "source", "target"]
    assert list(target.iterdir()) == []


def test_real_process_extended_history_operations_file_is_refused_and_history_opens(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    (source / "a.txt").write_text("alpha", encoding="utf-8")
    history = tmp_path / "history.db"

    def namisync(*arguments: str) -> tuple[int, dict]:
        completed = subprocess.run(
            [sys.executable, "-m", "namisync", *arguments, *_databases(tmp_path)],
            cwd=Path(__file__).parents[2],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            check=False,
        )
        output = completed.stdout.decode("ascii")
        errors = completed.stderr.decode("ascii")
        return completed.returncode, _result(completed.returncode, output, errors)

    code, planned = namisync("sync", str(source), str(target), "--json", "--plan-only")
    assert code == EXIT_SUCCESS, planned
    code, committed = namisync(
        "sync", str(source), str(target), "--json", "--commit", planned["token"],
    )
    assert code == EXIT_SUCCESS, committed
    before = history.read_bytes()

    code, refused = namisync(
        "sync", str(source), str(target), "--json", "--plan-only",
        "--operations-file", "\\\\?\\" + str(history),
    )

    assert code == EXIT_USAGE, refused
    assert refused["reason_detail"] == "operations-file-refused"
    assert history.read_bytes() == before
    code, listing = namisync("history", "--json")
    assert code == EXIT_SUCCESS, listing
    assert [run["run_token"] for run in listing["runs"]] == [committed["execution"]["run"]]


# M2-B12c review F3: under --json, whatever ends the command, stdout carries
# exactly one result object and stderr only JSON lines.
@pytest.mark.parametrize(
    ("raised", "reason", "detail"),
    (
        (RuntimeError("boom after planning"), "unexpected-error", "RuntimeError"),
        (KeyboardInterrupt(), "interrupted", None),
    ),
)
def test_an_unexpected_end_under_json_is_one_result(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    raised: BaseException, reason: str, detail: str | None,
) -> None:
    source, target = _roots(tmp_path)
    (source / "a.txt").write_text("alpha", encoding="utf-8")

    def end(*_args, **_kwargs):
        raise raised

    monkeypatch.setattr(NamiSyncService, "get_plan_review", end)

    try:
        code, output, errors = _cli(
            "sync", str(source), str(target), "--json", "--plan-only", *_databases(tmp_path),
        )
    except BaseException as error:  # noqa: BLE001 - the witness is that nothing escapes
        pytest.fail(f"{type(error).__name__} escaped main() under --json")

    result = _result(code, output, errors)
    assert code == EXIT_FAILED
    assert (result["reason"], result["reason_detail"]) == (reason, detail)
    text = _texts(result)
    assert "Not known here: whether a session it started ran" in text
    if reason == "interrupted":
        assert "No cancellation was seen to settle" in text
    else:
        assert "boom after planning" in text
    assert list(target.iterdir()) == []


def test_an_unexpected_error_without_json_is_unchanged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    source, target = _roots(tmp_path)

    def boom(*_args, **_kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(NamiSyncService, "get_plan_review", boom)

    with pytest.raises(RuntimeError, match="boom"):
        _cli("sync", str(source), str(target), "--plan-only", *_databases(tmp_path))


def test_history_admission_refusal_carries_its_type(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    def busy(*_args, **_kwargs):
        raise DatabaseBusyError("history is busy")

    monkeypatch.setattr(NamiSyncService, "list_history_page", busy)

    code, result, _events = _json("history", "--json", *_databases(tmp_path))

    assert code == EXIT_REFUSED
    assert (result["reason"], result["reason_detail"]) == (
        "history-admission-refused", "DatabaseBusyError",
    )


@pytest.mark.parametrize(
    ("value", "reason"), (("lone \udc80", "text-refused"), (object(), "unrepresentable")),
)
def test_an_omitted_event_says_why(value: object, reason: str) -> None:
    events = io.StringIO()
    report = cli._JsonReport(events, "sync")

    report.event(SimpleNamespace(
        session_id="s1", sequence=7, at="2026-12-14T00:00:00+00:00",
        schema_version=1, body_type="Progress", body={"current_path": value},
    ))

    assert json.loads(events.getvalue()) == {
        "type": "event-omitted", "session_id": "s1", "seq": 7, "reason": reason,
    }
