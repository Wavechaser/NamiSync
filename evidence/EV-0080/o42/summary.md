# Comparison opening

## Superseded collection

The first validator rejected the baseline input identity before comparing
timings. Its expected SHA-256 for `comparison_review.py` was
`f2f5a1f096cf9b1453e58df35a06447522fe308f19ee390c159079de0a5deb75`
from the LF Git blob. The Windows Git archive yielded
`d75ae03355c9108f174ebc0240bcf94f8063b66e4218149c6db64d575f740fe4`.
Comparing the archive byte-for-byte against the blob converted to CRLF
confirmed the difference. Both resolve to Git blob
`85cf49888fea3b0e0c97e7adc65d6ecdf92315a5`.
The original checker SHA-256 reconstructed from that change was
`112df20350a3c5bcd29ccb22e07b8bd40773562b3ceca9f208b6faae9f5de464`
and the original samples SHA-256 was
`5c13cec883dd45bd914d13a87d2d182837cf9a2dba81abe70fde22ec4306b477`.
The source, runtime, fixture and producer were the same as the replacement
run. Corrected the expected archive identity and repeated the full schedule.
No timings from this collection contribute to acceptance.

## Replacement collection

Use `measure.py` at `a8718ebac3f90fa1694de76eb4a5fef37e43ee41`
with the candidate comparison review overlaid. Each child opens one
in-memory snapshot after collection. The measured interval contains
only the constructor. Memory readings include snapshot and view.
The ten states compare the summary, both orders, all four visible
buffers, filtered count, first and last four rows, last source anchor
and details of each sampled row. Only median opening time decides
the speed comparison. Shared-host activity remains uncontrolled.

### Validator output

```json
{
  "checker": "9027777fa929e6c96fa130f07fa2341d54f2dc79c9dbdd7893a0dabb2c5304b8",
  "samples": "7d9c0b3b1e3aea4e6991bd99b15adc60ed433b6ecf16763e90828f7391ae6ff0",
  "result": "pass",
  "matched_states": 10,
  "min_median_max": {
    "A": {
      "opened_ns": [
        263885200,
        273692100,
        309356000
      ],
      "bytes": [
        101011146,
        101011146,
        101011146
      ],
      "private": [
        214753280,
        215326720,
        215752704
      ],
      "peak_commit": [
        249196544,
        253132800,
        253353984
      ]
    },
    "B": {
      "opened_ns": [
        192889100,
        201574200,
        215593100
      ],
      "bytes": [
        100411025,
        100411025,
        100411025
      ],
      "private": [
        214536192,
        214630400,
        214634496
      ],
      "peak_commit": [
        249249792,
        249253888,
        251924480
      ]
    }
  }
}
```
