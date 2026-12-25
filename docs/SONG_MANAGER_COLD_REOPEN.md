# Song Manager · SM8 cold reopen and interrupted SAVE rehearsal

Part of [SM8 #1017](https://github.com/jason-bohan/CircuitBuddy/issues/1017) and [Song Manager #1009](https://github.com/jason-bohan/CircuitBuddy/issues/1009). Test: [`tests/linked/test_song_manager_cold_reopen.py`](../tests/linked/test_song_manager_cold_reopen.py).

## What it checks

One combined run on the compiled FM-1 host as the hub, with the shipped Buddy Grid module and a synthetic card holding two packs. Both packs have a project with the **same title in the same slot with the same native bytes**, but each has its own Buddy rack, parts and take. The test goes through what is on main: the Songs guide and its **SEL Open** ([SONG_OPEN.md](SONG_OPEN.md)), the pack-switch beacon check (#1166) and the shipped Parts writer behind the Rhythm's own Save.

| Case | What happens | Expected evidence |
| --- | --- | --- |
| Save, then cold reopen by name | Cold Open B, add a note, Rhythm Save, power the FM-1 off, then Open B → A → B by name | Open reads only B's parts and take and writes nothing. SAVE writes one new generation beside B's previous one, skips the free slot the native project points at (the #1162 guard), and leaves Pack A alone. After the power cycle each Open reads that pack's newest generation: B 9 notes, A 2 notes. No Program Change or transport is sent |
| Interrupted SAVE (data stream) | Power lost while the parts file streams | Nothing new is listed, the FM-1 never says **Parts saved to Rhythm**, and cold Open B gets the previous revision (8 notes) |
| Interrupted SAVE (before rename) | Power lost after the CRC, before the rename commits | Same as above |
| Unreadable new revision | The new generation is listed but fails its read checksum | Open shows **Read failed checksum**, loads the previous generation and its take |
| Changed take, K2 All skipped | The take's bytes change after the guide match; the optional scan never checked them | Parts load; the take is refused by CRC; **Saved take missing/changed - choose WAV** shows, and the Open never ends on a plain **Song opened**; the clip stays empty |
| Delayed take | The take's read is slow | The clip stays empty until it verifies, then **Saved take recalled** |
| Project change during Open | The owner loads another project while Open reads B's parts | B is not applied, no take is read, the Open ends **Project changed - song not opened** |
| Replug after the match | USB replug between the match and SEL (as when the Rhythm is power-cycled for a card swap) | The guide is retired; SEL reads nothing |

The test records every FM-1 status line (a test-only probe added to its own copy of the firmware), so the expected text above is checked, not guessed.

    python -B -m unittest discover -s tests/linked -p test_song_manager_cold_reopen.py

It takes about 90 seconds here.

## Known gap it shows

**Song opened** appears when the parts finish loading, before the take is checked. When the take is slow or changed, the player briefly sees **Song opened** and then the take line. The last line is right, but the cue is early. This was reported on [#1016](https://github.com/jason-bohan/CircuitBuddy/issues/1016) and is being fixed in [#1170](https://github.com/jason-bohan/CircuitBuddy/pull/1170), which holds **Song opened** until every take passes and otherwise ends on **Song opened - 1 take needs WAV**. The test accepts both the old and the new wording and checks which lines appear, not their order.

## What it doesn't cover

- **Simulated only.** The synthetic card commits a file only at rename, with verified bytes. "Power lost" here is the FM-1 and its RAM going away mid-transfer. What a real SD card holds after a cut during the Rhythm's own write is not known.
- **No native SAVE.** The Rhythm's own project save is not exercised. Nothing here proves the native project's patterns, mixer or FX were restored (**Whole restore unverified** stays).
- **No joined Parts + Knobs SAVE.** That writer isn't finished yet (#1014). Knobs files and the native-reference slot guard are left to their own tests.
- **Physical checks wait for the owner.** On disposable, backed-up media: save, power-cycle and reopen by name on two packs with the same title, and pull power during a Parts SAVE. They belong in the owner's powered-dock session; bench rows for them are left to whoever holds [BENCH_SESSION.md](BENCH_SESSION.md).
