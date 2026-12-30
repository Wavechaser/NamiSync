"""Standalone checks resume their original desktop attempt and settled item stream."""

from contextlib import nullcontext
from dataclasses import replace

import pytest

from _db_fixtures import replace_ledger_instance
from namisync.db import repositories
from namisync.db.history import HistoryRepository
from namisync.modules.verifier import native
from namisync.workflows import RecoveryRefused, inventory, inventory_projection
from tests.interfaces.web import _recovery_child
from tests.interfaces.web._drain_fixtures import _recovery_desktop, _wait_terminal_snapshot
from tests.interfaces.web._recovery_child import _await_pause, _pause_after_item, _pause_execution, _pause_integrity


def _paused(root, service, registry, mode="baseline"):
    source = root / "source"
    source.mkdir()
    (source / "one.txt").write_text("one")
    _, record = _pause_integrity(service, registry, source, mode)
    return record


@pytest.mark.parametrize("mode", ["baseline", "verify", "rebaseline"])
def test_two_restarts_keep_the_same_attempt_and_pinned_items(tmp_path, mode):
    with _recovery_desktop(tmp_path) as (service, registry, store):
        record = _paused(tmp_path, service, registry, mode)
        saved, = store.read()
        assert not record.stored.resume_notice
        first = record.checkpoint
        assert saved.ledger_instance_id == first.ledger_instance_id
        assert len(first.completed_bytes) == 1
        assert len(first.selection_paths) == 3
        prefix = service.get_history_items(saved.request_id)
        assert len(prefix.items) == 1
    source = tmp_path / "source"
    (source / "new.txt").write_text("new")
    for done in (1, 2):
        with _recovery_desktop(tmp_path) as (service, registry, store):
            assert store.read() == (saved,)
            registry.open_saved_task(saved.task_id, saved.session_id)
            restored = service._dispatcher.get(saved.session_id)
            assert restored.checkpoint == record.checkpoint
            assert restored.started_at == record.started_at
            view = registry.read_task_snapshot(saved.task_id, saved.session_id, after_revision=None)
            assert view["phase"] == mode
            assert view["presentation"]["items_done"] == done
            assert view["presentation"]["items_total"] == 3
            assert view["gap_first_missed_seq"] is None
            with _pause_after_item(service, mode) if done == 1 else nullcontext():
                assert registry.control_integrity(saved.task_id, saved.session_id, "resume").accepted
                if done == 1:
                    record = _await_pause(service, saved.session_id)
            if done == 1:
                assert len(record.checkpoint.completed_bytes) == 2
                assert record.checkpoint.selection_paths == first.selection_paths
                assert record.checkpoint.completed_bytes[:1] == first.completed_bytes
                assert record.checkpoint.processed_bytes >= first.processed_bytes
                second = service.get_history_items(saved.request_id)
                assert len(second.items) == 2
                continue
            _wait_terminal_snapshot(registry, saved.task_id, saved.session_id)
            result = service._dispatcher.get(saved.session_id).result
            assert result.status == "completed" and result.recording == result.audit == "ok"
            assert tuple(item.item_id for item in result.items) == first.selection_item_ids
            assert tuple(item.path for item in result.items) == first.selection_paths
            assert result.bytes_done == result.bytes_total == 11
            assert store.read()[0].queue is None
            rows = service._runtime.list_inventory(saved.queue.location_id)
            assert {row.rel_path for row in rows} == set(first.selection_paths)
            assert all(row.attestation is not None for row in rows)
            for page in (prefix, second):
                assert service.get_history_items(
                    saved.request_id, through_order=page.through_order, removed_item_count=page.removed_item_count,
                ) == page
            history = service.get_history_items(saved.request_id)
            assert tuple(entry.item.item_id for entry in history.items) == first.selection_item_ids
            with pytest.raises(ValueError, match="pruned or restored"):
                service.get_history_items(saved.request_id, after_order=1,
                                          through_order=second.through_order, removed_item_count=1)
            summary = service.get_history_summary(saved.request_id)
            assert summary.duplicate_item_count == summary.rejected_event_count == 0
            assert summary.earlier_related_run == saved.last_run and summary.later_related_run is None
            assert service.get_history_summary(saved.last_run).later_related_run == saved.request_id


@pytest.mark.parametrize("limit", ["repository", "projection"])
def test_live_inventory_limit_keeps_the_pause_eligible_for_resume_all(tmp_path, monkeypatch, limit):
    source, target = tmp_path / "other", tmp_path / "target"
    source.mkdir()
    target.mkdir()
    with _recovery_desktop(tmp_path) as (service, registry, store):
        paused = _paused(tmp_path, service, registry)
        saved, = store.read()
        assert len(service._runtime.list_inventory(saved.queue.location_id)) == 3
        neighbor, _ = _pause_execution(service, registry, source, target)
        rail = store.read()
        prefix = service.get_history_items(saved.request_id)

    with _recovery_desktop(tmp_path) as (service, registry, store):
        with monkeypatch.context() as patch:
            if limit == "repository":
                patch.setattr(repositories, "INVENTORY_POPULATION_ROW_LIMIT", 2)
            else:
                patch.setattr(inventory_projection, "MAX_PLAN_REVIEW_ROWS", 2)
            with pytest.raises(RecoveryRefused, match="Inventory.*review limit"):
                registry.open_inventory_view(saved.task_id)
        assert store.read() == rail
        assert service.get_history_items(saved.request_id) == prefix

    with _recovery_desktop(tmp_path) as (service, registry, store):
        assert store.read() == rail
        assert registry.control_all_tasks("resume").resumed == 2
        for task in (saved, neighbor):
            assert _wait_terminal_snapshot(registry, task.task_id, task.session_id)["session_state"] == "completed"
        history = service.get_history_items(saved.request_id)
        assert tuple(entry.item.item_id for entry in history.items) == paused.checkpoint.selection_item_ids
        assert all(task.queue is None for task in store.read())


def test_unexpected_inventory_error_keeps_the_opening_mark(tmp_path, monkeypatch):
    with _recovery_desktop(tmp_path) as (service, registry, store):
        _paused(tmp_path, service, registry)
        saved, = store.read()

    def unexpected(location):
        raise ValueError(str(repositories.InventoryPopulationLimitError()))

    with _recovery_desktop(tmp_path) as (service, registry, store):
        monkeypatch.setattr(service._runtime, "list_inventory", unexpected)
        with pytest.raises(RecoveryRefused):
            registry.open_saved_task(saved.task_id, saved.session_id)
    with _recovery_desktop(tmp_path) as (service, registry, store):
        assert store.read()[0].queue.opening
        assert registry.control_all_tasks("resume").resumed == 0


@pytest.mark.parametrize("stage", ["scan", "read"])
def test_first_recorder_binding_and_partial_read_survive_pause_before_first_result(tmp_path, monkeypatch, stage):
    with _recovery_desktop(tmp_path) as (service, registry, store):
        runtime = service._runtime
        prepare = runtime._prepare_integrity

        def unbound(*args):
            prepared = prepare(*args)
            return replace(prepared, checkpoint=replace(prepared.checkpoint, ledger_instance_id=None))

        def pause():
            running, = service._dispatcher.list(lambda record: record.state == "running")
            assert service.pause(running.session_id).accepted

        scan = inventory._register_and_scan

        def pause_scan(*args):
            pause()
            return scan(*args)

        chunks = native._WindowsStream.iter_chunks

        def pause_read(stream, chunk_size):
            reader = chunks(stream, chunk_size)
            yield next(reader)
            pause()
            yield from reader

        def arm(*_):
            monkeypatch.setattr(runtime, "_prepare_integrity", unbound)
            if stage == "scan":
                monkeypatch.setattr(inventory, "_register_and_scan", pause_scan)
            else:
                monkeypatch.setattr(native._WindowsStream, "iter_chunks", pause_read)
            return nullcontext()

        monkeypatch.setattr(_recovery_child, "_pause_after_item", arm)
        source = tmp_path / "source"
        source.mkdir()
        size = 4 * 1024 * 1024 + 1
        (source / "one.txt").write_bytes(b"a" * size)
        _, record = _pause_integrity(service, registry, source, "rebaseline")
        paused = record.checkpoint
        task, = store.read()
        assert paused.ledger_instance_id == task.ledger_instance_id
        assert task.queue.started_at is not None
        assert paused.completed_bytes == ()
        assert (paused.selection_paths is None) == (stage == "scan")
        assert (0 < paused.processed_bytes < size) == (stage == "read")
    monkeypatch.undo()
    (source / "other.txt").write_text("not selected")
    with _recovery_desktop(tmp_path) as (service, registry, store):
        registry.open_saved_task(task.task_id, task.session_id)
        assert service._dispatcher.get(task.session_id).checkpoint == paused
        assert registry.control_all_tasks("resume").resumed == 1
        _wait_terminal_snapshot(registry, task.task_id, task.session_id)
        result = service._dispatcher.get(task.session_id).result
        assert result.status == "completed"
        assert result.bytes_done == result.bytes_total == size + 8 + paused.processed_bytes
        assert {item.path for item in result.items} == set(paused.selected_paths)


@pytest.mark.parametrize("evidence", ["absent", "unstarted", "terminal", "changed", "busy"])
def test_started_check_requires_matching_unfinished_history_and_current_ledger(tmp_path, monkeypatch, evidence):
    with _recovery_desktop(tmp_path) as (service, registry, store):
        _paused(tmp_path, service, registry)
        saved, = store.read()
        if evidence == "terminal":
            marked = replace(saved, queue=replace(saved.queue, opening=True))
            store.commit((saved,), (marked,))
            frames = tuple(store.load(marked))
            store.commit((marked,), (saved,))
            assert registry.control_all_tasks("cancel").canceling == 1
            _wait_terminal_snapshot(registry, saved.task_id, saved.session_id)
            store.commit(store.read(), (saved,), frames)
    if evidence == "changed":
        replace_ledger_instance(tmp_path / "app" / "ledger.db")
    elif evidence != "terminal":
        read = HistoryRepository.read_attempts

        def incomplete(*args):
            if evidence == "busy":
                raise OSError("History busy")
            if evidence == "absent":
                return ()
            return tuple(replace(row, started_at=None) for row in read(*args))

        monkeypatch.setattr(HistoryRepository, "read_attempts", incomplete)
    with _recovery_desktop(tmp_path) as (service, registry, store):
        row, = registry.list_tasks().tasks
        assert row.session_id is None
        assert row.restore_state == {"busy": "unknown", "terminal": "ready"}.get(evidence, "interrupted")
        assert registry.control_all_tasks("resume").resumed == 0
        assert not service._dispatcher.list()
        assert service.get_history_items(saved.request_id).through_order == 1


@pytest.mark.parametrize("bulk", [False, True])
def test_offline_check_stays_paused_until_explicit_resume(tmp_path, bulk):
    with _recovery_desktop(tmp_path) as (service, registry, store):
        _paused(tmp_path, service, registry)
        saved, = store.read()
        prefix = service.get_history_items(saved.request_id)
    source, missing = tmp_path / "source", tmp_path / "offline"
    source.rename(missing)
    with _recovery_desktop(tmp_path) as (service, registry, store):
        if bulk:
            assert registry.control_all_tasks("resume").resumed == 1
        else:
            assert registry.control_integrity(saved.task_id, saved.session_id, "resume").accepted
        paused = _await_pause(service, saved.session_id)
        assert "Reconnect" in paused.stored.resume_notice
        assert store.read() == (saved,)
        missing.rename(source)
        assert service.get_history_items(saved.request_id) == prefix
        assert registry.control_integrity(saved.task_id, saved.session_id, "resume").accepted
        _wait_terminal_snapshot(registry, saved.task_id, saved.session_id)
        result = service._dispatcher.get(saved.session_id).result
        assert result.status == "completed" and len(result.items) == 3


def test_invalid_check_progress_returns_to_inventory_setup_without_a_result(tmp_path, monkeypatch):
    with _recovery_desktop(tmp_path) as (service, registry, store):
        _paused(tmp_path, service, registry)
        task, = store.read()
        prefix = service.get_history_items(task.request_id)
    with _recovery_desktop(tmp_path) as (service, registry, store):
        load = store.load

        def truncate(saved):
            yield from tuple(load(saved))[:-1]

        monkeypatch.setattr(store, "load", truncate)
        with pytest.raises(RecoveryRefused, match="invalid"):
            registry.control_integrity(task.task_id, task.session_id, "resume")
        row, = registry.list_tasks().tasks
        assert row.task_kind == "inventory" and row.restore_state == "interrupted"
        assert registry.read_task_setup(row.task_id).can_edit
        assert not service._dispatcher.list() and store.read()[0].queue is None
        assert service.get_history_items(task.request_id) == prefix
        assert service.get_history_summary(task.request_id).completion_status == "incomplete"
