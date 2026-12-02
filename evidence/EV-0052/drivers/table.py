"""One line per run: settled-window medians, adoption busy/loaded counts, host handle census."""

import json
import sys
from pathlib import Path

from summarize import RUNS, summarize


def line(name: str) -> dict:
    run = RUNS / name
    result = json.loads((run / "result.json").read_text(encoding="utf-8"))
    settled = summarize(run).get("settled", {})
    host = settled.get("host", {})
    renderer = settled.get("webview2-renderer", {})
    status = result.get("status_after_reload", {})
    details = result.get("rail_after_reload", {}).get("details", {})
    census = result.get("handles_settled") or {}
    host_census = {}
    if isinstance(census, dict) and "error" not in census:
        pythons = [v for k, v in census.items() if k.startswith("python:")]
        if pythons:
            host_census = max(pythons, key=lambda types: sum(types.values()))
    return {
        "run": name, "complete": result.get("complete"),
        "host_mib": host.get("private_mib"), "host_handles": host.get("handles"), "host_threads": host.get("threads"),
        "renderer_mib": renderer.get("private_mib"), "renderer_threads": renderer.get("threads"),
        "job_mib": settled.get("job", {}).get("private_mib"), "job_threads": settled.get("job", {}).get("threads"),
        "calls": status.get("calls"), "busy": status.get("busy"), "admitted_high": status.get("admitted_high"),
        "loaded": sum(v for k, v in details.items() if k.endswith("required.") or k == "Execution completed."),
        "census_total": sum(host_census.values()) if host_census else None,
        "census_thread": host_census.get("Thread"), "census_event": host_census.get("Event"),
    }


if __name__ == "__main__":
    for name in sys.argv[1:]:
        print(json.dumps(line(name)))
