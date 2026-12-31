"""Plan and Inventory review chrome parity, rendered by both real panels (M2-A6a)."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from _db_fixtures import file_stat, operation, plan
from _frontend_test_support import ASSET_ROOT, _node_executable, run_node_probe
from _review_fixtures import inventory_probe_fixture
from namisync.core.models import FileRecord
from namisync.core.pathing import normalize_relative_path
from namisync.core.planning import OperationKind
from namisync.core.preflight import Verdict
from namisync.interfaces.web.plan_review import PlanReviewState
from namisync.workflows import PlanSortColumn, SortDirection, build_plan_projection
from namisync.workflows.models import PlanArtifact, PlanRequest


PROJECT_ROOT = Path(__file__).parents[3]
PROBE = PROJECT_ROOT / "tests/assets/review_parity_probe.mjs"
ALLOWED = PROJECT_ROOT / "tests/assets/review_parity_allowed.json"


def _plan_views() -> dict[str, object]:
    """A real Plan projection paired with the Inventory specimen's subject file."""
    stat = file_stat(size=4096, mtime_ns=1_000_000_000)
    path = r"folder\evidence.txt"
    record = FileRecord(path, normalize_relative_path(path), stat.size, stat.mtime_ns,
                        stat.file_identity, stat.nlink, stat.metadata)
    value = plan((operation(OperationKind.COPY, source_path=path, target_path=path,
                            source=stat, intended=stat),))
    request = PlanRequest("2" * 32, value.source_root.path, value.target_root.path)
    source = SimpleNamespace(files=(record,), directories=(), unsupported=(), warnings=())
    empty = SimpleNamespace(files=(), directories=(), unsupported=(), warnings=())
    artifact = PlanArtifact.from_scans(request, source, empty, value, Verdict(True, (), SimpleNamespace()))
    view = PlanReviewState("task-" + "1" * 32, request.request_id,
        build_plan_projection(request.request_id, artifact), 0, r"C:\root", r"D:\target")
    views = {"default": {"summary": {**view.summary(), "selection_state": "reviewing"},
                         "window": view.window(expected_revision=0, offset=0, limit=256)}}
    view.update(expected_revision=0, search_query="no matching path", filters=frozenset(),
                sort_column=PlanSortColumn.PATH, sort_direction=SortDirection.ASCENDING,
                collapse_node_id=None, collapsed=None)
    views["empty"] = {"summary": {**view.summary(), "selection_state": "reviewing"},
                      "window": view.window(expected_revision=view.view_revision, offset=0, limit=256)}
    return views


def test_review_chrome_differences_match_the_recorded_allowlist(tmp_path: Path) -> None:
    node = _node_executable()
    assert node is not None, "Node.js is required for the review parity witness"
    fixture = tmp_path / "parity.json"
    fixture.write_text(json.dumps({"plan": _plan_views(), "inventory": inventory_probe_fixture()}),
                       encoding="utf-8")
    completed = run_node_probe([
        str(node), str(PROBE), str(PROJECT_ROOT / ASSET_ROOT), str(fixture), str(ALLOWED),
    ], timeout=15)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert completed.stderr == ""
    assert completed.stdout.startswith("ok "), completed.stdout
    print(completed.stdout.strip())  # drift and allowed counts, by owner


def test_both_review_pages_offer_stop_while_checking_scanning_or_planning() -> None:
    node = _node_executable()
    assert node is not None, "Node.js is required for the Stop witness"
    completed = run_node_probe([
        str(node), str(PROJECT_ROOT / "tests/assets/stop_controls_probe.mjs"), str(PROJECT_ROOT / ASSET_ROOT),
    ], timeout=15)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert completed.stdout == "ok\n"


def test_retry_and_edit_setup_are_offered_and_named_together(tmp_path: Path) -> None:
    node = _node_executable()
    assert node is not None, "Node.js is required for the Retry witness"
    fixture = tmp_path / "restart.json"
    fixture.write_text(json.dumps({"plan": _plan_views(), "inventory": inventory_probe_fixture()}),
                       encoding="utf-8")
    completed = run_node_probe([
        str(node), str(PROJECT_ROOT / "tests/assets/restart_offers_probe.mjs"),
        str(PROJECT_ROOT / ASSET_ROOT), str(fixture),
    ], timeout=15)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert completed.stdout == "ok\n"
