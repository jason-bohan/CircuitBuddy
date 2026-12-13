import assert from "node:assert/strict";
import {mock} from "node:test";
import * as files from "../web/rhythm-sample.js";

let rows=Array.from({length:128},(_,i)=>({id:127-i,name:"Sample "+i})),reads=0;
let audioReads=0;
const frames=8192,wav=Buffer.alloc(44+2*frames);
wav.write("RIFF");wav.writeUInt32LE(wav.length-8,4);wav.write("WAVEfmt ",8);
wav.writeUInt32LE(16,16);wav.writeUInt16LE(1,20);wav.writeUInt16LE(1,22);
wav.writeUInt32LE(8000,24);wav.writeUInt32LE(16000,28);wav.writeUInt16LE(2,32);wav.writeUInt16LE(16,34);
wav.write("data",36);wav.writeUInt32LE(2*frames,40);wav.writeInt16LE(32767,wav.length-2);
globalThis.OfflineAudioContext=class {
  createBufferSource(){return {connect(){},start(){}};}
  createBuffer(_,n){const pcm=new Float32Array(n);return this.buffer={getChannelData:()=>pcm};}
  async startRendering(){return this.buffer;}
};
mock.module("../web/rhythm-sample.js",{exports:{...files,fetchRhythmSample:async()=>{audioReads++;return wav;},rhythmDirectory:async()=>{
  reads++;return rows.slice();
}}});
const {connectBridge}=await import("../web/fm1-bridge.js");
const header=[240,125,67,66];
const input=Object.assign(new EventTarget(),{name:"CircuitBuddy FM-1",state:"connected",open:async()=>{}});
const receive=data=>input.dispatchEvent(new MessageEvent("midimessage",{data:Uint8Array.from(data)}));
const sent=[];
let done;
const output={...input,send(data){
  sent.push(data);
  if([32,33,34,35,36,37].includes(data[4])){
    queueMicrotask(()=>{
      receive([...header,17,...data.slice(5,9),247]);
      if(data[4]===35)done();
    });
  }
}};
const access=Object.assign(new EventTarget(),{inputs:[input],outputs:[output]});
navigator.requestMIDIAccess=async()=>access;
globalThis.localStorage={getItem:()=>null,setItem(){}};
const disconnect=await connectBridge(()=>{});
assert(sent.some(packet=>packet.join()===[...header,5,1,1,1,1,1,1,1,247].join()));
let token=0;
async function browse(kind,...options){
  const start=sent.length;
  await new Promise((resolve,reject)=>{
    const timer=setTimeout(()=>reject(Error("Missing directory completion")),2000);
    done=()=>{clearTimeout(timer);resolve();};
    receive([...header,16,++token,0,kind,3,0,...options,247]);
  });
  return sent.slice(start);
}
const ids=packets=>packets.filter(p=>p[4]===32).map(p=>p[9]);
let packets=await browse(1,1,0);
assert.deepEqual(packets[0].slice(9,-1),[0,1,0]);assert.equal(ids(packets).length,16);
rows=rows.slice(0,20);
packets=await browse(1,2,7);
assert.deepEqual(ids(packets),Array.from({length:16},(_,i)=>15-i));assert.equal(reads,1);
packets=await browse(1,1,7); // fresh visit after directory shrinks
assert.deepEqual(packets[0].slice(9,-1),[20,0,1]);assert.deepEqual(ids(packets),[111,110,109,108]);
rows=[];packets=await browse(0,1,0);
assert.deepEqual(packets.map(p=>p[4]),[37,35]);assert.deepEqual(packets[0].slice(9,-1),[0,0,0]);
rows=Array.from({length:23},(_,i)=>({id:i,name:"Legacy "+i}));
packets=await browse(1,1);assert.equal(ids(packets).length,23);assert.equal(packets[0][4],32);
await browse(6,1);
const range=[token,0,3,0,0,126,127,127]; // tail, up to EOF
receive([...header,90,...range,247]);
const refined=sent.at(-1);
assert.deepEqual(refined.slice(0,13),[...header,91,...range]);
assert.equal(refined.length,214);
assert.deepEqual(refined.slice(-3),[64,127,247]);
assert(refined.slice(13,-3).every(v=>v===64));
// One visible frame is repeated across all columns, including the last.
receive([...header,90,token,0,3,0,126,127,127,127,247]);
assert(sent.at(-1).slice(13,-1).every(v=>v===127));
const before=sent.length;
receive([...header,90,token-1,...range.slice(1),247]);
receive([...header,90,token,0,3,1,...range.slice(4),247]);
receive([...header,90,token,0,3,0,0,0,0,0,247]);
assert.equal(sent.length,before);
assert.equal(audioReads,1);
disconnect();
console.log("Bridge directory paging, legacy clients and source-resolution zoom ranges passed.");
