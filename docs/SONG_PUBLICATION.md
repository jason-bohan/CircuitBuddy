# Song Manager · immutable publication bytes

Part of [SM5 #1014](https://github.com/jason-bohan/CircuitBuddy/issues/1014).
The [publication byte contract](../web/song-publication.js) gives the [SM5 transaction](SONG_SAVE_TRANSACTION.md) a bounded, unambiguous representation for its staged manifest and separately observed committed marker. It is transport-neutral metadata: it does not prescribe a Rhythm filename, PCM slot, WAV wrapper, SD mutation, hardware write or atomicity guarantee.

## Format

The manifest remains the [SM2 version 1 logical tree](SONG_MANIFEST.md). `encodeSongManifest(manifest)` validates the tree, recursively sorts object keys, preserves array order and encodes canonical compact UTF-8 JSON, with no BOM, added space or newline. Maximum manifest size is 1 MiB. `decodeSongManifest(bytes)` accepts only the exact canonical bytes of a valid model; invalid UTF-8, schema, duplicate JSON keys, noncanonical spelling and trailing/truncated material are rejected. This is a deterministic internal encoding, not an asserted standard canonical JSON transport.

A separate bounded (2 KiB) canonical JSON marker contains:

```text
{
  format: "cb-song-commit", version: 1,
  songId, revision, route, binding,
  manifestLength, manifestSha256
}
```

The digest is SHA-256 over **the complete canonical manifest bytes**, not only its name, revision, or list of dependency names. It binds the exact manifest, stable song identity, library/pack/project and route. Different candidates, even if they reuse a revision number or title, cannot share a marker. A reader compares the observed marker bytes with the complete expected canonical marker; unsupported versions, extra fields, mismatches and torn markers do not pass.

## Publication boundary

Use the existing transaction, never infer from a filename or save acknowledgement:

1. Preserve independently verified previous objects as required by SM5. Stage canonical manifest bytes without a committed marker, verify the actual independent readback, and perform audio/sidecar/native save steps. Keep the logical revision immutable and never reuse attempted revision numbers.
2. Obtain the transaction's actual outstanding **publish** permit only after verifying the payload and current context. Call `await createSongCommitMarker(permit, stagedReadback, stillCurrent)`. It returns null for a non-publish permit, malformed or mismatched staged bytes, missing/retired lease or digest failure. This function is only an encoder; it cannot confer or attest a permit. The caller must enforce the real gate/lease, unique free metadata destination, current binding and edit version before external writes.
3. Write the separate marker last through an appropriate storage adapter, without overwriting an older published revision. Neither successful encode nor storage ACK proves the write. Re-read the actual manifest and marker from their independently observed locations; an old revision remains separately retained.
4. For scanning/cold opening, use `observeSongPublication({manifestBytes, manifestReadbacks, markerReadbacks, observedBinding, stillCurrent})`. The first manifest read and exactly one independent reread of the same listed object must be byte-identical, valid canonical bytes, and not overlapping the same buffer. The marker inventory must be authoritative: exactly one fresh marker read for the intended revision. An independently confirmed absent marker is `[]`, which yields only **staged**; uncertain/missing inventory is null, duplicate or malformed marker reads are **unpublished**. Never replace a failed read with presumed absence or bytes copied from the expected candidate.
5. Only exact marker and manifest bytes on the independently observed binding and current lease yield `stage:"committed"`. This is **metadata publication only**. It does not assert that current audio, native bytes, feature coverage, project application or transport are correct. It returns the decoded manifest and actual reread but **no file/feature evidence**. Join this receipt to fresh [file evidence](SONG_FILE_EVIDENCE.md) and independent semantic coverage, then run SM2 and the actual transaction's final `accept`. Only the final verified payload/commit receipt can report Song saved. A committed marker may remain after its native slot was changed; the live revision is then incomplete, not a fallback.

The future device adapter must establish an actual storage primitive for unique immutable staged/committed metadata (including available capacity, interrupted write behavior, safe recovery and enumeration). This PR defines the bytes, not physical layout or a permission to consume free sample slots.

## Verification

Run `node --test tests/store/song-publication.mjs tests/store/song-manifest.mjs tests/store/song-save-transaction.mjs`.

The tests exercise canonical UTF-8, malformed/duplicate/truncated JSON, absent/torn/duplicate marker, mismatched manifest from the same ID/revision or title, wrong binding and retired lease. A disposable disk-backed fixture drives the actual SM5 gate through independent stage, byte evidence, final marker publication and cold read, then changes the native bytes so the formerly committed metadata cannot make a live verified revision. An interrupted next revision with the prior marker cannot recover overwritten native bytes. Native fixture coverage is controlled test data, not proof that the Rhythm saved the full project. No physical device is accessed.

### Interrupted Parts and Knobs SAVE on a copied pack

Run `node --test --test-name-pattern="interrupted SAVE" tests/store/song-snapshot.mjs`.
The fixture commits revision A with Parts 1, an assigned take and Knobs 3.
It retains A before staging B. Each cold scan lists the copied pack again,
rereads the manifests and markers, checks the files and rebuilds the index.

| Files observed during B | Cold result |
| --- | --- |
| Parts 2 with Knobs 3, or Parts 1 with Knobs 4 | Both files can be valid. The dependency draft stays unpublished. |
| Parts 2 with Knobs 4 before the marker | B stays staged even with both files present. |
| Knobs 4 truncated during readback | Verification fails and the gate never issues a publish permit. |
| Parts 2 with Knobs 4 and the matching marker | B verifies. The generation counters advance independently. |

A newer listed file can shadow A in the pack. The index then reports
incomplete until a revision verifies. A remains independently recoverable
from the retained snapshot. Changing either sidecar's generation, size or
CRC in B's manifest breaks the marker match. Changing the Knobs bytes
without changing the size also prevents a verified cold open.

These are disposable local files with controlled feature coverage and native
save receipts. The test does not establish hardware write ordering or power
loss behavior on a physical card.
