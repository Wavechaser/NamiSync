"""A mixed rail survives exit or death, explicit recovery and another launch."""

import json

import pytest

from _child_process import Child, run_child


_MIXED = "from tests.interfaces.web._mixed_recovery_child import run; run()"


def _kill(script, *args):
    child = Child(script, *args)
    try:
        return json.loads(child.read())
    finally:
        child.kill()


@pytest.mark.parametrize("end", ["exit", "kill"])
def test_mixed_desktop_recovery(tmp_path, end):
    root = str(tmp_path)
    # Kill after the dispatcher consumes the queue entry, before the first copy.
    interrupted, = _kill("from tests.interfaces.web._recovery_child import run; run()", root, "start", "after")
    saved = _kill(_MIXED, root, end) if end == "kill" else json.loads(run_child(_MIXED, root, end))
    assert saved["rail"][0] == [interrupted[key] for key in ("task_id", "request_id", "session_id")]
    assert saved["ledger"][0] == 1 and saved["history"][0] == 5
    before, after = json.loads(run_child(_MIXED, root, "resume"))
    assert before == saved
    assert after["rail"][:1] + after["rail"][2:] == before["rail"]
    assert after["sync"] == before["offline"] and "offline" not in after
    assert after["check"] == before["check"] and after["queued"] == before["queued"]
    for source, target in (("sync", "copy"), ("queued", "out")):
        assert {k: v[0] for k, v in after[source].items()} == {k: v[0] for k, v in after[target].items()}
    assert after["ledger"][0] == 4 and after["history"][0] == 5
    assert after == json.loads(run_child(_MIXED, root, "inspect"))


_BROWSE = "from tests.interfaces.web._browse_recovery_child import run; run()"


@pytest.mark.parametrize("end", ["exit", "kill", "between"])
def test_browse_recovery(tmp_path, end):
    root = str(tmp_path)
    saved, gesture = json.loads(run_child(_BROWSE, root, end)) if end == "exit" else _kill(_BROWSE, root, end)
    both = [["new", "photo"], ["photo"]]
    assert saved["inventory"] == (both[:1] if end == "between" else both)
    assert saved["ledger"][0] == 1 and saved["history"][0] == 2
    before, after = json.loads(run_child(_BROWSE, root, "rescan", json.dumps(gesture)))
    assert before == saved
    assert after["inventory"] == both and after["ledger"][0] == 2 and after["history"][0] == 4
    # An unfinished audit keeps the interrupted predecessor alongside the new run.
    assert after["rail"][:-1] == (before["rail"] if end == "between" else before["rail"][:1])
    assert after["rail"][-1][2] != before["rail"][1][2]
    for key in ("files", "target", "photo"):
        assert after[key] == before[key]
    assert after == json.loads(run_child(_BROWSE, root, "inspect"))
