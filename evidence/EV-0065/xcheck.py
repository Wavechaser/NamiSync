"""One-off: what the pre-B21 (ledger v5) product says of a ledger stepped to v6.

Usage: python xcheck.py make <dir>   (current code: copy v5 pair, step the ledger)
       python xcheck.py read <dir>   (run with the old source first on sys.path)
"""

import hashlib
import io
import json
import sys
from pathlib import Path


def files(directory: Path) -> dict[str, str]:
    return {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(directory.iterdir()) if p.is_file()
    }


mode, directory = sys.argv[1], Path(sys.argv[2]).resolve()
if mode == "make":
    sys.path.insert(0, r"F:\GitHubRepositories\NamiSync\tests")
    from _v5_fixture import copy_v5_pair
    from namisync.db.claims import acquire_database_claim
    from namisync.db.migration import migrate_database
    ledger, history = copy_v5_pair(directory)
    with acquire_database_claim(ledger, exclusive=True) as claim:
        print(migrate_database(ledger, history=False, claim=claim))
else:
    import namisync
    print("product source:", namisync.__file__)
    from namisync.db.schema import LEDGER_SCHEMA_VERSION
    print("reader ledger version:", LEDGER_SCHEMA_VERSION)
    from namisync.interfaces.cli import main
    from namisync.workflows import database_pair
    ledger, history = directory / "ledger.db", directory / "history.db"
    before = files(directory)
    out, err = io.StringIO(), io.StringIO()
    code = main(["check", "--json", "--database", str(ledger), "--history-database", str(history)],
                stdin=io.StringIO(), stdout=out, stderr=err)
    print("check exit", code)
    print([(c["role"], c["state"]) for c in json.loads(out.getvalue())["checks"]])
    out, err = io.StringIO(), io.StringIO()
    code = main(["check", "--database", str(ledger), "--history-database", str(history)],
                stdin=io.StringIO(), stdout=out, stderr=err)
    print("check text exit", code, repr(out.getvalue()), repr(err.getvalue()))
    contract = database_pair.classify_database_pair(ledger, history)
    print("pair", contract.state, contract.reason)
    root = directory.parent / "root"
    root.mkdir(exist_ok=True)
    out, err = io.StringIO(), io.StringIO()
    code = main(["inventory", str(root), "--database", str(ledger), "--history-database", str(history)],
                stdin=io.StringIO(), stdout=out, stderr=err)
    print("inventory exit", code, repr(err.getvalue()))
    after = files(directory)
    print("files before:", before)
    print("database files unchanged (claim files aside):", {
        k: v for k, v in before.items() if not k.endswith(".claim")
    } == {k: v for k, v in after.items() if not k.endswith(".claim")})
