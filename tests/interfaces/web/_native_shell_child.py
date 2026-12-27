"""Exercise a Windows clipboard data object and an owned property sheet."""

import os
from pathlib import Path
import sys
from threading import Thread
import time
from types import SimpleNamespace
from uuid import uuid4

import _headed_native as native
from _headed_evidence import EvidencePaths, EvidencePublisher


def _dismiss_properties(name: str, report: dict) -> None:
    # Shell may omit the owner HWND. Match the child PID and unique fixture
    # name together on this process's private desktop before posting WM_CLOSE.
    deadline = native.scenario_deadline(12)
    while True:
        for hwnd in native._enumerate_windows():
            if (native._window_process_id(hwnd) == os.getpid()
                    and native._window_class(hwnd) == "#32770"
                    and native._is_window_visible(hwnd)
                    and name in native._window_text(hwnd)):
                native.close_window(hwnd)
                while native._is_window(hwnd):
                    time.sleep(min(0.025, deadline.remaining()))
                report["properties"] = True
                return
        time.sleep(min(0.025, deadline.remaining()))


def main(root: Path) -> None:
    import clr

    clr.AddReference("System.Windows.Forms")
    from System import Action, Func, String
    from System.Threading import ApartmentState, Thread as ManagedThread, ThreadStart
    from System.Windows.Forms import Application, DataObject, Form
    from namisync.interfaces.web import native_shell

    fixture = root / f"路径-{uuid4().hex}.txt"
    fixture.write_text("fixture", encoding="utf-8")
    report = {}

    def worker(form):
        window = SimpleNamespace(native=form)
        try:
            report["copied"] = native_shell.perform_shell_action(window, "copy", str(fixture))
            read = Func[String](native_shell._clipboard().GetText)
            report["clipboard"] = form.Invoke(read) == str(fixture)
            closer = Thread(target=_dismiss_properties, args=(fixture.stem, report))
            closer.start()
            report["requested"] = native_shell.perform_shell_action(window, "properties", str(fixture))
            closer.join()
        finally:
            form.Invoke(Action(form.Close))

    def run():
        # A private desktop shares the window station's live clipboard.
        clipboard = DataObject()
        native_shell._clipboard = lambda: clipboard
        form = Form()

        def shown(*_):
            Thread(target=worker, args=(form,)).start()

        form.Shown += shown
        Application.Run(form)

    thread = ManagedThread(ThreadStart(run))
    thread.SetApartmentState(ApartmentState.STA)
    thread.Start()
    thread.Join()
    EvidencePublisher(EvidencePaths(root)).publish_final(report)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
