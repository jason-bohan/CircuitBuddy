import test from "node:test";
import assert from "node:assert/strict";
import {rhythmPacksBridge, readRhythmPackActive} from "../../web/rhythm-packs-bridge.js";
import {rhythmDirectory} from "../../web/rhythm-sample.js";

const header=[240,125,67,66,113];
const req=(op=0,n=1,page=0)=>[...header,op,1,n,0,0,0,page,247];
const port=()=>({state:"connected"});
const settings=[240,0,32,41,1,99,9];
test("active settings is one read request, with frame and port validation", async()=>{
  class Port extends EventTarget{
    state="connected";
    async open(){}
    data(data){const e=new Event("midimessage");e.data=data;this.dispatchEvent(e);}
  }
  const input=new Port(),output=new Port(),sent=[];
  const reply=[...settings,...Array(18).fill(0),4,247];
  output.send=bytes=>{
    sent.push(bytes);
    input.data([...reply.slice(0,25),32,247]); // cannot mark an invalid slot active.
    input.data(reply);
  };
  assert.equal(await readRhythmPackActive({input,output}),4);
  assert.deepEqual(sent,[[240,0,32,41,1,99,73,247]]);
});

test("catalogue refresh requires observed Stop and is independent of active pack",async()=>{
  const input=port(),output=port(),sent=[];
  let active=3,reads=0;
  const b=rhythmPacksBridge({send:x=>sent.push(x),readActive:async()=>active,readCatalogue:async(_ports,allowed)=>{
    assert(allowed());reads++;
    return [{id:31,name:"Last"},{id:3,name:"Rings"},{id:1,name:"Formant"},{id:12,name:"Other"},{id:5,name:"Fifth"}];
  }});
  const next=async d=>{assert(b.packet(d));await new Promise(r=>setImmediate(r));return sent.at(-1);};
  b.attach(input,output);
  assert.equal(b.packet([1,2,3]),false);
  assert.equal((await next(req(1)))[12],2); // needs Stop, no directory.
  b.observe(port(),[252]);
  assert.equal((await next(req(1,2)))[12],2); // wrong input.
  assert.equal(reads,0);
  b.observe(input,[252]);
  const first=await next(req(1,3));
  assert.deepEqual(first.slice(0,20),[...header,2,1,3,0,0,0,0,1,3,5,42,32,0,0,8]);
  assert.equal(new TextDecoder().decode(Uint8Array.from(first.slice(22,29))),"Formant");
  b.observe(input,[250]);active=1;
  const last=await next(req(0,4,1));
  assert.equal(last[13],1);
  assert.deepEqual(last.slice(20),[31,4,76,97,115,116,247]);
  assert.equal((await next(req(1,5)))[12],3); // refresh refused, cached list survives.
  assert.equal(reads,1);
});

test("invalidates queued refresh on transport change and discards a former port's reply", async()=>{
  const input=port(),output=port(),sent=[];
  let resume,resumeStatus,drive=false,recheck;
  const b=rhythmPacksBridge({send:x=>sent.push(x),readActive:async()=>drive?new Promise(r=>{resumeStatus=r;}):null,
    readCatalogue:async(_ports,allowed)=>{recheck=allowed;return new Promise(r=>{resume=r;});}});
  b.attach(input,output);b.observe(input,[252]);b.packet(req(1));
  b.observe(input,[251]);assert.equal(recheck(),false);
  resume([{id:4,name:"Do not publish"}]);await new Promise(r=>setImmediate(r));
  assert.equal(sent.at(-1)[12],4);assert.equal(sent.at(-1)[14],0);
  drive=true;b.packet(req(0,2));await new Promise(r=>setImmediate(r));
  b.attach(port(),port());resumeStatus(4);await new Promise(r=>setImmediate(r));
  assert.equal(sent.length,1);
});

test("Rhythm file lock rechecks the stopped interval before sending anything",async()=>{
  const previous=globalThis.navigator;
  let permit=true, sent=0;
  const input={...port(),open:async()=>{}},output={...port(),open:async()=>{},send:()=>sent++};
  Object.defineProperty(globalThis,"navigator",{configurable:true,value:{locks:{request:async(_key,job)=>{permit=false;return job();}}}});
  try{
    await assert.rejects(rhythmDirectory(null,undefined,{pair:{input,output},permit:()=>permit}),/Stop/);
    assert.equal(sent,0);
  }finally{Object.defineProperty(globalThis,"navigator",{configurable:true,value:previous});}
});

test("simulated MIDI ports: stopped refresh replaces a renamed slot on page two without writes",{timeout:5000},async()=>{
  const previous=globalThis.navigator;
  Object.defineProperty(globalThis,"navigator",{configurable:true,value:{locks:{request:async(_key,job)=>job()}}});
  const midiPrefix=[240,0,32,41,1,99,3], crWire=[];
  const packs=new Map([[1,"Buddy Formant"],[3,"Buddy Rings"],[4,"Drums"],[5,"Keys"],[30,"Live A"]]);
  const input=Object.assign(new EventTarget(),{state:"connected",open:async()=>{}});
  const emit=data=>{const e=new Event("midimessage");e.data=Uint8Array.from(data);input.dispatchEvent(e);};
  const output={state:"connected",open:async()=>{},send:d=>{
    crWire.push(d);
    if(d[6]===73)emit([...settings,...Array(18).fill(0),3,247]);
    else if(d[7]===64)emit([...midiPrefix,4,247]);
    else if(d[7]===11){
      emit([...midiPrefix,11,2,packs.size,247]);
      for(const [slot,name] of packs)emit([...midiPrefix,12,2,slot,...Buffer.from(name),247]);
    }
  }};
  try{
    let onReply;
    const b=rhythmPacksBridge({send:x=>onReply(x),readCatalogue:(pair,permit)=>rhythmDirectory(null,undefined,{pair,permit})});
    async function query(op,tag,page){
      const reply=new Promise(resolve=>{onReply=resolve;});
      assert.equal(b.packet(req(op,tag,page)),true);
      const frame=await reply;
      assert.deepEqual(frame.slice(0,12),[...header,2,1,tag,0,0,0,page]);
      return frame;
    }
    const lastRow=name=>[30,name.length,...Buffer.from(name),247];
    b.attach(input,output); assert.equal(crWire.length,0);
    b.observe(input,[252]);
    const first=await query(1,6,0);
    assert.deepEqual(first.slice(12,20),[1,3,5,58,0,0,0,4]);
    assert.deepEqual(first.slice(20),[1,13,...Buffer.from("Buddy Formant"),3,11,...Buffer.from("Buddy Rings"),
      4,5,...Buffer.from("Drums"),5,4,...Buffer.from("Keys"),247]);
    assert.deepEqual((await query(0,7,1)).slice(20),lastRow("Live A"));
    packs.set(30,"Evening set");
    b.observe(input,[250]);
    const playing=await query(1,8,1);
    assert.equal(playing[12],3);
    assert.deepEqual(playing.slice(20),lastRow("Live A"));
    b.observe(input,[252]);
    const refreshed=await query(1,9,1);
    assert.deepEqual(refreshed.slice(12,20),first.slice(12,20));
    assert.deepEqual(refreshed.slice(20),lastRow("Evening set"));
    const scan=[[64],[11,2],[65],[73]];
    assert.deepEqual(crWire.map(d=>d[6]===73?[73]:d.slice(7,-1)),[...scan,[73],[73],...scan]);
  }finally{Object.defineProperty(globalThis,"navigator",{configurable:true,value:previous});}
});
