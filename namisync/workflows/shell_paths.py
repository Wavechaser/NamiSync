"""Check one recorded Windows path for an explicit shell handoff."""

from dataclasses import dataclass
from pathlib import Path

from namisync.core.disk_topology import logical_drive_roots, volume_name
from namisync.core.models import VolumeId
from namisync.core.pathing import join_under_root, lexical_absolute_path, validate_relative_path
from namisync.core.root_authority import RootAuthority, admit_existing_relative_chain, admit_root, observe_native_volume


@dataclass(frozen=True, slots=True)
class ShellPath:
    text: str
    volume: VolumeId | None
    mount: str | None = None

    @classmethod
    def scanned(cls, root, volume, evidence):
        if evidence is None or evidence.clone_ambiguous:
            return cls(root.path, None)
        return cls(root.path, volume, evidence.device_id)

    @classmethod
    def local_folder(cls, folder: Path) -> "ShellPath":
        try:
            info = observe_native_volume(folder)
            return cls(str(folder), info.volume_id, info.evidence.device_id)
        except (OSError, ValueError):
            return cls(str(folder), None)

    def child(self, relative: str) -> "ShellPath":
        if not relative:
            return self
        name = validate_relative_path(relative)
        return ShellPath(str(Path(self.text) / name), self.volume, self.mount)

    def check(self) -> tuple[str, str | None]:
        """Return the available action target. Copy always uses the original text."""
        if self.volume is None:
            return "unknown", None
        try:
            recorded = Path(self.text)
            anchor = self.mount or recorded.anchor
            if anchor:
                relative = Path(lexical_absolute_path(self.text)).relative_to(lexical_absolute_path(anchor))
            else:
                relative = recorded
            name = "" if relative == Path(".") else validate_relative_path(str(relative))
            authority = _local_mount(anchor, self.volume) if anchor else None
            if authority is None:
                matches = [root for drive in logical_drive_roots()
                           if (root := _local_mount(drive, self.volume)) is not None]
                if not matches:
                    return "offline", None
                if len(matches) != 1:
                    return "unknown", None
                authority = matches[0]
            if not name:
                return "present", authority.logical_root
            path = join_under_root(authority.logical_root, name)
            if not admit_existing_relative_chain(authority, name):
                if admit_existing_relative_chain(authority, name, include_leaf=False):
                    return "parent", str(Path(path).parent)
                return "missing", None
            return "present", path
        except (ValueError, OSError):
            return "unknown", None


def _local_mount(anchor: str, volume: VolumeId) -> RootAuthority | None:
    try:
        # Reject mapped and substituted letters before touching the drive.
        volume_name(Path(anchor).anchor)
        authority = RootAuthority(anchor, anchor, volume)
        admit_root(authority)
        return authority
    except (ValueError, OSError):
        return None
