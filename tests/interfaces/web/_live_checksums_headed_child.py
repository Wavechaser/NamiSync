"""Keep the real worker between its committed item and terminal publication."""

from contextlib import closing
import json
from pathlib import Path
import sqlite3
from threading import Event
from unittest.mock import patch

from _page_journey import run_page_steps


_FINISH = """
    await until(() => ready(sync ? "plan-again" : "inventory-refresh"), "terminal");
    return paths.receipt;
"""

_STEPS = (
    ("setup", """
      await until(() => ready("pane-inventory"), "setup");
      if (!sync) {
        action("pane-inventory").click();
        await until(() => find('[for="setup-source-path"]')?.textContent === "Root", "inventory setup");
      }
      for (const name of sync ? ["source", "target"] : ["source"]) {
        const field = () => find("#setup-" + name + "-path");
        field().value = paths[name];
        field().dispatchEvent(new Event("input", {bubbles:true}));
        field().dispatchEvent(new Event("blur", {bubbles:true}));
        await until(() => field()?.dataset.state === "resolved", name);
      }
      const start = [...document.querySelectorAll(".nami-setup__actions button")]
        .find(button => button.textContent === (sync ? "Create plan" : "Create inventory"));
      await until(() => start && !start.disabled, "start");
      start.focus();
      return {key:"Enter"};
    """, None),
    ("before", """
      await until(() => row()?.checkVisibility() && ready(sync ? "execute" : "inventory-refresh"), "review");
      if (!selected()) row().querySelector('input[type="checkbox"]').click();
      await until(() => selected() && ready(sync ? "execute" : "inventory-baseline"), "selection");
      row().click();
      const toggle = action(sync ? "toggle-execution-details" : "inventory-details");
      if (toggle.ariaExpanded !== "true") toggle.click();
      await until(() => detail()?.checkVisibility() && detail().innerText.includes("item.txt")
        && (sync || detail().innerText.includes("Checksum")), "open detail");
      return shown();
    """, None),
    ("start", """
      const start = sync ? "execute" : paths.mode === "rebaseline" ? "inventory-baseline-menu"
        : "inventory-" + paths.mode;
      await until(() => ready(start), start);
      action(start).focus();
      return {key:"Enter"};
    """, None),
    ("confirm", """
      if (paths.mode === "rebaseline") {
        await until(() => ready("inventory-rebaseline"), "rebaseline menu");
        action("inventory-rebaseline").click();
      }
      if (["update", "rebaseline"].includes(paths.mode)) {
        const confirm = () => find("dialog[open] [data-confirm-execution]");
        await until(() => confirm()?.checkVisibility() && !confirm().disabled, "confirmation");
        confirm().focus();
        return {key:"Enter"};
      }
      return {};
    """, None),
    ("live", """
      await until(() => ready(sync ? "pause" : "inventory-pause")
        && shown().cell === paths.digest.slice(0, 8) && shown().detail === paths.digest, "live checksum", 30000);
      return {...shown(), selected:selected()};
    """, None),
    ("finish", _FINISH, None),
)


def main() -> int:
    from namisync.core.events import ItemOutcome
    from namisync.core.integrity import IntegrityOutcome
    from namisync.dispatcher.event_bus import EventHub

    release = Event()
    receipt = {}
    emit = EventHub.emit

    def hold(hub, body, **kwargs):
        envelope = emit(hub, body, **kwargs)
        if isinstance(body, (ItemOutcome, IntegrityOutcome)):
            receipt["phase"] = body.phase
            if not release.wait(40):
                raise TimeoutError("Checksum observation timed out")
        return envelope

    def script(body, paths):
        if body == _FINISH:
            # The previous step observed the page. Read from another connection
            # while the worker is still held, then permit terminal publication.
            uri = Path(paths["ledger"]).as_uri() + "?mode=ro"
            with closing(sqlite3.connect(uri, uri=True)) as db:
                receipt["stored"] = [digest.hex() for digest, in db.execute(
                    "SELECT content_digest FROM inventory WHERE content_digest IS NOT NULL"
                )]
            paths["receipt"] = receipt.copy()
            release.set()
        return """(async () => {
          const paths = """ + json.dumps(paths) + """;
          const sync = ["copy", "update"].includes(paths.mode);
          const find = selector => document.querySelector(selector);
          const action = name => find('[data-action="' + name + '"]');
          const ready = name => action(name)?.checkVisibility() && !action(name).disabled;
          const row = () => find(sync ? ".nami-plan-review__rows [data-node-id]"
            : ".nami-inventory-review__rows [data-node-id]");
          const selected = () => row()?.querySelector('input[type="checkbox"]')?.checked;
          const detail = () => find(sync ? ".nami-plan-review__detail" : ".nami-inventory-review__detail");
          const visible = item => item?.checkVisibility() ? item.textContent : null;
          const shown = () => ({
            cell:visible(row()?.querySelector(sync ? ".nami-plan-row__checksum" : ".nami-inventory-row__checksum")),
            detail:visible(detail()?.querySelector(".nami-checksum"))
          });
          async function until(check, stage, limit = 10000) {
            const start = performance.now();
            while (!check()) {
              if (performance.now() - start > limit) throw new Error(stage + " " + JSON.stringify(shown()));
              await new Promise(resolve => setTimeout(resolve, 25));
            }
          }
          try {
        """ + body + """
          } catch (error) { return {error:String(error)}; }
        })()"""

    with patch.object(EventHub, "emit", hold):
        return run_page_steps(_STEPS, script)


if __name__ == "__main__":
    raise SystemExit(main())
