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

The FM-1 shows **Opening song**, then **Song opened**, **Song opened - no parts** or **Song opened - no Buddy parts** (no `CB Parts` file in that project). A failure keeps the recall's own message (for example **Parts file unreadable**).

A full match means every line on the result screen agrees: **Owner confirmed**, **Reported pack / slot match**, **Saved file CRC matches** and, if the optional K2 All scan ran, every native PCM, archive and take CRC matches. **Saved file CRC changed**, **Song file names differ**, any differing PCM, archive or take, or a reference that wasn't checked keeps **Open blocked**.

## What it doesn't do

- It sends nothing to the Rhythm: no Program Change, Start, Stop or card write. The project change is still the owner's, on the Rhythm, as the guide describes.
- It is not an applied-state proof. The result screen keeps **Whole restore unverified**: the native project's own contents (patterns, mixer, FX) are whatever the Rhythm loaded.
- It is the existing recall path, run now instead of later. That path keeps its guards: stopped transport (a Start before the read waits until Stop, then the Open finishes), the bound pack and project (a new applied notice or pack change before the read ends the Open with **Project changed - song not opened**), CRC and the backup generation.
- If no recall is waiting (the project was already recalled and nothing changed since), Open keeps the parts in RAM, including unsaved edits, and says **Song open - parts kept**.
- Buddy Play knob files (`CB Knobs`, with `08blunt.mod`) still load on PRESETS, as before.
- It is the legacy manual-selection route, not the manifest-based SM6 handoff in [SONG_BROWSER.md](SONG_BROWSER.md).

## Test

`test_hub_song_open.py` runs on the compiled FM-1 host as the hub, with the shipped Buddy Grid module and two packs holding the same native title, slot and bytes but different racks, parts and takes:

- **Cold Open:** no Buddy track has been in front, so only SEL Open can start the recall. Pack B's parts file and take are read once each, the rack and part count are B's, and no Program Change, transport or write is sent. Then back to pack A (A → B → A) gives A's.
- Leaving the guide with HOME keeps the old deferred recall: nothing is read until a Buddy track comes to the front.
- A new applied notice after the match: SEL reads nothing of B.
- Start right after SEL: nothing loads while playing; after Stop the Open finishes.

    python -B -m unittest discover -s tests/linked -p test_hub_song_open.py

## Bench

Bench row 1.57 in [BENCH_SESSION.md](BENCH_SESSION.md).
