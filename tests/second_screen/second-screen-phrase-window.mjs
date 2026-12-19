import assert from "node:assert/strict";
import {createState, receive, MSG} from "../../web/logical-state.js";

const labels = [], boxes = [], nodes = new Map();
const context = {
  setTransform() {}, beginPath() {}, fill() {},
  measureText(value) { return {width: value.length * 8}; },
  fillText(value, x, y) { labels.push({value, x, y, color: this.fillStyle}); },
  roundRect(x, y, w, h, radius) { boxes.push({x, y, w, h, radius, color: this.fillStyle}); },
};
globalThis.document = {
  fonts: {ready: Promise.resolve()},
  getElementById(id) {
    if (!nodes.has(id)) nodes.set(id, {
      getContext: () => context, clientWidth: 844, clientHeight: 390, addEventListener() {},
    });
    return nodes.get(id);
  },
};
globalThis.requestAnimationFrame = callback => callback();
globalThis.addEventListener = () => {};
globalThis.devicePixelRatio = 1;
const {replay} = await import("../../web/second-screen.js");

const state = createState();
function send(cmd, ...data) {
  assert.equal(receive(state, Uint8Array.of(240, 125, 70, 83, cmd, ...data, 247)), 1);
}
const u14 = n => [n & 127, n >> 7];
const note = (start, length, pitch) => [...u14(start), ...u14(length), pitch, 110, 1];
function frame(bar, step = 0, tick = 0, bank = 0) {
  send(MSG.TRANSPORT, Number(bar > 0), bar, step, tick, ...u14(1000), 0, ...u14(bank), 0);
  labels.length = boxes.length = 0;
  replay(state);
  return {
    bars: labels.filter(label => /^\d+$/.test(label.value)).map(label => Number(label.value)),
    beats: boxes.filter(box => box.color === "#162128"),
    notes: boxes.filter(box => box.radius === 2 && box.y >= 56 && box.y < 286),
    attacks: boxes.filter(box => box.radius === 1 && box.color === "#f0f4f6"),
    cursor: boxes.find(box => box.y === 52 && box.h === 238),
  };
}
send(MSG.HELLO, 1, 0);
send(MSG.PAGE, 10, 4, 4, 1, 0);
send(MSG.PHRASE, 4, 16, 7, ...note(756, 48, 60));
send(MSG.PHRASE, 4, 16, 8, ...note(792, 42, 64));

const left = 96, right = 788, bw = (right - left) / 8;
const outgoing = frame(8, 15, 48);
assert.deepEqual(outgoing.bars, [1, 2, 3, 4, 5, 6, 7, 8]);
assert.equal(outgoing.beats.length, 24);
assert.equal(outgoing.beats[0].x, left + bw / 4);
assert.equal(outgoing.cursor.x, left + (7 + 15 / 16 + 48 / 1536) * bw);
assert.equal(outgoing.notes.length, 1, "bar 9 onset is offscreen");
assert.equal(outgoing.attacks.length, 1);
assert.equal(outgoing.notes[0].x, right - bw / 8);
assert.ok(outgoing.notes[0].x + outgoing.notes[0].w <= right);

const incoming = frame(9, 4);
assert.deepEqual(incoming.bars, [9, 10, 11, 12, 13, 14, 15, 16]);
assert.equal(incoming.cursor.x, left + bw / 4);
assert.ok(labels.some(label => label.value === "C4"));
assert.ok(labels.some(label => label.value === "BAR 9 / 16"));
assert.equal(incoming.notes.length, 2);
assert.equal(incoming.notes[0].x, left);
assert.ok(Math.abs(incoming.notes[0].w - bw * 36 / 96) <= 1, "only the remaining gate is visible");
assert.deepEqual(incoming.attacks.map(box => box.x), [left + bw / 4], "only the new onset flashes white");
assert.deepEqual(frame(9, 0, 0, 1).bars, [73, 74, 75, 76, 77, 78, 79, 80]);
assert.deepEqual(frame(17).bars, outgoing.bars, "transport wraps through the phrase");
const stopped = frame(0);
assert.deepEqual(stopped.bars, outgoing.bars);
assert.equal(stopped.cursor, undefined);

send(MSG.PHRASE, 4, 2, 0, ...note(0, 12, 60));
const short = frame(2);
assert.deepEqual(short.bars, [1, 2]);
assert.equal(short.beats.length, 6);
assert.equal(short.cursor.x, (left + right) / 2, "short phrases use the full width");
send(MSG.PHRASE, 4, 10, 9, ...note(950, 48, 60));
const last = frame(10);
assert.deepEqual(last.bars, [9, 10]);
assert.equal(last.cursor.x, left + bw);
assert.ok(last.notes[0].x + last.notes[0].w <= left + bw * 2, "no gate extends past the final bar");
console.log("Extended phrase roll: eight-bar windows, gate continuations, beat and pitch labels, wrap and stop.");
