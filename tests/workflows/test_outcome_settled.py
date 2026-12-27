from __future__ import annotations

import json
from types import SimpleNamespace

from namisync.core.session import OperationResult, SessionState
from namisync.workflows.views import ResultCategory, operation_result_view, outcome_settled
from tests.workflows._settled_outcomes import settled_outcome_cases


def _judged(case) -> bool:
    return outcome_settled(case["kind"], case["state"], SimpleNamespace(**case["result"]))


def test_an_outcome_is_settled_only_when_it_leaves_the_user_nothing_to_do() -> None:
    cases = settled_outcome_cases()
    assert [case["name"] for case in cases if _judged(case) is not case["settled"]] == []


def test_the_table_covers_every_kind_headline_and_ending_and_is_plain_json() -> None:
    cases = settled_outcome_cases()
    assert {case["kind"] for case in cases} == {
        "sync-plan", "comparison", "storage", "inventory", "sync-execution", "baseline", "verify", "rebaseline"}
    assert {case["result"]["headline"] for case in cases} == {category.value for category in ResultCategory}
    assert {case["state"] for case in cases} == {"completed", "canceled", "failed", "refused"}
    assert len({case["name"] for case in cases}) == len(cases)
    assert [case["name"] for case in json.loads(json.dumps(cases))] == [case["name"] for case in cases]


def test_every_settled_outcome_is_listed_here() -> None:
    """The whole list a bulk close may take, written out: whatever is not here is kept."""

    clean = ":recording-ok:audit-ok"
    assert {case["name"].removesuffix(clean) for case in settled_outcome_cases() if case["settled"]} == {
        *(f"{kind}:canceled:{ran}:nothing" for ran in ("ran", "unrun") for kind in (
            "sync-plan", "comparison", "storage", "inventory", "sync-execution", "baseline", "verify", "rebaseline")),
        *(f"{kind}:completed:ran:nothing" for kind in (
            "comparison", "storage", "inventory", "sync-execution", "baseline", "verify", "rebaseline")),
        *(f"sync-execution:completed:ran:{found}" for found in ("copied", "noop", "verified")),
        *(f"sync-execution:canceled:ran:{found}" for found in ("copied", "noop", "copy-canceled")),
        *(f"{kind}:{ending}:ran:{found}" for kind in ("baseline", "verify", "rebaseline")
          for ending in ("completed", "canceled") for found in ("verified", "baselined")),
    }


def test_what_has_not_ended_or_is_not_a_task_session_is_never_settled() -> None:
    completed = operation_result_view(OperationResult(SessionState.COMPLETED))
    canceled = operation_result_view(OperationResult(SessionState.CANCELED, canceled=True))
    for state in ("pending", "running", "paused", "canceling", "failed", "refused"):
        assert not outcome_settled("inventory", state, completed)
    for kind in ("forget", "purge", "restore", ""):
        assert not outcome_settled(kind, "completed", completed)
        assert not outcome_settled(kind, "canceled", canceled)
    for state in ("completed", "canceled"):
        assert not outcome_settled("inventory", state, None)
