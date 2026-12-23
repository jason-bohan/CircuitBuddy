import assert from "node:assert/strict";
import {createState,receive,buddyCategory} from "../../web/logical-state.js";

const msg=(cmd,...p)=>Uint8Array.of(240,125,70,83,cmd,...p,247);
const hello=msg(16,1,0), page=(rev)=>msg(17,18,0,9,rev,0);
const title=msg(18,0,...Buffer.from("Blunt"));
const knobs=[81,12,1,4,0,38,127,38,15,20,1,100,95,89,127,0,127,0,127,63];
const phases=[0,0,0,2,3,1,0,0],pitches=[0,0,0,60,64,0,0,0];
const payload=(rev,values=knobs)=>[rev,0,27,3,12,3,4,12,61,5,56,0,...values,...phases,...pitches];
const state=createState();
for(const p of [hello,page(1),title]) assert.equal(receive(state,p),1);
assert.equal(receive(state,msg(0x35,...payload(1))),1,"full Buddy Play snapshot");
assert.equal(state.buddy.preset,27);
assert.equal(state.buddy.pitchRange,12);
assert.equal(state.buddy.modMs,701);
assert.deepEqual(state.buddy.knobs,knobs);
assert.deepEqual(state.buddy.phases,phases);
assert.deepEqual(state.buddy.pitches,pitches);
const stale=state.buddy;
assert.equal(receive(state,msg(0x35,...payload(2))),0);
assert.strictEqual(state.buddy,stale);
assert.equal(receive(state,msg(0x35,...payload(1).slice(0,-1))),0);
const bad=payload(1);bad[32]=3; // lane 1 not selected
assert.equal(receive(state,msg(0x35,...bad)),0);
receive(state,page(2));assert.equal(state.buddy,null);
assert.equal(receive(state,msg(0x35,...payload(1))),0,"old revision refused");
receive(state,msg(0x35,...payload(2)));assert.equal(state.buddy.knobs[0],81);
receive(state,msg(17,0,2,2,3,0));assert.equal(state.buddy,null);
assert.equal(receive(state,msg(0x35,...payload(3))),0,"wrong page refused");

const labels=[],nodes=new Map();
const ctx=new Proxy({},{get(t,k){return k==="measureText"?s=>({width:s.length*8}):k==="fillText"?s=>labels.push(s):t[k]??(()=>{});}});
globalThis.document={fonts:{ready:Promise.resolve()},getElementById(id){
  if(!nodes.has(id)) nodes.set(id,{getContext:()=>ctx,clientWidth:844,clientHeight:390,
    addEventListener(type,fn){this[type]=fn;},setAttribute(){}});
  return nodes.get(id);
}};
globalThis.devicePixelRatio=1;globalThis.requestAnimationFrame=fn=>fn();globalThis.addEventListener=()=>{};
await import("../../web/second-screen.js");
async function replay(packets){
  labels.length=0;
  const stream=Uint8Array.from(packets.flatMap(p=>Array.from(p)));
  nodes.get("file").change({target:{files:[{name:"buddy.syx",arrayBuffer:async()=>stream.buffer}]}});
  await new Promise(resolve=>setImmediate(resolve));
}
await replay([hello,page(1),title,msg(0x35,...payload(1))]);
assert.ok(labels.includes("Pad"),"Blunt (preset 27) is in the Pad category");
assert.ok(labels.includes("Pack 5"));
for(const name of ["BUDDY PLAY","Blunt","Cutoff","Resonance","Filter Env","Bloom","Attack","Decay","Sustain","Release","Reverb","Delay","Compressor","Output","Pitch","Mod","Stereo Pairs","Voices","Chorus","Cassette","Spinner","Freeze","C4","E4","Free"])
  assert.ok(labels.some(x=>x.includes(name)),name);
await replay([hello,page(1)]);
assert.ok(labels.some(x=>x.includes("Waiting for Buddy Play state")));
assert.ok(!labels.includes("Cutoff"),"do not invent default controls");
const oneShot=payload(1);oneShot[5]=1;
await replay([hello,page(1),title,msg(0x35,...oneShot)]);
assert.ok(labels.includes("One-shot"),"ready one-shot is not mislabelled loop");
assert.ok(!labels.includes("Loop"));
const pending=payload(1);pending[5]=0;
await replay([hello,page(1),title,msg(0x35,...pending)]);
assert.ok(labels.some(x=>x.includes("Finding preset on Rhythm")));
assert.ok(!labels.includes("Cutoff"),"unready preset does not draw controls");
assert.ok(!labels.includes("One-shot"),"unready preset does not guess voice mode");
assert.deepEqual([0,9,10,24,25,45,46,58,59,70,71,80].map(buddyCategory),
  ["Lead","Lead","Bass","Bass","Pad","Pad","Keys","Keys","SFX","SFX","Kits","Kits"]);
assert.equal(buddyCategory(127),"","unknown preset has no category");
const unknown=payload(1);unknown[2]=127;
await replay([hello,page(1),title,msg(0x35,...unknown)]);
assert.ok(!["Lead","Bass","Pad","Keys","SFX","Kits"].some(x=>labels.includes(x)),"no category invented");

// File reads can complete out of order, even after the player resumes Follow.
function delayedCapture(){
  let resolve,reject;
  const bytes=new Promise((ok,fail)=>{resolve=ok;reject=fail;});
  const file={name:"slow.syx",arrayBuffer:()=>bytes};
  const done=nodes.get("file").change({target:{files:[file]}});
  return {resolve,reject,done};
}
const slow=delayedCapture();
await replay([hello,page(1),title,msg(0x35,...payload(1))]);
const status=nodes.get("status");
assert.ok(labels.some(x=>x.includes("Blunt")));
labels.length=0;
slow.resolve(page(2).buffer);
await slow.done;
assert.equal(labels.length,0,"an older capture cannot repaint the newer preset");
assert.match(status.textContent,/^buddy\.syx/);

const broken=delayedCapture();
broken.reject(Error("file unavailable"));
await broken.done;
assert.match(status.textContent,/slow\.syx/);
assert.equal(labels.length,0,"a failed read preserves the displayed preset");
await replay([]);
assert.match(status.textContent,/No display messages/);
assert.equal(labels.length,0,"empty recordings preserve the displayed preset");

const interrupted=delayedCapture();
nodes.get("follow").click();
labels.length=0;
interrupted.resolve(page(2).buffer);
await interrupted.done;
assert.equal(labels.length,0,"a delayed capture cannot override Follow");
console.log("Buddy Play browser: all 20 controls, voice lanes, revision and page validation");
