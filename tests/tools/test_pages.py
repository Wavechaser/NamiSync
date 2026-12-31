from __future__ import annotations

import json
from pathlib import Path
import re

import pytest

from tools.pages import __main__ as cli, architecture, history, plan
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


def test_changelog_reads_outcomes_written_as_paragraphs(tmp_path: Path) -> None:
    (tmp_path / "CHANGELOG.md").write_text(
        "# Changelog\n\n## M2\n\n### M2 Segment C\n\n"
        "#### Save tasks (2026-12-25)\n\nTasks come back\nafter a restart.\n\nNothing starts.\n\n"
        "- A point\n  continued.\n\nA closing line.\n",
        encoding="utf-8",
    )

    task, = history.changelog(tmp_path)["tasks"]

    assert task["b"] == ["Tasks come back after a restart.", "Nothing starts.", "A point continued.", "A closing line."]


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


_PLAN = """# M2 Plan

## Checkpoint Register

**Work order (user direction, 2026-12-16).** Pause Segment B for
[Segment S](#segment-s--simplify). S1 is complete.

### Segment B — See And Act

- **Aim.** Show what happened. More text.
- **M2-B1 Window framing** (complete, 2026-12-14; accepted
  2026-12-13). Frames the window.
  - **Decisions** (user, 2026-12-13). Keep the caption.
- **M2-B6 History page** (proposed). See [the features](FEATURES.md).
- **M2-B12 CLI parity** (complete, 2026-12-15; split into B12a and B12b).
  - **Closed** (2026-12-15) after review.
- **M2-B12a Commit tokens** (complete, 2026-12-14).
  - **Delivered** in `ef35014c`.
- **M2-B12b Run-scoped verify** (complete, 2026-12-15; rides along).

### Segment S — Simplify

- **M2-S1 Proportionate review** (complete, 2026-12-16).
- **M2-S2 Import law** (active, accepted 2026-12-16, after S1).
- **M2-S3 Execution admission** (proposed, after S2).
- **M2-S4 Task observations** (proposed, after S3).
  - **Inherited from M2-A13** (2026-12-03). Joiners.

| Row | Status |
| --- | --- |
| S1 | `done` |

## Feature Specification

- **M2-X1 Not a row** (proposed).
"""


def test_plan_reads_states_from_the_register_structure() -> None:
    segments, top, order = plan.parse(_PLAN.splitlines())
    rows = {r.id: r for r in top} | {c.id: c for r in top for c in r.children}

    assert [(s["key"], s["name"], s["aim"]) for s in segments] == [
        ("B", "See And Act", "Show what happened."), ("S", "Simplify", "")]
    assert order.startswith("**Work order (user direction, 2026-12-16).** Pause Segment B")
    assert "X1" not in rows
    assert [c.id for c in rows["B12"].children] == ["B12a", "B12b"]
    assert {i: r.state for i, r in rows.items()} == {
        "B1": "complete", "B6": "proposed", "B12": "complete", "B12a": "complete",
        "B12b": "complete", "S1": "complete", "S2": "active", "S3": "proposed", "S4": "proposed"}
    assert rows["B1"].status == "complete, 2026-12-14; accepted 2026-12-13"
    assert rows["B1"].date == "2026-12-14"
    assert rows["B12b"].rides
    assert rows["S3"].after == ["S2"]
    assert rows["S4"].labels == ["Inherited from M2-A13"]


@pytest.mark.parametrize(("status", "after"), [
    ("proposed, after G14 and G23", ["G14", "G23"]),
    ("proposed, after D10, rides along", ["D10"]),
    ("proposed, after S10–S12, B9a and C1", ["S10", "S11", "S12", "B9a", "C1"]),
    ("complete, 2026-12-20", []),
])
def test_plan_reads_every_predecessor(status: str, after: list[str]) -> None:
    _, top, _ = plan.parse(f"### Segment G — Polish\n\n- **M2-G30 Row** ({status}).\n".splitlines())

    assert top[0].after == after


def test_plan_page_board_now_strip_panel_and_full_text(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    (root / "docs").mkdir(parents=True)
    (root / "docs" / "M2_PLAN.md").write_text(_PLAN, encoding="utf-8")

    out, count, warnings = plan.build(root, tmp_path / "out" / "pages" / "plan.html")

    page = out.read_text(encoding="utf-8")
    now = page.split('<div class="now">', 1)[1].split("</div></div>", 1)[0]
    assert count == 9 and warnings == []
    assert '<section class="seg g-paused">' in page and "<em>Paused</em>" in page
    assert '<button class="mini s-active" data-row="S2"><b>S2</b> Import law' in now
    assert '<button class="mini s-proposed" data-row="S3"><b>S3</b> Execution admission<span>waits for S2</span>' in page
    assert 'data-row="S4"><b>S4</b>' not in now
    assert '<div class="chip s-complete ride small"><button class="hit" data-row="B12b"' in page
    assert '<i class="tag">Inherited from</i>' in page
    assert '<li id="m2-b12a">' in page
    assert '<a href="../../repo/docs/FEATURES.md">the features</a>' in page
    assert '<a class="l3" href="#segment-s--simplify">Segment S — Simplify</a>' in page
    assert "<td><code>done</code></td>" in page
    # The panel carries each row's text without repeating its title and status.
    details = json.loads(page.split("const D=", 1)[1].split(";\nconst P=", 1)[0].replace("<\\/", "</"))
    assert details["B1"]["html"].startswith("<p>Frames the window.</p><ul><li><strong>Decisions</strong>")


_GROUPED = """## Checkpoint Register

### Segment S — Simplify

#### Foundation

- **M2-S1 Review** (complete, 2026-11-25 to 2026-11-27).
- **M2-S2 Split** (complete, 2026-12-15; accepted 2026-12-14; split into S2a to S2b).

#### Further

- **M2-S3 Follow** (complete, 2026-12-17).
- **M2-S4 Close** (proposed, after S3).
"""


def test_plan_groups_rows_under_sub_headings_and_folds_finished_groups(tmp_path: Path) -> None:
    _, top, _ = plan.parse(_GROUPED.splitlines())
    rows = {r.id: r for r in top}

    assert [(r.id, r.group) for r in top] == [
        ("S1", "Foundation"), ("S2", "Foundation"), ("S3", "Further"), ("S4", "Further")]
    # A date range ends the row; split wording with "to" is not a range.
    assert rows["S1"].date == "2026-11-27"
    assert rows["S2"].date == "2026-12-15"

    root = tmp_path / "repo"
    (root / "docs").mkdir(parents=True)
    (root / "docs" / "M2_PLAN.md").write_text(_GROUPED, encoding="utf-8")
    page = plan.build(root, tmp_path / "plan.html")[0].read_text(encoding="utf-8")
    assert '<details class="fold grp"><summary>Foundation <span>S1–S2 · 2 done</span>' in page
    assert '<div class="grp"><h4>Further</h4>' in page


def test_plan_next_covers_every_open_segment_before_the_release(tmp_path: Path) -> None:
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "M2_PLAN.md").write_text("""### Segment D — Look

- **M2-D1 Compare** (complete, 2026-12-26).

### Segment G — Polish

- **M2-G1 Icons** (complete, 2026-12-21).
- **M2-G2 Drop** (proposed, after D1).
- **M2-G3 Checksums** (proposed, after G1 and G2).

### Segment O — Optimization

- **M2-O1 Indexes** (proposed).
- **M2-O2 Summaries** (proposed).
- **M2-O3 Disks** (proposed).
- **M2-O4 Reopening** (proposed, after S1).
- **M2-O5 Locks** (proposed).

### Segment S — Simplify

- **M2-S1 Fixtures** (proposed).

### Release

- **M2-R1 Release** (proposed).
""", encoding="utf-8")

    page = plan.build(tmp_path, tmp_path / "plan.html")[0].read_text(encoding="utf-8")

    # G3 waits for G2 although its first predecessor is complete.
    box = page.split("<h4>Next</h4>", 1)[1].split("</div>", 1)[0]
    assert re.findall(r'data-row="(\w+)"', box) == ["G2", "O1", "O2", "O3", "S1"]
    # Columns keep the plan's own order.
    assert re.findall(r'<section class="seg [^"]*"><header><h3><span>(\w)</span>', page) == list("DGOSR")


def test_plan_reports_rows_that_break_the_status_rule(tmp_path: Path) -> None:
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "M2_PLAN.md").write_text("""### Segment B — See

- **M2-B1 Unknown word** (in progress; accepted by the user, 2026-12-20).
- **M2-B2 No date** (complete; `abc1234`).
- **M2-B3 Parent left open** (proposed; split into B3a).
- **M2-B3a Child** (complete, 2026-12-20).
- **M2-B4 Closed but open** (active, accepted 2026-12-20).
  - **Delivered** in `abc1234`.
- **M2-B5 No acceptance** (active).
- **M2-B6 Fine** (active, accepted 2026-12-20; waits for the user).
- **M2-B7** (complete, 2026-12-20). No title.

**M2-B8 Not a list item** (complete, 2026-12-20).
""", encoding="utf-8")

    out, _, warnings = plan.build(tmp_path, tmp_path / "plan.html")

    assert [w.split(" ", 1)[0] for w in warnings] == [
        "M2-B7", "M2-B8", "M2-B1", "M2-B2", "M2-B3", "M2-B4", "M2-B5"]
    assert "leaves it out" in warnings[0] and "leaves it out" in warnings[1]
    assert "opens with 'in'" in warnings[2] and "docs/M2_PLAN.md:3" in warnings[2]
    # An unknown state never passes for a known one.
    assert '<div class="chip s-unclear"><button class="hit" data-row="B1"' in out.read_text(encoding="utf-8")


def test_command_builds_every_page_and_prints_only_that_pages_warnings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(history, "collect", lambda *a, **k: {"tasks": [], "commits": {}, "sessions": []})
    monkeypatch.setattr(architecture, "collect", lambda *a, **k: (
        {"nodes": [], "edges": [], "contracts": [], "traces": []}, ["from architecture"]))
    monkeypatch.setattr(plan, "build", lambda root, out: (out, 0, ["from plan"]))

    # History has no warnings of its own, first or after a page that has some.
    assert cli.main(["history", "architecture", "history", "plan", "--no-sessions", "--output", str(tmp_path)]) == 0

    assert capsys.readouterr().err.splitlines() == ["warning: from architecture", "warning: from plan"]


def test_architecture_model_resolves_against_this_checkout() -> None:
    data, warnings = architecture.collect(ROOT, tests=False)

    nodes = {n["id"] for n in data["nodes"]}
    edges = {e["id"] for e in data["edges"]}
    assert all(e["from"] in nodes and e["to"] in nodes for e in data["edges"])
    assert all(step["e"] in edges for t in data["traces"] for step in t["steps"])
    assert all(isinstance(w, str) for w in warnings)
    assert data["meta"]["src"] and data["meta"]["figs"]
