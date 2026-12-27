"""Physical-disk scheduling keys for registered workflow checkpoints (M2-A8).

The dispatcher calls one :class:`DiskSchedulingReader` per pass with each current
checkpoint before each start attempt. It names the local roots that start will
touch, reads which physical disks back each root's volume afresh, and answers
one plain ``("disk", number)`` key per disk that counts as spinning, so sessions
sharing a spinning disk start one at a time within one dispatcher.
Each product process composes one service and so one dispatcher.

Roots are resolved from the checkpoint's paths at read time rather than from a
volume name captured at admission: no checkpoint has a place for one, and a
stale or unreadable root costs only speed. An inventory or integrity binding's
volume is found by its recorded volume identity, so a volume that moved to
another letter is still keyed by its own disks. A root that core does not read as a
local volume (UNC, mapped network or ``subst`` roots), a root that cannot be
read and an unknown checkpoint contribute no keys; reading never refuses.
Nothing here is stored, recorded or published.
"""

from __future__ import annotations

import os
from collections.abc import Iterable

from namisync.core.disk_topology import (
    BUS_TYPE_UNKNOWN,
    DiskFact,
    counts_as_spinning,
    disk_facts,
    logical_drive_roots,
    volume_name,
)
from namisync.core.models import VolumeId
from namisync.core.root_authority import observe_native_volume
from namisync.workflows.comparison import ComparisonCheckpoint
from namisync.workflows.inventory import (
    IntegrityWorkflowRequest,
    InventoryWorkflowRequest,
    LocationBinding,
)
from namisync.workflows.models import ExecutionCheckpoint, PlanRequest
from namisync.workflows.storage import StorageCheckpoint

DISK_KEY = "disk"
_DiskKeys = frozenset[tuple[str, int]]


class DiskSchedulingReader:
    """Share complete observations of matching selected mounts for one pass."""

    def __init__(self) -> None:
        self._selected: dict[tuple[str, VolumeId], _DiskKeys] = {}

    def __call__(self, checkpoint: object) -> _DiskKeys:
        kind = type(checkpoint)
        if kind is InventoryWorkflowRequest or kind is IntegrityWorkflowRequest:
            return self._binding_keys(checkpoint.binding)
        return _keys(fact for name in _volume_names(checkpoint) for fact in _facts(name))

    def _binding_keys(self, binding: LocationBinding) -> _DiskKeys:
        identity = (binding.selected_mount, binding.volume_id)
        if identity in self._selected:
            return self._selected[identity]
        match = _binding_volume(binding)
        if match is None:
            return frozenset()
        mount, name = match
        facts = _facts(name)
        keys = _keys(facts)
        if mount == binding.selected_mount and facts and all(
            fact.bus_type not in (None, BUS_TYPE_UNKNOWN)
            and fact.incurs_seek_penalty is not None
            for fact in facts
        ):
            self._selected[identity] = keys
        return keys


def read_disk_scheduling_keys(checkpoint: object) -> _DiskKeys:
    """Read one checkpoint independently of every scheduling pass."""

    return DiskSchedulingReader()(checkpoint)


def _facts(name: str) -> tuple[DiskFact, ...]:
    try:
        return disk_facts(name)
    except (OSError, ValueError):
        return ()


def _keys(facts: Iterable[DiskFact]) -> _DiskKeys:
    return frozenset(
        (DISK_KEY, fact.disk_number) for fact in facts if counts_as_spinning(fact)
    )


def _volume_names(checkpoint: object) -> tuple[str, ...]:
    """Name each distinct local volume the checkpoint's start will touch."""

    kind = type(checkpoint)
    if kind is PlanRequest:
        roots = (checkpoint.source_path, checkpoint.target_path)
    elif kind is ComparisonCheckpoint:
        roots = (checkpoint.request.a, checkpoint.request.b)
    elif kind is StorageCheckpoint:
        roots = (checkpoint.request.path,)
    elif kind is ExecutionCheckpoint:
        plan = checkpoint.plan
        roots = (plan.source_root.path, plan.target_root.path)
    else:
        return ()
    names: list[str] = []
    for root in dict.fromkeys(os.path.normcase(root) for root in roots):
        try:
            names.append(volume_name(root))
        except (OSError, ValueError):
            continue
    return tuple(dict.fromkeys(names))


def _binding_volume(binding: LocationBinding) -> tuple[str, str] | None:
    """Name the binding's volume where it is mounted now, by its volume identity.

    A binding keeps the mounts it was reviewed at, and its volume may since
    have moved to another letter, as the workflow's own resolution allows.
    The selected mount is tried first, then the other recorded mounts; only
    when none holds the volume are the current drive letters listed and
    tried. The first match is enough for an advisory key. Only a candidate
    that core names as a local volume is observed, so a network letter is
    never touched.
    """

    tried: set[str] = set()

    def first_match(mounts) -> tuple[str, str] | None:
        for mount in mounts:
            key = os.path.normcase(mount)
            if key in tried:
                continue
            tried.add(key)
            try:
                name = volume_name(mount)
                if observe_native_volume(mount).volume_id == binding.volume_id:
                    return mount, name
            except (OSError, ValueError):
                continue
        return None

    match = first_match((binding.selected_mount, *binding.expected_mounts))
    if match is None:
        try:
            letters = logical_drive_roots()
        except OSError:
            letters = ()
        match = first_match(letters)
    return match


