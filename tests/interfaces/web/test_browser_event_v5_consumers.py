from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import subprocess

import pytest

from _event_v5_fixtures import (
    SESSION_ID,
    UTC_TIMESTAMP_CASES,
    bodies,
    cancellation_terminal_cases,
    envelope as event_envelope,
)
from _bridge_result_support import dispatch_result
from _frontend_test_support import _node_executable
from namisync.core.events import envelope_from_dict
from namisync.core.review import ReviewFactLimitExceeded
from namisync.core.session import (
    Disposition,
    OperationResult,
    PhaseResult,
    PhaseStatus,
    SessionState,
)
from namisync.interfaces.task_port import _TASK_RECORD_PAUSE_SUPPORT
from namisync.interfaces.web import bridge as bridge_module
from namisync.interfaces.web.task_snapshot import TaskPresentationState
from namisync.workflows import COMPARISON_KIND, EXECUTION_KIND, INVENTORY_KIND, PLAN_KIND, STORAGE_KIND, VERIFY_KIND
from namisync.workflows.views import (
    SessionRecordView,
    operation_result_view,
    session_event_view,
)


BRIDGE_JS = Path(bridge_module.__file__).parent / "assets" / "bridge.js"
TASK_ID = "task-" + "1" * 32
REQUEST_ID = "2" * 32
PLAN_REQUEST_ID = "3" * 32


def _assert_node_cases(cases: list[dict[str, object]]) -> None:
    node = _node_executable()
    if node is None:
        pytest.fail("the required Node validator runtime is unavailable")
    script = r"""
import { readFileSync } from "node:fs";
import { pathToFileURL } from "node:url";
globalThis.window = { addEventListener() {} };
const causes = pathToFileURL(process.argv[1].replace(/bridge\.js$/, "causes.js")).href;
const source = readFileSync(process.argv[1], "utf8").replace('"./causes.js"', JSON.stringify(causes)) +
  "\nexport { validateOperationResultView, validateTaskSummary, validateTaskSnapshot };";
const bridge = await import(
  "data:text/javascript;base64," + Buffer.from(source).toString("base64")
);
const corpus = JSON.parse(readFileSync(0, "utf8"));
const mismatches = [];
for (const item of corpus.cases) {
  let actual;
  if (item.kind === "snapshot") {
    actual = bridge.validateTaskSnapshot(item.value, {
      taskId: corpus.task_id, sessionId: corpus.session_id, snapshotRevision: null,
    });
  } else if (item.kind === "task-summary") {
    actual = bridge.validateTaskSummary(item.value);
  } else {
    actual = bridge.validateOperationResultView(item.value);
  }
  if (actual !== item.expected) {
    mismatches.push(item.name + ": expected " + item.expected + ", got " + actual);
  }
}
if (mismatches.length) throw new Error(mismatches.join("\n"));
"""
    completed = subprocess.run(
        [str(node), "--input-type=module", "--eval", script, str(BRIDGE_JS)],
        input=json.dumps({"task_id": TASK_ID, "session_id": SESSION_ID, "cases": cases}),
        capture_output=True,
        check=False,
        text=True,
        timeout=30,
    )
    assert completed.returncode == 0, completed.stderr


def test_required_node_accepts_snapshots_for_each_canonical_python_event() -> None:
    state = TaskPresentationState(TASK_ID, SESSION_ID, supports_pause=True)
    cases = [
        {
            "name": body_type,
            "kind": "snapshot",
            "expected": True,
            "value": state.advance(
                session_event_view(envelope_from_dict(event_envelope(body_type))), 0,
            ).snapshot(),
        }
        for body_type in bodies()
    ]

    assert len(cases) == 7
    _assert_node_cases(cases)


def test_required_node_operation_result_keeps_cancellation_truth() -> None:
    cases = []
    for name, accepted, summary in cancellation_terminal_cases():
        result = (
            OperationResult(
                status=SessionState(summary["status"]),
                canceled=summary["canceled"],
                disposition=Disposition(summary["disposition"]),
                phases=tuple(
                    PhaseResult(
                        phase["phase"], PhaseStatus(phase["status"]), 0, 0, 0, 0
                    )
                    for phase in summary["phases"]
                ),
            )
            if accepted
            else OperationResult(SessionState.COMPLETED)
        )
        value = dispatch_result(operation_result_view(result))["result"]
        if not accepted:
            value.update(
                filesystem=summary["status"],
                canceled=summary["canceled"],
                disposition=summary["disposition"],
                phases=summary["phases"],
            )
        cases.append({
            "name": name,
            "kind": "result",
            "expected": accepted,
            "value": value,
        })

    _assert_node_cases(cases)


def test_required_node_operation_result_keeps_review_fact_truth() -> None:
    result = OperationResult(
        SessionState.REFUSED,
        disposition=Disposition.UNRUN,
        review_fact_limit=ReviewFactLimitExceeded.plan_logical_bytes(),
    )
    value = dispatch_result(operation_result_view(result))["result"]
    cases = [
        {"name": "valid", "kind": "result", "expected": True, "value": value},
    ]
    for mutation in (
        {"tree_kind": "inventory"},
        {"population": "informational"},
        {"row_limit": 120_000},
        {"byte_limit": "9223372036854775806"},
    ):
        invalid = deepcopy(value)
        invalid["review_refusal"].update(mutation)
        cases.append({
            "name": str(mutation),
            "kind": "result",
            "expected": False,
            "value": invalid,
        })

    for limit in (119_999, 120_000, 120_001, 149_999, 150_000, 150_001):
        row_value = deepcopy(value)
        row_value["review_refusal"].update(axis="rows", row_limit=limit, byte_limit=None)
        cases.append({
            "name": f"row-limit-{limit}",
            "kind": "result",
            "expected": limit in (120_000, 150_000),
            "value": row_value,
        })

    _assert_node_cases(cases)


def test_required_node_snapshot_keeps_timestamp_boundary() -> None:
    record = SessionRecordView(
        SESSION_ID, PLAN_KIND, "completed", False,
        "2026-08-25T00:00:00+00:00", None, "2026-08-25T00:00:00+00:00",
        operation_result_view(OperationResult(SessionState.COMPLETED)),
    )
    snapshot = TaskPresentationState(TASK_ID, SESSION_ID, supports_pause=False).advance(record, 0).snapshot()
    cases = [
        {"name": name, "kind": "snapshot", "expected": accepted,
         "value": {**snapshot, "ended_at": timestamp}}
        for name, timestamp, accepted in UTC_TIMESTAMP_CASES
    ]
    _assert_node_cases(cases)


def test_required_node_snapshot_keeps_control_contract() -> None:
    cases = []
    for kind, supports_pause in _TASK_RECORD_PAUSE_SUPPORT.items():
        state = TaskPresentationState(
            TASK_ID, SESSION_ID, supports_pause=supports_pause,
        ).recover_lifecycle("running", True)
        snapshot = state.snapshot()
        assert snapshot["can_pause"] is supports_pause
        cases.extend((
            {"name": kind, "kind": "snapshot", "expected": True, "value": snapshot},
            {"name": f"{kind}-invalid-pause", "kind": "snapshot", "expected": False,
             "value": {**snapshot, "can_pause": True, "session_progress": "none"}},
        ))
    _assert_node_cases(cases)


def test_required_node_task_summary_keeps_complete_kind_catalogs() -> None:
    summary = {
        "task_id": TASK_ID,
        "session_id": SESSION_ID,
        "session_state": "active",
        "session_released": False,
        "folder_labels": [],
        "prior_session_id": None,
        "restore_state": None,
        "task_kind": PLAN_KIND,
        "request_id": REQUEST_ID,
        "plan_request_id": PLAN_REQUEST_ID,
        "session_kind": PLAN_KIND,
        "execution_session_id": None,
        "predecessor": None,
        "scan_unread": True,
        "check_unanswered": True,
        "mismatch_cleared": True,
    }
    cases = []
    for session_kind in _TASK_RECORD_PAUSE_SUPPORT:
        value = deepcopy(summary)
        value["session_kind"] = session_kind
        if session_kind in (COMPARISON_KIND, STORAGE_KIND):
            value.update(task_kind=session_kind, plan_request_id=None, mismatch_cleared=None,
                         scan_unread=False, check_unanswered=False)
            for name, accepted, patch in (
                ("unread", True, dict(session_released=True, session_state="completed", scan_unread=True)),
                ("early-unread", False, dict(scan_unread=True)),
                ("check", False, dict(check_unanswered=True)),
                ("wrong-task", False, dict(task_kind=INVENTORY_KIND)),
                ("wrong-session", False, dict(session_kind=INVENTORY_KIND)),
            ):
                cases.append({"name": f"{session_kind}-{name}", "kind": "task-summary", "expected": accepted,
                              "value": value | patch})
        elif session_kind != PLAN_KIND:
            value["execution_session_id"] = SESSION_ID if session_kind == EXECUTION_KIND else "9" * 32
        cases.append({
            "name": f"{session_kind}-summary-session-kind",
            "kind": "task-summary",
            "expected": True,
            "value": value,
        })
    inventory = deepcopy(summary)
    inventory.update(
        task_kind=INVENTORY_KIND,
        plan_request_id=None,
        session_kind=INVENTORY_KIND,
        mismatch_cleared=None,
    )
    cases.append({
        "name": "inventory-task-kind",
        "kind": "task-summary",
        "expected": True,
        "value": inventory,
    })
    cases.append({
        "name": "blank-task-null-kinds",
        "kind": "task-summary",
        "expected": True,
        "value": {
            "task_id": TASK_ID,
            "session_id": None,
            "session_state": None,
            "session_released": False,
            "folder_labels": [],
            "prior_session_id": None,
            "restore_state": None,
            "task_kind": None,
            "request_id": None,
            "plan_request_id": None,
            "session_kind": None,
            "execution_session_id": None,
            "predecessor": None,
            "scan_unread": False,
            "check_unanswered": False,
            "mismatch_cleared": None,
        },
    })
    blank = cases[-1]["value"]
    restored = dict(blank, task_kind=PLAN_KIND, prior_session_id=SESSION_ID, restore_state="ready",
                    folder_labels=["left", "right"])
    for labels in ([], ["a"], ["a", ""], ["a", "x" * 513], ["a", 1]):
        cases.append({"name": "bad-folder-labels", "kind": "task-summary", "expected": False,
                      "value": dict(restored, folder_labels=labels)})
    for state in ("ready", "interrupted", "close-only", "unknown"):
        cases.append({"name": f"restored-{state}", "kind": "task-summary", "expected": True,
                      "value": dict(restored, restore_state=state)})
    for kind in ("comparison", "storage"):
        for state in ("ready", "close-only", "unknown", "interrupted", "opening", "check"):
            cases.append({"name": f"restored-{kind}-{state}", "kind": "task-summary",
                          "expected": state in ("ready", "close-only"),
                          "value": dict(restored, task_kind=kind, restore_state=state,
                                        folder_labels=["one"] if kind == "storage" else ["a", "b"])})
    for field, value in (
        ("session_id", SESSION_ID), ("request_id", REQUEST_ID), ("session_released", True),
        ("task_kind", None), ("restore_state", "lost"), ("prior_session_id", None),
        ("session_state", "completed"), ("scan_unread", True), ("mismatch_cleared", False),
    ):
        cases.append({"name": f"invalid-restored-{field}", "kind": "task-summary", "expected": False,
                      "value": {**restored, field: value}})
    for fact in ("scan_unread", "check_unanswered"):
        cases.append({"name": f"blank-task-{fact}", "kind": "task-summary", "expected": False,
                      "value": {**blank, fact: True}})
        cases.append({"name": f"{fact}-of-another-type", "kind": "task-summary", "expected": False,
                      "value": {**summary, fact: 1}})
    for name, expected, base, cleared in (
        ("sync-not", True, summary, False), ("sync-unknown", True, summary, None), ("blank", False, blank, False),
        ("inventory", False, inventory, False), ("of-another-type", False, summary, 1),
    ):
        cases.append({"name": f"mismatch-cleared-{name}", "kind": "task-summary", "expected": expected,
                      "value": {**base, "mismatch_cleared": cleared}})
    old_task = f"task-{'5' * 32}"
    for name, expected, predecessor in (
        ("unlinked", True, {"task_id": old_task, "run_token": None, "kept": None}),
        ("audit", True, {"task_id": old_task, "run_token": REQUEST_ID, "kept": "audit-degraded"}),
        ("close", True, {"task_id": old_task, "run_token": REQUEST_ID, "kept": "close-failed"}),
        ("itself", False, {"task_id": TASK_ID, "run_token": None, "kept": None}),
        ("unknown-reason", False, {"task_id": old_task, "run_token": None, "kept": "replaced"}),
        ("bad-token", False, {"task_id": old_task, "run_token": "run", "kept": None}),
        ("session-field", False, {"task_id": old_task, "run_token": None, "kept": None, "session_id": SESSION_ID}),
        ("missing-kept", False, {"task_id": old_task, "run_token": None}),
        ("absent", False, None),
    ):
        value = deepcopy(summary)
        if predecessor is None:
            del value["predecessor"]
        else:
            value["predecessor"] = predecessor
        cases.append({"name": f"predecessor-{name}", "kind": "task-summary", "expected": expected, "value": value})
    for field, invalid in (
        ("task_kind", "invented"),
        ("session_kind", "invented"),
        ("session_kind", [VERIFY_KIND]),
        ("session_kind", 1),
    ):
        unknown = deepcopy(summary)
        unknown[field] = invalid
        cases.append({
            "name": f"invalid-{field}-{type(invalid).__name__}",
            "kind": "task-summary",
            "expected": False,
            "value": unknown,
        })

    _assert_node_cases(cases)
