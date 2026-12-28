"""Whether two paths name the same file or place, by filesystem identity.

The one owner of that decision, so no caller compares path spellings: one
place has many spellings on Windows (``\\\\?\\``, an admin share such as
``\\\\localhost\\C$``, an 8.3 short name, a junction, a hard link, case).
Each answer is ephemeral evidence for one admission, read from ``os.stat``
(volume serial and file index) when asked; it is never persisted and is not
the stored ``FileIdentity``.

A path is observed from its real path (``os.path.realpath``, so links and
junctions are followed): the nearest existing ancestor's identity, plus the
remaining components folded as NTFS compares names. A path that exists is its
own identity, so a hard link is the file it links. A path that does not exist
yet is its parent's identity plus its folded name, so a sidecar that appears
later is already covered.

Identity the filesystem cannot give (a spelling the lexical layer refuses, a
stat that fails other than "not found", a zero file index, no existing
ancestor) falls back here, never in a caller, to the case-normalized resolved
logical spelling (``os.path.normcase``). That spelling answer also stands
beside identity, so a pair of spellings refused before is still refused,
except where the old comparison (``Path`` equality, ``str.lower``) equated
names NTFS keeps distinct, such as ``k.db`` and ``K.db`` with U+212A KELVIN
SIGN: those are two files and are admitted. A root whose own file index is
zero but which is its volume's root (exFAT reports none for it) contains
every place on that volume.
"""

from __future__ import annotations

import os
from collections.abc import Iterable
from dataclasses import dataclass

from .pathing import (
    PathValidationError,
    fold_path_text,
    from_extended_length_path,
    lexical_absolute_path,
    to_extended_length_path,
)


_ABSENT = (FileNotFoundError, NotADirectoryError)
# The one identity read, following links; a seam for filesystems that refuse it.
_stat = os.stat


@dataclass(frozen=True, slots=True)
class PlaceObservation:
    """One path's place, as observed now.

    ``anchor`` is the native real path of the nearest existing ancestor (the
    path itself when it exists) and ``identity`` its ``(st_dev, st_ino)``, or
    ``None`` when the filesystem could not give one. ``tail`` holds the folded
    components below the anchor, empty when the path exists. ``spelling`` is
    the fallback key: the case-normalized resolved logical spelling.
    ``volume`` is the anchor's ``st_dev``, kept even when its file index is
    unknown.
    """

    anchor: str | None
    identity: tuple[int, int] | None
    tail: tuple[str, ...]
    spelling: str
    volume: int | None = None


def observe_place(path: str | os.PathLike[str]) -> PlaceObservation:
    """Observe where ``path`` is, by identity where the filesystem gives one."""

    raw = os.fspath(path)
    try:
        native = to_extended_length_path(lexical_absolute_path(raw))
    except PathValidationError:
        # Not a path NamiSync opens; whether it is valid is the caller's own
        # admission, so only its spelling is compared here.
        return PlaceObservation(None, None, (), os.path.normcase(raw))
    try:
        real = os.path.realpath(native)
        spelling = os.path.normcase(from_extended_length_path(real))
    except (OSError, PathValidationError):
        return PlaceObservation(
            None, None, (), os.path.normcase(from_extended_length_path(native)),
        )
    current = real
    tail: list[str] = []
    while True:
        try:
            status = _stat(current)
        except _ABSENT:
            parent = os.path.dirname(current)
            if parent == current:
                return PlaceObservation(None, None, (), spelling)
            tail.append(fold_path_text(os.path.basename(current)))
            current = parent
            continue
        except OSError:
            return PlaceObservation(None, None, (), spelling)
        return PlaceObservation(
            current, _identity(status), tuple(reversed(tail)), spelling,
            status.st_dev,
        )


def same_place(
    first: str | os.PathLike[str], second: str | os.PathLike[str],
) -> bool:
    """Return whether two paths name the same file, or the same place for one."""

    return _same(observe_place(first), observe_place(second))


def file_set_member(
    path: str | os.PathLike[str],
    main: str | os.PathLike[str],
    suffixes: Iterable[str],
) -> str | None:
    """Return the first suffix whose ``main + suffix`` is the same place as ``path``.

    ``suffixes`` are the files an owner creates beside ``main`` by appending
    text to its name; the owner of those files supplies them. ``None`` when
    ``path`` is none of them.
    """

    place = observe_place(path)
    main_text = os.fspath(main)
    for suffix in suffixes:
        if _same(place, observe_place(f"{main_text}{suffix}")):
            return suffix
    return None


def folder_uses_file(
    folder: str | os.PathLike[str],
    main: str | os.PathLike[str],
    suffixes: Iterable[str],
) -> bool:
    """Would using this folder require a member of the file set as a directory?"""

    place = observe_place(folder)
    for suffix in suffixes:
        member = observe_place(f"{os.fspath(main)}{suffix}")
        # An absent member can be a future parent under another spelling of
        # the same existing ancestor. Compare whole folded components.
        if (
            member.tail and member.identity is not None
            and member.identity == place.identity
            and place.tail[:len(member.tail)] == member.tail
        ):
            return True
        if _at_or_under(place, member):
            return True
    return False


def is_at_or_under(
    path: str | os.PathLike[str], root: str | os.PathLike[str],
) -> bool:
    """Return whether ``path`` is ``root`` or inside it, however either is spelled.

    The walk starts at the path's nearest existing ancestor by its real path,
    so a junction into the root is followed, and compares each ancestor's
    identity with the root's up to the volume root. O(depth) stats. A
    volume root with no file index of its own (exFAT gives none) contains
    every place whose anchor is on the same volume.
    """

    return _at_or_under(observe_place(path), observe_place(root))


def _at_or_under(place: PlaceObservation, root_place: PlaceObservation) -> bool:
    if _spelling_under(place.spelling, root_place.spelling):
        return True
    if (
        root_place.identity is None and root_place.volume is not None
        and not root_place.tail and root_place.anchor is not None
        and os.path.dirname(root_place.anchor) == root_place.anchor
    ):
        return place.volume == root_place.volume
    if (
        place.anchor is None or place.identity is None
        or root_place.identity is None or root_place.tail
    ):
        return False
    if place.identity == root_place.identity:
        return True
    current = place.anchor
    while True:
        parent = os.path.dirname(current)
        if parent == current:
            return False
        current = parent
        try:
            identity = _identity(_stat(current))
        except OSError:
            # An ancestor the filesystem will not describe: the spelling
            # answer above stands.
            return False
        if identity is not None and identity == root_place.identity:
            return True


def _same(first: PlaceObservation, second: PlaceObservation) -> bool:
    if first.spelling == second.spelling:
        return True
    if first.identity is None or second.identity is None:
        return False
    return first.identity == second.identity and first.tail == second.tail


def _spelling_under(path: str, root: str) -> bool:
    try:
        common = os.path.commonpath((path, root))
    except ValueError:
        return False
    return os.path.normcase(common) == root


def _identity(status: os.stat_result) -> tuple[int, int] | None:
    if not status.st_ino:
        return None
    return (status.st_dev, status.st_ino)
