# Song Manager · SM2 logical manifest and index

This is the **version 1 logical contract** for [Song Manager #1009](https://github.com/jason-bohan/CircuitBuddy/issues/1009), [SM2 #1011](https://github.com/jason-bohan/CircuitBuddy/issues/1011). The pure [manifest validator and index rebuild](../web/song-manifest.js) have no transport, card or storage access. They do not write a manifest, allocate a physical ID, select a project, decode samples, or implement the SAVE/OPEN screens. [SM1 #1010](https://github.com/jason-bohan/CircuitBuddy/issues/1010) continues to use the simulator's existing pack/project names and local storage; it does not need migration to this contract.

## Identity and revision

- **songId:** caller-allocated, immutable lowercase UUID (allocate a new one on Duplicate/Save As; retain it on Rename). The display name is not the ID. Duplicate names are allowed, even across packs. Names are trimmed, nonempty UTF-8 strings of at most 64 bytes, without ASCII control characters. Use the display name as data, not a path or command.
- **revision:** positive monotonically increasing safe integer for each song ID; each revision is immutable. Rename publishes a new revision with the same ID and new name. A failed attempt does not replace the last independently verified revision. Do not reuse numbers after an attempted publication; gaps are fine.
- **route:** `dock`, `bridge`, `simulator` or `desktop`. The route declares which storage formats own the data. Do not treat standalone parts, bridge archive or desktop store as interchangeable.
- **binding:** `libraryId` identifies the exact card or local storage namespace, `packId` identifies a pack *within* that library independently of its name or position; both are stable opaque tokens (letters, digits, underscores/hyphens, up to 96 chars). `packSlot` is the zero-based card/virtual pack index, 0–63; `projectSlot` is the one-based project slot, 1–64. A desktop adapter may represent a local namespace with a verified saved Rhythm binding using these same fields; the desktop ID is never automatically a physical card ID. If a stable ID cannot yet be verified, expose a legacy/unverified choice, not a guessed name-derived identity. The displayed pack name/slot is not a durable identity. A later move/rebind is a newly verified revision.

Existing hardware has not been shown to expose a durable card/pack ID or authoritative applied-project identity on demand. SM5/SM6 must provide those proofs or show an explicit manual selection/unverified state. No automatic project change is authorized by this module. See [applied project handling](RHYTHM_APPLIED_PROJECT.md) and [setup/recovery](SETUP_AND_RECOVERY.md).

## Manifest shape

A revision is a JSON object with exactly these top-level fields:

```text
version: 1
songId: UUID
revision: positive integer
name: display name
route: dock | bridge | simulator | desktop
binding: { libraryId, packId, packSlot, projectSlot }
files: [ { id, kind, locator: {space, slot, name}, size, checksum,
           generation? }, … ]
features: {
  project, samples, regions, engineAssignments, patches, patterns,
  verseFill, arrangement, mixer, fx, arp, kit, buddyPlayKnobs, takes
}
```

Every feature is an explicit `{state, files: [fileId, …]}` record. Every present feature has at least one reference; all file IDs are unique, every referenced file appears in the same manifest, and no unattached file records are allowed. Each file has a positive byte length and tagged checksum `{algorithm: "sha256" | "crc32", value: lower-case hex}`. SHA-256 is preferred for new storage, CRC32 is supported for exact whole-file checks already carried by the existing take protocol; neither naming nor matching size substitutes for the checksum. `size` and checksum describe the entire file including its wrapper, not a filename, truncated peaks, audio range or a decoded subset. The adapter must check format validity and independently read back the actual file. A byte checksum is not by itself proof of an authoritative live project identity, or of semantic consistency among components.

The locator is structured, not an arbitrary path. `name` is an exact basename (never path segments, no traversal or control characters). `space` is `project`, `pcm`, `pack`, `simulator` or `desktop`. A native project locator uses the bound one-based project slot and its actual .ncs filename; a PCM locator uses zero-based native slot 0–127 and its canonical numeric prefix. A pack engine locator names the .dse with `slot: null`; a local store locator uses the corresponding simulator/desktop namespace and `slot: null`. Duplicate locations and file IDs are rejected. CB Parts and CB Knobs require the correct filename containing project and native generation 1–9999, and a separately verified embedded generation. Those wrapping file generations are **not** the logical song revision. A manifest names the exact retained archive, not merely "latest".

| Kind | Format/owner | Meaning and limits |
| --- | --- | --- |
| `ncs` | Native Rhythm project (dock/bridge; optional simulator copy) | Native pattern, track/sample assignment, regions, native macro/FX and mixer settings. Native save and verified project-file identity are independent of Buddy SAVE. |
| `cbpt` | Standalone dock Parts | Logical rack/patches, notes, Verse/Fill, saved ARP, kit layout and verified assigned-take references. References do not embed the audio. Does not contain native project or prove every volatile edit saved. |
| `cbks` | Pack sidecar, standalone Buddy Play knobs (dock/bridge only if independently observed) | Project-specific preset knob edits, separate generation from Parts. |
| `cbSQ` | Bridge-only phrase archive | Bridge rack/take metadata, phrases, embedded audio where present, kit overrides and references. Not a native dock parts restore. |
| `engine` | Pack-hosted Arrhythmia .dse file | Pack engine dependency, not another independent FM-1 logical slot. Never assign it silently. |
| `sample`, `take` | Exact PCM WAV in the pack or referenced local store | Include the full source WAV identity, not just its displayed name/slot. Assigned dock Resample needs both the Parts record and its take audio. Region/pattern info stays in the project/sidecar; the source audio is separate. |
| `simulator` | Simulator-owned stored project/JSON | Local simulation state; no assumption that it can be imported by firmware. |
| `desktop` | Desktop-owned record and retained audio | Desktop store revision identity; no assumption that either hardware reads desktop folders. |

For a whole song the tree covers `project` (required root for route), `samples` and `regions`, `engineAssignments` and `patches`, `patterns`, `verseFill` and `arrangement`, `mixer`, `fx`, `arp`, `kit`, `buddyPlayKnobs`, and `takes`. Features may reference several exact files. A present sample needs the actual audio (or independently verified embedded PCM), not only its selection in .ncs. A present dock take needs Parts and the WAV. Unsupported data such as a bridge-only kit on the current dock must be described honestly, not set absent just to make the song look complete.

Feature states:
- **present:** verified feature coverage is expected in the referenced files.
- **absent:** explicitly not part of this revision; adapter must independently observe absence.
- **unsupported:** feature/format not yet supported on this route; partial, not complete.
- **missing / corrupt:** an expected component is unavailable or invalid; partial, not complete. Keep any known file references so future repair can verify them.

## Rebuild from observations, never trust a cached list

`validateSongManifest(value)` returns a detached strictly validated manifest or throws. `verifySongRevision(record)` and `rebuildSongIndex(records, {libraryId})` use adapter-supplied records:

```text
{
  stage: "committed" | "staged",
  manifest: the candidate manifest,
  readback: independently read manifest,
  evidence: {
    binding: independently observed library/pack/project binding,
    files: [
      { ...exact observed file identity, state: "verified" },
      { id: expectedId, state: "missing" | "corrupt" | "unsupported" |
        "unverified" | "changed" }, …
    ],
    features: { project: "present", samples: "present", … }
  }
}
```

The source adapter—not this pure module—must validate the wrapper and content, compute checksums from actual file bytes, confirm observed location and embedded generations, and determine actual feature coverage/absence. Do not copy the manifest's expected values into evidence or synthesize a commit marker from a rename/ACK. No readback, torn/mismatched manifest, staged publication, wrong library/pack/project binding, missing observation or conflicting observation fails closed. Evidence marked verified must match the whole typed file identity. An observed absent feature must explicitly be absent; a missing observation is unverified. Unsupported/missing/corrupt features cannot make a complete verified revision. Unknown version is rejected rather than silently downgraded.

SM5 should publish an immutable committed marker only after obtaining independent dependency readback and a matching manifest readback, retaining prior revisions for which underlying objects remain intact. In this contract `stage` describes that observed publication state; the adapter must not infer it from the content alone. The index is derived data and may be discarded/rebuilt at any time. For each ID it retains revisions and per-file/feature state, and selects `latest` only from independently verified candidates on the observed library. A corrupt or incomplete newer revision does not hide an older verified one; if the older native project or take is no longer present at its own verified locator, it is **not** a fallback. Different records or contradictory observations for the same ID/revision are ambiguous. Different IDs that claim the same verified pack/project slot, or inconsistent pack identity at the same location, must not open automatically. A changed card is not a name match. No result implies the currently playing hardware project is the selected revision; SM6 separately verifies applied identity.

A legacy adapter can pass `{stage:"legacy", name, binding}`. Those are shown only as an unverified manual choice for the observed library, with no fabricated stable song ID and no automatically selected revision. Use the original simulator open route for such entries until explicit migration. The module never assigns IDs for legacy records or mutates/removes a file.

## Verification and handoff

Run the focused tests on temporary synthetic records:

```sh
node --test tests/store/song-manifest.mjs
```

They cover duplicate display names with separate IDs, rename, wrong library/changed card, reused native project bytes, staged/torn publication, conflicting revision/location claims, missing/corrupt/unsupported dependencies, explicit feature absence/coverage, archive filename/generation identity and distinct routes. These are logical contract tests, not physical save/selection proof. Existing [copied pack verification](BENCH_ONE_CARD_SAVE.md#inspect-a-copied-buddy-archive-offline) checks named Parts and exact take bytes, not this full manifest or which song is live. SM3/SM4 can use the bounded name rule without modifying storage. SM5/SM6/SM7 must implement durable publication, actual evidence and verified selection before calling Save/Open complete; SM8 handles integrated and owner tests. No format migration or device writes are part of SM2.

### Prepare a draft from actual copied files

For an owner-selected **local copy** of a Rhythm pack (never the live card),
the draft command eliminates manually transcribing file names and checksums:

```sh
node tools/song_snapshot.mjs draft-copy /path/to/copied-pack proposed-identity.json
```

The identity JSON contains only the proposed song ID, revision, display name
and binding (the same shape described above). These are owner input, not
discovered card identity. The command prints an unpublished dependency draft
to stdout. It reads the exact native RUSE v1 slot, gathers all eight base
assignments and active stored Sample Flips across all patterns, picks the
unique newest listed Parts and Knobs generation for this project (including
9999-to-1 wrap), resolves every CRC-bound take, deduplicates PCM slots, and
independently rereads the files through the normal dependency observer.
Missing audio, duplicate slots, tied/ambiguous generations, corrupt newest
sidecars, mismatched take references and changed inventories refuse the draft.
It does not guess a fallback to an older archive.

The output's verified file entries mean **file bytes only**. The draft's
project/sample/take dependencies are observed; semantic coverage of rack
assignments and knob behavior is not established (marked missing if a
corresponding file was identified). Unproven features remain unsupported,
not absent. In particular, this cannot certify pack engine, Grid FX bank,
live module, applied project, or native SAVE coverage. The manifest is not
a whole-song publication and is deliberately rejected by the complete
retention tool. It writes neither the selected copy nor the physical card.
