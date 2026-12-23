"""M2-B10a: a stop ends planning before the save and never after it."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

import namisync.workflows.sync as sync_workflow_module
from namisync.core.events import PhaseChanged
from namisync.core.models import IgnoreSet, Root
from namisync.core.planning import SyncOptions
from namisync.core.session import Canceled, RunContext, SessionState
from namisync.modules.planner import plan
from namisync.modules.preflight import observe, preflight
from namisync.workflows.models import PlanRequest
from namisync.workflows.sync import run_plan
from tests._plan_review_fixtures import (
    SOURCE_ROOT, TARGET_ROOT, _ObservationFileSystem, _file, _mapping, _scan,
)


def _dependencies(saved: list[object]) -> SimpleNamespace:
    source, target = _scan(SOURCE_ROOT, files=(_file("source.bin"),)), _scan(TARGET_ROOT)
    return SimpleNamespace(
        scanner=lambda root, *_args, **_kwargs: source if root.root_id == "source" else target,
        ignores=IgnoreSet(), correspondence=_mapping, planner=plan, observer=observe,
        observation_fs=_ObservationFileSystem(source, target), preflight=preflight, save_plan=saved.append,
    )


def _request() -> PlanRequest:
    # Prepared against an existing ledger, so planning reads its correspondence.
    return PlanRequest("a" * 32, SOURCE_ROOT.path, TARGET_ROOT.path, SyncOptions(), ledger_instance_id="c" * 32)


class _Run:
    """One plan run whose stop arrives as the named step returns."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, stop_after: str | None) -> None:
        monkeypatch.setattr(sync_workflow_module, "_validated_roots",
            lambda source, target: (Root(source, "source"), Root(target, "target")))
        self.stop_after = stop_after
        self.stopped = False
        self.steps: list[str] = []
        self.finished: list[str] = []
        self.phases: list[str] = []
        self.saved: list[object] = []
        self.deps = _dependencies(self.saved)
        scan = self.deps.scanner
        self.deps.scanner = lambda root, *args, **kwargs: self._step(
            f"{root.root_id} scan", scan, root, *args, **kwargs)
        for name in ("correspondence", "planner", "observer", "preflight", "save_plan"):
            call = getattr(self.deps, name)
            setattr(self.deps, name, lambda *args, _name=name, _call=call, **kwargs: self._step(
                _name, _call, *args, **kwargs))
        select = sync_workflow_module.derive_execution_selection
        monkeypatch.setattr(sync_workflow_module, "derive_execution_selection",
            lambda value: self._step("selection", select, value))
        verdict = sync_workflow_module.adopt_plan_verdict
        monkeypatch.setattr(sync_workflow_module, "adopt_plan_verdict",
            lambda *args, **kwargs: self._step("verdict", verdict, *args, **kwargs))

    def _step(self, name, call, *args, **kwargs):
        self.steps.append(name)
        result = call(*args, **kwargs)
        self.finished.append(name)
        self.stopped |= name == self.stop_after
        return result

    def _emit(self, event: object) -> None:
        if isinstance(event, PhaseChanged):
            self.phases.append(event.phase)

    def _checkpoint(self) -> None:
        if self.stopped:
            raise Canceled("stopped")

    def __call__(self):
        return run_plan(_request(), RunContext(self._emit, self._checkpoint), self.deps)


_STEPS = ["source scan", "target scan", "correspondence", "planner", "selection", "observer", "preflight", "verdict"]


@pytest.mark.parametrize("step", _STEPS[1:])
def test_a_stop_before_the_save_runs_no_later_step_and_saves_nothing(
    monkeypatch: pytest.MonkeyPatch, step: str,
) -> None:
    run = _Run(monkeypatch, step)

    with pytest.raises(Canceled):
        run()

    assert run.saved == []
    # The planner checks for itself, so a stop as it starts ends it unfinished. The verdict only validates.
    after = {"correspondence": ["planner"], "preflight": ["verdict"]}.get(step, [])
    assert run.steps == _STEPS[:_STEPS.index(step) + 1] + after
    assert ("planner" in run.finished) is (_STEPS.index(step) >= _STEPS.index("planner"))
    assert ("plan" in run.phases) is (step != "target scan")
    assert ("review-preflight" in run.phases) is (step in {"observer", "preflight", "verdict"})


def test_a_stop_during_the_save_is_late_and_the_plan_stands(monkeypatch: pytest.MonkeyPatch) -> None:
    run = _Run(monkeypatch, "save_plan")

    assert run().status is SessionState.COMPLETED

    assert run.stopped
    assert run.steps == [*_STEPS, "save_plan"]
    assert len(run.saved) == 1


def test_the_same_plan_is_saved_when_nothing_stops_it(monkeypatch: pytest.MonkeyPatch) -> None:
    run = _Run(monkeypatch, None)
    assert run().status is SessionState.COMPLETED
    [watched] = run.saved
    unwatched: list[object] = []
    deps = _dependencies(unwatched)
    assert run_plan(
        _request(), RunContext(lambda _event: None, lambda: None), deps,
    ).status is SessionState.COMPLETED
    assert watched.plan.operations == unwatched[0].plan.operations
    assert watched.verdict.refusals == unwatched[0].verdict.refusals
