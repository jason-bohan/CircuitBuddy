# Rhythm project handoff rehearsal

**Simulator only.** CircuitBuddy can observe a Rhythm project request before the Rhythm has switched. A successful read of a saved project does not tell us which one is playing. Keep the live **Follow drum waveforms** workflow; this rehearsal does not add another MIDI command or enable automatic Follow.

## What should happen

1. Project A is playing. Hold an Organ pad and record a scratch take in A.
2. Queue B, then replace that request with C. Reading B or C from storage, advancing the clock, or receiving an old status must not release A's note, finish its take, or change the active project. Do not send project-specific edits or hits while the active slot is unverified.
3. When the current paired Rhythm reports an authoritative new applied identity, release the old note once, finish the scratch take into **A's browser draft**, then present the confirmed project. If the report disagrees with what was requested, show what actually loaded. Never put A's take into the incoming project or auto-write either project to the card.
4. A same-slot reload still needs a fresh generation to retire the old performance. A duplicate or older generation does nothing. A reconnect discards the old session; a Rhythm that does not provide authoritative status stays on the manual path.

## Standalone hub fallback

The direct firmware has no authoritative applied-generation reply for a queued project. A high-number PC freezes new local part hits, part edits and hosted Formant controls while preserving the old in-memory notes. Already sounding sequenced notes may finish their gates; held keys may release on the original route. Stop/Start/Continue fully parks the old performance, without treating that transport event as evidence of application or committing the old Track 2 recording. A low-number applied project announcement uses the existing reset and recall path. This conservative fallback can silence new synth hits before the actual queued switch; it does not prove seamless hardware handoff or implement the simulator's future applied-generation protocol.

## What the beacon proves (#1015)

With Buddy Grid open, the module sends `AF 67` about once a second: the slot the Rhythm has loaded (0-63) and bit 6 = the parity of Arrhythmia's load count, sent only after two equal samples a third of a second apart ([#1048](https://github.com/jason-bohan/CircuitBuddy/issues/1048), [MIDI map](MIDI_MAP.md)). On the Renode 7474 image the slot moved only when a project loaded, not when one was queued, and the count went up by one per load, same-slot reloads included. That is the closest thing to an applied identity the stock Rhythm gives today. It is still not the authoritative applied-state reply the [manual selection gate](SONG_SELECTION.md) asks for, because:

- **Selected buffer, not the fixed word (#1269).** The [stock 7474 observer receipt](rhythm-retention-guest-observer-selector-7474.json) records slot changes 1→0→1→0, corroborated by native steps/levels. The old fixed word remained 1; field 11 uses selector bit 11 and pointers at observer offsets +12/+16. A compiled-module replay of those measured words reproduced stale slot 1. Buddy Grid now bounds-checks the controller, observer and selected buffer, checks the flags and links and load count again, and still requires two matching samples before reporting. The linked hub test uses two different drum samples, no ordinary Program Change notice after reconnect, and verifies both the emitted slot and the displayed kit; invalid or changing buffers emit nothing. This fixes the observed-input regression, not the full physical reconnect proof or native SAVE completion.
- **No pack.** The beacon names a slot, not a pack. The FM-1 pairs it with the pack from its last settings reply. Every card read starts with a fresh settings reply, so a beacon that lands before the FM-1 has seen a pack switch never makes it read the old pack's file, but for a moment `direct.pack`/`direct.project` can describe the old pack.
- **No card identity.** After a cold boot with another card, the same slot and pack number give the same beacon. Only the file read and its CRC tell the cards apart.
- **Pack switch on hardware is unknown.** Whether a pack load moves the stock slot and the load count is untested (one pack on the Renode card; bench row 1.56). So the FM-1 remembers the beacon value it had when the old pack was last confirmed by a settings reply (`direct.beacon_checked`). After a pack change, a first beacon equal to that value is only a baseline: it is no evidence of a load in the new pack, and the project stays unknown until the value changes or a low Program Change arrives. A beacon that changed after that last check (a load that may be the pack switch itself) still counts, so the new pack's project is named without a reselect when the load count does move.
- **Only while Buddy Grid is open**, and the module's RAM reads depend on host 7474's layout. With anything unexpected it sends nothing and the FM-1 waits for the Program Change, as before.

[`tests/linked/test_hub_applied_project_proof.py`](../tests/linked/test_hub_applied_project_proof.py) checks the cases above on the compiled hub (including a pack switch the load count doesn't see, which stays unknown) with the shipped Grid module, plus a load replaced within one sample pair (never named), a queued request replaced by another (only the loaded one is named) and a Program Change that stock RAM doesn't back (the beacon wins once two samples agree). The stand-in lays out stock RAM; none of it shows what a physical 7474 does. For the bench, row 1.56 should also record whether switching packs alone, with no project chosen, changes the beacon.

### Actual 7474 module control (#1269)

The [guest receipt](rhythm-grid-applied-selector-7474.json) comes from the unmodified published 7474 application on Renode with a disposable two-project card, independent of the stand-in. The guest's native selection and step/level agree (slot 1: step 6 off, level 100; slot 0: step 6 on, level 83). The card carried the old module on picker pad 2 and the candidate on pad 6 (zero-based indices 1 and 5). Loader CRC check passed and a read-only SDK ITCM header read matched each respective 32-byte header. Old and candidate each emitted `AF 43 01` for slot 1, then old emitted `AF 43 41` for slot 0 (wrong slot 1, parity 1) while candidate emitted `AF 43 40` (correct slot 0, parity 1). Here the wire bytes are hex, protocol key 67 decimal. No outgoing native Program Change occurred in any beacon observation window; the Tx setting itself was not changed. The guest's observed state was identical before and after each trial, and the original synthetic card image was unchanged.

Run the [guest control](../tools/emulation_dashboard/grid_applied_selector_guest.py) on Linux with Renode, staged pinned 7474 app/NOR and mtools/dosfstools (pass the exact old module with `--old-module` if its pinned Git blob is not available):

```sh
python tools/emulation_dashboard/grid_applied_selector_guest.py --stage <stage> --renode <renode> --out build/grid-selector-guest.json
```

This confirms the emitted module beacon on actual guest firmware, not an attached FM-1 or a physical powered dock. The linked hub test separately verifies the FM-1's read-only kit selection; the physical acceptance row 1.56 remains open.

## What the test proves

Run:

```sh
node tests/rhythm/rhythm-applied-project.mjs
```

The test drives the real engine rack with Rhythm pad, Record, and clock events. It checks outgoing Organ MIDI note-on and note-off packets, 12 clocks of held-note recording, the draft key, and project projection. The applied status and write gate are supplied by the **test fixture**, not the live bridge. This measures events and recorded gates, not audio from an FM‑1, and sends no physical MIDI.

The fixture uses a session token and a nonwrapping generation to reject stale snapshots. Those are requirements for a future integration, not a proposed wire format. A real implementation must prove where the native applied identity comes from, how it is paired with the current ports, and which mutations can safely target that identity. Do not infer application from MIDI Program Change, elapsed ticks, transport Stop, or a successful card read.

[Novation's project synchronization guide](https://support.novationmusic.com/hc/en-gb/articles/24060538791570-Keeping-multiple-Circuit-Tracks-and-Circuit-Rhythm-s-in-sync) explains why a queued project selection can precede the actual switch.
