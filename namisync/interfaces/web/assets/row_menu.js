import { renderText } from "./render.js";

export function createRowMenu(owner, {trigger = null, label = "Item actions"} = {}) {
  const document = owner.ownerDocument;
  const view = document.defaultView;
  const menu = document.createElement("div");
  menu.className = "nami-menu nami-row-menu";
  menu.setAttribute("role", "menu");
  menu.ariaLabel = label;
  menu.hidden = true;
  owner.append(menu);
  let current = null;
  if (trigger !== null) {
    trigger.ariaHasPopup = "menu";
    trigger.ariaExpanded = "false";
  }

  function close(restore = false) {
    const previous = current;
    current = null;
    menu.hidden = true;
    if (trigger !== null) trigger.ariaExpanded = "false";
    document.removeEventListener("pointerdown", outside);
    document.removeEventListener("wheel", wheeled, true);
    document.removeEventListener("scroll", scrolled, true);
    document.removeEventListener("visibilitychange", foreground);
    view.removeEventListener("blur", dismiss);
    view.removeEventListener("resize", dismiss);
    if (restore && previous?.isCurrent()) previous.returnFocus.focus();
  }
  function dismiss() { close(); }
  function outside(event) { if (!menu.contains(event.target) && !trigger?.contains(event.target)) close(); }
  // A scroll is the user's only by its input: a wheel outside the menu closes
  // it, and a scroll bar, touch or middle click already closes it through
  // pointerdown. Any other scroll, such as Follow's, keeps it open on its anchor.
  function wheeled(event) {
    if (current === null || menu.contains(event.target)) return;
    const { returnFocus } = current;
    const held = menu.contains(document.activeElement);
    close();
    if (held) returnFocus.focus({preventScroll: true});
  }
  function scrolled(event) {
    if (current === null || menu.contains(event.target)) return;
    reconcile();
    if (current !== null) place();
  }
  function foreground() { if (document.hidden) close(); }
  // A menu whose row no longer holds, or whose anchor the page has replaced or
  // removed, closes; focus it held returns to its owner.
  function reconcile() {
    if (current === null || (current.isCurrent() && current.place.anchor.isConnected !== false)) return;
    const { returnFocus } = current;
    const held = menu.contains(document.activeElement);
    close();
    if (held) returnFocus.focus();
  }

  // Places the open menu against its anchor, inside the work panel and the
  // window: below a keyboard-opened anchor, at a pointer's point. While the
  // anchor is out of view the clamp pins the menu at the panel's edge.
  function place(opened = null) {
    const { anchor, offset } = current.place;
    const rect = opened ?? anchor.getBoundingClientRect();
    const boundary = owner.closest(".nami-work-panel")?.getBoundingClientRect();
    const left = Math.max(8, boundary?.left ?? 8);
    const top = Math.max(8, boundary?.top ?? 8);
    const right = Math.min(view.innerWidth - 8, boundary?.right ?? view.innerWidth - 8);
    const bottom = Math.min(view.innerHeight - 8, boundary?.bottom ?? view.innerHeight - 8);
    menu.style.setProperty("max-inline-size", `${right - left}px`);
    menu.style.setProperty("max-block-size", `${bottom - top}px`);
    if (trigger !== null) menu.style.setProperty("inline-size", `${rect.width}px`);
    const bounds = menu.getBoundingClientRect();
    const x = offset === null ? rect.left : rect.left + offset[0];
    const y = offset === null ? rect.bottom : rect.top + offset[1];
    menu.style.setProperty("left", `${Math.max(left, Math.min(x, right - bounds.width))}px`);
    menu.style.setProperty("top", `${Math.max(top, Math.min(y, bottom - bounds.height))}px`);
  }

  function open(event, anchor, returnFocus, actions, isCurrent) {
    close();
    event.preventDefault();
    event.stopPropagation();
    if (!isCurrent() || actions.length === 0) return;
    const context = { returnFocus, isCurrent };
    current = context;
    menu.replaceChildren();
    for (const action of actions) {
      const item = document.createElement("button");
      item.type = "button";
      item.className = "nami-menu__item";
      item.setAttribute("role", "menuitem");
      item.tabIndex = -1;
      item.dataset.action = action.id;
      renderText(item, action.label);
      item.addEventListener("click", () => {
        if (current !== context || !isCurrent()) { reconcile(); return; }
        close(true);
        action.run();
      });
      menu.append(item);
    }
    menu.hidden = false;
    if (trigger !== null) trigger.ariaExpanded = "true";
    const rect = anchor.getBoundingClientRect();
    // A pointer-opened menu keeps its point as an offset from the anchor, so
    // it tracks the anchor as a keyboard-opened one does.
    const keyboard = event.type === "keydown" || trigger !== null;
    context.place = {anchor, offset: keyboard ? null : [event.clientX - rect.left, event.clientY - rect.top]};
    place(rect);
    document.addEventListener("pointerdown", outside);
    document.addEventListener("wheel", wheeled, {capture: true, passive: true});
    document.addEventListener("scroll", scrolled, true);
    document.addEventListener("visibilitychange", foreground);
    view.addEventListener("blur", dismiss);
    view.addEventListener("resize", dismiss);
    menu.children[0].focus();
  }
  menu.addEventListener("focusout", (event) => {
    if (!menu.contains(event.relatedTarget) && (trigger === null || event.relatedTarget !== trigger)) close();
  });
  menu.addEventListener("contextmenu", (event) => {
    event.preventDefault();
    event.stopPropagation();
  });
  menu.addEventListener("keydown", (event) => {
    event.stopPropagation();
    if (event.key === "Escape") {
      event.preventDefault();
      close(true);
    } else if (event.key === "Tab") {
      close(true);
    } else if (["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) {
      event.preventDefault();
      const items = [...menu.children];
      const index = items.indexOf(document.activeElement);
      const next = event.key === "Home" ? 0 : event.key === "End" ? items.length - 1
        : (index + (event.key === "ArrowDown" ? 1 : -1) + items.length) % items.length;
      items[next].focus();
    }
  });
  return Object.freeze({ open, close, reconcile, dispose: close });
}
