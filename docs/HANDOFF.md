# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## M2-B3b Maintenance in the desktop — 2026-12-20, against `c65011f0`

**Next** — Stopped for the user, who asked for a recap after B3b and makes
page changes before B3c or B22. The largest: checking, backing up and
restoring the databases moves to a page of its own, in a row the user writes.
Suggested in discussion, not decided: the title switcher reads History,
Locations, Databases; purge and forget stay on Locations, and pruning goes to
History. That comes before M2-B3c, whose prune control needs a page. B3c then
starts with manual staged pruning and archive-and-reset; automatic pruning
needs a discussion with the user before any build. B22 is proposed only.

**Done** — On `milestone2`, M2-B3b and M2-B23 are closed. Their rows in
[M2_PLAN](M2_PLAN.md#segment-b--see-and-act-on-what-happened) hold commits,
decisions and limits.

**Verified** — Ordinary suite at `a32ecc7d`: 10083 passed, 6 skipped;
`lint-imports` 13 kept; the Data page journey in a real window; a black-box
review of B3b with real kills and no blocking defect.

**Context** — Directions after a database problem belong in
`interfaces/database_guidance.py` only, with their exact texts in its table
test. `causes.js` names "the Data page" once, for damaged records; the page
split has to change it. A ledger id kept anywhere must carry the ledger
instance it was read from. Three small findings of the final review are open:
BUG-0444 to BUG-0446; the first can cost a backup, but only after the clock
moved back.

**In flight** — None. Nothing pushed.

**Not verified** — The interactive `-m headed` set was not run for B3b: the
page changes would make it stale, so it runs after them. It opens windows on
the desktop and refuses in part while a NamiSync development window is open.
A real packaged build, a real sign-out or shutdown, a full disk and a network
share. One Data journey run once missed its startup deadline; not seen again
in later runs, cause unknown.
