# Offline Doubler send rehearsal

The Doubler is an audio effect, not a synth voice mode. It blends a slightly
detuned stereo copy into the mix, as a third send beside Delay and Reverb.
The intended signal is the FM-1's live input **on the Rhythm**. This exercise
uses synthetic input and drums, not either device.

```text
FM-1 stereo input ──────────── dry ────┐
         └─ send → Doubler wet return ─┼─→ Rhythm master
Rhythm drums ──────────────── dry ─────┘
```

The model uses short, oppositely modulated delays with independent left/right
buffers. No audio is added at zero send. It processes only what is sent to it;
the drum bus never enters it. Bypass ramps the wet output down, and resetting
the project discards the previous effect history. This is a routing and sound
reference, **not** a firmware implementation or a hardware CPU, RAM, or
through-latency measurement.

## Repeat the check

```sh
python -B tools/rehearse_doubler.py
python -B -m unittest discover -s tests/bench -p test_doubler_rehearsal.py -v
```

The 48 kHz rehearsal compares PCM for dry bypass and drum-only output. It also
checks left/right independence, mono fold-down, level on the fixture, a bounded
bypass transition, and a clean reset. None of these numbers is a guarantee
about loudness, phase response, or resource use with real input or firmware.

## What's needed on the Rhythm

- Novation documents the external stereo inputs feeding the stock **Grid FX**
  on the master mix. A master effect changes the drums too.
  [Mixing and performing on Circuit Rhythm](https://userguides.novationmusic.com/hc/en-gb/articles/26207066285074-Mixing-and-performing-on-your-Circuit-Rhythm)
- Arrhythmia's documented engine output is a **mono Track 8** buffer.
  Its module API does not expose a stereo input tap and wet return.
  [Engine contract](https://github.com/llcoolkm/arrhythmia/blob/9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30/docs/user/engines-dev.md#what-an-engine-is)
  · [Module host calls](https://github.com/llcoolkm/arrhythmia/blob/9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30/docs/dev/modules-reference.md#host-calls-in-detail)
- One analog stereo FM-1 feed carries its combined audio. Simultaneous
  independent per-engine sends require the sources to stay separate before
  the Rhythm mixes them.

When a supported stereo tap and wet return exist, use the
[owner bench](RHYTHM_AUDIO_ROUTE.md#owner-bench--ab-sound-and-latency) to compare
matched-level bypass and wet captures, including a dry drum reference, then
check latency, stereo routing, headroom and dropouts. Keep the hardware
roadmap item paused until that path is verified.
