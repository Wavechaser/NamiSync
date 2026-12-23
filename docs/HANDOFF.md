# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## Segment B: B22, B11, B10a and B9a — 2026-12-23, against `74f0a043`

**Done** — Four rows of
[Segment B](M2_PLAN.md#segment-b--see-and-act-on-what-happened) are
complete; each row records its commits, decisions and what was left.
- **B22.** A ledger id read before another process restored the ledger is
  refused, on the desktop and for `verify --run` and `missing` on the
  command line.
- **B11.** One note a History run, edited in run detail. History is v11.
- **B10a.** Cancel during a folder check, a scan or planning. The page
  holds no stop before a session is known (user decision after a
  recurrence pause), and cancel feedback states only what has happened.
- **B9a.** A task keeps its admitted folders in one record and opens its
  Setup as a draft that cannot be started yet.

**Verified** — The ordinary suite at `41a30096`: 10687 passed, 6 skipped.
`lint-imports` kept 13 contracts. Each product commit had an independent
review; B22 and B11 also had a black-box checkpoint review, with a real
window for B11.

**Next** — B9b, then B9c, B9d, B10b, B10c and B10d, in the order of the B9
recheck. B9b needs the user's answer on
[BUG-0474](BUGS.md#bug-0474) before a draft can be submitted. B9b also
replaces the draft's note and B10a's "Create a new task…" texts.

**In flight** — A read-only design expansion of B9b was running at the
end of the session; its notes, if any, are in `build/b9b-design`. Local
commits since `78c32442` are unpushed. Review scratch under `build/`
(`b22*`, `b11*`, `b10a*`, `b9a*`, `history-v10-fixture`) holds probes and
frozen copies; nothing depends on it and the user may delete it.

**Not verified**
- B10's actions together on a full rail, which waits for B10d, and a
  checkpoint review of B9, which waits for B9d.
- A physically reassigned or cloned volume for B9a; identity was simulated.
- BUG-0473: a 5-second wait in the web test fixtures times out when more
  than about 8 workers or two suites run at once.
- A headed inventory journey failed once during B10a and never again in
  27 reruns; its output was lost and the cause is unknown.
- Open findings filed this session: BUG-0462, BUG-0463, BUG-0465,
  BUG-0467 to BUG-0471 and BUG-0474.
