# CircuitBuddy emulation roadmap

Updated 2026-12-23. A pass belongs to the named firmware build, stimulus and observed output.

| Milestone | Owner | Emulator status | Firmware build | Reproduce or inspect | Evidence and next acceptance check |
| --- | --- | --- | --- | --- | --- |
| FM-1 boot and USB readback | Pacdot | **Verified in emulation.** Boot, Mixer open/close and USB-device readback passed. | FM-1 `82304C25` | Run the [binary boot and USB commands](FM1_BINARY_EMULATION.md) with the pinned package and runner. | 240 × 240 screen captures, matching Mixer transitions and two USB readbacks for Mixer status and trim. Direct USB host operation is a separate check. |
| Rhythm boot and MIDI identity | Antigravity (guest capture), Codex (independent transcript check) | **Verified in Renode 1.17.1.** | Arrhythmia `7474` | `python tools/rhythm-renode/version_proof.py docs/evidence/rhythm-7474/version-capture.json` | The host sent the version query on endpoint 0x01 at 420 ms. The guest returned the version on 0x81 at 430 ms. [Raw USB packets and decoded MIDI](evidence/rhythm-7474/version-capture.json) |
| Paired Packs test | ✅ Pacdot; files released | **Verified in live guest + compiled host.** | Rhythm `7474`, FM-1 main `a8190de` | [Warm refresh proof](#paired-pack-refresh-proof) | Production guest replies and bridge directory frames agree with both LCD captures. The same FM-1 and bridge processes stayed alive while a fresh Rhythm guest booted the renamed synthetic card. Binary-chip FM-1 and physical pair are separate. |
| Rhythm panel Play/Stop → FM-1 Packs refresh | Codex team, local Firmware Bench | **Transport and directory verified.** | Rhythm `7474`, compiled FM-1 host | [Open the native Pack map](EMULATION_DASHBOARD.md#open-the-native-pack-map), press Play and Stop, then refresh. | Genuine MIDI Start and Stop from the guest. SEL sends a file-session request to that same guest. The earlier refusal `03` was resolved by the memory-backed DSP stand-in; the production stock file service now listed the renamed cards. Project activation is separate. |
| Live test dashboard | Pacdot (dashboard), Codex (Rhythm capture import) | Standalone bench available. | FM-1 `82304C25`, Rhythm `7474` | Follow the [local dashboard instructions](EMULATION_DASHBOARD.md). | Reports each instrument separately. The paired Packs proof is now recorded below. |

## Paired pack refresh proof

On 2026-12-23, Windows/WSL ran Renode 1.17.1 with unmodified Rhythm 7474 (SHA-256 `726cec727bbb2c7e10b24886b8d6661d01ad82f8f55639e5d378dd6d7d2fad43`) and the native FM-1 host built from main `a8190de3a0fc7f92030bc51cb6705004cc22014d`. [#467](https://github.com/jason-bohan/CircuitBuddy/pull/467) previously proved cold-pair rename through the catalogue adapter; this run exercised the production stock file service and kept both the host and JavaScript bridge processes alive. After a genuine panel Stop, slot 1 (zero-based; LCD row 2) showed 00_Buddy. A separate Rhythm guest booted a private FAT image with that folder renamed to 00_Renamed. After genuine Stop and SEL refresh, the same host and bridge showed the new name and no stale row. Both private cards remained byte-identical during guest runs. The guest itself restarted; this is not a live hot-card rename or a physical-hardware pass.

[Before LCD](evidence/rhythm-7474/pack-refresh-before.png) · [After LCD](evidence/rhythm-7474/pack-refresh-after.png) · [Exact guest/bridge frames](evidence/rhythm-7474/pack-refresh.json).

Build the host with `python3 tools/build_fm1.py firmware --host`. Make two disposable synthetic FAT32 images from an offline Buddy fixture (never the physical card), with slot 1 named 00_Buddy and 00_Renamed respectively. Run:

```sh
python3 tools/rhythm-renode/pack_refresh_proof.py --stage PATH_TO_7474_STAGE \
  --before BEFORE.img --after AFTER.img --out NEW_DIR --slot 1 \
  --before-name 00_Buddy --after-name 00_Renamed
```

The runner checks the pinned guest, actual directory messages and bridge rows, unchanged card hashes, same native FM-1/bridge processes and changed LCD pixels. Inspect both PNGs for the exact printed name. It writes only local proof output.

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
