"""Saved Setup presets in their own versioned file beside settings.json (M2-B13a).

``presets.json`` holds presets only: a sync preset's source, target and full
Setup options, or an inventory preset's root. A location is a volume identity
and a volume-relative path, never drive-letter text; applying one admits it
afresh, so a preset confers no admission authority. The file has its own
version and step table, one ``.bak`` generation per save and a kept copy before
any migration rewrite. A damaged file refuses saves until its explicit
recovery sets it aside; a newer one is refused and left as it is. Nothing here
resets the file silently, and nothing reads or writes settings or a database.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import unicodedata
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import StrEnum
from pathlib import Path
from types import MappingProxyType

from namisync.core.models import MAX_VOLUME_TEXT_UTF16_UNITS, VolumeId
from namisync.core.pathing import PathValidationError, validate_relative_path
from namisync.core.place_identity import observe_place
from namisync.core.planning import (
    DeletionPolicy,
    FILTER_PATTERN_LIMIT,
    FILTER_TOTAL_UTF8_LIMIT,
    FilterSet,
    PreservationPolicy,
)
from namisync.core.scalars import MAX_PATH_UTF16_UNITS, require_utf16_path

# The store follows the settings store's pattern and reuses its file
# primitives (M2-B18): a read shares delete, a replacement renames with POSIX
# semantics, and the path is spelled from its resolved parent folder.
from .settings import (
    SemanticSettings,
    _WindowsNamedMutex,
    _atomic_write,
    _open_shared_for_read,
    _settings_file_place,
)


PRESETS_SCHEMA_VERSION = 1
PRESETS_OLDEST_VERSION = 1
# Source version -> the step that returns that document at the next version.
# Every version from the oldest supported one up to the current one needs an
# entry (tested). A step reads and returns plain JSON values only.
PRESETS_MIGRATION_STEPS: Mapping[int, Callable[[dict], dict]] = MappingProxyType({})

MAX_PRESETS = 32
MAX_PRESET_NAME_CHARACTERS = 64

# The most JSON output bytes one input code unit or UTF-8 byte can take: a
# control character is written as ``\u00XX``.
_ESCAPED = 6
_LOCATION_SKELETON = {"fs_type": "", "relative_path": "", "volume_serial": ""}
_SYNC_SKELETON = {
    "kind": "sync",
    "name": "",
    "options": {
        "deletion_policy": "additive",
        "filters": [],
        "preserve_acl": False,
        "preserve_created": False,
        "propagate_source_casing": False,
        "trash_on_update": False,
        "verify_after_execute": False,
    },
    "source": _LOCATION_SKELETON,
    "target": _LOCATION_SKELETON,
}


def _canonical(value: object) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
    ).encode("utf-8")


# A sync preset is the longest kind. Each variable text adds at most
# ``_ESCAPED`` bytes per unit; filters add their quotes and commas.
_LONGEST_PRESET = (
    len(_canonical(_SYNC_SKELETON))
    + MAX_PRESET_NAME_CHARACTERS * 2 * _ESCAPED
    + 2 * (2 * MAX_VOLUME_TEXT_UTF16_UNITS + MAX_PATH_UTF16_UNITS) * _ESCAPED
    + FILTER_TOTAL_UTF8_LIMIT * _ESCAPED
    + FILTER_PATTERN_LIMIT * 3
)
PRESETS_MAX_BYTES = (
    len(_canonical({"presets": [], "schema_version": 10**9})) + 1
    + MAX_PRESETS * _LONGEST_PRESET
    + MAX_PRESETS - 1
)


class PresetsRefused(ValueError):
    """A presets change or recovery was refused; nothing was written.

    ``reason`` is one of ``REFUSAL_REASONS``.
    """

    def __init__(self, reason: str, message: str) -> None:
        if reason not in REFUSAL_REASONS:
            raise ValueError(f"unknown presets refusal reason: {reason}")
        super().__init__(message)
        self.reason = reason


REFUSAL_REASONS = frozenset({
    "damaged",
    "newer-version",
    "limit",
    "name-invalid",
    "name-taken",
    "not-found",
    "not-damaged",
    "order-changed",
})


class PresetsState(StrEnum):
    READY = "ready"
    DAMAGED = "damaged"
    NEWER_VERSION = "newer-version"


@dataclass(frozen=True, slots=True)
class PresetLocation:
    """A location as a volume identity and a canonical volume-relative path."""

    volume_id: VolumeId
    relative_path: str

    def __post_init__(self) -> None:
        if type(self.volume_id) is not VolumeId:
            raise TypeError("preset location volume must be VolumeId")
        VolumeId(self.volume_id.serial, self.volume_id.fs_type)
        validate_relative_path(self.relative_path, allow_root=True)
        # Its canonical spelling differs only in separators.
        if "/" in self.relative_path:
            raise ValueError("preset location relative path is not canonical")
        # Windows names hold none, so no admitted folder has one; refusing them
        # keeps every listed path within three output bytes per UTF-16 unit.
        if any(character < " " for character in self.relative_path):
            raise ValueError("preset location relative path holds a control character")


@dataclass(frozen=True, slots=True)
class SyncPreset:
    name: str
    source: PresetLocation
    target: PresetLocation
    options: SemanticSettings

    def __post_init__(self) -> None:
        require_preset_name(self.name)
        for location in (self.source, self.target):
            if type(location) is not PresetLocation:
                raise TypeError("sync preset locations must be PresetLocation")
            location.__post_init__()
        if type(self.options) is not SemanticSettings:
            raise TypeError("sync preset options must be SemanticSettings")
        self.options.__post_init__()
        if self.options.preservation.preserve_ads:
            raise ValueError("a preset holds Setup options, which never preserve ADS")


@dataclass(frozen=True, slots=True)
class InventoryPreset:
    name: str
    root: PresetLocation

    def __post_init__(self) -> None:
        require_preset_name(self.name)
        if type(self.root) is not PresetLocation:
            raise TypeError("inventory preset root must be PresetLocation")
        self.root.__post_init__()


Preset = SyncPreset | InventoryPreset


@dataclass(frozen=True, slots=True)
class PresetsSnapshot:
    """What ``presets.json`` holds now; presets only when it is ready.

    ``version`` is the file's own version (older ones are migrated in memory
    and rewritten only by a save), or ``None`` when there is no file.
    """

    state: PresetsState
    presets: tuple[Preset, ...] = ()
    version: int | None = None
    detail: str | None = None


def require_preset_name(value: object) -> str:
    """Admit a name of 1 to 64 characters, no control characters, no edge spaces."""

    if type(value) is not str:
        raise PresetsRefused("name-invalid", "a preset name must be text")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise PresetsRefused("name-invalid", "a preset name must be valid Unicode") from None
    if not 1 <= len(value) <= MAX_PRESET_NAME_CHARACTERS:
        raise PresetsRefused(
            "name-invalid",
            f"a preset name has 1 to {MAX_PRESET_NAME_CHARACTERS} characters",
        )
    if value != value.strip() or any(
        unicodedata.category(character) == "Cc" for character in value
    ):
        raise PresetsRefused(
            "name-invalid",
            "a preset name cannot start or end with a space or hold a control character",
        )
    return value


def preset_name_key(name: str) -> str:
    """The key preset names are unique by: their text ignoring case."""

    return name.casefold()


class PresetStore:
    """Atomic reads and cross-process serialized changes of ``presets.json``."""

    def __init__(
        self,
        path: str | os.PathLike[str],
        *,
        mutex_timeout_seconds: float = 30.0,
    ) -> None:
        if mutex_timeout_seconds <= 0:
            raise ValueError("presets mutex timeout must be positive")
        raw = os.fspath(path)
        require_utf16_path(raw, "presets path")
        resolved = str(_settings_file_place(raw))
        require_utf16_path(resolved, "presets path")
        self.path = Path(resolved)
        self.backup_path = self.path.with_name(self.path.name + ".bak")
        self._mutex_timeout_seconds = mutex_timeout_seconds

    def mutex_name(self) -> str:
        """The named mutex every change takes, from the folder's identity.

        Decided by ``core.place_identity`` (M2-B16), so every spelling of the
        folder names one mutex. Ask it once the folder exists: a missing
        folder is observed through its nearest existing ancestor.
        """

        place = observe_place(self.path.parent)
        if place.identity is not None and not place.tail:
            material = f"{place.identity[0]}:{place.identity[1]}"
        else:
            material = place.spelling
        digest = hashlib.sha256(material.encode("utf-8")).hexdigest()
        return rf"Local\NamiSync.Presets.{digest}"

    def read(self) -> PresetsSnapshot:
        payload = self._read_payload()
        if payload is None:
            return PresetsSnapshot(PresetsState.READY)
        return _decode(payload)

    def add(self, preset: Preset) -> Preset:
        """Append one preset; refused when its name is taken or 32 exist."""

        preset = _exact_preset(preset)

        def change(current: tuple[Preset, ...]) -> tuple[Preset, ...]:
            key = preset_name_key(preset.name)
            if any(preset_name_key(item.name) == key for item in current):
                raise PresetsRefused("name-taken", "another preset already has that name")
            if len(current) >= MAX_PRESETS:
                raise PresetsRefused(
                    "limit", f"NamiSync keeps at most {MAX_PRESETS} presets",
                )
            return (*current, preset)

        self._change(change)
        return preset

    def rename(self, name: str, new_name: str) -> Preset:
        require_preset_name(new_name)
        renamed: list[Preset] = []

        def change(current: tuple[Preset, ...]) -> tuple[Preset, ...]:
            index = _index_of(current, name)
            new_key = preset_name_key(new_name)
            if any(
                preset_name_key(item.name) == new_key
                for position, item in enumerate(current)
                if position != index
            ):
                raise PresetsRefused("name-taken", "another preset already has that name")
            old = current[index]
            new = (
                SyncPreset(new_name, old.source, old.target, old.options)
                if type(old) is SyncPreset
                else InventoryPreset(new_name, old.root)
            )
            renamed.append(new)
            return (*current[:index], new, *current[index + 1:])

        self._change(change)
        return renamed[0]

    def delete(self, name: str) -> None:
        def change(current: tuple[Preset, ...]) -> tuple[Preset, ...]:
            index = _index_of(current, name)
            return (*current[:index], *current[index + 1:])

        self._change(change)

    def reorder(
        self, kind: str, names: tuple[str, ...], from_index: int, to_index: int,
    ) -> None:
        """Move one preset to its final index within the reviewed kind."""
        if (
            kind not in ("sync", "inventory")
            or type(names) is not tuple or not 2 <= len(names) <= MAX_PRESETS
            or type(from_index) is not int or not 0 <= from_index < len(names)
            or type(to_index) is not int or not 0 <= to_index < len(names)
            or from_index == to_index
        ):
            raise ValueError("invalid preset move")
        selected = SyncPreset if kind == "sync" else InventoryPreset

        def change(current: tuple[Preset, ...]) -> tuple[Preset, ...]:
            moving = [preset for preset in current if type(preset) is selected]
            if tuple(preset.name for preset in moving) != names:
                raise PresetsRefused("order-changed", "the saved preset list changed")
            moving.insert(to_index, moving.pop(from_index))
            ordered = iter(moving)
            return tuple(next(ordered) if type(p) is selected else p for p in current)

        self._change(change)

    def set_aside(self) -> Path:
        """Move a damaged file aside, so presets start empty; the one recovery.

        Refused unless the file is damaged now: a ready or newer file is never
        moved. Returns the name it was moved to, beside it.
        """

        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._mutex():
            payload = self._read_payload()
            if payload is None or _decode(payload).state is not PresetsState.DAMAGED:
                raise PresetsRefused("not-damaged", "presets.json is not damaged")
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            for attempt in range(1, 1000):
                suffix = f".damaged-{stamp}" + ("" if attempt == 1 else f"-{attempt}")
                aside = self.path.with_name(self.path.name + suffix)
                try:
                    os.rename(self.path, aside)
                except FileExistsError:
                    continue
                return aside
            raise FileExistsError("no free name to set presets.json aside")

    def _change(self, change: Callable[[tuple[Preset, ...]], tuple[Preset, ...]]) -> None:
        # The folder first, so the mutex is named from the folder itself.
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._mutex():
            payload = self._read_payload()
            snapshot = (
                PresetsSnapshot(PresetsState.READY) if payload is None else _decode(payload)
            )
            if snapshot.state is PresetsState.DAMAGED:
                raise PresetsRefused(
                    "damaged",
                    "presets.json is damaged; recover it before saving presets",
                )
            if snapshot.state is PresetsState.NEWER_VERSION:
                raise PresetsRefused(
                    "newer-version",
                    "presets.json was written by a newer NamiSync; use that version",
                )
            updated = change(snapshot.presets)
            if (
                updated == snapshot.presets
                and snapshot.version == PRESETS_SCHEMA_VERSION
            ):
                return
            encoded = _encode(updated)
            if payload is not None and snapshot.version != PRESETS_SCHEMA_VERSION:
                _publish_kept_copy(self.path, payload, snapshot.version)
            # The .bak first: after a kill at any point, presets.json is the
            # old or the new document and the .bak a whole one.
            if payload is not None:
                _atomic_write(self.backup_path, payload)
            elif not self.backup_path.exists():
                _atomic_write(self.backup_path, encoded)
            _atomic_write(self.path, encoded)

    def _mutex(self) -> _WindowsNamedMutex:
        return _PresetsMutex(
            self.mutex_name(), timeout_seconds=self._mutex_timeout_seconds,
        )

    def _read_payload(self) -> bytes | None:
        try:
            with _open_shared_for_read(self.path) as stream:
                return stream.read(PRESETS_MAX_BYTES + 1)
        except FileNotFoundError:
            return None


class _PresetsMutex(_WindowsNamedMutex):
    def __enter__(self) -> _PresetsMutex:
        try:
            super().__enter__()
        except TimeoutError:
            raise TimeoutError("timed out waiting to save presets") from None
        return self


def _exact_preset(value: object) -> Preset:
    if type(value) is SyncPreset:
        return SyncPreset(value.name, value.source, value.target, value.options)
    if type(value) is InventoryPreset:
        return InventoryPreset(value.name, value.root)
    raise TypeError("a preset must be SyncPreset or InventoryPreset")


def _index_of(presets: tuple[Preset, ...], name: object) -> int:
    if type(name) is str:
        key = preset_name_key(name)
        for index, item in enumerate(presets):
            if preset_name_key(item.name) == key:
                return index
    raise PresetsRefused("not-found", "no preset has that name")


def _publish_kept_copy(path: Path, payload: bytes, version: int | None) -> Path:
    """Keep an older version's bytes before a save rewrites them; never replaced."""

    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent,
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        for attempt in range(1, 1000):
            suffix = f".v{version}.bak" if attempt == 1 else f".v{version}-{attempt}.bak"
            kept = path.with_name(path.name + suffix)
            try:
                # A rename that never replaces: an earlier kept copy stays.
                os.rename(temporary, kept)
            except FileExistsError:
                continue
            return kept
        raise FileExistsError("no free name for the kept presets copy")
    finally:
        temporary.unlink(missing_ok=True)


def _encode(presets: tuple[Preset, ...]) -> bytes:
    if len(presets) > MAX_PRESETS:
        raise ValueError("presets exceed their limit")
    keys = [preset_name_key(_exact_preset(item).name) for item in presets]
    if len(set(keys)) != len(keys):
        raise ValueError("preset names must be unique ignoring case")
    encoded = _canonical(
        {
            "presets": [_preset_object(item) for item in presets],
            "schema_version": PRESETS_SCHEMA_VERSION,
        }
    ) + b"\n"
    if len(encoded) > PRESETS_MAX_BYTES:
        raise RuntimeError("presets encoding exceeded its derived byte limit")
    return encoded


def _location_object(location: PresetLocation) -> dict[str, object]:
    return {
        "fs_type": location.volume_id.fs_type,
        "relative_path": location.relative_path,
        "volume_serial": location.volume_id.serial,
    }


def _preset_object(preset: Preset) -> dict[str, object]:
    if type(preset) is InventoryPreset:
        return {"kind": "inventory", "name": preset.name, "root": _location_object(preset.root)}
    options = preset.options
    return {
        "kind": "sync",
        "name": preset.name,
        "options": {
            "deletion_policy": options.deletion_policy.value,
            "filters": list(options.filters.patterns),
            "preserve_acl": options.preservation.preserve_acl,
            "preserve_created": options.preservation.preserve_created,
            "propagate_source_casing": options.propagate_source_casing,
            "trash_on_update": options.trash_on_update,
            "verify_after_execute": options.verify_after_execute,
        },
        "source": _location_object(preset.source),
        "target": _location_object(preset.target),
    }


class _Damaged(Exception):
    pass


def _decode(payload: bytes) -> PresetsSnapshot:
    if len(payload) > PRESETS_MAX_BYTES:
        return _damaged("presets.json exceeds its byte limit")
    # Hostile JSON also fails as an integer past Python's digit limit
    # (ValueError, not only JSONDecodeError) or as nesting past the recursion
    # limit; both read as damaged.
    try:
        document = json.loads(payload.decode("utf-8"), object_pairs_hook=_unique_object)
    except (UnicodeDecodeError, ValueError, RecursionError, _Damaged):
        return _damaged("presets.json is not valid UTF-8 JSON with unique keys")
    if type(document) is not dict:
        return _damaged("presets.json must contain one JSON object")
    version = document.get("schema_version")
    if type(version) is not int:
        return _damaged("presets.json has no integer schema version")
    if version > PRESETS_SCHEMA_VERSION:
        return PresetsSnapshot(
            PresetsState.NEWER_VERSION,
            version=version,
            detail=f"presets.json version {version} is newer than this NamiSync's",
        )
    if version < PRESETS_OLDEST_VERSION:
        return _damaged(f"presets.json version {version} is not supported")
    try:
        current = version
        while current < PRESETS_SCHEMA_VERSION:
            document = PRESETS_MIGRATION_STEPS[current](document)
            current += 1
            if type(document) is not dict or document.get("schema_version") != current:
                raise _Damaged
        presets = _decode_current(document)
    except (_Damaged, KeyError, TypeError, ValueError, RecursionError):
        return _damaged("presets.json holds a value this version cannot read")
    return PresetsSnapshot(PresetsState.READY, presets, version)


def _damaged(detail: str) -> PresetsSnapshot:
    return PresetsSnapshot(PresetsState.DAMAGED, detail=detail)


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    value: dict[str, object] = {}
    for key, item in pairs:
        if key in value:
            raise _Damaged
        value[key] = item
    return value


def _decode_current(document: dict) -> tuple[Preset, ...]:
    _require_keys(document, {"presets", "schema_version"})
    items = document["presets"]
    if type(items) is not list or len(items) > MAX_PRESETS:
        raise _Damaged
    presets = tuple(_decode_preset(item) for item in items)
    keys = {preset_name_key(item.name) for item in presets}
    if len(keys) != len(presets):
        raise _Damaged
    return presets


def _decode_preset(value: object) -> Preset:
    if type(value) is not dict:
        raise _Damaged
    kind = value.get("kind")
    if kind == "inventory":
        _require_keys(value, {"kind", "name", "root"})
        return InventoryPreset(value["name"], _decode_location(value["root"]))
    if kind == "sync":
        _require_keys(value, {"kind", "name", "options", "source", "target"})
        return SyncPreset(
            value["name"],
            _decode_location(value["source"]),
            _decode_location(value["target"]),
            _decode_options(value["options"]),
        )
    raise _Damaged


def _decode_location(value: object) -> PresetLocation:
    _require_keys(value, {"fs_type", "relative_path", "volume_serial"})
    try:
        return PresetLocation(
            VolumeId(value["volume_serial"], value["fs_type"]),  # type: ignore[index]
            value["relative_path"],  # type: ignore[index]
        )
    except PathValidationError as error:
        raise _Damaged from error


def _decode_options(value: object) -> SemanticSettings:
    _require_keys(value, {
        "deletion_policy", "filters", "preserve_acl", "preserve_created",
        "propagate_source_casing", "trash_on_update", "verify_after_execute",
    })
    assert type(value) is dict
    filters = value["filters"]
    if (
        type(filters) is not list
        or len(filters) > FILTER_PATTERN_LIMIT
        or not all(type(item) is str for item in filters)
        or type(value["deletion_policy"]) is not str
        or not all(
            type(value[key]) is bool
            for key in (
                "preserve_acl", "preserve_created", "propagate_source_casing",
                "trash_on_update", "verify_after_execute",
            )
        )
    ):
        raise _Damaged
    return SemanticSettings(
        filters=FilterSet(tuple(filters)),
        deletion_policy=DeletionPolicy(value["deletion_policy"]),
        trash_on_update=value["trash_on_update"],
        preservation=PreservationPolicy(
            preserve_ads=False,
            preserve_created=value["preserve_created"],
            preserve_acl=value["preserve_acl"],
        ),
        propagate_source_casing=value["propagate_source_casing"],
        verify_after_execute=value["verify_after_execute"],
    )


def _require_keys(value: object, keys: set[str]) -> None:
    if type(value) is not dict or set(value) != keys:
        raise _Damaged


__all__ = [
    "InventoryPreset",
    "MAX_PRESETS",
    "MAX_PRESET_NAME_CHARACTERS",
    "PRESETS_MAX_BYTES",
    "PRESETS_MIGRATION_STEPS",
    "PRESETS_OLDEST_VERSION",
    "PRESETS_SCHEMA_VERSION",
    "Preset",
    "PresetLocation",
    "PresetStore",
    "PresetsRefused",
    "PresetsSnapshot",
    "PresetsState",
    "REFUSAL_REASONS",
    "SyncPreset",
    "preset_name_key",
    "require_preset_name",
]
