# FM-1 panel contract

Both surfaces stay useful. A shortcut on the FM-1 may open the same underlying editor as a Rhythm button, but it does not take that button away. A page change never changes the selected track, starts transport, changes a saved parameter, or interrupts held notes by itself. Show the target slot and distinguish a local edit from a Rhythm-owned operation.

| FM-1 control | Intended action | Current native behavior / gap |
| --- | --- | --- |
| FX | Open effects for the selected slot; change only that slot. Expose stereo master and Rhythm Grid FX separately. | Opens the FM-1 Chorus page; current control and routing are engine-specific. No shared per-slot effect rack. Label unsupported routing rather than applying a global effect. |
| SEL press / turn | Confirm highlighted action / move within the current editor. | Contextual; preserve crop confirmation and engine selection. |
| ENV | Envelope on the selected engine; no hidden interface-mode change on a tap. | Short tap steps FM Decay on FM. Hold alone toggles USB host/device; make that available under Settings before migrating the shortcut. |
| LFO | Open modulation for the selected engine; show rate/depth and supported destinations. | No general panel action. Avoid assigning an unrelated parameter just to make the button respond. |
| EDIT | Open the selected sound/sample editor. | Opens the pack/file browser or drum replacement. Keep that workflow reachable inside the relevant editor. |
| GLO tap | Open/close the same mixer as Rhythm Mixer, including when no project is following. | Implemented in the native simulator. Short GLO and Rhythm Mixer share the overlay; short GLO works before you link a rack. |
| GLO hold | Open FM-1 Settings, without also opening the mixer; keep Wireless Display and USB mode explicit inside Settings. | Implemented in the native simulator: Settings contains both controls and HOME returns without moving the editor. Physical verification is pending. |
| HOME | Return to the main instrument/slot overview without losing edits. | Returns to the synth page. |
| SAVE | Save or offer the current item's save action for the correct owner. | Resample offer or crop-save flow; project ownership and safe writes remain separate. |
| ARP | Open a dedicated arpeggiator for the selected playable synth; opening the page must not change mode. | On Bass, tap cycles Off/Up/Down/Up-Down immediately; elsewhere it does not open a page. |
| SEQ | Open the real step or note editor for the selected slot and retain transport, page and step. | Sequence context is currently received from the Rhythm/bridge; SEQ usually returns to synth or acts as a sample-browser Back action. Give Back an explicit replacement before removing that use. |
| PLAY | Start/stop the shared transport where connected; in a clearly labeled audition context, play the preview. | Transport gestures exist in supported views; browser/resample audition is contextual. |
| REC | Arm or finish the selected recorder, with armed and recording states separate. | Supports live phrase or resample by context. Keep the REC+PLAY combo independent. |
| OCT− / OCT+ | Shift only the key range and release old pitches at their original octave. | Native octave adjustment exists. |
| K1 / K2 | Edit the visible, labeled controls for the current view; don’t edit another lane. | Implemented per engine/page with additional knob and parameter-lock work already claimed. |

## Native delivery order

1. **Implemented; physical bench pending.** Preserve the shared mixer and split tap from hold. Confirm a tap opens Mixer, hold opens Settings exactly once, release after a hold does not toggle Mixer, and Rhythm Mixer still opens the same panel. Verify no transport restart or held-note cut.
2. Hook SEQ to the current slot without inventing a second transport. Enter and exit without changing clips; edit one hit/note and verify that the other slot, bar and play position stay intact. Preserve offline last-snapshot labeling when the bridge is absent.
3. Give ARP its own page, using the existing Bass arp as the first native engine. Verify opening is neutral, mode works on held notes, release is clean, then extend the note-input layer to other synths where tested.
4. Add track FX and modulation only where the selected engine has a real supported path. Test two sounding tracks and prove the untouched track's audio and settings do not change. Keep Rhythm Grid FX on the mix and leave its buttons working.
5. Complete the rest of the matrix and publish physical verification steps; do not infer hardware behavior from the browser prototype.

The first browser slice exercises the workflow without changing firmware or installing on either instrument. Native work that touches firmware/app.c must coordinate with the active Visualizer and encoder work.
