# Buddy Grid sequencer gestures

Hold **Sample** and tap an engine number to open its grid. Release both. In Note view each Rhythm column is one sixteenth, so buttons **1** and **2** show steps 1–8 and 9–16. The four synth rows are adjacent pitches. The arrows move the pitch window by four. **Patterns / View Lock** pins the current page and FM‑1 bar. Press it again to follow playback.

## Recording without the laptop

On a synth track, open **Note** and read both settings above the FM-1 roll. Choose them before playing, or while armed. An active pass locks both settings. Tap REC to end the pass before changing either.

| Control | Left | Right |
| --- | --- | --- |
| FM-1 **K3** with no step held | **Overdub** keeps existing notes. | **Replace** clears the steps covered by the pass once you play a note. |
| FM-1 **PRESETS** in the synth roll | **Fixed loop** repeats the current number of bars. | **Growing take** adds a bar on the next downbeat after reaching the end, up to 16 bars. |

Rhythm **Record + 7** selects Overdub and **Record + 8** selects Replace. These shortcuts do not start a pass. The length choice is independent and defaults to Growing take. These are session settings for each part. Track 2 Bass uses its separate dashboard and has no Note roll. The drum kit follows its native pattern lengths.

Tap REC while stopped to arm, then Play to record. Tap REC during playback to punch in or out. **Wait key** means the first key starts the pass. **Bar 1/2** means the first bar of a two-bar part. One bar is 16 sixteenths across two Rhythm pages. **Pin** identifies the editing bar. The playhead disappears when another bar is sounding. Small violet arrows mark higher and lower attacks in each column relative to the four Rhythm rows.

For a drum step, select the kit and press **Note**. Tap and release in under about 350 ms. Longer presses enter hit editing. In **Sample**, a row previews the sound. On a 16-step pattern use pages 1 and 2. Pages 3 and 4 address steps 17–32, which only accept edits within the native row's loop. Tap a page number during playback to stay on it. Tap Patterns to follow again.

This adapts the separate Overdub and Loop settings in the OXI ONE MkII v2.2.5b manual, printed pp. 83–85. Buddy keeps REC + PLAY for first-key recording and uses the eight-column page width.

## Grid shortcuts

| Gesture | Result |
| --- | --- |
| Tap two synth rows in the same column | Two separate attacks, each with its own gate. |
| Hold a note and turn Rhythm Length | Change that gate in clock ticks. Hold multiple notes to apply the same increment to each. |
| Hold an onset for about a third of a second, then tap the last column on the same row | Tie through the last step, inclusively. The second pad does not add an attack. |
| Hold a WTS hit and turn FM‑1 K3 | Lock Scan for that pitch on that step (K1 and K2 edit the held note's gate and velocity). **SEL** clears the lock. Other pitches in the chord and later hits keep their own sound. With nothing held, K3 picks Overdub or Replace on the roll, and K1/K2 scroll through the notes. |
| Hold an existing native drum hit and turn Rhythm knob 2 | Adjust that hit’s velocity. Empty steps stay empty. |
| Release the last held note | The FM‑1 shows the full bar. Holding a note shows its eight-step page, pitch and gate. Marks at the upper and lower edges indicate pitches outside the detail view. |
| Press Patterns / View Lock while holding a note | The FM‑1 pins the bar you are editing, even if playback has crossed into the next bar. Release the pad to see the whole pinned bar. Press View Lock again to follow playback. View Lock now acts when you release Patterns, so holding it can cue a section. |
| During playback, hold **Patterns** and tap pad **1** (Verse) or **2** (Fill) | Cue that section for the next bar line in the bridge launcher (every view). Tap either pad again before the bar line to cancel. Tapping the live section's pad does nothing. Releasing Patterns after tapping a pad leaves View Lock unchanged. |
| In Sample with the drum kit, hold a kit pad and turn Rhythm Start | Lock sample Start on that sound's hit nearest the playhead, earlier first, in the bridge's 16-sound kit. The bridge status reports the step when you press. With no hit, the turn edits the sound. In Note view a held drum step still adjusts velocity. |

### Cueing a section

Hold **Patterns**. Pad 1 is Verse and pad 2 is Fill. The live section is solid white. A cued section flashes green on the beat until the bar line, then turns white. This adapts the OXI ONE pending action (a queued change flashes until it lands at the quantise point) and its solid white selection. While a cue waits, the Patterns button flashes on the beat in every view, so you can release it and keep playing. Stop and Start drop a waiting cue, as the launcher does.

The module sends poly pressure on channel 16, key 120: value 1 or 2 cues that section and 0 cancels. The bridge calls the launcher's `cue()` or `cancel()` and reports **Live: Verse / Next: Fill**. When nothing has called `sections()`, the bridge builds the launcher over its assigned synth tracks at the next Start. Before that, a cue reports **Press Play to cue a section.**

**Where Fill comes from.** The first time a synth track is cued into Fill, it starts Fill from a copy of its Verse. While Fill plays, recording or editing that track changes only its Fill. The bridge saves each track's Fill beside its Verse (`fill` in the project's engine slots), so a later cue, or a cue after a restart, plays the saved Fill. Drum tracks have no Fill here.

**Limits.** The module has no input from the bridge, so the pads model the launcher: a cue lands at the next bar line the Rhythm counts. If the launcher skips a cue because a track is recording, the bridge reports it, but the pads still show Fill as live. The next tap of the Verse pad cues Verse, and the pads match again at that bar line. A cue sent in the last pulse of a bar can reach the bridge after its bar line and land one bar later.

**Owner bench.** In Buddy Grid with two assigned synth tracks, press Play. Cue Fill once and record a few notes into one track while it plays, so the two sections differ. Hold Patterns: pad 1 is white. Tap pad 2: it flashes green on the beat and the bridge shows **Next: Fill**. Release Patterns and watch the button flash, then hear the Fill start on the next downbeat while the pad turns white. Cue Verse and cancel it before the bar line by tapping pad 1 twice. Then tap Patterns alone and check View Lock still toggles.

The bright attack, dimmer gate, white held pad and slow offscreen pulse follow the conventions in [Pad lighting and animation](PAD_STYLE.md). Gates extend horizontally so the four rows stay available for pitch. A pinned FM‑1 bar hides its playhead while the transport is in another bar.

On the native WTS grid, a slow pulse on the top or bottom pad of a column means another note starts above or below the four visible pitches at that step. On an occupied edge pad the light slowly shifts toward violet. Its brightness still distinguishes an attack from a gate tail. A pad held for editing stays white.

**Owner bench for an offscreen chord.** In a spare WTS pattern, tap the top row of an empty column. Press Up once, tap the bottom row in that same column, then press Down to return. Watch the original attack for two seconds, then press Play. Check that you can distinguish the slow colour change from the passing playhead. Repeat from the bottom row using Down, then Up.

### Recording

In the laptop bridge, open **Phrase recording**. Choose **Overdub** to layer notes or **Replace** to rewrite the punched part of the selected lane. **Next take length** is a separate choice. **Fixed loop** uses the lane’s current bar count and plays new notes back on subsequent laps while Record stays on. **Growing take** lets a note performance extend the lane. A length change during a pass takes effect at the next punch-in. During playback tap and release the Rhythm’s **Record** to punch in, then tap it again to finish while the beat continues.

**Record** arms the selected lane. **Play** starts a stopped transport. Pressing Record during playback punches in immediately. **Record + Play** arms first-input recording. A note-on or a rising signal from the selected bridge audio input starts the take. The audio trigger sets the start time and inserts no note. The Rhythm host owns its physical Play button, so its transport can begin while capture waits for input.

In Overdub, existing pitches survive and new pitches can join a chord. Replace rewrites the punched interval of the armed lane. Turning Scan with no hit selected during playback changes the sound. During recording its automation snaps to a six-clock step. An automation-only pass wraps on the existing lane length. A live note take can grow while other lanes continue to loop at their own lengths.

### Software proof and bench

**Gate across the loop, owner bench.** In a spare one-bar WTS phrase, leave step 1 empty. Place a note on step 16, hold its pad and turn Length to 12 ticks. Press Play. The first pass starts with an empty step 1. On the next pass the note should ring through step 1, and the FM‑1 should show a six-tick sustain there without a fresh attack. Press Stop and start again. The first pass should once more show only the step‑16 attack.

**Retriggered gates, owner bench.** In a spare WTS phrase, put C and E on step 1 and extend both through step 8. Add a short C on step 5. On the FM‑1 roll, C should attack again on 5 and end after its short gate, while E sustains. Hold the first C to read its programmed gate. Remove the second C and the first one should reach step 8 again. The same display rule applies when the notes cross into the next bar.

**First-input downbeat, owner bench.** Use a spare one-bar WTS phrase with a short note on step 1. Stop playback, choose Overdub and press Record + Play. Play a different pitch on the FM‑1 and hold it until just before the loop repeats. Listen for the short note and your held note together on the first beat. Punch out before the next downbeat and check that the roll still shows one bar. Then stop, re-arm, and trigger from the selected line input with your hands off the keys. The existing first beat should sound once and the phrase should gain no notes.

**Replace across the loop, owner bench.** On a spare one-bar WTS phrase, put notes on steps 1, 9 and 16 and start playback with the drums. Punch in with Record in Replace mode on step 16. Let the downbeat pass, play a new note on step 2, and punch out before step 9. On the next lap you should hear the new note on 2 and the original note on 9. Steps 16 and 1 should be empty, and the drums should keep their pattern. On a fresh copy, repeat with just a Scan movement. All three notes should still play at the original loop length.

The bridge test records eight WTS bars while an independent two-bar drum phrase plays four times. It checks separate Record/Play, first-key and line-input starts, untouched drum data after Replace, quantized Scan, per-pitch locks and pinning. The native tests exercise the shipped Rhythm module and render the FM‑1 panel and audio. The locked hit changes the rendered PCM. Its sibling and its next unlocked attack match the control render.

**Bench, owner:** On a practice project, hold Sample + 2. Stack two pitches in one column. Extend one gate, then hold both and turn Length. Hold one pitch, turn FM‑1 K3, release and listen for the locked hit. Toggle Patterns while the loop crosses the page. Record eight synth bars over two drum bars. Compare a key-triggered pass with a line-triggered pass. Check the arm pulse, trigger latency and readability on the instruments.

**Current Rhythm host boundary.** The native WTS grid reads bar one from its native pattern. The bridge and FM‑1 hold the full multi-bar phrase. Assigned synths in slots 3–8 accept pad edits, gate gestures and Follow/pin, and show their notes on the FM‑1. Their Rhythm pads show held keys and the cursor. The installed module API has no live note-state input to paint bridge-owned notes back onto those pads. Full Rhythm lighting for those lanes and later recorded bars remains open.
