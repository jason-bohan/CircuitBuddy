// Rhythm knob 7 (LP Filter, AF 86) through the real bridge: with the Buddy Mixer open it
// trims strip 7 exactly as before; with the Mixer closed and the 16-sound kit focused it
// edits the kit cutoff like Start edits Start (base sound, or a lock on the held hit) and
// the FM-1 Kit page reads CUTOFF (SysEx 108 kind 2, parameter 1). docs/PARAMETER_LOCKS.md
import assert from "node:assert/strict";
import {mock} from "node:test";
import * as files from "../../web/rhythm-sample.js";
import {newKit} from "../../web/drum-kit.js";

const cb=[240,125,67,66];
const project=new Uint8Array(0x29484);
project.set([82,85,83,69]);
mock.module("../../web/rhythm-sample.js",{exports:{...files,rhythmDirectory:async()=>[],fetchRhythmProject:async()=>project}});
const {connectBridge}=await import("../../web/fm1-bridge.js");
const port=name=>Object.assign(new EventTarget(),{name,state:"connected",open:async()=>{}});
const fi=port("CircuitBuddy FM-1"),ri=port("Circuit Rhythm"),toFM=[];
const emit=(p,data)=>p.dispatchEvent(new MessageEvent("midimessage",{data:Uint8Array.from(data)}));
const fo={...port(fi.name),send:d=>toFM.push([...d])};
const settings=new Uint8Array(27);
settings.set([240,0,32,41,1,99,9,0,1,2,3,4,5,6,7]);settings[25]=1;settings[26]=247;
const ro={...port(ri.name),send:d=>{if(d[6]===73)emit(ri,settings);}};
const access=Object.assign(new EventTarget(),{inputs:[fi,ri],outputs:[fo,ro]});
navigator.requestMIDIAccess=async()=>access;
const drafts=new Map();
globalThis.localStorage={getItem:k=>drafts.get(k)??null,setItem:(k,v)=>drafts.set(k,v),removeItem:k=>drafts.delete(k)};
let kit;
const disconnect=await connectBridge(()=>{},undefined,undefined,k=>{kit=k;});
try{
  await new Promise(r=>setImmediate(r));
  await kit.follow(1,0);
  const rack=kit.rack;
  rack.setKit(newKit([...Array(16).keys()]));
  rack.toggleKitStep(0,0);rack.toggleKitStep(8,0);              // kick on steps 1 and 9
  emit(ri,[175,119,1]);                                         // the Rhythm focuses the drum kit
  const notes=()=>rack.snapshot()[0].phrase.notes;
  const readout=()=>toFM.filter(m=>m[4]===108 && m[5]===2).at(-1);

  // 1. Mixer open: knob 7 trims strip 7, byte for byte; the kit is untouched.
  emit(fi,[...cb,107,4,1,247]);
  let before=toFM.length;
  emit(ri,[175,86,67]);
  assert.deepEqual(toFM.slice(before),[[...cb,107,3,6,67,247]]);
  assert.equal(rack.kitState().cutoff,undefined,"Mixer trim never reaches the kit cutoff");
  emit(fi,[...cb,107,4,0,247]);

  // 2. Mixer closed, nothing held: the selected sound's base cutoff, CUTOFF on the FM-1.
  before=toFM.length;
  emit(ri,[175,86,64-20]);
  assert.equal(rack.kitState().cutoff[0],107);
  assert.equal(notes()[0].cutoff,undefined);
  const base=readout();
  assert.deepEqual(base.slice(0,8),[...cb,108,2,1,107],"Kit readout: parameter 1 = CUTOFF, value 107");
  assert(toFM.indexOf(base)>=before);

  // 3. A held kit hit takes a cutoff lock; the other kick and the base stay.
  assert(rack.holdKitHit(8,0));
  emit(ri,[175,86,64-30]);
  assert.equal(notes()[8].cutoff,77);
  assert.equal(notes()[0].cutoff,undefined,"the other kick is untouched");
  assert.equal(rack.kitState().cutoff[0],107,"the sound's base cutoff is untouched");
  const lock=readout();
  assert.deepEqual(lock.slice(0,8),[...cb,108,2,1,77]);
  assert.equal(String.fromCharCode(...lock.slice(8,-1)),"LOCK step 9");
  rack.releaseKitHit();

  // 4. Other knobs keep their behaviour with the Mixer closed: consumed, nothing sent.
  before=toFM.length;
  for(const control of [80,82,83,85,87])emit(ri,[175,control,70]);
  assert.equal(toFM.length,before);
  assert.equal(rack.kitState().cutoff[0],107);
  console.log("Rhythm knob 7: Mixer trim unchanged, kit cutoff base edit, held-hit lock and CUTOFF readout passed.");
}finally{disconnect?.();}
