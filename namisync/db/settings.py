"""Schema-versioned semantic defaults stored outside the live databases."""

from __future__ import annotations

import ctypes
import hashlib
import json
import os
import tempfile
from dataclasses import dataclass, replace
from pathlib import Path
from types import TracebackType
from typing import BinaryIO

from namisync.core.planning import (
    DeletionPolicy,
    FILTER_PATTERN_LIMIT,
    FILTER_TOTAL_UTF8_LIMIT,
    FilterSet,
    PreservationPolicy,
    SyncOptions,
    validate_filter_set,
)
from namisync.core.pathing import from_extended_length_path
from namisync.core.scalars import require_utf16_path


SETTINGS_SCHEMA_VERSION = 4
MAX_KEEP_DAYS = 18_250
_MAX_JSON_CHARACTER_ESCAPE_BYTES = 6
_LONGEST_FIXED_SETTINGS_DOCUMENT = (
    b'{"deletion_policy":"additive","filters":[],"preservation":'
    b'{"preserve_acl":false,"preserve_ads":false,"preserve_created":false},'
    b'"propagate_source_casing":false,"schema_version":4,"auto_prune":false,'
    + f'"all_details_days":{MAX_KEEP_DAYS},"changes_days":{MAX_KEEP_DAYS},'.encode() +
    b'"trash_on_update":false,"verify_after_execute":false}\n'
)
SETTINGS_MAX_BYTES = (
    len(_LONGEST_FIXED_SETTINGS_DOCUMENT)
    + FILTER_TOTAL_UTF8_LIMIT * _MAX_JSON_CHARACTER_ESCAPE_BYTES
    + FILTER_PATTERN_LIMIT * 3
    - 1
)


class SettingsFormatError(ValueError):
    """The semantic settings file is malformed or from another schema."""


@dataclass(frozen=True, slots=True)
class SemanticSettings:
    filters: FilterSet = FilterSet()
    deletion_policy: DeletionPolicy = DeletionPolicy.TRASH
    trash_on_update: bool = True
    preservation: PreservationPolicy = PreservationPolicy()
    propagate_source_casing: bool = False
    verify_after_execute: bool = False
    all_details_days: int = 30
    changes_days: int = 365
    auto_prune: bool = False

    def __post_init__(self) -> None:
        for days in (self.all_details_days, self.changes_days):
            if type(days) is not int or not 1 <= days <= MAX_KEEP_DAYS:
                raise ValueError(f"give whole days from 1 to {MAX_KEEP_DAYS:,}")
        if self.changes_days < self.all_details_days:
            raise ValueError(
                "changes_days must be at least all_details_days. "
                "Raise changes_days first or lower all_details_days"
            )
        validate_filter_set(self.filters)
        if type(self.deletion_policy) is not DeletionPolicy:
            raise TypeError("semantic deletion policy has the wrong type")
        if type(self.preservation) is not PreservationPolicy:
            raise TypeError("semantic preservation policy has the wrong type")
        PreservationPolicy(
            self.preservation.preserve_ads,
            self.preservation.preserve_created,
            self.preservation.preserve_acl,
        )
        if (
            type(self.trash_on_update) is not bool
            or type(self.propagate_source_casing) is not bool
            or type(self.verify_after_execute) is not bool
            or type(self.auto_prune) is not bool
        ):
            raise TypeError("semantic settings switches must be bools")
        if self.deletion_policy not in {
            DeletionPolicy.TRASH,
            DeletionPolicy.ADDITIVE,
        }:
            raise ValueError("semantic defaults cannot enable hidden mirror deletion")

    def to_sync_options(self) -> SyncOptions:
        """Return the immutable planning snapshot represented by these defaults."""

        return SyncOptions(
            deletion_policy=self.deletion_policy,
            preservation=self.preservation,
            filters=self.filters,
            trash_on_update=self.trash_on_update,
            propagate_source_casing=self.propagate_source_casing,
        )


@dataclass(frozen=True, slots=True)
class SemanticSettingsPatch:
    """A partial commit; omitted keys retain the value re-read under the mutex."""

    filters: FilterSet | None = None
    deletion_policy: DeletionPolicy | None = None
    trash_on_update: bool | None = None
    preservation: PreservationPolicy | None = None
    propagate_source_casing: bool | None = None
    verify_after_execute: bool | None = None
    preserve_created: bool | None = None
    preserve_acl: bool | None = None
    all_details_days: int | None = None
    changes_days: int | None = None

    def __post_init__(self) -> None:
        if self.filters is not None:
            validate_filter_set(self.filters)
        if (
            self.deletion_policy is not None
            and type(self.deletion_policy) is not DeletionPolicy
        ):
            raise TypeError("semantic deletion patch has the wrong type")
        if self.preservation is not None:
            if type(self.preservation) is not PreservationPolicy:
                raise TypeError("semantic preservation patch has the wrong type")
            PreservationPolicy(
                self.preservation.preserve_ads,
                self.preservation.preserve_created,
                self.preservation.preserve_acl,
            )
        for field_name, value in (
            ("trash_on_update", self.trash_on_update),
            ("propagate_source_casing", self.propagate_source_casing),
            ("verify_after_execute", self.verify_after_execute),
            ("preserve_created", self.preserve_created),
            ("preserve_acl", self.preserve_acl),
        ):
            if value is not None and type(value) is not bool:
                raise TypeError(f"semantic {field_name} patch must be a bool")
        if self.preservation is not None and (
            self.preserve_created is not None or self.preserve_acl is not None
        ):
            raise ValueError("full and partial preservation patches cannot be combined")


def _settings_file_place(path: str | os.PathLike[str]) -> Path:
    """Return the settings file's resolved spelling, never asking the file.

    A save replaces the file with POSIX semantics, and a replaced file that is
    still open moves to ``$Extend\\$Deleted``, so asking an open settings
    file for its final path (as ``Path.resolve`` does) can name that instead,
    or keep a ``\\\\?\\`` spelling: another path and another mutex name. The
    parent folder, which a save never replaces, is resolved and the name
    appended, without the ``\\\\?\\`` prefix. A settings file that is itself a
    link is still followed.
    """

    absolute = Path(os.path.abspath(os.fspath(path)))
    parent = from_extended_length_path(str(absolute.parent.resolve()))
    place = Path(parent) / absolute.name
    if place.is_symlink() or place.is_junction():
        place = Path(from_extended_length_path(str(place.resolve())))
    return place


class SemanticSettingsStore:
    """Atomic settings reads and cross-process serialized partial commits."""

    def __init__(
        self,
        path: str | Path,
        *,
        mutex_timeout_seconds: float = 30.0,
    ) -> None:
        if mutex_timeout_seconds <= 0:
            raise ValueError("settings mutex timeout must be positive")
        raw_path = os.fspath(path)
        require_utf16_path(raw_path, "settings path")
        resolved = str(_settings_file_place(raw_path))
        require_utf16_path(resolved, "settings path")
        self.path = Path(resolved)
        self._mutex_timeout_seconds = mutex_timeout_seconds

    @property
    def mutex_name(self) -> str:
        material = os.path.normcase(str(self.path)).encode("utf-8")
        digest = hashlib.sha256(material).hexdigest()
        return rf"Local\NamiSync.Settings.{digest}"

    def read(self) -> SemanticSettings:
        try:
            with _open_shared_for_read(self.path) as stream:
                payload = stream.read(SETTINGS_MAX_BYTES + 1)
        except FileNotFoundError:
            return SemanticSettings()
        if len(payload) > SETTINGS_MAX_BYTES:
            raise SettingsFormatError(
                "settings.json exceeds the complete document byte limit"
            )
        try:
            value = json.loads(
                payload.decode("utf-8"),
                object_pairs_hook=_unique_settings_object,
            )
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise SettingsFormatError("settings.json is not valid UTF-8 JSON") from error
        except RecursionError as error:
            raise SettingsFormatError("settings.json is nested too deeply") from error
        except SettingsFormatError:
            raise
        except ValueError as error:
            # JSON integer conversion can exceed Python's digit limit.
            raise SettingsFormatError("settings.json contains an invalid value") from error
        return _decode_settings(value)

    def commit(self, patch: SemanticSettingsPatch) -> SemanticSettings:
        if type(patch) is not SemanticSettingsPatch:
            raise TypeError("semantic settings commit requires SemanticSettingsPatch")
        patch = SemanticSettingsPatch(
            filters=patch.filters,
            deletion_policy=patch.deletion_policy,
            trash_on_update=patch.trash_on_update,
            preservation=patch.preservation,
            propagate_source_casing=patch.propagate_source_casing,
            verify_after_execute=patch.verify_after_execute,
            preserve_created=patch.preserve_created,
            preserve_acl=patch.preserve_acl,
            all_details_days=patch.all_details_days,
            changes_days=patch.changes_days,
        )
        with _WindowsNamedMutex(
            self.mutex_name,
            timeout_seconds=self._mutex_timeout_seconds,
        ):
            current = self.read()
            updated = _apply_patch(current, patch)
            if (updated.all_details_days < current.all_details_days
                    or updated.changes_days < current.changes_days):
                updated = replace(updated, auto_prune=False)
            if updated != current or not self.path.exists():
                _atomic_write(self.path, _encode_settings(updated))
            return updated

    def set_auto_prune(self, confirmed: tuple[int, int] | None) -> SemanticSettings:
        """None turns it off. Only the exact pair just pruned can turn it on."""

        return self._change_auto_prune(confirmed)[1]

    def disable_after_restore(self) -> bool:
        """Report whether this restore actually turned pruning off."""
        # Turning it on requires the exclusive History claim held by restore.
        if not self.read().auto_prune:
            return False
        return self._change_auto_prune(None)[0].auto_prune

    def _change_auto_prune(
        self, confirmed: tuple[int, int] | None,
    ) -> tuple[SemanticSettings, SemanticSettings]:
        with _WindowsNamedMutex(self.mutex_name, timeout_seconds=self._mutex_timeout_seconds):
            current = self.read()
            if confirmed is not None and confirmed != (current.all_details_days, current.changes_days):
                return current, current
            updated = replace(current, auto_prune=confirmed is not None)
            if updated != current:
                _atomic_write(self.path, _encode_settings(updated))
            return current, updated


class _WindowsNamedMutex:
    _WAIT_OBJECT_0 = 0x00000000
    _WAIT_ABANDONED = 0x00000080
    _WAIT_TIMEOUT = 0x00000102
    _WAIT_FAILED = 0xFFFFFFFF

    def __init__(self, name: str, *, timeout_seconds: float) -> None:
        if os.name != "nt":
            raise OSError("semantic settings require a Windows named mutex")
        self._name = name
        self._timeout_ms = max(1, int(timeout_seconds * 1000))
        self._handle: int | None = None
        self._release = None
        self._close = None

    def __enter__(self) -> _WindowsNamedMutex:
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        create = kernel32.CreateMutexW
        create.argtypes = (wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR)
        create.restype = wintypes.HANDLE
        wait = kernel32.WaitForSingleObject
        wait.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        wait.restype = wintypes.DWORD
        self._release = kernel32.ReleaseMutex
        self._release.argtypes = (wintypes.HANDLE,)
        self._release.restype = wintypes.BOOL
        self._close = kernel32.CloseHandle
        self._close.argtypes = (wintypes.HANDLE,)
        self._close.restype = wintypes.BOOL

        handle = create(None, False, self._name)
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        outcome = wait(handle, self._timeout_ms)
        if outcome in (self._WAIT_OBJECT_0, self._WAIT_ABANDONED):
            self._handle = handle
            return self
        self._close(handle)
        if outcome == self._WAIT_TIMEOUT:
            raise TimeoutError("timed out waiting to commit semantic settings")
        if outcome == self._WAIT_FAILED:
            raise ctypes.WinError(ctypes.get_last_error())
        raise OSError(f"unexpected settings mutex wait result: {outcome}")

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        del exc_type, exc, traceback
        handle = self._handle
        self._handle = None
        if handle is None or self._release is None or self._close is None:
            return
        try:
            if not self._release(handle):
                raise ctypes.WinError(ctypes.get_last_error())
        finally:
            self._close(handle)


def _apply_patch(
    current: SemanticSettings, patch: SemanticSettingsPatch
) -> SemanticSettings:
    values = {
        field: value
        for field in (
            "filters",
            "deletion_policy",
            "trash_on_update",
            "preservation",
            "propagate_source_casing",
            "verify_after_execute",
            "all_details_days",
            "changes_days",
        )
        if (value := getattr(patch, field)) is not None
    }
    preservation = {
        field: value
        for field in ("preserve_created", "preserve_acl")
        if (value := getattr(patch, field)) is not None
    }
    if preservation:
        values["preservation"] = replace(current.preservation, **preservation)
    return replace(current, **values)


def _encode_settings(value: SemanticSettings) -> bytes:
    if type(value) is not SemanticSettings:
        raise TypeError("settings encoder requires SemanticSettings")
    SemanticSettings(
        filters=value.filters,
        deletion_policy=value.deletion_policy,
        trash_on_update=value.trash_on_update,
        preservation=value.preservation,
        propagate_source_casing=value.propagate_source_casing,
        verify_after_execute=value.verify_after_execute,
        all_details_days=value.all_details_days,
        changes_days=value.changes_days,
        auto_prune=value.auto_prune,
    )
    payload = {
        "schema_version": SETTINGS_SCHEMA_VERSION,
        "all_details_days": value.all_details_days,
        "changes_days": value.changes_days,
        "auto_prune": value.auto_prune,
        "filters": list(value.filters.patterns),
        "deletion_policy": value.deletion_policy.value,
        "trash_on_update": value.trash_on_update,
        "preservation": {
            "preserve_ads": value.preservation.preserve_ads,
            "preserve_created": value.preservation.preserve_created,
            "preserve_acl": value.preservation.preserve_acl,
        },
        "propagate_source_casing": value.propagate_source_casing,
        "verify_after_execute": value.verify_after_execute,
    }
    encoded = (
        json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        + b"\n"
    )
    if len(encoded) > SETTINGS_MAX_BYTES:
        raise RuntimeError("settings encoding exceeded its derived byte limit")
    return encoded


def _decode_settings(value: object) -> SemanticSettings:
    if type(value) is not dict or not all(
        type(key) is str for key in value
    ):
        raise SettingsFormatError("settings.json must contain one JSON object")
    expected = {
        "schema_version",
        "filters",
        "deletion_policy",
        "trash_on_update",
        "preservation",
        "propagate_source_casing",
        "verify_after_execute",
    }
    version = value.get("schema_version")
    retention = ("all_details_days", "changes_days") if version in (3, 4) else ()
    if version == 4:
        retention += ("auto_prune",)
    if set(value) != expected.union(retention):
        raise SettingsFormatError("settings.json has missing or unknown keys")
    if type(version) is not int or version not in (2, 3, SETTINGS_SCHEMA_VERSION):
        raise SettingsFormatError(f"unsupported settings schema version: {version}")
    filters = value["filters"]
    if type(filters) is not list:
        raise SettingsFormatError("settings filters must be a list of strings")
    if len(filters) > FILTER_PATTERN_LIMIT:
        raise SettingsFormatError("settings filters exceed the pattern limit")
    if not all(type(item) is str for item in filters):
        raise SettingsFormatError("settings filters must be a list of strings")
    preservation = value["preservation"]
    if type(preservation) is not dict or set(preservation) != {
        "preserve_ads",
        "preserve_created",
        "preserve_acl",
    }:
        raise SettingsFormatError("settings preservation object is malformed")
    booleans = (
        value["trash_on_update"],
        value["propagate_source_casing"],
        value["verify_after_execute"],
        preservation["preserve_ads"],
        preservation["preserve_created"],
        preservation["preserve_acl"],
    )
    if not all(type(item) is bool for item in booleans):
        raise SettingsFormatError("settings boolean values must be true or false")
    deletion_policy = value["deletion_policy"]
    if type(deletion_policy) is not str:
        raise SettingsFormatError("settings deletion policy must be a string")
    try:
        return SemanticSettings(
            filters=FilterSet(tuple(filters)),
            deletion_policy=DeletionPolicy(deletion_policy),
            trash_on_update=value["trash_on_update"],
            preservation=PreservationPolicy(
                preserve_ads=preservation["preserve_ads"],
                preserve_created=preservation["preserve_created"],
                preserve_acl=preservation["preserve_acl"],
            ),
            propagate_source_casing=value["propagate_source_casing"],
            verify_after_execute=value["verify_after_execute"],
            **{key: value[key] for key in retention},
        )
    except (TypeError, ValueError) as error:
        raise SettingsFormatError("settings.json contains an invalid value") from error


def _unique_settings_object(
    pairs: list[tuple[str, object]],
) -> dict[str, object]:
    value: dict[str, object] = {}
    for key, item in pairs:
        if key in value:
            raise SettingsFormatError(
                f"settings.json contains duplicate key: {key}"
            )
        value[key] = item
    return value


def _atomic_write(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=path.parent,
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        _replace_file(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


# A read and a replacement of settings.json must not fail each other (M2-B18).
# Every read shares delete, and a replacement renames with POSIX semantics,
# which replaces a target that open handles share delete on; those handles go
# on reading the document they opened, whole. os.replace alone refuses any
# target with an open handle.
_GENERIC_READ = 0x80000000
_DELETE = 0x00010000
_FILE_SHARE_READ_WRITE_DELETE = 0x00000007
_OPEN_EXISTING = 3
_FILE_ATTRIBUTE_NORMAL = 0x00000080
_FILE_RENAME_INFO_EX_CLASS = 22
_FILE_RENAME_FLAG_REPLACE_IF_EXISTS = 0x00000001
_FILE_RENAME_FLAG_POSIX_SEMANTICS = 0x00000002
_INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value


class _FileRenameInfoEx(ctypes.Structure):
    _fields_ = [
        ("Flags", ctypes.c_uint32),
        ("RootDirectory", ctypes.c_void_p),
        ("FileNameLength", ctypes.c_uint32),
        ("FileName", ctypes.c_wchar * 1),
    ]


_kernel32: ctypes.WinDLL | None = None


def _bindings() -> ctypes.WinDLL:
    global _kernel32
    if _kernel32 is None:
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateFileW.argtypes = (
            wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
            wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
        )
        kernel32.CreateFileW.restype = wintypes.HANDLE
        kernel32.SetFileInformationByHandle.argtypes = (
            wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD,
        )
        kernel32.SetFileInformationByHandle.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
        kernel32.CloseHandle.restype = wintypes.BOOL
        _kernel32 = kernel32
    return _kernel32


def _open_shared(path: Path, access: int) -> int:
    handle = _bindings().CreateFileW(
        str(path), access, _FILE_SHARE_READ_WRITE_DELETE, None,
        _OPEN_EXISTING, _FILE_ATTRIBUTE_NORMAL, None,
    )
    if handle == _INVALID_HANDLE_VALUE:
        error = ctypes.get_last_error()
        # The winerror picks the subclass, so a missing file stays FileNotFoundError.
        raise OSError(None, ctypes.FormatError(error).rstrip("."), str(path), error)
    return handle


def _open_shared_for_read(path: Path) -> BinaryIO:
    import msvcrt

    handle = _open_shared(path, _GENERIC_READ)
    try:
        descriptor = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
    except BaseException:
        _bindings().CloseHandle(handle)
        raise
    try:
        return os.fdopen(descriptor, "rb")
    except BaseException:
        os.close(descriptor)
        raise


def _replace_file(source: Path, target: Path) -> None:
    try:
        handle = _open_shared(source, _DELETE)
        try:
            name = str(target).encode("utf-16-le")
            offset = _FileRenameInfoEx.FileName.offset
            buffer = ctypes.create_string_buffer(
                max(ctypes.sizeof(_FileRenameInfoEx), offset + len(name) + 2)
            )
            info = _FileRenameInfoEx.from_buffer(buffer)
            info.Flags = (
                _FILE_RENAME_FLAG_REPLACE_IF_EXISTS
                | _FILE_RENAME_FLAG_POSIX_SEMANTICS
            )
            info.FileNameLength = len(name)
            ctypes.memmove(ctypes.addressof(buffer) + offset, name, len(name))
            if not _bindings().SetFileInformationByHandle(
                handle, _FILE_RENAME_INFO_EX_CLASS, buffer, len(buffer)
            ):
                raise ctypes.WinError(ctypes.get_last_error())
        finally:
            _bindings().CloseHandle(handle)
    except OSError:
        # A volume without POSIX rename semantics (they need NTFS), or a reader
        # outside NamiSync that does not share delete: the same atomic
        # replacement, which reports its own error if it fails too.
        os.replace(source, target)
