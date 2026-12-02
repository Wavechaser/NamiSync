from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import replace
from datetime import datetime, timedelta, timezone, tzinfo
from types import MappingProxyType, SimpleNamespace

import pytest

import namisync.core.review as review_module
from namisync.core.planning import OperationKind, SyncOptions
from namisync.core.preflight import (
    ObservedWorld,
    Refusal,
    RefusalCode,
    RootObservation,
    StatObservation,
    Subject,
    Verdict,
)
from namisync.core.review import (
    MAX_PLAN_REVIEW_ROWS,
    PlanReviewProducerAdmission,
    ReviewFactLimitExceeded,
    _PlanReviewLimitSignal,
)
from namisync.modules.planner import plan
from namisync.modules.preflight import (
    adopt_plan_observed_world,
    adopt_plan_verdict,
    observe,
    preflight,
)
from tests._plan_review_fixtures import (
    NOW,
    SOURCE_ROOT,
    TARGET_ROOT,
    _ObservationFileSystem,
    _file,
    _parity_case,
    _planned,
    _scan,
    _xset,
)


class _DeclaredMapping(Mapping[object, object]):
    def __init__(self, values: Mapping[object, object]) -> None:
        self._values = dict(values)

    def __getitem__(self, key: object) -> object:
        return self._values[key]

    def __iter__(self) -> Iterator[object]:
        return iter(self._values)

    def __len__(self) -> int:
        return len(self._values)

    def __deepcopy__(self, memo: object) -> object:
        del memo
        raise AssertionError("declared mapping was deep-copied")


class _LyingLengthMapping(_DeclaredMapping):
    def __len__(self) -> int:
        return MAX_PLAN_REVIEW_ROWS + 1


class _DuplicateItemMapping(_DeclaredMapping):
    def __iter__(self) -> Iterator[object]:
        key = next(iter(self._values))
        yield key
        yield key


class _UtcAlias(tzinfo):
    def utcoffset(self, value: datetime | None) -> timedelta:
        del value
        return timedelta(0)

    def dst(self, value: datetime | None) -> timedelta:
        del value
        return timedelta(0)


def test_world_construction_canonicalizes_utc_alias_and_adoption_keeps_identity() -> None:
    source = _scan(SOURCE_ROOT)
    target = _scan(TARGET_ROOT, files=(_file("obsolete.bin"),))
    value_plan = _planned(source, target)
    xset = _xset(value_plan)
    ordinary = observe(xset, _ObservationFileSystem(source, target))
    alias_time = datetime(2026, 8, 27, 12, 0, tzinfo=_UtcAlias())
    raw_world = ObservedWorld(
        _DeclaredMapping(ordinary.stats),
        _DeclaredMapping(ordinary.paths),
        ordinary.target_parent_paths,
        _DeclaredMapping(ordinary.roots),
        ordinary.free_space,
        ordinary.reclaimable_temp_bytes,
        ordinary.trash,
        alias_time,
    )
    assert type(raw_world.observed_at) is datetime
    assert raw_world.observed_at.tzinfo is timezone.utc
    assert raw_world.observed_at is not alias_time

    class _MutableUtcDatetime(datetime):
        pass

    subclass_time = _MutableUtcDatetime(
        2026,
        8,
        27,
        12,
        0,
        tzinfo=timezone.utc,
    )
    subclass_time.mutable_state = ["before"]
    subclass_world = replace(ordinary, observed_at=subclass_time)
    subclass_time.mutable_state.append("after")
    assert type(subclass_world.observed_at) is datetime
    assert subclass_world.observed_at == subclass_time
    assert subclass_world.observed_at is not subclass_time
    assert subclass_world.observed_at.tzinfo is timezone.utc
    assert not hasattr(subclass_world.observed_at, "mutable_state")

    captured = adopt_plan_observed_world(
        raw_world,
        xset,
        PlanReviewProducerAdmission(),
    )
    assert captured is raw_world
    assert captured == replace(ordinary, observed_at=NOW)
    assert type(captured.stats) is MappingProxyType

    raw_verdict = Verdict(
        False,
        (
            Refusal(RefusalCode.ROOTS_OVERLAP, detail="first"),
            Refusal(RefusalCode.ROOT_CHANGED, detail="second"),
        ),
        captured,
    )
    verdict = adopt_plan_verdict(
        raw_verdict,
        captured,
        xset,
        PlanReviewProducerAdmission(),
    )
    assert verdict is raw_verdict
    assert verdict.refusals == raw_verdict.refusals
    assert verdict.observed is captured


def test_one_admitted_operation_retains_both_endpoints_and_prior_target(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source, target, mapping, _ = _parity_case("identity")
    review = _xset(plan(source, target, mapping, SyncOptions()))
    assert [op.kind for op in review.plan.operations] == [OperationKind.MOVE]
    monkeypatch.setattr(review_module, "MAX_PLAN_REVIEW_ROWS", 1)
    admission = PlanReviewProducerAdmission()
    filesystem = _ObservationFileSystem(source, target)
    world = observe(review, filesystem, review_admission=admission)
    assert world.paths == {
        Subject("source", "NEW.BIN"): "new.bin",
        Subject("target", "NEW.BIN"): "new.bin",
        Subject("target", "OLD.BIN"): "old.bin",
    }
    assert world.stats.keys() == world.paths.keys()
    assert adopt_plan_observed_world(world, review, admission) is world
    reviewed = observe(
        review, filesystem, plan_review=True, review_admission=admission,
    )
    assert reviewed.paths == {}
    assert reviewed.target_parent_paths == world.target_parent_paths == frozenset({""})


@pytest.mark.parametrize("kind", (OperationKind.NOOP, OperationKind.COPY))
@pytest.mark.parametrize("root_id", ("source", "target"))
def test_plan_review_adoption_rejects_any_file_subject(
    root_id: str, kind: OperationKind,
) -> None:
    name = "same.bin" if kind is OperationKind.NOOP else "copy.bin"
    source = _scan(SOURCE_ROOT, files=(_file(name),))
    target = _scan(
        TARGET_ROOT, files=(_file(name),) if kind is OperationKind.NOOP else (),
    )
    review = _xset(_planned(source, target))
    assert {operation.kind for operation in review.remaining()} == {kind}
    filesystem = _ObservationFileSystem(source, target)
    world = observe(review, filesystem, plan_review=True)
    verdict = preflight(review, world, plan_review=True)
    admission = PlanReviewProducerAdmission()
    assert verdict.ok
    assert adopt_plan_observed_world(world, review, admission, plan_review=True) is world
    assert adopt_plan_verdict(verdict, world, review, admission, plan_review=True) is verdict

    full = observe(review, filesystem)
    assert adopt_plan_observed_world(full, review, admission) is full
    subject = Subject(root_id, name.upper())
    supplied = replace(
        world, stats={subject: full.stats[subject]}, paths={subject: name},
    )
    with pytest.raises(ValueError, match="subject outside the plan"):
        adopt_plan_observed_world(supplied, review, admission, plan_review=True)
    refusal = Refusal(RefusalCode.SIZE_CHANGED, review.remaining()[0].op_id, subject)
    with pytest.raises(ValueError, match="refusal names an unobserved subject"):
        adopt_plan_verdict(
            Verdict(False, (refusal,), world), world, review, admission, plan_review=True,
        )


def test_world_constructor_normalizes_declared_mapping_enumeration() -> None:
    source = _scan(SOURCE_ROOT)
    target = _scan(TARGET_ROOT, files=(_file("obsolete.bin"),))
    value_plan = _planned(source, target)
    xset = _xset(value_plan)
    ordinary = observe(xset, _ObservationFileSystem(source, target))

    normalized = replace(
        ordinary,
        stats=_LyingLengthMapping(ordinary.stats),
        paths=_LyingLengthMapping(ordinary.paths),
        roots=_LyingLengthMapping(ordinary.roots),
    )
    captured = adopt_plan_observed_world(
        normalized,
        xset,
        PlanReviewProducerAdmission(),
    )
    assert captured is normalized
    assert captured == ordinary

    duplicate_items_normalized = replace(
        ordinary,
        stats=_DuplicateItemMapping(ordinary.stats),
    )
    assert duplicate_items_normalized.stats == ordinary.stats
    assert type(duplicate_items_normalized.stats) is MappingProxyType


def test_world_adoption_rejects_ordinary_wrong_shapes_and_compound_drift() -> None:
    source = _scan(SOURCE_ROOT)
    target = _scan(
        TARGET_ROOT,
        files=(_file(r"folder\sub\obsolete.bin"),),
    )
    review = _xset(_planned(source, target))
    world = observe(review, _ObservationFileSystem(source, target))
    subject = next(
        subject
        for subject, path in world.paths.items()
        if path == r"folder\sub\obsolete.bin"
    )
    outside = Subject(TARGET_ROOT.root_id, "OUTSIDE.BIN")

    wrong_stats = dict(world.stats)
    wrong_stats[subject] = SimpleNamespace(stat=None)
    wrong_paths = dict(world.paths)
    wrong_paths[subject] = "other.bin"
    slash_paths = dict(world.paths)
    slash_paths[subject] = "folder/sub/obsolete.bin"
    stat_observation = world.stats[subject]
    root_id, root_observation = next(iter(world.roots.items()))
    assert world.trash is not None
    trash_observation = world.trash

    def with_stat(observation: StatObservation) -> ObservedWorld:
        stats = dict(world.stats)
        stats[subject] = observation
        return replace(world, stats=stats)

    def with_root(observation: RootObservation) -> ObservedWorld:
        roots = dict(world.roots)
        roots[root_id] = observation
        return replace(world, roots=roots)

    malformed_subject = Subject(TARGET_ROOT.root_id, 1)  # type: ignore[arg-type]
    noncanonical_subject = Subject(
        subject.root_id,
        subject.rel_path_key.lower(),
    )
    sparse = replace(
        world,
        stats={},
        paths={},
        target_parent_paths=frozenset(),
        roots={},
    )

    assert adopt_plan_observed_world(
        sparse,
        review,
        PlanReviewProducerAdmission(),
    ) is sparse

    cases = (
        (SimpleNamespace(), TypeError, "exact ObservedWorld"),
        (
            replace(world, stats=wrong_stats),
            TypeError,
            "StatObservation",
        ),
        (
            with_stat(replace(stat_observation, stat=SimpleNamespace())),
            TypeError,
            "file stat",
        ),
        (
            with_stat(replace(stat_observation, contained=1)),
            TypeError,
            "stat flags",
        ),
        (
            with_stat(replace(stat_observation, error=1)),
            TypeError,
            "stat observation error",
        ),
        (
            with_root(replace(root_observation, volume_id=SimpleNamespace())),
            TypeError,
            "volume identity",
        ),
        (
            with_root(
                replace(root_observation, volume_evidence=SimpleNamespace())
            ),
            TypeError,
            "volume evidence",
        ),
        (
            with_root(replace(root_observation, error=1)),
            TypeError,
            "root observation error",
        ),
        (
            replace(
                world,
                trash=replace(trash_observation, available=1),
            ),
            TypeError,
            "trash flags",
        ),
        (
            replace(
                world,
                trash=replace(trash_observation, resolved_path=1),
            ),
            TypeError,
            "trash path",
        ),
        (
            replace(
                world,
                trash=replace(trash_observation, error=1),
            ),
            TypeError,
            "trash observation error",
        ),
        (
            replace(
                world,
                stats={malformed_subject: stat_observation},
                paths={malformed_subject: r"folder\sub\obsolete.bin"},
            ),
            TypeError,
            "subject fields",
        ),
        (
            replace(
                world,
                stats={noncanonical_subject: stat_observation},
                paths={
                    noncanonical_subject: r"folder\sub\obsolete.bin",
                },
            ),
            ValueError,
            "subject path key is not canonical",
        ),
        (
            replace(
                world,
                stats={outside: StatObservation(None)},
                paths={outside: "outside.bin"},
            ),
            ValueError,
            "outside the plan",
        ),
        (replace(world, paths={}), ValueError, "same subjects"),
        (replace(world, paths=wrong_paths), ValueError, "outside the plan"),
        (replace(world, paths=slash_paths), ValueError, "outside the plan"),
        (
            replace(world, target_parent_paths=frozenset({"unknown"})),
            ValueError,
            "unknown target parent",
        ),
        (
            replace(world, target_parent_paths=frozenset({1})),
            TypeError,
            "target parents must contain text",
        ),
        (
            replace(world, target_parent_paths=frozenset({"folder/sub"})),
            ValueError,
            "unknown target parent",
        ),
        (
            replace(world, roots={"unknown": root_observation}),
            ValueError,
            "unknown endpoint",
        ),
    )

    for candidate, error_type, match in cases:
        with pytest.raises(error_type, match=match):
            adopt_plan_observed_world(
                candidate,
                review,
                PlanReviewProducerAdmission(),
            )


def test_verdict_adoption_rejects_ordinary_wrong_shapes_and_compound_drift() -> None:
    source = _scan(SOURCE_ROOT)
    target = _scan(TARGET_ROOT, files=(_file("obsolete.bin"),))
    review = _xset(_planned(source, target))
    world = observe(review, _ObservationFileSystem(source, target))
    operation = review.plan.operations[0]
    outside = Subject(TARGET_ROOT.root_id, "OUTSIDE.BIN")
    refusal = Refusal(RefusalCode.ROOT_CHANGED, detail="changed")

    cases = (
        (SimpleNamespace(), TypeError, "exact Verdict"),
        (Verdict(1, (), world), ValueError, "truth"),  # type: ignore[arg-type]
        (
            Verdict(False, [refusal], world),  # type: ignore[arg-type]
            TypeError,
            "exact Verdict",
        ),
        (
            Verdict(False, (SimpleNamespace(),), world),  # type: ignore[arg-type]
            TypeError,
            "exact Refusal",
        ),
        (
            Verdict(
                False,
                (Refusal("wrong", detail="changed"),),  # type: ignore[arg-type]
                world,
            ),
            TypeError,
            "code",
        ),
        (
            Verdict(
                False,
                (Refusal(RefusalCode.ROOT_CHANGED, op_id="f" * 32),),
                world,
            ),
            ValueError,
            "unselected operation",
        ),
        (
            Verdict(
                False,
                (Refusal(RefusalCode.ROOT_CHANGED, subject=outside),),
                world,
            ),
            ValueError,
            "unobserved subject",
        ),
        (
            Verdict(
                False,
                (
                    Refusal(
                        RefusalCode.ROOT_CHANGED,
                        op_id=operation.op_id,
                        detail=1,  # type: ignore[arg-type]
                    ),
                ),
                world,
            ),
            TypeError,
            "detail",
        ),
    )

    for candidate, error_type, match in cases:
        with pytest.raises(error_type, match=match):
            adopt_plan_verdict(
                candidate,
                world,
                review,
                PlanReviewProducerAdmission(),
            )


def test_verdict_adoption_gates_information_before_refusal_traversal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(review_module, "MAX_PLAN_REVIEW_ROWS", 1)
    source = _scan(SOURCE_ROOT)
    target = _scan(TARGET_ROOT, files=(_file("obsolete.bin"),))
    review = _xset(_planned(source, target))
    world = observe(review, _ObservationFileSystem(source, target))
    value = Verdict(
        False,
        (SimpleNamespace(), SimpleNamespace()),  # type: ignore[arg-type]
        world,
    )

    with pytest.raises(_PlanReviewLimitSignal) as raised:
        adopt_plan_verdict(
            value,
            world,
            review,
            PlanReviewProducerAdmission(),
        )

    assert raised.value.fact == (
        ReviewFactLimitExceeded.plan_informational_rows()
    )


def test_world_and_verdict_adoption_do_not_reconstruct_contracts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = _scan(SOURCE_ROOT)
    target = _scan(TARGET_ROOT, files=(_file("obsolete.bin"),))
    review = _xset(_planned(source, target))
    world = observe(review, _ObservationFileSystem(source, target))
    verdict = Verdict(True, (), world)

    def forbid_construction(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("world or verdict adoption rebuilt a contract")

    monkeypatch.setattr(ObservedWorld, "__post_init__", forbid_construction)
    monkeypatch.setattr(RootObservation, "__post_init__", forbid_construction)
    monkeypatch.setattr(StatObservation, "__init__", forbid_construction)
    monkeypatch.setattr(Refusal, "__init__", forbid_construction)
    monkeypatch.setattr(Verdict, "__post_init__", forbid_construction)

    adopted_world = adopt_plan_observed_world(
        world,
        review,
        PlanReviewProducerAdmission(),
    )
    adopted_verdict = adopt_plan_verdict(
        verdict,
        adopted_world,
        review,
        PlanReviewProducerAdmission(),
    )

    assert adopted_world is world
    assert adopted_verdict is verdict
