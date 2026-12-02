"""Kernel handle census by object type for given process ids (read-only, no handle duplication).

Type names come from NtQueryObject on this process's own handles; object type
indices are system-wide, so an index this process does not hold stays "typeN".
"""

from __future__ import annotations

import ctypes
import os
from ctypes import wintypes


class _HandleEntry(ctypes.Structure):  # SYSTEM_HANDLE_TABLE_ENTRY_INFO_EX
    _fields_ = [("Object", ctypes.c_void_p), ("UniqueProcessId", ctypes.c_size_t), ("HandleValue", ctypes.c_size_t),
                ("GrantedAccess", wintypes.ULONG), ("CreatorBackTraceIndex", wintypes.USHORT),
                ("ObjectTypeIndex", wintypes.USHORT), ("HandleAttributes", wintypes.ULONG),
                ("Reserved", wintypes.ULONG)]


_NT = ctypes.WinDLL("ntdll")
_NT.NtQuerySystemInformation.argtypes = (wintypes.ULONG, ctypes.c_void_p, wintypes.ULONG,
                                         ctypes.POINTER(wintypes.ULONG))
_NT.NtQueryObject.argtypes = (wintypes.HANDLE, wintypes.ULONG, ctypes.c_void_p, wintypes.ULONG,
                              ctypes.POINTER(wintypes.ULONG))
_NAMES: dict[int, str] = {}


def _entries():
    size = 1 << 22
    while True:
        buffer = ctypes.create_string_buffer(size)
        needed = wintypes.ULONG()
        status = _NT.NtQuerySystemInformation(64, buffer, size, ctypes.byref(needed)) & 0xFFFFFFFF
        if status == 0xC0000004:
            size = max(size * 2, needed.value + (1 << 20))
            continue
        if status:
            raise OSError(f"NtQuerySystemInformation 0x{status:08x}")
        count = ctypes.c_size_t.from_buffer(buffer).value
        return buffer, ctypes.cast(ctypes.addressof(buffer) + 2 * ctypes.sizeof(ctypes.c_size_t),
                                   ctypes.POINTER(_HandleEntry * count)).contents


def census(pids: set[int]) -> dict[int, dict[str, int]]:
    _buffer, entries = _entries()
    own = os.getpid()
    info = ctypes.create_string_buffer(4096)
    found: dict[int, dict[int, int]] = {pid: {} for pid in pids}
    for entry in entries:
        pid = entry.UniqueProcessId
        index = entry.ObjectTypeIndex
        if pid == own and index not in _NAMES:
            if _NT.NtQueryObject(entry.HandleValue, 2, info, 4096, None) == 0:
                length = ctypes.c_ushort.from_buffer(info).value
                pointer = ctypes.c_void_p.from_buffer(info, ctypes.sizeof(ctypes.c_size_t)).value
                _NAMES[index] = ctypes.wstring_at(pointer, length // 2)
        if pid in found:
            found[pid][index] = found[pid].get(index, 0) + 1
    return {pid: dict(sorted((_NAMES.get(i, f"type{i}"), n) for i, n in counts.items()))
            for pid, counts in found.items()}
