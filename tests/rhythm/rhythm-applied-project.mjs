import assert from "node:assert/strict";
import {test} from "node:test";
import {engineSlots} from "../../web/engine-slots.js";

const header = [240, 125, 67, 66];
const channel16PC = 207;
const slot = 4, pitch = 60;
const organOn = [154, pitch, 96], organOff = [138, pitch, 0];
const draftKey = (pack, project) => ["CircuitBuddy.Slots", pack, project].join(".");

// Simulator-only adapter. Requests and saved-file reads are not applied status.
// The session token and nonwrapping generation are fixture fields, NOT a SysEx format.
function rehearsal() {
  let session, supported, binding, pending;
  const frames = [], writes = [], publications = [], drafts = new Map();
  const rack = engineSlots({
    kit: {binding: () => binding},
    fm: {send: msg => frames.push([...msg])},
    storage: {getItem: key => drafts.get(key), setItem(key, value) {
      writes.push(key); drafts.set(key, value);
    }},
    report() {},
    lengthMode: () => "fixed",
  });
  const valid = (token, pack, project) => session && token === session &&
    Number.isInteger(pack) && pack >= 0 && pack < 32 &&
    Number.isInteger(project) && project >= 0 && project < 64;
  function disconnect() {
    session = binding = pending = undefined;
    rack.project();
  }
  return {
    connect(capable) {
      disconnect();
      supported = capable;
      return session = {};
    },
    disconnect,
    request(token, pack, project) {
      if (valid(token, pack, project)) pending = {pack, project};
    },
    storageRead(token, pack, project) {
      // A valid saved image says nothing about the slot currently playing.
      return !!valid(token, pack, project);
    },
    applied(token, pack, project, generation) {
      if (!supported || !valid(token, pack, project) ||
          !Number.isSafeInteger(generation) || generation < 0 ||
          (binding && generation <= binding.generation)) return false;
      // End the old local performance only on verified application, including
      // same-slot reloads (rack.project only reprojects when the slot changes).
      if (binding) rack.receiveCR([channel16PC, project]);
      binding = {pack, project, generation};
      pending = undefined;
      rack.project();
      publications.push({pack, project, generation});
      return true;
    },
    canWrite(pack, project) {
      return !pending && !!binding && binding.pack === pack && binding.project === project;
    },
    get active() {return binding && {...binding};},
    get waiting() {return pending && {...pending};},
    rack, frames, writes, publications, drafts,
  };
}

function startOrgan(h) {
  h.rack.receiveCR([175, 119, 8 + slot]); // select track 5
  h.rack.receiveFM([...header, 66, slot, 7, 247]); // Organ
  h.rack.receiveCR([250]);
  h.rack.receiveCR([248]);
  h.rack.receiveCR([175, 109, 1]); // Record
  h.rack.receiveCR([164, 0, 96]); // held Buddy Grid Organ pad
  assert(h.frames.some(m => m.join() === organOn.join()), "Organ was actually triggered");
  h.frames.length = h.writes.length = 0;
}

test("requests and saved reads leave the real Organ and recording alone until apply", async () => {
  const h = rehearsal(), token = h.connect(true);
  assert(h.applied(token, 1, 5, 10));
  startOrgan(h);
  h.request(token, 1, 6);
  h.request(token, 1, 7);
  assert(h.storageRead(token, 1, 6), "a superseded slot can still be read");
  assert(h.storageRead(token, 1, 7));
  assert.equal(h.applied(token, 1, 6, 10), false, "old generation cannot rebind");
  assert.equal(h.applied(token, 1, 7, NaN), false);
  for (let tick = 0; tick < 12; tick++) h.rack.receiveCR([248]);
  assert.deepEqual(h.active, {pack: 1, project: 5, generation: 10});
  assert.deepEqual(h.waiting, {pack: 1, project: 7});
  assert.equal(h.canWrite(1, 5), false, "do not write old kit controls while identity may change");
  assert.equal(h.canWrite(1, 7), false);
  assert(!h.frames.some(m => m.join() === organOff.join()), "no early note-off");
  assert(!h.frames.some(m => m[0] === 240 && m[4] === 80), "no early projection");
  assert.deepEqual(h.writes, [], "no early draft finish");
  await assert.rejects(h.rack.settled(), /Finish the engine recording/);
  assert.equal(h.rack.snapshot()[slot].phrase.notes[0].gate, 12);

  assert(h.applied(token, 1, 8, 11), "trust the applied slot rather than the last request");
  await h.rack.settled();
  assert.deepEqual(h.frames.filter(m => m.join() === organOff.join()), [organOff]);
  assert.deepEqual(h.frames.filter(m => m[0] === 240 && m[4] === 80),
    [[...header, 80, 1, 8, 0, 247]]);
  assert.deepEqual(h.writes, [draftKey(1, 5)], "finish once into the outgoing browser draft");
  assert.equal(JSON.parse(h.drafts.get(draftKey(1, 5)))[slot].phrase.notes[0].gate, 12);
  assert.equal(h.drafts.has(draftKey(1, 8)), false, "never write A into the incoming project");
  assert.equal(h.canWrite(1, 5), false);
  assert.equal(h.canWrite(1, 8), true);

  assert.equal(h.applied(token, 1, 8, 11), false);
  assert.equal(h.applied(token, 1, 6, 9), false);
  assert.deepEqual(h.publications.map(b => [b.project, b.generation]), [[5, 10], [8, 11]]);
  assert.deepEqual(h.writes, [draftKey(1, 5)]);
  h.disconnect();
});

test("a later generation reloads the same slot once; stale and unsupported sessions cannot bind", async () => {
  const h = rehearsal(), first = h.connect(true);
  assert(h.applied(first, 1, 5, 20));
  startOrgan(h);
  h.request(first, 1, 5);
  assert.equal(h.applied(first, 1, 5, 20), false);
  assert(h.applied(first, 1, 5, 21));
  assert.deepEqual(h.frames.filter(m => m.join() === organOff.join()), [organOff]);
  assert.deepEqual(h.writes, [draftKey(1, 5)]);
  assert.equal(h.applied(first, 1, 5, 21), false);
  assert.equal(h.publications.length, 2);
  await h.rack.settled();

  const legacy = h.connect(false);
  assert.equal(h.applied(first, 1, 7, 22), false);
  h.request(legacy, 1, 7);
  assert(h.storageRead(legacy, 1, 7));
  assert.equal(h.applied(legacy, 1, 7, 22), false);
  assert.equal(h.active, undefined);
  assert.equal(h.canWrite(1, 7), false);

  const refreshed = h.connect(true);
  assert.equal(h.applied(first, 1, 7, 23), false);
  assert.equal(h.applied(refreshed, 1, 64, 0), false);
  assert(h.applied(refreshed, 1, 9, 0), "new paired session has its own generation");
  assert.deepEqual(h.publications.at(-1), {pack: 1, project: 9, generation: 0});
  h.disconnect();
});
