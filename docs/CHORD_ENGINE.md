# Chord engine

Engine type 5, added 12 December 2026 at the owner's request. **One key plays a whole chord.** A soft pad voice on the FM-1: two slightly detuned saws per note through a low-pass, with a gentle attack and release. It runs on any of tracks 3–8 (assigned like Bass) or locally from the FM-1's engine picker.

![Chord page on the native simulator: G Min7 held, root marked on the keyboard](chord-native.png)

## Playing it

| Control | Does |
| --- | --- |
| Any key | Plays a chord on that root. Hold up to three keys (twelve voices). |
| **K1** (page 1) | Quality: Maj, Min, 7, Maj7, Min7, Sus2, Sus4, Dim, Aug, Add9 |
| **K2** (page 1) | Voicing: Close, Open (third up an octave), Drop 2 (second-from-top down an octave), Wide (root down, top up) |
| **SELECT** turn | Right: page 2 for K1/K2. Left: page 1. The K1 label reads 1/2 or 2/2; each visit starts on page 1 ([why](FM1_PANEL_CONTROLS.md#second-knob-page-fm-and-chord)) |
| **K1** (page 2) | Strum: Off, Fast up (12 ms between notes), Slow up (40 ms), Slow down |
| **K2** (page 2) | Tone 0–127: the low-pass, dark to bright |
| **SEL** press | Steps Strum, as before |
| **REC** | Record a phrase, as on the other engines |

**Getting there:** on the FM-1, HOME → SEL opens the engine list, where Chord is the fifth entry. On the Rhythm, assign it to a track in Sample view like any engine: hold the number and turn Start until the FM-1 shows Chord.

The page shows the chord's name (for example "C Maj7"), the chord on a two-octave keyboard with a dark dot on the root, and the strum setting, in the same panel layout as the other engines.

## How it is wired

| Part | Where |
| --- | --- |
| Voices, chord shapes, voicings, strum | `firmware/chord.h` (no dependencies besides the firmware's pitch table) |
| Page, keys, knobs, engine list | `firmware/app.c` (`panel_chord`, `cb_chord_view`, `CB_CHORD`) |
| Audio | `firmware/audio.h`: `chord_block` per block, `chord_sample` per frame, mixed with Bass |
| Bridge | `web/engine-slots.js`: type 5, patch `[quality, voicing, strum, tone]`, channel shared with Bass on that slot |
| Messages | `96` bridge → FM-1 (set a slot's patch); `95` FM-1 → bridge (a knob changed). The FM-1 routes a slot's channel to Chord when the rack says that track is type 5. |
| Save | `tools/project_store.py` accepts type 5 with a valid patch |
| Second screen | Shows the Chord page with the phrase view; the Song view names the track "Chord" |

## Tests

- `tests/firmware/chord_test.c` (C, run with sanitizers): chord shapes and voicings, octave folding, held chords keeping their voices, two chords without clipping, release to silence, strum timing.
- `tests/firmware/test_chord_engine.py` (native simulator): reached from the engine picker; K1, K2 and SEL; the second knob page (Strum, Tone) and its SysEx 95 reports; four voices; the four chord tones present in the audio (Hann-windowed DFT); a bridge-assigned slot playing through its channel and reporting its patch.
- `tests/engines/chord-engine.mjs` (bridge): patch validation, assignment, patch both ways, routing, recall, archive validation.

All run from `python tools/check_all.py`.

## Bench · owner

Hold a Maj7 and listen for a smooth pad, not clicks, on press and release. Turn K1 while holding: the chord should change cleanly. Try Slow up strum against the drums. Hold three chords at once and watch the second screen's load and dropouts. Assign Chord to a track, record a phrase, save, restart, and check it comes back as Chord with the same settings.
