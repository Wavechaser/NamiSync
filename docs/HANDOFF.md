# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## Segment B opened: M2-B1 and M2-B2 complete — 2026-12-14, against `4b86a01a`

The user accepted M2-B1 and M2-B2 on 2026-12-13 ([M2_PLAN](M2_PLAN.md)
Segment B); both are complete.

- **Done:**
  - M2-B2 overlay scrollbar spike: costed, not adopted (`b283872b`,
    [EV-0055](../evidence/EV-0055/README.md); result in the feature
    specification's "Native Fluent overlay scrollbars" entry).
  - M2-B1 window framing: `4b86a01a`, with its register record, decisions
    and closeout in the commits after `33c22d6e`
    ([EV-0056](../evidence/EV-0056/README.md)). The page extends into the
    caption only while appearance presents Mica; opaque modes keep the
    stock caption (A7 failed; user decision). The contract is in DESKTOP_UI
    and INTERFACES "Window frame".
  - The development title marker moved to M2-B4's row; BUG-0361 and
    BUG-0362 (pre-existing activation defects) are OPEN; Unowned gained
    "Close-time log errors" and "Startup caption switch".
- **Verified:** on `4b86a01a`'s product bytes: interfaces headed 50 passed
  (idle desktop), private-desktop journeys 12 passed, interfaces ordinary
  2891 passed, `lint-imports` 13 kept; the user's hand checks; an adversarial
  outcome review (six frame mutants all caught) and a black-box checkpoint
  review with 15 real GUI launches. The closeout after `4b86a01a` is
  documentation and evidence only, checked for links, anchors, `git diff
  --check` and `tools.repo.evidence check`.
- **Context:**
  - The headed frame gate needs the window foreground: when the desktop is
    in use, samples fail with an explicit "lost the foreground" message.
    That is environment loss, not a product failure; rerun on an idle
    desktop.
  - pywebview is system-DPI aware, so `WM_DPICHANGED` effectively never
    arrives; mixed-DPI behavior is a hand check only.
  - The frame relies on WinForms' private `Form.restoredWindowBoundsSpecified`
    (.NET Framework 4.8); any pywebview, pythonnet or WebView2 runtime pin
    change reruns the frame gate (INTERFACES "Window frame").
- **Next:** M2-B4 (title selector and page navigation) is the next row in
  work order; it is proposed and needs the user's acceptance. It now owns
  the development title marker decision.

**In flight:** None. `milestone2` is ahead of `origin/milestone2`
(`c5d35f0b`); nothing was pushed this session.

**Not verified:**
- A real OS high-contrast toggle and mixed-DPI monitors by automation; both
  rest on the user's hand checks.
- The overlay scrollbars' hover expansion and appearance over a sticky
  header (EV-0055).
- The cause of the close-time `ObjectDisposedException` log error.
