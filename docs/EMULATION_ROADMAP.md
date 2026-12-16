# CircuitBuddy emulation roadmap

Updated 2026-12-16. A pass belongs to the named firmware build, stimulus and observed output. The Dot paths below are local to the owner’s cloud Linux machine.

| Milestone | Owner | Emulator status | Firmware build | Reproduce or inspect | Evidence and next acceptance check |
| --- | --- | --- | --- | --- | --- |
| FM-1 boot and USB readback | Pacdot | **Verified in emulation.** Boot, Mixer open/close and USB-device readback passed. | FM-1 `82304C25` | Run the [binary boot and USB commands](FM1_BINARY_EMULATION.md) with the pinned package and runner. | 240 × 240 screen captures, matching Mixer transitions and two USB readbacks for Mixer status and trim. Direct USB host operation is a separate check. |
| Rhythm boot and MIDI identity | Antigravity: renode-usb (capture), verifier (validation). Codex delivered the flash and panel checkpoint. | **USB enumeration reported with a modeled nonzero DSP status. Version verification pending.** | Arrhythmia `7474` | Reproduce the [idle-low control](RHYTHM_RENODE.md#dsp-checkpoint-before-paired-packs-2026-12-16). Validate the new capture with `python3 tools/rhythm-renode/version_proof.py <capture.json>`. | The idle-low control counted 3,133,309 SPI2 queries for selector 0x802B in six simulated seconds. Antigravity reports attach and enumeration after supplying a nonzero status. Link its model revision, direction-labelled endpoint capture and verifier result when available. |
| Paired Packs test | Owner (Dot), paired runner and bridge | **Waiting for the verified guest version capture.** | Rhythm `7474`; record the FM-1 package hash used by the paired run. Standalone reference: `82304C25`. | On Dot, inspect the existing run with `cat /workspace/scratch/abf81058bfad/cb-pair-lab/run-3/rhythm/boot.log`. Entry point: `run-3/paired_preflight.py`; record the actual launch command with the first paired run. | Open Packs on the FM-1. Trace a slot name from the emulated Rhythm’s pack listing through the bridge to the FM-1 screen. Change a name in the synthetic pack data and repeat to establish its origin. |
| Live test dashboard | Owner (Dot) | **Planned.** Terminal logs and an FM-1 capture exist. | Display both run-specific builds. Current reference builds: FM-1 `82304C25`, Rhythm `7474`. | Inspect existing outputs on Dot: `ls -R /workspace/scratch/abf81058bfad/cb-pair-lab/run-3`. Dashboard launch command pending implementation. | First pass: the dashboard shows the capture and current per-device progress from a run, including a blocked Rhythm or pending pair check. |

## Hardware parity

| Comparison | Status | Evidence required |
| --- | --- | --- |
| FM-1 screen, audio and USB | Bench pending for side-by-side parity | Identify the installed build and compare the same gesture, response or audio interval on the physical FM-1. |
| Rhythm version and pack listing | Bench pending for comparison with Renode | Record physical and emulated replies to the same read-only request, with the firmware build and pack contents identified. |
| Paired Packs workflow | Bench pending | Compare the slot names and navigation for the same pack on the physical pair and the emulated pair. |

For a new result, update its row with the exact command, build identifier and a capture or log. Keep a partial boot, a genuine protocol reply and a physical comparison as separate observations.
