import assert from "node:assert/strict";
import {createState,receive} from "../web/logical-state.js";

const msg=(cmd,...data)=>Uint8Array.of(240,125,70,83,cmd,...data,247);
const base=[32,0,70,0,0,0,0,0,0,0,0,0,0,0,0];
const hello=msg(16,1,0),page=msg(17,16,4,7,1,0),patch=msg(22,...base,2,65);
const decoded=createState();
for(const packet of [hello,page,patch])assert.equal(receive(decoded,packet),1);
assert.deepEqual(decoded.synth.organ,{stops:2,speed:65});
receive(decoded,msg(17,16,5,7,2,0));
assert.equal(decoded.synth.organ,null,"new track must not show the old drawbars");
receive(decoded,msg(22,...base));
assert.equal(decoded.synth.organ,null,"old ENGINE packets have no Organ tail");
receive(decoded,msg(22,...base,4,65));
assert.equal(decoded.synth.organ,null,"invalid stop index must not draw");
receive(decoded,msg(22,...base,0,0));
assert.deepEqual(decoded.synth.organ,{stops:0,speed:0});
receive(decoded,msg(17,15,5,6,3,0));
receive(decoded,patch);
assert.equal(decoded.synth.organ,undefined,"non-Organ page cannot attach an Organ payload");

const labels=[],nodes=new Map();
const ctx=new Proxy({},{
  get(t,k){return k==="measureText"?s=>({width:s.length*8}):k==="fillText"?s=>labels.push(s):t[k]??(()=>{});},
});
globalThis.document={fonts:{ready:Promise.resolve()},getElementById(id){
  if(!nodes.has(id))nodes.set(id,{getContext:()=>ctx,clientWidth:844,clientHeight:390,
    addEventListener(type,fn){this[type]=fn;},setAttribute(){}});
  return nodes.get(id);
}};
globalThis.devicePixelRatio=1;globalThis.requestAnimationFrame=fn=>fn();globalThis.addEventListener=()=>{};
await import("../web/second-screen.js");
async function replay(packets){
  labels.length=0;
  const stream=Uint8Array.from(packets.flatMap(p=>Array.from(p)));
  nodes.get("file").change({target:{files:[{name:"organ.syx",arrayBuffer:async()=>stream.buffer}]}});
  await new Promise(resolve=>setImmediate(resolve));
}
await replay([hello,page,patch]);
for(const label of ["·  ORGAN","Gospel","3.8 Hz","K1  Stops","K2  Rotor","16'","8'","4'","2 2/3'","2'"])
  assert.ok(labels.includes(label),label);
await replay([hello,page,msg(22,...base)]);
assert.ok(!labels.includes("K2  Rotor"),"legacy payload keeps the phrase fallback");
console.log("Organ browser: registration and rotor, new page reset, legacy fallback");
