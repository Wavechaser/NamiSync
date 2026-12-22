"""The saved ledger v5 / History v9 pair is intact and carries what it was made to hold.

`tests/assets/v5_pair/` holds files written by this product's own CLI at ledger
schema 5 and History schema 9, before any later schema change;
`tools/fixtures/v5_pair.py` is the method and `PROVENANCE.json` the record. The
product left committed ledger rows in the `-wal`, so the fixture is each
database with its `-wal` and `-shm`, plus the maintenance backups. Tests read
the tracked files only to copy them and open the copies.
"""

from __future__ import annotations

import hashlib
import io
from contextlib import closing
import json
from pathlib import Path
import sqlite3

import pytest

from _v5_fixture import (
    V5_BACKUPS,
    V5_FIXTURE,
    V5_LIVE_FILES,
    V5_PROVENANCE,
    copy_v5_pair,
)
from namisync.db import schema as schema_module
from namisync.interfaces.cli import main
from namisync.workflows import database_pair


# SHA-256 of ledger v5's and History v9's complete schema topology, serialized
# as the released-pair check does. The frozen statements are derived from the
# current ones, so a change to an existing object without a version step, or a
# step without its addition recorded, fails here.
LEDGER_V5_TOPOLOGY = (
    "f8e829df9f497b1bae8762cc82c28d55c613165d44a1aff5aaff43d7fe7c52b5", 32,
)
HISTORY_V9_TOPOLOGY = (
    "2f7a258703a45555adf7da046dadaa31f043764459b5b5d034be5b3b9b076cee", 23,
)
V5_METADATA = {
    "role": "ledger",
    "schema_version": "5",
    "format.event": "5",
    "format.evidence": "2",
    "format.identity": "1",
    "format.numeric": "1",
    "format.path-key": "2",
    "format.preimage": "1",
    "format.recording": "1",
}


def _open(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)


def test_fixture_holds_exactly_the_recorded_files() -> None:
    assert sorted(path.name for path in V5_FIXTURE.iterdir()) == sorted(
        [*V5_PROVENANCE["files"], "PROVENANCE.json"]
    )
    assert set(V5_LIVE_FILES) <= set(V5_PROVENANCE["files"])
    assert len(V5_BACKUPS) == 5 and all(
        name.startswith(("ledger.db.backup-", "history.db.backup-")) for name in V5_BACKUPS
    )
    assert not [name for name in V5_PROVENANCE["files"] if name.endswith("-journal")]
    assert V5_PROVENANCE["product_tree_clean"] is True
    assert all(step["exit"] == step["expected"] == 0 for step in V5_PROVENANCE["steps"])


def test_copied_bytes_match_the_recorded_hashes(tmp_path: Path) -> None:
    copy_v5_pair(tmp_path, backups=True)
    for name, identity in V5_PROVENANCE["files"].items():
        data = (tmp_path / name).read_bytes()
        assert len(data) == identity["size"], name
        assert hashlib.sha256(data).hexdigest() == identity["sha256"], name


def test_pair_classifies_as_two_older_databases(tmp_path: Path) -> None:
    ledger, history = copy_v5_pair(tmp_path)
    before = {path.name: path.read_bytes() for path in tmp_path.iterdir()}
    contract = database_pair.classify_database_pair(ledger, history)
    assert (contract.state, contract.reason) == (
        database_pair.DatabasePairState.MIGRATION_REQUIRED, "pair-older",
    )
    stdout = io.StringIO()
    main(
        ["check", "--json", "--database", str(ledger), "--history-database", str(history)],
        stdin=io.StringIO(), stdout=stdout, stderr=io.StringIO(),
    )
    result = json.loads(stdout.getvalue())
    assert [(entry["role"], entry["state"]) for entry in result["checks"]] == [
        ("ledger", "older"), ("history", "older"),
    ]
    assert {
        path.name: path.read_bytes() for path in tmp_path.iterdir()
        if not path.name.endswith(".claim")
    } == before


def test_ledger_holds_correspondence_and_a_backup_cut_row(tmp_path: Path) -> None:
    ledger, _history = copy_v5_pair(tmp_path)
    with closing(_open(ledger)) as connection:
        metadata = dict(connection.execute("SELECT key, value FROM schema_metadata"))
        assert {key: metadata[key] for key in V5_METADATA} == V5_METADATA
        assert connection.execute("SELECT COUNT(*) FROM mapping_correspondence").fetchone()[0] > 0
        cuts = connection.execute(
            "SELECT instance_id FROM ledger_lineage WHERE kind = 'backup-cut'"
        ).fetchall()
    assert len(cuts) == 1
    assert cuts[0][0] != metadata["instance_id"]


def test_history_runs_are_stamped_under_two_ledger_instances(tmp_path: Path) -> None:
    ledger, history = copy_v5_pair(tmp_path)
    with closing(_open(ledger)) as connection:
        current = connection.execute(
            "SELECT value FROM schema_metadata WHERE key = 'instance_id'"
        ).fetchone()[0]
        (cut,) = connection.execute(
            "SELECT instance_id FROM ledger_lineage WHERE kind = 'backup-cut'"
        ).fetchone()
    with closing(_open(history)) as connection:
        stamped = {
            instance: count
            for instance, count in connection.execute(
                "SELECT ledger_instance_id, COUNT(*) FROM history_runs GROUP BY 1"
            )
        }
    assert set(stamped) == {current, cut} and len(stamped) == 2


def _topology(statements: tuple[str, ...]) -> tuple[str, int]:
    connection = sqlite3.connect(":memory:")
    try:
        connection.executescript(
            "BEGIN;\n" + ";\n".join(statements) + ";\nCOMMIT;\n"
        )
        topology = schema_module._without_statistics(
            schema_module._schema_topology(connection)
        )
    finally:
        connection.close()
    return schema_module._topology_digest(topology), len(topology)


def test_frozen_pins_are_the_ones_the_fixture_was_made_under() -> None:
    # The product's pins for ledger v5 and History v9 are these literals, and
    # the statements derived for them still build exactly those topologies.
    ledger_digest, ledger_rows = schema_module._FROZEN_VERSIONS[("ledger", 5)]
    history_digest, history_rows = schema_module._FROZEN_VERSIONS[("history", 9)]
    assert ledger_digest == LEDGER_V5_TOPOLOGY[0]
    assert dict(ledger_rows) == V5_METADATA
    assert history_digest == HISTORY_V9_TOPOLOGY[0]
    assert _topology(schema_module._frozen_statements(False, 5)) == LEDGER_V5_TOPOLOGY
    assert _topology(schema_module._frozen_statements(True, 9)) == HISTORY_V9_TOPOLOGY
    assert dict(history_rows) == {
        "role": "history", "schema_version": "9", "format.event": "5",
        "format.numeric": "1", "format.preimage": "1", "format.recording": "1",
    }
    assert _topology(schema_module._schema_statements(True)) == (
        "c8cc4eae3811f1f937e3b20eb93795e6f7c411e112406152c6aa46ff50f70845", 33,
    )


def test_saved_files_carry_those_topologies(tmp_path: Path) -> None:
    ledger, history = copy_v5_pair(tmp_path)
    for path, expected in ((ledger, LEDGER_V5_TOPOLOGY), (history, HISTORY_V9_TOPOLOGY)):
        with closing(_open(path)) as connection:
            topology = schema_module._without_statistics(
                schema_module._schema_topology(connection)
            )
        assert (schema_module._topology_digest(topology), len(topology)) == expected
