"""A read-only, task-local view over the completed comparison."""

from __future__ import annotations

from namisync.workflows import CompactUnsignedIntegers, ComparisonSnapshot

from .plan_review import _tail_text
from .review_view import next_revision
from .visible_sequence import (
    VisibleSequenceParameters, _derive_visible_sequence_from_validated, _validate_order,
    _validate_structure, window_visible_sequence,
)


COLUMNS = ("filename", "status", "a-size", "b-size", "a-modified", "b-modified")
FILTERS = ("differences", "only-a", "only-b")


def _number(value):
    return None if value is None else str(value)


def _side(value):
    if value is None:
        return None
    return {"path": value.path, "kind": value.kind, "attributes": value.attributes,
            "size": _number(value.size), "modified": _number(value.modified), "evidence": value.evidence}


class ComparisonReview:
    def __init__(self, snapshot: ComparisonSnapshot):
        _validate_structure(snapshot.tree.nodes)
        self.snapshot = snapshot
        self.revision = 0
        self.column = "filename"
        self.direction = "ascending"
        self.query = ""
        self.filters = frozenset()
        self.focus = snapshot.tree.nodes[0]
        self.collapsed = frozenset(
            node.node_id for node in snapshot.tree.nodes[1:] if node.is_container
            and snapshot.rows[node.position].status in ("only-a", "only-b")
        )
        self.order = self._sort(self.column, False)
        self.visible = self._derive(self.order, "", self.filters, self.focus, self.collapsed)

    def _sort(self, column, descending):
        if column == "filename" and not descending:
            # The workflow tree already visits siblings in folded filename order.
            nodes = self.snapshot.tree.nodes
            positions = range(len(nodes))
            _validate_order(nodes, positions)
            order = CompactUnsignedIntegers(positions)
            return order, order
        positions, ranks = self.snapshot.order(column, descending)
        _validate_order(self.snapshot.tree.nodes, positions)
        return CompactUnsignedIntegers(positions), CompactUnsignedIntegers(ranks)

    def _derive(self, order, query, filters, focus, collapsed):
        tree = self.snapshot.tree
        mask = None
        if focus.position or filters:
            matches = bytearray(len(tree.nodes))
            for i in range(focus.position + 1, focus.subtree_end):
                row = self.snapshot.rows[i]
                if (not filters or row.status in filters
                        or "differences" in filters and row.status != "same"):
                    matches[i] = 1
            mask = bytes(matches)
        positions, ranks = order
        return _derive_visible_sequence_from_validated(
            tree.nodes, tree.position_by_node_id, VisibleSequenceParameters(collapsed, query),
            ordered_source_positions=positions, order_rank_by_source_position=ranks,
            match_mask_by_position=mask,
        )

    def summary(self):
        crumbs = []
        node = self.focus
        while node.position:
            crumbs.append({"node_id": node.node_id, "name": node.rel_path.rpartition("\\")[2]})
            node = self.snapshot.tree.nodes[node.parent_index]
        return {
            "view_revision": self.revision, "search_query": self.query, "filters": sorted(self.filters),
            "sort_column": self.column, "sort_direction": self.direction, "crumbs": crumbs[::-1],
            "total": max(0, len(self.visible.visible_positions) - self.focus.depth - 1),
            "differences": self.snapshot.rows[self.focus.position].differences,
            "unread": self.snapshot.unread, "large": self.snapshot.large,
            "recorded": self.snapshot.recording is not None,
            "granularity_ns": str(self.snapshot.granularity_ns),
        }

    def _node(self, node_id):
        try:
            return self.snapshot.tree.node_for_id(node_id)
        except KeyError:
            raise ValueError("comparison item unavailable") from None

    def update(self, *, expected_revision, search_query, filters, sort_column,
               sort_direction, collapse_node_id, collapsed, focus_node_id):
        if expected_revision != self.revision:
            return self.summary()
        focus = self.snapshot.tree.nodes[0] if focus_node_id is None else self._node(focus_node_id)
        if focus.position and not focus.is_container:
            raise ValueError("comparison location must be a folder")
        hidden = self.collapsed
        if collapse_node_id is not None:
            if not self._node(collapse_node_id).is_container:
                raise ValueError("comparison item must be a folder")
            hidden = hidden | {collapse_node_id} if collapsed else hidden - {collapse_node_id}
        # The focused folder and its ancestors form breadcrumbs outside the list.
        node = focus
        ancestors = set()
        while node.position:
            ancestors.add(node.node_id)
            node = self.snapshot.tree.nodes[node.parent_index]
        order = self.order
        if (sort_column, sort_direction) != (self.column, self.direction):
            order = self._sort(sort_column, sort_direction == "descending")
        visible = self._derive(order, search_query, filters, focus, hidden - ancestors)
        self.revision = next_revision(self.revision)
        self.order, self.visible, self.focus, self.collapsed = order, visible, focus, hidden
        self.query, self.filters, self.column, self.direction = search_query, filters, sort_column, sort_direction
        return self.summary()

    def detail(self, *, expected_revision, node_id):
        node = self._node(node_id)
        if expected_revision != self.revision or not node.position:
            raise ValueError("comparison item changed")
        row = self.snapshot.rows[node.position]
        return {"view_revision": self.revision, "node_id": node_id, "status": row.status,
                "differences": row.differences, "a": _side(row.a), "b": _side(row.b),
                "checksums": row.checksums}

    def window(self, *, expected_revision, offset, limit, anchor_node_id):
        if expected_revision != self.revision:
            raise ValueError("comparison view changed")
        skip = self.focus.depth + 1
        window = window_visible_sequence(self.visible, offset=offset + skip, limit=limit)
        total = max(0, window.total - skip)
        anchor = None
        if anchor_node_id is not None:
            index = self.visible.visible_index_by_source_position[self._node(anchor_node_id).position]
            if skip <= index < window.total:
                anchor = index - skip
        rows = []
        for frame in window.rows:
            node = frame.node
            row = self.snapshot.rows[node.position]
            rows.append({
                "node_id": node.node_id, "display": _tail_text(node.rel_path.rpartition("\\")[2], 300),
                "depth": node.depth - skip, "is_container": node.is_container,
                "visible_index": frame.visible_index - skip,
                "parent_visible_index": None if frame.parent_visible_index < skip else frame.parent_visible_index - skip,
                "first_child_visible_index": None if frame.first_child_visible_index is None else frame.first_child_visible_index - skip,
                "position_in_set": frame.position_in_set, "set_size": frame.set_size, "expanded": frame.expanded,
                "status": row.status, "differences": row.differences,
                "items": node.subtree_end - node.position - 1,
                "a_size": _number(row.a and row.a.size), "b_size": _number(row.b and row.b.size),
                "a_modified": _number(row.a and row.a.modified), "b_modified": _number(row.b and row.b.modified),
            })
        return {"view_revision": self.revision, "offset": offset, "total": total, "rows": rows,
                "anchor_node_id": anchor_node_id, "anchor_visible_index": anchor}
