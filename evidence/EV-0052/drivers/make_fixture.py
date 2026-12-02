"""Deterministic read-only source: N files of 32 bytes, 100 per directory (release Scale shape)."""

import hashlib
import os
import sys
from pathlib import Path

FIXED_MTIME = 1_577_836_800


def main() -> int:
    root, files = Path(sys.argv[1]), int(sys.argv[2])
    source = root / "source"
    source.mkdir(parents=True, exist_ok=False)
    for index in range(files):
        directory = source / f"d{index // 100:04}"
        directory.mkdir(exist_ok=True)
        path = directory / f"f{index:06}.bin"
        path.write_bytes(hashlib.sha256(f"a9:{index}".encode()).digest())
        os.utime(path, (FIXED_MTIME, FIXED_MTIME))
    print(source, files)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
