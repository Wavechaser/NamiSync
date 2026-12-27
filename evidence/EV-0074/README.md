# Segment O comparisons

Use the [predeclared method](../../docs/PERFORMANCE.md#segment-o-comparisons)
at `760375a7`. Each folder keeps the measurement code, observations and
separate check for one product change. Reproduce from a scratch copy
under `build/` with the project interpreter. No WebView2 was involved.

## O1

The two source trees used `git archive 71580276 namisync tools/performance`
in A and B, with only B's `workflows/plan_projection.py` replaced. That
revision has the same product as `760375a7`. Source digests use LF.
Use `PYTHONHASHSEED=7`, normal Python with `-B` and one invocation of
`compare.py LABEL` per sample in A1 B1 B2 A2 A3 B3 order. A1 supplies
the comparison bytes. Use `scale.py LABEL plan|inventory base|information-heavy`
and `rail.py LABEL` separately with A1 and B1. Run `assemble.py` once
to compact the reports. Recheck the retained samples directly with
`python -B -O evidence/EV-0074/review/validate_o1.py`.

The [validator output](review/o1-validated.json) confirms the lower
median and output equality. The rail still blocked sibling Setup reads.
No lock change was assessed for acceptance.
