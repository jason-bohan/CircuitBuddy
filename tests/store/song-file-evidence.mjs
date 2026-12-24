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
  const native=Buffer.alloc(169092);native.write("RUSE");native.writeUInt32LE(native.length,4);native.writeUInt32LE(1,8);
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
