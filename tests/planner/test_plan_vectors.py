"""Known-answer plan fingerprint vectors for in-memory planner inputs.

M2-A9a optimizes directory cleanup and the rename pair search and must keep
every plan byte-identical: operations, order, dependency tuples, ids and the
fingerprint, and the same exception where planning raises. These vectors pin
that outcome. Each case is planned through the public ``plan()`` and compared
with a pasted literal: its operation count and plan fingerprint, or the
exception type and message. No expected value is computed by the product.

The corpus has two parts. ``QUIRK_CASES`` are hand-built scenarios whose names
say what they exercise. The seeded corpus (``CORPUS_SIZE`` cases from ``SEED``)
draws small trees over a deliberately tiny name alphabet so case-colliding
records, filter matches on files and ancestors, unsupported entries, nested
target-only directories and correspondence pairs collide often.
``_generate`` records the quirks each seed drew in ``features``;
``test_corpus_exercises_each_quirk`` keeps that census from silently thinning.
Records spell separators ``\\`` only; the generator still draws the retired
``/`` spellings so each seed's draws stay as they were.

The generator draws from ``random.Random`` with integer seeds through
``random``, ``randint``, ``choice`` and ``shuffle``. Python guarantees only the
``random()`` sequence for a seed, so a Python upgrade could change the corpus;
the vectors would then fail loudly rather than pass on a different corpus. Any
change to the generator or its constants changes the corpus too. Either way,
regenerate the table on the unchanged product commit, never on a candidate
optimization. Path keys follow the interpreter's Unicode case tables; the
alphabet is ASCII.

Regenerate from the checkout root so this checkout's ``namisync`` is imported.
The ``.venv`` lives in the main checkout; from a worktree use its interpreter.
Clear ``PYTHONPATH`` afterwards::

    $env:PYTHONPATH = (Get-Location).Path
    .venv\\Scripts\\python.exe tests\\planner\\test_plan_vectors.py
    Remove-Item Env:PYTHONPATH

It prints the ``EXPECTED`` table to paste below and, on stderr, the imported
``namisync`` path and the corpus census.
"""

from __future__ import annotations

import random
import sys
from collections import Counter
from dataclasses import dataclass, field
from typing import Callable

import pytest

from namisync.core.models import (
    CapabilityProfile,
    DirRecord,
    EntryKind,
    FileIdentity,
    FileRecord,
    MetadataSnapshot,
    Root,
    ScanResult,
    ScanScope,
    UnsupportedReason,
    UnsupportedRecord,
    VolumeEvidence,
    VolumeId,
)
from namisync.core.pathing import normalize_relative_path
from namisync.core.planning import (
    DeletionPolicy,
    FilterSet,
    MappingPair,
    MappingSnapshot,
    SyncOptions,
)
from namisync.modules.planner import plan


SEED = 0xA9A0
CORPUS_SIZE = 300
FAMILIES = ("cleanup", "rename", "mixed")

META = MetadataSnapshot(32, 100)
SOURCE_SERIAL = "5A5A0001"
TARGET_SERIAL = "5A5A0002"
SOURCE_VOLUME = VolumeId(SOURCE_SERIAL, "NTFS")
TARGET_VOLUME = VolumeId(TARGET_SERIAL, "NTFS")
STABLE = CapabilityProfile("NTFS", 100, True, False, 32767, True, True)
UNSTABLE = CapabilityProfile("NTFS", 100, False, False, 32767, True, True)

TRASH = DeletionPolicy.TRASH
ADDITIVE = DeletionPolicy.ADDITIVE
MIRROR = DeletionPolicy.MIRROR


@dataclass(frozen=True, slots=True)
class _Case:
    source: ScanResult
    target: ScanResult
    correspondence: MappingSnapshot
    options: SyncOptions
    features: frozenset[str] = frozenset()


# --------------------------------------------------------------------------
# Record constructors.


def _file(
    path: str,
    *,
    size: int = 10,
    mtime: int = 1_000,
    identity: FileIdentity | None = None,
    nlink: int = 1,
) -> FileRecord:
    return FileRecord(
        path, normalize_relative_path(path), size, mtime, identity, nlink, META
    )


def _dir(path: str) -> DirRecord:
    return DirRecord(path, normalize_relative_path(path, allow_root=True), 500, META, None)


def _unsupported(path: str) -> UnsupportedRecord:
    return UnsupportedRecord(
        path, normalize_relative_path(path), UnsupportedReason.REPARSE_POINT, EntryKind.FILE
    )


def _scan(
    side: str,
    *,
    files: tuple[FileRecord, ...] = (),
    directories: tuple[str, ...] = (),
    unsupported: tuple[str, ...] = (),
    profile: CapabilityProfile = STABLE,
) -> ScanResult:
    return ScanResult(
        Root(f"C:\\vectors\\{side}", f"vector-{side}"),
        SOURCE_VOLUME if side == "source" else TARGET_VOLUME,
        VolumeEvidence(),
        profile,
        files,
        tuple(_dir(path) for path in ("", *directories)),
        tuple(_unsupported(path) for path in unsupported),
        (),
        ScanScope.full(),
        True,
    )


def _options(
    policy: DeletionPolicy = TRASH,
    filters: tuple[str, ...] = (),
    *,
    trash_on_update: bool = True,
    propagate_source_casing: bool = False,
) -> SyncOptions:
    return SyncOptions(
        deletion_policy=policy,
        filters=FilterSet(filters),
        trash_on_update=trash_on_update,
        propagate_source_casing=propagate_source_casing,
        internal_mirror_authorized=policy is MIRROR,
    )


def _sid(index: int) -> FileIdentity:
    return FileIdentity(SOURCE_SERIAL, index)


def _tid(index: int) -> FileIdentity:
    return FileIdentity(TARGET_SERIAL, index)


def _pair(
    source_path: str,
    target: FileRecord,
    source_identity: FileIdentity,
    target_identity: FileIdentity | None = None,
) -> MappingPair:
    return MappingPair(
        normalize_relative_path(source_path),
        target.rel_path,
        target.rel_path_key,
        source_identity,
        target_identity,
    )


def _mapping(
    pairs: tuple[MappingPair, ...] = (),
    *,
    ambiguous: tuple[str, ...] = (),
    disqualified_source: tuple[FileIdentity, ...] = (),
    disqualified_target: tuple[FileIdentity, ...] = (),
) -> MappingSnapshot:
    return MappingSnapshot(
        SOURCE_VOLUME,
        TARGET_VOLUME,
        pairs,
        frozenset(normalize_relative_path(path) for path in ambiguous),
        frozenset(disqualified_source),
        frozenset(disqualified_target),
    )


# --------------------------------------------------------------------------
# Hand-built quirk cases. Each returns one complete planner input.

_NESTED_DIRS = ("t", "t\\u", "t\\u\\v", "t\\u\\v\\w")
_NESTED_FILES = (_file("t\\u\\v\\w\\x.txt"), _file("t\\u\\y.txt"))


def _nested_target_only(policy: DeletionPolicy) -> Callable[[], _Case]:
    def build() -> _Case:
        return _Case(
            _scan("source"),
            _scan("target", files=_NESTED_FILES, directories=_NESTED_DIRS),
            _mapping(),
            _options(policy),
        )

    return build


def _case_colliding_sibling_dirs() -> _Case:
    return _Case(
        _scan("source"),
        _scan(
            "target",
            files=(_file("p\\Sub\\a.txt"), _file("p\\SUB\\b.txt")),
            directories=("p", "p\\Sub", "p\\SUB"),
        ),
        _mapping(),
        _options(),
    )


def _case_colliding_files_in_desired_dir() -> _Case:
    return _Case(
        _scan("source", files=(_file("d\\f.txt"),), directories=("d",)),
        _scan(
            "target",
            files=(_file("d\\f.txt"), _file("d\\F.TXT")),
            directories=("d",),
        ),
        _mapping(),
        _options(),
    )


def _case_colliding_files_target_only() -> _Case:
    return _Case(
        _scan("source"),
        _scan(
            "target",
            files=(_file("e\\f.txt"), _file("e\\F.TXT")),
            directories=("e",),
        ),
        _mapping(),
        _options(MIRROR),
    )


def _filter_excludes_descendant_file() -> _Case:
    return _Case(
        _scan("source"),
        _scan(
            "target",
            files=(_file("k\\keep.tmp"), _file("k\\drop.txt")),
            directories=("k",),
        ),
        _mapping(),
        _options(TRASH, ("*.TMP",)),
    )


def _filter_excludes_ancestor_dir() -> _Case:
    return _Case(
        _scan("source", files=(_file("skip\\s.txt"),), directories=("skip",)),
        _scan(
            "target",
            files=(_file("skip\\inner\\z.txt"),),
            directories=("skip", "skip\\inner"),
        ),
        _mapping(),
        _options(TRASH, ("skip",)),
    )


def _target_dir_with_only_excluded_files() -> _Case:
    return _Case(
        _scan("source"),
        _scan(
            "target",
            files=(_file("only\\x.tmp"), _file("only\\deeper\\y.tmp")),
            directories=("only", "only\\deeper", "plain"),
        ),
        _mapping(),
        _options(MIRROR, ("*.tmp",)),
    )


def _filter_excludes_nested_dir_under_removable() -> _Case:
    return _Case(
        _scan("source"),
        _scan(
            "target",
            files=(_file("o\\gone.txt"),),
            directories=("o", "o\\cache", "o\\cache\\deep"),
        ),
        _mapping(),
        _options(TRASH, ("*\\CACHE",)),
    )


def _unsupported_target_in_removable_dir() -> _Case:
    return _Case(
        _scan("source"),
        _scan(
            "target",
            files=(_file("u\\w.txt"),),
            directories=("u", "u\\v", "x"),
            unsupported=("u\\v\\link",),
        ),
        _mapping(),
        _options(),
    )


def _unsupported_source_in_target_only_dir() -> _Case:
    return _Case(
        _scan("source", unsupported=("s1\\thing",)),
        _scan("target", directories=("s1",)),
        _mapping(),
        _options(),
    )


def _filtered_unsupported_still_blocks_cleanup() -> _Case:
    return _Case(
        _scan("source"),
        _scan("target", directories=("w",), unsupported=("w\\x.lnk",)),
        _mapping(),
        _options(TRASH, ("*.LNK",)),
    )


def _unsupported_on_both_sides() -> _Case:
    return _Case(
        _scan("source", unsupported=("both\\p", "Both\\P")),
        _scan("target", directories=("both",), unsupported=("both\\p",)),
        _mapping(),
        _options(),
    )


def _removal_path_equals_directory_path() -> _Case:
    return _Case(
        _scan("source"),
        _scan("target", files=(_file("z"), _file("y\\z")), directories=("z", "y")),
        _mapping(),
        _options(),
    )


def _removal_key_equals_directory_key() -> _Case:
    return _Case(
        _scan("source"),
        _scan("target", files=(_file("Z"), _file("y\\q")), directories=("z", "y")),
        _mapping(),
        _options(),
    )


def _nested_removal_key_equals_directory_key() -> _Case:
    return _Case(
        _scan("source"),
        _scan("target", files=(_file("p\\Z"),), directories=("p", "p\\z")),
        _mapping(),
        _options(MIRROR),
    )


def _excluded_subdir(parent_spelling: str) -> Callable[[], _Case]:
    def build() -> _Case:
        return _Case(
            _scan("source"),
            _scan("target", directories=("p", parent_spelling, "p\\q\\cache")),
            _mapping(),
            _options(TRASH, ("*\\CACHE",)),
        )

    return build


def _desired_and_undesired_dirs() -> _Case:
    return _Case(
        _scan("source", directories=("keep", "keep\\deep")),
        _scan(
            "target",
            directories=("keep", "keep\\deep", "keep\\stale", "drop", "drop\\deeper"),
        ),
        _mapping(),
        _options(),
    )


def _desired_by_file_parent() -> _Case:
    return _Case(
        _scan("source", files=(_file("need\\x\\f.txt"),)),
        _scan("target", directories=("need", "need\\x", "need\\y", "NEED\\z")),
        _mapping(),
        _options(),
    )


def _move_scan(
    *,
    source_nlink: int = 1,
    target_nlink: int = 1,
    target_mtime: int = 1_000,
    extra_target: tuple[FileRecord, ...] = (),
    extra_source: tuple[FileRecord, ...] = (),
) -> tuple[ScanResult, ScanResult, FileRecord]:
    old = _file("old\\f.txt", mtime=target_mtime, identity=_tid(1), nlink=target_nlink)
    source = _scan(
        "source",
        files=(_file("new\\f.txt", identity=_sid(1), nlink=source_nlink), *extra_source),
        directories=("new",),
    )
    target = _scan("target", files=(old, *extra_target), directories=("old",))
    return source, target, old


def _move_case(
    *,
    mapping_for: Callable[[FileRecord], MappingSnapshot],
    **scan_changes: object,
) -> Callable[[], _Case]:
    def build() -> _Case:
        source, target, old = _move_scan(**scan_changes)  # type: ignore[arg-type]
        return _Case(source, target, mapping_for(old), _options())

    return build


def _paired_noop() -> _Case:
    same = _file("same\\f.txt", identity=_tid(1))
    return _Case(
        _scan(
            "source",
            files=(_file("same\\f.txt", identity=_sid(1)),),
            directories=("same",),
        ),
        _scan("target", files=(same,), directories=("same",)),
        _mapping((_pair("same\\f.txt", same, _sid(1), _tid(1)),)),
        _options(),
    )


def _ambiguous_duplicate_pairs() -> _Case:
    source, target, old = _move_scan(
        extra_target=(_file("old\\g.txt", identity=_tid(2)),)
    )
    other = target.files[1]
    return _Case(
        source,
        target,
        _mapping(
            (
                _pair("new\\f.txt", old, _sid(1), _tid(1)),
                _pair("new\\f.txt", other, _sid(1), _tid(2)),
            )
        ),
        _options(),
    )


def _pair_target_assigned() -> _Case:
    taken = _file("taken.txt", identity=_tid(1))
    return _Case(
        _scan(
            "source",
            files=(_file("new.txt", identity=_sid(1)), _file("taken.txt", identity=_sid(2))),
        ),
        _scan("target", files=(taken,)),
        _mapping((_pair("new.txt", taken, _sid(1), _tid(1)),)),
        _options(),
    )


def _pairs_exceed_unmatched() -> _Case:
    source, target, old = _move_scan(
        extra_target=(
            _file("old\\p.txt", identity=_tid(2)),
            _file("old\\q.txt", identity=_tid(3)),
        )
    )
    return _Case(
        source,
        target,
        _mapping(
            (
                _pair("new\\f.txt", old, _sid(1), _tid(1)),
                _pair("gone\\p.txt", target.files[1], _sid(91), _tid(2)),
                _pair("gone\\q.txt", target.files[2], _sid(92), _tid(3)),
            )
        ),
        _options(),
    )


def _move_in_nested_target_only_dir() -> _Case:
    old = _file("a\\b\\c\\f.txt", identity=_tid(1))
    return _Case(
        _scan("source", files=(_file("f.txt", identity=_sid(1)),)),
        _scan(
            "target",
            files=(old, _file("a\\b\\other.txt")),
            directories=("a", "a\\b", "a\\b\\c"),
        ),
        _mapping((_pair("f.txt", old, _sid(1), _tid(1)),)),
        _options(MIRROR),
    )


def _correspondence_volume_mismatch() -> _Case:
    source, target, old = _move_scan()
    return _Case(
        source,
        target,
        MappingSnapshot(None, TARGET_VOLUME, (_pair("new\\f.txt", old, _sid(1), _tid(1)),)),
        _options(),
    )


def _duplicate_target_dir_record() -> _Case:
    return _Case(
        _scan("source"),
        _scan("target", directories=("x", "x")),
        _mapping(),
        _options(),
    )


def _duplicate_source_file_record() -> _Case:
    return _Case(
        _scan("source", files=(_file("dup.txt"), _file("dup.txt"))),
        _scan("target"),
        _mapping(),
        _options(),
    )


QUIRK_CASES: dict[str, Callable[[], _Case]] = {
    "quirk-nested-target-only-trash": _nested_target_only(TRASH),
    "quirk-nested-target-only-mirror": _nested_target_only(MIRROR),
    "quirk-nested-target-only-additive": _nested_target_only(ADDITIVE),
    "quirk-case-colliding-sibling-dirs": _case_colliding_sibling_dirs,
    "quirk-case-colliding-files-in-desired-dir": _case_colliding_files_in_desired_dir,
    "quirk-case-colliding-files-target-only": _case_colliding_files_target_only,
    "quirk-filter-excludes-descendant-file": _filter_excludes_descendant_file,
    "quirk-filter-excludes-ancestor-dir": _filter_excludes_ancestor_dir,
    "quirk-target-dir-with-only-excluded-files": _target_dir_with_only_excluded_files,
    "quirk-filter-excludes-nested-dir-under-removable": (
        _filter_excludes_nested_dir_under_removable
    ),
    "quirk-unsupported-target-in-removable-dir": _unsupported_target_in_removable_dir,
    "quirk-unsupported-source-in-target-only-dir": _unsupported_source_in_target_only_dir,
    "quirk-filtered-unsupported-still-blocks-cleanup": (
        _filtered_unsupported_still_blocks_cleanup
    ),
    "quirk-unsupported-on-both-sides": _unsupported_on_both_sides,
    "quirk-removal-path-equals-directory-path": _removal_path_equals_directory_path,
    "quirk-desired-and-undesired-dirs": _desired_and_undesired_dirs,
    "quirk-desired-by-file-parent": _desired_by_file_parent,
    "quirk-move-out-of-target-only-dir": _move_case(
        mapping_for=lambda old: _mapping((_pair("new\\f.txt", old, _sid(1), _tid(1)),))
    ),
    "quirk-move-update": _move_case(
        mapping_for=lambda old: _mapping((_pair("new\\f.txt", old, _sid(1), None),)),
        target_mtime=9_000,
    ),
    "quirk-paired-noop": _paired_noop,
    "quirk-ambiguous-duplicate-pairs": _ambiguous_duplicate_pairs,
    "quirk-pair-target-assigned": _pair_target_assigned,
    "quirk-disqualified-source-identity": _move_case(
        mapping_for=lambda old: _mapping(
            (_pair("new\\f.txt", old, _sid(1), _tid(1)),),
            disqualified_source=(_sid(1),),
        )
    ),
    "quirk-disqualified-target-identity": _move_case(
        mapping_for=lambda old: _mapping(
            (_pair("new\\f.txt", old, _sid(1), _tid(1)),),
            disqualified_target=(_tid(1),),
        )
    ),
    "quirk-ambiguous-source-key": _move_case(
        mapping_for=lambda old: _mapping(
            (_pair("new\\f.txt", old, _sid(1), _tid(1)),),
            ambiguous=("new\\f.txt",),
        )
    ),
    "quirk-target-identity-mismatch": _move_case(
        mapping_for=lambda old: _mapping((_pair("new\\f.txt", old, _sid(1), _tid(7)),))
    ),
    "quirk-source-nlink-two": _move_case(
        mapping_for=lambda old: _mapping((_pair("new\\f.txt", old, _sid(1), _tid(1)),)),
        source_nlink=2,
    ),
    "quirk-target-nlink-two": _move_case(
        mapping_for=lambda old: _mapping((_pair("new\\f.txt", old, _sid(1), _tid(1)),)),
        target_nlink=2,
    ),
    "quirk-pairs-exceed-unmatched": _pairs_exceed_unmatched,
    "quirk-move-in-nested-target-only-dir": _move_in_nested_target_only_dir,
    "quirk-correspondence-volume-mismatch": _correspondence_volume_mismatch,
    "quirk-duplicate-target-dir-record": _duplicate_target_dir_record,
    "quirk-duplicate-source-file-record": _duplicate_source_file_record,
    "quirk-removal-key-equals-directory-key": _removal_key_equals_directory_key,
    "quirk-nested-removal-key-equals-directory-key": (
        _nested_removal_key_equals_directory_key
    ),
    "quirk-case-dir-excluded-subdir": _excluded_subdir("p\\Q"),
}


# --------------------------------------------------------------------------
# Seeded corpus.

DIR_NAMES = ("a", "A", "b", "B", "c", "dd")
FILE_NAMES = ("f.txt", "F.TXT", "g.txt", "h.tmp", "k.dat")
FILTER_POOL = ("*.TMP", "a\\b", "B", "*\\C", "dd", "c/*.txt", "a\\*\\f.txt")


@dataclass(slots=True)
class _Generator:
    rng: random.Random
    features: set[str] = field(default_factory=set)
    next_source: int = 1
    next_target: int = 1

    def chance(self, probability: float) -> bool:
        return self.rng.random() < probability

    def spell(self, parts: tuple[str, ...]) -> str:
        return self.spellings(parts)[0]

    def spellings(self, parts: tuple[str, ...]) -> tuple[str, str]:
        """Return the canonical spelling and the retired one it replaces.

        Each separator once drew a ``/`` spelling, which records now refuse.
        The retired spelling keeps those draws and the list lengths they
        shaped, so every other seeded feature keeps its value.
        """

        retired = parts[0]
        for part in parts[1:]:
            retired += ("/" if self.chance(0.12) else "\\") + part
        return "\\".join(parts), retired

    def source_identity(self) -> FileIdentity | None:
        if self.chance(0.05):
            return None
        serial = SOURCE_SERIAL
        if self.chance(0.04):
            self.features.add("identity-serial-mismatch")
            serial = "0BAD0BAD"
        identity = FileIdentity(serial, self.next_source)
        self.next_source += 1
        return identity

    def target_identity(self) -> FileIdentity:
        identity = _tid(self.next_target)
        self.next_target += 1
        return identity

    def nlink(self) -> int:
        if self.chance(0.05):
            self.features.add("nlink-two")
            return 2
        return 1


def _with_ancestors(
    generator: _Generator, chosen: list[tuple[str, ...]]
) -> list[tuple[str, ...]]:
    result: list[tuple[str, ...]] = []
    for parts in chosen:
        for depth in range(1, len(parts)):
            if generator.chance(0.9):
                result.append(parts[:depth])
        result.append(parts)
    return result


def _generate(index: int) -> _Case:
    """Build seeded case ``index``; its family is ``FAMILIES[index % 3]``."""

    rng = random.Random(SEED * 1_000_003 + index)
    generator = _Generator(rng)
    family = FAMILIES[index % len(FAMILIES)]
    scale = 4 if index % 10 == 9 else 1
    if scale > 1:
        generator.features.add("large")

    pool = [
        tuple(rng.choice(DIR_NAMES) for _ in range(rng.randint(1, 4)))
        for _ in range(rng.randint(3, 8) * scale)
    ]
    source_share = 0.3 if family == "cleanup" else 0.5
    target_share = 0.9 if family == "cleanup" else 0.7
    source_parts = _with_ancestors(
        generator, [parts for parts in pool if generator.chance(source_share)]
    )
    target_parts = _with_ancestors(
        generator, [parts for parts in pool if generator.chance(target_share)]
    )
    # A scanner lists each spelling once; shared ancestors repeat above.
    # Seeded draws pick from the list the retired spellings left.
    source_dirs = list(dict.fromkeys(generator.spell(parts) for parts in source_parts))
    retired_dirs = list(dict.fromkeys(generator.spellings(parts) for parts in target_parts))
    target_dirs = list(dict.fromkeys(canonical for canonical, _ in retired_dirs))
    if retired_dirs and generator.chance(0.04):
        generator.features.add("duplicate-dir-record")
        repeated = rng.choice(retired_dirs)
        retired_dirs.append(repeated)
        target_dirs.append(repeated[0])
    source_keys = {normalize_relative_path(path) for path in source_dirs}
    if any(normalize_relative_path(path) not in source_keys for path in target_dirs):
        generator.features.add("target-only-dir")
    if any(len(parts) >= 3 for parts in target_parts):
        generator.features.add("nested-dir")
    if len({normalize_relative_path(path) for path in target_dirs}) < len(set(target_dirs)):
        generator.features.add("case-colliding-dir")

    # Source files, then their target counterparts.
    source_files: list[FileRecord] = []
    source_retired: dict[str, str] = {}
    seen_source: set[tuple[str, ...]] = set()
    for _ in range(rng.randint(2, 8) * scale):
        parent = rng.choice([(), *source_parts]) if source_parts else ()
        parts = (*parent, rng.choice(FILE_NAMES))
        path, retired = generator.spellings(parts)
        if parts in seen_source:
            continue
        seen_source.add(parts)
        source_retired[path] = retired
        source_files.append(
            _file(
                path,
                size=rng.choice((10, 20)),
                mtime=rng.choice((1_000, 1_000, 9_000)),
                identity=generator.source_identity(),
                nlink=generator.nlink(),
            )
        )
    nested_sources = [
        record for record in source_files if "\\" in source_retired[record.rel_path]
    ]
    # This draw once added a "/" respelling of one nested source. The scan
    # no longer holds it, but its draws stay: it still seeds a target
    # counterpart and remains a candidate old path for a pair.
    drawn_sources = list(source_files)
    respelled: FileRecord | None = None
    if nested_sources and generator.chance(0.04):
        respelled = _file(rng.choice(nested_sources).rel_path, identity=None)
        drawn_sources.append(respelled)

    # Each target file's retired spelling, in step with target_files.
    target_files: list[FileRecord] = []
    target_retired: list[str] = []
    counterparts: dict[str, FileRecord] = {}
    for record in drawn_sources:
        if not generator.chance(0.5):
            continue
        parts = tuple(record.rel_path.split("\\"))
        if generator.chance(0.2):
            generator.features.add("case-mismatch")
            parts = (*parts[:-1], parts[-1].swapcase())
        path, retired = generator.spellings(parts)
        counterpart = _file(
            path,
            size=record.size,
            mtime=rng.choice((record.mtime_ns, record.mtime_ns, 5_000)),
            identity=generator.target_identity(),
            nlink=generator.nlink(),
        )
        target_files.append(counterpart)
        target_retired.append(retired)
        if record is not respelled:
            counterparts[record.rel_path] = counterpart

    for _ in range(rng.randint(1, 6) * scale):
        parent = rng.choice(target_parts) if target_parts else ()
        path, retired = generator.spellings((*parent, rng.choice(FILE_NAMES)))
        target_files.append(
            _file(
                path,
                mtime=rng.choice((1_000, 9_000)),
                identity=generator.target_identity(),
                nlink=generator.nlink(),
            )
        )
        target_retired.append(retired)
    if target_files and generator.chance(0.2):
        generator.features.add("case-colliding-file")
        base = rng.choice(target_files)
        parts = tuple(base.rel_path.split("\\"))
        path = "\\".join((*parts[:-1], parts[-1].swapcase()))
        target_files.append(_file(path, identity=generator.target_identity()))
        target_retired.append(path)
    if retired_dirs and generator.chance(0.05):
        generator.features.add("file-at-directory-path")
        path, retired = rng.choice(retired_dirs)
        target_files.append(_file(path, identity=generator.target_identity()))
        target_retired.append(retired)

    target_unsupported: list[str] = []
    source_unsupported: list[str] = []
    if target_parts and generator.chance(0.35):
        generator.features.add("unsupported-target")
        for _ in range(rng.randint(1, 2)):
            target_unsupported.append(generator.spell((*rng.choice(target_parts), "link")))
    if generator.chance(0.2):
        generator.features.add("unsupported-source")
        parent = rng.choice([(), *target_parts, *source_parts])
        source_unsupported.append(generator.spell((*parent, "placeholder")))

    # Correspondence pairs.
    rename_share = {"cleanup": 0.15, "rename": 1.0, "mixed": 0.5}[family]
    pairs: list[MappingPair] = []
    ambiguous: list[str] = []
    disqualified_source: list[FileIdentity] = []
    disqualified_target: list[FileIdentity] = []
    target_keys = {record.rel_path_key for record in target_files}
    if generator.chance(rename_share):
        for record in source_files:
            identity = record.file_identity
            if identity is None:
                continue
            if record.rel_path in counterparts:
                counterpart = counterparts[record.rel_path]
                if generator.chance(0.3):
                    generator.features.add("paired-noop")
                    pairs.append(
                        _pair(record.rel_path, counterpart, identity, counterpart.file_identity)
                    )
                continue
            if record.rel_path_key in target_keys or not generator.chance(0.7):
                continue
            generator.features.add("move-pair")
            if source_files and generator.chance(0.08):
                generator.features.add("pair-target-assigned")
                chosen = rng.choice(drawn_sources)
                old_path = chosen.rel_path
                old_retired = (
                    old_path.replace("\\", "/")
                    if chosen is respelled
                    else source_retired[old_path]
                )
            else:
                parent = rng.choice([(), *target_parts]) if target_parts else ()
                old_path, old_retired = generator.spellings(
                    (*parent, f"old{len(target_files)}.dat")
                )
            old_identity = generator.target_identity()
            if generator.chance(0.05) and target_files:
                generator.features.add("target-identity-duplicate")
                shared = rng.choice(target_files).file_identity
                old_identity = shared if shared is not None else old_identity
            old = _file(
                old_path,
                size=record.size,
                mtime=rng.choice((record.mtime_ns, record.mtime_ns, 7_000)),
                identity=old_identity,
                nlink=generator.nlink(),
            )
            target_files.append(old)
            target_retired.append(old_retired)
            pair_target: FileIdentity | None = old.file_identity
            if generator.chance(0.2):
                pair_target = None
            elif generator.chance(0.1):
                generator.features.add("target-identity-mismatch")
                pair_target = generator.target_identity()
            pairs.append(_pair(record.rel_path, old, identity, pair_target))
            if generator.chance(0.2):
                generator.features.add("duplicate-pair")
                path, retired = generator.spellings(("dup", f"old{len(target_files)}.dat"))
                other = _file(
                    path,
                    size=record.size,
                    identity=generator.target_identity(),
                )
                target_files.append(other)
                target_retired.append(retired)
                pairs.append(_pair(record.rel_path, other, identity, other.file_identity))
            if generator.chance(0.08):
                generator.features.add("disqualified-source")
                disqualified_source.append(identity)
            if generator.chance(0.08) and old.file_identity is not None:
                generator.features.add("disqualified-target")
                disqualified_target.append(old.file_identity)
            if generator.chance(0.08):
                generator.features.add("ambiguous-source-key")
                ambiguous.append(record.rel_path)
        if target_files and generator.chance(0.2):
            generator.features.add("pairs-exceed-unmatched")
            for offset in range(rng.randint(1, 3)):
                stray = rng.choice(target_files)
                pairs.append(
                    _pair(f"gone{offset}.txt", stray, _sid(9_000 + offset), stray.file_identity)
                )
        rng.shuffle(pairs)

    # Keep the first record of each exact spelling, then rarely repeat one
    # drawn from the list the retired spellings left.
    seen_retired: set[str] = set()
    drawn = [
        record
        for record, retired in zip(target_files, target_retired, strict=True)
        if not (retired in seen_retired or seen_retired.add(retired))
    ]
    kept: dict[str, FileRecord] = {}
    for record in drawn:
        kept.setdefault(record.rel_path, record)
    target_files = list(kept.values())
    if drawn and generator.chance(0.03):
        generator.features.add("duplicate-file-record")
        target_files.append(kept[rng.choice(drawn).rel_path])

    source_volume: VolumeId | None = SOURCE_VOLUME
    if pairs and generator.chance(0.05):
        generator.features.add("correspondence-volume-mismatch")
        source_volume = None
    target_profile = STABLE
    if generator.chance(0.04):
        generator.features.add("unstable-identity")
        target_profile = UNSTABLE

    patterns: tuple[str, ...] = ()
    if generator.chance(0.4):
        generator.features.add("filters")
        patterns = tuple(
            rng.choice(FILTER_POOL) for _ in range(rng.randint(1, 2))
        )
    policy = rng.choice((TRASH, TRASH, MIRROR, MIRROR, ADDITIVE))
    generator.features.add(f"policy-{policy.value}")
    options = _options(
        policy,
        patterns,
        trash_on_update=generator.chance(0.7),
        propagate_source_casing=generator.chance(0.3),
    )

    return _Case(
        _scan(
            "source",
            files=tuple(source_files),
            directories=tuple(source_dirs),
            unsupported=tuple(source_unsupported),
        ),
        _scan(
            "target",
            files=tuple(target_files),
            directories=tuple(target_dirs),
            unsupported=tuple(target_unsupported),
            profile=target_profile,
        ),
        MappingSnapshot(
            source_volume,
            TARGET_VOLUME,
            tuple(pairs),
            frozenset(normalize_relative_path(path) for path in ambiguous),
            frozenset(disqualified_source),
            frozenset(disqualified_target),
        ),
        options,
        frozenset(generator.features),
    )


def _corpus_id(index: int) -> str:
    return f"{FAMILIES[index % len(FAMILIES)]}-{index:03d}"


def _case(case_id: str) -> _Case:
    builder = QUIRK_CASES.get(case_id)
    if builder is not None:
        return builder()
    index = int(case_id.rsplit("-", 1)[1])
    assert _corpus_id(index) == case_id
    return _generate(index)


def _case_ids() -> list[str]:
    return [*QUIRK_CASES, *(_corpus_id(index) for index in range(CORPUS_SIZE))]


def _outcome(case: _Case) -> tuple[int | None, str]:
    """Return (operation count, fingerprint) or (None, "Type: message")."""

    try:
        result = plan(case.source, case.target, case.correspondence, case.options)
    except Exception as error:  # the vector pins the refusal
        return None, f"{type(error).__name__}: {error}"
    return len(result.operations), str(result.fingerprint)


# --------------------------------------------------------------------------
# Pasted expectations, generated once from the unchanged product (f99463ef).
# Each M2-A9c behavior fix re-pins only the rows its commit lists as changed.

EXPECTED: tuple[tuple[str, int | None, str], ...] = (
    ("quirk-nested-target-only-trash", 6, "c827874ba86fceb9ebd73420b77889b69988c67b21b5f89e0c539dadf802c295"),
    ("quirk-nested-target-only-mirror", 6, "6bfa7381b87b5e30dd11d455af9a78595b7c7970382c574bddfa059a6745284d"),
    ("quirk-nested-target-only-additive", 0, "c2ea1f2ded2f445945f87eaffb415ae1abd64396dddffd682bb9090154cdf263"),
    ("quirk-case-colliding-sibling-dirs", 5, "a75b8299d2873fd2a693498fdde2fb9fb44e918e5875e0985f2c61e5f3bcbc96"),
    ("quirk-case-colliding-files-in-desired-dir", 1, "5cab8c703c308f12ea5f989cf8ac7a97ca439159bc1ac20ef573a75b4c8c4b9b"),
    ("quirk-case-colliding-files-target-only", 3, "4d388f7718e215a3db8178c1330c4306b6d5bddb5b90c2f7168ef73382e61fc1"),
    ("quirk-filter-excludes-descendant-file", 1, "d94a432dc6ea220c7539681d14c9642c980950c82dec1842f54e8acb73eec0ea"),
    ("quirk-filter-excludes-ancestor-dir", 0, "2ef62de2c0bab8ed4c7a30690699a55fb6b3e4c475b42c6752a65d445f451d29"),
    ("quirk-target-dir-with-only-excluded-files", 1, "736c8c472b0e05ac2d8686a0ee6b847b5b24ed7bbf8aab649186a1f4e66d60ba"),
    ("quirk-filter-excludes-nested-dir-under-removable", 1, "81d637285a106ef02c3ade3a9549ec15eff2fd94b271bcc429786ea9bde24b1a"),
    ("quirk-unsupported-target-in-removable-dir", 3, "acff1bc7a49a791d895cd50d43f0c6453743fd3c065a7f6df2cd8a1a62f22bb1"),
    ("quirk-unsupported-source-in-target-only-dir", 2, "e861f1561ea676e7251eb809110461d061a8bdafc608a0ef93bd50cf5699f9ba"),
    ("quirk-filtered-unsupported-still-blocks-cleanup", 0, "85c90958b7859d3933bf0ab9e0a1eccd3de30898ad3db279f54ce8a0539ba871"),
    ("quirk-unsupported-on-both-sides", 2, "0af4144014ff7a809a8f8a9373ad8f28622039017ac42e10deb64c3d2b4e0112"),
    ("quirk-removal-path-equals-directory-path", 4, "fd4d36af4682aad7950f330f49a4830a34a00aa2ca216a2e564a11142014e648"),
    ("quirk-desired-and-undesired-dirs", 3, "2cd269c26ede280232f32a4f16c3548fb772576050816933f0de66944cfbde09"),
    ("quirk-desired-by-file-parent", 3, "cb5fd1b719e3c62f8e0ce3daae42aa03a507a1a16d6a1239f74a12de05e1538e"),
    ("quirk-move-out-of-target-only-dir", 3, "fba0ceb7a1886713c92ece792e90a0475ba4d2e0af9f8379930baea3e68977c4"),
    ("quirk-move-update", 3, "b2fa15e89b4dd903441c6374f7d62cfa1cfc94f5c2e87163cc525985817f0c91"),
    ("quirk-paired-noop", 1, "c92a28b0ccf709fcc16ea7c326bec5dd4af9ec387d76d7c68e6aabb61eb029b5"),
    ("quirk-ambiguous-duplicate-pairs", 5, "b4ecc73da934befc17bc449601691f92f766ef6d56414d0392504fec1bfdb208"),
    ("quirk-pair-target-assigned", 2, "e0e4508ec59995ee45c96ff113d174b9f5cbd8e8ad2833ba9d10b05ace53f7cf"),
    ("quirk-disqualified-source-identity", 4, "53a3e17de1e0bdd451d84073014dfa02562300f8552e2f1b83deb3d1da75ff40"),
    ("quirk-disqualified-target-identity", 4, "53a3e17de1e0bdd451d84073014dfa02562300f8552e2f1b83deb3d1da75ff40"),
    ("quirk-ambiguous-source-key", 4, "53a3e17de1e0bdd451d84073014dfa02562300f8552e2f1b83deb3d1da75ff40"),
    ("quirk-target-identity-mismatch", 4, "53a3e17de1e0bdd451d84073014dfa02562300f8552e2f1b83deb3d1da75ff40"),
    ("quirk-source-nlink-two", 4, "91d24c608f3f414361055ffdefe7e02e95e1ee46bd71c5002dfe2bc39cc296f6"),
    ("quirk-target-nlink-two", 4, "8e487e8cb8f04b2e0995f7f62f79277352a3f8f5e69d3cbcbd95a68b31fbf2ce"),
    ("quirk-pairs-exceed-unmatched", 5, "63dc74888305f82b9daa16e881cef1fa3c50b9859e43295d262863fdc8f8e993"),
    ("quirk-move-in-nested-target-only-dir", 5, "c6b590e0775c1035bce5024c017d3198120d6031d88ee56b93e70c1e9891fe16"),
    ("quirk-correspondence-volume-mismatch", 4, "53a3e17de1e0bdd451d84073014dfa02562300f8552e2f1b83deb3d1da75ff40"),
    ("quirk-duplicate-target-dir-record", None, "ValueError: duplicate operation id"),
    ("quirk-duplicate-source-file-record", None, "ValueError: destination policy assigned a source more than once"),
    ("quirk-removal-key-equals-directory-key", 4, "c8fe5a04e446ec99d0a935cd678650bd3936ac9008c26d0fdaf9b04ce63e75b1"),
    ("quirk-nested-removal-key-equals-directory-key", 3, "656d16de7748b48ed0fa703c7b3adc6558482c65dce4eca98cbe630edae5ce15"),
    ("quirk-case-dir-excluded-subdir", 0, "ea14436139fa179c85e41be23dfb33fd09e757640965495a47011887c51f3fb4"),
    ("cleanup-000", 10, "87de841c1f89985ba930c2a0467f2bfc9aec12152feb7f2e1cf35c5baf9a4c8b"),
    ("rename-001", 15, "4de2470dcd08c8d390db3e893d844db99d01f0b6e71422295a2446472781632d"),
    ("mixed-002", 2, "1315c4d45e4bf8709070b32e1e747452b2b64041a03ed6efe6cb8c9055e87447"),
    ("cleanup-003", 4, "d5bf88c4a64ddcac08cbccd2990565743537027c237f1bff2db431cd8dc6c392"),
    ("rename-004", 11, "80fcfcc4543518297dd6fe9b8726ffc4ad3ec922d8d5e402b6351e3163ff0631"),
    ("mixed-005", 9, "185b81da3099e38222fc633fbf70dd12b4fa1c79457df2fe1719a69daa2fd520"),
    ("cleanup-006", 12, "109d04f4461900ef9e0265614a1a90ee74aa59ce909ce789975844eba17e692b"),
    ("rename-007", 15, "41248fef7cc8935e41575a0a90e067ec22ac743333a14e4db44fde9d185760c1"),
    ("mixed-008", 12, "5a6f2d63a5a7b8b6c886d97d55481f784cd10828e4fdac33321c6c07607e3675"),
    ("cleanup-009", 30, "c3fd3abdc80e11d3bfe24ef431bf1fa15571172b509ddcbb3cb3254026d31946"),
    ("rename-010", 18, "d975f944c94bf96932fdb5ccb65793fb09a38db293f73f1ea5c17b4395d33d75"),
    ("mixed-011", 8, "daa2ce14088941c486491ba722c6a3e8c7a227741cd2f5fe031d252b0cfd0b59"),
    ("cleanup-012", 11, "dd076a921e34b8aa902cfb6a7fc411aef5888106bb6388f93cd70a8b6d6ea374"),
    ("rename-013", 16, "99c8a97639a9d52e544b4a464813b5314180cc8a1f5c5f370789b748ff281bc9"),
    ("mixed-014", 15, "4584bffbc7cf99ee9e4374e5aa0593d4a5d557be0cad9440f5cf0c75c2713ec9"),
    ("cleanup-015", 4, "12a2facf9f4bc6cf0bdfb67c43ba8d732d30c04550afe4de392dc7e655b31d5d"),
    ("rename-016", 13, "10a0d83f829bc6f4d8ff589d6c7d0c9332ad3eebed037e53c127855fafa4b0d2"),
    ("mixed-017", 16, "85e4cb6cc5232bc6c16ca61304b15630b30150db2f31c5d5887d1f0ad4576d2d"),
    ("cleanup-018", 13, "756a4015831d2df93c5c1c04fe0d56e27d520027e7e7e4688659c52699334f89"),
    ("rename-019", 28, "5e4c7b6dd15b4af9ab692d6979353df5c2cc4e2eed55bc8709c3454789098b01"),
    ("mixed-020", 15, "213e767f2850c314ca2f80e1a4fd9cc4b5f334fb7642ef0d4eadf8c86d9d9427"),
    ("cleanup-021", 6, "4f6e2255d23ebb39ee791d5ed1e90bee676cbd9acb95065adab457f663063ee6"),
    ("rename-022", 20, "b790cff7c131437562e361c5dd8afd83e54b3a9ef77050a8e8b6ad8861bbe842"),
    ("mixed-023", 19, "ef2947f24251be2985b3d768e5e1c5ad8fb306888bf93314f278e294f8c05af0"),
    ("cleanup-024", 9, "5098d15697584b26f97332700428328c4136921980de85c0a04f44ec1c9ba0b0"),
    ("rename-025", 19, "075115807fde9255f90e709b86f771a3df8768f3c12d20e63352ac24a65c6587"),
    ("mixed-026", 15, "da164f81ce7b8cb42b4c8556b125ff37154b9144693332b88f5f95e3abe3af79"),
    ("cleanup-027", 3, "55a3bd85ecc746a48ce476fc4948a6d81fa18dfd63b7491d7e8665968803ff4e"),
    ("rename-028", 3, "76e425cc9eb042f3ccfda6408eae69f8f28a71b2a23158ab8377396f65cf6836"),
    ("mixed-029", 50, "3e9171338d9193ce83b9dba90f7267a6aff83777bb51f793ebc884245fc4912f"),
    ("cleanup-030", 10, "7629554e2657b47de7b9e1ac0dc78bee0006d9d3a8e17a99ddae34a28910e43b"),
    ("rename-031", 15, "b49e4c286a8c0710e88f81c9251472a6707acf4e14d88db30486b5352c8dbe66"),
    ("mixed-032", 10, "55f191e39ee8add2f4a5252fbd8475e01bef3020946529c5eae595f95dbc0c77"),
    ("cleanup-033", 4, "3ff53da5974da842c51e4c79b571af2d1a58c60d53055565f3574424a9e1e1de"),
    ("rename-034", 4, "950b825208dd5e5f24cf285b988da605ec5beee743cc8c1033da2c3bebe8c609"),
    ("mixed-035", 2, "b1e7fcbd2f6cd4a2bc579e6108701d0e630b1fd03a6e50ef96340a000b7ca366"),
    ("cleanup-036", 14, "9b109d5a0683ec84df9f2f2dfc2ecc312c2676cea2af1d8021e1ccac7a4b37f0"),
    ("rename-037", 10, "d716bf0a10f58d59ae6b94db72fb6b3c584d5cc126c914b1edd9f8070635c734"),
    ("mixed-038", 7, "667ef4f8be9aae623e43110fe53c4e8f2a2d43202a106648b9cd8c1c118f0ea4"),
    ("cleanup-039", 39, "5f7a068bd988bd33495eaaa0800519b9aa043c58dcb4c6b83b4ad0fac45916b1"),
    ("rename-040", 6, "7a6d597b6e8c6976b648cea9c6e1f28a645fd220ecd09974e229e90eee32a015"),
    ("mixed-041", 12, "3a8c656c7b2e0d29fa60ffc189a7662cd915cf20eb37e8af6510201843bc50db"),
    ("cleanup-042", 7, "4a3e02a147e9c5a5d14affa23db54419120c17da26e3ef4f4f1860815e99b785"),
    ("rename-043", 1, "4a5e6ce6f70e721840ff2fa08367e7f3b4f41a3de08ec6f924e607aacfecd64f"),
    ("mixed-044", 2, "629f34284198d51c02cec2a566b307c9797655bcaf56501d1ee4b42faab36c3c"),
    ("cleanup-045", 4, "d419a91d821fa8c1d53691246e52a1dea26f0cc73ce94b34527c94049fa6d7a0"),
    ("rename-046", 11, "6d0b554886ef9ebbc4a5b3a1fc8cc2bc56d48629563959b499e9d1fa7cf6d6a5"),
    ("mixed-047", 12, "c3dbf2af1a8dd000c7c8fda41dcf626d613af70d098dc821735efcaa45b3b568"),
    ("cleanup-048", 12, "0289119195fd98044fcbad588f1bce1857b95cb3c0601f970de1313a01ad9306"),
    ("rename-049", 38, "25f3a23d7f38e1d817ab6820b30cee29ae5d8304aa4251d5018e8952672453c6"),
    ("mixed-050", 15, "1c9cbea8b6ab769d66f90f0e2680083b00dee9d8a8eecd0e36dc871de3673756"),
    ("cleanup-051", 17, "4f486582eb98b8ab891992dc003b9fcabb64253184101204dc896b8d47854b04"),
    ("rename-052", 20, "654e6ea78b3f4fd66a658a74c59d31a2260dd4fd602ce7d2b4f3f575a8af4c58"),
    ("mixed-053", 15, "17c6db1a7bf3b30b274a5ded88cf106a31048febd095b82316a45cf9cf9bb805"),
    ("cleanup-054", 4, "9f155a62d43095af2a747944232eb436c80e2e9f28ac319768ce4d9b1349b915"),
    ("rename-055", 14, "edebdd26efcfafbd6793865ebc41866c4bfc1403fd144487705030c8cb602c48"),
    ("mixed-056", 18, "dd1029f27835a0209768701ae08d0cbfcbbe93617500665b173aaed49fc15b34"),
    ("cleanup-057", 15, "18835e756cde153c7ba29678ec4344ab3387f81505d1136f8a42b826d1f42327"),
    ("rename-058", 20, "a887efa7d6abcd8893e42613653faad2c98a24670011519046ea5079db1b3385"),
    ("mixed-059", 44, "1db0891c89a7b53e8169cc8d12855573c775f33d96492151fef4ecc6d96497eb"),
    ("cleanup-060", 11, "baa7d915c68078c42609ecf6d28db7eb2f3acd93e5154b6c3b954ce5711456d8"),
    ("rename-061", 15, "7e5eb612474a8b993708a1a04ee55debc730aa3d6c662315246dd7033b05c9e0"),
    ("mixed-062", 14, "b24ae2fe2ab4978ac5ecbf5d4d60ac896a4a5abecbd445a631e9035032994325"),
    ("cleanup-063", 19, "1da9ab47db593b7335adb0c1f3122f2ca3e2092dc444f79a7cce0dbafe2d3c7e"),
    ("rename-064", 14, "dc22bc2dad8ed0e73559b66ae64e298350f0aec6aa0469a822a97ce74078cbb7"),
    ("mixed-065", 9, "ee9a557fc8d9136918e097f0792b7735fa07f8f3e4767e672b58cd11476172d7"),
    ("cleanup-066", 13, "305f5bdecccfd9951ef72b49e427d05b5220dbbda9f05f2a903ea9a610d9c7c7"),
    ("rename-067", 18, "202b6268ad5a782590455f74c504273a4137f9b30791dc4ddf1d3c59485ad33f"),
    ("mixed-068", 14, "8f4f630ffcb1d2611129b0d6fae2e3216f8c4ba50f16aa0d422e6657a1d39176"),
    ("cleanup-069", 61, "6fe0b0770fca1aac2e4c7ceefc2cc55a834c70a580e631fbc2e1492ab58460f2"),
    ("rename-070", None, "ValueError: duplicate operation id"),
    ("mixed-071", 9, "5acbe89e3e97c1679bd3d29d36a3ee9242561ad2f24bcc97e36e76716e813305"),
    ("cleanup-072", 14, "ce1cf09966800db1b6c9d86ebdf971d5972b5fca0722fd88a4d29f7ec4ff85b3"),
    ("rename-073", 12, "0b840cee4a756a6080c701674e2e2fd5294d712e8840dc187bc1197bebbe7efa"),
    ("mixed-074", 11, "99f25e29292318f10c6a3a28b63032e8149d4b5388ad347db6e9aaac1b308f8c"),
    ("cleanup-075", 11, "d9b0982afca4fc9310d37f7087d1838536013dbdbfcbb8305ce93e354f8d51fd"),
    ("rename-076", 8, "e88a63f0d8907042cc115b7c01f49cc913b0816f856825f3e65165c5957ebee1"),
    ("mixed-077", 8, "dff7dc8d1147b7ae91f2d6fcaa90f3b709d2954e27635fb2d7ef5acaf56de6c8"),
    ("cleanup-078", 2, "6498052609b71f29eacaa77150e88fc8f4e333b68ce741bac2a2b22ac234b4d5"),
    ("rename-079", 35, "652418338fdbeea30b2601687eca6e5dba1745d69b50f2b4ea6b794271cf70c3"),
    ("mixed-080", 21, "80150d7a0271ed26cf008bc3a17d96a40f4507e531d3d07fa9636422e068f0e1"),
    ("cleanup-081", 19, "f509f20a07f727a8b8d977e924d1388a2907df0eacbe0ebec1b15ac2ffd0624a"),
    ("rename-082", 10, "84142adf2f5ce6f936778f1e928d329d1e74fc01fbc247608b6315c77c615258"),
    ("mixed-083", 12, "e2f75d2647c5563b9f43f250f2249dd8977f9805a13b27e285cfb49d64892fd0"),
    ("cleanup-084", 16, "8a43bb2d17f5aa86e5461c5373aef0dd0af240461006c91fc1591010ba60fdc4"),
    ("rename-085", 4, "fd00d035a59e9e3d82603ce0f55f36ee2cce53a3b3c423f62238239c4d1a61b6"),
    ("mixed-086", 13, "60b9f0a9359e502782741d257dc8efd9a561421ef69f27f07db08d9b280322bf"),
    ("cleanup-087", 16, "745099b855281e217f1b91d628f88c39413f5f1f4a4a68559c41e1a4f3cf8d0a"),
    ("rename-088", 14, "5cd13878a892db597a162f15ecbdb45b4004b47106d2bfb63325c3dd8d28e56d"),
    ("mixed-089", 40, "7a2f65542234b004327e2e865b4fb3f53b900f5b5ea46d31c56c411b165df268"),
    ("cleanup-090", 12, "6204cb825316e9682acc555f3ffd5f0b8a8e073062896a73e6aed52d983154f6"),
    ("rename-091", 12, "3cb241e3fb00e6bea44a0ca3d7a882d20adc6501133406d862df966fbff25315"),
    ("mixed-092", 11, "83459ab4d12fc89954011ad976663be98fc37bc0b249cec3eac91e24ab2f8b30"),
    ("cleanup-093", None, "ValueError: duplicate operation id"),
    ("rename-094", 14, "538170c4605f3fd03f670bdf25ad022e40f8127fd20566b1d038bd428de0def9"),
    ("mixed-095", 9, "5545e9e0d23f9de51eff4656d37791dd0120cd1bb834efe227635f761a55713c"),
    ("cleanup-096", 12, "54e7aaa6ffb3fda88848f499b40e94aa416f187817d27362b2e7e22d6e67b279"),
    ("rename-097", 21, "424fed73611e5bf7e3cfcdb7aa12b5384923ed93e22fddebf26a197a2ae16ada"),
    ("mixed-098", 4, "254831b07e13e29df784e47fd4023a3509def061227958c3c98591687c89a649"),
    ("cleanup-099", None, "ValueError: duplicate operation id"),
    ("rename-100", 7, "37a779880e7090189ac8d12f73a090d5e8e1ba9a90d2605d99151e3492c3047c"),
    ("mixed-101", 4, "2f13a082e48b97fee730a1ef2dc7c47145132caac2856caa5d4877b16aae2a26"),
    ("cleanup-102", 13, "fc353ef33e097bccccde8c343b9428c810c98aadf329360b77fda82865e2bb98"),
    ("rename-103", 8, "4a184c3369d8e541322b434380324403bd7a07dacdb9d2a16b9448d031cf9aa1"),
    ("mixed-104", 4, "783772bc657dc5ec40459467c20560259a6d80666d5a9af94d5358877f068cdc"),
    ("cleanup-105", 5, "720439021b7ab0bfd7654ca5ffc865a0b5bc82aa0d1ba38bc4ee8b9ca5f0a15b"),
    ("rename-106", 14, "44c98c2a744ceb6572f03c2a8aa97c1ee8c536e109e560efb2bb07e221fb5975"),
    ("mixed-107", 17, "90587abfcec57ef96dca010dd0e939c846e4c2b8bf076ab780ffab6259299659"),
    ("cleanup-108", 5, "dc57c044572f76e1dc298232e234ececf92877abf7e377fb2f9900c1735e6b07"),
    ("rename-109", 31, "26f941d085b726b3690556ec664581831dcea7046153cfa0d6f1846d1cdf2790"),
    ("mixed-110", 2, "01ee7bd59250aabdc68b2ae9be7d1153f0b21190243b0be50c77876627d5e8c8"),
    ("cleanup-111", 7, "fe79fc64bba097b0977bf427afc587edde0779a952c64de0f696c0a56d64419a"),
    ("rename-112", 10, "3dd1578791fce367b4aaf12e789e312bca4643b3f0b930fd70fc1d89f5bf8cd2"),
    ("mixed-113", 13, "708775b216b849e8e0ea25372d7e8e1cb828399847d9a52b10b90055ff6fa92d"),
    ("cleanup-114", 8, "9816a98804105536aad4cee8d7211440a56d54a5315ff056a54d9eacba85d98c"),
    ("rename-115", 10, "ab3b5ab56246fbc8cb9e0926ed6eba79a37a94e2907d9d0ef8af41ad782c5ac3"),
    ("mixed-116", 9, "cfa8172fea557714ce2464c35f917abb870419b1059b857278d89b45c664ac0e"),
    ("cleanup-117", 10, "866070085a6985880bcab9fefb76e1dee3ffab49ce95080bf62165b8fdda5c9e"),
    ("rename-118", 5, "e112b4b6a086bed3b050dda1a10f6b406b2ba81df55eb3ac90451b29a0f61db1"),
    ("mixed-119", 34, "716bfd4c289d5b7da05d0fe60c609f096370c190f4e46fe4c449510f2a20eb71"),
    ("cleanup-120", 12, "5293767082944e03a62d657c765364ef4e7c610135012df8fdb689e233d9034d"),
    ("rename-121", 12, "10121524ef5f109a9248328cb9cd269895928e1219d0565b56a6b04ebd7752aa"),
    ("mixed-122", 17, "edf60bd6f4b858f251bd41bd1c6336ee7f42abf551b19f15be2d49bef99f1121"),
    ("cleanup-123", 15, "1aaf522d23e834e160644181f58ac57f783bc1dea71e9e8c226e9455c931c487"),
    ("rename-124", 1, "75d6dd8f1cabb9ecaaace2dafc92d45f02083b3040cbeaf4331d1cf178977464"),
    ("mixed-125", 13, "ff6d1921be4400d336a10a324253d524a5b623775c4bcd1843b1b844733a4f78"),
    ("cleanup-126", 4, "13ff30bd718dfc01bef2fe4589eb641f3282794c757786337dfdd73e74abd86d"),
    ("rename-127", 8, "d2ec8877b6db86d7df2d8f66b59a36515feff095ceb0145074f16bd0ddd53d96"),
    ("mixed-128", 5, "52cc17e023274b2e58dd98c4fc4604773b98930b398fb462daf684bba5dc3bb8"),
    ("cleanup-129", 10, "9623e6a645ed3f8e0933957a9c3eb95a7ecca2be97661a155842e54ab10b361a"),
    ("rename-130", 17, "5eb3bc6a931f7425906afdc5a37c72f46a9ea1241e22a9efa4299fa593d5a25a"),
    ("mixed-131", 7, "841928f32aa647d73c45ae5e2892a88d1c725fe956df278aa3c5f0428fb7c46a"),
    ("cleanup-132", 19, "38f34864d83536492ffc4ba615adfb6fb2c05dead5dacd6a3480e96597b3fd0b"),
    ("rename-133", 10, "0dfef49be7182cedae98c5d6fa7da0290aae275e2ba937d8ed0a3f82bcaf1c6b"),
    ("mixed-134", 17, "a72c5d9579d504b9341ed5b31824ebcc1c7b35bbb72b443963204878367cf784"),
    ("cleanup-135", 10, "a4b1593592b9c949892836091ae4166a335b117df8c7a11070f9fc659ced27ab"),
    ("rename-136", 14, "527920f49c5a68b7ce011f5d89c1f962006ebeecdaf85832c9f744438392e77d"),
    ("mixed-137", 15, "ffa745e9665bd1fc894ea5378bd35572c618b92f75d59eeeffcc60e0e3eaef3e"),
    ("cleanup-138", 11, "8a5cf170ea70d1ce32ca613f253077145e04f6db8495ab59ffb302cca2da745a"),
    ("rename-139", 21, "42a78a7e11bf8caec9dfb0d71223512fc5a1763cd49df5285f277e1db0966a02"),
    ("mixed-140", 13, "c591e77cf713ee4c40d31f38f8a5f6cba0cc25a2b804b40fe7ca44e0b0ef6492"),
    ("cleanup-141", 10, "2d98c9c97dd03583caa1a7bf26cdb1dbf9996295fa97be7e37246e97b567a93d"),
    ("rename-142", 15, "2ba909f571761a402ff0912a4ef6bbea40c3bfcd12f0967ac21d41f5dbac3d86"),
    ("mixed-143", 8, "e4620ed8a0b4716626fb61aacd58fa92b7affd571e0b40340e2900810c658484"),
    ("cleanup-144", 11, "3e4d42da61ae0e97915512e6a1637c24ea8e8b3dd32b459d026452f1f6fe92c2"),
    ("rename-145", 13, "2e452bdf8d9853ecf00bbb7bb9a76d0bbbad2b9719b02092906d9a5581d21cee"),
    ("mixed-146", 9, "1f9bbb2614ccc8552a22bcd92f5453e0c36a022ffa9888ca694e2f93816ae8ff"),
    ("cleanup-147", 10, "51fb71d8ba753928dabea58c66dbc868b1fc01303470d29d39e33ee6f77595fc"),
    ("rename-148", 8, "e6d4d06f4cf05f8d68cbedcff931387e986a4f943c1acf03818b3e37294d77b2"),
    ("mixed-149", 44, "b8896c1ff82bb71991473020781604e6076e1316d4e879c693e9b419189e1608"),
    ("cleanup-150", 7, "9e1b0cc41fcbb3f2a698e95342ae97115a218262d22d5313a3ff8a23f512d7ff"),
    ("rename-151", 10, "ffb43de77f811f1baf5854ac2a4aeeba619ce1ef55dad1399cd19c0b2db5c0b7"),
    ("mixed-152", 8, "5f702e6240e1dfaa303898f83491faf459d74bf45862b4f9a08466af5064fefb"),
    ("cleanup-153", 6, "48b6e3e1ca20d65a31f2ce74463b0f7c855d838416c92e665ee9327f049dcc7f"),
    ("rename-154", 8, "42f3a3b9f1c74bef4c90212d430538486301ab5f8410dc32c51e5c5df0e77df8"),
    ("mixed-155", 8, "1f0e4393ce0073aca621b95491b562b7e7a45e532cf897aee53965b6e795fda4"),
    ("cleanup-156", 17, "16df42f247f37be514c695bcd47bf796c6d5a80f2393ccab969ed34d85ad3395"),
    ("rename-157", 17, "e83b4dbc9391b79b512faf5a1374b14b1dd3903fe8927ae42980e96335ca6875"),
    ("mixed-158", 6, "668a229f65b6b6bc04b5a1b5876fbfe9ecff96e108ac1d9c18087a7ba9c2bf2c"),
    ("cleanup-159", 53, "9f62030e45828eda36769806bdebcfdfafbb1067a2f5c5eac1b0dd24ab6ca149"),
    ("rename-160", 7, "65ad80b938adfdc2726209acc5464d7cb8fabe5a67d0e506e4a5d825d9ba632f"),
    ("mixed-161", 13, "b75e8e0ba8bfaefea012ce8226faa7d17c5bb2a5b08dba33dbd6d19fac9aac45"),
    ("cleanup-162", 12, "7c24a3ab7a2460149d245dab85e566c24af85b9576af5b094da409e30c60cdee"),
    ("rename-163", 8, "d24560e36ce91681fe120361ceb30acaa45678da76047d799d87cb72a5b7ad5d"),
    ("mixed-164", 12, "20f0a90c4b00685f29aff1e30816a27c5698c481d5a9382822c969bdfa305d63"),
    ("cleanup-165", 16, "03ea15193f628b4bfaf56d1c32192f005d8787f8235a2a8d21d8feaf36a24f92"),
    ("rename-166", 4, "6f9886e1f14c40433904e00a7aceb315585de784cfedb85a89f6389de2a16a43"),
    ("mixed-167", 11, "087134ffc85c9ba1975e55eab805c10adb01c30116c5f2bc795c6aa0733f6e25"),
    ("cleanup-168", 8, "fcf66c561caa19953df86cd613e7ba976e2ef28461adc216eafc0ceb5c865425"),
    ("rename-169", 24, "c84a4ab727eeb5df50424f64c34bf47036e5c2a311eb9884d2b919dbe516ab1a"),
    ("mixed-170", 23, "b55cbaffc11cc37d5af5fda33125068baeb3bcaadc3e682edb61dcbb6bda79cf"),
    ("cleanup-171", 10, "55018c66fb15dfb3c0da25901b40f1548f7fe0ea942e8290d590d39728c0b541"),
    ("rename-172", 13, "5d773c00cfd0a7541e94be1d6e2855d55663be53924d7ca15271880f62839a86"),
    ("mixed-173", 9, "ab6d32ff8315e1f4576f56d823f707f5d4c4ee04768458a6a997749388c8ab6f"),
    ("cleanup-174", 15, "17cad4ef10107501ad8a3d86429f5952511cb287355a37e16ba2183057d12ca5"),
    ("rename-175", 10, "f3265c5006f572f754a3ce26f55a6abd0a47632cd577ab8b8789e7c029ac939f"),
    ("mixed-176", None, "ValueError: duplicate operation id"),
    ("cleanup-177", 6, "4d1bbd8575e93ca7a254933b3ea43449cd59d9dd05f150d9e6c4cd3643faa5fa"),
    ("rename-178", 20, "afdae0ae594c6bc00ffa3a173711ad791db247b6fc5c13d17f905cf32b46fda2"),
    ("mixed-179", 27, "5d10b8cbaba075f5aa8f2fc71666512f7cf7a9629e45f2d6d4a5c569eae0ae99"),
    ("cleanup-180", 17, "ef27fd8491630f6ff6590fda39ec74f3ec6340cf17c48d54744897303ccd947d"),
    ("rename-181", 11, "c80b08c33f038485cd998f9a16d37788d5bf72a19c58306d776186d94cbc4d64"),
    ("mixed-182", 15, "8a4450f8935851e2648935446ff541ea602cee668f9346170774719a22ecece2"),
    ("cleanup-183", 13, "f35f23a0e75579f48c40735a336315c4515f8073472e76ff16b09f7f2d845cf7"),
    ("rename-184", 17, "bfe7608da137b79323ee993b813398dec5523c4bc8a4cabd41b7e4323d2194f7"),
    ("mixed-185", 14, "eafaa4c67ef6c33b85964d0a50b6966c68cc27a65205ce6d351897236285d214"),
    ("cleanup-186", 14, "d39942ec85e39c0f747c7a83721ebe96824c4e92e42ef2fb960e947a13cc19ff"),
    ("rename-187", 15, "3aa4c4bebf7515c7737c2e7828cfc5ea9d655d31cdf296e1165f210fa8d6b676"),
    ("mixed-188", 11, "7612de0e935aea44d26189b1b864364f3e0a88ddd49ccad4dc2312ed88afbdf7"),
    ("cleanup-189", 41, "b6a6d793811a30c88959d5673ee4e35908ee0e25147fc69f33b9100d4f755020"),
    ("rename-190", 10, "5ad28368b8cf47ce411e5609ce745f6d2c2a235cac03ea9f39c9acc9c4590494"),
    ("mixed-191", 3, "f533bb79a0bb3539782bcb8ae8a93a85fb4ce2af6d4cf5a7877e4912b22978d0"),
    ("cleanup-192", 14, "b5460769a0d041e9664a1019d5e8b1e0a914495273a7ebbeab0206508b150272"),
    ("rename-193", 8, "2c4380199356069d420698ce0e7723584fda31c6df0e9329e2c684eeeb49f677"),
    ("mixed-194", 7, "783e13fda6a96cfbdaefa164c0d64c3ec2b1d90126e79ee3110a30f63d0a0412"),
    ("cleanup-195", 3, "8ba0636da467553981ce1b5418d6387f9df3509d167ef93abba76afce3606b5a"),
    ("rename-196", 10, "eb2d66bd88ba7fa08d6adb116298d026f7ebccbe4185c357cecbeccdb4890739"),
    ("mixed-197", 12, "3e34ca850fad08968d2dffee9e90131e3389e9fe63066f9456aacd675d4e0b6e"),
    ("cleanup-198", 3, "c723c5d6ac5a236143b0ff5321a0101571a8725e11a47a9fcedc32923a0e4d96"),
    ("rename-199", 27, "ae29dc6b771a35e1b28be037eed41b4955da911cf0ee14eb17225b67c203ced1"),
    ("mixed-200", 18, "2c26166a0088c56aa7e76bdc3f024631527367f195317d8eb66bd30dc919a407"),
    ("cleanup-201", 14, "1d52afd3f8e8be5ca85b09dcc5c968c44ae2d30673c4200fae50bd2ca275fa4b"),
    ("rename-202", 9, "60b76fa82d506f487f7b8b8a4133327578b248a6f7106d64eee3e3d40cf51ee5"),
    ("mixed-203", 7, "e15d862d41c1acddcfd38b00b83a43c4d5b27fe00835beaab8e4df7924df38c4"),
    ("cleanup-204", 13, "80ec02f26fac42f5b54436f70b4cfe777337a9a481c9bb10e04057f9d748341c"),
    ("rename-205", 14, "13a53f7e9cbbfe47a168933419425f91b9a8bc0cb08091de8d306d8624a928f1"),
    ("mixed-206", 9, "9b0c58e214217b98e3fcd47093a59a32d3866c3a23fc20b95077fd57154fbebf"),
    ("cleanup-207", 11, "0fca8eab22ebde42fca98b4ab2078b3d96855215c9b80f41336c193e4d394063"),
    ("rename-208", 9, "9102c4372e6fab1e00fcec5c3a98a77bf49938dcce1fb6dc4f9d8a389f23b1ee"),
    ("mixed-209", 23, "8c897d6233ba3d8040d8a637e2f31162d6af6f0caf763f57cba9930388fde11e"),
    ("cleanup-210", 14, "20a5a97050063afd6b2316801f55e8ddda1838a703cf557c02af012b91138591"),
    ("rename-211", 3, "4a7bda0fff05e6fb92ce961ac84bb087f3352f4c0dd61bb70c2e45d616244f51"),
    ("mixed-212", 11, "f97ef835cf924e7e8cfa6d6b1015f997f888bf4b3a18f75eaf5c53a804caf612"),
    ("cleanup-213", 7, "0310c4f278df99d483fea3f8f66e56b3da8b3f655384b0293fe83afff4c05c1d"),
    ("rename-214", 1, "3fea78d9c41855ccd6d02bb5da9027a4b6b9d8f194fa31174dade6199b956116"),
    ("mixed-215", 15, "2bbc65de49d3f5d6d9936b41fc0d38849abe4ef3d8a236b2ef0137b0e57357e9"),
    ("cleanup-216", 18, "de88e96abc69623cb824f0a977a97e28ff851106f408a725d06c2d567ef12896"),
    ("rename-217", 7, "4182a41e255498025ca3cc7cf075a5c5d8c75120cc631fec25eae4f540cf126c"),
    ("mixed-218", 16, "42be880c6f68b520b3fdc8c0a1b18d8b160530dc14f530d3f6801d62210ce9b8"),
    ("cleanup-219", 45, "9e0a755e67c669a9f5dd65941a8c2cfe9b88d064acac07c4305c47248bcba25a"),
    ("rename-220", 10, "602eb764323ba63255f8ab96d80e2087feea1eb36c2a5d42dc090654b5875bb9"),
    ("mixed-221", 10, "63994179d5ba093469f2bd14d26c13fa5a44b602b34290c1751d3623a4444dea"),
    ("cleanup-222", 3, "04192fa90ed8edebb7b57125f1da19302c04526d2cad07e7ff0644a51a36369b"),
    ("rename-223", 6, "ac5791bb3e4ec4bfe324c38f68b13250de688ff76274eb06b0a61620d7dcd186"),
    ("mixed-224", 3, "ed59df3793a5e67d8f394f189a5742cdd51366fa6fcc141a64889e09f3ce90e1"),
    ("cleanup-225", 12, "5777c7bec245bb0b9c4621d16fcc9ccf4fc808d99e58f5f4c1ee1fac3ae525fe"),
    ("rename-226", 12, "a42609cc6db63d16e56259a66d7175642760770ffcef8b83898116927d1ee547"),
    ("mixed-227", 12, "3ec05d372cde530e5c782f9ae341726450819b66d46ab01c591bb2ed131eb8d1"),
    ("cleanup-228", 8, "63aa74255b3df06698b6709e8d7b5bcabd2c3359c79ad5a8e6560fa837b8953b"),
    ("rename-229", 24, "165f0fb1f15d4ef259e1363749640952cb2a066021aae8bb08b25e0ae5950150"),
    ("mixed-230", 10, "6610b55c74d3a2623756cbc888fb8466a2a047786778e794b74a789877a95c67"),
    ("cleanup-231", 2, "ce2dd2a57ae78aeb396f2b405ab355ecc5efc76fbc8c724f56946966280ce603"),
    ("rename-232", 17, "104e0b8e708c164afaa6c96a16b4caaa8d94d3b25e02fa171a2d547fc921b8de"),
    ("mixed-233", 7, "889a121a82744fe020b5107f7dd26c4aa2ff1c7e46a67b750cdd614a364e0086"),
    ("cleanup-234", 15, "e4ec989b88d05704a4daf880dce8e4f650a8857e91682debd62e135b553262d3"),
    ("rename-235", 9, "f3967a2754c0a1a6f7d9cd14b50707db9c2c3ef8b7b51b9f6b0a12655d9201bd"),
    ("mixed-236", 8, "2b68850709537e144f7fda4ca782f307f0c1a995ae105254d2add0aa959b2fa8"),
    ("cleanup-237", 13, "6eb503648976a6abf04f710524a92b5d90349f6df767c7ed6204957e279cae1a"),
    ("rename-238", 11, "01ebf4a832417cdd240e3ca7aa66f60fc4f1eb00870ee028f94c538ab357eb5d"),
    ("mixed-239", 37, "0229dd404a7eaa7b92a54dca2bba60cdbfe97a02a24541dd5ddede96fd45d548"),
    ("cleanup-240", 23, "290db5fb79a810155edab91a50b32adbf999d567c41f3360b60f03437c74a842"),
    ("rename-241", 1, "b024667f9c819c604e4298bff00e95d305ef70cfaad447218262856ed58778f5"),
    ("mixed-242", 7, "9c616c475f6c6a9958d42f8c8b45027ac1352b111e163801765e28acefa173b2"),
    ("cleanup-243", 14, "de48c6141a987f8d8204a5571e88f79bd3d7d2f3fc89df5765606912d62a521d"),
    ("rename-244", 11, "7459780fa5afc35f104da63ef05d833b98fd4dc4b210dfe7194e6fd44bed0583"),
    ("mixed-245", 16, "f083b4fd7fcce22da4887923d16fb39869d7a01d4352ff29df4bc1482df77457"),
    ("cleanup-246", 6, "1bb425cbd6251cbf550e76df812a50c85841708f1eb30b3e5f437770e2585a1a"),
    ("rename-247", 15, "8163785df1b812a68f0fa95118a69a2b7de5571b94ee819448f3277db90e383c"),
    ("mixed-248", 16, "6fcb1e03e18bb69749306935603885a285cf54b3ddb8c05d09cc26c83ecb6c6d"),
    ("cleanup-249", 42, "058cb3fd5b92ced9a6652c06b96c3df20918a28db488d3eadb4315b1cbc4dd7a"),
    ("rename-250", 22, "703336a23500973973f8f90d28414c9f585e0419bcb17d7c1c72e20359dc35b9"),
    ("mixed-251", 11, "662a6f87bbb917f7391ed1deb7e10c150d737b60687c188ef0a50ecc84ea849d"),
    ("cleanup-252", 5, "dfc9e27399f4bb529920f9097e3f12dbc27d68bcc787de6bed076c0b7e04e6d6"),
    ("rename-253", 12, "79457fb2bfad1eacae9dfce7abe9df384ce4cd0f4bd0bed509eae45155695ee9"),
    ("mixed-254", 4, "a8d8f805a342aef07dd882603ef89318eeb3d5d464ee2e5f879c839419bec3c2"),
    ("cleanup-255", 3, "e12253d9f34c5595974b397ca79bca45ac23ae52b5904a2732ed941b1f325145"),
    ("rename-256", 11, "b7e7ebf28a71bfeaedd4dbd3a4ba03edfbefffa154c1a47565acef335da1dda0"),
    ("mixed-257", 12, "bfa25ed53149f3141f7f12e7d27c51e8522eae8cb85a783cfc878e3f0e6ac9bb"),
    ("cleanup-258", 16, "f89c83b552479cf4bad6e7981c0059fdc17c1b1d67feea19482b0b33c89eda53"),
    ("rename-259", 18, "3cd2b90b85acfbed969c9efbc184bc6f4254d44004e4d9df830cc0b5cd884fe4"),
    ("mixed-260", 14, "fc49ca3bc642f8ec8f522717d7b563c7e4fef82cbdf7d6134e163d43203f27f5"),
    ("cleanup-261", 7, "9fa0fe27ba7902cb3bf3a073e85480c95c56c5592bac6b151418e582276b33c6"),
    ("rename-262", 13, "616d8b87919e41038e465827cff8238de89c07eaa7abe71adc5c5396e3a6d889"),
    ("mixed-263", 18, "4c2cf90970c5af3a19109a318b6f8f5a574d7f3bc8c9d7a84ef1673a70a8b8d4"),
    ("cleanup-264", 13, "77ab78a3cd93e1d54cf4708dad1fc78888d3f10b19eadf3e699e7a0b4963d1de"),
    ("rename-265", 18, "d201b2261059692ac5ac75512643af8147bd569b761a88365050f0ff86920cfc"),
    ("mixed-266", 15, "ef43bbdc73d5e8c264b0eafa63bb4d25163bfe82f9ae2d6c19f3d6ef0a30f11e"),
    ("cleanup-267", 4, "83b0e8410d958da893edf898cfdbed0818c33276fb93d9479f7268faee1b4ea0"),
    ("rename-268", 18, "db4de2f376ab34847b0210a8881ad5c8b66b2bf290be63143f4b4e4253895b68"),
    ("mixed-269", 27, "2cb74355f09bb71fdb6889208dcd781d123981087cc13bd7a5d28b2a35f4368a"),
    ("cleanup-270", 1, "7bdebeea91af65ece1e6c6a4d8d1a513d3ef456e572643a2f902920a3dfebfe6"),
    ("rename-271", 12, "6a7f1535846eeeb26b76f845ff0a753e0aaf492df44ecb0638c16e06de162cb1"),
    ("mixed-272", 8, "61e6d6e71d561e917920c8cb33ca89ef26d238f1c56681a9081d9a872d4c0a11"),
    ("cleanup-273", 15, "89f1962e09d631411d9d7edbdba0571404b3f1f02f7545f8bb93951e6149ffd4"),
    ("rename-274", 4, "ed49020bcc8664c4685bc217a515534271084d756ae0c0a4c0e2376643f22f0d"),
    ("mixed-275", 12, "04ffa383cfc7106a893ea49d6626f3c4d654fe340abeddef580eac0fdb368cbd"),
    ("cleanup-276", 6, "59cb0aef5fef9e1c66f152626d10470d3a98ca10ac0984079748495b1371f2bb"),
    ("rename-277", None, "ValueError: duplicate operation id"),
    ("mixed-278", 17, "d6c53c0e397d3936226caa351d9c0fc0b38b87a828c6ca61c2bef9aa2257ed14"),
    ("cleanup-279", 5, "efa959bfb7696f33da757b875e667039cca78a41c534e3e4cff95fa92a47b28c"),
    ("rename-280", 7, "386affcbbf4532073ca7d2b55f85c4b009062bc9879628defdd22e37fb4ac63d"),
    ("mixed-281", 20, "d3d6c5a90b78e2251d142fc6aabd6d467cb559ca04a93beaf8b87caf6b6fe9d1"),
    ("cleanup-282", 6, "269d2459649d7d2830fce3ded8a8eb154f73f4b5712d1e1141f5b45a673dea9a"),
    ("rename-283", 5, "0eda8634460b8692b5bb7866df68d597b8805f561205a021485a8824f6270358"),
    ("mixed-284", 10, "638a59747adc00a9d3a942d941b0637bc00f8b0d8cd73dddd18b488193d522dc"),
    ("cleanup-285", 5, "4268ec7a2fcdaa762118f3cb6910d8f4eca8f6154d6ae8ac1d231b0e0e352b17"),
    ("rename-286", 17, "cf50982a247e3bd82d1e8dc18e005c7818207797158a32a7ac4ef0905a698b69"),
    ("mixed-287", 15, "c5f300f92ef0d24e5ccc8a90d4c6f7f4465a1967de16a4c25da01207750dd117"),
    ("cleanup-288", 16, "445de16dbe530f0a0cf58f6409ef427222424afd494b36bff9dba4a37745c6ef"),
    ("rename-289", 28, "db36184bcfb9a71ea1da2a0c7e7703456dc612df7a4bb02273ef93fced36ed0c"),
    ("mixed-290", 10, "9921b7cb6fb63775f294b0f79ae524d1e75838c45d7a5b3cde29d08b60dfd954"),
    ("cleanup-291", 5, "c433f34d8cb18242cd8e309994a1725aa9587b6b32d0e59b54c04e3e4b6993ee"),
    ("rename-292", 12, "511ae4d5be83844ce913edcab98980ea0264207e84a478e50101643c4db8169f"),
    ("mixed-293", 15, "77eb523d3546b1f53afd45f1c35159333702a288bab7f4eff491635142cb2521"),
    ("cleanup-294", 15, "e7e4cbdcfe00c380834cd5ea4c194d2ab6118931e67fdf73d9a7edb3c4e2b18b"),
    ("rename-295", 7, "b7dc6edce48756662d6727e93d92038c218f26a8ae168ae68dfe834d3bbbefe4"),
    ("mixed-296", 18, "3b32a9489537c3cd3cbccef40c65ecc8ff24881cec2cf0c7cfd8f3b1e5b9f9a6"),
    ("cleanup-297", 7, "928601c27f0f844e97ec46c45e0a5c73ee8b69177295cccda82bce39c123fa6c"),
    ("rename-298", 7, "6a367b2f3bfd7c243145275b45326dc83f518564908a6fb09f68dab7777896ed"),
    ("mixed-299", 47, "7a660296e8ca2e345c1ae5c492dd89b502a3799e3ac013d4a3d21dea41fa6e86"),
)


@pytest.mark.parametrize(
    ("case_id", "operations", "expected"),
    EXPECTED,
    ids=[row[0] for row in EXPECTED],
)
def test_plan_vector(case_id: str, operations: int | None, expected: str) -> None:
    assert _outcome(_case(case_id)) == (operations, expected)


def test_vector_table_covers_the_corpus() -> None:
    assert [row[0] for row in EXPECTED] == _case_ids()


# Minimum seeded cases drawing each quirk; a census floor, not a plan result.
QUIRK_FLOORS = {
    "target-only-dir": 100,
    "nested-dir": 100,
    "case-colliding-dir": 10,
    "case-mismatch": 30,
    "case-colliding-file": 20,
    "file-at-directory-path": 5,
    "unsupported-target": 50,
    "unsupported-source": 30,
    "filters": 50,
    "policy-trash": 50,
    "policy-mirror": 50,
    "policy-additive": 20,
    "move-pair": 80,
    "paired-noop": 30,
    "duplicate-pair": 15,
    "pair-target-assigned": 5,
    "disqualified-source": 10,
    "disqualified-target": 10,
    "ambiguous-source-key": 10,
    "target-identity-mismatch": 5,
    "target-identity-duplicate": 3,
    "nlink-two": 20,
    "pairs-exceed-unmatched": 15,
    "identity-serial-mismatch": 10,
    "correspondence-volume-mismatch": 3,
    "unstable-identity": 3,
    "large": 20,
    "duplicate-dir-record": 5,
    "duplicate-file-record": 3,
}


def _census() -> Counter[str]:
    census: Counter[str] = Counter()
    for index in range(CORPUS_SIZE):
        census.update(_generate(index).features)
    return census


def test_corpus_exercises_each_quirk() -> None:
    census = _census()
    thin = {name: census[name] for name, floor in QUIRK_FLOORS.items() if census[name] < floor}
    assert not thin


if __name__ == "__main__":
    import namisync

    print(f"namisync: {namisync.__file__}", file=sys.stderr)
    print("EXPECTED: tuple[tuple[str, int | None, str], ...] = (")
    raised = 0
    for case_id in _case_ids():
        operations, expected = _outcome(_case(case_id))
        raised += operations is None
        print(f'    ("{case_id}", {operations}, "{expected}"),')
    print(")")
    print(f"raised: {raised} of {len(_case_ids())}", file=sys.stderr)
    for name, count in sorted(_census().items()):
        print(f"census {name}: {count}", file=sys.stderr)
