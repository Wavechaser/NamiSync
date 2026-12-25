"""Desktop composition stopped at a real SQLite commit, or started cold with no work."""

from contextlib import closing
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import sys
from time import monotonic, sleep

from namisync.db.claims import DatabaseInUse
from namisync.interfaces.service import NamiSyncService
from namisync.interfaces.web.drain import TaskRegistry
from namisync.interfaces.web.paths import AppPaths
from namisync.workflows import LocationCandidate

from tests.interfaces.web._drain_fixtures import _release_terminal, _start, _wait_terminal_snapshot


def _fail(message):
    raise AssertionError(message)


def _snapshot(paths, source, target):
    def database(path, table):
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as conn:
            count = conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
            return [count, sha256("\n".join(conn.iterdump()).encode()).hexdigest()]

    return {
        "ledger": database(paths.ledger, "operations"),
        "history": database(paths.history, "history_runs"),
        "files": {p.name: p.read_text() for p in source.iterdir()},
        "target": sorted(p.name for p in target.iterdir()),
    }


def run():
    folder, scenario, side = sys.argv[1:]
    root = Path(folder)
    paths = AppPaths.from_root(root / "app")
    source, target = root / "source", root / "target"
    if scenario not in ("read", "append"):
        source.mkdir()
        target.mkdir()
        (source / "one.txt").write_text("review me")
    with closing(paths.acquire_lease()) as lease, NamiSyncService(paths.ledger, paths.history) as service:
        registry = TaskRegistry(service)
        deadline = monotonic() + 5
        while True:
            try:
                publish = service.prepare_recovery(paths.recovery, _fail, registry.bind_recovery_order)
                break
            except DatabaseInUse:
                if monotonic() > deadline:
                    raise
                sleep(0.02)
        if scenario not in ("read", "append"):
            service.initialize_database_contracts()
        publish()
        lease.bind_databases()
        assert service.adopt_database_contracts().state == "ready"
        registry.save_release = service.save_task_release
        store = service._recovery.store

        def rail():
            return [asdict(task) for task in store.read()]

        if scenario in ("read", "append"):
            assert not service._dispatcher.list()
            assert registry.recovery_order() == tuple(task.task_id for task in store.read())
            if scenario == "append":
                draft = registry.create_task_shell("4" * 32)
                new = _start(registry, source=str(source), target=str(target))
                _wait_terminal_snapshot(registry, new.task_id, new.session_id)
                _release_terminal(registry, new.task_id, new.session_id)
                assert registry.recovery_order()[-2:] == (draft.task_id, new.task_id)
                assert store.read()[-1].task_id == new.task_id
            print(json.dumps([rail(), _snapshot(paths, source, target)]))
            return

        if scenario in ("refresh", "check", "release"):
            shell = registry.create_task_shell("5" * 32)
            old = registry.start_setup_inventory(
                shell.task_id, LocationCandidate.literal(str(source)),
                command_id="6" * 32, wire_intent=("scan",),
            )
        elif scenario != "admit":
            old = _start(registry, source=str(source), target=str(target))
        if scenario != "admit":
            _wait_terminal_snapshot(registry, old.task_id, old.session_id)
            if scenario != "release":
                _release_terminal(registry, old.task_id, old.session_id)

        before = rail()
        commits = 0

        def stop(conn):
            nonlocal commits
            commits += 1
            if scenario == "cleanup" and commits == 1:
                conn.commit()
                return
            if side == "after":
                conn.commit()
            print(json.dumps([before, _snapshot(paths, source, target)]), flush=True)
            sys.stdin.read()

        store._commit = stop
        if scenario == "admit":
            _start(registry, source=str(source), target=str(target))
        elif scenario == "close":
            registry.request_task_close(old.task_id, old.session_id)
        elif scenario == "release":
            _release_terminal(registry, old.task_id, old.session_id)
        elif scenario in ("replace", "cleanup"):
            registry.start_replacement(
                old.task_id, old.session_id, None, None, accept_loss=True,
                command_id="7" * 32, wire_intent=("retry",),
            )
        elif scenario == "execute":
            registry.start_execution(
                old.task_id, request_id=old.request_id, expected_revision=0,
                destructive_acknowledged=False, command_id="8" * 32, wire_intent=("execute",),
            )
        else:
            view = registry.open_inventory_view(old.task_id)
            if scenario == "refresh":
                registry.refresh_inventory(
                    old.task_id, old.request_id, expected_revision=view["view_revision"],
                    node_id=None, command_id="9" * 32, wire_intent=("refresh",),
                )
            else:
                view = registry.set_inventory_selection(
                    old.task_id, old.request_id, expected_revision=view["view_revision"],
                    node_id=None, selected=True,
                )
                registry.start_inventory_integrity(
                    old.task_id, old.request_id, expected_revision=view["view_revision"],
                    mode="baseline", accept_current_evidence=False,
                    command_id="a" * 32, wire_intent=("check",),
                )
        raise AssertionError("the requested commit was never reached")
