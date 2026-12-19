# Rhythm piano-pad simulator review

**2026-12-13 · baseline `7d6897b`**. Ran the shipped Rhythm module in the ARM emulator and replayed its captured MIDI into the bridge at the same commit. Selected Buddy Grid slot 4 with the FM engine assigned. No physical devices were used.

| Check | Baseline result |
| --- | --- |
| **Sample: pitched pad input** | **Rhythm pass; bridge missing.** The piano layout showed bright roots and unlit gaps. The two lower white keys sent `A5 18 60` and `A5 1A 60` (hex), then zero-velocity releases. The baseline bridge returned unhandled for all four packets and emitted no FM-1 note on/off. |
| **Note: draw a chord** | **Pass.** Three taps in column 3 lit all three cells. The bridge stored MIDI pitches 60, 61, and 62 in step 3, and its simulated transport emitted all three note-ons. |
| **Note: change one gate** | **Pass.** Holding pitch 61 and moving Length by +8 sent the edit for only that pitch. The gates changed from 5 ticks each to **5 / 13 / 5**, and the bridge emitted the middle note-off last. All three onset cells stayed lit. |
| **Return to drums** | **Pass.** Sample → 1 restored the same 32 pad LED values as before entering the synth slot. Tapping the same pad reported the same drum selection (row 7 in the fixture), not a piano message. |

## Bridge follow-up

The later main snapshot `6a2338c` includes bridge commit `37473e8`. Replaying the identical live pad packets there produced FM-1 channel-9 note-on/off pairs for pitches **29 and 31** at the default octave. Its `tests/engines/synth-pads.mjs` also passed (octave follow, matching note-offs, releasing on slot change, and routing an assigned drum kit). The chord and gate trace also still passed against that bridge. This was a targeted follow-up, not a full-suite result for later main.

The lit chord on the Rhythm proves local drawing, not readback of notes created on the FM-1. The design notes on later main document that Arrhythmia modules cannot receive MIDI; the local drawing cache is not bidirectional sync.

## Full baseline suite

Linux/Node 26.15.0 and the two pinned submodules. The initial `python tools/check_all.py` built the native FM-1 simulator but failed three C wrappers because LeakSanitizer cannot run under this sandbox's tracing. Repeating with `ASAN_OPTIONS=detect_leaks=0 python tools/check_all.py` passed: 18 JavaScript suites, 91 Python tests, the native simulator build, and the C checks with address and undefined-behavior sanitizers still enabled. No firmware flash, SD-card write, or physical audio check was performed.
