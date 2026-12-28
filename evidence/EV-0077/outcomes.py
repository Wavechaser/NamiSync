"""Independent observation of pytest terminal categories in the controller."""
import json, os
from pathlib import Path
os.environ.pop("PYTEST_PLUGINS")
destination = Path(os.environ.pop("O6_RESULT"))

def pytest_terminal_summary(terminalreporter):
    if destination.exists():
        destination_ = destination.with_suffix(".retry.json")
    else:
        destination_ = destination
    rows = []
    for category, reports in terminalreporter.stats.items():
        if category in ("", "warnings", "deselected"):
            continue
        for report in reports:
            reason = report.longrepr[2] if category == "skipped" else ""
            rows.append((report.nodeid, category, reason))
    with destination_.open("x", encoding="utf-8") as f:
        json.dump(rows, f)
