"""Native effects of an explicit path action."""

import ctypes
from ctypes import wintypes
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

import _headed_native as native
from _headed_evidence import EvidencePaths, EvidenceReader
from namisync.interfaces.web import native_shell


@pytest.mark.parametrize("result", [0, -1])
def test_explorer_selects_the_item_and_releases_its_identifier(monkeypatch, result):
    def parse(path, context, out, flags, attributes):
        assert path == r"C:\folder\item.exe"
        out._obj.value = 0x123456789
        return 0

    select = Mock(return_value=result)
    free = Mock()
    shell = SimpleNamespace(SHParseDisplayName=parse, SHOpenFolderAndSelectItems=select)
    monkeypatch.setattr(ctypes, "windll", SimpleNamespace(
        shell32=shell, ole32=SimpleNamespace(CoTaskMemFree=free),
    ))
    assert native_shell._select_item(r"C:\folder\item.exe") is (result == 0)
    item, = free.call_args.args
    assert item.value == 0x123456789
    select.assert_called_once_with(item, 0, None, 0)
    free.assert_called_once()


def test_parent_calls_only_explorers_folder_method(monkeypatch):
    shell_type = Mock()
    shell = object()
    system = SimpleNamespace(
        Activator=SimpleNamespace(CreateInstance=lambda cls: shell),
        Array={object: list}, Object=object,
        Type=SimpleNamespace(GetTypeFromProgID=lambda key: {"Shell.Application": shell_type}[key]),
    )
    monkeypatch.setitem(sys.modules, "System", system)
    monkeypatch.setitem(sys.modules, "System.Reflection", SimpleNamespace(
        BindingFlags=SimpleNamespace(InvokeMethod=1),
    ))
    folder = r"C:\files & folders\was-a-folder.exe"
    assert native_shell._explore_folder(folder)
    shell_type.InvokeMember.assert_called_once_with("Explore", 1, None, shell, [folder])


@pytest.mark.headed
@pytest.mark.native_desktop
def test_sta_unicode_clipboard_data_and_owned_properties(tmp_path: Path):
    root = native.require_absolute_local_test_root(tmp_path)
    child = Path(__file__).with_name("_native_shell_child.py")
    environment = native.clean_child_environment()
    environment["PYTHONPATH"] = str(child.parents[3])
    environment["LOCALAPPDATA"] = str(root)
    deadline = native.scenario_deadline(30)
    user = ctypes.WinDLL("user32", use_last_error=True)
    user.CreateDesktopW.restype = wintypes.HANDLE
    user.CloseDesktop.argtypes = [wintypes.HANDLE]
    name = f"NamiSync-{uuid4().hex}"
    desktop = user.CreateDesktopW(name, None, None, 0, 0x0087, None)
    assert desktop
    log = root / "child.log"
    try:
        with log.open("wb") as output:
            code = native.run_suspended(
                (sys.executable, child, root), cwd=root, environment=environment, deadline=deadline,
                streams=(sys.__stdin__, output, output), desktop=name,
            )
    finally:
        user.CloseDesktop(desktop)
    reader = EvidenceReader(EvidencePaths(root))
    assert code == 0, log.read_bytes()[-2000:]
    assert reader.read_final() == {
        "copied": True, "clipboard": True, "requested": True, "properties": True,
    }, log.read_bytes()[-2000:]
    reader.assert_consistent(require_final=True, allow_final_only=True)
