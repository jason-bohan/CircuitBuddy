# Song Manager · SM7 one-step Open after the manual guide

Part of [SM7 #1016](https://github.com/jason-bohan/CircuitBuddy/issues/1016) and [Song Manager #1009](https://github.com/jason-bohan/CircuitBuddy/issues/1009). Code: [`firmware/song-open.h`](../firmware/song-open.h). Test: [`tests/linked/test_hub_song_open.py`](../tests/linked/test_hub_song_open.py).

## What it does

The FM-1's [manual guide](SONG_SELECTION.md#native-fm-1-guide-for-a-legacy-saved-project) walks the player through choosing a saved project on the Rhythm by hand and ends on a result screen. Before this, the screen always said **Open blocked**: the player left Songs and then had to bring a Buddy track (Tracks 2-8) or the Kit to the front before the Buddy rack, parts and takes for that project came back.

Now, when the result is a full match, the footer says **SEL Open**.

![The guide's result screen with every line matching and SEL Open in the footer](song-open-match.png)
 SEL leaves Songs and recalls, at once and for exactly the pack and project the guide checked:

- the Buddy rack (each Tracks 2-8 engine and its patch),
- the recorded parts (Verse and Fill) and the kit layout,
- then the Resample takes the parts file names, each checked against its saved size and CRC.

The FM-1 shows **Opening song**, then **Opening song - checking takes** while the takes the parts file names are read and checked, then **Song opened**, **Song opened - no parts** or **Song opened - no Buddy parts** (no `CB Parts` file in that project). **Song opened** never shows before every take has passed its size and CRC check (an early cue was found by the cold-reopen rehearsal, PR 1168). A take that fails its check stays empty and the last line is **Song opened - 1 take needs WAV**. A parts failure keeps the recall's own message (for example **Parts file unreadable**).

**Buddy Play knobs.** With Buddy Play tracks chosen in `08blunt.mod`, the Rhythm's project notice puts away the old project's knobs, and before this the player had to turn PRESETS to get the new project's `CB Knobs` file. Open now starts that same preset find itself (as choosing tracks does), so the opened project's knobs are read and sent without a PRESETS turn. The FM-1 shows **Opening song - loading knobs** until they're in, and only then the last line above. If Buddy Play can't load them (tracks deselected, or no answer within 10 s), the last line is **Song opened - knobs not loaded** and Buddy Play keeps its own message.

A full match means every line on the result screen agrees: **Owner confirmed**, **Reported pack / slot match**, **Saved file CRC matches**, every sample slot the project plays has a sample file on the card (as Inspect listed it), and, if the optional K2 All scan ran, every native PCM, archive and take CRC matches. **Saved file CRC changed**, **Song file names differ**, any differing PCM, archive or take, or a reference that wasn't checked leads to **What differs** below instead. A failed K2 All scan retains its failed-slot receipt through the guide (such as **PCM 7 check failed**), but never supplies a verified CRC baseline. Reinspect and run K2 All again after repairing media, or explicitly choose Open anyway.

## Load on Rhythm

Jason chose (2026-12-25) that Open brings back the Rhythm's own project too: its patterns, samples and mixer, not just the Buddy side. The stock Rhythm already loads a saved project when it receives a Program Change on channel 16: 0-63 loads that slot at once, 64-127 queues it ([Circuit Rhythm programmer's reference v5.2](https://fael-downloads-prod.focusrite.com/customer/prod/downloads/circuit_rhythm_programmer_s_reference_guide_v5_2.pdf)). It needs Program Change Rx on (Setup, Shift + Save, pad 29; on by default).

On the guide's project step the owner now only has to pick the pack. The second line says **Or SEL: FM-1 loads it** and the footer **SEL Load on Rhythm**:

1. SEL arms the load. The line turns to **Unsaved Rhythm edits lost: SEL** and the footer to **SEL Load now**, because loading a project drops whatever was not saved on the Rhythm, as any project change there does. Leaving the guide, a pack change, or any new project notice meanwhile (the owner selecting a project by hand, a queued request) drops the armed load, so a later SEL starts over; on the song's own project SEL is **SEL Confirm**, as before, and nothing is reloaded.
2. The second SEL sends the instant Program Change for the song's slot, once, while the Rhythm is stopped. The FM-1 first waits up to 1.5 s for a Buddy Grid `AF 67` value as the baseline, so the load can be told apart from the state before it. Then it asks the Rhythm for its settings and sends only if that fresh reply names the guide's pack: the Program Change names a slot, never a pack, and the owner may have switched packs on the Rhythm since the pack step without the FM-1 seeing it (Pacdot's review). A different pack, no reply, or a new project notice meanwhile sends nothing.
3. The request proves nothing by itself. The load counts only when Buddy Grid (open on the Rhythm) reports it: an `AF 67` value that changed from the baseline **and** names the song's slot. A Program Change from the Rhythm is not taken as proof, since the Renode 7474 sent none back; without Buddy Grid nothing confirms, and the owner selects by hand. Then the guide goes on as if the owner had confirmed: it re-reads the saved file, checks it, and ends on the result screen with **SEL Open** as above. On the Renode 7474 the load count moved for every Program Change, also for loads the Rhythm rejected, while the slot moved only when a load succeeded; so a count change that still names the old slot is not taken as the load.
   If the Rhythm already reports the song's slot, the Program Change is a reload, which can't be told from a rejected request. The FM-1 says **Reload sent - check Rhythm, SEL** and the owner confirms with **SEL Confirm**.
4. With no report within 3 s the FM-1 says **No load seen - Program Change Rx?** and stays on the project step, where the owner can turn Rx on and try again, or select the project by hand.

The pack is still the owner's: the stock Rhythm has no documented MIDI pack select. A song in another pack needs Shift + Projects on the Rhythm first, as the guide's pack step says. Nothing is written to the card.

[`test_hub_song_load.py`](../tests/linked/test_hub_song_load.py) runs this on the compiled hub with the shipped Buddy Grid module and the stand-in's Program Change Rx model: the Rhythm plays slot 2 in pack A, the owner picks pack B, and two SELs send exactly one `CF 05`; the stand-in loads it, Buddy Grid's load count confirms it, the guide matches and SEL Open restores B's rack, parts and take, with no transport or write. The send comes straight after a fresh settings query; a pack switched on the Rhythm after the arm sends nothing; a low Program Change after a rejected load confirms nothing; with Rx off nothing loads and the guide stays on the project step without a recheck; a project notice while armed drops the armed load and sends nothing.

    python -B -m unittest discover -s tests/linked -p test_hub_song_load.py

**Renode 7474 (2026-12-25, chips thread, scratch cards only).** Stopped, an incoming channel 16 Program Change moved Arrhythmia's load count within 20 ms every time, and a queued one (64+) applied at once. On the unmodified card, Program Change 10 moved the stock slot word to 10, and a same-slot reload put an unsaved T1 Level edit back to its saved value. Loads of hand-edited or renamed sessions, and any load with a second pack on the card, were rejected: the count moved, the slot word and the project stayed. That stage keeps the unit's NOR flash blank in memory, and projects may load from NOR rather than the card's `Sessions` folder, so whether the right contents arrive on a real unit is still bench row 1.57b. The Rhythm sent no Program Change back, only 16 CCs on channel 16. Bank Select (CC 0 on channel 16) did not switch packs.

`test_hub_song_load.py` also covers a rejected load (the count moves, the slot stays: no confirmation, no recheck) and a reload of the slot already reported (the owner confirms).

## What differs

When the result isn't a full match, the footer says **SEL What differs** instead. SEL (or EDIT) replaces the result lines with a list of what didn't match, from the guide's own recheck:

- **Saved project file changed** (the native project's CRC changed since Inspect),
- **PCM N missing** for each sample slot the project plays that has no file on the card, **PCM N not audio** when that slot holds a Parts/Knobs archive or other non-sample file, and **Unknown sample references** for sample changes Inspect can't read (missing media, #1016; these were already missing at Inspect, so no recheck could see them change),
- **Sample / archive names changed** (a referenced sample or a Parts/Knobs archive was renamed, moved, added or removed; the directory check can't say which),
- **PCM N changed** for each native sample slot whose bytes differ (the same raw slot numbers as Inspect),
- **Archive slot N changed** for each Parts/Knobs archive whose bytes differ,
- **Takes differ: N**, or **Take references unchecked** when a take couldn't be checked.

Up to four lines show, then **+N more**. The last line suggests the fix: **Put the sample back, re-inspect** when a sample is missing, otherwise **Restore from backup, re-inspect**. EDIT goes back to the result. Nothing is repaired or written.

**Open anyway** (Jason's choice, 2026-12-25): SEL on the list opens the song as above even though something differs, and ends with **Song opened - N items differ**. It is the same recall with the same guards, so a take whose size or CRC changed still comes back empty instead of playing other audio, and a changed Rhythm sample is the Rhythm's own file (Open can only report it). If the guide's project is no longer current (a new applied notice, playback, a pack change), SEL says **Project changed - inspect again** and the footer shows **Open blocked**.

![What differs, listing two changed samples](song-open-differs.png)

## What it doesn't do

- Open itself sends nothing to the Rhythm: no Program Change, Start, Stop or card write. The only Program Change is the guide's **Load on Rhythm** above, after the owner's two SELs; otherwise the project change is the owner's, on the Rhythm, as the guide describes.
- It is not an applied-state proof. The result screen keeps **Whole restore unverified**: the native project's own contents (patterns, mixer, FX) are whatever the Rhythm loaded.
- It is the existing recall path, run now instead of later. That path keeps its guards: stopped transport (a Start before the read waits until Stop, then the Open finishes), the bound pack and project (a new applied notice or pack change before the read ends the Open with **Project changed - song not opened**), CRC and the backup generation.
- If no recall is waiting (the project was already recalled and nothing changed since), Open keeps the parts in RAM, including unsaved edits, and says **Song open - parts kept**.
- It is the legacy manual-selection route, not the manifest-based SM6 handoff in [SONG_BROWSER.md](SONG_BROWSER.md).

## Test

`test_hub_song_open.py` runs on the compiled FM-1 host as the hub, with the shipped Buddy Grid module and two packs holding the same native title, slot and bytes but different racks, parts and takes:

- **Cold Open:** no Buddy track has been in front, so only SEL Open can start the recall. Pack B's parts file and take are read once each, the rack and part count are B's, and no Program Change, transport or write is sent. Then back to pack A (A → B → A) gives A's.
- Leaving the guide with HOME keeps the old deferred recall: nothing is read until a Buddy track comes to the front.
- A new applied notice after the match: SEL reads nothing of B.
- Start right after SEL: nothing loads while playing; after Stop the Open finishes.
- Song opened waits for the take: with the take's read held back, the parts are already restored and the line says **Opening song - checking takes**; once the read lands it says **Song opened**. A take changed on the card (no K2 All scan) ends with **Song opened - 1 take needs WAV**.
- What differs: two samples changed between selection and recheck are listed as PCM 7 and PCM 99, and the first SEL only shows the list; a changed saved project is named; a clean match lists nothing.
- Missing media: pack B's project plays sample slot 120, which has no file. The guide still matches, but What differs lists **PCM 120 missing**; the second SEL opens B's parts anyway and ends with **Song opened - 1 item differs**.
- Open anyway: with a complete K2 All scan, pack B's take changes after the owner's selection; the list says **Takes differ: 1**; the second SEL restores B's rack and parts, and the changed take stays empty. No Program Change, transport or write.

    python -B -m unittest discover -s tests/linked -p test_hub_song_open.py

[`test_buddy_play_song_open.py`](../tests/linked/test_buddy_play_song_open.py) runs the same Open on the shipped `08blunt.mod` with Buddy Play tracks chosen and two projects in one pack whose `CB Knobs` files hold different Cutoff values. After the guide's match on project 6 (the notice has already put away project 5's knobs), SEL says **Opening song - loading knobs**, reads project 6's knob file, sends its Cutoff and ends ready to play, with no PRESETS turn and no write.

## Warm reopen (SM8, #1017)

[`test_song_manager_warm_reopen.py`](../tests/linked/test_song_manager_warm_reopen.py) keeps the FM-1 powered between steps (the cold cases are in `test_song_manager_cold_reopen.py`):

- **Warm A → B → A with a changed take:** A's take changes on the card while B is open. Back on A, A's rack and parts return, the take stays empty (B's take never stands in), and the last line is **Song opened - 1 take needs WAV**.
- **Open after an interrupted SAVE, no power cycle:** B is open with an unsaved note, and the SAVE's data stream is cut. The FM-1 never says saved and keeps the note; the card lists only B's previous generation. The owner's same-slot reload on the Rhythm (seen here through its Program Change) drops the unsaved note, as any project reload does, and Open brings back B's previous revision. Open writes nothing.

## Previous version (SM5, #1014)

Each project keeps its two newest Parts saves on the card (`CB Parts PP-GGGG`). Open reads the newest, and the older one only when the newest can't be read. To go back on purpose:

1. Run the guide to a clean result (the footer says **SEL Open**).
2. Press **EDIT**. The footer says **EDIT Newest** and **SEL Open previous**. EDIT again goes back to the newest.
3. Press **SEL**. With Buddy Play tracks selected, the FM-1 asks **Replace parts and recall knobs?** Otherwise it says **Parts in RAM will be replaced**. The footer says **SEL Replace parts**. HOME or SEQ leaves without changing anything.
4. Press **SEL** again. The FM-1 recalls the older save: rack, parts, kit layout, then its CRC-checked takes. Wait for **Previous version opened** or a warning about missing takes or knobs.

- With only one save, it says **No previous version - nothing changed** and reads nothing.
- With two saves of the same generation, saves not clearly ordered, or more than two parts files for the project (SAVE keeps two), no single save is provably the previous one: it says **Saves not ordered - nothing changed** and reads nothing. Order across 9999 → 0001 is kept.
- If the older save can't be read, it says **Previous version unreadable**. It never loads the newest instead. The parts in RAM are cleared, as for any unreadable parts file, so SAVE the newest first if you want to keep your edits.
- Only on a clean result: What differs has no Open previous.
- With Buddy Play tracks selected and Knobs files listed, the FM-1 checks the files again, even if the newest settings are already playing. It recalls a version 3 record only when the saved Parts size and CRC match the older archive and the saved Rhythm CRC matches the guide's project. File slots and generation numbers can differ. After an interrupted SAVE, the only Knobs file left may be the one that matches.
- **Previous parts - knobs not restored** means the older Parts opened but no matching Knobs could be applied. Check the Buddy Play track selection and the native project. Unreadable files, older formats without a native checksum and mismatched records cannot prove a match. A failed search on an active route can leave Buddy Play at defaults. If a take also failed, the FM-1 says **Previous parts - check WAVs and knobs**.
- This command leaves the Rhythm project itself as it is. It cannot recover an older native project that was overwritten.
- Nothing is written. The next SAVE uses the usual [backup protection](SONG_JOINED_SAVE.md). After an interrupted SAVE, that can protect the older paired Parts file.

[`test_song_open_previous.py`](../tests/linked/test_song_open_previous.py) gives pack B a second, newer save (Track 4's depth 77 against 91). Open reads generation 2. Previous reads generation 1 and its take, and restores depth 91 and 8 notes. EDIT twice goes back to the newest. Pack A, with one save, reads nothing. Two saves both of generation 1, or a third parts file, read nothing either, and 9999 → 0001 still reads 9999 as the older. A cut-short older save says unreadable and never reads generation 2.

## Parts and Knobs saved together (SM5, #1014)

Jason found this on the bench: he interrupted a SAVE after the new Parts file was written but before the new Knobs file. A cold Open then loaded the new notes with the old knobs and said **Song opened**. Jason chose (2026-12-25) to keep a record inside the Knobs file rather than in a separate marker file.

- The FM-1 now writes knob files as **version 2** of the `cbks` chunk (format in [`buddy-play-knob-file.h`](../firmware/buddy-play-knob-file.h)). A 12-byte record after the generation names the Parts file the knobs were saved with: a paired flag, its slot and generation, and its whole-file size and CRC-32. It's the Parts file last read or verified-written for that project. In a joined SAVE that's the one written just before, so the knob file, as the last write, is the commit point of that revision.
- Open compares the record with the Parts file it just opened, by size and CRC. A byte-for-byte copy to other slots (Save As, Duplicate) still pairs. With Buddy Play knobs loaded, the last line is:
  - **Song opened** when they match,
  - **Song opened - knobs from an earlier save** when the knob file names other Parts. This covers an interrupted SAVE, a newest knob file that no longer reads, and a Rhythm Save that wrote Parts alone after the knobs were saved. Open never silently drops the newest notes. **Open previous version** above loads the older Parts save when the knobs belong to it.
  - **Song opened - knobs not paired** for a version 1 knob file, saved before the record existed.
  - **Song opened - Rhythm project changed since save** when Parts and Knobs match but the Rhythm project the guide read isn't the one the SAVE recorded: the pattern was edited and saved in the same slot afterwards (Pacdot's case on #1014). Jason chose (2026-12-26) to record the project's checksum rather than always warn.
  - **Song opened - Rhythm project not verified** for a version 2 knob file, which records no project checksum.
  - **Song opened - knobs not verified** when the project's knob file didn't read, so default knobs are playing. A project with no knob file at all still opens plainly.
  - **Song opened - knobs not checked** when no Buddy Play track is chosen, so Open loaded no knobs, but the project has a knob file. Choose the Buddy Play track and open the song again to check it.
- A retry after an interrupted SAVE keeps the last complete revision. When the knob file loaded (or just written) names the older of the two Parts saves, Parts SAVE overwrites the newer one, which no knob file names, instead of rotating over the older. Two interrupted SAVEs in a row still leave the last complete Parts and Knobs on the card (Pacdot's case on #1014).
- Since version 3 (what the FM-1 writes now), the record is 16 bytes: the same 12, then the standard CRC-32 of the saved Rhythm project file, which the knob SAVE reads once just before it writes (flags bit 1). If that read fails the knob file isn't written, and a joined SAVE ends as **Parts saved; knobs unverified**. A joined SAVE from the Songs detail also freezes the project checksum it inspected: if the Rhythm project was saved again before the knobs, they aren't committed under it, and the SAVE ends as **Parts saved; Rhythm project changed**. Inspect again and SAVE to save both.
- A knob load outside Open (PRESETS) says **Knobs from an earlier save** in place of **Saved knobs loaded** when the record names other Parts.
- Version 1 files still read everywhere. The Song Manager's offline evidence ([`song-file-evidence.js`](../web/song-file-evidence.js)) and the FM-1's Buddy copy accept both versions.

[`test_song_open_pairing.py`](../tests/linked/test_song_open_pairing.py) opens project B through the guide on the Buddy Play rig. It checks that a matching pair opens plainly, that Jason's interrupted case and a newest knob file that fails its CRC are both flagged, that a version 1 knob file is not paired, that a copy in other slots still pairs, that a Rhythm project edited after the SAVE is flagged, and that a version 2 file can't vouch for the Rhythm project. [`test_hub_joined_save_preflight.py`](../tests/linked/test_hub_joined_save_preflight.py) checks that a joined SAVE's knob file names the Parts file just written.

## Bench

Bench row 1.57 in [BENCH_SESSION.md](BENCH_SESSION.md).
