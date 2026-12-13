# Buddy Grid sequencer gestures

Hold **Sample** and tap an engine number to open its grid. Release both. In Note view each Rhythm column is one sixteenth, so buttons **1** and **2** show steps 1–8 and 9–16. The four synth rows are adjacent pitches. The arrows move the pitch window by four. **Patterns / View Lock** pins the current page and FM‑1 bar. Press it again to follow playback.

| Gesture | Result |
| --- | --- |
| Tap two synth rows in the same column | Two separate attacks, each with its own gate. |
| Hold a note and turn Rhythm Length | Change that gate in clock ticks. Hold multiple notes to apply the same increment to each. |
| Hold an onset for about a third of a second, then tap the last column on the same row | Tie through the last step, inclusively. The second pad does not add an attack. |
| Hold a WTS hit and turn FM‑1 K2 | Lock Scan for that pitch on that step. **SEL** clears the lock. Other pitches in the chord and later hits keep their own sound. With the pads released, K2 controls the lane as usual. |
| Hold an existing native drum hit and turn Rhythm knob 2 | Adjust that hit’s velocity. Empty steps stay empty. |
| Release the last held note | The FM‑1 shows the full bar. Holding a note shows its eight-step page, pitch and gate. Marks at the upper and lower edges indicate pitches outside the detail view. |
| Press Patterns / View Lock while holding a note | The FM‑1 pins the bar you are editing, even if playback has crossed into the next bar. Release the pad to see the whole pinned bar. Press View Lock again to follow playback. |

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

**Bench, owner:** On a practice project, hold Sample + 2. Stack two pitches in one column. Extend one gate, then hold both and turn Length. Hold one pitch, turn FM‑1 K2, release and listen for the locked hit. Toggle Patterns while the loop crosses the page. Record eight synth bars over two drum bars. Compare a key-triggered pass with a line-triggered pass. Check the arm pulse, trigger latency and readability on the instruments.

**Current Rhythm host boundary.** The native WTS grid reads bar one from its native pattern. The bridge and FM‑1 hold the full multi-bar phrase. Assigned synths in slots 3–8 accept pad edits, gate gestures and Follow/pin, and show their notes on the FM‑1. Their Rhythm pads show held keys and the cursor. The installed module API has no live note-state input to paint bridge-owned notes back onto those pads. Full Rhythm lighting for those lanes and later recorded bars remains open.
