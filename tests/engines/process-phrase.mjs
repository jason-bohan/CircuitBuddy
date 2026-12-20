import assert from "node:assert/strict";
import {mock} from "node:test";
import {rhythmPhraseWave} from "../../web/take-save.js";
import {wavePreview,cropRhythmWave} from "../../web/rhythm-sample.js";

const pcm=rhythmPhraseWave([[1,1,-1,.25],[-1,1,-1,.75]]);
const view=new DataView(pcm.buffer);
assert.deepEqual([0,1,2,3].map(i=>view.getInt16(44+2*i,true)),[0,32767,-32768,16384]);
assert.equal(wavePreview(pcm,1).rate,48000);
assert.throws(()=>rhythmPhraseWave([new Float32Array(30*48000+1)]));
const project=new Uint8Array(0x29484);project.set(Buffer.from("RUSE"));
const input=Object.assign(new EventTarget(),{name:"Circuit Rhythm",state:"connected",open:async()=>{}});
const settings=new Uint8Array(27);settings.set([240,0,32,41,1,99,9,0,1,2,3,4,5,6,7]);settings[25]=4;settings[26]=247;
const controls=[];
const output={name:input.name,state:"connected",send(m){
  if(m[0]===240)input.dispatchEvent(new MessageEvent("midimessage",{data:settings}));
  else controls.push(m);
}};
let beforeReturn=()=>{},readProject=async()=>project,cardWrites=0;
mock.module("../../web/rhythm-sample.js",{exports:{
  fetchRhythmProject:(...args)=>readProject(...args),fetchRhythmSample:async()=>pcm,
  rhythmDirectory:async()=>[{id:0,name:"Kick.wav"},{id:1,name:"Snare.wav"}],rhythmProjects:async()=>[],wavePreview,cropRhythmWave,
  saveRhythmTake:async(access,pack,name,bytes)=>{
    assert.equal(pack,4);assert.equal(name,"WTS");assert.deepEqual(bytes,pcm);
    cardWrites++;beforeReturn();return {id:11,name:"11_WTS.wav"};
  }
}});
const storage=new Map();
globalThis.localStorage={setItem:(k,v)=>storage.set(k,v),getItem:k=>storage.get(k)??null,removeItem:k=>storage.delete(k)};
const {rhythmKit}=await import("../../web/rhythm-kit.js");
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

// A project load and a reload of the same slot both replace the live tracks.
settings[25]=4;
for(const next of [3,2]){
  await kit.follow(4,2);
  kit.showDrum(0);
  kit.preview([240,125,67,66,55,0,0,1,247]);
  assert.deepEqual(controls,[[176,8,1],[144,60,96]]);
  controls.length=0;
  beforeReturn=()=>kit.receive([0xcf,next]);
  const result=await save();
  assert.equal(result.assigned,false);assert.equal(result.name,"11_WTS.wav");
  assert.deepEqual(controls,[[128,60,0]]); // release the audition, leave the new project's slot alone
  controls.length=0;
  await kit.restore(0);
  assert.equal(kit.binding(),null);
}

// A follow read started before the project switch cannot reinstall or remember the old binding.
const started=Promise.withResolvers(),finish=Promise.withResolvers();
readProject=()=>{started.resolve();return finish.promise;};
const pending=kit.follow(4,2);
await started.promise;kit.receive([0xcf,3]);finish.resolve(project);await pending;
await kit.restore(0);
assert.equal(kit.binding(),null);

// Changing projects while source audio is being prepared leaves the card untouched.
readProject=async()=>project;await kit.follow(4,2);
const source=Promise.withResolvers(),writesBefore=cardWrites;
const printing=kit.printPhrase(4,3,"WTS",()=>source.promise);
kit.receive([0xcf,3]);source.resolve(pcm);
await assert.rejects(printing,/Project or pad changed/);
assert.equal(cardWrites,writesBefore);assert.deepEqual(controls,[]);

// If the Rhythm vanishes after verification, the result identifies its saved file for recovery.
await kit.follow(4,2);
beforeReturn=()=>{output.state="disconnected";kit.stop();};
await assert.rejects(save(),/Saved 11_WTS\.wav\. Reconnect to assign/);
assert.deepEqual(controls,[]);assert.equal(kit.binding(),null);
console.log("Same-pack project changes cancel pending follow, preview and assignment; verified files are retained.");
