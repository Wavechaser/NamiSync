"""M2-B9a: a task's one Setup record, and the Edit setup draft made from it."""

from __future__ import annotations

import json
from dataclasses import fields, replace
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import pytest

from namisync.core.models import CapabilityProfile, VolumeEvidence, VolumeId
from namisync.interfaces.service import NamiSyncService
from namisync.interfaces.web.bridge import AdmissionGranted, BridgeDispatcher
from namisync.interfaces.web.commands import production_command_specs
from namisync.interfaces.web.drain import TaskRegistry
from namisync.interfaces.web.readiness import CommandPhase, ReadinessContext
from namisync.interfaces.web.slots import FolderSlotTable
from namisync.modules.scanner import VolumeSnapshot, WalkingScanner
from namisync.workflows import LocationCandidate, LocationCandidateResult, LocationCandidateState
from namisync.workflows.inventory import MountedVolume, PresetLocationAdmission

from tests.interfaces.web._drain_fixtures import (
    SETUP_OPTIONS, _open_saved_tasks, _publish_terminal, _registry, _release_terminal, _start, _wait_terminal_snapshot,
)


WAIT_SECONDS = 20.0
ONE, TWO, STRANGER = (VolumeId(name, "NTFS") for name in ("volume-one", "volume-two", "stranger"))
OPTIONS = replace(SETUP_OPTIONS, filters=("*.tmp", r"cache\*"), deletion_policy="additive",
                  trash_on_update=False, verify_after_execute=True)


class _Volumes:
    """Simulated volumes: which one each mount folder holds now."""

    def __init__(self, held: dict[Path, VolumeId]) -> None:
        self.held = held

    def mounted_volumes(self, volume_id, hints=()):
        return tuple(MountedVolume(str(mount), VolumeEvidence("Label", str(mount)))
                     for mount, held in self.held.items() if held == volume_id)

    def probe_root(self, root_path: str) -> None:
        next(Path(root_path).iterdir(), None)

    def resolve_root(self, path: str, **_anchor) -> str:
        return path

    def volume_snapshot(self, root: str) -> VolumeSnapshot:
        for mount, volume in self.held.items():
            if Path(root).is_relative_to(mount):
                return VolumeSnapshot(volume, VolumeEvidence("Label", str(mount)),
                                      CapabilityProfile("NTFS", 100, True, False, 32767, True, True))
        raise OSError(f"no simulated volume holds {root}")


class _Desktop:
    """The desktop's host side over real databases, driven through its bridge."""

    def __init__(self, folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.folder = folder
        self.picked = None
        # What the next scans do before they scan; the runtime takes its scanner here.
        self.before_scan = lambda: None
        scan = WalkingScanner.scan

        def scanned(scanner, root, ignores, ctx, *args, **kwargs):
            self.before_scan()
            # The walk's own stop check, made here as no walk enters a simulated volume.
            ctx.checkpoint()
            return scan(scanner, root, ignores, ctx, *args, **kwargs)

        monkeypatch.setattr(WalkingScanner, "scan", scanned)
        self.open()

    def open(self):
        self.service = NamiSyncService(self.folder / "ledger.db", self.folder / "history.db")
        self.registry = TaskRegistry(self.service)
        self.slots = FolderSlotTable()
        self.bridge = BridgeDispatcher(
            document=SimpleNamespace(require_trusted=lambda: None),
            commands=production_command_specs(
                picker=lambda: self.picked, slots=self.slots, service=self.service, registry=self.registry, cosmetics=object(),
                shell_ready=lambda _generation: None, readiness_echo=lambda _generation, _challenge: False,
            ),
            admit=lambda _name: AdmissionGranted(ReadinessContext(CommandPhase.OPEN, 7)),
        )

    def call(self, command: str, payload: object) -> dict[str, object]:
        response = self.bridge.dispatch(json.dumps({
            "schema_version": 1, "request_id": "a1" * 16, "command": command, "payload": payload,
        }))
        return response["result"] if response["ok"] else {"error": response["error"]["code"]}

    def simulate(self, held: dict[Path, VolumeId]) -> None:
        """Put these volumes where the runtime's own resolver and backend look."""

        runtime = self.service._runtime
        self.answer(runtime._mounted_volume_resolver, _Volumes(held), "mounted_volumes", "probe_root")
        self.answer(runtime._scanner_backend, _Volumes(held), "resolve_root", "volume_snapshot")

    @staticmethod
    def answer(native: object, volumes: _Volumes, *names: str) -> None:
        for name in names:
            setattr(native, name, getattr(volumes, name))

    def mount(self, name: str, *folders: str) -> Path:
        for folder in folders:
            (self.folder / name / folder).mkdir(parents=True)
        (self.folder / name).mkdir(exist_ok=True)
        return self.folder / name

    def plan(self, source: Path, target: Path, command_id: str = "4" * 32):
        return _start(self.registry, command_id, source=str(source), target=str(target), options=OPTIONS)

    def scan(self, root: Path, command_id: str = "4" * 32):
        shell = self.registry.create_task_shell(f"e{command_id[1:]}")
        return self.registry.start_setup_inventory(
            shell.task_id, LocationCandidate.literal(str(root)),
            command_id=command_id, wire_intent=("start-inventory", str(root)))

    def ended(self, start) -> str:
        return _wait_terminal_snapshot(self.registry, start.task_id, start.session_id)["session_state"]

    def record(self, start):
        return self.service._lifecycle.task_setup(start.task_id)[0]

    def setup(self, start) -> dict[str, object]:
        return self.call("read_setup", {"task_id": start.task_id})["snapshot"]

    def edit(self, start) -> dict[str, object]:
        return self.call("edit_setup", {"task_id": start.task_id})


@pytest.fixture
def desktop(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    value = _Desktop(tmp_path, monkeypatch)
    try:
        yield value
    finally:
        value.service.close()


def _fail() -> None:
    raise OSError("scan failed")


@pytest.mark.parametrize("purpose", ["source", "target", "inventory"])
@pytest.mark.parametrize("browse", [False, True], ids=["typed", "picked"])
def test_folder_choice_refuses_a_different_volume_at_the_same_path(desktop, purpose, browse):
    d = desktop
    one, two = d.mount("one", "Photos"), d.mount("two", "Copies")
    d.simulate({one: ONE, two: TWO})
    task = d.registry.create_task_shell("1" * 32)

    def choose(role):
        path = str(two / "Copies" if role == "target" else one / "Photos")
        if browse:
            d.picked = (path,)
            choice = d.call("pick_folder", {"purpose": role})
        else:
            choice = d.call("admit_location", {
                "purpose": role, "candidate": {"kind": "literal_path", "path": path, "selected_mount": None},
            })
        assert choice["state"] == "resolved"
        return choice["choice_id"]

    if purpose == "inventory":
        start, kind, key = "start_inventory", "inventory", "root_id"
        setup = {"root_id": choose(purpose)}
    else:
        start, kind, key = "start_plan", "sync", purpose + "_id"
        setup = {
            "source_id": choose("source"), "target_id": choose("target"),
            "options": d.call("read_setup_defaults", {}),
        }
    error = purpose + "_choice_changed"
    before = d.registry.list_tasks()
    d.simulate({one: ONE, two: STRANGER} if purpose == "target" else {one: STRANGER, two: TWO})
    # A fresh check on the other drive must not renew or overwrite the earlier choice.
    fresh = choose(purpose)
    assert fresh != setup[key] and choose(purpose) == fresh
    assert d.call(start, {**setup, "task_id": task.task_id, "command_id": "2" * 32}) == {"error": error}
    assert d.registry.list_tasks() == before and not d.service._dispatcher.list()
    presets = d.call("read_presets", {})
    result = d.call("save_preset", {**setup, "kind": kind, "name": "Backup"})
    assert result == {"error": error}
    assert d.call("read_presets", {}) == presets
    assert d.call("save_preset", {**setup, key: fresh, "kind": kind, "name": "Backup"})["disposition"] == "saved"


def _stopped(desktop: _Desktop, begin):
    """Start, and stop the session (M2-B10a) while its first scan is held."""

    entered, go = Event(), Event()

    def hold() -> None:
        entered.set()
        assert go.wait(WAIT_SECONDS)

    desktop.before_scan = hold
    try:
        start = begin()
        assert entered.wait(WAIT_SECONDS)
        assert desktop.call("cancel_task_session", {
            "task_id": start.task_id, "session_id": start.session_id})["accepted"] is True
    finally:
        go.set()
    return start


def _ended_as(desktop: _Desktop, kind: str, outcome: str):
    source, target = desktop.mount("source"), desktop.mount("target")
    (source / "a.txt").write_text("alpha", encoding="utf-8")
    begin = (lambda: desktop.plan(source, target)) if kind == "sync-plan" else (lambda: desktop.scan(source))
    if outcome == "failed":
        desktop.before_scan = _fail
    start = _stopped(desktop, begin) if outcome == "canceled" else begin()
    assert desktop.ended(start) == outcome
    return start


@pytest.mark.parametrize("outcome", ("canceled", "failed"))
def test_released_session_without_a_plan_cannot_be_opened_or_executed(desktop, outcome):
    start = _ended_as(desktop, "sync-plan", outcome)
    _release_terminal(desktop.registry, start.task_id, start.session_id)
    before = desktop.registry.list_tasks()
    assert desktop.call("open_plan_view", {"task_id": start.task_id}) == {"error": "task_unavailable"}
    assert desktop.call("start_execution", {
        "task_id": start.task_id, "request_id": start.request_id, "command_id": "5" * 32,
        "expected_revision": 0, "destructive_acknowledged": True,
    }) == {"error": "task_unavailable"}
    assert desktop.registry.list_tasks() == before


def _filter_setup(desktop, filters):
    setup = {"options": {**desktop.call("read_setup_defaults", {}), "filters": filters}}
    for purpose in ("source", "target"):
        desktop.picked = (str(desktop.mount(purpose)),)
        setup[purpose + "_id"] = desktop.call("pick_folder", {"purpose": purpose})["choice_id"]
    return setup


def test_prepare_and_start_at_all_three_filter_limits(desktop):
    task = desktop.registry.create_task_shell("6" * 32)
    # 64 patterns and 16,384 UTF-8 bytes before canonicalization.
    setup = _filter_setup(desktop, ["é" * 512] + ["x" * 244] * 62 + ["y" * 232])
    assert "filters" in desktop.call("prepare_setup", {"options": setup["options"]})
    start = desktop.call("start_plan", {**setup, "task_id": task.task_id, "command_id": "7" * 32})
    assert start["task_id"] == task.task_id
    assert desktop.ended(SimpleNamespace(**start)) == "completed"


@pytest.mark.parametrize("filters", [["a"] * 65, ["é" * 512 + "x"], ["a" * 1024] * 16 + ["b"]])
def test_over_limit_setup_refuses_prepare_start_and_replace_without_admission(desktop, filters):
    old = _ended_as(desktop, "sync-plan", "failed")
    _release_terminal(desktop.registry, old.task_id, old.session_id)
    blank = desktop.registry.create_task_shell("6" * 32)
    setup = _filter_setup(desktop, filters)
    before = desktop.registry.list_tasks()
    refused = {"error": "planning_refused"}
    assert desktop.call("prepare_setup", {"options": setup["options"]}) == refused
    assert desktop.call("start_plan", {
        **setup, "task_id": blank.task_id, "command_id": "7" * 32,
    }) == refused
    assert desktop.call("replace_task", {
        "task_id": old.task_id, "session_id": old.session_id, "command_id": "8" * 32,
        "setup": setup, "accept_loss": False,
    }) == refused
    assert desktop.registry.list_tasks() == before


@pytest.mark.parametrize("outcome", ("completed", "canceled", "failed"))
@pytest.mark.parametrize("kind", ("sync-plan", "inventory"))
def test_the_record_outlives_whatever_its_session_came_to(
    desktop: _Desktop, kind: str, outcome: str,
) -> None:
    start = _ended_as(desktop, kind, outcome)
    folders = ("source", "target") if kind == "sync-plan" else ("source",)

    # Read before the page releases the session and after: the same record.
    for release in (False, True):
        if release:
            _release_terminal(desktop.registry, start.task_id, start.session_id)
        record = desktop.record(start)
        assert (record.task_kind, record.options) == (kind, OPTIONS if kind == "sync-plan" else None)
        # Volume identity and path only: no mount, no drive letter, no ledger id.
        assert [field.name for field in fields(record)] == [
            "task_kind", "folders", "options", "browse_id", "comparison_family", "browse",
        ]
        assert record.browse_id is record.browse is None
        for name, folder in zip(folders, record.folders, strict=True):
            assert [field.name for field in fields(folder)] == ["volume_id", "relative_path"]
            assert type(folder.volume_id) is VolumeId
            assert folder.relative_path.endswith(name) and ":" not in folder.relative_path

        shown = desktop.setup(start)
        assert (shown["setup_state"], shown["can_edit"]) == ("frozen", True)
        # Only a produced plan can be planned again; the draft needs none.
        assert (shown["plan_again"] is not None) == (kind == "sync-plan" and outcome == "completed")
        draft = desktop.edit(start)
        roles = ("source", "target") if kind == "sync-plan" else ("root",)
        assert [draft[role]["state"] for role in roles] == ["resolved"] * len(roles)
        assert [draft[role]["display"] for role in roles] == [str(desktop.folder / name) for name in folders]
        assert (draft["task_id"], draft["task_kind"]) == (start.task_id, kind)
        assert draft["options"] == shown["options"]


def test_a_later_session_keeps_the_record(desktop: _Desktop) -> None:
    # Of the task's sessions only the first brings a record; the next brings none.
    start = _ended_as(desktop, "inventory", "completed")
    _release_terminal(desktop.registry, start.task_id, start.session_id)
    record = desktop.record(start)
    view = desktop.registry.open_inventory_view(start.task_id)
    refreshed = desktop.registry.refresh_inventory(
        start.task_id, start.request_id, expected_revision=view["view_revision"], node_id=None,
        command_id="5" * 32, wire_intent=("refresh",))
    assert refreshed.session_id != start.session_id
    assert desktop.ended(refreshed) == "completed"

    assert desktop.record(start) is record
    assert desktop.edit(start)["root"]["state"] == "resolved"


def test_the_record_goes_with_its_task(desktop: _Desktop) -> None:
    start = desktop.scan(desktop.mount("source"))
    desktop.ended(start)
    _release_terminal(desktop.registry, start.task_id, start.session_id)
    assert desktop.registry.close_task(start.task_id, start.session_id).task_id == start.task_id

    assert desktop.edit(start) == {"error": "task_unavailable"}
    assert start.task_id not in desktop.service._lifecycle._tasks


def test_every_setting_reaches_the_draft(desktop: _Desktop) -> None:
    start = desktop.plan(desktop.mount("source"), desktop.mount("target"))
    desktop.ended(start)
    assert desktop.edit(start)["options"] == {
        "filters": ["*.tmp", r"cache\*"], "deletion_policy": "additive", "trash_on_update": False,
        "preservation": {"preserve_ads": False,
                         "preserve_created": OPTIONS.preservation.preserve_created,
                         "preserve_acl": OPTIONS.preservation.preserve_acl},
        "propagate_source_casing": OPTIONS.propagate_source_casing, "verify_after_execute": True,
    }


def test_the_draft_is_offered_as_soon_as_the_page_can_see_the_end(desktop: _Desktop) -> None:
    # The terminal event reaches the page before the record the release needs.
    start = desktop.scan(desktop.mount("source"))
    desktop.ended(start)
    task = desktop.registry._tasks[start.task_id]
    with task.condition:
        task.terminal_record = None
    assert task.terminal_event is not None
    assert desktop.setup(start)["can_edit"] is True


def test_the_draft_plan_again_and_its_readiness_read_one_record(desktop: _Desktop) -> None:
    # The kept plan's request still names the folders it was reviewed at. Were
    # any of the three to read those instead, it would not follow this record.
    start = desktop.plan(desktop.mount("source"), desktop.mount("target"))
    assert desktop.ended(start) == "completed"
    _release_terminal(desktop.registry, start.task_id, start.session_id)
    record = desktop.record(start)
    moved = desktop.mount("moved")
    source = record.folders[0]
    changed = replace(record, folders=(
        replace(source, relative_path=f"{source.relative_path.rpartition('source')[0]}moved"), record.folders[1],
    ), options=replace(OPTIONS, filters=("*.log",)))
    desktop.service._lifecycle._tasks[start.task_id].setup = changed

    draft = desktop.edit(start)
    assert (draft["source"]["display"], draft["options"]["filters"]) == (str(moved), ["*.log"])

    again = desktop.registry.start_plan_again(
        start.task_id, source_mount=None, target_mount=None,
        command_id="5" * 32, wire_intent=("plan-again", start.task_id, None, None))
    assert desktop.ended(again) == "completed"
    request = desktop.service._runtime.get_plan(again.request_id).request
    assert (request.source_path, request.options.filters.patterns) == (str(moved), ("*.log",))
    # The new task's own record is the one it was planned from.
    assert desktop.record(again) == changed

    moved.rmdir()
    assert desktop.setup(start)["plan_again"]["source_state"] == "missing"


@pytest.fixture
def stopped_scan(desktop: _Desktop):
    """A scan of volume one's Photos, stopped (M2-B10a) before it recorded anything."""

    old = desktop.mount("old", "Photos")
    desktop.simulate({old: ONE})
    start = _stopped(desktop, lambda: desktop.scan(old / "Photos"))
    assert desktop.ended(start) == "canceled"
    _release_terminal(desktop.registry, start.task_id, start.session_id)
    record = desktop.record(start)
    assert [(folder.volume_id, folder.relative_path) for folder in record.folders] == [(ONE, "Photos")]
    return SimpleNamespace(start=start, old=old, root=lambda: desktop.edit(start)["root"])


def test_a_stopped_scan_finds_its_folder_at_a_reassigned_letter(desktop, stopped_scan) -> None:
    new = desktop.mount("new", "Photos")
    # Another volume has the old letter, with a folder of the same name.
    desktop.simulate({stopped_scan.old: STRANGER, new: ONE})

    root = stopped_scan.root()
    assert (root["state"], root["display"]) == ("resolved", str(new / "Photos"))
    # The choice is a fresh literal folder: no ledger id to outlive a restore.
    chosen = desktop.slots.resolve(root["choice_id"], purpose="inventory")
    assert chosen == replace(LocationCandidate.literal(str(new / "Photos")), expected_location=(ONE, "Photos"))
    assert root["location_id"] is None


def test_a_volume_swapped_after_opening_edit_setup_cannot_replace_the_task(desktop, stopped_scan):
    root = stopped_scan.root()
    start = stopped_scan.start
    before = desktop.registry.list_tasks()
    desktop.simulate({stopped_scan.old: STRANGER})
    assert desktop.call("replace_task", {
        "task_id": start.task_id, "session_id": start.session_id, "setup": {"root_id": root["choice_id"]},
        "command_id": "c" * 32, "accept_loss": False,
    }) == {"error": "inventory_choice_changed"}
    assert desktop.registry.list_tasks() == before and not desktop.service._dispatcher.list()


def test_reopened_canceled_scan_resolves_only_on_demand_and_never_by_old_letter(desktop):
    d = desktop
    d.service.initialize_database_contracts()
    path = d.folder / "recovery.db"
    _open_saved_tasks(d.service, d.registry, path)
    old = d.mount("old", "Photos")
    d.simulate({old: ONE})
    start = _stopped(d, lambda: d.scan(old / "Photos"))
    assert d.ended(start) == "canceled"
    _release_terminal(d.registry, start.task_id, start.session_id)
    d.service.close()
    d.open()
    store = _open_saved_tasks(d.service, d.registry, path)
    before = store.read()
    d.simulate({old: STRANGER})
    shown = d.setup(start)
    assert shown["root"] == {"display": "Photos on volume volume-one"} and shown["can_edit"]
    assert d.edit(start)["root"]["state"] == "offline"
    new, clone = d.mount("new", "Photos"), d.mount("clone", "Photos")
    d.simulate({old: STRANGER, new: ONE, clone: ONE})
    assert d.edit(start)["root"]["state"] == "ambiguous"
    for index, held in enumerate(({old: STRANGER}, {new: ONE, clone: ONE})):
        d.simulate(held)
        assert d.call("replace_task", {
            "task_id": start.task_id, "session_id": start.session_id, "setup": None,
            "command_id": f"{index:032x}", "accept_loss": False,
        }) == {"error": "planning_refused"}
    d.simulate({old: STRANGER, new: ONE})
    root = d.edit(start)["root"]
    chosen = d.slots.resolve(root["choice_id"], purpose="inventory")
    assert chosen == replace(LocationCandidate.literal(str(new / "Photos")), expected_location=(ONE, "Photos"))
    assert d.setup(start) == shown and not d.service._dispatcher.list() and store.read() == before


@pytest.mark.parametrize("taken", (False, True), ids=("unplugged", "another-volume-at-its-letter"))
def test_an_offline_volume_stays_offline(desktop, stopped_scan, taken: bool) -> None:
    desktop.simulate({stopped_scan.old: STRANGER} if taken else {})

    root = stopped_scan.root()
    assert (root["state"], root["choice_id"], root["continuation_id"]) == ("offline", None, None)
    # Shown as the task started on it, and nothing else is offered in its place.
    assert (root["display"], root["candidates"]) == (str(stopped_scan.old / "Photos"), [])
    assert root["location_id"] is None


def test_a_volume_swapped_in_while_it_is_admitted_is_changed(desktop, stopped_scan) -> None:
    # The mount list still names the saved volume; the mount holds another one.
    desktop.answer(desktop.service._runtime._scanner_backend,
                   _Volumes({stopped_scan.old: STRANGER}), "volume_snapshot")
    listed = MountedVolume(str(stopped_scan.old), VolumeEvidence("Label", str(stopped_scan.old)))
    desktop.service._runtime._mounted_volume_resolver.mounted_volumes = lambda _id, hints=(): (listed,)

    root = stopped_scan.root()
    assert (root["state"], root["choice_id"]) == ("changed", None)


def test_a_volume_unplugged_while_it_is_admitted_still_names_its_folder(desktop, stopped_scan) -> None:
    # Found where it is mounted, then gone from the mounts before it is bound.
    listed = [(MountedVolume(str(stopped_scan.old), VolumeEvidence("Label", str(stopped_scan.old))),)]
    desktop.service._runtime._mounted_volume_resolver.mounted_volumes = (
        lambda _id, hints=(): listed.pop() if listed else ())

    root = stopped_scan.root()
    assert (listed, root["state"], root["choice_id"]) == ([], "offline", None)
    assert root["display"] == str(stopped_scan.old / "Photos")


def test_a_refusal_that_names_no_path_still_shows_the_folder(desktop, stopped_scan) -> None:
    refused = LocationCandidateResult(
        LocationCandidate.literal(str(stopped_scan.old)), LocationCandidateState.INVALID_PATH, detail="too long")
    desktop.service._runtime.admit_saved_location = lambda *_folder: PresetLocationAdmission(
        refused.state, refused, (), refused.detail)

    root = stopped_scan.root()
    assert (root["state"], root["choice_id"]) == ("invalid_path", None)
    assert root["display"] == str(stopped_scan.old / "Photos")


def test_a_volume_at_two_mounts_is_ambiguous(desktop, stopped_scan) -> None:
    clone = desktop.mount("clone", "Photos")
    desktop.simulate({stopped_scan.old: ONE, clone: ONE})

    root = stopped_scan.root()
    assert (root["state"], root["choice_id"], root["continuation_id"]) == ("ambiguous", None, None)
    assert set(root["candidates"]) == {str(stopped_scan.old), str(clone)}


def test_a_folder_gone_from_its_volume_is_missing(desktop, stopped_scan) -> None:
    (stopped_scan.old / "Photos").rmdir()

    root = stopped_scan.root()
    assert (root["state"], root["choice_id"]) == ("missing", None)
    assert root["display"] == str(stopped_scan.old / "Photos")


def test_each_side_of_a_pair_is_found_on_its_own(desktop: _Desktop) -> None:
    one, two = desktop.mount("one", "Photos"), desktop.mount("two", "Copy")
    desktop.simulate({one: ONE, two: TWO})
    desktop.before_scan = _fail
    start = desktop.plan(one / "Photos", two / "Copy")
    assert desktop.ended(start) == "failed"

    moved = desktop.mount("moved", "Photos")
    desktop.simulate({moved: ONE})
    draft = desktop.edit(start)
    assert (draft["source"]["state"], draft["source"]["display"]) == ("resolved", str(moved / "Photos"))
    assert (draft["target"]["state"], draft["target"]["display"]) == ("offline", str(two / "Copy"))
    assert draft["root"] is None


def test_opening_the_draft_changes_nothing_of_the_task(desktop: _Desktop) -> None:
    source = desktop.mount("source")
    (source / "a.txt").write_text("alpha", encoding="utf-8")
    start = desktop.plan(source, desktop.mount("target"))
    assert desktop.ended(start) == "completed"
    _release_terminal(desktop.registry, start.task_id, start.session_id)
    review = desktop.call("open_plan_view", {"task_id": start.task_id})
    window = {"task_id": start.task_id, "expected_revision": review["view_revision"], "offset": 0, "limit": 256}

    def facts():
        lifecycle = desktop.service._lifecycle
        return (
            desktop.registry.list_tasks(), desktop.call("get_plan_window", window),
            desktop.service.preview_selection(start.request_id), dict(lifecycle._sessions),
            dict(desktop.service._dispatcher._leases), desktop.service.list_history(), desktop.setup(start),
        )

    before = facts()
    assert "error" not in before[1]
    assert desktop.edit(start)["source"]["state"] == "resolved"
    assert facts() == before


def test_only_a_started_task_whose_session_ended_can_be_edited() -> None:
    registry, service = _registry()
    service.read_setup_options = lambda: SETUP_OPTIONS
    shell = registry.create_task_shell("9" * 32)
    assert registry.read_task_setup(shell.task_id).can_edit is False

    registry, service = _registry()
    admitted: list[str] = []
    service.admit_task_setup = lambda task_id: admitted.append(task_id) or "draft"
    start = _start(registry)

    def refused() -> bool:
        with pytest.raises(Exception, match="task Setup cannot be edited now"):
            registry.edit_task_setup(start.task_id)
        return registry.read_task_setup(start.task_id).can_edit is False and admitted == []

    assert refused()  # planning
    _publish_terminal(registry, start)
    assert registry.read_task_setup(start.task_id).can_edit is True
    assert registry.edit_task_setup(start.task_id)[0] == "draft"
    admitted.clear()

    _release_terminal(registry, start.task_id, start.session_id)
    assert registry.read_task_setup(start.task_id).can_edit is True
    execution = registry.start_execution(
        start.task_id, request_id=start.request_id, expected_revision=0, destructive_acknowledged=False,
        command_id="5" * 32, wire_intent=(start.task_id, start.request_id, 0, False),
    )
    assert execution.session_id != start.session_id
    assert refused()  # a run, paused or not, has not ended

    registry, service = _registry()
    service.admit_task_setup = lambda task_id: admitted.append(task_id) or "draft"
    start = _start(registry)
    _publish_terminal(registry, start)
    assert registry.read_task_setup(start.task_id).can_edit is True
    registry._tasks[start.task_id].retiring = True  # its close has begun
    assert refused()


@pytest.mark.parametrize("payload", (
    {}, {"task_id": None}, {"task_id": "task-1"}, {"task_id": "task-" + "a" * 32, "source_mount": "C:\\"},
))
def test_the_command_takes_a_task_and_nothing_else(desktop: _Desktop, payload: object) -> None:
    assert desktop.call("edit_setup", payload) == {"error": "invalid_payload"}
