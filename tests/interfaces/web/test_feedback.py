"""Exercise the desktop's focus and taskbar worker with a scripted clock."""

from types import SimpleNamespace

import pytest

from namisync.interfaces.web import feedback


@pytest.mark.parametrize(("active", "expected"), [
    ((), ("none", None)),
    ((("running", None),), ("indeterminate", None)),
    ((("running", 0),), ("normal", 0)),
    ((("running", 12), ("running", 87)), ("indeterminate", None)),
    ((("running", 12), ("paused", 87)), ("normal", 12)),
    ((("paused", 12), ("paused", 87)), ("paused", None)),
    ((("paused", 87),), ("paused", 87)),
])
def test_all_tabs(active, expected):
    assert feedback._progress(active, False) == expected


def _finish(kind="verify", *, state="completed", headline="ok", integrity="verified"):
    return SimpleNamespace(kind=kind, state=state, result=SimpleNamespace(
        headline=headline, integrity=integrity, canceled=False, phases=(), recording="ok", audit="ok",
    ))


@pytest.fixture
def host(monkeypatch):
    state = feedback.DesktopFeedback()
    clock = SimpleNamespace(now=0, foreground=0, active=(), fail=False, calls=[])
    monkeypatch.setattr(feedback, "time", SimpleNamespace(monotonic=lambda: clock.now))
    monkeypatch.setattr(feedback, "WinDLL", lambda _: SimpleNamespace(
        GetForegroundWindow=lambda: clock.foreground,
    ))

    def progress(*args):
        clock.calls.append(args)
        if clock.fail:
            raise OSError

    monkeypatch.setattr(feedback, "Taskbar", lambda _: SimpleNamespace(
        progress=progress, flash=clock.calls.append, close=lambda: clock.calls.append("close"),
    ))

    def run(steps):
        def advance(timeout):
            try:
                steps.send(timeout)
            except StopIteration:
                state.close()
        next(steps)
        monkeypatch.setattr(state._wake, "wait", advance)
        state._run(42, lambda: clock.active)

    return state, clock, run


def test_ordinary_finishes_and_cancellation_never_request_attention(host):
    state, clock, run = host

    def steps():
        state._deactivate()
        for kind in ("sync-execution", "baseline", "verify", "rebaseline"):
            state.capture(_finish(kind))()
            state.capture(_finish(kind, state="canceled", headline="canceled"))()
        assert (yield) is None
        clock.now = 3
        yield

    run(steps())
    assert clock.calls == ["close"]


def test_fixed_window_focus_and_no_replay(host):
    state, clock, run = host

    def steps():
        foreground = state.capture(_finish(state="failed"))
        state._deactivate()
        foreground()
        state.capture(_finish("sync-plan"))()
        assert (yield) is None
        state.capture(_finish("sync-execution", headline="partial"))()
        assert (yield) == 2
        clock.now = 1.75
        state.capture(_finish("baseline", state="refused"))()
        assert (yield) == .25
        clock.now = 2
        yield
        assert clock.calls == [("error", None), True]
        pending = state.capture(_finish("rebaseline", state="failed"))
        state.capture(_finish("inventory", state="failed"))()
        state._activate()
        state._deactivate()
        pending()
        clock.now = 5
        assert (yield) is None
        assert clock.calls == [("error", None), True, ("none", None), False]
        state.capture(_finish(integrity="mismatch"))()
        clock.foreground = 42  # foreground changed before WinForms delivered Activated
        clock.now = 7
        yield
        state.capture(_finish(state="failed"))()
        state.close()
        clock.now = 10

    run(steps())
    assert clock.calls == [("error", None), True, ("none", None), False, "close"]


def test_late_receipt_keeps_original_group_and_newer_error(host):
    state, clock, run = host

    def steps():
        state._deactivate()
        first = state.capture(_finish(integrity="mismatch"), provisional=True)
        late = state.capture(_finish(), provisional=True)
        clock.now = 1
        state.capture(_finish("inventory", state="failed"))()
        clock.now = 1.5
        first()
        assert (yield) == .5
        clock.now = 2
        yield
        clock.now = 4
        late()
        yield
        assert clock.calls == [("error", None), True]

    run(steps())


def test_late_receipt_does_not_consume_later_group(host):
    state, clock, run = host

    def steps():
        state._deactivate()
        delayed = state.capture(_finish(state="failed"), provisional=True)
        clock.now = 3
        state.capture(_finish(state="failed"))()
        clock.now = 3.25
        delayed()
        assert (yield) == 1.75
        assert clock.calls == [("error", None), True]
        clock.now = 5
        yield
        assert clock.calls == [("error", None), True, True]

    run(steps())


def test_deactivate_during_native_read_supersedes_stale_foreground(host, monkeypatch):
    state, clock, run = host

    def foreground():
        state._deactivate()
        return 42

    monkeypatch.setattr(feedback, "WinDLL", lambda _: SimpleNamespace(GetForegroundWindow=foreground))

    def steps():
        yield
        state.capture(_finish(state="failed"))()
        yield
        assert clock.calls == [("error", None)]

    run(steps())


def test_foreground_check_clears_red_even_before_activation(host):
    state, clock, run = host

    def steps():
        state._deactivate()
        state.capture(_finish(state="failed"))()
        yield
        clock.now = 2
        clock.foreground = 42
        yield
        assert clock.calls == [("error", None), ("none", None)]

    run(steps())


def test_error_and_mismatch_until_return_or_new_work(host):
    state, clock, run = host

    def steps():
        state._deactivate()
        state.capture(_finish("storage", headline="partial"))()
        yield
        state._activate()
        yield
        state._deactivate()
        state.capture(_finish("comparison", integrity="mismatch"))()
        clock.now = 2
        yield
        state.started()
        clock.active = (("running", 30),)
        yield

    run(steps())
    assert clock.calls == [
        ("error", None), ("none", None), ("error", None), True,
        ("normal", 30), False, ("none", None), "close",
    ]


def test_failed_progress_does_not_swallow_attention_or_clear(host):
    state, clock, run = host

    def steps():
        state._deactivate()
        state.capture(_finish(state="canceled", integrity="mismatch"))()
        state.started()
        clock.fail = True
        clock.active = (("running", None),)
        clock.now = 2
        yield
        clock.active = ()
        clock.fail = False
        yield

    run(steps())
    assert clock.calls == [("indeterminate", None), True, ("none", None), False, "close"]
