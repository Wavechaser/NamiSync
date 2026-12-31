"""Browse with one real local letter and one indefinitely stalled query."""

import sys
import threading
from pathlib import Path

from _page_journey import run_page_steps


_STEPS = (
    ("default_size", "return {resize: [1280, 800], owner_scale: true};", None),
    ("source_drop", """
      await until(() => find("#setup-source-path:enabled")?.checkVisibility());
      return drag("source", "folder");
    """, None),
    ("source_choice", """
      const source = find("#setup-source-path");
      await until(() => source.dataset.state === "resolved");
      return {source: source.value, target: find("#setup-target-path").value};
    """, None),
    ("select", """
      await until(() => find('[data-action="pane-inventory"]')?.checkVisibility());
      find('[data-action="pane-inventory"]').focus();
      return {key: "ArrowDown"};
    """, None),
    ("default", r"""
      await until(() => findAllMeters().length === 3 && find(".nami-progress--indeterminate"));
      const input = find("#setup-a-path");
      input.value = "C:\\Draft";
      input.dispatchEvent(new Event("input"));
      return layout();
    """, "browse-default"),
    ("intermediate", """
      const table = find(".nami-volumes");
      table.style.maxInlineSize = "49rem";
      const columns = getComputedStyle(table.firstElementChild).gridTemplateColumns;
      table.style.removeProperty("max-inline-size");
      return {columns: columns.split(" ").length};
    """, None),
    ("refresh", """
      await until(() => find(".nami-volumes").textContent.includes("Not responding"));
      find('[aria-label="Refresh volumes"]').focus();
      return {key: "Enter"};
    """, None),
    ("minimum_size", "return {resize: [1024, 640], owner_scale: true};", None),
    ("contrast", "return {forced_colors: true};", None),
    ("focus_sort", """
      await until(() => findAllMeters().length === 3 && matchMedia("(forced-colors: active)").matches);
      find('[role="combobox"][aria-label="Sort drives"]').focus();
      return {key: "ArrowDown"};
    """, None),
    ("sort_options", """
      const trigger = document.activeElement;
      const popup = document.getElementById(trigger.getAttribute("aria-controls"));
      const bounds = popup.getBoundingClientRect();
      const options = [...popup.querySelectorAll('[role="option"]')];
      const visible = popup.checkVisibility() && bounds.top >= 0 && bounds.bottom <= innerHeight;
      const fits = options.every(option => {
        option.click();
        const whole = trigger.scrollWidth <= trigger.clientWidth && trigger.offsetHeight <= 33
          && trigger.textContent === option.textContent;
        trigger.click();
        return whole;
      });
      options[0].click();
      trigger.click();
      return {options: options.length, visible, fits, width: Math.round(bounds.width)};
    """, None),
    ("descending", 'return {key: "ArrowDown"};', None),
    ("choose", 'return {key: "Enter"};', None),
    ("minimum", """
      const target = document.activeElement;
      return {...layout(), sorted: target.textContent, focus: getComputedStyle(target).outlineStyle,
        contrast: matchMedia("(forced-colors: active)").matches,
        stalled: find(".nami-volumes").textContent.includes("Not responding")};
    """, "browse-minimum"),
    ("clear", """
      find('[data-purpose="a"] .nami-setup__clear').focus();
      return {key: "Enter"};
    """, None),
    ("cleared", """
      return {focus: document.activeElement.id, value: find("#setup-a-path").value};
    """, None),
    ("folder_drop", 'return drag("a", "folder");', None),
    ("file_drop", """
      await until(() => find("#setup-a-path").value);
      return drag("a", "file");
    """, None),
    ("multi_drop", """
      await until(() => document.body.innerText.includes("not a folder"));
      return drag("a", "folder", "file");
    """, None),
    ("refused", """
      await until(() => document.body.innerText.includes("use Browse to choose"));
      const send = (target, type) => !target.dispatchEvent(new DragEvent(type,
        {bubbles: true, cancelable: true, dataTransfer: new DataTransfer()}));
      const b = find("#setup-b-path");
      send(b, "dragover");
      const highlight = getComputedStyle(b.parentElement).outlineStyle;
      send(b, "drop");
      return {outside: ["dragover", "drop"].every(type => send(document.body, type)),
        a: find("#setup-a-path").value, b: b.value, highlight,
        cleared: getComputedStyle(b.parentElement).outlineStyle};
    """, None),
)


def step_script(body: str, _paths: dict[str, object]) -> str:
    return r"""(async () => {
    const find = selector => document.querySelector(selector);
    function drag(name, ...files) {
      const field = find("#setup-" + name + "-path");
      field.focus();
      const box = field.getBoundingClientRect();
      return {drag: [box.x + box.width / 2, box.y + box.height / 2], files};
    }
    const findAllMeters = () => document.querySelectorAll('.nami-volumes [role="meter"]');
    async function until(check) {
      for (let i = 0; i < 400; ++i) {
        if (check()) return;
        await new Promise(resolve => setTimeout(resolve, 25));
      }
      throw new Error(document.body.innerText.slice(0, 800));
    }
    function layout() {
      const cards = [...document.querySelectorAll(".nami-browse")];
      const table = find(".nami-volumes");
      const bar = findAllMeters()[0];
      const panel = find(".nami-work-panel");
      const card = bar.closest('[role="row"]');
      const bounds = selector => card.querySelector(selector).getBoundingClientRect();
      const name = bounds("button"), icon = bounds(".nami-icon"), details = bounds(".nami-volumes__details");
      const record = cards[0].querySelector('[role="switch"]').closest("label").getBoundingClientRect();
      const compare = cards[0].querySelector(".nami-button--primary").getBoundingClientRect();
      const sort = cards[1].querySelector('[role="combobox"]').getBoundingClientRect();
      const hint = cards[1].querySelector(".nami-field__hint").getBoundingClientRect();
      const refresh = find('[aria-label="Refresh volumes"]').getBoundingClientRect();
      const edges = table.getBoundingClientRect();
      return {
        actions: [compare.left - record.right, compare.right - edges.right, record.bottom - compare.top],
        tools: [sort.left - edges.left, hint.left - sort.right, refresh.right - edges.right, hint.bottom - sort.top],
        columns: getComputedStyle(table.firstElementChild).gridTemplateColumns.split(" ").length,
        letters: [...table.querySelectorAll("[data-row-action]")].map(button => button.textContent[0]),
        cards: cards.map(card => card.querySelector("h2").textContent),
        viewport: [innerWidth, innerHeight],
        draft: find("#setup-a-path").value,
        rail: find(".nami-task-card").textContent,
        widths: [panel.clientWidth, panel.scrollWidth, table.parentElement.clientWidth, table.parentElement.scrollWidth],
        meter: bar.ariaValueNow, bar: bar.getBoundingClientRect().width,
        fits: panel.scrollWidth <= panel.clientWidth + 1 && table.parentElement.scrollWidth <= table.parentElement.clientWidth + 1,
        geometry:[icon.width, icon.right, name.left, name.bottom, details.top, details.bottom,
          bar.getBoundingClientRect().top],
        driveCount: table.querySelectorAll('[role="row"]').length,
        usb: !!table.querySelector(".nami-icon--usb-stick"),
        network: !!table.querySelector(".nami-icon--map-drive"),
        locked: [...document.querySelectorAll(".nami-browse .nami-button--primary:disabled")].map(b => b.textContent),
        off: !!find('.nami-browse [role="switch"]:enabled:not(:checked)'),
      };
    }
    try {
    """ + body + """
    } catch (error) { return {error: String(error)}; }
    })()"""


if __name__ == "__main__":
    from namisync.interfaces.web import volumes

    local = Path(sys.executable).anchor
    network = "Z:\\" if local != "Z:\\" else "Y:\\"
    usb, mapped = [letter + ":\\" for letter in "UVW" if letter + ":\\" != local][:2]
    read = volumes.read_volume

    def stalled(root: str):
        if root == network:
            threading.Event().wait()
        if root == usb:
            return volumes.VolumeOverview("Archive", "exFAT", "removable", "USB", 2**30, 32 * 2**30, "ready")
        if root == mapped:
            return volumes.VolumeOverview("Studio", "NTFS", "network", None, 2**40, 3 * 2**40, "ready")
        return read(root)

    volumes.volume_roots = lambda: (local, usb, mapped, network)
    volumes.read_volume = stalled
    raise SystemExit(run_page_steps(_STEPS, step_script))
