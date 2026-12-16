from __future__ import annotations

import json
from pathlib import Path
import re

import pytest

from tools.pages import architecture, history, plan
from tools.pages._common import DATA_SLOT, ROOT, PageError, render


def test_changelog_reads_dated_tasks_nested_bullets_and_phase_text(tmp_path: Path) -> None:
    (tmp_path / "CHANGELOG.md").write_text(
        "# Changelog\n\n## M2\n\nDurable sessions.\n\n### M2 Segment B\n\nWhat the user sees.\n\n"
        "#### Presets file (2026-12-14 – 2026-12-15)\n\n- Saves setups\n  across restarts.\n  - one .bak\n\n"
        "#### Window framing (2026-12-13)\n\n- Caption.\n",
        encoding="utf-8",
    )

    log = history.changelog(tmp_path)

    assert log["ms"] == {"M2": "Durable sessions."}
    assert log["ph"] == {"M2 Segment B": "What the user sees."}
    assert log["tasks"] == [
        {"m": "M2", "p": "M2 Segment B", "t": "Presets file", "s": "2026-12-14", "e": "2026-12-15",
         "b": ["Saves setups across restarts.", "· one .bak"]},
        {"m": "M2", "p": "M2 Segment B", "t": "Window framing", "s": "2026-12-13", "e": "2026-12-13",
         "b": ["Caption."]},
    ]


def test_changelog_without_dated_tasks_is_refused(tmp_path: Path) -> None:
    (tmp_path / "CHANGELOG.md").write_text("# Changelog\n", encoding="utf-8")

    with pytest.raises(PageError):
        history.changelog(tmp_path)


def _transcript(folder: Path, name: str, title: str | None, *stamps: str) -> None:
    lines = [json.dumps({"type": "user", "timestamp": f"{s}T10:00:00Z"}) for s in stamps]
    if title is not None:
        lines.insert(1, json.dumps({"type": "custom-title", "customTitle": title}))
    lines.append("not json")
    (folder / f"{name}.jsonl").write_text("\n".join(lines), encoding="utf-8")


def test_sessions_keep_named_sessions_once_at_their_latest_activity(tmp_path: Path) -> None:
    _transcript(tmp_path, "a", "Plan review", "2026-12-01", "2026-12-03")
    _transcript(tmp_path, "b", "Plan review", "2026-12-05")
    _transcript(tmp_path, "c", "Build M2-B1", "2026-12-02")
    _transcript(tmp_path, "d", "Side chat", "2026-12-04")
    _transcript(tmp_path, "e", "btw: status", "2026-12-04")
    _transcript(tmp_path, "f", None, "2026-12-04")

    assert history.sessions(tmp_path) == [
        {"t": "Build M2-B1", "d": "2026-12-02"},
        {"t": "Plan review", "d": "2026-12-05"},
    ]
    assert history.sessions(tmp_path / "missing") == []
    assert history.sessions(None) == []


@pytest.mark.parametrize(
    ("path", "lane"),
    [
        ("namisync/core/place_identity.py", "core"),
        ("namisync/interfaces/cli_errors.py", "cli"),
        ("namisync/interfaces/web/frame.py", "bridge"),
        ("namisync/interfaces/web/assets/presets.js", "ui"),
        ("docs/HANDOFF.md", "plans"),
        ("docs/DESKTOP_UI.md", "docs"),
        ("tools/pages/history.py", "tools"),
    ],
)
def test_area_lanes_place_paths_by_first_match(path: str, lane: str) -> None:
    assert next(key for key, _, pattern in history.LANES if re.search(pattern, path)) == lane


def test_render_fills_the_one_data_slot_and_cannot_close_the_script(tmp_path: Path) -> None:
    out = render("history.html", {"t": "</script><b>"}, tmp_path / "x" / "page.html")

    page = out.read_text(encoding="utf-8")
    assert DATA_SLOT not in page
    assert '{"t":"<\\/script><b>"}' in page


def test_plan_page_overview_links_and_contents(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    (root / "docs").mkdir(parents=True)
    (root / "docs" / "M2_PLAN.md").write_text(
        "# M2 Plan\n\n## Segment B\n\nSee [the features](FEATURES.md) and [this](#segment-b).\n\n"
        "- **M2-B1 Window framing** (complete, 2026-12-14)\n"
        "- **M2-B6 History page** (proposed)\n"
        "- **M2-A1 Live-data guard** (complete; rides along)\n\n"
        "| Row | Status |\n| --- | --- |\n| B1 | `done` |\n",
        encoding="utf-8",
    )

    out, count = plan.build(root, tmp_path / "out" / "pages" / "plan.html")

    page = out.read_text(encoding="utf-8")
    assert count == 3
    assert '<a href="../../repo/docs/FEATURES.md">the features</a>' in page
    assert '<a href="#segment-b">this</a>' in page
    assert '<a class="l2" href="#segment-b">Segment B</a>' in page
    assert '<div class="cp"><b>B1</b> Window framing' in page
    assert '<div class="cp ride"><b>A1</b> Live-data guard' in page
    assert "<td><code>done</code></td>" in page


def test_architecture_model_resolves_against_this_checkout() -> None:
    data, warnings = architecture.collect(ROOT, tests=False)

    nodes = {n["id"] for n in data["nodes"]}
    edges = {e["id"] for e in data["edges"]}
    assert all(e["from"] in nodes and e["to"] in nodes for e in data["edges"])
    assert all(step["e"] in edges for t in data["traces"] for step in t["steps"])
    assert all(isinstance(w, str) for w in warnings)
    assert data["meta"]["src"] and data["meta"]["figs"]
