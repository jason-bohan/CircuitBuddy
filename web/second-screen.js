// SPDX-License-Identifier: MPL-2.0
// The second screen in a browser: the FM-1's logical messages (docs/SECOND_SCREEN.md) drawn at the
// screen's own resolution. Same views and palette as design/second-screen/ and the planned iPhone app.
import {createState, receive, LOGICAL_REQUEST, CURSOR_NONE, MSG, buddyCategory} from "./logical-state.js";
import {shapes} from "./vendor/loom-shapes.js";

const W = 844, H = 390, MAX = 16383;
const HELLO_MS = 8000, SILENT_MS = 7000;
// v1 pages 0..18 and tracks 0 (local)..8, as in firmware/app.c.
const LAST_V1_PAGE = 18, TRACKS = 8;
const C = {ink: "#000", panel: "#0a1117", rule: "#27363d", grid: "#162128", white: "#f0f4f6", gray: "#808c94", dim: "#465862",
  sky: "#87d5fb", mint: "#86e3c1", trim: "#86c8f9", loop: "#c4a1f4", wave: "#86dcd3", rec: "#ff5c5c", amber: "#f0c878"};
const KIT = ["#20c8a0", "#e04868", "#4070e8", "#a45ce0", "#68d884", "#e06cb6", "#3cb6e8", "#b4a0dc"];
const PAGES = {DRUM: 8, ROLL: 10, KIT: 11, BASS: 13, SYNTH: 0, CHORD: 14, FM: 15, ORGAN: 16, BUDDY: 18};
const KNOB = {1: "Loop in", 2: "Loop out", 3: "Cutoff", 4: "Resonance", 5: "Start", 6: "Length", 7: "In", 8: "Out", 9: "Scan"};
const MS = new Set([1, 2, 7, 8]);
const ENGINE = {1: ["Drum kit", C.mint], 2: ["WTS", C.sky], 3: ["Resample", C.rec], 4: ["Bass", C.sky], 5: ["Chord", C.sky], 6: ["FM", C.amber], 7: ["Organ", C.sky], 8: ["Formant", C.mint]};

const canvas = document.getElementById("screen");
let g = canvas.getContext("2d");
const $ = id => document.getElementById(id);
let live = createState(), state = live, songView = false, mixerView = false, follow = true;
let loadStats = null, midiLink = null, connecting = false;

function paintLoadStats(connected = true) {
  const output = $("loadStats"), reset = $("loadReset");
  output.hidden = reset.hidden = !connected;
  reset.disabled = !loadStats;
  if (!loadStats) { output.textContent = connected ? "Waiting for FM-1 load" : ""; return; }
  const {current, peak, last, baseline} = loadStats;
  const dropouts = last === MAX ? "Dropout counter at limit" : `Dropouts +${last - baseline}`;
  const read = live.wave_read;
  const timing = read?.phase === 1 ? " · Rhythm WAV read in progress" : read?.phase === 3 ? " · Rhythm WAV read incomplete" : read?.phase === 2
    ? ` · Rhythm WAV ${read.ms === 0xfffffff ? "≥" : ""}${read.ms} ms · FM-1 render misses ${read.misses === MAX ? "≥" : "+"}${read.misses}` : "";
  output.textContent = `FM-1 load ${current}% · Max reported ${peak === null ? "—" : peak+"%"} · ${dropouts}${timing}`;
}

function sampleLoad(current, count) {
  if (!loadStats || count < loadStats.last) {
    // The firmware counter starts over on reboot. Never subtract across boots.
    loadStats = {current, peak: current, baseline: count, last: count};
  } else {
    loadStats.current = current;
    loadStats.peak = Math.max(loadStats.peak ?? current, current);
    loadStats.last = count;
  }
  paintLoadStats();
}

function isDisplayFrame(data) {
  // Web MIDI delivers one complete message. Ignore unrelated ports' MIDI traffic.
  return data?.length >= 6 && data[0] === 240 && data[1] === 125 &&
    data[2] === 70 && data[3] === 83 && data.at(-1) === 247;
}

// Switchable hooks (tests/second-screen-redraw.mjs, or ?timing in the address for console times):
// cache turns the stable layers below on or off; onTime(what, ms) receives receipt, decode, draw and firstDraw times.
export const hooks = {cache: true, timing: /[?&]timing\b/.test(globalThis.location?.search ?? ""),
  onTime: (what, ms) => console.debug(`second screen ${what}: ${ms.toFixed(2)} ms`)};
let pendingDrawSince = null;
function timeNextVisibleDraw(now) {
  if (hooks.timing && !mixerView && canvas.clientWidth && canvas.clientHeight &&
      state.logical && !(state === live && midiLink && !midiLink.ready) &&
      pendingDrawSince === null) pendingDrawSince = now;
}
function timed(what, run) {
  if (!hooks.timing) return run();
  const t = performance.now(), result = run();
  hooks.onTime(what, performance.now() - t);
  return result;
}

// Stable layers: what doesn't move (waveform, kit pads, keyboard, drawbars) is painted once into an
// offscreen canvas and copied back while its key holds, so a playhead, highlight or knob repaints alone.
// The key holds everything the layer reads plus the canvas size and transform, so page, track, zoom,
// engine and resize changes repaint it. Without a canvas factory (plain node tests) everything draws direct.
const layers = new Map(), CARRY = ["fillStyle", "strokeStyle", "lineWidth", "lineCap", "lineJoin", "font", "textAlign", "textBaseline"];
let view = [1, 0, 0, 1, 0, 0], frame = "";
function stable(name, key, paint, box) {
  let L = layers.get(name);
  if (hooks.cache && !L) {
    const c = document.createElement?.("canvas") ?? (globalThis.OffscreenCanvas ? new OffscreenCanvas(1, 1) : null);
    if (c) layers.set(name, L = {c, g: c.getContext("2d"), key: null});
  }
  if (!hooks.cache || !L) return paint();
  // A full layer replaces the whole canvas; a boxed one (one pad) is widened to whole device pixels
  // over its black background, so either copy back equals drawing in place.
  const [a, , , , e, f] = view;
  let x = 0, y = 0, w = canvas.width, h = canvas.height;
  if (box) { x = Math.floor(e + box[0] * a); y = Math.floor(f + box[1] * a); w = Math.ceil(e + (box[0] + box[2]) * a) - x; h = Math.ceil(f + (box[1] + box[3]) * a) - y; }
  if (!w || !h) return paint();   // a hidden canvas has nothing to copy
  key = JSON.stringify([frame, key]);
  if (L.key !== key) {
    L.key = key; L.c.width = w; L.c.height = h;
    const main = g; g = L.g;
    if (box) { g.fillStyle = C.ink; g.fillRect(0, 0, w, h); }
    g.setTransform(a, 0, 0, a, e - x, f - y);
    if (!box) rect(0, 0, W, H, C.ink);
    paint(); g = main;
  }
  g.setTransform(1, 0, 0, 1, 0, 0);
  if (!box) g.globalCompositeOperation = "copy";
  g.drawImage(L.c, x, y);
  g.globalCompositeOperation = "source-over";
  g.setTransform(...view);
  for (const p of CARRY) g[p] = L.g[p];
}

function mix(a, b, t) {
  const p = h => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16));
  const x = p(a), y = p(b);
  return `rgb(${x.map((v, i) => Math.round(v + (y[i] - v) * t)).join(",")})`;
}
const font = (pt, weight = 600) => `${weight} ${pt}px "Barlow SC", system-ui, sans-serif`;
function rect(x, y, w, h, c, r = 0) { g.fillStyle = c; g.beginPath(); g.roundRect(x, y, Math.max(0, w), Math.max(0, h), r); g.fill(); }
function text(x, y, s, pt, c, align = "left", weight = 600) { g.font = font(pt, weight); g.fillStyle = c; g.textAlign = align; g.textBaseline = "top"; g.fillText(s, x, y); }

function header(section, page, colour, right) {
  rect(0, 0, W, 40, mix("#000000", colour, .2)); rect(0, 39, W, 1, mix("#000000", colour, .55));
  text(56, 12, section, 15, colour);
  g.font = font(15); const w = g.measureText(section).width;
  text(56 + w + 10, 12, "·  " + page, 15, C.white);
  let x = W - 56;
  for (const [label, c] of [...right].reverse()) { if (!label) continue; text(x, 12, label, 15, c, "right"); g.font = font(15); x -= g.measureText(label).width + 20; }
}
function knob(x, y, v, c) {
  g.lineWidth = 3; g.lineCap = "round";
  g.strokeStyle = C.rule; g.beginPath(); g.arc(x, y, 11, 0, Math.PI * 2); g.stroke();
  const a1 = (135 + 270 * v / 127) * Math.PI / 180;
  g.strokeStyle = c; g.beginPath(); g.arc(x, y, 11, 135 * Math.PI / 180, a1); g.stroke();
  rect(x + 5.5 * Math.cos(a1) - 2, y + 5.5 * Math.sin(a1) - 2, 4, 4, C.white, 2);
}
function strip(colour, hint, showKnobs = true) {
  rect(0, 318, W, 1, C.rule);
  if (showKnobs) [state.k1, state.k2].forEach(([label, pos, num], i) => {
    if (!label) return;
    const x = 56 + i * 220;
    knob(x + 12, 352, pos, colour);
    text(x + 34, 330, `K${i + 1}  ${KNOB[label] ?? ""}`, 13, colour);
    text(x + 34, 342, num + (MS.has(label) ? " ms" : ""), 26, C.white);
  });
  text(W - 56, 344, hint, 15, C.gray, "right");
  const load = state.has_status ? `FM-1 ${state.cpu_pct} %` + (state.xruns ? ` · ${state.xruns} dropouts` : "") : "";
  if (load) text(W - 56, 326, load, 12, state.xruns ? C.amber : C.dim, "right");
}

// The strip for pages whose values come from ENGINE rather than KNOBS.
function synthStrip(colour, k1, k2, hint) {
  const saved = [state.k1, state.k2];
  state.k1 = k1; state.k2 = k2; strip(colour, hint); [state.k1, state.k2] = saved;
}

// WTS: the eight wavetable frames as a stack; the frame being played is lit and thick, the rail is Scan.
function drawWTS() {
  const e = state.synth;
  const x0 = 56, y0 = 56, w = W - 112, h = 230;
  const frames = shapes.length, pos = e.scan * (frames - 1) / 127;
  const trace = (f, colour, width) => {
    const left = Math.floor(f), right = Math.min(left + 1, frames - 1), m = f - left, depth = f * 14;
    g.beginPath();
    for (let j = 0; j < 128; j++) {
      const v = shapes[left][j] * (1 - m) + shapes[right][j] * m;
      const x = x0 + 40 + depth * 1.6 + j / 127 * (w - 220), y = y0 + h - 70 - depth - j / 127 * 26 - v * .34;
      j ? g.lineTo(x, y) : g.moveTo(x, y);
    }
    g.strokeStyle = colour; g.lineWidth = width; g.lineJoin = "round"; g.stroke();
  };
  stable("wts", [state.track, e.chorus], () => {
    header("ENGINE", "WTS", C.sky, [[state.track ? `TRACK ${state.track}` : "", C.white], ["CHORUS " + ["OFF", "I", "II", "I+II"][e.chorus], C.gray]]);
    rect(x0, y0, w, h, C.panel, 8);
    for (let f = frames - 1; f >= 0; f--) trace(f, mix(C.panel, C.sky, .18 + .05 * (frames - 1 - f)), 1.2);
  });
  trace(pos, C.sky, 3.5);
  const rx = x0 + 40, rw = w - 80, ry = y0 + h - 22;
  rect(rx, ry, rw, 3, C.rule, 2); rect(rx, ry, rw * e.scan / 127, 3, C.sky, 2);
  rect(rx + rw * e.scan / 127 - 3, ry - 8, 6, 18, C.white, 2);
  text(x0 + w - 16, y0 + 14, `FRAME ${(pos + 1).toFixed(1)} / ${frames}`, 13, C.gray, "right");
  synthStrip(C.sky, [0, 0, 0], [9, e.scan, e.scan], "Hold a key and turn K2");
}

// Bass (docs/BASS_ENGINE.md): preset name, Accent and Drive meters, the four-pole filter with the
// envelope's and the accent's reach, the filter envelope, the saw/square morph and slide, Mono/Poly
// and the arp lane. Same geometry as bass() in ios/CircuitBuddyDisplay/LogicalScene.c. The filter is
// the four-pole ladder's response (1+k)/((1+s)^4 + k), its passband held at 0 dB as the engine's
// 150 Hz feedback highpass keeps the low end.
const BASS_PRESETS = ["Classic Acid", "Squelch", "Deep Sub", "Rubber", "Screamer", "Square Pluck", "Dark Roll", "Bubble",
  "Plastic", "Hollow", "Tight", "Long Sweep", "Grit", "Velvet", "Chirp", "Mellow", "Custom"];
export function bassDb(f, fc, k) {
  const w = f / fc, a = 1 - w * w, re = a * a - 4 * w * w + k, im = 4 * w * a;
  return 20 * Math.log10(1 + k) - 10 * Math.log10(re * re + im * im);
}
const bassX = (f, x, w) => x + 10 + (w - 20) * Math.min(1, Math.max(0, Math.log2(f / 20) / 9.6));
function bassResponse(x, w, fc, k, width, colour, fill) {
  const pts = [];
  for (let i = 0; i < 160; i++) {
    const f = 20 * 2 ** (9.6 * i / 159), db = Math.min(18, Math.max(-54, bassDb(f, fc, k)));
    pts.push([x + 10 + (w - 20) * i / 159, 128 + (18 - db) * 88 / 72]);
  }
  const path = () => { g.beginPath(); pts.forEach(([px, py], i) => i ? g.lineTo(px, py) : g.moveTo(px, py)); };
  if (fill) { path(); g.lineTo(x + w - 10, 216); g.lineTo(x + 10, 216); g.closePath(); g.fillStyle = mix(C.panel, C.sky, .14); g.fill(); }
  path(); g.strokeStyle = colour; g.lineWidth = width; g.lineJoin = "round"; g.stroke();
}
function polyline(pts, colour, width) {
  g.beginPath(); pts.forEach(([px, py], i) => i ? g.lineTo(px, py) : g.moveTo(px, py));
  g.strokeStyle = colour; g.lineWidth = width; g.lineJoin = "round"; g.stroke();
}
function drawBass() {
  const e = state.synth, b = e.bass, arp = ["OFF", "UP", "DOWN", "UP/DOWN"][e.arp];
  const envmod = b ? b.envmod : 0, accent = b ? b.accent : 0;
  stable("bass", [state.page, state.engine, state.track, e.arp, e.poly, e.cutoff, e.resonance, b ?? null], () => {
    header("ENGINE", "BASS", C.sky, [[state.track ? `TRACK ${state.track}` : "", C.white], [`ARP ${arp}`, e.arp ? C.sky : C.gray]]);
    text(56, 46, b ? BASS_PRESETS[Math.min(b.preset, 16)] : "Bass", 30, C.white, "left", 700);
    ["MONO", "POLY 4"].forEach((label, i) => {
      const on = i === e.poly, x = W - 56 - (2 - i) * 92;
      rect(x, 52, 84, 26, on ? C.sky : mix("#000000", C.sky, .15), 6);
      text(x + 42, 57, label, 14, on ? C.ink : C.gray, "center", 700);
    });
    if (b) [["ACCENT", b.accent, C.amber], ["DRIVE", b.drive, C.mint]].forEach(([label, v, colour], i) => {
      const x = 340 + i * 130;
      text(x, 50, label, 12, colour); text(x + 110, 50, String(v), 12, C.white, "right");
      rect(x, 70, 110, 5, C.rule, 2); rect(x, 70, 110 * v / 127, 5, colour, 2);
    });
    // Filter: the response at rest, the envelope's peak (dim) and the reach of env mod and accent.
    const fw = b ? 330 : 732;
    rect(56, 96, fw, 132, C.panel, 8);
    text(66, 104, "FILTER  ·  24 dB/OCT", 12, C.gray);
    for (let o = 1; o < 10; o++) rect(bassX(20 * 2 ** o, 56, fw), 124, 1, 92, C.grid);
    const fc = 60 * (4000 / 60) ** (e.cutoff / 127), k = 3.88 * e.resonance / 127;
    const fe = fc * 2 ** (4.25 * envmod / 127), fa = fe * 2 ** (3 * accent / 127);
    bassResponse(56, fw, fc, k, 2.5, C.sky, true);
    if (envmod) bassResponse(56, fw, fe, k, 1.2, mix(C.panel, C.sky, .45), false);
    const knee = bassX(fc, 56, fw), xe = bassX(fe, 56, fw), xa = bassX(fa, 56, fw);
    rect(knee, 119, xe - knee, 3, C.sky, 1); rect(xe, 119, xa - xe, 3, C.amber, 1);
    rect(knee - 1, 216, 3, 8, C.mint, 1);
    if (b) {
      // Filter envelope over 1.5 s, in octaves of cutoff: a normal note, and an accented one (200 ms).
      const ex = 398, ew = 200, tau = .2 * 2 ** (3.32 * b.decay / 127), peak = 4.25 * envmod / 127, boost = 3 * accent / 127;
      rect(ex, 96, ew, 132, C.panel, 8);
      text(ex + 10, 104, `DECAY  ${Math.round(tau * 1000)} ms`, 12, C.gray);
      rect(ex + 10, 218, ew - 20, 1, C.rule);
      const curve = (height, t0) => range60(i => [ex + 10 + (ew - 20) * i / 59, 218 - height * Math.exp(-1.5 * i / 59 / t0) * 90 / 7.25]);
      if (accent) polyline(curve(peak + boost, .2), C.amber, 1.5);
      polyline(curve(peak, tau), C.sky, 2.5);
      // Voice: two cycles of the saw-to-square morph, then the slide's glide over 200 ms.
      const vx = 610, vw = 178, m = b.wave / 127, slide = 6 * 2 ** (5 * b.slide / 127);
      rect(vx, 96, vw, 132, C.panel, 8);
      text(vx + 10, 104, b.wave === 0 ? "WAVE  SAW" : b.wave === 127 ? "WAVE  SQUARE" : `WAVE  ${Math.round(b.wave * 100 / 127)}% SQUARE`, 12, C.gray);
      polyline(Array.from({length: 128}, (_, i) => {
        const ph = i === 127 ? 1 : (2 * i / 127) % 1, saw = 1 - 2 * ph, sq = ph < .5 ? 1 : -1;
        return [vx + 10 + (vw - 20) * i / 127, 150 - 20 * (saw + m * (sq - saw))];
      }), C.sky, 2);
      text(vx + 10, 180, `SLIDE  ${Math.round(slide)} ms`, 12, C.gray);
      polyline(Array.from({length: 40}, (_, i) => [vx + 90 + 78 * i / 39, 216 - 22 * (1 - Math.exp(-200 * i / 39 / slide))]), C.mint, 1.5);
    }
    text(56, 250, "ARP", 13, e.arp ? C.sky : C.dim);
  });
  // Arp lane: sixteen steps of the chosen direction over four held notes; the playing step is white.
  const pattern = [[], [0, 1, 2, 3], [3, 2, 1, 0], [0, 1, 2, 3, 2, 1]][e.arp];
  for (let i = 0; i < 16; i++) {
    const n = pattern.length ? pattern[i % pattern.length] : 0;
    rect(100 + 43 * i, 278 - n * 6, 37, 4, e.arp ? (i === state.step && state.playing ? C.white : mix(C.panel, C.sky, .7)) : C.rule, 2);
  }
  synthStrip(C.sky, [3, e.cutoff, e.cutoff], [4, e.resonance, e.resonance], e.poly ? "Hold a chord: four voices" : "SEL for Poly");
}
const range60 = f => Array.from({length: 60}, (_, i) => f(i));

// Chord: the same chord rules as firmware/chord.h, drawn on a wide keyboard.
const CHORD_QUALITY = ["Maj", "Min", "7", "Maj7", "Min7", "Sus2", "Sus4", "Dim", "Aug", "Add9"];
const CHORD_VOICING = ["Close", "Open", "Drop 2", "Wide"];
const CHORD_STRUM = ["Off", "Fast up", "Slow up", "Slow down"];
const CHORD_IV = [[0,4,7],[0,3,7],[0,4,7,10],[0,4,7,11],[0,3,7,10],[0,2,7],[0,5,7],[0,3,6],[0,4,8],[0,4,7,14]];
const NOTE = ["C","C#","D","D#","E","F","F#","G","G#","A","A#","B"];
export function chordNotes(root, quality, voicing) {
  const n = CHORD_IV[quality].map(i => root + i);
  if (voicing === 1 && n.length > 2) n[1] += 12;
  if (voicing === 2 && n.length >= 3) n[n.length - 2] -= 12;
  if (voicing === 3) { n[0] -= 12; if (n.length > 2) n[n.length - 1] += 12; }
  return n.map(p => { while (p < 29) p += 12; while (p > 103) p -= 12; return p; });
}
function drawChord() {
  const c = state.synth.chord, root = c.root || 60, notes = chordNotes(root, c.quality, c.voicing);
  header("ENGINE", "CHORD", C.sky, [[state.track ? `TRACK ${state.track}` : "LOCAL", C.white], [`STRUM ${CHORD_STRUM[c.strum].toUpperCase()}`, c.strum ? C.sky : C.gray]]);
  text(56, 50, `${NOTE[root % 12]} ${CHORD_QUALITY[c.quality]}`, 40, c.root ? C.white : C.gray, "left", 700);
  text(W - 56, 64, c.root ? CHORD_VOICING[c.voicing] : "Hold a key", 18, C.gray, "right");
  // Three octaves from the C below the lowest note.
  const low = Math.min(...notes), base = low - low % 12, x0 = 56, y0 = 110, ww = (W - 112) / 21, wh = 150, bh = 92;
  const whites = [0, 2, 4, 5, 7, 9, 11], blacks = [[1, 0], [3, 1], [6, 3], [8, 4], [10, 5]];
  for (let o = 0; o < 3; o++) whites.forEach((pc, i) => {
    const p = base + o * 12 + pc, lit = notes.includes(p), x = x0 + (o * 7 + i) * ww;
    rect(x, y0, ww - 2, wh, lit ? C.sky : "#c8ced4", 3);
    if (lit && p === root) rect(x + ww / 2 - 6, y0 + wh - 22, 12, 12, C.ink, 6);
  });
  for (let o = 0; o < 3; o++) blacks.forEach(([pc, after]) => {
    const p = base + o * 12 + pc, lit = notes.includes(p), x = x0 + (o * 7 + after + 1) * ww - ww * .32;
    rect(x, y0, ww * .62, bh, lit ? C.sky : "#1e242a", 3);
    if (lit && p === root) rect(x + ww * .31 - 5, y0 + bh - 18, 10, 10, C.ink, 5);
  });
  rect(0, 318, W, 1, C.rule);
  [["K1  Quality", CHORD_QUALITY[c.quality], c.quality * 127 / 9], ["K2  Voicing", CHORD_VOICING[c.voicing], c.voicing * 127 / 3]].forEach(([label, value, pos], i) => {
    const x = 56 + i * 220;
    knob(x + 12, 352, pos, C.sky);
    text(x + 34, 330, label, 13, C.sky);
    text(x + 34, 342, value, 26, C.white);
  });
  text(W - 56, 344, "SEL cycles the strum", 15, C.gray, "right");
  if (state.has_status) text(W - 56, 326, `FM-1 ${state.cpu_pct} %` + (state.xruns ? ` · ${state.xruns} dropouts` : ""), 12, state.xruns ? C.amber : C.dim, "right");
}

function timeGridStep(spanMs) {
  for (let mag = 1; ; mag *= 10) {
    for (const m of mag >= 10 ? [1, 2, 2.5, 5] : [1, 2, 5]) {
      const step = m * mag;
      if (spanMs / step <= 10) return step;
    }
  }
}

function drawSample() {
  let {trim, loop, active_pair} = state;
  if (!trim[1]) { trim = [0, MAX]; loop = [0, MAX]; active_pair = 0; }
  const isLoop = active_pair === 1;
  const [from,to] = state.view;
  const x0 = 56, y0 = 72, w = W - 112, h = 196, mid = y0 + h / 2;
  const X = m => x0 + Math.max(0,Math.min(1,(m-from)/(to-from))) * w;
  stable("sample", [state.track, state.duration_ms, state.title, state.view, state.peaks, trim, loop, active_pair], () => {
  header("SAMPLE", isLoop ? "LOOP" : "TRIM", C.mint,
    [[`PAD ${state.track}`, C.white], [state.duration_ms ? `${state.duration_ms} ms` : "", C.gray], [state.title, C.white]]);
  rect(x0, y0, w, h, C.panel, 8);
  if (isLoop) {
    const lx0 = X(loop[0]), lx1 = X(loop[1]);
    if (lx1 > lx0) rect(lx0, y0 + 10, lx1 - lx0, h - 20, "#201b34");
  }
  if (state.duration_ms > 0) {
    const tFrom = from / MAX * state.duration_ms, tTo = to / MAX * state.duration_ms, span = tTo - tFrom;
    const step = timeGridStep(span);
    for (let t = Math.ceil(tFrom / step) * step; t < tTo; t += step) {
      if (t <= tFrom) continue;
      const gx = x0 + (t - tFrom) / span * w;
      if (gx <= x0 + 4 || gx >= x0 + w - 4) continue;
      rect(gx, y0 + 10, 1, h - 20, C.grid);
      const label = String(t);
      g.font = font(10);
      if (gx + g.measureText(label).width + 8 < x0 + w) text(gx + 4, y0 + h - 20, label, 10, C.dim);
    }
  }
  state.peaks.forEach(([lo, hi], i) => {
    const mark = from + i * (to-from) / 100;
    const inside = mark >= trim[0] && mark <= trim[1];
    rect(x0 + i / 100 * w, mid - (hi - 64) / 63 * (h / 2 - 16), w / 100 + .6, (hi - lo) / 63 * (h / 2 - 16) + 1, inside ? C.wave : C.dim);
  });
  const tc = isLoop ? mix(C.panel, C.trim, .5) : C.trim, lc = isLoop ? C.loop : mix(C.panel, C.loop, .5);
  for (const [m, s] of [[trim[0], 1], [trim[1], -1]]) {
    if (m < from || m > to) continue;
    const x = X(m);
    rect(x - (s < 0 ? 1 : 0), y0 + 6, 2, h - 40, tc);
    rect(s > 0 ? x : x - 12, y0 + 6, 13, 4, tc);
  }
  for (const [m, s] of [[loop[0], 1], [loop[1], -1]]) {
    if (m < from || m > to) continue;
    const x = X(m);
    rect(x - (s < 0 ? 2 : 0), y0 + 70, 3, h - 82, lc);
    g.fillStyle = lc; g.beginPath(); g.moveTo(x, y0 + h - 30); g.lineTo(x + 12 * s, y0 + h - 18); g.lineTo(x, y0 + h - 18); g.fill();
  }
  {
    const lx0 = X(loop[0]), lx1 = X(loop[1]);
    if (lx1 > lx0) rect(lx0, y0 + h - 18, lx1 - lx0, 2, lc);
  }
  const active = isLoop ? loop : trim, ac = isLoop ? C.loop : C.trim;
  const pillBg = isLoop ? "#28203e" : mix(C.panel, C.trim, .18), baseY = isLoop ? y0 + 74 : y0 + 34;
  const items = [];
  for (let i = 0; i < 2; i++) {
    const m = active[i], s = i === 0 ? 1 : -1;
    const offLeft = m < from, offRight = m > to, offscreen = offLeft || offRight;
    const label = state.duration_ms > 0 ? `${Math.round(m / MAX * state.duration_ms)} ms` : "";
    if (!offscreen && !label) continue;
    g.font = font(13);
    const tw = label ? g.measureText(label).width : 0;
    const pillW = label ? tw + 10 + (offscreen ? 10 : 0) : 16;
    const x = X(m);
    let px;
    if (offLeft) px = x0 + 6;
    else if (offRight) px = x0 + w - 6 - pillW;
    else {
      px = s > 0 ? x + 3 : x - 3 - pillW;
      if (px < x0 + 4) px = x + 3;
      else if (px + pillW > x0 + w - 4) px = x - 3 - pillW;
      px = Math.max(x0 + 4, Math.min(x0 + w - 4 - pillW, px));
    }
    items.push({x, px, py: baseY, pillW, label, offLeft, offRight, offscreen});
  }
  if (items.length === 2) {
    const [a, b] = items;
    const overlaps = (p, q) => p.px + p.pillW + 4 > q.px && q.px + q.pillW + 4 > p.px;
    if (overlaps(a, b) && !a.offscreen && !b.offscreen) {
      const altA = a.x - 3 - a.pillW, altB = b.x + 3;
      if (altA >= x0 + 4 && altB + b.pillW <= x0 + w - 4 && altA + a.pillW + 4 <= altB) {
        a.px = altA; b.px = altB;
      }
    }
    if (overlaps(a, b)) b.py = baseY + 24;
  }
  for (const {px, py, pillW, label, offLeft, offRight} of items) {
    rect(px, py, pillW, 20, pillBg, 4);
    if (offLeft) {
      g.fillStyle = ac; g.beginPath(); g.moveTo(px + 4, py + 10); g.lineTo(px + 10, py + 6); g.lineTo(px + 10, py + 14); g.fill();
      if (label) text(px + 15, py + 3, label, 13, C.white);
    } else if (offRight) {
      if (label) text(px + 5, py + 3, label, 13, C.white);
      g.fillStyle = ac; g.beginPath(); g.moveTo(px + pillW - 4, py + 10); g.lineTo(px + pillW - 10, py + 6); g.lineTo(px + pillW - 10, py + 14); g.fill();
    } else {
      text(px + 5, py + 3, label, 13, C.white);
    }
  }
  });
  if (state.cursor !== CURSOR_NONE && state.cursor >= from && state.cursor <= to) rect(X(state.cursor), y0 + 8, 2, h - 16, C.white);
  if (from || to !== MAX) {
    text(x0+8,y0+8,"ZOOM",12,C.gray);
    rect(x0,y0+h-4,w,2,C.rule);
    rect(x0+w*from/MAX,y0+h-4,Math.max(2,w*(to-from)/MAX),2,C.white);
  }
  if (state.fine) { rect(W - 120, y0 + 10, 52, 20, C.white, 4); text(W - 94, y0 + 13, "FINE", 12, C.ink, "center", 700); }
  strip(isLoop ? C.loop : C.trim, isLoop ? "Hold a key: plays In, then loops" : "Hold a key: plays In to Out");
}

function drawPhrase() {
  const rec = ["", "REC  OVERDUB", "REC  REPLACE"][Math.min(state.record_mode, 2)];
  const bars = Math.max(1, state.phrase_bars || 8);
  const bar = state.bar ? (state.bar - 1) % bars : 0;
  const first = Math.floor(bar / 8) * 8, end = Math.min(first + 8, bars);
  const x0 = 96, y0 = 56, w = W - 152, h = 230, bw = w / Math.min(8, bars);
  stable("phrase", [state.phrase_track, state.track, state.title, state.record_mode, state.bar_origin, bar, bars, state.bpm_x10, state.notes], () => {
  header(`TRACK ${state.phrase_track || state.track}`, state.title || "PHRASE", C.sky,
    [[rec, C.rec], [`BAR ${state.bar_origin+bar+1} / ${state.bar_origin+bars}`, C.white], [state.bpm_x10 ? `${state.bpm_x10 / 10} BPM` : "", C.gray]]);
  const pitches = state.notes.map(n => n[2]);
  const low = Math.min(...pitches, 60) - 2, high = Math.max(...pitches, 64) + 2;
  const rows = high - low + 1, rh = h / rows;
  for (let r = 0; r < rows; r++) {
    const pitch = high - r, black = [1, 3, 6, 8, 10].includes(pitch % 12);
    rect(x0, y0 + r * rh, w, rh, black ? "#0e161d" : C.panel);
    rect(56, y0 + r * rh + .5, 36, rh - 1, black ? "#1e242a" : "#c8ced4");
    if (pitch % 12 === 0 && rh >= 10) text(59, y0 + r * rh, `C${pitch / 12 - 1}`, 10, C.ink);
  }
  for (let b = first; b < end; b++) {
    const x = x0 + (b - first) * bw;
    rect(x, y0, 1.5, h, C.rule);
    text(x + 5, y0 - 15, String(state.bar_origin + b + 1), 11, b === bar ? C.white : C.gray);
    for (let beat = 1; beat < 4; beat++) rect(x + beat * bw / 4, y0, 1, h, C.grid);
  }
  rect(x0 + (end - first) * bw, y0, 1.5, h, C.rule);
  for (const [start, len, pitch, , flags] of state.notes) {
    const from = Math.max(start, first * 96), to = Math.min(start + len, end * 96);
    if (from >= to) continue;
    const x = x0 + (from / 96 - first) * bw, y = y0 + (high - pitch) * rh + 1;
    const span = (to - from) * bw / 96, width = Math.min(span, Math.max(1, span - 1));
    const height = Math.max(1, rh - 2), done = Math.floor(start / 96) < bar;
    rect(x, y, width, height, done ? C.sky : mix(C.panel, C.sky, .85), 2);
    if ((flags & 1) && from === start) rect(x, y, Math.min(3, width), height, C.white, 1);
  }
  });
  if (state.bar) rect(x0 + (bar - first + state.step / 16 + state.tick / 1536) * bw, y0 - 4, 2, h + 8, C.white);
  strip(C.sky, "Hold a note for its gate and pitch");
}

// The pad changes ink when held. Its contour stays in logical coordinates and
// can be filled in either colour, including after a resize of the pad bitmap.
const kitContours = Array(8);
function traceKitWave(path, wave, x, y) {
  const extent = Math.max(1, ...wave.map(([lo, hi]) => Math.max(64 - lo, hi - 64)));
  wave.forEach(([, hi], j) => {
    const px = x + 50 + j * 114 / 15, py = y + 56 - (hi - 64) * 26 / extent;
    if (j) path.lineTo(px, py); else path.moveTo(px, py);
  });
  for (let j = 15; j >= 0; j--) {
    const [lo, hi] = wave[j];
    path.lineTo(x + 50 + j * 114 / 15, y + 56 - Math.min((lo - 64) * 26 / extent, (hi - 64) * 26 / extent - .75));
  }
  path.closePath();
}
function fillKitWave(pad, wave, x, y) {
  if (!hooks.cache || !globalThis.Path2D) {
    g.beginPath(); traceKitWave(g, wave, x, y); g.fill(); return;
  }
  const key = JSON.stringify(wave);
  if (kitContours[pad]?.key !== key) {
    const path = new Path2D();
    traceKitWave(path, wave, x, y);
    kitContours[pad] = {key, path};
  }
  g.fill(kitContours[pad].path);
}

function drawKit() {
  g.font=font(15);
  let project=state.title;
  if(g.measureText(project).width>350){
    while(project && g.measureText(project+"…").width>350)project=project.slice(0,-1);
    project+="…";
  }
  header("RHYTHM", "KIT", C.mint, [[`TRACK ${state.track}`, C.white], [project, C.gray]]);
  for (let i = 0; i < 8; i++) {
    const x = 56 + (i % 4) * 188, y = 56 + Math.floor(i / 4) * 130, c = KIT[state.kit_colour[i]] ?? KIT[i];
    const held = state.kit_held >> i & 1, sel = state.kit_selected === i;
    stable(`pad${i}`, [c, held, sel, state.kit_wave[i], state.kit_name[i]], () => {
    rect(x, y, 176, 118, mix("#000000", c, held ? .85 : .16), 10);
    g.lineWidth = sel ? 3 : 1.5; g.strokeStyle = sel ? C.white : mix("#000000", c, .75);
    g.beginPath(); g.roundRect(x, y, 176, 118, 10); g.stroke();
    text(x + 12, y + 10, String(i + 1), 22, held ? C.ink : c, "left", 700);
    const wave=state.kit_wave[i];
    if(wave){
      g.fillStyle=held?C.ink:mix("#000000",c,.8);
      fillKitWave(i,wave,x,y);
    }
    g.save();g.beginPath();g.rect(x+12,y+92,152,24);g.clip();
    text(x+12,y+94,state.kit_name[i],13,held?C.ink:mix(c,"#ffffff",.4));g.restore();
    }, [x - 2, y - 2, 180, 122]);
  }
  strip(C.mint, "Tap a pad to hear it  ·  SEL edits");
}

function drawSong() {
  const first = Math.floor(Math.max(0,state.bar-1)/8)*8;
  const x0 = 236, y0 = 54, w = W - 292, rh = 31, bw = w / 8;
  stable("song", [state.title, state.playing, state.bar_origin, state.bar, state.rack], () => {
  header("SONG", state.title || "", C.white,
    [[state.playing ? "PLAYING" : "STOPPED", state.playing ? C.mint : C.gray], [`BAR ${state.bar_origin+state.bar}`, C.white]]);
  state.rack.forEach(([engine, bars, st], i) => {
    const y = y0 + 14 + i * rh, [name, col] = ENGINE[engine] ?? ["Empty", C.dim];
    const sel = st === 2, muted = st === 3;
    if (sel) { g.lineWidth = 1.5; g.strokeStyle = mix("#000000", col, .7); g.beginPath(); g.roundRect(48, y - 2, W - 96, rh - 2, 6); g.stroke(); }
    rect(58, y + 6, 16, 16, sel ? C.white : st === 1 ? mix("#000000", col, .6) : "#1c1e22", 4);
    text(66, y + 7, String(i + 1), 11, st === 1 || sel ? C.ink : C.gray, "center", 700);
    text(84, y + 6, name, 13, muted || !engine ? C.gray : C.white);
    for (let b = 0; b < (bars ? 8 : 0); b++) rect(x0 + b * bw + 1.5, y + 2, bw - 3, rh - 8, mix("#000000", muted ? C.dim : col, state.bar_origin+first+b < bars ? .55 : .22), 4);
  });
  });
  if (state.bar) rect(x0 + (state.bar - 1 - first + state.step / 16) * bw, y0 + 10, 2, 8 * rh + 4, C.white);
}

// FM: two operators (firmware/fm.h). The trace is one carrier cycle bent by the modulator at the
// current ratio and depth; the decay curve shows how fast the modulator's brightness falls away.
const FM_RATIO = [.5, 1, 1.5, 2, 3, 4, 5, 7], FM_RATIO_NAME = ["1/2", "1", "3/2", "2", "3", "4", "5", "7"];
export function fmTrace(ratio, depth, feedback, points = 200) {
  const r = FM_RATIO[ratio], index = depth / 127 * 4, fb = feedback / 127 * .35 * 2 * Math.PI, out = [];
  let prev = 0;
  for (let i = 0; i < points; i++) {
    const t = i / (points - 1) * 2, mod = Math.sin(2 * Math.PI * r * t + fb * prev);   // two carrier cycles
    prev = mod;
    out.push(Math.sin(2 * Math.PI * t + index * mod));
  }
  return out;
}
function drawFM() {
  const f = state.synth.fm, A = C.amber;
  const x0 = 200, y0 = 110, w = W - x0 - 56, h = 190;
  stable("fm", [state.track, f.ratio, f.depth, f.feedback], () => {
  header("ENGINE", "FM", A, [[state.track ? `TRACK ${state.track}` : "LOCAL", C.white], [`FEEDBACK ${f.feedback}`, f.feedback ? A : C.gray]]);
  text(56, 50, `Ratio ${FM_RATIO_NAME[f.ratio]}`, 40, C.white, "left", 700);
  text(W - 56, 64, f.depth ? `Depth ${f.depth}` : "Pure sine", 18, C.gray, "right");
  // Operator pair: modulator feeds the carrier, feedback loops the modulator on itself.
  const oy = 130;
  rect(56, oy, 96, 56, mix(C.panel, A, .25), 8); text(104, oy + 9, "MOD", 13, A, "center"); text(104, oy + 26, `×${FM_RATIO_NAME[f.ratio]}`, 18, C.white, "center");
  rect(56, oy + 90, 96, 56, mix(C.panel, A, .55), 8); text(104, oy + 99, "CARRIER", 13, C.ink, "center"); text(104, oy + 116, "×1", 18, C.ink, "center");
  rect(102, oy + 56, 4, 34, f.depth ? A : C.rule, 2);
  if (f.feedback) { g.strokeStyle = A; g.lineWidth = 2; g.beginPath(); g.arc(152, oy + 28, 18, -Math.PI / 2, Math.PI / 2); g.stroke(); }
  // Waveform.
  const tr = fmTrace(f.ratio, f.depth, f.feedback);
  rect(x0, y0, w, h, C.panel, 8); rect(x0 + 8, y0 + h / 2, w - 16, 1, C.rule);
  g.beginPath();
  tr.forEach((v, i) => { const x = x0 + 8 + i / (tr.length - 1) * (w - 16), y = y0 + h / 2 - v * (h / 2 - 16); i ? g.lineTo(x, y) : g.moveTo(x, y); });
  g.strokeStyle = A; g.lineWidth = 2.5; g.stroke();
  });
  // Decay: modulator envelope, longer as decay rises.
  const tau = .05 + f.decay / 127 * .9;
  g.beginPath();
  for (let i = 0; i <= 60; i++) { const x = x0 + 8 + i / 60 * (w - 16), y = y0 + h - 10 - Math.exp(-i / 60 / tau) * 30; i ? g.lineTo(x, y) : g.moveTo(x, y); }
  g.strokeStyle = C.mint; g.lineWidth = 1.5; g.stroke();
  rect(0, 318, W, 1, C.rule);
  [["K1  Ratio", FM_RATIO_NAME[f.ratio], f.ratio * 127 / 7], ["K2  Depth", String(f.depth), f.depth], ["ENV  Decay", String(f.decay), f.decay]].forEach(([label, value, pos], i) => {
    const x = 56 + i * 220;
    knob(x + 12, 352, pos, i === 2 ? C.mint : A);
    text(x + 34, 330, label, 13, i === 2 ? C.mint : A);
    text(x + 34, 342, value, 26, C.white);
  });
}

// Match the five drawbar values and Rotor readout on the FM-1 Organ page.
const ORGAN_NAMES = ["Flute","Warm","Gospel","Full"];
const ORGAN_BARS = [[0,8,0,0,0],[4,8,5,0,0],[6,8,6,4,1],[6,8,7,6,5]];
const ORGAN_FEET = ["16'","8'","4'","2 2/3'","2'"];
function drawOrgan() {
  const {stops,speed}=state.synth.organ;
  const name=ORGAN_NAMES[stops],rate=((7+Math.round(60*speed/127))/10).toFixed(1)+" Hz";
  stable("organ", [state.track, stops], () => {
  header("ENGINE","ORGAN",C.sky,[[state.track?`TRACK ${state.track}`:"LOCAL",C.white],["POLY 8",C.gray]]);
  rect(56,56,732,244,C.panel,8);
  text(76,68,name,31,C.white,"left",700);
  rect(88,120,668,3,C.rule);
  ORGAN_BARS[stops].forEach((v,i)=>{
    const x=147+138*i,ink=i===1?C.mint:C.sky;
    rect(x-1,127,2,122,C.grid);
    for(let tick=0;tick<=8;tick++)rect(x-6,128+tick*14,12,1,C.rule);
    rect(x-13,128,26,v*14,mix(C.panel,ink,.45),2);
    rect(x-22,122+v*14,44,16,v?ink:C.dim,3);
    text(x,123+v*14,String(v),13,v?C.ink:C.white,"center");
    text(x,269,ORGAN_FEET[i],16,ink,"center");
  });
  });
  strip(C.sky,"",false);
  [["K1  Stops",name,stops*127/3,C.sky],["K2  Rotor",rate,speed,C.mint]].forEach(([label,value,pos,colour],i)=>{
    const x=56+i*220;
    knob(x+12,352,pos,colour);text(x+34,330,label,13,colour);text(x+34,342,value,26,C.white);
  });
}

const BP_LABELS=["Cutoff","Resonance","Filter Env","Bloom","Attack","Decay","Sustain","Release",
  "Reverb","Delay","Compressor","Output","Pitch","Mod","Chorus","Cassette","Spinner","Freeze","Stereo Pairs","Voices"];
const BP_GROUPS=[["FILTER",0,1,2,3],["ENVELOPE",4,5,6,7],["EFFECTS",8,9,10,11],
  ["BEND",12,13,18,19],["PADS",14,15,16,17]];
const BP_COLORS=["#58d1c3","#e1aa61","#ac97f5","#fa819f","#63c3ef","#da86dc","#6bd6a6","#f38e7f",
  "#c9b2e1","#8bd0dc","#eea6ad","#9fdac9","#c9b2e1","#8bd0dc","#edadad","#e5dd9b","#9edcd7","#a7bceb","#8bd0dc","#e5dd9b"];
const bpPitch=p=>["C","C♯","D","E♭","E","F","F♯","G","A♭","A","B♭","B"][p%12]+(Math.floor(p/12)-1);
function bpValue(b,i) {
  const v=b.knobs[i];
  if (i===19) return v===127?"Mono":v?"Poly":(b.flags&4?"Auto Mono":"Auto Poly");
  if (i===12) return (Math.trunc((v-64)*b.pitchRange/63)||0)+" st / ±"+b.pitchRange;
  if (i===13) return v+" · "+b.modMs+"ms";
  if (i>=14) return v?"On":"Off";
  return String(v);
}
function drawBuddyPlay() {
  const b=state.buddy;
  header("BUDDY PLAY",state.title || "Preset",C.loop,b&&(b.flags&1)?[[b.flags&2?"Loop":"One-shot",C.mint],
    [b.flags&4?"Mono":"Poly",C.sky],[buddyCategory(b.preset),C.loop],[b.pack===127?"":"Pack "+(b.pack+1),C.gray]]:[]);
  if (!b || !(b.flags&1)) { text(W/2,160,b?"Finding preset on Rhythm…":"Waiting for Buddy Play state",18,C.gray,"center"); return; }
  // A wider dot field derived from the FM-1's three surfaces and eight macro
  // colours. Only pitches actually sounding lift the field, never local UI input.
  const pitches=b.pitches.filter((p,i)=>b.phases[i]>=2 && p);
  rect(42,50,760,103,C.panel,4);
  const lift=[0,1,2].map(l=>Math.min(22,pitches.reduce((a,p)=>a+10/(1+Math.abs(p-(48+12*l))/8),0)));
  const wave=["#bf87f8","#cc89b7","#8affd9"];
  for(let x=46;x<798;x+=6) for(let y=55;y<147;y+=6) {
    let ink="#324050";
    const u=(x-46)/752;
    const top=[88,115,127].map((v,i)=>v+Math.sin(u*20+i*2)*[8,7,4][i]-lift[i]);
    for(let i=0;i<3;i++) if(y>=top[i]) ink=wave[i];
    const m=Math.min(7,Math.floor(u*8)), index=m<4?m+4:m-4;
    if(y>=136-b.knobs[index]*.4 && y<136) ink=mix(ink,BP_COLORS[index],.66);
    g.fillStyle=ink;g.fillRect(x,y,3.5,3.5);
  }
  for(let group=0;group<5;group++){
    const [name,...indices]=BP_GROUPS[group],x=42+group*153;
    rect(x,162,148,143,group===b.page?"#18232d":C.panel,5);
    text(x+9,170,name,14,group===b.page?C.loop:C.gray);
    indices.forEach((i,row)=>{
      const y=190+row*27,selected=i===b.focus;
      if(selected)rect(x+4,y-1,140,25,C.rule,3);
      const colour=BP_COLORS[i];knob(x+15,y+11,b.knobs[i],colour);
      text(x+31,y+2,BP_LABELS[i],11,selected?C.white:C.gray);
      text(x+140,y+12,bpValue(b,i),11,selected?C.white:colour,"right");
    });
  }
  rect(0,316,W,1,C.rule);
  for(let i=0;i<8;i++){
    const phase=b.phases[i],x=42+i*95,colour=phase===2?C.mint:phase===3?C.loop:phase===1?C.sky:C.dim;
    rect(x,326,90,46,phase?C.panel:C.ink,4);
    text(x+8,332,"Track "+(i+1),12,colour);
    text(x+8,348,phase===2?bpPitch(b.pitches[i]):phase===3?bpPitch(b.pitches[i])+" · Tail":phase===1?"Free":"—",13,phase?C.white:C.dim);
  }
}
function draw() { timed("draw", paintFrame); }
function paintFrame() {
  if (mixerView) { pendingDrawSince = null; return; }
  const dpr = devicePixelRatio || 1, cw = canvas.clientWidth, ch = canvas.clientHeight;
  if (!cw || !ch) { pendingDrawSince = null; return; }
  canvas.width = cw * dpr; canvas.height = ch * dpr;
  const k = Math.min(cw / W, ch / H);
  view = [dpr * k, 0, 0, dpr * k, dpr * (cw - W * k) / 2, dpr * (ch - H * k) / 2];
  frame = `${canvas.width}x${canvas.height} ${view}`;
  g.setTransform(...view);
  rect(0, 0, W, H, C.ink);
  const waiting = state === live && midiLink && !midiLink.ready;
  if (!state.logical || waiting) {
    pendingDrawSince = null;
    text(W / 2, H / 2 - 10, waiting ? "Waiting for FM-1 display…" : "Connect the FM-1, or open a recording",
      18, C.gray, "center"); return;
  }
  if (songView) drawSong();
  else if (state.page === PAGES.BUDDY) drawBuddyPlay();
  else if (state.page === PAGES.DRUM) drawSample();
  else if (state.page === PAGES.CHORD && state.synth?.chord) drawChord();
  else if (state.page === PAGES.FM && state.synth?.fm) drawFM();
  else if (state.page === PAGES.ORGAN && state.synth?.organ) drawOrgan();
  else if (state.page === PAGES.BASS && state.synth) drawBass();
  else if (state.page === PAGES.SYNTH && state.synth) drawWTS();
  else if ([PAGES.ROLL, PAGES.BASS, PAGES.SYNTH, PAGES.CHORD, PAGES.FM, PAGES.ORGAN].includes(state.page)) drawPhrase();
  else drawKit();
  if (pendingDrawSince !== null) {
    const since = pendingDrawSince;
    pendingDrawSince = null;
    if (hooks.timing) hooks.onTime("firstDraw", performance.now() - since);
  }
}
// The benchmark's entry: draw one decoded state now, as a received message would.
export function replay(next) { pendingDrawSince = null; state = next; draw(); }
const motionQuery = globalThis.matchMedia?.("(prefers-reduced-motion: reduce)") ?? {matches: false};
export const prefersReducedMotion = () => Boolean(motionQuery.matches);
const syncMotionAttr = () => { if (canvas.dataset) canvas.dataset.reducedMotion = String(prefersReducedMotion()); };
syncMotionAttr();
let pending = false;
const redraw = () => { if (!pending) { pending = true; requestAnimationFrame(() => { pending = false; draw(); }); } };
motionQuery.addEventListener?.("change", () => { syncMotionAttr(); redraw(); });
addEventListener("resize", redraw);
if (globalThis.ResizeObserver) new ResizeObserver(() => redraw()).observe(canvas);
globalThis.visualViewport?.addEventListener?.("resize", redraw);
function syncSurface() {
  canvas.hidden = mixerView;
  const frame = $("mixerFrame");
  if (frame) frame.hidden = !mixerView;
  $("mixer")?.setAttribute?.("aria-pressed", String(mixerView));
  $("song")?.setAttribute?.("aria-pressed", String(!mixerView && songView));
}
syncSurface();
await document.fonts.ready; redraw();

let captureRequest = 0;
$("file").addEventListener("change", async e => {
  const f = e.target.files[0]; if (!f) return;
  const request = ++captureRequest;
  let bytes;
  try { bytes = new Uint8Array(await f.arrayBuffer()); }
  catch {
    if (request === captureRequest) $("status").textContent = `Could not read ${f.name}`;
    return;
  }
  if (request !== captureRequest) return;
  const recording = createState();
  const n = timed("decode", () => receive(recording, bytes));
  if (!n) { $("status").textContent = `No display messages in ${f.name}`; return; }
  // Offline recordings are held pictures, not new buffers for incoming MIDI.
  setFollow(false, recording);
  $("status").textContent = `${f.name}: ${n} messages`;
});
$("loadReset").addEventListener("click", () => {
  if (!loadStats) return;
  loadStats.baseline = loadStats.last;
  loadStats.peak = null; // wait for the first sample in the new rehearsal
  paintLoadStats();
});
$("song").addEventListener("click", () => {
  pendingDrawSince = null;
  if (mixerView) { mixerView = false; songView = true; }
  else songView = !songView;
  syncSurface();
  redraw();
});
$("mixer").addEventListener("click", () => {
  pendingDrawSince = null;
  mixerView = !mixerView;
  if (mixerView) songView = false;
  syncSurface();
  if (!mixerView) redraw();
});
function setFollow(value, held = null) {
  captureRequest++; // A manual Follow change supersedes any outstanding file read.
  pendingDrawSince = null;
  follow = value;
  state = follow ? live : held ?? structuredClone(state);
  $("follow").setAttribute("aria-pressed", follow);
  if (held && hooks.timing) timeNextVisibleDraw(performance.now());
  redraw();
}
$("follow").addEventListener("click", () => setFollow(!follow));

function retireLink(link, reason) {
  if (midiLink !== link) return;
  midiLink = null; // retire queued callbacks even if reconnect reuses the same port objects
  if (link.timer !== null) clearInterval(link.timer);
  link.input.onmidimessage = link.input.onstatechange = link.output.onstatechange = null;
  live = createState();
  pendingDrawSince = null;
  loadStats = null; paintLoadStats(false);
  if (follow) { state = live; redraw(); }
  $("status").textContent = reason;
  $("connect").hidden = false;
}

$("connect").addEventListener("click", async () => {
  if (midiLink || connecting) return;
  connecting = true;
  try {
    const access = await navigator.requestMIDIAccess({sysex: true});
    const named = ports => [...ports.values()].find(p => p.state !== "disconnected" && /FM-1|CircuitBuddy/i.test(p.name));
    const input = named(access.inputs), output = named(access.outputs);
    if (!input || !output) { $("status").textContent = "No FM-1 MIDI port found"; return; }
    const link = midiLink = {input, output, timer: null, ready: false, deadline: performance.now() + HELLO_MS};
    live = createState(); pendingDrawSince = null; if (follow) { state = live; redraw(); }
    loadStats = null; paintLoadStats();
    const present = () => {
      if (midiLink !== link) return false;
      if (input.state !== "disconnected" && output.state !== "disconnected") return true;
      retireLink(link, "FM-1 MIDI disconnected. Connect again to resume.");
      return false;
    };
    const current = () => {
      if (!present()) return false;
      if (performance.now() < link.deadline) return true;
      retireLink(link, link.ready ? "FM-1 display feed lost. Connect again to resume." :
        "No compatible FM-1 display. Check the firmware and connect again.");
      return false;
    };
    input.onstatechange = output.onstatechange = present;
    input.onmidimessage = e => {
      if (!current() || !isDisplayFrame(e.data)) return;
      const data = e.data, cmd = data[4], now = performance.now();
      if (cmd === MSG.HELLO) {
        if (data.length !== 8) return;
        if (data[5] !== 1) { retireLink(link, "Unsupported FM-1 display protocol."); return; }
        // USB sends another HELLO on every keepalive. It must not erase the
        // picture, reset load history, or keep an otherwise silent feed alive.
        if (link.ready) return;
      } else {
        if (!live.logical) return;
        if (cmd === MSG.PAGE) {
          if (data.length !== 11 || data[5] > LAST_V1_PAGE || data[6] > TRACKS) return;
        } else if (!link.ready) return;
      }
      if (hooks.timing && Number.isFinite(e.timeStamp)) hooks.onTime("receipt", now - e.timeStamp);
      const updated = timed("decode", () => receive(live, data));
      if (!updated) return;
      if (cmd === MSG.PAGE && !link.ready) {
        link.ready = true;
        $("status").textContent = `Connected to ${output.name}`;
      }
      if (link.ready) link.deadline = now + SILENT_MS;
      if (cmd === MSG.STATUS) sampleLoad(live.cpu_pct, live.xruns);
      if (follow) {
        if (link.ready) timeNextVisibleDraw(now);
        redraw();
      }
    };
    // Also the keepalive: the FM-1 drops a viewer after 4.5 s.
    const ask = () => {
      if (!current()) return;
      try { output.send(LOGICAL_REQUEST); }
      catch (err) { retireLink(link, "MIDI: " + err.message); }
    };
    $("status").textContent = "Waiting for FM-1 display…";
    $("connect").hidden = true;
    ask();
    if (midiLink === link) link.timer = setInterval(ask, 2000);
  } catch (err) {
    if (midiLink) retireLink(midiLink, "MIDI: " + err.message);
    else $("status").textContent = "MIDI: " + err.message;
  } finally { connecting = false; }
});
