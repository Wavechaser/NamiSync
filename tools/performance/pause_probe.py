"""One fresh desktop exit sample, using synthetic scans and copy settlements."""

from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic, monotonic_ns, sleep

from namisync.core.evidence import Attestation, ContentEvidence, Outcome, Provenance
from namisync.core.events import ItemOutcome
from namisync.core.execution import PublishedCopyEvidence, RecordedCopyIdentity
from namisync.core.models import FileIdentity
from namisync.core.pathing import normalize_relative_path
from namisync.core.planning import OperationKind
from namisync.core.preflight import ObservedWorld, Verdict
from namisync.interfaces.service import DesktopExit, NamiSyncService
from namisync.interfaces.web.drain import TaskRegistry
from namisync.interfaces.web.paths import AppPaths
from namisync.workflows import LocationCandidate


BASE = datetime(2026, 12, 26, tzinfo=UTC)


@contextmanager
def _desktop(paths):
    def refuse(message):
        raise RuntimeError(message)

    with NamiSyncService(paths.ledger, paths.history) as service:
        registry = TaskRegistry(service)
        publish = service.prepare_recovery(paths.recovery, refuse, registry.bind_recovery_order)
        if not paths.ledger.exists():
            service.initialize_database_contracts()
        publish()
        assert service.adopt_database_contracts().state == "ready"
        registry.save_release = service.save_task_release
        registry.restore_tasks()
        try:
            yield service, registry
        finally:
            registry.begin_close()


def _workload(deps, rows, done, seed, ready):
    def scan(*args, **kwargs):
        result = deps.scanner(*args, **kwargs)
        if not result.files:
            return result
        sample, = result.files

        def record(i):
            path = f"set{seed % 100:02d}\\photograph-{seed:08x}-{i:08d}.raw"
            ticks = int.from_bytes(sha256(path.encode()).digest()[:8]) % (86400 * 10**7)
            return replace(
                sample, rel_path=path, rel_path_key=normalize_relative_path(path),
                mtime_ns=int(BASE.timestamp()) * 10**9 - ticks * 100,
                file_identity=FileIdentity(result.volume_id.serial, i + 1),
            )

        return replace(result, files=tuple(map(record, range(rows))))

    def executor(xset, context, *args):
        assert len(xset.selection) == len(xset.plan.operations) == rows
        assert all(op.kind is OperationKind.COPY and op.content_bytes == 4096 for op in xset.plan.operations)
        for i, op in enumerate(xset.plan.operations[:done]):
            path = op.target_rel_path
            digest = sha256(f"{seed}/{path}".encode()).digest()
            subject = replace(
                op.source_expected, file_identity=FileIdentity(xset.plan.target_volume_id.serial, i + rows + 1),
            )
            observed = BASE + timedelta(microseconds=i * 65536 + int.from_bytes(digest[-2:]))
            content = ContentEvidence("xxh3_128", digest[:16], subject.size, Provenance.COPY_ATTESTED, observed)
            identity = RecordedCopyIdentity(str(i + 1), "2", xset.run_id, normalize_relative_path(path))
            evidence = PublishedCopyEvidence(Attestation(content, subject), identity)
            context.emit(ItemOutcome(op.op_id, op.kind, path, Outcome.SUCCEEDED))
            xset.status[op.op_id] = Outcome.SUCCEEDED
            xset.published_evidence[op.op_id] = evidence
            xset.bytes_done_high_water += subject.size
        def checkpoint():
            ready.set()
            while True:
                context.checkpoint()
                sleep(0.001)

        # Enter the real executor at the remaining copy. Its normal pause
        # cleanup, recorder flush and progress publication are inside the timer.
        return deps.executor(xset, replace(context, checkpoint=checkpoint), *args)

    return replace(
        deps, scanner=scan, executor=executor,
        observer=lambda *a, **kw: ObservedWorld({}, {}, frozenset(), {}, 0, 0, None, BASE),
        preflight=lambda review, world, **kw: Verdict(True, (), world),
    )


def _state(task, request, items):
    execution = request.execution_set
    assert execution.run_id == task.request_id
    return dict(
        task_id=task.task_id, session_id=task.session_id, run_id=execution.run_id,
        plan_fingerprint=execution.plan.fingerprint, operations=len(execution.plan.operations),
        settled=len(execution.status), evidence=len(execution.published_evidence), items=len(items),
    )


def sample(root: Path, rows: int, done: int, seed: int) -> dict:
    paths = AppPaths.from_root(root / "app")
    paths.root.mkdir()
    source, target = root / "source", root / "target"
    for folder in (source, target):
        (folder / f"set{seed % 100:02d}").mkdir(parents=True)
    (source / "seed.txt").write_bytes(b"n" * 4096)
    ready = Event()
    with _desktop(paths) as (service, registry):
        dispatcher = service._dispatcher
        service._runtime._deps = _workload(service._runtime._deps, rows, done, seed, ready)
        shell = registry.create_task_shell("3" * 32)
        plan = registry.start_setup_plan(
            shell.task_id, LocationCandidate.literal(str(source)), LocationCandidate.literal(str(target)),
            replace(service.read_setup_options(), verify_after_execute=True),
            command_id="4" * 32, wire_intent=("plan",),
        )
        deadline = monotonic() + 300
        while (record := dispatcher.get(plan.session_id)).result is None:
            assert monotonic() < deadline
            sleep(0.02)
        assert record.result.status == "completed", record.result.error
        snapshot = registry.read_task_snapshot(plan.task_id, plan.session_id, after_revision=None)
        registry.release_terminal_session(plan.task_id, plan.session_id, snapshot["revision"])
        admission = monotonic_ns()
        run = registry.start_execution(
            plan.task_id, request_id=plan.request_id, expected_revision=0, destructive_acknowledged=False,
            command_id="8" * 32, wire_intent=("execute",),
        )
        admission_ns = monotonic_ns() - admission
        deadline = monotonic() + 600
        while not ready.wait(0.05):
            record = dispatcher.get(run.session_id)
            assert record.result is None, record.result.error
            assert monotonic() < deadline

        start_ns = monotonic_ns()
        summary = service.prepare_desktop_exit()
        stop_ns = monotonic_ns()

        assert summary == DesktopExit(active=1, paused=1), summary
        record = dispatcher.get(run.session_id)
        assert record.state == "paused" and not record.stored.resume_notice
        original = record.checkpoint.materialize()
        items = tuple(dispatcher._item_events[run.session_id])
        before = _state(run, original, items)
        closing = monotonic_ns()
    closed = monotonic_ns()
    with _desktop(paths) as (service, registry):
        task, = service._recovery.store.read()
        queue = task.queue
        assert queue.started_at and queue.held and not (queue.opening or queue.resuming or queue.audit_gap)
        registry.open_saved_task(task.task_id, task.session_id)
        record = service._dispatcher.get(task.session_id)
        opened = monotonic_ns()
        assert record.state == "paused"
        recovered = record.checkpoint.materialize()
        restored = tuple(service._dispatcher._item_events[task.session_id])
        assert recovered == original and restored == items
        after = _state(task, recovered, restored)
        assert after == before and after["operations"] == rows
        assert after["settled"] == after["evidence"] == after["items"] == done
        history = service.get_history_summary(task.request_id)
        assert history.session_id == task.session_id and history.completion_status == "incomplete"
        assert history.item_count == done and not (history.duplicate_item_count or history.rejected_event_count)
        return dict(
            rows=rows, done=done, seed=seed, pid=os.getpid(), parent_pid=os.getppid(),
            python=sys.version, sqlite=sqlite3.sqlite_version,
            start_ns=start_ns, stop_ns=stop_ns, elapsed_ns=stop_ns - start_ns, admission_ns=admission_ns,
            close_ns=closed - closing, reopen_ns=opened - closed, db_bytes=paths.recovery.stat().st_size,
            active=summary.active, paused=summary.paused, unsaved=summary.unsaved,
            held=queue.held, opening=queue.opening, resuming=queue.resuming, audit_gap=queue.audit_gap,
            history_items=history.item_count, history_duplicates=history.duplicate_item_count,
            history_rejected=history.rejected_event_count, before=before, after=after,
        )


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("This measurement requires assertions")
    with TemporaryDirectory(dir="build") as folder:
        result = sample(Path(folder).resolve(), *map(int, sys.argv[1:]))
    print(json.dumps(result))
