import assert from "node:assert/strict";
import {mock} from "node:test";
import * as files from "../../web/rhythm-sample.js";
import {hitPacket} from "../../web/drum-kit.js";

const header=[240,125,67,66];
function makeWav(samples,rate=44100){
  const buf=new Uint8Array(44+samples.length*2);
  const v=new DataView(buf.buffer);
  for(const [at,tag] of [[0,"RIFF"],[8,"WAVEfmt "],[36,"data"]])buf.set(Buffer.from(tag),at);
  v.setUint32(4,buf.length-8,true);
  v.setUint32(16,16,true);v.setUint16(20,1,true);v.setUint16(22,1,true);
  v.setUint32(24,rate,true);v.setUint32(28,rate*2,true);
  v.setUint16(32,2,true);v.setUint16(34,16,true);
  v.setUint32(40,samples.length*2,true);
  for(let i=0;i<samples.length;i++)v.setInt16(44+i*2,samples[i],true);
  return buf;
}

// 200 samples (> 160 chunk size) with positive, negative, and boundary int16 values.
const kickSamples=Int16Array.from({length:200},(_,i)=>i%2?32767-(i*17):-32768+(i*23));
const snareSamples=Int16Array.from({length:64},(_,i)=>(i-32)*700);
const pack5KickSamples=Int16Array.from({length:48},(_,i)=>10000-i*400);

const waves=new Map([
  ["4:0",makeWav(kickSamples)],
  ["4:1",makeWav(snareSamples)],
  ["5:0",makeWav(pack5KickSamples)],
  ["5:2",makeWav(new Int16Array(16385))],
  ["5:3",new Uint8Array([0])],
  ["5:4",makeWav(Int16Array.from({length:9600},(_,i)=>Math.round(14000*Math.sin(2*Math.PI*i/48))),48000)],
  ["5:5",makeWav(Int16Array.from({length:9600},(_,i)=>Math.round(14000*Math.sin(2*Math.PI*23000*i/48000))),48000)],
  ["5:6",makeWav(new Int16Array(17833).fill(271),48000)],
  ["5:7",makeWav(new Int16Array(17834).fill(271),48000)],
  ["5:8",makeWav(new Int16Array(1280).fill(310))],
]);

function makeProject(pack,slots){
  const image=new Uint8Array(0x29484);
  image.set(Buffer.from("RUSE"));
  image.set(Buffer.from(`Pack ${pack} Kit\0`),16);
  for(let i=0;i<8;i++)image[0x28cec+i]=slots[i]??0;
  return image;
}

mock.module("../../web/rhythm-sample.js",{exports:{
  ...files,
  rhythmDirectory:async(_,pack)=>pack===4
    ? [{id:0,name:"Kick4.wav"},{id:1,name:"Snare4.wav"}]
    : [{id:0,name:"Kick5.wav"},{id:2,name:"Too long.wav"},{id:3,name:"Malformed.wav"},{id:4,name:"Burst.wav"},{id:5,name:"Ultrasonic.wav"},{id:6,name:"Exact.wav"},{id:7,name:"One over.wav"},{id:8,name:"Eight chunks.wav"}],
  fetchRhythmProject:async(_,pack)=>makeProject(pack,pack===4?[0,1,0,0,0,0,0,0]:[0,0,0,0,0,0,0,0]),
  fetchRhythmSample:async(_,pack,slot)=>waves.get(`${pack}:${slot}`),
}});

const {connectBridge}=await import("../../web/fm1-bridge.js");

const midi=name=>Object.assign(new EventTarget(),{name,state:"connected",open:async()=>{}});
const crIn=midi("Circuit Rhythm"),fmIn=midi("CircuitBuddy FM-1");
const emit=(input,msg)=>input.dispatchEvent(new MessageEvent("midimessage",{data:Uint8Array.from(msg)}));
let activePack=4;
const settingsPacket=pack=>Uint8Array.from([240,0,32,41,1,99,9,0,1,2,3,4,5,6,7,...Array(10).fill(0),pack,247]);
const fmPackets=[],crPackets=[],reports=[];
const crOut=Object.assign(midi(crIn.name),{send(m){
  crPackets.push(Array.from(m));
  if(m[6]===73)emit(crIn,settingsPacket(activePack));
}});
let beforeSend=()=>{};
const fmOut=Object.assign(midi(fmIn.name),{send(m){beforeSend(m);fmPackets.push(Array.from(m));}});
const access=Object.assign(new EventTarget(),{inputs:[fmIn,crIn],outputs:[fmOut,crOut]});
navigator.requestMIDIAccess=async()=>access;
const saved=new Map();
globalThis.localStorage={getItem:k=>saved.get(k),setItem:(k,v)=>saved.set(k,v),removeItem:k=>saved.delete(k)};

let kit;
const close=await connectBridge(s=>reports.push(s),undefined,undefined,k=>kit=k);
const settle=()=>new Promise(r=>setTimeout(r,0));
const decodePcm16=bytes=>{
  const out=[];
  for(let i=0;i<bytes.length;i+=3){
    const u=bytes[i]|(bytes[i+1]<<7)|((bytes[i+2]&3)<<14);
    out.push(u>=32768?u-65536:u);
  }
  return out;
};

try{
  await settle();
  // Initial connect retires any stale kit on FM-1.
  assert.ok(fmPackets.some(p=>p[4]===55 && p[5]===127 && p.at(-1)===247),"initial connect sends cmd 55 retire");

  fmPackets.length=0;
  await kit.follow(4,2);
  await kit.syncFmKit();

  const kitSysEx=fmPackets.filter(p=>header.every((b,i)=>p[i]===b) && [55,56,58].includes(p[4]));
  assert.equal(kitSysEx[0][4],55,"cmd 55 precedes cmd 56/58");
  assert.deepEqual(kitSysEx[0],[...header,55,4,247]);

  const slot0Decl=kitSysEx.find(p=>p[4]===56 && p[5]===4 && p[6]===0);
  assert.ok(slot0Decl,"cmd 56 declares pack 4 slot 0");
  assert.equal(slot0Decl.length,11);
  assert.equal(slot0Decl[7]+128*slot0Decl[8]+16384*slot0Decl[9],200);

  const slot0Chunks=kitSysEx.filter(p=>p[4]===58 && p[5]===4 && p[6]===0);
  assert.equal(slot0Chunks.length,2,"200 frames split into 160 + 40 sample chunks");
  assert.equal(slot0Chunks[0].length,8+160*3);
  assert.equal(slot0Chunks[1].length,8+40*3);
  const decoded0=slot0Chunks.flatMap(c=>decodePcm16(c.slice(7,-1)));
  assert.deepEqual(decoded0,Array.from(kickSamples),"cmd 58 PCM matches signed 16-bit source");

  const slot1Decl=kitSysEx.find(p=>p[4]===56 && p[5]===4 && p[6]===1);
  assert.ok(slot1Decl,"cmd 56 declares pack 4 slot 1");
  assert.equal(slot1Decl[7]+128*slot1Decl[8]+16384*slot1Decl[9],64);
  const decoded1=kitSysEx.filter(p=>p[4]===58 && p[5]===4 && p[6]===1).flatMap(c=>decodePcm16(c.slice(7,-1)));
  assert.deepEqual(decoded1,Array.from(snareSamples));

  // 2) hitPacket (cmd 88) forwarding to fm1Output and polyPort.
  fmPackets.length=0;crPackets.length=0;
  const hit12=hitPacket(4,0,110,12,96,45);
  assert.equal(kit.sendKitHit(hit12),true,"returns true when FM-1 accepts hitPacket");
  assert.deepEqual(fmPackets.at(-1),hit12,"FM-1 receives full 12-byte hitPacket");
  assert.equal(crPackets.length,0,"Rhythm receives nothing without polyPort");

  // Enable polyPort v1 and verify both FM-1 (12-byte) and polyPort (11-byte fallback) receive hit.
  emit(crIn,[...header,89,1,247]);
  fmPackets.length=0;crPackets.length=0;
  assert.equal(kit.sendKitHit(hit12),true);
  assert.deepEqual(fmPackets.at(-1),hit12);
  assert.deepEqual(crPackets.at(-1),hitPacket(4,0,110,12,96));

  // A configured Buddy kit has one owner even with the old renderer available.
  fmPackets.length=0;crPackets.length=0;
  assert.equal(kit.sendKitHit(hit12,[0,1]),true);
  assert.deepEqual(fmPackets,[hit12]);
  assert.deepEqual(crPackets,[],"configured kit hit must never reach the Rhythm polyPort");

  fmPackets.length=0;crPackets.length=0;
  assert.equal(kit.sendKitHit(hit12,[0,1,99]),false,"do not play a partial kit when a required sound is unavailable");
  assert.deepEqual(fmPackets,[]);
  assert.deepEqual(crPackets,[],"no fallback for an incomplete configured kit");

  fmOut.state="disconnected";
  assert.equal(kit.sendKitHit(hit12,[0,1]),false,"configured kit must not reroute when FM-1 disconnects");
  assert.deepEqual(crPackets,[]);
  fmOut.state="connected";

  // When FM-1 is disconnected, polyPort still receives hit; without polyPort it returns false.
  fmOut.state="disconnected";
  fmPackets.length=0;crPackets.length=0;
  assert.equal(kit.sendKitHit(hit12),true,"returns true when polyPort accepts hit");
  assert.equal(fmPackets.length,0);
  assert.equal(crPackets.length,1);
  kit.resetKitPort();
  assert.equal(kit.sendKitHit(hit12),false,"returns false when neither FM-1 nor polyPort is connected");
  fmOut.state="connected";

  // 3) Pack-switch retirement (cmd 55) before new samples are sent.
  fmPackets.length=0;
  activePack=5;
  emit(crIn,settingsPacket(5)); // Rhythm switched to pack 5 -> packChanged() retires pack 4.
  await kit.follow(5,2);
  await kit.syncFmKit();

  const switchSysEx=fmPackets.filter(p=>header.every((b,i)=>p[i]===b) && [55,56,58].includes(p[4]));
  assert.equal(switchSysEx[0][4],55,"retirement cmd 55 sent before new pack samples");
  assert.equal(switchSysEx[0][5],127,"packChanged retires prior kit with pack=127");
  const firstNewSample=switchSysEx.findIndex(p=>p[4]===56 || p[4]===58);
  assert.ok(firstNewSample>0,"cmd 56/58 only sent after cmd 55");
  const pack5Activate=switchSysEx.findIndex(p=>p[4]===55 && p[5]===5);
  assert.ok(pack5Activate>0 && pack5Activate<firstNewSample,"cmd 55 [5] precedes pack 5 samples");
  const decoded5=switchSysEx.filter(p=>p[4]===58 && p[5]===5 && p[6]===0).flatMap(c=>decodePcm16(c.slice(7,-1)));
  assert.deepEqual(decoded5,Array.from(pack5KickSamples));

  // Oversize or malformed required sounds must not upload a shortened kit.
  fmPackets.length=0;
  await kit.prepareFmKit([0,2,3]);
  assert.equal(fmPackets.some(p=>p[4]===56 && [2,3].includes(p[6])),false);
  assert.equal(kit.sendKitHit(hitPacket(5,0,96),[0,2,3]),false);

  // Capture actual upload/hit packets for a native-host audio test, not a second converter.
  fmPackets.length=0;crPackets.length=0;
  await kit.prepareFmKit([4]);
  assert.equal(kit.sendKitHit(hitPacket(5,4,127),[4]),true);
  assert.deepEqual(crPackets,[]);
  if(process.argv.includes("--emit-kit-fidelity")) console.log("KIT_TRACE "+JSON.stringify(fmPackets));
  const framesFor=slot=>{
    const m=fmPackets.find(p=>p[4]===56 && p[6]===slot);
    return m?m[7]+128*m[8]+16384*m[9]:0;
  };
  if(!process.argv.includes("--emit-kit-fidelity")){
    assert.equal(framesFor(4),8820,"200 ms remains 200 ms at the native FM-1 rate");
    fmPackets.length=0;
    await kit.prepareFmKit([5]);
    const hf=fmPackets.filter(p=>p[4]===58 && p[6]===5).flatMap(p=>decodePcm16(p.slice(7,-1)));
    assert.equal(hf.length,8820);
    assert.ok(hf.slice(100,-100).every(v=>Math.abs(v)<20),"23 kHz is filtered instead of folding back into audible audio");
    fmPackets.length=0;
    await kit.prepareFmKit([6,7]);
    assert.equal(framesFor(6),16384,"fits exactly after conversion");
    assert.equal(framesFor(7),0,"does not truncate a sample to fit");
    assert.equal(kit.sendKitHit(hitPacket(5,6,127),[6]),true);
    fmPackets.length=0;
    await kit.prepareFmKit([7]);
    assert.equal(framesFor(7),0,"one device-rate frame over capacity is refused");
    assert.equal(kit.sendKitHit(hitPacket(5,7,127),[7]),false);

    // One transient write failure retires the partial kit. Reapplying the same
    // assignment from the UI must retry, but must not fall back to Rhythm.
    emit(crIn,[...header,89,1,247]);
    fmPackets.length=0;crPackets.length=0;
    let calls=0;
    beforeSend=m=>{if(m[4]===58 && m[6]===8 && ++calls===2)throw Error("injected MIDI write failure");};
    await kit.prepareFmKit([8]);
    const hit8=hitPacket(5,8,127);
    assert.ok(reports.some(r=>r.includes("injected MIDI write failure")));
    assert.equal(kit.sendKitHit(hit8,[8]),false);
    assert.deepEqual(crPackets,[]);
    const sent=fmPackets.length;
    fmOut.state="disconnected";
    await kit.prepareFmKit([8]);
    assert.equal(fmPackets.length,sent,"an offline retry does not send anything");
    fmOut.state="connected";
    await Promise.all([kit.prepareFmKit([8]),kit.prepareFmKit([8,8])]);
    assert.equal(kit.sendKitHit(hit8,[8]),true,"retrying the same assignment queues a usable complete kit");
    assert.equal(fmPackets.filter(m=>m[4]===56 && m[6]===8).length,2,"coalesce overlapping retry requests");
    assert.equal(fmPackets.filter(m=>m[4]===58 && m[6]===8).length,9,"retry sends all eight chunks, not only the missing ones");
    const afterRetry=fmPackets.length;
    await kit.prepareFmKit([8]);
    assert.equal(fmPackets.length,afterRetry,"a completed assignment is not uploaded again");

    // Retire during the final pacing window, after all eight chunks were handed
    // to MIDI but before the old job could commit its bookkeeping.
    await kit.prepareFmKit([7]);
    let chunks=0;
    beforeSend=m=>{if(m[4]===58 && m[6]===8 && ++chunks===8)queueMicrotask(()=>kit.stop());};
    await kit.prepareFmKit([8]);
    assert.equal(chunks,8);
    assert.equal(kit.debugState().fmKitPack,null);
    assert.equal(kit.debugState().fmKitPoolUsed,0,"stopped upload cannot restore its committed frame count");
    assert.deepEqual(kit.debugState().fmKitSlots,[]);
    beforeSend=()=>{};
    await kit.follow(5,2);
    await kit.syncFmKit();
  }

  fmPackets.length=0;
  close();
  assert.ok(fmPackets.some(p=>p[4]===55 && p[5]===127 && p.at(-1)===247),"disconnect retires FM-1 kit");
  console.log("FM-1 kit bridge upload (55/56/58), hitPacket (88) forwarding, and pack-switch retirement passed.");
}finally{
  close();
}
