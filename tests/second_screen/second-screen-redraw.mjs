// Redraw benchmark for web/second-screen.js (Next playable slice 9): replays the recorded streams in
// design/second-screen/*.syx, each followed by a short motion tail (playhead, pad hits, knob turns,
// zoom, page/track/engine changes and a resize), through the real decoder and drawing code, once with
// the stable layers off and once on. A recording canvas resolves every layer copy back into the
// operations it holds, so each frame's effective drawing (path, transform, clip and style of every
// fill, stroke and text) must be identical before and after. Prints decode time and draw ops per message.
import assert from "node:assert/strict";
import {readFileSync, readdirSync} from "node:fs";

const DEFAULTS = {fillStyle: "#000000", strokeStyle: "#000000", lineWidth: 1, lineCap: "butt", lineJoin: "miter",
  font: "10px sans-serif", textAlign: "start", textBaseline: "alphabetic", globalCompositeOperation: "source-over"};
const mul = (m, n) => [m[0] * n[0] + m[2] * n[1], m[1] * n[0] + m[3] * n[1], m[0] * n[2] + m[2] * n[3],
  m[1] * n[2] + m[3] * n[3], m[0] * n[4] + m[2] * n[5] + m[4], m[1] * n[4] + m[3] * n[5] + m[5]];
let calls = 0;   // every context method call, main and layers, since the frame began
let lines = 0;

globalThis.Path2D = class {
  commands = [];
  moveTo(...a) { calls++; this.commands.push(["moveTo", a]); }
  lineTo(...a) { calls++; lines++; this.commands.push(["lineTo", a]); }
  closePath() { calls++; this.commands.push(["closePath", []]); }
};

class Ctx {
  constructor(node) { this.node = node; this.reset(); }
  reset() { this.st = {...DEFAULTS, tf: [1, 0, 0, 1, 0, 0], clip: []}; this.stack = []; this.path = []; this.ops = []; }
  snap() { return {...this.st, clip: [...this.st.clip]}; }
  // Only the state an operation renders with is kept, so a stale font does not count against a fill.
  use(op, keys) { const st = {tf: this.st.tf, clip: [...this.st.clip], globalCompositeOperation: this.st.globalCompositeOperation};
    for (const k of keys) st[k] = this.st[k]; this.ops.push({...op, st}); }
  seg(name, args) { calls++; this.path.push([name, args, this.st.tf]); }
  setTransform(...m) { calls++; this.st.tf = m; }
  save() { calls++; this.stack.push(this.snap()); }
  restore() { calls++; if (this.stack.length) this.st = this.stack.pop(); }
  beginPath() { calls++; this.path = []; }
  moveTo(...a) { this.seg("moveTo", a); }
  lineTo(...a) { lines++; this.seg("lineTo", a); }
  closePath() { this.seg("closePath", []); }
  rect(...a) { this.seg("rect", a); }
  roundRect(...a) { this.seg("roundRect", a); }
  arc(...a) { this.seg("arc", a); }
  clip() { calls++; this.st.clip = [...this.st.clip, [...this.path]]; }
  fill(path) {
    calls++;
    const segments = path ? path.commands.map(([name, a]) => [name, a, this.st.tf]) : [...this.path];
    this.use({op: "fill", path: segments}, ["fillStyle"]);
  }
  stroke() { calls++; this.use({op: "stroke", path: [...this.path]}, ["strokeStyle", "lineWidth", "lineCap", "lineJoin"]); }
  fillText(...a) { calls++; this.use({op: "fillText", a}, ["fillStyle", "font", "textAlign", "textBaseline"]); }
  fillRect(...a) { calls++; this.use({op: "fillRect", a}, ["fillStyle"]); }
  measureText(value) { calls++; return {width: String(value).length * 8}; }
  // A layer copied back is replaced by the operations it holds, moved by the copy's transform.
  // "copy" over the whole canvas hides everything drawn before; a pad layer's black backdrop
  // lands on the black background and is dropped.
  drawImage(src, dx, dy) {
    calls++;
    const layer = src.ctx, M = mul(this.st.tf, [1, 0, 0, 1, dx, dy]), whole = src.width === this.node.width && src.height === this.node.height;
    if (this.st.globalCompositeOperation === "copy") { assert.ok(whole && !dx && !dy, "copy covers the canvas"); this.ops = []; }
    const move = path => path.map(([name, a, tf]) => [name, a, mul(M, tf)]);
    for (const op of layer.ops) {
      if (!whole && op.op === "fillRect") { assert.equal(op.st.fillStyle, "#000", "only the backdrop uses fillRect"); continue; }
      this.ops.push({...op, path: op.path && move(op.path), st: {...op.st, tf: mul(M, op.st.tf), clip: op.st.clip.map(move)}});
    }
  }
}
for (const key of Object.keys(DEFAULTS)) Object.defineProperty(Ctx.prototype, key, {get() { return this.st[key]; }, set(v) { this.st[key] = v; }});

function canvasNode(extra = {}) {
  const node = {_w: 300, _h: 150, ...extra,
    get width() { return this._w; }, set width(v) { this._w = v; this.ctx.reset(); },
    get height() { return this._h; }, set height(v) { this._h = v; this.ctx.reset(); },
    getContext() { return this.ctx; }};
  node.ctx = new Ctx(node);
  return node;
}
const nodes = new Map();
globalThis.document = {
  fonts: {ready: Promise.resolve()},
  createElement: () => canvasNode(),
  getElementById(id) {
    if (!nodes.has(id)) nodes.set(id, canvasNode({clientWidth: 900, clientHeight: 500,
      addEventListener(type, handler) { this[type] = handler; }, setAttribute() {}, textContent: "", hidden: false}));
    return nodes.get(id);
  },
};
globalThis.devicePixelRatio = 2;   // letterboxed at a fractional scale and offset, as on a phone
globalThis.requestAnimationFrame = callback => callback();
globalThis.addEventListener = () => {};

const {hooks, replay} = await import("../../web/second-screen.js");
const {createState, receive} = await import("../../web/logical-state.js");
const screen = nodes.get("screen");

// --- Streams ---------------------------------------------------------------
const NAME = {0x10: "HELLO", 0x11: "PAGE", 0x12: "TITLE", 0x13: "KNOBS", 0x14: "TRANSPORT", 0x15: "STATUS", 0x16: "ENGINE",
  0x20: "MARKERS", 0x21: "PEAKS", 0x22: "CURSOR", 0x24: "VIEW", 0x30: "PHRASE", 0x31: "RACK", 0x32: "KIT", 0x33: "PADPEAKS", 0x34: "PADNAME"};
const sx = (cmd, ...p) => Uint8Array.of(0xF0, 0x7D, 0x46, 0x53, cmd, ...p, 0xF7);
const u14 = v => [v & 127, v >> 7];
const split = bytes => { const out = []; let at = -1; bytes.forEach((b, i) => { if (b === 0xF0) at = i; if (b === 0xF7 && at >= 0) { out.push(bytes.slice(at, i + 1)); at = -1; } }); return out; };
const transport = (bar, step) => sx(0x14, 1, bar, step, 0, ...u14(1200), 0);
const knobs = (label, v) => sx(0x13, label, v, ...u14(v * 10), 6, 64, ...u14(640));
const engine = o => { const e = {scan: 0, chorus: 0, tone: 64, cutoff: 64, resonance: 20, poly: 0, arp: 0, ratio: 2, depth: 60, feedback: 20, decay: 40, stops: 2, speed: 30, ...o};
  return sx(0x16, e.scan, e.chorus, e.tone, e.cutoff, e.resonance, e.poly, e.arp, 0, 0, 0, 0, e.ratio, e.depth, e.feedback, e.decay, e.stops, e.speed, ...(e.bass ?? [])); };
// The 303-class Bass fields (ENGINE bytes 17-23): env mod, decay, accent, drive, wave, slide, preset.
const acid = (o = {}) => { const b = {envmod: 80, decay: 52, accent: 96, drive: 24, wave: 0, slide: 64, preset: 0, ...o};
  return [b.envmod, b.decay, b.accent, b.drive, b.wave, b.slide, b.preset]; };
const peaks = seed => Array.from({length: 5}, (_, c) => sx(0x21, c * 20, ...Array.from({length: 20}, (_, i) => { const a = (seed * 7 + c * 20 + i) % 50; return [64 - a, 64 + a]; }).flat()));
const range = (n, f) => Array.from({length: n}, (_, i) => f(i));
const sampleTail = () => [
  ...range(24, i => sx(0x22, ...u14(600 + i * 640))), ...range(8, i => knobs(5, 40 + i * 8)),
  sx(0x20, ...u14(1000), ...u14(15000), ...u14(4000), ...u14(12000), 1, ...u14(900)),        // markers move
  sx(0x24, ...u14(4000), ...u14(12000)), ...peaks(3),                                          // zoom in
  ...range(8, i => sx(0x22, ...u14(4100 + i * 900))), sx(0x15, 12, 0, 0, 0, 0)];
const tail = {
  "firmware-drum": sampleTail, "scenario-sample-editor": sampleTail,
  "scenario-phrase": () => [...range(32, i => transport(1 + (i >> 4), i & 15)), ...range(4, i => knobs(3, 30 + i * 20))],
  "scenario-song": () => range(32, i => transport(1 + (i >> 4), i & 15)),
  "scenario-kit": () => [...range(16, i => sx(0x32, i & 1 ? 0 : 1 << (i >> 1) & 127, (i >> 1) === 7 && !(i & 1) ? 1 : 0, i >> 2, 0, 1, 2, 3, 4, 5, 6, 7)),
    ...range(4, i => knobs(1, 20 + i * 20))],
};
const synthetic = [sx(0x10, 1, 0), sx(0x11, 0, 1, 2, 1, 0), ...range(8, i => engine({scan: i * 16})), {resize: [1000, 480]},
  ...range(4, i => engine({scan: 100 + i * 9})), sx(0x11, 13, 1, 4, 2, 0), engine({arp: 1}), ...range(16, i => transport(1, i)),
  engine({arp: 1, cutoff: 90}),
  // Bass 303: preset, meters, envelope and voice panels; knob turns, playhead, then an older 17-byte ENGINE.
  engine({arp: 3, bass: acid()}), ...range(16, i => transport(2, i)), ...range(6, i => engine({arp: 3, bass: acid({envmod: i * 25, preset: 16})})),
  engine({arp: 3, poly: 1, bass: acid({wave: 64, slide: 127, accent: 127, drive: 127, decay: 127, preset: 4})}), ...range(4, i => transport(3, i)),
  engine({arp: 3, cutoff: 127, resonance: 127, bass: acid({preset: 16})}), engine({arp: 3}), sx(0x11, 13, 2, 4, 5, 0), engine({bass: acid()}),
  sx(0x11, 15, 1, 6, 3, 0), ...range(8, i => engine({decay: i * 16})), engine({ratio: 4, decay: 112}),
  sx(0x11, 16, 1, 7, 4, 0), ...range(8, i => engine({speed: i * 16})), engine({stops: 3, speed: 112}), sx(0x11, 16, 2, 7, 4, 0), engine({stops: 3})];

const dir = new URL("../../design/second-screen/", import.meta.url);
const streams = readdirSync(dir).filter(f => f.endsWith(".syx")).sort().map(f => {
  const name = f.slice(0, -4), recorded = split([...readFileSync(new URL(f, dir))]);
  return {name, song: name === "scenario-song", recorded: recorded.length, messages: [...recorded, ...(tail[name]?.() ?? [])]};
});
streams.push({name: "synth pages (synthetic)", song: false, recorded: 0, messages: synthetic});

// --- Replay ----------------------------------------------------------------
const round = (k, v) => typeof v === "number" ? Math.round(v * 1e6) / 1e6 : v;
let drawMs = 0;
hooks.timing = true; hooks.onTime = (what, ms) => { if (what === "draw") drawMs += ms; };
function run(stream, cache) {
  hooks.cache = cache;
  screen.clientWidth = 900; screen.clientHeight = 500;
  if (stream.song) nodes.get("song").click();
  const s = createState(), frames = [];
  for (const m of stream.messages) {
    if (m.resize) { [screen.clientWidth, screen.clientHeight] = m.resize; replay(s); continue; }
    let t = performance.now();
    assert.equal(receive(s, m), 1, `${stream.name}: ${NAME[m[4]]} is accepted`);
    const decode = performance.now() - t;
    calls = 0; lines = 0; drawMs = 0;
    replay(s);
    frames.push({type: NAME[m[4]], decode, ops: calls, lines, ms: drawMs, picture: JSON.stringify(screen.ctx.ops, round)});
  }
  if (stream.song) nodes.get("song").click();
  return frames;
}

const table = new Map();   // message type -> totals
let frames = 0, opsBefore = 0, opsAfter = 0;
for (const stream of streams) {
  const before = run(stream, false), after = run(stream, true);
  assert.equal(before.length, after.length);
  before.forEach((b, i) => {
    const a = after[i];
    assert.ok(b.picture.length > 50, `${stream.name} frame ${i}: something is drawn`);
    if (a.picture !== b.picture) {
      const x = JSON.parse(a.picture), y = JSON.parse(b.picture), at = y.findIndex((op, j) => JSON.stringify(op) !== JSON.stringify(x[j]));
      assert.fail(`${stream.name} frame ${i} (${b.type}${i < stream.recorded ? ", recorded" : ""}): cached drawing differs at op ${at} of ${y.length} (${x.length} cached)\n` +
        `direct ${JSON.stringify(y[at])}\ncached ${JSON.stringify(x[at])}`);
    }
    const row = table.get(b.type) ?? {n: 0, decode: 0, before: 0, after: 0, msBefore: 0, msAfter: 0};
    row.n++; row.decode += b.decode + a.decode; row.before += b.ops; row.after += a.ops; row.msBefore += b.ms; row.msAfter += a.ms;
    table.set(b.type, row);
    frames++; opsBefore += b.ops; opsAfter += a.ops;
  });
}

console.log("message     count  decode µs  draw ops before  after   draw ms before  after   (recording canvas)");
for (const [type, r] of [...table].sort((x, y) => y[1].n - x[1].n))
  console.log(`${type.padEnd(10)} ${String(r.n).padStart(6)} ${(r.decode / r.n / 2 * 1000).toFixed(1).padStart(10)} ${(r.before / r.n).toFixed(0).padStart(16)} ${(r.after / r.n).toFixed(0).padStart(6)}  ${(r.msBefore / r.n).toFixed(3).padStart(14)} ${(r.msAfter / r.n).toFixed(3).padStart(6)}`);
console.log(`all ${frames} frames identical; draw ops ${opsBefore} before, ${opsAfter} after (${(100 * (1 - opsAfter / opsBefore)).toFixed(0)} % fewer)`);

// The moving messages must get cheaper; nothing may get much dearer than one extra layer copy.
// A pad hit repaints the one or two pads whose highlight changed, so KIT gains less than the playhead.
for (const [type, share] of [["CURSOR", .5], ["TRANSPORT", .5], ["KNOBS", .5], ["STATUS", .5], ["KIT", .75]]) {
  const r = table.get(type);
  assert.ok(r.after < r.before * share, `${type}: under ${share * 100} % of the draw ops (${r.before / r.n} -> ${r.after / r.n})`);
}
for (const [type, r] of table) assert.ok(r.after <= r.before + 12 * r.n, `${type}: a cache miss costs only the copy`);
console.log("Second screen redraw: every recorded and motion frame draws the same with stable layers, and moving parts redraw alone.");

// Count contour segments on both the drawing context and reusable paths. Kit has
// one 32-point outline per waveform; all its other artwork uses rounded rects and text.
const padPeaks = (pad, phase) => sx(0x33, pad, ...range(16, j => [48 + (j + phase) % 13, 75 + (j * 3 + phase) % 17]).flat());
const kit = (held, selected, colour = 0) => sx(0x32, held & 127, held >> 7, selected, colour, 1, 2, 3, 4, 5, 6, 7);
const kitPage = rev => sx(0x11, 11, 2, 1, rev, 0);
const pads = {name: "Kit waveform reuse", messages: [
  sx(0x10, 1, 0), kitPage(1), padPeaks(0, 4), padPeaks(7, 9),
  kit(129, 7), kit(1, 7), kit(0, 0), kit(1, 0, 4), sx(0x34, 0, 75, 73, 67, 75),
  padPeaks(0, 4), kit(0, 7), padPeaks(0, 11), kitPage(2), padPeaks(7, 2),
]};
const directPads = run(pads, false), cachedPads = run(pads, true);
for (const [i, frame] of cachedPads.entries()) assert.equal(frame.picture, directPads[i].picture, `Kit frame ${i} matches direct drawing`);
assert.deepEqual(cachedPads.map(frame => frame.lines), [0, 0, 31, 31, 0, 0, 0, 0, 0, 0, 0, 31, 0, 31],
  "only new pad peaks build a contour, including after a revision clears the thumbnails");
assert.equal(directPads[4].lines, 62, "both held pads have waveforms");
console.log("Kit waveforms: zero contour segments rebuilt on hits, selection, colour, name or duplicate peaks.");

// The native Rhythm engine sounds on track 8 but its Buddy rack row can move.
const rack = [1,2,1, 2,2,1, 0,0,0, 8,4,2, 0,0,0, 0,0,0, 0,0,0, 7,1,1];
const firstRack = sx(0x31, ...rack);
rack.splice(9, 3, 0,0,0);
rack.splice(21, 3, 8,4,3);
const songRacks = {name: "Formant rack", song: true, messages: [sx(0x10,1,0), firstRack, sx(0x31, ...rack)]};
for (const cached of [false, true]) {
  const labels = run(songRacks, cached).slice(1).map(frame => JSON.parse(frame.picture)
    .filter(op => op.op === "fillText" && op.a[1] === 84).map(op => op.a[0]));
  assert.deepEqual(labels, [
    ["Drum kit", "WTS", "Empty", "Formant", "Empty", "Empty", "Empty", "Organ"],
    ["Drum kit", "WTS", "Empty", "Empty", "Empty", "Empty", "Empty", "Formant"]
  ]);
}

// Page and zoom (VIEW) changes must invalidate cached waveform art even without new PEAKS,
// and subsequent cursor moves must reuse the newly cached zoomed waveform.
const pageZoomStream = {name: "Page & zoom invalidation", messages: [
  sx(0x10, 1, 0), sx(0x11, 8, 1, 1, 1, 0), ...peaks(1), sx(0x22, ...u14(2000)),
  sx(0x22, ...u14(5000)),                                  // -6: cursor hit on full view
  sx(0x24, ...u14(3000), ...u14(10000)),                   // -5: zoom VIEW alone -> must invalidate & repaint
  sx(0x22, ...u14(6000)),                                  // -4: cursor hit on zoomed view
  sx(0x11, 8, 2, 1, 2, 0),                                 // -3: PAGE track change -> must invalidate & repaint
  sx(0x11, 11, 2, 1, 3, 0),                                // -2: PAGE switch to KIT
  sx(0x11, 8, 1, 1, 4, 0),                                 // -1: PAGE switch back to DRUM track 1
]};
const directPZ = run(pageZoomStream, false), cachedPZ = run(pageZoomStream, true), nPZ = directPZ.length;
for (const [i, frame] of cachedPZ.entries()) assert.equal(frame.picture, directPZ[i].picture, `Page/zoom frame ${i} matches direct`);
assert.ok(cachedPZ[nPZ - 6].ops < directPZ[nPZ - 6].ops * 0.5, "cursor move reuses cached waveform");
assert.ok(cachedPZ[nPZ - 5].ops >= directPZ[nPZ - 5].ops, "VIEW zoom invalidates and repaints waveform");
assert.ok(cachedPZ[nPZ - 4].ops < directPZ[nPZ - 4].ops * 0.5, "cursor move after zoom reuses zoomed cache");
assert.ok(cachedPZ[nPZ - 3].ops >= directPZ[nPZ - 3].ops, "PAGE track change invalidates and repaints");
console.log("Page & zoom invalidation: VIEW and PAGE changes invalidate cached art and match direct drawing.");
