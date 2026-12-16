"""Shared helpers for the page builders: Git, source figures and rendering."""

from __future__ import annotations

from datetime import date
import json
from pathlib import Path
import re
import subprocess
import sys
import tomllib

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
DATA_SLOT = "/*DATA*/null"
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


class PageError(RuntimeError):
    """A page cannot be built from this checkout as it stands."""


def git(root: Path, *args: str) -> str:
    """Run one read-only Git command in ``root`` and return its standard output."""

    done = subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
    )
    if done.returncode != 0:
        raise PageError(f"git {' '.join(args)} failed: {done.stderr.strip()}")
    return done.stdout


def day_text(iso: str) -> str:
    """``2026-12-16`` as ``16 Dec 2026``."""

    d = date.fromisoformat(iso)
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}"


_VERSIONS = {
    "event": ("namisync/core/event_v5.py", r"^EVENT_V5_SCHEMA_VERSION = (\d+)"),
    "bridge": ("namisync/interfaces/web/bridge.py", r"^BRIDGE_SCHEMA_VERSION = (\d+)"),
    "ledger": ("namisync/db/schema.py", r"^LEDGER_SCHEMA_VERSION = (\d+)"),
    "history": ("namisync/db/schema.py", r"^HISTORY_SCHEMA_VERSION = (\d+)"),
    "path_key": ("namisync/core/formats.py", r"^PATH_KEY_FORMAT_VERSION = (\d+)"),
    "settings": ("namisync/db/settings.py", r"^SETTINGS_SCHEMA_VERSION = (\d+)"),
    "presets": ("namisync/db/presets.py", r"^PRESETS_SCHEMA_VERSION = (\d+)"),
}


def _versions(root: Path, warnings: list[str]) -> dict[str, str]:
    out = {}
    for key, (rel, pattern) in _VERSIONS.items():
        path = root / rel
        m = re.search(pattern, path.read_text(encoding="utf-8"), re.MULTILINE) if path.is_file() else None
        if m is None:
            warnings.append(f"{rel} no longer states the {key} version as tools/pages/_common.py expects; shown as ?")
        out[key] = m.group(1) if m else "?"
    return out


def count_tests(root: Path) -> int | None:
    """Tests pytest collects by default, or None when collection does not finish."""

    try:
        done = subprocess.run(
            [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider"],
            cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    m = re.search(r"^(\d+)(?:/\d+)? tests? collected", done.stdout, re.MULTILINE)
    return int(m.group(1)) if done.returncode == 0 and m else None


def source_figures(root: Path, *, tests: bool = True) -> dict:
    """Branch, commit, format versions and contract/test counts of the checkout."""

    warnings: list[str] = []
    head_date = git(root, "log", "-1", "--format=%cs").strip()
    with open(root / "pyproject.toml", "rb") as f:
        contracts = len(tomllib.load(f)["tool"]["importlinter"]["contracts"])
    return {
        "branch": git(root, "branch", "--show-current").strip() or "a detached HEAD",
        "commit": git(root, "rev-parse", "--short", "HEAD").strip(),
        "date": head_date,
        "date_text": day_text(head_date),
        "contracts": contracts,
        "tests": count_tests(root) if tests else None,
        "versions": _versions(root, warnings),
        "warnings": warnings,
    }


def render(template: str, data: object, out: Path) -> Path:
    """Write ``template`` with ``data`` in its one data slot to ``out``."""

    page = (HERE / template).read_text(encoding="utf-8")
    if page.count(DATA_SLOT) != 1:
        raise PageError(f"{template} must hold exactly one {DATA_SLOT}")
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page.replace(DATA_SLOT, payload), encoding="utf-8", newline="\n")
    return out
