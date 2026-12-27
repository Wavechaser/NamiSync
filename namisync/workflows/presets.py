"""Primitive views of saved presets for the service and adapters (M2-B13a).

``db.presets`` owns the file; the runtime admits a preset's locations afresh
and returns these values, so no adapter sees the store or a stored location.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from namisync.core.models import MAX_VOLUME_TEXT_UTF16_UNITS, VolumeId
from namisync.core.planning import FILTER_PATTERN_LIMIT, canonical_json_bytes
from namisync.core.scalars import require_utf16_text
from namisync.db.presets import (
    MAX_PRESETS,
    REFUSAL_REASONS,
    InventoryPreset,
    Preset,
    PresetsState,
)
from namisync.workflows.inventory import PresetLocationAdmission
from namisync.workflows.views import SetupOptionsView, setup_defaults_view


# The store's reasons, and the runtime's own: a location that no longer
# resolves or a pair that overlaps when saved, options Setup would refuse, and
# a presets.json placed on settings or a database file.
PRESET_REFUSAL_REASONS = REFUSAL_REASONS | {
    "location-unavailable",
    "locations-overlap",
    "options-invalid",
    "placement",
}
PRESET_FILE_STATES = frozenset(state.value for state in PresetsState)


@dataclass(frozen=True, slots=True)
class PresetFlagsView:
    """A sync preset's option switches as applying it would set them.

    Its filters are counted only; their text reaches Setup through an apply.
    """

    deletion_policy: str
    trash_on_update: bool
    preserve_created: bool
    preserve_acl: bool
    propagate_source_casing: bool
    verify_after_execute: bool
    filter_count: int

    def __post_init__(self) -> None:
        if (
            type(self.filter_count) is not int
            or not 0 <= self.filter_count <= FILTER_PATTERN_LIMIT
        ):
            raise ValueError("preset filter count is out of range")
        if type(self.deletion_policy) is not str or self.deletion_policy not in {"trash", "additive"} or any(
            type(item) is not bool
            for item in (
                self.trash_on_update,
                self.preserve_created,
                self.preserve_acl,
                self.propagate_source_casing,
                self.verify_after_execute,
            )
        ):
            raise ValueError("preset flags are malformed")


@dataclass(frozen=True, slots=True)
class PresetView:
    """One preset's name, kind and saved volume-relative paths ("" for a volume root).

    A sync preset also carries its option flags; an inventory preset has none.
    """

    name: str
    kind: str
    folders_key: str
    source: str | None = None
    target: str | None = None
    root: str | None = None
    flags: PresetFlagsView | None = None
    source_serial: str | None = None
    target_serial: str | None = None
    root_serial: str | None = None
    volumes: tuple[VolumeId, ...] = ()

    def __post_init__(self) -> None:
        if type(self.name) is not str or self.kind not in {"sync", "inventory"}:
            raise ValueError("preset view is malformed")
        locations = (self.source, self.target) if self.kind == "sync" else (self.root,)
        absent = (self.root,) if self.kind == "sync" else (self.source, self.target)
        if any(type(item) is not str for item in locations) or any(
            item is not None for item in absent
        ):
            raise ValueError("preset view locations do not match its kind")
        for path, serial in (
            (self.source, self.source_serial), (self.target, self.target_serial),
            (self.root, self.root_serial),
        ):
            if path is None and serial is not None:
                raise ValueError("absent folder has a serial")
            if path is not None:
                require_utf16_text(
                    serial, "preset serial", maximum_units=MAX_VOLUME_TEXT_UTF16_UNITS,
                    allow_empty=False,
                )
        if self.kind == "inventory":
            if self.flags is not None:
                raise ValueError("an inventory preset has no option flags")
        elif type(self.flags) is not PresetFlagsView:
            raise ValueError("a sync preset carries its option flags")
        else:
            self.flags.__post_init__()


@dataclass(frozen=True, slots=True)
class PresetsView:
    """The file's state and, when it is ready, its presets in saved order."""

    state: str
    presets: tuple[PresetView, ...] = ()

    def __post_init__(self) -> None:
        if self.state not in PRESET_FILE_STATES:
            raise ValueError("presets state is unknown")
        if self.state != PresetsState.READY.value and self.presets:
            raise ValueError("only a ready presets file lists presets")


@dataclass(frozen=True, slots=True)
class PresetChangeView:
    """A save, rename, delete, reorder or recovery and any refusal reason.

    ``set_aside`` is the file name a recovery moved ``presets.json`` to.
    """

    disposition: str
    reason: str | None = None
    preset: PresetView | None = None
    set_aside: str | None = None

    def __post_init__(self) -> None:
        if self.disposition not in {"saved", "renamed", "deleted", "reordered", "set-aside", "refused"}:
            raise ValueError("preset change disposition is unknown")
        if (self.disposition == "refused") != (self.reason is not None) or (
            self.reason is not None and self.reason not in PRESET_REFUSAL_REASONS
        ):
            raise ValueError("preset change reason does not match its disposition")


@dataclass(frozen=True, slots=True)
class PresetAvailabilityView:
    """Fresh location states of one preset, without admission or a slot."""

    name: str
    folders_key: str
    source: str | None = None
    target: str | None = None
    root: str | None = None
    source_label: str | None = None
    target_label: str | None = None
    root_label: str | None = None


@dataclass(frozen=True, slots=True)
class PresetProbeView:
    state: str
    presets: tuple[PresetAvailabilityView, ...] = ()


@dataclass(frozen=True, slots=True)
class PresetApplicationView:
    """A preset's locations admitted afresh, and its options shown openly.

    Each location is the fresh admission; the adapter makes a folder slot
    only from a resolved one. Refused, it carries only the reason.
    """

    disposition: str
    reason: str | None = None
    preset: PresetView | None = None
    source: PresetLocationAdmission | None = None
    target: PresetLocationAdmission | None = None
    root: PresetLocationAdmission | None = None
    options: SetupOptionsView | None = None

    def __post_init__(self) -> None:
        if self.disposition not in {"applied", "refused"}:
            raise ValueError("preset application disposition is unknown")
        if (self.disposition == "refused") != (self.reason is not None) or (
            self.reason is not None and self.reason not in PRESET_REFUSAL_REASONS
        ):
            raise ValueError("preset application reason does not match its disposition")


def preset_flags(options: SetupOptionsView) -> PresetFlagsView:
    """The switches of Setup options; a listing's flags and an apply's agree."""

    return PresetFlagsView(
        options.deletion_policy,
        options.trash_on_update,
        options.preservation.preserve_created,
        options.preservation.preserve_acl,
        options.propagate_source_casing,
        options.verify_after_execute,
        len(options.filters),
    )


def preset_folders_key(preset: Preset) -> str:
    """Compare saved folders across listings and probes, independent of name and options."""

    locations = (preset.root,) if type(preset) is InventoryPreset else (preset.source, preset.target)
    folders = [
        [location.volume_id.serial, location.volume_id.fs_type, location.relative_path]
        for location in locations
    ]
    return hashlib.sha256(canonical_json_bytes(folders)).hexdigest()


def preset_view(preset: Preset) -> PresetView:
    key = preset_folders_key(preset)
    if type(preset) is InventoryPreset:
        return PresetView(
            preset.name, "inventory", key, root=preset.root.relative_path,
            root_serial=preset.root.volume_id.serial, volumes=(preset.root.volume_id,),
        )
    return PresetView(
        preset.name,
        "sync",
        key,
        source=preset.source.relative_path,
        target=preset.target.relative_path,
        volumes=(preset.source.volume_id, preset.target.volume_id),
        source_serial=preset.source.volume_id.serial,
        target_serial=preset.target.volume_id.serial,
        # The projection apply_preset puts in Setup, so both read the same values.
        flags=preset_flags(setup_defaults_view(preset.options)),
    )


__all__ = [
    "MAX_PRESETS",
    "PRESET_REFUSAL_REASONS",
    "PresetApplicationView",
    "PresetAvailabilityView",
    "PresetChangeView",
    "PresetFlagsView",
    "PresetProbeView",
    "PresetView",
    "PresetsView",
    "preset_flags",
    "preset_folders_key",
    "preset_view",
]
