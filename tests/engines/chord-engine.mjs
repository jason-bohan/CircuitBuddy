// The Chord engine (type 5) in the bridge: assignment, patch to and from the FM-1, routing and recall.
import assert from "node:assert/strict";
import {engineSlots,validChordPatch,validateSlots} from "../../web/engine-slots.js";

const saved=new Map(),sent=[];
const storage={getItem:k=>saved.get(k),setItem:(k,v)=>saved.set(k,v)};
const kit={binding:()=>({pack:7,project:5}),drumNote:()=>{},showKit:()=>{}};
const connect=()=>engineSlots({storage,kit,fm:{send:m=>sent.push(m)},report:()=>{}});

// Patch validation: quality 0-9, voicing 0-3, strum 0-3, tone 0-127.
assert(validChordPatch([0,0,0,90]) && validChordPatch([9,3,3,127]));
for(const bad of [[10,0,0,90],[0,4,0,90],[0,0,4,90],[0,0,0,128],[0,0,0],[0,0,0,-1],"x"])assert(!validChordPatch(bad),String(bad));

// Assign Chord to track 4 (slot index 3) from the FM-1's slot picker.
let rack=connect();rack.project();
rack.receiveCR([175,119,11]);
assert.deepEqual(sent.at(-1),[240,125,67,66,65,3,0,247]);
rack.receiveFM([240,125,67,66,66,3,5,247]);
assert.equal(rack.snapshot()[3].type,5);
assert.deepEqual(rack.snapshot()[3].patch,[0,0,0,90]);                       // Maj, Close, no strum
assert(sent.some(m=>m.join()===[240,125,67,66,96,3,0,0,0,90,247].join()));   // patch sent to the FM-1

// The FM-1 reports a turned knob (95): Min7, Drop 2, slow strum. The bridge keeps it.
rack.receiveFM([240,125,67,66,95,3,4,2,2,90,247]);
assert.deepEqual(rack.snapshot()[3].patch,[4,2,2,90]);
rack.receiveFM([240,125,67,66,95,3,12,2,2,90,247]);                          // out of range: ignored
assert.deepEqual(rack.snapshot()[3].patch,[4,2,2,90]);

// A pad on the Chord lane plays through the slot's channel (track 4 = channel 9), like Bass.
rack.receiveCR([164,0,100]);
assert.deepEqual(sent.at(-1),[153,60,100]);
rack.receiveCR([164,0,0]);
rack.stop();

// Recall: the slot comes back as Chord with its patch, and the FM-1 is sent that patch again.
sent.length=0;
rack=connect();rack.project();
assert.equal(rack.snapshot()[3].type,5);
assert.deepEqual(rack.snapshot()[3].patch,[4,2,2,90]);
assert(sent.some(m=>m.join()===[240,125,67,66,96,3,4,2,2,90,247].join()));
rack.stop();

// The archive check accepts a Chord slot and refuses a bad Chord patch.
const phrase={version:1,bars:1,notes:{},automation:{}};
validateSlots([null,null,null,{type:5,patch:[3,1,0,90],phrase}]);
assert.throws(()=>validateSlots([null,null,null,{type:5,patch:[3,9,0,90],phrase}]),/patch/);

console.log("Chord engine: assignment, patch both ways, channel routing, recall and archive validation passed.");
