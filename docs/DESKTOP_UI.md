# Desktop UI

This document covers Windows desktop interaction and presentation for Setup,
Plan and execution review, Inventory, integrity, copied-file Verify,
Settings, History, Locations and Database. Saved tasks [reopen held or at Setup](#reopened-setup).
UI presentation never decides sync policy, computes plans, writes SQLite, mutates
files or creates a second domain lifecycle.

[Visual system](#visual-system) · [Setup](#setup-and-location-flow) ·
[Review](#review-viewport-focus-and-navigation) · [Execution](#live-execution-controls) ·
[Inventory](#inventory-review-and-stored-evidence) · [Acceptance](#acceptance-criteria)

## Scope and owners

| Owner | Authority |
| --- | --- |
| This document | Appearance, layout, labels, gestures, accessibility and visible feedback. |
| [PRESENTATION](PRESENTATION.md) | Projection identity, complete hierarchy/membership, windows, search/filter/sort, selection, Follow resolution and scale. |
| [BRIDGE](BRIDGE.md) | Exact transport, bounded envelopes, revisions/opaque IDs, command/recovery custody, progress and response validation. |
| [INTERFACES](INTERFACES.md) | Host, task/session observation, native admission, per-user paths/logging, prerequisites and ordered shutdown. |
| [TOOLS](TOOLS.md) / [TESTS](TESTS.md) | Asset maintenance, development launch, installed/native evidence and verification routes. |
| [M2_PLAN](M2_PLAN.md) | Delivery; completed M1 delivery, accepted residuals, exclusions and unresolved observations are in the archived [M1 register](obsolete/M1_REGISTER.md). |

M1 kept the standard native frame; M2 extends the page into its caption area
(below). The desktop keeps separate GUI/console entry points over
workflow composition. There is no unattended execution, cross-process
task visibility or hidden workflow API. Forced exit promises no settlement.
Only unstarted work returns held. [ARCHITECTURE](ARCHITECTURE.md) owns imports;
the desktop never reaches around workflow composition to reinterpret domain state.

## Visual system

Use Fluent 2 Windows 11 presentation, Segoe UI Variable body text and Cascadia
Mono/Consolas paths/hashes. Mica is the whole-window base: page, rail and resting
task cards remain transparent; content cards use their primary blend. High
contrast, unavailable material or failed transparency uses an opaque neutral
fallback. There is no Acrylic.

### Window frame

While the window presents Mica, the page extends into the native caption area;
Windows still draws the frame's sides, its shadow and the three caption
buttons, and keeps Snap Layouts, double-click maximize, Alt+Space and edge
resizing. Windows draws those buttons there only over Mica, so on the opaque
fallback (high contrast, no Mica support, failed transparency) and before the
first material lands the window keeps the stock caption, switching live as the
material changes. The window first shows with the stock caption and extends
when Mica lands with the first document. The shell header is the
caption strip: at least `--caption-strip-block-size` tall, `app-region: drag`,
with an inline-end reserve of `--caption-buttons-reserve` kept clear for the
buttons. It holds the title, then in a development instance its badge, then
the strip's selector on editable Setup, review and History and Data pages (see
[Navigation](#navigation)), then the status line, on one line whose items are
centered in the strip, so the title stays put when the selector or the status
line appears or changes. The strip never wraps: the status line takes the
remaining width and wraps inside its own box. Below 80 rem with a selector
present, caption text fits up to three lines at the 1024 px minimum.
The badge is the Regular `apps` icon at the medium size in the secondary
foreground (CanvasText in forced colors), named "Development" as an image (user,
2026-12-14): the host marks the document root once per load (`data-instance`,
see [INTERFACES](INTERFACES.md#instance-kind)), and the page shows it with no
focus stop and no `no-drag`, so it drags with the strip. A production instance
shows nothing. Its links and controls opt out with `app-region: no-drag`. Nothing
interactive sits in the top 6 px resize band of a restored window or under the
buttons. The extended caption draws no icon or window title; the taskbar and
Alt+Tab still show both. Under the stock caption the header sits below it; it
still drags the window when the stock caption follows the material, but not
when the host could not install the frame, since non-client regions are then
never enabled. Host
mechanics are in
[INTERFACES](INTERFACES.md#window-frame).

### Taskbar

The button follows the single running task across tabs and while minimized.
Multiple running tasks or an unknown total show activity. Paused tasks
show yellow when no other work is running. Waiting and restored holds
contribute nothing. A background failure or checksum mismatch leaves a red
indicator when idle until the user returns or starts work.

Only a background failure, refusal, partial failure or checksum mismatch
requests a flash. Ordinary finishes and cancellations alone stay quiet,
even when selected for a banner. The first eligible result starts a
two-second timer and the group requests one flash.
Returning cancels pending attention and stops flashing. NamiSync never
activates the window to announce a result.

Microsoft's [Fluent](https://github.com/microsoft/fluentui/) and
[WinUI](https://github.com/microsoft/microsoft-ui-xaml/) examples guide behavior,
states and accessibility; the packaged web surface remains plain same-origin ES
modules without importing those frameworks. Source files own their signatures and
view shapes; the rules below describe what the resulting controls must do.

### Palette and semantic channels

Only `tokens.css` contains these fifteen authored palette primitives. Renderers
consume semantic/component roles, not raw colors or direct palette references.
No renderer invents a new hardcoded/derived hue; a changed visual role requires
an explicit design decision and matching token/contract/evidence update.

```css
--palette-red-main: #EE6666;
--palette-red-dark: #551111;
--palette-red-light: #FFAACC;
--palette-green-main: #33DD99;
--palette-green-dark: #004422;
--palette-green-light: #99EEDD;
--palette-blue-main: #33AAEE;
--palette-blue-dark: #002255;
--palette-blue-light: #99CCFF;
--palette-yellow-main: #FFAA22;
--palette-yellow-dark: #553300;
--palette-yellow-light: #FFDD44;
--palette-purple-main: #8844CC;
--palette-purple-dark: #331155;
--palette-purple-light: #BB88EE;
```

Palette identity is main-first in both ordinary themes; light/dark tones support
surfaces, interaction and contrast rather than silently replacing main with theme.
Dark relocating text explicitly uses purple-light; Light uses purple-main. The
blue/green/yellow/red main text on pale Light zebra rows and inactive Delete's
red-main text retain their authored visual exceptions; filled badge pairs meet
4.5:1 in both ordinary themes. Their words/non-color cues carry meaning; they are not blanket
accessible-color claims. Forced colors use Windows system colors.

Hue names a class; form communicates attention. One rendered signal belongs to
one channel. Context, text, shape and accessible state distinguish channels using
the same hue. Ordinary states use text; attention/action may use a filled badge
or another explicit structural cue, never color alone.

**Text** has no semantic background. **Fill** is a borderless 18-logical-pixel
badge with optically raised text: Light uses family-light surface, Dark uses
family-dark; Dark labels use main, Light red/yellow labels use dark. Neutral fill
uses selected-neutral surface/secondary text. Standalone pills are permitted;
compact file-list badges use 4 px corners/padding and bleed 4 px into the leading
cell inset so filled and plain labels align. Windows colors override these pairs
in forced colors. Existing main-first visual exceptions remain explicit.

#### Channel 1 — intent

Plan intent follows reversibility. Exception presentation overrides the displayed
family, not the reviewed operation or its result.

| Class | Members | Hue | Form |
| --- | --- | --- | --- |
| Additive | `copy`, `mkdir` | blue | text |
| Relocating | `move`, `rename`, `recase` | purple | text |
| Replacing | `update`, `move_update` | yellow | text |
| Removing — recoverable | `trash` | red | text |
| Removing — permanent | `delete` | red | fill |
| Nothing | `noop` | neutral | text |
| Exception | `error`, `unsupported`, `blocked` | yellow | fill |

#### Channel 2 — lifecycle

| State or projected result condition | Hue | Form |
| --- | --- | --- |
| new / planned / queued | neutral | text |
| executing / verifying | system accent | text |
| completed | green | text |
| skipped operation (row only) | neutral | text |
| completed, partial / degraded / incomplete | yellow | text |
| `PAUSING` / `CANCELING` | system accent | text |
| `PAUSED` / recoverable `INTERRUPTED` | yellow | text |
| plain `CANCELED` | neutral | fill |
| execution reason `CANCELED_AFTER_PUBLISH` / `CANCELED_AFTER_MUTATION` | yellow | fill |
| `REFUSED` | yellow | fill |
| capacity exhaustion or capacity refusal | yellow | fill |
| errored / `FAILED` | red | fill |

Yellow attracts review without hiding a known failure. Pausing/canceling stays
accent while the system approaches a safe boundary. Paused freezes the last bar
in yellow; plain canceled freezes it in neutral gray, with fill distinguishing a
stopped task from one never started. After-publication/mutation cancellation and
refusal require attention. Additional stopped-count/percentage presentation is
latent, not an implied payload or renderer field.

Rail headlines share the status card's semantic role and current activity wording;
supporting text/progress keep their own roles. Distinct task, release/recovery,
Inventory or auxiliary activity facts may require different headlines. Forced-color
rail text inherits the selected/hovered card's system foreground.

#### Channel 3 — integrity

| `IntegrityResult` or inventory condition | Meaning | Hue | Form |
| --- | --- | --- | --- |
| `VERIFIED` / retained verified evidence on rescan | hash or metadata equals the record, including matching identity where available | green | text |
| `BASELINED` | evidence recorded for the first time | green | text |
| `UNVERIFIED` | no evidence yet | neutral | text |
| `MODIFIED` | evidence is stale because metadata drifted | yellow | text |
| `REAPPEARED` | file returned and needs heightened verification attention | yellow | fill |
| `UNSUPPORTED` | entry type cannot be verified | yellow | fill |
| `CANCELED` | verification stopped | neutral | text |
| `MISSING` | recorded file is not found on disk | red | fill |
| `MISMATCHED` | hash is confirmed different | red | fill |
| `ERROR` | read failed | red | fill |

Reappeared is an Inventory presentation condition, not an IntegrityResult; it
overrides ordinary unverified/modified but never stronger mismatch/error truth.
Stored evidence, live progress and latest ordinary results remain separate.

Native appearance supplies observed Accent, AccentLight1–3 and AccentDark1–3;
the page receives semantic accent-fill/text-fill roles through appearance v5.
The icicle uses the theme's control accent at 100% for the open folder,
then 90%, 80%, 70% and 60% by distance. Dim unrelated branches to 50%.
Hover restores full emphasis along the branch. Press uses 80%.
Choose black or white text against the animated fill using the solid
card color as the backdrop estimate. Keep the plot transparent.
On engines without `contrast-color`, keep the button's opaque fill and
ink together under each label.
Reserve focus outlines in the chart for forced colors.
Neutral/scales use the
pinned Fluent token subset, independently tested from the authored palette.
Its source is `@fluentui/tokens@1.0.0-alpha.24`, commit
`32b42a5bf79c1836047dfc7fae07b1320731bce4`; fixtures retain exact source hashes.
Contrast targets are 4.5:1 normal text, 3:1 large text/non-text indicators, subject
to the explicit visual exceptions above. Subtle elevation strokes are construction
lines; keyboard focus supplies an independently visible boundary.

### Control fills, borders and focus

Alpha applies to fills, never whole controls. Textboxes/combobox triggers share
ordinary fills; focus, popups and disabled roles stay independent.

| Role | Light | Dark |
| --- | --- | --- |
| Ordinary rest/hover/press/disabled fill, CSS RGBA | `#ffffffb3`, `#f9f9f980`, `#f9f9f94d`, `#f9f9f94d` | `#ffffff0f`, `#ffffff15`, `#ffffff08`, `#ffffff0b` |
| Input-active fill | opaque white | `#1e1e1eb3` |
| Ordinary perimeter/bottom, hex alpha | black 0F / 29 | white 18 / 12 |
| Pressed/disabled flattened stroke | black 0F | white 12 |
| Accent rest/hover elevation | white 14 over black 66 | white 14 over black 23 |
| Disabled label | `#bdbdbd` | `#5c5c5c` |
| Unchecked checkbox stroke, WinUI ARGB | `#72000000` | `#8BFFFFFF` |
| Disabled unchecked checkbox stroke | `#00000037` | `#FFFFFF28` |
| Consequential accent base | AccentDark1 | AccentLight2 |

Buttons/checkboxes/toggles use authored 1.2 px strokes; this biases Chromium
fractional-DPI snapping, not native thickness or identical physical pixels.
Accent pressed/disabled borders are transparent. Accent hover/press use the same
base RGB at 90%/80% opacity; one native luminance calculation chooses exact black
or white label text from the opaque base and that text never inverts on interaction.
Selected segments, checked boxes and switches share this ladder;
progress/selection markers use the base only. Forced colors use Highlight/HighlightText.

Textboxes paint one padding-clipped fill and a straight 2 px lower strip within
rounded clipping, not a bent perimeter. Focus accents the strip. Pointer focus
suppresses only that textbox's extra dual ring until blur; keyboard focus retains
it. Disabled textboxes remove the strip and flatten all edges. Comboboxes likewise
paint one fill with independent elevation edges, never stacked fill gradients.
Ordinary keyboard focus uses a 1 px inner separator and 2 px outer Fluent ring;
mouse activation does not request it. Forced colors keep a system-visible outline.

Checkbox outer geometry is 16 px, with a centered roughly 12 px pinned Fluent
checkmark mask and small dilation; mixed uses the subtract mask. Switches are
40×20 px: thumb 12×12 at rest/disabled, 14×14 hover, 17×14 pressed, elongating
inward. Off states retain native translucent alternate fill and strong stroke,
including disabled; checked borders are transparent. Disabled fills/thumbs follow
native roles, with the unchanged off-stroke as the explicit local exception.

Progress has a neutral track,
accent active/resumed, yellow paused, neutral-gray plain canceled; forced colors
use Canvas/Highlight. Sync/Integrity uses radiogroup/radio with exactly one
aria-checked selection. Border removal never removes keyboard/forced-color cues.

Disabled-label blur was not reproduced in the clean installed gallery. Do not
change tokens on that hypothesis. Reopen with runtime, DPI/text scaling,
active/monitor-move and HDR/material state, plus same-frame enabled/disabled
captures; whole-surface blur needs host rasterization investigation.

#### Clear buttons

Use `nami-button--clear` for the rail's Actions, New task and Close, Setup folder controls,
More options, batch removal and Clear results, preset icon actions, review
search and Details. Keep the icon or label solid over a transparent fill and
border. Hover adds the task-card highlight and a faint flat border. Press
reduces the fill and keeps that border. Disabled and aria-disabled buttons
use muted ink with no visible fill or border. Preserve keyboard focus and
forced-color feedback. Active Edit and armed Delete keep their accent.
Inline Save uses the Regular outline glyph for both creation and rename.

### Surfaces, appearance and motion

| Surface | Contract |
| --- | --- |
| Content card | Static 1.2 px outline; Light `#EBEBEB` fallback, black 6% blended stroke, white 70% fill; Dark `#1C1C1C`, black 10%, white 5%. Secondary/tertiary blends remain contextual roles; no hover/press. |
| Flyout boundary | Black 6% Light / 20% Dark with opaque stroke fallback, separate from accessible control strokes. Ordinary SDR dialogs/menus retain black elevation shadows. |
| Advanced Color | Dark menus/comboboxes and non-keyboard-focused dialogs suppress CSS shadows when HDR dynamic-range or native SDR-WCG evidence says Advanced Color. Boundary remains; Light/cards/fills are unchanged. |
| Motion | Shared tokens/Fluent easing for controls, disclosures, progress and dialogs. Reduced motion stops/reduces non-essential transitions. Virtualized creation/recycling never animates. |

Advanced Color shadow suppression mitigates the external DWM composition defect;
it is not a Windows fix or a promise that translucent fills are exact. Raw Win32
controls reproduce it without WebView2/Mica; legacy screenshots cannot see the
FP16 halo. scRGB output was rejected because it changes translucent colors/HDR.
[BUGS](BUGS.md#desktop-material-composition) owns the residual/reopening record.

System/Light/Dark is a production DOM combobox: disabled until its initial cosmetic
read, serial revision-bound choices, canonical accepted display only—never
optimistic CSS. Failure/Refresh reads current state; it does not claim the old
write settled. Generation fences suppress late replies; no sticky original-response
fence. Cosmetic failure stays local/sanitized and does not block operational readiness.
High contrast temporarily overrides the saved choice without overwriting it.

The portaled fixed listbox matches trigger width, centers the selected option
when possible and clamps to an 8 px viewport inset. Resting options are transparent;
hover/selection share a neutral overlay, selection adds a 3 px accent pill, press
weakens the overlay. Trigger elevation flattens while pressed/open; keyboard ring
remains. Popup is opaque theme surface with flyout stroke/radius and elevation 16,
not Acrylic. Forced colors use Canvas/CanvasText/ButtonBorder/Highlight/HighlightText.

The same initial cosmetic snapshot drives native material, opaque background and
the first page appearance envelope before creation; section initialization cannot
delay operational readiness. This is not a compositor flash-free-paint guarantee.
Live appearance reads/apply coalesce on the native UI thread; subscription precedes
initial read and changed native generations cannot overwrite newer state.
Unknown/unreadable display flags retain prior state. pywebview's form also handles
theme changes and sets the backdrop to none in light mode, so the material
reapply after each change is what keeps Mica in light mode (M2-A2,
[EV-0042](../evidence/EV-0042/README.md)). Appearance-envelope revisions
are not persisted cosmetic or bridge-protocol versions. Injected contrast/CDP
evidence is not a real OS-theme-transition witness.

Unconfirmed native reapply publishes degraded and restores an opaque page base.
Startup refuses only if native enhancement may have changed the surface and opaque
rollback cannot be confirmed. Appearance observation survives incomplete/exceptional
Close and closes once after complete service shutdown, before destruction.
Dialogs keep compatible exit state before close; no minimum visible exit duration.

### Scrolling and gutters

Window size is 1280×800 logical px with 1024×640 minimum through pywebview's public
API; its backend performs DPI conversion. No JavaScript/native-minimum correction.
A 48 rem container query preserves stacked reflow under WebView zoom.

Shell padding is 24 px except inline end: subtract the shared 10 px scrollbar
(`--scrollbar-size`; no page hard-codes its width) to
14 px. No document gutter; each work panel keeps its stable gutter even with hidden
outer overflow, making normal-theme content end 24 px from the edge. Forced colors
keep shell padding and browser scrollbar width consistently across pages. The
natural-height gallery alone has document scrolling/stable gutter and symmetric
24 px padding; its production-shell specimen temporarily removes/restores that override.

Plan/Inventory use one two-axis viewport, opaque sticky 24 px header and shared
column tracks; the viewport alone reserves a stable vertical gutter even if rows
fit. Horizontal scrollbar reduces usable row height. Reveal reserves the header,
and file-column resize keeps its initial width snapshot. Setup/generic tables
instead use vertically scrolling bodies below fixed headers, matched gutters and
outer horizontal scrolling. CSS matches the gutters. The Runs and Locations
separators measure tracks for resizing and accessible values.

Scrolling stays browser-owned. M1 CSS approximates Fluent with fixed gutter,
thin resting thumb widened on hover/drag, subtle track and no extra pressed/fade/
pane show-hide logic; forced colors use browser defaults. Wheel, keyboard, track
click and drag stay native. Native Fluent overlay/fade/input/system preference
parity requires coordinated host startup changes and is an unaccepted ride-along,
not a flag or vendor patch. TOOLS owns current development/installed compositions.

### File-row components and geometry

The shared skeleton and integrity cell render page-local projected views;
function signatures, argument schemas and supported keys are source-owned in
`file_row.js`, `plan.js` and `integrity.js`, not another wire contract. The gallery
uses those same components with test-only fixtures; production keeps real hierarchy,
selection and activation owners. No fake Plan/session/temporary command ships.

Projected state chooses a fixed semantic role; the browser never derives domain
result, urgency, hue or counter ratio. Actual completed NOOP says green **No change**;
other skipped outcomes, including deselected NOOP, say neutral **Skipped**. A
projected executing/verifying cell uses its finite 0–100 percentage for a 4 px
bar across the cell with 8 px side insets; supplied text labels accessibility.
Unknown progress remains text/indeterminate. Terminal text never disappears.

The task rail's bar and the status card's bar on Plan and Integrity share one
painter (`paintProgress` in `render.js`) and one lifecycle cue
(`progressLifecycle` in `task_status.js`): a paused or held run's bar is paused,
a canceled session's is canceled, and an indeterminate one stops animating with
them. A rising value glides linearly over the time since its last change, clamped
to 50–400 ms, so the bar trails the reported value by about one update and never
shows unreported progress; a falling value or a different task or session jumps.
Reduced motion keeps the instant transition. Inline copy and verification
bars use the same painter. A live row retains its track across updates.
A new row or a different item in Integrity details starts at its own
reported value.

| Shared geometry | Contract |
| --- | --- |
| Production Plan/Inventory | 24 CSS px rows; every table instance passes its own row height, with no renderer default. Two fixed virtual spacers; no zebra fill on spacers. |
| Typography/checkboxes | 12 px/16 px caption text; 16 px boxes, semibold folders/state labels, monospace checksums in rows and item details. |
| Headers/columns | Same tracks for header/body; Name absorbs passive growth. Freeze fitted non-Name widths at first visible loaded layout; hidden/disconnected waits, reuse retains widths. |
| Resize | Constrained pointer/keyboard parity; Notes yields width until its minimum. A positive fixed-column resize cannot exceed remaining Notes reserve. |
| Minima | Action 6 rem; Inventory Filename/Modified/Notes 12/7/14 rem. Existing generic/gallery File/Notes 12/14 rem constraints remain. |
| Neutral facts | Size, Modified, Notes and rail paths use `#616161` Light / `#adadad` Dark; forced colors use system text. |

Physical row/column geometry, fixed tracks, constrained resize, width-preserving
horizontal overflow and focus/reflow are installed-gallery acceptance, not a new
browser-owned ordering or selection model. Do not infer domain policy from static
gallery checkbox reconciliation or its sample action counts.

Gallery row specimens use the review pages' seven columns: Selection, Filename,
Action/Presence, Checksum, Size, Modified, Notes; Selection has no visible
caption but retains its accessible name. Six focusable separators control preceding tracks, not Notes' outer edge. First resize
freezes fixed tracks; File/path alone flexes with a 12 rem minimum, Notes at least
14 rem. Pointer/Left/Right share the same inverse-Notes calculation, preserving
intervening tracks and right edge. Effective minimum is max(48 rem, fixed tracks +
12 rem File + stored Notes); overflow preserves customized widths. Widths are
DOM-local, not persisted/bridge state. Only direct rows own zebra fill, ending at
the last row, on the odd ones by row index so a window at an odd offset keeps
each row's stripe; cells/group backgrounds stay transparent with no filler height.
Folders have borderless disclosure/mixed checkbox, children indented basenames.

### App icon and glyph vocabulary

The app icon combines rear source-sheet outline and front paper/water layers:
sky, teal wave and deep right-rising swell. The three 256×256 SVG masters under
`interfaces/branding/` are full-color gradients/shadows, blue-main/dark-blue
two-tone and currentColor mono. Flat variants omit teal and add the left closing
bar; the color master has no bar. Remaining geometry is shared.

Masters are packaged artwork outside web glyph/palette rules. Full color is
ratified for executable/title bar/taskbar; mono variants serve in-interface text.
Tracked `namisync.ico` has 16/20/24/32/40/48/64/128/256 px frames. Builds consume
it unchanged; tests check parsing/sizes, not regeneration or byte equality.
Regeneration requires explicit artwork review.

#### Maintaining the icon vocabulary

[TOOLS](TOOLS.md#icon-maintenance) owns catalog edits, authenticated archive sync,
generated registries/receipts, native 16/20/24 artwork/fallbacks, license updates
and checks. Do not hand-edit generated regions, maintain another glyph/hash
catalog, or package maintenance tooling. Registration never authorizes placement.

#### Icon placement and meaning

Icons differentiate rather than decorate. Text-and-icon lists/menus stay text-first;
frequent or attention-demanding actions may receive supplementary glyphs, with
consistent text alignment. Familiar clear actions may be icon-only when their
button has an explicit accessible action name and hover/keyboard tooltip; ambiguous
actions keep text. Close, Clear and Cancel must remain contextually distinguishable.
The glyph itself is decorative. A badge already carrying status gets no duplicate
status icon. Use one consistent glyph per contextual action, never similar variants
as decoration. Preserve fixed local artwork rather than substitute font glyphs.

Every icon on a control whose role is accented uses Filled artwork, kept while
a pending request disables the control; elsewhere icons are Regular unless
named. A control that switches between an accented and a neutral role switches
its artwork with it: Resume's Play, an armed Cancel's Stop, Autoscroll's
location arrow while off, an active Filter trigger's filter and chevron,
Edit presets while on and Delete while armed.
Plan and Sync preset setting indicators use Filled artwork for active
states and Regular for their muted alternatives. A nonzero filter count
also uses the Filled filter glyph.
Hover, press and forced-colors fills are states, not roles, and change no
artwork.

| Action | Glyph | Meaning boundary |
| --- | --- | --- |
| New item/task | `add` | Creation in the current context; retain text when the kind is unclear. |
| Browse/open folder | `folder-open` | Folder access or selection, not starting a sync. |
| Drive cards | `hard-drive`, `map-drive`, `usb-stick` | Use the map for network drives and the stick for USB or removable drives. The icon does not establish scan eligibility. |
| Save | `save` | Persist an editable choice; not execute a reviewed plan. |
| Close/clear | `dismiss` | Local dismissal or clearing, with an explicit contextual name. |
| Settings | `settings` | Open settings. |
| Search | `search` | Find/filter in the named scope. |
| Delete | `delete` | An actual removal action; retain consequence wording where needed. |
| Edit presets | `edit` | The Presets card's edit mode toggle, pressed while on; not an edit of Setup. |
| Rename | `rename` | Opens an inline rename of the named item. |
| Reorder preset | `re-order-dots-vertical` | Drag a saved preset within the displayed type. |
| Development instance | `apps` | The title strip's development badge, an image named "Development"; not an action. |

## Host and security boundary

INTERFACES owns singleton/token/prerequisite admission, per-user paths/logging,
database startup, native origin/navigation controls, appearance landing and ordered
shutdown. Production uses Edge Chromium/WebView2 and packaged local assets with
no silent fallback. M1 does not invoke the Evergreen bootstrapper; missing runtime
gets read-only installation guidance. Unsigned packages publish hashes/source
identity and honest unknown-code-policy guidance. Browser state grants no authority.

GUI-only data-dir relocates every artifact together. The development launcher
uses its distinct mutex/title and NamiSync-Development root, which `namisync-gui`
from the source tree (or any GUI whose resolved root is that root) shares under
that same identity; test compositions'
local-index seam is not a production argument/environment/page/bridge override.
Clean installed-wheel evidence is separate from editable preview. The old PySide
proof/mockup is [historical](obsolete/ui_mockup/mockup.md).

BRIDGE owns dispatch/envelope/identity/recovery, neutral readiness and response
custody. The initial five-second readiness deadline does not turn a nonce into
authorization. A genuine replacement permanently retires page command/appearance
authority and directs close/reopen plus fresh review; admitted work still settles.
Same-document history/canceled navigation are distinct. Private parsed response
adoption follows BRIDGE, not an obsolete deep-copy recipe.

Keep first-head CSP, inert text/layout-control markers and bidi isolation. No
innerHTML or executable/attribute/URL/style/command interpolation of filesystem
text. Ordinary Unicode stays exact; raw callback IDs remain separate from display.
Only bridge.js references window.pywebview. Static assets are not an API channel.
Native shutdown runs off the UI thread with visible Closing. See
[Closing NamiSync](#closing-namisync) for its decision and waiting states.

## Interaction contract

### Closing NamiSync

Closing the window shows “Pausing all tasks…” while NamiSync pauses
resumable work, holds pending tasks and halts pair submission.
The [host](INTERFACES.md#closing-the-desktop) asks once
if work was active or closing could lose a pair or a pause. The owned
dialog shows the active count and what is now saved, held or still to
stop. It distinguishes live-only pauses from unconfirmed saves. A pair
whose start is uncertain gets a warning without a guessed count.
Saved pauses and held tasks alone close silently.

**No** is the default. The window stays open, running scans and plans
may continue, and pauses and holds remain. Resume all continues a halted
batch. **Yes** keeps saved commitments and pauses for the next launch.
The window stays until the remaining tasks settle, showing the count
as it changes, for example “Closing: waiting for 3 tasks to stop”.
Maintenance takes precedence on this line. A failed shutdown still
offers Retry or Cancel. Windows ending the session skips the decision.

### Desktop command behavior

Under the [desktop ownership rules](INTERFACES.md#desktop-ownership-traces),
the Execute dialog retires on settlement even when Plan cannot reload.
Show Verify as current and retain the execution result. Close follows
current custody. If Close is refused during a read, restore usable review
actions and preserve search input. Uncertain selection still blocks Execute
and must leave a safe exit. A late preset save cannot dismiss a different
editor, move its focus or overwrite edits. Clear stale hints when context
changes. Report listing problems separately from a confirmed save.

Incidental wording, transient notices, intermediate paints and refresh timing
may change freely. Drop a stale hint or reread on return rather than track every
intermediate state. A change to what the user approves, what happens, what they
believe happened or how they can recover needs an explicit contract, as does one
that loses input or acts on another target.

### Shared review behavior

Card labels/file rows are not browser-text-selectable; expanded Task/Item details
and editable fields retain selection/copy. Detail buttons remain controls.
Selection/highlight paint never changes tracks. A task's function (Sync or
Integrity) is switched by the title strip's selector, whose place and keyboard
model [Navigation](#navigation) owns. Plan Again is
absent during execution or unsettled admission, with original-outcome recovery
still available.

Plan and Inventory build their review chrome through one surface
(`review_surface.js`): the page header card, the
status card with Previous run and its Details toggle, the toolbar card around the page's table
slot, and the Details pane, in that order. Header content, status actions,
filters, search wording, the table slot and Details content are explicit
options; the surface owns Details visibility and focus return, opens one menu
at a time, and disposes every part when the page disposes. When Details that
held focus is hidden, by the Details button or an update, focus goes to the
Details button, or to the status title when no review remains. A static check
(`test_frontend_static.py`) limits page imports to the surface, the page's cell
module, the neutral `render.js`, `format.js` (bytes and dates), `icons.js`,
`causes.js` (cause wording), `task_status.js` and
`task_record.js` (the task record's read accessors), and the
shared data table (`data_table.js`). The shell connects page actions to
`review_commands.js` for reads, publication and selection, `session_commands.js`
for execution and integrity actions and `setup_commands.js` for Plan again, Retry and Edit setup.
In page source the check forbids roles, keydown
listeners, `ResizeObserver` and classes owned by the shared parts, including
the row and filter menus; it catches every access path, `\u`/`\x` escapes and
same-quote string concatenation, not deliberate obfuscation. The row-substrate
check has no page-specific exemptions. The review parity probe
(`tests/assets/review_parity_probe.mjs` with `review_parity_allowed.json`)
renders both pages in paired states and compares each shared part's role,
label, classes, text, hidden and disabled state and child order; every
difference must be a recorded page option or a recorded departure. It does not
witness timing, click behavior or missing-value text. Its scenario messages
are the causes the shell and command modules store and the causes `bridge.js`'s recovery getter
builds afresh, frozen, on each read; the reload cause names the page's reload
control, read from the page. `joinDistinctText` in `render.js` is the one
sanctioned display-only dedupe of rendered text; the text-gate ratchet does not
detect it. `render.js`'s `updateText` memoizes one element's rendered text, and
no other asset reads DOM text; Plan's row intent cell and Inventory's presence
cell skip a redraw by comparing their own row-view values instead. The text
gate's allowlist holds only the bridge's error-envelope check. The host status
line shows one cause; the idle cause (`Ready`) hides it. `index.html` marks the
line `data-state="starting"`; any page write and the host's close and reload
writes remove the marker, the host's before its text, and startup shows the idle
cause only while the marker remains. If the host removes the marker and its text
write then fails, the line stays "Starting...". A close write sets
`data-state="closing"` instead, and while it is there `renderHostCause`, the
page's one writer of the line, writes nothing, so neither a later click nor a
late answer replaces the host's text. The host removes it when the user cancels
an incomplete close; the line then keeps its text until the page writes again.

The startup notice (M2-B21 O2b) is `index.html`'s hidden
`.nami-startup-notice` section before `#app`: a heading, a `role="status"` line,
the indeterminate progress component (`aria-hidden`; reduced motion stills it
as it does every bar) and a secondary advisory line. The host
reveals it and writes its fixed text on every start
([INTERFACES](INTERFACES.md#logging-and-host-startup) owns the wording and the
phases); no page script writes it. It sits below the caption strip, centered.
While it shows, `app.css` hides everything in `#app` but the header, so the
shell cannot be clicked or focused and the header stays the drag strip, and
hides the header's "Starting..." line while that line still carries the
starting marker; a host close write replaces the marker, so "Closing safely…"
still shows, and a close held until startup finishes also shows it in the
notice. `finishStartup` removes the notice once the bridge opens, before
the task list is read.

During the reversible close decision the open page marks the line
`preparing-exit` and remembers its latest status for Stay. It leaves
a replacement document's reopen guidance alone. Confirm gives the
line to the host until shutdown ends.

Automatic post-copy Verify opens once when observed, then respects manual return
to Plan. Keep that switch while Sync's card can read Execution completed beside
a failed Verify. Removing it needs that failure visible on Sync, and the original
result still reachable after release. Before original release it uses bounded execution review/operation identity
and that run's controls, without creating/mutating an Inventory publication. Release
opens ordinary target Inventory; original Plan/results remain. Between files Go
retains the last observed subject; Gap/phase/terminal/session replacement retires it.
Verify headline/counters describe that phase, including partial/failure/cancel,
while recording/audit issues remain visible. Partial execution telemetry never
becomes a fabricated final counter.

Observed recall evidence gets the 16 px Fluent plain cloud, 6 px name gap, clipped
16×12 slot shifted up 1 px. Label/tooltip: “Not fully available locally. Access may
retrieve content through your provider.” Remote files filters include directories
on their own evidence; matching rows are not total download bytes. Unmarked files
are not certified local. Aggregate recall facts remain available for later status
work, without another cloud paragraph/modal or remote-completion claim.

Background snapshots preserve foreground drafts, highlight, selection, scroll
and current feedback. Same-session confirmed Inventory views can be reused; pending
change, replacement, release or uncertain delivery requires current bounded read,
with only the latest reread behind an in-flight one. Explicit reread keeps mounted
pane/tree focus/expanded Task details/anchored scroll and retires prior item evidence
before new publication. A view read never changes scan/integrity activity status.

### Setup and location flow

Only the selected Sync/Inventory type's Create action is visible. The type selector
supports arrow keys. Changing a folder's purpose invalidates prior folder authority.
Inventory uses one Root and shows the admitted frozen root. Setup reads defaults,
captures per-task overrides, and never saves global settings.

Setup/Recent pairs are separate cards. Setup begins at work-area top with no
repeated visible task/type heading; accessible region identity stays. Each path
row has fixed Source/Target/Root label track, editable path with inset Clear/recent
caret and separate square Browse. Clear edits locally/invalidate candidate without
Python, even if textbox focused. Recent dropdown supports arrows/Enter/Escape;
pointer-open starts neutral, keyboard highlights, pointer movement restores hover.
Disclosure uses pinned 16 px up/down chevrons.

Drag one folder from Explorer onto the highlighted path field for Source,
Target, Root, A, B or Storage. The field uses its Browse rules. A refused
drop keeps the previous choice. If Explorer supplies no path (possible on
long paths), use Browse. Dropping elsewhere has no effect. A drop never
starts work, and Browse keeps the path as draft text.

Verify execution then Additive sync occupy the left option row with 16 px gap;
Additive maps on→additive, off→trash. More options sits right, changing only
disclosure, not values. Expanded preservation/update/casing/filter controls have
extra top space and 8 px row gaps; caption follows toggle, Add filter beside text.
Creation-time/ACL/source-casing and linked verification remain captured options.
No Mirror control; ADS is visibly unavailable/frozen off. [PLANNER](PLANNER.md#exclude-filter-syntax-and-effect)
owns exact exclude syntax/effect. No disabled checked option implies honored work.

Empty/resolved paths omit routine hints. Folder/action/recovery feedback shares
the area left of Add pair/Create, named by Source/Target/Root, with accessible
descriptions; it never inserts error text under rows or shifts top-aligned actions.
Mount controls stay with fields and row-specific outcomes stay in batch tables.
Clear/Browse/recent/More options/recent Refresh/New task are transparent at rest,
task-card fills on interaction and retain keyboard/forced-color feedback.

Before start, editing immediately drops accepted slot authority. Validate
unchecked text on Enter, blur, completed paste, picker/recent choice or
start. Moving between the input and Clear stays within the field. Leaving
Clear with text still present checks it. A delayed check retires only its
own wait notice. A missing folder asks the user to check the path or choose
another folder. Leaving a checked field unchanged keeps its original choice so a
different volume under the same drive letter cannot replace it. Refusal
stays editable/action-guiding. A Create refused because a folder choice expired
or was evicted unchecks that folder,
keeps its text and says to choose it again (both folders when both lapsed).
The next explicit Create checks typed text again. A Recent, picked or
preset-applied folder requires another selection before Create can start.
If a checked literal now resolves to a different volume or relative
folder, Create, replacement and preset save require an explicit recheck.
Press Enter on typed text or choose the folder again. Blur and another
Create cannot accept the replacement drive.
A selected file remains visible as not-directory,
never silently converted to parent. Native/workflow code owns parsing/admission.

Create remains available during an ordinary check: one guarded attempt shows
Checking folders and awaits the current check, without duplication or stale choice.
Editing abandons it; refusal starts nothing. Picker/mount waits keep their guards.
Ambiguity requires an explicit current mount, expiring purpose-bound reference and
fresh checks—not first-match or cached authorization.

#### Reopened Setup

Saved tasks return in rail order. Opening the app or selecting a tab starts
no work. Queued executions and integrity checks return held. Resume or
Resume all releases the original work. If NamiSync could not confirm that
a task finished opening, choose Open anyway to try again. A never-started task can also
be closed without opening it. Other tasks remain available. Open anyway
requires a confirmed hold or pause. When
Stop all begins canceling the task, the card and Setup show its progress
and then the cancellation. The saved input cannot be reopened.

A saved Sync pause keeps the same run, including linked verification.
Verify, Baseline and Rebaseline also resume the same run. An unfinished
file is read again from the beginning. Completed files keep their results.
Opening the task shows its saved totals and item results. If a drive is
offline, reconnect it and select Resume. The card and review warn when a
pause can resume only while the app stays open. Stop all first cancels
work that needs no loading, then opens and settles saved pauses one by
one. A paused run with an uncleared opening mark stays paused and explains
that Stop all skips it. Use Open anyway before stopping or closing it.

After a saved check finishes, the ledger stays read-only. You can browse
rows and open Show details. The toolbar, details and row menu omit Refresh,
new checks and changes to missing-item visibility. Use Edit setup to
start fresh.

A task reopened at Setup shows each folder by its
volume serial and relative path. Edit setup resolves those identities again.
Back to task discards edits and returns to the saved Setup.

**Plan again** starts a fresh Sync review with the saved options and default
selections. Execute still requires explicit review and confirmation.
**Full scan** scans the entire saved Inventory folder, even after a Refresh
of one file or subtree. Both actions use [replacement](#starting-a-task-again),
including its extra slot and retention for incomplete History. A listed
successor withholds both restart and Edit setup on its predecessor.

An interrupted task reports that its previous outcome is unknown.
**Retry** starts a new plan or full scan from the saved Setup. It never
repeats Execute or resumes an integrity check. Edit setup remains available.
When the previous attempt cannot be checked, withhold starts and edits.
A predecessor left awaiting cleanup offers only Close. Close finished tasks
leaves all reopened tasks alone. Close on an individual task retires its
saved Setup.

#### Edit setup

M2-B9a. A started task whose session has ended offers Edit setup, an `edit` icon
button beside Plan again, or beside Refresh inventory on an Integrity task's page; a Sync
task's Integrity page has none. It shows with or without a plan or scan, so a
canceled or failed first run keeps it. A running, paused or held session hides
it, as does a listed task that already replaced this one, and an unsettled
command of the task disables it.

It opens the Setup form in place of the review, headed Edit setup, which takes
focus. The task's folders and options show at once, locked, under "Checking this task's folders…";
then each folder shows where its volume is now. One that is not found
keeps the path the task started on with its ordinary status, and is not checked
by that path: type, browse or pick again. One whose volume is mounted more than
once has no mounts to choose from yet and says: "This volume is mounted more
than once. Browse for the folder to choose one." The form then edits as Setup does,
presets included, with the task type fixed and no Add pair or batch, since one
task replaces one. Create plan, or Create inventory, starts the draft in the
task's place ([Starting a task again](#starting-a-task-again)); the note beside
Back to task says: "Starting replaces this task with a new one. Going back
discards the changes here; the task stays as it is." If the folders cannot be
read it stays locked, without a Create, and says to go back and select Edit setup again.

Back to task returns to the review as any other page does: same selection,
commitment, sort, filters, position, session and controls, with focus on Edit
setup. Leaving by the rail does the same. Each opening starts from the task's
own Setup; no edit is kept.

#### Starting a task again

M2-B9b. Three actions start work again on a finished task in the same process:

| Action | Starts | The finished task |
| --- | --- | --- |
| Retry | its own folders and options, its folders found again | replaced |
| Edit setup, then Create | the draft's folders and options | replaced |
| Plan again | its own folders and options, with a mount choice where needed | stays, beside the new one |

**Retry** is an ordinary button at the start of that group: before Plan again and Edit
setup on the Sync page, and between Refresh inventory and Edit setup on an Integrity
task's page. It shows where Edit setup does, once the host has released the
task's session, when the last attempt did not do what was asked (`restartOffers`,
`task_status.js`):

- A Sync task: its execution when it has one, whatever Verify followed, else its
  planning. An execution counts when it never ran, was canceled, or its headline is
  failed, partial or refused; a run canceled after it found a mismatch is headed by
  the mismatch and still counts. Without a result, it counts when it ended other than
  completed. Planning counts when it was canceled, failed or refused.
- An Inventory task: its first scan, when that was canceled, failed or refused and
  the task has no recorded scan to show. A later Refresh, Baseline, Verify or
  Rebaseline runs again in the same task and replaces nothing, so Retry never
  follows one.

A run that finished and found mismatches, could not verify everything, had nothing to
do, or only recorded badly did what was asked: Retry stays away, and Edit setup, or
Plan again on a Sync task, serves it. Texts name Retry or Edit setup only where this rule shows them.

The host replaces only a task whose session it has released, a moment after the
session ends. Until then Retry and every text naming it wait. A draft can open
already; its Create stays disabled, and the note beside it is unchanged.

An execution that is queued, held or paused has to be canceled before its setup
can change, and its status says so (M2-B9d,
[Live execution controls](#live-execution-controls)). One that ended before it
started ran no items, so where no refusal cause says more its status reads
"Select Retry to plan these folders again, or Edit setup to change them first."
instead of pointing to Details, and nothing until Retry is offered. If its result
has an error, as when it failed before it started, "Review item results in
Details." comes first, and stays alone until then: only Details gives the reason.

**The attempt belongs to the task**, not to the page it began on: from the click
until its answer, Close, Execute, Plan again, Edit setup and Retry wait on that task
and nothing waits on another. Retry stays in place, `aria-disabled`, so it keeps the
focus. The status says "Checking folders…" while a draft's folders are checked, then
"Creating plan…" or "Starting inventory scan…". The folder check can be stopped with
Cancel in the draft, or by leaving it; both say "Folder check canceled. Nothing was
started.", in the draft or on the task. Once sent, no Cancel shows until the
new task's session is known.

**Confirmation.** Starting again discards the plan. If the user changed what it
selects and has not executed it, the host asks first and the page shows Execute's
dialog, headed Confirm replacing this task: "Starting again replaces this task and
its plan. You changed what the plan selects, and that changed selection will be
discarded." and "The new plan starts with its own selection." Confirm and replace
sends a new command; Cancel changes nothing. If the user has moved to another page
by then, no dialog opens there and the task says "Nothing was started, because it
would discard this task's changed selection. Select Retry to start again.", or
Select Edit setup for a draft.

**Success.** The page reads the task list, which alone says whether the old task
closed. The rail keeps the host's order, in which the new task stands where the old
one did, and it takes the old one's label. It opens if the user is still on the page the
start came from, or if the old task was the selected one. If the list cannot be read,
both tasks show and the rail says "Task started again. Could not confirm whether the
previous one closed." with Retry task list.

**Previous run.** While the task list names a run for the task this one replaced, the
new task's page shows Previous run beside Details, in the hyperlink button style of
Settings' About: on the Sync page and the Integrity page, whatever the task is doing, and
nowhere else. Its accessible name and tooltip are "Previous run in History". It opens
that run in [History](#navigation) and sends no command. A task that never ran passes
on the link it was given, so the link can name an older attempt's run; without a run
there is no link. It also shows beside a kept task's note, although some or all of that
run may be missing: History looks for the run when it opens, and says when it does not
hold it. [Back to task](#history-page) there returns to this page, on Previous run.

**A kept task.** When the old task stays, both are listed and the new one has a label
of its own. Until the old one is gone, the new task's status says why:

- "History recording degraded: the previous attempt stays in the task list, because
  some or all of its run may be missing from History. This does not affect your files."
- "The previous task could not be closed. Select Close on it to try again."

While its replacement is listed, the old task offers neither Retry nor Edit setup.

- Kept for its History, it still has Plan again and Close, and once its replacement is
  closed or itself replaced it can be started again like any other. The newest task
  then no longer says why the old one is listed.
- When it could not be closed, only Close works on it. Its Sync and Integrity pages and
  its card say so in place of every other direction, and no Reload view shows: "This task
  was replaced but could not be closed. Select Close to try again.", or Select Retry
  close after a Close was refused, when the card says "Close was refused. Retry close."
  While Close has to wait, they give its reason instead.

**No answer.** A late or lost reply offers Check outcome, on the task and in the open draft,
which observes the original command and never sends another. A task list
that names a task as this one's replacement answers it too. When the host has
finished and no such task is listed, nothing was started, and the task says so.

**A refusal** leaves the task's review, selection and controls as they were. In the
open draft it reads as it does in Setup, and the edits stay. On the task it reads:

| Refusal | On the task |
| --- | --- |
| Retry's folders cannot be found or used | "A folder of this task couldn't be found or used. Select Edit setup to check its folders." The host does not say whether the drive is connected (BUG-0474), so neither does this. |
| The ledger was replaced | "The ledger was replaced after this task's folders were chosen. Select Edit setup and choose them again." |
| A folder contains a NamiSync database | The [database overlap refusal](BRIDGE.md#fixed-errors) asks for a folder that leaves the database out. |
| All 128 slots are in use | the `task_capacity` text, since closing one task is enough; with 127 in use a replacement may take the last |
| Busy, maintenance or a restore | that refusal's own text |
| A draft the user has left | "The edited setup could not be started. Select Edit setup to try again." |
| Anything else | "This task could not be started again." |

A text above that names Edit setup replaces the refused execution's own advice to
select Retry while it shows.

The text goes with the next attempt, a Close, an Execute, Refresh or check, an
opened draft, or a new session.

#### Presets

The Presets card sits between Setup and Recent pairs and lists only the selected
type's presets as Name, Folders and Availability, in the shared data table with
Recent pairs' row geometry and five slots. A ready list with no presets
keeps its header and five empty slots without an advisory. Name stays at
10rem and wraps to two lines before truncating. Folders takes the remaining
space. Sync shows source then target, with their roles in accessible labels
and tooltips. Integrity keeps Root. The title and status have a 16px gap.
Each saved folder shows the resolved label when available and always
includes the saved volume serial, as in Locations. Both use monospace
in a muted rounded badge. Allow 2px extra after a label and after the
badge. The relative path starts and ends with a backslash.
A single backslash denotes the volume root. Long paths shorten in the
middle and retain the full marked text in a tooltip.

Sync centers two paths beside four noninteractive 16px indicators at the
right of Folders, spaced 6px apart. Verify uses `arrow-sync-checkmark` or
`arrow-sync`, Additive or Trash uses `document-add` or `delete`, and
trashing replaced files uses `archive-arrow-back`. The `filter` count
touches its icon and reserves two digits even at zero. Verify on, Additive,
trashing replaced files and nonzero filters use Plan's accent. Alternatives
use the same tertiary gray as volume badges. Tooltips name each state and the strip retains the complete
summary including preservation and casing. Integrity shows only its root.

Availability uses Recent pairs' labels per location (Online, Offline, Unavailable,
Checking…, Could not check, with the reason in the row tooltip); every row stays visible and can be applied
regardless of these indications. Probe the first listing, changed folders
and explicit Refresh. Reuse indications on unchanged reads, including
renames and task switches. A successful write stays successful if the list cannot be
read back. Refresh checks the list without repeating the write.

Applying is all or nothing: a Sync preset replaces both folders and every option,
an Integrity preset the root, and More options opens to show them. The folders
arrive as freshly checked choices, so Create starts with them without admitting
them again or asking for a mount (the start still re-checks them). Nothing
changes unless the answer is the clicked preset's (its name and the folders its
row showed), every folder resolves, and Setup is unchanged since the click (same
form, choices, type and uninterrupted visit, with no edit) and can still take it (not frozen, starting, closing
or running a batch); otherwise the status
names why ("was not applied: it no longer exists", "presets changed meanwhile",
"its source folder is offline", "Setup changed meanwhile", that the desktop
refused it, or that NamiSync could not confirm it). A successful apply, a failed
one and refusals other than a changed Setup read the list again.

Save preset in Setup, left of Add pair where present, opens a temporary
last row showing the current folders. It shares Rename's input and icons.
An overflowing list scrolls smoothly to the draft unless reduced motion
is on. The saved row takes its place and retains focus if still in the editor.
Enter or Save creates the preset. Escape or Cancel discards the row.
The typed name stays with its Setup draft and task type. Switching tasks
or leaving Setup and returning does not give a late answer permission to
dismiss a reopened editor or take focus. A failed reread leaves even an
empty editor open. Save is available only with a readable listing. Cancel
returns focus to Refresh when Save preset is disabled. Save uses the
checked folders and current options. Unchecked folders, a taken
name, 32 presets, an invalid name or options, an unavailable or overlapping
folder, a damaged or newer file and an expired folder choice each refuse with
the next step. A changed drive invalidates only the matching choice in
the originating form. A late answer cannot clear a newer choice.
Names match ignoring case, so a taken name is reported without
repeating the typed spelling. A save or recovery the desktop refused outright
says presets could not be changed; it and an unconfirmed one are reconciled by
the re-read list, never resent. States: per-type empty guidance, a damaged file
(Setup still works; Set damaged file aside keeps it), a newer file left untouched, an
unread list (presets.json beside settings.json could not be read: check it is a
readable file not in use, then Refresh). Save preset is
disabled for a damaged, newer or unread file. A control a paint hides or
disables hands focus to Save preset after naming or recovery, to Edit
presets in edit mode, otherwise to Refresh. One action runs at a time, and
the card is hidden while Setup is
frozen. Feedback sits beside the Presets title within the header height.
Ordinary progress and successful saves, renames, deletions and applications
stay silent. Delays, validation, refusals, failures, uncertain results and
recovery remain visible. Messages belong to one visit to this task and type in
Setup. Clear them at the next preset action or on leaving that editor.
Edits, folder rechecks and list rereads preserve outcomes, including
refusals arriving after an edit. Only Apply needs an unchanged draft
and folder choices to install. A save's answer takes no focus from outside
the card and cannot dismiss a reopened name editor.

The Name heading and rows reserve the same space for a 16px handle even
outside Edit presets. In Edit presets, drag the dotted handle left of the
name to a gap in the list. A line marks the proposed insertion. Near the
top or bottom the list scrolls. Escape, loss of capture or dropping
outside the list cancels.
Up and Down on a focused handle move one place. Reordering is unavailable
while naming or confirming deletion, during a request or with only one row.
The list shows the saved order after rereading. A stale order is refused
and the refreshed list lets the user choose again.

Presets are renamed and deleted in place. Edit presets, an icon toggle
(`edit`) beside Refresh, pressed while on and then filled
with the accent (forced colors included), swaps the table
for one of Name, Folders and Actions, with Actions the width of Availability, over the same
type's presets, offline ones included. Each row's Actions hold Rename
(`rename`) and Delete (`delete`), icon buttons whose name and tooltip quote
the marked preset name ("Rename 'Nightly'"). Rename edits the name inline in
its row (Enter or Save sends the trimmed name, Escape or Cancel restores; the
identical name closes without sending, while a change of case is a rename).
Rename and new presets use transparent Save and Cancel icon buttons
matching Rename and Delete. Delete asks
"Delete 'Nightly'?" in place of the name and arms the same button for five
seconds. Only a second activation during that interval deletes. Holding
Enter cannot confirm. Escape in the card, another row action, Refresh,
replacement of the preset or leaving the page disarms it. While editing, rows
are not applied and Save preset is off; entering closes its name row. One
action runs at a time and is never resent. Submission disarms Delete
and another rename, delete or the toggle does nothing. Every attempt reads the
list again, which reconciles an unconfirmed
outcome. A refused name stays editable;
a preset no longer listed closes its row. Focus stays on the toggle; opening
goes to the name or Delete, closing back to the row's Rename or Delete; a
renamed row's Rename or the row after a deleted one takes it once, on the
paint that settles that change and only if focus is still in the card; a
focused control that vanishes hands it to Edit presets. Leaving edit mode
closes an open rename or delete. Another task or type ends edit mode at once,
even while a rename or delete runs: that action still completes, and its
answer is said only in the task and type it started in. Nothing left to edit
(no presets of this type, a damaged, newer or unread list, or a Setup that
takes no input) ends edit mode too, but not while an action runs: the paint
after its answer ends it. Edit presets does nothing while an action runs and
is disabled while there is nothing to edit. Setup hidden and shown again keeps
edit mode. A rename's or delete's status follows the card's rule above; a taken
name (ignoring case) asks for another, and a rename or delete the desktop refused
outright, or a delete the page could not send, says presets could not be
changed.

#### Recent pairs and batches

History runs, Locations, Presets, drives and Recent pairs share one keyboard
model for row actions. Tab enters at the last focused action still available,
otherwise the first available one. Up and Down move focus without wrapping.
Home and End go to the first and last available rows on the page. Skip
empty slots and rows with no actions. When the main button is disabled,
focus the row itself if it still has [path actions](#path-actions).
Enter or Space activates a focused button. Tab and Shift+Tab leave the
rows. The separate preset editor keeps
its normal controls and text editing keys.

Every table is an instance of the shared data table (`data_table.js`), never
a native table. Recent pairs is a row-action instance
that keeps each pair's row by mapping, so focus survives a render that does not
disable its select, even one that moves the row (a kept row moves with
moveBefore where the browser has it, else insertBefore, which drops focus
inside it). Availability never disables selection. The batch is a flat
instance rebuilt on every render. Each page owns its `role="table"` wrapper,
header row and column template; each instance sets its own row height. Both
share caption/header/zebra surfaces, 56 px two-line rows, 28 px headers, 12 px
folder-column insets and five reserved slots; excess scrolls below a fixed
header. Empty slots are inert/inaccessible fillers after the rows. Source:/Target:
share label width, paths tail-elide with full tooltip. A Recent pair row paints
hover/press/focus whole, never per cell, from its one select button, and a click
anywhere on it selects through that button. Batch rows have zebra only; their
remove button owns its clicks. Online has a green dot, Offline red, neutral text
and 1 px lowered dots.
Missing root/volume is Offline; other refusals Unavailable; incomplete probes show
Checking/Could not check. All rows remain visible; selecting any current pair fills both fields and checks
both folders afresh. Leave unavailable choices editable with guidance.
Reuse indications for the same mapping and endpoints until Refresh.
The current recent query returns at most five; a new setup, or selecting an
editable one, reads recents again. Refresh is ephemeral probing, not
task start/authority; unresolved identities never display a stale drive hint.

Add pair waits for both folders to resolve. It shares any pending ordinary
check and abandons the addition on edits or refusal. Only then does it
capture private checked choices and options for the pair.
The coordinator holds at most 48 stable-ID pairs with per-row options/results.
Queued rows show paths, Verify/deletion/filter/preservation values; later form
edits cannot change them. Canonical preparation replaces only that row's snapshot.
Rows belong to their origin Sync task; Inventory hides, rather than loses, its queue.

One batch gesture serially prepares settings and submits each pair's
original choices for fresh host admission. Preparation refusal affects
one row. Removal before submission prevents it and late settings replies
cannot revive it. Submitted
Create/Start cannot be removed. Delay keeps original payload/promise and read-only
Check, never replacement/replay. A fixed unknown blocks new batches from
that origin but leaves Check available for a later submission in the running
batch. Created tasks are not rolled back.

Pause all also halts the running batch, at the click and before its command is
sent (`haltBatch` in `setup_commands.js`), and Stop all does so through it.
The batch checks the halt before each pair and after preparing its settings.
A pair stopped there is queued again with its original choices. A pair whose task
is being created finishes; if its scan reaches the host after the host's pause, it
waits or runs like any later session. The halt is a fact of the page, not of the
reply: the batch stays paused if Pause all is refused, late or unconfirmed. Only
Resume all continues it, also at its click and whatever the host answers, from its
origin whichever task is current. Nothing resumes it by itself, and a click is never
remembered: while either request is in flight, neither can be used.

The host forgets a checked folder after half an hour. Resume all submits
the choices captured with each pair for fresh admission. It never replaces
an accepted choice with a new lookup by path. If a choice lapsed, its pair
is refused with "That source folder selection is no longer available. Choose it
again." (or target, or both), the later pairs go on, and the pair's blank task stays
with its folders filled in: the user chooses that folder again there, or adds the
pair again.

The page has one batch at a time, running or halted. While one is halted, Create
batch is disabled on every task, and its origin keeps its task type; other tasks can
still start one plan or an Inventory scan. As ever, a task with queued pairs cannot
start its own form, and Add pair and Close wait for a pair with an unknown outcome.
A pair added to the halted origin joins its batch. An unknown pair does not hold the
others back. The halt also ends when its pairs are gone, removed or closed with
their origin, and when the outcome of the origin's Close is unknown: that task can
never go on, so its pairs stay queued there and other batches run.

The origin's Setup says "Batch paused. Use Resume all to continue it." unless the form
has a message of its own. Its card says the same unless it shows an error or why Close
waits, as while a pair is being created or its outcome is unknown. A task whose own
queued pairs wait for the batch says "The batch in Task 1 is paused. Use Resume all to
continue it before creating this one." Both name Resume all only while it is usable.
The pairs keep reading Ready.

Add pair precedes single Create, which remains visible but disabled for queued/
unresolved batch work. Conditional table sits near actions; right-aligned Create
batch is 8 px below it. Create batch/Clear results stay visible while table exists,
disabled without eligible work/settled results or during guards. Clear removes only
settled receipts, never tasks/unknown outcomes; hide table only when empty.

Navigation retains coordination. Genuine replacement stops only unsubmitted rows;
admitted tasks are rediscovered. An origin that closes or is replaced discards its
queued rows, which only its own Setup shows, and detaches pending settings
preparation. Outstanding task creation and unreconciled start outcomes
block Close and new form starts. Adopted tasks name their origin blocker.
Check remains on the origin.
Popovers, global trays and a dedicated Batch page remain unimplemented alternatives.

### Path actions

Right-click a path row or use the Menu key or Shift+F10. Keep the
existing row actions and navigation. Double-clicking a Storage folder
still enters it. No double-click launches a file.

- Group actions under side headings in one column. Use Source and Target in Plan, A and
  B in Compare, and distinguish previous and new target paths on moves.
  Keep each side's spelling. Never guess a path from a shortened name.
- **Copy path** copies the recorded path, even offline. **Open in Explorer**
  shows the item in its folder. **Properties** opens the Windows dialog,
  where size on disk can differ from Storage's estimate.
- Open the menu immediately. Show Copy while each side checks availability
  independently. Recheck before a Windows handoff. Report a vanished
  item as missing. Keep Copy and offer **Open containing folder** only
  when that folder exists. If a drive moved, use its current letter for
  Windows actions. Say when the drive is disconnected. Polling keeps a
  drive menu open until the row disappears or its identity changes.
  A newly identified drive gets fresh actions on the next gesture.
  Return focus to the drive row if Scan became disabled.
- Use these actions on file, folder, drive and pair rows, including
  presets, recents, queued pairs, Locations and listed database files.
  Presets keep volume-relative paths. History items offer just their
  recorded path. A run summary or a field containing path text is outside
  this gesture.

### Review viewport, focus and navigation

PRESENTATION owns full hierarchy/window/selection/sort/anchor policy; the page
never infers it from displayed paths, adjacency or retained rows. Render only
server-returned windows (at most 256 rows plus spacers), with exact row-height
geometry, full layout-safe accessible labels and stale-owner refusal before payload
adoption. Dispose controllers before removing roots so listeners/queued work retire.
Plan's and Inventory's rows, header row and empty text come from the shared data
table (`data_table.js`); disposing it releases the header cells and any column
drag, and a reused page rebuilds the header on its next render. Column widths
refit through the table controller's one `ResizeObserver`, and the empty text
sits inside the body between its spacers; the page can replace that text
later.

A page that asks the data table for input interruption gets document listeners
that live from creation to dispose and act only while the table is shown, so a
hidden peer page is never interrupted. Any pointer, wheel, touch, input,
context menu or key except the table's own Up/Down travel retires pending
keyboard travel, then reaches the page; Plan and Inventory use this. A button,
an input or an element marked `data-row-control` inside a row owns its clicks,
which neither move nor activate the row; the focus a control takes does make its
row the active row, with no highlight, action or scroll, and the next Up or
Down moves on from that row. A button or marked element also keeps
its own Enter and Space; an input keeps Space, which the table consumes only
while interaction is blocked. Plain Space on the list itself acts as a click on
the active row's first enabled, shown checkbox, after the same reveal as the row
keys, so on a highlighted row it selects the highlighted set; it is consumed
whenever a row is active, and a rendered active row with no such checkbox gets
no reveal, highlight or read from it, while a detached row pages in and acts
only if its checkbox is then toggleable. Shift+Space keeps the browser's scroll. Every other key on a control reaches the table
as if pressed on it, so arrows, Home, End, Escape and the Menu key work there
and Enter on a row checkbox activates the active row. On Plan, Enter on a row
with a move pill opens the pill's destination, a keyboard path only; a click
on the row does not. A right-click on a control
still makes its row active and opens that row's menu. A page can repaint the
shown window with newer cell data, the same offset, total and rows, without
cancelling a pending read or moving the active row; any other window comes
through a request. A scroll position the page sets to follow a moving item is passive and
never counts as the user's scroll; a scroll that reveals the row keyboard travel
reached does. A key marks the user's scroll only when the browser may scroll for
it, so a key the table handles leaves a later page scroll passive, as does a row
click on the focused list. Up and Down, plain or Shift, name the absolute row
beside one origin: the row a pending keyboard run is heading for, else the
active row, kept while it is scrolled out of view or out of the window, else
the first fully visible row. Home and End name the first and last rows. Ordinary travel moves locally among loaded
rows. Beyond the window, read the destination and move only when it paints.
Shift+Up and Shift+Down extend the staged range. Shift+Home and Shift+End
move locally like Home and End.
ArrowRight to an expanded row's first child and ArrowLeft to a row's parent
travel the same way, from the active row. ArrowRight on a collapsed row and
ArrowLeft on an expanded one instead ask the page to expand or collapse it, a
view change rather than travel: they send no highlight and do not move the
active row themselves. After a view change, such as a sort, search, filter,
collapse, move reveal or selection, Plan and Inventory read where the active
row's item now is: the active row follows the item to its new place and stays
active. When the view no longer shows the item, no row is active and the next
key starts from the first fully visible row. Space, Enter, ArrowRight/Left and
the context-menu key act only on the active item's own row; with no such row
they act on no row and pass to the browser, so Space scrolls the list.

Tree root is one Tab stop using aria-activedescendant. Tab from the root reaches
only the active row's in-row controls, and Shift+Tab from them returns to the
root; other rows' controls stay out of the tab order. The table owns the
tabindex of every button, input and `data-row-control` element in a row,
overwriting any the page sets. Arrows, Home and End on a
control return focus to the root before the travel, and a scroll that follows
focus is never the user's scroll. Server position/parent/
child metadata supports arrow/Home/End/Enter navigation across windows. Expansion
state/disclosure exists only for a retained immediate child. Disclosures focus and
request one expand/collapse without activation; labels activate. A manual
scroll is any scroll the table did not write during the user's gesture: from a
wheel, touch, pointer press or a scrolling key the table leaves to the browser
until at least three frames and 100 ms pass with no such scroll and nothing
held: a press until its release or a window blur, a touch until touchend. Focus
ends a key's part of the gesture, and all of it during a held press. During a
wheel, touch or released press, a scroll that a focus change causes counts as
the user's, so pages move focus within the list with preventScroll. Pages
scroll the list only through the table. The active row is an item, not a
place: only the user's input in the list (focus, a click, a control's focus),
keyboard travel and a view change move it. No scroll, the
user's included, nor a resize, Follow or window publication does: the active
row stays marked while its row is rendered, in view or not, and detached while
that row is outside the rendered window, where no row is active in ARIA and Tab
skips the rows; it is marked again when its row returns. A fresh list marks no
row active until focus or input; a remembered host mark alone cannot highlight a row. Focus marks the first fully visible row. A list with no active row gets one
only from focus or a key, never from a scroll; a list rendered or rebuilt while
it holds focus marks no row until the next key, click or focus. Focus never
scrolls the list.
Keyboard/external targets reveal the whole row below the header.
After a manual scroll, Up and Down continue from the active row; keyboard
reveal scrolls the highlight back into view, while focusing the list
does not scroll it. Enter, ArrowRight/Left
and the context-menu key on an active row wholly out of view first reveal it,
paging it in when it is outside the rendered window, then act on it once; the
menu opens after the reveal's scroll, anchored to the row. When scroll paging
removes the row of a focused row control, focus returns to the list.
At fractional display scales, a reveal rounded to a device pixel, or a scroll
extent that ends short of the last row, leaves that row active, as any scroll
does, and its controls reachable by Tab.
If repaint disables a focused Plan row control, Plan's select-all checkbox or
either review's focused sort button, focus returns to the list without
scrolling. When a pending request re-enables that checkbox or row control,
focus goes back to it, as Inventory does for its selection checkboxes, unless
the user interacted with the page or moved focus meanwhile. A row control also
needs its row to be the active row still.
Focus on a header
control never scrolls the list vertically.

Scroll/resizes coalesce; compatible overlapping replies may adopt while preserving
scrollTop, then reconcile remaining coverage. Keyboard/external requests retain
exact intent. Failed/blocked reads settle without idle retry loops; later scrolling,
hidden return or changed viewport can retry. An unchanged narrower page waits for
new geometry instead of alternating edges. Settings/hidden render defers geometry;
return can retry the same offset. No implicit minimum page width.

#### Sorting, search and filters

Headers Name/Size/Modified cycle ascending, descending, canonical; switching header
starts ascending. Buttons fill padded header cells with active chevron right.
On Plan and Inventory each sort button states its column and direction in its
own accessible name and pressed state ("Size, sorted descending"), and the
header has no table roles or `aria-sort`.
Raw numeric size/mtime keys and complete siblings are server-owned; ties/unavailable
handling, revisions and index/anchor rebuilding stay in PRESENTATION. Sorting never
changes hierarchy, IDs, selection, collapse, execution scope/order or durable settings.
Ordinary sort/reset starts at zero. No status/progress/global-flat sorting in M1.

Plan and Inventory build the toolbar from `review_toolbar.js`: a Filters group
labelled "Filters", search, and the floating Go and Autoscroll controls.
Search is narrower/right-aligned with inset submit/Clear; Clear restores focus and
clears immediately. Typing uses a fixed 150 ms trailing debounce; Enter and submit
share a 150 ms repeat guard. Search remains editable during a view read:
keep newest query behind the current request, including across retained task navigation.
Typed text survives background renders and review replacements in the same task.
Switching Sync/Integrity before the debounce expires preserves the draft on
its originating page. While an Integrity start awaits admission, users can
continue typing. Only the latest query is submitted after the start settles
and the current review revision is known.
Unsent text goes to the replacing review, and text typed before search became
unavailable is sent once it is available again. Another task resets it. Once search
is available and nothing is waiting, read or queued, the field shows the server's
query, including one a conflict restored.
Search/filter do not mutate selection; stale success/failure cannot replace current view.

Each toolbar control is unavailable while its request would be refused, or, for
Inventory filters, while an Inventory action is pending or accepted: a start is bound
to the reviewed view. Plan's control requests hold the review request and Inventory's
actions do not, so Inventory Go, Autoscroll and search stay usable during them. A view
read keeps search editable but holds filters. Every control waits while the page
closes (Plan's close holds the review request), except turning Autoscroll off.
Go and turning Autoscroll on also wait while the
page loads, as do Inventory search and filters; Plan's do not. Linked Verify
keeps Plan filters fixed.

Both panes use one ordinary Filters button with Filter/chevron and caption
Filters · matching/total, or Filters until accepted counts. Counter uses All's
population: search changes numerator, scrolling/folding do not. Inventory All
excludes acknowledged rows but denominator includes them. All clears categories;
every Plan category stays independent with counts including zero.
Trigger stays neutral with Regular icons at All, and accent with Filled icons
for active categories.

Checkbox-menu items/counts stay stable/focused during updates; pending refuses
gestures without adding a query queue. Scrollable popup clamps to work panel and
viewport, opens above if room is better; label/count have a dedicated gap and
right-aligned count. Up/Down/Home/End navigate, Enter/Space toggle, Escape returns
trigger focus even pending. Pending trigger is focusable aria-disabled but cannot
open. Outside interaction/focus loss/blur/hidden, a scroll that moves the trigger or
owner replacement closes and removes listeners; internal scrolling works, reuse restores.
A resize places it again and keeps its focus, and a list that scrolls beside it, as
Follow does, leaves it open. The rail's two menus share this (`createPopupMenu`).

#### Sorting and automatic Follow

Follow is eligible only in canonical order without search/filter, initially on for
new eligible execution/ordinary integrity. It follows active or last-settled
nominal subject/visible collapsed ancestor; linked Verify ends navigation at terminal
and opens Inventory on release. It never changes selection or keyboard focus.
It turns off, even while pending, when a manual scroll or keyboard travel takes
its target out of view, when the user turns it off, or when sort/search/filter
changes; only turning it on resumes. A row key's reveal of the active row
counts as keyboard travel here. Travel that keeps the target in view leaves it on;
a gesture whose first scroll keeps it but a later one leaves it turns it off,
as does a target that advances out of view while the user scrolls. A Follow
update during a gesture, foreground read or view change is skipped. Ending
the gesture does not trigger a jump. Each opportunity uses the latest target.
Pause and terminal updates each offer a last attempt under the same rules.
An obsolete or failed automatic jump is dropped. Go and move jumps write at once and leave
the rest of the gesture the user's. Programmatic
scroll, pause and task navigation do not silently change the choice. Repeated loaded-target progress does not reposition;
explicit Go does.

Go/Follow/move jumps use four leading rows, max(0, target index − 4), applied after
rows/spacers mount and clamped at the end. Use target identity captured at click,
not the next item. Retain last target between files; Gap, pane/phase/session change
or terminal retirement invalidates stale intent. Excluded target/ancestors gets
guidance, never fabricated row. Go changes neither filters/sort nor Follow choice.

Float Go to current operation/item and the Autoscroll toggle at lower-right 32 px
insets: square icon-only targets, accessible names/tooltips, navigation-location-target
and location-arrow. Go is ordinary neutral. Autoscroll is a pressed-state toggle
named Autoscroll: primary accent with Filled artwork while off, with the tooltip
Turn on autoscroll, and ordinary neutral while on, with Turn off autoscroll.
Each has an opaque neutral
wrapper in every interaction state, without blur/Acrylic. Rows remain scrollable
clear. Both show whenever there is a current target; no active target means no
jump. Outside the eligible view the toggle stays, disabled, and its tooltip names
the view it needs. Turning it on is fenced like Go; turning it off never is. When
turning it off during a pending request disables it, the tree root holds focus
until it is usable again, as for other review controls.

Inventory Follow leaves highlights, checkboxes, Details and Refresh selected alone.
Off-window active identity stays retained while ARIA detaches; render restores it.
Focus never reveals it or overrides Follow. Explicit navigation resumes there;
real disappearance, including collapsing its parent, clears active/action target.

### Plan columns, scope and operation labels

Plan columns are Select, Name, Action, Checksum (—), Size, Modified, Notes;
Checksum/Modified default widths match. Synthetic root is omitted. The header
tri-state selects the complete matching selectable population, not just loaded/
expanded rows; folders use server-defined descendants. Dependency/safety closure
remains workflow-owned. View changes alone never change execution selection.

Plan ready is neutral for every built unexecuted Plan, not execution eligibility.
Execute still needs nonempty executable selection and preflight. Strictly empty and
filtered-empty views differ. Notes omit dependency counts/Risk:none but show actual
risks. Size/time/notes use shared tertiary foreground. Binary labels have two fixed
decimals from 1 KiB upward, exact integer bytes below; Modified uses local display
without changing raw sort facts. Plan remains hash-free; any execution-owned evidence
comes only from atomic ledger classification, separately labeled from current state.

Friendly labels are No change, Create folder, Rename, Move + update, Move to trash
and Delete. Recase/pure same-parent move display/filter as Rename; cross-parent
Move and Move + update remain distinct. Details/diagnostics retain actual kind.

| Input | Display policy |
| --- | --- |
| Operation reason `source_only`, `metadata_match`, `identity_rename`, `required_directory` | Hide only when risk is `none` and there is no blocker or selection exclusion; action/hierarchy already conveys the low-risk explanation. |
| Those same reasons on risky/blocked/excluded rows | Show the friendly explanation. |
| `metadata_changed`, `identity_rename_changed`, `target_only`, `directory_cleanup` | Show changed-file, removal or cleanup context. |
| Case, Unicode, type, policy and destination conflicts; unsupported and blocked reasons | Show friendly explanation. |
| Selection exclusions, including incomplete scan and deselection | Show; never apply the operation-reason hiding list to them. |
| Move peer / prior-location rows | Keep paired-move / previous-location context; expandable old contents attach at their deepest surviving scanned target ancestor. |
| Non-neutral risk, free-form notices, partial/overflow totals | Show unchanged. |
| Any unrecognized or future reason/notice | Show verbatim as inert text; hiding never follows a broad pattern. |

Known reason translation is display-only; unknown reasons remain inert and visible.
Operation/ordinary-integrity overlays replace only one complete current generation;
stale or missing facts never become fabricated planned paths/results.

#### Move and prior-location context

Prior groups start collapsed. One count/destination badge in Name is distinct from
disclosure; 4 px corners/padding align with action badges, slight leading bleed aligns
text. Light uses light-purple/dark text, Dark dark-purple/light text; hover/press
reduce only fill to 90%/80%, with focus ring and forced-color Highlight pair.
Disclosure shares Inventory's chevrons without double rotation.

Destination is the target parent, even for directory move. Compact basename with
ellipsis prefix is bounded to 255 UTF-16 units and shared by tooltip/accessibility;
full destination is in Details. Activation reveals canonical destination, expands
ancestors and clears only obstructing filters/search; target-root destination uses
first canonical moved item. Badge/prior contents never enter execution totals/selection.

Canonical Move appends moved from another folder; Move + update says previous
location available in details, including same-folder updates. Rename shows renamed
from [previous name], has no prior group, elides annotation with prior-name tooltip.
Annotation gap is 4 px and at most half Name width so filename remains readable.
Projection supplies classification/labels; browser does not derive membership.
Changed destination window keeps coherent review and offers Reload view; a
coherent conflict aligns loaded viewport before asking another click. Old owners stay silent.

#### Highlighting, Details and confirmation

In forced colors, review rows keep the system canvas behind content. A leading
stripe marks each highlighted row. A thin line along the bottom stays visible
when horizontal scrolling hides the stripe. A solid inset outline marks the active row
and takes precedence over the dashed hover outline. Flat action tables use
the same hover and keyboard focus outlines. Locations marks its selected row
with the same stripe and line.

Highlight is independent of checkbox membership. A plain click or travel
highlights one row locally. Escape clears the highlight. Ctrl-click toggles,
Shift extends and Ctrl+Shift adds a range in the host's visible order.
Shift starts a new range at the active row. Ctrl adds to a local
highlight or starts with the clicked row if none was highlighted. Hold only the confirmed range
revision. Plain travel abandons it on landing, even when a later window still carries
its marks. A checkbox inside a confirmed set applies direct contributions
for multiple rows. A single folder or one outside the set stays recursive.
Search and filter clear the highlight. Preserve identity through scroll,
sort and disclosure. Space uses the painted row. If the scope changes
before the key takes effect, ask for a new choice.

Details follow the local row. Coalesce repeated arrows into one final read
per applicable source. Range gestures use revisioned endpoints and bounded
windows. A refused or missing response offers retry without replay.

Display labels/notices are bounded to 300 UTF-16 units; the highlighted node gets
one complete detail read, never fan-out. Original-case paths/digests remain copyable.
Join supplied origin to reviewed root only for display; prior/move and execution
backup/mutation/prior/published/trash fields use target root, global trash already
absolute. No filesystem probe or diagnostic-text parsing. View/session/action/Close
fences retire old details before replies; returning to Plan reads highlight anew.
Planned-detail loading/failure stays visible alongside execution-detail status.

Destructive workflow count opens the shared smoke dialog, explains replacement/
removal and selected count, with Cancel and Confirm and execute. Paragraph gap is
16 px, action gap 24 px; no persistent consent. Non-destructive selection submits
immediately. showModal, existing material/motion, app/popup inertness and scroll lock
remain through exit; restore prior overflow/value/priority. Dialog can scroll short
viewports. Cancel initially focused; Tab contained, Escape cancels; restore invoker
only if available. Backdrop pointer/wheel/key gestures do not reach background.

Confirm is single-shot/start admission immediately; Cancel before submission keeps
review editable. Delayed admission offers Check and fences selection/Close. A
tests-only exit-animation barrier proves background blocking, not product latency;
zero-motion may close in one frame. Preview uses the same dialog with no effects,
not a second production command. Plan Again eligibility follows dispatch blockers;
an unsubmitted click never displays a completed-request message.
A `live` confirmation, Stop all's and Close finished tasks', can restate its count, notes,
dismiss label and readiness while open (`update`), and can show an element of its owner's
before the count (`content`). Its confirm stays disabled until it is
ready, its count is a `role="status"`, and unchanged text is not written again. A
confirm that is withdrawn passes its focus to the dismiss button.

A pointer confirms only with a press that began while the confirm was ready, and not
with the second click of a double-click. A key held down is one press, here and on the
rail header's controls and menus. One confirmation shows at a time: one asked for while another is
open or closing, such as a replacement's while Stop all's is, waits until that has
closed. Those that wait open in the order they were asked for. Waiting sends nothing, and
it ends unshown if its task goes or, for a replacement's, if the user has moved to another
page when its turn comes. The page behind is saved once, by the dialog that shows, and
restored as it closes.

### Shell layout and Settings

Viewport bounds shell; tasks scroll independently between the rail header and the
full-width bottom History and Settings buttons; work area scrolls separately. Landmarks are
labeled, not gratuitous tab stops. Empty navigation/work explain no task selected.
After first authoritative enumeration create one blank task only if the list
is empty and no mutation or creation overtook it, once per document. Last Close then leaves empty work with
ordinary New Task button sharing the top Create's pending/recovery state. A
refused create or Plan again that needed a new slot shows the text of its fixed
refusal: with 127 in use `task_slot_reserved`, "The last of 128 task slots is kept
for replacing a task. Close a finished task, then try again."; with all 128 in use
`task_capacity`, "All 128 task slots are in use, including the one kept for
replacing a task. Close two finished tasks, then try again.", because the slot freed
first is the one kept for a replacement; a refused replacement says "Close a finished
task" there. Other refusals keep
their existing text. The text lasts only while the rail is full, as far as the page can
observe: a completed close, a task dropped by refresh, a definite failure of a
create or Plan again for another reason, or a successful create or Plan again
returns each place to its ordinary text, and a refusal that arrives after a
slot freed shows the ordinary retry text. An unconfirmed close or start leaves
it as is.

Rail is a transparent Mica seam, without border/shadow. Resting unselected cards
transparent; hover/current share neutral overlay, press weakens it. Live current
cards keep 3 px × 2 rem (32 px default) accent marker; History and Settings
markers are 1 rem. Task text leading inset 20 px, History and Settings 16 px.
Sibling select/dismiss buttons never nest; dismiss transparent at rest, task-card interaction fills, contextual Close/
Retry accessible name. Forced-color enabled current cards use Highlight/HighlightText
and opposing marker; disabled GrayText; focus stays visible. Current selection is
explicit aria-current/selected, not inferred from running state.

Cards show current status digest, or a [finding that still stands](#findings-that-stand), rather than visible Task N, brief status detail, source/target paths or -, and progress; internal ID is unchanged.
Restored cards show their [saved folder labels](BRIDGE.md#implemented-command-map)
before selection, without opening Setup or probing drives. Sync uses
Source and Target, comparisons use A and B, and Inventory and Storage
show only Folder. A loaded Setup supplies the full display text.
Labels reserve 3.5 em tracks with 2 px gaps, detail/path/progress end 18 px inside
the right edge below close, with equal progress spacing. Subject-only activity never
invents a source→target pair. Ready Plan progress is inert, planning indeterminate,
execution uses authoritative progress, never selected rows. A Plan review is first
read only for the selected task, including at adoption or enumeration; only the
visible page refreshes. Plan counts and the capacity-specific failure
headline belong on that page. The rail uses a general failure headline. A missing review never states an outcome or counts:
an unselected built Plan not yet read reads Plan ready, "Select the task to review
the plan.", and the selected one "Loading the plan…". An unselected card whose
first Plan read failed reads "Plan unavailable. Select to retry."
when selecting the task reads its Plan. A task left on its separate Integrity
page says "Plan unavailable. Retry in Sync." even while selected.
The Inventory equivalent says "Can’t load Inventory. Select to retry."
only when selection reads Inventory. A failed first read heads its card Error.
Selecting the task also reads Setup again. A successful current read clears only
the Setup read error, even if a start already holds the form, and a failed one
never replaces another error.
A card names no control of the task's page for a failed, changed or refused Inventory
read: the current card reads "Inventory unavailable." or "Inventory changed.", and
a refused scan's "Scan refused. Check the drive." A held card names Resume all only when that can
release its own task.
A failed reload of a read review changes neither card: the review keeps "View
response unavailable. Select Reload view to retry." on its page, retried when the
task is selected again or Reload view is used, never by a task refresh. Stable card elements
stay attached during same-order repaint so trusted press/release survives.
Keep the rail's 18 rem cap, 14 px headlines and one-line paths. Use
short status text such as "Plan again for a fresh review." Keep the full
explanation in the tooltip and the task's accessible description. Allow
headlines, combined warnings and long progress details to wrap.

The rail header has no title. One row holds Filter at the left and
the **Actions** chevron immediately before New task at the right.
The clear chevron button keeps Actions as its name and tooltip.
Both menus open under the row. Filter aligns to its left edge and
Actions to its right. Disabled labels and their explanations dim
together here and in the list's context menu.

The filter is the shared `createFilterMenu` in its compact form: the filter icon and
the count, 127, or 25/127 while a group is chosen. Its name and tooltip say "Filter, 127
tasks" or "Filter, 25 of 127 tasks shown". It is
hidden while the rail is empty. All, or any set of the five groups, can be chosen,
an empty group included, and each item counts every task, hidden ones included.
`taskGroup` in `task_status.js` puts each task in exactly one group:

| Group | Tasks |
| --- | --- |
| Needs attention | Ended any other way than Finished; an unknown outcome, lost updates, a failed first read, or a Close that was refused, failed or must be retried |
| Ready for review | A Plan ready to review or execute, read or not |
| Active | A folder check, a start, a wait, a hold, a run and its end |
| Finished | A green card, or the gray card of a run the user canceled with nothing found by then |
| Not started | Setup with nothing started |

The group follows the card's title color: both read `cardTone`. What only the page
knows can move a task into Needs attention, whatever its color. A forced stop ends
failed or refused, so it is red and needs attention.

A cancel is the user's own act and no finding of its own: a canceled run keeps what
happened in it by then. Canceled before it started, or part way with nothing found, it
is gray. A mismatch or a failure keeps it red. A checked file found modified or missing,
or a degraded recording or audit, makes it yellow. A check whose integrity is only
incomplete stays gray, for its result cannot tell a file it could not read from the one
the cancel stopped at; the host keeps that task out of a bulk close. This is about the
card and its group, not about Retry, which asks whether the last attempt did what was
asked.

<a id="findings-that-stand"></a>
A finding stays on the card until a later run answers it (`railDigest`). When a later
Refresh, Baseline, Verify or Rebaseline of the task completed or was canceled with
nothing to report, the card keeps the earlier run's title and tone. Its line gives that
run's short warnings, if any, then "A later inventory scan completed." or "… was
canceled."

- An execution that failed, was partial or refused, was left incomplete by its own
  verification, or lost its recording or audit stands for good: only a new run answers
  it. A mismatch stands until the host says that a later Verify cleared it, which it never
  does for a run that also lost its recording or audit
  (`mismatch_cleared`, [rule](INTERFACES.md#closing-several-tasks)). The card
  takes that answer from the release reply or a released task list row, even
  on the Integrity page. A Plan read can arrive late and never changes the
  answer. A check that finds a new mismatch takes it back at once.
- A standalone check's finding stands while the host says that any file still needs
  an answer (`check_unanswered`, same rule). A clean check of other files answers
  none, and answers from separate checks add up. Acknowledge and Restore also say
  what is left. The current check still shows its own result until another session
  follows it. A degraded History audit stands until the next check that completes and
  takes files. A check that left both keeps its card until each has its answer; with
  only the audit left, a completed check's card names only that.
- The answers come with a session's release, so between its end and its release the card
  still shows an earlier finding. A file left unanswered adds no finding of its own: a
  check canceled part way stays gray and Finished when its result names no problem, even
  if it had found a file missing or changed.
- An Inventory scan that completed but left something unread (`scan_unread`, same rule) makes the
  card yellow, Inventory scan incomplete, "Some items couldn’t be scanned."
  The host says so as the scan's session is released, so until then the card keeps what
  the scan before it left: Inventory scan completed for a first scan, and Inventory scan
  incomplete for one that has now read everything. It describes the task, not one
  session: it stands behind any other finding, across later checks and canceled scans,
  until the host says that a scan read the whole location. The card names no Refresh, for
  one does not always help: the root of a system drive never reads whole.
- A later session with a red finding of its own words the card itself. One with a
  yellow finding does too, unless an earlier red one stands: the card keeps that one,
  and its line ends in the later session's own words, such as "A later inventory scan
  completed · History recording degraded." or "A later verification was incomplete."
- Of several that stand, a red one shows before a yellow one, and the execution's
  before a check's. Lost updates, a failed read and a Close that was refused, failed
  or is unknown show as on any card.

Only the card, its group and what names the task by its card read this. The task's
pages word their own session, so Integrity reads Inventory scan completed while the
card reads Execution failed. The findings are kept for as long as the page.

An unknown outcome is that of a start, Execute, Close, Acknowledge or Restore whose
reply can no longer be recovered, also where Close stays open. Two are none: a Plan
selection change, which touches only the review, and Pause, Resume or Cancel of a
live session, whose task stays Active. No card shows the start of a batch pair, so
the group reads it from the task's render view (`batchState`): the origin and the
child are Active while it is made and need attention when its outcome is unknown.
Pairs not sent yet leave their origin Not started and its Close open, those of a
halted batch included.

The filter hides cards and removes none: Pause all, Resume all, Stop all and Close
finished tasks still reach every task. The current task always shows. A card that leaves the chosen groups hides at
once, unless it holds the focus; then it hides when the focus leaves it. A press in
the rail moves no card before its click lands. A task new to the rail, whatever
created it, returns the filter to All; a refused creation does not. The line under
the row, "101 tasks hidden by the filter.", is not a live region. The choice lasts
as long as the page.

Pause all, Resume all, Stop all and Close finished tasks are the entries of the Actions menu
(`createActionMenu`, built from one array in `rail.js`), each with its Regular icon.
Enter, Space, a click or Down on the trigger opens it at the first entry and Up at the
last; Up and Down wrap, Home and End go to the ends, Escape returns to the trigger and
Tab closes it. An entry that cannot be used keeps its place and its focus, is
`aria-disabled`, and says why under its label and in its name: "Nothing can be paused
now.", with resumed or stopped for the next two, "Nothing to close.", or "Waiting for
Pause all to answer." while that request runs. Pressing it does nothing. Pressing one that can be used closes
the menu, moves the focus to the trigger, then acts. The trigger is never disabled.

Right-click a task or empty list space to open the same menu at the
pointer with New task first. The Menu key or Shift+F10 opens it from
the list. These actions apply to the whole rail. Opening the menu keeps
the selection and page. New task follows the header button's current
name and availability. The header, History and Data and Settings are
outside this context menu.

Pause all and Resume all are enabled from the live snapshots' lifecycle and server capabilities, never
from labels: Pause all when some session has `can_pause` or is waiting to start
(`lifecycle_state` `pending`, not yet run or released after a pause), Resume all
when some session has `can_resume`. The page's own pair batch, which no session
shows, enables Pause all while it has a pair not being created yet and Resume all
while it is halted
([Recent pairs and batches](#recent-pairs-and-batches)). A running scan or
plan that cannot pause, or a session already pausing, enables nothing. An active task
whose first snapshot has not come enables both, for only that says whether it runs or
is paused. So does one whose updates stopped, for the host still acts on it and it may
have paused or resumed unseen, unless its last snapshot was of work that cannot pause.
One bulk request runs at a time, and every
entry waits for it. A delayed reply shows a button under the notice, such as Check Pause
all outcome, for as long as it can be checked; if it leaves with the focus, the focus
goes to the menu's trigger. A
`role="status"` notice under the header shows the request, then its counts with
zero counts omitted (Paused 2, held 3; 1 cannot pause and keeps running. Resumed 2; 1 is
still opening and was not resumed.), Nothing to
pause/resume, or a next step on failure; it stays until the next bulk request. A
batch the click halted or continued is named with them ("Held 1; batch paused.",
"Batch resumed.") and apart from a failure, which concerns only the other tasks.
"Batch paused" leaves the notice when the halt ends, and after a failure the notice
says to use the entry again only while it is enabled.

Stop all is enabled while a task can stop (`stoppableCount` in `task_status.js`): an
active session with `can_stop`, one whose first snapshot has not come, a folder
check not yet sent, or an active session whose updates stopped before a snapshot said
it could not stop. That last task's own Cancel stays withheld, but the host cancels it
with the rest. The click halts the batch, opens the dialog reading "Pausing all
tasks…" and sends Pause all, in one turn, so the page never keeps a choice while it
waits for a reply. Only the dialog's own Stop all cancels anything.

| Pause all | The dialog says | Dismiss | Stop all |
| --- | --- | --- | --- |
| In flight | Pausing all tasks… | Keep paused | Disabled |
| Answered | The count, read again at each render: 3 tasks can be stopped. | Keep paused; Close when no task is paused and no batch halted | Enabled |
| Answered, none left | Nothing is left to stop. | Close | Disabled |
| Late, refused or unconfirmed | What happened, that nothing was stopped, and what to use after closing: Check Pause all outcome while the rail offers it, or Stop all again | Close | Disabled |

Dismissing it at any point, by its button or Escape, sends nothing: what is paused or
held stays so until it is resumed, by Resume all or on its own page, and the batch
stays halted until Resume all; the rest goes on. As after any Pause all, a folder
check goes on and starts its task. The dialog says "Queued pairs stay queued." while a
batch is halted, for Stop all leaves them and Resume all would create them. A pair
being created at the click finishes and can join the count late. While a start is still
unanswered, the dialog says that task is not counted: if it reaches the host after the
cancel, it runs and keeps its own Cancel.

Confirming ends the folder checks not yet sent, as Cancel does, then sends one cancel.
The notice says "Cancel requested for 3 tasks." from the reply, which leaves out a
session that ended first, and adds the folder checks it ended; a refused or lost
cancel names those too ("Stopped 1 folder check. Stop all did not run for other
tasks."). Only a task's own snapshots move its card to Canceling and Canceled, or to
the result it had reached. After an unconfirmed reply Stop all can be used again: it
asks only sessions not already canceling. As the dialog closes the focus returns to
the Actions trigger.

Close finished tasks is enabled while a task could be closed whatever its dialog's boxes
then leave out, so also when only the current task or one that has not started could go;
otherwise it says "Nothing to close." `closeFinishedRule` in `task_status.js` proposes a
task that is Finished or Not started, with its own Close open, nothing of it under way,
no batch pair and its session released. It withholds a run canceled while checking
files, and any task with a file still unanswered, even after a later scan or check.
The rule may only withhold. The host decides again on each task proposed
([Closing several tasks](INTERFACES.md#closing-several-tasks)).

The click opens the dialog and settles which tasks it can close. While it is open that set
only shrinks, so a task that finishes meanwhile is not closed before its result was seen.
Its boxes choose from it, and its count and notes are read again at each render:

| In the dialog | At first | |
| --- | --- | --- |
| Finished (12) | Ticked | The current task is counted too |
| Not started (3) | Not ticked | |
| Keep the current task | Ticked | Shown only while the ticked groups would close the task shown, now or at any time since the dialog opened |
| 11 tasks can be closed. | | "No tasks are chosen to close." when only the boxes leave none, "Nothing to close." when none is left; both disable Close tasks |

Its notes say, where they apply, that tasks of the other groups stay open, how many of
the ticked groups stay open and why (canceled while checking files, files still to check,
queued pairs, or busy, new or changed since it opened), that closing a task that
has not started discards what was entered in it, and that hidden tasks are included.
Cancel has the focus at first. The boxes come before it and Close tasks after it.
The dialog is built when first asked for.

Close tasks reads the proposal once and sends one request, never sent again. No card says
closing meanwhile. The tasks the host closed leave together, then the selection moves
once, to the newest task left, if the current one was among them; Settings and History
stay shown. The focus returns to the Actions trigger.

| The host's answer | The notice | Also |
| --- | --- | --- |
| Closed, some kept | "Closed 5 tasks. 2 were kept open.", or "No task was closed.", then the general rule for keeping one, for the reply gives no reason, and "You can still close it on its own." while a kept task's Close is open | |
| Some failed | Adds "1 could not be closed." | A failed task with a session offers Retry close. The task list is read once |
| Refused before it ran | Close finished tasks did not run. | "Try again in a moment." while it can be used |
| Late | As for Pause all, with Check Close finished tasks outcome | |
| Lost | Close finished tasks could not be confirmed. | The task list is read once; the notice then adds "The list shows the tasks that are still open." If that read fails, the line beside Retry task list says that it may still show closed tasks |

The notice counts accepted pause requests as Paused while those tasks still read
Pausing (a known wording gap). The rail title and detail project pausing,
paused and canceling from the observed lifecycle. While a sync execution or an
integrity session reports item counts, the rail's detail reads counts, time
remaining and rate in that order, with no percent (the rail's own progress bar
shows it) and in a compact form ("3 of 10 · 1min 5s · 1.50 KiB/s": no "items",
"20s", "1min 10s", "2h 30m"). Keep the estimate visible alongside any
live warning. The tooltip gives the full explanation.
`railProgressFacts` in `task_status.js` owns it, beside the cards' `progressFacts`.
A task held before it ran reads Paused, not started, distinct from a paused run
with a continuation; once released it drops the paused label while it waits.
New and released tasks in the local queue read Waiting to start. When
[the snapshot](BRIDGE.md#authoritative-task-snapshots) reports a volume wait,
the rail reads Waiting for volume and explains that another NamiSync process
is using it. Both waits keep the bar idle and allow cancellation. Work starts
automatically when the volume is free unless the user has put it on hold.
A task whose terminal state event arrives before its session record reads
finishing, with controls withdrawn and the bar idle. The result appears
once the record arrives.

Settings has Setup defaults, [Database](#locations-and-database),
Completion notifications, Appearance and About cards. Explicit Save
defaults patches only changed supported options; excludes Add/Remove preserve exact
pattern spelling and ADS stays unavailable. The Settings command owner
keeps the saved baseline independent of edits. Add and Remove remain
unsaved changes across reopening, even after a clean read. Reads update
untouched fields. Reads and saves serialize and disable editing. Footer
advisory left, Save right with reserved row height. Delayed save stays pending;
unconfirmed save offers Read current defaults before another explicit write, never
replay or claimed settlement. Existing drafts/frozen Plan-again choices remain
unchanged. Read current defaults retries that card alone.

Completion notifications start off. Switching on reveals checkboxes for
Sync execution, Baseline, Verify and Rebaseline (initially selected), and
Plan, Inventory scan, Compare and Storage scan. Each change saves immediately.
Turning off keeps the selection. If reading the selection fails, the card
shows defaults for explicit repair and keeps turning off available. Refresh
checks current state after an uncertain change.

An independent **When Sync starts verification** checkbox starts clear.
It announces the transition into automatic verification. **Sync execution**
still covers the final result. When both events fall in one two-second
group, the final result replaces that run's transition. Mixed groups
count starts separately from finishes.

Only selected background events enter each two-second group. Banners
name a single run type or give a run count. One run shows its Setup folders
below the title, with an arrow from source to target or a two-way arrow for
Compare. Long paths keep both ends. Grouped results omit paths. Banners flag checksum
mismatches and can count overlapping problems, including cancellation and
incomplete results. Returning, changing the selection, opting out or closing
dismisses pending groups. The [taskbar](#taskbar) works independently.

Theme uses the appearance contract above. The About version and nickname
stay plain text on hover and press. Seven clicks at most one second apart
briefly rain decorative emoji over the window. Clicks pass through to
the underlying controls. Skip the effect when the user prefers reduced motion.

About's License and Open source acknowledgements use no resting underline.
They share neutral hover and press states, unchanged accent text and
keyboard focus/system link colors. Each opens a read-only
native modal with shared material/motion, selectable scrolling text and fixed Close.
GPL bytes remain LF-pinned and exact; notices cover current packaged dependencies
and derived assets. URLs are inert; no remote load/navigation. Close/Escape restore
available invoker and background inertness through exit. Task navigation/drafts/
activity survive Settings; background updates never navigate away. An unraced
successful New task opens its task if the user has not moved elsewhere.
Clicking a task returns to it. When a confirmed creation needs a fresh
list and that read fails, the rail reports that the task was created but
its current membership is unknown. Retry task list rereads membership
only. It never repeats Create, Plan again or a stopped pair.

### Navigation

The rail's "History and Data" button above Settings opens History. Its
Database Settings icon and current marker serve all three pages. The title strip uses
the task function selector described below, named "History and Data" here.
History, Locations and Database are always available in that order (M2-G1).
Each page sits on a card. Runs and Locations share the review tables'
column separators. Drag or use Left and Right to trade space with Folders
or Location down to each minimum. Those paths also absorb window changes.
The table scrolls horizontally when its tracks no longer fit. Items,
Presets and Recent pairs have no resize handles.

The title strip shares the shell grid. Its title and optional development
badge sit above the rail. The active selector starts at the work cards'
left edge. Editable Setup uses its own "Task type" selector to switch
between Sync, Integrity and [Browse](#browse-setup) drafts. The same locks that prevent editing
the form prevent switching modes. History, Locations and Database have
their own selector. Settings and an empty work area hide all selectors.

On a task review page (the Plan or Integrity review) the strip's selector
switches the task's function. Like the others it uses `view_selector.js`.
It is a radiogroup named "Task function" always holding Sync then
Integrity, from `taskFunctionOptions` in `review_commands.js`: each option's availability,
current state and reason. The current option is the function the task shows,
`shownFunction(task)` in `task_record.js`, which also picks the page: Integrity
for an inventory task, and for a Sync task asking for it whose run is linked
(the linked-verify view on the Plan page) or whose execution exists; otherwise
Sync. The current option is always available. Choosing an available option
goes through the pane switch (`switchTaskPane`), which changes the task's
requested pane through `go()`; choosing the pane the task already asks for,
as the current option usually is, changes nothing. It is styled as a
SelectorBar: text items on a clear background, the
current one marked by a short accent underline (Highlight in forced colors),
32 px targets on the title's baseline inside the strip; unavailable items use
the disabled text color.

One Tab stop sits on the current option. Left/Up and Right/Down move focus to
the previous or next option, wrapping, over every option including unavailable
ones, and arriving on an available option activates it as a click does. An
unavailable option is `aria-disabled` and does not activate on arrows, Enter,
Space or click. Its reason shows in a visible tooltip that describes it through
`aria-describedby` while the pointer is on it, or while it has focus and the
pointer is not on another unavailable option; one reason shows at a time, and
Escape anywhere in the page hides it until the pointer or focus moves to an
option again. The reasons: Sync for an inventory-only task; Integrity before a
Plan runs, while it runs, and after it stops until linked Verify or original
release. The selector is one element whichever review page shows, so focus on
it survives the page swap.

`navigation.js` alone holds the location: the page shown (a task's, its Edit setup draft, Settings,
History, Locations or Database), the selected task, which the other pages keep, and History's
selected run (its run token, or none for the run list), which the other pages
keep. Every move, including the fallback when the selected task is dropped,
goes through its `go()`: the task left stops its automatic review and reads,
and the navigation token renews, so a reply for the page left is not applied.
Opening a run and going back to the run list are moves within History. The
automatic fallback after a list change or Close renews that token and leaves
a pending New task free to open its Setup. Switching the review's pane or clicking
the current task is a user move, so a task being created then does not open.
History's reads hold its own read token
and History being shown rather than the navigation token, so that fallback, which
leaves History in place, does not strand them. A static check
(`test_frontend_static.py`) keeps the location and token there.
Task pages, Settings and History move among each other from the rail: a task
card opens its task, and the Settings button does nothing while its own page
shows, nor the entrance while History does. From Locations or Database the entrance opens
History. [Previous run](#starting-a-task-again) on a task's page opens History on that run.

After a pane change, Settings visit or task switch, reopen only the visible
review. Retain unsent searches and the user's place when still meaningful.
Send an unsent edit after the view is confirmed. Never resend a submitted
search. Reuse a window only under the [freshness rules](PRESENTATION.md#desktop-projection-lifetimes).
Read details again. Hold actions that depend on the old scope until the
view is confirmed. The review record holds its last visible
viewport (`scrollTop`). The shared table (`data_table.js`, `createTree`'s
`viewportRecord`) writes it on each scroll and when the page is disposed,
except while the viewport is hidden, so a page left from behind its peer keeps
its last shown position. When Plan or Inventory builds its table again for the
same record, `restoreViewport` shows that position while the view still has a
row there (the position, not necessarily the same row); otherwise it reveals
the highlight, else shows the top. A position outside the retained window
reads the window there through the table's ordinary window request. A reopened
Plan keeps its active row, as Inventory does, even when that row lies outside
that window, so keys continue from it. A reread of the same plan, or of the
same location's inventory across its Verify and Refresh selected runs (a run's
end, Reload view, recovery) builds a new review that keeps the active
row and the position, as reopening does: `carriedPresentation` (`review_commands.js`)
carries both from the review it replaces, and the reread's window anchors the
active node, so a node the new view hides marks no row and keys start from the
first fully visible row. A new review, Plan again's included, opens as before.

### Browse Setup

Browse shows two stacked cards on editable Setup. Compare folders has A and B
path fields with the Setup pickers and clear buttons. Record in Inventory
(off by default) and Compare sit together at the right, Compare last.
Storage has a path and Scan on one line. The shared Sort drives combobox
and selection hint sit at the left above the [volume overview](INTERFACES.md#volume-overview).
The icon-only Refresh volumes button sits at the right. Two cards need
at least 25 rem each and a gap. Below that, use one column.
Each draft retains its paths across mode switches. The task card shows
A and B for comparisons and the submitted folder or drive for Storage.
Picker results are text only
and apply to the unchanged draft on the same visit. No entry populates
recents. Compare requires both paths. Scan requires a path. Selecting a
drive card starts a [Storage scan](#storage-review) of that drive. The
cards share one Tab stop and support Up, Down, Home, End and Enter.
Unavailable media have no active button. A network location gets an
explanation that Storage needs a local folder or drive.
Record in Inventory applies to the next Compare and stays with its draft.
If recording is on and a folder contains a NamiSync database, suggest
choosing another folder or turning off Record in Inventory.
If a folder is unavailable or changed, ask the user to check both folders.
Clear these notices when the user edits the comparison. Keep the previous
result on a refused Rescan and the saved Setup on a refused restart.
Comparison Rescan repeats the submitted paths and switch, independent of
pending edits on Browse home. Storage Rescan starts at the focused folder.
Starting either scan keeps the other card's draft. Back to comparison or
Back to storage returns to the task without submitting those edits.
While Cancel is pending or task updates have stopped, allow edits and
Back. Disable new scan requests, including drive shortcuts. Return to
the scan to check cancellation or use Retry updates on the task.
Once cancellation is confirmed, a replacement waits for release.

On restart show **Saved comparison** or **Saved storage setup** in the
rail. Return to Browse with only the submitted card filled in. Restore
the comparison's recording switch and show its current state in the
instructions. Keep Compare and Scan explicit.
There is no Back action until a new scan starts. Leave old results,
navigation, selections and checksum adoption confirmations behind.
A replaced task kept for audit or cleanup cannot start another scan.

- Cards wrap to fit the available width. Place the drive icon on the left,
  letter and label on the first line, then known type, connection and
  filesystem on the left and binary space figures on the right. Below
  them show used space as a meter in the progress bar style. Use the
  warning color from 90% used. A moving bar means the read is pending.
  Sort by letter by default. The dropdown also offers volume name, free
  bytes and percentage free. Each has both directions. Keep each
  selected label on one line in the 11.5 rem combobox.
- Opening the page or choosing Refresh reads a new list. Only the visible
  Browse view polls for unfinished drives, including those marked Not
  responding. Switching drafts, leaving Browse or refreshing retires the
  previous reply. Keep the focused card and its actions during polling.
- Show Unknown for unavailable space or if a ready drive has no device
  details. Omit individual missing fields. Missing sort values
  come last in either direction. Error 21 means No disc for removable and
  optical drives and Not ready for fixed drives.

### Comparison review

Compare uses fresh metadata snapshots of the two folders. Swap exchanges A and B
before scanning. Send to Sync prefills a new editable Sync draft with A
as source and B as target. Leave Browse open. Transfer only paths, never
admission or a reviewed choice. No action starts Sync.

- Match by relative path in one merged tree. Reuse Plan's table, column
  resizing, filters, sorting, Details and context menus where applicable.
  Start with Name, Status, A size, B size, A modified and B modified.
  Keep Send to Sync visible. Omit execution selection and checkboxes.
  Retry preserves a search typed, submitted or cleared while the view
  reopens. A fresh visit shows the last accepted query.
- Give Status the weight of Plan's Action column. Keep Same neutral,
  Only in A and Only in B blue, and Unreadable red. Use yellow for
  case or metadata differences, Type mismatch (file versus folder)
  and nonzero difference counts on otherwise matching folders. Keep text for
  each status and use Plan's subdued gray for sizes and timestamps.
  Report case and metadata drift together. Details shows each observed
  spelling, kind and available metadata. Unknown observations cannot
  establish that the other side is absent.
- [Recorded comparisons](WORKFLOWS.md#recording-a-comparison) show
  each side's Inventory outcome, including after cancellation. Details
  shows whether each file's checksum at scan was current, adopted, stale or missing and
  whether two current checksums agree. Keep checksum evidence out of the
  table. A prior size advisory refers to the earlier Inventory count.
- A replacement explains a kept task's audit or Close problem. The old
  task cannot start either scan while its replacement
  is listed.
- A folder on one side only is one row ("Only in A, 12,345 items") that expands
  to its contents. One-sided rows follow the active sort. A Status filter (All,
  Differences, Only in A, Only in B) handles large one-sided sets.
- Back, Forward and breadcrumbs navigate in memory. Browse home keeps both
  paths during a scan. Back without submitting restores the same snapshot.
  A new admission replaces the snapshot. A refused start preserves it.
  Cancel and Rescan are the scan controls. After cancellation offer Rescan
  or a return to Browse. No navigation between successive snapshots.
  During a volume wait link to a known local blocker or identify a wait
  for another process. Only Resume all releases a user hold on a scan.
  Resubmission during a scan waits for cancellation and release.
- Enter or double-click opens a folder. The context menu offers Details
  for any row and Open folder for a folder. Back at the start of travel
  returns to Browse. Send to Sync remains available on the completed
  comparison, including after a full rail refuses the new task.
- On a completed recorded comparison, **Adopt checksums** reviews the
  whole tree. **Adopt checksums in folder** in a folder's context menu
  reviews that subtree. Include hidden items in either count. Show both
  paths and any conflicts. When both directions have eligible files,
  require an explicit choice. If neither has any, explain the
  [review reason](WORKFLOWS.md#checksum-adoption) and next step. Offer
  Rescan for an outdated comparison or suggest different folders if
  both sides use the same location. When neither side has checksums,
  suggest Baseline within one original Inventory location before rescanning.
  Explain why the recipient still needs Verify when adopting.
  Hold task closure and replacement until the reply settles. Report actual
  adopted and skipped counts and any History problem. Ask for a fresh
  review after maintenance. Say when a write failed before commit and
  no checksums were adopted. If commit is uncertain or the reply is lost,
  explain that the result is unknown and point to Inventory.
  The comparison remains a snapshot. Inventory marks adopted checksums
  in the list and Details. History lists **Checksum adoption** by direction.

### Storage review

Storage shares [comparison navigation and scan controls](#comparison-review).
Back stops at the start of folder travel. Use **Browse** to leave Storage.
One Browse task holds one snapshot. Switching between the two scans follows
the same cancellation, release and replacement rules as Rescan. A running
Storage scan shows an indeterminate bar. The table opens after completion
and release. **Compare** puts the focused path in A on Browse home.
Review the other path and the recording switch before choosing Compare.

A completed scan with a snapshot shows **Storage ready**. Coverage gaps
get a notice in the top card alongside the other scan messages.
Align coverage markers at the right of Name and separate them from
the filename in tooltips. Coverage gaps and unavailable
drive accounting leave the card in Finished. **Close finished tasks**
can include released ready and canceled scans. Failed or refused scans stay open.

- Keep one row of controls. Browse (Arrow Left) and Compare precede
  the single-line notice with full text on hover. The clear Data
  Histogram toggle and regular Arrow Clockwise Rescan sit at the right.
  The wrapping path above the table includes disabled components before
  the scan root. Hovering over the chart appends the relative branch in
  accent text. Each `..` goes up one folder.
- On the left, the [icicle](PRESENTATION.md#storage-icicle) shows the largest
  folders by estimated size on disk. Read deeper levels from left to right
  and compare heights within a column. Keep up to two levels above the
  open folder visible, stopping at the scan root. For a folder too small
  to chart even under its parent, keep ancestor links on the left and
  compact sibling links with sizes under the plot. Mark incomplete
  subtotals **Partial** on those links too.
  Click another folder to enter it. Neutral **Other** blocks group files
  and omitted folders. Hover highlights the branch. Tooltips give its
  size, share of the folder plot, estimated bytes
  and logical sizes. Allow a second line for folder names when it fits.
  As blocks shrink, omit the size and then the name without changing the proportions.
- The chart and table share Back, Forward and the focused folder. Hover
  or activate a charted table row to highlight its block. A deep block
  highlights the direct child's row when visible, without moving the
  table. The SVG is hidden from assistive technology. All navigation
  remains available through the table. Forced colors use system outlines
  and keep the current folder's name and size on the system highlight.
  **Show chart** and **Hide chart** animate the split. A change of chart
  root uses a short zoom. Respect reduced motion. Start collapsed
  below 860 px of content width. Keep all four columns in the table's
  horizontal scroll area. Give Name any extra width.
- At the scan root, **View .synctrash** opens the marked folder even
  when it is outside the chart or current window. Omit it for skipped folders.
- The table card keeps Back, Forward and breadcrumbs beside the folder's
  scanned totals and its direct children. Press Enter or double-click a
  folder to enter it. The shared table reads windows under the current
  view revision. A reply for a previous folder or visit cannot replace
  the visible rows.
- Name starts with folders first. Size mixes files and folders, using
  subtree totals for folders. Show the share of the scanned folder in
  the size tooltip and row description. Modified
  shows local time to the minute (`yyyy-MM-dd HH:mm`). Contents shows file
  and folder counts. Missing sort values come last. Large listings explain why sorting
  is restricted to descending size and group omitted files in one row.
- Folder totals and names come from the scan. Files come from the focused
  listing. Rows mark
  cloud files and NamiSync entries. **Partial** marks a measured folder
  with gaps below it. **Unreadable** means its listing failed. **Not scanned**
  marks skipped folders, including links and folders marked for cloud
  recall. A parent listing supplies no size for their contents. **Changed since scan**
  offers Rescan. If the file list fails, keep the scanned folders and
  totals. Distinguish a missing or changed folder, an unsupported name,
  incomplete entry details, a timeout and busy readers. **Retry** reads
  just this folder if the scan could list it. A timeout still allows
  **Compare** to fill in A.
- At a volume root, show the [drive split](PRESENTATION.md#storage-icicle)
  in the same column as the root. Either space button folds or expands
  both, with Arrow Collapse All or Arrow Expand All. Report known scanned,
  other used, free, used and total space on a secondary line below folder
  totals. If the split is unavailable, omit unknown figures and explain
  why in the top card even with the chart hidden.
  Distinguish missing file IDs from the hard-link tracking memory limit.
  At the limit, remind the user that folder totals remain available.
  Explain missing drive counters or an estimate above reported usage.
  Folder totals
  count hard links once per name. The drive estimate accounts for repeated
  names. Other used space is a difference between observations. It
  cannot identify the contents of skipped folders or predict savings.

### History page

For an integrity error without a reason code, the Reason cell and its
tooltip show the recorded detail. “Not checked” means the saved inventory
entry is unavailable for this check. It makes no claim that the file is gone.

M2-B6. `history_commands.js` is the page's one owner: the activity filter and
time range, the run page shown with its place, the selected run's summary, its
item page and the traversal's watermark; `history.js` renders what it
publishes. The selected run itself is navigation's. The page reads History
through the three History reads and saves a run's note through
`save_history_note` ([BRIDGE](BRIDGE.md) "History values"); it
sends only a run token, an item place, a watermark, a kind, a time range, an
opaque cursor and a note, never a location id, subject id or displayed text.

The Comparison filter shows [recorded pairs](HISTORY.md#recorded-comparisons).
The list and detail identify A and B, whether the comparison finished
and which scans Inventory confirmed. Without a recorded end the outcome
is unknown. Only Sync offers Open in Setup.

The run list is a flat table of row-action rows (Time, Activity, Outcome,
Folders, Items). Time uses the recorded start or, if absent, creation time,
matching sorting and filtering. The tooltip, accessible name, detail and
Setup origin label that time as started or created. A click or Enter on a
row opens its run. Activity uses the shared review filter menu. Select
one or more activities to include runs matching any of them. All clears
the selection. Changes restart at the newest page. The menu stays open
for further choices until dismissed. Older follows the reader's cursor.
Newer goes back one page and Newest to the first. Newer remembers at most 64
pages (`NEWER_PAGES`); beyond that the oldest is forgotten and Newest still
reaches the first page. The page size is the adapter's; the browser never sends
one.

History and the gallery share `createCalendar` in `calendar.js`. Its
Sunday-first grid marks local today. Select the heading to browse months,
then decades of years. Arrows move one cell or row. Page Up/Down and header
buttons move one month, year or decade. Header jumps slide the buffered
rows briefly. Keyboard paging, reduced motion, interrupted slides and
jumps beyond the buffer land immediately. WebView2 scrolls each grid
continuously beneath the fixed heading and weekday labels. Only nearby
rows are mounted. The heading follows the middle of the visible rows.
The first of each month shows its three-letter month above the number.
When today is selected, a thin contrasting ring sits inside the accent rim.
The range band runs between endpoint centers. The gallery includes a
single-date field and range examples. Optional inclusive `min` and `max`
dates default to 0001-01-01 and 9999-12-31. A month or year remains
available when it contains any selectable day.

History's **All dates** field starts at 13.75 rem and grows to fit a
complete date range on one line. It opens one calendar for the current calendar
year and the previous nine, fixed when the page first opens. **Range**
previews the interval on hover and orders the two dates on the second
click. Click the same day twice for one day. **From** includes that day and
later runs. **Until** includes that day and earlier runs. Selected dates
use `YYYY-MM-DD`. **Clear**
prepares a return to all dates. Only **Apply** commits. Cancel, Escape
and outside clicks discard the draft. Closing restores focus to the field.

The picker returns whole local dates as YYYY-MM-DD, with null for each
open end. `historyDateRange` in `history.js` converts the first day's local
midnight and the midnight following the last day independently into UTC
instants. A day can span 23 or 25 hours and a missing midnight starts at
the first local instant. The reader uses an inclusive lower bound and
exclusive upper bound ([BRIDGE](BRIDGE.md#history-values)). Applying the
same filter retains the current page. A changed filter drops pending replies
and reads the first page with the selected Activity. The owner retains the
instants across visits. An empty filtered listing reads “History holds no
runs in the chosen dates.” The CLI keeps `--since` only.

History, Locations and Database use icon-only Refresh buttons. Paging
arrows are centered across the card. Plain arrows move one page and
barred arrows jump to an available endpoint.

As on the review pages, the page fills the work panel, which does not scroll:
each table takes the page's remaining height and scrolls inside its own body,
and a new page of rows starts at its top. The header (Activity, date filter
and Refresh, with the filters hidden in run detail), Back to runs with Open in
Setup, the summary card and both pagers stay in view down to the window's
minimum size; a long summary scrolls inside its card, which is capped and, like
Plan's summary row, shrinks before the item table goes below its minimum. Items are a flat list; a folder tree like Plan's and Inventory's is
deferred.

Run detail shows the run's summary card above one item page at a time (#, Path,
Action, Result, Reason) with First, Previous, the shown range ("Items 33–64 of
70"), Next and Last. Item order is dense, so a page by its place reads after
`page × 32`. The first page captures the watermark and later pages echo it, so a
traversal never reads past the prefix it began with; it stops where a page
reports no more and sends nothing further until the user asks
([SH-G-9](INTERFACES.md#sh-g-release-criteria)). The summary and the first page
are separate reads, so their counts can differ while recording advances, until
the user refreshes. Refresh starts a new traversal:
the summary and a first page with no watermark, then, when the user had asked
for a later page, that page under the new watermark, or the last page when it
no longer exists. Back to runs shows the run page it left, or reads its place
when that page was not listed.

**Earlier related run** and **Later related run** appear beside Back
when History knows a [neighbor](HISTORY.md#related-desktop-runs) in
that direction. They follow the order History recorded runs on this
task and its replacements, including scans and checks. Each opens a
fresh summary and first item page, even outside the list filters.
Focus moves to Back. The list, its filters and the return to the
originating task stay in place. Previous run keeps its execution priority.

Entered from a task's Previous run, the same button reads **Back to task** and opens
that task's page as its rail card does. That holds for the one visit: Refresh and the
run's item pages keep it, and entering History any other way, also on the run left
open, reads Back to runs. A database restore or prune that finishes in between also
ends it, as does the task leaving the task list: the button is reworded under the
focus it may hold, and a press before the page shows that goes to the runs too.
Either way the run stays History's selected one until Back to runs. A run History
does not hold reads "History does not hold this run now. Go back to the run list, or
select Refresh.", or "Go back to the task" beside Back to task. Enter still held from
opening the run does not press the button, nor does Enter held from Back to task
press Previous run.

While a page reads, the paging button that started it keeps focus and is
`aria-disabled`, ignoring activation, as the rail's bulk entries do; the other
paging buttons wait disabled. A paint that hides or disables the focused
control hands focus on: opening a run to the Back button, also from a task's Previous
run, whose page leaves with the focus (at once, while the run is still being read;
its replies move no focus); Back to task to Previous run on the page the task
then shows; Back to runs to the opened run's row when the shown page has it, else its first row, else the
Activity filter; a paging button that becomes unavailable to the nearest
available one in its group, else Refresh.

An ended run is worded by `endedRunStatement` (`task_status.js`), as the
task surfaces word it, from a result built from the summary, with `actions:
false` because History offers no action that continues a run (a Sync that did not start
then reads its error, not "Plan again is available"). The run list shows the
statement's title and line; the summary its title and its notes, which the
statement composes for a surface without actions: the headline's sentence, the
full warnings and the advice, each once (a failed run's error or a Verify's
created baselines can be both sentence and advice). History composes no
outcome text of its own; what it holds of the run is a separate line beside the
notes. A run History holds no end for reads "No recorded end" and "History has
no recorded end for this run. It holds N items.", never interrupted, abandoned
or resumable. An unfinished purge, forget, restore or reset shows the workflow's own
sentence instead ([HISTORY](HISTORY.md#incomplete-runs)). A prefix reads "History
holds only part of this run: N items recorded, not the whole run." A sync run
names its source and target; another kind names its location where it was last
mounted, or the place the run recorded (a run started from a folder path, and
every purge and forget), or "Forgotten (was E:\Photos)", or "Location
unavailable (ID n)", or "Location unavailable" when the subject is neither an id
nor a recorded place. The run list's Folders cell, its tooltip and the row's
accessible name read "Last mounted at E:\Photos" or "Recorded at Users\me\Photos
on volume 5E36F328" ("Recorded at the root of volume 5E36F328" for a volume
root); the summary labels them "Last mounted at:" and "Recorded at:". A recorded
place claims neither that the folder exists now nor that it is a ledger
location. Both are display only. A restore names no location: its Folders cell
reads "Ledger restored from <backup file name>" (or "History"), its Items cell
"1 database", and the summary has "Restored:", "Backup:", "Backup cut:" when
the backup records it and "Replaced database was kept at:" when a file was
kept, all from the run's own fields ([HISTORY](HISTORY.md#incomplete-runs)).
A reset shows "Ledger reset, kept at <file name>" (or "History") and
"1 database". The summary shows the role under "Reset" and the full path
under "Kept at".

Pruning leaves the original counts in place. The summary says how many
details were removed and when History last pruned the run. It distinguishes
unchanged and other non-change results from loss of all recorded details.
Even the first stage can leave none. A partial recording still says how
much was recorded. The empty table then says “Items pruned.”
Positions and the pager count only held items.

A Prune run lists History under Folders. Its count totals the details
removed. Without final phases the list says the count is unavailable.
The detail shows the recorded sentence alone. It offers no action.

A read that fails ends with words and Refresh, never an automatic retry: History
in use ("Wait a moment, then select Refresh."), damaged ("Its records look
damaged. Keep its files: on the Database page, select Check databases, then restore a
backup made before the damage."), needing attention ("Close NamiSync and start it again the same way: it
checks its databases as it starts and, if it cannot use one, says what to do."),
unreadable files (Locations says the same of the ledger, M2-B23), a run
History no
longer holds, a run that changed under the traversal ("History changed while
reading this run. Select Refresh to read it again.") or a cursor it cannot
follow ("Select Newest."). A History never made lists no runs. A read slower than
the bridge's delay notice shows a quiet "Still reading History…". Nothing polls:
each entry reads the first run page under the kept filter, or the open run from
a new traversal, and the desktop's own live run shows as History holds it,
without an end, until the user reads again.

Open in Setup (M2-B6 O3) sits beside Back to runs in a sync run's detail, so a
long summary never scrolls it away. It is offered only once the run's summary
is read and holds both a source and a target; another kind, a sync run missing
either folder, the run list and a run History no longer holds offer nothing (no
disabled button: the summary's Folders already show "-" for a missing one). It
creates a new Sync task through New task's own attempt
(`createBlankTask` in `task_commands.js`), never reusing or reviving one, and
enters the run's recorded source and target in its Setup as typed text, checked
as a paste is (`enterFolders` in `setup_commands.js`): the paths are display
text re-entered as input, never a choice, slot or id, and ordinary admission
alone decides them, so hostile or unusable text is refused as typed text would
be. Every option starts at the current defaults, and Setup's status line says
so: "Folders from the Sync run started 2026-12-01 10:00. Settings are the
current defaults, not that run's.", until the user changes a folder or an
option. Nothing else of the run is revived: no plan, selection, execution,
authorization or setting. On success the new task's Setup shows through
`navigation.js` and becomes the selected task, unless the user moved elsewhere
while it was created, as New task does; History keeps its filter, place and
open run for a return. Setup's heading takes the focus History dropped, the
first time that Setup shows, unless focus is held elsewhere. While the attempt
runs the button keeps focus `aria-disabled` and a second activation sends
nothing; another task's creation still running, a delay, a refusal (capacity
included) and an outcome that cannot be confirmed are said under the bar, not
on the host status line, and a refusal leaves no task. Freeing a slot
restores the ordinary retry message here without a History read. An outcome left to
check is checked with the rail's Check outcome, as for New task; a task it
finds is then given the folders, unless the outcome was fixed-unknown, when a
task the next list shows is blank. If a list read shows the new task and the user
changes its Setup (a folder, an option or the mode) before the create answers,
the user's Setup stays as it is and the run's folders are not entered, silently;
the run is still in History to open again.

#### Run note

A run's [note](HISTORY.md#notes) (M2-B11) shows under its times in run detail and
nowhere else: the run list neither draws nor marks one. Every run takes one,
whatever its kind and with or without an end. **Add note** or **Edit note** opens
the editor: a single-line field named "Note", **Save note** (Enter) and
**Cancel** (Escape, back to the shown note) as icon buttons, the count and a
status line. The count is in code points, as the store's: "12 characters left",
"2 characters over the limit", or "Save it empty to remove the note." once the
field of a stored note is empty. The field cuts nothing, and the store judges the
text. Pasted lines become one line, as in a preset's name. Removing a note asks
for no confirmation. Opening moves focus to the field and closing returns it to
the button; no paint rebuilds the field or rewrites the text it holds.

A save starts only from a press begun on what the page then shows, so a newer
note is never replaced unseen. Enter held since before the editor opened or a
reply arrived saves nothing, in the field or on Save note, and presses neither
Save note nor Edit note. Neither does the second click of a double click or a
press begun while the last save ran.

`history_commands.js` holds the one editor: its run, its base (the stored note as
a reply gave it, never the shown text), its draft and the state of its last
save. A draft shows with its run only. Refresh, Back to runs and leaving History
keep it, editing another run's note replaces it, and closing the app drops it.
While a save runs, Add note and Edit note on another run are `aria-disabled` with
the tooltip "Another run's note is still being saved", so the save's result
reaches its editor. A save that then fails leaves an ordinary draft: its status
shows on its own run only, and editing another run's note replaces it.
Reading the run again keeps the draft's base, so a note that changed meanwhile
is never overwritten unseen. A reply's stored note is shown with its own run
only. While the editor is open, the stored note shows as "Saved note:". The
status line says, until the draft or the state changes:

| After | Status line | Editor |
| --- | --- | --- |
| Refresh found another note | "The saved note changed since you started editing." | Keeps the draft and its base |
| Save sent | "Saving…", then "Saving the note is taking longer. Waiting for confirmation…" | Field read-only; both buttons keep focus, `aria-disabled` |
| `saved` | None | Closes and shows the returned note |
| `changed` | "Not saved: the saved note changed since you started editing. Save again to replace it.", or "Not saved: the saved note was removed since you started editing. Save again to keep yours." | Shows the newer note, which the next save replaces |
| `unknown-run`, or a read without the run | "Not saved: History does not hold this run now. Copy your text to keep it, or select Refresh." | Read-only, with no Save or "Saved note:" until a read finds the run |
| `note-invalid` | "Not saved: a note is one line of up to 256 characters, without tabs or other control characters." | Save again |
| `history-in-use` | "Not saved: other work is using History." and the direction | Save again |
| `history-unavailable` | "Not saved: History is unavailable." and the direction | Save again |
| No confirmed reply | "Could not confirm the note was saved. You can save it again." | Save again |

The page holds one run page and one item page; each reply replaces the last, and
the hidden table keeps no rows. History's text (paths, contexts, errors, notes) renders
as filesystem text, so layout controls show as visible codes and nothing is
parsed as markup.

### Locations and Database

Entry and Refresh read only the page in view. Switching pages discards
an unanswered review. A commit continues and both pages show its progress.
Its result waits on the originating page so the next step is available there.
Purge, Forget, Prune and Restore share one review and confirmation flow. Only the
current confirmation may send its reviewed operation, once. A possible
replacement retires the affected reads before actions resume.
M2-B3a, M2-B3b, M2-G1. `data_commands.js` owns both pages and the
Database card in Settings. It holds the page of locations
shown with its place, each one's counts, the selected location, the files listed
beside the databases, what the last check in this window found of each, and the
one purge, forget, prune, check, backup or restore in progress with what the last one
came to; `data.js` renders what it publishes, with the table frame and page
buttons it shares with History (`page_parts.js`). It reaches the ledger only
through the Data commands ([BRIDGE](BRIDGE.md#data-page-values)).

**Search locations** sits before Refresh. It shares the review field's
150 ms typing delay, Enter, submit and Clear controls. Search matches a
literal substring of the recorded path or volume identity, ignoring case.
`path:` limits it to the path. `volume:` and `vol:` limit it to the label
and serial. A new query drops earlier list and count replies, clears
selection and starts at the first matching page. Refresh keeps the query.
The [reader](DATABASE.md) filters before paging without probing disks.

Locations is a row-action table (Location, Volume, Last recorded, Rows, Missing,
Acknowledged) that scrolls inside its frame, with Previous and Next below it.
The selected location occupies a right-hand card that scrolls independently.
A long path wraps and scrolls within the card to leave room for the actions.
The table uses tighter spacing at narrow widths. Volume shows the recorded
label followed by the serial (`Windows 5E36F328`), or just the serial without
a label. In the table and details only the serial gets a muted monospace
badge. The serial can wrap to its own line. Long labels shorten in the
table and remain available in the tooltip and details. No drive lookup is
needed, including for disconnected volumes. A location is named
as forget's and purge's reviews name it: where it was last mounted, or its path
and volume serial. Unlike a labeled Source or Target path, which elides its end,
a path too long for its column gives way from the start, then its parent folder,
and its own folder name last, because locations under one parent differ only
there; the drive keeps its place, and the tooltip and accessible name hold the
whole path. The list shows at once and each row's counts arrive
one location at a time, the selected one first, because a large location's take
part of a second; a count not yet read is "…", one that could not be read "-".
Keep the row and its focus as counts arrive. Skip cell updates only while
the displayed fields, count object, selection and shell target all match.
Selecting a row shows all its counts on the right: Rows, Verified, Unverified, Modified,
Mismatch, Missing, Acknowledged and Sync pairings, in Inventory's own states
(Modified and Mismatch are the stale ones; there is no age rule). Last recorded is
when an inventory or a sync last recorded the location, as its tooltip says. A
location the ledger no longer holds reads "Gone (was E:\Photos)", never another
place, and offers no action. If a page or count read detects ledger
replacement, Locations clears the rows, selection and paging history.
Refresh then reads the first matching page. A new list from a different
ledger never inherits the old selection, even when a location id repeats.

Purge and Forget act on the selected location in one shape: a review, one
confirmation, then a commit carrying the review's token. The confirmation is the
destructive-confirmation dialog above with the location on its own line, what is
removed and what stays, the counts, and one line for each warning: purge's
paired rows, forget's recorded runs, and a History that cannot record it, which
is never a second dialog. It names the review's own location; a review naming
another place than the row is not confirmed but said, and the list is read
again. A purge that would remove nothing says so without asking. Purge is
disabled, with the reason beside it, once the counts show nothing acknowledged.

One purge or forget runs at a time, and the page's status line says which and
where it is (reviewing, waiting for the dialog, purging or forgetting); it is
not a rail task and has no Cancel, being one transaction. The same line then
says what it came to and what to do next: the rows and "History recorded the run.";
"History recorded only part of the run" or "History did not record it" with what to do
about that exact problem, as the command line says it; or why nothing was deleted: records changed after the review (select the
action again), the ledger in use, the open tasks that use the location, named as
their rail cards are announced ("Task 1: Plan ready"; close them), or a location the ledger no longer holds. A reply lost after
Confirm is "could not be confirmed", never a success or a failure, and the
locations are read again to show which. Leaving the page drops a review that has
not asked yet; a commit runs on and its result shows on return.

Database (M2-B3b) puts Prune, Check databases and Back up databases
before Refresh in the title row. Ledger and History appear side by side.
Each column starts with a card headed by its role. Use caption text
for the main file's local modified time, main and WAL sizes and their
combined size when known.
Distinguish a missing WAL from zero bytes and from an unreadable file.
Inside the card, show what the last check in this window found:
"Passed check · 2026-12-20 10:02", a finding that needs action in full with its
steps and command below it, "Not checked", or "Not checked since restore"; never a
word on health without a check. Keep the findings and guidance in the
cards. The page reports checks in progress or without a confirmed result.
Each backup has its own static card below,
with its time to the second, its
size, “Before update” for an update or “Archive” for a reset, and Restore.
Archives never offer Delete. The page keeps
[the listing order](BRIDGE.md) without recommending any copy. "N more not shown" counts those beyond the
listed ones, "No backups" stands for none. The backup tooltip gives the file name.
Restore (History icon) and Delete (Delete icon) have accessible action names
and tooltips identifying the action and file. Back up databases' tooltip says
how many backups it keeps.

The Database card in Settings has two aligned rows for History retention.
They read **Keep all details for** and **Keep changes for** in days.
The second field's tooltip describes changes. **Prune** ends that row.
Refreshing lists or changing windows leaves typing alone. Enter or leaving
a field saves only changed values. Invalid text stays beside its reason
and blocks Prune. A failed save keeps the draft and shows the days in
effect when known. Prune waits for the save. If the other limit changed
elsewhere, show it and stop before review. Database also offers Prune
using the saved limits, with the same review, confirmation and action
lock. A problem reading those limits appears alongside the listing.

**Prune automatically** starts off. Turning it on saves and reviews the
days just like Prune. With removals the dialog adds “From now on NamiSync
prunes without asking.” With none it turns on directly. Shortening either
period turns it off and prompts the user to confirm again until the
previous limits are restored or the user turns it on. A History restore
reports if it turned pruning off or if it may still be on.
Show **Last pruned** with the local date and details removed that day
only when marks exist. A failed pass shows one reason beside the switch
and leaves Prune available. While Settings is open, refresh this status
after settlement and until the pass ends. Keep the switch usable at its
last known value after a failed status read. Update it in place without
rebuilding the lists or touching the day fields.

One dialog totals the details and runs. It gives a date and count only
for stages with removals. Each run keeps its outcome and counts.
The user's files stay untouched.
Only a backup can recover details. Prune makes none. For manual pruning with no removals,
ask only about available compaction. With neither, show a status alone.
Report committed counts even after a stop or failed compaction.
A later prune can compact again. Say whether History recorded the prune.
A lost reply leaves the result unknown. After possible removals, reread
visible History, including any open run.

One closed disclosure inside each live database card, File details, holds
the database's file and folder, and the names and sizes of the temporary files
interrupted operations left ([DATABASE](DATABASE.md#data-protection)). It is a
disclosure because a tooltip on text that takes no focus reaches neither the
keyboard nor a screen reader. Its closed line says "1 leftover file, safe to
delete" when there is one: a listed temporary is one no running NamiSync operation
can still be writing. Delete on an eligible temporary asks once, naming the
file, database and size. File details stays open when the list is read again.

Delete beside Restore applies only to an eligible maintenance backup.
Its confirmation names the database, file, backup date and size and warns
that the recovery copy will be lost. Cancel has focus. After any attempt
the page reports the outcome and updates the list without retrying.

Check databases and Back up databases act on both at once and ask nothing.
Restore on a backup looks it up again, then asks once, in the same dialog as
Purge and in a few short lines: what is lost (anything not in the backup, never
said by date, since after an earlier restore it may lack older records too) and that
no file of the user's is touched, the backup's time and size, that the current
database is kept as a backup and the other one not replaced, and, for the ledger,
that open plans, syncs, Inventory views and integrity results must be closed first,
that folders chosen from Recents have to be chosen again, and why History cannot
record it if it cannot. They share the one action and the status line with Purge and
Forget. While one runs the line says in one sentence what cannot start meanwhile,
and the page stays readable. It is no rail task: Pause all leaves it alone, and a
closing window waits for it.

The line then says what it came to and the next step, and no more. A restore reads
"Ledger restored. The previous one is kept as `<filename>`.", the second sentence
only when one was kept, with History only when it did not record it; a refusal for
open tasks names up to three, gives the remaining count and displays the
service's instructions. The others
name a backup that is gone, unreadable, damaged, newer, of the other database or
not one NamiSync restores; the databases in use; one database backed up and the
other not; older backups that could not be removed, by name; or a folder that could
not be looked through for them, with nothing to remove. A lost reply "could not be
confirmed", and after a restore names Check databases. A database that does not
pass its check is not restored from the window: its result is the restore command
to run once NamiSync is closed, and a check's finding shows the check command
under that database ([INTERFACES](INTERFACES.md#database-guidance)). A command
is a focusable block of its own, selected whole on focus or click, that keeps its
exact text; when it holds characters that do not show, the next line names them
and says to copy rather than type.

A check's finding stays for the window's life with its time, also after leaving
the page, until a restore replaces that database or may have. After a ledger
restore Locations reads fresh rows and counts when shown. Recents and Setup's options are read again. A
folder chosen from Recents before it, in an open Setup or a queued pair, stays
shown until it is used; then it is refused once, the page says to choose it again,
and it is not sent again ([BRIDGE](BRIDGE.md#slot-lifetime)). A typed path is
unaffected. After History's, a shown
History page reads again. Starting a task while the ledger is restored, or one
admitted before it ended, refuses with its own message
([BRIDGE](BRIDGE.md#fixed-errors)).

The database groups scroll together. Check and Back up stay in view.
A command in the status line makes the line taller; in a small window the page
itself then scrolls. A database another operation holds exclusively lists nothing and says to Refresh when that
ends, and a folder that cannot be listed says so, never that nothing is there.
Neither page polls. Database lists backups on entry, Refresh and after a
backup, deletion or restore. One removed meanwhile is refused and the list is read again. A count read before a purge or forget of its
location ended is dropped and read again.

### Live execution controls

Pause/Resume, Cancel, Refresh and Baseline dropdown use square 32 px targets.
Plan and Inventory take the status card and its controls from `review_status.js`,
offered only for the session the page controls (execution on Plan; Baseline,
Verify and Rebaseline on Inventory) and never once its lifecycle is terminal.
A folder check, scan or planning gets Cancel alone, on either page (below).
One toggle is icon-only neutral Regular Pause, or accented Filled Play Resume while
the snapshot has `can_resume`. Its accessible action/tooltip names the activity
(Pause verification); waiting/pausing disables
repeat but keeps Cancel. Pausing remains Pausing until actual Paused settlement.
Pause, Resume and Cancel availability follows the current session snapshot's
`can_pause`, `can_resume` and `can_stop`; the stated lifecycle follows its
`lifecycle_state`, never the capabilities, while a named control follows the
toggle's usability below ([BRIDGE](BRIDGE.md#authoritative-task-snapshots)). One guidance function words
every lifecycle for both pages by session kind: waiting to start, in progress,
pausing, paused, canceling. Paused before the session
first ran (`session_progress` `"none"`) reads held; interrupted keeps the paused
wording. A terminal lifecycle on a still-active session reads finishing with
no controls. Once the record lands, a page can point to Details when the
review offers it. While either review is absent, its card still offers
the current session's controls and Check for an outstanding command. A failed first read of the selected task's Plan reads Plan unavailable
with Reload view, which reads it again: "Plan unavailable. Select Reload view to
retry." prints only while Reload view is usable. A failed reload of a read review
keeps that review shown and offers Reload view the same way, also while an
accepted execution runs if its review still shows the pre-execution summary.
Inventory refused because another process replaced the ledger offers no Reload
view, which would be refused again: its rows stay as the record of their scan,
and the status line, or the item's details, says "The ledger was replaced after
this folder was chosen.", followed by "Select Edit setup and choose the folder again."
where the page offers it, by "Select Sync, then Edit setup, and choose the folder
again." on a Sync task's Integrity page, and by nothing where Edit setup is not offered.
While either page's view loads, an active session's facts show only
what the status line does not state: its item counts (3 of 10 items.) and any
inconsistent-progress note; they stay hidden otherwise. While Baseline, Verify or
Rebaseline is active, Inventory's facts lead with the shared progress facts, labeled with the activity
(Baselining, Verifying, Rebaselining) so its item count reads apart from the
ledger rollup's, ahead of the rollup (see Presentation and responsiveness); the polite status
line never carries them. A
held session offers Resume and reads paused before it started; a held scan, which
has no page Resume, points to Resume all while the rail offers it. The guidance names the page's Resume
only while the card's toggle offers it enabled (`usableToggle`, the rule that
disables it); while a pending or accepted control, a lost outcome, or a missing
`can_resume` refuses it, the paused wording names no control. On the Sync page,
a queued, held or paused execution, also one queued to resume, adds "To change
its setup, select Cancel execution first." only while Cancel is enabled
(`usableCancel`, the rule that disables it), and not beside "Cancel requested…"
once that Cancel is accepted. The rail and the Integrity page do not say it. In the brief
window before an accepted Stop settles, the page may still offer Resume; the
dispatcher refuses it. The review words requests and refusals from their
control attempt and reads recovery guidance from the live recovery handle.
The observed lifecycle supplies the session wording. A lifecycle change or
the session record releases an Integrity control, even one whose lost outcome
could still be checked, and its request, reply or recovery message leaves with
it; a later reply is ignored.

Cancel is neutral Regular Stop. For every session kind that supports pause
(execution, Baseline, Verify, Rebaseline), the first click arms accented Filled
Stop for a monotonic five-second deadline and the second submits, since a pause
would keep the work a cancel discards. The kind decides, not the momentary
`can_pause`, which is false while waiting, pausing or paused. Kinds that cannot
pause (plans, scans) and a folder check stop on one click and show no
Pause/Resume; the rail's Pause all and Resume all still hold and release one that
is waiting to start.
Arming does nothing to the session, and renders do not extend it. Expiry,
leave/retire, lifecycle change, unavailable control or submission disarms; the
expiry timer changes only that button. Switching away from the review or
changing its Sync/Integrity subject disarms even when the page stays mounted.

The status card offers Cancel folder check, Cancel planning or Cancel inventory
scan while that work can be stopped (`stopTarget`, `task_status.js`); the task stays
open and keeps its Setup.

**Cancel feedback states only what has happened.** "Cancel requested…" needs a cancel
sent to a known session. A canceled title needs that session's own terminal outcome:
work that finished first shows how it finished. "Nothing was started." needs a start
that was never sent. "Canceling and closing…" needs a session still active; closing a
task whose session ended says "Closing…", except in the few milliseconds before that
end is recorded. An ended session's time line begins
Completed, Failed or Canceled only when the session ended that way, otherwise Ended.

- **Checking folders.** Cancel ends the check, so its start is never sent. Setup
  returns editable with its folders and "Folder check canceled. Nothing was started."
  The note goes when a start begins, including the task's queued pairs, or when a
  folder is typed, browsed or applied or the mode changes.
- **A start already sent, its session not yet known.** No Cancel is offered and none
  is kept for later. A delayed or lost reply keeps its own Check and guidance.
- **A session.** Offered as soon as the start's reply or a task list names it active,
  then while its snapshot has `can_stop`. The page says nothing about a request that
  came too late. An unconfirmed one reads "Cancel could not be confirmed. Follow live
  status, or cancel again."; repeating it is safe.
- **A start and its session's cancel, both unanswered.** Check outcome, its wording
  and its state concern the start while that can be checked, otherwise the cancel
  (`checksStop`, `task_record.js`).

A plan session that saved no plan reads Planning canceled, Planning failed or
Planning did not start, then its error if it has one and "No plan was created.", and for
a canceled one any recording or audit warning, with an empty table and Execute and Plan again unavailable: "Select Retry to plan these folders
again, or Edit setup to change them first." A plan refused for its size says "Select
Edit setup to choose a smaller folder pair." A first scan that was canceled, failed or
refused reads "No scan was recorded. Select Retry to scan this folder again, or Edit
setup to change it first." Each direction shows only while its actions do, so not before
the session is released. A
canceled or failed Refresh keeps the earlier rows, read-only; the facts then lead with
"Previous scan:" and state no completion time, and the status says "Select Refresh
inventory again to select files or use Baseline or Verify." Neither offers Reload view.
A Baseline, Verify or Rebaseline that ended before its scan was recorded keeps the
earlier scan and its selection, reads "Showing the previous published scan.", then its
error if it has one, and can be started again at once.

Control attempts belong to exact task/session through refresh, with no duplicate
request. Authoritative control/terminal/session state supersedes old replies;
byte ticks do not erase refusal. Lost updates disable controls and offer one Retry
updates even before review or during Close. On the Plan and Integrity pages a usable
Check outcome or Reload view still works then and adds its own direction. Last truth stays visible—lost updates
do not prove stopped work. Retry observes same session, never restarts it; controls
wait for validated recovery. Terminal/release retries and original Close Check
remain distinct, with unresolved Close's fence first.

### Close and uncertain outcomes

Busy Close says Closing, requests cooperative cancellation and retains the task
until settlement/release. Incomplete Close stays actionable, never domain retry or
force-close. A `task_unavailable` reply for the same session already released when
Close was sent, a failed bulk close of a session or a replacement's `close-failed`
leaves only Close or Retry close for that task. The page keeps the displayed review
and can still read Setup. A busy refusal, a refused live cancellation or a failed
Close of a blank task preserves its controls. A busy retry cannot undo retirement.
Close/publication fault retires rail/panel/tree generations before
clearing cached values. Task Close never purges trash. Explicit session cleanup
remains M2; ordinary owned-temp/read/operation retries
and pause/transport/shutdown recovery keep their separate policies.

Mutation delay is availability feedback, not timeout cancellation. After five seconds
qualify original-result waiting. Failed observation says Outcome unavailable and
offers read-only Check; fixed unreadable final result says unknown/invalid_result
with close/reopen/fresh-review guidance. Acknowledge native bytes for cleanup without
lifting its intent fence; an impossible recovery does not get a fake Retry button.
Healthy pending stays pending; if delivery already failed, request explicit Check.
Late original promise is sole adopter and cannot repeat confirmation or navigation.

BRIDGE's protected effect commands retain task/session/revision and original-intent
fences. Uncertain Close blocks starts and replacement. A fixed unknown Close
also stops review loads and replaces Reload view with the Close guidance on
both Sync and Integrity. Live updates still reach the card without requesting
windows or Follow targets. A checkable Close failure permits a return read while
holding review actions. Current-state view/highlight/theme
Refresh has its own generations, not a sticky original-outcome fence; current state
does not prove an old effect settled. Folder edits/clear/mount/recent changes retire
older local admission replies; only one native picker stays owned. Check never mutates.
A session the task did not have when Close was pressed ends that Close's text and hold: a
start that wins shows as itself, and Close can be used again.

A fixed unknown review does not prevent separately canceling the exact live execution
unless Cancel itself was unknown; retain both warnings/attempts and do not repeat
unknown Cancel. Explicit Close after a fixed review/control error still needs the
exact native task/session and cannot resolve the old outcome. Unknown start,
execution admission, release and Close remain fenced; disabled Close explains why.
Retained execution-admission guidance survives review reconstruction until proof of
the run (its listed execution ID, including during Verify, or a Plan read
naming it) settles the admission as accepted. Its Check and fence then go.
An obsolete open confirmation closes without submitting or canceling.

If the desktop cannot confirm the Execute save, keep the review read-only
and show the direction to reopen NamiSync. A fresh task list with no
execution cannot clear that uncertainty.

### Retained execution and issue presentation

Normal completion retains file lists, item and phase status for read-only review;
successful copied scope may be ordinarily verified after release. Non-stopping
degradation keeps review with independent issue axes, without resume/item retry.
Canceled/abnormal retained truth does not imply restart/domain retry. One coherent
bounded Plan window supplies execution header/rows; bursts coalesce selected-window
reads, hidden tasks retain summary rather than full browser results.

Execution row lifecycle, automatic verification, stored evidence, recording and
audit remain independent. A copy awaiting its verification is Pending, not verified;
settled verification cannot restart the copy lifecycle. Aggregate capacity yellow
needs exact retained result proof; an individual capacity-failed row independently
says Failed in yellow. Mixed/unknown/generic failure stays red, with no hidden
integrity/recording/audit failure. Location-only trash text claims neither existence,
total nor purge; richer typed I/O reasons remain later work.

#### Status card and Details layout

Status title and primary action share one row even at native minimum; active
controls may wrap to the next. Facts/status occupy two logical caption/secondary
lines left of Details and wrap long advice rather than tooltip/truncate it. Progress
follows. Status/table top inset is 16 px, status bar 8 px, rail bar 4 px. Natural-height cards leave remaining default/larger viewport
space to the scrolling table.

The card (`review_status.js`) orders title, then the page's own actions, Pause/Resume
and Cancel, then its primary actions and two outcome controls: Check outcome for a
lost request outcome and Reload view when a view response is lost, which the
status line names: "View response unavailable. Select Reload view to retry."
A failed view change first rereads the review by itself; this shows only if that
read fails too, and the search that was sent is not sent again.
Both can show at once. A lost control outcome's recovery message replaces only
that control's own request message (Pause requested…); other messages, such as
a lost view response, stay. Without a Plan review, Check follows the task
command even if the page also offers Reload. A refusal received while
unloaded stays on the card until the next review can display it. With a
loaded review, Plan's one retry handler serves both controls, so
Plan offers one, named by what that handler does first: it checks a lost control
outcome (an independent Cancel's once the review's own outcome is fixed), then
reloads a view awaiting reload, then checks the review's own outcome, and
otherwise an independent Cancel's. The status line names only that visible
step: while Reload view comes first, a checkable outcome's Check guidance waits
until the reload completes, and a fixed outcome's warning shows beside the
message that directs to Reload view. Reload has its own review slot. Page
notices, control replies and lifecycle updates leave that direction available
until its underlying view condition clears. The
status line is a polite live region; a view change reads "Updating view…". With no search or filter match the table
reads "No items match this view."; the page supplies its empty text otherwise
(Plan is empty).

Before execution show selection/required space/planning issues; during work show
phase/items/percent/rate/ETA; terminal facts replace stale Plan claims. Unknowns
stay unavailable. Details starts collapsed per app launch, with one nonpersisted
visibility choice across Plan/Inventory/tasks/Settings; visibility never shares facts.
Optional right column spans Setup/status/table, capped 20 rem/40%, restoring width
when hidden. Global/item cards scroll independently with 1:2 height allocation and
minimum-height chain. Recovery/Gap guidance stays central when Details is hidden.

Global Details contains current diagnostics/action messages, nonzero action counts,
issues/omissions and location-only trash. Highlighted item Details uses action/reason
first, then actual operation/recording, separate automatic/current evidence, full
paths/digests and applicable metadata. Planned and execution detail loading/failure
remain independent. Neutral fact labels use tertiary text; local display/time
formatting never alters exact stored facts. Hiding Details that held focus moves
focus as [Shared review behavior](#shared-review-behavior) states.

Plan and Inventory build Details from `review_details.js`: regions with the
constant names "Task details" and "Item details". A missing detail value reads
"Unavailable" and a missing table cell "—"; notices and move group labels leave
item cells blank.

During Sync execution, Baseline, Verify and Rebaseline, the visible window
and open item details show newly stored or replaced checksums. Progress
refreshes the window. A ten-second timer also checks an unchanged window
and open details, including during Pause. The target is 30 seconds
from commit for a continuously visible row. Scroll and Follow keep their
positions. A focused item outside the window can use one additional row.
Only the ledger supplies a digest. An unsuccessful write cannot replace it.

The item pane always exists, reading "Highlight an item to see its details.";
click does not reopen a deliberately collapsed pane. Paths/digests use full-width
rows, other metadata 1:1.5 label/value columns with thin neutral group dividers.
Inventory file groups are presence, path, checksum/observation/result/recording,
attested facts, observed facts, dates; applicable missing/acknowledged/reappeared/
unsupported/invalidation facts remain. Folders put path before scope/object facts,
omit observed size/file-verification facts, and show folder advisory only with
eligible visibility actions. Only reviewed source observations supply operation
source paths; never infer them for target-only/structural/prior/unsupported subjects.
No ordinary operation ID, sticky shaded title, per-row Details/Close or reserved
empty diagnostics strip. Fold keeps view/selection/highlight/scroll and essential
issue/Gap/degradation guidance. Terminal time is matching-session local completion
plus nonnegative full-precision elapsed; invalid/null timing is omitted, overlapping
errors never summed. Every ended view states it, worded by how the session ended
(`completionText`, `endedOutcome` in
`task_status.js`): the execution's terminal line, Plan's settled Execute and linked
Verify facts, and the Integrity status facts of an ended session that started. A view
of one phase that ended another way reads that phase's status, then Ended. A
sync execution's linked verification titles the Integrity pane with its outcome
(`linkedVerifyOutcome`), as on Plan's linked Verify view. UI dates use local `yyyy-MM-DD HH:mm` consistently for rows,
hover, completion and detail, without changing machine/diagnostic values.

Retention exhaustion directs Close/wait for retry-state expiry; population refusal
directs narrower roots or scan/preflight repair. Initial refusal has no partial
tree; replacement refusal keeps the prior complete one. Never browser-cache a
full result or transient operation hashes; BRIDGE/DEFENSE own exact hard walls.

### Execution admission and Plan again

Creating Plan/Inventory immediately shows review shell: Checking folders then
Planning/Scanning, indeterminate bar, blank table until complete publication.
Filters/actions stay unavailable. Submitted path is context, not admission evidence;
refusal, or canceling the folder check, returns Setup. Delayed start retains Check; fixed unknown stops animation
while retaining fence. A session a task list names later supplies the title in place of Outcome unknown;
the fence and its guidance stay. Ready unexecuted Plan stays idle, not fabricated readiness.

Execute needs commitment, dependency-closed selection and fresh preflight. One the
user canceled before it started reads Execution canceled. Any other unrun or refused
one displays Execution did not start. Both retain committed review; a refusal adds fixed
actionable guidance rather than raw paths/exceptions. That guidance ends in "select
Retry" where Retry is offered, otherwise "restart task with Plan Again", as when the
review was refused before Execute; a full target reads "Free target space, then select
Retry." the same way, and the card says "Retry is available." or "Plan again is
available." Reviewed-negative refusal
gets guidance without commitment. Only failed admission restores editable selection;
preflight rejection after admission does not. Once admission is accepted, the page
treats the shown selection as committed and never offers or requests Execute or a
selection change again, even while a failed refresh still shows the
pre-execution review. Pre-execution/queued capacity refusal
keeps task without execution/retry/automatic Close; planner population refusal may
have no Plan, review-preflight refusal may keep a complete negative Plan.

**See what’s using target space** opens a [Storage scan](INTERFACES.md#storage-scans)
when Plan reports insufficient space at preflight or execution, including
mixed failures. The link leaves severity, Retry and Plan Again unchanged.
It stays disabled during task creation, batch submission or pending close.

Plan Again freshly resolves reviewed identities/current ambiguity, creates a new
task with frozen options/default selection and no copied authorization. Changed Setup
goes through Edit setup, in the task's place; no background replan/execute-anyway/autocommit. Keep old
review until new task adopted; select new only if user did not navigate elsewhere.
Original Plan identity/details/Follow/viewport remain while auxiliary activity owns
current status. Pane changes retire navigation reads; old replies cannot cross panes.

### Ordinary copied-file and selected Verify

After original release, Integrity opens existing target ledger without scan/hash.
Verify copied starts ordinary scan/Verify on server-derived successful-copy scope,
can repeat with a new command after partial or linked work, and never changes
checkboxes or original results. Empty scope starts nothing. Confirmed zero successes
keeps button visible/disabled with selected-Verify guidance; unavailable summary is
not an empty scope or a new readiness authority. After an automatic Verify that was
canceled or ended incomplete, the status says "Select Verify copied to check the
copied files." while that button is enabled; one that finished, also with a
mismatch, names no rerun.

Verify selected uses complete nonempty server selection, never automatic. Ordinary
Baseline/Rebaseline also use selected files; no separate linked/copied-scope baseline
button ships despite infrastructure support. Both Verify scopes share current
session controls/latest ordinary result, not original execution controls/results.
Refresh does not warn about forfeiting the retired one-shot exact action. Missing
evidence may become Baseline created, never Verified; raw verification-incomplete
classification, recording/audit issues, missing/unsupported rows and scan warnings
remain. Later scan evidence may supersede display without rewriting originals.

An ended run (baseline, Verify, rebaseline, inventory scan or sync execution) has
one statement, `endedRunStatement` in `task_status.js`: its title, tone, degraded
item recording and audit warnings whatever its headline, and what it did. The
headline stays the classifier's. The integrity card, Plan's card in every
terminal view, the rail and the [History page](#history-page) (which asks for
it without actions) place that statement and do not decide by kind or
view whether to state its warnings; a run with a warning never takes the
completed or the canceled tone. A canceled check keeps what it had found: after a
mismatch it reads Verification needs review, and otherwise names a checked file that
had been modified or was missing. The rail and History name cancellation
after a mismatch. The Integrity card gives only the title. The rail shows
short warnings below the headline without repeating it. The tooltip
keeps the full text. A run that completed
and degraded only in recording or audit (headline degraded) is titled by what
happened, such as Verification completed, in the degraded tone; only a
verification that was incomplete reads incomplete. A Verify that created
baselines reads Baseline created and says so whatever its axes. A paused run's
progress facts omit the activity label its title already names. Global Details add the run's recording and audit axes and task-wide recording
issues beside the scan facts, worded by `recordingAxes` and `recordingIssues`,
the same owners as Plan's execution Details.

Before its result, a running or paused integrity run or sync execution whose
audit degraded says so in the same audit words: the integrity status card and
Plan's status line lead with the full sentence, and the rail line with the
short form ahead of its progress (the tooltip keeps the full text). All three
read the snapshot's `live_audit_degraded` through the digest's `liveWarnings`
in `task_status.js`; [BRIDGE](BRIDGE.md#authoritative-task-snapshots) owns
when it is set. The warning is advisory and changes no title, tone or control.
Once the terminal state is seen it is gone, and the result's own warnings above
take over. The CLI states the degraded audit only in its result.

### Inventory review and stored evidence

Inventory is a separate bounded projection, not a Plan mode. Frozen Setup/status/
table align visually; standalone switch selects Integrity and disables Sync. Current
ledger evidence, latest ordinary overlay and actual scan publication have distinct
identities. No view/selection/Refresh silently hashes or creates baseline evidence.

Presence shows current integrity progress, then the kept ordinary run's results,
then ledger state. The kept run is the window's `integrity` context, the run's
own dated account, never current evidence; its lifetime and path rule belong to
[BRIDGE](BRIDGE.md#implemented-command-map). Once a later scan is published, rows
adopt current ledger facts for all of the run's results except those it could
not record. A run that ended failed, canceled or refused keeps only error/canceled
results in Presence, also while a later Refresh is pending or failed; its other
results account for the run, not current attestation (the ledger may have been
replaced), so rows show ledger state and Details mark the run outcome. A result the
run could not record (recording not ok) is the exception, in a completed run too:
the ledger never received it, so its row shows the run's result marked Not recorded
(the shared `NOT_RECORDED` in `task_status.js`) rather than older ledger evidence,
also after a later scan, until the run is retired. The finding describes the file
as the run saw it: once a later scan shows the row Missing, or Modified where the
run's Verified or Mismatch result required metadata matching its baseline, the
row shows that current state and Details keep the finding as the last run's. It is
still the run's view, and a view rebuilt from a replaced
ledger drops it. A running
item is not yet marked. The released context's outcome decides; before release,
the run's own terminal state.
While a later session follows a kept run, its finding and today's ledger state are
two truths from different times: Details name the finding, and the run's axes
with its outcome, as the last run's with its end time (Last verification, ended
...), and the card's title names the current session while its status attributes
the kept run's warnings in the same words. `lastRunLabel` and `endedRunStatement`
in `task_status.js` own that wording. While an integrity run is current, only its
own context stands; an earlier run's late window does not replace it.
Mismatch wins over Reappeared, then Verified/Modified/Unverified; Reappeared
alone proves no verification. Missing/unsupported/error stay explicit, ordinary
present folders green Present, rowless folders blank, scan notices neutral Notice.
Known progress uses inline bar, unknown text; settle exact current result even if
zero outcomes, repairing gaps rather than leaving rows pending.

Warnings are outside action/selection and folder rollup populations. Folder Size
is complete file bytes with own object facts in tooltip/Details; overflow is
unavailable, never clamped. Acknowledged rows remain in authoritative totals even
when hidden. Complete evidence/digests and partial/omission qualifications stay in
Details/tooltips; compact Notes carries acknowledgement, warning and size qualifiers.
Forced-color text inherits HighlightText without erasing Presence/checkbox cues.

#### Inventory controls and Details

Toolbar order: square Arrow Clockwise Refresh, Baseline split button, accented
Verify. Baseline runs directly; same-width/leading-edge dropdown offers Rebaseline
with shared menu keyboard/currentness/dismissal/focus rules. Root region keeps
Plan's two-line minimum while showing one real root. Status paragraph describes
loading/action/gap/recovery and scoped/incomplete/previous publication without
repeating rollups. Complete/hidden selection counts and scan scope live in Task
details; visible row count is not another inventory total. Shared bar stays visible,
unknown totals indeterminate, terminal stops without invented percentage.

Details shares disclosure/layout. Fact labels are tertiary; omit repeated status/
file total, redundant target path/algorithm/observed-kind/current-ledger headings.
Keep full baseline digest/attested metadata/Last verified and applicable abnormal
dates/reasons. Leading file status adopts newer same-owner windows; an older
report of the same run says Previous, a run a later session follows its last-run
name. Folder Details has path/object/scope totals and nonzero
missing/acknowledged counts, no verification fields. Acknowledge/Restore follows
facts, with compact folder-scope advisory and complete server-owned scope.

Click/Enter and accepted keyboard highlight read exact detail, including off-window
navigation. Domain rows read fresh ledger evidence; synthetic folders/notices use
published facts labeled Path at scan time. Join supplied paths to publication root
for display only; missing root keeps relative text, null notice path stays unavailable.
Task/view/Close retires detail before late replies. Refresh rereads surviving focus
under new view without stealing focus or reviving an old result.

#### Refresh and missing visibility

Refresh selected is file/folder context action, usable with Details hidden; notices
offer none. Folder scope includes hidden/off-window descendants. Acknowledge hides
missing subjects from default matches and unticks them; Restore reverses
acknowledgement, not files, and does not tick them again.
Visibility needs confirmed current publication/released-session eligibility; a
currently missing domain folder qualifies on its own presence, not its descendants.

Uncertain delivery retains Check outcome through navigation. Show actual
applied/noop/stale/conflict counts on completion. Say when nothing changed,
and direct users to check missing items before retrying an unconfirmed commit.
Failed/pending Refresh
keeps prior complete publication with its producing scope. Current scan/status and
published scope are separately labeled: whole location, exact item, recursive folder
or selected items. Scoped completion/counts do not claim other items rescanned;
notices belong only to that scan. Selecting/changing view cannot revive older results.

Explicit delayed/stale/failed read offers Reload view, reading current
publication without new scan; ordinary loading/progress/info does not. Authoritative
replacement clears recovery. Refused Refresh with retained old publication/no
current detail directs reconnect/check location then Refresh inventory. Recovery
buttons live in top action row, preserve exact command semantics and do not move
DOM focus.

### Integrity operation semantics

Baseline missing evidence only; Verify compares existing evidence or creates an
initial baseline without claiming verification. Rebaseline freshly hashes and
conditionally replaces/creates even matching/null evidence, clearing verification
freshness. Nonempty complete server selection and revision-bound blocking count/
scope confirmation are required, including all-null/mixed sets; Cancel changes
nothing. Request/view change invalidates consent. [VERIFIER](VERIFIER.md#accepted-standalone-operation-policy)
owns exact outcomes/deferred compare-and-accept. Current ordinary controls target
only that exact activity, with original-command Check and no replay. Scan scope/
counts continue describing the actual published scan, not an integrity activity.

### Context menus

Right-click targets the pointed row without changing execution selection or loading
Details; Shift+F10/Menu targets the active row in Plan and Inventory. Show details
opens that exact row; Plan selection/Expand/Collapse reuse server scope. Committed,
disabled/info Plan rows offer no selection; Inventory uses checkboxes, never context
selection. Domain file/folder rows offer Refresh selected; eligible missing/acknowledged
rows offer missing visibility, notices Details only. Opening never dispatches.

Menu currency binds nominated row, view/publication and action/session; same-row
highlight repaint alone need not dismiss, lost row/changed view does. Plan's menu
survives an execution tick that replaces the window while its row, selection,
expansion and kind hold; a menu that reconcile closes while holding focus returns
it to its owner: a row menu to the list, a baseline menu to its trigger. Stale/pending/
closing/replaced owners cannot act. Owned gestures suppress browser menu, including
its Menu-key follow-up. Popup stays in viewport/work area, arrows/Home/End navigate,
Escape restores current invoker, Tab dismisses and continues. Outside/focus loss,
resize/replace/dispose dismiss without stealing focus. A scroll is the user's
only by its input: a wheel outside the menu dismisses it, returning focus to
its owner if the menu held it, and a scroll bar, touch or middle click dismiss
it as outside pointers; any other scroll, such as Follow's, keeps it open and
moves it with its anchor (a pointer-opened menu at its offset from the row),
pinned at the panel's edge while the row is out of view. A menu whose anchor
the page removed or replaced closes on the next scroll or render as reconcile
does. Pointer may preserve
partly visible-row scroll; keyboard uses current active authority.

## Presentation and responsiveness

The Python snapshot/reducer owns authoritative phase, counts, nominal active item,
display high-water and rate/ETA; BRIDGE owns scalar/event validation and cadence.
The browser formats facts, never parses diagnostics for status or derives identity
from path. Reliable item/terminal delivery stays distinct from lossy progress;
ordinary sequence holes/coalescing do not imply Gap or recovery.

Phase aggregate bytes drive percent, with known byte-free item-count fallback;
unknown totals remain indeterminate and zero/zero is not success. Settled items
are distinct from active ordinal. Row bar uses matching nominal item/attempt bytes,
not aggregate percent, and terminal outcome retires decoration. Verify cannot turn
a completed copy back into Copying. Within phase/item retain displayed high-water
through valid retry/pause/hidden return; new phase/item, Gap or retirement resets
the domain. Raw attempt counters may restart; held/100% never asserts success.

One five-second time-weighted EMA serves rate/phase ETA (`alpha = 1-exp(-dt/5s)`),
seeded by valid positive monotonic sample intervals at adapter-sink acceptance,
independent of page reads and repaint. Exact byte subtraction precedes approximate
ratio conversion. Unknown total or zero rate means unavailable ETA; rate may still
exist. Item handoff retains aggregate sampling; pause/resume, same-item retry or
budget change restarts it; phase/session/Gap/terminal retires it. Invalid samples
clear estimates with diagnostic feedback without blocking reliable final truth.
Equal/backward sample time rebases and leaves estimate unavailable until a positive
interval, without rejecting otherwise valid progress. Sample only newly accepted
Progress, not outcome updates carrying old Progress; navigation adopts current
estimates rather than starting another history.
No second history/filter, background timer, per-item rate, SLO or device-speed claim.

`task_status.js` is the one browser formatter of these facts for the Plan card,
the Inventory card and the rail detail (`progressFacts`, `railProgressFacts`);
each part is omitted while the reducer leaves it unavailable.

Show rate in bytes/second and phase-only time **remaining**. Round up whole seconds:
seconds below a minute; minutes+seconds through three minutes; whole minutes above
three; hours+whole minutes from an hour. Omit zero units except 0 seconds remaining.
Do not predict later Verify time from Execute. Retry catch-up may show zero rate;
verifier budget may grow. Pipeline diagnostics are separate developer observations.

Use accessible text/non-color cues, stable layout and complete elided-path labels.
Empty/unavailable/ambiguous/blocked/failure feedback names the next action. Installed
acceptance exercises native keyboard/accessibility, 200% zoom, forced colors,
reduced motion, layout-safe hostile names, exact bounded rows/identity, material
and focus/scroll ownership. Gallery-only/source-only/DOM-only evidence does not
prove native input, compositor pixels or the unresolved physical-wheel/label-blur
reports. TESTS owns exact scenario mechanics; performance observations remain separate.

History's retained details are neither replay, resume nor fallback for missing task
artifacts; Open in Setup re-enters only a sync run's folders. No task review
depends on that page.

## Acceptance criteria

- A desktop request produces the same facade call, primitive views, result
  classification, and mandatory sync review as the CLI. Console entry points
  remain CLI-only, the GUI entry point retains no console, and an explicit CLI
  subprocess imports no pywebview module.
- The app starts only with Edge Chromium/WebView2, blocks external navigation
  and popups, rejects off-origin dispatch, and transports no application data
  through executable JavaScript text.
- Missing WebView2 is refused before pywebview initialization without writing
  fallback browser settings to HKCU. From the packaged page,
  `window.open('https://example.invalid/')` neither launches the system browser
  nor replaces the document, and the bridge remains usable afterward.
- File logging and the deterministic WebView2 storage path are configured before
  pywebview import. An injected headed-test root receives every local artifact
  and leaves the real per-user directories (`NamiSync` and
  `NamiSync-Development`) untouched.
- The host reduces ordered events even while the page is busy. The page
  shows the latest state and any gaps, releases presented results without disposing of their
  reviewed tasks, and closes all remaining observations on explicit close or
  app shutdown.
- Repeated task create/plan-only-close, terminal-close, and busy-cancel-close
  cycles release all process-local task artifacts and keep service, runtime,
  bridge, and adapter maps bounded while retained history remains readable.
- Hostile filenames remain structured raw data. Filesystem labels render as
  inert text with exact visible layout-control markers and bidi isolation,
  never HTML or executable content; generic Unicode and identity stay exact.
- Plan and inventory consume facade views only and remain semantically separate;
  Setup reads defaults but commits no global setting, and UI cosmetics never
  change a plan's captured options. Settings and the History page cannot
  be a hidden dependency of task review.
- Busy, pausing, paused, canceled, refused, partial, degraded, mismatch, and compound
  verification outcomes are truthful and distinguishable without parsing
  strings or inferring status from bytes.
- Tests cover destructive-confirmation gating, location ambiguity, opaque-id authority,
  duplicate/out-of-order bridge responses, event-gap recovery, context target
  selection, process-local restart limits, and one-instance behavior.
- Setup and task-review headed evidence covers editable typed/picker/recent
  admission, serial multi-pair behavior, immutable plan review, bounded
  same-document re-observation, stale-response suppression, admission rollback versus retained
  preflight refusal, reviewed-
  identity Plan again, and action-guiding refusal/close states.
- Plan and inventory headed evidence proves server-owned hierarchy, accessible
  grouping, independent evidence/result axes, confirmation-gated rebaseline,
  ordinary copied-file Verify with separate original/current results, and
  no browser-retained full result.
- Exact target contracts and gates remain in
  [BRIDGE.md](BRIDGE.md), delivery coverage in
  the archived [M1 register](obsolete/M1_REGISTER.md), and test-scope policy in
  [TESTS.md](TESTS.md).
