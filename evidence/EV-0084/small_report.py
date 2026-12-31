"""Collect the three real restarts after resume_diff.py completes in both trees."""
from pathlib import Path
from hashlib import sha256
import json

here = Path(__file__).resolve().parent
def digest(path):
    return sha256(path.read_bytes()).hexdigest()
def require(ok, field):
    if not ok:
        raise ValueError(field)

labels = ("pre37", "o37")
products = {k: json.loads((here / k / "input.json").read_bytes()) for k in labels}
data = dict(driver=digest(here / "resume_diff.py"), summary=digest(Path(__file__)), products=products,
            runtime="Project venv -I -B, Windows x64, same interpreter and OS as fixture.json",
            method="One paired completion per phase with six mixed-case and Unicode files. "
                   "Only new History timestamps normalized. No speed inference.", cases={})
log = (here / "small.log").read_text().splitlines()
require(len(log) == 9, "launches")
for i, phase in enumerate(("queued", "execute", "verify")):
    root = here / "diff-final" / phase
    row = dict(seed=digest(root / "seed.json"), report=digest(root / "pre37/report.json"))
    _, _, operations, items, evidence = log[i].split()
    expected = [3 if i == 0 else 4, int(items), int(operations) + 6, int(evidence)]
    require(expected == [[3,0,13,0], [4,1,12,1], [4,8,13,6]][i], phase)
    row.update(zip(("frames", "saved_items", "terminal_items", "publications"), expected))
    for j, label in enumerate(labels, 1):
        folder = root / label
        require(row["seed"] == digest(folder / "restored.json"), "saved state")
        require(row["report"] == digest(folder / "report.json"), "final report")
        values = log[j*3+i].split()
        require(values[:2] == [label, phase], "order")
        require([int(values[k]) for k in (7,9,10,12)] == expected, "counts")
        row[label] = dict(open_ms=float(values[3]), resume_to_terminal_ms=float(values[5]))
    data["cases"][phase] = row
print(json.dumps(data | {"result":"pass"}, indent=1))
