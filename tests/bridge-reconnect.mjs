import assert from "node:assert/strict";
import {mock} from "node:test";
import * as clips from "../web/rhythm-sample.js";

const project=new Uint8Array(0x29484);
project.set(new TextEncoder().encode("RUSE"));
let projectReads=0,readSample;
mock.module("../web/rhythm-sample.js",{exports:{...clips,rhythmDirectory:async()=>[],fetchRhythmProject:async()=>{
  projectReads++;return project;
},fetchRhythmSample:()=>readSample()}});
const {connectBridge}=await import("../web/fm1-bridge.js");
const port=name=>Object.assign(new EventTarget(),{name,state:"connected",open:async()=>{}});
const input=port("CircuitBuddy FM-1"),rhythmIn=port("Circuit Rhythm");
const emit=(target,data)=>target.dispatchEvent(new MessageEvent("midimessage",{data:Uint8Array.from(data)}));
const header=[240,125,67,66],sent=[];
let skipAck;
const fmOut={name:input.name,state:"connected",open:async()=>{},send:d=>{
  sent.push(Array.from(d));
  if(d[0]===240 && d[5]!==skipAck && [33,35].includes(d[4]))queueMicrotask(()=>emit(input,[...header,17,...d.slice(5,9),247]));
}};
const settings=new Uint8Array(27);
settings.set([240,0,32,41,1,99,9,0,1,2,3,4,5,6,7]);
settings[25]=7;settings[26]=247;
const rhythmOut={name:rhythmIn.name,state:"connected",send:d=>{
  if(d[6]===73)emit(rhythmIn,settings);
}};
const access=Object.assign(new EventTarget(),{inputs:[input,rhythmIn],outputs:[fmOut,rhythmOut]});
navigator.requestMIDIAccess=async()=>access;
const drafts=new Map([["circuitbuddy.rhythm.followProject",JSON.stringify({pack:7,project:5})]]);
globalThis.localStorage={getItem:k=>drafts.get(k)??null,setItem:(k,v)=>drafts.set(k,v)};
const settle=()=>new Promise(resolve=>setImmediate(resolve));
let kit;
const close=await connectBridge(()=>{},undefined,undefined,value=>{kit=value;});
try{
  await settle();
  assert.deepEqual(kit.binding(),{pack:7,project:5});
  emit(rhythmIn,[175,119,11]);
  emit(input,[240,125,67,66,66,3,6,247]);
  const notes=()=>sent.filter(d=>d.length===3 && [0x89,0x99].includes(d[0]));
  emit(rhythmIn,[165,24,96]);
  assert.deepEqual(notes(),[[153,29,96]]);

  // Web MIDI can report the two ports separately. The input object is unchanged.
  rhythmOut.state="disconnected";
  access.dispatchEvent(new Event("statechange"));
  assert.deepEqual(notes(),[[153,29,96],[137,29,0]]);
  assert.equal(kit.binding(),null);
  emit(rhythmIn,[165,26,90]);
  assert.equal(notes().length,2);

  rhythmOut.state="connected";
  access.dispatchEvent(new Event("statechange"));
  access.dispatchEvent(new Event("statechange"));
  await settle();
  assert.deepEqual(kit.binding(),{pack:7,project:5});
  emit(rhythmIn,[175,119,11]);
  emit(rhythmIn,[165,26,90]);
  emit(rhythmIn,[165,26,0]);
  assert.deepEqual(notes(),[[153,29,96],[137,29,0],[153,31,90],[137,31,0]]);

  // The same port objects can reappear before an earlier open() resolves.
  const change=state=>{rhythmOut.state=state;access.dispatchEvent(new Event("statechange"));};
  change("disconnected");
  let finishOldOpen;
  rhythmIn.open=()=>new Promise(resolve=>{finishOldOpen=resolve;});
  change("connected");
  change("disconnected");
  rhythmIn.open=async()=>{};
  change("connected");
  await settle();
  assert.deepEqual(kit.binding(),{pack:7,project:5});
  const reads=projectReads;
  finishOldOpen();
  await settle();
  assert.equal(projectReads,reads,"Stale open must not refollow a live session");

  // An overview read may finish after reconnecting to the same pack and port IDs.
  const wav=Buffer.alloc(52);
  wav.write("RIFF");wav.writeUInt32LE(44,4);wav.write("WAVEfmt ",8);
  wav.writeUInt32LE(16,16);wav.writeUInt16LE(1,20);wav.writeUInt16LE(1,22);
  wav.writeUInt32LE(48000,24);wav.writeUInt32LE(96000,28);
  wav.writeUInt16LE(2,32);wav.writeUInt16LE(16,34);wav.write("data",36);wav.writeUInt32LE(8,40);
  const request=token=>emit(input,[...header,16,token,0,4,7,0,247]);
  const overview=token=>sent.filter(d=>d[0]===240 && d[5]===token && [33,35].includes(d[4])).map(d=>d[4]);
  let finishOldRead;
  readSample=()=>new Promise(resolve=>{finishOldRead=resolve;});
  request(40);
  await settle();
  change("disconnected");
  change("connected");
  await settle();
  finishOldRead(wav);
  await settle();
  assert.deepEqual(overview(40),[],"A previous connection's WAV must never reach the panel");

  readSample=async()=>wav;
  request(41);
  await settle();
  assert.deepEqual(overview(41),[33,35]);

  skipAck=42;
  request(42);
  await settle();
  assert.deepEqual(overview(42),[33]);
  change("disconnected");
  change("connected");
  request(43);
  await settle();
  assert.deepEqual(overview(42),[33],"The interrupted request must not retry or complete");
  assert.deepEqual(overview(43),[33,35],"The fresh request must not wait for an old ACK timeout");
}finally{
  close();
}
console.log("Partial Rhythm disconnect releases held pitches and reconnects once.");
