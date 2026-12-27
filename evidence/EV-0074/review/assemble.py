from pathlib import Path
import json
import sqlite3

here = Path(__file__).resolve().parent
def load(prefix, label):
    return json.loads((here / f"{prefix}-{label}.json").read_bytes())

labels = ("A1","B1","B2","A2","A3","B3")
first = load("compare","A1")
shared = ["python","machine","cpu","platform","count","gc","seed","common","driver"]
raw = {
    "base": "71580276dbd29581f2504edb9cf7ef67e6c3719b",
    "profile": "Windows 11 Pro i7-13700K, 63.7 GiB, AC, F: local, shared host, no WebView2",
    "sqlite": sqlite3.sqlite_version,
    **{key:first[key] for key in shared},
    "runs": [],
    "diagnostics": {}
}
for label in labels:
    row=load("compare",label)
    if any(first[key]!=row[key] for key in shared):
        raise ValueError(f"Different runtime or driver {label}")
    raw["runs"].append({k: v for k,v in row.items() if k not in shared and k != "exe"})
for name in ("plan-base","plan-information-heavy","inventory-base","inventory-information-heavy","rail"):
    pair = []
    for label in ("A1","B1"):
        row=load(name,label)
        if any(first[key]!=row[key] for key in shared if key!="driver"):
            raise ValueError(f"Different runtime for {name} {label}")
        pair.append({k:v for k,v in row.items() if k=="driver" or k not in shared and k!="exe"})
    raw["diagnostics"][name]=pair
(here/"o1.json").write_text(json.dumps(raw,indent=2)+"\n",encoding="utf-8",newline="\n")
