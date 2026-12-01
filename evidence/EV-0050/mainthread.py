import json, statistics, sys
for path in sys.argv[1:]:
    b = json.load(open(path, encoding="utf-8"))["browser"]
    for cad in (33, 50):
        late, block = [], []
        for h in b["holds"]:
            if h["cadence_ms"] != cad: continue
            adopted = sorted(r["validated_at"] for r in h["window_requests"] if r.get("adopted"))
            for p in h["presses"]:
                late.append(p["t"] - p["scheduled"])
            # main-thread block proxy: for each adoption, first press dispatched after it whose schedule was due before adoption+5ms
            for a in adopted:
                nxt = next((p for p in h["presses"] if p["t"] > a), None)
                if nxt and nxt["scheduled"] <= a + 5:
                    block.append(nxt["t"] - a)
        q = lambda v: f"{statistics.median(v):.1f} ({min(v):.1f}-{max(v):.1f}) n={len(v)}" if v else "-"
        print(path, cad, "press lateness", q(late), "| adoption->next due key dispatched", q(block))
