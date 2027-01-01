# Second screen: the iPhone app as a logical display

Claude Code, 12 December 2026. Owner direction: a logical second screen in our own iPhone app (`ios/CircuitBuddyDisplay`).

CircuitBuddy Display requests instrument state over Bluetooth MIDI. After HELLO it draws the waveform, notes, kit or rack in landscape at the iPhone’s resolution. Older firmware can stream its 240 × 240 pixel picture to the same app. The native build and physical connection are awaiting owner verification.

Designs: [design/second-screen/](../design/second-screen/) ([sheet](../design/second-screen/second-screen-sheet.png)), drawn by `render_second_screen.py` at 844 × 390 pt × 2. Same palette, font and zones as the FM-1 panel system: a header band in the domain colour, a stage, and a K1 | K2 strip that matches the FM-1's.

## The five views

| View | Shown when the FM-1 is on | What the phone adds over the FM-1 |
| --- | --- | --- |
| **Sample editor** | Sample · Trim / Loop / Save | The full-width waveform with a time grid; each marker labelled with its own time; the loop body shaded; a whole-file overview bar; the playhead while a key is held |
| **Phrase** | Phrase grid, Bass, WTS | Eight bars at once with a keyboard; bars already recorded vs the one being recorded; the drum loop as a lane underneath, faded after its first pass; off-screen note hints |
| **Song** | Kit page with nothing held, or the phone's own Song tab | All eight tracks against bars: engine icon, name, loop length repeating faded, OXI track states (selected solid white, active soft colour, muted unlit), the playhead |
| **Kit** | Kit page | Eight big pads with each sound's waveform; hits flash; the selected pad has a white frame |
| **Buddy Play** | Buddy Play page | Wider pitch-reactive LED field, all 20 controls in five groups, live selected/held/tail/free native tracks and the selected preset/pack. No local audio or writes. |

The FM-1 stays complete on its own. The phone only shows more; it never holds the only copy of anything.

## Follow vs Pin, logical vs pixel display, and supported connections

- **Logical display vs pixel mirror.** When the FM-1 answers `0x02` with `HELLO`, the companion receives structured instrument state (`PAGE`, `PHRASE`, `PEAKS`, `KIT`, `RACK`, `ENGINE`, `TRANSPORT`, `STATUS`) and renders at the companion screen's own resolution. Do not describe or treat the logical screen as a 240 × 240 pixel mirror. Only older firmware that ignores `0x02` and replies to `00`/`01` streams a 240 × 240 pixel picture; on that fallback path, the iPhone app displays the mirrored 240 × 240 frame and logical-only views such as **Song** are unavailable.
- **Follow vs Pin.**
  - **Follow (`Follow FM-1` on / `Live`):** Tracks the FM-1's active page and selected track in real time. Tapping **Song** inspects all eight rack slots on the companion without changing the FM-1's edit target, and tapping **Live** returns to the active page.
  - **Pin (`Follow FM-1` off):** Freezes the current companion view (for example, a Phrase roll or Sample waveform) while you switch tracks or edit another slot on the FM-1. Incoming state continues to update in the background; turning **Follow FM-1** back on catches up immediately to the FM-1's live view.
- **Supported connections:**
  - **iPhone app (`ios/CircuitBuddyDisplay`):** Connects over **Bluetooth MIDI** (`BLE`). Requests logical state (`0x02`) and falls back to the 240 × 240 pixel mirror (`00`/`01`) if no `HELLO` arrives. Physical iPhone pairing and BLE timing require an owner bench check in Xcode.
  - **Browser viewer (`web/second-screen.html`):** Connects over **USB Web MIDI** (**Connect FM-1** in Edge/Chrome) for live logical state and the `STATUS` audio-load / dropout readout, or replays saved `.syx` captures via **Open recording**. It uses the logical stream only (not the legacy pixel-mirror fallback).
  - **Audio routing:** Neither Bluetooth MIDI nor USB MIDI carries audio; keep FM-1 analog audio routed into the Rhythm or your monitor path.

## Protocol (Bluetooth MIDI SysEx, existing "FS" namespace)

All messages are `F0 7D 46 53 <cmd> <payload, 7-bit> F7` and fit in one 58-byte fragment, as the pixel rows do. Numbers above 127 are sent as 7-bit pairs, low byte first.

**Negotiation.** The phone sends `F0 7D 46 53 02 F7` ("logical, please"). An FM-1 that supports it answers `HELLO`. One that doesn't, ignores the request and keeps answering `00`/`01` with pixels. The app then shows the mirrored picture, as it does today. Neither side needs updating at the same time.

| cmd | Name | Payload | Sent |
| --- | --- | --- | --- |
| 0x10 | HELLO | protocol version, feature bits | once, in reply to 02 |
| 0x11 | PAGE | page id, track 1–8, engine type, revision | on page change |
| 0x12 | TITLE | chunk index, up to 40 ASCII bytes | on page change (filename, engine name) |
| 0x13 | KNOBS | K1 label id, K1 position 0–127, K1 number (2 bytes), K2 the same. Label ids: 1 Loop in, 2 Loop out, 3 Cutoff, 4 Resonance, 5 Start, 6 Length, 7 In, 8 Out, 9 Scan. Numbers are ms for 1, 2, 7, 8 and raw values otherwise | when a knob moves |
| 0x14 | TRANSPORT | playing, recording mode, bar, step, tick 0–95, BPM ×10 | on every step; the phone interpolates ticks |
| 0x15 | STATUS | FM-1 audio load (% of the render budget, `plat_cpu_pct`), xruns since boot (2 bytes), reserved (2). Optional 7-byte extension: standalone Rhythm WAV phase (0 none, 1 reading, 2 verified, 3 incomplete), elapsed ms u28 (four base-128 bytes), FM-1 render-miss delta u14. Duration and delta are zero unless verified; saturated values are lower bounds. Legacy 5-byte readers ignore the tail. Under link backpressure, the sender omits the timing tail rather than taking packet room from the phrase; browser and native scenes treat absent timing as unavailable. | once a second; read timing covers file OPEN request to verified WAV footer, not project lookup or physical Rhythm audio |
| 0x16 | ENGINE | Scan, chorus mode (0–3), tone, then Bass cutoff, resonance, Poly (0/1), arp (0–3; 0 when no Bass slot); then appended Chord quality, voicing, strum, held root (bytes 7–10) and FM ratio index 0–7, depth, feedback, decay (bytes 11–14); on the Organ page registration and Rotor (15–16); on the Bass page bytes 15–16 are 0 and bytes 17–23 carry Bass env mod, decay, accent, drive, wave, slide (0–127 each) and preset 0–15 (16: Custom). Shorter readers ignore the tail | on the WTS, phrase, Bass and FX pages when a value changes; sent after phrase notes so it never delays them |
| 0x20 | MARKERS | trim in/out, loop in/out (0–16383 each), active pair, fine flag, duration ms | when a marker moves |
| 0x21 | PEAKS | first bin, up to 20 min/max pairs in the current VIEW | after VIEW, 100 bins in five ordered fragments |
| 0x22 | CURSOR | position 0–16383, 0x7F7F = none | while a key is held (≤ 30 Hz) |
| 0x23 | DESTINATION | pad 1–8, replaced sound name id, state (choosing / writing / verifying) | Save to pad |
| 0x24 | VIEW | absolute visible start and end, each u14, low 7 bits first | before a new set of peaks, including a refinement of the same range. Clear previous bins. The default for older senders is 0–16383. Markers and cursor stay in whole-file coordinates. |
| 0x30 | PHRASE | track, bars, bar index (bit 6 set: continues the previous message for that bar, so a busy bar spans several), then up to 7 notes: start tick (2 bytes, 96 per bar, absolute), length ticks (2), pitch, velocity, flags (1 attack, 2 chord). The first message for a bar replaces that bar's notes; a new track starts fresh; growing a phrase preserves earlier bars | per bar, after PAGE; on each edit |
| 0x31 | RACK | 8 × (engine type, loop bars, state: empty/active/selected/muted), in Buddy slot order. Type 8 shows Formant in its assigned slot even when another engine occupies Buddy slot 8. | on change |
| 0x32 | KIT | held mask (bits 0–6, then bit 0 of the next byte for pad 8; bits 1–3 of that byte: last hit), selected pad 0–7, 8 colour indices | on pad change |
| 0x33 | PADPEAKS | pad 0–7 and exactly 16 ordered min/max pairs (32 bytes, 0–127) | once per available pad in the Kit snapshot |
| 0x34 | PADNAME | pad 0–7 and up to 48 printable ASCII filename bytes | once per pad in the Kit snapshot |
| 0x35 | BUDDY | exactly 48 bytes: PAGE revision u14; preset 0–80 (127 unknown); knob page 0–4; focused knob 0–19; flags bits 0 ready, 1 loop, 2 effective mono; Rhythm pack slot (127 unknown); bend range 2 or 12; Mod period ms u14; selected track mask u14; 20 raw knob bytes in firmware BPK order; 8 voice phases (0 unavailable, 1 free, 2 held, 3 fading); 8 pitches (29–103 if held/fading, otherwise zero) | on Buddy Play state changes, after PAGE (page 18, engine 9). A changed preset or ready state starts a new PAGE revision and TITLE is the preset alias. |

**Browser load rehearsal.** Connect FM‑1 and wait for live STATUS. Select **Reset load stats** before each pass. The readout compares current load, the highest reported one-second sample, and new dropouts since reset. It is not a true audio-block peak and says nothing about Circuit Rhythm DSP load. Disconnecting hides the readout; a lower firmware count starts a fresh measurement after reboot. A saturated counter is explicitly marked. File replay never updates this live readout.

**Ordering and loss.** Each port finishes a queued fragment before advancing. PAGE starts a new revision and clears page data. Fragments depend on ordered delivery and have no individual revision tag. USB requests replay a snapshot. BLE keepalives maintain the active subscription; a fresh BLE session replays it. After HELLO and PAGE, the sender puts controls (TRANSPORT, KNOBS, MARKERS, CURSOR, DESTINATION, KIT, ENGINE) ahead of bulk (STATUS, RACK, TITLE, VIEW, PEAKS, pad data, PHRASE). A decoder must not depend on any order other than PAGE first; see [DISPLAY_FEEDBACK.md](DISPLAY_FEEDBACK.md#controls-ahead-of-bulk-transfers-slice-8).

A transport past bar 64 appends a three-byte little-endian base-128 bank number after the seven-byte payload. Bar and phrase positions are local to the 64-bar bank. Changing banks starts a PAGE revision. For times over 16,383 ms, MARKERS appends one four-byte base-128 duration, and KNOBS appends both full times in the same encoding. The original u14 fields saturate for older viewers. A DESTINATION with state zero closes the save dialog.

**Budget.** The worst case while playing is TRANSPORT per sixteenth (8 per second at 120 BPM), plus CURSOR or KNOBS at 30 Hz: under 2 KB/s. A pixel frame is 115 KB before run-length coding.

## Work plan

1. **Firmware** (`firmware/phone-display.h`; small hooks in `firmware/app.c` once Codex releases it): answer `02`, then send the messages above from state the FM-1 already holds. Keep the pixel path for older apps.
2. **iPhone app.** The Xcode target includes the stream decoder, six landscape views, and the Barlow Semi Condensed font. Tap **Song** to see all eight slots. Tap **Live** to return to the current instrument page. Hold the display to reopen pairing. The footer shows FM-1 load and the dropout count after the first STATUS arrives, including zero values. Kit displays eight named pads with full-sample envelope thumbnails, held colors and a selection frame. [Xcode project](../ios/CircuitBuddyDisplay.xcodeproj/project.pbxproj)
3. **Laptop test harness** ✅: `python tools/second_screen_preview.py` writes each scenario's exact byte stream (`design/second-screen/scenario-*.syx`), decodes it with the real C decoder (via `tests/firmware/logical_state_dump.c`; `cc` or WSL) and draws the four views from the decoded state alone ([preview sheet](../design/second-screen/preview-sheet.png)). Streams: sample editor 333 bytes, phrase 194, song 79, kit 71.
4. **Browser version.** The browser viewer replays recordings and accepts live USB state. Its JavaScript decoder is checked against recorded C decoder results. [Browser viewer](../web/second-screen.html)
5. **Bench (owner):** pair, open each FM-1 page, and check the phone follows within a frame, survives a dropped link, and never stutters the audio.

## Kit thumbnails

[Native Kit layout with simulator samples](../design/second-screen/kit-native-preview.png)

The Kit header reads **RHYTHM · KIT**, with the track and followed project at the right. The bridge sends the saved project’s name from the RUSE header in CB command 94 (decimal, up to 32 printable ASCII bytes) immediately after the Kit map. The FM-1 relays it through TITLE. A new map clears the old title, and an unnamed project shows only the track.

Opening Kit sends eight names first. Each thumbnail fits its own peak amplitude so quieter sounds remain readable. A listening logical display lets the FM-1 request the mapped pads’ overviews in the background. The bridge advertises support with the sixth capability byte of CB command 5. CB command 92 (decimal) asks for a pad using the current two-byte map generation and pad index. Command 93 echoes those three bytes and supplies 16 min/max pairs, or just the three bytes for an empty slot. The bridge reads one source at a time and caches summaries by slot for the current pack session. Repeated hits send only KIT. Reassignment starts a new PAGE revision; each receiver drops the old names and waveforms. A bridge without the extension still supplies filenames.

**Owner bench:** with eight assigned sounds, open Kit on the iPhone before auditioning a pad. Check all eight filenames and envelopes, hold two pads, then remap pad eight during a load. Confirm its old waveform disappears, the new one arrives, and Rhythm playback and STATUS stay steady. Also check an empty pad and a Bluetooth reconnect.

## Not decided

- Whether the phone's Song view may *select* a track (send to the FM-1) or only show. Default: show only, until Product 6's transport is measured.
- Landscape only, or also portrait for the Kit view.

## Native iPhone verification

The app asks for logical state on connection and every two seconds. While waiting for HELLO it requests a pixel frame after one second and keeps the mirror alive. A later HELLO switches to native graphics. If a quick restart joins an existing logical subscription mid-stream, the app disconnects for five seconds so the FM-1 can issue a fresh HELLO on reconnection. A ready logical display that receives no successfully decoded logical messages for seven seconds clears its picture and uses the same reconnect path, even if the MIDI endpoint still appears online. Periodic STATUS keeps idle pages fresh; legacy pixel-only refresh timing is unchanged.

The host tests replay the four recorded scenarios through the same C decoder and layout functions used by the Xcode target. The zoom test checks the cursor at the midpoint of a visible range and outside it. UIKit, Core Graphics, signing and physical Bluetooth timing require Xcode and an iPhone.

| Owner bench | What to verify |
| --- | --- |
| Build and launch | Open the project in Xcode with the repository’s fm1-base font assets present, choose a signing team and run on an iPhone. Rotate both landscape directions. Check the font, safe margins and Song/Live touch target. |
| Connect and resume | Pair the FM-1, stay connected for at least 10 seconds, background/foreground the app, then disconnect and reconnect. Verify that the current page returns and stale notes or pads clear. Long-press should reopen pairing. |
| Edit and play | On Sample, move trim below 15%, hold PLAY for fine edit, then audition. Compare the visible peaks, strip and cursor with the FM-1. On Phrase, check left-to-right time, stacked attacks, gate lengths and the playhead. |
| Kit, Song and STATUS | Press and release two kit pads. Check colors, selection and held highlights. Switch to Song during playback, check the eight rack states and repeat lengths, and return to Live. Compare FM-1 load and dropouts on each page with the same instrument’s STATUS. |
| Pixel-only sender | Connect to an available pixel-only sender and check that its complete picture appears and keeps updating. Reconnect to a logical sender and verify that Song becomes available. |

## Bass and WTS views

With **Follow FM-1** selected, assigning Bass to Track 2 shows its own preset, cutoff and voice mode over USB or Bluetooth. Switching back to WTS shows its saved Scan value. If the link is busy, the display waits for the new instrument’s settings before drawing its controls.

On Bass, the title is the preset's name (**Custom** once a knob moves off it), with Accent and Drive meters beside it. Three panels follow: the four-pole filter's response (24 dB per octave past the cutoff, resonance as its peak) with its envelope peak dimmed and a bar for the reach of Env Mod (sky) and Accent (amber); the filter envelope over 1.5 s for a normal note at the Decay time and an accented one at 200 ms; and two cycles of the saw-to-square morph above the slide's glide. A firmware without the 303 fields (ENGINE shorter than 24 bytes) gets the filter across the whole stage. The highlighted chip shows Mono or four-voice Poly. The sixteen-step lane illustrates the selected arp direction, and the iPhone highlights the transport step during playback. On WTS, the bright trace blends the two neighboring wavetable frames at the current Scan position. The header shows the chorus mode. The browser and iPhone use ENGINE for the settings and TRANSPORT for the step. The iPhone uses the Phrase view for these pages until ENGINE arrives. [Native scene preview](../design/second-screen/synths-native-preview.png)

On FM, the browser draws the modulator feeding the carrier (a loop when feedback is up), two carrier cycles bent by the current ratio, depth and feedback, and the modulator's decay curve in mint. K1 ratio, K2 depth and ENV decay sit along the bottom.

**Owner bench in Xcode.** Open the iOS project from the full checkout so the native renderer can include `firmware/shapes.h`. On the phone, sweep Scan end to end, change chorus, then switch to Bass and vary cutoff and resonance. Select Poly, try each arp direction, and compare the highlighted step with the Rhythm during playback. Check both landscape orientations and tap Song, then Live, to return to the selected engine.

### Buddy Play on the logical display

The BUDDY snapshot is additive to protocol v1. Receivers accept it only on page 18 at its current revision; old captures and firmware wait for Buddy Play state rather than showing guessed knob defaults. The five groups follow the physical SELECT pages, with raw knob positions and the native Pitch range, Mod period, Stereo Pairs and Voices modes. Live voice phases describe the Rhythm lanes, not an audio render. The pack slot is the confirmed Rhythm pack, shown as its number because it differs from card to card. The header also names the preset's Play category (Lead, Bass, Pad, Keys, SFX or Kits): the 81 presets keep `firmware/buddy-play-names.h` order, which runs category by category, so the receivers look it up from the preset index (`buddyCategory` in `web/logical-state.js`, `cb_buddy_category` in `LogicalState.c`) and the FM-1 sends no extra bytes. An unknown preset (127) shows no category. The browser and native scene draw the LED field from held/fading pitches. Pin and replay remain frozen snapshots. The display does not select a preset, send a note, or write a card. Actual BLE pairing while the FM-1 hosts Rhythm remains owner bench work.

## Dock diagnostics over Bluetooth MIDI

[Dock diagnostics](../web/dock-diagnostics.html) is a read-only development view for the **computerless** pair (#1273). Keep Rhythm connected to the FM-1 USB host. With playback stopped, enable **Wireless Display** in FM-1 Settings and open the dock diagnostics page from the local bridge server in a Web Bluetooth-capable Chrome or Edge on the PC. Choose the FM-1 in the Bluetooth device chooser (disconnect any other phone display first), then press **Start trace**. The viewer never requests a write, note, transport change, pack change, or native SAVE. **Stop trace** or disconnect when done; **Download trace JSON** keeps the capture locally. It is not automatically uploaded. The log can contain short MIDI events and numeric slot identities; review it before sharing. Physical pairing and radio behavior remain owner bench checks.

Trace requests are `F0 7D 46 53 03 F7` (start or renew) and `F0 7D 46 53 04 F7` (stop), accepted from the BLE host display port only. The diagnostic lease expires after 4.5 seconds without 03 even if an ordinary 02 display subscription remains active. Starting a new session discards old events. The FM-1 uses a fixed 64-event ring; when full, oldest events are discarded and a saturating drop counter increments. The normal logical display goes first, followed by at most one trace frame per 100 ms when there are events and at least 32 free BLE MIDI packet slots. An idle heartbeat is sent once per second. No file contents, SysEx payload bytes, audio samples, or project names are included. Short MIDI messages capture actual host ingress and application-side TX submissions (not proof of bus delivery). MIDI clock ticks and outgoing continuous CC automation are filtered intentionally; route/sample/mode/panic CCs and note edges remain. The existing BUDDY state reports live knob values.

The `0x36` DIAG reply contains session u14, frame sequence u14, lost u14 (saturates at 16383), count (0–4), then count records of 10 bytes: milliseconds since boot u32 (five base-128 bytes, low first), event kind (1 RX, 2 TX submitted, 3 host link, 4 applied project, 5 Buddy state, 6 file/transport flags, 7 job request, 8 job ending, 9 job failure, 10 file command TX, 11 file reply RX), a three-bit high-bit mask for A/B/C, and three low seven-bit values. See [decoder](../web/dock-diagnostics.js) for job/status labels. No event constitutes native SAVE completion authority. The browser tracks missing frame sequences, firmware ring loss, and local history truncation. After the final relevant event, leave capture on until the viewer reports **Queue seen empty**, then download before Stop. A **Partial snapshot** can omit queued events even with zero loss; download is still available for failure evidence. The JSON `tail` records the last received frame number and whether that frame was empty. This is an observed queue boundary, not a guarantee of later delivery or of a successful operation. On a restart over the same Bluetooth connection, delayed frames from the retired trace are ignored; only a newer session can become active (including u14 rollover). A missing new session times out rather than reusing old data. Until a first accepted new-session frame, the last capture stays exportable as **Download previous trace JSON**, including after a failed Start request, Stop or disconnect. Its frames, loss and tail are unchanged and clearly marked previous; only an accepted new frame replaces them. Download before closing the page or starting a successful replacement. A Start, renewal or Stop Bluetooth write that does not settle within four seconds retires the Bluetooth connection and retains the last export; no second write is queued behind it. The firmware lease expires independently. Reconnect and wait for a fresh frame before repeating the gesture. Treat the retained export as evidence only up to its last accepted frame, not a completed capture of the interrupted pass. It retires the capture on disconnect or unexpected newer session and will not replay commands.

**Owner bench:** use a backed-up disposable pack and a stopped Rhythm, open the module picker and deliberately choose the Buddy Play module and free sample tracks, then wait for **Play FM-1 keys**. Observe link, voice mask, preset list begin/reply/end, ready flag and short note events as you turn PRESETS and play/release a key. Confirm actual audio unchanged with capture off and on, compare the existing load/dropout screen, then disconnect Bluetooth while playing a test phrase; dock playback must keep working and a reconnect must start a fresh trace. Check refused/timeout status on a disposable controlled case rather than removing the card during a write. Physical BLE and audio evidence are separate from compiled host and synthetic browser tests. A Rhythm-side logger is a separate workstream.
