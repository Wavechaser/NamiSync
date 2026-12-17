// Compact gestures only: Python owns membership, anchors, and range resolution.
export function pointerHighlightGesture(event) {
  const modified = event.ctrlKey || event.metaKey;
  return event.shiftKey ? (modified ? "add-range" : "extend")
    : modified ? "toggle" : "replace";
}

// A host mark has scope only for the exact range the user still has staged.
export function stagedRow(review, row) {
  return review.stagedRevision != null && review.stagedRevision === review.summary.highlight_revision
    && review.stagedRevision === review.window.highlight_revision && row?.highlighted === true;
}

export function focusedIndex(review) {
  const node = focusedNode(review);
  if (node == null) return null;
  if (review.window.anchor_node_id === node) return review.window.anchor_visible_index;
  if (review.summary.highlight_focus_node_id === node) return review.summary.highlight_focus_visible_index;
  return review.window.rows.find(row => row.node_id === node)?.visible_index ?? null;
}

export function focusedNode(review) {
  return review.localNodeId === undefined ? review.summary.highlight_focus_node_id : review.localNodeId;
}

export function highlightedRow(review, row) {
  return review.stagedRevision == null ? focusedNode(review) === row.node_id : stagedRow(review, row);
}

// Escape clears; Up, Down, Home and End are travel the table names as a row:
// move is -1 or 1 from its origin, or "first" or "last", and Shift+Up or
// Shift+Down extends.
export function keyboardHighlightGesture(event) {
  if (event.key === "Escape") return "clear";
  if (event.altKey || event.ctrlKey || event.metaKey) return null;
  if (event.key === "Home") return {move: "first", extend: false};
  if (event.key === "End") return {move: "last", extend: false};
  if (event.key !== "ArrowUp" && event.key !== "ArrowDown") return null;
  return {move: event.key === "ArrowUp" ? -1 : 1, extend: event.shiftKey};
}
