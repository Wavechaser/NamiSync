"""Manual Windows previews for the component gallery only."""

from contextlib import closing
from pathlib import Path
from threading import Event, Lock
from uuid import uuid4

from namisync.interfaces.web.commands import CommandPayloadError, CommandResponsePolicy, CommandSpec
from namisync.interfaces.web.notification_preferences import NotificationPreferences
from namisync.interfaces.web.notifications import Summary, _winrt, show_banner
from namisync.interfaces.web.taskbar import Taskbar


class _Sample(Summary):
    def text(self) -> tuple[str, str]:
        title, _ = super().text()
        return f"Test · {title}", "Gallery preview only. No tasks ran."


def _clear_history(app_id: str) -> None:
    from System import String

    manager = _winrt("Windows.UI.Notifications.ToastNotificationManager")
    history = manager.GetProperty("History").GetValue(None)
    history.GetType().GetMethod("Clear", (String,)).Invoke(history, (app_id,))


def _action(payload: object) -> str:
    if (type(payload) is not dict or set(payload) != {"action"}
            or type(payload["action"]) is not str
            or payload["action"] not in ("toast", "flash", "progress")):
        raise CommandPayloadError("Invalid gallery preview")
    return payload["action"]


class GalleryFeedback:
    def __init__(self, data_dir: Path) -> None:
        self._app_id = f"NamiSync.Gallery.{uuid4().hex}"
        self._preferences = NotificationPreferences(
            self._app_id, data_dir / f"{self._app_id}.json", lambda _: None,
        )
        self._used_toast = False
        self._sent = False
        self._busy = Lock()
        self.stopping = Event()
        self.window = None
        self.hwnd = None

    def command(self) -> CommandSpec:
        return CommandSpec(_action, self._preview, CommandResponsePolicy.INTERACTIVE)

    def _preview(self, action: str) -> dict[str, bool]:
        if not self._busy.acquire(blocking=False):
            return {"accepted": False}
        try:
            if self.stopping.is_set() or self.hwnd is None:
                return {"accepted": False}
            if action == "toast":
                self._used_toast = True
                state = self._preferences.save({"enabled": True})
                if state["issue"] or not state["enabled"]:
                    return {"accepted": False}
                sent = show_banner(
                    self._app_id, _Sample("verify", total=2, mismatched=1),
                    lambda: not self.stopping.is_set(),
                )
                self._sent |= sent
                return {"accepted": sent}
            with closing(Taskbar(self.hwnd)) as bar:
                if action == "flash":
                    self.window.minimize()
                    try:
                        bar.flash(True)
                        self.stopping.wait(2)
                    finally:
                        bar.flash(False)
                else:
                    try:
                        for percent in range(5, 101, 5):
                            bar.progress("normal", percent)
                            if self.stopping.wait(0.15):
                                break
                    finally:
                        bar.progress("none", None)
            return {"accepted": True}
        finally:
            self._busy.release()

    def close(self) -> None:
        self.stopping.set()
        with self._busy:
            if self._used_toast:
                try:
                    if self._sent:
                        _clear_history(self._app_id)
                finally:
                    if self._preferences.save({"enabled": False})["issue"]:
                        raise RuntimeError("Could not remove gallery notification registration")
