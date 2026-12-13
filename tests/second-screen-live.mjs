import assert from "node:assert/strict";

const nodes=new Map(), labels=[], positions=[];
const canvas=new Proxy({
  fillText(value,x,y){labels.push(value);positions.push([value,x,y,this.textAlign]);},
  measureText(value){return {width:value.length*8};}
},{get(target,key){return target[key] ?? (()=>{});}});
globalThis.document={fonts:{ready:Promise.resolve()},getElementById(id){
  if(!nodes.has(id))nodes.set(id,{getContext:()=>canvas,clientWidth:844,clientHeight:390,
    addEventListener(type,handler){this[type]=handler;},setAttribute(){}});
  return nodes.get(id);
}};
globalThis.requestAnimationFrame=callback=>callback();
globalThis.devicePixelRatio=1;globalThis.addEventListener=()=>{};
globalThis.setInterval=()=>0;
const input={name:"FM-1"},output={name:"FM-1",send(){}};
Object.defineProperty(globalThis,"navigator",{value:{requestMIDIAccess:async()=>({inputs:[input],outputs:[output]})},configurable:true});
await import("../web/second-screen.js");
await nodes.get("connect").click();
const send=(cmd,...payload)=>input.onmidimessage({data:[240,125,70,83,cmd,...payload,247]});
send(16,1,0);send(17,8,1,1,1,0);
nodes.get("follow").click();labels.length=0;
send(18,0,75,105,99,107);send(21,0,2,0,0,0);
assert.equal(labels.length,0);
nodes.get("follow").click();assert(labels.includes("Kick"));assert(labels.includes("FM-1 0 % · 2 dropouts"));
send(17,11,1,1,2,0);
positions.length=0;send(18,0,...Buffer.from("Buddy Backbeat"));
assert.deepEqual(positions.slice(0,4),[
  ["RHYTHM",56,12,"left"],["·  KIT",114,12,"left"],
  ["Buddy Backbeat",788,12,"right"],["TRACK 1",656,12,"right"]
]);
send(50,0,0,0,127,1,2,3,4,5,6,7); // unknown colour index falls back to pad 1
