"""Location inventory and standalone integrity workflow coordination."""

from __future__ import annotations

import os
import re
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING, Callable, Iterator, Mapping, Protocol

from namisync.workflows.recall import RecallSummary, scan_recall_summary

from namisync.core.clock import Clock
from namisync.core.disk_topology import MAX_LOGICAL_DRIVE_ROOTS, logical_drive_roots
from namisync.core.exception_graph import (
    retire_exception_graph,
    retired_failure_detail,
)
from namisync.core.events import PhaseChanged
from namisync.core.evidence import RecordingStatus, snapshot_attestation
from namisync.core.execution import (
    TaskRecordingIssue,
    TaskRecordingIssueReason,
    bounded_recording_detail,
)
from namisync.core.integrity import (
    INTEGRITY_CANDIDATE_ROW_LIMIT,
    IntegrityCandidateLimitError,
    IntegrityCandidateLimitExceeded,
    IntegrityMode,
    IntegrityOutcome,
    IntegrityResult,
    IntegrityRunResult,
    IntegritySelection,
    IntegritySelectionItemFact,
    IntegritySelectionItem,
    InventoryState,
    RecordDisposition,
    VerificationInvalidation,
    VerifierContext,
    bind_verifier_context,
    revalidate_integrity_selection_authority,
    snapshot_integrity_selection_authority,
    snapshot_integrity_outcome,
    validate_integrity_run_result,
)
from namisync.core.models import (
    CapabilityProfile,
    IgnoreSet,
    Root,
    ScanResult,
    ScanScope,
    ScanScopeKind,
    ScanWarning,
    ScanWarningCode,
    SCAN_SCOPE_ENTRY_LIMIT,
    VolumeEvidence,
    VolumeId,
    snapshot_file_stat,
    snapshot_ignore_set,
)
from namisync.core.pathing import (
    PathValidationError,
    fold_validated_path,
    lexical_absolute_path,
    lexical_path_chain,
    logical_error_text,
    normalize_relative_path,
    validate_relative_path,
)
from namisync.core.recording import (
    HostCommand,
    InventoryCommand,
    InventoryVisibilityAction,
    InventoryVisibilityCommand,
    LocationCommand,
    VolumeCommand,
)
from namisync.core.root_authority import (
    RootAuthority,
    RootAuthorityError,
    RootAuthorityIssue,
    admit_root_chain,
    current_volume_anchor,
)
from namisync.core.review import (
    MAX_PLAN_REVIEW_ROWS,
    ReviewFactLimitExceeded,
    ReviewLimitAxis,
    ReviewPopulation,
    ReviewTreeKind,
    ScanPopulationAdmission,
    adopt_scan_result,
    exceeds_population_wall,
    snapshot_review_fact_limit,
)
from namisync.core.scalars import (
    MAX_DIAGNOSTIC_UTF8_BYTES,
    MAX_REQUEST_ID_UTF8_BYTES,
    MAX_SIGNED_64,
    bounded_utf8_text,
    checked_add_signed_64,
    require_safe_int,
    require_signed_64,
    require_utf16_path,
    require_utf8_text,
    scalar_64_from_text,
)
from namisync.core.session import (
    Canceled,
    Disposition,
    FailureDetail,
    OperationResult,
    PauseRequested,
    RunContext,
    SessionState,
)
from namisync.db.recorder import LedgerRecorder
from namisync.db.contracts import DatabaseConnectionOwner
from namisync.db.repositories import (
    InventoryPresence,
    InventorySnapshot,
    LedgerRepository,
    LocationSnapshot,
    RecentSyncActivitySnapshot,
)
from namisync.modules.scanner import (
    NativeScannerBackend,
    VolumeSnapshot,
    validate_volume_snapshot,
)

if TYPE_CHECKING:
    from namisync.workflows.models import MissingVisibilityCounts

_MAX_PERSISTED_MOUNT_HINTS = 1
# A production binding is formed from the logical-drive enumeration plus at
# most one persisted folder-mounted-volume hint. A later resolution may replay
# every admitted binding candidate as a hint and enumerate the drives again.
# These limits describe this resolver's source graph, not all Windows mounts.
MAX_MOUNT_CANDIDATES = (
    MAX_LOGICAL_DRIVE_ROOTS + _MAX_PERSISTED_MOUNT_HINTS
)
MAX_VOLUME_RESOLUTION_CANDIDATES = (
    MAX_MOUNT_CANDIDATES + MAX_LOGICAL_DRIVE_ROOTS
)

_INTEGRITY_ITEM_ID_UTF8_LIMIT = 2 * len(str(MAX_SIGNED_64)) + 1


class LocationCandidateKind(StrEnum):
    LITERAL_PATH = "literal_path"
    REMEMBERED_LOCATION = "remembered_location"


class LocationCandidateState(StrEnum):
    RESOLVED = "resolved"
    INVALID_PATH = "invalid_path"
    MISSING = "missing"
    NOT_DIRECTORY = "not_directory"
    REPARSE = "reparse"
    PLACEHOLDER = "placeholder"
    REMOTE = "remote"
    UNSUPPORTED_VOLUME = "unsupported_volume"
    OFFLINE = "offline"
    AMBIGUOUS = "ambiguous"
    UNAVAILABLE = "unavailable"
    CHANGED = "changed"


@dataclass(frozen=True, slots=True)
class LocationCandidate:
    """One folder to admit: a literal path, or a ledger location's id.

    An id names a folder only in the ledger instance it was read from, so a
    remembered candidate carries that instance in ``ledger_instance`` and is
    admitted by no other (``RememberedLocationReplaced``). None is for an id
    that was not read from a ledger here. Scan requests bind even a typed id
    to the current instance before looking it up.

    A desktop choice of a literal path keeps the volume and relative path
    it resolved to. These constrain the next admission without authorizing it.
    """

    kind: LocationCandidateKind
    path: str | None = None
    location_id: int | None = None
    selected_mount: str | None = None
    ledger_instance: str | None = None
    expected_location: tuple[VolumeId, str] | None = None

    def __post_init__(self) -> None:
        if type(self.kind) is not LocationCandidateKind:
            raise TypeError("location candidate kind has the wrong type")
        if self.selected_mount is not None:
            require_utf16_path(self.selected_mount, "selected volume mount")
            if not self.selected_mount:
                raise ValueError("selected volume mount is required when present")
        if self.kind is LocationCandidateKind.LITERAL_PATH:
            require_utf16_path(self.path, "location candidate path")
            if not self.path:
                raise ValueError("location candidate path is required")
            if self.location_id is not None:
                raise ValueError("literal location candidate cannot contain an id")
            if self.ledger_instance is not None:
                raise ValueError("literal location candidate cannot name a ledger")
            if self.expected_location is not None:
                if type(self.expected_location) is not tuple or len(self.expected_location) != 2:
                    raise TypeError("expected location must name a volume and relative path")
                volume, relative = self.expected_location
                if type(volume) is not VolumeId or validate_relative_path(relative, allow_root=True) != relative:
                    raise ValueError("invalid expected location")
            return
        if self.expected_location is not None:
            raise ValueError("remembered location candidate cannot contain a literal choice")
        if self.path is not None:
            raise ValueError("remembered location candidate cannot contain a path")
        require_safe_int(self.location_id, "remembered location id")
        if self.location_id < 1:  # type: ignore[operator]
            raise ValueError("remembered location id must be positive")
        if self.ledger_instance is not None:
            _require_ledger_instance(self.ledger_instance)

    @classmethod
    def literal(
        cls, path: str, *, selected_mount: str | None = None
    ) -> LocationCandidate:
        return cls(LocationCandidateKind.LITERAL_PATH, path, None, selected_mount)

    @classmethod
    def remembered(
        cls,
        location_id: int,
        *,
        selected_mount: str | None = None,
        ledger_instance: str | None = None,
    ) -> LocationCandidate:
        return cls(
            LocationCandidateKind.REMEMBERED_LOCATION,
            None,
            location_id,
            selected_mount,
            ledger_instance,
        )


@dataclass(frozen=True, slots=True)
class LocationCandidateResult:
    candidate: LocationCandidate
    state: LocationCandidateState
    binding: LocationBinding | None = None
    root_path: str | None = None
    candidates: tuple[str, ...] = ()
    detail: str | None = None
    resolution: VolumeResolution | None = None

    def __post_init__(self) -> None:
        if type(self.candidate) is not LocationCandidate:
            raise TypeError("location candidate result has an invalid candidate")
        if type(self.state) is not LocationCandidateState:
            raise TypeError("location candidate result has an invalid state")
        if self.binding is not None:
            _require_location_binding_fields(self.binding)
        if self.root_path is not None:
            require_utf16_path(self.root_path, "admitted location root")
        if type(self.candidates) is not tuple:
            raise TypeError("location candidate mounts must be a tuple")
        for candidate in self.candidates:
            require_utf16_path(candidate, "location candidate mount")
        if self.detail is not None and bounded_utf8_text(
            self.detail,
            "location candidate detail",
            maximum_bytes=MAX_DIAGNOSTIC_UTF8_BYTES,
        ) is None:
            object.__setattr__(self, "detail", None)
        if self.state is LocationCandidateState.RESOLVED:
            if self.binding is None or self.root_path is None:
                raise ValueError("resolved location candidate lacks its binding")
        elif self.binding is not None and self.resolution is None:
            raise ValueError("refused location binding lacks resolution evidence")


@dataclass(frozen=True, slots=True)
class RememberedLocation:
    location_id: int
    volume_id: VolumeId
    volume_relative_path: str
    mount_hint: str | None
    last_used_at: datetime

    def __post_init__(self) -> None:
        require_safe_int(self.location_id, "remembered location id")
        if self.location_id < 1:
            raise ValueError("remembered location id must be positive")
        if type(self.volume_id) is not VolumeId:
            raise TypeError("remembered location volume has the wrong type")
        VolumeId(self.volume_id.serial, self.volume_id.fs_type)
        relative = validate_relative_path(
            self.volume_relative_path,
            allow_root=True,
        )
        if relative != self.volume_relative_path:
            raise ValueError("remembered location relative path is not canonical")
        if self.mount_hint is not None:
            require_utf16_path(self.mount_hint, "remembered location mount hint")
        _require_utc(self.last_used_at, "remembered location use time")


@dataclass(frozen=True, slots=True)
class RememberedPair:
    mapping_id: int
    source: RememberedLocation
    target: RememberedLocation
    last_used_at: datetime

    def __post_init__(self) -> None:
        require_safe_int(self.mapping_id, "remembered mapping id")
        if self.mapping_id < 1:
            raise ValueError("remembered mapping id must be positive")
        if type(self.source) is not RememberedLocation:
            raise TypeError("remembered pair source has the wrong type")
        if type(self.target) is not RememberedLocation:
            raise TypeError("remembered pair target has the wrong type")
        if self.source.location_id == self.target.location_id:
            raise ValueError("remembered pair locations must be distinct")
        _require_utc(self.last_used_at, "remembered pair use time")


@dataclass(frozen=True, slots=True)
class RememberedLocations:
    """Recent folders and pairs, and the ledger instance their ids belong to."""

    sources: tuple[RememberedLocation, ...]
    targets: tuple[RememberedLocation, ...]
    pairs: tuple[RememberedPair, ...]
    ledger_instance: str

    def __post_init__(self) -> None:
        _require_ledger_instance(self.ledger_instance)
        for field_name, values, expected in (
            ("sources", self.sources, RememberedLocation),
            ("targets", self.targets, RememberedLocation),
            ("pairs", self.pairs, RememberedPair),
        ):
            if type(values) is not tuple:
                raise TypeError(f"remembered {field_name} must be a tuple")
            if len(values) > 5:
                raise ValueError(f"remembered {field_name} exceed the five-entry limit")
            if any(type(value) is not expected for value in values):
                raise TypeError(f"remembered {field_name} contain an invalid value")


class VolumeResolutionState(StrEnum):
    RESOLVED = "resolved"
    OFFLINE = "offline"
    AMBIGUOUS = "ambiguous"
    ROOT_MISSING = "root_missing"
    ROOT_UNAVAILABLE = "root_unavailable"


@dataclass(frozen=True, slots=True)
class MountedVolume:
    mount_path: str
    evidence: VolumeEvidence

    def __post_init__(self) -> None:
        _require_mounted_volume_fields(self)


def _require_mounted_volume_fields(value: MountedVolume) -> None:
    require_utf16_path(value.mount_path, "mounted volume path")
    if not value.mount_path:
        raise ValueError("mounted volume path is required")
    if type(value.evidence) is not VolumeEvidence:
        raise TypeError("mounted volume evidence has the wrong type")
    VolumeEvidence(
        value.evidence.label,
        value.evidence.device_id,
        value.evidence.clone_ambiguous,
    )


class MountedVolumeResolver(Protocol):
    def mounted_volumes(
        self, volume_id: VolumeId, hints: tuple[str, ...] = ()
    ) -> tuple[MountedVolume, ...]: ...

    def probe_root(self, root_path: str) -> None: ...


def _mounted_volume_snapshot(
    resolver: MountedVolumeResolver,
    volume_id: VolumeId,
    hints: tuple[str, ...],
) -> tuple[MountedVolume, ...]:
    value = resolver.mounted_volumes(
        VolumeId(volume_id.serial, volume_id.fs_type),
        hints=hints,
    )
    if type(value) is not tuple:
        raise TypeError("mounted-volume result must be a tuple")
    if len(value) > MAX_VOLUME_RESOLUTION_CANDIDATES:
        raise ValueError("mounted-volume result exceeds the candidate limit")
    keys: set[str] = set()
    mounted: list[MountedVolume] = []
    for item in value:
        if type(item) is not MountedVolume:
            raise TypeError("mounted-volume result contains an invalid value")
        evidence = item.evidence
        if type(evidence) is not VolumeEvidence:
            raise TypeError("mounted volume evidence has the wrong type")
        snapshot = MountedVolume(
            item.mount_path,
            VolumeEvidence(
                evidence.label,
                evidence.device_id,
                evidence.clone_ambiguous,
            ),
        )
        key = _path_key(snapshot.mount_path)
        if key in keys:
            raise ValueError("mounted-volume result contains duplicate paths")
        keys.add(key)
        mounted.append(snapshot)
    del value, keys
    return tuple(mounted)


class VolumeBindingBackend(Protocol):
    def resolve_root(self, path: str) -> str: ...

    def volume_snapshot(self, root: str) -> VolumeSnapshot: ...

@dataclass(frozen=True, slots=True)
class LocationBinding:
    volume_id: VolumeId
    volume_relative_path: str
    selected_mount: str
    expected_mounts: tuple[str, ...]
    explicit_ambiguity_choice: bool
    location_id: int | None = None

    def __post_init__(self) -> None:
        _require_location_binding_fields(self, canonicalize=True)


def _require_location_binding_fields(
    value: LocationBinding,
    *,
    canonicalize: bool = False,
) -> None:
    if type(value.volume_id) is not VolumeId:
        raise TypeError("location binding volume has the wrong type")
    VolumeId(value.volume_id.serial, value.volume_id.fs_type)
    canonical = validate_relative_path(
        value.volume_relative_path, allow_root=True
    )
    if canonical != value.volume_relative_path:
        if canonicalize:
            object.__setattr__(value, "volume_relative_path", canonical)
        else:
            raise ValueError("location binding relative path is not canonical")
    require_utf16_path(value.selected_mount, "selected volume mount")
    if type(value.expected_mounts) is not tuple:
        raise TypeError("location binding mount candidates must be a tuple")
    if not value.selected_mount or not value.expected_mounts:
        raise ValueError("location binding requires a selected mounted volume")
    if len(value.expected_mounts) > MAX_MOUNT_CANDIDATES:
        raise ValueError("location binding exceeds the mount-candidate limit")
    for path in value.expected_mounts:
        require_utf16_path(path, "expected volume mount")
        if not path:
            raise ValueError("expected volume mount is required")
    expected_keys = tuple(_path_key(path) for path in value.expected_mounts)
    if len(expected_keys) != len(set(expected_keys)):
        raise ValueError("location binding mount candidates must be unique")
    if _path_key(value.selected_mount) not in set(expected_keys):
        raise ValueError("selected mount must be one of the expected candidates")
    if type(value.explicit_ambiguity_choice) is not bool:
        raise TypeError("explicit ambiguity choice must be a bool")
    if value.explicit_ambiguity_choice and len(value.expected_mounts) < 2:
        raise ValueError("explicit ambiguity choice requires multiple candidates")
    if value.location_id is not None:
        require_safe_int(value.location_id, "location binding id")
        if value.location_id < 1:
            raise ValueError("location binding id must be positive")


def _snapshot_location_binding(value: object) -> LocationBinding:
    if type(value) is not LocationBinding:
        raise TypeError("volume resolution requires LocationBinding")
    volume_id = value.volume_id
    relative = value.volume_relative_path
    selected_mount = value.selected_mount
    expected_mounts = value.expected_mounts
    explicit_choice = value.explicit_ambiguity_choice
    location_id = value.location_id
    if type(volume_id) is not VolumeId:
        raise TypeError("location binding volume has the wrong type")
    if type(expected_mounts) is not tuple:
        raise TypeError("location binding mount candidates must be a tuple")
    snapshot = LocationBinding(
        VolumeId(volume_id.serial, volume_id.fs_type),
        relative,
        selected_mount,
        expected_mounts,
        explicit_choice,
        location_id,
    )
    if snapshot.volume_relative_path != relative:
        raise ValueError("location binding relative path is not canonical")
    return snapshot


@dataclass(frozen=True, slots=True)
class VolumeResolution:
    state: VolumeResolutionState
    binding: LocationBinding
    root_path: str | None = None
    selected_mount: str | None = None
    evidence: VolumeEvidence | None = None
    candidates: tuple[str, ...] = ()
    detail: str | None = None

    def __post_init__(self) -> None:
        if type(self.state) is not VolumeResolutionState:
            raise TypeError("volume resolution state has the wrong type")
        if type(self.binding) is not LocationBinding:
            raise TypeError("volume resolution binding has the wrong type")
        _require_location_binding_fields(self.binding)
        for field_name, path in (
            ("resolved root path", self.root_path),
            ("resolved selected mount", self.selected_mount),
        ):
            if path is not None:
                require_utf16_path(path, field_name)
                if not path:
                    raise ValueError(f"{field_name} is required when present")
        if self.evidence is not None:
            if type(self.evidence) is not VolumeEvidence:
                raise TypeError("volume resolution evidence has the wrong type")
            VolumeEvidence(
                self.evidence.label,
                self.evidence.device_id,
                self.evidence.clone_ambiguous,
            )
        if type(self.candidates) is not tuple:
            raise TypeError("volume resolution candidates must be a tuple")
        if len(self.candidates) > MAX_VOLUME_RESOLUTION_CANDIDATES:
            raise ValueError("volume resolution exceeds the mount-candidate limit")
        for candidate in self.candidates:
            require_utf16_path(candidate, "volume resolution candidate")
            if not candidate:
                raise ValueError("volume resolution candidate is required")
        candidate_keys = tuple(_path_key(path) for path in self.candidates)
        if len(candidate_keys) != len(set(candidate_keys)):
            raise ValueError("volume resolution candidates must be unique")
        if self.detail is not None:
            if type(self.detail) is not str:
                raise TypeError("volume resolution detail must be text or None")
            if bounded_utf8_text(
                self.detail,
                "volume resolution detail",
                maximum_bytes=MAX_DIAGNOSTIC_UTF8_BYTES,
            ) is None:
                object.__setattr__(self, "detail", None)
        if self.state is VolumeResolutionState.RESOLVED:
            if self.root_path is None or self.selected_mount is None:
                raise ValueError(
                    "resolved volume requires its current root and mount"
                )
            try:
                lexical_path_chain(
                    self.root_path,
                    trusted_anchor=self.selected_mount,
                )
            except PathValidationError as error:
                raise ValueError(
                    "resolved root is outside its current mount"
                ) from error


class VolumeResolutionRequired(ValueError):
    def __init__(self, resolution: VolumeResolution) -> None:
        super().__init__(
            resolution.state
            if resolution.detail is None
            else f"{resolution.state}: {resolution.detail}"
        )
        self.resolution = resolution


class LiteralLocationChanged(LookupError):
    """An admitted literal path now identifies a different folder."""

    def __init__(self, candidate: LocationCandidate) -> None:
        super().__init__("the chosen folder changed")
        self.candidate = candidate


class RememberedLocationReplaced(LookupError):
    """A remembered location's id was read from another ledger than the one open now.

    A ledger restored since may give that id to another folder, so nothing is
    looked up by it. ``ledger_instance`` is the one the candidate carries.
    ``changed`` counts the missing rows a visibility change had settled in that
    ledger when it was replaced; None from every other raiser.
    """

    def __init__(
        self, ledger_instance: str, changed: MissingVisibilityCounts | None = None,
    ) -> None:
        super().__init__(
            "The ledger was replaced (restored or reset) after this folder was "
            "chosen, so nothing was scanned. Choose the folder again."
        )
        self.ledger_instance = ledger_instance
        self.changed = changed


class RememberedLocationGone(ValueError):
    """The ledger holds no location with the id a request names."""


@dataclass(frozen=True, slots=True)
class InventoryRequest:
    request_id: str
    root_path: str | None = None
    location_id: int | None = None
    selected_paths: tuple[str, ...] = ()
    selected_mount: str | None = None
    subtree_roots: tuple[str, ...] = ()
    # The ledger the location id was read from (LocationCandidate.ledger_instance).
    ledger_instance: str | None = None

    def __post_init__(self) -> None:
        _validate_location_request(
            self.request_id, self.root_path, self.location_id, self.ledger_instance
        )
        if self.selected_mount is not None:
            require_utf16_path(self.selected_mount, "selected volume mount")
        scope = ScanScope.scoped(
            selected_paths=self.selected_paths,
            subtree_roots=self.subtree_roots,
        )
        object.__setattr__(self, "selected_paths", scope.selected_paths)
        object.__setattr__(self, "subtree_roots", scope.subtree_roots)


@dataclass(frozen=True, slots=True)
class IntegrityRequest:
    request_id: str
    mode: IntegrityMode
    root_path: str | None = None
    location_id: int | None = None
    selected_paths: tuple[str, ...] = ()
    selected_mount: str | None = None
    stale_before: datetime | None = None
    accept_current_evidence: bool = False
    # The ledger the location id was read from (LocationCandidate.ledger_instance).
    ledger_instance: str | None = None

    def __post_init__(self) -> None:
        _validate_location_request(
            self.request_id, self.root_path, self.location_id, self.ledger_instance
        )
        if type(self.mode) is not IntegrityMode:
            raise TypeError("integrity mode has the wrong type")
        if type(self.accept_current_evidence) is not bool:
            raise TypeError("accept_current_evidence must be a boolean")
        if self.selected_mount is not None:
            require_utf16_path(self.selected_mount, "selected volume mount")
        if type(self.selected_paths) is not tuple:
            raise TypeError("integrity selected_paths must be a tuple")
        scope = ScanScope.scoped(selected_paths=self.selected_paths)
        object.__setattr__(self, "selected_paths", scope.selected_paths)
        if self.mode is IntegrityMode.REBASELINE:
            if not self.selected_paths:
                raise ValueError("rebaseline requires an explicit selected scope")
            if not self.accept_current_evidence:
                raise ValueError("rebaseline requires explicit current-evidence acceptance")
        if self.stale_before is not None:
            _require_utc(self.stale_before, "stale_before")


@dataclass(frozen=True, slots=True)
class InventoryDetails:
    request_id: str
    resolution: VolumeResolution
    location_id: int | None = None
    observed_count: int = 0
    missing_count: int = 0
    complete: bool = False
    selected_paths: tuple[str, ...] = ()
    warnings: tuple[ScanWarning, ...] = ()
    subtree_roots: tuple[str, ...] = ()
    recall: RecallSummary | None = None
    # The ledger the run recorded in, read under its recorder claim: the one
    # ``location_id`` names a folder in. None exactly while ``location_id`` is.
    ledger_instance: str | None = None
    # What ``scan_left_unread`` said of the whole scan result, as ``warnings``
    # leaves some out. A run that recorded no scan read nothing.
    unread: bool = True


@dataclass(frozen=True, slots=True)
class InventoryWorkflowRequest:
    request_id: str
    binding: LocationBinding
    selected_paths: tuple[str, ...] = ()
    subtree_roots: tuple[str, ...] = ()
    # The ledger the bound location id was read from, when its request named one.
    ledger_instance_id: str | None = None

    def __post_init__(self) -> None:
        _require_workflow_request(self.request_id, self.binding)
        if self.ledger_instance_id is not None:
            _require_ledger_instance(self.ledger_instance_id)
        scope = ScanScope.scoped(
            selected_paths=self.selected_paths,
            subtree_roots=self.subtree_roots,
        )
        object.__setattr__(self, "selected_paths", scope.selected_paths)
        object.__setattr__(self, "subtree_roots", scope.subtree_roots)


@dataclass(frozen=True, slots=True)
class IntegrityWorkflowRequest:
    request_id: str
    binding: LocationBinding
    mode: IntegrityMode
    selected_paths: tuple[str, ...] = ()
    stale_before: datetime | None = None
    selection_item_ids: tuple[str, ...] = ()
    completed_bytes: tuple[tuple[str, int], ...] = ()
    processed_bytes: int = 0
    refresh_generation: int = 0
    bytes_total_high_water: int = 0
    recording: RecordingStatus = RecordingStatus.OK
    recording_issues: tuple[TaskRecordingIssue, ...] = ()
    omitted_detail_count: int = 0
    # The first recorder binds the ledger even before candidate selection.
    # Before that, retain the instance that supplied the bound location id.
    ledger_instance_id: str | None = None
    # Original display paths aligned with selection_item_ids. None before
    # selection, () for an empty frozen selection.
    selection_paths: tuple[str, ...] | None = None

    def __post_init__(self) -> None:
        _require_workflow_request(self.request_id, self.binding)
        if type(self.mode) is not IntegrityMode:
            raise TypeError("integrity mode has the wrong type")
        if self.ledger_instance_id is not None:
            _require_ledger_instance(self.ledger_instance_id)
        if type(self.selected_paths) is not tuple:
            raise TypeError("integrity selected_paths must be a tuple")
        if exceeds_population_wall(
            len(self.selected_paths),
            limit=INTEGRITY_CANDIDATE_ROW_LIMIT,
            field_name="integrity selected paths",
        ):
            raise IntegrityCandidateLimitError(
                IntegrityCandidateLimitExceeded.rows()
            )
        if self.selected_paths:
            object.__setattr__(
                self,
                "selected_paths",
                ScanScope.selected(self.selected_paths).selected_paths,
            )
        if self.stale_before is not None:
            _require_utc(self.stale_before, "stale_before")
        if type(self.selection_item_ids) is not tuple:
            raise TypeError("integrity selection_item_ids must be a tuple")
        if exceeds_population_wall(
            len(self.selection_item_ids),
            limit=INTEGRITY_CANDIDATE_ROW_LIMIT,
            field_name="integrity selection item ids",
        ):
            raise IntegrityCandidateLimitError(
                IntegrityCandidateLimitExceeded.rows()
            )
        if type(self.completed_bytes) is not tuple:
            raise TypeError("integrity completed_bytes must be a tuple")
        if len(self.completed_bytes) > len(self.selection_item_ids):
            raise ValueError(
                "completed integrity items must belong to the saved selection"
            )
        selection_positions: dict[str, int] = {}
        location_id = self.binding.location_id
        for index, item_id in enumerate(self.selection_item_ids):
            _require_integrity_item_id(
                item_id,
                "integrity selection item id",
            )
            if item_id in selection_positions:
                raise ValueError("integrity selection item ids must be unique")
            location, _, row = item_id.partition(":")
            current = scalar_64_from_text(location, "integrity location id")
            require_safe_int(current, "integrity location id")
            if not current or not scalar_64_from_text(row, "integrity row id"):
                raise ValueError("integrity selection ids must be positive")
            if location_id is not None and current != location_id:
                raise ValueError("saved selection references another inventory location")
            location_id = current
            selection_positions[item_id] = index
        completed_ids: set[str] = set()
        last_completed_position = -1
        completed_bytes = 0
        for entry in self.completed_bytes:
            if not isinstance(entry, tuple) or len(entry) != 2:
                raise TypeError(
                    "integrity completed_bytes entries must be two-item tuples"
                )
            item_id, size = entry
            _require_integrity_item_id(
                item_id,
                "completed integrity item id",
            )
            if item_id in completed_ids:
                raise ValueError("completed integrity item ids must be unique")
            completed_ids.add(item_id)
            position = selection_positions.get(item_id)
            if position is None:
                raise ValueError(
                    "completed integrity items must belong to the saved selection"
                )
            if position <= last_completed_position:
                raise ValueError(
                    "completed integrity items must follow saved selection order"
                )
            last_completed_position = position
            require_signed_64(size, "completed integrity byte count")
            completed_bytes = checked_add_signed_64(
                completed_bytes,
                size,
                "completed integrity bytes",
            )
        require_signed_64(self.processed_bytes, "integrity processed bytes")
        if self.processed_bytes > 0 and not self.selection_item_ids:
            raise ValueError(
                "integrity progress requires the saved admitted selection"
            )
        if self.processed_bytes < completed_bytes:
            raise ValueError("processed bytes cannot trail completed bytes")
        require_signed_64(
            self.bytes_total_high_water,
            "integrity byte-total high-water",
        )
        if self.bytes_total_high_water < self.processed_bytes:
            raise ValueError(
                "integrity byte-total high-water cannot trail processed bytes"
            )
        if self.bytes_total_high_water > 0 and not self.selection_item_ids:
            raise ValueError(
                "integrity byte-total high-water requires the saved admitted selection"
            )
        if not isinstance(self.recording, RecordingStatus):
            raise TypeError("integrity recording status has the wrong type")
        if not isinstance(self.recording_issues, tuple) or any(
            not isinstance(issue, TaskRecordingIssue)
            for issue in self.recording_issues
        ):
            raise TypeError(
                "integrity recording issues must contain TaskRecordingIssue values"
            )
        issue_reasons = tuple(issue.reason for issue in self.recording_issues)
        if len(issue_reasons) != len(set(issue_reasons)):
            raise ValueError("integrity recording issue reasons must be unique")
        if len(self.recording_issues) > 5:
            raise ValueError("integrity recording issues exceed their bound")
        if self.recording_issues and self.recording is not RecordingStatus.DEGRADED:
            raise ValueError("integrity recording issues require degraded status")
        require_safe_int(
            self.omitted_detail_count,
            "integrity omitted_detail_count",
        )
        require_safe_int(
            self.refresh_generation,
            "inventory refresh generation",
        )
        if self.mode is IntegrityMode.REBASELINE and not self.selected_paths:
            raise ValueError("rebaseline requires an explicit selected scope")
        if self.selection_paths is None:
            if self.selection_item_ids:
                raise ValueError("saved integrity selection requires original paths")
            return
        if type(self.selection_paths) is not tuple:
            raise TypeError("integrity selection_paths must be a tuple")
        if len(self.selection_paths) != len(self.selection_item_ids):
            raise ValueError("saved integrity paths must match the selection")
        if self.ledger_instance_id is None:
            raise ValueError("saved integrity selection requires a ledger instance")
        selected = {normalize_relative_path(path) for path in self.selected_paths}
        seen: set[str] = set()
        for path in self.selection_paths:
            if validate_relative_path(path) != path:
                raise ValueError("saved integrity path must be canonical")
            key = fold_validated_path(path)
            if key in seen or (selected and key not in selected):
                raise ValueError("saved integrity paths must be unique and in scope")
            seen.add(key)


def _require_integrity_item_id(value: object, context: str) -> str:
    return require_utf8_text(
        value,
        context,
        minimum_bytes=1,
        maximum_bytes=_INTEGRITY_ITEM_ID_UTF8_LIMIT,
    )


def _exact_inventory_request(value: object) -> InventoryRequest:
    if type(value) is not InventoryRequest:
        raise TypeError("inventory binding requires InventoryRequest")
    return InventoryRequest(
        request_id=value.request_id,
        root_path=value.root_path,
        location_id=value.location_id,
        selected_paths=value.selected_paths,
        selected_mount=value.selected_mount,
        subtree_roots=value.subtree_roots,
        ledger_instance=value.ledger_instance,
    )


def _exact_integrity_request(value: object) -> IntegrityRequest:
    if type(value) is not IntegrityRequest:
        raise TypeError("integrity binding requires IntegrityRequest")
    return IntegrityRequest(
        request_id=value.request_id,
        mode=value.mode,
        root_path=value.root_path,
        location_id=value.location_id,
        selected_paths=value.selected_paths,
        selected_mount=value.selected_mount,
        stale_before=value.stale_before,
        accept_current_evidence=value.accept_current_evidence,
        ledger_instance=value.ledger_instance,
    )


def _exact_inventory_workflow_request(
    value: object,
) -> InventoryWorkflowRequest:
    if type(value) is not InventoryWorkflowRequest:
        raise TypeError("inventory workflow requires InventoryWorkflowRequest")
    return InventoryWorkflowRequest(
        value.request_id,
        value.binding,
        value.selected_paths,
        value.subtree_roots,
        value.ledger_instance_id,
    )


def _exact_integrity_workflow_request(
    value: object,
) -> IntegrityWorkflowRequest:
    if type(value) is not IntegrityWorkflowRequest:
        raise TypeError("integrity workflow requires IntegrityWorkflowRequest")
    return IntegrityWorkflowRequest(
        request_id=value.request_id,
        binding=value.binding,
        mode=value.mode,
        selected_paths=value.selected_paths,
        stale_before=value.stale_before,
        selection_item_ids=value.selection_item_ids,
        selection_paths=value.selection_paths,
        completed_bytes=value.completed_bytes,
        processed_bytes=value.processed_bytes,
        refresh_generation=value.refresh_generation,
        bytes_total_high_water=value.bytes_total_high_water,
        recording=value.recording,
        recording_issues=value.recording_issues,
        omitted_detail_count=value.omitted_detail_count,
        ledger_instance_id=value.ledger_instance_id,
    )


class IntegrityLedgerChanged(RuntimeError):
    """The ledger was replaced after an integrity run's folder was chosen or while it was paused."""


def _require_integrity_ledger(
    request: IntegrityWorkflowRequest, current: str,
) -> None:
    """Refuse a location id or saved progress that belongs to another ledger instance.

    A request that names no instance has nothing to compare.
    """

    if request.ledger_instance_id in (None, current):
        return
    mode = request.mode.value
    if not request.selection_item_ids:
        raise IntegrityLedgerChanged(
            "The ledger was replaced (restored or reset) after this folder was "
            f"chosen, so this {mode} run checked nothing. Choose the folder again."
        )
    raise IntegrityLedgerChanged(
        f"The ledger was replaced (restored or reset) while this {mode} "
        "run was paused, so it cannot resume: the results it reported before "
        "the pause belong to the replaced ledger, not the current one. Start a "
        f"new {mode} run against the current ledger."
    )


def _ledger_instance(deps: InventoryDependencies) -> str:
    with LedgerRepository(
        deps.ledger_path, database=None if deps.database is None else deps.database(),
    ) as repository:
        return repository.ledger_instance_id()


@dataclass(frozen=True, slots=True)
class _ObservedTaskRecordingIssue:
    issue: TaskRecordingIssue
    omitted_detail_count: int
    failure: FailureDetail


class _InventoryReviewLimitSignal(ValueError):
    """Private exact signal for an unpublished inventory-review limit."""

    def __init__(
        self,
        fact: ReviewFactLimitExceeded,
        *,
        _admission_token: object | None = None,
    ) -> None:
        super().__init__(fact.reason)
        self.fact = fact
        self._admission_token = _admission_token


def _inventory_review_limit_signal(
    population: ReviewPopulation,
    admission_token: object,
) -> _InventoryReviewLimitSignal:
    return _InventoryReviewLimitSignal(
        ReviewFactLimitExceeded(
            "review_fact_limit_exceeded",
            ReviewTreeKind.INVENTORY,
            population,
            ReviewLimitAxis.ROWS,
            MAX_PLAN_REVIEW_ROWS,
            None,
        ),
        _admission_token=admission_token,
    )


class _InventoryScanAdmission:
    """Issue exact inventory review facts for one raw scan population."""

    __slots__ = ("_admission_token",)

    def __init__(self) -> None:
        self._admission_token = object()

    def require_source_rows(self, count: int) -> None:
        if exceeds_population_wall(
            count,
            limit=MAX_PLAN_REVIEW_ROWS,
            field_name="inventory scan domain rows",
        ):
            raise _inventory_review_limit_signal(
                ReviewPopulation.DOMAIN,
                self._admission_token,
            )

    def require_informational_source_rows(self, count: int) -> None:
        if exceeds_population_wall(
            count,
            limit=MAX_PLAN_REVIEW_ROWS,
            field_name="inventory scan informational rows",
        ):
            raise _inventory_review_limit_signal(
                ReviewPopulation.INFORMATIONAL,
                self._admission_token,
            )


class Scanner(Protocol):
    def __call__(
        self,
        root: Root,
        ignores: IgnoreSet,
        context: RunContext,
        scope: ScanScope | None,
        *,
        trusted_anchor: str | None = None,
        population_admission: ScanPopulationAdmission,
    ) -> ScanResult: ...


IntegrityRunner = Callable[
    [IntegritySelection, VerifierContext, LedgerRecorder], IntegrityRunResult
]


@dataclass(frozen=True, slots=True)
class InventoryDependencies:
    ledger_path: Path
    scanner: Scanner
    resolver: MountedVolumeResolver
    clock: Clock
    host_key: str
    host_name: str
    save_details: Callable[[InventoryDetails], None]
    ignores: IgnoreSet = IgnoreSet()
    database: Callable[[], DatabaseConnectionOwner] | None = None


@dataclass(frozen=True, slots=True)
class IntegrityDependencies(InventoryDependencies):
    verifier_context: Callable[[RunContext], VerifierContext] = field(
        default=lambda _context: _missing_verifier_context()
    )
    runners: Mapping[IntegrityMode, IntegrityRunner] = field(default_factory=dict)


class NativeMountedVolumeResolver:
    """Resolve a stable volume identity back to its currently mounted roots."""

    def __init__(self, backend: NativeScannerBackend | None = None) -> None:
        self._backend = backend or NativeScannerBackend()

    def mounted_volumes(
        self, volume_id: VolumeId, hints: tuple[str, ...] = ()
    ) -> tuple[MountedVolume, ...]:
        if type(volume_id) is not VolumeId:
            raise TypeError("mounted-volume lookup requires VolumeId")
        VolumeId(volume_id.serial, volume_id.fs_type)
        if type(hints) is not tuple:
            raise TypeError("mounted-volume hints must be a tuple")
        if len(hints) > MAX_MOUNT_CANDIDATES:
            raise ValueError("mounted-volume hints exceed the candidate limit")
        for hint in hints:
            require_utf16_path(hint, "mounted-volume hint")
        candidates = {*hints, *logical_drive_roots()}
        mounted: dict[str, MountedVolume] = {}
        for path in candidates:
            if not path:
                continue
            try:
                snapshot = self._backend.volume_snapshot(path)
            except (OSError, PermissionError):
                continue
            validate_volume_snapshot(snapshot)
            if snapshot.volume_id != volume_id:
                continue
            mount = snapshot.evidence.device_id or path
            mounted[_path_key(mount)] = MountedVolume(mount, snapshot.evidence)
            if len(mounted) > MAX_VOLUME_RESOLUTION_CANDIDATES:
                raise ValueError("mounted-volume result exceeds the candidate limit")
        return tuple(mounted[key] for key in sorted(mounted))

    def probe_root(self, root_path: str) -> None:
        with self._backend.scandir(root_path):
            return


def _native_location_refusal(path: str) -> LocationCandidateState | None:
    if path.startswith("\\\\"):
        return LocationCandidateState.REMOTE
    if os.name != "nt":
        return None
    import ctypes
    from ctypes import wintypes

    root = Path(path).anchor
    if not root:
        raise OSError("location has no local volume root")
    get_drive_type = ctypes.WinDLL(
        "kernel32", use_last_error=True
    ).GetDriveTypeW
    get_drive_type.argtypes = [wintypes.LPCWSTR]
    get_drive_type.restype = wintypes.UINT
    drive_type = int(get_drive_type(root))
    if drive_type in {0, 1}:
        raise OSError("location volume type is unavailable")
    if drive_type == 4:
        return LocationCandidateState.REMOTE
    if drive_type == 5:
        return LocationCandidateState.UNSUPPORTED_VOLUME
    return None


def _root_issue_state(error: RootAuthorityError) -> LocationCandidateState:
    if error.issue is RootAuthorityIssue.PLACEHOLDER_COMPONENT:
        return LocationCandidateState.PLACEHOLDER
    if error.issue is RootAuthorityIssue.REPARSE_COMPONENT:
        return LocationCandidateState.REPARSE
    if error.issue is RootAuthorityIssue.NON_DIRECTORY_COMPONENT:
        return LocationCandidateState.NOT_DIRECTORY
    if error.issue is RootAuthorityIssue.COMPONENT_UNAVAILABLE and isinstance(
        error.__cause__, FileNotFoundError
    ):
        return LocationCandidateState.MISSING
    if error.issue in {
        RootAuthorityIssue.ANCHOR_CHANGED,
        RootAuthorityIssue.VOLUME_CHANGED,
    }:
        return LocationCandidateState.CHANGED
    return LocationCandidateState.UNAVAILABLE


_REMEMBERED_LOCATION_GONE = "remembered location no longer exists"
_RESOLUTION_CANDIDATE_STATES: Mapping[VolumeResolutionState, LocationCandidateState] = {
    VolumeResolutionState.RESOLVED: LocationCandidateState.RESOLVED,
    VolumeResolutionState.OFFLINE: LocationCandidateState.OFFLINE,
    VolumeResolutionState.AMBIGUOUS: LocationCandidateState.AMBIGUOUS,
    VolumeResolutionState.ROOT_MISSING: LocationCandidateState.MISSING,
    VolumeResolutionState.ROOT_UNAVAILABLE: LocationCandidateState.UNAVAILABLE,
}


def _candidate_resolution_result(
    candidate: LocationCandidate,
    resolution: VolumeResolution,
) -> LocationCandidateResult:
    state = _RESOLUTION_CANDIDATE_STATES[resolution.state]
    return LocationCandidateResult(
        candidate,
        state,
        binding=resolution.binding,
        root_path=resolution.root_path,
        candidates=resolution.candidates,
        detail=resolution.detail,
        resolution=resolution if state is not LocationCandidateState.RESOLVED else None,
    )


def admit_location_candidate(
    candidate: LocationCandidate,
    *,
    ledger_path: Path,
    backend: VolumeBindingBackend,
    resolver: MountedVolumeResolver,
    database: Callable[[], DatabaseConnectionOwner] | None = None,
) -> LocationCandidateResult:
    """Freshly classify and bind one literal or remembered local directory."""

    if type(candidate) is not LocationCandidate:
        raise TypeError("location admission requires LocationCandidate")
    if candidate.kind is LocationCandidateKind.REMEMBERED_LOCATION:
        assert candidate.location_id is not None
        with LedgerRepository(
            ledger_path, database=None if database is None else database(),
        ) as repository:
            try:
                location = repository.get_location(candidate.location_id)
            except KeyError:
                location = None
            # Read after the location: every restore mints an instance and none
            # returns, so this one still being there means it answered above.
            if candidate.ledger_instance not in (None, repository.ledger_instance_id()):
                raise RememberedLocationReplaced(candidate.ledger_instance)
        if location is None:
            return LocationCandidateResult(
                candidate,
                LocationCandidateState.MISSING,
                detail=_REMEMBERED_LOCATION_GONE,
            )
        try:
            binding = _binding_from_location(
                location,
                candidate.selected_mount,
                resolver,
            )
        except VolumeResolutionRequired as error:
            return _candidate_resolution_result(candidate, error.resolution)
        root_path = _join_volume_root(
            binding.selected_mount,
            binding.volume_relative_path,
        )
        return LocationCandidateResult(
            candidate,
            LocationCandidateState.RESOLVED,
            binding=binding,
            root_path=root_path,
            candidates=binding.expected_mounts,
        )

    assert candidate.path is not None
    raw_upper = candidate.path.replace("/", "\\").upper()
    drive, drive_relative = os.path.splitdrive(candidate.path)
    if not os.path.isabs(candidate.path) or (
        os.name == "nt"
        and (not drive or not drive_relative.startswith(("\\", "/")))
    ):
        return LocationCandidateResult(
            candidate,
            LocationCandidateState.INVALID_PATH,
            detail="enter an absolute local directory path",
        )
    if raw_upper.startswith(
        ("\\\\?\\", "\\\\.\\", "\\??\\", "\\\\??\\")
    ):
        return LocationCandidateResult(
            candidate,
            LocationCandidateState.INVALID_PATH,
            detail="location path uses an unsupported device namespace",
        )
    try:
        logical = lexical_absolute_path(candidate.path)
    except PathValidationError as error:
        detail = str(error)
        retire_exception_graph(error)
        return LocationCandidateResult(
            candidate,
            LocationCandidateState.INVALID_PATH,
            detail=detail,
        )
    try:
        native_refusal = _native_location_refusal(logical)
        if native_refusal is not None:
            return LocationCandidateResult(
                candidate,
                native_refusal,
                root_path=logical,
                detail=(
                    "remote locations are not supported"
                    if native_refusal is LocationCandidateState.REMOTE
                    else "this local volume kind is not supported"
                ),
            )
    except OSError as error:
        detail = logical_error_text(error)
        retire_exception_graph(error)
        return LocationCandidateResult(
            candidate,
            LocationCandidateState.UNAVAILABLE,
            root_path=logical,
            detail=detail,
        )
    try:
        admit_root_chain(RootAuthority(logical))
    except RootAuthorityError as error:
        state = _root_issue_state(error)
        detail = str(error)
        retire_exception_graph(error)
        return LocationCandidateResult(
            candidate,
            state,
            root_path=logical,
            detail=detail,
        )
    try:
        snapshot = validate_volume_snapshot(backend.volume_snapshot(logical))
    except (OSError, PermissionError) as error:
        detail = logical_error_text(error)
        retire_exception_graph(error)
        return LocationCandidateResult(
            candidate,
            LocationCandidateState.UNAVAILABLE,
            root_path=logical,
            detail=detail,
        )
    try:
        mount = snapshot.evidence.device_id or current_volume_anchor(logical)
    except (OSError, PathValidationError) as error:
        detail = logical_error_text(error)
        retire_exception_graph(error)
        return LocationCandidateResult(
            candidate,
            LocationCandidateState.UNAVAILABLE,
            root_path=logical,
            detail=detail,
        )
    try:
        relative = _relative_to_mount(logical, mount)
    except ValueError as error:
        detail = str(error)
        retire_exception_graph(error)
        return LocationCandidateResult(
            candidate,
            LocationCandidateState.CHANGED,
            root_path=logical,
            detail=detail,
        )
    if candidate.expected_location is not None:
        volume, path = candidate.expected_location
        if snapshot.volume_id != volume or os.path.normcase(relative) != os.path.normcase(path):
            raise LiteralLocationChanged(candidate)
    try:
        binding = _binding_from_identity(
            snapshot.volume_id,
            relative,
            mount,
            candidate.selected_mount,
            None,
            resolver,
        )
    except VolumeResolutionRequired as error:
        return _candidate_resolution_result(candidate, error.resolution)
    root_path = _join_volume_root(
        binding.selected_mount,
        binding.volume_relative_path,
    )
    return LocationCandidateResult(
        candidate,
        LocationCandidateState.RESOLVED,
        binding=binding,
        root_path=root_path,
        candidates=binding.expected_mounts,
    )


@dataclass(frozen=True, slots=True)
class PresetLocationAdmission:
    """One saved preset location, freshly resolved by its volume identity.

    ``result`` is the fresh literal admission of the location's current root,
    the folder picker's own path, kept only when it ran; a resolved state with
    a result is the only one that may become a folder slot, and then the
    admitted binding names the saved volume and relative path.
    """

    state: LocationCandidateState
    result: LocationCandidateResult | None = None
    candidates: tuple[str, ...] = ()
    detail: str | None = None
    volume_label: str | None = None

    def __post_init__(self) -> None:
        if type(self.state) is not LocationCandidateState:
            raise TypeError("preset location state is invalid")
        # A kept admission is the one this state reports, so an adapter can
        # never take a resolved admission from a changed or refused location.
        if self.result is not None and (
            type(self.result) is not LocationCandidateResult
            or self.result.state is not self.state
        ):
            raise ValueError("preset location admission does not match its state")


def admit_preset_location(
    volume_id: VolumeId,
    relative_path: str,
    *,
    ledger_path: Path,
    backend: VolumeBindingBackend,
    resolver: MountedVolumeResolver,
    database: Callable[[], DatabaseConnectionOwner] | None = None,
    admit: bool = True,
) -> PresetLocationAdmission:
    """Find a saved volume where it is mounted now, then admit that root afresh.

    The volume is found by identity alone (a preset keeps no drive letter), so
    a re-lettered volume resolves at its new mount and an offline or replaced
    one does not resolve. Without ``admit`` only that resolution runs, as a
    remembered location's availability probe does. Otherwise the current root
    is admitted as a literal path, as a picked folder is, and its fresh binding
    must still name the saved volume and relative path: a volume swapped in
    between is ``changed`` and yields no result to make a slot from.
    """

    try:
        binding, label = _binding_and_label_from_identity(
            volume_id, relative_path, None, None, None, resolver,
        )
    except VolumeResolutionRequired as error:
        resolution = error.resolution
        return PresetLocationAdmission(
            _RESOLUTION_CANDIDATE_STATES[resolution.state],
            candidates=resolution.candidates,
            detail=resolution.detail,
            volume_label=resolution.evidence.label if not admit and resolution.evidence else None,
        )
    if not admit:
        return PresetLocationAdmission(
            LocationCandidateState.RESOLVED, candidates=binding.expected_mounts,
            volume_label=label,
        )
    # Exactly the picker's candidate, with no mount choice: the identity check
    # below pins the volume, and a slot made from it must face a later clone
    # as ambiguous, as a picked folder's would.
    result = admit_location_candidate(
        LocationCandidate.literal(
            _join_volume_root(binding.selected_mount, binding.volume_relative_path),
        ),
        ledger_path=ledger_path,
        backend=backend,
        resolver=resolver,
        database=database,
    )
    if result.state is not LocationCandidateState.RESOLVED:
        return PresetLocationAdmission(
            result.state, result, result.candidates, result.detail,
        )
    fresh = result.binding
    assert fresh is not None
    if fresh.volume_id != binding.volume_id or _path_key(
        fresh.volume_relative_path
    ) != _path_key(binding.volume_relative_path):
        return PresetLocationAdmission(
            LocationCandidateState.CHANGED,
            candidates=result.candidates,
            detail="the volume at the saved location changed",
        )
    return PresetLocationAdmission(
        LocationCandidateState.RESOLVED, result, result.candidates,
    )


def remembered_locations(
    snapshot: RecentSyncActivitySnapshot,
) -> RememberedLocations:
    if type(snapshot) is not RecentSyncActivitySnapshot:
        raise TypeError("remembered locations require recent sync activity")

    def location(value) -> RememberedLocation:
        row = value.location
        return RememberedLocation(
            row.location_id,
            VolumeId(row.volume_id.serial, row.volume_id.fs_type),
            row.volume_relative_path,
            row.mount_hint,
            value.started_at,
        )

    sources = tuple(location(value) for value in snapshot.sources)
    targets = tuple(location(value) for value in snapshot.targets)
    pairs = tuple(
        RememberedPair(
            value.mapping_id,
            RememberedLocation(
                value.source.location_id,
                VolumeId(
                    value.source.volume_id.serial,
                    value.source.volume_id.fs_type,
                ),
                value.source.volume_relative_path,
                value.source.mount_hint,
                value.started_at,
            ),
            RememberedLocation(
                value.target.location_id,
                VolumeId(
                    value.target.volume_id.serial,
                    value.target.volume_id.fs_type,
                ),
                value.target.volume_relative_path,
                value.target.mount_hint,
                value.started_at,
            ),
            value.started_at,
        )
        for value in snapshot.pairs
    )
    return RememberedLocations(sources, targets, pairs, snapshot.instance_id)


def validate_location_candidate_pair(
    source: LocationCandidateResult,
    target: LocationCandidateResult,
) -> tuple[LocationCandidateResult, LocationCandidateResult]:
    if type(source) is not LocationCandidateResult or type(target) is not LocationCandidateResult:
        raise TypeError("location pair requires candidate results")
    if (
        source.state is not LocationCandidateState.RESOLVED
        or target.state is not LocationCandidateState.RESOLVED
        or source.root_path is None
        or target.root_path is None
    ):
        raise ValueError("location pair requires two resolved candidates")
    source_key = _path_key(source.root_path)
    target_key = _path_key(target.root_path)
    try:
        common = os.path.normcase(
            os.path.commonpath((source_key, target_key))
        ).rstrip("\\/")
    except ValueError:
        common = None
    if common in {source_key, target_key}:
        raise ValueError("source and target must be distinct, non-nested directories")
    return source, target


def bind_inventory_request(
    request: InventoryRequest,
    *,
    ledger_path: Path,
    backend: VolumeBindingBackend,
    resolver: MountedVolumeResolver,
    database: Callable[[], DatabaseConnectionOwner] | None = None,
) -> InventoryWorkflowRequest:
    request = _exact_inventory_request(request)
    binding, ledger_instance = _bind_request_location(
        request.root_path,
        request.location_id,
        request.selected_mount,
        request.ledger_instance,
        ledger_path=ledger_path,
        backend=backend,
        resolver=resolver,
        database=database,
    )
    return InventoryWorkflowRequest(
        request.request_id,
        binding,
        request.selected_paths,
        request.subtree_roots,
        ledger_instance,
    )


def bind_integrity_request(
    request: IntegrityRequest,
    *,
    ledger_path: Path,
    backend: VolumeBindingBackend,
    resolver: MountedVolumeResolver,
    database: Callable[[], DatabaseConnectionOwner] | None = None,
) -> IntegrityWorkflowRequest:
    request = _exact_integrity_request(request)
    binding, ledger_instance = _bind_request_location(
        request.root_path,
        request.location_id,
        request.selected_mount,
        request.ledger_instance,
        ledger_path=ledger_path,
        backend=backend,
        resolver=resolver,
        database=database,
    )
    return IntegrityWorkflowRequest(
        request.request_id,
        binding,
        request.mode,
        request.selected_paths,
        request.stale_before,
        ledger_instance_id=ledger_instance,
    )


def resolve_binding(
    binding: LocationBinding, resolver: MountedVolumeResolver
) -> VolumeResolution:
    binding = _snapshot_location_binding(binding)
    mounted = _mounted_volume_snapshot(
        resolver,
        binding.volume_id,
        binding.expected_mounts,
    )
    candidates = tuple(item.mount_path for item in mounted)
    if not mounted:
        return VolumeResolution(
            VolumeResolutionState.OFFLINE,
            binding,
            candidates=candidates,
            detail="recorded volume is not mounted",
        )
    if binding.explicit_ambiguity_choice:
        expected = {_path_key(path) for path in binding.expected_mounts}
        current = {_path_key(path) for path in candidates}
        choice = next(
            (
                item
                for item in mounted
                if _path_key(item.mount_path) == _path_key(binding.selected_mount)
            ),
            None,
        )
        if current != expected or choice is None:
            return VolumeResolution(
                VolumeResolutionState.AMBIGUOUS,
                binding,
                candidates=candidates,
                detail="duplicate volume identity requires a fresh explicit choice",
            )
        selected = choice
    elif len(mounted) > 1:
        return VolumeResolution(
            VolumeResolutionState.AMBIGUOUS,
            binding,
            candidates=candidates,
            detail="duplicate volume identity requires a fresh explicit choice",
        )
    else:
        selected = mounted[0]
    root_path = _join_volume_root(
        selected.mount_path, binding.volume_relative_path
    )
    try:
        admit_root_chain(
            RootAuthority(root_path, selected.mount_path),
            anchor_probe=lambda _path: selected.mount_path,
        )
    except PathValidationError as error:
        return VolumeResolution(
            VolumeResolutionState.ROOT_UNAVAILABLE,
            binding,
            root_path=root_path,
            evidence=selected.evidence,
            candidates=candidates,
            detail=logical_error_text(error),
        )
    except RootAuthorityError as error:
        cause = error.__cause__
        missing = (
            error.issue is RootAuthorityIssue.NON_DIRECTORY_COMPONENT
            or (
                error.issue is RootAuthorityIssue.COMPONENT_UNAVAILABLE
                and isinstance(cause, FileNotFoundError)
            )
        )
        reparse = error.issue in {
            RootAuthorityIssue.PLACEHOLDER_COMPONENT,
            RootAuthorityIssue.REPARSE_COMPONENT,
        }
        detail_source = cause if isinstance(cause, OSError) else error
        return VolumeResolution(
            (
                VolumeResolutionState.ROOT_MISSING
                if missing
                else VolumeResolutionState.ROOT_UNAVAILABLE
            ),
            binding,
            root_path=root_path,
            evidence=selected.evidence,
            candidates=candidates,
            detail=(
                "configured root no longer exists"
                if isinstance(cause, FileNotFoundError)
                else (
                    "configured root chain is not a directory"
                    if missing
                    else (
                        "configured root chain contains a reparse point"
                        if reparse
                        else logical_error_text(detail_source)
                    )
                )
            ),
        )
    try:
        resolver.probe_root(root_path)
    except (OSError, PermissionError) as error:
        return VolumeResolution(
            VolumeResolutionState.ROOT_UNAVAILABLE,
            binding,
            root_path=root_path,
            evidence=selected.evidence,
            candidates=candidates,
            detail=logical_error_text(error),
        )
    current_mounted = _mounted_volume_snapshot(
        resolver,
        binding.volume_id,
        binding.expected_mounts,
    )
    if len(current_mounted) != len(mounted) or any(
        item not in current_mounted for item in mounted
    ):
        return VolumeResolution(
            VolumeResolutionState.ROOT_UNAVAILABLE,
            binding,
            root_path=root_path,
            candidates=tuple(item.mount_path for item in current_mounted),
            detail="mounted volume set changed during root admission; retry",
        )
    return VolumeResolution(
        VolumeResolutionState.RESOLVED,
        binding,
        root_path=root_path,
        selected_mount=selected.mount_path,
        evidence=selected.evidence,
        candidates=candidates,
    )


def run_inventory(
    request: InventoryWorkflowRequest,
    ctx: RunContext,
    deps: InventoryDependencies,
) -> OperationResult:
    request = _exact_inventory_workflow_request(request)
    resolution = resolve_binding(request.binding, deps.resolver)
    if resolution.state != VolumeResolutionState.RESOLVED:
        deps.save_details(
            InventoryDetails(
                request.request_id,
                resolution,
                selected_paths=request.selected_paths,
                subtree_roots=request.subtree_roots,
            )
        )
        return _refused_resolution(resolution)
    if (
        resolution.root_path is None
        or resolution.selected_mount is None
        or resolution.evidence is None
    ):
        raise RuntimeError("resolved inventory root lacks volume evidence")
    root = resolution.root_path
    scope_token = request.request_id
    population_admission = _InventoryScanAdmission()
    review_limit_fact: ReviewFactLimitExceeded | None = None
    invalid_review_limit = False
    unadmitted_review_limit = False
    try:
        with LedgerRecorder(
            deps.ledger_path, clock=deps.clock, managed_roots=(root,),
            database=None if deps.database is None else deps.database(),
        ) as recorder:
            # The recorder's shared claim keeps this the ledger until it closes.
            ledger_instance = _ledger_instance(deps)
            if request.ledger_instance_id not in (None, ledger_instance):
                raise RememberedLocationReplaced(request.ledger_instance_id)
            command = _register_and_scan(
                scope_token,
                resolution.binding,
                resolution,
                request.selected_paths,
                request.subtree_roots,
                ctx,
                deps,
                recorder,
                population_admission,
            )
            recorded = recorder.record_inventory(command)
            location_id, scan = command.location_id, command.scan
    except _InventoryReviewLimitSignal as error:
        signal_token: object | None = None
        try:
            if type(error) is not _InventoryReviewLimitSignal:
                raise TypeError("inventory review limit signal must be exact")
            review_limit_fact = snapshot_review_fact_limit(error.fact)
            if (
                review_limit_fact.tree_kind is not ReviewTreeKind.INVENTORY
                or review_limit_fact.axis is not ReviewLimitAxis.ROWS
            ):
                raise ValueError("inventory review limit fact has the wrong scope")
            signal_token = error._admission_token
        except (AttributeError, TypeError, ValueError) as fact_error:
            retire_exception_graph(fact_error)
            invalid_review_limit = True
        if (
            not invalid_review_limit
            and signal_token is not population_admission._admission_token
        ):
            unadmitted_review_limit = True
        retire_exception_graph(error)

    if invalid_review_limit:
        raise RuntimeError(
            "inventory review limit failure is invalid"
        ) from None
    if unadmitted_review_limit:
        raise RuntimeError(
            "unadmitted collaborator raised an inventory review fact limit"
        ) from None
    if review_limit_fact is not None:
        return OperationResult(
            SessionState.REFUSED,
            disposition=Disposition.UNRUN,
            review_fact_limit=review_limit_fact,
        )
    deps.save_details(
        InventoryDetails(
            request.request_id,
            resolution,
            location_id,
            recorded.observed_count,
            recorded.missing_count,
            scan.complete,
            request.selected_paths,
            _inventory_publication_warnings(scan, location_id, scope_token, deps),
            request.subtree_roots,
            recall=scan_recall_summary(scan),
            ledger_instance=ledger_instance,
            unread=scan_left_unread(scan, at_volume_root=not resolution.binding.volume_relative_path),
        )
    )
    return OperationResult(SessionState.COMPLETED)


def run_integrity(
    request: IntegrityWorkflowRequest,
    ctx: RunContext,
    deps: IntegrityDependencies,
    *,
    selection_sink: Callable[[IntegritySelection], None] | None = None,
    recording_sink: (
        Callable[
            [RecordingStatus, tuple[TaskRecordingIssue, ...], int],
            None,
        ]
        | None
    ) = None,
    ledger_instance_sink: Callable[[str], None] | None = None,
) -> OperationResult:
    request = _exact_integrity_workflow_request(request)
    try:
        resolution = resolve_binding(request.binding, deps.resolver)
        if resolution.state != VolumeResolutionState.RESOLVED:
            deps.save_details(
                InventoryDetails(
                    request.request_id,
                    resolution,
                    selected_paths=request.selected_paths,
                )
            )
            refused = _refused_resolution(resolution)
            if request.refresh_generation > 0:
                assert refused.error is not None
                return _integrity_request_terminal_result(
                    request,
                    SessionState.FAILED,
                    recording=request.recording,
                    items=(),
                    error=refused.error,
                )
            return refused
        if resolution.root_path is None or resolution.selected_mount is None:
            raise RuntimeError("resolved integrity root lacks its current mount")
    except PauseRequested:
        raise
    except Canceled:
        return _integrity_request_terminal_result(
            request,
            SessionState.CANCELED,
            recording=request.recording,
            items=(),
            canceled=True,
        )
    except Exception as error:
        return _integrity_request_terminal_result(
            request,
            SessionState.FAILED,
            recording=request.recording,
            items=(),
            error=retired_failure_detail(error),
        )
    root = resolution.root_path
    scope_token = f"{request.request_id}:refresh:{request.refresh_generation}"
    selection: IntegritySelection | None = None
    observed_outcomes: list[IntegrityOutcome] = []
    observed_recording = request.recording
    recorder_observation: list[_ObservedTaskRecordingIssue | None] = [None]
    try:
        with _integrity_recorder(
            deps,
            root,
            recorder_observation=recorder_observation,
            request=request,
        ) as (recorder, ledger_instance):
            if ledger_instance_sink is not None:
                ledger_instance_sink(ledger_instance)
            command = _register_and_scan(
                scope_token,
                resolution.binding,
                resolution,
                request.selected_paths,
                (),
                ctx,
                deps,
                recorder,
                _InventoryScanAdmission(),
            )
            recorded = recorder.record_inventory(command)
            location_id, scan = command.location_id, command.scan
            deps.save_details(
                InventoryDetails(
                    request.request_id,
                    resolution,
                    location_id,
                    recorded.observed_count,
                    recorded.missing_count,
                    scan.complete,
                    request.selected_paths,
                    _inventory_publication_warnings(scan, location_id, scope_token, deps),
                    recall=scan_recall_summary(scan),
                    ledger_instance=ledger_instance,
                    unread=scan_left_unread(scan, at_volume_root=not resolution.binding.volume_relative_path),
                )
            )
            if not scan.complete and not (
                request.selected_paths
                and _subject_local_incompleteness(scan)
            ):
                error = FailureDetail(
                    "InventoryScopeIncomplete",
                    "inventory refresh was not authoritative",
                )
                if request.refresh_generation > 0:
                    return _integrity_request_terminal_result(
                        request,
                        SessionState.FAILED,
                        recording=observed_recording,
                        items=(),
                        error=error,
                    )
                return OperationResult(SessionState.FAILED, error=error)
            with LedgerRepository(
                deps.ledger_path, database=None if deps.database is None else deps.database(),
            ) as repository:
                rows = _integrity_rows(
                    repository,
                    location_id,
                    request.mode,
                    request.selected_paths,
                    request.stale_before,
                    request.selection_item_ids if request.selection_paths is not None else None,
                    frozenset(item_id for item_id, _ in request.completed_bytes),
                )
            del repository
            _require_integrity_candidate_rows(rows)
            selection = _integrity_selection(request, rows, root, scope_token)
            del rows
            selection_authority = snapshot_integrity_selection_authority(
                selection
            )
            if selection_sink is not None:
                try:
                    selection_sink(selection)
                except Exception:
                    revalidate_integrity_selection_authority(
                        selection,
                        selection_authority,
                        allow_progress=False,
                    )
                    raise
                revalidate_integrity_selection_authority(
                    selection,
                    selection_authority,
                    allow_progress=False,
                )
            initial_completed_ids = frozenset(
                item_id
                for item_id, _completed_bytes in selection_authority.completed_bytes
            )
            observed_ids = set(initial_completed_ids)
            pending_by_id = {
                item.item_id: item
                for item in selection_authority.items
                if item.item_id not in observed_ids
            }
            fixed_selection = selection
            fixed_items = selection.items
            fixed_completion_map = selection._completed_bytes
            confirmed_completion_by_id = dict(
                selection_authority.completed_bytes
            )
            confirmed_completion_count = len(confirmed_completion_by_id)
            confirmed_completed_bytes = 0
            for completed_bytes in confirmed_completion_by_id.values():
                confirmed_completed_bytes = checked_add_signed_64(
                    confirmed_completed_bytes,
                    completed_bytes,
                    "completed integrity bytes",
                )
            confirmed_processed_bytes = selection_authority.processed_bytes
            confirmed_bytes_total = selection_authority.bytes_total_high_water
            pending_completion_id: str | None = None
            full_reconciliation_attempted = False
            full_reconciliation_error: BaseException | None = None

            def reconcile_verification_edge(
                *,
                allow_pending: bool,
                allow_progress: bool,
            ) -> None:
                nonlocal confirmed_completion_count
                nonlocal confirmed_completed_bytes
                nonlocal confirmed_processed_bytes
                nonlocal confirmed_bytes_total
                nonlocal pending_completion_id
                if (
                    selection is not fixed_selection
                    or selection.items is not fixed_items
                ):
                    raise ValueError(
                        "integrity selection items changed during collaboration"
                    )
                completed = selection._completed_bytes
                processed_bytes = selection._processed_bytes
                bytes_total = selection._bytes_total_high_water
                if type(completed) is not dict:
                    raise TypeError(
                        "integrity completion state must be an exact dict"
                    )
                if completed is not fixed_completion_map:
                    raise ValueError(
                        "integrity completion state changed during collaboration"
                    )
                if type(processed_bytes) is not int:
                    raise TypeError(
                        "integrity processed bytes have the wrong type"
                    )
                if type(bytes_total) is not int:
                    raise TypeError("integrity byte total has the wrong type")
                require_signed_64(processed_bytes, "integrity processed bytes")
                require_signed_64(bytes_total, "integrity byte-total high-water")

                pending_item_id = pending_completion_id
                if pending_item_id is None:
                    if len(completed) != confirmed_completion_count:
                        raise ValueError(
                            "integrity runner completion must match its "
                            "emitted outcomes"
                        )
                elif len(completed) == confirmed_completion_count:
                    if not allow_pending or pending_item_id in completed:
                        raise ValueError(
                            "integrity runner completion must match its "
                            "emitted outcomes"
                        )
                elif (
                    len(completed) == confirmed_completion_count + 1
                    and pending_item_id in completed
                ):
                    completed_bytes = completed[pending_item_id]
                    if type(completed_bytes) is not int:
                        raise TypeError(
                            "integrity completion facts have the wrong type"
                        )
                    require_signed_64(
                        completed_bytes,
                        "completed integrity byte count",
                    )
                    confirmed_completed_bytes = checked_add_signed_64(
                        confirmed_completed_bytes,
                        completed_bytes,
                        "completed integrity bytes",
                    )
                    confirmed_completion_count += 1
                    confirmed_completion_by_id[pending_item_id] = completed_bytes
                    pending_completion_id = None
                else:
                    raise ValueError(
                        "integrity runner completion must match its emitted outcomes"
                    )
                if processed_bytes < confirmed_completed_bytes:
                    raise ValueError(
                        "integrity processed bytes cannot trail completed bytes"
                    )
                if allow_progress:
                    if processed_bytes < confirmed_processed_bytes:
                        raise ValueError("integrity processed bytes regressed")
                    if bytes_total < confirmed_bytes_total:
                        raise ValueError("integrity byte total regressed")
                elif (
                    processed_bytes != confirmed_processed_bytes
                    or bytes_total != confirmed_bytes_total
                ):
                    raise ValueError(
                        "integrity progress changed during callback"
                    )
                if bytes_total < processed_bytes:
                    raise ValueError(
                        "integrity byte-total high-water cannot trail processed bytes"
                    )
                confirmed_processed_bytes = processed_bytes
                confirmed_bytes_total = bytes_total

            def revalidate_runner_authority_once() -> None:
                nonlocal full_reconciliation_attempted
                nonlocal full_reconciliation_error
                if full_reconciliation_attempted:
                    if full_reconciliation_error is not None:
                        raise full_reconciliation_error
                    return
                full_reconciliation_attempted = True
                try:
                    revalidate_integrity_selection_authority(
                        selection,
                        selection_authority,
                        allow_progress=True,
                    )
                except BaseException as error:
                    full_reconciliation_error = error
                    raise

            def reconcile_runner_completion(*, complete: bool) -> None:
                revalidate_runner_authority_once()
                reconcile_verification_edge(
                    allow_pending=False,
                    allow_progress=True,
                )
                if selection._completed_bytes != confirmed_completion_by_id:
                    raise ValueError(
                        "integrity completion changed after reconciliation"
                    )
                _validate_integrity_runner_completion(
                    selection,
                    observed_ids,
                    pending_by_id,
                    complete=complete,
                )

            reconcile_verification_edge(
                allow_pending=False,
                allow_progress=True,
            )
            try:
                ctx.emit(PhaseChanged(request.mode.value))
            finally:
                reconcile_verification_edge(
                    allow_pending=False,
                    allow_progress=False,
                )
            runner = deps.runners.get(request.mode)
            if runner is None:
                raise RuntimeError(
                    f"integrity runner is not configured: {request.mode.value}"
                )

            def observe_verification(body: object) -> None:
                nonlocal observed_recording, pending_completion_id
                if not isinstance(body, IntegrityOutcome):
                    reconcile_verification_edge(
                        allow_pending=False,
                        allow_progress=True,
                    )
                    try:
                        ctx.emit(body)
                    finally:
                        reconcile_verification_edge(
                            allow_pending=False,
                            allow_progress=False,
                        )
                    return
                reconcile_verification_edge(
                    allow_pending=False,
                    allow_progress=True,
                )
                item_id = body.item_id
                if type(item_id) is not str:
                    raise TypeError("integrity outcome item id must be text")
                if item_id in observed_ids:
                    raise ValueError("integrity runner emitted a duplicate outcome")
                candidate = pending_by_id.get(item_id)
                if candidate is None:
                    raise ValueError(
                        "integrity runner emitted an outcome outside its selection"
                    )
                snapshot = snapshot_integrity_outcome(
                    body,
                    item_id=candidate.item_id,
                    row_id=candidate.row_id,
                    location_id=candidate.location_id,
                    path=candidate.display_path,
                    phase=request.mode.value,
                )
                try:
                    ctx.emit(
                        snapshot_integrity_outcome(
                            snapshot,
                            item_id=snapshot.item_id,
                            row_id=snapshot.row_id,
                            location_id=snapshot.location_id,
                            path=snapshot.path,
                            phase=snapshot.phase,
                        )
                    )
                except BaseException:
                    reconcile_verification_edge(
                        allow_pending=False,
                        allow_progress=False,
                    )
                    raise
                observed_outcomes.append(snapshot)
                observed_ids.add(item_id)
                pending_by_id.pop(item_id)
                if snapshot.recording is RecordingStatus.DEGRADED:
                    observed_recording = RecordingStatus.DEGRADED
                # The outer sink has accepted the reliable item.  Keep that
                # prefix even when its callback changed custody state, but do
                # not mistake callback-written completion for module progress.
                reconcile_verification_edge(
                    allow_pending=False,
                    allow_progress=False,
                )
                pending_completion_id = item_id

            pending_control: type[Canceled | PauseRequested] | None = None

            def checkpoint_verification() -> None:
                reconcile_verification_edge(
                    allow_pending=False,
                    allow_progress=True,
                )
                if pending_control is not None:
                    raise pending_control
                try:
                    ctx.checkpoint()
                finally:
                    reconcile_verification_edge(
                        allow_pending=False,
                        allow_progress=False,
                    )

            owned_run = RunContext(
                observe_verification,
                checkpoint_verification,
            )
            reconcile_verification_edge(
                allow_pending=False,
                allow_progress=True,
            )
            try:
                raw_verification_context = deps.verifier_context(owned_run)
            finally:
                reconcile_verification_edge(
                    allow_pending=False,
                    allow_progress=False,
                )
            verification_context = bind_verifier_context(
                raw_verification_context,
                owned_run,
                root_authority=RootAuthority(
                    logical_root=resolution.root_path,
                    reviewed_anchor=resolution.selected_mount,
                    expected_volume_id=resolution.binding.volume_id,
                ),
            )
            del raw_verification_context
            try:
                # Settle unavailable candidates through the same reliable item
                # boundary before any remaining reads.
                for item in selection_authority.items:
                    if item.expected_state is not None or item.item_id in observed_ids:
                        continue
                    try:
                        checkpoint_verification()
                    except (Canceled, PauseRequested) as control:
                        # The first verifier checkpoint delivers the signal
                        # before a read. Its finalizer owns progress on either
                        # unwind and all remaining outcomes on cancellation.
                        pending_control = type(control)
                        break
                    observe_verification(
                        IntegrityOutcome(
                            item_id=item.item_id,
                            row_id=item.row_id,
                            location_id=item.location_id,
                            path=item.display_path,
                            phase=request.mode.value,
                            result=IntegrityResult.ERROR,
                            detail="Not checked. The original inventory record is unavailable in this selection.",
                        )
                    )
                    selection.mark_completed(item.item_id, 0)
                    reconcile_verification_edge(allow_pending=False, allow_progress=False)
                verifier_start = len(observed_outcomes)
                result = runner(selection, verification_context, recorder)
            except PauseRequested as error:
                try:
                    reconcile_runner_completion(complete=False)
                except Exception as reconciliation_error:
                    retire_exception_graph(error)
                    raise reconciliation_error
                raise
            except Canceled as error:
                try:
                    reconcile_runner_completion(complete=False)
                except Exception as reconciliation_error:
                    retire_exception_graph(error)
                    raise reconciliation_error
                raise
            except Exception as error:
                try:
                    revalidate_runner_authority_once()
                    reconcile_verification_edge(
                        allow_pending=True,
                        allow_progress=True,
                    )
                    if selection._completed_bytes != confirmed_completion_by_id:
                        raise ValueError(
                            "integrity completion changed after reconciliation"
                        )
                except Exception as reconciliation_error:
                    retire_exception_graph(error)
                    raise reconciliation_error
                raise
            try:
                aggregate_recording = validate_integrity_run_result(
                    result,
                    observed_outcomes,
                    start=verifier_start,
                )
                reconcile_runner_completion(complete=True)
            except Exception:
                revalidate_runner_authority_once()
                raise
            finally:
                del result
    except PauseRequested:
        recording, recording_issues, omitted_detail_count = (
            _integrity_recording_truth(
                request,
                observed_recording,
                recorder_observation[0],
            )
        )
        if recording_sink is not None:
            recording_sink(
                recording,
                recording_issues,
                omitted_detail_count,
            )
        raise
    except Canceled:
        recording, recording_issues, omitted_detail_count = (
            _integrity_recording_truth(
                request,
                observed_recording,
                recorder_observation[0],
            )
        )
        if selection is None:
            return _integrity_request_terminal_result(
                request,
                SessionState.CANCELED,
                recording=recording,
                items=tuple(observed_outcomes),
                recording_issues=recording_issues,
                omitted_detail_count=omitted_detail_count,
                canceled=True,
            )
        return _integrity_terminal_result(
            selection,
            SessionState.CANCELED,
            recording=recording,
            items=tuple(observed_outcomes),
            recording_issues=recording_issues,
            omitted_detail_count=omitted_detail_count,
            canceled=True,
        )
    except Exception as error:
        recording, recording_issues, omitted_detail_count = (
            _integrity_recording_truth(
                request,
                observed_recording,
                recorder_observation[0],
            )
        )
        if (
            isinstance(error, IntegrityCandidateLimitError)
            and recorder_observation[0] is not None
        ):
            failure = recorder_observation[0].failure
            retire_exception_graph(error)
        elif isinstance(error, IntegrityCandidateLimitError):
            failure = retired_failure_detail(
                error,
                type_name=type(error.fact).__name__,
            )
        else:
            failure = retired_failure_detail(error)
        if selection is None:
            return _integrity_request_terminal_result(
                request,
                SessionState.FAILED,
                recording=recording,
                items=tuple(observed_outcomes),
                recording_issues=recording_issues,
                omitted_detail_count=omitted_detail_count,
                error=failure,
            )
        return _integrity_terminal_result(
            selection,
            SessionState.FAILED,
            recording=recording,
            items=tuple(observed_outcomes),
            recording_issues=recording_issues,
            omitted_detail_count=omitted_detail_count,
            error=failure,
        )

    recording, recording_issues, omitted_detail_count = _integrity_recording_truth(
        request,
        _integrity_recording(
            observed_recording,
            aggregate_recording,
            has_task_issue=False,
        ),
        recorder_observation[0],
    )
    return _integrity_terminal_result(
        selection,
        SessionState.COMPLETED,
        recording=recording,
        items=tuple(observed_outcomes),
        recording_issues=recording_issues,
        omitted_detail_count=omitted_detail_count,
    )


def settle_canceled_integrity(
    request: IntegrityWorkflowRequest,
    disposition: Disposition,
) -> OperationResult:
    """Settle one paused standalone integrity session without reopening work."""

    if disposition is not Disposition.RAN:
        raise ValueError("started integrity cancellation must retain RAN disposition")
    return OperationResult(
        SessionState.CANCELED,
        recording=request.recording,
        disposition=disposition,
        canceled=True,
        bytes_done=request.processed_bytes,
        bytes_total=request.bytes_total_high_water,
        recording_issues=request.recording_issues,
        omitted_detail_count=request.omitted_detail_count,
    )


def settle_failed_integrity(
    request: IntegrityWorkflowRequest,
    disposition: Disposition,
    failure: FailureDetail | None,
) -> OperationResult:
    """Settle one started integrity session that failed before running again.

    ``failure`` is ``None`` when its diagnostic was omitted under the bound.
    """

    if disposition is not Disposition.RAN:
        raise ValueError("started integrity failure must retain RAN disposition")
    return OperationResult(
        SessionState.FAILED,
        recording=request.recording,
        disposition=disposition,
        bytes_done=request.processed_bytes,
        bytes_total=request.bytes_total_high_water,
        recording_issues=request.recording_issues,
        omitted_detail_count=request.omitted_detail_count,
        error=failure,
    )


@contextmanager
def _integrity_recorder(
    deps: IntegrityDependencies,
    root: str,
    *,
    recorder_observation: list[_ObservedTaskRecordingIssue | None],
    request: IntegrityWorkflowRequest,
) -> Iterator[tuple[LedgerRecorder, str]]:
    """Open the ledger owner for the ledger the request belongs to.

    The instance is read, and checked against the request's, while the
    recorder holds the ledger's shared claim, which a restore needs
    exclusively; it cannot change until the recorder closes. A mismatch is a
    recording-open failure: nothing is scanned or written. Close the owner
    without replacing an in-flight primary signal.
    """

    try:
        recorder = LedgerRecorder(
            deps.ledger_path,
            clock=deps.clock,
            managed_roots=(root,),
            database=None if deps.database is None else deps.database(),
        )
    except Exception as error:
        recorder_observation[0] = _task_recording_issue(
            TaskRecordingIssueReason.RECORDING_OPEN_FAILED,
            error,
        )
        raise
    try:
        ledger_instance = _ledger_instance(deps)
        _require_integrity_ledger(request, ledger_instance)
    except BaseException as error:
        if isinstance(error, Exception):
            recorder_observation[0] = _task_recording_issue(
                TaskRecordingIssueReason.RECORDING_OPEN_FAILED,
                error,
            )
        try:
            recorder.close()
        except Exception as close_error:
            retire_exception_graph(close_error)
        raise
    try:
        yield recorder, ledger_instance
    except BaseException:
        try:
            recorder.close()
        except Exception as error:
            recorder_observation[0] = _task_recording_issue(
                TaskRecordingIssueReason.RECORDING_CLOSE_FAILED,
                error,
            )
        raise
    else:
        try:
            recorder.close()
        except Exception as error:
            recorder_observation[0] = _task_recording_issue(
                TaskRecordingIssueReason.RECORDING_CLOSE_FAILED,
                error,
            )
            raise


def _integrity_recording(
    *statuses: RecordingStatus,
    has_task_issue: bool,
) -> RecordingStatus:
    if has_task_issue or any(
        status is RecordingStatus.DEGRADED for status in statuses
    ):
        return RecordingStatus.DEGRADED
    return RecordingStatus.OK


def _integrity_terminal_result(
    selection: IntegritySelection,
    status: SessionState,
    *,
    recording: RecordingStatus,
    items: tuple[IntegrityOutcome, ...],
    recording_issues: tuple[TaskRecordingIssue, ...] = (),
    omitted_detail_count: int = 0,
    canceled: bool = False,
    error: FailureDetail | None = None,
) -> OperationResult:
    return OperationResult(
        status,
        recording=recording,
        disposition=Disposition.RAN,
        canceled=canceled,
        items=items,
        bytes_done=selection.processed_bytes,
        bytes_total=selection.bytes_total_high_water,
        error=error,
        recording_issues=recording_issues,
        omitted_detail_count=omitted_detail_count,
    )


def _integrity_request_terminal_result(
    request: IntegrityWorkflowRequest,
    status: SessionState,
    *,
    recording: RecordingStatus,
    items: tuple[IntegrityOutcome, ...],
    recording_issues: tuple[TaskRecordingIssue, ...] | None = None,
    omitted_detail_count: int | None = None,
    canceled: bool = False,
    error: FailureDetail | None = None,
) -> OperationResult:
    """Project truth available before the persisted selection is rebuilt."""

    return OperationResult(
        status,
        recording=recording,
        disposition=Disposition.RAN,
        canceled=canceled,
        items=items,
        bytes_done=request.processed_bytes,
        bytes_total=request.bytes_total_high_water,
        error=error,
        recording_issues=(
            request.recording_issues
            if recording_issues is None
            else recording_issues
        ),
        omitted_detail_count=(
            request.omitted_detail_count
            if omitted_detail_count is None
            else omitted_detail_count
        ),
    )


def _task_recording_issue(
    reason: TaskRecordingIssueReason,
    error: BaseException,
) -> _ObservedTaskRecordingIssue:
    failure = retired_failure_detail(error)
    raw_detail = f"{failure.type_name}: {failure.message}"
    detail = bounded_recording_detail(raw_detail)
    return _ObservedTaskRecordingIssue(
        TaskRecordingIssue(reason, detail),
        1 if detail is None else 0,
        failure,
    )


def _integrity_recording_truth(
    request: IntegrityWorkflowRequest,
    observed_recording: RecordingStatus,
    current: _ObservedTaskRecordingIssue | None,
) -> tuple[RecordingStatus, tuple[TaskRecordingIssue, ...], int]:
    current_issue = None if current is None else current.issue
    retains_current = current_issue is not None and not any(
        issue.reason is current_issue.reason
        for issue in request.recording_issues
    )
    recording_issues = _merge_recording_issues(
        request.recording_issues,
        current_issue,
    )
    omitted_detail_count = require_safe_int(
        request.omitted_detail_count
        + (
            current.omitted_detail_count
            if current is not None and retains_current
            else 0
        ),
        "integrity omitted_detail_count",
    )
    return (
        _integrity_recording(
            observed_recording,
            has_task_issue=bool(recording_issues),
        ),
        recording_issues,
        omitted_detail_count,
    )


def _merge_recording_issues(
    existing: tuple[TaskRecordingIssue, ...],
    current: TaskRecordingIssue | None,
) -> tuple[TaskRecordingIssue, ...]:
    if current is None or any(
        issue.reason is current.reason for issue in existing
    ):
        return existing
    return (*existing, current)


def change_inventory_visibility(
    command_id: str,
    location_id: int,
    row_id: str,
    action: InventoryVisibilityAction,
    *,
    ledger_path: Path,
    clock: Clock,
    changed_at: datetime | None = None,
    database: DatabaseConnectionOwner | None = None,
    replayable: bool = True,
    ledger_instance: str | None = None,
) -> RecordDisposition:
    """Acknowledge or restore one missing row through the ledger owner.

    ``replayable=False`` is for a command id never sent again: a change that
    finds nothing to do then writes nothing. ``ledger_instance`` is the ledger
    the ids were read from, if the caller kept them: any other refuses them
    with ``RememberedLocationReplaced`` and writes nothing.
    """

    at = clock.now() if changed_at is None else changed_at
    _require_utc(at, "inventory visibility change")
    with LedgerRecorder(ledger_path, clock=clock, database=database) as recorder:
        # The recorder's shared claim keeps this the ledger through the write.
        if ledger_instance is not None and recorder.ledger_instance_id() != ledger_instance:
            raise RememberedLocationReplaced(ledger_instance)
        return recorder.change_inventory_visibility(
            InventoryVisibilityCommand(
                command_id,
                location_id,
                row_id,
                action,
                at,
            ),
            replayable=replayable,
        )


def _bind_request_location(
    root_path: str | None,
    location_id: int | None,
    selected_mount: str | None,
    ledger_instance: str | None,
    *,
    ledger_path: Path,
    backend: VolumeBindingBackend,
    resolver: MountedVolumeResolver,
    database: Callable[[], DatabaseConnectionOwner] | None = None,
) -> tuple[LocationBinding, str | None]:
    # A typed id names the ledger at lookup. Capture it before the candidate
    # check so the lookup, History and registration all answer to that ledger.
    if location_id is not None and ledger_instance is None:
        with LedgerRepository(
            ledger_path, database=None if database is None else database(),
        ) as repository:
            ledger_instance = repository.ledger_instance_id()
    candidate = (
        LocationCandidate.remembered(
            location_id,
            selected_mount=selected_mount,
            ledger_instance=ledger_instance,
        )
        if location_id is not None
        else LocationCandidate.literal(
            root_path,
            selected_mount=selected_mount,
        )
    )
    result = admit_location_candidate(
        candidate,
        ledger_path=ledger_path,
        backend=backend,
        resolver=resolver,
        database=database,
    )
    if result.state is LocationCandidateState.RESOLVED:
        assert result.binding is not None
        return result.binding, ledger_instance
    if result.resolution is not None:
        raise VolumeResolutionRequired(result.resolution)
    if result.detail == _REMEMBERED_LOCATION_GONE:
        raise RememberedLocationGone(result.detail)
    raise ValueError(result.detail or result.state.value)


def resolve_reviewed_binding(
    binding: LocationBinding,
    resolver: MountedVolumeResolver,
    *,
    selected_mount: str | None = None,
) -> VolumeResolution:
    """Resolve retained identity while requiring a fresh clone choice."""

    binding = _snapshot_location_binding(binding)
    try:
        fresh = _binding_from_identity(
            binding.volume_id,
            binding.volume_relative_path,
            binding.selected_mount,
            selected_mount,
            binding.location_id,
            resolver,
        )
    except VolumeResolutionRequired as error:
        return error.resolution
    return resolve_binding(fresh, resolver)


def _binding_from_location(
    location: LocationSnapshot,
    selected_mount: str | None,
    resolver: MountedVolumeResolver,
) -> LocationBinding:
    return _binding_from_identity(
        location.volume_id,
        location.volume_relative_path,
        location.mount_hint,
        selected_mount,
        location.location_id,
        resolver,
    )


def _binding_from_identity(
    volume_id: VolumeId,
    relative: str,
    mount_hint: str | None,
    selected_mount: str | None,
    location_id: int | None,
    resolver: MountedVolumeResolver,
) -> LocationBinding:
    binding, _ = _binding_and_label_from_identity(
        volume_id, relative, mount_hint, selected_mount, location_id, resolver,
    )
    return binding


def _binding_and_label_from_identity(
    volume_id: VolumeId,
    relative: str,
    mount_hint: str | None,
    selected_mount: str | None,
    location_id: int | None,
    resolver: MountedVolumeResolver,
) -> tuple[LocationBinding, str | None]:
    if type(volume_id) is not VolumeId:
        raise TypeError("volume binding requires VolumeId")
    volume_id = VolumeId(volume_id.serial, volume_id.fs_type)
    if mount_hint is not None:
        require_utf16_path(mount_hint, "persisted mount hint")
    if selected_mount is not None:
        require_utf16_path(selected_mount, "selected volume mount")
    hints = () if mount_hint is None else (mount_hint,)
    mounted = _mounted_volume_snapshot(resolver, volume_id, hints)
    candidates = tuple(item.mount_path for item in mounted)
    del mounted
    if not candidates:
        unresolved_mount = mount_hint or "<unmounted>"
        provisional = LocationBinding(
            volume_id,
            relative,
            unresolved_mount,
            (unresolved_mount,),
            False,
            location_id,
        )
        raise VolumeResolutionRequired(
            VolumeResolution(
                VolumeResolutionState.OFFLINE,
                provisional,
                candidates=(),
                detail="recorded volume is not mounted",
            )
        )
    explicit = len(candidates) > 1
    if explicit and selected_mount is None:
        provisional = LocationBinding(
            volume_id, relative, candidates[0], candidates, False, location_id
        )
        raise VolumeResolutionRequired(
            VolumeResolution(
                VolumeResolutionState.AMBIGUOUS,
                provisional,
                candidates=candidates,
                detail="choose one mounted clone before submission",
            )
        )
    chosen = selected_mount or candidates[0]
    if _path_key(chosen) not in {_path_key(path) for path in candidates}:
        provisional = LocationBinding(
            volume_id,
            relative,
            candidates[0],
            candidates,
            False,
            location_id,
        )
        raise VolumeResolutionRequired(
            VolumeResolution(
                VolumeResolutionState.AMBIGUOUS,
                provisional,
                candidates=candidates,
                detail="selected volume mount is not a current candidate",
            )
        )
    binding = LocationBinding(
        volume_id,
        relative,
        chosen,
        candidates,
        explicit,
        location_id,
    )
    resolution = resolve_binding(binding, resolver)
    if resolution.state != VolumeResolutionState.RESOLVED:
        raise VolumeResolutionRequired(resolution)
    assert resolution.selected_mount is not None
    return LocationBinding(
        binding.volume_id,
        binding.volume_relative_path,
        resolution.selected_mount,
        resolution.candidates,
        binding.explicit_ambiguity_choice,
        binding.location_id,
    ), resolution.evidence.label if resolution.evidence else None


def _admit_inventory_scan_result(
    value: object,
    admission: ScanPopulationAdmission,
) -> ScanResult:
    """Validate and adopt one exact scanner result before ledger publication."""

    return adopt_scan_result(
        value,
        admission,
        row_limit=MAX_PLAN_REVIEW_ROWS,
    )


def _register_and_scan(
    scope_token: str,
    binding: LocationBinding,
    resolution: VolumeResolution,
    selected_paths: tuple[str, ...],
    subtree_roots: tuple[str, ...],
    ctx: RunContext,
    deps: InventoryDependencies,
    recorder: LedgerRecorder,
    population_admission: ScanPopulationAdmission,
    *,
    phase: str | None = "inventory",
) -> InventoryCommand:
    if (
        resolution.root_path is None
        or resolution.selected_mount is None
        or resolution.evidence is None
    ):
        raise RuntimeError("resolved inventory root lacks volume evidence")
    if type(binding.volume_id) is not VolumeId:
        raise TypeError("inventory binding volume has the wrong type")
    if type(resolution.evidence) is not VolumeEvidence:
        raise TypeError("inventory resolution evidence has the wrong type")
    expected_volume_id = VolumeId(
        binding.volume_id.serial,
        binding.volume_id.fs_type,
    )
    expected_evidence = VolumeEvidence(
        resolution.evidence.label,
        resolution.evidence.device_id,
        resolution.evidence.clone_ambiguous,
    )
    root_path = require_utf16_path(
        resolution.root_path,
        "resolved inventory root",
    )
    selected_mount = require_utf16_path(
        resolution.selected_mount,
        "resolved inventory mount",
    )
    volume_relative_path = validate_relative_path(
        binding.volume_relative_path,
        allow_root=True,
    )
    if volume_relative_path != binding.volume_relative_path:
        raise ValueError("inventory binding relative path is not canonical")
    expected_location_id = binding.location_id
    if expected_location_id is not None:
        require_safe_int(expected_location_id, "inventory location id")
        if expected_location_id < 1:
            raise ValueError("inventory location id must be positive")
    if type(deps.host_key) is not str or type(deps.host_name) is not str:
        raise TypeError("inventory host facts must be exact strings")
    host_key = deps.host_key
    host_name = deps.host_name
    scanner = deps.scanner
    clock = deps.clock
    expected_scope = ScanScope.scoped(
        selected_paths=selected_paths,
        subtree_roots=subtree_roots,
    )
    expected_root = Root(root_path, f"inventory:{scope_token}")
    scanner_root = Root(expected_root.path, expected_root.root_id)
    scanner_scope = ScanScope(
        expected_scope.kind,
        expected_scope.selected_paths,
        expected_scope.subtree_roots,
    )
    scanner_ignores = snapshot_ignore_set(deps.ignores)
    if phase is not None:
        ctx.emit(PhaseChanged(phase))
    raw_scan = scanner(
        scanner_root,
        scanner_ignores,
        ctx,
        scanner_scope,
        trusted_anchor=selected_mount,
        population_admission=population_admission,
    )
    scan = _admit_inventory_scan_result(raw_scan, population_admission)
    if scan.root != expected_root:
        raise RuntimeError("inventory scanner returned a different root")
    if scan.scope != expected_scope:
        raise RuntimeError("inventory scanner returned a different scope")
    if scan.volume_id != expected_volume_id:
        raise RuntimeError("inventory scan volume changed after preflight")
    now = clock.now()
    host_id = recorder.ensure_host(HostCommand(host_key, host_name, now))
    volume_row = recorder.observe_volume(
        VolumeCommand(expected_volume_id, expected_evidence, now)
    )
    location_id = recorder.ensure_location(
        LocationCommand(volume_row, volume_relative_path, now)
    )
    if expected_location_id is not None and expected_location_id != location_id:
        raise RuntimeError("resolved location identity changed")
    return InventoryCommand(location_id, host_id, scan, scope_token, clock.now())


def _inventory_publication_warnings(
    scan: ScanResult,
    location_id: int,
    scope_token: str,
    deps: InventoryDependencies,
) -> tuple[ScanWarning, ...]:
    paths = tuple(
        warning.rel_path for warning in scan.warnings
        if warning.code is ScanWarningCode.DISAPPEARED
        and warning.rel_path is not None
    )
    if not paths:
        return scan.warnings
    with LedgerRepository(
        deps.ledger_path, database=None if deps.database is None else deps.database(),
    ) as repository:
        previously_missing = {
            row.rel_path_key for row in repository.get_inventory(location_id, paths)
            if row.presence is InventoryPresence.MISSING
            and row.scope_token != scope_token
        }
    return tuple(
        warning for warning in scan.warnings
        if not (
            warning.code is ScanWarningCode.DISAPPEARED
            and warning.rel_path is not None
            and normalize_relative_path(warning.rel_path) in previously_missing
        )
    )


def _integrity_rows(
    repository: LedgerRepository,
    location_id: int,
    mode: IntegrityMode,
    selected_paths: tuple[str, ...],
    stale_before: datetime | None,
    selection_item_ids: tuple[str, ...] | None,
    completed_item_ids: frozenset[str],
) -> tuple[InventorySnapshot, ...]:
    if selection_item_ids is not None:
        row_ids = _saved_inventory_row_ids(location_id, selection_item_ids)
        return repository.get_integrity_candidates(
            location_id,
            mode,
            saved_row_ids=row_ids,
        )
    if selected_paths:
        return repository.get_integrity_candidates(
            location_id,
            mode,
            path_keys=selected_paths,
        )
    if stale_before is not None:
        completed_row_ids = _saved_inventory_row_ids(
            location_id,
            tuple(completed_item_ids),
        )
        return repository.get_integrity_candidates(
            location_id,
            mode,
            stale_before=stale_before,
            completed_row_ids=completed_row_ids,
        )
    return repository.get_integrity_candidates(location_id, mode)


def _saved_inventory_row_ids(
    location_id: int, item_ids: tuple[str, ...]
) -> tuple[str, ...]:
    prefix = f"{location_id}:"
    row_ids = tuple(
        item_id[len(prefix) :] for item_id in item_ids if item_id.startswith(prefix)
    )
    if len(row_ids) != len(item_ids):
        raise RuntimeError(
            "saved integrity selection references another inventory location"
        )
    return row_ids


def _integrity_selection(
    request: IntegrityWorkflowRequest,
    rows: tuple[InventorySnapshot, ...],
    root: str,
    scope_token: str,
) -> IntegritySelection:
    completed = dict(request.completed_bytes)
    shared_root = Path(root)

    def owned_item(row: InventorySnapshot) -> IntegritySelectionItem:
        expected_state = InventoryState(row.presence.value)
        return IntegritySelectionItem(
            item_id=f"{row.location_id}:{row.row_id}",
            row_id=row.row_id,
            location_id=str(row.location_id),
            root=shared_root,
            rel_path_key=row.rel_path_key,
            display_path=row.rel_path,
            expected_state=expected_state,
            expected_stat=(
                snapshot_file_stat(row.observed)
                if expected_state is InventoryState.PRESENT
                and row.observed is not None
                else None
            ),
            baseline=(
                None if row.attestation is None else snapshot_attestation(row.attestation)
            ),
            scope_token=row.scope_token,
            reappeared_at=(
                None
                if row.reappeared_at is None
                else datetime.fromisoformat(row.reappeared_at.isoformat())
            ),
            invalidation=(
                None
                if row.invalidation is None
                else VerificationInvalidation(
                    datetime.fromisoformat(row.invalidation.at.isoformat()),
                    row.invalidation.reason,
                )
            ),
        )

    if request.selection_paths is None:
        items = tuple(owned_item(row) for row in rows)
    else:
        selected = {normalize_relative_path(path) for path in request.selected_paths}
        by_id = {f"{row.location_id}:{row.row_id}": row for row in rows}

        def restored_item(item_id: str, path: str) -> IntegritySelectionItem:
            row = by_id.get(item_id)
            if row is not None and (not selected or row.rel_path_key in selected):
                return owned_item(row)
            location_id, row_id = item_id.split(":")
            return IntegritySelectionItem(
                item_id=item_id,
                row_id=row_id,
                location_id=location_id,
                root=shared_root,
                rel_path_key=fold_validated_path(path),
                display_path=path,
                expected_state=None,
                expected_stat=None,
                baseline=None,
                scope_token=scope_token,
            )

        items = tuple(
            restored_item(item_id, path)
            for item_id, path in zip(
                request.selection_item_ids, request.selection_paths, strict=True
            )
        )
    pending_admission = request.processed_bytes
    for item in items:
        if (
            item.item_id not in completed
            and item.expected_state is InventoryState.PRESENT
            and item.expected_stat is not None
        ):
            pending_admission = checked_add_signed_64(
                pending_admission,
                item.expected_stat.size,
                "integrity admitted bytes",
            )
    return IntegritySelection(
        items=items,
        _completed_bytes=completed,
        _processed_bytes=request.processed_bytes,
        _bytes_total_high_water=max(
            request.bytes_total_high_water,
            pending_admission,
        ),
    )


def _validate_integrity_runner_completion(
    selection: IntegritySelection,
    observed_ids: set[str],
    pending_by_id: dict[str, IntegritySelectionItemFact],
    *,
    complete: bool,
) -> None:
    """Require verifier completion to match accepted item truth."""

    if frozenset(selection._completed_bytes) != frozenset(observed_ids):
        raise ValueError(
            "integrity runner completion must match its emitted outcomes"
        )
    if complete and pending_by_id:
        raise ValueError("integrity runner returned with pending candidates")


def _require_integrity_candidate_rows(
    rows: object,
) -> tuple[InventorySnapshot, ...]:
    if type(rows) is not tuple:
        raise TypeError("integrity candidate rows must be an exact tuple")
    if any(type(row) is not InventorySnapshot for row in rows):
        raise TypeError(
            "integrity candidate rows must contain exact inventory snapshots"
        )
    if exceeds_population_wall(
        len(rows),
        limit=INTEGRITY_CANDIDATE_ROW_LIMIT,
        field_name="integrity candidate rows",
    ):
        raise IntegrityCandidateLimitError(
            IntegrityCandidateLimitExceeded.rows()
        )
    return rows


# Folders that Windows creates at the root of a drive and keeps from the user,
# as path keys. Windows denies some of them whole. Of others it denies only the
# folders of other accounts, so a denial anywhere beneath counts as theirs.
_WINDOWS_ROOT_FOLDERS = frozenset({
    "SYSTEM VOLUME INFORMATION", "$RECYCLE.BIN", "WINDOWSAPPS", "WPSYSTEM", "RECOVERY", "CONFIG.MSI",
})
# A disk check puts what it recovers in FOUND.000, FOUND.001 and so on.
_DISK_CHECK_FOLDER = re.compile(r"FOUND\.[0-9]{3}")


def _denied_by_windows(warning: ScanWarning, key: str | None) -> bool:
    """Whether a scan of a volume root was denied one of Windows' own folders.

    The scanner reports a folder it could not list as an enumeration error, for
    whatever cause. Only the detail names that cause: Python begins it with the
    Windows error number, in every language. A detail without it is no denial.
    """

    folder = "" if key is None else key.split("\\", 1)[0]
    return (
        (folder in _WINDOWS_ROOT_FOLDERS or _DISK_CHECK_FOLDER.fullmatch(folder) is not None)
        and warning.code in {ScanWarningCode.ACCESS_DENIED, ScanWarningCode.ENUMERATION_ERROR}
        and warning.detail.startswith("[WinError 5] ")
    )


def scan_left_unread(scan: ScanResult, *, at_volume_root: bool = False) -> bool:
    """Whether a scan failed to read something that it was asked to read.

    An incomplete scan is not enough: the scanner never enters a junction, a
    link to a folder or a cloud placeholder folder, and that alone makes it
    incomplete. Nor does a folder count that Windows keeps for itself, if the
    scan's root is that of its volume and it was not asked for that folder by
    name. Any other cause counts, a kind of warning not named here too. This
    says nothing of what is missing: planning and recording go by
    ``scan.complete``.
    """

    if scan.complete:
        return False
    requested = {
        normalize_relative_path(path)
        for path in (*scan.scope.selected_paths, *scan.scope.subtree_roots)
    }
    directories = {record.rel_path_key for record in scan.directories}
    left_out = False
    for warning in scan.warnings:
        key = (
            None if warning.rel_path is None
            else normalize_relative_path(warning.rel_path, allow_root=True)
        )
        if (
            warning.code in {ScanWarningCode.REPARSE_POINT, ScanWarningCode.PLACEHOLDER}
            or (at_volume_root and key not in requested and _denied_by_windows(warning, key))
        ):
            left_out = True
        elif not (
            warning.code is ScanWarningCode.MULTI_LINK
            # Hard links of one file share an identity and are all recorded. A
            # folder met a second time is not entered there.
            or (warning.code is ScanWarningCode.DUPLICATE_IDENTITY and key not in directories)
            # The absence of a path the scan was asked for is its answer. One
            # that the scan listed and then lost was never read.
            or (warning.code is ScanWarningCode.DISAPPEARED and key in requested)
        ):
            return True
    return not left_out


def _subject_local_incompleteness(scan: ScanResult) -> bool:
    """Return whether exact frozen subjects fully explain incompleteness."""

    if scan.scope.kind is not ScanScopeKind.PATHS or not scan.unsupported:
        return False
    selected_keys = {
        normalize_relative_path(path)
        for path in scan.scope.selected_paths
    }
    observed_keys = {
        record.rel_path_key
        for record in (
            *scan.files,
            *scan.directories,
            *scan.unsupported,
        )
    }
    warning_keys = {
        normalize_relative_path(warning.rel_path)
        for warning in scan.warnings
        if warning.rel_path is not None
    }
    unsupported_keys = {
        record.rel_path_key for record in scan.unsupported
    }
    disappeared_keys = {
        normalize_relative_path(warning.rel_path)
        for warning in scan.warnings
        if (
            warning.rel_path is not None
            and warning.code is ScanWarningCode.DISAPPEARED
        )
    }
    if any(
        warning.rel_path is None
        or normalize_relative_path(warning.rel_path) not in selected_keys
        for warning in scan.warnings
    ):
        return False
    if not unsupported_keys <= warning_keys:
        return False
    return selected_keys <= observed_keys | disappeared_keys


def _refused_resolution(resolution: VolumeResolution) -> OperationResult:
    return OperationResult(
        SessionState.REFUSED,
        disposition=Disposition.UNRUN,
        error=FailureDetail(
            "VolumeResolution",
            resolution.state
            if resolution.detail is None
            else f"{resolution.state}: {resolution.detail}",
        ),
    )


def _validate_location_request(
    request_id: str,
    root_path: str | None,
    location_id: int | None,
    ledger_instance: str | None,
) -> None:
    require_utf8_text(
        request_id,
        "request id",
        minimum_bytes=1,
        maximum_bytes=MAX_REQUEST_ID_UTF8_BYTES,
    )
    if (root_path is None) == (location_id is None):
        raise ValueError("request requires exactly one root path or location id")
    if root_path is not None:
        require_utf16_path(root_path, "root path")
        if not root_path:
            raise ValueError("root path cannot be empty")
    if location_id is not None:
        require_safe_int(location_id, "location id")
        if location_id < 1:
            raise ValueError("location id must be positive")
    if ledger_instance is not None:
        if location_id is None:
            raise ValueError("a request without a location id cannot name a ledger")
        _require_ledger_instance(ledger_instance)


def _require_workflow_request(
    request_id: object,
    binding: object,
) -> None:
    require_utf8_text(
        request_id,
        "request id",
        minimum_bytes=1,
        maximum_bytes=MAX_REQUEST_ID_UTF8_BYTES,
    )
    if type(binding) is not LocationBinding:
        raise TypeError("workflow request binding has the wrong type")
    _require_location_binding_fields(binding)


def _relative_to_mount(path: str, mount: str) -> str:
    relative = os.path.relpath(path, mount)
    if relative == ".":
        return ""
    if relative == ".." or relative.startswith(".." + os.sep):
        raise ValueError("managed root is outside its observed volume mount")
    return relative.replace(os.sep, "\\")


def _join_volume_root(mount: str, relative: str) -> str:
    if not relative:
        return mount
    return os.path.join(mount, *relative.split("\\"))


def _path_key(path: str) -> str:
    return os.path.normcase(os.path.abspath(path)).rstrip("\\/")


def _require_ledger_instance(value: object) -> None:
    if type(value) is not str or len(value) != 32 or value.strip("0123456789abcdef"):
        raise ValueError("ledger instance id is malformed")


def _require_utc(value: datetime, field_name: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} must be timezone-aware")
    if value.utcoffset().total_seconds() != 0:
        raise ValueError(f"{field_name} must be UTC")


def _missing_verifier_context() -> VerifierContext:
    raise RuntimeError("verifier context factory is required")
