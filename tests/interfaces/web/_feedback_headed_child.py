"""Observe completed native calls on a real, minimized WinForms window."""

import json
from types import SimpleNamespace
from unittest.mock import patch

from _page_journey import run_page_steps


def main():
    from namisync.interfaces.web.feedback import DesktopFeedback
    from namisync.interfaces.web.taskbar import Taskbar

    bind, progress, flash = DesktopFeedback.bind, Taskbar.progress, Taskbar.flash
    calls = []
    window = SimpleNamespace(active=())

    def attach(owner, native, registry):
        window.owner = owner
        window.native = native
        registry.feedback_progress = lambda: window.active
        bind(owner, native, registry)

    def observe_progress(bar, state, percent):
        progress(bar, state, percent)
        calls.append((state, percent))

    def observe_flash(bar, active):
        flash(bar, active)
        calls.append(active)

    steps = ("ready", "minimize", "single", "concurrent", "mixed", "paused", "success", "finish", "clear", "result")

    def script(step, paths):
        from System.Windows.Forms import FormWindowState

        owner = window.owner
        if step == "minimize":
            window.native.WindowState = FormWindowState.Minimized
        elif step == "single":
            window.active = (("running", 35),)
            owner.started()
        elif step == "concurrent":
            window.active += (("running", 65),)
        elif step == "mixed":
            window.active = (("paused", 35), ("running", 65))
        elif step == "paused":
            window.active = (("paused", 35), ("paused", 65))
        elif step == "success":
            window.active = ()
            owner.capture(SimpleNamespace(kind="verify", state="completed", result=None))()
        elif step == "finish":
            paths["background"] = owner._background
            for kind in ("storage", "verify"):
                owner.capture(SimpleNamespace(kind=kind, state="failed", result=None))()
        elif step == "clear":
            owner.started()
        elif step == "result":
            return "(" + json.dumps({
                "background": paths["background"],
                "minimized": window.native.WindowState == FormWindowState.Minimized,
                "calls": calls,
            }) + ")"
        delay = 3000 if step in ("success", "finish") else 1200
        return f"new Promise(resolve => setTimeout(() => resolve({{}}), {delay}))"

    with (patch.object(DesktopFeedback, "bind", attach),
          patch.object(Taskbar, "progress", observe_progress),
          patch.object(Taskbar, "flash", observe_flash)):
        return run_page_steps(tuple((step, step, None) for step in steps), script)


if __name__ == "__main__":
    raise SystemExit(main())
