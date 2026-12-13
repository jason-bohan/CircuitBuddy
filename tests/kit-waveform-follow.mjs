import assert from "node:assert/strict";
import {mock} from "node:test";
import {wavePreview,cropRhythmWave} from "../web/rhythm-sample.js";

const rows=[{id:0,name:"Kick.wav"},{id:1,name:"Snare.wav"}];
const image=new Uint8Array(0x29484);
// An eight-second sample with a transient at the very end exceeds FM-1 sample RAM.
const framesInFile=8*48000;
const wav=Buffer.alloc(44+2*framesInFile);
wav.write("RIFF");wav.writeUInt32LE(wav.length-8,4);wav.write("WAVEfmt ",8);
wav.writeUInt32LE(16,16);wav.writeUInt16LE(1,20);wav.writeUInt16LE(1,22);
wav.writeUInt32LE(48000,24);wav.writeUInt32LE(96000,28);
wav.writeUInt16LE(2,32);wav.writeUInt16LE(16,34);
wav.write("data",36);wav.writeUInt32LE(2*framesInFile,40);wav.writeInt16LE(32767,wav.length-2);
image.set(Buffer.from("RUSE"));
image[0x28ced]=1;
let projectReads=0,savedCrop,failWrite=false;const controls=[];
mock.module("../web/rhythm-sample.js",{exports:{
  rhythmDirectory:async()=>rows, rhythmProjects:async()=>[],
  fetchRhythmProject:async()=>{projectReads++;return image;},
  fetchRhythmSample:async()=>wav,wavePreview,cropRhythmWave,
  saveRhythmTake:async(access,id,name,bytes)=>{
    if(failWrite)throw Error("Card full");
    savedCrop=bytes;return {id:12,name:"12_"+name+".wav"};
  }
}});
const {rhythmKit}=await import("../web/rhythm-kit.js");
const input=Object.assign(new EventTarget(),{name:"Circuit Rhythm",state:"connected",open:async()=>{}});
const settings=new Uint8Array(27);
settings.set([240,0,32,41,1,99,9,0,1,2,3,4,5,6,7]);
settings[25]=7;settings[26]=247;
const output={name:input.name,state:"connected",send:d=>{
  if(d[0]!==240){controls.push(d);return;}
  assert.deepEqual(d,[240,0,32,41,1,99,73,247]); // only a read of the current settings
  input.dispatchEvent(new MessageEvent("midimessage",{data:settings}));
}};
const saved=JSON.stringify({pack:7,project:5});
globalThis.localStorage={getItem:()=>saved,setItem:(_,value)=>assert.equal(value,saved)};
const frames=[];
const kit=rhythmKit({inputs:[input],outputs:[output]},{send:d=>frames.push(d)},()=>{});
kit.receive([175,119,1]);
kit.receive([175,119,2]); // Change focus while the project is being read.
await new Promise(resolve=>setImmediate(resolve));
assert.equal(projectReads,1);
assert.equal(frames.length,1);
assert.deepEqual(frames[0].slice(4,10),[52,1,1,0,0,9]);
assert.equal(String.fromCharCode(...frames[0].slice(10,19)),"Snare.wav");
assert.equal(frames[0].slice(19,-2).length,200);
assert.equal(frames[0].at(-3),127); // Last column includes the final PCM frame.
settings[9]=13;
kit.receive(settings);
assert.deepEqual(kit.binding(),{pack:7,project:5});
kit.receive([175,119,1]);
await new Promise(resolve=>setImmediate(resolve));
assert.equal(projectReads,1);
assert.equal(frames.at(-1)[4],52);
kit.receive([175,116,2]);
assert.ok(frames.some(d=>d[4]===59)); // Finger-drum pad still opens the map.

kit.receive([175,119,1]); // edit the kick and save its last quarter to pad 2
await new Promise(resolve=>setImmediate(resolve));
const request=[240,125,67,66,69,1,0,7,0,0,1,0,96,127,127,247];
failWrite=true;
await kit.savePad(request);assert.equal(controls.length,0);
failWrite=false;
await kit.savePad(request);
const first=Math.floor(framesInFile*12288/16383);
assert.deepEqual(savedCrop.subarray(44),new Uint8Array(wav.subarray(44+2*first)));
assert.deepEqual(controls,[[177,8,12],[177,22,0],[177,86,0],[177,23,127],[177,87,127]]);
console.log("Full-source crop, write failure recovery and destination-only assignment passed.");
