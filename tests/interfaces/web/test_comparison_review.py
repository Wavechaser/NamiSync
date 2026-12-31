"""Comparison tree gestures over a single completed workflow snapshot."""

from dataclasses import replace
from unittest.mock import Mock

import pytest

from namisync.core.models import DirRecord, MetadataSnapshot
from namisync.core.pathing import normalize_relative_path
from namisync.interfaces.web.comparison_review import COLUMNS, ComparisonReview
from namisync.workflows import comparison
from _db_fixtures import _file, _scan


@pytest.fixture
def review():
    def folder(path):
        return DirRecord(path, normalize_relative_path(path), 1, MetadataSnapshot(16, 1), None)

    a = replace(_scan(None, (
        _file(r"scope\inner\Straße", 1), _file(r"scope\inner\other", 2),
        _file(r"scope\inner\Éclair", 7), _file(r"scope\inner\äpfel", 8),
        _file(r"scope\same", 3), _file("outside", 4), _file(r"scope\zero", 5, size=0),
    )), directories=(folder("scope"), folder(r"scope\inner")))
    b = replace(_scan(None, (_file(r"scope\same", 3), _file(r"scope\right", 6))),
                directories=(folder("scope"),))
    snapshot = comparison.merge_comparison("sample", a, b, comparison._Admission(Mock()))
    return ComparisonReview(snapshot), {node.rel_path: node.node_id for node in snapshot.tree.nodes}


def _update(view, revision, **changes):
    gesture = dict(search_query="", filters=frozenset(), sort_column="filename",
                   sort_direction="ascending", collapse_node_id=None, collapsed=None, focus_node_id=None)
    return view.update(expected_revision=revision, **(gesture | changes))


def _window(view, revision, anchor, *, offset=0, limit=256):
    return view.window(expected_revision=revision, offset=offset, limit=limit, anchor_node_id=anchor)


def test_default_order_matches_folded_sibling_sort_on_open_and_return(review):
    view, ids = review
    initial = view.snapshot.order("filename", False)
    assert tuple(map(list, view.order)) == initial
    inner, anchor = ids[r"scope\inner"], ids[r"scope\inner\äpfel"]
    _update(view, 0, focus_node_id=inner)
    visible = view.visible
    for column in COLUMNS:
        for direction in ("ascending", "descending"):
            _update(view, view.revision, sort_column=column, sort_direction=direction, focus_node_id=inner)
            assert tuple(map(list, view.order)) == view.snapshot.order(column, direction == "descending")
    _update(view, view.revision, focus_node_id=inner)
    assert tuple(map(list, view.order)) == initial
    assert view.visible == visible
    page = _window(view, view.revision, anchor)
    assert [r["display"] for r in page["rows"]] == ["other", "Straße", "äpfel", "Éclair"]
    assert page["anchor_visible_index"] == 2
    assert view.detail(expected_revision=view.revision, node_id=anchor)["a"]["path"] == r"scope\inner\äpfel"


def test_comparison_match_retains_ancestors_and_honours_focus_and_collapse(review):
    view, ids = review
    scope, inner, item = ids["scope"], ids[r"scope\inner"], ids[r"scope\inner\Straße"]
    order = view.order
    search = dict(search_query="STRASSE", filters=frozenset({"only-a"}))
    assert _update(view, 0, **search)["total"] == 2
    page = _window(view, 1, item)
    assert page["anchor_visible_index"] is None
    assert [(r["node_id"], r["expanded"]) for r in page["rows"]] == [(scope, True), (inner, False)]
    assert _update(view, 1, **search, focus_node_id=inner)["crumbs"] == [
        {"node_id": scope, "name": "scope"}, {"node_id": inner, "name": "inner"},
    ]
    page = _window(view, 2, item)
    assert page["anchor_visible_index"] == 0
    row, = page["rows"]
    assert (row["node_id"], row["depth"], row["parent_visible_index"]) == (item, 0, None)
    assert _update(view, 2, focus_node_id=inner, filters=frozenset({"only-b"}))["total"] == 0
    assert _window(view, 3, item)["rows"] == []
    assert _update(view, 3, **search)["total"] == 2
    assert _update(view, 4, **search, collapse_node_id=inner, collapsed=False)["total"] == 3
    page = _window(view, 5, item, offset=1, limit=1)
    assert page["anchor_visible_index"] == 2
    row, = page["rows"]
    assert (row["node_id"], row["parent_visible_index"], row["first_child_visible_index"]) == (inner, 0, 2)
    assert view.order is order


@pytest.mark.parametrize("direction, expected", [
    ("ascending", ["zero", "same", "inner", "right"]),
    ("descending", ["same", "zero", "inner", "right"]),
])
def test_comparison_sort_then_filter_preserves_sibling_ranks_and_revisions(review, direction, expected):
    view, ids = review
    gesture = dict(sort_column="a-size", sort_direction=direction, focus_node_id=ids["scope"])
    assert _update(view, 0, **gesture)["total"] == 4
    order = view.order
    positions, ranks = order
    assert [ranks[i] for i in positions] == list(range(len(view.snapshot.tree.nodes)))
    page = _window(view, 1, ids["outside"])
    assert page["anchor_visible_index"] is None
    assert [r["display"] for r in page["rows"]] == expected
    summary = _update(view, 1, **gesture, filters=frozenset({"differences"}))
    assert summary["total"] == 3
    assert _update(view, 1) == summary
    assert view.order is order
    with pytest.raises(ValueError, match="view changed"):
        _window(view, 1, None)
    page = _window(view, 2, ids[r"scope\right"])
    assert page["anchor_visible_index"] == 2
    assert [(r["display"], r["position_in_set"], r["set_size"]) for r in page["rows"]] == [
        ("zero", 1, 3), ("inner", 2, 3), ("right", 3, 3),
    ]
