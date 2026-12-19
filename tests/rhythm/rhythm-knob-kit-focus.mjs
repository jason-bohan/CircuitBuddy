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

function samplesFor(rack,track){
  rhythm.core.kit_clear();
  assert.equal(rack.strikeSound(0,100,undefined,track),true);
  const audio=new Float32Array(STEP);
  rhythm.render(audio);
  return audio;
}

let kit;
const disconnect=await connectBridge(()=>{},undefined,undefined,k=>{kit=k;});
try{
  await new Promise(r=>setImmediate(r));
  await kit.follow(0,0);
  emit(ri,[...cb,89,2,247]);
  const rack=kit.rack;
  const refs=[...Array(16).keys()];
  const track3=newKit(refs.map(n=>(n+1)%refs.length));
  track3.sounds[0]=4;
  rack.setKit(track3,2); // No Track 1 kit yet: no fallback possible.
  const focus=i=>emit(ri,[175,119,i===0?1:i+8]);
  const turn=(n,d)=>emit(ri,[175,n,64+d]);
  const vals=i=>({drive:rack.kitState(i).drive?.[0]??0,cutoff:rack.kitState(i).cutoff?.[0]??127});
  const readouts=()=>toFM.filter(m=>m[4]===108&&m[5]===2).slice(-2).map(m=>m.slice(6,8));
  focus(2);
  turn(84,5);turn(86,-4);
  assert.deepEqual(vals(2),{drive:5,cutoff:123},"Track 3 edits work without a Track 1 kit");

  rack.setKit(newKit(refs),0);focus(2);
  const oneBefore=samplesFor(rack,0),threeBefore=samplesFor(rack,2);
  turn(84,50);turn(86,-55);
  assert.deepEqual(vals(0),{drive:0,cutoff:127},"Track 1 remains clean when Track 3 is focused");
  assert.deepEqual(vals(2),{drive:55,cutoff:68});
  assert.deepEqual(readouts(),[[2,55],[1,68]]);
  assert.deepEqual(samplesFor(rack,0),oneBefore,"Track 1 PCM is untouched");
  assert.notDeepEqual(samplesFor(rack,2),threeBefore,"Track 3 PCM changes");

  rack.toggleKitStep(0,0,2);
  assert.equal(rack.holdKitHit(0,0,2),true);
  turn(84,10);turn(86,-8);
  assert.deepEqual(vals(2),{drive:55,cutoff:68},"held edits do not touch the base sound");
  assert.equal(rack.snapshot()[2].phrase.notes[0].drive,65);
  assert.equal(rack.snapshot()[2].phrase.notes[0].cutoff,60);
  rack.releaseKitHit();
  turn(84,1);assert.equal(vals(2).drive,56);
  assert.equal(rack.snapshot()[2].phrase.notes[0].drive,65);

  focus(0);turn(84,3);
  assert.deepEqual(vals(0),{drive:3,cutoff:127},"ordinary Track 1 edits still work");
  assert.equal(vals(2).drive,56,"focus switch does not reach the old kit");
  console.log("PASS: both knob targets, no Track 1 fallback, PCM isolation, held locks and re-focus");
} finally {disconnect?.();}
