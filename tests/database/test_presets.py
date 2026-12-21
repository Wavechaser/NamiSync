"""The presets store (M2-B13a): format, versions, backups, recovery and the mutex."""

from __future__ import annotations

import json
import multiprocessing
import os
from pathlib import Path

import pytest

import namisync.db.presets as presets_module
from namisync.core.models import VolumeId
from namisync.core.planning import DeletionPolicy, FilterSet, PreservationPolicy
from namisync.db.presets import (
    MAX_PRESETS,
    PRESETS_MAX_BYTES,
    PRESETS_MIGRATION_STEPS,
    PRESETS_OLDEST_VERSION,
    PRESETS_SCHEMA_VERSION,
    InventoryPreset,
    PresetLocation,
    PresetStore,
    PresetsRefused,
    PresetsState,
    SyncPreset,
)
from namisync.db.settings import SemanticSettings


VOLUME = VolumeId("1234-ABCD", "NTFS")
OTHER = VolumeId("9876-FEDC", "exFAT")
OPTIONS = SemanticSettings(
    filters=FilterSet(("*.tmp", "Thumbs.db")),
    deletion_policy=DeletionPolicy.ADDITIVE,
    trash_on_update=False,
    preservation=PreservationPolicy(preserve_created=True),
    propagate_source_casing=True,
    verify_after_execute=True,
)


def _sync(name: str = "Photos", source: str = "Photos", target: str = "Backup\\Photos") -> SyncPreset:
    return SyncPreset(
        name, PresetLocation(VOLUME, source), PresetLocation(OTHER, target), OPTIONS,
    )


def _inventory(name: str = "Archive", root: str = "") -> InventoryPreset:
    return InventoryPreset(name, PresetLocation(OTHER, root))


# The canonical v1 bytes of one inventory preset, then a sync preset.
KNOWN_ANSWER = (
    b'{"presets":[{"kind":"inventory","name":"Archive","root":{"fs_type":"exFAT",'
    b'"relative_path":"","volume_serial":"9876-FEDC"}},{"kind":"sync",'
    b'"name":"Fotos \xc3\xa9t\xc3\xa9","options":{"deletion_policy":"additive",'
    b'"filters":["*.tmp","Thumbs.db"],"preserve_acl":false,"preserve_created":true,'
    b'"propagate_source_casing":true,"trash_on_update":false,'
    b'"verify_after_execute":true},"source":{"fs_type":"NTFS",'
    b'"relative_path":"Photos","volume_serial":"1234-ABCD"},"target":{"fs_type":'
    b'"exFAT","relative_path":"Backup\\\\Photos","volume_serial":"9876-FEDC"}}],'
    b'"schema_version":1}\n'
)


def test_reorder_preserves_other_slots_and_checks_current_names(tmp_path: Path) -> None:
    store = PresetStore(tmp_path / "presets.json")
    a, b, c = _sync("A"), _sync("B", source="Other"), _sync("C")
    x, y = _inventory("X"), _inventory("Y", root="Other")
    for preset in (a, x, b, y, c):
        store.add(preset)
    other = PresetStore(store.path)
    other.reorder("inventory", ("X", "Y"), 1, 0)
    previous = store.path.read_bytes()
    store.reorder("sync", ("A", "B", "C"), 0, 2)
    assert other.read().presets == (b, y, c, x, a)
    assert store.backup_path.read_bytes() == previous
    saved = store.path.read_bytes()
    for names in (("A", "B", "C"), ("b", "C", "A"), ("B", "C"), ("B", "B", "A")):
        with pytest.raises(PresetsRefused) as refused:
            other.reorder("sync", names, 0, 1)
        assert refused.value.reason == "order-changed"
        assert store.path.read_bytes() == saved
        assert store.backup_path.read_bytes() == previous


def test_known_answer_bytes_and_one_bak_generation(tmp_path: Path) -> None:
    store = PresetStore(tmp_path / "presets.json")
    store.add(_inventory())
    first = store.path.read_bytes()
    # The first save has no older document to keep, so the .bak is that save's.
    assert store.backup_path.read_bytes() == first
    store.add(_sync("Fotos été"))

    assert store.path.read_bytes() == KNOWN_ANSWER
    assert store.backup_path.read_bytes() == first
    assert sorted(path.name for path in tmp_path.iterdir()) == [
        "presets.json", "presets.json.bak",
    ]
    snapshot = store.read()
    assert snapshot.state is PresetsState.READY
    assert snapshot.version == PRESETS_SCHEMA_VERSION
    assert snapshot.presets == (_inventory(), _sync("Fotos été"))
    # No drive-letter text: locations are volume identity and relative path.
    assert b":\\\\" not in KNOWN_ANSWER and b'"C:' not in KNOWN_ANSWER


def test_rename_and_delete_keep_order_and_names_unique_ignoring_case(tmp_path: Path) -> None:
    store = PresetStore(tmp_path / "presets.json")
    store.add(_sync("Photos"))
    store.add(_inventory("Archive"))
    with pytest.raises(PresetsRefused) as taken:
        store.add(_inventory("PHOTOS"))
    assert taken.value.reason == "name-taken"
    with pytest.raises(PresetsRefused) as rename_taken:
        store.rename("archive", "photos")
    assert rename_taken.value.reason == "name-taken"

    assert store.rename("photos", "PHOTOS").name == "PHOTOS"
    assert [item.name for item in store.read().presets] == ["PHOTOS", "Archive"]
    before = store.path.read_bytes()
    store.rename("Archive", "Archive")  # unchanged: nothing written
    assert store.path.read_bytes() == before
    store.delete("photos")
    assert store.read().presets == (_inventory("Archive"),)
    with pytest.raises(PresetsRefused) as missing:
        store.delete("Photos")
    assert missing.value.reason == "not-found"


@pytest.mark.parametrize(
    "name",
    ("", "x" * 65, " leading", "trailing ", "tab\there", "line\nbreak", "\x7f", 5, None),
)
def test_preset_names_are_one_to_sixty_four_characters_without_controls(name: object) -> None:
    with pytest.raises(PresetsRefused) as refused:
        _inventory(name)  # type: ignore[arg-type]
    assert refused.value.reason == "name-invalid"


def test_sixty_four_characters_and_thirty_two_presets_are_the_limits(tmp_path: Path) -> None:
    store = PresetStore(tmp_path / "presets.json")
    for index in range(MAX_PRESETS):
        store.add(_inventory(f"{index:02d}" + "é" * 62))
    with pytest.raises(PresetsRefused) as limit:
        store.add(_inventory("one more"))
    assert limit.value.reason == "limit"
    assert len(store.read().presets) == MAX_PRESETS


def test_the_derived_byte_ceiling_holds_the_longest_presets() -> None:
    long_path = "\\".join(["\U0001f600" * 60 + "\u4e00" * 100] * 100)[:32_000]
    long_path = long_path.rstrip("\\")
    location = PresetLocation(VolumeId("s" * 260, "f" * 260), long_path)
    options = SemanticSettings(filters=FilterSet(tuple("\"" * 254 + f"{i:02d}" for i in range(64))))
    presets = tuple(
        SyncPreset(f"{index:02d}" + "\"" * 62, location, location, options)
        for index in range(MAX_PRESETS)
    )
    encoded = presets_module._encode(presets)
    assert len(encoded) <= PRESETS_MAX_BYTES


def test_a_newer_version_is_refused_and_left_byte_identical(tmp_path: Path) -> None:
    path = tmp_path / "presets.json"
    newer = b'{"presets":[{"kind":"future"}],"schema_version":2,"extra":true}\n'
    path.write_bytes(newer)
    store = PresetStore(path)

    snapshot = store.read()
    assert snapshot.state is PresetsState.NEWER_VERSION
    assert snapshot.presets == () and snapshot.version == 2
    for change in (
        lambda: store.add(_inventory()),
        lambda: store.rename("a", "b"),
        lambda: store.delete("a"),
    ):
        with pytest.raises(PresetsRefused) as refused:
            change()
        assert refused.value.reason == "newer-version"
    with pytest.raises(PresetsRefused) as aside:
        store.set_aside()
    assert aside.value.reason == "not-damaged"

    assert path.read_bytes() == newer
    assert [item.name for item in tmp_path.iterdir()] == ["presets.json"]


DAMAGED = (
    b"",
    b"\xff\xfe not utf-8",
    b"{not json",
    b"[]",
    b'{"presets":[],"schema_version":true}',
    b'{"presets":[],"schema_version":0}',
    b'{"presets":[],"schema_version":1,"schema_version":1}',
    b'{"presets":[],"schema_version":1,"extra":1}',
    b'{"presets":[{"kind":"inventory","name":"A","root":{"fs_type":"NTFS",'
    b'"relative_path":"C:\\\\x","volume_serial":"1"}}],"schema_version":1}',
    b'{"presets":[{"kind":"inventory","name":"A","root":{"fs_type":"NTFS",'
    b'"relative_path":"a/b","volume_serial":"1"}}],"schema_version":1}',
    b'{"presets":[{"kind":"inventory","name":"A","root":{"fs_type":"NTFS",'
    b'"relative_path":"","volume_serial":"1"}},{"kind":"inventory","name":"a",'
    b'"root":{"fs_type":"NTFS","relative_path":"","volume_serial":"1"}}],'
    b'"schema_version":1}',
    # Hostile documents that fail outside JSONDecodeError: nesting past the
    # recursion limit, and integers past Python's 4,300-digit limit.
    pytest.param(b"[" * 200_000 + b"]" * 200_000, id="deep-nesting"),
    pytest.param(
        b'{"presets":' + b"[" * 200_000 + b"]" * 200_000 + b',"schema_version":1}',
        id="deep-nesting-in-presets",
    ),
    pytest.param(
        b'{"presets":[],"schema_version":' + b"9" * 5_000 + b"}", id="huge-int-version",
    ),
    pytest.param(
        b'{"presets":[' + b"1" * 5_000 + b'],"schema_version":1}', id="huge-int-in-presets",
    ),
)


@pytest.mark.parametrize("payload", DAMAGED)
def test_a_damaged_file_refuses_saves_until_its_one_explicit_recovery(
    tmp_path: Path, payload: bytes,
) -> None:
    path = tmp_path / "presets.json"
    store = PresetStore(path)
    store.add(_inventory("Kept"))
    good = path.read_bytes()
    path.write_bytes(payload)

    assert store.read().state is PresetsState.DAMAGED
    with pytest.raises(PresetsRefused) as refused:
        store.add(_inventory())
    assert refused.value.reason == "damaged"
    assert path.read_bytes() == payload
    assert store.backup_path.read_bytes() == good

    aside = store.set_aside()
    assert aside.parent == tmp_path and aside.name.startswith("presets.json.damaged-")
    assert aside.read_bytes() == payload
    assert not path.exists()
    assert store.read() == presets_module.PresetsSnapshot(PresetsState.READY)
    # The last good generation stays in the .bak; a save after recovery keeps it.
    store.add(_inventory("Fresh"))
    assert store.backup_path.read_bytes() == good
    with pytest.raises(PresetsRefused) as again:
        store.set_aside()
    assert again.value.reason == "not-damaged"


def test_a_read_stops_one_byte_past_the_ceiling(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "presets.json"
    store = PresetStore(path)
    store.add(_inventory())
    size = len(path.read_bytes())
    monkeypatch.setattr(presets_module, "PRESETS_MAX_BYTES", size)
    assert store.read().state is PresetsState.READY
    monkeypatch.setattr(presets_module, "PRESETS_MAX_BYTES", size - 1)
    assert store.read().state is PresetsState.DAMAGED


def test_the_step_table_covers_every_supported_version() -> None:
    assert set(PRESETS_MIGRATION_STEPS) == set(
        range(PRESETS_OLDEST_VERSION, PRESETS_SCHEMA_VERSION)
    )


def _step_to_two(document: dict) -> dict:
    # An injected step: version 2 marks every name.
    return {
        "presets": [{**item, "name": item["name"] + " (2)"} for item in document["presets"]],
        "schema_version": 2,
    }


def test_an_injected_step_migrates_on_read_and_a_save_keeps_the_old_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "presets.json"
    path.write_bytes(KNOWN_ANSWER)
    monkeypatch.setattr(presets_module, "PRESETS_SCHEMA_VERSION", 2)
    monkeypatch.setattr(presets_module, "PRESETS_MIGRATION_STEPS", {1: _step_to_two})
    store = PresetStore(path)

    snapshot = store.read()
    assert snapshot.state is PresetsState.READY and snapshot.version == 1
    assert [item.name for item in snapshot.presets] == ["Archive (2)", "Fotos été (2)"]
    assert path.read_bytes() == KNOWN_ANSWER  # a read never rewrites

    store.add(_inventory("New"))

    kept = tmp_path / "presets.json.v1.bak"
    assert kept.read_bytes() == KNOWN_ANSWER
    assert store.backup_path.read_bytes() == KNOWN_ANSWER
    document = json.loads(path.read_bytes())
    assert document["schema_version"] == 2
    assert [item["name"] for item in document["presets"]] == [
        "Archive (2)", "Fotos été (2)", "New",
    ]
    # Now current: the next save rewrites nothing older and keeps no more copies.
    store.delete("New")
    assert sorted(item.name for item in tmp_path.iterdir()) == [
        "presets.json", "presets.json.bak", "presets.json.v1.bak",
    ]


def test_a_failing_step_reads_as_damaged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "presets.json"
    path.write_bytes(KNOWN_ANSWER)
    monkeypatch.setattr(presets_module, "PRESETS_SCHEMA_VERSION", 2)
    monkeypatch.setattr(
        presets_module, "PRESETS_MIGRATION_STEPS",
        {1: lambda document: {**document, "schema_version": 3}},
    )
    assert PresetStore(path).read().state is PresetsState.DAMAGED


def test_every_spelling_of_the_folder_names_one_mutex(tmp_path: Path) -> None:
    folder = tmp_path / "Folder"
    folder.mkdir()
    plain = PresetStore(folder / "presets.json").mutex_name()
    spellings = [
        "\\\\?\\" + str(folder / "presets.json"),
        str(tmp_path / "folder" / "PRESETS.JSON"),
    ]
    drive, rest = os.path.splitdrive(str(folder))
    if len(drive) == 2 and Path(f"\\\\localhost\\{drive[0]}$\\").exists():
        spellings.append(f"\\\\localhost\\{drive[0]}${rest}\\presets.json")
    for spelled in spellings:
        assert PresetStore(spelled).mutex_name() == plain, spelled


# --- real processes --------------------------------------------------------------


def _hold_at(path: str, point: str, entered, reached, migrate: bool) -> None:
    """Save one preset and stop at ``point``, waiting to be killed there."""

    import time

    import namisync.db.presets as presets
    import namisync.db.settings as settings

    if migrate:
        presets.PRESETS_SCHEMA_VERSION = 2
        presets.PRESETS_MIGRATION_STEPS = {1: _step_to_two}
    calls = {"write": 0, "replace": 0, "fsync": 0, "rename": 0}

    def hold() -> None:
        reached.set()
        entered.set()
        time.sleep(120)

    def counted(kind: str, wrapped, before: str, after: str | None = None):
        def call(*args, **kwargs):
            calls[kind] += 1
            if point == f"{before}{calls[kind]}":
                hold()
            result = wrapped(*args, **kwargs)
            if after is not None and point == f"{after}{calls[kind]}":
                hold()
            return result
        return call

    presets._atomic_write = counted("write", presets._atomic_write, "before-write-")
    settings._replace_file = counted(
        "replace", settings._replace_file, "before-replace-", "after-replace-",
    )
    settings.os.fsync = counted("fsync", settings.os.fsync, "before-fsync-")
    presets.os.rename = counted("rename", presets.os.rename, "before-rename-", "after-rename-")
    presets.PresetStore(path).add(_inventory("New"))
    entered.set()  # the save finished without reaching ``point``
    time.sleep(120)


SAVE_POINTS = (
    "before-write-1", "before-fsync-1", "before-replace-1", "after-replace-1",
    "before-write-2", "before-fsync-2", "before-replace-2", "after-replace-2",
)


@pytest.mark.parametrize(
    ("scenario", "point"),
    [("existing", point) for point in SAVE_POINTS]
    + [("first", point) for point in SAVE_POINTS]
    + [("migrate", point) for point in (
        "before-fsync-1", "before-rename-1", "after-rename-1",
        "before-replace-1", "after-replace-1", "before-replace-2", "after-replace-2",
    )],
)
def test_a_kill_at_any_point_of_a_save_leaves_the_old_or_new_file_and_a_valid_bak(
    tmp_path: Path, scenario: str, point: str,
) -> None:
    path = tmp_path / "presets.json"
    store = PresetStore(path)
    if scenario == "migrate":
        path.write_bytes(KNOWN_ANSWER)
        store.backup_path.write_bytes(KNOWN_ANSWER)
    elif scenario == "existing":
        store.add(_inventory("One"))
        store.add(_inventory("Two"))
    old = path.read_bytes() if path.exists() else None
    old_bak = store.backup_path.read_bytes() if store.backup_path.exists() else None

    context = multiprocessing.get_context("spawn")
    entered, reached = context.Event(), context.Event()
    child = context.Process(
        target=_hold_at, args=(str(path), point, entered, reached, scenario == "migrate"),
    )
    child.start()
    try:
        assert entered.wait(60), "the child never got going"
        assert reached.is_set(), f"the save never passed {point}"
    finally:
        child.kill()
        child.join(30)

    now = path.read_bytes() if path.exists() else None
    if now is not None and now != old:
        document = json.loads(now)
        assert document["presets"][-1]["name"] == "New"
        assert document["schema_version"] == (2 if scenario == "migrate" else 1)
    # The .bak, once there is one, is a whole document: the old file or its own.
    bak = store.backup_path.read_bytes() if store.backup_path.exists() else None
    if scenario == "first":
        # No older document: the .bak is the new one, written before the file.
        assert now is None or bak == now
        assert bak is None or json.loads(bak)["presets"][-1]["name"] == "New"
    else:
        assert bak in (old_bak, old)
        assert presets_module._decode(bak).state is PresetsState.READY
    if scenario == "migrate" and (tmp_path / "presets.json.v1.bak").exists():
        assert (tmp_path / "presets.json.v1.bak").read_bytes() == KNOWN_ANSWER
    if scenario == "migrate" and now != old:
        assert (tmp_path / "presets.json.v1.bak").read_bytes() == KNOWN_ANSWER
    # The killed child's mutex is abandoned, not lost: the next save proceeds.
    if scenario != "migrate":
        PresetStore(path, mutex_timeout_seconds=10).add(_inventory("After"))
        assert store.read().presets[-1].name == "After"


def _held_save(path: str, entered, release, results) -> None:
    import namisync.db.presets as presets

    original = presets._atomic_write

    def held(target, payload) -> None:
        entered.set()
        if not release.wait(30):
            raise TimeoutError("the test did not release the first saver")
        original(target, payload)

    presets._atomic_write = held
    try:
        presets.PresetStore(path).add(_inventory("First"))
        results.put(("first", None))
    except BaseException as error:
        results.put(("first", repr(error)))


def _plain_save(path: str, started, done, results) -> None:
    import namisync.db.presets as presets

    started.set()
    try:
        presets.PresetStore(path).add(_inventory("Second"))
        done.set()
        results.put(("second", None))
    except BaseException as error:
        results.put(("second", repr(error)))


def test_two_processes_save_one_after_the_other_under_the_mutex(tmp_path: Path) -> None:
    context = multiprocessing.get_context("spawn")
    entered, release, started, done = (context.Event() for _ in range(4))
    results = context.Queue()
    path = str(tmp_path / "presets.json")
    first = context.Process(target=_held_save, args=(path, entered, release, results))
    second = context.Process(target=_plain_save, args=(path, started, done, results))

    first.start()
    assert entered.wait(60)
    second.start()
    assert started.wait(60)
    # The second saver waits on the mutex the first holds after its reread.
    assert not done.wait(2)
    release.set()
    outcomes = dict(results.get(timeout=60) for _ in range(2))
    first.join(30)
    second.join(30)

    assert outcomes == {"first": None, "second": None}
    assert [process.exitcode for process in (first, second)] == [0, 0]
    assert [item.name for item in PresetStore(path).read().presets] == ["First", "Second"]


def _many_saves(path: str, prefix: str, count: int, results) -> None:
    import namisync.db.presets as presets

    problems = []
    for index in range(count):
        try:
            presets.PresetStore(path).add(_inventory(f"{prefix}{index}"))
        except BaseException as error:
            problems.append(repr(error))
    results.put((prefix, problems))


def test_concurrent_savers_lose_no_preset(tmp_path: Path) -> None:
    context = multiprocessing.get_context("spawn")
    results = context.Queue()
    path = str(tmp_path / "presets.json")
    # One saver spells the folder ``\\?\``: still one mutex.
    savers = [
        context.Process(target=_many_saves, args=(spelled, prefix, 15, results))
        for spelled, prefix in ((path, "a"), ("\\\\?\\" + path, "b"))
    ]
    for saver in savers:
        saver.start()
    outcomes = dict(results.get(timeout=120) for _ in savers)
    for saver in savers:
        saver.join(30)

    assert outcomes == {"a": [], "b": []}
    names = {item.name for item in PresetStore(path).read().presets}
    assert names == {f"{prefix}{index}" for prefix in "ab" for index in range(15)}
