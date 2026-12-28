from __future__ import annotations

import ctypes
import io
import json
import multiprocessing
import os
from ctypes import wintypes
from pathlib import Path

import pytest

import namisync.db.settings as settings_module

from namisync.core.planning import (
    DeletionPolicy,
    FilterSet,
    PreservationPolicy,
    policy_fingerprint,
)
from namisync.db.settings import (
    SETTINGS_MAX_BYTES,
    SemanticSettings,
    SemanticSettingsPatch,
    SemanticSettingsStore,
    SettingsFormatError,
)


def _delayed_filter_commit(
    path: str,
    entered,
    release,
    results,
) -> None:
    import namisync.db.settings as settings_module

    original_write = settings_module._atomic_write

    def delayed_write(target, payload) -> None:
        entered.set()
        if not release.wait(10):
            raise TimeoutError("test did not release delayed settings writer")
        original_write(target, payload)

    settings_module._atomic_write = delayed_write
    try:
        value = SemanticSettingsStore(path).commit(
            SemanticSettingsPatch(filters=FilterSet(("*.tmp",)))
        )
        results.put(("filter", value.filters.patterns, value.deletion_policy.value))
    except BaseException as error:
        results.put(("error", type(error).__name__, str(error)))


def _own_field_commits(path: str, field: str, count: int, results) -> None:
    # A fresh store per commit, as each CLI process builds one. Before each
    # commit the field must still hold this writer's last value: anything else
    # is a lost update. A store naming another mutex commits unserialized,
    # the cause of one. Ends with the field at (count - 1) % 2 == 0.
    problems = []
    last = None
    plain = SemanticSettingsStore(path).mutex_name
    for index in range(count):
        try:
            if last is not None:
                current = _field(SemanticSettingsStore(path).read(), field)
                if current != last:
                    problems.append(f"{field} reverted to {current}")
            store = SemanticSettingsStore(path)
            if store.mutex_name != plain:
                problems.append(f"unserialized under {store.path}")
            store.commit(SemanticSettingsPatch(**{field: index % 2 == 0}))
            last = index % 2 == 0
        except BaseException as error:
            problems.append(f"{type(error).__name__}: {error}")
    results.put(("writer", field, len(problems), problems[:5]))


def _field(settings: SemanticSettings, field: str) -> bool:
    if field.startswith("preserve_"):
        return getattr(settings.preservation, field)
    return getattr(settings, field)


def _fresh_store_reads(path: str, plain: str, mutex: str, stop, results) -> None:
    # A fresh store per read: each must name the plain spelling and mutex,
    # and read the filter sentinel whole.
    reads = 0
    problems = []
    while not stop.is_set():
        try:
            store = SemanticSettingsStore(path)
            if str(store.path) != plain or store.mutex_name != mutex:
                problems.append(f"spelled {store.path}")
            patterns = store.read().filters.patterns
            if patterns != ("*.sentinel",):
                problems.append(f"read filters {patterns}")
        except BaseException as error:
            problems.append(f"{type(error).__name__}: {error}")
        reads += 1
    results.put(("reader", reads, len(problems), problems[:5]))


def _deletion_commit(path: str, started, results) -> None:
    started.set()
    try:
        value = SemanticSettingsStore(path).commit(
            SemanticSettingsPatch(deletion_policy=DeletionPolicy.ADDITIVE)
        )
        results.put(("deletion", value.filters.patterns, value.deletion_policy.value))
    except BaseException as error:
        results.put(("error", type(error).__name__, str(error)))


def test_semantic_settings_round_trip_and_capture_immutable_options(
    tmp_path: Path,
) -> None:
    store = SemanticSettingsStore(tmp_path / "settings.json")
    original = store.read()
    captured_options = original.to_sync_options()
    captured_fingerprint = policy_fingerprint(captured_options)

    updated = store.commit(
        SemanticSettingsPatch(
            filters=FilterSet(("*.bak", "*.tmp")),
            deletion_policy=DeletionPolicy.ADDITIVE,
            trash_on_update=False,
            preservation=PreservationPolicy(
                preserve_ads=True,
                preserve_created=False,
                preserve_acl=True,
            ),
            propagate_source_casing=True,
        )
    )

    assert store.read() == updated
    assert captured_options == original.to_sync_options()
    assert policy_fingerprint(captured_options) == captured_fingerprint
    assert policy_fingerprint(updated.to_sync_options()) != captured_fingerprint


def test_setup_defaults_partial_preservation_and_verification_round_trip(tmp_path: Path) -> None:
    store = SemanticSettingsStore(tmp_path / "settings.json")
    original = store.commit(SemanticSettingsPatch(
        preservation=PreservationPolicy(True, True, False),
    ))
    first = store.commit(SemanticSettingsPatch(preserve_created=False))
    second = store.commit(SemanticSettingsPatch(preserve_acl=True, verify_after_execute=True))
    assert first.preservation == PreservationPolicy(True, False, False)
    assert second.preservation == PreservationPolicy(True, False, True)
    assert second.verify_after_execute is True
    assert store.read() == second
    assert original.to_sync_options().preservation == PreservationPolicy(True, True, False)
    assert json.loads(store.path.read_text(encoding="utf-8"))["schema_version"] == 4


@pytest.mark.parametrize("value", [0, 1, "true"])
def test_setup_defaults_new_switches_require_exact_bools(value: object) -> None:
    for field in ("verify_after_execute", "preserve_created", "preserve_acl"):
        with pytest.raises(TypeError, match="bool"):
            SemanticSettingsPatch(**{field: value})
    with pytest.raises(TypeError, match="bool"):
        SemanticSettings(verify_after_execute=value)  # type: ignore[arg-type]


def test_setup_defaults_reject_full_and_partial_preservation() -> None:
    with pytest.raises(ValueError, match="combined"):
        SemanticSettingsPatch(preservation=PreservationPolicy(), preserve_acl=True)


def test_old_settings_schema_is_refused_without_rewrite(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    payload = json.loads(settings_module._encode_settings(SemanticSettings()))
    payload["schema_version"] = 1
    payload.pop("verify_after_execute")
    original = json.dumps(payload).encode("utf-8")
    path.write_bytes(original)
    store = SemanticSettingsStore(path)
    with pytest.raises(SettingsFormatError):
        store.read()
    with pytest.raises(SettingsFormatError):
        store.commit(SemanticSettingsPatch(verify_after_execute=True))
    assert path.read_bytes() == original


@pytest.mark.parametrize("original", [
    b'{"schema_version":' + b"9" * 5_000 + b"}",
    b"[" * 40_000 + b"]" * 40_000,
], ids=["integer", "nesting"])
def test_settings_decoder_limits_are_malformed_without_rewrite(tmp_path: Path, original: bytes) -> None:
    store = SemanticSettingsStore(tmp_path / "settings.json")
    store.path.write_bytes(original)

    with pytest.raises(SettingsFormatError):
        store.read()
    with pytest.raises(SettingsFormatError):
        store.commit(SemanticSettingsPatch(verify_after_execute=True))
    assert store.path.read_bytes() == original


def test_semantic_settings_reject_hidden_mirror_and_bad_schema(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="mirror"):
        SemanticSettings(deletion_policy=DeletionPolicy.MIRROR)

    path = tmp_path / "settings.json"
    path.write_text(
        '{"deletion_policy":"trash","filters":[],"preservation":'
        '{"preserve_acl":false,"preserve_ads":false,"preserve_created":true},'
        '"propagate_source_casing":false,"schema_version":999,'
        '"trash_on_update":true,"verify_after_execute":false}',
        encoding="utf-8",
    )
    with pytest.raises(SettingsFormatError, match="unsupported"):
        SemanticSettingsStore(path).read()

    with pytest.raises(ValueError, match="mirror"):
        SemanticSettingsStore(tmp_path / "mirror-settings.json").commit(
            SemanticSettingsPatch(deletion_policy=DeletionPolicy.MIRROR)
        )


def test_settings_upgrade_only_on_change_and_validate_the_pair_under_lock(tmp_path):
    store = SemanticSettingsStore(tmp_path / "settings.json")
    old = {
        "schema_version": 2, "deletion_policy": "additive", "filters": ["*.tmp"],
        "preservation": {"preserve_ads": False, "preserve_created": True, "preserve_acl": False},
        "propagate_source_casing": False, "trash_on_update": True, "verify_after_execute": True,
    }
    raw = json.dumps(old).encode()
    store.path.write_bytes(raw)
    assert (store.read().all_details_days, store.read().changes_days) == (30, 365)
    assert store.path.read_bytes() == raw
    saved = store.commit(SemanticSettingsPatch(changes_days=18250))
    assert saved.verify_after_execute and saved.filters.patterns == ("*.tmp",)
    current = json.loads(store.path.read_bytes())
    assert current == dict(old, schema_version=4, all_details_days=30, changes_days=18250, auto_prune=False)
    v3 = dict(old, schema_version=3, all_details_days=30, changes_days=18250)
    store.path.write_text(json.dumps(v3))
    assert store.read() == saved and not saved.auto_prune
    store.commit(SemanticSettingsPatch(all_details_days=18250))
    with pytest.raises(ValueError, match="changes_days"):
        store.commit(SemanticSettingsPatch(changes_days=18249))
    assert store.read().changes_days == 18250
    for invalid in (
        dict(old, changes_days=365), dict(old, schema_version=3), dict(current, extra=1),
        dict(current, all_details_days=True), dict(current, changes_days=18251),
        dict(current, all_details_days=0), dict(current, changes_days=30.0),
        dict(current, changes_days=29), dict(current, auto_prune=1),
    ):
        store.path.write_text(json.dumps(invalid))
        with pytest.raises(SettingsFormatError):
            store.read()


@pytest.mark.parametrize("key", ["all_details_days", "changes_days"])
def test_shortening_revokes_consent_in_the_same_save(tmp_path, key):
    first = SemanticSettingsStore(tmp_path / "settings.json")
    second = SemanticSettingsStore(first.path)
    assert not first.read().auto_prune
    assert first.set_auto_prune((30, 365)).auto_prune
    days = getattr(first.read(), key)
    assert second.commit(SemanticSettingsPatch(**{key: days + 1})).auto_prune
    assert first.commit(SemanticSettingsPatch(verify_after_execute=True)).auto_prune
    assert not second.commit(SemanticSettingsPatch(**{key: days - 1})).auto_prune
    assert not first.set_auto_prune((30, 365)).auto_prune
    assert not second.read().auto_prune


@pytest.mark.parametrize("schema_version", [True, 1.0, "1"])
def test_semantic_settings_schema_version_requires_an_exact_integer(
    tmp_path: Path,
    schema_version: object,
) -> None:
    path = tmp_path / "settings.json"
    path.write_text(
        json.dumps(
            {
                "schema_version": schema_version,
                "filters": [],
                "deletion_policy": "trash",
                "trash_on_update": True,
                "preservation": {
                    "preserve_ads": False,
                    "preserve_created": True,
                    "preserve_acl": False,
                },
                "propagate_source_casing": False,
                "verify_after_execute": False,
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(SettingsFormatError, match="unsupported"):
        SemanticSettingsStore(path).read()


def test_semantic_settings_reject_duplicate_json_keys(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    path.write_text(
        '{"schema_version":1,"schema_version":1,"filters":[],'
        '"deletion_policy":"trash","trash_on_update":true,'
        '"preservation":{"preserve_ads":false,"preserve_created":true,'
        '"preserve_acl":false},"propagate_source_casing":false}',
        encoding="utf-8",
    )

    with pytest.raises(SettingsFormatError, match="duplicate"):
        SemanticSettingsStore(path).read()


def test_settings_read_admits_exact_byte_limit_and_rejects_n_plus_one_before_json(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "settings.json"
    calls: list[int] = []
    decoded = {
        "schema_version": 2,
        "filters": [],
        "deletion_policy": "trash",
        "trash_on_update": True,
        "preservation": {
            "preserve_ads": False,
            "preserve_created": True,
            "preserve_acl": False,
        },
        "propagate_source_casing": False,
        "verify_after_execute": False,
    }

    def accepted_loads(payload: str, **_kwargs):
        calls.append(len(payload))
        return decoded

    path.write_bytes(b" " * SETTINGS_MAX_BYTES)
    monkeypatch.setattr(settings_module.json, "loads", accepted_loads)
    assert SemanticSettingsStore(path).read() == SemanticSettings()
    assert calls == [SETTINGS_MAX_BYTES]

    path.write_bytes(b" " * (SETTINGS_MAX_BYTES + 1))

    def forbidden_loads(*_args, **_kwargs):
        raise AssertionError("oversized settings must not reach json.loads")

    monkeypatch.setattr(settings_module.json, "loads", forbidden_loads)
    with pytest.raises(SettingsFormatError, match="document byte limit"):
        SemanticSettingsStore(path).read()


def test_settings_filter_decode_rejects_n_plus_one_before_filter_construction(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "settings.json"
    payload = {
        "schema_version": 2,
        "filters": [str(index) for index in range(65)],
        "deletion_policy": "trash",
        "trash_on_update": True,
        "preservation": {
            "preserve_ads": False,
            "preserve_created": True,
            "preserve_acl": False,
        },
        "propagate_source_casing": False,
        "verify_after_execute": False,
    }
    path.write_text(json.dumps(payload), encoding="utf-8")

    def forbidden_filter(*_args, **_kwargs):
        raise AssertionError("excess filters must not construct FilterSet")

    monkeypatch.setattr(settings_module, "FilterSet", forbidden_filter)
    with pytest.raises(SettingsFormatError, match="pattern limit"):
        SemanticSettingsStore(path).read()


def test_settings_derived_document_limit_is_attained_by_the_writer() -> None:
    patterns = tuple(
        "".join(chr(1 + ((index >> bit) & 1)) for bit in range(6))
        + (chr(1) * 250)
        for index in range(64)
    )
    settings = SemanticSettings(
        filters=FilterSet(patterns), all_details_days=18250, changes_days=18250,
        deletion_policy=DeletionPolicy.ADDITIVE,
        trash_on_update=False,
        preservation=PreservationPolicy(
            preserve_ads=False,
            preserve_created=False,
            preserve_acl=False,
        ),
        propagate_source_casing=False,
    )

    assert sum(len(pattern.encode("utf-8")) for pattern in patterns) == 16_384
    assert len(settings_module._encode_settings(settings)) == SETTINGS_MAX_BYTES


def test_settings_commit_revalidates_a_forged_exact_patch_before_locking(
    tmp_path: Path,
) -> None:
    patch = SemanticSettingsPatch()
    object.__setattr__(patch, "trash_on_update", 1)

    with pytest.raises(TypeError, match="trash_on_update"):
        SemanticSettingsStore(tmp_path / "settings.json").commit(patch)


def test_semantic_settings_reject_aliasable_contract_values() -> None:
    class FilterSubclass(FilterSet):
        pass

    class PatchSubclass(SemanticSettingsPatch):
        pass

    with pytest.raises(TypeError, match="FilterSet"):
        SemanticSettings(filters=FilterSubclass())
    with pytest.raises(TypeError, match="SemanticSettingsPatch"):
        SemanticSettingsStore("settings.json").commit(PatchSubclass())


def test_concurrent_semantic_commits_reread_under_named_mutex(
    tmp_path: Path,
) -> None:
    context = multiprocessing.get_context("spawn")
    entered = context.Event()
    release = context.Event()
    started = context.Event()
    results = context.Queue()
    path = str(tmp_path / "settings.json")
    first = context.Process(
        target=_delayed_filter_commit,
        args=(path, entered, release, results),
    )
    second = context.Process(
        target=_deletion_commit,
        args=(path, started, results),
    )

    first.start()
    assert entered.wait(10)
    second.start()
    assert started.wait(10)
    release.set()
    first.join(10)
    second.join(10)

    assert first.exitcode == 0
    assert second.exitcode == 0
    outcomes = {results.get(timeout=2)[0], results.get(timeout=2)[0]}
    assert outcomes == {"filter", "deletion"}
    assert SemanticSettingsStore(path).read() == SemanticSettings(
        filters=FilterSet(("*.tmp",)),
        deletion_policy=DeletionPolicy.ADDITIVE,
    )


# M2-B18: a read and a replacement of settings.json must not fail each other.


def test_a_commit_replaces_the_file_while_a_read_holds_it_open(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = SemanticSettingsStore(tmp_path / "settings.json")
    store.commit(SemanticSettingsPatch(trash_on_update=False))
    original = store.path.read_bytes()
    real_open = io.open
    committed: list[SemanticSettings] = []

    def open_then_commit(*args, **kwargs):
        stream = real_open(*args, **kwargs)
        if committed:
            return stream
        committed.append(SemanticSettings())
        try:
            # The read's stream is open: a commit replaces the file now.
            committed[0] = store.commit(SemanticSettingsPatch(trash_on_update=True))
        except BaseException:
            stream.close()
            raise
        return stream

    with monkeypatch.context() as patched:
        patched.setattr(io, "open", open_then_commit)
        held = store.read()

    # The open read finished the whole document it opened; the name is the new one.
    assert held == SemanticSettings(trash_on_update=False)
    assert committed == [SemanticSettings(trash_on_update=True)]
    assert store.path.read_bytes() != original
    assert store.read() == SemanticSettings(trash_on_update=True)
    assert [path.name for path in tmp_path.iterdir()] == ["settings.json"]


def test_a_read_shares_the_file_with_a_replacement_in_progress(tmp_path: Path) -> None:
    # A replacement renames over the file with delete access (inferred: the
    # rename's own open). A read must not fail with a sharing violation then.
    store = SemanticSettingsStore(tmp_path / "settings.json")
    store.commit(SemanticSettingsPatch(preserve_acl=True))
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.argtypes = (
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
        wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
    )
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    # DELETE access, sharing read, write and delete; open existing.
    handle = kernel32.CreateFileW(str(store.path), 0x00010000, 7, None, 3, 0, None)
    assert handle != ctypes.c_void_p(-1).value, ctypes.get_last_error()
    try:
        assert store.read() == SemanticSettings(
            preservation=PreservationPolicy(preserve_acl=True)
        )
    finally:
        kernel32.CloseHandle(handle)


def test_a_reader_that_does_not_share_delete_still_fails_the_save_truthfully(
    tmp_path: Path,
) -> None:
    # Outside NamiSync's reads nothing changes: the save fails with the
    # replacement's own error and the old document stays whole.
    store = SemanticSettingsStore(tmp_path / "settings.json")
    store.commit(SemanticSettingsPatch(trash_on_update=False))
    original = store.path.read_bytes()

    with store.path.open("rb"):
        with pytest.raises(PermissionError, match=r"\[WinError 5\] Access is denied"):
            store.commit(SemanticSettingsPatch(trash_on_update=True))

    assert store.path.read_bytes() == original
    assert [path.name for path in tmp_path.iterdir()] == ["settings.json"]


def test_a_volume_without_posix_rename_still_publishes_atomically(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # exFAT and similar volumes refuse the POSIX rename; os.replace publishes.
    # An unknown information class makes the rename fail the same way here.
    replaced: list[tuple[str, str]] = []
    real_replace = settings_module.os.replace

    def recorded_replace(source, target) -> None:
        replaced.append((Path(source).name, Path(target).name))
        real_replace(source, target)

    monkeypatch.setattr(settings_module, "_FILE_RENAME_INFO_EX_CLASS", 0x7FFF)
    monkeypatch.setattr(settings_module.os, "replace", recorded_replace)
    store = SemanticSettingsStore(tmp_path / "settings.json")

    assert store.commit(SemanticSettingsPatch(verify_after_execute=True)) == (
        SemanticSettings(verify_after_execute=True)
    )
    assert store.commit(SemanticSettingsPatch(verify_after_execute=False)) == (
        SemanticSettings()
    )
    assert [target for _source, target in replaced] == ["settings.json"] * 2
    assert store.read() == SemanticSettings()
    assert [path.name for path in tmp_path.iterdir()] == ["settings.json"]


def test_a_store_spells_one_settings_file_one_way(tmp_path: Path) -> None:
    # Every spelling of one file gives one path and one mutex name, so their
    # commits serialize, and none of them opens the file to find it.
    (tmp_path / "Folder").mkdir()
    plain = SemanticSettingsStore(tmp_path / "Folder" / "settings.json")
    for spelled in (
        "\\\\?\\" + str(tmp_path / "Folder" / "settings.json"),
        str(tmp_path / "folder" / "SETTINGS.JSON"),
        str(tmp_path / "Folder" / "." / "settings.json."),
    ):
        store = SemanticSettingsStore(spelled)
        assert os.path.normcase(str(store.path)) == os.path.normcase(str(plain.path))
        assert store.mutex_name == plain.mutex_name


def test_fresh_stores_beside_a_hot_writer_keep_one_spelling_and_read_whole_values(
    tmp_path: Path,
) -> None:
    # Real processes. A store built while a save replaces the file must not
    # resolve the replaced file (``$Extend\$Deleted``, a ``\\?\`` spelling):
    # that read the defaults, or named another mutex. Every read is whole.
    context = multiprocessing.get_context("spawn")
    stop = context.Event()
    results = context.Queue()
    path = str(tmp_path / "settings.json")
    store = SemanticSettingsStore(path)
    store.commit(SemanticSettingsPatch(filters=FilterSet(("*.sentinel",))))
    readers = [
        context.Process(
            target=_fresh_store_reads,
            args=(path, str(store.path), store.mutex_name, stop, results),
        )
        for _ in range(2)
    ]
    writer = context.Process(
        target=_own_field_commits, args=(path, "trash_on_update", 300, results),
    )
    for reader in readers:
        reader.start()
    writer.start()
    try:
        outcomes = [results.get(timeout=120)]
    finally:
        stop.set()
    outcomes += [results.get(timeout=60) for _ in readers]
    for process in (writer, *readers):
        process.join(60)

    assert [process.exitcode for process in (writer, *readers)] == [0, 0, 0]
    assert all(outcome[1] > 0 for outcome in outcomes if outcome[0] == "reader")
    assert [outcome[2] for outcome in outcomes] == [0, 0, 0], outcomes
    assert SemanticSettingsStore(path).read() == SemanticSettings(
        filters=FilterSet(("*.sentinel",)), trash_on_update=False,
    )


def test_concurrent_writers_of_different_fields_lose_no_update(
    tmp_path: Path,
) -> None:
    # Real processes, a fresh store per commit: all serialize under one mutex,
    # so no field ever reverts and the file ends with every writer's last value.
    context = multiprocessing.get_context("spawn")
    results = context.Queue()
    path = str(tmp_path / "settings.json")
    SemanticSettingsStore(path).commit(SemanticSettingsPatch())
    fields = (
        "trash_on_update", "verify_after_execute", "preserve_acl",
        "propagate_source_casing",
    )
    writers = [
        context.Process(
            target=_own_field_commits,
            # One writer spells the path ``\\?\``: still the same mutex.
            args=("\\\\?\\" + path if field == "verify_after_execute" else path,
                  field, 200, results),
        )
        for field in fields
    ]

    for writer in writers:
        writer.start()
    # Drained before joining, so no writer blocks on a full queue.
    outcomes = [results.get(timeout=120) for _ in writers]
    for writer in writers:
        writer.join(60)

    assert [writer.exitcode for writer in writers] == [0] * len(writers)
    assert [outcome[2] for outcome in outcomes] == [0] * len(writers), outcomes
    # Each writer's last commit (index 199) set its field to False.
    final = SemanticSettingsStore(path).read()
    assert {field: _field(final, field) for field in fields} == dict.fromkeys(
        fields, False
    )
    assert final == SemanticSettings(trash_on_update=False)
