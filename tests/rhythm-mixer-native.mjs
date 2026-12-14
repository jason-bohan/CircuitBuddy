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
const files=await import("../web/rhythm-sample.js");
const project=Uint8Array.from({length:0x29484},(_,i)=>[82,85,83,69][i]??0);
mock.module("../web/rhythm-sample.js",{exports:{
  ...files,rhythmDirectory:async()=>[],fetchRhythmProject:async()=>project
}});
const {connectBridge}=await import("../web/fm1-bridge.js");
const cb=[240,125,67,66];
const port=name=>Object.assign(new EventTarget(),{name,state:"connected",open:async()=>{}});
const fm=port("CircuitBuddy FM-1"),rhythm=port("Circuit Rhythm"),toFM=[],toRhythm=[];
const fo=Object.assign(port(fm.name),{send:d=>toFM.push([...d])});
const emit=(p,data)=>p.dispatchEvent(new MessageEvent("midimessage",{data:Uint8Array.from(data)}));
const settings=new Uint8Array(27);
settings.set([240,0,32,41,1,99,9,0,1,2,3,4,5,6,7]);settings[25]=1;settings[26]=247;
const ro=Object.assign(port(rhythm.name),{send:d=>{toRhythm.push([...d]);if(d[6]===73)emit(rhythm,settings);}});
navigator.requestMIDIAccess=async()=>Object.assign(new EventTarget(),{inputs:[fm,rhythm],outputs:[fo,ro]});
const drafts=new Map();
globalThis.localStorage={getItem:k=>drafts.get(k)??null,setItem:(k,v)=>drafts.set(k,v),removeItem:k=>drafts.delete(k)};
let kit;
const disconnect=await connectBridge(()=>{},undefined,undefined,k=>kit=k);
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
}finally{disconnect();}
console.log("Physical Buddy Mixer bridge: pan is open-view, address-checked WTS-only; release keeps plain level.");
