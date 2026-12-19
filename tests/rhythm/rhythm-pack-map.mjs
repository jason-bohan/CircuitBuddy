import test from "node:test";
import assert from "node:assert/strict";
import {rhythmPackMap} from "../../web/rhythm-pack-map.js";

const rows = [
  {id: 4, name: "Buddy FM"}, {id: 3, name: "Buddy Rings"},
  {id: 1, name: "Buddy Formant"}, {id: 2, name: "Buddy303"},
  {id: 31, name: "Last pack"},
];

test("shows physical pad positions without compressing gaps", () => {
  const map = rhythmPackMap();
  assert.equal(map.setDirectory(rows), true);
  const {pads} = map.snapshot();
  assert.equal(pads.length, 32);
  assert.deepEqual(pads.slice(0, 6).map(p => [p.pad, p.name]), [
    [1, null], [2, "Buddy Formant"], [3, "Buddy303"], [4, "Buddy Rings"],
    [5, "Buddy FM"], [6, null],
  ]);
  assert.equal(pads[31].name, "Last pack");
});

test("both proposed encoders scroll the same named cursor but never change Active", () => {
  const map = rhythmPackMap();
  map.setDirectory(rows);
  map.setActive(1);
  assert.equal(map.move("fm1-select", 1), false);
  map.open();
  assert.equal(map.snapshot().highlighted, 1);
  assert.equal(map.move("fm1-select", 1), true);
  assert.equal(map.snapshot().highlighted, 2);
  assert.equal(map.move("rhythm-knob-2", -1), true);
  assert.equal(map.snapshot().highlighted, 1);
  assert.equal(map.move("rhythm-knob-2", -1), true);
  assert.equal(map.snapshot().highlighted, 31);
  assert.equal(map.snapshot().active, 1);
  assert.equal(map.move("rhythm-knob-1", 1), false);
  map.close();
  assert.equal(map.move("rhythm-knob-2", 1), false);
});

test("new active readback does not overwrite a browsing highlight", () => {
  const map = rhythmPackMap();
  map.setDirectory(rows);
  map.setActive(1);
  map.open();
  map.move("fm1-select", 1);
  map.setActive(3);
  const state = map.snapshot();
  assert.equal(state.highlighted, 2);
  assert.equal(state.active, 3);
  assert.equal(state.pads[2].highlighted, true);
  assert.equal(state.pads[3].active, true);
  map.setActive(null);
  assert.equal(map.snapshot().active, null);
  assert.equal(map.snapshot().highlighted, 2);
  map.reset();
  assert.equal(map.snapshot().open, false);
  assert.equal(map.snapshot().pads.every(p => p.name === null), true);
});

test("malformed or duplicate directories leave the last known map intact", () => {
  const map = rhythmPackMap();
  map.setDirectory(rows);
  map.open();
  const before = map.snapshot();
  for (const bad of [[rows[0], rows[0]], [{id: 32, name: "bad"}], [{id: 1, name: " "}], [{id: 1, name: "a\nb"}]]) {
    assert.equal(map.setDirectory(bad), false);
    assert.deepEqual(map.snapshot(), before);
  }
  map.setDirectory([]);
  assert.equal(map.snapshot().highlighted, null);
  assert.equal(map.move("fm1-select", 1), false);
});
