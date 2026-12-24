# Song Manager · independent dependency-byte observation

Part of [SM5 #1014](https://github.com/jason-bohan/CircuitBuddy/issues/1014) and [SM7 #1016](https://github.com/jason-bohan/CircuitBuddy/issues/1016).
[The file evidence adapter](../web/song-file-evidence.js) implements the **file** part of the [manifest evidence contract](SONG_MANIFEST.md). It never performs hardware I/O, chooses a project, writes to the card, or declares feature presence, absence, applied identity or a committed revision.

## Adapter contract

Call `await observeSongFiles(manifest, {binding, inventory, stillCurrent, readFile})` with:

- `binding`: an independently observed library/pack/project binding, not a copy of expected manifest data. Cannot verify a stable identity yet? Do not call it with guessed IDs. Wrong or unknown binding does not read files.
- `inventory`: independently listed actual locators `{space, slot, name}` in this pack. Native project slot is one-based, PCM slot zero-based, pack file slot null. List all relevant entries, including duplicates. Do not infer a missing directory entry from the expected manifest or discard conflicting rows.
- `stillCurrent()`: true only while the same scoped inventory, observed binding, device/transport lease and read operation remain appropriate. A disconnect, on-card change, or interrupted scan invalidates the whole observation; no early verified subset may be used from a retired operation.
- `readFile(locator, maxBytes)`: a bounded, independent read of the observed locator. It must enforce the limit before allocating/reading, reject unsafe or unverified paths/transfers and return fresh Uint8Array bytes (or null if unavailable). Maximum supported observation is 16 MiB. Rhythm file-service readback and local copied-pack adapters have separate responsibilities; never supply bytes from the manifest or a stale cache.

The result has `scope:"file-bytes-only"`, `state`, observed binding, individual file evidence and diagnostics. Only `state:"observed"` can contain verified file entries; it can still contain missing, changed, corrupt, unverified or unsupported files. Duplicate slots and changed names are not exact locators. For verified records the adapter computes the whole-file checksum independently from the actual bytes and obtains the observed size and any sidecar generation. Expected checksums do not substitute for readback. Any path, transport, parser or digest failure must not produce verified evidence.

## Supported file observations

- Native `.ncs`: complete 169,092-byte RUSE v1 header and size/version words. Read the eight base sample-slot bytes at `0x28CEC` (same offset as the Rhythm kit reader and the shared Python project-format helper). For declared present samples, every unique assigned PCM slot must be a manifest-linked and independently verified audio file (sample or verified take); shared assignments need only one exact dependency. A hashed but unrelated WAV, missing/duplicate/changed slot, sidecar or unknown slot value makes the native dependency tree unverified. A listed assigned PCM slot contradicts a declared absent samples feature. Empty or unobserved slots alone cannot prove absence. Returned `baseAssignments` contains track/slot/file ID and per-track state, with `verified-base-only` only when all eight base assignments resolve. This does **not** parse per-step Sample Flip, other sample locks, regions or full native semantics, and is never entire samples-feature or hardware playback proof.
- Standalone CB Parts `.wav`: actual [Parts decoder](../web/standalone-parts.js), canonical wrapper, embedded generation and valid record fields. For dock files, take references embedded in the decoded Parts must resolve to the manifest's actual same-pack PCM slot, exact whole-file length and CRC. An omitted, changed or uncovered reference invalidates the relevant Parts/take observation, even when the file hashes themselves match the manifest. A dock take without a verified Parts reference is unverified.
- CB Knobs: canonical 48 kHz mono WAV containing a CBK1 chunk, exact row extent, unambiguous stored row hashes, generation and data extent; this proves wrapper and full bytes, not every knob or preset assignment.
- Assigned take: canonical 48 kHz mono 16-bit PCM wrapper, whole WAV digest and Parts ref CRC. Ordinary sample: complete mono 16-bit WAV chunks (allow the documented Rhythm-recorded zero RIFF size), nonempty PCM, no duplicate format/data chunks or sidecars treated as samples.
- Unsupported formats (hosted engine binaries, bridge cbSQ and local simulator/desktop records) are not promoted by a matching hash. The appropriate route adapter must validate them; these observations target standalone copied packs first.

This is intentionally conservative. Unknown format or relationship stays unverified. Use a separate semantic feature observer for the full tree, independent manifest readback and an independently observed committed marker. Do not fill absent features from the manifest or synthesize a commit. The [SM5 transaction](SONG_SAVE_TRANSACTION.md) and [SM6 selection](SONG_SELECTION.md) still require those additional proofs; physical SAVE/load requires the device/owner acceptance steps.

## Tests

`node --test tests/store/song-file-evidence.mjs tests/store/song-manifest.mjs`

The disposable file-backed fixture exercises actual SHA-256 and CRC32 size/hash validation, same-size replacement, native base assignment to a missing or unrelated slot even with matching file hashes, shared sample slots, sidecar target and contradictory absence, changed or duplicate locators, corrupt wrappers with recomputed digests, embedded generation mismatch, valid Parts referring to wrong/missing audio, omitted references, wrong binding, interrupted lease and unsupported engine data. Byte evidence alone remains incomplete when passed to the manifest verifier.

The [linked Song Manager rehearsal](SONG_MANAGER_REHEARSAL.md) also feeds this observer independently listed real compiled-hub Parts generation 1/2 and corresponding WAV copies, then changes a copied take and checks that both the take and referencing Parts are refused. The original byte-observer rehearsal deliberately rejected a synthetic native version 0 header. The later joined publication rehearsal explicitly marks its disposable synthetic native copy v1 so the complete file gate can be exercised; this is not native hardware SAVE validation. No real card or equipment is modified.
