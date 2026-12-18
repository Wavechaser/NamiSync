"""Copies of the saved v5 ledger / v9 History database pair for tests that open them.

SQLite never opens the tracked files under ``tests/assets/v5_pair/``: every
helper copies the files, with their ``-wal`` and ``-shm``, into the test's
directory first, because the product left committed ledger rows in the
``-wal``. The pair was made by ``tools/fixtures/v5_pair.py`` at ledger schema 5
and History schema 9; ``PROVENANCE.json`` records how.
"""

from __future__ import annotations

import json
from pathlib import Path
import shutil


V5_FIXTURE = Path(__file__).parent / "assets" / "v5_pair"
V5_PROVENANCE = json.loads((V5_FIXTURE / "PROVENANCE.json").read_text(encoding="utf-8"))
V5_LIVE_FILES = (
    "ledger.db", "ledger.db-wal", "ledger.db-shm",
    "history.db", "history.db-wal", "history.db-shm",
)
V5_BACKUPS = tuple(
    sorted(name for name in V5_PROVENANCE["files"] if ".backup-" in name)
)


def copy_v5_pair(directory: Path, *, backups: bool = False) -> tuple[Path, Path]:
    """Copy the live pair (and optionally every backup) into ``directory``.

    Returns the ledger and History main files.
    """

    directory.mkdir(parents=True, exist_ok=True)
    for name in (*V5_LIVE_FILES, *(V5_BACKUPS if backups else ())):
        shutil.copyfile(V5_FIXTURE / name, directory / name)
    return directory / "ledger.db", directory / "history.db"
