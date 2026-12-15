"""Bridge commands for presets (M2-B13a): slots, bounds and composition."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from namisync.core.models import VolumeId
from namisync.interfaces.service import NamiSyncService
from namisync.interfaces.web.bridge import MAX_BRIDGE_RESPONSE_JSON_BYTES
from namisync.interfaces.web.commands import (
    CommandPayloadError,
    production_command_specs,
)
from namisync.interfaces.web.drain import TaskRegistry
from namisync.interfaces.web.readiness import CommandPhase, ReadinessContext
from namisync.interfaces.web.slots import FolderSlotTable, SlotUnavailableError
from namisync.workflows.inventory import (
    LocationBinding,
    LocationCandidate,
    LocationCandidateResult,
    LocationCandidateState,
    PresetLocationAdmission,
)
from namisync.workflows.presets import (
    PresetApplicationView,
    PresetAvailabilityView,
    PresetChangeView,
    PresetProbeView,
    PresetFlagsView,
    PresetsView,
    PresetView,
    preset_flags,
)
from namisync.workflows.views import PreservationSettingsView, SetupOptionsView


OPEN = ReadinessContext(CommandPhase.OPEN, 7)
# The completion wall of an asynchronous small command (BRIDGE.md).
ASYNC_SMALL_BYTES = 65_536
OPTIONS = SetupOptionsView(
    (), "trash", True, PreservationSettingsView(False, True, False), False, False,
)
OPTIONS_PAYLOAD = {
    "filters": [],
    "deletion_policy": "trash",
    "trash_on_update": True,
    "preservation": {"preserve_ads": False, "preserve_created": True, "preserve_acl": False},
    "propagate_source_casing": False,
    "verify_after_execute": False,
}


class _Clock:
    def __init__(self) -> None:
        self.now = 1_000.0

    def __call__(self) -> float:
        return self.now


def _specs(registry, slots, folder: Path | None = None):
    return production_command_specs(
        picker=lambda: None if folder is None else [str(folder)],
        slots=slots,
        registry=registry,
        cosmetics=object(),
        shell_ready=lambda _generation: None,
        readiness_echo=lambda _generation, _challenge: False,
    )


def _invoke(specs, name: str, payload: object) -> object:
    return specs[name].invoke(payload, context=OPEN)


def _pick(registry, slots, folder: Path, purpose: str) -> str:
    choice = _invoke(_specs(registry, slots, folder), "pick_folder", {"purpose": purpose})
    assert choice["state"] == "resolved", choice
    return choice["choice_id"]


def test_presets_compose_through_the_real_registry_service_and_store(tmp_path: Path) -> None:
    source, target = tmp_path / "source", tmp_path / "target"
    source.mkdir()
    target.mkdir()
    clock = _Clock()
    slots = FolderSlotTable(clock=clock)
    with NamiSyncService(tmp_path / "ledger.db", tmp_path / "history.db") as service:
        registry = TaskRegistry(service)
        specs = _specs(registry, slots)
        source_id = _pick(registry, slots, source, "source")
        target_id = _pick(registry, slots, target, "target")
        root_id = _pick(registry, slots, source, "inventory")

        saved_options = {**OPTIONS_PAYLOAD, "filters": ["*.tmp", "cache/"]}
        assert _invoke(specs, "save_preset", {
            "name": "Mirror", "kind": "sync", "source_id": source_id,
            "target_id": target_id, "options": saved_options,
        }) == {"disposition": "saved", "reason": None, "name": "Mirror", "set_aside": None}
        assert _invoke(specs, "save_preset", {
            "name": "mirror", "kind": "inventory", "root_id": root_id,
        })["reason"] == "name-taken"
        root_id = _pick(registry, slots, tmp_path, "inventory")
        assert _invoke(specs, "save_preset", {
            "name": "Archive", "kind": "inventory", "root_id": root_id,
        })["disposition"] == "saved"
        listed = {
            "deletion_policy": "trash", "trash_on_update": True,
            "preserve_created": True, "preserve_acl": False,
            "propagate_source_casing": False, "verify_after_execute": False,
            "filter_count": 2,
        }
        assert _invoke(specs, "read_presets", {}) == {
            "state": "ready",
            "presets": [{
                "name": "Mirror", "kind": "sync", "source": str(source)[3:],
                "target": str(target)[3:], "root": None, "flags": listed,
            }, {
                "name": "Archive", "kind": "inventory", "source": None,
                "target": None, "root": str(tmp_path)[3:], "flags": None,
            }],
        }
        assert _invoke(specs, "probe_presets", {}) == {
            "state": "ready",
            "presets": [{
                "name": "Mirror", "source_state": "resolved",
                "target_state": "resolved", "root_state": None,
            }, {
                "name": "Archive", "source_state": None,
                "target_state": None, "root_state": "resolved",
            }],
        }

        applied = _invoke(specs, "apply_preset", {"name": "MIRROR"})
        assert applied["disposition"] == "applied"
        options = applied["options"]
        assert options == {**OPTIONS_PAYLOAD, "filters": ["*.tmp", "cache\\"]}
        # The listing's flags are the applied options' own.
        assert applied["preset"]["flags"] == listed == {
            "deletion_policy": options["deletion_policy"],
            "trash_on_update": options["trash_on_update"],
            "preserve_created": options["preservation"]["preserve_created"],
            "preserve_acl": options["preservation"]["preserve_acl"],
            "propagate_source_casing": options["propagate_source_casing"],
            "verify_after_execute": options["verify_after_execute"],
            "filter_count": len(options["filters"]),
        }
        assert applied["root"] is None
        for purpose, folder in (("source", source), ("target", target)):
            choice = applied[purpose]
            assert (choice["state"], choice["display"]) == ("resolved", str(folder))
            # A fresh slot, which names the folder only for its own purpose.
            assert slots.resolve(choice["choice_id"], purpose=purpose).path == str(folder)
            with pytest.raises(SlotUnavailableError):
                slots.resolve(choice["choice_id"], purpose="inventory")

        assert _invoke(specs, "rename_preset", {"name": "mirror", "new_name": "Daily"})[
            "name"
        ] == "Daily"
        assert _invoke(specs, "delete_preset", {"name": "daily"})["disposition"] == "deleted"
        assert _invoke(specs, "recover_presets", {})["reason"] == "not-damaged"
        assert registry.list_tasks().tasks == ()


def test_forged_expired_or_wrong_purpose_slots_are_refused_and_write_nothing(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "folder"
    folder.mkdir()
    clock = _Clock()
    slots = FolderSlotTable(clock=clock)
    with NamiSyncService(tmp_path / "ledger.db", tmp_path / "history.db") as service:
        registry = TaskRegistry(service)
        specs = _specs(registry, slots)
        presets = service._runtime.presets_path
        root_id = _pick(registry, slots, folder, "inventory")
        assert _invoke(specs, "save_preset", {
            "name": "Kept", "kind": "inventory", "root_id": root_id,
        })["disposition"] == "saved"
        before = presets.read_bytes()
        source_id = _pick(registry, slots, folder, "source")

        refused = (
            {"name": "Forged", "kind": "inventory", "root_id": "slot-" + "f" * 32},
            {"name": "Wrong", "kind": "inventory", "root_id": source_id},
            {"name": "Forged", "kind": "sync", "source_id": source_id,
             "target_id": "slot-" + "e" * 32, "options": OPTIONS_PAYLOAD},
        )
        for payload in refused:
            with pytest.raises(SlotUnavailableError):
                _invoke(specs, "save_preset", payload)
        clock.now += 1_801.0  # past the 30-minute slot lifetime
        with pytest.raises(SlotUnavailableError):
            _invoke(specs, "save_preset", {
                "name": "Expired", "kind": "inventory", "root_id": root_id,
            })

        assert presets.read_bytes() == before


class _Registry:
    def __init__(self, application: PresetApplicationView | None = None) -> None:
        self.calls: list[tuple[object, ...]] = []
        self.application = application

    def apply_preset(self, name):
        self.calls.append(("apply", name))
        return self.application

    def __getattr__(self, name):
        def record(*args):
            self.calls.append((name, *args))
            return PresetChangeView("deleted")
        return record


class _CountingSlots(FolderSlotTable):
    def __init__(self) -> None:
        super().__init__()
        self.stored: list[str] = []

    def store(self, candidate, *, purpose, display=None):
        self.stored.append(purpose)
        return super().store(candidate, purpose=purpose, display=display)

    def store_continuation(self, *args, **kwargs):
        self.stored.append("continuation")
        return super().store_continuation(*args, **kwargs)


def test_apply_makes_a_slot_only_from_a_resolved_fresh_admission(tmp_path: Path) -> None:
    root = str(tmp_path)
    candidate = LocationCandidate.literal(root)
    resolved = LocationCandidateResult(
        candidate, LocationCandidateState.RESOLVED,
        binding=LocationBinding(VolumeId("saved", "NTFS"), "a", "C:\\", ("C:\\",), False),
        root_path=root,
    )
    application = PresetApplicationView(
        "applied",
        preset=PresetView("P", "sync", source="a", target="b", flags=preset_flags(OPTIONS)),
        source=PresetLocationAdmission(LocationCandidateState.RESOLVED, resolved),
        # The volume found differs from the saved one: no result to slot.
        target=PresetLocationAdmission(
            LocationCandidateState.CHANGED, detail="the volume changed",
        ),
        options=OPTIONS,
    )
    slots = _CountingSlots()
    result = _invoke(_specs(_Registry(application), slots), "apply_preset", {"name": "P"})

    assert slots.stored == ["source"]
    assert result["source"]["choice_id"] is not None
    assert result["target"] == {
        "purpose": "target", "state": "changed", "choice_id": None,
        "continuation_id": None, "display": None, "location_id": None,
        "candidates": [], "detail": "the volume changed",
    }


def test_an_ambiguous_fresh_admission_makes_neither_slot_nor_continuation() -> None:
    # A clone appeared during the fresh admission: it carries its own result.
    path = "C:\\first\\Photos"
    ambiguous = LocationCandidateResult(
        LocationCandidate.literal(path), LocationCandidateState.AMBIGUOUS,
        candidates=("C:\\first", "C:\\second"),
        detail="duplicate volume identity requires a fresh explicit choice",
    )
    application = PresetApplicationView(
        "applied",
        preset=PresetView("P", "inventory", root="Photos"),
        root=PresetLocationAdmission(
            LocationCandidateState.AMBIGUOUS, ambiguous, ambiguous.candidates,
        ),
    )
    slots = _CountingSlots()
    result = _invoke(_specs(_Registry(application), slots), "apply_preset", {"name": "P"})

    assert slots.stored == []
    assert result["root"]["state"] == "ambiguous"
    assert (result["root"]["choice_id"], result["root"]["continuation_id"]) == (None, None)


def test_an_offline_or_ambiguous_preset_location_makes_no_slot() -> None:
    application = PresetApplicationView(
        "applied",
        preset=PresetView("P", "inventory", root=""),
        root=PresetLocationAdmission(
            LocationCandidateState.AMBIGUOUS, candidates=("C:\\", "D:\\"),
        ),
    )
    slots = _CountingSlots()
    result = _invoke(_specs(_Registry(application), slots), "apply_preset", {"name": "P"})

    assert slots.stored == []
    assert result["root"]["state"] == "ambiguous"
    assert result["root"]["choice_id"] is None
    assert result["root"]["continuation_id"] is None


SLOT = "slot-" + "a" * 32


@pytest.mark.parametrize(("command", "payload"), [
    ("read_presets", {"x": 1}),
    ("read_presets", None),
    ("probe_presets", {"name": "x"}),
    ("recover_presets", []),
    ("apply_preset", {}),
    ("apply_preset", {"name": 5}),
    ("apply_preset", {"name": "x" * 257}),
    # 129 code points, but 258 UTF-16 units.
    ("apply_preset", {"name": "\U0001f600" * 129}),
    ("apply_preset", {"name": "\ud800"}),
    ("apply_preset", {"name": "x", "extra": 1}),
    ("delete_preset", {"name": None}),
    ("rename_preset", {"name": "a"}),
    ("rename_preset", {"name": "a", "new_name": "x" * 257}),
    ("save_preset", {"name": "a", "kind": "inventory"}),
    ("save_preset", {"name": "a", "kind": "inventory", "root_id": "slot-1"}),
    ("save_preset", {"name": "a", "kind": "inventory", "root_id": SLOT, "options": OPTIONS_PAYLOAD}),
    ("save_preset", {"name": "a", "kind": "sync", "source_id": SLOT, "target_id": SLOT}),
    ("save_preset", {"name": "a", "kind": "sync", "source_id": SLOT, "target_id": SLOT,
                     "options": {**OPTIONS_PAYLOAD, "preservation": {
                         "preserve_ads": True, "preserve_created": True, "preserve_acl": False,
                     }}}),
    ("save_preset", {"name": "a", "kind": "mirror", "root_id": SLOT}),
    ("save_preset", {"name": "x" * 257, "kind": "inventory", "root_id": SLOT}),
])
def test_preset_payloads_are_bounded_before_the_service(command: str, payload: object) -> None:
    registry = _Registry()
    with pytest.raises(CommandPayloadError):
        _invoke(_specs(registry, FolderSlotTable()), command, payload)
    assert registry.calls == []


def test_a_name_of_exactly_256_utf16_units_reaches_the_service() -> None:
    registry = _Registry()
    name = "\U0001f600" * 128
    _invoke(_specs(registry, FolderSlotTable()), "delete_preset", {"name": name})
    assert registry.calls == [("delete_preset", name)]


def test_the_longest_preset_responses_fit_their_walls() -> None:
    # The longest relative path: no control characters, three UTF-8 bytes a unit.
    path = "\\".join(["\u4e00" * 254] * 129)[:32_767].rstrip("\\")
    name = "\U0001f600" * 64
    # The longest flags: a filter count, never filter text, keeps them small.
    flags = PresetFlagsView("additive", False, False, False, False, False, 64)
    presets = tuple(
        PresetView(f"{index:02d}" + name[2:], "sync", source=path, target=path, flags=flags)
        for index in range(32)
    )
    longest_read = _invoke(
        _specs(type("R", (), {"read_presets": lambda self: PresetsView("ready", presets)})(),
               FolderSlotTable()),
        "read_presets", {},
    )
    assert all(item["flags"]["filter_count"] == 64 for item in longest_read["presets"])
    # Measured as the bridge does: the whole success response, canonical UTF-8 JSON.
    response = {"schema_version": 1, "request_id": "0" * 32, "ok": True, "result": longest_read}
    assert len(json.dumps(
        response, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
    ).encode()) <= MAX_BRIDGE_RESPONSE_JSON_BYTES

    probe = PresetProbeView("ready", tuple(
        PresetAvailabilityView(item.name, source="unsupported_volume", target="unsupported_volume")
        for item in presets
    ))
    longest_probe = _invoke(
        _specs(type("R", (), {"probe_presets": lambda self: probe})(), FolderSlotTable()),
        "probe_presets", {},
    )
    # Measured as a small asynchronous completion is: the whole message,
    # ASCII-escaped JSON, with the longest generation.
    completion = {
        "kind": "namisync.command-completion.v1", "phase": "completion",
        "generation": 10**16 - 1, "request_id": "0" * 32, "completion_token": "0" * 32,
        "response": {**response, "result": longest_probe},
    }
    assert len(json.dumps(
        completion, ensure_ascii=True, sort_keys=True, separators=(",", ":"),
    )) <= ASYNC_SMALL_BYTES

    change = PresetChangeView(
        "set-aside", set_aside="presets.json.damaged-20261215T000000Z-999",
    )
    renamed = PresetChangeView("renamed", preset=presets[0])
    for value in (change, renamed):
        wire = _invoke(
            _specs(type("R", (), {"recover_presets": lambda self, v=value: v})(),
                   FolderSlotTable()),
            "recover_presets", {},
        )
        assert len(json.dumps(wire, ensure_ascii=True).encode()) < 1_024
