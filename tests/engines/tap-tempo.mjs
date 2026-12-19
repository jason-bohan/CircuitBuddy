import assert from "node:assert/strict";
import {TapTempo} from "../../web/tap-tempo.js";

const clock = new TapTempo();
const tap = times => times.map(time => clock.tap(time));
assert.deepEqual(tap([0, 500, 1000]), [null, null, 120]);
assert.deepEqual(tap([1600, 2200, 2800, 3400]), [113, 109, 104, 100]);
assert.deepEqual(tap([6000, 6250, 6500]), [null, null, 240]);
clock.reset();
assert.deepEqual(tap([0, 1600, 3200]), [null, null, 40]);
assert.deepEqual(tap([50, 150, 250]), [null, null, 240]);
