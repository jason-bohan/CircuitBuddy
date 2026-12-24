import assert from "node:assert/strict";
import {test} from "node:test";
import {SONG_FEATURES,rebuildSongIndex} from "../../web/song-manifest.js";
import {createSongSelectionGate} from "../../web/song-selection.js";

const A="11111111-1111-4111-8111-111111111111",B="22222222-2222-4222-8222-222222222222";
const binding={libraryId:"card-A",packId:"pack-A",packSlot:0,projectSlot:6};
const packInventory=[{packId:"pack-A",packSlot:0},{packId:"pack-B",packSlot:4}];
const sha=value=>({algorithm:"sha256",value:value.repeat(64)});
function manifest(id=A,location=binding){
  const features=Object.fromEntries(SONG_FEATURES.map(k=>[k,{state:"absent",files:[]}]));
  features.project={state:"present",files:["native"]};
  features.takes={state:"present",files:["parts","take"]};
  const files=[
    {id:"native",kind:"ncs",locator:{space:"project",slot:location.projectSlot,name:"05_Test.ncs"},size:100,checksum:sha("a")},
    {id:"parts",kind:"cbpt",locator:{space:"pcm",slot:10,name:"10_CB Parts 06-0001.wav"},size:250,checksum:sha("b"),generation:1},
    {id:"take",kind:"take",locator:{space:"pcm",slot:11,name:"11_CB Take 01.wav"},size:500,checksum:sha("c")}
  ];
  return {version:1,songId:id,revision:1,name:"Same name",route:"dock",binding:{...location},files,features};
}
function record(m=manifest()){
  return {stage:"committed",manifest:m,readback:structuredClone(m),evidence:{
    binding:structuredClone(m.binding),
    files:m.files.map(f=>({...structuredClone(f),state:"verified"})),
    features:Object.fromEntries(Object.entries(m.features).map(([k,v])=>[k,v.state]))
  }};
}
const fresh=(patch={})=>({connected:true,libraryId:"card-A",linkEpoch:10,sequence:100,
  packInventory:structuredClone(packInventory),transport:"stopped",queued:false,edits:"clean",...patch});
const index=()=>rebuildSongIndex([record(),record(manifest(B,{...binding,packId:"pack-B",packSlot:4}))],{libraryId:"card-A"});
function start(gate,id=A,context=fresh()){return gate.begin(index(),{songId:id,revision:1},context);}
function event(gate,sequence,kind,extra={}){
  return gate.observe({requestId:gate.snapshot().requestId,linkEpoch:10,sequence,kind,...extra});
}
function owner(gate,sequence,where=binding,patch={}){
  return event(gate,sequence,"owner-confirmed",{context:fresh({sequence,binding:where,...patch}),binding:where,settled:true});
}
function proof(gate,sequence,confirmationSequence,m=manifest(),patch={}){
  return event(gate,sequence,"revision-verified",{
    confirmationSequence,context:fresh({sequence,binding:m.binding}),record:record(m),...patch
  });
}
test("exact ID chooses the correct duplicate title; never choose by display name",()=>{
  const gate=createSongSelectionGate();
  let plan=start(gate,B);
  assert.equal(plan.state,"await-owner-selection");
  assert.equal(plan.target.songId,B);
  assert.equal(plan.target.binding.packSlot,4);
  assert.equal(plan.target.binding.projectSlot,6);
  assert.equal(plan.automatic,false);
  assert.equal(gate.begin(index(),{songId:"Same name",revision:1},fresh()).state,"blocked");
  assert.equal(gate.takeHandoff(fresh()),null);
});
test("unknown/wrong library, duplicate pack identity, reused slot and unsaved edits block",()=>{
  for(const patch of [
    {libraryId:null},{libraryId:"card-B"},{packInventory:[]},{packInventory:[{packId:"pack-A",packSlot:4}]},
    {packInventory:[...packInventory,{packId:"pack-A",packSlot:8}]}, // copied identity marker
    {packInventory:[...packInventory,{packId:"other",packSlot:0}]},
    {transport:"unknown"},{transport:"running"},{queued:true},{connected:false},{connected:"false"},{edits:"unresolved"}
  ]){
    const gate=createSongSelectionGate();
    assert.equal(start(gate,A,fresh(patch)).state,"blocked",JSON.stringify(patch));
    assert.equal(gate.takeHandoff(fresh()),null);
  }
});
test("PC, directory and Stop do not establish application; owner then fresh proof then one handoff",()=>{
  const gate=createSongSelectionGate();start(gate);
  event(gate,101,"program-change");
  event(gate,102,"file-read");
  event(gate,103,"stop");
  assert.equal(event(gate,104,"revision-verified",{record:record()}).state,"await-owner-selection");
  assert.equal(gate.takeHandoff(fresh({sequence:104,binding})),null);
  assert.equal(owner(gate,105).state,"await-readback");
  assert.equal(proof(gate,106,104).state,"await-readback"); // wrong confirmation lease
  assert.equal(proof(gate,107,105).state,"manual-ready");
  const handoff=gate.takeHandoff(fresh({sequence:107,binding}));
  assert.equal(handoff.authority,"owner-confirmed-not-device-verified");
  assert.equal(handoff.target.songId,A);
  assert.equal(handoff.automatic,false);
  assert.equal(gate.takeHandoff(fresh({sequence:107,binding})),null);
});
test("queued/replaced/same-slot notices retire confirmation and stale replies",()=>{
  const gate=createSongSelectionGate();start(gate);owner(gate,101);
  assert.equal(event(gate,102,"project-queued").state,"await-owner-selection");
  event(gate,103,"stop");
  assert.equal(proof(gate,104,101).state,"await-owner-selection");
  assert.equal(owner(gate,105,binding,{queued:true}).state,"await-owner-selection");
  assert.equal(owner(gate,106).state,"await-readback");
  assert.equal(event(gate,107,"project-applied").state,"await-owner-selection");
  assert.equal(proof(gate,108,106).state,"await-owner-selection");
  owner(gate,109);proof(gate,110,109);
  event(gate,111,"program-change"); // even same slot reload
  assert.equal(gate.takeHandoff(fresh({sequence:111,binding})),null);
  assert.equal(gate.snapshot().state,"await-owner-selection");
});
test("new request, link loss, wrong card, transport or cancel retire pending proof",()=>{
  const gate=createSongSelectionGate();
  const old=start(gate);owner(gate,101);
  start(gate,B,fresh({sequence:102}));
  assert.notEqual(gate.snapshot().requestId,old.requestId);
  gate.observe({requestId:old.requestId,linkEpoch:10,sequence:103,kind:"owner-confirmed",binding});
  assert.equal(gate.snapshot().target.songId,B);
  assert.equal(gate.snapshot().state,"await-owner-selection");
  for(const kind of ["link-lost","library-changed","transport-start","transport-unknown","cancel","edits-changed","timeout"]){
    start(gate);owner(gate,101);
    assert.equal(event(gate,102,kind).state,"retired");
    assert.equal(gate.takeHandoff(fresh({sequence:102,binding})),null);
  }
  start(gate);owner(gate,101);proof(gate,102,101);
  assert.equal(gate.takeHandoff(fresh({sequence:103,binding})),null); // unseen event
  assert.equal(gate.snapshot().state,"retired");
  start(gate);owner(gate,101);proof(gate,102,101);
  assert.equal(gate.takeHandoff(fresh({sequence:102,binding,linkEpoch:11})),null);
});
test("fresh readback must match exact manifest and every dependency; no rollback guess",()=>{
  const gate=createSongSelectionGate();
  start(gate);owner(gate,101);
  const altered=record();altered.evidence.files[2].checksum=sha("d");
  assert.equal(proof(gate,102,101,manifest(),{record:altered}).state,"retired");
  assert.equal(gate.takeHandoff(fresh({sequence:102,binding})),null);
  start(gate);owner(gate,101);
  const renamed=manifest();renamed.name="Other";
  assert.equal(proof(gate,102,101,renamed).state,"retired");
  start(gate);owner(gate,101);
  const wrong=record();wrong.evidence.binding.libraryId="card-B";
  assert.equal(proof(gate,102,101,manifest(),{record:wrong}).state,"retired");
});


test("observation gaps, conflicting inventory and wrong owner confirmation cannot grant a handoff",()=>{
  const gate=createSongSelectionGate();
  start(gate);owner(gate,101);
  assert.equal(proof(gate,103,101).state,"retired");
  start(gate);
  assert.equal(owner(gate,101,{...binding,projectSlot:7}).state,"await-owner-selection");
  assert.equal(owner(gate,102,binding,{packInventory:[...packInventory,{packId:"pack-A",packSlot:7}]}).state,"retired");
  start(gate);owner(gate,101);proof(gate,102,101);
  assert.equal(gate.takeHandoff(fresh({sequence:102,binding,libraryId:"card-B"})),null);
  assert.equal(gate.snapshot().state,"retired");
  const s=start(gate);s.target.binding.projectSlot=9;
  assert.equal(gate.snapshot().target.binding.projectSlot,6);
  start(gate);owner(gate,101);proof(gate,102,101);
  const current=fresh({sequence:102,binding});
  current.packInventory.push({packSlot:8,packId:"pack-A"});
  assert.equal(gate.takeHandoff(current),null);
});
