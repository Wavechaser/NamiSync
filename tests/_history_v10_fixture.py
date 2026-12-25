"""Copies of the saved History v10 and v11 for tests that open them.

SQLite never opens the tracked files under ``tests/assets/``: the
helper copies the files, with their ``-wal`` and ``-shm``, into the test's
directory first. The History and its two maintenance backups were made by
``tools/fixtures/history_v10.py``; ``PROVENANCE.json`` records how.
"""

from __future__ import annotations

import json
from pathlib import Path
import shutil


FIXTURES = {version: Path(__file__).parent / "assets" / f"history_v{version}" for version in (10, 11)}
PROVENANCE = {
    version: json.loads((folder / "PROVENANCE.json").read_text(encoding="utf-8"))
    for version, folder in FIXTURES.items()
}
BACKUPS = {
    version: tuple(sorted(name for name in record["files"] if ".backup-" in name))
    for version, record in PROVENANCE.items()
}
HISTORY_V10_BACKUPS = BACKUPS[10]


def copy_history(directory: Path, version: int) -> Path:
    """Copy every saved file into ``directory``; return the live History main."""

    directory.mkdir(parents=True)
    for name in PROVENANCE[version]["files"]:
        shutil.copyfile(FIXTURES[version] / name, directory / name)
    return directory / "history.db"


def copy_history_v10(directory: Path) -> Path:
    return copy_history(directory, 10)
