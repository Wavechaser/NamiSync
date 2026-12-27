import { renderText } from "./render.js";

const SIDES = {item:"", source:"Source", target:"Target", previous:"Previous target", new:"New target", a:"A", b:"B"};
const UNAVAILABLE = {
  missing:"Item missing", offline:"Drive not connected", unknown:"Location unavailable", changed:"Row changed",
};
let pathActions = null;
let popup;

export function reconcilePathMenu() {
  popup?.reconcile();
}

export function installPathMenus(document, request) {
  const notice = document.createElement("div");
  notice.className = "nami-path-notice";
  notice.setAttribute("role", "status");
  notice.hidden = true;
  document.body.append(notice);
  let timer;
  pathActions = {request, async run(row, action, side) {
    const result = await request(row, action, side);
    if (result === "done" && action !== "copy") return;
    renderText(notice, result === "done" ? "Path copied" : UNAVAILABLE[result] ?? "Windows couldn’t complete the action.");
    notice.hidden = false;
    clearTimeout(timer);
    timer = setTimeout(() => { notice.hidden = true; }, 3500);
  }};

  // Flat lists can replace a row in place. Bind each gesture to the ids
  // currently displayed, including both members of a queued pair.
  function context(event) {
    if (event.type === "keydown" && event.key !== "ContextMenu" && !(event.shiftKey && event.key === "F10")) return;
    const anchor = event.target.closest?.("[data-shell-id], [data-shell-source]");
    if (!anchor || event.defaultPrevented || event.target.closest("input, textarea")) return;
    const {shellId:key, shellSource:source, shellTarget:target} = anchor.dataset;
    const current = () => anchor.isConnected && anchor.getClientRects().length > 0
      && anchor.dataset.shellId === key && anchor.dataset.shellSource === source && anchor.dataset.shellTarget === target;
    // A poll can disable the primary button while the menu has focus.
    const targetFocus = {
      focus: options => (anchor.querySelector("button:not(:disabled)") ?? anchor).focus(options),
    };
    popup?.remove();
    popup = createRowMenu(anchor.closest(".nami-setup__location") ?? document.body);
    popup.open(event, anchor, targetFocus, [], current, key ? {key} : {source, target});
  }
  document.addEventListener("contextmenu", context);
  document.addEventListener("keydown", context);
}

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
    // Leave room for pending groups without shifting the menu under a
    // pointer or a held Menu key. Longer menus scroll within the panel.
    const space = current.place.space ?? bounds;
    const start = Math.max(left, Math.min(x, right - space.width));
    const block = Math.max(top, Math.min(y, bottom - space.height));
    menu.style.setProperty("left", `${start}px`);
    menu.style.setProperty("top", `${block}px`);
    if (current.place.space) {
      menu.style.setProperty("max-inline-size", `${right - start}px`);
      menu.style.setProperty("max-block-size", `${bottom - block}px`);
    }
  }

  function open(event, anchor, returnFocus, actions, isCurrent, row = null) {
    close();
    event.preventDefault();
    event.stopPropagation();
    if (!isCurrent() || (!actions.length && !(row && pathActions))) return;
    const context = { returnFocus, isCurrent };
    current = context;
    menu.replaceChildren();
    function button(action) {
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
      return item;
    }
    for (const action of actions) menu.append(button(action));
    menu.hidden = false;
    if (trigger !== null) trigger.ariaExpanded = "true";
    const rect = anchor.getBoundingClientRect();
    // A pointer-opened menu keeps its point as an offset from the anchor, so
    // it tracks the anchor as a keyboard-opened one does.
    const keyboard = event.type === "keydown" || trigger !== null;
    context.place = {anchor, offset: keyboard ? null : [event.clientX - rect.left, event.clientY - rect.top]};
    if (!actions.length) {
      menu.tabIndex = -1;
      renderText(menu, "Getting path actions…");
    }
    if (row && pathActions) {
      const bounds = menu.getBoundingClientRect();
      const unit = parseFloat(view.getComputedStyle(document.documentElement).fontSize);
      const paired = row.view === "plan" || row.view === "comparison" || row.source;
      context.place.space = {
        width: Math.max(bounds.width, 15 * unit),
        height: bounds.height + (paired ? 18 : 9) * unit,
      };
    }
    place(rect);
    document.addEventListener("pointerdown", outside);
    document.addEventListener("wheel", wheeled, {capture: true, passive: true});
    document.addEventListener("scroll", scrolled, true);
    document.addEventListener("visibilitychange", foreground);
    view.addEventListener("blur", dismiss);
    view.addEventListener("resize", dismiss);
    (actions.length ? menu.children[0] : menu).focus();
    if (row && pathActions) void showPaths();

    async function showPaths() {
      const live = () => current === context && isCurrent() && anchor.isConnected;
      const sides = await pathActions.request(row, "list");
      if (!live()) return;
      if (!actions.length) menu.replaceChildren();
      if (!sides.length && !actions.length) renderText(menu, "Path unavailable");
      for (const side of sides) {
        const group = document.createElement("div");
        group.className = "nami-path-group";
        group.setAttribute("role", "group");
        if (SIDES[side]) {
          group.ariaLabel = SIDES[side];
          const heading = document.createElement("strong");
          renderText(heading, SIDES[side]);
          group.append(heading);
        }
        function option(id, label) {
          return button({id:"path-" + id, label, run:() => pathActions.run(row, id, side)});
        }
        const hint = document.createElement("span");
        renderText(hint, "Checking location…");
        group.append(option("copy", "Copy path"), hint);
        menu.append(group);
        void pathActions.request(row, "check", side).then(state => {
          if (!live()) return;
          if (state === "present") {
            hint.replaceWith(option("explore", "Open in Explorer"), option("properties", "Properties"));
          } else if (state === "parent") {
            renderText(hint, UNAVAILABLE.missing);
            group.append(option("parent", "Open containing folder"));
          } else renderText(hint, UNAVAILABLE[state]);
        });
      }
      if (!actions.length) menu.querySelector("button")?.focus();
    }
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
      const items = rowButtons();
      if (!items.length) return;
      const index = items.indexOf(document.activeElement);
      const next = event.key === "Home" ? 0 : event.key === "End" ? items.length - 1
        : (index + (event.key === "ArrowDown" ? 1 : -1) + items.length) % items.length;
      items[next].focus();
    }
  });
  function rowButtons() {
    return pathActions ? [...menu.querySelectorAll("button")] : [...menu.children];
  }
  return Object.freeze({ open, close, reconcile, dispose: close, remove() { close(); menu.remove(); } });
}
