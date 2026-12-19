import assert from "node:assert/strict";
import {test} from "node:test";
import {OrganLoop} from "../../web/organ-loop.js";
import {moveChord, setGate} from "../../web/rings-edits.js";

const lane = Object.freeze([
  {step: 0, pitch: 60, velocity: 103, gate: 3},
  {step: 0, pitch: 64, velocity: 72, gate: 1},
  {step: 0, pitch: 67, velocity: 81, gate: 7},
  {step: 8, pitch: 60, velocity: 48, gate: 1},
  {step: 15, pitch: 72, velocity: 55, gate: 6}
].map(Object.freeze));

test("move a chord onto other pitches at step 16 and keep each note's settings", () => {
  const moved = moveChord(lane, 0, 15);
  assert.deepEqual(moved, lane.map(note => ({...note, step: note.step === 0 ? 15 : note.step})));
  assert.deepEqual(lane.map(n => n.step), [0, 0, 0, 8, 15]);
  assert.strictEqual(moveChord(moved, 15, 15), moved);
  assert.deepEqual(moveChord(moved, 15, 0).map(n => n.step), [0, 0, 0, 8, 0]);
});

test("reject the entire move if one pitch is occupied or the source is empty", () => {
  assert.throws(() => moveChord(lane, 0, 8), /same pitch/);
  assert.throws(() => moveChord(lane, 4, 8), /no notes/);
  assert.deepEqual(lane.map(n => n.step), [0, 0, 0, 8, 15]);
});

test("a gate can wrap and overlap a retrigger while both attacks keep their own releases", () => {
  const edited = setGate(lane, 8, 60, 16);
  assert.deepEqual(edited, lane.map(n => n.step === 8 ? {...n, gate: 16} : n));
  assert.strictEqual(setGate(edited, 8, 60, 16), edited);
  assert.deepEqual(setGate(edited, 8, 60, 1), lane);
  const loop = OrganLoop.load({length: 16, notes: edited, rotor: {}});
  const first = loop.events(8).find(e => e.note === 60);
  const second = loop.events(16).find(e => e.note === 60);
  assert.notEqual(first.id, second.id);
  assert(loop.events(19).some(e => e.type === "off" && e.id === second.id));
  assert(loop.events(24).some(e => e.type === "off" && e.id === first.id));
});

test("invalid selectors, gates and input notes cannot change the lane", () => {
  for (const step of [-1, 16, 1.5, "1", NaN]) {
    assert.throws(() => moveChord(lane, step, 1), RangeError);
    assert.throws(() => moveChord(lane, 0, step), RangeError);
    assert.throws(() => setGate(lane, step, 60, 3), RangeError);
  }
  for (const gate of [0, 17, 1.5, "2", Infinity])
    assert.throws(() => setGate(lane, 0, 60, gate), RangeError);
  for (const pitch of [-1, 128, 60.5, "60"])
    assert.throws(() => setGate(lane, 0, pitch, 2), RangeError);
  assert.throws(() => setGate(lane, 0, 61, 2), /no note/);
  for (const bad of [null, [...lane, lane[0]], [{...lane[0], velocity: 0}]]) {
    assert.throws(() => moveChord(bad, 0, 0), /invalid notes/);
    assert.throws(() => setGate(bad, 0, 60, 1), /invalid notes/);
  }
});
