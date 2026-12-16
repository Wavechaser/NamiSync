"""Seed plausible future edits (none touching createActionRunner or OUTCOMES)
into a scratch copy of presets.js; report whether the static owner scan and the
presets probe scenarios catch each."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

WT = Path(r"F:\GitHubRepositories\NamiSync\.claude\worktrees\m2-b12-b13-checkpoints-1350ee")
SCRATCH = Path(r"C:\Users\Spectrum\AppData\Local\Temp\claude\s\236658214928\scratchpad\b13b\review-runner")
sys.path[:0] = [str(WT / "tests" / "interfaces" / "web"), str(WT / "tests")]
from test_presets_frontend import PRESETS_SCENARIOS, _owner_violations  # noqa: E402

NODE = shutil.which("node")
ASSETS = WT / "namisync" / "interfaces" / "web" / "assets"
SOURCE = (ASSETS / "presets.js").read_text(encoding="utf-8").replace("\r\n", "\n")

SAVE_SETTLE = '      settle(outcome) {\n        if (outcome === "saved") naming = false;\n      },\n'
MUTATIONS = {
    "F1 Setup: aria-live hint beside the name, written in save's settle": [
        ('  const nameCancel = button("Cancel", "nami-button nami-presets__name-cancel");\n',
         '  const nameCancel = button("Cancel", "nami-button nami-presets__name-cancel");\n'
         '  const nameHint = document.createElement("p");\n  nameHint.setAttribute("aria-live", "polite");\n'),
        ("  nameRow.append(nameLabel, nameSave, nameCancel);\n",
         "  nameRow.append(nameLabel, nameSave, nameCancel, nameHint);\n"),
        (SAVE_SETTLE,
         '      settle(outcome) {\n        if (outcome === "saved") naming = false;\n'
         '        render.renderText(nameHint, outcome === "refused" ? "Choose another name." : "");\n      },\n'),
    ],
    "F2 Settings: role=alert note written in delete's settle": [
        ('  const recover = button("Set damaged file aside", "nami-button nami-presets__recover");\n  // Each open()',
         '  const recover = button("Set damaged file aside", "nami-button nami-presets__recover");\n'
         '  const note = document.createElement("p");\n  note.setAttribute("role", "alert");\n  // Each open()'),
        ("  section.replaceChildren(header, stateLine, recover, status.line, viewport);\n",
         "  section.replaceChildren(header, stateLine, recover, status.line, viewport);\n  section.append(note);\n"),
        ("      settle() {\n        editing = null;\n        aim(next);\n",
         "      settle(outcome) {\n        editing = null;\n        aim(next);\n"
         "        render.renderText(note, outcome === \"deleted\" ? \"Deleted.\" : \"\");\n"),
    ],
    "F3 Setup: local empty-name guard thrown inside send": [
        ('      if (sourceId !== null && targetId !== null && options !== null) {\n        send = (onDelayed) => store.saveSync(',
         '      if (sourceId !== null && targetId !== null && options !== null) {\n'
         '        send = (onDelayed) => name === "" ? (() => { throw new RangeError("empty name"); })() : store.saveSync('),
    ],
    "F4 Settings: destructured line, written while busy and empty": [
        ("  const status = createActionRunner({ store, paint, task: () => [visit] });\n",
         "  const status = createActionRunner({ store, paint, task: () => [visit] });\n  const { line: statusLine } = status;\n"),
        ("    status.show();\n    keepFocus(focused);\n  }\n\n  // Focus follows",
         "    status.show();\n    if (status.busy && statusLine.textContent === \"\") statusLine.replaceChildren(\"Still working…\");\n"
         "    keepFocus(focused);\n  }\n\n  // Focus follows"),
    ],
    "F5 Setup: form() simplified away": [
        ("task: () => [context?.model, context?.kind], form: () => context?.model?.revision,",
         "task: () => [context?.model, context?.kind],"),
    ],
    "F6 Settings rename settle reads result.reason first": [
        ('        } else if (outcome === "refused" && result.reason === "not-found") {',
         '        } else if (result.reason === "not-found") {'),
    ],
    "F7 new surface: own runner with an empty context, destructured line": [
        ("const KIND_LABEL = ",
         "export function createQuickSave(container, { store = presetsStore() } = {}) {\n"
         "  const runner = createActionRunner({ store, paint: () => runner.show(), task: () => [] });\n"
         "  const { line } = runner;\n  container.append(line);\n"
         "  return (name, s, t, o) => runner.run(\"save\", { name, kind: \"sync\" }, (d) => store.saveSync(name, s, t, o, d));\n}\n\n"
         "const KIND_LABEL = "),
    ],
    "F8 store: a change's failure normalized to a refusal inside createPresetsStore": [
        ("      const sending = bridge.recoverPresets(onDelayed);\n",
         "      const sending = bridge.recoverPresets(onDelayed).catch(() => ({ disposition: \"refused\", reason: \"damaged\" }));\n"),
    ],
}
ONLY = [arg for arg in sys.argv[1:] if not arg.startswith("--")]
if ONLY:
    MUTATIONS = {k: v for k, v in MUTATIONS.items() if k.split()[0] in ONLY}


def run_probe(root: Path, scenario: str) -> str:
    env = dict(os.environ, NAMISYNC_TEST_ASSET_WORK=str(SCRATCH / "work"))
    done = subprocess.run([NODE, str(WT / "tests/assets/presets_probe.mjs"), str(root), scenario],
                          capture_output=True, text=True, env=env, timeout=60, cwd=str(SCRATCH))
    return "ok" if done.returncode == 0 and done.stdout == "ok\n" else "FAIL"


def main() -> None:
    (SCRATCH / "work").mkdir(exist_ok=True)
    root = SCRATCH / "assets_mut"
    if root.exists():
        shutil.rmtree(root)
    root.mkdir()
    for path in ASSETS.glob("*.js"):
        shutil.copy(path, root / path.name)
    baseline = [s for s in PRESETS_SCENARIOS if run_probe(root, s) != "ok"]
    print("baseline failing:", baseline or "none", "scan:", _owner_violations(SOURCE) or "clean")
    for label, edits in MUTATIONS.items():
        text = SOURCE
        for old, new in edits:
            assert text.count(old) == 1, (label, old)
            text = text.replace(old, new, 1)
        (root / "presets.js").write_text(text, encoding="utf-8")
        scan = _owner_violations(text)
        failed = [s for s in PRESETS_SCENARIOS if run_probe(root, s) != "ok"]
        print(f"{label}\n  scan: {('CAUGHT ' + repr(scan[:2])) if scan else 'missed'}\n  probes failing: {failed or 'none'}")
    (root / "presets.js").write_text(SOURCE, encoding="utf-8")


def write_mutants() -> None:
    for label, edits in MUTATIONS.items():
        key = label.split()[0]
        root = SCRATCH / f"mutant_{key}"
        if root.exists():
            shutil.rmtree(root)
        root.mkdir()
        for path in ASSETS.glob("*.js"):
            shutil.copy(path, root / path.name)
        text = SOURCE
        for old, new in edits:
            text = text.replace(old, new, 1)
        (root / "presets.js").write_text(text, encoding="utf-8")


if __name__ == "__main__":
    write_mutants() if "--write" in sys.argv else main()
