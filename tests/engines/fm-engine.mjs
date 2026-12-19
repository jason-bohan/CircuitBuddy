// The FM engine (type 6) in the bridge: assignment, patch to and from the FM-1, routing and recall.
import assert from "node:assert/strict";
import {engineSlots,validFMPatch,validateSlots} from "../../web/engine-slots.js";

const saved=new Map(),sent=[];
const storage={getItem:k=>saved.get(k),setItem:(k,v)=>saved.set(k,v)};
const kit={binding:()=>({pack:7,project:5}),drumNote:()=>{},showKit:()=>{}};
const connect=()=>engineSlots({storage,kit,fm:{send:m=>sent.push(m)},report:()=>{}});

assert(validFMPatch([1,64,0,48]) && validFMPatch([7,127,127,127]));
for(const bad of [[8,0,0,0],[0,128,0,0],[0,0,128,0],[0,0,0,128],[1,64,0],"x"])assert(!validFMPatch(bad),String(bad));

let rack=connect();rack.project();
rack.receiveCR([175,119,11]);
rack.receiveFM([240,125,67,66,66,3,6,247]);
assert.equal(rack.snapshot()[3].type,6);
assert.deepEqual(rack.snapshot()[3].patch,[1,64,0,48]);
assert(sent.some(m=>m.join()===[240,125,67,66,92,3,1,64,0,48,247].join()));   // patch to the FM-1

rack.receiveFM([240,125,67,66,84,3,5,100,32,95,247]);                        // the FM-1 reports a change
assert.deepEqual(rack.snapshot()[3].patch,[5,100,32,95]);
rack.receiveFM([240,125,67,66,84,3,9,100,32,95,247]);                        // ratio 9: ignored
assert.deepEqual(rack.snapshot()[3].patch,[5,100,32,95]);

rack.receiveCR([164,0,100]);
assert.deepEqual(sent.at(-1),[153,60,100]);                                  // track 4 plays on channel 9
rack.receiveCR([164,0,0]);rack.stop();

sent.length=0;rack=connect();rack.project();
assert.equal(rack.snapshot()[3].type,6);
assert.deepEqual(rack.snapshot()[3].patch,[5,100,32,95]);
assert(sent.some(m=>m.join()===[240,125,67,66,92,3,5,100,32,95,247].join()));
rack.stop();

const phrase={version:1,bars:1,notes:{},automation:{}};
validateSlots([null,null,null,{type:6,patch:[1,64,0,48],phrase}]);
assert.throws(()=>validateSlots([null,null,null,{type:6,patch:[8,64,0,48],phrase}]),/patch/);
console.log("FM engine: assignment, patch both ways, channel routing, recall and archive validation passed.");
