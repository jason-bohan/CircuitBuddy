import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {OrganLoop} from "../../web/organ-loop.js";
const take=new OrganLoop();
for(const pitch of [53,57,60])take.attack(pitch,pitch,90,0);
take.finish(8);
for(const pitch of [58,62,65])take.attack(pitch,pitch,100,8);
take.move(8,121,4);take.finish(15);
const restored=OrganLoop.load(JSON.parse(JSON.stringify(take.snapshot())));
const bars=[];
for(let bar=0;bar<3;bar++){
  bars.push(Array.from({length:16},(_,i)=>restored.events(bar*16+i)));
}
assert.deepEqual(bars[0],bars[1]);assert.deepEqual(bars[1],bars[2]);
assert.deepEqual(bars[0][0].filter(e=>e.type==="on").map(e=>e.note),[53,57,60]);
assert.deepEqual(bars[0][8].filter(e=>e.type==="on").map(e=>e.note),[58,62,65]);
assert.deepEqual(bars[0][8].map(e=>e.type),["off","off","off","rotor","on","on","on"]);
assert.equal(bars[0][0][0].speed,4);assert.equal(bars[0][8][3].speed,121);
assert.equal(bars[0][15].length,3);
const edited=OrganLoop.load(take.snapshot()),originalNotes=structuredClone(edited.notes);
assert.equal(edited.moveRotorPoint(8,0),false,"occupied destination");
assert.equal(edited.moveRotorPoint(8,16),false,"outside the loop");
assert.equal(edited.moveRotorPoint(8,12),true);
assert.equal(edited.moveRotorPoint(8,11),false,"no source");
const recalled=OrganLoop.load(edited.snapshot());
assert.deepEqual(recalled.notes,originalNotes);
for(let tick=0;tick<48;tick++){
 const events=recalled.events(tick);
 assert.deepEqual(events.filter(e=>e.type==="rotor").map(e=>e.speed),
   tick%16===0?[4]:tick%16===12?[121]:[]);
 if(tick%16===8)assert.deepEqual(events.filter(e=>e.type==="on").map(e=>e.note),[58,62,65]);
}
assert.equal(edited.moveRotorPoint(0,4),true);
assert.equal(edited.events(0).find(e=>e.type==="rotor").speed,121,"carry the last speed into a fresh start");
take.attack(1,67,90,15);take.release(1,18);
assert.equal(take.notes.at(-1).gate,3);
take.attack(1,67,110,31);take.release(1,34);
assert.equal(take.notes.filter(n=>n.pitch===67).length,1);
assert.throws(()=>OrganLoop.load({...take.snapshot(),rotor:{16:1}}));
// Restore chord voicing, cross-boundary gates and rotor targets as one pass.
const overdub=OrganLoop.load(edited.snapshot()),before=overdub.snapshot();
overdub.beginPass(32);
overdub.attack(10,53,42,16);overdub.release(10,18);
overdub.attack(11,72,100,31);overdub.move(28,38,115);
assert.equal(overdub.undoLastPass(),false);
overdub.finish(35);
assert.equal(overdub.notes.find(n=>n.pitch===72).gate,4);
assert.equal(OrganLoop.load(overdub.snapshot()).canUndo,false);
overdub.beginPass(32);overdub.finish(48); // an empty pass keeps the prior undo
assert.equal(overdub.undoLastPass(),true);
assert.deepEqual(overdub.snapshot(),before);
assert.equal(overdub.undoLastPass(),false);
overdub.beginPass(16);overdub.move(4,65,4);overdub.finish(6);
assert.equal(overdub.moveRotorPoint(4,5),true);
assert.equal(overdub.undoLastPass(),false);
assert.equal(overdub.rotor[5],65);
// Moving a stored point while armed or overdubbing must not clear the pass.
const protectedTake=OrganLoop.load({length:16,notes:[{step:0,pitch:53,velocity:100,gate:7}],rotor:{8:121}});
const originalTake=protectedTake.snapshot();
protectedTake.beginPass(16);
assert.equal(protectedTake.moveRotorPoint(8,12),false,"armed marker move is refused");
protectedTake.attack(42,72,100,1);
assert.equal(protectedTake.moveRotorPoint(8,12),false,"recording marker move is refused");
protectedTake.move(6,68,0);
protectedTake.finish(7);
assert.equal(protectedTake.rotor[6],68,"a live Rotor turn still records");
assert.equal(protectedTake.rotor[8],121,"the saved marker did not move");
assert.equal(protectedTake.notes.find(n=>n.pitch===72).gate,6);
assert.equal(protectedTake.undoLastPass(),true);
assert.deepEqual(protectedTake.snapshot(),originalTake);
assert.equal(protectedTake.moveRotorPoint(8,12),true,"stopped marker moves still work");
const emptyLoop=new OrganLoop();
emptyLoop.beginPass(32);emptyLoop.finish(0);assert.equal(emptyLoop.length,16);assert.equal(emptyLoop.canUndo,false);
emptyLoop.beginPass(32);emptyLoop.attack(1,61,90,30);emptyLoop.finish(36);
assert.equal(emptyLoop.length,32);assert.ok(emptyLoop.undoLastPass());
assert.deepEqual(emptyLoop.snapshot(),new OrganLoop().snapshot());
// Check the actual renderer as well as the events sent by the transport.
globalThis.sampleRate=48000;
globalThis.currentFrame=0;
globalThis.AudioWorkletProcessor=class {constructor(){this.port={};}};
let Processor;
globalThis.registerProcessor=(_,type)=>{Processor=type;};
await import("../../web/organ-worklet.js");
const module=await WebAssembly.compile(readFileSync(new URL("../../web/organ.wasm",import.meta.url)));
const processor=new Processor({processorOptions:{module}});
const send=data=>processor.port.onmessage({data});
function block(){
  const channels=[new Float32Array(128),new Float32Array(128)];
  processor.process([], [channels]);globalThis.currentFrame+=128;
  return channels[0];
}
const on={type:"on",id:0x80000000,note:65,velocity:100};
send({type:"step",frame:60,events:[on]});
const first=block();
assert.ok(first.slice(0,60).every(v=>v===0));
assert.ok(first.slice(60).some(v=>v!==0));
send({type:"step",frame:2000,events:[on]});
send({type:"stopLoop"});
for(let i=0;i<24;i++)block();
assert.ok(block().every(v=>v===0),"Stop flushes queued attacks and lets the cabinet tail decay");
console.log("Organ chord gates, wrap, rotor phase, overdub, archive recall and audio-clock scheduling pass.");
