# 303: Accent and Slide without hardware

Arrhythmia 0.3.3 provides the mono **303** acid engine for native Rhythm
Track 8. It is still a CircuitBuddy candidate, not a new Buddy Grid or FM-1
engine. A spare pack that selects 303 cannot run Rings or Formant as its
Track 8 engine at the same time. See [our instrument candidates](../ROADMAP.md#arrhythmia-instrument-candidates)
and the [upstream 303 guide](https://github.com/llcoolkm/arrhythmia/blob/9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30/docs/user/engines.md#303).

## The two software checks

- **Project bytes.** Independent synthetic native Track 8 copies were written
  and reopened with the pinned SDK parser. A velocity of 100 is on the accent
  side of the threshold; 99 is not. Across the eight native rates, the
  smallest sliding gate is **9, 8, 8, 7, 7, 7, 7, 7** for **2, 3, 4, 6,
  8, 12, 16, 24** pulses per step. Gate 6 always ends at the next onset;
  one below the sliding threshold also ends there. At 1/16, the boundary
  is therefore gate 6 versus 7. The neighboring note and the rest of the
  image stay unchanged. This tests stored values and the
  [documented overlap rule](https://github.com/llcoolkm/arrhythmia/blob/9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30/docs/user/engines-dev.md#step-tools-at-format-minor-2),
  not a physical SAVE, the front-panel gesture, or live event delivery.
- **Actual engine audio.** The released `303.dse` 1.0.0 passed the static
  loader check for 7474. We ran that binary in the DSP56300 interpreter using
  Classic Acid. Identically timed velocity 96 and 127 notes measured
  **−30.49 and −21.97 dBFS** respectively before release. In the 150–190 ms
  window, after release, the ordinary note was digitally silent and the
  accented note measured **−40.92 dBFS**.
- **Slide control.** With the exact same first note and second note, the
  separate-gate fixture sends RELEASE then ONSET. The overlapping fixture
  sends KILL then ONSET to reuse the lane, without the old RELEASE. With
  slide time turned up, the separate-gate fixture went **55 → 110 Hz**
  immediately; the slide rose **55 → 77 → 97 → 107 Hz** across the
  measured windows. A same-pitch tie is not a pitch glide: MIDI may
  retrigger even when the native engine keeps the voice held. This isolates two
  documented event sequences; it does not prove the physical Rhythm emits
  them from the saved pattern. All four WAVs matched byte-for-byte across
  two renders.

The released binary is 14,893 bytes, SHA-256
`d3049668c2c92ff8123ea0dd04fbcca76280d5fb52b36460f84dba5df83ae93a`.
This is raw mono output before the Rhythm mixer and effects. It does not
measure native mix headroom, transport timing, CPU load, or hardware sound.

## Repeat in Linux

Set `SDK` to a trusted Arrhythmia checkout at
`9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30`. For the audio check use the
same external interpreter and its two required patches described in
[the Rings rehearsal](RINGS_REHEARSAL.md#repeat-the-offline-rehearsal).
No engine binary or GPL interpreter is bundled in CircuitBuddy.

```sh
CB_ARRHYTHMIA_SDK="$SDK" python -B -m unittest discover -s tests/bench -p test_303_rehearsal.py -v
python -I -B "$SDK/tools/module.py" card engine-put --check=7474 "$SDK/web/engines/303.dse"
python -I -B tools/rehearse_303.py --sdk "$SDK" --harness /path/to/dsp-harness --out /path/to/new/303-take
```

Compare `ordinary.wav` with `accent.wav`, then `retrigger.wav` with
`slide.wav`. The runner also writes `result.json`, stimuli, and traces. It
uses a new output folder and needs no MIDI ports, Rhythm card, or FM-1.

## Owner bench, when the gear is connected

On a **disposable pack already set up for 303**, audition the same ordinary
and accented notes at the same velocity settings as above. With FX sends
down, compare a two-pitch phrase at gate 6 and gate 7 at 1/16 so delay cannot
mimic a repeat. At the fastest rate (two pulses per step), compare gate 8
with gate 9: only gate 9 should slide. Save and reopen the test copy,
verify the step values, and listen
again. Then repeat with drums. That verifies the physical step tools,
project recall and combined audio route; the current software evidence
does not.
