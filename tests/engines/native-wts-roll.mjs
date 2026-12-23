import assert from "node:assert/strict";
import {NativeWtsRoll} from "../../web/native-wts-roll.js";

const events=[];
const roll=new NativeWtsRoll(data=>events.push(data));
const edge=(status,pitch,value)=>roll.receive(status|(pitch<<8)|(value<<16));
for(const pitch of [60,62]){
  edge(170,pitch,1);edge(171,pitch,1);edge(172,pitch,1);
}
assert.equal(roll.count,2);
edge(170,62,1);
edge(166,62,62); // Trying to move to the sibling C4 must not replace it.
assert.deepEqual(roll.take.pitches(0).map(n=>n.pitch),[60,62]);
edge(166,62,65);edge(170,63,1);edge(167,63,80);edge(168,63,80);
edge(172,63,1);edge(167,63,80); // Released focus cannot edit a later note.
assert.deepEqual(roll.take.pitches(0),[{pitch:60,velocity:96,gate:5},{pitch:63,velocity:112,gate:21}]);
for(let tick=0;tick<=21;tick++)roll.pulse(tick);
assert.deepEqual(events,[[158,60,96],[158,63,112],[142,60,0],[142,63,0]]);
roll.pulse(21);assert.equal(events.length,4,"duplicate pulse must not retrigger");
roll.stop();roll.pulse(0);
roll.stop();assert.deepEqual(events.slice(4),[[158,60,96],[158,63,112],[142,60,0],[142,63,0]]);
roll.reset();assert.equal(roll.count,0);
roll.pulse(0);assert.equal(events.length,8,"fresh project cannot play old rehearsal notes");
console.log("Native WTS roll reuses pitch focus, targeted edits, MIDI gates and reset.");
