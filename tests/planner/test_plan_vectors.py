"""Known-answer plan fingerprint vectors for in-memory planner inputs.

M2-A9a optimizes directory cleanup and the rename pair search and must keep
every plan byte-identical: operations, order, dependency tuples, ids and the
fingerprint, and the same exception where planning raises. These vectors pin
that outcome. Each case is planned through the public ``plan()`` and compared
with a pasted literal: its operation count and plan fingerprint, or the
exception type and message. No expected value is computed by the product.

The corpus has two parts. ``QUIRK_CASES`` are hand-built scenarios whose names
say what they exercise. The seeded corpus (``CORPUS_SIZE`` cases from ``SEED``)
draws small trees over a deliberately tiny name alphabet so case-colliding and
``/``-spelled records, filter matches on files and ancestors, unsupported
entries, nested target-only directories and correspondence pairs collide
often. ``_generate`` records the quirks each seed drew in ``features``;
``test_corpus_exercises_each_quirk`` keeps that census from silently thinning.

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


def _slash_spelled_nested_dirs() -> _Case:
    return _Case(
        _scan("source"),
        _scan(
            "target",
            files=(_file("q/r/s/t.txt"),),
            directories=("q", "q/r", "q/r/s"),
        ),
        _mapping(),
        _options(),
    )


def _slash_and_backslash_same_dir() -> _Case:
    return _Case(
        _scan("source"),
        _scan(
            "target",
            files=(_file("m\\n\\o.txt"),),
            directories=("m", "m\\n", "m/n"),
        ),
        _mapping(),
        _options(),
    )


def _slash_spelled_source_dir() -> _Case:
    return _Case(
        _scan(
            "source",
            files=(_file("g/h/i.txt"),),
            directories=("g", "g/h"),
        ),
        _scan("target"),
        _mapping(),
        _options(),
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
    "quirk-slash-spelled-nested-dirs": _slash_spelled_nested_dirs,
    "quirk-slash-and-backslash-same-dir": _slash_and_backslash_same_dir,
    "quirk-slash-spelled-source-dir": _slash_spelled_source_dir,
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
    "quirk-slash-dir-excluded-subdir": _excluded_subdir("p/q"),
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
        path = parts[0]
        for part in parts[1:]:
            if self.chance(0.12):
                self.features.add("slash-spelled")
                path += "/" + part
            else:
                path += "\\" + part
        return path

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
    source_dirs = list(dict.fromkeys(generator.spell(parts) for parts in source_parts))
    target_dirs = list(dict.fromkeys(generator.spell(parts) for parts in target_parts))
    if target_dirs and generator.chance(0.04):
        generator.features.add("duplicate-dir-record")
        target_dirs.append(rng.choice(target_dirs))
    source_keys = {normalize_relative_path(path) for path in source_dirs}
    if any(normalize_relative_path(path) not in source_keys for path in target_dirs):
        generator.features.add("target-only-dir")
    if any(len(parts) >= 3 for parts in target_parts):
        generator.features.add("nested-dir")
    if len({normalize_relative_path(path) for path in target_dirs}) < len(set(target_dirs)):
        generator.features.add("case-colliding-dir")

    # Source files, then their target counterparts.
    source_files: list[FileRecord] = []
    seen_source: set[tuple[str, ...]] = set()
    for _ in range(rng.randint(2, 8) * scale):
        parent = rng.choice([(), *source_parts]) if source_parts else ()
        parts = (*parent, rng.choice(FILE_NAMES))
        path = generator.spell(parts)
        if parts in seen_source:
            continue
        seen_source.add(parts)
        source_files.append(
            _file(
                path,
                size=rng.choice((10, 20)),
                mtime=rng.choice((1_000, 1_000, 9_000)),
                identity=generator.source_identity(),
                nlink=generator.nlink(),
            )
        )
    nested_sources = [record for record in source_files if "\\" in record.rel_path]
    if nested_sources and generator.chance(0.04):
        generator.features.add("slash-respelled-source")
        base = rng.choice(nested_sources)
        source_files.append(_file(base.rel_path.replace("\\", "/"), identity=None))

    target_files: list[FileRecord] = []
    counterparts: dict[str, FileRecord] = {}
    for record in source_files:
        if not generator.chance(0.5):
            continue
        parts = tuple(record.rel_path.replace("/", "\\").split("\\"))
        if generator.chance(0.2):
            generator.features.add("case-mismatch")
            parts = (*parts[:-1], parts[-1].swapcase())
        counterpart = _file(
            generator.spell(parts),
            size=record.size,
            mtime=rng.choice((record.mtime_ns, record.mtime_ns, 5_000)),
            identity=generator.target_identity(),
            nlink=generator.nlink(),
        )
        target_files.append(counterpart)
        counterparts[record.rel_path] = counterpart

    for _ in range(rng.randint(1, 6) * scale):
        parent = rng.choice(target_parts) if target_parts else ()
        target_files.append(
            _file(
                generator.spell((*parent, rng.choice(FILE_NAMES))),
                mtime=rng.choice((1_000, 9_000)),
                identity=generator.target_identity(),
                nlink=generator.nlink(),
            )
        )
    if target_files and generator.chance(0.2):
        generator.features.add("case-colliding-file")
        base = rng.choice(target_files)
        parts = tuple(base.rel_path.replace("/", "\\").split("\\"))
        target_files.append(
            _file(
                "\\".join((*parts[:-1], parts[-1].swapcase())),
                identity=generator.target_identity(),
            )
        )
    if target_dirs and generator.chance(0.05):
        generator.features.add("file-at-directory-path")
        target_files.append(_file(rng.choice(target_dirs), identity=generator.target_identity()))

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
                old_path = rng.choice(source_files).rel_path
            else:
                parent = rng.choice([(), *target_parts]) if target_parts else ()
                old_path = generator.spell((*parent, f"old{len(target_files)}.dat"))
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
            pair_target: FileIdentity | None = old.file_identity
            if generator.chance(0.2):
                pair_target = None
            elif generator.chance(0.1):
                generator.features.add("target-identity-mismatch")
                pair_target = generator.target_identity()
            pairs.append(_pair(record.rel_path, old, identity, pair_target))
            if generator.chance(0.2):
                generator.features.add("duplicate-pair")
                other = _file(
                    generator.spell(("dup", f"old{len(target_files)}.dat")),
                    size=record.size,
                    identity=generator.target_identity(),
                )
                target_files.append(other)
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

    # Keep the first record of each exact spelling, then rarely repeat one.
    seen_target: set[str] = set()
    target_files = [
        record
        for record in target_files
        if not (record.rel_path in seen_target or seen_target.add(record.rel_path))
    ]
    if target_files and generator.chance(0.03):
        generator.features.add("duplicate-file-record")
        target_files.append(rng.choice(target_files))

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

EXPECTED: tuple[tuple[str, int | None, str], ...] = (
    ("quirk-nested-target-only-trash", 6, "c827874ba86fceb9ebd73420b77889b69988c67b21b5f89e0c539dadf802c295"),
    ("quirk-nested-target-only-mirror", 6, "6bfa7381b87b5e30dd11d455af9a78595b7c7970382c574bddfa059a6745284d"),
    ("quirk-nested-target-only-additive", 0, "c2ea1f2ded2f445945f87eaffb415ae1abd64396dddffd682bb9090154cdf263"),
    ("quirk-case-colliding-sibling-dirs", 5, "a75b8299d2873fd2a693498fdde2fb9fb44e918e5875e0985f2c61e5f3bcbc96"),
    ("quirk-case-colliding-files-in-desired-dir", 1, "5cab8c703c308f12ea5f989cf8ac7a97ca439159bc1ac20ef573a75b4c8c4b9b"),
    ("quirk-case-colliding-files-target-only", 3, "4d388f7718e215a3db8178c1330c4306b6d5bddb5b90c2f7168ef73382e61fc1"),
    ("quirk-slash-spelled-nested-dirs", 4, "5a19a71a046020f6df850a8ec4218b4db69a02a025aa564a06f0f491ebc1286d"),
    ("quirk-slash-and-backslash-same-dir", 4, "4994df64f7d355ef993ca3b27b9d265b04f328296f3bd1ff2848da507be90071"),
    ("quirk-slash-spelled-source-dir", 4, "94f0d30daa5339a30281c2db954abbfacd2470a4b2017d83359ca894d6f27254"),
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
    ("quirk-slash-dir-excluded-subdir", 0, "ea14436139fa179c85e41be23dfb33fd09e757640965495a47011887c51f3fb4"),
    ("quirk-case-dir-excluded-subdir", 0, "ea14436139fa179c85e41be23dfb33fd09e757640965495a47011887c51f3fb4"),
    ("cleanup-000", 10, "ea3dea6b4bc33a0b1b5da030e769f2d48dc4ec85da8e011764d90b63e71a5713"),
    ("rename-001", 15, "7e6aefde3b8595cd94bcf79ba1c487e1d838ca63762864d516d384e8e24b36e1"),
    ("mixed-002", 2, "1315c4d45e4bf8709070b32e1e747452b2b64041a03ed6efe6cb8c9055e87447"),
    ("cleanup-003", 4, "7cc6e3ae6d2c30f8f40550beed1e55d93d2aac3c60afee1955f1defc90782835"),
    ("rename-004", 11, "20b023279d67b2ac82fac53266b57f9a352b115d31e44d5b371a1c8f9769d93d"),
    ("mixed-005", 11, "fc50bced60de4e1b75bd9125ae3469b726bdca51ec8b8994070ca8020494d4d7"),
    ("cleanup-006", 12, "66e9a2a36d8f40efc6391ab3ea529b97db7f6528be22803c5587d3e9ded4bf2e"),
    ("rename-007", None, "ValueError: duplicate operation id"),
    ("mixed-008", 12, "1b6389d33826e63529c536ee1bfa5137a784851a7b8ae553440860fc6a741fd8"),
    ("cleanup-009", 30, "212047abf51576ccc0300b63396072b0467d9a9704a1b937951de43cfb1b8223"),
    ("rename-010", 18, "646cedfe4d128ed28a8a104d75ae1f7128a49cd02caf7d5fe54c25d6bd4f8ccf"),
    ("mixed-011", 8, "6c5d08f9f2e4bf85c0acfcd5713b29c6dcc623e96898185f316f15b12580d277"),
    ("cleanup-012", 11, "867d4cae45e6b86eb42039ab1080e4a08eb3fa70ef4c52979ed4cd2a5a5102f8"),
    ("rename-013", 16, "46cee00d9f9a84730f2b43a132f88bdde73c0919af1cbedc5ff24a548ae0713b"),
    ("mixed-014", 15, "06b52d8e6cfb85f5fcd47b7235818fe731be8d738f10faa0e40202c6a947ae29"),
    ("cleanup-015", 4, "011bf3af8e19fe75cc393576dc10c31499ef2010db8149ab5fb2202d67b15503"),
    ("rename-016", 13, "decfc322499804485a581e0ef85379bf456a7162fe069ccdb7006f2bcb6d87e0"),
    ("mixed-017", 16, "ff3bcb9d47814d511e1145e435811fb06818aa769e6bf722c07f55427f78aa06"),
    ("cleanup-018", None, "ValueError: duplicate operation id"),
    ("rename-019", 29, "cd9e7ff516d93f7d9dd0933ffafd18e15b8a40d00b9c369d5603f8579402b990"),
    ("mixed-020", 15, "761501beca3e2d22b6c957e265087d0276dfc46074c6e62544cff11dbb363157"),
    ("cleanup-021", 6, "4f6e2255d23ebb39ee791d5ed1e90bee676cbd9acb95065adab457f663063ee6"),
    ("rename-022", 21, "765ba96c08f8ebe495dc50df9d77a9475da798cf887ae213bb9c25e2512e90c6"),
    ("mixed-023", 21, "8f03453657ca9c6ac32d91a3e87e62164ae347cf8fc71da0f5e24fa094ec3558"),
    ("cleanup-024", 9, "80226393845aab42fe6ec0301741697e8deb0ed88681fad106e60f77e3bfdbd6"),
    ("rename-025", 20, "4093b6f3a49c51301d199a0684a389f564753fe295ceb26aaa8e65ef5368208c"),
    ("mixed-026", 15, "42aaeb6657e3733d6ce7c47d92dd3ff17fdd1523fc6c9f2ee88a7325d4b3c0c6"),
    ("cleanup-027", 3, "55a3bd85ecc746a48ce476fc4948a6d81fa18dfd63b7491d7e8665968803ff4e"),
    ("rename-028", 3, "76e425cc9eb042f3ccfda6408eae69f8f28a71b2a23158ab8377396f65cf6836"),
    ("mixed-029", 50, "3441211c508bd1bdbfb361db585d2c457daca8aa232bcf22529ddd9173ef6e9f"),
    ("cleanup-030", 10, "7629554e2657b47de7b9e1ac0dc78bee0006d9d3a8e17a99ddae34a28910e43b"),
    ("rename-031", 16, "72f8165feca8aa9d33d31e4a38ea9281fc45fd4a72aa76032e878d4e0f7e4f35"),
    ("mixed-032", 10, "c5167346f998d17fd90524e4a02757b743188d4aa42ec587cd774ae40a47194f"),
    ("cleanup-033", 4, "1e5c5823323857cea9d5ab643b47c28643d41c460f79a35007ac2a104d79d439"),
    ("rename-034", 4, "365e72759f604f7d83a3ff45417e9a50a8bd5b118de3279b66fd28790bbcc751"),
    ("mixed-035", 2, "b1e7fcbd2f6cd4a2bc579e6108701d0e630b1fd03a6e50ef96340a000b7ca366"),
    ("cleanup-036", 14, "53579d436313b4b52409918d9a4aed3f2db766456966367c7ee16f47c0ef7f77"),
    ("rename-037", 10, "d716bf0a10f58d59ae6b94db72fb6b3c584d5cc126c914b1edd9f8070635c734"),
    ("mixed-038", 7, "6c8061e93c5c8f8d5b4b3e5de9a5d0fbcf1f77996402f33fb79b9ee7cb57be1b"),
    ("cleanup-039", 42, "4fb11ef9a033e305536f02c20b0fc39c5627b78d5ae4d9115224092829d35676"),
    ("rename-040", 6, "7a6d597b6e8c6976b648cea9c6e1f28a645fd220ecd09974e229e90eee32a015"),
    ("mixed-041", 12, "5a9410244f2d2cdc1a72c4ef742aa284e91fb3aa373b142fbcef6d2a8aada769"),
    ("cleanup-042", 7, "bb4ff6a222c5823e0f366401a226efbd439756ba70cab2955704c1d77f46373f"),
    ("rename-043", 1, "4a5e6ce6f70e721840ff2fa08367e7f3b4f41a3de08ec6f924e607aacfecd64f"),
    ("mixed-044", 2, "629f34284198d51c02cec2a566b307c9797655bcaf56501d1ee4b42faab36c3c"),
    ("cleanup-045", 4, "4b5d754a5be2ade971f989ad11d3d832214962a0761a0a6748c51a30fd13dd49"),
    ("rename-046", 12, "be04c3a1085601b785fe78adab6063ef9b43685e6c1acc4c8991be65c25157ea"),
    ("mixed-047", 12, "3e7eef88759274166b98a286bdf425b0efe4a8c062e267b147074ac0075edc3d"),
    ("cleanup-048", 13, "b5f25c54274fec90f2cb72e44f97f9cdbb4dc3d35841d4e48cfce00d60a77143"),
    ("rename-049", 39, "96c39e51f7e7dca5bd4ee957d76dc97539b4deaa33afa9bd6bb9d54fa539cd2b"),
    ("mixed-050", 15, "430d9f8ff2fc7016a8edc66ceb34665d1b9d72389ec6dd3771c918a07f7f044c"),
    ("cleanup-051", 17, "41178b916d410fc08f6051a95a121adb336f40c5132988b0ae312bb38ff2a4db"),
    ("rename-052", 20, "64536dc826c928ccb33c476b7dfa872a7875dd9845f66ef0f56fbb268db25c1c"),
    ("mixed-053", 16, "37459c5c6a598cb9dda4c1ea30f1ee43036707b31f965ba8de2ef600ab32bb95"),
    ("cleanup-054", 4, "edb394820d724967c5c7fe653530951578f3fa7c5d5b6e3964c195333b1454b3"),
    ("rename-055", 14, "e86b88965412750ed9a5de84ad812af594d05350b00252fd2c939d078756cc64"),
    ("mixed-056", 18, "51a5b2506ea8ec25ec9f4fcf93630ecbea1f3e04b7ee3f196bf59ac1e3549ea4"),
    ("cleanup-057", 16, "a6d48624802e4fb1b23201e59ae556ae33bffa7a6d8d1e9b02a8149978ac0f9e"),
    ("rename-058", 23, "73411d3b422c28b059c642dea9aa691ac9e317326a987bc1df1c23aea947bc21"),
    ("mixed-059", 46, "cce9c53510de93e1688d026b4fd694016e4524631c516c2473b6092835e53ed8"),
    ("cleanup-060", 11, "95d3b1704808a9c0fe811c3df1c0361984000dafd946dc75112043ad0609afc7"),
    ("rename-061", 15, "23cec38434da9be5c054fb868f571c23c8d80fc990940c9c7a898038dcd440b6"),
    ("mixed-062", 14, "209d3eb5e39becb3e6943792e98023574f4d2a8b64765b9027cb2a786780e708"),
    ("cleanup-063", None, "ValueError: duplicate operation id"),
    ("rename-064", 15, "2e678cee2dbf9bb1ee2114ee8e9bc6969f6ca97591e87552bdff4e1a1fe2fc32"),
    ("mixed-065", 9, "6dc3a4cc9d0604a55f9582dd0c4b6bebd4646f7e3d58c7ab2bc02ec9de4aad4a"),
    ("cleanup-066", 13, "cb4b159d8d46ddb2ec7e5289a701b16291567c830d6072f7b267fc649777d710"),
    ("rename-067", 19, "42ffd2d219d13456d1761d82ee57cb0e64f22e674ef40e6556872883a959164e"),
    ("mixed-068", 14, "dd3e5d93f2fcf7aad477f981b55c8b2c081a1dff8dba15e40842360ce414abd6"),
    ("cleanup-069", 61, "d93e013d0ed866268e8e5474e2f4ae852da54954cac82104979d086287f99201"),
    ("rename-070", None, "ValueError: duplicate operation id"),
    ("mixed-071", 9, "5acbe89e3e97c1679bd3d29d36a3ee9242561ad2f24bcc97e36e76716e813305"),
    ("cleanup-072", None, "ValueError: duplicate operation id"),
    ("rename-073", None, "ValueError: duplicate operation id"),
    ("mixed-074", 11, "1b849f81c77049643bc11ceb2843ad44801aeb1db5799592a3ac04977cd1f206"),
    ("cleanup-075", 11, "ff5f12fc0e298905ab0d92bbe095da5807d464eb5edbce838280f8529ffff18f"),
    ("rename-076", 8, "8767d289e90e38bb19a600f915a97f4c240dc9b0d3f5cc0a3d9ded6c7bd43887"),
    ("mixed-077", 8, "eb0d70f98d6d8461543583454fbf1a6ae679b8f657eebda3dc378bfda783b311"),
    ("cleanup-078", 2, "6498052609b71f29eacaa77150e88fc8f4e333b68ce741bac2a2b22ac234b4d5"),
    ("rename-079", 36, "972bce0a42f4f39482df9eeacaa3acdc135db572e350264fa97da4366e61da92"),
    ("mixed-080", 22, "4df197e38d54fce49cd497e6d4db639dc118ba235361b12c72836615fa37c173"),
    ("cleanup-081", 19, "13abb93c43b544ca656b2fe5c64c2c9f3d82beab5bcf6e9eb6c784701a4f8131"),
    ("rename-082", 10, "3c8bfc9c4211874d9c80a8e99788330bc425aa8a0cdc7561ff8550455d00b6f6"),
    ("mixed-083", 12, "4f4edfb5db134d269328583b01b4df54682993e2579362b2d4836fecf2a65295"),
    ("cleanup-084", 16, "395d563cdc79433ac480493328c9bd8d7638ee6a57b4fca338de88881bd56c0d"),
    ("rename-085", 4, "c8a5daa0ed43a684c36a79d08ee096e54df64caededbcc758f6cd1454579d35e"),
    ("mixed-086", 13, "5ec88a0d32eb021b17c6d166eef9ac436db5eeb91fdce7df2fb3e80ffcd2ad7e"),
    ("cleanup-087", 17, "a9d0f0474d4f4199ce89ca3d802421e383b5abeeae4f4ac1f158409126e73b47"),
    ("rename-088", 14, "69930349cc06a165cb8f221e8edde3d01b5b8d0dd2ce484fd5d2ce0c14e178bb"),
    ("mixed-089", 41, "7087f4f5e462e9d0036b6a60a717891c33c5e255741efc6b344d313c412b15ec"),
    ("cleanup-090", 12, "f0e96002583368b1db4a95fc1128efc7b10604e850d3b37678a283ec51d5e7d4"),
    ("rename-091", 12, "b0130691507c0d64014a1d2727856bd05ae39d9907c95bd46f2c7c107562b4a2"),
    ("mixed-092", 11, "83459ab4d12fc89954011ad976663be98fc37bc0b249cec3eac91e24ab2f8b30"),
    ("cleanup-093", None, "ValueError: duplicate operation id"),
    ("rename-094", 14, "b2e9fe4453c8bea39c76d4af3b74733a23b1bc314f98b6119666583b1e134029"),
    ("mixed-095", 9, "e034b0091b0f991af5d5d69b65c4b8933e4b42a9a7c24adb87c16712750fb4b5"),
    ("cleanup-096", 12, "f53ce562891018ce23ed031a92648dd390d959c94175e73b320de2f302f45125"),
    ("rename-097", 21, "9b496139c8114b97a449cff1f85c128f3e650ed4083ee9ee7f4bca2f4893be5b"),
    ("mixed-098", 4, "ffcf5587a9cfb1765c9ea33c72975780d1dd465459cd461afc7ac1ba0b2fea9c"),
    ("cleanup-099", None, "ValueError: duplicate operation id"),
    ("rename-100", 7, "11396916852bea3f5c5509b26b88eefb5be482af65ce7900e9d41d301a40cee3"),
    ("mixed-101", 4, "af431a9ec1b72e890d3740992f41b159babf6dd71b84bf4b376a0b429bc04370"),
    ("cleanup-102", 13, "aea4d81f04bb98f960c052f1f2763d9265ad16e6b40eb30e1cf7533ae8b9f5dd"),
    ("rename-103", 8, "65774ddc736eee39518389c1efcd43bbe3b4b87438cc5ad6abfb28b8e1848e4a"),
    ("mixed-104", 4, "783772bc657dc5ec40459467c20560259a6d80666d5a9af94d5358877f068cdc"),
    ("cleanup-105", 5, "720439021b7ab0bfd7654ca5ffc865a0b5bc82aa0d1ba38bc4ee8b9ca5f0a15b"),
    ("rename-106", 14, "7aafc3bb474d0ceb8e1112f6099912bf6b46f36ef5cd41d6a0b7b71e38147465"),
    ("mixed-107", 18, "3e7cc3a8d159ab79c468349aa0876178c0e95b4992badf65596b38353245c271"),
    ("cleanup-108", 5, "dc57c044572f76e1dc298232e234ececf92877abf7e377fb2f9900c1735e6b07"),
    ("rename-109", 31, "5ed02afe17d37c5e293301c8dc25a12f0457018e6cfe334c62d0a447906bfa9c"),
    ("mixed-110", 2, "01ee7bd59250aabdc68b2ae9be7d1153f0b21190243b0be50c77876627d5e8c8"),
    ("cleanup-111", 7, "38cdd889a515ab91c2f111978b92ead51f473d56f5edb49591d3a59b365a4c41"),
    ("rename-112", 10, "7979547fa0e2defb8fe4c4e6dc6ff1d0eb9d498ab0af5da59d6cc9d5d7364587"),
    ("mixed-113", 14, "143b208d916a178c4e0b9164298fa4fddc202d50e81e39cadc950ab9d9e3cd63"),
    ("cleanup-114", 8, "31b8100685d1da7b24a191eb03109c943e5966715b17f0e0f0bcda6ec9f6023b"),
    ("rename-115", 10, "c505afb94173e8ec5a7258c3ae3b00a78d22d044a630b61f989cd007de9e98c6"),
    ("mixed-116", 9, "68527b09d86bdc4eb32ee0a48a2b65c5d21a9c68601f602b83c3cdabc498711e"),
    ("cleanup-117", 10, "6c3a2baf16a4c655a050209b5408e1c1e5984b9c116bd47e82a38c78e92b8d2c"),
    ("rename-118", 5, "890843242b555267c361ebaf9d58da921b6dc3db4737897b2d3fb4ef21cca140"),
    ("mixed-119", 35, "601d14497cb56f36405cd1fa9708b094d6a704e32026d8ad856bdbd27dc00e36"),
    ("cleanup-120", 12, "5293767082944e03a62d657c765364ef4e7c610135012df8fdb689e233d9034d"),
    ("rename-121", 12, "7f229e551add87971959be369680ef6c9024d1a4d27ef4066e8b814174136a40"),
    ("mixed-122", 17, "6047f3082eaaac04573b380e8d58d170c6ff9f4e237947a77f16696489cb4002"),
    ("cleanup-123", 15, "a62f88f7a39e6274a458ff18a08d4632df444e52d8d47f82cc75fc01eb48c4b0"),
    ("rename-124", 1, "75d6dd8f1cabb9ecaaace2dafc92d45f02083b3040cbeaf4331d1cf178977464"),
    ("mixed-125", 13, "3f0eee2970e8406a4294e00cd8a19d62cd8205d1331c850b0fcea05060994424"),
    ("cleanup-126", 4, "3ae3835e90cd6714a11fb0c8a51cb4f26df5fac454e4b394b033f8a3355c85b2"),
    ("rename-127", 8, "1b9d4b70f9dfc1f659269d447f6c2fea11b5a3188c4528601a9155b14581e015"),
    ("mixed-128", 5, "4123d69d80fcbe81b649e71c6cee840a9f26ffa1608ead3f2f73f0782458d2ae"),
    ("cleanup-129", 10, "afd9d10b403356f749305ddde5c8dc23628ea6e4af1de0f23c2d28084920fd40"),
    ("rename-130", 17, "365ea2092221ded336d7200221132f27d40966c87de6038b18074c4c2792c87d"),
    ("mixed-131", 8, "3810642dbc8da719c10317bbc8ffe0ef6e050097552a03d9e193bd71a85b5134"),
    ("cleanup-132", 19, "d52b9747ee9a7ebc2a01c843cc3adbaedeef7d9b8fea5653552a1a26a149b57c"),
    ("rename-133", 10, "57075c44b923ba8fd7fc76f9710c345b899b933acd98122b538ed94a9d7b4f8b"),
    ("mixed-134", 17, "fe2c16464c74e1742030868110648c98e38abad32d2e59237a130a4d55718c89"),
    ("cleanup-135", 10, "7d70f7163ece3c7b6dc112e287b0f1da8484e083e286ad7345acdaef20b45085"),
    ("rename-136", 14, "2b26825828d8009efdb400be635ee786afe5f4022b5e363e3a2fcf5b80143ef7"),
    ("mixed-137", 16, "f5bf17723f2ea4c35ae107988b4ba1d3cd0ea9fab467e8042cb2c8b6ad9dcc76"),
    ("cleanup-138", 11, "9e8cddb1d867559dd8bb7462608dd601d32bb8c6a2ea4de8f9aa292dc509cd66"),
    ("rename-139", 21, "319c0911d49a4cbecc6fa79f1ffad24eb9178cf3d9aa656c0087e254f92a31ae"),
    ("mixed-140", 13, "a5be2ff836383c441e50489e6d2f9a64448357217888824425c8e90bf8ec6b36"),
    ("cleanup-141", 10, "eb50da647c6e0258424dc3476ed635e854e5957f6baaa4f8d1369e0e2a94f278"),
    ("rename-142", 15, "1c38de08b264c24cc27d954bd67f610d5274c4a31f74b342499fd9b2b7c224b3"),
    ("mixed-143", 8, "891c3d81c4cc74c0771a4f442c9b72ad6d50e04000a4c2b21b488aca58b4a4b5"),
    ("cleanup-144", 11, "83b23492d4b0bd29776e50c73883815b92fd18f240ab14c04621af75f064f112"),
    ("rename-145", 13, "55ca8ce54dba84fdb443c052e7920b7155ee590425f3e3a2950f90fed276fe7c"),
    ("mixed-146", 9, "b5f32ef7379bdac7e9acf5ab6e3e2d7e6df78b5f9fc881ae881a75dc3e796f88"),
    ("cleanup-147", 10, "6f283faeb26d089a6f54a3e17018b50202d4178fd9d39da960769725ca5b59e3"),
    ("rename-148", 8, "2be5926c68a2e3b6af2f6bf6138868173591883b44050f4b4a2ebcb207dbdd75"),
    ("mixed-149", 45, "1e78114679811b9792c9031c160fb27fa118b1a2e18ed31778bd6842806278f9"),
    ("cleanup-150", 7, "da70c67f3ad41496e877486aa54cfcf1f906e527083702c46299f14f9e72bb49"),
    ("rename-151", 10, "c30ee8816b6fc68f165666a42f9404243391f8792755b047e60d33464782e6b1"),
    ("mixed-152", 9, "2bbfc4268b3867366ec06a47d3c60e23f3cdf3883256c6380fe2888c3a4bf461"),
    ("cleanup-153", 6, "af92d37987f2e292207a142ee53c3ca93830004f40fd8846bee7904a287bd1e9"),
    ("rename-154", 9, "d074c8d88a34d33a56ec45e6f48d2199a2fb10ba774f478a08aafb5d94cbd756"),
    ("mixed-155", 8, "114f006352049ba178f78ca316271a2f23cf3922ad734cfbcac2393583e258d3"),
    ("cleanup-156", 17, "363f4763f4da995b1ba1b55943b4b596b5c995788aed021fdc244f32dac3ad74"),
    ("rename-157", 17, "dc0ad267cc7dfd94174f7167c68031afb09ccd6975fc57db6f804a897910ee9e"),
    ("mixed-158", 6, "fb5741bb5714128b59797befe052fc2a0b60deb20c06621c098672ead5701818"),
    ("cleanup-159", None, "ValueError: duplicate operation id"),
    ("rename-160", 7, "72d7817cff05e6b1f00c7cdf7bd8162deb4794f62bfefe0ae5afc591184476c9"),
    ("mixed-161", 13, "b75e8e0ba8bfaefea012ce8226faa7d17c5bb2a5b08dba33dbd6d19fac9aac45"),
    ("cleanup-162", 12, "6692c65b14d0fff11c9799ab7c4807efa253ea39c716056b5829cd7cf4ff1673"),
    ("rename-163", 8, "ce5ac0dd73ded7f0fa572eec7a344ff87f573c2e74ed63f97bf185891905d181"),
    ("mixed-164", 12, "c376079fa76b645180bfac59c15cbfc053ba1280e55c7e4054436bc1aee4b5bd"),
    ("cleanup-165", 17, "d591c87fdf22ff0a3012321af134ea918b7c2fd7500b39cd2a6b4db2eae15069"),
    ("rename-166", 4, "cfe87928b4dc7416a202621153c2a112e7c74b607e9f697837cec97d31bbe052"),
    ("mixed-167", 11, "07ba73846e8acef46143f05c8c4333833107cf0439eb93d11d078d20e87048d7"),
    ("cleanup-168", 8, "c7d67c5d9621e1d03f5e043982e751c35ecef8c74e9d65459dfdafcb87c55a03"),
    ("rename-169", 24, "67435b90598562b5e26a75d89399d8b3045ca6abe554bf81dfe9087ac9090246"),
    ("mixed-170", 23, "556fcd5ca86c7bee0e71afe2c51c821eb6a8b5f41544b16644280bd0f9a5b7ba"),
    ("cleanup-171", 10, "51064cf3bafff24511f7fbb1ce21a406c1fe82db6f15fbd34cbf2e01b5a6ad80"),
    ("rename-172", 14, "6fb8953c264787f56b8b53f7c014349246160ff708f098fcc69554a2b05c7526"),
    ("mixed-173", 9, "82c0c1a83fe8c9ca008c1325ee16741a0b26836243f227c663f80ad2923e838f"),
    ("cleanup-174", 15, "145adaca3e3f01896ddaf95f597702ba1b1ff1846d601ed14581544a347279a8"),
    ("rename-175", 10, "d22575008a8f43e6f02b4a761a1368fae060a5e3cef0cd11055173c7b137cfd8"),
    ("mixed-176", None, "ValueError: duplicate operation id"),
    ("cleanup-177", None, "ValueError: duplicate operation id"),
    ("rename-178", 21, "e5308469106d5a97ce3d25e26e2f7002a9cf539af276fe3fa638b4ae618d3ef0"),
    ("mixed-179", None, "ValueError: duplicate operation id"),
    ("cleanup-180", 17, "88b3d5f6099ad7320771e351e624db14238b08aa1e137e37c4c4530a33fcfdfd"),
    ("rename-181", 11, "a12b311c07a43d950bf96c48b99b2a63bfc85ea744b60b28e0e14ca68e45ed85"),
    ("mixed-182", 15, "65e123816e2447265424f61c719768682dbbdbc923f377e8da2152534a473449"),
    ("cleanup-183", 13, "36760b5e5730e256a3e4eb659434b75b726efb09f59e487ca1ec799a633e1930"),
    ("rename-184", 17, "8c4535549ec70adb320cdc42c4d29d48405eb6d67f2764bce41ada9d08618e96"),
    ("mixed-185", 14, "c306058908782710af8cc1841845d3c9d35f5e5033bc04c1bd29108f78b1b9e1"),
    ("cleanup-186", 14, "e5044125bd91a214f155f41813568c8dd6d06870c5bf9760334d84dc8d36d11a"),
    ("rename-187", 15, "00665f0353226e18d2670cdd323397659d60d7baadeb82109031eb37e0295d27"),
    ("mixed-188", 11, "2fc2813f607b1d51bf665435070f0dc71bb9ffa864cfcc350e274dd8bc512948"),
    ("cleanup-189", 41, "6185024294731dd799241a1144a3c8dd981509f359d05b224e562195ed1565f7"),
    ("rename-190", 10, "b458e014449ef0d15d18025311c01251694c91257cc5b59958852594c4a915d9"),
    ("mixed-191", 3, "fa86f34e83437911f3991a7fc6551ef1e7a56c16fb8d490950f703b5844beeab"),
    ("cleanup-192", 14, "48cc28a539a17cd0698bf1a8bc6777a796b158825350bba02b639c0f15984e5b"),
    ("rename-193", 8, "2c4380199356069d420698ce0e7723584fda31c6df0e9329e2c684eeeb49f677"),
    ("mixed-194", 8, "417b98eb205e856cd146c0965712d7d7dc28e6f8ee3267177feefaf494437b1a"),
    ("cleanup-195", 3, "8ba0636da467553981ce1b5418d6387f9df3509d167ef93abba76afce3606b5a"),
    ("rename-196", 10, "8ab34e70ee8a50a44d2fc8e63d53b1ccaa2c2fe1a6c10aa82bc25d58fab908d7"),
    ("mixed-197", 12, "b15528f31224111fc18c2fda5faa28a5c56e98fa9defd898ae24025944e6e9b1"),
    ("cleanup-198", 3, "7d38a2550c3b2f6dbe049289749ab6a4ecb859fb356118765abba39471096b36"),
    ("rename-199", 28, "129db9773c04d45793da5a3dc7d58a140407c29e45eb99d97355fa66ce58aab2"),
    ("mixed-200", 19, "ee8ef8c4d6db683467d9ba5036824020bcb314489ea41d654fd2c974c3d6414f"),
    ("cleanup-201", 14, "bd8f5cb2e9026a71da6a257ded7192b8a2cd839e399a94efcdeada602843fe07"),
    ("rename-202", 9, "977cd43486c3f2f71b9cada5f1e5681da2c08e6b1d899b82e812ffe96772f445"),
    ("mixed-203", 7, "a179acbc138efffb80bd90f0ee306f0a54a7bb27ac3976170cee0e5ed63eff34"),
    ("cleanup-204", 13, "802dd0976a5c037a80fd3f7cd94f870266b83c1d056f97a5303b06625e0b617c"),
    ("rename-205", 14, "3fb619a2b10043884d61af8ae54b12044b55e7aaf286771e10f9e29e9ce87be0"),
    ("mixed-206", 9, "352538611e389f936cedd473d5c6ef6c04e44c097d15e464403de521357fe819"),
    ("cleanup-207", 11, "0e0fed987fb2ac6b0d6fb83cc005fb1bec10791dd7ecf039b841d580d8d606a3"),
    ("rename-208", 9, "9f4b4719c632dbdf2104d91d043f2390ec9d51e1f211d4ed29a35f16922898da"),
    ("mixed-209", 23, "fb5f566d19b529f5c26dc770ba4203d18798bf3594ec13a419944c1ebeb0e69d"),
    ("cleanup-210", 14, "8e2ad58821e9962b5590858875ab820c94eba9a3e83be3b677dccf1a1dbdc988"),
    ("rename-211", 3, "4a7bda0fff05e6fb92ce961ac84bb087f3352f4c0dd61bb70c2e45d616244f51"),
    ("mixed-212", 12, "2e2ca2d89cb11eee4b1bd08da2e4c20dd96e35f6548a05334e550f4c12563f90"),
    ("cleanup-213", 7, "cca67d9b9ed1766f0a70e94fc7e6f8ed5c74644b7906f0ba3c73730727eefa05"),
    ("rename-214", 1, "3fea78d9c41855ccd6d02bb5da9027a4b6b9d8f194fa31174dade6199b956116"),
    ("mixed-215", 15, "2ae1946fa750335b027b1229e47f72015f20da9e447f1a151f27f734d1d927b7"),
    ("cleanup-216", 18, "53d192d32d6fd08a5e28285fd3e6fae7765ed21bdc6304bd5c0ac5124f2a8afd"),
    ("rename-217", 7, "4182a41e255498025ca3cc7cf075a5c5d8c75120cc631fec25eae4f540cf126c"),
    ("mixed-218", 16, "49c76f014c071645cbe2795c106171d6d49daf869f15f8517af327b39a47cfb7"),
    ("cleanup-219", 45, "a30146df2ffe1daacaa9686f4e32a8a2dc5207bd4e39f4c6c9771a3113937bc1"),
    ("rename-220", 10, "3f03bb49c713819058c947e0b136be3e8e441505b783e9643efffd57db2d91a6"),
    ("mixed-221", 10, "63994179d5ba093469f2bd14d26c13fa5a44b602b34290c1751d3623a4444dea"),
    ("cleanup-222", 3, "6c3245382390b04cc5fb2cb745a04a12b4943044f669d5351796814a1d0c3a37"),
    ("rename-223", 6, "e0d5147410e7f6755a59f64cc062fda1b51d3257ed542a0d374c3dcb92db0dc1"),
    ("mixed-224", 3, "ed59df3793a5e67d8f394f189a5742cdd51366fa6fcc141a64889e09f3ce90e1"),
    ("cleanup-225", 12, "bf5930df7da6b3be9427c4df9fe2cf7d20cb5d38cb97ae1e789e93523958cfa3"),
    ("rename-226", 12, "a819de94e9a5abe37877ee616796584ef526c8b2747f5f56d6717891db72bcd0"),
    ("mixed-227", 12, "5230473c8b2aabf871b3f46b63dd6f65e62b6af4dcd720fb534e5f0cb17e5928"),
    ("cleanup-228", 8, "9e19aa1c3fda46a8438ca5aa10ca504fb5db4bd2b7586e32585fbdcc91660b73"),
    ("rename-229", 24, "08c1719537813a5565b834108c8b19e6c14442234a96b281bbcb0f0d8a2cfda0"),
    ("mixed-230", 10, "025c71a50fe864e89c808eedce529844c799acc621c8ce4aedd754f882dfeb08"),
    ("cleanup-231", 2, "ce2dd2a57ae78aeb396f2b405ab355ecc5efc76fbc8c724f56946966280ce603"),
    ("rename-232", 17, "8f90cfdbd88e97b3729694336a120627ef0141947cb854d10db01eabdc022be7"),
    ("mixed-233", 7, "43e55b085b52eacb37672a9353ef6e637f355968b6448fd8c46a60e26546450e"),
    ("cleanup-234", 15, "bdebb53e36270d4521af983407fe22e8b731e5a65f63da126c32fe7cdde1f1e4"),
    ("rename-235", 9, "18aed256580aa357b01c2694d0f240188a38fd5e0fda0c7bed8f4753f547db73"),
    ("mixed-236", 9, "6c7056aae06590f44c90010cedfc9f3d16fb83126a05ce99d3e6cf41d4dd74a8"),
    ("cleanup-237", 13, "24b5490e84c007a6b4189928b81b55c74b1411b319c6956f2a9532292f2085a3"),
    ("rename-238", 11, "b3329845eaf21c0caee8ed6a1f2dfd0c0cc982d57be5d3b5b17b3160b18f2814"),
    ("mixed-239", 39, "a289085df056340431310606671004580fa0463cd80ed13f7f0b5e085c5866e0"),
    ("cleanup-240", 23, "9c38f687a34f8b82166cc3e9405632c508c6eb9987f54691bb5c99dddf2b24f7"),
    ("rename-241", 1, "b024667f9c819c604e4298bff00e95d305ef70cfaad447218262856ed58778f5"),
    ("mixed-242", 7, "6f867680821959150acd5a8eda0f32e46bf71c9bf2d9c6cb2607f8c80020ebf8"),
    ("cleanup-243", 14, "efff4974846b17ca190fcf51acd2d8da2788ff80b67c84c75a5e6c6f9182c893"),
    ("rename-244", 11, "61eb2aaa6ac4980fa8d02951cff593e15ed9ab954ad0fc4971bb06c18762ed22"),
    ("mixed-245", 17, "5a1208ec2490df0c2d4044bcdfff8626618b66829da88a810c8006ba2f8860cc"),
    ("cleanup-246", 6, "1bb425cbd6251cbf550e76df812a50c85841708f1eb30b3e5f437770e2585a1a"),
    ("rename-247", 15, "508d1ab57d05ce8932719e448a5bbbdceafd3d6cccc6349deba2fb8888ae577d"),
    ("mixed-248", 16, "dd33a492c39f2e2b3c2a0bff67df79e4e218b33b48ef2e87a61baefd89166891"),
    ("cleanup-249", 42, "048544131c4746a816c95d611c91b01a13879f7c78bb5f4997cf12392d07db27"),
    ("rename-250", 23, "63c97c7fc7630f92b272839403c2af38c95bc38518d101139c6163e978d8e39b"),
    ("mixed-251", 11, "d7f9c2b87c6cc0604f33d1aea06d73dda53dae64f6d15c7a1b52283a61e66824"),
    ("cleanup-252", 5, "dfc9e27399f4bb529920f9097e3f12dbc27d68bcc787de6bed076c0b7e04e6d6"),
    ("rename-253", 12, "b6e2b9be55c5c32e3fe442b1453a3ad9ef0281997adea769ce90abb0694b17e0"),
    ("mixed-254", 4, "f4f8f3d6eff19cba145d9560862cf2d99ce2fdf61738a6f5cafb9d8ecdb56543"),
    ("cleanup-255", 3, "55120b10820317109d6fe6f13a6c261292f846bbcd3655d75940652a7297008e"),
    ("rename-256", 12, "29e640b2ecb5d5fa1584dfb3f8069e693b2390527fcd7a94719e07e33ec30857"),
    ("mixed-257", 12, "5a2321732073cd45d719c0c3c1da8588e36e4da4f6bbdd1cd737dfafd6be4273"),
    ("cleanup-258", 16, "21efd51cb4092985dcb3ac31c59f3f2c896dbf588e1f2b11d575b40c8b4a923c"),
    ("rename-259", 18, "1188f420eeedb018c4120dd65281348228a97b7b32ff41440a735220f61ac496"),
    ("mixed-260", 14, "fc49ca3bc642f8ec8f522717d7b563c7e4fef82cbdf7d6134e163d43203f27f5"),
    ("cleanup-261", 7, "89dac03056620c37bb6448e97c00414a0ba7e3b3a4a3275309fa2845f66d5c0b"),
    ("rename-262", None, "ValueError: duplicate operation id"),
    ("mixed-263", 18, "b2aecba513670866954b855d6f5686e8db307caacfcbd9de22d58e89c11ddd38"),
    ("cleanup-264", None, "ValueError: duplicate operation id"),
    ("rename-265", 19, "69088eb77713d580b2b89e49e7cef7940c488f7cc0d0264a74b6e16279fd1c17"),
    ("mixed-266", 15, "376e8a8ecc89f6271480bb45d314f2d893a69f1cb39569b44c0d4a3109bd40f5"),
    ("cleanup-267", 4, "83b0e8410d958da893edf898cfdbed0818c33276fb93d9479f7268faee1b4ea0"),
    ("rename-268", 20, "1be92bfd255559cb80001f5757a4a2c540af6d2187eaccaad1471d4d473e2d0f"),
    ("mixed-269", 27, "14d25f3e73caf74ae68d17ed816619c27b015a54ce0c3242c4a0a3a26aefa79a"),
    ("cleanup-270", 1, "7bdebeea91af65ece1e6c6a4d8d1a513d3ef456e572643a2f902920a3dfebfe6"),
    ("rename-271", 12, "e6878aa64b6f5d816d935a15e1e7e4043c1931bf7deccf4f441a839e59a12886"),
    ("mixed-272", 8, "674ba8aaec025b8efbc309f2e6036ee2f0cdc0e7aa40a26e6f72a45c19100826"),
    ("cleanup-273", 15, "291013ed7a68080f08f9800329c796b3f5c0373f0ce3f28eff748dc9582f102e"),
    ("rename-274", 4, "c3dcb14f8cb81cd132ef49c189b8c0f103120071f5e0874dc7813af53298974d"),
    ("mixed-275", 15, "c9dd034cae0ed33bd56b95094abea6533cc1f576e59b58b1fdcdc3a289655510"),
    ("cleanup-276", 6, "59cb0aef5fef9e1c66f152626d10470d3a98ca10ac0984079748495b1371f2bb"),
    ("rename-277", None, "ValueError: duplicate operation id"),
    ("mixed-278", 17, "5944559aae3196120c298e1e449f21c1d5ed6ada4838e9c8f5a626eae10ca859"),
    ("cleanup-279", 5, "c5a4c29cb613a56a80702dde52634fd4ca1aecc21fb17e01137ba84394ff8ff8"),
    ("rename-280", 7, "5b4ad82cce89e408654dee9460df186b55eb13ddf70aa0c75dea9ccdf7238bd3"),
    ("mixed-281", 20, "84474d4508c4c3199feef3e13cdfd0aead0f07eb51343461f906dad5af9b9fbe"),
    ("cleanup-282", 6, "d8ff35e25e10bfa02de15de85ce93963db5f2886b844ad80f100300bce82e0a1"),
    ("rename-283", 5, "691cd07cb9e7cfa4ce6ac0163104719fd0f2bbc387160a0edf9b5fe64ea8494a"),
    ("mixed-284", 11, "9fb155bbc6f1c4eb5052673b21dd385f16bdbf6a444574f8cfe79d26dae3f718"),
    ("cleanup-285", 5, "10c914035e7fc50b0a1d714649f21b63cf0db920a6112ee5dc62747e5036784a"),
    ("rename-286", 17, "33b5223420dc71d983e5a323e2ac68dd037c538af3ce8d85396cd1f188a899ed"),
    ("mixed-287", 15, "df4a3c6b825b204d66c5293cca586304a387203962ac5bcbf5672325ae81f970"),
    ("cleanup-288", 16, "756f949dfe327e36f8a535fb7b04b9546a7250379cc7686dff4c1ba2a718ba9e"),
    ("rename-289", 28, "f7cc3e21e9955c49ea27549f704414e049c493bdaac2e808333a109fba24f43f"),
    ("mixed-290", 10, "7512fb4ce84f26d79bc94ed5a8428b575688e525f2c27d54ac3d96c1b22c4ea2"),
    ("cleanup-291", 5, "a8b6841ef9020205960b36acdd653f9b9217dfd1b16687f1922ca34158770b56"),
    ("rename-292", 12, "df8651f751d698684a9ac69e9fb391eac178052dbd8b5c24c39c7019ae94a737"),
    ("mixed-293", 16, "67381c3663054887a08fb2351c6e65b93267df61d7ab4ea77900ceda86e1dc1f"),
    ("cleanup-294", 15, "eec18437b9e945b5b51f8dc00e641d78bbbb1d986bcb6f3a0f2b3dbe211105b2"),
    ("rename-295", 7, "8423589f2fb5da9017c1201f65c629b59cfe1402dc4d1f144d88161a05d2d04d"),
    ("mixed-296", 20, "1cd420eb8eb6d641c22959524236f705041b5546469230c7076b0fa8bcb29d0e"),
    ("cleanup-297", 7, "9829e18c5d92e554fb857df817c366de2dbc1798856c5440e672031d30e10270"),
    ("rename-298", 7, "bdfc34e11ab4739ed4ef53e084efc996ebae384747cda84e62ebecef69065677"),
    ("mixed-299", 50, "e4d671eb82249807c2868109d5d758fae1aa0dcdc101bc30ab64a54095df7219"),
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
    "slash-spelled": 50,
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
    "slash-respelled-source": 5,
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
