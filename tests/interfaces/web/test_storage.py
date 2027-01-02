"""Storage through real task admission, delivery and the desktop command table."""

from dataclasses import replace
from threading import BoundedSemaphore, Event
from time import monotonic, sleep
from types import SimpleNamespace
from uuid import uuid4

import pytest

from namisync.interfaces.task_port import TASK_EFFECT_CAPACITY, TaskCapacityError, TaskUnavailableError
from namisync.interfaces.web.commands import CommandPayloadError, PlanningRefusedError, production_command_specs
from namisync.interfaces.web import storage_review
from namisync.interfaces.web.storage_review import StorageReview
from namisync.modules import scanner
from namisync.workflows import StorageFile, StorageFolder, StorageListing, StorageSnapshot, storage
from tests.interfaces.web._drain_fixtures import _recovery_desktop, _release_terminal, _wait_terminal_snapshot


def _start(registry, root, old=None, command=None):
    task = old.task_id if old else registry.create_task_shell(uuid4().hex).task_id
    session = old.session_id if old else None
    return registry.start_storage(task, session, str(root), command_id=command or uuid4().hex,
                                  wire_intent=("storage", task, session, str(root)))


def _finish(registry, run, state="completed"):
    ids = run.task_id, run.session_id
    end = _wait_terminal_snapshot(registry, *ids)
    assert end["session_state"] == state, end["terminal_result"]
    _release_terminal(registry, *ids)


def _commands(registry):
    specs = production_command_specs(
        picker=lambda: None, slots=None, service=object(), registry=registry, cosmetics=None,
        shell_ready=lambda _: None, readiness_echo=lambda *_: False,
    )

    def send(name, **payload):
        spec = specs[name]
        return spec.handler(spec.validate_payload(payload))

    return send


def test_storage_admission_navigation_drift_and_replacement(tmp_path, monkeypatch):
    root = tmp_path / "folder"
    sub = root / "large"
    sub.mkdir(parents=True)
    (sub / "file").write_bytes(b"four")
    (root / "abc").write_bytes(b"abc")
    (root / "empty").mkdir()
    with _recovery_desktop(tmp_path) as (service, registry, store):
        before = service.remembered_locations()
        send = _commands(registry)
        task = registry.create_task_shell(uuid4().hex).task_id
        start = dict(task_id=task, session_id=None, command_id=uuid4().hex, path=str(root))
        for invalid in ({"path": []}, {"path": "a" * 32768}, {"record": True}, {"session_id": False}):
            with pytest.raises(CommandPayloadError):
                send("start_storage", **(start | invalid))
        calls = []

        def forbidden(*args, **kwargs):
            calls.append(True)
            raise AssertionError("Storage read a database")

        with monkeypatch.context() as patch:
            for name in ("_database", "validate_database_contracts", "read_ledger_instance",
                         "remembered_locations", "recovery_admission", "_ensure_database_contracts"):
                patch.setattr(service._runtime, name, forbidden)
            run = send("start_storage", **start)
            assert send("start_storage", **start) == run
            _finish(registry, run)
            assert registry.list_tasks().tasks[0].task_kind == "storage"
            summary = send("open_storage_view", task_id=task)
            assert (summary["logical"], summary["files"], summary["folders"]) == ("7", 2, 2)
            assert not summary["changed"] and not summary["volume"]
            assert summary["trash_node_id"] is None
            window = dict(task_id=task, expected_revision=0, offset=0, limit=256, anchor_node_id=None)
            rows = send("get_storage_window", **window)["rows"]
            assert [row["display"] for row in rows] == ["empty", "large", "abc"]
            folder = rows[1]["node_id"]
            large, direct = rows[1]["size"], rows[2]["size"]
            assert int(summary["size"]) == int(large) + int(direct)
            assert summary["chart"] == [
                {"node_id": folder, "parent_id": None, "name": "large", "depth": 0,
                 "offset": "0", "size": large, "logical": "4", "unread": False},
                {"node_id": None, "parent_id": None, "name": None, "depth": 0,
                 "offset": large, "size": direct, "logical": "3", "unread": False},
            ]
            update = dict(task_id=task, expected_revision=0, sort_column="size",
                          sort_direction="descending", focus_node_id=None)
            for wrong in ({"sort_column": "other"}, {"expected_revision": True},
                          {"path": str(root)}, {"focus_node_id": "../outside"}):
                with pytest.raises(CommandPayloadError):
                    send("update_storage_view", **(update | wrong))
            with pytest.raises(CommandPayloadError):
                send("get_storage_window", **(window | {"limit": 257}))
            assert send("update_storage_view", **update)["chart"] == summary["chart"]
            with pytest.raises(ValueError):
                send("get_storage_window", **window)
            ordered = send("get_storage_window", **(window | {"expected_revision": 1, "anchor_node_id": folder}))
            assert ordered["anchor_visible_index"] == int(int(large) <= int(direct))
            assert [int(row["size"]) for row in ordered["rows"]] == sorted([int(large), int(direct), 0], reverse=True)
            (sub / "file").write_bytes(b"changed")
            go = update | {"focus_node_id": folder}
            assert send("update_storage_view", **go)["view_revision"] == 1
            focused = send("update_storage_view", **(go | {"expected_revision": 1}))
            assert focused["changed"] and focused["size"] == large
            assert focused["chart"] == summary["chart"]
            assert focused["chart_root"]["size"] == summary["size"]
            assert send("get_storage_window", **(window | {"expected_revision": 2}))["rows"][0]["logical"] == "7"
            send("update_storage_view", **(update | {"expected_revision": 2}))
            sub.rename(root / "moved")
            gone = send("update_storage_view", **(go | {"expected_revision": 3}))
            assert gone["listing_error"] == "unavailable" and gone["size"] == large and gone["total"] == 0
            assert gone["chart"] == focused["chart"]
            with pytest.raises(PlanningRefusedError):
                send("start_storage", **(start | {"session_id": run.session_id,
                     "command_id": uuid4().hex, "path": str(sub)}))
            assert send("open_storage_view", task_id=task) == gone
            with pytest.raises(TaskUnavailableError):
                registry.review_adoption(task, run.request_id, None, uuid4().hex)
            pair = send("start_comparison", task_id=task, session_id=run.session_id,
                        command_id=uuid4().hex, a=str(root), b=str(root / "empty"), record=False)
            _finish(registry, pair)
            with pytest.raises(KeyError):
                service._runtime.get_storage(run.request_id)
            command = uuid4().hex
            child = _start(registry, root, pair, command)
            assert _start(registry, root, pair, command) == child
            _finish(registry, child)
            assert not service._runtime._comparisons
            assert registry.list_tasks().tasks[0].predecessor.run_token is None
            registry.close_task(child.task_id, child.session_id)
            with pytest.raises(KeyError):
                service._runtime.get_storage(child.request_id)
            assert not calls
        assert not store.read() and service.remembered_locations() == before


def test_failed_focus_retries_in_place_without_replacing_the_scan(tmp_path, monkeypatch):
    root = tmp_path / "folder"
    child = root / "child"
    (child / "sub").mkdir(parents=True)
    (child / "file").write_bytes(b"abc")
    with _recovery_desktop(tmp_path) as (_, registry, _):
        run = _start(registry, root)
        _finish(registry, run)
        send = _commands(registry)
        task = run.task_id
        folder = send("open_storage_view", task_id=task)["chart"][0]["node_id"]
        update = dict(task_id=task, sort_column="filename", sort_direction="ascending", focus_node_id=folder)
        window = dict(task_id=task, offset=0, limit=256, anchor_node_id=None)
        original = scanner._StorageReader.entries
        reads = []

        def listing(self, path, identity):
            reads.append(path)
            if len(reads) == 1:
                yield scanner.StorageEntryError("unsupported-name")
            else:
                yield from original(self, path, identity)

        monkeypatch.setattr(scanner._StorageReader, "entries", listing)
        failed = send("update_storage_view", **update, expected_revision=0)
        assert failed["listing_error"] == "unsupported-name" and failed["total"] == 1
        rows = send("get_storage_window", **window, expected_revision=1)["rows"]
        assert [row["display"] for row in rows] == ["sub"]
        assert send("open_storage_view", task_id=task) == failed
        assert send("update_storage_view", **update, expected_revision=0) == failed
        assert reads == [str(child)]
        with monkeypatch.context() as patch:
            patch.setattr(storage, "_LISTING_SECONDS", 0)
            timeout = send("update_storage_view", **update, expected_revision=1)
        assert timeout == failed | {"view_revision": 2, "listing_error": "timeout"}
        done = send("update_storage_view", **update, expected_revision=2)
        assert done == failed | {"view_revision": 3, "listing_error": None, "total": 2}
        rows = send("get_storage_window", **window, expected_revision=3)["rows"]
        assert [row["display"] for row in rows] == ["sub", "file"]
        with pytest.raises(ValueError):
            send("get_storage_window", **window, expected_revision=2)
        send("update_storage_view", **update, expected_revision=3)
        assert reads == [str(child), str(child)]


def test_storage_points_to_root_trash_even_when_too_small_to_chart(tmp_path):
    root = tmp_path / "folder"
    (root / ".SyncTrash" / ".synctrash").mkdir(parents=True)
    (root / "large").write_bytes(b"abc")
    with _recovery_desktop(tmp_path) as (_, registry, _):
        run = _start(registry, root)
        _finish(registry, run)
        send = _commands(registry)
        sort = dict(task_id=run.task_id, sort_column="size", sort_direction="descending")
        view = send("update_storage_view", **sort, expected_revision=0, focus_node_id=None)
        assert view["chart"][0]["node_id"] is None
        trash = view["trash_node_id"]
        assert trash is not None
        focused = send("update_storage_view", **sort, expected_revision=1, focus_node_id=trash)
        assert focused["crumbs"] == [{"name": ".SyncTrash", "node_id": trash}]
        assert focused["trash_node_id"] is None
        assert focused["chart_root"] is None and focused["chart"] == []


def test_skipped_storage_folders_are_visible_but_cannot_be_focused(tmp_path):
    root = scanner.storage_root(str(tmp_path))
    folders = (
        StorageFolder(None, str(tmp_path), None, False, False, listed=True, size=0, allocated=0, unread=True),
        StorageFolder(0, ".synctrash", None, True, False, skipped=True, unread=True),
        StorageFolder(0, "denied", None, False, False, unread=True),
    )
    view = StorageReview(StorageSnapshot(root, folders, None))
    assert view.summary()["trash_node_id"] is None
    skipped, denied = view.window(expected_revision=0, offset=0, limit=2, anchor_node_id=None)["rows"]
    assert skipped["kind"] == "skipped" and not skipped["is_container"] and skipped["size"] is None
    assert denied["kind"] == "folder" and denied["unread"]
    with pytest.raises(ValueError, match="unavailable"):
        view.update(expected_revision=0, focus_node_id=skipped["node_id"],
                    sort_column="filename", sort_direction="ascending")


def test_storage_chart_partitions_snapshot_across_parents_and_depths(monkeypatch):
    # One remainder per expanded parent, including the chart root. Stay inside
    # the bridge's one-window bound even when tuning both dimensions.
    assert 1 + (2 * storage_review.CHART_LEVELS - 1) * storage_review.CHART_FOLDERS_PER_LEVEL <= 256
    unit = 10**16

    def folder(parent, name, size, *, unread=False):
        return StorageFolder(parent, name, None, False, False, listed=size is not None,
                             size=None if size is None else 2*size, allocated=size, unread=unread, incomplete=size is None)

    folders = (
        folder(None, "root", 100 * unit, unread=True),
        folder(0, "one", 43 * unit, unread=True), folder(0, "two", 25 * unit),
        folder(0, "three", 12 * unit), folder(0, "four", 6 * unit),
        folder(0, "Beta", 5 * unit), folder(0, "alpha", 5 * unit),
        folder(1, "large", 20 * unit), folder(1, "medium", 11 * unit),
        folder(1, "small", 8 * unit), folder(1, "sixth", 3 * unit),
        folder(1, "unlisted", None, unread=True),
        folder(2, "large", 10 * unit), folder(2, "small", 7 * unit),
        folder(5, "hidden parent", 5 * unit),
        folder(7, "exact", 2 * unit), folder(7, "below", 2 * unit - 1),
        folder(15, "last", 2 * unit), folder(17, "too deep", 2 * unit),
    )
    monkeypatch.setattr(StorageSnapshot, "listing", lambda self, i: self.failed_listing(i, "unavailable"))
    view = StorageReview(StorageSnapshot(SimpleNamespace(volume=True), folders, 110 * unit, 150 * unit))
    summary = view.summary()
    assert summary["capacity"] == str(150 * unit)
    assert summary["listing_error"] == "unavailable" and summary["unread"]
    chart = summary["chart"]
    assert [(b["depth"], b["name"], b["offset"], b["size"]) for b in chart] == [
        (depth, name, str(start * unit), str(size * unit)) for depth, name, start, size in (
            (0, "one", 0, 43), (0, "two", 43, 25), (0, "three", 68, 12),
            (0, "four", 80, 6), (0, "alpha", 86, 5), (0, None, 91, 9),
            (1, "large", 0, 20), (1, "medium", 20, 11), (1, "small", 31, 8), (1, None, 39, 4),
            (1, "large", 43, 10), (1, "small", 53, 7), (1, None, 60, 8),
            (2, "exact", 0, 2), (2, None, 2, 18), (3, "last", 0, 2),
        )
    ]
    assert [i for i, block in enumerate(chart) if block["unread"]] == [0, 9]
    assert [b["parent_id"] for b in chart] == [
        None if i is None else chart[i]["node_id"]
        for i in [None] * 6 + [0] * 4 + [1] * 3 + [6] * 2 + [13]
    ]
    sort = dict(sort_column="size", sort_direction="descending")
    with monkeypatch.context() as patch:
        patch.setattr(storage_review, "_chart", lambda *_: pytest.fail("sort rebuilt the chart"))
        assert view.update(expected_revision=0, focus_node_id=None, **sort)["chart"] == chart
    assert summary["chart_root"] is None
    for revision, block in enumerate((chart[0], chart[6]), 1):
        child = view.update(expected_revision=revision, focus_node_id=block["node_id"], **sort)
        assert child["chart"] == chart and child["size"] == block["size"]
        assert not child["volume"] and child["capacity"] is None
        assert child["chart_root"]["volume"] and child["chart_root"]["capacity"] == summary["capacity"]
    deeper = view.update(expected_revision=3, focus_node_id=chart[13]["node_id"], **sort)
    assert deeper["capacity"] is None and deeper["used"] is None and deeper["scanned"] is None
    assert deeper["chart_root"] == dict(size=str(43 * unit), logical=str(86 * unit), unread=True,
                                         volume=False, used=None, capacity=None, scanned=None)
    assert [b["name"] for b in deeper["chart"]] == [
        "large", "medium", "small", "sixth", None, "exact", "below", None, "last", "too deep",
    ]
    assert [c["name"] for c in deeper["crumbs"]] == ["one", "large", "exact"]
    omitted = view.update(expected_revision=4, focus_node_id=f"node-{5:032x}", **sort)
    assert omitted["chart_root"] is None and omitted["chart"][0]["name"] == "hidden parent"
    assert [s["name"] for s in omitted["siblings"]] == ["one", "two", "three", "four", "alpha"]
    assert omitted["siblings"][0] == {"name": "one", "size": str(43 * unit), "node_id": chart[0]["node_id"], "unread": True}
    unknown = view.update(expected_revision=5, focus_node_id=f"node-{11:032x}", **sort)
    assert unknown["size"] is None and unknown["chart_root"] is None and unknown["chart"] == []
    assert [s["name"] for s in unknown["siblings"]] == ["large", "medium", "small", "sixth"]
    # Sixth at the grandparent's second level, fourth under the immediate parent.
    local = view.update(expected_revision=6, focus_node_id=f"node-{10:032x}", **sort)
    assert local["chart_root"] == deeper["chart_root"] and local["chart"] == deeper["chart"]
    assert local["siblings"] == summary["siblings"] == deeper["siblings"] == []
    monkeypatch.setattr(storage_review, "CHART_LEVELS", 5)
    monkeypatch.setattr(storage_review, "CHART_FOLDERS_PER_LEVEL", 2)
    tuned = StorageReview(view.snapshot).summary()["chart"]
    assert [b["name"] for b in tuned if b["node_id"]] == ["one", "two", "large", "medium", "exact", "last", "too deep"]


@pytest.mark.parametrize("state", ["completed", "refused", "failed"])
def test_storage_bulk_close_depends_on_released_result_not_coverage(tmp_path, monkeypatch, state):
    root = tmp_path / "storage"
    child = root / "partial" / "denied"
    child.mkdir(parents=True)
    entries = scanner._StorageReader.entries

    def listing(self, path, identity):
        if state == "failed":
            raise RuntimeError("scan failed")
        if state == "refused" or path == str(child):
            raise PermissionError(path)
        yield from entries(self, path, identity)

    monkeypatch.setattr(scanner._StorageReader, "entries", listing)
    with _recovery_desktop(tmp_path) as (_, registry, store):
        run = _start(registry, root)
        ids = run.task_id, run.session_id
        assert _wait_terminal_snapshot(registry, *ids)["session_state"] == state
        assert registry.close_tasks((ids,)).tasks[0].disposition == "kept"
        released = _release_terminal(registry, *ids)
        assert not released.scan_unread and not registry.list_tasks().tasks[0].scan_unread
        if state == "completed":
            assert registry.read_storage(run.task_id, "summary")["unread"]
            assert registry.close_tasks((ids,)).tasks[0].disposition == "closed"
            assert not registry.list_tasks().tasks and not store.read()
        else:
            assert registry.close_tasks((ids,)).tasks[0].disposition == "kept"
            assert registry.list_tasks().tasks[0].task_id == run.task_id


def test_storage_custody_controls_and_full_rail(tmp_path, monkeypatch):
    root = tmp_path / "empty"
    root.mkdir()
    entered, proceed = Event(), Event()
    walk = storage.walk_storage

    def gate(*args):
        entered.set()
        assert proceed.wait(20)
        return walk(*args)

    monkeypatch.setattr(storage, "walk_storage", gate)
    with _recovery_desktop(tmp_path) as (_, registry, store):
        running = _start(registry, root)
        try:
            assert entered.wait(10)
            waiting = _start(registry, root)
            deadline = monotonic() + 5
            while registry.comparison_blocker(waiting.task_id, waiting.session_id) is None and monotonic() < deadline:
                sleep(0.01)
            assert registry.comparison_blocker(waiting.task_id, waiting.session_id) == running.task_id
            with pytest.raises(TaskUnavailableError):
                _start(registry, root, running)
            held = registry.control_all_tasks("pause")
            assert (held.held, held.paused, held.still_running) == (1, 0, 1)
            assert registry.control_all_tasks("resume").resumed == 1
            assert registry.control_all_tasks("cancel").canceling == 2
        finally:
            proceed.set()
        _finish(registry, running, "canceled")
        _finish(registry, waiting, "canceled")
        assert registry.close_tasks(((waiting.task_id, waiting.session_id),)).tasks[0].disposition == "closed"
        ready = _start(registry, root, running)
        _finish(registry, ready)
        for _ in range(TASK_EFFECT_CAPACITY - 2):
            registry.create_task_shell(uuid4().hex)
        with pytest.raises(TaskCapacityError):
            registry.create_task_shell(uuid4().hex)
        assert registry.read_storage(ready.task_id, "summary")["size"] == "0"
        replacement = _start(registry, root, ready)
        _finish(registry, replacement)
        assert [row.task_id for row in store.read()] == [replacement.task_id]


@pytest.mark.parametrize("identifier, reason", [(None, "missing-id"), (0, "missing-id"), (2, "id-limit"), (1, None)])
def test_drive_accounting_reason_survives_release_and_focus(tmp_path, monkeypatch, identifier, reason):
    root = tmp_path / "drive"
    child = root / "folder"
    child.mkdir(parents=True)
    monkeypatch.setattr(scanner.StorageRoot, "volume", True)
    monkeypatch.setattr(scanner, "STORAGE_FILE_ID_LIMIT", 1)
    monkeypatch.setattr(storage, "drive_info", lambda _: SimpleNamespace(total=100, free=25))
    entries = scanner._StorageReader.entries

    def listing(self, path, identity):
        yield from entries(self, path, identity)
        if path == str(child):
            for name, key in (("a", 1), ("b", identifier)):
                yield name, False, 10, 10, 1, False, False, key

    monkeypatch.setattr(scanner._StorageReader, "entries", listing)
    with _recovery_desktop(tmp_path) as (_, registry, _):
        run = _start(registry, root)
        _finish(registry, run)
        view = registry.read_storage(run.task_id, "summary")
        assert view["link_error"] == reason and view["scanned"] == (None if reason else "10")
        assert (view["used"], view["capacity"], view["size"], view["unread"]) == ("75", "100", "20", False)
        focused = registry.read_storage(run.task_id, "update", expected_revision=0,
                                        focus_node_id=view["chart"][0]["node_id"],
                                        sort_column="filename", sort_direction="ascending")
        assert focused["link_error"] is None and not focused["volume"]
        assert registry.close_tasks(((run.task_id, run.session_id),)).tasks[0].disposition == "closed"


@pytest.mark.parametrize("repeated, scanned", [(15, 60), (None, None), (76, None), (75, 0)])
def test_drive_correction_keeps_by_name_chart_and_order(monkeypatch, repeated, scanned):
    gib = 1 << 30
    folders = (
        StorageFolder(None, "root", None, False, False, listed=True, size=95*gib, allocated=75*gib),
        StorageFolder(0, "small", None, False, False, listed=True, size=90*gib, allocated=20*gib),
        StorageFolder(0, "large", None, False, False, listed=True, size=5*gib, allocated=55*gib),
    )
    monkeypatch.setattr(StorageSnapshot, "listing", lambda *_: StorageListing((1, 2)))
    snapshot = StorageSnapshot(SimpleNamespace(volume=True), folders, 80*gib, 100*gib,
                               None if repeated is None else repeated*gib)
    view = StorageReview(snapshot)
    summary = view.update(expected_revision=0, sort_column="size", sort_direction="descending", focus_node_id=None)
    assert summary["scanned"] == (None if scanned is None else str(scanned*gib))
    assert summary["link_error"] is None
    assert summary["size"] == str(75*gib) and summary["logical"] == str(95*gib)
    assert [block["name"] for block in summary["chart"]] == ["large", "small"]
    rows = view.window(expected_revision=1, offset=0, limit=2, anchor_node_id=None)["rows"]
    assert [(row["display"], row["size"], row["logical"]) for row in rows] == [
        ("large", str(55*gib), str(5*gib)), ("small", str(20*gib), str(90*gib)),
    ]


def test_storage_volume_limited_rows_and_unknown_last(tmp_path, monkeypatch):
    root = tmp_path / "empty"
    root.mkdir()
    with _recovery_desktop(tmp_path) as (service, registry, _):
        run = _start(registry, root)
        _finish(registry, run)
        snapshot = service.get_task_storage(run.task_id, run.request_id)
        listing = StorageListing((), (
            StorageFile("unknown", None, None, None, False, False),
            StorageFile("large", 100, 100, 1, True, True),
        ), limited=True, omitted_files=23, omitted_bytes=27, omitted_logical=53)
        monkeypatch.setattr(StorageSnapshot, "listing", lambda *_: listing)
        monkeypatch.setattr(StorageSnapshot, "volume", True)
        view = StorageReview(replace(snapshot, used=80, capacity=100))
        summary = view.summary()
        assert summary["limited"] and summary["sort_column"] == "size" and summary["used"] == "80"
        assert summary["chart"] == []
        rows = view.window(expected_revision=0, offset=0, limit=4, anchor_node_id=None)["rows"]
        assert [row["kind"] for row in rows] == ["file", "file", "omitted"]
        assert rows[0]["cloud"] and rows[0]["owned"] and rows[1]["unread"]
        assert rows[2]["display"] == "Other files"
        assert (rows[2]["files"], rows[2]["size"], rows[2]["logical"]) == (23, "27", "53")
        assert summary["scanned"] is None


def test_late_native_listing_cannot_replace_a_timed_out_view(tmp_path, monkeypatch):
    root = tmp_path / "root"
    root.mkdir()
    (root / "known").write_bytes(b"abc")
    with _recovery_desktop(tmp_path) as (service, registry, _):
        run = _start(registry, root)
        _finish(registry, run)
        snapshot = service.get_task_storage(run.task_id, run.request_id)
        view = StorageReview(snapshot)
        proceed = Event()
        worker = []
        slots = BoundedSemaphore(1)
        monkeypatch.setattr(storage_review, "_READS", slots)
        original = storage_review.Thread

        class TimedOutRead(original):
            def join(self, timeout):
                assert timeout == 4
                worker.append(self)

        def stalled(*_):
            assert proceed.wait(10)
            return StorageListing((), (StorageFile("late", 10, 10, 1, False, False),))

        monkeypatch.setattr(storage_review, "Thread", TimedOutRead)
        monkeypatch.setattr(StorageSnapshot, "listing", stalled)
        try:
            summary = view.summary()
            assert summary["listing_error"] == "timeout" and summary["total"] == 0 and summary["logical"] == "3"
            assert StorageReview(snapshot).summary()["listing_error"] == "busy" and len(worker) == 1
            skipped = StorageFolder(0, "skipped", None, False, False, unread=True)
            unlisted = replace(snapshot, folders=(*snapshot.folders, skipped))
            assert storage_review._listing(unlisted, 1).error == "unavailable"
            registry.close_task(run.task_id, run.session_id)
        finally:
            proceed.set()
            for thread in worker:
                original.join(thread, 5)
                assert not thread.is_alive()
        assert view.summary() == summary
        assert slots.acquire(blocking=False)
