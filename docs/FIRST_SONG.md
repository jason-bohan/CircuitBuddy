# Your first song with CircuitBuddy

About 20 minutes. This follows the roadmap's musician story: open a song, shape a drum, add a Bass part and record a phrase over the beat. Each step names the FM-1 screen you should see. The screens are drawn in [design/system/screens/](../design/system/screens/), and the instrument's own captures are in [panel-system-native.png](panel-system-native.png).

**This is the bridge-assisted tutorial**, including sample crop/trim writes and the bridge phrase archive. The supported standalone setup can play and save Buddy parts without the laptop. For that route use [Laptop-free setup](LAPTOP_FREE.md) and the [powered-dock Save recipe](BENCH_ONE_CARD_SAVE.md#standalone-rhythm-save-powered-dock); the two archive formats are distinct. Before either workflow, read [Setup and Recovery](SETUP_AND_RECOVERY.md) and back up the whole Rhythm card. The real powered-dock acceptance steps remain [owner bench checks](BENCH_SESSION.md).

## Panel map

**FM-1**

| Control | What it does in CircuitBuddy |
| --- | --- |
| **KNOB 1 / KNOB 2** (K1, K2) | The two values on the knob strip at the bottom of every page, K1 on the left, K2 on the right: trim In/Out, Loop in/out, Cutoff/Resonance, Scan, chorus Mode/Tone, Chord quality/voicing, FM ratio/depth |
| **SELECT** (encoder) | Turn through lists: files, engines, destination pad |
| **SEL** | The page's main choice: assign, load, Trim ↔ Loop, Mono ↔ Poly, Chord strum, FM feedback, confirm a save |
| **SAVE** | Sample editor: save the trim or loop to a pad. Resample: save the take to the SD card |
| **PLAY** | Preview or hear. In the sample editor, **hold** it while turning K1/K2 for fine moves |
| **REC** | Resample: start/stop a take. Phrase grid: arm the lane |
| **ARP** | Bass: Off → Up → Down → Up/down, in sixteenths |
| **EDIT** | Open the sample browser (in the editor: choose a replacement file) |
| **SEQ** | Back / cancel |
| **HOME** | WTS synth page |
| **FX** | On native WTS, opens chorus. In the Buddy Grid browser rehearsal, opens effects for the selected instrument. |
| **OCT− / OCT+** | Keyboard octave |
| **GLO** (alone) | Phone display on/off |
| **ENV** | On the FM page, a short tap steps the modulator decay; **hold ~1.2 s** to switch the FM-1's USB port to host mode, for a direct Rhythm connection, and back |

**Circuit Rhythm** (with the bridge following the project)

| Control | What it does |
| --- | --- |
| **Sample** view, **1** | The drum kit |
| **Sample** view, **2** | WTS on the FM-1 |
| **Sample** view, **3–8** | Engine slots: Drum kit, WTS, Resample, Bass, Chord or FM. Hold the number and turn **Start** (or ▲/▼) to change the engine; release to apply. The slot keeps its notes |
| **Note** view pads | Play the selected track; the FM-1 shows its waveform |
| **Play**, **Record** | Transport and record, shared with the FM-1 pages |

## 1 · Open the song

1. Wire as in the manual's "Set up the pair": both boxes on laptop USB, FM-1 out → Rhythm Sample In, headphones on the Rhythm.
2. Open the [bridge](http://127.0.0.1:8716/rhythm-samples.html) and click **Connect FM-1 bridge**. *(laptop)*
3. On the Rhythm, open **06_PACK**, project **6** (Buddy Grid, the practice copy of Buddy Backbeat) and press **Play**. The kick lands on steps 1, 9 and 11, the snare on 5 and 13.

## 2 · See a drum

4. Stop the transport. In **Note** view, tap the kick pad. The FM-1 shows the **Kit** page ([01-kit](../design/system/screens/01-kit.png)): eight pads in their colours, the kick's name and its waveform.

**Try WTS and kit effects over the beat (browser).** Open Buddy Backbeat in the [shipped Buddy Grid rehearsal](BUDDY_PLAY.md#play-buddy-backbeat-with-the-shipped-rhythm-module) with WTS on track 2. Press **Play**.

1. Tap **Sample**, release it, then tap **2**. Play an FM-1 key to hear WTS over the kick and snare.
2. Tap **FX** on either panel with Shift released. Look for **WTS** and **Track 2** on the FM-1, with **Juno chorus** selected. Hold a key and compare chorus on and off.
3. With the Rhythm still in Sample view, tap **1** for the kit and press **FX** again. On the starting kit the FM-1 shows **KIT FX · TRACK 1** and **Kick**. Turn FM-1 **K1** to add Drive to the kick while the snare plays. [Knobs and screen labels](USER_MANUAL.md#switch-between-wts-and-kit-effects-in-the-browser)

## 3 · Find the attack

5. On the Rhythm, press **Sample**, select the kit and tap the kick's row **outside the finger corner**. The FM-1 opens the sample editor, **Sample · Trim** ([02-trim](../design/system/screens/02-trim.png)). Wait for the audition copy to load. *(laptop sends the audio)*
6. Hold any FM-1 key and turn **K1**. The In time in ms and the blue bracket move together; you hear the change while the key is held.
7. Hold **PLAY** too for fine moves. **FINE** appears at the top.

## 4 · Set a loop

8. Press **SEL** for **Sample · Loop** ([03-loop](../design/system/screens/03-loop.png)). **K1/K2** now move the violet flags, and the shaded area is what sustains while you hold a key.

## 5 · Save it to a pad

9. Press **SAVE** ([04-save](../design/system/screens/04-save.png)). Turn **SELECT** to a **different** pad. The screen names the sound it replaces.
10. Press **SEL** to write. The bridge builds a new WAV on the card, verifies it and assigns it; the original file stays. **SEQ** cancels instead. *(laptop writes the card)*
11. Note that in Loop mode Save keeps only the loop region. Trim mode keeps the attack.

## 6 · Add a Bass part

12. On the Rhythm, in **Sample** view, hold **4** and turn **Start** until the FM-1 shows **Bass** on the engine page ([09-engines](../design/system/screens/09-engines.png)). Release to assign.
13. The **Bass** page ([07-bass](../design/system/screens/07-bass.png)) opens in **Mono**. Press **SEL** for **Poly** (up to four notes). **K1** sets Cutoff, **K2** Resonance.
14. Press **ARP** until it reads **Up · 1/16**. Hold a chord: it arpeggiates with the Rhythm's clock. Play it on the FM-1 keys or on the Rhythm's pads: in **Sample** view track **4** shows a two-octave keyboard, two octaves below the FM-1 keys, and **Up/Down** shifts it.

## 7 · Add a Chord part

15. On the Rhythm, in **Sample** view, hold **5** and turn **Start** until the FM-1 shows **Chord** on the engine page ([09-engines](../design/system/screens/09-engines.png)). Release to assign. Chord plays on tracks 3–8, just like Bass.
16. Hold any key: the whole chord sounds on that root. **K1** sets the quality (Maj, Min, 7, Maj7, Min7, Sus2, Sus4, Dim, Aug, Add9), **K2** the voicing (Close, Open, Drop 2, Wide) and **SEL** the strum (Off, Fast up, Slow up, Slow down). The page names the chord, for example **C Maj7**. Hold up to three keys at once; you can use the FM-1 keys or the Rhythm's pads, which in **Sample** view show the same keyboard two octaves lower, with **Up/Down** to shift. Details in [CHORD_ENGINE.md](CHORD_ENGINE.md).
17. Record a phrase on the Chord track the same way as step 21, but hold **Sample** and tap **5** for the phrase grid.

## 8 · Add an FM part

18. On the Rhythm, in **Sample** view, hold a free track **3–8** (here **6**) and turn **Start** until the FM-1 shows **FM** (engine type 6) on the engine page ([09-engines](../design/system/screens/09-engines.png)). Release to assign. FM plays on tracks 3–8, like Bass and Chord.
19. Hold any key: the attack is bright and the tail thins to a sine. **K1** sets the ratio (×1/2, ×1, ×3/2, ×2, ×3, ×4, ×5, ×7) and **K2** the depth (0 is a pure sine, 64 an electric piano, 127 metallic). **SEL** steps the feedback, and a short tap of **ENV** steps the decay — 0 for a plucked tine, 127 to stay bright for seconds; hold **ENV** longer and the FM-1 switches its USB port to host mode instead. Play it on the FM-1 keys or on the Rhythm's pads, which in **Sample** view show the same keyboard two octaves lower, with **Up/Down** to shift. Details in [FM_ENGINE.md](FM_ENGINE.md).
20. Record a phrase on the FM track as for Chord (step 17), but hold **Sample** and tap **6** for the phrase grid, then **Record + Play**.

## 9 · Record a phrase over the beat

21. Open the phrase grid ([08-roll](../design/system/screens/08-roll.png)): on the Rhythm, hold **Sample** and tap **4**, then release both. Press **Record** to arm the Bass lane and **Play** to start; or **Record + Play** to start on your first note. The two-bar drums keep repeating while you play eight bars. To stack a chord, tap two rows in one column; to lengthen a note, hold it and turn **Length**. Details: [SEQUENCER_GESTURES.md](SEQUENCER_GESTURES.md).
22. The bar strip at the bottom shows where you are. Recorded bars turn red; held notes show their length, and each attack has a white edge.

## 10 · Save the song

23. Stop recording and transport. **Choose the route you used to play the song.** The following numbered steps describe the bridge-assisted session. For a powered dock, first save and verify any assigned Resample WAV (on its audio page, SAVE, choose slot, SAVE again). Then press Buddy Grid **Save** on the Rhythm or FM-1 **SAVE** on the eligible engine/roll page. Wait for **Parts saved to Rhythm**, then save native edits on the ordinary panel with native **Save** twice. Reopen the same confirmed pack/project and select the Buddy track/kit while stopped to recall the parts. [Standalone Save and backup details](BENCH_ONE_CARD_SAVE.md#standalone-rhythm-save-powered-dock).
24. With the updated Buddy Grid and the bridge following this project, press **Save** once on the Rhythm. When the native panel returns, wait for **Verified Buddy archive** and the filename in the bridge. The archive uses one free SD sample slot for the Buddy kit assignments and sequenced hits, plus the Organ patch, notes, gates and Rotor automation. Keep the referenced samples in the pack. [Build and bench guide](BENCH_ONE_CARD_SAVE.md#physical-buddy-grid-save-gesture-owner-bench)
25. If you also changed steps or settings in the Rhythm's native project, press native **Save** twice and wait for saving to finish. The archive confirmation covers only the Buddy data. If the bridge was disconnected, reconnect it and save the Buddy archive again before restarting.
26. **Earlier Buddy Grid module only:** Return to the native panel, save any native edits there, then click **Save full phrase to empty SD sample slot** in the bridge to archive the Buddy parts.
27. To reopen the bridge archive after a cold start, restart both boxes normally, reopen the same pack and project, reconnect the bridge and choose **Load latest SD phrase**. This reads the bridge archive, not the standalone CB Parts file. Listen for the assigned samples and the Organ gates and Rotor sweep; verify any native edits separately.

## When something goes wrong

- **No waveform on the FM-1:** check that the bridge page is open and following the project; reconnect it after changing packs.
- **Stuck note:** press **SEQ**, then stop and start the transport.
- **The FM-1 won't start after an install:** see [SETUP_AND_RECOVERY.md](SETUP_AND_RECOVERY.md), "Roll back the FM-1".
