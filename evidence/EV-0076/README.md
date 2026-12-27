# O2 History and installed bridge renewal

Clean detached checkout `52e3f3d3e1159dce18525e89c69d196995f6087e`
on the Windows 11 Pro build 26300 reference host, i7-13700K, 16 cores,
24 logical processors, 63.7 GiB, F: WD_BLACK SN850X 4 TB NVMe, on AC.
The user was asked to keep the host quiet. No other project work ran
during this collection. Use the project interpreter and F: TEMP and TMP.

After the [failed attempt](../EV-0075/README.md), the benchmark page
reported its empty pair list. The full collector ran once with the
unchanged budgets, fixture schedule and checker. No child retries.

```powershell
python -m tools.performance.release_timing collect build/confirmed
python -m tools.performance.release_timing validate build/confirmed
```

The [validator output](validation.json) retains all ten report hashes
and passed both cases. [Samples](samples.json.gz) is a compressed JSON
compaction in validator order. It keeps History fixture, recording and
readback observations and the installed runtime and millisecond samples.
For each bridge child, use the driver's `_session_timing` on each browser
session's publications and raw samples in browser order. Concatenate the
two latency streams separately and keep each record's end-to-display time.
Both recomputed stream summaries matched each child report. The maximum
end-to-display time was 19 ms. Large memory and publication logs are
excluded. See [results](../../docs/PERFORMANCE.md#br-g-42-renewal-for-history-summaries--2026-12-28).
