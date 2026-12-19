// End-to-end worst-case rehearsal (ROADMAP Priority 4: "Rehearse the worst case before the bench").
// Combines all four stress dimensions in one repeatable seeded scene:
//   1. Overlapping drum tails & 8-voice stealing (web/drum-simulator.js + web/drum-engine.wasm).
//   2. Two synth tracks playing/recording simultaneously without cross-track note leaks:
//      Bass (slot 3, channel 9 -> web/bass.wasm) + WTS (slot 4, channel 10, Overdub recording).
//   3. Live waveform trim/loop/zoom edits on web/second-screen.js while audio & MIDI run.
//   4. Second screen disconnect mid-scene, continued edits/notes/audio, then reconnect & recovery.
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {createHash} from "node:crypto";
import {SimulatedRhythm, demoSample} from "../../web/drum-simulator.js";
import {newKit, placePads} from "../../web/drum-kit.js";
import {blankPhrase} from "../../web/jacquard-take.js";
import {engineSlots} from "../../web/engine-slots.js";

const RATE = 8000;
const BPM = 120;
const TICKS_PER_SECOND = BPM / 60 * 24; // 48 clocks/sec at 24 PPQN
const KIT_VOICES = 8;
const KIT_QUEUE = 32;
const LANE_NOTES = 4;

// Strict O(1) per-event work bounds (independent of history length or disconnect duration).
const BOUND = {
  kitHits: 16,
  fmMessages: 32,
  fmBytes: 600,
  storageWrites: 2,
  drawCallsFull: 800,
  drawCallsMotion: 160,
  activeTimers: 1,
};
assert(BOUND.kitHits <= KIT_QUEUE / 2);

function mulberry32(seed) {
  return () => {
    seed = seed + 0x6D2B79F5 | 0;
    let t = Math.imul(seed ^ seed >>> 15, 1 | seed);
    t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t;
    return ((t ^ t >>> 14) >>> 0) / 4294967296;
  };
}

// --- Second-screen DOM + Canvas + WebMIDI harness ---------------------------
const DEFAULTS = {
  fillStyle: "#000000", strokeStyle: "#000000", lineWidth: 1, lineCap: "butt", lineJoin: "miter",
  font: "10px sans-serif", textAlign: "start", textBaseline: "alphabetic", globalCompositeOperation: "source-over",
};

function createCanvasHarness() {
  let calls = 0;
  const labels = [];
  const positions = [];
  const rects = [];

  class Ctx {
    constructor(node) { this.node = node; this.reset(); }
    reset() { this.st = {...DEFAULTS}; }
    setTransform() { calls++; }
    save() { calls++; }
    restore() { calls++; }
    beginPath() { calls++; }
    moveTo() { calls++; }
    lineTo() { calls++; }
    closePath() { calls++; }
    rect() { calls++; }
    roundRect(x, y, w, h, r) { calls++; rects.push([x, y, w, h, r, this.fillStyle]); }
    arc() { calls++; }
    clip() { calls++; }
    fill() { calls++; }
    stroke() { calls++; }
    fillText(value, x, y) { calls++; labels.push(value); positions.push([value, x, y, this.textAlign]); }
    fillRect() { calls++; }
    measureText(value) { calls++; return {width: String(value).length * 8}; }
    drawImage() { calls++; }
  }
  for (const key of Object.keys(DEFAULTS)) {
    Object.defineProperty(Ctx.prototype, key, {
      get() { return this.st[key]; },
      set(v) { this.st[key] = v; },
    });
  }

  const canvasNode = (extra = {}) => {
    const node = {
      _w: 300, _h: 150, ...extra,
      get width() { return this._w; }, set width(v) { this._w = v; this.ctx.reset(); },
      get height() { return this._h; }, set height(v) { this._h = v; this.ctx.reset(); },
      getContext() { return this.ctx; },
    };
    node.ctx = new Ctx(node);
    return node;
  };

  const nodes = new Map();
  globalThis.document = {
    fonts: {ready: Promise.resolve()},
    createElement: () => canvasNode(),
    getElementById(id) {
      if (!nodes.has(id)) {
        nodes.set(id, canvasNode({
          clientWidth: 844, clientHeight: 390, dataset: {}, textContent: "", hidden: false, disabled: false,
          addEventListener(type, handler) { this[type] = handler; },
          setAttribute() {},
        }));
      }
      return nodes.get(id);
    },
  };
  globalThis.requestAnimationFrame = cb => cb();
  globalThis.devicePixelRatio = 1;
  globalThis.addEventListener = () => {};
  globalThis.matchMedia = () => ({matches: false, addEventListener() {}});
  globalThis.ResizeObserver = class { observe() {} };

  const timers = new Map();
  let timerId = 0, clockMs = 0, linkRequests = 0;
  Object.defineProperty(globalThis, "performance", {value: {now: () => clockMs}, configurable: true});
  globalThis.setInterval = cb => { timers.set(++timerId, cb); return timerId; };
  globalThis.clearInterval = id => timers.delete(id);

  const input = {name: "FM-1", state: "connected", onmidimessage: null, onstatechange: null};
  const output = {
    name: "FM-1", state: "connected", onstatechange: null,
    send() { linkRequests++; },
  };
  Object.defineProperty(globalThis, "navigator", {
    value: {requestMIDIAccess: async () => ({inputs: [input], outputs: [output]})},
    configurable: true,
  });

  return {
    nodes, timers, input, output, labels, positions, rects,
    getCalls: () => calls,
    resetCalls: () => { calls = 0; },
    clearFrameLog: () => { labels.length = 0; positions.length = 0; rects.length = 0; },
    setClock: ms => { clockMs = ms; },
    getLinkRequests: () => linkRequests,
  };
}

const harness = createCanvasHarness();
await import("../../web/second-screen.js");

const drumWasm = await WebAssembly.compile(readFileSync(new URL("../../web/drum-engine.wasm", import.meta.url)));
const bassWasm = await WebAssembly.compile(readFileSync(new URL("../../web/bass.wasm", import.meta.url)));

const u14 = v => [v & 127, (v >> 7) & 127];
const sx = (cmd, ...p) => Uint8Array.of(0xF0, 0x7D, 0x46, 0x53, cmd, ...p, 0xF7);
const makePeaks = seed => Array.from({length: 5}, (_, c) =>
  sx(0x21, c * 20, ...Array.from({length: 20}, (_, i) => {
    const a = (seed * 7 + c * 20 + i) % 50;
    return [64 - a, 64 + a];
  }).flat())
);

function buildSnapshot(editorState) {
  const {track, title, trim, loop, active_pair, fine, duration_ms, view, cursor, bar, step, tick, cpu_pct, xruns, peakSeed} = editorState;
  return [
    sx(0x10, 1, 0),
    sx(0x11, 8, track, 1, editorState.rev, 0),
    sx(0x12, 0, ...Buffer.from(title)),
    sx(0x13, 7, Math.round(trim[0] * 127 / 16383), ...u14(Math.round(trim[0] * duration_ms / 16383)),
      8, Math.round(trim[1] * 127 / 16383), ...u14(Math.round(trim[1] * duration_ms / 16383))),
    sx(0x24, ...u14(view[0]), ...u14(view[1])),
    sx(0x20, ...u14(trim[0]), ...u14(trim[1]), ...u14(loop[0]), ...u14(loop[1]), active_pair | (fine << 1), ...u14(duration_ms)),
    ...makePeaks(peakSeed),
    sx(0x22, ...u14(cursor)),
    sx(0x14, 1, bar, step, tick, ...u14(1200), 0),
    sx(0x15, cpu_pct, ...u14(xruns), 0, 0),
  ];
}

function runRehearsal(seed, disconnectTicks) {
  const random = mulberry32(seed);
  const pick = list => list[Math.floor(random() * list.length)];

  // 1. Real Drum Engine (SimulatedRhythm + drum-engine.wasm)
  const samples = Array.from({length: 16}, (_, i) => demoSample(i, RATE));
  const rhythm = new SimulatedRhythm(drumWasm, samples);

  // Explicit voice-pool & overlapping-tail check before the main loop:
  // Long cymbal (id 15, 2.4 s) + kick (id 0) + snare (id 1) overlap cleanly; 9th+ hits steal oldest.
  assert.equal(rhythm.receive(Uint8Array.of(240, 125, 67, 66, 88, 0, 15, 127, 247)), true);
  assert.equal(rhythm.receive(Uint8Array.of(240, 125, 67, 66, 88, 0, 0, 120, 247)), true);
  assert.equal(rhythm.receive(Uint8Array.of(240, 125, 67, 66, 88, 0, 1, 115, 247)), true);
  const probeBuf = new Float32Array(128);
  rhythm.render(probeBuf);
  assert.equal(rhythm.core.kit_active(), 3, "cymbal, kick, and snare overlap without cutting each other");
  assert.ok(probeBuf.some(v => v !== 0), "overlapping drum tails produce audio");
  // Saturate 8-voice pool and force 2 voice steals, then let them clear.
  for (let i = 2; i < 10; i++) {
    assert.equal(rhythm.receive(Uint8Array.of(240, 125, 67, 66, 88, 0, i, 100, 247)), true);
  }
  rhythm.render(probeBuf);
  assert.equal(rhythm.core.kit_active(), KIT_VOICES, "8-voice pool caps active voices via stealing");
  rhythm.clear();
  assert.equal(rhythm.core.kit_active(), 0);

  // 2. Real Bass WASM instance driven by Bass slot (channel 8 / MIDI ch 9)
  const bass = new WebAssembly.Instance(bassWasm).exports;
  assert.equal(bass.bass_web_init(), 44100);
  const bassAudioScratch = new Float32Array(128);
  let bassRmsPeak = 0;

  // 3. Bridge Rack (engine-slots.js): Drum (slot 1), Primary WTS (slot 2), Bass (slot 3, ch 8), WTS (slot 4, ch 9)
  const storage = new Map();
  const sent = [];
  const hits = [];
  const log = [];
  const reports = [];
  let work = {kitHits: 0, fmMessages: 0, fmBytes: 0, storageWrites: 0};
  const worst = {...work, drawCallsFull: 0, drawCallsMotion: 0, maxTimers: 0};

  const fm = {
    send(m) {
      m = Array.from(m);
      sent.push(m);
      log.push("fm " + m.join());
      work.fmMessages++;
      work.fmBytes += m.length;
      // Route channel 8 (Bass) note-on/off directly into real bass.wasm!
      if (m.length === 3 && (m[0] & 0xF0) === 0x90 && (m[0] & 0x0F) === 8) {
        if (m[2] > 0) assert.equal(bass.bass_web_note_on(m[1], m[2], 2), 1);
        else assert.equal(bass.bass_web_note_off(m[1], 2), 1);
      } else if (m.length === 3 && (m[0] & 0xF0) === 0x80 && (m[0] & 0x0F) === 8) {
        assert.equal(bass.bass_web_note_off(m[1], 2), 1);
      } else if (m.length === 3 && (m[0] & 0xF0) === 0xB0 && (m[0] & 0x0F) === 8) {
        if (m[1] === 74) bass.bass_web_set_cutoff(m[2]);
        if (m[1] === 71) bass.bass_web_set_resonance(m[2]);
      }
    },
  };
  const kit = {
    binding: () => ({pack: 0, project: 3}),
    sampleRefs: () => Array.from({length: 16}, (_, i) => i),
    sendKitHit(packet) {
      work.kitHits++;
      hits.push(packet);
      log.push("hit " + packet[6] + " " + packet[7]);
      const ok = rhythm.receive(packet);
      assert(ok, "kit queue accepted hit");
      return ok;
    },
    drumNote() {}, showKit() {}, selectSlotKit() {}, usePrimaryPads() {}, clearPrimaryPads() {},
  };

  const rack = engineSlots({
    fm, kit,
    report: r => reports.push(r),
    lengthMode: () => "fixed",
    storage: {
      getItem: k => storage.get(k) ?? null,
      setItem: (k, v) => { work.storageWrites++; storage.set(k, v); },
      removeItem: k => storage.delete(k),
    },
  });

  const event = (fn, ...args) => {
    work = {kitHits: 0, fmMessages: 0, fmBytes: 0, storageWrites: 0};
    const res = fn(...args);
    for (const k of ["kitHits", "fmMessages", "fmBytes", "storageWrites"]) {
      if (work[k] > worst[k]) worst[k] = work[k];
    }
    return res;
  };
  const cr = d => event(rack.receiveCR, d);
  const fromFM = d => event(rack.receiveFM, d);

  // Build Kit phrase (2 bars, long cymbal/ride/hat tails + 16-hit step)
  const k = newKit(Array.from({length: 16}, (_, i) => i));
  k.shape = 1;
  k.positions = placePads(1, 12);
  const drumNotes = {}, drumChords = {};
  for (let step = 0; step < 32; step++) {
    const sounds = new Set();
    if (step % 16 === 0) sounds.add(15).add(13).add(0).add(1); // long cymbal + ride + kick + snare
    if (step % 4 === 2) sounds.add(10).add(14);                 // open hat + splash
    for (let s = 0; s < 16; s++) if (random() < 0.16) sounds.add(s);
    if (step === 24) for (let s = 0; s < 16; s++) sounds.add(s);
    const list = [...sounds].map(s => ({pitch: 48 + s, velocity: 60 + Math.floor(random() * 67), gate: 1}));
    if (list.length) {
      drumNotes[step] = list[0];
      if (list.length > 1) drumChords[step] = list.slice(1);
    }
  }

  const synthPhrase = (bars, low, high, maxGate) => {
    const notes = {}, chords = {};
    for (let step = 0; step < bars * 16; step++) {
      if (random() < 0.45) continue;
      const pitches = new Set();
      const size = 1 + Math.floor(random() * LANE_NOTES);
      while (pitches.size < size) pitches.add(low + Math.floor(random() * (high - low)));
      const list = [...pitches].map(pitch => ({pitch, velocity: 45 + Math.floor(random() * 75), gate: 1 + Math.floor(random() * maxGate)}));
      notes[step] = list[0];
      if (list.length > 1) chords[step] = list.slice(1);
    }
    return {...blankPhrase(), bars, notes, chords};
  };

  // Bass (slot 3, ch 8, low range 36..54) & WTS (slot 4, ch 3, 8-bar phrase 60..71, live keys 72..83 + grid 29..52)
  const bassPhrase = synthPhrase(2, 36, 55, 36);
  const wtsPhrase = synthPhrase(8, 60, 72, 28);
  rack.restore([
    {type: 1, kit: k, phrase: {...blankPhrase(), bars: 2, notes: drumNotes, chords: drumChords}},
    {type: 2, patch: [32, 1, 70]},
    {type: 4, patch: [62, 38, 0, 0], phrase: bassPhrase},
    {type: 2, patch: [48, 2, 80], phrase: wtsPhrase},
  ]);
  const before = rack.snapshot();
  const kitBefore = rack.kitState();

  // Select WTS (slot 4 -> index 3 -> 11), arm Overdub, open roll
  cr([175, 119, 11]);
  cr([175, 109, 4]);
  cr([175, 109, 1]);
  cr([173, 104, 60]);
  assert.match(reports.at(-1), /Track 4 \(WTS\) · ARMED · overdub/);

  // 4. Connect web/second-screen.js
  harness.setClock(0);
  harness.input.state = "connected";
  harness.output.state = "connected";
  const connectBtn = globalThis.document.getElementById("connect");
  const statusEl = globalThis.document.getElementById("status");
  // Ensure clean link if any
  if (!connectBtn.hidden) {
    // already disconnected
  }
  const sendDisplay = msg => {
    harness.resetCalls();
    harness.input.onmidimessage({data: msg, timeStamp: 0});
    const c = harness.getCalls();
    const cmd = msg[4];
    if (cmd === 0x22 || cmd === 0x14 || cmd === 0x15) {
      worst.drawCallsMotion = Math.max(worst.drawCallsMotion, c);
    } else {
      worst.drawCallsFull = Math.max(worst.drawCallsFull, c);
    }
  };

  // Instrument-side live sample-editor state (mutates continuously even while screen is gone!)
  const editor = {
    rev: 1,
    track: 1,
    title: "10_LO-FI TOM MID.WAV",
    duration_ms: 474,
    trim: [800, 14200],
    loop: [2400, 9600],
    active_pair: 0,
    fine: 0,
    view: [0, 16383],
    cursor: 1200,
    bar: 1,
    step: 0,
    tick: 0,
    cpu_pct: 28,
    xruns: 0,
    peakSeed: 1,
  };

  return {
    async execute() {
      await connectBtn.click();
      assert.equal(harness.timers.size, 1);
      for (const m of buildSnapshot(editor)) sendDisplay(m);
      assert.match(statusEl.textContent, /Connected/);
      assert(harness.labels.includes("10_LO-FI TOM MID.WAV"), "initial sample title drawn");

      const dropTick = 120;
      const returnTick = dropTick + disconnectTicks;
      const totalTicks = returnTick + 96; // run 2 more beats after reconnect

      let frames = 0, peakVoices = 0;
      const drumBlock = new Float32Array(128);
      const liveKeys = new Map();
      let oldMessage = null, oldTimer = null;
      let screenConnected = true;

      cr([250]); // MIDI Start
      for (let tick = 0; tick < totalTicks; tick++) {
        harness.setClock(Math.round(tick * 1000 / TICKS_PER_SECOND));
        cr([248]); // MIDI Clock

        editor.bar = 1 + Math.floor(tick / 96);
        editor.step = Math.floor((tick % 96) / 6);
        editor.tick = tick % 6;
        editor.cursor = 600 + ((tick * 137) % 15000);

        // Live waveform trim/loop/zoom edits while audio & MIDI run!
        if (tick === 40) {
          editor.trim = [1400, 13400];
          if (screenConnected) sendDisplay(sx(0x20, ...u14(editor.trim[0]), ...u14(editor.trim[1]), ...u14(editor.loop[0]), ...u14(editor.loop[1]), editor.active_pair | (editor.fine << 1), ...u14(editor.duration_ms)));
        }
        if (tick === 80) {
          editor.active_pair = 1; // switch to Loop pair
          editor.loop = [3200, 10800];
          if (screenConnected) sendDisplay(sx(0x20, ...u14(editor.trim[0]), ...u14(editor.trim[1]), ...u14(editor.loop[0]), ...u14(editor.loop[1]), editor.active_pair | (editor.fine << 1), ...u14(editor.duration_ms)));
        }

        // Periodic cursor/transport updates when connected
        if (screenConnected) {
          if (tick % 4 === 0) sendDisplay(sx(0x22, ...u14(editor.cursor)));
          if (tick % 6 === 0) sendDisplay(sx(0x14, 1, editor.bar, editor.step, editor.tick, ...u14(1200), 0));
        }

        // Disconnect second screen mid-scene!
        if (tick === dropTick) {
          oldMessage = harness.input.onmidimessage;
          oldTimer = harness.timers.values().next().value;
          harness.clearFrameLog();
          harness.input.state = "disconnected";
          harness.input.onstatechange();
          screenConnected = false;
          assert.equal(harness.timers.size, 0, "disconnect clears keepalive timer");
          assert.equal(connectBtn.hidden, false, "disconnect exposes Connect");
          assert(harness.labels.includes("Connect the FM-1, or open a recording"), "disconnect clears stale frame");
        }

        // Continue waveform edits & track/pad selection while second screen is disconnected!
        if (tick === dropTick + 30) {
          editor.trim = [2072, 12456]; // ~60 ms .. 360 ms
          editor.loop = [4146, 8986];  // ~120 ms .. 260 ms
          editor.active_pair = 1;
          editor.fine = 1;
          editor.view = [1500, 14000];
          editor.peakSeed = 4;
          editor.track = 3; // selected pad/sound changed while disconnected
          editor.rev = 2;
        }
        if (tick === dropTick + 60) {
          // Stray callback from retired link must do nothing
          const reqBefore = harness.getLinkRequests();
          oldMessage({data: sx(0x15, 99, 99, 0, 0, 0)});
          oldTimer();
          assert.equal(harness.getLinkRequests(), reqBefore, "retired link cannot send requests");
        }

        // Reconnect second screen!
        if (tick === returnTick) {
          harness.input.state = "connected";
          harness.output.state = "connected";
          await connectBtn.click();
          screenConnected = true;
          assert.equal(harness.timers.size, 1, "reconnect installs one keepalive timer");
          harness.clearFrameLog();
          for (const m of buildSnapshot(editor)) sendDisplay(m);
        }

        // Simultaneous live WTS overdub keys (Buddy Grid + FM-1) and finger drum hits
        if (tick % 6 === 3 && random() < 0.5) {
          const key = 24 + Math.floor(random() * 24);
          if (!liveKeys.has("grid" + key)) {
            cr([165, key, 40 + Math.floor(random() * 87)]);
            liveKeys.set("grid" + key, tick + 1 + Math.floor(random() * 24));
          }
        }
        if (tick % 12 === 5 && random() < 0.6) {
          const pitch = 72 + Math.floor(random() * 12);
          if (!liveKeys.has("fm" + pitch)) {
            fromFM([158, pitch, 50 + Math.floor(random() * 75)]);
            liveKeys.set("fm" + pitch, tick + 2 + Math.floor(random() * 18));
          }
        }
        if (tick % 24 === 11) {
          const pad = pick([0, 1, 2, 3, 4, 5, 6, 7]);
          event(rack.finger, pad, 100);
          event(rack.finger, pad, 0);
        }
        for (const [name, end] of liveKeys) {
          if (end <= tick) {
            if (name.startsWith("grid")) cr([165, +name.slice(4), 0]);
            else fromFM([142, +name.slice(2), 0]);
            liveKeys.delete(name);
          }
        }

        // Render drum + bass audio for this tick
        frames += RATE / TICKS_PER_SECOND;
        while (frames >= 128) {
          rhythm.render(drumBlock);
          assert.ok(drumBlock.every(Number.isFinite), "drum PCM is finite");
          peakVoices = Math.max(peakVoices, rhythm.core.kit_active());
          frames -= 128;
        }
        const bPtr = bass.bass_web_render(128);
        assert.ok(bPtr, "bass PCM pointer valid");
        bassAudioScratch.set(new Float32Array(bass.memory.buffer, bPtr, 128));
        assert.ok(bassAudioScratch.every(Number.isFinite), "bass PCM is finite");
        const rms = Math.sqrt(bassAudioScratch.reduce((s, v) => s + v * v, 0) / 128);
        bassRmsPeak = Math.max(bassRmsPeak, rms);

        worst.maxTimers = Math.max(worst.maxTimers, harness.timers.size);
      }

      // Stop transport and release any held live keys
      if (!liveKeys.has("grid40")) { cr([165, 40, 99]); liveKeys.set("grid40", 0); }
      cr([252]); // MIDI Stop
      for (const name of liveKeys.keys()) {
        if (name.startsWith("grid")) cr([165, +name.slice(4), 0]);
        else fromFM([142, +name.slice(2), 0]);
      }

      // Let all 2.4 s drum tails finish
      for (let i = 0; i < Math.ceil(3 * RATE / 128); i++) rhythm.render(drumBlock);

      const recoveredLabels = [...harness.labels];
      const recoveredPositions = [...harness.positions];

      // Disconnect second screen cleanly at end of rehearsal so next run starts fresh
      harness.input.state = "disconnected";
      harness.input.onstatechange();

      return {
        sent, hits, log, storage, before, kitBefore,
        after: rack.snapshot(), kitAfter: rack.kitState(),
        reports, worst, peakVoices, voicesEnd: rhythm.core.kit_active(),
        bassRmsPeak, editor,
        recoveredLabels,
        recoveredPositions,
      };
    },
  };
}

function verifyRun(run, label) {
  // 1. Exact note counts & zero cross-track note leaks
  const active = new Map();
  let noteOns = 0, maxPerKey = 0;
  const onsByChannel = {};
  for (const m of run.sent) {
    if (m[0] < 0x80 || m[0] > 0x9F) continue;
    const ch = m[0] & 15;
    const key = ch + ":" + m[1];
    const on = m[0] >= 0x90 && m[2] > 0;
    const n = (active.get(key) ?? 0) + (on ? 1 : -1);
    assert(n >= 0, `${label}: note-off without note-on ${m}`);
    assert(n <= 1, `${label}: double-started key ${key} on ${m}`);
    active.set(key, n);
    maxPerKey = Math.max(maxPerKey, n);
    if (on) {
      noteOns++;
      onsByChannel[ch] = (onsByChannel[ch] ?? 0) + 1;
      if (ch === 8) assert(m[1] >= 36 && m[1] < 55, `${label}: Bass pitch ${m[1]} stayed in Bass range (no WTS leak)`);
      if (ch === 3) assert(m[1] >= 29 && m[1] <= 83, `${label}: WTS pitch ${m[1]} stayed in WTS range`);
    }
  }
  assert.equal(maxPerKey, 1, `${label}: no double-started key`);
  assert.deepEqual([...active.values()].filter(Boolean), [], `${label}: all note-ons released`);
  assert(onsByChannel[8] >= 30, `${label}: Bass (ch 9) played its phrase`);
  assert(onsByChannel[3] >= 30, `${label}: WTS (ch 4) played while recording`);
  assert(run.bassRmsPeak > 0.01, `${label}: real bass.wasm produced audio`);

  // 2. Drum voices & tails
  assert(run.hits.length >= 150, `${label}: kit fired overlapping tails + full step + finger hits`);
  assert.equal(run.peakVoices, KIT_VOICES, `${label}: overlapping tails filled 8-voice pool`);
  assert.equal(run.voicesEnd, 0, `${label}: all drum tails finished`);

  // 3. Edit state & lane isolation intact
  assert.deepEqual(run.after[0], run.before[0], `${label}: drum lane unchanged`);
  assert.deepEqual(run.after[2], run.before[2], `${label}: Bass lane unchanged while WTS recorded`);
  assert.deepEqual(run.kitAfter, run.kitBefore, `${label}: kit map unchanged`);
  const recordedSteps = Object.keys(run.after[3].phrase.notes).length;
  assert(recordedSteps > Object.keys(run.before[3].phrase.notes).length, `${label}: WTS Overdub kept new notes`);
  assert.equal(run.after[3].phrase.bars, 8, `${label}: fixed Overdub kept 8-bar loop`);

  // 4. Display recovery after second-screen disconnect & return
  const expectedLoopInMs = `${Math.round(run.editor.loop[0] / 16383 * run.editor.duration_ms)} ms`;
  const expectedLoopOutMs = `${Math.round(run.editor.loop[1] / 16383 * run.editor.duration_ms)} ms`;
  assert(run.recoveredLabels.includes("PAD 3"), `${label}: recovered latest selected pad/track (PAD 3)`);
  assert(run.recoveredLabels.includes("10_LO-FI TOM MID.WAV"), `${label}: recovered sample title`);
  assert(run.recoveredLabels.includes("·  LOOP"), `${label}: recovered active LOOP mode`);
  assert(run.recoveredLabels.includes("ZOOM"), `${label}: recovered ZOOM state`);
  assert(run.recoveredLabels.includes("FINE"), `${label}: recovered FINE state`);
  assert(run.recoveredLabels.includes(expectedLoopInMs), `${label}: recovered latest Loop In (${expectedLoopInMs})`);
  assert(run.recoveredLabels.includes(expectedLoopOutMs), `${label}: recovered latest Loop Out (${expectedLoopOutMs})`);
  assert(!run.recoveredLabels.includes("Connect the FM-1, or open a recording"), `${label}: no stale disconnect banner after recovery`);

  // 5. Bounded work per event
  assert(run.worst.kitHits <= BOUND.kitHits, `${label}: kitHits ${run.worst.kitHits} <= ${BOUND.kitHits}`);
  assert(run.worst.fmMessages <= BOUND.fmMessages, `${label}: fmMessages ${run.worst.fmMessages} <= ${BOUND.fmMessages}`);
  assert(run.worst.fmBytes <= BOUND.fmBytes, `${label}: fmBytes ${run.worst.fmBytes} <= ${BOUND.fmBytes}`);
  assert(run.worst.storageWrites <= BOUND.storageWrites, `${label}: storageWrites ${run.worst.storageWrites} <= ${BOUND.storageWrites}`);
  assert(run.worst.drawCallsFull <= BOUND.drawCallsFull, `${label}: drawCallsFull ${run.worst.drawCallsFull} <= ${BOUND.drawCallsFull}`);
  assert(run.worst.drawCallsMotion <= BOUND.drawCallsMotion, `${label}: drawCallsMotion ${run.worst.drawCallsMotion} <= ${BOUND.drawCallsMotion}`);
  assert(run.worst.maxTimers <= BOUND.activeTimers, `${label}: activeTimers ${run.worst.maxTimers} <= ${BOUND.activeTimers}`);

  return {noteOns, recordedSteps};
}

// Run short disconnect (3 s = 144 ticks) and long disconnect (10 s = 480 ticks) to prove O(1) bounded work
const shortRun = await (await runRehearsal(20261219, 144)).execute();
const shortStats = verifyRun(shortRun, "3s-disconnect");

const longRun = await (await runRehearsal(20261219, 480)).execute();
const longStats = verifyRun(longRun, "10s-disconnect");

// Repeatability check (same seed + same disconnectTicks => identical digest)
const repeatRun = await (await runRehearsal(20261219, 144)).execute();
const digest = r => createHash("sha256").update(JSON.stringify([r.log, r.after, r.recoveredLabels])).digest("hex");
assert.equal(digest(repeatRun), digest(shortRun), "rehearsal is deterministic and repeatable");

// O(1) bound check across disconnect durations: 10 s disconnect does not increase worst per-event work
assert(longRun.worst.fmMessages <= BOUND.fmMessages && longRun.worst.drawCallsFull === shortRun.worst.drawCallsFull,
  "per-event work and recovery draw calls stay O(1) regardless of disconnect duration");

console.log(
  `Worst-case rehearsal passed (3s & 10s disconnects): ` +
  `${shortStats.noteOns} synth note-ons (0 leaks), ${shortRun.hits.length} kit hits (peak ${shortRun.peakVoices}/${KIT_VOICES} voices, 0 at end), ` +
  `WTS Overdub ${shortStats.recordedSteps} steps, Bass RMS ${shortRun.bassRmsPeak.toFixed(3)}, ` +
  `worst/event: ${shortRun.worst.fmMessages}/${BOUND.fmMessages} msgs, ${shortRun.worst.fmBytes}/${BOUND.fmBytes} B, ` +
  `${shortRun.worst.kitHits}/${BOUND.kitHits} hits, drawCalls full=${shortRun.worst.drawCallsFull}/${BOUND.drawCallsFull} motion=${shortRun.worst.drawCallsMotion}/${BOUND.drawCallsMotion}.`
);
