"""Real Ctrl+C on either side of session settlement, in a private console."""

import json
import os
import subprocess
import sys

import pytest

from tests.interfaces._location_cli import _databases, _environment, _json, _texts


_INTERRUPT = """
import ctypes, os, sys, threading, time
from namisync.interfaces.cli import main
from namisync.interfaces.service import NamiSyncService
from namisync.workflows import runtime

kind, when, runner = sys.argv[1:4]
del sys.argv[1:4]
kernel = ctypes.WinDLL("kernel32")
# A Windows venv can leave the child launcher attached too.
pids = (ctypes.c_ulong * 2)()
count = kernel.GetConsoleProcessList(pids, len(pids))
private = set(pids[:count])
if (count not in (1, 2) or os.getpid() not in private or int(runner) in private
        or private - {os.getpid(), os.getppid()}):
    raise RuntimeError(f"expected a private console, got {count} processes: {private}")
if not kernel.SetConsoleCtrlHandler(None, False):
    raise ctypes.WinError()

def send_interrupt():
    if not kernel.GenerateConsoleCtrlEvent(0, 0):
        raise ctypes.WinError()

def interrupt():
    send_interrupt()
    time.sleep(5)
    raise AssertionError("Ctrl+C was not delivered")

if when == "prompt":
    class Input:
        def readline(self):
            interrupt()
    sys.exit(main(stdin=Input()))

waiting, release = threading.Event(), threading.Event()
run_name = {"sync-plan": "run_plan", "sync-execution": "run_execution",
            "inventory": "run_inventory"}[kind]
run = getattr(runtime, run_name)
def gated_run(*args, **kwargs):
    if when == "late":
        result = run(*args, **kwargs)
    assert waiting.wait(15)
    if when != "terminal":
        send_interrupt()
        assert release.wait(15)
    return result if when == "late" else run(*args, **kwargs)
setattr(runtime, run_name, gated_run)

wait, cancel = NamiSyncService.wait, NamiSyncService.cancel
def interrupt_wait(self, session_id):
    if self.get_session(session_id).kind != kind:
        return wait(self, session_id)
    NamiSyncService.wait = wait
    waiting.set()
    if when != "terminal":
        return wait(self, session_id)
    assert wait(self, session_id).result is not None
    interrupt()

def cancel_and_release(self, session_id):
    result = cancel(self, session_id)
    assert result.accepted == (when != "terminal")
    release.set()
    return result

NamiSyncService.wait = interrupt_wait
NamiSyncService.cancel = cancel_and_release
sys.exit(main())
"""


@pytest.mark.parametrize(("kind", "when", "command", "expected"), [
    ("sync-plan", "early", "commit", 5),
    ("sync-plan", "late", "commit", 4),
    ("sync-plan", "terminal", "commit", 4),
    ("sync-plan", "late", "plan-only", 4),
    ("sync-plan", "terminal", "plan-only", 4),
    ("sync-plan", "prompt", "interactive", 4),
    ("sync-execution", "early", "commit", 5),
    ("sync-execution", "late", "commit", 0),
    ("sync-execution", "terminal", "commit", 0),
    ("inventory", "early", "inventory", 5),
    ("inventory", "terminal", "inventory", 0),
])
def test_interrupt_across_settlement(tmp_path, kind, when, command, expected):
    source, target = tmp_path / "source", tmp_path / "target"
    source.mkdir()
    target.mkdir()
    (source / "file").write_bytes(b"content")
    args = ["sync", str(source), str(target), *_databases(tmp_path)]
    if command == "commit":
        code, planned = _json(*args, "--plan-only")
        assert code == 0, planned
        args.extend(["--commit", planned["token"], "--json"])
    elif command == "plan-only":
        args.extend(["--plan-only", "--json"])
    elif command == "inventory":
        args = ["inventory", str(source), *_databases(tmp_path), "--json"]

    startup = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW)
    child = subprocess.run(
        [sys.executable, "-c", _INTERRUPT, kind, when, str(os.getpid()), *args],
        creationflags=subprocess.CREATE_NEW_CONSOLE, startupinfo=startup,
        cwd=tmp_path, env=_environment(tmp_path), stdin=subprocess.DEVNULL,
        capture_output=True, timeout=40,
    )
    assert child.returncode == expected, (child.stdout[-500:], child.stderr[-500:])
    if kind == "sync-plan":
        assert not (tmp_path / "ledger.db").exists()
        assert not (tmp_path / "history.db").exists()
    if kind == "sync-execution" and expected == 0:
        assert (target / "file").read_bytes() == b"content"
    else:
        assert not list(target.iterdir())
    if command == "interactive":
        assert b"Type 'execute'" in child.stdout
        assert b"Sync interrupted" in child.stderr
        return
    report = json.loads(child.stdout)
    assert report["exit_code"] == expected
    assert ("Cancellation requested" in _texts(report)) == (when != "terminal")
    assert ("Cancellation was not accepted" in _texts(report)) == (when == "terminal")
    if expected == 4:
        assert report["reason"] == "interrupted"
        assert not {"token", "commit", "execution", "review"} & report.keys()
    else:
        assert report["result"]["canceled"] == (expected == 5)
