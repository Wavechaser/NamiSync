"""Cross-process maintenance claims held beside each database main file."""

from __future__ import annotations

from contextlib import contextmanager
import ctypes
from ctypes import wintypes
from dataclasses import dataclass
import io
import msvcrt
import os
from pathlib import Path
from typing import Iterator

from namisync.core.pathing import to_extended_length_path

from .connections import SQLITE_SIDECAR_SUFFIXES, validate_database_path
from .schema import DatabaseAdmissionError


CLAIM_SUFFIX = ".claim"
# Every file the database layer creates beside a main at a fixed name: the
# claim and SQLite's sidecars. Backup, creation, restore and migration
# temporaries carry a random token and are created exclusively.
DATABASE_FILE_SUFFIXES = (CLAIM_SUFFIX, *SQLITE_SIDECAR_SUFFIXES)
_LOCKFILE_FAIL_IMMEDIATELY = 0x1
_LOCKFILE_EXCLUSIVE_LOCK = 0x2
_ERROR_LOCK_VIOLATION = 33
_GENERIC_READ_WRITE = 0xC0000000
_FILE_ADD_FILE = 0x2
_FILE_SHARE_READ_WRITE_DELETE = 0x7
_OPEN_EXISTING = 3
_FILE_FLAG_BACKUP_SEMANTICS = 0x02000000
_INVALID_HANDLE_VALUE = wintypes.HANDLE(-1).value


class DatabaseClaimRefused(DatabaseAdmissionError):
    """A database claim was refused without waiting."""

    def __init__(self, message: str, path: Path) -> None:
        super().__init__(message)
        self.path = path


class DatabaseMaintenanceActive(DatabaseClaimRefused):
    """A writer was refused because maintenance holds the database exclusively."""


class DatabaseInUse(DatabaseClaimRefused):
    """Maintenance was refused because another claim on the database is held."""


class _Overlapped(ctypes.Structure):
    _fields_ = [
        ("Internal", ctypes.c_size_t),
        ("InternalHigh", ctypes.c_size_t),
        ("Offset", wintypes.DWORD),
        ("OffsetHigh", wintypes.DWORD),
        ("hEvent", wintypes.HANDLE),
    ]


_kernel32: ctypes.WinDLL | None = None


def _bindings() -> ctypes.WinDLL:
    global _kernel32
    if _kernel32 is None:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.LockFileEx.argtypes = [
            wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD,
            wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(_Overlapped),
        ]
        kernel32.LockFileEx.restype = wintypes.BOOL
        kernel32.UnlockFileEx.argtypes = [
            wintypes.HANDLE, wintypes.DWORD,
            wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(_Overlapped),
        ]
        kernel32.UnlockFileEx.restype = wintypes.BOOL
        kernel32.CreateFileW.argtypes = [
            wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
            wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
        ]
        kernel32.CreateFileW.restype = wintypes.HANDLE
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL
        _kernel32 = kernel32
    return _kernel32


def claim_path(main: str | Path) -> Path:
    """Return the lock file beside the resolved database main file.

    Resolution is the one database callers already apply, so every spelling of
    a main path that resolves alike shares one claim.
    """

    return Path(f"{validate_database_path(main)}{CLAIM_SUFFIX}")


def require_exclusive_claim(claim: DatabaseClaim, resolved: Path, message: str) -> None:
    """Raise ValueError(message) unless claim is the held exclusive claim for resolved."""

    if not claim.held or not claim.exclusive or claim.path != claim_path(resolved):
        raise ValueError(message)


class DatabaseClaim:
    """One held claim; releasing it unlocks and closes its own handle."""

    def __init__(self, path: Path, exclusive: bool, file: io.FileIO) -> None:
        self.path = path
        self.exclusive = exclusive
        self._file: io.FileIO | None = file

    @property
    def held(self) -> bool:
        return self._file is not None

    def release(self) -> None:
        file, self._file = self._file, None
        if file is None:
            return
        try:
            if not _bindings().UnlockFileEx(
                msvcrt.get_osfhandle(file.fileno()), 0, 1, 0, ctypes.byref(_Overlapped()),
            ):
                raise ctypes.WinError(ctypes.get_last_error())
        finally:
            # Closing the handle drops the lock even if the explicit unlock failed.
            file.close()

    def __enter__(self) -> DatabaseClaim:
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        self.release()


def acquire_database_claim(main: str | Path, *, exclusive: bool) -> DatabaseClaim:
    """Take a shared or exclusive claim without waiting, or refuse with a typed error."""

    return _acquire(main, exclusive=exclusive, create=True)


def acquire_existing_shared_claim(main: str | Path) -> DatabaseClaim | None:
    """Take a shared claim on a claim file that already exists, creating nothing.

    None when there is no claim file: every holder creates it first and it is
    never removed, so nobody holds a claim. Refuses like any shared claim
    while another holder has the database exclusively.
    """

    try:
        return _acquire(main, exclusive=False, create=False)
    except FileNotFoundError:
        return None


def _acquire(main: str | Path, *, exclusive: bool, create: bool) -> DatabaseClaim:
    main_path = validate_database_path(main)
    path = claim_path(main_path)
    # Python's own open is visible to audit hooks and, under PEP 446, already
    # non-inheritable (O_NOINHERIT only states it); the lock lives on this handle.
    descriptor = os.open(
        to_extended_length_path(str(path)),
        os.O_RDWR | (os.O_CREAT if create else 0) | os.O_BINARY | os.O_NOINHERIT,
        0o666,
    )
    try:
        file = os.fdopen(descriptor, "r+b", buffering=0)
    except BaseException:
        os.close(descriptor)
        raise
    try:
        flags = _LOCKFILE_FAIL_IMMEDIATELY | (_LOCKFILE_EXCLUSIVE_LOCK if exclusive else 0)
        if not _bindings().LockFileEx(
            msvcrt.get_osfhandle(file.fileno()), flags, 0, 1, 0, ctypes.byref(_Overlapped()),
        ):
            error = ctypes.get_last_error()
            if error != _ERROR_LOCK_VIOLATION:
                raise ctypes.WinError(error)
            if exclusive:
                raise DatabaseInUse(
                    f"Database {main_path} is in use by NamiSync work in this or "
                    "another process. Wait for running tasks to finish, close other "
                    "NamiSync windows and commands, then retry.",
                    main_path,
                )
            raise DatabaseMaintenanceActive(
                f"Database maintenance is in progress on {main_path}. New work is "
                "refused, not queued; wait for maintenance to finish, then start "
                "this again.",
                main_path,
            )
    except BaseException:
        file.close()
        raise
    return DatabaseClaim(path, exclusive, file)


def require_database_writable(main: str | Path) -> None:
    """Raise ``OSError`` if a writer of an existing main would be denied; write nothing.

    SQLite opens a read-only main without complaint and fails at its first
    write, so this asks Windows for the access a writer needs: read and write
    on the main and on whichever of its claim, ``-wal`` and ``-shm`` exist,
    and, when one does not, adding a file to the folder. Each handle opens
    only what exists and is closed unused. The error's ``filename`` is the
    file or folder denied. It cannot see a full disk or a lock another
    program takes through SQLite; reading or writing the database finds those.
    """

    main = validate_database_path(main)
    _require_access(main, _GENERIC_READ_WRITE, 0)
    absent = False
    for suffix in (CLAIM_SUFFIX, "-wal", "-shm"):
        try:
            _require_access(Path(f"{main}{suffix}"), _GENERIC_READ_WRITE, 0)
        except FileNotFoundError:
            absent = True
    if absent:
        _require_access(main.parent, _FILE_ADD_FILE, _FILE_FLAG_BACKUP_SEMANTICS)


def _require_access(path: Path, access: int, flags: int) -> None:
    handle = _bindings().CreateFileW(
        to_extended_length_path(str(path)), access, _FILE_SHARE_READ_WRITE_DELETE,
        None, _OPEN_EXISTING, flags, None,
    )
    if handle == _INVALID_HANDLE_VALUE:
        error = ctypes.WinError(ctypes.get_last_error())
        error.filename = str(path)
        raise error
    if not _bindings().CloseHandle(handle):
        raise ctypes.WinError(ctypes.get_last_error())


@dataclass(frozen=True, slots=True)
class MaintenanceClaims:
    """Both exclusive claims of a pair, held for one maintenance session."""

    ledger: DatabaseClaim
    history: DatabaseClaim


@contextmanager
def hold_maintenance_claims(
    ledger: str | Path, history: str | Path,
) -> Iterator[MaintenanceClaims]:
    """Hold both databases of a pair exclusively, ledger first, or refuse."""

    ledger_claim = acquire_database_claim(ledger, exclusive=True)
    try:
        history_claim = acquire_database_claim(history, exclusive=True)
    except BaseException:
        ledger_claim.release()
        raise
    try:
        yield MaintenanceClaims(ledger_claim, history_claim)
    finally:
        try:
            history_claim.release()
        finally:
            ledger_claim.release()
