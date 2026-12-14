# Rings, two plucks on track 8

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

## On the Rhythm

Use a spare pack already set up for Rings on native **track 8**. On Buddy Backbeat the saved track-8 sample assignment is `07_PCM.wav`. Keep that pack for the performance. [Pack inspection and track-8 notes](../ROADMAP.md#arrhythmia-instrument-candidates)

1. In **Sample** view, page 1, tap **Sound** in both the model and exciter rows. On page 2 select sound 9, **Str pluck**. Set macro 3 (damping) to 104 and macro 5 (release) to 108. Mute the other tracks and turn down delay and reverb so their repeats cannot mask a cut-off note.
2. Tap and release C, then quickly tap and release the F♯ above it. Play each alone as a reference. After the second attack, listen for the low C still fading underneath the F♯. If it cuts out, record the pair and both solo takes with the same levels.
3. Repeat over a drum loop. Record the host build, pack, preset and whether the first tail survives the second attack. This checks the real track mixer, voice allocation and playback under load.

The [upstream player guide](https://github.com/llcoolkm/arrhythmia/blob/9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30/docs/user/engines.md#rings) describes the nine sounds, four voices and two pages.
