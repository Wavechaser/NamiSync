"""Check paired ten-copy Sync results and order of observed events."""
import json
from pathlib import Path
import sys

cases = [("end", d) for d in (0, .8, 1.6, 3.5, 8)]
cases += [(m, d) for m in ("pause", "window") for d in (1.6, 8)]
assert __debug__ and len(sys.argv) == 3
for candidate, path in enumerate(sys.argv[1:]):
    rows = [json.loads(line) for line in Path(path).read_text().splitlines()]
    assert [(r["mode"], r["delay"]) for r in rows] == cases
    for r in rows:
        m, d = r["mode"], r["delay"]
        assert r["exact"] and r["copies"] == r["verified"] == 10
        assert r["history"] == (11 if d == 8 else 20)
        assert r["gap"] == (d == 8 or bool(candidate and m == "end" and d > 1))
        assert 0 < r["flush_ns"] <= r["save_ns"] <= r["disposed_ns"]
        if m == "pause":
            # Pause acknowledges the request asynchronously.
            assert r["return_ns"] < r["save_ns"]
        elif not candidate and m == "end" and d >= 3.5:
            assert r["return_ns"] < r["save_ns"]
        else:
            assert r["save_ns"] <= r["return_ns"]
        if d:
            expected = min(d, 1 if candidate and m == "end" else 5)
            assert r["flush_ns"] >= expected * 1e9
        print(candidate, m, d, r["gap"], r["history"], r["save_ns"], r["return_ns"])
print("PASS")
