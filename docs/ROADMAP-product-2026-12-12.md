# CircuitBuddy product roadmap (Codex version, 12 December 2026 16:09)

> Restored by Claude Code. This was `ROADMAP.md` until an OpenCode rewrite replaced the whole file at 16:17:37 the same day. That rewrite started from an older stub of the file and did not carry this content forward. The owner decides which version, or which merge, becomes `ROADMAP.md`. Text below is as it stood, plus the claim table as of 16:17. The repository has no commits yet, so this file is the only copy.

## Start here for another agent

**First assignment: review the drum editor at 240 × 240.** Open the [loop-editor capture](../design/drum-loop-editor.png) beside [Hundekraft’s editor](https://hundekraft.github.io/op1-workshop/manual.html#sampedit) and the [Octatrack audio editor, chapter 13](https://www.elektron.se/media/2026/08/Octatrack-MKII-User-Manual_ENG_OS1.40C_260827.pdf#page=81). Show the proposed changes in Trim, Loop and Save-to-pad using the same sample and marker positions. Include a long filename, coincident endpoints, a short transient, and an empty or loading state. Judge them at panel size. A useful review says which gesture becomes easier and shows the before/after. The DSP, firmware flashing and the user’s active project are outside this design review.

The native screen is drawn in [firmware/app.c](../firmware/app.c). The [phone renderer](../firmware/phone-display.h) and [web lab renderer](../web/display.js) are separate implementations. The native simulator runs the same app and audio code as the instrument. The web lab is an independent performance demo. See the [build instructions](../README.md) and [user manual](USER_MANUAL.md).

## Claims as of 16:17

| Item | Status |
| --- | --- |
| First assignment: drum editor design review at 240 × 240 | ✅ Claude Code (2026-12-12). [Review](../design/review/README.md) with before/after frames ([contact sheet](../design/review/contact-sheet.png)). |
| 1. Sample editor playable | Open. Bench checklist ✅ Claude Code: [BENCH_M1.md](BENCH_M1.md). |
| 2. Engine-track contract | 🚧 Codex (2026-12-12 16:12). Files: `firmware/app.c`, `firmware/audio.h`, `firmware/track-audio.h`, `web/engine-slots.js`, `web/fm1-bridge.js`, `web/jacquard-live.js`, `web/take-save.js`, `web/rhythm-kit.js`, `tests/engines/engine-slots.mjs`, `tests/engines/track-audio.mjs`, `tests/firmware/test_fm1_mvp.py`, `docs/ENGINE_TRACKS.md`. |
| 3. Kit, synthesis and FX | Open. |
| 4. Sequencer gestures | Open. |
| 5. One authoritative SD project | Host reference ✅ Claude Code: `tools/project_store.py` format 2, verified audio before publish, migration, 14 tests. Engine fields, Rhythm-side protocol and card-pull test open. |
| 6. Remove the laptop | Open; after 5. |
| 7. Repeatable setup | Open; after 6. |
| Architecture decision after 1–2 | Open; needs bench measurements. |

**For a handoff on another machine.** Open this directory as the project root. The FM-1 SDK lives at `platform/fm1-base`, pinned to revision `09dedbee331636b31aa69667a49cae2352c7c752`. The portable source bundle includes the screen captures and tests. Obtain the pinned SDK separately for firmware builds. The original OXI PDF and LOOM binary are files supplied by the owner on the development laptop. Remote reviewers can use [OXI’s official documentation](https://docs.oxiinstruments.com/) and the public Workshop and Octatrack references above.

## What the musician should be able to do

Power up the two boxes, reopen a song from the Rhythm SD card and start playing. Tap the kick row to see its filename and waveform on the FM-1. Hold a key, find the attack, set a sustain loop, and save the chosen audio to a kit pad. Switch to Bass, explicitly select Poly, hold a chord and turn on the arp. The two-bar drums keep repeating while an eight-bar synth phrase records. A phone in landscape can show a larger waveform or bar overview. Everything needed to finish the song stays accessible on the instruments.

## Where the build stands · 12 December 2026

| Evidence | What it establishes |
| --- | --- |
| Previously checked on the physical pair | Buddy Grid plays the saved backbeat, restores an edited kick after a restart, shows the moving playhead with Follow on/off, and links drum rows to named waveforms. Returning to the kit can leave the WTS phrase running. |
| Installed baseline | FM-1 firmware and the Rhythm SD module were updated for WTS and the first Resample engine. The bridge subsequently reported **Following Buddy Grid**. The installed resampler uses a shared working take. |
| New candidate in the workspace | The native editor auditions trim and sustain-loop changes on a held key. A confirmed crop is written to an empty SD sample slot, verified, then assigned to the chosen drum. Bass adds Mono, explicit Poly and an arp. The native and bridge tests exercise these paths. Physical crop recall, bass clock timing and worst-case CPU are open bench checks. |
| Current constraints | The bridge reads files and coordinates extra tracks. The primary kit uses native Rhythm lanes. The first two track assignments are fixed. Shared RAM takes, bridge drafts and separate project/archive saves still exist. |

## Milestones in dependency order

| Milestone | Deliverable | What proves it |
| --- | --- | --- |
| 1. Make the sample editor playable | Row selects source. The screen identifies file and duration. K1/K2 move the outer trim or inner sustain loop. Audition stays live under a held key. Save names the destination before writing. | On a spare project, edit a short kick and a long SD WAV. Hear a changed attack and loop without retriggering. Save to a different pad, hear it on the Rhythm, save the project, restart and compare the pad, crop bytes and source. Repeat with a full card and a disconnected cable. |
| 2. Establish the engine-track contract | Eight logical engine slots. Each owns its settings, phrase, loop length and sample references. Stock-compatible project import preserves existing patterns. Use WTS, Resample and Bass as distinct test cases. | Swap an engine on an assigned track, change pages, and reload. Changing page preserves instrument, editing a sound preserves pattern, and switching tracks keeps other parts playing. Two Resample slots recall two different takes. |
| 3. Qualify the kit, synthesis and FX | One polyphonic drum engine with 16 assignable sounds, independent of the remaining seven slots. Keep the movable finger-pad subset, including 3–3–2. WTS keeps Scan and Juno chorus. Bass starts mono, switches to chords deliberately and can arpeggiate held notes. Rhythm owns its supported effects and final mix. | A ringing cymbal survives a kick. Play Bass and WTS over drums, release overlapping notes, vary tempo and transport, and check for clicks and stuck notes. Measure audio block time, underruns, voice stealing and memory with the phone updating. |
| 4. Finish the sequencer gestures | Eight steps per page. Hold Sample + number to enter an engine grid. Synth grid shows pitch over time, distinct attacks and per-note gates, offscreen-note hints, bar overview when nothing is selected, and Follow/pin. Locks target a hit. FM-1 and Rhythm share Record/Play meanings. | Stack two pitches, extend just one and then both. Record eight synth bars over two drum bars. Overdub and replace only the armed lane. Move Scan during playback and again during record. Automation stays on the existing grid. Test record-arm, first-note start and audio-input start independently. |
| 5. Make one SD project authoritative | One named project stores kit mappings, audio references, engine patches, complete phrases, gates, automation and per-engine lengths. Save newly recorded audio and verify it before publishing the project that references it. Version the format and retain the last valid save. | Cold-start with no laptop, restore by filename and compare notes, audio, colors, pad map and patch values. Remove the card during a test save and recover the previous project. Open a copy of Buddy Backbeat from before the migration. |
| 6. Remove the laptop from performance | Move project and sequencer exchange onto a measured device-to-device transport. Keep FM-1 audio into the Rhythm and use the Rhythm master out. Add capture of the actual Rhythm mix separately from FM-1 internal capture. Phone Mirror and Extended are optional. | Run the full song from power-on without a laptop. Disable the phone mid-edit and finish locally. In Extended mode show the larger waveform or horizontal piano roll while the FM-1 remains usable. Reconnect without duplicate notes, lost edits or a transport restart. |
| 7. Ship a setup someone else can repeat | Publish matched versions, backup/restore and rollback procedures, a short first-song walkthrough and a current panel map. Keep a development/debug setup alongside the standalone wiring diagram. | A second musician can wire the rig, create a beat, capture a sound, save, power-cycle and hear the same result using the manual alone. |

**Architecture decision after milestones 1–2.** Benchmark the current Rhythm host’s SD access, sample memory and DSP interface using the 16-sound kit workload. Record measured limits and the APIs the kit still needs. Use that evidence to decide whether to extend the companion or start a complete Rhythm firmware. A full rewrite is a decision point, not an existing dependency.

## Visual direction and references

| Reference | What to take into the design |
| --- | --- |
| OXI ONE MkII manual v2.2.5b (missing: the owner's local PDF, not in this repository) and [official releases](https://github.com/OXI-Instruments/OXI-One-MkII-Releases/releases) | Printed pp. 18, 27 and 47 cover grid conventions, drum lanes and gates. See p. 100 for arps, p. 194 for modulation lanes and p. 221 for arrangement. Borrow the consistency of the gestures. Adapt the 16 × 8 examples to the Rhythm’s 8 × 4 panel. |
| [Original OP-1 recording guide](https://teenage.engineering/guides/op-1/original/recording-external-sources) and [engine reference](https://teenage.engineering/guides/op-1/original/reference) | Make the source audible and identifiable. Distinguish sample start/end from loop start/end. Let a recording become playable immediately. |
| [Workshop sampler tools](https://hundekraft.github.io/op1-workshop/manual.html#sampletools), [Sampler+](https://hundekraft.github.io/op1-workshop/manual.html#samplerplus) and [sample editor](https://hundekraft.github.io/op1-workshop/manual.html#sampedit) | Compare zoom around the last marker, direct key audition, forward loops and readable encoder labels. Keep advanced processing off the main performance view until its gesture earns the screen space. |
| [Octatrack MkII audio editor](https://www.elektron.se/media/2026/08/Octatrack-MKII-User-Manual_ENG_OS1.40C_260827.pdf#page=81) | Review the separation of Trim, Slice, Edit and File, how the waveform retains context, and the semantics of previewing from a marker. Use distinct marker shapes and a visible destination. |
| Custom lapsteel design and native screen capture (missing: a separate `fm1-lapsteel` checkout, not in this repository) | Use the project’s own instrument character: clear silhouettes, restrained depth and visible motion tied to what the musician hears. Check it on the FM-1 screen itself. |
| LOOM resampler handoff (missing: the owner's local file, not in this repository) | The supplied handoff is a compiled firmware package. Use the owner’s reference for readable larger text, sound and RAM behavior. Its internal design and extra memory capacity have not been established from source. |
| Physical Rhythm panel reference (missing: the path was a temporary clipboard file) | Match numbered buttons, nav arrows, encoders and the 8 × 4 pad layout against the photograph or the instrument. The original image is the owner’s attachment, needed on another computer. |

**Panel review.** Use cool blue for the trim brackets, violet for sustain-loop flags, mint for the waveform and a bright playhead. Leave orange/yellow out of the main focus role. Check that shape alone distinguishes coincident markers. Render with real filenames at native resolution. Test a loud transient, a quiet tail, a held chord and repeated attacks. Compare recorded audio to displayed state. Reserve animation for timing, selection or audible motion.

**Decisions still open.** Where full-length sample audition runs without the bridge, how long-take streaming is buffered, and what project migration the Rhythm host supports need hardware evidence. For the proposed lane architecture, evaluate eight simultaneous kit voices before promising a final polyphony count. Decide how to encode per-step offscreen notes only after playing a dense chord on the physical grid.
