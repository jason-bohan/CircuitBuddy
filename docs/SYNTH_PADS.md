# Rhythm pads for synth engines: piano layout and a drawable roll

**Owner request (2026-12-13):** "When a synth engine is selected the pads show the finger drum. That is for a drum engine. The synth engines need a piano pad. It can be split with the FM-1, so the CR is the bottom octaves and the FM-1 the higher octaves. I should also be able to draw notes in the piano roll."

Designed by Claude Code. The code lives in `rhythm-companion/grid.c` and `firmware/app.c`, which are under Codex's 🚧 claim at the time of writing; see the ROADMAP row for who builds it.

## What happens today

In Buddy Grid, number buttons **3–8** select the synth slots: Bass, Chord, FM, Organ or WTS on tracks 3–8. `grid.c` treats every `engine_slot >= 2` as follows:

- **Sample (play) view:** pads are painted with the kit colours via `kit_track(p)`, and a press sends a kit hit (`0xa4`). A synth slot shows the finger-drum layout and plays drum sounds. That is the bug.
- **Note view:** pads already send the roll edit messages (`0xaa` select, `0xab` toggle, `0xac` release, `0xa9` gate) to the FM-1, with pitch `base + 3 − row`. The FM-1 never sends the notes back, so pads show only the cursor and a held pad. Drawing works blind, which reads as "I can't draw".

Slot 2 (WTS, Jacquard) is already right in both views, because its take lives on the Rhythm (`GRID->note`). The fix brings slots 3–8 to the same standard.

## 1. Play view: a piano across the 8 × 4 grid

Two octaves, two rows per octave, laid out like a keyboard (OXI ONE keyboard view, adapted to 8 columns):

```
row 0  (top)    upper octave, black keys:   ·  C# D#  ·  F# G# A#  ·
row 1           upper octave, white keys:   C  D  E  F  G  A  B  C'
row 2           lower octave, black keys:   ·  C# D#  ·  F# G# A#  ·
row 3 (bottom)  lower octave, white keys:   C  D  E  F  G  A  B  C'
```

- Column 8 of a white row is the next octave's C, so a scale can be run end to end. The `·` pads have no key and stay unlit.
- **Split with the FM-1:** the Rhythm plays the two octaves *below* the FM-1 keyboard. The FM-1's 27 keys start at `29 + 12 × octave`, so the Rhythm's lower C is `29 + 12 × (octave − 2)`, clamped at 29. Moving the FM-1 octave moves the Rhythm with it, and the two together cover four octaves without overlap. At FM-1 octaves 0 and 1 the clamp makes them overlap; that is accepted.
- **Up / Down on the Rhythm** shifts its range by an octave on top of that offset, for basslines that sit lower still. It is shown on the FM-1 band as `CR C1–B2`.
- **Colours (OXI reference, PAD_STYLE rule 8):**
  - White keys: the slot's track colour, dim.
  - Black keys: the same colour, dimmer.
  - Every C: brighter, like the OXI's root highlight, so the octave is findable without looking at the FM-1.
  - A held key: near-white, the existing held style.
  - A note the sequencer is playing on that slot: a brief flash in the track colour, so you can see the line move.
- A press sends **note on / note off with pitch and velocity** for that slot. This is a new Rhythm → FM-1 message: pitch and velocity in one message, `slot` taken from `engine_slot`. The FM-1 routes it exactly as a local key on that slot's engine (the same `*_note(slot, pitch, velocity, owner)` call the FM-1 keys use, with its own owner bit), so record arm, the phrase and the second screen all see it.
- Velocity comes from the pad's pressure value, as kit hits do today.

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

## As built (Claude Code, 2026-12-13)

**Rhythm (`rhythm-companion/grid.c`, `02cbgrid.mod`):**
- **Sample view on slots 3–8** shows the keyboard above, in the slot's colour.
  - Every C is bright, white keys dim (`>>2`), black keys dimmer (`>>3`), gaps unlit, a held key near-white.
  - A press sends `0xa5 note velocity`, with note `24 + 12 × shift + key`; release sends velocity 0.
  - Up/Down shift the keyboard ±1 octave (−2 to +2).
- **Note view on slots 3–8** lights the notes you tap at once, as the Jacquard grid does. A chord in one column lights every row.
  - **Limit:** the Arrhythmia host gives modules no MIDI input, so the FM‑1 cannot send notes back to the pads. The Rhythm keeps its own 8‑byte copy of what was drawn on the bar's two pages.
  - That copy clears when you change slot or move the pitch window. Notes recorded on the FM‑1, or drawn before, show on the FM‑1 roll and the second screen but not on the pads.
- **Space:** the module had 12 bytes of RAM and about 390 bytes of code space free. The SDK LED table is now written as 24 word stores, which freed the room. The image is 13,280 bytes (was 13,380).

**FM‑1 (`firmware/app.c`):** SysEx **88** reports the keyboard octave, on the bridge hello and on every OCT press: `F0 7D 43 42 58 octave F7`.

**Bridge (`web/engine-slots.js`):**
- `0xa5` plays `29 + 12 × (FM‑1 octave − 2) + note − 24`, clamped to 29–103, on the slot's channel. That is the same path as the old pad notes, so record and the take see it.
- Note off releases the pitch that started, even if the octave changed in between, and leaving the slot releases held keys.
- A drum kit on a synth slot still plays drums: note modulo 8 picks the pad.

**Tests:**
- `tests/test_rhythm_grid_native.py` (keyboard colours, notes, shift, drawn notes per page, clear on window move).
- `tests/synth-pads.mjs` (split, octave follow, matched note off, release on leave, drum slot).
- `tests/test_synth_pads.py` (octave report).

## Tests to write

- **Native grid test** (`tests/test_rhythm_grid_native.py`):
  - Select slot 4 in Sample view. Pads show the piano colours, not `kit_track` colours.
  - A press emits the new note message with the right pitch for FM-1 octave 2 (lower C = 29 + 0) and octave 3 (lower C = 41).
  - Up shifts by 12.
- **Simulator test** (`firmware`): the new message plays the slot's engine and is recorded into the phrase when armed.
- **Roll readback:**
  - Draw a note from the Rhythm, then read the readback message: the cell is set.
  - Move the base: the window follows.
  - A note outside the window sets the edge flag.

## Bench · owner

1. **Piano layout:** select a Bass track with button 3–8. The pads show a two-octave keyboard in the track colour with the Cs brighter, and no drum colours.
2. **Split:** play C on the bottom-left pad and the lowest key on the FM-1. They are two octaves apart. Move the FM-1 octave up and both move.
3. **Drawing:** press Note, then tap three pads. Each lights at once, and the notes appear on the FM-1 roll and the second screen. Play: the playhead passes over them and they sound.
