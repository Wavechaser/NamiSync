"""Drift guard (M2-B16): path-identity decisions stay with ``core.place_identity``.

A drift guard, not acceptance. In the scopes below, a direct path spelling
comparison fails this test unless it is a counted allowlist entry with its
reason. What an AST can see, and all it sees:

- any call of a comparison primitive: ``commonpath``, ``normcase`` (also
  under an imported alias), ``is_relative_to``, ``relative_to``, ``samefile``,
  ``relpath``, ``realpath`` or ``fold_path_text``;
- ``.lower()``, ``.upper()``, ``.casefold()``, ``.startswith()`` or
  ``.endswith()`` called on a path-like expression;
- ``==``, ``!=``, ``in`` or ``not in`` with no string literal operand where
  any part of an operand is path-like.

Path-like means a ``Path``-family constructor; a ``.resolve()``,
``.absolute()``, ``os.fspath`` or ``os.path`` spelling call; a ``.parts``,
``.st_ino`` or ``.st_dev`` attribute; or a name or attribute ending in
``path`` or ``paths``, named ``main`` or ``other``, or whose last ``_`` word
is ``ledger``, ``history``, ``root``, ``rootdir``, ``dir``, ``directory``,
``folder``, ``db``, ``database``, ``file``, ``source`` or ``target``. A
nested comparison counts as a bool, not a path.

Still invisible: a comparison of neutrally named values (``a == b``), one
made through a helper outside the guarded scopes, and any module not listed
in ``GUARDED``; review owns those. ``Path.resolve`` alone is normalization
and is seen only inside a comparison.
"""

from __future__ import annotations

import ast
from collections import Counter
from pathlib import Path

import pytest


PROJECT_ROOT = Path(__file__).parents[2]

# Module -> None (the whole module) or the functions guarded in it.
GUARDED: dict[str, frozenset[str] | None] = {
    "namisync/db/connections.py": None,
    "namisync/workflows/database_pair.py": None,
    "namisync/workflows/database_maintenance.py": None,
    "namisync/workflows/runtime.py": None,
    "namisync/interfaces/cli.py": None,
    "namisync/interfaces/service.py": None,
    # The presets store (M2-B13a), whose mutex name is the folder's identity.
    "namisync/db/presets.py": None,
    # Surviving spelling sites, migrated later by recorded decision (M2_PLAN
    # M2-B16): guarded per function so a new comparison beside them is seen.
    "namisync/workflows/inventory.py": frozenset({"validate_location_candidate_pair"}),
    "namisync/workflows/sync.py": frozenset({"_validate_sync_paths"}),
    "namisync/modules/preflight.py": frozenset({"_paths_overlap"}),
    "namisync/db/maintenance.py": frozenset({"rotate_backups"}),
    "namisync/db/settings.py": frozenset({"SemanticSettingsStore.mutex_name"}),
}

_LATER_OVERLAP = "root-overlap check, migrated later with a recorded reason (M2-B16)"
_ROTATION = (
    "backup rotation's protected set: one folder's own listing against the "
    "database mains, migrated later (M2-B16)"
)
# (module, function, finding) -> (count, reason)
ALLOWED: dict[tuple[str, str, str], tuple[int, str]] = {
    ("namisync/workflows/database_pair.py", "_make_folders", "folder.parent != folder"): (
        1, "the walk's fixed point at a drive root, not a comparison of two places",
    ),
    ("namisync/db/connections.py", "is_unc_path", r"path.drive.startswith('\\\\')"): (
        1, "UNC syntax on a logical drive for WAL admission and SQLite URI encoding",
    ),
    ("namisync/workflows/runtime.py", "LocalWorkflowRuntime._validate_database_roots",
     "self.ledger_path == self.history_path"): (
        1, "existing spelling restriction before reservation in addition to "
           "the identity check at runtime construction",
    ),
    ("namisync/workflows/runtime.py", "LocalWorkflowRuntime.prepare_plan",
     "os.path.normcase(_binding_root(binding)) != os.path.normcase(path)"): (
        1, "a plan's own retained root binding against its request text; root "
           "authority owns root identity",
    ),
    ("namisync/workflows/runtime.py", "LocalWorkflowRuntime.prepare_plan",
     "os.path.normcase(_binding_root(binding))"): (1, "the same binding check"),
    ("namisync/workflows/runtime.py", "LocalWorkflowRuntime.prepare_plan",
     "os.path.normcase(path)"): (1, "the same binding check"),
    ("namisync/workflows/runtime.py", "_volume_relative_path",
     "os.path.relpath(path, mount)"): (
        1, "a root's path below the mount root authority observed for its volume; "
           "root authority owns root identity",
    ),
    ("namisync/workflows/runtime.py", "_location_filter.matches", "path.casefold()"): (
        1, "case-insensitive search of the recorded path for the Locations listing",
    ),
    ("namisync/workflows/runtime.py", "_location_filter.matches", "needle in path.casefold()"): (
        1, "a literal text query selects display rows only. Location actions still use reviewed ledger ids",
    ),
    ("namisync/workflows/runtime.py", "_history_location",
     "location_id not in ledger[1]"): (
        1, "an integer ledger id's membership in the read's location map, not a path",
    ),
    ("namisync/workflows/runtime.py", "_recorded_location_subject",
     "validate_relative_path(relative) != relative"): (
        1, "a recorded subject's text must already be its encoder's canonical form; "
           "display only, never a comparison of two places",
    ),
    # M2-B3a: forget's in-window task check. Two ledger location keys (the
    # ledger's own folded root-relative path key, as find_location matches it
    # in SQL, with the volume compared beside it), not two filesystem places;
    # it only refuses a forget, never authorizes anything.
    ("namisync/workflows/runtime.py", "_plan_uses_location",
     "fold_validated_path(relative) == path_key"): (
        1, "a retained plan root's ledger key against a ledger location's key",
    ),
    ("namisync/workflows/runtime.py", "_request_binds_location",
     "fold_validated_path(binding.volume_relative_path) == path_key"): (
        1, "a plan request binding's ledger key against a ledger location's key",
    ),
    ("namisync/workflows/database_maintenance.py", "listed_backup",
     "backup.path.name == name"): (
        1, "a file name against one folder listing's own names, never a comparison of "
           "two places; the listing's path is then used",
    ),
    ("namisync/interfaces/cli.py", "_run_maintenance",
     "ledger.resolve() == history.resolve()"): (
        1, "early wording for the plain same-path case; NamiSyncService then refuses "
           "every alias by identity before anything is opened",
    ),
    ("namisync/workflows/inventory.py", "validate_location_candidate_pair",
     "os.path.normcase(os.path.commonpath((source_key, target_key)))"): (1, _LATER_OVERLAP),
    ("namisync/workflows/inventory.py", "validate_location_candidate_pair",
     "os.path.commonpath((source_key, target_key))"): (1, _LATER_OVERLAP),
    ("namisync/workflows/sync.py", "_validate_sync_paths",
     "os.path.normcase(str(_physical_logical_root(source)))"): (1, _LATER_OVERLAP),
    ("namisync/workflows/sync.py", "_validate_sync_paths",
     "os.path.normcase(str(_physical_logical_root(target)))"): (1, _LATER_OVERLAP),
    ("namisync/workflows/sync.py", "_validate_sync_paths",
     "os.path.normcase(os.path.commonpath((source_key, target_key)))"): (1, _LATER_OVERLAP),
    ("namisync/workflows/sync.py", "_validate_sync_paths",
     "os.path.commonpath((source_key, target_key))"): (1, _LATER_OVERLAP),
    ("namisync/modules/preflight.py", "_paths_overlap",
     "os.path.normcase(os.path.abspath(first))"): (1, _LATER_OVERLAP),
    ("namisync/modules/preflight.py", "_paths_overlap",
     "os.path.normcase(os.path.abspath(second))"): (1, _LATER_OVERLAP),
    ("namisync/modules/preflight.py", "_paths_overlap",
     "os.path.normcase(os.path.commonpath((first_norm, second_norm)))"): (1, _LATER_OVERLAP),
    ("namisync/modules/preflight.py", "_paths_overlap",
     "os.path.commonpath((first_norm, second_norm))"): (1, _LATER_OVERLAP),
    ("namisync/db/maintenance.py", "rotate_backups",
     "os.path.normcase(validate_database_path(kept))"): (1, _ROTATION),
    ("namisync/db/maintenance.py", "rotate_backups",
     "os.path.normcase(resolved.parent / entry.name) in protected"): (1, _ROTATION),
    ("namisync/db/maintenance.py", "rotate_backups",
     "os.path.normcase(resolved.parent / entry.name)"): (1, _ROTATION),
    ("namisync/db/settings.py", "SemanticSettingsStore.mutex_name",
     "os.path.normcase(str(self.path))"): (
        1, "the settings mutex name, a lock name rather than a comparison of two "
           "places; migrated later (M2-B16)",
    ),
}

_PRIMITIVES = frozenset({
    "commonpath", "normcase", "is_relative_to", "relative_to", "samefile", "relpath",
    "realpath", "fold_path_text",
})
_CASE_METHODS = frozenset({"lower", "upper", "casefold", "startswith", "endswith"})
_PATH_CALLS = frozenset({
    "Path", "PurePath", "PureWindowsPath", "WindowsPath", "PurePosixPath", "PosixPath",
})
_PATH_METHODS = frozenset({
    "resolve", "absolute", "normcase", "abspath", "normpath", "realpath", "fspath",
})
_PATH_ATTRIBUTES = frozenset({"parts", "st_ino", "st_dev"})
_PATH_NAMES = frozenset({"main", "other"})
_PATH_TOKENS = frozenset({
    "ledger", "history", "root", "rootdir", "dir", "directory", "folder", "db",
    "database", "file", "source", "target",
})
_COMPARISONS = (ast.Eq, ast.NotEq, ast.In, ast.NotIn)


def _path_name(name: str) -> bool:
    name = name.lower().lstrip("_")
    return (
        name.endswith(("path", "paths")) or name in _PATH_NAMES
        or name.rsplit("_", 1)[-1] in _PATH_TOKENS
    )


def _looks_like_a_path(node: ast.AST) -> bool:
    if isinstance(node, ast.Call):
        function = node.func
        return (isinstance(function, ast.Name) and function.id in _PATH_CALLS) or (
            isinstance(function, ast.Attribute) and function.attr in _PATH_METHODS
        )
    if isinstance(node, ast.Attribute):
        return node.attr in _PATH_ATTRIBUTES or _path_name(node.attr)
    return isinstance(node, ast.Name) and _path_name(node.id)


def _holds_a_path(node: ast.AST) -> bool:
    """Whether a subtree holds a path-like value; a nested comparison is a bool."""

    if isinstance(node, ast.Compare):
        return False
    return _looks_like_a_path(node) or any(
        _holds_a_path(child) for child in ast.iter_child_nodes(node)
    )


def _primitive_aliases(tree: ast.AST) -> dict[str, str]:
    """Names a module imports a comparison primitive under, such as ``nc``."""

    aliases: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                if alias.name in _PRIMITIVES:
                    aliases[alias.asname or alias.name] = alias.name
    return aliases


class _Finder(ast.NodeVisitor):
    def __init__(self, functions: frozenset[str] | None, aliases: dict[str, str]) -> None:
        self.functions = functions
        self.aliases = aliases
        self.scope: list[str] = []
        self.found: Counter[tuple[str, str]] = Counter()

    def _nested(self, node: ast.AST) -> None:
        self.scope.append(node.name)  # type: ignore[attr-defined]
        self.generic_visit(node)
        self.scope.pop()

    visit_FunctionDef = visit_AsyncFunctionDef = visit_ClassDef = _nested

    def _guarded(self) -> str | None:
        qualname = ".".join(self.scope)
        if self.functions is None:
            return qualname
        for function in self.functions:
            if qualname == function or qualname.startswith(function + "."):
                return function
        return None

    def visit_Call(self, node: ast.Call) -> None:
        function = node.func
        if isinstance(function, ast.Attribute):
            name = function.attr
            case_method = name in _CASE_METHODS and _holds_a_path(function.value)
        else:
            name = function.id if isinstance(function, ast.Name) else None
            name = self.aliases.get(name, name)
            case_method = False
        scope = self._guarded()
        if scope is not None and (name in _PRIMITIVES or case_method):
            self.found[(scope, ast.unparse(node))] += 1
        self.generic_visit(node)

    def visit_Compare(self, node: ast.Compare) -> None:
        operands = (node.left, *node.comparators)
        scope = self._guarded()
        if (
            scope is not None
            and any(isinstance(op, _COMPARISONS) for op in node.ops)
            and not any(
                isinstance(operand, ast.Constant) and isinstance(operand.value, str)
                for operand in operands
            )
            and any(_holds_a_path(operand) for operand in operands)
        ):
            self.found[(scope, ast.unparse(node))] += 1
        self.generic_visit(node)

def spelling_comparisons(
    sources: dict[str, str] | None = None,
) -> Counter[tuple[str, str, str]]:
    found: Counter[tuple[str, str, str]] = Counter()
    for module, functions in GUARDED.items():
        source = (
            sources[module] if sources is not None and module in sources
            else (PROJECT_ROOT / module).read_text(encoding="utf-8")
        )
        tree = ast.parse(source)
        finder = _Finder(functions, _primitive_aliases(tree))
        finder.visit(tree)
        for (scope, text), count in finder.found.items():
            found[(module, scope, text)] += count
    return found


def test_guarded_scopes_compare_no_path_spellings_beyond_the_counted_allowlist() -> None:
    found = spelling_comparisons()
    allowed = Counter({key: count for key, (count, _) in ALLOWED.items()})
    unexpected = found - allowed
    stale = allowed - found
    assert not unexpected, (
        "Decide whether two paths name one file or place with "
        "namisync.core.place_identity, not by spelling: "
        + "; ".join(f"{m} {s}: {t} (x{n})" for (m, s, t), n in unexpected.items())
    )
    assert not stale, "allowlist entries no longer found: " + "; ".join(
        f"{m} {s}: {t}" for (m, s, t) in stale
    )
    assert sum(allowed.values()) == 29  # growing it is a reviewed decision


def test_every_guarded_function_still_exists() -> None:
    for module, functions in GUARDED.items():
        tree = ast.parse((PROJECT_ROOT / module).read_text(encoding="utf-8"))
        names: set[str] = set()

        def collect(node: ast.AST, prefix: str) -> None:
            for child in ast.iter_child_nodes(node):
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    qualname = f"{prefix}{child.name}"
                    names.add(qualname)
                    collect(child, qualname + ".")

        collect(tree, "")
        assert functions is None or functions <= names, (module, functions - names)


@pytest.mark.parametrize(("module", "addition"), [
    ("namisync/workflows/database_pair.py",
     "\ndef _probe(ledger, history):\n    return ledger == history\n"),
    ("namisync/interfaces/cli.py",
     "\ndef _probe(a, b):\n    import os\n    return os.path.commonpath((a, b))\n"),
    ("namisync/db/settings.py",
     "\nclass SemanticSettingsStore:\n    def mutex_name(self):\n"
     "        return self.path.resolve() == self.other\n"),
    ("namisync/interfaces/service.py",
     "\ndef _probe(ledger, history):\n    return str(ledger).casefold() == str(history).casefold()\n"),
    ("namisync/db/connections.py",
     "\nfrom os.path import normcase as nc\ndef _probe(a, b):\n    return nc(a) == nc(b)\n"),
    ("namisync/workflows/database_maintenance.py",
     "\ndef _probe(a, b):\n    import os\n    return os.stat(a).st_ino == os.stat(b).st_ino\n"),
])
def test_one_added_spelling_comparison_fails_the_guard(module: str, addition: str) -> None:
    source = (PROJECT_ROOT / module).read_text(encoding="utf-8") + addition
    found = spelling_comparisons({module: source})
    allowed = Counter({key: count for key, (count, _) in ALLOWED.items()})
    assert found - allowed
