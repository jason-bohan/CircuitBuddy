import assert from "node:assert/strict";
import {mock} from "node:test";
import {rhythmPhraseWave} from "../web/take-save.js";
import {wavePreview,cropRhythmWave} from "../web/rhythm-sample.js";

const pcm=rhythmPhraseWave([[1,1,-1,.25],[-1,1,-1,.75]]);
const view=new DataView(pcm.buffer);
assert.deepEqual([0,1,2,3].map(i=>view.getInt16(44+2*i,true)),[0,32767,-32768,16384]);
assert.equal(wavePreview(pcm,1).rate,48000);
assert.throws(()=>rhythmPhraseWave([new Float32Array(30*48000+1)]));
const project=new Uint8Array(0x29484);project.set(Buffer.from("RUSE"));
const input=Object.assign(new EventTarget(),{name:"Circuit Rhythm",state:"connected",open:async()=>{}});
const settings=new Uint8Array(27);settings.set([240,0,32,41,1,99,9,0,1,2,3,4,5,6,7]);settings[25]=4;
const controls=[];
const output={name:input.name,state:"connected",send(m){
  if(m[0]===240)input.dispatchEvent(new MessageEvent("midimessage",{data:settings}));
  else controls.push(m);
}};
let beforeReturn=()=>{};
mock.module("../web/rhythm-sample.js",{exports:{
  fetchRhythmProject:async()=>project,fetchRhythmSample:async()=>pcm,
  rhythmDirectory:async()=>[],rhythmProjects:async()=>[],wavePreview,cropRhythmWave,
  saveRhythmTake:async(access,pack,name,bytes)=>{
    assert.equal(pack,4);assert.equal(name,"WTS");assert.deepEqual(bytes,pcm);
    beforeReturn();return {id:11,name:"11_WTS.wav"};
  }
}});
globalThis.localStorage={setItem(){},getItem(){return null;}};
const {rhythmKit}=await import("../web/rhythm-kit.js");
const kit=rhythmKit({inputs:[input],outputs:[output]},{send(){}},()=>{});
await kit.follow(4,2);
const save=()=>kit.printPhrase(4,3,"WTS",async()=>pcm);
assert.equal((await save()).assigned,true);
assert.deepEqual(controls,[[179,8,11],[179,22,0],[179,86,0],[179,23,127],[179,87,127]]);
controls.length=0;
beforeReturn=()=>{throw Error("Verification failed");};
await assert.rejects(save(),/Verification failed/);assert.deepEqual(controls,[]);
beforeReturn=()=>{settings[25]=5;};
assert.equal((await save()).assigned,false);assert.deepEqual(controls,[]);
console.log("Phrase downmix, destination-only routing, verified save and stale-pack protection passed.");
