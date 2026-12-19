# Bass engine · engine type 4 · a 303-class acid voice

The FM-1's Bass is a TB-303-class acid bass: one oscillator that morphs from a saw to a square, a four-pole resonant filter swept by an envelope, **accent** on loud notes and **slide** between overlapping notes. Mono, Poly 4, the arpeggiator, tracks 3–8 and the patch on SysEx 72/73 work as before; the six new settings travel with the patch.

The code is [`firmware/bass.h`](../firmware/bass.h) (the voice and the patch) and [`firmware/bass-panel.h`](../firmware/bass-panel.h) (the page). The design follows Open303 by Robin Schmidt; see the [notice](#notice-open303) at the end.

![The five knob pages of the Bass page on the native simulator: Filter, Envelope, Accent, Voice, Preset](bass-native.png)

Captured from the native simulator (`firmware/build/host/circuitbuddy_host`), 2026-12-14.

## Controls

On the Bass page **turn SELECT** to step through five knob pages. Opening the page always starts on page 1, so **K1 Cutoff** and **K2 Resonance** are where they always were. The K1 label shows the page (1/5 … 5/5) and a row of dots at the foot of the graph shows it too. On a Bass track's roll (SEQ view) K1 and K2 stay Cutoff and Resonance.

| Page | Knob | Range | What it does |
| --- | --- | --- | --- |
| 1 Filter | **K1 Cutoff** | 0–127 | Where the filter sits: about 60 Hz at 0 to 4 kHz at 127, before the envelope. Half key tracking from F2 keeps high notes from going dull. |
| | **K2 Resonance** | 0–127 | The peak at the cutoff. Most of the knob's travel is near the top, where the filter starts to squeal; at 127 it is just short of self-oscillation. Its feedback runs through a 150 Hz highpass, so resonance does not thin the low end. |
| 2 Envelope | **K1 Env Mod** | 0–127 | How far the filter envelope opens the cutoff: up to 4¼ octaves. 0 is a static filter. |
| | **K2 Decay** | 0–127 | How long the envelope takes to fall: a time constant of 0.2 s at 0 to 2 s at 127. Accented notes ignore it (below). |
| 3 Accent | **K1 Accent** | 0–127 | How much an accented note gains: up to +5 dB louder and up to 3 more octaves of filter sweep. |
| | **K2 Drive** | 0–127 | Pushes the filter's output into a soft saturator, from clean at 0 to thick and compressed at 127. The level is compensated, so it adds grit, not volume. |
| 4 Voice | **K1 Wave** | 0–127 | The oscillator: Saw at 0, Square at 127, a mix between. |
| | **K2 Slide** | 0–127 | Slide time: a glide time constant of 6 ms at 0 to 190 ms at 127 (34 ms at 64). |
| 5 Preset | **K1 Preset** | 16 presets | Loads a preset's eight sound settings. Mono/Poly and the arp stay as they are. The title shows the preset's name, or **Custom** once a knob moves off it; from Custom, K1 starts at the first preset. |
| | **K2 Env Mod** | 0–127 | Env Mod again, so you can play the sweep while browsing. |

The keys are unchanged: **SEL** toggles Mono / Poly 4, **ARP** opens the arpeggiator (Off, Up, Down, Up-down in sixteenths), **REC** records a phrase. The graph above the ARP strip draws what the current page's knobs change: the filter's response with the envelope's and the accent's reach above it (page 1 and 5), the cutoff over 1.5 s for normal and accented notes (page 2), the saturator's curve with the normal and accented levels (page 3), one cycle of the oscillator and the slide's glide (page 4).

## Accent and slide

Accent and slide come from the notes the sequencer, the Rhythm's pads, the bridge and the FM-1 keys already send. Nothing new has to be programmed.

- **Accent: velocity 100 or more.** An accented note is louder and brighter. Its filter envelope always decays in 200 ms (the Decay knob does not apply) and its release is 50 ms, so it barks and then gets out of the way. The accent's sweep charges a slow capacitor (8 ms up, 125 ms down), so a run of accents climbs instead of repeating. Notes under 100 all play at the same level, as a 303's steps do. FM-1 keys play at 96 unless a velocity is set, so they are unaccented.
- **Slide: a note that starts while the previous one is still held.** In Mono the pitch glides to the new note over Slide Time and nothing retriggers: no new attack, no new filter sweep. A sequencer step whose gate runs into the next step slides; a gate that ends first plays a fresh note. The arpeggiator closes its gate between steps, so each arp step is a fresh note. In Poly every note is a voice of its own and there is no slide.

A note-off and the next note-on that arrive together count as separate notes, not a slide.

## Presets

| # | Preset | Character |
| --- | --- | --- |
| 1 | Classic Acid | The default: mid cutoff, moderate resonance and sweep, a little drive. |
| 2 | Squelch | Low cutoff, high resonance, deep sweep, strong accent. |
| 3 | Deep Sub | Near-square, dark and round; little resonance. |
| 4 | Rubber | Half square, resonant, short decay, long slide. |
| 5 | Screamer | Bright, resonance near the top, heavy drive. |
| 6 | Square Pluck | Square wave, fast decay. |
| 7 | Dark Roll | Low and long, with a long slide. |
| 8 | Bubble | Resonant, short decay, a little square. |
| 9 | Plastic | Open filter, medium drive. |
| 10 | Hollow | Mostly square, slow decay. |
| 11 | Tight | Very short decay, quick slide. |
| 12 | Long Sweep | Maximum decay and a deep, resonant sweep. |
| 13 | Grit | Full drive. |
| 14 | Velvet | Soft, no drive. |
| 15 | Chirp | Bright with the shortest decay and full env mod. |
| 16 | Mellow | Low resonance, gentle sweep. |

## Patch and compatibility

The patch is ten numbers, the original four first:

`cutoff, resonance, poly (0–1), arp (0–3), env mod, decay, accent, drive, wave, slide` (each 0–127 unless shown)

- **SysEx 72** (bridge to FM-1, `F0 7D 43 42 48 slot … F7`) carries either the original four fields or all ten. A four-field patch gets Classic Acid's six: env mod 80, decay 52, accent 96, drive 24, wave 0 (saw), slide 64. An out-of-range field, or any other length, leaves the patch as it was.
- **SysEx 73** (FM-1 to bridge, after a knob or key changes the patch) now carries all ten fields (17 bytes). The bridge still accepts the old 11-byte report and keeps the extras it had.
- **The second screen** gets the six new fields and the preset on ENGINE bytes 17–23 while the Bass page is open; the browser and iPhone draw the preset, the filter with its envelope and accent reach, the envelope, the wave and the slide ([SECOND_SCREEN.md](SECOND_SCREEN.md#bass-and-wts-views)).
- **The bridge and the project archive** (`validBassPatch` in `web/engine-slots.js`, `_valid_bass` in `tools/project_store.py`) accept a four-field or a ten-field patch. A saved four-field patch loads as it was saved and plays with Classic Acid's extras (the bridge sends the FM-1 all ten); it is saved with ten fields once the patch is edited on the FM-1. A project saved with ten fields needs this version of the bridge to load.

**The octave.** Bass now sounds each key at its own pitch, as WTS, Chord, FM and Organ do. Before this engine it played an octave below the key, with a sub-oscillator two octaves down. To get the old register, play an octave lower (Rhythm octave down, or the FM-1's octave).

## How it works

Per voice, once per sample (`bass_sample`):

1. **Glide.** The pitch, in semitones, moves toward the note through a one-pole (the slide's RC). The oscillator's increment is recomputed (`fm_exp2f`) only while it glides.
2. **Oscillator.** A phase accumulator with a two-sample PolyBLEP correction at each step, for the saw and for both edges of the square, so high notes do not alias. At the top note (G7, 3.1 kHz) with the filter wide open, every folded-back partial is more than 40 dB below the fundamental (measured: 45–52 dB); a naive saw puts them at 18–23 dB.
3. **Envelopes.** The filter envelope rises in about 4 ms and then decays exponentially (multiply by a per-note factor). The accent capacitor follows the envelope of accented notes, charging fast and leaking slowly. Both flush to zero when tiny, so a long hold never runs into denormals.
4. **Filter.** Four one-pole lowpass stages with feedback from the last, `u = clip(0.7·x − k·hp(y4))`. The cutoff is read from a 35-entry quarter-octave table (20 Hz–7.2 kHz) with linear interpolation, so the envelope and key tracking add in octaves and the sample loop needs no `exp`. A second table gives, for each cutoff, the feedback at which the ladder self-oscillates; Resonance scales it (to 0.985 at most). Both tables were computed from the filter's own transfer function. `hp` is a one-pole 150 Hz highpass in the feedback path, as in Open303's TeeBee filter. The clip is a rational tanh approximation (`x(27+x²)/(27+9x²)`, ±1 beyond ±3), so the loop is bounded at any setting.
5. **Drive and level.** With Drive above 0 the filter output goes through the same soft clip at up to 7× gain, with makeup gain. The voice is scaled by its amplitude (0.62, ×1.85 at full Accent) and the slot's mixer gain.

Block-rate work (`bass_block`, every 256 frames) decides which notes sound, triggers or slides, and turns the knobs into coefficients. It is the only place that calls `fm_expf`. There is no libm and no double anywhere.

### CPU

Measured before and after on the host with `-O2 -ffp-contract=off`, the device's float model, using the real engine code driven for 23 s of audio. The yardstick is the FM engine, which already ships with six voices.

| Engine | 1 voice | 4 voices |
| --- | --- | --- |
| Old Bass (2-pole SVF, naive saw + sub) | 7.4 ns / frame | 14.4 ns / frame |
| **303-class Bass** (mono line with slides and accents / Poly 4 chord) | 21.8 ns / frame | 49.6 ns / frame |
| FM (6-voice engine, for scale) | 53.4 ns / frame | 187.6 ns / frame |

A 303-class voice costs about three times an old Bass voice and under half an FM voice. In the host simulator's own figure (`render x% of real time`) for a 10 s acid line on one slot, the whole render went from 0.1 % to 0.2 % (mono) and from 0.2 % to 0.4–0.5 % (Poly 4 chords). These are host numbers; the FM-1 itself is the owner's bench check below.

## Tests

- [`tests/store/test_bass_engine.py`](../tests/store/test_bass_engine.py) (native simulator, recorded audio): the key's own pitch and nothing an octave below; Mono, Poly and the arp; cutoff and resonance; the filter envelope opening then decaying (and staying flat at env mod 0); accent louder and brighter, and velocities under 100 the same level; legato slide gliding through the notes between with no new filter burst and no level jump, against a separate note's fresh attack; Poly not sliding; no alias above −40 dB at G7 for saw, mix and square; output bounded, symmetric and silent after release at every extreme setting, Mono and Poly; the five knob pages, a preset load keeping Mono/Poly, and an old four-field 72 getting Classic Acid's extras.
- [`tests/firmware/bass_arp_panel_test.c`](../tests/firmware/bass_arp_panel_test.c), [`tests/firmware/test_fm1_mvp.py`](../tests/firmware/test_fm1_mvp.py): the 17-byte 73 report.
- [`tests/engines/bass-engine.mjs`](../tests/engines/bass-engine.mjs), [`tests/engines/engine-slots.mjs`](../tests/engines/engine-slots.mjs), [`tests/engines/track-audio.mjs`](../tests/engines/track-audio.mjs): four- and ten-field patches through the bridge, the 11- and 17-byte reports, an old project loading as saved and sending the FM-1 ten fields.
- [`tests/store/test_project_store.py`](../tests/store/test_project_store.py): a ten-field patch round trip and refused bad fields.

## Browser renderer prerequisite

`web/bass.wasm` is the same Bass DSP from `firmware/bass.h`, built through
`tools/bass_wasm.c`. Each WebAssembly instance has separate memory, keys, and
Cutoff state. The adapter starts with Classic Acid in Mono and renders float
mono PCM at **44.1 kHz**, not the browser device rate. It does not yet connect
to the playable Track 2 picker, the sequencer clock, or project storage.

Call `bass_web_init()` once per instance (it returns 44100). The exposed
Cutoff range is 0–127. Note on/off accepts MIDI pitches 29–103 and a
single owner bit from 1 to 128; one source's release does not cut a second
source holding the same pitch. `bass_web_render(frames)` accepts 1–128 frames
and returns a pointer to a scratch buffer that is reused on the next call.
A future live browser adapter must account for device sample rate before
routing it to the instrument; it must not advance the renderer at 48 kHz.

Rebuild from the repository root with the pinned FM-1 submodule initialized,
Clang 21.1.8 (wasm32) and the Wasm linker (LLD 23.1.6):

```sh
tmp="$(mktemp -d)"
clang --target=wasm32-unknown-unknown -std=c11 -O2 -ffp-contract=off \
  -ffreestanding -mbulk-memory -I platform/fm1-base/include \
  -c tools/bass_wasm.c -o "$tmp/bass.o"
wasm-ld --no-entry --strip-all --export-memory \
  --export=bass_web_init --export=bass_web_cutoff --export=bass_web_set_cutoff \
  --export=bass_web_note_on --export=bass_web_note_off --export=bass_web_render \
  "$tmp/bass.o" -o web/bass.wasm
chmod 644 web/bass.wasm
```

`lld -flavor wasm` is equivalent to the `wasm-ld` invocation. The normal
tests read the checked-in asset without rebuilding WebAssembly. Run
`node tests/engines/bass-wasm.mjs` for Cutoff, retrigger and independent instance/owner
tests, and `python -m unittest discover -s tests/store -p test_bass_wasm_parity.py`
on Linux to compare the same input sequence with native-compiled PCM.


### Live browser audio adapter (standalone)

`createBassAudio(context, destination)` in `web/bass-audio.js` runs the
checked-in DSP in its own `AudioWorklet` and Wasm instance. Start or resume the
caller's context before creating it; route to the caller's existing output
bus. It does not change the context rate or start a second audio clock.
The renderer accumulates the exact 44,100 Hz source phase in context frames
and linearly interpolates with one source sample of history. Scheduled events
split a render span so native samples are never pre-rendered across them.

- `noteOn(midi, velocity, source, when)` returns an opaque note reference.
  The source is `"keys"` or `"sequencer"`. `noteOff(ref, when)` releases
  only that reference. Multiple presses of the same pitch/source retain the
  gate until the last reference releases; keys and sequencer own different
  native bits.
- `setCutoff(value, when)` sets the live 0–127 Cutoff. Times are in the
  caller's AudioContext seconds. A late control takes effect on the next
  render opportunity. `dispose()` disconnects only this voice.
- A fetch, compile or worklet initialization failure rejects the Bass load;
  it never routes through another engine. Overflow or processor failure stops
  only this voice instead of silently losing a release.

Run the actual live production worklet at both 44.1 and 48 kHz with
`CB_BROWSER_BASS_WORKLET_TEST=1 python -m unittest discover -s tests/browser -p test_bass_worklet_browser.py`
with Playwright Chromium installed. This covers rendered pitch, Cutoff,
gate release, two simultaneous instances and a failed asset load. It
does not yet expose Bass in the Track 2 picker, route Buddy key or pattern
events, persist settings, or change firmware.

## Bench (owner)

Physical checks only; nothing here installs anything. On the FM-1 with a Bass on a Rhythm track:

1. Program a 16-step line with a few steps at velocity 100+ and a few tied (gate into the next step). Expected: accented steps bark brighter and louder; tied steps glide with no new pluck.
2. Turn Cutoff, Resonance and (SELECT right) Env Mod while it plays. Expected: the classic squelch, no clicks or dropouts.
3. Hold a Poly 4 chord at Squelch with Drive up while the drums and another synth play. Expected: no audio dropouts or crackle (the CPU check on the device).
4. Turn SELECT to page 5 and step through the presets. Expected: the title follows, Mono/Poly and the arp stay, the bridge saves the patch and it comes back after a project reload.
5. Play the same line an octave lower than before. Expected: the old register.

## Notice: Open303

The filter structure (a feedback-highpassed four-pole ladder), the envelope laws (an exponential decay, a fixed 200 ms accent decay and 50 ms accent release, the accent sweep through a slow capacitor) and the slide as an RC glide follow Open303 by Robin Schmidt. The code in `firmware/bass.h` is written for the FM-1 and is not a copy of Open303's source; the notice is kept as the licence asks for its design.

> Open303 — Copyright (c) Robin Schmidt.
>
> Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:
>
> The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.
>
> THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
