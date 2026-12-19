import assert from "node:assert/strict";
import test from "node:test";
import {createState, receive, MSG} from "../../web/logical-state.js";

const u14 = v => [v & 127, (v >> 7) & 127];
const frame = (cmd, ...payload) => Uint8Array.of(240, 125, 70, 83, cmd, ...payload, 247);

function setupSecondScreen() {
  const nodes = new Map(), labels = [], rects = [];
  const canvas = new Proxy({
    fillText(value) { labels.push(value); },
    roundRect(x, y, w, h, r) { rects.push([x, y, w, h, r]); },
    setTransform() {},
    measureText(value) { return {width: value.length * 8}; },
  }, {get(target, key) { return target[key] ?? (() => {}); }});

  globalThis.document = {
    fonts: {ready: Promise.resolve()},
    getElementById(id) {
      if (!nodes.has(id)) {
        nodes.set(id, {
          getContext: () => canvas,
          clientWidth: 844,
          clientHeight: 390,
          dataset: {},
          addEventListener(type, handler) { this[type] = handler; },
          setAttribute() {},
        });
      }
      return nodes.get(id);
    },
  };
  globalThis.requestAnimationFrame = cb => cb();
  globalThis.devicePixelRatio = 1;
  globalThis.addEventListener = () => {};
  globalThis.matchMedia = () => ({matches: false, addEventListener() {}});
  globalThis.ResizeObserver = class { observe() {} };
  globalThis.performance = {now: () => 1000};
  globalThis.setInterval = () => 1;
  globalThis.clearInterval = () => {};

  const input = {name: "FM-1", state: "connected"};
  const output = {name: "FM-1", state: "connected", send() {}};
  Object.defineProperty(globalThis, "navigator", {
    value: {requestMIDIAccess: async () => ({inputs: [input], outputs: [output]})},
    configurable: true,
  });

  return {nodes, labels, rects, input};
}

test("KNOBS, VIEW, CURSOR, and STATUS process ahead of remaining PEAKS chunks without losing waveform", async () => {
  const {nodes, labels, input} = setupSecondScreen();
  await import("../../web/second-screen.js");
  await nodes.get("connect").click();

  const send = (cmd, ...payload) => input.onmidimessage({data: frame(cmd, ...payload)});
  const s = createState();
  const feed = (cmd, ...payload) => {
    const pkt = frame(cmd, ...payload);
    send(cmd, ...payload);
    assert.ok(receive(s, pkt));
  };

  // HELLO + PAGE (CB_DRUM = 8, track = 1, engine = 1, rev = 1) + initial STATUS baseline
  feed(MSG.HELLO, 1, 1);
  feed(MSG.PAGE, 8, 1, 1, ...u14(1));
  feed(MSG.VIEW, ...u14(0), ...u14(16383));
  feed(MSG.STATUS, 12, ...u14(0), 0, 0);

  // Build 100 peak bins (5 x 20-bin PEAKS fragments).
  const expectedPeaks = Array.from({length: 100}, (_, i) => [10 + (i % 30), 70 + (i % 50)]);
  const sendPeaksChunk = at => {
    const payload = [at];
    for (let i = 0; i < 20; i++) payload.push(expectedPeaks[at + i][0], expectedPeaks[at + i][1]);
    feed(MSG.PEAKS, ...payload);
  };

  // First test: KNOBS, CURSOR, and STATUS arrive ahead of remaining PEAKS chunks without losing waveform.
  sendPeaksChunk(0);
  sendPeaksChunk(20);
  assert.equal(s.peaks.length, 40);

  // Interleave KNOBS, CURSOR, and STATUS ahead of remaining PEAKS chunks.
  labels.length = 0;
  feed(MSG.KNOBS, 7, 42, ...u14(1234), 8, 99, ...u14(4567));
  feed(MSG.CURSOR, ...u14(2468));
  feed(MSG.STATUS, 37, ...u14(2), 0, 0);

  assert.deepEqual(s.k1, [7, 42, 1234]);
  assert.deepEqual(s.k2, [8, 99, 4567]);
  assert.equal(s.cursor, 2468);
  assert.equal(s.cpu_pct, 37);
  assert.equal(s.xruns, 2);
  assert.equal(s.peaks.length, 40, "remaining PEAKS chunks have not arrived yet");
  assert.equal(nodes.get("loadStats").textContent, "FM-1 load 37% · Max reported 37% · Dropouts +2");
  assert.ok(labels.includes("FM-1 37 % · 2 dropouts"));

  // Deliver remaining 3 PEAKS chunks and verify complete, uncorrupted waveform snapshot.
  sendPeaksChunk(40);
  sendPeaksChunk(60);
  sendPeaksChunk(80);
  assert.equal(s.peaks.length, 100);
  assert.deepEqual(s.peaks, expectedPeaks);

  // VIEW (zoom) arrives ahead of new TITLE/PEAKS and resets peaks for the new zoomed waveform.
  feed(MSG.VIEW, ...u14(500), ...u14(12000));
  assert.deepEqual(s.view, [500, 12000]);
  assert.equal(s.peaks.length, 0);
  for (let at = 0; at < 100; at += 20) sendPeaksChunk(at);
  assert.equal(s.peaks.length, 100);
  assert.deepEqual(s.peaks, expectedPeaks);
});

test("KNOBS and STATUS process ahead of remaining PHRASE chunks without losing notes", () => {
  const s = createState();
  const feed = (cmd, ...payload) => assert.ok(receive(s, frame(cmd, ...payload)));

  feed(MSG.HELLO, 1, 0);
  feed(MSG.PAGE, 10, 3, 2, ...u14(2)); // CB_ROLL = 10

  // 21 notes across 3 x 7-note PHRASE fragments.
  const expectedNotes = Array.from({length: 21}, (_, i) => ({
    start: i * 4,
    length: 2 + (i % 3),
    pitch: 48 + (i % 24),
    velocity: 100,
    flags: i % 2,
  }));
  const sendPhraseChunk = (at, cont) => {
    const payload = [3, 8, (0 | (cont ? 64 : 0))];
    for (let i = 0; i < 7; i++) {
      const n = expectedNotes[at + i];
      payload.push(...u14(n.start), ...u14(n.length), n.pitch, n.velocity, n.flags);
    }
    feed(MSG.PHRASE, ...payload);
  };

  // First PHRASE chunk arrives.
  sendPhraseChunk(0, false);
  assert.equal(s.notes.length, 7);

  // Interleave KNOBS and STATUS ahead of remaining PHRASE chunks.
  feed(MSG.KNOBS, 9, 64, ...u14(64), 5, 80, ...u14(80));
  feed(MSG.STATUS, 29, ...u14(1), 0, 0);
  assert.deepEqual(s.k1, [9, 64, 64]);
  assert.deepEqual(s.k2, [5, 80, 80]);
  assert.equal(s.cpu_pct, 29);
  assert.equal(s.xruns, 1);
  assert.equal(s.notes.length, 7);

  // Remaining PHRASE continuation chunks arrive and complete the bar without loss.
  sendPhraseChunk(7, true);
  sendPhraseChunk(14, true);
  assert.equal(s.notes.length, 21);
  assert.deepEqual(s.notes, expectedNotes.map(n => [n.start, n.length, n.pitch, n.velocity, n.flags]));
});
