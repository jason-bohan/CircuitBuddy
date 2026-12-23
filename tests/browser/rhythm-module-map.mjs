import assert from "node:assert/strict";
import {chooseRhythmPair, readModuleMap} from "../../web/rhythm-modules.js";

const VER=[240,0,32,41,0,112], PICK=[240,0,32,41,0,96,6];
const version=build=>[...VER,...Array(7).fill(0),build>>14,(build>>7)&127,build&127,64,2,247];
const status=(count,phase=2,mode=4,result=1)=>[...PICK,phase,mode,0,count,0,result,0,247];
const filename=(index,name)=>[...PICK,3,index,...Array.from(name.padEnd(12,"\0"),c=>c.charCodeAt(0)),247];
const ports=(answers, opts={})=>{
  const input=new EventTarget(), sent=[];
  Object.assign(input,{name:"Circuit Rhythm",state:"connected",open:async()=>{}});
  const output={name:"Circuit Rhythm",state:"connected",open:async()=>{},send(data){
    sent.push([...data]);
    const answer=answers.shift();
    if(answer) queueMicrotask(()=>{const e=new Event("midimessage");e.data=Uint8Array.from(answer);input.dispatchEvent(e);});
  },...opts};
  const access={inputs:new Map([["i",input]]),outputs:new Map([["o",output]])};
  return {input,output,access,sent};
};
const poll=[...PICK,127,247], query=i=>[...PICK,3,i,247];
const names=["02RAIN.MOD","08ALT.MOD","08BLUNT.MOD","32LAST.MOD","STARS.MOD"];
const batch=names.map((name,i)=>filename(i,name));
const good=[version(7474),status(5),...batch,status(5),...batch,status(5)];
{
  const f=ports([...good]); const r=await readModuleMap(f.access);
  assert.equal(r.state,"ready");
  assert.deepEqual(r.pads.slice(0,8),["08BLUNT.MOD","02RAIN.MOD","STARS.MOD",null,null,null,null,"08ALT.MOD"]);
  assert.equal(r.pads[31],"32LAST.MOD");
  assert.deepEqual(f.sent,[[...VER,247],poll,...names.map((_,i)=>query(i)),poll,...names.map((_,i)=>query(i)),poll]);
}
{
  const alias=filename(0,"08BASS~1.MOD");
  const f=ports([version(7474),status(1),alias,status(1),alias,status(1)]);
  assert.equal((await readModuleMap(f.access)).pads[7],"08BASS~1.MOD");
}
for(const [answers,state,expect] of [
  ...["08/A.MOD","08.A.MOD","08*.MOD"].map(name=>
    [[version(7474),status(1),filename(0,name)],"read-error",3]),
  [[version(7358)],"unsupported",1],
  [[version(7474),status(0,0,3,0)],"open-picker",2],
  [[version(7474),status(0,2,4,2)],"no-card",2],
  [[version(7474),status(0,2,4,3)],"no-folder",2],
  [[version(7474),status(0)],"empty",2],
  [[version(7474),status(33)],"read-error",2],
  [[version(7474),status(1),filename(0,"08BLUNT.MOD"),status(0,0,3,0)],"open-picker",4],
  [[version(7474),status(1),filename(0,"08BLUNT.MOD"),status(1),filename(0,"09PAINT.MOD")],"changed",5],
  [[version(7474),status(1),filename(0,"BAD.TXT")],"read-error",3],
  [[version(7474),status(2),filename(0,"08BLUNT.MOD"),filename(1,"02RAIN.MOD")],"read-error",4],
  [[version(7474),status(1),filename(0,"08BLUNT.MOD"),status(2)],"changed",4],
]){
  const f=ports([...answers]); const r=await readModuleMap(f.access,{timeout:30});
  assert.equal(r.state,state); assert.ok(!r.pads?.some(Boolean)); assert.equal(f.sent.length,expect);
}
{
  const f=ports([]); f.access.inputs.set("duplicate",{name:"Circuit Rhythm",state:"connected"});
  assert.equal(chooseRhythmPair(f.access).state,"ambiguous");
  assert.equal((await readModuleMap(f.access)).state,"ambiguous"); assert.equal(f.sent.length,0);
}
{
  const f=ports([], {name:"CircuitBuddy FM-1"});
  assert.equal((await readModuleMap(f.access)).state,"disconnected"); assert.equal(f.sent.length,0);
}
{
  const f=ports([], {name:"Circuit Rhythm 2"});
  assert.equal((await readModuleMap(f.access)).state,"ambiguous"); assert.equal(f.sent.length,0);
}
{
  const f=ports([...good]); const a=new AbortController();
  f.output.send=()=>a.abort();
  assert.equal((await readModuleMap(f.access,{signal:a.signal,timeout:30})).state,"disconnected");
}
{
  const f=ports([version(7474)]); const r=await readModuleMap(f.access,{timeout:10});
  assert.equal(r.state,"read-error"); assert.equal(f.sent.length,2);
}
{
  const f=ports([], {open:()=>new Promise(()=>{})});
  const r=await Promise.race([readModuleMap(f.access,{timeout:10}),new Promise(resolve=>setTimeout(()=>resolve({state:"stuck"}),100))]);
  assert.equal(r.state,"read-error");
  assert.equal(f.sent.length,0);
}
{
  const f=ports([...good],{send(data){
    f.sent.push([...data]);
    f.input.state="disconnected";
    queueMicrotask(()=>{const e=new Event("midimessage");e.data=Uint8Array.from(version(7474));f.input.dispatchEvent(e);});
  }});
  assert.equal((await readModuleMap(f.access,{timeout:30})).state,"disconnected");
  assert.equal(f.sent.length,1);
}
console.log("Module Map: read-only 7474 requests, sparse/duplicate layout, stale/malformed names, disconnect and timeout.");
