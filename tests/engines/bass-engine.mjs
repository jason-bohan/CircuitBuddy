// The Bass engine (type 4) in the bridge: assignment, patch to and from the FM-1, routing and recall (M4).
import assert from "node:assert/strict";
import {engineSlots,validBassPatch,fullBassPatch,validateSlots} from "../../web/engine-slots.js";

const saved=new Map(),sent=[];
const storage={getItem:k=>saved.get(k),setItem:(k,v)=>saved.set(k,v)};
const kit={binding:()=>({pack:7,project:5}),drumNote:()=>{},showKit:()=>{}};
const connect=()=>engineSlots({storage,kit,fm:{send:m=>sent.push(m)},report:()=>{}});
const same=(a,b)=>a.join()===b.join();

// Patch validation: cutoff 0-127, resonance 0-127, poly 0-1, arp 0-3, then (the 303-class engine) env mod, decay,
// accent, drive, wave and slide 0-127 (firmware/bass.h, SysEx 72 / 73, docs/BASS_ENGINE.md). Four fields or ten.
const acid=[80,52,96,24,0,64];                                                // Classic Acid's extras
assert(validBassPatch([62,38,0,0]) && validBassPatch([0,0,0,0]) && validBassPatch([127,127,1,3]));
assert(validBassPatch([62,38,0,0,...acid]) && validBassPatch([127,127,1,3,127,127,127,127,127,127]));
for(const bad of [[128,0,0,0],[0,128,0,0],[0,0,2,0],[0,0,0,4],[0,0,0,-1],[1.5,0,0,0],[62,38,0],"x",
  [62,38,0,0,80],[62,38,0,0,...acid,1],[62,38,0,0,80,52,96,24,0,128],[62,38,2,0,...acid],[62,38,0,0,80,52,96,24,-1,64]])assert(!validBassPatch(bad),String(bad));
assert.deepEqual(fullBassPatch([30,100,1,3]),[30,100,1,3,...acid]);          // an old patch gets Classic Acid's extras

// Assign Bass to track 4 (slot index 3) from the FM-1's slot picker.
let rack=connect();rack.project();
rack.receiveCR([175,119,11]);
assert.deepEqual(sent.at(-1),[240,125,67,66,65,3,0,247]);
rack.receiveFM([240,125,67,66,66,3,4,247]);
assert.equal(rack.snapshot()[3].type,4);
assert.deepEqual(rack.snapshot()[3].patch,[62,38,0,0,...acid]);             // cutoff 62, resonance 38, mono, arp off, Classic Acid
assert(sent.some(m=>same(m,[240,125,67,66,72,3,62,38,0,0,...acid,247])));   // all ten fields sent to the FM-1

// The FM-1 reports a change (73, ten fields): cutoff 20, resonance 110, Poly 4, arp up-down, Squelch's extras.
rack.receiveFM([240,125,67,66,73,3,20,110,1,3,112,40,118,40,0,64,247]);
assert.deepEqual(rack.snapshot()[3].patch,[20,110,1,3,112,40,118,40,0,64]);
rack.receiveFM([240,125,67,66,73,3,20,110,2,3,112,40,118,40,0,64,247]);     // poly 2: ignored
rack.receiveFM([240,125,67,66,73,3,20,110,1,4,112,40,118,40,0,64,247]);     // arp 4: ignored
rack.receiveFM([240,125,67,66,73,3,20,110,1,3,112,40,118,40,0,247]);        // nine fields: ignored
rack.receiveFM([240,125,67,66,73,4,1,1,0,0,1,1,1,1,1,1,247]);                // another slot's report: ignored
assert.deepEqual(rack.snapshot()[3].patch,[20,110,1,3,112,40,118,40,0,64]);
// An FM-1 from before the 303-class engine reports four fields (11 bytes): the extras stay as they were.
rack.receiveFM([240,125,67,66,73,3,21,110,1,3,247]);
assert.deepEqual(rack.snapshot()[3].patch,[21,110,1,3,112,40,118,40,0,64]);
rack.receiveFM([240,125,67,66,73,3,20,110,1,3,112,40,118,40,0,64,247]);

// Pads and FM-1 keys on the Bass lane play through the slot's channel: track 4 = channel 9 (0x99 / 0x89).
rack.receiveCR([164,0,100]);
assert.deepEqual(sent.at(-1),[153,60,100]);
rack.receiveCR([164,0,0]);
assert.deepEqual(sent.at(-1).slice(0,2),[137,60]);
rack.stop();

// Recall: the slot comes back as Bass with its patch, and the FM-1 is sent that patch again.
sent.length=0;
rack=connect();rack.project();
assert.equal(rack.snapshot()[3].type,4);
assert.deepEqual(rack.snapshot()[3].patch,[20,110,1,3,112,40,118,40,0,64]);
assert(sent.some(m=>same(m,[240,125,67,66,72,3,20,110,1,3,112,40,118,40,0,64,247])));
rack.stop();

// An old project with a four-field patch: it loads as saved, and the FM-1 is sent the ten fields with Classic Acid's extras.
sent.length=0;
const stored=[...saved.keys()].find(k=>saved.get(k).includes("[20,110,1,3,112,40,118,40,0,64]"));
saved.set(stored,saved.get(stored).replace("[20,110,1,3,112,40,118,40,0,64]","[30,100,1,3]"));
rack=connect();rack.project();
assert.deepEqual(rack.snapshot()[3].patch,[30,100,1,3]);                    // not rewritten until the FM-1 reports
assert(sent.some(m=>same(m,[240,125,67,66,72,3,30,100,1,3,...acid,247])));
rack.stop();

// The archive check accepts a Bass slot and refuses a bad Bass patch.
const phrase={version:1,bars:1,notes:{},automation:{}};
validateSlots([null,null,null,{type:4,patch:[20,110,1,3],phrase}]);
validateSlots([null,null,null,{type:4,patch:[20,110,1,3,112,40,118,40,0,64],phrase}]);
validateSlots([null,null,null,{type:4,phrase}]);                             // no patch yet: the defaults
assert.throws(()=>validateSlots([null,null,null,{type:4,patch:[20,110,1,4],phrase}]),/patch/);
assert.throws(()=>validateSlots([null,null,null,{type:4,patch:[1,64,0,48,0],phrase}]),/patch/);

assert.throws(()=>validateSlots([null,null,null,{type:4,patch:[20,110,1,3,112,40,118,40,0,128],phrase}]),/patch/);
console.log("Bass engine: assignment, patch both ways, channel routing, recall and archive validation passed.");
