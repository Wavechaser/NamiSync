"""Notification policy, timing and suppression at the Windows delivery seam."""

from types import SimpleNamespace
from dataclasses import replace

import pytest

from namisync.interfaces.task_port import TaskSetupLocationView
from namisync.interfaces.web import feedback, host, notifications
from tests.interfaces.web._drain_fixtures import _record as terminal_record


def _record(kind="verify", *, headline="success", state="completed", integrity="verified", phases=()):
    return SimpleNamespace(session_id="a" * 32, kind=kind, state=state, result=SimpleNamespace(
        headline=headline, integrity=integrity, canceled=state == "canceled",
        error=r"C:\private\item", phases=phases, recording="ok", audit="ok",
    ))


def test_identities_do_not_share_registration():
    assert host._notification_id(host.production_instance_identity()) == "NamiSync.Desktop"
    assert host._notification_id(host.development_instance_identity()) == "NamiSync.Development.Desktop"
    assert host._notification_id(host.DesktopInstanceIdentity("test", "test")) is None


def test_first_use_is_distinct_from_disabled_or_failed_setting():
    class Notifier:
        def GetType(self):
            return self

        def GetProperty(self, name):
            assert name == "Setting"
            return self

        def GetValue(self, value):
            if type(setting) is str:
                return setting
            error = RuntimeError()
            error.InnerException = SimpleNamespace(HResult=setting)
            raise error

    for setting, expected in (("Enabled", True), ("DisabledForApplication", False),
                              ("DisabledForUser", False), (-2147023728, True), (-2147024891, False)):
        assert notifications._enabled(Notifier()) is expected


def test_overlapping_outcomes_are_path_free_and_bounded():
    group = notifications.Summary.from_record(_record(
        "sync-execution", headline="partial", state="canceled", integrity="mismatch",
    ))
    group.merge(notifications.Summary.from_record(_record(
        "comparison", phases=(SimpleNamespace(status="incomplete"),),
    )))
    assert group.text() == (
        "2 runs finished · Checksum mismatch",
        "1 with checksum mismatches · 1 failed · 1 canceled · 1 incomplete",
    )
    for _ in range(1500):
        group.merge(notifications.Summary("verify", failed=1))
    title, body = group.text()
    assert title.startswith("999+ runs") and "999+ failed" in body
    baseline = notifications.Summary.from_record(_record(headline="verification-incomplete", integrity="baselined"))
    assert not baseline.incomplete


def test_scan_does_not_promise_full_coverage_and_baseline_keeps_recording_warning():
    summary = notifications.Summary.from_record
    assert summary(terminal_record(kind="storage")).text() == (
        "Storage scan finished", "Review the results in NamiSync.",
    )
    check = terminal_record(kind="verify", supports_pause=True)
    value = replace(check.result, headline="verification-incomplete", integrity="baselined", audit="degraded")
    assert summary(replace(check, result=value)).incomplete


def test_delayed_mismatch_is_still_reported_after_previous_banner(monkeypatch):
    state, clock = _worker(monkeypatch)
    state.select_notifications(frozenset({"verify"}))
    state._deactivate()
    state.capture(_record())()
    clock.now = 1
    late = state.capture(_record(integrity="mismatch"), provisional=True)
    assert state._alerts.take(2).mismatched == 0
    clock.now = 3
    late()
    assert state._alerts.take(5).mismatched == 1


def test_late_publication_cannot_shorten_an_open_banner_window(monkeypatch):
    state, clock = _worker(monkeypatch)
    state.select_notifications(frozenset({"baseline", "sync-execution", "verify"}))
    state._deactivate()
    clock.now = 10
    late = state.capture(_record("baseline"), provisional=True)
    clock.now = 11
    state.capture(_record("sync-execution"))()
    clock.now = 12.25
    state.capture(_record())()
    clock.now = 12.5
    late()
    assert state._alerts.take(12.5) is None
    assert state._alerts.take(13).total == 3


def _worker(monkeypatch):
    state = feedback.DesktopFeedback("test")
    clock = SimpleNamespace(now=0, foreground=0)
    monkeypatch.setattr(feedback, "time", SimpleNamespace(monotonic=lambda: clock.now))
    monkeypatch.setattr(feedback, "WinDLL", lambda _: SimpleNamespace(GetForegroundWindow=lambda: clock.foreground))
    return state, clock


def test_selected_sync_and_verify_can_notify_without_flashing(monkeypatch):
    state, clock = _worker(monkeypatch)
    state.select_notifications(frozenset({"sync-execution", "verify"}))
    state._deactivate()
    state.capture(_record("sync-execution"))()
    clock.now = 1
    state.capture(_record("verify"))()
    assert state._alerts.take(2).total == 2
    assert state._attention.take(2) is None


def test_single_finish_uses_setup_paths_but_group_discards_them(monkeypatch):
    state, clock = _worker(monkeypatch)
    state.select_notifications(frozenset({"sync-execution", "verify"}))
    state._deactivate()
    folders = tuple(map(TaskSetupLocationView, (r"D:\A & B", r"E:\Copy")))
    state.capture(_record("sync-execution"))(folders)
    assert state._alerts.take(2).text() == ("Sync finished", r"D:\A & B → E:\Copy")
    clock.now = 3
    state.capture(_record("sync-execution"))(folders)
    state.capture(_record("verify", integrity="mismatch"))(folders[:1])
    group = state._alerts.take(5)
    assert group.folders == ()
    assert group.text() == ("2 runs finished · Checksum mismatch", "1 with checksum mismatches")


def test_folder_text_is_bounded_and_follows_problems():
    summary = notifications.Summary("verify", failed=1, folders=("D:\\A\n\u202eB",))
    assert summary.text()[1] == "1 failed\nD:\\A⟦U+000A⟧⟦U+202E⟧B"
    summary = notifications.Summary("comparison", folders=("C:\\" + "a" * 500 + "\\Photos", "D:\\"))
    body = summary.text()[1]
    assert body.startswith("C:\\") and body.endswith("\\Photos ↔ D:\\") and len(body) == 70


def test_sync_phase_is_independent_background_only_and_cleared_on_return(monkeypatch):
    state, clock = _worker(monkeypatch)
    phase = frozenset({"sync-verify-started"})
    state.select_notifications(phase)
    assert state.capture_verification("a") is None
    state._deactivate()
    late = state.capture_verification("a")
    state._activate()
    state._deactivate()
    late(())
    assert state._alerts.take(2) is None
    folders = tuple(map(TaskSetupLocationView, ("source", "target")))
    state.capture_verification("a")(folders)
    assert state._alerts.take(2).text() == ("Sync finished · Verification started", "source → target")
    assert state._attention.take(2) is None
    clock.now = 3
    state.capture(_record("sync-execution"))(folders)
    assert state._alerts.take(5) is None
    late = state.capture_verification("a")
    state.select_notifications(frozenset({"sync-execution", "verify"}))
    assert state.capture_verification("a") is None
    late(folders)
    assert state._alerts.take(5) is None


def test_linked_phase_only_counts_until_its_own_final_result(monkeypatch):
    state, clock = _worker(monkeypatch)
    state.select_notifications(frozenset({"sync-execution", "sync-verify-started"}))
    state._deactivate()
    folders = (TaskSetupLocationView("private"),)
    record = _record("sync-execution", integrity="mismatch")
    state.capture_verification(record.session_id)(folders)
    clock.now = 1
    state.capture(record)(folders)
    assert state._alerts.take(2).text() == ("Sync finished · Checksum mismatch", "1 with checksum mismatches\nprivate")
    clock.now = 3
    state.capture_verification("b")(folders)
    state.capture_verification(record.session_id)(folders)
    state.capture(record)(folders)
    assert state._alerts.take(5).text() == (
        "1 run finished · 1 verification started · Checksum mismatch", "1 with checksum mismatches",
    )
    clock.now = 6
    state.capture_verification("b")(folders)
    state.capture_verification("c")(folders)
    assert state._alerts.take(8).text() == ("2 verifications started", "Follow progress in NamiSync.")


def test_filter_before_grouping_and_no_replay_on_new_preferences(monkeypatch):
    state, clock = _worker(monkeypatch)
    state.capture(_record())()
    state._deactivate()
    off = state.capture(_record())
    state.select_notifications(frozenset({"storage", "verify"}))
    off()
    state.capture(_record("inventory", state="failed"))()
    clock.now = 1
    state.capture(_record("storage"))()
    clock.now = 2.5
    state.capture(_record(integrity="mismatch"))()
    assert state._alerts.take(2.5) is None
    assert state._attention.take(2.5).failed == 1
    assert state._alerts.take(3).text()[0] == "2 runs finished · Checksum mismatch"
    late = state.capture(_record())
    state.select_notifications(frozenset())
    state.select_notifications(frozenset({"verify"}))
    late()
    assert state._alerts.take(10) is None


@pytest.mark.parametrize("race", ["exit", "foreground", "activate", "off", "failure", "none"])
def test_last_check_before_show_and_no_delivery_retry(monkeypatch, race):
    state, clock = _worker(monkeypatch)
    state.select_notifications(frozenset({"verify"}))
    state._deactivate()
    state.capture(_record())()
    clock.now = 2
    calls = []

    def show(identity, summary, current):
        calls.append((identity, summary.total))
        if race == "exit":
            state.close()
        elif race == "foreground":
            clock.foreground = 42
        elif race == "activate":
            state._activate()
            state._deactivate()
        elif race == "off":
            state.select_notifications(frozenset())
        elif race == "failure":
            raise OSError
        calls.append(current())

    monkeypatch.setattr(feedback, "show_banner", show)
    monkeypatch.setattr(state._alert_wake, "wait", lambda _: state.close())
    state._deliver(42)
    assert calls == [("test", 1)] + ([] if race == "failure" else [race == "none"])
