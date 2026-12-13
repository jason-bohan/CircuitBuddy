# Play Formant over Buddy Backbeat on a spare card

This rehearsal tests the Rhythm's native synth on track 8. Listen at the Rhythm headphones and use its own pads for the first pass. That lets you check the engine and the saved sound before adding the FM-1 keyboard or the CircuitBuddy bridge.

## Prepare the spare

1. Use an empty, Rhythm-compatible microSD. Keep the performance card aside. On the bench laptop, extract `build/formant-rehearsal/Buddy-Backbeat-Formant-spare.zip` onto the **spare**. Its root should contain `engines/formant.dse` and `Rhythm/00_Buddy/engine.cfg` alongside the pack's sample and project folders. An extra enclosing folder will hide the pack from the Rhythm.
2. With the Rhythm powered off, insert the spare and power on. On the native panel hold **Shift** and press **Projects**. Select the first SD pack (second pad on the top row, after the internal pack) and press **Play** to load it. Wait for loading to finish.
3. Press **Projects** and select the first project pad for **Buddy Backbeat**. Press **Play** if needed. Listen for the repeating kick and snare. Leave **Record** off.

The ZIP is a private laptop artifact. It contains one project and 80 WAVs. All 83 original pack files matched the backup byte for byte after extraction. The only additions were the pack's one-line engine choice and the 13,037-byte Formant engine. It passed Arrhythmia's static check for build 7474. Native track 8 becomes the synth in this pack. The original project still stores `07_PCM.wav` as its base sample assignment.

To reproduce the bench layout on another laptop, copy the backup's entire `Rhythm/00_Buddy` folder into an empty staging folder under `Rhythm/`. Put the SDK's `web/engines/formant.dse` in `engines/` at the staging root. Write `formant.dse` on one ASCII line in the staged pack's `engine.cfg`. Run the [pack inspector](../tools/check_engine_pack.py) on the staged pack with the SDK engine, `--sdk` pointing to the SDK checkout, and `--build 7474`. Look for both “matches candidate” and “static checks passed.”

## Play and recall

| Check | Action on the Rhythm | What to listen or look for |
|---|---|---|
| Engine loaded | Press numbered **8**, then **Sample**. Use the page arrows to reach page 2. Tap row 3, pad 1 (**Choir Ah**), then row 4, pad 2 (**Robot**, sound 10). | Both pads audition different synth sounds. Hearing the original track-8 sample is a failed load. |
| Voices and vowel | Select **Note**. While the beat loops, hold three different playable pitches. Turn macro **1** slowly, then release one note while holding the other two. | The chord changes vowel. Two pitches keep sounding after the release, and the kick and snare continue. |
| Project recall | With **Robot** still selected, stop playback and use the native **Save** procedure (press **Save**, confirm the same project slot with **Save**). Wait for saving to finish. Power-cycle with the spare inserted. Reopen the same pack and project. Play the same chord in **Note** before touching a sound pad. | The recalled chord has the Robot timbre. In **Sample**, page 2, the selected sound is still row 4, pad 2. Start playback and check the beat again. |

If track 8 still plays a sample, first check that `engine.cfg` is directly inside `Rhythm/00_Buddy` and contains `formant.dse`. Reload the pack. If it repeats, capture Arrhythmia's read-only `card engstatus` report (host build, pack-load result, published engine and any refusal) before changing the spare. The three listening and recall checks above are pending hardware verification. CircuitBuddy slot routing from the FM-1 is a separate check.

To return to the normal rig, stop playback, turn the Rhythm off, replace the spare with the performance card, and load Buddy Backbeat as usual.

The pad map, sound names, macro assignments and four-voice limit come from the [Arrhythmia engine guide](https://github.com/llcoolkm/arrhythmia/blob/9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30/docs/user/engines.md). The host's selection and fallback rules are in the [track 8 guide](https://github.com/llcoolkm/arrhythmia/blob/9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30/docs/user/synth.md).
