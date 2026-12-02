"""M2: per-row retained memory by owner for a planned and an executed task (headless).

Runs the desktop TaskRegistry over a real NamiSyncService (the same composition
the web adapter uses, minus the bridge and renderer) under PYTHONPATH pointing
at a disposable package copy. Stages: S0 empty, S1 plan released, S2 plan view
opened plus first 256-row window (the renderer's eager read), S3 executed and
released plus view reopened, S4 task closed. Each stage records the traced
Python heap, process private bytes, and per-owner deep sizes (each owner
walked alone, stopping at the other owners' roots) plus their union.
"""

from __future__ import annotations

import argparse
import ctypes
import gc
import json
import os
import sys
import threading
import time
import tracemalloc
import types
import uuid
from ctypes import wintypes
from dataclasses import replace
from pathlib import Path
from threading import Thread


class _Counters(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
        (n, ctypes.c_size_t) for n in ("PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage",
                                        "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage",
                                        "PagefileUsage", "PeakPagefileUsage", "PrivateUsage")]


def handle_count() -> int:
    kernel = ctypes.WinDLL("kernel32")
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.GetProcessHandleCount.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
    value = wintypes.DWORD()
    kernel.GetProcessHandleCount(kernel.GetCurrentProcess(), ctypes.byref(value))
    return value.value


def private_bytes() -> int:
    counters = _Counters()
    counters.cb = ctypes.sizeof(counters)
    psapi = ctypes.WinDLL("psapi")
    kernel = ctypes.WinDLL("kernel32")
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    psapi.GetProcessMemoryInfo.argtypes = (wintypes.HANDLE, ctypes.POINTER(_Counters), wintypes.DWORD)
    psapi.GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb)
    return counters.PrivateUsage


class _HandleEntry(ctypes.Structure):  # SYSTEM_HANDLE_TABLE_ENTRY_INFO_EX
    _fields_ = [("Object", ctypes.c_void_p), ("UniqueProcessId", ctypes.c_size_t), ("HandleValue", ctypes.c_size_t),
                ("GrantedAccess", wintypes.ULONG), ("CreatorBackTraceIndex", wintypes.USHORT),
                ("ObjectTypeIndex", wintypes.USHORT), ("HandleAttributes", wintypes.ULONG),
                ("Reserved", wintypes.ULONG)]


def handle_types() -> dict[str, int]:
    """Census of this process's own handles by kernel object type."""
    ntdll = ctypes.WinDLL("ntdll")
    ntdll.NtQuerySystemInformation.argtypes = (wintypes.ULONG, ctypes.c_void_p, wintypes.ULONG,
                                               ctypes.POINTER(wintypes.ULONG))
    ntdll.NtQueryObject.argtypes = (wintypes.HANDLE, wintypes.ULONG, ctypes.c_void_p, wintypes.ULONG,
                                    ctypes.POINTER(wintypes.ULONG))
    size = 1 << 22
    while True:
        buffer = ctypes.create_string_buffer(size)
        needed = wintypes.ULONG()
        status = ntdll.NtQuerySystemInformation(64, buffer, size, ctypes.byref(needed)) & 0xFFFFFFFF
        if status == 0xC0000004:  # STATUS_INFO_LENGTH_MISMATCH
            size = max(size * 2, needed.value + (1 << 20))
            continue
        if status:
            return {"error": status}
        break
    count = ctypes.c_size_t.from_buffer(buffer).value
    entries = ctypes.cast(ctypes.addressof(buffer) + 2 * ctypes.sizeof(ctypes.c_size_t),
                          ctypes.POINTER(_HandleEntry * count)).contents
    pid = os.getpid()
    by_index: dict[int, list[int]] = {}
    for entry in entries:
        if entry.UniqueProcessId == pid:
            by_index.setdefault(entry.ObjectTypeIndex, []).append(entry.HandleValue)
    out = {}
    info = ctypes.create_string_buffer(4096)
    for index, handles in by_index.items():
        name = f"type{index}"
        for handle in handles[:4]:
            if ntdll.NtQueryObject(handle, 2, info, 4096, None) == 0:
                length = ctypes.c_ushort.from_buffer(info).value
                pointer = ctypes.c_void_p.from_buffer(info, ctypes.sizeof(ctypes.c_size_t)).value
                name = ctypes.wstring_at(pointer, length // 2)
                break
        out[name] = len(handles)
    return dict(sorted(out.items()))


def os_threads() -> int:
    kernel = ctypes.WinDLL("kernel32")
    kernel.CreateToolhelp32Snapshot.restype = wintypes.HANDLE

    class Entry(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ThreadID", wintypes.DWORD),
                    ("th32OwnerProcessID", wintypes.DWORD), ("tpBasePri", ctypes.c_long),
                    ("tpDeltaPri", ctypes.c_long), ("dwFlags", wintypes.DWORD)]

    kernel.Thread32First.argtypes = kernel.Thread32Next.argtypes = (wintypes.HANDLE, ctypes.POINTER(Entry))
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    snap = kernel.CreateToolhelp32Snapshot(0x4, 0)
    entry = Entry()
    entry.dwSize = ctypes.sizeof(entry)
    total, pid = 0, os.getpid()
    ok = kernel.Thread32First(snap, ctypes.byref(entry))
    while ok:
        total += entry.th32OwnerProcessID == pid
        ok = kernel.Thread32Next(snap, ctypes.byref(entry))
    kernel.CloseHandle(snap)
    return total


_SKIP = (type, types.ModuleType, types.FunctionType, types.BuiltinFunctionType, types.MethodType,
         types.MethodWrapperType, types.WrapperDescriptorType, types.CodeType, types.FrameType, Thread)


def deep_size(roots: list, stop: set[int]) -> tuple[int, int]:
    seen: set[int] = set(stop)
    for root in roots:
        seen.discard(id(root))
    stack = list(roots)
    total = count = 0
    while stack:
        obj = stack.pop()
        if id(obj) in seen or isinstance(obj, _SKIP):
            continue
        seen.add(id(obj))
        total += sys.getsizeof(obj)
        count += 1
        stack.extend(gc.get_referents(obj))
    return total, count


def hexid() -> str:
    return uuid.uuid4().hex


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True)
    parser.add_argument("--rows", type=int, required=True)
    parser.add_argument("--state", choices=("planned", "executed"), required=True)
    parser.add_argument("--tasks", type=int, default=1)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--trace", action="store_true")
    parser.add_argument("--field-floor", type=int, default=100_000)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    work = args.out / "work"
    work.mkdir()

    import namisync
    from namisync.interfaces.service import NamiSyncService
    from namisync.interfaces.web import drain as drain_module
    from namisync.interfaces.web.bridge import (
        BridgeResponseTooLargeError, _admit_task_drain_response_prefix, _consume_task_drain_response,
        _peek_task_drain_response)
    from namisync.interfaces.web.drain import TaskRegistry
    from namisync.workflows import LocationCandidate

    if args.trace:
        tracemalloc.start(1)
    report: dict = {"args": {k: str(v) for k, v in vars(args).items()}, "namisync_file": namisync.__file__,
                    "python": sys.version, "stages": []}
    service = NamiSyncService(work / "ledger.db", work / "history.db")
    service.__enter__()
    service.initialize_database_contracts()
    registry = TaskRegistry(service, response_codec=drain_module._TaskDrainResponseCodec(
        BridgeResponseTooLargeError, _admit_task_drain_response_prefix, _peek_task_drain_response,
        _consume_task_drain_response), drain_wait=0.5)

    def owners(task_ids: list[str]) -> dict[str, list]:
        return {
            "registry_tasks": [registry._tasks.get(t) for t in task_ids if t in registry._tasks],
            "registry_plan_views": [registry._plan_views.get(t) for t in task_ids if t in registry._plan_views],
            "registry_start_responses": [registry._start_responses],
            "service_lifecycle": [service._lifecycle],
            "service_plan_selections": [service._plan_selections],
            "service_execution_bindings": [service._task_execution_bindings],
            "service_task_inventory_details": [service._task_inventory_details],
            "service_runtime": [service._runtime],
            "service_dispatcher": [service._dispatcher],
            "service_observer": [service._observer],
        }

    snapshots = {}

    def stage(name: str, task_ids: list[str], extra: dict | None = None) -> None:
        began = time.perf_counter()
        gc.collect()
        roots = owners(task_ids)
        all_roots = [r for rs in roots.values() for r in rs if r is not None]
        stop = {id(r) for r in all_roots}
        sizes = {}
        exclusive = {}
        fields = {}
        union = deep_size(all_roots, set())[0]
        for owner, rs in roots.items():
            rs = [r for r in rs if r is not None]
            sizes[owner] = deep_size(rs, stop - {id(r) for r in rs})[0] if rs else 0
            # Marginal (exclusive) size: what only this owner keeps reachable.
            others = [r for o, rr in roots.items() if o != owner for r in rr if r is not None]
            exclusive[owner] = union - deep_size(others, set())[0] if rs else 0
            if sizes[owner] >= args.field_floor:
                per = {}
                for r in rs:
                    items = (r.items() if isinstance(r, dict) else
                             vars(r).items() if hasattr(r, "__dict__") else
                             ((s, getattr(r, s, None)) for s in getattr(type(r), "__slots__", ())))
                    for key, value in items:
                        size = deep_size([value], stop)[0]
                        if size >= args.field_floor:
                            label = f"{type(r).__name__}.{key if isinstance(key, str) else type(key).__name__}"
                            per[label] = per.get(label, 0) + size
                fields[owner] = dict(sorted(per.items(), key=lambda kv: -kv[1])[:12])
        record = {"stage": name, "t": round(time.perf_counter() - t0, 2), "private": private_bytes(), "handles": handle_count(),
                  "handle_types": handle_types(), "os_threads": os_threads(), "py_threads": threading.active_count(),
                  "owners": sizes, "owner_sum": sum(sizes.values()), "owner_union": union,
                  "exclusive": exclusive, "exclusive_sum": sum(exclusive.values()),
                  "shared": union - sum(exclusive.values()), "fields": fields, **(extra or {})}
        if args.trace:
            record["traced"] = tracemalloc.get_traced_memory()[0]
            snapshots[name] = tracemalloc.take_snapshot()
        record["measure_seconds"] = round(time.perf_counter() - began, 2)
        report["stages"].append(record)
        print(json.dumps({k: v for k, v in record.items() if k not in ("owners", "fields", "exclusive")}), flush=True)

    def drain_record(task_id: str, session_id: str) -> None:
        deadline = time.monotonic() + 7200
        while time.monotonic() < deadline:
            batch = registry.drain(task_id, session_id, hexid(), replay_from=None)
            if any(u.update_type == "record" for u in batch.updates):
                return
        raise RuntimeError("terminal record not drained")

    t0 = time.perf_counter()
    stage("S0-empty", [])
    options = replace(registry.read_setup_options(), verify_after_execute=False)
    tasks = []
    for index in range(args.tasks):
        target = work / f"target-{index}"
        target.mkdir()
        shell = registry.create_task_shell(hexid())
        began = time.perf_counter()
        planned = registry.start_setup_plan(shell.task_id, LocationCandidate.literal(args.source),
                                            LocationCandidate.literal(str(target)), options,
                                            command_id=hexid(), wire_intent=("m2", index))
        drain_record(planned.task_id, planned.session_id)
        registry.release_terminal_session(planned.task_id, planned.session_id)
        plan_seconds = round(time.perf_counter() - began, 2)
        tasks.append(planned)
        ids = [(p[0] if isinstance(p, tuple) else p).task_id for p in tasks]
        stage(f"S1-planned-{index}", ids, {"plan_seconds": plan_seconds})
        summary = registry.open_plan_view(planned.task_id)
        window = registry.get_plan_window(planned.task_id, expected_revision=summary["view_revision"],
                                          offset=0, limit=256)
        stage(f"S2-view-{index}", ids, {"summary_ints": {k: v for k, v in summary.items() if type(v) is int},
                                         "window_rows": len(window.get("rows", []))})
        del summary, window
        if args.state == "executed":
            began = time.perf_counter()
            execution = registry.start_execution(planned.task_id, request_id=planned.request_id,
                                                 expected_revision=0, destructive_acknowledged=False,
                                                 command_id=hexid(), wire_intent=("m2-exec", index))
            drain_record(planned.task_id, execution.session_id)
            registry.release_terminal_session(planned.task_id, execution.session_id)
            exec_seconds = round(time.perf_counter() - began, 2)
            summary = registry.open_plan_view(planned.task_id)
            window = registry.get_plan_window(planned.task_id, expected_revision=summary["view_revision"],
                                              offset=0, limit=256)
            stage(f"S3-executed-{index}", ids, {"exec_seconds": exec_seconds,
                                                 "window_rows": len(window.get("rows", []))})
            del summary, window
            tasks[-1] = (planned, execution)
    for entry in tasks:
        planned, session_id = (entry[0], entry[1].session_id) if isinstance(entry, tuple) else (entry, entry.session_id)
        registry.close_task(planned.task_id, session_id)
    stage("S4-closed", [])
    if args.trace:
        first = snapshots["S0-empty"]
        for name, snap in snapshots.items():
            if name == "S0-empty":
                continue
            diff = snap.compare_to(first, "filename")
            report.setdefault("traced_by_file", {})[name] = [
                {"file": str(d.traceback[0].filename).split("namisync")[-1], "size_diff": d.size_diff,
                 "count_diff": d.count_diff} for d in diff[:25]]
    (args.out / "report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    registry.begin_close()
    service.__exit__(None, None, None)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
