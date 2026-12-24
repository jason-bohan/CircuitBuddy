// An actual Buddy Sample Track 1 gesture must not display a prior pack's data.
import assert from "node:assert/strict";
import {mock} from "node:test";
import * as files from "../../web/rhythm-sample.js";
import {rhythmPhraseWave} from "../../web/take-save.js";

const header=[240,125,67,66];
const pcm=amplitude=>rhythmPhraseWave([Float32Array.from({length:256},(_,i)=>i%2?amplitude:-amplitude)]);
const waves=[pcm(.35),pcm(.9)],reads=[];
let waitOnProject,waitOnDirectory,overrideDirectory;
const project=id=>{
  const p=new Uint8Array(0x29484);
  p.set(Buffer.from("RUSE"));p.set(Buffer.from(`Pack ${id} practice\0`),16);
  return p;
};
mock.module("../../web/rhythm-sample.js",{exports:{...files,
  saveRhythmTake:async()=>({id:9,name:"Printed.wav"}),
  rhythmDirectory:async(_,pack)=>{
    await waitOnDirectory?.();
    return overrideDirectory??[{id:0,name:pack===4?"Pack A kick":"Pack B kick"}];
  },
  fetchRhythmProject:async(_,pack,slot)=>{reads.push(["project",pack,slot]);await waitOnProject?.();return project(pack);},
  fetchRhythmSample:async(_,pack,slot)=>{reads.push(["wav",pack,slot]);return waves[pack-4];}
}});
const {connectBridge}=await import("../../web/fm1-bridge.js");
const midi=name=>Object.assign(new EventTarget(),{name,state:"connected",open:async()=>{}});
const ri=midi("Circuit Rhythm"),fi=midi("CircuitBuddy FM-1"),fmPackets=[],crPackets=[],reports=[];
const emit=(p,d)=>p.dispatchEvent(new MessageEvent("midimessage",{data:Uint8Array.from(d)}));
let pack=4,auto=true;
const reply=(terminator=247)=>{
  const d=new Uint8Array(27);
  d.set([240,0,32,41,1,99,9,0,1,2,3,4,5,6,7]);d[25]=pack;d[26]=terminator;
  emit(ri,d);
};
const ro=Object.assign(midi(ri.name),{send:d=>{crPackets.push([...d]);if(auto && d[6]===73)reply();}});
const fo=Object.assign(midi(fi.name),{send:d=>fmPackets.push([...d])});
const access=Object.assign(new EventTarget(),{inputs:[fi,ri],outputs:[fo,ro]});
navigator.requestMIDIAccess=async()=>access;
const saved=new Map();
globalThis.localStorage={getItem:k=>saved.get(k),setItem:(k,v)=>saved.set(k,v),removeItem:k=>saved.delete(k)};
let kit;
const projectChanges=[];
const close=await connectBridge(s=>reports.push(s),undefined,undefined,k=>kit=k,undefined,{
  onProjectChange:change=>projectChanges.push(change),
});
const settle=()=>new Promise(r=>setTimeout(r,0));
const cr=(control,value)=>emit(ri,[175,control,value]);
const packet=command=>fmPackets.filter(d=>header.every((v,i)=>v===d[i]) && d[4]===command);
const label=(d,i)=>String.fromCharCode(...d.slice(i+1,i+1+d[i]));
const queryCount=()=>crPackets.filter(d=>d[6]===73).length;
try{
  await settle();
  await kit.follow(4,2);
  cr(116,1);cr(119,1);await settle();
  const waveA=packet(52).at(-1);
  assert.equal(label(waveA,9),"Pack A kick");
  assert.equal(label(packet(59).at(-1),6),"Pack A kick");

  fmPackets.length=0;crPackets.length=0;auto=false;pack=5;projectChanges.length=0;
  cr(93,0);cr(119,1);cr(116,1);cr(119,1);
  emit(fi,[...header,92,1,0,1,0,247]); // stale miniature request from the old Kit
  emit(fi,[...header,16,1,0,6,4,0,247]); // old drum-editor PCM request
  await settle();
  assert.equal(queryCount(),1,"the ordinary rows/pads share one selection check");
  assert.equal(packet(52).length,0);
  assert.equal(packet(93).length,0);
  assert.equal(label(packet(59).at(-1),6),"Checking Rhythm pack");
  assert.deepEqual(kit.binding(),{pack:4,project:2},"do not stop playback/routing for an unconfirmed change");
  // Ordinary drum playback is deliberately outside the display guard.
  const beforePlay=crPackets.length;
  kit.drumNote(0,96);kit.drumNote(0,0);
  assert.deepEqual(crPackets.splice(beforePlay),[[144,60,96],[128,60,0]]);

  const pastReads=reads.slice();
  reply(0);await settle();
  assert.deepEqual(kit.binding(),{pack:4,project:2},"a partial reply must not establish a mismatch");
  assert.deepEqual(projectChanges,[],"a partial reply must not notify a pack change");
  reply();await settle();
  assert.equal(kit.binding(),null);
  assert.deepEqual(projectChanges,[{packChanged:true,pack:5}],"confirmed pack change notifies bridge UI");
  assert.match(reports.at(-1),/Follow/i);
  assert.equal(label(packet(59).at(-1),6),"Follow saved project");
  assert.deepEqual(reads,pastReads,"detecting another pack never guesses or opens a project");
  assert(crPackets.every(d=>d[6]===73),"the validation does not write or play a Rhythm command");

  auto=true;
  await kit.follow(5,2);
  fmPackets.length=0;crPackets.length=0;auto=false;
  cr(93,0);cr(119,1);cr(119,2);cr(119,1);
  await settle();
  assert.equal(queryCount(),1);
  assert.equal(packet(52).length,0);
  reply();await settle();
  const waveB=packet(52).at(-1);
  assert.deepEqual(kit.binding(),{pack:5,project:2});
  assert.equal(label(waveB,9),"Pack B kick");
  assert.notDeepEqual(waveB.slice(-202,-2),waveA.slice(-202,-2));
  assert.deepEqual(reads,[["project",4,2],["wav",4,0],["project",5,2],["wav",5,0]]);
  assert(crPackets.every(d=>d[6]===73));

  fmPackets.length=0;crPackets.length=0;
  cr(93,0);cr(119,1);await settle();
  cr(119,9); // WTS selected before the active pack answer
  reply();await settle();
  assert.equal(packet(52).length,0,"a late reply cannot reopen the drum screen");
  assert.deepEqual(kit.binding(),{pack:5,project:2});

  // Partial or malformed Settings outside kitEntry must also keep the confirmed binding intact.
  projectChanges.length=0;
  pack=4;reply(0);await settle();
  pack=127;reply();await settle();
  assert.deepEqual(kit.binding(),{pack:5,project:2},"partial or out-of-range Settings outside kitEntry cannot drop binding");
  assert.deepEqual(projectChanges,[]);

  fmPackets.length=0;crPackets.length=0;
  cr(93,0);cr(119,1);await settle();
  pack=127;reply();await settle(); // malformed/unknown active pack fails closed for presentation
  assert.deepEqual(kit.binding(),{pack:5,project:2},"unverified is not a confirmed project change");
  cr(119,1);cr(116,1);await settle();
  assert.equal(packet(52).length,0);
  assert.equal(packet(93).length,0);
  assert.match(reports.at(-1),/Could not verify/);
  assert.equal(queryCount(),1,"drum activity does not create background polling");
  assert(crPackets.every(d=>d[6]===73));

  auto=true;pack=5;await kit.follow(5,2);
  cr(119,1);await settle();
  kit.preview([...header,55,0,0,0,247]);
  fmPackets.length=0;crPackets.length=0;auto=false;
  cr(93,0);await settle();reply();await settle(); // no subsequent row: quiet visual fallback
  assert.equal(label(packet(59).at(-1),6),"Pack B kick");
  assert.equal(crPackets.length,1);
  assert.equal(crPackets[0][6],73,"verification alone must not restore the audition sample");
  // Changing only the active pack while card I/O is pending need not send
  // Program Change. Neither manual Follow nor a reconnect may adopt A in B.
  const stateChange=()=>access.dispatchEvent(new Event("statechange"));
  let resume,reading;
  function holdProject(){
    let started;
    const ready=new Promise(resolve=>{started=resolve;});
    reading=new Promise(resolve=>{resume=resolve;});
    waitOnProject=()=>{started();return reading;};
    return ready;
  }
  auto=true;pack=5;
  // Changing instruments clears the queued drum row without cancelling Follow.
  const focusRead=holdProject();
  const following=kit.follow(5,2);
  await focusRead;
  cr(119,1);cr(119,15);
  fmPackets.length=0;
  resume();await following;await settle();
  waitOnProject=undefined;
  assert.deepEqual(kit.binding(),{pack:5,project:2},"synth selection must preserve Follow");
  assert.equal(packet(52).length,0,"the queued drum row must not steal synth focus");
  cr(119,1);await settle();
  assert.deepEqual(packet(52).at(-1),waveB,"a fresh drum tap opens the followed kit");

  auto=true;pack=4;projectChanges.length=0;
  const manualRead=holdProject();
  const manual=kit.follow(4,2);
  const result=manual.then(()=>null,error=>error);
  await manualRead;
  pack=5;
  resume();
  const manualError=await result;
  assert.equal(kit.binding(),null,"manual Follow may not bind A after switching to B");
  assert.match(manualError?.message??"",/Rhythm pack changed/);
  assert.equal(manualError?.packChanged,true);
  assert.deepEqual(projectChanges,[{packChanged:true,pack:5}],"mid-read pack change notifies bridge UI once");

  waitOnProject=undefined;pack=4;
  await kit.follow(4,2);
  ro.state="disconnected";stateChange();
  pack=5;
  const beforeReconnect=reads.length;
  ro.state="connected";stateChange();
  await settle();
  assert.equal(kit.binding(),null,"reconnect may not silently bind the remembered project");
  assert.match(reports.at(-1),/reconnected.*follow/i);
  assert.equal(reads.length,beforeReconnect,"no old file opens during reconnect");

  waitOnProject=undefined;
  await kit.follow(5,2);
  assert.deepEqual(kit.binding(),{pack:5,project:2});
  kit.receive([0xcf,3]);
  assert.match(reports.at(-1),/project change detected.*follow the current project/i);

  // Cancel while the sample directory is in flight, before the next device request.
  for(const action of ["follow","assign"]){
    let release;
    const listed=new Promise(resolve=>{release=resolve;});
    const started=new Promise(resolve=>{waitOnDirectory=()=>{resolve();return listed;};});
    const operation=action==="follow"?kit.follow(5,2):kit.assign(5);
    await started;
    if(action==="follow")kit.receive([0xcf,64+3]); // queued project change
    else kit.forget();
    const before=[reads.length,crPackets.length];
    release();
    await operation;
    assert.deepEqual([reads.length,crPackets.length],before,`cancelled ${action} must stop after listing`);
    assert.equal(kit.binding(),null);
    waitOnDirectory=undefined;
  }

  // A matching prefix can arrive before the complete reply identifies another pack.
  await kit.follow(5,2);
  const controls=()=>crPackets.filter(d=>(d[0]&240)===176);
  auto=false;crPackets.length=0;
  const printed=kit.printPhrase(5,0,"Printed",async()=>waves[1]);
  await settle();
  assert.equal(queryCount(),1);
  reply(0);await settle();
  assert.deepEqual(controls(),[],"a partial reply cannot route the saved WAV");
  pack=4;reply();
  assert.equal((await printed).assigned,false);
  assert.deepEqual(controls(),[]);

  crPackets.length=0;
  const assignment=kit.assign(4);
  await settle();
  assert.equal(queryCount(),1);
  reply(0);await settle();
  assert.deepEqual(controls(),[],"a partial reply cannot assign the kit");
  reply();await assignment;
  assert.deepEqual(controls(),[[176,8,0],[176,22,0],[176,86,0],[176,23,127],[176,87,127]]);
  // Silent state WAVs occupy real slots, but Assign kit must skip them.
  auto=true;crPackets.length=0;
  overrideDirectory=[{id:0,name:"00_CB Parts 06-0001.wav"},{id:2,name:"02_CB Knobs 06-0002.wav"},
    {id:3,name:"JQ6-mabc1234.wav"},{id:5,name:"Kick.wav"},{id:9,name:"CB Parts 06-0000.wav"}];
  await kit.assign(4);
  assert.deepEqual(controls().filter(d=>d[1]===8),[[176,8,5],[177,8,9]]);
  crPackets.length=0;
  overrideDirectory=overrideDirectory.slice(0,3);
  await assert.rejects(kit.assign(4),/no playable samples/);
  assert.deepEqual(controls(),[],"metadata-only pack must not assign silent state files");

}finally{close();}
console.log("Kit pack guard: exact Sample Track 1 event, silent pack switch, one read-only query, no stale display, explicit re-follow, and late reply cancellation.");
