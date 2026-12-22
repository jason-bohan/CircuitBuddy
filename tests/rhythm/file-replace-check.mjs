// #662 bench page logic: web/rhythm-file-replace.js against a fake Rhythm file
// service that either replaces an occupied slot or refuses it.
import test from "node:test";
import assert from "node:assert/strict";
import {writeSlot, runReplaceCheck, encodeBlock, testWave, TEST_STEM} from "../../web/rhythm-file-replace.js";

const prefix=[0xf0,0,0x20,0x29,1,0x63,3];
const nib=a=>a.reduce((n,v)=>n*16+v,0);
const decode=e=>{const o=[];for(let i=0;i<e.length;i+=8)e.slice(i+1,i+8).forEach((b,j)=>o.push(b|((e[i]>>j)&1)<<7));return o;};
function crc32(bytes){let c=~0;for(const b of bytes){c^=b;for(let k=0;k<8;k++)c=(c>>>1)^(c&1?0xedb88320:0);}return ~c>>>0;}

function fakeRhythm({replace, silentAfter=null}){
  const slots=new Map();
  const listeners=new Set(); let pending=null, sent=0;
  const reply=body=>queueMicrotask(()=>listeners.forEach(f=>f({data:Uint8Array.from([...prefix,...body,0xf7])})));
  const input={name:"Circuit Rhythm",state:"connected",open:async()=>{},
    addEventListener:(_,f)=>listeners.add(f),removeEventListener:(_,f)=>listeners.delete(f)};
  const output={name:"Circuit Rhythm",state:"connected",open:async()=>{},send(msg){
    sent++;
    if(silentAfter!==null&&sent>silentAfter)return;
    const cmd=msg[7], b=msg.slice(8,-1);
    if(cmd===64)return reply([4,...Array(12).fill(0)]);
    if(cmd===65)return;
    if(cmd===1){const slot=b[10];
      if(slots.has(slot)&&!replace)return reply([5,...Array(11).fill(0),9]);
      pending={slot,size:nib(b.slice(12,20)),data:[]};return reply([4,...b.slice(0,11)]);}
    if(cmd===2){pending.data.push(...decode(b.slice(11)));return reply([4,...b.slice(0,11)]);}
    if(cmd===3){
      if(pending.data.length!==pending.size||crc32(pending.data)!==nib(b.slice(11,19)))return reply([5,...Array(11).fill(0),7]);
      const old=slots.get(pending.slot);slots.set(pending.slot,{name:old?.name??"",data:Uint8Array.from(pending.data)});
      return reply([4,...b.slice(0,11)]);}
    if(cmd===7){const s=slots.get(b[2]);s.name=String.fromCharCode(...b.slice(3));return reply([4,...Array(8).fill(0),...b.slice(0,3)]);}
  }};
  const access={inputs:new Map([["i",input]]),outputs:new Map([["o",output]])};
  const directory=async()=>[...slots].map(([id,s])=>({id,name:s.name})).sort((a,b)=>a.id-b.id);
  const read=async(_,__,slot)=>slots.get(slot)?.data??null;
  return {access,slots,directory,read};
}

test("encodeBlock packs seven bytes behind a high-bit byte", ()=>{
  const data=Uint8Array.from({length:300},(_,i)=>i*7&255);
  assert.deepEqual(decode(encodeBlock(data)),[...data]);
});

test("the test WAV is a 48 kHz mono file carrying a cbks chunk", ()=>{
  const w=testWave(4800,"A"), v=new DataView(w.buffer);
  assert.equal(String.fromCharCode(...w.subarray(36,40)),"cbks");
  assert.equal(v.getUint32(24,true),48000);
  assert.equal(v.getUint32(4,true)+8,w.length);
});

test("a Rhythm that replaces in place reports yes and leaves the other slot alone", async()=>{
  const r=fakeRhythm({replace:true});
  const out=await runReplaceCheck(r.access,3,{directory:r.directory,read:r.read});
  assert.equal(out.slot,0);
  assert.equal(out.new_file.name,"ack");
  assert.equal(out.new_reads_back,"first");
  assert.equal(out.new_listed_as,"00_"+TEST_STEM+".wav");
  assert.equal(out.after_same_length,"new");
  assert.equal(out.after_longer,"longer");
  assert.equal(out.replace_in_place,"yes");
  assert.equal(out.others_unchanged,true);
});

test("a pack that already holds samples is refused before any write", async()=>{
  const r=fakeRhythm({replace:true});
  r.slots.set(0,{name:"00_Kick.wav",data:Uint8Array.of(1,2,3)});
  let writes=0;
  await assert.rejects(runReplaceCheck(r.access,3,{directory:r.directory,read:r.read,write:async()=>{writes++;}}),/already holds samples/);
  assert.equal(writes,0);
});

test("a Rhythm that refuses an occupied slot reports the code and the old bytes", async()=>{
  const r=fakeRhythm({replace:false});
  const out=await runReplaceCheck(r.access,3,{directory:r.directory,read:r.read});
  assert.equal(out.same_length.header,"refused 09");
  assert.equal(out.after_same_length,"old");
  assert.equal(out.replace_in_place,"no");
  assert.equal(out.samples_after,1);
});

test("a second run reuses its own test file instead of taking another slot", async()=>{
  const r=fakeRhythm({replace:true});
  await runReplaceCheck(r.access,3,{directory:r.directory,read:r.read});
  const again=await runReplaceCheck(r.access,3,{directory:r.directory,read:r.read});
  assert.equal(again.new_file,"reused");
  assert.equal(again.slot,0);
  assert.equal(again.samples_after,1);
});

test("silence ends the session as silent, without a retry", async()=>{
  const r=fakeRhythm({replace:true,silentAfter:1});
  const steps=await writeSlot(r.access,3,1,testWave(10,"A"),"01_x.wav",{wait:20});
  assert.deepEqual(steps,{begin:"ack",header:"silent"});
});
