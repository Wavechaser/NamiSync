"""Real Browse scans through the same rail, release and recovery owners as Setup."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
import os
from threading import Event
from time import monotonic, sleep
from types import SimpleNamespace
from uuid import uuid4

import pytest

from namisync.core.models import ScanWarning, ScanWarningCode
from namisync.db import repositories
from namisync.db.claims import acquire_database_claim
from namisync.db.history import HistoryObserver
from namisync.db.recorder import LedgerRecorder
from namisync.db.repositories import LedgerRepository
from namisync.interfaces.service import NamiSyncService
from namisync.interfaces.task_lifecycle import TASK_EFFECT_CAPACITY
from namisync.interfaces.task_port import LedgerRestoringError, TaskCapacityError, TaskUnavailableError
from namisync.interfaces.web.bridge import AdmissionGranted, BRIDGE_SCHEMA_VERSION, BridgeDispatcher
from namisync.interfaces.web.commands import CommandPayloadError, production_command_specs
from namisync.interfaces.web.drain import TaskRegistry
from namisync.interfaces.web.readiness import CommandPhase, ReadinessContext
from namisync.workflows import RecoveryRefused, comparison, runtime
from _db_fixtures import replace_ledger_instance
from tests.interfaces._location_cli import _cli
from tests.interfaces.web._drain_fixtures import (
    _recovery_desktop, _release_terminal, _wait_terminal, _wait_terminal_snapshot,
)


def _start(registry, a, b, old=None, command=None, *, record=False):
    task = old.task_id if old else registry.create_task_shell(uuid4().hex).task_id
    session = old.session_id if old else None
    return registry.start_comparison(task, session, str(a), str(b), record,
        command_id=command or uuid4().hex, wire_intent=("comparison", task, session, str(a), str(b), record))


def _finish(registry, run, state="completed"):
    ids = run.task_id, run.session_id
    end = _wait_terminal_snapshot(registry, *ids)
    assert end["session_state"] == state, end["terminal_result"]
    _release_terminal(registry, *ids)
    return end["terminal_result"]


def _sample(path, data=b"abc"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    os.utime(path, (1_700_000_000, 1_700_000_000))


def _check(service, root, *, verify=False):
    start = service.start_verify if verify else service.start_baseline
    seed = start(root_path=str(root))
    _wait_terminal(service._dispatcher, seed.session_id)
    service.close_session(seed.session_id)
    return service.get_history_summary(seed.request_id)


def test_adoption_reviews_the_full_tree_offline_and_never_replays(tmp_path, monkeypatch):
    a, b = tmp_path / "A", tmp_path / "B"
    with _recovery_desktop(tmp_path) as (service, registry, store):
        for root, name in ((a, "Sub"), (b, "sub")):
            _sample(root / name / "conflict", root.name.encode())
        _sample(a / "Sub" / "One")
        _sample(a / "outside")
        _sample(a / "only")
        _sample(a / "different")
        _sample(a / "different-conflict", b"a")
        _sample(b / "different-conflict", b"bb")
        _sample(b / "sub" / "two")
        _check(service, a)
        _check(service, b)
        _sample(b / "outside")
        _sample(b / "sub" / "one")
        _sample(b / "different", b"different")
        _sample(a / "Sub" / "two")
        run = _start(registry, a, b, record=True)
        _finish(registry, run)
        assert registry.read_comparison(run.task_id, "summary")["recorded"]
        rows = registry.read_comparison(run.task_id, "window", expected_revision=0, offset=0, limit=20,
                                        anchor_node_id=None)["rows"]
        ids = {r["display"]: r["node_id"] for r in rows}
        registry.read_comparison(run.task_id, "update", expected_revision=0, search_query="outside",
                                 filters=["only-a"], sort_column="status", sort_direction="descending",
                                 collapse_node_id=ids["Sub"], collapsed=True, focus_node_id=None)
        commands = production_command_specs(
            picker=lambda: None, slots=None, service=service, registry=registry, cosmetics=None,
            shell_ready=lambda _: None, readiness_echo=lambda *_: False,
        )
        review, dismiss, commit = commands["review_adoption"], commands["dismiss_adoption"], commands["commit_adoption"]
        task = {"task_id": run.task_id, "request_id": run.request_id}
        key = task | {"review_id": uuid4().hex}
        whole = key | {"node_id": None}
        for invalid in (key, task | {"node_id": None}, whole | {"review_id": 1},
                        whole | {"path": str(a)}, whole | {"node_id": "Sub"}, whole | {"request_id": 1}):
            with pytest.raises(CommandPayloadError):
                review.validate_payload(invalid)
        for invalid in (task, whole, key | {"review_id": ""}, key | {"review_id": False}, key | {"task_id": None}):
            with pytest.raises(CommandPayloadError):
                dismiss.validate_payload(invalid)
        with pytest.raises(ValueError):
            review.handler(review.validate_payload(whole | {"node_id": ids["One"]}))
        a.rename(tmp_path / "offline-a")
        b.rename(tmp_path / "offline-b")
        resolver = service._runtime._mounted_volume_resolver
        monkeypatch.setattr(resolver, "mounted_volumes", lambda volume, hints=(): ())
        stat = os.stat

        def guard_stat(path, *args, **kwargs):
            for root in (a, b):
                if str(path) == str(root) or str(path).startswith(str(root) + os.sep):
                    pytest.fail("Adoption must not stat either comparison tree")
            return stat(path, *args, **kwargs)

        monkeypatch.setattr(os, "stat", guard_stat)
        first = review.handler(review.validate_payload(whole))
        assert first == {"a": str(a), "b": str(b), "token": first["token"],
                         "a_to_b": 2, "b_to_a": 1, "disagreements": 2, "empty_reason": None}
        scoped = review.handler(review.validate_payload(task | {"node_id": ids["Sub"], "review_id": uuid4().hex}))
        assert scoped == {"a": str(a / "Sub"), "b": str(b / "sub"), "token": scoped["token"],
                          "a_to_b": 1, "b_to_a": 1, "disagreements": 1, "empty_reason": None}
        assert not service.list_history_page(activity_kind="adoption").runs
        assert dismiss.handler(dismiss.validate_payload(key)) == {"dismissed": False}
        chosen = task | {"token": scoped["token"], "direction": "b-to-a"}
        for invalid in (chosen | {"direction": "both"}, chosen | {"token": True}, chosen | {"count": 3}):
            with pytest.raises(CommandPayloadError):
                commit.validate_payload(invalid)
        with pytest.raises(ValueError):
            commit.handler(commit.validate_payload(chosen | {"token": first["token"]}))
        with pytest.raises(TaskUnavailableError):
            commit.handler(commit.validate_payload(chosen | {"request_id": uuid4().hex}))
        payload = commit.validate_payload(chosen)
        assert commit.handler(payload) == {"adopted": 1, "skipped": 0, "recording": "recorded", "refused": None}
        with pytest.raises(ValueError):
            commit.handler(payload)
        after = review.handler(review.validate_payload(whole | {"review_id": uuid4().hex}))
        monkeypatch.setattr(os, "stat", stat)
        assert (after["a_to_b"], after["b_to_a"]) == (2, 0)
        history, = service.list_history_page(activity_kind="adoption").runs
        assert (history.subject_kind, history.subject_id, history.source_context, history.target_context) == (
            "comparison", "b-to-a", str(b / "sub"), str(a / "Sub"),
        )
        assert history.filesystem_status == "completed" and history.item_count == 0
        phase, = history.phases
        assert (phase.phase, phase.items_done, phase.items_total) == ("adoption", 1, 1)
        paths = ("--database", str(service._runtime.ledger_path), "--history-database", str(service._runtime.history_path))
        for args in (("--kind", "adoption"), (history.run_token,)):
            code, text, error = _cli("history", *args, *paths)
            assert code == 0, error
            assert "b-to-a" in text and "adopted=1 reviewed=1" in text
        registry.close_task(run.task_id, run.session_id)
        assert not service._runtime._adoptions
        assert not store.read()


def test_abandoned_adoption_releases_pairs_even_without_the_reply(tmp_path, monkeypatch):
    a, b = tmp_path / "A", tmp_path / "B"
    for root in (a, b):
        _sample(root / "same")
    with _recovery_desktop(tmp_path) as (service, registry, _):
        _check(service, a)
        run = _start(registry, a, b, record=True)
        _finish(registry, run)
        task = run.task_id, run.request_id
        key = uuid4().hex
        review = registry.review_adoption(*task, None, key)
        assert review["a_to_b"] == 1 and run.request_id in service._runtime._adoptions
        with pytest.raises(ValueError):
            registry.commit_adoption(*task, key, "a-to-b")
        assert registry.dismiss_adoption(*task, key) == {"dismissed": True}
        assert not service._runtime._adoptions
        assert registry.dismiss_adoption(*task, key) == {"dismissed": False}
        with pytest.raises(ValueError):
            registry.commit_adoption(*task, review["token"], "a-to-b")
        assert not service.list_history_page(activity_kind="adoption").runs

        # Leave the page while a review is still reading. Cleanup has only its id.
        reading, publish = Event(), Event()
        original = runtime.review_adoption

        def delayed(*args):
            reading.set()
            assert publish.wait(10)
            return original(*args)

        with monkeypatch.context() as patch, ThreadPoolExecutor(2) as pool:
            patch.setattr(runtime, "review_adoption", delayed)
            pending = uuid4().hex
            preview = pool.submit(registry.review_adoption, *task, None, pending)
            try:
                assert reading.wait(5)
                dismissal = pool.submit(registry.dismiss_adoption, *task, pending)
                deadline = monotonic() + 5
                while service._manual_claims < 2 and not dismissal.done() and monotonic() < deadline:
                    sleep(0.01)
                assert service._manual_claims == 2
            finally:
                publish.set()
            assert dismissal.result(5) == {"dismissed": True}
            assert preview.result(5)["a_to_b"] == 1
            assert not service._runtime._adoptions

        registry.review_adoption(*task, None, uuid4().hex)
        successor = _start(registry, a, b, run, record=True)
        _finish(registry, successor)
        assert not service._runtime._adoptions
        next_key = uuid4().hex
        registry.review_adoption(successor.task_id, successor.request_id, None, next_key)
        with pytest.raises(TaskUnavailableError):
            registry.dismiss_adoption(*task, next_key)
        assert successor.request_id in service._runtime._adoptions
        registry.close_task(successor.task_id, successor.session_id)
        assert not service._runtime._adoptions


def test_adoption_verify_detects_mismatch_and_only_verified_files_can_donate(tmp_path):
    a, b, c = tmp_path / "A", tmp_path / "B", tmp_path / "C"
    for root in (a, b, c):
        _sample(root / "same")
        _sample(root / "other", b"xyz" if root == b else b"abc")
    stamp = (a / "same").stat().st_mtime_ns
    os.utime(b / "same", ns=(stamp, stamp + 100))
    with _recovery_desktop(tmp_path) as (service, registry, _):
        _check(service, a)
        run = _start(registry, a, b, record=True)
        _finish(registry, run)
        snapshot = service.get_task_comparison(run.task_id, run.request_id)
        node = next(n for n in snapshot.tree.nodes if n.rel_path == "same")
        pair = snapshot.rows[node.position]
        assert pair.status == "same" and pair.b.modified - pair.a.modified == 100
        assert pair.a.path is pair.b.path
        detail = registry.read_comparison(run.task_id, "detail", expected_revision=0, node_id=node.node_id)
        assert (detail["a"]["modified"], detail["b"]["modified"]) == (str(stamp), str(stamp + 100))
        assert (detail["a"]["evidence"], detail["b"]["evidence"]) == ("current", "missing")
        review = registry.review_adoption(run.task_id, run.request_id, None, uuid4().hex)
        assert (review["a_to_b"], review["b_to_a"]) == (2, 0)
        result = registry.commit_adoption(run.task_id, run.request_id, review["token"], "a-to-b")
        assert result["adopted"] == 2
        second = _start(registry, b, c, run, record=True)
        _finish(registry, second)
        review = registry.review_adoption(second.task_id, second.request_id, None, uuid4().hex)
        assert review["a_to_b"] == 0 and review["empty_reason"] == "unusable"
        snapshot = service.get_task_comparison(second.task_id, second.request_id)
        assert [row.a.evidence for row in snapshot.rows[1:]] == ["adopted", "adopted"]
        location = snapshot.rows[1].a.recorded.location_id
        assert all(row.last_verified_at is None and row.verification_state == "unverified"
                   for row in service.list_inventory(location))
        _check(service, b)
        assert all(row.last_verified_at is None for row in service.list_inventory(location))
        _check(service, b, verify=True)
        rows = {r.path: r for r in service.list_inventory(location)}
        assert rows["same"].last_verified_at is not None
        assert rows["other"].verification_invalidated_reason == "hash-mismatch"
        third = _start(registry, b, c, second, record=True)
        _finish(registry, third)
        assert registry.review_adoption(third.task_id, third.request_id, None, uuid4().hex)["a_to_b"] == 1
        registry.close_task(third.task_id, third.session_id)


def _adoption_bridge(registry, run):
    commands = production_command_specs(
        picker=lambda: None, slots=None, service=object(), registry=registry, cosmetics=None,
        shell_ready=lambda _: None, readiness_echo=lambda *_: False,
    )
    bridge = BridgeDispatcher(document=SimpleNamespace(require_trusted=lambda: None), commands=commands,
                              admit=lambda _: AdmissionGranted(ReadinessContext(CommandPhase.OPEN, 0)))

    def dispatch(command, **payload):
        return bridge.dispatch(json.dumps({
            "schema_version": BRIDGE_SCHEMA_VERSION, "request_id": uuid4().hex, "command": command,
            "payload": {"task_id": run.task_id, "request_id": run.request_id, **payload},
        }))

    return dispatch


def test_empty_adoption_explains_only_matching_files_in_scope(tmp_path):
    a, b = tmp_path / "A", tmp_path / "B"
    with _recovery_desktop(tmp_path) as (service, registry, _):
        for root in (a, b):
            _sample(root / "present" / "both")
            _check(service, root)
            _sample(root / "missing" / "one")
            _sample(root / "different" / "other", b"a" if root == a else b"bb")
        run = _start(registry, a, b, record=True)
        _finish(registry, run)
        dispatch = _adoption_bridge(registry, run)
        rows = registry.read_comparison(run.task_id, "window", expected_revision=0, offset=0, limit=20,
                                        anchor_node_id=None)["rows"]
        ids = {r["display"]: r["node_id"] for r in rows}

        def reason(folder=None):
            review = dispatch("review_adoption", node_id=ids[folder] if folder else None,
                              review_id=uuid4().hex)["result"]
            assert review["a_to_b"] == review["b_to_a"] == 0
            return review["empty_reason"]

        assert reason("present") == "present"
        assert reason("missing") == "missing"
        assert reason("different") == "no-match"
        assert reason() == "mixed"
        _check(service, a)
        assert reason("missing") == "stale"
        assert reason() == "stale"
        assert not service.list_history_page(activity_kind="adoption").runs
        fresh = _start(registry, a, b, run, record=True)
        _finish(registry, fresh)
        review = registry.review_adoption(fresh.task_id, fresh.request_id, None, uuid4().hex)
        assert review["a_to_b"] == 1 and review["empty_reason"] is None
        registry.close_task(fresh.task_id, fresh.session_id)


@pytest.mark.parametrize("fault", ["maintenance", "rollback", "lost-commit"])
def test_adoption_bridge_distinguishes_refusal_from_possible_commit(tmp_path, monkeypatch, fault):
    a, b = tmp_path / "A", tmp_path / "B"
    for root in (a, b):
        _sample(root / "one")
    with _recovery_desktop(tmp_path) as (service, registry, _):
        _check(service, a)
        run = _start(registry, a, b, record=True)
        _finish(registry, run)
        dispatch = _adoption_bridge(registry, run)
        location = service.get_task_comparison(run.task_id, run.request_id).rows[1].b.recorded.location_id

        def preview():
            return dispatch("review_adoption", node_id=None, review_id=uuid4().hex)["result"]

        token = preview()["token"]

        def commit():
            return dispatch("commit_adoption", token=token, direction="a-to-b")

        if fault == "maintenance":
            with acquire_database_claim(service._runtime.ledger_path, exclusive=True):
                assert preview() == {"refused": "maintenance"}
                assert commit()["result"] == {"refused": "maintenance"}
        else:
            write = runtime.commit_adoption

            def fail():
                raise OSError("injected adoption failure")

            def interrupt(*args, **kwargs):
                if fault == "rollback":
                    kwargs["committing"] = fail
                write(*args, **kwargs)
                fail()

            monkeypatch.setattr(runtime, "commit_adoption", interrupt)
            if fault == "rollback":
                assert commit()["result"] == {"adopted": 0, "skipped": 0, "recording": "recorded",
                                               "refused": "write-failed"}
            else:
                assert commit()["error"]["code"] == "internal_error"
        assert not commit()["ok"]
        recipient, = service.list_inventory(location)
        assert recipient.has_baseline == (fault == "lost-commit")
        history = service.list_history_page(activity_kind="adoption").runs
        if fault == "maintenance":
            assert not history
            assert preview()["a_to_b"] == 1
        elif fault == "rollback":
            assert len(history) == 1 and history[0].filesystem_status == "failed"
        else:
            assert len(history) == 1 and history[0].unfinished.outcome == "unknown"
        registry.close_task(run.task_id, run.session_id)


@pytest.mark.parametrize("intervening", ["scan-a", "scan-b", "baseline", "ledger", "history", "end", "reply"])
def test_adoption_confirmation_and_history_are_independent(tmp_path, monkeypatch, intervening):
    a, b = tmp_path / "A", tmp_path / "B"
    for root in (a, b):
        _sample(root / "one")
        _sample(root / "two")
    with _recovery_desktop(tmp_path) as (service, registry, _):
        _check(service, a)
        run = _start(registry, a, b, record=True)
        _finish(registry, run)
        task = run.task_id, run.request_id
        review = registry.review_adoption(*task, None, uuid4().hex)
        assert review["a_to_b"] == 2
        location = service.get_task_comparison(*task).rows[1].b.recorded.location_id

        def commit():
            return registry.commit_adoption(*task, review["token"], "a-to-b")

        def lost(*args, **kwargs):
            raise OSError("reply unavailable")

        if intervening == "reply":
            write = runtime.commit_adoption

            def lose_receipt(*args, **kwargs):
                write(*args, **kwargs)
                lost()

            monkeypatch.setattr(runtime, "commit_adoption", lose_receipt)
            with pytest.raises(OSError):
                commit()
        elif intervening == "history":
            with acquire_database_claim(service._runtime.history_path, exclusive=True):
                result = commit()
            assert result["recording"] == "not-recorded"
        elif intervening == "end":
            monkeypatch.setattr(HistoryObserver, "finalize", lost)
            assert commit()["recording"] == "partial"
        elif intervening == "ledger":
            replace_ledger_instance(service._runtime.ledger_path)
            assert commit() == {"adopted": 0, "skipped": 0, "recording": "recorded", "refused": "ledger-changed"}
        elif intervening == "baseline":
            _check(service, b)
            before = service._runtime.list_inventory(location)
            assert all(row.attestation.content.provenance == "verify" for row in before)
            assert commit() == {"adopted": 0, "skipped": 2, "recording": "recorded", "refused": None}
            assert service._runtime.list_inventory(location) == before
        else:
            scan = service.start_inventory(root_path=str(a if intervening == "scan-a" else b), selected_paths=("one",))
            _wait_terminal(service._dispatcher, scan.session_id)
            service.close_session(scan.session_id)
            assert commit() == {"adopted": 1, "skipped": 1, "recording": "recorded", "refused": None}
        with pytest.raises(ValueError):
            commit()
        rows = {row.path for row in service.list_inventory(location) if row.has_baseline}
        history = service.list_history_page(activity_kind="adoption").runs
        if intervening == "ledger":
            assert not rows and history[0].filesystem_status == "refused"
        elif intervening == "baseline":
            assert history[0].phases[0].items_done == 0 and history[0].phases[0].items_total == 2
        elif intervening.startswith("scan"):
            assert rows == {"two"} and history[0].phases[0].items_done == 1
        else:
            assert rows == {"one", "two"}
            if intervening == "history":
                assert not history
            else:
                unfinished, = history
                assert not unfinished.phases and unfinished.unfinished.outcome == "unknown"
        registry.close_task(run.task_id, run.session_id)


def test_browse_reopens_only_submitted_setup_and_replaces_across_cards(tmp_path, monkeypatch):
    a, b = tmp_path / "A", tmp_path / "B"
    a.mkdir()
    b.mkdir()
    shown = str(a) + os.sep
    with _recovery_desktop(tmp_path) as (service, registry, store):
        first = _start(registry, shown, b, record=True)
        _finish(registry, first)
        review = registry.review_adoption(first.task_id, first.request_id, None, uuid4().hex)
        off = _start(registry, b, a)
        _finish(registry, off)
        before = store.read()
        recents = service.remembered_locations()
        saved = before[0]
        for kind, paths in (("inventory", (shown,)), ("storage", (shown,)), ("storage", (shown, str(b))),
                            ("comparison", (shown,)), ("comparison", ("relative", str(b)))):
            with pytest.raises(runtime.RecoveryRejected):
                service._runtime.recovered_options(replace(saved, kind=kind, browse=replace(saved.browse, paths=paths)))
    a.rename(tmp_path / "gone")
    with monkeypatch.context() as patch:
        def forbidden(*args, **kwargs):
            pytest.fail("saved Browse Setup attempted to load an old run or start work")

        patch.setattr(NamiSyncService, "_submit", forbidden)
        for name in ("_history_read", "remembered_locations", "admit_saved_location"):
            patch.setattr(runtime.LocalWorkflowRuntime, name, forbidden)
        with _recovery_desktop(tmp_path) as (service, registry, store):
            rows = registry.list_tasks().tasks
            assert [(row.task_id, row.prior_session_id) for row in rows] == [
                (run.task_id, run.session_id) for run in (first, off)
            ]
            assert [row.folder_labels for row in rows] == [(shown, str(b)), (str(b), str(a))]
            for row in rows:
                assert row.restore_state == "ready" and row.task_kind == "comparison"
                assert row.session_id is row.request_id is None
                setup = registry.read_task_setup(row.task_id)
                assert setup.record == (row.task_id == first.task_id)
                assert not setup.can_edit and not setup.options
                with pytest.raises(TaskUnavailableError):
                    registry.edit_task_setup(row.task_id)
                with pytest.raises(TaskUnavailableError):
                    registry.read_comparison(row.task_id, "summary")
            setup = registry.read_task_setup(first.task_id)
            assert (setup.source.display, setup.target.display) == (shown, str(b))
            with pytest.raises(TaskUnavailableError):
                registry.commit_adoption(first.task_id, first.request_id, review["token"], "a-to-b")
            assert not service._dispatcher.list() and store.read() == before
            for _ in range(2):
                assert registry.request_task_close(off.task_id, None).disposition == "closed"
            patch.undo()
            storage = registry.start_storage(first.task_id, first.session_id, str(b),
                                             command_id=uuid4().hex, wire_intent=("storage", str(b)))
            _finish(registry, storage)
    with _recovery_desktop(tmp_path) as (service, registry, store):
        row, = registry.list_tasks().tasks
        assert row.task_kind == "storage" and row.prior_session_id == storage.session_id
        assert row.folder_labels == (str(b),)
        assert row.predecessor.run_token == first.request_id
        setup = registry.read_task_setup(row.task_id)
        assert setup.root.display == str(b) and not setup.can_edit and not setup.record
        assert service.remembered_locations() == recents
        assert len(service.list_history_page().runs) == 1
        with pytest.raises(TaskUnavailableError):
            registry.read_storage(row.task_id, "summary")
        again = _start(registry, b, b, storage, record=True)
        _finish(registry, again)
        assert service.get_history_summary(again.request_id).earlier_related_run == first.request_id
        registry.close_task(again.task_id, again.session_id)
        assert not store.read()


def test_browse_refused_save_preserves_snapshot_and_rail(tmp_path, monkeypatch):
    folder = tmp_path / "root"
    folder.mkdir()
    with _recovery_desktop(tmp_path) as (service, registry, store):
        run = _start(registry, folder, folder)
        _finish(registry, run)
        saved = store.read()
        summary = registry.read_comparison(run.task_id, "summary")

        def full(conn):
            raise OSError("full")

        monkeypatch.setattr(store, "_commit", full)
        with pytest.raises(RecoveryRefused):
            _start(registry, folder, folder, run, record=True)
        with pytest.raises(RecoveryRefused):
            registry.close_task(run.task_id, run.session_id)
        assert registry.read_comparison(run.task_id, "summary") == summary
        assert registry.recovery_order() == (run.task_id,) and store.read() == saved
        assert not service.list_history_page().runs and not service.list_locations().locations


def test_recorded_comparison_one_run_and_family_through_off(tmp_path):
    a, b = tmp_path / "A", tmp_path / "B"
    a.mkdir()
    b.mkdir()
    (a / "File").touch()
    with _recovery_desktop(tmp_path) as (service, registry, store):
        run = _start(registry, a, b, record=True)
        result = _finish(registry, run)
        assert registry.read_task_setup(run.task_id).record is True
        assert [(p["phase"], p["status"]) for p in result["phases"]] == [
            ("inventory-a", "completed"), ("inventory-b", "completed"),
        ]
        first = service.get_history_summary(run.request_id)
        assert (first.activity_kind, first.source_context, first.target_context) == ("comparison", str(a), str(b))
        assert first.audit_status == "ok" and first.ledger_membership == "current"
        assert len(service.list_locations().locations) == 2
        off = _start(registry, b, a, run)
        assert not _finish(registry, off)["phases"]
        assert registry.list_tasks().tasks[0].predecessor.run_token == run.request_id
        assert registry.read_task_setup(off.task_id).record is False
        command = uuid4().hex
        again = _start(registry, b, a, off, command, record=True)
        assert _start(registry, b, a, off, command, record=True) == again
        _finish(registry, again)
        assert service.get_history_summary(again.request_id).earlier_related_run == run.request_id
        assert service.get_history_summary(run.request_id).later_related_run == again.request_id
        assert len(service.list_history_page(10, activity_kind="comparison").runs) == 2
        assert len(service.list_history_page().runs) == 2
        registry.close_task(again.task_id, again.session_id)
        assert not store.read()


@pytest.mark.parametrize("when,expected", [
    ("before", ["incomplete", "incomplete"]),
    ("between", ["completed", "incomplete"]),
    ("after", ["completed", "completed"]),
    ("read-a", ["completed", "incomplete"]),
    ("read-b", ["completed", "completed"]),
])
def test_recorded_comparison_cancellation(tmp_path, monkeypatch, when, expected):
    a, b = tmp_path / "A", tmp_path / "B"
    for root in (a, b):
        root.mkdir()
        (root / "one").touch()
        (root / "two").touch()
    stop, proceed = Event(), Event()
    with _recovery_desktop(tmp_path) as (service, registry, _):
        deps = service._runtime._inventory_deps
        original = LedgerRecorder.record_inventory
        writes = []

        def gate():
            stop.set()
            assert proceed.wait(20)

        def scan(*args, **kwargs):
            if when == "before":
                gate()
            return deps.scanner(*args, **kwargs)

        def write(self, command):
            receipt = original(self, command)
            writes.append(command.location_id)
            if (len(writes), when) in ((1, "between"), (2, "after")):
                gate()
            return receipt

        batches = []
        append = repositories._append_inventory_snapshots

        def read(snapshots, rows):
            append(snapshots, rows)
            if (len(writes), when) in ((1, "read-a"), (2, "read-b")):
                batches.append(len(snapshots))
                gate()

        if when.startswith("read-"):
            monkeypatch.setattr(repositories, "QUERY_SUBJECT_BATCH_SIZE", 1)
            monkeypatch.setattr(repositories, "_append_inventory_snapshots", read)
        monkeypatch.setattr(service._runtime, "_inventory_deps", replace(deps, scanner=scan))
        monkeypatch.setattr(LedgerRecorder, "record_inventory", write)
        run = _start(registry, a, b, record=True)
        try:
            assert stop.wait(10)
            assert registry.control_all_tasks("cancel").canceling == 1
        finally:
            proceed.set()
        result = _finish(registry, run, "canceled")
        saved, = service._recovery.store.read()
        assert saved.last_run == run.request_id and not saved.degraded
        assert [phase["status"] for phase in result["phases"]] == expected
        summary = service.get_history_summary(run.request_id)
        assert summary.canceled and [p.status for p in summary.phases] == expected
        assert result["recording"] == summary.recording_status == "ok"
        assert len(writes) == expected.count("completed")
        if when.startswith("read-"):
            assert batches == [1]
            monkeypatch.setattr(repositories, "_append_inventory_snapshots", append)
        for location in writes:
            assert {row.path for row in service.list_inventory(location)} == {"one", "two"}
        with pytest.raises(TaskUnavailableError):
            registry.read_comparison(run.task_id, "summary")
        with pytest.raises(TaskUnavailableError):
            registry.review_adoption(run.task_id, run.request_id, None, uuid4().hex)
        registry.close_task(run.task_id, run.session_id)


@pytest.mark.parametrize("fault,expected", [
    ("write", ["completed", "failed"]),
    ("lost-receipt", ["completed", "failed"]),
    ("readback", ["completed", "incomplete"]),
    (ScanWarningCode.ROOT_UNAVAILABLE, ["completed", "incomplete"]),
    (ScanWarningCode.VOLUME_UNAVAILABLE, ["completed", "incomplete"]),
    ("union", ["completed", "completed"]),
])
def test_recorded_comparison_failure_keeps_confirmed_writes(tmp_path, monkeypatch, fault, expected):
    a, b = tmp_path / "A", tmp_path / "B"
    for root in (a, b):
        root.mkdir()
        (root / root.name).touch()
        (root / (root.name + "2")).touch()
    with _recovery_desktop(tmp_path) as (service, registry, _):
        original = LedgerRecorder.record_inventory
        committed = []

        def write(self, command):
            if committed and fault == "write":
                raise OSError("write failure")
            receipt = original(self, command)
            committed.append(command.location_id)
            if len(committed) == 2 and fault == "lost-receipt":
                raise OSError("receipt lost")
            return receipt

        def unreadable(*args, **kwargs):
            raise OSError("readback failure")

        with monkeypatch.context() as patch:
            patch.setattr(LedgerRecorder, "record_inventory", write)
            if isinstance(fault, ScanWarningCode):
                deps = service._runtime._inventory_deps

                def scan(root, *args, **kwargs):
                    result = deps.scanner(root, *args, **kwargs)
                    if root.path == str(b):
                        return replace(result, complete=False, warnings=(ScanWarning(fault, None),))
                    return result

                patch.setattr(service._runtime, "_inventory_deps", replace(deps, scanner=scan))
            if fault == "readback":
                patch.setattr(LedgerRepository, "get_inventory", unreadable)
            if fault == "union":
                patch.setattr(comparison, "_LIMIT", 3)
            run = _start(registry, a, b, record=True)
            result = _finish(registry, run, "failed")
        assert [p["status"] for p in result["phases"]] == expected
        summary = service.get_history_summary(run.request_id)
        assert summary.filesystem_status == "failed" and [p.status for p in summary.phases] == expected
        assert result["recording"] == summary.recording_status == ("degraded" if "failed" in expected else "ok")
        assert len(committed) == (2 if fault in ("union", "lost-receipt") else 1)
        assert all(len(service.list_inventory(location)) == 2 for location in committed)
        assert not service._runtime._comparisons
        if isinstance(fault, ScanWarningCode):
            assert "Folder B is unavailable or changed" in summary.error
        if fault == "union":
            assert "ComparisonLimit" in summary.error
        registry.close_task(run.task_id, run.session_id)


@pytest.mark.parametrize("lost_at", ["history", "release"])
def test_recorded_comparison_uncertain_audit_keeps_task_on_replacement(tmp_path, monkeypatch, lost_at):
    a = tmp_path / "A"
    a.mkdir()
    (a / "one").touch()
    with _recovery_desktop(tmp_path) as (service, registry, store):
        def lost(observer, result):
            observer.flush()
            raise OSError("terminal unavailable")

        if lost_at == "history":
            monkeypatch.setattr(HistoryObserver, "finalize", lost)
        first = _start(registry, a, a, record=True)
        if lost_at == "release":
            _wait_terminal_snapshot(registry, first.task_id, first.session_id)
        else:
            result = _finish(registry, first)
            assert result["audit"] == "degraded" and result["recording"] == "ok"
            assert [p["status"] for p in result["phases"]] == ["completed", "completed"]
            history = service.get_history_summary(first.request_id)
            assert history.completion_status == "incomplete" and not history.phases and history.recording_status is None
        assert len(service.list_locations().locations) == 1
    with _recovery_desktop(tmp_path) as (_, registry, store):
        off = _start(registry, a, a, first)
        _finish(registry, off)
        tasks = {task.task_id: task for task in registry.list_tasks().tasks}
        assert set(tasks) == {first.task_id, off.task_id}
        assert tasks[off.task_id].predecessor.kept == "audit-degraded"
        assert tasks[off.task_id].predecessor.run_token == (first.request_id if lost_at == "history" else None)
        assert {row.task_id for row in store.read()} == set(tasks)
    with _recovery_desktop(tmp_path) as (_, registry, store):
        tasks = {task.task_id: task for task in registry.list_tasks().tasks}
        assert tasks[off.task_id].predecessor.kept == "audit-degraded"
        assert tasks[first.task_id].restore_state == "ready"
        for run in (off, first):
            registry.request_task_close(run.task_id, None)
        assert not store.read()


def test_recorded_evidence_matches_fresh_observations_and_is_retained(tmp_path, monkeypatch):
    a, b = tmp_path / "A", tmp_path / "B"
    with _recovery_desktop(tmp_path) as (service, registry, _):
        for root in (a, b):
            root.mkdir()
            (root / "match").write_bytes(b"same")
            (root / "different").write_text(root.name)
            (root / "stale").touch()
            (root / "removed").touch()
            seed = service.start_baseline(root_path=str(root))
            _wait_terminal(service._dispatcher, seed.session_id)
            service.close_session(seed.session_id)
            (root / "removed").unlink()
            (root / "fresh").touch()
        (b / "stale").write_bytes(b"changed")
        calls = []
        deps = service._runtime._inventory_deps

        def scan(root, *args, **kwargs):
            calls.append(root.path)
            return deps.scanner(root, *args, **kwargs)

        monkeypatch.setattr(service._runtime, "_inventory_deps", replace(deps, scanner=scan))
        run = _start(registry, a, b, record=True)
        _finish(registry, run)
        assert calls == [str(a), str(b)]
        for location in service.list_locations().locations:
            rows = {row.path: row for row in service.list_inventory(location.location_id)}
            assert rows["removed"].presence == "missing" and not rows["fresh"].has_baseline
        (a / "match").unlink()
        page = registry.read_comparison(run.task_id, "window", expected_revision=0, offset=0, limit=16, anchor_node_id=None)
        details = {row["display"]: registry.read_comparison(run.task_id, "detail", expected_revision=0, node_id=row["node_id"])
                   for row in page["rows"]}
        assert details["match"]["checksums"] == "agree" and details["different"]["checksums"] == "differ"
        assert details["stale"]["a"]["evidence"] == "current" and details["stale"]["b"]["evidence"] == "stale"
        assert details["fresh"]["a"]["evidence"] == "missing"
        assert details["fresh"]["checksums"] is details["stale"]["checksums"] is None
        assert "removed" not in details
        registry.close_task(run.task_id, run.session_id)


def test_recorded_comparison_keeps_inventory_request_id_bound(tmp_path):
    with _recovery_desktop(tmp_path) as (service, _, _):
        request = comparison.ComparisonRequest("", str(tmp_path), str(tmp_path), True)
        with pytest.raises(ValueError, match="request id"):
            service._runtime.prepare_comparison(request)


def test_recording_respects_restore_gate_and_off_still_compares(tmp_path, monkeypatch):
    a = tmp_path / "A"
    a.mkdir()
    with _recovery_desktop(tmp_path) as (service, registry, store):
        monkeypatch.setattr(service, "_ledger_restores", 1)
        with pytest.raises(LedgerRestoringError):
            _start(registry, a, a, record=True)
        off = _start(registry, a, a)
        _finish(registry, off)
        assert not service.list_history_page().runs and not service.list_locations().locations
        assert [row.task_id for row in store.read()] == [off.task_id]
        registry.close_task(off.task_id, off.session_id)


@pytest.mark.parametrize("side", ["A", "B"])
def test_prior_population_advises_before_both_walks_without_claiming_live_size(tmp_path, monkeypatch, side):
    a, b = tmp_path / "A", tmp_path / "B"
    a.mkdir()
    b.mkdir()
    with _recovery_desktop(tmp_path) as (service, registry, _):
        first = _start(registry, a, b, record=True)
        _finish(registry, first)
        locations = service.list_locations().locations
        chosen = locations[0 if side == "A" else 1].location_id
        deps = service._runtime._inventory_deps
        observations = []

        def hint(self, location, threshold):
            assert threshold == 120_000
            return location == chosen

        def scan(root, *args, **kwargs):
            observations.append((root.path, kwargs["population_admission"].ctx))
            return deps.scanner(root, *args, **kwargs)

        monkeypatch.setattr(LedgerRepository, "inventory_exceeds", hint)
        monkeypatch.setattr(service._runtime, "_inventory_deps", replace(deps, scanner=scan))
        prepared = service._runtime.prepare_comparison(comparison.ComparisonRequest(uuid4().hex, str(a), str(b), True))
        from namisync.core.session import RunContext
        ctx = RunContext(emit=lambda event: observations.append(event.phase), checkpoint=lambda: None)
        result = service._runtime.open_comparison(prepared.checkpoint).run(ctx)
        assert result.status == "completed"
        assert observations == ["comparison-prior-large", (str(a), ctx), (str(b), ctx)]
        assert not service._runtime.get_comparison(prepared.checkpoint.request.request_id).large
        registry.close_task(first.task_id, first.session_id)


def test_comparison_without_databases(tmp_path):
    a, b = tmp_path / "A", tmp_path / "B"
    a.mkdir()
    b.mkdir()
    (a / "File").write_text("one")
    (b / "file").write_text("longer")
    (a / "solo").mkdir()
    (a / "solo" / "child").touch()
    with NamiSyncService(tmp_path / "ledger.db", tmp_path / "history.db") as service:
        registry = TaskRegistry(service)
        try:
            run = _start(registry, a, b)
            _finish(registry, run)
            assert registry.list_tasks().tasks[0].task_kind == "comparison"
            setup = registry.read_task_setup(run.task_id)
            assert (setup.source.display, setup.target.display) == (str(a), str(b))
            result = service.get_task_comparison(run.task_id, run.request_id)
            assert [row.status for row in result.rows[1:]] == ["case-differs", "only-a", "only-a"]
            assert result.rows[0].differences == 3
            registry.close_task(run.task_id, run.session_id)
            assert not service._runtime._comparisons
        finally:
            registry.begin_close()
    assert not (tmp_path / "ledger.db").exists()
    assert not (tmp_path / "history.db").exists()


def test_recovery_desktop_comparison_replacement(tmp_path, monkeypatch):
    a, b = tmp_path / "A", tmp_path / "B"
    a.mkdir()
    b.mkdir()
    (a / "File").touch()
    with _recovery_desktop(tmp_path) as (service, registry, store):
        before = service.remembered_locations()
        calls = []

        def forbidden(*args, **kwargs):
            calls.append(True)
            raise AssertionError("comparison read a database")

        with monkeypatch.context() as patch:
            for name in ("_database", "validate_database_contracts", "read_ledger_instance",
                         "remembered_locations", "recovery_admission", "_ensure_database_contracts"):
                patch.setattr(service._runtime, name, forbidden)
            run = _start(registry, a, b)
            _finish(registry, run)
            with pytest.raises(TaskUnavailableError):
                registry.review_adoption(run.task_id, run.request_id, None, uuid4().hex)
            assert [row.task_id for row in store.read()] == [run.task_id]
            command = uuid4().hex
            child = _start(registry, b, a, run, command)
            assert _start(registry, b, a, run, command) == child
            _finish(registry, child)
            task, = registry.list_tasks().tasks
            assert task.predecessor.run_token is None
            assert service.get_task_comparison(child.task_id, child.request_id).rows[1].status == "only-b"
            registry.close_task(child.task_id, child.session_id)
            assert not service._runtime._comparisons and not calls
        assert not store.read() and service.remembered_locations() == before


def test_comparison_waiting_held_cancel_and_replace_only_after_release(tmp_path, monkeypatch):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    first, proceed = Event(), Event()
    with _recovery_desktop(tmp_path) as (service, registry, store):
        scanner = service._runtime._scanner
        scan = scanner.scan

        def gate(*args, **kwargs):
            first.set()
            assert proceed.wait(20)
            return scan(*args, **kwargs)

        monkeypatch.setattr(scanner, "scan", gate)
        running = _start(registry, a, b)
        try:
            assert first.wait(10)
            waiting = _start(registry, b, a)
            deadline = monotonic() + 5
            while registry.comparison_blocker(waiting.task_id, waiting.session_id) is None and monotonic() < deadline:
                sleep(0.01)
            assert registry.comparison_blocker(waiting.task_id, waiting.session_id) == running.task_id
            with pytest.raises(TaskUnavailableError):
                _start(registry, a, b, running)
            paused = registry.control_all_tasks("pause")
            assert paused.held == 1 and paused.paused == 0 and paused.still_running == 1
            saved = store.read()
            assert [row.task_id for row in saved] == [running.task_id, waiting.task_id]
            assert all(row.queue is None and not row.unresolved for row in saved)
            assert registry.control_all_tasks("resume").resumed == 1
            assert registry.control_all_tasks("cancel").canceling == 2
        finally:
            proceed.set()
        _finish(registry, running, "canceled")
        _finish(registry, waiting, "canceled")
        successor = _start(registry, a, b, running)
        _finish(registry, successor)
        result = registry.close_tasks(tuple((t.task_id, t.session_id) for t in (waiting, successor)))
        assert [item.disposition for item in result.tasks] == ["closed", "closed"]
        assert not service._runtime._comparisons and not store.read()


def test_external_volume_wait_is_not_a_link_to_another_task(tmp_path, monkeypatch):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    proceed = Event()
    with _recovery_desktop(tmp_path) as (service, registry, store):
        provider = service._dispatcher._lock_provider
        acquire = provider.acquire

        def blocked(resources, canceled, on_external_wait=None):
            on_external_wait()
            assert proceed.wait(20)
            return acquire(resources, canceled, on_external_wait)

        monkeypatch.setattr(provider, "acquire", blocked)
        run = _start(registry, a, b)
        try:
            deadline = monotonic() + 5
            revision = None
            while monotonic() < deadline:
                snap = registry.read_task_snapshot(run.task_id, run.session_id, after_revision=revision)
                if snap["external_wait"]:
                    break
                revision = snap["revision"]
            assert snap["external_wait"]
            assert registry.comparison_blocker(run.task_id, run.session_id) is None
        finally:
            proceed.set()
        _finish(registry, run)
        assert [row.task_id for row in store.read()] == [run.task_id]


def test_full_rail_refuses_handoff_and_failed_replacement_keeps_snapshot(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    (a / "only").touch()
    with _recovery_desktop(tmp_path) as (service, registry, store):
        run = _start(registry, a, b)
        _finish(registry, run)
        summary = registry.read_comparison(run.task_id, "summary")
        assert summary["differences"] == 1
        (a / "only").unlink()
        with pytest.raises(comparison.ComparisonLocationUnavailable):
            _start(registry, a, b / "missing", run)
        assert registry.read_comparison(run.task_id, "summary") == summary
        for _ in range(TASK_EFFECT_CAPACITY - 2):
            registry.create_task_shell(uuid4().hex)
        with pytest.raises(TaskCapacityError):
            registry.create_task_shell(uuid4().hex)
        assert registry.read_comparison(run.task_id, "summary") == summary
        fresh = _start(registry, a, b, run)
        _finish(registry, fresh)
        assert registry.read_comparison(fresh.task_id, "summary")["differences"] == 0
        assert [row.task_id for row in store.read()] == [fresh.task_id]


def test_comparison_view_is_snapshot_scoped_and_revision_checked(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    (a / "only").mkdir()
    (a / "only" / "child").touch()
    (a / "first").write_bytes(b"x")
    (a / "second").write_bytes(b"xx")
    (b / "missing").touch()
    with _recovery_desktop(tmp_path) as (_, registry, _):
        run = _start(registry, a, b)
        _finish(registry, run)

        def read(action, **kw):
            return registry.read_comparison(run.task_id, action, **kw)

        def update(revision, **kw):
            settings = dict(search_query="", filters=frozenset(), sort_column="a-size",
                            sort_direction="descending", collapse_node_id=None, collapsed=None, focus_node_id=None)
            return read("update", expected_revision=revision, **(settings | kw))

        def window(revision, anchor=None):
            return read("window", expected_revision=revision, offset=0, limit=256, anchor_node_id=anchor)

        assert read("summary")["total"] == 4
        page = window(0)
        first, missing, only, second = page["rows"]
        assert only["items"] == 1 and only["expanded"] is False
        (a / "first").unlink()
        assert update(0)["view_revision"] == 1
        assert update(0, filters=["only-b"])["view_revision"] == 1
        for action, kw in (("window", dict(offset=0, limit=1, anchor_node_id=None)), ("detail", dict(node_id=first["node_id"]))):
            with pytest.raises(ValueError):
                read(action, expected_revision=0, **kw)
        sorted_page = window(1, first["node_id"])
        assert sorted_page["anchor_visible_index"] == 1
        assert sorted_page["rows"] == [second | {"visible_index": 0, "position_in_set": 1},
                                       first | {"visible_index": 1, "position_in_set": 2},
                                       missing | {"visible_index": 2, "position_in_set": 3},
                                       only | {"visible_index": 3, "position_in_set": 4}]
        detail = read("detail", expected_revision=1, node_id=first["node_id"])
        assert detail["a"]["size"] == "1" and detail["b"] is None
        assert update(1, filters=["only-b"])["total"] == 1
        assert window(2, first["node_id"])["anchor_visible_index"] is None
        assert update(2, focus_node_id=only["node_id"])["total"] == 1
        child, = window(3)["rows"]
        assert child["display"] == "child" and child["depth"] == 0
        assert update(3, collapse_node_id=only["node_id"], collapsed=False, search_query="child")["total"] == 2
        assert [row["display"] for row in window(4)["rows"]] == ["only", "child"]


@pytest.mark.parametrize("record", [False, True])
def test_close_finished_keeps_unread_comparison_before_view_open(tmp_path, monkeypatch, record):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    (b / "opposite").touch()
    with _recovery_desktop(tmp_path) as (service, registry, store):
        scanner = service._runtime._scanner
        scan = scanner.scan

        def incomplete(root, *args, **kwargs):
            result = scan(root, *args, **kwargs)
            if root.path == str(a):
                return replace(result, complete=False, warnings=(ScanWarning(ScanWarningCode.ENUMERATION_ERROR, ""),))
            return result

        monkeypatch.setattr(scanner, "scan", incomplete)
        monkeypatch.setattr(service._runtime, "_inventory_deps", replace(service._runtime._inventory_deps, scanner=incomplete))
        run = _start(registry, a, b, record=record)
        _finish(registry, run)
        assert registry.list_tasks().tasks[0].scan_unread
        if record:
            history = service.get_history_summary(run.request_id)
            assert [(phase.phase, phase.status) for phase in history.phases] == [
                ("inventory-a", "completed"), ("inventory-b", "completed"), ("coverage", "incomplete"),
            ]
        result = registry.close_tasks(((run.task_id, run.session_id),))
        assert result.tasks[0].disposition == "kept"
        assert registry.read_comparison(run.task_id, "summary")["unread"]
        if record:
            review = registry.review_adoption(run.task_id, run.request_id, None, uuid4().hex)
            assert (review["a_to_b"], review["b_to_a"], review["empty_reason"]) == (0, 0, "no-match")
        registry.close_task(run.task_id, run.session_id)
        assert not service._runtime._comparisons and not store.read()
