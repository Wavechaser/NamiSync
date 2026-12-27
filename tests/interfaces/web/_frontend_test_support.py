"""Shared helpers for frontend asset and Node.js tests."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Mapping, Sequence

from _headed_native import run_suspended, scenario_deadline


ASSET_ROOT = "namisync/interfaces/web/assets/"
# Authored development catalog, independent of generated runtime declarations.
ICON_CATALOG_PATH = Path(__file__).parents[3] / "tools" / "repo" / "icons.json"
ICON_CATALOG = json.loads(ICON_CATALOG_PATH.read_text(encoding="utf-8"))
ICON_GLYPHS = tuple(ICON_CATALOG["glyphs"])
ICON_MASK_FILES = {
    f"{glyph}:{size}": (
        f"{ICON_CATALOG['filled'].get(glyph, glyph).replace('-', '_')}_{ICON_CATALOG['fallbacks'].get(glyph, {}).get(size, native)}_{'filled' if glyph in ICON_CATALOG['filled'] else 'regular'}.svg"
    )
    for glyph in ICON_GLYPHS
    for size, native in (("sm", 16), ("md", 20), ("lg", 24))
}
ICON_FILES = tuple(sorted(set(ICON_MASK_FILES.values())))


INITIAL_ASSETS = {
    "app.css",
    "app.js",
    "appearance.js",
    "about.js",
    "legal_content.js",
    "bridge.js",
    "calendar.js",
    "causes.js",
    "close_finished.js",
    "components.css",
    "execution_confirmation.js",
    "file_row.js",
    "filter_menu.js",
    "format.js",
    "history.js",
    "history_commands.js",
    "data.js",
    "data_commands.js",
    "page_parts.js",
    "row_menu.js",
    "table_columns.js",
    "table_controller.js",
    "icons.js",
    "icons/LICENSE.txt",
    "icons/SOURCE.json",
    *(f"icons/{filename}" for filename in ICON_FILES),
    "index.html",
    "integrity.js",
    "inventory_review.js",
    "navigation.js",
    "panels.js",
    "plan.js",
    "preset_commands.js",
    "presets.js",
    "plan_review.js",
    "rail.js",
    "task_status.js",
    "task_record.js",
    "task_commands.js",
    "setup_commands.js",
    "session_commands.js",
    "review_commands.js",
    "startup_commands.js",
    "read_token.js",
    "readiness.js",
    "render.js",
    "setup.js",
    "volumes.js",
    "comparison.js",
    "storage_chart.js",
    "settings.js",
    "settings_commands.js",
    "theme_commands.js",
    "tokens.css",
    "theme.js",
    "data_table.js",
    "row_highlight.js",
    "view_selector.js",
    "review_details.js",
    "review_toolbar.js",
    "review_status.js",
    "review_surface.js",
}
# The shared review parts (M2-A6a), including the menus the surface composes,
# and the design-system classes they also use; any other class a part names,
# other than as a `.selector` reference, is owned by that part.
REVIEW_SURFACE_PARTS = (
    "view_selector.js", "review_status.js", "review_toolbar.js", "review_details.js", "review_surface.js",
    "row_menu.js", "filter_menu.js",
)
DESIGN_SYSTEM_CLASSES = frozenset({
    "nami-button", "nami-button--clear", "nami-button--icon", "nami-button--primary", "nami-button--secondary",
    "nami-card", "nami-hyperlink-button", "nami-input", "nami-segmented", "nami-segmented__item", "nami-shell__guidance",
    "nami-progress", "nami-progress__bar", "nami-progress--indeterminate", "nami-menu", "nami-menu__item",
})
CLASS_TOKEN = re.compile(r"nami-[a-z0-9]+(?:(?:__|--|-)[a-z0-9]+)*")
_NAMED_CLASS = re.compile(r"(?<!\.)" + CLASS_TOKEN.pattern)


def shared_part_classes(sources: Mapping[str, str]) -> frozenset[str]:
    """Classes the shared review parts own, from their sources by file name."""
    return frozenset(
        name for part in REVIEW_SURFACE_PARTS for name in _NAMED_CLASS.findall(sources[part])
    ) - DESIGN_SYSTEM_CLASSES


def _node_executable() -> Path | None:
    configured = os.environ.get("NAMISYNC_TEST_NODE")
    if configured is not None:
        return Path(configured)
    installed = shutil.which("node")
    return Path(installed) if installed is not None else None


_NODE_JOB_MEMORY_BYTES = 512 * 1024 * 1024
_NODE_OUTPUT_BYTES = 1024 * 1024


def copy_probe_modules(destination: Path) -> None:
    """Stage the sibling imports of a probe before a test amends it."""
    for module in (Path(__file__).parents[2] / "assets").glob("*.mjs"):
        shutil.copyfile(module, destination / module.name)


def run_node_probe(
    command: Sequence[str | os.PathLike[str]], *, timeout: float,
) -> subprocess.CompletedProcess[str]:
    """Run a short Node probe in a preassigned, memory-bounded Windows Job."""

    actual_command = tuple(os.fspath(part) for part in command)
    deadline = scenario_deadline(timeout)
    environment = os.environ.copy()
    with (
        tempfile.TemporaryDirectory(prefix="namisync-node-") as asset_work,
        open(os.devnull, "rb") as stdin,
        tempfile.TemporaryFile() as stdout,
        tempfile.TemporaryFile() as stderr,
    ):
        environment["NAMISYNC_TEST_ASSET_WORK"] = asset_work
        returncode = run_suspended(
            actual_command, cwd=Path.cwd(), streams=(stdin, stdout, stderr),
            environment=environment, memory_limit=_NODE_JOB_MEMORY_BYTES, deadline=deadline,
        )
        output = []
        for name, stream in (("stdout", stdout), ("stderr", stderr)):
            stream.seek(0)
            content = stream.read(_NODE_OUTPUT_BYTES + 1)
            if len(content) > _NODE_OUTPUT_BYTES:
                raise AssertionError(f"Node probe {name} exceeded 1 MiB")
            output.append(content.decode("utf-8", errors="replace"))
    return subprocess.CompletedProcess(actual_command, returncode, *output)
