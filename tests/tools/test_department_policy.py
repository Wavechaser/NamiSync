from __future__ import annotations

import ast
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from _departments import (
    DEPARTMENTS,
    PROJECT_ROOT,
    DepartmentManifestError,
    discover_test_modules,
    modules_for_departments,
    repository_module_path,
    requested_departments,
    validate_department_manifest,
)


def _test_module(project_root: Path, relative: str) -> None:
    path = project_root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("def test_placeholder(): pass\n", encoding="utf-8")


def _collected_module_names(modules: frozenset[str]) -> frozenset[str]:
    names: set[str] = set()
    for module in modules:
        parts = Path(module).with_suffix("").parts
        names.add(".".join(parts))
        names.add(".".join(parts[1:]))
        names.add(parts[-1])
    return frozenset(names)


def _imported_collected_modules(
    source: str,
    collected_names: frozenset[str],
) -> tuple[tuple[int, str], ...]:
    found: set[tuple[int, str]] = set()
    for node in ast.walk(ast.parse(source)):
        candidates: list[str] = []
        if isinstance(node, ast.Import):
            candidates.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.module is not None:
                candidates.append(node.module)
                candidates.extend(
                    f"{node.module}.{alias.name}" for alias in node.names
                )
            else:
                candidates.extend(alias.name for alias in node.names)
        found.update(
            (node.lineno, candidate)
            for candidate in candidates
            if candidate in collected_names
        )
    return tuple(sorted(found))


def _test_tree_import_offenders(project_root: Path) -> tuple[str, ...]:
    collected_names = _collected_module_names(
        discover_test_modules(project_root)
    )
    return tuple(
        f"{path.relative_to(project_root).as_posix()}:{line}: {target}"
        for path in sorted((project_root / "tests").rglob("*.py"))
        if path.is_file()
        for line, target in _imported_collected_modules(
            path.read_text(encoding="utf-8"),
            collected_names,
        )
    )


def test_department_manifest_owns_every_test_module_exactly_once() -> None:
    ownership = validate_department_manifest()

    assert frozenset(ownership) == discover_test_modules()
    assert frozenset(ownership.values()) == frozenset(DEPARTMENTS)


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("import test_owned\n", ("test_owned",)),
        ("from test_owned import helper\n", ("test_owned",)),
        (
            "from tests.area.test_owned import helper\n",
            ("tests.area.test_owned",),
        ),
        (
            "from tests.area import test_owned\n",
            ("tests.area.test_owned",),
        ),
        (
            "def load():\n    from . import test_owned\n",
            ("test_owned",),
        ),
        ("from _test_support import helper\n", ()),
        ("from package.test_helpers import helper\n", ()),
        ("note = 'import test_owned'\n", ()),
    ],
)
def test_collected_import_guard_recognizes_import_forms_without_false_positives(
    source: str,
    expected: tuple[str, ...],
) -> None:
    collected_names = _collected_module_names(
        frozenset({"tests/area/test_owned.py"})
    )

    imported = _imported_collected_modules(source, collected_names)

    assert tuple(target for _, target in imported) == expected


def test_test_tree_python_modules_do_not_import_collected_test_modules() -> None:
    assert _test_tree_import_offenders(PROJECT_ROOT) == ()


def test_collected_import_guard_scans_noncollected_support_modules(
    tmp_path: Path,
) -> None:
    _test_module(tmp_path, "tests/test_owned.py")
    support = tmp_path / "tests" / "_support.py"
    support.write_text("from test_owned import helper\n", encoding="utf-8")

    assert _test_tree_import_offenders(tmp_path) == (
        "tests/_support.py:1: test_owned",
    )


def _support_import_spellings(
    project_root: Path,
) -> dict[str, frozenset[str]]:
    """Map each imported support file to every module name that imports it."""

    with (project_root / "pyproject.toml").open("rb") as config:
        roots = tomllib.load(config)["tool"]["pytest"]["ini_options"]["pythonpath"]
    collected = discover_test_modules(project_root)
    bases = (project_root, *(project_root / root for root in roots))
    support = {
        path: path.resolve() for path in (project_root / "tests").rglob("*.py")
        if path.relative_to(project_root).as_posix() not in collected
    }
    spellings: dict[Path, set[str]] = {}
    for path in (project_root / "tests").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                names.append(node.module)
                names.extend(f"{node.module}.{alias.name}" for alias in node.names)
            for name in names:
                relative = Path(*name.split(".")).with_suffix(".py")
                for base in bases:
                    target = support.get(base / relative)
                    if target is not None:
                        spellings.setdefault(target, set()).add(name)
    root = project_root.resolve()
    return {
        target.relative_to(root).as_posix(): frozenset(names)
        for target, names in spellings.items()
    }


def test_each_support_module_has_one_import_spelling() -> None:
    mixed = {
        path: sorted(names)
        for path, names in _support_import_spellings(PROJECT_ROOT).items()
        if len(names) > 1
    }

    assert mixed == {}


def test_support_import_spellings_detect_a_second_module_identity(
    tmp_path: Path,
) -> None:
    shutil.copyfile(PROJECT_ROOT / "pyproject.toml", tmp_path / "pyproject.toml")
    _test_module(tmp_path, "tests/core/test_first.py")
    (tmp_path / "tests" / "_shared.py").write_text("VALUE = 1\n", encoding="utf-8")
    (tmp_path / "tests" / "core" / "test_first.py").write_text(
        "from _shared import VALUE\n", encoding="utf-8",
    )
    (tmp_path / "tests" / "core" / "test_second.py").write_text(
        "from tests._shared import VALUE\n", encoding="utf-8",
    )

    assert _support_import_spellings(tmp_path) == {
        "tests/_shared.py": frozenset({"_shared", "tests._shared"}),
    }


def test_department_manifest_discovers_new_modules_by_department_path(
    tmp_path: Path,
) -> None:
    _test_module(tmp_path, "tests/core/test_owned.py")
    _test_module(tmp_path, "tests/interfaces/web/test_nested.py")

    assert validate_department_manifest(tmp_path) == {
        "tests/core/test_owned.py": "core",
        "tests/interfaces/web/test_nested.py": "interfaces",
    }


@pytest.mark.parametrize(
    ("selected", "expected"),
    [
        ((), ("core", "workflows")),
        (("core",), ("core",)),
        (("workflows",), ("workflows",)),
        (("core", "workflows"), ("core", "workflows")),
    ],
)
@pytest.mark.parametrize("clear_addopts", (False, True))
def test_same_named_modules_collect_and_route_independently(
    tmp_path: Path, selected: tuple[str, ...], expected: tuple[str, ...],
    clear_addopts: bool,
) -> None:
    tests_root = tmp_path / "tests"
    tests_root.mkdir()
    for relative in (
        "pyproject.toml", "conftest.py", "tests/conftest.py",
        "tests/_departments.py", "tests/_live_data_guard.py", "tests/_wheel_identity.py",
    ):
        shutil.copyfile(PROJECT_ROOT / relative, tmp_path / relative)
    for department in ("core", "workflows"):
        _test_module(tmp_path, f"tests/{department}/test_same_name.py")

    completed = subprocess.run(
        [
            sys.executable, "-m", "pytest", "-v", "--tb=short",
            *(("-o", "addopts=") if clear_addopts else ()),
            *(argument for department in selected for argument in ("--dept", department)),
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=30,
    )

    assert completed.returncode == 0, completed.stdout + completed.stderr
    for department in ("core", "workflows"):
        node = f"tests/{department}/test_same_name.py::test_placeholder PASSED"
        assert (node in completed.stdout) == (department in expected), completed.stdout


def test_department_manifest_owns_pytest_suffix_form_modules(
    tmp_path: Path,
) -> None:
    _test_module(tmp_path, "tests/core/owned_test.py")

    ownership = validate_department_manifest(tmp_path)

    assert ownership == {"tests/core/owned_test.py": "core"}


@pytest.mark.parametrize(
    "module", ("tests/test_unowned.py", "tests/unknown/test_unowned.py")
)
def test_department_manifest_rejects_unowned_module_paths(
    tmp_path: Path,
    module: str,
) -> None:
    _test_module(tmp_path, module)

    with pytest.raises(DepartmentManifestError) as raised:
        validate_department_manifest(tmp_path)

    message = str(raised.value)
    assert f"unowned test modules: {module}" in message
    assert message.endswith(
        "Place every collected test module beneath tests/<department>/; "
        "choose from: " + ", ".join(DEPARTMENTS)
    )


def test_requested_departments_deduplicate_unions_and_reject_unknown() -> None:
    selected = requested_departments(("executor", "workflows", "executor"))
    ownership = {
        "tests/test_executor.py": "executor",
        "tests/test_workflow.py": "workflows",
        "tests/test_interface.py": "interfaces",
    }

    assert selected == frozenset({"executor", "workflows"})
    assert modules_for_departments(selected, ownership) == frozenset(
        {"tests/test_executor.py", "tests/test_workflow.py"}
    )
    with pytest.raises(DepartmentManifestError, match="unknown department"):
        requested_departments(("unknown",))


def test_repository_module_path_is_normalized_relative_to_project() -> None:
    path = PROJECT_ROOT / "tests" / "core" / "test_integrity.py"

    assert repository_module_path(path) == "tests/core/test_integrity.py"
