"""Supplementary small field inventory. Copy fields.py/coverage.py from EV-0081."""
from pathlib import Path
import sys, types, dataclasses, collections, gc, enum, json, datetime, os
here=Path(__file__).resolve().parent
product,mode=sys.argv[1:]
tag=product+'-'+mode
text=(here/'fields.py').read_text()
exec(text[text.index('def classify('):text.index("driver=here/'measure.py'")])
script=(here/'reopen.py').read_text()
sys.argv=['reopen.py','fields37',mode,product,tag]
step='    value=signature(record,items)'
assert script.count(step)==1
script=script.replace(step,'    classify((artifact,record.checkpoint,items))\n'+step)
exec(compile(script,'reopen.py','exec'))
