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
