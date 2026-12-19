// Multi-engine cold card save/reload regression test:
// Verifies Drum Kit (Track 1) + WTS (Track 2) + Chord (type 5) + Organ (type 7,
// registration & rotor speed) + FX Rack/Locks survive snapshot/archive save and
// cold reload without corrupting neighbor tracks.
import test, { mock } from "node:test";
import assert from "node:assert/strict";
import { FxRack } from "../../web/fx-rack.js";
import { FxLockStore, serializeFxSong, restoreFxSong } from "../../web/fx-locks.js";

const header = [240, 125, 67, 66];

// Simulated Rhythm SD card file service
const files = await import("../../web/rhythm-sample.js");
const rows = Array.from({ length: 16 }, (_, id) => ({ id, name: "Sample " + id }));
const project = new Uint8Array(0x29484);
project.set(Buffer.from("RUSE"));
project.set(Buffer.from("Chord Organ Recall\0"), 16);
const archives = new Map();
let nextId = 200;

mock.module("../../web/rhythm-sample.js", {
  exports: {
    ...files,
    rhythmDirectory: async () => rows.slice(),
    fetchRhythmProject: async () => project,
    saveRhythmTake: async (_access, pack, name, wav) => {
      assert.equal(pack, 1, "archive save targets pack 1");
      const id = nextId++;
      const row = { id, name: name + ".wav" };
      archives.set(id, wav.slice());
      rows.push(row);
      return row;
    },
    fetchRhythmSample: async (_access, _pack, id) => {
      return archives.get(id)?.slice() ?? new Uint8Array(48);
    },
  },
});

const { connectBridge } = await import("../../web/fm1-bridge.js");
const { hitPacket } = await import("../../web/drum-kit.js");

function makeMidiPort(name) {
  return Object.assign(new EventTarget(), { name, state: "connected", open: async () => {} });
}

function createHarness() {
  const crIn = makeMidiPort("Circuit Rhythm");
  const fmIn = makeMidiPort("CircuitBuddy FM-1");
  const emit = (input, msg) => input.dispatchEvent(new MessageEvent("midimessage", { data: Uint8Array.from(msg) }));
  const fmPackets = [];
  const fmOut = Object.assign(makeMidiPort(fmIn.name), { send: (m) => fmPackets.push(Array.from(m)) });
  const settings = [240, 0, 32, 41, 1, 99, 9, 0, 1, 2, 3, 4, 5, 6, 7, ...Array(10).fill(0), 1, 247];
  const rhythmPackets = [];
  const crOut = Object.assign(makeMidiPort(crIn.name), {
    send(m) {
      rhythmPackets.push([...m]);
      if (m[6] === 73) emit(crIn, settings);
    },
  });
  const access = Object.assign(new EventTarget(), { inputs: [fmIn, crIn], outputs: [fmOut, crOut] });
  navigator.requestMIDIAccess = async () => access;
  if (!navigator.locks) Object.defineProperty(navigator, "locks", { value: { request: (_, f) => f() } });

  const drafts = new Map();
  const reports = [];
  globalThis.localStorage = {
    getItem: (k) => drafts.get(k) ?? null,
    setItem: (k, v) => drafts.set(k, v),
    removeItem: (k) => drafts.delete(k),
  };

  let kit;
  let recorder;
  const turn = () => new Promise((r) => setImmediate(r));
  const connect = async (projectSlot = 0) => {
    const disconnect = await connectBridge((m) => reports.push(m), undefined, undefined, (k) => { kit = k; }, (r) => { recorder = r; });
    await turn();
    if (!kit.binding()) await kit.follow(1, projectSlot);
    return disconnect;
  };

  return {
    cr: (m) => emit(crIn, m),
    fm: (m) => emit(fmIn, m),
    fmPackets,
    rhythmPackets,
    drafts,
    reports,
    connect,
    turn,
    get kit() { return kit; },
    get recorder() { return recorder; },
  };
}

test("Multi-engine Drum Kit + WTS + Chord + Organ survive archive save and cold reload without corrupting neighbor tracks", async () => {
  const h = createHarness();
  let disconnect = await h.connect(0);
  const pulse = (n) => { for (let i = 0; i < n; i++) h.cr([248]); };

  // Track 1 (slot 0): Drum Kit with custom sounds & step pattern
  const kitMap = h.kit.rack.kitState();
  kitMap.sounds[0] = 12;
  kitMap.sounds[1] = 3;
  h.kit.rack.setKit(kitMap);
  const kicks = [0, 8];
  const snares = [4, 12];
  for (const step of kicks) assert.ok(h.kit.rack.toggleKitStep(step, 0));
  for (const step of snares) assert.ok(h.kit.rack.toggleKitStep(step, 1));

  // Track 2 (slot 1): Primary WTS patch [42, 2, 88]
  h.cr([175, 119, 8 + 1]);
  h.fm([190, 22, 42]);
  h.fm([190, 93, 2]);
  h.fm([190, 74, 88]);

  // Track 3 (slot 2, channel 8 -> 152/136): Chord (type 5), patch [4, 2, 1, 105] + 1-bar phrase
  const chordSlot = 2;
  h.cr([175, 119, 8 + chordSlot]);
  h.fm([...header, 66, chordSlot, 5, 247]);
  h.fm([...header, 95, chordSlot, 4, 2, 1, 105, 247]);
  h.cr([175, 109, 1]);
  h.cr([250]);
  pulse(1);
  h.fm([158, 48, 96]);
  pulse(24);
  h.fm([142, 48, 0]);
  pulse(24);
  h.fm([158, 53, 88]);
  pulse(24);
  h.fm([142, 53, 0]);
  h.cr([252]);

  // Track 4 (slot 3, channel 9 -> 153/137): Organ (type 7), registration 3 & rotor speed 18 -> 95 + 1-bar phrase
  const organSlot = 3;
  h.cr([175, 119, 8 + organSlot]);
  h.fm([...header, 66, organSlot, 7, 247]);
  h.fm([...header, 97, organSlot, 3, 18, 247]); // Full registration (3), slow rotor (18)
  h.cr([175, 109, 1]);
  h.cr([250]);
  pulse(1);
  h.fm([158, 60, 100]);
  h.fm([158, 64, 84]);
  pulse(24);
  h.fm([...header, 97, organSlot, 3, 95, 247]); // Fast rotor (95) mid-phrase
  h.fm([142, 64, 0]);
  pulse(24);
  h.fm([142, 60, 0]);
  h.cr([252]);

  const savedSnap = h.kit.rack.snapshot();
  assert.equal(savedSnap[0].type, 1);
  assert.equal(savedSnap[0].kit.sounds[0], 12);
  assert.equal(savedSnap[0].kit.sounds[1], 3);
  assert.equal(savedSnap[1].type, 2);
  assert.deepEqual(savedSnap[1].patch, [42, 2, 88]);
  assert.equal(savedSnap[chordSlot].type, 5);
  assert.deepEqual(savedSnap[chordSlot].patch, [4, 2, 1, 105]);
  assert.equal(savedSnap[organSlot].type, 7);
  assert.deepEqual(savedSnap[organSlot].patch, [3, 95]);
  assert.deepEqual(savedSnap[organSlot].phrase.automation, { 0: { 22: 18 }, 24: { 22: 95 } });
  // Neighbor tracks (slots 4..7) remain unassigned
  for (let i = 4; i < 8; i++) assert.equal(savedSnap[i], null, `neighbor slot ${i} should stay null`);

  function playSong(target = h) {
    target.cr([...header, 89, 1, 247]);
    const events = [];
    target.cr([250]);
    for (let tick = 0; tick < 192; tick++) {
      const f0 = target.fmPackets.length;
      const r0 = target.rhythmPackets.length;
      target.cr([248]);
      for (const m of target.fmPackets.slice(f0)) {
        if (m[0] === 152 || m[0] === 136 || m[4] === 96) events.push([tick, "chord", m]);
        if (m[0] === 153 || m[0] === 137 || m[4] === 98) events.push([tick, "organ", m]);
      }
      for (const m of target.rhythmPackets.slice(r0)) {
        if (m[4] === 88) events.push([tick, "kit", m]);
      }
    }
    target.cr([252]);
    return events;
  }

  const originalEvents = playSong();
  assert.ok(originalEvents.some(([, tag]) => tag === "kit"), "Drum Kit emitted hit packets");
  assert.ok(originalEvents.some(([, tag]) => tag === "chord"), "Chord emitted note/patch packets");
  assert.ok(originalEvents.some(([, tag]) => tag === "organ"), "Organ emitted note/rotor packets");

  // Save archive to simulated SD card
  const archivedRow = await h.recorder.archive();
  const wav = archives.get(archivedRow.id);
  assert.equal(String.fromCharCode(...wav.slice(46, 50)), "cbSQ");

  // Cold reload: disconnect, create a fresh bridge/ports/storage (only SD card survives), then restore
  disconnect();
  const h2 = createHarness();
  const sinceCold = h2.fmPackets.length;
  disconnect = await h2.connect(0);
  assert.equal(h2.kit.rack.snapshot()[chordSlot], null);
  assert.equal(h2.kit.rack.snapshot()[organSlot], null);

  const restoredRow = await h2.recorder.restore();
  assert.equal(restoredRow.id, archivedRow.id);

  const reloadedSnap = h2.kit.rack.snapshot();
  assert.deepEqual(reloadedSnap, savedSnap);
  for (let i = 4; i < 8; i++) assert.equal(reloadedSnap[i], null, `neighbor slot ${i} stays null after cold reload`);

  // Verify FM-1 received WTS (81), Chord (96), and Organ (98) patches on cold reload
  const postRestoreFm = h2.fmPackets.slice(sinceCold);
  assert.ok(postRestoreFm.some((m) => m.join() === [...header, 81, 1, 42, 2, 88, 247].join()), "WTS patch sent on cold reload");
  assert.ok(postRestoreFm.some((m) => m.join() === [...header, 96, chordSlot, 4, 2, 1, 105, 247].join()), "Chord patch sent on cold reload");
  assert.ok(postRestoreFm.some((m) => m.join() === [...header, 98, organSlot, 3, 95, 247].join()), "Organ registration & rotor sent on cold reload");

  // Playback after cold reload matches pre-save playback tick-for-tick
  assert.deepEqual(playSong(h2), originalEvents);

  // Editing Organ registration/rotor after cold reload does not corrupt Drum Kit, WTS, Chord, or neighbor slots
  h2.cr([175, 119, 8 + organSlot]);
  h2.fm([...header, 97, organSlot, 1, 40, 247]); // Principal (1), rotor 40
  const afterEdit = h2.kit.rack.snapshot();
  assert.deepEqual(afterEdit[organSlot].patch, [1, 40]);
  assert.deepEqual(afterEdit[0], savedSnap[0]);
  assert.deepEqual(afterEdit[1], savedSnap[1]);
  assert.deepEqual(afterEdit[chordSlot], savedSnap[chordSlot]);
  for (let i = 4; i < 8; i++) assert.equal(afterEdit[i], null);

  // Verify Drum Kit hitPacket reference is present on expected steps
  assert.ok(originalEvents.some(([t, tag, m]) => tag === "kit" && t === 0 && m.join() === hitPacket(1, 12, 96).join()));
  assert.ok(originalEvents.some(([t, tag, m]) => tag === "kit" && t === 24 && m.join() === hitPacket(1, 3, 96).join()));

  disconnect();
});

test("FX Rack and per-step FX Locks survive save and cold reload without leaking to neighbor tracks or steps", () => {
  const rack = new FxRack({
    effect: "tape",
    mix: 72,
    tape: { drive: 40, wow: 25, flutter: 12 },
    chorus: { mode: 2, tone: 64 },
  });
  rack.focusControl("wow");

  const store = new FxLockStore();
  store.setLock(0, 0, "tape", "drive", 95);    // Track 1 (Drum Kit), Step 1
  store.setLock(2, 4, "tape", "wow", 80);      // Track 3 (Chord), Step 5
  store.setLock(3, 8, "chorus", "tone", 115);  // Track 4 (Organ), Step 9

  const serialized = JSON.stringify({ version: 3, ...serializeFxSong(rack, store) });
  const { fxRack: reloadedRack, fxLocks: reloadedLocks } = restoreFxSong(JSON.parse(serialized));

  assert.deepEqual(reloadedRack.snapshot(), rack.snapshot());
  assert.deepEqual(reloadedLocks.snapshot(), store.snapshot());

  // Locked steps resolve to their locked values
  assert.equal(reloadedLocks.resolveStepSettings(reloadedRack, 0, 0).tape.drive, 0.95);
  assert.equal(reloadedLocks.resolveStepSettings(reloadedRack, 2, 4).tape.wow, 0.80);

  // Neighbor tracks (Track 2 WTS, Track 5 unused) and neighbor steps stay at base FxRack values
  assert.deepEqual(reloadedLocks.resolveStepSettings(reloadedRack, 1, 0), reloadedRack.audioSettings());
  assert.deepEqual(reloadedLocks.resolveStepSettings(reloadedRack, 4, 4), reloadedRack.audioSettings());
  assert.deepEqual(reloadedLocks.resolveStepSettings(reloadedRack, 0, 1), reloadedRack.audioSettings());
  assert.deepEqual(reloadedLocks.resolveStepSettings(reloadedRack, 2, 5), reloadedRack.audioSettings());

  // Switching to chorus after cold reload recalls the saved Organ track lock without affecting neighbor tracks
  reloadedRack.select("chorus");
  assert.equal(reloadedLocks.resolveStepSettings(reloadedRack, 3, 8).chorus.tone, 115);
  assert.equal(reloadedLocks.resolveStepSettings(reloadedRack, 2, 8).chorus.tone, 64);
  assert.equal(reloadedLocks.resolveStepSettings(reloadedRack, 4, 8).chorus.tone, 64);
});

test("Corrupt Chord or Organ patch on card is rejected without corrupting restored multi-engine state", async () => {
  const h = createHarness();
  const disconnect = await h.connect(0);
  const { phraseWave } = await import("../../web/jacquard-live.js");

  // Restore the last valid multi-engine archive from the first test
  const validRow = await h.recorder.restore();
  const validSnap = h.kit.rack.snapshot();
  assert.equal(validSnap[2].type, 5);
  assert.equal(validSnap[3].type, 7);

  // Append a corrupt archive with an out-of-range Organ registration (4 > max 3)
  const validWav = archives.get(validRow.id);
  const len = new DataView(validWav.buffer).getUint32(50, true);
  const body = JSON.parse(new TextDecoder().decode(validWav.subarray(54, 54 + len)));
  const corruptBody = structuredClone(body);
  corruptBody.engineSlots[3].patch = [4, 50];
  const badId = nextId++;
  archives.set(badId, phraseWave(corruptBody));
  const badRow = { id: badId, name: "JQ1-zzzz" + badId + ".wav" };
  rows.push(badRow);

  // Restore skips the corrupt newest file and recovers the last valid archive intact
  const recovered = await h.recorder.restore();
  assert.equal(recovered.id, validRow.id);
  assert.equal(recovered.recoveredFrom, badRow.name);
  assert.deepEqual(h.kit.rack.snapshot(), validSnap);

  // Clean up test row
  rows.splice(rows.findIndex((r) => r.id === badId), 1);
  disconnect();
});
