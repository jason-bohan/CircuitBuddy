# FM-1 panel contract

Both surfaces stay useful. A shortcut on the FM-1 may open the same underlying editor as a Rhythm button, but it does not take that button away. A page change never changes the selected track, starts transport, changes a saved parameter, or interrupts held notes by itself. Show the target slot and distinguish a local edit from a Rhythm-owned operation.

| FM-1 control | Intended action | Current native behavior / gap |
| --- | --- | --- |
| FX | Open effects for the selected slot; change only that slot. Expose stereo master and Rhythm Grid FX separately. | Opens the FM-1 Chorus page; current control and routing are engine-specific. No shared per-slot effect rack. Label unsupported routing rather than applying a global effect. |
| SEL press / turn | Confirm highlighted action / move within the current editor. | Contextual; preserve crop confirmation and engine selection. On FM and Chord, turning SELECT moves between the two knob pages (see K1 / K2); the press keeps stepping Feedback / Strum. On Bass, turning SELECT steps five knob pages ([BASS_ENGINE.md](BASS_ENGINE.md#controls)); the press keeps toggling Mono / Poly. |
| ENV | Envelope on the selected engine; no hidden interface-mode change on a tap. | Short tap steps FM Decay on FM. Hold alone toggles USB host/device; make that available under Settings before migrating the shortcut. |
| LFO | Open modulation for the selected engine; show rate/depth and supported destinations. | Tap: no general panel action yet; keep it for modulation. **On the WTS page, with an FM-1 key held,** pressing LFO is [Tape Drag](#tape-drag-on-wts): the WTS notes bend down while it is held. **Hold 0.6 s alone** opens the local Visualizer (beat, bar and sixteenth from the MIDI clock, `firmware/visualizer-panel.h`); LFO or HOME closes it and returns to the exact page. Knobs and SELECT are ignored while it shows; keys, transport and GLO Mixer keep working. |
| EDIT | Open the selected sound/sample editor. | Opens the pack/file browser or drum replacement. Keep that workflow reachable inside the relevant editor. |
| GLO tap | Open/close the same mixer as Rhythm Mixer, including when no project is following. | Implemented in the native simulator. Short GLO and Rhythm Mixer share the overlay; short GLO works before you link a rack. Opening Mixer dismisses Track FX, so closing Mixer returns to the underlying editor. A long GLO Settings visit still returns to the panel it came from. |
| GLO hold | Open FM-1 Settings, without also opening the mixer; keep Wireless Display, USB mode and Output Boost explicit inside Settings. | Implemented in the native simulator: Settings contains the three controls and HOME returns without moving the editor. Output Boost steps 0/+3/+6/+9/+12 dB on SEL, then a soft clip ([test](../tests/firmware/test_master_mixer.py), [soft clip](../tests/firmware/mixer_levels_test.c)). Physical verification is pending (bench 1.23). |
| HOME | Return to the main instrument/slot overview without losing edits. | Returns to the synth page. |
| SAVE | Save or offer the current item's save action for the correct owner. | Resample offer or crop-save flow; project ownership and safe writes remain separate. With the Rhythm on the FM-1's USB host port, Resample SAVE picks New slot or an earlier `CB Take` (SELECT), and a second SAVE writes it to the card (#669). |
| ARP | Open the arpeggiator for the selected playable synth. | Turn SELECT for Off, Up, Down or Up/down. ARP or HOME returns. Each synth slot remembers its own direction. |
| SEQ | Open the real step or note editor for the selected slot and retain transport, page and step. | Sequence context is currently received from the Rhythm/bridge; SEQ usually returns to synth or acts as a sample-browser Back action. Give Back an explicit replacement before removing that use. |
| PLAY | Start/stop the shared transport where connected; in a clearly labeled audition context, play the preview. | Transport gestures exist in supported views; browser/resample audition is contextual. |
| REC | Arm or finish the selected recorder, with armed and recording states separate. | Supports live phrase or resample by context. Keep the REC+PLAY combo independent. **Hold 0.6 s alone** on a synth track (WTS on the HOME page, Organ, Bass, or a roll) undoes that track's last take at the next bar line ([below](#undo-the-last-take)). |
| OCT− / OCT+ | Shift only the key range and release old pitches at their original octave. | Native octave adjustment exists. |
| K1 / K2 | Edit the visible, labeled controls for the current view; don’t edit another lane. | Implemented per engine/page with additional knob and parameter-lock work already claimed. FM and Chord have two knob pages, below; Bass has five ([BASS_ENGINE.md](BASS_ENGINE.md#controls)). |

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
- Flipping the page redraws the page's bands in place. It never erases the LCD (`panel_full_clears` is unchanged; `tests/firmware/test_fm_engine.py`, `tests/firmware/test_chord_engine.py`).
- An assigned FM or Chord slot's roll (SEQ view) is unchanged; the knob pages exist only on the engine page.

**Owner bench.** On FM: turn SELECT right, turn K1 and listen for clean → buzzy, then K2 for a plucked → sustained modulator; tap ENV and press SEL and check they still step Decay and Feedback; turn SELECT left and check K1 is Ratio again. On Chord: page 2, K1 through the four strums against the drums, K2 Tone dark → bright. With the bridge open, check the bridge shows each change.

## Formant pages

Formant runs on the Rhythm (native track 8, from the Arrhythmia pack); the FM-1 page is a controller and display for it. The page opens when the bridge sends the view (`104,0`), for example when you tap Formant's slot in Buddy Grid. It has four knob pages. Code: `firmware/formant-panel.h` (drawing), `firmware/formant-state.h` (messages, page map), `firmware/app.c` (`cb_input`), `web/formant-live.js` (bridge).

| Page | K1 | K2 | Stage |
| --- | --- | --- | --- |
| 1 Voice (on arrival) | Vowel (CC 21) | Formant Shift (CC 26) | The preset's character over A–E–I–O–U; a mint cursor on the vowel ruler, Shift as a lilac bar from its middle |
| 2 Envelope | Attack (CC 22) | Decay (CC 23) | Note envelope; A and D lit, S and R dim |
| 3 Tail/Tone | Sustain (CC 24) | Release (CC 25) | Held level, a KEY UP line, then the release tail |
| 4 Texture | Bandwidth (CC 27) | Breath (CC 28) | Three formant peaks for the current vowel, moved by Shift and widened by Bandwidth, over breath noise |

![Formant Voice, Envelope, Tail/Tone and Texture pages in the FM-1 simulator](../design/system/screens/21-formant-voice.png) ![](../design/system/screens/22-formant-envelope.png) ![](../design/system/screens/23-formant-tail-tone.png) ![](../design/system/screens/24-formant-texture.png)

Simulator captures (Robot, Vowel 50, Attack 40, all six later macros observed), drawn by `design/system/render_system.py --capture-formant`.

- **SELECT turn** changes page, 1 → 4. It does not wrap: further turning stays on Voice or Texture. Each visit to the page starts on Voice. The K1 label shows the page as **1/4** to **4/4**. A turn sends nothing to the bridge.
- **SEL press** steps to the next of the 16 presets, wrapping from Giant to Choir Ah. From **Select preset** (a saved sound the bridge does not recognise) it goes to Choir Ah.
- **K1 / K2** send SysEx 105, `F0 7D 43 42 69 <control> <64 + delta> F7`, with the page's control: 1 Vowel, 2 Attack, 4 Decay, 5 Sustain, 6 Release, 7 Shift, 8 Bandwidth, 9 Breath. SEL press sends control 0 (preset) and leaving the page sends control 3 (exit). The bridge applies the change as the CC to native track 8, then returns the value to the FM-1: `104,1` (preset, Vowel, Attack, saved flag) or `104,4` (a known-mask and the six later macros).
- **Unknown values show `--`.** Vowel and Attack are always known, because they arrive with the view. The bridge sends Decay through Breath only after it observes them on track 8 in the current binding. Until then the control reads `--` with an empty ring, and the graph draws that macro dim at a neutral midpoint (on Voice, the Shift bar is absent). A K1 or K2 turn on an unknown macro is ignored: the bridge does not guess a starting value, and it reports once per macro, "Formant: move Decay on native Rhythm Track 8 once to pick up its current value." Moving that macro on the Rhythm makes the value appear, and the next FM-1 turn continues from it.
- **Other owners keep their keys.** While GLO Mixer, the Visualizer or ARP is open, SELECT, SEL and the knobs go to that view and do not change the page, preset or macros. ARP opens the existing arpeggiator for track 8. Hold REC undoes the last take as on other synth pages ([below](#undo-the-last-take)).
- **Redraw.** Arriving paints the whole page. A page flip repaints the stage and both knob bands only; the header, title and keycaps stay. A value update repaints only the bands that use it. The LCD is never erased (`tests/store/test_formant_pages.py`).
- The display depicts the settings, not measured audio. Automation applied inside the Rhythm without a CC out does not update it.

**Owner bench.** Use the installed paired Formant FM-1 and grid builds with the USB bridge, as in [Buddy view on the instruments](BENCH_FORMANT.md#buddy-view-on-the-instruments); the owner decides when to install them. Open Buddy Backbeat with Formant in a Buddy slot and tap that slot.

| Step | Expected result |
| --- | --- |
| 1. Look at the FM-1 when the Formant page opens. | Header **RHYTHM · FORMANT**, **TRACK 8**; the preset name; **K1 Vowel 1/4** and **K2 Shift**; keycaps SEL Preset, TURN Pages, REC Phrase. |
| 2. Without touching the Rhythm macros, turn FM-1 K2 on Voice. | K2 stays `--` and the sound does not change; the bridge shows the "move Formant Shift on native Rhythm Track 8" message once. |
| 3. Move the Formant Shift macro once on the Rhythm, then turn FM-1 K2. | The value appears with a lilac bar under the ruler; the K2 turn continues from that value without a jump, and the vowel colour moves up or down. |
| 4. With the beat playing, turn K1. | The cursor and the highlighted vowel move A → U and the vowel sound follows over the drums. |
| 5. Turn SELECT right one detent at a time, then further right. | Envelope 2/4, Tail/Tone 3/4, Texture 4/4; further turns stay on Texture. Header, title and keycaps do not flicker. |
| 6. On each page, turn K1 and K2 after picking up any `--` macro on the Rhythm (step 3). | Envelope: longer Attack/Decay softens and lengthens the onset. Tail/Tone: Sustain raises the held level; Release lengthens the tail after key-up. Texture: Bandwidth widens the peaks; Breath adds breath noise. Each graph follows its knob. |
| 7. Press SEL several times, past Giant. | The title steps through the presets and wraps to Choir Ah; the page and knob values stay. |
| 8. Turn SELECT left past Voice, then leave the page (HOME) and reopen Formant. | Stops on Voice; reopening starts on Voice 1/4. |
| 9. Tap GLO, turn SELECT and press SEL, then tap GLO again. | The Mixer takes the turns; after closing it, the Formant page and preset are unchanged. |
| 10. Hold notes on the FM-1 keys while turning pages. | Notes keep sounding; a page turn does not cut or retrigger them. |

## Undo the last take

**Hold REC alone for 0.6 s** on a synth track's page: the HOME synth page of the primary WTS (track 2) or an assigned WTS track, the Organ, Bass, Chord, FM or Formant page, or a synth roll. The FM-1 sends gesture 6 (`AF 75 06`). The bridge undoes exactly the last Overdub or Replace pass on that track, using the take-undo core in `web/jacquard-take.js`. `web/engine-slots.js` handles the assigned tracks; `web/jacquard-live.js` handles the primary WTS. It restores the notes, chords, gates, length and automation that were there before the pass.

- **When it lands.** Stopped, at once. Playing, at the next bar line of the shared transport, before that bar's events. If Stop comes first, it lands on Stop. The drums and every other lane keep playing straight through.
- **No cut notes.** A note sounding across the bar line ends on its own gate. A key you are holding on the FM-1 keeps sounding through the hold.
- **The primary WTS on the Rhythm.** Finishing a WTS pass also writes its bar 1 to the Rhythm's native track 7 and saves the bridge draft. The undo puts both back: it writes the restored bar 1 to track 7 and restores the draft. It removes the draft if the pass was the first one. If the Rhythm refuses the write, the band still shows the undo, and the bridge reports *Undo kept in the bridge draft* with the reason.
- **What the FM-1 shows.** The cue band (SysEx 108, [SECTION_CUE_DISPLAY.md](SECTION_CUE_DISPLAY.md)) shows amber **CUE · Undo at next bar - Engine 4** while it waits. Then mint **LIVE · Undid last take - Engine 4** for 1.5 s.
- **Only one undo.** There is one level, and no redo. A second hold shows **Nothing to undo** and changes nothing.
- **A later change wins.** If you edit the lane after the request (a pad, a gate, a new pass), the undo is skipped: **Undo skipped - Engine 4 changed**. Arming a new pass cancels a waiting undo, so it can never land on the pass that follows. Switching projects or reassigning the lane drops it, and the band clears.
- **While armed or recording,** a hold acts like a REC tap and finishes the pass. It never throws a take away. Hold again to undo it.

**Why hold REC.** Every other FM-1 control is already taken on these pages: ENV hold is USB mode, LFO hold is the Visualizer, a SELECT turn is the second knob page, GLO is the Mixer and Settings, ARP opens the selected synth's arpeggiator, and SAVE and EDIT belong to the editors. REC is the button the musician just used to make the pass, so undoing from it is easy to find. A hold matches the LFO and GLO holds. Nothing used a long REC press: a REC tap (released before 0.6 s), REC + PLAY (first-input arm) and PLAY behave exactly as before. After a hold, letting go of REC sends nothing, so it can't arm a new take. This adapts the OXI ONE's pending-action convention (`docs/PAD_STYLE.md`): the action waits for the musical boundary, and the screen says so until it lands.

**Where a hold is still a tap.** The HOME page before the bridge has focused a synth track, the HOME page while a non-WTS track is focused (you can't see that lane), drum focus and the Kit page. No Buddy Grid gesture was added: `rhythm-companion/grid.c` has about 8 bytes of code and no RAM left, and a chord plus a new message would not fit. To add one later, rebuild with the pinned Arrhythmia SDK (revision `9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30`; see [USER_MANUAL.md](USER_MANUAL.md)) and run `tests/store/test_rhythm_grid.py`.

**Tests.** The native simulator tests are in `tests/firmware/test_undo_gesture.py`. They check that a hold sends one gesture and its release doesn't arm, that tap, REC + PLAY and PLAY are unchanged, that the Bass page, the roll and both kinds of WTS on the HOME page take the gesture, and that the boot page, drum focus and the Kit page are unchanged. They also check that a held Organ note keeps sounding and that the band shows waiting, then done, with no full clear. The bridge tests are in `tests/engines/take-undo-gesture.mjs`. They cover Overdub and Replace undone at the bar line with every field restored, a gate across the bar line that isn't cut, identical drum timing, landing on Stop, a second press doing nothing, a hold while recording, a stale request, cancellation by a new pass, and project change. `tests/engines/wts-undo.mjs` covers the primary WTS: landing at the bar line, the draft and track 7's bar 1 restored (or the first draft removed), every field over an existing draft, an uncut gate, a second press, a hold while recording, and a dropped undo when the project goes away.

**Owner bench.** Load Buddy Backbeat with an Organ on track 4 and press Play on the Rhythm.
1. Overdub one pass with a held chord and a Rotor move, then tap REC to finish it.
2. Partway through a bar, hold REC. The amber band should read *Undo at next bar*. On the next bar line the pass should disappear without a gap in the drums, and the chord sounding across the line should end naturally.
3. Hold REC again. The band should read *Nothing to undo*, and nothing should change.
4. Repeat with the transport stopped. The undo should land at once.
5. Repeat with Replace on a Bass track, viewed from its roll.
6. On WTS (track 2), overdub a pass whose first bar changes, then hold REC. After the bar line, open track 7 on the Rhythm: its bar 1 should be what it was before the pass. Save and reload the project, and the undone pass should stay gone.

## Tape Drag on WTS

**Press LFO while you hold an FM-1 key** on the WTS page (HOME, the primary WTS on track 2 or an assigned WTS track). Every note on that WTS track bends 300 cents down, like a slowing tape, and slides back when you let go of LFO. It is the browser lab's **Hold Tape Drag** ([web/jacquard.js](../web/jacquard.js) `setTapeDrag`, #519) on the real FM-1: same depth, and the same quick glide of about 32 ms each way.

- **What bends.** Only that WTS track's pitch, including its arp and any sequenced notes on it, plus the Unison voices. The drums, the other tracks, tempo and the envelopes are unchanged. A take you record while dragging keeps the bend.
- **How long.** Until you let go of LFO. Letting go of the key first keeps the drag, and a new key you play during it starts bent. Leaving the WTS page, or the Rhythm focusing another track, lets the notes slide back.
- **The LFO light** is on while the drag holds.
- **The Visualizer is unchanged otherwise.** The press decides: LFO pressed with no WTS key held works as before, and a 0.6 s hold opens the Visualizer. A press that started a drag never opens it, however long you hold it. To open the Visualizer, let go of the keys first. On every other page, LFO is unchanged.
- **Not on the FM-1: Echo Throw.** It needs a delay buffer that the FM-1's RAM can't spare; it stays in the browser.

**Tests.** `tests/firmware/test_wts_tape_drag.py` runs the compiled FM-1 host. It measures the held note at its own pitch, 300 cents down while LFO is held, and back after release. It checks the glide, that a press with no key still opens the Visualizer, that the drag outlives the key until LFO is released, that leaving the page ends it, an assigned WTS track, and that the Organ page keeps the Visualizer hold. Bench row 1.53 is the hardware check.

## Native delivery order

1. **Implemented; physical bench pending.** Preserve the shared mixer and split tap from hold. Confirm a tap opens Mixer, hold opens Settings exactly once, release after a hold does not toggle Mixer, and Rhythm Mixer still opens the same panel. Verify no transport restart or held-note cut.
2. Hook SEQ to the current slot without inventing a second transport. Enter and exit without changing clips; edit one hit/note and verify that the other slot, bar and play position stay intact. Preserve offline last-snapshot labeling when the bridge is absent.
3. Check the FM-1 ARP key and Buddy Grid shortcut with WTS, Bass, Chord, FM, Organ and a pack running Formant. Compare both halves of the keyboard and verify held-note release.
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

Run the [native regression](../tests/store/test_panel_seq.py) after building the host:
`python -B -m unittest discover -s tests/store -p test_panel_seq.py`. It verifies
the current load cancellation, crop cancellation, and held-note/transport
behavior through the real firmware simulator. When replacing the Back or
Cancel gesture, update the button in the replay without weakening the checks.
Add a direct SEQ test that starts on an assigned Organ and opens its roll;
today that probe returns to Home instead. Physical gestures remain owner bench.

## Play the selected synth with ARP

In Buddy Grid, press **Sample** and a numbered synth slot. Tap **ARP** on the FM-1 or hold **Mixer** and tap **Note** on the Rhythm. Turn the FM-1 **SELECT** encoder to **Up**, **Down** or **Up/down**. Hold two or more keys across the split keyboard. The arp plays sixteenths at the current tempo. Tap **ARP** or **HOME** to return to the editor. Choose **Off** to resume playing chords directly. On the standalone hub, Track 2 Bass uses these same two shortcuts and its own Bass ARP order; switching back to WTS retains each engine’s settings. The next stopped parts SAVE persists the Bass order with its patch, and also the independent WTS, Chord, FM and Organ orders. A fresh project with no saved mode starts Off, including Track 2 WTS; the previous project’s held keys never become a new arp chord. Older parts files have zero (Off) in the previously unused mode byte; earlier firmware ignores this byte.

WTS, Bass, Chord, FM and Organ run on the FM-1. Formant uses the same controls when the pack hosts it on native Rhythm track 8. On the standalone hub both shortcuts open the Formant ARP (also from its roll); both keyboards feed clocked native Track 8 gates, independent of the recorded part. Changing order or MIDI route retires held keys until a fresh press. With the Rhythm stopped, SAVE on Formant or its roll stores the order in the project parts file, even if another track is in front at SAVE. On recall only a confirmed Formant owner in that pack restores the order; unknown ownership defers it, a different engine ignores it, and a legacy or blank project starts Off. Recall never plays a held chord. The browser lab also routes its MIDI and virtual keys through the arp for WTS, Organ and Rings. Each of those lab engines recalls its own mode on project load.

## Record a loop on the selected track

Select the engine with **Sample** and its number. For a repeating pass, choose **Phrase recording → Next take length → Fixed loop** in the bridge. Hold **Record** on the Rhythm and tap **7** for **Overdub** or **8** for **Replace**. The bridge’s **Record mode** menu offers the same choices. **Growing take** remains available when you want to play past the end of the existing phrase.

With Buddy Backbeat playing, tap **Record** on either instrument, play the part, then tap **Record** on either one to finish. Overdub layers the pass onto the selected track. Replace rewrites the part as you play through it. Moving a supported parameter alone records automation on that track’s existing grid. Other tracks keep their own notes and loop lengths. When stopped, a single tap arms for Play. **Record + Play** arms for the first input.

For a bench check, select slot **5** if it contains Organ. Start with Overdub. Hold a chord, turn Rotor, finish recording from the other box and listen on the next lap. Try Replace on a practice copy. The FM-1 Record indicator shows the bridge’s selected-lane state even with the dashboard or mixer open.

On an assigned Resample track, **REC** records the pad or key sequence. Tap **ENV** briefly to start or stop capturing new sample audio, then audition it with the keys. In the standalone resampler, **REC** still captures audio. On the powered hub without the laptop, both keyboards record the assigned sequence, **Note** opens its roll and **Sample** returns to the audio editor (the keys play the assigned take in either view). Sample audio capture and that track’s phrase REC are mutually exclusive. The sequenced hits are one-shot retriggers; long stored note gates do not consume synth voice slots. Stop before **SAVE**: save the WAV from the Resample audio screen first and wait for verified **Saved**, then save the sequence from its roll (CB Parts). This records the exact WAV reference with the project. On reopening the project while stopped, the FM-1 recalls that assigned take only if the saved file bytes still match. A missing or changed WAV stays silent: reopen the intended WAV via EDIT and copy its region to the assigned track, then save audio and parts again. Capturing a new take clears its old reference; legacy parts without a saved reference still require explicit WAV selection. Back up packs before downgrading to older firmware that cannot read the new parts-file flag.

Supported synth automation includes WTS Scan, Tone and chorus mode, Bass cutoff and resonance, Chord tone, FM depth, feedback and decay, Organ rotor speed, and Formant vowel and attack. The live arp follows held keys. Phrase recording retains the played keys and gates; the generated arp pulses are not printed as individual piano-roll notes.
