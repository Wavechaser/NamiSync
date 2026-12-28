from __future__ import annotations

import io
import json
from contextlib import closing
import os
import re
import sqlite3
import stat
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

import namisync.interfaces.cli as cli_module
from namisync.interfaces.command_ingress import arguments_within_ingress_bound
import namisync.db.contracts as file_contracts
from namisync.core.events import CORE_EVENT_SCHEMA_VERSION, Envelope, ItemOutcome, PhaseChanged
from namisync.core.evidence import Outcome, RecordingStatus
from namisync.core.execution import TaskRecordingIssue, TaskRecordingIssueReason
from namisync.core.preflight import RefusalCode
from namisync.core.integrity import (
    IntegrityOutcome,
    IntegrityReason,
    IntegrityResult,
)
from namisync.core.session import (
    Disposition,
    OperationResult,
    PhaseResult,
    PhaseStatus,
    SessionId,
    SessionRecord,
    SessionState,
)
from namisync.db.claims import acquire_database_claim, hold_maintenance_claims
from namisync.db.history import HistoryContext, HistoryStore
from namisync.db.connections import connect_history_writer, connect_ledger_writer
from namisync.db.schema import initialize_history, initialize_ledger, new_instance_id
from namisync.interfaces.cli import (
    EXIT_CANCELED,
    EXIT_DEGRADED,
    EXIT_FAILED,
    EXIT_MISMATCH,
    EXIT_PARTIAL,
    EXIT_REFUSED,
    EXIT_SUCCESS,
    EXIT_USAGE,
    EXIT_VERIFICATION_INCOMPLETE,
    _exit_for_record,
    _location_selection,
    _render_execution,
    _render_inventory,
    _render_integrity,
    _render_plan,
    _render_result_warnings,
    _render_resolution_error,
    _terminal_items,
    build_parser,
    main,
)
from namisync.interfaces.service import (
    LocationResolutionError,
    LocationResolutionView,
    NamiSyncService,
    PreservationSettingsView,
    SemanticSettingsPatchView,
)
from namisync.modules.executor import NativeFileSystem
from namisync.workflows.models import PlanOperationView
from namisync.workflows.database_maintenance import (
    backup_database_pair,
    restore_database_from_backup,
)
from namisync.workflows.views import result_item_view, session_record_view

from _place_aliases import admin_share
from tests.interfaces._cli_output import diagnostics

from _db_fixtures import (
    FakeClock,
    NOW,
    add_ledger_lineage,
    seed_history_run,
    stored_ledger_instance,
)


_FILESYSTEM_TEXT_CASES = json.loads(
    (Path(__file__).parents[1] / "assets" / "filesystem_text_cases.json").read_text(
        encoding="utf-8"
    )
)


def test_output_escapes_layout_controls_without_literal_marker_collisions() -> None:
    for first, last in _FILESYSTEM_TEXT_CASES["layout_control_ranges"]:
        for codepoint in range(first, last + 1):
            marker = f"[U+{codepoint:04X}]"
            assert cli_module._safe(chr(codepoint)) == marker
            assert cli_module._safe(marker) == "[" + marker
    for case in _FILESYSTEM_TEXT_CASES["examples"]:
        assert cli_module._safe(case["raw"]) == case["cli"]
    preserved = _FILESYSTEM_TEXT_CASES["preserved_text"]
    assert cli_module._safe(preserved) == preserved


@pytest.mark.parametrize("case", _FILESYSTEM_TEXT_CASES["examples"][:5])
def test_argument_errors_escape_external_text(case, capsys) -> None:
    assert main(["sync", "source", "target", "--unknown=" + case["raw"]]) == EXIT_USAGE
    errors = capsys.readouterr().err
    assert "usage: namisync " in errors
    assert "--unknown=" + case["cli"] in errors


@pytest.mark.parametrize("encoding", ("utf-8", "cp1252"))
@pytest.mark.parametrize("errors", ("strict", "replace"))
def test_configuration_diagnostics_preserve_caller_streams(
    monkeypatch: pytest.MonkeyPatch, encoding: str, errors: str,
) -> None:
    def refused_service(*args):
        raise ValueError("日本語 [U+65E5] \u202e")

    monkeypatch.setattr(cli_module, "NamiSyncService", refused_service)
    output_bytes, error_bytes = io.BytesIO(), io.BytesIO()
    output = io.TextIOWrapper(output_bytes, encoding=encoding, errors=errors)
    error_stream = io.TextIOWrapper(error_bytes, encoding=encoding, errors=errors)
    try:
        result = main(["history"], stdout=output, stderr=error_stream)
        output.flush()
        error_stream.flush()
        rendered = error_bytes.getvalue().decode(encoding)
        expected = "日本語" if encoding == "utf-8" else "[U+65E5][U+672C][U+8A9E]"
        assert result == EXIT_USAGE
        assert f"Configuration error: {expected} [[U+65E5] [U+202E]" in rendered
        assert output_bytes.getvalue() == b""
        for stream in (output, error_stream):
            assert stream.encoding == encoding
            assert stream.errors == errors
            assert not stream.closed
    finally:
        output.close()
        error_stream.close()


def test_argument_error_fallback_preserves_encoding_and_control_markers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    buffer = io.BytesIO()
    stream = io.TextIOWrapper(buffer, encoding="cp1252", errors="strict")
    monkeypatch.setattr(sys, "stderr", stream)
    try:
        assert main(["--unknown=日本語[U+65E5]\u202e"]) == EXIT_USAGE
        stream.flush()
        rendered = buffer.getvalue().decode("cp1252")
        assert "--unknown=[U+65E5][U+672C][U+8A9E][[U+65E5][U+202E]" in rendered
        assert stream.encoding == "cp1252" and stream.errors == "strict"
        assert not stream.closed
    finally:
        stream.close()


@pytest.mark.parametrize("operation", ("write", "flush"))
def test_output_encoding_fallback_does_not_swallow_io_failure(operation: str) -> None:
    class UnwritableBuffer(io.BytesIO):
        def write(self, value):
            raise OSError("output unavailable")

    stream = io.TextIOWrapper(
        UnwritableBuffer(), encoding="cp1252", write_through=operation == "write",
    )
    output = cli_module._OutputStream(stream)
    try:
        if operation == "flush":
            output.write("日本語")
            with pytest.raises(OSError, match="output unavailable"):
                output.flush()
        else:
            with pytest.raises(OSError, match="output unavailable"):
                output.write("日本語")
    finally:
        stream.detach().close()


def test_parser_retains_existing_write_failure_handling() -> None:
    class UnwritableBuffer(io.BytesIO):
        def write(self, value):
            raise OSError("output unavailable")

    stream = io.TextIOWrapper(UnwritableBuffer(), encoding="cp1252", write_through=True)
    try:
        build_parser().print_usage(stream)
        assert not stream.closed
    finally:
        stream.detach().close()


@pytest.mark.parametrize("entry", ("module", "console"))
@pytest.mark.parametrize("encoding", ("utf-8", "cp1252"))
def test_real_process_review_results_and_history_escape_layout_controls(
    tmp_path: Path, entry: str, encoding: str,
) -> None:
    source, target = tmp_path / "source", tmp_path / "target"
    source.mkdir()
    target.mkdir()
    cases = _FILESYSTEM_TEXT_CASES["examples"][:2] + [
        _FILESYSTEM_TEXT_CASES["examples"][3],
        {
            "raw": "日本語.txt",
            "cli": "日本語.txt" if encoding == "utf-8" else "[U+65E5][U+672C][U+8A9E].txt",
        },
        {"raw": "[U+65E5].txt", "cli": "[[U+65E5].txt"},
    ]
    for case in cases:
        (source / case["raw"]).write_bytes(b"reviewed bytes")
    prefix = (
        [sys.executable, "-m", "namisync"]
        if entry == "module"
        else [str(Path(sys.executable).with_name("namisync.exe"))]
    )
    ledger, history = tmp_path / "ledger.db", tmp_path / "history.db"
    environment = dict(os.environ, PYTHONIOENCODING=encoding)
    synced = subprocess.run(
        [*prefix, *_arguments(source, target, ledger, history)],
        input="execute\n", text=True, encoding=encoding,
        capture_output=True, check=False, env=environment,
    )
    assert synced.returncode == EXIT_SUCCESS, (synced.stdout, synced.stderr)
    assert diagnostics(synced.stderr) == ""
    for case in cases:
        assert synced.stdout.count(case["cli"]) >= 2
        assert (target / case["raw"]).read_bytes() == b"reviewed bytes"
    assert "\u0085" not in synced.stdout and "\u202e" not in synced.stdout
    with NamiSyncService(ledger, history) as service:
        run_token = service.list_history(1)[0].run_token
    browsed = subprocess.run(
        [*prefix, "history", run_token, "--history-database", str(history)],
        text=True, encoding=encoding, capture_output=True, check=False,
        env=environment,
    )
    assert browsed.returncode == EXIT_SUCCESS, (browsed.stdout, browsed.stderr)
    assert browsed.stderr == ""
    for case in cases:
        assert case["cli"] in browsed.stdout
    assert "\u0085" not in browsed.stdout and "\u202e" not in browsed.stdout


@pytest.mark.parametrize("persistent", (False, True))
def test_history_cold_admission_retries_only_observed_drift(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, persistent: bool,
) -> None:
    history = initialize_history(tmp_path / "history.db")
    shm = Path(f"{history}-shm")
    shm.write_bytes(b"external-index-0")
    validate = file_contracts._validate_connection
    attempts = 0

    def validate_with_external_drift(path, validator, *, immutable):
        nonlocal attempts
        attempts += 1
        if persistent or attempts == 1:
            replacement = tmp_path / "new-index"
            replacement.write_bytes(f"external-index-{attempts}".encode())
            replacement.replace(shm)
        return validate(path, validator, immutable=immutable)

    monkeypatch.setattr(file_contracts, "_validate_connection", validate_with_external_drift)
    stdout, stderr = io.StringIO(), io.StringIO()
    result = cli_module.main(
        ["history", "--history-database", str(history)], stdout=stdout, stderr=stderr,
    )

    assert result == (EXIT_REFUSED if persistent else EXIT_SUCCESS)
    assert attempts == (3 if persistent else 2)
    assert "delete" not in stderr.getvalue().lower()
    if persistent:
        assert "retry" in stderr.getvalue().lower()
        assert stdout.getvalue() == ""
    else:
        assert "No retained history runs." in stdout.getvalue()
        assert stderr.getvalue() == ""


@pytest.mark.parametrize("entry", ("pair", "history"))
@pytest.mark.parametrize("persistent", (False, True))
def test_cli_admission_interleaves_real_sqlite_commits_without_reset_advice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, entry: str, persistent: bool,
) -> None:
    ledger = initialize_ledger(tmp_path / "ledger.db")
    history = initialize_history(tmp_path / "history.db")
    candidate = history if entry == "history" else ledger
    connect = connect_history_writer if entry == "history" else connect_ledger_writer
    validate = file_contracts._validate_connection
    attempts = 0
    mutations = 0
    after_external_write = None
    with closing(connect(candidate)) as writer:
        writer.execute("PRAGMA user_version = 1")

        def validate_then_commit(path, validator, *, immutable):
            nonlocal attempts, mutations, after_external_write
            validate(path, validator, immutable=immutable)
            selected = (
                file_contracts.validate_history_reader_contract if entry == "history" else
                file_contracts.validate_ledger_reader_contract
            )
            if validator is selected:
                attempts += 1
                if persistent or attempts == 1:
                    mutations += 1
                    writer.execute(f"PRAGMA user_version = {mutations + 1}")
                    after_external_write = (
                        candidate.read_bytes(), Path(f"{candidate}-wal").read_bytes(),
                    )

        monkeypatch.setattr(file_contracts, "_validate_connection", validate_then_commit)
        stderr = io.StringIO()
        if entry == "history":
            result = main(["history", "--history-database", str(history)],
                          stdout=io.StringIO(), stderr=stderr)
        else:
            with NamiSyncService(ledger, history) as service:
                result = cli_module._database_refusal(service, io.StringIO(), stderr, roots=())
        assert result == (EXIT_REFUSED if persistent else EXIT_SUCCESS if entry == "history" else None)
        # A pair that does not classify as usable is classified once more under
        # its shared claims, so the pair entry reads twice as often.
        again = 2 if persistent and entry == "pair" else 1
        assert attempts == (3 * again if persistent else 2)
        assert mutations == (3 * again if persistent else 1)
        assert "delete" not in stderr.getvalue().lower()
        if persistent:
            assert "retry" in stderr.getvalue().lower()
        assert (candidate.read_bytes(), Path(f"{candidate}-wal").read_bytes()) == after_external_write
        assert writer.execute("PRAGMA user_version").fetchone()[0] == mutations + 1


@pytest.mark.parametrize("entry", ("pair", "history"))
@pytest.mark.parametrize("failure", ("permission", "sqlite-io", "sqlite-busy", "journal", "schema", "corrupt"))
def test_cli_admission_reset_guidance_requires_confirmed_stable_incompatibility(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, entry: str, failure: str,
) -> None:
    ledger = initialize_ledger(tmp_path / "ledger.db")
    history = initialize_history(tmp_path / "history.db")
    calls = 0
    if failure == "journal":
        Path(f"{history}-journal").write_bytes(b"preserve journal")
    elif failure == "schema":
        with closing(sqlite3.connect(history)) as connection:
            connection.execute("UPDATE schema_metadata SET value = 'wrong' WHERE key = 'format.numeric'")
            connection.commit()
    elif failure == "corrupt":
        history.write_bytes(b"not a SQLite database")
    else:
        error = PermissionError("denied") if failure == "permission" else sqlite3.OperationalError("unavailable")
        if failure != "permission":
            error.sqlite_errorcode = sqlite3.SQLITE_IOERR if failure == "sqlite-io" else sqlite3.SQLITE_BUSY
        validate = file_contracts._validate_connection

        def fail_history(path, validator, *, immutable):
            nonlocal calls
            if validator is file_contracts.validate_history_reader_contract:
                calls += 1
                raise error
            return validate(path, validator, immutable=immutable)

        monkeypatch.setattr(file_contracts, "_validate_connection", fail_history)
    before = {path: path.read_bytes() for path in tmp_path.iterdir()}
    stderr = io.StringIO()
    if entry == "history":
        result = main(["history", "--history-database", str(history)],
                      stdout=io.StringIO(), stderr=stderr)
    else:
        with NamiSyncService(ledger, history) as service:
            result = cli_module._database_refusal(service, io.StringIO(), stderr, roots=())
    assert result == EXIT_REFUSED
    assert ("archive or delete" in stderr.getvalue()) == (failure == "schema")
    if failure == "sqlite-busy":
        assert "retry" in stderr.getvalue() and "permissions" not in stderr.getvalue()
    if failure in ("permission", "sqlite-io"):
        assert "permissions" in stderr.getvalue() and "busy" not in stderr.getvalue()
    if failure == "corrupt":
        assert "The history database is corrupt" in stderr.getvalue()
        assert "Keep both database files and all of their sidecars for inspection" in stderr.getvalue()
        assert "namisync restore history <backup file>" in stderr.getvalue()
    # The pair entry classifies an unusable pair again under its shared claims.
    assert calls == (
        (2 if entry == "pair" else 1)
        if failure in {"permission", "sqlite-io", "sqlite-busy"} else 0
    )
    assert {path: path.read_bytes() for path in tmp_path.iterdir()} == before


def _arguments(source: Path, target: Path, ledger: Path, history: Path) -> list[str]:
    return [
        "sync",
        str(source),
        str(target),
        "--database",
        str(ledger),
        "--history-database",
        str(history),
    ]


def _record_for_result(result: OperationResult):
    return session_record_view(
        SessionRecord(
            SessionId("classification"),
            "sync-execution",
            result.status,
            (),
            None,
            True,
            0,
            NOW,
            ended_at=NOW,
            result=result,
        )
    )


def _exception_items() -> tuple[ItemOutcome, ItemOutcome]:
    return (
        ItemOutcome(
            "blocked",
            "noop",
            "junction",
            Outcome.BLOCKED,
            reason="unsupported",
        ),
        ItemOutcome(
            "withheld",
            "trash",
            "old.bin",
            Outcome.DEFERRED,
            reason="incomplete-scan",
        ),
    )


def test_no_subcommand_prints_usage_and_returns_nonzero() -> None:
    stdout = io.StringIO()
    stderr = io.StringIO()

    result = main([], stdout=stdout, stderr=stderr)

    assert result == EXIT_USAGE
    assert "usage:" in stderr.getvalue()


def test_cli_ingress_bound_uses_complete_utf8_byte_size() -> None:
    exact = ["é" * 32_767, "x"]
    one_byte_over = ["é" * 32_767, "xx"]

    assert arguments_within_ingress_bound(exact) is True
    assert arguments_within_ingress_bound(one_byte_over) is False


def test_cli_ingress_bound_counts_separators() -> None:
    assert arguments_within_ingress_bound(["x" * 65_536]) is True
    assert arguments_within_ingress_bound(
        ["x" * 65_535, ""]
    ) is True
    assert arguments_within_ingress_bound(
        ["x" * 65_536, ""]
    ) is False


@pytest.mark.parametrize(
    "arguments",
    (
        ["history", object()],
        ["history", type("Text", (str,), {})("subclass")],
        ["history", "\ud800"],
    ),
)
def test_cli_ingress_rejects_non_exact_or_unencodable_arguments(
    arguments: list[object],
) -> None:
    stdout = io.StringIO()
    stderr = io.StringIO()

    result = main(arguments, stdout=stdout, stderr=stderr)  # type: ignore[arg-type]

    assert result == EXIT_USAGE
    assert stdout.getvalue() == ""
    assert stderr.getvalue() == "Invalid command request.\n"


def test_cli_ingress_rejects_oversized_content_without_echoing_it() -> None:
    secret = "DO_NOT_ECHO_" + "x" * 65_536
    stdout = io.StringIO()
    stderr = io.StringIO()

    result = main(["history", secret], stdout=stdout, stderr=stderr)

    assert result == EXIT_USAGE
    assert stdout.getvalue() == ""
    assert stderr.getvalue() == "Invalid command request.\n"
    assert "DO_NOT_ECHO" not in stderr.getvalue()


def test_stage5_commands_are_explicit_parser_choices() -> None:
    parser = build_parser()
    choices = next(
        action.choices for action in parser._actions if action.dest == "command"
    )

    assert set(choices) == {
        "sync",
        "history",
        "inventory",
        "baseline",
        "verify",
        "rebaseline",
        "check",
        "backup",
        "restore",
        "reset",
        "settings",
        "recent",
        "locations",
        "missing",
        "forget",
        "purge",
        "prune-history",
    }


def test_location_parser_never_guesses_numeric_root_as_location_id() -> None:
    parser = build_parser()

    by_root = parser.parse_args(
        ["verify", "123", "--path", "a.bin", "--path", "b.bin"]
    )
    by_id = parser.parse_args(["verify", "--location-id", "123"])

    assert by_root.location == "123"
    assert by_root.location_id is None
    assert by_root.selected_paths == ["a.bin", "b.bin"]
    assert _location_selection(by_root) == ("123", None)
    assert by_id.location is None
    assert by_id.location_id == 123
    assert _location_selection(by_id) == (None, 123)


def test_location_command_requires_exactly_one_root_or_location_id(
    tmp_path: Path,
) -> None:
    for arguments in (
        ["verify"],
        ["verify", str(tmp_path), "--location-id", "7"],
    ):
        stdout = io.StringIO()
        stderr = io.StringIO()

        result = main(arguments, stdout=stdout, stderr=stderr)

        assert result == EXIT_USAGE
        assert "Provide exactly one ROOT or --location-id ID" in stderr.getvalue()


@pytest.mark.parametrize(
    ("arguments", "expected_guidance"),
    (
        (
            lambda root, ledger, settings: [
                "sync",
                str(root / "source"),
                str(root / "target"),
                "--database",
                str(ledger),
                "--history-database",
                str(settings),
            ],
            "distinct local ledger, history, and settings paths",
        ),
        (
            lambda root, ledger, settings: [
                "inventory",
                str(root),
                "--database",
                str(ledger),
                "--history-database",
                str(settings),
            ],
            "distinct local ledger, history, and settings paths",
        ),
    ),
)
def test_command_reports_service_configuration_error_without_traceback(
    tmp_path: Path,
    arguments,
    expected_guidance: str,
) -> None:
    (tmp_path / "source").mkdir()
    (tmp_path / "target").mkdir()
    ledger = tmp_path / "ledger.db"
    settings = tmp_path / "settings.json"
    stdout = io.StringIO()
    stderr = io.StringIO()

    result = main(
        arguments(tmp_path, ledger, settings),
        stdout=stdout,
        stderr=stderr,
    )

    assert result == EXIT_USAGE
    assert "Configuration error:" in stderr.getvalue()
    assert expected_guidance in stderr.getvalue()
    assert "Traceback" not in stderr.getvalue()


def test_history_reports_settings_alias_as_configuration_error(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    ledger = tmp_path / "ledger.db"
    settings = tmp_path / "settings.json"
    monkeypatch.setattr(
        cli_module,
        "default_database_paths",
        lambda: (ledger, tmp_path / "history.db"),
    )
    stdout = io.StringIO()
    stderr = io.StringIO()

    result = main(
        ["history", "--history-database", str(settings)],
        stdout=stdout,
        stderr=stderr,
    )

    assert result == EXIT_USAGE
    assert "Configuration error:" in stderr.getvalue()
    assert "sibling settings.json" in stderr.getvalue()
    assert "Traceback" not in stderr.getvalue()


def test_rebaseline_requires_selected_paths_and_explicit_intent() -> None:
    parser = build_parser()

    with pytest.raises(SystemExit):
        parser.parse_args(["rebaseline", r"F:\library"])
    with pytest.raises(SystemExit):
        parser.parse_args(
            ["rebaseline", r"F:\library", "--path", "a.bin"]
        )
    parsed = parser.parse_args(
        [
            "rebaseline",
            r"F:\library",
            "--path",
            "a.bin",
            "--accept-current-evidence",
        ]
    )

    assert parsed.selected_paths == ["a.bin"]
    assert parsed.accept_current_evidence is True


@pytest.mark.parametrize(
    ("state", "guidance"),
    [
        ("offline", "Connect the recorded volume"),
        ("ambiguous", "rerun with --mount MOUNT"),
        ("root_missing", "Restore the configured folder"),
        ("root_unavailable", "Fix permissions or device I/O"),
    ],
)
def test_location_resolution_output_is_actionable(
    state: str,
    guidance: str,
) -> None:
    output = io.StringIO()
    error = LocationResolutionError(
        LocationResolutionView(
            state=state,
            root_path=None,
            location_id=7,
            selected_mount=None,
            candidates=("F:\\", "G:\\"),
            detail="resolution detail",
        )
    )

    _render_resolution_error(error, output)

    assert f"Location is {state}: resolution detail." in output.getvalue()
    assert guidance in output.getvalue()
    if state == "ambiguous":
        assert "F:\\" in output.getvalue()
        assert "G:\\" in output.getvalue()


def test_queued_resolution_refusal_keeps_action_and_candidates() -> None:
    details = SimpleNamespace(
        request_id="queued",
        state="ambiguous",
        root_path=None,
        location_id=7,
        selected_mount=None,
        candidates=("F:\\", "G:\\"),
        detail="duplicate identity appeared while queued",
        selected_paths=(),
        observed_count=0,
        missing_count=0,
        complete=False,
    )
    output = io.StringIO()
    errors = io.StringIO()

    _render_integrity(
        "verify",
        _record_for_result(
            OperationResult(
                SessionState.REFUSED,
                disposition=Disposition.UNRUN,
            )
        ),
        details,
        (),
        output,
        errors,
    )

    assert "state=ambiguous" in output.getvalue()
    assert "rerun with --mount MOUNT" in output.getvalue()
    assert "F:\\" in output.getvalue()
    assert "G:\\" in output.getvalue()


def test_completed_execution_with_exclusions_is_reported_as_partial() -> None:
    blocked, deferred = _exception_items()
    record = session_record_view(
        SessionRecord(
            SessionId("partial"),
            "sync-execution",
            SessionState.COMPLETED,
            (),
            None,
            True,
            0,
            NOW,
            ended_at=NOW,
            result=OperationResult(
                SessionState.COMPLETED,
                items=(blocked, deferred),
            ),
        )
    )
    details = SimpleNamespace(commitment_error=None, refusals=())
    stdout = io.StringIO()
    stderr = io.StringIO()

    _render_execution(
        record,
        details,
        tuple(result_item_view(item) for item in (blocked, deferred)),
        stdout,
        stderr,
    )

    assert _exit_for_record(record) == EXIT_PARTIAL
    assert "completed with exceptions: blocked=1; deferred=1" in stdout.getvalue()


def test_execution_rendering_preserves_interleaved_typed_item_order() -> None:
    items = (
        IntegrityOutcome(
            "integrity-first",
            "row",
            "location",
            "first.bin",
            IntegrityResult.VERIFIED,
        ),
        ItemOutcome(
            "operation-second",
            "copy",
            "second.bin",
            Outcome.SUCCEEDED,
        ),
    )
    record = _record_for_result(
        OperationResult(
            SessionState.COMPLETED,
            items=items,
        )
    )
    details = SimpleNamespace(commitment_error=None, refusals=())
    output = io.StringIO()

    _render_execution(
        record,
        details,
        tuple(result_item_view(item) for item in items),
        output,
        io.StringIO(),
    )

    rendered = output.getvalue()
    assert rendered.index("verify/integrity first.bin") < rendered.index(
        "copy        second.bin"
    )


@pytest.mark.parametrize("state,fields", [
    pytest.param(SessionState.REFUSED, {"disposition": Disposition.UNRUN}, id="refusal"),
    pytest.param(SessionState.CANCELED, {"canceled": True}, id="cancellation"),
    pytest.param(SessionState.COMPLETED, {
        "recording": RecordingStatus.DEGRADED,
        "recording_issues": (TaskRecordingIssue(TaskRecordingIssueReason.FINAL_FLUSH_FAILED),),
    }, id="degradation"),
])
def test_final_partial_exit_precedes_other_outcomes(state, fields) -> None:
    result = OperationResult(state, items=_exception_items(), **fields)
    assert _exit_for_record(_record_for_result(result)) == EXIT_PARTIAL


@pytest.mark.parametrize(
    ("result", "expected"),
    [
        (OperationResult(SessionState.COMPLETED), EXIT_SUCCESS),
        (
            OperationResult(
                SessionState.COMPLETED,
                items=(
                    ItemOutcome(
                        "noop",
                        "noop",
                        "file.bin",
                        Outcome.SKIPPED,
                    ),
                ),
            ),
            EXIT_SUCCESS,
        ),
        (
            OperationResult(
                SessionState.REFUSED,
                disposition=Disposition.UNRUN,
            ),
            EXIT_REFUSED,
        ),
        (OperationResult(SessionState.FAILED), EXIT_FAILED),
        (
            OperationResult(SessionState.CANCELED, canceled=True),
            EXIT_CANCELED,
        ),
        (
            OperationResult(
                SessionState.COMPLETED,
                recording=RecordingStatus.DEGRADED,
                recording_issues=(
                    TaskRecordingIssue(
                        TaskRecordingIssueReason.FINAL_FLUSH_FAILED,
                    ),
                ),
            ),
            EXIT_DEGRADED,
        ),
        (
            OperationResult(
                SessionState.COMPLETED,
                audit=RecordingStatus.DEGRADED,
            ),
            EXIT_DEGRADED,
        ),
        (
            OperationResult(
                SessionState.COMPLETED,
                items=(
                    IntegrityOutcome(
                        "integrity",
                        "row",
                        "location",
                        "file.bin",
                        IntegrityResult.MISMATCHED,
                        IntegrityReason.HASH_MISMATCH,
                    ),
                ),
            ),
            EXIT_MISMATCH,
        ),
        (
            OperationResult(
                SessionState.COMPLETED,
                phases=(
                    PhaseResult(
                        "verify",
                        PhaseStatus.INCOMPLETE,
                        0,
                        1,
                        0,
                        1,
                    ),
                ),
            ),
            EXIT_VERIFICATION_INCOMPLETE,
        ),
    ],
)
def test_final_headlines_map_to_documented_exit_codes(
    result: OperationResult,
    expected: int,
) -> None:
    assert _exit_for_record(_record_for_result(result)) == expected


@pytest.mark.parametrize(
    ("headline", "expected"),
    [
        ("success", EXIT_SUCCESS),
        ("all-noop", EXIT_SUCCESS),
        ("refused", EXIT_REFUSED),
        ("failed", EXIT_FAILED),
        ("canceled", EXIT_CANCELED),
        ("partial", EXIT_PARTIAL),
        ("degraded", EXIT_DEGRADED),
        ("mismatch", EXIT_MISMATCH),
        ("verification-incomplete", EXIT_VERIFICATION_INCOMPLETE),
    ],
)
def test_exit_adapter_uses_only_the_typed_classified_headline(
    monkeypatch: pytest.MonkeyPatch,
    headline: str,
    expected: int,
) -> None:
    record = _record_for_result(OperationResult(SessionState.COMPLETED))
    monkeypatch.setattr(
        cli_module,
        "classify_result",
        lambda _result: SimpleNamespace(headline=headline),
    )

    assert _exit_for_record(record) == expected


@pytest.mark.parametrize(
    ("mapping_ids", "expected"),
    [
        ((), "Mappings: none"),
        (("12",), "Mapping: 12"),
        (
            ("12", "34"),
            "Mappings: 12, 34; choose explicit paired roots",
        ),
    ],
)
def test_inventory_mapping_guidance_preserves_zero_one_many_roles(
    mapping_ids: tuple[str, ...],
    expected: str,
) -> None:
    class Service:
        def list_inventory(self, location_id, selected_paths):
            assert (location_id, selected_paths) == (7, ())
            return ()

        def mapping_ids_for_location(self, location_id):
            assert location_id == 7
            return mapping_ids

        def require_ledger_instance(self, expected):
            assert expected == "a" * 32

    details = SimpleNamespace(
        request_id="inventory",
        state="resolved",
        root_path=r"F:\library",
        location_id=7,
        selected_mount="F:\\",
        candidates=("F:\\",),
        detail=None,
        selected_paths=(),
        observed_count=0,
        missing_count=0,
        complete=True,
    )
    output = io.StringIO()
    errors = io.StringIO()

    _render_inventory(
        Service(),
        _record_for_result(OperationResult(SessionState.COMPLETED)),
        details,
        "a" * 32,
        (),
        output,
        errors,
    )

    assert expected in output.getvalue()
    assert errors.getvalue() == ""


def test_recording_and_audit_warnings_remain_independent() -> None:
    result = _record_for_result(
        OperationResult(
            SessionState.COMPLETED,
            audit=RecordingStatus.DEGRADED,
        )
    ).result
    assert result is not None
    errors = io.StringIO()

    _render_result_warnings(result, errors)

    assert "History recording is degraded" in errors.getvalue()
    assert "both databases" in errors.getvalue() and "history path" not in errors.getvalue()
    assert "Ledger recording is degraded" not in errors.getvalue()

    recording_result = _record_for_result(
        OperationResult(
            SessionState.COMPLETED,
            recording=RecordingStatus.DEGRADED,
            recording_issues=(
                TaskRecordingIssue(
                    TaskRecordingIssueReason.FINAL_FLUSH_FAILED,
                ),
            ),
        )
    ).result
    assert recording_result is not None
    recording_errors = io.StringIO()

    _render_result_warnings(recording_result, recording_errors)

    assert "rerun this command or activity" in recording_errors.getvalue()
    assert "History recording is degraded" not in recording_errors.getvalue()


def test_plan_review_renders_prior_target_for_rename_operations() -> None:
    operations = tuple(
        PlanOperationView(
            operation_id=str(index),
            kind=kind,
            source_path=target,
            target_path=target,
            prior_target_path=prior_target,
            reason=reason,
            blocked_reason=None,
            selection_outcome=None,
            selection_reason=None,
            content_bytes=content_bytes,
        )
        for index, kind, prior_target, target, reason, content_bytes in (
            (1, "recase", "keep.txt", "KEEP.txt", "case_mismatch", 0),
            (2, "move", "old.bin", "new.bin", "identity_move", 0),
            (3, "move_update", "before.dat", "after.dat", "content_changed", 12),
        )
    )
    review = SimpleNamespace(
        operations=operations,
        source_path=r"C:\source",
        target_path=r"D:\target",
        source_volume="source-volume",
        target_volume="target-volume",
        deletion_policy="trash",
        trash_on_update=True,
        semantic_settings=SimpleNamespace(
            filters=(),
            preservation=SimpleNamespace(
                preserve_ads=False,
                preserve_created=False,
                preserve_acl=False,
            ),
            propagate_source_casing=False,
        ),
        required_bytes=12,
        free_bytes=100,
        reclaimable_temp_bytes=0,
        fingerprint="fingerprint",
        selection_digest_hex="selection",
        warnings=(),
        refusals=(),
    )
    output = io.StringIO()

    _render_plan(review, output)

    rendered = output.getvalue()
    assert "keep.txt -> KEEP.txt" in rendered
    assert "old.bin -> new.bin" in rendered
    assert "before.dat -> after.dat" in rendered
    assert "KEEP.txt -> KEEP.txt" not in rendered


@pytest.mark.parametrize(
    ("free", "expected"),
    (
        ("100", "free=100; reclaimable-temp=not-needed"),
        ("12", "free=12; reclaimable-temp=not-needed"),
        ("11", "free=11; reclaimable-temp=5"),
        (None, "free=unavailable; reclaimable-temp=5"),
    ),
)
def test_plan_review_shows_reclaimable_temp_only_when_review_counted_it(
    free: str | None, expected: str,
) -> None:
    review = SimpleNamespace(
        operations=(),
        source_path=r"C:\source",
        target_path=r"D:\target",
        source_volume="source-volume",
        target_volume="target-volume",
        deletion_policy="trash",
        trash_on_update=True,
        semantic_settings=SimpleNamespace(
            filters=(),
            preservation=SimpleNamespace(
                preserve_ads=False,
                preserve_created=False,
                preserve_acl=False,
            ),
            propagate_source_casing=False,
        ),
        required_bytes="12",
        free_bytes=free,
        reclaimable_temp_bytes="5",
        fingerprint="fingerprint",
        selection_digest_hex="selection",
        warnings=(),
        refusals=(),
    )
    output = io.StringIO()

    _render_plan(review, output)

    assert f"Capacity: required=12; {expected}\n" in output.getvalue()


def test_recent_history_lists_safe_subset_exception_counts(tmp_path: Path) -> None:
    history = tmp_path / "history.db"
    record = SessionRecord(
        SessionId("a" * 32),
        "sync-execution",
        SessionState.PENDING,
        (),
        b"payload",
        True,
        1,
        NOW,
    )
    blocked = ItemOutcome(
        "b" * 32,
        "noop",
        "junction",
        Outcome.BLOCKED,
        reason="unsupported",
    )
    with HistoryStore(history, clock=FakeClock()) as store:
        observer = store.observer(
            record,
            HistoryContext(
                "partial-run",
                "host",
                activity_kind="sync",
                source_context="source",
                target_context="target",
            ),
        )
        observer.on_event(
            Envelope(
                record.session_id,
                1,
                NOW,
                CORE_EVENT_SCHEMA_VERSION,
                blocked,
            )
        )
        observer.finalize(
            OperationResult(SessionState.COMPLETED, items=(blocked,))
        )
    stdout = io.StringIO()
    stderr = io.StringIO()

    result = main(
        ["history", "--history-database", str(history)],
        stdout=stdout,
        stderr=stderr,
    )

    assert result == EXIT_SUCCESS
    assert "exceptions=blocked:1,deferred:0" in stdout.getvalue()
    assert "(earlier ledger)" not in stdout.getvalue()
    assert stderr.getvalue() == (
        "Ledger membership is unknown: no ledger was given, only --history-database.\n"
    )


@pytest.mark.parametrize("state, message", [
    ("canceled", "Comparison incomplete. Inventory A recorded, B not recorded"),
    ("unread", "Comparison incomplete. Inventory A recorded, B recorded"),
    ("unfinished", "Inventory outcome unknown"),
])
def test_history_comparison_filter_and_detail(tmp_path, state, message):
    history = tmp_path / "history.db"
    token = "7" * 32
    record = SessionRecord(SessionId("8" * 32), "comparison", SessionState.PENDING, (), b"pair", False, 1, NOW)
    with HistoryStore(history, clock=FakeClock()) as store:
        observer = store.observer(record, HistoryContext(
            token, "host", activity_kind="comparison", source_context=r"C:\one", target_context=r"D:\two",
        ))
        observer.on_event(Envelope(record.session_id, 1, NOW, CORE_EVENT_SCHEMA_VERSION, PhaseChanged("compare-a")))
        if state == "unread":
            observer.finalize(OperationResult(
                SessionState.COMPLETED, phases=(
                    PhaseResult("inventory-a", PhaseStatus.COMPLETED, 2, None, 0, None),
                    PhaseResult("inventory-b", PhaseStatus.COMPLETED, 2, None, 0, None),
                    PhaseResult("coverage", PhaseStatus.INCOMPLETE, 0, None, 0, None),
                ),
            ))
        elif state == "canceled":
            observer.finalize(OperationResult(
                SessionState.CANCELED, canceled=True, phases=(
                    PhaseResult("inventory-a", PhaseStatus.COMPLETED, 2, None, 0, None),
                    PhaseResult("inventory-b", PhaseStatus.INCOMPLETE, 0, None, 0, None),
                ),
            ))
        else:
            observer.flush()
    for args in (["--kind", "comparison"], [token]):
        output = io.StringIO()
        assert main(["history", *args, "--history-database", str(history)], stdout=output, stderr=io.StringIO()) == EXIT_SUCCESS
        text = output.getvalue()
        assert message in text and r"C:\one" in text and r"D:\two" in text
        assert ("A recorded" in text) == (state != "unfinished")
        if state == "unread":
            assert "view published with unreadable entries" in text and "success" not in text


def test_history_displays_unchecked_integrity_detail_without_a_reason():
    output = io.StringIO()
    item = SimpleNamespace(phase="verify", item_type="integrity", kind="integrity", path="old.txt",
                           result="error", reason=None, detail="Not checked. The inventory entry moved.")
    cli_module._render_history_item(item, output)
    assert "old.txt: error (Not checked. The inventory entry moved.)" in output.getvalue()


def test_history_detail_streams_fixed_watermark_item_pages(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    item_one = SimpleNamespace(
        phase="execute",
        item_type="operation",
        kind="copy",
        path="one.bin",
        result="succeeded",
        reason=None,
    )
    item_two = SimpleNamespace(
        phase="execute",
        item_type="operation",
        kind="copy",
        path="two.bin",
        result="succeeded",
        reason=None,
    )
    summary = SimpleNamespace(
        run_token="paged-run",
        activity_kind="sync",
        subject_kind=None,
        subject_id=None,
        source_context="source",
        target_context="target",
        created_at=NOW,
        started_at=NOW,
        ended_at=NOW,
        completion_status="finalized",
        current_state="completed",
        current_phase="execute",
        last_committed_seq=8,
        item_count=5, held_item_count=2, removed_item_count=3, prune_stage=1, pruned_at=NOW,
        duplicate_item_count=3,
        rejected_event_count=1,
        filesystem_status="completed",
        recording_status="ok",
        audit_status="ok",
        integrity_status="not-run",
        headline="success",
        disposition="ran",
        canceled=False,
        bytes_done=2,
        bytes_total=2,
        phases=(),
        error=None,
        ledger_membership="earlier",
        note=None,
    )
    calls: list[tuple[int, int | None, int | None, int]] = []

    class Service:
        def __init__(self, _ledger: Path, _history: Path) -> None:
            pass

        def get_history_summary(self, run_token: str, *, read_ledger: bool):
            assert run_token == "paged-run"
            assert read_ledger is False
            return summary

        def get_history_items(
            self,
            run_token: str,
            *,
            after_order: int,
            through_order: int | None,
            removed_item_count: int | None,
            limit: int,
        ):
            assert run_token == "paged-run"
            calls.append((after_order, through_order, removed_item_count, limit))
            if after_order == 0:
                return SimpleNamespace(
                    through_order=2,
                    next_after_order=1,
                    has_more=True,
                    items=(SimpleNamespace(item=item_one),),
                )
            return SimpleNamespace(
                through_order=2,
                next_after_order=2,
                has_more=False,
                items=(SimpleNamespace(item=item_two),),
            )

        def close(self):
            return SimpleNamespace(
                complete=True,
                unfinished=(),
                custody_released=True,
            )

    monkeypatch.setattr(cli_module, "NamiSyncService", Service)
    stdout = io.StringIO()
    stderr = io.StringIO()

    result = main(
        [
            "history",
            "paged-run",
            "--history-database",
            str(tmp_path / "history.db"),
        ],
        stdout=stdout,
        stderr=stderr,
    )

    assert result == EXIT_SUCCESS
    assert calls == [(0, 2, 3, 256), (1, 2, 3, 256)]
    assert "one.bin" in stdout.getvalue()
    assert "two.bin" in stdout.getvalue()
    assert "Audit receipts: duplicates=3; rejected=1" in stdout.getvalue()
    assert (
        "Ledger: earlier (recorded against an earlier ledger; its ids are not looked up)\n"
        in stdout.getvalue()
    )
    assert stderr.getvalue() == ""


@pytest.mark.parametrize("failure,guidance,detail", [
    pytest.param(TimeoutError("only audit cleanup remains pending"), "final shutdown will retry",
                 "only audit cleanup remains pending", id="timeout"),
    pytest.param(RuntimeError("store drop failed"), "failed unexpectedly",
                 "RuntimeError: store drop failed", id="unexpected"),
])
def test_terminal_cleanup_failure_is_visible_without_raising(failure, guidance, detail) -> None:
    class Service:
        def get_session(self, session_id: str):
            assert session_id == "settled"
            return SimpleNamespace(result=object())

        def close_session(self, session_id: str) -> None:
            assert session_id == "settled"
            raise failure

    stderr = io.StringIO()
    cli_module._close_terminal(Service(), "settled", stderr)
    warning = stderr.getvalue()
    assert "terminal result and history outcome are already settled" in warning
    assert guidance in warning
    assert detail in warning


def test_incomplete_final_service_cleanup_is_reported_without_raising() -> None:
    class Service:
        def close(self):
            return SimpleNamespace(
                complete=False,
                unfinished=("session-a", "session-b"),
                custody_released=False,
            )

    stderr = io.StringIO()

    cli_module._close_service(Service(), stderr)

    warning = stderr.getvalue()
    assert "final cleanup is incomplete" in warning
    assert "command result remains unchanged" in warning
    assert "session-a, session-b" in warning
    assert "custody: still held" in warning


def test_unexpected_final_service_cleanup_failure_is_visible() -> None:
    class Service:
        def close(self):
            raise RuntimeError("shutdown failed")

    stderr = io.StringIO()

    cli_module._close_service(Service(), stderr)

    warning = stderr.getvalue()
    assert "final cleanup failed unexpectedly" in warning
    assert "RuntimeError: shutdown failed" in warning


def test_history_list_rejects_an_unbounded_limit() -> None:
    with pytest.raises(SystemExit):
        build_parser().parse_args(["history", "--limit", "257"])


def test_declined_plan_mutates_neither_files_nor_databases(tmp_path: Path) -> None:
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    target.mkdir()
    (source / "payload.txt").write_text("review only", encoding="utf-8")
    ledger = tmp_path / "ledger.db"
    history = tmp_path / "history.db"
    stdout = io.StringIO()
    stderr = io.StringIO()

    result = main(
        _arguments(source, target, ledger, history),
        stdin=io.StringIO("\n"),
        stdout=stdout,
        stderr=stderr,
    )

    assert result == EXIT_SUCCESS, (stdout.getvalue(), stderr.getvalue())
    assert not (target / "payload.txt").exists()
    assert not ledger.exists()
    assert not history.exists()
    assert "Policy: trash; trash-on-update=enabled" in stdout.getvalue()
    assert "Plan left uncommitted" in stdout.getvalue()
    assert diagnostics(stderr.getvalue()) == ""


def test_terminal_items_reconstruct_a_healthy_fixed_history_watermark() -> None:
    first = SimpleNamespace(item_id="first")
    second = SimpleNamespace(item_id="second")
    calls: list[tuple[int, int | None, int]] = []

    class Service:
        def get_history_summary(self, run_token: str):
            assert run_token == "run"
            return SimpleNamespace(
                completion_status="finalized",
                audit_status="ok",
                item_count=5, held_item_count=2, removed_item_count=3,
            )

        def get_history_items(
            self,
            run_token: str,
            *,
            after_order: int,
            through_order: int | None,
            removed_item_count: int | None,
            limit: int,
        ):
            assert run_token == "run"
            calls.append((after_order, through_order, removed_item_count, limit))
            if after_order == 0:
                return SimpleNamespace(
                    next_after_order=1,
                    has_more=True,
                    items=(SimpleNamespace(item=first),),
                )
            return SimpleNamespace(
                next_after_order=2,
                has_more=False,
                items=(SimpleNamespace(item=second),),
            )

    record = _record_for_result(OperationResult(SessionState.COMPLETED))
    errors = io.StringIO()

    items = _terminal_items(
        Service(),
        "run",
        record,
        [SimpleNamespace(item_id="late-live-item")],
        errors,
    )

    assert items == (first, second)
    assert calls == [(0, 2, 3, 256), (1, 2, 3, 256)]
    assert errors.getvalue() == ""


def test_mutating_cli_refuses_mismatched_database_pair_read_only(
    tmp_path: Path,
) -> None:
    root = tmp_path / "root"
    root.mkdir()
    ledger = tmp_path / "ledger.db"
    history = tmp_path / "history.db"
    initialize_ledger(ledger)
    initialize_history(history)
    connection = sqlite3.connect(history)
    try:
        with connection:
            connection.execute(
                "UPDATE schema_metadata SET value = ? WHERE key = 'format.numeric'",
                ("wrong-history-marker",),
            )
    finally:
        connection.close()
    before = (ledger.read_bytes(), history.read_bytes())
    stdout = io.StringIO()
    stderr = io.StringIO()

    result = main(
        [
            "inventory",
            str(root),
            "--database",
            str(ledger),
            "--history-database",
            str(history),
        ],
        stdout=stdout,
        stderr=stderr,
    )

    assert result == EXIT_REFUSED
    assert (ledger.read_bytes(), history.read_bytes()) == before
    assert "Database pair refused: history-contract" in stderr.getvalue()
    # Only History is unusable: the healthy ledger is kept.
    assert (
        f"archive or delete the history database file {history.resolve()} and its "
        "-wal, -shm, and -journal sidecars"
    ) in stderr.getvalue()
    assert f"Keep the ledger database {ledger.resolve()} as it is" in stderr.getvalue()
    assert "both" not in stderr.getvalue()


def test_location_work_during_database_maintenance_reports_the_typed_refusal(
    tmp_path: Path,
) -> None:
    root = tmp_path / "root"
    root.mkdir()
    (root / "a.txt").write_text("a", encoding="utf-8")
    ledger = initialize_ledger(tmp_path / "ledger.db")
    history = initialize_history(tmp_path / "history.db")
    arguments = [
        "inventory", str(root), "--database", str(ledger), "--history-database", str(history),
    ]
    before = (ledger.read_bytes(), history.read_bytes())
    stderr = io.StringIO()

    stdout = io.StringIO()
    with hold_maintenance_claims(ledger, history):
        result = main(arguments, stdout=stdout, stderr=stderr)
        assert (ledger.read_bytes(), history.read_bytes()) == before

    # Refused at admission: the run never starts, so no run or degraded
    # recording lines are printed.
    assert result == EXIT_REFUSED
    assert stderr.getvalue() == (
        "Inventory refused: Database maintenance is in progress on "
        f"{ledger}. New work is refused, not queued; wait for maintenance "
        "to finish, then start this again.\n"
    )
    assert stdout.getvalue() == ""
    assert main(arguments, stdout=io.StringIO(), stderr=io.StringIO()) == EXIT_SUCCESS
    for command in ("baseline", "verify"):
        stderr = io.StringIO()
        with hold_maintenance_claims(ledger, history):
            result = main([command, *arguments[1:]], stdout=io.StringIO(), stderr=stderr)
        assert result == EXIT_REFUSED
        assert stderr.getvalue().startswith(
            f"{command.capitalize()} refused: Database maintenance is in progress"
        )
    with hold_maintenance_claims(ledger, history):
        pass


def test_location_work_under_a_ledger_only_claim_is_refused_at_admission(
    tmp_path: Path,
) -> None:
    root = tmp_path / "root"
    root.mkdir()
    (root / "a.txt").write_text("a", encoding="utf-8")
    ledger = initialize_ledger(tmp_path / "ledger.db")
    history = initialize_history(tmp_path / "history.db")
    stderr = io.StringIO()

    # Refused at admission: the run's observer takes the ledger's claim first.
    with acquire_database_claim(ledger, exclusive=True):
        result = main(
            ["inventory", str(root), "--database", str(ledger), "--history-database", str(history)],
            stdout=io.StringIO(),
            stderr=stderr,
        )

    assert result == EXIT_REFUSED
    assert stderr.getvalue() == (
        "Inventory refused: Database maintenance is in progress on "
        f"{ledger}. New work is refused, not queued; wait for maintenance "
        "to finish, then start this again.\n"
    )
    with hold_maintenance_claims(ledger, history):
        pass


def test_first_use_work_during_database_maintenance_is_refused_with_retry_guidance(
    tmp_path: Path,
) -> None:
    # External review (third A4): with both mains absent and both claims held,
    # inventory exited 4 with "coordinated database initialization failed".
    root, source, target = tmp_path / "root", tmp_path / "source", tmp_path / "target"
    for folder in (root, source, target):
        folder.mkdir()
    (source / "payload.bin").write_bytes(b"payload")
    ledger, history = tmp_path / "ledger.db", tmp_path / "history.db"
    in_use = (
        f"Database {ledger.resolve()} is in use by NamiSync work in this or another "
        "process. Wait for running tasks to finish, close other NamiSync windows and "
        "commands, then retry.\n"
    )
    arguments = [
        "inventory", str(root), "--database", str(ledger), "--history-database", str(history),
    ]
    stdout, stderr = io.StringIO(), io.StringIO()
    with hold_maintenance_claims(ledger, history):
        result = main(arguments, stdout=stdout, stderr=stderr)
    assert (result, stdout.getvalue(), stderr.getvalue()) == (
        EXIT_REFUSED, "", f"Inventory refused: {in_use}",
    )

    stderr = io.StringIO()
    with hold_maintenance_claims(ledger, history):
        result = main(
            _arguments(source, target, ledger, history),
            stdin=io.StringIO("execute\n"), stdout=io.StringIO(), stderr=stderr,
        )
    assert (result, diagnostics(stderr.getvalue())) == (EXIT_REFUSED, f"Execution refused: {in_use}")
    assert not (target / "payload.bin").exists()
    # Nothing but the claim files is left, and the retry the guidance names works.
    assert sorted(path.name for path in tmp_path.iterdir()) == [
        "history.db.claim", "ledger.db.claim", "root", "source", "target",
    ]
    assert main(arguments, stdout=io.StringIO(), stderr=io.StringIO()) == EXIT_SUCCESS


def test_sync_planning_beside_a_pair_being_created_is_refused_with_retry_guidance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The pair was fresh when the command checked it; another process began
    # creating it before planning read it. Planning exited 4.
    source, target = tmp_path / "source", tmp_path / "target"
    source.mkdir()
    target.mkdir()
    ledger, history = tmp_path / "ledger.db", tmp_path / "history.db"
    monkeypatch.setattr(cli_module, "_database_refusal", lambda *args, **kwargs: None)
    stdout, stderr = io.StringIO(), io.StringIO()
    with hold_maintenance_claims(ledger, history):
        ledger.write_bytes(b"")
        result = main(
            _arguments(source, target, ledger, history),
            stdin=io.StringIO("execute\n"), stdout=stdout, stderr=stderr,
        )
    assert (result, stdout.getvalue(), stderr.getvalue()) == (
        EXIT_REFUSED, "",
        f"Planning refused: Database maintenance is in progress on {ledger.resolve()}. "
        "New work is refused, not queued; wait for maintenance to finish, then start "
        "this again.\n",
    )
    assert ledger.read_bytes() == b"" and not history.exists()


def test_sync_execution_during_database_maintenance_is_refused_at_admission(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    target.mkdir()
    (source / "payload.bin").write_bytes(b"payload")
    ledger = initialize_ledger(tmp_path / "ledger.db")
    history = initialize_history(tmp_path / "history.db")
    stdout = io.StringIO()
    stderr = io.StringIO()

    with hold_maintenance_claims(ledger, history):
        result = main(
            _arguments(source, target, ledger, history),
            stdin=io.StringIO("execute\n"),
            stdout=stdout,
            stderr=stderr,
        )

    assert result == EXIT_REFUSED, (stdout.getvalue(), stderr.getvalue())
    assert not (target / "payload.bin").exists()
    assert diagnostics(stderr.getvalue()) == (
        "Execution refused: Database maintenance is in progress on "
        f"{ledger}. New work is refused, not queued; wait for maintenance "
        "to finish, then start this again.\n"
    )
    assert "disposition=" not in stdout.getvalue()
    with NamiSyncService(ledger, history) as service:
        assert service.list_history(10) == ()
    with hold_maintenance_claims(ledger, history):
        pass


def test_sync_refuses_execution_after_the_ledger_is_restored_at_the_prompt(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    target.mkdir()
    (source / "payload.bin").write_bytes(b"payload")
    ledger = initialize_ledger(tmp_path / "ledger.db")
    history = initialize_history(tmp_path / "history.db")
    backup = backup_database_pair(ledger, history, clock=FakeClock()).backups[0].path
    stdout = io.StringIO()
    stderr = io.StringIO()
    restored = []

    class RestoredWhileConfirming(io.StringIO):
        def readline(self, *args) -> str:
            # A real restore while the plan waits for "execute": in place,
            # beside this command's open ledger connections.
            restored.append(restore_database_from_backup(
                ledger, history, "ledger", backup,
                clock=FakeClock(datetime(2026, 1, 2, 3, 4, 6, tzinfo=timezone.utc)),
            ))
            return super().readline(*args)

    result = main(
        _arguments(source, target, ledger, history),
        stdin=RestoredWhileConfirming("execute\n"),
        stdout=stdout,
        stderr=stderr,
    )

    assert restored[0].restore is not None, restored[0].contract
    assert restored[0].restore.kept_as == "backup"
    assert result == EXIT_REFUSED, (stdout.getvalue(), stderr.getvalue())
    assert list(target.iterdir()) == []
    assert (
        "Refused: The ledger was replaced (restored or reset) after this plan was "
        "made, so it cannot run. Rerun the same sync command to review a new plan.\n"
    ) in stderr.getvalue()
    assert "filesystem=refused" in stdout.getvalue()
    with closing(sqlite3.connect(ledger)) as connection:
        assert connection.execute("SELECT count(*) FROM runs").fetchone() == (0,)
    with NamiSyncService(ledger, history) as service:
        (run,) = service.list_history(10)
    assert (run.filesystem_status, run.headline) == ("refused", "refused")


def test_read_only_history_command_is_exempt_from_missing_ledger_peer(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ledger = tmp_path / "ledger.db"
    history = tmp_path / "history.db"
    initialize_history(history)
    monkeypatch.setattr(
        cli_module,
        "default_database_paths",
        lambda: (ledger, history),
    )
    output = io.StringIO()
    errors = io.StringIO()

    result = main(
        ["history", "--history-database", str(history)],
        stdout=output,
        stderr=errors,
    )

    assert result == EXIT_SUCCESS
    assert "No retained history runs." in output.getvalue()
    assert errors.getvalue() == ""
    assert not ledger.exists()


def _lineage_history(directory: Path) -> tuple[Path, Path]:
    """A ledger restored from a backup of ledger A, and a History spanning both."""

    ledger = initialize_ledger(directory / "ledger.db")
    history = directory / "history.db"
    ancestor = new_instance_id()
    cut = datetime(2026, 1, 10, tzinfo=timezone.utc)
    add_ledger_lineage(ledger, "backup-cut", ancestor, cut)
    for token, instance_id, at in (
        ("current-run", stored_ledger_instance(ledger), datetime(2026, 1, 20, tzinfo=timezone.utc)),
        ("before-cut-run", ancestor, datetime(2026, 1, 5, tzinfo=timezone.utc)),
        ("after-cut-run", ancestor, datetime(2026, 1, 15, tzinfo=timezone.utc)),
    ):
        seed_history_run(
            history, token, ledger_instance_id=instance_id, created_at=at, started_at=at,
        )
    return ledger, history


@pytest.mark.parametrize("named", (True, False), ids=("database", "default"))
def test_history_marks_runs_recorded_against_an_earlier_ledger(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, named: bool,
) -> None:
    ledger, history = _lineage_history(tmp_path)
    monkeypatch.setattr(cli_module, "default_database_paths", lambda: (ledger, history))
    paths = ["--database", str(ledger), "--history-database", str(history)] if named else []
    stdout, stderr = io.StringIO(), io.StringIO()

    assert main(["history", *paths], stdout=stdout, stderr=stderr) == EXIT_SUCCESS

    lines = {line.split(maxsplit=1)[0]: line for line in stdout.getvalue().splitlines()}
    assert {token: line.endswith("  (earlier ledger)") for token, line in lines.items()} == {
        "current-run": False, "before-cut-run": False, "after-cut-run": True,
    }
    assert stderr.getvalue() == ""
    for token, expected in (
        ("current-run", "Ledger: current\n"),
        ("after-cut-run",
         "Ledger: earlier (recorded against an earlier ledger; its ids are not looked up)\n"),
    ):
        detail = io.StringIO()
        assert main(["history", token, *paths], stdout=detail, stderr=stderr) == EXIT_SUCCESS
        assert expected in detail.getvalue()
    assert stderr.getvalue() == ""


def test_history_with_only_a_history_database_never_probes_the_default_ledger(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    default = tmp_path / "default"
    default.mkdir()
    # A usable default ledger: had it been read, the runs would be current.
    ledger, history = _lineage_history(default)
    probed: list[Path] = []
    probe = file_contracts.probe_database_file_contract

    def recorded_probe(path, *, history):
        probed.append(Path(path).resolve())
        return probe(path, history=history)

    monkeypatch.setattr(file_contracts, "probe_database_file_contract", recorded_probe)
    monkeypatch.setattr(
        cli_module, "default_database_paths", lambda: (ledger, default / "unused-history.db"),
    )
    before = {path.name: path.read_bytes() for path in default.iterdir()}
    stdout, stderr = io.StringIO(), io.StringIO()

    result = main(["history", "--history-database", str(history)], stdout=stdout, stderr=stderr)

    assert result == EXIT_SUCCESS
    assert ledger.resolve() not in probed and history.resolve() in probed
    assert stderr.getvalue() == (
        "Ledger membership is unknown: no ledger was given, only --history-database.\n"
    )
    assert len(stdout.getvalue().splitlines()) == 3
    assert "(earlier ledger)" not in stdout.getvalue()
    assert {
        path.name: path.read_bytes() for path in default.iterdir()
        if not path.name.startswith("history.db")
    } == {name: value for name, value in before.items() if not name.startswith("history.db")}


def test_history_notes_a_named_ledger_it_cannot_use(tmp_path: Path) -> None:
    _, history = _lineage_history(tmp_path)
    missing = tmp_path / "missing" / "ledger.db"
    stdout, stderr = io.StringIO(), io.StringIO()

    result = main(
        ["history", "--database", str(missing), "--history-database", str(history)],
        stdout=stdout, stderr=stderr,
    )

    assert result == EXIT_SUCCESS
    assert stderr.getvalue() == (
        f"Ledger membership is unknown. Could not read {missing}. "
        "If the ledger is busy, retry when other work finishes.\n"
    )
    assert len(stdout.getvalue().splitlines()) == 3
    assert "(earlier ledger)" not in stdout.getvalue()
    assert not missing.parent.exists()
    detail = io.StringIO()
    assert main(
        ["history", "current-run", "--database", str(missing), "--history-database", str(history)],
        stdout=detail, stderr=io.StringIO(),
    ) == EXIT_SUCCESS
    assert "Ledger: unknown (ledger not read)\n" in detail.getvalue()


def test_mutating_command_refuses_a_backup_copied_into_place(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    data = tmp_path / "data"
    ledger = initialize_ledger(data / "ledger.db")
    history = initialize_history(data / "history.db")
    add_ledger_lineage(ledger, "backup-cut", stored_ledger_instance(ledger), NOW)
    before = {
        path.name: path.read_bytes() for path in data.iterdir()
        if not path.name.endswith(".claim")
    }
    stderr = io.StringIO()

    result = main(
        ["inventory", str(root), "--database", str(ledger), "--history-database", str(history)],
        stdout=io.StringIO(), stderr=stderr,
    )

    assert result == EXIT_REFUSED
    assert "Database pair refused: ledger-is-backup." in stderr.getvalue()
    assert "namisync restore ledger <backup file>" in stderr.getvalue()
    assert not re.search(r"delete|archive|reset", stderr.getvalue(), re.IGNORECASE)
    assert {
        path.name: path.read_bytes() for path in data.iterdir()
        if not path.name.endswith(".claim")
    } == before


def test_cli_uses_semantic_settings_beside_explicit_ledger(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    target.mkdir()
    (source / "payload.txt").write_text("review only", encoding="utf-8")
    ledger = tmp_path / "isolated" / "ledger.db"
    history = tmp_path / "isolated" / "history.db"
    with NamiSyncService(ledger, history) as service:
        service.commit_semantic_settings(
            SemanticSettingsPatchView(
                filters=("*.tmp",),
                deletion_policy="additive",
                trash_on_update=False,
                preservation=PreservationSettingsView(
                    preserve_ads=False,
                    preserve_created=True,
                    preserve_acl=False,
                ),
                propagate_source_casing=True,
            )
        )
    stdout = io.StringIO()
    stderr = io.StringIO()

    result = main(
        _arguments(source, target, ledger, history),
        stdin=io.StringIO("\n"),
        stdout=stdout,
        stderr=stderr,
    )

    assert result == EXIT_SUCCESS, (stdout.getvalue(), stderr.getvalue())
    assert "Policy: additive; trash-on-update=disabled" in stdout.getvalue()
    assert "Filters: *.tmp" in stdout.getvalue()
    assert (
        "Preservation: ads=disabled; created=enabled; acl=disabled; "
        "source-casing=enabled"
    ) in stdout.getvalue()
    assert (ledger.parent / "settings.json").exists()
    assert not ledger.exists()
    assert not history.exists()

    override_output = io.StringIO()
    override_errors = io.StringIO()
    overridden = main(
        [
            *_arguments(source, target, ledger, history),
            "--deletion-policy",
            "trash",
        ],
        stdin=io.StringIO("\n"),
        stdout=override_output,
        stderr=override_errors,
    )

    assert overridden == EXIT_SUCCESS
    assert "Policy: trash; trash-on-update=disabled" in override_output.getvalue()
    assert "Filters: *.tmp" in override_output.getvalue()
    assert "source-casing=enabled" in override_output.getvalue()
    assert diagnostics(override_errors.getvalue()) == ""
    with NamiSyncService(ledger, history) as service:
        stored = service.read_semantic_settings()
    assert stored.filters == ("*.tmp",)
    assert stored.deletion_policy == "additive"
    assert not stored.trash_on_update
    assert stored.propagate_source_casing


def test_cli_typed_execute_acknowledges_an_irreversible_update(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    target.mkdir()
    (source / "payload.bin").write_bytes(b"reviewed replacement")
    (target / "payload.bin").write_bytes(b"old")
    ledger = tmp_path / "ledger.db"
    history = tmp_path / "history.db"
    with NamiSyncService(ledger, history) as service:
        service.commit_semantic_settings(
            SemanticSettingsPatchView(trash_on_update=False)
        )
    stdout = io.StringIO()
    stderr = io.StringIO()

    result = main(
        _arguments(source, target, ledger, history),
        stdin=io.StringIO("execute\n"),
        stdout=stdout,
        stderr=stderr,
    )

    assert result == EXIT_SUCCESS, (stdout.getvalue(), stderr.getvalue())
    assert (target / "payload.bin").read_bytes() == b"reviewed replacement"
    assert "trash-on-update=disabled" in stdout.getvalue()
    assert "acknowledge this irreversible risk" in stdout.getvalue()
    assert "AttributeError" not in stderr.getvalue()
    assert diagnostics(stderr.getvalue()) == ""


def test_cli_runs_real_reviewed_sync_and_browses_history(tmp_path: Path) -> None:
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    target.mkdir()
    payload = b"NamiSync end-to-end\n"
    (source / "payload.bin").write_bytes(payload)
    ledger = tmp_path / "ledger.db"
    history = tmp_path / "history.db"
    stdout = io.StringIO()
    stderr = io.StringIO()

    result = main(
        _arguments(source, target, ledger, history),
        stdin=io.StringIO("execute\n"),
        stdout=stdout,
        stderr=stderr,
    )

    assert result == EXIT_SUCCESS, (stdout.getvalue(), stderr.getvalue())
    assert (target / "payload.bin").read_bytes() == payload
    assert ledger.exists()
    assert history.exists()
    assert "filesystem=completed; ledger=ok; audit=ok" in stdout.getvalue()
    assert diagnostics(stderr.getvalue()) == ""

    history_output = io.StringIO()
    history_errors = io.StringIO()
    history_result = main(
        ["history", "--database", str(ledger), "--history-database", str(history)],
        stdout=history_output,
        stderr=history_errors,
    )

    assert history_result == EXIT_SUCCESS
    assert "completed" in history_output.getvalue()
    assert str(source) in history_output.getvalue()
    assert "(earlier ledger)" not in history_output.getvalue()
    assert history_errors.getvalue() == ""


def test_cli_reconstructs_items_when_observation_starts_after_terminal(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    original_observe = NamiSyncService.observe

    def observe_after_terminal(self, session_id, sink):
        deadline = time.monotonic() + 5.0
        while self.get_session(session_id).result is None:
            if time.monotonic() >= deadline:
                raise TimeoutError("session did not reach terminal state")
            time.sleep(0.001)
        return original_observe(self, session_id, sink)

    monkeypatch.setattr(NamiSyncService, "observe", observe_after_terminal)
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    target.mkdir()
    (source / "payload.bin").write_bytes(b"fast terminal")
    output = io.StringIO()
    errors = io.StringIO()

    result = main(
        _arguments(
            source,
            target,
            tmp_path / "ledger.db",
            tmp_path / "history.db",
        ),
        stdin=io.StringIO("execute\n"),
        stdout=output,
        stderr=errors,
    )

    assert result == EXIT_SUCCESS, (output.getvalue(), errors.getvalue())
    assert "payload.bin: succeeded" in output.getvalue()
    assert diagnostics(errors.getvalue()) == ""


def test_cli_verify_after_copy_renders_compound_typed_result(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    target.mkdir()
    (source / "payload.bin").write_bytes(b"verify after publish")
    ledger = tmp_path / "ledger.db"
    history = tmp_path / "history.db"
    stdout = io.StringIO()
    stderr = io.StringIO()

    result = main(
        [
            *_arguments(source, target, ledger, history),
            "--verify-after-copy",
        ],
        stdin=io.StringIO("execute\n"),
        stdout=stdout,
        stderr=stderr,
    )

    rendered = stdout.getvalue()
    assert result == EXIT_SUCCESS, (rendered, stderr.getvalue())
    assert "Phase execute: status=completed" in rendered
    assert "Phase verify: status=completed" in rendered
    assert "integrity=verified" in rendered
    assert "verify/integrity" in rendered
    assert diagnostics(stderr.getvalue()) == ""


@pytest.mark.parametrize("initial_mode", ("baseline", "rebaseline"))
def test_cli_runs_inventory_and_integrity_lifecycle(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    initial_mode: str,
) -> None:
    default_data = tmp_path / "default-app-data"
    monkeypatch.setenv("LOCALAPPDATA", str(default_data))
    root = tmp_path / "library"
    root.mkdir()
    payload = root / "payload.bin"
    payload.write_bytes(b"before!")
    ledger = tmp_path / "ledger.db"
    history = tmp_path / "history.db"

    inventory_output = io.StringIO()
    inventory_errors = io.StringIO()
    inventory = main(
        [
            "inventory",
            str(root),
            "--database",
            str(ledger),
            "--history-database",
            str(history),
        ],
        stdout=inventory_output,
        stderr=inventory_errors,
    )
    location_match = re.search(r"\bid=(\d+)\b", inventory_output.getvalue())

    assert inventory == EXIT_SUCCESS, (
        inventory_output.getvalue(),
        inventory_errors.getvalue(),
    )
    assert location_match is not None
    assert "state=resolved" in inventory_output.getvalue()
    assert "Rows: 1" in inventory_output.getvalue()
    assert "Mappings: none" in inventory_output.getvalue()
    assert diagnostics(inventory_errors.getvalue()) == ""
    assert ledger.exists()
    assert history.exists()
    location_id = location_match.group(1)

    common = [
        "--location-id",
        location_id,
        "--database",
        str(ledger),
        "--history-database",
        str(history),
    ]
    baseline_output = io.StringIO()
    baseline_errors = io.StringIO()
    baseline = main(
        [initial_mode, *common, *(
            ["--path", "payload.bin", "--accept-current-evidence"]
            if initial_mode == "rebaseline" else []
        )],
        stdout=baseline_output,
        stderr=baseline_errors,
    )

    assert baseline == EXIT_SUCCESS, (
        baseline_output.getvalue(),
        baseline_errors.getvalue(),
    )
    assert "baselined=1" in baseline_output.getvalue()
    assert diagnostics(baseline_errors.getvalue()) == ""

    added = root / "added.bin"
    added.write_bytes(b"new file")
    incomplete_output = io.StringIO()
    incomplete_errors = io.StringIO()
    incomplete = main(
        ["verify", *common],
        stdout=incomplete_output,
        stderr=incomplete_errors,
    )

    assert incomplete == EXIT_VERIFICATION_INCOMPLETE, (
        incomplete_output.getvalue(),
        incomplete_errors.getvalue(),
    )
    assert "baselined=1" in incomplete_output.getvalue()
    assert "Verification is incomplete" in incomplete_errors.getvalue()

    converged = main(
        ["verify", *common],
        stdout=io.StringIO(),
        stderr=io.StringIO(),
    )
    assert converged == EXIT_SUCCESS

    original = payload.stat()
    payload.write_bytes(b"AFTER!!")
    os.utime(
        payload,
        ns=(original.st_atime_ns, original.st_mtime_ns),
    )
    mismatch_output = io.StringIO()
    mismatch_errors = io.StringIO()
    mismatch = main(
        ["verify", *common],
        stdout=mismatch_output,
        stderr=mismatch_errors,
    )

    assert mismatch == EXIT_MISMATCH, (
        mismatch_output.getvalue(),
        mismatch_errors.getvalue(),
    )
    assert "mismatched=1" in mismatch_output.getvalue()
    assert "Integrity mismatch" in mismatch_errors.getvalue()

    rebaseline_output = io.StringIO()
    rebaseline_errors = io.StringIO()
    (root / "null-evidence.bin").write_bytes(b"new baseline")
    accepted = main(
        [
            "rebaseline",
            *common,
            "--path",
            "payload.bin",
            "--path",
            "null-evidence.bin",
            "--accept-current-evidence",
        ],
        stdout=rebaseline_output,
        stderr=rebaseline_errors,
    )

    assert accepted == EXIT_SUCCESS, (
        rebaseline_output.getvalue(),
        rebaseline_errors.getvalue(),
    )
    assert "baselined=2" in rebaseline_output.getvalue()
    assert diagnostics(rebaseline_errors.getvalue()) == ""
    final = main(
        ["verify", *common],
        stdout=io.StringIO(),
        stderr=io.StringIO(),
    )
    assert final == EXIT_SUCCESS
    assert not (default_data / "NamiSync" / "ledger.db").exists()
    assert not (default_data / "NamiSync" / "history.db").exists()
    assert not (default_data / "NamiSync-Development").exists()

    history_output = io.StringIO()
    history_errors = io.StringIO()
    listed = main(
        ["history", "--database", str(ledger), "--history-database", str(history)],
        stdout=history_output,
        stderr=history_errors,
    )
    baseline_line = next(
        line
        for line in history_output.getvalue().splitlines()
        if f"  {initial_mode}  " in line
    )
    baseline_token = baseline_line.split(maxsplit=1)[0]
    detail_output = io.StringIO()
    detailed = main(
        [
            "history",
            baseline_token,
            "--history-database",
            str(history),
        ],
        stdout=detail_output,
        stderr=io.StringIO(),
    )

    assert listed == EXIT_SUCCESS
    assert history_errors.getvalue() == ""
    assert "(earlier ledger)" not in history_output.getvalue()
    assert detailed == EXIT_SUCCESS
    assert f"Activity: {initial_mode}" in detail_output.getvalue()
    assert "Ledger: unknown (ledger not read)\n" in detail_output.getvalue()
    assert f"{initial_mode}/integrity/" in detail_output.getvalue()


def test_case_only_name_advisory_does_not_suppress_changed_content(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    target.mkdir()
    (source / "KEEP.txt").write_bytes(b"changed source content")
    (target / "keep.txt").write_bytes(b"old")
    ledger = tmp_path / "ledger.db"
    history = tmp_path / "history.db"
    stdout = io.StringIO()
    stderr = io.StringIO()

    result = main(
        _arguments(source, target, ledger, history),
        stdin=io.StringIO("execute\n"),
        stdout=stdout,
        stderr=stderr,
    )

    assert result == EXIT_SUCCESS, (stdout.getvalue(), stderr.getvalue())
    assert (target / "keep.txt").read_bytes() == b"changed source content"
    assert [entry.name for entry in target.iterdir() if entry.is_file()] == ["keep.txt"]
    assert "update=1" in stdout.getvalue()
    assert diagnostics(stderr.getvalue()) == ""


def test_successful_rerun_removes_prior_run_temp_from_touched_parent(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    target.mkdir()
    (source / "payload.bin").write_bytes(b"completed retry")
    orphan = target / (
        "abandoned.bin.synctmp-" + "1" * 32 + "-" + "2" * 32
    )
    orphan.write_bytes(b"partial copy")
    ledger = tmp_path / "ledger.db"
    history = tmp_path / "history.db"
    stdout = io.StringIO()
    stderr = io.StringIO()

    result = main(
        _arguments(source, target, ledger, history),
        stdin=io.StringIO("execute\n"),
        stdout=stdout,
        stderr=stderr,
    )

    assert result == EXIT_SUCCESS, (stdout.getvalue(), stderr.getvalue())
    assert (target / "payload.bin").read_bytes() == b"completed retry"
    assert not orphan.exists()


class _DriftingConfirmation(io.StringIO):
    def __init__(self, target: Path) -> None:
        super().__init__("execute\n")
        self._target = target

    def readline(self, *args, **kwargs) -> str:
        (self._target / "payload.txt").write_text("external writer", encoding="utf-8")
        return super().readline(*args, **kwargs)


def test_execution_fresh_preflight_refuses_drift_without_mutation(tmp_path: Path) -> None:
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    target.mkdir()
    (source / "payload.txt").write_text("reviewed source", encoding="utf-8")
    ledger = tmp_path / "ledger.db"
    history = tmp_path / "history.db"
    stdout = io.StringIO()
    stderr = io.StringIO()

    result = main(
        _arguments(source, target, ledger, history),
        stdin=_DriftingConfirmation(target),
        stdout=stdout,
        stderr=stderr,
    )

    assert result == EXIT_REFUSED
    assert (target / "payload.txt").read_text(encoding="utf-8") == "external writer"
    assert ledger.exists()
    assert history.exists()
    with NamiSyncService(ledger, history) as service:
        assert service.validate_database_contracts().state == "ready"
    assert (
        "Refused: destination_appeared at payload.txt\n"
        "Rerun the same sync command to review a new plan.\n"
    ) in stderr.getvalue()


@pytest.mark.parametrize(
    ("codes", "guidance", "absent"),
    [
        (
            ("destination_appeared", "size_changed"),
            "Rerun the same sync command to review a new plan.",
            "Resolve the listed refusals",
        ),
        (
            ("insufficient_space",),
            "Resolve the listed refusals, then plan again.",
            "Rerun the same sync command",
        ),
        (
            ("size_changed", "trash_not_writable"),
            "Resolve the listed refusals, then plan again.",
            "Rerun the same sync command",
        ),
        ((), None, "Rerun the same sync command"),
    ],
)
def test_execution_preflight_refusal_guides_by_what_a_new_plan_can_settle(
    codes: tuple[str, ...],
    guidance: str | None,
    absent: str,
) -> None:
    refused = bool(codes)
    record = _record_for_result(
        OperationResult(
            SessionState.REFUSED if refused else SessionState.COMPLETED,
            disposition=Disposition.UNRUN if refused else Disposition.RAN,
        )
    )
    details = SimpleNamespace(
        commitment_error=None,
        refusals=tuple(
            SimpleNamespace(code=code, path=None, detail="") for code in codes
        ),
    )
    stdout = io.StringIO()
    stderr = io.StringIO()

    _render_execution(record, details, (), stdout, stderr)

    lines = stderr.getvalue().splitlines()
    assert lines[: len(codes)] == [f"Refused: {code}" for code in codes]
    assert (guidance in lines) is (guidance is not None)
    assert absent not in stderr.getvalue()
    assert guidance is None or guidance not in stdout.getvalue()


# Every RefusalCode is classified here or in the CLI's rerun set; a new or
# renamed code fails the partition test until someone decides which it is.
_RESOLVE_FIRST_REFUSALS = frozenset(
    {
        "incomplete_source_scan",
        "incomplete_target_scan",
        "root_unavailable",
        "root_changed",
        "roots_overlap",
        "volume_clone_ambiguous",
        "selection_not_closed",
        "operation_blocked",
        "blocked_correspondence",
        "dependency_unavailable",
        "insufficient_space",
        "trash_unavailable",
        "trash_escape",
        "trash_off_volume",
        "trash_not_writable",
        "trash_reparse",
        "path_escape",
        "path_unrepresentable",
    }
)


def _execution_refusal_guidance(code: str) -> list[str]:
    record = _record_for_result(
        OperationResult(SessionState.REFUSED, disposition=Disposition.UNRUN)
    )
    details = SimpleNamespace(
        commitment_error=None,
        refusals=(SimpleNamespace(code=code, path=None, detail=""),),
    )
    stderr = io.StringIO()
    _render_execution(record, details, (), io.StringIO(), stderr)
    return stderr.getvalue().splitlines()[1:]


def test_every_refusal_code_is_classified_for_execution_guidance() -> None:
    rerun = cli_module._CHANGED_SINCE_PLAN_REFUSALS

    assert rerun.isdisjoint(_RESOLVE_FIRST_REFUSALS)
    assert rerun | _RESOLVE_FIRST_REFUSALS == {code.value for code in RefusalCode}
    for code in sorted(rerun):
        assert _execution_refusal_guidance(code) == [
            "Rerun the same sync command to review a new plan."
        ], code
    for code in sorted(_RESOLVE_FIRST_REFUSALS):
        assert _execution_refusal_guidance(code) == [
            "Resolve the listed refusals, then plan again."
        ], code


def test_database_inside_managed_root_is_rejected_before_planning(tmp_path: Path) -> None:
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    target.mkdir()
    (source / "payload.txt").write_text("unchanged", encoding="utf-8")
    ledger = source / "ledger.db"
    history = tmp_path / "history.db"
    stdout = io.StringIO()
    stderr = io.StringIO()

    result = main(
        _arguments(source, target, ledger, history),
        stdin=io.StringIO("execute\n"),
        stdout=stdout,
        stderr=stderr,
    )

    assert result == EXIT_USAGE
    assert not ledger.exists()
    assert not history.exists()
    assert not (target / "payload.txt").exists()
    assert "outside both roots" in stderr.getvalue()


@pytest.mark.parametrize("role", ["ledger", "history"])
@pytest.mark.parametrize("unc", (False, True))
def test_a_database_inside_a_root_through_an_alias_is_refused_in_a_real_process(
    tmp_path: Path, role: str, unc: bool,
) -> None:
    # M2-B16 base hole: the admin-share spelling passed placement, the plan
    # was offered, and its commit created the ledger and its sidecars in the target.
    source, target = tmp_path / "source", tmp_path / "target"
    source.mkdir()
    target.mkdir()
    (source / "payload.txt").write_text("unchanged", encoding="utf-8")
    share = admin_share(target) if unc else "\\\\?\\" + str(target)
    if not os.path.isdir(share):
        pytest.skip(f"admin share {admin_share(target.anchor)} unreachable")
    ledger, history = tmp_path / "ledger.db", tmp_path / "history.db"
    if role == "ledger":
        ledger = Path(share) / "ledger.db"
    else:
        history = Path(share) / "history.db"

    completed = subprocess.run(
        [sys.executable, "-m", "namisync", *_arguments(source, target, ledger, history),
         "--plan-only"],
        stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False,
    )

    assert completed.returncode == EXIT_USAGE, (completed.stdout, completed.stderr)
    if unc:
        assert "local drive paths" in completed.stderr
    else:
        assert "live database must be outside managed root" in completed.stderr
        assert "outside both roots" in completed.stderr
    assert "Commit token" not in completed.stdout
    assert list(target.iterdir()) == []
    assert sorted(path.name for path in tmp_path.iterdir()) == ["source", "target"]


def test_history_spelled_as_the_settings_file_is_a_configuration_error_in_a_real_process(
    tmp_path: Path,
) -> None:
    # M2-B16: History given as ``\\localhost\C$\...\settings.json`` passed the
    # settings check by spelling; the commit wrote History as settings.json
    # and left the pair unreadable.
    source, target, data = tmp_path / "source", tmp_path / "target", tmp_path / "data"
    for folder in (source, target, data):
        folder.mkdir()
    (source / "payload.txt").write_text("unchanged", encoding="utf-8")
    history = admin_share(data / "settings.json")
    if not os.path.isdir(admin_share(data)):
        pytest.skip(f"admin share {admin_share(data.anchor)} unreachable")

    completed = subprocess.run(
        [sys.executable, "-m", "namisync",
         *_arguments(source, target, data / "ledger.db", Path(history)), "--plan-only"],
        stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False,
    )

    assert completed.returncode == EXIT_USAGE, (completed.stdout, completed.stderr)
    assert completed.stderr.startswith(
        "Configuration error: semantic settings must use a path distinct from both databases"
    )
    assert "Commit token" not in completed.stdout
    assert list(data.iterdir()) == [] and list(target.iterdir()) == []


def test_immediate_rerun_is_noop_and_each_explicit_run_is_retained(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    target.mkdir()
    (source / "payload.txt").write_text("stable", encoding="utf-8")
    ledger = tmp_path / "ledger.db"
    history = tmp_path / "history.db"

    first = main(
        _arguments(source, target, ledger, history),
        stdin=io.StringIO("execute\n"),
        stdout=io.StringIO(),
        stderr=io.StringIO(),
    )
    second_output = io.StringIO()
    second_errors = io.StringIO()
    second = main(
        _arguments(source, target, ledger, history),
        stdin=io.StringIO("execute\n"),
        stdout=second_output,
        stderr=second_errors,
    )

    assert first == EXIT_SUCCESS
    assert second == EXIT_SUCCESS, (second_output.getvalue(), second_errors.getvalue())
    assert "noop=1" in second_output.getvalue()
    assert "disposition=ran" in second_output.getvalue()

    history_output = io.StringIO()
    history_result = main(
        ["history", "--history-database", str(history)],
        stdout=history_output,
        stderr=io.StringIO(),
    )

    assert history_result == EXIT_SUCCESS
    assert history_output.getvalue().count(" -> ") == 2


@pytest.mark.skipif(os.name != "nt", reason="requires native Windows attributes")
def test_archive_attribute_created_by_copy_does_not_prevent_rerun_convergence(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    target.mkdir()
    source_file = source / "payload.txt"
    source_file.write_text("stable", encoding="utf-8")
    filesystem = NativeFileSystem()
    filesystem._set_attributes(
        source_file,
        filesystem._get_attributes(source_file) & ~stat.FILE_ATTRIBUTE_ARCHIVE,
    )
    ledger = tmp_path / "ledger.db"
    history = tmp_path / "history.db"

    first = main(
        _arguments(source, target, ledger, history),
        stdin=io.StringIO("execute\n"),
        stdout=io.StringIO(),
        stderr=io.StringIO(),
    )
    target_file = target / "payload.txt"
    assert first == EXIT_SUCCESS
    assert not source_file.stat().st_file_attributes & stat.FILE_ATTRIBUTE_ARCHIVE
    assert target_file.stat().st_file_attributes & stat.FILE_ATTRIBUTE_ARCHIVE

    output = io.StringIO()
    errors = io.StringIO()
    second = main(
        _arguments(source, target, ledger, history),
        stdin=io.StringIO("execute\n"),
        stdout=output,
        stderr=errors,
    )

    assert second == EXIT_SUCCESS, (output.getvalue(), errors.getvalue())
    assert "noop=1" in output.getvalue()
    assert target_file.stat().st_file_attributes & stat.FILE_ATTRIBUTE_ARCHIVE


def test_second_sync_uses_recorded_correspondence_for_source_rename(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    target.mkdir()
    (source / "before.txt").write_text("moved without copying", encoding="utf-8")
    ledger = tmp_path / "ledger.db"
    history = tmp_path / "history.db"

    first = main(
        _arguments(source, target, ledger, history),
        stdin=io.StringIO("execute\n"),
        stdout=io.StringIO(),
        stderr=io.StringIO(),
    )
    (source / "before.txt").rename(source / "after.txt")
    output = io.StringIO()
    errors = io.StringIO()
    second = main(
        _arguments(source, target, ledger, history),
        stdin=io.StringIO("execute\n"),
        stdout=output,
        stderr=errors,
    )

    assert first == EXIT_SUCCESS
    assert second == EXIT_SUCCESS, (output.getvalue(), errors.getvalue())
    assert not (target / "before.txt").exists()
    assert (target / "after.txt").read_text(encoding="utf-8") == "moved without copying"
    assert "move=1" in output.getvalue()
    assert "bytes=0/0" in output.getvalue()


def test_attribute_only_change_is_planned_and_propagated(tmp_path: Path) -> None:
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    target.mkdir()
    source_file = source / "payload.txt"
    target_file = target / "payload.txt"
    source_file.write_text("same content and mtime", encoding="utf-8")
    ledger = tmp_path / "ledger.db"
    history = tmp_path / "history.db"

    first = main(
        _arguments(source, target, ledger, history),
        stdin=io.StringIO("execute\n"),
        stdout=io.StringIO(),
        stderr=io.StringIO(),
    )
    original_mtime = source_file.stat().st_mtime_ns
    source_file.chmod(stat.S_IREAD)
    try:
        assert source_file.stat().st_mtime_ns == original_mtime
        output = io.StringIO()
        errors = io.StringIO()
        second = main(
            _arguments(source, target, ledger, history),
            stdin=io.StringIO("execute\n"),
            stdout=output,
            stderr=errors,
        )

        assert first == EXIT_SUCCESS
        assert second == EXIT_SUCCESS, (output.getvalue(), errors.getvalue())
        assert "update=1" in output.getvalue()
        assert target_file.read_text(encoding="utf-8") == "same content and mtime"
        assert target_file.stat().st_file_attributes & stat.FILE_ATTRIBUTE_READONLY
    finally:
        source_file.chmod(stat.S_IWRITE)
        if target_file.exists():
            os.chmod(target_file, stat.S_IWRITE)


@pytest.mark.parametrize("frozen", (False, True))
def test_default_root_without_opt_in_is_development_unless_frozen(
    tmp_path: Path, frozen: bool,
) -> None:
    """M2-A1: only a frozen release defaults to the live root; others do not."""

    local = tmp_path / "local"
    library = tmp_path / "library"
    local.mkdir()
    library.mkdir()
    # The child installs the suite guard too, so a resolver that ever reached the
    # live root would be refused instead of writing there.
    script = """
import sys
sys.path.insert(0, sys.argv[3])
import _live_data_guard
_live_data_guard.install()
sys.frozen = sys.argv[1] == 'frozen'
from namisync.interfaces.cli import main
raise SystemExit(main(['inventory', sys.argv[2]]))
"""
    completed = subprocess.run(
        [
            sys.executable,
            "-c",
            script,
            "frozen" if frozen else "source",
            str(library),
            str(Path(__file__).parents[1]),
        ],
        cwd=Path(__file__).parents[2],
        env=dict(os.environ, LOCALAPPDATA=str(local)),
        text=True,
        capture_output=True,
        check=False,
    )

    assert completed.returncode == EXIT_SUCCESS, (completed.stdout, completed.stderr)
    used, unused = ("NamiSync", "NamiSync-Development")
    if not frozen:
        used, unused = unused, used
    assert (local / used / "ledger.db").is_file()
    assert (local / used / "history.db").is_file()
    assert not (local / unused).exists()


def test_real_module_and_console_entry_points_use_process_argv(tmp_path: Path) -> None:
    module = subprocess.run(
        [sys.executable, "-m", "namisync"],
        cwd=Path(__file__).parents[2],
        text=True,
        capture_output=True,
        check=False,
    )
    console = Path(sys.executable).with_name("namisync.exe")
    assert console.exists(), "editable/install build must provide namisync.exe"
    executable = subprocess.run(
        [str(console)],
        cwd=Path(__file__).parents[2],
        text=True,
        capture_output=True,
        check=False,
    )

    assert module.returncode == EXIT_USAGE
    assert executable.returncode == EXIT_USAGE
    assert "usage:" in module.stderr
    assert "usage:" in executable.stderr


def test_real_process_entry_points_run_sync_and_history(tmp_path: Path) -> None:
    console = Path(sys.executable).with_name("namisync.exe")
    entry_points = (
        [sys.executable, "-m", "namisync"],
        [str(console)],
    )
    for index, prefix in enumerate(entry_points):
        case = tmp_path / str(index)
        source = case / "source"
        target = case / "target"
        source.mkdir(parents=True)
        target.mkdir()
        (source / "payload.txt").write_text("real argv", encoding="utf-8")
        ledger = case / "ledger.db"
        history = case / "history.db"

        sync = subprocess.run(
            [*prefix, *_arguments(source, target, ledger, history)],
            cwd=Path(__file__).parents[2],
            input="execute\n",
            text=True,
            capture_output=True,
            check=False,
        )
        browsed = subprocess.run(
            [*prefix, "history", "--history-database", str(history)],
            cwd=Path(__file__).parents[2],
            text=True,
            capture_output=True,
            check=False,
        )

        assert sync.returncode == EXIT_SUCCESS, (sync.stdout, sync.stderr)
        assert (target / "payload.txt").read_text(encoding="utf-8") == "real argv"
        assert browsed.returncode == EXIT_SUCCESS, (browsed.stdout, browsed.stderr)
        assert "completed" in browsed.stdout


def test_real_process_entry_points_run_location_commands(
    tmp_path: Path,
) -> None:
    console = Path(sys.executable).with_name("namisync.exe")
    entry_points = (
        [sys.executable, "-m", "namisync"],
        [str(console)],
    )
    for index, prefix in enumerate(entry_points):
        case = tmp_path / str(index)
        root = case / "library"
        root.mkdir(parents=True)
        payload = root / "payload.txt"
        payload.write_text("initial", encoding="utf-8")
        ledger = case / "ledger.db"
        history = case / "history.db"
        databases = [
            "--database",
            str(ledger),
            "--history-database",
            str(history),
        ]

        inventory = subprocess.run(
            [*prefix, "inventory", str(root), *databases],
            cwd=Path(__file__).parents[2],
            text=True,
            capture_output=True,
            check=False,
        )
        baseline = subprocess.run(
            [*prefix, "baseline", str(root), *databases],
            cwd=Path(__file__).parents[2],
            text=True,
            capture_output=True,
            check=False,
        )
        payload.write_text("changed", encoding="utf-8")
        rebaseline = subprocess.run(
            [
                *prefix,
                "rebaseline",
                str(root),
                "--path",
                "payload.txt",
                "--accept-current-evidence",
                *databases,
            ],
            cwd=Path(__file__).parents[2],
            text=True,
            capture_output=True,
            check=False,
        )
        verify = subprocess.run(
            [*prefix, "verify", str(root), *databases],
            cwd=Path(__file__).parents[2],
            text=True,
            capture_output=True,
            check=False,
        )

        assert inventory.returncode == EXIT_SUCCESS, (
            inventory.stdout,
            inventory.stderr,
        )
        assert baseline.returncode == EXIT_SUCCESS, (
            baseline.stdout,
            baseline.stderr,
        )
        assert rebaseline.returncode == EXIT_SUCCESS, (
            rebaseline.stdout,
            rebaseline.stderr,
        )
        assert verify.returncode == EXIT_SUCCESS, (
            verify.stdout,
            verify.stderr,
        )
