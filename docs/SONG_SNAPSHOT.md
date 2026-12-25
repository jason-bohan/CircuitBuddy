# Retained song snapshots from a local copied pack

Part of [SM5 #1014](https://github.com/jason-bohan/CircuitBuddy/issues/1014).
The [snapshot tool](../tools/song_snapshot.mjs) is a standalone offline adapter for the [prior-revision retention contract](SONG_SAVE_TRANSACTION.md). It preserves independently verified dependency bytes outside the source pack, so changed native project bytes in a later save cannot masquerade as the old revision. It is **not** a live Rhythm backup/restore workflow, hardware identity check, or a substitute for the complete card backup.

## Use only a local copy

Copy the pack to an ordinary local computer folder first. The source must contain its actual `Sessions` and `PCM` directories; numeric session filenames map to one-based project slots, PCM filenames to zero-based sample slots. Supply an independently retained, canonical [expected manifest](SONG_PUBLICATION.md) for the exact previous verified revision. Do not generate an expected manifest from a potentially already-changed native slot. Do not point either source or destination at the physical Rhythm card.

With Node from the repository's normal test toolchain:

```sh
node tools/song_snapshot.mjs retain-copy "/path/to/local/copied-pack" "/path/to/expected-manifest.json" "/path/to/new-local-backup"
node tools/song_snapshot.mjs verify "/path/to/expected-manifest.json" "/path/to/new-local-backup"
```

On Windows, use the corresponding quoted local paths. The destination's parent must exist, the destination must be a **new** directory outside the source tree, and neither command overwrites a source or existing backup. The tool reads the canonical expected manifest and uses the [byte observer](SONG_FILE_EVIDENCE.md) on independently listed copied filenames. Wrong or duplicate slot, changed digest, bad format/generation and mismatched take reference refuse retention. Current support is the standalone dock file formats the observer validates; unsupported hosted engines, bridge archive dependencies and incomplete feature trees fail closed. The expected binding identifies the chosen offline copy's logical scope only; it does not prove that a physical pack, card or project is active.

## Independent copy and cold verification

- Once all source dependencies are verified, create a new directory, using exclusive local file creation. Read each source again and compare full length/checksum before copying it. Publish no completed archive if source bytes changed.
- Exact dependency contents are stored as separate opaque `dep-NNN` objects, not reused native/PCM filenames or paths. Re-read the new object and compare the full digest after writing. Flush each file before closing it.
- Write `archive.json` last, with a fresh snapshot ID, the exact manifest and object mapping. Independently re-read the metadata and each object through the same format and dependency observer, supplying actual measured size/checksum to the existing retained-snapshot verifier. An interrupted copy may leave a partial new directory; verification refuses it, with no automatic repair, overwrite or deletion. Choose another new destination for a retry. Local file flush does not prove physical SD-card or filesystem crash durability.
- Cold verification requires the independently expected manifest, not just a claim inside the backup. Recheck native base and explicit Sample Flip references, Parts/take links, file formats and generation from the retained objects, even for an old archive created by a hash-only writer. Valid object hashes alone cannot authorize missing dependencies. The archive mapping is scoped to retained objects, not a live inventory or proof of absence. Refuse missing/extra object inventory, symlinks/nonregular files, changed bytes, ambiguous object keys, malformed metadata or conflicting revision. It does not modify the backup or source.

A success receipt explicitly states `retained-verified` and `offline-copy-not-live`. This proves the retained byte copy relative to the expected manifest, not native save, applied project identity or independent semantic feature completeness. Only a live transaction with the additional current-project, transport and evidence gates may decide what can be saved. There is deliberately **no live restore command**.

## Export recovered song files to a fresh offline folder

The previously retained revision can be materialized without using a changed
source pack or overwriting the snapshot. Supply the independently expected
manifest and a **new ordinary local directory** outside the retained archive:

```sh
node tools/song_snapshot.mjs export-recovery "/path/to/expected-manifest.json" "/path/to/local-backup" "/path/to/new-local-recovery"
```

The tool first verifies the entire retained tree. It rejects unsupported or
ambiguous names, including native filenames whose numeric slot does not
match the expected project, then writes the exact verified dependency
bytes to new `Sessions` and `PCM` folders, using exclusive files. It
independently lists and reads the exported files, verifies the full
manifest digests, native/PCM formats and Parts/take references, and
re-verifies the original snapshot before returning
`recovery-copy-verified` with scope `offline-copy-not-live`. A corrupt
object or wrong expected revision refuses before creating the destination;
an interruption may leave an incomplete new folder. No auto-repair,
overwrite or deletion. This is not a publication marker or a live SAVE
receipt.

**Recovered song files are not a complete Rhythm pack.** They do not include
unlisted projects or samples, the pack's metadata, its separate Grid FX
bank, or all other content from a full card backup. Do not install this
folder or point the export at the actual Rhythm card. The exported files
are for local recovery inspection and the disposable linked test hub; a
safe live adapter and physical validation are still required.

## Prepare an independent Save As / Duplicate work copy

For a verified standalone revision in a disposable **local copied pack**,
prepare a second song alongside the source dependencies, without changing
any file in the source. Supply the independent expected manifest and a
small proposed-identity JSON file, for example:

```json
{"songId":"22222222-2222-4222-8222-222222222222","name":"New Song","projectSlot":9}
```

Use a genuinely new UUID, a portable 1–16 character ASCII title, and a
different one-based project slot (1–64). These are proposed identifiers
for the offline pair, not verified live card or song identity.

```sh
node tools/song_snapshot.mjs duplicate-copy "/path/to/local/copied-pack" "/path/to/expected-manifest.json" "/path/to/new-identity.json" "/path/to/new-local-work-copy"
```

The command checks the entire observed source slot inventory before
creating anything. An occupied project or any orphan Parts, Knobs, title
or bridge archive family for that destination blocks the copy, even when
the archive name or payload is malformed, matching the native Save As
guide. Ambiguous or unmapped native filenames, hosted engine dependencies,
stale expected bytes or insufficient PCM slots also block the copy. It reserves distinct unused PCM slots for the duplicate's
assigned takes and Parts/Knobs archives. It excludes every occupied slot
and every supported native base/active Sample Flip reference in every saved
project, even when the referenced sample file is missing. Unreadable/unsupported
neighboring projects refuse the allocation; the native files and directory
are rechecked before creation and again before success. Ordinary native
samples are shared at their exact existing slots. A take that also serves
as native PCM is relocated in the
duplicate's known RUSE v1 base and active Sample Flip reference fields;
the matching Parts reference gets the new slot, while size and audio CRC
remain unchanged. Other native bytes, including unproven internal title
fields and dormant step bytes, are not edited. The proposed title is
written in the new manifest and copied project filename.

The new folder contains the original and duplicate's exact dependency
subset; it is **not a complete pack and must never be installed or written
to the Rhythm SD card**. It contains no unrelated songs, pack-wide Grid FX
bank, pack metadata or native SAVE acknowledgment. Every source dependency
is read independently, both output manifests are independently observed
against the actual new files, and the original source is checked again.
An interrupted copy leaves only a new incomplete folder, never a source
overwrite. Do not use a path on the actual device or reuse a destination.

The JSON receipt reports `duplicate-copy-verified`,
`scope: "offline-copy-not-live"`, `stage: "unpublished"`, and the exact
original and candidate manifests and observed file identities. It does
not publish either song, certify all feature semantics, prove the UUID is
unused across other libraries, or grant live selection/save authority.
The compiled-hub regression starts from the work-copy files, verifies
both slots recall the rack, notes and take, and checks that altering the
copy's take cannot damage the original. The saved native project is a
RUSE v1 fixture, not a physical native SAVE.

## Prepare a whole local copied-pack Save As

Use the same identity and independently expected manifest when you want to
keep the entire source pack alongside the independent duplicate, rather
than exporting only the two songs' dependencies:

```sh
node tools/song_snapshot.mjs duplicate-pack-copy "/path/to/local/copied-pack" "/path/to/expected-manifest.json" "/path/to/new-identity.json" "/path/to/new-local-pack-copy"
```

This opt-in variant preserves every original regular file, including
unrelated native sessions, PCM, older archives, metadata, the Grid FX bank,
and empty directories. Only the new project's native file and independent
take/Parts/Knobs files are added; no original file is rewritten. The
same slot allocation (including missing references and orphan archive families) and
exact A/B dependency verification apply. All original and added file lengths and SHA-256 digests are checked against
the independently enumerated source and destination trees, including files
outside the song manifest. Empty files are retained. The output must be
a fresh directory outside the source. Symlinks/nonregular entries,
case-colliding or nonportable paths, unsupported hosted dependencies and
trees exceeding 4,096 entries, 16 nested directories or 16 MiB per file
are refused. Changes detected during the copy also refuse success; a
failed attempt may leave an incomplete new directory. Do not run against
a changing source, device, or physical card.

The receipt is `duplicate-pack-copy-verified` with the original entry count
and number of added files, still `offline-copy-not-live` and `unpublished`.
Unknown assets are preserved as opaque bytes, not certified as recognized
features. This is a byte-verified copy of the supplied local directory,
**not an installable pack or proof of native SAVE**, pack completeness,
hardware Grid FX precedence, live identity or crash-atomic card writes.
A compiled-hub test boots the resulting files and recalls the original,
duplicate and unrelated third song with distinct rack, notes and audio.

## Recover a previous version beside the current song

Use an independently retained older snapshot **and** independently expected
current manifest of the same song ID and identical binding in a local copied
pack. The current revision must be strictly newer. Choose a new proposed UUID,
title and empty project slot as in Save As. No original song or snapshot is
overwritten:

```sh
node tools/song_snapshot.mjs recover-previous-copy "/path/to/local/copied-pack" "/path/to/current-manifest.json" "/path/to/previous-manifest.json" "/path/to/retained-snapshot" "/path/to/new-identity.json" "/path/to/new-local-pack-copy"
```

The command verifies the retained archive and current dependencies before
creating any output. It clones the entire supplied current pack, retains its
unrelated files and Grid FX bank unchanged, then adds a separate recovered
project with the older native bytes and independent take, Parts and Knobs
slots. A retained ordinary sample can stay shared only when its exact name,
slot and contents match the current pack. Missing or changed samples get
new free PCM slots; the old native base and active Sample Flip references
and Parts take references are relocated to the recovered audio. Unknown
native fields and dormant step bytes are not edited. The output is reread
against both manifests and the complete old/new tree byte evidence; the
snapshot is independently reverified. An occupied or orphan destination
(including an old title), insufficient safe PCM slots after excluding all
native references, wrong song/revision/binding, corrupt snapshot, stale
current or unsafe tree fails closed.

A success receipt is `previous-version-copy-verified`, with
`recoveredFrom` recording the retained song ID, revision and snapshot ID,
and a separate proposed candidate identity at revision 1. Current remains
unchanged; the candidate is an **unpublished offline copy**, not a
rollback of the live song or a native SAVE receipt. The snapshot has no
pack-wide FX bank, so the current pack's separate bank is deliberately
retained; old hardware FX behavior cannot be inferred. Never use the
physical card or install the output. The compiled hub reopens the actual
new copy in current → previous → current order and verifies different
rack values, notes and takes without writing.

## Separate pack-wide Grid FX evidence

The Rhythm has a pack-wide `GridFx/00_GRIDFX.ncg` file in addition to Grid FX bytes embedded in a native RUSE project. The repository's [known pack layout](../tools/afterglow_pack.py) authors 112 bytes (16 pads × 7) in both locations, at RUSE v1 offset `0x2909C`. The separate file is not a v1 manifest dependency kind. It can affect other songs in the same pack, and which bank the physical Rhythm actually applies is not established.

For an **offline local copy** and the independently expected native dock manifest:

```sh
node tools/song_snapshot.mjs gridfx-evidence "/path/to/local/copied-pack" "/path/to/expected-manifest.json"
```

This read-only command validates the exact named native project slot, RUSE v1 size/header and manifest checksum, then independently reads the unique, ordinary 112-byte NCG file. It re-resolves the project and bank and checks actual bytes again before reporting. No PCM sample content is read, and no pack, snapshot, manifest or hardware is changed. The result is a separate versioned JSON observation with scope `gridfx-bank-bytes-only`, the expected song/revision/binding, project SHA-256, embedded offset and SHA-256, pack filename and SHA-256 if observed, and `hardwarePrecedence: "unverified"`.

| State | Meaning |
| --- | --- |
| `exact-bank-byte-match` | The independently observed bank bytes exactly equal the embedded bytes. No effect semantics or hardware precedence proved. |
| `bank-byte-mismatch` | The two observed banks differ. Do not silently overwrite the pack-wide file or assume the embedded bank controls playback. |
| `bank-missing` | No NCG bank observed in the expected directory; no inference about default effects. |
| `bank-unsupported` | Not the known single 112-byte bank layout. |
| `bank-ambiguous` | Multiple candidate folders/files; no chosen bank. |
| `bank-unverified` / `project-unverified` | Unsafe, unreadable, changed, ambiguous native slot, or mismatched expected project evidence. |

A completed observation returns JSON even for a mismatch, missing or unverified state; consumers must inspect the state, not the exit code. No older `retained-verified` receipt is promoted, no restore gate is opened, and no automatic retry or repair is performed. This cannot prove atomic stability against concurrent changes, native card durability, bank precedence, or playback after a real restart. Use the result only as supplemental evidence when planning a later safe restore.

Owner acceptance remains separate: with backed-up copies of two packs containing the same saved project but already different Grid FX banks, compare the byte observer's result; later, in an authorized physical acceptance session, observe the selected bank and actual effects after selecting the project in each pack. No card modifications or overwrite are requested by this check.

## Tests

`node --test tests/store/song-snapshot.mjs tests/store/song-save-transaction.mjs`

Tests use disposable copied-pack folders, actual native/WAV fixture bytes, SHA-256 and CRC32, and the existing SM5 retained-snapshot proof. They confirm retention survives a later changed source, reject corrupted/missing/duplicate files, wrong independently expected revision, existing destination, nested destination, symlink/nonregular input and partial/tampered metadata snapshots, and legacy canonical snapshots containing matching hashes but omitted base/Flip dependencies, unsupported native headers, orphan takes or malformed WAVs. The actual adapter is also used in the [linked cold-reopen rehearsal](SONG_MANAGER_REHEARSAL.md). No hardware or user card is accessed. The live save adapter and physical acceptance remain open.
