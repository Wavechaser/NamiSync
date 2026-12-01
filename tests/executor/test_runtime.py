from __future__ import annotations

import ast
from dataclasses import replace
import inspect
import os
from pathlib import Path
import re
from threading import Event, Lock

import pytest
from xxhash import xxh3_128

import namisync.modules.executor as executor_facade
import namisync.modules.executor.native as executor_module
import namisync.modules.executor.pipeline as executor_pipeline
import namisync.modules.executor.runtime as executor_runtime
from namisync.core.evidence import Outcome, Provenance, RecordingStatus
from namisync.core.events import ItemOutcome, Progress, Terminal
from namisync.core.execution import (
    CopyDigest,
    ExecutionReason,
    ItemRecordingReason,
    Stop,
    validated_run_id,
)
from namisync.core.models import FileStat, VolumeEvidence, VolumeId
from namisync.core.planning import OpId, OperationKind, OperationReason, PlanOperation
from namisync.core.session import RunContext, SessionState, run_session
from namisync.modules.executor import (
    ExecutorPolicies,
    NativeCopyBackend,
    NativeFileSystem,
    execute,
)
from namisync.modules.executor.pipeline import _PREALLOCATION_THRESHOLD

from _executor_fixtures import (
    RUN_ID,
    FakeRecorder,
    FixedClock,
    _item_outcome,
    _operation,
    _plan,
    _policies,
    _recorder_names,
    _reviewed_byte_operation,
    _roots,
    _run,
    _sharing_violation,
    _xset,
)


def test_executor_derives_root_authority_from_reviewed_plan_facts(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    source_volume = VolumeId("SOURCE", "NTFS")
    target_volume = VolumeId("TARGET", "NTFS")
    plan = replace(
        _plan(source, target, ()),
        source_volume_id=source_volume,
        target_volume_id=target_volume,
        source_volume_evidence=VolumeEvidence(device_id=str(tmp_path)),
        target_volume_evidence=VolumeEvidence(device_id=str(tmp_path)),
    )
    xset = _xset(plan)

    source_authority = executor_runtime._source_root_authority(xset)
    target_authority = executor_runtime._target_root_authority(xset)

    assert source_authority.logical_root == plan.source_root.path
    assert source_authority.reviewed_anchor == str(tmp_path)
    assert source_authority.expected_volume_id == source_volume
    assert target_authority.logical_root == plan.target_root.path
    assert target_authority.reviewed_anchor == str(tmp_path)
    assert target_authority.expected_volume_id == target_volume


def test_executor_maps_invalid_plan_anchor_to_unsafe_path(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    source_file = source / "file.bin"
    source_file.write_bytes(b"reviewed")
    fs = NativeFileSystem()
    source_stat = fs.stat(source, "file.bin")
    assert source_stat is not None
    operation = _operation(
        1,
        OperationKind.COPY,
        source_rel_path="file.bin",
        target_rel_path="file.bin",
        source_expected=source_stat,
        target_expected=None,
        intended=source_stat,
    )
    plan = replace(
        _plan(source, target, (operation,)),
        target_volume_id=fs._volume_id(target),
        target_volume_evidence=VolumeEvidence(device_id=str(source)),
    )

    result, events, recorder = _run(_xset(plan), fs=fs)

    item = _item_outcome(events)
    assert result.status is SessionState.FAILED
    assert item.outcome is Outcome.FAILED
    assert item.reason == "unsafe-path"
    assert not (target / "file.bin").exists()
    assert recorder.calls == []


def test_copy_is_atomic_hashed_and_attested_to_published_target(tmp_path: Path) -> None:
    source, target = _roots(tmp_path)
    (source / "file.bin").write_bytes(b"complete-content")
    fs = NativeFileSystem()
    source_stat = fs.stat(source, "file.bin")
    assert source_stat is not None
    operation = _operation(
        1,
        OperationKind.COPY,
        source_rel_path="file.bin",
        target_rel_path="file.bin",
        source_expected=source_stat,
        target_expected=None,
        intended=source_stat,
    )

    xset = _xset(_plan(source, target, (operation,)))
    result, events, recorder = _run(xset, fs=fs)

    assert result.status is SessionState.COMPLETED
    assert result.bytes_total == len(b"complete-content")
    assert (target / "file.bin").read_bytes() == b"complete-content"
    assert not list(target.glob("*.synctmp-*"))
    name, _, attestation = recorder.calls[0]
    assert name == "copied"
    assert set(xset.published_evidence) == {operation.op_id}
    published = xset.published_evidence[operation.op_id]
    assert published.attestation is attestation
    assert published.recorded_identity == recorder._copy_identity(operation.op_id)
    assert (published.recorded_identity is not None)
    assert attestation.content.algorithm == "xxh3_128"
    assert attestation.content.digest == xxh3_128(b"complete-content").digest()
    assert attestation.content.provenance is Provenance.COPY_ATTESTED
    assert attestation.content.observed_at == FixedClock().now()
    assert attestation.subject.file_identity != source_stat.file_identity
    progress = [event for event in events if isinstance(event, Progress)]
    assert [event.bytes_done for event in progress] == sorted(
        event.bytes_done for event in progress
    )
    assert max(event.bytes_done for event in progress) == len(b"complete-content")
    assert not any(isinstance(event, Terminal) for event in events)
    item = _item_outcome(events)
    assert "durability_warnings" not in item.detail


def test_executor_rejects_a_nonpositive_maximum_chunk() -> None:
    with pytest.raises(ValueError, match="maximum copy chunk size"):
        _policies(max_chunk_size=0)


def test_executor_policies_requires_an_explicit_copy_backend() -> None:
    with pytest.raises(TypeError):
        ExecutorPolicies()  # type: ignore[call-arg]


def test_recorded_copy_identity_requires_a_canonical_relative_path_key() -> None:
    identity = FakeRecorder._copy_identity(OpId("1" * 32))

    with pytest.raises(ValueError, match="must be canonical"):
        replace(identity, rel_path_key="mixed\\Case.bin")


def test_xv_1_published_evidence_cardinality_and_atomic_emission_for_all_byte_kinds(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    for name, content in (
        ("copy.bin", b"copy"),
        ("update.bin", b"update-new"),
        ("moved.bin", b"move-new"),
        ("noop.bin", b"same"),
    ):
        (source / name).write_bytes(content)
    (target / "update.bin").write_bytes(b"update-old")
    (target / "old-moved.bin").write_bytes(b"move-old")
    (target / "noop.bin").write_bytes(b"same")
    fs = NativeFileSystem()
    source_stats = {
        name: fs.stat(source, name)
        for name in ("copy.bin", "update.bin", "moved.bin", "noop.bin")
    }
    target_update = fs.stat(target, "update.bin")
    target_old_move = fs.stat(target, "old-moved.bin")
    target_noop = fs.stat(target, "noop.bin")
    assert all(value is not None for value in source_stats.values())
    assert target_update is not None
    assert target_old_move is not None
    assert target_noop is not None
    operations = (
        _operation(
            1,
            OperationKind.COPY,
            source_rel_path="copy.bin",
            target_rel_path="copy.bin",
            source_expected=source_stats["copy.bin"],
            target_expected=None,
            intended=source_stats["copy.bin"],
        ),
        _operation(
            2,
            OperationKind.UPDATE,
            source_rel_path="update.bin",
            target_rel_path="update.bin",
            source_expected=source_stats["update.bin"],
            target_expected=target_update,
            intended=source_stats["update.bin"],
        ),
        _operation(
            3,
            OperationKind.MOVE_UPDATE,
            source_rel_path="moved.bin",
            target_rel_path="moved.bin",
            source_expected=source_stats["moved.bin"],
            target_expected=None,
            intended=source_stats["moved.bin"],
            prior_target_rel_path="old-moved.bin",
            prior_target_expected=target_old_move,
        ),
        _operation(
            4,
            OperationKind.NOOP,
            source_rel_path="noop.bin",
            target_rel_path="noop.bin",
            source_expected=source_stats["noop.bin"],
            target_expected=target_noop,
            intended=target_noop,
        ),
    )
    xset = _xset(_plan(source, target, operations))
    byte_ids = {
        operation.op_id
        for operation in operations
        if operation.kind
        in {
            OperationKind.COPY,
            OperationKind.UPDATE,
            OperationKind.MOVE_UPDATE,
        }
    }
    emitted: list[ItemOutcome] = []

    def emit(body: object) -> None:
        if not isinstance(body, ItemOutcome):
            return
        emitted.append(body)
        op_id = OpId(body.item_id)
        assert op_id not in xset.status
        assert op_id not in xset.published_evidence
        if op_id in byte_ids:
            assert body.outcome is Outcome.SUCCEEDED

    result = execute(
        xset,
        RunContext(emit, lambda: None),
        FakeRecorder(),
        _policies(),
        fs,
    )

    assert result.status is SessionState.COMPLETED
    assert {OpId(item.item_id) for item in emitted} == set(xset.selection)
    assert set(xset.status) == set(xset.selection)
    assert set(xset.published_evidence) == byte_ids
    assert all(
        (evidence.recorded_identity is not None)
        and evidence.attestation.content.provenance
        is Provenance.COPY_ATTESTED
        for evidence in xset.published_evidence.values()
    )


def test_one_shot_reliable_outcome_failure_replays_committed_copy_settlement(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    content = b"payload"
    (source / "copy.bin").write_bytes(content)
    fs = NativeFileSystem()
    source_stat = fs.stat(source, "copy.bin")
    assert source_stat is not None
    operation = _operation(
        1,
        OperationKind.COPY,
        source_rel_path="copy.bin",
        target_rel_path="copy.bin",
        source_expected=source_stat,
        target_expected=None,
        intended=source_stat,
    )
    xset = _xset(_plan(source, target, (operation,)))
    recorder = FakeRecorder()
    accepted: list[ItemOutcome] = []
    outcome_attempts = 0
    original = OSError("reliable outcome sink failed")

    def emit(body: object) -> None:
        nonlocal outcome_attempts
        if isinstance(body, ItemOutcome):
            outcome_attempts += 1
            if outcome_attempts == 1:
                raise original
            accepted.append(body)

    with pytest.raises(OSError) as raised:
        execute(
            xset,
            RunContext(emit, lambda: None),
            recorder,
            _policies(),
            fs,
        )

    assert raised.value is original
    assert outcome_attempts == 2
    assert len(accepted) == 1
    assert accepted[0].outcome is Outcome.SUCCEEDED
    assert accepted[0].recording is RecordingStatus.OK
    assert accepted[0].recording_reason is None
    assert xset.status == {operation.op_id: Outcome.SUCCEEDED}
    published = xset.published_evidence[operation.op_id]
    assert published.recorded_identity == recorder._copy_identity(operation.op_id)
    assert xset.recording_reasons == {}
    assert xset.recording_issues == ()
    assert _recorder_names(recorder) == ["copied"]
    assert (target / "copy.bin").read_bytes() == content


def test_run_session_excludes_executor_outcomes_rejected_by_sink(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source, target = _roots(tmp_path)
    content = b"payload"
    (source / "copy.bin").write_bytes(content)
    fs = NativeFileSystem()
    source_stat = fs.stat(source, "copy.bin")
    assert source_stat is not None
    operation = _operation(
        1,
        OperationKind.COPY,
        source_rel_path="copy.bin",
        target_rel_path="copy.bin",
        source_expected=source_stat,
        target_expected=None,
        intended=source_stat,
    )
    xset = _xset(_plan(source, target, (operation,)))
    recorder = FakeRecorder()
    accepted: list[object] = []
    retained: list[
        tuple[executor_runtime._EffectJournal, executor_runtime._Settled]
    ] = []
    original_retain = executor_runtime._EffectJournal.retain_pending_settlement

    def tracked_retain(
        journal: executor_runtime._EffectJournal,
        op_id: OpId,
        settled: executor_runtime._Settled,
    ) -> executor_runtime._Settled:
        value = original_retain(journal, op_id, settled)
        retained.append((journal, value))
        return value

    monkeypatch.setattr(
        executor_runtime._EffectJournal,
        "retain_pending_settlement",
        tracked_retain,
    )
    outcome_attempts = 0
    original = OSError("reliable outcome sink failed")
    secondary = OSError("reliable outcome sink still failed")

    def emit(body: object) -> None:
        nonlocal outcome_attempts
        if isinstance(body, ItemOutcome):
            outcome_attempts += 1
            raise original if outcome_attempts == 1 else secondary
        accepted.append(body)

    session_outcome = run_session(
        lambda ctx: execute(
            xset,
            ctx,
            recorder,
            _policies(),
            fs,
        ),
        emit=emit,
        checkpoint=lambda: None,
        settle=lambda _state, _result: None,
        finalize_audit=lambda _result: RecordingStatus.OK,
        publish_result=lambda _result: None,
    )

    assert outcome_attempts == 2
    assert xset.status == {}
    assert xset.published_evidence == {}
    assert xset.recording_reasons == {}
    assert len(retained) == 2
    journal, pending = retained[0]
    retry_journal, retry_pending = retained[1]
    assert retry_journal is journal
    assert retry_pending is pending
    assert journal.has_active_entry(operation.op_id)
    assert journal.pending_settlement(operation.op_id) is pending
    assert pending.outcome is Outcome.SUCCEEDED
    assert pending.recording_reason is None
    assert pending.published_evidence is not None
    assert (
        pending.published_evidence.recorded_identity
        == recorder._copy_identity(operation.op_id)
    )
    assert _recorder_names(recorder) == ["copied"]
    assert (target / "copy.bin").read_bytes() == content
    assert session_outcome.result is not None
    assert session_outcome.result.status is SessionState.FAILED
    assert session_outcome.result.items == ()
    assert session_outcome.result.error is not None
    assert session_outcome.result.error.type_name == "OSError"
    assert session_outcome.result.error.message == str(original)
    assert (
        session_outcome.result.bytes_done,
        session_outcome.result.bytes_total,
    ) == (len(content), len(content))
    terminal = next(body for body in accepted if isinstance(body, Terminal))
    assert terminal.result.status is SessionState.FAILED
    assert terminal.result.recording_degraded_items == 0
    final_progress = next(
        body for body in reversed(accepted) if isinstance(body, Progress)
    )
    assert (
        final_progress.items_done,
        final_progress.items_total,
        final_progress.bytes_done,
        final_progress.bytes_total,
    ) == (0, 1, len(content), len(content))


class SizingCopyBackend:
    def __init__(self) -> None:
        self.chunk_sizes: list[int] = []

    def copy(
        self,
        source,
        target,
        *,
        chunk_size: int,
        checkpoint,
        on_chunk,
    ) -> CopyDigest:
        checkpoint()
        size = os.fstat(source.fileno()).st_size
        target.truncate(size)
        self.chunk_sizes.append(chunk_size)
        if size:
            on_chunk(size)
        return CopyDigest(xxh3_128(b"sizing-backend").digest(), size)


class AllocationRecordingFileSystem(NativeFileSystem):
    def __init__(self) -> None:
        self.allocation_sizes: list[int | None] = []

    def create_temp(self, path: Path, *, allocation_size: int | None):
        self.allocation_sizes.append(allocation_size)
        return super().create_temp(path, allocation_size=None)


@pytest.mark.parametrize(
    ("size", "expected_chunk", "expected_allocation"),
    [(0, 256 * 1024, None), (32 * 1024 * 1024, 4 * 1024 * 1024, 32 * 1024 * 1024)],
)
def test_prepare_copy_passes_actual_adaptive_chunk_and_allocation_request(
    tmp_path: Path, size: int, expected_chunk: int, expected_allocation: int | None
) -> None:
    case = tmp_path / f"size-{size}"
    case.mkdir()
    source, target = _roots(case)
    (source / "file.bin").write_bytes(b"")
    with (source / "file.bin").open("r+b") as stream:
        stream.truncate(size)
    fs = AllocationRecordingFileSystem()
    source_stat = fs.stat(source, "file.bin")
    assert source_stat is not None
    operation = _operation(
        1,
        OperationKind.COPY,
        source_rel_path="file.bin",
        target_rel_path="file.bin",
        source_expected=source_stat,
        target_expected=None,
        intended=source_stat,
    )
    backend = SizingCopyBackend()

    result, _, _ = _run(
        _xset(_plan(source, target, (operation,))),
        fs=fs,
        policies=_policies(
            copy_backend=backend,
            max_chunk_size=4 * 1024 * 1024,
        ),
    )

    assert result.status is SessionState.COMPLETED
    assert backend.chunk_sizes == [expected_chunk]
    assert fs.allocation_sizes == [expected_allocation]


class ConcurrencyProbeBackend:
    def __init__(self) -> None:
        self._lock = Lock()
        self._second_started = Event()
        self._calls = 0
        self._active = 0
        self.max_active = 0

    def copy(
        self,
        source,
        target,
        *,
        chunk_size: int,
        checkpoint,
        on_chunk,
    ) -> CopyDigest:
        del chunk_size
        with self._lock:
            self._calls += 1
            call = self._calls
            self._active += 1
            self.max_active = max(self.max_active, self._active)
        if call == 1:
            self._second_started.wait(0.2)
        else:
            self._second_started.set()
        try:
            checkpoint()
            payload = source.read()
            assert target.write(payload) == len(payload)
            on_chunk(len(payload))
            return CopyDigest(xxh3_128(payload).digest(), len(payload))
        finally:
            with self._lock:
                self._active -= 1


def test_b19_executor_streams_at_most_one_file_at_a_time(tmp_path: Path) -> None:
    source, target = _roots(tmp_path)
    fs = NativeFileSystem()
    operations: list[PlanOperation] = []
    for number in (1, 2):
        name = f"file-{number}.bin"
        (source / name).write_bytes(f"payload-{number}".encode())
        source_stat = fs.stat(source, name)
        assert source_stat is not None
        operations.append(
            _operation(
                number,
                OperationKind.COPY,
                source_rel_path=name,
                target_rel_path=name,
                source_expected=source_stat,
                target_expected=None,
                intended=source_stat,
            )
        )
    backend = ConcurrencyProbeBackend()

    result, _, _ = _run(
        _xset(_plan(source, target, tuple(operations))),
        fs=fs,
        policies=_policies(copy_backend=backend),
    )

    assert result.status is SessionState.COMPLETED
    assert backend.max_active == 1


class FaultingPipelineStream:
    def __init__(self, stream, stage: str) -> None:
        self.stream = stream
        self.stage = stage
        self.calls = 0

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.stream.close()

    def read(self, size: int) -> bytes:
        self.calls += 1
        if self.stage == "reader" and self.calls == 2:
            raise OSError("injected integrated reader failure")
        return self.stream.read(size)

    def readinto(self, buffer) -> int:
        self.calls += 1
        if self.stage == "reader" and self.calls == 2:
            raise OSError("injected integrated reader failure")
        return self.stream.readinto(buffer)

    def write(self, data) -> int:
        self.calls += 1
        if self.stage == "writer" and self.calls == 2:
            raise OSError("injected integrated writer failure")
        return self.stream.write(data)

    def __getattr__(self, name: str):
        return getattr(self.stream, name)


class FaultingPipelineFileSystem(NativeFileSystem):
    def __init__(self, stage: str) -> None:
        self.stage = stage
        self.temp_paths: list[Path] = []
        self.allocation_requests: list[int | None] = []
        self.exclusive_conflicts = 0

    def open_source(self, path: Path):
        stream = super().open_source(path)
        if self.stage == "reader":
            return FaultingPipelineStream(stream, self.stage)
        return stream

    def create_temp(self, path: Path, *, allocation_size: int | None):
        stream = super().create_temp(path, allocation_size=allocation_size)
        self.temp_paths.append(path)
        self.allocation_requests.append(allocation_size)
        try:
            super().create_temp(path, allocation_size=None)
        except FileExistsError:
            self.exclusive_conflicts += 1
        else:
            stream.close()
            raise AssertionError("owned temp creation was not exclusive")
        if self.stage == "writer":
            return FaultingPipelineStream(stream, self.stage)
        return stream


class IntegratedFailingHasher:
    def __init__(self) -> None:
        self.inner = xxh3_128()
        self.updates = 0

    def update(self, data: bytes) -> None:
        self.updates += 1
        if self.updates == 2:
            raise RuntimeError("injected integrated hasher failure")
        self.inner.update(data)

    def digest(self) -> bytes:
        return self.inner.digest()


@pytest.mark.parametrize("stage", ["reader", "hasher", "writer", "callback"])
def test_native_pipeline_faults_are_atomic_and_clean_current_owned_temp(
    tmp_path: Path, stage: str
) -> None:
    source, target = _roots(tmp_path)
    payload = b"0123456789abcdef" * (512 * 1024)
    source_path = source / "file.bin"
    source_path.write_bytes(payload)
    fs = FaultingPipelineFileSystem(stage)
    source_stat = fs.stat(source, "file.bin")
    assert source_stat is not None
    operation = _operation(
        1,
        OperationKind.COPY,
        source_rel_path="file.bin",
        target_rel_path="file.bin",
        source_expected=source_stat,
        target_expected=None,
        intended=source_stat,
    )
    xset = _xset(_plan(source, target, (operation,)))
    recorder = FakeRecorder()
    events: list[object] = []
    callback_failed = False

    def emit(event: object) -> None:
        nonlocal callback_failed
        events.append(event)
        if (
            stage == "callback"
            and not callback_failed
            and isinstance(event, Progress)
            and event.bytes_done > 0
        ):
            callback_failed = True
            raise OSError("injected integrated callback failure")

    factory = IntegratedFailingHasher if stage == "hasher" else xxh3_128
    result = execute(
        xset,
        RunContext(emit, lambda: None),
        recorder,
        _policies(
            copy_backend=NativeCopyBackend(hasher_factory=factory),
            max_chunk_size=4 * 1024 * 1024,
        ),
        fs,
    )

    expected_name = (
        f"file.bin.synctmp-{RUN_ID}-{operation.op_id}"
    )
    expected_temp = target / expected_name
    item = _item_outcome(events)
    assert result.status is SessionState.FAILED
    assert item.reason == "io-error"
    assert not (target / "file.bin").exists()
    assert not list(target.rglob("*.synctmp-*"))
    assert recorder.calls == []
    assert fs.temp_paths == [expected_temp]
    assert re.fullmatch(
        rf"file[.]bin[.]synctmp-{RUN_ID}-{operation.op_id}",
        fs.temp_paths[0].name,
    )
    assert fs.allocation_requests == [len(payload)]
    assert fs.exclusive_conflicts == 1
    assert xxh3_128(source_path.read_bytes()).digest() == xxh3_128(
        payload
    ).digest()


class MutatingBackend(NativeCopyBackend):
    def __init__(self, source: Path) -> None:
        super().__init__(hasher_factory=xxh3_128)
        self.source = source

    def copy(self, *args, **kwargs):
        digest = super().copy(*args, **kwargs)
        self.source.write_bytes(b"drifted-source")
        return digest


def test_source_drift_after_stream_removes_temp_and_records_nothing(tmp_path: Path) -> None:
    source, target = _roots(tmp_path)
    path = source / "file.bin"
    path.write_bytes(b"original")
    fs = NativeFileSystem()
    source_stat = fs.stat(source, "file.bin")
    assert source_stat is not None
    operation = _operation(
        1,
        OperationKind.COPY,
        source_rel_path="file.bin",
        target_rel_path="file.bin",
        source_expected=source_stat,
        target_expected=None,
        intended=source_stat,
    )

    xset = _xset(_plan(source, target, (operation,)))
    result, events, recorder = _run(
        xset,
        fs=fs,
        policies=_policies(copy_backend=MutatingBackend(path)),
    )

    assert result.status is SessionState.FAILED
    assert not (target / "file.bin").exists()
    assert not list(target.glob("*.synctmp-*"))
    assert recorder.calls == []
    assert xset.recording_reasons == {}
    assert xset.recording_issues == ()
    outcome = _item_outcome(events)
    assert outcome.reason == "source-drift"


@pytest.mark.parametrize("kind", (OperationKind.COPY, OperationKind.MOVE_UPDATE))
@pytest.mark.parametrize(
    "retry_drift",
    (None, "source", "target"),
    ids=("fresh", "retry-source-drift", "retry-target-drift"),
)
def test_copy_publication_reuses_fresh_fidelity_and_rechecks_retry(
    tmp_path: Path,
    kind: OperationKind,
    retry_drift: str | None,
) -> None:
    source, target = _roots(tmp_path)
    operation, published = _reviewed_byte_operation(
        kind, source, target, NativeFileSystem()
    )

    class FidelityObservationFileSystem(NativeFileSystem):
        def __init__(self) -> None:
            self.source_observations = 0
            self.target_observations = 0
            self.publish_attempts = 0
            self.last_access: tuple[str, Path] | None = None

        def stat(self, root: Path, relative_path: str) -> FileStat | None:
            if root == source:
                self.source_observations += 1
            elif root == target and relative_path == operation.target_rel_path:
                self.target_observations += 1
            result = super().stat(root, relative_path)
            self.last_access = ("stat", root)
            return result

        def stat_path(self, path: Path) -> FileStat | None:
            result = super().stat_path(path)
            self.last_access = ("stat_path", path)
            return result

        def revalidate_root(self, root: Path, **kwargs) -> None:
            super().revalidate_root(root, **kwargs)
            self.last_access = ("root", root)

        def publish_new(self, temp: Path, target: Path) -> None:
            assert self.last_access == ("root", target.parent)
            self.publish_attempts += 1
            if retry_drift is not None and self.publish_attempts == 1:
                raise _sharing_violation("sharing violation before publication")
            super().publish_new(temp, target)

    fs = FidelityObservationFileSystem()

    def mutate_reviewed_subject(_delay: float) -> None:
        if retry_drift == "source":
            (source / operation.source_rel_path).write_bytes(b"source-drift")
        else:
            published.write_bytes(b"external")

    result, events, recorder = _run(
        _xset(_plan(source, target, (operation,))),
        fs=fs,
        policies=_policies(sleep=mutate_reviewed_subject),
    )

    assert fs.publish_attempts == 1
    assert fs.source_observations == (3 if retry_drift is not None else 2)
    assert fs.target_observations == (3 if retry_drift == "target" else 2)
    assert not list(target.glob("*.synctmp-*"))
    if retry_drift is not None:
        assert result.status is SessionState.FAILED
        assert _item_outcome(events).reason == (
            "source-drift" if retry_drift == "source" else "destination-occupied"
        )
        if retry_drift == "source":
            assert not published.exists()
        else:
            assert published.read_bytes() == b"external"
        assert recorder.calls == []
        if kind is OperationKind.MOVE_UPDATE:
            assert (target / "old.bin").read_bytes() == b"old-version"
    else:
        assert result.status is SessionState.COMPLETED
        assert published.read_bytes() == b"new-version"
        assert _recorder_names(recorder) == [
            "move_updated" if kind is OperationKind.MOVE_UPDATE else "copied"
        ]


class MidReadMutationStream:
    def __init__(
        self,
        stream,
        path: Path,
        mode: str,
        requests: list[int] | None = None,
    ) -> None:
        self.stream = stream
        self.path = path
        self.mode = mode
        self.requests = requests
        self.reads = 0

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.stream.close()

    def read(self, size: int) -> bytes:
        if self.requests is not None:
            self.requests.append(size)
        chunk = self.stream.read(size)
        self.reads += 1
        if self.reads == 1:
            if self.mode == "grow":
                with self.path.open("ab", buffering=0) as writer:
                    writer.write(b"EF")
            else:
                with self.path.open("r+b", buffering=0) as writer:
                    writer.truncate(len(chunk))
        return chunk

    def __getattr__(self, name: str):
        return getattr(self.stream, name)


class MidReadMutationFileSystem(NativeFileSystem):
    def __init__(self, source: Path, mode: str) -> None:
        self.source = source
        self.mode = mode
        self.read_requests: list[int] = []

    def open_source(self, path: Path):
        return MidReadMutationStream(
            super().open_source(path),
            path,
            self.mode,
            self.read_requests,
        )


class CapturingCopyBackend:
    def __init__(self) -> None:
        self.native = NativeCopyBackend(hasher_factory=xxh3_128)
        self.result: CopyDigest | None = None

    def copy(self, *args, **kwargs) -> CopyDigest:
        self.result = self.native.copy(*args, **kwargs)
        return self.result


@pytest.mark.parametrize(
    ("mode", "initial", "observed_content"),
    [
        ("grow", b"abcd", b"abcdEF"),
        ("shrink", b"abcdef", b"ab"),
    ],
)
def test_source_growth_and_shrink_are_read_to_real_eof_then_classified_as_drift(
    tmp_path: Path,
    mode: str,
    initial: bytes,
    observed_content: bytes,
) -> None:
    source, target = _roots(tmp_path)
    source_path = source / "file.bin"
    source_path.write_bytes(initial)
    fs = MidReadMutationFileSystem(source_path, mode)
    source_stat = fs.stat(source, "file.bin")
    assert source_stat is not None
    operation = _operation(
        1,
        OperationKind.COPY,
        source_rel_path="file.bin",
        target_rel_path="file.bin",
        source_expected=source_stat,
        target_expected=None,
        intended=source_stat,
    )
    backend = CapturingCopyBackend()

    result, events, recorder = _run(
        _xset(_plan(source, target, (operation,))),
        fs=fs,
        policies=_policies(copy_backend=backend, max_chunk_size=2),
    )

    assert result.status is SessionState.FAILED
    assert backend.result is not None
    assert backend.result.size == len(observed_content)
    assert backend.result.digest == xxh3_128(observed_content).digest()
    assert recorder.calls == []
    assert not (target / "file.bin").exists()
    assert not list(target.glob("*.synctmp-*"))
    item = _item_outcome(events)
    assert item.reason == "source-drift"


def test_256k_ceiling_reads_growth_across_reviewed_8mib_band_to_eof(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    source_path = source / "file.bin"
    with source_path.open("wb") as stream:
        stream.truncate(_PREALLOCATION_THRESHOLD - 1)
    fs = MidReadMutationFileSystem(source_path, "grow")
    source_stat = fs.stat(source, "file.bin")
    assert source_stat is not None
    operation = _operation(
        1,
        OperationKind.COPY,
        source_rel_path="file.bin",
        target_rel_path="file.bin",
        source_expected=source_stat,
        target_expected=None,
        intended=source_stat,
    )
    backend = CapturingCopyBackend()

    result, events, recorder = _run(
        _xset(_plan(source, target, (operation,))),
        fs=fs,
        policies=_policies(
            copy_backend=backend,
            max_chunk_size=256 * 1024,
        ),
    )

    assert result.status is SessionState.FAILED
    assert backend.result is not None
    assert backend.result.size == _PREALLOCATION_THRESHOLD + 1
    assert fs.read_requests
    assert set(fs.read_requests) == {256 * 1024}
    assert recorder.calls == []
    assert not (target / "file.bin").exists()
    assert not list(target.glob("*.synctmp-*"))
    item = _item_outcome(events)
    assert item.reason == "source-drift"


class AppearanceFileSystem(NativeFileSystem):
    def publish_new(self, temp: Path, target: Path) -> None:
        target.write_bytes(b"external")
        super().publish_new(temp, target)


def test_conditional_publish_does_not_overwrite_target_appearance(tmp_path: Path) -> None:
    source, target = _roots(tmp_path)
    (source / "file.bin").write_bytes(b"planned")
    fs = AppearanceFileSystem()
    source_stat = fs.stat(source, "file.bin")
    assert source_stat is not None
    operation = _operation(
        1,
        OperationKind.COPY,
        source_rel_path="file.bin",
        target_rel_path="file.bin",
        source_expected=source_stat,
        target_expected=None,
        intended=source_stat,
    )

    result, events, recorder = _run(
        _xset(_plan(source, target, (operation,))), fs=fs
    )

    assert result.status is SessionState.FAILED
    item = _item_outcome(events)
    assert item.reason == "destination-occupied"
    assert (target / "file.bin").read_bytes() == b"external"
    assert recorder.calls == []


class PublishedSizeFaultFileSystem(NativeFileSystem):
    def __init__(self, published_name: str) -> None:
        self.published_name = published_name

    def ensure_published_metadata(self, path: Path, *args, **kwargs) -> FileStat:
        result = super().ensure_published_metadata(path, *args, **kwargs)
        if path.name == self.published_name:
            with path.open("ab", buffering=0) as stream:
                stream.write(b"!")
            return replace(result, size=result.size + 1)
        return result


class FlushTempSubstitutionRecorder(FakeRecorder):
    def __init__(self, temp: Path) -> None:
        super().__init__()
        self.temp = temp
        self.substituted = False

    def flush(self) -> None:
        super().flush()
        if self.substituted or not self.temp.exists():
            return
        before = self.temp.stat(follow_symlinks=False)
        replacement = self.temp.with_name(f"{self.temp.name}.replacement")
        replacement.write_bytes(b"EVIL-CONTENT")
        os.utime(
            replacement,
            ns=(before.st_atime_ns, before.st_mtime_ns),
        )
        os.replace(replacement, self.temp)
        after = self.temp.stat(follow_symlinks=False)
        assert after.st_size == before.st_size
        assert after.st_mtime_ns == before.st_mtime_ns
        assert after.st_ino != before.st_ino
        self.substituted = True


def test_update_revalidates_prepared_temp_after_recorder_flush(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source, target = _roots(tmp_path)
    source_name = "file.bin"
    (source / source_name).write_bytes(b"GOOD-CONTENT")
    published = target / source_name
    published.write_bytes(b"OLD!-CONTENT")
    fs = NativeFileSystem()
    # Exercise successful substitution on the path-finishing fallback.
    monkeypatch.setattr(fs, "_copied_files", lambda: None)
    source_stat = fs.stat(source, source_name)
    target_stat = fs.stat(target, source_name)
    assert source_stat is not None and target_stat is not None
    operation = _operation(
        1,
        OperationKind.UPDATE,
        source_rel_path=source_name,
        target_rel_path=source_name,
        source_expected=source_stat,
        target_expected=target_stat,
        intended=source_stat,
    )
    temp = target / f"{source_name}.synctmp-{RUN_ID}-{operation.op_id}"
    recorder = FlushTempSubstitutionRecorder(temp)
    xset = _xset(
        _plan(
            source,
            target,
            (operation,),
            trash_on_update=False,
        )
    )

    result, events, _ = _run(xset, fs=fs, recorder=recorder)

    item = _item_outcome(events)
    assert recorder.substituted
    assert result.status is SessionState.FAILED
    assert item.reason == "target-drift"
    assert published.read_bytes() == b"OLD!-CONTENT"
    assert not temp.exists()
    assert result.recording is RecordingStatus.OK
    assert recorder.calls == []
    assert xset.published_evidence == {}


class PostPublishSubstitutionFileSystem(NativeFileSystem):
    def __init__(self, published: Path) -> None:
        self.published = published
        self.substitutions = 0

    def _substitute_published(self, path: Path) -> None:
        if path != self.published:
            return
        before = path.stat(follow_symlinks=False)
        replacement = path.with_name(f"{path.name}.replacement")
        replacement.write_bytes(b"EVIL-CONTENT")
        os.utime(
            replacement,
            ns=(before.st_atime_ns, before.st_mtime_ns),
        )
        os.replace(replacement, path)
        after = path.stat(follow_symlinks=False)
        assert after.st_size == before.st_size
        assert after.st_mtime_ns == before.st_mtime_ns
        assert after.st_ino != before.st_ino
        self.substitutions += 1

    def publish_new(self, temp: Path, target: Path) -> None:
        super().publish_new(temp, target)
        self._substitute_published(target)

    def replace(self, temp: Path, target: Path) -> None:
        super().replace(temp, target)
        self._substitute_published(target)


@pytest.mark.parametrize(
    "kind",
    [OperationKind.COPY, OperationKind.UPDATE, OperationKind.MOVE_UPDATE],
)
def test_byte_operation_refuses_substituted_postpublish_identity_before_record(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    kind: OperationKind,
) -> None:
    source, target = _roots(tmp_path)
    source_name = "new.bin"
    published_name = "new.bin"
    (source / source_name).write_bytes(b"GOOD-CONTENT")
    published = target / published_name
    fs = PostPublishSubstitutionFileSystem(published)
    # Retained native handles block this pathname replacement control.
    monkeypatch.setattr(fs, "_copied_files", lambda: None)
    source_stat = fs.stat(source, source_name)
    assert source_stat is not None
    target_expected = None
    prior_path = None
    prior_expected = None
    if kind is OperationKind.UPDATE:
        published.write_bytes(b"OLD!-CONTENT")
        target_expected = fs.stat(target, published_name)
        assert target_expected is not None
    elif kind is OperationKind.MOVE_UPDATE:
        (target / "old.bin").write_bytes(b"OLD!-CONTENT")
        prior_path = "old.bin"
        prior_expected = fs.stat(target, prior_path)
        assert prior_expected is not None
    operation = _operation(
        1,
        kind,
        source_rel_path=source_name,
        target_rel_path=published_name,
        source_expected=source_stat,
        target_expected=target_expected,
        intended=source_stat,
        prior_target_rel_path=prior_path,
        prior_target_expected=prior_expected,
    )
    xset = _xset(
        _plan(
            source,
            target,
            (operation,),
            trash_on_update=False,
        )
    )

    result, events, recorder = _run(xset, fs=fs)

    item = _item_outcome(events)
    assert fs.substitutions == 1
    assert result.status is SessionState.FAILED
    assert result.recording is RecordingStatus.DEGRADED
    assert item.reason == "target-drift"
    assert published.read_bytes() == b"EVIL-CONTENT"
    assert recorder.calls == []
    assert xset.published_evidence == {}
    if kind is OperationKind.MOVE_UPDATE:
        assert (target / "old.bin").read_bytes() == b"OLD!-CONTENT"


@pytest.mark.skipif(os.name != "nt", reason="requires retained native handles")
@pytest.mark.parametrize("seam", ("prepared-temp", "postpublish"))
def test_native_held_copy_reports_blocked_substitution_truthfully(
    tmp_path: Path,
    seam: str,
) -> None:
    source, target = _roots(tmp_path)
    (source / "file.bin").write_bytes(b"GOOD-CONTENT")
    published = target / "file.bin"
    prepared = seam == "prepared-temp"
    if prepared:
        published.write_bytes(b"OLD!-CONTENT")

    class HeldFileSystem(PostPublishSubstitutionFileSystem):
        descriptor: int | None = None

        def create_temp(self, path: Path, *, allocation_size: int | None):
            stream = super().create_temp(path, allocation_size=allocation_size)
            self.descriptor = stream.fileno()
            return stream

    fs = HeldFileSystem(published)
    source_stat = fs.stat(source, "file.bin")
    assert source_stat is not None
    operation = _operation(
        1, OperationKind.UPDATE if prepared else OperationKind.COPY,
        source_rel_path="file.bin", target_rel_path="file.bin",
        source_expected=source_stat, target_expected=fs.stat(target, "file.bin"),
        intended=source_stat,
    )
    temp = target / f"file.bin.synctmp-{RUN_ID}-{operation.op_id}"
    recorder = FlushTempSubstitutionRecorder(temp) if prepared else FakeRecorder()
    xset = _xset(_plan(source, target, (operation,), trash_on_update=False))

    result, events, _ = _run(xset, fs=fs, recorder=recorder)

    item = _item_outcome(events)
    assert result.status is SessionState.FAILED
    assert result.recording is RecordingStatus.DEGRADED
    assert fs.substitutions == 0
    if prepared:
        assert not recorder.substituted
        assert item.reason == "recorder-failed"
        assert item.recording_reason is ItemRecordingReason.RECORDING_PREREQUISITE_FAILED
        assert "[WinError 5]" in item.recording_detail
        assert published.read_bytes() == b"OLD!-CONTENT"
        replacement = temp.with_name(f"{temp.name}.replacement")
    else:
        assert item.reason == "io-error"
        assert item.recording_reason is ItemRecordingReason.UNRECORDED_MUTATION
        assert "[WinError 5]" in item.detail["message"]
        assert item.detail["publish_state"] == "published"
        assert item.detail["durable_state"] == "target-published"
        assert published.read_bytes() == b"GOOD-CONTENT"
        replacement = published.with_name(f"{published.name}.replacement")
    assert replacement.read_bytes() == b"EVIL-CONTENT"
    assert not temp.exists()
    assert recorder.calls == []
    assert xset.published_evidence == {}
    assert fs.descriptor is not None
    with pytest.raises(OSError):
        os.fstat(fs.descriptor)


@pytest.mark.parametrize(
    "kind",
    [OperationKind.COPY, OperationKind.UPDATE, OperationKind.MOVE_UPDATE],
)
def test_published_size_guard_fails_all_byte_producing_operations_before_record(
    tmp_path: Path, kind: OperationKind
) -> None:
    source, target = _roots(tmp_path)
    source_name = "new.bin"
    published_name = "new.bin"
    (source / source_name).write_bytes(b"new")
    fs = PublishedSizeFaultFileSystem(published_name)
    source_stat = fs.stat(source, source_name)
    assert source_stat is not None
    target_expected = None
    prior_path = None
    prior_expected = None
    if kind is OperationKind.UPDATE:
        (target / published_name).write_bytes(b"old")
        target_expected = fs.stat(target, published_name)
        assert target_expected is not None
    elif kind is OperationKind.MOVE_UPDATE:
        (target / "old.bin").write_bytes(b"old")
        prior_path = "old.bin"
        prior_expected = fs.stat(target, prior_path)
        assert prior_expected is not None
    operation = _operation(
        1,
        kind,
        source_rel_path=source_name,
        target_rel_path=published_name,
        source_expected=source_stat,
        target_expected=target_expected,
        intended=source_stat,
        prior_target_rel_path=prior_path,
        prior_target_expected=prior_expected,
    )

    xset = _xset(_plan(source, target, (operation,)))
    result, events, recorder = _run(xset, fs=fs)

    assert result.status is SessionState.FAILED
    assert (target / published_name).stat().st_size == source_stat.size + 1
    assert recorder.calls == []
    assert xset.published_evidence == {}
    item = _item_outcome(events)
    assert item.reason == "published-size-mismatch"
    if kind is OperationKind.MOVE_UPDATE:
        assert (target / "old.bin").read_bytes() == b"old"


@pytest.mark.parametrize("hardlinks", [True, False])
def test_update_preserves_displaced_version_before_replace(
    tmp_path: Path, hardlinks: bool
) -> None:
    source, target = _roots(tmp_path)
    (source / "file.bin").write_bytes(b"new-version")
    (target / "file.bin").write_bytes(b"old-version")
    fs = NativeFileSystem()
    source_stat = fs.stat(source, "file.bin")
    target_stat = fs.stat(target, "file.bin")
    assert source_stat is not None and target_stat is not None
    operation = _operation(
        1,
        OperationKind.UPDATE,
        source_rel_path="file.bin",
        target_rel_path="file.bin",
        source_expected=source_stat,
        target_expected=target_stat,
        intended=source_stat,
    )

    xset = _xset(_plan(source, target, (operation,), hardlinks=hardlinks))
    result, _, recorder = _run(xset, fs=fs)

    assert result.status is SessionState.COMPLETED
    assert (target / "file.bin").read_bytes() == b"new-version"
    assert (target / ".synctrash" / str(RUN_ID) / "file.bin").read_bytes() == b"old-version"
    assert recorder.calls[0][0] == "updated"
    assert result.bytes_total == len(b"new-version")
    assert set(xset.published_evidence) == {operation.op_id}
    assert (xset.published_evidence[operation.op_id].recorded_identity is not None)


def test_failed_work_does_not_abort_independent_and_defers_dependents(tmp_path: Path) -> None:
    source, target = _roots(tmp_path)
    (source / "missing.bin").write_bytes(b"gone")
    (source / "good.bin").write_bytes(b"good")
    fs = NativeFileSystem()
    missing_stat = fs.stat(source, "missing.bin")
    good_stat = fs.stat(source, "good.bin")
    assert missing_stat is not None and good_stat is not None
    first = _operation(
        1,
        OperationKind.COPY,
        source_rel_path="missing.bin",
        target_rel_path="missing.bin",
        source_expected=missing_stat,
        target_expected=None,
        intended=missing_stat,
    )
    second = _operation(
        2,
        OperationKind.COPY,
        source_rel_path="good.bin",
        target_rel_path="good.bin",
        source_expected=good_stat,
        target_expected=None,
        intended=good_stat,
    )
    dependent = _operation(
        3,
        OperationKind.NOOP,
        source_rel_path="missing.bin",
        target_rel_path="missing.bin",
        source_expected=missing_stat,
        target_expected=missing_stat,
        intended=missing_stat,
        dependencies=(first.op_id,),
    )
    (source / "missing.bin").unlink()

    xset = _xset(_plan(source, target, (first, second, dependent)))
    result, _, recorder = _run(xset, fs=fs)

    assert result.status is SessionState.FAILED
    assert xset.status == {
        first.op_id: Outcome.FAILED,
        second.op_id: Outcome.SUCCEEDED,
        dependent.op_id: Outcome.DEFERRED,
    }
    assert (target / "good.bin").read_bytes() == b"good"
    assert _recorder_names(recorder) == ["copied"]


def test_directory_metadata_is_applied_after_child_operation(tmp_path: Path) -> None:
    source, target = _roots(tmp_path)
    (source / "folder").mkdir()
    (source / "folder" / "file.bin").write_bytes(b"child")

    class LoggingFileSystem(NativeFileSystem):
        def __init__(self) -> None:
            self.metadata_paths: list[Path] = []

        def finalize_temp(self, path: Path, *args, **kwargs):
            self.metadata_paths.append(path)
            return super().finalize_temp(path, *args, **kwargs)

        def apply_metadata(self, path: Path, *args, **kwargs) -> None:
            self.metadata_paths.append(path)
            super().apply_metadata(path, *args, **kwargs)

    fs = LoggingFileSystem()
    dir_stat = fs.stat(source, "folder")
    file_stat = fs.stat(source, "folder\\file.bin")
    assert dir_stat is not None and file_stat is not None
    mkdir = _operation(
        1,
        OperationKind.MKDIR,
        source_rel_path="folder",
        target_rel_path="folder",
        source_expected=dir_stat,
        target_expected=None,
        intended=dir_stat,
    )
    copy = _operation(
        2,
        OperationKind.COPY,
        source_rel_path="folder\\file.bin",
        target_rel_path="folder\\file.bin",
        source_expected=file_stat,
        target_expected=None,
        intended=file_stat,
        dependencies=(mkdir.op_id,),
    )

    result, _, recorder = _run(_xset(_plan(source, target, (mkdir, copy))), fs=fs)

    assert result.status is SessionState.COMPLETED
    copied_temp = next(
        path for path in fs.metadata_paths if ".synctmp-" in path.name
    )
    assert fs.metadata_paths.index(copied_temp) < fs.metadata_paths.index(target / "folder")
    assert _recorder_names(recorder) == ["copied", "mkdir"]


def test_mkdir_refuses_vanished_reviewed_source_directory(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    source_directory = source / "folder"
    source_directory.mkdir()
    fs = NativeFileSystem()
    source_stat = fs.stat(source, "folder")
    assert source_stat is not None
    operation = _operation(
        1,
        OperationKind.MKDIR,
        source_rel_path="folder",
        target_rel_path="folder",
        source_expected=source_stat,
        target_expected=None,
        intended=source_stat,
        reason=OperationReason.REQUIRED_DIRECTORY,
    )
    source_directory.rmdir()

    result, events, recorder = _run(
        _xset(_plan(source, target, (operation,))),
        fs=fs,
    )

    assert result.status is SessionState.FAILED
    item = _item_outcome(events)
    assert item.reason == "source-missing"
    assert not (target / "folder").exists()
    assert recorder.calls == []


def test_explicit_directory_chain_supports_long_destination_path(tmp_path: Path) -> None:
    source, target = _roots(tmp_path)
    first_name = "a" * 150
    second_name = "b" * 100
    source_first = source / first_name
    source_second = source_first / second_name
    source_second.mkdir(parents=True)
    (source_second / "file.bin").write_bytes(b"long-path")
    first_rel = first_name
    second_rel = f"{first_name}\\{second_name}"
    file_rel = f"{second_rel}\\file.bin"
    assert len(str(target / first_name / second_name / "file.bin")) > 260
    fs = NativeFileSystem()
    first_stat = fs.stat(source, first_rel)
    second_stat = fs.stat(source, second_rel)
    file_stat = fs.stat(source, file_rel)
    assert first_stat is not None and second_stat is not None and file_stat is not None
    first = _operation(
        1,
        OperationKind.MKDIR,
        source_rel_path=first_rel,
        target_rel_path=first_rel,
        source_expected=first_stat,
        target_expected=None,
        intended=first_stat,
    )
    second = _operation(
        2,
        OperationKind.MKDIR,
        source_rel_path=second_rel,
        target_rel_path=second_rel,
        source_expected=second_stat,
        target_expected=None,
        intended=second_stat,
        dependencies=(first.op_id,),
    )
    copy = _operation(
        3,
        OperationKind.COPY,
        source_rel_path=file_rel,
        target_rel_path=file_rel,
        source_expected=file_stat,
        target_expected=None,
        intended=file_stat,
        dependencies=(second.op_id,),
    )

    result, _, _ = _run(_xset(_plan(source, target, (first, second, copy))), fs=fs)

    assert result.status is SessionState.COMPLETED
    assert (target / first_name / second_name / "file.bin").read_bytes() == b"long-path"


@pytest.mark.skipif(os.name != "nt", reason="Windows extended-length paths")
def test_executor_failure_detail_does_not_expose_native_prefix(
    tmp_path: Path,
) -> None:
    logical = tmp_path / ("a" * 90) / ("b" * 90) / ("c" * 90) / "file.bin"
    assert len(str(logical)) > 260
    native = executor_module._win32_path(logical)
    reason, detail = executor_runtime._failure_reason_and_message(
        PermissionError(13, "denied", native)
    )

    assert reason is ExecutionReason.IO_ERROR
    assert "file.bin" in detail
    assert "\\\\?\\" not in detail


@pytest.mark.parametrize("winerror", (39, 112, 1295))
def test_disk_capacity_reason_recognizes_native_codes(winerror: int) -> None:
    error = OSError("disk capacity exhausted")
    error.winerror = winerror  # type: ignore[attr-defined]

    reason, _ = executor_runtime._failure_reason_and_message(error)

    assert reason is ExecutionReason.DISK_CAPACITY


def test_disk_capacity_reason_traces_operation_failure_cause() -> None:
    native = OSError("disk full")
    native.winerror = 112  # type: ignore[attr-defined]
    wrapped = executor_runtime.OperationFailure(
        ExecutionReason.IO_ERROR,
        "copy failed",
        cause=native,
    )

    reason, detail = executor_runtime._failure_reason_and_message(wrapped)

    assert reason is ExecutionReason.DISK_CAPACITY
    assert detail == "copy failed"


def test_disk_capacity_reason_uses_enospc_only_without_native_code() -> None:
    import errno

    capacity = OSError(errno.ENOSPC, "no space")
    conflicting = OSError(errno.ENOSPC, "native quota is not disk capacity")
    conflicting.winerror = 1816  # type: ignore[attr-defined]

    assert executor_runtime._failure_reason_and_message(capacity)[0] is (
        ExecutionReason.DISK_CAPACITY
    )
    assert executor_runtime._failure_reason_and_message(conflicting)[0] is (
        ExecutionReason.IO_ERROR
    )


def test_disk_capacity_reason_preserves_stronger_typed_failure() -> None:
    import errno

    error = executor_runtime.OperationFailure(
        ExecutionReason.RECORDER_FAILED,
        "recording prerequisite failed",
        cause=OSError(errno.ENOSPC, "no space"),
    )

    assert executor_runtime._failure_reason_and_message(error)[0] is (
        ExecutionReason.RECORDER_FAILED
    )
    assert isinstance(
        executor_runtime.BoundedFailurePolicy().on_item_failed(
            object(), error, 1  # type: ignore[arg-type]
        ),
        Stop,
    )


def test_executor_imports_core_but_no_sibling_module() -> None:
    package = Path(__file__).parents[2] / "namisync" / "modules" / "executor"
    sources = {
        path.name: path.read_text(encoding="utf-8")
        for path in package.glob("*.py")
    }
    assert set(sources) == {
        "__init__.py",
        "native.py",
        "pipeline.py",
        "runtime.py",
    }

    forbidden_components = (
        "namisync.modules.planner",
        "namisync.modules.preflight",
        "namisync.modules.scanner",
        "namisync.modules.verifier",
    )
    assert all(
        component not in text
        for text in sources.values()
        for component in forbidden_components
    )

    def relative_imports(name: str) -> set[str]:
        tree = ast.parse(sources[name])
        return {
            node.module or ""
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and node.level
        }

    def project_imports(name: str) -> set[str]:
        tree = ast.parse(sources[name])
        imported: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and not node.level and node.module:
                if node.module.startswith("namisync."):
                    imported.add(node.module)
            elif isinstance(node, ast.Import):
                imported.update(
                    alias.name
                    for alias in node.names
                    if alias.name.startswith("namisync.")
                )
        return imported

    assert relative_imports("__init__.py") == {"native", "pipeline", "runtime"}
    assert relative_imports("runtime.py") == {"native", "pipeline"}
    assert relative_imports("native.py") == set()
    assert relative_imports("pipeline.py") == set()
    for name in ("native.py", "pipeline.py", "runtime.py"):
        assert project_imports(name)
        assert all(
            module.startswith("namisync.core.")
            for module in project_imports(name)
        )

    assert "WinDLL" not in inspect.getsource(NativeFileSystem)


def test_executor_public_facade_preserves_exact_exports_and_signatures() -> None:
    assert executor_facade.__all__ == [
        "BoundedFailurePolicy",
        "CopyPipelineMetrics",
        "ExecutorPolicies",
        "NativeCopyBackend",
        "NativeFileSystem",
        "OperationFailure",
        "RootAdmissionDiagnostic",
        "SystemClock",
        "UnsafeExecutionPath",
        "execute",
    ]
    assert executor_facade.NativeFileSystem is executor_module.NativeFileSystem
    assert (
        executor_facade.UnsafeExecutionPath
        is executor_module.UnsafeExecutionPath
    )
    assert executor_facade.NativeCopyBackend is executor_pipeline.NativeCopyBackend
    assert (
        executor_facade.CopyPipelineMetrics
        is executor_pipeline.CopyPipelineMetrics
    )
    assert (
        executor_facade.BoundedFailurePolicy
        is executor_runtime.BoundedFailurePolicy
    )
    assert executor_facade.ExecutorPolicies is executor_runtime.ExecutorPolicies
    assert executor_facade.OperationFailure is executor_runtime.OperationFailure
    assert executor_facade.SystemClock is executor_runtime.SystemClock
    assert executor_facade.execute is executor_runtime.execute
    assert issubclass(executor_facade.UnsafeExecutionPath, OSError)

    signatures = {
        name: str(inspect.signature(getattr(executor_facade, name)))
        for name in (
            "execute",
            "BoundedFailurePolicy",
            "ExecutorPolicies",
            "OperationFailure",
            "SystemClock",
            "NativeFileSystem",
            "NativeCopyBackend",
            "CopyPipelineMetrics",
        )
    }
    assert signatures == {
        "execute": (
            "(xset: 'ExecutionSet', ctx: 'RunContext', recorder: 'Recorder', "
            "policies: 'ExecutorPolicies', fs: 'ExecutorFileSystem', *, "
            "root_diagnostics: 'list[RootAdmissionDiagnostic] | None' = None) -> "
            "'OperationResult'"
        ),
        "BoundedFailurePolicy": (
            "(*, retries: 'int' = 3, initial_delay: 'float' = 0.05) -> "
            "'None'"
        ),
        "ExecutorPolicies": (
            "(copy_backend: 'CopyBackend', failure: 'FailurePolicy' = "
            "<factory>, clock: 'Clock' = <factory>, max_chunk_size: 'int' = "
            "4194304, max_retries: 'int' = 3, progress_interval_seconds: "
            "'float' = 0.1, monotonic: 'Callable[[], float]' = <built-in "
            "function monotonic>, sleep: 'Callable[[float], None]' = "
            "<built-in function sleep>) -> None"
        ),
        "OperationFailure": (
            "(reason: 'ExecutionReason', detail: 'str', *, cause: "
            "'Exception | None' = None) -> 'None'"
        ),
        "SystemClock": "()",
        "NativeFileSystem": "()",
        "NativeCopyBackend": (
            "(*, hasher_factory: 'HasherFactory', collect_metrics: 'bool' = "
            "False, queue_items: 'int' = 32, poll_seconds: 'float' = 0.01) -> 'None'"
        ),
        "CopyPipelineMetrics": (
            "(reader_blocked_seconds: 'float' = 0.0, writer_starved_seconds: "
            "'float' = 0.0, payload_high_water: 'int' = 0, reserved_bytes: "
            "'int' = 0, write_mode: 'str' = 'buffered', fallback_reason: "
            "'DirectWriteFallback | None' = None) -> None"
        ),
    }


def test_run_id_rejects_user_controlled_temp_name_material() -> None:
    with pytest.raises(ValueError):
        validated_run_id("../not-an-owned-id")
