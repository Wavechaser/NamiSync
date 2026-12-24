from __future__ import annotations

import pytest

from namisync.core.models import (
    CapabilityProfile, DirRecord, MetadataSnapshot, Root, ScanResult, ScanScope, ScanWarning, ScanWarningCode,
)
from namisync.core.pathing import normalize_relative_path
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
