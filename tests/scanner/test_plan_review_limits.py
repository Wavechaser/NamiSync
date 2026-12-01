from __future__ import annotations

import pytest

from namisync.core.models import IgnoreSet
from namisync.core.review import PlanReviewProducerAdmission
from namisync.core.session import RunContext
from namisync.modules.scanner import WalkingScanner
from tests._plan_review_fixtures import (
    SOURCE_ROOT,
    _ScannerBackend,
)


@pytest.mark.parametrize("fail_enumeration", (False, True))
def test_protected_scanner_matches_ordinary_output(
    fail_enumeration: bool,
) -> None:
    ctx = RunContext(lambda event: None, lambda: None)
    ordinary = WalkingScanner(
        _ScannerBackend(fail_enumeration=fail_enumeration)
    ).scan(SOURCE_ROOT, IgnoreSet(), ctx)
    protected = WalkingScanner(
        _ScannerBackend(fail_enumeration=fail_enumeration)
    ).scan(
        SOURCE_ROOT,
        IgnoreSet(),
        ctx,
        population_admission=PlanReviewProducerAdmission(),
    )
    assert protected == ordinary
