"""Drive the installed comparison from literal folders through an editable Sync handoff."""

import json

from _page_journey import run_page_steps


_STEPS = (
    ("default_size", "return {resize:[1280, 800], owner_scale:true};", None),
    ("select", """
      await until(() => find('[data-action="pane-inventory"]')?.checkVisibility());
      find('[data-action="pane-inventory"]').focus();
      return {key:"ArrowDown"};
    """, None),
    ("swap", """
      await until(() => find("#setup-a-path"));
      for (const [id, value] of [["a", paths.b], ["b", paths.a]]) {
        const field = find("#setup-" + id + "-path");
        field.value = value;
        field.dispatchEvent(new Event("input"));
      }
      return press("Swap");
    """, None),
    ("enable", """
      const toggle = find('.nami-browse [role="switch"]');
      if (toggle.checked || toggle.disabled) throw new Error("Record default");
      toggle.focus();
      return {key:" "};
    """, None),
    ("compare", """
      if (find("#setup-a-path").value !== paths.a) throw new Error("Swap lost A");
      if (!find('.nami-browse [role="switch"]').checked) throw new Error("Record unavailable");
      return press("Compare");
    """, None),
    ("default", """
      await until(() => rows().length === 5);
      return layout();
    """, "comparison-default"),
    ("paths", """
      const first = find(".nami-comparison .nami-tree-row");
      first.dispatchEvent(new MouseEvent("contextmenu", {bubbles:true, cancelable:true}));
      const menu = find(".nami-comparison .nami-row-menu");
      const immediate = !menu.hidden;
      await until(() => menu.querySelector('[data-action="path-parent"]'));
      await until(() => menu.querySelector('[data-action="path-properties"]'));
      return {immediate, groups:[...menu.querySelectorAll(".nami-path-group")].map(group =>
        [group.ariaLabel, ...[...group.querySelectorAll("button")].map(button => button.textContent)])};
    """, None),
    ("escape_paths", 'return {key:"Escape"};', None),
    ("folder_menu", """
      const pair = [...document.querySelectorAll(".nami-comparison .nami-tree-row")]
        .find(row => row.textContent.startsWith("pair"));
      pair.dispatchEvent(new MouseEvent("contextmenu", {bubbles:true, cancelable:true}));
      return press("Adopt checksums in folder");
    """, None),
    ("folder_review", """
      const dialog = find("#adoption-confirmation");
      await until(() => dialog.open);
      return {text:dialog.textContent};
    """, None),
    ("dismiss", 'return {key:"Escape"};', None),
    ("focus", """
      await until(() => !find("#adoption-confirmation").open);
      find('.nami-comparison [role="tree"]').focus();
      return {key:"Home"};
    """, None),
    ("open", 'return {key:"Enter"};', None),
    ("folder", """
      await until(() => rows().length === 1 && rows()[0].includes("child"));
      return {rows:rows(), path:find(".nami-comparison__crumbs").textContent};
    """, None),
    ("back", """
      find('[aria-label="Back"]').focus();
      return {key:"Enter"};
    """, None),
    ("sort", """
      await until(() => rows().length === 5);
      find('[data-sort-column="a-size"]').focus();
      return {key:"Enter"};
    """, None),
    ("details", """
      await until(() => rows()[0]?.includes("file.txt"));
      find('.nami-comparison [role="tree"]').focus();
      return {key:"Home"};
    """, None),
    ("show", 'return press("Details");', None),
    ("minimum_size", "return {resize:[1024, 640], owner_scale:true};", None),
    ("contrast", "return {forced_colors:true};", None),
    ("minimum", """
      await until(() => matchMedia("(forced-colors: active)").matches
        && find(".nami-plan-review__detail-body").textContent.includes("file.txt"));
      return {...layout(), details:find(".nami-plan-review__detail-body").textContent,
        forced:matchMedia("(forced-colors: active)").matches};
    """, "comparison-minimum"),
    ("keyboard_menu", """
      const tree = find('.nami-comparison [role="tree"]');
      tree.focus();
      tree.dispatchEvent(new KeyboardEvent("keydown", {key:"F10", shiftKey:true, bubbles:true, cancelable:true}));
      const menu = find(".nami-comparison .nami-row-menu");
      await until(() => menu.querySelectorAll('[data-action="path-properties"]').length === 2);
      const box = menu.getBoundingClientRect();
      return {fits:box.width > 0 && box.right <= innerWidth && box.bottom <= innerHeight,
        focus:menu.contains(document.activeElement)};
    """, "path-menu"),
    ("escape_keyboard", 'return {key:"Escape"};', None),
    ("preview", 'return press("Adopt checksums");', None),
    ("review", """
      await until(() => find("#adoption-confirmation")?.open);
      const dialog = find("#adoption-confirmation");
      const rect = control("Adopt").getBoundingClientRect();
      return {text:dialog.textContent, fits:rect.bottom <= innerHeight && rect.right <= innerWidth};
    """, "adoption-minimum"),
    ("confirm", 'return press("Adopt");', None),
    ("adopted", """
      const status = find(".nami-comparison .nami-plan-review__status");
      await until(() => !find("#adoption-confirmation").open && status.textContent.includes("Adopted 1"));
      return {text:status.textContent};
    """, None),
    ("home", 'return press("Browse");', None),
    ("return", """
      await until(() => find("#setup-a-path"));
      if (!find('.nami-browse [role="switch"]').checked) throw new Error("Record lost");
      return press("Back to comparison");
    """, None),
    ("browse_again", """
      await until(() => rows()[0]?.includes("file.txt"));
      return press("Browse");
    """, None),
    ("disable", """
      await until(() => find("#setup-a-path"));
      find('.nami-browse [role="switch"]').focus();
      return {key:" "};
    """, None),
    ("submit_off", """
      if (find('.nami-browse [role="switch"]').checked) throw new Error("Record still on");
      return press("Compare");
    """, None),
    ("off", """
      await until(() => rows().length === 5);
      return {...layout(), no_adoption:!control("Adopt checksums")};
    """, None),
    ("send", """
      return press("Send to Sync");
    """, None),
    ("draft", """
      await until(() => find("#setup-source-path")?.value === paths.a);
      const source = find("#setup-source-path");
      return {source:source.value, target:find("#setup-target-path").value, editable:!source.disabled,
        cards:[...document.querySelectorAll(".nami-task-card__title")].map(card => card.textContent)};
    """, None),
    ("history", """
      find(".nami-task-rail__history").click();
      await until(() => find('[data-action="pane-history"]'));
      find('[data-action="pane-history"]').click();
      const list = () => find(".nami-history__list")?.textContent;
      await until(() => list()?.includes("Checksum adoption"));
      return {text:list()};
    """, None),
)


def step_script(body: str, paths: dict[str, object]) -> str:
    return """(async () => {
    const paths = """ + json.dumps(paths) + """;
    const find = selector => document.querySelector(selector);
    const rows = () => [...document.querySelectorAll(".nami-comparison .nami-tree-row")].map(row => row.textContent);
    const control = name => [...document.querySelectorAll("button")].find(b => b.textContent === name && b.checkVisibility());
    function press(name) {
      const item = control(name);
      if (!item || item.disabled) throw new Error(name + " unavailable");
      item.focus();
      return {key:"Enter"};
    }
    async function until(check) {
      for (let i = 0; i < 400; ++i) {
        if (check()) return;
        await new Promise(resolve => setTimeout(resolve, 25));
      }
      throw new Error("Timed out");
    }
    function layout() {
      const panel = find(".nami-work-panel");
      const rect = control("Send to Sync").getBoundingClientRect();
      const cells = [...panel.querySelectorAll(".nami-comparison__status")];
      const color = el => getComputedStyle(el).color;
      const foreground = name => getComputedStyle(panel).getPropertyValue(name).trim();
      const asRgb = value => {
        const sample = document.createElement("span");
        sample.style.color = value;
        panel.append(sample);
        const result = color(sample);
        sample.remove();
        return result;
      };
      const forced = matchMedia("(forced-colors: active)").matches;
      const expected = {"only-a":"single", "only-b":"single", "case-differs":"difference"};
      const styled = cells.length === 5 && cells.every(cell => {
        const role = expected[cell.dataset.comparison];
        const row = cell.parentElement;
        const ink = forced || !role ? color(row) : asRgb(foreground("--comparison-" + role + "-foreground"));
        const metadata = forced ? color(row) : asRgb(foreground("--color-neutral-foreground-tertiary"));
        return color(cell) === ink && Number(getComputedStyle(cell).fontWeight) >= 600
          && [...row.children].slice(2).every(item => color(item) === metadata);
      });
      return {rows:rows(), status:find(".nami-comparison .nami-plan-review__status").textContent,
        styled,
        send:rect.x > 0 && rect.right <= innerWidth && rect.bottom <= innerHeight,
        checkboxes:document.querySelectorAll('.nami-comparison input[type="checkbox"]').length,
        fits:panel.scrollWidth <= panel.clientWidth + 1, height:find(".nami-plan-review__list").clientHeight};
    }
    try {
    """ + body + """
    } catch (error) {return {error:String(error), page:document.body.innerText.slice(0,1000)};}
    })()"""


if __name__ == "__main__":
    raise SystemExit(run_page_steps(_STEPS, step_script))
