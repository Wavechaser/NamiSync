"""M2-B2: list printable strings mentioning scrollbar features in the installed WebView2 runtime DLLs."""
import mmap
import re
import sys

pattern = re.compile(rb'[\x20-\x7e]{0,80}(?:[Oo]verlay[Ss]crollbar|Fluent[A-Za-z]*[Ss]crollbar|[Ss]crollbar[A-Za-z]*Fluent|ScrollbarWinStyle)[\x20-\x7e]{0,80}')
found = {}
for path in sys.argv[2:]:
    with open(path, 'rb') as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as m:
        for hit in pattern.finditer(m):
            s = hit.group(0).decode('ascii', 'replace')
            found.setdefault(s, set()).add(path.rsplit('\\', 1)[-1])
lines = [f'{", ".join(sorted(v))}\t{k}' for k, v in sorted(found.items())]
with open(sys.argv[1], 'w', encoding='utf-8') as f:
    f.write('\n'.join(lines) + '\n')
print(len(lines))
print('\n'.join(lines[:200]))
