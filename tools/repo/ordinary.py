"""Run the ordinary checkpoint suite and reconcile volume-dependent skips."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import pytest


ROOT = Path(__file__).resolve().parents[2]
PARALLEL = ["-n", "12", "--dist", "worksteal"]


class _Reports:
    """Observe collection and outcomes in the controller, including setup skips."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.collected: list[str] = []
        self.results: list[tuple[str, str, str]] = []

    def pytest_xdist_node_collection_finished(self, ids: list[str]) -> None:
        # xdist checks worker collections for equality.
        self.collected = ids

    def pytest_collection_finish(self, session: pytest.Session) -> None:
        if session.items:
            self.collected = [item.nodeid for item in session.items]

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        if report.when == "call" or not report.passed:
            outcome = "unexpected" if hasattr(report, "wasxfail") else report.outcome
            reason = report.longrepr[2] if outcome == "skipped" else ""
            self.results.append((report.nodeid, outcome, reason))

    def pytest_sessionfinish(self) -> None:
        self.path.write_text(json.dumps((self.collected, self.results)), encoding="utf-8")


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--ordinary-record", type=Path)


def pytest_configure(config: pytest.Config) -> None:
    if not hasattr(config, "workerinput"):
        config.pluginmanager.register(_Reports(config.option.ordinary_record))


def _run(directory: Path, retry: list[str] | None = None) -> tuple[int, dict[str, str]]:
    record = directory / "results.json"
    env = dict(os.environ, TEMP=str(directory), TMP=str(directory), TMPDIR=str(directory))
    env.pop("PYTEST_ADDOPTS", None)
    env.pop("PYTEST_DEBUG_TEMPROOT", None)
    command = [
        sys.executable, "-m", "pytest", "-p", "tools.repo.ordinary",
        "--ordinary-record", str(record), "-q", "-rfEs", "--no-fold-skipped",
        *(PARALLEL if retry is None else retry),
    ]
    print(f"{'Ordinary suite' if retry is None else '8.3 retry'} in {directory}", flush=True)
    result = subprocess.run(command, cwd=ROOT, env=env)
    if result.returncode:
        raise SystemExit(result.returncode)
    collected, reports = json.loads(record.read_text(encoding="utf-8"))
    expected = set(collected if retry is None else retry)
    if not expected or sorted(expected) != sorted(collected):
        raise ValueError(f"unexpected collection or duplicate IDs: {expected ^ set(collected)}")
    skipped = {}
    for nodeid, outcome, reason in reports:
        if nodeid not in expected or outcome not in ("passed", "skipped"):
            raise ValueError(f"unexpected result: {nodeid} {outcome}")
        expected.remove(nodeid)
        if outcome == "skipped":
            skipped[nodeid] = reason
    if expected:
        raise ValueError(f"missing results: {sorted(expected)}")
    return len(collected), skipped


def _fixtures(parent: Path | None = None) -> tempfile.TemporaryDirectory:
    return tempfile.TemporaryDirectory(prefix="namisync-suite-", dir=parent)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fast-root", type=Path, help="existing local fixture directory")
    fast = parser.parse_args().fast_root
    try:
        fixtures = _fixtures(fast)
    except OSError as error:
        if fast is None:
            raise
        print(f"Using ordinary temporary storage instead: {error}", flush=True)
        fast = None
        fixtures = _fixtures()

    try:
        with fixtures as directory:
            total, skipped = _run(Path(directory))
        # PlaceAliases names the unavailable spelling at the start of its skip.
        retry = sorted(key for key, reason in skipped.items() if reason.startswith("Skipped: short:"))
        if retry:
            if fast is None:
                raise ValueError(f"ordinary location lacks short names: {retry}")
            with _fixtures() as directory:
                _, remaining = _run(Path(directory), retry)
            if remaining:
                raise ValueError(f"still skipped: {remaining}")
            other = len(skipped) - len(retry)
            print(f"Combined: {total - other} passed, {other} skipped "
                  f"({len(retry)} short-name cases recovered).")
    except (ValueError, FileNotFoundError) as error:
        print(f"Cannot reconcile ordinary coverage: {error}", file=sys.stderr, flush=True)
        if fast is not None:
            with _fixtures() as directory:
                _run(Path(directory))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
