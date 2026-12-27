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
    ("scan", "return await scan(paths.root);", None),
    ("default", """
      await until(() => rows().length === 2);
      return layout();
    """, "storage-default"),
    ("focus", """
      find('.nami-storage [role="tree"]').focus();
      return {key:"Home"};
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
      return {...layout(), forced:forced.matches,
        focus:document.activeElement === size && getComputedStyle(size).outlineStyle !== "none"};
    """, "storage-minimum"),
    ("sort", 'return {key:"Enter"};', None),
    ("sorted", """
      await until(() => rows()[0]?.textContent.includes("direct.bin"));
      return {rows:text()};
    """, None),
    ("double_click", """
      const folder = find('.nami-storage .nami-tree-row[data-folder="true"]');
      const rect = folder.getBoundingClientRect();
      const x = rect.left + rect.width / 2, y = rect.top + rect.height / 2;
      if (!folder.contains(document.elementFromPoint(x, y))) throw new Error("Folder is obscured");
      return {double:{x,y}};
    """, None),
    ("compare_folder", """
      await until(() => rows()[0]?.textContent.includes("inside.bin"));
      return press("Compare folder");
    """, None),
    ("draft", """
      await until(field);
      return {a:find("#setup-a-path").value};
    """, None),
    ("replace", "return await scan(paths.other);", None),
    ("replacement", """
      await until(() => rows()[0]?.textContent.includes("new.bin"));
      return {rows:text(), cards:[...document.querySelectorAll(".nami-task-card__title")].map(el => el.textContent)};
    """, None),
    ("first_back", 'return press("Back");', None),
    ("setup", """
      const input = await until(field);
      return {path:input.value, a:find("#setup-a-path").value};
    """, None),
)


def step_script(body: str, paths: dict[str, object]) -> str:
    return """(async () => {
    const paths = """ + json.dumps(paths) + """;
    const find = selector => document.querySelector(selector);
    const field = () => find('.nami-browse [data-purpose="storage"] input');
    const rows = () => [...document.querySelectorAll(".nami-storage .nami-tree-row")];
    const text = () => rows().map(row => row.textContent);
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
      const meter = find('.nami-storage [data-folder="true"] [role="meter"]');
      const list = find(".nami-storage .nami-plan-review__list").getBoundingClientRect();
      return {rows:text(), totals:find(".nami-storage__totals").textContent,
        disclosure:find(".nami-storage").innerText.includes("Listing sizes can lag"),
        columns:[...document.querySelectorAll(".nami-storage [data-sort-column]")].map(b => b.textContent),
        share:meter.ariaValueNow, width:meter.getBoundingClientRect().width,
        fits:panel.scrollWidth <= panel.clientWidth + 1 && rect.x > 0
          && rect.right <= innerWidth && rect.bottom <= innerHeight && list.bottom <= innerHeight
          && rows().every(row => row.getBoundingClientRect().bottom <= list.bottom)};
    }
    try {
    """ + body + """
    } catch (error) {return {error:String(error) + " " + document.body.innerText.slice(0,1000)};}
    })()"""


if __name__ == "__main__":
    raise SystemExit(run_page_steps(_STEPS, step_script))
