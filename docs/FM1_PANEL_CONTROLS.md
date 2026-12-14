# FM-1 panel contract

Both surfaces stay useful. A shortcut on the FM-1 may open the same underlying editor as a Rhythm button, but it does not take that button away. A page change never changes the selected track, starts transport, changes a saved parameter, or interrupts held notes by itself. Show the target slot and distinguish a local edit from a Rhythm-owned operation.

| FM-1 control | Intended action | Current native behavior / gap |
| --- | --- | --- |
| FX | Open effects for the selected slot; change only that slot. Expose stereo master and Rhythm Grid FX separately. | Opens the FM-1 Chorus page; current control and routing are engine-specific. No shared per-slot effect rack. Label unsupported routing rather than applying a global effect. |
| SEL press / turn | Confirm highlighted action / move within the current editor. | Contextual; preserve crop confirmation and engine selection. On FM and Chord, turning SELECT moves between the two knob pages (see K1 / K2); the press keeps stepping Feedback / Strum. |
| ENV | Envelope on the selected engine; no hidden interface-mode change on a tap. | Short tap steps FM Decay on FM. Hold alone toggles USB host/device; make that available under Settings before migrating the shortcut. |
| LFO | Open modulation for the selected engine; show rate/depth and supported destinations. | Tap: no general panel action yet; keep it for modulation. **Hold 0.6 s alone** opens the local Visualizer (beat, bar and sixteenth from the MIDI clock, `firmware/visualizer-panel.h`); LFO or HOME closes it and returns to the exact page. Knobs and SELECT are ignored while it shows; keys, transport and GLO Mixer keep working. |
| EDIT | Open the selected sound/sample editor. | Opens the pack/file browser or drum replacement. Keep that workflow reachable inside the relevant editor. |
| GLO tap | Open/close the same mixer as Rhythm Mixer, including when no project is following. | Implemented in the native simulator. Short GLO and Rhythm Mixer share the overlay; short GLO works before you link a rack. |
| GLO hold | Open FM-1 Settings, without also opening the mixer; keep Wireless Display and USB mode explicit inside Settings. | Implemented in the native simulator: Settings contains both controls and HOME returns without moving the editor. Physical verification is pending. |
| HOME | Return to the main instrument/slot overview without losing edits. | Returns to the synth page. |
| SAVE | Save or offer the current item's save action for the correct owner. | Resample offer or crop-save flow; project ownership and safe writes remain separate. |
| ARP | Open a dedicated arpeggiator for the selected playable synth; opening the page must not change mode. | Opens the selected Bass lane’s native ARP overlay. Turn SELECT to choose the mode; ARP or HOME returns. Other engines are not edited. |
| SEQ | Open the real step or note editor for the selected slot and retain transport, page and step. | Sequence context is currently received from the Rhythm/bridge; SEQ usually returns to synth or acts as a sample-browser Back action. Give Back an explicit replacement before removing that use. |
| PLAY | Start/stop the shared transport where connected; in a clearly labeled audition context, play the preview. | Transport gestures exist in supported views; browser/resample audition is contextual. |
| REC | Arm or finish the selected recorder, with armed and recording states separate. | Supports live phrase or resample by context. Keep the REC+PLAY combo independent. |
| OCT− / OCT+ | Shift only the key range and release old pitches at their original octave. | Native octave adjustment exists. |
| K1 / K2 | Edit the visible, labeled controls for the current view; don’t edit another lane. | Implemented per engine/page with additional knob and parameter-lock work already claimed. FM and Chord have two knob pages, below. |

## Second knob page: FM and Chord

FM and Chord each have four patch fields and two knobs. Before this, FM Feedback and Decay and Chord Strum had only a five- or four-step key (SEL press, ENV tap) and Chord Tone had nothing ([encoder audit](PARAMETER_LOCKS.md#fm-1-encoders-select-k1-k2-appc-cb_input)).

| Page | Reached by | FM K1 / K2 | Chord K1 / K2 |
| --- | --- | --- | --- |
| 1 (default) | Opening the page; SELECT turned left | Ratio (wraps) / Depth 0–127 | Quality / Voicing |
| 2 | SELECT turned right | Feedback 0–127 / Decay 0–127 | Strum (Off → Slow down) / Tone 0–127 |

**Why SELECT turn.** SELECT turn was unused on both pages, and the panel contract already says turning SELECT moves within the current editor. No free key exists on both pages: ENV tap steps FM Decay and ENV hold is USB mode, LFO tap is kept for modulation and its hold is the Visualizer, and SEL press steps Feedback / Strum. A turn needs no new key, and SEL press, the ENV tap and the ENV hold work as before. SELECT as a plain third control would have covered only one of the two missing fields per engine.

- The K1 label reads **1/2** or **2/2**, so you can see which page the knobs edit. The keycaps are unchanged.
- Turning further in the same direction stays on that page. Every visit to the page starts on page 1, so K1 always means Ratio / Quality when you arrive.
- Every change, on either page and from the keys, sends the whole patch: SysEx 84 for FM, 95 for Chord, as before.
- Flipping the page redraws the page's bands in place. It never erases the LCD (`panel_full_clears` is unchanged; `tests/test_fm_engine.py`, `tests/test_chord_engine.py`).
- An assigned FM or Chord slot's roll (SEQ view) is unchanged; the knob pages exist only on the engine page.

**Owner bench.** On FM: turn SELECT right, turn K1 and listen for clean → buzzy, then K2 for a plucked → sustained modulator; tap ENV and press SEL and check they still step Decay and Feedback; turn SELECT left and check K1 is Ratio again. On Chord: page 2, K1 through the four strums against the drums, K2 Tone dark → bright. With the bridge open, check the bridge shows each change.

## Native delivery order

1. **Implemented; physical bench pending.** Preserve the shared mixer and split tap from hold. Confirm a tap opens Mixer, hold opens Settings exactly once, release after a hold does not toggle Mixer, and Rhythm Mixer still opens the same panel. Verify no transport restart or held-note cut.
2. Hook SEQ to the current slot without inventing a second transport. Enter and exit without changing clips; edit one hit/note and verify that the other slot, bar and play position stay intact. Preserve offline last-snapshot labeling when the bridge is absent.
3. **Bass implemented; physical bench pending.** Verify the two shortcuts and held-note release on the instruments before extending ARP to other synths.
4. Add track FX and modulation only where the selected engine has a real supported path. Test two sounding tracks and prove the untouched track's audio and settings do not change. Keep Rhythm Grid FX on the mix and leave its buttons working.
5. Complete the rest of the matrix and publish physical verification steps; do not infer hardware behavior from the browser prototype.

The first browser slice exercises the workflow without changing firmware or installing on either instrument. Native work that touches firmware/app.c must coordinate with the active Visualizer and encoder work.

## Native SEQ: simulator and entry criteria

**Still open in firmware.** With an assigned Organ selected, a native SEQ tap
currently returns to the synth overview; it does not open the roll. The
browser preview is not evidence of native button routing.

- **Keep the existing exits.** Before repurposing SEQ, give Files and Packs
  a visible Back, and the crop destination prompt a visible Cancel. Back during
  a pending audition/load must reject late PCM. Cancel must leave the trim
  intact and must not issue a write. Once a write was submitted, don't imply
  that going Back cancels it.
- **Open the selected track's existing editor.** Reuse the Rhythm-owned step
  grid for drums and the note roll for synths. Include the slot and current
  project in the request/response contract; the legacy live roll snapshot is
  not slot-addressed. A delayed previous-track snapshot must never become the
  current track's editable grid. When disconnected, label any remembered grid
  as a read-only snapshot, or show that no grid is available.
- **Leave sound and transport alone.** Opening, leaving, or reopening the
  editor must not play, record, release held notes, or switch the selected
  slot. Retain page and step. After opening on track A during playback, edit
  one hit, then switch to B and verify that B's notes and settings are unchanged.

Run the [native regression](../tests/test_panel_seq.py) after building the host:
`python -B -m unittest discover -s tests -p test_panel_seq.py`. It verifies
the current load cancellation, crop cancellation, and held-note/transport
behavior through the real firmware simulator. When replacing the Back or
Cancel gesture, update the button in the replay without weakening the checks.
Add a direct SEQ test that starts on an assigned Organ and opens its roll;
today that probe returns to Home instead. Physical gestures remain owner bench.

## Native ARP: Bass first

The isolated [native overlay](../firmware/bass-arp-panel.h) uses the existing
Bass arpeggiator. It shows **Off / Up / Down / Up-down**, the target slot, and
the existing sixteenth-note rate. Turn SELECT to change mode on that lane.
ARP or HOME returns to the previous view. Opening or closing does not enable
ARP, restart transport, or interrupt held notes. For another engine, show
“Select a Bass track” rather than editing the last Bass lane.

**FM-1:** Press ARP on the selected Bass track or Bass roll. Turn SELECT to
change direction. ARP or HOME returns to the original page. Keys, clock and
transport stay in that view underneath. Pressing ARP on an unsupported engine
shows “Select a Bass track” and does not edit the last Bass lane.

**Rhythm:** With the matching Buddy Grid module and bridge, select a Bass
slot, hold **Mixer** and tap **Note**. This opens the same ARP page on the
FM-1; use its SELECT encoder to change the mode. One chord sends one
slot-addressed request. A stale or non-Bass slot is ignored, and an unsent
request is not replayed. Plain Mixer, plain Note and Mixer+number still work.
The chord is only in Buddy Grid, not stock Rhythm firmware.

**Owner bench:** try FM-1 ARP in Bass while holding a chord. Opening it
must leave the chord and mode alone. Turn SELECT through the four modes and
let go; audio must release normally. Switch to a different slot and confirm
it kept its own mode. Try the Rhythm chord as well as plain Mixer and Note.
Last, try changing modes with both devices playing and confirm the clock
doesn't restart. Follow-on controls for rate, gate and swing should use the
existing clock and be added only after this lane-isolated path is verified.
