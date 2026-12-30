"""Drift guard (M2-B17): typed errors reach the command line through one table.

A drift guard, not acceptance; the witnesses are in ``test_cli_typed_errors.py``.
What it checks, by AST:

- the public exception classes defined in ``namisync/core``, ``db``,
  ``workflows``, ``dispatcher`` and ``namisync/interfaces/service.py`` (each
  top-level class whose bases lead, by name, to a builtin or ``sqlite3``
  exception) are exactly ``cli_errors.TABLE``'s keys, and each imports;
- in ``namisync/interfaces/cli*.py``, a handler naming one of those classes is
  in a function its ``Site`` entry names, and a handler naming any other class
  (a builtin, ``sqlite3``, a bare ``except``) begins with ``_typed_end`` or is
  a counted entry of ``ALLOWED`` with its reason;
- a ``try`` with such a handler makes, on any one path through its body, no
  service effect beside another service call (``PHASE_ALLOWED`` counts any
  exception). A service call is ``service.X(...)``, ``NamiSyncService(...)`` or
  a helper given ``service``; one not listed in ``READS`` counts as an effect;
- a handler whose ``_typed_end`` is given a ``nothing=`` sentence (anything
  but the constant ``None``) sits in a ``try`` whose every service call is in
  ``READS`` or ``NO_WRITE``, so "Nothing was changed." never follows a write;
- no ``_typed_end`` result is dropped (a bare expression statement).

What it cannot catch: whether an entry is true (that a class is unreachable,
that a row's effect holds for every raiser, that a ``Site`` renders it
truthfully, that a ``READS`` or ``NO_WRITE`` call writes nothing); a builtin
raised with a typed meaning; a typed error caught or converted before it
reaches a handler, or caught outside a module named ``cli*.py``; classes
nested in another class, under ``modules/``, or whose base is an aliased
``sqlite3`` name (``from sqlite3 import Error as E``); and a service held or
called under a name other than ``service`` (an alias, an attribute, a helper
that takes it by another name).
"""

from __future__ import annotations

import ast
import builtins
import importlib
from collections import Counter
from pathlib import Path

import pytest

from namisync.core.scalars import MAX_POPULATION_ROWS
from namisync.interfaces import cli
from namisync.interfaces.cli_errors import TABLE, Effect, Row, Site, Unreachable


PROJECT_ROOT = Path(__file__).parents[2]
_LAYERS = ("core", "db", "workflows", "dispatcher")
_SERVICE = "namisync/interfaces/service.py"
_BASES = frozenset(
    name for name in dir(builtins)
    if isinstance(getattr(builtins, name), type)
    and issubclass(getattr(builtins, name), BaseException)
) | frozenset({
    "sqlite3.Error", "sqlite3.DatabaseError", "sqlite3.OperationalError",
    "sqlite3.IntegrityError",
})

_CLEANUP = "best-effort cleanup or detail after the result is known; never decides the exit"
_ARGUMENTS = "checks the command's own arguments or files before any service call"
# (function, handler types) -> (count, reason)
ALLOWED: dict[tuple[str, str], tuple[int, str]] = {
    ("_JsonReport.result_line", "ValueError"): (1, "the --json writer's own text refusal"),
    ("_JsonReport.event", "(TypeError, ValueError)"): (1, "the --json writer's own event refusal"),
    ("_encodable", "UnicodeEncodeError"): (2, "output encoding of text already chosen"),
    ("_main", "SystemExit"): (1, "the parser's usage and help exits"),
    ("_confirmed", "(OSError, ValueError)"): (1, "only reading the user's confirmation, before consent"),
    ("_run_sync", "ValueError"): (1, _ARGUMENTS),
    ("_run_sync", "KeyboardInterrupt"): (1, "only the Execute prompt, before consent"),
    ("_run_sync", "(OSError, ValueError)"): (1, "writing the operations file, no service call"),
    ("_selection_request", "ValueError"): (1, _ARGUMENTS),
    ("_read_op_file", "OSError"): (1, _ARGUMENTS),
    ("_read_op_file", "UnicodeDecodeError"): (1, _ARGUMENTS),
    ("_run_location_workflow", "ValueError"): (1, _ARGUMENTS),
    ("_run_location_workflow", "KeyError"): (
        1, "inventory details are optional for rendering; a run with none has none",
    ),
    ("_wait_for_result", "KeyboardInterrupt"): (
        1, "the first Ctrl+C in the wait is a cooperative cancel request, not an end",
    ),
    ("_terminal_items", "Exception"): (1, _CLEANUP),
    ("_is_file", "(OSError, ValueError)"): (1, _ARGUMENTS),
    ("_write_operations_file", "BaseException"): (1, "removes its temporary, then re-raises"),
    ("_write_operations_file", "OSError"): (1, "removes its temporary, then re-raises"),
    ("_close_terminal", "Exception"): (2, _CLEANUP),
    ("_close_terminal", "TimeoutError"): (1, _CLEANUP),
    ("_close_service", "Exception"): (1, _CLEANUP),
    ("_positive_id", "ValueError"): (1, _ARGUMENTS),
    # M2-B12e: history --since's parser type; datetime's own errors, no service call.
    ("_since", "(ValueError, OverflowError, OSError)"): (1, _ARGUMENTS),
    ("_change_missing_visibility", "(Exception, KeyboardInterrupt)"): (
        1, "an unconfirmed visibility commit directs the user to check the rows",
    ),
    ("_run_location_maintenance", "KeyboardInterrupt"): (1, "an interrupt in the commit; says how to find out"),
    ("_run_maintenance", "KeyboardInterrupt"): (
        1, "an interrupt in a restore; says the databases may have changed",
    ),
}
# (function, try body first line text) -> (count, reason); growing it is a reviewed decision.
PHASE_ALLOWED: dict[tuple[str, str], tuple[int, str]] = {}

READS = frozenset({
    "validate_database_contracts", "database_placement_admitted",
    "validate_plan_output_path", "validate_database_paths", "check_databases",
    "get_plan_review", "preview_selection", "issue_commit_token",
    "get_execution_details", "get_inventory_details_with_instance", "list_inventory",
    "mapping_ids_for_location", "list_history", "get_history_summary",
    "get_history_items", "get_session", "observe", "wait", "unsubscribe",
    # M2-B12e's ledger and settings readers.
    "read_setup_options", "read_settings", "remembered_locations", "list_inventory_page",
    "missing_row_scope", "list_history_page",
    "read_ledger_instance", "require_ledger_instance",
    # M2-B3a's location listing and per-location counts.
    "list_locations", "read_location_counts",
    # M2-B3a's forget and purge reviews: one read snapshot of the ledger and History's claim.
    "review_forget", "review_purge", "review_prune", "ledger_contract_state",
    # _wait_for_result's one control call is cancel on the first Ctrl+C.
    "_wait_for_result", "_terminal_items", "_render_inventory",
})
# Calls that write nothing before any error they raise, checked at their source.
NO_WRITE: dict[str, str] = {
    "NamiSyncService": "checks the database paths and builds the runtime; opens and makes no file",
    "start_plan": (
        "prepare_plan validates and classifies the pair; once the dispatcher "
        "admits the session only the command-id receipt, which the CLI never "
        "uses, can raise"
    ),
    **{
        name: (
            "as start_plan, except that prepare's last step, ensure_database_pair, "
            "creates a fresh pair; after it admission raises no NOTHING row "
            "(SessionAdmissionRefused is a Site; audit factory errors degrade the "
            "audit). start_execution's commit_plan builds its request in memory"
        )
        for name in (
            "start_execution", "start_inventory", "start_baseline",
            "start_verify", "start_rebaseline", "start_run_verify",
        )
    },
}


def discover_error_classes(sources: dict[str, str] | None = None) -> dict[str, str]:
    """Qualified name -> defining file of each public exception class, by AST."""

    files = sorted(
        path.relative_to(PROJECT_ROOT).as_posix()
        for layer in _LAYERS
        for path in (PROJECT_ROOT / "namisync" / layer).rglob("*.py")
    ) + [_SERVICE]
    for extra in sources or {}:
        if extra not in files:
            files.append(extra)
    classes: dict[tuple[str, str], list[str]] = {}
    for file in files:
        text = (
            sources[file] if sources is not None and file in sources
            else (PROJECT_ROOT / file).read_text(encoding="utf-8")
        )
        for node in ast.parse(text).body:
            if isinstance(node, ast.ClassDef):
                classes[(file, node.name)] = [ast.unparse(base) for base in node.bases]
    errors: set[tuple[str, str]] = set()
    names: set[str] = set()
    changed = True
    while changed:
        changed = False
        for key, bases in classes.items():
            if key not in errors and any(
                base in _BASES or base.rsplit(".", 1)[-1] in names for base in bases
            ):
                errors.add(key)
                names.add(key[1])
                changed = True
    return {
        file.removesuffix(".py").replace("/", ".") + "." + name: file
        for file, name in errors
        if not name.startswith("_")
    }


def _short_names(classes: dict[str, str]) -> dict[str, str]:
    return {key.rsplit(".", 1)[-1]: key for key in classes}


def _cli_sources(sources: dict[str, str] | None = None) -> dict[str, str]:
    found = {
        path.relative_to(PROJECT_ROOT).as_posix(): path.read_text(encoding="utf-8")
        for path in (PROJECT_ROOT / "namisync" / "interfaces").glob("cli*.py")
    }
    return {**found, **(sources or {})}


def _handler_types(handler: ast.ExceptHandler) -> list[str]:
    if handler.type is None:
        return ["BaseException"]
    nodes = handler.type.elts if isinstance(handler.type, ast.Tuple) else [handler.type]
    return [ast.unparse(node).rsplit(".", 1)[-1] for node in nodes]


def _delegates(handler: ast.ExceptHandler) -> bool:
    first = handler.body[0]
    return any(
        isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
        and node.func.id == "_typed_end"
        for node in ast.walk(first)
    )


def _calls(node: ast.AST) -> list[str]:
    """Service calls in a subtree, not entering nested functions."""

    found: list[str] = []
    if isinstance(node, ast.Call):
        function = node.func
        if (
            isinstance(function, ast.Attribute) and isinstance(function.value, ast.Name)
            and function.value.id == "service"
        ):
            found.append(function.attr)
        elif isinstance(function, ast.Name) and (
            function.id == "NamiSyncService"
            or any(
                isinstance(argument, ast.Name) and argument.id == "service"
                for argument in (*node.args, *(keyword.value for keyword in node.keywords))
            )
        ):
            found.append(function.id)
    for child in ast.iter_child_nodes(node):
        if not isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            found.extend(_calls(child))
    return found


def _paths(statements: list[ast.stmt]) -> list[list[str]]:
    """The service calls along each path, branching on ``if``; a return ends one."""

    results: list[list[str]] = [[]]
    for index, statement in enumerate(statements):
        if isinstance(statement, ast.If):
            test = _calls(statement.test)
            body = _paths(statement.body)
            if statement.body and isinstance(statement.body[-1], (ast.Return, ast.Raise)):
                rest = _paths(statement.orelse + statements[index + 1:])
                return [head + test + tail for head in results for tail in body + rest]
            orelse = _paths(statement.orelse)
            results = [head + test + tail for head in results for tail in body + orelse]
            continue
        calls = _calls(statement)
        results = [head + calls for head in results]
        if isinstance(statement, (ast.Return, ast.Raise)):
            break
    return results


def _typed_end_calls(node: ast.AST) -> list[ast.Call]:
    return [
        child for child in ast.walk(node)
        if isinstance(child, ast.Call) and isinstance(child.func, ast.Name)
        and child.func.id == "_typed_end"
    ]


def _claims_nothing(call: ast.Call) -> bool:
    """Whether the call may print a "nothing was changed" sentence."""

    for keyword in call.keywords:
        if keyword.arg == "nothing":
            return not (isinstance(keyword.value, ast.Constant) and keyword.value.value is None)
    return True  # a missing keyword is a TypeError, not a claim; flag it anyway


class _Scan(ast.NodeVisitor):
    def __init__(self, short: dict[str, str]) -> None:
        self.short = short
        self.scope: list[str] = []
        self.handlers: list[tuple[str, list[str], bool]] = []
        self.phases: Counter[tuple[str, str]] = Counter()
        self.problems: list[str] = []

    def _nested(self, node: ast.AST) -> None:
        self.scope.append(node.name)  # type: ignore[attr-defined]
        self.generic_visit(node)
        self.scope.pop()

    visit_FunctionDef = visit_AsyncFunctionDef = visit_ClassDef = _nested

    def visit_Expr(self, node: ast.Expr) -> None:
        if _typed_end_calls(node.value) and isinstance(node.value, ast.Call):
            self.problems.append(
                f"{'.'.join(self.scope)}: _typed_end's result is dropped at line {node.lineno}"
            )
        self.generic_visit(node)

    def visit_Try(self, node: ast.Try) -> None:
        function = ".".join(self.scope)
        broad = False
        body_calls = [call for statement in node.body for call in _calls(statement)]
        writes = sorted({call for call in body_calls if call not in READS and call not in NO_WRITE})
        for handler in node.handlers:
            types = _handler_types(handler)
            self.handlers.append((function, types, _delegates(handler)))
            broad = broad or any(name not in self.short for name in types)
            if writes and any(_claims_nothing(call) for call in _typed_end_calls(handler)):
                self.problems.append(
                    f"{function} line {handler.lineno}: a nothing= sentence after "
                    f"{', '.join(writes)}, which may write"
                )
        if broad and any(
            len(path) > 1 and any(call not in READS for call in path)
            for path in _paths(node.body)
        ):
            self.phases[(function, ast.unparse(node.body[0]).splitlines()[0])] += 1
        self.generic_visit(node)

    visit_TryStar = visit_Try


def scan_handlers(sources: dict[str, str] | None = None, classes: dict[str, str] | None = None):
    """(problems, unallowed broad handlers, phase spans) over cli*.py."""

    short = _short_names(classes if classes is not None else discover_error_classes())
    problems: list[str] = []
    broad: Counter[tuple[str, str]] = Counter()
    phases: Counter[tuple[str, str]] = Counter()
    for file, text in sorted(_cli_sources(sources).items()):
        scan = _Scan(short)
        scan.visit(ast.parse(text))
        phases.update(scan.phases)
        problems.extend(f"{file} {problem}" for problem in scan.problems)
        for function, types, delegates in scan.handlers:
            named = [name for name in types if name in short]
            for name in named:
                entry = TABLE.get(short[name])
                top = function.split(".", 1)[0]
                if not isinstance(entry, Site) or top not in entry.functions:
                    problems.append(f"{file} {function}: except {name} is outside its Site")
            if len(named) < len(types) and not delegates:
                text_types = types[0] if len(types) == 1 else f"({', '.join(types)})"
                broad[(function, text_types)] += 1
    return problems, broad, phases


def _counted(table: dict[tuple[str, str], tuple[int, str]]) -> Counter[tuple[str, str]]:
    return Counter({key: count for key, (count, _) in table.items()})


def test_every_public_error_class_has_exactly_one_entry() -> None:
    discovered = discover_error_classes()
    assert set(discovered) == set(TABLE), (
        f"missing from cli_errors.TABLE: {sorted(set(discovered) - set(TABLE))}; "
        f"no such class: {sorted(set(TABLE) - set(discovered))}"
    )
    for key in TABLE:
        module, name = key.rsplit(".", 1)
        error_class = getattr(importlib.import_module(module), name)
        assert issubclass(error_class, BaseException), key
        assert f"{error_class.__module__}.{error_class.__qualname__}" == key


def test_entries_keep_the_exit_table_and_name_real_sites() -> None:
    functions = {
        node.name for node in ast.parse(Path(cli.__file__).read_text(encoding="utf-8")).body
        if isinstance(node, ast.FunctionDef)
    }
    exits = {cli.EXIT_USAGE, cli.EXIT_REFUSED, cli.EXIT_FAILED}
    for key, entry in TABLE.items():
        if isinstance(entry, Row):
            assert entry.exit in exits, key
            # Exit 3 says nothing was changed, so only a row that changes nothing has it.
            assert entry.exit != cli.EXIT_REFUSED or entry.effect is Effect.NOTHING, key
        elif isinstance(entry, Site):
            assert entry.functions and set(entry.functions) <= functions, key
        else:
            assert isinstance(entry, Unreachable) and entry.why, key
    limit = TABLE["namisync.db.repositories.InventoryPopulationLimitError"]
    assert isinstance(limit, Row) and f"{MAX_POPULATION_ROWS:,}" in limit.guidance


def test_broad_handlers_ask_the_table_and_named_ones_stay_in_their_sites() -> None:
    problems, broad, phases = scan_handlers()
    assert not problems, problems
    allowed = _counted(ALLOWED)
    assert not broad - allowed, (
        "begin these handlers with _typed_end, or allow them with a reason: "
        + "; ".join(f"{f} except {t} (x{n})" for (f, t), n in (broad - allowed).items())
    )
    assert not allowed - broad, f"allowlist entries no longer found: {allowed - broad}"
    assert sum(allowed.values()) == 28  # growing it is a reviewed decision
    assert phases == _counted(PHASE_ALLOWED), (
        "a try with a broad handler covers one service effect and nothing else: "
        + "; ".join(f"{f}: {t} (x{n})" for (f, t), n in phases.items())
    )


def test_the_table_counts() -> None:
    kinds = Counter(type(entry).__name__ for entry in TABLE.values())
    # M2-B3a added three Sites: ForgetRefused and PurgeRefused, each raised by one
    # command, and RememberedLocationGone, raised only at a location's start.
    # M2-B3b added an Unreachable: RememberedLocationReplaced, for a choice only
    # the desktop remembers.
    # M2-B3c adds PruneRefused at the prune-history command, and the row of
    # DatabaseMissingError.
    # M2-B11 adds an Unreachable: HistoryNoteInvalid, since no command saves a note.
    # M2-B22 makes RememberedLocationReplaced a Site: verify --run and the
    # missing-row changes name the ledger they read their ids from.
    # M2-C1 adds three Unreachable errors owned by desktop recovery.
    # M2-C7 adds ResumeBlocked for desktop continuation readiness.
    # Only desktop folder slots can raise LiteralLocationChanged.
    # D4 adds LedgerChanged for the desktop-only adoption review and write.
    # D6 adds StorageLocationUnavailable for the desktop-only Storage scan.
    # D10 adds ComparisonLocationUnavailable for desktop comparisons.
    # O11 adds the planning settings read failure row.
    # O21 distinguishes a rollback journal from an access failure.
    # O23 puts the desktop-only Setup refusal on the service.
    # VisibilityWriteFailed is specific to missing acknowledge and restore.
    assert kinds == {"Row": 28, "Site": 17, "Unreachable": 38}
    # The design is wrong once rendered-by-one-command entries outnumber rows.
    assert kinds["Site"] < kinds["Row"]


# --- mutation self-tests: each change must fail the guard -----------------------


def test_an_appended_error_class_fails_the_guard() -> None:
    module = "namisync/db/settings.py"
    source = (PROJECT_ROOT / module).read_text(encoding="utf-8")
    discovered = discover_error_classes(
        {module: source + "\n\nclass PresetsRefused(SettingsFormatError):\n    pass\n"}
    )
    assert set(discovered) != set(TABLE)
    assert "namisync.db.settings.PresetsRefused" in discovered


@pytest.mark.parametrize("addition", [
    "\ndef _probe(service):\n    try:\n        service.list_history()\n"
    "    except ValueError:\n        return 2\n",
    "\ndef _probe(service):\n    try:\n        service.list_history()\n"
    "    except:\n        return 2\n",
])
def test_an_appended_broad_handler_fails_the_guard(addition: str) -> None:
    module = "namisync/interfaces/cli.py"
    source = (PROJECT_ROOT / module).read_text(encoding="utf-8") + addition
    _problems, broad, _phases = scan_handlers({module: source})
    assert broad - _counted(ALLOWED)


def test_a_named_handler_outside_its_site_fails_the_guard() -> None:
    module = "namisync/interfaces/cli.py"
    source = (PROJECT_ROOT / module).read_text(encoding="utf-8") + (
        "\ndef _probe(service):\n    try:\n        service.list_history()\n"
        "    except CommitTokenError:\n        return 2\n"
    )
    problems, _broad, _phases = scan_handlers({module: source})
    assert problems


def test_a_try_over_an_effect_and_another_call_fails_the_guard() -> None:
    module = "namisync/interfaces/cli.py"
    source = (PROJECT_ROOT / module).read_text(encoding="utf-8") + (
        "\ndef _probe(service, stderr):\n    try:\n"
        "        session = service.start_plan('a', 'b')\n"
        "        service.wait(session.session_id)\n"
        "    except Exception as error:\n"
        "        return _typed_end(error, stderr, nothing=None)\n"
    )
    _problems, _broad, phases = scan_handlers({module: source})
    assert phases - _counted(PHASE_ALLOWED)


@pytest.mark.parametrize("body", [
    "        service.backup_databases()\n",
    "        for role in ('ledger', 'history'):\n"
    "            service.restore_database(role, 'backup.db')\n",
], ids=["one-write", "write-in-a-loop"])
def test_a_nothing_sentence_after_a_write_fails_the_guard(body: str) -> None:
    module = "namisync/interfaces/cli.py"
    source = (PROJECT_ROOT / module).read_text(encoding="utf-8") + (
        "\ndef _probe(service, stderr):\n    try:\n" + body
        + "    except Exception as error:\n"
        "        if (code := _typed_end(error, stderr, nothing='Nothing was changed.')) is not None:\n"
        "            return code\n"
        "        raise\n"
    )
    problems, _broad, _phases = scan_handlers({module: source})
    assert any("nothing= sentence after" in problem for problem in problems), problems


def test_a_dropped_typed_end_result_fails_the_guard() -> None:
    module = "namisync/interfaces/cli.py"
    source = (PROJECT_ROOT / module).read_text(encoding="utf-8") + (
        "\ndef _probe(service, stderr):\n    try:\n        service.list_history()\n"
        "    except Exception as error:\n"
        "        _typed_end(error, stderr, nothing=None)\n"
        "        raise\n"
    )
    problems, _broad, _phases = scan_handlers({module: source})
    assert any("result is dropped" in problem for problem in problems), problems
