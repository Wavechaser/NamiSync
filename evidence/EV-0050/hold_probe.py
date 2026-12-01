"""Scratch Down-hold probe (study build/m2-loading-20261201); untracked, not product/tool code.

Reuses table_loading's installed runner and asset hooks; replaces only the driver half.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from uuid import uuid4

from . import table_loading as tl
from ._child import run_child

tl.PROBE = Path(__file__).with_name("hold_probe.mjs")
MODULE = "tools.performance.hold_probe"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    choice = parser.add_mutually_exclusive_group(required=True)
    choice.add_argument("--child", choices=tl.CASES)
    choice.add_argument("--run", choices=tl.CASES)
    parser.add_argument("--launch-token")
    parser.add_argument("--installed-root", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("a new --output path is required")
    if args.child:
        receipt = tl._run_installed(args.child, args.output, args.launch_token)
    else:
        root = args.installed_root.resolve()
        token = uuid4().hex
        evidence = args.output.with_name(f"{args.output.stem}-{token}-assets")
        with tl.instrumented_assets(root, evidence) as hashes:
            receipt = run_child(MODULE, ["--child", args.run, "--launch-token", token],
                                output=args.output, installed_root=root)
        manifest = json.loads((evidence / "manifest.json").read_text(encoding="utf-8"))
        receipt["instrumentation"] = {"hashes": hashes, "restored": manifest.get("restored"), "assets": str(evidence)}
        if Path(receipt["runtime"]["namisync_file"]).resolve() != (root / "namisync/__init__.py").resolve():
            raise ValueError("hold probe did not import the installed product")
        browser = receipt.get("browser")
        if not isinstance(browser, dict) or browser.get("complete") is not True:
            args.output.write_text(json.dumps(receipt, ensure_ascii=False) + "\n", encoding="utf-8")
            raise ValueError("hold probe incomplete: " + str((browser or {}).get("error"))[:512])
    args.output.write_text(json.dumps(receipt, ensure_ascii=False) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
