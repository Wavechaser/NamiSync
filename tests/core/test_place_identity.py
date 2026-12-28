"""The place-identity owner across Windows alias spellings (M2-B16)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

import namisync.core.place_identity as place_identity
from namisync.core.pathing import PathValidationError, lexical_absolute_path
from namisync.core.place_identity import (
    file_set_member,
    folder_uses_file,
    is_at_or_under,
    observe_place,
    same_place,
)

from _place_aliases import ALIAS_KINDS, REFUSED_SPELLINGS, PlaceAliases, admin_share


pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows path aliases")


@pytest.mark.parametrize("kind", ALIAS_KINDS)
def test_an_alias_of_an_existing_file_is_that_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str,
) -> None:
    aliases = PlaceAliases(tmp_path, monkeypatch)
    main = aliases.home / "ledger.db"
    other = aliases.home / "other.db"
    main.write_bytes(b"main")
    other.write_bytes(b"other")
    spelled = aliases.spell(kind, main)

    assert same_place(main, spelled)
    assert same_place(spelled, main)
    assert not same_place(other, spelled)
    assert not same_place(aliases.home, spelled)


@pytest.mark.parametrize("kind", ALIAS_KINDS)
def test_an_alias_of_a_file_not_yet_made_is_that_place(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str,
) -> None:
    aliases = PlaceAliases(tmp_path, monkeypatch)
    (aliases.home / "ledger.db").write_bytes(b"main")
    for absent in (aliases.home / "ledger.db-wal", aliases.home / "new" / "deeper" / "x.db"):
        spelled = aliases.spell(kind, absent)
        assert same_place(absent, spelled)
        assert same_place(spelled, absent)
        assert not same_place(absent.with_name(absent.name + "x"), spelled)
    # A sidecar that appears later is covered by its parent and folded name.
    assert file_set_member(
        aliases.spell(kind, aliases.home / "LEDGER.DB-SHM"), aliases.home / "ledger.db",
        (".claim", "-wal", "-shm"),
    ) == "-shm"
    assert file_set_member(
        aliases.spell(kind, aliases.home / "ledger.db2"), aliases.home / "ledger.db",
        ("", ".claim", "-wal", "-shm"),
    ) is None


@pytest.mark.parametrize("kind", ALIAS_KINDS)
def test_an_absent_file_cannot_be_a_folder_through_an_alias(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str,
) -> None:
    aliases = PlaceAliases(tmp_path, monkeypatch)
    main = aliases.home / "new" / "ledger.db"
    for name, expected in (("LEDGER.db", True), ("ledger.db-wal", True), ("ledger.dbx", False)):
        folder = aliases.spell(kind, main.parent / name / "sub")
        assert folder_uses_file(folder, main, ("", "-wal")) is expected


@pytest.mark.parametrize("kind", ALIAS_KINDS)
def test_an_alias_is_at_or_under_its_root_and_a_neighbour_is_not(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str,
) -> None:
    aliases = PlaceAliases(tmp_path, monkeypatch)
    root = aliases.home / "root"
    (root / "sub").mkdir(parents=True)
    neighbour = aliases.home / "rootx"
    neighbour.mkdir()
    for inside in (root, root / "ledger.db", root / "sub" / "history.db", root / "new" / "x.db"):
        assert is_at_or_under(aliases.spell(kind, inside), root), inside
        assert is_at_or_under(inside, aliases.spell(kind, root)), inside
    for outside in (aliases.home / "ledger.db", neighbour / "ledger.db", aliases.home):
        assert not is_at_or_under(aliases.spell(kind, outside), root), outside
        assert not is_at_or_under(outside, aliases.spell(kind, root)), outside


def test_a_hard_link_is_the_file_it_links(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    aliases = PlaceAliases(tmp_path, monkeypatch)
    main = aliases.home / "ledger.db"
    main.write_bytes(b"main")
    link = aliases.hard_link(main)

    assert same_place(main, link)
    assert file_set_member(link, main, ("", "-wal")) == ""
    # Its sidecars are beside the link, not beside the file it links.
    assert not same_place(f"{main}-wal", f"{link}-wal")


def test_a_junction_into_a_folder_inside_the_root_is_under_the_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    aliases = PlaceAliases(tmp_path, monkeypatch)
    root = aliases.home / "root"
    (root / "deep").mkdir(parents=True)
    link = tmp_path / "into-deep"
    try:
        import _winapi
        _winapi.CreateJunction(str(root / "deep"), str(link))
    except (ImportError, OSError) as error:
        pytest.skip(f"junction: cannot be created here ({error})")
    # Lexically outside the root, and outside it by every lexical ancestor.
    assert is_at_or_under(link / "ledger.db", root)
    assert is_at_or_under(admin_share(link / "ledger.db"), root)
    assert not is_at_or_under(tmp_path / "ledger.db", root)


@pytest.mark.parametrize("name", sorted(REFUSED_SPELLINGS))
def test_spellings_the_lexical_layer_refuses_are_compared_only_as_text(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str,
) -> None:
    aliases = PlaceAliases(tmp_path, monkeypatch)
    main = aliases.home / "ledger.db"
    main.write_bytes(b"main")
    spelled = REFUSED_SPELLINGS[name](str(main))
    with pytest.raises(PathValidationError):
        lexical_absolute_path(spelled)
    observed = observe_place(spelled)
    assert (observed.anchor, observed.identity) == (None, None)
    # Validity is the caller's admission; identical text is still one place.
    assert same_place(spelled, spelled)


def test_spelling_still_decides_whatever_it_decided_before(tmp_path: Path) -> None:
    root = tmp_path / "Root"
    root.mkdir()
    # Case, a trailing separator and a root that does not exist yet.
    assert same_place(root / "ledger.db", str(root / "LEDGER.DB"))
    assert is_at_or_under(str(root).upper() + "\\ledger.db", str(root) + "\\")
    missing = tmp_path / "missing" / "root"
    assert is_at_or_under(missing / "a" / "ledger.db", missing)
    assert not is_at_or_under(tmp_path / "missing" / "rootx" / "ledger.db", missing)


def test_names_ntfs_keeps_distinct_are_two_places_though_str_lower_equates_them(
    tmp_path: Path,
) -> None:
    # Path equality (str.lower) equated these, so the old pair check refused
    # them; NTFS's upcase table does not, and keeps two files (M2-B16 review).
    ascii_k, kelvin = tmp_path / "k.db", tmp_path / "K.db"
    assert "K".lower() == "k"
    ascii_k.write_bytes(b"ascii")
    kelvin.write_bytes(b"kelvin")
    if ascii_k.read_bytes() != b"ascii":
        pytest.skip("this volume folds U+212A onto k")
    assert not same_place(ascii_k, kelvin)
    assert not same_place(tmp_path / "absent-k.db", tmp_path / "absent-K.db")


def _without_volume_root_index(monkeypatch: pytest.MonkeyPatch) -> None:
    """Simulate exFAT, which reports no file index for its volume root."""

    real_stat = os.stat

    def stat(path, *args, **kwargs):
        status = real_stat(path, *args, **kwargs)
        if os.path.dirname(os.fspath(path)) != os.fspath(path):
            return status
        values = list(status[:10])
        values[1] = 0
        return os.stat_result(values)

    monkeypatch.setattr(place_identity, "_stat", stat)


def test_a_volume_root_without_a_file_index_contains_its_whole_volume(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    volume_root = tmp_path.anchor
    inside = tmp_path / "data" / "ledger.db"
    share = admin_share(inside)
    if not os.path.isdir(admin_share(tmp_path)):
        pytest.skip(f"admin share {admin_share(volume_root)} unreachable")
    _without_volume_root_index(monkeypatch)
    assert observe_place(volume_root).identity is None
    assert is_at_or_under(share, volume_root)
    assert is_at_or_under(inside, admin_share(volume_root))
    own = os.stat(volume_root).st_dev
    other = next((
        f"{letter}:\\" for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
        if os.path.isdir(f"{letter}:\\") and os.stat(f"{letter}:\\").st_dev != own
    ), None)
    if other is not None:
        assert not is_at_or_under(Path(other) / "namisync-absent" / "ledger.db", volume_root)


def _exfat_volume() -> str | None:
    import ctypes

    for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
        root = f"{letter}:\\"
        name = ctypes.create_unicode_buffer(64)
        if ctypes.windll.kernel32.GetVolumeInformationW(
            root, None, 0, None, None, None, name, 64,
        ) and name.value == "exFAT":
            return root
    return None


def test_an_exfat_volume_root_contains_its_admin_share_spelling() -> None:
    # Live row, read only: nothing is created on the volume.
    root = _exfat_volume()
    if root is None:
        pytest.skip("no exFAT volume is mounted")
    if os.stat(root).st_ino:
        pytest.skip(f"exFAT volume {root} reports a root file index here")
    share = admin_share(root)
    if not os.path.isdir(share):
        pytest.skip(f"admin share {share} unreachable")
    absent = Path(share) / "namisync-absent-probe" / "ledger.db"
    assert not os.path.lexists(absent)
    assert is_at_or_under(absent, root)
    assert is_at_or_under(Path(root) / "namisync-absent-probe", share)


def test_unknown_identity_falls_back_to_spelling_inside_the_owner(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = tmp_path / "root"
    root.mkdir()
    main = root / "ledger.db"
    main.write_bytes(b"main")
    share = admin_share(main)
    if not os.path.isfile(share):
        pytest.skip(f"admin share {admin_share(main.anchor)} unreachable")
    assert same_place(main, share) and is_at_or_under(share, root)

    # A file index the filesystem does not give (st_ino 0).
    assert place_identity._identity(os.stat_result((0,) * 10)) is None
    monkeypatch.setattr(place_identity, "_identity", lambda status: None)
    assert observe_place(main).identity is None
    assert not same_place(main, share)
    assert not is_at_or_under(share, root)
    assert same_place(main, str(main).upper())
    assert is_at_or_under(main, root)
    monkeypatch.undo()

    # A stat refused for a reason other than absence.
    def refused(path, *args, **kwargs):
        raise PermissionError(5, "Access is denied", str(path))

    monkeypatch.setattr(place_identity, "_stat", refused)
    assert observe_place(main).identity is None
    assert not same_place(main, share)
    assert same_place(main, str(main).upper())
    assert is_at_or_under(main / "x.db", root)
