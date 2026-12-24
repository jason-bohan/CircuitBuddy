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

A success receipt explicitly states `retained-verified` and `offline-copy-not-live`. This proves the retained byte copy relative to the expected manifest, not native save, applied project identity or independent semantic feature completeness. Only a live transaction with the additional current-project, transport and evidence gates may decide what can be saved. There is deliberately **no restore command**.

## Tests

`node --test tests/store/song-snapshot.mjs tests/store/song-save-transaction.mjs`

Tests use disposable copied-pack folders, actual native/WAV fixture bytes, SHA-256 and CRC32, and the existing SM5 retained-snapshot proof. They confirm retention survives a later changed source, reject corrupted/missing/duplicate files, wrong independently expected revision, existing destination, nested destination, symlink/nonregular input and partial/tampered metadata snapshots, and legacy canonical snapshots containing matching hashes but omitted base/Flip dependencies, unsupported native headers, orphan takes or malformed WAVs. The actual adapter is also used in the [linked cold-reopen rehearsal](SONG_MANAGER_REHEARSAL.md). No hardware or user card is accessed. The live save adapter and physical acceptance remain open.
