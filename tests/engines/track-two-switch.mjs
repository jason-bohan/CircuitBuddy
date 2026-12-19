import assert from "node:assert/strict";
import { blankPhrase } from "../../web/jacquard-take.js";
import { phraseWave, decodePhraseWave } from "../../web/jacquard-live.js";
import { engineSlots } from "../../web/engine-slots.js";
import { encodeTrackTwoAssignment, decodeTrackTwoAssignment } from "../../web/track-two-assignment.js";
import { trackTwoBassRoute } from "../../web/track-two-bass.js";
import { rehearseTrackTwoSwitch } from "../../web/track-two-switch.js";

const scope = {pack: 7, project: 5};
let binding = {...scope};
const h = [240,125,67,66,111], packet = (...data) => [...h,...data,247];
const wts = (pitch, velocity) => [240,125,67,66,109,1,2,pitch,velocity,247];
const patch = [40,38,0,0,80,52,96,24,0,64];
const legacyTake = {...blankPhrase(), notes: {8: {pitch: 57, velocity: 90, gate: 16}}, automation: {8: {22: 78}}};
legacyTake.engineSlots = [null,{type:2,patch:[93,1,41],arp:3},null,null,null,null,null,
    {type:7,patch:[2,88],phrase:blankPhrase()}];
const legacy = phraseWave(legacyTake);
const assignment = {kind:"bass",patch,phrase:{...blankPhrase(),notes:{0:{pitch:57,velocity:98,gate:9}},
    automation:{8:{16:96,22:78}}}};
const candidate = encodeTrackTwoAssignment({scope,legacy,assignment});

const midi = [], send = data => midi.push([...data]);
const drafts = new Map();
const slots = engineSlots({
    storage:{getItem:key=>drafts.get(key),setItem:(key,val)=>drafts.set(key,val)},
    kit:{binding:()=>binding,showKit(){},drumNote(){}},fm:{send},report(){},
});
slots.restore(legacyTake.engineSlots);
slots.receiveFM([240,125,67,66,109,127,1,247]);
const bass = trackTwoBassRoute({send,online:()=>true,project:()=>binding});
const switcher = rehearseTrackTwoSwitch({
    project:()=>binding, bass, wtsNote:(pitch,vel)=>slots.primarySplit(pitch,vel),
});
const initial = midi.splice(0);
const immediate = callback => callback();
const apply = () => switcher.restoreBass(async()=>candidate, immediate);
const first = switcher.press(switcher.generation(),57,90);
assert(first);
assert.equal(await apply(),false); // No compatible probe yet; leave the old note alone.
assert.deepEqual(midi,[wts(57,90)]);
assert(bass.probe()); assert(bass.receive(packet(0,1,1,4)));
midi.length = 0;
const queuedOctave = switcher.generation();
assert.equal(await apply(),true);
assert.deepEqual(midi,[packet(1,1,4,...patch),wts(57,0)]);
const freshBass = switcher.press(switcher.generation(),57,98);
assert(freshBass);
assert.equal(switcher.release(first),false); // Same pitch, old WTS key.
assert.equal(switcher.press(queuedOctave,69,80),null);
assert.deepEqual(midi.at(-1),packet(2,1,4,57,98));
assert(switcher.release(freshBass));
assert.deepEqual(midi.at(-1),packet(2,1,4,57,0));

const queuedBass = switcher.generation();
const bassHeld = switcher.press(switcher.generation(),57,84);
const recovered = switcher.recoverWts();
assert.deepEqual(recovered,legacy);
recovered[0] = 0; // Recovery returns a copy.
assert.equal(switcher.press(queuedBass,69,88),null);
assert.deepEqual(midi.at(-1),packet(3,1,4));
const wtsHeld = switcher.press(switcher.generation(),57,105);
const samePitchOtherSource = switcher.press(switcher.generation(),57,95);
assert(wtsHeld && samePitchOtherSource);
assert.equal(switcher.release(bassHeld),false);
const before = midi.length;
assert(switcher.release(wtsHeld));
assert.equal(midi.length,before); // The second source still owns the pitch.
assert(switcher.release(samePitchOtherSource));
assert.deepEqual(midi.at(-1),wts(57,0));
assert.deepEqual(decodePhraseWave(switcher.recoverWts()),legacyTake);
assert.deepEqual(decodeTrackTwoAssignment(candidate,scope).assignment.phrase.automation,assignment.phrase.automation);
assert.deepEqual(slots.snapshot()[7],legacyTake.engineSlots[7]);
assert(midi.every(m=>m[4]===109 || m[4]===111)); // No other lane, kit, or card commands.
assert(initial.length>0);

// Read begins in A; lock is not acquired until after a round trip to B and A.
const block = () => {
    let unblock, reached;
    const entered = new Promise(resolve=>{reached=resolve;});
    return {entered,lock:cb=>new Promise(resolve=>{unblock=()=>resolve(cb());reached();}),unblock:()=>unblock()};
};
let gate = block();
const x = switcher.restoreBass(async()=>candidate,gate.lock);
await gate.entered;
binding = {pack:7,project:6}; switcher.generation();
binding = {...scope}; switcher.generation();
const afterSwitch = midi.length;
gate.unblock();
assert.equal(await x,false);
assert.equal(midi.length,afterSwitch);
assert.equal(switcher.recoverWts(),null); // Different session at same displayed location.

gate = block();
const y = switcher.restoreBass(async()=>candidate,gate.lock);
await gate.entered;
switcher.reset(); // Reconnect invalidates even with an unchanged scope object in this mock.
gate.unblock();
assert.equal(await y,false);
assert.equal(midi.length,afterSwitch);
const damaged = candidate.slice(); damaged[20] ^= 1;
await assert.rejects(()=>switcher.restoreBass(async()=>damaged,immediate),/checksum/);
assert.equal(midi.length,afterSwitch);
const parallel = block();
const obsolete = switcher.restoreBass(async()=>candidate,parallel.lock);
await parallel.entered;
assert.equal(await apply(),true);
switcher.recoverWts();
const afterRoundTrip = midi.length;
parallel.unblock();
assert.equal(await obsolete,false); // Same binding, newer WTS → Bass → WTS assignment.
assert.equal(midi.length,afterRoundTrip);
console.log("Track 2 switch rehearsal: releases follow their assignment, stale restore stays silent, and WTS recovers exactly.");
