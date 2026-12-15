{
  resetNavigation();
  heldBase = planHighlights.length;
  readBase = planWindows.length;
  navigationCallbacks.onHighlight(placementReview, "replace", placementNode(101), true, 101);
  await until(() => planHighlights.length === heldBase + 1);
  const accepted = navigationSummary(101);
  planHighlights[heldBase].resolve(accepted);
  await until(() => planWindows.length === readBase + 1);
  navigationCallbacks.onHighlight(placementReview, "replace", placementNode(102), true, 102);
  navigationCallbacks.onHighlight(placementReview, "replace", placementNode(103), true, 103);
  // The table's own window read is in flight on the same rows.
  placementReview.viewportRead = {cancel() {}};
  const acceptedWindow = placementWindow(accepted, 96);
  planWindows[readBase].resolve(acceptedWindow);
  await until(() => planHighlights.length === heldBase + 2);
  console.log("WITNESS-A table read in flight: earlier step painted =", placementReview.summary === accepted,
    "| travelStepWindow set =", placementReview.travelStepWindow === acceptedWindow);
  process.exit(0);
}