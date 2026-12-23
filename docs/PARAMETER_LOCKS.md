# Make the knobs playable, then make them lockable

This started as the planned behavior; the kit Start, Cutoff (LP Filter knob 7), and Drive locks below now ship and are summarized in the [verified destination matrix](#verified-destination-matrix), while the remaining controls are still planned. Start with the [existing Note grid gestures](SEQUENCER_GESTURES.md): Length changes a held note's gate, and FM-1 K3 sets a WTS Scan lock for one pitch. On the computerless test hub (#808), the FM-1 now owns that Scan value beside its leased part notes; it follows the note when moved or copied to Fill, and SAVE writes the optional value in the Rhythm pack's CB Parts file. New firmware reads old v1/v2 records, and a part with no locks retains the original record format. Older firmware rejects the optional Scan flag rather than guessing the record width: back up the project's CB Parts generations before downgrading. Physical dock and analog acceptance are still bench tasks. The Organ bridge already gives Rhythm Start a different job, Rotor, in the [Organ sound view](ORGAN_ENGINE.md#sound-and-controls). Preserve those working gestures and verify the rest of the physical controls before remapping them.

## One gesture, two scopes

- **Sample view, nothing held:** turn a knob to change the selected sound or engine's base value. Show its name and value on the FM-1 and let the player hear it. Rhythm labels should stay literal where practical; where an engine gives a knob a different job, show the actual destination, such as **Start → Rotor**.
- **Note grid, one note or hit held:** turning a supported control writes a lock to that specific note or drum hit, not its sound default. Keep bar, step, pitch or drum lane pinned across the playhead and show the target, parameter and value. Clearing one lock should restore the inherited sound without deleting the note, other locks or automation.
- **Note grid, nothing held:** change the track or sound default, not the step under the playhead. Recording knob movement as lane automation is a separate, explicit action; preserve the existing recording gesture.
- **Unsupported control:** show why, such as **Chorus tone · shared insert**, rather than silently ignoring it or editing the whole track by surprise. Respect a native control that already works, including when returning from a synth to drums.

Borrow the OXI's distinction between a lane's default and values written on the grid, not its menu structure or grid size. See its [modulation guide](https://docs.oxiinstruments.com/oxi-one-mkii-manual/modulation/).

## First gap to reproduce

Buddy Grid's encoder handler emits relative Start movement when no pad is held. The bridge uses it for Organ Rotor, then drops that relative message for other engines; the assignable WTS Scan handler takes the stock panel's absolute Start instead. Test that contrast first: one tick on Rhythm Start should change Scan on the selected assignable WTS slot in Sample view. Holding a note must not change the base Scan, and Organ Rotor and the engine-selection gesture must still work. This is a source-level finding, not a device test. See [the module input](../rhythm-companion/grid.c) and [the bridge routing](../web/engine-slots.js); coordinate with the active WTS archive work before editing the bridge.

## Encoder audit (main `ad36278`, 2026-12-13)

Source-level trace of every physical encoder, after the Buddy Mixer, Bass ARP, SEQ and knob-to-slot work. "Rhythm module" is [`grid.c`](../rhythm-companion/grid.c) `input()`; "bridge" is [`fm1-bridge.js`](../web/fm1-bridge.js) `start()` then [`engine-slots.js`](../web/engine-slots.js) `receiveCR`. A turn with no pad held always leaves the module as `AF <control> <64+delta>`: control 96 for Tune on an assigned synth slot in Sample, 111 for Start, otherwise 80 + knob. What the stock Rhythm firmware does with the same knob is **bench**. [The earlier eight-knob baseline](RHYTHM_KNOB_AUDIT.md) measured the compiled module; this table adds the bridge and the FM-1.

### Rhythm encoders

| Knob | Nothing held (Sample or Note) | Note, one hit held | Gap |
| --- | --- | --- | --- |
| 1 · Tune | `AF 80`: Mixer trim for slot 1 while Mixer is open, otherwise consumed. `AF 96` (assigned synth, Sample): Formant control 1 when Formant is active, otherwise dropped | Synth note (primary WTS, slots 3–8): pitch. Native drum: nothing | No base Tune for kit sounds or synths |
| 2 · Start | `AF 111`: Organ → Rotor; assigned WTS → Scan; Formant → control 2; **16-sound kit → selected sound's sample Start (this slice)**; Mixer open → slot 2 trim. Held track number: engine browse | Native drum: hit velocity, not Start. Synth: note velocity. **Kit hit held in the bridge: Start lock (this slice)**. **Sample kit view, Rhythm kit pad held: `AF 111` still goes out and the bridge locks that sound's hit nearest the playhead** | Native drum Start lock |
| 3 · Length | `AF 82`: Mixer slot 3 trim only | Synth: gate | No base edit |
| 4 · Slope | `AF 83`: Mixer slot 4 trim only | Synth: gate (same as Length) | No Slope destination |
| 5 · Distortion | `AF 84`: Mixer open → slot 5 trim (unchanged); Formant macro when Formant is active. **Mixer closed, 16-sound kit focused → selected sound's base drive**; FM-1 Kit page reads `DRIVE` ([test](../tests/rhythm/rhythm-knob5.mjs)). Otherwise consumed | **Kit hit held in the bridge or Rhythm kit pad (`AF 113/114`): drive lock** | Native drum and synth drive |
| 6 · HP Filter | `AF 85`: Mixer slot 6 trim only | Nothing | No destination |
| 7 · LP Filter | `AF 86`: Mixer open → slot 7 trim (unchanged). **Mixer closed, 16-sound kit focused → selected sound's base cutoff**; FM-1 Kit page reads CUTOFF ([test](../tests/rhythm/rhythm-knob7.mjs)). Otherwise consumed | **Kit hit held in the bridge, or a held Rhythm kit pad: cutoff lock** | Native drum and synth cutoff |
| 8 · Resonance | `AF 87`: Mixer slot 8 trim only | Nothing | No destination |

Kit layout edit ignores all eight knobs.

### FM-1 encoders (SELECT, K1, K2; [`app.c`](../firmware/app.c) `cb_input`)

| Page | SELECT | K1 | K2 | Gap |
| --- | --- | --- | --- | --- |
| Mixer or Settings overlay (any page) | Strip / setting | Strip level | Return level | — |
| Kit | — | Overdub / Replace | — | K2 and SELECT unused. Rhythm Start shows its target and value ([readout](SECTION_CUE_DISPLAY.md)) |
| Drum (native sample) | — | Sample start | Sample length | Base only; no per-hit lock |
| Drum, waveform editor | Save destination | Trim or loop in | Trim or loop out | — |
| Roll (WTS or assigned synth) | — | Overdub / Replace | Scan; per-hit Scan lock with a held step | Only Scan locks |
| Synth | Engine picker | — | Scan | K1 unused |
| Bass | — | Cutoff | Resonance | — |
| Organ | — | Registration | Rotor speed | — |
| FM | Knob page (right: 2) | Ratio · page 2 Feedback | Depth · page 2 Decay | — ([second knob page](FM1_PANEL_CONTROLS.md#second-knob-page-fm-and-chord)) |
| Chord | Knob page (right: 2) | Quality · page 2 Strum | Voicing · page 2 Tone | — |
| FX | — | Chorus mode | Chorus tone (shared insert) | — |
| Formant | Control 0 | Control 1 | Control 2 | — |
| Resample overview | — | Region in | Region out | — |
| Packs, Files, Wave, Slot | List / choice / engine kind | — | — | — |

## Verified destination matrix

Every destination below is exercised in the simulator/bridge test suite with its exact storage field, clear-to-base rule, and wire/audio isolation.

| Destination | Scope & storage | Range (plain) | Controls & readout | Clear-to-base & isolation | Proof |
| --- | --- | --- | --- | --- | --- |
| Kit · Start (`start`) | Base `kit.start[sound]` or per-hit `phrase.notes[step].start` | `0–127` (`0`) | Rhythm Start (`AF 111`, kit focused; held hit or held Rhythm kit pad `AF 113/114` nearest playhead), kit panel slider, `editKitSound("start", delta)`; FM-1 Kit readout param `0` | `clearKitLock("start")` restores `kit.start[sound]` (or `0`) without clearing Cutoff or Drive; adjacent hits/lanes stay sample-identical | [parameter-locks](../tests/rhythm/parameter-locks.mjs), [rhythm-cue-lock](../tests/rhythm/rhythm-cue-lock.mjs), [kit-lock-reopen](../tests/rhythm/kit-lock-reopen.mjs), [multilock-reopen](../tests/rhythm/multilock-reopen.mjs) |
| Kit · Cutoff (`cutoff`) | Base `kit.cutoff[sound]` or per-hit `phrase.notes[step].cutoff` | `0–127` (`127`, unfiltered) | Rhythm LP Filter (`AF 86`, Mixer closed & kit focused; held hit or held Rhythm kit pad `AF 113/114` nearest playhead), kit panel slider, `editKitSound("cutoff", delta)`; FM-1 Kit readout param `1` (`CUTOFF`) | `clearKitLock("cutoff")` restores `kit.cutoff[sound]` (or `127`) without clearing Start or Drive; per-voice filter isolates overlapping tails | [parameter-locks](../tests/rhythm/parameter-locks.mjs), [rhythm-knob7](../tests/rhythm/rhythm-knob7.mjs), [kit-lock-reopen](../tests/rhythm/kit-lock-reopen.mjs), [multilock-reopen](../tests/rhythm/multilock-reopen.mjs) |
| Kit · Drive (`drive`) | Base `kit.drive[sound]` or per-hit `phrase.notes[step].drive` | `0–127` (`0`, dry) | Rhythm Distortion (`AF 84`, Mixer closed & kit focused; held hit or held Rhythm kit pad `AF 113/114` nearest playhead), kit panel slider, `editKitSound("drive", delta)`; FM-1 Kit readout param `2` (`DRIVE`); 12-byte SysEx `58` when `drive > 0` | `clearKitLock("drive")` restores `kit.drive[sound]` (or `0`) without clearing Start or Cutoff; explicit `0` overrides a driven base; pre-mix per voice | [parameter-locks](../tests/rhythm/parameter-locks.mjs), [rhythm-knob5](../tests/rhythm/rhythm-knob5.mjs), [drum-engine](../tests/rhythm/drum-engine.mjs), [kit-track3-reopen](../tests/rhythm/kit-track3-reopen.mjs) |
| WTS / Assigned Synth · Scan (`scan`) | Base `slot.patch[0]` or per-note `phrase.notes[step].scan` | `0–127` | Rhythm Start (`AF 111`) in Sample view for base; FM-1 K3 in Roll for held-step Scan lock | **SEL** clears Scan lock on held step without deleting the note | [wts-archive](../tests/engines/wts-archive.mjs), [SEQUENCER_GESTURES](SEQUENCER_GESTURES.md) |
| Synth · Pitch / Velocity / Gate | Per-note on held step (`pitch`, `velocity`, `gate`) | MIDI / `1–16383` | Rhythm Tune (`AF 80`, primary WTS pitch), Start (`AF 111`, velocity), Length/Slope (`AF 82/83`, gate) | Edits only the held step | [SEQUENCER_GESTURES](SEQUENCER_GESTURES.md) |
| FX Rack · Step locks | Per-step per-track lock in `FxLockStore` | Effect-specific | `FxLockSession.holdStep(track, step)` + `editParam(rack, param, value)` | Clearing a step lock restores the rack base value; adjacent steps and other tracks stay at base | [fx-locks-recall](../tests/engines/fx-locks-recall.mjs) |

## First slice: kit Start and cutoff (2026-12-13)

The locks live in the bridge and the kit mixer, not in `grid.c`: the 16-sound kit's steps are bridge data, and the module has no RAM to spare. `02cbgrid.mod` is unchanged.

- **Base sound edit.** With the kit focused and nothing held, Rhythm Start (`AF 111`) changes the sample Start of the last sound struck on a finger pad, so every hit of that sound moves. `editKitSound("cutoff", delta)` does the same for low-pass cutoff (browser panel, or Rhythm knob 7 with the Mixer closed; see below). Values are stored as optional `kit.start` and `kit.cutoff` arrays of 16.
- **Per-hit locks.** `holdKitHit(step, sound)` holds one hit; the same turn then writes `start` or `cutoff` on that note only. `clearKitLock(id)` removes one lock and the hit inherits the sound again. Only locked values are stored, next to the existing WTS `scan` lock.
- **Renderer.** A shaped hit is `F0 7D 43 42 58 pack sample velocity start cutoff F7`. Start is 0–127 of the sample length; cutoff 127 is the unfiltered sample, and an unshaped hit still uses the nine-byte packet. Each voice keeps its own one-pole filter, so a locked tail never colours another voice. See [DRUM_ENGINE.md](DRUM_ENGINE.md).
- **Browser.** The drum kit panel has Start and Cutoff sliders and **Hold this step's hit**.
- **Proof.** [`tests/rhythm/parameter-locks.mjs`](../tests/rhythm/parameter-locks.mjs) runs the real bridge lane through the compiled mixer across 6 test cases: base Start, Cutoff, and Drive edits move every kick identically and leave the snare untouched; Start, Cutoff, and Drive locks on the step-9 kick leave the step-1 kick and the snare sample-identical in both bars; `clearKitLock` restores Start, Cutoff, and Drive independently to their inherited base (and explicit dry `0` overrides a driven base); cold save/reopen recall into an empty session preserves all three locks, rejects out-of-range values, and loads legacy kits unchanged; a removed held hit never falls through to a base edit, and simultaneous tails mix linearly. [`tests/rhythm/test_drum_engine.py`](../tests/rhythm/test_drum_engine.py) proves the voice-level isolation in C.
- **Held Rhythm pad (2026-12-13).** In Sample with the kit focused, a held Buddy Grid kit pad (the module's `AF 113/114` held mask) selects that pad's sound and its hit nearest the playhead, earlier first, through `holdKitHit`. The module now sends Start (`AF 111`) while that pad is held. Lifting the pad releases the hit. With no hit for the sound, Start edits the sound. Proof: `tests/rhythm/rhythm-cue-lock.mjs` and the native `kit start` case.
- **LP Filter.** With Mixer closed, Rhythm knob 7 edits the selected kit sound's cutoff or locks the held hit (or held Rhythm kit pad). The [routing test](../tests/rhythm/rhythm-knob7.mjs) checks the target and the [FM-1 readout](SECTION_CUE_DISPLAY.md). Buddy Grid forwards knobs 2, 5 and 7 while a kit pad is held in Sample; the [linked test](../tests/linked/test_kit_lock_chain.py) locks all three from a held pad (#575).
- **Distortion.** With Mixer closed, Rhythm knob 5 (`AF 84`) edits the selected kit sound's drive or locks the held hit (or held Rhythm kit pad), and emits FM-1 Kit readout param `2` (`DRIVE`). The [knob 5 test](../tests/rhythm/rhythm-knob5.mjs) checks Mixer-open trim, Formant macro preservation, base drive audio difference, and two-knob locking (`drive` + `cutoff`) on one held step while the adjacent hit stays sample-identical.

### Lock Drive on one kit hit

Open **Polyphonic drum kit → Open simulator** in the [kit editor](../web/rhythm-samples.html#polyKit). Choose a sound and add hits on steps 1 and 9. With **Hold this step's hit** clear, set **Drive** for both hits. Select step 9, check **Hold this step's hit**, and raise Drive. Play the loop to compare the kicks. Save the simulator project, reopen the page, and reload the project to hear the same two settings. **Clear Drive lock** makes the selected hit inherit its sound's current Drive level. An explicit zero keeps that hit dry even when the sound has Drive.

Each kit voice blends its own filtered sample with a clipped signal at four times the gain. Drive is applied before velocity and mixing, so another hit can ring over the edited one with its original timbre. [PCM comparison and cold reopen](../tests/rhythm/parameter-locks.mjs) and [project archive replay with seven other slots](../tests/rhythm/drum-engine.mjs) exercise both paths.

### Eight-bar save and reopen

Run `node tests/rhythm/kit-lock-reopen.mjs`. The test writes the bridge's phrase archive to a temporary WAV, starts a fresh bridge session with empty local storage, and restores the kit from that file. It compares 36 scheduled hits and every rendered PCM sample over two continuous eight-bar laps before and after reopening. [Archive and playback test](../tests/rhythm/kit-lock-reopen.mjs)

[`tests/rhythm/multilock-reopen.mjs`](../tests/rhythm/multilock-reopen.mjs) widens this to 20 locks in all eight bars: Start alone, cutoff alone and both together, a four-hit stack with three differently locked sounds, hits on every bar's first and last step, and base edits on three sounds. It renders two laps through the bridge lane and the compiled mixer, reopens from the simulated card and checks every PCM sample. The same slots then round-trip through the desktop store ([`tools/project_store.py`](../tools/project_store.py), via [`tests/helpers/multilock_store.py`](../tests/helpers/multilock_store.py)) with identical lock data. A single bad lock value refuses the whole project in both stores. The bridge skips that archive and reopens the last complete one; the desktop store publishes nothing and refuses a checksummed revision that contains it.

The phrase includes a kick with Start and cutoff locked together and a simultaneous snare whose locks override its own base settings. The audio checks isolate each voice, change each kick lock independently, and follow a cymbal tail into the first kick of the next lap. Physical timing and the maximum simultaneous locks before dropouts still need a Rhythm bench run with the kit renderer connected. [Audio checks](../tests/helpers/kit-lock-audio.mjs) · [Rhythm adapter status](DRUM_ENGINE.md)

## Order of work

| Slice | Start here | Proof |
| --- | --- | --- |
| 1. Knob coverage | Inventory the eight Rhythm encoders in Sample and Note, and FM-1 controls on representative drum, resample, WTS and Organ pages. Trace input, displayed value and audio destination. Record each as working, missing, or intentionally reserved, including modifier and selected engine. | Pick one missing sound edit and wire it end to end in the simulator. Turning it changes the selected sound and its readout; selecting another sound and returning restores the right values. Switching back to drums preserves their native behavior. |
| 2. Multiple locks on one hit | Keep the proven WTS Scan lock as a reference. First prototype **sample start and low-pass cutoff** on one kit hit in the simulator. Use stable parameter IDs with a range and scope per destination; store only values that are actually locked. Expose the engine's useful controls in compact groups, not permanent extra knobs or a full-screen list. | A two-hit loop has both locks on the first hit. Clear just cutoff and prove Start still applies. The unlocked hit and another lane match their baseline, even across a bar boundary with a pad held. Old Scan-only material still loads unchanged. |
| 3. Effects with the right scope | Add per-hit or per-voice controls only where the engine has an independent audio path. For a shared insert or send with tails, start with clearly labeled **track/mix automation** only where its actual owner exposes a control. Examples to evaluate: track delay send and the shared Juno chorus tone. | Two overlapping notes retain their respective per-voice settings. A shared effect move does not masquerade as a single-note lock or reset tails. Stop and restart restore the intended baseline, with no stale events. |
| 4. Save and performance | Extend the existing project/phrase path. New lock data must survive reopening or be explicitly unsupported, never become unrelated parameters. Keep route names and ranges stable. Measure how many simultaneous locks the pair can dispatch without audio dropouts before setting hardware limits. | Reopen an eight-bar phrase with several locks from a spare project, verify legacy material, and compare rendered audio at the wrap. Keep simulator assertions separate from owner CPU, latency and physical pad tests. |

The goal is a wide catalog of useful controls, with the same gesture for setting or clearing them. Don't imply every physical knob has a destination on every engine or that a shared effect is a private insert.
