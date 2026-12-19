# Make Buddy Track 2 assignable

Track 2 starts as the FM-1 wavetable synth (WTS), but it should not be
reserved for WTS. The track picker must describe the sound that will
actually play, not just accept a different label.

## What an existing song must keep

- A project with no Track 2 assignment opens with its current primary
  WTS behavior. A saved WTS patch, split keys, note gates, Scan automation,
  arpeggiator mode and transport are unchanged. Loading is not a migration
  write.
- Keep the old WTS take recoverable when choosing another engine. Do not
  overwrite the legacy Rhythm sequencer data, kit references, or the
  incoming sample data just to record an assignment. On returning to WTS,
  restore its own settings/take rather than applying another synth's data.
- Buddy Track 1 and Buddy Tracks 3–8 keep their assignments and sound.
  In particular, the Track 8 synth must still play when Track 2 is assigned
  the same engine family with different parameters.

## The new route

Today the bridge addresses six non-primary engine lanes with zero-based
Buddy indices 2–7. Several FM-1 voice and capture tables use those same six
lanes, and a seventh array entry can mean standalone rather than Buddy.
Track 2 (index 1) also has primary-WTS MIDI and archive paths. Removing the
archive check or enabling a picker row alone does not route audio.

1. Give an assigned Track 2 an independent native lane address. Preserve
   the existing Track 3–8 and standalone addresses. Capability negotiation
   must distinguish peers that understand that address; no fallback that
   sends a new engine selection through the old WTS note route.
2. Extend note on/off, macros, patch reload, focus and audition together.
   The release belongs to the original voice even if focus changes. Check
   per-engine state size and the combined voice budget before accepting
   another native lane; don't steal an occupied Track 3–8 lane.
3. Version any new archive representation as needed. Old-format WTS saves
   keep loading. If a peer cannot represent the new assignment, refuse that
   operation without a WTS substitution, data write or song reset.
4. Enable the choice only after the bridge and FM-1 confirm the same lane
   and engine. Keep the existing gestures and distinguish logical Buddy
   Track 2 from the physical Rhythm's Track 8: the latter hosts at most one
   loaded Arrhythmia engine and requires verified pack state.

## Acceptance

- Replay an old WTS song and compare patch, note/gate/Scan playback,
  kit, and independent Track 8 before and after reconnect and archive recall.
- On Track 2 select each supported FM-1 engine; hear the right voice in the
  simulator, turn a mapped control, switch focus with two held notes, and
  confirm both releases. Start/Stop and reassign without stuck notes.
- Save and reopen a new Track 2 assignment; verify WTS is still recoverable,
  and unsupported peers leave the original take untouched.
- Confirm an already assigned hosted Rhythm engine is not duplicated and
  other Rhythm choices remain unavailable until the pack changes.
- Verify on the owner bench once the simulator and matched builds pass.

The focused legacy regression is
[tests/engines/track-two-legacy.mjs](../tests/engines/track-two-legacy.mjs).
The existing [archive replay](../tests/engines/wts-archive.mjs) exercises old WTS
phrases with a chord, a tie and automation after save/reconnect. This
document and regression do not enable the new route.
