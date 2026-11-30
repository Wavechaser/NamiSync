"""Department names and path-derived primary ownership for pytest modules."""

from __future__ import annotations

from pathlib import Path
from typing import Iterable, Mapping


PROJECT_ROOT = Path(__file__).parents[1]

DEPARTMENTS = (
    "core",
    "scanner",
    "planner",
    "preflight",
    "executor",
    "verifier",
    "database",
    "workflows",
    "dispatcher",
    "interfaces",
    "tools",
)


class DepartmentManifestError(ValueError):
    """A collected module or requested department has no known primary owner."""


def discover_test_modules(project_root: Path = PROJECT_ROOT) -> frozenset[str]:
    tests_root = project_root / "tests"
    return frozenset(
        path.relative_to(project_root).as_posix()
        for pattern in ("test_*.py", "*_test.py")
        for path in tests_root.rglob(pattern)
        if path.is_file()
    )


def validate_department_manifest(
    project_root: Path = PROJECT_ROOT,
) -> dict[str, str]:
    ownership: dict[str, str] = {}
    unowned: list[str] = []
    for module in sorted(discover_test_modules(project_root)):
        parts = Path(module).parts
        if len(parts) < 3 or parts[1] not in DEPARTMENTS:
            unowned.append(module)
        else:
            ownership[module] = parts[1]
    if unowned:
        raise DepartmentManifestError(
            "unowned test modules: " + ", ".join(unowned)
            + "\nPlace every collected test module beneath tests/<department>/; "
            "choose from: " + ", ".join(DEPARTMENTS)
        )
    return ownership


def requested_departments(
    values: Iterable[str],
) -> frozenset[str]:
    selected = frozenset(values)
    unknown = sorted(selected - set(DEPARTMENTS))
    if unknown:
        raise DepartmentManifestError(
            "unknown department(s): "
            + ", ".join(unknown)
            + "; choose from: "
            + ", ".join(sorted(DEPARTMENTS))
        )
    return selected


def modules_for_departments(
    selected: frozenset[str],
    ownership: Mapping[str, str],
) -> frozenset[str]:
    return frozenset(
        module for module, department in ownership.items() if department in selected
    )


def repository_module_path(path: Path, project_root: Path = PROJECT_ROOT) -> str:
    return path.resolve().relative_to(project_root.resolve()).as_posix()
