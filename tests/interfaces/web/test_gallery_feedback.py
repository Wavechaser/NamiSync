"""The gallery can request only its three fixed Windows effects."""

from unittest.mock import Mock, call, patch

import pytest

import _gallery_feedback as gallery
from namisync.interfaces.web.commands import CommandPayloadError
from namisync.interfaces.web.readiness import CommandPhase, ReadinessContext


def _invoke(preview, action):
    return preview.command().invoke({"action": action}, context=ReadinessContext(CommandPhase.OPEN, 0))


@pytest.mark.parametrize("bad", [
    None, {}, {"action": []}, {"action": "sync"}, {"action": "toast", "text": "custom"},
    {"action": "flash", "hwnd": 1}, {"action": "progress", "percent": 42},
])
def test_gallery_rejects_unbounded_or_foreign_previews(tmp_path, bad):
    with pytest.raises(CommandPayloadError):
        gallery.GalleryFeedback(tmp_path).command().validate_payload(bad)


@pytest.fixture
def preview(tmp_path, monkeypatch):
    effects = Mock()
    for name in ("Taskbar", "NotificationPreferences", "show_banner", "_clear_history"):
        monkeypatch.setattr(gallery, name, getattr(effects, name))
    effects.NotificationPreferences.return_value.save.return_value = {"issue": None, "enabled": True}
    instance = gallery.GalleryFeedback(tmp_path)
    instance.hwnd = 42
    instance.window = effects.window
    return instance, effects


def test_gallery_toast_is_a_fixed_sample_with_its_own_lifetime(preview):
    instance, effects = preview
    preferences = effects.NotificationPreferences.return_value
    preferences.save.assert_not_called()
    effects.show_banner.return_value = True
    assert _invoke(instance, "toast") == {"accepted": True}
    app_id, sample, current = effects.show_banner.call_args.args
    assert app_id.startswith("NamiSync.Gallery.")
    assert effects.NotificationPreferences.call_args.args[0] == app_id
    assert current()
    assert sample.text() == ("Test · 2 runs finished · Checksum mismatch", "Gallery preview only. No tasks ran.")
    instance.close()
    assert not current()
    effects._clear_history.assert_called_once_with(app_id)
    assert preferences.save.call_args_list == [call({"enabled": True}), call({"enabled": False})]
    assert _invoke(instance, "toast") == {"accepted": False}
    effects.show_banner.assert_called_once()


def test_gallery_reports_suppressed_toast(preview):
    instance, effects = preview
    effects.show_banner.return_value = False
    assert _invoke(instance, "toast") == {"accepted": False}
    instance.close()
    effects._clear_history.assert_not_called()
    effects.NotificationPreferences.return_value.save.assert_called_with({"enabled": False})


def test_gallery_flash_minimizes_and_clears_without_enabling_notifications(preview):
    instance, effects = preview
    effects.reset_mock()
    with patch.object(instance.stopping, "wait", return_value=False):
        assert _invoke(instance, "flash") == {"accepted": True}
    instance.close()
    assert effects.mock_calls == [
        call.Taskbar(42), call.window.minimize(), call.Taskbar().flash(True),
        call.Taskbar().flash(False), call.Taskbar().close(),
    ]


def test_gallery_progress_rejects_overlap_and_clears_even_on_close(preview):
    instance, effects = preview
    bar = effects.Taskbar.return_value

    def interrupt(_seconds):
        assert _invoke(instance, "flash") == {"accepted": False}
        instance.stopping.set()
        return True

    with patch.object(instance.stopping, "wait", side_effect=interrupt):
        _invoke(instance, "progress")
    assert bar.mock_calls == [call.progress("normal", 5), call.progress("none", None), call.close()]
    effects.window.minimize.assert_not_called()


def test_gallery_progress_runs_for_three_seconds_then_clears(preview):
    instance, effects = preview
    with patch.object(instance.stopping, "wait", return_value=False) as wait:
        assert _invoke(instance, "progress") == {"accepted": True}
    assert sum(args[0] for args, _ in wait.call_args_list) == pytest.approx(3)
    assert effects.Taskbar.return_value.mock_calls == [
        *(call.progress("normal", n) for n in range(5, 101, 5)),
        call.progress("none", None), call.close(),
    ]
