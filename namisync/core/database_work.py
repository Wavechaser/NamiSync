"""Phases of the database work a start or maintenance call runs, and their reporter."""

from __future__ import annotations

from enum import Enum
from typing import Callable


class DatabaseWorkPhase(Enum):
    """What the database layer is doing now; a role names the database when one does."""

    CHECKING = "checking"
    BACKING_UP = "backing-up"
    CHECKING_BACKUP = "checking-backup"
    UPDATING = "updating"
    CHECKING_UPDATE = "checking-update"
    CREATING = "creating"


# Called with the phase about to start and its role ("ledger" or "history"),
# or None when the phase spans the pair. A reporter observes; it never decides.
DatabaseWorkReporter = Callable[[DatabaseWorkPhase, str | None], None]
