from pathlib import Path
import os, sys

root = Path(__file__).resolve().parent / sys.argv[1]
root.mkdir()
for name in ('source', 'repeat', 'empty'):
    (root / name).mkdir()
count = int(sys.argv[2])
for i in range(count):
    rel = f'd{i//100:04}/file{i:06}.bin'
    for tree in ('source', 'repeat'):
        path = root / tree / rel
        if i % 100 == 0:
            path.parent.mkdir()
        path.write_bytes(b'x' * (10 + i % 1000 + int(tree == 'repeat' and i%200 == 0)))
        os.utime(path, (1700000000, 1700000000))
