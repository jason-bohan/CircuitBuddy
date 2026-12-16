# Run the actual CircuitBuddy FM-1 firmware off-device

The browser Pattern Lab is a workflow simulator. The Linux host build compiles
the firmware source for a different machine. This third check uses the same
**flashable .fwsc package** the FM-1 accepts, unmodified, in the
[JieLi AC791N chip emulator](https://github.com/joakimeriksson/fm1-emu).
It neither installs firmware nor needs a physical connection.

## Reproduce the first check

- Runner: [fm1-emu v0.6.0](https://github.com/joakimeriksson/fm1-emu/releases/tag/v0.6.0),
  Linux x86-64 release, archive SHA-256
  `68ab90db2ed4aac39de8f97c48c934350a5c489c5ab50669d56b2aef26a2d5d0`.
- Tested package: CircuitBuddy development build `82304C25` (616,895 bytes),
  SHA-256 `11fa122712e7c89ba8bed60a1a54554be86a2440aa00f8531a922e2899099213`.
  This is the earlier Packs refresh build, not a claim about current main or what
  is installed on anyone's FM-1. Provide your own built package; do not substitute
  the Linux host executable. Record the package hash and source revision for
  each new test. The package is not committed here.

Run in a throwaway directory with the supplied release runner and firmware
package at absolute paths. The runner writes `work/lcd.ppm`; use a separate
working directory per case or copy it after each run.

```sh
mkdir -p work
sha256sum "$FWSC"
FM1_STRICT=1 FM1_BENCH_KEYS='0:GLO^' \
  "$FM1_LIVE" --fwsc "$FWSC" --midi none --shot 3000 --lcd-only
cp work/lcd.ppm wts.ppm
FM1_STRICT=1 FM1_BENCH_KEYS='1800:GLO,1900:GLO^' \
  "$FM1_LIVE" --fwsc "$FWSC" --midi none --shot 3000 --lcd-only
cp work/lcd.ppm mixer.ppm
FM1_STRICT=1 FM1_BENCH_KEYS='1800:GLO,1900:GLO^,2200:GLO,2300:GLO^' \
  "$FM1_LIVE" --fwsc "$FWSC" --midi none --shot 3000 --lcd-only
cmp wts.ppm work/lcd.ppm
FM1_STRICT=1 FM1_BENCH_KEYS='2400:C4@100,2900:C4^' \
  "$FM1_LIVE" --fwsc "$FWSC" --midi none --shot 3000 --lcd-only
```

| Input | Observed |
| --- | --- |
| Fresh start, no press | Wavetable Synth, slot 2, HOME LED (8). |
| GLO down/up | Buddy Master Mixer, GLO LED (7); the unpaired rack is empty. |
| GLO down/up twice | Back to the exact Wavetable Synth LCD image, HOME LED (8). |
| C4 press/release | The strict runner reported a peak of 2829 for the last 0.5 seconds. The quiet baseline reported 0. This checks note-to-digital-output, not converter or speaker sound. |

The three screen paths passed both normal and strict modes; the corresponding
240 × 240 captures were byte-identical. This is a comparison between two
emulator modes, not a hardware timing result.

## Check the real read-only USB MIDI code

This runs the FM-1 as an emulated **USB device**, with the runner as USB host.
The queries are read-only mixer status (`107/7`) and trim readback (`107/9`).
This does not reproduce the FM-1 acting as the direct USB host for a Rhythm.

```sh
FM1_USB_SEND='2250:f07d43426b07f7;2300:f07d43426b09f7' \
FM1_BENCH_KEYS='1800:GLO,1900:GLO^' \
  "$FM1_LIVE" --fwsc "$FWSC" --midi none --usb --shot 3500 --lcd-only
```

In normal mode the emulator enumerated **CircuitBuddy FM-1**. The firmware sent
the Mixer open event and returned both requested replies: open status with
silent stereo peaks, and all eight Buddy trim values plus FM-1 Out at 100%.
No Rhythm, host bridge, saved projects, or physical MIDI ports were involved.

## What counts as pair evidence

For each control gesture, pin the firmware and module hashes, record the same
initial pack/project and input timings, then compare the resulting screen,
LEDs, MIDI messages and digital audio with a physical trace. Keep emulation and
owner bench results separate. Peripherals, pairing, cable and host mode,
persistence, analog audio, and real timing need their own checks.

On the Rhythm side, the compiled Buddy Grid replay and
[Arrhythmia's DSP interpreter](https://github.com/llcoolkm/arrhythmia/blob/9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30/tools/dsp/emulator/README.md)
run pieces, not the complete firmware. [Circuit Remix](https://github.com/Ghillermo/CIRCUIT-REMIX)
documents tests against device memory images; its public repo excludes those
images. Start with the official Rhythm updater and pinned Arrhythmia patch,
check what the emulation setup actually needs for boot and for the ARM-to-DSP
and SD paths, and keep any vendor binaries out of this repo. Do not ask for a
device dump until a specific missing input and a supported read-only method
are identified. An SD copy only backs up card data.
