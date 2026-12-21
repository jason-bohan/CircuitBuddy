# Rhythm Sample and Note encoder baseline

Baseline: `6c975eb`. This covers the eight track encoders in Buddy Grid for a **synth assigned to slot 4**, not the stock Rhythm UI, master controls, or every engine. Panel names come from [Novation's sample-track guide](https://userguides.novationmusic.com/hc/en-gb/articles/25494393500562-Using-Circuit-Rhythm-sample-tracks).

I ran the checked-in `02cbgrid.mod` in the [native Thumb test harness](../tests/rhythm/test_rhythm_grid_native.py), turned each encoder by +4 in Sample, then in Note with no pad held and with one pad held. I traced the resulting messages into [the bridge](../web/engine-slots.js). No physical knobs, hardware audio, or card writes were tested.

| Rhythm encoder | Sample or Note, no pad held | Note, one synth pad held |
| --- | --- | --- |
| 1 · Tune | No module message | Sends focus + relative pitch edit |
| 2 · Start | Sends relative Start; Organ uses it for Rotor, but assigned WTS receives no Scan update | Sends focus + relative velocity edit, not a sample-start lock |
| 3 · Length | No module message | Sends focus + relative gate edit |
| 4 · Slope | No module message | Sends the same gate edit as Length; no Slope action here |
| 5 · Distortion | No module message | No module message |
| 6 · HP Filter | No module message | No module message |
| 7 · LP Filter | No module message | No module message |
| 8 · Resonance | No module message | No module message |

A separate bridge probe reproduced the WTS gap: relative +4 left Scan at 32 and sent no FM-1 update; absolute Start at 36 updated Scan and sent the selected slot's CC 22 message.

The bridge's existing Organ test covers the relative Rotor change; the native test separately covers Start changing velocity for a held **native drum** hit. Neither result means the stock panel's absolute MIDI controls stop working. On the hardware bench, check what the host itself consumes or passes through. A held track number also reserves Start for watching engine choices, before ordinary sound and hit edits.

## First fix, now shipped and tested

The bridge now does this; [`tests/engines/wts-start.mjs`](../tests/engines/wts-start.mjs) checks the WTS Scan side and that held-hit Scan and Organ Rotor are untouched.

1. Select assigned WTS in Sample with no pad held. Start +4 should change that slot's Scan by +4, clamp at the ends, and update the FM-1 from the same value. Another slot must stay unchanged.
2. Repeat in Note. Without a held pad, edit the base value. With a held pad, preserve the existing hit gesture and do not change base Scan; the existing FM-1 K3 per-hit Scan path must still work.
3. Compare with Organ and native drums, and with Start turned while holding a track number. Done means no regression in Rotor, engine selection, or drum hit velocity. Run both the bridge and WTS archive suites together.

The wider sound and effect plan is in [Parameter locks](PARAMETER_LOCKS.md). The table above is evidence, not a proposal to keep currently inactive controls or to change native labels.
