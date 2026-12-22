# Linked route tests: FM-1 → bridge → Rhythm in one run

Claude Code, 2026-12-20, from the #504 Go CR work. A plan, not finished work: each step below is a separate claim.

## The gap

Each part of a cross-device route is tested on its own, against the real code for that part:

| Part | Runs | Where |
| --- | --- | --- |
| FM-1 | the compiled firmware host (`circuitbuddy_host`) | `tests/firmware` |
| Bridge | the real `web/*.js` modules under Node, with mocked MIDI ports | `tests/engines`, `tests/rhythm/*.mjs` |
| Buddy Grid | the shipped `02cbgrid.mod` Thumb binary in Unicorn | `tests/rhythm/test_rhythm_grid_native.py` |
| Rhythm host (Arrhythmia 7474) | the real firmware image in Renode, owner-local | `tools/rhythm-renode`, `tests/bench` (env-gated) |

The handoffs between them are written by hand in each test: an expected SysEx frame, a fake Rhythm that answers SDK commands the way `jacquard-record.js` expects, or a hand-made take table. A test can pass on both sides of a handoff that doesn't actually line up. The fake Rhythm is the weakest link: it models the SDK upload protocol from the code it tests.

`tests/rhythm/test_go_cr_linked.py` closes one handoff: it boots the exact image the real bridge code stages. The steps below close the rest, cheapest first.

## Step 1 · One CI chain with no hardware

**Done for Go CR** ([#540](https://github.com/jason-bohan/CircuitBuddy/issues/540)): [`tests/linked/test_go_cr_chain.py`](../tests/linked/test_go_cr_chain.py), with the rig in [`tests/linked/chain.py`](../tests/linked/chain.py), the bridge harness in [`tests/linked/bridge-harness.mjs`](../tests/linked/bridge-harness.mjs) and the stand-in in [`tools/rhythm_standin.py`](../tools/rhythm_standin.py). It runs in `check_all`. Removing the bridge's Go CR wiring or making Go CR move the FM-1 roll again both fail it. It also pins that Go CR only targets Tracks 3–8: Track 2 (WTS) gets no FM-1 roll, so SEL stays `Note`, and tapping Track 1 or 2 from Track 3's roll leaves Go CR on Track 3. To add a route, drive it with the rig's buttons, pads, encoders and transport, and assert on what each part received.

The FM-1's notes and CCs reach the bridge too ([#544](https://github.com/jason-bohan/CircuitBuddy/issues/544)): [`tests/linked/test_fm1_record_chain.py`](../tests/linked/test_fm1_record_chain.py) records FM-1 keys into Track 3 from the Rhythm's Rec button, then shows the note with Go CR. **Stopgap:** the host logs that MIDI to `midi_out.txt` block-buffered, and a test-only `LD_PRELOAD` shim ([`fm1_midi_line_buffer.c`](../tests/linked/fm1_midi_line_buffer.c)) makes it line-buffered. The cleaner fix is in `platform/fm1-base`: flush that log per packet in `--serve` mode, then delete the shim.

The [Track 8 engine-picker rehearsal](../tests/linked/test_engine_pick_chain.py) covers #550's assignment slice. A confirmed pack module reserves physical Rhythm Track 8. The Rhythm picker offers Formant when its route is available; a different loaded engine (such as Rings) is named and left alone. The bridge refuses conflicting FM-1 assignments, leaves other tracks editable, and leaves Track 8 editable on verified sample-only packs. Delayed or wrong-pack replies never permit or queue an assignment; a missing reply leaves Track 8 unverified and a new attempt can retry the read. Other tracks and playback are unaffected. It does not load a different engine or rewrite the Rhythm pattern.

The rest of [#550](https://github.com/jason-bohan/CircuitBuddy/issues/550) covers three more routes. The harness now takes an optional card fixture (`card=` in `Chain`): a project name, the track sample map and saved levels, and WAVs.
- [Kit](../tests/linked/test_kit_chain.py): following the project uploads exactly its samples to the FM-1 host (pack, pool size, PCM). A drum row chosen in Buddy Grid's Sample view shows that track's sample on the FM-1.
- [Mixer](../tests/linked/test_mixer_chain.py): the Rhythm's Mixer button opens and closes the FM-1 mixer. The FM-1 kit fader trims each native track (CC 29) from its own saved level and leaves Track 8 to a published Formant. The return level stays on the FM-1.
- [WTS commit](../tests/linked/test_wts_commit_chain.py): a take recorded from FM-1 keys is staged into Buddy Grid with one restart. The module writes exactly those notes to native track 7 through the pattern mailbox, and to no other track. Native steps store MIDI pitch + 12.

[#568](https://github.com/jason-bohan/CircuitBuddy/issues/568) adds two more:
- [Finger Drums](../tests/linked/test_finger_drums_chain.py): a held kit pad in Buddy Grid sends its kit-map notice (`AF 74`) and held mask (`AF 72`/`AF 71`). The bridge gives the FM-1 the layout, the card's sound names and the held pads, and the FM-1 opens its Finger Drums page. The Rhythm sounds the hits; nothing is written.
- [Track 2 tap vs hold](../tests/linked/test_track_two_pick_chain.py): runs the bridge as `web/rhythm-samples.html` does (`bridge_options={"trackTwoPicker": True}`). After a Stop, a tap only focuses Track 2's engine, a hold makes one picker offer on the FM-1, HOME cancels without a choice, and SEL applies Bass with the bridge's confirmation. The Rhythm is only read.

[#571](https://github.com/jason-bohan/CircuitBuddy/issues/571):
- [Finger Drums recording](../tests/linked/test_drum_record_chain.py): with the kit focused and the Rhythm playing, Rec arms Buddy Grid and each kit-pad hit is written to its own native drum track at the playing step. Overdub keeps earlier hits. Knob 1 on the FM-1 kit page chooses Replace through the bridge (one restart), and a pass then clears only the tracks it played. The stand-in now keeps each written pattern row and returns it on the next read, as the host does.
- [Kit layout](../tests/linked/test_kit_layout_chain.py): Pattern Settings (button 12) opens Buddy Grid's layout editor. Each shape (numbers 1–4), pad move and Custom placement (number 5) reaches the FM-1 as SysEx 63 with the edit flag set, on its Finger Drums page. Leaving the editor clears the flag and saves `CircuitBuddy.drumLayout`; nothing is saved before that, and the focused kit sound and Mixer are never touched. A saved layout goes back to the module with one restart when the idle kit is focused, and the kit pads follow it. The layout travels on `AF 56`–`AF 66` since #573; before that the bridge read it as macro knob turns (`AF 80`–`AF 87`). The harness now reports the bridge's storage (`Chain.bridge_storage()`).

[#575](https://github.com/jason-bohan/CircuitBuddy/issues/575):
- [Held kit-hit locks](../tests/linked/test_kit_lock_chain.py) (contract row BDY-04): with a saved 16-sound kit focused, a held Rhythm kit pad reaches the bridge as its held mask (`AF 114`/`AF 113`) and holds that sound's nearest hit. Rhythm Start (`AF 111`) locks that hit only, and the FM-1 reads **LOCK step n**; a second held pad takes the turn, and releasing it returns the turn to the first. LP Filter (`AF 86`) and Distortion (`AF 84`) lock that hit's Cutoff and Drive the same way; until #575 the module sent only Start while a pad was held. Released, the knobs edit the sound's base; with nothing held, LP Filter and Distortion edit the last struck sound's base.
- [Section cue](../tests/linked/test_section_cue_chain.py) (BDY-05): while playing, Patterns + pad 2 sends `AF 120 2`. The bridge's launcher, built at Start over the assigned Track 3 Bass, puts the amber CUE band on the FM-1, and pad 2 flashes green while Verse stays white. At the bar line Track 3 starts Fill from a copy of its Verse and the FM-1 shows **Live: Fill**. FM-1 keys recorded while Fill plays change only the Fill, and Verse returns without them. A saved Fill plays after a restart without being copied again. Tapping the cued pad again cancels before the bar line, Stop drops a waiting cue, and a plain Patterns tap cues nothing.

[#581](https://github.com/jason-bohan/CircuitBuddy/issues/581):
- [Synth Note grid](../tests/linked/test_note_grid_chain.py) (BDY-03): Sample + number 3 opens Track 3 Bass's Note grid, and the FM-1 opens its roll. Two pads in one column draw C4 and D4 on step 1 (`AB`), and the bridge stores both. Holding D4 and turning Length (`AA` then `A8`) changes only D4's gate (5 to 21); the FM-1 reads gate 21 while it is held, and a turn with nothing held changes nothing. Going back to the drum kit leaves the Bass patch unchanged. Holding C4's onset for about a third of a second and tapping step 4 on its row ties it through step 4: the bridge stores one C4 with gate 24 and no second attack, and the FM-1 reads that gate while the onset is held ([#614](https://github.com/jason-bohan/CircuitBuddy/issues/614)). With C4 and D4 on step 1, macro 1 up 2 on held D4 (`A6`) moves only D4 to E4, and the FM-1 roll's held note reads E4; macro 2 up 10 on held C4 (`A7`) raises only C4's velocity (96 to 106); macro 1 onto a pitch the step already holds is refused ([#619](https://github.com/jason-bohan/CircuitBuddy/issues/619)). Nothing is written to the Rhythm patterns.
- [WTS Scan lock](../tests/linked/test_note_grid_chain.py) (BDY-04, WTS half): on Track 3 WTS, holding C4 and turning FM-1 K3 by 5 sends the Scan lock (SysEx 85) and the bridge stores scan 45 on that hit. **SEL** clears it without starting Go CR, K2 still edits velocity, and K3 with nothing held changes nothing.

[#596](https://github.com/jason-bohan/CircuitBuddy/issues/596) (the acceptance of #515):
- [Formant roll](../tests/linked/test_formant_roll_chain.py): with Formant published on physical Track 8 and assigned to Buddy Track 8, Sample + number 8 opens the lane's roll on the FM-1. A drawn pad is stored on the Formant lane. FM-1 keys and the lane's playback go to Rhythm Track 8's channel, and every note is released. Sample returns the FM-1 to the Formant controls with Formant still assigned. Organ in the same slot opens its roll the same way.
- [Formant macros](../tests/linked/test_formant_macros_chain.py): with the Formant controls open on the FM-1 and nothing held, the module sends Tune as `AF 96` and Start as `AF 111`. The bridge turns them into Track 8's Morph (CC 21) and Attack (CC 22), and the FM-1 shows the new Morph. A Decay turn (CC 23) sends nothing until Track 8 reports a Decay value; until then the bridge asks for one move on the Rhythm. After Track 8 sends CC 23 = 40, the same turn sends 44 and the FM-1 marks Decay known. Nothing is written to the Rhythm patterns ([#624](https://github.com/jason-bohan/CircuitBuddy/issues/624)).

[#586](https://github.com/jason-bohan/CircuitBuddy/issues/586):
- [Mixer + Note ARP](../tests/linked/test_bass_arp_chain.py) (BDY-01, BDY-02): with Track 3 Bass focused, holding Mixer and tapping Note sends one `AF 5C 2`, and the bridge opens Bass ARP on the FM-1 once (SysEx 109). The mode stays Off until SELECT sets Up on that lane, the FM-1 mixer stays shut, and the Rhythm is neither restarted nor written. Track 2 WTS opens its own live ARP (SysEx 109 with kind 2) and keeps its own mode. Resample, and a late Track 3 request after the focus moved to the drum kit, open nothing.

[#599](https://github.com/jason-bohan/CircuitBuddy/issues/599):
- [303 keyboard](../tests/linked/test_303_keyboard_chain.py): with the 303 published on physical Track 8, Sample then Velocity selects Buddy Grid's 303 keyboard. A pad plays and releases the 303 through the host's note port on Track 8, and knob 1 sets its first macro (host parameter 6) from 64. Neither reaches the FM-1 or changes a synth lane, and no Rhythm pattern is written. Number 2 returns the pads to the FM-1's Track 2 WTS, and the 303 stays silent.

[#592](https://github.com/jason-bohan/CircuitBuddy/issues/592): card reads are the bridge's own. The harness no longer stubs `web/rhythm-sample.js`. A synthetic card ([`tools/rhythm_card.py`](../tools/rhythm_card.py)) answers the Rhythm's file SysEx: the session begin and end, the directory, and project and sample reads with their CRC. Each test's card fixture becomes the followed project on that card. [Kit](../tests/linked/test_kit_chain.py) checks that following reads the project and only the samples its tracks use, writes nothing to the card, and sends no PCM for a sample whose read fails its checksum.

[#602](https://github.com/jason-bohan/CircuitBuddy/issues/602):
- [Double-tap Stop panic](../tests/linked/test_panic_chain.py): with Track 3 Chord focused and an FM-1 chord held, two Rhythm Play/Stop taps 100 ms apart make the module send CC 123. The bridge reports the panic and sends All Notes Off on all 16 channels, and the FM-1's chord voices drop to 0. Two taps 800 ms apart silence nothing. With the 303 keyboard sounding on Track 8, the panic releases the 303 note once, and lifting the pad sends no second release.

[#606](https://github.com/jason-bohan/CircuitBuddy/issues/606):
- [Undo the last take](../tests/linked/test_undo_chain.py): an FM-1 key is recorded into Track 3 Bass from the Rhythm's Rec while playing. Holding FM-1 REC sends `AF 75 06`. The bridge shows the undo pending, then the result, on the FM-1's cue band (SysEx 108 kinds 0 and 1), removes the take at the bar line and stores the empty phrase. A second hold reports nothing to undo. While a pass is armed, a hold finishes it and keeps the take. Nothing restarts or writes the Rhythm patterns.

[#608](https://github.com/jason-bohan/CircuitBuddy/issues/608):
- [Organ Rotor](../tests/linked/test_organ_rotor_chain.py): with Track 3 Organ focused, turning Rhythm Start sends `AF 111` from the stored speed. The bridge sends the Organ patch to the FM-1 (SysEx 98) and saves it, and the FM-1's rotor speed follows with the stops unchanged. With Track 2 WTS focused, the same knob leaves the Organ patch alone.

[#612](https://github.com/jason-bohan/CircuitBuddy/issues/612):
- [Buddy Mixer pan](../tests/linked/test_mixer_pan_chain.py): with WTS on slots 3 and 4 and the FM-1 mixer opened from the Rhythm's Mixer button, holding Mixer and turning Macro 3 sends the module's pan word (`AF 50`). The bridge sends slot 3's pan to the FM-1 (SysEx 107 kind 8), and the FM-1's slot 3 strip shows it with its level unchanged while slot 4 stays centred. A plain turn changes only the level. With the mixer closed, hold-and-turn pans nothing.

[#616](https://github.com/jason-bohan/CircuitBuddy/issues/616):
- [View Lock](../tests/linked/test_view_lock_chain.py): Track 3 Bass has a two-bar phrase and the Rhythm is playing. Holding a bar-1 note and tapping Patterns sends `AD 6B 01`, and the bridge pins the FM-1 roll (`AD 6B 1`), which keeps showing bar 1 while playback crosses into bar 2. A second tap unpins it, and the roll follows playback into bar 2.

[#625](https://github.com/jason-bohan/CircuitBuddy/issues/625):
- Buddy Play knobs on the FM-1 have no bridge in their path: the FM-1 in USB host mode sends Rhythm track CCs straight to the tracks chosen in `08blunt.mod`. Their chain test is therefore native, [`BuddyPlayKnobs`](../tests/firmware/test_native_blunt.py): the compiled Blunt module's beacon picks Tracks 4 to 6, and the FM-1 host's USB output must carry Cutoff (`CC 27`), Resonance (`CC 28`), Reverb and Delay sends (`CC 31`/`32`), Pitch (`CC 21`), the Chorus spread and Cassette drive (`CC 30`/`25`) on those tracks' channels only, Level (`CC 29`) rising through Attack and falling through Release before the note-off, and Freeze holding a released chord until the next one. No drum channel gets a CC.

[#632](https://github.com/jason-bohan/CircuitBuddy/issues/632), [#633](https://github.com/jason-bohan/CircuitBuddy/issues/633):
- Per-preset loop and voices, also native ([`BuddyPlayVoicing`](../tests/firmware/test_native_blunt.py)): a looping preset sets Playback Mode `CC 12 = 2` on the chosen tracks before its first note, a decaying one `CC 12 = 1`, a mono preset sounds only on the lowest chosen track, and the header flags match `tools/play_presets.py`. The staged loop itself is checked in [`SustainLoop`](../tests/store/test_stage_buddy_play.py): the tail wraps to the loop start without a jump.

[#641](https://github.com/jason-bohan/CircuitBuddy/issues/641):
- Rhythm pads and FM-1 keys as one keyboard, native as well ([`SplitKeyboard`](../tests/firmware/test_native_blunt.py)): the compiled `08blunt.mod` with three tracks chosen and **Note** pressed must send Buddy Grid's channel-6 words (`A5 24+k vel`, gaps silent, pads 8 and 31 one pitch, Up/Down `A5 127 65/63`), keep naming the same tracks in its beacon, and release every held pad when **Note** is pressed again. **Note** with no track chosen must name tracks 3–8 in one beacon (#633) without Shift, which the Arrhythmia host never passes to a module, and those six tracks must sound a six-note FM-1 chord; each track tap must add or remove one track. Choosing tracks must start the FM-1's preset find with no **PRESETS** turn (`test_choosing_tracks_finds_the_presets_without_a_presets_turn`), and the close beacon must not; new tracks in the same pack must reuse the listing without opening a file session (`test_new_tracks_in_the_same_pack_reuse_the_listing`). The module must keep Play green while its clock entry sees the transport run (`test_play_stays_green_while_the_beat_runs`). On an emulated host 7474 the module must only read patterns (never write), and that Note press must pick exactly the tracks with empty patterns (#643); closing the picker withdraws a read the host has not taken. The Rhythm knobs reach the FM-1 as `AF 80+knob, 64 + detents` once tracks are chosen, and knob 5 must move Cutoff (`CC 27`) on the chosen tracks, and with Sample Rec held knobs 1 and 3 must bend Pitch two semitones and an octave (`AF 88`, `AF 90` → `CC 21`) and Wash and Echo must raise the Reverb and Delay sends (`CC 31`, `CC 32`), and with Mixer held a knob must send `AF 48+knob`, which sets a drum track's Level (`CC 29`, from 100) and turns Output down on a Buddy Play track without touching the drums ([`RhythmKnobsAndVoices`](../tests/firmware/test_native_blunt.py)); there, Voices Poly must play a mono preset's chord and Voices Mono a poly preset's single note. On the FM-1, a pad key and an FM-1 key must sound together on separate chosen tracks, the pad two octaves below, with the pad's velocity; and the Rhythm's Up word must move both by an octave.
- [Kit bar count and drum replace mode](../tests/linked/test_kit_modes_chain.py): with the drum kit open (Sample + 1), the module sends the kit bar count (`AF 110`): 1 for one-bar native patterns, 2 when a native track runs to step 32 (the stand-in's `ends` sets a track's pattern end). The bridge puts it on the drum lane of the FM-1's rack (SysEx 87). Rec + 8 sends Replace (`AF 115` 2): the module records in Replace, its kit state (`AF 112`) carries the Replace bit, and the FM-1 kit flags (SysEx 62) read Replace. Rec + 7 sends Overdub (1) and clears it. Choosing a mode does not arm Rec or restart the module, and nothing is written to the Rhythm patterns ([#657](https://github.com/jason-bohan/CircuitBuddy/issues/657)).

**Hub rig** ([`tests/linked/hub_rig.py`](../tests/linked/hub_rig.py)): the powered-hub setup, with no bridge. The FM-1 hosts the Rhythm stand-in, and every word the real `02cbgrid.mod` sends goes into the FM-1 host's USB host port (`usbh pkt`) in FM-1 time. Nothing answers for the bridge, so a route that only `web/*.js` implements fails here. Every other linked test runs through the bridge, which is why a hub-only gap could pass them all. The host's `usbh` commands exist only in its script mode, so a `HubRig` collects steps and runs them once with `run()`. It is one-way for now: what the FM-1 sends back to the Rhythm is counted, not fed into the module. First user: [Buddy Grid's FM-1 engines on the hub](../tests/firmware/test_hub_engines.py). Tapping an empty number 3–8 in Sample opens **Choose engine** on the FM-1, and SELECT and SEL assign the engine. Holding the number does the same, with Up/Down stepping it and the release picking it. An assigned number opens its engine page, the Rhythm's slot keyboard plays it, and holding Track 2 is refused, since that switch needs the bridge. Before `firmware/hub-engines.h`, all five tests fail.

What it doesn't cover yet: the synthetic card follows the bridge's reader and Novation's published layout, not a real card or the real 7474 host (step 3).

One Python test drives all three CI-able parts in sequence over pipes, with no hand-written frames between them:

1. **FM-1 host** runs a script (`tap SEL` on a selected note) with `sysex_log` on. The test reads what the firmware actually sent.
2. **Bridge** runs under Node: a small harness around the real `connectBridge` (`web/fm1-bridge.js`), fed the FM-1 frames on its FM-1 input port. Its Rhythm output port goes to step 3.
3. **Rhythm stand-in** in Python: Unicorn running `02cbgrid.mod`, plus a thin SDK service that answers status (`7F`), memory read (`7D`), stop (`00`), image write (`04`), restart (`05`) and the module picker (`06`) from the emulator's real memory. Restart calls the module's `init` again, so the module itself decides what it boots into. The `00`, `06`, `7D` and `7F` replies follow the firmware source (`patches/src/devkit_abi3.c` at the pinned SDK): `7F` is 20 bytes with byte 8 = `1 | owned << 1`, `7D` reads module ITCM `0x100`–`0x3FFF` only and refuses other addresses with no data, `00` stops with no reply, and `06 00` opens the picker only when no module runs (it never stops one). [`test_native_grid_sdk.py`](../tests/linked/test_native_grid_sdk.py) pins these.
4. Assert on the outputs: Buddy Grid's pad LEDs and `STATUS`, the bridge's reports, and the FM-1 host's `expect` keys (roll page, base, zoom, selected note). Assert on silence too: no pattern writes, no Save, no FM-1 roll change.

The stand-in's SDK service is still a model, but now it sits under the module instead of in place of it. The same chain serves other routes: WTS commit, kit layout, Mixer, Finger Drums.

Cost: a Node harness for `connectBridge` (the rig in `tests/engines/control-priority.mjs` is most of it) and about 100 lines of Python. It runs in `check_all` like the other suites.

## The test hub: the PC standing in for the powered hub

On the powered hub the FM-1 is the USB host and talks to the Rhythm directly; nothing translates between them. Every chain above runs through the bridge, so none of them shows what happens on the hub. `CB_LINKED_HUB=1` (or `Chain(..., hub=True)` with `build_serve_host(folder, hub=True)`) runs the same rig as the hub: the FM-1 host holds **ENV**, a simulated Circuit Rhythm is plugged into its USB host, and no bridge runs.

- Buddy Grid's words reach the FM-1 as USB-MIDI packets on the host port. What the FM-1 sends back (its MIDI log, tagged `USBH`) goes to the synthetic card and the module. `platform/patches/serve-usb-host.patch` gives the simulator's `--serve` mode the `usbh` commands that its script mode already had; `tools/build_fm1.py` applies it, so the `platform/fm1-base` submodule is untouched.
- `Chain.hub_log` keeps everything that crossed the hub, both ways, with the FM-1's time, and `Chain.hub_log_text()` prints it with a short name for each message ("Buddy Grid AF 95 Mixer tap", "Novation file/settings SysEx"). A failing hub test can print it to show which side dropped the message.
- [`test_hub_link.py`](../tests/linked/test_hub_link.py) checks the link itself: a drum row tapped in Buddy Grid makes the FM-1 ask the Rhythm for its settings, read the project and that row's sample from the card, and show the right sample, with no bridge.
- The synthetic card's project now carries its own length after `RUSE`, which the FM-1's direct read checks.
- [`test_hub_controls_chain.py`](../tests/linked/test_hub_controls_chain.py) (`firmware/hub-controls.h`): Buddy Grid's Mixer button opens and closes the FM-1 mixer. After a drum-row tap the kit fader (FM-1 K1 or Rhythm knob 1) trims every native track from its saved Level; before it nothing is sent. The return level stays on the FM-1. Mixer held + Note opens the ARP of a hub Bass on Track 3 and of Track 2's WTS. Start sets the Rotor on the FM-1's Organ page. Double-tap Stop sends All Notes Off on every Rhythm channel and releases the 303. The kit: Pattern Settings shows the layout editor on the FM-1's Finger Drums page with each shape, Rec + 8 and Rec + 7 show Replace and Overdub, and the kit's bar count (1, or 2 when a native track runs past step 16) reaches the mixer's rack.
- [`test_hub_formant_chain.py`](../tests/linked/test_hub_formant_chain.py) (`firmware/hub-formant.h`): the FM-1 asks the Rhythm's card which engine owns Track 8 (the Arrhythmia engine status, as the bridge does). With Formant there, Sample + 8 reads the project and opens the FM-1's Formant page on Track 8's slot, Tune and Start; the FM-1's K1 and the Rhythm's knob 1 send Track 8's Vowel (CC 21); a macro past Attack waits until the Rhythm has sent its value; Buddy Grid's keyboard plays Track 8. With no answer, Sample + 8 opens Choose engine as before.
- The engine picker's own hub rig ([`hub_rig.py`](../tests/linked/hub_rig.py), #677) runs the FM-1 in script mode and is one-way; it can move onto this two-way path.

**First run with no bridge (2026-12-22):** 63 of the 76 linked tests failed with `CB_LINKED_HUB=1`. Most assert on the bridge's reports or storage, so they fail by design, but each one names a job that only the bridge does today: the engine picker and Track 2 picker, Mixer (open, knobs, pan, native trims), Mixer + Note ARP, kit follow and kit locks, the kit layout and bar count, Finger Drums, Formant macros and roll, Organ Rotor, double-tap Stop panic, every recorded synth part (FM-1 record, undo, Note grid, Scan lock, section cue, Go CR, WTS commit, View Lock), and drum Replace chosen on the FM-1. The two real passes are drum overdub recording (Buddy Grid writes its own pattern) and a held-Mixer turn with the Mixer closed (nothing should happen either way). As each job moves into the FM-1, its test gains hub assertions and passes in both modes. The plan and order are in the hub roadmap.

**Labelled for the hub (2026-12-22, after PRs 677 to 704):** every linked test that fails with no bridge now carries one of two marks from [`chain.py`](../tests/linked/chain.py). `@hub_covered(by)` means its checks are the bridge's own messages, reports or storage for a job the FM-1 now does itself, and `by` names the test that checks it on the hub (Mixer, pan, ARP, Organ Rotor, panic, kit layout, bar count and Replace, Formant macros, the engine picker, a drum row's sample, Finger Drums). `@hub_gap(item)` means the job is still the bridge's, and `item` names the hub roadmap item: the Track 2 switch and Track 8 ownership in the picker (2), FM-1 K1 Replace (5), every recorded synth part (8), the saved kit layout after a restart (9), and kit follow and kit locks (10). With `CB_LINKED_HUB=1` both are skipped with that reason: 59 pass and 62 skip, none fail. `CB_LINKED_HUB_GAPS=1` runs the gaps as well, to see which have started to pass; then drop the mark. Without the variable (the bridge), all 121 pass.

## Walk-through on the test hub

[`tests/linked/hub_walkthrough.py`](../tests/linked/hub_walkthrough.py) ([#685](https://github.com/jason-bohan/CircuitBuddy/issues/685)) walks every Buddy Grid view and FM-1 page on the test hub, in 90 steps, the way a player would. On the Rhythm: the drum kit and a drum row, Finger Drums, Track 2's keyboard and Note grid (pages, Up/Down, View Lock, Velocity), Choose engine on Tracks 3 to 8 with Bass, Resample, Chord, FM and Organ played from the slot keyboard, the Track 2 switch, Mixer, Mixer + number, Mixer + Note ARP, the kit layout, the record modes, Play, a Fill cue, Stop and the double-tap panic. On the FM-1: HOME, Choose an engine, Track FX, ENV, the Visualizer, GLO Mixer and Settings, ARP, EDIT, SEQ, the keys, octave, REC, SAVE, PLAY, the sampler (Resample: record a take, hear it, save it to the card, then the Sample page whole and in 16 slices) and the Bass knob pages. Then two more rigs start fresh: Formant from Buddy Grid on a pack whose Track 8 runs the Formant engine, and Buddy Play with `08blunt.mod` in place of Buddy Grid and a Buddy-named take (`80_Blunt.wav`) on the card. In Buddy Play, choosing tracks 4 to 6 opens the page, the FM-1 reads the pack and prepares the tracks, and then the FM-1's keys and the Rhythm's pads play notes on those tracks. SAVE writes the preset's knobs to a `CB Knobs` file on the card, and a third rig, started fresh with the same card (as after a power cycle), reads that file back when tracks 4 to 6 are chosen ([#662](https://github.com/jason-bohan/CircuitBuddy/issues/662)). The Rhythm plays the Buddy take on those tracks, which the walk-through hears through its sample player (below). It takes about 14 seconds.

    python tests/linked/hub_walkthrough.py --out build/hub-walkthrough     # then open build/hub-walkthrough/index.html

For each step it keeps:

- the FM-1 screen (the host's own PNG) and the Rhythm's 32 pads (drawn from the module's LEDs)
- **what the FM-1 played:** a WAV of the step and its peak level, from `platform/patches/serve-audio.patch`, which gives `--serve` the script's `wav`, `wavstop` and `peakreset`. The WAV is kept only when the FM-1 made a sound, and the page has a player for it. A step can expect sound (`sound=True`).
- **what the Rhythm played** ([#690](https://github.com/jason-bohan/CircuitBuddy/issues/690)): its sound chip isn't emulated yet ([RHYTHM_DSP_LINK.md](RHYTHM_DSP_LINK.md), steps 5 and 6), so [`tools/rhythm_voice.py`](../tools/rhythm_voice.py) stands in for it. Each track plays the sample in its slot on the card, one voice a track, with level (CC 29), pan (30), pitch (the note and CC 21), slot (CC 8) and filter and resonance (27, 28), as the sound-chip catalogue lists them. It hears the notes Buddy Grid plays on the Rhythm and the notes and CCs the FM-1 sends the Rhythm's track channels, each at the time it happened, and writes a second WAV (`-rhythm.wav`) when something played. A step can expect it (`rsound=True`). On Play, its `NativeSequencer` steps through the native pattern rows Buddy Grid reads and writes (32 steps of 5 bytes per track, a sixteenth every 6 clocks, each track looping at its pattern end). The first rig's project carries a Kick on the beats and a Snare on 2 and 4, so the Play step hears them along with Track 7's WTS reference row. It doesn't play the Track 8 engines (303, Rings and the others), swing, probability or parameter locks, and it leaves out start, length, distortion and the FX sends. Its interface (`note_on`, `note_off`, `cc`, `render(frames)` at 48,046.875 Hz) is the one the sound-chip work will feed, so the real program can take its place. [`test_rhythm_voice.py`](../tests/linked/test_rhythm_voice.py) checks it on its own.
- every message that crossed the hub in both directions, with the names `hub_log_text()` uses
- the FM-1 values that changed (`cb_page`, overlays, focus, ARP, Mixer, the take, ...), how many notes Buddy Grid played on the Rhythm, and how many files the synthetic card took whole. With `accept_writes`, [`tools/rhythm_card.py`](../tools/rhythm_card.py) answers a sample write step by step as the real file service does, and checks its size and CRC.
- a verdict. **ok**: every expected value held. **known gap**: the step needs a job only the bridge does today, and the log names the hub roadmap item or the issue. **finding**: something else didn't hold.

`walkthrough.log` holds the whole log as text, and `walkthrough.json` holds the same data.

[`test_hub_walkthrough.py`](../tests/linked/test_hub_walkthrough.py) runs it in `check_all`. It fails on a new finding, and also when a known gap starts passing ("gap closed?"). When that happens, drop the step's `gap=` and update this list.

**Recorded parts on Tracks 3-8 (roadmap item 8, first part).** On the hub the FM-1 now keeps each engine track's part itself ([`firmware/hub-parts.h`](../firmware/hub-parts.h)), in pages leased from the Resample pool, because static RAM is full. One page holds 64 notes and costs Resample about 6 ms of take time. Buddy Grid's Note grid on Track 3 opens the FM-1 roll page, the step taps draw notes (`hub_part_notes`), and on Play the Rhythm's clock plays them into the Bass engine (`hub_part_plays`). [`tests/firmware/test_hub_parts.py`](../tests/firmware/test_hub_parts.py) checks drawing, playing and clearing on the hub rig. Recording from the keys, held-step edits, more than one bar, the section cue and saving to the card are still to come. The design is in [Recorded synth parts on the hub](https://claude.ai/artifact/KvQ5nv7oKhwyqdoqTx3TcQ).

**Known gaps on 2026-12-22, after PRs 682 and 696 and issue [#703](https://github.com/jason-bohan/CircuitBuddy/issues/703) (which closed Buddy Grid Mixer, Mixer + number, which sets a slot's colour with AF 94, Mixer + Note ARP, the kit layout, Formant from Buddy Grid and Track 2's keyboard, [#687](https://github.com/jason-bohan/CircuitBuddy/issues/687)):**

- the Track 2 engine switch (item 2)
- the record modes and the double-tap panic step (item 5)
- the Fill cue and FM-1 REC (item 8)
- the FM-1 Packs browser (item 11)

**Not walked yet:** the Track 8 engine sounds (they wait for the sound-chip work).

**Listen-only page.** [`web/hub-listen.html`](../web/hub-listen.html) (serve `web/` as for the bridge, then open `/hub-listen.html` in Chrome or Edge) opens the Rhythm's and the FM-1's MIDI inputs, sends nothing, and writes each message as the walk-through does, with the same names ([`web/hub-log.js`](../web/hub-log.js); the test checks the names match). It follows the walk-through's steps ([`web/hub-walkthrough-steps.json`](../web/hub-walkthrough-steps.json), written by `--steps-json`): do each step on the units, press **Next step**, then **Download the log**. With both units plugged into the computer the Rhythm's words reach only the page, so the FM-1 doesn't react to them: what compares is what Buddy Grid sends for each press (`R->F`); what the FM-1 sends from its own panel is listed as `F->PC`. To set the real log beside the simulation:

    python tests/linked/hub_walkthrough.py --compare hub-listen.log --out build/hub-walkthrough

Each step's section then also lists the kinds of Buddy Grid message only the real Rhythm sent, and those only the simulation sent.

## Step 2 · The simulator uses the same stand-in

The song simulator's Buddy Grid (`tools/song_simulator.py --native-grid`, `tools/native_grid.py`) already runs the shipped module behind the browser lab. Give `NativeGrid.apply` the same SDK service as step 1 (`upload`, `restart`), so the browser bridge path restarts the rehearsal module the way it would restart the real one.

Then a Chromium test (env-gated, like `test_song_simulator.py`) presses Go CR on the FM-1 panel and checks the Buddy Grid pads on the page. That checks the browser bridge, `jacquard-live.js`'s queue and the module together, as the owner sees them.

**Done for Go CR** ([#541](https://github.com/jason-bohan/CircuitBuddy/issues/541)): [`tests/browser/test_go_cr_simulator.py`](../tests/browser/test_go_cr_simulator.py), gated on `CB_BROWSER_GO_CR_TEST` and run in CI's Chromium job. The simulator lab's FM-1 panel does not run the bridge, so the test loads the bridge page itself (`web/rhythm-samples.html`) and gives it a thin Web MIDI shim. The FM-1 end is the compiled FM-1 host, as in step 1. The Rhythm end is a Buddy Grid session on the simulator's rehearsal endpoint, which now answers the bridge's SysEx with the stand-in's SDK service (`sdk_answer` in `tools/rhythm_standin.py`, `kind: "sdk"` in `tools/native_grid.py`). Card file reads are stubbed as in step 1. The test asserts on the session's pads and `STATUS`, not on the lab's drawing of them, which `test_song_simulator.py` covers. [`tests/linked/test_native_grid_sdk.py`](../tests/linked/test_native_grid_sdk.py) checks the endpoint's SDK service in `check_all`. Removing the bridge's Go CR wiring or skipping the module's `init` on restart both fail the Chromium test.

## Step 3 · The real Arrhythmia host in Renode (owner-local)

Only the real 7474 host can answer what the stand-ins assume:

- Does the host accept the `04`/`05` upload and restart from the bridge while the transport runs?
- How long are the pads dark?
- Does the host re-send Start after a restart, and does the running bit line the playhead back up?
- Does the image CRC check pass on the real loader?

**Rehearsal ([#542](https://github.com/jason-bohan/CircuitBuddy/issues/542)):** [`tools/emulation_dashboard/go_cr_renode.py`](../tools/emulation_dashboard/go_cr_renode.py), run by [`tests/bench/test_go_cr_renode.py`](../tests/bench/test_go_cr_renode.py) with `CB_LIVE_RHYTHM_PANEL=1`. It needs the owner's staged 7474 guest and Renode 1.17.1, so it can't run in CI. It:

- builds a synthetic FAT32 card with only `Modules/02cbgrid.mod` under `build/go-cr-renode/`. The guest opens it read-only; the owner's card is never used.
- opens Buddy Grid with the picker (`06 00`, then `06 01 pad`) and checks its published status at `0x3d0` over `7D`. If the picker doesn't open, the script loads the module with `04` writes of the whole image and a `05` restart instead.
- starts the transport with the panel's Play switch
- runs the bridge's own Go CR uploader (`jacquardPort().view` in `web/jacquard-record.js`, under Node via `go_cr_view.mjs`) for Track 3, base 63, page 2
- with `--bad-crc`, also writes a wrong image checksum, records the loader's answer, and reopens the module from the card

It saves the answers to `docs/evidence/go-cr-renode-7474.json`. The guest's LED buffer isn't on USB, so "how long the pads are dark" is recorded as three times from the first `04` write: the `05` acknowledgement, the module's first MIDI word after it, and the first status read that shows it running. The guest's panel has only Play, so no Rhythm gesture can open a synth Note view. The script reports the pads as released (`safe` 1) to the uploader, which is the only check that flag feeds, and the evidence says so (`safe_assumed`). The FM-1's SEL side is already covered by the linked Go CR test.

**Board fix:** the owner's F746 board description maps no ITCM RAM at `0x0`, and its NVIC reads ITCMCR (`0xE000EF90`) as 0. Arrhythmia's `itcm_ok()` then fails, so `7F` reports `mod_check` 3 ("ITCM unavailable"), and the host refuses `7D` in module memory and ignores `04`, `05` and `06`. `LiveRhythmBridge(itcm=True)` adds 16 KB of RAM at `0x0` and a read hook that returns `0x2F` (enabled, 16 KB) for ITCMCR. The rehearsal turns it on, and other live tests are unchanged.

**Result (2026-12-21, [evidence](evidence/go-cr-renode-7474.json)):**

- The picker opened Buddy Grid on pad 1, and the panel's Play sent Start.
- The host accepted the bridge's `04` writes and `05` restart while the transport ran, and the loader's CRC check passed (`mod_check` 1).
- The view was applied (Track 3, base 63, page 2) with the module running.
- Buddy Grid was out of front for 300 ms (to the `05` ack) and 440 ms (until its status read running), in guest time.
- No module word arrived in the window after the restart.
- The host did not send Start again. Its clock kept going across the restart (longest gap 180 ms of guest time).
- With a wrong checksum, the loader answered `mod_check` 2 and took the module out of front, and the picker reopened it.

These match the stand-in's model. The uploader was told the pads were released (`safe_assumed`).

[`tests/linked/test_go_cr_renode_script.py`](../tests/linked/test_go_cr_renode_script.py) runs the same script against the Rhythm stand-in in CI, so the script itself is checked before each bench run.

## Step 4 · Owner bench

Unchanged: physical sign-off with the steps in `docs/BENCH_SESSION.md` (row 1.19 for Go CR). Steps 1–3 should leave only what a person has to see and hear.

## Across all steps

- **One shared fixture:** Track 3 Bass, MIDI 64 at zero-based step 10, starting from a different page and base while running. Every step asserts the same observables, so a difference points at one handoff.
- **Built from source:** the "Buddy Grid module rebuild" CI job checks that `02cbgrid.mod` is what `grid.c` builds with LLVM 21 and the pinned SDK (`tools/check_grid_build.py`).
- **No device writes:** none of these steps flash, install or write a real SD card.
