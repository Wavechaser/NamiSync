"""Row authority and on-demand Windows actions through the desktop commands."""

from pathlib import Path
from uuid import uuid4

import pytest

from namisync.interfaces.web.commands import CommandPayloadError, production_command_specs
from namisync.workflows import LocationCandidate, ShellPath, VolumeId, shell_paths
from tests.interfaces.web._drain_fixtures import (
    _recovery_desktop, _release_terminal, _start, _wait_terminal_snapshot,
)


def _commands(registry, calls):
    def perform(action, path):
        calls.append((action, path))
        return True

    specs = production_command_specs(
        picker=lambda: None, slots=None, service=object(), registry=registry, cosmetics=None,
        shell_ready=lambda _: None, readiness_echo=lambda *_: False, shell_action=perform,
    )

    def act(row, action="list", side=None):
        spec = specs["shell_action"]
        return spec.handler(spec.validate_payload({"action": action, "row": row, "side": side}))

    return act


def _open(registry, view, run):
    ids = run.task_id, run.session_id
    assert _wait_terminal_snapshot(registry, *ids)["session_state"] == "completed"
    _release_terminal(registry, *ids)
    if view in ("plan", "inventory"):
        summary = getattr(registry, "open_" + view + "_view")(run.task_id)
        window = getattr(registry, "get_" + view + "_window")(
            run.task_id, expected_revision=summary["view_revision"], offset=0, limit=32)
    else:
        read = getattr(registry, "read_" + view)
        summary = read(run.task_id, "summary")
        window = read(run.task_id, "window", expected_revision=summary["view_revision"],
                      offset=0, limit=32, anchor_node_id=None)
    return {item["display"]: dict(view=view, task_id=run.task_id, request_id=run.request_id,
                                  expected_revision=summary["view_revision"], node_id=item["node_id"])
            for item in window["rows"]}


def test_real_review_rows_keep_their_paths_and_recheck_each_gesture(tmp_path):
    source, target = tmp_path / "source", tmp_path / "target"
    source.mkdir()
    target.mkdir()
    file = source / "run me.exe"
    file.write_bytes(b"inert")
    calls = []
    with _recovery_desktop(tmp_path) as (_, registry, _store):
        act = _commands(registry, calls)
        plan = _start(registry, source=str(source), target=str(target))
        row = _open(registry, "plan", plan)[file.name]
        assert act(row) == ["source", "target"]
        assert act(row, "check", "source") == "present"
        assert act(row, "check", "target") == "parent"
        assert act(row, "parent", "target") == "done"
        assert act(row, "explore", "source") == "done"
        assert act(row, "properties", "source") == "done"
        assert act(row, "copy", "target") == "done"
        assert calls == [("parent", str(target)), ("explore", str(file)), ("properties", str(file)),
                         ("copy", str(target / file.name))]
        for invalid in (row | {"path": str(file)}, row | {"node_id": str(file)},
                        row | {"expected_revision": True}, row | {"request_id": "A" * 32}):
            with pytest.raises(CommandPayloadError):
                act(invalid, "copy", "source")
        with pytest.raises(CommandPayloadError):
            act(row, "open", "source")
        assert act(row | {"request_id": uuid4().hex}, "copy", "source") == "changed"
        assert act(row | {"expected_revision": 1}, "properties", "source") == "changed"
        assert act(row, "copy", "previous") == "changed"

        task = registry.create_task_shell(uuid4().hex).task_id
        inventory = registry.start_setup_inventory(task, LocationCandidate.literal(str(source)),
                                                   command_id=uuid4().hex, wire_intent=("inventory", task))
        item = _open(registry, "inventory", inventory)[file.name]
        assert act(item) == ["item"]
        assert act(item, "check", "item") == "present"
        (target / "RUN ME.exe").touch()
        task = registry.create_task_shell(uuid4().hex).task_id
        compare = registry.start_comparison(task, None, str(source), str(target), False,
                                            command_id=uuid4().hex, wire_intent=("comparison", task))
        pair = _open(registry, "comparison", compare)[file.name]
        assert act(pair) == ["a", "b"]
        assert act(pair, "check", "b") == "present"
        assert act(pair, "copy", "b") == "done"
        assert calls[4:] == [("copy", str(target / "RUN ME.exe"))]
        file.unlink()
        assert act(item, "properties", "item") == "missing"
        assert act(pair, "explore", "a") == "missing"
        source.rmdir()
        assert act(row, "parent", "source") == "missing"
        assert act(item, "copy", "item") == "done"
        assert calls[5:] == [("copy", str(file))]


def test_storage_file_index_is_only_valid_for_its_own_listing(tmp_path):
    root = tmp_path / "folder"
    (root / "sub").mkdir(parents=True)
    (root / "sub" / "inner").touch()
    (root / "outer").touch()
    calls = []
    with _recovery_desktop(tmp_path) as (_, registry, _store):
        act = _commands(registry, calls)
        task = registry.create_task_shell(uuid4().hex).task_id
        run = registry.start_storage(task, None, str(root), command_id=uuid4().hex, wire_intent=("storage", task))
        rows = _open(registry, "storage", run)
        old = rows["outer"]
        assert act(old, "check", "item") == "present"
        registry.read_storage(task, "update", expected_revision=0, sort_column="filename",
                              sort_direction="ascending", focus_node_id=rows["sub"]["node_id"])
        assert act(old, "copy", "item") == "changed"
        assert act(old | {"expected_revision": 1}, "copy", "item") == "done"
        assert calls == [("copy", str(root / "sub" / "inner"))]


@pytest.mark.parametrize("view,side", [("comparison", "a"), ("storage", "item")])
def test_browse_restart_expires_shell_rows_until_a_new_scan(tmp_path, view, side):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    (a / "file").touch()

    def submit(registry, task_id, prior):
        paths = (str(a), str(b), False) if view == "comparison" else (str(a),)
        return getattr(registry, "start_" + view)(
            task_id, prior, *paths, command_id=uuid4().hex, wire_intent=(view, task_id, prior))

    with _recovery_desktop(tmp_path) as (_, registry, _store):
        run = submit(registry, registry.create_task_shell(uuid4().hex).task_id, None)
        old = _open(registry, view, run)["file"]

    calls = []
    with _recovery_desktop(tmp_path) as (_, registry, _store):
        act = _commands(registry, calls)
        assert act(old) == []
        assert act(old, "copy", side) == "changed"
        fresh = _open(registry, view, submit(registry, run.task_id, run.session_id))["file"]
        assert act(old, "explore", side) == "changed"
        assert not calls
        assert act(fresh, "copy", side) == "done"
        assert calls == [("copy", str(a / "file"))]


def test_reassigned_drive_uses_unique_matching_volume_and_copy_never_probes(monkeypatch, tmp_path):
    root = Path(tmp_path.anchor)
    original = ShellPath.local_folder(tmp_path)
    old_letter = "Z:\\" if root.drive != "Z:" else "Y:\\"
    recorded = ShellPath(str(Path(old_letter) / tmp_path.relative_to(root)), original.volume, old_letter)
    calls = []
    real = shell_paths._local_mount
    probes = []

    def lookup(mount, volume):
        probes.append(mount)
        if mount != old_letter:
            return real(mount, volume)
        return None

    monkeypatch.setattr(shell_paths, "_local_mount", lookup)
    monkeypatch.setattr(shell_paths, "logical_drive_roots", lambda: (str(root),))
    act = _commands(type("Registry", (), {"shell_paths": lambda *a, **kw: {"item": recorded}})(), calls)
    row = dict(task_id="task-" + uuid4().hex, request_id=uuid4().hex, view="storage",
               expected_revision=0, node_id="node-" + uuid4().hex)
    assert act(row, "copy", "item") == "done"
    assert not probes
    assert act(row, "explore", "item") == "done"
    assert calls == [("copy", recorded.text), ("explore", str(tmp_path))]
    assert probes == [old_letter, str(root)]
    monkeypatch.setattr(shell_paths, "logical_drive_roots", lambda: ())
    assert act(row, "properties", "item") == "offline"
    assert len(calls) == 2
    assert ShellPath(str(tmp_path), VolumeId("deadbeef", "NTFS")).check() == ("offline", None)
