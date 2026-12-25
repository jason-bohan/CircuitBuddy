# Removing the laptop: every bridge job, where it goes, what to measure, what order

OpenCode, 12 December 2026. Product 6 of
[the preserved product roadmap](ROADMAP-product-2026-12-12.md) (row 6, "Remove the laptop
from performance"). This page is the transport plan only: it inventories what
`web/fm1-bridge.js` and the modules it wires together do today, assigns each job to the
FM-1 as USB host, to the Rhythm module, or to the phone, names the message each needs,
lists the bench measurements that decide the shape, and fixes an order.

## Choose the USB host

USB carries **MIDI and SD file-service traffic only**—never assume USB carries the FM-1's sound into the Rhythm. In all three topologies below, **analog audio travels on a separate cable** (`FM-1 stereo out -> Rhythm Sample In L/Mono & R -> Rhythm Input Monitor -> Rhythm phones / master outputs`), and the **PC bridge** and **FM-1 USB host mode** are mutually exclusive.

| Topology | USB host | USB device(s) | Analog audio route | Hardware status |
| --- | --- | --- | --- | --- |
| **PC bridge** | PC (Chrome / Edge browser bridge) | FM-1 (device mode) and Circuit Rhythm (device mode) | `FM-1 analog out -> Rhythm Sample In -> Rhythm Input Monitor (Mn) -> phones / outputs` | Working; required today for SD trim writes, bridge-only kit overrides, and `cbSQ` archive saves ([save routes](SETUP_AND_RECOVERY.md#supported-save-routes)). |
| **Direct USB (no dock)** | FM-1 (host mode via 1.2 s **ENV** hold; supplies no 5 V VBUS) | Circuit Rhythm (device mode, own power) | `FM-1 analog out -> Rhythm Sample In -> Rhythm Input Monitor (Mn) -> phones / outputs` | **Unverified on physical hardware:** direct no-dock enumeration with independent power is an open bench check. |
| **Powered dock** | FM-1 (host mode via 1.2 s **ENV** hold) | Powered USB hub -> Circuit Rhythm (device mode) | `FM-1 analog out -> Rhythm Sample In -> Rhythm Input Monitor (Mn) -> phones / outputs` | Fallback when direct USB stays on **Looking for Rhythm**; physical dock enumeration and monitoring still need bench recording. |

### PC bridge

```text
                 ┌── USB data ── FM-1 (device mode)
PC (USB host) ───┤
                 └── USB data ── Circuit Rhythm (device)
FM-1 analog out ───────────────► Rhythm Sample In ──► Rhythm phones / outputs
```

Use this setup for the browser bridge. From the repository root, run
`python -m http.server 8716 --bind 127.0.0.1 --directory web`. Open the
[Rhythm sample bridge](http://127.0.0.1:8716/rhythm-samples.html) in Chrome
or Edge, click **Connect FM-1 bridge**, allow MIDI access and leave the tab
open. The FM-1 starts in device mode. If it was hosting the Rhythm, detach
the direct cable and hold **ENV** for about 1.2 seconds to return to device
mode before connecting it to the PC. Under **Rhythm kit**, choose the project
playing on the Rhythm and click **Follow drum waveforms**. If a port drops,
reconnect its USB data cable. The page watches for MIDI port changes. To
start a fresh session, click **Disconnect bridge**, then **Connect FM-1
bridge** and check the selected project. [Bridge walkthrough](USER_MANUAL.md#follow-a-physical-rhythm-drum)

### Direct USB

```text
FM-1 (host, own power) ◄──── USB data ────► Circuit Rhythm (device, own power)
FM-1 analog out ─────────────────────────► Rhythm Sample In ──► phones / outputs
```

The FM-1 supplies no USB bus power. Power both instruments and use the
**ENV** gesture in the [direct drum waveform procedure](#direct-drum-waveform-bench).
Whether the Rhythm enumerates on this cable with independent power is an
open hardware check. Note the cable and the FM-1 status before changing the wiring.

### Powered dock

```text
                                       external power
                                             │
FM-1 (host) ◄── upstream USB data ──► powered hub ◄── downstream USB data ──► Rhythm
FM-1 analog out ────────────────────────────────────────────────► Rhythm Sample In
```

Power the FM-1 and the hub. Use one hub, connect its upstream port to the
FM-1, and plug the Rhythm into a downstream data port. Repeat the direct
read below and record the hub model, port and returned filename. Physical
dock enumeration and audio monitoring need their own observations. In all
three diagrams, listen at the Rhythm and enable its external input monitor
for the FM-1. [Audio routing and monitoring](RHYTHM_AUDIO_ROUTE.md)

## Direct drum waveform bench

The FM-1 can now identify a USB MIDI device whose product name is Circuit Rhythm and read a native drum row's waveform. The simulator exercises both USB directions, including the actual requests, project sample assignment, WAV packets and checksum. Detection with the owner's direct cable, sustained transfer time and playing feel are **bench**.

1. Power both instruments. Open the saved Buddy Backbeat project on the Rhythm and enter Buddy Grid. Set the FM-1 to host by holding **ENV** for 1.2 seconds, release it, then connect the USB data cable between the instruments.
2. The FM-1 reports **Rhythm connected** when it identifies the USB device. Hold **GLO** to inspect the persistent USB Mode line in Settings. **Looking for Rhythm** means it is waiting. **Other USB MIDI device** means a MIDI interface connected under a different product name. Press **HOME** to leave Settings.
3. Stop the Rhythm and select **Sample**, kit **1**, then tap the kick row outside the finger pads. If the Rhythm has named its active project, the FM-1 reads that project's native slot and displays the verified filename and 100 peak pairs. Observe the first tap without reselecting anything. While Buddy Grid is open it names the applied project itself after a replug, about a second after the link returns (#1048). If it says **Reload the Rhythm project**, use the Rhythm's Projects view and hold Shift while pressing the active project pad (instant selection), then tap the row again. If still unknown, check MIDI Program Change Tx in Setup (Shift + Save, purple pad 30; pad 29 is Rx; Play exits Setup). See Novation's [MIDI setup appendix](https://userguides.novationmusic.com/hc/en-gb/articles/25494352755730-Circuit-Rhythm-appendix) and [project changes](https://support.novationmusic.com/hc/en-gb/articles/24060538791570-Keeping-multiple-Circuit-Tracks-and-Circuit-Rhythm-s-in-sync). No single-file guess; the 7474 replug announcement is still a physical bench observation.

The direct waveform follows native track assignments. FM-1 K1/K2 now send live Start/Length on a checked ordinary drum row (Tracks 1–7, unique confirmed channel); these are live MIDI edits, not SD writes or saves. Cached/unchecked or stale waves, busy USB, Track 8, and Buddy Play-owned tracks refuse. SEL or EDIT on a verified ordinary row opens Change Sample for the current pack. PLAY auditions the selected WAV locally on the FM-1 without a temporary Rhythm slot change; SEL rechecks the active pack/channel and tracked project before sending the live sample assignment. The Rhythm still needs to announce project changes; an unannounced same-pack switch cannot be inferred. No save or crop is performed. SD-backed crop and bridge-only kit overrides still require the laptop. Buddy Grid's FM-1 engine picker for tracks 3–8 and live play from its slot keyboard work without it ([USER_MANUAL.md](USER_MANUAL.md#select-an-instrument-or-open-its-grid), `firmware/hub-engines.h`). The project map lasts for the current session. Each row tap checks the active pack and reads the WAV again, so a replaced file can appear on the next tap. A row already read on this connection paints its last verified waveform at once, marked **Checking** in the title, while that read runs. While the Rhythm is playing, or an unknown MIDI clock has been received without Stop, ordinary drum and Kit reads wait rather than open the file service (which can stop playback). A cached waveform shows **Unchecked** until explicit Stop, when the latest requested row is read and checked; cold reads and Kit names wait too. A Start or unknown clock during a read retires incomplete data and retries after Stop. Leaving the waveform with HOME/FX/SEQ, changing projects/packs or unplugging cancels the deferred request. The physical check is [bench row 1.48d](BENCH_SESSION.md). The FM-1 keeps 100 peak pairs and the filename per row, never PCM (2.4 KB of pool). The check then shows **Rhythm waveform checked** or, if the audio changed under the same name, **Rhythm waveform updated** with the new peaks. A failed check leaves the old peaks marked **Unchecked** and forgets them. Unplugging, a pack or project change, a new sample on that row, or a different filename or file size also forgets them. Try a powered host adapter if the direct cable stays on **Looking for Rhythm**. Keep FM-1 audio connected to the Rhythm's audio input throughout.

### Repeat-preview cache bench (owner)

Use a disposable or backed-up project. This bench needs no writes, Save or firmware install.

1. Tap a kick row and wait for **Rhythm waveform ready**. Measure tap-to-visible separately from the logged **Wave start → Wave ready** interval. The latter was 935 ms on build BA98C992 ([#520](https://github.com/jason-bohan/CircuitBuddy/issues/520)); total tap-to-visible time has not been measured.
2. Press **HOME**, then tap the same row again. Expected: the same waveform appears immediately with **Checking** in the title, then **Rhythm waveform checked**. Record the time to first paint and to the check.
3. On the Rhythm, assign a different sample to that row, then tap it. Expected: no cached paint. The new filename and waveform arrive after a full read.
4. Load or reselect a project (even the same project), switch packs, or unplug and replug. Once the Rhythm confirms the active project, tap a row read earlier. Expected: no cached paint, one full read, and no waveform from the previous project. If the active project is unknown, follow the recovery steps below rather than guessing.
5. Play the pattern while repeating step 2. Compare Rhythm audio with and without the read, as in roadmap item 4. Expected: no new dropouts.

### Accepted repeat-preview behavior and deferred file identity

The [native USB replay](../tests/bench/test_direct_rhythm.py) replaces audio
under the same pack, project, slot, filename, and byte length. The file-open
reply is unchanged; the checksum arrives only after the data. The hub paints
cached peaks on a repeat tap and then verifies the WAV, showing the replacement
peaks if the file changed. An active-project reply alone would not resolve this case.

[#525 is closed on the owner's decision](https://github.com/jason-bohan/CircuitBuddy/issues/525#issuecomment-7995246193):
repeat Sample-track previews on the same link and project should paint at once,
while a first look after a replug or project load does one full read. Stock
Arrhythmia 7474 has no cheaper verified file-identity reply. The laptop bridge's
Sample-track cache currently sends its cached peaks without a verifying reread;
refresh Follow after an external sample replacement. Packs/Files previews are a
separate path and still read the WAV.

Do not reuse a stale waveform across connection or project changes. A future
negotiated file-identity capability could skip the verifying read only if it
covers every committed mutation, remount and external write, and binds its
reply to the current request/link. That is deferred, not an active #525 task.
Keep the [#520](https://github.com/jason-bohan/CircuitBuddy/issues/520) physical
reconnect/identity checks open; measure cold first paint, warm first paint and
verification separately on the dock.

### Recover a direct or dock connection

| FM-1 feedback | What to do |
| --- | --- |
| **Looking for Rhythm** | Check the FM-1 is hosting, the Rhythm has power and the cable carries data. Try the powered-dock wiring and record whether the status changes. |
| **USB MIDI name unknown** | A MIDI device connected but did not give its name, so the FM-1 cannot tell that it is a Rhythm. Unplug it and connect it again. |
| **Other USB MIDI device** | Remove the other MIDI device. Attach the Circuit Rhythm and wait for **Rhythm connected** before tapping the row. |
| **Rhythm unplugged** during a read | Reconnect, wait for **Rhythm connected**, then tap the drum row again. The old waveform is replaced by **Rhythm disconnected** until a fresh read finishes. |
| **Project changed** or **Project unknown** on the sample page | The Rhythm changed pack or project, so the waveform on screen no longer applies. Tap a drum row to read the new one. If the FM-1 then says **Reload the Rhythm project**, select the project on the Rhythm and tap again. After an unplug or power-up, check whether the Rhythm announces the project; otherwise reselect it as in step 3. A queued change while playing is not confirmation. The FM-1 never guesses from the projects saved on the card ([#520](https://github.com/jason-bohan/CircuitBuddy/issues/520)). **Save the Rhythm project** means the project playing has no file on the card yet. |
| **SD timeout - tap again** | Check the active project and card, then tap the row again. If the pack has several projects, reload the playing project first. |

Sources read for this page: `docs/ROADMAP-product-2026-12-12.md` row 6 and "Milestones in
dependency order"; [SECOND_SCREEN.md](SECOND_SCREEN.md);
[RHYTHM_FIRMWARE_DECISION.md](RHYTHM_FIRMWARE_DECISION.md); README §"Data path and
memory", §"Sequencing and optional Rhythm firmware"; `web/fm1-bridge.js`;
`web/engine-slots.js`; and, to name the jobs accurately, `web/rhythm-sample.js`,
`web/rhythm-kit.js`, `web/take-save.js`, `web/jacquard-live.js`, `firmware/app.c`,
`firmware/fm1.toml`, `rhythm-companion/grid.c`, `platform/fm1-base/include/plat.h`,
`platform/fm1-base/bsp/docs/USB_HOST.md` and
`build/product4-sdk/docs/dev/modules-reference.md` (all read-only).

## The answer on one page

| Destination | Takes | Cannot take |
| --- | --- | --- |
| **FM-1 as USB MIDI host** | The Rhythm's file service (lists, sample and project reads, WAV and `.ncs` writes, verify), Rhythm CCs and notes, MIDI clock in, its own take capture, the engine phrases (slot 1 stays pinned to WTS), the status screen, the one-card record. | Host mode stops USB audio, CDC and the USB mirror. The FM-1 supplies no 5 V to the Rhythm. Direct and powered-hub enumeration each need a bench result. Bulk traffic has to fit a 64-byte-packet endpoint and the host ring. |
| **Rhythm module (Arrhythmia)** | Pad grid input and lighting, page buttons, pattern writes into the native project (`MC_PW_WRITE`), kit-flag and layout gestures, the frame-accurate half of ownership. | 8-track phrase storage (module RAM is under 1 KB), any card file read or write (the host calls are note/param/MIDI/UI only; the SD picker is read-only), and **any MIDI input** — `host_midi` is output only, so it cannot receive a state message from the FM-1. |
| **Phone (BLE MIDI)** | The four second-screen views from FM-1 state (`FS` 0x10–0x32), Mirror as it is today. | Bulk audio. A 30 s mono 48 kHz slot is 2.88 MB; at BLE MIDI's packet rate that is minutes at best, so it is not a transport (estimate; measure only if it ever matters). Default: it shows, it does not command. |

Three consequences worth stating before the tables:

1. **Most of the `7D 43 42` ("CB") command namespace does not move — it disappears.** Those
   commands exist because the FM-1 had a second party. Once the FM-1 hosts the Rhythm it
   writes into its own track pool, reads its own state and draws its own screen; cmds
   16–18, 32–36, 48–57, 59–67, 69–70, 72–82 become function calls. Only the phone's
   `FS` stream and Novation's Rhythm protocol stay on a wire.
2. **The hard part is not the link, it is who plays the notes.** Today the browser owns
   every engine phrase and sends notes in real time (`JacquardTake`, `voiceChannel()`).
   A laptop-free performance needs an eight-phrase sequencer inside the FM-1. That is
   firmware scope, not transport scope, and it is what stage S5 exists for.
3. **The Rhythm module cannot be the state receiver.** Per
   the Arrhythmia SDK's `docs/dev/modules-reference.md`, a module's input events are pads, buttons and encoders, and
   `host_midi` only sends channel voice out. So the README sentence about the Rhythm
   caching "timestamped transport and pattern changes" has no path through a module; the
   Rhythm learns pattern state through its own project (`MC_PW_READ`/`WRITE`) instead.
   Not edited here; recorded as an open decision below.

## Inventory: what the bridge does today

Line references are the current working copies. "Moves to" is the target owner, not a
promise that it is easy.

### A. Link and session

| # | Job today | Moves to | Message it needs | Bench measure |
| --- | --- | --- | --- | --- |
| J1 | Find both ports by name, open them, survive unplug/replug (`connectBridge`, `refreshRhythm`, MIDI `statechange`). | FM-1 host | USB enumeration and the device product string (`plat_usb_host_name`, needs `APP_USB_HOST_NAME`); `plat_usb_lost` / `plat_usb_host_msg` on loss. | B1, B11 |
| J2 | Per-request token, sequence number, ACK, 3 attempts, 550 ms timeout, 2 s heartbeat (cmds 16/17/18). | Nowhere: both ends are one process | None | — |
| J3 | Tell the player what is happening (`report(...)` to the browser page; `cb_say` "Open laptop bridge" at `app.c:84`). | FM-1 screen; phone `PAGE`/`TITLE` | `FS` 0x11/0x12 if a phone is attached | — |
| J4 | Serialise all Rhythm file access (`navigator.locks "circuitbuddy-rhythm-files"`). | FM-1 host: single owner by construction | None | — |

### B. Rhythm library and files

| # | Job today | Moves to | Message it needs | Bench measure |
| --- | --- | --- | --- | --- |
| J5 | Read pack, file and project lists (`rhythmDirectory`; Novation `F0 00 20 29 01 63 03`, open `[64]`, request `[11]`, rows, close `[65]`). | FM-1 host | Same Novation SysEx, now originated by the FM-1 | B3 |
| J6 | Read a whole sample slot, counter-check and CRC32-verify (`fetchRhythmSample`, 12 MB declared ceiling). | FM-1 host | Novation read `[01]`…`[03]`, raw packets via `plat_usb_host_raw(1)` / `plat_usb_host_rx` | B3, B4 |
| J7 | Read the 169,092-byte RUSE project image and parse 8 slots plus start/length (`rhythm-kit.js:47–54`). | FM-1 host, streaming parse, or learn the map from CC 8/22/23 instead | Novation type-3 read, or no read at all | B3, B5 |
| J8 | Write a 48 kHz WAV take (≤30 s) and a `.ncs` project into a free named slot, then re-read to verify (`saveRhythmTake`, `saveRhythmProject`, 8192-byte blocks). | FM-1 host | Novation write `[01]`/`[02]`/`[03]`/`[07]` + verify read | B3, B9, B14 |

Standalone Resample SAVE now reports **Saved** only after a fresh directory confirms the named slot and the streamed WAV readback matches the written length and CRC (#856); **Slot NN unverified - keep take** leaves the take in RAM. No automatic rewrite. This is take SAVE only, not a claim that the dock can crop directly to a native drum pad or write every `.ncs` archive.

### C. Audio and peaks into the FM-1

| # | Job today | Moves to | Message it needs | Bench measure |
| --- | --- | --- | --- | --- |
| J9 | Build the 100-bin min/max overview and send it as cmd 33 with rate and frame count. | FM-1 (it already has a peaks builder, `cb_take_waveform`) | None on the wire; `FS` 0x21 `PEAKS` to the phone | — |
| J10 | Choose a target rate and band-limit resample in `OfflineAudioContext` (22.05 k editor, 12 k preview, 24 k otherwise, ≤32,768 frames). | FM-1 DSP | None | **B15** |
| J11 | Push PCM in 160-frame messages, one ACK each (cmd 34), guarded by token and sequence. | Nowhere: the FM-1 writes into `track_pcm` itself | None | — |
| J12 | Crop the fetched file to a 14-bit region for the editor (`region` path in `samplePackets`). | FM-1 host read + internal crop | A range read if the Rhythm supports an offset; otherwise whole file | **B4** |

### D. Rhythm kit follow

| # | Job today | Moves to | Message it needs | Bench measure |
| --- | --- | --- | --- | --- |
| J13 | Read the active pack and the eight track MIDI channels (query `F0 00 20 29 01 63 49 F7`, reply `F0 00 20 29 01 63 09 …`; `isSettings`, `rhythm-kit.js:14`). | FM-1 host sends the same query | Unchanged | B1 |
| J14 | Know each track's sample slot, start and length (`rhythm-kit.js:53–54`, image offsets `0x28cec`, `0x28d21`). | FM-1 host: parse the image once, or learn from CC 8/22/23 as the player taps | Novation read or CCs | B3, B5 |
| J15 | Write track parameters (CC 8 slot, CC 22/86 start, CC 23/87 length). | FM-1 host | Same CCs | B1 |
| J16 | Mirror Rhythm-side edits back to the FM-1 display (CC 8/22/23, notes, cmd 52/53). | FM-1 internal | None | — |
| J17 | Audition a slot and swap it for a preview (note on/off with a 700 ms timer, CC 8 around it). | FM-1 host | Note On/Off on the track channel + CC 8, as today | B8 |
| J18 | Crop-save to a destination pad: `cb_dest_mode` → cmd 69 → crop → write WAV → reassign CCs → cmd 70 status. | FM-1 host | Novation write + CCs | B9 |

### E. Sequencer and transport

| # | Job today | Moves to | Message it needs | Bench measure |
| --- | --- | --- | --- | --- |
| J19 | Relay and regenerate clock: browser pump at 25 ms pulses with 55 ms lookahead, tempo learned from the Rhythm's `F8`, forced Start/Stop, plus a short clock so an internally clocked Rhythm accepts a lone Stop (`jacquard-live.js:27–44`). | Rhythm is master; FM-1 follows (`bass_clock`: period learned, internal fallback after 500 ms) | `F8`, `FA`, `FC` (no SPP) | **B6, B7** |
| J20 | Own eight engine phrases and dispatch notes per slot (`JacquardTake`; `voiceChannel()` — bass on 8–12 and 15). | FM-1 firmware sequencer | Internal; phone gets `FS` 0x30 `PHRASE`, 0x31 `RACK` | B7, B8 |
| J21 | Play drum cells through the Rhythm and flip CC 8 around a hit so each cell uses its own sample (`kit.drumNote`). | FM-1 host | Note On/Off + the same CC 8 pair | B8 |
| J22 | Commit the WTS phrase into native track 7, bar 1 only, gates clipped to 96 (`jacquard-live.commit`). | Module `MC_PW_WRITE` (4 tracks × 32 steps), or the FM-1 playing notes the Rhythm records | `MC_PW_WRITE`/`MC_PW_READ` mailbox, or note+CC recording | **B12, B13** |
| J23 | Route gestures, patches and modes: `AF 75`, `BE` CC 22/74/93, record modes, first-note and line-input start, layout cmds 62/63, poly frames 57/64. | FM-1 internal (it already originates most of these) | `FS` to the phone only | — |
| J24 | Keep one transport: Start/Stop from either box, `stoppedByFM`, Stop handling (`jacquard-live.js:203–212`). | Rhythm master, FM-1 follow, one rule for who may stop | `FA`/`FC` both ways with an owner rule | B6, B7 |

### F. Persistence and recovery

| # | Job today | Moves to | Message it needs | Bench measure |
| --- | --- | --- | --- | --- |
| J25 | Keep the authoritative project in `localStorage`: `CircuitBuddy.Slots.<pack>.<project>`, `.Jacquard.*`, `.drumLayout`. | Card record (Product 5, `tools/project_store.py` format 2) + FM-1 flash for settings | The versioned record; two alternating revisions | **B10, B14** |
| J26 | Archive save/restore: phrase plus engine slots as JSON in a private `cbSQ` RIFF chunk inside a 1-frame WAV written to a Rhythm slot (`jacquard-live.js:8–16, 227–264`). | Same container, but now the only copy, written by the FM-1 host | Novation write/read of that WAV | B10, B14 |
| J27 | Stop every held note and invalidate state on loss (CC 123 on FM-1 and Rhythm, epoch counters, no duplicate notes on reconnect). | FM-1 host (`plat_usb_lost` releases hosted notes) + module tombstones | CC 123 / per-note Off on loss | B11 |
| J28 | Take capture handoff: FM-1 offers cmd 48, bridge reads 160 frames at a time, converts 22.05→48 kHz, writes the WAV, replies cmd 51. | FM-1 writes the take itself | Novation write | B3, B9 |

Standalone audition now uses a centered 63-tap integer low-pass before downsampling to its existing preview or load rate (#832); equal-rate input is unchanged. [Compiled hub regression](../tests/linked/test_hub_preview_antialias.py) compares passband and folded-tone power, exact frame counts, and short-sample edges. The filter uses the existing leased library page; the independently verified 22.05 kHz region Copy path is unchanged and is not claimed to match the browser's band-limited resampler.

## The three destinations in detail

### FM-1 as USB host

CircuitBuddy can switch the FM-1 into USB host mode with a roughly 1.2 s ENV
hold. The read-only direct waveform slice already requests the active pack,
reads the native project and WAV, and checks the sample before displaying
it. The host fixture exercises that path; it does not verify a physical
cable, dock, or sustained transfer. Direct file writes and other bridge
features are separate. See the [Firmware Bench walkthrough](EMULATION_DASHBOARD.md#rehearse-a-connection).

Limits that shape the plan (`platform/fm1-base/bsp/docs/USB_HOST.md`):

- Full-speed USB-MIDI 1.0 only, endpoint packets ≤64 bytes, up to seven hub ports, one
  active device, no nested hubs. Large Novation SysEx therefore arrives as many packets;
  the raw ring is 64 packets and back-pressures instead of dropping, so the drain rate is
  the throughput.
- No VBUS: the Rhythm must get power independently of the FM-1’s port. Try a
  single externally powered hub or adapter if the direct cable does not
  enumerate. A battery-powered Rhythm is not proof a particular cable works.
- Entering host mode stops USB audio, CDC and pending device SysEx/mirror traffic. **The
  laptop bridge and the standalone link are mutually exclusive**, and flashing needs
  device mode. Boot is always a device, so the standalone flow needs a remembered
  preference applied just after boot, or the ENV gesture every power-up (B11).
- Enumeration blocks the main loop "sometimes for seconds" behind a hub, while audio
  interrupts continue. The bench must confirm no audible gap (B2).
- 500 ms without a completed transfer ends the session; the port retries a direct device
  once per attachment.

What this destination buys: the bridge's entire file layer becomes FM-1 code with no new
transport invented — the Rhythm's pack-and-slot service, as reverse-engineered by
Companion and implemented in `rhythm-sample.js`, is the same thing the browser speaks.
What it costs: CRC32, 7-in-8 unpacking, RIFF parsing, a resampler and a WAV
writer in firmware; and a second look at `track_pcm` (384 blocks × 128 frames, 2.23 s at
22.05 kHz) because a 30 s crop can only be *written* through, never held.

### Rhythm module

Evidence: `rhythm-companion/grid.c` (`_Static_assert(sizeof(struct grid) <= 0x3d0 - MC_RAM)`,
mailbox at `0x3f4`, status at `0x3d0`), and the Arrhythmia SDK's `docs/dev/modules-reference.md`: 768 B of module RAM,
~94 Hz frame (10.6 ms), pattern write on host ABI 4 (firmware 0.3.0; devkit 7228 is ABI 3),
request block 1,328 B for ≤4 tracks × 32 steps, module image ≤13,520 B with the trailer,
SD picker read-only, and — decisive here — **no MIDI input and no file calls**.

So the module owns gestures, lighting and pattern coherence, and nothing else. It cannot
hold the eight phrases, cannot move a byte between the boxes, and cannot receive a state
message. Its `MC_PW_WRITE` path is still the cheapest way to make the FM-1's phrase and the
Rhythm's native project agree without a laptop, at the cost of the ABI-4 floor and the
4-track limit (B12).

### Phone

The protocol is already specified and decoded (`SECOND_SCREEN.md`, `LogicalState.c`). Its
worst state load is under 2 KB/s and its largest message 58 bytes, so the same `FS`
messages fit inside one 64-byte USB packet — but they are for the phone over BLE, not for
the Rhythm. Mirror stays as the fallback for older builds. The phone never becomes the
only copy of anything; the FM-1 stays complete on its own.

## Bench session before any code

One session, about 90 minutes, reusing the rig from
[RHYTHM_FIRMWARE_DECISION.md](RHYTHM_FIRMWARE_DECISION.md) (its items 1–8 still stand; this
table adds and reuses them). Back up the card first. Record the Arrhythmia release, devkit
build and FM-1 build. Paste the filled table into `docs/bench/laptop-free-<date>.md` (create the `docs/bench/` folder first).

| # | Measure | How | Decides |
| --- | --- | --- | --- |
| B1 | Does the Rhythm enumerate on the FM-1 host, direct and behind a powered hub? Product string? | ENV hold to host mode; watch `USBH_MSG_MIDI` / the product name on screen | J1, J13–J15; whether stage 1 exists at all |
| B2 | Audible gap or timing slip while enumerating and while a transfer runs | Play a two-bar loop, connect, transfer, listen and record | Stage 1 exit |
| B3 | Throughput: read a 4 s slot, a 30 s slot, the 169 KB project; write a 2 KB WAV | Time each from request to verified end; note the drain rate and any stall | J5–J8, J10, J28 |
| B4 | Does the file service accept a read with an offset / short range? | Send the documented request with a non-zero start block and compare | J12 (windowed editor reads) |
| B5 | Project image read while the transport plays | Repeat B3's project read during playback | J7, J14 |
| B6 | Is the Rhythm a usable clock master: does it send `F8` when internally clocked, and `FC` on stop, or does clock just stop? | Capture its MIDI out while playing and stopping | J19, J24 |
| B7 | FM-1 clock follow: jitter over 5 min, tempo 40/120/240, start alignment, arp on the beat, the 500 ms internal fallback | Record both outs; compare bar starts; change tempo deliberately | J19, J20 |
| B8 | Pad → note latency, both through the host link and through the module | RHYTHM_FIRMWARE_DECISION item 7, plus the module path | J17, J20, J21 |
| B9 | Save-to-pad end to end: crop, convert, write, verify, and an interrupt mid-write | Time it; pull the cable at the block boundary | J18, J8 |
| B10 | Record payload: bytes of today's `cbSQ` archive with eight tracks and takes; slots left in a pack after two revisions and their audio | Build the record with `tools/project_store.py`; compare with the archive | J25, J26 |
| B11 | Host-mode UX: ENV toggle, what the screen says, a remembered boot preference, BLE mirror still alive | Power-cycle in each mode, phone attached | J1, J3, J27 |
| B12 | Module ABI on the unit: 4-track/32-step write OK, and does the picker start it at power-on? (it does not start by itself) | Install on a spare card; run `grid.c`; power-cycle | J22 |
| B13 | Ownership handover: module owns pads, then leaves; native lighting and held notes intact | Alternate Grid and native views while playing | J22, J23 |
| B14 | Card pull during a record write; last valid revision still loads | Product 5's exit test, now with two revisions on the card | J25, J26 |
| B15 | Resampling on the FM-1, both directions: 48 k→22.05 k for the editor, 22.05 k→48 k before a take is written (the Rhythm service expects 48 k) | Use the firmware test hooks; run while drums and WTS play; record block time, underruns and the audible difference | J10, J28 |

**B15 audition follow-up (#832, physical pending):** On the powered hub with the bridge closed and Rhythm stopped, audition a backed-up scratch pack's 48 kHz sample with a known bright tone and a low tone. Compare Preview (12 kHz cap) and loaded sample playback (24 kHz cap) against the laptop bridge, at the same safe output level. Listen for a spurious lower tone, onset/ringing, and any new click; time each verified read and record the FM-1 render-miss delta as in [bench row 2.4](BENCH_SESSION.md#phase-2--toward-no-laptop-about-65-min). Do not run a card session while the Rhythm plays. No saving is needed.

**B15 clock guard follow-up (#851, physical pending):** Join a Rhythm that is already playing with MIDI Clock Tx on. With fresh clock but no Start observed, opening Packs/Preview/Load/Copy must refuse (or cancel a read already in flight). Press Stop on the Rhythm and retry: an explicit Stop permits the read even if clock continues, unless Start, Continue, the Buddy Grid playing bit, or the FM-1's own transport says otherwise. Record whether the real Rhythm continues clock while stopped; this is a synthetic test case, not an assumption about the unit. The same guard covers FM-1 PLAY and other SD clients: clock or LED silence alone never establishes Stop, and known Stop permits a new FM-1-led Start even if idle clock continues. A successfully sent FM-1-led Stop counts without an echo; a queued Stop blocks until it can be sent. FM-1 PLAY during automatic parts recall closes that read before starting and retries it after Stop; during an explicit parts SAVE or backup verification it refuses with **Finish parts SAVE first**. A refused Play does not start later on its own; tap PLAY again after the save resolves. The same protection applies after HOME during a deliberate Buddy Play knob SAVE or confirmed Resample take SAVE, including verification: **Finish knob SAVE first** or **Finish take SAVE first**. [Bench row 1.33d](BENCH_SESSION.md). See [bench row 1.38c](BENCH_SESSION.md). Disconnect/reconnect invalidates the old Stop evidence. [Compiled hub regression](../tests/linked/test_hub_clock_read_guard.py); no SD save.

What a usable result looks like, so the owner can stop early:

- **B1** reports MIDI (not `NOMIDI`), the product string names the Rhythm, and a held note
  is not cut by the connection.
- **B2** has no click at the audio output while enumerating or transferring.
- **B3** reads a 4 s slot in seconds and a 30 s slot in well under a minute, with no retry;
  the 169 KB project read completes first time. Record the rate, not just "it worked".
- **B4** either returns only the requested range, or answers no. No answer means the
  editor fetches whole slots.
- **B6/B7** show the Rhythm emitting clock and Stop while internally clocked, and bar
  starts within a sixteenth after five minutes at 120 BPM and after a tempo change.
- **B12** returns `MC_PW_OK` for a 4-track write on the unit, not only in emulation.
- Any failure stops the stage that needs it; write it in the bench file rather than
  working around it.

## Order to do it

Each stage names what it deletes from the bridge, so the laptop's role shrinks visibly
instead of lingering. Do not start a stage before its gate passes.

**S0 · Measure (B1–B15).** No code. Gate: a filled table, and a decision on B1 and B4. If
B1 fails (no enumeration, or no power on the port), the FM-1 has no host link, the phone is
not a bulk transport, and Product 6 needs another answer — say so in ROADMAP.md and fold
the evidence into the B/C firmware decision rather than building around it.

**S1 · Link and mode.** FM-1 host mode as a first-class state: remembered preference,
product-string identification, `plat_usb_lost` releasing hosted notes, a screen line that
says which mode is live. Deletes J1, J2, J4; replaces the "Open laptop bridge" message.
Gate: B2 and B11 — plug, unplug, power-cycle, still no stuck notes.

**S2 · Clock and transport.** Remove the browser clock pump. Rhythm masters `F8`/`FA`/`FC`;
FM-1 follows and keeps its fallback. Deletes J19, halves J24. Gate: B6, B7 — five minutes
without drift, tempo change, start from either box, stop from either box.

**S3 · Rhythm state, peaks only.** Directory and settings reads, CC 8/22/23 in both
directions, track map from the image or from taps, the 100-bin overview built on the FM-1.
No PCM yet. Deletes J5, J13–J16; rewrites J14. Gate: tap a row with no laptop, see the
name and waveform, move start/length, audition, unplug and recover.

**S4 · PCM on demand, and writes.** Whole-file or range reads (B4), FM-1 resample (B15),
take capture written directly, crop-save to a pad with verify. Deletes J6, J9–J12, J18,
J28. Gate: the M1 and M2 exit tests in `docs/BENCH_M1.md`, run with the laptop off; B9 and
B14.

**S5 · Sequencer ownership.** FM-1 holds eight phrases and plays them; the Rhythm module
takes pad ownership and `MC_PW_WRITE` keeps its native project in step. Deletes J20, J21,
J23 and replaces J22. Gate: Product 4's gestures with the laptop off; B8, B12, B13.

**S6 · One card, two revisions.** Promote the `cbSQ` container from a WTS archive to the
whole project record, with audio written and verified before the revision that names it.
Deletes J25, J26. Gate: Product 5's cold-start, power-cycle and interrupted-save tests.

**S7 · Phone, optional.** Wire the logical sender to the state the FM-1 now holds;
show-only until reconnect is proven. Gate: disable the phone mid-edit and finish locally;
Extended view while the FM-1 stays usable; B8 for any phone that may command.

**S8 · Split the build.** Ship the standalone flow as the product and keep the bridge as a
documented fallback (path A in the firmware decision) plus the developer build. Update
README §"Sequencing" and the manual's "Control link, planned" row only when S1–S2 pass.

Why this order and not another: S1 fails cheaply before any sequencer work; S2 removes the
most fragile bridge job (a browser pump that can stall) while the rest is unchanged; S3
proves the file service with the least firmware risk (read-only, no DSP); S4 is the only
stage that needs a resampler and a writer; S5 is the largest and depends on the clock and
on the module ABI; S6 needs S4's writes and S5's ownership to mean anything; S7 depends on
S1 (BLE must survive host mode); S8 is documentation and packaging.

## What deliberately stays on the laptop

The development setup stays, as Product 7 requires: the native simulator, the web lab,
`web/fm1-bridge.js` as path A, the Node and Python tests, the design renderers,
`tools/second_screen_preview.py`, `tools/project_store.py` as the format reference, and
the audio-capture rig for B8. The bridge stops being shipped for performance; it does not
stop being maintained until S5 and S6 pass on hardware.

## What this plan does not fix

- **Polyphony and DSP headroom** (Product 3). Eight voices on the Rhythm is a separate
  measurement; B3 and B8 only tell us what transport costs.
- **The B/C firmware decision.** S0 feeds it; it does not replace it.
- **Audio routing.** FM-1 stereo out into the Rhythm inputs and the master from the Rhythm
  stays as it is; host mode changes USB audio, not the analog path.
- **The 1.49 s take / 2.23 s pool ceiling.** Long audio lives on the Rhythm card; the FM-1
  edits a window. If B4 says the service cannot read a range, the editor's zoom needs a
  different answer than "fetch the whole slot".

## Open decisions

1. **Remembered host mode vs. the ENV gesture.** Boot is always a device. A preference
   written by the app is friendlier; it also means the laptop cannot attach until the
   player chooses device mode. Decide after B11.
2. **README's lane-cache sentence.** It assumes the Rhythm can receive timestamped state.
   Through a module it cannot (no MIDI input). Either the module writes the native
   pattern (S5) and the sentence is rewritten, or the claim goes. Not edited here.
3. **Track map at cold start.** Parse the 169 KB image once (costs a full read at every
   power-up) or learn the eight rows as they are tapped (fast, but incomplete until then).
   B3 and B5 decide.
4. **Where the eight phrases live.** FM-1 flash (if the build leaves room) with the project
   record as the backup, or the card record as the only copy with the FM-1 loading on
   project select. Product 5 says one authoritative record; that argues for the card, which
   makes the FM-1 a loader and sharpens the cost of a missing card.
5. **Whether the phone may ever command.** Default no. If yes, it needs a command set with
   an owner rule (who wins when the FM-1 and the phone disagree) and B8's latency.
