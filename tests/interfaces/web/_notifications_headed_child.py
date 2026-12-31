"""Exercise Settings in the installed host under a one-use notification ID."""

import json
import sys
from types import SimpleNamespace
from unittest.mock import patch

from _page_journey import run_page_steps


_MINIMIZE = "await delay(1000); return {};"
_PHASE = "await delay(4000); return {};"
_FINISH = "await delay(7500); return {};"
_RESULT = "return result;"
_STEPS = (
    ("open", """
      await until(() => find('[data-action="pane-inventory"]')?.checkVisibility()
        && !find(".nami-task-rail__settings")?.disabled);
      find(".nami-task-rail__settings").click();
      await until(() => find("#notifications-enabled"));
      return {};
    """, None),
    ("settings", """
      await until(ready);
      const off = !toggle.checked && kinds.hidden;
      toggle.click();
      await until(() => ready() && toggle.checked && !kinds.hidden);
      const defaults = checked();
      kinds.querySelector('[value="storage"]').click();
      await until(() => ready() && checked().includes("storage"));
      kinds.querySelector('[value="sync-verify-started"]').click();
      await until(() => ready() && checked().includes("sync-verify-started"));
      toggle.scrollIntoView({block:"center"});
      return {off, defaults, saved: checked(), overflow:kinds.scrollWidth > kinds.clientWidth};
    """, "notifications"),
    ("minimize", _MINIMIZE, None),
    ("phase", _PHASE, None),
    ("finish", _FINISH, None),
    ("disable", """
      toggle.click();
      await until(() => ready() && !toggle.checked && kinds.hidden);
      return {off: !toggle.checked};
    """, None),
    ("result", _RESULT, None),
)


def main():
    from namisync.interfaces.task_port import TaskSetupLocationView
    from namisync.interfaces.web import feedback, host
    from namisync.interfaces.web.notifications import _winrt

    app_id = json.loads(sys.argv[sys.argv.index("--paths") + 1])["id"]
    result = {"sent": []}
    folders = tuple(map(TaskSetupLocationView, (r"D:\Test & Photos", r"E:\Backup\Photos")))
    window = SimpleNamespace()
    bind, show = feedback.DesktopFeedback.bind, feedback.show_banner

    def attach(owner, native, registry):
        window.owner, window.native = owner, native
        bind(owner, native, registry)

    def observe(*args):
        try:
            result["sent"].append([show(*args), *args[1].text()])
        except Exception as error:
            result["failure"] = type(error).__name__
            cause = getattr(error, "InnerException", None)
            result["hresult"] = hex(getattr(cause, "HResult", 0) & 0xFFFFFFFF)

    def script(step, paths):
        from System import String
        from System.Windows.Forms import FormWindowState

        if step == _MINIMIZE:
            window.native.WindowState = FormWindowState.Minimized
        elif step == _PHASE:
            window.owner.capture_verification("linked")(folders)
        elif step == _FINISH:
            for kind, integrity in (("storage", "not-run"), ("verify", "mismatch")):
                window.owner.capture(SimpleNamespace(
                    session_id=kind, kind=kind, state="completed", result=SimpleNamespace(
                        headline="success" if kind == "storage" else "mismatch",
                        integrity=integrity, canceled=False, phases=(), recording="ok", audit="ok",
                    ),
                ))(folders[:1])
        elif step == _RESULT:
            history = _winrt("Windows.UI.Notifications.ToastNotificationManager").GetProperty("History").GetValue(None)
            history.GetType().GetMethod("Clear", (String,)).Invoke(history, (app_id,))
        return """(async () => {
          const find = selector => document.querySelector(selector);
          const toggle = find("#notifications-enabled"), kinds = find("#notifications-kinds");
          const ready = () => !toggle.disabled && toggle.getAttribute("aria-disabled") === "false";
          const checked = () => [...kinds.querySelectorAll("input:checked")].map(e => e.value);
          const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
          const until = async test => {
            const start = performance.now();
            while (!test()) {
              if (performance.now()-start > 10000) throw new Error(JSON.stringify({
                status:find("#notifications-status")?.textContent, disabled:toggle?.disabled,
                checked:toggle?.checked, aria:toggle?.ariaDisabled, hidden:kinds?.hidden,
                selected:kinds && checked(), test:String(test),
              }));
              await delay(40);
            }
          };
          const result = """ + json.dumps(result) + """;
          try { """ + step + """ } catch (error) { return {error:String(error)}; }
        })()"""

    with (patch.object(host, "_notification_id", lambda identity: app_id),
          patch.object(feedback.DesktopFeedback, "bind", attach),
          patch.object(feedback, "show_banner", observe)):
        return run_page_steps(_STEPS, script)


if __name__ == "__main__":
    raise SystemExit(main())
