"""Scratch O37 differential: run seed, pre37, o37 in fresh -I -B processes."""
from collections.abc import Mapping
from contextlib import closing
from dataclasses import fields, is_dataclass, replace
from datetime import datetime
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
from time import perf_counter

here = Path(__file__).resolve().parent
mode, tag = sys.argv[1:]
assert mode in ("seed", "pre37", "o37") and tag.isalnum()
base = here / ("diff-" + tag)
if mode == "seed":
    base.mkdir()
assert base.resolve().parent == here
local = base / (mode + "-local")
local.mkdir()
os.environ.update(LOCALAPPDATA=str(local), TEMP=str(local), TMP=str(local))
revision = here / ("pre37" if mode == "seed" else mode)
sys.path.insert(0, str(revision))

from namisync.workflows.queued import encode_input
from namisync.workflows.views import result_item_view
from tests.interfaces.web._drain_fixtures import (
    SETUP_OPTIONS, _queue_blocked, _recovery_desktop, _release_terminal, _start, _wait_terminal_snapshot,
)
from tests.interfaces.web._recovery_child import _await_pause, _pause_after_item


def facts(x):
    if isinstance(x, Path):
        return str(x)
    if is_dataclass(x):
        return {f.name: facts(getattr(x, f.name)) for f in fields(x)}
    if isinstance(x, Mapping):
        return {k: facts(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [facts(v) for v in x]
    if isinstance(x, frozenset):
        return sorted(map(facts, x), key=str)
    if isinstance(x, bytes):
        return x.hex()
    if isinstance(x, datetime):
        return x.isoformat()
    return x


def tree(root, *, identity):
    return {p.relative_to(root).as_posix(): [p.read_bytes().hex(), p.stat().st_mtime_ns] +
            ([p.stat().st_ino, p.stat().st_ctime_ns] if identity else [])
            for p in root.rglob("*") if p.is_file()}


def checkpoint(service, run):
    checkpoint = service._dispatcher.get(run.session_id).checkpoint
    items = tuple(service._dispatcher._item_events[run.session_id])
    return checkpoint, items


def seed(root, phase):
    root.mkdir()
    source, target = root / "source", root / "target"
    source.mkdir()
    target.mkdir()
    for i, name in enumerate(("AlPhA.txt", "bETA.txt", "文.TXT", "Été.bin", "e\u0301.TXT", "Ω.TXT")):
        path = source / name if phase == "execute" or i < 2 else source / "MiXeD_林" / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes((name + " content").encode() * (i + 1))
    with _recovery_desktop(root) as (service, registry, store):
        plan = _start(registry, source=str(source), target=str(target),
                      options=replace(SETUP_OPTIONS, verify_after_execute=True))
        _wait_terminal_snapshot(registry, plan.task_id, plan.session_id)
        _release_terminal(registry, plan.task_id, plan.session_id)
        with (_queue_blocked(service) if phase == "queued" else _pause_after_item(service, phase)) as wait:
            run = registry.start_execution(plan.task_id, request_id=plan.request_id, expected_revision=0,
                                          destructive_acknowledged=False, command_id="3" * 32,
                                          wire_intent=("execute",))
            if phase == "queued":
                assert wait.wait(5) and registry.control_all_tasks("pause").held == 1
            record = _await_pause(service, run.session_id)
            assert not record.stored.resume_notice
        task, = store.read()
        assert (task.queue.started_at is None) == (phase == "queued")
        cp, items = checkpoint(service, run)
        data = facts([cp.saved_state(), list(map(result_item_view, items)), tree(target, identity=True)])
        (root / "seed.json").write_text(json.dumps(data, indent=2))
        print(phase, "saved", len(cp.plan.operations), len(items), len(data[-1]))


def compare(root, phase):
    work = root / mode
    shutil.copytree(root / "app", work / "app")
    source, target = root / "source", root / "target"
    original = json.loads((root / "seed.json").read_text())
    assert tree(target, identity=True) == original[-1]
    with closing(sqlite3.connect((work / "app" / "recovery.db").as_uri() + "?mode=ro", uri=True)) as conn:
        frames = [frame for frame, in conn.execute("SELECT body FROM inputs WHERE ordinal>=0 ORDER BY ordinal")]
    with _recovery_desktop(work) as (service, registry, store):
        run, = store.read()
        task, key, token = run.task_id, run.session_id, run.request_id
        tick = perf_counter()
        registry.open_saved_task(task, key)
        opened = perf_counter() - tick
        cp, items = checkpoint(service, run)
        prefix = list(map(result_item_view, items))
        restored = facts([cp.saved_state(), prefix, tree(target, identity=True)])
        (work / "restored.json").write_text(json.dumps(restored, indent=2))
        assert restored == original, phase
        artifact = service._runtime._plans[run.execution.plan_request_id]
        assert frames == list(encode_input(cp, artifact.request, items))
        evidence = cp.saved_state()[0].published_evidence
        assert len(evidence) == len(original[-1]) == {"queued": 0, "execute": 1, "verify": 6}[phase]
        assert len({v.recorded_identity.row_id for v in evidence.values()}) == len(evidence)
        for op in cp.plan.operations:
            if op.op_id in evidence:
                stat = evidence[op.op_id].attestation.subject
                path = target / op.target_rel_path
                assert stat.file_identity.file_index == path.stat().st_ino
                assert stat != op.source_expected and stat.mtime_ns == path.stat().st_mtime_ns
        view = registry.read_task_snapshot(task, key, after_revision=None)
        assert view["can_resume"] and (phase == "queued" or view["phase"] == phase)
        initial = service.list_history()
        before = [] if phase == "queued" else service.get_history_items(token).items
        assert [row.item for row in before] == prefix
        tick = perf_counter()
        assert registry.control_execution(task, key, "resume").accepted
        _wait_terminal_snapshot(registry, task, key)
        elapsed = perf_counter() - tick
        result = service._dispatcher.get(key).result
        assert result.status == "completed" and result.recording == result.audit == "ok", result
        assert len(result.items) == len(cp.plan.operations) + 6
        assert result.items[:len(items)] == items
        _release_terminal(registry, task, key)
        saved, = store.read()
        assert saved.queue is None and saved.last_run == token
        history, = service.list_history()
        assert history.run_token == token and history.completion_status == "finalized"
        assert history.history_holds == "whole" and history.item_count == len(result.items)
        page = service.get_history_items(token)
        assert not page.has_more and [row.item for row in page.items] == list(map(result_item_view, result.items))
        assert list(page.items[:len(before)]) == list(before)
        target_files = tree(target, identity=True)
        assert tree(source, identity=False) == tree(target, identity=False)
        assert all(target_files[path] == record for path, record in original[-1].items())
        summary = facts(history)
        for field in ("started_at", "ended_at", "last_committed_at"):
            if summary[field] is not None and (field != "started_at" or phase == "queued"):
                summary[field] = "<observed>"
        report = dict(frames=[sha256(frame).hexdigest() for frame in frames],
                      history_before=facts(initial), history=summary, items=facts(page),
                      result=facts(result), target=tree(target, identity=False), saved=facts(saved))
        (work / "report.json").write_text(json.dumps(report, indent=2))
        if mode == "o37":
            prior = json.loads((root / "pre37" / "report.json").read_text())
            assert prior == report, [k for k in prior if prior[k] != report[k]]
        print(mode, phase, "open_ms", round(opened * 1000, 2), "resume_ms", round(elapsed * 1000, 2),
              "frames", len(frames), "items", len(prefix), len(result.items), "evidence", len(evidence))
    if mode == "pre37":
        # Keep new files under the run archive, preserving all paused inputs and their file IDs.
        archive = work / "published"
        archive.mkdir()
        for path in target.iterdir():
            if not any(Path(p).parts[0] == path.name for p in original[-1]):
                path.rename(archive / path.name)
        assert tree(target, identity=True) == original[-1]


for phase in ("queued", "execute", "verify"):
    (seed if mode == "seed" else compare)(base / phase, phase)
for module_name, module in tuple(sys.modules.items()):
    if module_name.split(".")[0] in {"tests", "namisync"} and getattr(module, "__file__", None):
        assert Path(module.__file__).resolve().is_relative_to(revision), module
