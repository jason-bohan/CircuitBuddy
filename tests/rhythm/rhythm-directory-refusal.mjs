import assert from "node:assert/strict";
import {mock} from "node:test";
import {rhythmDirectory} from "../../web/rhythm-sample.js";

Object.defineProperty(globalThis,"navigator",{configurable:true,value:{locks:{
  request:(name,callback)=>{assert.equal(name,"circuitbuddy-rhythm-files");return callback();}
}}});
const prefix=[240,0,32,41,1,99,3],msg=(...b)=>Uint8Array.from([...prefix,...b,247]);
const actual=Uint8Array.from(Buffer.from("f000202901630305000000000000000000000003f7","hex"));
const wire=async(mode,permit=()=>true)=>{
  const input=new EventTarget();input.state="connected";input.open=async()=>{};
  const seen=[];
  const emit=data=>{const e=new Event("midimessage");Object.defineProperty(e,"data",{value:data});input.dispatchEvent(e);};
  const output={state:"connected",open:async()=>{},send(bytes){
    assert.deepEqual(bytes.slice(0,7),prefix); const code=bytes[7];seen.push(code);
    if(code===64){
      if(mode==="refused"){
        emit(actual);
        emit(msg(4,...Array(11).fill(0))); // A delayed ACK cannot reopen a refused attempt.
      }
      if(mode==="malformed")emit(actual.slice(0,-1));
      if(mode==="success")emit(msg(4,...Array(11).fill(0)));
    }else if(code===11){
      assert.deepEqual(bytes.slice(7,-1),[11,2]);
      emit(msg(11,2,1));emit(msg(12,2,1,84,101,115,116));
    }
  }};
  const done=rhythmDirectory({},undefined,{pair:{input,output},permit})
    .then(rows=>({rows}),error=>({error}));
  for(let i=0;i<8;i++)await Promise.resolve();
  return {seen,done};
};

mock.timers.enable({apis:["setTimeout"]});
try{
  const denied=await wire("refused");
  assert.deepEqual(denied.seen,[64],"A definitive stock Begin refusal is not an acquired session");
  // Race against an immediately queued sentinel, not a wall clock or fake timer.
  const refusal=await Promise.race([denied.done,Promise.resolve(null)]);
  assert.equal(refusal?.error?.code,"RHYTHM_DIRECTORY_BEGIN_REFUSED");
  assert.equal(refusal.error.reasonCode,3);
  assert.match(refusal.error.message,/refused.*03/i);

  for(const mode of ["silent","malformed"]){
    const attempt=await wire(mode);
    assert.deepEqual(attempt.seen,[64]);
    mock.timers.tick(3500);
    assert.match((await attempt.done).error.message,/Incomplete Rhythm directory/);
    assert.deepEqual(attempt.seen,[64,65],"Unknown session state keeps best-effort cleanup");
  }
  const healthy=await wire("success");
  assert.deepEqual(await healthy.done,{rows:[{id:1,name:"Test"}]});
  assert.deepEqual(healthy.seen,[64,11,65],"An accepted session still lists and closes");
  const blocked=await wire("success",()=>false);
  assert.match((await blocked.done).error.message,/Stop the Rhythm/);
  assert.deepEqual(blocked.seen,[],"No Stop authorization, no Begin command");
}finally{mock.timers.reset();}
console.log("Rhythm catalogue refusal, silence, cleanup and Stop gate passed.");
