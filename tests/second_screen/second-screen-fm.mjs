// Plain-node test for web/second-screen.js: the FM trace maths from firmware/fm.h, and a whole
// logical stream (HELLO, PAGE 15, ENGINE) pushed through the page's own file handler.
// No packages: a recording canvas and a fake document stand in for the browser.
import assert from "node:assert/strict";

const calls = [];   // every canvas method call: [name, ...args]
const target = {};
const canvas = new Proxy(target, {
  get(t, key) {
    if (typeof key === "symbol") return undefined;
    if (key === "measureText") return value => ({width: String(value).length * 8});
    if (key in t) return t[key];
    return (...args) => { calls.push([key, ...args]); };
  },
  set(t, key, value) { t[key] = value; return true; },
});
const labels = () => calls.filter(call => call[0] === "fillText").map(call => String(call[1]));

const nodes = new Map();
globalThis.document = {
  fonts: {ready: Promise.resolve()},
  getElementById(id) {
    if (!nodes.has(id)) nodes.set(id, {
      getContext: () => canvas, clientWidth: 844, clientHeight: 390,
      addEventListener(type, handler) { this[type] = handler; },
      setAttribute() {}, textContent: "", hidden: false,
    });
    return nodes.get(id);
  },
};
globalThis.devicePixelRatio = 1;
globalThis.requestAnimationFrame = callback => callback();
globalThis.addEventListener = () => {};

const {fmTrace, chordNotes} = await import("../../web/second-screen.js");

// --- The trace maths -------------------------------------------------------
// Every ratio at pure and maximum depth/feedback: 200 finite, bounded samples.
const RATIOS = 8;
for (let ratio = 0; ratio < RATIOS; ratio++) for (const [depth, feedback] of [[0, 0], [127, 127]]) {
  const trace = fmTrace(ratio, depth, feedback);
  assert.equal(trace.length, 200, `ratio ${ratio}, depth ${depth}, feedback ${feedback}: 200 points`);
  for (const [i, value] of trace.entries()) {
    assert.ok(Number.isFinite(value), `ratio ${ratio} point ${i}: finite`);
    assert.ok(value >= -1 && value <= 1, `ratio ${ratio} point ${i}: within -1..1 (${value})`);
  }
}
assert.equal(fmTrace(2, 64, 32, 64).length, 64, "the point count is the caller's");
assert.equal(fmTrace(0, 0, 0, 3).length, 3, "even a short trace honours the count");

// Depth 0 with no feedback is exactly one sine over two cycles.
for (let ratio = 0; ratio < RATIOS; ratio++) {
  const trace = fmTrace(ratio, 0, 0);
  trace.forEach((value, i) => {
    const t = i / (trace.length - 1) * 2;
    assert.ok(Math.abs(value - Math.sin(2 * Math.PI * t)) < 1e-12,
      `ratio ${ratio} point ${i}: depth 0 is a pure sine`);
  });
}

// Raising depth bends the carrier: the modulator is no longer silent.
const quiet = fmTrace(2, 0, 0), bright = fmTrace(2, 120, 0);
assert.ok(quiet.every((value, i) => Math.abs(value - bright[i]) < 0.01) === false,
  "raising depth changes the trace");
const change = Math.max(...quiet.map((value, i) => Math.abs(value - bright[i])));
assert.ok(change > 0.1, `depth makes an audible difference (max change ${change.toFixed(3)})`);

// chordNotes still exports from the same module (the FM page shares it).
assert.deepEqual(chordNotes(60, 0, 0), [60, 64, 67], "a C major triad is unchanged");
assert.deepEqual(chordNotes(60, 1, 0), [60, 63, 67], "minor quality lowers the third");

// --- A whole stream through the page's file handler -----------------------
const bytes = Uint8Array.of(
  240, 125, 70, 83, 0x10, 1, 0, 247,                                       // HELLO, version 1
  240, 125, 70, 83, 0x11, 15, 1, 6, 2, 0, 247,                             // PAGE 15 (FM), track 1, engine 6
  // ENGINE: scan, chorus, tone, cutoff, resonance, poly, arp,
  //         chord quality/voicing/strum/root, then FM ratio/depth/feedback/decay.
  240, 125, 70, 83, 0x16, 64, 0, 64, 64, 0, 0, 0, 0, 0, 0, 60, 2, 90, 40, 60, 247,
);
calls.length = 0;
nodes.get("file").change({target: {files: [{
  name: "fm.syx",
  arrayBuffer: async () => bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength),
}]}});
await new Promise(resolve => setImmediate(resolve));

assert.equal(nodes.get("status").textContent, "fm.syx: 3 messages", "the handler reports all three messages");
const texts = labels();
assert.ok(texts.includes("ENGINE") && texts.includes("·  FM"), "the FM page is drawn");
assert.ok(texts.includes("Ratio 3/2"), "ratio index 2 is drawn as 3/2");
assert.ok(texts.includes("Depth 90"), "the depth readout comes from the ENGINE message");
assert.ok(texts.includes("FEEDBACK 40"), "the feedback header comes from the ENGINE message");

console.log("Second screen FM: every ratio bounded, depth 0 a pure sine, depth bends it, and an ENGINE stream draws Ratio 3/2.");
