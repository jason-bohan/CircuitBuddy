// Regression test for the 4-op FM synth candidate:
// "Recall a distinctive preset and play a four-note chord over a drum loop".
import assert from "node:assert/strict";
import test from "node:test";
import {engineSlots, validFMPatch, validateSlots} from "../../web/engine-slots.js";

const header = [240, 125, 67, 66];
const fmType = 6;
const fmSlot = 2; // Track 3 (0-based index 2) -> bassChannels[0] = MIDI channel 8 (152 on / 136 off)
const fmNoteOn = 144 + 8;
const fmNoteOff = 128 + 8;
const distinctivePatch = [5, 112, 48, 96]; // [ratio, depth, feedback, decay]
const chordPitches = [60, 64, 67, 71]; // Cmaj7: 4-note chord
const crKeys = chordPitches.map(p => p - 5); // CR keyboard with default fmOctave=2 maps key -> key + 5

function createHarness() {
  const stored = new Map();
  const sent = [];
  const drumHits = [];
  const reports = [];
  const storage = {
    getItem: k => stored.get(k) ?? null,
    setItem: (k, v) => stored.set(k, v),
  };
  const kit = {
    binding: () => ({pack: 4, project: 2}),
    drumNote: (row, vel, ref) => drumHits.push({row, vel, ref}),
    showKit: () => {},
  };
  const connect = () => engineSlots({
    storage,
    kit,
    fm: {send: m => sent.push(m)},
    report: s => reports.push(s),
    lengthMode: () => "fixed",
  });
  return {stored, sent, drumHits, reports, connect};
}

const ticks = (rack, count) => {
  for (let i = 0; i < count; i++) rack.receiveCR([248]);
};

test("assigns fmSynth (type 6) with non-default patch [ratio, depth, feedback, decay]", () => {
  assert.equal(validFMPatch(distinctivePatch), true);
  const {stored, sent, connect} = createHarness();
  const rack = connect();
  rack.project();

  // Select Track 3 and assign FM synth (type 6)
  rack.receiveCR([175, 119, 8 + fmSlot]);
  rack.receiveFM([...header, 66, fmSlot, fmType, 247]);
  assert.equal(rack.snapshot()[fmSlot].type, fmType);
  assert.deepEqual(rack.snapshot()[fmSlot].patch, [1, 64, 0, 48]);
  assert(sent.some(m => m.join() === [...header, 92, fmSlot, 1, 64, 0, 48, 247].join()));

  // Apply distinctive non-default patch via SysEx 84
  rack.receiveFM([...header, 84, fmSlot, ...distinctivePatch, 247]);
  assert.deepEqual(rack.snapshot()[fmSlot].patch, distinctivePatch);

  const persisted = JSON.parse(stored.get("CircuitBuddy.Slots.4.2"));
  assert.deepEqual(persisted[fmSlot].patch, distinctivePatch);
  validateSlots(persisted);
  rack.stop();
});

test("plays and records a 4-note chord on FM over a running Track 1 drum loop", () => {
  const {sent, drumHits, connect} = createHarness();
  const rack = connect();
  rack.project();

  // Populate Track 1 (slot 0) drum loop on steps 0, 4, 8, 12
  for (const step of [0, 4, 8, 12]) rack.receiveCR([163, step, 108]);

  // Assign Track 3 FM with distinctive patch
  rack.receiveCR([175, 119, 8 + fmSlot]);
  rack.receiveFM([...header, 66, fmSlot, fmType, 247]);
  rack.receiveFM([...header, 84, fmSlot, ...distinctivePatch, 247]);

  // Start Track 1 drum loop and arm Track 3 for recording
  sent.length = 0;
  drumHits.length = 0;
  rack.receiveCR([175, 109, 1]); // arm Track 3
  rack.receiveCR([250]); // transport Start
  ticks(rack, 1); // tick 0: Track 1 step 0 drum hit fires

  assert(drumHits.some(h => h.vel === 108), "Track 1 drum loop should fire while running");

  // Play 4-note chord while Track 1 drum loop advances across beat 2 (step 4 = tick 24)
  for (const k of crKeys) rack.receiveCR([165, k, 96]);
  ticks(rack, 24);
  for (const k of crKeys) rack.receiveCR([165, k, 0]);
  ticks(rack, 6);

  // Finish recording and stop transport
  rack.receiveCR([175, 109, 1]);
  rack.receiveCR([252]);

  // Verify all 4 chord notes sounded and released on FM channel 8
  for (const pitch of chordPitches) {
    assert(sent.some(m => m[0] === fmNoteOn && m[1] === pitch && m[2] === 96), `Missing Note On for ${pitch}`);
    assert(sent.some(m => m[0] === fmNoteOff && m[1] === pitch && m[2] === 0), `Missing Note Off for ${pitch}`);
  }

  // Verify drum loop kept firing on subsequent beats (4 drum-on events across ticks 0..30)
  const drumOns = drumHits.filter(h => h.vel > 0);
  assert(drumOns.length >= 2, `Expected multiple drum hits over loop, got ${drumOns.length}`);

  // Verify all 4 chord voices were captured in Track 3's phrase
  const phrase = rack.snapshot()[fmSlot].phrase;
  const steps = Object.keys(phrase.notes);
  assert.equal(steps.length, 1);
  const step = steps[0];
  const recordedPitches = [
    phrase.notes[step].pitch,
    ...phrase.chords[step].map(n => n.pitch),
  ].sort((a, b) => a - b);
  assert.deepEqual(recordedPitches, chordPitches);
  rack.stop();
});

test("save/reload recalls distinctive FM patch and replays 4-note chord over Track 1 drums", () => {
  const {stored, sent, drumHits, connect} = createHarness();
  let rack = connect();
  rack.project();

  for (const step of [0, 8]) rack.receiveCR([163, step, 110]);
  rack.receiveCR([175, 119, 8 + fmSlot]);
  rack.receiveFM([...header, 66, fmSlot, fmType, 247]);
  rack.receiveFM([...header, 84, fmSlot, ...distinctivePatch, 247]);

  rack.receiveCR([175, 109, 1]);
  rack.receiveCR([250]);
  ticks(rack, 1);
  for (const k of crKeys) rack.receiveCR([165, k, 100]);
  ticks(rack, 12);
  for (const k of crKeys) rack.receiveCR([165, k, 0]);
  rack.receiveCR([175, 109, 1]);
  rack.receiveCR([252]);
  const savedSnapshot = rack.snapshot();
  rack.stop();

  // Reload into a fresh engineSlots instance backed by the same storage
  sent.length = 0;
  drumHits.length = 0;
  assert.ok(stored.get("CircuitBuddy.Slots.4.2"));
  rack = connect();
  rack.project();

  assert.equal(rack.snapshot()[fmSlot].type, fmType);
  assert.deepEqual(rack.snapshot()[fmSlot].patch, distinctivePatch);
  assert.deepEqual(rack.snapshot()[fmSlot].phrase, savedSnapshot[fmSlot].phrase);
  assert(
    sent.some(m => m.join() === [...header, 92, fmSlot, ...distinctivePatch, 247].join()),
    "Reload should push recalled FM patch via SysEx 92",
  );

  // Replay and verify both Track 1 drums and Track 3 4-note chord play back, then stop cleanly
  sent.length = 0;
  rack.receiveCR([250]);
  ticks(rack, 1);
  assert(drumHits.some(h => h.vel === 110), "Reloaded Track 1 drum loop should play");
  for (const pitch of chordPitches) {
    assert(sent.some(m => m[0] === fmNoteOn && m[1] === pitch && m[2] === 100), `Reloaded chord missing Note On ${pitch}`);
  }

  // Transport Stop (252) must emit Note Off for every active chord voice
  sent.length = 0;
  rack.receiveCR([252]);
  for (const pitch of chordPitches) {
    assert(sent.some(m => m[0] === fmNoteOff && m[1] === pitch && m[2] === 0), `Stop missing Note Off cleanup for ${pitch}`);
  }
  rack.stop();
});

test("note-off cleanup on track switch and MIDI panic while holding 4-note FM chord", () => {
  const {sent, connect} = createHarness();
  const rack = connect();
  rack.project();

  rack.receiveCR([175, 119, 8 + fmSlot]);
  rack.receiveFM([...header, 66, fmSlot, fmType, 247]);
  rack.receiveFM([...header, 84, fmSlot, ...distinctivePatch, 247]);

  // Hold 4-note chord via CR keyboard and switch away to Track 4 without releasing keys
  for (const k of crKeys) rack.receiveCR([165, k, 90]);
  sent.length = 0;
  rack.receiveCR([175, 119, 8 + fmSlot + 1]);
  for (const pitch of chordPitches) {
    assert(sent.some(m => m[0] === fmNoteOff && m[1] === pitch && m[2] === 0), `Track switch missing Note Off for ${pitch}`);
  }

  // Re-select Track 3, hold 4-note chord again, and trigger MIDI Panic (CC 123)
  rack.receiveCR([175, 119, 8 + fmSlot]);
  for (const k of crKeys) rack.receiveCR([165, k, 90]);
  sent.length = 0;
  rack.receiveCR([176, 123, 0]);
  for (const pitch of chordPitches) {
    assert(sent.some(m => m[0] === fmNoteOff && m[1] === pitch && m[2] === 0), `Panic missing Note Off for ${pitch}`);
  }
  for (let ch = 0; ch < 16; ch++) {
    assert(sent.some(m => m[0] === 176 + ch && m[1] === 123 && m[2] === 0), `Panic missing CC 123 on channel ${ch}`);
  }
  rack.stop();
});
