// Byte-level replay of the compiled Rhythm module's mixer gesture through the
// real bridge; the native FM-1 PCM suite separately renders the forwarded bytes.
import assert from "node:assert/strict";
import {mock} from "node:test";
import {spawnSync} from "node:child_process";
import {fileURLToPath} from "node:url";
if(typeof mock.module!=="function"){
  const r=spawnSync(process.execPath,["--experimental-test-module-mocks","--no-warnings",fileURLToPath(import.meta.url)],{stdio:"inherit"});
  process.exit(r.status??1);
}
const files=await import("../../web/rhythm-sample.js");
const project=Uint8Array.from({length:0x29484},(_,i)=>[82,85,83,69][i]??0);
let readProject=async()=>project;
mock.module("../../web/rhythm-sample.js",{exports:{
  ...files,rhythmDirectory:async()=>[],fetchRhythmProject:(...args)=>readProject(...args)
}});
const {connectBridge}=await import("../../web/fm1-bridge.js");
const cb=[240,125,67,66];
const port=name=>Object.assign(new EventTarget(),{name,state:"connected",open:async()=>{}});
const fm=port("CircuitBuddy FM-1"),rhythm=port("Circuit Rhythm"),toFM=[],toRhythm=[];
const fo=Object.assign(port(fm.name),{send:d=>toFM.push([...d])});
const emit=(p,data)=>p.dispatchEvent(new MessageEvent("midimessage",{data:Uint8Array.from(data)}));
const settings=new Uint8Array(27);
settings.set([240,0,32,41,1,99,9,0,1,2,3,4,5,6,7]);settings[25]=1;settings[26]=247;
const ro=Object.assign(port(rhythm.name),{send:d=>{toRhythm.push([...d]);if(d[6]===73)emit(rhythm,settings);}});
const access=Object.assign(new EventTarget(),{inputs:[fm,rhythm],outputs:[fo,ro]});
navigator.requestMIDIAccess=async()=>access;
const drafts=new Map();
globalThis.localStorage={getItem:k=>drafts.get(k)??null,setItem:(k,v)=>drafts.set(k,v),removeItem:k=>drafts.delete(k)};
let kit;
const reports=[];
const disconnect=await connectBridge(status=>reports.push(status),undefined,undefined,k=>kit=k);
const cr=(...data)=>emit(rhythm,data),fx=(...data)=>emit(fm,data);
const assign=(i,type)=>{cr(175,119,8+i);fx(...cb,66,i,type,247);};
const packet=(mode,i,v)=>[...cb,107,mode,i,v,247];
try{
  await kit.follow(1,0);
  assign(2,2);assign(3,2);assign(4,4);
  toFM.length=0;toRhythm.length=0;
  cr(175,50,61); // closed, no synth edit and no implicit toggle
  assert.deepEqual(toFM,[]);
  cr(175,95,1);assert.deepEqual(toFM,[[...cb,107,1,247]]);
  fx(...cb,107,4,1,247);toFM.length=0;
  cr(175,50,61);cr(175,51,69); // exact bytes from compiled module
  assert.deepEqual(toFM,[packet(8,2,61),packet(8,3,69)]);
  cr(175,48,61);cr(175,49,61);cr(175,52,61);cr(175,53,61);cr(175,50,0);cr(175,50,128);
  assert.deepEqual(toFM,[packet(8,2,61),packet(8,3,69)]);
  cr(175,82,61); // release: same macro is already ordinary level again
  assert.deepEqual(toFM.at(-1),packet(3,2,61));
  fx(...cb,107,4,0,247);cr(175,50,61);
  assert.equal(toFM.length,3);
  assert.deepEqual(toRhythm,[],"no Rhythm CC29, stock pan, notes or effects");
  const trimReset=()=>toFM.filter(d=>d[4]===107 && d[5]===10);
  const trimPacket=packet(10,1,0);
  const projectOpen=(...d)=>[...cb,80,...d,247];
  function clear(){toFM.length=toRhythm.length=0;}

  // An FM-1 reselect or another plain Follow is not evidence of a reload.
  clear();cr(175,119,9);await kit.follow(1,0);
  assert.deepEqual(trimReset(),[]);
  clear();cr(207,0);
  assert.match(reports.at(-1),/^Rhythm project change detected\. Once it switches, follow/);
  assert.equal(kit.binding(),null,"An observed program change does not prove the project is active");
  assert.deepEqual(trimReset(),[],"An observed load alone never resets");
  await kit.follow(1,0);
  assert.deepEqual(trimReset(),[trimPacket]);
  assert.deepEqual(toFM.filter(d=>d[4]===80),[projectOpen(1,0,0)],"No rack reset");
  fx(...cb,107,9,...Array(8).fill(100),77,247);
  assert.ok(!toRhythm.some(d=>d.length===3 && d[1]===29),"No native Rhythm trim write");
  clear();await kit.follow(1,0);
  assert.deepEqual(trimReset(),[],"Reload observation is one-shot");

  for(const program of [64,127]){
    clear();cr(207,program);
    assert.match(reports.at(-1),/^Rhythm project change queued\. Once it switches, follow/);
    assert.equal(kit.binding(),null,"A request cannot verify the active project");
    assert.deepEqual(toRhythm,[],"No automatic card read or Rhythm write");
    await kit.follow(1,0);
    assert.deepEqual(trimReset(),[],"A queued load doesn't qualify");
  }
  clear();cr(207,0);cr(207,64);await kit.follow(1,0);
  assert.deepEqual(trimReset(),[],"A newer queued load invalidates");
  clear();cr(207,0);cr(207,2);await kit.follow(1,0);
  assert.deepEqual(trimReset(),[],"A newer slot invalidates");
  clear();cr(207,0);await kit.follow(1,2);
  assert.deepEqual(trimReset(),[]);
  assert.deepEqual(toFM.filter(d=>d[4]===80),[projectOpen(1,2,0)],"Different-project handling unchanged");

  await kit.follow(1,0);
  clear();cr(207,0);settings[25]=2;
  await kit.follow(2,0); // Same project index but another pack.
  assert.deepEqual(trimReset(),[]);
  settings[25]=1;await kit.follow(1,0);
  clear();cr(207,0);settings[25]=2;cr(...settings);settings[25]=1;
  await kit.follow(1,0);
  assert.deepEqual(trimReset(),[],"An observed different pack invalidates even if the user returns");

  clear();cr(207,0);
  readProject=async()=>{settings[25]=2;return project;};
  await assert.rejects(kit.follow(1,0),/pack changed/i);
  assert.deepEqual(trimReset(),[],"A silent pack switch during card reads cannot consume the reset");
  readProject=async()=>project;settings[25]=1;
  await kit.follow(1,0);
  assert.deepEqual(trimReset(),[],"A mismatched attempt cannot be reused");

  clear();cr(207,0);
  drafts.set("circuitbuddy.rhythm.followProject",JSON.stringify({pack:1,project:0}));
  await kit.restore();
  assert.deepEqual(trimReset(),[],"Auto-restore is not an explicit Follow");

  clear();cr(207,0);
  readProject=async()=>{cr(207,64);return project;};
  await kit.follow(1,0);
  assert.equal(kit.binding(),null);
  assert.deepEqual(trimReset(),[],"New project event during asynchronous Follow cancels reset");
  readProject=async()=>project;
  await kit.follow(1,0);
  clear();cr(207,0);
  assert.equal(kit.binding(),null); // Establish a valid reload observation on the old port.
  rhythm.state="disconnected";access.dispatchEvent(new Event("statechange"));
  rhythm.state="connected";access.dispatchEvent(new Event("statechange"));
  await new Promise(resolve=>setImmediate(resolve));
  await kit.follow(1,0);
  assert.deepEqual(trimReset(),[],"Reconnect invalidates a pending observation");

}finally{disconnect();}
console.log("Buddy Mixer bridge: slot pan routes correctly; only a confirmed same-project reload and explicit Follow reset trims.");
