"""Preset bridge wrappers, their exact reply validators and the presets card (M2-B13b)."""

import json
import re
from pathlib import Path

import pytest

from _command_catalog import COMMAND_POLICY
from _frontend_test_support import ASSET_ROOT, _node_executable, run_node_probe

from namisync.core.scalars import MAX_PATH_UTF16_UNITS
from namisync.db.presets import MAX_PRESET_NAME_CHARACTERS, MAX_PRESETS, PresetsState
from namisync.interfaces.web import commands
from namisync.workflows.presets import PRESET_REFUSAL_REASONS

PROJECT_ROOT = Path(__file__).parents[3]
PRESET_COMMANDS = (
    "read_presets", "probe_presets", "apply_preset", "save_preset",
    "rename_preset", "delete_preset", "recover_presets",
)


def test_preset_wrappers_build_payloads_and_validate_replies_exactly() -> None:
    node = _node_executable()
    assert node is not None, "Node.js is required for the preset bridge witness"
    work = {command: COMMAND_POLICY[command].work for command in PRESET_COMMANDS}
    completed = run_node_probe([
        str(node), str(PROJECT_ROOT / "tests/assets/preset_bridge_probe.mjs"),
        str(PROJECT_ROOT / ASSET_ROOT / "bridge.js"), json.dumps(work),
    ], timeout=20)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert completed.stdout == "ok\n"
    assert completed.stderr == ""


def test_preset_reply_vocabularies_and_bounds_match_python_owners() -> None:
    source = (PROJECT_ROOT / ASSET_ROOT / "bridge.js").read_text(encoding="utf-8")

    def frozen(name: str) -> set[str]:
        match = re.search(rf"const {name} = Object\.freeze\((\[[\s\S]*?\])\);", source)
        assert match is not None, name
        return set(json.loads(re.sub(r",\s*]", "]", match.group(1))))

    assert frozen("PRESETS_STATES") == {state.value for state in PresetsState}
    assert frozen("PRESET_REFUSALS") == PRESET_REFUSAL_REASONS
    assert f"const PRESETS_LIMIT = {MAX_PRESETS};" in source
    assert f"const PRESET_NAME_CHARACTERS = {MAX_PRESET_NAME_CHARACTERS};" in source


def test_preset_ingress_bounds_match_python_owners() -> None:
    source = (PROJECT_ROOT / ASSET_ROOT / "bridge.js").read_text(encoding="utf-8")
    assert re.findall(r"const PRESET_NAME_INGRESS_UNITS = (\d+);", source) == [
        str(commands._PRESET_NAME_INGRESS_UNITS)]
    assert re.findall(r"const PRESET_PATH_UNITS = (\d+);", source) == [str(MAX_PATH_UTF16_UNITS)]


PRESETS_SCENARIOS = (
    "store-coalescing", "listing-states", "rows-and-availability", "apply", "save",
    "settings-listing", "flags", "settings-rename", "settings-delete", "settings-states", "status-context",
    "status-context-settings", "settings-shared-store", "status-owner", "status-visit",
    "status-elsewhere", "failure-texts", "status-form", "status-late", "status-host",
)


def _presets_probe(scenario: str) -> str:
    node = _node_executable()
    assert node is not None, "Node.js is required for the presets card witness"
    completed = run_node_probe([
        str(node), str(PROJECT_ROOT / "tests/assets/presets_probe.mjs"),
        str(PROJECT_ROOT / ASSET_ROOT), scenario,
    ], timeout=20)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert completed.stderr == ""
    return completed.stdout


def test_presets_scenarios_match_probe_cases() -> None:
    assert json.loads(_presets_probe("--list")) == list(PRESETS_SCENARIOS)


@pytest.mark.parametrize("scenario", PRESETS_SCENARIOS)
def test_presets_store_and_card(scenario: str) -> None:
    assert _presets_probe(scenario) == "ok\n"


def _block(source: str, anchor: str | int) -> tuple[int, int]:
    """The span of the brace block that opens after a position, or after
    anchor's single occurrence."""
    if isinstance(anchor, str):
        assert source.count(anchor) == 1, anchor
        anchor = source.index(anchor)
    start = source.index("{", anchor)
    depth = 0
    for index in range(start, len(source)):
        depth += {"{": 1, "}": -1}.get(source[index], 0)
        if depth == 0:
            return start, index + 1
    raise AssertionError(f"unclosed block after {anchor}")


def _body(signature: str, source: str) -> int:
    """Where the body of a function whose parameters hold braces opens."""
    assert source.count(signature) == 1, signature
    return source.index(") {", source.index(signature)) + 1


_STATUS_LAYOUTS = (
    "card.append(header, nameRow, stateLine, recover, status.line, viewport);",
    "section.replaceChildren(header, stateLine, recover, status.line, viewport);",
)


def _owner_violations(source: str) -> list[str]:
    """Where presets.js words, places or holds a card's status, tells failures
    apart or handles a failure outside its owners: the action runner
    (createActionRunner) saying only its table's texts (OUTCOMES), the failure
    classes (failureClass), and the store's own reads (createPresetsStore).
    Cards reach their status line only through the runner, which they cannot
    give a text or a context; this scan is the backstop for code that goes
    around it."""
    source = source.replace("\r\n", "\n")
    runner = _block(source, _body("export function createActionRunner(", source))
    store = _block(source, "export function createPresetsStore(")
    table = _block(source, "export const OUTCOMES = ")
    classes = _block(source, "function failureClass(")

    def code(text: str) -> str:
        return re.sub(r"//[^\n]*", "", text)

    def outside(*spans: tuple[int, int]) -> str:
        kept, last = [], 0
        for start, end in sorted(spans):
            kept.append(source[last:start])
            last = end
        return code("".join(kept) + source[last:])

    found = []
    # The status line: placed once per card, written and held only by the runner.
    rest = outside(runner)
    for layout in _STATUS_LAYOUTS:
        if rest.count(layout) != 1:
            found.append(f"status line not placed once: {layout}")
        rest = rest.replace(layout, "")
    found += [f"status outside the runner: {match}" for match in re.findall(
        r"\.line\b|\bmessage\b|\bsaid\b|\bsay\b|\"role\", \"status\"|nami-presets__status", rest)]
    # The runner says only its action's texts.
    body = code(source[slice(*runner)])
    found += [f"runner says a text of its own: {match}" for match in re.findall(
        r"(?<!function )\bsay\((?!action[.\[]|OUTCOMES\[)[^\n]*|\bmessage = (?!text;|\"\";)[^\n]*", body)]
    # Failures are told apart in one place, and handled only by the runner and
    # the store's reads: cards neither catch nor await.
    found += [f"failure class outside failureClass: {match}" for match in re.findall(
        r"\binstanceof\b|\bBridge\w*Error\b|\.code\b", outside(classes))]
    found += [f"failure handled outside the runner: {match}" for match in re.findall(
        r"\bcatch\b|\.then\(|\bawait\b|\basync\b|\btry\b|\bPromise\b", outside(runner, store))]
    # Every status text lives in OUTCOMES, with its shared constants and
    # refusal helpers beside it, and the table is read only by the runner.
    helpers = [_block(source, f"function {name}(") for name in ("saveRefusal", "applyRefusal")]
    rest = outside(table, *helpers)
    definitions = ('const NOT_CHANGED = "Presets could not be changed. The list shows what is saved.";',
                   'const NOT_CONFIRMED = "Could not confirm; the list shows what is saved.";',
                   "const NAME_TAKEN = ", "function saveRefusal(", "function applyRefusal(")
    for definition in definitions:
        if rest.count(definition) != 1:
            found.append(f"shared text not defined once: {definition}")
        rest = rest.replace(definition, "")
    found += [f"status text outside OUTCOMES: {match}" for match in re.findall(
        r"(?i:could not confirm)|Presets could not be changed|\b(?:NOT_CHANGED|NOT_CONFIRMED|NAME_TAKEN)\b"
        r"|\b(?:saveRefusal|applyRefusal)\(", rest)]
    found += [f"OUTCOMES read outside the runner: {match}" for match in re.findall(
        r"\bOUTCOMES\b", outside(runner, table).replace("export const OUTCOMES = ", "", 1))]
    return found


def test_presets_status_and_failure_texts_have_one_owner_each() -> None:
    source = (PROJECT_ROOT / ASSET_ROOT / "presets.js").read_text(encoding="utf-8")
    owner = source[slice(*_block(source, _body("export function createActionRunner(", source)))]
    assert all(part in owner for part in ("let message", "said =", "render.renderText(line, message);"))
    assert _owner_violations(source) == []


@pytest.mark.parametrize(("old", "new"), [
    # A card writes, aliases or adds a status line.
    ("  card.append(header, nameRow, stateLine, recover, status.line, viewport);\n",
     "  card.append(header, nameRow, stateLine, recover, status.line, viewport);\n"
     "  status.line.textContent = \"Working…\";\n"),
    ("    recover.hidden = listing !== \"damaged\";\n    status.show();\n",
     "    recover.hidden = listing !== \"damaged\";\n    status.show();\n"
     "    if (status.busy) status.line.replaceChildren(\"Working…\");\n"),
    ("  let editing = null;\n", "  let editing = null;\n  let message = \"\";\n"),
    ("  const viewport = document.createElement(\"div\");\n  const table = document.createElement(\"div\");\n"
     "  const head = document.createElement(\"div\");\n  const headerRow = document.createElement(\"div\");\n"
     "  const body = document.createElement(\"div\");\n  const parts = new WeakMap();\n  let editing",
     "  const viewport = document.createElement(\"div\");\n  viewport.setAttribute(\"role\", \"status\");\n"
     "  const table = document.createElement(\"div\");\n"
     "  const head = document.createElement(\"div\");\n  const headerRow = document.createElement(\"div\");\n"
     "  const body = document.createElement(\"div\");\n  const parts = new WeakMap();\n  let editing"),
    # The runner says a text that is not its action's.
    ("    say(action.progress(detail), key);\n", "    say(\"Working…\", key);\n"),
    ("    message = text;\n", "    message = `${text}.`;\n"),
    # A card catches, awaits or tells failures apart.
    ("(onDelayed) => store.recover(onDelayed));\n  }\n\n  saveAs",
     "(onDelayed) => store.recover(onDelayed).catch(() => null));\n  }\n\n  saveAs"),
    ("(onDelayed) => store.recover(onDelayed));\n  }\n\n  saveAs",
     "(onDelayed) => store.recover(onDelayed).then((value) => value, () => null));\n  }\n\n  saveAs"),
    ("    if (store.listing !== \"damaged\") return;\n",
     "    if (store.listing !== \"damaged\") return;\n    try { store.refresh(); } catch { return; }\n"),
    ("(onDelayed) => store.remove(preset.name, onDelayed), {",
     "async (onDelayed) => await store.remove(preset.name, onDelayed), {"),
    ("(onDelayed) => store.apply(preset.name, onDelayed), {",
     "(onDelayed) => store.apply(preset.name, onDelayed).catch((error) => {"
     " throw error?.code === \"busy\" ? new TypeError(\"busy\") : error; }), {"),
    ("        } else if (outcome === \"unconfirmed\") {",
     "        } else if (result instanceof bridge.BridgeTransportError) {"),
    # A text or the table outside OUTCOMES.
    ("    if (status.busy || store.listing !== \"ready\") return;\n",
     "    if (status.busy || store.listing !== \"ready\") return;\n    stateLine.title = NOT_CHANGED;\n"),
    ("    if (status.busy || store.listing !== \"ready\") return;\n",
     "    if (status.busy || store.listing !== \"ready\") return;\n    stateLine.title = OUTCOMES.save.saved({}, preset);\n"),
    ("const NOT_CONFIRMED = \"Could not confirm; the list shows what is saved.\";",
     "const NOT_CONFIRMED = \"Could not confirm; the list shows what is saved. \";"),
])
def test_presets_owner_scan_finds_each_seeded_violation(old: str, new: str) -> None:
    source = (PROJECT_ROOT / ASSET_ROOT / "presets.js").read_text(encoding="utf-8").replace("\r\n", "\n")
    assert source.count(old) == 1, old
    assert _owner_violations(source.replace(old, new)) != []