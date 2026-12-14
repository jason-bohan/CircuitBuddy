# Rings, two plucks on track 8

In the [main emulator](http://127.0.0.1:8734/?pattern=buddy-backbeat&engine=organ&view=rings&take=rotor&duet=1&card=sim),
press **Play** once. **Rings roll** and **Organ roll** choose which part you see and play
from the virtual FM-1 keys. Both sequences and the drums keep their place while you switch.
The emulator opens the saved card project when present. On an empty card this link offers
an unsaved two-part practice arrangement. **Save project** stores both parts together.
Use **Load card project** to hear them again.

In the [standalone Rings emulator](http://127.0.0.1:8734/rings.html),
start **Play Backbeat**, tap **A** and then **T** at the default
octave, and listen for C4 ringing under F♯4. You can play four voices from
the screen, computer keyboard, or a MIDI input selected with **Connect MIDI keys**.
The page uses the Str pluck recordings described below and the lab's drum
voices. **Stop all** silences both.

In the [local Rings emulator](http://127.0.0.1:8734/rings.html), press **Record Rings**
and **Play Backbeat**. Hold **A + D + G** for C major, then **S + F + H** for D minor.
Release one key early to see its shorter gate in the piano roll. **Finish recording**
keeps the 16-step loop playing. Arm again to overdub, or use **Undo pass**.
To start with two chords, open the [practice roll](http://127.0.0.1:8734/rings.html?take=chords).
It offers an unsaved C major and D minor pair when the project has no saved Rings lane.
With Record off, select a note in the piano roll. **Chord → Later** and **← Earlier**
move every note that starts on that step. **Note gate − / +** changes only the selected
pitch in sixteenths. Listen on the next loop: the sequencer damps the string at its
gate, up to the recorded pluck's natural decay. Live keys still ring after release.
**Save project** stores Rings notes, velocities, gates, keyboard octave, level and
your kick/snare edits alongside the existing Buddy kit and Organ part on the simulated card.
**Reload project** stops playback and restores the saved revision. Press **Play Backbeat**
to hear it. A fresh browser session opens the same saved project.

Both notes continued to ring after release in the offline DSP render. The shipped Rings 1.2.2 engine (15,347 bytes, SHA-256 `c264bad645c457ae8cf3e4670eca3063ab2044e61c72d1070f064b9506ef1849`) passed the SDK's static check for Arrhythmia build 7474. A repeat render produced a byte-identical pair WAV.

| Take | C4 level in the tail window | F♯4 level in the same window |
| --- | ---: | ---: |
| C4 only | −31.2 dBFS | −105.9 dBFS |
| F♯4 only | −115.8 dBFS | −29.9 dBFS |
| C4 followed by F♯4 | −33.4 dBFS | −26.6 dBFS |

The harness ran the engine in isolation with synthetic note and release events. Physical host admission, CircuitBuddy routing, preset recall and playback with drums remain owner checks.

## Repeat the offline rehearsal

Use Python 3.12 or later, the [Arrhythmia SDK at the tested revision](https://github.com/llcoolkm/arrhythmia/tree/9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30) and its [DSP harness build instructions](https://github.com/llcoolkm/arrhythmia/blob/9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30/tools/dsp/emulator/README.md). The harness uses the DSP56300 interpreter at `2a7ca1e9ce4b0d74b47d9a6384f6d15c1588d2b0` and the SDK's access-hook and peripherals-open patches.

From CircuitBuddy, substitute your SDK and executable paths. Choose a fresh output directory.

```sh
python -I -B /path/to/sdk/tools/module.py card engine-put --check=7474 /path/to/sdk/web/engines/rings.dse
python -I -B tools/rehearse_rings.py --sdk /path/to/sdk --harness /path/to/dsp-harness --out build/rings-take
```

Play `pair.wav`, then `low.wav` and `high.wav` for comparison. All three use sound 9 **Str pluck**, damping 104, release 108 and velocity 100. The low C (MIDI 60) starts at 0 ms, the F♯ (66) at 128 ms. Each key lifts after 64 ms. The second note uses a separate voice lane. The solo takes keep the corresponding lane and timing.

The runner compares each pitch in the pair with both solo takes from 229 to 357 ms, after both keys have lifted. Each pitch must reach −65 dBFS, fall within 6 dB of its own solo and exceed the same pitch in the other solo by at least 12 dB. The output directory includes the three WAVs, the precise levels in `result.json`, and the SDK stimulus and trace for each take.

## Browser instrument samples

The browser plays seven samples rendered from the same Rings engine and Str pluck settings. The roots are MIDI 48, 54, 60, 66, 72, 78 and 84 (C3 through C6). Each recording starts at the note-on and captures 2.13 seconds of a held string at velocity 100. A 120 ms taper brings the final sample to zero. All keys retain the engine's gain and tuning. [Sample WAVs](../web/rings-audio/)

To reproduce the seven files in a fresh directory, use the same SDK checkout and harness as above.

```sh
python -I -B tools/render_rings_keys.py --sdk /path/to/sdk --harness /path/to/dsp-harness --out build/rings-keys
```

Each WAV contains 102,400 frames of 16-bit mono PCM at 48,047 Hz, the nearest integer to the engine's nominal rate. Two independent renders produced identical files. The waveform starts and ends at zero for every root. A spectrum of the 0.10–0.75 s segment placed the fundamentals within 15 cents of their MIDI pitches.

## On the Rhythm

Use a spare pack already set up for Rings on native **track 8**. On Buddy Backbeat the saved track-8 sample assignment is `07_PCM.wav`. Keep that pack for the performance. [Pack inspection and track-8 notes](../ROADMAP.md#arrhythmia-instrument-candidates)

1. In **Sample** view, page 1, tap **Sound** in both the model and exciter rows. On page 2 select sound 9, **Str pluck**. Set macro 3 (damping) to 104 and macro 5 (release) to 108. Mute the other tracks and turn down delay and reverb so their repeats cannot mask a cut-off note.
2. Tap and release C, then quickly tap and release the F♯ above it. Play each alone as a reference. After the second attack, listen for the low C still fading underneath the F♯. If it cuts out, record the pair and both solo takes with the same levels.
3. Repeat over a drum loop. Record the host build, pack, preset and whether the first tail survives the second attack. This checks the real track mixer, voice allocation and playback under load.

The [upstream player guide](https://github.com/llcoolkm/arrhythmia/blob/9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30/docs/user/engines.md#rings) describes the nine sounds, four voices and two pages.
