import json, math, sys
d = json.load(open(sys.argv[1] + r"\py_log.json"))
def st(v):
    v = sorted(v); r = lambda p: v[max(0, math.ceil(p*len(v))-1)]
    return dict(n=len(v), p50=round(r(.5),3), p95=round(r(.95),3), max=round(v[-1],3))
nat = {c["cycle"] for c in d["cycles"] if c["mode"] in ("natural", "loaded")}
lead, rec = [], []
for r in d["recovers"]:
    if r["cycle"] not in nat: continue
    offs = [o for o in d["offers"] if o["cycle"] == r["cycle"] and o["gen"] == r["generation"]]
    lead.append((max(o["t_exit"] for o in offs) - r["t_exit"]) * 1000)
    rec.append((r["t_exit"] - r["t_enter"]) * 1000)
print("natural: last tail offer minus _recover return (ms, negative = before)", st(lead))
print("natural: _recover duration ms", st(rec))
dr = [(x["t_exit"]-x["t_enter"])*1000 for x in d["drains"] if x["replay_from"] is not None and x["cycle"] in nat]
print("natural: recovery drain duration ms (64 updates)", st(dr))

