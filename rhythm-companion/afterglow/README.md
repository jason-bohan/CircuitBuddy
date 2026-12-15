# Buddy Play for Circuit Rhythm

Buddy Play turns the Rhythm into a velocity-sensitive sampler keyboard. Its first pack, Afterglow, has four melodic samples and four drums. The module uses the samples already loaded in the active pack. On another pack the same pads play that pack’s first eight samples.

The staged module is [07bdplay.mod](07bdplay.mod). Its filename requests module picker pad 7. The pack is a separate asset. On a compatible Rhythm with Afterglow active, use a project where you can dedicate sample track 1 to Buddy Play. The module assigns the last chosen sample to that track, which also changes the sound of any sequenced notes on track 1. Audition works with transport stopped or running.

| Control | What you hear |
| --- | --- |
| Top row, pads 1–4 | Select and audition Velvet Keys, Round Bass, Glass Pluck or Drift Pad. Each preview plays the WAV at its recorded pitch. |
| Top row, pads 5–8 | Select and audition Kick, Snare, Hat or Rim. |
| Bottom row | Play C, D, E, F, G, A, B, C. At the middle octave, the low C plays the untransposed sample. That is C2 for Round Bass and C4 for the other pitched sounds. |
| Row above the bottom row | Columns 2, 3, 5, 6 and 7 play C♯, D♯, F♯, G♯ and A♯. |
| Up and Down | Move the keyboard by an octave, up to two octaves each way. Top-row previews always use the original pitch. |
| Knob 2, Start | Turn clockwise to start later in the sample. Each encoder count moves one coarse step in the native 0–127 range. |
| Knob 7, LP Filter | Turn counterclockwise to darken the next note. Each count moves the track’s low-pass cutoff by one step in the native 0–127 range. |
| Projects | Release the current note and leave the module. |

The preset you selected and the key sounding light white. Purple marks melodic choices and amber marks drums. A brief red preset light means that the host declined the request. Each new attack releases the previous note. A one-shot sample can finish its tail after release. The module uses the local audition port, so these notes stay out of stock recording and MIDI output.

Start and LP Filter shape track 1, including its sequenced hits. Play the next note to hear a change. Both settings carry across preset selections. The host exposes a parameter writer. Buddy Play therefore counts turns from the stock defaults of Start 0 and LP Filter 127 each time the module opens and writes a parameter only when its knob turns. If track 1 already has different settings, the first turn can jump to the module’s value. [Pinned SDK parameter map](https://github.com/llcoolkm/arrhythmia/blob/9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30/docs/dev/maps.md)

## Rebuild and rehearse

Use the Arrhythmia SDK at commit `9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30`. Its module builder needs Clang, LLVM’s ELF reader and LLVM’s objcopy. From this checkout, with `ARRHYTHMIA` set to the SDK checkout, run:

```sh
CPATH="$ARRHYTHMIA/modules" python3 "$ARRHYTHMIA/tools/build_module.py" \
    rhythm-companion/afterglow/buddy-play.c rhythm-companion/afterglow/07bdplay.mod
python3 -m unittest discover -s tests -p test_afterglow_module.py
```

The supplied image was built with Clang 15.0.7 and the pinned SDK builder using LLVM 15’s equivalent ELF metadata. The tests run the shipped Thumb code under Unicorn and inspect host calls, LED output and header CRC. Buddy Play uses ABI 3 or later, channel parameter 0 for sample selection, and engine note 60 for untransposed playback. The SDK helpers are covered by the included [Arrhythmia MIT notice](../ARRHYTHMIA-LICENSE.txt). [Host interface](https://github.com/llcoolkm/arrhythmia/blob/9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30/docs/user/developers.md)

For the later hardware check, listen to all eight previews in order with Afterglow active. Select Round Bass and compare its preview with the low C, then play C♯, high C and an octave-shifted note. Hold one key, press another, then lift the first. The second key should continue until its own release. This checks physical picker placement, pack loading, pitch and gate behavior on the unit.

Select Glass Pluck and play repeated notes. Turn Start clockwise and listen for the attack to shorten. Return Start to zero, turn LP Filter counterclockwise and listen for the high frequencies to fall away. Restore the cutoff by turning it fully clockwise.
