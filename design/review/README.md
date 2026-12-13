# Drum editor design review at 240 × 240

Claude Code, 12 December 2026. This answers the roadmap's first assignment. The test question is: can a musician tell what they are hearing, which knob moves each marker, and which pad will receive the edit?

Every frame below is drawn at the FM-1's native 240 × 240 with the firmware's Barlow sizes by [`render_review.py`](render_review.py). **Before** redraws `cb_editor_screen()` and `cb_editor_plot()` from [`firmware/app.c`](../../firmware/app.c) with the same coordinates and colours. **After** is the proposal. Each pair uses the same sample, filename and marker positions. Open [`contact-sheet.png`](contact-sheet.png) to see every pair side by side at 2×. Run `python design/review/render_review.py` to redraw them.

No firmware was changed. The DSP, flashing and the user's project are outside this review.

## Verdict

The current screen meets most of the panel brief. The colour roles are right: blue trim, violet loop, mint waveform. The trim and loop markers have different shapes, so they stay distinct when they coincide. The weak points are knowing **where** a marker sits and **what Save will overwrite**. Three of the changes below make a gesture easier. The rest are clean-up.

| # | Change | Gesture it makes easier | Frames |
| --- | --- | --- | --- |
| 1 | Under each knob label, show that marker's own position (`K1 In / 0 ms`, `K2 Out / 407 ms`). Dim the value of the marker that did not move last. | **Finding the attack.** Today the only number is the length of the selection. Turning K1 changes that length by an amount you have to work out yourself, and fine moves (PLAY held, 1/16383 of the file) do not move the marker on screen at all. | 1, 2, 6b |
| 2 | When the trim window is under 15% of the file, zoom the plot to the window ± half its width. Add a `ZOOM` tag and a strip at the bottom showing where the view sits in the file. | **Trimming a short hit.** A 30 ms click in a 2 s file is 3 of 224 pixels today, and its trim window is 11. Zoomed, the decay fills the plot and you can see a clipped onset (6b: In at 804 ms cuts the first 4 ms). | 6, 6b |
| 3 | Save-to-pad names what it replaces (`Pad 3 replaces 10_LO-FI TOM MID`). An 8-pad map in kit colours fills the destination. If the destination is the source pad, a warning appears. | **Saving without overwriting by accident.** The destination starts on the source pad (`cb_destination=cb_drum_track`), so one SEL press replaces the sound you are editing. Today the screen only says `Pad 3`. | 3, 3b |
| 4 | Put `TRIM  LOOP` tabs in the header and underline the active one. Draw the active marker pair 2 px wide and the inactive pair dimmed. Keep the loop flags visible on the Trim page as well. | Knowing which pair K1/K2 will move without reading the label. A trim change never moves loop flags you can't see. | 1, 2, 5 |
| 5 | Shade the loop body violet on the Loop page. | Seeing the sustained region at a glance, not only its two ends. | 2, 5 |
| 6 | Hide `.WAV` and shorten long names in the **middle**. | Telling `…VARIANT_03` from `…VARIANT_04`. Today the end of the name is cut off, which is the part that tells them apart. | 4 |
| 7 | Hide the markers until audio is loaded. Show a progress bar while loading. When empty, say `No audio in RAM` and point to PLAY. | Today the brackets sit on a flat line while loading, and the empty state looks like a silent file. | 7, 8 |
| 8 | Change the hint line to describe playback (`Hold key: plays in, then loops`) and add `PLAY Fine` to the footer. | Discovering fine adjust. Today nothing on screen mentions it. | all |

## Check against the panel brief

| Brief | Today | Proposal |
| --- | --- | --- |
| Cool blue trim, violet loop, mint wave, bright playhead | Yes | Unchanged. The inactive pair is dimmed, never recoloured. |
| Orange/yellow kept out of the focus role | Yes | Amber is used only for the "same pad as source" warning. |
| Shape alone tells coincident markers apart | Yes. Brackets are at the top, flags at the bottom (frame 5). | Kept. Both remain readable with loop = trim. |
| Real filenames at native size | The end of long names is clipped | Middle shortening. 23 px for names that fit, 15 px for long ones. |
| Animation only for time, selection or sound | Yes. The cursor moves only while a key is held. | Unchanged |

## Issues for the owner (not design changes)

- **Save in Loop mode writes only the loop.** In Loop mode the SEL handler sends `a=cb_loop_in, b=cb_loop_out` (app.c, `cb_dest_mode==1`), so the saved WAV starts at Loop in. The user manual documents this ("Loop to save only the sustain region"), so it is intended today. The roadmap's story says "find the attack, set a sustain loop, and save the chosen audio to a kit pad". That reads as a trim that keeps the attack and remembers its loop. Confirm which one you want. Keeping the loop needs a `smpl` chunk in the WAV or loop points in the project (Milestone 1/5). Frame 3's after state says `Save loop to` so the current meaning stays visible either way.
- **Zoom needs finer peaks.** The FM-1 holds 100 overview bins (`cb_drum_peaks[200]`). A zoomed view needs a peak request for the visible range from the bridge (or the RAM audition copy when it is resident). Mockup 6 draws what that request would return.
- **Fine steps are smaller than a pixel** even when zoomed (1/16383 of the file). The ms readout in change 1 is the only feedback, which is why it matters most.

## Not checked

- I have not seen these on the physical panel. Check pixel sharpness, the dim inactive markers and the 12 px footer on the FM-1 itself (**bench**).
- The phone renderer (`firmware/phone-display.h`) and web lab (`web/display.js`) are separate implementations. If the proposal is adopted, they need the same changes.
- Reference comparison: the change list follows the OP-1 Workshop sample editor (numeric readout for the focused marker, zoom near the last-moved marker) and the Octatrack audio editor (visible destination, distinct marker shapes). I read the roadmap's notes on those references, not the PDFs themselves.
