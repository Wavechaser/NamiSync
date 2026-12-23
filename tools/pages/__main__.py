"""Build the project pages: ``python -m tools.pages [PAGE ...] [--output DIR]``."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
from typing import Sequence

from . import architecture, history, plan
from ._common import ROOT, PageError, render

PAGES = ("history", "architecture", "plan")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m tools.pages",
        description="Build standalone HTML pages about NamiSync from this checkout.",
    )
    parser.add_argument("pages", nargs="*", choices=PAGES, metavar="PAGE",
                        help="history, architecture or plan; all three when omitted")
    parser.add_argument("--output", type=Path, default=ROOT / "build" / "pages",
                        help="folder for the pages (default: build/pages); existing pages are replaced")
    parser.add_argument("--transcripts", type=Path,
                        help="Claude Code transcript folder for the history page's session lane "
                             "(default: this checkout's folder under ~/.claude/projects)")
    parser.add_argument("--no-sessions", action="store_true", help="leave the history page's session lane empty")
    parser.add_argument("--no-test-count", action="store_true",
                        help="skip collecting the test suite for the architecture page's test figure")
    args = parser.parse_args(argv)

    out = args.output.resolve()
    try:
        for page in args.pages or PAGES:
            warnings: list[str] = []
            if page == "history":
                folder = None if args.no_sessions else (args.transcripts or history.transcripts_dir(ROOT))
                data = history.collect(ROOT, transcripts=folder)
                path = render("history.html", data, out / "namisync-history.html")
                print(f"{path}  {len(data['tasks'])} tasks, {sum(data['commits'].values())} commits, "
                      f"{len(data['sessions'])} sessions")
            elif page == "architecture":
                data, warnings = architecture.collect(ROOT, tests=not args.no_test_count)
                path = render("architecture.html", data, out / "namisync-architecture.html")
                print(f"{path}  {len(data['nodes'])} blocks, {len(data['edges'])} wires, "
                      f"{len(data['contracts'])} contracts, {len(data['traces'])} traces")
            else:
                path, count, warnings = plan.build(ROOT, out / "namisync-m2-plan.html")
                print(f"{path}  {count} checkpoints")
            for warning in warnings:
                print(f"warning: {warning}", file=sys.stderr)
    except PageError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
