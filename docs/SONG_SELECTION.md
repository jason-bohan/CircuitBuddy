# Song Manager · SM6 manual selection gate

[SM6 #1015](https://github.com/jason-bohan/CircuitBuddy/issues/1015) /
[manual selection core #1028](https://github.com/jason-bohan/CircuitBuddy/issues/1028).
The [pure gate](../web/song-selection.js) takes the verified SM2 index and
provides a single-use manual-confirmation handoff. It is not yet connected to
the bridge, FM-1 screen or native USB protocol. No writes, playback, MIDI
messages, project selection or automatic restore are performed here.

## Why manual on current 7474

The [applied-project rehearsal](RHYTHM_APPLIED_PROJECT.md) demonstrates a
queued/replaced request and same-slot reload using **synthetic authoritative
status**. The real bridge cannot use that fixture as a device response. On
7474 a Program Change request may precede application; even a normal
project announcement, transport Stop, card directory or saved .ncs read
does not prove a fresh applied generation. The FM-1's direct route
conservatively parks unresolved parts and refuses stale actions. See
[standalone fallback](RHYTHM_APPLIED_PROJECT.md#standalone-hub-fallback) and
[upstream read-only reply request](https://github.com/llcoolkm/arrhythmia/issues/2).

The owner physically observed on 20 December that the Rhythm connected and
drums played cleanly while the FM-1 said Reload Rhythm. Switching projects
and back restored samples; warm Rhythm-only USB reconnect still required a
manual pattern reload. This is historical evidence of manual recovery,
**not** proof of automatic selection on an updated pair.

The current firmware also has not been shown to expose a durable card and
pack identity for this contract. The adapter must establish the stable
library ID and verified pack inventory; if not available, show the exact
saved pack/project target as **unverified**, and do not enable a restore.
A repeated name cannot prove a match. A native Duplicate Pack might copy a
future identity marker: the synthetic test refuses two slots claiming the
same pack ID or two IDs claiming the same slot. Actual marker provisioning,
media replacement and native duplication must be investigated before any
automatic selection is implemented.

## Selection flow

1. Freeze the target from [SM2's index](SONG_MANIFEST.md) using its exact
   song UUID and current verified logical revision. Duplicate names remain
   separate choices with pack and project labels. A stale index, legacy
   unverified entry, wrong card, ambiguous binding or requested revision
   that is not the selected verified revision does not open. Previous Versions
   requiring off-slot native snapshots are SM5/SM7 work: do not choose a
   different revision by guess.
2. Preserve any unsaved edits (or stop and ask the owner); require the verified
   card identity, exact pack mapping, a connected current link, explicit
   stopped transport and no known queued project. A blocked gate may expose
   the target for manual inspection, but cannot give a handoff.
3. On supported manual flow, display the requested **card pack index
   (zero-based), pack name/verified ID, and project slot (one-based)**. The
   owner opens that pack in Rhythm Shift + Projects and selects the project
   using the normal Projects view, checking the actual active/not queued
   project; if confirmation is absent, stay on manual selection. The panel
   adapter resolves pack index into the displayed pad/page (the internal
   pack occupies the first pad; don't treat the card index as a pad number).
   The gate generates instructional text, not button presses or MIDI.
4. Require a fresh explicit owner confirmation of the exact active binding
   while stopped, not merely a matching Program Change. Then independently
   re-read the exact committed revision and all referenced files, including
   their native project bytes, sidecar generations, checksums and actual
   feature coverage. A read or echo from before this confirmation cannot pass.
5. Hand off once as **owner-confirmed-not-device-verified** only when the
   same link, library, unique pack mapping, manually confirmed binding,
   stopped/no-queued transport, preserved edits and event sequence still
   match. The receiving SM7 adapter must recheck the lease before any
   restore, must not automatically Save, and must continue to represent
   applied-state uncertainty honestly. This status is not an authoritative
   hardware proof, a restore action, or permission to overwrite a project.

## Pure interface and freshness lease

Create one `createSongSelectionGate()` per controller lifetime, with no
second parallel gate. Its methods return detached snapshots or a detached
handoff; editing a returned object doesn't change its internal state.

- `begin(index, {songId, revision}, context)`: retires any previous request,
  picks the exact verified SM2 revision for dock/bridge, and returns a plan
  with a new positive request ID, target and either `blocked` or
  `await-owner-selection`. The context comes from the real adapter:
  `{connected, libraryId, packInventory, linkEpoch, sequence, transport,
  queued, edits}`. `packInventory` is the independent observed list of
  `{packId,packSlot}`, never generated from the manifest itself. The
  transport must be `"stopped"`, `queued: false`, `edits: "clean"` or
  `"preserved"`. An unknown value blocks; the core does not stop or save for
  the owner. On later operations, context also includes the exact manually
  confirmed `binding`. A known openable manifest is not a hardware ID.
- `observe({requestId,linkEpoch,sequence,kind,...})`: serialize gate-relevant
  events in causal order. Use a contiguous, non-wrapping sequence within the
  live link, bound to the original request, not a timestamp or newly stamped
  reply. Duplicate/older or another-request events are ignored; gaps, changed
  epoch, unknown events or stale context retire the proof. Do not omit
  invalidating events. Reconnect must establish a fresh epoch and request;
  do not recycle the gate/request counter while old callbacks can arrive.
- Events `program-change`, `project-queued`, `project-applied`,
  `pack-changed`, and `stop` clear any confirmation, even same-slot reloads.
  `browse`, `directory`, `file-read` and `midi-echo` provide no authority.
  If directory/settings observations indicate a change, emit the change event.
  `link-lost`, `library-changed`, `transport-start`, `transport-unknown`,
  `edits-changed`, `cancel`, `timeout` retire the entire request. The
  adapter should cancel pending reads, preserve live edits and expire the
  temporary gate rather than retain an abandoned confirmation.
- An `owner-confirmed` event carries `settled: true`, the owner-confirmed
  exact `binding` and fresh stopped context at that observation sequence. It
  moves to `await-readback`. The adapter starts a new independent manifest
  and dependency check bound to this confirmation. A `revision-verified`
  event carries the original `confirmationSequence`, current context and
  SM2 `record` with actual evidence and matching committed readback. A
  wrong/older confirmation lease never passes. Any failed/changed readback
  requires a new index and confirmation; no automatic fallback. Only the
  full verified result moves to `manual-ready`.
- `takeHandoff(context)`: returns the exact target and manifest once, only if
  still `manual-ready` and context exactly matches the last observation
  sequence. Any unseen event, changed binding, transport or identity retires
  the handoff. Calling while not ready returns null. The result carries the
  request, epoch and sequence lease; the caller must not hold it indefinitely
  or apply it after a newer event. No command is sent by this method.
  `snapshot()` reports state/reason without consuming a handoff.

The only accepted authority is the explicit manual sequence above. There is
intentionally no "automatic applied" capability enum or invented wire
message. A future device proof must be separately negotiated, verified and
tested against an actual paired firmware implementation.

## Verification

```sh
node --test tests/store/song-selection.mjs tests/store/song-manifest.mjs
```

The synthetic cases exercise duplicate display names (choose exact ID),
wrong card, duplicate pack marker, unknown/reordered identity, reused slot,
unresolved edits, unknown/running clock, queued/replaced and same-slot
reloads, stale callbacks, context gap/link loss, and exact whole revision
readback (including a changed take). These prove the decision gate, not
hardware support. Existing [physical bench rows 1.7a, 1.48 and 2.6](BENCH_SESSION.md)
still require actual installed build, topology and observed first
notice before manual reselect. For FM-1-led playback record as-found Rhythm
Clock Rx (pad 31), Tx (pad 32), Program Change Tx (pad 30) and Tempo Sync if
visible; matching BPM or transport lamps alone does not prove external clock
follow. Leave clock following unverified if not observable. No live card
changes or flashing to prove this contract.

## Native FM-1 guide for a legacy saved project

This is a **manual selection rehearsal adapter**, not the verified SM2
song-ID handoff above. From FM-1 HOME+SEQ, select the exact saved
pack/project row, SEL detail, EDIT Inspect, then K3 right (Guide).
Inspection must have finished its CRC-checked native read and directory;
the guide freezes that displayed numeric location and the observed native
file CRC. It uses a temporary leased page and no persistent identity
marker. Optionally, before K3 Guide turn K2 right (All), press SEL and
wait for the deduplicated native PCM scan. Only a completed scan with
every referenced native slot valid and no missing, reserved or unknown slot
is retained for the guide. With a complete reference plan, K2 All also
reads all listed Parts/Knobs archive generations for the target project,
including backups, and records their full transfer CRCs independently of
audio validity. Archive counts are shown separately. The guide only
retains a fully completed scan; otherwise the check remains native-file
and directory only.
Preserve any unsaved edits explicitly on the Rhythm before manually changing anything. The guide itself sends no PC, Save, Start or
pack-select commands.

1. On the actual Rhythm, use Shift+Projects to choose the displayed card
   pack, then SEL on the FM-1 to request a fresh ordinary settings reply.
   The mint locator marks the requested **physical pad**, not a live LED.
   Row 1 starts at the upper left; row 4 is the bottom. Internal memory
   is Pack 01 / pad 1; SD folder 00 is Pack 02 / pad 2; SD folder 30 is
   Pack 32 / pad 32. Do not add another offset for the internal slot.
   In Packs View with SD present, if the target is not white, tap it to
   prepare the load, then press Rhythm PLAY **in Packs View** and let the
   loading animation finish. Once the requested pad is steady white,
   press FM-1 SEL. If it was already white, do not press PLAY; the
   current pack cannot be reloaded in Packs View. If no SD and selecting
   internal memory, use SEL to check without opening Packs View.
   A different reported pack stays on the pack step; no project
   selection can be confirmed until the desired pack is observed.
2. Press Rhythm PROJECTS; select the page using UP/DOWN, then tap the
   highlighted target (no Shift or PLAY). Project 32 is page 1/pad 32;
   Project 33 is page 2/pad 1; Project 64 is page 2/pad 32. The guide
   shows page and physical row/column as well as the song's project
   number. A glowing steady-white pad identifies the owner's selection,
   whereas a flashing queued pad is not settled. Even on the same slot,
   a fresh observation matters.
   The guide waits for a new low project notice from the ordinary native
   MIDI path or an accepted applied-slot beacon after the pack check.
   The first periodic beacon after a pack reset establishes a baseline, not a
   fresh selection. Queued/high notices, a stale notice from before the pack check, or the
   wrong slot do not permit confirmation. A low event alone is still not
   proof the desired revision is active.
3. Check the actual Rhythm screen and press SEL on the FM-1 only when
   the expected project is active, stopped and not queued. Busy recalls
   and confirmed writes are not interrupted; retry manually. A second
   fresh settings reply must still report the same pack and current
   reported slot, then read the exact saved RUSE file again through the
   ordinary full size/packet/CRC gate. Compare the full observed CRC with
   the preselection file observation. If the native CRC matches, request a
   fresh PCM directory. Compare the ordered slot/name CRC and row count for
   all native base/flip references and every recognizable Parts/Knobs archive
   generation for that project. A renamed or moved referenced sample, or a
   newly listed/removed archive, invalidates the earlier file plan; unrelated
   files do not. **Song file names differ** means re-inspect before continuing.
   This directory check alone is only locator evidence. If the directory
   matches and a complete K2 All scan was retained, reread every referenced
   native PCM slot and same-project listed Parts/Knobs archive from the
   same target pack; compare each full CRC with the original. The archive
   transfer CRC confirms byte equality only, not structurally valid archive
   contents, embedded take references, or which generation loaded.
   Nothing is loaded or played. Progress is shown during the second pass.
   A different CRC or invalid WAV is reported as Native PCM differs; a
   read failure retires the attempt. Native changes skip the PCM comparison
   instead of treating old references as current.
4. After the last read, request fresh ordinary settings again while stopped.
   The same observed pack and previously accepted project notice must still
   match; addressed files may stay readable even if the active pack silently
   changed. A different pack, interrupted link, clock edge or missing reply
   retires the check instead of publishing a matching result.
   Only after this sequence does the guide display Owner confirmed,
   Reported pack/slot match, and Saved file CRC matches or changed.
   **File name CRCs match** indicates the relevant directory check alone.
   An optional **Native PCM CRCs match** or **Native PCM differs** line
   reports the second-pass result after the directory check. When archives
   were included, **PCM + archive CRCs match**, **Archive CRCs differ** or
   **PCM / archives differ** distinguishes their byte comparison. None is
   a saved-revision certificate.
   **Applied revision unknown / Whole restore unverified / Open blocked**
   (or the combined **Applied / restore unverified** line) remain explicit.
   The stock settings reply has no request nonce; the adapter can drain old replies but cannot certify their freshness cryptographically. A matching saved-file CRC is not a comparison with
   the applied live RAM, not proof of unchanged card identity, and not
   a durable expected song revision. Actual project selection is entirely
   the owner's operation using normal Rhythm controls. Ordinary deferred
   rack/parts/take recall waits until the guide is exited, so repeated
   selection notices cannot reload the sidecars behind the guide. When
   every result line matches, the footer offers **SEL Open**: it leaves
   Songs and runs that recall at once for the checked pack and project
   ([SONG_OPEN.md](SONG_OPEN.md), #1016). Otherwise **Open blocked**
   stays, and after HOME/SEQ exit a Buddy Track 2–8 or Kit in front uses
   the normal recall path.

While the guide is awaiting the owner's action, ordinary pack/project
edges may update the target observation, but a changed pack resets the
project-notice evidence. Any new such edge during the confirmation reads
or after a result retires the guide. Playback, link/context loss or an
unsafe recording state retire the attempt; late packets cannot publish.
SEQ/HOME exits, K3 left cancels including during PCM recheck, and there
is no automatic retry or save.
A read error or no memory leaves Open blocked. The guide is not an SM6
verified handoff; SEL Open recalls the Buddy sidecars, not the native
project's contents, so it is not full SM7 restoration.

Sources: Novation's [SD folder layout and pack position diagram](https://support.novationmusic.com/hc/en-gb/articles/4402771846930-Manually-setting-up-Circuit-Rhythm-SD-card-packs), [pack loading and card handling](https://userguides.novationmusic.com/hc/en-gb/articles/26207088302482-Managing-your-data-on-the-Circuit-Rhythm), and [Projects view instructions](https://userguides.novationmusic.com/hc/en-gb/articles/25494352325138-Circuit-Rhythm-Learning-the-basics). The LCD uses a mint target instead of white because it is a locator, not a live LED observation; the actual white/queued state is checked by the owner.

Owner bench: start stopped with a known backed-up song, inspect an
inactive pack with a duplicate title, and follow the exact guide above.
Use one already-active white target and one different loaded pack. Use
two saved disposable projects on the page 32/33 boundary. Verify the
highlighted locator points at the corresponding physical pad. If the
target is already white, skip PLAY; if another pack is targeted, select
and load it only in Packs View. No playback is needed in Projects View.
First deliberately select the wrong pack and slot, then select correctly.
Record the as-found Clock Rx (31), Tx (32), Program Change Tx (30) and
Tempo Sync if visible. Observe whether native slot notices arrive after
the pack check; if no notice is observed, don't infer application from a
successful file read. Try same-slot reload, queued request, an unrelated
project change and an unplug during recheck. For a complete native
sample-only fixture, first use K2 All / SEL, then follow K3 Guide; record
whether the second pass completes and CRCs match. No physical replacement
or write is needed for that bench. The compiled hub negative case changes
a same-name, same-length PCM copy between selection and recheck. It
must detect the change even when the native RUSE CRC matches. Separate
USB-only warm reconnect (leave the same SD card inserted) from
a wrong-media trial (power Rhythm off before inserting a different
disposable backed-up card; power it on again before loading). Swapping
cards while powered can produce undefined results. Do not remove a card
during save/load. The guide cannot prove a stable card ID; a cold different
card must never be treated as verified song identity even if names match.
No card modifications or automatic selection are requested by the guide.

### Existing parts and take recall after an applied notice

The separate live hub recall path now refuses to begin a parts file
session if its fresh settings reply discovers a different pack and thus
invalidates the previously applied project. Bind the listing, deferred read
and publication to that known pack and project; another applied notice is
required. A first settings observation (no previous pack) remains allowed.

`HubRackSave` in `tests/linked/test_hub_rack_save.py`
uses the compiled FM-1 host and shipped Grid module with disposable card
fixtures: same native title and slot, same CB Parts and CB Take filenames
and slots, but distinct rack patches, part counts and silent take lengths.
A → B → A and a fresh applied notice after reconnect restore the exact
pack's parts and its CRC-bound take, without writes or playback. A missing
or corrupt parts file never inherits the old rack; a changed take leaves
its audio empty instead of substituting the previous pack's take. The
warm applied PC is injected as transport evidence, not generated by Songs.
A cold B rig additionally receives the real shipped Grid module's applied
beacon after the stand-in changes stock RAM, then recalls the same rack,
parts and take. This does not verify the Rhythm's physical applied-state
semantics or a full manifest-based Open. Buddy Play knob recall, native project contents,
other dependencies and actual hardware remain separate evidence.

The integrated `HubSongBrowser.test_manual_guide_then_recall_same_named_project_in_other_pack`
uses those same two distinct sidecar fixtures under identical native titles,
slots and bytes. On warm A → B → A, the compiled guide observes the pack,
accepts the shipped Grid's fresh applied parity, and re-reads the exact
native file after SEL. There are no background sidecar reads while the
guide is active; leaving it and selecting Track 3 reads the target parts
and CRC-bound take exactly once. The FM patch, part counts and silent take
lengths match the selected pack. No PC, transport command or card write
is sent. This demonstrates the manual guide and ordinary recall can work
together, not a manifest-based Open or a physical dock result.

### Buddy Play is a separate knob-file recall

On the compiled Blunt + FM-1 hub, test the same native slot/title and the
same CB Knobs filename/slot in different packs, with different saved
cutoff values. Each confirmed pack/project recalls its own file on PRESETS;
missing/unreadable files use defaults, and a late old footer cannot prepare
tracks. Even an edited session that never had a confirmed project belongs
to its observed pack and link: a changed pack or lost link retires those
rows before the next preset lookup. Same-pack settings refresh preserves
unbound local edits; neither a new pack nor a new link silently applies
those edits. The currently selected preset is a playing aid, not song
identity. `BuddyPlayProjectFollow` exercises this on the compiled hub,
not physical dock and not an automatic manifest-based Open.

### FM-1 native Save As readback guide (software rehearsal)

From Songs, highlight the currently selected native source, tap SEL and EDIT
to inspect it, then turn **K4** toward Check. The separate read-only guide
requires SEL to acknowledge the backed-up disposable-pack condition. It
checks the actual stopped pack and observed source slot, reads the native
and PCM directories, and finds the first unlisted native project destination
with no Parts, Knobs, title or bridge JQ state (including malformed members
of those families). It refuses malformed directory evidence or no clean
project slot, rereads the source, and rechecks the pack before giving
instructions. It asks the owner to toggle Track 1 /
Pattern 1 / Step 4 in native Note View, then from native Projects arm
SAVE **once** and tap the indicated project page/pad **only if still empty**.
Never press SAVE twice or select an occupied destination. If SAVE has already
succeeded but the guide has no new notice, reselect B while stopped, never
press SAVE again. If the pack or slot
is not what the guide expects, cancel rather than proceed.

After an observed new destination notice, SEL initiates independent reads:
the current pack, native project directory (only the announced destination
may have been added), source exact file CRC, destination valid RUSE v1 and
the specified hit-mask toggle with the checksum of all 2,047 other step
masks unchanged. A fresh PCM directory must still show no state for B.
It checks the pack again before reporting the result; existing orphan
state is never deleted or reassigned.
No Program Change, transport Start or SAVE/upload command is issued by
this guide. The preflight is a bounded observation, not a reservation:
the owner must confirm the destination is still empty. The result verifies
native file/mask evidence only, not the physical SAVE gesture, all native
parameters, card identity, a cold restart, Buddy sidecars or a saved whole
song. Keep the copied-directory positive and negative controls below for
full independent acceptance.

### Duplicate a song (FM-1, same guide)

The Rhythm has no single-project Duplicate; Novation documents Duplicate for whole packs. A project is copied by saving it, unedited, into another slot. On the guide's first screen (**Native Save As check**), press **EDIT** to switch to **Native Duplicate check**; EDIT again goes back. SEL begins as before and the guide finds the first clean empty destination. Then, instead of the step edit, it says **Keep the source unedited**: from native Projects, arm SAVE **once** and tap the shown page/pad, only if it's still empty.

After the destination notice, SEL re-reads the source and destination. Duplicate passes only when the destination is newly listed, the source is unchanged, and the destination's **whole file** has the same CRC32 as the source (**Exact copy of the source**, **Whole file CRC matches**). An edit anywhere, including the Save As step, refuses with **Not an exact copy**. From the passed result, **SAVE Buddy copy** gives the copy its own Parts and Knobs files under the guards below, then the title editor (**K4 left Name** on the copy, which is now the applied project) gives it its own name. A copy needs a different title from the source. Like Save As, nothing here sends a native SAVE, Program Change or transport, and the CRC proves file bytes only, not that the owner's gesture or a cold load happened.

Test: [`test_song_native_duplicate.py`](../tests/linked/test_song_native_duplicate.py) covers an exact copy (verified, no write, no Program Change), the Save As step edit and a sample-slot byte change (both **Not an exact copy**, and SAVE copies nothing), EDIT back to Save As, and the Buddy copy giving the duplicate its own `CB Parts 02` and `CB Knobs 02` with the source's files kept.

### Owner-only native SAVE positive control (pending)

For #1014/#1017, use a backed-up disposable card, stopped Rhythm, browser
closed and a reserved empty destination B, never an occupied slot. Record
builds, pack and source A's exact saved native bytes. Make one unmistakable
native step edit in RAM on the disposable project; verify the edited field
would distinguish B from A. In native Projects View, arm SAVE once, then
tap B (not a second SAVE, which overwrites the previous slot). A green
confirmation is a cue, not a receipt. An armed-and-canceled save must not
produce a new verified revision. Independently read B's native file and
check the edited field and A's unchanged bytes. If inspection requires a
workstation copy, label it bench instrumentation. Cold boot, deliberately
select away from B, then return to B so auto-resume cannot masquerade as
reopening. Confirm native playback/edit, saved parts/rack/CRC-bound takes
and Buddy Play knobs separately; keep full named Open and manifest commit
blocked until all required receipts and applied evidence exist. Do not
perform this procedure on a user's working card or from an agent.
For independent **file evidence**, take four ordinary local copies of the
complete `Sessions` directory of that same disposable SD pack: before
the edit, after arming and canceling the native Save, after saving to
empty B, and after the cold off-target/reselect check. If Buddy Grid
is open, press Projects to exit without saving, then Projects again if
needed to reach the native picker (not Buddy SAVE). If collecting the
canceled copy requires powering off, reload A, verify its original
state and recreate the edit for the successful Save As trial; never
assume the RAM draft survived. Score native B independently of Buddy
Parts and Knobs: native Save As does not establish that A's slot-scoped
sidecars were copied. Test cold Buddy recall using a slot with its own
verified sidecar files, or separately prepare B after the native-only
result. Before handling the SD card, preflight the checker on an ordinary
local Windows Python 3.12 copied-directory synthetic fixture
(`python -m unittest discover -s tests/store -p test_native_save_proof.py`);
no WSL or physical card is needed for this preflight. Do not use four
aliases or hard links to the same files. Never use the actual card path
with the checker. Choose a single in-range step to toggle (e.g. Track 1,
Pattern 1, Step 4 from empty to hit; for an existing hit use `--expect off`).
Do not change other step masks. Record as-found Clock Rx (pad 31), Clock
Tx (pad 32), Program Change Tx (pad 30), Tempo Sync if observable, actual
installed builds, topology, and owner's observed native gesture.

With the four copied folders, the read-only bench tool reports whether
the native file evidence meets the positive/negative controls:

```sh
python tools/native_save_proof.py --before "/local/before/Sessions" --cancelled "/local/cancelled/Sessions" --saved "/local/saved/Sessions" --cold "/local/cold/Sessions" --source 6 --destination 7 --track 1 --pattern 1 --step 4 --expect on
```

Source and destination are one-based project slots (file prefixes
`05_` and `06_` in this example). All supplied `.ncs` files must have
unique valid numeric slots and complete RUSE v1 headers. The checker
requires the canceled copy to match the baseline byte-for-byte, the
saved copy to add only B while preserving every existing native file,
the selected hit mask to toggle in the expected direction (no other
step's low-six hit bits change), and the cold copy to match the saved
inventory and bytes. A changed or unknown slot, wrong edit, refusal or
incomplete/aliased copies exit unsuccessfully; it writes nothing.

`native-save-copy-check-passed` is only `copied-native-bytes-only`: it
cannot attest that the owner performed the gestures, that the snapshots
are independently acquired at those times, that B actually loaded in
RAM, or that audio, non-hit parameters, sidecars and Grid FX are restored.
Record physical observations separately. It is not a live SAVE receipt
or a whole song publication gate.

See [Novation's native project Save procedure](https://userguides.novationmusic.com/hc/en-gb/articles/26207088302482-Managing-your-data-on-the-Circuit-Rhythm) and [loading after power-on](https://userguides.novationmusic.com/hc/en-gb/articles/25494352325138-Circuit-Rhythm-Learning-the-basics).

### Save the current Buddy sidecars together

In Songs, select the **currently applied** Rhythm project's title, choose EDIT
to inspect it, then press SAVE in the ready single-dependency detail. This
explicit action freezes the Buddy rack/parts and the project-bound Buddy Play
knob rows together; it verifies the Parts file first (including assigned take
references), then writes and independently verifies Knobs. Prepare both by
opening the Grid recall and Buddy Play presets first. Save any newly captured
assigned audio separately before this operation. A missing row binding,
pending recall, wrong project, unknown/running transport, recording or
insufficient track memory refuses the operation before writing.

The result is **Buddy parts + knobs saved**, not Song saved. This does not
save the native Rhythm project, publish a whole-song revision or transfer a
song to a different slot. An interruption can leave the first sidecar saved
and the second unverified; the panel reports that partial result and does not
retry automatically. SEQ exits and stops the remaining not-yet-started Knobs
operation; an already-started writer drains under its existing guards.
Physical hardware acceptance is still pending.

### Copy verified Buddy files after native Save As

After the read-only native Save As guide reports that destination bytes were
checked and the original native file was unchanged, press **SAVE** to enter
the separate Buddy copy confirmation. Confirm the displayed source and target
with SEL. This does not issue a native SAVE. It independently lists both
project sidecars, rejects missing or ambiguous source generations, refuses
any existing destination sidecar or title/JQ state, leases RAM for both exact source files,
and independently verifies any Parts-referenced take WAVs before writing.
Duplicate preset hashes inside a Knobs archive refuse the entire copy even
if its transport CRC matches, consistent with offline song-file verification.
Both copied files get names scoped to the already-selected new project,
in free PCM slots not referenced by any listed saved native project in the pack.
Before opening a write, the FM-1 checks all complete supported native files
(including base sample and active Sample Flip references), rechecks directory
membership/names and the verified source and destination CRCs, and refuses
missing or unsupported evidence or fewer than two safe slots. Each write
then requires another strictly parsed native project-directory listing
matching the sealed entry count and name/slot CRC, followed by a fresh PCM
listing and pack check. Newly listed title or bridge state for B also
refuses the remaining copy, including after the first file. A newly listed
project (even after the first copy)
refuses the remaining write rather than filling its potentially referenced
missing sample. This is observed saved-file evidence, not atomic protection
against unseen same-name in-place rewrites, edits between observations or
unsaved native RAM. Source bytes, generations and unrelated card
files are preserved. The pair and shared take dependencies are rechecked
after both writes. Take references in the same pack are shared, not
independent new take files. Reload the destination to recall its copied data.

SEQ closes the view and cancels pending work. Already-started destination
writes drain under the existing writer rules, and a mismatch, timeout or
clock edge stops subsequent writes. A partial or unverified copy is not
a complete song; it is never automatically retried. Back up disposable
media before a physical check. Simulator/hub evidence is separate from
native SAVE and physical powered-dock acceptance.

### First durable title on the Rhythm card

On the paired FM-1 Songs screen, stop the Rhythm, select its confirmed current
saved project, SEL then EDIT Inspect. With no existing title record, turn
K4 left to open the name editor. SELECT/SEL adds characters, K1 moves the
insertion point, K2 changes the character bank, SEQ backspaces and HOME cancels.
SAVE explicitly writes the name (1–64 UTF-8 bytes). It first lists every
saved native project in the pack and reads each complete RUSE file, including
base assignments and active Sample Flips. A PCM slot referenced by **any** saved
project is excluded even when its sample is missing. The project directory is
checked again and the original selected file is re-read before the existing
verified writer checks the active pack and chooses an unlisted, unreferenced
slot. Before opening it, the writer matches the sealed native project
directory again and rechecks PCM occupancy and the active pack. Incomplete
reads, unknown reference formats, changes observed during
the check, or no safe slot refuse the write. On a large pack this scan may be
slow; SEQ or HOME cancels before the writer starts. It never modifies or saves
native project files, overwrites an existing title, or starts playback.
This checks saved native files, not unsaved edits or unobservable concurrent
changes, and is not an atomic card transaction.

The reserved `CB Title PP-0001.wav` is a silent 48 kHz mono WAV containing
a fixed `cbnm` chunk: CBN1, version 1, card pack index, zero-based project
slot, title byte length, observed native CRC32, 64 bytes of padded UTF-8,
and CRC32 of that record. The write requires an exact named-slot readback
and final pack check. On a later inspection the complete title file is
read again and the native file is re-read after the marker. Only its matching
native file CRC, binding, record CRC and format allow the name to appear in the detail header. Missing, ambiguous,
corrupt or stale title records never replace the native directory label.
The title is hidden from Buddy playable sample lists. One free PCM slot
is needed; no marker is automatically reclaimed or overwritten.

This first-title route is **not** a library UUID, full revision/manifest,
native SAVE, or proof of hardware behavior. A new native SAVE with different
bytes invalidates the old marker. [Explicit rebind](SONG_BROWSER.md#keep-the-name-after-editing-a-saved-pattern)
lets the owner confirm a name for the changed file. The writer rereads the
previous title byte for byte and appends a new generation without overwriting
it. Generations 2–128 use CBN2 with the generation in the former version byte,
covered by the record CRC. The four-digit filename suffix must match it.
Both readers require contiguous unique locators beginning at 0001 and check
only the newest record against the native file. A broken history or stale
newest record gives no verified title. Earlier firmware that only understands
CBN1 will treat multiple title files as ambiguous. Full publication,
physical Save As, and complete restore remain separate work.

### Browse saved titles

From the Songs list, turn K2 right for **Saved titles**, K2 left for native
directory names. EDIT filters the selected view; K3 in the editor selects
this pack or all packs. The title view reads each pack's reserved PCM
locators, then checks only unique, listed title candidates against their
complete native file bytes. Missing, duplicate, invalid and stale markers
are excluded; the pack's PCM and native directory listings are checked again
before showing results. Duplicate titles at distinct pack/project slots
remain separate rows. The full title is searched, even if the 48-byte list
preview is shorter; EDIT Inspect reads the complete title again.
Select a row and EDIT Inspect before guiding a project change or saving.
If its title record changed since the scan, the actions stay blocked;
SEQ rescans the list. This is a read-only, potentially slower view that
does not select a project or establish whole-song identity. Native directory
search remains available without reading any project or title files.
