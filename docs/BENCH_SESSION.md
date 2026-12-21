# One bench session: every hardware check, in one sitting

Claude Code, 12 December 2026. Almost everything left on the roadmap now waits on physical checks. They were spread over eight documents; this page orders them into one session. Each phase keeps the same wiring, safe steps come before risky ones, and anything destructive is last. Each check keeps its ID from its source document, so results land where the agents look for them.

**Time:** phases 0–2 take about 4 hours 20 minutes and unblock the most work. Phase 3 needs the Arrhythmia devkit on the Rhythm (about 1 hour). Phase 4 is destructive (20 minutes). Stop anywhere: a partial sheet is still useful.

**Hand back:** fill the results sheet at the bottom and save it as `docs/bench/2026-MM-DD.md` (create the `docs/bench/` folder first), or paste it into the chat. Write numbers, not just "OK".

## Phase 0 · Prepare (15 min)

1. **Back up** the whole Rhythm card to the laptop ([SETUP_AND_RECOVERY.md](SETUP_AND_RECOVERY.md), "Before every install"). Use a spare project: Buddy Grid, `06_PACK` project 6.
2. Record versions: `python platform/fm1-base/tools/fm1_install.py --info`, the Rhythm firmware version, and the FM-1 package SHA-256 (`Get-FileHash firmware\build\circuitbuddy.fwsc`).
3. Install the current FM-1 candidate yourself: `python platform/fm1-base/tools/fm1_install.py firmware/build/circuitbuddy.fwsc`. It reboots the FM-1 and clears its working take.
4. Wire for phase 1: both boxes on laptop USB. FM-1 stereo out → Rhythm Sample In L/R (a stereo breakout; mono to L is fine for most checks). Headphones on the Rhythm.
5. Open the bridge ([rhythm-samples.html](http://127.0.0.1:8716/rhythm-samples.html)), click **Connect FM-1 bridge**, and follow the project. Optional: open the browser second screen ([second-screen.html](http://127.0.0.1:8716/second-screen.html)) and click **Connect FM-1**. It shows the FM-1's audio load and dropouts in the corner for the whole session.

## Phase 1 · With the laptop: features (about 200 min)

| Order | Source | Checks | Minutes |
| --- | --- | --- | --- |
| 1.1 | [PANEL_BENCH.md](PANEL_BENCH.md) | All 7 rows: kit, browser, editor markers and Fine, Save destination, Bass/WTS/FX pages, phrase grid, Resample. **Plus:** is the 12 px footer readable, and the dimmed markers distinguishable, at arm's length? | 15 |
| 1.2 | [BENCH_M1.md](BENCH_M1.md) | A, B, C (trim, loop, save to a *different* pad), and D (restart and recall). **Add E4:** trim a region over 30 s; expect a refusal with a reason, nothing written and the source untouched | 25 |
| 1.3 | [ENGINE_TRACKS.md](ENGINE_TRACKS.md) | Bench steps 1–4: two Resample takes on tracks 3 and 4, WTS Scan isolation, reassigning a lane, save and restart | 10 |
| 1.4 | [SEQUENCER_GESTURES.md](SEQUENCER_GESTURES.md) | Hold Sample + 2, stack two pitches, extend gates, a per-pitch Scan lock, Follow/pin, eight synth bars over two drum bars, key vs line-input start | 15 |
| 1.5 | [RHYTHM_AUDIO_ROUTE.md](RHYTHM_AUDIO_ROUTE.md) | Steps 2–3: monitored return with Grid FX off and on, the master filter on the input, then print to a track and add distortion/LP. Keep the WAVs; run `tools/compare_audio_route.py` later | 10 |
| 1.6 | D4 · zoom fallback | Load a sample with the bridge. Once audition PCM is ready, close the bridge tab, leave USB connected and open a SysEx monitor on the FM-1 output. Trim below 15% and hold the range steady for 5 s. Expect three matching `F0 7D 43 42 5A` requests, then silence for that range. Check the audition waveform and held-key preview continue. Move a marker and count a fresh set. Reconnect the bridge afterward. | 4 |
| 1.7 | Kit header | Follow a named project. Open Kit on the iPhone in landscape and on the USB browser screen. Check **RHYTHM · KIT** on the left and the correct track followed by the project name on the right. Switch projects and check the new name. Rotate the iPhone and tap Song/Live to check the control stays clear of both labels. | 3 |
| 1.8 | [CHORD_ENGINE.md](CHORD_ENGINE.md) | Chord engine: hold a Maj7 and listen for a smooth pad, not clicks, on press and release. Turn **K1** while holding: the chord should change cleanly. Try **Slow up** strum against the drums. Hold three chords at once and watch the second screen's load and dropouts. Assign Chord to a track, record a phrase, save, restart, and check it comes back as Chord with the same settings. | 8 |
| 1.9 | [FM_ENGINE.md](FM_ENGINE.md) | FM engine: hold one note — bright attack, tail thinning to a sine over the Decay time. Sweep **K2** Depth 0 → 127 (0 a clean sine, 127 metallic). Step **K1** through all eight ratios (1, 2, 3, 4 harmonic; 3/2 hollow; 1/2 low and buzzy). Step **SEL** Feedback up to 127 and check it does not run away. Tap **ENV** to 0 and to 127 (plucked, then seconds of brightness). Hold six notes, then a seventh: the oldest gives way with no louder click, and nothing is stuck after release. Compare level with Bass and Chord on the same note. Assign FM to a track, record a phrase, save, restart, and check it comes back as FM with the same settings. | 8 |
| 1.10 | [SYNTH_PADS.md](SYNTH_PADS.md#owner-bench) | Synth pads on slots 3–8, all three steps: select a Bass track with button **3–8** and see a two-octave keyboard in the track colour with the Cs brighter and no drum colours; play the bottom-left C and the FM-1's lowest key and hear two octaves between them, then move the FM-1 octave up and see both move, and press **Up** for one more octave; press **Note**, tap three pads and see each light at once, the notes appear on the FM-1 roll and the second screen, and playback pass over them and sound. A drum kit on one of these tracks still plays drums. | 6 |
| 1.11 | [USER_MANUAL.md](USER_MANUAL.md#visualizer) | FM-1 Visualizer: with the Rhythm clock running and the FM-1 following, hold **LFO** about half a second. Beat, bar and sixteenth count from the Rhythm's Start and the header reads **CLOCK**. Press Stop: the count holds and the header reads **STOPPED**; Continue resumes it. Start it again and unplug the Rhythm's USB cable: **NO CLOCK**, and it returns with the cable. Keys, Play and audio keep working; knobs and **SELECT** do nothing. Tap **LFO**, then **HOME**: each returns to exactly the page underneath (for example Kick Trim with the same markers). **GLO** still opens Mixer over it. Expect timing only, no audio level. | 3 |
| 1.12 | [SEQUENCER_GESTURES.md](SEQUENCER_GESTURES.md#cueing-a-section), [SECTION_CUE_DISPLAY.md](SECTION_CUE_DISPLAY.md) | Cue Verse/Fill and the FM-1 band: in Buddy Grid with two assigned synth tracks, press Play. Hold **Patterns**: pad 1 is white. Tap pad 2: it flashes green on the beat, the bridge shows **Next: Fill**, and the FM-1 shows an amber **Live: Verse / Next: Fill** band over the key hints. At the bar line the first Fill is a copy of Verse, so it sounds the same; record a few FM-1 notes into one track while Fill plays, cue Verse and hear them drop out, then cue Fill again. Listen for the recorded Fill and confirm the FM-1 shows mint **LIVE · Live: Fill** for about 1.5 s. The pad turns white, but the pad alone does not prove a launch. This check does not switch native Rhythm drum Scenes. Cue Verse and cancel it by tapping pad 1 twice: the band shows **Cancelled** and the section does not change. Tap **Patterns** alone: View Lock still toggles. Press Stop with a cue waiting: the band clears. Before Play, a cue reports **Press Play to cue a section.** | 5 |
| 1.13 | [FM1_PANEL_CONTROLS.md](FM1_PANEL_CONTROLS.md#second-knob-page-fm-and-chord) | Second knob page: on FM, turn **SELECT** right — K1 reads **2/2**; turn K1 for clean → buzzy Feedback, K2 for a plucked → sustained modulator Decay. Tap **ENV** and press **SEL**: they still step Decay and Feedback. Turn SELECT left and check K1 is Ratio again (**1/2**). On Chord page 2, step K1 through the four strums against the drums and K2 Tone dark → bright. With the bridge open, each change appears there (SysEx 84 / 95) and the LCD never fully clears. | 4 |
| 1.14 | [PARAMETER_LOCKS.md](PARAMETER_LOCKS.md#rhythm-encoders), [SECTION_CUE_DISPLAY.md](SECTION_CUE_DISPLAY.md) | Kit Start and cutoff locks: with the 16-sound kit focused and the Mixer closed, nothing held, turn Rhythm **Start** (knob 2): the last sound struck takes a new sample Start and the FM-1 Kit page shows a mint readout naming it. Turn **knob 7** (LP Filter): that sound's base cutoff changes and the FM-1 reads **CUTOFF**. Hold a Rhythm kit pad while the pattern plays and turn **Start** to lock only that sound's nearest hit (earlier on a tie). Release the pad. For cutoff, select the hit with the bridge’s **Hold this step's hit**, then turn **knob 7**. Each lock should show lilac **LOCK step N** and leave adjacent hits unchanged. Release the bridge selection: the next turn edits the sound’s base cutoff again. Open the Mixer: knob 7 trims slot 7 again, not the sound. Each readout returns to the selected-sound row after 1.5 s. | 5 |
| 1.15 | [SETUP_AND_RECOVERY.md](SETUP_AND_RECOVERY.md#check-a-song-backup-before-taking-it-live) | Backup check, then recover, on the dated **copy** only — never the card. Run `python tools/backup_check.py Backups\Rhythm-<date>` for every song and again for one name: expect the name, the newest and the proven-complete revision, each take **OK** / **CHANGED** / **MISSING**, native Rhythm samples **UNVERIFIED**, and exit 0 (all OK), 2 (complete, native samples unverified) or 1 (a problem). Then run `python tools/backup_recover.py Backups\Rhythm-<date> "<song>" Recovered\<song> --dry-run`, then without it: expect the same review, a new folder holding only the proven revision's `song-N.json`, its takes and `recovery-manifest.json`, and a refusal if the destination exists, sits inside the backup, or its parent is missing. Hash the backup before and after: nothing in it may change. | 6 |
| 1.16 | [RHYTHM_303.md](RHYTHM_303.md#owner-bench) | Arrhythmia 303 on track 8, steps 1–12: select a pack whose engine is `303.dse` (loader **Save choice**, reload the pack) and hear the 303 on native track 8; open Buddy Grid, press **Sample** then **Velocity** — amber light, keyboard in slot 8's colour; play the lower and upper C — the 303 one octave apart, nothing on the FM-1; play softly then hard — the hard hit is louder and brighter (accent); hold C, press D, release C, release D — D glides from C with no new attack and stops only when lifted, while C then D with a gap gives two separate notes; turn knob 1 slowly both ways — filter opens and closes from the preset, top-row pad 1 is white with a value bar, keyboard returns after about a second, repeat for knobs 2–8 and repeat the C–D test after knob 8 (slide time); press **Up** twice — two octaves higher, FM-1 octave unchanged; press **2** then **8** — FM-1 piano again; record with the native **Rec** armed on track 8 and the transport running, then leave Buddy Grid and see whether the notes were written, and note what Buddy Grid's own **Rec** does with the 303 target; reopen Buddy Grid from native track 8 in Sample view — the 303 keyboard, and from track 1 — the drum kit; with Buddy Grid open, put native track 8 in its expanded Note view — the 303 keyboard stays; with native Rec armed and Buddy Grid's own Rec off, record C held into D, leave Buddy Grid and play — C slides into D, and holding the **Slide** tool pad lights the C step; check kit pads, FM-1 piano on slots 3–8, Patterns cue, kit Start lock and a drawn note still work. For each macro record whether the native display updates after a turn and whether a project save keeps the value. | 10 |
| 1.17 | [WORK_SPLIT.md](WORK_SPLIT.md#bench-audio-budget-on-the-device-owner) | Audio budget, steps 1–5. Before each step note `xruns` on the phone's STATUS line and record `cpu` (`plat_cpu_pct`). (1) Idle, transport stopped, nothing held: expect a few %. (2) M3 rig: hold 8 WTS keys with chorus on; 4 Bass notes on Poly 4 with Drive, Resonance and Env Mod up; 6 FM notes with depth and feedback up; three held Maj7 roots; 8 Organ notes on Full with the fast rotor. Hold 30 s: expect **at most 70 %** and no new xruns. (3) Repeat step 2 with the Rhythm clock running and the Visualizer open (hold **LFO** half a second), changing pages between FM, Engines and Organ while holding: expect `cpu` within a few points of step 2 and no new xruns. (4) Organ on all six tracks plus the standalone lane, 8 notes on each from the bridge: no dropouts, and the oldest notes fade out rather than click. (5) Eight long kit tails with step 2 running, then a ninth: read the Rhythm's DSP meter too and expect no click where the oldest tail is replaced. Report the four `cpu` figures. If step 2 or 3 reads over 70 %, or step 4 drops audio, lower `VB_BUDGET` in `firmware/voice-budget.h` in proportion: new = 2,000 × 70 ÷ the measured %. | 20 |
| 1.18 | [SECOND_SCREEN.md](SECOND_SCREEN.md#bass-and-wts-views) | Bass view on the browser and iPhone: the title is the preset name (**Custom** once a knob moves off it) with Accent and Drive meters beside it. Check the four-pole filter with its dimmed envelope peak and Env Mod and Accent reach, the normal and accented filter envelopes, and two cycles of the saw-to-square morph over the slide. The chip reads Mono or four-voice Poly; the sixteen-step lane shows the arp direction, and the iPhone lights the transport step during playback. Sweep cutoff and resonance, select Poly, try each arp direction, check both landscape orientations, and tap Song then Live to return to the selected engine. | 5 |
| 1.19 | [SEQUENCER_GESTURES.md](SEQUENCER_GESTURES.md) | `CB_ROLL` hold-note K1/K2 Gate & Vel, 3-level Zoom (`EDIT`), and `Go CR` / CR `Note` jump: open a synth phrase in `CB_ROLL`. Tap **EDIT** three times and check the title cycles `16-Step` → `Wide 2-Oct` → `CR 8x4` → `16-Step` (with the mint 8×4 window box in the wider views). In overview, press **SEL** (`Note`) to step to a note, or hold a note pad on the Rhythm: the note highlights in lilac, **K1** edits `K1 Gate` (ticks) and **K2** edits `K2 Vel` (1–127). On a WTS phrase, **K3** sets a Scan lock on the held note and **SEL** (`Clear lock`) removes it. With a note selected (no Scan lock, or after pressing **SEL** once to `Clear lock`), press **SEL** (`Go CR`): expect `CR grid -> note`, a brief Buddy Grid restart, and the Rhythm's 8×4 pad window at that step's page and pitch range with the note lit, while the FM-1 roll keeps its page, zoom and selected note. Repeat while playing: the window holds, the playhead crosses it and the beat doesn't move; **Patterns** resumes Follow. Holding a Rhythm pad first refuses with `Release the Rhythm pads before Go CR.` | 5 |
| 1.20 | [FM1_PANEL_CONTROLS.md](FM1_PANEL_CONTROLS.md) | OXI ONE shortcuts: (a) **Double-tap Back (`SEQ`)**: from a deeper page (e.g. Packs/Files/Wave/Drum), tap **SEQ** twice within ~350 ms — expect an immediate jump to Home (`CB_SYNTH`), whereas a first tap that cancels a modal/request does not count toward a double-tap. (b) **Hold-to-reset (~0.7 s)**: hold **HOME** on WTS Home (`Scan reset`, Scan → 32), **FX** on FX (`FX reset`, Chorus → 1, Tone → 70), and **SEL** on Organ (`Organ reset`). (c) **Double-tap Stop MIDI panic**: while holding notes or with a 303/kit tail sounding in Buddy Grid, double-tap Rhythm **Play/Stop** within ~400 ms — expect immediate silence (CC 123 All Notes Off); two taps > 400 ms apart must toggle transport normally without panic. | 5 |
| 1.21 | [BENCH_PACK_KIT_MIXER.md](BENCH_PACK_KIT_MIXER.md) | Extended Mixer live trim + `#line-in`: open [Extended Mixer](../web/mixer.html) with **GLO** open on the FM-1. Drag an assigned slot fader and verify live trim sync with FM-1 **K1** / Rhythm knobs 1–8, **FM-1 Out** L/R peak meters, read-only empty/Rhythm-only slots, and trim persistence across FM-1 page switches (Kick Trim → WTS → Visualizer) and **GLO** reopen. With an external source routed, check `#line-in` L/R meter, **Input trim** (`0–100%`), **Monitor** (`Monitor ON` / `Monitor OFF`), and **Dry / Wet** (`0–100%`), then disconnect the bridge and confirm `#line-in` hides cleanly. | 5 |
| 1.22 | [ROADMAP.md](../ROADMAP.md) (#502, gate 4) | Physical project sign-off: record the installed FM-1, Rhythm + Buddy Grid and bridge versions. Start on a backed-up disposable project with the PC bridge, then repeat over direct USB and the powered dock as separate runs. Each run: a fresh stopped read, the expected pattern and audio, two-face selection and FX, unplug and recover, and no stuck notes. No writes in the first pass. | 15 |
| 1.23 | [USER_MANUAL.md](USER_MANUAL.md) (FM-1 Settings) | Output Boost: FM-1 into Rhythm Sample In with monitor on, FM-1 **MASTER** fully up, a Rhythm kit pattern playing. Hold **GLO**, select **Output Boost** and press **SELECT** through +3, +6, +9 and +12 dB while holding one WTS note: each step is clearly louder, with no click on the change. Note the step at which the FM-1 sits level with the drums. At that step hold a full chord on WTS plus Bass and FM: it should thicken, not crackle. Check that the Rhythm's input does not clip before the FM-1 does. Press once more: back to **0 dB**. Power-cycle: it starts at 0 dB. | 3 |
| 1.24 | [RHYTHM_303.md](RHYTHM_303.md#other-track-8-engines) | Arrhythmia FM sound choice (0.3.3, `fm.dse` 3.0.1): select a pack whose engine is `fm.dse` and reload it. From any MIDI tool on track 8's channel, send CC 8 values 0, 16, 32, 48 and 63 and play a note after each. *Expect:* TINE PIANO, MUTED BASS, FLUTE, VIBES and HI HAT, the first sound of each of the four pages and the last sound, with the Sample view's sound pad following. Then open Buddy Grid, press **Sample** then **Velocity** and play: the selected FM sound plays, and knobs 1–8 turn its macros. Leave Buddy Grid, hold **Shift** and press **Track 8**: the FM sound page opens (it stays closed while Buddy Grid runs). | 5 |
| 1.25 | [BUDDY_PLAY.md](BUDDY_PLAY.md#knobs-on-the-fm-1) | Buddy Play knobs: with the FM-1 build from #625 and a category pack loaded, choose three tracks in `08blunt.mod` and turn **PRESETS**. Hold a chord and sweep **K1 Cutoff** and **K2 Resonance**: the filter moves on those three tracks only and the drums stay as they were. Page 2: set Attack and Release near the top; a chord should swell in and fade out after release with no clicks or audible stepping (note any zipper noise). Page 3: Reverb and Delay sends rise; Output sets the level. Page 4: Pitch steps a semitone at a time; Mod wobbles the volume. Page 5: Chorus spreads the chord left and right, Cassette adds drive, Spinner pans, Freeze holds a released chord until the next. Unplug USB while holding a chord and note whether the Rhythm stops the voices (the FM-1 can no longer send note-offs). | 10 |
| 1.26 | [BUDDY_PLAY.md](BUDDY_PLAY.md#loop-and-voices-per-preset) | Buddy Play loop and voices (#632, #633): re-stage the packs, copy them and install the matching FM-1 build. Choose three tracks in `08blunt.mod`. Step **PRESETS** to a sustaining pad preset and hold a chord for 20 seconds: it keeps sounding; note any click or seam where the loop wraps. Step to a pluck or key preset: notes decay and stop as before. Step to a mono preset (such as Gilt): a chord plays one note, and each new key takes over. Also watch the FM-1 screen while holding notes: the field animates and the text rows don't flicker. | 10 |
| 1.27 | [BUDDY_PLAY.md](BUDDY_PLAY.md#blunt-on-buddy-backbeat-with-the-two-instruments) | One keyboard (#641): install the new `08blunt.mod` and FM-1 build. Choose three tracks, press **Note** on the Rhythm: the pads show a keyboard with bright Cs. Hold a bass note on the pads and a two-note chord on the FM-1: all three sound, the pad note two octaves lower. Pad velocity follows how hard you hit. Press **Up** on the Rhythm: both the pads and the FM-1 move up an octave. Press **Note** while holding a pad: it stops and the pads go back to the track picker. | 5 |

## Phase 2 · Toward no laptop (about 45 min)

From [LAPTOP_FREE.md](LAPTOP_FREE.md), "Bench session before any code". **B1 decides whether the FM-1 can host the Rhythm at all:** if it fails, stop the phase and say so.

| Order | IDs | What | Minutes |
| --- | --- | --- | --- |
| 2.1 | B1, B11 | ENV hold for host mode; Rhythm direct, then behind a powered hub; product string on screen; power-cycle in each mode | 10 |
| 2.2 | B6, B7 | Rhythm as clock master (does it send `F8`/`FC` when internally clocked?), FM-1 follow over 5 minutes, at 40/120/240 BPM | 10 |
| 2.3 | B3, B4, B5 | Read speeds: a 4 s slot, a 30 s slot, the 169 KB project; then a range read; then the project read during playback | 10 |
| 2.4 | B2, B15 | Listen for clicks during enumeration and transfers; resampling 48 k ↔ 22.05 k while drums and WTS play (watch the second screen's load and dropouts) | 10 |
| 2.5 | B9 | Save to pad end to end, timed | 5 |

## Phase 3 · Arrhythmia devkit (about 60 min, optional today)

Needs the devkit installed on the Rhythm (your own copy of Novation 2.0.1, build 5706, bootloader 4799). **Back up the card again first.** Source: [RHYTHM_FIRMWARE_DECISION.md](RHYTHM_FIRMWARE_DECISION.md) items 1–8, with the SDK's `tools/dspmeter.py`.

| Order | IDs | What |
| --- | --- | --- |
| 3.1 | Decision 1–3 | DSP load: idle, Buddy Backbeat playing, eight overlapping kit voices with a long cymbal, then with FX |
| 3.2 | Decision 4–6 | Module RAM ceiling, module file access, pattern-write round trip |
| 3.3 | Decision 7, B8 | Pad → FM-1 note latency over 20 taps, through the host link and through the module |
| 3.4 | B12, B13 | Module 4-track write returns `MC_PW_OK` on the unit; handing pad ownership between module and native views while playing |
| 3.5 | Adapter audit, step 1 | The read-only stock baseline from [RHYTHM_FIRMWARE_DECISION.md](RHYTHM_FIRMWARE_DECISION.md#active-pack-pcm-adapter-audit): a long cymbal alone, then with a kick; idle, one hit, overlapping stock voices, then with FX; per-core DSP means and peaks. No saves, no card writes. |
| 3.6 | D1–D3 · when a pack-PCM adapter is available | Run a 16-sound step with a simultaneous finger hit against a sustained cymbal. Log accepted/rejected onsets, peak block time and overruns. Check the surviving eight voices start at block boundaries, clear silences pending hits and the next pack starts cleanly. Separately listen to eight loud hits for mix headroom (D2) and the ninth hit for a steal click (D3). Record each listening decision. |

These numbers decide two things together: whether the Rhythm needs a new firmware, and whether [DRUM_ENGINE.md](DRUM_ENGINE.md)'s eight-voice kit mixer fits on it.

## Phase 4 · Destructive, last (20 min)

Only on the spare card, after phases 1–2 are written down.

| IDs | What |
| --- | --- |
| BENCH_M1 E1, E2, E3 | Full card; pull the Rhythm's cable, then the FM-1's, during `Writing crop to SD`; pull during a held key |
| B14 | Pull the card during a record write; the last valid revision must still load |

## Results sheet

Copy, fill in, and hand back.

```text
Date:            FM-1 package SHA-256 (first 8):        Rhythm fw:          Arrhythmia/devkit:
Phase 1
  1.1 panel  (7 rows + legibility):
  1.2 M1     A__ B__ C__ D__ E4__   notes:
  1.3 engine tracks 1__ 2__ 3__ 4__:
  1.4 gestures:
  1.5 audio route: monitor/FX__  master filter on input? __  printed track__  WAVs saved? __
  1.6 zoom requests: first range ___  next range ___  audition continues ___
  1.7 Kit header: iPhone ___  browser ___  project switch ___  rotation / Song ___
  1.8 Chord: Maj7 smooth, no clicks __  K1 turn clean __  slow-up strum __  three held: load ___ % dropouts ___  recall as Chord __
  1.9 FM: bright attack / sine tail __  depth 0 ↔ 127 __  8 ratios __  feedback 127 stable __  ENV 0 / 127 __  seventh note steals quietly __  level vs Bass/Chord __  recall as FM __
  1.10 synth pads: keyboard in track colour, Cs bright __  split two octaves below FM-1, both follow the octave __  Up shift __  drawn notes light at once, appear on the roll and second screen, and sound __  drum kit still plays drums __
  1.11 Visualizer: CLOCK __  STOPPED holds, Continue resumes __  NO CLOCK __  LFO/HOME returns to the same page and values __  knobs ignored __  GLO Mixer __
  1.12 cue: pad 1 white __  Fill flashes, Next: Fill __  amber band __  Fill live at the bar line, mint LIVE 1.5 s __  cancel shows Cancelled __  Patterns alone toggles View Lock __  Stop clears band __
  1.13 knob page: SELECT right 2/2 __  FM Feedback / Decay __  ENV + SEL unchanged __  SELECT left 1/2 __  Chord four strums / Tone __  bridge shows changes __  no full clear __
  1.14 kit locks: base Start __  base cutoff, CUTOFF readout __  held-hit Start lock __  bridge-selected cutoff lock, LOCK step N __  adjacent hit unchanged __  Mixer knob 7 trims slot 7 __
  1.15 backup: check exit ___  takes OK / CHANGED / MISSING ___  recover dry-run __  recovered folder loads __  manifest __  refusals __  backup unchanged __
  1.16 303: pack 303.dse, track 8 sounds __  Velocity amber, slot 8 colour __  Cs one octave apart, FM-1 silent __  hard hit accent __  C-D overlap glides __  gap gives two notes __  knobs 1-8 move macros, pads show knob + value, keyboard returns __  Up twice octave, FM-1 unchanged __  2 then 8 returns to FM-1 __  native Rec wrote notes? __  Buddy Grid Rec with 303: ___  native follow from track 8 / track 1 __  expanded Note view keeps 303 __  recorded C-D slides, Slide pad lights C __  existing features unchanged __  per macro: native display updates ___  project save keeps value ___
  1.17 audio budget: idle ___ %  M3 rig peak ___ % (new xruns __)  Visualizer redraw peak ___ % (new xruns __)  Organ all lanes peak ___ % (oldest faded, no click __)  kit ninth tail click __  Rhythm DSP meter ___ %
  1.18 Bass view: preset name / Custom __  Accent + Drive meters __  filter, envelope peak, reach bars __  normal / accented envelopes __  saw-square morph + slide __  Mono/Poly chip __  arp lane + transport step __  landscape __  Song / Live __
  1.19 CB_ROLL: EDIT 3-level zoom (16-Step / Wide 2-Oct / CR 8x4) __  hold-note K1 Gate (ticks) __  K2 Vel (1-127) __  SEL Note / Go CR (`CR grid -> note`) __
  1.20 OXI shortcuts: double-tap SEQ Back -> Home __  cancelling modal does not jump __  hold HOME (Scan 32) / FX (1, 70) / SEL Organ reset __  double-tap Stop MIDI panic (< 400 ms) __  slow Stop taps no panic __
  1.21 Extended Mixer: live slot trim sync __  FM-1 Out L/R meters __  survives page switch + GLO reopen __  #line-in meter / trim / Monitor / Dry-Wet __  disconnect hides #line-in __
  1.22 Project sign-off: versions recorded __  PC bridge __  direct USB __  powered dock __  fresh read / pattern + audio / two-face FX / unplug recover / no stuck notes __
  1.23 Output Boost: louder each step, no click __  level with drums at ____ dB  dense chord saturates cleanly __  Rhythm input not clipping __  wraps to 0 dB __  0 dB after power-up __
  1.24 FM sounds: CC 8 0/16/32/48/63 = TINE PIANO / MUTED BASS / FLUTE / VIBES / HI HAT __  pad follows __  Velocity keyboard plays it __  sound page only outside Buddy Grid __
Phase 2
  B1 enumerates? __ product string: ______  hub needed? __     B11 __
  B6 Rhythm sends F8/FC? __      B7 drift after 5 min: ____ ms
  B3 4 s slot ____ s   30 s slot ____ s   project ____ s      B4 range read? __   B5 __
  B2 clicks? __                  B15 load ___ %  dropouts ___
  B9 save to pad ____ s
Phase 3
  DSP idle ___ %  playing ___ %  8 voices ___ %  with FX ___ %
  module RAM ____ B   file access? __   PW round trip ____ ms
  latency median ____ ms  worst ____ ms        B12 __   B13 __
  3.6 adapter build ___ accepted/rejected ___ peak block ___ overruns ___ clear/pack switch ___
      D2 eight-hit headroom ___  D3 ninth-hit click ___
Phase 4
  E1__ E2__ E3__   B14__
Second screen load/dropouts seen during the session: max ___ %, ___ dropouts
```

## What each result unblocks

| Result | Unblocks |
| --- | --- |
| Phase 1 all pass | Products 1, 2 and 4 and the panel system marked done on hardware |
| 1.5 | Choosing the default route for fattening FM-1 synths |
| B1 pass | Product 6 stage S1 (FM-1 hosts the Rhythm); B1 fail sends Product 6 back to the firmware decision |
| B3/B4 | Whether the editor fetches whole slots or ranges, and the zoom peak request |
| B6/B7 | Removing the laptop's clock (Product 6 S2) |
| Phase 3 | The Rhythm firmware decision, and whether the 16-sound kit runs on the module host |
| B14, E2 | Product 5's one-card save marked done |
