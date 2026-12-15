const GESTURE_QUIET_FRAMES = 3;
const GESTURE_QUIET_MS = 100;
// The events that release a held gesture input.
const GESTURE_RELEASES = Object.freeze({pointer: ["pointerup", "pointercancel"], touch: ["touchend", "touchcancel"]});

export function createTableController(viewport, rowHeight, topInset, callbacks) {
  const document = viewport.ownerDocument;
  const view = document.defaultView;
  let generation = 0;
  let total = 0;
  let offset = 0;
  let end = 0;
  let pending = null;
  let settled = null;
  let observedTop = viewport.scrollTop;
  let direction = 0;
  let expectedScroll = null;
  let pendingFollowTop = null;
  // The user's scroll gesture (see beginGesture), or null.
  let gesture = null;
  let gestureFramePending = false;
  let framePending = false;
  let disposed = false;

  let measuredHeight = null;
  const height = () => measuredHeight = Math.max(0, viewport.clientHeight - topInset);
  function bounds(full = false) {
    const top = Math.max(0, viewport.scrollTop);
    // Scroll offsets are rounded to device pixels, including after revealRow.
    const rounding = 0.5 / (view.devicePixelRatio || 1) + 1e-6;
    return full
      ? [Math.ceil((top - rounding) / rowHeight), Math.floor((top + height() + rounding) / rowHeight) - 1]
      : [Math.min(Math.floor(top / rowHeight), total - 1),
        Math.min(Math.max(Math.ceil((top + height()) / rowHeight) - 1,
          Math.floor(top / rowHeight)), total - 1)];
  }
  function clearPending() { pending = null; }
  function cancelPending() {
    const cancelled = pending?.generation;
    clearPending();
    if (cancelled !== undefined) callbacks.requestCancelled?.(cancelled);
  }
  function resetTravel() {
    direction = 0;
    observedTop = viewport.scrollTop;
  }
  function invalidate() { generation += 1; cancelPending(); }
  function reset() {
    generation += 1;
    clearPending();
    total = 0;
    offset = 0;
    end = 0;
    settled = null;
    pendingFollowTop = null;
    resetTravel();
  }
  function beginRequest(index, kind) {
    generation += 1;
    cancelPending();
    settled = null;
    pendingFollowTop = null;
    pending = Object.freeze({generation, index, kind, direction,
      scrollTop: kind === "scroll" ? viewport.scrollTop : null,
      clientHeight: kind === "scroll" ? height() : null});
    return generation;
  }
  function beginWindowRequest(index = null) {
    if (disposed) throw new Error("table controller is disposed");
    resetTravel();
    return beginRequest(index, "external");
  }
  function finishWindowRequest(requestGeneration, outcome) {
    if (disposed || requestGeneration !== generation || pending?.generation !== requestGeneration) return false;
    const request = pending;
    clearPending();
    settled = outcome === "retired" || outcome === "changed" || height() <= 0 ? null
      : request.kind === "scroll" ? request
        : {scrollTop: viewport.scrollTop, clientHeight: height()};
    if (outcome === "changed" || (outcome !== "retired" &&
        (settled?.scrollTop !== viewport.scrollTop || settled?.clientHeight !== height()))) schedule();
    return true;
  }
  function overlaps(window) {
    return height() > 0 && window.offset * rowHeight < viewport.scrollTop + height()
      && (window.offset + window.rows.length) * rowHeight > viewport.scrollTop;
  }
  function acceptsWindow(requestGeneration, window) {
    return !disposed && requestGeneration === generation
      && (pending?.kind !== "scroll" || height() <= 0 || overlaps(window));
  }
  function adoptWindow(window) {
    pendingFollowTop = null;
    total = window.total;
    offset = Math.min(window.offset, total);
    end = offset + window.rows.length;
    settled = null;
  }
  function setWindow(window) {
    // External publications retire panel demand; their app still owns the read.
    if (window.total === 0) reset();
    adoptWindow(window);
    schedule();
  }
  function commitWindow(requestGeneration, window, paint, reveal = true) {
    if (disposed || requestGeneration !== generation) return false;
    const request = pending;
    if (!acceptsWindow(requestGeneration, window)) {
      finishWindowRequest(requestGeneration);
      return false;
    }
    const preservedTop = viewport.scrollTop;
    adoptWindow(window);
    clearPending();
    paint(request, () => {
      if (request?.kind === "scroll" || !reveal) setScrollTop(preservedTop, false);
    });
    if (request?.kind === "scroll" && viewport.scrollTop === request.scrollTop
        && height() === request.clientHeight) settled = request;
    else schedule();
    return true;
  }
  function requestWindow(index, kind, start = Math.max(0, index - 32)) {
    if (kind === "scroll" && pending?.kind === "scroll" && pending.direction === direction) return;
    const requestGeneration = beginRequest(index, kind);
    try { callbacks.requestIndex(index, requestGeneration, start); }
    catch (error) {
      if (pending?.generation === requestGeneration) clearPending();
      throw error;
    }
  }
  function requestKeyboard(index) { resetTravel(); requestWindow(index, "keyboard"); }
  function invalidateInternalRequest() {
    if (pending?.kind === "keyboard" || pending?.kind === "scroll") invalidate();
  }
  function cancelNavigation() { if (pending?.kind === "keyboard") invalidate(); }
  // travel: the scroll answers keyboard travel, and its scroll event reports
  // travelScroll with the bounds it reached. A later programmatic scroll before
  // that event keeps the mark; the page rechecks the bounds it reports.
  function setScrollTop(value, reconcile = true, travel = false) {
    pendingFollowTop = null;
    const previous = viewport.scrollTop;
    viewport.scrollTop = value;
    if (reconcile) resetTravel();
    if (viewport.scrollTop !== previous) {
      expectedScroll = {reconcile, travel: travel || expectedScroll?.travel === true, scrollTop: viewport.scrollTop};
    }
  }
  function boundedFollowTop(value, visibleHeight) {
    if (visibleHeight > 0 && (end - offset) * rowHeight >= visibleHeight) {
      return Math.max(offset * rowHeight, Math.min(value, end * rowHeight - visibleHeight));
    }
    return value;
  }
  // A Follow tick writes nothing during the user's gesture, so it cannot snap
  // back; the gesture notes only that it skipped one (see endGesture). An
  // explicit write, such as Go to current or a move reveal, writes at once and
  // leaves the gesture as it is.
  function setFollowScrollTop(value, explicit = false) {
    if (!explicit && userGesture()) {
      gesture.skippedFollow = true;
      return;
    }
    setScrollTop(boundedFollowTop(value, measuredHeight > 0 ? measuredHeight : height()));
    pendingFollowTop = value;
    schedule();
  }
  function revealRow(index, travel = false) {
    if (height() <= 0) return;
    const top = index * rowHeight;
    if (top < viewport.scrollTop) setScrollTop(top, true, travel);
    else if (top + rowHeight > viewport.scrollTop + height()) setScrollTop(Math.max(0, top + rowHeight - height()), true, travel);
  }
  // The user's gesture is one record, from a wheel, touch, pointer press or
  // scrolling key until at least GESTURE_QUIET_FRAMES animation frames and
  // GESTURE_QUIET_MS pass with no scroll the table did not write and nothing
  // held. While it is live, every such scroll is the user's. A key counts only
  // if the browser may scroll for it: the record keeps the key's event and
  // reads it once dispatch is over, so a key the table prevented adds nothing,
  // whichever listener ran first, and a record with nothing else ends.
  function beginGesture(kind, key = null) {
    pendingFollowTop = null;
    gesture ??= {input: false, keyUser: false, key: null, holds: new Set(), scrolled: false,
      quiet: 0, since: null, skippedFollow: false};
    if (key === null) {
      cancelNavigation();
      gesture.input = true;
    } else {
      gesture.keyUser ||= gesture.key !== null && !gesture.key.defaultPrevented;
      gesture.key = key;
    }
    if (kind in GESTURE_RELEASES) hold(kind);
    gesture.since = null;
    if (gesture.holds.size === 0) requestGestureFrame();
  }
  function gestureIsUser() {
    return gesture.input || gesture.keyUser || (gesture.key !== null && !gesture.key.defaultPrevented);
  }
  function userGesture() {
    if (gesture !== null && !gestureIsUser()) endGesture();
    return gesture !== null;
  }
  // A gesture that skipped a Follow tick tells the page when it ends, after the
  // current task so it never re-enters a render; the page, which owns Follow,
  // writes its current target if Follow is still on.
  function endGesture() {
    if (gesture === null) return;
    for (const kind of [...gesture.holds]) release(kind, false);
    const {skippedFollow} = gesture;
    gesture = null;
    if (skippedFollow) queueMicrotask(() => { if (!disposed) callbacks.gestureEnded?.(); });
  }
  // A press or touch is held until the document sees its release. A window
  // blur releases every hold, as a release outside the window can go unseen.
  const releaseListeners = {pointer: () => release("pointer"), touch: () => release("touch")};
  function hold(kind) {
    if (gesture.holds.has(kind)) return;
    if (gesture.holds.size === 0) view.addEventListener("blur", releaseHolds);
    gesture.holds.add(kind);
    for (const name of GESTURE_RELEASES[kind]) {
      document.addEventListener(name, releaseListeners[kind], {capture: true, passive: true});
    }
  }
  function release(kind, resume = true) {
    if (gesture?.holds.delete(kind) !== true) return;
    for (const name of GESTURE_RELEASES[kind]) document.removeEventListener(name, releaseListeners[kind], {capture: true});
    if (gesture.holds.size > 0) return;
    view.removeEventListener("blur", releaseHolds);
    gesture.since = null;
    if (resume) requestGestureFrame();
  }
  function releaseHolds() { for (const kind of [...(gesture?.holds ?? [])]) release(kind); }
  function requestGestureFrame() {
    if (gestureFramePending) return;
    gestureFramePending = true;
    view.requestAnimationFrame((time) => {
      gestureFramePending = false;
      if (disposed || gesture === null || gesture.holds.size > 0 || !userGesture()) return;
      if (gesture.scrolled || gesture.since === null) {
        gesture.scrolled = false;
        gesture.quiet = 0;
        gesture.since = time;
      } else gesture.quiet += 1;
      // A frame without a timestamp counts frames only.
      if (gesture.quiet >= GESTURE_QUIET_FRAMES && !(time - gesture.since < GESTURE_QUIET_MS)) endGesture();
      else requestGestureFrame();
    });
  }
  function onPointerDown() { beginGesture("pointer"); }
  function onTouchStart() { beginGesture("touch"); }
  function onWheel() { beginGesture("wheel"); }
  // A scroll that brings newly focused content into view is the focus's: focus
  // ends a key's part of the gesture, as the key may have moved it, and the
  // whole gesture during a held press, whose own focus it is. A wheel, touch
  // or released press goes on through a page's focus restore.
  function onFocusIn() {
    if (gesture?.holds.has("pointer")) endGesture();
    if (gesture === null) return;
    gesture.key = null;
    gesture.keyUser = false;
    userGesture();
  }
  function onKeyDown(event) {
    if (["ArrowUp", "ArrowDown", "PageUp", "PageDown", "Home", "End", " "].includes(event.key)) {
      beginGesture("key", event);
    }
  }
  // A click inside the list's content, such as on a row of the focused list,
  // follows a pointer that scrolled nothing: it ends the gesture. A click on
  // the viewport itself, as on its scroll bar, keeps it.
  function onClick(event) { if (event.target !== viewport) endGesture(); }
  function onScroll() {
    if (expectedScroll !== null && viewport.scrollTop === expectedScroll.scrollTop) {
      const {reconcile, travel} = expectedScroll;
      expectedScroll = null;
      observedTop = viewport.scrollTop;
      if (travel) callbacks.travelScroll?.(...bounds());
      if (!reconcile) return;
    } else {
      pendingFollowTop = null;
      expectedScroll = null;
      const travel = Math.sign(viewport.scrollTop - observedTop);
      if (travel !== 0) direction = travel;
      observedTop = viewport.scrollTop;
      cancelNavigation();
      if (userGesture()) {
        gesture.scrolled = true;
        callbacks.manualScroll?.(...bounds());
      }
    }
    schedule();
  }
  function schedule() {
    if (disposed || framePending) return;
    framePending = true;
    view.requestAnimationFrame(() => {
      framePending = false;
      if (!disposed) reconcileViewport();
    });
  }
  function reconcileViewport() {
    const visibleHeight = height();
    if (visibleHeight <= 0 || total <= 0) {
      pendingFollowTop = null;
      resetTravel();
      settled = null;
      if (pending?.kind === "scroll") invalidate();
      return;
    }
    // Layout can change between Follow's cached measurement and this frame.
    if (pendingFollowTop !== null) setScrollTop(boundedFollowTop(pendingFollowTop, visibleHeight));
    if (settled?.scrollTop === viewport.scrollTop && settled.clientHeight === height()) return;
    settled = null;
    if (pending?.kind === "external") { callbacks.viewportChanged?.(); return; }
    if (pending?.kind === "keyboard") return;
    const [first, last] = bounds();
    const covered = first >= offset && last < end;
    const travel = direction || (first < offset ? -1 : 1);
    const start = Math.min(total - 1, Math.max(0,
      travel < 0 ? last + 1 + 32 - 256 : first - 32));
    const advancing = travel < 0 ? start < offset : start > offset;
    const nearEdge = direction !== 0 && (travel < 0
      ? offset > 0 && first - offset <= 64 : end < total && end - last - 1 <= 64);
    callbacks.viewportChanged?.();
    if (covered && (!nearEdge || !advancing)) {
      if (pending?.kind === "scroll") invalidate();
      return;
    }
    if (start === offset && (end - offset >= 256 || end >= total)) return;
    requestWindow(first < offset ? first : last, "scroll", start);
  }
  viewport.addEventListener("scroll", onScroll, {passive: true});
  viewport.addEventListener("pointerdown", onPointerDown);
  viewport.addEventListener("wheel", onWheel, {passive: true});
  viewport.addEventListener("touchstart", onTouchStart, {passive: true});
  viewport.addEventListener("keydown", onKeyDown);
  viewport.addEventListener("focusin", onFocusIn);
  viewport.addEventListener("click", onClick);
  const resizeObserver = new document.defaultView.ResizeObserver(() => {
    height();
    schedule();
    callbacks.resized?.();
  });
  resizeObserver.observe(viewport);
  function dispose() {
    if (disposed) return;
    disposed = true;
    pendingFollowTop = null;
    endGesture();
    invalidate();
    resizeObserver.disconnect();
    viewport.removeEventListener("scroll", onScroll);
    viewport.removeEventListener("pointerdown", onPointerDown);
    viewport.removeEventListener("wheel", onWheel);
    viewport.removeEventListener("touchstart", onTouchStart);
    viewport.removeEventListener("keydown", onKeyDown);
    viewport.removeEventListener("focusin", onFocusIn);
    viewport.removeEventListener("click", onClick);
  }
  return Object.freeze({beginWindowRequest, finishWindowRequest, acceptsWindow, setWindow,
    commitWindow, requestKeyboard, invalidateInternalRequest, cancelNavigation,
    revealRow, setScrollTop, setFollowScrollTop, resetTravel, reset, bounds, schedule, dispose,
    get total() { return total; },
    get keyboardIndex() { return pending?.kind === "keyboard" ? pending.index : null; }});
}
