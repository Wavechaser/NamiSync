"""Union the finite small controls, listing the cases exercising each field."""
import collections, json, sys
from pathlib import Path
here=Path(__file__).resolve().parent
groups=collections.defaultdict(list)
for name in sys.argv[1:]:
    data=json.loads((here/(name+'.json')).read_text())
    for family in ('fields','maps'):
        for owner,keys in data[family].items():
            for k in keys:
                groups[owner+'.'+k].append(name)
    for val in data['outside']:
        groups['excluded:'+val].append(name)
bycase=collections.defaultdict(list)
for k,v in groups.items():
    bycase[','.join(v)].append(k)
print(json.dumps(bycase,sort_keys=True,indent=1))
