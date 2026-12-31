"""Classify the retained O44 graph. Use fields.py and coverage.py from EV-0081."""
from pathlib import Path
import collections, dataclasses
here = Path(__file__).resolve().parent
setup = (here / "windows.py").read_text()
exec(setup[:setup.index("gc.collect()")])
tag = source + "-" + case
fields = (here / "fields.py").read_text()
exec(fields[fields.index("def classify("):fields.index("driver=here/'measure.py'")])
classify((view, summary, first))
