import test from "node:test";
import assert from "node:assert/strict";
import {mock} from "node:test";
import {createHash} from "node:crypto";
import {readFile} from "node:fs/promises";
import * as files from "../web/rhythm-sample.js";
import {newKit, placePads, hitPacket} from "../web/drum-kit.js";
import {SimulatedRhythm, names, demoSample} from "../web/drum-simulator.js";
import {blankPhrase} from "../web/jacquard-take.js";

const rows = Array.from({length: 16}, (_, id) => ({id, name: names[id] ?? `Sample ${id}`}));
const project = new Uint8Array(0x29484);
project.set(Buffer.from("RUSE"));
project.set(Buffer.from("Acceptance Song\0"), 16);
const projects = new Map([[2, project]]);
const archives = new Map();
const sha = (bytes) => createHash("sha256").update(bytes).digest("hex");
const nativeSize = 0x29484, sampleSlots = 0x28cec;
const stepOf = (track, step) => 0x2e4 + (track - 1) * 0x5140 + step * 8;
const emptyStep = [0, 6, 0, 0, 7, 255, 0, 0];
const nativeHit = (velocity) => [72, 6, 1, velocity, 7, 255, 0, 0];

function nativeFixture() {
  // The authored RUSE v1 subset in tools/afterglow_pack.py, not a card dump.
  const bytes = new Uint8Array(nativeSize);
  bytes.set(Buffer.from("RUSE"));
  const view = new DataView(bytes.buffer);
  [nativeSize, 1, 1].forEach((value, i) => view.setUint32(4 + i * 4, value, true));
  bytes.set(Buffer.from("Legacy Pair\0"), 16);
  bytes.set([120, 50, 3], 0x34);
  for (let track = 1; track <= 8; track++) {
    const i = track - 1, params = 0x28d16 + i * 41;
    bytes[sampleSlots + i] = i;
    bytes[0x28cf4 + i] = 72;
    bytes[0x28d06 + i] = 3;
    bytes[params + 5] = 16;
    bytes.set([64, 0, 127, 64, 0, 0, 127, 0], params + 10);
    bytes[params + 19] = 127;
    bytes.set([100, 64], params + 26);
    for (let pattern = 0; pattern < 8; pattern++) {
      const start = stepOf(track, 0) + pattern * 0xa28;
      for (let step = 0; step < 32; step++) bytes.set(emptyStep, start + step * 8);
      bytes.set([pattern ? 15 : 31, 0, 3, 0], start + 0x100);
      bytes.fill(255, start + 0x128, start + 0xa28);
    }
  }
  bytes[sampleSlots + 2] = 0;  // Native Tracks 1 and 3 share PCM, not sound identity.
  bytes.set(nativeHit(92), stepOf(1, 0));
  bytes.set(nativeHit(74), stepOf(3, 0));
  bytes.set(nativeHit(105), stepOf(3, 20));
  bytes.set(nativeHit(81), stepOf(8, 7)); // Keep native Track 8 in the copied file.
  return bytes;
}

function stagePair(sourceSlot, destination, sourceArrangement) {
  // In-memory rehearsal of copying just this known neutral fixture.
  // Do not use it as a general Rhythm project converter.
  const prefix = `JQ${destination + 1}-`;
  if (projects.has(destination) || rows.some(r => r.name.replace(/^\d+_/, "").toUpperCase().startsWith(prefix)))
    throw Error("Choose a fresh destination for both halves of the copy.");
  const source = projects.get(sourceSlot);
  const copy = source.slice(), slots = structuredClone(sourceArrangement), kit = newKit();
  const phrase = {...blankPhrase(), bars: 2, chords: {}};
  kit.output = "fm1";
  for (const track of [1, 3]) {
    const sound = track - 1;
    kit.sounds[sound] = source[sampleSlots + sound];
    for (let step = 0; step < 32; step++) {
      const at = stepOf(track, step), bytes = source.slice(at, at + 8);
      if (!bytes[2]) continue;
      assert.deepEqual(Array.from(bytes), nativeHit(bytes[3]));
      const hit = {pitch: 48 + sound, velocity: bytes[3], gate: 6};
      if (phrase.notes[step]) (phrase.chords[step] ??= []).push(hit);
      else phrase.notes[step] = hit;
      copy.set(emptyStep, at);
    }
  }
  assert.equal(slots[0], null, "do not replace an existing Buddy drum lane");
  slots[0] = {type: 1, kit, phrase};
  projects.set(destination, copy);
  return slots;
}


// Deliberately stay inside the real FM-1 frame budget, with a long enough
// cymbal to overlap subsequent steps. The FM port receives the actual upload.
const pack0Samples = names.map((_, i) => demoSample(i, 8000).slice(0, i === 15 ? 3072 : 640));
// This routing/overlap fixture is already device-rate. The bridge fidelity test
// exercises conversion of a real 48 kHz source WAV separately.
function wavOf(pcm) {
  const wav = new Uint8Array(44 + pcm.length * 2);
  const view = new DataView(wav.buffer);
  for (const [at, tag] of [[0, "RIFF"], [8, "WAVEfmt "], [36, "data"]]) wav.set(Buffer.from(tag), at);
  view.setUint32(4, wav.length - 8, true);
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, 44100, true);
  view.setUint32(28, 88200, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  view.setUint32(40, pcm.length * 2, true);
  pcm.forEach((sample, i) => view.setInt16(44 + 2 * i, sample, true));
  return wav;
}

mock.module("../web/rhythm-sample.js", {
  exports: {
    ...files,
    rhythmDirectory: async () => rows.slice(),
    fetchRhythmProject: async (_access, _pack, slot) => projects.get(slot)?.slice(),
    saveRhythmTake: async (_access, _pack, name, bytes) => {
      const row = {id: 100 + archives.size, name: `${name}.wav`};
      archives.set(row.id, bytes.slice());
      rows.push(row);
      return row;
    },
    fetchRhythmSample: async (_a, _p, id) => {
      if (archives.has(id)) return archives.get(id).slice();
      return wavOf(pack0Samples[id]);
    },
  },
});

const {decodePhraseWave} = await import("../web/jacquard-live.js");
const {connectBridge} = await import("../web/fm1-bridge.js");

test("acceptance song: Track 1 kit overlap, Bass alongside and cold paired copy", async () => {
  const midi = (name) => Object.assign(new EventTarget(), {name, state: "connected", open: async () => {}});
  const crIn = midi("Circuit Rhythm");
  const fmIn = midi("CircuitBuddy FM-1");
  const emit = (input, msg) => input.dispatchEvent(new MessageEvent("midimessage", {data: Uint8Array.from(msg)}));

  const pack1Samples = [
    Int16Array.from({length: 128}, (_, i) => 2000 + i),
    Int16Array.from({length: 128}, (_, i) => -1500 - i),
  ];
  const module = await WebAssembly.compile(await readFile(new URL("../web/drum-engine.wasm", import.meta.url)));
  const rhythm = new SimulatedRhythm(module, [], 0, 1);
  const uploaded = [];
  let loadNeeded = false;

  const fmPackets = [];
  const drumPackets = [];
  const fmOut = Object.assign(midi(fmIn.name), {send(m) {
    fmPackets.push(Array.from(m));
    if (m[0] !== 240 || m[1] !== 125 || m[2] !== 67 || m[3] !== 66) return;
    // Acknowledge hosted take writes in this simulated FM-1 transport. This
    // validates the bridge transfer, not hardware storage or playback.
    if (m[4] === 78) emit(fmIn, [...m.slice(0, 4), 79, ...m.slice(5, 10), 1, 247]);
    if (m[4] === 55) { uploaded.length = 0; rhythm.clear(); loadNeeded = true; }
    if (m[4] === 56) uploaded[m[6]] = {frames: m[7] + m[8] * 128 + m[9] * 16384, pcm: []};
    if (m[4] === 58) {
      const slot = uploaded[m[6]];
      for (let i = 7; i < m.length - 1; i += 3) {
        const value = m[i] | (m[i + 1] << 7) | (m[i + 2] << 14);
        slot.pcm.push(value < 32768 ? value : value - 65536);
      }
    }
    if (m[4] === 88) {
      if (loadNeeded) {
        for (const slot of uploaded) if (slot) assert.equal(slot.pcm.length, slot.frames);
        rhythm.switchPack(uploaded.map(slot => Int16Array.from(slot.pcm)), m[5], 1);
        loadNeeded = false;
      }
      assert.equal(rhythm.receive(m), true);
    }
  }});
  const settings = [240, 0, 32, 41, 1, 99, 9, 0, 1, 2, 3, 4, 5, 6, 7, ...Array(10).fill(0), 0, 247];
  const crOut = Object.assign(midi(crIn.name), {
    send(m) {
      if (m[4] === 88) {
        drumPackets.push(Array.from(m));
        assert.fail("a Buddy kit hit reached the physical Rhythm renderer");
      } else if (m[6] === 73) {
        emit(crIn, settings);
      } else {
        assert.fail(`Unexpected native track write: ${m}`);
      }
    },
  });

  const access = Object.assign(new EventTarget(), {inputs: [fmIn, crIn], outputs: [fmOut, crOut]});
  navigator.requestMIDIAccess = async () => access;
  const drafts = new Map();
  globalThis.localStorage = {
    getItem: (k) => drafts.get(k),
    setItem: (k, v) => drafts.set(k, v),
    removeItem: (k) => drafts.delete(k),
  };

  let kit;
  let recorder;
  const connect = async (slot = 2) => {
    const disconnect = await connectBridge(() => {}, undefined, undefined, (k) => { kit = k; }, (r) => { recorder = r; });
    await new Promise((r) => setImmediate(r));
    if (!kit.binding()) await kit.follow(0, slot);
    assert.deepEqual(kit.binding(), {pack: 0, project: slot});
    return disconnect;
  };

  let disconnect = await connect();
  let rack = kit.rack;

  // Track 8 (slots[7]) plays Bass alongside; Tracks 2-7 (slots[1..6]) remain free (null).
  const bassPhrase = {
    ...blankPhrase(),
    notes: {0: {pitch: 64, velocity: 96, gate: 80}, 8: {pitch: 67, velocity: 90, gate: 80}},
  };
  const initialSlots = [
    null,
    null, null, null, null, null, null, // Tracks 2-7 free
    {type: 4, patch: [64, 44, 1, 0], phrase: bassPhrase}, // Buddy slot 8: Bass
  ];
  rack.restore(initialSlots);

  // Configure Buddy Track 1 (slots[0]) with Kick(0), Snare(1), Closed hat(2), Open hat(10), Long cymbal(15).
  const k = newKit();
  k.output = "fm1";
  k.shape = 1;
  k.positions = placePads(1, 12);
  k.pads = [0, 1, 2, 10, 15, 4, 5, 6];
  for (let i = 0; i < 16; i++) k.sounds[i] = i;
  rack.setKit(k);
  await kit.syncFmKit();

  // Overlapping acceptance song on Track 1:
  // Step 0: Long cymbal (15) + Kick (0) + Closed hat (2)
  // Step 4: Snare (1) + Open hat (10) while cymbal rings
  // Step 8: Kick (0) + Closed hat (2)
  // Step 12: Snare (1) + Kick (0) + Closed hat (2)
  for (const sound of [15, 0, 2]) rack.toggleKitStep(0, sound);
  for (const sound of [1, 10]) rack.toggleKitStep(4, sound);
  for (const sound of [0, 2]) rack.toggleKitStep(8, sound);
  for (const sound of [1, 0, 2]) rack.toggleKitStep(12, sound);

  const expected = rack.snapshot();
  assert.equal(expected[0].kit.sounds[15], 15);
  assert.equal(expected[0].kit.output, "fm1");
  assert.equal(expected[1]?.phrase, undefined);
  assert.deepEqual(expected.slice(2, 7), [null, null, null, null, null]);
  assert.equal(expected[7].type, 4);

  const runBar = (bars = 1) => {
    const startFm = fmPackets.length;
    const startDrum = drumPackets.length;
    const blocks = [];
    emit(crIn, [250]); // Start
    for (let tick = 0; tick < bars * 96; tick++) {
      emit(crIn, [248]);
      if (tick % 6 === 0) {
        const buf = new Float32Array(128);
        rhythm.render(buf);
        blocks.push(buf);
      }
    }
    return {
      fm: fmPackets.slice(startFm),
      drums: drumPackets.slice(startDrum),
      pcm: blocks,
    };
  };

  // Negotiate v2 drum protocol and run 1 bar of the acceptance song.
  emit(crIn, [240, 125, 67, 66, 89, 2, 247]);
  const lap1 = runBar();

  // Verify Track 1 hits (10 hits across 4 active steps) overlapped in SimulatedRhythm.
  assert.equal(lap1.drums.length, 0);
  assert.equal(lap1.fm.filter(m => m[0] === 240 && m[4] === 88).length, 10);
  assert.ok(rhythm.core.kit_active() >= 3, `Expected overlapping voices, got ${rhythm.core.kit_active()}`);
  // Step 0 mixes Long cymbal (15) + Kick (0) + Closed hat (2) at velocity 96.
  const ref = new SimulatedRhythm(module, pack0Samples, 0, 1);
  for (const sound of [15, 0, 2]) ref.receive(hitPacket(0, sound, 96));
  const refBlock = new Float32Array(128);
  ref.render(refBlock);
  assert.deepEqual(lap1.pcm[0], refBlock);
  assert.ok(lap1.pcm[0].some((v) => v !== 0));

  // Verify Bass/slot 8 (slots[7], type 4 -> bassChannels[5] = ch 15: 0x9F = 159, 0x8F = 143) played alongside while Tracks 2-7 stayed silent.
  assert.ok(lap1.fm.some((m) => m[0] === 159 && m[1] === 64 && m[2] === 96));
  assert.ok(lap1.fm.some((m) => m[0] === 159 && m[1] === 67 && m[2] === 90));
  assert.ok(lap1.fm.some((m) => m[0] === 143 && m[1] === 64));
  assert.equal(
    lap1.fm.some((m) => (m[0] & 0xf0) === 0x90 && (m[0] & 0x0f) !== 15),
    false,
    "Tracks 2-7 must remain free with no note-on output",
  );

  // Stop clears active voices cleanly with no stale tail.
  emit(crIn, [252]);
  rhythm.clear();
  assert.equal(rhythm.core.kit_active(), 0);
  const stopTail = new Float32Array(256);
  rhythm.render(stopTail);
  assert.ok(stopTail.every((v) => v === 0));

  // Save and cold archive reload.
  const original = await recorder.archive();
  assert.ok(archives.has(original.id));
  disconnect();
  drafts.clear();
  rhythm.clear();

  disconnect = await connect();
  rack = kit.rack;
  await recorder.restore();
  await kit.syncFmKit();
  assert.deepEqual(rack.snapshot(), expected);
  assert.equal(rack.snapshot()[1]?.phrase, undefined);
  assert.deepEqual(rack.snapshot().slice(2, 7), [null, null, null, null, null]);

  // Re-negotiate v2 and verify reopened playback is sample-identical to lap 1.
  emit(crIn, [240, 125, 67, 66, 89, 2, 247]);
  const lap2 = runBar();
  assert.equal(lap2.drums.length, lap1.drums.length);
  for (let s = 0; s < lap1.pcm.length; s++) {
    assert.deepEqual(lap2.pcm[s], lap1.pcm[s]);
  }

  // Pack switch while voices are actively ringing: stop, switchPack, verify zero stale tails.
  assert.ok(rhythm.core.kit_active() > 0);
  emit(crIn, [252]);
  rhythm.switchPack(pack1Samples, 1);
  assert.equal(rhythm.pack, 1);
  assert.equal(rhythm.generation, 2);
  assert.equal(rhythm.core.kit_active(), 0);
  const afterSwitch = new Float32Array(256);
  rhythm.render(afterSwitch);
  assert.ok(afterSwitch.every((v) => v === 0), "pack switch must leave no stale tails");

  // Stale pack 0 hit is rejected; pack 1 hit renders cleanly.
  assert.equal(rhythm.receive(hitPacket(0, 0, 127)), false);
  assert.equal(rhythm.receive(hitPacket(1, 0, 127)), true);
  const pack1Out = new Float32Array(128);
  rhythm.render(pack1Out);
  for (let i = 0; i < 128; i++) {
    assert.ok(Math.abs(pack1Out[i] - pack1Samples[0][i] / 32768) < 1e-6);
  }

  disconnect();
  drafts.clear();

  const sourceSlot = 6, destination = 11, reused = 8;
  projects.set(sourceSlot, nativeFixture());
  const sourceHash = sha(projects.get(sourceSlot));
  const otherSlots = [null, {type: 2, patch: [61, 2, 90]}, null,
    {type: 3, clip: "AAABAA==", phrase: {...blankPhrase(), notes: {4: {pitch: 60, velocity: 70, gate: 6}}}},
    null, null, null, initialSlots[7]];
  const staleSlots = structuredClone(otherSlots);
  staleSlots[3].clip = "AAACAA==";

  disconnect = await connect(sourceSlot);
  kit.rack.restore(otherSlots);
  const sourceArchive = await recorder.archive();
  const sourceArchiveHash = sha(archives.get(sourceArchive.id));
  const sourcePair = decodePhraseWave(archives.get(sourceArchive.id));
  assert.equal(sourcePair.rackOnly, true);
  assert.deepEqual(sourcePair.engineSlots, otherSlots);
  disconnect();
  drafts.clear();

  // A valid stale archive exists even when native destination appears empty.
  projects.set(reused, projects.get(sourceSlot).slice());
  disconnect = await connect(reused);
  kit.rack.restore(staleSlots);
  const staleArchive = await recorder.archive();
  const staleHash = sha(archives.get(staleArchive.id));
  disconnect();
  drafts.clear();
  projects.delete(reused);
  assert.throws(() => stagePair(sourceSlot, reused, sourcePair.engineSlots), /fresh destination/);
  assert.equal(projects.has(reused), false);
  assert.equal(sha(archives.get(staleArchive.id)), staleHash);

  assert.throws(() => stagePair(sourceSlot, sourceSlot, sourcePair.engineSlots), /fresh destination/);
  const copySlots = stagePair(sourceSlot, destination, sourcePair.engineSlots);
  assert.deepEqual(copySlots.slice(1), sourcePair.engineSlots.slice(1));
  assert.deepEqual(copySlots[0].phrase.chords[0], [{pitch: 50, velocity: 74, gate: 6}]);
  assert.equal(copySlots[0].kit.sounds[0], copySlots[0].kit.sounds[2]);
  const nativeCopy = projects.get(destination);
  const expectedCopy = projects.get(sourceSlot).slice();
  for (const [track, step] of [[1, 0], [3, 0], [3, 20]]) expectedCopy.set(emptyStep, stepOf(track, step));
  assert.deepEqual(nativeCopy, expectedCopy, "only selected native hits changed; Track 8 is intact");

  disconnect = await connect(destination);
  await assert.rejects(recorder.restore(), /No WTS archive/, "native copy alone cannot recover Buddy");
  kit.rack.restore(copySlots);
  const paired = await recorder.archive();
  assert.match(paired.name, /^JQ12-/);
  disconnect();
  drafts.clear();

  disconnect = await connect(destination);
  const coldFrom = fmPackets.length;
  assert.equal((await recorder.restore()).id, paired.id);
  await kit.syncFmKit();
  assert.deepEqual(kit.rack.snapshot(), copySlots);
  assert.ok(fmPackets.slice(coldFrom).some(m => m[4] === 78 && m[5] === 3 && m[8] === 1 &&
    m.slice(10, -1).join() === "2,0,0,0,0,1,0,0"), "restored clip PCM reaches its original lane");
  const lap = runBar(2);
  assert.deepEqual(lap.fm.filter(m => m[0] === 240 && m[4] === 88).map(m => [m[6], m[7]]),
    [[0, 92], [0, 74], [0, 105]], "both editable hits and the second bar play exactly once");
  assert.equal(lap.drums.length, 0);
  assert.ok(lap.pcm[0].some(v => v !== 0));
  emit(crIn, [252]);

  // Select newly freed Buddy Track 3 with the real bridge gesture, then assign
  // Organ from the simulated FM-1 and play it without changing the kit.
  emit(crIn, [175, 119, 10]);
  emit(fmIn, [240, 125, 67, 66, 66, 2, 7, 247]);
  assert.equal(kit.rack.snapshot()[2].type, 7);
  const liveFrom = fmPackets.length;
  emit(crIn, [164, 0, 91]);
  emit(crIn, [164, 0, 0]);
  assert.ok(fmPackets.slice(liveFrom).some(m => m.join() === "152,60,91"));
  assert.deepEqual(kit.rack.snapshot()[0], copySlots[0]);
  assert.equal(sha(projects.get(sourceSlot)), sourceHash);
  assert.equal(sha(archives.get(sourceArchive.id)), sourceArchiveHash);
  assert.equal(sha(archives.get(staleArchive.id)), staleHash);
  assert.deepEqual(projects.get(destination), expectedCopy);
  disconnect();
});
