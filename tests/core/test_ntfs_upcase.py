"""The static Windows NTFS upcase table behind ``path-key`` folding.

The digest pins the committed table. The Windows-only comparison with
``RtlUpcaseUnicodeChar`` is a drift guard over the running system, not
acceptance evidence that every volume folds this way (DEFENSE §7): NTFS
volumes formatted by older Windows, and other filesystems, may differ. A
failure there is adjudicated as a ``path-key`` format question, never fixed by
editing the table alone.
"""

from __future__ import annotations

import hashlib
import os

import pytest

from namisync.core._ntfs_upcase import NTFS_UPCASE
from namisync.core.pathing import fold_path_text, normalize_relative_path
from namisync.core.planning import FilterSet


TABLE_ENTRIES = 973
TABLE_SHA256 = "5e816f3cb63ff61f573b7295dcc41e7294a172de95e90efa95043c0e12ebfdd6"


def _is_surrogate(code_point: int) -> bool:
    return 0xD800 <= code_point <= 0xDFFF


def test_table_digest_is_pinned() -> None:
    pairs = "".join(f"{key:04X}{value:04X}" for key, value in sorted(NTFS_UPCASE.items()))
    assert len(NTFS_UPCASE) == TABLE_ENTRIES
    assert hashlib.sha256(pairs.encode("ascii")).hexdigest() == TABLE_SHA256


def test_table_maps_bmp_code_points_one_to_one_and_keeps_separators() -> None:
    for key, value in NTFS_UPCASE.items():
        assert type(key) is int and type(value) is int
        assert 0 <= key <= 0xFFFF and 0 <= value <= 0xFFFF
        assert not _is_surrogate(key) and not _is_surrogate(value)
        assert key != value
        # Idempotent, so a key folds to itself again.
        assert NTFS_UPCASE.get(value, value) == value
        # Only ``\`` folds to ``\``, and nothing non-ASCII folds onto ASCII.
        assert "\\" not in (chr(key), chr(value))
        assert key < 0x80 or value >= 0x80
    # The ASCII fast path: the table maps exactly a-z within ASCII.
    assert sorted(key for key in NTFS_UPCASE if key < 0x80) == list(range(0x61, 0x7B))
    ascii_text = "".join(chr(code_point) for code_point in range(0x80))
    assert ascii_text.upper() == ascii_text.translate(NTFS_UPCASE)


def test_fold_keeps_supplementary_code_points_and_never_expands() -> None:
    supplementary = "\U00010428\U0001e922\U0001f642"
    assert fold_path_text(supplementary) == supplementary
    assert fold_path_text("aßŉﬁΐ") == "Aßŉﬁΐ"
    # Mixed ASCII and table entries take the table path.
    assert fold_path_text("dir\\ᾳé") == "DIR\\ᾼÉ"


@pytest.mark.parametrize(("left", "right", "merged"), (
    ("Iz", "ız", False),
    ("ᾳ.txt", "ᾼ.txt", True),
    ("5µm.txt", "5μm.txt", False),
    ("σ", "ς", False),
    ("\U00010428", "\U00010400", False),
    ("é", "É", True),
))
def test_reproducer_names_merge_exactly_as_ntfs_does(left: str, right: str, merged: bool) -> None:
    assert (normalize_relative_path(left) == normalize_relative_path(right)) is merged


def test_filter_patterns_fold_with_the_shared_table() -> None:
    dotless = FilterSet(("ı*",))
    assert dotless.excludes("ımage.txt")
    assert not dotless.excludes("Image.txt")
    prosgegrammeni = FilterSet(("ᾳ*",))
    assert prosgegrammeni.excludes("ᾼ\\child.txt")
    assert FilterSet(("*.TMP",)).excludes("a\\b.tmp")


@pytest.mark.skipif(os.name != "nt", reason="RtlUpcaseUnicodeChar is a Windows API")
def test_table_matches_the_running_windows_upcase() -> None:
    import ctypes

    ntdll = ctypes.WinDLL("ntdll")
    upcase = ntdll.RtlUpcaseUnicodeChar
    upcase.restype = ctypes.c_wchar
    upcase.argtypes = [ctypes.c_wchar]
    differing = []
    for code_point in range(0x10000):
        if _is_surrogate(code_point):
            continue
        observed = ord(upcase(chr(code_point)))
        if observed != NTFS_UPCASE.get(code_point, code_point):
            differing.append(f"U+{code_point:04X}->U+{observed:04X}")
    assert not differing, (
        "this Windows folds differently from the committed NTFS table "
        f"({len(differing)} code points, first {differing[:10]}); decide it as "
        "a path-key format change"
    )
