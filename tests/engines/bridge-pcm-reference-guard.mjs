import assert from "node:assert/strict";
import {saveRhythmTake,saveRhythmProject} from "../../web/rhythm-sample.js";
import {copyRhythmSample} from "../../web/pack-copy.js";

const prefix=[240,0,32,41,1,99,3],digits=n=>Array.from({length:8},(_,i)=>(n>>>(28-4*i))&15);
const number=bytes=>bytes.reduce((n,b)=>n*16+b,0);
function crc32(bytes){
  let crc=-1;
  for(const b of bytes){crc^=b;for(let i=0;i<8;i++)crc=(crc>>>1)^(0xedb88320&-(crc&1));}
  return (~crc)>>>0;
}
function pack(bytes){
  const out=[];
  for(let i=0;i<bytes.length;i+=7){
    const base=out.length;out.push(0);
    for(let j=0;j<7&&i+j<bytes.length;j++){const b=bytes[i+j];out[base]|=(b>>7)<<j;out.push(b&127);}
  }
  return out;
}
function unpack(bytes){
  const out=[];
  for(let i=0;i<bytes.length;i+=8)
    for(let j=1;j<8&&i+j<bytes.length;j++)out.push(bytes[i+j]|(((bytes[i]>>(j-1))&1)<<7));
  return Buffer.from(out);
}
const wav=Buffer.alloc(48);
wav.write("RIFF");wav.writeUInt32LE(40,4);wav.write("WAVEfmt ",8);
wav.writeUInt32LE(16,16);wav.writeUInt16LE(1,20);wav.writeUInt16LE(1,22);
wav.writeUInt32LE(48000,24);wav.writeUInt32LE(96000,28);wav.writeUInt16LE(2,32);
wav.writeUInt16LE(16,34);wav.write("data",36);wav.writeUInt32LE(4,40);
wav.writeInt16LE(1234,44);wav.writeInt16LE(-1234,46);
function native(base=1,flip=2){
  const image=Buffer.alloc(169092);image.write("RUSE");image.writeUInt32LE(image.length,4);
  image.writeUInt32LE(1,8);image.fill(255,0x28cec,0x28cec+8);image[0x28cec]=base;
  const last=0x2e4+63*0xa28+31*8;
  image[last+2]=1;image[last+5]=flip;
  image[last-8+5]=3; // inactive flip must not reserve slot 3
  return image;
}
Object.defineProperty(navigator,"locks",{configurable:true,value:{request(name,operation){
  assert.equal(name,"circuitbuddy-rhythm-files");return operation();
}}});
function card(){
  const pcm=new Map([[0,["00_Kick.wav",wav]]]),projects=new Map([[6,["Unrelated C",native()]]]);
  const writes=[],reads=[],directories=[];
  const input=Object.assign(new EventTarget(),{name:"Circuit Rhythm",state:"connected",open:async()=>{}});
  const reply=body=>input.dispatchEvent(new MessageEvent("midimessage",{data:Uint8Array.from([...prefix,...body,247])}));
  let file,blocks=[],current=true;
  const c={pcm,projects,writes,reads,directories,hook:()=>{},readFault:false,directoryFault:"",current:()=>current,cancel:()=>{current=false;}};
  const output={name:input.name,state:"connected",open:async()=>{},send(packet){
    const m=packet.slice(7,-1),cmd=m[0],type=m[1],dest=m[2];
    if(cmd===64){c.hook("open");reply([4]);return;}
    if(cmd===65)return;
    if(cmd===11){
      directories.push([type,dest]);c.hook("directory",type,dest);
      if(type===2){reply([11,2,2]);reply([12,2,4,65]);reply([12,2,7,66]);return;}
      assert.equal(dest,7,"allocation must inspect the destination pack");
      const rows=[...(type===3?projects:pcm)].sort((a,b)=>a[0]-b[0]);
      if(type===3&&c.directoryFault==="count"){reply([11,type,dest,65,0]);return;}
      if(type===3&&c.directoryFault==="slot"){reply([11,type,dest,1,0]);reply([12,type,dest,64,65]);return;}
      if(type===3&&c.directoryFault==="duplicate"){
        reply([11,type,dest,2,0]);reply([12,type,dest,6,65]);reply([12,type,dest,6,66]);return;
      }
      reply([11,type,dest,rows.length&127,rows.length>>7]);
      for(const [id,[name]] of rows)reply([12,type,dest,id,...Buffer.from(name)]);
      return;
    }
    if(cmd===1&&m[12]===2){
      const addr=m.slice(9,12);reads.push(addr);c.hook("read",...addr);
      const [kind,p,id]=addr;
      const bytes=p===4?wav:(kind===3?projects:pcm).get(id)[1];
      reply([1,...digits(0),...addr,1,...digits(bytes.length)]);
      let block=1;
      for(let i=0;i<bytes.length;i+=8192)reply([2,...digits(block++),...addr,...pack(bytes.subarray(i,i+8192))]);
      reply([3,...digits(block),...addr,...digits(crc32(bytes)^(c.readFault&&kind===3?1:0))]);return;
    }
    if(cmd===1&&m[12]===1){
      file=m.slice(9,12);writes.push(file);blocks=[];
      assert.equal(file[1],7);assert.equal(number(m.slice(13)),file[0]===3?169092:wav.length);
      reply([4,...m.slice(1,12)]);return;
    }
    if(cmd===2){blocks.push(unpack(m.slice(12)));reply([4,...m.slice(1,12)]);return;}
    if(cmd===3){assert.equal(crc32(Buffer.concat(blocks)),number(m.slice(12)));reply([4,...m.slice(1,12)]);return;}
    if(cmd===7){
      const [kind,p,id]=m.slice(1,4);assert.equal(p,7);
      (kind===3?projects:pcm).set(id,[Buffer.from(m.slice(4)).toString(),Buffer.concat(blocks)]);
      reply([4]);return;
    }
    assert.fail("Unexpected command "+cmd);
  }};
  c.access={inputs:[input],outputs:[output]};return c;
}
const save=(c)=>saveRhythmTake(c.access,7,"New Take",wav,c.current);
{
  const c=card(),row=await save(c);
  assert.deepEqual(c.writes,[[5,7,3]],"missing base 1 and final active Flip 2 must stay empty");
  assert.equal(row.id,3);assert.deepEqual(c.pcm.get(3)[1],wav);
  assert.equal(c.pcm.has(1),false);assert.equal(c.pcm.has(2),false);
  assert.deepEqual(c.reads,[[3,7,6],[5,7,3]]);
}
{
  const c=card(),row=await copyRhythmSample(c.access,4,0,7,"Copied");
  assert.equal(row.id,3);assert.deepEqual(c.reads,[[5,4,0],[3,7,6],[5,7,3]]);
}
{
  const c=card();c.pcm.set(8,["08_New Take.wav",wav]);c.readFault=true;
  assert.equal((await save(c)).id,8);assert.deepEqual(c.writes,[]);
  assert.deepEqual(c.reads,[[5,7,8]],"exact existing bytes require no allocation scan");
}
{
  const c=card(),different=Buffer.from(wav);different.writeInt16LE(333,44);
  c.pcm.set(8,["08_New Take.wav",different]);
  await assert.rejects(save(c),/name is already in this pack/);
  assert.deepEqual(c.writes,[]);assert.deepEqual(c.reads,[[5,7,8]]);
}
{
  const c=card();c.projects.set(1,["Earlier A",native(4,5)]);
  const row=await save(c);assert.equal(row.id,3);
  assert.deepEqual(c.reads,[[3,7,1],[3,7,6],[5,7,3]]);
}
{
  const c=card();c.projects.clear();
  assert.equal((await save(c)).id,1);
  assert.deepEqual(c.reads,[[5,7,1]]);
}
for(const fault of ["version","base","flip","crc","project directory","PCM directory","cancel","full","count","slot","duplicate","short"]){
  const c=card();
  if(fault==="short")c.projects.get(6)[1]=native().subarray(0,1000);
  if(fault==="version")c.projects.get(6)[1].writeUInt32LE(2,8);
  if(fault==="base")c.projects.get(6)[1][0x28cec]=128;
  if(fault==="flip")c.projects.get(6)[1][0x2e4+63*0xa28+31*8+5]=128;
  if(fault==="crc")c.readFault=true;
  if(["count","slot","duplicate"].includes(fault))c.directoryFault=fault;
  if(fault==="full")for(let i=3;i<128;i++)c.pcm.set(i,[i+"_sample.wav",wav]);
  if(fault==="project directory")c.hook=(stage,type)=>{if(stage==="directory"&&type===3&&c.directories.filter(([t])=>t===3).length===2)c.projects.set(7,["New project",native(3)]);};
  if(fault==="PCM directory")c.hook=(stage,type)=>{if(stage==="directory"&&type===5&&c.directories.filter(([t])=>t===5).length===2)c.pcm.set(3,["03_User.wav",wav]);};
  if(fault==="cancel")c.hook=stage=>{if(stage==="read")c.cancel();};
  await assert.rejects(save(c),/unverified|unsupported|reference|checksum|changed|in use|safe slot/i,fault);
  assert.deepEqual(c.writes,[],fault+" must refuse before write header");
}
{
  const c=card();const row=await saveRhythmProject(c.access,7,"Native copy",native());
  assert.equal(row.id,0);assert.deepEqual(c.writes,[[3,7,0]],"native project allocation is separate");
  assert.deepEqual(c.reads,[[3,7,0]]);
}
console.log("Bridge sample upload protects saved destination-pack references; no-write reuse, native uploads and cross-pack copy checked.");
