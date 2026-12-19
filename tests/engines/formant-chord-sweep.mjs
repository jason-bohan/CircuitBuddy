import assert from "node:assert/strict";
import test from "node:test";
import {engineSlots} from "../../web/engine-slots.js";
import {formantLive} from "../../web/formant-live.js";
import {blankPhrase} from "../../web/jacquard-take.js";

const cb = [240, 125, 67, 66];
const card = [240, 0, 32, 41, 0, 96, 16, 11];
const formantSlot = 3; // 0-based index 3 = Track 4
const formantChannel = 4; // native Track 8 MIDI channel 5 (0-based 4)

function makeFormantReply() {
  const reply = Array(253).fill(0);
  const b = Buffer.alloc(48);
  reply.splice(0, 11, ...card, 69, 5, 29);
  reply[151] = 6;
  reply[154] = 3;
  reply[241] = 1;
  reply[252] = 247;
  b.write("EOP1");
  b[8] = 1;
  b[9] = 6;
  b[16] = 1;
  b[17] = 6;
  b.writeUInt32LE(0xe5973c87, 12);
  b.writeUInt32LE(0xe5973c87, 20);
  b.write("formant", 40);
  for (let i = 0; i < 12; i++) {
    const w = b.readUInt32LE(4 * i);
    for (let j = 0; j < 5; j++) {
      reply[11 + 5 * i + j] = (w >>> (28 - 7 * j)) & 127;
    }
  }
  return reply;
}

function setupHarness({arpCapable = true} = {}) {
  const toFM = [];
  const toCR = [];
  const reports = [];
  const stored = new Map();
  const arpNoteCalls = [];
  const noteCalls = [];
  const controlCalls = [];
  let leaveCalls = 0;

  let rack;
  const live = formantLive(
    m => toFM.push([...m]),
    m => toCR.push([...m]),
    (slot, cc, value, previous) => rack.hostedControl(slot, cc, value, previous),
    s => reports.push(s),
  );

  const hosted = {
    available: () => live.available(),
    focus: index => live.focus(index),
    leave: () => {
      leaveCalls++;
      live.leave();
    },
    note: (pitch, vel) => {
      noteCalls.push([pitch, vel]);
      live.note(pitch, vel);
    },
    control: (cc, value) => {
      controlCalls.push([cc, value]);
      live.control(cc, value);
    },
    enableLiveArp: () => live.enableLiveArp(),
    arpNote: (index, pitch, vel) => {
      arpNoteCalls.push([index, pitch, vel]);
      live.arpNote(index, pitch, vel);
    },
  };

  rack = engineSlots({
    storage: {
      getItem: k => stored.get(k) ?? null,
      setItem: (k, v) => stored.set(k, v),
    },
    fm: {send: m => toFM.push([...m])},
    report: s => reports.push(s),
    lengthMode: () => "fixed",
    kit: {
      binding: () => ({pack: 1, project: 0}),
      showKit() {},
      drumNote() {},
    },
    hosted,
  });

  live.bind({pack: 1, channel: formantChannel, preset: 7, morph: 32, attack: 64});
  live.fm([...cb, 106, 1, 247]);
  live.rhythm(makeFormantReply());
  assert.equal(live.available(), true);

  const saved = Array(8).fill(null);
  saved[1] = {type: 2, patch: [32, 1, 70]};
  saved[formantSlot] = {type: 8, phrase: blankPhrase()};
  saved[4] = {type: 7, patch: [1, 0], phrase: blankPhrase()};
  rack.restore(saved);

  if (arpCapable) {
    rack.receiveFM([...cb, 109, 127, 1, 247]);
  }
  rack.receiveCR([175, 119, 8 + formantSlot]);

  const ticks = count => {
    for (let i = 0; i < count; i++) rack.receiveCR([248]);
  };

  return {
    rack,
    live,
    toFM,
    toCR,
    reports,
    stored,
    arpNoteCalls,
    noteCalls,
    controlCalls,
    leaveCount: () => leaveCalls,
    ticks,
  };
}

test("Formant split-keyboard chord + hostedControl vowel sweep routes arpNote and replays", () => {
  const h = setupHarness({arpCapable: true});
  const {rack, toFM, toCR, arpNoteCalls, noteCalls, controlCalls, ticks} = h;

  // Arm and start recording on Formant slot 3.
  rack.receiveCR([175, 109, 1]);
  rack.receiveCR([250]);
  ticks(1);

  toFM.length = 0;
  toCR.length = 0;
  arpNoteCalls.length = 0;

  // Hold a 3-note chord on the split keyboard (at fmOctave=2, key -> pitch = key + 5).
  const chordKeys = [
    [24, 29, 90],
    [28, 33, 95],
    [31, 36, 100],
  ];
  for (const [key, pitch, vel] of chordKeys) {
    rack.receiveCR([165, key, vel]);
    assert.deepEqual(
      toFM.findLast(m => m[4] === 109),
      [...cb, 109, formantSlot, 8, pitch, vel, 247],
      `split key ${key} routes chord voice ${pitch} to FM-1 arp`,
    );
    // Echo the addressed note back from FM-1 to exercise hosted.arpNote routing.
    rack.receiveFM([...cb, 109, formantSlot, 8, pitch, vel, 247]);
  }

  assert.deepEqual(
    arpNoteCalls,
    chordKeys.map(([, pitch, vel]) => [formantSlot, pitch, vel]),
  );
  assert.deepEqual(
    toCR.filter(m => m[0] === 144 + formantChannel),
    chordKeys.map(([, pitch, vel]) => [144 + formantChannel, pitch, vel]),
  );

  // Addressed notes for a different slot must not reach hosted.arpNote or CR.
  const beforeWrongSlot = arpNoteCalls.length;
  const crBeforeWrongSlot = toCR.length;
  rack.receiveFM([...cb, 109, 4, 8, 60, 100, 247]);
  assert.equal(arpNoteCalls.length, beforeWrongSlot);
  assert.equal(toCR.length, crBeforeWrongSlot);

  // Sweep vowel morph via hostedControl(index, 22, value, previous) while holding the chord.
  ticks(6);
  rack.hostedControl(formantSlot, 22, 80, 64);
  ticks(6);
  rack.hostedControl(formantSlot, 22, 108, 80);
  ticks(6);
  rack.hostedControl(formantSlot, 22, 24, 108);

  // Unselected/non-Formant slot must ignore hostedControl.
  rack.hostedControl(4, 22, 99, 64);

  // Release the chord on the split keyboard and echo note-offs from FM-1.
  const offStart = toCR.length;
  for (const [key, pitch] of chordKeys) {
    rack.receiveCR([165, key, 0]);
    assert.deepEqual(toFM.findLast(m => m[4] === 109), [...cb, 109, formantSlot, 8, pitch, 0, 247]);
    rack.receiveFM([...cb, 109, formantSlot, 8, pitch, 0, 247]);
  }
  assert.deepEqual(
    toCR.slice(offStart).filter(m => m[0] === 128 + formantChannel),
    chordKeys.map(([, pitch]) => [128 + formantChannel, pitch, 0]),
  );

  // Finish recording and stop transport.
  rack.receiveCR([175, 109, 1]);
  rack.receiveCR([252]);

  const snap = rack.snapshot();
  assert.deepEqual(
    snap[formantSlot].phrase.notes[0]
      ? [snap[formantSlot].phrase.notes[0].pitch, ...snap[formantSlot].phrase.chords[0].map(n => n.pitch)]
      : [],
    [29, 33, 36],
  );
  assert.equal(snap[formantSlot].phrase.automation[0][24], 64);
  assert.equal(snap[formantSlot].phrase.automation[6][24], 80);
  assert.equal(snap[formantSlot].phrase.automation[12][24], 108);
  assert.equal(snap[formantSlot].phrase.automation[18][24], 24);
  assert.deepEqual(snap[4].phrase.automation, {});

  // Replay the recorded chord + vowel sweep and verify CR receives all 3 voices and CC22 sweep.
  toCR.length = 0;
  noteCalls.length = 0;
  controlCalls.length = 0;
  rack.receiveCR([250]);
  ticks(25);
  rack.receiveCR([252]);

  assert.deepEqual(
    noteCalls.filter(([, vel]) => vel > 0).map(([pitch]) => pitch),
    [29, 33, 36],
  );
  assert.deepEqual(
    controlCalls,
    [
      [22, 64],
      [22, 80],
      [22, 108],
      [22, 24],
    ],
  );
  assert.deepEqual(
    toCR.filter(m => m[0] === 176 + formantChannel && m[1] === 22).map(m => m[2]),
    [64, 80, 108, 24],
  );

  rack.stop();
});

test("Formant split-keyboard chord routes directly without arpCapable", () => {
  const {rack, toCR, noteCalls} = setupHarness({arpCapable: false});
  toCR.length = 0;
  noteCalls.length = 0;

  rack.receiveCR([165, 36, 84]); // pitch 41
  rack.receiveCR([165, 40, 88]); // pitch 45
  rack.receiveCR([165, 43, 92]); // pitch 48

  assert.deepEqual(noteCalls, [
    [41, 84],
    [45, 88],
    [48, 92],
  ]);
  assert.deepEqual(toCR, [
    [144 + formantChannel, 41, 84],
    [144 + formantChannel, 45, 88],
    [144 + formantChannel, 48, 92],
  ]);

  // Releasing one chord tone only releases that pitch.
  rack.receiveCR([165, 40, 0]);
  assert.deepEqual(toCR.at(-1), [128 + formantChannel, 45, 0]);

  rack.stop();
  assert.deepEqual(
    toCR.filter(m => m[0] === 128 + formantChannel),
    [
      [128 + formantChannel, 45, 0],
      [128 + formantChannel, 41, 0],
      [128 + formantChannel, 48, 0],
    ],
  );
});

test("Held Formant chord + vowel sweep releases cleanly on panic and stop", () => {
  const {rack, toFM, toCR, leaveCount} = setupHarness({arpCapable: true});

  const holdChord = () => {
    const voices = [
      [24, 29, 92],
      [28, 33, 96],
      [31, 36, 104],
    ];
    for (const [key, pitch, vel] of voices) {
      rack.receiveCR([165, key, vel]);
      rack.receiveFM([...cb, 109, formantSlot, 8, pitch, vel, 247]);
    }
    return voices;
  };

  // 1. Panic while holding a chord and sweeping vowel morph.
  const firstChord = holdChord();
  rack.hostedControl(formantSlot, 22, 110, 64);

  toFM.length = 0;
  toCR.length = 0;
  const leavesBeforePanic = leaveCount();

  rack.panic();

  assert.equal(leaveCount(), leavesBeforePanic + 1);
  assert.deepEqual(
    toCR.filter(m => m[0] === 128 + formantChannel),
    firstChord.map(([, pitch]) => [128 + formantChannel, pitch, 0]),
    "panic releases every held Formant chord voice on Circuit Rhythm",
  );
  assert.deepEqual(
    toFM.filter(m => m[4] === 109),
    firstChord.map(([, pitch]) => [...cb, 109, formantSlot, 8, pitch, 0, 247]),
    "panic releases every held split-keyboard pitch on FM-1",
  );
  assert.equal(
    toFM.filter(m => m.length === 3 && m[1] === 123 && m[2] === 0).length,
    16,
    "panic sends All Notes Off on all 16 channels",
  );
  assert.ok(
    toFM.some(m => m[4] === 104 && m[5] === 2),
    "panic closes the Formant live screen",
  );

  // Releasing the physical split-keyboard keys after panic must not emit duplicate note-offs.
  const fmAfterPanic = toFM.length;
  const crAfterPanic = toCR.length;
  for (const [key] of firstChord) rack.receiveCR([165, key, 0]);
  assert.equal(toFM.length, fmAfterPanic);
  assert.equal(toCR.length, crAfterPanic);

  // 2. MIDI CC 123 All Notes Off also triggers clean panic release.
  rack.receiveCR([175, 119, 8 + formantSlot]);
  const secondChord = holdChord();
  toFM.length = 0;
  toCR.length = 0;
  rack.receiveCR([176, 123, 0]);
  assert.deepEqual(
    toCR.filter(m => m[0] === 128 + formantChannel),
    secondChord.map(([, pitch]) => [128 + formantChannel, pitch, 0]),
  );
  assert.deepEqual(
    toFM.filter(m => m[4] === 109),
    secondChord.map(([, pitch]) => [...cb, 109, formantSlot, 8, pitch, 0, 247]),
  );

  // 3. Clean release on stop() while holding a chord and sweeping vowel morph.
  rack.receiveCR([175, 119, 8 + formantSlot]);
  const thirdChord = holdChord();
  rack.hostedControl(formantSlot, 22, 42, 110);

  toFM.length = 0;
  toCR.length = 0;
  const leavesBeforeStop = leaveCount();

  rack.stop();

  assert.equal(leaveCount(), leavesBeforeStop + 1);
  assert.deepEqual(
    toCR.filter(m => m[0] === 128 + formantChannel),
    thirdChord.map(([, pitch]) => [128 + formantChannel, pitch, 0]),
    "stop releases every held Formant chord voice on Circuit Rhythm",
  );
  assert.deepEqual(
    toFM.filter(m => m[4] === 109),
    thirdChord.map(([, pitch]) => [...cb, 109, formantSlot, 8, pitch, 0, 247]),
    "stop releases every held split-keyboard pitch on FM-1",
  );
});
