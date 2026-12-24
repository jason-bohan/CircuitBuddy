# Song Manager · linked contract rehearsal (SM8 subset)

[SM8 #1017](https://github.com/jason-bohan/CircuitBuddy/issues/1017) /
[linked rehearsal #1033](https://github.com/jason-bohan/CircuitBuddy/issues/1033)
joins the already-merged [SM2 manifest](SONG_MANIFEST.md),
[SM3 name core](SONG_NAME_EDITOR.md), [SM5 publication](SONG_SAVE_TRANSACTION.md)
and [SM6 selection](SONG_SELECTION.md) in one automated file-backed rehearsal.
It does **not** install firmware, write a physical card, run the actual
native Save gesture, or prove on-device naming, end-to-end recovery or
physical applied-project identity. No live runtime files are changed.

## What is real and what is controlled

- Compiled C **name-editor header**: the host harness opens a title, uses
  SELECT/SEL and a direct insert (the path a future CR pad adapter calls),
  confirms once and supplies the UTF-8 title. It does not render a 240×240
  page or send CR pad events.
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
  Card/pack IDs, feature coverage for the controlled fixture, and presented
  owner confirmation are test-adapter inputs. That is not a claim those
  values can be acquired on 7474 or that all volatile device settings are
  represented. The adapter independently calculates file lengths and SHA-256
  from temporary copies and checks WAV/Parts/native fixture wrappers.
- The test-only file adapter stages, copies and publishes manifests and
  retention objects in a temporary folder. This is not a production writer.

## Joined proof

| Step | Observation |
| --- | --- |
| Type and create two songs | Same display title from the compiled editor, distinct UUIDs and pack identities. Native slot numbers are equal by design. |
| Publish A and B | Gate permits exact empty PCM writes; independent actual artifact readback, synthetic native-byte observation, staged complete check and committed readback all required before the gate reports complete. |
| Staged new A revision | Exact prior native/Parts/take/drums retained with independent snapshot and checksum. Actual newer compiled Parts/take are staged. Existing exact drum WAVs are reused. |
| Inject interruption after native mutation, before publication | A's manifest and old Buddy data still exist, but its old native checksum no longer matches the live slot; A cannot open as a verified revision. B remains verified. Retained A is proven as a copy, not active state. |
| Cold process | Completely new Node process rebuilds the index from manifest files and actual copied contents, not the writer's state. Confirms A remains incomplete. Explicitly restores only the fixture's old native image from the retained snapshot, then verifies A and B separately. This is a fixture-only copy, not an automatic restore implementation. |
| Open by exact ID | Duplicate names stay distinct. Same-title choice targets the intended pack/slot. Program Change alone cannot authorize handoff. Manual owner-confirmation fixture and new exact-file readback are needed; emitted handoff is explicitly owner-confirmed-not-device-verified. |
| Negative controls | Changed/missing take, wrong card, queued change, and cancellation refuse restore. Original file is reinstated only in the temporary rehearsal. No guessed previous revision or combined A/B state. |

## Run

```sh
PYTHONPATH=tests:tests/store:tests/bench:tests/linked:tests/firmware:tests/rhythm:tests/browser \
  python -m unittest -v test_song_manager_rehearsal.SongManagerRehearsal
```

The driver builds the compiled hub, compiles the name-editor harness,
exports verified temporary artifact copies, and launches
`tests/linked/song-manager-rehearsal-harness.mjs` in separate Save and cold-rebuild
Node processes. All operations are confined to a temporary test directory.
This closes the contract-integration test only. The actual UI, pad typing
protocol, real native Save and safe applied identity, real storage adapter,
device 240×240 readability and owner powered-dock checks still belong to
SM3–SM8. For physical acceptance use the [owner bench](BENCH_SESSION.md#first-25-minutes-powered-dock-acceptance)
and explicitly separate physical observations from these software results.
