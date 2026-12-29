# CircuitBuddy user manual

New to the pair? Start with [your first song](FIRST_SONG.md) to hear the kick and snare, open a waveform, then play a synth over the loop.

### Select an instrument or open its grid

On the Rhythm, tap **Sample**, release it, then tap **1** for the drum kit or **2** for WTS. Tap an empty number **3–8** to open the FM-1 engine picker (except a Track 8 reserved by a loaded Rhythm engine). Turn **SELECT** to an engine and press **SEL**. The development rack offers Drum Kit, WTS, Resample, Bass, Chord, FM and Organ. The list on your FM-1 reflects its installed build. You can also hold the number: after about a third of a second the picker opens, **Up** and **Down** step it, and releasing the number picks the engine shown.

Without the laptop, with the FM-1 hosting the Rhythm on a powered hub or a direct cable, the same taps and holds work for numbers **3–8**. The FM-1 offers Drum Kit (one step below WTS), WTS, Resample, Bass, Chord, FM and Organ, and the slot keyboard on the Rhythm's pads plays the chosen engine live. On the hub, Drum Kit plays the Rhythm's own eight drum tracks from the slot keyboard and the Note grid, and the FM-1 shows the pack's kit page. Hold **2** to switch Track 2 between WTS and Bass on the FM-1 (SEL picks). On the hub, select Bass, keep the Rhythm in Sample keyboard view, tap **REC** on the FM-1 and play either keyboard after Start (or hold REC + PLAY for input-trigger recording). Tap REC or Stop to finish, hold REC to undo. WTS and Bass keep separate takes; switching does not overwrite either. The Rhythm’s native Track 2 REC and Note grid are still for WTS, not the Bass phrase. Stop and press FM-1 SAVE to keep both takes in the project. Back up the card before downgrading: older firmware cannot read a CB Parts generation with the new Bass record. A kit layout you saved in Buddy Grid comes back after the Rhythm restarts; press SAVE on the FM-1's Finger Drums page to keep it on the card with the project. On the FM-1's kit page, K1 picks Overdub or Replace for drum recording, as with the laptop. FM-1 **PLAY** starts the Rhythm with the FM-1's clock, at the last tempo the FM-1 saw it play (120 BPM if it never has), and a second press stops it. If you started the Rhythm with its own Play, stop it there; the FM-1 says **Stop on the Rhythm**. Stop the Rhythm before SAVE on an FM-1 engine page; SAVE keeps the rack (each slot's engine and patch) with the project, and it comes back when a Tracks 2–8 slot first comes to the front after the project loads. Automatic recall waits for Stop if playback or fresh unconfirmed clock is present; Stop retries without another Follow. If you draw or record a new part while waiting, the FM-1 keeps that edit instead of replacing it with the deferred saved part. A Buddy kit (16 sounds played by the FM-1, with per-hit locks) still needs the laptop bridge.

**Hosted Formant on the hub.** If the loaded Rhythm pack publishes the stock Formant engine on physical Track 8, tap **Sample → 8**. Once its ownership and project are confirmed, the FM-1 opens Formant instead of the normal engine picker. Play either keyboard, turn the FM-1 or Rhythm knobs, and tap **Note** to edit the Track 8 part; **Sample** returns to Formant. Open **ARP** on the FM-1 (or **Mixer + Note** on the Rhythm) to choose Off, Up, Down or Up/down. Stop before Buddy SAVE to preserve the ARP order with the project; save native Rhythm settings separately. This is one Rhythm-hosted engine on Track 8, not independent Formant instances on slots 3–7. The bridge still handles other logical-slot assignments; if Track 8 belongs to another engine or ownership is unverified, the hub refuses to replace it. A confirmed sample-only pack permits ordinary FM-1 assignment to Track 8. These routes have compiled no-bridge test coverage; [owner bench rows 1.37 and 1.52](BENCH_SESSION.md) still need physical confirmation.

To change an occupied slot, release any pads, turn Record off and hold its **number** in Sample view. Turn **Start** or tap **▲/▼** until the FM-1 highlights the engine you want. Release the number to apply it. The slot keeps its notes and gates. To open the grid directly, hold **Sample** and tap the number instead.

Read the FM-1 panel from top to bottom. The header identifies the page or slot. The central picture shows what you are editing. The two rings below it name the current jobs of **K1** and **K2**. The footer names actions for the physical keys on that page.

On the local Resample screen, **REC** captures the FM-1's internal mix before chorus; press **REC** again to stop. **PLAY** auditions that local take at its original pitch. The FM-1 keys play it at different pitches. Each assigned Resample slot has its own take in the shared audio memory. On a hub-assigned Resample slot, tap **ENV** to start/stop audio capture; **REC** arms the note sequence instead. Use either keyboard to record after Start, **Note** to open the roll and **Sample** to return to the audio page. **PLAY** on an assigned hub slot is transport, not the local-take preview. [Engine tracks and take capacity](ENGINE_TRACKS.md)

Before replacing a take or powering off, stop and save it. With the bridge, press **SAVE** for the bridge SD save dialog. On the powered hub, press **SAVE** on the audio page, check the destination (turn SELECT if needed), then press **SAVE** again and wait for **Take saved to Rhythm**. An unchanged verified assigned take defaults to checking its saved slot without writing another copy; the successful check says **Saved take verified**. For a new assigned capture, use a new slot where available; on a full pack a replacement requires a deliberate selection. After a verified assigned WAV save, open its Note roll and press **SAVE** to store the part and exact WAV reference. Save native Rhythm edits separately. [Standalone save and recovery](BENCH_ONE_CARD_SAVE.md#standalone-rhythm-save-powered-dock)

**If a resample save is interrupted:**

- **“Take or connection changed.”** Reconnect both instruments and press **SAVE** again on the FM-1 to make a fresh offer. Check the destination pack and, if assigning to a track, the intended project and pad before confirming.
- **WAV verified, pad not assigned.** The audio file is on the card. Follow the intended Rhythm project, assign the saved filename to the pad, and save the Rhythm project to keep that assignment. You don't need to export the take again.
- **Save could not be verified, or you missed the result.** Inspect the destination pack and the reported slot or filename before retrying. A missing confirmation doesn't mean the card is unchanged. Don't pull the card or disconnect a device during a write.

To extract part of a Rhythm sample, press **EDIT** from Resample, choose a pack and WAV, then turn **K1** for In and **K2** for Out. Press **SEL** to copy that region into the working take. At 22,050 Hz a take holds about 1.48 seconds of mono audio. If the region is too long, move the markers closer and press **SEL** again. With the bridge, the laptop reads the source WAV and sends the selected audio. On the hub, stop playback first; the FM-1 reads the selected WAV directly and verifies it before replacing the working take. If the read fails or the region will not fit, the previous take stays intact. The original WAV stays on the card in either route. Copy Region is not a direct SD crop-to-pad write.


### Edit a drum or play Bass

**Edit a drum.** With the bridge following your project, tap **Sample**, then **1**. Tap a drum row outside the finger-pad corner and look for its filename on the FM-1. Hold an FM-1 key to audition the edit. On **Trim**, K1 and K2 move the blue In and Out brackets. Press **SEL** for **Loop**, where they move the violet sustain markers. Hold **PLAY** as you turn either knob for **Fine** adjustment. Release the key to stop listening. **EDIT** opens the replacement file browser.

When the trim region spans less than 15% of the file, **ZOOM** appears. The white segment below the plot locates the enlarged region within the full sample. You can edit as soon as the audition waveform appears. The bridge then reads finer detail from the original file. [Short-hit example](PANEL_BENCH.md#short-hit-zoom)

**Save to a pad.** Choose Trim to save the whole trimmed region, or Loop to save only the sustain region. Press SAVE, turn SELECT to the destination pad number, then press SEL. SEQ cancels the destination choice. The bridge builds a 48 kHz WAV from the original SD file, verifies the saved copy, and assigns it to the pad. Save the Rhythm project to retain its active pad assignment. Long files use a lower-rate audition copy on the FM-1. Crops are limited to the Rhythm writer’s 30 seconds. The new crop’s playback and cold-reload behavior still need a physical test.

**Play Bass.** Assign Bass to a free slot from 3–8. Bass is a 303-style acid bass: a note at velocity 100 or more is accented (louder and brighter), and in Mono a note played while the previous one is still held slides to it. K1 controls cutoff and K2 controls resonance; turn SELECT for four more knob pages: Env Mod and Decay, Accent and Drive, Wave and Slide, and 16 presets ([Bass engine](BASS_ENGINE.md)). Bass opens in Mono. Press SEL to select Poly for up to four notes in that slot. ARP cycles Off, Up, Down and Up/down in sixteenths. Hold a chord to arpeggiate even in Mono. The bridge forwards the Rhythm clock; without clock, the FM-1 keeps the last tempo (120 BPM initially). Additional Bass slots share eight bass voices. Bass patch settings travel with the extra-slot bridge draft and full phrase archive.

**The FM and Chord second knob page.** FM opens with K1 on Ratio and K2 on Depth. Turn **SELECT** to the right and the same two knobs edit **Feedback** and **Decay** instead; the K1 ring reads **2/2** so you can see which page you are on. Turn **SELECT** left to return to Ratio and Depth, where the page always starts. Chord works the same way: page 1 is Quality and Voicing, page 2 is **Strum** and **Tone**. The **SEL** press and the **ENV** tap keep their old jobs on both pages. [Second knob page](FM1_PANEL_CONTROLS.md#second-knob-page-fm-and-chord)

**When too many voices play at once.** Bass, FM and Chord have fixed voice counts: eight, six and twelve. The Organ and the WTS lanes share the FM-1's audio budget. If you hold more notes than it can render, the oldest held Organ or WTS notes fade out early through their own release instead of being cut off, so the FM-1 keeps playing without clicks or glitches. Press a faded note again to sound it. [Audio budget](WORK_SPLIT.md#audio-budget-m3-software)

**FM-1 panel lights.** The button for the screen you're on lights bright: **HOME**, **SEQ** (roll or kit), **EDIT** (Packs, Files and the wave editors), **FX** or **LFO** (Visualizer). **GLO** lights while the mixer or wireless display is on, and **ARP** while the arp is on. **PLAY** lights green only while the Rhythm confirms playback and stays dark when stopped. **REC** lights bright while recording and at a medium level while armed. Every other button, including **SEL**, **ENV**, **SAVE** and **OCT**, glows dim so the panel never goes dark. A key lights while you hold it and while a note on it is playing, including notes the Rhythm sequences for any Buddy track.

### Per-engine controls and unavailable knobs

Each engine maps **K1**, **K2**, **SELECT** and **SEL** to the parameters it actually supports. Controls that are not wired on a given engine are marked **Unavailable** (or **Target** where planned) rather than silently substituted.

- **Local FM-1 ARP vs hosted Rhythm ARP:** The FM-1's **ARP** button runs a local sixteenth-note arpeggiator (**Off**, **Up**, **Down**, **Up/down**) per synth slot. Hosted Rhythm ARP options (such as Random or custom lengths) are **not** available on the local FM-1 path.
- **Track FX vs FM-1 inserts vs Rhythm Grid FX:** **Track FX** shapes an individual Rhythm drum sound (Distortion, High-pass, Low-pass). **FM-1 inserts** (Juno Chorus via **FX**) process the FM-1 synth bus before it enters the Rhythm. **Rhythm Grid FX** (**Shift + Mixer** on Rhythm) processes the combined stereo mix.

| Engine | K1 / K2 (and knob pages via SELECT) | SEL press | PRESETS / ALGO | ARP | FX |
| --- | --- | --- | --- | --- | --- |
| **Drum Kit** (Track 1) | Trim: In / Out. Loop: Loop In / Loop Out. Hold **PLAY** for Fine. Kit page: Rhythm Start / Length (or Sound Start / Cutoff). K3/K4 unavailable on hardware. | Switch Trim ↔ Loop; confirm destination pad on **SAVE**. | **Unavailable** (use **Sample** + held number **1–8** to switch slots). | **Unavailable** | **Track FX** (per-drum Distortion, HP, LP) + **Rhythm Grid FX** on mix. |
| **WTS** | K1 **Unavailable** on Home (Overdub/Replace in roll); K2 **Scan**. K3/K4 unavailable on hardware. | Confirm slot / view actions. | **PRESETS** unavailable on hardware; **ALGO** slot switching is a **target** (not yet wired). | **Local FM-1 ARP** (Off, Up, Down, Up/down). No hosted Random/lengths. | **FM-1 insert** (Juno Chorus: Mode, Tone) + **Rhythm Grid FX**. |
| **Resample** | **EDIT** crop: K1 In, K2 Out. Main Resample page: K1/K2 **Unavailable** (local **REC/PLAY/SAVE**; assigned hub **ENV** capture, **REC** sequence, **PLAY** transport, **SAVE** WAV). | Load highlighted WAV / copy region into take. | **Unavailable** | **Unavailable** | Captures pre-chorus; **FM-1 insert** applies on playback. |
| **Bass** (303-class) | 5 pages via **SELECT turn**: **1/5** Cutoff / Resonance; **2/5** Env Mod / Decay; **3/5** Accent / Drive; **4/5** Wave / Slide; **5/5** Preset / Env Mod. (Roll: Cutoff / Resonance.) | Toggle **Mono** / **Poly 4**. | 16 presets on page **5/5** (**K1**). **PRESETS** / **ALGO** encoders are **targets** where not wired. | **Local FM-1 ARP** (Off, Up, Down, Up/down). No hosted Random/lengths. | **FM-1 insert** (Juno Chorus) + **Rhythm Grid FX**. |
| **Chord** | 2 pages via **SELECT turn**: **1/2** Quality / Voicing; **2/2** Strum / Tone. | Step **Strum** (Off → Slow down). | **PRESETS** / **ALGO** unavailable (**target**). | **Local FM-1 ARP** (Off, Up, Down, Up/down). | **FM-1 insert** (Juno Chorus) + **Rhythm Grid FX**. |
| **FM** (6-voice) | 2 pages via **SELECT turn**: **1/2** Ratio / Depth; **2/2** Feedback / Decay. | Step **Feedback** (**ENV** tap steps Decay). | **PRESETS** / **ALGO** unavailable (**target**). | **Local FM-1 ARP** (Off, Up, Down, Up/down). | **FM-1 insert** (Juno Chorus) + **Rhythm Grid FX**. |
| **Organ** | K1 **Stops** (registration), K2 **Rotor** (cabinet speed). K3/K4 unavailable on hardware. | Standard slot/view confirmation. | Registration via **K1 Stops**; **PRESETS** / **ALGO** encoders are **targets**. | **Local FM-1 ARP** (Off, Up, Down, Up/down). | Built-in **Rotor** (K2) + **FM-1 insert** (Juno Chorus) + **Rhythm Grid FX**. |
| **Formant** (Rhythm Track 8) | 4 pages via **SELECT turn**: **1/4** Vowel / Shift; **2/4** Attack / Decay; **3/4** Sustain / Release; **4/4** Bandwidth / Breath. Unobserved macros show `--` until moved on Rhythm. | Step 16 presets (Choir Ah → Giant). | 16 presets via **SEL**; **PRESETS** / **ALGO** encoders **unavailable**. | **Hosted** Track 8 ARP on the hub or via bridge. | **Rhythm Track 8 / Grid FX** (runs on Rhythm, not FM-1 inserts). |
| **Arrhythmia 303** (Rhythm Track 8) | FM-1 K1/K2 **Unavailable** (use Rhythm knobs **1–8** for Cutoff, Resonance, Env Mod, Decay, Accent, Wave, Drive, Slide). | FM-1 **SEL** **Unavailable** (use **Velocity** on Rhythm). | **Unavailable** | **Hosted Rhythm** Track 8 only. | **Rhythm Track 8 / Grid FX** only. |

## Use an iPhone or laptop as a second screen

The FM-1 keeps the complete sample editor on its own panel. You can select and trim the same sample with the phone connected, disconnected, or switched off.

1. Hold **GLO** for about 0.7 seconds to open **FM-1 Settings**. Select **Wireless Display** and press **SELECT** to turn it on. It starts off after power-up. Tap **HOME** to return.
2. Open **FM-1 Display** on the iPhone. Tap the **radio-waves icon**, select **FM-1** followed by the four digits or letters for your instrument, wait for **Connected**, then tap **Done**. The app requests the picture automatically. [iPhone app guide](https://github.com/davidzion1/FM1-Mirror/blob/main/GUIDE.md)
3. Select a Rhythm drum using the linked kit. The phone shows its filename, waveform and trim markers. Hold **Sample** and tap **2** on the Rhythm to open the WTS piano roll. Steps run left to right, pitches rise vertically, and wider notes have longer gates. Turn the phone sideways and tap the picture once in FM-1 Display to hide its controls.
4. To turn the wireless display off, return to **FM-1 Settings**, select **Wireless Display**, and press **SELECT** again. You can keep editing on the FM-1. Reconnecting the viewer requests the current picture.

The phone receives display data over Bluetooth MIDI. Audio goes from the FM-1 into the Rhythm and out through the Rhythm master. The phone draws from the sample overview already on the FM-1. Fetching a new Rhythm waveform by filename and saving or loading the bridge-managed parts of a project still require the development bridge.

### Visualizer

Hold **LFO** on the FM-1 for about half a second to show the Visualizer: the current beat, bar and sixteenth from the incoming MIDI clock. It counts from the Rhythm's Start, holds its place on Stop, and continues on Continue. The header reads **CLOCK** while the clock runs, **STOPPED** after Stop, and **NO CLOCK** if a started clock goes quiet. The keys, transport and audio keep playing. The knobs and **SELECT** do nothing while it is shown, so the page underneath keeps its values. Tap **LFO** or **HOME** to return to exactly that page, for example Kick Trim with the same markers. **GLO** still opens Mixer over it. The Visualizer shows timing only, not audio level. [Reference screen](../design/system/screens/16-visualizer@2x.png)

### Buddy master mixer

Tap **GLO** on the FM-1 or **Mixer** in Buddy Grid on the Rhythm. The FM-1 shortcut also opens Mixer before a project is linked. The FM-1 shows the eight project slots. Tap either button again to return. Keys, sequenced notes and transport keep playing while the mixer is open.

Hold **Mixer** on the Rhythm and tap a numbered button to cycle that slot through the eight Buddy colours. The top pad row shows all eight choices while you hold **Mixer**. The matching FM-1 mixer strip and the slot’s Rhythm synth keyboard update together. Each drum sound keeps its own pad colour. Buddy Grid keeps slot colours until the module restarts and sends them again when the bridge reconnects.

With Buddy Mixer open, release **Mixer** and tap a numbered Rhythm button to open that slot’s engine dashboard on the FM-1. For example, if slot 4 holds Bass, tap **4** and play Bass with the FM-1 keys. Turn **knob 4** to adjust the slot’s level while keeping Mixer open. Tap **GLO** or **Mixer** to return to the mixer.

Turn **SELECT** to choose a slot. **K1** sets the level of the selected slot when its fader is available, and **K2** trims the entire FM-1 output feeding the Rhythm. While the mixer is open, turn Rhythm macro 1–8 to trim the matching slot. Plain knob turns keep the playing instrument selected. Empty slots have no fader. A single native kit keeps its saved track balance; when Formant owns native track 8 its fader controls that voice separately. Multiple kits sharing native tracks use the Rhythm mixer. The percentages are fader settings. The L/R peak meters beside the title show the FM-1’s stereo output after K2 and the FM-1 master level. The first segment lights at −48 dBFS and the red segment at −1 dBFS. The Rhythm’s **Master Volume** knob controls the combined stereo output. The FM-1 meters cover the synth return. Rhythm-generated drums and Formant join it downstream. Slot trims start at 100% when another project is loaded; these are session controls. Hold **GLO** for **FM-1 Settings**. Turn **SELECT** to choose **Wireless Display**, **USB Mode** or **Output Boost** and press it to change that setting. Tap **HOME** to return to your previous screen. Changing USB mode reconnects USB MIDI. **Output Boost** raises the whole FM-1 output by 0, +3, +6, +9 or +12 dB; each press moves one step and the fifth returns to 0 dB. Use it when the FM-1 sounds quiet next to the Rhythm's drums: a single synth voice sits roughly 15–25 dB below full scale so that full chords have room. A soft clip after the boost bends peaks above −3 dBFS toward full scale instead of hard-clipping, so a dense, boosted mix saturates gently. Output Boost starts at 0 dB after power-up, like the other FM-1 settings. The L/R meters include it.

**CircuitBuddy Display for iPhone.** For the dedicated landscape view, turn on **Wireless Display** in FM-1 Settings, open **CircuitBuddy Display**, tap **Connect FM-1** and choose the advertised instrument. **Live** follows the current instrument. **Song** shows the eight slots while the FM-1 stays on its own page. The sample view shows the waveform, trim, loop and zoom range. The footer shows FM-1 audio load and the number of dropouts since startup. Hold the phone screen to reopen pairing. Install this development app through Xcode. [iPhone project](../ios/CircuitBuddyDisplay.xcodeproj/project.pbxproj) · [Display guide](SECOND_SCREEN.md)

**Bass view.** On the browser and iPhone second screen, the Bass view shows the preset's name (**Custom** once you turn a knob off it) with Accent and Drive meters beside it. Its three pictures show the four-pole filter and how far Env Mod and Accent reach past the cutoff, the filter envelope for a normal note and for an accented one, and the saw-to-square wave with its slide. A chip reads **Mono** or **Poly**, and the sixteen-step lane shows the selected arp direction; during playback the iPhone lights the step that is sounding. [Second screen](SECOND_SCREEN.md#bass-and-wts-views)

**Direct instrument MIDI test.** Hold **ENV** alone for about 1.2 seconds to put the FM-1 USB port in host mode. Connect the Rhythm as a USB MIDI device using a host adapter or hub that supplies bus power. Hold **ENV** again to return to USB device mode for laptop debugging. You can enable the Bluetooth display independently. Physical iPhone pairing, direct Rhythm USB enumeration and a cold project reload with the laptop disconnected are outstanding hardware checks.



**Development preview · December 11, 2026**



CircuitBuddy pairs an M-VAVE FM-1 with a Novation Circuit Rhythm. The Rhythm holds your samples and sends the combined mix to your headphones or speakers.



## First FM-1 hardware test



For the development build, connect each box to a laptop USB data port. Connect FM-1 audio out to Rhythm Sample In, and listen at the Rhythm headphone jack. To check the output path, press **Sample Rec** on the Rhythm and tap an occupied grey pad in the top two rows. The bottom-right pad above **Slice** should glow bright green to hear the external FM-1. Macro 8 sets the input monitor level. [Novation’s monitoring controls](https://userguides.novationmusic.com/hc/en-gb/articles/25494368059282-Recording-samples-with-the-Circuit-Rhythm-sample-rec-view)



On an FM-1 running **CircuitBuddy**, press **HOME** for WTS. Hold a key and turn **knob 2**. The bright waveform shows what you hear, and the white marker shows your Scan position from 0 to 127. Press **FX** for Juno chorus. Knob 1 chooses Off, I, II or I+II. Knob 2 adjusts Tone. Return to HOME to sweep Scan with the effect engaged.



To use the Rhythm’s **2 Start** knob for the same sweep, connect both instruments by USB and open the bridge below. Select a Rhythm track and press **Note**. Turn Start while holding an FM-1 key. Both screens follow the same Scan value. Start also adjusts the selected Rhythm sample’s start point. Choose an unused track if you want to keep that setting on a playing track.



Open the [Rhythm sample bridge](http://127.0.0.1:8716/rhythm-samples.html) in Edge or Chrome and click **Connect FM-1 bridge**. Allow MIDI access and leave the page open with both instruments connected by USB.



### Choose and play a sample



1. Press **EDIT**, turn **SELECT** to a pack folder, and press **SEL** to see its WAV files.

2. Highlight a filename and tap **PLAY** to hear up to its first second through the FM-1 output. Tap **PLAY** again to repeat. Turning to another file stops the preview. Your loaded sound stays available.

3. Press **SEL** to load the highlighted file. When the waveform appears, play the keys. Each key plays the entire sample at a different pitch. The eighth key from the left plays the original pitch.

4. Tap **SEQ** to go back one level. From the waveform you return to the same filename, then to its pack folder. **HOME** returns to WTS. From WTS, **PLAY** recalls the last loaded sample.



For slices, turn **SELECT** on the waveform to **Slice** and press **SEL**. The first 16 keys play equal sections. For a new take, choose **Resample**, press **REC**, play, then press **REC** again. **PLAY** auditions the recorded phrase. **SEL** makes the take playable across the keys. The recording captures the FM-1 sampler before chorus. The source WAV stays on the Rhythm card.



Full loads fit up to 32,768 mono frames at 8–24 kHz, about 4.1 seconds at the lowest rate. Longer files still have a one-second preview and a full waveform. Use the Rhythm or **Browse on laptop** for full-length playback. A resampled take holds up to 1.49 seconds in FM-1 RAM and clears on reboot.



## Set up the pair



| Connection | What to plug in | What it does |

|---|---|---|

| Audio from the FM-1 | FM-1 headphone output → 3.5 mm stereo TRS to dual ¼-inch TS breakout → Rhythm sample inputs L and R | Sends the FM-1 synth in stereo to the Rhythm. |

| Main out | Rhythm L and R line outputs → mixer, speakers or recording interface. For headphones, use the Rhythm headphone jack. | Lets you hear both boxes together. |

| Control link, planned | FM-1 USB host → powered USB data hub → Rhythm USB. Power the hub and use data-capable cables. | Carries notes, parameter changes and sample transfers. This pairing still needs a hardware test. |



### Hear both instruments



1. Connect the audio cables and open **Sample Rec** on the Rhythm.

2. Enable **Input Monitoring** with pad 32. Play a sound on the FM-1 and bring its output level up gradually. Play a Rhythm drum alongside it.

3. To process the live stereo pair, open the Rhythm's **Grid FX** view with **Shift + Mixer** and try Phaser. The master filter shapes the combined output. To give only the synth its own track filter, distortion or sends, print it to a Rhythm track.

**Print a phrase.** Connect the bridge and follow the destination project. Under **Rhythm kit**, choose your recorded FM-1 WAV (up to 30 seconds), choose **Replace sound on**, then click **Print phrase to Rhythm track**. For a take still in the FM-1, press **SAVE** and choose the destination under **After saving**. The bridge converts the audio to mono, saves and verifies a new sample, then assigns it to the chosen track. Audition it with the live source silent and save the native Rhythm project to keep the assignment. [Audio routing and printing](RHYTHM_AUDIO_ROUTE.md)



If you hear the drums but the synth is silent, check the FM-1 on its own headphones, then check the breakout cable and input monitoring. USB carries MIDI on the Rhythm. The synth audio travels on the analogue cable. [Stereo routing](https://support.novationmusic.com/hc/en-gb/articles/8370508081810-Are-Circuit-Rhythm-s-audio-input-mono-or-stereo) · [Rhythm input monitoring](https://userguides.novationmusic.com/hc/en-gb/articles/25494368059282-Recording-samples-with-the-Circuit-Rhythm-sample-rec-view)



## Save and reopen a song



**On the stock Rhythm today**, a pack holds the samples, Grid FX presets and up to 64 Rhythm projects. Save a project to its current slot by pressing **Save** twice. To keep another version, open **Projects**, press **Save** once and select an unused destination pad. To reopen it, load its pack, open **Projects** and press its pad. Projects in the same pack share the sample slots. A copy of a project in another slot still refers to those shared sounds. [Novation's project and pack guide](https://userguides.novationmusic.com/hc/en-gb/articles/26207088302482-Managing-your-data-on-the-Circuit-Rhythm)



**Name a song on the powered hub.** With [matching Buddy Grid and FM-1 builds](SONG_NAME_KEYBOARD_PANEL.md), hold HOME and tap SAVE on the FM-1. Hold Mixer and tap Save in Buddy Grid. Wait for **CR LIVE** before typing. Use the pads or turn SELECT and press SEL. K1 moves the caret, K2 switches banks and SEQ deletes. K3 picks the action. HOME cancels the FM-1 edit.

Release every pad and tap Save **once on the Rhythm while typing** to return to playing. This separate step is needed even after HOME. Press SAVE on the FM-1 to confirm the draft. **Name ready - RAM only** means the title disappears at power-off. The song has not been saved to the card.

**The planned CircuitBuddy Save screen** shows the song name, Rhythm pack and project slot together. The song also remembers your FM-1 synth patch, sequence, arrangement and sample playback regions.



| If the screen says… | What it means for your song |

|---|---|

| **Save Rhythm project** | The Rhythm half still needs saving. Complete the native save before switching projects. |

| **FM-1 copy saved** | CircuitBuddy saved its own data. Keep the matching Rhythm pack and samples alongside it. |

| **Song saved** | Both halves of this revision have been verified. This state requires a verified save acknowledgement from the Rhythm. |

| **Different pack or sample** | The song refers to a different pack, project or take. Restore the matching data before auditioning or relinking. |

| **Previous revision recovered** | The newest CircuitBuddy record was unreadable. The previous record passed verification. Referenced Rhythm sounds must still match. |



For a one-card setup, the design calls for **one Save on the FM-1 and one named song to reopen** from the Rhythm card. The ability to store arbitrary CircuitBuddy project data there through stock firmware is still under investigation. A Rhythm companion firmware now provides this function: one press of **Save** in Buddy Grid writes a verified archive into one free sample slot on the Rhythm card. The physical restart is still [bench](BENCH_ONE_CARD_SAVE.md). Until that check passes, keep both the FM-1 song data and the Rhythm pack when backing up or moving a song.



## Edit a resample



**Device workflow (code path complete, not yet run on hardware).** On the Rhythm, open **Sample Rec**, select an empty sample slot and enable **Resample** with pad 31 to capture the internal mix. Press **Record** to start and again to stop. Wait until the slot finishes flashing green. Then select its pack, slot and destination track on the FM-1 and press **EDIT** to fetch that take. The design reads one slot, so you can stay in the project. The editor section below describes the **host preview's** keys and markers; on the instrument the same job uses K1/K2, SEL and SAVE, as described under **Edit a drum** above. [Recording on the Rhythm](https://userguides.novationmusic.com/hc/en-gb/articles/25494368059282-Recording-samples-with-the-Circuit-Rhythm-sample-rec-view)



![Sample editor preview with Start selected](../design/sample-editor.png)



The top row identifies the destination track and sample slot. In this host preview, the blue bracket marks the start, the green bracket marks the end, and the bright waveform shows the region that plays. The large label under the waveform tells you which edge you are moving. The instrument's own screen draws blue trim brackets and violet sustain-loop flags instead, with a bright playhead.



| Host preview key | Proposed action |

|---|---|

| C / D | Select the start / end marker. |

| E / F | Nudge the selected marker left / right. |

| SELECT encoder | Move the selected marker. |

| G | Audition the region on the destination Rhythm track. Release to send note-off. Playback behavior depends on the track's sample mode. |



For a two-hit sample, select **Start** and move the blue bracket into the gap. Audition the result to hear the second hit. Moving the bracket changes how that track plays its sample. Permanent trimming is a separate operation in the Rhythm's **Sample Rec** view. Saving a trim there shortens the sample shared by the pack. [Rhythm playback controls](https://userguides.novationmusic.com/hc/en-gb/articles/25494393500562-Using-Circuit-Rhythm-sample-tracks) · [Permanent trim](https://userguides.novationmusic.com/hc/en-gb/articles/25494368059282-Recording-samples-with-the-Circuit-Rhythm-sample-rec-view)



## Do I need firmware on both devices?



Stock Rhythm firmware is the target for the initial sample editor. Its published interface covers sample playback controls, and a community tool demonstrates reading one sample slot. For the full version, the design includes a Rhythm companion for the OXI-style pad grid and potentially one-card saves. CircuitBuddy should recognize the companion on connection. The custom grid is built (`rhythm-companion/02cbgrid.mod`) and has run on devkit 7228; automatic recognition is still planned. [Single-slot download](https://github.com/ZuluPro/companion#download-samples) · [Rhythm MIDI reference](https://fael-downloads-prod.focusrite.com/customer/prod/downloads/circuit_rhythm_programmer_s_reference_guide_v5_2.pdf)



### Playing the proposed drum grid



Each row is a track. The eight pads across are eight consecutive steps. Tap a pad to add or remove a hit. Hold an existing hit to edit its velocity or repeats on the FM-1, then release to leave it in place. A bright pad means a programmed hit; the moving highlight shows where that row is playing. Dim beat guides help you find the downbeat.



In the emulator, **Down** shows sounds 5–8 and **Up** restores 1–4. Tap numbered buttons 1–8 to select a track and open its Sample editor. Hold one for at least half a second to preview the Sample editor, then release to return to the previous track and view. Use **Demo step page** below the instrument to select one of eight 8-step pages through step 64, or press the Step Page button to cycle through them. The initial loop is 16 steps. Adding a hit beyond step 16 extends the loop through that page. Tap a pad to audition its track and toggle the hit. **Track sample** replaces that track’s instrument across the pattern. **Sound color** sets the row color. Browser Save and Load retain these assignments. Hold **Shift** and tap a number to browse the synth engines. WTS, Organ and Rings are playable; the other listed synth models are previews.



### Follow a physical Rhythm drum



Connect the FM-1 bridge, open **Rhythm kit**, then click **Assign kit to Rhythm tracks**. The bridge reads the active pack and MIDI channels, assigns up to its first eight samples, and resets those tracks’ Start and Length to full playback. On the stock Rhythm the numbered buttons select tracks. With transport stopped, tap a playable pad in **Note** view to hear the drum and see its filename and waveform on the FM-1. Repeated hits on the same track keep its waveform on screen. Numbered track buttons alone leave the waveform in place. To select a different waveform, play a pad on the desired track with the transport stopped. Stock mode uses Novation's pad layout and colours. The companion module provides the four-row, eight-step grid on hardware. The emulator also supports hold-to-edit. The first selection reads the WAV over USB. Returning to it uses a cached overview. Relink after changing packs or replacing a file externally.



On the FM-1 drum screen, **K1** adjusts the selected Rhythm track’s start and **K2** adjusts its length. **SEL** opens the active pack’s filenames. Turn **SELECT**, then **PLAY** to audition a candidate for up to 0.7 seconds with transport stopped. **SEL** assigns it to that track. **SEQ** backs out. Existing steps keep their timing. Per-step sample flips can still select a different sound. The FM-1 keyboard keeps its own selected voice. For the hardware engine picker, press **HOME**, then **SEL**, turn **SELECT** and press **SEL** to choose WTS or Sampler.



### Save an FM-1 take to the Rhythm card



Stop recording, then press **SAVE** on the FM-1 resample or loaded sample screen. In the bridge, choose an SD pack, enter a WAV name, and click **Save to empty slot**. The bridge reads the original mono take from FM-1 RAM, converts it to 48 kHz PCM, and writes it to an unoccupied slot that no observed saved native project in the destination pack references (including active Sample Flips). It checks every listed supported native project and rechecks both directories first, so a large pack can take longer. Incomplete or changed evidence refuses the upload; keep the take. This also applies to copying a sample between packs. A matching filename with identical bytes reuses the file without a write. The bridge checks both the filename and the full WAV read back from the Rhythm. Stop playback and do not change the pack from another device during the operation; unsaved native edits and unobserved concurrent changes are not covered. A different take needs a different name. From the FM-1, use **EDIT → pack → filename → SEL** to reload it.

**Without the laptop, over an earlier take (#669).** With the Rhythm plugged into the FM-1's USB host port (hold **ENV** for host mode) and an SD pack loaded, **SAVE** writes the take straight into that pack. The FM-1 reads the pack and offers **New slot** (the first empty slot, named `CB Take NN`) and up to 16 `CB Take` replacement choices (including its last verified local redo). The New slot number is chosen from all 99 names in the pack, not just those shown. If all `CB Take 01`–`99` names exist, New slot is unavailable even when a PCM slot is free. If there is no existing verified choice, **Take names full** asks you to turn SELECT to choose a deliberate replacement or retain the unsaved take. On an assigned Resample track with a new capture, **New slot** is the default because saved projects and backup generations depend on the exact WAV bytes. If the current assigned take already has a verified binding, SAVE instead defaults to **Verify saved slot**. Press SAVE again to read and check the original WAV without consuming another slot, or turn SELECT to choose a new copy or deliberate replacement. The check works after cold recall and with a full pack. If it is unverified, keep the in-memory take; choose a new slot deliberately if needed. The check does not silently repair or overwrite the old file. If the pack is full, turn **SELECT** to choose a replacement before SAVE can write. In the stand-alone sampler (not an assigned track), the last verified local save remains the starting choice for a deliberate native-pad redo only while its pack, slot and CB Take number still match. If the slot now has a different numbered take, the default is New slot, or an explicit SELECT choice when the pack is full. A matching name does not prove the file's audio has not changed. Turn **SELECT** to pick, press **SAVE** again to write, or any other button to cancel. Replacing keeps the slot and its name, so every native pad that uses that slot plays the new take; the old audio is gone, and a previously bound project may no longer recall it. Use a new slot to keep earlier projects and backups playable. Only `CB Take` files are offered: your own and factory samples are never replaced from the FM-1. The take goes out at 48 kHz, about 140 KB for a full 1.5 s, and takes a few seconds; **REC** waits until it finishes. The factory pack (no SD card) can't be written. Stop the Rhythm before SAVE. The second SAVE checks the active pack and reads the directory again; if the chosen empty slot is now occupied, or the numbered CB Take has disappeared or changed, it refuses and leaves the in-memory take intact. For a New slot it also checks every listed saved native project for base and active Sample Flip references, then rechecks the pack and directory. If the tentative slot is referenced, the FM-1 offers an unreferenced alternative only for another explicit SAVE; it never writes the original slot or silently substitutes a new one. An unsupported or incomplete native read, or no safe slot, leaves the take unsaved. This protects observed saved files, not unsaved Rhythm RAM or unseen concurrent changes. Open SAVE again to choose from the current listing. Do not edit the same slot from another device during the write. After the write, **Verifying saved take** means the FM-1 is reading the name and WAV back from the Rhythm. Wait for **Saved** before replacing the take or powering off. **Slot NN unverified - keep take** means the card did not prove the result; the file may already exist in that slot of the original pack. Keep the in-memory take and inspect the slot before choosing SAVE again. The FM-1 never silently retries the write. For an assigned Resample track, wait for verified **Saved** on the audio page, then open its Note roll and press **SAVE** to persist the phrase and exact WAV reference with the Rhythm project. Reopening while stopped restores only the verified bound take, without browsing. A missing or changed file is refused; select the intended WAV explicitly and save again. A new capture clears the old binding. Back up the pack before downgrading: older builds cannot read parts files with the new reference flag.



## Browse the web rig's sound menus



### Play WTS from the physical FM-1



Connect the FM-1 and Rhythm to the laptop as MIDI devices. Open the [WTS page](http://127.0.0.1:8716/?menu=engines) in Edge or Chrome, click **Connect MIDI**, and allow access. Check **FM-1 keys** and **Rhythm knobs** show the intended inputs. If a Bluetooth-paired FM-1 is missing, connect it to the laptop with a USB data cable in USB device mode. The browser must list its MIDI input before its keys can play WTS.



Play the FM-1 keys and hold a note. On the FM-1, LOOM’s WTS knob 2 controls its onboard Scan. This parameter has no outgoing CC in LOOM’s synth map. To play the browser engine with the physical knob, select a MIDI instrument track on LOOM, open its Engine page, click **Learn FM-1 Scan** in the browser and turn knob 2. The browser remembers the channel and CC. On the Rhythm, Length adjusts Juno Tone. A previously learned Rhythm Scan knob still works unless it was Length. For another assignment, use **Learn optional Rhythm Scan**. Each knob also retains its local function on the physical Rhythm. **Enable Juno chorus** adds the stereo insert. Audio comes from the laptop's selected output. Disconnecting the FM-1 releases its held notes.



Click **Pop out screen** beside the FM-1 page buttons for a small, resizable laptop view of the live emulator screen. It follows the docked panel as you move between pages. Wireless mirroring of the physical FM-1 to a phone or compatible OLED receiver is a firmware development target.



The enlarged display below the FM-1 shows the same artwork as its panel. On **WTS**, play an FM-1 key or click **Hold chord**, then drag **Scan** or turn the virtual **KNOB 2**. Scan blends eight Shapes frames, from a sine through triangle and saw shapes to square. Click **Enable Juno chorus** to compare the stereo sound while holding the same chord. **Release chord** stops the audition. Save pattern remembers Scan and chorus settings. On a step, **Velocity** sets the pulse height and **Repeats** sets the pulse count.



### Switch between WTS and kit effects in the browser

Open [Buddy Backbeat with the shipped Buddy Grid module](BUDDY_PLAY.md#play-buddy-backbeat-with-the-shipped-rhythm-module), with WTS assigned to track 2. Start the beat. Tap **Sample**, release it, then tap **2**. Play an FM-1 key and turn **K2** to hear Scan change the wavetable.

Tap the Rhythm's **FX** key (above *Side Chain*) with Shift released, or tap **FX** on the virtual FM-1. The **FM-1 inserts** menu identifies **WTS** on **Track 2** and initially selects **Juno chorus**. Hold a key, turn **K3** clockwise to enable chorus, then use **K1** for mode I, II or I+II and **K2** for Tone. Turn **K3** counterclockwise to hear the dry note. Juno processes the FM-1 sound before it reaches the Rhythm input. Save pattern stores the chorus settings. Rackverb is a visual preview.

With the Rhythm still in Sample view, tap **1** for the kit and press **FX** again. The FM-1 reads **KIT FX · TRACK 1** above the selected sound. On the starting kit, the larger controls name the target **Track FX · Kick**. **K1** adds Drive (labeled **Distortion** below the screen), **K2** adjusts High-pass and **K3** adjusts Low-pass. Listen to the kick against the snare as you turn a knob. Tap **2**, then **FX**, to return to WTS while the beat plays. The physical pair still needs a bench check for these gestures and labels.



Press **SEL** on the virtual FM-1 and select **Organ**. Play the keys or click **Hold chord**. **K1 Stops** changes the drawbar registration. **K2 Rotor** changes the cabinet speed while the chord sounds. The browser Save and Load buttons recall both settings and the selected synth. Select **WTS** to return to the wavetable synth. Rayon and Knit are menu previews.



For master effects in the browser, click **Rhythm Grid FX** beside **FM-1 inserts**. Press **Play** and choose **Gater** to chop the whole mix, then **Bypass** to hear it dry. Beat Repeat, Reverser, Gater, Auto Filter, Digitiser, Phaser and Vinyl are audible browser models. Their on/off commands use the Rhythm's Grid FX controller numbers. Disconnecting the virtual MIDI cable prevents the FM-1 from changing effects. The Rhythm's own Grid FX buttons still work. Save pattern stores the selected effect with your browser pattern. **SEQ** returns to your selected step. The pop-out shares its current page with the docked panel.





The Rhythm emulator follows the hardware panel layout. Use the numbered buttons for step pages and the arrows for sound banks. Click Shift, then Mixer to enter Grid FX. Note returns to the step grid. Dimmed keys show hardware functions outside the emulator. The physical Rhythm sends MIDI over USB. To hear its own samples, monitor its headphone or line outputs.



## Buddy Backbeat on the Rhythm



The hardware test project is in `06_PACK`, project **3** (`Sessions/02_Buddy Backbeat.ncs`). In the Rhythm's native Projects view, select the third pad in the top row on the first project page, then press **Play**. If the companion grid is open, press **Projects** to exit it, then **Projects** again to enter the native project picker.



At 100 BPM, track 1 plays the kick on steps **1, 9 and 11**. Track 2 plays the snare on **5 and 13**. The pattern repeats every 16 steps using the Rhythm's own sequencer. For native edits you want to keep in this same slot, press **Save** twice. The SD project includes the beat and track assignments; the samples live in the pack. The companion grid's in-memory edits have a separate lifecycle.



## Editing Buddy Backbeat on the Rhythm (host 7474)



**Buddy Grid** is the practice copy in project slot **6** of **06_PACK**. Buddy Backbeat is the original in slot **3**. With playback stopped, open **Projects** and tap the sixth grid pad to load the copy. Then hold **Shift**, press **Sample Rec**, and release both to open the separate module picker. With the [full Arrhythmia 7474 module bundle](ARRHYTHMIA_MODULE_BUNDLE.md), select Buddy Grid on module pad **6** (`06cbgrid.mod`), the sixth pad in the top row. Rain is on module pad **2**. Project slot 6 and module pad 6 are different selections. On a legacy single-module card, `02cbgrid.mod` may occupy pad 2; confirm the card layout with the bundle guide's read-only backup checker before selecting the companion, rather than assuming a pad number.



1. Leave **Record** off. In **Note**, the top row is kick and the second row is snare. Bright pads are hits. Button **1** shows steps 1–8 and **2** shows 9–16. **Down** and **Up** switch between the two groups of four tracks.

2. Press **Play**. A pale column marks the playing sixteenth. With **Patterns / View Lock** lit cyan, the view follows the first visible track from page 1 to page 2 and back. Press **Patterns** once to keep the current page on screen, or press a numbered page while playing to pin it. The marker is visible whenever playback crosses that page. Press **Patterns** again to resume following. To add kick **7**, press numbered **1** while playing and briefly tap the seventh pad of the top row. You should hear it immediately and on each repeat. Tap again to remove it. A long press or a tap in **Sample** auditions only.

3. Stop playback. Press **Save** to leave the companion after its pending edits finish. When the ordinary Rhythm panel comes back, press **Save** once to arm the native save and **Save** again to confirm the current slot. Wait for saving to finish before switching off.

4. After restarting with the card inserted, reopen **06_PACK**, project **6**, and the companion. Page **1** should show kicks on **1 and 7**, and page **2** should show kicks on **9 and 11**. Play to hear the edit. The FM-1 and laptop are optional for these drum and save controls.



Each row edits its track's current native pattern. The module can display 32 steps in four pages of eight. Taps outside the active loop audition only and flash the Save indicator red. The 16-step practice pattern uses pages 1 and 2. The native Save confirmation takes place outside the grid.



**Drum waveforms on the FM-1.** Connect both devices to the laptop, open the Rhythm samples bridge, and click **Connect FM-1 bridge**. Under **Rhythm kit**, choose the project already open on the Rhythm and click **Follow drum waveforms**. Tap any drum row in **Sample** to audition it and show its filename and waveform. **Note** also selects the waveform and a short tap edits the step. Playback and page changes leave the selected drum on the FM-1. The bridge remembers the linked project across reconnects. When you load a different project on the Rhythm, choose it in the bridge too.



**Play WTS over Buddy Grid.** With the bridge connected, press **Sample** on the Rhythm. Numbered **1** selects the kit and shows the most recently tapped drum (initially the top row). Numbered **2** selects WTS. Play the physical FM-1 keys and turn its second knob for Scan. The Rhythm keeps sequencing all the drum tracks, including the snare. For a combined headphone mix, monitor the FM-1 audio input on the Rhythm. Press **1** to return to the kit, or press **Note** to open the selected instrument�s grid. In Note view the numbers still select eight-step pages. These two instrument assignments are fixed in this build.



### Cue Verse or Fill

While Buddy Grid plays, hold **Patterns** and tap pad **1** for Verse or pad **2** for Fill. The live section is solid white. A cued section flashes green on the beat until the bar line, then turns white as the bridge launches it across every assigned synth track. The **Patterns** button keeps flashing while a cue waits, so you can release it and keep playing; releasing it after a cue leaves View Lock as it was. Tap the cued pad again before the bar line to cancel. Tapping the live section's pad does nothing, and Stop or Start drops a waiting cue. Cueing needs assigned synth tracks in the rack; until the bridge has a launcher, it asks you to press Play. The first Fill on a track starts as a copy of its Verse. Record or edit while Fill plays to change only the Fill; the bridge saves it with the project.

On the FM-1 an amber **CUE** band reads **Live: … / Next: …** while a cue waits. When the cue lands, a mint **LIVE** band shows the launch, a skip or a cancel for about a second and a half. If a track is recording, the bridge reports the skip but the pads still show Fill as live until the next cue. [Cueing a section](SEQUENCER_GESTURES.md#cueing-a-section) · [Cue band and kit readout](SECTION_CUE_DISPLAY.md)

### WTS piano roll



Hold **Sample** and press **2** on the Rhythm to open WTS�s grid, or select **2** in Sample view and press **Note**. The USB bridge carries the grid to the FM-1. With your hands off the pads, the FM-1 fits the pitches of the whole 16-step bar on the screen. The Rhythm shows eight steps and four pitches at a time. Its numbered buttons change pages. **Up** and **Down** change the pitch range.



![FM-1 bar overview with a sustained C and four repeated higher notes](../design/jacquard-bar.png)



Each bright leading edge on the FM-1 is a separate attack. A half note has one leading edge and spans eight sixteenth-note columns. Four back-to-back eighth notes occupy the same time and have four leading edges. The short line below the roll marks the playing step.



Hold a note's starting pad to see its pitch, step and gate on the FM-1. Turn Rhythm macro **1** for pitch, **2** for velocity or **3** for gate. To tie through a later step, hold the onset for about a third of a second and tap that last step on the same row. On a WTS hit, turn FM-1 **K3** while holding its pad to lock Scan for just that pitch and step. **SEL** clears the lock. Release the pad to return to the bar overview. **Patterns / View Lock** pins the current page and bar. Press it again to follow playback. [Sequencer gestures](SEQUENCER_GESTURES.md)



### Using the laptop as a second display

For the laptop's logical screen, connect the FM-1 by USB, open the [second-screen viewer](http://127.0.0.1:8716/second-screen.html) in a Web MIDI browser and click **Connect FM-1**. Choose **Song** for the rack. Switch **Follow FM-1** off to freeze the picture and back on to catch up. The footer reports audio load and shows the dropout count when it is nonzero. **Patterns / View Lock** on the Rhythm controls which step page follows playback on the instrument.

### Drawing a WTS chord

Hold **Sample** and tap **2** on the Rhythm to open WTS's piano roll. A column is one step and each row is a pitch. Tap two pads in the same column to stack two notes. You can add up to four pitches to a step. The up and down buttons scroll by four semitones, so you can build a wider chord in the same column. Tap a lit pitch to remove it. Hold a note's starting pad and turn **Length** (macro 4) to change its gate. Macro **3** also adjusts gate. Hold several starting pads to change every held gate by the same number of ticks. Different starting lengths keep their difference until a gate reaches its limit. Each pitch lights its own tail across the Rhythm grid. The FM-1 shows each pitch on its own line and the length of its gate.

### Piano Roll Zoom, Hold-Note Editing & Quick Resets

In the FM-1 piano roll (**GRID**), you can zoom between overview and pad-level views, scroll through the notes with **K1** and **K2**, edit a note you hold on the Rhythm, jump the Rhythm's 8×4 pad window to a note, and use OXI-style quick resets and panic gestures.

- **3-level Zoom (`EDIT`):** Tap **EDIT** (**Zoom**) on the FM-1 to cycle the roll title between **16-Step** (full 16-step bar fitted to the active pitches), **Wide 2-Oct** (full 16-step bar expanded to at least 16 semitones), and **CR 8x4** (zoomed into the Rhythm's current 8-step page and 4-pitch window). In the wider 16-step views, a mint outline marks where the Rhythm's 8×4 pad window sits.
- **Scroll through the notes (`K1/K2 Move`):** Turn **K1** to move left or right to the next note, round the bar, and **K2** to move up or down to the nearest note above or below. **SELECT** still steps left and right too. The chosen note highlights in lilac and the left ring shows its name and step, such as **`D4 Step 5`**. Browsing never changes a note. In a chord, up and down reach each of its notes.
- **Other knobs in the roll:** **K3** picks **Overdub** or **Replace** (the title shows which), and **K4** turns **Scan** (**Res** on a Bass roll, **Rotor** on an Organ roll).
- **Hold-Note Editing (`K1 Gate`, `K2 Vel`):** Hold a note's starting pad on the Rhythm. The rings switch to **`<Note> K1 Gate`** (in ticks) and **`K2 Vel`** (1–127) so you can shape gate length and velocity directly. On a WTS phrase, **K3** locks that hit's Scan. Release the pad and the knobs scroll again.
- **Note Stepping & Rhythm Window Jump (`SEL` `Note` / `Go CR` & Rhythm `Note`):**
  - On the FM-1 roll overview, the **SEL** footer label reads **Note**; turn **K1**, **K2** or **SELECT** to choose a note.
  - Once a note is selected (with no Scan lock active), the **SEL** footer label switches to **Go CR**. Press **SEL** to jump the Rhythm's 8×4 pad window to that note's step page and pitch range (the status bar confirms **`CR grid -> note`**). Only the Rhythm moves: the FM-1 roll keeps its page, zoom and selected note. Buddy Grid restarts in that track's Note view with Follow off, so its pads go dark for a moment; the transport, project and notes are untouched. Press **Patterns** to follow playback again. Go CR works on Tracks 3–8 when nothing is held on the Rhythm, with the laptop bridge or on the powered hub; otherwise the status bar says why (on Track 2, **`Go CR needs Tracks 3-8`**). The FM-1 roll stays up while Buddy Grid restarts, so you can hold the note's pad and edit it straight away. If a Scan lock is active on that step, **SEL** reads **Clear lock** and clears the lock first; press **SEL** again for **Go CR**. If a selected note sits outside the Rhythm's current window, the roll title shows **`CR: Page 1`** or **`CR: Page 2`** as a cue.
  - On the Rhythm, with a synth slot focused, press **Note** to jump the 8×4 pad window directly to the focused step and pitch range. This takes the same Buddy Grid restart route.
- **Quick Home, Hold-to-Reset & MIDI Panic:**
  - **Double-tap `SEQ` (`Back`) Home:** From nested FM-1 pages (such as Files, Waveform, Slice, or Resample), a single tap of **SEQ** steps back one level; double-tapping **SEQ** quickly (within ~0.35 s) returns straight to **WTS Home**. Cancelling an active save destination or file-replace prompt does not arm the double-tap.
  - **Hold-to-Reset (`HOME`, `FX`, `SEL`):** Hold **HOME** on WTS Home for ~0.7 s to reset **Scan** to its default (**`Scan reset`**); hold **FX** on the FX page for ~0.7 s to reset Chorus and Tone (**`FX reset`**); hold **SEL** on the Organ page for ~0.7 s to reset Organ settings (**`Organ reset`**). Release earlier than 0.7 s to leave settings unchanged.
  - **Double-tap `Stop` MIDI Panic:** Tapping **Stop** twice in a row on the Rhythm (without pressing **Start** in between) broadcasts MIDI All Notes Off across all 16 channels to silence any stuck kit or synth voices immediately. Press **Play** to resume.

[One Instrument Control Flow](ONE_INSTRUMENT_CONTROL_FLOW.md#sequencer-roll-cb_roll-and-oxi-navigation-gestures) · [Sequencer gestures](SEQUENCER_GESTURES.md)

### Live recording and automation

**Direct USB or powered hub.** Hold **Sample** and tap the synth track number on the Rhythm, or press **Note** on the selected synth. The FM-1 shows two independent settings above the roll. With no note held, **K3** chooses Overdub (left) or Replace (right). **PRESETS** chooses Fixed loop (left) or Growing take (right). For a repeating part that keeps existing notes, pick **Overdub + Fixed loop**. Set both before the pass starts. Tap **REC** to end a pass before changing settings. **BAR 1/2** means the first bar of a two-bar part, with two eight-step Rhythm pages per bar. See [direct recording and drum taps](SEQUENCER_GESTURES.md#recording-without-the-laptop) for track limits and shortcuts.

**Laptop bridge.** Select the current project in the laptop bridge and leave it connected. In WTS view, tap **Rec** while stopped to arm, then **Play** to begin. During playback, **Rec** punches in or out. Hold **Rec** and press **Play** to wait for the first key or input onset. The Rhythm host starts its own backing transport when its physical Play button is pressed. The FM-1 shows whether WTS is armed, waiting, recording or playing the phrase.

The FM-1 draws each attack while you play and extends the gate while you hold the key. Once you play a note, elapsed recording time adds bars to WTS until punch-out. Each other engine keeps its loop length. Two bars of drums repeat four times beneath eight bars of WTS.

To select **Overdub** or **Replace**, use knob **3** in the roll or the bridge's recording menu. Overdub keeps untouched steps. Replace clears the portion of the note lane you play through. An automation-only pass keeps both the notes and the existing loop length. FM-1 Scan, Juno Tone and Chorus Mode changes land on sixteenth-note steps. The latest change to a parameter on a step wins. Knob **4** adjusts Scan in the roll.

For an audio onset, open **WTS recording** in the bridge, choose **Choose a line input**, grant audio access, and select the interface input carrying the signal. An onset on that input starts the armed sequence. It does not convert audio to MIDI pitches. The Rhythm's analog inputs reach this detector only if you route their signal to the selected computer input.

**Saving a long take.** The bridge keeps the full note and automation draft for the linked pack and project on this computer. The native track-7 pattern carries one reference pitch per step in bar 1. The physical pad editor targets bar 1. The full draft and SD phrase archive carry its chords and all later bars. To carry the entire phrase on the Rhythm SD, use **Save full phrase to empty SD sample slot**. This creates a verified WAV archive containing a silent sample and the sequencer data in a separate RIFF chunk. Each explicit archive uses one free sample slot. Save the native project normally as well. After reconnecting, follow the same project, select WTS and choose **Load latest SD phrase** while stopped. The bridge performs multi-bar playback.

### Finger drums and pad layout

In the software kit, Track 1 holds **16 assignable sounds**. Pick eight for the finger pads. A sequenced hit remembers its sound number, so moving a finger pad leaves the pattern intact. To try it, open **Polyphonic drum kit → Open simulator** on the Rhythm samples page. Choose **Sound** and **Rhythm sample**, choose a **Finger pad**, then click **Map selected sound to pad**. Choose **3–3–2** and move it with **Grid position**. **Add hit** can sequence a sound even when it has no finger pad. **Save simulator project** keeps this kit in the browser. **Edit followed project** works with the linked project's draft. The physical Rhythm still plays the eight native track sounds until its pack-sample renderer is available. [Drum kit and archive guide](DRUM_ENGINE.md)

On the current 16-sound kit, press **Sample**, then **1** on the Rhythm. The default kit occupies the bottom-right four columns of the last two rows. A hit opens the same map on the FM-1. Each held pad lights in its own color. A white outline marks the most recent sound, with its filename below. **SEL** opens that drum's waveform. All eight pads play the kit. Legacy projects that store WTS on native track 7 keep the seventh drum’s newly recorded finger hits in the bridge phrase.

With Record off, press **Pattern Settings** in drum Sample view. Numbers **1–4** select four wide by two high, three by three, a horizontal strip, or two wide by four high. Tap the desired top-left corner. The kit stays within the panel. The ninth position in the three-by-three layout is empty. For a custom arrangement press **5**, select a sound with **1–8**, then tap its pad. Placing it on another sound swaps the two. Press **Pattern Settings** again to finish and remember the layout in the connected bridge.

In drum Sample view, the numbered buttons select engine slots. On the FM-1 kit page, turn knob **1** right for Replace or left for Overdub. Use the full SD phrase archive for the seventh drum in a legacy WTS project.

### Start and cutoff on the kit

With the 16-sound kit focused and the **Mixer** closed, turn the Rhythm **Start** knob to move the selected sound's sample Start, so every hit of that sound begins later. **Knob 7 (LP Filter)** does the same job for that sound's low-pass cutoff; with the Mixer open, knob 7 trims its mixer slot instead. These are sound edits, so they move all of that sound's hits together.

To shape one hit only, hold that sound's kit pad in **Sample** view and turn **Start**. The bridge locks the hit of that sound nearest the playhead, earlier first, and lifting the pad releases it. In the bridge's drum kit panel, **Hold this step's hit** holds one hit so the Start and Cutoff sliders edit that hit alone. A locked hit keeps its own Start and cutoff while the rest of the sound follows the sound edit. On the FM-1 **Kit** page the turn shows **START** or **CUTOFF** with its value for the sound, or **LOCK step N** for a locked hit. The edits and locks travel with the project draft. [Kit Start, cutoff and per-hit locks](PARAMETER_LOCKS.md#first-slice-kit-start-and-cutoff-2026-12-13) · [Rhythm encoders](PARAMETER_LOCKS.md#rhythm-encoders)

### Assigning engines to slots 3–8

An empty slot opens **Choose engine** on the FM-1. For an occupied slot, use the held-number gesture under [Select an instrument or open its grid](#select-an-instrument-or-open-its-grid).

Each extra slot has its own sequence and loop length. Each WTS slot remembers its Scan, chorus mode and Tone. Press **Note** for the selected slot's grid and use the FM-1 roll to see its pitches and gates. The bridge plays the extended song. **Save full phrase to empty SD sample slot** includes the rack and its takes. Stop playback and use **Load latest SD phrase** for the same linked project to bring them back. Save the native drum project on the Rhythm as well. [Engine track guide](ENGINE_TRACKS.md)

### Piano pads on tracks 3–8

In **Sample** view, a synth on a numbered track **3–8** shows a two-octave keyboard instead of drums. The black keys sit in the row above the white keys, and every C is brighter, so you can see where each octave starts. The pads play two octaves below the FM-1 keys and follow the FM-1's **OCT−/OCT+** setting, so together the two keyboards cover four octaves. **Up** and **Down** move the Rhythm's keyboard an octave at a time, two octaves either way, for a bassline that sits lower still. A drum kit assigned to one of these tracks still plays drums.

In **Note** view, a note you tap lights at once, so you can see the chord you are drawing. The pads only show the notes drawn on them since you last changed track or moved the pitch range; changing either clears them. Notes recorded on the FM-1, or drawn on an earlier page, still appear on the FM-1 roll and on the [second screen](SECOND_SCREEN.md), which show the whole bar.

### Play Arrhythmia's 303 on track 8

Buddy Grid can play Arrhythmia's own 303 engine on Rhythm track 8 straight from the piano pads. The pack must use the 303 engine (`303.dse`): in the Arrhythmia loader choose **303.dse** as the pack's engine, use **Save choice**, and reload the pack. This is different from the FM-1's [Bass engine](BASS_ENGINE.md): Arrhythmia's sound runs on the Rhythm itself with no FM-1 or laptop, it plays one note at a time, and its notes record into the Rhythm's own track-8 pattern. Arm the Rhythm's own **Rec** with the transport running to record them. Arm only that one: if Buddy Grid's own drum recording is armed as well, a hit can be written twice.

In **Sample** view, press **Velocity** to point the keyboard at track 8; Velocity lights amber and the pads take slot 8's colour. A hard press is an accent, and **Up**/**Down** move only the Rhythm's keyboard by an octave. Press a number button or **Velocity** again to return to the FM-1. Knobs **1–8** set cutoff, resonance, env mod, decay, accent, waveform, drive and slide time: for about a second the top row marks the knob you turned and the pads below show its value. When track 8 is in front on the native panel in its Sample or Note view (normal or expanded), Buddy Grid follows it onto the 303 keyboard. A held note followed by a new one glides; lift the first key for a separate note. The same keyboard and knobs play any track-8 engine, such as FM, Formant or Rings. The 303's **Accent** and **Slide** step-tool pads and the FM engine's sound page (**Shift** + **Track 8**) work only after you leave Buddy Grid. [303 on track 8](RHYTHM_303.md)

## Earlier Rhythm companion (host 7228)



This is a compiled module for a compatible Arrhythmia host on a Circuit Rhythm. The stock Rhythm continues to show its native Sample and Note pages. CircuitBuddy has run on a physical Rhythm using Arrhythmia devkit 7228. With the verified card inserted at power-on, hold **Shift** and press **Sample Rec** to open the module picker. On devkit 7228 the top-left pad is built-in Paint. With only `modules/cbuddy.mod` on the card, tap the **second pad in the top row** to start CircuitBuddy. Keep the laptop FM-1 bridge connected for waveform display.



With the module running, start with transport stopped and Record off. The four rows play four sounds. **Sample** auditions the row. In **Note**, a short tap also toggles the selected step on release. **1–8** change the eight-step page and leave the selected sound alone. **Down** shows sounds 5–8 and **Up** returns to sounds 1–4. A long press auditions without toggling the step. **Projects** exits the prototype and discards its in-memory grid. Playback of the grid, held-step parameter editing and saving that grid are pending. The module uses the host’s pad playback path, which can record into the native pattern when the native transport and Record are both active.



The physical build is [cbuddy.mod](../rhythm-companion/cbuddy.mod). Building uses Arrhythmia SDK revision `9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30`. Set `C_INCLUDE_PATH` to its `modules` directory and run `python /path/to/sdk/tools/build_module.py rhythm-companion/grid.c rhythm-companion/cbuddy.mod` from the CircuitBuddy repository. Run `python tests/store/test_rhythm_grid.py` with Unicorn installed to exercise the compiled binary. The SDK’s MIT notice accompanies the build. [Host compatibility and prerequisites](https://github.com/llcoolkm/arrhythmia#requirements)

