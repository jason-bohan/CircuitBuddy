# CircuitBuddy emulation roadmap

Updated 2026-12-18. A pass belongs to the named firmware build, stimulus and observed output.

| Milestone | Owner | Emulator status | Firmware build | Reproduce or inspect | Evidence and next acceptance check |
| --- | --- | --- | --- | --- | --- |
| FM-1 boot and USB readback | Pacdot | **Verified in emulation.** Boot, Mixer open/close and USB-device readback passed. | FM-1 `82304C25` | Run the [binary boot and USB commands](FM1_BINARY_EMULATION.md) with the pinned package and runner. | 240 × 240 screen captures, matching Mixer transitions and two USB readbacks for Mixer status and trim. Direct USB host operation is a separate check. |
| Rhythm boot and MIDI identity | Antigravity (guest capture), Codex (independent transcript check) | **Verified in Renode 1.17.1.** | Arrhythmia `7474` | `python tools/rhythm-renode/version_proof.py docs/evidence/rhythm-7474/version-capture.json` | The host sent the version query on endpoint 0x01 at 420 ms. The guest returned the version on 0x81 at 430 ms. [Raw USB packets and decoded MIDI](evidence/rhythm-7474/version-capture.json) |
| Paired Packs test | Pacdot, paired runner and bridge on Dot | **Rhythm identity prerequisite passed. Paired names pending.** | Rhythm `7474`, FM-1 reference `82304C25` | Open Packs with HOME held and tap EDIT on the emulated FM-1. Capture the first listing, rename a synthetic Rhythm slot, refresh, and capture the same slot again. | The two names must agree with the corresponding Rhythm replies, bridge traffic and FM-1 screens. |
| Rhythm panel Play/Stop → FM-1 Packs refresh | Codex team, local Firmware Bench | **Transport verified. SD directory blocked at file-session open.** | Rhythm `7474`, compiled FM-1 host | [Open the native Pack map](EMULATION_DASHBOARD.md#open-the-native-pack-map), press Play and Stop, then refresh. | Genuine MIDI Start and Stop from the guest. SEL sends a file-session request to that same guest. On the private Buddy image the reply is refusal `03`, with no confirmed names or project load. |
| Live test dashboard | Pacdot (dashboard), Codex (Rhythm capture import) | Standalone bench available. | FM-1 `82304C25`, Rhythm `7474` | Follow the [local dashboard instructions](EMULATION_DASHBOARD.md). | Reports each instrument separately. A paired Packs pass needs its own bridge and screen evidence. |

## Connection rehearsal and recovery

| Evidence | Reproduce | What the result establishes |
| --- | --- | --- |
| Host fixture | Build `circuitbuddy_host` and choose **Fixture** in [Connection Rehearsal](EMULATION_DASHBOARD.md#rehearse-a-connection). | Scripted replies supply project `04_Backbeat.ncs` and kick slot 37. Unplug during a read, reconnect and tap again. The fixture rejects the stale completion and reads `52_New.wav` in project `09_Second.ncs`. [Fixture assertions](../tests/bench/test_rehearsal_fixture.py) |
| Recorded guest reply | Run the version-proof command above on the checked-in capture. | The saved endpoint packets identify Rhythm build 7474. Importing the capture rechecks that earlier exchange. |
| Live paired emulator exchange | Use the [live runner](EMULATION_DASHBOARD.md#use-the-live-emulator-runner) with its staged Renode guest and compiled CircuitBuddy host application. | Build 7474 answers Settings, refuses the file-session open with error 03, then acknowledges session close. The recorded stop point precedes a project listing or waveform. [Exchange assertions](../tests/bench/test_rehearsal_live_emulators.py) |
| Physical pair | Use the [PC, direct and powered-dock diagrams](LAPTOP_FREE.md#choose-the-usb-host). | Awaiting observations for each setup. Record USB role, power, cold/hot attachment, fresh read after unplug and analog monitoring. Test release during a held note separately. |

## Hardware parity

| Comparison | Status | Evidence required |
| --- | --- | --- |
| FM-1 screen, audio and USB | Bench pending for side-by-side parity | Identify the installed build and compare the same gesture, response or audio interval on the physical FM-1. |
| Rhythm version and pack listing | Bench pending for comparison with Renode | Record physical and emulated replies to the same read-only request, with the firmware build and pack contents identified. |
| Paired Packs workflow | Bench pending | Compare the slot names and navigation for the same pack on the physical pair and the emulated pair. |

For a new result, update its row with the exact command, build identifier and a capture or log. Keep a partial boot, a genuine protocol reply and a physical comparison as separate observations.
