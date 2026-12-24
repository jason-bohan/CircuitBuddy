import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {test} from "node:test";
import {SONG_FEATURES,rebuildSongIndex} from "../../web/song-manifest.js";
import {createSongSaveTransaction,verifyRetainedSongSnapshot} from "../../web/song-save-transaction.js";

const id="11111111-1111-4111-8111-111111111111",copyId="22222222-2222-4222-8222-222222222222";
const binding={libraryId:"card-A",packId:"pack-A",packSlot:0,projectSlot:6};
const checksum=bytes=>({algorithm:"sha256",value:createHash("sha256").update(bytes).digest("hex")});
function file(id,kind,space,slot,name,bytes,extra={}){
  return {id,kind,locator:{space,slot,name},size:Buffer.byteLength(bytes),checksum:checksum(bytes),...extra};
}
function revision(rev=1,options={}){
  const features=Object.fromEntries(SONG_FEATURES.map(k=>[k,{state:"absent",files:[]}]));
  features.project={state:"present",files:["native"]};
  features.takes={state:"present",files:["parts","take"]};
  const files=[
    file("native","ncs","project",6,"05_Test.ncs",rev===1?"Old rhythm":"New rhythm"),
    file("parts","cbpt","pcm",rev===1?10:12,rev===1?"10_CB Parts 06-0001.wav":"12_CB Parts 06-0002.wav",
      rev===1?"Old parts":"New parts",{generation:rev}),
    file("take","take","pcm",rev===1?11:13,rev===1?"11_CB Take 01.wav":"13_CB Take 02.wav",rev===1?"Old take":"New take")
  ];
  return {version:1,songId:id,revision:rev,name:"Song A",route:"dock",binding:{...binding},files,features,...options};
}
function record(manifest,stage="committed"){
  return {stage,manifest,readback:structuredClone(manifest),evidence:{
    binding:structuredClone(manifest.binding),files:manifest.files.map(f=>({...structuredClone(f),state:"verified"})),
    features:Object.fromEntries(Object.entries(manifest.features).map(([k,v])=>[k,v.state]))
  }};
}
function retained(manifest){
  const archive={kind:"retained-snapshot",snapshotId:"snap-A-1",manifest:structuredClone(manifest),
    entries:manifest.files.map(f=>({file:structuredClone(f),key:"retained-"+f.id}))};
  return {archive,readback:structuredClone(archive),observedSnapshotId:archive.snapshotId,observedScope:"retained-snapshot",observed:archive.entries.map(e=>({key:e.key,size:e.file.size,
    checksum:structuredClone(e.file.checksum),state:"verified"}))};
}
const old=revision(),next=revision(2);
const observed=files=>files.map(f=>({...structuredClone(f),state:"verified"}));
const inventory=[{slot:10,state:"verified",file:old.files[1]},{slot:11,state:"verified",file:old.files[2]},
  {slot:12,state:"empty"},{slot:13,state:"empty"}];
const context=(sequence=100,patch={})=>({connected:true,linkEpoch:2,libraryId:"card-A",binding:{...binding},bindingVerified:true,
  transport:"stopped",queued:false,recording:false,capture:false,editVersion:4,sequence,destination:"current",nativeObservation:{state:"verified",file:old.files[0]},
  inventory:structuredClone(inventory),...patch});
const plan=(overrides={})=>({intent:"save",previous:record(old),candidate:next,highWater:1,knownSongIds:[id],inventoryComplete:true,...overrides});
function begin(gate,overrides={},ctx=context()){return gate.begin(plan(overrides),ctx);}
function step(gate,sequence,proof,patch={}){
  const permit=gate.permit(context(sequence,patch));
  assert.ok(permit,"expected permit for "+gate.snapshot().step);
  return gate.accept({requestId:permit.requestId,step:permit.step,sequence:sequence+1,proof},context(sequence+1,patch));
}
function toNative(gate){
  assert.equal(begin(gate).step,"retain-previous");
  assert.equal(step(gate,100,retained(old)).step,"stage-manifest");
  assert.equal(step(gate,101,{stage:"staged",readback:next}).step,"audio");
  assert.equal(step(gate,102,{files:observed([next.files[2]])}).step,"sidecars");
  assert.equal(step(gate,103,{files:observed([next.files[1]])}).step,"native");
}

test("native-save crash: prior live NCS is not rollback proof; independent retained image is",()=>{
  const gate=createSongSaveTransaction();toNative(gate);
  assert.equal(verifyRetainedSongSnapshot(old,retained(old)).state,"retained-verified");
  // Native bytes changed before publication. A's Buddy data remains intact.
  const liveA=record(old);liveA.evidence.files[0]={...next.files[0],state:"verified"};
  const stagedB=record(next,"staged");
  assert.equal(rebuildSongIndex([liveA,stagedB],{libraryId:"card-A"}).songs[0].latest,null);
  assert.equal(rebuildSongIndex([record(old),stagedB],{libraryId:"card-A"}).songs[0].latest.revision,1);
  gate.abort("interrupted-after-native");
  const state=gate.snapshot();
  assert.equal(state.state,"incomplete");
  assert.equal(state.retained.state,"retained-verified");
  assert.equal(state.retained.scope,"offline-copy-not-live");
  assert.equal(state.complete,false);
  const broken=retained(old);broken.observed[0].checksum=next.files[0].checksum;
  assert.equal(verifyRetainedSongSnapshot(old,broken).state,"unverified");
  const notRetained=retained(old);notRetained.observedScope="live";
  assert.equal(verifyRetainedSongSnapshot(old,notRetained).state,"unverified");
});
test("ordered evidence: no completion on ACK, stage or partial data",()=>{
  const gate=createSongSaveTransaction();toNative(gate);
  assert.equal(step(gate,104,{native:"saved-and-observed",files:[]}).state,"incomplete");
  assert.equal(gate.snapshot().complete,false);
  toNative(gate);
  const good={native:"saved-and-observed",files:observed([next.files[0]])};
  assert.equal(step(gate,104,good).step,"verify-payload");
  assert.equal(step(gate,105,record(next,"staged")).step,"publish");
  assert.equal(gate.snapshot().complete,false);
  assert.equal(step(gate,106,record(next,"staged")).state,"incomplete");
  toNative(gate);step(gate,104,good);step(gate,105,record(next,"staged"));
  const bad=record(next);bad.evidence.files[2].checksum=checksum("changed");
  assert.equal(step(gate,106,bad).state,"incomplete");
  toNative(gate);step(gate,104,good);step(gate,105,record(next,"staged"));
  assert.equal(step(gate,106,record(next)).state,"complete");
  assert.equal(gate.snapshot().complete,true);
});
test("refuse missing prior snapshot, reused revision, unknown/full occupied PCM or wrong card",()=>{
  const gate=createSongSaveTransaction();
  for(const patch of [
    {libraryId:"card-B"},{bindingVerified:false},{transport:"running"},{queued:true},{recording:true},
    {inventory:inventory.filter(x=>x.slot!==13)},
    {inventory:inventory.map(x=>x.slot===13?{slot:13,state:"verified",file:old.files[2]}:x)}
  ])assert.equal(begin(gate,{},context(100,patch)).state,"blocked");
  assert.equal(begin(gate,{highWater:2}).state,"blocked");
  assert.equal(begin(gate,{inventoryComplete:false}).state,"blocked");
  const collision=revision(2);
  collision.files[2]={...collision.files[2],locator:{space:"pcm",slot:11,name:"11_CB Take 02.wav"}};
  assert.equal(begin(gate,{candidate:collision},context(100,{
    inventory:inventory.map(row=>row.slot===11?{slot:11,state:"empty"}:row)
  })).state,"blocked");
  assert.equal(begin(gate,{previous:record(old,"staged")}).state,"blocked");
  begin(gate);
  const missing=retained(old);missing.observed.shift();
  assert.equal(step(gate,100,missing).state,"incomplete");
  assert.equal(gate.snapshot().retained,null);
});
test("rename keeps ID/binding/all bytes; copies require fresh ID and empty distinct destination",()=>{
  const gate=createSongSaveTransaction();
  const renamed={...old,revision:2,name:"Different title"};
  assert.equal(begin(gate,{intent:"rename",candidate:renamed}).step,"retain-previous");
  step(gate,100,retained(old));step(gate,101,{stage:"staged",readback:renamed});
  let permit=gate.permit(context(102));
  assert.deepEqual(permit.writes,[]);
  gate.abort("cancelled");
  assert.equal(begin(gate,{intent:"rename",candidate:next}).state,"blocked");
  const copied={...next,songId:copyId,revision:1,binding:{...binding,projectSlot:7}};
  copied.files=next.files.map(f=>f.kind==="ncs"?{...f,locator:{...f.locator,slot:7,name:"06_Test.ncs"}}:
    f.kind==="cbpt"?{...f,generation:1,locator:{...f.locator,name:"12_CB Parts 07-0001.wav"}}:f);
  const dest=context(100,{binding:copied.binding,destination:"empty",nativeObservation:{state:"empty"}});
  assert.equal(begin(gate,{intent:"duplicate",candidate:copied,highWater:0},dest).step,"stage-manifest");
  gate.abort("cancelled");
  assert.equal(begin(gate,{intent:"duplicate",candidate:{...copied,songId:id},highWater:0},dest).state,"blocked");
  assert.equal(begin(gate,{intent:"save-as",candidate:copied,highWater:0}, {...dest,destination:"current"}).state,"blocked");
});
test("no stale permit or concurrent edit; source/destination changes require a new transaction",()=>{
  const gate=createSongSaveTransaction();begin(gate);
  const permit=gate.permit(context());assert.ok(permit);
  assert.equal(gate.permit(context()),null); // outstanding lease
  assert.equal(gate.accept({requestId:permit.requestId,step:permit.step,sequence:101,proof:retained(old)},context(101,{editVersion:5})).state,"incomplete");
  begin(gate);const fresh=gate.permit(context());
  assert.notEqual(fresh.requestId,permit.requestId);
  assert.equal(gate.accept({requestId:permit.requestId,step:permit.step,sequence:101,proof:retained(old)},context(101)).state,"pending");
  assert.equal(gate.accept({requestId:fresh.requestId,step:fresh.step,sequence:103,proof:retained(old)},context(103)).state,"incomplete");
});


test("empty new song and rename permits never silently replace existing PCM",()=>{
  const gate=createSongSaveTransaction();
  const newManifest=revision(1,{songId:copyId});
  const empty=context(100,{destination:"empty",nativeObservation:{state:"empty"},
    inventory:[{slot:10,state:"empty"},{slot:11,state:"empty"}]});
  const request={intent:"save",previous:null,candidate:newManifest,highWater:0,knownSongIds:[id],inventoryComplete:true};
  assert.equal(gate.begin(request,empty).step,"stage-manifest");
  let seq=100;
  function receive(proof){
    const permit=gate.permit({...empty,sequence:seq});
    assert.ok(permit);
    return gate.accept({requestId:permit.requestId,step:permit.step,sequence:++seq,proof},{...empty,sequence:seq});
  }
  receive({stage:"staged",readback:newManifest});
  receive({files:observed([newManifest.files[2]])});
  receive({files:observed([newManifest.files[1]])});
  receive({native:"saved-and-observed",files:observed([newManifest.files[0]])});
  receive(record(newManifest,"staged"));
  assert.equal(receive(record(newManifest)).state,"complete");
  assert.equal(gate.snapshot().retained,null);
  const renamed={...old,revision:2,name:"Renamed only"};
  begin(gate,{intent:"rename",candidate:renamed});step(gate,100,retained(old));
  step(gate,101,{stage:"staged",readback:renamed});
  assert.deepEqual(gate.permit(context(102)).writes,[]);
  gate.abort("cancelled");
  begin(gate);step(gate,100,retained(old));step(gate,101,{stage:"staged",readback:next});
  const nowOccupied=context(102,{inventory:inventory.map(x=>x.slot===13?
    {slot:13,state:"verified",file:old.files[2]}:x)});
  assert.equal(gate.permit(nowOccupied),null);
  assert.equal(gate.snapshot().state,"incomplete");
});
