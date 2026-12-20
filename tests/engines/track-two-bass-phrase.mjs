import assert from "node:assert/strict";
import { OrganLoop } from "../../web/organ-loop.js";
import { readFile } from "node:fs/promises";

// 1. Verify OrganLoop records, wraps, and emits sequencer on/off events for Track 2 Bass.
const loop = new OrganLoop(16);
loop.beginPass(16);
loop.attack("module-pad-24", 48, 110, 0);
loop.release("module-pad-24", 3);
loop.attack("typing-KeyA", 60, 127, 8);
loop.finish(10);

const snap = loop.snapshot();
assert.deepEqual(snap.notes, [
  { step: 0, pitch: 48, velocity: 110, gate: 3 },
  { step: 8, pitch: 60, velocity: 127, gate: 2 },
]);

const played = [];
for (let tick = 0; tick < 16; tick++) {
  for (const ev of loop.events(tick)) {
    played.push({ tick, ...ev });
  }
}
assert.equal(played.some(e => e.type === "on" && e.tick === 0 && e.note === 48 && e.velocity === 110), true);
assert.equal(played.some(e => e.type === "off" && e.tick === 3), true);
assert.equal(played.some(e => e.type === "on" && e.tick === 8 && e.note === 60 && e.velocity === 127), true);
assert.equal(played.some(e => e.type === "off" && e.tick === 10), true);

// 2. Verify OrganLoop.load cold-reloads the recorded Bass phrase and replays its events.
const reloadedLoop = OrganLoop.load({ ...snap, rotor: {} });
assert.deepEqual(reloadedLoop.snapshot(), snap);
const replayed = [];
for (let tick = 0; tick < 16; tick++) {
  for (const ev of reloadedLoop.events(tick)) {
    replayed.push({ tick, ...ev });
  }
}
assert.equal(replayed.some(e => e.type === "on" && e.tick === 0 && e.note === 48 && e.velocity === 110), true);
assert.equal(replayed.some(e => e.type === "off" && e.tick === 3), true);
assert.equal(replayed.some(e => e.type === "on" && e.tick === 8 && e.note === 60 && e.velocity === 127), true);
assert.equal(replayed.some(e => e.type === "off" && e.tick === 10), true);

// 3. Verify web/lab.js and web/native-grid.js wire Track 2 Bass recording, K2 Resonance,
//    cold-reload patch/phrase recall, and playback alongside Track 1 drums.
const [labSrc, gridSrc] = await Promise.all([
  readFile(new URL("../../web/lab.js", import.meta.url), "utf8"),
  readFile(new URL("../../web/native-grid.js", import.meta.url), "utf8"),
]);
assert.match(labSrc, /bassLoop\s*=\s*new OrganLoop\(\)/);
assert.match(labSrc, /bassAudio\.noteOn\(event\.note,\s*event\.velocity,\s*"sequencer",\s*at\)/);
assert.match(labSrc, /bassLoop\.attack\(id,\s*note,\s*velocity,\s*recordTick\(\)\)/);
assert.match(labSrc, /bassLoop\.release\(id,\s*recordTick\(\)\)/);
assert.match(labSrc, /bassLoop:\s*bass\.snapshot\(\)/);
assert.match(labSrc, /\["K1 Cutoff",\s*setBassCutoff\],\s*\["K2 Resonance",\s*setBassResonance\]/);
assert.match(labSrc, /m\.field\s*===\s*"repeats"\)\s*setBassResonance\(clamp\(bassResonance\s*\+\s*m\.d,\s*0,\s*127\)\)/);
assert.match(labSrc, /trackTwo:\s*\{\s*engine:\s*trackTwoEngine,\s*cutoff:\s*bassCutoff,\s*resonance:\s*bassResonance\s*\}/);
assert.match(labSrc, /bassCutoff\s*=\s*slotTwo\.cutoff;\s*bassResonance\s*=\s*slotTwo\.resonance\s*\?\?\s*38;/);
assert.match(labSrc, /restoredBass\s*=\s*p\.bassLoop\s*===\s*undefined\s*\?\s*new OrganLoop\(p\.patternLength\)\s*:\s*OrganLoop\.load\(\{\.\.\.p\.bassLoop,\s*rotor:\s*\{\}\}\)/);
assert.match(labSrc, /voice\.setCutoff\(bassCutoff\);\s*voice\.setResonance\(bassResonance\);/);
// Sample lanes use independent event timing; Bass still advances once on the transport step.
const scheduleSrc=labSrc.slice(labSrc.indexOf("function schedule(){"),labSrc.indexOf("function stop(){"));
assert.match(scheduleSrc, /else playLane\(event\);[\s\S]*bassEvents\s*=\s*trackTwoEngine\s*===\s*"Bass"\s*&&\s*bassAudio\s*\?\s*bassLoop\.events\(nextTick\)\s*:\s*\[\]/);
assert.equal([...scheduleSrc.matchAll(/bassLoop\.events\(/g)].length,1);
assert.match(gridSrc, /canRecord\s*=\s*\(\)\s*=>\s*buddyPlaySlot\s*\|\|\s*\(guestSlot\s*===\s*9\s*&&\s*trackTwoEngine\s*===\s*"Bass"\)/);
assert.match(gridSrc, /setTrackTwoEngine\(engine\)/);

console.log("Track 2 Bass phrase recording, K2 Resonance, cold-reload recall, and sequencer replay passed.");
