"""Thin dispatcher-backed command-line adapter."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from collections import Counter
from collections.abc import Callable, Mapping
from contextvars import ContextVar
from dataclasses import asdict, fields, is_dataclass, replace
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path, PurePath
from types import SimpleNamespace
from typing import TextIO

from namisync.interfaces.cli_errors import Effect, Row, entry_for
from namisync.interfaces.command_ingress import (
    INVALID_COMMAND_REQUEST,
    MAX_COMMAND_ENVELOPE_BYTES,
    arguments_within_ingress_bound,
    ingress_bytes,
)
from namisync.interfaces.database_guidance import (
    RESET_REASONS,
    cli_check,
    cli_contract,
    cli_error,
    cli_history,
    cli_problems,
    cli_recovery,
    cli_refusal,
)
from namisync.interfaces.powershell import powershell_quoted as _powershell_quoted
from namisync.interfaces.task_port import SessionObservationSink
from namisync.interfaces.service import (
    HISTORY_ACTIVITY_KINDS,
    SELECTION_KINDS,
    CommitMismatch,
    CommitTokenError,
    CommitTokenMismatch,
    DatabaseAdmissionError,
    ExecutionAdmissionView,
    ForgetRefusal,
    ForgetRefused,
    LocationResolutionError,
    NamiSyncService,
    PathValidationError,
    PlanOptionOverrides,
    PlanReadiness,
    PruneRefused,
    prune_removals,
    PurgeRefused,
    RememberedLocationGone,
    RememberedLocationReplaced,
    RunScopeRefusal,
    SelectionRequest,
    SelectionRequestError,
    SemanticSettingsPatchView,
    SessionAdmissionRefused,
    SessionEventView,
    SessionRecordView,
    SyncPathInputError,
    classify_result,
    default_database_paths,
    is_operation_id,
    parse_commit_token,
)


EXIT_SUCCESS = 0
EXIT_USAGE = 2
EXIT_REFUSED = 3
EXIT_FAILED = 4
EXIT_CANCELED = 5
EXIT_PARTIAL = 6
EXIT_DEGRADED = 7
EXIT_MISMATCH = 8
EXIT_VERIFICATION_INCOMPLETE = 9
_LEDGER_MEMBERSHIP = {
    "current": "current",
    "earlier": "earlier (recorded against an earlier ledger; its ids are not looked up)",
    "unknown": "unknown (no usable ledger)",
    "unrecorded": (
        "not recorded (no ledger could be identified when this restore was recorded)"
    ),
}
_LISTED_MEMBERSHIP = {
    "earlier": "  (earlier ledger)", "unrecorded": "  (ledger not recorded)",
}
_LAYOUT_CONTROL = re.compile(
    "[\u0000-\u001f\u007f-\u009f\u00ad\u061c\u200b\u200e-\u200f"
    "\u2028-\u202e\u2060-\u206f\ufeff\\[]"
)
# The workflow's replaced-ledger refusal ends with the desktop's next step; on
# the command line the same review comes from running the command again.
_DESKTOP_PLAN_AGAIN = "Plan again to review it against the current ledger."
_SYNC_PLAN_AGAIN = "Rerun the same sync command to review a new plan."
# As above for an integrity run, which names a ledger here only for verify --run.
_DESKTOP_CHOOSE_AGAIN = "Choose the folder again."
_RUN_AGAIN = "Run this command again."
# How a result names that failure; it is also the run's recording-open issue.
_INTEGRITY_LEDGER_CHANGED = "IntegrityLedgerChanged: "
_RESOLVE_THEN_PLAN_AGAIN = "Resolve the listed refusals, then plan again."
# Refusals that execution preflight alone judges, by comparing the entries the
# plan reviewed with the live ones. Only a new scan can settle them; any other
# code (space, trash, roots) is judged at review too and needs the cause fixed.
_CHANGED_SINCE_PLAN_REFUSALS = frozenset(
    {
        "destination_appeared",
        "identity_changed",
        "metadata_changed",
        "mtime_changed",
        "observation_unavailable",
        "size_changed",
        "source_drift",
        "target_drift",
        "type_changed",
    }
)
# Machine output (--json): the result object's schema name and version, and how
# many destructive operations a sync review lists before counting the rest.
RESULT_SCHEMA = "namisync.result"
RESULT_SCHEMA_VERSION = 1
REVIEW_DESTRUCTIVE_LIST_BOUND = 1_000
# Ledger listings (inventory --no-refresh, missing list) print one page of rows:
# this many unless --limit says otherwise, and never more than the ledger's
# page bound.
LISTING_DEFAULT_LIMIT = 1_000
LISTING_MAX_LIMIT = 10_000
_COMMANDS = frozenset(
    {"sync", "history", "inventory", "baseline", "verify", "rebaseline",
     "check", "backup", "restore", "reset", "settings", "recent", "locations", "missing",
     "forget", "purge", "prune-history"}
)
# Commands whose action is a second word; --json results name both.
_GROUPED_COMMANDS = frozenset({"settings", "missing"})
_DAY_KEYS = ("all_details_days", "changes_days")
_SETTING_KEYS = (
    "filters", "deletion_policy", "trash_on_update", "preserve_created",
    "preserve_acl", "propagate_source_casing", "verify_after_execute", *_DAY_KEYS,
)
# settings set's own options, refused as values (see _settings_patch).
_SETTINGS_SET_OPTIONS = frozenset(
    {"--database", "--history-database", "--json", "-h", "--help"}
)
_VISIBILITY_WORDS = {
    "acknowledge": ("Acknowledged", "acknowledge"),
    "restore": ("Restored", "restore"),
}


class _CapturedLines:
    """One human stream under --json, kept as lines for the result's messages."""

    encoding = None

    def __init__(self, messages: list[dict[str, str]], stream: str) -> None:
        self._messages = messages
        self._stream = stream
        self._pending = ""

    def write(self, text: str) -> None:
        *lines, self._pending = (self._pending + text).split("\n")
        for line in lines:
            self._messages.append({"stream": self._stream, "text": line})

    def flush(self) -> None:
        pass

    def finish(self) -> None:
        if self._pending:
            self.write("\n")


class _JsonReport:
    """One --json invocation: its result fields, captured lines and event stream.

    Human text is printed exactly (``_safe`` leaves it as it is) into the
    captured streams, since the result is ASCII-escaped JSON.
    """

    def __init__(self, events: TextIO, command: str | None) -> None:
        self.command = command
        self.reason: str | None = None
        self.reason_detail: str | None = None
        self.fields: dict[str, object] = {}
        self.messages: list[dict[str, str]] = []
        self.stdout = _CapturedLines(self.messages, "stdout")
        self.stderr = _CapturedLines(self.messages, "stderr")
        self.events = events

    def result_line(self, exit_code: int) -> str:
        self.stdout.finish()
        self.stderr.finish()
        head = {
            "schema": RESULT_SCHEMA,
            "version": RESULT_SCHEMA_VERSION,
            "command": self.command,
            "exit_code": exit_code,
            "reason": self.reason,
            "reason_detail": self.reason_detail,
        }
        try:
            return _json_text({**head, **self.fields, "messages": self.messages})
        except ValueError:
            # Text that is not Unicode scalar values is refused, as at every
            # NamiSync JSON boundary; the outcome stays, its data does not.
            return _json_text({**head, "text_refused": True, "messages": []})

    def wait(self, session_id: str) -> None:
        self.events.write(_json_text({
            "type": "wait", "session_id": session_id, "reason": "another-process",
        }) + "\n")
        self.events.flush()

    def event(self, event: SessionEventView) -> None:
        try:
            line = _json_text({
                "type": "event",
                "session_id": event.session_id,
                "seq": event.sequence,
                "at": event.at,
                "schema_version": event.schema_version,
                "body_type": event.body_type,
                "body": _plain(event.body),
            })
        except (TypeError, ValueError) as error:
            # ValueError: text that is not Unicode scalars; TypeError: a body
            # value with no JSON form.
            line = _json_text({
                "type": "event-omitted",
                "session_id": event.session_id,
                "seq": event.sequence,
                "reason": "text-refused" if isinstance(error, ValueError) else "unrepresentable",
            })
        self.events.write(line + "\n")
        self.events.flush()


_JSON: ContextVar[_JsonReport | None] = ContextVar("namisync_cli_json", default=None)


def _json_text(value: object) -> str:
    """One line of ASCII JSON; ``ValueError`` for text that is not Unicode scalars."""

    # Strict UTF-8 refuses surrogate code units, paired or not, as the
    # persistence and interface encoders do; ASCII escaping then writes no
    # raw control or bidirectional character to either stream.
    json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")
    return json.dumps(value, ensure_ascii=True, allow_nan=False, separators=(",", ":"))


def _plain(value: object) -> object:
    """A view as JSON values: fields by name, enums by value, paths and times as text."""

    if value is None or type(value) in (bool, int, str, float):
        return value
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, PurePath):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if is_dataclass(value) and not isinstance(value, type):
        return {
            field.name: _plain(getattr(value, field.name))
            for field in fields(value)
            if not field.name.startswith("_")
        }
    if isinstance(value, SimpleNamespace):
        return _plain(vars(value))
    if isinstance(value, Mapping):
        if any(type(key) is not str for key in value):
            raise TypeError("JSON object keys must be text")
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    raise TypeError(f"no JSON form for {type(value).__name__}")


def _record(key: str, value: object) -> None:
    """Add a field to the --json result; nothing without --json."""

    report = _JSON.get()
    if report is not None:
        report.fields[key] = _plain(value)


def _reason(code: str, detail: str | None = None) -> None:
    """Say why the command ended as it did in the --json result."""

    report = _JSON.get()
    if report is not None:
        report.reason = code
        report.reason_detail = detail


def _unexpected_end(report: _JsonReport, error: BaseException) -> int:
    """End a --json command that raised: say what is known, and claim nothing more.

    An interrupt here came outside the session wait, which turns the first
    one into a cooperative cancellation, so no cancellation settled and exit
    ``5`` would claim one that did not happen; like any other unfinished
    command it exits ``4``.
    """

    command = report.command or "the command"
    if isinstance(error, KeyboardInterrupt):
        report.reason, report.reason_detail = "interrupted", None
        print(
            f"Interrupted before {command} finished. No cancellation was seen to "
            "settle, so none is reported.",
            file=report.stderr,
        )
    else:
        report.reason, report.reason_detail = "unexpected-error", type(error).__name__
        print(
            f"{command} stopped on an unexpected error: {type(error).__name__}: {error}",
            file=report.stderr,
        )
    print(
        "Not known here: whether a session it started ran or changed files, and "
        "what it recorded. Run namisync history to see the recorded runs before "
        "running the command again.",
        file=report.stderr,
    )
    return EXIT_FAILED


def _error_stream(raw_errors: TextIO) -> TextIO:
    """The stream the command's own human error lines go to, as ``_main`` chose it."""

    report = _JSON.get()
    return _OutputStream(raw_errors) if report is None else report.stderr


_EFFECT_UNKNOWN = (
    "Not known here: whether this command changed anything before it stopped; "
    "namisync history lists the runs it recorded."
)


_SETTLED = (
    "Its session had already finished, as shown above; namisync history lists "
    "what it recorded."
)


def _typed_end(
    error: BaseException,
    stderr: TextIO,
    *,
    nothing: str | None,
    settled: SessionRecordView | None = None,
    announce: str | None = None,
    unknown: str = _EFFECT_UNKNOWN,
) -> int | None:
    """End the command on a typed error ``cli_errors`` maps to a row, else None.

    ``nothing`` is the command's sentence for the phase it reached ("Nothing
    was planned."), given only while the ``try`` covers no write. It is
    printed only when the error's own effect is ``NOTHING`` too. Otherwise
    the effect is unknown (``unknown``, or the settled session's result when
    ``settled`` is given, which is recorded), and a refusal, whose exit ``3``
    says nothing was changed, ends ``4`` ``could-not-finish`` with the row's
    detail. ``announce`` is printed first.
    """

    row = entry_for(type(error))
    if not isinstance(row, Row):
        return None
    detail = row.detail(error) if callable(row.detail) else row.detail
    if announce is not None:
        print(announce, file=stderr)
    if settled is not None:
        _record("result", settled.result)
    unchanged = nothing is not None and settled is None and row.effect is Effect.NOTHING
    lead, reason, code = row.lead, row.reason, row.exit
    if not unchanged and code == EXIT_REFUSED:
        lead, reason, code = "Could not finish", "could-not-finish", EXIT_FAILED
    print(f"{lead}: {_safe(cli_error(error))}", file=stderr)
    print(row.guidance, file=stderr)
    if unchanged:
        print(nothing, file=stderr)
    else:
        print(_SETTLED if settled is not None else unknown, file=stderr)
    _reason(reason, detail)
    return code


def _headline(record: SessionRecordView) -> str:
    return "-" if record.result is None else f"{record.result.headline}"


def _json_spelled(arguments: list[str]) -> bool:
    """Whether ``--json`` is spelled out before any ``--``, read without parsing."""

    for argument in arguments:
        if type(argument) is not str:
            continue
        if argument == "--":
            return False
        if argument == "--json":
            return True
    return False


class _OutputStream:
    """Render otherwise unencodable text without taking ownership of a stream."""

    def __init__(self, stream: TextIO) -> None:
        self._stream = stream

    @property
    def encoding(self) -> str | None:
        return getattr(self._stream, "encoding", None)

    def write(self, text: str) -> None:
        self._stream.write(_encodable(text, self.encoding))

    def flush(self) -> None:
        self._stream.flush()


def _encodable(text: str, encoding: str | None) -> str:
    """``text`` with each character ``encoding`` cannot write as a [U+XXXX] marker."""

    if encoding:
        try:
            text.encode(encoding)
        except UnicodeEncodeError:
            replacements = {}
            for character in set(text):
                try:
                    character.encode(encoding)
                except UnicodeEncodeError:
                    replacements[ord(character)] = f"[U+{ord(character):04X}]"
            text = text.translate(replacements)
    return text


class _ArgumentParser(argparse.ArgumentParser):
    # Under --json, usage and help become the result's messages, uncolored.
    @property
    def color(self) -> bool:
        return self._color and _JSON.get() is None

    @color.setter
    def color(self, value: bool) -> None:
        self._color = value

    def error(self, message: str) -> None:
        super().error(_safe(message))

    def _print_message(self, message: str, file: TextIO | None = None) -> None:
        report = _JSON.get()
        if report is None:
            super()._print_message(message, _OutputStream(file or sys.stderr))
        elif message:
            (report.stdout if file is sys.stdout else report.stderr).write(message)


def build_parser() -> argparse.ArgumentParser:
    parser = _ArgumentParser(
        prog="namisync",
        description="Safety-first reviewed one-way file mirroring.",
    )
    subcommands = parser.add_subparsers(dest="command")

    sync = subcommands.add_parser(
        "sync", help="review and explicitly commit a one-way sync"
    )
    sync.add_argument("source", help="existing source directory")
    sync.add_argument("target", help="existing target directory")
    sync.add_argument(
        "--deletion-policy",
        choices=("trash", "additive"),
        default=None,
        help="one-plan override for target-only entries (default: saved setting)",
    )
    sync.add_argument(
        "--verify-after-copy",
        action="store_true",
        help="verify every successfully published file before the run settles",
    )
    commitment = sync.add_mutually_exclusive_group()
    commitment.add_argument(
        "--plan-only",
        action="store_true",
        help="print the review and a commit token, then exit without prompting",
    )
    commitment.add_argument(
        "--commit",
        metavar="TOKEN",
        help="plan again and execute only if the plan matches this reviewed token",
    )
    sync.add_argument("--database", help="override the local ledger path")
    sync.add_argument(
        "--history-database", help="override the independent history path"
    )
    sync.add_argument(
        "--operations-file",
        metavar="PATH",
        help="with --json --plan-only, also write every plan operation as one "
        "JSON line to this file, outside both roots",
    )
    selection = sync.add_argument_group(
        "operation selection",
        "Select or exclude planned operations for this run. Selecting starts "
        "from nothing and adds each match with what it depends on; excluding "
        "then removes matches and defers what depends on them. Give --commit "
        "the same selection that was reviewed.",
    )
    for verb, meaning in (("select", "select"), ("exclude", "exclude")):
        selection.add_argument(
            f"--{verb}-op",
            dest=f"{verb}_ops",
            action="append",
            default=[],
            type=_operation_id,
            metavar="ID",
            help=f"{meaning} the operation with this id, as the review lists it; repeatable",
        )
        selection.add_argument(
            f"--{verb}-op-file",
            dest=f"{verb}_op_file",
            # Appended so a second file is refused, not silently kept instead.
            action="append",
            default=[],
            metavar="PATH",
            help=f"{meaning} every operation id in this UTF-8 file, one per line",
        )
        selection.add_argument(
            f"--{verb}-kind",
            dest=f"{verb}_kinds",
            action="append",
            default=[],
            choices=SELECTION_KINDS,
            metavar="KIND",
            help=f"{meaning} every operation of this kind ({', '.join(SELECTION_KINDS)}); "
            "repeatable",
        )
        selection.add_argument(
            f"--{verb}-path",
            dest=f"{verb}_paths",
            action="append",
            default=[],
            metavar="RELATIVE_PATH",
            help=f"{meaning} every operation whose target is this root-relative "
            "path or inside it; repeatable",
        )
    options = sync.add_argument_group(
        "plan options for this run",
        "Override the saved Setup options for this plan only; nothing is saved. "
        "They change the plan, so give --commit the same ones.",
    )
    options.add_argument(
        "--exclude",
        action="append",
        default=[],
        metavar="PATTERN",
        help="leave paths matching this filter pattern out of the plan, in "
        "addition to the saved filters; repeatable",
    )
    for name, dest, meaning in (
        ("trash-on-update", "trash_on_update", "move replaced target files to NamiSync trash"),
        ("preserve-created", "preserve_created", "preserve creation times"),
        ("preserve-acl", "preserve_acl", "preserve access control lists"),
        ("propagate-casing", "propagate_casing", "rename targets to match source name casing"),
    ):
        switch = options.add_mutually_exclusive_group()
        switch.add_argument(
            f"--{name}", dest=dest, action="store_const", const=True, default=None,
            help=meaning,
        )
        switch.add_argument(
            f"--no-{name}", dest=dest, action="store_const", const=False, default=None,
            help=f"do not {meaning}",
        )

    history = subcommands.add_parser("history", help="browse retained sync history")
    history.add_argument("run", nargs="?", help="run token to show in detail")
    history.add_argument(
        "--limit", type=_positive_limit, default=20, help="maximum recent runs"
    )
    history.add_argument(
        "--kind",
        choices=HISTORY_ACTIVITY_KINDS,
        metavar="KIND",
        help=f"list only runs of this kind ({', '.join(HISTORY_ACTIVITY_KINDS)})",
    )
    history.add_argument(
        "--since",
        type=_since,
        metavar="DATE",
        help="list only runs started at or after this local date or time "
        "(2026-12-01, 2026-12-01T09:30, or with an offset such as +01:00 or Z)",
    )
    history.add_argument(
        "--after",
        metavar="CURSOR",
        help="continue a listing after the cursor its last page printed",
    )
    history.add_argument(
        "--database",
        help="ledger path read to mark which runs belong to it "
        "(default: the local ledger, unless --history-database is given)",
    )
    history.add_argument(
        "--history-database", help="override the independent history path"
    )

    inventory = subcommands.add_parser(
        "inventory", help="refresh and print one explicit location"
    )
    _add_location_arguments(inventory)
    inventory.add_argument(
        "--no-refresh",
        action="store_true",
        help="with --location-id, print the ledger's rows for the location "
        "without scanning it",
    )
    inventory.add_argument(
        "--limit",
        type=_page_limit,
        default=None,
        help=f"with --no-refresh, the most rows to print (1-{LISTING_MAX_LIMIT:,}; "
        f"default {LISTING_DEFAULT_LIMIT:,})",
    )
    inventory.add_argument(
        "--after",
        metavar="ROW",
        help="with --no-refresh, continue after the row its last page named",
    )

    baseline = subcommands.add_parser(
        "baseline", help="create evidence for files that have no baseline"
    )
    _add_location_arguments(baseline)

    verify = subcommands.add_parser(
        "verify", help="verify current files against retained evidence"
    )
    _add_location_arguments(verify)
    verify.add_argument(
        "--run",
        metavar="RUN",
        help="verify only the files this sync run (as `namisync history` lists "
        "it) copied, in the location it wrote; given instead of ROOT, "
        "--location-id and --path",
    )

    rebaseline = subcommands.add_parser(
        "rebaseline",
        help="explicitly accept current evidence for selected files",
    )
    _add_location_arguments(rebaseline, selected_paths_required=True)
    rebaseline.add_argument(
        "--accept-current-evidence",
        action="store_true",
        required=True,
        help="confirm that selected current bytes become the new evidence",
    )

    check = subcommands.add_parser(
        "check", help="check the ledger and history databases as they are"
    )
    _add_database_arguments(check)

    backup = subcommands.add_parser(
        "backup", help="back up the ledger and history databases"
    )
    _add_database_arguments(backup)

    restore = subcommands.add_parser(
        "restore",
        help="replace the ledger or history database with a NamiSync backup",
    )
    restore.add_argument(
        "role",
        choices=("ledger", "history"),
        help="the database to replace",
    )
    restore.add_argument(
        "backup", metavar="BACKUP", help="a backup file written by namisync backup"
    )
    _add_database_arguments(restore)

    reset = subcommands.add_parser(
        "reset", help="archive one database and start it empty",
        description="Close NamiSync. Review what the live database will lose, then type "
        "reset to confirm. Your files are not touched.",
    )
    reset.add_argument("role", choices=("ledger", "history"), help="the database to reset")
    reset_mode = reset.add_mutually_exclusive_group()
    reset_mode.add_argument(
        "--review-only", action="store_true", help="print the review and its token without resetting",
    )
    reset_mode.add_argument(
        "--commit", metavar="TOKEN", help="reset only if the database still matches the review",
    )
    _add_database_arguments(reset)

    settings = subcommands.add_parser(
        "settings", help="show or change Setup and History defaults"
    )
    settings_actions = settings.add_subparsers(
        dest="action", required=True, metavar="ACTION"
    )
    settings_show = settings_actions.add_parser(
        "show", help="print the saved settings"
    )
    _add_database_arguments(settings_show)
    settings_set = settings_actions.add_parser(
        "set",
        help="save one setting",
        description="Save one setting. all_details_days and changes_days take whole days. "
        "filters takes zero or more patterns and replaces the saved list "
        "(none clears it; put options before KEY, and -- before a pattern "
        "that starts with -); "
        "deletion_policy takes trash or additive; the others take true or false.",
    )
    settings_set.add_argument(
        "key", metavar="KEY", help="one of " + ", ".join(_SETTING_KEYS)
    )
    settings_set.add_argument("values", nargs="*", metavar="VALUE")
    _add_database_arguments(settings_set)

    recent = subcommands.add_parser(
        "recent", help="list the locations recent syncs used, from the ledger"
    )
    _add_database_arguments(recent)

    locations = subcommands.add_parser(
        "locations",
        help="list every location the ledger holds, with its id and row counts",
    )
    _add_database_arguments(locations)

    forget = subcommands.add_parser(
        "forget",
        help="remove one location and everything the ledger knows about it; "
        "no file is touched",
        description="Review what forgetting a location removes from the ledger "
        "(its inventory rows, the sync pairings that use it and their file "
        "correspondence), then confirm. Its files are not touched. --review-only "
        "prints the review and a token; --commit TOKEN forgets exactly what that "
        "review showed, without prompting.",
    )
    forget.add_argument(
        "--location-id", type=_positive_id, required=True,
        help="the location, as namisync locations prints it",
    )
    forget_mode = forget.add_mutually_exclusive_group()
    forget_mode.add_argument(
        "--review-only",
        action="store_true",
        help="print the review and its token, then exit without forgetting",
    )
    forget_mode.add_argument(
        "--commit",
        metavar="TOKEN",
        help="forget the location if it still matches the review that printed TOKEN",
    )
    _add_database_arguments(forget)

    purge = subcommands.add_parser(
        "purge",
        help="remove one location's acknowledged-missing rows from the ledger; "
        "no file is touched",
        description="Review the rows of a location that Inventory shows as "
        "acknowledged missing, and the file correspondence naming them, then "
        "confirm their removal from the ledger. The location, its other rows "
        "and its sync pairings stay, and no file is touched. --review-only "
        "prints the review and a token; --commit TOKEN purges exactly what that "
        "review showed, without prompting.",
    )
    purge.add_argument(
        "--location-id", type=_positive_id, required=True,
        help="the location, as namisync locations prints it",
    )
    purge_mode = purge.add_mutually_exclusive_group()
    purge_mode.add_argument(
        "--review-only",
        action="store_true",
        help="print the review and its token, then exit without purging",
    )
    purge_mode.add_argument(
        "--commit",
        metavar="TOKEN",
        help="purge the rows if they still match the review that printed TOKEN",
    )
    _add_database_arguments(purge)

    prune = subcommands.add_parser(
        "prune-history", help="review and remove old file details from History",
    )
    prune.add_argument("--all-details-days", type=int, metavar="N", help="days to keep every detail this time")
    prune.add_argument("--changes-days", type=int, metavar="N", help="days to keep changes this time")
    prune_mode = prune.add_mutually_exclusive_group()
    prune_mode.add_argument("--review-only", action="store_true", help="show counts and a token only")
    prune_mode.add_argument("--commit", metavar="TOKEN", help="prune only what this token reviewed")
    _add_database_arguments(prune)

    missing = subcommands.add_parser(
        "missing", help="list, acknowledge or restore missing files in the ledger"
    )
    missing_actions = missing.add_subparsers(
        dest="action", required=True, metavar="ACTION"
    )
    missing_list = missing_actions.add_parser(
        "list", help="print a location's missing rows from the ledger"
    )
    missing_list.add_argument(
        "--location-id", type=_positive_id, required=True,
        help="the location, as inventory and recent print it",
    )
    missing_list.add_argument(
        "--acknowledged",
        action="store_true",
        help="list the acknowledged missing rows instead",
    )
    missing_list.add_argument(
        "--limit",
        type=_page_limit,
        default=LISTING_DEFAULT_LIMIT,
        help=f"the most rows to print (1-{LISTING_MAX_LIMIT:,}; default "
        f"{LISTING_DEFAULT_LIMIT:,})",
    )
    missing_list.add_argument(
        "--after", metavar="ROW", help="continue after the row its last page named",
    )
    _add_database_arguments(missing_list)
    # A grouped command's options are its actions': they follow the action.
    grouped = {settings: [settings_show, settings_set], missing: [missing_list]}
    for action, meaning in (
        ("acknowledge", "hide missing rows from the default view; their evidence is kept"),
        ("restore", "show acknowledged missing rows again; no file is restored"),
    ):
        visibility = missing_actions.add_parser(action, help=meaning)
        visibility.add_argument(
            "--location-id", type=_positive_id, required=True,
            help="the location, as inventory and recent print it",
        )
        scope = visibility.add_mutually_exclusive_group(required=True)
        scope.add_argument(
            "--path",
            dest="paths",
            action="append",
            metavar="RELATIVE_PATH",
            help="the missing rows at this root-relative path or under it; repeatable",
        )
        scope.add_argument(
            "--all", action="store_true", help="every missing row of the location",
        )
        _add_database_arguments(visibility)
        grouped[missing].append(visibility)

    for command in subcommands.choices.values():
        for leaf in grouped.get(command, (command,)):
            leaf.add_argument(
                "--json",
                action="store_true",
                help="print one JSON result object on standard output and events "
                "as JSON lines on standard error",
            )
    return parser


def _add_database_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--database", help="override the local ledger path")
    parser.add_argument(
        "--history-database", help="override the independent history path"
    )


def _add_location_arguments(
    parser: argparse.ArgumentParser,
    *,
    selected_paths_required: bool = False,
) -> None:
    parser.add_argument(
        "location",
        nargs="?",
        metavar="ROOT",
        help="current root path (never interpreted as a location id)",
    )
    parser.add_argument(
        "--location-id",
        type=_positive_id,
        help="explicit retained ledger location id",
    )
    parser.add_argument(
        "--path",
        dest="selected_paths",
        action="append",
        default=[],
        required=selected_paths_required,
        metavar="RELATIVE_PATH",
        help="exact root-relative path; repeat for a selected scope",
    )
    parser.add_argument(
        "--mount",
        dest="selected_mount",
        help="explicit current mount from an ambiguity candidate list",
    )
    parser.add_argument("--database", help="override the local ledger path")
    parser.add_argument(
        "--history-database", help="override the independent history path"
    )


def main(
    argv: list[str] | None = None,
    *,
    stdin: TextIO | None = None,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
) -> int:
    arguments = sys.argv[1:] if argv is None else argv
    input_stream = sys.stdin if stdin is None else stdin
    raw_output = sys.stdout if stdout is None else stdout
    raw_errors = sys.stderr if stderr is None else stderr
    # Usage errors come before the parser knows a command's options, so they
    # are machine output only when --json is spelled out in full.
    report = None
    if _json_spelled(arguments):
        first = arguments[0] if arguments else None
        report = _JsonReport(
            raw_errors, first if type(first) is str and first in _COMMANDS else None
        )
    context = _JSON.set(report)
    try:
        try:
            code = _main(arguments, input_stream, raw_output, raw_errors)
        except (Exception, KeyboardInterrupt) as error:
            # A typed error the table maps ends with its row, in text mode too;
            # where the command stopped is not known here.
            code = _typed_end(error, _error_stream(raw_errors), nothing=None)
            report = _JSON.get()
            if code is None:
                if report is None:
                    raise
                # Exactly one result object under --json, whatever ended the command.
                code = _unexpected_end(report, error)
        report = _JSON.get()
    finally:
        _JSON.reset(context)
    if report is not None:
        raw_output.write(report.result_line(code) + "\n")
        raw_output.flush()
    return code


def _main(
    arguments: list[str],
    input_stream: TextIO,
    raw_output: TextIO,
    raw_errors: TextIO,
) -> int:
    report = _JSON.get()
    if report is None:
        output = _OutputStream(raw_output)
        errors = _OutputStream(raw_errors)
    else:
        output, errors = report.stdout, report.stderr
    if not arguments_within_ingress_bound(arguments):
        print(INVALID_COMMAND_REQUEST, file=errors)
        _reason("invalid-request")
        return EXIT_USAGE
    parser = build_parser()
    if not arguments:
        parser.print_usage(errors)
        return EXIT_USAGE
    try:
        namespace = parser.parse_args(arguments)
    except SystemExit as error:
        _reason("usage" if error.code else "help")
        return int(error.code)
    if getattr(namespace, "json", False) and report is None:
        # An abbreviated --json, which only the parser recognizes.
        report = _JsonReport(raw_errors, None)
        _JSON.set(report)
        output, errors = report.stdout, report.stderr
    if report is not None:
        report.command = (
            f"{namespace.command} {namespace.action}"
            if namespace.command in _GROUPED_COMMANDS
            else namespace.command
        )

    if namespace.command == "settings":
        return _run_settings(namespace, output, errors)
    if namespace.command == "recent":
        return _run_recent(namespace, output, errors)
    if namespace.command == "locations":
        return _run_locations(namespace, output, errors)
    if namespace.command == "prune-history":
        return _run_prune(namespace, input_stream, output, errors)
    if namespace.command in ("forget", "purge"):
        return _run_location_maintenance(namespace, input_stream, output, errors)
    if namespace.command == "missing":
        return _run_missing(namespace, output, errors)
    if namespace.command == "inventory" and namespace.no_refresh:
        return _run_inventory_listing(namespace, output, errors)
    if namespace.command == "inventory" and (
        namespace.limit is not None or namespace.after is not None
    ):
        print("Input error: --limit and --after list the ledger's rows, so they need --no-refresh.", file=errors)
        print(
            "Add --no-refresh with --location-id ID to list without scanning, or "
            "leave them out to refresh.",
            file=errors,
        )
        _reason("usage", "listing-needs-no-refresh")
        return EXIT_USAGE

    if namespace.command == "sync":
        # Id files are part of the request, so they share the argument bound.
        budget = MAX_COMMAND_ENVELOPE_BYTES - ingress_bytes(arguments)
        return _run_sync(namespace, input_stream, output, errors, budget)
    if namespace.command == "history":
        return _run_history(namespace, output, errors)
    if namespace.command in {
        "inventory",
        "baseline",
        "verify",
        "rebaseline",
    }:
        return _run_location_workflow(namespace, output, errors)
    if namespace.command in {"check", "backup", "restore", "reset"}:
        return _run_maintenance(namespace, input_stream, output, errors)
    parser.print_usage(errors)
    _reason("usage")
    return EXIT_USAGE


def _run_sync(
    namespace: argparse.Namespace,
    stdin: TextIO,
    stdout: TextIO,
    stderr: TextIO,
    budget: int,
) -> int:
    machine = _JSON.get() is not None
    if machine and not namespace.plan_only and namespace.commit is None:
        print(
            "Input error: sync --json needs --plan-only or --commit TOKEN, "
            "because it never reads standard input.",
            file=stderr,
        )
        print(
            "Review with --plan-only, then run the same command with --commit "
            "and the token it printed.",
            file=stderr,
        )
        _reason("usage", "json-needs-plan-only-or-commit")
        return EXIT_USAGE
    if namespace.operations_file is not None and not (machine and namespace.plan_only):
        print("Input error: --operations-file needs --json and --plan-only.", file=stderr)
        print(
            "Add --json --plan-only to write the plan's operations, or leave out "
            "--operations-file.",
            file=stderr,
        )
        _reason("usage", "operations-file-needs-json-plan-only")
        return EXIT_USAGE
    expected_token = None
    if namespace.commit is not None:
        try:
            expected_token = parse_commit_token(namespace.commit)
        except CommitTokenError as error:
            # The message is the codec's fixed text; the token is never echoed.
            print(f"Input error: the --commit value is {error}.", file=stderr)
            print(
                "Copy the token that `namisync sync SOURCE TARGET --plan-only` "
                "printed, or run that command again.",
                file=stderr,
            )
            _reason("input", "commit-token-unreadable")
            return EXIT_USAGE
    selection = _selection_request(namespace, budget, stderr)
    if type(selection) is int:
        return selection
    try:
        overrides = PlanOptionOverrides(
            exclude=tuple(namespace.exclude),
            trash_on_update=namespace.trash_on_update,
            preserve_created=namespace.preserve_created,
            preserve_acl=namespace.preserve_acl,
            propagate_source_casing=namespace.propagate_casing,
        )
    except ValueError as error:
        print(f"Input error: an --exclude pattern is refused: {_safe(error)}.", file=stderr)
        print(
            "Give at most 64 nonempty patterns, each up to 1,024 bytes and "
            "16,384 in all, with the saved filters. Nothing was opened.",
            file=stderr,
        )
        _reason("input", "exclude-pattern")
        return EXIT_USAGE
    default_ledger, default_history = default_database_paths()
    ledger = Path(namespace.database).resolve() if namespace.database else default_ledger
    history = (
        Path(namespace.history_database).resolve()
        if namespace.history_database
        else default_history
    )

    try:
        service = NamiSyncService(ledger, history)
    except (OSError, ValueError) as error:
        if (code := _typed_end(error, stderr, nothing="Nothing was opened.")) is not None:
            return code
        print(f"Configuration error: {_safe(error)}", file=stderr)
        print(
            "Use distinct local ledger, history, and settings paths outside "
            "the managed roots.",
            file=stderr,
        )
        _reason("configuration")
        return EXIT_USAGE
    try:
        operations_file = None
        if namespace.operations_file is not None:
            # Before the pair is opened or migrated, so a refused path changes nothing.
            try:
                operations_file = service.validate_plan_output_path(
                    namespace.operations_file, namespace.source, namespace.target,
                )
            except (OSError, ValueError) as error:
                if (code := _typed_end(error, stderr, nothing="Nothing was written.")) is not None:
                    return code
                print(
                    f"Input error: the --operations-file path is refused: {_safe(error)}.",
                    file=stderr,
                )
                print(
                    "Name a file outside both sync roots that is not a NamiSync "
                    "database, one of its files or settings.json. Nothing was written.",
                    file=stderr,
                )
                _reason("input", "operations-file-refused")
                return EXIT_USAGE
        refusal = _database_refusal(
            service, stdout, stderr,
            roots=(namespace.source, namespace.target), paired=True,
            selected=_selected_databases(namespace, ledger, history),
        )
        if refusal is not None:
            return refusal
        plan_session = None
        try:
            # One service effect per try, so a failure while waiting is never
            # reported as a plan that did not start.
            try:
                plan_session = service.start_plan(
                    namespace.source,
                    namespace.target,
                    deletion_policy=namespace.deletion_policy,
                    overrides=None if overrides == PlanOptionOverrides() else overrides,
                )
            except SyncPathInputError as error:
                print(f"Input error: {_safe(error)}", file=stderr)
                print(
                    "Choose two existing, distinct, non-nested directories and retry.",
                    file=stderr,
                )
                _reason("input", "sync-roots")
                return EXIT_USAGE
            except (OSError, ValueError) as error:
                if (code := _typed_end(error, stderr, nothing="Nothing was planned.")) is not None:
                    return code
                print(f"Planning input error: {_safe(error)}", file=stderr)
                print(
                    "Use accessible roots and distinct local database paths outside both roots.",
                    file=stderr,
                )
                _reason("input", "planning")
                return EXIT_USAGE
            except SessionAdmissionRefused as error:
                print(f"Planning refused: {_safe(error)}", file=stderr)
                _reason("admission-refused", "planning")
                return EXIT_REFUSED
            except Exception as error:
                if (code := _typed_end(error, stderr, nothing="Nothing was planned.")) is not None:
                    return code
                print(f"Planning could not start: {_safe(error)}", file=stderr)
                _reason("could-not-start", "planning")
                return EXIT_FAILED
            try:
                plan_record = _wait_for_result(
                    service, plan_session.session_id, stdout, stderr
                )
            except Exception as error:
                if (code := _typed_end(error, stderr, nothing=None)) is not None:
                    return code
                print(f"Planning did not settle: {_safe(error)}", file=stderr)
                _reason("did-not-settle", "planning")
                return EXIT_FAILED
        finally:
            if plan_session is not None:
                _close_terminal(service, plan_session.session_id, stderr)

        if (
            plan_record.result is None
            or plan_record.result.filesystem != "completed"
        ):
            _render_terminal_error("Planning", plan_record, stderr)
            _reason("planning-did-not-complete")
            return _exit_for_record(plan_record)

        if not selection.empty:
            # Before the review, so it, the token and any commit use this selection.
            try:
                service.apply_selection_request(
                    plan_session.request_id, selection, expected_token=expected_token,
                )
            except CommitTokenMismatch as mismatch:
                _render_commit_mismatch(mismatch, stderr, selection_applied=False)
                return EXIT_REFUSED
            except SelectionRequestError as error:
                return _render_selection_refusal(error, stderr)
        review = service.get_plan_review(plan_session.request_id)
        _render_plan(review, stdout)
        readiness = review.readiness
        if machine:
            _record(
                "review",
                _review_summary(review, service.preview_selection(plan_session.request_id)),
            )
        if operations_file is not None:
            try:
                count = _write_operations_file(operations_file, review.operations)
            except (OSError, ValueError) as error:
                print(
                    f"The operations file could not be written: {_safe(error)}",
                    file=stderr,
                )
                print(
                    f"{_safe(operations_file)} was left as it was and no commit "
                    "token was issued. Check the folder and free space, then run "
                    "the command again.",
                    file=stderr,
                )
                _reason("operations-file-failed")
                return EXIT_FAILED
            _record("operations_file", {"path": operations_file, "operations": count})
        if readiness is PlanReadiness.REFUSED:
            print(
                f"Plan is not executable. {_RESOLVE_THEN_PLAN_AGAIN}",
                file=stderr,
            )
            _reason("plan-refused")
            return EXIT_REFUSED
        # Under --commit the token is compared first, so a plan emptied since
        # review is refused as a changed plan rather than reported as done.
        if expected_token is None:
            if readiness is PlanReadiness.NOTHING_TO_DO:
                print(
                    "Nothing to do: this plan has no operations. Run the same "
                    "sync command again after the source changes.",
                    file=stdout,
                )
                _reason("nothing-to-do")
                return EXIT_SUCCESS
            if readiness is PlanReadiness.NOTHING_CAN_RUN:
                print(
                    "Nothing can run: every operation in this plan is blocked "
                    "or deferred. Resolve the listed exclusions, then plan again.",
                    file=stderr,
                )
                _reason("nothing-can-run")
                return EXIT_REFUSED
            if readiness is PlanReadiness.NOTHING_SELECTED:
                print(
                    "Nothing is selected: this command's selection leaves out "
                    "every operation that could run. Change its --select-* and "
                    "--exclude-* options, then run it again.",
                    file=stderr,
                )
                _reason("nothing-selected")
                return EXIT_REFUSED

        selection_preview = service.preview_selection(plan_session.request_id)
        irreversible_updates = selection_preview.irreversible_update_count
        if irreversible_updates:
            print(
                "Warning: "
                f"{irreversible_updates} update(s) will replace target bytes "
                "without moving the old versions to NamiSync trash.",
                file=stdout,
            )
        if namespace.plan_only:
            token = service.issue_commit_token(plan_session.request_id)
            _record("token", token.encode())
            print(f"Commit token: {token.encode()}", file=stdout)
            print(
                "To execute this exact plan, run the same sync command with "
                "--commit and this token in place of --plan-only.",
                file=stdout,
            )
            return EXIT_SUCCESS
        if expected_token is None:
            prompt = (
                "Type 'execute' to acknowledge this irreversible risk and commit "
                "the exact plan, or press Enter to leave it uncommitted: "
                if irreversible_updates
                else "Type 'execute' to commit this exact plan, or press Enter "
                "to leave it uncommitted: "
            )
            print(prompt, end="", file=stdout)
            stdout.flush()
            confirmation = stdin.readline().strip()
            if confirmation != "execute":
                print("Plan left uncommitted; no files or ledger configuration changed.", file=stdout)
                return EXIT_SUCCESS

        execution_session = None
        try:
            try:
                admission = service.start_execution(
                    plan_session.request_id,
                    verify_after_execute=namespace.verify_after_copy,
                    expected_revision=selection_preview.revision,
                    destructive_acknowledged=True,
                    expected_token=expected_token,
                )
            except CommitTokenMismatch as mismatch:
                _render_commit_mismatch(mismatch, stderr)
                return EXIT_REFUSED
            except SessionAdmissionRefused as error:
                print(f"Execution refused: {_safe(error)}", file=stderr)
                _reason("admission-refused", "execution")
                return EXIT_REFUSED
            except Exception as error:
                if (code := _typed_end(error, stderr, nothing="Nothing was executed.")) is not None:
                    return code
                print(f"Execution could not start: {_safe(error)}", file=stderr)
                _reason("could-not-start", "execution")
                return EXIT_FAILED
            if isinstance(admission, ExecutionAdmissionView):
                print(
                    "Execution was not admitted: "
                    f"{admission.disposition}. Re-open the current plan "
                    "review and retry.",
                    file=stderr,
                )
                _reason("execution-not-admitted", admission.disposition)
                return EXIT_REFUSED
            execution_session = admission
            if expected_token is not None:
                _record("commit", {
                    "outcome": "match",
                    "executing": len(selection_preview.selected_operation_ids),
                })
                print(
                    "Commit token matches this plan and selection; executing "
                    f"{len(selection_preview.selected_operation_ids):,} reviewed "
                    "operation(s).",
                    file=stdout,
                )
            execution_items: list[object] = []
            # Execution was admitted: nothing below is reported as never started.
            try:
                execution_record = _wait_for_result(
                    service,
                    execution_session.session_id,
                    stdout,
                    stderr,
                    observed_items=execution_items,
                )
            except Exception as error:
                if (code := _typed_end(error, stderr, nothing=None)) is not None:
                    return code
                print(f"Execution did not settle: {_safe(error)}", file=stderr)
                print(_EFFECT_UNKNOWN, file=stderr)
                _reason("did-not-settle", "execution")
                return EXIT_FAILED
            try:
                execution_details = service.get_execution_details(
                    execution_session.run_id
                )
            except Exception as error:
                if (code := _typed_end(
                    error, stderr, nothing=None, settled=execution_record,
                    announce=(
                        f"Execution finished (headline={_headline(execution_record)}), "
                        "but its details could not be read."
                    ),
                )) is not None:
                    return code
                _record("result", execution_record.result)
                print(
                    f"Execution finished (headline={_headline(execution_record)}), "
                    f"but its details could not be read: {_safe(error)}",
                    file=stderr,
                )
                print(
                    f"Run namisync history {_safe(execution_session.run_id)} to "
                    "see what it recorded.",
                    file=stderr,
                )
                _reason("could-not-finish", "execution")
                return EXIT_FAILED
        finally:
            if execution_session is not None:
                _close_terminal(service, execution_session.session_id, stderr)

        _render_execution(
            execution_record,
            execution_details,
            _terminal_items(
                service,
                execution_session.run_id,
                execution_record,
                execution_items,
                stderr,
            ),
            stdout,
            stderr,
        )
        return _exit_for_record(execution_record)
    finally:
        _close_service(service, stderr)


def _selection_request(
    namespace: argparse.Namespace, budget: int, stderr: TextIO,
) -> SelectionRequest | int:
    """The selection options as one request, or a usage exit; nothing is opened."""

    ids: dict[str, frozenset[str]] = {}
    for verb in ("select", "exclude"):
        found = list(getattr(namespace, f"{verb}_ops"))
        paths = getattr(namespace, f"{verb}_op_file")
        if len(paths) > 1:
            print(
                f"Usage error: --{verb}-op-file is given {len(paths):,} times; "
                "it takes one file.",
                file=stderr,
            )
            print(
                "Put every id in one file, or give the others with "
                f"--{verb}-op.",
                file=stderr,
            )
            _reason("usage", "repeated-op-file")
            return EXIT_USAGE
        if paths:
            read = _read_op_file(f"--{verb}-op-file", paths[0], budget, stderr)
            if type(read) is int:
                return read
            listed, size = read
            budget -= size + 1
            found.extend(listed)
        ids[verb] = frozenset(found)
    for options, selected, excluded in (
        ("--select-op and --exclude-op (or their files)", ids["select"], ids["exclude"]),
        ("--select-kind and --exclude-kind",
         frozenset(namespace.select_kinds), frozenset(namespace.exclude_kinds)),
        ("--select-path and --exclude-path",
         frozenset(namespace.select_paths), frozenset(namespace.exclude_paths)),
    ):
        both = selected & excluded
        if both:
            print(
                f"Usage error: {options} both name {_safe(min(both))}.", file=stderr
            )
            print("Name each value to select or to exclude, not both.", file=stderr)
            _reason("usage", "selection-conflict")
            return EXIT_USAGE
    try:
        return SelectionRequest(
            select_ids=ids["select"],
            exclude_ids=ids["exclude"],
            select_kinds=frozenset(namespace.select_kinds),
            exclude_kinds=frozenset(namespace.exclude_kinds),
            select_paths=frozenset(namespace.select_paths),
            exclude_paths=frozenset(namespace.exclude_paths),
        )
    except ValueError as error:
        print(
            "Input error: a --select-path or --exclude-path value is not a "
            f"path inside a root: {_safe(error)}.",
            file=stderr,
        )
        print(
            "Give a path relative to the roots, such as Photos\\2024, as the "
            "review prints it. Nothing was opened.",
            file=stderr,
        )
        _reason("input", "selection-path")
        return EXIT_USAGE


def _read_op_file(
    option: str, path: str, budget: int, stderr: TextIO,
) -> tuple[list[str], int] | int:
    """The ids an id file lists, and its size, or a usage exit.

    The file is part of the request: with the arguments it stays within the
    65,536-byte bound, and at most that much is read.
    """

    problem = "is not an existing file"
    if _is_file(path):
        try:
            with open(path, "rb") as stream:
                # One separator byte joins the file to the request, as between arguments.
                data = stream.read(max(budget - 1, 0) + 1)
        except OSError as error:
            problem = f"could not be read: {_safe(error.strerror or error)}"
        else:
            lines = None
            if len(data) + 1 > budget:
                problem = (
                    "and the arguments together exceed the 65,536-byte request "
                    "bound; split the selection across runs or use --select-kind "
                    "and --select-path"
                )
            else:
                try:
                    lines = [line.strip() for line in data.decode("utf-8-sig").splitlines()]
                except UnicodeDecodeError:
                    problem = "is not UTF-8 text"
            if lines is not None:
                bad = next(
                    (
                        number
                        for number, line in enumerate(lines, 1)
                        if line and not is_operation_id(line)
                    ),
                    None,
                )
                listed = [line for line in lines if line]
                if bad is not None:
                    problem = f"has a line that is not an operation id (line {bad:,})"
                elif not listed and option == "--select-op-file":
                    # Selecting from an empty list must not mean the default selection.
                    problem = "lists no operation ids, so it selects nothing"
                else:
                    return listed, len(data)
    print(f"Input error: the file given to {option} {problem}.", file=stderr)
    print(
        "List one operation id per line (32 lowercase hexadecimal digits, as "
        "the review and the operations file give them). Nothing was opened.",
        file=stderr,
    )
    _reason("input", "op-file-refused")
    return EXIT_USAGE


def _render_selection_refusal(error: SelectionRequestError, errors: TextIO) -> int:
    """Name the ids this plan cannot toggle; an unknown id is an input error."""

    bound = 10
    _record("selection_refused", {
        "unknown": error.unknown,
        "excluded": [
            {
                "operation_id": exclusion.op_id,
                "outcome": exclusion.outcome,
                "reason": exclusion.reason,
            }
            for exclusion in error.excluded
        ],
    })
    if error.unknown:
        shown = ", ".join(_safe(op_id) for op_id in error.unknown[:bound])
        more = len(error.unknown) - bound
        print(
            f"Selection refused: this plan has no operation with {len(error.unknown):,} "
            f"of the ids given: {shown}{f', and {more:,} more' if more > 0 else ''}.",
            file=errors,
        )
        print(
            "Ids come from the review of the plan made now: run the same sync "
            "command with --plan-only to see them (add --json --operations-file "
            "PATH to list every one).",
            file=errors,
        )
    if error.excluded:
        print(
            f"Selection refused: the plan already leaves out {len(error.excluded):,} "
            "of the operations named, so they can be neither selected nor excluded:",
            file=errors,
        )
        for exclusion in error.excluded[:bound]:
            print(
                f"  {_safe(exclusion.op_id)} "
                f"{exclusion.outcome.value.upper()}={exclusion.reason}",
                file=errors,
            )
        if len(error.excluded) > bound:
            print(f"  and {len(error.excluded) - bound:,} more", file=errors)
        print(
            "Blocked and deferred operations never run. Leave these ids out, or "
            "resolve the listed reasons and plan again.",
            file=errors,
        )
    print("Nothing was executed.", file=errors)
    if error.unknown:
        _reason("selection-refused", "unknown-operation")
        return EXIT_USAGE
    _reason("selection-refused", "excluded-operation")
    return EXIT_REFUSED


def _run_location_workflow(
    namespace: argparse.Namespace,
    stdout: TextIO,
    stderr: TextIO,
) -> int:
    run_token = getattr(namespace, "run", None)
    if run_token is not None:
        if (
            namespace.location is not None
            or namespace.location_id is not None
            or namespace.selected_paths
        ):
            print(
                "Input error: --run cannot be combined with ROOT, --location-id "
                "or --path.",
                file=stderr,
            )
            print(
                "The run names its target and the files it copied; give --run "
                "RUN alone, or ROOT or --location-id ID with any --path.",
                file=stderr,
            )
            _reason("input", "run-with-scope")
            return EXIT_USAGE
        if not run_token:
            print("Input error: --run needs a run token.", file=stderr)
            print(
                "Copy the run token from `namisync history` and retry.",
                file=stderr,
            )
            _reason("input", "run-empty")
            return EXIT_USAGE
        root_path = location_id = None
    else:
        try:
            root_path, location_id = _location_selection(namespace)
        except ValueError as error:
            print(f"Location input error: {_safe(error)}", file=stderr)
            print(
                "Provide exactly one ROOT or --location-id ID and retry.",
                file=stderr,
            )
            _reason("input", "location-selector")
            return EXIT_USAGE

    default_ledger, default_history = default_database_paths()
    ledger = Path(namespace.database).resolve() if namespace.database else default_ledger
    history = (
        Path(namespace.history_database).resolve()
        if namespace.history_database
        else default_history
    )
    selected_paths = tuple(namespace.selected_paths)
    try:
        service = NamiSyncService(ledger, history)
    except (OSError, ValueError) as error:
        if (code := _typed_end(error, stderr, nothing="Nothing was opened.")) is not None:
            return code
        print(f"Configuration error: {_safe(error)}", file=stderr)
        print(
            "Use distinct local ledger, history, and settings paths outside "
            "the managed root.",
            file=stderr,
        )
        _reason("configuration")
        return EXIT_USAGE
    session = None
    selected = _selected_databases(namespace, ledger, history)
    try:
        refusal = _database_refusal(
            service, stdout, stderr,
            roots=() if root_path is None else (root_path,),
            selected_mount=namespace.selected_mount,
            selected_paths=selected_paths,
            selected=selected,
            rootless_option="--location-id" if run_token is None else "--run",
        )
        if refusal is not None:
            return refusal
        if location_id is not None:
            ended = _without_ledger(
                service, namespace, ledger, history, stderr,
                lambda: _no_ledger(ledger, location_id, stderr),
            )
            if ended is not None:
                return ended
        try:
            common = {
                "root_path": root_path,
                "location_id": location_id,
                "selected_paths": selected_paths,
                "selected_mount": namespace.selected_mount,
            }
            if run_token is not None:
                # The service decides scope and location; this only renders.
                started = service.start_run_verify(
                    run_token, selected_mount=namespace.selected_mount
                )
                scope, session = started.scope, started.session
                _record("run_scope", scope)
                if scope.refusal is not None:
                    _render_run_scope_refusal(scope, stderr)
                    if selected is not None:
                        print(selected(stderr), file=stderr)
                    _reason("run-scope-refused", scope.refusal.value)
                    return EXIT_REFUSED
                if session is None:
                    print(
                        f"Nothing to verify: run {_safe(run_token)} copied no files.",
                        file=stdout,
                    )
                    _reason("nothing-to-verify")
                    return EXIT_SUCCESS
                print(
                    f"Verifying the {len(scope.copied_paths):,} file(s) run "
                    f"{_safe(run_token)} copied into location {scope.location_id} "
                    f"(its target was {_safe(scope.target_root)} when it ran).",
                    file=stdout,
                )
            elif namespace.command == "inventory":
                session = service.start_inventory(**common)
            elif namespace.command == "baseline":
                session = service.start_baseline(**common)
            elif namespace.command == "verify":
                session = service.start_verify(**common)
            else:
                session = service.start_rebaseline(
                    **common, accept_current_evidence=namespace.accept_current_evidence
                )
        except LocationResolutionError as error:
            _render_resolution_error(error, stderr)
            _record("location", error.resolution)
            _reason("location-unresolved", error.resolution.state)
            return EXIT_USAGE
        except KeyError as error:
            if (code := _typed_end(error, stderr, nothing="Nothing was started.")) is not None:
                return code
            if run_token is not None:
                # The run, not the user, named the location and paths.
                return _run_verify_could_not_start(error, stderr)
            if location_id is not None:
                return _unknown_location(location_id, stderr)
            print(f"Unknown location: {_safe(error)}", file=stderr)
            print(
                "Check --location-id and --database, or run inventory ROOT "
                "to register the location.",
                file=stderr,
            )
            _reason("unknown-location")
            return EXIT_USAGE
        except RememberedLocationGone as error:
            if run_token is not None:
                return _run_verify_could_not_start(error, stderr)
            return _unknown_location(location_id, stderr)
        except RememberedLocationReplaced:
            # Only --run names a ledger; a typed --location-id is the user's.
            print(
                "Verify refused: The ledger was replaced (restored or reset) while run "
                f"{_safe(run_token)} was looked up, so the location it wrote may be "
                "another folder there.",
                file=stderr,
            )
            print(f"Nothing was verified. {_RUN_AGAIN}", file=stderr)
            _reason("admission-refused", "ledger-replaced")
            return EXIT_REFUSED
        except (OSError, ValueError) as error:
            if (code := _typed_end(error, stderr, nothing="Nothing was started.")) is not None:
                return code
            if run_token is not None:
                return _run_verify_could_not_start(error, stderr)
            print(f"Location input error: {_safe(error)}", file=stderr)
            print(
                "Use an accessible root, canonical root-relative --path "
                "values, and a listed --mount candidate.",
                file=stderr,
            )
            _reason("input", "location")
            return EXIT_USAGE
        except SessionAdmissionRefused as error:
            print(
                f"{namespace.command.capitalize()} refused: {_safe(error)}",
                file=stderr,
            )
            _reason("admission-refused")
            return EXIT_REFUSED
        except Exception as error:
            if (code := _typed_end(error, stderr, nothing="Nothing was started.")) is not None:
                return code
            print(
                f"{namespace.command.capitalize()} could not start: "
                f"{_safe(error)}",
                file=stderr,
            )
            _reason("could-not-start")
            return EXIT_FAILED

        record = None
        try:
            try:
                observed_items: list[object] = []
                record = _run_again_wording(_wait_for_result(
                    service,
                    session.session_id,
                    stdout,
                    stderr,
                    observed_items=observed_items,
                ))
                details = None
                try:
                    details = service.get_inventory_details(session.request_id)
                except KeyError:
                    pass
            except Exception as error:
                if (code := _typed_end(error, stderr, nothing=None, settled=record)) is not None:
                    return code
                print(
                    f"{namespace.command.capitalize()} did not settle: "
                    f"{_safe(error)}",
                    file=stderr,
                )
                _reason("did-not-settle")
                return EXIT_FAILED
        finally:
            _close_terminal(service, session.session_id, stderr)

        try:
            if namespace.command == "inventory":
                _render_inventory(
                    service,
                    record,
                    details,
                    selected_paths,
                    stdout,
                    stderr,
                )
            else:
                _render_integrity(
                    namespace.command,
                    record,
                    details,
                    _terminal_items(
                        service,
                        session.request_id,
                        record,
                        observed_items,
                        stderr,
                    ),
                    stdout,
                    stderr,
                )
        except Exception as error:
            # The session settled; a typed error reading what it recorded ends
            # with its result, never as a refusal.
            if (code := _typed_end(error, stderr, nothing=None, settled=record)) is not None:
                return code
            raise
        return _exit_for_record(record)
    finally:
        _close_service(service, stderr)


def _run_history(
    namespace: argparse.Namespace, stdout: TextIO, stderr: TextIO
) -> int:
    filtered = namespace.kind is not None or namespace.since is not None
    if namespace.run and (filtered or namespace.after is not None):
        print(
            "Input error: --kind, --since and --after filter the list of runs, "
            "not one run.",
            file=stderr,
        )
        print(
            "Give RUN alone to show that run, or leave it out to list runs.",
            file=stderr,
        )
        _reason("usage", "run-with-filters")
        return EXIT_USAGE
    default_ledger, default_history = default_database_paths()
    history = (
        Path(namespace.history_database).resolve()
        if namespace.history_database
        else default_history
    )
    ledger = Path(namespace.database).resolve() if namespace.database else default_ledger
    # A history named alone is read without the default ledger, which is
    # then never opened or probed.
    read_ledger = bool(namespace.database) or not namespace.history_database
    try:
        service = NamiSyncService(ledger, history)
    except (OSError, ValueError) as error:
        if (code := _typed_end(error, stderr, nothing="Nothing was opened.")) is not None:
            return code
        print(f"Configuration error: {_safe(error)}", file=stderr)
        print(
            "Use a history database path distinct from the ledger and "
            "its sibling settings.json.",
            file=stderr,
        )
        _reason("configuration")
        return EXIT_USAGE
    report = _JSON.get()
    try:
        if namespace.run:
            try:
                run = service.get_history_summary(namespace.run, read_ledger=read_ledger)
            except KeyError as error:
                if (code := _typed_end(error, stderr, nothing="Nothing was changed.")) is not None:
                    return code
                print(
                    f"No retained history run named {_safe(namespace.run)}.",
                    file=stderr,
                )
                _reason("unknown-run")
                return EXIT_USAGE
            _render_history_run(run, stdout)
            _record("run", run)
            items: list[object] = []
            after_order = 0
            through_order = run.held_item_count
            while True:
                try:
                    page = service.get_history_items(
                        namespace.run,
                        after_order=after_order,
                        through_order=through_order,
                        removed_item_count=run.removed_item_count,
                        limit=256,
                    )
                except (KeyError, ValueError) as error:
                    if (code := _typed_end(error, stderr, nothing="Nothing was changed.")) is not None:
                        return code
                    print("History changed while reading this run. Open it again.", file=stderr)
                    _reason("history-unreadable", "run-changed")
                    return EXIT_FAILED
                for retained in page.items:
                    if report is None:
                        _render_history_item(retained.item, stdout)
                    else:
                        items.append(retained)
                if not page.has_more:
                    break
                after_order = page.next_after_order
            _record("items", items)
            return EXIT_SUCCESS

        # A cursor no page printed ends through the table (input, history-cursor).
        page = service.list_history_page(
            namespace.limit,
            activity_kind=namespace.kind,
            since=namespace.since,
            after=namespace.after,
            read_ledger=read_ledger,
        )
        runs = page.runs
        _record("runs", runs)
        _record("next_cursor", page.next_cursor)
        _record("filters", {
            "kind": namespace.kind,
            "since": None if namespace.since is None else namespace.since.isoformat(),
        })
        if not runs:
            print(
                "No retained history runs match these filters."
                if filtered or namespace.after is not None
                else "No retained history runs.",
                file=stdout,
            )
            return EXIT_SUCCESS
        if not read_ledger:
            print(
                "Ledger membership is unknown: no ledger was given, only "
                "--history-database.",
                file=stderr,
            )
        elif any(run.ledger_membership == "unknown" for run in runs):
            print(
                f"Ledger membership is unknown: no usable ledger at {_safe(ledger)}.",
                file=stderr,
            )
        for run in runs if report is None else ():
            exceptions = (
                ""
                if not run.blocked_count and not run.deferred_count
                else "  exceptions="
                f"blocked:{run.blocked_count},"
                f"deferred:{run.deferred_count}"
            )
            context = (
                f"{_safe(_restored_database(run)[0])} restored from {_safe(run.source_context)}"
                if run.activity_kind == "restore"
                else _safe(run.source_context) if run.activity_kind == "prune"
                else f"{_safe(run.subject_id)} reset, kept at {_safe(run.source_context)}"
                if run.activity_kind == "reset"
                else f"{_safe(run.subject_kind)}={_safe(run.subject_id)}"
                if run.subject_id is not None
                else f"{_safe(run.source_context)} -> {_safe(run.target_context)}"
            )
            occurred_at = run.started_at or run.created_at
            if run.activity_kind == "comparison":
                context = f"A={_safe(run.source_context)} B={_safe(run.target_context)}  {_comparison_recording(run)}"
            elif run.activity_kind == "adoption":
                context = _adoption_recording(run)
            ledger_axis = "" if run.activity_kind == "prune" else f"ledger={run.recording_status} "
            axes = (
                f"state={run.current_state} completion=incomplete"
                if run.completion_status == "incomplete"
                else f"filesystem={run.filesystem_status} "
                f"integrity={run.integrity_status} "
                f"{ledger_axis}audit={run.audit_status}"
            )
            membership = "" if run.activity_kind == "prune" else _LISTED_MEMBERSHIP.get(run.ledger_membership, "")
            print(
                f"{run.run_token}  {occurred_at.isoformat()}  "
                f"{run.activity_kind}  {_history_headline(run)}  "
                f"{axes}  {context}{_place_note(run)}{exceptions}{membership}{_prune_note(run)}",
                file=stdout,
            )
        if page.next_cursor is not None:
            print(
                "More runs follow: run the same command with --after "
                f"{page.next_cursor} to list them.",
                file=stdout,
            )
        return EXIT_SUCCESS
    except DatabaseAdmissionError as error:
        print(f"History admission refused: {_safe(cli_error(error))}", file=stderr)
        # Its direction (retry, start NamiSync, check, restore, archive) is
        # followed with the options given here, and only those.
        given = _given_databases(namespace, ledger, history, stderr)
        if given is not None:
            print(given, file=stderr)
        # The refusal's type name is a diagnostic detail, not a stable code
        # (COMMANDLINE "Machine Output"); its message is the direction above.
        _reason("history-admission-refused", type(error).__name__)
        return EXIT_REFUSED
    except Exception as error:
        if (code := _typed_end(error, stderr, nothing="Nothing was changed.")) is not None:
            return code
        print(f"History could not be read: {_safe(error)}", file=stderr)
        _reason("history-unreadable")
        return EXIT_FAILED
    finally:
        _close_service(service, stderr)


def _open_service(
    namespace: argparse.Namespace, stderr: TextIO,
) -> tuple[NamiSyncService, Path, Path] | int:
    """The service for the selected pair, or a configuration exit; opens no database."""

    default_ledger, default_history = default_database_paths()
    ledger = Path(namespace.database).resolve() if namespace.database else default_ledger
    history = (
        Path(namespace.history_database).resolve()
        if namespace.history_database
        else default_history
    )
    try:
        return NamiSyncService(ledger, history), ledger, history
    except (OSError, ValueError) as error:
        if (code := _typed_end(error, stderr, nothing="Nothing was opened.")) is not None:
            return code
        print(f"Configuration error: {_safe(error)}", file=stderr)
        print(
            "Use distinct local ledger and history paths; settings.json is the "
            "file beside the ledger.",
            file=stderr,
        )
        _reason("configuration")
        return EXIT_USAGE


def _settings_values(settings) -> dict[str, object]:
    options = settings.setup

    return {
        "filters": list(options.filters),
        "deletion_policy": options.deletion_policy,
        "trash_on_update": options.trash_on_update,
        "preserve_created": options.preservation.preserve_created,
        "preserve_acl": options.preservation.preserve_acl,
        "propagate_source_casing": options.propagate_source_casing,
        "verify_after_execute": options.verify_after_execute,
        "all_details_days": settings.all_details_days,
        "changes_days": settings.changes_days,
        "auto_prune": settings.auto_prune,
    }


def _setting_text(value: object) -> str:
    if type(value) is bool:
        return "true" if value else "false"
    if type(value) is list:
        return "none" if not value else f"{len(value)} pattern(s)"
    return _safe(value)


def _names_settings_option(value: str) -> bool:
    """Whether a value spells one of ``settings set``'s options as the parser reads one.

    The parser also takes an unambiguous prefix of a long option (``--data``
    for ``--database``), so any prefix from three characters counts, with or
    without ``=VALUE``.
    """

    name = value.split("=", 1)[0]
    return name in _SETTINGS_SET_OPTIONS or (
        len(name) >= 3 and name.startswith("--")
        and any(option.startswith(name) for option in _SETTINGS_SET_OPTIONS)
    )


def _settings_patch(
    key: str, values: list[str], stderr: TextIO,
) -> tuple[str, SemanticSettingsPatchView | int] | int:
    """A single retention period or Setup patch, or an input exit."""

    name = key.replace("-", "_")
    if name not in _SETTING_KEYS:
        print(f"Input error: {_safe(key)} is not a setting NamiSync saves.", file=stderr)
        print(
            "The settings are " + ", ".join(_SETTING_KEYS) + ". Nothing was saved.",
            file=stderr,
        )
        _reason("input", "settings-key")
        return EXIT_USAGE
    options = sorted({value for value in values if _names_settings_option(value)})
    if options:
        # After --, an option is read as a value, so a pair named there is
        # not the one saved to: refuse rather than save to another file.
        print(
            f"Input error: {', '.join(_safe(option) for option in options)} came "
            f"after --, where it is read as a {name} value, not an option.",
            file=stderr,
        )
        print(
            "Put options before KEY, for example: namisync settings set "
            "--database LEDGER filters -- -pattern. Nothing was saved.",
            file=stderr,
        )
        _reason("input", "settings-option-as-value")
        return EXIT_USAGE
    if name == "filters":
        value: object = tuple(values)
    elif name in _DAY_KEYS:
        if len(values) != 1 or not re.fullmatch(r"[0-9]{1,10}", values[0]):
            print(f"Give {name} one whole number of days. Nothing was saved.", file=stderr)
            _reason("input", "settings-value")
            return EXIT_USAGE
        return name, int(values[0])
    elif len(values) != 1:
        print(
            f"Input error: {name} takes one value, and {len(values)} were given.",
            file=stderr,
        )
        print(
            ("Give trash or additive." if name == "deletion_policy" else "Give true or false.")
            + " Nothing was saved.",
            file=stderr,
        )
        _reason("input", "settings-value")
        return EXIT_USAGE
    elif name == "deletion_policy":
        value = values[0]
        if value not in ("trash", "additive"):
            print(
                f"Input error: deletion_policy is trash or additive, not {_safe(value)}.",
                file=stderr,
            )
            print(
                "trash moves target-only files to NamiSync trash; additive keeps "
                "them. Nothing was saved.",
                file=stderr,
            )
            _reason("input", "settings-value")
            return EXIT_USAGE
    else:
        if values[0] not in ("true", "false"):
            print(
                f"Input error: {name} is true or false, not {_safe(values[0])}.",
                file=stderr,
            )
            print("Nothing was saved.", file=stderr)
            _reason("input", "settings-value")
            return EXIT_USAGE
        value = values[0] == "true"
    return name, SemanticSettingsPatchView(**{name: value})


def _run_settings(
    namespace: argparse.Namespace, stdout: TextIO, stderr: TextIO,
) -> int:
    """Show or save settings through the owner desktop Setup uses."""

    patch = None
    if namespace.action == "set":
        patch = _settings_patch(namespace.key, namespace.values, stderr)
        if type(patch) is int:
            return patch
    opened = _open_service(namespace, stderr)
    if type(opened) is int:
        return opened
    service, _ledger, _history = opened
    try:
        if patch is None:
            return _show_settings(service, stdout, stderr)
        return _save_setting(service, patch, stdout, stderr)
    finally:
        _close_service(service, stderr)


def _show_settings(service: NamiSyncService, stdout: TextIO, stderr: TextIO) -> int:
    path = service.settings_path
    try:
        values = _settings_values(service.read_settings())
    except Exception as error:
        # A read only: whatever ended it, settings.json is as it was.
        if (code := _typed_end(error, stderr, nothing="Nothing was changed.")) is not None:
            return code
        print(
            f"Settings could not be read: {type(error).__name__}: {_safe(error)}",
            file=stderr,
        )
        print(
            f"Check that {_safe(path)} can be read, then try again. Nothing was changed.",
            file=stderr,
        )
        _reason("could-not-finish", "settings-read")
        return EXIT_FAILED
    _record("settings", values)
    _record("settings_file", {"path": path, "exists": path.is_file()})
    print(f"Settings file: {_safe(path)}", file=stdout)
    if not path.is_file():
        print("  No settings are saved yet; these are the defaults.", file=stdout)
    for key, value in values.items():
        print(f"{key}: {_setting_text(value)}", file=stdout)
        if key == "filters":
            for pattern in value:
                print(f"  {_safe(pattern)}", file=stdout)
    return EXIT_SUCCESS


_SETTINGS_MAY_HAVE_CHANGED = (
    "settings.json is replaced whole or not at all, so it holds the old or the "
    "new value; namisync settings show prints which."
)


def _save_setting(
    service: NamiSyncService,
    patch: tuple[str, SemanticSettingsPatchView | int],
    stdout: TextIO,
    stderr: TextIO,
) -> int:
    name, value = patch
    path = service.settings_path
    try:
        # Writes settings.json only when the value differs from the one read.
        if type(value) is int:
            save = service.save_changed_settings(SemanticSettingsPatchView(), **{name: value})
        else:
            save = service.save_changed_settings(value)
    except TimeoutError as error:
        if (code := _typed_end(
            error, stderr, nothing=None, unknown=_SETTINGS_MAY_HAVE_CHANGED,
        )) is not None:
            return code
        # The owner's lock was not taken, so it read and wrote nothing.
        print(
            "Settings refused: another NamiSync process is saving the settings.",
            file=stderr,
        )
        print("Nothing was saved. Try again in a moment.", file=stderr)
        _reason("admission-refused", "settings-busy")
        return EXIT_REFUSED
    except OSError as error:
        if (code := _typed_end(
            error, stderr, nothing=None, unknown=_SETTINGS_MAY_HAVE_CHANGED,
        )) is not None:
            return code
        print(f"Settings could not be saved: {_safe(error)}", file=stderr)
        print(
            f"Check that {_safe(path.parent)} can be read and written, then try "
            f"again. {_SETTINGS_MAY_HAVE_CHANGED}",
            file=stderr,
        )
        _reason("could-not-finish", "settings-save")
        return EXIT_FAILED
    except ValueError as error:
        if (code := _typed_end(
            error, stderr, nothing=None, unknown=_SETTINGS_MAY_HAVE_CHANGED,
        )) is not None:
            return code
        # Retention is checked against the other saved value under the mutex.
        print(f"Input error: {name} is refused: {_safe(error)}.", file=stderr)
        print(
            (
                "Give at most 64 distinct nonempty patterns, each up to 1,024 "
                "bytes and 16,384 in all. "
                if name == "filters" else ""
            )
            + "Nothing was saved.",
            file=stderr,
        )
        _reason("input", "settings-value")
        return EXIT_USAGE
    before = _settings_values(save.before)
    after = _settings_values(save.after)
    _record("settings", after)
    _record("settings_file", {"path": path, "exists": path.is_file()})
    _record("setting", {
        "key": name, "value": after[name], "previous": before[name], "saved": save.saved,
    })
    if not save.saved:
        print(
            f"{name} is already {_setting_text(after[name])}, so {_safe(path)} was "
            "left as it is.",
            file=stdout,
        )
    else:
        print(
            f"Saved {name}: {_setting_text(after[name])} (was "
            f"{_setting_text(before[name])}) in {_safe(path)}.",
            file=stdout,
        )
        if before["auto_prune"] and not after["auto_prune"]:
            print("Automatic pruning is now off.", file=stdout)
    if name == "filters":
        for pattern in after[name]:
            print(f"  {_safe(pattern)}", file=stdout)
    return EXIT_SUCCESS


def _ledger_refused(
    error: DatabaseAdmissionError,
    namespace: argparse.Namespace,
    ledger: Path,
    history: Path,
    stderr: TextIO,
) -> int:
    """A ledger a read-only command could not admit; nothing was read or changed."""

    print(f"Ledger admission refused: {_safe(cli_error(error))}", file=stderr)
    selected = _selected_databases(namespace, ledger, history)
    if selected is not None:
        print(selected(stderr), file=stderr)
    # A diagnostic type name, as for history-admission-refused.
    _reason("ledger-admission-refused", type(error).__name__)
    return EXIT_REFUSED


def _ledger_read_failed(
    error: Exception,
    label: str,
    location_id: int | None,
    stderr: TextIO,
    *,
    nothing: str = "Nothing was changed.",
) -> int:
    """End a ledger read on an error the table does not map; the read changed nothing."""

    if isinstance(error, KeyError) and location_id is not None:
        return _unknown_location(location_id, stderr)
    print(
        f"{label} could not read the ledger: {type(error).__name__}: {_safe(error)}",
        file=stderr,
    )
    print(
        f"{nothing} Run namisync check to see whether the ledger needs attention.",
        file=stderr,
    )
    _reason("ledger-unreadable", type(error).__name__)
    return EXIT_FAILED


def _without_ledger(
    service: NamiSyncService, namespace: argparse.Namespace, ledger: Path, history: Path,
    stderr: TextIO, empty: Callable[[], int],
) -> int | None:
    """End a command that has no ledger to read, or None to go on.

    ``empty`` ends it in a truly empty place. A missing ledger beside files that
    may hold its records is refused: it is not an empty one.
    """

    try:
        return None if service.ledger_exists() else empty()
    except DatabaseAdmissionError as error:
        return _ledger_refused(error, namespace, ledger, history, stderr)


def _no_ledger(ledger: Path, location_id: int, stderr: TextIO) -> int:
    print(
        f"Unknown location: {location_id}; no ledger exists at {_safe(ledger)}.",
        file=stderr,
    )
    print(
        "Check --database: location ids belong to the ledger that gave them. "
        "Nothing was created.",
        file=stderr,
    )
    _reason("unknown-location")
    return EXIT_USAGE


def _unknown_location(location_id: int, stderr: TextIO) -> int:
    print(
        f"Unknown location: {location_id}. The ledger holds no location with this id.",
        file=stderr,
    )
    print(
        "Check --location-id and --database: namisync locations lists every location "
        "the ledger holds, with its id.",
        file=stderr,
    )
    _reason("unknown-location")
    return EXIT_USAGE


def _location_display(location) -> str:
    """Where a recorded location was last mounted, for display only."""

    if location.mount_hint is None:
        return location.volume_relative_path or "Volume root"
    if location.volume_relative_path:
        return location.mount_hint.rstrip("\\/") + "\\" + location.volume_relative_path
    return location.mount_hint


def _run_recent(namespace: argparse.Namespace, stdout: TextIO, stderr: TextIO) -> int:
    """The locations recent syncs used, as desktop Setup offers them; reads only the ledger."""

    opened = _open_service(namespace, stderr)
    if type(opened) is int:
        return opened
    service, ledger, history = opened
    try:
        def empty() -> int:
            _record("recent", {"sources": [], "targets": [], "pairs": []})
            print(
                f"No recent locations: no ledger exists at {_safe(ledger)} yet. A sync or "
                "inventory command creates it.",
                file=stdout,
            )
            return EXIT_SUCCESS

        ended = _without_ledger(service, namespace, ledger, history, stderr, empty)
        if ended is not None:
            return ended
        try:
            recent = service.remembered_locations()
        except DatabaseAdmissionError as error:
            return _ledger_refused(error, namespace, ledger, history, stderr)
        except Exception as error:
            if (code := _typed_end(error, stderr, nothing="Nothing was changed.")) is not None:
                return code
            return _ledger_read_failed(error, "Recent", None, stderr)
        _record("recent", recent)
        if not (recent.sources or recent.targets or recent.pairs):
            print(
                "No recent locations: the ledger lists no sync between two locations "
                "it still holds. Syncs of a location forgotten since are not listed; "
                "namisync locations lists every location the ledger holds.",
                file=stdout,
            )
            return EXIT_SUCCESS
        if recent.pairs:
            print("Recent pairs:", file=stdout)
        for pair in recent.pairs:
            print(
                f"  {_safe(_location_display(pair.source))} (location "
                f"{pair.source.location_id}) -> {_safe(_location_display(pair.target))} "
                f"(location {pair.target.location_id})  last used "
                f"{pair.last_used_at.isoformat()}",
                file=stdout,
            )
        for title, locations in (
            ("Recent sources:", recent.sources), ("Recent targets:", recent.targets),
        ):
            if locations:
                print(title, file=stdout)
            for location in locations:
                print(
                    f"  location {location.location_id}: "
                    f"{_safe(_location_display(location))}  last used "
                    f"{location.last_used_at.isoformat()}",
                    file=stdout,
                )
        print(
            "Paths show where each volume was mounted when last used; a location "
            "id finds its volume wherever it is mounted now.",
            file=stdout,
        )
        return EXIT_SUCCESS
    finally:
        _close_service(service, stderr)


def _run_locations(namespace: argparse.Namespace, stdout: TextIO, stderr: TextIO) -> int:
    """Every location the ledger holds, with its counts; reads only the ledger."""

    opened = _open_service(namespace, stderr)
    if type(opened) is int:
        return opened
    service, ledger, history = opened
    try:
        def empty() -> int:
            _record("locations", [])
            print(
                f"No locations: no ledger exists at {_safe(ledger)} yet. A sync or "
                "inventory command creates it.",
                file=stdout,
            )
            return EXIT_SUCCESS

        ended = _without_ledger(service, namespace, ledger, history, stderr, empty)
        if ended is not None:
            return ended
        listed = []
        try:
            after = None
            while True:
                page = service.list_locations(after=after)
                for location in page.locations:
                    counts = service.read_location_counts(location.location_id)
                    listed.append({"location": location, "counts": counts})
                if page.next_after is None:
                    break
                after = page.next_after
        except DatabaseAdmissionError as error:
            return _ledger_refused(error, namespace, ledger, history, stderr)
        except Exception as error:
            if (code := _typed_end(error, stderr, nothing="Nothing was changed.")) is not None:
                return code
            return _ledger_read_failed(error, "Locations", None, stderr)
        # A location forgotten between its page and its counts has none.
        held = [entry for entry in listed if entry["counts"] is not None]
        _record("locations", held)
        if not held:
            print("No locations: the ledger holds none.", file=stdout)
            return EXIT_SUCCESS
        print("Locations the ledger holds, by id:", file=stdout)
        for entry in listed if _JSON.get() is None else ():
            location, counts = entry["location"], entry["counts"]
            if counts is None:
                print(
                    f"  location {location.location_id}: no longer in the ledger",
                    file=stdout,
                )
                continue
            label = "" if location.volume_label is None else f' "{_safe(location.volume_label)}"'
            print(
                f"  location {location.location_id}: {_safe(_location_display(location))}  "
                f"[volume {_safe(location.volume_id.serial)}{label} "
                f"{_safe(location.volume_id.fs_type)}; last recorded "
                f"{location.last_seen_at.isoformat()}]",
                file=stdout,
            )
            print(
                f"    {counts.total:,} row(s): {counts.verified:,} verified, "
                f"{counts.unverified:,} unverified, {counts.modified:,} modified, "
                f"{counts.mismatched:,} mismatched; {counts.missing:,} missing, "
                f"{counts.acknowledged:,} acknowledged missing; "
                f"{counts.mappings:,} sync pairing(s)"
                + (
                    f", {counts.removed_mappings:,} removed"
                    if counts.removed_mappings else ""
                ),
                file=stdout,
            )
        print(f"Locations: {len(held):,}.", file=stdout)
        print(
            "Paths show where each volume was mounted when last recorded; a location "
            "id finds its volume wherever it is mounted now. namisync inventory "
            "--location-id ID --no-refresh lists a location's rows.",
            file=stdout,
        )
        return EXIT_SUCCESS
    finally:
        _close_service(service, stderr)


def _maintenance_history(record) -> dict | None:
    if record is None:
        return None
    return {
        "state": record.state, "run": record.run, "problem": record.problem,
        "direction": cli_history(record.remedy),
    }


def _recording_message(kind: str, record, direction: str | None) -> str:
    if record.state == "recorded":
        return f"History run: {record.run}"
    problem = (
        f"History run {record.run} has no recorded end"
        if record.state == "partial" else f"History could not record this {kind}"
    )
    separator = " " if kind in ("restore", "reset") else "\n"
    return f"{problem} ({_safe(record.problem)}).{separator}The {kind} stands. {_safe(direction)}"


def _location_done(kind, result, done, selected, stdout, stderr) -> int:
    record = result.history
    direction = cli_history(record.remedy)
    _record(kind, {
        **{f.name: getattr(result, f.name) for f in fields(result) if f.name != "history"},
        "history": record.state, "history_run": record.run,
        "history_problem": record.problem, "history_direction": direction,
    })
    message = _recording_message(kind, record, direction)
    if record.state == "recorded":
        print(f"{done}: {_safe(result.location_text)}.", file=stdout)
        print(message, file=stdout)
        return EXIT_SUCCESS
    warning = "the History record is partial" if record.state == "partial" else "History did not record it"
    print(f"{done}; {warning}.", file=stdout)
    print(message, file=stderr)
    if selected is not None:
        print(selected(stderr), file=stderr)
    _reason("history-degraded", record.state)
    return EXIT_DEGRADED


def _review_input_error(namespace: argparse.Namespace, command: str, stderr: TextIO) -> int | None:
    kind = namespace.command
    machine = _JSON.get() is not None
    if machine and not namespace.review_only and namespace.commit is None:
        print(
            f"Input error: {kind} --json needs --review-only or --commit TOKEN, "
            "because it never reads standard input.",
            file=stderr,
        )
        print(
            f"Review with {command} --review-only, "
            "then run it with --commit and the token it printed.",
            file=stderr,
        )
        _reason("usage", "json-needs-review-only-or-commit")
        return EXIT_USAGE
    expected = namespace.commit
    if expected is not None and not _is_review_token(expected):
        # The value is never echoed.
        print(f"Input error: the --commit value is not a {kind} token NamiSync printed.", file=stderr)
        print(
            f"Copy the token that {command} --review-only printed, or run that command "
            f"again. Nothing was {'reset' if kind == 'reset' else 'deleted'}.",
            file=stderr,
        )
        _reason("input", f"{kind}-token-unreadable")
        return EXIT_USAGE
    return None


def _confirmed(kind: str, prompt: str, stdin: TextIO, stdout: TextIO) -> bool:
    print(f"Type '{kind}' {prompt}: ", end="", file=stdout)
    stdout.flush()
    return stdin.readline().strip() == kind


def _prune_preparation_failed(error: BaseException, stderr: TextIO) -> int:
    if (code := _typed_end(error, stderr, nothing="Nothing was changed.")) is not None:
        return code
    if isinstance(error, KeyboardInterrupt):
        print("Prune interrupted. Nothing was changed.", file=stderr)
        _reason("interrupted")
        return EXIT_FAILED
    if not isinstance(error, ValueError):
        problem = cli_error(error) or type(error).__name__
        print(f"Prune could not start: {_safe(problem)}. Nothing was changed.", file=stderr)
        _reason("could-not-finish")
        return EXIT_FAILED
    return _prune_input_error(error, stderr)


def _prune_input_error(error: ValueError, stderr: TextIO) -> int:
    message = str(error)
    for key in _DAY_KEYS:
        message = message.replace(key, "--" + key.replace("_", "-"))
    print(f"Prune refused: {_safe(message).rstrip('.')}. Nothing was changed.", file=stderr)
    _reason("input", "prune-days")
    return EXIT_USAGE


def _review_prune(namespace, service, days, command, stdin, stdout, stderr) -> str | int:
    try:
        if (code := _review_input_error(namespace, command(stderr), stderr)) is not None:
            return code
        try:
            review = service.review_prune(**days)
        except ValueError as error:
            if (code := _typed_end(error, stderr, nothing="Nothing was changed.")) is not None:
                return code
            return _prune_input_error(error, stderr)
        _record("review", review)
        for what, stage, cutoff in (
            ("Keep changes only", review.stage_one, review.all_details_before),
            ("Remove all remaining details", review.stage_two, review.changes_before),
        ):
            print(
                f"{what}: remove {stage.items:,} file detail(s) from {stage.runs:,} run(s) "
                f"ended before {cutoff.astimezone().date()}.", file=stdout,
            )
        empty = not (review.stage_one.runs or review.stage_two.runs)
        if empty:
            print("Nothing to prune.", file=stdout)
            if review.reclaimable_bytes:
                print(f"Compaction can reclaim {review.reclaimable_bytes:,} bytes.", file=stdout)
        else:
            print("Each run keeps its headline and counts. Removed details cannot be brought "
                  "back except from a backup. No backup is made.", file=stdout)
        if empty and not review.reclaimable_bytes and namespace.commit in (None, review.token):
            _reason("nothing-to-do")
            return EXIT_SUCCESS
        if namespace.review_only:
            print(f"Prune token: {review.token}", file=stdout)
            print(f"To commit this review, run {command(stdout)} --commit {review.token}", file=stdout)
            return EXIT_SUCCESS
        token = namespace.commit
        if token is None:
            action = "compact History" if empty else "remove these details"
            if not _confirmed("prune", f"to {action}, or press Enter to cancel", stdin, stdout):
                print("Nothing was changed.", file=stdout)
                return EXIT_SUCCESS
            token = review.token
        return token
    except PruneRefused:
        raise
    except (Exception, KeyboardInterrupt) as error:
        if (code := _typed_end(error, stderr, nothing="Nothing was changed.")) is not None:
            return code
        if isinstance(error, KeyboardInterrupt):
            print("Prune interrupted. Nothing was changed.", file=stderr)
            _reason("interrupted")
        else:
            print(f"Prune review failed: {_safe(cli_error(error))}. Nothing was changed.", file=stderr)
            _reason("could-not-finish")
        return EXIT_FAILED


def _run_prune(namespace, stdin: TextIO, stdout: TextIO, stderr: TextIO) -> int:
    opened = _open_service(namespace, stderr)
    if type(opened) is int:
        return opened
    service, ledger, history = opened
    days = {key: getattr(namespace, key) for key in _DAY_KEYS if getattr(namespace, key) is not None}
    given = _given_options(namespace, ledger, history)

    def command(stream):
        options, retype = _database_options(given, stream)
        flags = "".join(f" --{key.replace('_', '-')} {value}" for key, value in days.items())
        pair = "with the same database options" if retype else options
        return f"namisync prune-history{flags} {pair}".rstrip()

    try:
        token = _review_prune(namespace, service, days, command, stdin, stdout, stderr)
        if type(token) is int:
            return token
        unknown = f"Some details may have been removed. Review again with {command(stderr)} --review-only"
        try:
            result = service.commit_prune(token, **days)
        except PruneRefused:
            raise
        except (Exception, KeyboardInterrupt) as error:
            if (code := _typed_end(error, stderr, nothing=None, unknown=unknown)) is not None:
                return code
            interrupted = isinstance(error, KeyboardInterrupt)
            print("Prune interrupted." if interrupted else f"Prune could not finish: {_safe(cli_error(error))}", file=stderr)
            print(unknown, file=stderr)
            _reason("interrupted" if interrupted else "could-not-finish")
            return EXIT_FAILED
        recording = _maintenance_history(result.history)
        _record("prune", {
            **{f.name: getattr(result, f.name) for f in fields(result) if f.name != "history"},
            "history": recording,
        })
        if result.stage_one.runs or result.stage_two.runs:
            print(prune_removals(result), file=stdout)
        record = result.history
        if record is not None:
            message = _recording_message("prune", record, recording["direction"])
            print(message, file=stdout if record.state == "recorded" else stderr)
            if record.state != "recorded" and (given_text := _given_databases(namespace, ledger, history, stderr)):
                print(given_text, file=stderr)
        if result.error is not None:
            if result.check == "interrupted":
                print(_safe(result.error), file=stderr)
                _reason("interrupted")
            elif result.check == "failed":
                print(f"Pruning stopped before it finished: {_safe(result.error)}.", file=stderr)
                _reason("could-not-finish", "prune")
            else:
                print(f"History compaction failed: {_safe(result.error)}.", file=stderr)
                _reason("could-not-finish", "compaction")
            if not (result.stage_one.runs or result.stage_two.runs):
                print("Nothing was changed.", file=stderr)
            elif result.compacted:
                print("Those removals stand. History was compacted.", file=stderr)
            else:
                print(f"Those removals stand. Review again with {command(stderr)} --review-only", file=stderr)
            return EXIT_FAILED
        if result.compacted:
            print("History was compacted.", file=stdout)
        if record is not None and record.state != "recorded":
            _reason("history-degraded", record.state)
            return EXIT_DEGRADED
        return EXIT_SUCCESS
    except PruneRefused as error:
        if error.reason == "preparation":
            return _prune_preparation_failed(error.__cause__, stderr)
        print(f"Prune refused: {_safe(error).rstrip('.')}. Nothing was changed.", file=stderr)
        if error.reason == "changed":
            print(f"Review again with {command(stderr)} --review-only", file=stderr)
        elif error.remedy is not None:
            print(_safe(cli_history(error.remedy)), file=stderr)
            if given_text := _given_databases(namespace, ledger, history, stderr):
                print(given_text, file=stderr)
        _reason("prune-refused", error.reason)
        return EXIT_REFUSED
    finally:
        _close_service(service, stderr)


def _run_location_maintenance(
    namespace: argparse.Namespace, stdin: TextIO, stdout: TextIO, stderr: TextIO,
) -> int:
    kind = namespace.command
    purge = kind == "purge"
    title = kind.capitalize()
    location_id = namespace.location_id
    command = f"namisync {kind} --location-id {location_id}"
    if (code := _review_input_error(namespace, command, stderr)) is not None:
        return code
    expected = namespace.commit
    opened = _open_service(namespace, stderr)
    if type(opened) is int:
        return opened
    service, ledger, history = opened
    selected = _selected_databases(namespace, ledger, history)
    try:
        ended = _without_ledger(
            service, namespace, ledger, history, stderr,
            lambda: _no_ledger(ledger, location_id, stderr),
        )
        if ended is not None:
            return ended
        refusal = _database_refusal(
            service, stdout, stderr, roots=(), selected=selected, ledger_only=True,
        )
        if refusal is not None:
            return refusal
        try:
            review = service.review_purge(location_id) if purge else service.review_forget(location_id)
        except DatabaseAdmissionError as error:
            return _ledger_refused(error, namespace, ledger, history, stderr)
        except Exception as error:
            if (code := _typed_end(error, stderr, nothing="Nothing was deleted.")) is not None:
                return code
            return _ledger_read_failed(
                error, title, location_id, stderr, nothing="Nothing was deleted.",
            )
        if review is None:
            return _unknown_location(location_id, stderr)
        _record("review", review)
        if purge:
            _render_purge_review(review, stdout)
        else:
            _render_forget_review(review, stdout)
        if namespace.review_only:
            print(f"{title} token: {review.token}", file=stdout)
            if not purge or review.rows:
                what = "these rows" if purge else "this"
                print(
                    f"To {kind} exactly {what}, run namisync {kind} --location-id "
                    f"{location_id} --commit {review.token} with the same database options.",
                    file=stdout,
                )
            return EXIT_SUCCESS
        if purge and not review.rows and expected in (None, review.token):
            print(f"Nothing to purge in location {location_id}; nothing was deleted.", file=stdout)
            _reason("nothing-to-do")
            return EXIT_SUCCESS
        token = expected
        if token is None:
            what = f"these {review.rows:,} row(s)" if purge else f"location {location_id}"
            prompt = f"to remove {what} from the ledger, or press Enter to keep {'them' if purge else 'it'}"
            if not _confirmed(kind, prompt, stdin, stdout):
                subject = "Rows of location" if purge else "Location"
                print(f"{subject} {location_id} kept; nothing was deleted.", file=stdout)
                return EXIT_SUCCESS
            token = review.token
        unknown = (
            f"The ledger keeps {'every row' if purge else 'the whole location'} unless the delete committed; "
            f"run namisync {kind} --location-id {location_id} --review-only to see whether "
            f"{'they are' if purge else 'it is'} still there."
        )
        if selected is not None:
            unknown = f"{unknown}\n{selected(stderr)}"
        try:
            if purge:
                result = service.commit_purge(location_id, token)
            else:
                result = service.commit_forget(location_id, token)
        except (ForgetRefused, PurgeRefused) as error:
            return _location_refused(kind, error, stderr)
        except KeyboardInterrupt:
            # It can arrive once the delete committed, and only the ledger says whether it did.
            print(f"Interrupted before {kind} finished.", file=stderr)
            print(unknown, file=stderr)
            _reason("interrupted")
            return EXIT_FAILED
        except Exception as error:
            if (code := _typed_end(error, stderr, nothing=None, unknown=unknown)) is not None:
                return code
            print(
                f"{title} could not finish: {type(error).__name__}: {_safe(error)}",
                file=stderr,
            )
            print(unknown, file=stderr)
            _reason("could-not-finish", type(error).__name__)
            return EXIT_FAILED
        done = (
            f"Purged {result.rows:,} row(s) from location {location_id}" if purge
            else f"Forgot location {location_id} ({result.inventory_rows:,} row(s))"
        )
        return _location_done(kind, result, done, selected, stdout, stderr)
    finally:
        _close_service(service, stderr)


def _is_review_token(value: str) -> bool:
    return len(value) == 32 and not value.strip("0123456789abcdef")


def _render_forget_review(review, stdout: TextIO) -> None:
    pairings = f"{review.mappings:,} sync pairing(s)" + (
        f" and {review.removed_mappings:,} removed one(s)" if review.removed_mappings else ""
    )
    print(
        f"Forget location {review.location_id}: {_safe(review.location_text)}  "
        f"[volume {_safe(review.volume_id.serial)} {_safe(review.volume_id.fs_type)}]",
        file=stdout,
    )
    print(
        f"  Removes from the ledger {review.inventory_rows:,} inventory row(s), "
        f"{pairings} using it, and their {review.correspondence_pairs:,} file "
        "correspondence(s).",
        file=stdout,
    )
    if review.run_rows:
        print(
            f"  {review.run_rows:,} recorded run(s) keep their other side, with this "
            "location cleared.",
            file=stdout,
        )
    print("  No file is touched, here or on the other side of a pairing.", file=stdout)
    if review.history_problem is not None:
        print(
            f"  Warning: History cannot record this forget now "
            f"({_safe(review.history_problem)}); it still proceeds if you confirm, and "
            "History will not list it.",
            file=stdout,
        )


def _location_refused(kind: str, error: ForgetRefused | PurgeRefused, stderr: TextIO) -> int:
    if error.refusal is ForgetRefusal.UNKNOWN_LOCATION:
        return _unknown_location(error.location_id, stderr)
    print(f"{kind.capitalize()} refused: {_safe(error)}", file=stderr)
    if error.refusal is ForgetRefusal.CHANGED:
        print(
            f"Review it again with namisync {kind} --location-id {error.location_id} "
            "--review-only, then commit the new token.",
            file=stderr,
        )
    print("Nothing was deleted.", file=stderr)
    _reason(f"{kind}-refused", error.refusal.value)
    return EXIT_REFUSED


def _render_purge_review(review, stdout: TextIO) -> None:
    print(
        f"Purge location {review.location_id}: {_safe(review.location_text)}  "
        f"[volume {_safe(review.volume_id.serial)} {_safe(review.volume_id.fs_type)}]",
        file=stdout,
    )
    if not review.rows:
        print(
            "  Inventory shows no acknowledged-missing row here; there is nothing to purge.",
            file=stdout,
        )
        return
    print(
        f"  Removes from the ledger the {review.rows:,} row(s) Inventory shows as "
        f"acknowledged missing, and their {review.correspondence_pairs:,} file "
        "correspondence(s).",
        file=stdout,
    )
    print(
        "  The location, its other rows and its sync pairings stay. No file is touched.",
        file=stdout,
    )
    if review.paired_warning is not None:
        print(f"  Warning: {_safe(review.paired_warning)}", file=stdout)
    if review.history_problem is not None:
        print(
            f"  Warning: History cannot record this purge now "
            f"({_safe(review.history_problem)}); it still proceeds if you confirm, and "
            "History will not list it.",
            file=stdout,
        )


def _run_inventory_listing(
    namespace: argparse.Namespace, stdout: TextIO, stderr: TextIO,
) -> int:
    if (
        namespace.location is not None
        or namespace.location_id is None
        or namespace.selected_paths
        or namespace.selected_mount is not None
    ):
        print(
            "Input error: --no-refresh lists the rows the ledger holds for one "
            "location, named by --location-id ID alone.",
            file=stderr,
        )
        print(
            "Give --location-id ID without ROOT, --path or --mount. namisync recent "
            "and inventory ROOT print location ids.",
            file=stderr,
        )
        _reason("usage", "no-refresh-needs-location-id")
        return EXIT_USAGE
    return _list_rows(
        namespace, stdout, stderr,
        limit=LISTING_DEFAULT_LIMIT if namespace.limit is None else namespace.limit,
        missing=False, acknowledged=False,
    )


def _list_rows(
    namespace: argparse.Namespace,
    stdout: TextIO,
    stderr: TextIO,
    *,
    limit: int,
    missing: bool,
    acknowledged: bool,
) -> int:
    """Print one page of a location's ledger rows; reads no root and writes nothing."""

    location_id = namespace.location_id
    opened = _open_service(namespace, stderr)
    if type(opened) is int:
        return opened
    service, ledger, history = opened
    try:
        ended = _without_ledger(
            service, namespace, ledger, history, stderr,
            lambda: _no_ledger(ledger, location_id, stderr),
        )
        if ended is not None:
            return ended
        try:
            page = service.list_inventory_page(
                location_id, limit=limit, after_row_id=namespace.after,
                missing=missing, acknowledged=acknowledged,
            )
        except DatabaseAdmissionError as error:
            return _ledger_refused(error, namespace, ledger, history, stderr)
        except Exception as error:
            if (code := _typed_end(error, stderr, nothing="Nothing was changed.")) is not None:
                return code
            return _ledger_read_failed(
                error, "Missing list" if missing else "Inventory listing",
                location_id, stderr,
            )
        _record("location_id", page.location_id)
        _record("recorded_root", page.recorded_root)
        _record("rows", page.rows)
        _record("next_after", page.next_after)
        where = (
            f"location {page.location_id}"
            + ("" if page.recorded_root is None else f" ({_safe(page.recorded_root)} when last recorded)")
        )
        if not missing:
            heading = f"Inventory of {where}, as the ledger holds it (not rescanned):"
        elif acknowledged:
            heading = f"Acknowledged missing rows of {where}:"
        else:
            heading = f"Missing rows of {where}, not acknowledged:"
        print(heading, file=stdout)
        for row in page.rows if _JSON.get() is None else ():
            if missing:
                since = row.acknowledged_at if acknowledged else row.missing_since
                print(
                    f"  {_safe(row.path)} [{_safe(row.entry_kind)}; "
                    f"{'acknowledged' if acknowledged else 'missing since'} {_safe(since)}]",
                    file=stdout,
                )
            else:
                baseline = "baseline" if row.has_baseline else "no-baseline"
                print(
                    f"  {row.presence:11} {_safe(row.path)} "
                    f"[{_safe(row.entry_kind)}; {baseline}; "
                    f"{_safe(row.verification_state)}]",
                    file=stdout,
                )
        print(f"Rows: {len(page.rows):,} shown.", file=stdout)
        if page.next_after is not None:
            print(
                "More rows follow: run the same command with --after "
                f"{page.next_after} to list them.",
                file=stdout,
            )
        return EXIT_SUCCESS
    finally:
        _close_service(service, stderr)


def _run_missing(namespace: argparse.Namespace, stdout: TextIO, stderr: TextIO) -> int:
    if namespace.action == "list":
        return _list_rows(
            namespace, stdout, stderr, limit=namespace.limit, missing=True,
            acknowledged=namespace.acknowledged,
        )
    return _change_missing_visibility(namespace, stdout, stderr)


def _change_missing_visibility(
    namespace: argparse.Namespace, stdout: TextIO, stderr: TextIO,
) -> int:
    """Acknowledge or restore missing rows: the desktop's visibility change, by path.

    Like the inventory review's action on a file or folder, each path names
    the missing rows at it and under it, and only their visibility changes:
    evidence is kept and no file is touched. The ledger applies each row's
    change only while the row is still missing. The scope is checked by a
    read, then changed in pages, so a location of any size can be named.
    """

    action = namespace.action
    done, verb = _VISIBILITY_WORDS[action]
    # True after a 0.1.0 pair was migrated too, which changes no row's visibility.
    nothing = f"Nothing was {done.lower()}."
    location_id = namespace.location_id
    paths = tuple(namespace.paths or ())
    opened = _open_service(namespace, stderr)
    if type(opened) is int:
        return opened
    service, ledger, history = opened
    selected = _selected_databases(namespace, ledger, history)
    try:
        # A --location-id command never creates the ledger.
        ended = _without_ledger(
            service, namespace, ledger, history, stderr,
            lambda: _no_ledger(ledger, location_id, stderr),
        )
        if ended is not None:
            return ended
        refusal = _database_refusal(
            service, stdout, stderr, roots=(), selected=selected,
        )
        if refusal is not None:
            return refusal
        try:
            ledger_instance = service.read_ledger_instance()
            scope = service.missing_row_scope(
                location_id, paths, whole_location=namespace.all,
            )
        except PathValidationError as error:
            print(
                f"Input error: a --path is not a relative path: {_safe(error)}.",
                file=stderr,
            )
            print(
                "Give each path relative to the location's root, without a drive, "
                f". or .. parts. {nothing}",
                file=stderr,
            )
            _reason("input", "visibility-path")
            return EXIT_USAGE
        except DatabaseAdmissionError as error:
            return _ledger_refused(error, namespace, ledger, history, stderr)
        except Exception as error:
            if (code := _typed_end(error, stderr, nothing=nothing)) is not None:
                return code
            return _ledger_read_failed(
                error, verb.capitalize(), location_id, stderr, nothing=nothing,
            )
        if scope.unmatched_paths:
            shown = scope.unmatched_paths[:10]
            print(
                f"Input error: location {location_id} has no row at or under "
                f"{len(scope.unmatched_paths):,} of the paths given: "
                + ", ".join(_safe(path) for path in shown)
                + (
                    f", and {len(scope.unmatched_paths) - len(shown):,} more"
                    if len(scope.unmatched_paths) > len(shown) else ""
                )
                + ".",
                file=stderr,
            )
            print(
                f"namisync missing list --location-id {location_id} lists its missing "
                f"rows. {nothing}",
                file=stderr,
            )
            _record("unmatched_paths", scope.unmatched_paths)
            _reason("input", "unknown-path")
            return EXIT_USAGE
        if not scope.has_missing:
            print(
                f"Nothing to {verb}: no missing row is at or under the "
                f"{'location' if namespace.all else 'paths given'}.",
                file=stdout,
            )
            _record("visibility", {
                "action": action, "location_id": location_id, "rows": 0,
                "applied": 0, "noop": 0, "stale": 0, "conflict": 0,
            })
            _reason("nothing-to-do")
            return EXIT_SUCCESS
        # Rows are changed page by page, so a failure can follow earlier changes.
        # A restore still running stops it before the ledger can be seen replaced.
        unknown = (
            "Some rows may have changed before it stopped. If the ledger was restored "
            f"meanwhile, location {location_id} may be another folder now; check namisync "
            f"locations first. Then run namisync missing list --location-id {location_id} "
            "(with --acknowledged for acknowledged rows) to see them, and run this command "
            "again."
        )
        if selected is not None:
            unknown = f"{unknown}\n{selected(stderr)}"
        try:
            counts = service.change_missing_visibility(
                action, location_id, paths, whole_location=namespace.all,
                changed_at=datetime.now(timezone.utc), ledger_instance=ledger_instance,
            )
        except RememberedLocationReplaced as error:
            counts = error.changed
            _record("visibility", {"action": action, "location_id": location_id, **asdict(counts)})
            print(
                f"{verb.capitalize()} stopped: The ledger was replaced (restored or reset) "
                f"while this command ran, so location {location_id} may be another folder now.",
                file=stderr,
            )
            print(
                f"{done} {counts.applied:,} missing row(s) before that, in the ledger that "
                f"was replaced; nothing was {done.lower()} in the ledger there is now."
                if counts.applied else nothing,
                file=stderr,
            )
            print(
                "Run namisync locations to find the folder's id, then run this command "
                "again with it.",
                file=stderr,
            )
            if selected is not None:
                print(selected(stderr), file=stderr)
            if not counts.applied:
                _reason("admission-refused", "ledger-replaced")
                return EXIT_REFUSED
            _reason("could-not-finish", "ledger-replaced")
            return EXIT_FAILED
        except KeyboardInterrupt:
            # No session runs here, so History is not where the answer is.
            print(f"Interrupted before missing {verb} finished.", file=stderr)
            print(unknown, file=stderr)
            _reason("interrupted")
            return EXIT_FAILED
        except Exception as error:
            if (code := _typed_end(error, stderr, nothing=None, unknown=unknown)) is not None:
                return code
            print(
                f"{verb.capitalize()} could not finish: {type(error).__name__}: {_safe(error)}",
                file=stderr,
            )
            print(unknown, file=stderr)
            _reason("could-not-finish", type(error).__name__)
            return EXIT_FAILED
        _record("visibility", {
            "action": action,
            "location_id": location_id,
            "rows": counts.rows,
            "applied": counts.applied,
            "noop": counts.noop,
            "stale": counts.stale,
            "conflict": counts.conflict,
        })
        print(
            f"{done} {counts.applied:,} of {counts.rows:,} missing "
            f"row(s) in location {location_id}.",
            file=stdout,
        )
        if counts.noop:
            print(
                f"  {counts.noop:,} already "
                + ("acknowledged" if action == "acknowledge" else "shown (not acknowledged)")
                + ".",
                file=stdout,
            )
        stale = counts.stale + counts.conflict
        if stale:
            print(
                f"  {stale:,} no longer missing, or changed by another command, so "
                "left as they are.",
                file=stdout,
            )
        return EXIT_SUCCESS
    finally:
        _close_service(service, stderr)


def _wait_for_result(
    service: NamiSyncService,
    session_id: str,
    stdout: TextIO,
    stderr: TextIO,
    *,
    observed_items: list[object] | None = None,
) -> SessionRecordView:
    cancel_requested = False
    # Read here: the observer calls back on its own thread.
    report = _JSON.get()

    def external_wait(session: str, waiting: bool) -> None:
        if not waiting:
            return
        if report is not None:
            report.wait(session)
        else:
            print("Waiting for another NamiSync process to release the volume. Press Ctrl+C to cancel.",
                  file=stderr, flush=True)

    def receive(update: SessionEventView | SessionRecordView) -> None:
        if isinstance(update, SessionRecordView):
            return
        event = update
        if report is not None:
            report.event(event)
        elif event.body_type == "PhaseChanged":
            print(f"Phase: {_safe(event.body.get('phase'))}", file=stdout)
        elif event.body_type == "Progress":
            current = event.body.get("current_path")
            if current:
                print(
                    f"Progress: {event.body['items_done']} items, "
                    f"{event.body['bytes_done']} bytes; "
                    f"{_safe(current)}",
                    file=stdout,
                )
        if event.body_type in {"ItemOutcome", "IntegrityOutcome"}:
            if observed_items is not None:
                observed_items.append(SimpleNamespace(**event.body))
    current = service.observe(session_id, SessionObservationSink(receive, external_wait=external_wait))
    if current.result is not None:
        return current
    try:
        while True:
            try:
                return service.wait(session_id)
            except KeyboardInterrupt:
                if not cancel_requested:
                    result = service.cancel(session_id)
                    cancel_requested = result.accepted
                    print(
                        "Cancellation requested; waiting for cleanup and "
                        "custody release.",
                        file=stderr,
                    )
    finally:
        service.unsubscribe(session_id)


def _terminal_items(
    service: NamiSyncService,
    run_token: str,
    record: SessionRecordView,
    observed_items: list[object],
    errors: TextIO,
) -> tuple[object, ...]:
    """Return canonical retained items when the healthy audit is complete."""

    live_items = tuple(observed_items)
    if record.result is None or record.result.audit != "ok":
        return live_items
    try:
        summary = service.get_history_summary(run_token)
        if (
            summary.completion_status != "finalized"
            or summary.audit_status != "ok"
        ):
            raise RuntimeError("healthy terminal history is not finalized")
        retained_items: list[object] = []
        after_order = 0
        through_order = summary.held_item_count
        while True:
            page = service.get_history_items(
                run_token,
                after_order=after_order,
                through_order=through_order,
                removed_item_count=summary.removed_item_count,
                limit=256,
            )
            retained_items.extend(retained.item for retained in page.items)
            if not page.has_more:
                break
            if page.next_after_order <= after_order:
                raise RuntimeError("history item page did not advance")
            after_order = page.next_after_order
        if len(retained_items) != through_order:
            raise RuntimeError("history item watermark is incomplete")
        return tuple(retained_items)
    except Exception as error:
        print(
            "Itemized terminal detail could not be reconstructed from "
            "healthy history; showing observed live items only: "
            f"{type(error).__name__}: {_safe(cli_error(error))}",
            file=errors,
        )
        return live_items


def _database_refusal(
    service: NamiSyncService,
    stdout: TextIO,
    stderr: TextIO,
    *,
    roots: tuple[str, ...],
    selected_mount: str | None = None,
    selected_paths: tuple[str, ...] = (),
    paired: bool = False,
    selected: Callable[[TextIO], str] | None = None,
    rootless_option: str = "--location-id",
    ledger_only: bool = False,
) -> int | None:
    """Admit the pair for mutating work, migrating or completing it first.

    An older pair is migrated, and a pair with one database missing
    gains a new one. Both wait for the command's own roots: when they are
    refused, or a database sits inside one, nothing is changed and the
    command's ordinary admission reports the input error. With no root
    (``--location-id`` or ``--run``, named by ``rootless_option``) a missing
    database is refused, never created.

    ``ledger_only`` is forget and purge, whose History record is advisory: the
    pair is still updated together when both can be, and after that any usable
    ledger is admitted whatever its History is; the command's own review says
    what History cannot do. A ledger an earlier version wrote is updated only
    with its pair, so when the update cannot run it is refused as the pair is.
    """

    contract = service.validate_database_contracts()
    migrated = ()
    if contract.state == "migration-required" or (contract.state == "incomplete" and roots):
        if not service.database_placement_admitted(
            roots, selected_mount=selected_mount,
            selected_paths=selected_paths, paired=paired,
        ):
            return None
        # --location-id names no root to check a new database's path
        # against, so it never permits creating one.
        contract, migrated, created = service.upgrade_database_contracts(create=bool(roots))
        if migrated or created:
            _record("databases", {
                "migrated": [
                    {"role": role, "version": version, "backup": backup}
                    for role, version, backup in migrated
                ],
                "created": [{"role": role, "path": path} for role, path in created],
            })
        if migrated:
            roles = " and ".join(f"{role} (v{version})" for role, version, _ in migrated)
            plural = "s" if len(migrated) > 1 else ""
            print(
                f"Updated the {roles} database{plural} written by an earlier version "
                "of NamiSync; "
                f"backup{plural} kept at: "
                + ", ".join(_safe(backup) for _, _, backup in migrated),
                file=stdout,
            )
        for role, path in created:
            print(
                f"Created a new history database at {_safe(path)} because it was "
                "missing; the existing ledger is kept."
                if role == "history" else
                f"Created a new ledger at {_safe(path)} because it was missing. The "
                "existing history is kept; its runs are shown as belonging to an "
                "earlier ledger.",
                file=stdout,
            )
    if (
        ledger_only and contract.state in ("incomplete", "refused")
        and service.ledger_contract_state() == "ready"
    ):
        return None
    if contract.state == "incomplete" and not roots:
        # Missing cold, or found missing under the upgrade's claims.
        print(f"Database pair refused: {_safe(contract.reason)}.", file=stderr)
        print(
            f"The {'ledger' if contract.reason == 'ledger-missing' else 'history'} "
            f"database is missing. A {rootless_option} command does "
            "not create it, because no root is given to check its path against. "
            "Run a sync or namisync inventory ROOT, or start NamiSync, once to "
            "create it, then try again. "
            + ("Nothing else was changed." if migrated else "Nothing was changed."),
            file=stderr,
        )
    elif contract.state == "refused":
        print(f"Database pair refused: {_safe(contract.reason)}.", file=stderr)
        print(_safe(cli_refusal(contract)), file=stderr)
    else:
        return None
    if selected is not None:
        print(selected(stderr), file=stderr)
    _reason("database-pair-refused", contract.reason)
    return EXIT_REFUSED


def _confirm_reset(review, namespace, stdin: TextIO, stdout: TextIO, command: str) -> str | None:
    _record("review", review)
    role, counts = review.role, review.counts
    print(f"Reset the {role} database at {_safe(review.path)} ({review.state}).", file=stdout)
    for problem in review.problems:
        print(f"  - {_safe(problem)}", file=stdout)
    if counts is None:
        print("This may not be a NamiSync database. Check the path before continuing.", file=stdout)
    if review.state == "ok":
        print("A verified archive will be kept beside it. NamiSync never removes it.", file=stdout)
    else:
        print("Its files will be kept beside it, without a verified archive.", file=stdout)
    if counts is None:
        print("The database could not be read for counts.", file=stdout)
    if role == "ledger":
        contents = (
            "tracked locations, inventory rows, sync pairings and verification baselines"
            if counts is None else
            f"{counts['locations']:,} tracked location(s), {counts['inventory_rows']:,} inventory row(s), "
            f"{counts['pairings']:,} sync pairing(s) and {counts['baselines']:,} verification baseline(s)"
        )
        print(f"The live ledger loses {contents}.", file=stdout)
        print("The next sync starts without move detection or verification evidence.", file=stdout)
    else:
        runs = "all runs" if counts is None else f"{counts['runs']:,} run(s)"
        print(f"The live History loses {runs}.", file=stdout)
    print("Your files are not touched.", file=stdout)
    if namespace.review_only:
        print(f"Reset token: {review.token}", file=stdout)
        print(f"To reset exactly this database, run {command} --commit {review.token}", file=stdout)
        return None
    if namespace.commit is not None:
        return namespace.commit
    if _confirmed("reset", f"to start the {role} afresh, or press Enter to keep it", stdin, stdout):
        return review.token
    print(f"The {role} database was kept. Nothing was reset.", file=stdout)
    return None


def _run_maintenance(
    namespace: argparse.Namespace, stdin: TextIO, stdout: TextIO, stderr: TextIO
) -> int:
    """Maintain the pair as found, without migrating it or completing it."""

    command = namespace.command
    label = command.capitalize()
    default_ledger, default_history = default_database_paths()
    ledger = Path(namespace.database).resolve() if namespace.database else default_ledger
    history = (
        Path(namespace.history_database).resolve()
        if namespace.history_database
        else default_history
    )
    if ledger.resolve() == history.resolve():
        print(
            "Configuration error: the ledger and history databases must use "
            "distinct paths.",
            file=stderr,
        )
        print("Check --database and --history-database. Nothing was changed.", file=stderr)
        _reason("configuration")
        return EXIT_USAGE
    if command == "restore" and not _is_file(namespace.backup):
        print(
            f"Input error: {_safe(namespace.backup)} is not an existing file.",
            file=stderr,
        )
        print(
            "Give the path of a backup file written by namisync backup. "
            "Nothing was changed.",
            file=stderr,
        )
        _reason("input", "backup-not-a-file")
        return EXIT_USAGE
    selected = _selected_databases(namespace, ledger, history)
    if command == "reset":
        options, retype = _database_options(_given_options(namespace, ledger, history), stdout)
        reset_line = (
            f"namisync reset {namespace.role} with the same database options and" if retype
            else f"namisync reset {namespace.role} {options}".rstrip()
        )
        if (code := _review_input_error(namespace, reset_line, stderr)) is not None:
            return code
    try:
        # Opens no database and creates no file or folder.
        service = NamiSyncService(ledger, history)
    except (OSError, ValueError) as error:
        if (code := _typed_end(error, stderr, nothing="Nothing was opened.")) is not None:
            return code
        print(f"Configuration error: {_safe(error)}", file=stderr)
        print(
            "Use distinct local ledger, history, and settings paths.",
            file=stderr,
        )
        _reason("configuration")
        return EXIT_USAGE
    try:
        try:
            # Before the folder checks, so a path that cannot name a file is
            # never taken for a missing folder.
            service.validate_database_paths()
        except ValueError as error:
            if (code := _typed_end(error, stderr, nothing="Nothing was changed.")) is not None:
                return code
            print(f"Input error: a database path is not valid: {_safe(error)}", file=stderr)
            print(
                "Check --database and --history-database. Nothing was changed.",
                file=stderr,
            )
            _reason("input", "database-path-invalid")
            return EXIT_USAGE
        # The claim files live beside the databases, and maintenance creates no folder.
        missing = [
            (role, path.parent)
            for role, path in (("ledger", ledger), ("history", history))
            if not path.parent.is_dir()
        ]
        if missing:
            if command == "check" and len(missing) == 2:
                _render_no_databases(ledger, history, stdout)
                _reason("no-databases")
                return EXIT_SUCCESS
            for role, parent in missing:
                print(
                    f"{label} refused: the folder of the {role} database does not "
                    f"exist: {_safe(parent)}.",
                    file=stderr,
                )
            print(
                "Check --database and --history-database, or create the folder. "
                "Nothing was changed.",
                file=stderr,
            )
            _reason("input", "database-folder-missing")
            return EXIT_USAGE
        if command == "check":
            # Writes nothing, so a typed error here may say nothing was changed.
            try:
                return _render_check(
                    service.check_databases(), ledger, history, stdout, stderr,
                    selected=selected,
                )
            except OSError as error:
                if (code := _typed_end(error, stderr, nothing="Nothing was changed.")) is not None:
                    return code
                return _maintenance_os_error(label, error, stderr)
            except Exception as error:
                if (code := _typed_end(error, stderr, nothing="Nothing was changed.")) is not None:
                    return code
                return _maintenance_failed(label, error, stderr, wrote=None)
        # Backup and restore write, so a typed error cannot say what they changed.
        changed = _maintenance_changed(selected, stderr)
        reset_confirmed = False
        try:
            if command == "backup":
                return _render_backup(
                    service.backup_databases(), stdout, stderr, selected=selected,
                )
            if command == "reset":
                def confirm(review):
                    nonlocal reset_confirmed
                    token = _confirm_reset(review, namespace, stdin, stdout, reset_line)
                    reset_confirmed = token is not None
                    return token

                result = service.reset_database(namespace.role, confirm)
                if result is None:
                    return EXIT_SUCCESS
                return _render_replacement(result, "reset", stdout, stderr, selected=selected)
            return _render_restore(
                service.restore_database(namespace.role, namespace.backup),
                stdout, stderr, selected=selected,
            )
        except KeyboardInterrupt:
            if command not in ("restore", "reset"):
                raise
            # It can arrive once the database was replaced, with its record unfinished.
            print(f"Interrupted before {command} finished.", file=stderr)
            print("Nothing was changed." if command == "reset" and not reset_confirmed else changed, file=stderr)
            _reason("interrupted")
            return EXIT_FAILED
        except Exception as error:
            # The workflows turn a claim-file OSError into a refusal, so an
            # OSError here (a closed stdout while rendering) may follow a write.
            if (code := _typed_end(error, stderr, nothing=None, unknown=changed)) is not None:
                return code
            return _maintenance_failed(label, error, stderr, wrote=changed)
    finally:
        _close_service(service, stderr)


def _maintenance_changed(
    selected: Callable[[TextIO], str] | None, stderr: TextIO,
) -> str:
    text = (
        "The databases may have changed. Run namisync check, and keep every "
        "file beside them."
    )
    return text if selected is None else f"{text}\n{selected(stderr)}"


def _maintenance_failed(
    label: str, error: Exception, stderr: TextIO, *, wrote: str | None,
) -> int:
    print(
        f"{label} could not finish: {type(error).__name__}: {_safe(error)}",
        file=stderr,
    )
    _reason("could-not-finish")
    if wrote is not None:
        print(wrote, file=stderr)
    return EXIT_FAILED


def _selected_databases(
    namespace: argparse.Namespace, ledger: Path, history: Path,
) -> Callable[[TextIO], str] | None:
    """Name the custom pair, so guidance followed literally reaches it, or None.

    The line is made for the stream it is printed to, which decides the
    characters it can show.
    """

    if not namespace.database and not namespace.history_database:
        return None

    def line(stream: TextIO) -> str:
        options, retype = _database_options((
            ("--database", "ledger", ledger, bool(namespace.database)),
            ("--history-database", "history", history, bool(namespace.history_database)),
        ), stream)
        return (
            f"These databases were selected with {options}. Add the same options to "
            f"any NamiSync command above.{retype}"
        )

    return line


def _given_databases(
    namespace: argparse.Namespace, ledger: Path, history: Path, stream: TextIO,
) -> str | None:
    """Name exactly the database options given, for ``stream``, or None.

    Unlike ``_selected_databases`` it adds none that was not given: a default
    ledger beside ``--history-database`` alone changes how History reads. A
    History named alone is not followed literally either: another command
    would pair it with the default ledger, so the user is told to name its own.
    """

    if namespace.history_database and not namespace.database:
        options, retype = _database_options(
            (("--history-database", "history", history, True),), stream,
        )
        return (
            f"This command was run with {options} and no --database. Any NamiSync "
            "command above must also name this History's own ledger with "
            f"--database; otherwise it pairs this History with the default ledger.{retype}"
        )
    given = _given_options(namespace, ledger, history)
    if not given:
        return None
    options, retype = _database_options(given, stream)
    return (
        f"This command was run with {options}. Add the same options to any "
        f"NamiSync command above.{retype}"
    )


def _given_options(
    namespace: argparse.Namespace, ledger: Path, history: Path,
) -> tuple[tuple[str, str, Path, bool], ...]:
    return tuple(
        (option, role, path, True)
        for option, role, named, path in (
            ("--database", "ledger", namespace.database, ledger),
            ("--history-database", "history", namespace.history_database, history),
        )
        if named
    )


def _can_quote_path(path: Path, stream: TextIO) -> bool:
    text = str(path)
    encoding = getattr(stream, "encoding", None)
    return _safe(text).replace("[[", "[") == text and _encodable(text, encoding) == text


def _database_options(
    options: tuple[tuple[str, str, Path, bool], ...], stream: TextIO,
) -> tuple[str, str]:
    """The options as PowerShell arguments, and any sentence the line must add.

    Each entry is an option, its role, its path and whether the user gave it.
    A path ``stream`` cannot show as it is (one with [U+XXXX] markers from
    ``_safe`` or from the stream's encoding) names other text there, so it is
    never offered as an argument: a given one is described and the user is
    told to type it as given; a default one is described as the default.
    """

    arguments: list[str] = []
    defaults: list[str] = []
    retype: list[str] = []
    for option, role, path, given in options:
        text = str(path)
        if _can_quote_path(path, stream):
            arguments.append(f"{option} {_powershell_quoted(text)}")
        elif given:
            arguments.append(f"{option} (path shown here as {_safe(text)})")
            retype.append(option)
        else:
            defaults.append(f"the default {role} database (shown here as {_safe(text)})")
    named = " and ".join((" ".join(arguments), *defaults))
    if not retype:
        return named, ""
    if len(retype) > 1:
        return named, (
            f" Type the {' and '.join(retype)} paths as you gave them, because they "
            "hold characters that cannot be shown here."
        )
    return named, (
        f" Type the {retype[0]} path as you gave it, because it holds characters "
        "that cannot be shown here."
    )


def _is_file(value: str) -> bool:
    try:
        return Path(value).is_file()
    except (OSError, ValueError):
        return False


def _maintenance_os_error(label: str, error: OSError, stderr: TextIO) -> int:
    # Met by check only, while taking the claim files; check writes nothing.
    print(f"{label} could not start: {_safe(error)}", file=stderr)
    print(
        "NamiSync keeps a .claim file beside each database; check that both "
        "folders exist and are writable. Nothing was changed.",
        file=stderr,
    )
    _reason("could-not-start")
    return EXIT_FAILED


def _check_meaning(
    role: str, state: str, has_problems: bool, *, pair_decides: bool,
    released: bool = False,
) -> str | None:
    """One role's meaning and next step; ``pair_decides`` when a Pair line follows.

    ``released`` when the check classified the database as NamiSync 0.1.0's.
    """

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
        if released:
            return meaning
        return (
            f"{meaning} With a backup made by namisync backup, namisync restore "
            f"{role} <backup file> replaces it and keeps the damaged files beside it."
        )
    if state == "older" and has_problems:
        # Only foreign key violations are listed beside an older state; the
        # update refuses such a database as damaged rather than update it.
        meaning = (
            "Written by an earlier version of NamiSync, but some rows refer to rows "
            "that are not there (listed above), so NamiSync cannot update it."
        )
        if released:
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
            "This ledger is a NamiSync backup copied into place by hand, and "
            "NamiSync will not use a backup as the live ledger. Put back the "
            "ledger it replaced, or run namisync restore ledger <backup file>, which "
            "keeps this file beside the restored ledger."
        )
    if state == "unavailable":
        return (
            "The database could not be read just now. Close other NamiSync "
            "windows and commands, check access to the file, then run "
            "namisync check again."
        )
    return None


def _render_no_databases(ledger: Path, history: Path, stdout: TextIO) -> None:
    print(
        f"No NamiSync databases were found at {_safe(ledger)} and {_safe(history)}.",
        file=stdout,
    )
    print(
        "There is nothing to check. NamiSync creates them the first time you "
        "start it or run a sync or inventory command.",
        file=stdout,
    )


def _size_text(size: int) -> str:
    if size < 1024:
        return "1 byte" if size == 1 else f"{size} bytes"
    value = float(size)
    for unit in ("KB", "MB", "GB"):
        value /= 1024
        if round(value, 1) < 1024:  # never "1024.0 KB"
            break
    else:
        unit = "TB"
        value /= 1024
    return f"{value:.1f} {unit}"


def _render_leftovers(entry, stdout: TextIO) -> None:
    """One database's leftovers: advice for abandoned temporaries, facts for update backups.

    Listed under both exclusive claims, a temporary is abandoned for good:
    every writer of one holds that claim and never reuses a name. Whether an
    update backup is the only copy of anything cannot be told, so it gets no
    advice.
    """

    temporaries = entry.temporaries
    if len(temporaries) == 1:
        (temporary,) = temporaries
        print(
            "  Left by an interrupted NamiSync operation and never used: "
            f"{_safe(temporary.path)} ({_size_text(temporary.size)}). Delete it to "
            "reclaim the space; nothing will use it.",
            file=stdout,
        )
    elif temporaries:
        total = sum(temporary.size for temporary in temporaries)
        print(
            f"  Left by interrupted NamiSync operations and never used ({len(temporaries)} "
            f"files, {_size_text(total)} in all). Delete them to reclaim the space; "
            "nothing will use them:",
            file=stdout,
        )
        for temporary in temporaries:
            print(f"    {_safe(temporary.path)} ({_size_text(temporary.size)})", file=stdout)
    for archive in entry.archives:
        print(f"  Reset archive, never removed automatically: {_safe(archive)}", file=stdout)
    for path in entry.set_aside:
        print(f"  Set aside by a restore or reset, unverified: {_safe(path)}", file=stdout)
    backups = entry.migration_backups

    def described(backup) -> str:
        return (
            f"{_safe(backup.path)} (version {backup.version}, "
            f"{backup.at:%Y-%m-%d %H:%M:%S} UTC, {_size_text(backup.size)})"
        )

    if len(backups) == 1:
        print(
            f"  Kept from updates, never removed automatically: {described(backups[0])}",
            file=stdout,
        )
    elif backups:
        total = sum(backup.size for backup in backups)
        print(
            f"  Kept from updates, never removed automatically ({len(backups)} backups, "
            f"{_size_text(total)} in all):",
            file=stdout,
        )
        for backup in backups:
            print(f"    {described(backup)}", file=stdout)


def _print_recovery(facts, stream: TextIO) -> None:
    paths = [path for pair in facts.recovery_copies for path in pair]
    for path in (*paths, facts.peer_path) if paths else ():
        if not _can_quote_path(path, stream):
            print(
                f"A path (shown here as {_safe(path)}) holds characters that cannot be shown here. "
                "Keep the files for inspection. Run namisync check in a console that can show "
                "the full path.",
                file=stream,
            )
            return
    # Pasteable commands must retain literal brackets and line breaks.
    print(cli_recovery(facts), file=stream)


def _render_check(
    result, ledger: Path, history: Path, stdout: TextIO, stderr: TextIO,
    *, selected: Callable[[TextIO], str] | None = None,
) -> int:
    contract = result.contract
    _record("pair", cli_contract(contract))
    _record("checks", [cli_check(check) for check in result.checks])
    # Not the maintenance backups, which check does not report.
    _record("files", [
        {
            "role": entry.role,
            "temporaries": entry.temporaries,
            "migration_backups": entry.migration_backups,
            "archives": entry.archives,
            "set_aside": entry.set_aside,
        }
        for entry in result.files
    ])
    files = {entry.role: entry for entry in result.files}
    if not result.checks:
        # Refused before it started: the maintenance claims were not taken.
        _print_refusal(contract, stderr, "Nothing was changed.", selected)
        _reason("maintenance-refused", contract.reason)
        return EXIT_REFUSED
    if str(contract.state) == "fresh" and all(check.facts is None for check in result.checks):
        _render_no_databases(ledger, history, stdout)
        for entry in result.files:
            if entry.temporaries or entry.migration_backups or entry.archives or entry.set_aside:
                print(f"{entry.role}:", file=stdout)
                _render_leftovers(entry, stdout)
        _reason("no-databases")
        return EXIT_SUCCESS
    states = [str(check.state) for check in result.checks]
    explained = any(state not in ("ok", "foreign-key-violations") for state in states)
    # Every role reads fine on its own, so nothing below explains the pair; or
    # the pair decides which databases a reset discards.
    pair_line = str(contract.state) != "ready" and (
        not explained or contract.reason in RESET_REASONS
    )
    usable = not pair_line and all(state == "ok" for state in states)
    for check, state in zip(result.checks, states):
        print(f"{check.role}: {state}", file=stdout)
        recovery = state == "missing" and check.facts is not None
        for problem in check.problems if recovery else cli_problems(check):
            print(f"  - {_safe(problem)}", file=stdout)
        meaning = _check_meaning(
            check.role, state, bool(check.problems), pair_decides=pair_line,
            released=check.released,
        )
        if recovery:
            _print_recovery(check.facts, stdout)
        elif meaning is not None:
            print(f"  {meaning}", file=stdout)
        if check.role in files:
            _render_leftovers(files[check.role], stdout)
    if pair_line:
        print(f"Pair: {_safe(contract.reason)}.", file=stdout)
        print(_safe(cli_refusal(contract)), file=stdout)
    if not usable and selected is not None:
        print(selected(stdout), file=stdout)
    if not usable:
        _reason("needs-attention", contract.reason)
    return EXIT_SUCCESS if usable else EXIT_FAILED


def _print_refusal(
    contract, errors: TextIO, closing: str | None,
    selected: Callable[[TextIO], str] | None = None,
) -> None:
    """Print a refused pair as the admission refusal does, then what happened.

    ``closing`` is decided from the result, never from the guidance text: the
    maintenance workflow's own refusals do not say whether anything changed.
    ``selected`` names a custom pair last.
    """

    print(f"Database pair refused: {_safe(contract.reason)}.", file=errors)
    if contract.reason in ("target-inconsistent", "target-missing") and contract.facts:
        print(_safe(contract.guidance), file=errors)
        _print_recovery(contract.facts, errors)
    elif guidance := cli_refusal(contract):
        print(_safe(guidance), file=errors)
    if closing is not None:
        print(closing, file=errors)
    if selected is not None:
        print(selected(errors), file=errors)


# Backup refusals the maintenance workflow itself produces; any other is the
# pair's own admission refusal, whose shared text speaks for itself.
_BACKUP_MAINTENANCE_REFUSALS = ("database-in-use", "backup-failed")


def _render_backup(
    result, stdout: TextIO, stderr: TextIO, *,
    selected: Callable[[TextIO], str] | None = None,
) -> int:
    contract = result.contract
    _record("pair", cli_contract(contract))
    _record("backups", result.backups)
    _record("removed", result.removed)
    # The JSON lists a folder that could not be looked through among the removals
    # that failed, with the folder as its path.
    _record("removal_failures", [
        {"path": path, "error": reason}
        for path, reason in (
            *result.removal_failures, *((folder, error) for _, folder, error in result.unlisted),
        )
    ])
    for backup in result.backups:
        print(f"Backed up the {backup.role} to {_safe(backup.path)}", file=stdout)
    if result.removed:
        print(
            f"Removed {len(result.removed)} older backup(s): "
            + ", ".join(_safe(path) for path in result.removed),
            file=stdout,
        )
    for path, reason in result.removal_failures:
        print(
            f"Warning: could not remove the older backup {_safe(path)}: "
            f"{_safe(reason)}. It is kept; remove it yourself if you no longer "
            "need it.",
            file=stderr,
        )
    for role, folder, reason in result.unlisted:
        print(
            f"Warning: could not look for older backups of the {role} in {_safe(folder)}: "
            f"{_safe(reason)}. Check access to that folder.",
            file=stderr,
        )
    state = str(contract.state)
    if state == "ready":
        return EXIT_SUCCESS
    if state == "fresh":
        print(
            "There is nothing to back up: no NamiSync databases exist at the "
            "given paths yet. Nothing was changed.",
            file=stderr,
        )
        _reason("no-databases")
        return EXIT_REFUSED
    if result.backups:
        closing = "The backups listed above were kept."
    elif contract.reason in _BACKUP_MAINTENANCE_REFUSALS:
        closing = "Nothing was changed."
    else:
        closing = "No backup was written."
    _print_refusal(contract, stderr, closing, selected)
    _reason("maintenance-refused", contract.reason)
    return EXIT_FAILED if contract.reason == "backup-failed" else EXIT_REFUSED


def _render_restore(
    result, stdout: TextIO, stderr: TextIO, *,
    selected: Callable[[TextIO], str] | None = None,
) -> int:
    return _render_replacement(result, "restore", stdout, stderr, selected=selected)


def _render_replacement(result, kind: str, stdout: TextIO, stderr: TextIO, *, selected) -> int:
    def report_pruning(stream: TextIO) -> None:
        if kind == "restore" and result.auto_prune_disabled is not None:
            print("Automatic pruning is now off." if result.auto_prune_disabled
                  else "Automatic pruning may still be on.", file=stream)

    contract = result.contract
    completed = result.restore if kind == "restore" else result.reset
    _record("pair", cli_contract(contract))
    _record(kind, completed)
    _record("kept", result.kept)
    record = result.history
    recording = _maintenance_history(record)
    _record("history", recording)
    if completed is None:
        # Every refusal here is the maintenance workflow's own: its result,
        # not its guidance, says what changed.
        reason = contract.reason
        unconfirmed = reason == f"{kind}-unconfirmed"
        if contract.facts is not None and contract.facts.cause == "set-aside-incomplete":
            closing = None  # The refusal names each file where it is.
        elif result.kept is not None:
            closing = (
                f"Kept: {_safe(result.kept)}, the database as it was before this "
                f"{kind} (with any -wal and -shm files beside it)."
            )
        elif unconfirmed:
            closing = None
        else:
            closing = "Nothing was changed."
        _print_refusal(contract, stderr, closing)
        if unconfirmed:
            print(
                "The result could not be confirmed. Run namisync check to see "
                "what state the databases are in, and keep every file beside "
                "them.",
                file=stderr,
            )
            report_pruning(stderr)
        if selected is not None:
            print(selected(stderr), file=stderr)
        _reason("maintenance-refused", reason)
        return EXIT_FAILED if unconfirmed or reason == f"{kind}-failed" else EXIT_REFUSED
    if kind == "restore":
        _restored_message(completed, stdout)
        report_pruning(stdout)
    else:
        print(f"Reset the {completed.role} database.", file=stdout)
        kept = "Archive" if completed.kept_as == "archive" else "Files set aside, with any sidecars"
        print(f"{kept}: {_safe(completed.kept)}", file=stdout)
    # Advisory: the database was replaced, so the exit stays a success.
    print(_recording_message(kind, record, recording["direction"]), file=stdout)
    if str(contract.state) != "ready":
        print(f"Note: the database pair is not ready yet ({_safe(contract.reason)}).", file=stdout)
        print(_safe(cli_refusal(contract)), file=stdout)
    elif record.state == "recorded":
        return EXIT_SUCCESS
    if selected is not None:
        print(selected(stdout), file=stdout)
    return EXIT_SUCCESS


def _restored_message(restore, stdout: TextIO) -> None:
    role = restore.role
    moved = restore.source_moved_to
    if moved is None:
        print(f"Restored the {role} from {_safe(restore.source)}.", file=stdout)
    else:
        # The backup was the file at the database path: setting it aside
        # moved the backup itself.
        print(
            f"Restored the {role} from the backup that was in its place at "
            f"{_safe(restore.source)}; that backup file was moved to {_safe(moved)}.",
            file=stdout,
        )
    if restore.updated_from is not None:
        print(
            f"The restored {role} was updated from the backup's v{restore.updated_from} "
            "to this version's format; the backup file itself is unchanged"
            + (" at its new name." if moved is not None else "."),
            file=stdout,
        )
    if restore.cut_at is not None:
        print(
            f"The backup was cut at {restore.cut_at.isoformat()}. Any History run "
            "recorded against a ledger between then and this restore now belongs to "
            "an earlier ledger.",
            file=stdout,
        )
    if restore.kept is None:
        print(f"There was no {role} database to replace.", file=stdout)
    elif restore.kept_as == "backup":
        print(f"The replaced {role} was backed up to {_safe(restore.kept)}.", file=stdout)
    elif moved is not None:
        print(
            f"{_safe(moved)} is now that backup's only copy (with any -wal and -shm "
            "sidecars beside it), not leftover files: keep it as you would any backup.",
            file=stdout,
        )
    else:
        print(
            f"The replaced {role}'s files were kept at {_safe(restore.kept)} "
            "(with any -wal and -shm sidecars beside it).",
            file=stdout,
        )


def _location_selection(
    namespace: argparse.Namespace,
) -> tuple[str | None, int | None]:
    root_path = namespace.location
    location_id = namespace.location_id
    if (root_path is None) == (location_id is None):
        raise ValueError("location requires exactly one ROOT or --location-id")
    return root_path, location_id


def _render_resolution_error(
    error: LocationResolutionError,
    output: TextIO,
) -> None:
    resolution = error.resolution
    detail = (
        ""
        if resolution.detail is None
        else f": {_safe(resolution.detail)}"
    )
    print(
        f"Location is {resolution.state}{detail}.",
        file=output,
    )
    _render_resolution_guidance(resolution, output)


def _render_resolution_guidance(resolution, output: TextIO) -> None:
    if resolution.state == "offline":
        print(
            "Connect the recorded volume and retry. No retained rows were "
            "marked missing.",
            file=output,
        )
    elif resolution.state == "ambiguous":
        print(
            "Multiple mounted volumes share this identity; choose one "
            "explicitly and rerun with --mount MOUNT:",
            file=output,
        )
        for candidate in resolution.candidates:
            print(f"  {_safe(candidate)}", file=output)
    elif resolution.state == "root_missing":
        print(
            "Restore the configured folder or deliberately select its moved "
            "root. No retained rows were marked missing.",
            file=output,
        )
    elif resolution.state == "root_unavailable":
        print(
            "Fix permissions or device I/O, then retry. No scan or missing "
            "reconciliation occurred.",
            file=output,
        )
    else:
        print("Correct the selected location and retry.", file=output)


def _render_inventory(
    service: NamiSyncService,
    record: SessionRecordView,
    details,
    selected_paths: tuple[str, ...],
    output: TextIO,
    errors: TextIO,
) -> None:
    result = record.result
    if result is None:
        print("Inventory ended without a typed result.", file=errors)
        return
    _render_result_summary("Inventory", result, output)
    _record("location", details)
    if details is not None:
        _render_inventory_details(details, output)
    if result.error is not None:
        print(_safe(result.error), file=errors)
    if result.filesystem != "completed" or details is None:
        _render_result_warnings(result, errors)
        return
    if details.location_id is None:
        print("Inventory completed without a retained location id.", file=errors)
        return
    rows = service.list_inventory(details.location_id, selected_paths)
    _record("rows", rows)
    print(f"Rows: {len(rows)}", file=output)
    for row in rows if _JSON.get() is None else ():
        baseline = "baseline" if row.has_baseline else "no-baseline"
        print(
            f"  {row.presence:11} {_safe(row.path)} "
            f"[{_safe(row.entry_kind)}; {baseline}; "
            f"{_safe(row.verification_state)}]",
            file=output,
        )
    mappings = service.mapping_ids_for_location(details.location_id)
    _record("mappings", mappings)
    if not mappings:
        print(
            "Mappings: none; this is a role-free location and no "
            "source/target role was inferred.",
            file=output,
        )
    elif len(mappings) == 1:
        print(f"Mapping: {mappings[0]}", file=output)
    else:
        print(
            "Mappings: "
            + ", ".join(mappings)
            + "; choose explicit paired roots for mapping work.",
            file=output,
        )
    _render_result_warnings(result, errors)


def _run_again_wording(record: SessionRecordView) -> SessionRecordView:
    """The settled record with a replaced ledger's next step as the command line's."""

    result = record.result
    if result is None or not (result.error or "").startswith(_INTEGRITY_LEDGER_CHANGED):
        return record

    def worded(text: str | None) -> str | None:
        return text and text.replace(_DESKTOP_CHOOSE_AGAIN, _RUN_AGAIN)

    return replace(record, result=replace(
        result,
        error=worded(result.error),
        recording_issues=tuple(
            replace(issue, detail=worded(issue.detail)) for issue in result.recording_issues
        ),
    ))


def _render_integrity(
    command: str,
    record: SessionRecordView,
    details,
    items: tuple[object, ...],
    output: TextIO,
    errors: TextIO,
) -> None:
    result = record.result
    label = command.capitalize()
    if result is None:
        print(f"{label} ended without a typed result.", file=errors)
        return
    _render_result_summary(label, result, output)
    _record("location", details)
    _record("items", items)
    if details is not None:
        _render_inventory_details(details, output)
    _render_phases(result, output)
    counts = Counter(
        item.result for item in items if item.item_type == "integrity"
    )
    if counts:
        print(
            "Integrity results: "
            + ", ".join(
                f"{name}={count}" for name, count in sorted(counts.items())
            ),
            file=output,
        )
    for item in items if _JSON.get() is None else ():
        if item.item_type != "integrity":
            continue
        reason = "" if item.reason is None else f" ({_safe(item.reason)})"
        identity = (
            "unrecorded"
            if item.row_id is None or item.location_id is None
            else f"location={item.location_id}; row={item.row_id}"
        )
        print(
            f"  {item.phase}/{item.kind} {_safe(item.path)}: "
            f"{item.result}{reason}; {identity}; "
            f"recording={item.recording}",
            file=output,
        )
    if result.error is not None:
        print(_safe(result.error), file=errors)
    _render_result_warnings(result, errors)


def _render_inventory_details(details, output: TextIO) -> None:
    scope = "full" if not details.selected_paths else (
        "selected=" + ",".join(_safe(path) for path in details.selected_paths)
    )
    print(
        f"Location: state={details.state}; id="
        f"{'-' if details.location_id is None else details.location_id}; "
        f"root={_safe(details.root_path)}; mount={_safe(details.selected_mount)}",
        file=output,
    )
    print(
        f"Inventory refresh: scope={scope}; observed={details.observed_count}; "
        f"missing={details.missing_count}; complete={str(details.complete).lower()}",
        file=output,
    )
    if details.detail:
        print(f"Location detail: {_safe(details.detail)}", file=output)
    if details.state != "resolved":
        _render_resolution_guidance(details, output)


def _render_plan(review, output: TextIO) -> None:
    counts = Counter(operation.kind for operation in review.operations)
    exclusion_counts = Counter(
        operation.selection_outcome
        for operation in review.operations
        if operation.selection_outcome is not None
    )
    runnable_count = sum(
        operation.selection_outcome is None for operation in review.operations
    )
    print("NamiSync reviewed sync plan", file=output)
    print(f"Source: {_safe(review.source_path)}", file=output)
    print(f"Target: {_safe(review.target_path)}", file=output)
    print(f"Volumes: {review.source_volume} -> {review.target_volume}", file=output)
    print(
        f"Policy: {review.deletion_policy}; trash-on-update="
        f"{'enabled' if review.trash_on_update else 'disabled'}",
        file=output,
    )
    settings = review.semantic_settings
    print(
        "Filters: "
        + (
            ", ".join(_safe(pattern) for pattern in settings.filters)
            if settings.filters
            else "none"
        ),
        file=output,
    )
    print(
        "Preservation: "
        f"ads={'enabled' if settings.preservation.preserve_ads else 'disabled'}; "
        "created="
        f"{'enabled' if settings.preservation.preserve_created else 'disabled'}; "
        f"acl={'enabled' if settings.preservation.preserve_acl else 'disabled'}; "
        "source-casing="
        f"{'enabled' if settings.propagate_source_casing else 'disabled'}",
        file=output,
    )
    free = "unavailable" if review.free_bytes is None else str(review.free_bytes)
    # Review counts old temporary files only when free space alone is short.
    reclaimable = (
        "not-needed"
        if review.free_bytes is not None
        and int(review.required_bytes) <= int(review.free_bytes)
        else str(review.reclaimable_temp_bytes)
    )
    print(
        f"Capacity: required={review.required_bytes}; free={free}; "
        f"reclaimable-temp={reclaimable}",
        file=output,
    )
    print(f"Fingerprint: {review.fingerprint}", file=output)
    print(f"Selection digest: {review.selection_digest_hex}", file=output)
    print(
        "Operations: "
        + (", ".join(f"{kind}={count}" for kind, count in sorted(counts.items())) or "none"),
        file=output,
    )
    # Only a selection given on the command line leaves operations skipped.
    skipped = (
        f"; skipped={exclusion_counts['skipped']}" if exclusion_counts["skipped"] else ""
    )
    print(
        f"Selection: runnable={runnable_count}; "
        f"blocked={exclusion_counts['blocked']}; "
        f"deferred={exclusion_counts['deferred']}{skipped}",
        file=output,
    )
    # Under --json the result and the operations file carry these instead.
    for operation in review.operations if _JSON.get() is None else ():
        origin_path = (
            operation.prior_target_path
            if operation.prior_target_path is not None
            else operation.source_path
        )
        origin = "" if origin_path is None else f"{_safe(origin_path)} -> "
        exclusion = (
            ""
            if operation.selection_outcome is None
            else f" {operation.selection_outcome.upper()}={operation.selection_reason}"
        )
        print(
            f"  {operation.kind:11} {origin}{_safe(operation.target_path)} "
            f"[{operation.reason}; {operation.content_bytes} bytes; "
            f"id={operation.operation_id}]{exclusion}",
            file=output,
        )
    for warning in review.warnings:
        print(f"Warning: {_safe(warning)}", file=output)
    for refusal in review.refusals:
        path = "" if refusal.path is None else f" at {_safe(refusal.path)}"
        detail = "" if not refusal.detail else f": {_safe(refusal.detail)}"
        print(f"Refusal: {refusal.code}{path}{detail}", file=output)


def _render_execution(
    record: SessionRecordView,
    details,
    items: tuple[object, ...],
    output: TextIO,
    errors: TextIO,
) -> None:
    result = record.result
    if result is None:
        print("Execution ended without a typed result.", file=errors)
        return
    print(
        f"Execution: filesystem={result.filesystem}; ledger={result.recording}; "
        f"audit={result.audit}; integrity={result.integrity}; "
        f"headline={result.headline}; disposition={result.disposition}; "
        f"canceled={str(result.canceled).lower()}; "
        f"bytes={result.bytes_done}/{result.bytes_total}",
        file=output,
    )
    _render_phases(result, output, _sync_wording)
    outcomes = Counter(
        item.result for item in items if item.item_type == "operation"
    )
    if outcomes["blocked"] or outcomes["deferred"]:
        print(
            "Execution completed with exceptions: "
            f"blocked={outcomes['blocked']}; deferred={outcomes['deferred']}. "
            "Review the itemized exclusions and re-plan after resolving them.",
            file=output,
        )
    if _JSON.get() is not None:
        _record("execution", {
            "run": details.run_id,
            "items": items,
            "refusals": details.refusals,
            "commitment_error": details.commitment_error,
        })
    for item in items if _JSON.get() is None else ():
        reason = "" if item.reason is None else f" ({_safe(item.reason)})"
        if item.item_type == "operation":
            print(
                f"  {item.kind:11} {_safe(item.path)}: "
                f"{item.result}{reason}",
                file=output,
            )
        elif item.item_type == "integrity":
            identity = (
                "unrecorded"
                if item.row_id is None or item.location_id is None
                else f"location={item.location_id}; row={item.row_id}"
            )
            print(
                f"  {item.phase}/{item.kind} {_safe(item.path)}: "
                f"{item.result}{reason}; {identity}; "
                f"recording={item.recording}",
                file=output,
            )
    if details.commitment_error:
        print(f"Refused: {_safe(_sync_wording(details.commitment_error))}", file=errors)
    for refusal in details.refusals:
        path = "" if refusal.path is None else f" at {_safe(refusal.path)}"
        detail = "" if not refusal.detail else f": {_safe(refusal.detail)}"
        print(f"Refused: {refusal.code}{path}{detail}", file=errors)
    if details.refusals:
        # The reviewed plan had no refusals, so these arose after review.
        print(
            _SYNC_PLAN_AGAIN
            if all(
                refusal.code in _CHANGED_SINCE_PLAN_REFUSALS
                for refusal in details.refusals
            )
            else _RESOLVE_THEN_PLAN_AGAIN,
            file=errors,
        )
    if result.error is not None:
        print(_safe(_sync_wording(result.error)), file=errors)
    _render_result_warnings(result, errors)


def _sync_wording(text: str) -> str:
    return text.replace(_DESKTOP_PLAN_AGAIN, _SYNC_PLAN_AGAIN)


def _review_summary(review, preview) -> dict[str, object]:
    """What an agent needs to decide on a plan, from the review and selection views.

    Destructive facts are the selection's own; its counts name the
    destructive kinds. Those operations are listed, in plan order, up to
    ``REVIEW_DESTRUCTIVE_LIST_BOUND``; the rest are counted.
    """

    kinds: dict[str, list[int]] = {}
    for operation in review.operations:
        totals = kinds.setdefault(operation.kind, [0, 0])
        totals[0] += 1
        totals[1] += int(operation.content_bytes)
    exclusions = Counter(
        (operation.selection_outcome, operation.selection_reason)
        for operation in review.operations
        if operation.selection_outcome is not None
    )
    selected = frozenset(preview.selected_operation_ids)
    destructive_kinds = preview.destructive_operation_counts
    destructive = [
        operation
        for operation in review.operations
        if operation.operation_id in selected and operation.kind in destructive_kinds
    ]
    bound = REVIEW_DESTRUCTIVE_LIST_BOUND
    settings = review.semantic_settings
    enough_space = review.free_bytes is not None and int(review.required_bytes) <= int(
        review.free_bytes
    )
    return {
        "source": review.source_path,
        "target": review.target_path,
        "source_volume": review.source_volume,
        "target_volume": review.target_volume,
        "deletion_policy": review.deletion_policy,
        "trash_on_update": review.trash_on_update,
        "filters": settings.filters,
        "preservation": settings.preservation,
        "propagate_source_casing": settings.propagate_source_casing,
        "capacity": {
            "required_bytes": review.required_bytes,
            "free_bytes": review.free_bytes,
            # Review counts old temporary files only when free space is short.
            "reclaimable_temp_bytes": None if enough_space else review.reclaimable_temp_bytes,
        },
        "fingerprint": review.fingerprint,
        "selection_digest": review.selection_digest_hex,
        "readiness": review.readiness,
        "operation_count": len(review.operations),
        "operations_by_kind": {
            kind: {"count": count, "bytes": str(size)}
            for kind, (count, size) in sorted(kinds.items())
        },
        "selection": {
            "runnable": review.selected_count,
            "blocked": sum(n for (outcome, _), n in exclusions.items() if outcome == "blocked"),
            "deferred": sum(n for (outcome, _), n in exclusions.items() if outcome == "deferred"),
            "skipped": sum(n for (outcome, _), n in exclusions.items() if outcome == "skipped"),
            "exclusions": [
                {"outcome": outcome, "reason": reason, "count": count}
                for (outcome, reason), count in sorted(exclusions.items())
            ],
        },
        "destructive": {
            "counts": dict(destructive_kinds),
            "total": preview.destructive_operation_count,
            "irreversible_update_count": preview.irreversible_update_count,
            "irreversible_operation_count": preview.irreversible_operation_count,
            "bound": bound,
            "operations": destructive[:bound],
            "omitted": max(0, len(destructive) - bound),
        },
        "warnings": review.warnings,
        "refusals": review.refusals,
    }


def _write_operations_file(path: Path, operations) -> int:
    """Write one ASCII JSON line per plan operation, published by one rename.

    A failure leaves ``path`` as it was and removes the temporary file.
    """

    descriptor, temporary = tempfile.mkstemp(
        prefix=f"{path.name}.", suffix=".tmp", dir=path.parent,
    )
    count = 0
    try:
        with os.fdopen(descriptor, "w", encoding="ascii", newline="\n") as file:
            for operation in operations:
                file.write(_json_text(_plain(operation)) + "\n")
                count += 1
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise
    return count


def _token_fields(token) -> dict[str, object]:
    return {
        "plan_fingerprint": token.plan_fingerprint,
        "selection_digest": token.selection_digest.hex(),
        "ledger_instance_id": token.ledger_instance_id,
        "selected_count": token.selected_count,
    }


def _render_commit_mismatch(
    mismatch: CommitTokenMismatch, errors: TextIO, *, selection_applied: bool = True,
) -> None:
    """Name the first difference the workflow found; every value is validated.

    Without `selection_applied` this command's selection could not be
    resolved on the current plan, so `current` carries no selection.
    """

    reviewed = mismatch.reviewed
    current = mismatch.current
    if mismatch.difference is CommitMismatch.LEDGER_INSTANCE:
        text = (
            "No ledger existed when this plan was reviewed, and one exists now, "
            "so it cannot run."
            if reviewed.ledger_instance_id is None
            else "The ledger is not the one this plan was made against (it was "
            "restored or reset, or another database was given), so it cannot run."
        )
    elif mismatch.difference is CommitMismatch.PLAN_FINGERPRINT:
        text = (
            "The plan changed since it was reviewed, or its roots were typed "
            "differently or its plan options were not given the same way "
            f"(reviewed {reviewed.plan_fingerprint[:12]}, now "
            f"{current.plan_fingerprint[:12]})."
        )
    elif reviewed.selected_count != current.selected_count:
        text = (
            "The plan matches, but this command selects "
            f"{current.selected_count:,} operation(s) and you reviewed "
            f"{reviewed.selected_count:,}."
        )
    else:
        text = (
            "The plan matches, and this command selects the same number of "
            f"operations ({current.selected_count:,}), but a different set."
        )
    _record("commit", {
        "outcome": "mismatch",
        "difference": mismatch.difference,
        "reviewed": _token_fields(reviewed),
        "current": _token_fields(current) | (
            {} if selection_applied
            else {"selection_digest": None, "selected_count": None}
        ),
    })
    _reason("commit-mismatch", mismatch.difference.value)
    print(f"Commit refused: {text}", file=errors)
    if mismatch.difference is CommitMismatch.SELECTION_DIGEST:
        print(
            "Give --commit the same --select-* and --exclude-* options, and the "
            "same id files, as the command that printed the token.",
            file=errors,
        )
    print(
        "Nothing was executed. Run the same sync command with --plan-only to "
        "review the current plan, then commit its token.",
        file=errors,
    )


def _run_verify_could_not_start(error: BaseException, errors: TextIO) -> int:
    print(f"Verify could not start: {_safe(error)}", file=errors)
    _reason("could-not-start")
    return EXIT_FAILED


def _render_run_scope_refusal(scope, errors: TextIO) -> None:
    """Say why the workflow's ``RunScope`` has no files, and the wider command."""

    run = _safe(scope.run_token)
    reason = scope.refusal
    if reason is RunScopeRefusal.UNKNOWN_RUN:
        text = (
            f"History has no run named {run}. Runs are listed by `namisync "
            "history`, with the same database options."
        )
    elif reason is RunScopeRefusal.NOT_A_SYNC:
        kind = _safe(scope.activity_kind)
        article = "an" if kind[:1] in set("aeiou") else "a"
        text = f"Run {run} is {article} {kind} run, not a sync, so it copied no files."
    elif reason is RunScopeRefusal.EARLIER_LEDGER:
        text = (
            f"Run {run} was recorded against an earlier ledger (it was restored "
            "or reset, or another database was given), so this ledger holds no "
            "evidence of its copies."
        )
    elif reason is RunScopeRefusal.PRUNED:
        text = f"Run {run}'s file details were pruned on {scope.pruned_at.astimezone().date()}."
    elif reason is RunScopeRefusal.UNFINISHED:
        text = (
            f"Run {run} has not finished, or it stopped before History or the "
            "ledger recorded its end, so History cannot say which files it copied."
        )
    elif reason is RunScopeRefusal.TARGET_UNRECORDED:
        text = (
            f"This ledger does not say which location run {run} wrote, so its "
            "copies cannot be found safely. The location may have been forgotten "
            "since."
        )
    elif reason is RunScopeRefusal.TOO_MANY_COPIES:
        text = (
            f"Run {run} copied {scope.history_copies:,} files, more than the "
            f"{scope.copy_limit:,} one verify can check; none were left out to fit."
        )
    else:
        so_far = "" if scope.history_finished else " so far"
        held = (
            f"History has {scope.history_copies:,} of this run's "
            f"{scope.run_copies:,} copies{so_far}"
            if scope.run_copies is not None
            else f"History has {scope.history_copies:,} of this run's copies"
            f"{so_far}, and the ledger did not record how many it made in all"
        )
        if not scope.history_finished:
            text = (
                f"History has not finished recording run {run}, though the "
                f"ledger has: {held}. If the run ended moments ago, try again "
                "shortly; if this persists, History's record of it is incomplete."
            )
        else:
            rest = (
                " Even so, a degraded audit cannot show that these are all of them."
                if scope.history_holds_every_copy
                else " Verifying only those would leave the rest unchecked."
            )
            text = (
                f"History's record of run {run} is incomplete (its audit was "
                f"degraded): {held}.{rest}"
            )
    print(f"Verify refused: {text}", file=errors)
    if scope.location_id is None:
        print(
            "Nothing was verified. To verify a whole location, run `namisync "
            "verify ROOT`.",
            file=errors,
        )
        if scope.target_root is not None:
            print(
                f"History recorded this run's target as {_safe(scope.target_root)}; "
                "check that the path still names that location before using it.",
                file=errors,
            )
    elif reason is RunScopeRefusal.TOO_MANY_COPIES:
        print(
            "Nothing was verified, and no single verify can check this run. "
            f"`namisync verify --location-id {scope.location_id} --path FILE` "
            "checks only the exact files named, each with its own --path, "
            f"up to {scope.copy_limit:,} per command.",
            file=errors,
        )
    else:
        print(
            "Nothing was verified. To verify the whole destination, run "
            f"`namisync verify --location-id {scope.location_id}`.",
            file=errors,
        )


def _render_result_summary(label: str, result, output: TextIO) -> None:
    category = classify_result(result)
    print(
        f"{label}: headline={category.headline}; "
        f"filesystem={category.filesystem}; integrity={category.integrity}; "
        f"ledger={category.recording}; audit={category.audit}; "
        f"disposition={category.disposition}; "
        f"canceled={str(category.canceled).lower()}; "
        f"bytes={result.bytes_done}/{result.bytes_total}",
        file=output,
    )


def _render_phases(result, output: TextIO, wording=str) -> None:
    for phase in result.phases:
        items_total = (
            "?"
            if phase.items_total is None
            else str(phase.items_total)
        )
        bytes_total = (
            "?"
            if phase.bytes_total is None
            else str(phase.bytes_total)
        )
        error = (
            "" if phase.error is None else f"; error={_safe(wording(phase.error))}"
        )
        print(
            f"Phase {phase.phase}: status={phase.status}; "
            f"items={phase.items_done}/{items_total}; "
            f"bytes={phase.bytes_done}/{bytes_total}{error}",
            file=output,
        )


def _render_result_warnings(result, errors: TextIO) -> None:
    if result.integrity == "mismatch":
        print(
            "Integrity mismatch: current bytes do not match retained evidence.",
            file=errors,
        )
    elif result.headline == "verification-incomplete":
        print(
            "Verification is incomplete; review the typed item and phase "
            "reasons before trusting the location.",
            file=errors,
        )
    # A replaced ledger opens; the error printed above says what to do about it.
    replaced = not result.recording_degraded_items and result.recording_issues and all(
        (issue.detail or "").startswith(_INTEGRITY_LEDGER_CHANGED)
        for issue in result.recording_issues
    )
    if result.recording == "degraded" and not replaced:
        print(
            "Ledger recording is degraded; fix the ledger path or access and "
            "rerun this command or activity to re-establish durable evidence.",
            file=errors,
        )
    if result.audit == "degraded":
        print(
            "History recording is degraded; check the history path or access "
            "before the next run.",
            file=errors,
        )


def _place_note(run) -> str:
    """What a location id alone does not say: the path a purge or forget recorded,
    or that a forget removed another run's location; else "".
    """

    location = run.subject_location
    if location is not None and location.state == "recorded" and location.location_id is not None:
        return f"  (recorded at {_safe(location.text)})"
    if location is None or location.state != "forgotten":
        return ""
    if location.text is None:
        return "  (forgotten)"
    return f"  (forgotten, was {_safe(location.text)})"


def _restored_database(run) -> tuple[str, str]:
    """A restore run's database, and when its backup was cut ("" when not recorded)."""

    role, _, cut_at = run.subject_id.partition("@")
    return role, cut_at


def _prune_note(run) -> str:
    if run.prune_stage is None:
        return ""
    what = "non-change details" if run.prune_stage == 1 else "all file details"
    return (
        f"  Pruned {what} on {run.pruned_at.astimezone().isoformat()}"
        f" (removed {run.removed_item_count:,} in all, still held {run.held_item_count:,})"
    )


def _history_headline(run) -> str:
    if run.activity_kind == "comparison" and run.filesystem_status == "completed" and any(
        phase.phase == "coverage" and phase.status == "incomplete" for phase in run.phases
    ):
        return "view published with unreadable entries"
    return run.headline


def _comparison_recording(run) -> str:
    if run.completion_status != "finalized":
        return "Inventory outcome unknown"
    phases = {phase.phase: phase.status for phase in run.phases}

    def side(name):
        status = phases.get(f"inventory-{name}")
        if status == "completed":
            return "recorded"
        if status == "incomplete" or run.disposition == "unrun":
            return "not recorded"
        return "unconfirmed"

    complete = run.filesystem_status == "completed" and phases.get("coverage") != "incomplete"
    outcome = "complete" if complete else "incomplete"
    return f"Comparison {outcome}. Inventory A {side('a')}, B {side('b')}"


def _adoption_recording(run) -> str:
    scope = f"{_safe(run.subject_id)}  {_safe(run.source_context)} -> {_safe(run.target_context)}"
    phase = next((p for p in run.phases if p.phase == "adoption"), None)
    if phase is None:
        return f"{scope}  adopted count unknown"
    return f"{scope}  adopted={phase.items_done} reviewed={phase.items_total}"


def _render_history_run(run, output: TextIO) -> None:
    print(f"Run: {run.run_token}", file=output)
    print(f"Activity: {run.activity_kind}", file=output)
    if note := _prune_note(run):
        print(note.strip(), file=output)
    if run.note is not None:
        print(f"Note: {_safe(run.note)}", file=output)
    if run.activity_kind == "comparison":
        print(f"A: {_safe(run.source_context)}", file=output)
        print(f"B: {_safe(run.target_context)}", file=output)
        print(_comparison_recording(run), file=output)
    elif run.activity_kind == "adoption":
        print(_adoption_recording(run), file=output)
    elif run.activity_kind == "restore":
        role, cut_at = _restored_database(run)
        print(f"Restored: {_safe(role)}", file=output)
        print(f"Backup: {_safe(run.source_context)}", file=output)
        if cut_at:
            print(f"Backup cut: {_safe(cut_at)}", file=output)
        if run.target_context is not None:
            print(f"Replaced database was kept at: {_safe(run.target_context)}", file=output)
    elif run.activity_kind == "prune":
        print(f"Prune: {_safe(run.source_context)}", file=output)
    elif run.activity_kind == "reset":
        print(f"Reset: {_safe(run.subject_id)}", file=output)
        print(f"Kept at: {_safe(run.source_context)}", file=output)
    elif run.subject_id is not None:
        print(
            f"Subject: {_safe(run.subject_kind)}={_safe(run.subject_id)}"
            f"{_place_note(run)}",
            file=output,
        )
    else:
        print(f"Source: {_safe(run.source_context)}", file=output)
        print(f"Target: {_safe(run.target_context)}", file=output)
    print(f"Created: {run.created_at.isoformat()}", file=output)
    print(
        "Started: "
        + ("not started" if run.started_at is None else run.started_at.isoformat()),
        file=output,
    )
    if run.completion_status == "incomplete":
        phase = "none" if run.current_phase is None else _safe(run.current_phase)
        print("Ended: incomplete", file=output)
        print(
            f"Result: incomplete; state={run.current_state}; phase={phase}; "
            f"committed-through={run.last_committed_seq}; items={run.item_count}",
            file=output,
        )
        if run.unfinished is not None:
            print(f"{run.activity_kind.capitalize()}: {_safe(run.unfinished.text)}", file=output)
    else:
        if run.ended_at is None:
            raise ValueError("finalized history is missing its end time")
        print(f"Ended: {run.ended_at.isoformat()}", file=output)
        print(
            f"Result: filesystem={run.filesystem_status}; "
            f"ledger={run.recording_status}; audit={run.audit_status}; "
            f"integrity={run.integrity_status}; headline={_history_headline(run)}; "
            f"disposition={run.disposition}; "
            f"canceled={str(run.canceled).lower()}; "
            f"bytes={run.bytes_done}/{run.bytes_total}",
            file=output,
        )
    print(
        f"Audit receipts: duplicates={run.duplicate_item_count}; "
        f"rejected={run.rejected_event_count}",
        file=output,
    )
    membership = _LEDGER_MEMBERSHIP[run.ledger_membership]
    if run.activity_kind == "reset" and run.ledger_membership == "unrecorded":
        membership = "not recorded (no ledger could be identified when this reset was recorded)"
    if run.activity_kind == "prune":
        membership = "not used"
    print(f"Ledger: {membership}", file=output)
    for phase in run.phases:
        items_total = (
            "?" if phase.items_total is None else str(phase.items_total)
        )
        bytes_total = (
            "?" if phase.bytes_total is None else str(phase.bytes_total)
        )
        error = "" if phase.error is None else f"; error={_safe(phase.error)}"
        print(
            f"Phase {phase.phase}: status={phase.status}; "
            f"items={phase.items_done}/{items_total}; "
            f"bytes={phase.bytes_done}/{bytes_total}{error}",
            file=output,
        )
    if run.error:
        print(f"Error: {_safe(run.error)}", file=output)


def _render_history_item(item, output: TextIO) -> None:
    explanation = item.reason
    if explanation is None and item.item_type == "integrity" and item.result == "error":
        explanation = item.detail
    reason = "" if explanation is None else f" ({_safe(explanation)})"
    print(
        f"  {item.phase}/{item.item_type}/{item.kind} "
        f"{_safe(item.path)}: {item.result}{reason}",
        file=output,
    )


def _render_terminal_error(
    label: str, record: SessionRecordView, errors: TextIO
) -> None:
    result = record.result
    if result is None:
        print(f"{label} ended without a typed result.", file=errors)
    elif result.error is None:
        print(f"{label} ended with {result.filesystem}.", file=errors)
    else:
        print(f"{label} failed: {_safe(result.error)}", file=errors)


def _exit_for_record(record: SessionRecordView) -> int:
    result = record.result
    _record("result", result)
    if result is None:
        return EXIT_FAILED
    category = classify_result(result)
    return {
        "success": EXIT_SUCCESS,
        "all-noop": EXIT_SUCCESS,
        "refused": EXIT_REFUSED,
        "failed": EXIT_FAILED,
        "canceled": EXIT_CANCELED,
        "partial": EXIT_PARTIAL,
        "degraded": EXIT_DEGRADED,
        "mismatch": EXIT_MISMATCH,
        "verification-incomplete": EXIT_VERIFICATION_INCOMPLETE,
    }.get(category.headline, EXIT_FAILED)


def _close_terminal(
    service: NamiSyncService,
    session_id: str,
    stderr: TextIO,
) -> None:
    try:
        record = service.get_session(session_id)
    except Exception as error:
        print(
            "Session cleanup check failed unexpectedly; final shutdown will "
            f"retry: {type(error).__name__}: {_safe(error)}",
            file=stderr,
        )
        return
    if record.result is None:
        return
    try:
        service.close_session(session_id)
    except TimeoutError as error:
        print(
            "The terminal result and history outcome are already settled; "
            "cleanup remains pending and final shutdown will retry: "
            f"{_safe(error)}",
            file=stderr,
        )
    except Exception as error:
        print(
            "The terminal result and history outcome are already settled, but "
            "session cleanup failed unexpectedly; "
            "final shutdown will continue best-effort cleanup: "
            f"{type(error).__name__}: {_safe(error)}",
            file=stderr,
        )


def _close_service(service: NamiSyncService, stderr: TextIO) -> None:
    try:
        shutdown = service.close()
    except Exception as error:
        print(
            "NamiSync final cleanup failed unexpectedly; the command result "
            f"remains unchanged: {type(error).__name__}: {_safe(error)}",
            file=stderr,
        )
        return
    if shutdown.complete:
        return
    unfinished = ", ".join(shutdown.unfinished) or "none reported"
    custody = "released" if shutdown.custody_released else "still held"
    print(
        "NamiSync final cleanup is incomplete; the command result remains "
        f"unchanged. Unfinished sessions: {unfinished}; custody: {custody}.",
        file=stderr,
    )


def _safe(value: object) -> str:
    if value is None:
        return "-"
    if _JSON.get() is not None:
        # The --json result escapes every character it carries exactly.
        return str(value)
    return _LAYOUT_CONTROL.sub(
        lambda match: "[[" if match[0] == "[" else f"[U+{ord(match[0]):04X}]",
        str(value),
    )


def _positive_limit(value: str) -> int:
    parsed = int(value)
    if not 1 <= parsed <= 256:
        raise argparse.ArgumentTypeError(
            "history limit must be between 1 and 256"
        )
    return parsed


def _page_limit(value: str) -> int:
    parsed = int(value)
    if not 1 <= parsed <= LISTING_MAX_LIMIT:
        raise argparse.ArgumentTypeError(
            f"the row limit must be between 1 and {LISTING_MAX_LIMIT:,}"
        )
    return parsed


def _since(value: str) -> datetime:
    """A date or time as aware UTC; one without an offset is local time."""

    try:
        parsed = datetime.fromisoformat(value)
        return parsed.astimezone(timezone.utc)
    except (ValueError, OverflowError, OSError) as error:
        raise argparse.ArgumentTypeError(
            "not a date or time such as 2026-12-01, 2026-12-01T09:30 or "
            "2026-12-01T09:30+01:00"
        ) from error


def _operation_id(value: str) -> str:
    if not is_operation_id(value):
        raise argparse.ArgumentTypeError(
            "not an operation id (32 lowercase hexadecimal digits, as the review "
            "lists it)"
        )
    return value


def _positive_id(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError(
            "location id must be an integer"
        ) from error
    if parsed < 1:
        raise argparse.ArgumentTypeError("location id must be positive")
    if parsed > _MAX_LOCATION_ID:
        raise argparse.ArgumentTypeError("location id is larger than any the ledger records")
    return parsed


# The ledger's id bound, the SafeInt maximum (2**53 - 1) core's scalars own.
_MAX_LOCATION_ID = (1 << 53) - 1


if __name__ == "__main__":
    raise SystemExit(main())
