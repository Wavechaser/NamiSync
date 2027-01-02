"""Drive the installed Storage table through folder travel and a new scan."""

import json

from _page_journey import run_page_steps


_STEPS = (
    ("default_size", "return {resize:[1280, 800], owner_scale:true};", None),
    ("select", """
      const inventory = '[data-action="pane-inventory"]';
      await until(() => find(inventory)?.checkVisibility());
      find(inventory).focus();
      return {key:"ArrowDown"};
    """, None),
    ("studio", "return await scan(paths.studio);", None),
    ("icicle", """
      await until(() => rows().length === 7 && control("Hide chart"));
      await settleSplit();
      const chart = find(".nami-icicle");
      const path = find(".nami-storage .nami-comparison__crumbs");
      const parts = [...path.querySelectorAll("button")];
      const endVisible = path.scrollHeight > path.clientHeight &&
        parts.at(-1).getBoundingClientRect().bottom <= path.getBoundingClientRect().bottom + 1;
      const top = find(".nami-storage .nami-plan-review__plan");
      const buttons = ["Browse", "Compare", "Hide chart", "Rescan"].map(name => control(name).getBoundingClientRect());
      const row = rows().find(row => row.textContent.includes("Photos"));
      row.dispatchEvent(new PointerEvent("pointerenter"));
      const linked = chart.querySelector(".on-path")?.textContent.includes("Photos");
      row.dispatchEvent(new PointerEvent("pointerleave"));
      const small = [...chart.querySelectorAll("g")].find(g => g.textContent.includes("Exports"));
      const compact = !small.querySelector("span").checkVisibility() && small.querySelector("title").textContent.includes("24.00 KiB");
      const labels = [...day().querySelectorAll("span")].map(el => el.checkVisibility());
      const name = day().querySelector("span");
      const box = day().querySelector("rect").getBoundingClientRect();
      const wrapped = name.clientHeight === 2 * parseFloat(getComputedStyle(name).lineHeight)
        && name.getBoundingClientRect().top > box.top && name.nextElementSibling.getBoundingClientRect().bottom < box.bottom;
      const gap = chart.getBoundingClientRect().top - find(".nami-storage .nami-plan-review__plan").getBoundingClientRect().bottom;
      const root = chart.querySelector("g");
      const fill = g => getComputedStyle(g.querySelector("rect")).fill;
      const opacity = g => Number(getComputedStyle(g.querySelector("rect")).fillOpacity);
      const levels = [root, ...[1,2,3,4].map(n => chart.querySelector('g[data-distance="' + n + '"]'))];
      const inks = (accent, background) => {
        chart.style.setProperty("--color-accent-fill", accent);
        chart.style.setProperty("--color-card-background-solid", background);
        const values = levels.map(g => getComputedStyle(g.querySelector("span")).color);
        chart.style.removeProperty("--color-accent-fill");
        chart.style.removeProperty("--color-card-background-solid");
        return values;
      };
      return {linked, compact, labels, wrapped, gap, root:root.textContent, opacity:opacity(day()),
        path:parts.map(b => b.textContent), disabled:parts.map(b => b.disabled), endVisible,
        wraps:path.scrollWidth <= path.clientWidth && parts.at(-1).offsetTop > parts[0].offsetTop,
        toolbar:!top.textContent.includes("Studio") && buttons.every((b,i) => b.top === buttons[0].top && (!i || b.left > buttons[i-1].right)),
        clear:getComputedStyle(chart.querySelector("svg")).backgroundColor === "rgba(0, 0, 0, 0)",
        stepped:levels.map(opacity), contrast:CSS.supports("color", "contrast-color(currentColor)"),
        fallback:getComputedStyle(name).backgroundColor === fill(day()),
        light:inks("#0067C0", "#FFFFFF"), dark:inks("#4CC2FF", "#292929"),
        wider:chart.clientWidth > chart.parentElement.clientWidth * 0.4,
        accent:fill(root) === fill(day()) && fill(day()) !== fill(chart.querySelector('[data-kind="other"]'))};
    """, "storage-chart"),
    ("chart", """
      const chart = find(".nami-icicle");
      const leaf = day();
      const style = getComputedStyle(leaf.querySelector("rect"));
      const before = [style.stroke, style.strokeWidth];
      leaf.dispatchEvent(new PointerEvent("pointerenter"));
      await until(() => Number(style.fillOpacity) === 1);
      const rect = chart.getBoundingClientRect();
      const table = find(".nami-storage .nami-plan-review__table-card").getBoundingClientRect();
      return {fits:rect.width > 0 && rect.right < table.left && table.right <= innerWidth && rect.bottom <= innerHeight,
        hidden:chart.querySelector("svg").ariaHidden, path:chart.querySelectorAll(".on-path").length,
        preview:find(".nami-storage__preview").textContent,
        muted:Number(getComputedStyle(chart.querySelector("[data-node-id]:not(.on-path) rect")).fillOpacity),
        opacity:Number(style.fillOpacity), sameEdge:style.stroke === before[0] && style.strokeWidth === before[1],
        depths:new Set([...chart.querySelectorAll("g")].map(el => el.dataset.depth)).size,
        match:find(".nami-storage__match")?.textContent};
    """, "storage-hover"),
    ("drive", """
      const {createStorageChart} = await import("./storage_chart.js");
      const sample = createStorageChart(document.createElement("div"), null, document.createElement("span"));
      sample.render({crumbs:[], chart:[], volume:true, size:"80", logical:"60",
        scanned:"70", used:"100", capacity:"200"}, null, "C:", {});
      const original = find(".nami-icicle");
      original.replaceWith(sample.card);
      const [gap, free] = sample.card.querySelectorAll("button");
      const plot = sample.card.querySelector("svg");
      const heights = () => [plot, gap, free].map(b => b.getBoundingClientRect().height);
      const expanded = heights();
      gap.click();
      const folded = heights();
      const fit = [gap, free].every(b => b.ariaExpanded === "false" && b.querySelector(".nami-icon--arrow-expand-all")
        && b.children[0].getBoundingClientRect().top > b.getBoundingClientRect().top
        && b.children[1].getBoundingClientRect().bottom < b.getBoundingClientRect().bottom);
      free.click();
      const restored = heights();
      sample.card.replaceWith(original);
      return {expanded, folded, restored, fit};
    """, None),
    ("block", """
      const box = day().querySelector("rect").getBoundingClientRect();
      return {click:{x:box.x + box.width / 2, y:box.y + box.height / 2}};
    """, None),
    ("deep", """
      await until(() => rows().length === 1 && !control("Rescan").disabled);
      find(".nami-icicle .is-current").dispatchEvent(new PointerEvent("pointerenter"));
      await until(() => Number(getComputedStyle(find('.nami-icicle [data-kind="root"] rect')).fillOpacity) === 1);
      return {path:find(".nami-storage .nami-comparison__crumbs").textContent, first:text()[0],
        root:find('.nami-icicle [data-kind="root"] span').textContent,
        depth:find(".nami-icicle .is-current").dataset.depth};
    """, None),
    ("root", 'return press("Back");', None),
    ("inspect", """
      await until(() => rows().length === 7 && control("View .synctrash")?.disabled === false);
      return press("View .synctrash");
    """, None),
    ("trash", """
      await until(() => rows().length === 1 && !control("Rescan").disabled);
      const links = [...document.querySelectorAll(".nami-icicle__sibling")];
      return {path:find(".nami-storage .nami-comparison__crumbs").textContent,
        links:links.map(link => link.textContent),
        fit:links.at(-1).getBoundingClientRect().bottom <= find(".nami-icicle").getBoundingClientRect().bottom,
        ancestor:find('.nami-icicle [data-kind="ancestor"] span').textContent,
        current:find(".nami-icicle .is-current span").textContent};
    """, None),
    ("sibling", """
      find(".nami-icicle__sibling").focus();
      return {key:"Enter"};
    """, None),
    ("projects", """
      await until(() => text().some(t => t.includes("Film")));
      return {current:find(".nami-icicle .is-current span").textContent};
    """, None),
    ("browse", 'return press("Browse");', None),
    ("scan", "return await scan(paths.root);", None),
    ("default", """
      await until(() => rows().length === 2);
      return layout();
    """, "storage-default"),
    ("toggle", 'return press("Hide chart");', None),
    ("full", """
      await until(() => control("Show chart"));
      await settleSplit();
      return layout();
    """, None),
    ("show", 'return press("Show chart");', None),
    ("focus", """
      find('.nami-storage [role="tree"]').focus();
      return {key:"Home"};
    """, None),
    ("keyboard", """
      return {path:find(".nami-icicle .on-path")?.textContent};
    """, None),
    ("open", 'return {key:"Enter"};', None),
    ("folder", """
      await until(() => rows()[0]?.textContent.includes("inside.bin"));
      return {rows:text(), path:find(".nami-storage .nami-comparison__crumbs").textContent};
    """, None),
    ("back", 'return press("Back");', None),
    ("forward", """
      await until(() => rows().length === 2);
      return press("Forward");
    """, None),
    ("home", """
      await until(() => rows()[0]?.textContent.includes("inside.bin"));
      return press("Browse");
    """, None),
    ("return", """
      await until(field);
      return press("Back to storage");
    """, None),
    ("restore", """
      await until(() => rows()[0]?.textContent.includes("inside.bin"));
      return press("Back");
    """, None),
    ("minimum_size", "return {resize:[1024, 640], owner_scale:true};", None),
    ("contrast", "return {forced_colors:true};", None),
    ("minimum", """
      const forced = matchMedia("(forced-colors: active)");
      await until(() => forced.matches && rows().length === 2);
      const size = find('.nami-storage [data-sort-column="size"]');
      size.focus();
      await settleSplit();
      return {...layout(), forced:forced.matches, collapsed:!find(".nami-icicle").getBoundingClientRect().width || getComputedStyle(find(".nami-icicle")).visibility === "hidden",
        focus:document.activeElement === size && getComputedStyle(size).outlineStyle !== "none"};
    """, "storage-minimum"),
    ("expand", 'return press("Show chart");', None),
    ("forced_chart", """
      await settleSplit();
      const rect = await until(() => find(".nami-icicle rect")?.checkVisibility() && find(".nami-icicle rect"));
      const style = getComputedStyle(rect);
      const other = getComputedStyle(find('.nami-icicle [data-kind="other"] rect'));
      const folder = find(".nami-icicle [data-node-id]");
      folder.dispatchEvent(new PointerEvent("pointerenter"));
      const focus = getComputedStyle(folder.querySelector("rect"));
      const labels = [...find(".nami-icicle .is-current").querySelectorAll("span")];
      return {outlined:style.stroke !== "none" && style.stroke !== style.fill,
        readable:labels.length === 2 && labels.every(label => {
          const ink = getComputedStyle(label);
          return label.checkVisibility() && ink.backgroundColor === style.fill && ink.color !== style.fill;
        }),
        opaque:Number(focus.fillOpacity) === 1 && Number(style.fillOpacity) === 1
          && getComputedStyle(folder.querySelector("span")).backgroundColor === "rgba(0, 0, 0, 0)",
        neutral:other.fill !== style.fill && other.stroke !== other.fill,
        contrast:focus.stroke !== focus.fill && parseFloat(focus.strokeWidth) > parseFloat(style.strokeWidth)};
    """, "storage-forced"),
    ("sort", """
      find('.nami-storage [data-sort-column="size"]').focus();
      return {key:"Enter"};
    """, None),
    ("sorted", """
      await until(() => rows()[0]?.textContent.includes("direct.bin"));
      return {rows:text()};
    """, None),
    ("narrow", """
      const list = find(".nami-storage .nami-plan-review__list");
      const before = layout().widths;
      const handle = find('.nami-storage [data-column="filename"]');
      handle.dispatchEvent(new KeyboardEvent("keydown", {key:"ArrowRight", bubbles:true}));
      list.scrollLeft = list.scrollWidth;
      const contents = find('.nami-storage [data-sort-column="contents"]');
      const rect = contents.getBoundingClientRect();
      return {...layout(), before, scroll:list.scrollLeft,
        reachable:contents.contains(document.elementFromPoint(rect.x + rect.width / 2, rect.y + rect.height / 2))};
    """, "storage-scrolled"),
    ("sort_contents", 'return press("Contents");', None),
    ("double_click", """
      await until(() => rows()[0]?.textContent.includes("nested"));
      find(".nami-storage .nami-plan-review__list").scrollLeft = 0;
      const folder = find('.nami-storage .nami-tree-row[data-folder="true"]');
      const rect = folder.firstElementChild.getBoundingClientRect();
      const x = rect.left + rect.width / 2, y = rect.top + rect.height / 2;
      if (!folder.contains(document.elementFromPoint(x, y))) throw new Error("Folder is obscured");
      return {double:{x,y}};
    """, None),
    ("compare_folder", """
      await until(() => rows()[0]?.textContent.includes("inside.bin"));
      return press("Compare");
    """, None),
    ("draft", """
      await until(field);
      return {a:find("#setup-a-path").value};
    """, None),
    ("replace", "return await scan(paths.other);", None),
    ("replacement", """
      await until(() => text().some(t => t.includes("new.bin")));
      const cell = rows()[0].querySelector(".nami-file-row__name");
      const hint = cell.querySelector(".nami-field__hint");
      const right = cell.getBoundingClientRect().right - parseFloat(getComputedStyle(cell).paddingRight);
      const header = find('.nami-storage [data-sort-column="filename"] span');
      return {rows:text(), notice:find(".nami-storage .nami-plan-review__plan .nami-plan-review__status").innerText,
        aligned:Math.abs(right - hint.getBoundingClientRect().right) < 1 && hint.scrollWidth <= hint.clientWidth
          && Math.abs(header.getBoundingClientRect().left - cell.firstElementChild.getBoundingClientRect().left) < 1,
        tooltip:cell.title,
        cards:[...document.querySelectorAll(".nami-task-card__title")].map(el => el.textContent)};
    """, None),
    ("first_back", 'return {disabled:control("Back").disabled};', None),
    ("go_home", 'return press("Browse");', None),
    ("setup", """
      const input = await until(field);
      return {path:input.value, a:find("#setup-a-path").value};
    """, None),
    ("wide", "return await scan(paths.wide);", None),
    ("window_match", """
      await until(() => rows()[0]?.textContent.includes("empty-"));
      if (control("Show chart")) control("Show chart").click();
      const leaf = find(".nami-icicle g[data-node-id]");
      leaf.dispatchEvent(new PointerEvent("pointerenter"));
      const list = find(".nami-storage .nami-plan-review__list");
      const offscreen = !find(".nami-storage__match") && !text().some(t => t.includes("Zebra"));
      list.scrollTop = list.scrollHeight;
      const match = (await until(() => find(".nami-storage__match"))).textContent;
      list.scrollTop = 0;
      await until(() => !text().some(t => t.includes("Zebra")));
      return {offscreen, match, away:!find(".nami-storage__match")};
    """, None),
    ("offscreen", """
      await settleSplit();
      const box = find(".nami-icicle g[data-node-id] rect").getBoundingClientRect();
      return {click:{x:box.x + box.width / 2, y:box.y + box.height / 2}};
    """, None),
    ("last", """
      await until(() => rows().length === 1);
      return {row:text()[0], highlighted:Boolean(find(".nami-storage__match"))};
    """, None),
)


def step_script(body: str, paths: dict[str, object]) -> str:
    return """(async () => {
    const paths = """ + json.dumps(paths) + """;
    const find = selector => document.querySelector(selector);
    const field = () => find('.nami-browse [data-purpose="storage"] input');
    const rows = () => [...document.querySelectorAll(".nami-storage .nami-tree-row")];
    const day = () => [...document.querySelectorAll(".nami-icicle g")].find(g => g.textContent.includes("Day 01"));
    const text = () => rows().map(row => row.textContent);
    async function settleSplit() {
      const content = find(".nami-storage .nami-plan-review__content");
      await Promise.all(content.getAnimations().map(a => a.finished));
      await new Promise(requestAnimationFrame);
    }
    const control = name => [...document.querySelectorAll(".nami-browse button, .nami-storage button")]
      .find(b => (b.ariaLabel === name || b.textContent === name) && b.checkVisibility() && !b.closest(".nami-volumes"));
    async function until(check) {
      for (let i = 0; i < 400; ++i) {
        const value = check();
        if (value) return value;
        await new Promise(resolve => setTimeout(resolve, 25));
      }
      throw new Error("Timed out");
    }
    function press(name) {
      const button = control(name);
      if (!button || button.disabled) throw new Error(name + " unavailable");
      button.focus();
      return {key:"Enter"};
    }
    async function scan(path) {
      const input = await until(field);
      input.value = path;
      input.dispatchEvent(new Event("input"));
      return press("Scan");
    }
    function layout() {
      const panel = find(".nami-work-panel");
      const rect = control("Rescan").getBoundingClientRect();
      const folder = find('.nami-storage .nami-tree-row[data-folder="true"]');
      const size = folder.querySelector(".nami-storage__size");
      const list = find(".nami-storage .nami-plan-review__list");
      const bottom = list.getBoundingClientRect().bottom;
      const headers = [...list.querySelectorAll(".nami-file-list__header-cell")];
      const widths = [...folder.children].map(cell => cell.clientWidth);
      return {rows:text(), totals:find(".nami-storage__totals").textContent,
        disclosure:find(".nami-storage").innerText.includes("Listing sizes can lag"),
        columns:headers.map(cell => cell.textContent), widths, available:list.clientWidth,
        aligned:headers.every((header, i) => {
          const {x, width} = header.getBoundingClientRect();
          return width > 0 && rows().every(row => {
            const cell = row.children[i].getBoundingClientRect();
            return Math.abs(x - cell.x) < 1 && Math.abs(width - cell.width) < 1;
          });
        }),
        modified:folder.children[2].textContent, contents:folder.children[3].textContent,
        share:folder.ariaDescription, tooltip:size.title, bars:Boolean(find('.nami-storage .nami-tree-row .nami-progress')),
        fits:panel.scrollWidth <= panel.clientWidth + 1 && rect.x > 0
          && rect.right <= innerWidth && rect.bottom <= innerHeight && bottom <= innerHeight
          && rows().every(row => row.getBoundingClientRect().bottom <= bottom)};
    }
    try {
    """ + body + """
    } catch (error) {return {error:String(error) + " " + document.body.innerText.slice(0,1000)};}
    })()"""


if __name__ == "__main__":
    raise SystemExit(run_page_steps(_STEPS, step_script))
