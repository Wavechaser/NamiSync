"""Single-run and grouped Windows banners."""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Callable
from xml.sax.saxutils import escape

from namisync.workflows.views import SessionRecordView


_LABEL = {
    "sync-execution": "Sync", "baseline": "Baseline", "verify": "Verify",
    "rebaseline": "Rebaseline", "sync-plan": "Plan", "inventory": "Inventory scan",
    "comparison": "Compare", "storage": "Storage scan",
}
_GROUP_SECONDS = 2.0
_LIMIT = 1000
_LAYOUT_CONTROL = re.compile(
    "[\u0000-\u001f\u007f-\u009f\u00ad\u061c\u200b\u200e-\u200f"
    "\u2028-\u202e\u2060-\u206f\ufeff\u27e6-\u27e7\ufffe\uffff]"
)


def _folder_label(path: str) -> str:
    # Keep the drive and leaf visible even with two long Setup paths.
    text = _LAYOUT_CONTROL.sub(lambda m: f"⟦U+{ord(m[0]):04X}⟧", path)
    return text if len(text) <= 64 else text[:24] + "…" + text[-39:]


@dataclass(slots=True)
class Summary:
    kind: str
    total: int = 1
    failed: int = 0
    canceled: int = 0
    incomplete: int = 0
    mismatched: int = 0
    folders: tuple[str, ...] = ()
    started: int = 0

    @classmethod
    def from_record(cls, record: SessionRecordView) -> Summary:
        result = record.result
        headline = result.headline if result else None
        failed = record.state in {"failed", "refused"} or headline in {"failed", "partial", "refused"}
        canceled = record.state == "canceled" or bool(result and result.canceled)
        mismatch = bool(result and result.integrity == "mismatch")
        incomplete = bool(result and (
            result.recording == "degraded" or result.audit == "degraded"
            or (headline == "verification-incomplete" and result.integrity != "baselined")
            or any(phase.status == "incomplete" for phase in result.phases)
        ))
        return cls(record.kind, failed=int(failed), canceled=int(canceled),
                   incomplete=int(incomplete), mismatched=int(mismatch))

    def merge(self, other: Summary) -> None:
        self.folders = ()
        # Categories may overlap. A canceled or failed run can find a mismatch.
        self.total = min(_LIMIT, self.total + other.total)
        self.started = min(_LIMIT, self.started + other.started)
        self.failed = min(_LIMIT, self.failed + other.failed)
        self.canceled = min(_LIMIT, self.canceled + other.canceled)
        self.incomplete = min(_LIMIT, self.incomplete + other.incomplete)
        self.mismatched = min(_LIMIT, self.mismatched + other.mismatched)

    def text(self) -> tuple[str, str]:
        def count(n: int) -> str:
            return "999+" if n == _LIMIT else str(n)

        single = self.total + self.started == 1
        if single:
            title = "Sync finished · Verification started" if self.started else f"{_LABEL[self.kind]} finished"
        else:
            title = " · ".join(
                f"{count(n)} {noun}{'s' if n != 1 else ''} {verb}"
                for n, noun, verb in ((self.total, "run", "finished"), (self.started, "verification", "started"))
                if n
            )
        if self.mismatched:
            title += " · Checksum mismatch"
        details = [
            f"{count(n)} {label}" for n, label in (
                (self.mismatched, "with checksum mismatches"), (self.failed, "failed"),
                (self.canceled, "canceled"), (self.incomplete, "incomplete"),
            ) if n
        ]
        body = " · ".join(details)
        if single and self.folders:
            separator = " ↔ " if self.kind == "comparison" else " → "
            paths = separator.join(map(_folder_label, self.folders))
            body = f"{body}\n{paths}" if body else paths
        return title, body or ("Review the results in NamiSync." if self.total else "Follow progress in NamiSync.")


class FinishGroups:
    """One active window and one bounded summary waiting for the shell."""

    def __init__(self) -> None:
        self.deadline: float | None = None
        self._sent_until = 0.0
        self._pending: Summary | None = None
        self._due: Summary | None = None
        self._phases: set[str] = set()

    def _queue(self, group: Summary, until: float) -> None:
        if self._due is None:
            self._due = group
        else:
            self._due.merge(group)
        self._sent_until = until

    def _advance(self, now: float) -> None:
        if self.deadline is not None and now >= self.deadline:
            self._queue(self._pending, self.deadline)
            self._pending = self.deadline = None
            self._phases.clear()

    def add_alert(self, now: float, session_id: str, result: Summary) -> None:
        """Banner publications arrive in order. Count a short linked run once."""
        self._advance(now)
        if result.started:
            if len(self._phases) < _LIMIT:
                self._phases.add(session_id)
        elif session_id in self._phases:
            self._phases.remove(session_id)
            if self._pending.started < _LIMIT:
                self._pending.started -= 1
            if not self._pending.total and not self._pending.started:
                self._pending = result
                return
        self.add(now, result)

    def add(self, finished: float, result: Summary) -> None:
        if finished < self._sent_until:
            return
        self._advance(finished)
        end = finished + _GROUP_SECONDS
        if self.deadline is None:
            self._pending = result
            self.deadline = end
        elif end <= self.deadline - _GROUP_SECONDS:
            # A recovered receipt belongs entirely before the pending group.
            self._queue(result, end)
        else:
            self.deadline = min(self.deadline, end)
            self._pending.merge(result)

    def take(self, now: float) -> Summary | None:
        self._advance(now)
        due, self._due = self._due, None
        return due


def _winrt(name: str):
    from System import Type

    return Type.GetType(name + ", " + name.rpartition(".")[0] + ", ContentType=WindowsRuntime", True)


def _enabled(notifier: object) -> bool:
    try:
        setting = notifier.GetType().GetProperty("Setting").GetValue(notifier)
    except Exception as error:
        # A newly registered unpackaged application can have no Settings
        # entry until its first Show. Windows still applies delivery policy.
        cause = getattr(error, "InnerException", None)
        return getattr(cause, "HResult", 0) & 0xFFFFFFFF == 0x80070490
    return str(setting) == "Enabled"


def show_banner(app_id: str, summary: Summary, current: Callable[[], bool]) -> bool:
    """Resolve WinRT lazily on the worker. No protocol or activation callback."""
    __import__("clr")
    from System import Activator, String

    manager = _winrt("Windows.UI.Notifications.ToastNotificationManager")
    notifier = manager.GetMethod("CreateToastNotifier", (String,)).Invoke(None, (app_id,))
    if not _enabled(notifier):
        return False
    title, body = summary.text()
    xml = ('<toast><visual><binding template="ToastGeneric">'
           f'<text>{escape(title)}</text><text>{escape(body)}</text>'
           '</binding></visual></toast>')
    doc = Activator.CreateInstance(_winrt("Windows.Data.Xml.Dom.XmlDocument"))
    doc.GetType().GetMethod("LoadXml", (String,)).Invoke(doc, (xml,))
    toast = Activator.CreateInstance(_winrt("Windows.UI.Notifications.ToastNotification"), (doc,))
    if not current():
        return False
    notifier.GetType().GetMethod("Show").Invoke(notifier, (toast,))
    return True
