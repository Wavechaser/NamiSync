"""Copies of the saved History v10 for tests that open it.

SQLite never opens the tracked files under ``tests/assets/history_v10/``: the
helper copies the files, with their ``-wal`` and ``-shm``, into the test's
directory first. The History and its two maintenance backups were made by
``tools/fixtures/history_v10.py``; ``PROVENANCE.json`` records how.
"""

from __future__ import annotations

import json
from pathlib import Path
import shutil


HISTORY_V10_FIXTURE = Path(__file__).parent / "assets" / "history_v10"
HISTORY_V10_PROVENANCE = json.loads(
    (HISTORY_V10_FIXTURE / "PROVENANCE.json").read_text(encoding="utf-8")
)
HISTORY_V10_BACKUPS = tuple(
    sorted(name for name in HISTORY_V10_PROVENANCE["files"] if ".backup-" in name)
)


def copy_history_v10(directory: Path) -> Path:
    """Copy every saved file into ``directory``; return the live History main."""

    directory.mkdir(parents=True)
    for name in HISTORY_V10_PROVENANCE["files"]:
        shutil.copyfile(HISTORY_V10_FIXTURE / name, directory / name)
    return directory / "history.db"
