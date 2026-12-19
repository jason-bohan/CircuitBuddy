import test from "node:test";
import assert from "node:assert/strict";
import { engineSlots } from "../../web/engine-slots.js";
import { FxRack } from "../../web/fx-rack.js";

function memoryStorage(seed = {}) {
  const map = new Map(Object.entries(seed).map(([k, v]) => [k, JSON.stringify(v)]));
  return {
    getItem(k) { return map.has(k) ? map.get(k) : null; },
    setItem(k, v) { map.set(k, String(v)); },
    removeItem(k) { map.delete(k); },
  };
}

function makeSysex82(pack, project, slot, cc, value) {
  return new Uint8Array([240, 125, 67, 66, 82, pack, project, slot, cc, value, 247]);
}

test("SysEx 82 edits only the addressed WTS lane chorus/tone and leaves sibling WTS lanes and Organ untouched", () => {
  const projectKey = "CircuitBuddy.Slots.7.5";
  const initial = [
    { type: 1, phrase: { version: 1, bars: 1, notes: {}, automation: {} } },
    { type: 2, patch: [32, 1, 70] },
    { type: 2, patch: [28, 0, 70], phrase: { version: 1, bars: 1, notes: {}, automation: {} } },
    { type: 2, patch: [64, 1, 80], phrase: { version: 1, bars: 1, notes: {}, automation: {} } },
    { type: 7, patch: [2, 64], phrase: { version: 1, bars: 1, notes: {}, automation: {} } },
  ];
  const storage = memoryStorage({ [projectKey]: initial });
  const sent = [];
  const binding = { pack: 7, project: 5 };
  const slots = engineSlots({
    fm: { send(msg) { sent.push(Array.from(msg)); } },
    kit: { binding: () => binding, send() {} },
    report() {},
    storage,
  });
  slots.project();

  // Edit slot 2 (Track 3) chorus mode -> 2 (II) and tone -> 105.
  assert.equal(slots.receiveFM(makeSysex82(7, 5, 2, 93, 2)), true);
  assert.equal(slots.receiveFM(makeSysex82(7, 5, 2, 74, 105)), true);

  const saved = JSON.parse(storage.getItem(projectKey));
  assert.deepEqual(saved[2].patch, [28, 2, 105]);
  assert.deepEqual(saved[3].patch, [64, 1, 80], "sibling WTS lane must remain independent");
  assert.deepEqual(saved[4].patch, [2, 64], "Organ lane must remain untouched");
  assert.deepEqual(saved[1].patch, [32, 1, 70], "primary WTS lane must remain untouched");

  // Ignore SysEx 82 targeting a non-WTS slot (Organ on slot 4) or stale project.
  assert.equal(slots.receiveFM(makeSysex82(7, 5, 4, 93, 3)), true);
  assert.equal(slots.receiveFM(makeSysex82(7, 6, 3, 93, 3)), true);
  const afterIgnored = JSON.parse(storage.getItem(projectKey));
  assert.deepEqual(afterIgnored[3].patch, [64, 1, 80]);
  assert.deepEqual(afterIgnored[4].patch, [2, 64]);
});

test("Master/Insert FxRack keeps Juno chorus scope distinct and supports bypass", () => {
  const rack = new FxRack({ effect: "chorus", chorus: { mode: 1, tone: 88 }, mix: 100 });
  const compact = rack.compactView();
  assert.equal(compact.label, "Juno chorus");
  assert.equal(compact.bypass, false);
  assert.equal(compact.status, "ACTIVE");

  rack.setBypass(true);
  const bypassed = rack.compactView();
  assert.equal(bypassed.bypass, true);
  assert.equal(bypassed.status, "BYPASS");
  assert.equal(rack.extendedView().route, "FM-1 -> Juno chorus [Bypassed] -> Rhythm");
});
