// File-backed test adapter for the Song Manager contracts, never a live card adapter.
import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {crc32} from "node:zlib";
import {copyFileSync,existsSync,mkdirSync,readFileSync,readdirSync,renameSync,writeFileSync} from "node:fs";
import {join} from "node:path";
import {decodeStandaloneParts} from "../../web/standalone-parts.js";
import {SONG_FEATURES,validateSongManifest,verifySongRevision,rebuildSongIndex} from "../../web/song-manifest.js";
import {createSongSaveTransaction,verifyRetainedSongSnapshot} from "../../web/song-save-transaction.js";
import {createSongSelectionGate} from "../../web/song-selection.js";
import {observeSongFiles} from "../../web/song-file-evidence.js";

const [mode,root,title]=process.argv.slice(2);
assert.ok(["save","cold"].includes(mode));
const card="fixture-card",aID="11111111-1111-4111-8111-111111111111",bID="22222222-2222-4222-8222-222222222222";
const dirs={a1:"a1",a2:"a2",b1:"b1"};
const bindings={a1:{libraryId:card,packId:"fixture-pack-a",packSlot:0,projectSlot:6},
  a2:{libraryId:card,packId:"fixture-pack-a",packSlot:0,projectSlot:6},
  b1:{libraryId:card,packId:"fixture-pack-b",packSlot:1,projectSlot:6}};
const inventory=[{packId:"fixture-pack-a",packSlot:0},{packId:"fixture-pack-b",packSlot:1}];
const source=key=>join(root,"source",dirs[key]),live=binding=>join(root,"live",binding.packId);
const catalog=join(root,"catalog");
const hash=bytes=>({algorithm:"sha256",value:createHash("sha256").update(bytes).digest("hex")});
const json=path=>JSON.parse(readFileSync(path,"utf8"));
const write=(path,value)=>writeFileSync(path,JSON.stringify(value));
const fileBytes=(directory,file)=>readFileSync(join(directory,file.locator.name));
function nativeImage(bytes){assert.equal(bytes.toString("ascii",0,4),"RUSE");assert.equal(bytes.readUInt32LE(4),bytes.length);}
function wav(bytes){assert.equal(bytes.toString("ascii",0,4),"RIFF");assert.equal(bytes.readUInt32LE(4),bytes.length-8);}
function describe(directory,name,id,kind,space,slot,extra={}){
  const bytes=readFileSync(join(directory,name));
  return {id,kind,locator:{space,slot,name},size:bytes.length,checksum:hash(bytes),...extra};
}
function makeManifest(key){
  const directory=source(key),binding=bindings[key],names=readdirSync(directory);
  const partsName=names.find(n=>n.includes("CB Parts")),takeName=names.find(n=>n.includes("CB Take"));
  const parts=decodeStandaloneParts(readFileSync(join(directory,partsName)));
  const take=readFileSync(join(directory,takeName));wav(take);
  assert.ok(parts.refs?.[0]);assert.equal(parts.refs[0].slot,Number(takeName.split("_")[0]));
  assert.equal(parts.refs[0].size,take.length);assert.equal(parts.refs[0].crc32,crc32(take));
  nativeImage(readFileSync(join(directory,"05_Rehearsal.ncs")));
  const files=[describe(directory,"05_Rehearsal.ncs","native","ncs","project",6),
    describe(directory,partsName,"parts","cbpt","pcm",Number(partsName.split("_")[0]),{generation:parts.generation}),
    describe(directory,takeName,"take","take","pcm",Number(takeName.split("_")[0])),
    ...[0,1].map(n=>describe(directory,names.find(name=>name.startsWith("0"+n+"_")),"drum"+n,"sample","pcm",n))];
  const features=Object.fromEntries(SONG_FEATURES.map(k=>[k,{state:"absent",files:[]}]));
  for(const key of ["project","regions","mixer"])features[key]={state:"present",files:["native"]};
  features.samples={state:"present",files:["native","drum0","drum1"]};
  for(const key of ["engineAssignments","patches","patterns","arp"])features[key]={state:"present",files:["parts"]};
  if(parts.fill)features.verseFill={state:"present",files:["parts"]};
  if(parts.layout)features.kit={state:"present",files:["parts"]};
  features.takes={state:"present",files:["parts","take"]};
  return validateSongManifest({version:1,songId:key==="b1"?bID:aID,revision:key==="a2"?2:1,
    name:title,route:"dock",binding,files,features});
}
// Independently list the disposable directory, not the manifest's expected
// names. The read-only production observer must handle actual compiled hub
// Parts and WAV bytes; the synthetic native image is deliberately version 0.
async function observeCopiedArtifact(manifest,directory){
  const locators=readdirSync(directory).flatMap(name=>{
    const match=/^(\d+)_.+\.(ncs|wav)$/i.exec(name);
    if(!match)return [];
    const project=match[2].toLowerCase()==="ncs";
    return [{space:project?"project":"pcm",slot:Number(match[1])+(project?1:0),name}];
  });
  return observeSongFiles(manifest,{
    binding:structuredClone(manifest.binding),inventory:locators,stillCurrent:()=>true,
    // This sandbox fixture is bounded and immutable during a read.
    readFile:(locator,limit)=>{
      const bytes=readFileSync(join(directory,locator.name));assert.ok(bytes.length<=limit);return bytes;
    }
  });
}
async function checkCopiedArtifact(key){
  const manifest=makeManifest(key),result=await observeCopiedArtifact(manifest,source(key));
  assert.equal(result.state,"observed");
  assert.equal(result.files.find(f=>f.id==="native").state,"corrupt"); // fixture header has version 0
  for(const file of manifest.files.filter(f=>f.kind!=="ncs"))
    assert.deepEqual(result.files.find(f=>f.id===file.id),{...file,state:"verified"});
  assert.equal(result.features,undefined);
}
function observeFiles(manifest,directory,expected=manifest.files){
  return expected.map(file=>{
    try{
      const bytes=fileBytes(directory,file);
      if(file.kind==="ncs")nativeImage(bytes);
      else if(file.kind==="cbpt")assert.equal(decodeStandaloneParts(bytes).generation,file.generation);
      else wav(bytes);
      return {...file,size:bytes.length,checksum:hash(bytes),state:"verified"};
    }catch{return {id:file.id,state:existsSync(join(directory,file.locator.name))?"corrupt":"missing"};}
  });
}
function record(manifest,stage,path){
  const directory=live(manifest.binding),files=observeFiles(manifest,directory);
  // This controlled fixture has precisely the declared feature scope, not a
  // generic device adapter. Observe actual decoder/ref data above; record
  // incompleteness if any feature's required file is missing/corrupt.
  const features=Object.fromEntries(Object.entries(manifest.features).map(([key,f])=>
    [key,f.state==="present"&&f.files.some(id=>files.find(x=>x.id===id)?.state!=="verified")?"missing":f.state]));
  return {stage,manifest,readback:json(path),evidence:{binding:manifest.binding,files,features}};
}
function records(){
  return readdirSync(catalog).filter(name=>name.endsWith(".json")).map(name=>{
    const path=join(catalog,name),m=json(path);
    return record(m,name.endsWith(".committed.json")?"committed":"staged",path);
  });
}
const index=()=>rebuildSongIndex(records(),{libraryId:card});
function context(manifest,sequence,previous=null){
  const directory=live(manifest.binding);
  const slots=manifest.files.filter(f=>f.locator.space==="pcm");
  const rows=slots.map(file=>{
    const matches=readdirSync(directory).filter(name=>/\.wav$/i.test(name)&&Number(name.split("_")[0])===file.locator.slot);
    if(!matches.length)return {slot:file.locator.slot,state:"empty"};
    assert.equal(matches.length,1);
    const bytes=readFileSync(join(directory,matches[0]));
    return {slot:file.locator.slot,state:"verified",file:{...file,locator:{...file.locator,name:matches[0]},
      size:bytes.length,checksum:hash(bytes)}};
  });
  const native=manifest.files[0],old=previous?.files[0];
  const exists=existsSync(join(directory,native.locator.name));
  const nativeObservation=exists?{state:"verified",file:{...(old??native),size:fileBytes(directory,native).length,
    checksum:hash(fileBytes(directory,native))}}:{state:"empty"};
  return {connected:true,linkEpoch:1,libraryId:card,binding:manifest.binding,bindingVerified:true,
    sequence,editVersion:1,transport:"stopped",queued:false,recording:false,capture:false,
    destination:previous?"current":"empty",nativeObservation,inventory:rows};
}
function retain(previous){
  const directory=join(root,"retained");mkdirSync(directory,{recursive:true});
  const archive={kind:"retained-snapshot",snapshotId:"old-a",manifest:previous,
    entries:previous.files.map(file=>({file,key:"retained-"+file.id}))};
  for(const e of archive.entries)copyFileSync(join(live(previous.binding),e.file.locator.name),join(directory,e.key));
  write(join(directory,"archive.json"),archive);
  return readRetained();
}
function readRetained(){
  const directory=join(root,"retained"),archive=json(join(directory,"archive.json"));
  const observed=archive.entries.map(e=>{const b=readFileSync(join(directory,e.key));
    return {key:e.key,size:b.length,checksum:hash(b),state:"verified"};});
  return {archive,readback:json(join(directory,"archive.json")),observedSnapshotId:archive.snapshotId,
    observedScope:"retained-snapshot",observed};
}
function publish(key,previous=null,crash=false){
  const manifest=makeManifest(key),directory=live(manifest.binding);
  mkdirSync(directory,{recursive:true});
  const gate=createSongSaveTransaction(),base=join(catalog,key);
  let seq=0;
  const prior=previous?record(previous,"committed",join(catalog,"a1.committed.json")):null;
  assert.equal(gate.begin({intent:"save",previous:prior,candidate:manifest,highWater:previous?.revision??0,
    knownSongIds:previous?[aID]:key==="b1"?[aID]:[],inventoryComplete:true},context(manifest,seq,previous)).state,"pending");
  while(gate.snapshot().state==="pending"){
    const permit=gate.permit(context(manifest,seq,previous));assert.ok(permit,JSON.stringify(gate.snapshot()));
    let proof;
    switch(permit.step){
      case "retain-previous":proof=retain(previous);break;
      case "stage-manifest":write(base+".staged.json",manifest);proof={stage:"staged",readback:json(base+".staged.json")};break;
      case "audio":
      case "sidecars":
      case "native":
        for(const file of permit.files)if(permit.writes.includes(file.id))copyFileSync(join(source(key),file.locator.name),join(directory,file.locator.name));
        proof={files:observeFiles(manifest,directory,permit.files)};
        if(permit.step==="native")proof.native="saved-and-observed"; // test fixture, not hardware ACK
        break;
      case "verify-payload":proof=record(manifest,"staged",base+".staged.json");break;
      case "publish":
        renameSync(base+".staged.json",base+".committed.json");
        proof=record(manifest,"committed",base+".committed.json");break;
      default:assert.fail(permit.step);
    }
    const result=gate.accept({requestId:permit.requestId,step:permit.step,sequence:++seq,proof},context(manifest,seq,previous));
    if(crash&&permit.step==="native"){
      assert.equal(result.step,"verify-payload");gate.abort("simulated-loss-after-native");
      assert.equal(gate.snapshot().retained.state,"retained-verified");
      assert.equal(gate.snapshot().complete,false);
      return manifest;
    }
    assert.notEqual(result.state,"incomplete",JSON.stringify(result));
  }
  assert.equal(gate.snapshot().state,"complete");
  return manifest;
}
function select(manifest,seq=100){
  const gate=createSongSelectionGate();
  const ctx=(sequence,binding=manifest.binding)=>({connected:true,libraryId:card,linkEpoch:2,sequence,
    packInventory:inventory,transport:"stopped",queued:false,edits:"clean",binding});
  const plan=gate.begin(index(),{songId:manifest.songId,revision:manifest.revision},ctx(seq));
  assert.equal(plan.state,"await-owner-selection");
  const requestId=plan.requestId;
  const evt=(kind,sequence,extra={})=>gate.observe({requestId,linkEpoch:2,kind,sequence,...extra});
  assert.equal(evt("program-change",++seq).state,"await-owner-selection");
  assert.equal(gate.takeHandoff(ctx(seq)),null);
  assert.equal(evt("owner-confirmed",++seq,{settled:true,binding:manifest.binding,context:ctx(seq)}).state,"await-readback");
  const confirmationSequence=seq;
  const path=join(catalog,manifest.songId===aID?"a1.committed.json":"b1.committed.json");
  assert.equal(evt("revision-verified",++seq,{confirmationSequence,context:ctx(seq),record:record(manifest,"committed",path)}).state,"manual-ready");
  return {gate,ctx,evt,seq};
}
if(mode==="save"){
  for(const key of ["a1","a2","b1"])await checkCopiedArtifact(key);
  mkdirSync(catalog,{recursive:true});
  const a1=publish("a1"),b1=publish("b1");
  assert.equal(index().songs.filter(s=>s.latest).length,2);
  assert.equal(a1.name,b1.name);
  publish("a2",a1,true);
  assert.equal(index().songs.find(s=>s.id===aID).latest,null);
  assert.equal(verifyRetainedSongSnapshot(a1,readRetained()).state,"retained-verified");
  console.log("publication rehearsal passed");
}else{
  // Independent process: obtain records from disk, not the writer's memory.
  const a1=json(join(catalog,"a1.committed.json")),b1=json(join(catalog,"b1.committed.json"));
  assert.equal(index().songs.find(s=>s.id===aID).latest,null);
  assert.equal(index().songs.find(s=>s.id===bID).latest.revision,1);
  assert.equal(verifyRetainedSongSnapshot(a1,readRetained()).state,"retained-verified");
  // Explicit fixture-only recovery of native image; no automatic restore.
  copyFileSync(join(root,"retained","retained-native"),join(live(a1.binding),"05_Rehearsal.ncs"));
  assert.equal(index().songs.find(s=>s.id===aID).latest.revision,1);
  assert.equal(index().songs[0].latest.name,index().songs[1].latest.name);
  let selection=select(b1);
  assert.equal(selection.gate.takeHandoff(selection.ctx(selection.seq)).target.songId,bID);
  selection=select(a1);
  selection.evt("project-queued",selection.seq+1);
  assert.equal(selection.gate.takeHandoff(selection.ctx(selection.seq+1)),null);
  assert.equal(rebuildSongIndex(records(),{libraryId:"wrong-card"}).songs.length,0);
  const take=b1.files.find(f=>f.kind==="take"),path=join(live(b1.binding),take.locator.name);
  const original=readFileSync(path),changed=Buffer.from(original);changed[changed.length-1]^=1;
  writeFileSync(path,changed);
  const changedEvidence=await observeCopiedArtifact(b1,live(b1.binding));
  assert.equal(changedEvidence.files.find(f=>f.id==="take").state,"changed");
  assert.equal(changedEvidence.files.find(f=>f.id==="parts").state,"unverified");
  assert.equal(index().songs.find(s=>s.id===bID).latest,null);
  writeFileSync(path,original);
  const missing=path+".missing";
  renameSync(path,missing);
  assert.equal(index().songs.find(s=>s.id===bID).latest,null);
  renameSync(missing,path);
  assert.equal(index().songs.find(s=>s.id===bID).latest.revision,1);
  selection=select(b1);
  selection.evt("cancel",selection.seq+1);
  assert.equal(selection.gate.takeHandoff(selection.ctx(selection.seq+1)),null);
  console.log("cold index and selection rehearsal passed");
}
