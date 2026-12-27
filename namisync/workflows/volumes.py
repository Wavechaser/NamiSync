"""Read-only volume overview. No configuration, admission or custody."""

from dataclasses import dataclass

from namisync.core import disk_topology as topology
from namisync.core.models import VolumeId


# Windows DRIVE_* and STORAGE_BUS_TYPE values, independent of scheduling.
_KINDS = {2: "removable", 4: "network", 5: "optical", 6: "RAM disk"}
_CONNECTIONS = {
    topology.BUS_TYPE_USB: "USB", 10: "SAS", 11: "SATA",
    14: "virtual", 15: "virtual", 17: "NVMe",
}


@dataclass(frozen=True, slots=True)
class VolumeOverview:
    label: str | None
    filesystem: str | None
    medium: str | None
    connection: str | None
    free: int | None
    total: int | None
    state: str
    volume_id: VolumeId | None = None


def volume_roots() -> tuple[str, ...]:
    return topology.logical_drive_roots()


def read_volume(root: str) -> VolumeOverview:
    """Read one listed letter, retaining any known properties on partial failure."""
    info = topology.drive_info(root)
    medium = _KINDS.get(info.drive_type)
    connection = None
    if info.drive_type in (2, 3, 5):
        try:
            disks = topology.disk_facts(topology.volume_name(root))
        except (OSError, ValueError):
            disks = ()
        if len(disks) == 1:
            disk = disks[0]
            connection = _CONNECTIONS.get(disk.bus_type)
            if medium is None and disk.incurs_seek_penalty is not None:
                medium = "HDD" if disk.incurs_seek_penalty else "SSD"
    state = "ready"
    if info.not_ready:
        state = "no-disc" if info.drive_type in (2, 5) else "not-ready"
    return VolumeOverview(
        info.label, info.filesystem, medium, connection, info.free, info.total, state, info.volume_id,
    )
