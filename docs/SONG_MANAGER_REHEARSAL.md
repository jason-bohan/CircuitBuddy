# Song Manager · linked contract rehearsal (SM8 subset)

[SM8 #1017](https://github.com/jason-bohan/CircuitBuddy/issues/1017) /
[linked rehearsal #1033](https://github.com/jason-bohan/CircuitBuddy/issues/1033)
joins the already-merged [SM2 manifest](SONG_MANIFEST.md),
[SM3 name core](SONG_NAME_EDITOR.md), [SM5 publication](SONG_SAVE_TRANSACTION.md)
and [SM6 selection](SONG_SELECTION.md) in one automated file-backed rehearsal.
[SM8 publication and browser join #1058](https://github.com/jason-bohan/CircuitBuddy/issues/1058)
extends it with [actual metadata bytes](SONG_PUBLICATION.md),
[independent file evidence](SONG_FILE_EVIDENCE.md), and the
[verified named browser](SONG_BROWSER.md).
It does **not** install firmware, write a physical card, run the actual
native Save gesture, or prove on-device naming, end-to-end recovery or
physical applied-project identity. No live runtime files are changed.

## What is real and what is controlled

- A separate no-write test hub types **Song Z1** using the shipped Buddy
  Grid module and FM-1 controls. It checks every typed pad highlight and
  release, confirms Save As and reads the exact UTF-8 bytes from the host
  draft. Both test songs receive those bytes. On cold start, a negative
  search must return nothing and the actual title must return both locations
  without choosing either. The pre-filter view cannot select a result.
- Compiled **FM-1 host** and shipped Rhythm Buddy Grid on the test hub: the
  existing assigned Resample fixture captures a short test signal, SAVEs the
  WAV and then SAVEs Parts from its roll. The test copies real, verified
  CB Parts files, their bound CB Take WAVs and the existing synthetic
  drum slots; A has two distinct generations/takes, B a separate test rig.
  The actual Parts decoder validates the header, track reference, exact
  WAV size and CRC, before constructing each manifest's SHA-256 file
  references. No playable deliverable is generated.
- Native project images are the existing **synthetic RUSE fixture** (distinct
  revisions/pack assignments), not firmware-produced native Save readback.
  The stand-in fixture omits the version word; the driver explicitly marks
  only its disposable copy v1 for strict file observation.
  Card/pack IDs, feature coverage for the controlled fixture, and presented
  owner confirmation are test-adapter inputs. That is not a claim those
  values can be acquired on 7474 or that all volatile device settings are
  represented. The independent file observer lists actual copied filenames,
  computes whole-file SHA-256/CRC, checks native v1/WAV/Parts wrappers and
  validates actual embedded take references. Stage-level write receipts still
  use the controlled fixture's independently read subsets.
- The test-only file adapter stages canonical manifest bytes, writes a
  separate immutable digest marker only at the actual transaction publish
  permit, then independently re-reads both objects and dependency files.
  There is no rename-as-commit inference. It uses the real [portable snapshot adapter](SONG_SNAPSHOT.md) to retain the previous complete
  revision in separate temporary objects. This is not a production writer
  or physical metadata storage layout.

## Joined proof

| Step | Observation |
| --- | --- |
| Type and create two songs | Same display title from the compiled editor, distinct UUIDs and pack identities. Native slot numbers are equal by design. |
| Publish A and B | Gate permits exact empty PCM writes; independent actual artifact readback, synthetic native-byte observation, staged complete check, marker written last and committed readback all required before the gate reports complete. |
| Staged new A revision | Exact prior native/Parts/take/drums retained with independent snapshot and checksum. Actual newer compiled Parts/take are staged. Existing exact drum WAVs are reused. |
| Inject interruption after native mutation, before publication | A2 has canonical manifest bytes but no commit marker. A1's marker and old Buddy data still exist, but its old native checksum no longer matches the live slot; A cannot open as a verified revision. B remains verified. Retained A is proven as a copy by the actual portable adapter, not active state. |
| Cold process | Completely new Node process reconstructs the index from independent manifest/marker rereads and actual copied contents, not the writer's state. Confirms A remains incomplete. Re-verifies the retained snapshot against the independently expected A1 manifest, refuses a modified retained take, and exports the entire verified A1 dependency tree to a new local recovery folder. The interrupted A2 copy is preserved. Only the disposable browser test adapter is rebound to the recovered files; A and B are verified separately. |
| Cold compiled FM-1 recall | A fresh test hub with no preloaded samples mounts only recovered Sessions/PCM files in the expected SD pack 7, receives the shipped Grid's applied-project notice and focuses Track 3. The recovered rack, part count, converted PCM length/hash match a separately booted pre-overwrite control. The fixture never writes to the card or starts playback. The export is not a complete installable pack or a proof of native SAVE. |
| Open by exact ID | The actual SM7 browser shows duplicate names with distinct pack/project labels. Same-title choice targets the intended pack/slot, and stale A→B→A attempts cannot authorize a different Open. Program Change alone cannot authorize handoff. Manual owner-confirmation fixture and new exact-file readback are needed; emitted handoff is explicitly owner-confirmed-not-device-verified. |
| Negative controls | Tampered, duplicate or missing marker, changed/missing take (its Parts reference also fails), wrong card, stale scan, queued change and cancellation refuse restore. An intact marker with modified native/audio bytes is not a complete song. Original file is reinstated only in the temporary rehearsal. No guessed previous revision or combined A/B state. |

## Run

```sh
PYTHONPATH=tests:tests/store:tests/bench:tests/linked:tests/firmware:tests/rhythm:tests/browser \
  python -m unittest -v test_song_manager_rehearsal.SongManagerRehearsal
```

The driver builds the compiled hub, enters the title through both devices,
exports verified temporary artifact copies, and launches
`tests/linked/song-manager-rehearsal-harness.mjs` in separate Save and cold-rebuild
Node processes. All operations are confined to a temporary test directory.
The host-only draft readback connects these test stages. It does not
publish a manifest on a real device. Native Save, applied identity and live
recovery still need independent verification. Record physical keyboard
results in [bench row 2.4a](BENCH_SESSION.md#phase-2--toward-no-laptop-about-65-min)
separately from these software results.
