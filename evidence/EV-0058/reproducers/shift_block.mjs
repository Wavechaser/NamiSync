{
  resetNavigation();
  heldBase = planHighlights.length;
  readBase = planWindows.length;
  const r0 = placementReview.summary.highlight_revision;
  navigationCallbacks.onHighlight(placementReview, "replace", placementNode(101), true, 101);
  await until(() => planHighlights.length === heldBase + 1);
  const s101 = navigationSummary(101, {highlight_revision: r0 + 1});
  planHighlights[heldBase].resolve(s101);
  await until(() => planWindows.length === readBase + 1);
  navigationCallbacks.onHighlight(placementReview, "replace", placementNode(102), true, 102);
  planWindows[readBase].resolve(placementWindow(s101, 96));
  await until(() => planHighlights.length === heldBase + 2);
  console.log("REVIEW shift: step2 sent", JSON.stringify(calls.at(-1).slice(3)));
  navigationCallbacks.onHighlight(placementReview, "extend", placementNode(103), true, 103);
  const s102 = navigationSummary(102, {highlight_revision: r0 + 2});
  planHighlights[heldBase + 1].resolve(s102);
  await until(() => planHighlights.length === heldBase + 3);
  console.log("REVIEW shift: painted focus", placementReview.summary.highlight_focus_visible_index,
    "| receipt rev", placementReview.highlightReceipt?.highlight_revision, "named?", placementReview.highlightNamedReceipt === placementReview.highlightReceipt,
    "| extend sent", JSON.stringify(calls.at(-1).slice(3)), "| server revision", s102.highlight_revision);
  process.exit(0);
}