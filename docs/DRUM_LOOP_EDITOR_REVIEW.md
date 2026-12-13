# Drum editor review — measurement annex

Read [`design/review/README.md`](../design/review/README.md) first: it holds the review, the eight proposed changes and the before/after frames. This annex is the numbers behind it, plus five implementation constraints the proposal needs and does not yet state. Nothing here asks for a different design.

Sources: [`design/drum-loop-editor.png`](../design/drum-loop-editor.png) probed pixel by pixel; colours and coordinates cross-checked against `firmware/app.c`, `cb_editor_screen()` (704–726) and `cb_editor_plot()` (680–703); font faces from `firmware/build/gen/felucca_font.h` / `platform/fm1-base/tools/gen_font.py`.

## 1. The capture is a framebuffer dump, not a redraw

The PNG is a 240 × 240 device capture quantised to RGB565, so its colours are rounded: the plot panel `10,17,23` reads `8,16,16`, the trim band `17,33,39` reads `16,32,32`, the blue marker `134,200,249` reads `131,202,255`, the mint trace `134,220,211` reads `131,222,213`. Consequences:

- Compare geometry between the capture and `render_review.py` output, never colour — the script draws 24-bit values the panel cannot show.
- Re-capturing the screenshot after the change must come from a build, not from the review script, or the manual will show colours the instrument never displays.

## 2. Type at panel size

| Region | Rows | Cap height | Face | 1.5 in panel | 2.0 in panel |
|---|---|---|---|---|---|
| `SAMPLE / LOOP`, `201 ms` | 7–15 | 9 px | `FONT_XS` 12 px | 1.01 mm | 1.35 mm |
| filename | 23–38 | 12 px | `FONT_B` 15 px as captured; `cb_editor_screen()` tries `FONT_M` 23 px (24 px line, ~17 px cap) first when the name fits | 1.35 mm | 1.80 mm |
| `K1 Loop in   K2 Loop out` | 160–173 | 11 px | `FONT_B` 15 px | 1.24 mm | 1.65 mm |
| `Hold key to hear selection` | 183–196 | 11 px | `FONT_B` 15 px | 1.24 mm | 1.65 mm |
| `SEL Trim  SAVE Loop to pad` | 216–227 | 9 px | `FONT_XS` 12 px | 1.01 mm | 1.35 mm |

The repo does not record the panel's diagonal, which is why both columns are given. At 1.5 in nothing on the page clears 1.8 mm cap height and both footers sit at 1.01 mm; at 2.0 in the filename reaches 1.80 mm and the rest sit at or above it. **This is the single number that decides whether the current footer survives**, and it belongs in the roadmap's documentation debt. Until then, treat the two `FONT_XS` lines as the first thing to shorten or promote to `FONT_B`. Change 8 adds a third action (`PLAY Fine`) to the footer; measured with the same face, that string fits (181 px of 224), so the cost is density at 1.01 mm rather than overflow.

## 3. Contrast, measured

| Pair | Ratio | Where |
|---|---|---|
| blue marker on mint trace | **1.13 : 1** | trim bracket over the waveform, adjacent pixels |
| violet flag on mint trace | **1.37 : 1** | loop flag over the waveform |
| dimmed trim bracket `70,104,130` on panel | **3.22 : 1** | proposal, Loop page |
| dimmed loop flag `92,78,120` on panel | **2.55 : 1** | proposal, Trim page |
| grid line `39,54,61` on panel | **1.48 : 1** | ruler, effectively decorative |
| trim body band `17,33,39` on panel | **1.14 : 1** | the band that marks the trim region |
| dim trace outside trim, `57,76,90` on panel | **2.16 : 1** | tail beyond the trim end |

Three of these change decisions:

- **Change 4 dims with colour alone and drops below the non-text minimum.** A graphical object that carries state wants 3 : 1 (WCAG 1.4.11). The dimmed loop flag is 2.55 : 1 and the dimmed trim bracket is 3.22 : 1. Keep the 2 px / 1 px width difference as the primary cue and lift the dim colours to 4 : 1 or better — for example `98,132,166` for trim and `126,110,160` for loop.
- **The marker/trace separation is hue-only at 1.13 : 1**, so change 4's 2 px active width is load-bearing, not cosmetic. If a marker ever needs to read on top of the trace without the width cue (a thin peak, the zoomed view), outline it in the panel colour so a 1 px gap separates it from the trace.
- **The trim band at 1.14 : 1 is invisible.** The "which audio plays" cue is carried entirely by the trace switching from mint to dim. That works (mint 10.4 : 1 on the band vs dim 2.16 : 1), so do not spend pixels on the band.

## 4. Five constraints for the proposal

1. **No ellipsis glyph.** `platform/fm1-base/tools/gen_font.py` bakes each role over a fixed ASCII range — XS/S/B cover 32–126, T/M/L only 32–95 — and `gfx.c:165` draws anything outside the range as `?`. The `…` that change 6 uses is outside every range, so it will render as a question mark. Use three dots or add U+2026 to the face before the mockup ships as a spec.
2. **Widths in the proposal's own face, so nobody re-measures by eye.** At `FONT_XS` 12 px: the footer today is 141 px, change 8's `SEL  Loop      SAVE  To pad      PLAY  Fine` is 181 px — both fit in 224. At `FONT_B` 15 px the sampler hint is 175 px. At `FONT_M` 23 px a normal name is 161 px, but the long-name test string is 316 px, so middle truncation is mandatory, not optional.
3. **A refused crop has no state.** The manual limits crops to the Rhythm writer's 30 s, and neither the current screen nor the eight proposal frames show the refusal. `docs/BENCH_M1.md` has no row for it either — add `E4: trim or loop a region over 30 s → refused with a reason, nothing written, source untouched`.
4. **Zoom is a protocol change.** The FM-1 holds 100 overview bins (`cb_drum_peaks[200]`), so frame 6's zoomed plot needs a finer peak request per view from the bridge. That is a bridge message, not a renderer change; decide it before Product 1's bench run so the transient case has somewhere to land.
5. **Filenames change case with their length.** `FONT_M` is a capitals-only face (`felucca_font.h`: first 32, last 95) and `gfx.c:163` folds lowercase to uppercase when a face has none. So a name short enough for the 23 px face renders `10_LO-FI TOM MID.WAV`, and the same name one character longer renders `10_Lo-Fi Tom Mid.wav` in the 15 px fallback — the capture is the fallback case. The width test in `cb_editor_screen()` is also taken in the folding face, so it measures capitals while the fallback draws mixed case. Change 6's truncation runs in whichever face wins, so decide the case rule first: either generate the M role with 32–126 (`font_full` in `fm1.toml`), or always draw names in `FONT_B`.

## 5. Checked and correct

The review's dimming rule is implemented correctly: `render_review.py:205–207` leaves the marker that moved last white and dims the other one, which matches the intent in change 1. Do not "fix" it.

## 6. Still needs the panel

- Cap heights and the two `FONT_XS` footers at arm's length in room light.
- Whether a 1 px marker at 1.13 : 1 against the trace is findable at all, or whether the width cue must be permanent rather than active-only.
- The dimmed inactive pair in both modes (`3.22 : 1` / `2.55 : 1` as drawn).
