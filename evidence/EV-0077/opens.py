import hashlib, json, sqlite3, subprocess, sys, time
from pathlib import Path
here = Path(__file__).resolve().parent
variant = sys.argv[1] if len(sys.argv) > 1 else None
root = here / "base" if variant == "A" else Path.cwd()
sys.path.insert(0, str(root))
from namisync.db import schema
from namisync.db.repositories import LedgerRepository
from namisync.db.history import HistoryRepository
source = root / "namisync/db/schema.py"
assert Path(schema.__file__).resolve() == source
ledger, history = here / "ledger.db", here / "history.db"
if not variant:
    schema.initialize_ledger(ledger)
    schema.initialize_history(history)
    with LedgerRepository(ledger) as repo:
        expected = repo.ledger_instance_id()
    with HistoryRepository(history) as repo:
        assert repo.read_attempts((("probe-token", "probe-session"),)) == ()
    for path in (ledger, history):
        assert all(Path(str(path)+suffix).exists() for suffix in ("-wal", "-shm"))
    def run(v, *args):
        return json.loads(subprocess.check_output([sys.executable, "-B", __file__, v, *args]))
    rows = [run(v) for v in "ABBAAB"]
    counts = [run(v, "count") for v in "AB"]
    print(json.dumps(dict(expected=expected, rows=rows, counts=counts), indent=2))
    sys.exit()

builds = 0
def count(event, args):
    global builds
    if event == "sqlite3.connect" and args[0] == ":memory:":
        builds += 1
if len(sys.argv) > 2:
    sys.addaudithook(count)
row = dict(variant=variant, schema_sha256=hashlib.sha256(source.read_bytes()).hexdigest())
for role in ("ledger", "history"):
    def read():
        if role == "ledger":
            with LedgerRepository(ledger) as repo:
                return repo.ledger_instance_id()
        with HistoryRepository(history) as repo:
            return repo.read_attempts((("probe-token", "probe-session"),))
    before = builds
    start = time.perf_counter_ns()
    first = read()
    cold = time.perf_counter_ns() - start
    after = builds
    start = time.perf_counter_ns()
    repeated = [read() for _ in range(20)]
    block = time.perf_counter_ns() - start
    row[role] = dict(first=first, matched=repeated.count(first))
    if len(sys.argv) > 2:
        row[role].update(cold_builds=after-before, repeat_builds=builds-after)
    else:
        row[role].update(cold_ns=cold, block_ns=block)
print(json.dumps(row))
