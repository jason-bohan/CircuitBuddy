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

The next check is to identify the event that makes the guest initialize USB, then capture enumeration, its real MIDI endpoints and a reply. Send the read-only vendor version query `F0 00 20 29 00 70 F7` to the guest. Save a direction-labelled capture and run `python3 tools/rhythm-renode/version_proof.py capture.json`. The checker accepts a matching 19-byte response from the capture and decodes build 7474. Its unit fixtures test parsing only. The paired Packs test requires a real inbound reply from the captured endpoint. Hardware parity remains an owner bench check.
