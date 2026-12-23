import assert from "node:assert/strict";

export function assertSameNode(actual, expected, message) {
  if (actual !== expected) assert.fail(message ?? "fake DOM node identity changed");
}

export function assertSameNodes(actual, expected, message) {
  assert.equal(actual.length, expected.length, message);
  for (let index = 0; index < actual.length; index += 1) {
    assertSameNode(actual[index], expected[index], `${message} at index ${index}`);
  }
}

// Status directions must resolve to a currently usable rendered action.
export function assertReviewDirections(root, bulkResume = false) {
  const walk = (node) => [node, ...(node.children ?? []).flatMap(walk)];
  const nodes = walk(root);
  const visible = (node) => {
    for (let current = node; current != null; current = current.parentElement) if (current.hidden) return false;
    return true;
  };
  const text = (node) => (node.children?.length ? node.children.map(text).join("") : node.textContent ?? "");
  const line = nodes.find(node => node.className?.split(/\s+/).includes("nami-plan-review__status"));
  if (!line) return;
  const status = text(line);
  const usable = (predicate) => nodes.some(node => predicate(node) && visible(node) && !node.disabled && node.ariaDisabled !== "true");
  for (const [direction, predicate] of [
    [/Select Check outcome/, node => node.dataset?.control === "check" || (node.tagName === "BUTTON" && text(node) === "Check outcome")],
    [/Select Reload view/, node => node.dataset?.control === "reload"],
    [/Resume when ready/, node => node.dataset?.control === "pause-resume" && /resume$/.test(node.dataset?.action)],
    [/select Cancel execution/, node => node.dataset?.control === "cancel"
      && ["Cancel execution", "Confirm cancellation"].includes(node.ariaLabel)],
    [/use Refresh/i, node => node.dataset?.action === "inventory-refresh"],
    [/use Verify selected/i, node => node.dataset?.action === "inventory-verify"],
    [/results in Details/, node => node.className?.split(/\s+/).includes("nami-plan-review__details-toggle")],
  ]) if (direction.test(status)) assert.ok(usable(predicate), `unavailable direction ${direction}: ${status}`);
  if (/Use Resume all/.test(status)) assert.equal(bulkResume, true, `unavailable Resume all: ${status}`);
}
