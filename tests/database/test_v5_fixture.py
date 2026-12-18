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


# SHA-256 of each current role's complete schema topology, serialized as the
# released-pair check does. A schema change without a version bump, or a bump
# without its new fixture, fails here.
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


def test_pair_classifies_as_current_and_passes_check(tmp_path: Path) -> None:
    ledger, history = copy_v5_pair(tmp_path)
    assert database_pair.classify_database_pair(ledger, history).state is (
        database_pair.DatabasePairState.READY
    )
    stdout = io.StringIO()
    code = main(
        ["check", "--json", "--database", str(ledger), "--history-database", str(history)],
        stdin=io.StringIO(), stdout=stdout, stderr=io.StringIO(),
    )
    result = json.loads(stdout.getvalue())
    assert code == 0
    assert [(entry["role"], entry["state"]) for entry in result["checks"]] == [
        ("ledger", "ok"), ("history", "ok"),
    ]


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


def _topology(history: bool) -> tuple[str, int]:
    connection = sqlite3.connect(":memory:")
    try:
        connection.executescript(schema_module._schema_script(history))
        topology = schema_module._without_statistics(
            schema_module._schema_topology(connection)
        )
    finally:
        connection.close()
    return schema_module._topology_digest(topology), len(topology)


def test_current_topologies_are_the_ones_the_fixture_was_made_under() -> None:
    assert schema_module.LEDGER_SCHEMA_VERSION == 5
    assert schema_module.HISTORY_SCHEMA_VERSION == 9
    assert _topology(history=False) == LEDGER_V5_TOPOLOGY
    assert _topology(history=True) == HISTORY_V9_TOPOLOGY


def test_saved_files_carry_those_topologies(tmp_path: Path) -> None:
    ledger, history = copy_v5_pair(tmp_path)
    for path, expected in ((ledger, LEDGER_V5_TOPOLOGY), (history, HISTORY_V9_TOPOLOGY)):
        with closing(_open(path)) as connection:
            topology = schema_module._without_statistics(
                schema_module._schema_topology(connection)
            )
        assert (schema_module._topology_digest(topology), len(topology)) == expected
