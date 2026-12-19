// Rhythm knob 5 (Distortion, AF 84) through the real bridge and compiled kit mixer:
// with the Mixer open it trims strip 5 byte-for-byte; with the Mixer closed and the
// 16-sound kit focused it edits kit drive (base sound, or a lock on the held hit /
// held Rhythm kit pad) and emits FM-1 Kit readout parameter 2 (DRIVE).
// Turning Knob 5 (drive) and Knob 7 (cutoff) on one held step produces a distinct,
// audible result on that step while the adjacent hit stays sample-identical.
// docs/PARAMETER_LOCKS.md
import assert from "node:assert/strict";
import {mock} from "node:test";
import {readFile} from "node:fs/promises";
import * as files from "../../web/rhythm-sample.js";
import {newKit} from "../../web/drum-kit.js";
import {SimulatedRhythm, names, demoSample} from "../../web/drum-simulator.js";

const cb=[240,125,67,66];
const project=new Uint8Array(0x29484);
project.set([82,85,83,69]);
mock.module("../../web/rhythm-sample.js",{exports:{...files,rhythmDirectory:async()=>[],fetchRhythmProject:async()=>project}});
const {connectBridge}=await import("../../web/fm1-bridge.js");

const module=await WebAssembly.compile(await readFile(new URL("../../web/drum-engine.wasm",import.meta.url)));
const samples=names.map((_,i)=>demoSample(i,8000));
const FRAMES_PER_TICK=320,STEP=6*FRAMES_PER_TICK,BAR=16*STEP;

const port=name=>Object.assign(new EventTarget(),{name,state:"connected",open:async()=>{}});
const fi=port("CircuitBuddy FM-1"),ri=port("Circuit Rhythm"),toFM=[];
const rhythm=new SimulatedRhythm(module,samples);
const emit=(p,data)=>p.dispatchEvent(new MessageEvent("midimessage",{data:Uint8Array.from(data)}));
const fo={...port(fi.name),send:d=>toFM.push([...d])};
const settings=new Uint8Array(27);
settings.set([240,0,32,41,1,99,9,0,1,2,3,4,5,6,7]);settings[25]=0;settings[26]=247;
const ro={...port(ri.name),send:d=>{
  if(d[4]===88)assert(rhythm.receive(d),"mixer accepts kit hit");
  else if(d[6]===73)emit(ri,settings);
}};
const access=Object.assign(new EventTarget(),{inputs:[fi,ri],outputs:[fo,ro]});
navigator.requestMIDIAccess=async()=>access;
const drafts=new Map();
globalThis.localStorage={getItem:k=>drafts.get(k)??null,setItem:(k,v)=>drafts.set(k,v),removeItem:k=>drafts.delete(k)};

function renderBar(rack){
  rhythm.core.kit_clear();
  const audio=new Float32Array(BAR);
  rack.receiveCR([250]);
  for(let tick=0;tick<96;tick++){
    rack.receiveCR([248]);
    rhythm.render(audio.subarray(tick*FRAMES_PER_TICK,(tick+1)*FRAMES_PER_TICK));
  }
  rack.receiveCR([252]);
  rhythm.core.kit_clear();
  return audio;
}
const stepWindow=(audio,step)=>Array.from(audio.subarray(step*STEP,(step+1)*STEP));
const rms=samples=>{
  let sum=0;
  for(const s of samples)sum+=s*s;
  return Math.sqrt(sum/samples.length);
};

let kit;
const disconnect=await connectBridge(()=>{},undefined,undefined,k=>{kit=k;});
try{
  await new Promise(r=>setImmediate(r));
  await kit.follow(0,0);
  emit(ri,[...cb,89,2,247]);                                             // announce v2 poly kit renderer
  const rack=kit.rack;
  rack.setKit(newKit([...Array(16).keys()]));
  rack.toggleKitStep(0,0);rack.toggleKitStep(8,0);rack.toggleKitStep(4,1); // kicks on 1 & 9, snare on 5
  emit(ri,[175,119,1]);                                                // focus the 16-sound kit
  const notes=()=>rack.snapshot()[0].phrase.notes;
  const readout=()=>toFM.filter(m=>m[4]===108 && m[5]===2).at(-1);

  const baselineAudio=renderBar(rack);
  assert.deepEqual(stepWindow(baselineAudio,0),stepWindow(baselineAudio,8),"baseline kicks are identical");

  // 1. Mixer open: knob 5 trims strip 5, byte for byte; kit drive stays untouched.
  emit(fi,[...cb,107,4,1,247]);
  let before=toFM.length;
  emit(ri,[175,84,67]);
  assert.deepEqual(toFM.slice(before),[[...cb,107,3,4,67,247]]);
  assert.equal(rack.kitState().drive,undefined,"Mixer trim never reaches kit drive");
  emit(fi,[...cb,107,4,0,247]);

  // 2. Mixer closed, nothing held: knob 5 edits selected sound's base drive and emits DRIVE readout (param 2).
  before=toFM.length;
  emit(ri,[175,84,64+48]);
  assert.equal(rack.kitState().drive[0],48);
  assert.equal(notes()[0].drive,undefined);
  const baseReadout=readout();
  assert.deepEqual(baseReadout.slice(0,8),[...cb,108,2,2,48],"Kit readout: parameter 2 = DRIVE, value 48");
  assert(toFM.indexOf(baseReadout)>=before);

  const baseDriveAudio=renderBar(rack);
  const baseKick0=stepWindow(baseDriveAudio,0),baseKick8=stepWindow(baseDriveAudio,8);
  assert.notDeepEqual(baseKick0,stepWindow(baselineAudio,0),"base drive changes kick waveform");
  assert.notEqual(rms(baseKick0),rms(stepWindow(baselineAudio,0)),"base drive changes kick RMS");
  assert.deepEqual(baseKick0,baseKick8,"both kicks get the same base drive");
  assert.deepEqual(stepWindow(baseDriveAudio,4),stepWindow(baselineAudio,4),"snare stays untouched");

  // 3. Held kit step (via Rhythm kit pad AF 114): two knobs (Knob 5 drive + Knob 7 cutoff) lock one step only.
  // Advance playhead to step 8 (48 ticks) so AF 114 pad 1 selects step 9's kick.
  rack.receiveCR([250]);
  for(let t=0;t<48;t++)rack.receiveCR([248]);
  emit(ri,[175,114,1]);                                                 // hold Rhythm kit pad 1 (kick)
  emit(ri,[175,84,64+40]);                                              // Knob 5: drive 48 -> 88
  const driveLockReadout=readout();
  assert.deepEqual(driveLockReadout.slice(0,8),[...cb,108,2,2,88]);
  assert.equal(String.fromCharCode(...driveLockReadout.slice(8,-1)),"LOCK step 9");

  emit(ri,[175,86,64-50]);                                              // Knob 7: cutoff 127 -> 77
  const cutoffLockReadout=readout();
  assert.deepEqual(cutoffLockReadout.slice(0,8),[...cb,108,2,1,77]);
  assert.equal(String.fromCharCode(...cutoffLockReadout.slice(8,-1)),"LOCK step 9");

  emit(ri,[175,114,0]);                                                 // release Rhythm kit pad
  rack.receiveCR([252]);

  assert.equal(notes()[8].drive,88);
  assert.equal(notes()[8].cutoff,77);
  assert.equal(notes()[0].drive,undefined,"adjacent kick has no drive lock");
  assert.equal(notes()[0].cutoff,undefined,"adjacent kick has no cutoff lock");
  assert.equal(rack.kitState().drive[0],48,"base drive stays at 48");
  assert.equal(rack.kitState().cutoff,undefined,"base cutoff stays untouched");

  const twoLockAudio=renderBar(rack);
  assert.deepEqual(stepWindow(twoLockAudio,0),baseKick0,"adjacent kick stays sample-identical");
  assert.deepEqual(stepWindow(twoLockAudio,4),stepWindow(baselineAudio,4),"snare stays sample-identical");
  assert.notDeepEqual(stepWindow(twoLockAudio,8),baseKick8,"two-locked step differs from base-drive audio");
  assert.notDeepEqual(stepWindow(twoLockAudio,8),stepWindow(baselineAudio,8),"two-locked step differs from baseline");
  assert.notEqual(rms(stepWindow(twoLockAudio,8)),rms(baseKick8),"two-locked step has distinct RMS");

  console.log("Rhythm knob 5: Mixer trim unchanged, kit drive base edit, DRIVE readout, and two-knob lock audio passed.");
}finally{disconnect?.();}
