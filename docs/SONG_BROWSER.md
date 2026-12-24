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

## Standalone native project discovery (legacy, read-only)

With Circuit Rhythm connected to the FM-1 in USB Host mode, send/observe
Rhythm Stop on the current link. From the HOME screen with recording
finished, hold **HOME** and tap **SEQ**. This
opens the Songs screen using the actual file service, without the laptop:
type 2 lists card pack IDs, then type 3 lists saved project names in the
selected pack. No Program Change, pack load, native project read, audio
read, write or restore command is sent by this browser.

- **K1** selects the next/previous enumerated pack (including sparse IDs).
  **SELECT** scrolls through project rows; crossing a four-row window
  lists that pack again. The filter line shows the pack and page. **EDIT**
  opens the search editor. SELECT browses characters, SEL inserts, K1 moves
  the caret, K2 changes bank, SEQ deletes, HOME cancels just the draft
  filter, and SAVE applies it (read-only, not a card SAVE). Up to 24 ASCII
  bytes match a case-insensitive substring of the full native directory,
  not just visible rows. Apply an empty filter for all names. K1 keeps the
  applied filter when moving between packs. Labels
  are unverified saved directory names, not song IDs or an applied-state
  report. Identical titles remain distinct by their pack and project.
- **SEL** shows the selected row's detail; Open is blocked because a
  directory label isn't a manifest, card identity or dependency proof.
  **SEQ** returns to the list; **SEQ** again or **HOME** exits.
- The browser requires observed Stop, not just silence or a stopped-looking
  LED. If Clock/transport Tx prevents Stop from reaching FM-1, it must not
  pretend to establish that evidence. A busy file service, armed/active
  recording, playback edge or rejected listing refuses the scan. **SEL**
  retries explicitly when safe. It never starts another client's read or
  cancels an already-confirmed SAVE. Observed pack/project/link changes
  retire the view. Old packets are drained in the existing file-service
  quiet window; native replies have no per-request nonce.
- One 256-byte leased audio-pool page retains a four-row display window.
  The filter editor leases a second page only while editing; cancel,
  apply, playback or context change returns it.
  The complete wire directory count (32 packs/64 projects maximum) must
  match strictly ascending unique valid IDs with bounded names (48 ASCII
  bytes for project labels); malformed or incomplete rows cannot become
  a published list. A failed/abandoned listing never publishes old rows.
  A substantially longer/native non-ASCII filename is not supported by
  this first adapter. Browsing itself does not modify the original rack or parts. The entry
  gesture uses the normal HOME screen.

Owner bench: while stopped, browse two packs containing duplicate project
names and a pack with more than four projects. Check the exact location
labels and confirmed Open-blocked detail. Exit and verify the original
Rhythm project and FM-1 sound are unchanged. Press Play during a listing,
then Stop; verify it does not restart until SEL. Replug Rhythm during the
list and check stale rows disappear. No physical card writes are required.

The compiled no-bridge linked tests drive the real USB file service parser,
actual LCD renderer and panel controls with disposable multi-pack directory
replies. This is native-name discovery, not physical verification, a cross-pack global manifest/revision index,
or restore.

Filter bench: type SAL (or another known substring) on the FM-1. Verify
matching names beyond page one are included, duplicate titles retain their
exact locations, changing packs keeps the filter, and an empty query
restores all rows. Cancel a draft query without changing the applied one.
Start playback or unplug during typing and check the edit closes without
saving or leaving a pool lease. The existing physical-pad keyboard remains
a separate integration.
