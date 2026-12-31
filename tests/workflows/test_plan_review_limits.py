from __future__ import annotations

import gc
import zlib
from collections.abc import Iterator, Mapping
from dataclasses import replace
from datetime import datetime
from types import SimpleNamespace
from weakref import ref

import pytest

import namisync.core.review as review_module
import namisync.workflows.inventory as inventory_workflow_module
import namisync.workflows.sync as sync_workflow_module
from namisync.core.evidence import Outcome
from namisync.core.execution import ExecutionReview
from namisync.core.models import (
    IgnoreSet,
    Root,
    ScanResult,
    ScanWarning,
    ScanWarningCode,
)
from namisync.core.planning import (
    Assignment,
    FilterSet,
    MappingSnapshot,
    OperationKind,
    Plan,
    SyncOptions,
)
from namisync.core.preflight import (
    ObservedWorld,
    Refusal,
    RefusalCode,
    StatObservation,
    Subject,
    Verdict,
)
from namisync.core.review import (
    MAX_PLAN_REVIEW_ROWS,
    PlanReviewAdmission,
    PlanReviewProducerAdmission,
    ReviewFactLimitExceeded,
    ReviewLimitAxis,
    ReviewPopulation,
    ReviewTreeKind,
    _PlanReviewLimitSignal,
)
from namisync.core.session import Checkpoint, Disposition, RunContext, SessionState
from namisync.core.scalars import MAX_SIGNED_64
from namisync.modules.planner import plan
from namisync.modules.preflight import observe, preflight
from namisync.modules.scanner import WalkingScanner
from namisync.workflows.models import PlanArtifact, PlanRequest
from namisync.workflows.sync import run_plan
from tests._plan_review_fixtures import (
    SOURCE_ROOT,
    TARGET_ROOT,
    _ObservationFileSystem,
    _PrivatePlanFrameValue,
    _ScannerBackend,
    _directory,
    _file,
    _mapping,
    _parity_case,
    _raise_with_private_plan_frame,
    _scan,
    _two_mapping_items,
    _xset,
)


@pytest.mark.parametrize("bad", [[], {}, 42, "x" * 32768])
@pytest.mark.parametrize("subject", ["mount", "path"])
def test_saved_input_refuses_out_of_domain_subjects_before_the_next_frame(subject, bad):
    from namisync.core.models import VolumeId
    from namisync.core.planning import canonical_json_bytes
    from namisync.workflows import queued

    folder = SimpleNamespace(volume_id=VolumeId("1", "NTFS"), relative_path="")
    task = SimpleNamespace(execution=None, folders=(folder,), queue=SimpleNamespace(location_id=1))
    binding = queued.LocationBinding(folder.volume_id, "", "C:\\", ("C:\\",), False, 1)

    def frames():
        yield b"NamiSync/queue/1"
        if subject == "mount":
            yield next(queued._bindings(replace(binding, expected_mounts=("C:\\", "D:\\"))))
        else:
            yield from queued._bindings(binding)
            yield b"2"
        yield canonical_json_bytes(bad)
        pytest.fail("invalid subject was retained")

    with pytest.raises((TypeError, ValueError)):
        queued.decode_input(frames(), task, None)


@pytest.mark.parametrize("raw", [
    b'{"v":1,"v":1}', b'{"z":1,"a":2}', b'["\\u0061"]', b'[NaN]', b'[1e999]', b'[-0]',
])
def test_saved_record_requires_exact_canonical_json(raw):
    from namisync.workflows import queued

    with pytest.raises(ValueError):
        queued._read(iter([raw]))


def test_saved_progress_batches_bound_count_and_bytes(monkeypatch):
    from namisync.workflows import queued

    rows = list(range(queued._BATCH * 2 + 1))
    for malformed in ("12", {"1": None, "2": None}, [1], [1, 2, 3]):
        with pytest.raises(ValueError):
            queued._array(malformed, 2)
    batches = list(queued._batches(rows))
    assert len(batches) == 3
    assert list(queued._records(iter(batches), len(rows), True)) == rows
    for batch, count in ((b"[]", 1), (b"{}", 1), (b"[1,2]", 1), (b"[1]", 2),
                         (queued.canonical_json_bytes(rows), len(rows))):
        with pytest.raises(ValueError):
            list(queued._records(iter([batch]), count, True))
    monkeypatch.setattr(queued, "MAX_RECOVERY_FRAME", 8)
    split = list(queued._batches(rows))
    assert all(len(frame) <= 8 for frame in split)
    assert list(queued._records(iter(split), len(rows), True)) == rows
    with pytest.raises(ValueError):
        list(queued._batches(["oversized"]))


def test_saved_blocks_bound_expansion_and_preserve_split_frames():
    from namisync.workflows import queued

    # Split the next length header across blocks, followed by a full-size dependency frame.
    frames = [b"x" * (queued._BLOCK - 6), b"y" * queued.MAX_RECOVERY_FRAME, b"end"]
    blocks = list(queued._pack(iter(frames)))
    assert list(queued._unpack(iter(blocks))) == frames
    with pytest.raises(ValueError):
        list(queued._pack(iter([b"x" * (queued.MAX_RECOVERY_FRAME + 1)])))
    for bad in (
        [blocks[0][:-1]], [blocks[0] + blocks[0]], [blocks[0]],
        [zlib.compress(b"\0\0\0\1x")] * 2,
        [zlib.compress(b"x" * (queued._BLOCK + 1))], [zlib.compress(bytes(4))],
        [zlib.compress((queued.MAX_RECOVERY_FRAME + 1).to_bytes(4))], [b"broken"],
    ):
        with pytest.raises(ValueError):
            list(queued._unpack(iter(bad)))


def test_encoded_plan_cache_misses_on_changed_input_and_evicts_without_losing_frames(monkeypatch):
    from namisync.workflows import queued

    plans = queued.PackedPlans()
    calls = []
    request = SimpleNamespace(request_id="a")
    execution = SimpleNamespace(run_id="1", plan=object(), user_deselected=frozenset())

    def encode(req, run):
        calls.append(run.run_id)
        yield run.run_id.encode()

    monkeypatch.setattr(queued, "_plan", encode)
    first = list(plans.blocks(request, execution))
    monkeypatch.setattr(queued, "_CACHE_BYTES", len(first[0]))
    assert list(plans.blocks(request, execution)) == first and calls == ["1"]
    execution.user_deselected = frozenset({"excluded"})
    list(plans.blocks(request, execution))
    execution.plan = object()
    list(plans.blocks(request, execution))
    request = SimpleNamespace(request_id="a")
    list(plans.blocks(request, execution))
    assert calls == ["1"] * 4
    execution.run_id = "2"
    assert list(queued._unpack(plans.blocks(request, execution))) == [b"2"]
    execution.run_id = "1"
    assert list(plans.blocks(request, execution)) == first
    assert calls[-2:] == ["2", "1"]
    plans.discard("a")
    monkeypatch.setattr(queued, "_CACHE_BYTES", 1)
    assert list(plans.blocks(request, execution)) == list(plans.blocks(request, execution)) == first
    assert calls[-3:] == ["1"] * 3


def test_saved_copy_validates_intended_before_reusing_equal_source_stat():
    from namisync.workflows import queued
    from _identity_hash_fixtures import two_copy_plan

    op = two_copy_plan(True).operations[0]
    row = queued.operation_projection(op) | {"dependencies": 0, "excluded": False}

    def restore():
        frames = iter([queued.canonical_json_bytes(row)])
        return next(queued._operations(frames, 1, set(), PlanReviewAdmission(), queued._SavedValues()))

    restored = restore()
    assert restored == op
    assert restored.source_expected is restored.intended
    assert row["intended"]["nlink"] == 1
    row["intended"]["nlink"] = True
    with pytest.raises(TypeError):
        restore()


def test_saved_dependencies_and_stats_share_only_exact_validated_values():
    from namisync.workflows import queued
    from _identity_hash_fixtures import two_copy_plan

    first, second = two_copy_plan(True).operations
    child = replace(second, dependencies=(first.op_id,), prior_target_rel_path="B.txt",
                    prior_target_expected=replace(second.intended, mtime_ns=77))
    other = replace(child, op_id="c" * 32, target_rel_path="B.txt")
    joined = replace(second, op_id="d" * 32, dependencies=(other.op_id, child.op_id),
                     intended=child.prior_target_expected)
    frames = []
    for op in (first, child, other, joined):
        row = queued.operation_projection(op) | {"dependencies": len(op.dependencies), "excluded": False}
        frames.append(queued.canonical_json_bytes(row))
        if op.dependencies:
            frames.append("".join(op.dependencies).encode())

    def restore():
        return tuple(queued._operations(iter(frames), 4, set(), PlanReviewAdmission(), queued._SavedValues()))

    restored = restore()
    assert restored == (first, child, other, joined)
    parent, left, right, last = restored
    assert left.dependencies is right.dependencies
    assert left.dependencies[0] is parent.op_id
    assert last.dependencies[0] is right.op_id and last.dependencies[1] is left.op_id
    assert left.source_expected is right.intended
    assert left.metadata is left.intended.metadata
    assert left.prior_target_rel_path is right.target_rel_path
    assert left.prior_target_expected != left.intended
    assert last.intended is left.prior_target_expected and last.intended != last.source_expected

    frames[-1] = frames[-1][:-1]
    with pytest.raises(ValueError, match="invalid dependency block"):
        restore()


@pytest.mark.parametrize("phase", ["queued", "execute", "verify"])
def test_saved_sync_shares_exact_plan_facts_without_changing_results(phase):
    from _identity_hash_fixtures import NOW, execution_request
    from namisync.core.events import ItemOutcome
    from namisync.core.integrity import IntegrityOutcome, IntegrityResult
    from namisync.core.session import PhaseResult, PhaseStatus
    from namisync.workflows import queued
    from namisync.workflows.models import ExecutionCheckpoint, ExecutionRequest

    execution = execution_request(True).execution_set
    plan = execution.plan
    first, second = plan.operations
    source = queued.LocationBinding(plan.source_volume_id, "r314-source", "C:\\", ("C:\\",), False)
    target = queued.LocationBinding(plan.target_volume_id, "r314-target", "D:\\", ("D:\\",), False)
    request = PlanRequest("b" * 32, plan.source_root.path, plan.target_root.path, SyncOptions(), source, target, True)
    started = None if phase == "queued" else NOW
    task = SimpleNamespace(
        execution=SimpleNamespace(commitment=execution.commitment, plan_request_id=request.request_id,
                                  verify_after_execute=True),
        queue=SimpleNamespace(source=request.source_path, target=request.target_path, started_at=started),
        request_id=execution.run_id,
        folders=tuple(SimpleNamespace(volume_id=b.volume_id, relative_path=b.volume_relative_path)
                      for b in (source, target)),
    )
    current = queued.ExecuteContinuation(execution, True)
    items = ()
    if phase == "queued":
        execution.status.clear()
        execution.published_evidence.clear()
        execution.bytes_done_high_water = 0
    else:
        items = (ItemOutcome(first.op_id, first.kind, first.target_rel_path, Outcome.SUCCEEDED),)
    if phase == "verify":
        execution.status[second.op_id] = Outcome.FAILED
        current = sync_workflow_module._verify_continuation(
            execution, SessionState.FAILED, PhaseResult("execute", PhaseStatus.FAILED, 2, 2, 7, 12),
        )
        current.candidates.note_bytes_processed(7)
        current.candidates.mark_completed(first.op_id, 7)
        items += (
            ItemOutcome(second.op_id, second.kind, "B.txt", Outcome.FAILED),
            IntegrityOutcome(first.op_id, "1", "2", first.target_rel_path, IntegrityResult.VERIFIED),
        )
    checkpoint = ExecutionCheckpoint(ExecutionRequest(current, started))
    frames = list(queued.encode_input(checkpoint, request, items))
    options = queued.setup_options_view(request.options, verify_after_execute=True)
    restored, artifact, results = queued.decode_input(iter(frames), task, options)
    reopened = ExecutionCheckpoint(restored)
    assert reopened.saved_state() == checkpoint.saved_state()
    assert results == items
    assert list(queued.encode_input(reopened, artifact.request, results)) == frames
    op = artifact.plan.operations[0]
    assignment = artifact.plan.assignment.items[0]
    assert assignment.source_rel_path is assignment.target_rel_path is op.target_rel_path is op.source_rel_path
    assert assignment.source_rel_path_key is assignment.target_rel_path_key
    if started:
        assert next(iter(restored.execution_set.status)) is results[0].item_id is op.op_id
        assert results[0].path is op.target_rel_path
        evidence = restored.execution_set.published_evidence[op.op_id]
        assert evidence.recorded_identity.rel_path_key is assignment.target_rel_path_key
        assert evidence.attestation.subject.file_identity != op.intended.file_identity
    if phase == "verify":
        assert results[0].detail is results[1].detail
        assert results[1].path == "B.txt" != second.target_rel_path
        assert next(iter(restored.continuation.candidates.completed_bytes)) is results[2].item_id is op.op_id
        assert results[2].path is op.target_rel_path


def test_saved_input_refuses_oversize_and_malformed_frames_and_aggregate_reference_overflow():
    from namisync.workflows import queued
    from namisync.core.planning import canonical_json_bytes

    for bad in (b" " * (queued.MAX_RECOVERY_FRAME + 1), b"{}", b"null", b"[", b"1.0 "):
        with pytest.raises((TypeError, KeyError, ValueError)):
            queued._binding(iter([bad]), None)
    with pytest.raises(ValueError):
        queued._count(MAX_PLAN_REVIEW_ROWS + 1)
    admission = PlanReviewAdmission()
    admission.admit(domain_bytes=review_module.MAX_PLAN_DOMAIN_RETAINED_BYTES)
    row = dict(kind="copy", reason="source_only", blocked_reason=None, source_expected=None,
               target_expected=None, prior_target_expected=None, intended=None, metadata=None,
               dependencies=0, excluded=False, op_id="a"*32, target_rel_path="a", source_rel_path="a")
    stream = iter([canonical_json_bytes(row), canonical_json_bytes(dict(row, dependencies=1))])
    with pytest.raises(_PlanReviewLimitSignal):
        tuple(queued._operations(stream, 2, set(), admission, queued._SavedValues()))


@pytest.mark.parametrize(
    "name",
    ("representative", "identity", "unsupported", "incomplete", "cleanup"),
)
def test_protected_planner_observer_and_preflight_match_ordinary_semantics(
    name: str,
) -> None:
    source, target, mapping, marker = _parity_case(name)
    ordinary_plan = plan(
        source,
        target,
        mapping,
        SyncOptions(),
    )
    protected_plan = plan(
        source,
        target,
        mapping,
        SyncOptions(),
        review_admission=PlanReviewProducerAdmission(),
    )
    assert protected_plan == ordinary_plan
    assert protected_plan.fingerprint == ordinary_plan.fingerprint

    fs = _ObservationFileSystem(source, target)
    ordinary_xset = _xset(ordinary_plan)
    protected_xset = _xset(protected_plan)
    ordinary_world = observe(ordinary_xset, fs)
    protected_world = observe(
        protected_xset,
        fs,
        review_admission=PlanReviewProducerAdmission(),
    )
    assert protected_world == ordinary_world

    ordinary_verdict = preflight(ordinary_xset, ordinary_world)
    protected_verdict = preflight(
        protected_xset,
        protected_world,
        review_admission=PlanReviewProducerAdmission(),
    )
    assert protected_verdict == ordinary_verdict
    assert marker(protected_plan, protected_verdict)


@pytest.mark.parametrize("mode", ("noop", "excluded"))
def test_scan_wide_logical_sum_does_not_refuse_noncopy_work(
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
) -> None:
    _patch_workflow_roots(monkeypatch)
    files = (
        _file("one.bin", size=MAX_SIGNED_64),
        _file("two.bin", size=MAX_SIGNED_64),
    )
    source = _scan(SOURCE_ROOT, files=files)
    target = _scan(TARGET_ROOT, files=files if mode == "noop" else ())
    options = (
        SyncOptions()
        if mode == "noop"
        else SyncOptions(filters=FilterSet(("*.bin",)))
    )
    saved: list[PlanArtifact] = []

    def scanner(root, ignores, ctx, *, population_admission=None):
        del ignores, ctx, population_admission
        return source if root.root_id == "source" else target

    deps = _workflow_dependencies(saved, scanner=scanner)
    deps.observation_fs = _ObservationFileSystem(source, target)
    result = run_plan(
        _workflow_request(options),
        RunContext(lambda event: None, lambda: None),
        deps,
    )
    assert result.status is SessionState.COMPLETED
    kinds = {operation.kind for operation in saved[0].plan.operations}
    assert kinds == ({OperationKind.NOOP} if mode == "noop" else set())


def _patch_workflow_roots(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        sync_workflow_module,
        "_validated_roots",
        lambda source, target: (
            Root(source, "source"),
            Root(target, "target"),
        ),
    )


def _workflow_request(options: SyncOptions = SyncOptions()) -> PlanRequest:
    # Prepared against an existing ledger, so planning reads its correspondence.
    return PlanRequest(
        "a" * 32, SOURCE_ROOT.path, TARGET_ROOT.path, options, ledger_instance_id="c" * 32,
    )


def _workflow_scanner(
    root: Root,
    ignores: IgnoreSet,
    ctx: RunContext,
    *,
    population_admission: PlanReviewProducerAdmission | None = None,
) -> ScanResult:
    del ignores, ctx, population_admission
    return _scan(
        root,
        files=(_file("source.bin"),) if root.root_id == "source" else (),
    )


def _workflow_correspondence(
    source: ScanResult,
    target: ScanResult,
) -> MappingSnapshot:
    return _mapping(source, target)


def _workflow_dependencies(
    saved: list[PlanArtifact],
    *,
    scanner: object = _workflow_scanner,
    correspondence: object = _workflow_correspondence,
) -> SimpleNamespace:
    source = _scan(SOURCE_ROOT, files=(_file("source.bin"),))
    target = _scan(TARGET_ROOT)
    return SimpleNamespace(
        scanner=scanner,
        ignores=IgnoreSet(),
        correspondence=correspondence,
        planner=plan,
        observer=observe,
        observation_fs=_ObservationFileSystem(source, target),
        preflight=preflight,
        save_plan=saved.append,
    )


def _run(deps: object) -> object:
    return run_plan(
        _workflow_request(),
        RunContext(lambda event: None, lambda: None),
        deps,  # type: ignore[arg-type]
    )


@pytest.mark.parametrize(
    "warning",
    (
        ScanWarning(ScanWarningCode.ENUMERATION_ERROR, "locked", "denied"),
        ScanWarning(ScanWarningCode.ACCESS_DENIED, "locked", "denied"),
    ),
    ids=("unlisted", "not-a-listing-failure"),
)
def test_plan_review_refuses_changes_inside_a_target_folder_the_scan_could_not_list(
    monkeypatch: pytest.MonkeyPatch,
    warning: ScanWarning,
) -> None:
    _patch_workflow_roots(monkeypatch)
    saved: list[PlanArtifact] = []

    def scanner(
        root: Root,
        ignores: IgnoreSet,
        ctx: RunContext,
        *,
        population_admission: PlanReviewProducerAdmission | None = None,
    ) -> ScanResult:
        del ignores, ctx, population_admission
        if root.root_id == "source":
            return _scan(
                root,
                files=(_file("keep.bin"), _file(r"locked\clash.bin")),
                directories=(_directory(""), _directory("locked")),
            )
        return _scan(
            root,
            directories=(_directory(""), _directory("locked")),
            warnings=(warning,),
            complete=False,
        )

    result = _run(_workflow_dependencies(saved, scanner=scanner))

    assert result.status is SessionState.COMPLETED
    [artifact] = saved
    clash = next(
        operation
        for operation in artifact.plan.operations
        if operation.target_rel_path == r"locked\clash.bin"
    )
    assert clash.kind is OperationKind.COPY
    assert artifact.verdict.refusals == (
        (Refusal(RefusalCode.INCOMPLETE_TARGET_SCAN, clash.op_id, detail=r"locked\clash.bin"),)
        if warning.code is ScanWarningCode.ENUMERATION_ERROR
        else ()
    )


@pytest.mark.parametrize(
    "owner",
    (
        "event",
        "scanner",
        "correspondence",
        "planner",
        "observer",
        "preflight",
        "save",
    ),
)
def test_run_plan_retires_phase_failure_frames_without_changing_identity(
    monkeypatch: pytest.MonkeyPatch,
    owner: str,
) -> None:
    _patch_workflow_roots(monkeypatch)
    saved: list[PlanArtifact] = []
    deps = _workflow_dependencies(saved)
    failure = RuntimeError(f"{owner} failed")
    references: list[ref[_PrivatePlanFrameValue]] = []

    def fail(*args: object, **kwargs: object) -> None:
        del args, kwargs
        _raise_with_private_plan_frame(failure, references)

    if owner != "event":
        attribute = "save_plan" if owner == "save" else owner
        setattr(deps, attribute, fail)
    emit = fail if owner == "event" else lambda event: None

    with pytest.raises(RuntimeError) as raised:
        run_plan(
            _workflow_request(),
            RunContext(emit, lambda: None),
            deps,
        )

    assert raised.value is failure
    assert saved == []
    gc.collect()
    assert references and all(reference() is None for reference in references)


@pytest.mark.parametrize(
    ("population", "limit"),
    (
        ("scan-domain", 1),
        ("scan-warnings", 1),
        ("mapping-pairs", 1),
        ("mapping-ambiguous", 1),
        ("mapping-disqualified-source", 1),
        ("mapping-disqualified-target", 1),
        ("plan-assignment", 1),
        ("plan-operations", 1),
        ("verdict-refusals", 2),
    ),
)
def test_each_raw_population_refuses_first_excess_before_save(
    monkeypatch: pytest.MonkeyPatch,
    population: str,
    limit: int,
) -> None:
    monkeypatch.setattr(review_module, "MAX_PLAN_REVIEW_ROWS", limit)
    _patch_workflow_roots(monkeypatch)
    calls: list[str] = []
    saved: list[PlanArtifact] = []
    original_plan_adoption = sync_workflow_module.adopt_plan_candidate

    def track_plan_adoption(
        value: object,
        source: ScanResult,
        target: ScanResult,
        options: SyncOptions,
        *,
        review_admission: PlanReviewProducerAdmission | None = None,
        checkpoint: Checkpoint | None = None,
    ) -> Plan:
        calls.append("plan-adoption")
        return original_plan_adoption(
            value,
            source,
            target,
            options,
            review_admission=review_admission,
            checkpoint=checkpoint,
        )

    monkeypatch.setattr(
        sync_workflow_module,
        "adopt_plan_candidate",
        track_plan_adoption,
    )

    def scanner(
        root: Root,
        ignores: IgnoreSet,
        ctx: RunContext,
        *,
        population_admission: PlanReviewProducerAdmission | None = None,
    ) -> ScanResult:
        del ignores, ctx, population_admission
        calls.append(f"scan-{root.root_id}")
        if root.root_id == "source" and population == "scan-domain":
            return _scan(
                root,
                files=(_file("one.bin"), _file("two.bin")),
            )
        if root.root_id == "source" and population == "scan-warnings":
            return _scan(
                root,
                warnings=(
                    ScanWarning(ScanWarningCode.DISAPPEARED, "one.bin"),
                    ScanWarning(ScanWarningCode.DISAPPEARED, "two.bin"),
                ),
            )
        if population == "verdict-refusals":
            return _scan(
                root,
                files=(_file("obsolete.bin"),)
                if root.root_id == "target"
                else (),
            )
        if population == "plan-assignment":
            return _scan(
                root,
                files=(_file("one.bin"),)
                if root.root_id == "source"
                else (),
            )
        if population == "plan-operations":
            return _scan(
                root,
                files=(
                    _file(
                        "new.bin" if root.root_id == "source" else "old.bin"
                    ),
                ),
            )
        return _scan(root)

    def correspondence(
        source: ScanResult,
        target: ScanResult,
    ) -> MappingSnapshot:
        calls.append("correspondence")
        values = _two_mapping_items()
        mapping_fields = {
            "mapping-pairs": "pairs",
            "mapping-ambiguous": "ambiguous_source_keys",
            "mapping-disqualified-source": "disqualified_source_identities",
            "mapping-disqualified-target": "disqualified_target_identities",
        }
        if population in mapping_fields:
            field_name = mapping_fields[population]
            return replace(
                _mapping(source, target),
                **{field_name: values[field_name]},
            )
        return _mapping(source, target)

    def planner(
        source: ScanResult,
        target: ScanResult,
        mapping: MappingSnapshot,
        options: SyncOptions,
        *,
        review_admission: PlanReviewProducerAdmission | None = None,
        checkpoint: Checkpoint | None = None,
    ) -> Plan:
        calls.append("planner")
        value = plan(
            source,
            target,
            mapping,
            options,
        )
        if population == "plan-assignment":
            item = value.assignment.items[0]
            assignment = replace(value.assignment, items=(item, item))
            return replace(value, assignment=assignment)
        if population == "plan-operations":
            assert len(value.operations) == 2
            calls.append("planner-return")
        del review_admission, checkpoint
        return value

    def observer(
        execution_set: ExecutionReview,
        fs: object,
        *,
        plan_review: bool = False,
        review_admission: PlanReviewProducerAdmission | None = None,
    ) -> ObservedWorld:
        del review_admission
        calls.append("observer")
        return observe(execution_set, fs, plan_review=plan_review)  # type: ignore[arg-type]

    def preflight_callback(
        execution_set: ExecutionReview,
        world: ObservedWorld,
        *,
        plan_review: bool = False,
        review_admission: PlanReviewProducerAdmission | None = None,
        unenumerated_target_keys: frozenset[str] = frozenset(),
    ) -> Verdict:
        del execution_set, review_admission
        calls.append("preflight")
        if population == "verdict-refusals":
            return Verdict(
                False,
                tuple(
                    Refusal(RefusalCode.ROOTS_OVERLAP, detail=str(index))
                    for index in range(3)
                ),
                world,
            )
        raise AssertionError("preflight should not be reached")

    deps = _workflow_dependencies(
        saved,
        scanner=scanner,
        correspondence=correspondence,
    )
    deps.planner = planner
    deps.observer = observer
    deps.preflight = preflight_callback
    result = _run(deps)

    assert result.status is SessionState.REFUSED
    assert result.disposition is Disposition.UNRUN
    expected_fact = (
        ReviewFactLimitExceeded.plan_informational_rows()
        if population in {"scan-warnings", "verdict-refusals"}
        else ReviewFactLimitExceeded.plan_domain_rows()
    )
    assert result.review_fact_limit == expected_fact
    if population.startswith("scan-"):
        assert "scan-source" in calls and "scan-target" not in calls
    elif population.startswith("mapping-"):
        assert "correspondence" in calls and "planner" not in calls
    elif population.startswith("plan-"):
        assert "planner" in calls
        assert "plan-adoption" in calls
        assert "observer" not in calls
        if population == "plan-operations":
            assert "planner-return" in calls
    else:
        assert "preflight" in calls
    assert saved == []


@pytest.mark.parametrize(
    ("source", "expected_fact"),
    (
        ("producer", ReviewFactLimitExceeded.plan_domain_rows()),
        (
            "retained",
            ReviewFactLimitExceeded.plan_domain_retained_bytes(),
        ),
        ("logical-overflow", ReviewFactLimitExceeded.plan_logical_bytes()),
    ),
)
def test_workflow_copies_and_retires_authorized_review_limits(
    monkeypatch: pytest.MonkeyPatch,
    source: str,
    expected_fact: ReviewFactLimitExceeded,
) -> None:
    _patch_workflow_roots(monkeypatch)
    saved: list[PlanArtifact] = []
    retained_errors: list[_PlanReviewLimitSignal] = []
    graph_references: list[ref[_PrivatePlanFrameValue]] = []

    def reraising(error: _PlanReviewLimitSignal) -> None:
        retained_errors.append(error)
        _raise_with_private_plan_frame(error, graph_references)

    def scanner(
        root: Root,
        ignores: IgnoreSet,
        ctx: RunContext,
        *,
        population_admission: PlanReviewProducerAdmission | None = None,
    ) -> ScanResult:
        assert population_admission is not None
        if source == "producer":
            try:
                population_admission.require_source_rows(
                    MAX_PLAN_REVIEW_ROWS + 1
                )
            except _PlanReviewLimitSignal as error:
                reraising(error)
        if root.root_id == "source" and source == "logical-overflow":
            return _scan(
                root,
                files=(
                    _file("maximum.bin", size=MAX_SIGNED_64),
                    _file("extra.bin", size=1),
                ),
            )
        return _workflow_scanner(
            root,
            ignores,
            ctx,
            population_admission=population_admission,
        )

    deps = _workflow_dependencies(saved, scanner=scanner)
    if source == "retained":
        monkeypatch.setattr(
            review_module,
            "MAX_PLAN_DOMAIN_RETAINED_BYTES",
            0,
        )
        original_admit = sync_workflow_module.admit_retained_plan_scan

        def admit_retained(
            value: ScanResult,
            admission: PlanReviewAdmission,
        ) -> None:
            try:
                original_admit(value, admission)
            except _PlanReviewLimitSignal as error:
                reraising(error)

        monkeypatch.setattr(
            sync_workflow_module,
            "admit_retained_plan_scan",
            admit_retained,
        )
    elif source == "logical-overflow":
        original_plan = deps.planner

        def planner(*args: object, **kwargs: object) -> Plan:
            try:
                return original_plan(*args, **kwargs)
            except _PlanReviewLimitSignal as error:
                reraising(error)

        deps.planner = planner

    result = _run(deps)

    assert result.status is SessionState.REFUSED
    assert result.disposition is Disposition.UNRUN
    assert result.review_fact_limit == expected_fact
    assert saved == []
    assert retained_errors
    assert type(retained_errors[0]) is _PlanReviewLimitSignal
    assert result.review_fact_limit is not retained_errors[0].fact
    assert all(
        BaseException.__dict__["__traceback__"].__get__(error, type(error))
        is None
        and BaseException.__dict__["__cause__"].__get__(error, type(error))
        is None
        and BaseException.__dict__["__context__"].__get__(error, type(error))
        is None
        for error in retained_errors
    )
    gc.collect()
    assert graph_references
    assert all(reference() is None for reference in graph_references)


@pytest.mark.parametrize("source", ("event", "correspondence", "policy", "scanner"))
def test_ordinary_review_limit_lookalike_keeps_failure_identity(
    monkeypatch: pytest.MonkeyPatch,
    source: str,
) -> None:
    class ReviewLimitLookalike(ValueError):
        def __init__(self) -> None:
            super().__init__("review_fact_limit_exceeded")
            self.fact = ReviewFactLimitExceeded.plan_domain_rows()

    _patch_workflow_roots(monkeypatch)
    saved: list[PlanArtifact] = []
    raw_error = ReviewLimitLookalike()

    def raise_spoof(*_args, **_kwargs):
        raise raw_error

    deps = _workflow_dependencies(
        saved,
        scanner=(
            raise_spoof
            if source == "scanner"
            else _workflow_scanner
        ),
        correspondence=(
            raise_spoof
            if source == "correspondence"
            else _workflow_correspondence
        ),
    )
    options = SyncOptions()
    if source == "policy":
        class SpoofingPolicy:
            name = "spoof"
            version = "1"

            def assign(self, *_args):
                raise raw_error

        options = SyncOptions(
            destination_policy=SpoofingPolicy(),  # type: ignore[arg-type]
        )
    emit = raise_spoof if source == "event" else lambda event: None

    with pytest.raises(ReviewLimitLookalike) as raised:
        run_plan(
            _workflow_request(options),
            RunContext(emit, lambda: None),
            deps,
        )

    assert raised.value is raw_error
    assert raised.value.__cause__ is raised.value.__context__ is None
    assert saved == []


@pytest.mark.parametrize(
    ("provenance", "source"),
    [
        *(("untagged", source) for source in (
            "phase-delivery", "scanner", "correspondence", "planner",
            "observer", "preflight", "destination-policy", "nested-scanner",
            "nested-observer-clock", "nested-world-mapping",
        )),
        ("different-run", "scanner"),
    ],
)
def test_unadmitted_exact_plan_signal_cannot_become_refusal(
    monkeypatch: pytest.MonkeyPatch,
    provenance: str,
    source: str,
) -> None:
    _patch_workflow_roots(monkeypatch)
    saved: list[PlanArtifact] = []
    if provenance == "untagged":
        raw_error = _PlanReviewLimitSignal(
            ReviewFactLimitExceeded.plan_domain_rows()
        )
    else:
        different_run = PlanReviewProducerAdmission()
        try:
            different_run.require_source_rows(MAX_PLAN_REVIEW_ROWS + 1)
        except _PlanReviewLimitSignal as error:
            raw_error = error
        else:
            raise AssertionError("different-run first excess was admitted")
    graph_references: list[ref[_PrivatePlanFrameValue]] = []

    def fail(*args: object, **kwargs: object) -> None:
        del args, kwargs
        _raise_with_private_plan_frame(raw_error, graph_references)

    deps = _workflow_dependencies(saved)
    options = SyncOptions()
    emit = fail if source == "phase-delivery" else lambda _event: None
    if source in {
        "scanner",
        "correspondence",
        "planner",
        "observer",
        "preflight",
    }:
        setattr(deps, source, fail)
    elif source == "destination-policy":
        class FailingPolicy:
            name = "unadmitted"
            version = "1"

            def assign(self, *_args: object) -> object:
                fail()

        options = SyncOptions(
            destination_policy=FailingPolicy(),  # type: ignore[arg-type]
        )
    elif source == "nested-scanner":
        class FailingBackend(_ScannerBackend):
            def resolve_root(self, path: str) -> str:
                del path
                fail()

        deps.scanner = WalkingScanner(FailingBackend()).scan
    elif source == "nested-observer-clock":
        class FailingClock(_ObservationFileSystem):
            def now_utc(self) -> datetime:
                fail()

        deps.observation_fs = FailingClock(
            _scan(SOURCE_ROOT, files=(_file("source.bin"),)),
            _scan(TARGET_ROOT),
        )
    elif source == "nested-world-mapping":
        class FailingMapping(Mapping[Subject, StatObservation]):
            def __len__(self) -> int:
                return 0

            def __iter__(self) -> Iterator[Subject]:
                fail()

            def __getitem__(self, key: Subject) -> StatObservation:
                raise KeyError(key)

        def observer(
            execution_set: ExecutionReview,
            fs: object,
            *,
            plan_review: bool = False,
            review_admission: PlanReviewProducerAdmission | None = None,
        ) -> ObservedWorld:
            world = observe(
                execution_set,
                fs,  # type: ignore[arg-type]
                plan_review=plan_review,
                review_admission=review_admission,
            )
            return replace(world, stats=FailingMapping())

        deps.observer = observer

    with pytest.raises(
        RuntimeError,
        match="^unadmitted collaborator raised a review fact limit$",
    ) as raised:
        run_plan(
            _workflow_request(options),
            RunContext(emit, lambda: None),
            deps,
        )

    assert raised.value.__cause__ is raised.value.__context__ is None
    assert saved == []
    assert BaseException.__dict__["__traceback__"].__get__(
        raw_error,
        type(raw_error),
    ) is None
    assert BaseException.__dict__["__cause__"].__get__(
        raw_error,
        type(raw_error),
    ) is None
    assert BaseException.__dict__["__context__"].__get__(
        raw_error,
        type(raw_error),
    ) is None
    gc.collect()
    assert graph_references
    assert all(reference() is None for reference in graph_references)


def test_exact_plan_signal_with_inventory_fact_is_invalid_and_never_saved(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_workflow_roots(monkeypatch)
    saved: list[PlanArtifact] = []
    graph_references: list[ref[_PrivatePlanFrameValue]] = []
    raw_error = _PlanReviewLimitSignal(
        ReviewFactLimitExceeded(
            "review_fact_limit_exceeded",
            ReviewTreeKind.INVENTORY,
            ReviewPopulation.DOMAIN,
            ReviewLimitAxis.ROWS,
            MAX_PLAN_REVIEW_ROWS,
            None,
        )
    )

    def scanner(
        *_args,
        population_admission: PlanReviewProducerAdmission | None = None,
        **_kwargs,
    ) -> ScanResult:
        assert population_admission is not None
        _raise_with_private_plan_frame(raw_error, graph_references)

    with pytest.raises(
        RuntimeError,
        match="^plan review limit failure is invalid$",
    ):
        _run(_workflow_dependencies(saved, scanner=scanner))

    assert saved == []
    assert BaseException.__dict__["__traceback__"].__get__(
        raw_error,
        type(raw_error),
    ) is None
    gc.collect()
    assert graph_references
    assert all(reference() is None for reference in graph_references)


def test_inventory_signal_keeps_identity_across_plan_domain(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_workflow_roots(monkeypatch)
    saved: list[PlanArtifact] = []
    raw_error = inventory_workflow_module._InventoryReviewLimitSignal(
        ReviewFactLimitExceeded(
            "review_fact_limit_exceeded",
            ReviewTreeKind.INVENTORY,
            ReviewPopulation.DOMAIN,
            ReviewLimitAxis.ROWS,
            MAX_PLAN_REVIEW_ROWS,
            None,
        )
    )

    def scanner(*_args: object, **_kwargs: object) -> ScanResult:
        raise raw_error

    with pytest.raises(
        inventory_workflow_module._InventoryReviewLimitSignal
    ) as raised:
        _run(_workflow_dependencies(saved, scanner=scanner))

    assert raised.value is raw_error
    assert saved == []


def test_exact_plan_signal_from_save_callback_is_not_demoted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_workflow_roots(monkeypatch)
    raw_error = _PlanReviewLimitSignal(
        ReviewFactLimitExceeded.plan_domain_rows()
    )
    deps = _workflow_dependencies([])

    def save_plan(_artifact: PlanArtifact) -> None:
        raise raw_error

    deps.save_plan = save_plan
    with pytest.raises(_PlanReviewLimitSignal) as raised:
        _run(deps)

    assert raised.value is raw_error


def test_workflow_accepts_planner_issued_logical_byte_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_workflow_roots(monkeypatch)
    saved: list[PlanArtifact] = []
    source = _scan(
        SOURCE_ROOT,
        files=(
            _file("maximum.bin", size=MAX_SIGNED_64),
            _file("extra.bin", size=1),
        ),
    )
    target = _scan(TARGET_ROOT)

    def scanner(
        root: Root,
        ignores: IgnoreSet,
        ctx: RunContext,
        *,
        population_admission: PlanReviewProducerAdmission | None = None,
    ) -> ScanResult:
        del ignores, ctx, population_admission
        return source if root.root_id == "source" else target

    deps = _workflow_dependencies(saved, scanner=scanner)
    deps.observation_fs = _ObservationFileSystem(source, target)
    result = _run(deps)

    assert result.status is SessionState.REFUSED
    assert result.disposition is Disposition.UNRUN
    assert result.review_fact_limit == (
        ReviewFactLimitExceeded.plan_logical_bytes()
    )
    assert saved == []


def test_workflow_producers_receive_only_counter_free_admission_capability(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_workflow_roots(monkeypatch)
    saved: list[PlanArtifact] = []
    admissions: list[PlanReviewProducerAdmission] = []

    def capture(admission: PlanReviewProducerAdmission | None) -> None:
        assert type(admission) is PlanReviewProducerAdmission
        assert not hasattr(admission, "admit")
        assert not hasattr(admission, "fresh")
        admissions.append(admission)

    def scanner(
        root: Root,
        ignores: IgnoreSet,
        ctx: RunContext,
        *,
        population_admission: PlanReviewProducerAdmission | None = None,
    ) -> ScanResult:
        del ignores, ctx
        capture(population_admission)
        return _scan(
            root,
            files=(_file("source.bin"),)
            if root.root_id == "source"
            else (),
        )

    def correspondence(
        source: ScanResult,
        target: ScanResult,
    ) -> MappingSnapshot:
        return _mapping(source, target)

    def planner(
        source: ScanResult,
        target: ScanResult,
        mapping: MappingSnapshot,
        options: SyncOptions,
        *,
        review_admission: PlanReviewProducerAdmission | None = None,
        checkpoint: Checkpoint | None = None,
    ) -> Plan:
        del checkpoint
        capture(review_admission)
        return plan(source, target, mapping, options)

    def observer(
        execution_set: ExecutionReview,
        fs: object,
        *,
        plan_review: bool = False,
        review_admission: PlanReviewProducerAdmission | None = None,
    ) -> ObservedWorld:
        capture(review_admission)
        return observe(execution_set, fs, plan_review=plan_review)  # type: ignore[arg-type]

    def preflight_callback(
        execution_set: ExecutionReview,
        world: ObservedWorld,
        *,
        plan_review: bool = False,
        review_admission: PlanReviewProducerAdmission | None = None,
        unenumerated_target_keys: frozenset[str] = frozenset(),
    ) -> Verdict:
        capture(review_admission)
        return preflight(execution_set, world, plan_review=plan_review, unenumerated_target_keys=unenumerated_target_keys)

    deps = _workflow_dependencies(
        saved,
        scanner=scanner,
        correspondence=correspondence,
    )
    deps.planner = planner
    deps.observer = observer
    deps.preflight = preflight_callback
    result = _run(deps)
    assert result.status is SessionState.COMPLETED
    assert len(saved) == 1
    assert len(admissions) == 5
    assert len({id(admission) for admission in admissions}) == 1


def test_workflow_adopts_immutable_results_once_and_detaches_mapping(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_workflow_roots(monkeypatch)
    saved: list[PlanArtifact] = []
    raw: dict[str, object] = {}
    adoption_calls: list[ScanResult] = []
    original_adopt = sync_workflow_module.adopt_plan_scan_result
    plan_adoption_calls: list[object] = []
    original_plan_adoption = sync_workflow_module.adopt_plan_candidate

    def track_adoption(
        value: ScanResult,
        admission: PlanReviewProducerAdmission,
    ) -> ScanResult:
        adoption_calls.append(value)
        return original_adopt(value, admission)

    monkeypatch.setattr(
        sync_workflow_module,
        "adopt_plan_scan_result",
        track_adoption,
    )

    def track_plan_adoption(
        value: object,
        source: ScanResult,
        target: ScanResult,
        options: SyncOptions,
        *,
        review_admission: PlanReviewProducerAdmission | None = None,
        checkpoint: Checkpoint | None = None,
    ) -> Plan:
        plan_adoption_calls.append(value)
        return original_plan_adoption(
            value,
            source,
            target,
            options,
            review_admission=review_admission,
            checkpoint=checkpoint,
        )

    monkeypatch.setattr(
        sync_workflow_module,
        "adopt_plan_candidate",
        track_plan_adoption,
    )

    def scanner(
        root: Root,
        ignores: IgnoreSet,
        ctx: RunContext,
        *,
        population_admission: PlanReviewProducerAdmission | None = None,
    ) -> ScanResult:
        del ignores, ctx, population_admission
        value = _scan(
            root,
            files=(
                (_file("source.bin"),)
                if root.root_id == "source"
                else ()
            ),
        )
        raw[root.root_id] = value
        return value

    def correspondence(
        source: ScanResult,
        target: ScanResult,
    ) -> MappingSnapshot:
        assert source is raw["source"]
        assert target is raw["target"]
        assert [record.rel_path for record in source.files] == ["source.bin"]
        value = _mapping(source, target)
        raw["mapping"] = value
        return value

    def planner(
        source: ScanResult,
        target: ScanResult,
        mapping: MappingSnapshot,
        options: SyncOptions,
        *,
        review_admission: PlanReviewProducerAdmission | None = None,
        checkpoint: Checkpoint | None = None,
    ) -> Plan:
        del review_admission, checkpoint
        assert source is raw["source"]
        assert target is raw["target"]
        assert mapping is not raw["mapping"]
        assert mapping.ambiguous_source_keys == frozenset()
        value = plan(source, target, mapping, options)
        raw["plan"] = value
        return value

    def observer(
        review: ExecutionReview,
        fs: object,
        *,
        plan_review: bool = False,
        review_admission: PlanReviewProducerAdmission | None = None,
    ) -> ObservedWorld:
        del review_admission
        assert type(review) is ExecutionReview
        assert review.plan is raw["plan"]
        assert len(review.plan.operations) == 1
        with pytest.raises(TypeError):
            review.status[review.plan.operations[0].op_id] = Outcome.SUCCEEDED
        raw["review"] = review
        value = observe(review, fs, plan_review=plan_review)  # type: ignore[arg-type]
        raw["world"] = value
        return value

    def preflight_callback(
        review: ExecutionReview,
        world: ObservedWorld,
        *,
        plan_review: bool = False,
        review_admission: PlanReviewProducerAdmission | None = None,
        unenumerated_target_keys: frozenset[str] = frozenset(),
    ) -> Verdict:
        del review_admission
        assert review is raw["review"]
        assert world is raw["world"]
        assert world.roots
        root_id = next(iter(world.roots))
        with pytest.raises(TypeError):
            world.roots[root_id] = world.roots[root_id]
        raw["adopted_world"] = world
        value = preflight(review, world, plan_review=plan_review, unenumerated_target_keys=unenumerated_target_keys)
        raw["verdict"] = value
        return value

    deps = _workflow_dependencies(
        saved,
        scanner=scanner,
        correspondence=correspondence,
    )
    deps.planner = planner
    deps.observer = observer
    deps.preflight = preflight_callback
    result = _run(deps)
    assert result.status is SessionState.COMPLETED
    artifact = saved[0]
    assert len(adoption_calls) == 2
    assert plan_adoption_calls == [raw["plan"]]
    assert adoption_calls[0] is raw["source"]
    assert adoption_calls[1] is raw["target"]
    for scan, original in ((artifact.source_scan, raw["source"]), (artifact.target_scan, raw["target"])):
        assert scan.directories is original.directories
        assert scan.warnings is original.warnings
        assert not hasattr(scan, "files") and not hasattr(scan, "unsupported")
        assert scan.recall.file_count == 0 and not scan.recall_keys
    assert len(artifact.plan.operations) == 1
    assert artifact.verdict.observed.roots
    assert artifact.plan is raw["plan"]
    assert artifact.plan is raw["review"].plan
    assert artifact.verdict.observed is raw["world"]
    assert artifact.verdict.observed is raw["adopted_world"]
    assert artifact.verdict is raw["verdict"]
    assert artifact.verdict.refusals == ()


def test_workflow_admitted_world_refuses_ordinary_mapping_mutation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_workflow_roots(monkeypatch)
    saved: list[PlanArtifact] = []
    deps = _workflow_dependencies(saved)

    def read_only_preflight(
        review: ExecutionReview,
        world: ObservedWorld,
        *,
        plan_review: bool = False,
        review_admission: PlanReviewProducerAdmission | None = None,
        unenumerated_target_keys: frozenset[str] = frozenset(),
    ) -> Verdict:
        del review_admission
        root_id = next(iter(world.roots))
        with pytest.raises(TypeError):
            world.roots[root_id] = world.roots[root_id]
        return preflight(review, world, plan_review=plan_review, unenumerated_target_keys=unenumerated_target_keys)

    deps.preflight = read_only_preflight
    assert _run(deps).status is SessionState.COMPLETED
    assert len(saved) == 1


def test_preflight_equal_replacement_world_is_ordinary_identity_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(review_module, "MAX_PLAN_REVIEW_ROWS", 4)
    _patch_workflow_roots(monkeypatch)
    saved: list[PlanArtifact] = []
    deps = _workflow_dependencies(saved)

    def replacing_preflight(
        execution_set: ExecutionReview,
        world: ObservedWorld,
        *,
        plan_review: bool = False,
        review_admission: PlanReviewProducerAdmission | None = None,
        unenumerated_target_keys: frozenset[str] = frozenset(),
    ) -> Verdict:
        del execution_set, review_admission
        replacement = replace(world)
        assert replacement == world and replacement is not world
        return Verdict(True, (), replacement)

    deps.preflight = replacing_preflight
    with pytest.raises(ValueError, match="observed a different world"):
        _run(deps)
    assert saved == []


def test_run_plan_freezes_request_fields_before_policy_access(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    original_id = "a" * 32
    drifted_id = "b" * 32
    saved: list[PlanArtifact] = []
    observed_run_ids: list[str] = []

    class MutatingPolicy:
        request: PlanRequest

        @property
        def name(self) -> str:
            object.__setattr__(self.request, "request_id", drifted_id)
            object.__setattr__(self.request, "source_path", r"E:\drift")
            object.__setattr__(self.request, "target_path", r"F:\drift")
            return "identity"

        version = "1"

        def assign(
            self,
            records: object,
            meta: object,
            target: object,
        ) -> Assignment:
            return SyncOptions().destination_policy.assign(  # type: ignore[arg-type]
                records,
                meta,
                target,
            )

    policy = MutatingPolicy()
    request = PlanRequest(
        original_id,
        SOURCE_ROOT.path,
        TARGET_ROOT.path,
        SyncOptions(destination_policy=policy),  # type: ignore[arg-type]
    )
    policy.request = request
    _patch_workflow_roots(monkeypatch)
    deps = _workflow_dependencies(saved)
    real_observer = deps.observer

    def recording_observer(
        execution_set: ExecutionReview,
        fs: object,
        *,
        plan_review: bool = False,
        review_admission: PlanReviewProducerAdmission | None = None,
    ) -> ObservedWorld:
        observed_run_ids.append(str(execution_set.run_id))
        return real_observer(
            execution_set,
            fs,
            plan_review=plan_review,
            review_admission=review_admission,
        )

    deps.observer = recording_observer
    result = run_plan(
        request,
        RunContext(lambda event: None, lambda: None),
        deps,
    )
    assert result.status is SessionState.COMPLETED
    assert observed_run_ids == [original_id]
    artifact = saved[0]
    assert artifact.request.request_id == original_id
    assert artifact.request.source_path == SOURCE_ROOT.path
    assert artifact.request.target_path == TARGET_ROOT.path
    assert request.request_id == drifted_id


@pytest.mark.parametrize(
    ("axis", "expected_fact"),
    (
        ("domain", ReviewFactLimitExceeded.plan_domain_retained_bytes()),
        (
            "informational",
            ReviewFactLimitExceeded.plan_informational_retained_bytes(),
        ),
    ),
)
def test_workflow_accepts_exact_final_retention_and_refuses_first_extra(
    monkeypatch: pytest.MonkeyPatch,
    axis: str,
    expected_fact: ReviewFactLimitExceeded,
) -> None:
    _patch_workflow_roots(monkeypatch)

    def refusing_preflight(
        execution_set: ExecutionReview,
        world: ObservedWorld,
        *,
        plan_review: bool = False,
        review_admission: PlanReviewProducerAdmission | None = None,
        unenumerated_target_keys: frozenset[str] = frozenset(),
    ) -> Verdict:
        del execution_set, review_admission
        return Verdict(
            False,
            (Refusal(RefusalCode.ROOTS_OVERLAP),),
            world,
        )

    baseline_saved: list[PlanArtifact] = []
    baseline = _workflow_dependencies(baseline_saved)
    if axis == "informational":
        baseline.preflight = refusing_preflight
    assert _run(baseline).status is SessionState.COMPLETED
    artifact = baseline_saved[0]
    # The scanner supplies one source file and an empty target. Charge
    # both full scans before releasing the file at publication.
    scan_domain_slots = 1 + len(artifact.source_scan.directories) + len(artifact.target_scan.directories)
    plan_slots = (
        sum(1 + len(op.dependencies) for op in artifact.plan.operations)
        + len(artifact.plan.assignment.items)
        + len(artifact.plan.required_volumes)
    )
    world = artifact.verdict.observed
    world_slots = (
        2 * len(world.stats)
        + 2 * len(world.paths)
        + len(world.target_parent_paths)
        + 2 * len(world.roots)
    )
    informational_slots = (
        len(artifact.source_scan.warnings)
        + len(artifact.target_scan.warnings)
        + len(artifact.verdict.refusals)
    )
    exact = review_module.PLAN_SOURCE_REFERENCE_BYTES * (
        scan_domain_slots + plan_slots + world_slots
        if axis == "domain"
        else informational_slots
    )
    limit_name = (
        "MAX_PLAN_DOMAIN_RETAINED_BYTES"
        if axis == "domain"
        else "MAX_PLAN_INFORMATIONAL_RETAINED_BYTES"
    )

    exact_saved: list[PlanArtifact] = []
    exact_deps = _workflow_dependencies(exact_saved)
    if axis == "informational":
        exact_deps.preflight = refusing_preflight
    monkeypatch.setattr(review_module, limit_name, exact)
    assert _run(exact_deps).status is SessionState.COMPLETED
    assert len(exact_saved) == 1

    refused_saved: list[PlanArtifact] = []
    refused_deps = _workflow_dependencies(refused_saved)
    if axis == "informational":
        refused_deps.preflight = refusing_preflight
    monkeypatch.setattr(review_module, limit_name, exact - 1)
    refused = _run(refused_deps)
    assert refused.status is SessionState.REFUSED
    assert refused.disposition is Disposition.UNRUN
    assert refused.review_fact_limit == expected_fact
    assert refused_saved == []
