// Slice 8 control priority (docs/DISPLAY_FEEDBACK.md):
// CB_ROLL K1/K2 Gate & Vel, Jump CR, and Mixer live trim messages go out ahead
// of in-flight bulk waveform (33/34/35) and bulk track PCM (78/79) transfers,
// and the interrupted bulk transfers still complete cleanly. Jump CR (#504)
// goes to the Rhythm only: it asks Buddy Grid for its state, never moves the FM-1 roll.
import assert from "node:assert/strict";
import test, {mock} from "node:test";
import * as clips from "../../web/rhythm-sample.js";
import {encodeClip} from "../../web/take-save.js";
import {blankPhrase} from "../../web/jacquard-take.js";
import {engineSlots} from "../../web/engine-slots.js";

const header = [240, 125, 67, 66];
const rate = 22050;

function makeWav(count) {
  const wav = Buffer.alloc(44 + 2 * count);
  wav.write("RIFF");
  wav.writeUInt32LE(wav.length - 8, 4);
  wav.write("WAVEfmt ", 8);
  wav.writeUInt32LE(16, 16);
  wav.writeUInt16LE(1, 20);
  wav.writeUInt16LE(1, 22);
  wav.writeUInt32LE(rate, 24);
  wav.writeUInt32LE(rate * 2, 28);
  wav.writeUInt16LE(2, 32);
  wav.writeUInt16LE(16, 34);
  wav.write("data", 36);
  wav.writeUInt32LE(2 * count, 40);
  for (let i = 0; i < count; i++) wav.writeInt16LE((i * 197) % 16000, 44 + 2 * i);
  return wav;
}

const project = new Uint8Array(0x29484);
project.set(new TextEncoder().encode("RUSE"));
const wav = makeWav(640); // 640 samples at 22050 Hz -> 4 x 160-sample cmd 34 chunks

mock.module("../../web/rhythm-sample.js", {
  exports: {
    ...clips,
    rhythmDirectory: async () => [{id: 0, name: "Loop.wav"}],
    fetchRhythmProject: async () => project,
    fetchRhythmSample: async () => wav,
  },
});

globalThis.OfflineAudioContext = class {
  constructor(channels, frames, hz) { this.frames = frames; this.hz = hz; }
  createBufferSource() { return {connect() {}, start() {}}; }
  createBuffer(channels, frames) {
    const data = new Float32Array(frames);
    return (this.buffer = {getChannelData: () => data});
  }
  async startRendering() { return this.buffer; }
};

const {connectBridge} = await import("../../web/fm1-bridge.js");

const settle = () => new Promise(resolve => setImmediate(resolve));
// Buddy Grid's status query (jacquard-record.js): F0 00 20 29 00 60 7F F7.
const isGridQuery = m => [240, 0, 32, 41, 0, 96, 127, 247].every((b, i) => m[i] === b) && m.length === 8;
const emit = (target, data) => target.dispatchEvent(new MessageEvent("midimessage", {data: Uint8Array.from(data)}));

function setupRig(extraStorage = []) {
  const port = name => Object.assign(new EventTarget(), {name, state: "connected", open: async () => {}});
  const input = port("CircuitBuddy FM-1");
  const rhythmIn = port("Circuit Rhythm");
  const sent = [];
  const rhythmSent = [];
  const channels = [];
  let onSend = () => {};

  const fmOut = {
    name: input.name,
    state: "connected",
    open: async () => {},
    send: d => {
      const msg = Array.from(d);
      sent.push(msg);
      onSend(msg);
    },
  };
  const settings = new Uint8Array(27);
  settings.set([240, 0, 32, 41, 1, 99, 9, 0, 1, 2, 3, 4, 5, 6, 7]);
  settings[25] = 7;
  settings[26] = 247;
  const rhythmOut = {
    name: rhythmIn.name,
    state: "connected",
    send: d => { rhythmSent.push(Array.from(d)); if (d[6] === 73) emit(rhythmIn, settings); },
  };
  const access = Object.assign(new EventTarget(), {inputs: [input, rhythmIn], outputs: [fmOut, rhythmOut]});
  Object.defineProperty(globalThis, "navigator", {value: {requestMIDIAccess: async () => access, locks: {request: (_, f) => f()}}, configurable: true});
  globalThis.BroadcastChannel = class {
    constructor() { channels.push(this); }
    postMessage() {}
    close() {}
  };
  const drafts = new Map([
    ["circuitbuddy.rhythm.followProject", JSON.stringify({pack: 7, project: 5})],
    ...extraStorage,
  ]);
  globalThis.localStorage = {
    getItem: k => drafts.get(k) ?? null,
    setItem: (k, v) => drafts.set(k, v),
    removeItem: k => drafts.delete(k),
  };

  return {
    input, rhythmIn, sent, rhythmSent, channels,
    setOnSend(fn) { onSend = fn; },
    async connect() {
      let kit;
      const close = await connectBridge(() => {},undefined,undefined,k=>{kit=k;});
      await settle();
      await kit.follow(7,5);
      return close;
    },
  };
}

test("CB_ROLL K1/K2 Gate & Vel, Jump CR, and Mixer live trim jump ahead of bulk waveform transfer", async () => {
  const rig = setupRig();
  let holdChunkAck = true;
  const heldAcks = [];

  rig.setOnSend(msg => {
    if (msg[0] === 240 && msg[4] === 33) {
      queueMicrotask(() => emit(rig.input, [...header, 17, ...msg.slice(5, 9), 247]));
    } else if (msg[0] === 240 && (msg[4] === 34 || msg[4] === 35)) {
      const ack = [...header, 17, ...msg.slice(5, 9), 247];
      if (holdChunkAck) heldAcks.push(ack);
      else queueMicrotask(() => emit(rig.input, ack));
    }
  });

  const close = await rig.connect();
  try {
    // Select Track 3 (slot 2) and assign Bass (kind 4), then add and focus a note at step 2, pitch 60.
    emit(rig.rhythmIn, [175, 119, 10]);
    emit(rig.input, [...header, 66, 2, 4, 247]);
    emit(rig.rhythmIn, [173, 104, 60]);
    emit(rig.rhythmIn, [171, 60, 3]);
    emit(rig.rhythmIn, [170, 60, 3]);

    // Open Buddy Mixer and supply initial level snapshot so BroadcastChannel trims are active.
    emit(rig.input, [...header, 107, 4, 1, 247]);
    emit(rig.input, [...header, 107, 7, 1, 2, 4, 80, 90, 0, 0, 247]);

    // Start bulk waveform transfer (cmd 16, kind 2 -> cmd 33 + 4x cmd 34 + cmd 35).
    emit(rig.input, [...header, 16, 9, 0, 2, 7, 0, 247]);
    await settle();
    assert.equal(heldAcks.length, 1, "bulk waveform transfer paused on first cmd 34 chunk ACK");

    const mark = rig.sent.length;

    // 1. Mixer live trim (both Rhythm knob and BroadcastChannel trim)
    emit(rig.rhythmIn, [175, 82, 68]);
    rig.channels[0].onmessage?.({data: {kind: "buddy-mixer-trim", slot: 2, level: 55}});

    // 2. CB_ROLL K1/K2 Gate & Vel (both FM-1 SysEx 89 and CR 168/167)
    emit(rig.input, [...header, 89, 2, 2, 60, 1, 68, 247]); // K1 Gate +4
    emit(rig.input, [...header, 89, 2, 2, 60, 2, 54, 247]); // K2 Vel -10
    emit(rig.rhythmIn, [168, 60, 66]); // CR Gate +2
    emit(rig.rhythmIn, [167, 60, 66]); // CR Vel +2

    // 3. Jump CR
    emit(rig.rhythmIn, [173, 108, 1]);

    const burst = rig.sent.slice(mark);
    assert.ok(burst.some(m => m[4] === 107 && m[5] === 3 && m[6] === 2 && m[7] === 68), "Rhythm Mixer trim sent ahead of bulk waveform");
    assert.ok(burst.some(m => m[4] === 107 && m[5] === 3 && m[6] === 2 && m[7] === 39), "BroadcastChannel Mixer trim sent ahead of bulk waveform");
    assert.ok(burst.some(m => m[4] === 86 && m[5] === 2 && m[6] === 2 && m[7] === 60 && m[10] === 88), "CB_ROLL K1/K2 Gate & Vel update (86) sent ahead of bulk waveform");
    assert.ok(burst.some(m => m[4] === 64), "CB_ROLL geometry (64) sent ahead of bulk waveform");
    assert.ok(!burst.some(m => m[0] === 173 && (m[1] === 105 || (m[1] === 104 && m[2] === 59))), "Jump CR leaves the FM-1 roll's page and base");
    await settle();
    assert.ok(rig.rhythmSent.some(isGridQuery), "Jump CR asks Buddy Grid for its state ahead of bulk waveform");
    assert.equal(burst.filter(m => m[0] === 240 && (m[4] === 34 || m[4] === 35)).length, 0, "no further bulk waveform chunks sent before controls");

    // Release remaining ACKs and confirm the bulk waveform transfer completes.
    holdChunkAck = false;
    while (heldAcks.length) emit(rig.input, heldAcks.shift());
    await settle();
    assert.equal(rig.sent.filter(m => m[0] === 240 && m[4] === 34).length, 4, "all 4 bulk waveform chunks delivered");
    assert.ok(rig.sent.some(m => m[0] === 240 && m[4] === 35), "bulk waveform completion (35) delivered");
  } finally {
    close();
  }
});

test("CB_ROLL K1/K2 Gate & Vel, Jump CR, and Mixer live trim jump ahead of bulk track PCM transfer", async () => {
  const pcm = Int16Array.from({length: 400}, (_, i) => (i % 100) * 100);
  const p = blankPhrase();
  p.notes[4] = {pitch: 64, velocity: 96, gate: 18};
  const savedSlots = [
    null,
    {type: 2, patch: [32, 1, 70]},
    {type: 4, patch: [50, 20, 0, 0, 80, 52, 96, 24, 0, 64], phrase: p},
    {type: 3, phrase: blankPhrase(), clip: encodeClip(pcm)},
  ];
  const rig = setupRig([
    ["CircuitBuddy.Slots.7.5", JSON.stringify(savedSlots)],
  ]);

  let holdPcmAck = true;
  const heldPcmAcks = [];
  rig.setOnSend(msg => {
    if (msg[0] === 240 && msg[4] === 78) {
      const seq = msg[8] | (msg[9] << 7);
      const ack = [...header, 79, ...msg.slice(5, 10), 1, 247];
      if (seq === 0 || !holdPcmAck) queueMicrotask(() => emit(rig.input, ack));
      else heldPcmAcks.push(ack);
    }
  });

  const close = await rig.connect();
  try {
    await settle();
    assert.equal(heldPcmAcks.length, 1, "bulk track PCM transfer paused on first cmd 78 data chunk ACK");

    // Select Track 3 (slot 2, Bass), focus note at step 4 pitch 64, open Mixer.
    emit(rig.rhythmIn, [175, 119, 10]);
    emit(rig.input, [...header, 90, 2, 4, 247]);
    emit(rig.input, [...header, 107, 4, 1, 247]);

    const mark = rig.sent.length;
    emit(rig.rhythmIn, [175, 82, 70]); // Mixer live trim
    emit(rig.input, [...header, 89, 2, 4, 64, 1, 68, 247]); // CB_ROLL K1 Gate +4
    emit(rig.input, [...header, 89, 2, 4, 64, 2, 58, 247]); // CB_ROLL K2 Vel -6
    emit(rig.rhythmIn, [173, 108, 1]); // Jump CR

    const burst = rig.sent.slice(mark);
    assert.ok(burst.some(m => m[4] === 107 && m[5] === 3 && m[6] === 2 && m[7] === 70), "Mixer live trim sent ahead of bulk track PCM");
    assert.ok(burst.some(m => m[4] === 86 && m[5] === 2 && m[6] === 4 && m[7] === 64 && m[10] === 90), "CB_ROLL K1/K2 Gate & Vel sent ahead of bulk track PCM");
    assert.ok(!burst.some(m => m[0] === 173 && (m[1] === 105 || (m[1] === 104 && m[2] === 63))), "Jump CR leaves the FM-1 roll's page and base");
    await settle();
    assert.ok(rig.rhythmSent.some(isGridQuery), "Jump CR asks Buddy Grid for its state ahead of bulk track PCM");
    assert.equal(burst.filter(m => m[0] === 240 && m[4] === 78).length, 0, "no further cmd 78 chunks sent before controls");

    holdPcmAck = false;
    while (heldPcmAcks.length) emit(rig.input, heldPcmAcks.shift());
    await settle();
    assert.equal(rig.sent.filter(m => m[0] === 240 && m[4] === 78).length, 4, "all 4 cmd 78 packets (header + 3 chunks) delivered");
  } finally {
    close();
  }
});

test("CB_ROLL K1/K2 Gate & Vel and Jump CR emit synchronously over dense multi-part phrase geometry (cmd 64)", () => {
  const messages = [];
  const jumps = [];
  const draft = new Map();
  const storage = {getItem: k => draft.get(k) ?? null, setItem: (k, v) => draft.set(k, v)};
  const kit = {binding: () => ({pack: 7, project: 5}), showKit() {}, drumNote() {}, selectSlotKit() {}};
  const slots = engineSlots({kit, storage, fm: {send: m => messages.push(m)}, report() {}, onJumpCR: j => jumps.push(j)});

  // Populate 16 steps x 3 notes = 48 segments -> 2 parts of cmd 64.
  const p = blankPhrase();
  for (let step = 0; step < 16; step++) {
    p.notes[step] = {pitch: 48 + step, velocity: 90, gate: 12};
    p.chords[step] = [
      {pitch: 60 + step, velocity: 90, gate: 12},
      {pitch: 72 + step, velocity: 90, gate: 12},
    ];
  }
  slots.restore([null, {type: 2, patch: [32, 1, 70]}, {type: 4, patch: [50, 20, 0, 0, 80, 52, 96, 24, 0, 64], phrase: p}]);
  slots.receiveCR([175, 119, 10]); // Track 3 (slot 2)
  assert.equal(slots.receiveFM([...header, 90, 2, 10, 247]), true);

  messages.length = 0;
  assert.equal(slots.receiveFM([...header, 89, 2, 10, 58, 1, 69, 247]), true); // K1 Gate +5
  assert.equal(slots.receiveFM([...header, 89, 2, 10, 58, 2, 74, 247]), true); // K2 Vel +10
  assert.equal(slots.receiveCR([173, 108, 1]), true); // Jump CR

  assert.equal(slots.snapshot()[2].phrase.notes[10].gate, 17);
  assert.equal(slots.snapshot()[2].phrase.notes[10].velocity, 100);
  assert.equal(messages.filter(m => m[0] === 240 && m[4] === 64).length, 4, "multi-part cmd 64 geometry emitted for each K1/K2 edit");
  assert.ok(messages.some(m => m[0] === 240 && m[4] === 86 && m[6] === 10 && m[7] === 58 && m[10] === 100), "CB_ROLL note detail (86) reflects updated velocity");
  const jump = jumps.at(-1);
  assert.deepEqual({...jump, notes: undefined}, {slot: 2, step: 10, pitch: 58, base: 57, page: 1, notes: undefined});
  // The pads get the voice inside the new window (57-60): 58 at step 10, 60 at step 0.
  assert.deepEqual(jump.notes[10], {pitch: 58, velocity: 100, gate: 17});
  assert.deepEqual(jump.notes[0], {pitch: 60, velocity: 90, gate: 12});
  assert.equal(jump.notes[13], null); // 61, 73 and 85 are all outside the window
  assert.ok(!messages.some(m => m[0] === 173 && (m[1] === 105 || (m[1] === 104 && m[2] === 57))), "the FM-1 roll keeps its window");
  slots.stop();
});
