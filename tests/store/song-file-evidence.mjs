import assert from "node:assert/strict";
import {test} from "node:test";
import {mkdtemp,rm,writeFile,readFile} from "node:fs/promises";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {createHash} from "node:crypto";
import {crc32} from "node:zlib";
import {SONG_FEATURES,verifySongRevision} from "../../web/song-manifest.js";
import {observeSongFiles} from "../../web/song-file-evidence.js";

const binding={libraryId:"card-A",packId:"pack-A",packSlot:4,projectSlot:6};
const checksum=(bytes,algorithm="sha256")=>({algorithm,value:algorithm==="sha256"?
  createHash("sha256").update(bytes).digest("hex"):crc32(bytes).toString(16).padStart(8,"0")});
function wav(frames=128,chunk=null,body=null){
  const len=44+2*frames+(chunk?8+body.length+(body.length&1):0);
  const bytes=Buffer.alloc(len);
  bytes.write("RIFF");bytes.writeUInt32LE(len-8,4);bytes.write("WAVEfmt ",8);
  bytes.writeUInt32LE(16,16);bytes.writeUInt16LE(1,20);bytes.writeUInt16LE(1,22);
  bytes.writeUInt32LE(48000,24);bytes.writeUInt32LE(96000,28);
  bytes.writeUInt16LE(2,32);bytes.writeUInt16LE(16,34);
  let at=36;
  if(chunk){bytes.write(chunk,at);bytes.writeUInt32LE(body.length,at+4);body.copy(bytes,at+8);at+=8+body.length+(body.length&1);}
  bytes.write("data",at);bytes.writeUInt32LE(frames*2,at+4);
  return bytes;
}
function parts(take,generation=1){
  const body=Buffer.alloc(8+14*3+88+48);
  body.write("CBP1");body[4]=2;body[5]=40;body.writeUInt16LE(generation,6);
  for(let i=0;i<14;i++)body[8+i*3]=1;
  const rack=8+14*3;body[rack+11]=2;body[rack+22]=3;
  const refs=rack+88;body[refs]=12+1;body.writeUIntLE(take.length,refs+1,3);
  body.writeUInt32LE(crc32(take),refs+4);
  return wav(2400,"cbpt",body);
}
function knobs(generation=1){
  const body=Buffer.alloc(27);body.write("CBK1");body[4]=1;body[5]=1;body.writeUInt16LE(generation,6);
  body.writeUInt16LE(1234,8);body[25]=128;
  return wav(2400,"cbks",body);
}
function fixture(){
  const native=Buffer.alloc(169092);native.write("RUSE");native.writeUInt32LE(native.length,4);native.writeUInt32LE(1,8);native.fill(13,0x28cec,0x28cec+8);
  const sample=wav();sample.writeUInt32LE(0,4); // Rhythm-recorded RIFF size zero is supported
  const take=wav(300),part=parts(take),knob=knobs();
  const entries=[
    ["native","ncs","project",6,"05_Backbeat.ncs",native],
    ["parts","cbpt","pcm",10,"10_CB Parts 06-0001.wav",part,1],
    ["knobs","cbks","pcm",11,"11_CB Knobs 06-0001.wav",knob,1],
    ["take","take","pcm",12,"12_CB Take 01.wav",take],
    ["sample","sample","pcm",13,"13_Kick.wav",sample]
  ];
  const bytes=new Map(),files=entries.map(([id,kind,space,slot,name,data,generation])=>{
    bytes.set(id,data);
    return {id,kind,locator:{space,slot,name},size:data.length,checksum:checksum(data,id==="sample"?"crc32":"sha256"),
      ...(generation===undefined?{}:{generation})};
  });
  const features=Object.fromEntries(SONG_FEATURES.map(key=>[key,{state:"absent",files:[]}]));
  features.project={state:"present",files:["native"]};features.takes={state:"present",files:["parts","take"]};
  features.buddyPlayKnobs={state:"present",files:["knobs"]};features.samples={state:"present",files:["sample"]};
  const manifest={version:1,songId:"11111111-1111-4111-8111-111111111111",revision:1,
    name:"Backbeat",route:"dock",binding:{...binding},files,features};
  const inventory=files.map(f=>({...f.locator}));
  return {manifest,inventory,bytes};
}
const byId=(result,id)=>result.files.find(f=>f.id===id);
const source=(f,overrides={})=>({binding:{...binding},inventory:f.inventory,
  stillCurrent:()=>true,readFile:async locator=>{
    const file=f.manifest.files.find(x=>x.locator.name===locator.name);
    return file?f.bytes.get(file.id)??null:null;
  },...overrides});
function replace(f,id,bytes){
  f.bytes.set(id,bytes);
  const file=f.manifest.files.find(x=>x.id===id);
  file.size=bytes.length;file.checksum=checksum(bytes,file.checksum.algorithm);
}
test("read actual copied pack bytes with SHA/CRC and exact generation, never fake feature coverage or publication",async()=>{
  const f=fixture(),folder=await mkdtemp(join(tmpdir(),"song-copy-"));
  try{
    for(const file of f.manifest.files)await writeFile(join(folder,file.locator.name),f.bytes.get(file.id));
    const result=await observeSongFiles(f.manifest,source(f,{readFile:loc=>readFile(join(folder,loc.name))}));
    assert.equal(result.state,"observed");
    assert.deepEqual(result.files,f.manifest.files.map(file=>({...file,state:"verified"})));
    assert.equal(result.features,undefined);assert.equal(result.stage,undefined);
    assert.deepEqual(result.sampleFlips,[{id:"native",state:"none-stored",steps:[]}]);
    const record={stage:"committed",manifest:f.manifest,readback:structuredClone(f.manifest),evidence:result};
    // File evidence alone cannot establish whole-song semantic coverage.
    assert.equal(verifySongRevision(record).state,"incomplete");
    for(const file of f.manifest.files)assert.deepEqual(await readFile(join(folder,file.locator.name)),f.bytes.get(file.id));
  }finally{await rm(folder,{recursive:true,force:true});}
});
test("same-length renamed/replaced bytes and duplicate slots refuse exact verification",async()=>{
  const f=fixture();const changed=Buffer.from(f.bytes.get("sample"));changed[44]^=1;
  f.bytes.set("sample",changed);
  let result=await observeSongFiles(f.manifest,source(f));
  assert.equal(byId(result,"sample").state,"changed");
  f.inventory.push({...f.inventory[4],name:"13_SomethingElse.wav"});
  result=await observeSongFiles(f.manifest,source(f));
  assert.equal(byId(result,"sample").state,"unverified");
  f.inventory.pop();f.inventory[4]={...f.inventory[4],name:"13_New.wav"};
  result=await observeSongFiles(f.manifest,source(f));
  assert.equal(byId(result,"sample").state,"changed");
});
test("format validity is independent of a matching hash and size",async()=>{
  for(const [id,mutate] of [
    ["native",b=>b.writeUInt32LE(2,8)],["native",b=>b.writeUInt32LE(1,4)],
    ["parts",b=>b[44]=0],["parts",b=>b.writeUInt16LE(2,50)],
    ["knobs",b=>b.writeUInt16LE(2,50)],["knobs",b=>b[49]=3],
    ["take",b=>b.writeUInt32LE(0,4)],["sample",b=>b.writeUInt32LE(99999,40)]
  ]){
    const f=fixture(),bytes=Buffer.from(f.bytes.get(id));mutate(bytes);replace(f,id,bytes);
    const result=await observeSongFiles(f.manifest,source(f));
    assert.notEqual(byId(result,id).state,"verified",id);
  }
});
test("duplicate knob hashes cannot verify even when exact bytes and generation match",async()=>{
  const f=fixture();
  const body=Buffer.alloc(8+19*2);body.write("CBK1");body[4]=1;body[5]=2;body.writeUInt16LE(1,6);
  body.writeUInt16LE(1234,8);body.writeUInt16LE(1234,27);body[10]=55;body[29]=91;
  body[25]=128;body[44]=128;
  replace(f,"knobs",wav(2400,"cbks",body));
  const result=await observeSongFiles(f.manifest,source(f));
  assert.notEqual(byId(result,"knobs").state,"verified");
  body.writeUInt16LE(1235,27);
  replace(f,"knobs",wav(2400,"cbks",body));
  const unique=await observeSongFiles(f.manifest,source(f));
  assert.equal(byId(unique,"knobs").state,"verified");
});
test("version 2 and 3 knob files verify with their pairing record before the rows",async()=>{
  for(const [version,head] of [[2,20],[3,24]]){
    const f=fixture();
    const body=Buffer.alloc(head+19);body.write("CBK1");body[4]=version;body[5]=1;body.writeUInt16LE(1,6);
    body[8]=version===3?3:1;body.writeUInt16LE(1234,head);body[head+18]=128;
    replace(f,"knobs",wav(2400,"cbks",body));
    const result=await observeSongFiles(f.manifest,source(f));
    assert.equal(byId(result,"knobs").state,"verified",`v${version}`);
    const bad=Buffer.from(body);bad[4]=4;
    replace(f,"knobs",wav(2400,"cbks",bad));
    assert.notEqual(byId(await observeSongFiles(f.manifest,source(f)),"knobs").state,"verified","v4 is unknown");
  }
});
test("matching file hash must not hide mismatched Parts take length/CRC or missing referenced audio",async()=>{
  for(const mutate of [
    f=>{const b=Buffer.from(f.bytes.get("take"));b[44]^=1;replace(f,"take",b);},
    f=>{replace(f,"take",wav(301));},
    f=>{f.bytes.delete("take");},
    f=>{f.inventory=f.inventory.filter(row=>row.slot!==12);}
  ]){
    const f=fixture();mutate(f);
    const result=await observeSongFiles(f.manifest,source(f));
    assert.notEqual(byId(result,"parts").state,"verified");
    assert.notEqual(byId(result,"take").state,"verified");
  }
  const f=fixture();f.manifest.features.takes={state:"absent",files:[]};
  f.manifest.features.patterns={state:"present",files:["parts"]};
  f.manifest.files=f.manifest.files.filter(file=>file.id!=="take");
  const result=await observeSongFiles(f.manifest,source(f));
  assert.notEqual(byId(result,"parts").state,"verified");
});
test("wrong or retired source refuses every file, even after some successful reads",async()=>{
  const f=fixture();let reads=0,live=true;
  let result=await observeSongFiles(f.manifest,source(f,{binding:{...binding,packId:"wrong"},readFile:async()=>{reads++;}}));
  assert.equal(reads,0);assert.equal(result.state,"wrong-binding");
  result=await observeSongFiles(f.manifest,source(f,{stillCurrent:()=>live,readFile:async loc=>{
    const file=f.manifest.files.find(x=>x.locator.name===loc.name);
    if(++reads===2)live=false;
    return f.bytes.get(file.id);
  }}));
  assert.equal(result.state,"retired");
  assert.ok(result.files.every(file=>file.state==="unverified"));
  assert.equal(reads,2);
});
test("unsupported engine is not verified by hash alone; a bounded read exception fails closed",async()=>{
  let f=fixture();
  const engine=Buffer.from("not a validated engine"),file={id:"engine",kind:"engine",
    locator:{space:"pack",slot:null,name:"Engine.dse"},size:engine.length,checksum:checksum(engine)};
  f.manifest.files.push(file);f.inventory.push(file.locator);f.bytes.set("engine",engine);
  f.manifest.features.engineAssignments={state:"present",files:["engine"]};
  let result=await observeSongFiles(f.manifest,source(f));
  assert.equal(byId(result,"engine").state,"unsupported");
  f=fixture();result=await observeSongFiles(f.manifest,source(f,{readFile:async(_loc,max)=>{assert.equal(max,16*1024*1024);throw Error("truncated transfer");}}));
  assert.ok(result.files.every(x=>x.state!=="verified"));
});

const BASE_SLOTS_AT=0x28cec;
function nativeSlots(f,slots){
  const image=Buffer.from(f.bytes.get("native"));
  image.set(slots,BASE_SLOTS_AT);
  replace(f,"native",image);
}
test("exact native base assignments require each referenced PCM slot, not an unrelated hashed audio file",async()=>{
  const f=fixture();
  nativeSlots(f,[9,13,13,9,13,13,13,13]);
  let result=await observeSongFiles(f.manifest,source(f));
  assert.equal(byId(result,"sample").state,"verified"); // unrelated to missing slot 9
  assert.notEqual(byId(result,"native").state,"verified");
  assert.equal(result.baseAssignments[0].state,"incomplete");
  assert.equal(result.baseAssignments[0].tracks[0].slot,9);
  assert.equal(result.baseAssignments[0].tracks[0].state,"missing-manifest-audio");
  const claimedCoverage=Object.fromEntries(Object.entries(f.manifest.features).map(([key,feature])=>[key,feature.state]));
  assert.equal(verifySongRevision({stage:"committed",manifest:f.manifest,readback:structuredClone(f.manifest),
    evidence:{...result,features:claimedCoverage}}).state,"incomplete");

  const bytes=wav(64),file={id:"drum9",kind:"sample",locator:{space:"pcm",slot:9,name:"09_Snare.wav"},
    size:bytes.length,checksum:checksum(bytes)};
  f.manifest.files.push(file);f.inventory.push({...file.locator});f.bytes.set(file.id,bytes);
  // Even an exact, present extra file must be linked to the samples feature.
  f.manifest.features.kit={state:"present",files:[file.id]};
  result=await observeSongFiles(f.manifest,source(f));
  assert.notEqual(byId(result,"native").state,"verified");
  assert.equal(result.baseAssignments[0].tracks[0].state,"not-covered");
  f.manifest.features.samples.files.push(file.id);
  result=await observeSongFiles(f.manifest,source(f));
  assert.equal(result.baseAssignments[0].state,"verified-base-only");
  assert.equal(byId(result,"native").state,"verified");
  const slots=result.baseAssignments[0].tracks;
  assert.deepEqual(slots.filter(t=>t.slot===9).map(t=>[t.track,t.fileId]),[[1,"drum9"],[4,"drum9"]]);
  assert.equal(result.features,undefined); // not proof of per-step flips or entire coverage

  f.inventory.push({...file.locator,name:"09_Other.wav"});
  result=await observeSongFiles(f.manifest,source(f));
  assert.notEqual(byId(result,"native").state,"verified");
  f.inventory.pop();
  const changed=Buffer.from(bytes);changed[44]^=1;f.bytes.set(file.id,changed);
  result=await observeSongFiles(f.manifest,source(f));
  assert.equal(byId(result,"drum9").state,"changed");
  assert.notEqual(byId(result,"native").state,"verified");
  f.bytes.set(file.id,bytes);f.bytes.delete(file.id);
  result=await observeSongFiles(f.manifest,source(f));
  assert.notEqual(byId(result,"native").state,"verified");
});
test("invalid slot, sidecar target and contradicted absence are never positive coverage",async()=>{
  for(const slot of [255,10]){
    const f=fixture();nativeSlots(f,[slot,13,13,13,13,13,13,13]);
    const result=await observeSongFiles(f.manifest,source(f));
    assert.notEqual(byId(result,"native").state,"verified");
    assert.equal(result.baseAssignments[0].state,"incomplete");
  }
  const f=fixture();
  f.manifest.features.samples={state:"absent",files:[]};
  f.manifest.features.kit={state:"present",files:["sample"]};
  const result=await observeSongFiles(f.manifest,source(f));
  assert.notEqual(byId(result,"native").state,"verified");
  assert.equal(result.baseAssignments[0].state,"incomplete");
});

test("assigned take can also be native PCM; incomplete empty-slot observation is not absence proof",async()=>{
  let f=fixture();
  nativeSlots(f,[12,13,13,13,13,13,13,13]);
  f.manifest.features.samples.files.push("take");
  let result=await observeSongFiles(f.manifest,source(f));
  assert.equal(result.baseAssignments[0].state,"verified-base-only");
  assert.equal(result.baseAssignments[0].tracks[0].fileId,"take");
  flipCell(f,5,7,25,0x10,12);
  result=await observeSongFiles(f.manifest,source(f));
  assert.equal(byId(result,"native").state,"verified");
  assert.deepEqual(result.sampleFlips[0].steps,[{track:5,pattern:7,step:25,slot:12,state:"verified",fileId:"take"}]);
  // A native-only empty fixture has no listed base slot audio. Its native
  // bytes can still match; the file observer must not assert absent samples.
  f=fixture();
  f.manifest.files=f.manifest.files.filter(file=>file.id==="native");
  for(const key of SONG_FEATURES)if(key!=="project")f.manifest.features[key]={state:"absent",files:[]};
  f.inventory=f.inventory.filter(row=>row.space==="project");
  result=await observeSongFiles(f.manifest,source(f));
  assert.equal(byId(result,"native").state,"verified");
  assert.equal(result.baseAssignments[0].state,"unverified");
  assert.equal(result.features,undefined);
});

function flipCell(f,track,pattern,step,flags,slot){
  const image=Buffer.from(f.bytes.get("native"));
  const at=0x2e4+0x5140*(track-1)+0xa28*(pattern-1)+8*(step-1);
  image[at+2]=flags;image[at+5]=slot;replace(f,"native",image);
}
test("active Sample Flip in a different stored pattern requires its exact independently read PCM file",async()=>{
  const f=fixture();
  flipCell(f,8,8,32,0x20,9);
  flipCell(f,2,4,17,1,9);
  // Empty cells with stale override bytes and a high status bit are not hits.
  flipCell(f,1,1,1,0x80,127);
  // An ordinary active hit with FF inherits the already-verified base.
  flipCell(f,7,1,1,0x3f,255);
  let result=await observeSongFiles(f.manifest,source(f));
  assert.equal(result.baseAssignments[0].state,"verified-base-only");
  assert.notEqual(byId(result,"native").state,"verified");
  assert.deepEqual(result.sampleFlips[0].steps.map(({track,pattern,step,slot,state})=>[track,pattern,step,slot,state]),
    [[2,4,17,9,"missing-manifest-audio"],[8,8,32,9,"missing-manifest-audio"]]);
  const bytes=wav(64),file={id:"flip9",kind:"sample",locator:{space:"pcm",slot:9,name:"09_Flip.wav"},
    size:bytes.length,checksum:checksum(bytes)};
  f.manifest.files.push(file);f.inventory.push({...file.locator});f.bytes.set(file.id,bytes);
  f.manifest.features.kit={state:"present",files:[file.id]};
  result=await observeSongFiles(f.manifest,source(f));
  assert.notEqual(byId(result,"native").state,"verified");
  assert.equal(result.sampleFlips[0].steps[0].state,"not-covered");
  f.manifest.features.samples.files.push(file.id);
  result=await observeSongFiles(f.manifest,source(f));
  assert.equal(byId(result,"native").state,"verified");
  assert.equal(result.sampleFlips[0].state,"verified-flips-only");
  assert.ok(result.sampleFlips[0].steps.every(s=>s.fileId==="flip9"&&s.state==="verified"));
  assert.equal(result.features,undefined);
  f.inventory.push({...file.locator,name:"09_Duplicate.wav"});
  result=await observeSongFiles(f.manifest,source(f));
  assert.notEqual(byId(result,"native").state,"verified");
  f.inventory.pop();
  const changed=Buffer.from(bytes);changed[44]^=1;f.bytes.set(file.id,changed);
  result=await observeSongFiles(f.manifest,source(f));
  assert.notEqual(byId(result,"native").state,"verified");
});

test("active flip cannot resolve an invalid slot, a sidecar or unverified sample feature",async()=>{
  for(const slot of [128,254,10]){
    const f=fixture();flipCell(f,3,6,19,2,slot);
    const result=await observeSongFiles(f.manifest,source(f));
    assert.notEqual(byId(result,"native").state,"verified");
    assert.equal(result.sampleFlips[0].state,"incomplete");
    assert.equal(result.sampleFlips[0].steps[0].state,slot===10?"not-audio":"unknown-slot");
  }
  const f=fixture();flipCell(f,1,1,1,1,9);
  f.manifest.features.samples={state:"absent",files:[]};
  f.manifest.features.kit={state:"present",files:["sample"]};
  // All base assignments are unobserved, so this isolates the explicit flip.
  f.inventory=f.inventory.filter(r=>r.slot!==13);
  const result=await observeSongFiles(f.manifest,source(f));
  assert.notEqual(byId(result,"native").state,"verified");
  assert.equal(result.sampleFlips[0].state,"incomplete");
});

function competingArchive(f,kind,generation,slot=20,project=6){
  const label=kind==="cbpt"?"Parts":"Knobs";
  f.inventory.push({space:"pcm",slot,name:`${String(slot).padStart(2,"0")}_CB ${label} ${String(project).padStart(2,"0")}-${String(generation).padStart(4,"0")}.wav`});
}

test("listed newer or duplicate same-project archives cannot certify the older exact revision",async()=>{
  for(const [id,kind] of [["parts","cbpt"],["knobs","cbks"]]){
    for(const generation of [1,2]){
      const f=fixture();
      competingArchive(f,kind,generation);
      const result=await observeSongFiles(f.manifest,source(f));
      assert.notEqual(byId(result,id).state,"verified",id+" shadow "+generation);
      assert.ok(result.diagnostics.some(d=>d.id===id&&d.reason==="sidecar-generation-shadowed"));
      const featureClaims=Object.fromEntries(Object.entries(f.manifest.features).map(([name,feature])=>[name,feature.state]));
      assert.equal(verifySongRevision({stage:"committed",manifest:f.manifest,readback:structuredClone(f.manifest),
        evidence:{...result,features:featureClaims}}).state,"incomplete");
    }
    const f=fixture();
    // Firmware uses the mod-9999 forward half-range, so 1 supersedes 9999.
    const bytes=id==="parts"?parts(f.bytes.get("take"),9999):knobs(9999);
    replace(f,id,bytes);
    const file=f.manifest.files.find(x=>x.id===id);
    file.generation=9999;
    file.locator.name=file.locator.name.replace("0001.wav","9999.wav");
    f.inventory=f.manifest.files.map(x=>({...x.locator}));
    competingArchive(f,kind,1);
    assert.notEqual(byId(await observeSongFiles(f.manifest,source(f)),id).state,"verified");
  }
});

test("older backup and another project's archive do not shadow current archive",async()=>{
  const f=fixture();
  for(const kind of ["cbpt","cbks"]){
    competingArchive(f,kind,9999,kind==="cbpt"?20:21);
    competingArchive(f,kind,2,kind==="cbpt"?22:23,7);
  }
  const result=await observeSongFiles(f.manifest,source(f));
  assert.ok(result.files.every(file=>file.state==="verified"));
});

test("omitted current-project Parts or Knobs cannot certify native-only coverage",async()=>{
  for(const kind of ["cbpt","cbks"]){
    const f=fixture();
    if(kind==="cbpt"){
      f.manifest.files=f.manifest.files.filter(file=>!["parts","take"].includes(file.id));
      f.manifest.features.takes={state:"absent",files:[]};
    }else{
      f.manifest.files=f.manifest.files.filter(file=>file.id!=="knobs");
      f.manifest.features.buddyPlayKnobs={state:"absent",files:[]};
    }
    const result=await observeSongFiles(f.manifest,source(f));
    assert.notEqual(byId(result,"native").state,"verified",kind);
    assert.ok(result.diagnostics.some(d=>d.id==="native"&&d.reason==="project-sidecar-omitted"));
  }
});

test("device-compatible listed names still compete before their bytes are read",async()=>{
  for(const name of ["CB PARTS 06-0002.WAV","007_CB Parts 06-0002.wav"]){
    const f=fixture();
    f.inventory.push({space:"pcm",slot:20,name});
    const result=await observeSongFiles(f.manifest,source(f));
    assert.notEqual(byId(result,"parts").state,"verified");
    assert.ok(result.diagnostics.some(d=>d.reason==="sidecar-generation-shadowed"));
  }
});
