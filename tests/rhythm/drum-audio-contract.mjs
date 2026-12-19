import test from "node:test";
import assert from "node:assert/strict";
import {readFile} from "node:fs/promises";
import {SimulatedRhythm} from "../../web/drum-simulator.js";

const wasmBytes = await readFile(new URL("../../web/drum-engine.wasm", import.meta.url));
const module = await WebAssembly.compile(wasmBytes);

function hitPacket(pack, slot, velocity = 127) {
  return Uint8Array.of(240, 125, 67, 66, 88, pack, slot, velocity, 247);
}

function renderInt16(rhythm, frames) {
  const out = new Float32Array(frames);
  rhythm.render(out);
  return Array.from(out, (v) => Math.round(v * 32768));
}

test("kick does not cut off a ringing cymbal", () => {
  const cymbal = Int16Array.from({length: 64}, (_, i) => 1000 + i);
  const kick = Int16Array.of(500, -500);
  const rhythm = new SimulatedRhythm(module, [cymbal, kick], 0);

  assert.equal(rhythm.receive(hitPacket(0, 0)), true);
  assert.deepEqual(renderInt16(rhythm, 4), [1000, 1001, 1002, 1003]);
  assert.equal(rhythm.core.kit_active(), 1);

  assert.equal(rhythm.receive(hitPacket(0, 1)), true);
  assert.deepEqual(renderInt16(rhythm, 4), [1504, 505, 1006, 1007]);
  assert.equal(rhythm.core.kit_active(), 1);
});

test("9th hit steals and replaces the oldest active voice", () => {
  const bank = Array.from({length: 10}, (_, i) => new Int16Array(8).fill((i + 1) * 100));
  const rhythm = new SimulatedRhythm(module, bank, 0);

  for (let i = 0; i < 8; i++) {
    assert.equal(rhythm.receive(hitPacket(0, i)), true);
  }
  assert.deepEqual(renderInt16(rhythm, 2), [3600, 3600]);
  assert.equal(rhythm.core.kit_active(), 8);

  // 9th hit (900) steals oldest active voice (100): 3600 - 100 + 900 = 4400.
  assert.equal(rhythm.receive(hitPacket(0, 8)), true);
  assert.deepEqual(renderInt16(rhythm, 2), [4400, 4400]);
  assert.equal(rhythm.core.kit_active(), 8);

  // 10th hit (1000) steals next oldest active voice (200): 4400 - 200 + 1000 = 5200.
  assert.equal(rhythm.receive(hitPacket(0, 9)), true);
  assert.deepEqual(renderInt16(rhythm, 2), [5200, 5200]);
  assert.equal(rhythm.core.kit_active(), 8);
});

test("switching packs retires active and queued samples cleanly with no stale reads", () => {
  const cymbalA = Int16Array.from({length: 64}, (_, i) => 1000 + i);
  const kickA = Int16Array.of(500, -500);
  const rhythm = new SimulatedRhythm(module, [cymbalA, kickA], 0, 1);

  assert.equal(rhythm.receive(hitPacket(0, 0)), true);
  assert.deepEqual(renderInt16(rhythm, 4), [1000, 1001, 1002, 1003]);
  assert.equal(rhythm.core.kit_active(), 1);

  // Enqueue a second hit that is still in the ring when pack switch occurs.
  assert.equal(rhythm.receive(hitPacket(0, 1)), true);

  // Switch to pack 1 (generation 2) with slot 0 populated and slot 1 unassigned.
  const snareB = Int16Array.of(111, 222, 333, 444);
  rhythm.switchPack([snareB, null], 1);
  assert.equal(rhythm.pack, 1);
  assert.equal(rhythm.generation, 2);
  assert.equal(rhythm.core.kit_active(), 0);

  // No leftover audio from active cymbal or queued kick.
  assert.deepEqual(renderInt16(rhythm, 8), [0, 0, 0, 0, 0, 0, 0, 0]);

  // Stale pack 0 hit and unassigned slot 1 in pack 1 are both rejected.
  assert.equal(rhythm.receive(hitPacket(0, 0)), false);
  assert.equal(rhythm.receive(hitPacket(1, 1)), false);
  assert.deepEqual(renderInt16(rhythm, 4), [0, 0, 0, 0]);

  // Valid pack 1 hit plays new PCM cleanly.
  assert.equal(rhythm.receive(hitPacket(1, 0)), true);
  assert.deepEqual(renderInt16(rhythm, 8), [111, 222, 333, 444, 0, 0, 0, 0]);
});
