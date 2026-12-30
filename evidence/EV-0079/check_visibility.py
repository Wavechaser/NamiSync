import json
from pathlib import Path
import sys

assert __debug__ and len(sys.argv) == 3
for index, path in enumerate(sys.argv[1:]):
    meta, *actions = [json.loads(s) for s in Path(path).read_text().splitlines()]
    assert len(actions) == 4
    for i, result in enumerate(actions):
        assert result["route"] == ("desktop" if i < 2 else "cli")
        assert result["action"] == ("acknowledge", "restore")[i % 2]
        assert result["applied"] == result["updates"] == 100
        assert result["cumulative_receipts"] == 100 * (i + 1)
        assert result["BEGIN IMMEDIATE"] == result["COMMIT"] == (1 if index else 200)
        assert result["opens"] == result["write_transactions"] == (1 if index else 100)
        assert not result.get("ROLLBACK")
        print(index, result["route"], result["action"], result["write_transactions"], result["updates"])
print("PASS")
