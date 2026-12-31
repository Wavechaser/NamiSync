"""Use an independent copy of the same closed Baseline ledger for each fresh Inventory."""
import hashlib, os, shutil, sqlite3, subprocess, sys, json
from pathlib import Path
here=Path(__file__).resolve().parent
seed=here/'runs'/'seed-checked-A1'
assert json.loads((seed/'raw.json').read_text())['evidence']==100000
ledger=here/'baseline.db'
if not ledger.exists():
    with sqlite3.connect((seed/'ledger.db').as_uri()+'?mode=ro',uri=True) as original, sqlite3.connect(ledger) as snapshot:
        original.backup(snapshot)
        assert snapshot.execute("SELECT count(*) FROM inventory WHERE content_digest IS NOT NULL").fetchone()==(100000,)
    snapshot.close()
    original.close()
history=here/'baseline-history.db'
if not history.exists():
    with sqlite3.connect((seed/'history.db').as_uri()+'?mode=ro',uri=True) as original, sqlite3.connect(history) as snapshot:
        original.backup(snapshot)
    snapshot.close()
    original.close()
if len(sys.argv)==4:
    tag,a,b=sys.argv[1:]
    for i,k in enumerate('ABBAAB',1):
        subprocess.run([sys.executable,'-B',__file__,a if k=='A' else b,f'{tag}-seeded-{k}{i}'],
                       env=os.environ|{'PYTHONHASHSEED':'7'},check=True)
else:
    label,tag=sys.argv[1:]
    sys.argv=[str(here/'measure.py'),label,'large','inventory',tag]
    driver=(here/'measure.py').read_text()
    driver=driver.replace("os.environ['LOCALAPPDATA']", "shutil.copyfile(ledger,run/'ledger.db')\nshutil.copyfile(history,run/'history.db')\nos.environ['LOCALAPPDATA']")
    driver=driver.replace("(run/'raw.json').write_text", "result.update(mode='seeded',seed=hashlib.sha256(ledger.read_bytes()).hexdigest())\n    (run/'raw.json').write_text")
    driver=driver.replace('service.initialize_database_contracts()', "assert service.adopt_database_contracts().state=='ready'")
    exec(compile(driver,str(here/'measure.py'),'exec'))
