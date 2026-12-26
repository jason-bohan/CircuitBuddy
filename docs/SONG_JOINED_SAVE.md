# Song Manager · joined Buddy SAVE: one reference scan, both slots first

Part of [SM5 #1014](https://github.com/jason-bohan/CircuitBuddy/issues/1014). Code: `hpf_join_save` and the Parts allocation in [`firmware/hub-parts-file.h`](../firmware/hub-parts-file.h), and the joined slot proof in [`firmware/buddy-play-knob-file.h`](../firmware/buddy-play-knob-file.h). Test: [`tests/linked/test_hub_joined_save_preflight.py`](../tests/linked/test_hub_joined_save_preflight.py).

## What it does

**SAVE** on a song's detail page in Songs runs two writers in a row: the Buddy Parts archive, then the Buddy Play knob file. A writer that has fewer than two saved generations needs a new PCM slot. That slot must be free, and no saved native project may point at it, because a missing sample a project still uses must stay missing, not be filled with a Buddy file (#1162, #1171).

Before this change, each writer checked every saved project on its own, so a joined SAVE read the whole pack twice (about 220 simulated seconds each at 64 projects). With only one safe slot, Parts took it and Knobs then refused, which left half a song saved.

Now:

- When Parts needs a new slot, its one scan of every saved project serves the whole joined SAVE. If the knob file also needs a new slot, the FM-1 counts the safe slots in a fresh, strict PCM listing. If there are fewer than two, it writes nothing and says **Need 2 unreferenced slots: nothing saved**.
- If there are enough, Parts takes the first safe slot. The scan's result is kept only for this SAVE, tied to its pack and project.
- Knobs uses the settings snapshot frozen at SAVE and lists the PCM folder again. It picks a slot that is neither listed nor referenced in that scan, so it skips a file that appeared after Parts was written. It does not repeat the full-pack reference scan.
- The kept result is dropped as soon as the joined SAVE ends in any way (done, partial, failed, refused, stopped, exit). It is never reused by a later SAVE.
- Both writers' needs come from the Parts writer's own fresh listing, which counts the knob file's listed generations too, not an older knob listing. If Parts already has two generations and will overwrite its older one, but the knob file needs a new slot, the scan still runs before Parts writes anything. With no safe slot for Knobs, nothing is written: **No unreferenced slot for knobs: nothing saved**.
- Before Knobs allocates, it relists the saved-project directory and requires the same project slots, names and directory CRC the scan sealed. A new or renamed project stops the knob write. This is not a second full-pack reference scan.
- When only Knobs needs a new slot, and Parts doesn't, Parts runs the one scan for both.
- In addition, the joined writer freezes the inspected native project's CRC-32 at SAVE. Before writing Knobs, it rereads that selected saved Rhythm project and compares the CRC with the inspected one. A mismatch stops Knobs with **Parts saved; Rhythm project changed**. The v3 Knobs pairing record binds the verified native CRC and the newly verified Parts size and CRC. See #1221 and #1224.
- On the dock, save the native Rhythm project first, Inspect its current saved state, then use the Songs detail **SAVE**. If the native project changed during SAVE, reinspect and explicitly retry. A Parts-only status is not a complete song SAVE.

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

- It proves only the references seen during the scan. The selected saved project's CRC is checked again before the Knobs write, but other projects are not reread. An in-place rewrite of another project's sample references with the same directory identity can remain invisible; the selected-project check is also not a lock against a rewrite after that reread. Every observable invalidating change (project, pack, Start/Stop, a new file in the slot, unplug) stops the knob write, leaving a Parts-only result with the prior complete revision retained, if one existed.
- It does not save the native Rhythm project.
- No physical media were used. The test uses the synthetic card in `tools/rhythm_card.py`, which commits a file only at rename.

## Test

`test_hub_joined_save_preflight.py` runs on the compiled FM-1 host as the hub, with the shipped Buddy Grid and Blunt modules, starting from the existing joined-SAVE rig in `test_buddy_play_knob_hub.py`. Every other PCM slot is filled, and a second saved project, "Other", points at chosen missing slots. The test records every FM-1 status line through a test-only probe.

| Case | Expected |
| --- | --- |
| One safe slot, one referenced missing slot, both writers first-time | No write, card unchanged, a "slot" refusal |
| Only the referenced slot free | Parts refuses (the #1162 guard); nothing written |
| Two safe slots | Parts and Knobs land in them; one reference scan plus the selected project's CRC reread; every leased page returned |
| Second joined SAVE | Generation 2 of each goes into new safe slots; generation 1 of each kept; still one reference scan plus selected-project CRC reread |
| A new native project pointing at Knobs' slot appears after Parts | Directory relist differs; Knobs not written (Pacdot's case) |
| Parts rotates, Knobs needs a slot, card full | Nothing written, **No unreferenced slot for knobs** (Pacdot's case) |
| Parts rotates, one safe slot for Knobs | Parts rotates into its own older slot, Knobs takes the safe slot, one reference scan plus selected-project CRC reread |
| A file appears in the reserved slot after Parts | Knobs doesn't overwrite it; no "saved" line |
| Project change after Parts | Knobs not written; **Parts saved; knobs …** |
| Selected native project rewritten in place after Parts, before Knobs' CRC reread | Parts only; **Parts saved; Rhythm project changed**; no Knobs commit |
| Power lost during the knob stream | Parts committed; nothing half-written listed |

From the repository root on Linux/macOS, with the linked-test dependencies installed:

    PYTHONPATH=tests:tests/bench:tests/browser:tests/firmware:tests/rhythm:tests/store python -B -m unittest discover -s tests/linked -p test_hub_joined_save_preflight.py
