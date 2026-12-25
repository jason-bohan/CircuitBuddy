# CircuitBuddy

[Product roadmap, design references and agent handoff](ROADMAP.md) · [UI/UX & docs roadmap](docs/UI_UX_DOCS_ROADMAP.md) · [MIDI & SysEx map](docs/MIDI_MAP.md)

## Entry points

Start the static web server from the repository root for the browser pages (`python -m http.server 8741 --bind 127.0.0.1`, or `--directory web` on port `8716` for the USB bridge rig), or launch the separate Firmware Bench server for emulation.

| Job | Entry point | Local URL | What it is for |
| --- | --- | --- | --- |
| **Play** | [`web/index.html`](web/index.html) | `http://127.0.0.1:8741/web/` | **CB Web App** — play browser synths and drum kits, sequence steps, and hear Web Audio on your computer. |
| **USB Bridge** | [`web/rhythm-samples.html`](web/rhythm-samples.html) | `http://127.0.0.1:8716/rhythm-samples.html` | Connect a physical FM-1 and Circuit Rhythm over Web MIDI (Chrome/Edge) to read packs/WAVs, transfer waveforms, and bridge live controls. |
| **Extended Mixer** | [`web/mixer.html`](web/mixer.html) | `http://127.0.0.1:8716/mixer.html` | Eight-channel and master trim console; runs as a standalone demo and switches to **LIVE · READ-ONLY** when the USB Bridge is connected. |
| **Second Screen** | [`web/second-screen.html`](web/second-screen.html) | `http://127.0.0.1:8716/second-screen.html` | Browser logical display for Sample, Phrase, Kit, Song, and synth pages; can follow or pin views independently of the FM-1 panel. |
| **Test Firmware** | [`tools/emulation_dashboard/`](tools/emulation_dashboard/) | `http://127.0.0.1:8765/` | **Firmware Bench** — run FM-1 binary preflight, live FM-1 emulator, and Connection Rehearsal (fixture or live Renode 7474). See the [Firmware Bench guide](docs/EMULATION_DASHBOARD.md). |
| **Explore Designs** | [`design/playground/index.html`](design/playground/index.html) | `http://127.0.0.1:8741/design/playground/` | **Design Playground** — browse 240 × 240 FM-1 and Rhythm screen references and design demos (for design review, not evidence of wired controls). |

To rehearse Buddy Backbeat with the shipped Rhythm grid module and a simulated card, install the Unicorn dependency below, run `python tools/song_simulator.py --native-grid` and open the [song simulator](http://127.0.0.1:8734/). Its printed URL opens the kit grid.

### Connecting hardware and USB topologies

- **Separate analog audio:** USB carries **MIDI and SD file-service traffic only**. In every topology, FM-1 audio travels on a separate analog cable (`FM-1 stereo out -> Rhythm Sample In -> Rhythm Input Monitor -> phones / master outputs`).
- **Host role:** The **PC bridge** (browser as USB host) and **FM-1 USB host mode** (**hold ENV** 1.2 s) are mutually exclusive.
- **No-dock direct USB is unverified:** Direct FM-1-to-Rhythm USB without a powered hub/dock remains **unverified on physical hardware**; use a powered USB dock if direct USB stays on **Looking for Rhythm**. See [Laptop-Free setup](docs/LAPTOP_FREE.md) for wiring diagrams and [Firmware Bench guide](docs/EMULATION_DASHBOARD.md) for simulated vs. recorded vs. hardware evidence.
- **Engineering protocol:** See the [MIDI & SysEx map](docs/MIDI_MAP.md) for device ports, SysEx headers, and channel/CC assignments.

## Work from a Linux checkout

Install Git, a C compiler with AddressSanitizer and UndefinedBehaviorSanitizer, Node.js 26 and Python 3.11 or later with venv support. Clone the SDK and its board support package with the project.

```sh
git clone --recurse-submodules https://github.com/jason-bohan/CircuitBuddy.git
cd CircuitBuddy
python3 -m venv .venv
. .venv/bin/activate
python -m pip install Pillow unicorn
python tools/check_all.py
```

The suite builds the native FM-1 simulator and exercises the included Rhythm module in an ARM emulator. To rebuild that module after a source change, use the pinned Arrhythmia SDK and build instructions below. Hardware checks run on the owner's bench. Before editing, read [AGENTS.md](AGENTS.md) and the [roadmap claims](ROADMAP.md#agent-coordination).

For Rhythm module development, install Clang and LLVM 21 (including `llvm-readelf-21` and `llvm-objcopy-21`). From the repository root:

```sh
git clone https://github.com/llcoolkm/arrhythmia.git build/product4-sdk
git -C build/product4-sdk checkout --detach 9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30
C_INCLUDE_PATH="$PWD/build/product4-sdk/modules" python build/product4-sdk/tools/build_module.py rhythm-companion/grid.c rhythm-companion/02cbgrid.mod
python -m unittest discover -s tests -p test_rhythm_grid_native.py
python tools/check_grid_build.py build/product4-sdk   # the committed .mod must match; CI checks this too
```

## License

CircuitBuddy's original code is available under the [Mozilla Public License 2.0](LICENSE). Bundled components keep their own notices, including the [FM-1 SDK](platform/fm1-base/LICENSING.md), [Rhythm module notice](rhythm-companion/ARRHYTHMIA-LICENSE.txt) and [Barlow fonts](web/vendor/fonts/Barlow-OFL.txt).

## What is here

- [`docs/`](docs/) — the written material. Start with the [user manual](docs/USER_MANUAL.md), then [BENCH_SESSION](docs/BENCH_SESSION.md) (every hardware check in one sitting), [FIRST_SONG](docs/FIRST_SONG.md) (a first song, step by step), [SETUP_AND_RECOVERY](docs/SETUP_AND_RECOVERY.md) (install, back up, roll back), [EMULATION_DASHBOARD](docs/EMULATION_DASHBOARD.md) (Firmware Bench and Connection Rehearsal), [UI_UX_DOCS_ROADMAP](docs/UI_UX_DOCS_ROADMAP.md) (UI/UX and docs queue), [MIDI_MAP](docs/MIDI_MAP.md) (source-verified MIDI and SysEx map), [SECOND_SCREEN](docs/SECOND_SCREEN.md) (the iPhone app as a logical display), [WORK_SPLIT](docs/WORK_SPLIT.md) (what runs on which box), [RHYTHM_FIRMWARE_DECISION](docs/RHYTHM_FIRMWARE_DECISION.md), [RHYTHM_AUDIO_ROUTE](docs/RHYTHM_AUDIO_ROUTE.md), [DRUM_ENGINE](docs/DRUM_ENGINE.md), [CHORD_ENGINE](docs/CHORD_ENGINE.md), [FM_ENGINE](docs/FM_ENGINE.md), [ORGAN_ENGINE](docs/ORGAN_ENGINE.md), [SYNTH_PADS](docs/SYNTH_PADS.md), [RHYTHM_303](docs/RHYTHM_303.md) (Buddy Grid plays the Rhythm's 303 on track 8), [SEQUENCER_GESTURES](docs/SEQUENCER_GESTURES.md), [PAD_STYLE](docs/PAD_STYLE.md), [LAPTOP_FREE](docs/LAPTOP_FREE.md) and [ARRHYTHMIA_PCM_EXTENSION](docs/ARRHYTHMIA_PCM_EXTENSION.md).
- [`design/`](design/) — `system/` holds one visual language for every FM-1 screen ([sheet](design/system/system-sheet.png), drawn by `design/system/render_system.py`); `second-screen/` holds the phone layouts and their renderer ([sheet](design/second-screen/second-screen-sheet.png)); `review/` holds the drum editor review ([README](design/review/README.md), ten before/after frames, drawn by `design/review/render_review.py`).
- [`web/second-screen.html`](web/second-screen.html) — the browser second screen. It draws the Sample, Phrase, Kit and Song views and the Bass, WTS, Chord, FM and [Organ](docs/ORGAN_SECOND_SCREEN.md) synth pages from the same logical messages as the iPhone app, so it works on a laptop or Android today. It repaints only the layers that move and shows a knob turn ahead of waveform and phrase transfers, so feedback lands within one step while a take loads ([display feedback](docs/DISPLAY_FEEDBACK.md#controls-ahead-of-bulk-transfers-slice-8)). Open it from the lab's server (see the web rig below).

The [landscape iPhone viewer](ios/CircuitBuddyDisplay.xcodeproj/project.pbxproj) draws the Sample, Phrase, Kit and Song views and the Bass, WTS, Chord, FM and Organ synth pages full screen, matching the browser views; the iOS scene is not cached yet, so the redraw saving above is browser-only ([note](docs/DISPLAY_FEEDBACK.md#redraw-only-what-moves-slice-9)). The clock advances horizontally through the WTS piano roll. The native viewer is an Xcode development project. The installed FM-1 firmware also serves the roll to the existing FM-1 Display app. See the [pairing and performance controls](docs/USER_MANUAL.md#use-an-iphone-or-laptop-as-a-second-screen).

The performance target is a laptop-free Rhythm and FM-1 with an optional iPhone second screen. The Rhythm SD card should hold the whole playable project. The laptop is for development and diagnostics. The test build adds a Bluetooth waveform view (**GLO**) and a direct USB MIDI host switch (**hold ENV**). Full project and sample exchange still uses the browser bridge. See the [phone display setup and hardware test status](docs/USER_MANUAL.md#use-an-iphone-or-laptop-as-a-second-screen).

CircuitBuddy is a new firmware project for the M-VAVE FM-1 paired with a Novation Circuit Rhythm. Its goal is one playable instrument: synth voices and a large waveform editor on the FM-1, sampling and final audio output on the Rhythm, and a song you can reopen with both halves in sync.

**Start with the [user manual and setup guide](docs/USER_MANUAL.md).** The first FM-1 hardware-test build is in `firmware/build/circuitbuddy.fwsc`. The FM-1 runs the WTS, Bass, [Chord](docs/CHORD_ENGINE.md), [FM](docs/FM_ENGINE.md) and [Organ](docs/ORGAN_ENGINE.md) synths beside the drum kit, plus a stereo Juno-style chorus, the library screen and sample playback. Holding **LFO** for 0.6 s opens the panel [Visualizer](docs/USER_MANUAL.md#visualizer) (beat, bar, sixteenth), and turning SELECT right on FM or Chord reaches a [second knob page](docs/FM1_PANEL_CONTROLS.md#second-knob-page-fm-and-chord) (Feedback/Decay, Strum/Tone). For this build the [USB bridge](http://127.0.0.1:8716/rhythm-samples.html) reads pack names, WAV filenames and the selected sample from a stock Rhythm. Physical installation and a two-device play test are separate from the native simulator checks.

Build with the toolchain specified by fm1-base using `python tools/build_fm1.py firmware`. It applies our fixes to fm1-base ([platform/patches](platform/patches)) to a copy and builds from that; building with fm1-base's own `build.py` stops with an error, because that image could not reach the Rhythm through a powered hub. Add `--host` for the native simulator. The USB bridge is served with the same local web server as the emulator. It reads one selected sample and sends a 100-column overview and a RAM audition copy to the FM-1. The bridge checks the packet sequence, file size and PCM format. The two devices retain their separate audio paths until the analog cable connects them.

In the current hardware prototype, **1** in Rhythm Sample view opens the eight-sound kit, **2** opens WTS (Wave Table Synth), and **3–8** can be assigned Drum Kit, WTS, Resample, Bass, Sampler, Chord, FM or Organ. On a synth slot the pads become a two-octave piano keyboard, two octaves below the FM-1 keys, with Up and Down to shift its range ([SYNTH_PADS](docs/SYNTH_PADS.md)); a drum-kit slot still plays drums. An empty slot 3 highlights Resample first. Each additional slot has a separate bridge sequence.

### Track and voice model

The target project has eight engine tracks. Track 1 owns one polyphonic drum kit with 16 independently assignable sound slots. Track 2 can independently run WTS. Tracks 3–8 each carry their own assigned engine and take. The current companion implements the primary kit by triggering eight native Rhythm sample tracks. Its track allocation is a prototype detail.

Each occupied sound slot owns a Rhythm sample reference, display name and default playback region. The finger-drum layout keeps its existing size, shape and position. Each performance pad maps to any one of the 16 sound slots. A sound can be sequenced and edited without a finger-drum pad. Each recorded or sequenced hit identifies its sound slot and carries its velocity and any per-hit parameter locks. One kit pattern can contain several hits at the same step. The sound engine allocates a playback voice per hit, with its own read position and effective parameters. Simultaneous kick and snare hits and overlapping retriggers share the kit mix. All 16 sound slots share the drum track’s pattern length, transport and mixer channel. Sample view selects the pad to edit on the FM-1. The finger-drum corner opens the kit map. Remapping a finger-drum pad affects future playing. Existing hits keep their sound-slot references. Project save and load must restore the 16 sample assignments, finger-pad mapping, defaults, hits and locks together from the Rhythm SD card.

The first hardware polyphony target is eight overlapping voices shared by the 16 sound slots. To qualify the implementation, measure sample memory, sustained sample reads and worst-case audio block time on the Rhythm while WTS plays and the FM-1 changes waveform. Reopen a test copy of the project after a power cycle and compare assignments and events. Existing Buddy Grid projects require a migration that preserves the originals. The released DSP engine interface provides one custom engine on physical track 8. A prototype can map logical track 1 to that renderer. Access to the assigned pack samples and the available DSP budget for this kit still need hardware verification. [Arrhythmia engine interface](https://github.com/llcoolkm/arrhythmia/blob/main/docs/user/engines-dev.md)

The [USB second display](http://127.0.0.1:8716/device-display.html?mode=extended) can mirror the physical FM-1 or independently show the WTS phrase, Rhythm transport and finger-drum hits.

The WTS piano roll mirrors Buddy Grid over the USB bridge. Hold **Sample** and tap **2** on the Rhythm. Stack up to four pitches in one step column. Each pitch has its own gate and velocity. The FM-1 follows the current bar during a growing WTS take. Scan automation stays on the existing grid. Drum Sample view offers a movable finger kit with matching held-pad highlights on both instruments.

Cue the next section from the Rhythm (hold **Patterns**, tap pad 1 or 2 for Verse or Fill); the FM-1 shows an amber **CUE** band that turns mint **LIVE** at the bar line ([gestures](docs/SEQUENCER_GESTURES.md#cueing-a-section), [cue band](docs/SECTION_CUE_DISPLAY.md)). Holding **REC** for 0.6 s undoes that track's last take — at once when stopped, at the next bar line while playing ([undo](docs/FM1_PANEL_CONTROLS.md#undo-the-last-take)).

![CircuitBuddy waveform editor with the start marker selected](design/sample-editor.png)

In the FM-1 file browser, **PLAY** previews the highlighted WAV through the instrument and **SEL** loads it across the keyboard. **SEQ** goes back one level. **Slice** and **Resample** are optional actions on the loaded waveform. A resampled take can become the next playable sample in RAM. Press **SAVE** to name it in the bridge and write a verified WAV to an empty Rhythm SD slot. In linked drum mode the Rhythm plays the kit and the FM-1 displays its waveform and edits the track.

## First release milestone

On Rhythm host 7474, the [native companion grid](rhythm-companion/02cbgrid.mod) reads and edits the current project. The Rhythm runs the sequencer and saves the project to its own card. The [Buddy Backbeat walkthrough](docs/USER_MANUAL.md#editing-buddy-backbeat-on-the-rhythm-host-7474) covers pad entry, page selection and the native Save confirmation. To rebuild with the pinned Arrhythmia SDK, set `C_INCLUDE_PATH` to its `modules` directory and run `python <sdk>/tools/build_module.py rhythm-companion/grid.c rhythm-companion/02cbgrid.mod`.

The web rig accepts performance input from two physical MIDI devices. **Connect MIDI** routes FM-1 key pitch and velocity to WTS and Rhythm Length to Juno chorus Tone (CC 23). **Learn FM-1 Scan** binds an outgoing FM-1 controller to the wavetable. On LOOM, use knob 2 on a MIDI instrument track for this browser setup. **Pop out screen** mirrors the emulator in a small laptop window. The browser synthesizes the audio and sends it to the laptop output.

Try the [engine menu](http://127.0.0.1:8716/?menu=engines) or [effects menu](http://127.0.0.1:8716/?menu=effects) in the local web rig. Start the rig from the repository root with `python -m http.server 8716 --bind 127.0.0.1 --directory web`. WTS plays Loom’s eight-frame Shapes table across the FM-1 keyboard. Scan blends adjacent frames on held notes before the Juno chorus. [Organ](http://127.0.0.1:8716/?engine=organ) plays eight tonewheel voices through a stereo rotary cabinet. Rayon and Knit are design previews. Seven Grid FX listening models run on the virtual Rhythm's master bus. Browser saves store steps, tempo and track settings locally.

The [Visual Mixer](web/mixer.html) switches from its demo to **LIVE · READ-ONLY** when the bridge page is connected, showing the eight slot engines, the focused and selected slot and the FM-1 output trims exactly as the FM-1 reports them; unread levels stay blank and the page changes no audio ([test](tests/engines/mixer-live.mjs)).

Save a named song, restart both boxes and reopen the same sounds, sample regions and arrangement. Verify the Rhythm pack, project slot and sample identities before restoring playback. Show which device still needs saving after a disconnection. A complete one-card archive on the Rhythm microSD is the target.

The host reference in `tools/project_store.py` alternates two revisions, checks each revision's content hash and models a missing or changed Rhythm half. Recorded takes are stored by content hash under `audio/`. Each take is written and read back before the revision that names it is published. Audio is removed only when neither kept revision references it. Format-1 songs open and are upgraded on their next save. Tests supply the Rhythm identity. Reading that identity and committing both halves on real hardware remain integration work.

Before taking a song live, [`tools/backup_check.py`](tools/backup_check.py) reads a backup without writing: per project it names the newest and the newest proven-complete revision and marks each take OK, CHANGED or MISSING, with native Rhythm samples listed UNVERIFIED ([check a backup](docs/SETUP_AND_RECOVERY.md#check-a-song-backup-before-taking-it-live)). [`tools/backup_recover.py`](tools/backup_recover.py) then copies only that proven revision and its takes into a new, empty folder, hash-verified and with a manifest of what it left out ([recover a song](docs/SETUP_AND_RECOVERY.md#recover-a-checked-song-to-a-separate-folder)).

## First interaction

### Physical grid interaction design

In the physical companion's **Sample** view, numbered **1** selects the Rhythm drum kit and **2** selects WTS on the FM-1 through the USB bridge. The FM-1 keys play WTS over the running drums. Pressing **1** returns to the last drum. Tapping a kit row auditions that drum and shows its filename and waveform on the FM-1. **SEL** browses replacement samples. Each row has a coloured pad on the left and the selected drum is brighter.

The proposed **Shift + Sample** picker would extend this fixed pair to assignable instrument tracks. Show the assigned engine first and require **SEL** to change it. Save the track-to-engine assignments with the project. In the current **Note** view the numbered buttons select eight-step drum pages.

**Note** is the step editor. Kit **Sample Start** (Rhythm Start) and **LP Filter cutoff** (knob 7 with the Mixer closed) now edit the selected sound's base value; holding that sound's kit pad while turning Start, or **Hold this step's hit** in the bridge, locks one hit instead ([kit locks](docs/PARAMETER_LOCKS.md#first-slice-kit-start-and-cutoff-2026-12-13), [encoder audit](docs/PARAMETER_LOCKS.md#rhythm-encoders)). The FM-1 Kit page reads **START**, **CUTOFF** or `LOCK step N`, the next unlocked hit keeps its normal value across the loop boundary, and an eight-bar take with independent locks reopened with all 36 hits, 307,200 PCM samples and the cymbal tail intact ([rehearsal](docs/PARAMETER_LOCKS.md#eight-bar-save-and-reopen)); audible timing and level remain bench.

1. Record into an empty Rhythm slot. Wait for the green save indication to finish.
2. On the FM-1, choose the pack, sample slot and destination track. Press EDIT to fetch the take. Fetching is read-only. Display the slot and transfer status in large type. Replace the overview when the transfer completes.
3. In the editor, C selects Start, D selects End, E and F nudge left and right, and G auditions while held. The SELECT encoder also moves the selected marker. Start and End stay ordered. The screen gives the active marker a text label as well as a contrasting line. These are proposed bindings for the first play test.
4. Audition selects the slot on the destination track and plays it there. A region edit sends the track's start and length controls. Fetching alone must never change the sound of a running track. Show the destination track before the first audition or edit.

Use large text by default. Give the waveform most of the screen and keep the track, slot, active marker and its value readable. Provide a full-width overview first. For a zoomed view, recompute peaks for the selected interval from the source audio or a higher-resolution cache. Stretching the overview would hide detail at transients.

## Data path and memory

The proposed standalone link uses the FM-1 as the USB MIDI host. The independent fm1-base hardware layer exposes raw hosted MIDI packets, including SysEx. A powered hub can supply bus power. Verify enumeration, MIDI cable selection, sustained transfer throughput and compatibility with the Rhythm in this pairing.

Use Companion's pack-and-slot request as a protocol reference. Receive the sample stream, validate the requested pack and slot, decode the MIDI packing, parse the RIFF chunks, and feed signed 16-bit mono PCM from the data chunk into the overview builder. Check the declared sample length and transfer completion before displaying the result. Late bytes from a cancelled transfer must never populate a different slot. A failed refresh should mark the preview stale. Keep handling note releases and clock while fetching.

The implemented module in `src/waveform.c` consumes PCM frames incrementally. It retains at most 200 minimum/maximum pairs, 800 bytes of peak data, regardless of sample length. The device path is half that: `firmware/app.c` keeps 100 pairs in `cb_drum_peaks[200]`, 200 bytes, so the panel shows a coarser overview than the host preview and a zoomed view needs a finer peak request from the bridge. This leaves room for large fonts, MIDI buffers and future sequencing. FM-1 memory layout and additional cache RAM will be evaluated against a device build's linker map. A pack export or extra physical RAM is not a dependency of the overview algorithm.

The native 240 × 240 editor is drawn on the instrument by `firmware/app.c` (`cb_editor_screen()` and `cb_editor_plot()`), with K1/K2 for the marker pair, SEL for Trim/Loop and SAVE for the destination pad. `src/editor_view.c` is a separate host preview of the same idea: it adds a percentage readout and a `C/D/E/F/G` key line, uses a synthetic break and a desktop font, and its bindings are not on the device. The two implementations drift apart easily, so change both, or say in the manual which one you mean.

## Screen and sound

The emulator uses one 240 × 240 drawing for the FM-1, the pop-out and the enlarged view. Keep the instrument name and active value readable at panel size. Use a single subject per page, consistent contour widths and dark space between lines. Show depth through projection and occlusion. Section headers and selected menu buttons share an accent. Engines use sky blue, FM-1 inserts use violet and Rhythm Grid FX use mint. Near-white names and values sit on a dark faceplate. The waveform keeps blue trim brackets and violet sustain-loop flags, with a bright playhead; shape as well as colour separates the two pairs when they coincide. On WTS, the highlighted trace shows the interpolated cycle you hear. On the step page, the number of pulses and their height follow Repeats and Velocity.

The sound menus follow the signal path. **Engines** and **FM-1 inserts** belong to the FM-1 side. CircuitBuddy draws its front panels after our Lapsteel Tweed, Princeton and tape echo screens. Each face uses its own metal or cabinet finish, a dark background, compact engraved labels and a readable control strip. The Juno-style chorus is an original stereo Web Audio model with Loom’s three modes and tone control. Workshop rackverb is a visual candidate. **Rhythm Grid FX** follows the FM-1 audio cable and the Rhythm tracks into the master mix. Browsing an insert preview never changes the active master effect. Browser projects store the audible Grid FX selection and the chorus settings independently. Older browser projects open with the chorus bypassed. Graphic-only preview controls are temporary. Update this section, the shared display and the user manual together when a control becomes playable or its routing changes.

The trim workflow takes its reference from Hundekraft's [original OP-1 sample editor](https://hundekraft.github.io/op1-workshop/manual.html#sampedit-controls). On the square FM-1 panel, a mint waveform sits between blue trim brackets, with violet flags marking the sustain loop. A large numeric readout identifies the focused edge, and the five labels along the bottom follow the editing keys. See [Start selected](design/sample-editor.png) and [End selected](design/sample-editor-end.png).

The browser voice uses the MPL-2.0 Shapes frames from Loom. The device port still needs audio deadline measurements during sample transfers and screen redraws. Preserve the expanded-RAM option and large-text preference in the device design.

Route FM-1 stereo audio out to the two Rhythm sample inputs, enable input monitoring, and take the final mix from the Rhythm line outputs. USB handles control and sample file transfers. The live external signal passes through stereo Grid FX and the master filter. The master compressor acts on the combined mix. To use the Rhythm's per-track processing on the synth alone, record the phrase into a sample slot and play it on a Rhythm track. The stock sampler sums recorded slots to mono.

## Project storage

For the first version, save samples and Rhythm project data in a Rhythm SD pack. Save editable synth patches, FM-1 sequences and editor state on the FM-1 with a reference to the Rhythm pack and project slot. Loading a song can select the corresponding Rhythm project in the active pack. Show a pack mismatch before sending a project change. Until remote save and acknowledgement are verified, the UI should show the save state of each device separately.

The desired one-card workflow would store a versioned CircuitBuddy project file beside the Rhythm data. A read-only sample download does not establish arbitrary file writes on the stock Rhythm. A small Rhythm-side service is a candidate if no stock transport provides that operation. Its acceptance test is saving both sides, restarting the pair and recovering the exact synth patch, arrangement and sample-slot references. On interrupted saves, retain the last complete revision.

## Stock Rhythm integration

Use the published MIDI map for sample selection (CC 8) and track start and length (coarse CC 22/23 and fine CC 86/87). Measure the hardware's endpoint convention and granularity against an identifiable transient before displaying exact time values. Reconcile incoming knob changes with the display. Keep a held audition's original track and note until note-off, even if the selection changes. The initial editor adjusts playback. Destructive trimming is a distinct Rhythm save operation.

The first hardware acceptance test is a newly recorded two-hit sample with a quiet gap. Fetch its single slot, verify both transients on the FM-1, move Start into the gap and audition only the second hit. Repeat after replacing the sample in the same slot, then test with a running pattern. Measure fetch time and listen for transport or timing interruptions.

## Sequencing and optional Rhythm firmware

The [first CircuitBuddy Rhythm module](rhythm-companion/grid.c) targets the public Arrhythmia module interface. The compiled [cbuddy.mod](rhythm-companion/cbuddy.mod) has passed an ARM instruction-level input and LED test. Stock Rhythm firmware cannot load this module. On a physical Rhythm running Arrhythmia devkit 7228, CircuitBuddy was loaded and read back byte-for-byte. The host reported that the module owned the controls. See the [manual](docs/USER_MANUAL.md#earlier-rhythm-companion-host-7228).

The numbered buttons select pages of eight steps. Up selects sounds 1–4 and Down selects 5–8. In the prototype Sample auditions a row, and Note auditions it and toggles a step on a short release. A long press preserves the step. Clocked playback of these edits, the FM-1 held-step editor and SD project persistence are pending.

The proposed FM-1 sequencer owns the pattern and transport. The Rhythm caches the visible lanes and renders pad feedback locally from timestamped transport and pattern changes. Snapshot the current pattern on connection, acknowledge edits and refresh from the FM-1 on a mismatch. Give native views and the companion exclusive ownership of pad input and lighting while each is active. Keep bulk sample transfers from delaying pad events. When the link drops, release held gestures and return control to the native Rhythm interface. Rehearse rapid taps, entering and leaving Grid FX with a pad held, changing pages with the sequence playing, and reconnecting mid-song.

A separate Rhythm companion is the planned fallback for one-card saves. First establish whether stock firmware offers a usable way to store and retrieve an independent song record. If it does not, prototype a small versioned service with capability discovery, staged writes, verified commit and readback. Keep the previous committed song loadable if either side disconnects. Track native project and sample dependencies alongside the CircuitBuddy record; protecting only the new file cannot undo an overwritten Rhythm sample. A standalone archive must preserve the referenced audio or explicitly identify a dependency that is missing.

Other candidate messages include a recording-complete event with the pack and slot, device-generated waveform peaks if full-slot transfers prove disruptive, and a pad/LED control mode if stock MIDI cannot support the desired grid. The FM-1 should detect available capabilities at connection time. A musician should only need the extra install for features that use it.

## References

- [Single-slot sample transfer](https://github.com/ZuluPro/companion/blob/master/companion/rhythm.py)
- [Circuit Rhythm programmer's reference](https://fael-downloads-prod.focusrite.com/customer/prod/downloads/circuit_rhythm_programmer_s_reference_guide_v5_2.pdf)
- [Rhythm recording and trimming](https://userguides.novationmusic.com/hc/en-gb/articles/25494368059282-Recording-samples-with-the-Circuit-Rhythm-sample-rec-view)
- [FM-1 platform layer](https://github.com/charlesvestal/fm1-base)
- [Live stereo routing and mono sample slots](https://support.novationmusic.com/hc/en-gb/articles/8370508081810-Are-Circuit-Rhythm-s-audio-input-mono-or-stereo)
- [Rhythm packs and projects](https://userguides.novationmusic.com/hc/en-gb/articles/26207088302482-Managing-your-data-on-the-Circuit-Rhythm)
- [CIRCUIT-HACKS RC6.01](https://ghillermo.github.io/CIRCUIT-HACKS-RC/) — Circuit Tracks design reference for visible save/restore states, discoverable Shift shortcuts, and keeping a captured loop playing through a pack change. Not a Circuit Rhythm protocol or firmware reference.

## Run the host check

**One command for everything:** `python tools/check_all.py` runs every Node, C and Python suite and builds the native simulator. On Windows the C and Python parts run in WSL automatically. Add `--quick` to skip the simulator build. GitHub Actions runs the same command on every push and pull request to main, with a read-only token, split into twelve parts that run side by side (`--shard K/12`, balanced by `tools/check_times.json`, refreshed with `tools/update_check_times.py`; [workflow](.github/workflows/check.yml)). The individual commands follow.

Run these from the repository root. They use POSIX paths and a C compiler, and the native simulator tests need the **Linux host build** (`python platform/fm1-base/tools/build.py firmware --host`); on Windows, run them in WSL.

```sh
# C: waveform peaks and the iPhone logical decoder.
cc -std=c11 -Wall -Wextra -Werror src/waveform.c tests/firmware/waveform_test.c -o /tmp/circuitbuddy-waveform-test
cc -std=c11 -Wall -Wextra -Werror -I ios/CircuitBuddyDisplay ios/CircuitBuddyDisplay/LogicalState.c tests/firmware/logical_state_test.c -o /tmp/circuitbuddy-logical-test
/tmp/circuitbuddy-waveform-test
/tmp/circuitbuddy-logical-test

# Python: simulator, bridge, phone and save-store tests.
python3 -B -m unittest discover -s tests -p 'test_*.py' -v

# Browser modules, one suite per file. The suites that use node:test module mocks
# need the flag: browser-pages, drum-engine, kit-waveform-follow, process-phrase, track-audio.
node --experimental-test-module-mocks tests/browser/browser-pages.mjs
node --experimental-test-module-mocks tests/rhythm/drum-engine.mjs
node tests/engines/engine-slots.mjs
node tests/engines/jacquard-live.mjs
node tests/rhythm/kit-focus.mjs
node --experimental-test-module-mocks tests/rhythm/kit-waveform-follow.mjs
node tests/engines/logical-state.mjs
node --experimental-test-module-mocks tests/engines/process-phrase.mjs
node tests/engines/resample-region.mjs
node tests/second_screen/second-screen-live.mjs
node --experimental-test-module-mocks tests/engines/track-audio.mjs
```

The flag has to come before the file name, because Node treats anything after the script as its arguments. Without it, `mock.module` is missing and those five suites fail with `TypeError: mock.module is not a function`. The two Rhythm grid suites in the Python run need `unicorn` (`python3 -m pip install unicorn`).

To regenerate the screen previews on a host with a C compiler, Python, Pillow and DejaVu Sans Mono Bold:

```sh
cc -std=c11 -Wall -Wextra -Werror src/waveform.c src/editor_view.c tools/preview.c -lm -o /tmp/circuitbuddy-preview
/tmp/circuitbuddy-preview | python3 tools/render_preview.py design/sample-editor.png
/tmp/circuitbuddy-preview end | python3 tools/render_preview.py design/sample-editor-end.png
```
