import assert from "node:assert/strict";
import {mock} from "node:test";
import {engineSlots,validateSlots} from "../../web/engine-slots.js";
import {writeTrackPCM,readPCM,encodeClip,decodeClip} from "../../web/take-save.js";

const tag=[240,125,67,66];
const input=new EventTarget();
function reply(data){
  queueMicrotask(()=>input.dispatchEvent(Object.assign(new Event("midimessage"),{data:Uint8Array.from(data)})));
}
const original=new Map([[2,Int16Array.from({length:321},(_,i)=>i-160)],
                        [3,Int16Array.from([-32768,2000,32767,-4])]]);
const hydrated=new Map();
const sent=[];
const fm={send(m){
  sent.push(m);
  if(m[4]===76){
    const slot=m[9],block=m[7]+128*m[8],pcm=original.get(slot);
    const address=m.slice(5,-1);
    reply([...tag,77,...address.slice(0,4),7,0,0,0,247]); // unrelated reply
    reply([...tag,77,...address,...Array.from(pcm.slice(block*160,(block+1)*160))
      .flatMap(v=>[v&127,(v>>7)&127,(v>>14)&3]),247]);
  }
  if(m[4]===78){
    const slot=m[5],seq=m[8]+128*m[9];
    if(!seq)hydrated.set(slot,[]);
    else for(let i=12;i<m.length-1;i+=3){
      const value=m[i]|m[i+1]<<7|m[i+2]<<14;hydrated.get(slot).push((value<<16)>>16);
    }
    reply([...tag,79,...m.slice(5,10),1,247]);
  }
}};
const data=new Map(),errors=[],drums=[];
const storage={getItem:k=>data.get(k),setItem:(k,v)=>data.set(k,v)};
let binding={pack:6,project:5};
const kit={binding:()=>binding,showKit(){},sampleRefs:()=>[8,7,6,5,4,3,2,1],
  drumNote:(...args)=>drums.push(args)};
const connect=()=>engineSlots({fm,kit,storage,report:m=>errors.push(m),
  readClip:(slot,rev,count)=>readPCM(input,fm,rev,count,slot),
  writeClip:(slot,id,pcm,current)=>writeTrackPCM(input,fm,slot,id,pcm,current)});
const select=(rack,i)=>rack.receiveCR([175,119,i+8]);
const assign=(rack,i,type)=>{select(rack,i);rack.receiveFM([...tag,66,i,type,247]);};
const announce=(rack,i,rev)=>{const n=original.get(i).length;rack.receiveFM([...tag,75,i,rev,0,n&127,n>>7,0,247]);};

// A capture still belongs to the current rack until its PCM reaches the draft.
{
  let finish,fail;
  const drafts=new Map(),messages=[];
  const pending=engineSlots({kit,fm:{send:m=>messages.push(m)},report:()=>{},
    storage:{getItem:k=>drafts.get(k),setItem:(k,v)=>drafts.set(k,v)},
    readClip:()=>new Promise((resolve,reject)=>{finish=resolve;fail=reject;})});
  pending.project();
  assign(pending,2,3);
  assert(pending.clearProject());
  assert(pending.statusSummary().canUndoClear);
  announce(pending,2,7);
  const before=new Map(drafts),count=messages.length;
  assert.equal(pending.statusSummary().following,true);
  assert.equal(pending.statusSummary().canClear,false);
  assert.equal(pending.statusSummary().canUndoClear,false);
  assert.equal(pending.clearProject(),false);
  assert.equal(pending.clearProject({keepEngines:false}),false);
  assert.equal(pending.undoClearProject(),false);
  assert.deepEqual(drafts,before);
  assert.equal(messages.length,count);
  finish(original.get(2));
  await pending.settled();
  assert(pending.statusSummary().canClear);
  assert(pending.clearProject({keepEngines:false}));
  assert(pending.undoClearProject());
  assert.deepEqual(decodeClip(pending.snapshot()[2].clip),original.get(2));
  announce(pending,2,8);
  fail(Error("Resample interrupted"));
  await assert.rejects(pending.settled(),/Resample interrupted/);
  assert(pending.statusSummary().canClear);
  assert.deepEqual(decodeClip(pending.snapshot()[2].clip),original.get(2));
  pending.stop();
}

let rack=connect();rack.project();
assign(rack,2,3);assign(rack,3,3);assign(rack,4,2);assign(rack,5,4);assign(rack,6,1);
select(rack,2);rack.receiveCR([164,32+24,100]); // step 1
announce(rack,2,7);select(rack,3);announce(rack,3,8);
select(rack,4);rack.receiveFM([190,22,98]);rack.receiveFM([190,93,3]);
rack.receiveCR([164,32+32+24,100]); // the same engine, step 9
select(rack,5);rack.receiveFM([...tag,73,5,60,44,1,3,247]);
await rack.settled();
const saved=rack.snapshot();
for(const [i,pcm] of original)assert.deepEqual(decodeClip(saved[i].clip),pcm);
assert.deepEqual(saved[4].patch,[98,3,70]);
assert.deepEqual(saved[5].patch,[60,44,1,3,80,52,96,24,0,64]); // an 11-byte report keeps Classic Acid's extras (docs/BASS_ENGINE.md)
assert.equal(saved[4].phrase.notes[8].pitch,60);
assert.deepEqual(saved[6].samples,[8,7,6,5,4,3,2,1]);
const frozen=rack.snapshot();frozen[2].phrase.notes[0].gate=80;
assert.equal(rack.snapshot()[2].phrase.notes[0].gate,5);
rack.stop();rack=connect();rack.project();await rack.settled();
for(const [i,pcm] of original)assert.deepEqual(hydrated.get(i),[...pcm]);
assert.deepEqual(rack.snapshot(),saved);
select(rack,6);rack.receiveCR([164,2,110]);assert.deepEqual(drums.at(-1),[2,110,6]);
rack.receiveCR([250]);rack.receiveCR([248]);
assert(sent.some(m=>m.length===3 && m[0]===146 && m[1]===60 && m[2]===96));
rack.receiveCR([252]);
binding={pack:6,project:6};rack.project();assert(!rack.snapshot()[2]);
binding={pack:6,project:5};rack.project();await rack.settled();
const before=rack.snapshot(),bad=structuredClone(before);bad[3].clip="bad";
assert.throws(()=>rack.restore(bad));assert.deepEqual(rack.snapshot(),before);
assert.throws(()=>validateSlots([{type:4,phrase:saved[5].phrase}]));
assert.equal(encodeClip(decodeClip(saved[3].clip)),saved[3].clip);

// Archive and restore through the bridge entry points on a project containing stock drums.
let wave,commits=0,lastNotes,permitNative=false;
mock.module("../../web/rhythm-sample.js",{namedExports:{
  saveRhythmTake:async(a,p,name,bytes)=>{wave=bytes;return {name};},
  fetchRhythmSample:async()=>wave,rhythmDirectory:async()=>[{id:9,name:"JQ6-abc"}]
}});
mock.module("../../web/jacquard-record.js",{namedExports:{jacquardPort:()=>{
  assert(permitNative,"The stock drum project must remain untouched");
  return {nativeNotes:async()=>({state:{gen:1,running:false},notes:{}}),
    commit:async notes=>{commits++;lastNotes=notes;}};
}}});
globalThis.localStorage=storage;
const {liveJacquard}=await import("../../web/jacquard-live.js");
const nativePair={input:{},output:{}};
const live=liveJacquard({fm,ports:()=>nativePair,binding:kit.binding,report:()=>{},slots:rack});
await live.archive({});
rack.restore([]);assert(!rack.snapshot()[3]);
await live.restore({});
assert.deepEqual(rack.snapshot(),before);
assert.equal(commits,0);
console.log("Per-track PCM, patch isolation, page edits and stock-safe archive round trip passed.");

// A phrase archive from before engine slots existed still restores its native bar.
permitNative=true;
const legacy={version:1,bars:2,notes:{6:{pitch:47,velocity:76,gate:11},16:{pitch:62,velocity:84,gate:12}},automation:{}};
const json=new TextEncoder().encode(JSON.stringify(legacy));
const oldHeader=wave.slice(0,54);wave=new Uint8Array(54+json.length+(json.length&1));
wave.set(oldHeader);wave.set(json,54);
const view=new DataView(wave.buffer);view.setUint32(4,wave.length-8,true);view.setUint32(50,json.length,true);
Object.defineProperty(navigator,"locks",{configurable:true,value:{request:async(name,fn)=>fn()}});
await live.restore({});
assert.equal(commits,1);assert.deepEqual(lastNotes[6],legacy.notes[6]);
assert.equal(lastNotes.filter(Boolean).length,1);
assert.equal(rack.snapshot()[3],null);
console.log("Legacy archive restored its original pitch, velocity, gate and step.");

// On the primary WTS lane the physical pads edit the native first bar.
live.receiveCR([175,119,9]);
await new Promise(resolve=>setImmediate(resolve));
live.receiveCR([173,100,1]);
live.receiveCR([250]);
live.receiveCR([248]);
live.receiveCR([170,47,7]);
for(let i=0;i<96;i++)live.receiveCR([248]);
live.receiveCR([173,107,1]);
live.receiveCR([172,47,7]);
const lastRoll=()=>sent.filter(m=>m[0]===240 && m[4]===57).at(-1);
assert.equal(lastRoll()[7],0);
assert.equal(lastRoll()[10],127);
live.receiveCR([173,107,1]);
assert.equal(lastRoll()[7],0);
live.receiveCR([173,107,0]);
assert.equal(lastRoll()[7],1);
assert.equal(lastRoll()[10],0);
live.receiveCR([252]);
live.stop();

// Exercise the primary WTS bridge with a physical-key trigger, then a line
// trigger after stopping. The transport is mocked; the recorder is real.
const draftKey="CircuitBuddy.Jacquard."+binding.pack+"."+binding.project;
const seed={version:1,bars:1,notes:{0:{pitch:60,velocity:85,gate:7}},automation:{0:{22:50}}};
storage.setItem(draftKey,JSON.stringify(seed));
const transportEvents=[],audioEvents=[];
const triggerPair={input:{},output:{send:m=>transportEvents.push(m[0])}};
const triggered=liveJacquard({
  ports:()=>triggerPair,
  fm:{send:m=>audioEvents.push(m)},binding:kit.binding,report:()=>{}
});
try{
  triggered.receiveCR([175,119,9]);
  for(const source of ["key","line"]){
    const before=JSON.parse(storage.getItem(draftKey));
    triggered.receiveFM([175,117,3]); // Record + Play
    await new Promise(resolve=>setImmediate(resolve));
    transportEvents.length=0;audioEvents.length=0;
    if(source==="key")triggered.receiveFM([158,67,100]);
    else triggered.inputTrigger();
    assert.deepEqual(transportEvents.slice(0,2),[250,248]);
    if(source==="key")triggered.receiveCR([250]);
    assert(!audioEvents.some(m=>m.join()==="158,60,85"));
    triggered.receiveCR([248]);
    const expectedDownbeat=[[190,22,50],[158,60,85]];
    if(source==="line")expectedDownbeat.push([158,67,100]); // previous overdub
    assert.deepEqual(audioEvents.filter(m=>m[0]===190 || m[0]===158),expectedDownbeat);
    // A delayed Start echo must not play the downbeat a second time.
    if(source==="line")triggered.receiveCR([250]);
    for(let i=1;i<96;i++)triggered.receiveCR([248]);
    if(source==="key")triggered.receiveFM([142,67,0]);
    triggered.receiveCR([252]);
    await new Promise(resolve=>setImmediate(resolve));
    assert.equal(audioEvents.filter(m=>m.join()==="158,60,85").length,1);
    assert.equal(audioEvents.filter(m=>m.join()==="190,22,50").length,1);
    const savedTake=JSON.parse(storage.getItem(draftKey));
    if(source==="key"){
      assert(!audioEvents.some(m=>m[0]===158 && m[1]===67));
      assert.deepEqual(savedTake.chords[0],[{pitch:67,velocity:100,gate:95}]);
      assert.equal(savedTake.bars,1);
    }else assert.deepEqual(savedTake,before);
  }
}finally{triggered.stop();}

// On the primary WTS bridge, inspect the actual geometry packets, including
// the last one shown after pressing Stop. No display gesture forces a refresh.
storage.setItem(draftKey,JSON.stringify({version:1,bars:1,notes:{15:{pitch:60,gate:12,velocity:90}},automation:{}}));
const rollPackets=[];
const loopDisplay=liveJacquard({fm:{send:m=>{if(m[4]===64)rollPackets.push(m);}},
  binding:kit.binding,ports:()=>nativePair,report:()=>{}});
let virtualTime=1000;
const displayTime=mock.method(performance,"now",()=>virtualTime);
try{
  loopDisplay.receiveCR([175,119,9]);
  await new Promise(resolve=>setImmediate(resolve));
  loopDisplay.receiveCR([173,100,1]);
  loopDisplay.receiveCR([250]);
  function pulse(){virtualTime+=25;loopDisplay.receiveCR([248]);}
  for(let tick=0;tick<96;tick++)pulse();
  assert.deepEqual(rollPackets.at(-1).slice(12,-1),[60,90,6,1]);
  pulse();pulse();
  assert.deepEqual(rollPackets.at(-1).slice(12,-1),[60,0,6,0,60,90,6,1]);
  loopDisplay.receiveCR([252]);
  assert.deepEqual(rollPackets.at(-1).slice(12,-1),[60,90,6,1]);
}finally{displayTime.mock.restore();loopDisplay.stop();}
