"""Browse maps metadata independently of admission and scheduling."""

import pytest

from namisync.core import disk_topology as topology
from namisync.core.disk_topology import DiskFact, DriveInfo
from namisync.workflows import read_volume, volume_roots


@pytest.mark.parametrize("kind,medium,state", [
    (2, "removable", "no-disc"), (3, None, "not-ready"),
    (5, "optical", "no-disc"), (6, "RAM disk", "ready"), (4, "network", "ready"),
])
def test_drive_classes_and_unavailable_media(monkeypatch, kind, medium, state):
    monkeypatch.setattr(topology, "logical_drive_roots", lambda: ("K:\\",))
    monkeypatch.setattr(topology, "drive_info", lambda _: DriveInfo(kind, None, None, None, None, kind in (2, 3, 5)))

    def unavailable(root):
        assert kind in (2, 3, 5)
        raise OSError("no topology")

    monkeypatch.setattr(topology, "volume_name", unavailable)
    drive = read_volume(*volume_roots())
    assert (drive.medium, drive.state, drive.connection) == (medium, state, None)


@pytest.mark.parametrize("disks,medium,connection", [
    ([DiskFact(1, 7, None)], None, "USB"),
    ([DiskFact(1, 7, False)], "SSD", "USB"),
    ([DiskFact(1, None, True)], "HDD", None),
    ([DiskFact(1, 11, True), DiskFact(2, 11, True)], None, None),
    ([DiskFact(1, 17, False)], "SSD", "NVMe"),
])
def test_only_single_disk_properties_identify_the_medium_and_bus(monkeypatch, disks, medium, connection):
    monkeypatch.setattr(topology, "drive_info", lambda _: DriveInfo(3, "Files", "NTFS", 1, 10, False))
    monkeypatch.setattr(topology, "volume_name", lambda _: "volume")
    monkeypatch.setattr(topology, "disk_facts", lambda _: tuple(disks))
    drive = read_volume("C:\\")
    assert (drive.medium, drive.connection) == (medium, connection)
    assert (drive.label, drive.filesystem, drive.free, drive.total) == ("Files", "NTFS", 1, 10)
