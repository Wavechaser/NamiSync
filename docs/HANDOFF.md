# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## Desktop controls and layout — 2027-01-01, against `07584c24`

**Current state** — [G35–G39](M2_PLAN.md#desktop-controls-and-layout)
are complete on `milestone2`. Browse, Storage, Database, Settings,
History and the task rail changed. Prune still has one review and
confirmation owner. No bridge or workflow changes.

**Verified** — 12,615 ordinary passes including 12 short-name retries,
six environment skips and 13 import contracts kept. All 35 installed
WebView2 journeys passed across runs. Both shell sizes passed after the
Settings card check was updated. The Storage rerun and screenshot
confirmed [forced-color labels](BUGS.md#bug-0545). Independent diff
and integrated reviews passed.

**Next** — No requested rows remain. [Release](M2_PLAN.md#checkpoint-register)
remains proposed. The existing [toggle](BUGS.md#bug-0513) and
[rail text](BUGS.md#bug-0510) findings remain open.

**In flight** — None.

**Not verified** — Five tests needed Windows link privileges and one
exFAT admin share was unreachable. Forced colors used WebView2 emulation.
Drive sorting used keyboard input in the installed app and simulated
pointer clicks in the component probe.
No release build or input-desktop run.
