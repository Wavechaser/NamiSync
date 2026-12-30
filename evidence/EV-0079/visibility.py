"""Run from a repository root with its own sources and fixtures."""
from collections import Counter
from contextlib import closing
from io import StringIO
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
from types import SimpleNamespace
from uuid import uuid4

root = Path.cwd()
sys.path[:0] = [str(root), str(root / "tests"), str(root / "tests/interfaces/web")]
from namisync.db.contracts import DatabaseConnectionOwner
from namisync.interfaces import cli
from namisync.interfaces.service import NamiSyncService
from namisync.interfaces.web.bridge import AdmissionGranted, BridgeDispatcher
from namisync.interfaces.web.commands import production_command_specs
from namisync.interfaces.web.drain import TaskRegistry
from namisync.interfaces.web.readiness import CommandPhase, ReadinessContext
from namisync.interfaces.web.slots import FolderSlotTable
from tests.interfaces.web._drain_fixtures import _release_terminal, _wait_terminal, _wait_terminal_snapshot

print(json.dumps({"source": str(Path(cli.__file__).resolve()), "python": sys.executable}))
for module in tuple(sys.modules.values()):
    if getattr(module, "__name__", "").startswith("namisync.") and getattr(module, "__file__", None):
        assert Path(module.__file__).resolve().is_relative_to(root / "namisync")

def call(command, **payload):
    reply = bridge.dispatch(json.dumps(dict(schema_version=1, request_id=uuid4().hex,
                                            command=command, payload=payload)))
    assert reply["ok"], reply
    return reply["result"]

def trace(statement):
    if statement in ("BEGIN IMMEDIATE", "COMMIT", "ROLLBACK"):
        counts[statement] += 1
    elif statement.lstrip().startswith("UPDATE inventory SET acknowledged_at"):
        if counts["last_update_transaction"] != counts["BEGIN IMMEDIATE"]:
            counts["write_transactions"] += 1
            counts["last_update_transaction"] = counts["BEGIN IMMEDIATE"]
        counts["updates"] += 1

original = DatabaseConnectionOwner.open_writer
def traced(self, *args, **kwargs):
    connection = original(self, *args, **kwargs)
    if not self.history:
        counts["opens"] += 1
        connection.set_trace_callback(trace)
    return connection

with tempfile.TemporaryDirectory(dir=root / "build") as directory:
    base = Path(directory)
    os.environ["LOCALAPPDATA"] = str(base / "appdata")
    folder = base / "source"
    folder.mkdir()
    files = [folder / f"file-{n:03}.txt" for n in range(100)]
    for path in files:
        path.write_bytes(b"x")
    ledger, history = base / "ledger.db", base / "history.db"
    with NamiSyncService(ledger, history) as service:
        assert service.initialize_database_contracts().state == "ready"
        assert service.adopt_database_contracts().state == "ready"
        scan = service.start_inventory(root_path=str(folder))
        service.observe(scan.session_id, lambda _update: None)
        assert service.wait(scan.session_id).state == "completed"
        service.close_session(scan.session_id)
        for path in files:
            path.unlink()
        registry = TaskRegistry(service)
        bridge = BridgeDispatcher(document=SimpleNamespace(require_trusted=lambda: None),
            commands=production_command_specs(picker=lambda: None, slots=FolderSlotTable(),
                service=service, registry=registry, cosmetics=object(),
                shell_ready=lambda _generation: None, readiness_echo=lambda *_: False),
            admit=lambda _name: AdmissionGranted(ReadinessContext(CommandPhase.OPEN, 7)))
        task = call("create_task", command_id=uuid4().hex)["task_id"]
        choice = call("admit_location", purpose="inventory", candidate={
            "kind":"literal_path", "path":str(folder), "selected_mount":None})
        start = call("start_inventory", task_id=task, command_id=uuid4().hex, root_id=choice["choice_id"])
        sid = start["session_id"]
        _wait_terminal(service._dispatcher, sid)
        _wait_terminal_snapshot(registry, task, sid)
        _release_terminal(registry, task, sid)
        DatabaseConnectionOwner.open_writer = traced
        for route in ("desktop", "cli"):
            for action in ("acknowledge", "restore"):
                if route == "desktop":
                    view = call("open_inventory_view", task_id=task)
                counts = Counter()
                if route == "desktop":
                    result = call(action + "_inventory", task_id=task, request_id=view["request_id"],
                        expected_revision=view["view_revision"], node_id=None, command_id=uuid4().hex)
                else:
                    out, err = StringIO(), StringIO()
                    code = cli.main(["missing", action, "--all", "--location-id", "1", "--json",
                        "--database", str(ledger), "--history-database", str(history)],
                        stdin=StringIO(), stdout=out, stderr=err)
                    assert code == 0, (out.getvalue(), err.getvalue())
                    result = json.loads(out.getvalue())["visibility"]
                with closing(sqlite3.connect(ledger)) as db:
                    rows = db.execute("SELECT rel_path, acknowledged_at FROM inventory WHERE presence='missing' ORDER BY rel_path").fetchall()
                    receipts = db.execute("SELECT count(*) FROM recording_commands WHERE command_kind='inventory-visibility'").fetchone()[0]
                assert [r[0] for r in rows] == [p.name for p in files]
                assert all((r[1] is not None) == (action == "acknowledge") for r in rows)
                assert result["applied"] == counts["updates"] == 100, (result, counts)
                print(json.dumps(dict(route=route, action=action, applied=result["applied"],
                                      cumulative_receipts=receipts, **counts)))
