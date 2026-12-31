from pathlib import Path
import hashlib,json,subprocess,sys
here=Path(__file__).resolve().parent
_,owner,earlier,later=sys.argv
raw=here/f'{owner}.json'
subprocess.run([sys.executable,here/'assemble.py',owner,earlier,later,'inventory','seeded'],check=True)
data=json.loads(raw.read_bytes())
data['instruments']['seeded.py']=hashlib.sha256((here/'seeded.py').read_bytes()).hexdigest()
raw.write_text(json.dumps(data,indent=1))
with (here/f'{owner}-validation.json').open('x') as log:
    subprocess.run([sys.executable,'-O',here/'inventory_check.py',raw],stdout=log,check=True)
