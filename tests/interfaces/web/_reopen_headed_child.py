"""Visit restored Browse cards before explicitly replacing each scan."""

from _comparison_headed_child import step_script
from _page_journey import run_page_steps


_STEPS = (
    ("default_size", "return {resize:[1280, 800], owner_scale:true};", None),
    ("storage", """
      const folder = () => find('.nami-browse [data-purpose="storage"] input');
      await until(() => folder()?.value === paths.b && control("Scan"));
      return {path:folder().value, a:find("#setup-a-path").value,
        record:find('.nami-browse [role="switch"]').checked, back:Boolean(control("Back to storage"))};
    """, "storage-reopened"),
    ("scan", 'return press("Scan");', None),
    ("switch", """
      await until(() => find(".nami-storage .nami-tree-row")?.textContent.includes("after"));
      const saved = [...document.querySelectorAll(".nami-task-card")].find(b => b.textContent.includes("Saved comparison"));
      saved.focus();
      return {key:"Enter"};
    """, None),
    ("minimum_size", "return {resize:[1024, 640], owner_scale:true};", None),
    ("contrast", "return {forced_colors:true};", None),
    ("comparison", """
      await until(() => find("#setup-a-path")?.value === paths.a && matchMedia("(forced-colors: active)").matches);
      if (!find(".nami-browse").innerText.includes("Recording is on.")) throw new Error("Recording choice hidden");
      return {a:find("#setup-a-path").value, b:find("#setup-b-path").value,
        record:find('.nami-browse [role="switch"]').checked, back:Boolean(control("Back to comparison")),
        storage:find('.nami-browse [data-purpose="storage"] input').value};
    """, "comparison-reopened"),
    ("compare", 'return press("Compare");', None),
    ("fresh", """
      await until(() => rows().some(row => row.includes("after")));
      const result = layout();
      return {fits:result.fits && result.send, recorded:result.status.includes("A recorded") && result.status.includes("B recorded")};
    """, None),
    ("send", 'return press("Send to Sync");', None),
    ("draft", """
      await until(() => find("#setup-source-path")?.value === paths.a);
      return {source:find("#setup-source-path").value, target:find("#setup-target-path").value,
        editable:!find("#setup-source-path").disabled};
    """, None),
)


if __name__ == "__main__":
    raise SystemExit(run_page_steps(_STEPS, step_script))
