# Rhythm pads for synth engines: piano layout and a drawable roll

**Owner request (2026-12-13):** "When a synth engine is selected the pads show the finger drum. That is for a drum engine. The synth engines need a piano pad. It can be split with the FM-1, so the CR is the bottom octaves and the FM-1 the higher octaves. I should also be able to draw notes in the piano roll."

## Playing the split

Press **Sample**, then select a synth. Slot 2 (Wave Table Synth, or WTS) and assigned WTS, Bass, Chord, FM and Organ slots use the same two-octave lower keyboard. The two bottom rows form the lowest octave and the two top rows form the next. The last white pad of each row repeats the root of the next octave. Row 4 ends on the first white pad of row 2. Row 2 ends on the lowest FM-1 key. Both copies light when held on the Rhythm, and the shared note releases when you lift the last finger. Track colours, dim accidentals and the held-key highlight follow the existing pad style.

**Rhythm Up/Down** and **FM-1 OCT+/OCT−** move the entire split by an octave in Sample view. The FM-1 owns the register and reports it to the bridge. The current synth voices support MIDI 29–103, so a full split fits at FM-1 octave settings 2, 3 and 4. At the ends another press in that direction holds the same register. At setting 2 the Rhythm plays 29–53 and the FM-1 plays 53–79. In Note view the Rhythm arrows still scroll the piano roll.

## Editing the roll

Hold Sample and press a synth number, or press Note on the selected synth. Tap a cell to toggle a pitch, hold an onset and tap a later column to tie it, or hold an onset and turn Length to edit its gate. Buttons 1 and 2 select an eight-step page. Up/Down scroll by four semitones.

The primary WTS roll reads its native Rhythm pattern. On assigned slots, the Rhythm remembers the cells drawn on its current two pages and clears those lights when the slot or pitch window changes. The FM-1 and the logical phone view show the bridge phrase, including notes recorded from the keys. The Arrhythmia module has no MIDI input for sending that phrase back to the Rhythm pad LEDs.

## MIDI for the linked keyboard

The module sends poly pressure on channel 6. Keys 24–48 identify semitone offsets (both middle-root pads send 36) and velocity zero releases them. Key 127 with value 63 or 65 requests Down or Up. The bridge sends CircuitBuddy SysEx command 102 with one byte (0 leave split, 1 enter, 2 down, 3 up). The FM-1 returns its actual octave in command 88 on changes and at either limit. For a Rhythm arrow, command 102 value 4 follows the report and releases any pad events queued during the round trip. The primary WTS feeds the same recorder as its local keys. Assigned synths feed their own track recorder.

## Owner bench

With Buddy Backbeat running, press Sample then 2. Play the leftmost white pad on each Rhythm manual and the lowest FM-1 key in sequence. They should rise in two octave jumps. Press Rhythm Up, repeat, then press FM-1 OCT− and repeat. Try the same with Organ on slot 5. Hold a low note while changing octaves and release it. Press Note to verify that the arrows still scroll the roll, then return to the drum kit.
