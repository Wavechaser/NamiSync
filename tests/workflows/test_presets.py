"""Preset locations and the runtime's presets (M2-B13a).

A second volume is simulated: the resolver and backend fakes report volume
identity for folders under this test's temporary directory on C:.
"""

from __future__ import annotations

from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pytest

from namisync.core.models import CapabilityProfile, VolumeEvidence, VolumeId
from namisync.db.presets import InventoryPreset, PresetLocation, PresetStore, SyncPreset
from namisync.db.settings import SemanticSettings
from namisync.modules.scanner import VolumeSnapshot
from namisync.workflows.inventory import (
    LocationCandidate,
    LocationCandidateState,
    MountedVolume,
    PresetLocationAdmission,
    admit_location_candidate,
    admit_preset_location,
)
from namisync.workflows.presets import PresetFlagsView, PresetView, preset_flags, preset_view
from namisync.workflows.runtime import LocalWorkflowRuntime
from namisync.workflows.views import SemanticSettingsPatchView


SAVED = VolumeId("preset-volume", "NTFS")
OTHER = VolumeId("other-volume", "NTFS")
PROFILE = CapabilityProfile("NTFS", 100, True, False, 32767, True, True)


class _Resolver:
    """Where each volume is mounted now."""

    def __init__(self, mounts: dict[VolumeId, tuple[Path, ...]]) -> None:
        self.mounts = mounts
        self.hints: list[tuple[str, ...]] = []

    def mounted_volumes(
        self, volume_id: VolumeId, hints: tuple[str, ...] = ()
    ) -> tuple[MountedVolume, ...]:
        self.hints.append(hints)
        return tuple(
            MountedVolume(str(mount), VolumeEvidence("Label", str(mount)))
            for mount in self.mounts.get(volume_id, ())
        )

    def probe_root(self, root_path: str) -> None:
        pass


class _Backend:
    """Which volume each mount folder holds now."""

    def __init__(self, volumes: dict[Path, VolumeId]) -> None:
        self.volumes = volumes
        self.snapshots: list[str] = []

    def resolve_root(self, path: str) -> str:
        return path

    def volume_snapshot(self, root: str) -> VolumeSnapshot:
        self.snapshots.append(root)
        for mount, volume in self.volumes.items():
            if Path(root).is_relative_to(mount):
                return VolumeSnapshot(volume, VolumeEvidence("Label", str(mount)), PROFILE)
        raise AssertionError(f"no simulated volume holds {root}")


def _admit(tmp_path: Path, resolver: _Resolver, backend: _Backend, *, admit: bool = True):
    return admit_preset_location(
        SAVED,
        "Photos",
        ledger_path=tmp_path / "ledger.db",
        backend=backend,
        resolver=resolver,
        admit=admit,
    )


def _mount(tmp_path: Path, name: str) -> Path:
    mount = tmp_path / name
    (mount / "Photos").mkdir(parents=True)
    return mount


def test_a_relettered_volume_is_found_at_its_new_mount_and_admitted_afresh(
    tmp_path: Path,
) -> None:
    # Saved while the volume was at another letter; now it is at ``new``.
    new = _mount(tmp_path, "new")
    backend = _Backend({new: SAVED})

    resolver = _Resolver({SAVED: (new,)})
    admission = _admit(tmp_path, resolver, backend)

    assert resolver.hints[0] == ()  # found by identity: a preset keeps no mount
    assert admission.state is LocationCandidateState.RESOLVED
    assert admission.result is not None
    assert admission.result.state is LocationCandidateState.RESOLVED
    assert admission.result.root_path == str(new / "Photos")
    assert admission.result.binding.volume_id == SAVED
    assert admission.result.binding.volume_relative_path == "Photos"
    assert backend.snapshots  # the fresh admission ran


def test_an_offline_volume_yields_no_admission(tmp_path: Path) -> None:
    backend = _Backend({})
    admission = _admit(tmp_path, _Resolver({}), backend)

    assert admission.state is LocationCandidateState.OFFLINE
    assert admission.result is None
    assert backend.snapshots == []


def test_a_replaced_volume_at_the_old_mount_is_never_used(tmp_path: Path) -> None:
    # Another volume now sits where the saved one was; the saved one is gone.
    old = _mount(tmp_path, "old")
    backend = _Backend({old: OTHER})
    admission = _admit(tmp_path, _Resolver({OTHER: (old,)}), backend)

    assert admission.state is LocationCandidateState.OFFLINE
    assert admission.result is None
    assert backend.snapshots == []


def test_a_volume_swapped_in_after_resolution_is_changed_with_nothing_to_slot(
    tmp_path: Path,
) -> None:
    # A stale enumeration still lists the saved volume at the mount, and also
    # the other volume the mount holds now: the fresh admission resolves, but
    # on the wrong volume, which only the identity recheck catches.
    mount = _mount(tmp_path, "mount")
    admission = _admit(
        tmp_path,
        _Resolver({SAVED: (mount,), OTHER: (mount,)}),
        _Backend({mount: OTHER}),
    )

    assert admission.state is LocationCandidateState.CHANGED
    assert admission.result is None


def test_an_admission_never_keeps_a_result_of_another_state(tmp_path: Path) -> None:
    mount = _mount(tmp_path, "mount")
    resolved = _admit(tmp_path, _Resolver({SAVED: (mount,)}), _Backend({mount: SAVED}))
    assert resolved.result is not None

    for state in (LocationCandidateState.CHANGED, LocationCandidateState.AMBIGUOUS):
        with pytest.raises(ValueError, match="does not match its state"):
            PresetLocationAdmission(state, resolved.result)


class _CloneDuringAdmission(_Backend):
    """The saved volume's clone is plugged in once the fresh admission starts."""

    def __init__(self, resolver: _Resolver, first: Path, second: Path) -> None:
        super().__init__({first: SAVED, second: SAVED})
        self.resolver = resolver
        self.both = (first, second)

    def volume_snapshot(self, root: str) -> VolumeSnapshot:
        self.resolver.mounts = {SAVED: self.both}
        return super().volume_snapshot(root)


def test_a_clone_appearing_during_apply_is_ambiguous_with_nothing_to_slot(
    tmp_path: Path,
) -> None:
    first, second = _mount(tmp_path, "first"), _mount(tmp_path, "second")
    resolver = _Resolver({SAVED: (first,)})
    admission = _admit(
        tmp_path, resolver, _CloneDuringAdmission(resolver, first, second),
    )

    assert admission.state is LocationCandidateState.AMBIGUOUS
    assert admission.result is not None
    assert admission.result.state is LocationCandidateState.AMBIGUOUS


def test_an_applied_slot_meets_a_later_clone_as_ambiguous_as_a_picked_one(
    tmp_path: Path,
) -> None:
    # Identity is the volume serial and file system, so a same-serial clone
    # is that volume to every resolution, as it is to Recent pairs.
    first, second = _mount(tmp_path, "first"), _mount(tmp_path, "second")
    resolver = _Resolver({SAVED: (first,)})
    backend = _Backend({first: SAVED, second: SAVED})
    applied = _admit(tmp_path, resolver, backend)
    assert applied.state is LocationCandidateState.RESOLVED
    slotted = applied.result.candidate
    assert slotted == LocationCandidate.literal(str(first / "Photos"))

    resolver.mounts = {SAVED: (first, second)}  # the clone arrives before Start
    kw = dict(ledger_path=tmp_path / "ledger.db", backend=backend, resolver=resolver)
    at_start = admit_location_candidate(slotted, **kw)
    picked = admit_location_candidate(LocationCandidate.literal(str(first / "Photos")), **kw)

    assert at_start.state is LocationCandidateState.AMBIGUOUS
    assert (at_start.state, at_start.candidates) == (picked.state, picked.candidates)


def test_a_volume_at_two_mounts_is_ambiguous_without_an_admission(tmp_path: Path) -> None:
    first, second = _mount(tmp_path, "first"), _mount(tmp_path, "second")
    admission = _admit(
        tmp_path,
        _Resolver({SAVED: (first, second)}),
        _Backend({first: SAVED, second: SAVED}),
    )

    assert admission.state is LocationCandidateState.AMBIGUOUS
    assert admission.result is None
    assert set(admission.candidates) == {str(first), str(second)}


def test_a_probe_resolves_by_identity_and_admits_nothing(tmp_path: Path) -> None:
    new = _mount(tmp_path, "new")
    backend = _Backend({new: SAVED})

    found = _admit(tmp_path, _Resolver({SAVED: (new,)}), backend, admit=False)
    missing = _admit(tmp_path, _Resolver({}), backend, admit=False)

    assert found.state is LocationCandidateState.RESOLVED and found.result is None
    assert found.volume_label == "Label" and missing.volume_label is None
    assert missing.state is LocationCandidateState.OFFLINE
    assert backend.snapshots == []


def test_probe_drops_the_label_if_the_mount_disappears_during_resolution(tmp_path: Path) -> None:
    class Removed(_Resolver):
        def probe_root(self, root_path: str) -> None:
            self.mounts.clear()

    mount = _mount(tmp_path, "removed")
    probe = _admit(tmp_path, Removed({SAVED: (mount,)}), _Backend({mount: SAVED}), admit=False)
    assert probe.state is LocationCandidateState.UNAVAILABLE
    assert probe.volume_label is None


def test_a_missing_folder_on_the_found_volume_is_not_resolved(tmp_path: Path) -> None:
    mount = tmp_path / "bare"
    mount.mkdir()
    admission = _admit(tmp_path, _Resolver({SAVED: (mount,)}), _Backend({mount: SAVED}))

    assert admission.state is not LocationCandidateState.RESOLVED
    probe = _admit(tmp_path, _Resolver({SAVED: (mount,)}), _Backend({mount: SAVED}), admit=False)
    assert probe.state is LocationCandidateState.MISSING
    assert probe.volume_label == "Label"


# --- the runtime, on this machine's real C: volume -----------------------------


def _folders(tmp_path: Path) -> tuple[Path, Path]:
    source, target = tmp_path / "source", tmp_path / "target"
    source.mkdir()
    target.mkdir()
    return source, target


def test_a_saved_sync_preset_round_trips_without_drive_letters(tmp_path: Path) -> None:
    source, target = _folders(tmp_path)
    with closing(LocalWorkflowRuntime(tmp_path / "ledger.db", tmp_path / "history.db")) as runtime:
        defaults = runtime.read_setup_options()
        options = replace(
            defaults,
            filters=("Cache/", "*.tmp"),
            deletion_policy="additive",
            trash_on_update=not defaults.trash_on_update,
            verify_after_execute=True,
        )
        saved = runtime.save_sync_preset(
            "Mirror",
            LocationCandidate.literal(str(source)),
            LocationCandidate.literal(str(target)),
            options,
        )
        assert saved.disposition == "saved", saved
        stored = runtime.presets_path.read_text(encoding="utf-8")
        assert source.drive not in stored
        listed = runtime.read_presets().presets[0]
        assert listed.source == str(source)[3:]

        applied = runtime.apply_preset("mirror")
        assert applied.disposition == "applied"
        assert applied.source.state is LocationCandidateState.RESOLVED
        assert applied.source.result.root_path == str(source)
        assert applied.target.result.root_path == str(target)
        assert applied.options == runtime.prepare_setup_options(options)
        assert applied.options.filters == ("*.tmp", "Cache\\")
        # The listing's flags are what the apply puts in Setup; filters only counted.
        assert listed.flags == applied.preset.flags == preset_flags(applied.options)
        assert listed.flags == PresetFlagsView(
            "additive",
            not defaults.trash_on_update,
            defaults.preservation.preserve_created,
            defaults.preservation.preserve_acl,
            defaults.propagate_source_casing,
            True,
            2,
        )
        probe = runtime.probe_presets()
        assert listed.folders_key == probe.presets[0].folders_key == applied.preset.folders_key
        assert (probe.presets[0].source, probe.presets[0].target) == ("resolved", "resolved")

        # Gone since: applying refuses nothing but resolves nothing either.
        target.rmdir()
        again = runtime.apply_preset("Mirror")
        assert again.disposition == "applied"
        assert again.target.state is not LocationCandidateState.RESOLVED


def test_probe_shares_resolved_labels_and_keeps_offline_serials(tmp_path: Path) -> None:
    resolver = _Resolver({SAVED: (_mount(tmp_path, "disk"),)})
    with closing(LocalWorkflowRuntime(
        tmp_path / "ledger.db", tmp_path / "history.db", mounted_volume_resolver=resolver,
    )) as runtime:
        store = PresetStore(runtime.presets_path)
        source, target = PresetLocation(SAVED, "Photos"), PresetLocation(OTHER, "Photos")
        store.add(SyncPreset("Mirror", source, target, SemanticSettings()))
        store.add(InventoryPreset("Archive", source))
        listed = runtime.read_presets().presets[0]
        assert (listed.source_serial, listed.target_serial) == (SAVED.serial, OTHER.serial)
        assert not resolver.hints
        pair, archive = runtime.probe_presets().presets
        assert pair.source_label == archive.root_label == "Label"
        assert pair.target == "offline" and pair.target_label is None
        assert resolver.hints.count(()) == 2


def test_same_name_and_empty_root_on_another_volume_has_a_different_key() -> None:
    original = preset_view(InventoryPreset("Photos", PresetLocation(SAVED, "")))
    replacement = preset_view(InventoryPreset("Photos", PresetLocation(OTHER, "")))
    assert original.root == replacement.root == ""
    assert (original.root_serial, replacement.root_serial) == (SAVED.serial, OTHER.serial)
    assert original.folders_key != replacement.folders_key


def test_sync_folders_key_tracks_order_and_paths_but_ignores_options() -> None:
    source = PresetLocation(SAVED, "Photos")
    target = PresetLocation(OTHER, "Photos")
    preset = SyncPreset("Mirror", source, target, SemanticSettings())
    view = preset_view(preset)
    assert (view.source_serial, view.target_serial) == (SAVED.serial, OTHER.serial)
    key = view.folders_key
    assert preset_view(replace(preset, source=target, target=source)).folders_key != key
    assert preset_view(replace(preset, target=PresetLocation(OTHER, "Archive"))).folders_key != key
    assert preset_view(replace(preset, options=SemanticSettings(verify_after_execute=True))).folders_key == key


def test_saving_refuses_an_unavailable_or_overlapping_location(tmp_path: Path) -> None:
    source, _target = _folders(tmp_path)
    inner = source / "inner"
    inner.mkdir()
    with closing(LocalWorkflowRuntime(tmp_path / "ledger.db", tmp_path / "history.db")) as runtime:
        options = runtime.read_setup_options()
        missing = runtime.save_sync_preset(
            "Missing",
            LocationCandidate.literal(str(source)),
            LocationCandidate.literal(str(tmp_path / "absent")),
            options,
        )
        overlap = runtime.save_sync_preset(
            "Overlap",
            LocationCandidate.literal(str(source)),
            LocationCandidate.literal(str(inner)),
            options,
        )
        too_many = runtime.save_sync_preset(
            "Filters",
            LocationCandidate.literal(str(source)),
            LocationCandidate.literal(str(_target)),
            replace(options, filters=tuple(f"*.{index}" for index in range(65))),
        )
        assert (missing.reason, overlap.reason) == ("location-unavailable", "locations-overlap")
        assert too_many.reason == "options-invalid"
        assert not runtime.presets_path.exists()


def test_a_corrupt_presets_file_leaves_setup_defaults_planning_and_recents_unchanged(
    tmp_path: Path,
) -> None:
    source, target = _folders(tmp_path)

    def observe(folder: Path, corrupt: bytes | None) -> tuple[object, ...]:
        folder.mkdir()
        with closing(LocalWorkflowRuntime(folder / "ledger.db", folder / "history.db")) as runtime:
            runtime.initialize_database_contracts()
            if corrupt is not None:
                runtime.presets_path.write_bytes(corrupt)
            before = runtime.read_setup_options()
            saved = runtime.commit_setup_defaults(
                SemanticSettingsPatchView(verify_after_execute=True)
            )
            request = runtime.create_plan_request("plan", str(source), str(target))
            observed = (
                before,
                saved,
                runtime.read_setup_options(),
                request.options,
                replace(runtime.remembered_locations(), ledger_instance="0" * 32),
                (folder / "settings.json").read_bytes(),
            )
            presets = runtime.read_presets()
            refused = runtime.save_inventory_preset(
                "Root", LocationCandidate.literal(str(source)),
            )
            applied = runtime.apply_preset("Root")
            if corrupt is not None:
                assert presets.state == "damaged" and presets.presets == ()
                assert (refused.reason, applied.reason) == ("damaged", "damaged")
                assert runtime.presets_path.read_bytes() == corrupt
            return observed

    assert observe(tmp_path / "corrupt", b"{\x00 not presets") == observe(
        tmp_path / "clean", None,
    )


def test_recovery_sets_a_damaged_file_aside_then_saves_work(tmp_path: Path) -> None:
    source, _target = _folders(tmp_path)
    with closing(LocalWorkflowRuntime(tmp_path / "ledger.db", tmp_path / "history.db")) as runtime:
        assert runtime.recover_presets().reason == "not-damaged"
        runtime.presets_path.write_bytes(b"[")
        recovered = runtime.recover_presets()
        assert recovered.disposition == "set-aside"
        assert (tmp_path / recovered.set_aside).read_bytes() == b"["
        saved = runtime.save_inventory_preset("Root", LocationCandidate.literal(str(source)))
        assert saved.disposition == "saved"
        assert runtime.rename_preset("root", "Renamed").preset.name == "Renamed"
        assert runtime.delete_preset("RENAMED").disposition == "deleted"
        assert runtime.read_presets().presets == ()


def test_presets_on_the_settings_file_are_refused_and_never_written(tmp_path: Path) -> None:
    source, _target = _folders(tmp_path)
    settings = tmp_path / "presets.json"
    with closing(LocalWorkflowRuntime(
        tmp_path / "ledger.db", tmp_path / "history.db", settings_path=settings,
    )) as runtime:
        assert runtime.presets_path == runtime.settings_path
        runtime.commit_setup_defaults(SemanticSettingsPatchView(verify_after_execute=True))
        before = settings.read_bytes()
        assert runtime.save_inventory_preset(
            "Root", LocationCandidate.literal(str(source)),
        ).reason == "placement"
        assert runtime.recover_presets().reason == "placement"
        assert runtime.apply_preset("Root").reason == "placement"
        with pytest.raises(ValueError, match="presets.json must be distinct"):
            runtime.read_presets()
        assert settings.read_bytes() == before


def test_presets_on_a_database_file_are_refused(tmp_path: Path) -> None:
    folder = tmp_path / "data"
    folder.mkdir()
    with closing(LocalWorkflowRuntime(
        folder / "presets.json", folder / "history.db",
    )) as runtime:
        assert runtime.delete_preset("x").reason == "placement"
        assert runtime.reorder_presets("sync", ("x", "y"), 0, 1).reason == "placement"
        with pytest.raises(ValueError, match="presets.json must be distinct"):
            runtime.probe_presets()


def test_a_sync_root_holding_presets_json_is_refused(tmp_path: Path) -> None:
    # Only a folder named presets.json beside settings.json can hold it.
    source = tmp_path / "presets.json"
    target = tmp_path / "target"
    source.mkdir()
    target.mkdir()
    with closing(LocalWorkflowRuntime(tmp_path / "ledger.db", tmp_path / "history.db")) as runtime:
        request = runtime.create_plan_request("plan", str(source), str(target))
        with pytest.raises(ValueError, match="presets must be outside managed roots"):
            runtime.prepare_plan(request)


def test_the_presets_file_sits_beside_settings(tmp_path: Path) -> None:
    with closing(LocalWorkflowRuntime(tmp_path / "ledger.db", tmp_path / "history.db")) as runtime:
        assert runtime.presets_path == PresetStore(tmp_path / "presets.json").path
        assert runtime.presets_path.parent == runtime.settings_path.parent


FLAGS = PresetFlagsView("trash", True, True, False, False, False, 0)


@pytest.mark.parametrize("view", [
    lambda: PresetView("P", "sync", "a" * 64, source="a", target="b", source_serial="X", target_serial="Y"),
    lambda: PresetView("P", "inventory", "a" * 64, root="a", root_serial="X", flags=FLAGS),
    lambda: PresetView("P", "sync", "a" * 64, source="a", target="b",
                       source_serial="X", target_serial="Y", flags=object()),
    lambda: replace(FLAGS, filter_count=65),
    lambda: replace(FLAGS, filter_count=-1),
    lambda: replace(FLAGS, filter_count=True),
    lambda: replace(FLAGS, deletion_policy="mirror"),
    lambda: replace(FLAGS, verify_after_execute=1),
])
def test_a_sync_preset_view_alone_carries_exact_flags(view) -> None:
    with pytest.raises(ValueError):
        view()
    assert PresetView("P", "sync", "a" * 64, source="a", target="",
                      source_serial="X", target_serial="Y", flags=replace(FLAGS, filter_count=64))
