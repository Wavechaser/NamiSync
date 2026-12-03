# EV-0054: SH-G-8 v1 transport-custody record (closed 2026-12-03)

Closed record of the frozen v1 SH-G-8 event-and-transport-custody claim that
[BRIDGE](../../docs/BRIDGE.md#evidence-and-ongoing-checks) and
[PERFORMANCE](../../docs/PERFORMANCE.md#bridge-transport-custody) cite. Origin:
`tests/interfaces/web/` at `07883ce6`, moved here by M2-A13a. The claim stays
closed; this record is its authority, not an active acceptance gate.

## Claim

On the named realistic corpus (`sh-g-8-transport-v1`, four tasks, calibration
variant `calibration-a`, holdout variant `holdout-b`), the bridge's transport
custody (replay, subscriber and adapter queues counted once by object identity)
stayed within a ceiling frozen before the holdout ran. It covers
event-and-transport custody only, not terminal-result retention or
whole-runtime containment.

| Quantity | Bytes |
| --- | ---: |
| Calibration, largest ordinary quiescent peak | 1,376,690 |
| Calibration, largest maximum no-Gap custody | 1,534,946 |
| Ceiling: 1,534,946 x 5/4, rounded up to 65,536 | 1,966,080 |
| Holdout, largest ordinary quiescent peak | 1,351,794 |
| Holdout, largest maximum no-Gap custody | 1,513,014 |

Each dataset is three fresh child processes on CPython 3.13 (the then
qualified profile: explicit pymalloc, `PYTHONHASHSEED=0`, `-P -S`, fresh
per-child pycache outside the source tree, pinned `xxhash` dependency).

## Provenance

| Item | Commit or blob |
| --- | --- |
| Calibration tested commit (source under test) | `56c50b43` |
| Calibration artifact committed | `10cd8f21` |
| Ceiling frozen (also the holdout tested commit) | `455df3a6` |
| Holdout artifact committed | `6a213a10` |
| v1 acceptance verifier `test_bridge_transport_custody.py` | blob `c6da8e17` |
| v2 active verifiers (`eb98c95f`): `tests/bridge_transport_custody.py`, `test_bridge_transport_custody.py` | blobs `2fa0dc0b`, `d5bc38d3` |

## Files

| File | Bytes | SHA-256 |
| --- | ---: | --- |
| `sh_g_8_transport_calibration.json` | 72,353 | `13589307…cece8` |
| `sh_g_8_transport_holdout.json` | 72,305 | `96ec4003…d32d1` |
| `sh_g_8_transport_ceiling.json` | 1,881 | `09170695…0302d` |
| `sh_g_8_transport_authority_v2.json` | 734 | `c9d0287c…cfac0c` |

The ceiling and authority files name their former `tests/interfaces/web/`
paths; those names are historical. The calibration and holdout were checked out
with CRLF line endings, and the ceiling records the SHA-256 of those CRLF bytes.
They were copied here unchanged, so every SHA-256 above still matches, but their
Git blob ids differ from the LF blobs at the commits the v2 authority names.

## Re-verification

`07883ce6` is the last commit carrying the full apparatus: the producer
`tests/bridge_transport_custody.py`, the frozen validator
`tests/interfaces/web/test_bridge_transport_custody.py`, the holdout witness
`test_bridge_transport_custody_holdout.py` and these artifacts in place. In a
full-history checkout of that commit, its three custody test files passed
(77 tests) on 2026-12-03. Later commits keep only the current-source drift
guard `tests/interfaces/web/test_bridge_transport_custody_live.py`, which owns
the 1,966,080-byte ceiling and the `calibration-a` corpus hash.
