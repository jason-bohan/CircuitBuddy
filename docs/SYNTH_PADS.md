# Rhythm pads for synth engines: piano layout and a drawable roll

**Owner request (2026-12-13):** "When a synth engine is selected the pads show the finger drum. That is for a drum engine. The synth engines need a piano pad. It can be split with the FM-1, so the CR is the bottom octaves and the FM-1 the higher octaves. I should also be able to draw notes in the piano roll."

## Playing the split

Press **Sample**, then select a synth. Slot 2 (Wave Table Synth, or WTS) and assigned WTS, Bass, Chord, FM and Organ slots use the same 24-note lower keyboard. The two bottom rows form the lowest octave and the two top rows form the next. The FM-1 starts one semitone above the highest playable Rhythm pad. The rightmost column is dark so neither octave repeats the next keyboard's first key. Track colours, dim accidentals and the held-key highlight follow the existing pad style.

**Rhythm Up/Down** and **FM-1 OCT+/OCT−** move the entire split by an octave in Sample view. The FM-1 owns the register and reports it to the bridge. The current synth voices support MIDI 29–103, so a full split fits at FM-1 octave settings 2, 3 and 4. At the ends another press in that direction holds the same register. At setting 2 the Rhythm plays 29–52 and the FM-1 plays 53–79. In Note view the Rhythm arrows still scroll the piano roll.

## 2. Note view: a roll you can see and draw on

Keep today's gestures; they already match the OXI grid conventions and the WTS view:
- Tap a pad: toggle a note.
- Hold the first pad and tap the last: tie.
- Hold and turn K1–K3: edit that step.
- Up/Down move four semitones; buttons 1–2 pick the page.

What is missing is the feedback:
- **FM-1 → Rhythm roll readback.** When a slot 3–8 roll is open on the Rhythm, and after every edit, the FM-1 sends the notes visible in the current 8-step × 4-pitch window. For each of the 32 cells that is one bit for note start and one for held gate; 8 bytes per window fit in one message.
- Send it on these events: opening the view, an edit, a page or base change, and a new bar while Follow is on.
- The Rhythm paints those cells exactly as the WTS view does:
  - Attack bright.
  - Held gate dimmer.
  - Playhead brightens.
  - Notes above or below the window breathe on the top or bottom row.
- This keeps the take on the FM-1 (where tracks 3–8 already live, and which the save format expects) and costs the Rhythm 8 bytes per window, not a copy of the phrase.

## MIDI for the linked keyboard

The module sends poly pressure on channel 6. Keys 24–47 identify stable pad positions and velocity zero releases them. Key 127 with value 63 or 65 requests Down or Up. The bridge sends CircuitBuddy SysEx command 102 with one byte (0 leave split, 1 enter, 2 down, 3 up). The FM-1 returns its actual octave in command 88 on changes and at either limit. The primary WTS feeds the same recorder as its local keys. Assigned synths feed their own track recorder.

## Owner bench

With Buddy Backbeat running, press Sample then 2. Play the leftmost white pad on each Rhythm manual and the lowest FM-1 key in sequence. They should rise in two octave jumps. Press Rhythm Up, repeat, then press FM-1 OCT− and repeat. Try the same with Organ on slot 5. Hold a low note while changing octaves and release it. Press Note to verify that the arrows still scroll the roll, then return to the drum kit.
