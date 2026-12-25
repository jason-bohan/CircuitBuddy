# One-card save: owner bench

**What this checks:** the current bridge-assisted save can restore the same
Rhythm project and FM-1 part after both boxes restart. It does not check a
single **Save** on either face for everything. That workflow is not available yet.
The computerless Buddy parts route is described below; native Rhythm Save remains separate.

## Try one press of Rhythm Save in the simulator

Run `python tools/song_simulator.py` from the repo and open the
[Buddy Backbeat simulator](http://127.0.0.1:8734/?pattern=buddy-backbeat&engine=organ&take=rotor&card=sim).
It starts with a drum loop and two Organ chords. Tap an empty kick step,
change a track's sound in Sample, or move the Rotor point in the Organ piano roll.
Press **Save** once on the pictured Rhythm. Wait for **Saved Buddy Backbeat**
and the revision number. **Projects** loads that revision.

To try a cold start, close the browser, stop and restart the command, reopen
the link and press **Projects**. The simulated card lives in
`build/one-press-simulator/card`. The kit assignments refer to the simulator's
eight built-in sounds. The saved song includes step edits, the Organ registration,
individual note gates and Rotor automation. The physical Buddy Grid host still
needs a way to commit or snapshot the current native project from the module.

## Standalone Rhythm Save (powered dock)

With the laptop disconnected, back up the card and use a disposable project.
Load the project on the Rhythm, open Buddy Grid, assign a local FM-1 synth
and draw a test step. Stop transport and finish recording or capture. Press
**Save** on the Rhythm in Buddy Grid. The shipped module drains pending edits,
sends its explicit Save word and returns to the native panel. The FM-1 saves
the same verified project's CB Parts file as its stopped SAVE button, even
while another FM-1 view is open. Wait for **Parts saved to Rhythm** on the FM-1
before any native Save or project change. The FM-1 displays **Verifying saved
parts** while it checks the pack, newly named generation, size and CRC by
reading back the whole file. A rename acknowledgment alone cannot confirm
SAVE. If it says **Parts SAVE not verified**, do not assume the new generation
or a physical card rollback is complete. Keep the previous backup and
current edits, inspect the card copy before another deliberate SAVE, and
never disconnect during the transfer. The rack, layout and verified take
references are captured at the Save press; later knob edits remain live and
require a second deliberate Save. A new Parts file (first or second generation)
checks every listed saved native project in the pack for base and active Sample
Flip references, checks attached take bytes, then rechecks settings and the PCM
directory. A missing PCM file is not necessarily free: referenced slots are
skipped. Large packs need more time for this preflight. Incomplete evidence,
a changed project or no unreferenced slot leaves the edited parts unsaved;
existing two-generation rotation still verifies the backup. The scan does not
prove unsaved native RAM or unobservable concurrent card changes.
The same protection applies to first/second Buddy Play **Knobs** archives:
wait through the pack reference check, fresh settings and PCM listing, and
independent readback for **Knobs saved to Rhythm**. An interrupted scan or no
unreferenced slot leaves the edit in RAM and writes nothing. During a long
Knobs SAVE, no new notes play; the same verified track selection resumes
only when its heartbeat is fresh. A missing heartbeat after SAVE leaves
the instrument unprepared. Two existing
Knob generations still use their verified backup rotation. A joined Parts +
Knobs SAVE currently checks each new allocation separately; shared preflight
and whole native SAVE evidence remain independent work.
This saves the Buddy rack, parts and
layout (including previously verified Resample references), not the native
Rhythm project or a new Resample WAV; save those separately. The reserved `CB Parts PP-GGGG.wav`,
`CB Knobs PP-GGGG.wav` and `JQ<project>-<stamp>.wav` state files
consume real card slots but are hidden from the FM-1 playable sample lists
(on either route) and browser Assign kit. Save/restore still reads the raw
directory, so these slots are never mistaken for free space. The Rhythm
native sample list may still show them; do not delete or audition them as
ordinary sounds.

Open the same project after restarting and confirm the patch and test step
return. **Projects** in Buddy Grid exits without saving. A running or unknown
clock, a queued/unconfirmed project, armed or active recording/capture, unresolved
parts recall or busy file service refuses Save; it must not retry on Stop or
on a later project. Test only on a backed-up scratch project; physical timing
remains an owner check.

## Make a disposable song

### Physical Buddy Grid Save gesture (owner bench)

The tested CRM2 module is 13,472 bytes (header CRC `5A044070`). The build
uses Clang 18 and the pinned SDK builder with `-fomit-frame-pointer` added
to its existing C flags. To reproduce in the configured module toolchain,
set `PYTHONPATH` to the SDK's `tools` directory and `C_INCLUDE_PATH` to its
`modules` directory, then run from the CircuitBuddy repository:

```sh
python3 -B -c "import build_module as b; b.CFLAGS.append('-fomit-frame-pointer'); b.build('rhythm-companion/grid.c','rhythm-companion/02cbgrid.mod')"
```

Use the matching `02cbgrid.mod` and USB bridge from this change. Open the
Buddy Backbeat project on the Rhythm and follow that exact SD pack and slot
in the bridge. Give the Buddy kit a recognizable sample assignment and set
an Organ chord with a distinct gate and Rotor change. Stop and disarm.

1. Press **Save** once in Buddy Grid. The module drains queued pattern edits
   and returns to the native panel. Wait for **Verified Buddy archive** and
   the filename in the bridge. This archive takes one free sample slot and
   stores the Buddy kit assignments, its bridge-sequenced hits, and the Organ
   patch, notes, gates and automation. Keep the referenced samples in the pack.
2. If you also changed steps or settings in the Rhythm's native project,
   press native **Save** twice and wait for it to finish. The archive
   confirmation covers only the Buddy data. If the bridge was disconnected,
   confirm its connection and save the Buddy archive again before restarting.
3. Restart normally, reopen the same pack and project, reconnect the bridge
   and choose **Load latest SD phrase**. Listen for the assigned samples
   and the Organ gates and Rotor sweep. Verify any native edits separately.
   Mark the hardware gesture and restart as passed only after this check.

You can rehearse the bridge half without either instrument by running
`node tests/engines/wts-archive.mjs`. The Buddy Backbeat test changes the kick sample,
records a Gospel Organ chord with three different release times, and sweeps Rotor
from both controllers. It clears browser storage, reconnects, and reads the saved
archive from a simulated Rhythm file service. It compares all eight slots and
two loops of outgoing drum, note and Rotor messages. The physical steps below
also check the native project, the samples on your card and the sound after restart.

1. Back up the Rhythm card first. Work in a disposable project copy, not the
   original. Follow the [setup and recovery guide](SETUP_AND_RECOVERY.md) and
   connect both boxes to the laptop with the project bridge open.
2. Record the Rhythm pack and project slot. Add a distinctive drum hit
   and write down its track and step. Note a sample's slot and filename.
3. On an assignable track, make a patch you can recognize after restart. For
   example, choose Organ with **Gospel** Stops and a non-default Rotor setting.
   Record a short phrase and lengthen one note. Note the engine, patch values,
   pitches, and the edited note's start step and gate length.

## Save, restart, compare

1. Stop recording and playback. On the Rhythm, press **Save** twice to save the
   native project. Then use **Save full phrase to empty SD sample slot** in the
   bridge to store the extra tracks. See [Save the song](FIRST_SONG.md#10--save-the-song).
   The archive needs a spare slot; don't replace the sample you just noted.
2. Wait for a successful save and for both devices to be idle. If the bridge
   reports an error, disconnect, or unclear destination, stop the test and keep
   the backup. Do not power-cycle or remove the card during a write.
3. Restart both boxes normally. Reopen the same Rhythm pack and project, let
   the bridge follow it again, and use **Load latest SD phrase**.
4. Compare the drum hit, sample assignment, synth patch, and phrase including
   the edited gate. Mark **pass** only if they all match. On failure, record
   the first mismatch and the expected and actual values. Don't resave over
   the evidence.

## Interrupted-save rehearsal in software

The bridge test changes both drum assignments, the Organ registration, the
chord and the Rotor sweep, then interrupts a second save. It starts a fresh
session with empty browser storage for each case.

| Interruption in the simulated file service | Result after **Load latest SD phrase** |
| --- | --- |
| Data exists under a temporary sample name | Loads the previous named archive. |
| A newer archive is listed but only part of it is readable as a file | After a successful transfer, validation rejects the partial file. The bridge names the older archive it loaded. |
| The entire new archive is published, but the save confirmation is lost | Loads the complete new version. |
| The connection fails while reading a candidate | Reports the connection error so you can retry. |

The tests compare the drum sample slots and two loops of Organ notes, gates
and Rotor messages. The bridge archive refers to native pack samples by slot.
The desktop store can also hold WAVs: its Buddy Backbeat test exits a separate
writer process after replacement WAVs reach disk but before publishing the new
song record. Reloading returns the original song and both original WAVs
byte-for-byte. The rehearsal uses a temporary directory.

The [host recovery tests](../tests/store/test_project_store.py) use temporary
directories. They cover an interrupted save and a missing take in the newest
revision. Recovery must return the older complete song with its own audio for
the same Rhythm project, never an older WAV paired with a newer song. That is
evidence for the desktop archive, not proof of recovery on the physical card.
Keep any interruption rehearsal on the host; don't pull a live card or cut
power to test this checklist.

## Inspect a copied Buddy archive offline

Copy either the bridge `JQ…wav` archive or a standalone `CB Parts PP-GGGG.wav` from an existing whole-card backup onto your computer.
Inspect the copy rather than pointing the command at mounted Rhythm storage:

```sh
node tools/inspect_buddy_archive.mjs "/path/to/copied-archive.wav"
```

For bridge archives (`cbSQ`), the inspector uses the same decoder as bridge
Restore. It reports archive size, phrase version and counts, saved engine
assignments if present, and embedded PCM frame counts. A rack-only archive
has no primary WTS phrase; an older phrase-only archive has no saved rack.

For standalone archives (`cbpt` / CBP1 v1 or v2), the independent read-only
decoder validates the RIFF and bounded parts records, kit layout, rack fields
and take references. It reports the generation, Track 2 WTS/Bass, hosted
Formant marker and saved ARP modes, Verse/Fill counts and Scan locks, and
referenced WAV slot, size and CRC32. Legacy v1 omits the Track 2 note records.
Some malformed fields that the firmware would ignore or clamp are rejected
rather than reported as valid. A hosted marker is saved data, not confirmation
of the engine currently loaded. Exit code 0 means the selected decoder
accepted the file, 1 means it could not be read or decoded (maximum 16 MiB),
and 2 means incorrect command usage.

The default inspection does not open MIDI ports, modify the copied WAV, check
the live Rhythm project, resolve referenced pack samples or play audio. It
does not repair, restore, import between the bridge and dock, or prove a
physical restart will recover the whole song. Standalone take references do
not contain audio; keep the whole-card backup.

For standalone parts, check the actual saved-take files separately. Point at
the archive **inside its original pack's copied `PCM` folder**, with the
sibling WAVs and numeric slot prefixes unchanged:

```sh
node tools/inspect_buddy_archive.mjs verify-takes "/path/to/copied-pack/PCM/01_CB Parts 06-0001.wav"
```

The command first requires the archive's canonical slot/project/generation
filename and matching embedded generation, with no duplicate archive slot
or project/generation. It then checks each recorded take against its zero-based native slot
(`00_` to `127_`), exact byte length, CRC32 of the whole WAV, and the canonical
48 kHz, mono, 16-bit PCM wrapper. It reports **OK**, **MISSING**,
**AMBIGUOUS** (duplicate slot prefix), **CHANGED** or **INVALID**. It never
searches another pack or alters files. Exit 0 means every recorded reference
matched, or there were explicitly no references to check; 1 means one or more
references failed or the archive was invalid, 2 means incorrect usage. An old
archive with no references is not proof of a complete backup. This checks
only the recorded assigned-Resample takes, not the native project, other
samples, live hardware, or playback. Verify both saved generations if
available; the command does not select a generation or restore anything.

To audit **every present standalone save generation** in one copied pack,
including the retained rollback generation, use:

```sh
node tools/inspect_buddy_archive.mjs verify-pack "/path/to/copied-pack/PCM"
```

This inventories named CB Parts by project, generation and native slot. It
checks each archive's filename/header identity and decodes it, then checks
all recorded assigned-take references using the same size, CRC and WAV
wrapper checks. Duplicate slots/generations, malformed or unreadable named
archives, and incorrect takes fail the audit; it continues to report the
remaining candidates. Exit 0 means all **present named** generations and
recorded references passed, 1 means a candidate or reference failed or no
named archive was found, and 2 means incorrect usage. An old archive without
references is reported explicitly. It cannot prove which project a renamed
archive originally belonged to, that any absent project/generation was backed
up, which generation the hardware will recall, or that the entire card is
complete. This is a read-only inventory of a copy, not a restore.


To compare two copied archives before a rehearsal:

```sh
node tools/inspect_buddy_archive.mjs compare "/path/to/earlier.wav" "/path/to/later.wav"
```

Both files must pass the decoder for the same format; a standalone `cbpt`
and bridge `cbSQ` are not directly comparable or interchangeable. The
comparison ignores valid WAV wrapper audio and, for `cbSQ`, JSON key order.
It compares saved track assignments, patches, notes, gates, automation, sample
references and embedded PCM where present. For `cbpt`, it compares the decoded
rack, layout, complete Verse/Fill and separate Bass records, Scan locks and
take reference fields, reporting the generation separately because saving
identical project content advances the generation counter. A gate or embedded sample can change even
if the inspector's counts match. Result: **0** same decoded contents, **3**
different decoded contents (with changed sections or tracks), **1** unreadable
or invalid input (no comparison), **2** incorrect usage. File order is earlier
then later for assignment additions and removals.

“Same decoded contents” does not mean audio equivalence or a complete backup.
For example, a pair of legacy phrase-only archives cannot establish that the
rack matches, and the same sample slot can refer to different native audio on
two different packs.
