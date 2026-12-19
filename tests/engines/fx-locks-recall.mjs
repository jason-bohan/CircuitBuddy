import test from "node:test";
import assert from "node:assert/strict";
import { FxRack } from "../../web/fx-rack.js";
import { FxLockStore, FxLockSession, serializeFxSong, restoreFxSong } from "../../web/fx-locks.js";
import { Chorus } from "../../web/chorus.js";
import { Tape } from "../../web/tape-dsp.js";

function createFakeParam(initial = 0) {
  return {
    value: initial,
    setValueAtTime(value) { this.value = value; },
    setTargetAtTime(value) { this.value = value; },
    linearRampToValueAtTime(value) { this.value = value; },
    cancelScheduledValues() {},
  };
}

function createFakeNode(kind, extra = {}) {
  return {
    kind,
    connections: [],
    connect(target, ...rest) { this.connections.push([target, ...rest]); return target; },
    disconnect() { this.connections = []; },
    ...extra,
  };
}

function createFakeAudioContext() {
  return {
    currentTime: 0,
    sampleRate: 48000,
    createGain() { return createFakeNode("gain", { gain: createFakeParam(1) }); },
    createBiquadFilter() { return createFakeNode("filter", { type: "lowpass", frequency: createFakeParam(350), Q: createFakeParam(1) }); },
    createChannelMerger() { return createFakeNode("merger"); },
    createOscillator() { return createFakeNode("osc", { type: "sine", frequency: createFakeParam(440), start() {} }); },
    createDelay() { return createFakeNode("delay", { delayTime: createFakeParam(0) }); },
  };
}

test("Holding a single step locks Tape Drive without changing base, adjacent step, or other track", () => {
  const rack = new FxRack({ effect: "tape", mix: 80, tape: { drive: 30, wow: 25, flutter: 10 } });
  const store = new FxLockStore();
  const session = new FxLockSession(store);

  // Hold Track 1 (index 0), Step 3 (index 2) and lock Tape Drive to 92.
  session.holdStep(0, 2);
  const res = session.editParam(rack, "drive", 92);
  assert.deepEqual(res, { locked: true, track: 0, step: 2, effect: "tape", param: "drive", value: 92 });
  session.releaseStep();

  // Base FxRack stays at 30.
  assert.equal(rack.tape.drive, 30);

  // Held step resolves to locked Tape Drive (0.92); adjacent step and another track stay at base (0.30).
  const lockedSettings = store.resolveStepSettings(rack, 0, 2);
  const adjacentSettings = store.resolveStepSettings(rack, 0, 3);
  const otherTrackSettings = store.resolveStepSettings(rack, 1, 2);

  assert.equal(lockedSettings.tape.drive, 0.92);
  assert.equal(adjacentSettings.tape.drive, 0.30);
  assert.equal(otherTrackSettings.tape.drive, 0.30);
  assert.deepEqual(adjacentSettings, rack.audioSettings());
  assert.deepEqual(otherTrackSettings, rack.audioSettings());

  // Real Tape DSP confirms locked step saturates harder than adjacent step and other track.
  const rate = 48000;
  const input = Float32Array.from({ length: 512 }, (_, i) => 0.5 * Math.sin((2 * Math.PI * 220 * i) / rate));
  const renderTape = (settings) => {
    const out = [new Float32Array(512), new Float32Array(512)];
    new Tape(rate).process([input, input], out, settings.tape);
    return out[0];
  };
  const lockedAudio = renderTape(lockedSettings);
  const adjacentAudio = renderTape(adjacentSettings);
  const otherTrackAudio = renderTape(otherTrackSettings);

  assert.deepEqual(adjacentAudio, otherTrackAudio);
  assert.ok(lockedAudio.some((v, i) => Math.abs(v - adjacentAudio[i]) > 0.01), "locked drive changes DSP output");
});

test("Holding a step locks Chorus Tone, and clearing the lock restores the base value", () => {
  const rack = new FxRack({ effect: "chorus", mix: 70, chorus: { mode: 1, tone: 45 } });
  const store = new FxLockStore();
  const session = new FxLockSession(store);

  session.holdStep(2, 5);
  session.editParam(rack, "tone", 120);
  session.releaseStep();

  assert.equal(rack.chorus.tone, 45);
  assert.equal(store.resolveStepSettings(rack, 2, 5).chorus.tone, 120);
  assert.equal(store.resolveStepSettings(rack, 2, 6).chorus.tone, 45);
  assert.equal(store.resolveStepSettings(rack, 0, 5).chorus.tone, 45);

  // Verify Chorus node receives locked vs base tone frequency.
  const ctx = createFakeAudioContext();
  const chorus = new Chorus(ctx, createFakeNode("out"));
  chorus.set(store.resolveStepSettings(rack, 2, 5).chorus);
  const lockedFreq = chorus.tone.frequency.value;
  chorus.set(store.resolveStepSettings(rack, 2, 6).chorus);
  const baseFreq = chorus.tone.frequency.value;
  assert.ok(lockedFreq > baseFreq, "locked high Chorus Tone raises filter cutoff");

  // Clear the lock on (2, 5) and verify base value is restored.
  assert.equal(store.clearLock(2, 5, "chorus", "tone"), true);
  assert.equal(store.clearLock(2, 5, "chorus", "tone"), false);
  assert.equal(store.hasLock(2, 5), false);
  assert.deepEqual(store.resolveStepSettings(rack, 2, 5), rack.audioSettings());
  chorus.set(store.resolveStepSettings(rack, 2, 5).chorus);
  assert.equal(chorus.tone.frequency.value, baseFreq);
});

test("Rejects locking on Dry route or unsupported parameters", () => {
  const dryRack = new FxRack();
  const session = new FxLockSession();
  session.holdStep(0, 0);
  assert.throws(() => session.editParam(dryRack, "drive", 50), /Unsupported FX lock parameter/);

  const tapeRack = new FxRack({ effect: "tape" });
  assert.throws(() => session.editParam(tapeRack, "tone", 50), /Unsupported FX lock parameter/);
});

test("Both base FxRack and per-step FX locks survive save and reopen", () => {
  const rack = new FxRack({ effect: "tape", mix: 65, tape: { drive: 35, wow: 20, flutter: 15 } });
  rack.focusControl("drive");
  const store = new FxLockStore();
  store.setLock(0, 4, "tape", "drive", 88);
  store.setLock(3, 12, "chorus", "tone", 112);

  const savedJson = JSON.stringify({ version: 3, ...serializeFxSong(rack, store) });
  const reopened = restoreFxSong(JSON.parse(savedJson));

  assert.deepEqual(reopened.fxRack.snapshot(), rack.snapshot());
  assert.deepEqual(reopened.fxLocks.snapshot(), store.snapshot());
  assert.equal(reopened.fxLocks.resolveStepSettings(reopened.fxRack, 0, 4).tape.drive, 0.88);
  assert.equal(reopened.fxLocks.resolveStepSettings(reopened.fxRack, 0, 5).tape.drive, 0.35);
  assert.equal(reopened.fxLocks.resolveStepSettings(reopened.fxRack, 1, 4).tape.drive, 0.35);

  // Switching to chorus after reopen recalls the saved chorus lock on Track 4 step 13.
  reopened.fxRack.select("chorus");
  assert.equal(reopened.fxLocks.resolveStepSettings(reopened.fxRack, 3, 12).chorus.tone, 112);

  // Legacy song without fxRack/fxLocks loads cleanly as dry + empty locks.
  const legacy = restoreFxSong({ version: 3 });
  assert.equal(legacy.fxRack.isDry(), true);
  assert.equal(legacy.fxLocks.size, 0);

  // Out-of-range or invalid FX lock snapshots are rejected.
  assert.throws(() => restoreFxSong({ fxLocks: [{ track: 0, step: 0, effect: "tape", params: { drive: 150 } }] }), /Out-of-range/);
  assert.throws(() => restoreFxSong({ fxRack: { effect: "rackverb" } }), /Unsupported FX rack effect/);
});
