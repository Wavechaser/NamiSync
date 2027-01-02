"""Cancellation inside planning: every loop over rows offers a stop."""

from __future__ import annotations

import sys
from collections import Counter
from collections.abc import Callable

import pytest

import namisync.core.planning as planning_module
from namisync.core.planning import MappingSnapshot, Plan, SyncOptions
from namisync.core.models import ScanResult
from namisync.core.review import PlanReviewProducerAdmission
from namisync.core.session import Canceled
from namisync.modules.planner import adopt_plan_candidate, plan
from tests._plan_review_fixtures import (
    SOURCE_ROOT,
    TARGET_ROOT,
    _directory,
    _file,
    _mapping,
    _scan,
    _unsupported,
)

# Each loop that visits scan rows or operations, by the function that owns it.
# A generator expression reports its own frame.
PLAN_LOOPS = Counter(
    {
        "_plan": 10,
        "_plan.<locals>.<genexpr>": 3,
        "_snapshot_assignment.<locals>.<genexpr>": 1,
        "_validate_assignment": 1,
        "_normalization_pairs": 2,
        "_cleanup_indexes": 5,
        "_canonical_rows": 1,
        "plan_fingerprint": 1,
    }
)
ADOPTION_LOOPS = Counter(
    {
        "_adopt_plan_candidate": 1,
        "_adopt_plan_candidate.<locals>.<genexpr>": 1,
        "_validate_assignment": 1,
        "_canonical_rows": 1,
        "plan_fingerprint": 1,
    }
)

Site = tuple[str, int]


def _rows() -> tuple[ScanResult, ScanResult, MappingSnapshot]:
    """Give every loop at least one row."""

    source = _scan(
        SOURCE_ROOT,
        files=(_file(r"kept\new.bin"), _file(r"kept\same.bin")),
        directories=(_directory(""), _directory("kept"), _directory("made")),
        unsupported=(_unsupported("link"),),
    )
    target = _scan(
        TARGET_ROOT,
        files=(_file(r"kept\same.bin"), _file(r"old\gone.bin")),
        directories=(_directory(""), _directory("kept"), _directory("old")),
        unsupported=(_unsupported("junction"),),
    )
    return source, target, _mapping(source, target)


def _site() -> Site:
    """Name the loop whose row fetch reached this checkpoint."""

    frame = sys._getframe(2)
    while frame.f_code.co_name == "_checked_rows":
        frame = frame.f_back
    return frame.f_code.co_qualname, frame.f_lineno


def _plan_with(checkpoint: Callable[[], None] | None) -> Plan:
    source, target, mapping = _rows()
    return plan(
        source, target, mapping, SyncOptions(),
        review_admission=PlanReviewProducerAdmission(), checkpoint=checkpoint,
    )


def _adopt_with(checkpoint: Callable[[], None] | None) -> Plan:
    source, target, _ = _rows()
    return adopt_plan_candidate(
        _plan_with(None), source, target, SyncOptions(), checkpoint=checkpoint
    )


@pytest.mark.parametrize(
    ("run", "loops"),
    ((_plan_with, PLAN_LOOPS), (_adopt_with, ADOPTION_LOOPS)),
    ids=("plan", "adoption"),
)
def test_a_stop_is_seen_in_every_loop_over_rows(
    run: Callable[[Callable[[], None] | None], Plan], loops: Counter[str]
) -> None:
    sites: set[Site] = set()
    run(lambda: sites.add(_site()))
    assert Counter(name for name, _ in sites) == loops

    for expected in sites:
        def stop_here() -> None:
            if _site() == expected:
                raise Canceled

        with pytest.raises(Canceled):
            run(stop_here)


def test_a_loop_checks_again_after_every_stride(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(planning_module, "CANCELLATION_STRIDE", 3)
    visited: list[int | str] = []
    for row in planning_module.cancelable(range(7), lambda: visited.append("check")):
        visited.append(row)
    assert visited == ["check", 0, 1, 2, "check", 3, 4, 5, "check", 6]


def test_offering_a_stop_changes_no_plan() -> None:
    assert _plan_with(lambda: None) == _plan_with(None)
    assert _plan_with(lambda: None).fingerprint == _plan_with(None).fingerprint
