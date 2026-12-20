"""Follows what the desktop tells the user to do: its commands, run as pasted."""

from __future__ import annotations

import base64
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

import pytest

from namisync.interfaces.powershell import powershell_quoted
from namisync.interfaces.service import NamiSyncService
from namisync.workflows.runtime import default_database_paths

from _child_process import PROJECT_ROOT, WAIT_SECONDS
from _db_fixtures import maintenance_file_bytes

# A line that is a command, or a command inside a sentence.
_LINE = re.compile(r"^(?:namisync|& '(?:[^']|'')+') .+$", re.MULTILINE)
_INLINE = re.compile(r"\bnamisync(?:\.exe)? [a-z]+(?: (?:ledger|history) <backup file>)?")
_PROGRAM = re.compile(r"namisync|& '(?:[^']|'')+'")
_SCRIPTS = Path(sys.executable).parent
_OPTIONS = re.compile(r"^These databases were selected with (--.+)\. Add the same", re.MULTILINE)


def commands_in(text: str) -> list[str]:
    """Every command ``text`` shows."""

    return _LINE.findall(text) + _INLINE.findall(_LINE.sub("", text))


def program_of(command: str) -> str:
    return _PROGRAM.match(command)[0]


def printed_command(text: str, command: str, shown: str, backup: Path | None = None) -> str:
    """``command`` as the command line's ``text`` gives it, followed as the desktop says.

    Its options are those the text names, and its program is that of the line
    the desktop ``shown``.
    """

    assert command in commands_in(text), text
    (options,) = _OPTIONS.findall(text)
    command = command.replace("<backup file>", powershell_quoted(backup))
    return f"{program_of(shown)}{command.removeprefix('namisync')} {options}"


class DefaultPair:
    """A healthy default pair that no command the desktop shows may touch."""

    def __init__(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self._pwsh = shutil.which("pwsh")
        if self._pwsh is None:
            pytest.skip("pwsh is not on PATH")
        appdata = tmp_path / "appdata"
        monkeypatch.setenv("LOCALAPPDATA", str(appdata))
        ledger, history = default_database_paths()
        assert ledger.is_relative_to(appdata)
        with NamiSyncService(ledger, history) as service:
            assert service.initialize_database_contracts().state == "ready"
        self._data = ledger.parent
        self._files = maintenance_file_bytes(self._data)
        assert {"ledger.db", "history.db"} <= set(self._files)
        self._cwd = tmp_path / "cwd"
        self._cwd.mkdir()

    def run(self, command: str) -> subprocess.CompletedProcess[str]:
        """Run ``command`` in PowerShell from another folder; the default pair must not change."""

        # Nobody activates the documented install, so its folder is on PATH
        # only for a bare name, which the desktop shows only without the file.
        folders = [
            folder for folder in os.environ["PATH"].split(os.pathsep)
            if folder and Path(folder).resolve() != _SCRIPTS.resolve()
        ]
        if program_of(command) == "namisync":
            folders.insert(0, str(_SCRIPTS))
        script = f"{command}\nexit $LASTEXITCODE"
        ran = subprocess.run(
            [self._pwsh, "-NoProfile", "-NonInteractive", "-EncodedCommand",
             base64.b64encode(script.encode("utf-16-le")).decode("ascii")],
            cwd=self._cwd,
            env={**os.environ, "PATH": os.pathsep.join(folders),
                 "PYTHONPATH": str(PROJECT_ROOT), "PYTHONUTF8": "1"},
            stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8",
            timeout=WAIT_SECONDS * 6,
        )
        assert maintenance_file_bytes(self._data) == self._files, command
        return ran


def install(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str) -> str:
    """Run as an installed NamiSync and return how its command is spelled in PowerShell.

    ``venv`` is the documented install, with the command beside Python;
    ``packaged`` has it beside the GUI; ``on-path`` is any other, where only
    PATH finds it.
    """

    console = _SCRIPTS / "namisync.exe"
    if not console.is_file():
        pytest.skip("the namisync console script is not installed beside Python")
    if kind == "venv":
        return f"& {powershell_quoted(console)}"
    folder = tmp_path / "Nami's $HOME build"
    folder.mkdir()
    monkeypatch.setattr(sys, "executable", str(folder / "namisync-gui.exe"))
    if kind == "on-path":
        return "namisync"
    return f"& {powershell_quoted(Path(shutil.copy2(console, folder / 'namisync.exe')))}"
