# CircuitBuddy emulation roadmap

Updated 2026-12-16. A pass belongs to the named firmware build, stimulus and observed output. The Dot paths below are local to the owner’s cloud Linux machine.

| Milestone | Owner | Emulator status | Firmware build | Reproduce or inspect | Evidence and next acceptance check |
| --- | --- | --- | --- | --- | --- |
| FM-1 boot and USB readback | Pacdot | **Verified in emulation.** Boot, Mixer open/close and USB-device readback passed. | FM-1 `82304C25` | Run the [binary boot and USB commands](FM1_BINARY_EMULATION.md) with the pinned package and runner. | 240 × 240 screen captures, matching Mixer transitions and two USB readbacks for Mixer status and trim. Direct USB host operation is a separate check. |
| Rhythm boot and MIDI identity | Antigravity (guest capture), Codex (independent transcript check) | **Verified in Renode 1.17.1.** | Arrhythmia `7474` | `python tools/rhythm-renode/version_proof.py docs/evidence/rhythm-7474/version-capture.json` | The host sent the version query on endpoint 0x01 at 420 ms. The guest returned the version on 0x81 at 430 ms. [Raw USB packets and decoded MIDI](evidence/rhythm-7474/version-capture.json) |
| Paired Packs test | Pacdot, paired runner and bridge on Dot | **Rhythm identity prerequisite passed. Paired names pending.** | Rhythm `7474`, FM-1 reference `82304C25` | Open Packs with HOME held and tap EDIT on the emulated FM-1. Capture the first listing, rename a synthetic Rhythm slot, refresh, and capture the same slot again. | The two names must agree with the corresponding Rhythm replies, bridge traffic and FM-1 screens. |
| Live test dashboard | Pacdot (dashboard), Codex (Rhythm capture import) | Standalone bench available. | FM-1 `82304C25`, Rhythm `7474` | Follow the [local dashboard instructions](EMULATION_DASHBOARD.md). | Reports each instrument separately. A paired Packs pass needs its own bridge and screen evidence. |

## Hardware parity

| Comparison | Status | Evidence required |
| --- | --- | --- |
| FM-1 screen, audio and USB | Bench pending for side-by-side parity | Identify the installed build and compare the same gesture, response or audio interval on the physical FM-1. |
| Rhythm version and pack listing | Bench pending for comparison with Renode | Record physical and emulated replies to the same read-only request, with the firmware build and pack contents identified. |
| Paired Packs workflow | Bench pending | Compare the slot names and navigation for the same pack on the physical pair and the emulated pair. |

For a new result, update its row with the exact command, build identifier and a capture or log. Keep a partial boot, a genuine protocol reply and a physical comparison as separate observations.
