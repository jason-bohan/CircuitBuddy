# Song Manager · SM7 read-only Songs browser model

Part of [SM7 #1016](https://github.com/jason-bohan/CircuitBuddy/issues/1016) and [Song Manager #1009](https://github.com/jason-bohan/CircuitBuddy/issues/1009).
The [browser model](../web/song-browser.js) joins [SM2 manifest and observed index](SONG_MANIFEST.md) to the [SM6 manual selection gate](SONG_SELECTION.md). It is a presentation/navigation and handoff model, not a physical card reader, FM-1 renderer, MIDI client, restore engine or storage writer.

## Rows and detail

Every row has an opaque key, a display title, **Pack NN / Project NN**, exact logical song ID and selected revision (when known), route, state and an Open-eligible flag. Pack labels are the human one-based pad number; the binding still carries the underlying zero-based pack slot. Project slot is one-based. Display titles are never keys. Identical titles from distinct verified destinations have different rows and may both be opened. The complete revision is the one selected by SM2, not the highest filename generation or most recent attempted write.

A partial or ambiguous row remains inspectable, but cannot begin Open. Legacy entries are labeled unverified and require a separate manual migration/adapter. Simulator/desktop routes are not passed to the physical SM6 gate. Inspecting a row exposes per-revision state, exact file locator and observed file state, all feature coverage, and a warning when a newer revision failed verification; it must not silently represent the older verified revision as the newer one. Conflicting observations with no trustworthy title are shown as Unknown title. Rejected/staged/wrong-library records are available separately. No automatic repair or fallback to a different song/revision.

## Controller and async safety

1. `beginScan(observedLibraryId)` returns an opaque scan ID. It clears cached rows, selection, filter and any in-flight Open, even for a same-card refresh. On disconnect or unknown identity call `beginScan(null)`. The adapter supplies fresh observed records, not copied manifest expectations.
2. `completeScan(scanId, records)` only accepts the exact pending scan; old card/reconnect replies cannot populate a newer view. It rebuilds through SM2. A malformed scan fails closed. A fresh scan starts with no selected row.
3. `snapshot()` returns detached read-only-to-the-controller render data, including a changing `viewId`. Pass that ID to `setFilter`, `move`, `select` and `beginOpen` to reject stale UI events after refresh, navigation or filtering. Filter canonicalizes Unicode/case and matches title or pack/project label; filter edits clear selection instead of guessing another row. Turn SELECT to navigate (clamped), inspect detail or select explicitly; a second explicit SEL can begin Open. Do not use remembered row numbers or titles after a refresh.
4. `beginOpen(viewId, context)` calls the real SM6 gate only for the selected, eligible exact ID/revision, with current link/library, stopped transport, no queue and preserved/clean edit context. It returns a manual plan and a unique `openId`. This does **not** select a project. Carry that browser attempt ID alongside each gate observation when invoking `observeOpen(openId, event)`, and to `takeHandoff(openId, context)`. A replacement gate can reuse its own internal request counter, so browser attempt IDs are mandatory. Stale attempts, scan refreshes, navigation, filter edits, and explicit `cancelOpen(openId)` retire the old operation without writes.
5. An owner-confirmed exact active project plus fresh independent matching revision proof earns at most one manual handoff (not device-authoritative applied identity), subject to the same SM6 context/sequence checks. Capture the current context; do not synthesize observations. A receiving adapter must recheck the lease and preserve edits before any actual permitted restore. After consuming a handoff do not reuse it. The UI must still show missing dependencies, stop/unsaved-work reasons and manual instructions rather than claiming “Loaded”.

The 240×240 Songs screen should display the exact row labels and revision warning, selected row, filter, details, manual selection and progress state. Actual device index transport, authoritative applied-state adapter, restoration of the whole song tree, and UI/pad routing remain open in SM7. This model does not close the live integration issue.

## Verification

`node --test tests/store/song-browser.mjs tests/store/song-manifest.mjs tests/store/song-selection.mjs`

The tests build actual SM2 validated synthetic file records for two same-name songs on hub/bridge routes, verify location labels, Unicode filter, partial/legacy/ambiguous rows, older version warning and file details, detached data, stale scan/row/attempt IDs and refresh. They exercise the actual SM6 one-shot manual handoff A → B → A and refuse queued/running/wrong-card/unsaved-edit contexts. No actual card access or native load is exercised.

## Check a song’s samples on the laptop bridge

Connect the USB Bridge, press **Stop** on the Rhythm and open **Find native
Rhythm project names**. Optionally enable **Include verified Buddy titles**
before **Scan saved titles**. Pick the matching pack and project, then use
**Check samples** before manually selecting that project on the Rhythm.

The bridge reads the saved project and checks each distinct base sample
and active Sample Flip across all stored patterns. It lists missing or
invalid PCM slots by their raw zero-based IDs. Check those assignments or
restore the pack from backup and scan again. **Cancel scan** stops the
check. A project change, playback or disconnect discards the result.

A pass confirms readable audio WAVs with successful transfer checksums.
The bridge rechecks the saved project and directories and validates a
selected Buddy title against the project. It cannot detect every same-name
sample substitution or establish which audio belonged to a previous save.
It leaves the card untouched and does not load the project or Buddy files.

## Standalone native project discovery (legacy, read-only)

With Circuit Rhythm connected to the FM-1 in USB Host mode, send/observe
Rhythm Stop on the current link. From the HOME screen with recording
finished, hold **HOME** and tap **SEQ**. This
opens the Songs screen using the actual file service, without the laptop:
type 2 lists card pack IDs, then type 3 lists saved project names in the
selected pack. Browsing never reads a native project; only explicit
EDIT Inspect in its detail does. Neither path sends Program Change, loads
a pack/project, reads PCM audio, writes or restores anything.

- **K1** selects the next/previous enumerated pack (including sparse IDs).
  Each K1 move refreshes the pack directory before listing projects; the
  observed name appears in the header while numeric pack/project identity
  remains visible. If the requested slot disappeared, the browser refuses
  rather than choosing a different pack; SEL starts a fresh scan.
  **SELECT** scrolls through project rows; crossing a four-row window
  lists that pack again. The filter line shows the pack and page. **EDIT**
  opens the search editor. SELECT browses characters, SEL inserts, K1 moves
  the caret, K2 changes bank, K3 selects This pack (left) or All packs
  (right), SEQ deletes, HOME cancels the draft query and scope, and SAVE
  applies it (read-only, not a card SAVE). Up to 24 ASCII
  bytes match a case-insensitive substring of the full native directory,
  not just visible rows. Apply an empty filter for all names. K1 keeps the
  applied filter when moving between packs in This pack scope.
  All packs explicitly enumerates the real sparse pack list, reads each
  complete project directory in slot order, then rechecks the pack slot
  map before publishing any result. SELECT crossing a four-row window
  rescans; the header shows total matches and the current match rank,
  and each row shows the exact pack/project slot. During the pass the
  screen shows the current pack count or final pack check, not partial
  matches. An incomplete directory, changed pack map, playback or link
  change retires the whole pass. A same-slot replacement with unchanged
  directory evidence cannot be detected as a durable library identity;
  this remains a legacy name lookup, not a revision verifier.
  Returning to This pack by K3 and SAVE lists the browsed result's pack
  (or fresh active/first pack if no result). Labels
  are unverified saved directory names, not song IDs or an applied-state
  report. Identical titles remain distinct by their pack and project.
- **SEL** shows the selected row's detail; Open is blocked because a
  directory label isn't a manifest, card identity or dependency proof.
  **EDIT Inspect** explicitly reads that exact saved native project,
  including from an inactive pack, through the existing packet sequence,
  complete length and CRC gate. The local inspection observes RUSE v1
  magic, declared length and version, eight stored base PCM slots, and
  distinct explicit Sample Flip slots referenced by active low-six
  microstep bits in all 2,048 stored cells (not just current patterns).
  A rest, high-only bits or FF inheritance is not a Flip dependency.
  A small separate leased page holds the streamed references, never the
  complete native file. SELECT scrolls eight track references and
  distinct Flip PCM slots (raw zero-based native PCM indices); empty or
  unobserved, unsupported slots and unknown overrides have separate
  labels. **RUSE CRC checked / Refs only** certifies the native transfer
  and recognized format only. Audio remains unverified; a CRC is not an
  independent revision receipt or proof that the sample still exists
  or that the project is loaded. Native project errors retire the read
  and results; explicit SEL retries browsing, then EDIT Inspect retries
  the requested detail. **SEQ** cancels inspection or returns to the list
  (releases the reference page), **SEQ** again or **HOME** exits. No
  changes to the currently followed project's sample map, take or rack.
- The browser requires observed Stop, not just silence or a stopped-looking
  LED. If Clock/transport Tx prevents Stop from reaching FM-1, it must not
  pretend to establish that evidence. The refusal distinguishes
  **Playing: Stop** (positive transport evidence) from **Stop not seen** (unknown
  or pending Stop). Stop on Rhythm with transport Tx enabled and press
  SEL again when the prompt says Stopped; no automatic Start, Stop or scan
  follows incoming Stop. A busy file service, armed/active recording,
  playback edge or rejected listing refuses the scan. **SEL**
  retries explicitly when safe. It never starts another client's read or
  cancels an already-confirmed SAVE. Observed pack/project/link changes
  retire the view. Old packets are drained in the existing file-service
  quiet window; native replies have no per-request nonce.
- One 256-byte leased audio-pool page retains a four-row display window.
  A second 256-byte page retains the observed pack label in This pack
  mode, or four exact row pack IDs in All packs mode. The local name
  label is optional; numeric navigation works without it. Global counts
  and cursor are 16-bit (maximum 2,048 rows); there is no all-card
  title cache. All packs refuses if its binding page cannot be leased.
  The filter editor leases one additional page only while editing; cancel, apply, playback
  or context change returns it. Pack labels return their lease on failure,
  pack change or exit; long names are clipped, never used as identity.
  The complete wire directory count (32 packs/64 projects maximum) must
  match strictly ascending unique valid IDs with bounded names (48 ASCII
  bytes for project labels); malformed or incomplete rows cannot become
  a published list. A failed/abandoned listing never publishes old rows.
  A substantially longer/native non-ASCII filename is not supported by
  this first adapter. Browsing itself does not modify the original rack or parts. The entry
  gesture uses the normal HOME screen.

**Reuse a name typed on the Rhythm**

1. Confirm the name in **HOME + SAVE** on the FM-1. This keeps a draft in
   RAM. Stay on the same project and connection.
2. Open **HOME + SEQ**, select the active saved project and press **EDIT**
   to inspect it. When **K4 left Name** is available, turn K4 left.
3. In the empty title field, press **EDIT Use RAM draft** to copy the
   confirmed text. The caret lands at the end. EDIT leaves existing text
   alone. You can change the copy or press **HOME** to cancel without
   changing the RAM draft.
4. Check the title and destination before pressing **SAVE Write title**.
   Only this step starts the title write checks. The draft supplies text
   only. It cannot select a destination, perform Save As or Duplicate,
   or verify a whole-song save.

### Name a new Save As or Duplicate copy

After **Buddy parts + knobs copied**, turn **K4 left** at **Name copy**.
The editor shows the destination pack and slot. It starts empty even when
the original project has a title. Enter a new name with **SELECT** and
**SEL**, or press **EDIT Draft** to use a confirmed Rhythm keyboard draft.

**HOME** cancels naming and keeps the completed copy. **SAVE Write title**
checks both native files again and looks for a free PCM slot that no saved
project references. If a title appeared in the meantime, the FM-1 refuses
to overwrite it. The title requires its own free slot in addition to the
two used by the Parts and Knobs files.

Wait for **Song title saved**, press **SEQ** to exit, then reopen Songs
and turn **K2 right** to find the new title. If naming fails, inspect the
destination from the native list before trying again. The completed Buddy
copy remains separate from the title write.

### Rename a saved title

1. Stop the Rhythm. Open **HOME + SEQ** on the FM-1 and turn **K2 right**
   for saved titles. Select the active project, press **SEL**, then **EDIT**
   to inspect it. Check the pack and slot if several songs share the name.
2. Turn **K4 left** at **Rename**. The editor starts with the verified name.
   Use **K1** to move the cursor, **SEQ** to delete, **K2** to change banks,
   and **SELECT** then **SEL** to add a character. To use a name you already
   confirmed with the Rhythm keyboard, press **EDIT Draft** while the name
   is unchanged or empty.
3. **HOME** cancels. **SAVE Rename** writes a changed title to one free,
   unreferenced PCM slot. An unchanged name uses no space. Wait for
   **Song title saved**, then reopen Songs or rescan on the USB bridge.

The native project, its slot and the earlier title file stay intact.
Only the newest verified title appears in saved title search. If the native
project bytes have changed, follow the rebind steps below instead.

### Keep the name after editing a saved pattern

When the native project bytes change, its old title disappears from saved
title search. A different song could have replaced it in the same slot.

1. Stop playback. Open **HOME + SEQ**, turn **K2 left** for native names
   and select the current saved project by pack and slot.
2. Press **SEL** then **EDIT Inspect**. If the previous title is intact
   but belongs to different native bytes, turn **K4 left** at **Rebind**.
3. Review the old name and destination. If this is a replacement project,
   press **HOME** to cancel. For your edited song, keep or edit the name
   and press **SAVE Rebind title**. Wait for **Song title saved**.
4. Reopen Songs and turn **K2 right** to search by the confirmed name.
   On the bridge, rescan with **Include verified Buddy titles** enabled.

Each confirmation uses one free, unreferenced PCM slot and keeps the
earlier title file. It does not back up the native pattern or restore the
previous project. If no safe slot is available, use the native caption.

Owner bench: while stopped, browse two packs containing duplicate project
names and a pack with more than four projects. Check that K1 shows the
actual named packs (including empty packs) and that exact location labels
remain present in Open-blocked detail. With a fresh dock link and no Stop
observed, distinguish Stop not seen from Rhythm playing; record as-found
Clock Rx (Setup pad 31), Clock Tx (32), Program Change Tx (30) and Tempo
Sync if observable, without changing settings. If Stop Tx is available,
press Rhythm Stop, then SEL; verify both retry and no automatic scan.
Exit and verify the original Rhythm project and FM-1 sound are unchanged. Press Play during a listing,
then Stop; verify it does not restart until SEL. Replug Rhythm during the
list and check stale rows disappear. No physical card writes are required.

The compiled no-bridge linked tests drive the real USB file service parser,
actual LCD renderer and panel controls with disposable multi-pack directory
replies. This is native-name discovery, not physical verification, a verified global manifest/revision index, or restore.

Filter bench: type SAL (or another known substring) on the FM-1. Verify
matching names beyond page one are included, duplicate titles retain their
exact locations, changing packs keeps the filter, and an empty query
restores all rows. Cancel a draft query without changing the applied one.
Start playback or unplug during typing and check the edit closes without
saving or leaving a pool lease. The existing physical-pad keyboard remains
a separate integration.

All packs bench: enter a substring shared by two different packs with an
empty pack between them. Turn K3 right, SAVE, and confirm all matching
locations are distinct, including page two. Record cold scan and page-rescan
time, and verify no card/player changes. The synthetic two-pack page rescan
measured 810 ms between its first and final pack-list requests; this is
not physical SD timing. Start Rhythm during the second
pack listing: no partial matches, no auto-restart after Stop, fresh SEL
required; HOME exits and frees the lease. Turn K3 left and SAVE to browse
the selected result's pack; HOME during draft scope change cancels it.

Reference inspection bench: choose a saved project in another backed-up
pack with a different base kit and a known Flip in a later pattern, while
the Rhythm is stopped on the original project. SEL shows detail, EDIT
Inspect reads just that saved file. Check **RUSE CRC checked / Audio unverified**,
the eight raw PCM slots, and the Flip slots after SELECT scrolling.
A known rest's stale override must not appear. The subsequent type-5
listing uses the selected pack, not the active one. Check visible slot names,
Missing for unlisted references, and Reserved name for recognized CircuitBuddy
metadata filenames. Audio stays Unverified,
Open blocked. Back returns the original list selection; the actual active
Rhythm project, sample map and rack remain unchanged. Start playback or
unplug mid-read: references disappear, no later reply publishes and Stop
alone never restarts the read. Repeat on an unsupported/corrupt disposable
file only if already available; never modify native firmware or card for
this read-only check.

The full, counted type-5 directory is observed after the native CRC closes
its file session. It must match the selected pack, contain at most 128
strictly ascending distinct IDs, and have valid nonempty ASCII names.
All valid base and explicit Flip references are classified from that
directory, including shared slots. The same 256-byte reference page
holds two 128-slot bitmaps and a five-row, 28-character name window.
SELECT scroll rescans that pack rather than caching 128 names in static
RAM; only complete new listings publish. A recognized reserved filename
is a warning, not proof of its contents; a listed filename is not proof
of audio, readability, format, sample revision, or identity. Same-slot
replacement of native project or PCM between reads is not detectable
from this evidence alone. Open remains blocked.

Owner inventory bench: inspect a saved project from a different pack
with a known sample reference and a shared Flip. Verify the displayed
slot names match that pack, not the active kit. If an existing disposable
pack has a missing reference, verify it is Missing; do not delete samples
to create the test. Scroll and record response time. Press SEQ or Start
during a PCM listing; a canceled/incomplete directory must not publish
old names and no automatic retry occurs after Stop. No card changes.

### Explicit PCM read check

After inspecting the native file and PCM directory, K1 highlights one of
the five displayed rows (SELECT still scrolls and relists). SEL checks a
listed, non-reserved slot in the selected saved project's pack by reading
its entire file through the native service, without auditioning, loading
or retaining its PCM. Missing, unsupported, empty and reserved-name rows
never start a read. Keep Rhythm stopped. The bounded file service accepts
44 bytes to 12 MiB; the private leased container observer checks RIFF
and WAVE, mono PCM16 fmt including byte rate, nonempty even data, exact
chunk sizes/padding and complete file length, refuses known CB sidecar
chunks even with an ordinary name, and permits the Rhythm recorder's
zero RIFF size only with complete chunks. Packet order, received size and
transport CRC must pass before any success. No PCM samples, peaks, active
map or take are modified.

A row labelled WAV CRC OK means the observed file read and format checks
passed, not that the wave is the same revision the song originally saved.
The focused row displays its observed CRC; Revision unknown and Open
blocked remain explicit. A successfully transmitted but invalid container
is Bad WAV; a packet/CRC failure retires the inspection. Checking another
row replaces the last observation; scrolling, relisting, EDIT inspection,
back/exit or transport/link/project change discards it. One additional
256-byte scratch page is leased only while reading, and returned on all
outcomes. No auto retry, no card write, no claim of physical SD timing.

Owner bench: on two already backed-up packs, inspect an inactive pack's
project, select a listed sample row and press SEL. Confirm the row shows
WAV CRC OK and a CRC for the focused slot, without sound or a change to
the running project/rack. Missing/reserved rows must not initiate a read.
Use existing invalid fixtures only if available. Test SEQ and Rhythm
Start mid-read; no late success and no automatic resumption after Stop.
Record elapsed time separately from any prior waveform load.

### Check all listed references

K2 right chooses All from the inspected PCM directory; SEL explicitly
starts a full read pass while stopped. K2 left returns to Single. The
plan deduplicates ordinary listed base and explicit Flip slots, not their
display rows. For example, two base tracks and a late Flip referencing
slot 7 cost one complete type-5 read of slot 7 in this selected pack.
No read is made for missing, empty/unobserved, unsupported or reserved
references; the result summary counts distinct known skipped slots and
marks unknown references separately. The progress count is distinct
eligible files, not all song dependencies.

Each file uses the same bounded container and CRC check as Single. A
complete transfer with a malformed container is Bad WAV and the pass
continues; a transport/CRC error retires the entire attempt. During the
pass show progress, not partially passed rows. Only on completion,
SELECT scrolls all reference rows and shows their observed full 32-bit
CRCs and per-slot results, including duplicate rows, without relisting
or rereading. K1 highlights a row; K2 left returns to the prior directory
names. SEL starts a fresh complete pass with no reused results. All
uses three leased 256-byte pages: plan/results and streaming scratch,
plus two pages holding 64 full CRCs each. Partial allocation rolls back;
SEQ/HOME, playback or project/link change retires the attempt and its
leases. No automatic resumption, audio capture, playback, file writes,
active map or take changes.

The results describe the bytes actually transferred in this particular
pass, not an independently retained expected revision. Same filename
and length do not establish unchanged content. A fresh read of altered
bytes must show its newly observed CRC rather than reuse the previous
one; Revision unknown and Open blocked remain explicit. Even a complete
read pass cannot establish atomic consistency of the pack, physical SD
timing or actual project restore. The owner's earlier first-read-after-
replug decision (#525) is unchanged.

Owner bench: inspect a saved inactive-pack project with two tracks and
one explicit Flip sharing a sample slot. Choose All and SEL, record
distinct transfer count and elapsed time; verify one read for that slot,
preserved reference rows and unchanged live kit/take. Check missing and
reserved rows if already present in a backed-up copy. Cancel during the
second file (also test Rhythm Start); no late result and no automatic
resume after Stop. No card modifications are requested.
