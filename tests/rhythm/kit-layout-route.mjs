// Buddy Grid's Finger Drums pad layout (AF 56..66) through the real bridge: it reaches the
// FM-1 as SysEx 63 and is saved, and never edits the focused kit sound or trims the Mixer.
// Knob turns keep AF 80..87 (rhythm-knob5.mjs). docs/MIDI_MAP.md, issue #571.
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
settings.set([240,0,32,41,1,99,9,0,1,2,3,4,5,6,7]);settings[25]=0;settings[26]=247;
const ro={...port(ri.name),send:d=>{if(d[6]===73)emit(ri,settings);}};
const access=Object.assign(new EventTarget(),{inputs:[fi,ri],outputs:[fo,ro]});
navigator.requestMIDIAccess=async()=>access;
const drafts=new Map();
globalThis.localStorage={getItem:k=>drafts.get(k)??null,setItem:(k,v)=>drafts.set(k,v),removeItem:k=>drafts.delete(k)};

// What grid.c layout_messages() sends: 8 pad positions, shape, edit/sound, save.
const burst=(pads,shape,edit,save)=>[...pads,shape,edit,save].map((v,i)=>[175,56+i,v]);
const sent=from=>toFM.slice(from);
const layoutSysex=from=>sent(from).filter(m=>m.slice(0,5).join()===[...cb,63].join());

let kit;
const disconnect=await connectBridge(()=>{},undefined,undefined,k=>{kit=k;});
try{
  await new Promise(r=>setImmediate(r));
  await kit.follow(0,0);
  emit(ri,[...cb,89,2,247]);
  const rack=kit.rack;
  rack.setKit(newKit([...Array(16).keys()]));
  emit(ri,[175,119,1]);                                               // focus the 16-sound kit

  // 1. Entering the layout editor (edit = sound 1): shown on the FM-1, not saved.
  const pads=[0,1,2,8,9,10,16,17];
  let before=toFM.length;
  for(const m of burst(pads,1,1,0))emit(ri,m);
  assert.deepEqual(layoutSysex(before),[[...cb,63,1,1,...pads,247]],"layout reaches the FM-1");
  assert.equal(drafts.get("CircuitBuddy.drumLayout"),undefined,"edit pass does not save");

  // 2. Leaving the editor (save = 1): the bridge remembers the layout.
  before=toFM.length;
  for(const m of burst(pads,1,0,1))emit(ri,m);
  assert.deepEqual(layoutSysex(before),[[...cb,63,1,0,...pads,247]]);
  assert.deepEqual(JSON.parse(drafts.get("CircuitBuddy.drumLayout")),{pads,shape:1});

  // 3. The layout never edits the focused kit sound.
  assert.equal(rack.kitState().drive,undefined,"kit drive untouched");
  assert.equal(rack.kitState().cutoff,undefined,"kit cutoff untouched");
  assert.equal(toFM.filter(m=>m[4]===108 && m[5]===2).length,0,"no Kit DRIVE/CUTOFF readout");

  // 4. With the Mixer open it trims nothing.
  emit(fi,[...cb,107,4,1,247]);
  before=toFM.length;
  for(const m of burst([20,21,22,23,28,29,30,31],0,0,0))emit(ri,m);
  assert.equal(sent(before).filter(m=>m[4]===107 && m[5]===3).length,0,"no Mixer trim");
  assert.equal(layoutSysex(before).length,1);
  emit(fi,[...cb,107,4,0,247]);

  // 5. Knob 5 still edits Drive on AF 84.
  emit(ri,[175,84,64+20]);
  assert.equal(rack.kitState().drive[0],20);

  console.log("Kit layout route: AF 56..66 reaches the FM-1 and saves; kit sound and Mixer untouched; knob 5 unchanged.");
}finally{disconnect?.();}
