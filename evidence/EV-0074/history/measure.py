"""Run with the project venv in a scratch folder beside A/ and B/."""
from contextlib import closing
from datetime import timedelta
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import sqlite3
import subprocess
import sys
from time import perf_counter_ns

here = Path(__file__).resolve().parent
label = sys.argv[1] if len(sys.argv) > 1 else "A"
tree = here / label[0]
sys.path.insert(0, str(tree))
from tools.performance import history as h
from namisync.db import history as db
from namisync.db.claims import acquire_database_claim
from namisync.db.connections import connect_history_reader
from namisync.db.contracts import DatabaseConnectionOwner
from namisync.db.prune import review_history_prune, commit_history_prune

path = here / "mixed.db"
assert __debug__ and Path(db.__file__).is_relative_to(tree)

def digest(source):
    return sha256(Path(source).read_bytes().replace(b"\r\n", b"\n")).hexdigest()

def seed():
    assert not path.exists()
    with db.HistoryStore(path, clock=h._Clock(), window_policy=db.HistoryWindowPolicy(max_event_bytes=2048)) as store:
        for i, name in enumerate(("pruned", "degraded", "paused"), 101):
            record = h.SessionRecord(h.SessionId(f"{i:032x}"), "sync", h.SessionState.PENDING,
                                     (), b"test", True, i, h.NOW)
            context = db.HistoryContext(name, "host", family_id="task-"+"a"*32)
            with closing(store.observer(record, context)) as observer:
                item = h.ItemOutcome("1"*32, "copy", "real.bin", h.Outcome.SUCCEEDED)
                events = [item, item]
                if name != "pruned":
                    events.append(h.ItemOutcome("2"*32, "copy", "z"*4096, h.Outcome.SUCCEEDED))
                if name == "paused":
                    events.append(h.StateChanged(h.SessionState.PAUSED))
                for n, body in enumerate(events, 1):
                    observer.on_event(h.Envelope(record.session_id, n, h.NOW, h.CORE_EVENT_SCHEMA_VERSION, body))
                if name != "paused":
                    observer.finalize(h.OperationResult(h.SessionState.COMPLETED))
    cut = h.NOW + timedelta(days=1)
    with closing(connect_history_reader(path)) as conn:
        review = review_history_prune(conn, cut, cut)
    with closing(DatabaseConnectionOwner(path, history=True)) as owner:
        with acquire_database_claim(path, exclusive=True) as claim:
            commit_history_prune(path, database=owner, claim=claim, cutoff_a=cut, cutoff_b=cut, token=review.token)
    h._record_fixture(path, h._Fixture("mixed", 10, 50000, 25000, 256, 40))

def measure():
    results = dict(label=label, pid=os.getpid(), source=digest(db.__file__))
    with db.HistoryRepository(path) as repo:
        reads = {"page":lambda: repo.list_summary_page(13),
                 "detail":lambda: repo.get_summary("benchmark-run-00")}
        expected = {k: read() for k, read in reads.items()}
        for key, read in reads.items():
            start = perf_counter_ns()
            actual = read()
            elapsed = perf_counter_ns() - start
            assert actual == expected[key]
            results[key+"_ns"] = elapsed
        for key, read in reads.items():
            steps = 0
            def progress():
                nonlocal steps
                steps += 1
                return 0
            repo._connection.set_progress_handler(progress, 1)
            actual = read()
            repo._connection.set_progress_handler(None, 0)
            assert actual == expected[key]
            results[key+"_steps"] = steps
        page = expected["page"].summaries
        assert len(page)==13 and expected["detail"].item_count==25000
        details = {s.run_token: repo.get_summary(s.run_token) for s in page}
        assert details["pruned"].prune_stage == 2 and details["pruned"].removed_item_count == 1
        assert details["degraded"].audit == "degraded" and details["paused"].current_state == "paused"
        assert details["degraded"].earlier_related_run == "pruned" and details["degraded"].later_related_run == "paused"
        assert details["paused"].duplicate_item_count == details["paused"].rejected_event_count == 1
        pages = [repo.list_summary_page(4)]
        while pages[-1].next_cursor:
            pages.append(repo.list_summary_page(4, after=pages[-1].next_cursor))
        assert tuple(s for p in pages for s in p.summaries) == page
        results["output"] = sha256(repr((expected, details, pages)).encode()).hexdigest()
    return results

if len(sys.argv) > 1:
    print(json.dumps(measure()))
else:
    seed()
    rows = [json.loads(subprocess.check_output([sys.executable, "-B", __file__, tag]))
            for tag in ("A1","B1","B2","A2","A3","B3")]
    report = dict(base="760375a7", driver=digest(__file__), python=sys.version,
                  sqlite=sqlite3.sqlite_version, platform=platform.platform(),
                  fixture=sha256(path.read_bytes()).hexdigest(), runs=rows)
    (here / "mixed.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
