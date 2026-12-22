import assert from "node:assert/strict";
import {mock} from "node:test";
import {wavePreview,cropRhythmWave} from "../../web/rhythm-sample.js";

const rows=[{id:0,name:"Kick.wav"},{id:1,name:"Snare.wav"}];
const image=new Uint8Array(0x29484);
// An eight-second sample with a transient at the very end exceeds FM-1 sample RAM.
const framesInFile=8*48000;
function sourceWav(count){
  const bytes=Buffer.alloc(44+2*count);
  bytes.write("RIFF");bytes.writeUInt32LE(bytes.length-8,4);bytes.write("WAVEfmt ",8);
  bytes.writeUInt32LE(16,16);bytes.writeUInt16LE(1,20);bytes.writeUInt16LE(1,22);
  bytes.writeUInt32LE(48000,24);bytes.writeUInt32LE(96000,28);
  bytes.writeUInt16LE(2,32);bytes.writeUInt16LE(16,34);
  bytes.write("data",36);bytes.writeUInt32LE(2*count,40);bytes.writeInt16LE(32767,bytes.length-2);
  return bytes;
}
const wav=sourceWav(framesInFile);
image.set(Buffer.from("RUSE"));
image[0x28ced]=1;
let projectReads=0,savedCrop,failWrite=false,disconnectAfterWrite=false,writeCalls=0;
let currentWav=wav,beforeFileStart,afterFileVerified;
const controls=[];
mock.module("../../web/rhythm-sample.js",{exports:{
  rhythmDirectory:async()=>rows, rhythmProjects:async()=>[],
  fetchRhythmProject:async()=>{projectReads++;return image;},
  fetchRhythmSample:async()=>currentWav,wavePreview,cropRhythmWave,
  saveRhythmTake:async(access,id,name,bytes,current)=>{
    await beforeFileStart?.(current);
    writeCalls++;
    if(failWrite)throw Error("Card full");
    savedCrop=bytes;
    if(disconnectAfterWrite)output.state="disconnected";
    afterFileVerified?.();
    return {id:12,name:"12_"+name+".wav"};
  }
}});
const {rhythmKit}=await import("../../web/rhythm-kit.js");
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
const frames=[],reports=[];
const kit=rhythmKit({inputs:[input],outputs:[output]},{send:d=>frames.push(d)},text=>reports.push(text));
kit.receive([175,119,1]);
await new Promise(resolve=>setImmediate(resolve));
assert.equal(projectReads,0,"A cold drum tap cannot restore a saved binding");
assert.deepEqual(frames,[]);
const following=kit.follow(7,5,0); // Explicit confirmation from the player.
kit.receive([175,119,2]); // Change focus while the project is being read.
await following;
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
await kit.savePad(request,wav);assert.equal(controls.length,0);
failWrite=false;
await kit.savePad(request,wav);
const first=Math.floor(framesInFile*12288/16383);
assert.deepEqual(savedCrop.subarray(44),new Uint8Array(wav.subarray(44+2*first)));
assert.deepEqual(controls,[[177,8,12],[177,22,0],[177,86,0],[177,23,127],[177,87,127]]);

const wholeSource=[240,125,67,66,69,9,0,7,0,0,1,0,0,127,127,247];
const saveMessage=()=>{
  const ack=frames.findLast(d=>d[4]===70 && d[5]===9 && d[6]===0);
  assert.ok(ack,"Expected save response for request 9");
  return String.fromCharCode(...ack.slice(7,-1));
};
async function newSource(count){
  output.state="connected";
  currentWav=sourceWav(count);
  await kit.follow(7,5,0);
  await new Promise(resolve=>setImmediate(resolve));
  controls.length=0;frames.length=0;reports.length=0;savedCrop=undefined;writeCalls=0;
}
const limit=30*48000;
await newSource(limit+1);
await kit.savePad(wholeSource,currentWav);
assert.equal(saveMessage(),"Crop exceeds 30 seconds.");
assert.equal(writeCalls,0);
assert.deepEqual(controls,[]);
assert.deepEqual(kit.sampleRefs().slice(0,2),[0,1]);

await newSource(limit);
disconnectAfterWrite=true;
await kit.savePad(wholeSource,currentWav);
assert.equal(writeCalls,1);
assert.equal(wavePreview(savedCrop,1).count,limit);
assert.equal(saveMessage(),"WAV saved; pad not assigned.");
assert.match(reports.at(-1),/^Saved .+\. Reconnect to assign the track\.$/);
assert.deepEqual(controls,[]);
assert.deepEqual(kit.sampleRefs().slice(0,2),[0,1]);

// Reconnect must not replay the skipped assignment.
output.state="connected";
await kit.follow(7,5,0);
assert.deepEqual(controls,[]);
assert.deepEqual(kit.sampleRefs().slice(0,2),[0,1]);

disconnectAfterWrite=false;
await newSource(64);
let currentSource=true;
beforeFileStart=async stillCurrent=>{
  assert.equal(stillCurrent(),true);
  await Promise.resolve(); // The Rhythm file queue yields to a newer take.
  currentSource=false;
  if(!stillCurrent())throw Error("Source changed before write");
};
await assert.rejects(kit.printPhrase(7,1,"New take",async()=>currentWav,()=>currentSource),/Source changed before write/);
assert.equal(writeCalls,0);
assert.deepEqual(controls,[]);

beforeFileStart=undefined;
currentSource=true;
afterFileVerified=()=>{currentSource=false;};
const exported=await kit.printPhrase(7,1,"Take already written",async()=>currentWav,()=>currentSource);
assert.equal(exported.assigned,false);
assert.equal(writeCalls,1,"Do not undo or retry an already verified file");
assert.deepEqual(controls,[],"A superseded source may not replace a pad");
console.log("Crop limit, write failure, disconnect and stale print safeguards passed.");
