# Playing FM‑1 synths through the Circuit Rhythm

**For live playing, use the Rhythm as a stereo Grid FX processor. For independent distortion, filtering or send levels, print the phrase to a sample track.** This gives WTS and Bass two different signal paths that you can compare at the Rhythm master output.

| Route | Controls available |
| --- | --- |
| FM‑1 stereo out → Rhythm Sample In L/R → monitor → master out | Novation explicitly documents stereo Grid FX on monitored external audio. The master compressor applies to the outputs. The guide describes the master filter in terms of the track mix. Its position relative to Sample In on the installed host is a bench check. |
| FM‑1 phrase → mono Rhythm sample → assigned native track → master out | Track distortion, HP/LP filters, resonance, level, pan, delay/reverb sends, sidechain and master processing. WTS Scan, Bass synthesis and Juno chorus used while printing become part of the recorded sound. The original note sequence remains editable. |

Sources: [external input and Grid FX](https://userguides.novationmusic.com/hc/en-gb/articles/26207066285074-Mixing-and-performing-on-your-Circuit-Rhythm), [sample-track controls](https://userguides.novationmusic.com/hc/en-gb/articles/25494393500562-Using-Circuit-Rhythm-sample-tracks), [master compressor](https://userguides.novationmusic.com/hc/en-gb/articles/25494352755730-Circuit-Rhythm-appendix).

### Observer for Rhythm track sends

The bridge passively observes the sample tracks’ Reverb (CC 31) and Delay (CC 32) on their assigned MIDI channels; the [Novation Programmer’s Reference, v5](https://fael-downloads-prod.focusrite.com/customer/prod/downloads/circuit_rhythm_programmer_s_reference_guide_v5_2.pdf#page=3) lists their range as 0–127. The mixer feed exposes these observations separately from FM-1/Buddy slots. It does not request a send dump or write any sends. Zero means a received off value; unknown is null until a value arrives. Treat these as **last observed**, not saved or base values: [Arrhythmia parameter locks and restores](https://github.com/llcoolkm/arrhythmia/blob/9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30/docs/dev/design/plock-fix.md#how-it-works) can emit the same MIDI during playback. A project, port or channel-map change discards the old observations. Physical FX-knob transmission on stock and Arrhythmia firmware is still an owner bench check: enable CC Tx, move a Reverb then a Delay macro, and confirm the correct track/channel and controller in a MIDI monitor. This does not add a send to live inputs or render the values on either hardware display.

### Play live

1. Connect the FM‑1 stereo output to the Rhythm’s **Sample In L/Mono and R** with a stereo breakout. For a mono test, feed one output channel to L/Mono. Listen at the Rhythm headphones or master outputs.
2. Open **Sample Rec** and enable **Input Monitor** with pad **32**. Its green state is marked **Mn**. Start with the master filter centered. Play WTS or Bass and audition a Grid FX phaser. If the FM-1 is quiet next to the drums, turn its **MASTER** fully up first (it is square-law: noon is −12 dB), then raise **Output Boost** in FM-1 Settings (hold **GLO**).
3. For the shortest laptop-free print, select an empty slot in Sample Rec. Pad **31** off captures the input. Pad **31** on (**RSP**) captures the processed mix, including any playing drums. Solo the intended source for an isolated phrase. Press Record, play the phrase, then press Record again. Choose that sample on the destination Rhythm track. Stock recording supports up to 32 seconds per slot, subject to remaining pack capacity. [Novation Sample Rec guide](https://userguides.novationmusic.com/hc/en-gb/articles/25494368059282-Recording-samples-with-the-Circuit-Rhythm-sample-rec-view)

### Print from CircuitBuddy during development

In the bridge, follow the destination project and choose its main kit. Under **Rhythm kit**, select a recorded WTS or Bass WAV, select the Rhythm track whose sound you want to replace and click **Print phrase to Rhythm track**. For an FM‑1 RAM take, press **Save** on the Resample engine and use **After saving** in the offered take form. The default keeps the take in the sample pool.

The bridge folds stereo to mono at equal gain and writes 48 kHz, 16-bit PCM. A recorded WAV can be up to 30 seconds through the current bridge file service. The FM‑1 RAM take path retains its own shorter capture limit. The transfer verifies the sample in the pack before selecting it on the specified track and resetting that track’s Start and Length to full range. The other tracks keep their assignments. If the destination changes during transfer, the verified WAV remains available by filename. **Save the Rhythm project** after auditioning the assignment. To hear just the printed part, stop its original synth sequence or turn down the monitored input.

### Owner bench — A/B sound and latency

The [WTS reference](audio-route/wts-dry.wav) and [Bass reference](audio-route/bass-dry.wav) contain actual native-simulator synth output with a short timing marker before the phrase. Their filenames say *dry* relative to the Rhythm. The WTS reference includes FM‑1 chorus. No Rhythm processing has been applied to either reference.

1. Play each reference from the same source for every pass. Split the direct signal and the Rhythm return to **two simultaneous interface inputs on the same clock**. Export the direct and return channels as separate 16-bit PCM WAVs from the same timeline origin. Keep the marker. If the interface has only two inputs, do the latency measurement in mono and make a separate stereo listening pass for the Juno chorus.
2. Record the monitored return with Grid FX bypassed, then phaser on. With Grid FX bypassed again, move the master filter while a note sustains. Record whether it changes the monitored input on the installed host. Repeat with the track distortion knob before printing to check the separation of the live and track paths.
3. Print the same reference to the chosen native track. Audition it full-length, then raise that track’s distortion and lower its LP filter. Capture a bypassed and processed take. For the listening comparison, match playback levels by ear or loudness meter and keep both original exports. The playback trigger and threshold can move the clip in time. Measure live through-latency using step 1; label a retriggered sample measurement as trigger offset.
4. Run `python tools/compare_audio_route.py compare direct.wav rhythm-return.wav` with NumPy installed. It reports marker offset in frames and milliseconds, correlation and the music’s RMS level difference. A noisy or ambiguous marker raises an error. Measure the bypass first when a time-based effect changes the marker.

**Bench evidence to retain:** the dry and return WAVs, engine, input/monitor setting, track assignment, macro/FX settings, sample rate and measured offset. Audible hardware comparisons and physical latency remain owner measurements.

## Arrhythmia engine levels

The only unit measurements of the track-8 engines are in Arrhythmia's [0.3.2 release notes](https://github.com/llcoolkm/arrhythmia/blob/9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30/RELEASE-NOTES-0.3.2.md) ("Levels on a unit"). They were taken on an instrumented 0.3.2-line build with the track 8 mixer at 100, MIDI note 60 at velocity 100, RMS over 0.05–0.60 s after the note, and each engine at its defaults:

| Engine and scene | RMS | Peak |
| --- | --- | --- |
| FM 2.1.0, one note | −31.4 dBFS | −23.1 dBFS |
| FM 2.1.0, four-note chord at velocity 127 | −23.3 dBFS | −10.9 dBFS |
| Formant 1.0.0, one note | −26.6 dBFS | −13.2 dBFS |
| Rings, at an earlier output ceiling, one note | −30.2 dBFS | −13.1 dBFS |

Nothing has been measured on a unit for the 0.3.3 files: `fm.dse` 3.0.1, the 303, or Rings 1.2.2 (8 dB below its 1.2.0 test file). For comparison, one FM-1 voice measured −19 to −30 dBFS RMS in the host render, so the FM-1 and Arrhythmia's track-8 engines sit in a similar range. Set the balance on the track 8 mixer and the FM-1's Output Boost by ear, not from these numbers. Arrhythmia's offline emulator measures with the same window (`tools/dsp/emulator/runners/measure.py`), if a rehearsal needs comparable figures.
