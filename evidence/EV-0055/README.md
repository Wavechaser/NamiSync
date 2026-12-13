# EV-0055: M2-B2 overlay scrollbar spike (2026-12-13)

Investigation for checkpoint M2-B2; diagnostic observations, not acceptance
results. The conclusion is recorded in [M2_PLAN](../../docs/M2_PLAN.md)'s
"Native Fluent overlay scrollbars" entry. Origin: `build/m2-b2/` at
`28c302a4`. Written by the orchestrator from the builder's report and checked
against `summary.json` and the screenshots.

Profile: Windows 11 Pro 10.0.26300 at 175%, CPython from the development
`.venv`, pywebview 6.2.1, pythonnet 3.2.1 (netfx), WebView2 SDK 1.0.3856.49,
runtime 158.0.4370.61. The prototype is a standalone pywebview page; it never
imports NamiSync, and no native input was sent.

| File | What it is |
| --- | --- |
| `proto.py`, `page.html`, `run_all.ps1` | Prototype, test page and the driver for the six cases |
| `reflect_sdk.py`, `sdk_reflection.txt` | SDK reflection: `CoreWebView2EnvironmentOptions.ScrollBarStyle` exists; WinForms `CoreWebView2CreationProperties` has no equivalent |
| `scan_runtime_strings.py`, `runtime_env_names.txt`, `runtime_scrollbar_strings.txt` | Runtime DLL strings: the runtime, not the loader, reads `WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS`; the `OverlayScrollbar` feature |
| `summary.json` | Per case: browser and renderer feature switches and measured scrollbar widths (`offsetWidth - clientWidth`), also under emulated forced colors |
| `screens/baseline_*.png`, `screens/overlay_*.png` | Web content after a scripted scroll, baseline and overlay (`run_baseline/` and `run_envopts/` in the origin, renamed here) |

The per-run `result.json` files were not promoted: they repeat `summary.json`
and carry local temporary paths.

## Findings

- `ScrollBarStyle = FluentOverlay` makes the runtime pass
  `--enable-features=OverlayScrollbar`. Through the environment options it
  needs pywebview's `EnsureCoreWebView2Async(None)` replaced by a host-built
  environment (prototype monkeypatch only). The same switch works unpatched
  through `WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS`.
- The runtime merges that variable with pywebview's own arguments: feature
  lists combine, and a feature both enabled and disabled ends up disabled
  (`run_envvar_merge`, `run_envvar_conflict`, `run_envopts_env_disable`).
- With overlay on, default scrollers, `scrollbar-gutter: stable`,
  `scrollbar-width: thin` and both axes reserve 0 px (baseline 15 px, thin
  10 px). An element styled with `::-webkit-scrollbar` keeps its 10 px bar.
- Not observed: hover expansion and dragging (need real input), the overlay
  over a sticky header, a real high-contrast theme, the Windows "always show
  scrollbars" setting, and why an inner scroller's thumb did not appear after
  a scripted scroll.

## Rerun

Copy the scripts and page into a disposable `build/` folder and run
`run_all.ps1` with the project venv; each case writes its `result.json` and
screenshots under `run_<case>/`.
