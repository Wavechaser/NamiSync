{
  resetNavigation();
  await settle();
  const before = liveHighlights.length;
  const callsBefore = viewportCalls.length;
  const activeBefore = treeRoot.getAttribute("aria-activedescendant");
  viewportReply = delayedViewport();
  const pageIn = viewportReply;
  treeRoot.dispatch("keydown", {key:"End"});
  await settle(); while (frames.length) frames.shift()(); await settle();
  const requested = viewportCalls.slice(callsBefore).map((call) => call[2]);
  // An app paint of a keyboard step arrives while the table pages in End's row.
  const repainted = {...liveReview.window};
  liveReview.window = repainted;
  liveReview.keyboardRevealWindow = repainted;
  app.panel.render(liveTask);
  pageIn.resolve(fixture.tail);
  viewportReply = null;
  await settle(); while (frames.length) frames.shift()(); await settle();
  await liveReview.highlightQueue; await settle();
  const lastTail = fixture.tail.rows.at(-1);
  console.log("WITNESS-B inventory page-in: reads at", JSON.stringify(requested), "| active before", activeBefore,
    "| End named its paged-in row =", liveHighlights.slice(before).some(([gesture, nodeId]) => gesture === "replace" && nodeId === lastTail.node_id),
    "| highlights", JSON.stringify(liveHighlights.slice(before).map(([g, n]) => g + ":" + n.slice(-4))), "| tail last", lastTail.visible_index);
  process.exit(0);
}