# Buddy Play in the emulator

Open Buddy Backbeat and select Buddy Play as the FM-1 key sound. Pressure Bloom is the built-in instrument. With Novation Play installed on this Windows computer, **PRESETS** and the **Preset** list also browse 81 local programs. The panel shows the Buddy name and the original source name. The project stores a stable preset ID.

## Play Buddy Backbeat with the shipped Rhythm module

Start the local simulator with an existing simulator card containing the saved project. Use a Python environment with `unicorn==2.1.4`. The command prints a browser link.

```text
python tools/song_simulator.py --native-grid --card "<simulator card directory>"
```

1. Open the link. To reload the pack, hold the computer's Shift key and click **Projects** on the Rhythm, select **00_Buddy** on the second pad in the top row, then press **Play** to confirm.
2. Once Buddy Grid returns, press **Play** to start the drums. Press **Sample**, then numbered **1** for the entire drum kit.
3. Press numbered **8** while the beat plays. The FM-1 shows the preset saved in Buddy Play. On the owner's test project this is **Gilt**. Hold an FM-1 key to play it over the drums. Press **1** to return to the kit.

With **8** selected and the drums playing, tap **Record** on the Rhythm. Play the FM-1 keys to overdub Gilt. With a mouse, Shift-click each FM-1 key to hold it and click it again to release. Tap **Record** again to finish the pass. Press **Save** once and wait for the revision number. Click **Reload Buddy Backbeat**, then press **Play** to hear the saved parts together.

To edit that take, press **Sample**, **8**, then **Note** on the Rhythm. The FM-1 and the larger piano roll show the saved Buddy Play notes. With Record off, click any note in a chord or choose its **Chord step**. Press **Later** or **Earlier** to move the entire chord one sixteenth. On the FM-1, K1 selects the chord and K2 moves it. You can keep Play running. Press **Save**, wait for the revision number, then choose **Reload Buddy Backbeat**.

The host executes the shipped ARM Thumb image `rhythm-companion/02cbgrid.mod`. Its input handler distinguishes page selection in Note from engine selection in Sample. Its MIDI output selects the instrument and its framebuffer drives the grid and number lights. The local host supplies the pattern mailbox and clock. The browser supplies the pack picker, FM-1 display, drum voices and local preset audio. Gilt requires the local Play catalog and rendered takes. Stock Rhythm boot, card loading and hardware DSP audio remain separate parity checks.

## Performance and Edit

Buddy Backbeat uses one Drum Kit on track 1. In Sample, tap **1** for the kit or **8** for Buddy Play. Each grid row auditions a sound in the kit. With the kit selected, press **Note** to edit its playback grid: four sounds by eight steps. Tap **2** above the grid for steps 9–16; the sound stays selected. The arrows show the other four sounds. During playback the grid follows the beat. Tap **Patterns / View Lock** to pin or resume Follow; holding Patterns still cues sections. Press **Sample**, then **8** to play your saved preset while the beat continues.

On the simulated card, hold **Shift** and tap **Projects (Packs)**. Tap a populated pad, then **Play** to load the pack. The first pad is reserved for internal memory; **00_Buddy** is the second pad. Tap **Projects** alone to choose a saved project within the active pack. **Esc** closes the picker. Only saved simulator projects on the mounted test card are listed.

In the Buddy Backbeat emulator, turn **ALGO** to route the FM-1 keys through Drums, Buddy Play, WTS, Organ or Rings. Turning back to Buddy Play opens its performance screen with the selected preset.

Turn **PRESETS** by dragging vertically or focusing the encoder and pressing an arrow key. Use the list to jump directly to a sound. Buddy Backbeat prepares the current preset and its neighbors for the pitches, velocity layers and round robins in the phrase. Blunt is one detent up from Pressure Bloom. When you see **Blunt ready**, start or continue playback and turn PRESETS once: the sounding chord switches instruments and releases on its original steps. Browsing while stopped is silent unless you hold a key. The first preparation of an uncached factory sound can take time. Play stays available during preparation.

Press **EDIT** to inspect the last triggered zone and round robin. Hold a key, or Shift-click it to latch. Drag the waveform markers or turn **K1** and **K2** to change the loop. To slide it while keeping its length, turn **K3** on the emulated FM-1 or **knob 4** on the Rhythm panel. Choose a zone and take directly from the list. Enable **Lock take** to keep editing it while other notes play. Press **EDIT** again to return to performance.

**Blunt** is the Buddy name for **Blunt Force**. From the default octave, tap **OCT−** once and play the first white key. MIDI 41 selects the zone spanning 41–44 with root 44. Its two takes alternate. The first take loops from frame 285074 to 730254 at 48 kHz. The eighth macro is Brightness.

The first use of a factory take renders it through the locally installed Play VST3. Subsequent plays use a cached stereo WAV. The capture includes the original preset processing. The emulator applies Buddy’s live controls and sample loops to the capture. The sound can differ from running Play’s modulation and effects live.

**Save** stores the active program, knob settings, per-take loop edits, notes and automation on the simulated card. Reopening a factory project on another computer requires the corresponding Play installation. Personal renders stay in the ignored build directory.

To record a loop slide, start Buddy Backbeat, open **EDIT**, select the take and enable **Lock take**. With its loop on, press **Record** on the Rhythm and turn **knob 4**. Press **Record** again to finish the overdub, then **Save**. The loop keeps its width and replays each move on the nearest sixteenth of the pad phrase. The waveform and sounding voices for that take follow the movement after reload. Other takes keep their own loop settings.

## Move a sweep point

Press **LFO** or **Sweep editor** to see Cutoff, Resonance and Bloom. A take with recorded loop slides adds a blue Loop slide lane. Triangles mark note starts. The vertical line follows the phrase clock. With Record off, turn **SELECT** to choose a lane, **K1** to choose an existing point, and **K2** to preview its destination. Press **SEL** to commit. An occupied destination swaps values with the source. An empty destination moves the point. Press **Save** to keep the edit.

In the Buddy Backbeat rehearsal, the 75% Resonance point moved from step 6 to the second chord on step 9. Step 6 took the original 44% value from step 9.

## Rhythm shortcuts for Buddy Play

Press **Pattern Settings** to open or leave Motion. **Sample Rec** opens the waveform for the selected take. In either editor, **▼ / ▲** select the next or previous take. The Motion screen shows the root MIDI note and round robin for the slide lane.

| Rhythm knob in Motion | Assignment | Rhythm knob in Motion | Assignment |
| --- | --- | --- | --- |
| 1 | Choose a lane | 5 | Cutoff value |
| 2 | Select the source step | 6 | Resonance value |
| 3 | Choose the destination step | 7 | Select the take |
| 4 | Slide the loop, preserving its width | 8 | Bloom value |

With Record off, the four value knobs write a point on the selected source step. To retime a slide while playing, select **Loop slide**, set knob 2 to **11**, set knob 3 to **13**, then press **Gate**. Use **Duplicate** to copy to an empty destination or **Clear** to remove the selected point. Step 1 anchors the initial loop position. Press **Save** to keep the edit with Buddy Backbeat.

On the waveform page, **Gate** toggles the take's loop. Knobs 2 and 3 trim the loop ends and knob 4 slides it. Knobs 1 and 5–8 control the corresponding sound macros. On the performance page all eight knobs play the preset's macros.

## Local setup

The catalog reads the Play factory library under `%PROGRAMDATA%\Novation\Play`. Install the Play VST3 in the Windows common VST3 directory. The renderer needs a Python environment with `pedalboard` and `numpy`. The simulator looks for `build/play-vst-host/Scripts/python.exe` or the interpreter specified by `CB_PLAY_PYTHON`.

Run `python tools/song_simulator.py --port 64829 --card build/buddy-play-motion/card` for the existing rehearsal card. Other card directories work too. To pre-render the Blunt pair for MIDI 41, run `build/play-vst-host/Scripts/python.exe tools/play_presets.py blunt-force 4`.

## Blunt on Buddy Backbeat with the two instruments

The native rehearsal uses an Arrhythmia panel module and the Rhythm's sample engine. The FM-1 sends sample choice and pitched notes over its USB host port. Blunt is one 15.16-second mono take of the locally installed Blunt Force preset, rendered at MIDI 60, velocity 127, RR 1. Each selected native sample track supplies one voice, all sharing the same card sample. The laptop version also offers 16 zones, second takes and editable sustain loops.

1. The personal rehearsal bundle has two card additions, plus a separate FM-1 firmware candidate. Load the matching FM-1 firmware during bench setup. With the Rhythm powered off, add `Modules/08blunt.mod` and `Rhythm/00_Buddy/PCM/80_Blunt.wav` to the corresponding folders on the test card. Check that no other module claims prefix 08 and that PCM index 80 is free. If PCM index 80 is occupied, use another empty numeric prefix, retaining `_Blunt.wav`. The FM-1 discovers the slot by name. The pack needs 15.16 seconds of free sample time.
2. Load **00_Buddy → Buddy Backbeat** from the card. Connect the powered FM-1 in USB host mode (hold **ENV** for 1.2 s) to the powered Rhythm's USB data port. Hold **GLO** to open **Settings**, then check **USB Mode** for **Connected: Circuit Rhythm**. Enable MIDI Note RX and CC RX on the Rhythm. Listen at the Rhythm headphones or master output.
3. Enable Clock Tx and press **Stop** on the Rhythm for the first (cold) preset lookup. Hold **Shift**, tap **Sample Rec**, release both, then choose the pad for **08blunt.mod**. On Arrhythmia 7474, hold **HOME** and tap **FX** on the FM-1 to see the read-only **Module Map** while the Rhythm picker is open. Turn **SELECT** to inspect a pad or press **SEL** to refresh; select the module on the Rhythm itself. An uncontested 08 prefix lands on pad 8, but a duplicate can move the file. On a laptop with the Rhythm plugged in by USB, open **Module Map** from Rhythm Samples and click **Observe Rhythm** while the picker is open. It confirms the same 32-pad layout twice on build 7474; it never launches a module or opens a card file session. Disconnect the laptop bridge if its MIDI ports are in use. The physical pad comparison is still a bench check. The Rhythm's native sequencer can keep running while the module owns the pads, and the module keeps **Play** lit green while it runs.
4. Choose tracks for Blunt. For the three-note rehearsal, tap **4**, **5** and **6**. Number buttons and the matching top-row pads both work. Each selected pad lights white. Each tap adds or removes one track. The Rhythm keeps **Shift** for itself and never passes it to a module, so no gesture here needs it. On host 7474 the picker reads the loaded project's patterns, without changing them, and lights each track with no notes in its current pattern dim green; tracks with notes stay dim blue. For every free track in one tap, press **Note** while no track is chosen. On host 7474, Note waits for all eight current patterns to be read, then selects only empty ones. If none are empty it leaves all tracks unselected. A second Note press while waiting or a manual track tap cancels the automatic selection. On older hosts without pattern reads, the legacy shortcut chooses tracks 3-8 beside Buddy Backbeat's drums on 1 and 2; select tracks manually if you use other drum tracks. Only the current pattern is read, so a track whose notes are in another pattern of its chain shows as free. Choose sample tracks you can dedicate to Blunt across the chain, excluding engine-owned or other occupied lanes. In the saved rehearsal snapshot, tracks 4�6 have empty patterns and tracks 1�2 carry the beat.
5. As soon as tracks are chosen, the FM-1 opens its Buddy Play page by itself, with no **PRESETS** turn needed. The first search in a pack reads the card. On the matching build with the #874 read guard, choose tracks while stopped and wait for **Play FM-1 keys** before starting the beat. A cold lookup requested while the Rhythm is running must wait without interrupting the beat, then complete automatically after **Stop**; test this separately (bench row 1.32c). An older bench run on 2026-12-22 saw the beat stop during a search; that is not the expected behavior now. Once the list and saved knobs are cached, preset and track changes in the same project can stay warm during playback. It finds Blunt, or every Buddy-named WAV, in the active pack and prepares the selected tracks. When **Play FM-1 keys** appears, press **Play** for the beat and hold **C�E�G**. Lift E and press F while holding C and G. In poly mode the tracks use gated chromatic playback with choke off. Each released key frees one voice. Once every selected track is sounding, another key press leaves the chord ringing. A single selected track keeps its original mono behavior and playback settings.
6. To play from the Rhythm too, press **Note** once the tracks are chosen (the first press only chooses them when none were). The 32 pads become Buddy Grid's two-octave keyboard ([SYNTH_PADS.md](SYNTH_PADS.md)): two rows per octave, black keys above white, the upper octave on top, every C brightest, held keys white. The pads play two octaves below the FM-1's keys, so the pads' top C is the FM-1's lowest key, and a chord across both surfaces shares the chosen tracks, the knobs, the envelopes and Freeze. **Up** and **Down** on the Rhythm move the FM-1's octave, which moves both. Press **Note** again to choose tracks; any held pad is released first.
7. **HOME** exits the FM-1 page. **Projects** exits the Rhythm module. Changing the track group releases the chord, and the FM-1 prepares the new tracks by itself. Sample choice and poly playback settings change on the selected native tracks. Save the project only when you want to keep them.

The December 16 polyphonic build has been rehearsed in the native simulator. The previous mono download uses its original module and FM-1 build. Bench checks remain for USB enumeration, physical gate releases, and how the combined voices sound through the Rhythm mixer. [Rhythm MIDI parameter reference](https://fael-downloads-prod.focusrite.com/customer/prod/downloads/circuit_rhythm_programmer_s_reference_guide_v5_2.pdf#page=3)

To rebuild the private card additions, run `tools/stage_blunt.py <reference-00_Buddy-folder> <new-staging-directory>` with the local Play host Python. The staging tool reads the reference pack, checks sample count and time, and writes to a separate directory. Only the module and source code are distributed in Git.

## All presets as category packs

The same native path plays every Buddy Play preset. Each Play category becomes its own Rhythm pack: the synth packs hold a copy of Buddy Backbeat and one mono take per preset (two for a wide preset), and the drum kit pack holds twelve hits per kit. The renders are Novation's samples, so they stay on your computer and out of Git.

1. Copy the card's `Rhythm` folder to the laptop. With the local Play host Python, run `build/play-vst-host/Scripts/python.exe tools/stage_buddy_play.py <copy>/Rhythm/00_Buddy build/buddy-play-packs`. The tool takes free pack numbers from the copy and prints each pack's sample count and time.
2. Each synth take is middle C held for an equal share of the pack's free time, up to 20 seconds, with its release. A pack has 220 seconds of sample time. Buddy Backbeat's eight track samples come first, so a category of 21 presets gets about 9 seconds each. A sustaining preset, one whose Play program keeps a sustain loop with its amp sustain up (54 of the 71 synths, listed by `python3 tools/play_presets.py`), is staged as a loop instead: the take keeps its attack and decay, and its tail from just after the decay is trimmed to the point that best matches the loop start and crossfaded over 0.25 seconds, so it wraps without a click. Other takes, such as plucks and keys that decay, play once and stop when they end. Takes are named by their Buddy name, such as `05_Ember Bass.wav`. Kit hits are named `07_Slate 01.wav` through `Slate 12`. Kits recorded at 44.1 kHz are converted to 48 kHz.
   Wide presets and levels are handled at staging (#637, #638). The stager measures how alike each synth take's left and right sides are. A take whose sides differ (correlation under 0.6) would lose its width and some of its level if mixed to mono, so it is staged as a pair: `05_Wide Arc.wav` holds the left side and `06_Wide Arc R.wav` the right. A pair takes two slots, so when a category has wide presets every take in that pack gets a slightly shorter share. Then every synth take is scaled to one loudness, -18 dBFS RMS over its held part, unless that would push a peak past -1 dBFS. A kit gets one gain for all twelve hits, set by its loudest peak, so the hits keep their balance. Buddy Backbeat's drum samples are copied untouched. For each preset the stager prints the left/right correlation, how many dB the mono mix would lose (marked over 3 dB), whether it is mono or a pair, and the gain applied.

   Low and high C are added when the pack has room (#635). The Rhythm transposes a take for every key, so two octaves from its root the timbre shifts and the take plays four times as long or as short. When every take in a pack can still get 4 seconds with three of them per preset, the stager also captures each synth preset at C2 and C6 (MIDI 36 and 84) and names them `Name lo.wav` and `Name hi.wav` (`Name lo R.wav`, `Name hi R.wav` for a pair). A crowded pack, such as a category of 21 presets, keeps middle C only; the report says "zones at C2, C4, C6" for a pack that has them. The low and high takes share middle C's gain, so the level follows the keyboard as Play's does.

   Soft layers and round robins come next, when there is still room (#639). Play holds some presets as several velocity layers and round robins, so a soft note has its own timbre and repeated notes differ. If a pack has its low and high C takes and every take can still get 4 seconds with two more, a mono preset whose middle C has more than one velocity layer also gets `Name soft.wav` (middle C at its softest layer's velocity), and one with round robins gets `Name rr.wav` (its second round robin, captured after one hit steps Play's own counter). The soft take is brought to the common loudness, because the Rhythm already turns a soft note down by its velocity. Wide presets get no layers. The FM-1 plays the soft take for keys under velocity 64 nearest middle C and alternates middle C and the round robin on the others; the report says how many layer takes a pack has.
3. With the Rhythm powered off, copy each staged `Rhythm/NN_<Category>` folder to the card. Keep `Modules/08blunt.mod` from the Blunt bundle. Install the matching FM-1 build.
4. Load a category pack's Buddy Backbeat, and choose tracks with `08blunt.mod` as above. Choosing tracks finds every Buddy-named WAV in the loaded pack and selects the preset you last played, or the first. The first **PRESETS** turn does the same if nothing was found yet. Each further turn selects the next or previous one, wrapping at the ends, and re-sends the sample choice to every selected track. The FM-1 shows the preset's name. Changing tracks searches again by itself; after a pack change, the next turn searches. A name found twice in one pack is skipped.

The FM-1 matches names from `firmware/buddy-play-names.h`, generated from the aliases in `tools/play_presets.py`. The Blunt bundle's `80_Blunt.wav` is one of those names, so the existing rehearsal pack keeps working. Kits play their hits from the Rhythm's own drum tracks: assign them on the Rhythm.

## Knobs on the FM-1

The FM-1's Buddy Play page carries the simulator panel's controls on the emulator's LED screen: the perforated field's colored surfaces rise with the held pitches and drift while notes sound, and the eight macro lights grow with their knobs. Turn **SELECT** for the page and **K1–K4** for its four controls. Each ready preset remembers its own settings until the FM-1 reboots, and **SAVE** keeps them with the Rhythm project ([below](#saving-knobs-with-the-project)). Untouched presets use their defaults. Nothing is written to FM-1 flash. On the Filter and Envelope pages the ring row is the eight macros, with the four that K1–K4 edit lit; the other pages show their own four rings. Under the field are the last control turned with its value, the page name and number, and the held notes.

| Page | K1 | K2 | K3 | K4 |
| --- | --- | --- | --- | --- |
| 1 Filter | Cutoff | Resonance | Filter Env | Bloom |
| 2 Envelope | Attack | Decay | Sustain | Release |
| 3 Effects | Reverb | Delay | Compressor | Output |
| 4 Bend | Pitch | Mod | Stereo Pairs | Voices |
| 5 Pads | Chorus | Cassette | Spinner | Freeze |

On the pads page, and for Stereo Pairs, turn a knob right for **On** and left for **Off**. The FM-1 has no sliders: the simulator's Pitch and Mod slides are K1 and K2 on the Bend page. **Voices** steps through **Auto** (the preset's own setting from Play, shown as Auto Poly or Auto Mono), **Poly** and **Mono**; the choice is kept for each preset until the FM-1 is switched off. The Rhythm's eight knobs play the eight macros while `08blunt.mod` is open and tracks are chosen, as on the simulator's Rhythm panel: knobs 1–4 Attack, Decay, Sustain and Release, 5–8 Cutoff, Resonance, Filter Env and Bloom. Hold **Sample Rec** on the Rhythm and the knobs become the slides and four shoegaze moves: knob 1 **Pitch** slow (a two-semitone bend) and knob 2 **Mod** slow (a 1.5 Hz tremolo); knobs 3 and 4 the same fast (an octave bend, a 9 Hz tremolo); knob 5 **Wash** (Reverb send and Release together), 6 **Echo** (Delay send, with half as much Reverb), 7 **Fuzz** (Cassette and Compressor) and 8 **Swirl** (Chorus and Spinner). Hold **Mixer** on the Rhythm and knob *k* sets track *k*'s level, so the drums can sit under Buddy Play without leaving the module: on a drum track the FM-1 sends the track's Level (`CC 29`) at once, and on a Buddy Play track the knob turns **Output** instead, because the FM-1 already streams those tracks' Level. The level is the same percent trim the Buddy Mixer shows. The FM-1 can't read a track's saved Level, so it takes 100 (the Rhythm's default) and a trim only lowers a track from there; loading another project or pack puts the trims back to 100. The last Pitch or Mod knob turned sets the range or speed, which the Bend page's Pitch and Mod then keep. The FM-1 sends each value to every chosen track as the Rhythm's own track controls: Pitch `CC 21`, Distortion `CC 25`, LP Filter `CC 27`, Resonance `CC 28`, Level `CC 29`, Pan `CC 30`, Reverb send `CC 31`, Delay send `CC 32`. The drum tracks and the Rhythm's Grid FX are untouched. Each held key owns one track, so each note gets its own envelope:

- **Attack, Decay, Sustain, Release** move the track's Level after the note-on. A released key fades over Release, then gets its note-off; a new key takes a free track first and a fading one only when none is free. When Buddy Play explicitly set that track to Gated or Loop, it restores the current Output value after note-off, so a finished envelope does not leave its mixer trim near zero. It does not change unused tracks, restore between stolen voices, or send an old trim after a project/pack change. A single track whose playback mode was not set by Buddy Play is left alone (a one-shot may still be ringing). The mixer and audible tail behavior still need the physical listening check in #634. On a disposable backed-up project, set Blunt Output to 60, play and release one key, then check that its Rhythm track returns to Level 60 while untouched tracks retain their previous trims. Listen for a second attack or level jump after note-off; repeat with a stereo pair and a stolen voice. Do not treat the simulated CC trace as an audible hardware pass.
- **Filter Env** opens the LP Filter at the note-on and closes it to Cutoff over the attack and decay. **Bloom** opens the filter part way and adds light drive.
- **Compressor** raises Level and drive together. **Cassette** adds tape-style drive.
- **Pitch** moves in semitone steps, up to 2 either way; the knob doesn't spring back. **Mod** is a 5.3 Hz tremolo on Level, not vibrato.
- **Chorus** spreads the voices left and right. It starts **On** on the FM-1 (the simulator starts it off) because the simulator plays Play's stereo renders and the Rhythm plays a mono take per track. A single voice, or a mono preset, stays centred. **Spinner** swings each voice's pan at 0.7 Hz. **Freeze** keeps a released chord sounding until you play a new one on empty keys.

### Loop and voices per preset

Each preset carries two flags from its Play program, kept in `firmware/buddy-play-names.h`:

- **Loop**: the FM-1 sets the track's Playback Mode to Loop (`CC 12 = 2`) so a held note keeps sounding, and to Gated (`CC 12 = 1`) for a preset that decays. Because a looped take starts again from its loop start, the FM-1 always fades the Level in over at least 10 ms on those presets.
- **Mono**: a preset Play plays monophonically (legato on) uses only the lowest chosen track, so a new key takes over the sounding note at its own pitch. Poly presets use every chosen track, one note per track, so polyphony equals the number of chosen tracks. Every Rhythm track plays one note at a time, so this is the ceiling.

The FM-1 header shows the voices in use out of the chosen tracks, such as **3/6 VOICES**, or **MONO TRACK 3** for a mono preset.

### Wide presets on two tracks

When the loaded pack holds a preset's right side (`NN_<name> R.wav`), every chosen track is still a voice by default: the tracks take the left and right takes in turn (the 1st, 3rd and 5th chosen track the left take, panned left at `CC 30 = 24`, the others the right take at `104`), so a chord stays wide and six tracks give six voices, though each single note comes from one side. Turn **Stereo Pairs** on (Bend page, K3), or play a mono preset, and the FM-1 pairs the chosen tracks in order instead, lowest first: the first track of each pair plays the left take panned hard left (`CC 30 = 0`) and the second plays the right take hard right (`CC 30 = 127`), with choke off. Each key starts both tracks together with the same envelope and Level, so a wide preset sounds as wide as in the simulator but has half the voices: six chosen tracks give three. An odd last track rests. A mono wide preset uses the lowest pair. With a single chosen track the FM-1 plays the left take, centred. Chorus and Spinner don't move a pair's pan. The header reads **1/3 STEREO**, or **STEREO TRACK 3** for one pair. A right take without its left take is ignored.

### Recorded pitches

When the pack holds a preset's `lo` and `hi` takes, each key plays the take whose root is nearest its pitch: up to B2 the low take, from C3 to B4 middle C, from C5 the high take (C3 and C5 sit midway and go to the higher root). Before the note-on the FM-1 sends that track the take's sample (`CC 8`) if it holds another, and sends the note shifted by the take's root so it sounds at the key's pitch: G5 on the high take is sent as G3. A wide pair picks the same zone on both sides. Without zones every key plays middle C as before.

Packs staged before this change hold one-shot takes: re-run the stager and copy the packs again for the loops to work. The mono flag is read from Play's legato setting, which is a best guess for presets that only glide.

The knob values start at the simulator's defaults at power-on and are sent again after every **PRESETS** step and track change. Saving the Rhythm project keeps the values the FM-1 last sent to those tracks. The sound differs from the simulator, which applies Web Audio effects to the render; the Rhythm uses its own filter, reverb and delay.

### Saving knobs with the project

**SAVE** on the Buddy Play page keeps every preset you've turned, for the project the Rhythm has loaded, in a small file in that pack (#662). Untouched presets keep their defaults and aren't stored. The next time **PRESETS** finds that pack and project, even after both units have been powered off without the laptop, the FM-1 reads the file back and shows "Saved knobs loaded". A project without a file starts from the defaults. Turning to another project forgets unsaved changes and loads that project's own file.

- The file is a 50 ms silent WAV named `CB Knobs PP-GGGG.wav`, where `PP` is the project number from 01 and `GGGG` counts saves. It carries the knobs in its own `cbks` chunk, keyed by preset name, so a preset keeps its knobs when its sample moves to another slot. Card backups copy it with the pack.
- A project keeps at most two of these files. Each save rewrites the older one in place and names it last, after the Rhythm has acknowledged the whole file and its checksum, so a failed save or a pulled cable leaves the previous save to load. If the newest can't be read, the FM-1 reads the other one.
- Before writing, the FM-1 lists the pack again and writes only to one of that project's two files or to a slot the listing shows empty. It never deletes. "No free slot: knobs not saved" means the pack's 128 sample slots are full.
- The FM-1 knows the project from the Program Change the Rhythm sends when a project loads. Without one since connecting, SAVE says "Reload the Rhythm project to save" and nothing is written. Release all keys first: notes and knob CCs pause while the file is written or read. If you join while the Rhythm is playing, the first uncached preset list and project knob read wait for Stop; a read interrupted by Play restarts after Stop. Once presets and knobs are cached, PRESETS changes and notes remain available during playback. Stop the Rhythm before saving knobs. If the FM-1 receives clock but has not confirmed Stop, SAVE refuses or cancels the pre-write check, keeping the session knobs. Press Stop on the Rhythm, then deliberately press SAVE again.

The Rhythm's file service allows rewriting an occupied slot: [the bench check on #662](https://github.com/jason-bohan/CircuitBuddy/issues/662) wrote, rewrote and lengthened one file in an empty pack (`web/rhythm-file-replace.html`, tests in `tests/rhythm/file-replace-check.mjs`). The emulated 7474 Rhythm doesn't answer the file service (`tools/emulation_dashboard/rhythm_file_replace_probe.py`). The FM-1 side is tested on the host in `tests/firmware/test_buddy_play_knob_file.py`; bench row 1.32 in [BENCH_SESSION.md](BENCH_SESSION.md) checks it on hardware.

### Record a Buddy Play part on the hub

On the powered hub (no laptop), FM-1 **REC** on the Buddy Play page records what you play into a part the FM-1 keeps, and the Rhythm's clock plays it back through Buddy Play (#1280). It works the way REC does on the synth tracks (Tracks 2–8):

- Choose tracks in `08blunt.mod` and wait for **Play FM-1 keys**. Tap **REC**: it arms ("REC armed - press Play"), and recording starts when the Rhythm starts. **REC** + **PLAY** waits for your first key, which starts the Rhythm. The FM-1 keys and the Rhythm's pads both record, on the nearest sixteenth, with the velocity and the length you held them. Tap **REC** again, Stop, or leave the Buddy Play page (for example **HOME**) to end the pass. Leaving the page keeps the take and its last recorded gate, disarms REC, and does not stop the Rhythm or save anything. Turning **SELECT** to another Buddy Play knob page does not end REC. Deselecting the last Rhythm lane also ends or disarms the pass; the take and Undo are kept, and the Rhythm keeps playing. A nonzero lane change does not end REC: you can still tap **REC** to finish while the new lane is not ready.
- Buddy Play parts are always Overdub: each pass adds to the part. Hold **REC** to undo the last pass (at the next bar line while playing, at once when stopped). A part grows a bar at a time up to 16 bars, as the synth parts do.
- The part plays on the Rhythm's clock while the FM-1 shows the Buddy Play page with tracks chosen in `08blunt.mod`. It uses the same voices as your keys, so the preset, the envelope knobs, mono or poly and Stereo Pairs all apply, and you can play along on top. On another FM-1 page, or after Buddy Grid comes back, the part keeps its place silently and plays again once Buddy Play is open.
- **SAVE** on the Buddy Play page with a recorded part saves the parts and the knobs together, as Songs SAVE does ("Buddy parts + knobs saved"). With no part it saves the knobs alone, as before. The part goes in the project's `CB Parts` file with the synth parts (flag bit 6 in `firmware/hub-parts-file.h`), so Songs Open and the normal parts recall bring it back.
- `08blunt.mod` never brings a Tracks 2–8 slot forward, which is what starts reading a project's saved parts on the hub. So the first **REC** after a project loads reads them instead of arming ("Loading saved parts - REC again"); tap **REC** again once the read is done. That keeps a new recording from cancelling the read and a later SAVE from dropping the saved synth parts. Stop the Rhythm first: the read waits for Stop.
- Going back to an older FM-1 build: older firmware refuses a `CB Parts` file with the Buddy Play record. It then falls back to the project's other, older `CB Parts` file when there is one, so it can quietly load an earlier take of every part, without the Buddy Play part, and nothing on screen says it was older. To roll back, restore the card backup you made before upgrading rather than trusting what plays.
- Limits: the part keeps the pitch you played. If you change the FM-1 octave so far that a part note falls off Buddy Play's keyboard, it plays an octave inside it. A step holds up to four notes and a part up to six notes sounding at once. There's no roll or Note grid for this part yet.

The host tests are `tests/firmware/test_buddy_play_hub_parts.py` (record, play back, undo) and `tests/linked/test_buddy_play_hub_parts_save.py` (record on the test hub, SAVE, read it back from the card). Bench row 1.59 in [BENCH_SESSION.md](BENCH_SESSION.md) checks it on hardware.

## Compare the hardware with the simulator

`tools/buddy_compare.py` makes "as big as the simulator" something you can measure (#640). It records the same held chord, C-E-G-B around middle C for 8 seconds and then released, from both sides and reports how far apart they are. Run it on the laptop that has Play installed. Rendering needs Playwright (`pip install playwright`, then `python -m playwright install chromium`), and recording needs `pip install sounddevice`.

1. **Simulator:** `python tools/buddy_compare.py sim "Wide Arc" build/compare/wide-arc-sim.wav`. This renders the chord offline through the simulator's own Buddy Play voice (`web/pressure-bloom.js`), with the preset's own takes and controls, in headless Chromium.
2. **Hardware:** connect the Rhythm's main outputs to an audio interface. On the FM-1 open Buddy Play, choose tracks 3-8 (**Note** with no track chosen in `08blunt.mod`) and step **PRESETS** to the same preset. Run `python tools/buddy_compare.py record build/compare/wide-arc-hw.wav` (`--device` picks the interface, and `python -m sounddevice` lists them). When the countdown ends, hold C-E-G-B from middle C for 8 seconds, then let go. It records 11 seconds and finds the chord's start itself.
3. **Compare:** `python tools/buddy_compare.py compare build/compare/wide-arc-sim.wav build/compare/wide-arc-hw.wav`.

For each recording the report lists:

- the level: RMS over the held chord, from half a second in, plus the peak;
- the width: L/R correlation, and the side level under the mid;
- how long it sounds: from the start to the last 50 ms within 30 dB of the loudest;
- the spectrum: centroid and the share of each octave band from 63 Hz to 8 kHz.

It then gives the hardware's difference and marks each result **match** or **DIFFERS**. The match limits are: level within 3 dB, correlation within 0.2, length within 25 %, centroid within a third of an octave, and loud bands within 6 dB. The exit status is 0 only when everything matches. Width, length and spectrum don't depend on the interface's gain, but level does. To calibrate, record the same drum bar once from each side, compare those two with `--hold` set to the bar's length in seconds, and pass the level difference to the chord comparison as `--level-offset`. `--json` adds both analyses as JSON.

The analysis uses only the Python standard library. CI runs it on synthetic recordings, and runs the simulator render on a synthetic take in Chromium (`tests/browser/test_buddy_compare_sim.py`). Play's renders stay on your computer.

## Copy a sample to another pack

The Rhythm saves a resampled take in the loaded pack. To use it in another pack, open [rhythm-samples.html](../web/rhythm-samples.html), choose **Browse on laptop**, select the pack and WAV and press **Open waveform**. Under the waveform choose **Copy to pack**, check the WAV name and press **Copy to empty slot**. The bridge reads the whole WAV from the card and writes it to the first free slot of the chosen pack, up to 30 seconds, at 48 kHz. It then reads the file back and compares every byte. Other rates are converted to 48 kHz. Pack 00 can't be a destination. The tool doesn't check the destination's 220 seconds of sample time, so leave room. The FM-1 Resample **SAVE** route still works for takes up to about 1.5 seconds.


When a new key arrives in Buddy Play, it uses a free selected track if possible.
If all voices are busy, a fading voice gives way before the oldest held note.
Lifting the replaced key does not stop the new note. In Stereo Pairs mode, both
sides of the old voice stop before either side of the new note starts. This does
not add voices and it does not change the per-preset Mono setting.

**Voice replacement bench check:** Select two spare tracks on a poly preset,
hold C then E, and add G. E should continue and G should replace C. Lift C and
confirm G keeps sounding. With a long Release, let one note fade and play another:
the fading voice should be replaced first. Repeat for a wide preset with Stereo
Pairs on and four spare tracks. The host tests verify MIDI ordering, not clicks or
audible timing on a physical Rhythm.

## Check what the Rhythm records from Buddy Play

Use a disposable sample-only pack. In a fresh project copy, choose two empty
Rhythm tracks by tapping them individually (do not use Note to auto-pick)
and a poly preset with Stereo Pairs off. Set a clearly audible
Attack and Release before saving the baseline. Keep the BPM, pattern and
preset the same; restore that baseline before each pass:

1. Notes only: arm Rhythm Record, start transport, play C and E together and
   release together without turning any knobs. Stop and save this test copy.
2. Cutoff: repeat the notes and sweep FM-1 K1 on the Filter page. Stop and save
   a different copy. Do not move Output or Pan during either pass.
3. On the disposable copies, reopen each take and listen. A notes-only pass
   should replay two tracks. Compare both saves to the original using copied
   files on the laptop, not paths on the card:

   ```sh
   python tools/audit_buddy_play_recording.py baseline.ncs notes.ncs --tracks 5 6 --summary
   python tools/audit_buddy_play_recording.py baseline.ncs cutoff.ncs --tracks 5 6 --summary
   ```

Use your actual physical tracks in place of 5 and 6. Omit `--summary` for JSON
with exact locations. The report separates changed note steps, per-microstep
locks (Cutoff CC 27, Level CC 29, Pan CC 30), and
changes to a track's steady settings. A base Level or Pan change is not
recorded automation. A new Level or Pan lock when neither was moved is the
signal to investigate a recording-safe mode. A removed lock, or zero new notes,
is not evidence of envelope recording. If either note is missing or another track
changed unexpectedly, rerun the disposable take before interpreting the locks.
If the copies are byte-identical, check that the take was saved and copied.
Before treating zero Level or Pan locks as meaningful, record a separate test
on the same Rhythm sample tracks with deliberate native Level and Pan moves.
The comparison should find those moves as locks; if it does not, leave the
recording-safe mode decision open.

This only compares saved bytes. It does not verify playback or tell you which
control generated a lock. No firmware mode is changed by this check.

## Rhythm module reference

Arrhythmia’s FM engine uses one engine with a sound selector. Its pack selects an engine on Track 8, and its FM sound interface addresses 64 factory records. A native Buddy Play design therefore needs a way to map its 81 source IDs across banks or through a different selector, along with a supported source of sample PCM. The full factory-bank player runs in the laptop emulator. The one-preset Blunt rehearsal above uses the native sample-track path. [Arrhythmia engine contract at the audited revision](https://github.com/llcoolkm/arrhythmia/blob/9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30/docs/user/engines-dev.md#fm-shaped-sounds) · [CircuitBuddy PCM interface proposal](ARRHYTHMIA_PCM_EXTENSION.md)
