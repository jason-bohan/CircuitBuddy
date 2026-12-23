# CircuitBuddy control flow: one instrument, two panels

The Circuit Rhythm and FM-1 share one selected Buddy track, one playing song,
and one transport. The FM-1 screen tells you where you are. The Rhythm pads,
knobs and buttons are another way to operate that same instrument, not a
second editor with its own selected engine. The Extended display can show a
different view, but does not take control of the instrument.

This is the **intended Buddy behavior**, not a statement that each preview or
hardware action already passes. For current evidence see the
[Rhythm simulator contract](RHYTHM_SIMULATOR_CONTRACT.md) and
[emulation roadmap](EMULATION_ROADMAP.md).

## Choose or change a sound

1. In Buddy Grid, press **Sample** and release it. The numbered Rhythm
   buttons now select instruments. Tap **1** to focus the drum kit in the
   Buddy Backbeat reference song. Tap **2** to focus the instrument assigned
   to Buddy Track 2. It starts as **WTS**, not a reserved WTS slot.
2. The FM-1 shows the chosen track and its engine. If you choose WTS from the
   FM-1 instead, the Rhythm's selected track follows. Choosing a track alone
   does not reassign it, alter a sample, overwrite notes, or stop playback.
3. **Hold numbered 2** in Buddy Sample view to open the FM-1 engine picker
   for **Buddy Track 2**. This is a hold of the numbered button, not a turn of
   the second knob. The screen identifies the track and distinguishes its
   current engine from a highlighted candidate. Turn **SELECT** to browse,
   press **SEL** to confirm, or press **SEQ** to cancel. Release of the held
   button alone does not replace the engine. Existing routes that use
   held-number + Start/arrows on other slots are documented in the
   [user manual](USER_MANUAL.md#select-an-instrument-or-open-its-grid).
4. Show a choice as installed only after both sides accept it. Unavailable
   engines are disabled with a reason. A Rhythm-hosted Arrhythmia engine is
   tied to the loaded pack and the Rhythm's physical Track 8. That hardware
   lane is not Buddy's logical Track 8. Don't offer a second live Rhythm
   engine or substitute a different sound without saying so.
5. In **Note**, a numbered button can choose a page rather than an
   instrument. The FM-1 must make the current view clear. Returning to
   **Sample** restores the numbered track controls. Stock Rhythm mode
   keeps its own gestures outside Buddy Grid.

## Follow the screen when you edit

- Show **track, engine, and view** before the control names. Each visible
  knob shows the current parameter and value. A mapped control changes
  that parameter on the selected target, not the last drum you touched.
  Unsupported controls must not show pretend values or silently edit a
  different track.
- **FX** on either face follows the shared selection. WTS opens its FM-1
  inserts, including Unison where supported. The drum kit opens the
  focused sound's Track FX (Kick in the clean fixture). Rhythm Grid FX and
  Shift + FX are separate gestures. Opening the view adds no effect.
- Opening **Mixer** changes what the knobs do, not which instrument plays.
  A Rhythm macro changes its track level; hold **Shift** and turn it for
  pan. On leaving Mixer, restore the prior view and its controls.
- In Buddy Play, plain **Sample Rec** opens the take editor. **Hold Shift
  and press Sample Rec** to leave Buddy Grid and show the normal Rhythm
  panel. Leaving is not Save and does not stop transport. On a computer,
  include a real held Shift key and the on-screen held Shift gesture in
  testing; don't use a shape change as proof that the module exited.

### Sample → WTS → FX → Kit FX

Start Buddy Backbeat with WTS assigned to Buddy Track 2, Kick selected in the Track 1 kit, and the drums playing. Tap **Sample** and release it. Keep Shift released for both FX buttons. The browser runs the shipped Buddy Grid module and draws the FM-1 LCD. The storyboard shows the four screens at 240 × 240. [Player walkthrough](USER_MANUAL.md#switch-between-wts-and-kit-effects-in-the-browser) · [LCD storyboard and build](../design/playground/astra-fx/README.md)

The gesture matrix below records **view → gesture → target → feedback → cancel/recovery → surface/build → evidence** using distinct statuses (**browser verified**, **firmware-emulator verified**, **hardware verified**, and **blocked** with a reason). Physical FM-1 + Rhythm **hardware verified** status remains open for these flows pending physical bench sign-off.

| View | Gesture | Target | Feedback | Cancel / recovery | Surface / build | Evidence |
| --- | --- | --- | --- | --- | --- | --- |
| Buddy Sample | Tap Rhythm **2** | The instrument assigned to Track 2 | The module confirms **WTS** and the FM-1 shows the synth. | Tap **1** to return to the kit. | Browser (`web/native-grid.js`) | **browser verified** — [panel rehearsal](../tests/browser/test_astra_fx_flow.py) |
| WTS | Tap **FX** on either face. Turn FM-1 **K1**. | Juno chorus on the FM-1 sound | **WTS · TRACK 2** and **Juno chorus** identify the page. K1 changes Mode while the beat plays. | Tap **1** to leave WTS. Returning via **2**, **FX** recalls the edited mode in this session. | Browser (`web/native-grid.js`) | **browser verified** — both FX buttons and Mode readback ([panel rehearsal](../tests/browser/test_astra_fx_flow.py)) |
| WTS FX, Rhythm still in Sample | Tap **1** | Track 1 Drum Kit, initially Kick | The Rhythm reports **Drum Kit**. The FM-1 returns to the kit sound. | Tap **2** to focus WTS again. | Browser (`web/native-grid.js`) | **browser verified** — slot and LCD readback ([panel rehearsal](../tests/browser/test_astra_fx_flow.py)) |
| Drum Kit | Tap **FX** on either face. Turn FM-1 **K1**. | The selected kit sound | **KIT FX · TRACK 1** appears above **Kick**. K1 changes Drive. K2 and K3 are labeled High-pass and Low-pass. | Tap **2**, then **FX**, to return to WTS. | Browser (`web/native-grid.js`) | **browser verified** — both FX buttons and Drive readback ([panel rehearsal](../tests/browser/test_astra_fx_flow.py)) |
| Number tap awaiting confirmation | Tap **FX** before the Rhythm reply arrives. | The last confirmed instrument stays selected until the module reports the new one. | FX waits for the reply, then opens the confirmed target. The same backing drums continue. | Let the reply finish. A second FX press is unnecessary. | Browser (`web/native-grid.js`) | **browser verified** — delayed **2** and **1** replies ([panel rehearsal](../tests/browser/test_astra_fx_flow.py)) |
| Module request failed | Read **Buddy Grid unavailable** and its reason below the Rhythm. | The failed request supplies no new target. | The module panel disables FX and its numbered buttons. Pending FM-1 FX requests are discarded. | Once the simulator and saved project are available, reload the rehearsal, tap **Sample** and select the track again. A fresh session discards old requests. | Browser (`web/native-grid.js`) | **blocked** — failure/recovery inspected in code; live Renode SD session refuses with code `03` |

The browser rehearsal checks one uninterrupted transport run and zero project writes during the sequence. Cold recall of the knob edits and physical FM-1/Rhythm operation remain **blocked** (unverified on physical hardware) for this flow. [Acceptance check](../tests/browser/test_astra_fx_flow.py)

### Sequencer roll (`CB_ROLL`) and OXI navigation gestures

| View | Gesture | Target | Feedback | Cancel / recovery | Surface / build | Evidence |
| --- | --- | --- | --- | --- | --- | --- |
| `CB_ROLL` (browsing: no Rhythm pad holds the note) | Turn **K1** (left/right), **K2** (up/down), **SELECT** (left/right) | The FM-1's pick (`cb_roll_move`, `cb_roll_select_step`); SysEx `90` slot, step and, from K1/K2, pitch, so the bridge focuses that note of a chord | Ring shows `K1/K2 Move` and the note, such as `D4 Step 5`, in lilac. K1 goes to the next step with a note, round the bar, at the nearest pitch; K2 to the nearest note above or below, stopping at the top and bottom. Nothing is edited. **K3** picks Overdub/Replace (AF `117` 4/5); **K4** is Scan, Bass Res or Organ Rotor. | Turn back. | Firmware (`firmware/app.c`) & Bridge (`web/engine-slots.js`) | **firmware-emulator verified** — [host test](../tests/firmware/test_fm1_kit_host.py); **linked verified** — [roll browse test](../tests/linked/test_roll_browse_chain.py) (bridge and hub) |
| `CB_ROLL` (a Rhythm pad holds the note) | Turn **K1** (Gate) or **K2** (Vel) | Held note on active synth slot (`cb_roll_edit`, SysEx `89`; on the hub `hp_roll_edit` edits the FM-1's own part). The bridge's SysEx `86` carries a last byte, 1 when a pad holds the note, so the FM-1 knows held from picked | Footer/rings show `<Note> K1 Gate` (`ticks`, clamped 1–16383) and `K2 Vel` (1–127) in lilac. | Release the pad: K1/K2 scroll again. On WTS, **K3** sets that hit's Scan lock (SysEx `85`); `SEL` clears Scan lock if locked. | Firmware (`firmware/app.c`, `firmware/hub-parts.h`) & Bridge (`web/engine-slots.js`) | **firmware-emulator verified** — [host test](../tests/firmware/test_fm1_kit_host.py); **browser verified** — [slot test](../tests/engines/engine-slots.mjs); **linked verified** — [roll browse test](../tests/linked/test_roll_browse_chain.py) |
| `CB_ROLL` | Tap **EDIT** | Roll zoom level (`cb_roll_zoom`, `(zoom + 1) % 3`) | Cycles title between **16-Step** (`0`), **Wide 2-Oct** (`1`), and **CR 8x4** (`2`). | Tap **EDIT** again to cycle back to **16-Step** (`0`). | Firmware (`firmware/app.c`) | **firmware-emulator verified** — [host test](../tests/firmware/test_fm1_kit_host.py) |
| `CB_ROLL` (detail active, no Scan lock) | Tap **SEL** (**Go CR**) | Rhythm 8×4 grid window (`cb_roll_jump_cr`, SysEx `91` → bridge `jumpCRToNote` → Buddy Grid view restart) | Moves only the Rhythm: Buddy Grid restarts at CR page (`step / 8`) and base pitch (`clamp(pitch - 1, 29, 100)`), Follow off, the bar's notes lit; status `CR grid -> note`. The FM-1 roll keeps its page, base, zoom and note (#504). | Tap **SEL** when Scan-locked clears Scan lock (`Clear lock`) instead; use CR arrows/page buttons to move window. | Firmware (`firmware/app.c`) & Bridge (`web/engine-slots.js`) | **firmware-emulator verified** — [host test](../tests/firmware/test_fm1_kit_host.py) |
| CR Note view (synth slot focused) | Press CR **Note** (`0xAD 108 1`) | Rhythm 8×4 grid window (`jumpCRToNote`) | Restarts Buddy Grid at the focused step's page and pitch window (SDK upload, view mode 6) and reports `CR grid -> Step N · Page P · Base B`. Nothing is sent to the FM-1 roll. | Press **Sample** or CR **▲/▼** / **1–2** to restore normal page/pitch window. | Bridge (`web/engine-slots.js`, `web/jacquard-live.js`, `web/jacquard-record.js`) | **browser verified** — [slot test](../tests/engines/engine-slots.mjs), [restart staging](../tests/rhythm/go-cr-view.mjs), [native grid](../tests/rhythm/test_rhythm_grid_native.py) |
| Nested FM-1 page (`CB_FILES`, `CB_WAVE`, `CB_SLICE`, `CB_RESAMPLE`, etc.) | Double-tap **SEQ** (Back) within 350 ms | FM-1 navigation stack (`back_armed`, `last_back_ms <= 350u`) | Single tap steps up one level; double-tap returns directly to **WTS Home** (`CB_SYNTH`). | Cancelling a request or destination modal (`cb_dest_mode`, `cb_replacing`) does not arm double-tap; wait > 350 ms for single-step Back. | Firmware (`firmware/app.c`) | **firmware-emulator verified** — [host test](../tests/firmware/test_fm1_kit_host.py) |
| Playing or stopped transport (OXI Double-Stop) | Two consecutive CR **Stop** (`0xFC`) messages without intervening **Start** (`0xFA`) | All 16 MIDI channels on FM-1 and Rhythm | Broadcasts MIDI **CC 123 (All Notes Off)** across channels 1–16; silences kit and synth voices immediately. | First **Stop** never panics; **Start** resets the sequence. Press **Play** to resume. | Bridge (`web/engine-slots.js`) & Firmware (`firmware/app.c`) | **browser verified** — [drum engine test](../tests/rhythm/drum-engine.mjs); **firmware-emulator verified** — CC 123 silence in [host test](../tests/firmware/test_fm1_kit_host.py) |
| `CB_FX`, `CB_SYNTH`, or `CB_ORGAN` | Hold **FX**, **HOME**, or **SEL** for ≥ 700 ms | Page defaults (`cb_chorus=1, cb_tone=70`; `cb_scan=32`; `organ_reset`) | Shows `FX reset`, `Scan reset`, or `Organ reset` notice for 1 s and updates hardware/MIDI controls. | Release before 700 ms to avoid resetting; turn **K1**/**K2** to re-adjust. | Firmware (`firmware/app.c`) | **firmware-emulator verified** — [host test](../tests/firmware/test_fm1_kit_host.py) |
| Physical FM-1 + Rhythm bench | Any of the above on physical hardware | Live USB/docked hardware pair | — | — | Physical hardware | **blocked** — physical bench sign-off and cold reload check still pending |

### Rhythm Start in the playable simulator

In the native Buddy Grid browser rehearsal, press and release **Sample**, then
tap **2** for WTS or **1** for Kick. Drag the visible **Start** knob up or down
(or focus it and use the arrow keys). The knob changes **WTS Scan** or
**Kick Start** only after the guest replies to that turn. Moving between
views or instruments, holding a pad, or leaving/reloading the module cancels
a pending turn. This Start mapping is disabled in Note, Mixer, FX, and the
Track 2 picker. Turning it does not save the project or stop transport.
Other Rhythm knobs and hardware parity are not verified by this mapping.

## Release check: run these steps on one build

| Check | Pass condition |
| --- | --- |
| Track and FX follow both ways | From Sample, tap 1 → Drum Kit, tap 2 → WTS. Pick WTS on the FM-1 and confirm the Rhythm selected 2. Open FX on both faces: WTS inserts. Return to Kick, then open both FX buttons: Kick Track FX. Verify the guest confirms the selection and the same backing drums continue. |
| Hold and choose | Short tap 2 only focuses it. Hold 2 opens a picker explicitly labeled for Track 2. Release alone, cancel and focus loss do not write an assignment. Apply an available engine and verify actual sound plus one mapped control before switching back to WTS. Other tracks and their notes, samples and takes stay intact. |
| Contextual knobs | Check a WTS control (Scan), a drum control (Start or Length), and Mixer level / Shift pan. Read target and value on the screen; verify a real audio or parameter change on that target and none on a neighboring target. Label each other mapping verified, not wired, or hardware-only instead of claiming it from this spot check. |
| Record, play and leave | Play notes with the computer keyboard in the embedded and popped-out FM-1. Open a Buddy Play take with Sample Rec. Hold Shift and press Sample Rec to exit; confirm the normal panel returns, transport is unchanged, and no revision is saved. |
| Controls remain readable | Number labels, selected indicators, knob labels and the FM-1 title identify the active controls without relying on color alone. |

Record the exact build and report browser, firmware emulator, and hardware
results separately. If a row fails, keep the preview marked unverified.


### Browser Track 2 live audition

In Buddy Grid Sample view, hold Rhythm Number 2. Choose Bass in the
picker (or turn FM-1 SELECT), then press SEL or Apply to load it.
The FM-1 shows **Track 2 · Bass** when the voice is ready. Play FM-1
keys and turn K1 for Cutoff. Hold Number 2 again and Apply WTS to return;
its Scan and settings are unchanged. Back cancels a staged choice.

Press **Save** in Buddy Grid to keep the applied Track 2 engine and its Bass
Cutoff on the simulator card. Reopen the project and tap **Sample → 2**
to play the saved sound. Applying WTS and saving makes WTS the Track 2
engine on the next load. Projects from before this feature open with WTS
and a Bass Cutoff of 62. This page supports live Bass keys. Sequencing a
Bass phrase is a separate roadmap item.
