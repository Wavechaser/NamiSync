from __future__ import annotations

from dataclasses import replace
from threading import Event, Thread
from time import monotonic, sleep

import pytest

from namisync.core.session import SessionState
from namisync.interfaces.service import NamiSyncService
from namisync.interfaces.web import drain as drain_module
from namisync.interfaces.web.drain import ObservationConflictError
from namisync.interfaces.task_port import (
    TaskIntentConflictError,
    TaskStartView,
    TaskUnavailableError,
)
from namisync.modules.scanner import WalkingScanner
from namisync.workflows import LocationCandidate, PlanSortColumn, SortDirection
from namisync.workflows.views import SessionEventView
from tests.interfaces.web._drain_fixtures import (
    SETUP_OPTIONS,
    _TERMINAL_SECONDS,
    _wait_terminal_snapshot,
    _release_terminal,
    _event,
    _inventory_read_registry,
    _make_registry,
    _publish_terminal,
    _record,
    _start,
    _wait_terminal,
)


@pytest.mark.parametrize(("paths", "roots", "kind", "path"), [
    ((), (), "location", None),
    (("one.txt",), (), "item", "one.txt"),
    ((), ("folder",), "folder", "folder"),
    (("one.txt", "two.txt"), (), "selection", None),
    ((), ("folder", "other"), "selection", None),
    (("one.txt",), ("folder",), "selection", None),
])
def test_inventory_summary_carries_bounded_producing_scope(paths, roots, kind, path):
    registry, service, start, projection = _inventory_read_registry(
        selected_paths=paths, subtree_roots=roots)
    _release_terminal(registry, start.task_id, start.session_id)
    assert registry.open_inventory_view(start.task_id)["scan_scope"] == {"kind": kind, "path": path}


@pytest.mark.parametrize("copied", [False, True])
def test_inventory_anchor_admits_only_current_ordinary_scope_without_reads_or_binding(copied):
    from namisync.interfaces.web.drain import _InventoryIntegrityState
    from namisync.workflows import CopiedSubjectScope
    registry, service, start, projection = _inventory_read_registry(path=r"folder\one.txt")
    _release_terminal(registry, start.task_id, start.session_id)
    view = registry.open_inventory_view(start.task_id)
    task = registry._tasks[start.task_id]
    task.session_id, task.request_id, task.session_kind = "8" * 32, "9" * 32, "verify"
    task.session_released = False
    ordinary = _InventoryIntegrityState("verify", 1, frozenset({"1"}),
        request_id=task.request_id, session_id=task.session_id,
        copied_scope=CopiedSubjectScope((r"FOLDER\ONE.TXT",)) if copied else None)
    task.ordinary_integrity = ordinary
    before = (service.projection_calls, list(service.detail_calls), dict(ordinary.path_rows), dict(ordinary.row_paths))
    payload = dict(session_id=task.session_id, expected_revision=view["view_revision"], item_id="1:1")
    assert registry.get_inventory_anchor(start.task_id, **payload)["node_id"] == projection.node_id_by_row_id["1"]
    assert registry.get_inventory_anchor(start.task_id, **{**payload, "session_id": start.session_id})["disposition"] == "conflict"
    assert registry.get_inventory_anchor(start.task_id, **{**payload, "expected_revision": 99})["disposition"] == "conflict"
    with pytest.raises(ValueError, match="location"):
        registry.get_inventory_anchor(start.task_id, **{**payload, "item_id": "2:1"})
    if copied:
        assert registry.get_inventory_anchor(start.task_id, **{**payload, "item_id": "1:2"})["index"] is None
        ordinary.path_rows["FOLDER\\ONE.TXT"] = "2"
        with pytest.raises(ValueError, match="copied scope"):
            registry.get_inventory_anchor(start.task_id, **payload)
        ordinary.path_rows.clear()
    else:
        with pytest.raises(ValueError, match="selected scope"):
            registry.get_inventory_anchor(start.task_id, **{**payload, "item_id": "1:2"})
    assert (service.projection_calls, service.detail_calls, ordinary.path_rows, ordinary.row_paths) == before


def test_inventory_read_open_waits_for_release_then_windows_need_no_full_reread():
    registry, service, start, projection = _inventory_read_registry()
    with pytest.raises(TaskUnavailableError):
        registry.open_inventory_view(start.task_id)
    assert service.projection_calls == 0
    _release_terminal(registry, start.task_id, start.session_id)
    summary = registry.open_inventory_view(start.task_id)
    assert not summary["scan_complete"] and summary["warning_count"] == 1
    assert registry.open_inventory_view(start.task_id) == {**summary, "disposition": "current"}
    for offset in range(3):
        assert len(registry.get_inventory_window(start.task_id, expected_revision=0, offset=offset, limit=1)["rows"]) <= 1
    node = projection.node_id_by_row_id["1"]
    nominated = registry.get_inventory_window(start.task_id, expected_revision=0, offset=2,
                                              limit=1, anchor_node_id=node)
    full = registry.get_inventory_window(start.task_id, expected_revision=0, offset=0, limit=256)
    assert nominated["anchor_node_id"] == node
    assert nominated["anchor_visible_index"] == next(
        row["visible_index"] for row in full["rows"] if row["node_id"] == node)
    detail = registry.get_inventory_detail(start.task_id, expected_revision=0, node_id=node)
    assert detail["detail"]["attestation"]["content"]["provenance"] == "copy"
    assert service.detail_calls == [(1, "1")] and service.projection_calls == 1
    warning = next(node for node in projection.nodes if node.warning)
    warning_detail = registry.get_inventory_detail(start.task_id, expected_revision=0, node_id=warning.node_id)
    assert warning_detail["detail"] is None
    assert warning_detail["snapshot"] == {"path": warning.warning.rel_path,
        "warning": {"code": warning.warning.code.value, "detail": warning.warning.detail}}
    stale = registry.get_inventory_detail(start.task_id, expected_revision=1, node_id=warning.node_id)
    assert stale["disposition"] == "conflict" and stale["snapshot"] is None
    with pytest.raises(ValueError, match="synthetic inventory root"):
        registry.get_inventory_detail(start.task_id, expected_revision=0, node_id=projection.nodes[0].node_id)
    assert service.detail_calls == [(1, "1")]
    registry.close_task(start.task_id, start.session_id)
    assert registry._inventory_views == {}


@pytest.mark.parametrize("blocked", ["dirty", "loading", "unreleased", "prior-publication"])
def test_inventory_selection_requires_current_settled_publication(blocked):
    registry, service, start, projection = _inventory_read_registry()
    _release_terminal(registry, start.task_id, start.session_id)
    registry.open_inventory_view(start.task_id)
    task = registry._tasks[start.task_id]
    if blocked == "dirty":
        task.inventory_view_dirty = True
    elif blocked == "loading":
        task.inventory_view_loading = True
    elif blocked == "unreleased":
        task.session_released = False
    else:
        task.request_id = "f" * 32
    with pytest.raises(TaskUnavailableError):
        registry.set_inventory_selection(start.task_id, start.request_id,
            expected_revision=0, node_id=None, selected=True)
    with pytest.raises(TaskUnavailableError):
        registry.set_inventory_highlighted_selection(start.task_id, start.request_id,
            expected_revision=0, expected_highlight_revision=0, selected=True)
    rows = registry.get_inventory_window(start.task_id, expected_revision=0, offset=0, limit=256)["rows"]
    assert rows and all(row["selection"] == "none" for row in rows)


@pytest.mark.parametrize(("activity", "new_scan", "current_scan"), [
    ("inventory", True, True),
    ("inventory", False, True),
    ("inventory", True, False),
    ("verify", True, True),
    ("baseline", True, True),
    ("rebaseline", True, True),
])
def test_inventory_selection_initializes_once_and_preserves_empty_choices(activity, new_scan, current_scan):
    registry, service, start, projection = _inventory_read_registry()
    task = registry._tasks[start.task_id]
    task.session_kind = "inventory"
    _release_terminal(registry, start.task_id, start.session_id)
    initial = registry.open_inventory_view(start.task_id)
    assert initial["selected_file_count"] == 1
    cleared = registry.set_inventory_selection(start.task_id, start.request_id,
        expected_revision=0, node_id=None, selected=False)
    original = service.get_task_inventory_projection
    _, details = original(start.task_id, start.request_id)
    request_id = "f" * 32 if new_scan else start.request_id
    scan_id = request_id if current_scan else start.request_id
    service.get_task_inventory_projection = lambda *args: (projection, replace(details, request_id=scan_id))
    task.session_kind, task.request_id = activity, request_id
    task.generation += 1
    task.inventory_view_dirty = True
    published = registry.open_inventory_view(start.task_id)
    assert published["selected_file_count"] == 0
    assert published["view_revision"] == cleared["view_revision"] + 1
    assert registry.open_inventory_view(start.task_id)["selected_file_count"] == 0


def test_inventory_real_integrity_and_refresh_preserve_subset_missing_and_new_files(tmp_path):
    from namisync.interfaces.service import NamiSyncService
    from namisync.workflows import LocationCandidate
    root = tmp_path / "files"
    root.mkdir()
    (root / "one.bin").write_bytes(b"one")
    (root / "two.bin").write_bytes(b"two")
    with NamiSyncService(tmp_path / "ledger.db", tmp_path / "history.db") as service:
        service.initialize_database_contracts()
        registry = _make_registry(service, snapshot_wait=0.1)
        def finish(start):
            _wait_terminal(service._dispatcher, start.session_id)
            _wait_terminal_snapshot(registry, start.task_id, start.session_id)
            _release_terminal(registry, start.task_id, start.session_id)
            return registry.open_inventory_view(start.task_id)
        shell = registry.create_task_shell("1" * 32)
        scan = registry.start_setup_inventory(shell.task_id, LocationCandidate.literal(str(root)),
            command_id="2" * 32, wire_intent=("inventory", str(root)))
        summary = finish(scan)
        assert summary["selected_file_count"] == 2
        rows = registry.get_inventory_window(scan.task_id, expected_revision=0, offset=0, limit=256)["rows"]
        subset = registry.set_inventory_selection(scan.task_id, scan.request_id,
            expected_revision=0, node_id=rows[0]["node_id"], selected=False)
        assert subset["selected_file_count"] == 1
        baseline = registry.start_inventory_integrity(scan.task_id, scan.request_id,
            expected_revision=subset["view_revision"], mode="baseline", accept_current_evidence=False,
            command_id="3" * 32, wire_intent=("baseline",))
        baselined = finish(baseline)
        assert baselined["scan_request_id"] != summary["scan_request_id"]
        assert baselined["selected_file_count"] == 1
        (root / "one.bin").unlink()
        (root / "two.bin").unlink()
        (root / "new.bin").write_bytes(b"new")
        refresh = registry.refresh_inventory(scan.task_id, baseline.request_id,
            expected_revision=baselined["view_revision"], node_id=None,
            command_id="4" * 32, wire_intent=("refresh",))
        refreshed = finish(refresh)
        assert refreshed["selected_file_count"] == 1
        assert refreshed["scan_request_id"] == refresh.request_id
        fresh_rows = registry.get_inventory_window(scan.task_id,
            expected_revision=refreshed["view_revision"], offset=0, limit=256)["rows"]
        assert {row["display"]: (row["presence"], row["selection"]) for row in fresh_rows} == {
            "one.bin": ("missing", "none"), "two.bin": ("missing", "all"),
            "new.bin": ("present", "none"),
        }
        registry.close_task(scan.task_id, refresh.session_id)


@pytest.mark.parametrize("visited", [True, False])
def test_saved_rebaseline_never_expands_a_disappeared_selection(tmp_path, visited):
    from tests.interfaces.web._drain_fixtures import _open_saved_tasks, _queue_blocked
    root = tmp_path / "files"
    root.mkdir()
    for name in ("a", "b"):
        (root / name).write_bytes(b"data")
    ledger, history, path = (tmp_path / name for name in ("ledger.db", "history.db", "recovery.db"))
    with NamiSyncService(ledger, history) as service:
        service.initialize_database_contracts()
        registry = _make_registry(service)
        _open_saved_tasks(service, registry, path)
        shell = registry.create_task_shell("1"*32)
        scan = registry.start_setup_inventory(shell.task_id, LocationCandidate.literal(str(root)),
            command_id="2"*32, wire_intent=("inventory",))
        _wait_terminal_snapshot(registry, scan.task_id, scan.session_id)
        _release_terminal(registry, scan.task_id, scan.session_id)
        view = registry.open_inventory_view(scan.task_id)
        rows = registry.get_inventory_window(
            scan.task_id, expected_revision=view["view_revision"], offset=0, limit=128,
        )["rows"]
        subset = registry.set_inventory_selection(
            scan.task_id, scan.request_id, expected_revision=view["view_revision"],
            node_id=rows[0]["node_id"], selected=False,
        )
        with _queue_blocked(service):
            run = registry.start_inventory_integrity(
                scan.task_id, scan.request_id, expected_revision=subset["view_revision"],
                mode="rebaseline", accept_current_evidence=True,
                command_id="3"*32, wire_intent=("rebaseline",),
            )
            assert registry.control_all_tasks("pause").held == 1
        registry.begin_close()
    (root / rows[1]["display"]).unlink()
    with NamiSyncService(ledger, history) as service:
        registry = _make_registry(service)
        _open_saved_tasks(service, registry, path)
        with _queue_blocked(service) as entered:
            if visited:
                assert registry.open_inventory_view(scan.task_id)["selected_file_count"] == 1
                assert registry.control_integrity(scan.task_id, run.session_id, "resume").accepted
            else:
                assert registry.control_all_tasks("resume").resumed == 1
            assert entered.wait(5)
            assert registry.open_inventory_view(scan.task_id)["selected_file_count"] == 1
            checkpoint = service._dispatcher.get(run.session_id).checkpoint
            assert checkpoint.selected_paths == (rows[1]["display"],)
        _wait_terminal_snapshot(registry, run.task_id, run.session_id)
        _release_terminal(registry, run.task_id, run.session_id)
        result = service.read_task_inventory_integrity(scan.task_id)
        assert all(item.path == rows[1]["display"] for item in result.items)
        assert not any(row.attestation for row in service._runtime.list_inventory(checkpoint.binding.location_id))


def test_inventory_selection_real_scan_release_view_and_close(tmp_path):
    from namisync.interfaces.service import SessionObserver, _dispatcher
    from namisync.workflows import LocationCandidate
    from _inventory_fixtures import _Resolver, _Scanner, _file, _runtime
    from _service_fixtures import make_service

    mount = tmp_path / "mount"
    (mount / "managed" / "folder").mkdir(parents=True)
    scanner = _Scanner(mount, (_file(r"folder\one.bin", 1), _file("outside.bin", 2)))
    runtime, location_id = _runtime(tmp_path, _Resolver(mount), scanner, {})
    dispatcher = _dispatcher(runtime)
    service = make_service(runtime=runtime, dispatcher=dispatcher, observer=SessionObserver(dispatcher))
    registry = _make_registry(service, snapshot_wait=0.1)
    try:
        shell = registry.create_task_shell("1" * 32)
        start = registry.start_setup_inventory(shell.task_id,
            LocationCandidate.remembered(location_id, selected_mount=str(mount)),
            command_id="2" * 32, wire_intent=("inventory", "root"))
        _wait_terminal(dispatcher, start.session_id)
        _wait_terminal_snapshot(registry, start.task_id, start.session_id)
        _release_terminal(registry, start.task_id, start.session_id)
        assert registry.open_inventory_view(start.task_id)["selected_file_count"] == 2
        cleared = registry.set_inventory_selection(start.task_id, start.request_id,
            expected_revision=0, node_id=None, selected=False)
        assert cleared["selected_file_count"] == 0
        result = registry.set_inventory_selection(start.task_id, start.request_id,
            expected_revision=1, node_id=None, selected=True)
        assert result["selected_file_count"] == 2 and result["selection"] == "all"
        assert len(scanner.calls) == 1
        assert registry.get_inventory_window(start.task_id,
            expected_revision=0, offset=0, limit=256)["disposition"] == "conflict"
        rows = registry.get_inventory_window(start.task_id,
            expected_revision=2, offset=0, limit=256)["rows"]
        assert all(row["selection"] == "all" for row in rows)
        assert registry.set_inventory_selection(start.task_id, start.request_id,
            expected_revision=0, node_id=None, selected=False)["disposition"] == "conflict"
        folder = next(row for row in rows if row["is_container"])
        highlighted = registry.mutate_inventory_highlight(start.task_id,
            expected_view_revision=2, expected_highlight_revision=0,
            gesture="replace", node_id=folder["node_id"])
        assert highlighted["highlighted_count"] == 1 and highlighted["selected_file_count"] == 2
        assert registry.set_inventory_highlighted_selection(start.task_id, start.request_id,
            expected_revision=2, expected_highlight_revision=0, selected=False)["disposition"] == "conflict"
        selected = registry.set_inventory_highlighted_selection(start.task_id, start.request_id,
            expected_revision=2, expected_highlight_revision=1, selected=False)
        assert selected["selected_file_count"] == 1 and selected["highlighted_count"] == 1
        assert registry.get_inventory_window(start.task_id,
            expected_revision=3, offset=0, limit=256)["rows"][0]["highlighted"]
        registry.close_task(start.task_id, start.session_id)
        assert registry._inventory_views == {}
    finally:
        service.close()


def test_inventory_structural_folder_detail_uses_guarded_snapshot_without_ledger_read():
    registry, service, start, projection = _inventory_read_registry(path=r"Parent\Nested\file.txt")
    _release_terminal(registry, start.task_id, start.session_id)
    registry.open_inventory_view(start.task_id)
    folder = next(node for node in projection.nodes if node.rel_path == r"Parent\Nested")
    value = registry.get_inventory_detail(start.task_id, expected_revision=0, node_id=folder.node_id)
    assert value["detail"] is None and value["snapshot"] == {"path": r"Parent\Nested", "warning": None}
    stale = registry.get_inventory_detail(start.task_id, expected_revision=1, node_id=folder.node_id)
    assert stale["disposition"] == "conflict" and stale["snapshot"] is None and stale["detail"] is None
    assert service.detail_calls == []


@pytest.mark.parametrize("change", ["removed", "renamed", "generation", "view", "close"])
def test_inventory_current_detail_refuses_stale_location_path_and_view(change):
    registry, service, start, projection = _inventory_read_registry()
    _release_terminal(registry, start.task_id, start.session_id)
    registry.open_inventory_view(start.task_id)
    node_id = projection.node_id_by_row_id["1"]
    if change == "removed":
        service.detail = None
    elif change == "renamed":
        service.detail["row"]["path_key"] = "MOVED.TXT"
    elif change == "generation":
        service.before_detail = lambda: setattr(registry._tasks[start.task_id], "generation", 10)
    elif change == "view":
        service.before_detail = lambda: registry.update_inventory_view(start.task_id,
            expected_revision=0, search_query="one", filters=frozenset(),
            sort_column=PlanSortColumn.PATH, sort_direction=SortDirection.ASCENDING,
            collapse_node_id=None, collapsed=None)
    else:
        service.before_detail = lambda: registry.close_task(start.task_id, start.session_id)
    if change == "close":
        with pytest.raises(TaskUnavailableError):
            registry.get_inventory_detail(start.task_id, expected_revision=0, node_id=node_id)
    else:
        result = registry.get_inventory_detail(start.task_id, expected_revision=0, node_id=node_id)
        assert result["detail"] is None
        assert result["snapshot"] is None
        assert result["disposition"] == ("unavailable" if change in {"removed", "renamed"} else "conflict")


def test_inventory_projection_failure_leaves_released_task_and_no_partial_view():
    registry, service, start, projection = _inventory_read_registry()
    _release_terminal(registry, start.task_id, start.session_id)
    def refuse(*args):
        raise ValueError("projection refused")
    service.get_task_inventory_projection = refuse
    with pytest.raises(ValueError, match="refused"):
        registry.open_inventory_view(start.task_id)
    with pytest.raises(TaskUnavailableError):
        registry.get_inventory_window(start.task_id, expected_revision=0, offset=0, limit=1)
    assert registry.close_task(start.task_id, start.session_id).task_id == start.task_id


@pytest.mark.parametrize("close_during_build", [False, True])
def test_inventory_open_serializes_construction_and_fences_close(close_during_build):
    registry, service, start, projection = _inventory_read_registry()
    _release_terminal(registry, start.task_id, start.session_id)
    entered, release = Event(), Event()
    original = service.get_task_inventory_projection
    def blocked(*args):
        entered.set()
        assert release.wait(2)
        return original(*args)
    service.get_task_inventory_projection = blocked
    results, errors = [], []
    def open_view():
        try:
            results.append(registry.open_inventory_view(start.task_id))
        except BaseException as error:
            errors.append(error)
    first = Thread(target=open_view)
    first.start()
    assert entered.wait(2)
    second = Thread(target=open_view)
    second.start()
    try:
        if close_during_build:
            registry.close_task(start.task_id, start.session_id)
    finally:
        release.set()
        first.join(2)
        second.join(2)
    assert not first.is_alive() and not second.is_alive()
    assert service.projection_calls == 1
    if close_during_build:
        assert results == [] and len(errors) == 2
        assert all(isinstance(error, TaskUnavailableError) for error in errors)
        assert registry._inventory_views == {}
    else:
        assert errors == [] and len(results) == 2
        assert sorted(result["disposition"] for result in results) == ["current", "opened"]


@pytest.mark.parametrize("failure_phase", ["none", "pre-admission", "invocation"])
@pytest.mark.parametrize("scope", ["location", "item", "folder"])
def test_inventory_refresh_real_service_releases_replaces_and_replays_old_starts(tmp_path, failure_phase, scope):
    from namisync.core.pathing import normalize_relative_path
    from namisync.interfaces.service import SessionObserver, _dispatcher
    from namisync.workflows import LocationCandidate
    from _inventory_fixtures import _Resolver, _Scanner, _file, _runtime
    from _service_fixtures import make_service

    mount = tmp_path / "mount"
    (mount / "managed" / "folder").mkdir(parents=True)
    scanner = _Scanner(mount, (_file(r"folder\one.bin", 1), _file("outside.bin", 2)))
    class Resolver(_Resolver):
        probe_calls = 0
        refuse_probe = None
        def probe_root(self, root_path):
            self.probe_calls += 1
            if self.probe_calls == self.refuse_probe:
                raise PermissionError("root temporarily unavailable")
            return super().probe_root(root_path)
    resolver = Resolver(mount)
    runtime, location_id = _runtime(tmp_path, resolver, scanner, {})
    dispatcher = _dispatcher(runtime)
    service = make_service(runtime=runtime, dispatcher=dispatcher,
                           observer=SessionObserver(dispatcher))
    registry = _make_registry(service, snapshot_wait=0.1)
    def finish(start):
        _wait_terminal(dispatcher, start.session_id)
        _wait_terminal_snapshot(registry, start.task_id, start.session_id)
        _release_terminal(registry, start.task_id, start.session_id)
    try:
        shell = registry.create_task_shell("1" * 32)
        first = registry.start_setup_inventory(shell.task_id,
            LocationCandidate.remembered(location_id, selected_mount=str(mount)),
            command_id="2" * 32, wire_intent=("inventory", "root"))
        finish(first)
        summary = registry.open_inventory_view(first.task_id)
        assert summary["rollup"]["domain_count"] == 2
        assert summary["scan_scope"] == {"kind": "location", "path": None}
        projection = registry._inventory_views[first.task_id].projection
        scope_path = {"location": None, "item": r"folder\one.bin", "folder": "folder"}[scope]
        node_id = None if scope_path is None else projection.nodes[
            projection.position_by_path_key[normalize_relative_path(scope_path)]].node_id
        expected_scope = {"kind": scope, "path": scope_path}
        offline = failure_phase == "invocation"
        refresh_command = "3" * 32
        if failure_phase != "none":
            resolver.refuse_probe = resolver.probe_calls + (2 if offline else 1)
        if failure_phase == "pre-admission":
            with pytest.raises(RuntimeError):
                registry.refresh_inventory(first.task_id, first.request_id,
                    expected_revision=0, node_id=None, command_id=refresh_command,
                    wire_intent=("refresh", first.request_id))
            assert registry._tasks[first.task_id].session_id == first.session_id
            assert registry._tasks[first.task_id].request_id == first.request_id
            assert registry._tasks[first.task_id].session_released
            assert len(scanner.calls) == 1
            resolver.refuse_probe = None
            with pytest.raises(RuntimeError):
                registry.refresh_inventory(first.task_id, first.request_id,
                    expected_revision=0, node_id=None, command_id=refresh_command,
                    wire_intent=("refresh", first.request_id))
            refresh_command = "d" * 32
        second = registry.refresh_inventory(first.task_id, first.request_id,
            expected_revision=0, node_id=node_id, command_id=refresh_command,
            wire_intent=("refresh", first.request_id))
        assert registry.open_inventory_view(first.task_id)["request_id"] == first.request_id
        assert registry._inventory_views[first.task_id].summary()["scan_scope"] == summary["scan_scope"]
        assert registry.get_inventory_window(first.task_id, expected_revision=0, offset=0, limit=1)["rows"]
        finish(second)
        if offline:
            assert registry._tasks[first.task_id].terminal_record.state == "refused"
            with pytest.raises(TaskUnavailableError):
                registry.open_inventory_view(first.task_id)
            assert service._task_inventory_details[first.task_id][0] == first.request_id
            assert registry._inventory_views[first.task_id].summary()["scan_scope"] == summary["scan_scope"]
            assert registry.get_inventory_window(first.task_id, expected_revision=0, offset=0, limit=1)["rows"]
            with pytest.raises(TaskUnavailableError):
                _refresh(registry, first, command_id="e" * 32)
            resolver.refuse_probe = None
        else:
            replacement = registry.open_inventory_view(first.task_id)
            assert replacement["request_id"] == second.request_id and replacement["view_revision"] == 1
            assert replacement["scan_scope"] == expected_scope
        third = registry.refresh_inventory(first.task_id, second.request_id,
            expected_revision=0 if offline else 1, node_id=None, command_id="4" * 32,
            wire_intent=("refresh", second.request_id))
        finish(third)
        assert registry.open_inventory_view(first.task_id)["view_revision"] == (1 if offline else 2)
        assert registry.open_inventory_view(first.task_id)["scan_scope"] == {"kind": "location", "path": None}
        assert service._task_inventory_details[first.task_id][1].resolution.selected_mount == str(mount)
        assert registry.refresh_inventory(first.task_id, first.request_id,
            expected_revision=0, node_id=node_id, command_id=refresh_command,
            wire_intent=("refresh", first.request_id)) == second
        assert service._lifecycle.replay_start(refresh_command, "task-inventory",
            ("refresh", first.request_id)).session_id == second.session_id
        assert set(service._lifecycle._sessions) == {third.session_id}
        assert len(scanner.calls) == (2 if offline else 3)
        registry.close_task(first.task_id, third.session_id)
        assert registry._start_responses == {}
        assert service._lifecycle._start_receipts == {}
        assert service._task_inventory_details == {}
    finally:
        service.close()


@pytest.mark.parametrize("failure_phase", ["none", "before", "after", "reappeared", "close"])
def test_inventory_visibility_real_service_retains_atomic_reply_and_close_cleanup(tmp_path, failure_phase, monkeypatch):
    from namisync.db.recorder import LedgerRecorder
    from datetime import timedelta
    from namisync.interfaces.service import SessionObserver, _dispatcher
    from namisync.workflows import LocationCandidate
    from _inventory_fixtures import _Resolver, _Scanner, _file, _runtime
    from _service_fixtures import make_service
    mount = tmp_path / "mount"
    (mount / "managed" / "folder").mkdir(parents=True)
    scanner = _Scanner(mount, (_file(r"folder\one.bin", 1), _file(r"folder\two.bin", 2), _file("outside.bin", 3)))
    runtime, location_id = _runtime(tmp_path, _Resolver(mount), scanner, {})
    dispatcher = _dispatcher(runtime)
    service = make_service(runtime=runtime, dispatcher=dispatcher, observer=SessionObserver(dispatcher))
    registry = _make_registry(service, snapshot_wait=0.1)
    def finish(start):
        _wait_terminal(dispatcher, start.session_id)
        _wait_terminal_snapshot(registry, start.task_id, start.session_id)
        _release_terminal(registry, start.task_id, start.session_id)
        registry.open_inventory_view(start.task_id)
    try:
        shell = registry.create_task_shell("1" * 32)
        first = registry.start_setup_inventory(shell.task_id,
            LocationCandidate.remembered(location_id, selected_mount=str(mount)),
            command_id="2" * 32, wire_intent=("inventory", "root"))
        finish(first)
        scanner.records = ()
        current = _refresh(registry, first)
        finish(current)
        view = registry._inventory_views[first.task_id]
        folder = view.projection.nodes[view.projection.position_by_path_key["FOLDER"]].node_id
        if failure_phase == "reappeared":
            scanner.records = (_file(r"folder\one.bin", 1),)
            independent = service.start_inventory(location_id=location_id)
            _wait_terminal(dispatcher, independent.session_id)
            service.close_session(independent.session_id)
        calls = []
        closers = []
        closed = Event()
        original = LedgerRecorder._change_visibility_row
        batch = LedgerRecorder.change_inventory_visibility_batch
        def change(self, connection, command, replayable):
            calls.append((command.command_id, command.row_id, command.changed_at))
            runtime.clock.value += timedelta(days=1)
            if len(calls) == 1 and failure_phase == "close":
                task = registry._tasks[current.task_id]
                with task.condition:
                    delivery = registry._terminal_delivery_locked(task)
                def close():
                    service.close_task(current.task_id, current.session_id, delivery, lambda: None)
                    closed.set()
                closer = Thread(target=close)
                closers.append(closer)
                closer.start()
                deadline = monotonic() + 1
                while service._lifecycle._sessions[current.session_id].settlement_claim is None and monotonic() < deadline:
                    sleep(0.001)
                assert service._lifecycle._sessions[current.session_id].settlement_claim is not None
                assert not closed.is_set(), "Close waits for the invocation-owned visibility claim"
            if len(calls) == 2 and failure_phase == "before":
                raise RuntimeError("write refused before commit")
            return original(self, connection, command, replayable)
        def changed(self, *args):
            result = batch(self, *args)
            if len(calls) == 2 and failure_phase == "after":
                raise RuntimeError("write response lost after commit")
            return result
        monkeypatch.setattr(LedgerRecorder, "_change_visibility_row", change)
        monkeypatch.setattr(LedgerRecorder, "change_inventory_visibility_batch", changed)
        result = _visibility(registry, current, revision=1, node_id=folder)
        assert result["total"] == 2
        uncertain = failure_phase in {"before", "after"}
        if uncertain:
            assert {"applied", "noop", "stale", "conflict"}.isdisjoint(result)
        else:
            assert result["applied"] == (1 if failure_phase == "reappeared" else 2)
            assert result["stale"] == (1 if failure_phase == "reappeared" else 0)
        assert result["unresolved_count"] == (2 if uncertain else 0)
        assert result["disposition"] == {"before": "failed", "after": "commit-unknown"}.get(
            failure_phase, "completed")
        assert calls[0][2] == calls[1][2]
        if failure_phase == "close":
            closers[0].join(2)
            assert closed.is_set() and not closers[0].is_alive()
            assert service._visibility_receipts == {}
            assert _visibility(registry, current, revision=1, node_id=folder) == result
            assert current.task_id not in service._lifecycle._tasks
            return
        assert _visibility(registry, current, revision=1, node_id=folder) == result
        assert len(calls) == 2
        rows = runtime.list_inventory(location_id)
        changed_count = {"before": 0, "reappeared": 1}.get(failure_phase, 2)
        assert sum(row.acknowledged_at is not None for row in rows) == changed_count
        assert registry._inventory_views[current.task_id].view_revision == 2
        restored = _visibility(registry, current, action="restore", revision=2, node_id=folder, command_id="7" * 32)
        assert restored["applied"] == changed_count
        assert restored["noop"] == (2 if failure_phase == "before" else 0)
        assert restored["unresolved_count"] == 0
        assert all(row.acknowledged_at is None for row in runtime.list_inventory(location_id))
        newer = _refresh(registry, current, revision=3, command_id="8" * 32)
        finish(newer)
        assert _visibility(registry, current, revision=1, node_id=folder) == result
        receipt = service._visibility_receipts["6" * 32]
        # What the task's checks left unanswered is the registry's fact, not the service's.
        assert {**service.change_task_inventory_visibility(current.task_id, current.request_id,
            action="acknowledge", location_id=location_id,
            ledger_instance=registry._inventory_views[current.task_id].ledger_instance,
            row_ids=tuple(item[1] for item in calls[:2]),
            expected_revision=1, command_id="6" * 32, signature=receipt.signature[-1]),
            "check_unanswered": False} == result
        service._visibility_receipts["independent-cli"] = ("retained",)
        registry.close_task(current.task_id, newer.session_id)
        assert registry._start_responses == {}
        assert service._visibility_receipts == {"independent-cli": ("retained",)}
    finally:
        service.close()


def test_inventory_visibility_rerun_writes_nothing_and_a_replay_never_applies_later(tmp_path):
    # Checkpoint review: each row already in the target state added a ledger
    # receipt, so every repeated Acknowledge grew the ledger.
    import sqlite3
    from namisync.interfaces.service import SessionObserver, _dispatcher
    from namisync.workflows import LocationCandidate
    from _inventory_fixtures import _Resolver, _Scanner, _file, _runtime
    from _service_fixtures import make_service
    mount = tmp_path / "mount"
    (mount / "managed" / "folder").mkdir(parents=True)
    scanner = _Scanner(mount, (_file(r"folder\one.bin", 1), _file(r"folder\two.bin", 2), _file("outside.bin", 3)))
    runtime, location_id = _runtime(tmp_path, _Resolver(mount), scanner, {})
    dispatcher = _dispatcher(runtime)
    service = make_service(runtime=runtime, dispatcher=dispatcher, observer=SessionObserver(dispatcher))
    registry = _make_registry(service, snapshot_wait=0.1)

    def finish(start):
        _wait_terminal(dispatcher, start.session_id)
        _wait_terminal_snapshot(registry, start.task_id, start.session_id)
        _release_terminal(registry, start.task_id, start.session_id)
        registry.open_inventory_view(start.task_id)

    def ledger():
        connection = sqlite3.connect(f"{(tmp_path / 'ledger.db').as_uri()}?mode=ro", uri=True)
        try:
            return tuple(connection.iterdump())
        finally:
            connection.close()

    def acknowledged():
        return sorted(row.acknowledged_at is not None for row in runtime.list_inventory(location_id))

    try:
        shell = registry.create_task_shell("1" * 32)
        first = registry.start_setup_inventory(shell.task_id,
            LocationCandidate.remembered(location_id, selected_mount=str(mount)),
            command_id="2" * 32, wire_intent=("inventory", "root"))
        finish(first)
        scanner.records = ()
        current = _refresh(registry, first)
        finish(current)
        applied = _visibility(registry, current, revision=1)
        assert (applied["total"], applied["applied"]) == (3, 3)
        before = ledger()

        again = _visibility(registry, current, revision=2, command_id="7" * 32)

        assert (again["total"], again["applied"], again["noop"], again["unresolved_count"]) == (3, 0, 3, 0)
        assert ledger() == before
        # Another actor restores the rows; the rerun's id, replayed, answers
        # from the service's receipt and never acknowledges them now.
        counts = runtime.change_missing_visibility("restore", location_id, whole_location=True,
            command_id="other-actor", changed_at=runtime.clock.now())
        assert counts.applied == 3 and acknowledged() == [False] * 3
        receipt = service._visibility_receipts["7" * 32]
        assert {**service.change_task_inventory_visibility(current.task_id, current.request_id,
            action="acknowledge", location_id=location_id,
            ledger_instance=registry._inventory_views[current.task_id].ledger_instance, row_ids=receipt.signature[4],
            expected_revision=2, command_id="7" * 32, signature=receipt.signature[-1]),
            "check_unanswered": False} == again
        assert acknowledged() == [False] * 3
    finally:
        service.close()


def _visibility(registry, start, *, action="acknowledge", revision=0, node_id=None, command_id="6" * 32):
    return registry.change_inventory_visibility(start.task_id, start.request_id,
        action=action, expected_revision=revision, node_id=node_id, command_id=command_id,
        wire_intent=("inventory-visibility", action, start.task_id, start.request_id, revision, node_id))


def _released_inventory_task(tmp_path):
    """A real service whose one ordinary slot holds a released inventory task."""
    from namisync.interfaces.service import SessionObserver, _dispatcher
    from namisync.interfaces.task_lifecycle import TaskLifecycle
    from namisync.workflows import LocationCandidate
    from _inventory_fixtures import _Resolver, _Scanner, _file, _runtime
    from _service_fixtures import make_service
    mount = tmp_path / "mount"
    (mount / "managed").mkdir(parents=True)
    scanner = _Scanner(mount, (_file("one.bin", 1),))
    runtime, location_id = _runtime(tmp_path, _Resolver(mount), scanner, {})
    dispatcher = _dispatcher(runtime)
    service = make_service(runtime=runtime, dispatcher=dispatcher, observer=SessionObserver(dispatcher))
    service._lifecycle = TaskLifecycle(task_capacity=2)
    registry = _make_registry(service, snapshot_wait=0.1)
    shell = registry.create_task_shell("1" * 32)
    start = registry.start_setup_inventory(shell.task_id,
        LocationCandidate.remembered(location_id, selected_mount=str(mount)),
        command_id="2" * 32, wire_intent=("inventory", "root"))
    _wait_terminal(dispatcher, start.session_id)
    _wait_terminal_snapshot(registry, start.task_id, start.session_id)
    _release_terminal(registry, start.task_id, start.session_id)
    return registry, service, runtime, start


def _lifecycle_slots(service):
    with service._lifecycle._condition:
        return set(service._lifecycle._tasks), set(service._lifecycle._retired_slots)


def test_real_session_close_releases_its_slot(tmp_path):
    from namisync.interfaces.task_port import TaskSlotReservedError
    registry, service, runtime, start = _released_inventory_task(tmp_path)
    try:
        with pytest.raises(TaskSlotReservedError):
            registry.create_task_shell("3" * 32)
        registry.close_task(start.task_id, start.session_id)
        assert _lifecycle_slots(service) == (set(), set())
        created = registry.create_task_shell("3" * 32)
        assert {task.task_id for task in registry.list_tasks().tasks} == {created.task_id}
        assert _lifecycle_slots(service) == ({created.task_id}, set())
    finally:
        service.close()


def test_real_session_close_holds_its_slot_until_the_registry_detaches(tmp_path):
    from namisync.interfaces.task_port import TaskSlotReservedError
    registry, service, runtime, start = _released_inventory_task(tmp_path)
    detaching, allow_detach = Event(), Event()
    drop = registry._drop_task

    def gated_drop(*args):
        detaching.set()
        assert allow_detach.wait(2)
        drop(*args)

    registry._drop_task = gated_drop
    closed = []
    closing = Thread(target=lambda: closed.append(registry.close_task(start.task_id, start.session_id)))
    try:
        closing.start()
        assert detaching.wait(2)
        assert _lifecycle_slots(service) == (set(), {start.task_id})
        assert {task.task_id for task in registry.list_tasks().tasks} == {start.task_id}
        with pytest.raises(TaskSlotReservedError):
            registry.create_task_shell("3" * 32)
        allow_detach.set()
        closing.join(2)
        assert not closing.is_alive() and len(closed) == 1
        created = registry.create_task_shell("3" * 32)
        assert {task.task_id for task in registry.list_tasks().tasks} == {created.task_id}
        assert _lifecycle_slots(service) == ({created.task_id}, set())
    finally:
        allow_detach.set()
        closing.join(2)
        service.close()


def _inventory_visibility_registry(count=3):
    from namisync.db.repositories import InventoryPresence
    from namisync.workflows import build_inventory_projection
    from _db_fixtures import NOW
    registry, service, start, previous = _inventory_refresh_registry()
    _, details = service.get_task_inventory_projection(start.task_id, start.request_id)
    template = previous.row_for_id("1")
    rows = tuple(replace(template, row_id=str(index + 1), presence=InventoryPresence.MISSING,
        rel_path=f"folder\\member{index}.txt", rel_path_key=f"FOLDER\\MEMBER{index}.TXT", missing_since=NOW)
        for index in range(count)) + (replace(template, row_id=str(count + 1),
        presence=InventoryPresence.MISSING, rel_path="outside.txt", rel_path_key="OUTSIDE.TXT", missing_since=NOW),)
    projection = build_inventory_projection(1, rows, tuple(node.warning for node in previous.nodes if node.warning))
    service.get_task_inventory_projection = lambda task_id, request_id: (projection, replace(details, request_id=request_id))
    registry._inventory_views.pop(start.task_id)
    registry.open_inventory_view(start.task_id)
    service.visibility_calls = []
    def change(task_id, request_id, **kwargs):
        service.visibility_calls.append((task_id, request_id, kwargs))
        return {"task_id": task_id, "request_id": request_id, "action": kwargs["action"],
            "expected_revision": kwargs["expected_revision"], "total": len(kwargs["row_ids"]),
            "applied": len(kwargs["row_ids"]), "noop": 0, "stale": 0, "conflict": 0,
            "unresolved_count": 0, "disposition": "completed"}
    service.change_task_inventory_visibility = change
    return registry, service, start, projection


def test_inventory_row_selection_after_leaving_a_range_ignores_host_marks():
    registry, _, start, projection = _inventory_visibility_registry(300)
    ordered = registry.update_inventory_view(start.task_id, expected_revision=0,
        search_query="", filters=frozenset(), sort_column=PlanSortColumn.FILENAME,
        sort_direction=SortDirection.DESCENDING, collapse_node_id=None, collapsed=None)
    cleared = registry.set_inventory_selection(start.task_id, start.request_id,
        expected_revision=ordered["view_revision"], node_id=None, selected=False)
    revision = cleared["view_revision"]
    first = projection.node_id_by_row_id["1"]
    anchor = registry.mutate_inventory_highlight(start.task_id, expected_view_revision=revision,
        expected_highlight_revision=cleared["highlight_revision"], gesture="replace", node_id=first)
    staged = registry.mutate_inventory_highlight(start.task_id, expected_view_revision=revision,
        expected_highlight_revision=anchor["highlight_revision"], gesture="extend",
        node_id=projection.node_id_by_row_id["301"])
    assert staged["highlighted_count"] > 256
    # The host still marks the row after the page abandons its range locally.
    index = anchor["highlight_focus_visible_index"]
    row = registry.get_inventory_window(start.task_id, expected_revision=revision,
        offset=index, limit=1)["rows"][0]
    assert row["node_id"] == first and row["highlighted"]
    stale = registry.set_inventory_selection(start.task_id, start.request_id,
        expected_revision=0, node_id=first, selected=True)
    assert stale["disposition"] == "conflict" and stale["selected_file_count"] == 0
    selected = registry.set_inventory_selection(start.task_id, start.request_id,
        expected_revision=revision, node_id=first, selected=True)
    assert selected["selected_file_count"] == 1
    row = registry.get_inventory_window(start.task_id, expected_revision=selected["view_revision"],
        offset=index, limit=1)["rows"][0]
    assert row["row_id"] == "1" and row["selection"] == "all"


@pytest.mark.parametrize("scope", ["full", "folder", "leaf", "warning"])
def test_inventory_visibility_complete_scope_is_independent_of_filter_collapse_and_window(scope):
    registry, service, start, projection = _inventory_visibility_registry(300)
    folder = projection.nodes[projection.position_by_path_key["FOLDER"]].node_id
    registry.update_inventory_view(start.task_id, expected_revision=0, search_query="outside",
        filters=frozenset({"missing"}), sort_column=PlanSortColumn.PATH,
        sort_direction=SortDirection.ASCENDING, collapse_node_id=folder, collapsed=True)
    assert registry.get_inventory_window(start.task_id, expected_revision=1, offset=0, limit=256)["total"] < 256
    node = (None if scope == "full" else folder if scope == "folder"
        else projection.node_id_by_row_id["1"] if scope == "leaf" else projection.nodes[-1].node_id)
    if scope == "warning":
        with pytest.raises(ValueError, match="warnings"):
            _visibility(registry, start, revision=1, node_id=node)
        assert service.visibility_calls == []
        return
    result = _visibility(registry, start, revision=1, node_id=node)
    assert result["total"] == {"full": 301, "folder": 300, "leaf": 1}[scope]
    assert len(service.visibility_calls[0][2]["row_ids"]) == result["total"]
    summary = registry.open_inventory_view(start.task_id)
    assert summary["disposition"] == "current" and summary["view_revision"] == 2


def test_inventory_visibility_failed_rebuild_keeps_reads_but_blocks_effect_until_whole_reload():
    registry, service, start, projection = _inventory_visibility_registry()
    original = service.get_task_inventory_projection
    def refused(*args):
        assert registry._start_responses["6" * 32].result["applied"] == 4
        raise ValueError("post-effect rebuild refused")
    service.get_task_inventory_projection = refused
    result = _visibility(registry, start)
    assert result["applied"] == 4 and result["disposition"] == "completed"
    assert registry.get_inventory_window(start.task_id, expected_revision=0, offset=0, limit=1)["rows"]
    with pytest.raises(TaskUnavailableError):
        _visibility(registry, start, command_id="7" * 32)
    assert _visibility(registry, start) == result and len(service.visibility_calls) == 1
    service.get_task_inventory_projection = original
    assert registry.open_inventory_view(start.task_id)["view_revision"] == 1
    _visibility(registry, start, revision=1, command_id="7" * 32)
    assert len(service.visibility_calls) == 2


def test_inventory_visibility_failed_effect_retains_its_category_and_releases_the_view():
    registry, service, start, projection = _inventory_visibility_registry()
    original = service.change_task_inventory_visibility
    def refused(*args, **kwargs):
        raise TaskUnavailableError("private lifecycle refusal")
    service.change_task_inventory_visibility = refused
    for _ in range(2):  # the original, then its retained replay
        with pytest.raises(TaskUnavailableError, match="task became unavailable during start"):
            _visibility(registry, start)
    assert not registry._tasks[start.task_id].inventory_visibility_pending
    service.change_task_inventory_visibility = original
    assert _visibility(registry, start, command_id="7" * 32)["applied"] == 4


def test_inventory_visibility_replay_waits_for_rebuild_and_preserves_concurrent_view_gesture():
    registry, service, start, projection = _inventory_visibility_registry()
    entered, release, rebuilding, publish = Event(), Event(), Event(), Event()
    original_change, original_projection = service.change_task_inventory_visibility, service.get_task_inventory_projection
    def change(*args, **kwargs):
        entered.set()
        assert release.wait(2)
        return original_change(*args, **kwargs)
    def build(*args):
        rebuilding.set()
        assert publish.wait(2)
        return original_projection(*args)
    service.change_task_inventory_visibility = change
    service.get_task_inventory_projection = build
    results = []
    first = Thread(target=lambda: results.append(_visibility(registry, start)))
    first.start()
    assert entered.wait(1)
    assert registry.get_inventory_window(start.task_id, expected_revision=0, offset=0, limit=1)["rows"]
    registry.update_inventory_view(start.task_id, expected_revision=0, search_query="outside",
        filters=frozenset(), sort_column=PlanSortColumn.PATH, sort_direction=SortDirection.ASCENDING,
        collapse_node_id=None, collapsed=None)
    with pytest.raises(TaskUnavailableError):
        _refresh(registry, start, revision=1, command_id="7" * 32)
    with pytest.raises(TaskUnavailableError):
        _visibility(registry, start, revision=1, command_id="8" * 32)
    replay = Thread(target=lambda: results.append(_visibility(registry, start)))
    replay.start()
    release.set()
    assert rebuilding.wait(1)
    assert registry._start_responses["6" * 32].result is not None
    assert results == [] and not registry._start_responses["6" * 32].complete
    publish.set()
    first.join(2)
    replay.join(2)
    assert not first.is_alive() and not replay.is_alive()
    assert len(results) == 2 and results[0] == results[1]
    assert len(service.visibility_calls) == 1
    summary = registry.open_inventory_view(start.task_id)
    assert summary["disposition"] == "current"
    assert summary["search_query"] == "outside" and summary["view_revision"] == 2


def test_inventory_visibility_uses_shared_capacity_and_close_prunes_original_results():
    registry, service, start, projection = _inventory_visibility_registry()
    sync_entries = len(registry._start_responses)
    assert sync_entries >= 1
    available = drain_module._INVENTORY_COMMAND_CAPACITY
    for index in range(available):
        _visibility(registry, start, revision=index, command_id=f"{index + 6000:032x}")
    assert len(registry._start_responses) == sync_entries + drain_module._INVENTORY_COMMAND_CAPACITY
    with pytest.raises(drain_module.InventoryCommandCapacityError):
        _visibility(registry, start, revision=available, command_id="f" * 32)
    with pytest.raises(drain_module.InventoryCommandCapacityError):
        _refresh(registry, start, revision=available, command_id="e" * 32)
    assert len(service.visibility_calls) == available
    service._task_token = lambda: "b" * 32
    assert _start(registry, command_id="d" * 32).task_id == "task-" + "b" * 32
    registry.close_task(start.task_id, start.session_id)
    assert set(registry._start_responses) == {"d" * 32}


def test_inventory_visibility_refuses_prior_publication_for_new_scan_even_after_release():
    registry, service, start, projection = _inventory_visibility_registry()
    current = _refresh(registry, start)
    _publish_terminal(registry, current, replace(_record(kind="inventory", supports_pause=False), session_id=current.session_id))
    _release_terminal(registry, start.task_id, current.session_id)
    with pytest.raises(TaskUnavailableError):
        _visibility(registry, current)
    assert service.visibility_calls == []
    registry.open_inventory_view(start.task_id)
    _visibility(registry, current, revision=1)
    assert len(service.visibility_calls) == 1


def _inventory_refresh_registry():
    from namisync.core.models import EntryKind, ScanWarning, ScanWarningCode
    from namisync.workflows import build_inventory_projection
    registry, service, start, previous = _inventory_read_registry()
    _, details = service.get_task_inventory_projection(start.task_id, start.request_id)
    row = replace(previous.row_for_id("1"), rel_path=r"folder\one.txt", rel_path_key=r"FOLDER\ONE.TXT")
    projection = build_inventory_projection(1, (row,), (
        ScanWarning(ScanWarningCode.ACCESS_DENIED, "warning", "unreadable"),))
    service.get_task_inventory_projection = lambda task_id, request_id: (
        projection, replace(details, request_id=request_id))
    service.refresh_calls = []
    service.refresh_sinks = []
    def refresh(task_id, request_id, **kwargs):
        service.refresh_calls.append((task_id, request_id, kwargs))
        sink = kwargs["delivery_factory"](task_id)
        service.refresh_sinks.append(sink)
        index = len(service.refresh_calls) + 1000
        return TaskStartView(task_id, f"{index:032x}", f"{index + 1000:032x}")
    service.start_task_inventory_refresh = refresh
    _release_terminal(registry, start.task_id, start.session_id)
    registry.open_inventory_view(start.task_id)
    return registry, service, start, projection


def _refresh(registry, start, *, revision=0, node_id=None, command_id="5" * 32):
    return registry.refresh_inventory(start.task_id, start.request_id,
        expected_revision=revision, node_id=node_id, command_id=command_id,
        wire_intent=("inventory-refresh", start.task_id, start.request_id, revision, node_id))


@pytest.mark.parametrize("scope", ["full", "exact", "recursive", "warning"])
def test_inventory_refresh_resolves_only_server_domain_scope(scope):
    registry, service, start, projection = _inventory_refresh_registry()
    node_id = (None if scope == "full" else projection.node_id_by_row_id["1"] if scope == "exact"
        else projection.nodes[projection.position_by_path_key["FOLDER"]].node_id if scope == "recursive"
        else next(node.node_id for node in projection.nodes if node.warning))
    if scope == "warning":
        with pytest.raises(ValueError, match="warnings"):
            _refresh(registry, start, node_id=node_id)
        assert service.refresh_calls == []
        assert "5" * 32 not in registry._start_responses
    else:
        fresh = _refresh(registry, start, node_id=node_id)
        request = service.refresh_calls[0][2]
        assert request["selected_paths"] == ((r"folder\one.txt",) if scope == "exact" else ())
        assert request["subtree_roots"] == (("folder",) if scope == "recursive" else ())
        assert (request["location_id"], request["ledger_instance"]) == (1, "c" * 32)
        assert registry.open_inventory_view(start.task_id)["request_id"] == start.request_id
        current = registry.read_task_snapshot(start.task_id, fresh.session_id, after_revision=None)
        assert current["session_id"] == fresh.session_id


@pytest.mark.parametrize("call_factory", [False, True])
def test_inventory_refresh_failed_admission_restores_prior_delivery_and_retains_failure(call_factory):
    registry, service, start, projection = _inventory_refresh_registry()
    prior = registry.open_inventory_view(start.task_id)
    calls = []
    def refuse(task_id, request_id, **kwargs):
        calls.append(request_id)
        if call_factory:
            kwargs["delivery_factory"](task_id)
        raise ValueError("refresh admission refused")
    service.start_task_inventory_refresh = refuse
    for attempt in range(2):
        with pytest.raises(Exception):
            _refresh(registry, start)
        task = registry._tasks[start.task_id]
        assert task.request_id == start.request_id and task.session_id == start.session_id
        assert task.session_released and task.terminal_record is not None
        assert not task.transition and task.prior_delivery is None
        assert registry.open_inventory_view(start.task_id) == prior
    assert calls == [start.request_id]
    registry.close_task(start.task_id, start.session_id)
    assert registry._start_responses == {}


def test_inventory_refresh_failed_originals_use_shared_capacity_and_close_prunes_them():
    registry, service, start, projection = _inventory_refresh_registry()
    calls = []
    def refuse(task_id, request_id, **kwargs):
        calls.append(request_id)
        raise ValueError("refresh admission refused")
    service.start_task_inventory_refresh = refuse
    sync_entries = len(registry._start_responses)
    assert sync_entries >= 1
    available = drain_module._INVENTORY_COMMAND_CAPACITY
    for index in range(available):
        with pytest.raises(Exception):
            _refresh(registry, start, command_id=f"{index + 4000:032x}")
    assert len(calls) == available
    assert len(registry._start_responses) == sync_entries + drain_module._INVENTORY_COMMAND_CAPACITY
    with pytest.raises(RuntimeError, match="capacity is full"):
        _refresh(registry, start, command_id="f" * 32)
    assert len(calls) == available
    registry.close_task(start.task_id, start.session_id)
    assert registry._start_responses == {}


def test_inventory_refresh_failed_replacement_keeps_readable_view_and_preserves_gestures():
    registry, service, start, projection = _inventory_refresh_registry()
    folder_id = projection.nodes[projection.position_by_path_key["FOLDER"]].node_id
    registry.update_inventory_view(start.task_id, expected_revision=0, search_query="one",
        filters=frozenset({"present"}), sort_column=PlanSortColumn.SIZE,
        sort_direction=SortDirection.DESCENDING, collapse_node_id=folder_id, collapsed=True)
    prior = registry.get_inventory_window(start.task_id, expected_revision=1, offset=0, limit=256)
    assert prior["rows"]
    fresh = _refresh(registry, start, revision=1)
    _publish_terminal(registry, fresh, replace(_record(kind="inventory", supports_pause=False), session_id=fresh.session_id))
    _release_terminal(registry, start.task_id, fresh.session_id)
    original = service.get_task_inventory_projection
    def refuse(*args):
        raise ValueError("replacement refused")
    service.get_task_inventory_projection = refuse
    with pytest.raises(ValueError, match="refused"):
        registry.open_inventory_view(start.task_id)
    assert registry.get_inventory_window(start.task_id, expected_revision=1, offset=0, limit=256) == prior
    service.get_task_inventory_projection = original
    current = registry.open_inventory_view(start.task_id)
    assert current["view_revision"] == 2 and current["request_id"] == fresh.request_id
    assert current["search_query"] == "one" and current["filters"] == ["present"]
    assert current["sort_column"] == "size" and current["sort_direction"] == "descending"
    assert registry._inventory_views[start.task_id].collapsed_node_ids == {folder_id}
    assert registry.get_inventory_window(start.task_id, expected_revision=1, offset=0, limit=1)["disposition"] == "conflict"


def test_inventory_refresh_shared_capacity_refuses_before_scan_and_close_prunes_originals():
    registry, service, start, projection = _inventory_refresh_registry()
    assert drain_module._INVENTORY_COMMAND_CAPACITY == 48
    first = start
    sync_entries = len(registry._start_responses)
    assert sync_entries >= 1
    for index in range(drain_module._INVENTORY_COMMAND_CAPACITY):
        start = _refresh(registry, start, revision=index, command_id=f"{index + 3000:032x}")
        _publish_terminal(registry, start, replace(_record(kind="inventory", supports_pause=False), session_id=start.session_id))
        _release_terminal(registry, start.task_id, start.session_id)
        registry.open_inventory_view(start.task_id)
    assert len(registry._start_responses) == sync_entries + drain_module._INVENTORY_COMMAND_CAPACITY
    calls = len(service.refresh_calls)
    with pytest.raises(RuntimeError, match="capacity is full"):
        _refresh(registry, start, revision=calls, command_id="f" * 32)
    assert len(service.refresh_calls) == calls
    registry.close_task(first.task_id, start.session_id)
    assert registry._start_responses == {} and registry._inventory_views == {}


def test_inventory_refresh_concurrent_identical_original_has_one_scan_and_late_sink_is_inert():
    registry, service, start, projection = _inventory_refresh_registry()
    original = service.start_task_inventory_refresh
    entered, release = Event(), Event()
    def blocked(*args, **kwargs):
        entered.set()
        assert release.wait(2)
        return original(*args, **kwargs)
    service.start_task_inventory_refresh = blocked
    prior_generation = registry._tasks[start.task_id].generation
    old_sink = registry._tasks[start.task_id].sink(prior_generation)
    results, errors = [], []
    def refresh():
        try:
            results.append(_refresh(registry, start))
        except BaseException as error:
            errors.append(error)
    first, second = Thread(target=refresh), Thread(target=refresh)
    first.start()
    assert entered.wait(2)
    second.start()
    release.set()
    first.join(2)
    second.join(2)
    assert not first.is_alive() and not second.is_alive()
    assert errors == [] and len(results) == 2 and results[0] == results[1]
    assert len(service.refresh_calls) == 1
    old_sink(replace(_record(kind="inventory", supports_pause=False), session_id=start.session_id))
    assert registry._tasks[start.task_id].terminal_record is None
    with pytest.raises(TaskIntentConflictError):
        registry.refresh_inventory(start.task_id, start.request_id, expected_revision=0,
            node_id=None, command_id="5" * 32, wire_intent=("different",))


def test_inventory_refresh_replacement_does_not_lose_a_concurrent_view_gesture():
    registry, service, start, projection = _inventory_refresh_registry()
    fresh = _refresh(registry, start)
    _publish_terminal(registry, fresh, replace(_record(kind="inventory", supports_pause=False), session_id=fresh.session_id))
    _release_terminal(registry, start.task_id, fresh.session_id)
    original = service.get_task_inventory_projection
    def changing(*args):
        registry.update_inventory_view(start.task_id, expected_revision=0, search_query="one",
            filters=frozenset(), sort_column=PlanSortColumn.PATH,
            sort_direction=SortDirection.ASCENDING, collapse_node_id=None, collapsed=None)
        return original(*args)
    service.get_task_inventory_projection = changing
    conflict = registry.open_inventory_view(start.task_id)
    assert conflict["disposition"] == "conflict" and conflict["request_id"] == start.request_id
    service.get_task_inventory_projection = original
    summary = registry.open_inventory_view(start.task_id)
    assert summary["view_revision"] == 2 and summary["search_query"] == "one"


@pytest.mark.parametrize("mode", ["baseline", "rebaseline", "mixed"])
def test_inventory_ordinary_native_selection_results_refresh_and_close(tmp_path, mode):
    from namisync.interfaces.service import NamiSyncService
    from namisync.workflows import LocationCandidate
    root = tmp_path / "files"
    root.mkdir()
    (root / "one.bin").write_bytes(b"ordinary bytes")
    (root / "two.bin").write_bytes(b"more bytes")
    with NamiSyncService(tmp_path / "ledger.db", tmp_path / "history.db") as service:
        service.initialize_database_contracts()
        registry = _make_registry(service, snapshot_wait=0.1)
        def finish(start):
            _wait_terminal(service._dispatcher, start.session_id)
            _wait_terminal_snapshot(registry, start.task_id, start.session_id)
            state = registry._tasks[start.task_id].ordinary_integrity
            if state is not None and state.session_id == start.session_id and not state.complete:
                assert state.gap == (mode != "baseline")
                assert len(state.items) == (2 if mode == "baseline" else 0)
            _release_terminal(registry, start.task_id, start.session_id)
        shell = registry.create_task_shell("1" * 32)
        first = registry.start_setup_inventory(shell.task_id, LocationCandidate.literal(str(root)),
            command_id="2" * 32, wire_intent=("inventory", str(root)))
        finish(first)
        registry.open_inventory_view(first.task_id)
        if mode == "mixed":
            seed = service.start_baseline(root_path=str(root), selected_paths=("one.bin",))
            _wait_terminal(service._dispatcher, seed.session_id)
            service.close_session(seed.session_id)
            assert [row.has_baseline for row in service.list_inventory(int(registry.open_inventory_view(first.task_id)["location_id"]))].count(True) == 1
            mode = "rebaseline"
        original_start = service.start_task_inventory_integrity
        offered = []
        def observed_start(task_id, request_id, **kwargs):
            factory = kwargs["delivery_factory"]
            def delivery(task_id):
                sink = factory(task_id)
                def accept(update):
                    if type(update) is SessionEventView and update.body_type == "IntegrityOutcome":
                        offered.append(update)
                        if mode == "baseline":
                            # Same selected row and location remain authoritative if display casing changes.
                            sink(replace(update, body={**update.body, "path": update.body["path"].upper()}))
                        else:
                            # Model a lossy subscriber: only its Gap survives until terminal repair.
                            sink(replace(update, body_type="Gap", body={"first_missed_seq": update.sequence}))
                        return
                    sink(update)
                return accept
            return original_start(task_id, request_id, **{**kwargs, "delivery_factory": delivery})
        service.start_task_inventory_integrity = observed_start
        assert registry.open_inventory_view(first.task_id)["selected_file_count"] == 2
        cleared = registry.set_inventory_selection(first.task_id, first.request_id,
            expected_revision=0, node_id=None, selected=False)
        assert cleared["selected_file_count"] == 0
        with pytest.raises(ValueError, match="selected"):
            registry.start_inventory_integrity(first.task_id, first.request_id, expected_revision=1,
                mode=mode, accept_current_evidence=True, command_id="3" * 32, wire_intent=(mode,))
        selected = registry.set_inventory_selection(first.task_id, first.request_id,
            expected_revision=1, node_id=None, selected=True)
        assert selected["selected_file_count"] == 2
        if mode == "rebaseline":
            with pytest.raises(ValueError, match="acceptance"):
                registry.start_inventory_integrity(first.task_id, first.request_id, expected_revision=2,
                    mode=mode, accept_current_evidence=False, command_id="3" * 32, wire_intent=(mode,))
        second = registry.start_inventory_integrity(first.task_id, first.request_id, expected_revision=2,
            mode=mode, accept_current_evidence=True, command_id="3" * 32, wire_intent=(mode,))
        finish(second)
        summary = registry.open_inventory_view(first.task_id)
        assert summary["scan_scope"]["kind"] == "selection"
        assert summary["rollup"]["unverified"] == 2
        assert len(offered) == 2
        window = registry.get_inventory_window(first.task_id, expected_revision=summary["view_revision"], offset=0, limit=256)
        ordinary = window["integrity"]
        assert ordinary["session_id"] == second.session_id and ordinary["request_id"] == second.request_id
        assert ordinary["complete"] and not ordinary["gap"] and len(ordinary["items"]) == 2
        assert ordinary["outcome"] == "completed"
        assert {item["result"] for item in ordinary["items"]} == {"baselined"}
        assert registry.start_inventory_integrity(first.task_id, first.request_id, expected_revision=2,
            mode=mode, accept_current_evidence=True, command_id="3" * 32, wire_intent=(mode,)) == second
        third = registry.refresh_inventory(first.task_id, second.request_id, expected_revision=summary["view_revision"],
            node_id=None, command_id="4" * 32, wire_intent=("refresh",))
        finish(third)
        summary = registry.open_inventory_view(first.task_id)
        assert registry.get_inventory_window(first.task_id, expected_revision=summary["view_revision"], offset=0, limit=256)["integrity"] == ordinary
        registry.close_task(first.task_id, third.session_id)
        assert service._runtime._retained_inventory_integrity == {}
        assert service._lifecycle._start_receipts == {}
        assert registry._start_responses == {}


def test_inventory_refresh_publishes_modified_evidence_and_retains_prior_verified_result(tmp_path):
    import os
    from namisync.workflows import LocationCandidate

    root = tmp_path / "files"
    root.mkdir()
    path = root / "one.bin"
    path.write_bytes(b"unchanged bytes")
    with NamiSyncService(tmp_path / "ledger.db", tmp_path / "history.db") as service:
        service.initialize_database_contracts()
        registry = _make_registry(service, snapshot_wait=0.1)
        ids = iter(f"{index:032x}" for index in range(100, 200))

        def finish(start):
            _wait_terminal(service._dispatcher, start.session_id)
            _wait_terminal_snapshot(registry, start.task_id, start.session_id)
            _release_terminal(registry, start.task_id, start.session_id)
            summary = registry.open_inventory_view(start.task_id)
            window = registry.get_inventory_window(start.task_id,
                expected_revision=summary["view_revision"], offset=0, limit=256)
            return summary, window

        shell = registry.create_task_shell(next(ids))
        first = registry.start_setup_inventory(shell.task_id, LocationCandidate.literal(str(root)),
            command_id=next(ids), wire_intent=("inventory", str(root)))
        summary, _ = finish(first)
        current = first
        for mode in ("baseline", "verify"):
            current = registry.start_inventory_integrity(first.task_id, current.request_id,
                expected_revision=summary["view_revision"], mode=mode,
                accept_current_evidence=False, command_id=next(ids), wire_intent=(mode,))
            summary, window = finish(current)
        assert summary["scan_request_id"] == current.request_id
        assert window["rows"][0]["verification_state"] == "verified"
        prior_result = window["integrity"]
        assert prior_result["items"][0]["result"] == "verified"
        before = path.stat()
        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns + 2_000_000_000))
        refreshed = registry.refresh_inventory(first.task_id, current.request_id,
            expected_revision=summary["view_revision"], node_id=None,
            command_id=next(ids), wire_intent=("refresh",))
        summary, window = finish(refreshed)
        assert summary["scan_request_id"] == refreshed.request_id
        assert window["rows"][0]["verification_state"] == "modified"
        assert window["integrity"] == prior_result
        assert service.list_inventory(int(summary["location_id"]))[0].verification_state == "modified"
        fresh_shell = registry.create_task_shell(next(ids))
        fresh = registry.start_setup_inventory(fresh_shell.task_id, LocationCandidate.literal(str(root)),
            command_id=next(ids), wire_intent=("fresh-inventory", str(root)))
        _, fresh_window = finish(fresh)
        assert fresh_window["rows"][0]["verification_state"] == "modified"
        assert "integrity" not in fresh_window
        registry.close_task(first.task_id, refreshed.session_id)
        registry.close_task(fresh.task_id, fresh.session_id)


def test_inventory_kept_run_account_outlives_refresh_until_the_next_integrity_start(tmp_path):
    """The retained run's result and unrecorded items reach the window after a
    later scan (M2-B7 O5); a row naming another path gets none of them, and a
    new integrity start retires the run."""
    import os
    from namisync.core.integrity import IntegrityMode
    from namisync.workflows import LocationCandidate

    root = tmp_path / "files"
    root.mkdir()
    path = root / "one.bin"
    path.write_bytes(b"original bytes")
    with NamiSyncService(tmp_path / "ledger.db", tmp_path / "history.db") as service:
        service.initialize_database_contracts()
        registry = _make_registry(service, snapshot_wait=0.1)
        ids = iter(f"{index:032x}" for index in range(300, 400))
        terminals = {}

        def finish(start):
            _wait_terminal(service._dispatcher, start.session_id)
            terminals[start.session_id] = _wait_terminal_snapshot(
                registry, start.task_id, start.session_id)
            _release_terminal(registry, start.task_id, start.session_id)
            summary = registry.open_inventory_view(start.task_id)
            window = registry.get_inventory_window(start.task_id,
                expected_revision=summary["view_revision"], offset=0, limit=256)
            return summary, window

        def detail_integrity(summary, window):
            node = next(row["node_id"] for row in window["rows"] if row["row_id"] is not None)
            return registry.get_inventory_detail(first.task_id, expected_revision=summary["view_revision"],
                node_id=node)["integrity"]

        shell = registry.create_task_shell(next(ids))
        first = registry.start_setup_inventory(shell.task_id, LocationCandidate.literal(str(root)),
            command_id=next(ids), wire_intent=("inventory", str(root)))
        summary, _ = finish(first)
        baseline = registry.start_inventory_integrity(first.task_id, first.request_id,
            expected_revision=summary["view_revision"], mode="baseline",
            accept_current_evidence=False, command_id=next(ids), wire_intent=("baseline",))
        summary, window = finish(baseline)
        baselined = window["rows"][0]["verification_state"]
        # Same size and modified time with other bytes: Verify reads a mismatch.
        before = path.stat()
        path.write_bytes(b"changed! bytes")
        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
        runners = service._runtime._integrity_deps.runners
        original = runners[IntegrityMode.VERIFY]

        class Unrecording:
            # Every ledger write of the run fails, so its results are not recorded.
            def __init__(self, recorder):
                self._recorder = recorder

            def __getattr__(self, name):
                return getattr(self._recorder, name)

            def record_integrity(self, command):
                raise OSError("ledger unwritable")

            def record_verification_invalidation(self, command):
                raise OSError("ledger unwritable")

        runners[IntegrityMode.VERIFY] = lambda selection, context, recorder: original(
            selection, context, Unrecording(recorder))
        try:
            verify = registry.start_inventory_integrity(first.task_id, baseline.request_id,
                expected_revision=summary["view_revision"], mode="verify",
                accept_current_evidence=False, command_id=next(ids), wire_intent=("verify",))
            summary, window = finish(verify)
        finally:
            runners[IntegrityMode.VERIFY] = original
        kept = window["integrity"]
        assert kept["session_id"] == verify.session_id and kept["outcome"] == "completed"
        assert (kept["result"]["headline"], kept["result"]["recording"]) == ("mismatch", "degraded")
        assert [(item["result"], item["recording"]) for item in kept["items"]] == [("mismatched", "degraded")]
        assert kept["result"] == terminals[verify.session_id]["terminal_result"], "the snapshot's terminal_result shape"
        assert kept["ended_at"] is not None and kept["ended_at"] == terminals[verify.session_id]["ended_at"], \
            "the run's end, from its terminal record"
        assert window["rows"][0]["verification_state"] == baselined, "the ledger never received the mismatch"

        refreshed = registry.refresh_inventory(first.task_id, verify.request_id,
            expected_revision=summary["view_revision"], node_id=None,
            command_id=next(ids), wire_intent=("refresh",))
        summary, window = finish(refreshed)
        assert summary["scan_request_id"] == refreshed.request_id
        assert window["integrity"] == kept, "a later scan does not retire the run's account"
        assert detail_integrity(summary, window) == kept

        # A row that now names another path than the run admitted gets none of its items.
        state = registry._tasks[first.task_id].ordinary_integrity
        row_id = kept["items"][0]["row_id"]
        admitted = state.row_paths[row_id]
        state.row_paths[row_id] = "elsewhere.bin"
        moved = registry.get_inventory_window(first.task_id, expected_revision=summary["view_revision"],
            offset=0, limit=256)["integrity"]
        assert moved == {**kept, "items": []}
        assert detail_integrity(summary, window) == {**kept, "items": []}
        state.row_paths[row_id] = admitted

        again = registry.start_inventory_integrity(first.task_id, refreshed.request_id,
            expected_revision=summary["view_revision"], mode="verify",
            accept_current_evidence=False, command_id=next(ids), wire_intent=("verify-again",))
        summary, window = finish(again)
        assert window["integrity"]["session_id"] == again.session_id
        assert window["integrity"]["result"]["recording"] == "ok"
        assert [item["recording"] for item in window["integrity"]["items"]] == ["ok"]
        assert service._runtime.read_inventory_integrity(first.task_id).session_id == again.session_id
        registry.close_task(first.task_id, again.session_id)
        assert service._runtime._retained_inventory_integrity == {}


@pytest.mark.parametrize("available", [True, False, "close"])
def test_execution_inventory_real_ledger_read_selection_and_close(tmp_path, monkeypatch, available):
    from namisync.interfaces.service import NamiSyncService
    source, target = tmp_path / "source", tmp_path / "target"
    source.mkdir()
    target.mkdir()
    (source / "one.txt").write_text("execution bytes", encoding="utf-8")
    with NamiSyncService(tmp_path / "ledger.db", tmp_path / "history.db") as service:
        service.initialize_database_contracts()
        registry = _make_registry(service, snapshot_wait=0.1)
        def finish(start):
            _wait_terminal(service._dispatcher, start.session_id)
            _wait_terminal_snapshot(registry, start.task_id, start.session_id)
            _release_terminal(registry, start.task_id, start.session_id)
        planned = _start(registry, "1" * 32, source=str(source), target=str(target),
            options=service.read_setup_options())
        finish(planned)
        with pytest.raises(TaskUnavailableError):
            registry.open_inventory_view(planned.task_id)
        execution = registry.start_execution(planned.task_id, request_id=planned.request_id,
            expected_revision=0, destructive_acknowledged=False, command_id="2" * 32,
            wire_intent=("execute",))
        with pytest.raises(TaskUnavailableError):
            registry.open_inventory_view(planned.task_id)
        finish(execution)
        def refuse(*args, **kwargs):
            raise AssertionError("ledger browsing must not admit, scan or hash")
        monkeypatch.setattr(service._runtime, "prepare_inventory", refuse)
        monkeypatch.setattr(service._runtime._scanner, "scan", refuse)
        monkeypatch.setattr(service._runtime, "prepare_verify", refuse)
        if not available:
            from namisync.db.repositories import LedgerRepository
            from namisync.db.recorder import LedgerRecorder
            monkeypatch.setattr(LedgerRepository, "find_location", lambda *args: None)
            monkeypatch.setattr(LedgerRecorder, "ensure_location", refuse)
        before_locations = service.remembered_locations()
        if available == "close":
            original = service.get_task_execution_inventory
            def close_during_read(*args, **kwargs):
                publication = original(*args, **kwargs)
                registry.close_task(planned.task_id, execution.session_id)
                return publication
            monkeypatch.setattr(service, "get_task_execution_inventory", close_during_read)
            with pytest.raises(TaskUnavailableError):
                registry.open_inventory_view(planned.task_id)
            with pytest.raises(TaskUnavailableError):
                registry.open_plan_view(planned.task_id)
            with pytest.raises(TaskUnavailableError):
                original(planned.task_id, planned.request_id, execution.session_id)
            return
        if not available:
            with pytest.raises(TaskUnavailableError, match="unavailable"):
                registry.open_inventory_view(planned.task_id)
            assert service.remembered_locations() == before_locations
        else:
            publication = service.get_task_execution_inventory(planned.task_id, planned.request_id, execution.session_id)
            assert publication.scan_details is None
            for task_id, request_id, session_id in [
                ("task-" + "f" * 32, planned.request_id, execution.session_id),
                (planned.task_id, "f" * 32, execution.session_id),
                (planned.task_id, planned.request_id, "f" * 32),
            ]:
                with pytest.raises((TaskUnavailableError, ValueError)):
                    service.get_task_execution_inventory(task_id, request_id, session_id)
            summary = registry.open_inventory_view(planned.task_id)
            assert all(summary[key] is None for key in (
                "scan_request_id", "scan_complete", "scan_scope", "observed_count", "missing_count"))
            assert summary["warning_count"] == 0
            selected = registry.set_inventory_selection(planned.task_id, execution.request_id,
                expected_revision=0, node_id=None, selected=True)
            assert selected["selected_file_count"] == 1
            hidden = registry.update_inventory_view(planned.task_id, expected_revision=1,
                search_query="hidden", filters=frozenset(), sort_column=PlanSortColumn.PATH,
                sort_direction=SortDirection.ASCENDING, collapse_node_id=None, collapsed=None)
            assert hidden["hidden_selected_file_count"] == 1
            shown = registry.update_inventory_view(planned.task_id, expected_revision=2,
                search_query="", filters=frozenset(), sort_column=PlanSortColumn.PATH,
                sort_direction=SortDirection.ASCENDING, collapse_node_id=None, collapsed=None)
            window = registry.get_inventory_window(planned.task_id, expected_revision=3, offset=0, limit=256)
            node_id = next(row["node_id"] for row in window["rows"] if row["row_id"] is not None)
            assert registry.get_inventory_detail(planned.task_id, expected_revision=3, node_id=node_id)["disposition"] == "current"
            assert registry.open_inventory_view(planned.task_id) == {**shown, "disposition": "current"}
            assert service.remembered_locations() == before_locations
        plan = registry.open_plan_view(planned.task_id)
        plan_window = registry.get_plan_window(planned.task_id, expected_revision=plan["view_revision"], offset=0, limit=256)
        if available:
            assert registry.get_plan_detail(planned.task_id, expected_revision=plan["view_revision"],
                node_id=plan_window["rows"][0]["node_id"])["disposition"] == "current"
        registry.close_task(planned.task_id, execution.session_id)
        with pytest.raises(TaskUnavailableError):
            registry.open_inventory_view(planned.task_id)


@pytest.mark.parametrize("refresh_before", [False, True])
def test_execution_inventory_visibility_preserves_original_review(tmp_path, refresh_before):
    from namisync.interfaces.service import NamiSyncService
    source, target = tmp_path / "source", tmp_path / "target"
    source.mkdir()
    target.mkdir()
    (source / "one.txt").write_text("execution bytes", encoding="utf-8")
    stale = target / "stale.txt"
    stale.write_text("missing later", encoding="utf-8")
    with NamiSyncService(tmp_path / "ledger.db", tmp_path / "history.db") as service:
        service.initialize_database_contracts()
        seeded = service.start_inventory(root_path=str(target))
        _wait_terminal(service._dispatcher, seeded.session_id)
        service.close_session(seeded.session_id)
        stale.unlink()
        missing_scan = service.start_inventory(root_path=str(target))
        _wait_terminal(service._dispatcher, missing_scan.session_id)
        service.close_session(missing_scan.session_id)
        registry = _make_registry(service, snapshot_wait=0.1)
        def finish(start):
            _wait_terminal(service._dispatcher, start.session_id)
            _wait_terminal_snapshot(registry, start.task_id, start.session_id)
            _release_terminal(registry, start.task_id, start.session_id)
        planned = _start(registry, "1" * 32, source=str(source), target=str(target),
            options=service.read_setup_options())
        finish(planned)
        execution = registry.start_execution(planned.task_id, request_id=planned.request_id,
            expected_revision=0, destructive_acknowledged=False, command_id="2" * 32,
            wire_intent=("execute",))
        finish(execution)
        original = registry._execution_summary_locked(registry._tasks[planned.task_id])
        current = execution
        view = registry.open_inventory_view(planned.task_id)
        assert view["scan_request_id"] is None
        if refresh_before:
            current = registry.refresh_inventory(planned.task_id, execution.request_id,
                expected_revision=view["view_revision"], node_id=None,
                command_id="8" * 32, wire_intent=("refresh",))
            finish(current)
            view = registry.open_inventory_view(planned.task_id)
            assert view["scan_request_id"] == current.request_id
        projection = registry._inventory_views[planned.task_id].projection
        location_id = projection.location_id
        missing = next(row for row in service._runtime.list_inventory(location_id)
            if row.rel_path == "stale.txt")
        node_id = projection.node_id_by_row_id[missing.row_id]
        result = _visibility(registry, current, revision=view["view_revision"], node_id=node_id)
        assert result["applied"] == 1 and result["unresolved_count"] == 0
        assert _visibility(registry, current, revision=view["view_revision"], node_id=node_id) == result
        assert next(row for row in service._runtime.list_inventory(location_id)
            if row.row_id == missing.row_id).acknowledged_at is not None
        restored = _visibility(registry, current, action="restore",
            revision=view["view_revision"] + 1, node_id=node_id, command_id="7" * 32)
        assert restored["applied"] == 1 and restored["unresolved_count"] == 0
        assert next(row for row in service._runtime.list_inventory(location_id)
            if row.row_id == missing.row_id).acknowledged_at is None
        assert registry._execution_summary_locked(registry._tasks[planned.task_id]) == original
        assert registry.open_plan_view(planned.task_id)["request_id"] == planned.request_id
        registry.close_task(planned.task_id, current.session_id)
        assert service._visibility_receipts == {}
        assert service._runtime._retained_execution_reviews == {}


@pytest.mark.parametrize("linked", [False, True])
@pytest.mark.parametrize("state,expected", [
    ("unchanged", ["verified"]), ("changed", ["modified"]),
    ("missing", ["missing"]), ("rowless", ["baselined"]),
    ("rowless-missing", []), ("uncopied", []),
])
def test_execution_copied_verify_uses_ordinary_current_state_and_repeats(tmp_path, monkeypatch, linked, state, expected):
    from namisync.db.connections import connect_ledger_writer
    from namisync.interfaces.service import NamiSyncService
    from namisync.workflows import LocationCandidate
    source, target = tmp_path / "source", tmp_path / "target"
    source.mkdir()
    target.mkdir()
    if state != "uncopied":
        (source / "one.txt").write_bytes(b"copied bytes")
    else:
        (source / "folder").mkdir()
    with NamiSyncService(tmp_path / "ledger.db", tmp_path / "history.db") as service:
        service.initialize_database_contracts()
        registry = _make_registry(service, snapshot_wait=0.1)
        def finish(start):
            _wait_terminal(service._dispatcher, start.session_id)
            snapshot = _wait_terminal_snapshot(registry, start.task_id, start.session_id)
            integrity = registry._tasks[start.task_id].ordinary_integrity
            if integrity is not None and integrity.items:
                assert snapshot["last_settled_integrity_item_id"] == f"{integrity.location_id}:{next(reversed(integrity.items))}"
            assert snapshot["active_item"] is None
            _release_terminal(registry, start.task_id, start.session_id)
            return registry.open_inventory_view(start.task_id)
        shell = registry.create_task_shell("1" * 32)
        planned = registry.start_setup_plan(shell.task_id,
            LocationCandidate.literal(str(source)), LocationCandidate.literal(str(target)),
            replace(service.read_setup_options(), verify_after_execute=linked),
            command_id="2" * 32, wire_intent=("plan", linked))
        _wait_terminal(service._dispatcher, planned.session_id)
        _wait_terminal_snapshot(registry, planned.task_id, planned.session_id)
        _release_terminal(registry, planned.task_id, planned.session_id)
        execution = registry.start_execution(planned.task_id, request_id=planned.request_id,
            expected_revision=0, destructive_acknowledged=False, command_id="3" * 32,
            wire_intent=("execute",))
        view = finish(execution)
        original = registry._execution_summary_locked(registry._tasks[planned.task_id])
        if state == "uncopied":
            assert original["has_successful_copied_files"] is False
            before_starts = dict(registry._start_responses)
            with pytest.raises(ValueError, match="selected files"):
                registry.start_inventory_integrity(planned.task_id, execution.request_id,
                    expected_revision=view["view_revision"], mode="verify", scope="copied",
                    accept_current_evidence=False, command_id="6" * 32, wire_intent=("empty-copied",))
            assert registry._start_responses == before_starts
            assert registry._tasks[planned.task_id].session_id == execution.session_id
            assert registry._tasks[planned.task_id].ordinary_integrity is None
            registry.close_task(planned.task_id, execution.session_id)
            return
        assert original["has_successful_copied_files"] is True
        if state == "unchanged":
            (target / "outside.bin").write_bytes(b"outside copied scope")
            refreshed = registry.refresh_inventory(planned.task_id, execution.request_id,
                expected_revision=view["view_revision"], node_id=None,
                command_id="8" * 32, wire_intent=("refresh-before-copied",))
            view = finish(refreshed)
            projection = registry._inventory_views[planned.task_id].projection
            outside = next(node.node_id for node in projection.nodes if node.rel_path == "outside.bin")
            assert view["selected_file_count"] == 0
            view = registry.set_inventory_selection(planned.task_id, refreshed.request_id,
                expected_revision=view["view_revision"], node_id=outside, selected=True)
            assert view["selected_file_count"] == 1
        if state.startswith("rowless"):
            writer = connect_ledger_writer(tmp_path / "ledger.db")
            try:
                writer.execute("DELETE FROM inventory")
                writer.commit()
            finally:
                writer.close()
        if "missing" in state:
            (target / "one.txt").unlink()
        elif state == "changed":
            (target / "one.txt").write_bytes(b"changed bytes with different length")
        for index in range(2):
            command_id = f"{index + 4:032x}"
            current_request = registry._tasks[planned.task_id].request_id
            started = registry.start_inventory_integrity(planned.task_id, current_request,
                expected_revision=view["view_revision"], mode="verify", scope="copied",
                accept_current_evidence=False, command_id=command_id,
                wire_intent=("copied", index))
            prior_revision = view["view_revision"]
            live = registry.list_tasks().tasks[0]
            assert live.session_id == started.session_id
            assert live.execution_session_id == execution.session_id
            view = finish(started)
            assert registry.list_tasks().tasks[0] == replace(
                live, session_state="completed", session_released=True,
                check_unanswered=state in {"changed", "missing"},
            )
            assert registry.start_inventory_integrity(planned.task_id, current_request,
                expected_revision=prior_revision, mode="verify", scope="copied",
                accept_current_evidence=False, command_id=command_id,
                wire_intent=("copied", index)) == started
            overlay = registry.get_inventory_window(planned.task_id,
                expected_revision=view["view_revision"], offset=0, limit=256)["integrity"]
            assert overlay["complete"] and overlay["session_id"] == started.session_id
            assert [item["result"] for item in overlay["items"]] == (
                ["verified"] if state == "rowless" and index else expected)
            assert view["scan_request_id"] == started.request_id
            assert registry._execution_summary_locked(registry._tasks[planned.task_id]) == original
            if state == "unchanged" and index == 0:
                before_tasks = registry.list_tasks()
                task = registry._tasks[planned.task_id]
                original_operation = next(iter(task.execution_operation_results.values()))
                plan_view = registry.open_plan_view(planned.task_id)
                before_plan = registry.get_plan_window(planned.task_id,
                    expected_revision=plan_view["view_revision"], offset=0, limit=256)
                failed_sinks, transition_summaries = [], []
                def refuse_replacement(task_id, request_id, **kwargs):
                    sink = kwargs["delivery_factory"](task_id)
                    failed_sinks.append(sink)
                    sink(replace(_event(1), session_id="f" * 32))
                    transition_summaries.append(registry.list_tasks())
                    raise RuntimeError("ordinary replacement refused")
                with monkeypatch.context() as failure:
                    failure.setattr(service, "start_task_inventory_integrity", refuse_replacement)
                    with pytest.raises(RuntimeError, match="task start failed"):
                        registry.start_inventory_integrity(planned.task_id, started.request_id,
                            expected_revision=view["view_revision"], mode="baseline", scope="selected",
                            accept_current_evidence=False, command_id="a" * 32,
                            wire_intent=("failed-replacement",))
                assert transition_summaries == [before_tasks]
                failed_sinks[0](replace(_event(2), session_id="f" * 32))
                assert registry.list_tasks() == before_tasks
                assert next(iter(task.execution_operation_results.values())) is original_operation
                assert registry._tasks[planned.task_id].presentation_state.session_id == started.session_id
                assert registry.get_inventory_window(planned.task_id,
                    expected_revision=view["view_revision"], offset=0, limit=256)["integrity"] == overlay
                assert registry.get_plan_window(planned.task_id,
                    expected_revision=plan_view["view_revision"], offset=0, limit=256) == before_plan
                assert registry._execution_summary_locked(registry._tasks[planned.task_id]) == original
            if state == "unchanged":
                review = service._runtime._retained_execution_reviews[planned.task_id]
                operation_ids = tuple(review.operation_items)
                evidence = service.read_task_execution_evidence(planned.task_id, operation_ids)
                assert [item.state.value for item in evidence.results] == ["superseded"]
            if state == "rowless" and index == 0:
                result = service.read_task_inventory_integrity(planned.task_id).result
                assert result.integrity == "baselined"
                assert result.headline == "verification-incomplete"
        assert registry.open_plan_view(planned.task_id)["request_id"] == planned.request_id
        if state == "unchanged":
            service.read_task_copied_paths = lambda task_id: ()
            with pytest.raises(ValueError, match="selected files"):
                registry.start_inventory_integrity(planned.task_id, started.request_id,
                    expected_revision=view["view_revision"], mode="verify", scope="copied",
                    accept_current_evidence=False, command_id="6" * 32, wire_intent=("empty-copied",))
            assert "6" * 32 not in registry._start_responses
            assert registry._tasks[planned.task_id].session_id == started.session_id
        registry.close_task(planned.task_id, started.session_id)
        assert service._runtime._retained_inventory_integrity == {}
        assert service._runtime._retained_execution_reviews == {}


@pytest.mark.parametrize("restart", [True, False])
def test_resume_copied_verify_keeps_unavailable_row_distinct_from_replacement(tmp_path, restart):
    from contextlib import closing
    from namisync.db.connections import connect_ledger_writer
    from tests.interfaces.web._drain_fixtures import _recovery_desktop
    from tests.interfaces.web._recovery_child import _await_pause, _pause_after_item

    source, target = tmp_path / "source", tmp_path / "target"
    source.mkdir()
    target.mkdir()
    for name in ("one", "two", "three"):
        (source / name).write_text(name)
    with _recovery_desktop(tmp_path) as (service, registry, store):
        plan = _start(registry, source=str(source), target=str(target))
        _wait_terminal_snapshot(registry, plan.task_id, plan.session_id)
        _release_terminal(registry, plan.task_id, plan.session_id)
        execution = registry.start_execution(
            plan.task_id, request_id=plan.request_id, expected_revision=0,
            destructive_acknowledged=False, command_id="2" * 32, wire_intent=("execute",),
        )
        _wait_terminal_snapshot(registry, plan.task_id, execution.session_id)
        _release_terminal(registry, plan.task_id, execution.session_id)
        view = registry.open_inventory_view(plan.task_id)
        with _pause_after_item(service, "verify"):
            check = registry.start_inventory_integrity(
                plan.task_id, execution.request_id, expected_revision=view["view_revision"],
                mode="verify", scope="copied", accept_current_evidence=False,
                command_id="3" * 32, wire_intent=("copied",),
            )
            first = _await_pause(service, check.session_id).checkpoint
        lost = first.selection_item_ids[1]
        old_name = first.selection_paths[1]
        ledger = service._runtime.ledger_path
        assert store.read()[0].queue.started_at
        if not restart:
            # The third row now occupies the already checked first row's path.
            prior, _, moved = first.selection_paths
            (target / moved).replace(target / prior)
            with closing(connect_ledger_writer(ledger)) as connection:
                ids = [key.split(":")[1] for key in first.selection_item_ids]
                connection.execute("DELETE FROM inventory WHERE id=?", (ids[0],))
                connection.execute("UPDATE inventory SET rel_path=?, rel_path_key=? WHERE id=?",
                                   (prior, prior.upper(), ids[2]))
                connection.commit()
            assert registry.control_all_tasks("resume").resumed == 1
            _wait_terminal_snapshot(registry, plan.task_id, check.session_id)
            _release_terminal(registry, plan.task_id, check.session_id)
            items = service.read_task_inventory_integrity(plan.task_id).items
            assert [item.row_id for item in items] == ids
            assert [item.path for item in items] == [prior, old_name, prior]
            assert all(item.result == "verified" for item in items)
            return

    # Leave the file on disk. Refresh can find it again under a different id.
    with closing(connect_ledger_writer(ledger)) as connection:
        assert connection.execute("DELETE FROM inventory WHERE id=?", (lost.split(":")[1],)).rowcount == 1
        connection.commit()
    assert (target / old_name).is_file()
    with _recovery_desktop(tmp_path) as (service, registry, store):
        with _pause_after_item(service, "verify"):
            assert registry.control_all_tasks("resume").resumed == 1
            second = _await_pause(service, check.session_id).checkpoint
        assert dict(second.completed_bytes)[lost] == 0
        assert len(second.completed_bytes) == 2
        assert store.read()[0].queue.started_at
    with _recovery_desktop(tmp_path) as (service, registry, store):
        view = registry.open_inventory_view(plan.task_id)
        assert view["selected_file_count"] == 2
        assert registry.control_integrity(plan.task_id, check.session_id, "resume").accepted
        ended = _wait_terminal_snapshot(registry, plan.task_id, check.session_id)
        assert ended["terminal_result"]["integrity"] == "incomplete"
        _release_terminal(registry, plan.task_id, check.session_id)
        assert store.read()[0].last_run == execution.request_id
        result = service.read_task_inventory_integrity(plan.task_id)
        assert [item.result for item in result.items] == ["verified", "error", "verified"]
        unavailable = result.items[1]
        assert unavailable.item_id == lost and unavailable.path == old_name
        assert unavailable.reason is None and unavailable.detail.startswith("Not checked")
        history = service.get_history_items(check.request_id)
        assert tuple(entry.item for entry in history.items) == result.items
        assert service.get_history_summary(check.request_id).integrity_status == "incomplete"


def test_copied_overlay_admits_new_rows_but_keeps_path_row_bijection():
    from namisync.interfaces.web.drain import _InventoryIntegrityState, ObservationConflictError
    from namisync.workflows import CopiedSubjectScope
    owner = _InventoryIntegrityState("verify", 7, frozenset(), copied_scope=CopiedSubjectScope(("one.bin", "two.bin")))
    item = {"row_id": "1", "location_id": "7", "path": "one.bin", "phase": "verify",
        "result": "verified", "reason": None, "recording": "ok", "record_disposition": None,
        "detail_omitted_count": 0}
    owner.add(item)
    owner.add({**item, "path": "ONE.BIN"})
    bindings = (dict(owner.path_rows), dict(owner.row_paths))
    for variation in ({"row_id": "2"}, {"path": "two.bin"}, {"path": "outside.bin"},
                      {"path": "..\\one.bin"}, {"location_id": "8"}, {"phase": "baseline"}):
        with pytest.raises(ValueError if variation.get("path") == "..\\one.bin" else ObservationConflictError):
            owner.add({**item, **variation})
        assert (owner.path_rows, owner.row_paths) == bindings
    with pytest.raises(ObservationConflictError, match="changed its outcome"):
        owner.add({**item, "result": "mismatch"})
    assert (owner.path_rows, owner.row_paths) == bindings
    assert len(owner.items) == 1


@pytest.mark.parametrize("action", ["resume", "cancel"])
@pytest.mark.parametrize("completed_before_pause", [0, 1])
def test_copied_dispatcher_partial_pause_and_terminal_reconciliation(tmp_path, monkeypatch, action, completed_before_pause):
    from namisync.core.session import RunContext, SessionState
    from namisync.interfaces.service import NamiSyncService
    from namisync.core.integrity import IntegrityMode
    from namisync.workflows.runtime import LocalWorkflowRuntime
    from _inventory_fixtures import _wait_for
    started, release, gap_delivered = Event(), Event(), Event()
    calls = []
    original = None
    def gated(selection, context, recorder):
        calls.append(tuple(item.item_id for item in selection.pending))
        def pause_after_first():
            context.run.checkpoint()
            if selection.completed_count == completed_before_pause and len(calls) == 1:
                started.set()
                assert release.wait(pause_deadline - monotonic())
                context.run.checkpoint()
        return original(selection,
            replace(context, run=RunContext(context.run.emit, pause_after_first)), recorder)
    source, target = tmp_path / "source", tmp_path / "target"
    source.mkdir()
    target.mkdir()
    for index in range(2):
        (source / f"{index}.txt").write_text(f"bytes {index}", encoding="utf-8")
    with NamiSyncService(tmp_path / "ledger.db", tmp_path / "history.db") as service:
        service.initialize_database_contracts()
        registry = _make_registry(service, snapshot_wait=0.1)
        def finish(start):
            _wait_terminal(service._dispatcher, start.session_id)
            _wait_terminal_snapshot(registry, start.task_id, start.session_id)
            manual_state = registry._tasks[start.task_id].ordinary_integrity
            if manual_state is not None:
                assert manual_state.gap and not manual_state.complete
                assert manual_state.items == {}
            _release_terminal(registry, start.task_id, start.session_id)
        planned = _start(registry, "1" * 32, source=str(source), target=str(target),
            options=service.read_setup_options())
        finish(planned)
        execution = registry.start_execution(planned.task_id, request_id=planned.request_id,
            expected_revision=0, destructive_acknowledged=False,
            command_id="2" * 32, wire_intent=("execute",))
        finish(execution)
        original = service._runtime._integrity_deps.runners[IntegrityMode.VERIFY]
        service._runtime._integrity_deps.runners[IntegrityMode.VERIFY] = gated
        original_start = service.start_task_inventory_integrity
        def lossy_start(task_id, execution_session_id, **kwargs):
            factory = kwargs["delivery_factory"]
            def delivery(task_id):
                sink = factory(task_id)
                def accept(update):
                    if type(update) is SessionEventView and update.body_type in {"PhaseChanged", "IntegrityOutcome"}:
                        sink(replace(update, body_type="Gap", body={"first_missed_seq": update.sequence}))
                        gap_delivered.set()
                    else:
                        sink(update)
                return accept
            return original_start(task_id, execution_session_id, **{**kwargs, "delivery_factory": delivery})
        monkeypatch.setattr(service, "start_task_inventory_integrity", lossy_start)
        view = registry.open_inventory_view(planned.task_id)
        # Volume admission and the independent Gap observer share one pause deadline.
        pause_deadline = monotonic() + _TERMINAL_SECONDS
        manual = registry.start_inventory_integrity(planned.task_id, execution.request_id,
            expected_revision=view["view_revision"], mode="verify", scope="copied",
            accept_current_evidence=False, command_id="3" * 32, wire_intent=("copied",))

        def browse_live(search_query):
            view = registry.open_inventory_view(planned.task_id)
            view = registry.update_inventory_view(planned.task_id,
                expected_revision=view["view_revision"], search_query=search_query, filters=frozenset(),
                sort_column=PlanSortColumn.PATH, sort_direction=SortDirection.ASCENDING,
                collapse_node_id=None, collapsed=None)
            window = registry.get_inventory_window(planned.task_id,
                expected_revision=view["view_revision"], offset=0, limit=256)
            overlay = window["integrity"]
            assert overlay["session_id"] == manual.session_id
            assert overlay["gap"] and not overlay["complete"] and overlay["items"] == []
            assert overlay["outcome"] is None
            node_id = next(row["node_id"] for row in window["rows"] if row["row_id"] is not None)
            detail = registry.get_inventory_detail(planned.task_id,
                expected_revision=view["view_revision"], node_id=node_id)
            assert detail["disposition"] == "current"
            detail_overlay = detail["integrity"]
            assert detail_overlay["revision"] >= overlay["revision"]
            assert detail_overlay == {**overlay, "revision": detail_overlay["revision"]}
            with pytest.raises(TaskUnavailableError):
                registry.set_inventory_selection(planned.task_id, manual.request_id,
                    expected_revision=view["view_revision"], node_id=None, selected=True)
            with pytest.raises(TaskUnavailableError):
                registry.refresh_inventory(planned.task_id, manual.request_id,
                    expected_revision=view["view_revision"], node_id=None,
                    command_id="4" * 32, wire_intent=("refresh-live",))
            with pytest.raises(TaskUnavailableError):
                registry.start_inventory_integrity(planned.task_id, manual.request_id,
                    expected_revision=view["view_revision"], mode="verify",
                    accept_current_evidence=False, command_id="5" * 32,
                    wire_intent=("verify-live",))

        try:
            owner = registry._tasks[planned.task_id].ordinary_integrity
            assert owner is not None and len(owner.copied_scope.path_keys) == 2
            subject_index = owner.copied_scope
            assert started.wait(pause_deadline - monotonic())
            assert gap_delivered.wait(pause_deadline - monotonic())
            browse_live("txt")
            assert registry.control_integrity(planned.task_id, manual.session_id, "pause").accepted
            release.set()
            _wait_for(
                service._dispatcher, manual.session_id, SessionState.PAUSED,
                timeout=pause_deadline - monotonic(),
            )
            browse_live("")
            assert registry.control_integrity(planned.task_id, manual.session_id, action).accepted
            finish(manual)
            view = registry.open_inventory_view(planned.task_id)
            overlay = registry.get_inventory_window(planned.task_id,
                expected_revision=view["view_revision"], offset=0, limit=256)["integrity"]
            assert overlay["complete"] and not overlay["gap"]
            assert len(overlay["items"]) == (2 if action == "resume" else completed_before_pause)
            assert overlay["outcome"] == ("completed" if action == "resume" else "canceled")
            assert all(item["result"] == "verified" for item in overlay["items"])
            assert owner.copied_scope is subject_index
            assert len(calls) == (2 if action == "resume" else 1)
            assert registry._tasks[planned.task_id].execution_session_id == execution.session_id
            registry.close_task(planned.task_id, manual.session_id)
            with pytest.raises(TaskUnavailableError):
                registry.open_inventory_view(planned.task_id)
            assert service._runtime._retained_execution_reviews == {}
            assert service._runtime._retained_inventory_integrity == {}
        finally:
            release.set()


@pytest.mark.parametrize("action", ["resume", "cancel"])
def test_inventory_ordinary_live_control_terminal_repair_and_zero_replacement(tmp_path, action):
    from threading import Event
    from namisync.core.integrity import IntegrityMode
    from namisync.core.session import SessionState
    from namisync.interfaces.service import NamiSyncService
    from namisync.workflows import LocationCandidate
    from _inventory_fixtures import _wait_for
    root = tmp_path / "files"
    root.mkdir()
    (root / "one.bin").write_bytes(b"ordinary bytes")
    with NamiSyncService(tmp_path / "ledger.db", tmp_path / "history.db") as service:
        service.initialize_database_contracts()
        registry = _make_registry(service, snapshot_wait=0.1)
        def finish(start):
            _wait_terminal(service._dispatcher, start.session_id)
            _wait_terminal_snapshot(registry, start.task_id, start.session_id)
            _release_terminal(registry, start.task_id, start.session_id)
            return registry.open_inventory_view(start.task_id)
        shell = registry.create_task_shell("1" * 32)
        first = registry.start_setup_inventory(shell.task_id, LocationCandidate.literal(str(root)),
            command_id="2" * 32, wire_intent=("inventory", str(root)))
        finish(first)
        selected = registry.set_inventory_selection(first.task_id, first.request_id, expected_revision=0, node_id=None, selected=True)
        assert selected["disposition"] == "noop" and selected["selected_file_count"] == 1
        baseline = registry.start_inventory_integrity(first.task_id, first.request_id, expected_revision=selected["view_revision"],
            mode="baseline", accept_current_evidence=False, command_id="3" * 32, wire_intent=("baseline",))
        summary = finish(baseline)
        started, release = Event(), Event()
        original = service._runtime._integrity_deps.runners[IntegrityMode.VERIFY]
        calls = []
        def gated(selection, context, recorder):
            calls.append(tuple(item.row_id for item in selection.pending))
            if len(calls) == 1:
                started.set()
                assert release.wait(5)
                context.run.checkpoint()
                pytest.fail("pause must leave the first invocation")
            return original(selection, context, recorder)
        service._runtime._integrity_deps.runners[IntegrityMode.VERIFY] = gated
        current = registry.start_inventory_integrity(first.task_id, baseline.request_id,
            expected_revision=summary["view_revision"], mode="verify", accept_current_evidence=False,
            command_id="4" * 32, wire_intent=("verify",))
        try:
            assert started.wait(5)
            before = registry.get_inventory_window(first.task_id, expected_revision=summary["view_revision"], offset=0, limit=256)["integrity"]
            assert before["session_id"] == current.session_id and before["items"] == [] and not before["complete"]
            assert before["outcome"] is None
            with pytest.raises(TaskUnavailableError):
                registry.control_integrity(first.task_id, baseline.session_id, "cancel")
            assert registry.control_integrity(first.task_id, current.session_id, "pause").accepted
            release.set()
            _wait_for(service._dispatcher, current.session_id, SessionState.PAUSED)
            assert registry.control_integrity(first.task_id, current.session_id, action).accepted
            summary = finish(current)
            result = registry.get_inventory_window(first.task_id, expected_revision=summary["view_revision"], offset=0, limit=256)["integrity"]
            assert result["complete"] and not result["gap"]
            assert [item["result"] for item in result["items"]] == (["verified"] if action == "resume" else [])
            assert result["outcome"] == ("completed" if action == "resume" else "canceled")
            assert len(calls) == (2 if action == "resume" else 1)
            # An admitted baseline with no eligible unbaselined members replaces all previous outcomes.
            empty = registry.start_inventory_integrity(first.task_id, current.request_id,
                expected_revision=summary["view_revision"], mode="baseline", accept_current_evidence=False,
                command_id="5" * 32, wire_intent=("baseline-again",))
            summary = finish(empty)
            result = registry.get_inventory_window(first.task_id, expected_revision=summary["view_revision"], offset=0, limit=256)["integrity"]
            assert result["session_id"] == empty.session_id and result["items"] == [] and result["complete"]
            registry.close_task(first.task_id, empty.session_id)
        finally:
            release.set()


def test_inventory_ordinary_verify_with_degraded_audit_reaches_the_snapshot_terminal_result(tmp_path):
    from namisync.workflows import LocationCandidate
    root = tmp_path / "files"
    root.mkdir()
    (root / "one.bin").write_bytes(b"ordinary bytes")
    with NamiSyncService(tmp_path / "ledger.db", tmp_path / "history.db") as service:
        service.initialize_database_contracts()
        registry = _make_registry(service, snapshot_wait=0.1)
        def finish(start):
            _wait_terminal(service._dispatcher, start.session_id)
            snapshot = _wait_terminal_snapshot(registry, start.task_id, start.session_id)
            _release_terminal(registry, start.task_id, start.session_id)
            return snapshot
        shell = registry.create_task_shell("1" * 32)
        first = registry.start_setup_inventory(shell.task_id, LocationCandidate.literal(str(root)),
            command_id="2" * 32, wire_intent=("inventory", str(root)))
        finish(first)
        registry.open_inventory_view(first.task_id)
        selected = registry.set_inventory_selection(first.task_id, first.request_id,
            expected_revision=0, node_id=None, selected=True)
        baseline = registry.start_inventory_integrity(first.task_id, first.request_id,
            expected_revision=selected["view_revision"], mode="baseline", accept_current_evidence=False,
            command_id="3" * 32, wire_intent=("baseline",))
        healthy = finish(baseline)["terminal_result"]
        assert (healthy["headline"], healthy["recording"], healthy["audit"]) == ("success", "ok", "ok")
        summary = registry.open_inventory_view(first.task_id)
        # A factory failure other than a refusal degrades the next run's audit; the run itself completes.
        def fail(record):
            raise OSError("history unreadable")
        service._dispatcher._audit_factory = fail
        verify = registry.start_inventory_integrity(first.task_id, baseline.request_id,
            expected_revision=summary["view_revision"], mode="verify", accept_current_evidence=False,
            command_id="4" * 32, wire_intent=("verify",))
        terminal = finish(verify)
        result = terminal["terminal_result"]
        assert terminal["session_state"] == "completed"
        assert (result["headline"], result["integrity"], result["recording"], result["audit"]) == (
            "degraded", "verified", "ok", "degraded")
        assert result["recording_degraded_items"] == 0 and not result["recording_issues"]
        registry.close_task(first.task_id, verify.session_id)


@pytest.mark.parametrize("after_factory", [False, True])
def test_inventory_ordinary_failed_admission_preserves_publication_and_exact_original(after_factory):
    registry, service, start, _ = _inventory_refresh_registry()
    registry.set_inventory_selection(start.task_id, start.request_id, expected_revision=0, node_id=None, selected=True)
    prior = registry.get_inventory_window(start.task_id, expected_revision=1, offset=0, limit=256)
    assert prior["rows"]
    calls = []
    def refuse(task_id, request_id, **kwargs):
        calls.append(kwargs)
        if after_factory:
            kwargs["delivery_factory"](task_id)
        raise RuntimeError("admission unavailable")
    service.start_task_inventory_integrity = refuse
    def attempt(revision=1, intent=("ordinary",)):
        return registry.start_inventory_integrity(start.task_id, start.request_id, expected_revision=revision,
            mode="verify", accept_current_evidence=False, command_id="a" * 32, wire_intent=intent)
    with pytest.raises(RuntimeError):
        attempt()
    assert len(calls) == 1 and calls[0]["selected_paths"] == (r"folder\one.txt",)
    assert registry._tasks[start.task_id].session_id == start.session_id
    assert registry.get_inventory_window(start.task_id, expected_revision=1, offset=0, limit=256) == prior
    registry.set_inventory_selection(start.task_id, start.request_id, expected_revision=1, node_id=None, selected=False)
    with pytest.raises(RuntimeError):
        attempt()
    assert len(calls) == 1
    with pytest.raises(TaskIntentConflictError):
        attempt(intent=("changed",))


class _Checks:
    """One task over a real ledger whose current view can start checks; ``a.txt`` alone has a baseline."""

    def __init__(self, folder, monkeypatch, kind, *, verify_after_execute=False):
        self.kind, self.source, self.root = kind, folder / "source", folder / "checked"
        self.other = folder / "other"
        for made in (self.source, self.root, self.other):
            made.mkdir()
        (self.source / "a.txt").write_bytes(b"first")
        (self.root / "b.txt").write_bytes(b"second")
        self.options = replace(
            SETUP_OPTIONS, deletion_policy="additive", verify_after_execute=verify_after_execute)
        self.ids = (f"{index:032x}" for index in range(1, 1000))
        # What the next scans do before they scan; the runtime takes its scanner here.
        self.before_scan = lambda: None
        scan = WalkingScanner.scan

        def scanned(*args, **kwargs):
            self.before_scan()
            return scan(*args, **kwargs)

        monkeypatch.setattr(WalkingScanner, "scan", scanned)
        self.service = NamiSyncService(folder / "ledger.db", folder / "history.db")
        self.service.initialize_database_contracts()
        self.registry = _make_registry(self.service, snapshot_wait=0.1)

    def end(self, start):
        """The session's terminal snapshot, once the page released it."""

        _wait_terminal(self.service._dispatcher, start.session_id)
        snapshot = _wait_terminal_snapshot(self.registry, start.task_id, start.session_id)
        _release_terminal(self.registry, start.task_id, start.session_id)
        return snapshot

    def scan(self, root):
        shell = self.registry.create_task_shell(next(self.ids))
        return self.registry.start_setup_inventory(
            shell.task_id, LocationCandidate.literal(str(root)),
            command_id=next(self.ids), wire_intent=("inventory", str(root)))

    def plan(self):
        plan = _start(self.registry, next(self.ids), source=str(self.source), target=str(self.root),
                      options=self.options)
        assert self.end(plan)["session_state"] == "completed"
        return plan

    def execute(self, plan):
        return self.registry.start_execution(
            plan.task_id, request_id=plan.request_id, expected_revision=0, destructive_acknowledged=False,
            command_id=next(self.ids), wire_intent=("execute",))

    def ready(self):
        """The task after its latest completed scan."""

        if self.kind == "inventory":
            (self.root / "a.txt").write_bytes(b"first")
            first = self.scan(self.root)
            assert self.end(first)["session_state"] == "completed"
            self.select(first, "a.txt")
            latest = self.check(first, "baseline")
        else:
            first = self.execute(self.plan())
            assert self.end(first)["session_state"] == "completed"
            latest = self.refresh(first)
        assert self.end(latest)["session_state"] == "completed"
        return latest

    def refresh(self, start):
        view = self.registry.open_inventory_view(start.task_id)
        return self.registry.refresh_inventory(
            start.task_id, view["request_id"], expected_revision=view["view_revision"], node_id=None,
            command_id=next(self.ids), wire_intent=("refresh",))

    def check(self, start, mode, scope="selected"):
        view = self.registry.open_inventory_view(start.task_id)
        return self.registry.start_inventory_integrity(
            start.task_id, view["request_id"], expected_revision=view["view_revision"], mode=mode, scope=scope,
            accept_current_evidence=mode == "rebaseline", command_id=next(self.ids), wire_intent=(mode, scope))

    def select(self, start, name):
        """Select this file alone."""

        view = self.registry.open_inventory_view(start.task_id)
        nodes = self.registry._inventory_views[start.task_id].projection.nodes
        for node, selected in ((None, False), (next(n.node_id for n in nodes if n.rel_path == name), True)):
            view = self.registry.set_inventory_selection(
                start.task_id, view["request_id"], expected_revision=view["view_revision"],
                node_id=node, selected=selected)
        assert view["selected_file_count"] == 1

    def window(self, task_id, view):
        return self.registry.get_inventory_window(
            task_id, expected_revision=view["view_revision"], offset=0, limit=256)

    def results(self, start):
        """What the page's own check found, once it completed."""

        found = self.window(start.task_id, self.registry.open_inventory_view(start.task_id))["integrity"]
        assert found["session_id"] == start.session_id and found["complete"]
        return [item["result"] for item in found["items"]]


@pytest.fixture
def checks(tmp_path, monkeypatch):
    opened = []

    def build(kind, **options):
        opened.append(_Checks(tmp_path, monkeypatch, kind, **options))
        return opened[-1]

    yield build
    for value in opened:
        value.registry.begin_close()
        value.service.close()


def _held(entered, release):
    def hold():
        entered.set()
        assert release.wait(20)
    return hold


def _without_a_scan(checks, begin, ending):
    """Start a check that ends in this way before its scan is recorded."""

    entered, release, blocker = Event(), Event(), None
    away = checks.root.with_name("away")
    hold = _held(entered, release)

    def fail():
        raise OSError("injected")

    try:
        checks.before_scan = fail if ending == "scan failed" else hold
        if ending in ("canceled in the queue", "drive lost"):
            # Another scan holds the drive, so the check waits.
            blocker = checks.scan(checks.other)
            assert entered.wait(20)
            checks.before_scan = lambda: None
        start = begin()
        if ending == "canceled in the scan":
            assert entered.wait(20)
        if ending.startswith("canceled"):
            assert checks.registry.control_integrity(start.task_id, start.session_id, "cancel").accepted
        if ending == "drive lost":
            checks.root.rename(away)
        release.set()
        snapshot = checks.end(start)
        if blocker is not None:
            checks.end(blocker)
    finally:
        release.set()
        checks.before_scan = lambda: None
        if away.exists():
            away.rename(checks.root)
    return start, snapshot


@pytest.mark.parametrize("kind", ["inventory", "sync"])
@pytest.mark.parametrize("ending,state", [
    ("canceled in the queue", "canceled"), ("canceled in the scan", "canceled"),
    ("scan failed", "failed"), ("drive lost", "refused"),
])
@pytest.mark.parametrize("mode,name,found", [
    ("verify", "a.txt", "verified"), ("baseline", "b.txt", "baselined"), ("rebaseline", "a.txt", "baselined"),
])
def test_a_check_that_recorded_no_scan_runs_again_from_the_earlier_scan(
    checks, kind, ending, state, mode, name, found,
):
    checks = checks(kind)
    latest = checks.ready()
    checks.select(latest, name)
    earlier = checks.registry.open_inventory_view(latest.task_id)
    rows = checks.window(latest.task_id, earlier)["rows"]
    assert earlier["scan_request_id"] == latest.request_id

    ended, snapshot = _without_a_scan(checks, lambda: checks.check(latest, mode), ending)
    assert snapshot["session_state"] == state
    for _ in range(2):
        view = checks.registry.open_inventory_view(latest.task_id)
        # Current for the task, and still named as the earlier scan.
        assert view["request_id"] == ended.request_id
        assert view["scan_request_id"] == latest.request_id
        assert view["selected_file_count"] == 1
        window = checks.window(latest.task_id, view)
        assert window["rows"] == rows
        assert window["integrity"]["items"] == []

    again = checks.check(ended, mode)
    assert checks.end(again)["session_state"] == "completed"
    assert checks.results(again) == [found]
    assert checks.registry.open_inventory_view(latest.task_id)["scan_request_id"] == again.request_id


@pytest.mark.parametrize("state", ["canceled", "failed"])
def test_an_unfinished_refresh_keeps_the_earlier_rows_until_another_refresh(checks, state):
    checks = checks("inventory")
    latest = checks.ready()
    earlier = checks.registry.open_inventory_view(latest.task_id)
    shown = checks.window(latest.task_id, earlier)
    entered, release = Event(), Event()

    def fail():
        raise OSError("injected")

    checks.before_scan = fail if state == "failed" else _held(entered, release)
    try:
        refresh = checks.refresh(latest)
        if state == "canceled":
            assert entered.wait(20)
            assert checks.registry.cancel_task_session(refresh.task_id, refresh.session_id).accepted
    finally:
        release.set()
    assert checks.end(refresh)["session_state"] == state
    checks.before_scan = lambda: None

    for _ in range(2):
        with pytest.raises(TaskUnavailableError):
            checks.registry.open_inventory_view(latest.task_id)
    assert checks.window(latest.task_id, earlier) == shown
    with pytest.raises(TaskUnavailableError):
        checks.registry.start_inventory_integrity(
            latest.task_id, refresh.request_id, expected_revision=earlier["view_revision"], mode="verify",
            accept_current_evidence=False, command_id=next(checks.ids), wire_intent=("verify",))
    again = checks.registry.refresh_inventory(
        latest.task_id, refresh.request_id, expected_revision=earlier["view_revision"], node_id=None,
        command_id=next(checks.ids), wire_intent=("refresh-again",))
    assert checks.end(again)["session_state"] == "completed"
    assert checks.registry.open_inventory_view(latest.task_id)["scan_request_id"] == again.request_id


@pytest.mark.parametrize("automatic", [False, True])
def test_equal_execution_and_check_results_share_storage_across_release(checks, automatic):
    checks = checks("sync", verify_after_execute=automatic)
    (checks.source / "c.txt").write_bytes(b"third")
    execution = checks.execute(checks.plan())
    registry, task_id = checks.registry, execution.task_id
    task = registry._tasks[task_id]
    snapshot = _wait_terminal_snapshot(registry, task_id, execution.session_id)
    assert snapshot["session_state"] == "completed"
    first, second = task.execution_operation_results

    def plan_results():
        view = registry.open_plan_view(task_id)
        window = registry.get_plan_window(task_id, expected_revision=view["view_revision"], offset=0, limit=256)
        return {row["operation_id"]: (row["execution"]["operation"], row["execution"]["automatic_verification"])
                for row in window["rows"] if row["operation_id"] is not None}

    live = plan_results()
    assert live[first] == live[second]
    assert live[first][0]["result"] == "succeeded"
    assert (live[first][1] is not None) == automatic
    for _ in range(2):
        assert task.execution_operation_results[first] is task.execution_operation_results[second]
        if automatic:
            assert task.execution_integrity_results[first] is task.execution_integrity_results[second]
        else:
            assert not task.execution_integrity_results
        registry.release_terminal_session(task_id, execution.session_id, snapshot["revision"])
    assert not task.execution_facts
    assert plan_results() == live
    for operation_id in (first, second):
        detail = registry.get_execution_detail(task_id, operation_id, expected_execution_revision=task.execution_revision)
        assert detail["operation"].item_id == operation_id
        if automatic:
            assert detail["automatic_verification"].item_id == operation_id
        else:
            assert detail["automatic_verification"] is None

    copied = checks.check(execution, "verify", "copied")
    snapshot = _wait_terminal_snapshot(registry, task_id, copied.session_id)
    left, right = task.ordinary_integrity.items.values()
    assert left is right
    registry.release_terminal_session(task_id, copied.session_id, snapshot["revision"])
    left, right = task.ordinary_integrity.items.values()
    assert left is right and not task.ordinary_integrity.facts
    assert checks.results(copied) == ["verified", "verified"]
    view = registry.open_inventory_view(task_id)
    window = checks.window(task_id, view)
    item, other = window["integrity"]["items"]
    node_id = next(row["node_id"] for row in window["rows"] if row["row_id"] == item["row_id"])
    item["result"] = "changed"
    assert other["result"] == "verified"
    detail = registry.get_inventory_detail(task_id, expected_revision=view["view_revision"], node_id=node_id)
    assert detail["integrity"]["items"] == [{**item, "result": "verified"}]
    assert plan_results() == live


def test_a_canceled_automatic_verify_is_finished_by_verify_copied(checks):
    checks = checks("sync", verify_after_execute=True)
    (checks.source / "c.txt").write_bytes(b"third")
    runtime, entered, release = checks.service._runtime, Event(), Event()
    plan, real = checks.plan(), runtime._deps
    hold = _held(entered, release)

    def held(*args, **kwargs):
        hold()
        return real.verifier(*args, **kwargs)

    runtime._deps = replace(real, verifier=held)
    try:
        execution = checks.execute(plan)
        assert entered.wait(20)
        assert checks.registry.control_execution(execution.task_id, execution.session_id, "cancel").accepted
    finally:
        release.set()
    ended = checks.end(execution)
    runtime._deps = real
    assert [(phase["phase"], phase["status"]) for phase in ended["terminal_result"]["phases"]] == [
        ("execute", "completed"), ("verify", "canceled")]
    task = checks.registry._tasks[execution.task_id]
    original, record = checks.registry._execution_summary_locked(task), task.execution_terminal_record

    copied = checks.check(execution, "verify", "copied")
    assert checks.end(copied)["session_state"] == "completed"
    assert checks.results(copied) == ["verified", "verified"]
    assert checks.registry._execution_summary_locked(task) == original
    assert task.execution_terminal_record == record
