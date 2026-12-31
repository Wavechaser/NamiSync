from pathlib import Path
from hashlib import sha256
import sys,json
here=Path(__file__).resolve().parent
_,row,a,b,*modes=sys.argv
r=dict(row=row,products={label:json.loads((here/label/'input.json').read_text()) for label in (a,b)},
       instruments={n:sha256((here/n).read_bytes()).hexdigest() for n in ['seed.py','run.py','measure.py','assemble.py']},samples={})
for mode in modes:
    prefix='s'+row[1:]
    paths=[f'{prefix}-{mode}-{label}{j}' for j,label in enumerate('ABBAAB',1)]
    if row=='o35':
        paths=paths[:1]+[f's35rest-{mode}-{label}{j}' for j,label in enumerate('BBAAB',1)]
    r['samples'][mode]=[json.loads((here/'runs'/tag/'raw.json').read_text()) for tag in paths]
(here/f'{row}.json').write_text(json.dumps(r,sort_keys=False,indent=1))
