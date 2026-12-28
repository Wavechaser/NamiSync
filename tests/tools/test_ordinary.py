from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import pytest

from tools.repo import ordinary


SHORT = "tests/a.py::test_alias[an id with spaces]"
SKIP = (SHORT, "skipped", "Skipped: short: the volume made no 8.3 name for the folder")
OTHER = ("other", "skipped", "Skipped: admin share unreachable")
PASS = (SHORT, "passed", "")


@pytest.fixture
def run_suite(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    fast = tmp_path / "fast"
    fast.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.setenv("PYTEST_ADDOPTS", "-k subset")
    monkeypatch.setenv("PYTEST_DEBUG_TEMPROOT", str(fast))
    monkeypatch.setattr(sys, "argv", ["ordinary", "--fast-root", str(fast)])
    calls = []

    def run(*records):
        def child(command, *, cwd, env):
            directory = Path(env["TEMP"])
            assert directory.is_dir() and env["TMP"] == env["TMPDIR"] == str(directory)
            assert cwd == ordinary.ROOT and "PYTEST_ADDOPTS" not in env
            assert "PYTEST_DEBUG_TEMPROOT" not in env
            assert not any(path.exists() for path, _ in calls)
            record = records[len(calls)]
            calls.append((directory, command[command.index("--no-fold-skipped") + 1:]))
            if isinstance(record, int):
                return subprocess.CompletedProcess(command, record)
            if record is not None:
                path = Path(command[command.index("--ordinary-record") + 1])
                path.write_text(json.dumps(record), encoding="utf-8")
            return subprocess.CompletedProcess(command, 0)

        monkeypatch.setattr(subprocess, "run", child)
        return ordinary.main()

    yield run, fast, calls
    assert not any(path.exists() for path, _ in calls)
    assert os.environ["PYTEST_ADDOPTS"] == "-k subset"
    assert os.environ["PYTEST_DEBUG_TEMPROOT"] == str(fast)


def test_retry_only_reported_short_names_after_worker_cleanup(run_suite, capsys) -> None:
    run, fast, calls = run_suite
    sentinel = fast / "keep"
    sentinel.touch()
    assert run(([SHORT, "other"], [OTHER, SKIP]), ([SHORT], [PASS])) == 0
    assert [(path.parent, args) for path, args in calls] == [
        (fast, ["-n", "12", "--dist", "worksteal"]), (fast.parent, [SHORT]),
    ]
    assert sentinel.exists()
    assert "Combined: 1 passed, 1 skipped" in capsys.readouterr().out


def test_missing_fast_root_runs_whole_suite_in_normal_temp(run_suite) -> None:
    run, fast, calls = run_suite
    fast.rmdir()
    assert run((["other"], [OTHER])) == 0
    assert len(calls) == 1 and calls[0][0].parent == fast.parent
    assert calls[0][1] == ordinary.PARALLEL


@pytest.mark.parametrize("records", [(2,), (([SHORT], [SKIP]), 1)])
def test_child_failure_stays_visible(run_suite, records) -> None:
    run, _, calls = run_suite
    with pytest.raises(SystemExit) as failure:
        run(*records)
    assert failure.value.code == records[-1] and len(calls) == len(records)


@pytest.mark.parametrize(("retry", "error"), [
    (None, "results.json"),
    (([SHORT], []), "missing results"),
    (([SHORT], [PASS, PASS]), "unexpected result"),
    (([SHORT], [OTHER]), "unexpected result"),
    (([SHORT], [SKIP]), "still skipped"),
    ((["other"], [OTHER]), "unexpected collection"),
    (([SHORT], [(SHORT, "unexpected", "")]), "unexpected result"),
])
def test_incomplete_coverage_flags_failure_even_after_normal_fallback(
    run_suite, retry, error, capsys,
) -> None:
    run, fast, calls = run_suite
    assert run(([SHORT], [SKIP]), retry, ([SHORT], [PASS])) == 1
    assert error in capsys.readouterr().err
    assert calls[-1][0].parent == fast.parent and calls[-1][1] == ordinary.PARALLEL
