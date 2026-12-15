// Compact gestures only: Python owns membership, anchors, and range resolution.
export function pointerHighlightGesture(event) {
  const modified = event.ctrlKey || event.metaKey;
  return event.shiftKey ? (modified ? "add-range" : "extend")
    : modified ? "toggle" : "replace";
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
