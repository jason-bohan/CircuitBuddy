// Next playable slice 6: a base sound edit changes every hit of that sound; a lock
// on one held hit changes only that hit. Real bridge lane, real compiled kit mixer.
import test from "node:test";
import assert from "node:assert/strict";
import {readFile} from "node:fs/promises";
import {engineSlots, validateSlots} from "../../web/engine-slots.js";
import {newKit, hitPacket} from "../../web/drum-kit.js";
import {SimulatedRhythm, names, demoSample} from "../../web/drum-simulator.js";

const module = await WebAssembly.compile(await readFile(new URL("../../web/drum-engine.wasm", import.meta.url)));
const samples = names.map((_, i) => demoSample(i, 8000));
const FRAMES_PER_TICK = 320, STEP = 6 * FRAMES_PER_TICK, BAR = 16 * STEP; // one step holds a whole 0.24 s kick

function rig({empty = false} = {}) {
  const rhythm = new SimulatedRhythm(module, samples), packets = [], reports = [], drafts = new Map();
  const kit = {binding: () => ({pack: 0, project: 0}), sendKitHit(p) { packets.push(p); assert(rhythm.receive(p), "mixer accepts " + p); return true; }};
  const rack = engineSlots({kit, fm: {send() {}}, report: m => reports.push(m),
    storage: {getItem: k => drafts.get(k) ?? null, setItem: (k, v) => drafts.set(k, v)}});
  if (!empty) {
    rack.setKit(newKit(names.map((_, i) => i)));
    // Kick (sound 1) on steps 1 and 9; snare (sound 2) on step 5.
    rack.toggleKitStep(0, 0); rack.toggleKitStep(8, 0); rack.toggleKitStep(4, 1);
    rack.receiveCR([175, 119, 1]); // Rhythm focuses the drum kit (slot 1)
  }
  return {rhythm, packets, reports, rack, drafts};
}

// Two bars from Start: the step each packet played on, and the mono mix.
function play({rhythm, packets, rack}, bars = 2) {
  packets.length = 0; rhythm.core.kit_clear(); // drop auditions struck before Start
  const audio = new Float32Array(bars * BAR), hits = [];
  rack.receiveCR([250]);
  for (let tick = 0; tick < bars * 96; tick++) {
    const before = packets.length;
    rack.receiveCR([248]);
    for (const p of packets.slice(before)) hits.push({step: tick / 6, packet: p});
    rhythm.render(audio.subarray(tick * FRAMES_PER_TICK, (tick + 1) * FRAMES_PER_TICK));
  }
  rack.receiveCR([252]); rhythm.core.kit_clear();
  return {hits, audio};
}

const window = (audio, step) => Array.from(audio.subarray(step * STEP, step * STEP + STEP));
const packetAt = (run, step) => run.hits.filter(h => h.step === step).map(h => h.packet);
const baseline = play(rig());

test("baseline unshaped hits use 9-byte packets and identical kick audio", () => {
  assert.deepEqual(baseline.hits.map(h => h.step), [0, 4, 8, 16, 20, 24]);
  assert.deepEqual(packetAt(baseline, 0), [hitPacket(0, 0, 96)]);
  assert.deepEqual(window(baseline.audio, 0), window(baseline.audio, 8), "both kicks start identical");
});

test("base edits for Start, Cutoff, and Drive move all hits of the sound and leave other lanes untouched", () => {
  const r = rig();
  r.rack.finger(r.rack.kitState().pads.indexOf(0), 100); r.rack.finger(r.rack.kitState().pads.indexOf(0), 0);
  r.rack.receiveCR([175, 111, 64 + 40]);
  assert.deepEqual(r.rack.kitState().start.slice(0, 2), [40, 0]);
  assert.match(r.reports.at(-1), /Sound 1 · Start 40$/);
  const startRun = play(r);
  for (const step of [0, 8, 16, 24]) assert.deepEqual(packetAt(startRun, step), [hitPacket(0, 0, 96, 40, 127)], "every kick hit moves");
  for (const step of [4, 20]) assert.deepEqual(packetAt(startRun, step), packetAt(baseline, step), "the snare is untouched");
  assert.notDeepEqual(window(startRun.audio, 0), window(baseline.audio, 0));
  assert.deepEqual(window(startRun.audio, 0), window(startRun.audio, 8), "both kicks change the same way");
  // Clamped at the end of the range; a relative turn never wraps.
  r.rack.receiveCR([175, 111, 127]); r.rack.receiveCR([175, 111, 127]);
  assert.equal(r.rack.kitState().start[0], 127);

  // Base Cutoff and Drive edits also affect every hit of the selected sound identically.
  r.rack.selectKitSound(0);
  assert.equal(r.rack.editKitSound("cutoff", -47), 80);
  assert.equal(r.rack.editKitSound("drive", 32), 32);
  const shapedRun = play(r);
  for (const step of [0, 8, 16, 24]) assert.deepEqual(packetAt(shapedRun, step), [hitPacket(0, 0, 96, 127, 80, 32)]);
  for (const step of [4, 20]) assert.deepEqual(packetAt(shapedRun, step), packetAt(baseline, step));
  assert.deepEqual(window(shapedRun.audio, 0), window(shapedRun.audio, 8));
  assert.deepEqual(window(shapedRun.audio, 4), window(baseline.audio, 4));
});

test("Start, Cutoff, and Drive locks on one held hit isolate adjacent hits and lanes", () => {
  const lockedRig = rig();
  const {rack} = lockedRig;
  assert.equal(rack.holdKitHit(8, 1), false, "no snare on step 9");
  assert(rack.holdKitHit(8, 0));
  rack.receiveCR([175, 111, 64 + 50]);
  assert.equal(rack.editKitSound("cutoff", -90), 37);
  assert.equal(rack.editKitSound("drive", 88), 88);
  rack.releaseKitHit();

  assert.equal(rack.kitState().start, undefined, "the kick's base Start is unchanged");
  assert.equal(rack.kitState().cutoff, undefined, "the kick's base cutoff is unchanged");
  assert.equal(rack.kitState().drive, undefined, "the kick's base drive is unchanged");

  const run = play(lockedRig);
  for (const step of [8, 24]) assert.deepEqual(packetAt(run, step), [hitPacket(0, 0, 96, 50, 37, 88)], "the held hit carries all three locks");
  for (const step of [0, 4, 16, 20]) assert.deepEqual(packetAt(run, step), packetAt(baseline, step), "adjacent hits and lanes unchanged");
  // Audio: adjacent kick and snare are sample-identical to baseline in both bars.
  for (const step of [0, 4, 16, 20]) assert.deepEqual(window(run.audio, step), window(baseline.audio, step));
  assert.notDeepEqual(window(run.audio, 8), window(baseline.audio, 8));

  // Cutoff lock still removes high-frequency energy compared with an unfiltered Start+Drive hit.
  const hp = w => w.slice(1).reduce((s, v, i) => s + Math.abs(v - w[i]), 0);
  const startDriveOnly = new SimulatedRhythm(module, samples);
  startDriveOnly.receive(hitPacket(0, 0, 96, 50, 127, 88));
  const plain = new Float32Array(STEP); startDriveOnly.render(plain);
  assert(hp(window(run.audio, 8)) < hp(Array.from(plain)), "cutoff removes high-frequency energy");
});

test("clear-to-base restores Start, Cutoff, and Drive independently and explicit dry overrides driven base", () => {
  const r = rig();
  const {rack} = r;
  // Set non-plain base values for all three parameters on kick.
  rack.selectKitSound(0);
  assert.equal(rack.editKitSound("start", 12), 12);
  assert.equal(rack.editKitSound("cutoff", -27), 100);
  assert.equal(rack.editKitSound("drive", 20), 20);
  const inherited = play(r);
  for (const step of [0, 8, 16, 24]) assert.deepEqual(packetAt(inherited, step), [hitPacket(0, 0, 96, 12, 100, 20)]);

  // Lock Start, Cutoff, and Drive on step 9 kick.
  assert(rack.holdKitHit(8, 0));
  assert.equal(rack.editKitSound("start", 38), 50);
  assert.equal(rack.editKitSound("cutoff", -63), 37);
  assert.equal(rack.editKitSound("drive", 72), 92);
  rack.releaseKitHit();

  // Clear Cutoff only: Start and Drive remain locked, Cutoff inherits base 100.
  assert(rack.holdKitHit(8, 0));
  assert(rack.clearKitLock("cutoff"));
  assert.equal(rack.clearKitLock("cutoff"), false);
  rack.releaseKitHit();
  const afterCutoffClear = play(r);
  assert.deepEqual(packetAt(afterCutoffClear, 8), [hitPacket(0, 0, 96, 50, 100, 92)]);
  assert.deepEqual(packetAt(afterCutoffClear, 0), [hitPacket(0, 0, 96, 12, 100, 20)]);

  // Clear Start only: Drive remains locked, Start inherits base 12.
  assert(rack.holdKitHit(8, 0));
  assert(rack.clearKitLock("start"));
  assert.equal(rack.clearKitLock("start"), false);
  rack.releaseKitHit();
  const afterStartClear = play(r);
  assert.deepEqual(packetAt(afterStartClear, 8), [hitPacket(0, 0, 96, 12, 100, 92)]);

  // Explicit dry Drive lock (0) overrides the driven base (20) on step 9 only.
  assert(rack.holdKitHit(8, 0));
  assert.equal(rack.editKitSound("drive", -127), 0);
  rack.releaseKitHit();
  const dryLock = play(r);
  assert.deepEqual(packetAt(dryLock, 8), [hitPacket(0, 0, 96, 12, 100, 0)]);
  assert.deepEqual(window(dryLock.audio, 0), window(inherited.audio, 0), "adjacent kick keeps base drive");

  // Clear Drive lock: step 9 returns to full inherited base audio.
  assert(rack.holdKitHit(8, 0));
  assert(rack.clearKitLock("drive"));
  assert.equal(rack.clearKitLock("drive"), false);
  rack.releaseKitHit();
  const restored = play(r);
  assert.deepEqual(packetAt(restored, 8), [hitPacket(0, 0, 96, 12, 100, 20)]);
  assert.deepEqual(restored.audio, inherited.audio, "clearing all locks matches base audio sample-for-sample");
});

test("cold save/reopen recall preserves Start, Cutoff, and Drive locks, rejects invalid values, and loads legacy kits", () => {
  const original = rig();
  const {rack} = original;
  rack.selectKitSound(0);
  rack.editKitSound("start", 8);
  rack.editKitSound("cutoff", -27);
  rack.editKitSound("drive", 20);
  assert(rack.holdKitHit(8, 0));
  rack.editKitSound("start", 42);    // locked 50
  rack.editKitSound("cutoff", -63);  // locked 37
  rack.editKitSound("drive", 92);    // locked 112
  rack.releaseKitHit();

  const before = play(original);
  const savedJson = JSON.stringify(rack.snapshot());
  const parsed = JSON.parse(savedJson);
  assert.deepEqual(parsed[0].phrase.notes[8], {pitch: 48, velocity: 96, gate: 1, start: 50, cutoff: 37, drive: 112});
  validateSlots(parsed);

  // Reject out-of-range lock and kit base values before restoring.
  for (const [field, pattern] of [["start", /start lock/], ["cutoff", /cutoff lock/], ["drive", /drive lock/]]) {
    const bad = structuredClone(parsed);
    bad[0].phrase.notes[8][field] = 128;
    assert.throws(() => validateSlots(bad), pattern);
  }
  const badBase = structuredClone(parsed);
  badBase[0].kit.start = [1, 2];
  assert.throws(() => validateSlots(badBase), /kit/i);

  // Cold reopen into a fresh session with empty storage and a fresh WASM mixer.
  const cold = rig({empty: true});
  assert.equal(cold.drafts.size, 0);
  assert.equal(cold.rack.snapshot()[0], null);
  cold.rack.restore(JSON.parse(savedJson));
  cold.rack.receiveCR([175, 119, 1]);
  const after = play(cold);
  assert.deepEqual(packetAt(after, 8), [hitPacket(0, 0, 96, 50, 37, 112)]);
  assert.deepEqual(packetAt(after, 0), [hitPacket(0, 0, 96, 8, 100, 20)]);
  assert.deepEqual(after.audio, before.audio, "cold reopen renders sample-identical audio");

  // Legacy kit without start/cutoff/drive arrays or hit locks still loads and renders unchanged.
  const legacy = structuredClone(rig().rack.snapshot());
  validateSlots(legacy);
  assert.equal(legacy[0].kit.start, undefined);
  assert.equal(legacy[0].kit.cutoff, undefined);
  assert.equal(legacy[0].kit.drive, undefined);
  const old = rig();
  old.rack.restore(legacy);
  assert.deepEqual(play(old).audio, baseline.audio, "legacy kit renders as before");
});

test("removed held hit never falls through to base edit and simultaneous tail mixes linearly", () => {
  const r = rig();
  assert(r.rack.holdKitHit(0, 0));
  r.rack.toggleKitStep(0, 0);
  for (const id of ["start", "cutoff", "drive"]) assert.equal(r.rack.editKitSound(id, 10), null);
  assert.equal(r.rack.kitState().start, undefined);
  assert.equal(r.rack.kitState().cutoff, undefined);
  assert.equal(r.rack.kitState().drive, undefined);

  // Render the same simultaneous tail and driven kick separately and together at unity velocity.
  const render = (...packets) => {
    const mixer = new SimulatedRhythm(module, [Int16Array.of(9000, -9000, 7000), Int16Array.of(-300, 200, -300)]);
    for (const packet of packets) assert(mixer.receive(packet));
    const audio = new Float32Array(3); mixer.render(audio);
    return Array.from(audio, x => x * 32768);
  };
  const wet = hitPacket(0, 0, 127, 0, 127, 127), tail = hitPacket(0, 1, 127);
  assert.deepEqual(render(wet), [32767, -32768, 28000]);
  assert.deepEqual(render(wet, tail), render(wet).map((x, i) => x + render(tail)[i]));
});
