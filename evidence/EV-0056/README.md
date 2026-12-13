# EV-0056: M2-B1 window framing (2026-12-13 – 2026-12-14)

Evidence for checkpoint M2-B1, delivered in `4b86a01a`; the outcome and its
decisions are in [M2_PLAN](../../docs/M2_PLAN.md)'s M2-B1 row, and the frame
contract in [DESKTOP_UI](../../docs/DESKTOP_UI.md#window-frame) and
[INTERFACES](../../docs/INTERFACES.md#window-frame). Origin: `build/m2-b1/`.
Written by the orchestrator from the builder's and reviewers' reports and
checked against the files here.

Profile: Windows 11 Pro 10.0.26300 at 175% (168 DPI) on two monitors of the
same scale, pywebview 6.2.1, WebView2 SDK 1.0.3856.49, development `.venv`.

| File | What it is |
| --- | --- |
| `a7/a7_probe.py` | The probe behind assumption A7: an early product host with the extended frame forced onto each appearance path |
| `a7/{mica,nomaterial,highcontrast}-{caption,top}.png`, `a7/*.json` | Screen-DC captures of the caption buttons and the window top on each path, with the frame state at capture |
| `a7/ink-control.json` | Glyph-pixel counts per button (of 900 sampled) for those captures: Mica 15, 104, 81; no material and simulated high contrast 0, 0, 0 |
| `startup-timeline.json` | The checkpoint review's startup sample of the shipped build: stock caption at first show, extended about 0.33 s later, outer size constant |
| `gates/*.txt` | Final gate tails on `4b86a01a`'s product bytes: interfaces headed 50 passed, private-desktop journeys 12 passed, interfaces ordinary 2891 passed |

## A7 failure record

The design assumed DWM still draws the caption buttons in the carved hole on
appearance's opaque path. It does not: that path sets frame-extension margins
of 0 and an opaque form background, so the hole shows the background without
glyphs (`a7/nomaterial-*.png`, `a7/highcontrast-*.png`; high contrast was
simulated through appearance's read, not the OS setting). Disposition: user
decision 2026-12-13, the extended frame applies only while appearance presents
Mica and switches live to the stock caption otherwise. The headed frame gate
uses the same glyph-pixel measure as its control, and `ink-control.json` is
the zero baseline it cites ([TESTS](../../docs/TESTS.md#headed-witnesses)).

## Checkpoint review

A black-box review launched the shipped GUI 15 times with isolated data
roots and drove it by window messages only. Restored, maximized, minimized,
half-work-area and cross-monitor states, second launches in each state,
closes before show, on the stock caption and just after the switch, and a
relaunch after a maximized close all kept the frame consistent and the
restored size exact; every process exited normally. It found two
pre-existing activation defects (BUG-0361, BUG-0362) and close-time log
errors (M2_PLAN Unowned). Not reached: a real OS high-contrast toggle, mixed
DPI, and gestures needing input, which the user's hand checks covered.
