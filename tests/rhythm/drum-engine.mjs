import assert from "node:assert/strict";
import {mock} from "node:test";
import {readFile} from "node:fs/promises";
import * as files from "../../web/rhythm-sample.js";
import {newKit,placePads,hitPacket} from "../../web/drum-kit.js";
import {SimulatedRhythm,names,demoSample} from "../../web/drum-simulator.js";
import {blankPhrase} from "../../web/jacquard-take.js";
import {engineSlots} from "../../web/engine-slots.js";

const rows=Array.from({length:16},(_,id)=>({id,name:"Sample "+id}));
const project=new Uint8Array(0x29484);project.set(Buffer.from("RUSE"));
project.set(Buffer.from("Buddy Backbeat\0old"),16);
let archive, deferredRead;
const miniReads=[];
const wav=new Uint8Array(48),v=new DataView(wav.buffer);
for(const [at,tag] of [[0,"RIFF"],[8,"WAVEfmt "],[36,"data"]])wav.set(Buffer.from(tag),at);
v.setUint32(4,40,true);v.setUint32(16,16,true);v.setUint16(20,1,true);v.setUint16(22,1,true);
v.setUint32(24,48000,true);v.setUint32(28,96000,true);v.setUint16(32,2,true);v.setUint16(34,16,true);
v.setUint32(40,4,true);v.setInt16(44,12000,true);
mock.module("../../web/rhythm-sample.js",{exports:{...files,
  rhythmDirectory:async()=>rows.slice(),fetchRhythmProject:async()=>project,
  saveRhythmTake:async(access,pack,name,wav)=>{archive=wav;const row={id:100,name:name+".wav"};rows.push(row);return row;},
  fetchRhythmSample:async(a,p,id)=>{
    miniReads.push(id);
    if(deferredRead)await deferredRead;
    if(id===100)return archive;
    const bytes=wav.slice();new DataView(bytes.buffer).setInt16(44,(id+1)*1500,true);return bytes;
  }}});
const {connectBridge}=await import("../../web/fm1-bridge.js");
const midi=name=>Object.assign(new EventTarget(),{name,state:"connected",open:async()=>{}});
const crIn=midi("Circuit Rhythm"),fmIn=midi("CircuitBuddy FM-1");
const emit=(input,msg)=>input.dispatchEvent(new MessageEvent("midimessage",{data:Uint8Array.from(msg)}));
const samples=names.map((_,i)=>demoSample(i,8000));
const module=await WebAssembly.compile(await readFile(new URL("../../web/drum-engine.wasm",import.meta.url)));
const rhythm=new SimulatedRhythm(module,samples),fmPackets=[],drumPackets=[];
const fmOut=Object.assign(midi(fmIn.name),{send:m=>fmPackets.push(Array.from(m))});
const settings=[240,0,32,41,1,99,9,0,1,2,3,4,5,6,7,...Array(10).fill(0),0,247];
let expectedPanic=null;
const crOut=Object.assign(midi(crIn.name),{send(m){
  if(m[4]===88){drumPackets.push(m);assert(rhythm.receive(m));}
  else if(m[6]===73)emit(crIn,settings);
  else if(m.join(",")==="240,0,32,41,0,96,16,11,247"){
    // Read-only engine status request; this stock Rhythm fixture does not reply.
  }
  else if(expectedPanic && m.length===3 && (m[0]&240)===176 && m[1]===123 && m[2]===0)expectedPanic.push(m);
  else assert.fail("Unexpected native track write: "+m);
}});
const access=Object.assign(new EventTarget(),{inputs:[fmIn,crIn],outputs:[fmOut,crOut]});
navigator.requestMIDIAccess=async()=>access;
const drafts=new Map();
globalThis.localStorage={getItem:k=>drafts.get(k),setItem:(k,v)=>drafts.set(k,v),removeItem:k=>drafts.delete(k)};
let kit,recorder;
const connect=async()=>{
  const disconnect=await connectBridge(()=>{},undefined,undefined,k=>kit=k,r=>recorder=r);
  await new Promise(r=>setImmediate(r));
  if(!kit.binding())await kit.follow(0,2);
  return disconnect;
};
let disconnect=await connect(),rack=kit.rack;
const phrase=p=>({...blankPhrase(),notes:{0:{pitch:p,velocity:90,gate:80}}});
const original=[null,{type:2,patch:[90,2,60]},...Array.from({length:6},(_,i)=>({
  type:i===0?4:2,patch:i===0?[64,44,1,0]:[30,1,70],phrase:phrase(65+i)}))];
rack.restore(original);
const k=newKit();k.shape=1;k.positions=placePads(1,12);
k.pads=[15,0,7,2,4,1,11,14];
for(let i=0;i<16;i++){k.sounds[i]=i;rack.setKit(k);}
assert.deepEqual(rack.snapshot().slice(1),original.slice(1));
assert.equal(rack.strikeSound(15,127),false); // An unqualified Rhythm must receive no note or stock CC.
emit(crIn,[240,125,67,66,89,1,247]);
for(let i=0;i<16;i++)assert(rack.strikeSound(i,96));
assert.deepEqual(drumPackets.map(p=>p[6]),k.sounds);
assert.equal(rhythm.core.kit_active(),0);
rhythm.render(new Float32Array(1));
assert.equal(rhythm.core.kit_active(),8);
rhythm.core.kit_clear();
emit(crIn,[175,119,1]);emit(crIn,[164,0,127]);emit(crIn,[164,0,0]);
assert.deepEqual(drumPackets.at(-1),hitPacket(0,15,127));
let buf=new Float32Array(128);rhythm.render(buf);
assert.deepEqual(buf,Float32Array.from(samples[15].slice(0,128),n=>n/32768));
emit(crIn,[164,1,127]);emit(crIn,[164,1,0]);rhythm.render(buf);
for(let i=0;i<128;i++)assert.equal(buf[i]*32768,samples[15][128+i]+samples[0][i]);
for(let n=0;n<15;n++)rhythm.render(buf);
assert.deepEqual(buf,Float32Array.from(samples[15].slice(16*128,17*128),n=>n/32768));
assert(fmPackets.some(p=>p[4]===63 && p.slice(7,-1).join()===k.positions.join()));
const projectPacket=fmPackets.findLast(p=>p[4]===94);
assert.equal(String.fromCharCode(...projectPacket.slice(5,-1)),"Buddy Backbeat");
const labels=fmPackets.findLast(p=>p[4]===59);
assert.equal(String.fromCharCode(...labels.slice(7,7+labels[6])),"Sample 15");
// The phone asks for the mapped sound, including pad eight, without auditioning any row.
const askPad=pad=>emit(fmIn,[240,125,67,66,92,1,0,pad,247]);
const turn=()=>new Promise(r=>setImmediate(r));
const firstRead=miniReads.length;
const hitsBefore=drumPackets.length;
for(let pad=0;pad<8;pad++){
  askPad(pad);await turn();
  const packet=fmPackets.findLast(p=>p[4]===93);
  assert.deepEqual(packet.slice(4,8),[93,1,0,pad]);
  assert.equal(packet.length,41);assert.equal(packet[8],Math.round(((k.pads[pad]+1)*1500+32768)*127/65535));
  assert(packet.slice(5,-1).every(v=>v>=0 && v<128));
}
assert.deepEqual(miniReads.slice(firstRead),k.pads);
askPad(0);await turn();assert.equal(miniReads.length,firstRead+8);
assert.equal(drumPackets.length,hitsBefore);
// A delayed old read cannot populate a reassigned pad, even with the same label.
kit.showKit(0,0,[6,0,7,2,4,1,11,14]);
let finish;deferredRead=new Promise(resolve=>finish=resolve);
const replies=fmPackets.filter(p=>p[4]===93).length;
askPad(0);await turn();kit.showKit(0,0,[null,0,7,2,4,1,11,14]);finish();deferredRead=null;await turn();
assert.equal(fmPackets.filter(p=>p[4]===93).length,replies);
askPad(0);await turn();assert.deepEqual(fmPackets.at(-1),[240,125,67,66,93,1,0,0,247]);
kit.showKit(0,0,k.pads.map(i=>k.sounds[i]),k);
emit(fmIn,[240,125,67,66,60,0,247]);await new Promise(r=>setImmediate(r));
assert.deepEqual(fmPackets.findLast(p=>p[4]===52).slice(5,7),[0,15]);
// Editing a mapped sound through the native panel changes the slot reference.
emit(fmIn,[240,125,67,66,56,0,15,13,247]);assert.equal(rack.kitState().sounds[15],13);
rack.setKit(k);
// The step stores a sound number. Moving a pad later leaves this hit intact.
for(let i=0;i<16;i++)rack.toggleKitStep(0,i);
k.pads.reverse();rack.setKit(k);
// The v1 renderer still plays every voice; only v2 receives the extra Drive byte.
rack.selectKitSound(15);rack.editKitSound("drive",24);
assert(rack.holdKitHit(0,15));rack.editKitSound("drive",60);rack.releaseKitHit();
assert(rack.strikeSound(15,96));assert.deepEqual(drumPackets.at(-1),hitPacket(0,15,96));
emit(crIn,[240,125,67,66,89,2,247]);
assert(rack.strikeSound(15,96));assert.deepEqual(drumPackets.at(-1),hitPacket(0,15,96,0,127,24));
const expected=rack.snapshot();
emit(crIn,[250]);emit(crIn,[248]);emit(crIn,[158,60,99]); // native primary WTS MIDI lane
assert.deepEqual(drumPackets.slice(-16).map(p=>p[6]),k.sounds);
assert.deepEqual(drumPackets.at(-1),hitPacket(0,15,96,0,127,84));
assert(fmPackets.some(m=>m.join()==="158,60,99"));
for(let i=0;i<6;i++)assert(fmPackets.some(m=>m.join()===[i===0?152:144+i+2,65+i,90].join()));
const during=fmPackets.length;
rack.finger(0,96);rack.finger(0,0);rack.setKit(rack.kitState());
// The finger onset and all 16 sequenced hits may share a block. Subsequent clocks run with audio.
rhythm.render(buf);
for(let tick=0;tick<96;tick++){emit(crIn,[248]);rhythm.render(buf);}
for(let i=0;i<6;i++){
  const ch=i===0?8:i+2,events=fmPackets.slice(during);
  assert(events.some(m=>m.join()===[128+ch,65+i,0].join()));
  assert(events.some(m=>m.join()===[144+ch,65+i,90].join()));
}
emit(crIn,[142,60,0]);assert(fmPackets.some(m=>m.join()==="142,60,0"));
emit(crIn,[252]);await recorder.archive();assert(archive);
disconnect();drafts.clear();rhythm.core.kit_clear();
disconnect=await connect();rack=kit.rack;await recorder.restore();
assert.deepEqual(rack.snapshot(),expected);
const beforeReconnectHit=drumPackets.length;
assert.equal(rack.strikeSound(15,127),true); // FM-1 receives kit hit, while Rhythm stays unnegotiated
assert.equal(drumPackets.length,beforeReconnectHit,"reconnect must negotiate the Rhythm endpoint again");
assert.deepEqual(rack.snapshot().slice(1),original.slice(1),"kit FX leaves all seven other slots intact");
emit(crIn,[240,125,67,66,89,2,247]);
emit(crIn,[250]);emit(crIn,[248]);
assert.deepEqual(drumPackets.at(-1),hitPacket(0,15,96,0,127,84),"reopened chord's last member uses its lock");
emit(crIn,[252]);
const corrupt=structuredClone(expected);corrupt[0].kit.positions[7]=corrupt[0].kit.positions[0];
assert.throws(()=>rack.restore(corrupt),/kit/i);assert.deepEqual(rack.snapshot(),expected);
emit(crIn,[240,125,67,66,89,1,247]);assert(rack.finger(7,127));
assert.deepEqual(drumPackets.at(-1),hitPacket(0,k.sounds[k.pads[7]],127));
rack.finger(7,0);
// Rhythm pad focus (AF 116) and held mask (AF 114) sync FM-1 active pad and step lock readout without overwriting active kit refs.
emit(crIn,[175,119,1]);emit(crIn,[175,116,4]);
const syncMap=fmPackets.findLast(p=>p[4]===59);
assert.equal(String.fromCharCode(...syncMap.slice(7,7+syncMap[6])),"Sample "+k.sounds[k.pads[0]]);
assert.deepEqual(fmPackets.findLast(p=>p[4]===61).slice(4,-1),[61,3,0,0]);
emit(crIn,[175,114,8]);
assert.equal(rack.editKitSound("start",12),12);
const lockBand=fmPackets.findLast(p=>p[4]===108 && p[5]===2);
assert.equal(lockBand[6],0);assert.equal(lockBand[7],12);
assert.equal(String.fromCharCode(...lockBand.slice(8,-1)),"LOCK step 1");
emit(crIn,[175,114,0]);
disconnect();
// Model the first STOP just after launch and distinguish two deliberate STOPs
// from STOP/START/STOP across separate playback cycles.
expectedPanic=[];
disconnect=await connect();
let clock=100;
const mockedClock=mock.method(performance,"now",()=>clock);
try{
  emit(crIn,[252]);assert.equal(expectedPanic.length,0,"first Stop is never double Stop");
  clock=130;emit(crIn,[250]);
  clock=160;emit(crIn,[252]);assert.equal(expectedPanic.length,0,"Start resets the Stop sequence");
  clock=200;emit(crIn,[252]);assert.deepEqual(expectedPanic,Array.from({length:16},(_,ch)=>[176+ch,123,0]));
}finally{mockedClock.mock.restore();expectedPanic=null;disconnect();}
// A legacy archive stays readable, and explicit conversion preserves its old
// modulo-eight sound addresses and the musician's saved physical layout.
const legacyRefs=[4,3,2,1,0,9,8,7],oldPhrase=phrase(36);
const legacy=engineSlots({kit:{binding:()=>({pack:0,project:4})},fm:{send(){}},report(){},
  storage:{getItem:key=>key==="CircuitBuddy.drumLayout"?JSON.stringify({shape:1,pads:k.positions}):null,setItem(){}}});
legacy.restore([{type:1,samples:legacyRefs,phrase:oldPhrase}]);
const converted=legacy.kitState();
assert.deepEqual(converted.sounds,[...legacyRefs,...Array(8).fill(null)]);
assert.deepEqual(converted.positions,k.positions);assert.equal(legacy.snapshot()[0].kit,undefined);
legacy.setKit(converted);assert.equal(legacy.snapshot()[0].phrase.notes[0].pitch,52);
assert.equal(oldPhrase.notes[0].pitch,36);legacy.stop();
console.log("16 assignments, 3-3-2, PCM cymbal/kick overlap, seven active lanes and a cold project archive reload passed.");
