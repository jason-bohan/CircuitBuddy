# Booting the Circuit Rhythm application in Renode

The portable Dot handoff and the local run use Arrhythmia build 7474 and Renode 1.17.1. The application reads external flash and handles its DMA interrupts. USB MIDI identity is still open. The [emulation roadmap](EMULATION_ROADMAP.md) tracks the paired runner and hardware comparison separately.

## Reproduce the flash check

Use Linux or WSL and the owner's `CR-7474-Renode-handoff` folder. It contains the original board, launch script, trace and preparation instructions. Follow its README to prepare the 458,748-byte application. The probe checks its SHA-256 against `726cec727bbb2c7e10b24886b8d6661d01ad82f8f55639e5d378dd6d7d2fad43` and checks the handoff scripts before running. It loads the application at 0x08010000 with the original reset vector. Each run creates a fresh directory with the exact launch script, local inputs and boot.log. Keep this directory local because it includes a copy of your firmware.

From the CircuitBuddy repo root, with Renode 1.17.1 on PATH:

```sh
model="$PWD/tools/rhythm-renode"
handoff="/path/to/CR-7474-Renode-handoff"
firmware="/path/to/7474.bin"
run="$PWD/build/rhythm-renode/first-synthetic"

python3 -m unittest discover -s "$model"
python3 "$model/flash_probe.py" --mode baseline --handoff "$handoff" --firmware "$firmware" --out "${run}-baseline"
python3 "$model/flash_probe.py" --handoff "$handoff" --firmware "$firmware" --out "$run"
```

The synthetic NOR contains two small test files on FAT12 and FAT16 volumes. The generator uses the physical offsets from the [pinned Arrhythmia NOR map](https://github.com/llcoolkm/arrhythmia/blob/9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30/tools/norbackup.py). The 32 MiB fixture digest is `e708366c81067fd364a8fa299b9662fe65da5eefa5b4be604e4564126240481c`. The generator also supports an erased control. The registered chip, FIFO and DMA models run on the simulated system bus. The DMA adapter handles the observed byte receive path on DMA2 stream 7 in normal mode.

## Observed on the unmodified guest

| Observation | Evidence in the synthetic boot trace |
| --- | --- |
| Read Macronix ID | At PC `0x08041C18`, three reads of QSPI data return `C2 20 19`. |
| Read metadata and the FAT volume | The firmware programs offset `0x81000` for 23 bytes. It then requests 4096-byte reads at `0xD4000`, `0xDD000`, `0xD4000`, `0xDD000`. The first content read begins `EB 3C 90` followed by `BUDDYSIM`, the synthetic FAT boot signature. |
| Complete the reads | At PC `0x080645F0` the interrupt handler observes stream 7 transfer-complete five times. The firmware proceeds to ADC initialization. |
| Boot with the SD slot empty | The simulated empty slot times out during card detection. Firmware finishes those retries, reaches a wait-for-interrupt instruction at `0x08025A26`, and services the watchdog. |
| USB host attached | With the built-in OTG HS peripheral and simulated host connected, the five-second follow-up produced zero guest OTG accesses. The host observed USB address 0 and DCTL = 2 (soft disconnect). The trace contains no guest MIDI reply. |

The chip and DMA self-tests also compare all 4096 transferred bytes against the fixture. The DMA test checks both buffer guards, its 23-byte case, stream completion and interrupt flags. Run each below from the synthetic run folder and inspect the final PASS message or assertion in the log:

```sh
cp "$model/nor-chip-test.resc" "$model/qspi-dma-test.resc" "$run/"
(cd "$run" && renode --disable-xwt --plain --console nor-chip-test.resc)
(cd "$run" && renode --disable-xwt --plain --console qspi-dma-test.resc)
```

## MIDI readiness

Run the same verified image with the panel and USB host attached. Use a new output directory on each run.

```sh
panel="$PWD/build/rhythm-renode/first-panel"
python3 "$model/flash_probe.py" --midi --handoff "$handoff" --firmware "$firmware" --out "$panel"
```

On the local run, the firmware configured TIM3 channel 4 as a toggling output and selected it as ADC1's external trigger. The peripheral converts a fixed midscale input on each of the three ADCs and feeds their halfwords into DMA2 stream 0. The guest chooses the scan length, buffer addresses and interrupt enables. Its own completion handler and panel processing advanced three readiness counters from `0,0,0` to `2,2,2`. At one simulated second, `panel.json` recorded 864 scans and 108 completed blocks. The ADC and DMA test checks two distinct banks, sample order, disabled inputs, buffer boundaries and completion flags. [STM32F74xxx reference manual RM0385](https://www.st.com/resource/en/reference_manual/dm00124865-stm32f7-series-advanced-armbased-32bit-mcus-stmicroelectronics.pdf)

```sh
cp "$model/panel-dma-test.resc" "$panel/"
(cd "$panel" && renode --disable-xwt --plain --console panel-dma-test.resc)
python3 -m unittest discover -s "$model" -p '*test*.py'
```

The USB host waits for the guest to connect, reads descriptors from endpoint zero, selects the MIDIStreaming bulk endpoints and sends `F0 00 20 29 00 70 F7`. Inspect `version-capture.json` for direction, endpoint and raw bytes. The probe exits unsuccessfully when the guest stays disconnected. On the panel-only run, both capture arrays were empty after the two-second attachment window. The subsequent DSP startup uses SPI2 at `0x40003800`, with DMA1 streams 3 (receive) and 4 (send). The probe wires full-duplex transfer completion for SPI2 and SPI4. Their simulated idle MISO inputs read low. This lets the guest clock its boot stream out to the DSP interface. It does not emulate DSP execution or generate replies on the DSP’s behalf.

A complete capture must pass `python3 tools/rhythm-renode/version_proof.py version-capture.json` using a matching 19-byte guest response for build 7474. Unit fixtures test parsing. The paired Packs test needs the real guest response. Hardware parity remains an owner bench check.

### DSP checkpoint before paired Packs (2026-12-16)

The six-second run with the unmodified 7474 application reached the DSP boot status check. The earlier short run caught it sending program words and could not identify where it would wait. The two observations have different acceptance criteria.

| Trace | What the run established |
| --- | --- |
| `build/rhythm-renode/usb-probe/dsp-client.log` | The guest clocks the DSP boot download over SPI2. The first 24-bit count was 8173. The trace observed at least 8192 word transactions including framing and later traffic. |
| `build/rhythm-renode/usb-probe/dsp-full.log` | At six simulated seconds the stack had return addresses `0x08031297` and `0x080312BD` in the core-0 status-query path. The guest sends `80 80 2B` followed by `40 00 00` and repeats while its readback is zero. The passive SPI fixture holds MISO low. USB still reported device address 0 and DCTL = 2 (soft-disconnected). |
| `build/rhythm-renode/panel-milestone-2/version-capture.json` | The earlier panel-only run recorded zero USB packets and zero MIDI frames. There is no captured version reply or paired Packs pass. |

To repeat the six-second observation, copy [dsp_boot_checkpoint.resc](../tools/rhythm-renode/dsp_boot_checkpoint.resc) into a fresh `--midi` stage made with the SPI observer. From that folder run `renode --disable-xwt --plain --console dsp_boot_checkpoint.resc` and retain the `DSP_CHECKPOINT` line. It includes the program counter, stack words, SPI observation and USB device state. The six-second trace cited above predates the byte-match counter.

The remaining dependency is an independently verified DSP-side implementation of this exchange. The return value's individual bits are unverified. The Arrhythmia SDK identifies a dual-core DSP56724 on the SPI bus. Its published engine harness runs CRE3 engines and does not supply the stock DSP boot/host protocol. [Upstream board notes](https://github.com/llcoolkm/arrhythmia/blob/9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30/docs/dev/hardware.md) and [DSP harness scope](https://github.com/llcoolkm/arrhythmia/blob/9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30/tools/dsp/emulator/README.md).

Since then a one-word stand-in on SPI2 answers this status query, so the boot continues to USB; see [How the Rhythm's main chip talks to its sound chip](RHYTHM_DSP_LINK.md) for the link and the roadmap to real DSP sound. When the live bridge attaches a card it swaps in the memory-backed stand-in (`RhythmDspStandIn.cs`), because with the one-word stand-in the firmware keeps resetting the sound chip and refuses file sessions.

The raw trace paths above are local to the test checkout. The repository keeps the model, test commands and findings. Once the endpoint produces a genuine 7474 reply, the paired runner can open Packs on the FM-1 and trace displayed names back to the Rhythm.

## Native SAVE investigation (#1231)

These probes run in Renode only. Keep the stage, images and traces local.
A file read can include the whole saved project. Use a **synthetic SD pack**
with a known project, distinct control slot and backed-up seed. An empty
Modules card cannot test a song. Do not point these commands at a drive.

### Storage control without Rhythm firmware

```sh
model=tools/rhythm-renode
renode=/path/to/renode
python3 "$model/sd_persistence_probe.py" --renode "$renode"
```

On Renode 1.17.1 this passed with three separate processes. The default
nonpersistent card accepted a 512-byte change at byte 4096 without changing
the 8 MiB seed. Opt-in persistence changed exactly that sector on a fresh
copy. The third process read the same sector from the copy. The probe calls
the SD model directly. It exercises neither the guest CPU nor FAT, DMA or
the stock SAVE command. The DSP and live bridge defaults remain nonpersistent.

### Find the guest switch

Use the prepared 7474 stage from the flash check above, including the
panel and USB board files, rhythm.bin and synthetic nor.bin. On the Windows
bench the stage was reported under
`C:\repos\cb-modules-offline\build\rhythm-renode\midi-verified-4`.
Run from Linux or a working WSL session with dosfstools and mtools.

```sh
stage=/path/to/midi-verified-4
python3 "$model/save_key_probe.py" --stage "$stage" --renode "$renode" --scan
```

This separate guest presses panel switches on an ephemeral synthetic card.
It checks the known Play switch and looks for one switch producing logical
button 25 down and up in coherent [devkit 09 input log pages](https://github.com/llcoolkm/arrhythmia/blob/9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30/tools/inputlog.py).
If the build lacks the log or the control fails, stop. Do not substitute
25 as a scan position. The log precedes input routing. A match alone cannot
tell whether stock firmware handled SAVE.

### Collect control traces

```sh
seed=/path/to/disposable-synthetic.img
run=$(mktemp -d)
trace() {
    python3 "$model/native_save_trace.py" --stage "$stage" --renode "$renode" \
        --observe-ms 5000 "$@"
}
trace --sd-image "$seed" --out "$run/baseline.json"
```

The default trace sends no panel actions. For an independently mapped
switch, set `position` and `bit` from the mapping and set `pack` and `slot`
to the **zero-based protocol IDs** of the synthetic project. These separate
launches test traffic and saved-file visibility. They do not select the
project or manufacture a live edit.

```sh
trace --sd-image "$seed" --out "$run/arm.json" --verified-save-key "$position" "$bit"
trace --sd-image "$seed" --out "$run/confirm.json" --verified-save-key "$position" "$bit" \
    --confirm --sd-output "$run/after.img" --read-project "$pack" "$slot"
trace --sd-image "$run/after.img" --out "$run/cold.json" --read-project "$pack" "$slot"
```

Only a new file can receive persistent SD changes. Discard incomplete runs.
The output image must hash to the next run's seed hash. Each fresh guest
reloads seed NOR, so internal-pack persistence remains untested.
The trace separates queued input, baseline, press and release, a bounded
post window and optional file-service readback. Time is guest poll time.
Two events in one poll have unresolved completion order. Keep raw transfers
including channel MIDI. The file-service ACK belongs to the readback.

### What counts as native proof

1. In a prepared, stopped guest verify the active SD pack and slot and
   record the old file. Make a distinctive unsaved edit in native RAM.
   Use `native_save_trace.capture(guest, verified_save_key=(position, bit),
   confirm=True, observe_ms=5000, read_project=(pack, slot))` on that **same**
   guest. Never retry a silent confirmation automatically.
2. Compare the exact edited field and saved bytes at the target, unchanged
   control slot, and a fresh process booted only from the exported storage.
   Load the control first, then the target. Verify the edit is actually
   applied. A matching file hash alone proves no live reload.
3. Compare arm-only, cancel, Save Lock, rejected or wrong destination, and
   unchanged native data with edited Buddy data. A candidate completion
   signal must distinguish these outcomes. Neither Grid's `AF 4B 01`,
   a project-selection beacon, an SD command nor elapsed time qualifies.
4. Freeze Buddy state at confirmation. Delay the native response and make
   a later edit. Verify the saved revision still matches confirmation.
   Only after native proof should the FM-1 commit Parts, Knobs and title,
   then check cold search by name. Preserve a recoverable prior native
   revision before promising recovery across same-slot interruption.

All reports leave native SAVE unverified. No physical or FM-1 remote SAVE
capability follows from a guest button injection.
