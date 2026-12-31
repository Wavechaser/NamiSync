"""Per-user Windows registration and root-local completion choices."""

from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
from threading import Lock
from typing import Callable
import winreg


SYNC_VERIFY_STARTED = "sync-verify-started"
KINDS = (
    "sync-execution", "baseline", "verify", "rebaseline",
    "sync-plan", "inventory", "comparison", "storage",
    SYNC_VERIFY_STARTED,
)
ISSUES = ("registration", "selection", "save")
DEFAULT_KINDS = KINDS[:4]
_MAX_BYTES = 1024


def validated_kinds(value: object) -> list[str]:
    if (
        type(value) is not list or len(value) > len(KINDS)
        or any(type(item) is not str or item not in KINDS for item in value)
        or len(set(value)) != len(value)
    ):
        raise ValueError("Invalid notification choices")
    return [kind for kind in KINDS if kind in value]


def _read_selection(path: Path) -> list[str]:
    try:
        with path.open("rb") as stream:
            data = stream.read(_MAX_BYTES + 1)
    except FileNotFoundError:
        return list(DEFAULT_KINDS)
    if len(data) > _MAX_BYTES:
        raise ValueError("Notification choices exceed the size limit")
    return validated_kinds(json.loads(data.decode("utf-8")))


def _save_selection(path: Path, kinds: list[str]) -> None:
    with tempfile.NamedTemporaryFile(
        dir=path.parent, prefix=f".{path.name}.", delete_on_close=False,
    ) as temporary:
        temporary.write(json.dumps(kinds).encode("utf-8"))
        temporary.flush()
        os.fsync(temporary.fileno())
        temporary.close()
        os.replace(temporary.name, path)


def _registered(name: str) -> bool:
    try:
        opened = winreg.OpenKey(winreg.HKEY_CURRENT_USER, name)
    except FileNotFoundError:
        return False
    with opened as key:
        # The whole key must be ours before opting out can remove it.
        if (
            winreg.QueryInfoKey(key)[:2] != (0, 1)
            or winreg.QueryValueEx(key, "DisplayName") != ("NamiSync", winreg.REG_SZ)
        ):
            raise OSError("Conflicting notification registration")
    return True


def _register(name: str) -> None:
    access = winreg.KEY_QUERY_VALUE | winreg.KEY_SET_VALUE
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, name, 0, access) as key:
        if winreg.QueryInfoKey(key)[:2] != (0, 0):
            raise OSError("Conflicting notification registration")
        try:
            winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, "NamiSync")
        except OSError:
            if winreg.QueryInfoKey(key)[:2] == (0, 0):
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, name)
            raise


class NotificationPreferences:
    def __init__(
        self, app_id: str | None, path: Path, changed: Callable[[frozenset[str]], None],
    ) -> None:
        self._key = rf"Software\Classes\AppUserModelId\{app_id}" if app_id else None
        self._path = path
        self._changed = changed
        self._lock = Lock()

    def _state(self) -> tuple[bool, list[str], str | None]:
        if self._key is None:
            return False, list(DEFAULT_KINDS), "registration"
        try:
            enabled = _registered(self._key)
        except OSError:
            return False, list(DEFAULT_KINDS), "registration"
        try:
            return enabled, _read_selection(self._path), None
        except (OSError, ValueError, RecursionError):
            return enabled, list(DEFAULT_KINDS), "selection"

    def read(self) -> dict[str, object]:
        with self._lock:
            return self._publish(*self._state())

    def save(self, patch: dict[str, object]) -> dict[str, object]:
        requested = patch.get("enabled")
        selection = validated_kinds(patch["kinds"]) if "kinds" in patch else None
        if len(patch) != 1 or (selection is None and type(requested) is not bool):
            raise ValueError("Invalid notification change")
        with self._lock:
            if requested is False:
                # Drop queued alerts before waiting on the registry or disk.
                self._changed(frozenset())
            enabled, kinds, issue = self._state()
            if issue == "registration" or (issue == "selection" and requested is True):
                return self._publish(enabled, kinds, issue)
            if requested is enabled or (selection == kinds and issue is None):
                return self._publish(enabled, kinds, issue)
            failed = False
            try:
                if selection is not None:
                    _save_selection(self._path, selection)
                elif requested:
                    _register(self._key)
                else:
                    winreg.DeleteKey(winreg.HKEY_CURRENT_USER, self._key)
            except OSError:
                failed = True
            enabled, kinds, issue = self._state()
            saved = selection == kinds if selection is not None else requested == enabled
            if failed or not saved:
                issue = issue or "save"
            return self._publish(enabled, kinds, issue)

    def _publish(
        self, enabled: bool, kinds: list[str], issue: str | None,
    ) -> dict[str, object]:
        self._changed(frozenset(kinds) if enabled and issue in (None, "save") else frozenset())
        return {"enabled": enabled, "kinds": kinds, "issue": issue}
