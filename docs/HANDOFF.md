# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## Rail and Browse readability — 2027-01-01, against `fcd524b8`

**Current state** — [G40–G44](M2_PLAN.md#rail-and-browse-readability)
are complete on `milestone2`. The task rail, drive sorter, Compare
and Storage changed. No workflow or bridge changes.

**Verified** — 12,616 ordinary passes including 12 short-name retries,
six environment skips and 13 import contracts kept. All 35 installed
WebView2 journeys and independent diff and integrated reviews passed.

**Next** — No requested rows remain. [Release](M2_PLAN.md#checkpoint-register)
remains proposed. [Saved Storage guidance](BUGS.md#bug-0546) appears
in the Compare card. [Stacked rail overflow](BUGS.md#bug-0547) hides
tasks at high WebView zoom in the smallest window. The existing [toggle](BUGS.md#bug-0513) and
[rail text](BUGS.md#bug-0510) findings remain open.

**In flight** — None.

**Not verified** — Five tests needed Windows link privileges and one
exFAT admin share was unreachable. The installed checks used a private
desktop and emulated forced colors. No release build or input-desktop run.
