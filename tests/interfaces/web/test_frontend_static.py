"""Static invariants over the exact wheel-shipped frontend file set."""

from __future__ import annotations
from namisync.workflows import RecallSummary

import json
import hashlib
import re
import shutil
import subprocess
import zipfile
from collections import Counter
from graphlib import TopologicalSorter
from html.parser import HTMLParser
from pathlib import Path

import pytest

from tests.conftest import BuiltWheel

import _frontend_test_support as frontend_support
import _text_gate as text_gate
from _command_catalog import assert_browser_command_policy
from _review_fixtures import inventory_probe_fixture
from _tree_window_fixture import (
    TREE_WINDOW_FIXTURE_SCHEMA,
    TreeWindowFixture,
)

from namisync.core.evidence import RecordingStatus
from namisync.core.execution import TaskRecordingIssueReason
from namisync.core.session import Disposition, PhaseStatus, TERMINAL_STATES
from namisync.interfaces.web.commands import production_command_specs
from namisync.workflows.views import ResultCategory

from _frontend_test_support import (
    ASSET_ROOT, CLASS_TOKEN, REVIEW_SURFACE_PARTS, _node_executable, run_node_probe, shared_part_classes,
)


CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self'; "
    "img-src 'self' data:; connect-src 'none'; frame-src 'none'; "
    "object-src 'none'; base-uri 'none'; form-action 'none'"
)
PROJECT_ROOT = Path(__file__).parents[3]
_FORBIDDEN_ACTIVE_SINKS = (
    r"\b(?:innerHTML|outerHTML)\s*=",
    r"\.insertAdjacentHTML\s*\(",
    r"\bdocument\.write(?:ln)?\s*\(",
    r"\bsrcdoc\s*=",
    r"\bDOMParser\s*\(",
    r"\bcreateContextualFragment\s*\(",
    r"\.(?:href|src|style|cssText|on\w+)\s*=",
    r"\beval\s*\(",
    r"\bnew\s+Function\s*\(",
    r"\bset(?:Timeout|Interval)\s*\(\s*[\"']",
)


def _active_sink_hits(source: str) -> tuple[str, ...]:
    pattern_hits = tuple(
        pattern
        for pattern in _FORBIDDEN_ACTIVE_SINKS
        if re.search(pattern, source, re.IGNORECASE)
    )
    return pattern_hits + tuple(
        f"setAttribute:{name}" for name in _attribute_sink_hits(source)
    )


def _attribute_sink_hits(source: str) -> tuple[str, ...]:
    calls = re.findall(r"\.setAttribute\s*\(", source)
    fixed_names = re.findall(
        r"\.setAttribute\s*\(\s*['\"]([^'\"]+)['\"]\s*,",
        source,
    )
    if len(calls) != len(fixed_names):
        return ("dynamic-attribute-name",)
    allowed = {
        "aria-activedescendant", "aria-controls", "aria-labelledby",
        "aria-describedby", "role",
    }
    return tuple(name for name in fixed_names if name not in allowed)


def _javascript_frozen_array(source: str, name: str) -> tuple[str, ...]:
    match = re.search(
        rf"const {re.escape(name)} = Object\.freeze\((\[[\s\S]*?\])\);",
        source,
    )
    assert match is not None, name
    value = json.loads(re.sub(r",\s*]", "]", match.group(1)))
    assert isinstance(value, list)
    assert all(isinstance(item, str) for item in value)
    return tuple(value)


def test_browser_bridge_and_public_result_vocabularies_match_python_owners() -> None:
    source = (PROJECT_ROOT / ASSET_ROOT / "bridge.js").read_text(encoding="utf-8")
    expected = {
        "TERMINAL_STATES": tuple(item.value for item in TERMINAL_STATES),
        "RECORDING_STATES": tuple(item.value for item in RecordingStatus),
        "DISPOSITIONS": tuple(item.value for item in Disposition),
        "PHASE_STATES": tuple(item.value for item in PhaseStatus),
        "TASK_RECORDING_REASONS_V5": tuple(
            item.value for item in TaskRecordingIssueReason
        ),
        "RESULT_HEADLINES": tuple(item.value for item in ResultCategory),
        "RESULT_INTEGRITY_STATES": (
            "mismatch",
            "incomplete",
            "not-run",
            "modified",
            "missing",
            "baselined",
            "verified",
        ),
    }

    for name, values in expected.items():
        actual = _javascript_frozen_array(source, name)
        assert len(actual) == len(values)
        assert set(actual) == set(values)
    assert "const BRIDGE_SCHEMA_VERSION = 1;" in source
    assert "schema_version: BRIDGE_SCHEMA_VERSION" in source
    assert "response.schema_version !== BRIDGE_SCHEMA_VERSION" in source


def _javascript_frozen_set(source: str, name: str) -> tuple[str, ...]:
    match = re.search(
        rf"const {re.escape(name)} = Object\.freeze\(new Set\((\[[\s\S]*?\])\)\);",
        source,
    )
    assert match is not None, name
    value = json.loads(re.sub(r",\s*]", "]", match.group(1)))
    assert isinstance(value, list)
    assert all(isinstance(item, str) for item in value)
    return tuple(value)


class _DocumentAudit(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.in_head = False
        self.head_elements: list[tuple[str, dict[str, str | None]]] = []
        self.inline_event_attributes: list[str] = []
        self.script_sources: list[str | None] = []
        self.stylesheet_sources: list[str | None] = []
        self.in_script = False
        self.inline_script_text: list[str] = []

    def handle_starttag(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
    ) -> None:
        attributes = dict(attrs)
        if tag == "head":
            self.in_head = True
        elif self.in_head:
            self.head_elements.append((tag, attributes))
        self.inline_event_attributes.extend(
            name for name, _ in attrs if name.casefold().startswith("on")
        )
        if tag == "script":
            self.in_script = True
            self.script_sources.append(attributes.get("src"))
        elif tag == "link" and attributes.get("rel") == "stylesheet":
            self.stylesheet_sources.append(attributes.get("href"))

    def handle_endtag(self, tag: str) -> None:
        if tag == "head":
            self.in_head = False
        elif tag == "script":
            self.in_script = False

    def handle_data(self, data: str) -> None:
        if self.in_script and data.strip():
            self.inline_script_text.append(data)


def _wheel_assets(wheel: BuiltWheel) -> dict[str, str]:
    with zipfile.ZipFile(wheel.path) as archive:
        return {
            name.removeprefix(ASSET_ROOT): archive.read(name).decode("utf-8")
            for name in archive.namelist()
            if name.startswith(ASSET_ROOT) and not name.endswith("/")
        }


def test_shipped_page_has_exact_first_csp_and_no_inline_execution(
    built_wheel: BuiltWheel,
) -> None:
    assets = _wheel_assets(built_wheel)
    assert assets["index.html"].isascii()
    raw_csp = re.search(
        r'<head><meta http-equiv="Content-Security-Policy" content="([^"]+)">',
        assets["index.html"],
    )
    assert raw_csp is not None
    assert raw_csp.group(1) == CSP
    parser = _DocumentAudit()
    parser.feed(assets["index.html"])

    first_tag, first_attrs = parser.head_elements[0]
    assert first_tag == "meta"
    assert first_attrs == {
        "http-equiv": "Content-Security-Policy",
        "content": CSP,
    }
    csp_elements = [
        attrs
        for tag, attrs in parser.head_elements
        if tag == "meta"
        and (attrs.get("http-equiv") or "").casefold()
        == "content-security-policy"
    ]
    assert csp_elements == [first_attrs]
    assert parser.inline_event_attributes == []
    assert parser.inline_script_text == []
    assert parser.stylesheet_sources == [
        "/tokens.css",
        "/components.css",
        "/app.css",
    ]
    assert parser.script_sources == ["/app.js"]


def test_br_g_32_only_bridge_wrapper_references_pywebview(
    built_wheel: BuiltWheel,
) -> None:
    assets = _wheel_assets(built_wheel)
    references = {
        name for name, text in assets.items() if "window.pywebview" in text
    }

    assert references == {"bridge.js"}
    assert assets["bridge.js"].count("window.pywebview") == 1
    # Pin the shipped global access spellings, including the bootstrap handoffs.
    for name, text in assets.items():
        if not name.endswith(".js"):
            continue
        if name == "app.js":
            for receiver in ("installReadinessReceiver", "installAppearanceReceiver"):
                text, count = re.subn(rf"{receiver}\(\s*window\.chrome\.webview\b", "", text)
                assert count == 1
        if name == "bridge.js":
            assert text.count("globalThis.chrome?.webview") == 1
            text = text.replace("globalThis.chrome?.webview", "").replace("window.pywebview", "")
        if name == "legal_content.js":
            # Generated dependency notices name the runtime in JSON string values.
            text = re.sub(r'(?m)^ +"[a-z_]+": ".*",?\r?$', "", text)
        code = re.sub(r"(?m)^\s*//.*$", "", text)
        assert not re.search(r"\b(?:chrome|pywebview)\b", code), name


def test_setup_defaults_editor_preserves_dirty_fields_and_never_replays() -> None:
    node = _node_executable()
    assert node is not None, "Node.js is required for the Setup defaults witness"
    completed = run_node_probe(
        [str(node), str(PROJECT_ROOT / "tests/assets/settings_probe.mjs"),
         str(PROJECT_ROOT / ASSET_ROOT / "settings.js")], timeout=10,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert completed.stdout == "ok\n"
    assert completed.stderr == ""


def test_about_notices_keep_reviewed_text_and_modal_lifecycle(built_wheel: BuiltWheel) -> None:
    node = _node_executable()
    assert node is not None, "Node.js is required for the About notice witness"
    completed = run_node_probe(
        [str(node), str(PROJECT_ROOT / "tests/assets/about_probe.mjs"),
         str(PROJECT_ROOT / ASSET_ROOT / "about.js"),
         str(PROJECT_ROOT / ASSET_ROOT / "legal_content.js")], timeout=10,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert completed.stderr == ""
    content = json.loads(completed.stdout)
    license_bytes = (PROJECT_ROOT / "LICENSE").read_bytes()
    assert content["license"]["text"] == license_bytes.decode("utf-8")
    assert content["license"]["sha256"] == hashlib.sha256(license_bytes).hexdigest()
    assert _wheel_assets(built_wheel)["legal_content.js"] == (PROJECT_ROOT / ASSET_ROOT / "legal_content.js").read_bytes().decode("utf-8")
    # Reviewed upstream notice texts, including embedded libraries and source headers.
    expected = {
        "pywebview": "4a988dd3598832cd3653de20dc33cb677d0fb53ab5551c879ca31280ae653675",
        "pythonnet": "e1dc3a6ff017a6800dc27a7220500f512b95fbcd996d38ebbbff85c693245369",
        "Python.NET contributors": "65a13631f078bed51e9a4033dea257e57a7f23097f3003b1ce1ba1c8a9136c93",
        "bottle": "af150257b1f7cce92b6207854f2e8f90ea9ae52d7cac758d13a47bd12e2a2443",
        "xxhash": "b76e99529f3e47372029e11914a8f4b95d6313463ed5a1a5c9afe96c3e015114",
        "typing_extensions": "3b2f81fe21d181c499c59a256c8e1968455d6689d269aa85373bfb6af41da3bf",
        "clr_loader": "dd6bdca10cdc3b24c6b0b6cef5fd611b7feb6917f127833283ddcdb310d3b453",
        "cffi": "5ba24ddc57067f9249add644c3afc41a5d6dc37e23433ef759d95df370b0af63",
        "pycparser": "0c846399369ea76ddd7b5c44fe6d16497415fcf015f5cbb508c24bf98b81c5b1",
        "proxy_tools": "a428fb8a2e762af3eb0a6edbbb88e9b42ccfee80fd9b423958bcacf9b9abbfe4",
        "xxHash library": "6ffedbc0f7878612d2b23589f1ff2ab15633e1df7963a5d9fc750ec5500c7e7a",
        "libffi notices in CFFI Windows sources": "6d2acfac1e3ff1e422964109de1073289691964cfbd92e314a9f90280620eb01",
        "Microsoft WebView2 SDK": "0af8f1b807512aae39c2ac1aa4d0cae65cabecb6fd554b8439a5162a0d6eca55",
        "Microsoft WebView2 SDK third-party notices": "106423785c5b7eba0a8e61d1837f2132e9c828e20ad530f565d981c1df60dd90",
        "Fluent UI System Icons": "69bc45dc42b9acb96a69823adbc6ae538374e3c0bde169b855b32c48eaaef52f",
        "Fluent UI theme tokens": "1434c6b2a8417d41e4db20ff3b772888e66a0069e20d928f83fa1390f44758c7",
        "domJSON": "9876c56a0a754e788f8bd7bc683e52ccf79b7a8eae05799407fffa798fc8f272",
        "Native Promise Only": "87c815bfd1dc02ac37eb5593290e245b5dc1de6be1e0dbd00b18dcd2ed3523f6",
        "Symbol-ES6": "24efa6399810650b5b060a735e2b6cb5d8657aaa507fe92a4bed1be8a1107167",
    }
    records = content["acknowledgements"]["notices"]
    assert {record["name"]: hashlib.sha256(record["text"].encode("utf-8")).hexdigest() for record in records} == expected
    assert len(records) == len(expected)
    assert all(record["sha256"] == expected[record["name"]] and record["version"] and record["source"].startswith("https://") for record in records)


_COMMAND_MODULES = "task_commands setup_commands session_commands"
_REVIEW_WRITERS = {"app.js", *(f"{name}.js" for name in _COMMAND_MODULES.split())}


def _direction_exceptions(imports: dict[str, list[str]]) -> set[tuple[str, str]]:
    roles = {
        "composition": "app navigation",
        "command": _COMMAND_MODULES,
        "receiver": "appearance readiness",
        "bridge": "bridge",
        "state": "task_record task_status",
        "shared": "causes format read_token legal_content row_highlight",
        "component": (
            "about data_table execution_confirmation file_row filter_menu icons integrity "
            "inventory_review panels plan plan_review presets rail render review_details "
            "review_status review_surface review_toolbar row_menu settings setup "
            "table_columns table_controller theme view_selector"
        ),
    }
    role = {f"{name}.js": key for key, names in roles.items() for name in names.split()}
    assert role.keys() == imports.keys()
    allowed = {
        "composition": {"receiver", "component", "command", "state", "shared", "composition"},
        "command": {"bridge", "state", "shared", "command"},
        "component": {"component", "state", "shared"},
        "state": {"state", "shared"},
        "receiver": {"shared"},
        "bridge": {"shared"},
        "shared": {"shared"},
    }
    graph = {name: [path.removeprefix("./") for path in paths] for name, paths in imports.items()}
    TopologicalSorter(graph).prepare()
    return {
        (name, target)
        for name, targets in graph.items()
        for target in targets
        if target == "app.js" or role[target] not in allowed[role[name]]
    }


def test_modules_use_only_local_explicit_js_imports(
    built_wheel: BuiltWheel,
) -> None:
    assets = _wheel_assets(built_wheel)
    modules = {
        name: re.sub(r"/\*[\s\S]*?\*/|(?m:^\s*//.*$)", " ", text)
        for name, text in assets.items()
        if name.endswith(".js")
    }
    imports = {
        name: re.findall(r"\b(?:from|import)\s*[\"']([^\"']+)[\"']", text)
        for name, text in modules.items()
    }
    assert all(not re.search(r"\bimport\s*\(", text) for text in modules.values())
    assert _direction_exceptions(imports) == {
        ("app.js", "bridge.js"),  # S8 startup and bulk controls
        ("presets.js", "bridge.js"),  # S7 createPresetsStore and failure classification
        ("settings.js", "bridge.js"),  # S8 installSetupDefaults
        ("theme.js", "bridge.js"),  # S8 installThemeSelector
    }
    assert imports == {
        "app.js": [
            "./bridge.js",
            "./readiness.js",
            "./appearance.js",
            "./theme.js",
            "./settings.js",
            "./about.js",
            "./execution_confirmation.js",
            "./panels.js",
            "./rail.js",
            "./view_selector.js",
            "./task_status.js",
            "./task_record.js",
            "./read_token.js",
            "./navigation.js",
            "./render.js",
            "./causes.js",
            "./task_commands.js",
            "./setup_commands.js",
            "./session_commands.js",
        ],
        "appearance.js": [],
        "about.js": ["./legal_content.js", "./render.js"],
        "legal_content.js": [],
        "bridge.js": ["./causes.js"],
        "causes.js": [],
        "execution_confirmation.js": ["./render.js"],
        "file_row.js": [],
        "icons.js": [],
        "integrity.js": ["./file_row.js", "./icons.js", "./render.js"],
        "panels.js": ["./task_record.js", "./render.js", "./setup.js", "./plan_review.js", "./inventory_review.js"],
        "filter_menu.js": ["./icons.js", "./render.js"],
        "format.js": [],
        "row_menu.js": ["./render.js"],
        "inventory_review.js": ["./task_record.js", "./task_status.js", "./icons.js", "./data_table.js", "./integrity.js", "./review_surface.js", "./format.js", "./render.js", "./causes.js"],
        "plan.js": ["./file_row.js", "./integrity.js", "./render.js"],
        "table_columns.js": [],
        "table_controller.js": [],
        "plan_review.js": ["./task_record.js", "./data_table.js", "./plan.js", "./icons.js", "./review_surface.js", "./format.js", "./render.js", "./task_status.js", "./causes.js"],
        "rail.js": ["./task_record.js", "./icons.js", "./render.js", "./causes.js", "./task_status.js"],
        "task_status.js": ["./task_record.js", "./format.js", "./causes.js"],
        "task_record.js": ["./read_token.js"],
        "task_commands.js": ["./bridge.js", "./task_record.js", "./task_status.js", "./causes.js"],
        "setup_commands.js": ["./bridge.js", "./causes.js", "./task_record.js", "./task_commands.js"],
        "session_commands.js": ["./bridge.js", "./task_record.js", "./task_status.js", "./task_commands.js", "./causes.js"],
        "navigation.js": ["./read_token.js"],
        "read_token.js": [],
        "readiness.js": [],
        "render.js": [],
        "setup.js": ["./icons.js", "./render.js", "./causes.js", "./data_table.js", "./presets.js"],
        "presets.js": ["./bridge.js", "./icons.js", "./render.js", "./data_table.js", "./read_token.js"],
        "settings.js": ["./bridge.js", "./render.js"],
        "theme.js": ["./bridge.js", "./render.js"],
        "data_table.js": ["./icons.js", "./render.js", "./row_highlight.js", "./table_columns.js", "./table_controller.js"],
        "row_highlight.js": [],
        "view_selector.js": ["./render.js"],
        "review_details.js": ["./render.js"],
        "review_toolbar.js": ["./filter_menu.js", "./icons.js", "./render.js"],
        "review_status.js": ["./task_record.js", "./task_status.js", "./icons.js", "./render.js", "./causes.js"],
        "review_surface.js": ["./review_status.js", "./review_toolbar.js", "./review_details.js", "./row_menu.js", "./render.js"],
    }
    assert all(
        value.startswith("./") and value.endswith(".js")
        for values in imports.values()
        for value in values
    )
    assert all("innerHTML" not in text for text in assets.values())


# M2-A6a: Plan and Inventory build their review chrome only through
# review_surface.js. A page imports the surface, its own cell or row module and
# the neutral helpers below; it assigns no role, observes no resize, listens
# for no keydown and uses no class a shared part owns. M2-A6b moved the last
# table sites behind the shared data table.
_PAGE_CELL_MODULES = {"plan_review.js": "./plan.js", "inventory_review.js": "./integrity.js"}
_PAGE_NEUTRAL_IMPORTS = {
    "./format.js": "pure byte and date formatting",
    "./render.js": "inert text rendering and path formatting; builds no chrome",
    "./icons.js": "icon element factory for page-supplied buttons",
    "./task_status.js": "read-only projections of task state into wording, progress and controls",
    "./task_record.js": "pure accessors over the task record; builds no chrome",
    "./data_table.js": "the shared data table, which owns its header row, body window, column sizing and row travel",
    "./causes.js": "the cause table and its wording; builds no chrome",
}
_PAGE_FORBIDDEN = {
    "role": re.compile(r"[\"'`]role[\"'`]|\.role\s*=|\brole\s*:|[{,]\s*role\s*[,}]"),
    "keydown": re.compile(r"[\"'`]keydown[\"'`]|\bonkeydown\b"),
    "ResizeObserver": re.compile(r"ResizeObserver"),
}


def _normalized_js(source: str) -> str:
    """Decode escapes, join adjacent string pieces and collapse whitespace."""
    source = re.sub(r"\\u\{([0-9a-fA-F]+)\}", lambda match: chr(int(match[1], 16)), source)
    source = re.sub(r"\\u([0-9a-fA-F]{4})", lambda match: chr(int(match[1], 16)), source)
    source = re.sub(r"\\x([0-9a-fA-F]{2})", lambda match: chr(int(match[1], 16)), source)
    source = re.sub(r"([\"'`])\s*\+\s*\1", "", source)
    return re.sub(r"\s+", " ", source)


def _page_chrome_violations(page: str, source: str, owned_classes: frozenset[str]) -> list[str]:
    text = _normalized_js(source)
    violations = []
    imports = [
        first or second
        for first, second in re.findall(r"\bfrom\s*[\"'`]([^\"'`]+)[\"'`]|\bimport\s*[\"'`]([^\"'`]+)[\"'`]", text)
    ]
    allowed = {"./review_surface.js", _PAGE_CELL_MODULES[page], *_PAGE_NEUTRAL_IMPORTS}
    violations += [f"import {value}" for value in imports if value not in allowed]
    if re.search(r"\bimport\s*\(", text):
        violations.append("dynamic import")
    for kind, pattern in _PAGE_FORBIDDEN.items():
        violations += [f"{kind}: {text[max(0, match.start() - 40):match.end() + 40]!r}" for match in pattern.finditer(text)]
    violations += [f"shared class {name}" for name in sorted(set(CLASS_TOKEN.findall(text)) & owned_classes)]
    return violations


def test_review_pages_build_chrome_only_through_the_surface(built_wheel: BuiltWheel) -> None:
    assets = _wheel_assets(built_wheel)
    owned = shared_part_classes(assets)
    assert {"nami-plan-review__details-toggle", "nami-row-menu", "nami-filter-menu__popup"} <= owned
    assert {page: _page_chrome_violations(page, assets[page], owned) for page in _PAGE_CELL_MODULES} == {
        page: [] for page in _PAGE_CELL_MODULES
    }


@pytest.mark.parametrize("page", sorted(_PAGE_CELL_MODULES))
@pytest.mark.parametrize("mutation", (
    'import { createReviewStatus } from "./review_status.js";',
    'import "./row_menu.js";',
    'const late = import("./review_toolbar.js");',
    'export { createViewSelector } from "./view_selector.js";',
    'node.setAttribute("role", "button");',
    "node.setAttribute('ro' + 'le', 'button');",
    'node["role"] = "button";',
    "Object.assign(node, { role: 'button' });",
    "Object.assign(node, { role });",
    "Object.assign(node, { id, role, hidden });",
    'node.addEventListener("keydown", () => {});',
    "node.addEventListener(`key\\x64own`, () => {});",
    "node.onkeydown = () => {};",
    "new ResizeObserver(() => {});",
    "new window.ResizeObserver(() => {});",
    "new globalThis.ResizeObserver(() => {});",
    "const { ResizeObserver: Observer } = window;",
    'new window["ResizeObserver"](() => {});',
    "new window['Resize\\u004fbserver'](() => {});",
    'node.className = "nami-plan-review__details-toggle";',
    'node.classList.add("nami-plan-review__toolbar");',
    'node.className = "nami-menu nami-row-menu";',
    'node.classList.add("nami-filter-menu__popup");',
), ids=lambda value: value[:48])
def test_review_page_chrome_check_rejects_each_forbidden_kind(page: str, mutation: str) -> None:
    root = PROJECT_ROOT / ASSET_ROOT
    owned = shared_part_classes({part: (root / part).read_text(encoding="utf-8") for part in REVIEW_SURFACE_PARTS})
    source = (root / page).read_text(encoding="utf-8")
    assert _page_chrome_violations(page, source, owned) == []
    assert _page_chrome_violations(page, f"{source}\n{mutation}\n", owned) != []


# M2-A13b gate, static layer: shipped assets decide nothing by comparing text.
# text_gate_allowed.json lists every current site: "ratchet" entries carry a
# design class (A text decides state, D DOM text read back, E render
# memoization), and "exceptions" names the one wire-envelope exception with its
# sites. The list must equal the scan, so a new site and a stale entry both
# fail. Entries name a file, a rule and a normalized source anchor with its
# count, not a line number. Holder presence and copies are the runtime layer's
# (step 7).
_TEXT_GATE_ALLOWED = PROJECT_ROOT / "tests" / "assets" / "text_gate_allowed.json"
_TEXT_GATE_CLASSES = frozenset({"A", "D", "E"})


def _text_gate_allowed() -> Counter[tuple[str, str, str]]:
    document = json.loads(_TEXT_GATE_ALLOWED.read_text(encoding="utf-8"))
    assert set(document) == {"exceptions", "ratchet"}, document.keys()
    sites = []
    for exception in document["exceptions"]:
        assert set(exception) == {"name", "file", "reason", "sites"} and exception["reason"], exception
        sites += [{**site, "file": exception["file"]} for site in exception["sites"]]
    for entry in document["ratchet"]:
        assert set(entry) == {"file", "rule", "anchor", "count", "class", "reason"}, entry
        assert entry["class"] in _TEXT_GATE_CLASSES and entry["reason"], entry
        sites.append(entry)
    allowed: Counter[tuple[str, str, str]] = Counter()
    for site in sites:
        assert site["rule"] in text_gate.RULES and isinstance(site["count"], int) and site["count"] > 0, site
        key = (site["file"], site["rule"], site["anchor"])
        assert key not in allowed, f"duplicate text gate entry {key}"
        allowed[key] = site["count"]
    return allowed


def _source_assets() -> dict[str, str]:
    root = PROJECT_ROOT / ASSET_ROOT
    return {path.name: path.read_text(encoding="utf-8") for path in sorted(root.glob("*.js"))}


RETIRED_ASSET_NAMES = (
    "railFull", "freedTaskSlots", "railFullShownAt", "executionControlState",
    # M2-A13b step 11 F1: client counters replaced by read tokens or detail identity.
    "taskMutationRevision", "setupRevision", "detailRevision", "planDetailRevision",
    # F2: the page view and each task's work pane.
    "navigationRevision", "paneRevision",
    # F3: review action, window request, highlight run and Follow read generations.
    "actionRevision", "windowRequestRevision", "highlightGeneration", "followGeneration",
    # F4: review load attempts, Inventory invalidation and the table read demands.
    "reviewRevision", "inventoryRevision", "inventoryInvalidationRevision", "inventoryOverlayRevision",
    "executionWindowDirtyRevision", "demandRevision",
    # M2-A13c step 6: review loads, their recovery and search flush, now the review read owner's.
    "loadPlanReview", "loadInventoryReview", "recoverReviewView", "flushShownPlanSearch", "loadSelectedPlanReview",
    # M2-B15 B2: a retired highlight receipt is a base unless it is a conflict.
    "highlightNamedReceipt",
)

# M2-A13b step 11 ratchet: every client increment of a counter-named value
# (`++x`, `x++`, `x += 1`, `x + 1`, `(x ?? 0) + 1`, where x's last name ends in
# revision, generation, epoch or version, any case) must be listed here by
# asset and exact lvalue with a reason. A new site and a stale entry both fail.
# Families F1-F4 are done: every client staleness counter is a read token, and
# only the kept counters and the Setup non-goals remain.
# Limit: the scan sees only those forms on a named lvalue; a counter stepped
# by another amount, through a helper, or under a name without those
# suffixes is invisible to it.
COUNTER_INCREMENTS = {
    # Kept: not client staleness counters for A13b.
    ("app.js", "previous.version"): "kept: counts arrow presses queued on a highlight step and is read as a count (> 0)",
    ("table_controller.js", "generation"): "kept: the data table's own window request generation (user decision)",
    ("bridge.js", "task.epoch"): "kept: bridge drain transport epoch (user decision)",
    ("bridge.js", "task.releaseEpoch"): "kept: bridge release transport epoch (user decision)",
    ("theme.js", "generation"): "kept: theme selector transport generation (user decision)",
    ("readiness.js", "revision"): "kept: readiness receiver revision, compared by its waiters",
    # Setup non-goals (A13b non-goals: Setup form internals).
    ("app.js", "form.revision"): "Setup non-goal: form edits",
    ("setup_commands.js", "form.revision"): "Setup non-goal: clearing a lapsed folder choice on refusal",
    ("app.js", "form.source.revision"): "Setup non-goal: source field edits",
    ("app.js", "row.revision"): "Setup non-goal: batch row edits",
    ("app.js", "row.admissionRevision"): "Setup non-goal: batch row admission",
    ("app.js", "pageBatch.generation"): "Setup non-goal: batch runs",
    ("app.js", "defaultSetupRevision"): "Setup non-goal: default Setup reads",
    ("app.js", "recentPairProbeRevision"): "Setup non-goal: recent pair probes",
}
_COUNTER_LVALUE = r"[A-Za-z_$][\w$]*(?:\??\.[A-Za-z_$][\w$]*)*"
_COUNTER_INCREMENT_FORMS = tuple(re.compile(pattern) for pattern in (
    rf"\+\+\s*({_COUNTER_LVALUE})",
    rf"({_COUNTER_LVALUE})\s*\+\+",
    rf"({_COUNTER_LVALUE})\s*\+=\s*1\b",
    rf"({_COUNTER_LVALUE})\s*\+\s*1\b",
    rf"\(\s*({_COUNTER_LVALUE})\s*\?\?\s*0\s*\)\s*\+\s*1\b",
))
_COUNTER_SUFFIX = re.compile(r"(?:revision|generation|epoch|version)$", re.IGNORECASE)


def _retired_names_present(sources: dict[str, str]) -> set[tuple[str, str]]:
    return {(name, word) for name, source in sources.items() for word in RETIRED_ASSET_NAMES if word in source}


def _counter_increment_sites(sources: dict[str, str]) -> set[tuple[str, str]]:
    return {
        (name, match[1])
        for name, source in sources.items()
        for form in _COUNTER_INCREMENT_FORMS
        for match in form.finditer(source)
        if _COUNTER_SUFFIX.search(match[1])
    }


def test_retired_page_state_names_are_absent_from_shipped_assets() -> None:
    assert _retired_names_present(_source_assets()) == set(), "retired page state names are back in the assets"


def test_counter_increments_match_their_allowlist_exactly() -> None:
    found = _counter_increment_sites(_source_assets())
    assert all(reason for reason in COUNTER_INCREMENTS.values())
    assert (found - set(COUNTER_INCREMENTS), set(COUNTER_INCREMENTS) - found) == (set(), set()), (
        "unlisted holds new counter increments (use a read_token.js slot); stale holds entries to remove")


@pytest.mark.parametrize(("mutation", "site"), (
    ("taskMutationRevision += 1;", "taskMutationRevision"),
    ("const request = ++task.attempts.start.setupRevision;", "task.attempts.start.setupRevision"),
    ("review.planDetailRevision = (review.planDetailRevision ?? 0) + 1;", "review.planDetailRevision"),
    ("review.loadGeneration++;", "review.loadGeneration"),
    ("task.review.viewEpoch = task.review.viewEpoch + 1;", "task.review.viewEpoch"),
    ("intent.Version += 1;", "intent.Version"),
), ids=lambda value: value[:40])
def test_counter_ratchet_rejects_each_increment_form(mutation: str, site: str) -> None:
    sources = _source_assets()
    sources["app.js"] += f"\n{mutation}\n"
    assert _counter_increment_sites(sources) - set(COUNTER_INCREMENTS) == {("app.js", site)}


def test_counter_ratchet_rejects_a_reintroduced_name_and_a_stale_entry() -> None:
    sources = _source_assets()
    reintroduced = {**sources, "app.js": sources["app.js"] + "\nlet taskMutationRevision = 0;\n"}
    assert _retired_names_present(reintroduced) == {("app.js", "taskMutationRevision")}
    stale = {**sources, "app.js": sources["app.js"].replace("++defaultSetupRevision", "defaultSetupRevision")}
    assert set(COUNTER_INCREMENTS) - _counter_increment_sites(stale) == {("app.js", "defaultSetupRevision")}


# M2-A13c step 6: one review read owner. Every name or member that starts a
# review load, settles its outcome, writes a loading flag or renews a load slot
# may appear only at the sites listed here, by asset, enclosing top-level
# declaration and exact count, so a new start or outcome cannot be written
# without editing the owner and this table. Comments are ignored; strings are
# scanned, so bracket access with any quote style counts.
# Limits: a destructuring parameter (`({ read }) => ...`), a nested destructuring
# pattern and a spelling built at run time are invisible; regex literals are
# not tokenized.
_JS_QUOTE = r"""["'`]"""
_JS_DECLARATION = re.compile(
    r"^(?:export\s+)?(?:async\s+)?(?:function\s*\*?\s*|const\s+|let\s+|class\s+)([A-Za-z_$][\w$]*)|^(import)\b",
    re.MULTILINE)
_JS_STRING_OR_COMMENT = re.compile(
    r"""("(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|`(?:\\.|[^`\\])*`)|(//[^\n]*|/\*[\s\S]*?\*/)""")
# name: (pattern, assets scanned (None for all), {(asset, enclosing declaration): count})
REVIEW_READ_SITES = {
    "runReviewRead": (r"\brunReviewRead\b", None,
                      {("app.js", "requestReviewRead"): 1, ("app.js", "runReviewRead"): 1}),
    "readPlanReview": (r"\breadPlanReview\b", None,
                       {("app.js", "PLAN_SURFACE"): 1, ("app.js", "readPlanReview"): 1}),
    "readInventoryReview": (r"\breadInventoryReview\b", None,
                            {("app.js", "INVENTORY_SURFACE"): 1, ("app.js", "readInventoryReview"): 1}),
    # Table and detail reads are other owners' members of the same name.
    "read member": (rf"\.\s*read\b|\[\s*{_JS_QUOTE}read{_JS_QUOTE}\s*\]", _REVIEW_WRITERS,
                    {("app.js", "runReviewRead"): 1, ("app.js", "createTableReadOwner"): 1,
                     ("app.js", "readReviewDetail"): 1}),
    "outcome member": (rf"\.\s*outcome\b|\[\s*{_JS_QUOTE}outcome{_JS_QUOTE}\s*\]", _REVIEW_WRITERS,
                       {("app.js", "requestReviewRead"): 1, ("app.js", "runReviewRead"): 2}),
    "viewUnavailable": (r"\bviewUnavailable\b", None,
                        {("app.js", "viewUnavailable"): 1, ("app.js", "PLAN_SURFACE"): 3,
                         ("app.js", "INVENTORY_SURFACE"): 2}),
    "openPlanView": (r"\bopenPlanView\b", None,
                     {("app.js", "import"): 1, ("app.js", "readPlanReview"): 1, ("bridge.js", "openPlanView"): 2}),
    # A selection conflict rereads the publication in place under its own
    # action; it is not a review load and holds no loading flag.
    "openInventoryView": (r"\bopenInventoryView\b", None,
                          {("app.js", "import"): 1, ("app.js", "readInventoryReview"): 1,
                           ("app.js", "replaceInventoryPublication"): 1, ("bridge.js", "openInventoryView"): 2}),
    "cancelReviewRead": (r"\bcancelReviewRead\b", None,
                         {("app.js", "cancelReviewRead"): 1, ("app.js", "adoptTask"): 1,
                          ("app.js", "acceptTaskUpdate"): 1, ("app.js", "prepareClose"): 1}),
    # A destructured read or outcome member would hide from the member scan.
    "read or outcome destructuring": (r"\{[^{}]*\b(?:read|outcome)\b[^{}]*\}\s*=(?!=)", None, {}),
    "loading flag write": (
        rf"(?:\.\s*|\[\s*{_JS_QUOTE})(?:reviewLoading|inventoryLoading){_JS_QUOTE}?\s*\]?\s*(?:\|\||&&|\?\?)?=(?!=)"
        rf"|\b(?:reviewLoading|inventoryLoading){_JS_QUOTE}?\s*:", None,
        {("app.js", "runReviewRead"): 4, ("app.js", "cancelReviewRead"): 2, ("task_record.js", "createTaskRecord"): 2}),
    # Any load slot use but a token read.
    "load slot": (r"\b(?:reviewLoad|inventoryLoad)\b(?!\s*\.\s*token\b)", None,
                  {("app.js", "readPlanReview"): 1, ("app.js", "readInventoryReview"): 2,
                   ("app.js", "cancelReviewRead"): 2, ("app.js", "refreshExecutionWindow"): 2,
                   ("task_record.js", "createTaskRecord"): 2}),
    "view_unavailable": (rf"\bcause\(\s*{_JS_QUOTE}view_unavailable{_JS_QUOTE}", None,
                         {("app.js", "viewUnavailable"): 1}),
    "plan_unavailable": (rf"\bcause\(\s*{_JS_QUOTE}plan_unavailable{_JS_QUOTE}", None,
                         {("app.js", "PLAN_SURFACE"): 1}),
    "inventory_unavailable": (rf"\bcause\(\s*{_JS_QUOTE}inventory_unavailable{_JS_QUOTE}", None,
                              {("app.js", "INVENTORY_SURFACE"): 1}),
    "review_unavailable": (rf"\bcause\(\s*{_JS_QUOTE}review_unavailable{_JS_QUOTE}", None,
                           {("app.js", "PLAN_SURFACE"): 1}),
}


def _js_code(source: str) -> str:
    return _JS_STRING_OR_COMMENT.sub(lambda match: match[0] if match[1] else re.sub(r"[^\n]", " ", match[0]), source)


def _js_enclosing(source: str, index: int) -> str:
    name = "<top>"
    for match in _JS_DECLARATION.finditer(source):
        if match.start() > index:
            break
        name = match[1] or match[2]
    return name


def _review_read_owner_violations(sources: dict[str, str], table: dict = REVIEW_READ_SITES) -> list[str]:
    code = {name: _js_code(source) for name, source in sources.items()}
    violations = []
    for label, (pattern, assets, expected) in table.items():
        found: Counter[tuple[str, str]] = Counter(
            (name, _js_enclosing(source, match.start()))
            for name, source in code.items() if assets is None or name in assets
            for match in re.finditer(pattern, source))
        if found != Counter(expected):
            violations.append(f"{label}: {sorted((found - Counter(expected)).items())} extra, "
                              f"{sorted((Counter(expected) - found).items())} missing")
    return violations


def test_review_reads_start_and_settle_only_through_their_owner() -> None:
    assert _review_read_owner_violations(_source_assets()) == []


@pytest.mark.parametrize(("caller", "mutation", "label"), (
    ("selectTask", "void readPlanReview(task);", "readPlanReview"),
    ("selectTask", "void openPlanView(task.id);", "openPlanView"),
    ("selectTask", "const open = openPlanView; void open(task.id);", "openPlanView"),
    ("replaceInventoryPublication", "void openInventoryView(task.id);", "openInventoryView"),
    ("selectTask", 'void runReviewRead(PLAN_SURFACE, task, "user");', "runReviewRead"),
    ("selectTask", "void PLAN_SURFACE.read(task, {});", "read member"),
    ("selectTask", "const s = PLAN_SURFACE; void s.read(task, {});", "read member"),
    ("selectTask", "const r = INVENTORY_SURFACE.read; void r(task, {});", "read member"),
    ("selectTask", 'void PLAN_SURFACE["read"](task, {});', "read member"),
    ("selectTask", 'PLAN_SURFACE.outcome(task, "failed");', "outcome member"),
    ("selectTask", "if (task.review.review) task.review.review.reload = viewUnavailable();", "viewUnavailable"),
    ("switchTaskPane", 'task.causes.inventoryError = cause("inventory_unavailable");', "inventory_unavailable"),
    ("selectTask", "task.causes.error = cause('plan_unavailable');", "plan_unavailable"),
    ("selectTask", "task.causes.error = cause(`view_unavailable`);", "view_unavailable"),
    ("switchTaskPane", "task.review.reviewLoading = false;", "loading flag write"),
    ("selectTask", "Object.assign(task.review, { reviewLoading: false });", "loading flag write"),
    ("selectTask", "task.review['inventoryLoading'] = false;", "loading flag write"),
    ("switchTaskPane", "task.review.inventoryLoad.renew();", "load slot"),
    ("selectTask", 'task.review["inventoryLoad"].renew();', "load slot"),
    ("selectTask", "const load = task.review.reviewLoad; load.renew();", "load slot"),
    ("selectTask", "cancelReviewRead(PLAN_SURFACE, task);", "cancelReviewRead"),
    ("selectTask", 'task.review.review.reload = { source: "view", message: cause("review_unavailable") };',
     "review_unavailable"),
    ("selectTask", "task.review.review.reload = { source: 'view', message: cause('review_unavailable') };",
     "review_unavailable"),
    ("selectTask", "task.review.reviewLoading ||= true;", "loading flag write"),
    ("selectTask", "task.review.inventoryLoading &&= false;", "loading flag write"),
    ("selectTask", 'task.review["reviewLoading"] ??= false;', "loading flag write"),
    ("selectTask", "const { read } = PLAN_SURFACE; void read(task, {});", "read or outcome destructuring"),
    ("selectTask", "const { outcome: settle } = INVENTORY_SURFACE; settle(task);", "read or outcome destructuring"),
), ids=lambda value: value[:40])
def test_review_read_owner_scan_flags_each_bypass(caller: str, mutation: str, label: str) -> None:
    sources = _source_assets()
    anchor = re.search(rf"^(?:async )?function {caller}\(.*\{{\n", sources["app.js"], re.MULTILINE)
    assert anchor is not None
    sources["app.js"] = f"{sources['app.js'][:anchor.end()]}  {mutation}\n{sources['app.js'][anchor.end():]}"
    violations = _review_read_owner_violations(sources)
    assert [violation.split(":")[0] for violation in violations] == [label], violations


# M2-A13c review action helper: a renew retires the flow holding a review's
# action, and that flow clears its pending marker only under its own token, so
# renewReviewAction, which settles the marker, is the one place a review's
# action (or any slot named action) is renewed. A review's action slot is made
# only with a new review, never assigned to one. Same scan as REVIEW_READ_SITES;
# a slot aliased to another name (`const { action: a } = review; a.renew()`) is
# invisible.
_JS_ACTION = rf"(?:\baction\b|\[\s*{_JS_QUOTE}action{_JS_QUOTE}\s*\])"
REVIEW_ACTION_SITES = {
    "action renew": (rf"{_JS_ACTION}\s*(?:\??\.\s*renew\b|(?:\?\.)?\[\s*{_JS_QUOTE}renew{_JS_QUOTE})", None,
                     {("app.js", "renewReviewAction"): 1}),
    "action assignment": (rf"(?:\.\s*action\b|\[\s*{_JS_QUOTE}action{_JS_QUOTE}\s*\])\s*=(?!=)", _REVIEW_WRITERS, {}),
    "action slot": (r"\baction\s*:\s*slot\(", _REVIEW_WRITERS,
                    {("app.js", "readInventoryReview"): 1, ("app.js", "readPlanReview"): 1}),
}


def test_review_actions_renew_only_through_their_owner() -> None:
    assert _review_read_owner_violations(_source_assets(), REVIEW_ACTION_SITES) == []


# The helper fails closed: a pending value it neither retires nor holds keeps
# its flow's action. Every literal written to a `pending` member, and every
# control name (a control's pending is its action name), must still be a key
# of its tables, so a new value is classified there before it ships.
def _js_expression_after(code: str, start: int) -> str:
    depth, index = 0, start
    while index < len(code):
        char = code[index]
        if char in "\"'`":
            index = _JS_STRING_OR_COMMENT.match(code, index).end()
            continue
        if char in "([{":
            depth += 1
        elif char in ")]}":
            depth -= 1
            if depth < 0:
                break
        elif char in ";," and depth == 0:
            break
        index += 1
    return code[start:index]


def _unclassified_pending_values(sources: dict[str, str]) -> set[str]:
    app = _js_code(sources["app.js"])
    retired = re.search(r"^const RETIRED_NOTICES = \{(.*?)^\};", app, re.MULTILINE | re.DOTALL)
    held = re.search(r"^const HELD_PENDING = \[(.*?)\];", app, re.MULTILINE | re.DOTALL)
    assert retired is not None and held is not None
    classified = set(re.findall(r"""^\s*(?:"([\w-]+)"|(\w+))\s*:|,\s*(?:"([\w-]+)"|(\w+))\s*:""",
                                retired[1], re.MULTILINE))
    known = {name for match in classified for name in match if name} | set(re.findall(r'"([\w-]+)"', held[1]))
    written = set()
    # The shell and commands write reviews. The pages' own pending fields are views of them.
    for name, source in ((name, _js_code(source)) for name, source in sources.items()):
        writes = rf"(?:\.\s*pending\b|\[\s*{_JS_QUOTE}pending{_JS_QUOTE}\s*\])\s*=(?!=)|\bpending\s*:|" \
            if name in _REVIEW_WRITERS else ""
        for match in re.finditer(rf"{writes}\btoggleAction\s*=(?!=)", source):
            expression = _js_expression_after(source, match.end())
            for literal in _JS_STRING_OR_COMMENT.finditer(expression):
                # A literal compared in a condition is not written.
                if literal[1] and not re.search(r"[=!]==?\s*$", expression[:literal.start()]):
                    written.add(literal[1][1:-1])
        written |= set(re.findall(rf"\bonControl\??\.?\(\s*{_JS_QUOTE}([^\"'`]*){_JS_QUOTE}", source))
    return written - known


def test_every_review_pending_value_is_classified_by_the_action_owner() -> None:
    assert _unclassified_pending_values(_source_assets()) == set()


@pytest.mark.parametrize(("mutation", "value"), (
    ('task.review.review.pending = "rename";', "rename"),
    ("Object.assign(task.review.review, { pending: 'refresh' });", "refresh"),
    ('task.review.review.pending = task.id ? "a" : `b`;', "a"),
))
def test_the_pending_classification_scan_flags_a_new_value(mutation: str, value: str) -> None:
    sources = _source_assets()
    anchor = re.search(r"^function selectTask\(.*\{\n", sources["app.js"], re.MULTILINE)
    assert anchor is not None
    sources["app.js"] = f"{sources['app.js'][:anchor.end()]}  {mutation}\n{sources['app.js'][anchor.end():]}"
    assert value in _unclassified_pending_values(sources)


def test_the_pending_classification_scan_follows_command_writers() -> None:
    sources = _source_assets()
    for name in ("task_commands", "setup_commands", "session_commands"):
        sources[f"{name}.js"] += f'\nreview.pending = "{name}";\n'
    assert _unclassified_pending_values(sources) == {"task_commands", "setup_commands", "session_commands"}


def test_a_new_control_name_is_flagged() -> None:
    sources = _source_assets()
    sources["review_status.js"] = sources["review_status.js"].replace('onControl("cancel")', 'onControl("stop")', 1)
    assert _unclassified_pending_values(sources) == {"stop"}


@pytest.mark.parametrize(("mutation", "label"), (
    ("task.review.review.action.renew();", "action renew"),
    ("task.review.inventoryReview?.action?.renew();", "action renew"),
    ('task.review.review["action"].renew();', "action renew"),
    ("task.review.review.action['renew']();", "action renew"),
    ("const action = task.review.review.action; action.renew();", "action renew"),
    ("const { action } = task.review.review; action.renew();", "action renew"),
    ('task.review.review.action = slot("review-action");', "action assignment"),
    ("Object.assign(task.review.review, { action: slot('review-action') });", "action slot"),
), ids=lambda value: value[:40])
def test_review_action_scan_flags_each_bypass(mutation: str, label: str) -> None:
    sources = _source_assets()
    anchor = re.search(r"^function selectTask\(.*\{\n", sources["app.js"], re.MULTILINE)
    assert anchor is not None
    sources["app.js"] = f"{sources['app.js'][:anchor.end()]}  {mutation}\n{sources['app.js'][anchor.end():]}"
    violations = _review_read_owner_violations(sources, REVIEW_ACTION_SITES)
    assert [violation.split(":")[0] for violation in violations] == [label], violations


# M2-B4: one navigation owner. navigation.js alone makes the view slot and
# holds the location (the page shown and the selected task), written only by
# its go(); app.js makes that one owner and reads it. Same scan as
# REVIEW_READ_SITES; it also flags a declaration of the retired selection and
# Settings flags in any asset. A holder under another name is invisible.
NAVIGATION_SITES = {
    "view slot": (rf"\bslot\(\s*{_JS_QUOTE}view{_JS_QUOTE}\s*\)", None, {("navigation.js", "createNavigation"): 1}),
    "location variable": (r"\blet\s+location\b", None, {("navigation.js", "createNavigation"): 1}),
    "navigation owner": (r"\bcreateNavigation\s*\(", None,
                         {("navigation.js", "createNavigation"): 1, ("app.js", "nav"): 1}),
    "retired flag": (r"\b(?:let|var|const|function)\s+(?:selectedTaskId|settingsVisible)\b", None, {}),
}


def test_only_navigation_holds_the_location_and_view_token() -> None:
    assert _review_read_owner_violations(_source_assets(), NAVIGATION_SITES) == []


@pytest.mark.parametrize(("mutation", "label"), (
    ('const view = slot("view");', "view slot"),
    ("const token = slot(`view`);", "view slot"),
    ("let location = { page: 'task', taskId };", "location variable"),
    ("const other = createNavigation(leaveLocation);", "navigation owner"),
    ("let selectedTaskId = taskId;", "retired flag"),
    ("let settingsVisible = false;", "retired flag"),
), ids=lambda value: value[:40])
def test_navigation_scan_flags_each_second_holder(mutation: str, label: str) -> None:
    sources = _source_assets()
    anchor = re.search(r"^function selectTask\(.*\{\n", sources["app.js"], re.MULTILINE)
    assert anchor is not None
    sources["app.js"] = f"{sources['app.js'][:anchor.end()]}  {mutation}\n{sources['app.js'][anchor.end():]}"
    violations = _review_read_owner_violations(sources, NAVIGATION_SITES)
    assert [violation.split(":")[0] for violation in violations] == [label], violations


# M2-A13b step 11 witnesses: each read-token kind has a probe case that fails
# when slots of that kind never renew. The probe runs on a copy of the assets
# whose read_token.js is patched; the expected message names the protection.
_RENEW_ANCHOR = "renew() { token = Symbol(kind); return token; },"
_TOKEN_WITNESSES = {
    "task-mutation": ("inventory_app_probe.mjs", "Refresh retains admitted identity after stale task-list observation"),
    "setup-read": ("task_shell_probe.mjs", "an older Setup read stays stale"),
    "inventory-detail": ("inventory_app_probe.mjs", "the newer off-window focus read wins"),
    # M2-B4: a create now yields only to a user move (navigation.js userMove), so
    # a navigation reread is the view token's witness.
    "view": ("inventory_app_probe.mjs", "a retired full read preserves one current navigation reread"),
    "pane": ("inventory_app_probe.mjs", "pane prevents a delayed explicit anchor from dispatching its old window"),
    "review-action": ("inventory_review_probe.mjs", "action invalidates the menu"),
    "window-request": ("inventory_app_probe.mjs", "the cancelled overlay read is reread"),
    "highlight-run": ("inventory_app_probe.mjs", "retired keyboard receipt cannot paint"),
    "follow": ("task_shell_probe.mjs", "the stale anchor reply cannot navigate after a newer follow generation"),
    "plan-review-load": ("task_shell_probe.mjs", "the obsolete open failure cannot replace the typed refusal"),
    # A retired load now asks again as invalidated (U10), so the first session-change case catches it.
    "inventory-review-load": ("inventory_app_probe.mjs", "a retired session read cannot reread beside the new session's rows"),
    # A Gap during a load also requests a read, which the owner remembers (U6); a
    # highlight mutation lost during a load invalidates it only through the slot.
    "inventory-invalidation": ("review_flow_matrix_probe.mjs",
                               "a highlight mutation lost during a load reads the review again after it"),
    "inventory-overlay-demand": ("inventory_app_probe.mjs", "the coalesced reader performs only the latest pending overlay read"),
    "execution-window-demand": ("task_shell_probe.mjs", "a window read captured before the gap must reread"),
    "table-read": ("task_shell_probe.mjs", "a refresh overtaken by a viewport cancellation rereads"),
    "presets-read": ("presets_probe.mjs", "a superseded read is dropped"),
}


@pytest.mark.parametrize("kind", sorted(_TOKEN_WITNESSES))
def test_each_read_token_kind_has_a_probe_that_fails_when_it_never_renews(kind: str, tmp_path: Path) -> None:
    node = _node_executable()
    assert node is not None, "Node.js is required for the read token witnesses"
    assets = tmp_path / "assets"
    shutil.copytree(PROJECT_ROOT / ASSET_ROOT, assets)
    token_source = (assets / "read_token.js").read_text(encoding="utf-8")
    assert token_source.count(_RENEW_ANCHOR) == 1
    shipped_kinds = set(re.findall(r'\bslot\("([^"]+)"\)', "".join(_source_assets().values())))
    assert shipped_kinds == set(_TOKEN_WITNESSES), "every read token kind needs a witness probe"
    (assets / "read_token.js").write_text(token_source.replace(
        _RENEW_ANCHOR, f'renew() {{ if (kind !== "{kind}") token = Symbol(kind); return token; }},'), encoding="utf-8")
    probe, message = _TOKEN_WITNESSES[kind]
    if probe == "task_shell_probe.mjs":
        arguments = [str(assets / name) for name in ("app.js", "rail.js", "panels.js")]
    elif probe == "presets_probe.mjs":
        arguments = [str(assets), "store-coalescing"]
    else:
        fixture = tmp_path / "inventory.json"
        fixture.write_text(json.dumps(inventory_probe_fixture()), encoding="utf-8")
        arguments = [str(assets), str(fixture)]
        if probe == "review_flow_matrix_probe.mjs":
            arguments.append("inventory")
    completed = run_node_probe([str(node), str(PROJECT_ROOT / "tests/assets" / probe), *arguments], timeout=15)
    assert completed.returncode != 0 and message in completed.stderr, completed.stdout + completed.stderr


def test_text_gate_lists_exactly_the_current_text_comparison_sites(built_wheel: BuiltWheel) -> None:
    found = text_gate.scan_assets(_wheel_assets(built_wheel))
    allowed = _text_gate_allowed()
    unlisted = {key: count for key, count in found.items() if allowed[key] != count}
    stale = {key: count for key, count in allowed.items() if found[key] != count}
    assert (unlisted, stale) == ({}, {}), (
        "text comparison sites differ from text_gate_allowed.json: "
        "unlisted holds sites to fix (or, only for a reviewed reason, list); stale holds entries to remove"
    )


@pytest.mark.parametrize(("rule", "mutation"), (
    ("compare", 'if (task.error === "Plan unavailable.") {}'),
    ("compare", 'if ("Plan unavailable." !== value) {}'),
    ("compare", 'if (message === "Ready") {}'),
    ("compare", 'const IDLE = "Ready"; if (value === IDLE) {}'),
    ("compare", "const PLAN_UNAVAILABLE = wording(cause(\"plan_unavailable\")); if (value === PLAN_UNAVAILABLE) {}"),
    ("compare", "if (wording(cause, context) === other) {}"),
    ("compare", "const worded = wording(cause); if (worded === other) {}"),
    ("compare", "const expected = ERROR_MESSAGES[code]; if (value !== expected) {}"),
    ("compare", "const read = node.textContent; if (read === other) {}"),
    ("compare", "if (node.textContent.trim() === value) {}"),
    ("compare", 'if (node["text" + "Content"] === value) {}'),
    ("compare", "if (node.innerText == value) {}"),
    ("compare", 'if (value === "Plan" + " ready.") {}'),
    ("compare", "if (value === `${subject} paused`) {}"),
    ("compare", 'if (value === "\\u0050lan ready") {}'),
    ("compare", 'const READY_NOTICE = "Plan is ready."; if (value === READY_NOTICE) {}'),
    ("compare", "const PLAN_UNAVAILABLE = wording(cause(\"plan_unavailable\")); const view = `${value === PLAN_UNAVAILABLE ? 1 : 2}`;"),
    ("membership", "const RECOVERY_TEXTS = causeCodes().map((code) => wording(cause(code))); RECOVERY_TEXTS.includes(value);"),
    ("membership", 'const recoveryTexts = new Set(["Task updates stopped.", "Task recovery paused."]); if (recoveryTexts.has(task.error)) {}'),
    ("membership", 'const recoveryKinds = new Map([["Task updates stopped.", 1]]); if (recoveryKinds.has(task.error)) {}'),
    ("membership", 'value.startsWith("Plan is");'),
    ("membership", '["Plan is ready.", "Scan done."].includes(value);'),
    ("membership", "/ready/.test(wording(cause));"),
    ("membership", "names.indexOf(node.textContent);"),
    ("switch", "switch (wording(cause)) { default: }"),
    ("switch", 'switch (value) { case "Plan ready.": break; }'),
    ("switch", "const PLAN_UNAVAILABLE = wording(cause(\"plan_unavailable\")); switch (value) { case PLAN_UNAVAILABLE: break; }"),
    ("set", "const PLAN_UNAVAILABLE = wording(cause(\"plan_unavailable\")); new Set([value, PLAN_UNAVAILABLE]);"),
    ("set", "new Map([[wording(cause), value]]);"),
), ids=lambda value: value[:48])
def test_text_gate_rejects_each_text_comparison_form(rule: str, mutation: str) -> None:
    assets = _source_assets()
    baseline = text_gate.scan_assets(assets)
    assets["rail.js"] += f"\n{mutation}\n"
    added = text_gate.scan_assets(assets) - baseline
    assert {found_rule for _, found_rule, _ in added} == {rule}, added


@pytest.mark.parametrize("unrelated", (
    'if (error?.code === "task_capacity") {}',
    'if (task.error?.code === "plan_unavailable") {}',
    "if (task.error === null) {}",
    "if (task.error !== undefined) {}",
    "review.message = attempt.message;",
    "const shown = task.error ? wording(task.error) : null;",
    'if (event.key === "Escape") {}',
    'if (body.body_type === "PhaseChanged") {}',
    "if (ERROR_MESSAGES[code] === undefined) {}",
    'const labels = { message: "Plan is ready." };',
    "const NOTICE_KEYS = new Set(['ready', 'scan']);",
    "const label = selected.textContent.trim();",
    "renderText(node, wording(task.error));",
    'const notes = [...new Set([row.notice, "Paired move", "Previous location"])];',
), ids=lambda value: value[:48])
def test_text_gate_ignores_codes_presence_copies_and_rendering(unrelated: str) -> None:
    assets = _source_assets()
    baseline = text_gate.scan_assets(assets)
    assets["rail.js"] += f"\n{unrelated}\n"
    assert text_gate.scan_assets(assets) - baseline == Counter()


def test_text_gate_confines_dom_text_comparison_to_render_and_wording_to_causes() -> None:
    assert text_gate.scan_assets({"render.js": "if (node.textContent !== text) node.textContent = text;"}) == Counter()
    assert text_gate.scan_assets({"rail.js": "if (node.textContent !== text) node.textContent = text;"}) == Counter(
        {("rail.js", "compare", "node.textContent !== text"): 1})
    causes = 'export const WORDING = Object.freeze({ plan_unavailable: "Plan unavailable." });'
    assert text_gate.scan_assets({"causes.js": causes, "rail.js": "renderText(node, other);"}) == Counter()
    assert text_gate.scan_assets({"causes.js": causes, "rail.js": 'renderText(node, "Plan unavailable.");'}) == Counter(
        {("rail.js", "causes-literal", '"Plan unavailable."'): 1})


def test_cause_wording_keeps_every_golden_text() -> None:
    node = _node_executable()
    assert node is not None, "Node.js is required for the cause wording witness"
    completed = run_node_probe([str(node), str(PROJECT_ROOT / "tests/assets/causes_probe.mjs"),
                                str(PROJECT_ROOT / ASSET_ROOT / "causes.js")], timeout=10)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert completed.stdout.startswith("ok "), completed.stdout
    assert completed.stderr == ""


def test_renderer_assets_stay_within_the_admitted_webview2_api_floor(
    built_wheel: BuiltWheel,
) -> None:
    javascript = "\n".join(
        source
        for name, source in _wheel_assets(built_wheel).items()
        if name.endswith(".js")
    )

    assert "Object.hasOwn(" not in javascript
    assert "crypto.randomUUID" not in javascript
    assert re.search(r"\.role\s*=", javascript) is None
    assert javascript.count(
        "new document.defaultView.ResizeObserver("
    ) == 1
    # Every spelling counts: the table controller's observer is the only one.
    assert _normalized_js(javascript).count("ResizeObserver") == 1


def test_br_g_32_packaged_assets_exclude_active_markup_and_code_sinks(
    built_wheel: BuiltWheel,
) -> None:
    assets = _wheel_assets(built_wheel)
    source = "\n".join(assets.values())

    assert _active_sink_hits(source) == ()
    assert _attribute_sink_hits(source) == ()

    appearance = assets["appearance.js"]
    assert {
        name
        for name, source in assets.items()
        if "root.dataset.theme =" in source
    } == {"appearance.js"}
    assert "setAttribute" not in appearance
    assert ".style =" not in appearance
    assert ".cssText" not in appearance
    assert ".postMessage" not in appearance
    properties = re.findall(
        r'root\.style\.setProperty\(\s*"(--[a-z-]+)"', appearance
    )
    assert appearance.count("root.style.setProperty(") == len(properties)
    assert set(properties) == {
        "--color-accent-fill",
        "--color-accent-fill-hover",
        "--color-accent-fill-pressed",
        "--color-accent-fill-foreground",
        "--color-accent-text-fill",
    }


def test_static_sink_guard_rejects_dynamic_and_authority_attributes() -> None:
    assert _attribute_sink_hits('node.setAttribute(name, value);') == (
        "dynamic-attribute-name",
    )
    assert _attribute_sink_hits('node.setAttribute("href", value);') == (
        "href",
    )
    assert _attribute_sink_hits(
        'node.setAttribute("aria-activedescendant", value);'
    ) == ()
    for name in ("aria-controls", "aria-labelledby", "aria-describedby"):
        assert _attribute_sink_hits(f'node.setAttribute("{name}", value);') == ()
    for name in ("onclick", "style", "src", "aria-href"):
        assert _attribute_sink_hits(f'node.setAttribute("{name}", value);') == (name,)


@pytest.mark.supplemental_node
def test_supplemental_node_appearance_receiver_accepts_latest_envelope() -> None:
    node = _node_executable()
    if node is None:
        pytest.skip("Node.js is unavailable for the supplemental appearance probe")
    completed = run_node_probe(
        [
            str(node),
            str(PROJECT_ROOT / "tests" / "assets" / "appearance_probe.mjs"),
            str(PROJECT_ROOT / "namisync" / "interfaces" / "web" / "assets" / "appearance.js"),
        ],
        timeout=10,
    )
    assert completed.returncode == 0, completed.stderr
    result = json.loads(completed.stdout)
    assert result == {
        "revision": 7,
        "dataset": {
            "theme": "light",
            "highContrast": "false",
            "windowMaterial": "degraded",
            "advancedColor": "true",
        },
        "properties": {
            "--color-accent-fill": "#123456",
            "--color-accent-fill-hover": "#123456E6",
            "--color-accent-fill-pressed": "#123456CC",
            "--color-accent-fill-foreground": "#FFFFFF",
            "--color-accent-text-fill": "#003E92",
        },
        "resolvedBeforeValidMessage": False,
        "resolvedAfterValidMessage": True,
        "resolvedBeforeNewRevision": False,
        "resolvedAfterNewRevision": True,
        "observerCalls": 2,
        "observerRevisions": [2, 7],
        "listenerRemoved": True,
    }


@pytest.mark.supplemental_node
def test_supplemental_node_readiness_receiver_buffers_exact_envelopes() -> None:
    node = _node_executable()
    if node is None:
        pytest.skip("Node.js is unavailable for the supplemental readiness probe")
    completed = run_node_probe(
        [
            str(node),
            str(PROJECT_ROOT / "tests" / "assets" / "readiness_probe.mjs"),
            str(
                PROJECT_ROOT
                / "namisync"
                / "interfaces"
                / "web"
                / "assets"
                / "readiness.js"
            ),
        ],
        timeout=10,
    )
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout == "ok"


@pytest.mark.supplemental_node
def test_supplemental_node_startup_runs_once_per_document() -> None:
    node = _node_executable()
    if node is None:
        pytest.skip("Node.js is unavailable for the supplemental startup probe")
    completed = run_node_probe(
        [
            str(node),
            str(PROJECT_ROOT / "tests" / "assets" / "app_startup_probe.mjs"),
            str(
                PROJECT_ROOT
                / "namisync"
                / "interfaces"
                / "web"
                / "assets"
                / "app.js"
            ),
        ],
        timeout=10,
    )
    assert completed.returncode == 0, completed.stderr


def test_process_live_task_shell_transitions_use_production_modules() -> None:
    node = _node_executable()
    assert node is not None, "Node.js is required for the task-shell witness"
    assets = PROJECT_ROOT / "namisync" / "interfaces" / "web" / "assets"
    completed = run_node_probe(
        [
            str(node),
            str(PROJECT_ROOT / "tests" / "assets" / "task_shell_probe.mjs"),
            str(assets / "app.js"),
            str(assets / "rail.js"),
            str(assets / "panels.js"),
        ],
        timeout=10,
    )
    assert completed.returncode == 0, completed.stderr


@pytest.mark.parametrize("scenario", ("empty", "manual-pending", "manual-close", "failed", "recovery", "fixed-unknown"))
def test_startup_creates_only_one_blank_task_without_replenishing(scenario: str) -> None:
    node = _node_executable()
    assert node is not None, "Node.js is required for the startup task witness"
    assets = PROJECT_ROOT / "namisync" / "interfaces" / "web" / "assets"
    completed = run_node_probe([
        str(node), str(PROJECT_ROOT / "tests/assets/task_shell_probe.mjs"),
        str(assets / "app.js"), str(assets / "rail.js"), str(assets / "panels.js"), scenario,
    ], timeout=10)
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout == "ok"


def test_plan_review_component_keeps_actions_bounded_and_generation_safe() -> None:
    node = _node_executable()
    assert node is not None, "Node.js is required for the plan-review witness"
    assets = PROJECT_ROOT / "namisync" / "interfaces" / "web" / "assets"
    completed = run_node_probe(
        [
            str(node),
            str(PROJECT_ROOT / "tests" / "assets" / "plan_review_probe.mjs"),
            str(assets / "plan_review.js"),
            str(assets / "render.js"),
            str(assets / "icons.js"),
        ],
        timeout=10,
    )
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout == "ok"


def test_review_status_card_arms_cancel_by_pause_support_and_words_lifecycles() -> None:
    node = _node_executable()
    assert node is not None, "Node.js is required for the review status witness"
    completed = run_node_probe(
        [
            str(node),
            str(PROJECT_ROOT / "tests" / "assets" / "review_status_probe.mjs"),
            str(PROJECT_ROOT / "namisync" / "interfaces" / "web" / "assets"),
        ],
        timeout=10,
    )
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout == "ok\n"
    assert completed.stderr == ""


def test_inventory_refresh_observes_original_after_delivery_loss_without_resubmission() -> None:
    node = _node_executable()
    assert node is not None, "Node.js is required for the inventory Refresh bridge witness"
    completed = run_node_probe([
        str(node), str(PROJECT_ROOT / "tests/assets/inventory_refresh_bridge_probe.mjs"),
        str(Path(ASSET_ROOT) / "bridge.js"),
    ], timeout=10)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert completed.stdout == "ok\n"


def test_inventory_visibility_bridge_admits_bounded_actual_results_and_observes_original() -> None:
    node = _node_executable()
    assert node is not None, "Node.js is required for the inventory visibility bridge witness"
    completed = run_node_probe([
        str(node), str(PROJECT_ROOT / "tests/assets/inventory_visibility_bridge_probe.mjs"),
        str(Path(ASSET_ROOT) / "bridge.js"),
    ], timeout=10)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert completed.stdout == "ok\n"


def test_inventory_reads_validate_production_windows_and_current_evidence(tmp_path: Path) -> None:
    from dataclasses import replace
    from namisync.core.models import EntryKind, ScanWarning, ScanWarningCode
    from namisync.db.repositories import InventoryPresence, InventorySnapshot
    from namisync.interfaces.web.inventory_review import InventoryReviewState
    from namisync.workflows import build_inventory_projection
    from namisync.workflows.views import inventory_current_detail
    from _db_fixtures import NOW, file_stat, attestation

    node = _node_executable()
    assert node is not None, "Node.js is required for the inventory bridge witness"
    stat = file_stat(size=9223372036854775807, mtime_ns=9223372036854775807,
                     identity_index=(1 << 100) + 1)
    row = InventorySnapshot("1", 1, "subject.txt", "SUBJECT.TXT", EntryKind.FILE,
        InventoryPresence.PRESENT, stat, attestation(stat), NOW, NOW, "scope",
        None, None, None, None, None)
    projection = build_inventory_projection(1, (row,), (
        ScanWarning(ScanWarningCode.ACCESS_DENIED, "", "root warning"),))
    view = InventoryReviewState("task-" + "1" * 32, "2" * 32, projection, r"C:\root", False, 1, 0, recall=RecallSummary(), scan_request_id="2" * 32)
    detail = {"disposition": "current", "view_revision": 0,
              "node_id": projection.node_id_by_row_id["1"], "snapshot": {"path": row.rel_path, "warning": None},
              "detail": inventory_current_detail(row)}
    folder = replace(row, row_id="2", rel_path="folder", rel_path_key="FOLDER",
        entry_kind=EntryKind.DIRECTORY, observed=replace(stat, kind=EntryKind.DIRECTORY),
        attestation=None, last_verified_at=None)
    child = replace(row, rel_path=r"folder\subject.txt", rel_path_key=r"FOLDER\SUBJECT.TXT")
    zero_scope = InventoryReviewState(view.task_id, view.request_id,
        build_inventory_projection(1, (folder, child)), view.root_path, True, 2, 0,
        recall=RecallSummary(), scan_request_id=view.request_id, filters=frozenset({"unverified"}))
    fixture = tmp_path / "inventory-window.json"
    fixture.write_text(json.dumps({"summary": view.summary(),
        "window": view.window(expected_revision=0, offset=0, limit=256), "detail": detail,
        "zero_scope": {"summary": zero_scope.summary(),
            "window": zero_scope.window(expected_revision=0, offset=0, limit=256)}}), encoding="utf-8")
    completed = run_node_probe([str(node), str(PROJECT_ROOT / "tests/assets/inventory_window_bridge_probe.mjs"),
        str(Path(ASSET_ROOT) / "bridge.js"), str(fixture)], timeout=10)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert completed.stdout == "ok\n"


@pytest.mark.parametrize(
    ("probe_name", "asset_names"),
    (
        ("plan_review_probe.mjs", ("plan_review.js", "render.js", "icons.js", "table_columns.js")),
        ("task_shell_probe.mjs", ("app.js", "rail.js", "panels.js")),
    ),
)
def test_fake_dom_identity_failure_keeps_bounded_diagnostics(
    tmp_path: Path, probe_name: str, asset_names: tuple[str, ...],
) -> None:
    node = _node_executable()
    assert node is not None, "Node.js is required for the fake-DOM failure control"
    source = (PROJECT_ROOT / "tests" / "assets" / probe_name).read_text(encoding="utf-8")
    probe = tmp_path / probe_name
    (tmp_path / "fake_dom_assertions.mjs").write_bytes(
        (PROJECT_ROOT / "tests" / "assets" / "fake_dom_assertions.mjs").read_bytes()
    )
    (tmp_path / "fake_recovery_handle.mjs").write_bytes(
        (PROJECT_ROOT / "tests" / "assets" / "fake_recovery_handle.mjs").read_bytes()
    )
    for name in (
        "asset_modules.mjs", "task_shell_dom.mjs", "task_shell_bridge.mjs", "task_probe.mjs",
        "viewport_bridge.mjs", "task_fixture.mjs", "cause_holders.mjs",
    ):
        (tmp_path / name).write_bytes((PROJECT_ROOT / "tests/assets" / name).read_bytes())
    if probe_name == "task_shell_probe.mjs":
        graph, label = "app", "ElementFake<MAIN>"
        mismatch = (
            'assertSameNodes([app], [new ElementFake("main")], '
            '"forced fake DOM identity mismatch");'
        )
    else:
        graph, label = "document.documentElement", "ElementFake<HTML>"
        mismatch = (
            'assertSameNode(document.documentElement, new ElementFake("html"), '
            '"forced fake DOM identity mismatch");'
        )
    probe.write_text(
        source + '\nconst { inspect } = await import("node:util");\n'
        + f'assert.equal(inspect({graph}), "{label}");\n' + mismatch + '\n',
        encoding="utf-8",
    )
    assets = PROJECT_ROOT / "namisync" / "interfaces" / "web" / "assets"
    completed = run_node_probe(
        (str(node), str(probe), *(str(assets / name) for name in asset_names)),
        timeout=10,
    )
    assert completed.returncode != 0
    assert "forced fake DOM identity mismatch" in completed.stderr
    assert "AssertionError" in completed.stderr
    assert len(completed.stderr.encode("utf-8")) < 4096


def test_node_probe_contains_a_modest_external_allocation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    node = _node_executable()
    assert node is not None, "Node.js is required for the Job memory control"
    monkeypatch.setattr(frontend_support, "_NODE_JOB_MEMORY_BYTES", 128 * 1024 * 1024)
    completed = run_node_probe(
        (
            str(node), "-e",
            'require("node:fs").writeSync(1, "allocation-started"); '
            'Buffer.alloc(192 * 1024 * 1024, 1); process.stdout.write("survived")',
        ),
        timeout=10,
    )
    assert completed.returncode != 0
    assert "allocation-started" in completed.stdout
    assert "survived" not in completed.stdout


def test_node_probe_binds_output_and_timeout() -> None:
    node = _node_executable()
    assert node is not None, "Node.js is required for the probe bounds control"
    with pytest.raises(AssertionError, match="stdout exceeded 1 MiB"):
        run_node_probe(
            (str(node), "-e", 'process.stdout.write("x".repeat(1024 * 1024 + 1))'),
            timeout=10,
        )
    with pytest.raises(subprocess.TimeoutExpired):
        run_node_probe((str(node), "-e", "setTimeout(() => {}, 60000)"), timeout=2)


@pytest.mark.parametrize("variation", ("quotes", "missing-collaborator"))
def test_native_asset_imports_preserve_real_app_collaboration(
    tmp_path: Path, variation: str,
) -> None:
    node = _node_executable()
    assert node is not None, "Node.js is required for the native asset import control"
    assets = PROJECT_ROOT / ASSET_ROOT
    for asset in assets.glob("*.js"):
        (tmp_path / asset.name).write_bytes(asset.read_bytes())
    original = (tmp_path / "app.js").read_text(encoding="utf-8")
    changed = (
        original.replace('from "./bridge.js"', "from './bridge.js'")
        if variation == "quotes" else original.replace("  controlAllTasks,", "")
    )
    assert changed != original
    (tmp_path / "app.js").write_text(changed, encoding="utf-8")
    completed = run_node_probe([
        str(node), str(PROJECT_ROOT / "tests/assets/bulk_controls_probe.mjs"),
        str(tmp_path), "app",
    ], timeout=10)
    if variation == "quotes":
        assert completed.returncode == 0, completed.stdout + completed.stderr
        assert completed.stdout == "ok\n"
    else:
        assert completed.returncode != 0
        assert "AssertionError" in completed.stderr
        assert "0 !== 1" in completed.stderr


def test_shared_asset_cache_keeps_dependency_module_identity(tmp_path: Path) -> None:
    node = _node_executable()
    assert node is not None, "Node.js is required for the asset cache witness"
    helper = (PROJECT_ROOT / "tests/assets/fake_dom.mjs").as_uri()
    probe = tmp_path / "cache.mjs"
    probe.write_text(
        'import assert from "node:assert/strict";\n'
        + f'import {{ importAsset }} from {json.dumps(helper)};\n'
        + 'const cache = new Map();\n'
        + 'const status = await importAsset(process.argv[2], "review_status.js", cache);\n'
        + 'const task = await importAsset(process.argv[2], "task_status.js", cache);\n'
        + 'assert.equal(status.sessionSubject, task.sessionSubject);\n'
        + 'assert.equal(status, await importAsset(process.argv[2], "review_status.js", cache));\n'
        + 'console.log("ok");\n',
        encoding="utf-8",
    )
    completed = run_node_probe([
        str(node), str(probe), str(PROJECT_ROOT / ASSET_ROOT),
    ], timeout=10)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert completed.stdout == "ok\n"


@pytest.mark.parametrize("outcome", ("success", "failure", "timeout"))
def test_node_probe_parent_removes_asset_graphs_after_child_exit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, outcome: str,
) -> None:
    node = _node_executable()
    assert node is not None, "Node.js is required for the graph cleanup control"
    directories = []
    temporary_directory = frontend_support.tempfile.TemporaryDirectory

    def capture_directory(**kwargs):
        directory = temporary_directory(dir=tmp_path, **kwargs)
        directories.append(Path(directory.name))
        return directory

    monkeypatch.setattr(frontend_support.tempfile, "TemporaryDirectory", capture_directory)
    helper = (PROJECT_ROOT / "tests/assets/asset_modules.mjs").as_uri()
    reached = tmp_path / "graph-created.txt"
    probe = tmp_path / "cleanup.mjs"
    probe.write_text(
        f'import {{ assetModules }} from {json.dumps(helper)};\n'
        + 'import { writeFile } from "node:fs/promises";\n'
        + 'const graph = await assetModules(process.argv[2]);\n'
        + 'await writeFile(process.argv[3], graph.url("render.js"));\n'
        + 'if (process.argv[4] === "failure") throw new Error("graph-failure-sentinel");\n'
        + 'if (process.argv[4] === "timeout") setTimeout(() => {}, 60000);\n',
        encoding="utf-8",
    )
    command = [str(node), str(probe), str(PROJECT_ROOT / ASSET_ROOT), str(reached), outcome]
    if outcome == "timeout":
        with pytest.raises(subprocess.TimeoutExpired):
            run_node_probe(command, timeout=2)
    else:
        completed = run_node_probe(command, timeout=10)
        assert completed.returncode == (0 if outcome == "success" else 1)
        if outcome == "failure":
            assert "graph-failure-sentinel" in completed.stderr
    assert "modules-" in reached.read_text(encoding="utf-8")
    assert len(directories) == 1
    assert not directories[0].exists()


def test_execution_review_projects_independent_terminal_and_row_axes() -> None:
    node = _node_executable()
    assert node is not None, "Node.js is required for the execution-review witness"
    assets = PROJECT_ROOT / "namisync" / "interfaces" / "web" / "assets"
    completed = run_node_probe(
        [
            str(node),
            str(PROJECT_ROOT / "tests" / "assets" / "execution_review_probe.mjs"),
            str(assets / "plan_review.js"),
            str(assets / "task_status.js"),
        ],
        timeout=10,
    )
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout == "ok"


def test_title_selector_is_the_shells_one_task_function_selector() -> None:
    # M2-B4: the shell renders the selector once, in the title strip right after
    # the title, hidden until a task review page shows; the pages carry none.
    assets = _source_assets()
    header = re.search(
        r'<header class="nami-shell__header">(?P<body>.*?)</header>',
        (PROJECT_ROOT / ASSET_ROOT / "index.html").read_text(encoding="utf-8"),
        re.S,
    )
    assert header is not None
    assert re.findall(r"<(h1|span|div|p)\b([^>]*)>", header.group("body")) == [
        ("h1", ""),
        (
            "span",
            ' class="nami-instance-badge nami-icon nami-icon--apps nami-icon--md"'
            ' role="img" aria-label="Development"',
        ),
        ("div", ' id="title-selector" hidden'),
        ("p", ' id="host-status" role="status" aria-live="polite" data-state="starting"'),
    ]
    assert assets["app.js"].count("createViewSelector(") == 1
    assert "titleSelector.hidden = task === null || !panel.reviewShown;" in assets["app.js"]
    for name in ("review_surface.js", "plan_review.js", "inventory_review.js", "panels.js"):
        assert re.search(r"taskFunction|onPaneChange|onTaskFunction", assets[name]) is None, name
    # The reason is a tooltip that describes the option, never a title.
    assert ".title" not in assets["view_selector.js"]
    assert 'setAttribute("aria-describedby"' in assets["view_selector.js"]


def test_development_badge_is_a_named_icon_shown_only_by_the_hosts_root_attribute() -> None:
    # M2-B4: the host publishes `data-instance` on the document root once per
    # load; the badge after the title is the non-interactive apps icon (user,
    # 2026-12-14), named "Development", that shows from that attribute alone,
    # so no page script reads or writes either.
    assets = _source_assets()
    index = (PROJECT_ROOT / ASSET_ROOT / "index.html").read_text(encoding="utf-8")
    badge = re.findall(r"<[^>]*nami-instance-badge[^>]*>[^<]*</span>", index)
    assert badge == [
        '<span class="nami-instance-badge nami-icon nami-icon--apps nami-icon--md"'
        ' role="img" aria-label="Development"></span>'
    ]
    source_css = (PROJECT_ROOT / ASSET_ROOT / "app.css").read_text(encoding="utf-8")
    css = re.sub(r"/\*.*?\*/", "", source_css, flags=re.S)
    rules = {
        selector.strip(): body
        for selector, body in re.findall(r"^([^{}@\n][^{}]*?)\s*\{([^}]*)\}", css, re.M)
        if "nami-instance-badge" in selector
    }
    assert set(rules) == {
        ".nami-instance-badge",
        ':root[data-instance="development"] .nami-instance-badge',
    }
    assert "display: none;" in rules[".nami-instance-badge"]
    assert "display: inline-block;" in rules[
        ':root[data-instance="development"] .nami-instance-badge'
    ]
    for body in rules.values():
        assert "app-region" not in body and "pointer-events" not in body
    for name, source in assets.items():
        if name.endswith(".js"):
            assert not re.search(r"nami-instance-badge|data-instance|dataset\.instance", source), name
    host = (PROJECT_ROOT / "namisync" / "interfaces" / "web" / "host.py").read_text(
        encoding="utf-8"
    )
    assert host.count('"data-instance"') == 1


def test_title_selector_keeps_one_tab_stop_and_a_keyboard_reachable_reason() -> None:
    node = _node_executable()
    assert node is not None, "Node.js is required for the title selector witness"
    completed = run_node_probe(
        [
            str(node),
            str(PROJECT_ROOT / "tests" / "assets" / "view_selector_probe.mjs"),
            str(PROJECT_ROOT / "namisync" / "interfaces" / "web" / "assets"),
        ],
        timeout=10,
    )
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout == "ok"


def test_plan_window_bridge_preserves_overflow_null_and_signed_64_boundaries() -> None:
    node = _node_executable()
    assert node is not None, "Node.js is required for the Plan-window bridge witness"
    assets = PROJECT_ROOT / "namisync" / "interfaces" / "web" / "assets"
    completed = run_node_probe(
        [
            str(node),
            str(PROJECT_ROOT / "tests" / "assets" / "plan_window_bridge_probe.mjs"),
            str(assets / "bridge.js"),
        ],
        timeout=10,
    )
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout == "ok\n"


def test_execution_detail_bridge_validates_full_shape_and_request_identity() -> None:
    node = _node_executable()
    assert node is not None, "Node.js is required for the execution-detail witness"
    assets = PROJECT_ROOT / "namisync" / "interfaces" / "web" / "assets"
    completed = run_node_probe(
        [
            str(node),
            str(PROJECT_ROOT / "tests" / "assets" / "execution_detail_bridge_probe.mjs"),
            str(assets / "bridge.js"),
        ],
        timeout=10,
    )
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout == "ok\n"


def test_execution_confirmation_keeps_smoke_and_focus_native() -> None:
    node = _node_executable()
    assert node is not None, "Node.js is required for the execution-confirmation witness"
    assets = PROJECT_ROOT / "namisync" / "interfaces" / "web" / "assets"
    completed = run_node_probe(
        [
            str(node),
            str(PROJECT_ROOT / "tests" / "assets" / "execution_confirmation_probe.mjs"),
            str(assets / "execution_confirmation.js"),
        ],
        timeout=10,
    )
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout == "ok"


@pytest.mark.supplemental_node
def test_supplemental_node_theme_selector_reconciles_authoritative_state() -> None:
    node = _node_executable()
    if node is None:
        pytest.skip("Node.js is unavailable for the supplemental theme probe")
    completed = run_node_probe(
        [
            str(node),
            str(PROJECT_ROOT / "tests" / "assets" / "theme_selector_probe.mjs"),
            str(
                PROJECT_ROOT
                / "namisync"
                / "interfaces"
                / "web"
                / "assets"
                / "theme.js"
            ),
        ],
        timeout=10,
    )
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout == "ok"


@pytest.mark.supplemental_node
def test_supplemental_node_shared_test_bootstrap_is_generation_bound() -> None:
    node = _node_executable()
    if node is None:
        pytest.skip("Node.js is unavailable for the supplemental test bootstrap probe")
    completed = run_node_probe(
        [
            str(node),
            str(
                PROJECT_ROOT
                / "tests"
                / "assets"
                / "bootstrap_test_bridge_probe.mjs"
            ),
            str(
                PROJECT_ROOT
                / "tests"
                / "assets"
                / "bootstrap_test_bridge.js"
            ),
        ],
        timeout=10,
    )
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout == "ok"


def test_text_inputs_mark_pointer_origin_only_until_blur(
    built_wheel: BuiltWheel,
) -> None:
    app = _wheel_assets(built_wheel)["app.js"]

    assert 'document.addEventListener?.("pointerdown"' in app
    assert 'document.addEventListener?.("focusout"' in app
    assert app.count('event.target?.matches?.(".nami-input, .nami-select")') == 2
    assert 'event.target.dataset.namiFocusOrigin = "pointer";' in app
    assert "delete event.target.dataset.namiFocusOrigin;" in app


def test_br_g_32_production_inert_text_helper_owns_text_writes(
    built_wheel: BuiltWheel,
) -> None:
    assets = _wheel_assets(built_wheel)
    renderer = assets["render.js"]
    file_row = assets["file_row.js"]
    integrity = assets["integrity.js"]
    plan = assets["plan.js"]
    tree = assets["data_table.js"]

    text_assignments = {
        name: len(re.findall(r"\.textContent\s*=(?!=)", source))
        for name, source in assets.items()
        if name.endswith(".js")
    }
    assert sum(text_assignments.values()) == 1
    assert {
        name: count for name, count in text_assignments.items() if count
    } == {"render.js": 1}
    assert renderer.count(".textContent =") == 1
    assert "element.textContent = text;" in renderer
    assert 'import { renderText } from "./render.js";' in assets["app.js"]
    assert "function renderHostCause(value)" in assets["app.js"]
    assert "renderText(status, wording(value));" in assets["app.js"]
    # Any page write ends the starting state, so startup never replaces it with Ready.
    assert assets["app.js"].split("function renderHostCause(value) {", 1)[1].lstrip().startswith("delete status.dataset.state;")
    assert 'status.hidden = value.code === "host_ready";' in assets["app.js"]
    assert "renderHostCause(HOST_IDLE);" in assets["app.js"]
    assert re.search(r"\.textContent\s*=(?!=)", assets["app.js"]) is None
    assert "export function renderFilesystemText(element, text)" in renderer
    assert (
        r"/[\u0000-\u001f\u007f-\u009f\u00ad\u061c\u200b"
        r"\u200e-\u200f\u2028-\u202e\u2060-\u206f\ufeff"
        r"\u27e6-\u27e7]/gu;"
    ) in renderer
    assert "`⟦U+${character.codePointAt(0)" in renderer
    assert "renderText(element, visibleFilesystemText(text));" in renderer
    assert (
        'import { renderFilesystemText, updateText } from "./render.js";' in tree
    )
    assert "renderFilesystemText(label, row.display);" in tree
    # Page-supplied header labels and empty text are plain text; rows are not.
    assert re.findall(r"renderText\([^)]*\)", tree) == []
    assert re.findall(r"updateText\([^)]*\)", tree) == [
        "updateText(cell, column.label)",
        "updateText(text, column.label)",
        "updateText(named.cell, label)",
        "updateText(named.text, label)",
        "updateText(empty, emptyText)",
        "updateText(empty, text)",
    ]
    assert len(re.findall(r"\bdisplay\b", tree)) == 3
    assert [
        line.strip() for line in tree.splitlines() if "row.display" in line
    ] == [
        "display: row.display,",
        "renderFilesystemText(label, row.display);",
    ]
    assert re.search(r"\.textContent\s*=(?!=)", tree) is None
    assert "renderText(size, rowView.sizeText);" in plan
    assert "updateText(notes, rowView.notesText);" in plan
    assert 'intentLabel.className = "nami-file-state-label";' in plan
    assert "renderText(intentLabel, rowView.intentText);" in plan
    assert "intent.append(intentLabel);" in plan
    assert "renderFileProgress(" in plan
    assert "updateText(checksum, rowView.checksumText);" in plan
    assert "renderText(cell, text);" in integrity
    assert 'label.className = "nami-file-state-label";' in integrity
    assert "renderText(label, text);" in integrity
    assert "cell.append(label);" in integrity
    assert "renderFileProgress(cell, text, progressPercent, lifecycle);" in integrity
    assert re.search(r"\.textContent\s*=(?!=)", file_row) is None
    assert re.search(r"\.textContent\s*=(?!=)", integrity) is None
    assert re.search(r"\.textContent\s*=(?!=)", plan) is None


def test_plan_row_renderer_is_active_and_consumes_only_projected_views(
    built_wheel: BuiltWheel,
) -> None:
    assets = _wheel_assets(built_wheel)
    file_row = assets["file_row.js"]
    integrity = assets["integrity.js"]
    plan = assets["plan.js"]
    layout = assets["app.css"]
    production_shell = "\n".join(
        assets[name]
        for name in ("index.html", "app.js", "panels.js", "plan_review.js", "rail.js")
    )

    assert re.findall(r"export function ([A-Za-z0-9_]+)\(", plan) == [
        "decoratePlanRow",
        "updatePlanRowExecution",
    ]
    assert re.findall(r"export function ([A-Za-z0-9_]+)\(", integrity) == [
        "createIntegrityCell",
        "createAvailabilityGlyph",
    ]
    assert re.findall(r"export function ([A-Za-z0-9_]+)\(", file_row) == [
        "renderFileProgress",
    ]
    assert '"./plan_review.js"' in production_shell
    assert '"./plan.js"' in production_shell
    assert "updatePlanRowExecution(" in production_shell
    assert '"./integrity.js"' not in production_shell
    assert "decoratePlanRow(" in production_shell
    dormant_renderers = "\n".join((file_row, plan, integrity))
    assert '"./bridge.js"' not in dormant_renderers
    assert not any(
        name in dormant_renderers
        for name in (
            "SyncPlan",
            "workflow",
            "dispatcher",
            "session",
            "dispatchInteractive",
            "IntegrityResult",
            "PlanOperation",
        )
    )
    assert ".slice(" not in dormant_renderers
    assert ".substring(" not in dormant_renderers
    assert ".split(" not in dormant_renderers
    assert _javascript_frozen_array(plan, "STRING_FIELDS") == (
        "selectionLabel",
        "nameText",
        "sizeText",
        "intentText",
        "intentKey",
        "checksumText",
        "modifiedText",
        "notesText",
    )
    assert _javascript_frozen_set(plan, "INTENT_KEYS") == (
        "copy",
        "mkdir",
        "move",
        "recase",
        "rename",
        "update",
        "move_update",
        "trash",
        "delete",
        "noop",
        "error",
        "unsupported",
        "blocked",
    )
    assert _javascript_frozen_set(plan, "ROW_LIFECYCLE_KEYS") == (
        "executing",
        "completed",
        "skipped",
        "partial",
        "degraded",
        "incomplete",
        "canceled",
        "refused",
        "capacity",
        "failed",
    )
    assert "ROW_LIFECYCLE_KEYS.has(rowView.lifecycleKey)" in plan
    assert 'rowView.lifecycleKey === "executing"' in plan
    assert "Number.isFinite(rowView.progressPercent)" in plan
    assert "rowView.progressPercent >= 0" in plan
    assert "rowView.progressPercent <= 100" in plan
    assert "rowView.progressPercent === undefined" in plan
    assert "intent.dataset.lifecycle = rowView.lifecycleKey;" in plan
    assert 'intent.dataset.intent = rowView.intentKey;' in plan
    assert "intentTone" not in plan
    assert "intentForm" not in plan
    assert ".dataset.form" not in plan
    assert 'intentLabel.className = "nami-file-state-label";' in plan
    assert "intent.append(intentLabel);" in plan
    # Plan's cells fill a treeitem, so Plan sets no table roles.
    assert 'setAttribute("role"' not in plan
    assert integrity.count('cell.setAttribute("role", "cell");') == 1
    assert 'checkbox.type = "checkbox";' in plan
    assert 'checkbox.indeterminate = rowView.mixed;' in plan
    assert 'element.replaceChildren(selection, name, intent, checksum, size, modified, notes);' in plan
    assert "cell.dataset.lifecycle = lifecycle;" in integrity
    assert "cell.dataset.integrity = integrity;" in integrity
    assert "presenceTone" not in integrity
    assert "presenceForm" not in integrity
    assert ".dataset.form" not in integrity
    assert 'label.className = "nami-file-state-label";' in integrity
    assert "cell.append(label);" in integrity
    assert 'progress.className = "nami-progress nami-progress--inline";' in file_row
    assert 'progress.setAttribute("role", "progressbar");' in file_row
    assert 'progress.ariaLabel = label;' in file_row
    assert 'progress.ariaValueNow = String(percent);' in file_row
    assert 'bar.style.setProperty("--nami-progress-value", `${percent}%`);' in file_row
    assert "item_bytes_done" not in dormant_renderers
    assert "item_bytes_total" not in dormant_renderers

    # File-list rendering and responsive geometry are exercised by the installed
    # gallery. Keep the semantic-token boundary for the packaged stylesheet.
    assert "--palette-" not in layout


def test_sh_g_7_tree_row_height_and_accessibility_ownership(
    built_wheel: BuiltWheel,
) -> None:
    assets = _wheel_assets(built_wheel)
    css = "\n".join(
        text for name, text in assets.items() if name.endswith(".css")
    )
    tree = assets["data_table.js"]

    # Row height is the instance's: no stylesheet or default declares it, so
    # the one value an instance passes sizes its rows through the inline
    # --row-h on its root and drives the controller's arithmetic.
    assert re.findall(r"--row-h\s*:", css) == []
    assert "ROW_H" not in tree
    assert (
        "export function createTree(root, callbacks = {}, rowHeight, " in tree
    )
    assert [
        name
        for name, text in assets.items()
        if name.endswith(".js") and "--row-h" in text
    ] == ["data_table.js"]
    # Each mode, tree and flat, writes it once from the same value.
    assert [
        line.strip() for line in tree.splitlines() if '"--row-h"' in line
    ] == ['root.style.setProperty("--row-h", `${rowHeight}px`);'] * 2
    assert tree.count("createTableController(viewport, rowHeight, topInset, {") == 2
    assert tree.count("createTableController(") == 2

    app_css = assets["app.css"]
    row_rule = re.search(r"\.nami-tree-row\s*\{([^}]+)\}", app_css)
    assert row_rule is not None
    declarations = row_rule.group(1)
    flat_row_rule = re.search(r"\.nami-data-table__row\s*\{([^}]+)\}", app_css)
    assert flat_row_rule is not None
    # Only rows, which the component builds inside its root, read the height.
    assert css.count("var(--row-h)") == declarations.count(
        "var(--row-h)"
    ) + flat_row_rule.group(1).count("var(--row-h)")
    assert "block-size: var(--row-h);" in flat_row_rule.group(1)
    for required in (
        "animation: none;",
        "block-size: var(--row-h);",
        "box-sizing: border-box;",
        "margin-block: 0;",
        "max-block-size: var(--row-h);",
        "min-block-size: var(--row-h);",
        "overflow: hidden;",
        "transition: none;",
    ):
        assert required in declarations
    label_rule = re.search(
        r"\.nami-tree-row__label\s*\{([^}]+)\}",
        app_css,
    )
    assert label_rule is not None
    for required in (
        "min-inline-size: 0;",
        "overflow: hidden;",
        "text-overflow: ellipsis;",
        "unicode-bidi: isolate;",
        "white-space: nowrap;",
    ):
        assert required in label_rule.group(1)

    for forbidden in (
        "window.pywebview",
        '"./bridge.js"',
        "current_path",
        "rel_path",
        "canonical",
        "search",
        "filter",
        "collapse",
        "ancestor",
    ):
        assert forbidden not in tree
    assert 'root.setAttribute("role", "tree");' in tree
    assert 'element.setAttribute("role", "treeitem");' in tree
    assert "root.tabIndex = 0;" in tree
    assert (
        'root.setAttribute("aria-activedescendant", activeElement.id);'
        in tree
    )
    assert 'root.removeAttribute("aria-activedescendant");' in tree


def test_tree_row_stripes_follow_visible_index_not_child_position(
    built_wheel: BuiltWheel,
) -> None:
    assets = _wheel_assets(built_wheel)
    app_css = assets["app.css"]
    assert not re.search(r"\.nami-tree-row:nth-child", app_css)
    assert re.search(
        r'^\.nami-file-list__grid \.nami-tree-row\[data-stripe="true"\] \{\s*'
        r"background: var\(--color-neutral-surface-subtle\);",
        app_css, re.M,
    )
    assert 'element.dataset.stripe = "true"' in assets["data_table.js"]


def test_flat_table_rule_block_paints_zebra_then_row_action_states(
    built_wheel: BuiltWheel,
) -> None:
    assets = _wheel_assets(built_wheel)
    app_css = assets["app.css"]
    tree = assets["data_table.js"]
    flat = tree[tree.index("function createFlatTable("):tree.index("function optionalCallback(")]

    # Flat rows and root carry their own classes and table roles, and take no
    # Tab stop, active row or key handling.
    assert "nami-tree" not in flat
    for required in (
        'root.classList.add("nami-data-table");',
        'root.classList.add("nami-data-table--row-action");',
        'root.setAttribute("role", "rowgroup");',
        'element.classList.add("nami-data-table__row");',
        'element.setAttribute("role", "row");',
        'cell.setAttribute("role", "cell");',
        'filler.classList.add("nami-data-table__row", "nami-data-table__row--filler");',
        'filler.ariaHidden = "true";',
        "filler.inert = true;",
    ):
        assert required in flat
    for forbidden in ("tabIndex", "keydown", '"focus"', ".focus(", "aria-activedescendant", ".id ="):
        assert forbidden not in flat

    # One ordered block: zebra, then hover, press and focus, each on the whole
    # row and only in row-action mode.
    row = ".nami-data-table--row-action .nami-data-table__row"
    enabled = ':has([data-row-action]:not(:disabled):not([aria-disabled="true"]))'
    ordered = (
        (".nami-data-table__row:nth-child(even)", "background: var(--color-neutral-surface-subtle);"),
        (f"{row}{enabled}:hover", "background: var(--color-neutral-surface-hover);"),
        (f"{row}{enabled}:active", "background: var(--color-neutral-surface-pressed);"),
        (
            f"{row}:has([data-row-action]:not(:disabled):focus-visible)",
            "inset 0 0 0 3px var(--color-focus-ring);",
        ),
    )
    positions = []
    for selector, declaration in ordered:
        rules = list(re.finditer(rf"^{re.escape(selector)} \{{([^}}]+)\}}", app_css, re.M))
        assert len(rules) == 1, selector
        assert declaration in rules[0].group(1), selector
        positions.append(rules[0].start())
    assert positions == sorted(positions)
    # A checking pair's select is aria-disabled, not :disabled; it paints alike.
    assert f'{row}:has([data-row-action]:is(:disabled, [aria-disabled="true"])) {{' in app_css
    assert '.nami-data-table--row-action [data-row-action]:is(:disabled, [aria-disabled="true"]) {' in app_css
    # In forced colors the shared button hover and press do not repaint it.
    assert re.search(
        r"@media \(forced-colors: active\) \{\s*"
        r'\.nami-data-table--row-action \[data-row-action\]\[aria-disabled="true"\]:is\(:hover, :active\) \{'
        r"\s*color: var\(--color-neutral-foreground-disabled\);\s*forced-color-adjust: auto;\s*\}\s*\}",
        app_css,
    )
    flat_selectors = [
        selector
        for selector in re.findall(r"^\s*([^{}@/]+?)\s*\{", app_css, re.M)
        if "nami-data-table" in selector
    ]
    assert all(".nami-tree" not in selector for selector in flat_selectors)
    assert all(
        selector.startswith(".nami-data-table--row-action ")
        for selector in flat_selectors
        if re.search(r":(hover|active|focus-visible)", selector)
    )

    # Only the base rule clears the action button's paint, so in high contrast
    # the forced-colors .nami-button:not(:disabled) hover and press rule wins.
    base = re.search(r"^\.nami-data-table--row-action \[data-row-action\] \{([^}]+)\}", app_css, re.M)
    assert base is not None
    for side in ("background", "border-color"):
        assert f"{side}: var(--color-semantic-transparent);" in base.group(1)
    rules = re.sub(r":has\((?:[^()]|\([^()]*\))*\)", "", re.sub(r"/\*.*?\*/", "", app_css, flags=re.S))
    assert not [
        selector
        for selector in re.findall(r"[^{},]*\[data-row-action\][^{},]*(?=[,{])", rules)
        if re.search(r":(hover|active)", selector)
        and "[data-row-action]:disabled" not in selector
        and '[data-row-action][aria-disabled="true"]' not in selector
    ]

    # Setup's two forced-colors rules, carried over verbatim.
    forced = re.search(
        r"@media \(forced-colors: active\) \{\s*"
        r"\.nami-data-table--row-action \[data-row-action\]:focus-visible \{\s*outline: none;\s*\}\s*"
        rf"{re.escape(row)}:has\(\[data-row-action\]:not\(:disabled\):focus-visible\) \{{\s*"
        r"outline: 2px solid var\(--color-focus-ring\);\s*outline-offset: -2px;\s*\}\s*\}",
        app_css,
    )
    assert forced is not None


def test_review_pages_scroll_the_list_only_through_the_table() -> None:
    """Every page scroll goes through the table, so its gesture record knows it (M2-B15)."""

    direct_writes = (
        r"\.scroll(?:Top|Left)\s*(?:[-+*/%&|^]|\*\*|<<|>>>?|&&|\|\||\?\?)?=(?!=)",
        r"\.scroll(?:To|By|IntoView(?:IfNeeded)?)?\s*\(",
        r"[\"']scroll(?:Top|Left)[\"']",
    )
    pages = ("plan_review.js", "inventory_review.js", "app.js", "review_surface.js", "row_menu.js", "table_columns.js")
    for name in pages:
        source = (PROJECT_ROOT / ASSET_ROOT / name).read_text(encoding="utf-8")
        # app.js keeps a review's left viewport as a record field, not a scroll.
        if name == "app.js":
            source = re.sub(r"\breview\.scrollTop\s*=(?!=)", "", source)
        for pattern in direct_writes:
            assert re.search(pattern, source) is None, (name, pattern)


def _js_spans(code: str) -> dict[str, tuple[int, int]]:
    """Each named function's body span in blanked code, matched by braces."""
    spans = {}
    for match in re.finditer(r"\bfunction\s+([A-Za-z_$][\w$]*)\s*\(", code):
        depth, index = 0, match.end() - 1
        while True:
            depth += {"(": 1, ")": -1}.get(code[index], 0)
            index += 1
            if depth == 0:
                break
        start = code.index("{", index)
        depth, index = 0, start
        while True:
            depth += {"{": 1, "}": -1}.get(code[index], 0)
            index += 1
            if depth == 0:
                break
        spans[match[1]] = (start, index)
    return spans


def _js_innermost(spans: dict[str, tuple[int, int]], index: int, outer: str) -> str:
    inside = [(end - start, name) for name, (start, end) in spans.items() if start <= index < end]
    return min(inside)[1] if inside else outer


# The table's active row is a node (M2-B15 D): setActive and clearActive alone
# write it, only the user's input in the table and a painted reply reach
# setActive, and a commit or re-mark finds the node's row by identity.
_ACTIVE_NODE_WRITERS = {"createTree", "setActive", "clearActive"}
_ACTIVE_CALLERS = {
    "setActive": {"onFocusIn", "commitWindow", "acceptRenderedIntent"},
    "acceptRenderedIntent": {"onFocus", "paintRows", "navigateTo", "revealActiveForRowKey"},
    "markRow": {"setActive", "attachActive"},
}
_NO_GEOMETRY = ("commitWindow", "attachActive", "refreshWindow")
_GEOMETRY = r"\bbounds\s*\(|getBoundingClientRect|clientHeight"
_ACTIVE_NODE_WRITE = r"(?<![.\w$])activeNodeId\s*(?:\*\*|<<|>>>|>>|&&|\|\||\?\?|[-+*/%&|^])?=(?!=)"


def _js_call_arguments(code: str, callee: str) -> list[str]:
    arguments = []
    for match in re.finditer(rf"(?<!function )(?<![.\w$]){callee}\s*\(", code):
        depth, index = 1, match.end()
        while depth:
            depth += {"(": 1, ")": -1}.get(code[index], 0)
            index += 1
        arguments.append(code[match.end():index - 1].strip())
    return arguments


def _active_owner_violations(source: str) -> list[str]:
    code = _js_code(source)
    start, end = _js_spans(code)["createTree"]
    code = code[start:end]
    spans = _js_spans(code)
    violations = [f"activeNodeId written in {name}" for name in sorted(
        {_js_innermost(spans, match.start(), "createTree")
         for match in re.finditer(_ACTIVE_NODE_WRITE, code)} - _ACTIVE_NODE_WRITERS)]
    for callee, allowed in _ACTIVE_CALLERS.items():
        callers = {_js_innermost(spans, match.start(), "createTree")
                   for match in re.finditer(rf"(?<!function )(?<![.\w$]){callee}\s*\(", code)}
        violations += [f"{callee} called from {name}" for name in sorted(callers - allowed)]
    # Each marked row is the active node's: the entry setActive takes the node
    # from, or the entry attachActive finds by the node.
    for name in _ACTIVE_CALLERS["markRow"]:
        start, end = spans.get(name, (0, 0))
        body = code[start:end]
        for argument in _js_call_arguments(body, "markRow"):
            by_node = re.fullmatch(r"[A-Za-z_$][\w$]*", argument) is not None and re.search(
                rf"activeNodeId\s*=\s*{re.escape(argument)}\.row\.node_id\b"
                rf"|\b{re.escape(argument)}\s*=[^;]*\.row\.node_id\s*===\s*activeNodeId\b", body) is not None
            if not by_node:
                violations.append(f"{name} marks a row apart from its node")
    # A commit or re-mark reads no geometry, itself or through a helper that does.
    helpers = {name for name, (start, end) in spans.items() if re.search(_GEOMETRY, code[start:end])}
    for name in _NO_GEOMETRY:
        start, end = spans.get(name, (0, 0))
        reads = "|".join([_GEOMETRY, *(rf"(?<![.\w$]){helper}\s*\(" for helper in sorted(helpers - {name}))])
        if end == 0:
            violations.append(f"{name} is missing")
        elif re.search(reads, code[start:end]) is not None:
            violations.append(f"{name} reads geometry")
    if re.search(r"\bviewportChanged\s*:\s*attachActive\b", code) is None:
        violations.append("viewportChanged is not attachActive")
    return violations


def test_the_tables_active_node_changes_only_through_its_named_writers() -> None:
    """A scroll, resize, Follow tick or window commit never chooses the active row (M2-B15 D)."""

    source = (PROJECT_ROOT / ASSET_ROOT / "data_table.js").read_text(encoding="utf-8")
    assert _active_owner_violations(source) == []


@pytest.mark.parametrize(("original", "mutation", "violation"), [
    ("    else detachActive();\n  }", "    else if (table.bounds()[0] >= 0) detachActive();\n  }",
     "attachActive reads geometry"),
    ("      attachActive();\n      // A row key", "      if (firstVisibleIndex() !== null) attachActive();\n      // A row key",
     "commitWindow reads geometry"),
    ("    activeElement = null;\n    root.removeAttribute", "    activeElement = null;\n    activeNodeId = null;\n    root.removeAttribute",
     "activeNodeId written in detachActive"),
    ("    if (entry !== undefined) markRow(entry);", "    if (entry !== undefined) setActive(entry, false);",
     "setActive called from attachActive"),
    ("viewportChanged: attachActive", "viewportChanged: () => {}", "viewportChanged is not attachActive"),
    ("      attachActive();\n      // A row key", "      markRow(entries[0]);\n      // A row key",
     "markRow called from commitWindow"),
    ("    else detachActive();\n  }",
     "    else if (renderedByIndex.has(activeVisibleIndex)) markRow(renderedByIndex.get(activeVisibleIndex));\n"
     "    else detachActive();\n  }",
     "attachActive marks a row apart from its node"),
    ("    else detachActive();\n  }",
     "    else {\n      const other = renderedByIndex.get(activeVisibleIndex);\n"
     "      if (other !== undefined) markRow(other); else detachActive();\n    }\n  }",
     "attachActive marks a row apart from its node"),
    ("      attachActive();\n      // A row key",
     "      activeNodeId ??= entries[0]?.row.node_id ?? null;\n      attachActive();\n      // A row key",
     "activeNodeId written in commitWindow"),
    ("    activeElement = null;\n    root.removeAttribute",
     "    activeElement = null;\n    activeNodeId ||= null;\n    root.removeAttribute",
     "activeNodeId written in detachActive"),
])
def test_the_active_node_owner_scan_flags_each_bypass(original: str, mutation: str, violation: str) -> None:
    source = (PROJECT_ROOT / ASSET_ROOT / "data_table.js").read_text(encoding="utf-8").replace("\r\n", "\n")
    assert source.count(original) == 1, original
    assert violation in _active_owner_violations(source.replace(original, mutation))


# The web client sends no relative highlight move (M2-B15 B2): every keyboard
# step is the table's named replace or extend. No asset names a move_up or
# move_down gesture, and the highlight run keeps no relative press record.
# bridge.js is exempt: its command builder still admits the protocol's
# relative gestures, which row_highlight.py keeps for other callers.
_RELATIVE_GESTURE = re.compile(r"""(["'`])move_(?:(?:up|down)(?![A-Za-z])|\$\{|\1)""")
_RELATIVE_RUN_FIELD = re.compile(r"(?<![\w$])(?:presses|boundary)(?![\w$])")


def _relative_highlight_violations(sources: dict[str, str]) -> list[str]:
    code = {name: _js_code(source) for name, source in sources.items()}
    violations = [f"{name} names a relative gesture: {match[0]}" for name, source in code.items()
                  if name != "bridge.js" for match in _RELATIVE_GESTURE.finditer(source)]
    start, end = _js_spans(code["app.js"]).get("queueRowHighlight", (0, 0))
    if end == 0:
        violations.append("queueRowHighlight is missing")
    for name, body in (("queueRowHighlight", code["app.js"][start:end]), ("row_highlight.js", code["row_highlight.js"])):
        violations += [f"{name} keeps a relative field: {match[0]}" for match in _RELATIVE_RUN_FIELD.finditer(body)]
    return violations


def test_the_web_client_sends_no_relative_highlight_move() -> None:
    assert _relative_highlight_violations(_source_assets()) == []


@pytest.mark.parametrize(("asset", "original", "mutation", "violation"), [
    ("app.js", '  const extending = gesture === "extend";\n',
     "  const extending = gesture === \"extend\";\n  const moving = gesture.startsWith('move_');\n",
     "app.js names a relative gesture: 'move_'"),
    ("row_highlight.js", '  return {move: event.key === "ArrowUp" ? -1 : 1, extend: event.shiftKey};',
     '  return `move_${event.key === "ArrowUp" ? "up" : "down"}${event.shiftKey ? "_extend" : ""}`;',
     "row_highlight.js names a relative gesture: `move_${"),
    ("data_table.js", '    highlight(extend ? "extend" : "replace", rendered?.row.node_id ?? null, true, index, from);',
     '    highlight(extend ? "move_down_extend" : "move_down", null);',
     'data_table.js names a relative gesture: "move_down'),
    ("app.js", "  const intent = { current, extending, version: 0,\n",
     "  const intent = { current, extending, version: 0, presses: [],\n",
     "queueRowHighlight keeps a relative field: presses"),
])
def test_the_relative_highlight_scan_flags_each_bypass(asset: str, original: str, mutation: str, violation: str) -> None:
    sources = _source_assets()
    assert sources[asset].count(original) == 1, original
    assert violation in _relative_highlight_violations({**sources, asset: sources[asset].replace(original, mutation)})


# A highlight run's row lookup reads only which item sits at a row (M2-B15 E):
# the shared reader compares no highlight revision, writes no review and reads
# through the page's table read owner, and queueRowHighlight looks rows up only
# through it. Inside the run a highlight revision is read only to choose the
# base, send it, check that a refusal's is newer, and check the paint read's.
_RUN_HIGHLIGHT_REVISION_SITES = (
    "receipt.highlight_revision > review.summary.highlight_revision",
    "const revision = summary.highlight_revision;",
    "summary.highlight_revision > revision",
    "window.highlight_revision !== summary.highlight_revision",
)


def _travel_lookup_violations(source: str) -> list[str]:
    code = _js_code(source)
    spans = _js_spans(code)
    violations = []
    start, end = spans.get("readTravelRow", (0, 0))
    reader = code[start:end]
    if end == 0:
        violations.append("readTravelRow is missing")
    if "highlight_revision" in reader:
        violations.append("readTravelRow compares a highlight revision")
    if re.search(r"\.\s*(?:summary|window)\s*=(?!=)", reader) is not None:
        violations.append("readTravelRow writes the review")
    if re.search(r"(?<![.\w$])tableReadOwner\s*\(", reader) is None:
        violations.append("readTravelRow bypasses the table read owner")
    start, end = spans.get("queueRowHighlight", (0, 0))
    run = re.sub(r"\s+", " ", code[start:end])
    calls = [len(re.findall(rf"(?<![.\w$]){name}\s*\(", run)) for name in ("readTravelRow", "readWindow")]
    if calls != [1, 1]:
        violations.append("queueRowHighlight looks up a row apart from readTravelRow")
    for site in _RUN_HIGHLIGHT_REVISION_SITES:
        run = run.replace(site, "", 1)
    if "highlight_revision" in run:
        violations.append("queueRowHighlight reads a highlight revision outside its base, send, resend and paint")
    return violations


def test_a_highlight_runs_row_lookup_reads_only_row_identity() -> None:
    assert _travel_lookup_violations(_source_assets()["app.js"]) == []


@pytest.mark.parametrize(("original", "mutation", "violation"), [
    ("  if (window === null || !current()) return null;\n  return {row:",
     "  if (window === null || !current() || window.highlight_revision !== 0) return null;\n  return {row:",
     "readTravelRow compares a highlight revision"),
    ("await readTravelRow(task, inventory, latest, viewRevision, target)",
     "await readWindow(review, latest, task.id, viewRevision, Math.max(0, target - 32), 256)",
     "queueRowHighlight looks up a row apart from readTravelRow"),
    ("            row = lookedUp = lookup.row;\n",
     "            if (lookup.highlight_revision !== summary.highlight_revision) return;\n"
     "            row = lookedUp = lookup.row;\n",
     "queueRowHighlight reads a highlight revision outside its base, send, resend and paint"),
    ("  const window = await tableReadOwner(task, inventory).request(current, () => inventory\n",
     "  const window = await Promise.resolve(current).then(() => inventory\n",
     "readTravelRow bypasses the table read owner"),
])
def test_the_travel_lookup_scan_flags_each_bypass(original: str, mutation: str, violation: str) -> None:
    source = _source_assets()["app.js"]
    assert source.count(original) == 1, original
    assert violation in _travel_lookup_violations(source.replace(original, mutation))


# A reread keeps the user's place (M2-B15 F): each page installs a new review in
# one constructor, which takes what it carries from carriedPresentation, and
# reads its windows through one anchored reader. getPlanWindow is called only
# by readPlanWindow and the travel lookup (row identity only); getInventoryWindow
# only by readInventoryWindow and Inventory's one-row reads (the reread's
# viewport anchor and the focused detail row). Same scan as REVIEW_READ_SITES,
# so a reference that is not a call counts; a spelling built at run time is
# invisible.
REVIEW_INSTALL_SITES = {
    "getPlanWindow": (r"\bgetPlanWindow\b", {"app.js"},
                      {("app.js", "import"): 1, ("app.js", "readPlanWindow"): 1, ("app.js", "readTravelRow"): 1}),
    "getInventoryWindow": (r"\bgetInventoryWindow\b", {"app.js"},
                           {("app.js", "import"): 1, ("app.js", "readInventoryReview"): 1,
                            ("app.js", "readInventoryWindow"): 1, ("app.js", "INVENTORY_DETAIL"): 1}),
    "review install": (rf"(?:\.\s*|\[\s*{_JS_QUOTE})(?:review|inventoryReview){_JS_QUOTE}?\s*\]?\s*"
                       r"(?:\|\||&&|\?\?)?=(?!=)", None,
                       {("app.js", "readPlanReview"): 1, ("app.js", "readInventoryReview"): 1}),
    "carriedPresentation": (r"\bcarriedPresentation\b", None,
                            {("app.js", "carriedPresentation"): 1, ("app.js", "readPlanReview"): 1,
                             ("app.js", "readInventoryReview"): 1}),
}


def _review_reader_violations(source: str) -> list[str]:
    violations = _review_read_owner_violations({"app.js": source}, REVIEW_INSTALL_SITES)
    code = _js_code(source)
    spans = _js_spans(code)
    for name in ("readPlanReview", "readInventoryReview"):
        start, end = spans.get(name, (0, 0))
        body = code[start:end]
        install = re.search(r"\.\s*(?:review|inventoryReview)\s*=\s*bindReview\(task,\s*\{", body)
        literal = "" if install is None else _js_expression_after(body, install.end() - 1)
        # The new review states the active node and position it carries.
        for key in ("activeNodeId", "scrollTop"):
            if re.search(rf"\b{key}\b", literal) is None:
                violations.append(f"{name}'s new review omits {key}")
        if re.search(r"(?<![.\w$])carried\b", literal) is None:
            violations.append(f"{name}'s new review reads nothing carried")
    start, end = spans.get("readPlanReview", (0, 0))
    reads = _js_call_arguments(code[start:end], "readPlanWindow")
    if len(reads) != 1 or re.search(r"(?<![.\w$])carried\b", reads[0]) is None:
        violations.append("readPlanReview does not anchor the carried node")
    return violations


def test_a_reread_carries_the_users_place_through_one_helper_and_anchored_readers() -> None:
    assert _review_reader_violations(_source_assets()["app.js"]) == []


@pytest.mark.parametrize(("original", "mutation", "violation"), [
    ("        const window = await readPlanWindow(task.id, viewRevision, offset, 256);",
     "        const window = await getPlanWindow(task.id, viewRevision, offset, 256);", "getPlanWindow"),
    ("window: readPlanWindow,", "window: getPlanWindow,", "getPlanWindow"),
    ("() => readPlanWindow(...args)).promise;", "() => (0, getPlanWindow)(...args)).promise;", "getPlanWindow"),
    ("  return readPlanWindow(task.id, summary.view_revision, offset, 256);",
     "  const read = getPlanWindow;\n  return read(task.id, summary.view_revision, offset, 256);", "getPlanWindow"),
    ("  fetch: (task, revision, offset) => readInventoryWindow(task.id, revision, offset, 256),",
     "  fetch: (task, revision, offset) => getInventoryWindow(task.id, revision, offset, 256),", "getInventoryWindow"),
    ("    retireInventoryDetail(review);\n    const invalidation = invalidateInventoryReview(task);",
     "    retireInventoryDetail(review);\n    task.review.inventoryReview = {...review};\n"
     "    const invalidation = invalidateInventoryReview(task);", "review install"),
    ("    retireInventoryDetail(review);\n    const invalidation = invalidateInventoryReview(task);",
     "    retireInventoryDetail(review);\n    task.review['review'] ??= review;\n"
     "    const invalidation = invalidateInventoryReview(task);", "review install"),
    ("    const carried = carriedPresentation(INVENTORY_SURFACE, previousReview, summary);",
     "    const carried = {activeNodeId: previousReview?.activeNodeId, scrollTop: previousReview?.scrollTop ?? 0};",
     "carriedPresentation"),
    ("      scrollTop: carried?.scrollTop,\n", "", "readPlanReview's new review omits scrollTop"),
    ("      activeNodeId: carried?.activeNodeId ?? null,\n      scrollTop: carried?.scrollTop,\n",
     "      activeNodeId: reviewOwner?.activeNodeId ?? null,\n      scrollTop: reviewOwner?.scrollTop,\n",
     "readPlanReview's new review reads nothing carried"),
    ("readPlanWindow(task.id, summary.view_revision, 0, 256, carried?.activeNodeId ?? null)",
     "readPlanWindow(task.id, summary.view_revision, 0, 256)", "readPlanReview does not anchor the carried node"),
])
def test_the_review_reader_scan_flags_each_bypass(original: str, mutation: str, violation: str) -> None:
    source = _source_assets()["app.js"].replace("\r\n", "\n")
    assert source.count(original) == 1, original
    assert any(found.startswith(violation) for found in _review_reader_violations(source.replace(original, mutation)))


@pytest.mark.supplemental_node
def test_supplemental_node_tree_probe_uses_production_modules(
    tree_window_fixture: TreeWindowFixture,
) -> None:
    node = _node_executable()
    if node is None:
        pytest.skip("Node.js is unavailable for the supplemental tree probe")
    probe = PROJECT_ROOT / "tests" / "assets" / "tree_probe.mjs"
    probe_source = probe.read_text(encoding="utf-8")
    asset_root = (
        PROJECT_ROOT / "namisync" / "interfaces" / "web" / "assets"
    )
    assert "Array.from({length: 256}" not in probe_source
    assert "fixtureViews.maximum" in probe_source
    assert "fixtureViews.empty" in probe_source
    assert "fixtureViews.tail" in probe_source

    completed = run_node_probe(
        [
            str(node),
            str(probe),
            str(asset_root / "data_table.js"),
            str(asset_root / "render.js"),
            str(tree_window_fixture.path.resolve()),
            tree_window_fixture.sha256,
        ],
        timeout=10,
    )

    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert completed.stderr == ""
    assert json.loads(completed.stdout) == {
        "fixture_schema": TREE_WINDOW_FIXTURE_SCHEMA,
        "fixture_sha256": tree_window_fixture.sha256,
        "fixture_size": tree_window_fixture.size,
    }


@pytest.mark.supplemental_node
def test_supplemental_node_inert_text_rejects_before_coercion() -> None:
    node = _node_executable()
    if node is None:
        pytest.skip("Node.js is unavailable for the supplemental render probe")
    probe = PROJECT_ROOT / "tests" / "assets" / "render_text_probe.mjs"
    renderer = (
        PROJECT_ROOT
        / "namisync"
        / "interfaces"
        / "web"
        / "assets"
        / "render.js"
    )

    completed = run_node_probe(
        [str(node), str(probe), str(renderer)],
        timeout=10,
    )

    assert completed.returncode == 0, completed.stdout + completed.stderr


@pytest.mark.supplemental_node
def test_supplemental_node_byte_formatter_uses_binary_units_and_bigints() -> None:
    node = _node_executable()
    if node is None:
        pytest.skip("Node.js is unavailable for the supplemental render probe")
    probe = PROJECT_ROOT / "tests" / "assets" / "render_byte_formatter_probe.mjs"
    completed = run_node_probe(
        [str(node), str(probe), str(PROJECT_ROOT / ASSET_ROOT / "format.js")],
        timeout=10,
    )

    assert completed.returncode == 0, completed.stdout + completed.stderr


def test_shared_date_formatter_uses_local_minutes_and_omits_unavailable_values() -> None:
    node = _node_executable()
    assert node is not None, "Node.js is required for date formatting"
    completed = run_node_probe([
        str(node), str(PROJECT_ROOT / "tests/assets/render_date_formatter_probe.mjs"),
        str(PROJECT_ROOT / ASSET_ROOT / "format.js"),
    ], timeout=10)
    assert completed.returncode == 0, completed.stdout + completed.stderr


@pytest.mark.parametrize(
    "mutation",
    [
        "node.innerHTML = hostile;",
        "node.outerHTML=hostile;",
        'node.insertAdjacentHTML("beforeend", hostile);',
        "document.write(hostile);",
        "frame.srcdoc = hostile;",
        "new DOMParser().parseFromString(hostile, mime);",
        "range.createContextualFragment(hostile);",
        'node.setAttribute(name, hostile);',
        "link.href = hostile;",
        "image.src = hostile;",
        "node.style = hostile;",
        "node.cssText = hostile;",
        "node.onclick = hostile;",
        "eval(hostile);",
        "new Function(hostile);",
        'setTimeout("hostile()", 1);',
        'setInterval("hostile()", 1);',
    ],
)
def test_br_g_32_sink_scan_catches_counterexample_mutations(
    mutation: str,
) -> None:
    assert _active_sink_hits(mutation)


def test_browser_command_policy_is_an_exact_mirror_of_the_native_table() -> None:
    source = (
        PROJECT_ROOT
        / "namisync"
        / "interfaces"
        / "web"
        / "assets"
        / "bridge.js"
    ).read_text(encoding="utf-8")
    match = re.search(
        r"const COMMAND_POLICY_JSON = `([\s\S]*?)`;",
        source,
    )
    assert match is not None
    browser_policy = json.loads(match.group(1))
    commands = production_command_specs(
        picker=lambda: None,
        slots=object(),  # type: ignore[arg-type]
        registry=object(),  # type: ignore[arg-type]
        cosmetics=object(),  # type: ignore[arg-type]
        shell_ready=lambda _generation: None,
        readiness_echo=lambda _generation, _challenge: False,
    )
    native_policy = {
        name: {
            "response_policy": spec.response_policy.value,
            "retry": spec.retry.value,
            "phase": spec.phase.value,
        }
        for name, spec in commands.items()
    }

    assert_browser_command_policy(browser_policy)
    assert_browser_command_policy(native_policy)


def test_ready_transition_cannot_overwrite_a_native_close_status(
    built_wheel: BuiltWheel,
) -> None:
    app = _wheel_assets(built_wheel)["app.js"]

    assert "acknowledgeShellReady," in app
    assert "BridgeTransportError," in app
    assert "echoReadiness," in app
    assert "markBridgeOperational," in app
    assert "whenBridgeApiReady," in app
    assert app.index("installReadinessReceiver(") < app.index(
        "installAppearanceReceiver("
    )
    assert app.index("installThemeSelector(") < app.index(
        "installAppearanceReceiver("
    )
    assert app.index("installAppearanceReceiver(") < app.index(
        "app.append(rail.element, panel.element);"
    )
    startup = app.split("async function finishStartup(", 1)[1]
    assert startup.index("whenBridgeApiReady()") < startup.index(
        "acknowledgeShellReady()"
    )
    assert startup.index("acknowledgeShellReady()") < startup.index(
        "readiness.whenReceivedAfter(readinessBaseline)"
    )
    assert startup.index(
        "readiness.whenReceivedAfter(readinessBaseline)"
    ) < startup.index("echoReadiness(challenge)")
    assert startup.index("echoReadiness(challenge)") < startup.index(
        "markBridgeOperational()"
    )
    assert "for (let attempt = 0; attempt < 2 && !acknowledged;" in startup
    assert startup.count("echoReadiness(challenge)") == 1
    assert "error instanceof BridgeTransportError" in startup
    assert "attempt > 0" in startup
    assert "if (!acknowledged)" in startup
    assert "appearance.whenAppliedAfter" not in startup
    assert startup.index("markBridgeOperational()") < startup.index(
        "void theme.open(appliedPresentationRevision);"
    )
    assert startup.index(
        "void theme.open(appliedPresentationRevision);"
    ) < startup.index("renderHostCause(HOST_IDLE);")
    assert "await theme.open()" not in startup
    assert "void theme.refresh(revision);" in app
    assert 'window.addEventListener("pywebviewready"' not in app
    assert "const readinessBaseline = readiness.revision();" in startup
    assert "StartupSupersededError" not in app
    assert "error instanceof BridgeTransportError" in app
    assert 'status.dataset.state === "starting"' in startup
    assert startup.count("renderHostCause(HOST_IDLE)") == 1


def test_sh_g_7_packaged_shell_has_accessible_process_live_blank_tasks(
    built_wheel: BuiltWheel,
) -> None:
    assets = _wheel_assets(built_wheel)
    index = assets["index.html"]
    app = assets["app.js"]
    rail = assets["rail.js"]
    panels = assets["panels.js"]
    shell = "\n".join((app, rail, panels))

    assert '<main id="app">' in index
    assert index.count('id="host-status"') == 1
    assert '<p id="host-status" role="status" aria-live="polite" data-state="starting">Starting...</p>' in index
    assert '<span class="nami-field__label" id="theme-mode-label">Theme</span>' in index
    assert '<div class="nami-combobox" data-value="system" id="theme-mode">' in index
    assert 'class="nami-combobox__trigger"' in index
    assert 'role="combobox"' in index
    assert 'aria-haspopup="listbox"' in index
    assert 'aria-controls="theme-options"' in index
    assert 'id="theme-options" role="listbox"' in index
    assert re.findall(
        r'class="nami-combobox__option"[^>]+data-value="([a-z]+)"[^>]*>.*?<span>([A-Za-z]+)</span>',
        index,
    ) == [("system", "System"), ("light", "Light"), ("dark", "Dark")]
    assert "<select" not in index
    assert '<main id="app" aria-live=' not in index
    assert 'ariaLabel = "Task navigation";' in rail
    assert 'renderText(heading, "Tasks");' in rail
    assert 'renderText(emptyText, "New Task");' in rail
    assert 'emptySlot.classList.add("nami-button", "nami-task-rail__empty-slot");' in rail
    assert 'panel.ariaLabel = task === null ? "Work area" : `Work area — ${record.taskLabel(task)}`;' in panels
    assert 'panel.setAttribute("role", "region");' in panels
    assert 'renderText(empty, "No task selected.");' in panels
    assert "tabIndex" not in rail
    assert "tabIndex" not in panels
    assert 'rail.classList.add("nami-task-rail");' in rail
    assert 'rail.classList.add("nami-card"' not in rail
    assert 'panel.classList.add("nami-work-panel");' in panels
    assert "app.append(rail.element, panel.element);" in app
    assert 'create.append(createIcon(document, "add-square-multiple", "lg"));' in rail
    assert 'create.ariaLabel = "New task";' in rail
    assert 'close.append(createIcon(document, "dismiss", "sm"));' in rail
    assert "entry.close.title = entry.close.ariaLabel;" in rail
    assert 'document.createElement("h2")' not in panels
    assert '"./plan_review.js"' in panels
    assert '"./integrity.js"' not in app + panels
    assert "createPlanReviewPanel" in panels
    assert 'status.dataset.state === "starting"' in app

    theme = assets["theme.js"]
    # The trigger shows the selected theme's label from theme.js, as the options show it.
    assert 'const THEME_LABELS = Object.freeze({ system: "System", light: "Light", dark: "Dark" });' in theme
    assert "renderText(valueElement, THEME_LABELS[theme]);" in theme
    assert "export function installThemeCombobox(root)" in theme
    assert "popup.style.inlineSize" in theme
    assert "window.innerHeight - popupBounds.height" in theme
    assert 'trigger.ariaExpanded = "true"' in theme
    assert 'root.dispatchEvent(new Event("change", { bubbles: true }))' in theme
    assert "#host-status" not in theme

    assert "window.pywebview" not in shell
    assert '"./bridge.js"' not in rail + panels
    assert "dispatch(" not in rail + panels
    assert "innerHTML" not in shell
    assert re.search(r"\.textContent\s*=(?!=)", shell) is None
    assert not re.search(r"task-[0-9a-f]{32}", shell)
    assert not re.search(r"[0-9a-f]{32}", shell)


def test_shell_styles_use_semantic_tokens(built_wheel: BuiltWheel) -> None:
    assert "--palette-" not in _wheel_assets(built_wheel)["app.css"]


def test_sticky_table_header_focus_does_not_scroll_its_list(
    built_wheel: BuiltWheel,
) -> None:
    # Chromium scrolls a list when focus lands inside its start scroll
    # padding, which the sticky header occupies; the header's controls offset
    # it so Tab between them leaves the rows where they are.
    components_css = _wheel_assets(built_wheel)["components.css"]
    single = re.search(r"\.nami-table-scroll--single \{([^}]*)\}", components_css)
    assert single is not None
    assert "scroll-padding-block-start: var(--file-row-h);" in single.group(1)
    header = re.search(
        r"\.nami-table-scroll--single \.nami-table__header \* \{([^}]*)\}",
        components_css,
    )
    assert header is not None
    assert "scroll-margin-block-start: calc(-1 * var(--file-row-h));" in header.group(1)


def test_gui_s9_scrollbars_and_table_overflow_stay_css_owned(
    built_wheel: BuiltWheel,
) -> None:
    assets = _wheel_assets(built_wheel)
    components_css = assets["components.css"]
    owners = (
        "html",
        ".nami-work-panel",
        ".nami-task-rail__items",
        ".nami-setup__recent-popup",
        ".nami-table-scroll",
        ".nami-table__body",
        ".nami-tree",
        ".nami-combobox__popup",
    )

    before_scrollbars, separator, remainder = components_css.partition(
        "@media (forced-colors: none) {"
    )
    assert separator
    scrollbar_rules, separator, after_scrollbars = remainder.partition("\n}\n")
    assert separator
    assert "::-webkit-scrollbar" not in before_scrollbars + after_scrollbars
    scrollbar_selectors = re.findall(
        r"(?s)[{}]([^{}]*::-webkit-scrollbar[^{}]*)\{",
        "{" + scrollbar_rules,
    )
    assert scrollbar_selectors
    for owner in owners:
        assert any(owner in selectors for selectors in scrollbar_selectors)
    assert "scrollbar-gutter: stable;" in components_css
    assert "overflow-x: auto;" in components_css
    assert "overflow-y: auto;" in components_css
    assert all(
        "scrollbar" not in source
        for name, source in assets.items()
        if name.endswith(".js")
    )

    app_css = assets["app.css"]
    assert "--nami-table-columns: var(--setup-recent-columns);" in app_css
    assert "--nami-table-columns: var(--setup-batch-columns);" in app_css
    assert "grid-template-columns: var(--nami-table-columns);" in app_css


_NATIVE_TABLE_TAGS = "table|thead|tbody|tfoot|tr|th|td|caption|colgroup|col"


def _native_table_uses(assets: dict[str, str]) -> list[str]:
    """Native table elements built in JS or HTML, or selected by CSS type."""
    created = re.compile(rf"""createElement\(\s*["'`]({_NATIVE_TABLE_TAGS})["'`]""", re.IGNORECASE)
    markup = re.compile(rf"<({_NATIVE_TABLE_TAGS})[\s>/]", re.IGNORECASE)
    selected = re.compile(rf"(?<![\w.#-])({_NATIVE_TABLE_TAGS})(?![\w-])", re.IGNORECASE)
    uses = []
    for name, source in assets.items():
        if name.endswith((".js", ".html")):
            uses += [f"{name}: {match.group(0)}" for pattern in (created, markup)
                     for match in pattern.finditer(source)]
        if name.endswith(".css"):
            for prelude in re.findall(r"([^{};]+)\{", re.sub(r"(?s)/\*.*?\*/", "", source)):
                if not prelude.strip().startswith("@"):
                    selector = re.sub(r"\[[^\]]*\]", "", prelude)
                    uses += [f"{name}: {prelude.strip()}" for _ in selected.finditer(selector)]
    return uses


def test_m2_a7_shipped_assets_build_no_native_tables(built_wheel: BuiltWheel) -> None:
    # Every desktop table is the shared div data table; a native table element
    # or a type selector for one would sidestep its rows, roles and geometry.
    assert _native_table_uses(_wheel_assets(built_wheel)) == []
