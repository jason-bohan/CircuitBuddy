# Song Manager · SM5 verified publication gate

[SM5 #1014](https://github.com/jason-bohan/CircuitBuddy/issues/1014) /
[transaction core #1030](https://github.com/jason-bohan/CircuitBuddy/issues/1030).
The [pure transaction gate](../web/song-save-transaction.js) makes the
publication order and failure conditions explicit. It performs **no storage,
USB/MIDI, firmware, project selection or card writes**. Future adapters must
enforce the permits and provide actual independent evidence, not synthesize
success from the desired manifest. SM5 remains open for that integration
and physical validation; this contract does not claim a usable whole-song
SAVE yet.

## Runtime Buddy Play knob SAVE readback

The explicit Buddy Play SAVE gesture first freezes the session knob rows in
temporary leased pool pages. A failed newest-backup read can leave a short
reply-drain window before the older backup is verified; any new knob edit
during that window stays live but is not inserted into the accepted SAVE.
The file header, rows and CRC all derive from the same frozen bytes.
The lease is returned on CRC submission, cancelled preflight, failed save
or disconnect, and low pool capacity refuses the SAVE without opening a
file. The later edit can be saved with another explicit gesture.

The standalone FM-1 knob writer first queries fresh active-pack settings
before opening a SAVE directory session, then checks settings again after
the listing and any prior-generation read, immediately before opening the
write. A changed active pack cannot authorize a new write to an old
addressed pack, even if the file service still exposes that pack. An
observed project/clock change or missing settings response aborts without
reopening on a late reply. These are bounded pack/observed-project checks,
not a native active-project acknowledgement from the Rhythm.

The standalone FM-1 knob writer now treats the rename acknowledgement only
as a completed write attempt. Before saying `Knobs saved to Rhythm` it
rereads the active pack settings, resolves the newly named generation in
a fresh directory listing, and reads the named file without altering the
working knob rows. The observed length and CRC must equal the bytes sent
in the acknowledged write. A changed pack/project, missing or changed
file, running clock, or timeout cannot publish success; there is no
automatic repair or second write. The earlier readable generation is
retained by the existing backup rule. Compiled-hub tests cover a rename
acknowledged despite changed valid file bytes, missing filename and
bad transfer CRC. This is verification of the Buddy knob artifact only,
not an independent native SAVE acknowledgement or complete-song commit.

## Runtime Buddy Parts SAVE take preflight

The standalone Parts writer freezes its rack and assigned take references at
the explicit SAVE gesture. After selecting a destination and checking any
prior-generation backup, it reads each nonempty frozen take reference from the
pack. Exact declared WAV length and CRC must match the reference, including
takes too large for a Parts archive. The read does not replace or audition the
working audio. A missing or changed take, failed transfer, transport start or
project change refuses the Parts write; correcting the file does not retry
automatically. Before opening the destination write, refresh active-pack
settings again. This verifies the referenced bytes before publishing new
Parts, not native SAVE or the entire song transaction.

## The important Previous Versions distinction

The existing dock CB Parts generations do not include the native .ncs or
the referenced take WAV contents. Suppose A's manifest, native project,
Parts and take are verified, then B begins. If the native Save replaces
A's .ncs at the same slot and power fails before B publishes its manifest,
A's old Parts and take may still match exactly but A's old native drum
steps are gone from the *live slot*. [SM2's index](SONG_MANIFEST.md) correctly
reports **no verified complete live revision**; it must not play B's drums
with A's synth part. If the native file was untouched, A's verified revision
is still available. The synthetic failure-injection test reproduces both
cases. A manifests-only or two-Parts-file backup does not close this gap.

Before any intended overwrite of the current native project, this gate
requires an independently retained, checked snapshot of the exact previous
manifest **and every dependency**, including the old native image. Snapshot
keys are separate from the live slot identifiers. Its proof is
`retained-verified`, `scope: "offline-copy-not-live"`, not a verified
live record. A future recovery adapter must copy/restore the snapshot under
explicit owner choice and freshly verify the actual resulting project;
never submit an off-slot copy as evidence that the live slot still matches.
This module does not implement snapshot storage or a restore action.

## Freeze and preflight

`createSongSaveTransaction()` is one controller-owned transaction gate,
with one pending transaction/permit. Do not recycle request IDs or stamp old
receipts into a new transaction. Call `begin(plan, context)`, where:

- `plan = {intent, previous, candidate, highWater, knownSongIds,
  inventoryComplete}`. `candidate` is a validated immutable SM2 manifest,
  including its expected exact native file bytes/checksum, complete route
  feature coverage and every file reference. This gate currently models
  dock/bridge routes only, not the simulator's existing save folders.
  A required unsupported/missing/corrupt feature blocks the claim of a whole
  song. If native bytes cannot be frozen and verified, do not fabricate a
  candidate or promise a full SAVE.
- Existing Save/Rename uses the same immutable ID, route and binding as the
  independently verified `previous` record, at a revision strictly above
  every observed/reserved revision. Rename must preserve exact files and
  feature tree; duplicate display titles are valid. Save As/Duplicate
  requires a fresh ID, first revision, verified source and a distinct empty
  destination on the same verified library/route. A new Save with no prior
  record also requires a new ID and verified empty destination. Legacy
  adoption and cross-route/card conversion need a separate protocol.
- `highWater` includes all allocated/staged revisions, not merely the latest
  verified one. `inventoryComplete: true` signifies independent verified ID
  inventory, not just a name search; don't assume a new ID or revision from
  an incomplete catalog. Use newly allocated immutable IDs, and never
  reuse attempted revision numbers.
- `context` is a fresh adapter observation:
  `{connected, linkEpoch, sequence, libraryId, binding, bindingVerified,
  transport, queued, recording, capture, editVersion, destination,
  nativeObservation, inventory}`. It requires a connected positive link
  epoch, known exact verified binding, explicit stopped clock/no queued
  project, no recording/capture, and an unchanged monotonically observed
  editor version. The current 7474 identity proof is **not** solved by a
  synthetic adapter; [SM6](SONG_SELECTION.md) describes the manual safety
  gate and limited authority. If identity cannot be verified, stop.
- `destination: "current"` must independently match the prior exact native
  file through `nativeObservation: {state:"verified", file}`. For a new
  destination, require `"empty"` with `nativeObservation: {state:"empty"}`.
  In particular, "not found" or a file read failure is not an empty slot.
- `inventory` has the exact observed slot status within the confirmed target
  pack. PCM rows are `{slot, state:"empty"}` or
  `{slot, state:"verified", file}`. A pack engine row supplies
  `space:"pack", name, state:"verified", file`; engines are read-only here.
  Every intended dependency must be either exact unchanged bytes (reuse)
  or an explicitly empty PCM slot for a new file. Never silently replace
  another sample/take or occupied metadata slot; on a full/unknown pack,
  refuse instead of overwriting. Cross-check the prior record so a
  contradictory "empty" listing cannot approve replacing its source PCM.
  A future deliberate reclamation policy must separately prove safety.
  This conservative first version can refuse a save on a full pack even
  if some files might be reclaimable after a verified backup.

## Ordered publication and proofs

`permit(context)` gives one detached pending step with its request, epoch,
sequence, exact candidate/prior, selected files and `writes` (IDs allowed
to write into the live PCM/native locations; snapshot/stage/commit objects
are separate storage). Only the listed step may be undertaken by a future
adapter. Recheck the live binding, occupancy and edit version immediately
before any operation. A duplicate permit returns null. The adapter
serializes steps and returns `accept({requestId,step,sequence,proof},
context)` at the immediately next observation sequence. Different request
receipts are ignored, missing or changed context/sequence/out-of-order
proof fails closed. `abort(reason)` retires any unfinished transaction with
an incomplete status; never interpret abort as rollback or unchanged media.

| Next step | Required independent receipt |
| --- | --- |
| `retain-previous` (existing Save/Rename) | A retained snapshot verified against the previous manifest: receipt described below. Keep immutable retained objects available before any live mutation. |
| `stage-manifest` | `{stage:"staged",readback: candidate}` from the staging store. No committed marker. |
| `audio` | `{files:[...observed exact sample/take files with state:"verified"]}`. Reuse exact verified existing files; fresh writes only to empty verified targets. Verify actual bytes, size/checksum and wrapper first. |
| `sidecars` | Same file observation shape for every non-native/PCM-audio dependency. Sidecar references bind the now-verified audio. Never install a pack engine here. |
| `native` | Recheck actual current/empty destination before any native Save. `{native:"saved-and-observed",files:[exact independently verified native file with state:"verified"]}`. Rename is read-only here: `native:"unchanged"` plus the same exact file. A rename ACK, Save lamp or uncertain native acknowledgement alone is not this receipt. |
| `verify-payload` | Complete fresh SM2 record with `stage:"staged"`, independently read matching manifest and actual binding, every file identity/format and feature coverage/absence. No live completion yet. |
| `publish` | A genuinely observed SM2 **committed** record, matching candidate, readback and independently verified live contents. Only this receipt can produce `complete: true`. No generated "Song saved" notice on an ACK or partial publication. |

The gate freezes the supplied candidate, not just pointers to mutable
working state. All receipts must use the original link and revision/epoch;
a changed project, link, transport or concurrent edit retires the transaction
and requires a new preflight. A controller must promptly deliver invalidating
events and discard any outstanding permit on disconnect or cancellation; a
logical permit is not a hardware file-service lock. A failure after a write
may have changed live files even if publication is absent; no automatic
retry, no silent fallback to a mixed revision, no claim of rollback.

### Retained snapshot receipt

```text
{
  archive: {
    kind: "retained-snapshot", snapshotId: stable independent ID,
    manifest: exact previous manifest,
    entries: [ {file: exact prior file identity, key: unique retention key}, … ]
  },
  readback: independently read retained archive,
  observedSnapshotId: actual retained snapshot ID inspected,
  observedScope: "retained-snapshot",
  observed: [ {key, size, checksum, state:"verified"}, … ]
}
```

Use a separately leased immutable retention store with unique objects/keys,
not aliases to mutable live slots. Verify actual retained bytes and native
project image, match the manifest readback and all entries, keep the lease
through the transaction and independently reverify before recovery. No
snapshot entry may refer to a guessed slot substitution. The pure function
`verifyRetainedSongSnapshot(expected,receipt)` returns retained-copy status
only, never a ready record for the live index. The transaction keeps the
observed retention status even if later receipts fail, so the owner has an
accurate recovery target, not a guarantee of successful live recall.

## Tests and remaining integration

```sh
node --test tests/store/song-save-transaction.mjs tests/store/song-manifest.mjs
```

The synthetic file hashes model distinct bytes and verify retention, incomplete
native acknowledgement, staged/partial/final publication, a power-loss window
after native mutation, full/unverified or contradicted shared sample slots,
revision reuse, new/copy/rename identities, stale permits and concurrent edits.
No card/device writes are used. In particular the old revision's live proof
disappears when its native-file evidence changes despite a good old Buddy
archive; a retained snapshot is then **offline-copy verified**, not live
recall. Integration still needs durable snapshot storage/lease and complete
native acknowledgement/identity, exact capture of the working revision,
actual writer, progress UI and physical verification from SM5–SM8.
