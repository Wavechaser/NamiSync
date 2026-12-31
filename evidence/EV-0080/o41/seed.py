import json, os, subprocess, sys
from pathlib import Path

d = Path(__file__).resolve().parent
local = d/'seed-local'
local.mkdir()
db = d/'seed'
db.mkdir()
for n in range(1, 33):
    folder = d/'fixtures'/f'location-{n:02}'
    folder.mkdir(parents=True)
    (folder/'file.txt').write_bytes(b"one file\n")
    result = subprocess.run([sys.executable, '-m', 'namisync', 'inventory', str(folder),
        '--database', str(db/'ledger.db'), '--history-database', str(db/'history.db'), '--json'],
        cwd=d/'A', env={**os.environ,'LOCALAPPDATA':str(local)}, capture_output=True, timeout=60)
    if result.returncode:
        raise ValueError(result.stdout[-1200:],result.stderr[-1200:])
    assert int(json.loads(result.stdout)['location']['location_id']) == n
print('seeded',n, list(db.iterdir()))
