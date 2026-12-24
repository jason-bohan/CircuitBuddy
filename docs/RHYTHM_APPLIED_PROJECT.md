# Rhythm project handoff rehearsal

**Simulator only.** CircuitBuddy can observe a Rhythm project request before the Rhythm has switched. A successful read of a saved project does not tell us which one is playing. Keep the live **Follow drum waveforms** workflow; this rehearsal does not add another MIDI command or enable automatic Follow.

## What should happen

1. Project A is playing. Hold an Organ pad and record a scratch take in A.
2. Queue B, then replace that request with C. Reading B or C from storage, advancing the clock, or receiving an old status must not release A's note, finish its take, or change the active project. Do not send project-specific edits or hits while the active slot is unverified.
3. When the current paired Rhythm reports an authoritative new applied identity, release the old note once, finish the scratch take into **A's browser draft**, then present the confirmed project. If the report disagrees with what was requested, show what actually loaded. Never put A's take into the incoming project or auto-write either project to the card.
4. A same-slot reload still needs a fresh generation to retire the old performance. A duplicate or older generation does nothing. A reconnect discards the old session; a Rhythm that does not provide authoritative status stays on the manual path.

## Standalone hub fallback

The direct firmware has no authoritative applied-generation reply for a queued project. A high-number PC freezes new local part hits, part edits and hosted Formant controls while preserving the old in-memory notes. Already sounding sequenced notes may finish their gates; held keys may release on the original route. Stop/Start/Continue fully parks the old performance, without treating that transport event as evidence of application or committing the old Track 2 recording. A low-number applied project announcement uses the existing reset and recall path. This conservative fallback can silence new synth hits before the actual queued switch; it does not prove seamless hardware handoff or implement the simulator's future applied-generation protocol.

## What the test proves

Run:

```sh
node tests/rhythm/rhythm-applied-project.mjs
```

The test drives the real engine rack with Rhythm pad, Record, and clock events. It checks outgoing Organ MIDI note-on and note-off packets, 12 clocks of held-note recording, the draft key, and project projection. The applied status and write gate are supplied by the **test fixture**, not the live bridge. This measures events and recorded gates, not audio from an FM‑1, and sends no physical MIDI.

The fixture uses a session token and a nonwrapping generation to reject stale snapshots. Those are requirements for a future integration, not a proposed wire format. A real implementation must prove where the native applied identity comes from, how it is paired with the current ports, and which mutations can safely target that identity. Do not infer application from MIDI Program Change, elapsed ticks, transport Stop, or a successful card read.

[Novation's project synchronization guide](https://support.novationmusic.com/hc/en-gb/articles/24060538791570-Keeping-multiple-Circuit-Tracks-and-Circuit-Rhythm-s-in-sync) explains why a queued project selection can precede the actual switch.
