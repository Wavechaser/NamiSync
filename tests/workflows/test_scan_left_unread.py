from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from namisync.core.models import (
    CapabilityProfile, DirRecord, IgnoreSet, MetadataSnapshot, Root, ScanResult, ScanScope, ScanWarning,
    ScanWarningCode,
)
from namisync.core.pathing import normalize_relative_path
from namisync.core.session import RunContext
from namisync.modules.scanner import WalkingScanner
from namisync.workflows.inventory import scan_left_unread


PROFILE = CapabilityProfile("NTFS", 100, True, False, 32767, True, True)
CODE = ScanWarningCode
LEFT_OUT = (CODE.REPARSE_POINT, "link")
UNREAD = {
    CODE.ROOT_UNAVAILABLE, CODE.VOLUME_UNAVAILABLE, CODE.ACCESS_DENIED, CODE.DISAPPEARED,
    CODE.ENUMERATION_ERROR, CODE.PATH_UNREPRESENTABLE, CODE.CASE_COLLISION, CODE.UNKNOWN_TYPE,
    CODE.SCALAR_UNREPRESENTABLE,
}


def _scan(*warnings: tuple[ScanWarningCode, str | None], complete: bool = False,
          folders: tuple[str, ...] = (), scope: ScanScope | None = None) -> ScanResult:
    return ScanResult(
        Root("C:\\root", "root"), None, None, PROFILE, (),
        tuple(DirRecord(path, normalize_relative_path(path), 1, MetadataSnapshot(16, 1), None) for path in folders),
        (), tuple(ScanWarning(code, path) for code, path in warnings), scope or ScanScope.full(), complete)


@pytest.mark.parametrize("code", list(ScanWarningCode))
def test_a_scan_that_left_out_only_a_link_or_placeholder_read_everything_else(code: ScanWarningCode) -> None:
    assert scan_left_unread(_scan(LEFT_OUT, (code, "entry"))) == (code in UNREAD)
    assert not scan_left_unread(_scan((code, "entry"), complete=True))


@pytest.mark.parametrize("code", [CODE.REPARSE_POINT, CODE.PLACEHOLDER])
def test_a_link_or_placeholder_alone_is_not_unread_and_hides_nothing(code: ScanWarningCode) -> None:
    assert not scan_left_unread(_scan((code, "entry")))
    denied = (CODE.ENUMERATION_ERROR, "denied")
    assert scan_left_unread(_scan((code, "a"), denied)) and scan_left_unread(_scan(denied, (code, "z")))


@pytest.mark.parametrize("warnings", [(), ((CODE.MULTI_LINK, "a"), (CODE.DUPLICATE_IDENTITY, "a"))])
def test_an_incomplete_scan_that_does_not_say_why_counts_as_unread(warnings) -> None:
    assert scan_left_unread(_scan(*warnings))


def test_a_location_whose_own_root_could_not_be_listed_is_unread() -> None:
    # The scanner gives the location itself the path "".
    assert scan_left_unread(_scan(LEFT_OUT, (CODE.ENUMERATION_ERROR, "")))


def test_a_folder_met_twice_was_not_read_the_second_time_but_a_hard_link_was() -> None:
    twice = (LEFT_OUT, (CODE.DUPLICATE_IDENTITY, "Sub\\Entry"))
    assert not scan_left_unread(_scan(*twice, folders=("sub",)))
    assert scan_left_unread(_scan(*twice, folders=("sub", "Sub\\Entry")))


@pytest.mark.parametrize("scope", [
    ScanScope.scoped(selected_paths=("Gone.txt",)), ScanScope.scoped(subtree_roots=("Gone.txt",)),
])
def test_only_the_absence_of_a_path_the_scan_was_asked_for_is_an_answer(scope: ScanScope) -> None:
    asked, lost = (CODE.DISAPPEARED, "gone.txt"), (CODE.DISAPPEARED, "gone.txt\\listed")
    assert not scan_left_unread(_scan(LEFT_OUT, asked, scope=scope))
    assert scan_left_unread(_scan(LEFT_OUT, asked, lost, scope=scope))
    assert scan_left_unread(_scan(LEFT_OUT, (CODE.DISAPPEARED, None), scope=scope))
    assert scan_left_unread(_scan(LEFT_OUT, asked))


DENIED = "[WinError 5] Access is denied: 'D:\\folder'"
WINDOWS_FOLDERS = [
    "System Volume Information", "$RECYCLE.BIN", "WindowsApps", "WpSystem", "Recovery", "Config.Msi",
    "found.000", "FOUND.001", "found.999",
]


def _warned(*warnings: tuple[ScanWarningCode, str | None, str], scope: ScanScope | None = None) -> ScanResult:
    return ScanResult(
        Root("D:\\", "root"), None, None, PROFILE, (), (), (),
        tuple(ScanWarning(*warning) for warning in warnings), scope or ScanScope.full(), False)


@pytest.mark.parametrize("code", [CODE.ACCESS_DENIED, CODE.ENUMERATION_ERROR])
@pytest.mark.parametrize("name", WINDOWS_FOLDERS)
def test_a_folder_of_windows_denied_at_the_root_of_a_volume_is_not_unread(name: str, code: ScanWarningCode) -> None:
    for spelled in (name, name.upper(), name.lower(), f"{name}\\S-1-5-18", f"{name}\\S-1-5-18\\deeper"):
        denied = (code, spelled, DENIED)
        assert not scan_left_unread(_warned(denied), at_volume_root=True)
        # A scan of D:\data lists D:\data\WindowsApps, which is not at the root.
        assert scan_left_unread(_warned(denied)) and scan_left_unread(_warned(denied), at_volume_root=False)
        # It hides nothing else that could not be read.
        for other in ((code, "data", DENIED), (CODE.ENUMERATION_ERROR, "", DENIED), (code, None, DENIED)):
            assert scan_left_unread(_warned(denied, other), at_volume_root=True)
            assert scan_left_unread(_warned(other, denied), at_volume_root=True)


@pytest.mark.parametrize("name", WINDOWS_FOLDERS)
def test_a_denied_folder_of_windows_that_the_scan_was_asked_for_is_unread(name: str) -> None:
    for scope in (ScanScope.scoped(subtree_roots=(name,)), ScanScope.scoped(selected_paths=(name,))):
        assert scan_left_unread(_warned((CODE.ENUMERATION_ERROR, name.upper(), DENIED), scope=scope), at_volume_root=True)
        beneath = (CODE.ENUMERATION_ERROR, f"{name}\\S-1-5-18", DENIED)
        assert not scan_left_unread(_warned(beneath, scope=scope), at_volume_root=True)


@pytest.mark.parametrize("name", WINDOWS_FOLDERS)
def test_the_name_of_a_folder_of_windows_counts_only_at_the_root(name: str) -> None:
    for elsewhere in (f"Program Files\\{name}", f"{name}2", f"{name} old", f"my {name}"):
        assert scan_left_unread(_warned((CODE.ENUMERATION_ERROR, elsewhere, DENIED)), at_volume_root=True)


@pytest.mark.parametrize("name", [
    "found", "found.00", "found.0000", "found.abc", "found.00a", "found.000x", "found.000.bak", "xfound.000",
    "found000", "found_000", "found.\u0660\u0660\u0660", "found.\uff10\uff10\uff10",
])
def test_only_three_plain_digits_name_a_folder_of_a_disk_check(name: str) -> None:
    for path in (name, f"{name}\\found.000"):
        assert scan_left_unread(_warned((CODE.ENUMERATION_ERROR, path, DENIED)), at_volume_root=True)


@pytest.mark.parametrize("detail", [
    "", "Access is denied", "[WinError 32] The file is in use: 'x'", "[WinError 59] A network error: 'x'",
    "[WinError 1392] The file or directory is corrupted: 'x'", "[Errno 13] Permission denied: 'x'",
    "[WinError 21] The device is not ready: '[WinError 5] '",
])
@pytest.mark.parametrize("name", WINDOWS_FOLDERS)
def test_a_folder_of_windows_that_failed_for_another_cause_is_unread(name: str, detail: str) -> None:
    for code in (CODE.ACCESS_DENIED, CODE.ENUMERATION_ERROR):
        assert scan_left_unread(_warned((code, name, detail)), at_volume_root=True)


@pytest.mark.parametrize("code", sorted(UNREAD - {CODE.ACCESS_DENIED, CODE.ENUMERATION_ERROR}))
@pytest.mark.parametrize("name", WINDOWS_FOLDERS)
def test_a_folder_of_windows_with_another_warning_is_unread(name: str, code: ScanWarningCode) -> None:
    assert scan_left_unread(_warned((code, name, DENIED)), at_volume_root=True)


def test_a_denial_is_recognized_as_windows_and_the_scanner_word_it(tmp_path: Path) -> None:
    root = tmp_path / "root"
    folders = [root / "System Volume Information", root / "WpSystem" / "S-1-5-18", root / "data"]
    for folder in folders:
        folder.mkdir(parents=True)

    def scan() -> ScanResult:
        return WalkingScanner().scan(Root(str(root), "root"), IgnoreSet(), RunContext(lambda _: None, lambda: None))

    denied: list[Path] = []
    try:
        for folder in folders[:2]:
            subprocess.run(["icacls", str(folder), "/deny", f"{os.environ['USERNAME']}:(RD)"],
                           check=True, capture_output=True, timeout=30)
            denied.append(folder)
        protected = scan()
        subprocess.run(["icacls", str(folders[2]), "/deny", f"{os.environ['USERNAME']}:(RD)"],
                       check=True, capture_output=True, timeout=30)
        denied.append(folders[2])
        mixed = scan()
    finally:
        for folder in denied:
            subprocess.run(["icacls", str(folder), "/remove:d", os.environ["USERNAME"]],
                           check=True, capture_output=True, timeout=30)
    # The scan still reports both and is still incomplete.
    assert not protected.complete
    assert [(warning.code, warning.rel_path) for warning in protected.warnings] == [
        (CODE.ENUMERATION_ERROR, "System Volume Information"), (CODE.ENUMERATION_ERROR, "WpSystem\\S-1-5-18")]
    assert not scan_left_unread(protected, at_volume_root=True) and scan_left_unread(protected)
    assert scan_left_unread(mixed, at_volume_root=True)
