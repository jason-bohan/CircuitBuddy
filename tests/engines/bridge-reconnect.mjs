import assert from "node:assert/strict";
import {mock} from "node:test";
import * as clips from "../../web/rhythm-sample.js";
import * as takes from "../../web/take-save.js";

const project=new Uint8Array(0x29484);
project.set(new TextEncoder().encode("RUSE"));
let projectReads=0,readSample,readTake,writeTake,take;
mock.module("../../web/take-save.js",{exports:{...takes,readTake:(...args)=>readTake(...args)}});
mock.module("../../web/rhythm-sample.js",{exports:{...clips,rhythmDirectory:async()=>[],fetchRhythmProject:async()=>{
  projectReads++;return project;
},fetchRhythmSample:()=>readSample(),saveRhythmTake:(...args)=>writeTake(...args)}});
const {connectBridge}=await import("../../web/fm1-bridge.js");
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
const mixerPosts=[];
globalThis.BroadcastChannel=class {postMessage(data){mixerPosts.push(data);} close(){}};
const rhythmWrites=[];
const sendRhythm=rhythmOut.send;
rhythmOut.send=d=>{rhythmWrites.push(Array.from(d));sendRhythm(d);};
const sends=()=>mixerPosts.at(-1).rhythmSends;
const drafts=new Map([["circuitbuddy.rhythm.followProject",JSON.stringify({pack:7,project:5})]]);
globalThis.localStorage={getItem:k=>drafts.get(k)??null,setItem:(k,v)=>drafts.set(k,v),removeItem:k=>drafts.delete(k)};
const settle=()=>new Promise(resolve=>setImmediate(resolve));
let kit;
const links=[],reports=[];
const close=await connectBridge(s=>reports.push(s),undefined,value=>{take=value;},value=>{kit=value;},undefined,{onLink:s=>links.push(s)});
try{
  await settle();
  assert.equal(kit.binding(),null,"Cold open has no verified project");
  assert.equal(projectReads,0);
  await kit.follow(7,5);
  assert.deepEqual(kit.binding(),{pack:7,project:5});
  assert.equal(sends().active,true);
  assert.deepEqual(links,["rhythm-connecting","connected"]);
  assert.equal(sends().tracks[0].reverb,null);
  const writesBefore=[sent.length,rhythmWrites.length];
  emit(input,[176,31,99]); // FM-1, not the observed Rhythm port.
  emit(rhythmIn,[191,31,99]); // reserved channel 16
  emit(rhythmIn,[176,30,99]); // unrelated
  emit(rhythmIn,[176,31,0]);
  emit(rhythmIn,[183,32,127]);
  assert.deepEqual(sends().tracks[0],{track:1,delay:null,reverb:0});
  assert.deepEqual(sends().tracks[7],{track:8,delay:127,reverb:null});
  assert.deepEqual([sent.length,rhythmWrites.length],writesBefore,"The observer must not write MIDI");
  const original=settings.slice();
  settings[7]=9;emit(rhythmIn,settings); // Custom channel 10 replaces channel 1.
  assert.equal(sends().tracks[0].reverb,null);
  emit(rhythmIn,[176,31,46]);
  assert.equal(sends().tracks[0].reverb,null);
  emit(rhythmIn,[185,31,61]);
  assert.equal(sends().tracks[0].reverb,61);
  settings.set(original);emit(rhythmIn,settings);
  assert.equal(sends().tracks[7].delay,null);
  emit(rhythmIn,[176,32,17]);
  emit(rhythmIn,[175,119,11]);
  emit(input,[240,125,67,66,66,3,6,247]);
  const notes=()=>sent.filter(d=>d.length===3 && [0x89,0x99].includes(d[0]));
  emit(rhythmIn,[165,24,96]);
  assert.deepEqual(notes(),[[153,29,96]]);

  const draftAKey="CircuitBuddy.Slots.7.5",draftA=drafts.get(draftAKey);
  assert.ok(draftA,"A has a saved Buddy engine draft");
  // Web MIDI can report the two ports separately. The input object is unchanged.
  rhythmOut.state="disconnected";
  access.dispatchEvent(new Event("statechange"));
  assert.equal(links.at(-1),"rhythm-disconnected");
  assert.deepEqual(notes(),[[153,29,96],[137,29,0]]);
  assert.equal(kit.binding(),null);
  assert.equal(sends().active,false);
  emit(rhythmIn,[176,32,72]);
  assert.equal(sends().tracks[0].delay,null);
  emit(rhythmIn,[165,26,90]);
  assert.equal(notes().length,2);

  // The Rhythm switched to project 6 while unplugged. Settings still reports
  // pack 7 and cannot report the active project slot. No project event arrives.
  const readsBeforeReconnect=projectReads,framesBeforeReconnect=sent.length;
  rhythmOut.state="connected";
  access.dispatchEvent(new Event("statechange"));
  access.dispatchEvent(new Event("statechange"));
  await settle();
  assert.equal(kit.binding(),null,"same pack does not prove the previous project is active");
  assert.match(reports.at(-1),/reconnected.*follow/i);
  assert.equal(sends().active,false);
  assert.equal(projectReads,readsBeforeReconnect,"never open the last project just to guess");
  assert.equal(sent.slice(framesBeforeReconnect).some(d=>d[0]===240 && d[4]===80),false,"no FM-1 project load");
  emit(rhythmIn,[175,119,1]); // a drum row must not implicitly restore it either
  await settle();
  assert.equal(projectReads,readsBeforeReconnect);
  const beforeStaleNote=rhythmWrites.length;
  kit.drumNote(0,96);kit.drumNote(0,0);
  assert.equal(rhythmWrites.length,beforeStaleNote,"old channel map cannot play notes");
  assert.deepEqual(JSON.parse(drafts.get("circuitbuddy.rhythm.followProject")),{pack:7,project:5});
  await kit.follow(7,6); // explicit selection made after checking the Rhythm
  assert.deepEqual(kit.binding(),{pack:7,project:6});
  assert.equal(drafts.get(draftAKey),draftA,"preserve A's draft unchanged");
  assert.equal(sends().active,true);
  assert.equal(sends().tracks[0].delay,null,"Same physical port, but a fresh session");
  assert.deepEqual(links.slice(-3),["rhythm-disconnected","rhythm-connecting","connected"]);
  emit(rhythmIn,[175,119,11]);
  emit(rhythmIn,[165,26,90]);
  assert.equal(notes().length,2,"project B did not inherit A's routed engine");
  emit(input,[240,125,67,66,66,3,6,247]);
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
  assert.equal(kit.binding(),null);
  await kit.follow(7,6);
  const reads=projectReads;
  const linkCount=links.length;
  finishOldOpen();
  await settle();
  assert.equal(projectReads,reads,"Stale open must not refollow a live session");
  assert.equal(links.length,linkCount,"Stale open must not change the warning");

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

  const offer=rev=>{emit(input,[...header,48,rev,0,1,0,0,7,247]);return take;};
  let readsAfterOffer=0,writes=0;
  readTake=async()=>{readsAfterOffer++;return wav;};
  writeTake=async(access,pack,name,pcm,current)=>{
    assert.equal(current?.(),true,"The file queue needs a source/session check");
    writes++;return {id:9,name:name+".wav"};
  };

  const prior=offer(1);
  change("disconnected");change("connected");
  await assert.rejects(prior.save(7,"Stale"),/press SAVE/);
  assert.equal(readsAfterOffer,0);
  assert.equal(writes,0);

  const superseded=offer(2),fresh=offer(3);
  await assert.rejects(superseded.readWave(),/press SAVE/);
  assert.equal((await fresh.save(7,"New")).name,"New.wav");
  assert.equal(writes,1);
  assert.ok(sent.some(d=>d[4]===51 && d[5]===3));

  const inFlight=offer(4);
  let finishRead;
  readTake=()=>new Promise(resolve=>{finishRead=resolve;});
  const reading=inFlight.save(7,"Old source");
  change("disconnected");change("connected");
  finishRead(wav);
  await assert.rejects(reading,/press SAVE/);
  assert.equal(writes,1,"An old PCM response must not start a write");

  readTake=async()=>wav;
  const queued=offer(5);
  let releaseWrite,enteredQueue;
  const entered=new Promise(resolve=>{enteredQueue=resolve;});
  writeTake=async(access,pack,name,pcm,current)=>{
    enteredQueue();
    await new Promise(resolve=>{releaseWrite=resolve;});
    if(!current?.())throw Error("Project or pad changed before save.");
    writes++;return {id:10,name};
  };
  const waiting=queued.save(7,"Old destination");
  await entered;
  change("disconnected");change("connected");releaseWrite();
  await assert.rejects(waiting,/changed before save/);
  assert.equal(writes,1,"The queued save must recheck its session before opening a slot");
  await settle();
  assert.equal(kit.binding(),null);
  await kit.follow(7,6);

  writeTake=async()=>{offer(7);return {id:11,name:"Completed.wav"};};
  const writing=offer(6);
  assert.equal((await writing.save(7,"Completed")).name,"Completed.wav");
  assert.ok(!sent.some(d=>d[4]===51 && d[5]===6),"Do not acknowledge over a newer FM-1 offer");
  emit(rhythmIn,[176,31,96]);
  assert.equal(sends().tracks[0].reverb,96);
  emit(rhythmIn,[207,6]); // Even a reload of the same slot invalidates readback.
  assert.equal(kit.binding(),null);
  assert.equal(sends().active,false);
  emit(rhythmIn,[176,31,127]);
  assert.equal(sends().tracks[0].reverb,null);
  fmOut.state="disconnected";
  access.dispatchEvent(new Event("statechange"));
  assert.equal(links.at(-1),"fm1-disconnected");
  fmOut.state="connected";
  access.dispatchEvent(new Event("statechange"));
  await settle();
  assert.deepEqual(links.slice(-3),["fm1-disconnected","rhythm-connecting","connected"]);
}finally{
  close();
}
console.log("Partial Rhythm disconnect releases held pitches and reconnects once.");
