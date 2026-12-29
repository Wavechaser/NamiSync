"""`sync` operation selection and per-run plan options (M2-B12d)."""

from __future__ import annotations

import _winapi
import io
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from tests.interfaces._cli_output import diagnostics

from namisync.interfaces.cli import (
    EXIT_PARTIAL,
    EXIT_REFUSED,
    EXIT_SUCCESS,
    EXIT_USAGE,
    main,
)
from namisync.interfaces.command_ingress import MAX_COMMAND_ENVELOPE_BYTES
from namisync.interfaces.service import (
    NamiSyncService,
    PlanOptionOverrides,
    PreservationSettingsView,
    SemanticSettingsPatchView,
    SetupOptionsView,
    _setup_sync_options,
)


_TOKEN_LINE = "Commit token: "
_OPERATION = re.compile(
    r"^  (?P<kind>\w+) +(?:.* -> )?(?P<target>.*) \[[^;]+; \d+ bytes; "
    r"id=(?P<id>[0-9a-f]{32})\](?: (?P<exclusion>\S+))?$"
)


class _NoInput(io.StringIO):
    def readline(self, *args) -> str:
        raise AssertionError("the command read standard input")


def _pair(tmp_path: Path) -> tuple[Path, Path, Path, Path]:
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    target.mkdir()
    return source, target, tmp_path / "ledger.db", tmp_path / "history.db"


def _arguments(source: Path, target: Path, ledger: Path, *extra: str) -> list[str]:
    return [
        "sync", str(source), str(target), *extra,
        "--database", str(ledger),
        "--history-database", str(ledger.with_name("history.db")),
    ]


def _sync(
    source: Path, target: Path, ledger: Path, *extra: str, stdin: io.StringIO | None = None,
) -> tuple[int, str, str]:
    stdout = io.StringIO()
    stderr = io.StringIO()
    code = main(
        _arguments(source, target, ledger, *extra),
        stdin=_NoInput() if stdin is None else stdin,
        stdout=stdout,
        stderr=stderr,
    )
    return code, stdout.getvalue(), diagnostics(stderr.getvalue())


def _token(output: str) -> str:
    (line,) = [line for line in output.splitlines() if line.startswith(_TOKEN_LINE)]
    return line.removeprefix(_TOKEN_LINE)


def _digest(output: str) -> str:
    (line,) = [line for line in output.splitlines() if line.startswith("Selection digest: ")]
    return line.removeprefix("Selection digest: ")


def _operations(output: str) -> dict[str, tuple[str, str, str | None]]:
    """Each reviewed operation's target, by target: (kind, id, exclusion)."""

    found = {}
    for line in output.splitlines():
        match = _OPERATION.match(line)
        if match:
            found[match["target"]] = (match["kind"], match["id"], match["exclusion"])
    return found


def _three_files(tmp_path: Path) -> tuple[Path, Path, Path, dict[str, str]]:
    source, target, ledger, _history = _pair(tmp_path)
    for name in ("a.txt", "b.txt", "c.txt"):
        (source / name).write_text(name, encoding="utf-8")
    code, output, errors = _sync(source, target, ledger, "--plan-only")
    assert code == EXIT_SUCCESS, (output, errors)
    ids = {name: op_id for name, (_kind, op_id, _x) in _operations(output).items()}
    assert sorted(ids) == ["a.txt", "b.txt", "c.txt"]
    return source, target, ledger, ids


def test_spellings_of_one_selection_share_a_digest_and_the_commit_matches(
    tmp_path: Path,
) -> None:
    source, target, ledger, ids = _three_files(tmp_path)
    id_file = tmp_path / "ids.txt"
    id_file.write_text(f"\n  {ids['b.txt']}\r\n{ids['a.txt']}\n\n", encoding="utf-8-sig")

    spellings = (
        ("--select-op", ids["a.txt"], "--select-op", ids["b.txt"]),
        ("--select-op", ids["b.txt"], "--select-op", ids["a.txt"]),
        ("--select-op-file", str(id_file)),
        ("--exclude-op", ids["c.txt"]),
        ("--exclude-path", "C.TXT"),
        ("--select-path", "a.txt", "--select-op", ids["b.txt"]),
    )
    reviews = [_sync(source, target, ledger, "--plan-only", *spelling) for spelling in spellings]

    assert {code for code, _out, _err in reviews} == {EXIT_SUCCESS}, reviews
    assert len({_digest(output) for _code, output, _err in reviews}) == 1
    first = reviews[0][1]
    assert "Selection: runnable=2; blocked=0; deferred=0; skipped=1" in first
    assert _operations(first)["c.txt"][2] == "SKIPPED=user-deselected"
    assert _token(first).endswith(".2")

    code, output, errors = _sync(
        source, target, ledger, "--commit", _token(first), "--select-op-file", str(id_file),
    )

    assert code == EXIT_SUCCESS, (output, errors)
    assert (
        "Commit token matches this plan and selection; executing 2 reviewed "
        "operation(s).\n"
    ) in output
    assert sorted(path.name for path in target.iterdir()) == ["a.txt", "b.txt"]


@pytest.mark.parametrize(
    ("commit_selection", "message"),
    (
        (
            (),
            "The plan matches, but this command selects 3 operation(s) and you reviewed 1.",
        ),
        (
            ("--select-path", "b.txt"),
            "The plan matches, and this command selects the same number of "
            "operations (1), but a different set.",
        ),
    ),
    ids=("flags-left-out", "another-set"),
)
def test_a_different_selection_at_commit_is_refused_naming_counts(
    tmp_path: Path, commit_selection: tuple[str, ...], message: str
) -> None:
    source, target, ledger, ids = _three_files(tmp_path)
    _code, planned, _errors = _sync(
        source, target, ledger, "--plan-only", "--select-op", ids["a.txt"],
    )

    code, output, errors = _sync(
        source, target, ledger, "--commit", _token(planned), *commit_selection,
    )

    assert code == EXIT_REFUSED, (output, errors)
    assert errors == (
        f"Commit refused: {message}\n"
        "Give --commit the same --select-* and --exclude-* options, and the same "
        "id files, as the command that printed the token.\n"
        "Nothing was executed. Run the same sync command with --plan-only to "
        "review the current plan, then commit its token.\n"
    )
    assert list(target.iterdir()) == []
    # A fresh pair stays absent until a commit is admitted.
    assert not ledger.exists()
    assert not ledger.with_name("history.db").exists()


def _blocked_plan(tmp_path: Path) -> tuple[Path, Path, Path, str, str]:
    source, target, ledger, _history = _pair(tmp_path)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    _winapi.CreateJunction(str(elsewhere), str(source / "link"))
    (source / "free.txt").write_text("free", encoding="utf-8")
    _code, output, _errors = _sync(source, target, ledger, "--plan-only")
    operations = _operations(output)
    assert operations["link"][2] == "BLOCKED=unsupported", output
    return source, target, ledger, operations["link"][1], operations["free.txt"][1]


@pytest.mark.parametrize("option", ("--select-op", "--exclude-op"))
@pytest.mark.parametrize("mode", (("--plan-only",), ()))
def test_a_safety_excluded_id_is_refused_with_guidance(
    tmp_path: Path, option: str, mode: tuple[str, ...]
) -> None:
    source, target, ledger, blocked, free = _blocked_plan(tmp_path)

    code, output, errors = _sync(
        source, target, ledger, *mode, option, blocked, "--select-op" if option == "--exclude-op" else "--exclude-op", free,
    )

    assert code == EXIT_REFUSED, (output, errors)
    assert "NamiSync reviewed sync plan" not in output
    assert errors == (
        "Selection refused: the plan already leaves out 1 of the operations "
        "named, so they can be neither selected nor excluded:\n"
        f"  {blocked} BLOCKED=unsupported\n"
        "Blocked and deferred operations never run. Leave these ids out, or "
        "resolve the listed reasons and plan again.\n"
        "Nothing was executed.\n"
    )
    assert list(target.iterdir()) == []
    assert not ledger.exists()


def test_an_unknown_operation_id_is_an_input_error(tmp_path: Path) -> None:
    source, target, ledger, ids = _three_files(tmp_path)
    unknown = "0" * 32

    code, output, errors = _sync(
        source, target, ledger, "--plan-only",
        "--select-op", ids["a.txt"], "--select-op", unknown,
    )

    assert code == EXIT_USAGE, (output, errors)
    assert "NamiSync reviewed sync plan" not in output
    assert errors.startswith(
        f"Selection refused: this plan has no operation with 1 of the ids given: {unknown}.\n"
    )
    assert errors.endswith("Nothing was executed.\n")


def test_an_id_the_plan_no_longer_has_at_commit_reports_the_changed_plan(
    tmp_path: Path,
) -> None:
    source, target, ledger, ids = _three_files(tmp_path)
    _code, planned, _errors = _sync(
        source, target, ledger, "--plan-only", "--select-op", ids["c.txt"],
    )
    (source / "c.txt").unlink()

    code, output, errors = _sync(
        source, target, ledger, "--commit", _token(planned), "--select-op", ids["c.txt"],
    )

    assert code == EXIT_REFUSED, (output, errors)
    assert errors.startswith("Commit refused: The plan changed since it was reviewed")
    assert list(target.iterdir()) == []


def test_a_selection_that_selects_nothing_issues_no_token(tmp_path: Path) -> None:
    source, target, ledger, _ids = _three_files(tmp_path)

    code, output, errors = _sync(
        source, target, ledger, "--plan-only", "--select-kind", "update",
    )

    assert code == EXIT_REFUSED, (output, errors)
    assert "Selection: runnable=0; blocked=0; deferred=0; skipped=3" in output
    assert _TOKEN_LINE not in output
    assert errors == (
        "Nothing is selected: this command's selection leaves out every "
        "operation that could run. Change its --select-* and --exclude-* "
        "options, then run it again.\n"
    )


@pytest.mark.parametrize(
    ("extra", "message"),
    (
        (
            ("--trash-on-update", "--no-trash-on-update"),
            "argument --no-trash-on-update: not allowed with argument --trash-on-update",
        ),
        (
            ("--no-preserve-acl", "--preserve-acl"),
            "argument --preserve-acl: not allowed with argument --no-preserve-acl",
        ),
        (
            ("--select-op", "a" * 32, "--exclude-op-file", "{ids}"),
            "Usage error: --select-op and --exclude-op (or their files) both name "
            + "a" * 32 + ".",
        ),
        (
            ("--select-kind", "copy", "--exclude-kind", "copy"),
            "Usage error: --select-kind and --exclude-kind both name copy.",
        ),
        (
            ("--select-path", "a", "--exclude-path", "a"),
            "Usage error: --select-path and --exclude-path both name a.",
        ),
        (
            ("--select-op", "A" * 32),
            "argument --select-op: not an operation id (32 lowercase hexadecimal "
            "digits, as the review lists it)",
        ),
        (("--select-kind", "rename"), "argument --select-kind: invalid choice: 'rename'"),
        (
            ("--select-path", r"..\outside"),
            "Input error: a --select-path or --exclude-path value is not a path "
            "inside a root: relative path has an unsafe component.",
        ),
        (
            ("--exclude", ""),
            "Input error: an --exclude pattern is refused:",
        ),
        (
            ("--select-op-file", "{ids}", "--select-op-file", "{ids}"),
            "Usage error: --select-op-file is given 2 times; it takes one file.\n",
        ),
        (
            ("--exclude-op-file", "{ids}", "--exclude-op-file", "{ids}"),
            "Usage error: --exclude-op-file is given 2 times; it takes one file.\n",
        ),
    ),
    ids=(
        "trash-switch", "acl-switch", "same-id", "same-kind", "same-path",
        "malformed-id", "unknown-kind", "path-outside-root", "empty-pattern",
        "repeated-select-file", "repeated-exclude-file",
    ),
)
def test_conflicting_or_malformed_selection_flags_are_usage_errors(
    tmp_path: Path,
    extra: tuple[str, ...],
    message: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    source, target, ledger, _history = _pair(tmp_path)
    (source / "a.txt").write_text("a", encoding="utf-8")
    ids = tmp_path / "ids.txt"
    ids.write_text("a" * 32 + "\n", encoding="ascii")

    code, output, errors = _sync(
        source, target, ledger, "--plan-only",
        *(str(ids) if value == "{ids}" else value for value in extra),
    )

    assert code == EXIT_USAGE
    assert output == ""
    assert message in errors + capsys.readouterr().err
    assert not ledger.exists()

def _ids_file(path: Path, size: int, op_id: str) -> Path:
    """An id file of exactly ``size`` bytes: one id padded with blank lines."""

    path.write_bytes(op_id.encode("ascii") + b"\n" * (size - len(op_id)))
    return path


def test_an_id_file_shares_the_argument_bound(tmp_path: Path) -> None:
    source, target, ledger, ids = _three_files(tmp_path)
    unknown = "0" * 32
    id_file = tmp_path / "ids.txt"
    arguments = _arguments(source, target, ledger, "--plan-only", "--select-op-file", str(id_file))
    # One separator joins the file to the arguments, as between arguments.
    room = MAX_COMMAND_ENVELOPE_BYTES - len(" ".join(arguments).encode("utf-8")) - 1

    _ids_file(id_file, room, unknown)
    fits = _sync(source, target, ledger, "--plan-only", "--select-op-file", str(id_file))
    _ids_file(id_file, room + 1, unknown)
    over = _sync(source, target, ledger, "--plan-only", "--select-op-file", str(id_file))

    assert fits[0] == EXIT_USAGE and "has no operation with 1 of the ids" in fits[2], fits
    assert over[0] == EXIT_USAGE
    assert over[1] == ""
    assert over[2].startswith(
        "Input error: the file given to --select-op-file and the arguments "
        "together exceed the 65,536-byte request bound;"
    )


@pytest.mark.parametrize(
    ("content", "problem"),
    (
        (b"0123\n", "has a line that is not an operation id (line 1)"),
        ("é".encode("utf-16"), "is not UTF-8 text"),
        (None, "is not an existing file"),
    ),
    ids=("not-an-id", "not-utf8", "missing"),
)
def test_a_malformed_id_file_is_refused_before_anything_opens(
    tmp_path: Path, content: bytes | None, problem: str
) -> None:
    source, target, ledger, _history = _pair(tmp_path)
    (source / "a.txt").write_text("a", encoding="utf-8")
    id_file = tmp_path / "ids.txt"
    if content is not None:
        id_file.write_bytes(content)

    code, output, errors = _sync(
        source, target, ledger, "--plan-only", "--exclude-op-file", str(id_file),
    )

    assert code == EXIT_USAGE
    assert output == ""
    assert errors == (
        f"Input error: the file given to --exclude-op-file {problem}.\n"
        "List one operation id per line (32 lowercase hexadecimal digits, as the "
        "review and the operations file give them). Nothing was opened.\n"
    )


def test_an_empty_select_file_is_refused_not_read_as_the_default(tmp_path: Path) -> None:
    source, target, ledger, _history = _pair(tmp_path)
    (source / "a.txt").write_text("a", encoding="utf-8")
    empty = tmp_path / "empty.txt"
    empty.write_text("\n\n", encoding="utf-8")

    refused = _sync(source, target, ledger, "--plan-only", "--select-op-file", str(empty))
    excluded = _sync(source, target, ledger, "--plan-only", "--exclude-op-file", str(empty))

    assert refused[0] == EXIT_USAGE
    assert refused[2].startswith(
        "Input error: the file given to --select-op-file lists no operation ids, "
        "so it selects nothing.\n"
    )
    # Excluding nothing is the plan's own selection.
    assert excluded[0] == EXIT_SUCCESS, excluded
    assert "Selection: runnable=1; blocked=0; deferred=0\n" in excluded[1]


def _json(*arguments: str) -> tuple[int, dict]:
    stdout = io.StringIO()
    code = main(list(arguments), stdin=_NoInput(), stdout=stdout, stderr=io.StringIO())
    return code, json.loads(stdout.getvalue())


@pytest.mark.parametrize("exclude", [False, True])
def test_sync_reuses_one_preview_for_review_export_and_execution(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, exclude: bool,
) -> None:
    source, target, ledger, _history = _pair(tmp_path)
    (source / "keep.txt").write_bytes(b"keep")
    (source / "folder").mkdir()
    (source / "folder" / "child.txt").write_bytes(b"child")
    (target / "old.txt").write_bytes(b"old")
    operations = tmp_path / "operations.jsonl"
    args = _arguments(source, target, ledger, "--json")
    if exclude:
        args.extend(("--exclude-kind", "mkdir", "--exclude-kind", "trash"))

    previews = []
    build = NamiSyncService._selection_preview_locked

    def record_preview(*args):
        preview = build(*args)
        previews.append(preview)
        return preview

    monkeypatch.setattr(NamiSyncService, "_selection_preview_locked", record_preview)
    code, planned = _json(*args, "--plan-only", "--operations-file", str(operations))
    assert code == EXIT_SUCCESS, planned
    (preview,) = previews
    assert preview.revision == (1 if exclude else 0)
    review = planned["review"]
    assert review["selection_digest"] == preview.selection_digest
    assert preview.required_bytes == ("4" if exclude else "9")
    assert review["capacity"]["required_bytes"] == preview.required_bytes
    assert review["destructive"]["total"] == (0 if exclude else 1)
    assert [op["target_path"] for op in review["destructive"]["operations"]] == (
        [] if exclude else ["old.txt"]
    )
    rows = [json.loads(line) for line in operations.read_text(encoding="ascii").splitlines()]
    assert [
        (row["operation_id"], row["selection_outcome"], row["selection_reason"])
        for row in rows
    ] == [(op.operation_id, op.outcome, op.reason) for op in preview.operations]
    assert {row["selection_reason"] for row in rows} == (
        {None, "user-deselected", "blocked-dependency"} if exclude else {None}
    )

    previews.clear()
    code, committed = _json(*args, "--commit", planned["token"])
    assert code == (EXIT_PARTIAL if exclude else EXIT_SUCCESS), committed
    (execution_preview,) = previews
    assert execution_preview.revision == preview.revision
    assert committed["review"]["selection_digest"] == preview.selection_digest
    assert committed["commit"] == {"outcome": "match", "executing": 1 if exclude else 4}
    assert (target / "keep.txt").read_bytes() == b"keep"
    assert (target / "old.txt").exists() is exclude
    assert (target / "folder" / "child.txt").exists() is not exclude


def test_json_review_and_operations_file_reflect_the_selection(tmp_path: Path) -> None:
    source, target, ledger, ids = _three_files(tmp_path)
    operations = tmp_path / "operations.jsonl"

    code, planned = _json(
        *_arguments(source, target, ledger, "--json", "--plan-only",
                    "--select-op", ids["a.txt"], "--operations-file", str(operations)),
    )

    review = planned["review"]
    assert code == EXIT_SUCCESS, planned
    assert review["selection"] == {
        "runnable": 1, "blocked": 0, "deferred": 0, "skipped": 2,
        "exclusions": [{"outcome": "skipped", "reason": "user-deselected", "count": 2}],
    }
    lines = [json.loads(line) for line in operations.read_text(encoding="ascii").splitlines()]
    # The file stays the complete plan, each line with its selection outcome.
    assert len(lines) == review["operation_count"] == 3
    assert {line["operation_id"]: line["selection_outcome"] for line in lines} == {
        ids["a.txt"]: None, ids["b.txt"]: "skipped", ids["c.txt"]: "skipped",
    }

    code, refused = _json(
        *_arguments(source, target, ledger, "--json", "--plan-only", "--select-op", "1" * 32),
    )
    assert (code, refused["reason"], refused["reason_detail"]) == (
        EXIT_USAGE, "selection-refused", "unknown-operation",
    )
    assert refused["selection_refused"] == {"unknown": ["1" * 32], "excluded": []}

    code, committed = _json(
        *_arguments(source, target, ledger, "--json", "--commit", planned["token"],
                    "--select-op", ids["a.txt"]),
    )
    assert code == EXIT_SUCCESS, committed
    assert committed["commit"] == {"outcome": "match", "executing": 1}
    assert committed["review"]["selection"]["skipped"] == 2
    assert [path.name for path in target.iterdir()] == ["a.txt"]


def test_json_commit_mismatch_has_no_current_selection_it_could_not_apply(
    tmp_path: Path,
) -> None:
    source, target, ledger, ids = _three_files(tmp_path)
    for name in ("d.txt", "e.txt"):
        (source / name).write_text(name, encoding="utf-8")
    code, planned = _json(
        *_arguments(source, target, ledger, "--json", "--plan-only",
                    "--select-op", ids["a.txt"], "--select-op", ids["b.txt"]),
    )
    assert code == EXIT_SUCCESS, planned

    # The selection applies, so the current selection is this command's.
    code, other = _json(
        *_arguments(source, target, ledger, "--json", "--commit", planned["token"],
                    "--select-op", ids["a.txt"]),
    )
    assert (code, other["commit"]["difference"]) == (EXIT_REFUSED, "selection-digest")
    assert other["commit"]["current"]["selected_count"] == 1

    # b.txt is gone, so the selection cannot apply: the plan difference is
    # reported, and current carries no selection rather than the plan's default.
    (source / "b.txt").unlink()
    code, changed = _json(
        *_arguments(source, target, ledger, "--json", "--commit", planned["token"],
                    "--select-op", ids["a.txt"], "--select-op", ids["b.txt"]),
    )
    assert (code, changed["reason"]) == (EXIT_REFUSED, "commit-mismatch")
    commit = changed["commit"]
    assert commit["difference"] == "plan-fingerprint"
    assert commit["reviewed"]["selected_count"] == 2
    assert commit["current"]["selection_digest"] is None
    assert commit["current"]["selected_count"] is None
    assert commit["current"]["plan_fingerprint"] != commit["reviewed"]["plan_fingerprint"]
    assert list(target.iterdir()) == []


@pytest.mark.parametrize("family", ("filters", "trash", "preservation", "casing"))
def test_per_run_options_freeze_the_plan_the_desktop_setup_would(
    tmp_path: Path, family: str
) -> None:
    # The CLI's merge and the desktop's complete Setup snapshot give one plan.
    ledger = tmp_path / "ledger.db"
    overrides, setup = {
        "filters": (
            PlanOptionOverrides(exclude=("*.log",)),
            {"filters": ("*.log", "*.tmp")},
        ),
        "trash": (
            PlanOptionOverrides(trash_on_update=False),
            {"trash_on_update": False},
        ),
        "preservation": (
            PlanOptionOverrides(preserve_created=False, preserve_acl=True),
            {"preservation": PreservationSettingsView(False, False, True)},
        ),
        "casing": (
            PlanOptionOverrides(propagate_source_casing=True),
            {"propagate_source_casing": True},
        ),
    }[family]
    with NamiSyncService(ledger, tmp_path / "history.db") as service:
        service.commit_semantic_settings(SemanticSettingsPatchView(filters=("*.tmp",)))
        saved = (tmp_path / "settings.json").read_bytes()
        desktop = service.read_setup_options()
        fields = {
            "filters": desktop.filters,
            "deletion_policy": desktop.deletion_policy,
            "trash_on_update": desktop.trash_on_update,
            "preservation": desktop.preservation,
            "propagate_source_casing": desktop.propagate_source_casing,
            "verify_after_execute": desktop.verify_after_execute,
            **setup,
        }
        expected = _setup_sync_options(
            service.prepare_setup_options(SetupOptionsView(**fields))
        )
        merged = service._runtime.create_plan_request(
            "r", str(tmp_path), str(tmp_path), overrides=overrides,
        ).options

    assert merged == expected
    assert merged != _setup_sync_options(desktop)
    assert (tmp_path / "settings.json").read_bytes() == saved


def test_per_run_options_change_the_review_and_the_run(tmp_path: Path) -> None:
    source, target, ledger, _history = _pair(tmp_path)
    (source / "keep.txt").write_text("old", encoding="utf-8")
    (source / "skip.log").write_text("log", encoding="utf-8")
    seeded = _sync(source, target, ledger, stdin=io.StringIO("execute\n"))
    assert seeded[0] == EXIT_SUCCESS, seeded
    (source / "keep.txt").write_text("new contents", encoding="utf-8")
    (source / "new.log").write_text("log", encoding="utf-8")
    (target / "skip.log").rename(target / "SKIP.LOG")

    default = _sync(source, target, ledger, "--plan-only")[1]
    flags = (
        "--exclude", "new.log", "--no-trash-on-update",
        "--preserve-acl", "--propagate-casing",
    )
    code, overridden, errors = _sync(source, target, ledger, "--plan-only", *flags)

    assert code == EXIT_SUCCESS, (overridden, errors)
    assert "new.log" in _operations(default)
    assert "new.log" not in _operations(overridden)
    assert "Filters: new.log" in overridden
    assert "trash-on-update=disabled" in overridden
    assert "acl=enabled" in overridden and "acl=disabled" in default
    assert _operations(overridden)["skip.log"][0] == "recase"
    assert "recase" not in {kind for kind, _id, _x in _operations(default).values()}
    assert "Warning: 1 update(s) will replace target bytes" in overridden

    # Left out at commit, the options change the plan and the token is refused.
    code, _output, errors = _sync(source, target, ledger, "--commit", _token(overridden))
    assert code == EXIT_REFUSED
    assert "its plan options were not given the same way" in errors
    code, output, errors = _sync(
        source, target, ledger, "--commit", _token(overridden), *flags,
    )
    assert code == EXIT_SUCCESS, (output, errors)
    assert sorted(path.name for path in target.iterdir()) == ["keep.txt", "skip.log"]


def test_settings_stay_byte_identical_after_real_runs_with_per_run_flags(
    tmp_path: Path,
) -> None:
    source, target, ledger, history = _pair(tmp_path)
    (source / "a.txt").write_text("a", encoding="utf-8")
    (source / "b.log").write_text("b", encoding="utf-8")
    with NamiSyncService(ledger, history) as service:
        service.commit_semantic_settings(
            SemanticSettingsPatchView(filters=("*.tmp",), propagate_source_casing=True)
        )
    settings = tmp_path / "settings.json"
    saved = settings.read_bytes()
    flags = (
        "--exclude", "*.log", "--no-trash-on-update", "--no-preserve-created",
        "--preserve-acl", "--no-propagate-casing", "--exclude-kind", "trash",
    )
    work = tmp_path / "cwd"
    work.mkdir()

    def run(*extra: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-m", "namisync", *_arguments(source, target, ledger, *extra, *flags)],
            cwd=work, stdin=subprocess.DEVNULL, text=True, capture_output=True, check=False,
        )

    planned = run("--plan-only")
    assert planned.returncode == EXIT_SUCCESS, (planned.stdout, planned.stderr)
    assert "Filters: *.log, *.tmp" in planned.stdout
    committed = run("--commit", _token(planned.stdout))

    assert committed.returncode == EXIT_SUCCESS, (committed.stdout, committed.stderr)
    assert sorted(path.name for path in target.iterdir()) == ["a.txt"]
    assert settings.read_bytes() == saved
    assert list(work.iterdir()) == []
