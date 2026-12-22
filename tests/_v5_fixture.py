"""Copies of the saved v5 ledger / v9 History database pair for tests that open them.

SQLite never opens the tracked files under ``tests/assets/v5_pair/``: every
helper copies the files, with their ``-wal`` and ``-shm``, into the test's
directory first, because the product left committed ledger rows in the
``-wal``. The pair was made by ``tools/fixtures/v5_pair.py`` at ledger schema 5
and History schema 9; ``PROVENANCE.json`` records how.
"""

from __future__ import annotations

from contextlib import closing
import json
from pathlib import Path
import shutil
import sqlite3


V5_FIXTURE = Path(__file__).parent / "assets" / "v5_pair"
V5_PROVENANCE = json.loads((V5_FIXTURE / "PROVENANCE.json").read_text(encoding="utf-8"))
V5_LIVE_FILES = (
    "ledger.db", "ledger.db-wal", "ledger.db-shm",
    "history.db", "history.db-wal", "history.db-shm",
)
V5_BACKUPS = tuple(
    sorted(name for name in V5_PROVENANCE["files"] if ".backup-" in name)
)


def v5_rows(main: Path, scratch: Path, *, history: bool) -> dict[str, list[tuple]]:
    """Every v5 (or v9) column of every saved table, with each value's type.

    Columns come from the saved pair's own catalog, never from the product's
    statements, and each value is paired with its ``typeof()``, so equality
    before and after a step proves every row, id and value was kept.
    ``schema_metadata`` is excluded: a step rewrites it. ``scratch`` must not
    exist yet.
    """

    name = "history.db" if history else "ledger.db"
    catalog = scratch / "catalog"
    catalog.mkdir(parents=True)
    for suffix in ("", "-wal"):
        shutil.copyfile(V5_FIXTURE / f"{name}{suffix}", catalog / f"{name}{suffix}")
    with closing(sqlite3.connect((catalog / name).as_uri() + "?mode=ro", uri=True)) as connection:
        columns_by_table = {
            table: tuple(row[1] for row in connection.execute(f"PRAGMA table_xinfo({table})"))
            for (table,) in connection.execute(
                "SELECT name FROM sqlite_schema WHERE type = 'table' "
                "AND name NOT LIKE 'sqlite_%' AND name <> 'schema_metadata' ORDER BY name"
            ).fetchall()
        }
    copy = scratch / main.name
    for suffix in ("", "-wal"):
        if Path(f"{main}{suffix}").exists():
            shutil.copyfile(f"{main}{suffix}", f"{copy}{suffix}")
    with closing(sqlite3.connect(copy.as_uri() + "?mode=ro", uri=True)) as connection:
        return {
            table: connection.execute(
                "SELECT "
                + ", ".join(f"{column}, typeof({column})" for column in columns)
                + f" FROM {table} ORDER BY "
                + ", ".join(str(2 * index + 1) for index in range(len(columns)))
            ).fetchall()
            for table, columns in columns_by_table.items()
        }


def copy_v5_pair(directory: Path, *, backups: bool = False) -> tuple[Path, Path]:
    """Copy the live pair (and optionally every backup) into ``directory``.

    Returns the ledger and History main files.
    """

    directory.mkdir(parents=True, exist_ok=True)
    for name in (*V5_LIVE_FILES, *(V5_BACKUPS if backups else ())):
        shutil.copyfile(V5_FIXTURE / name, directory / name)
    return directory / "ledger.db", directory / "history.db"


def copy_v5_with_current_history(directory: Path, *, backups: bool = False) -> tuple[Path, Path]:
    """Keep tests of a ledger-only upgrade beside a current, populated History."""

    from namisync.db.claims import acquire_database_claim
    from namisync.db.migration import migrate_database

    ledger, history = copy_v5_pair(directory, backups=backups)
    with acquire_database_claim(history, exclusive=True) as claim:
        result = migrate_database(history, history=True, claim=claim)
    result.backup.unlink()
    return ledger, history
