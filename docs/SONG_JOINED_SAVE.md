# Song Manager · joined Buddy SAVE: one reference scan, both slots first

Part of [SM5 #1014](https://github.com/jason-bohan/CircuitBuddy/issues/1014). Code: `hpf_join_save` and the Parts allocation in [`firmware/hub-parts-file.h`](../firmware/hub-parts-file.h), and the joined slot proof in [`firmware/buddy-play-knob-file.h`](../firmware/buddy-play-knob-file.h). Test: [`tests/linked/test_hub_joined_save_preflight.py`](../tests/linked/test_hub_joined_save_preflight.py).

## What it does

**SAVE** on a song's detail page in Songs runs two writers in a row: the Buddy Parts archive, then the Buddy Play knob file. A writer that has fewer than two saved generations needs a new PCM slot. That slot must be free, and no saved native project may point at it, because a missing sample a project still uses must stay missing, not be filled with a Buddy file (#1162, #1171).

Before this change, each writer checked every saved project on its own, so a joined SAVE read the whole pack twice (about 220 simulated seconds each at 64 projects). With only one safe slot, Parts took it and Knobs then refused, which left half a song saved.

Now:

- When Parts needs a new slot, its one scan of every saved project serves the whole joined SAVE. If the knob file also needs a new slot, the FM-1 counts the safe slots in a fresh, strict PCM listing. If there are fewer than two, it writes nothing and says **Need 2 unreferenced slots: nothing saved**.
- If there are enough, Parts takes the first safe slot. The scan's result is kept only for this SAVE, tied to its pack and project.
- Knobs then reads the applied settings again and lists the PCM folder again. It picks a slot that is neither listed nor referenced in that scan, so it skips a file that appeared after Parts was written. It does not scan the projects a second time.
- The kept result is dropped as soon as the joined SAVE ends in any way (done, partial, failed, refused, stopped, exit). It is never reused by a later SAVE.
- Both writers' needs come from the Parts writer's own fresh listing, which counts the knob file's listed generations too, not an older knob listing. If Parts already has two generations and will overwrite its older one, but the knob file needs a new slot, the scan still runs before Parts writes anything. With no safe slot for Knobs, nothing is written: **No unreferenced slot for knobs: nothing saved**.
- Before Knobs allocates, it relists the saved-project directory and requires the same project slots, names and directory CRC the scan sealed. It doesn't read the project files again. A new or renamed project stops the knob write.
- When only Knobs needs a new slot, and Parts doesn't, Parts runs the one scan for both.

## Keeping a joined revision during a standalone Parts SAVE

Suppose a joined SAVE finished revision A, then stopped after writing
Parts B. A cold start can load the newer notes from B without ever opening
Buddy Play. Saving those edits from a track or roll must preserve the
Parts A file that still belongs to Knobs A.

When both Parts slots are occupied, standalone SAVE checks this project's
Knobs files directly on the card. It looks at the newest one first and
checks the other if the newest has no pairing record. The slot in a
pairing record is a hint. A copy can move, so SAVE verifies the paired
Parts file against its recorded size and CRC-32 before writing the other
slot. If the Knobs check fails or the paired Parts can't be verified,
SAVE leaves both slots alone and keeps the current edits in RAM.
With no pairing record, SAVE keeps the newest readable Parts as before.

SAVE checks the full Knobs WAV structure, including the expected audio
length. It refuses duplicate slot IDs and relists the PCM directory just
before rewriting a Parts slot. A change to slot IDs, filenames or listing
order cancels the write. The directory cannot reveal an in-place edit
that leaves the same filename and slot.

[Cold retry tests](../tests/linked/test_song_parts_retention.py) cover
interrupted SAVE, copied files, unpaired and legacy Knobs, corrupt reads,
duplicate preset hashes and missing matching Parts on a synthetic card.

## What it doesn't do

- It proves only the references seen during the scan. If the Rhythm rewrites a native project in place between the scan and the knob write without changing the project list, slot inventory, applied project or clock, the FM-1 can't see it. Every change it *can* observe (project, pack, Start/Stop, a new file in the slot, unplug) still stops the knob write, leaving **Parts saved; knobs not saved** with the previous generations in place.
- It does not save the native Rhythm project.
- No physical media were used. The test uses the synthetic card in `tools/rhythm_card.py`, which commits a file only at rename.

## Test

`test_hub_joined_save_preflight.py` runs on the compiled FM-1 host as the hub, with the shipped Buddy Grid and Blunt modules, starting from the existing joined-SAVE rig in `test_buddy_play_knob_hub.py`. Every other PCM slot is filled, and a second saved project, "Other", points at chosen missing slots. The test records every FM-1 status line through a test-only probe.

| Case | Expected |
| --- | --- |
| One safe slot, one referenced missing slot, both writers first-time | No write, card unchanged, a "slot" refusal |
| Only the referenced slot free | Parts refuses (the #1162 guard); nothing written |
| Two safe slots | Parts and Knobs land in them; each saved project read once; every leased page returned |
| Second joined SAVE | Generation 2 of each goes into new safe slots; generation 1 of each kept; still one scan |
| A new native project pointing at Knobs' slot appears after Parts | Directory relist differs; Knobs not written (Pacdot's case) |
| Parts rotates, Knobs needs a slot, card full | Nothing written, **No unreferenced slot for knobs** (Pacdot's case) |
| Parts rotates, one safe slot for Knobs | Parts rotates into its own older slot, Knobs takes the safe slot, one scan |
| A file appears in the reserved slot after Parts | Knobs doesn't overwrite it; no "saved" line |
| Project change after Parts | Knobs not written; **Parts saved; knobs …** |
| Power lost during the knob stream | Parts committed; nothing half-written listed |

    python -B -m unittest discover -s tests/linked -p test_hub_joined_save_preflight.py
