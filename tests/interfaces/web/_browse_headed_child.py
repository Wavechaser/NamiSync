"""Browse with one real local letter and one indefinitely stalled query."""

import sys
import threading
from pathlib import Path

from _page_journey import run_page_steps


_STEPS = (
    ("default_size", "return {resize: [1280, 800], owner_scale: true};", None),
    ("select", """
      await until(() => find('[data-action="pane-inventory"]')?.checkVisibility());
      find('[data-action="pane-inventory"]').focus();
      return {key: "ArrowDown"};
    """, None),
    ("default", r"""
      await until(() => meter() && find(".nami-progress--indeterminate"));
      const input = find("#setup-a-path");
      input.value = "C:\\Draft";
      input.dispatchEvent(new Event("input"));
      return layout();
    """, "browse-default"),
    ("refresh", """
      await until(() => find(".nami-volumes").textContent.includes("Not responding"));
      find('[aria-label="Refresh volumes"]').focus();
      return {key: "Enter"};
    """, None),
    ("minimum_size", "return {resize: [1024, 640], owner_scale: true};", None),
    ("contrast", "return {forced_colors: true};", None),
    ("focus_sort", """
      await until(() => meter() && matchMedia("(forced-colors: active)").matches);
      find('[data-sort-column="free"]').focus();
      return {key: "Enter"};
    """, None),
    ("minimum", """
      const target = document.activeElement;
      return {...layout(), sorted: target.ariaLabel, focus: getComputedStyle(target).outlineStyle,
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
)


def step_script(body: str, _paths: dict[str, object]) -> str:
    return r"""(async () => {
    const find = selector => document.querySelector(selector);
    const meter = () => find('.nami-volumes [role="meter"]');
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
      const bar = meter();
      const panel = find(".nami-work-panel");
      return {
        cards: cards.map(card => card.querySelector("h2").textContent),
        viewport: [innerWidth, innerHeight],
        draft: find("#setup-a-path").value,
        rail: find(".nami-task-card").textContent,
        widths: [panel.clientWidth, panel.scrollWidth, table.parentElement.clientWidth, table.parentElement.scrollWidth],
        meter: bar.ariaValueNow, bar: bar.getBoundingClientRect().width,
        fits: panel.scrollWidth <= panel.clientWidth + 1 && table.parentElement.scrollWidth <= table.parentElement.clientWidth + 1,
        headings: [...table.querySelectorAll("[data-sort-column]")].map(cell => cell.textContent),
        locked: [...document.querySelectorAll(".nami-browse .nami-button--primary:disabled")].map(b => b.textContent),
        off: !!find('.nami-browse [role="switch"]:disabled:not(:checked)'),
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
    read = volumes.read_volume

    def stalled(root: str):
        if root == network:
            threading.Event().wait()
        return read(root)

    volumes.volume_roots = lambda: (local, network)
    volumes.read_volume = stalled
    raise SystemExit(run_page_steps(_STEPS, step_script))
