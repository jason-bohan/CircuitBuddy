import assert from "node:assert/strict";
import { blankPhrase } from "../../web/jacquard-take.js";
import { phraseWave } from "../../web/jacquard-live.js";
import { encodeTrackTwoAssignment } from "../../web/track-two-assignment.js";
import { trackTwoBassRoute } from "../../web/track-two-bass.js";
import { rehearseTrackTwoSwitch } from "../../web/track-two-switch.js";
import { rehearseTrackTwoClock } from "../../web/track-two-clock.js";

const h = [240,125,67,66,111], packet = (...data) => [...h,...data,247];
const binding = {pack:3,project:9};
const patch = [40,38,0,0,80,52,96,24,0,64];
const pitch = (pitch,velocity,gate) => ({pitch,velocity,gate});
const phrase = {...blankPhrase(),
    notes:{0:pitch(48,88,3),1:pitch(50,70,9),2:pitch(50,110,2),15:{...pitch(57,93,10),scan:76}},
    chords:{0:[pitch(55,80,4)]},automation:{0:{16:96,22:78}}};
const candidate = encodeTrackTwoAssignment({scope:binding,legacy:phraseWave(blankPhrase()),assignment:{kind:"bass",patch,phrase}});
const wire = [], sounding = new Set(), legacyNotes = [];
const project = () => binding;
const bass = trackTwoBassRoute({project,online:()=>true,send:m=>{
    wire.push(m);
    if (m[5]===3) sounding.clear();
    if (m[5]===2) m[9] ? sounding.add(m[8]) : sounding.delete(m[8]);
}});
const switcher = rehearseTrackTwoSwitch({project,bass,wtsNote:(...e)=>legacyNotes.push(e)});
assert(bass.probe()); assert(bass.receive(packet(0,1,1,4)));
const apply = () => switcher.restoreBass(async()=>candidate,fn=>fn());
assert(await apply());
let session = switcher.generation();
const clock = rehearseTrackTwoClock(switcher,session,phrase);
const note = (p,v) => packet(2,1,4,p,v);
const ticks = n => {for(let i=0;i<n;i++)clock(248);};
wire.length=0;
ticks(7);clock(250);
assert.deepEqual(wire,[]);
ticks(1); // Downbeat 0.
assert.deepEqual(wire,[note(48,88),note(55,80)]);
ticks(4);
assert.deepEqual(wire.slice(2),[note(48,0),note(55,0)]);
ticks(10); // 50 attacks at 6 and retriggers at 12, before its original gate expires.
assert.deepEqual(wire.slice(4),[note(50,70),note(50,0),note(50,110),note(50,0)]);
ticks(75); // Tick 89, just before the last step.
const hold = switcher.press(session,57,101);
assert(hold);
ticks(1); // Sequencer now also owns pitch 57.
assert.deepEqual(wire.at(-1),note(57,101));
ticks(10); // Wrap at 96, expire the sequence's pitch 57 at 100.
assert(sounding.has(57));
assert.deepEqual(wire.filter(m=>m[8]===57),[note(57,101)]);
assert(switcher.release(hold));
assert(!sounding.has(57));

// On Stop release only the phrase; an overlapping key retains its ownership.
ticks(2); // The second loop's tick 6.
const over = switcher.press(session,50,70);
const beforeStop = wire.length;
clock(252); ticks(20);
assert.equal(wire.length,beforeStop);
assert(sounding.has(50)); assert(switcher.release(over)); assert(!sounding.has(50));
clock(250);ticks(1);
assert.deepEqual(wire.slice(-2),[note(48,88),note(55,80)]);
switcher.recoverWts();assert.equal(sounding.size,0);
const afterSwitch = wire.length;
ticks(112);
assert.equal(wire.length,afterSwitch);
assert.deepEqual(legacyNotes,[]);
assert(await apply());
session = switcher.generation();
const restarted = rehearseTrackTwoClock(switcher,session,phrase);
const afterArm = wire.length;
clock(250);ticks(8); // Old clock never acquires the new session.
assert.equal(wire.length,afterArm);
restarted(250);restarted(248);
assert.deepEqual(wire.slice(-2),[note(48,88),note(55,80)]);
restarted(252);
assert.equal(sounding.size,0);
assert(wire.every(m=>[1,2,3].includes(m[5]))); // No rack reset, other-lane or automation packets.
console.log("Track 2 clock rehearsal: downbeat, retrigger, seam ownership, Stop and stale-clock retirement.");
