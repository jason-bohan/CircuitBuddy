import assert from "node:assert/strict";
import {mock} from "node:test";
import * as files from "../../web/rhythm-sample.js";
import {formantLive} from "../../web/formant-live.js";

const fm=[],cr=[],cb=[240,125,67,66],card=[240,0,32,41,0,96,16,11];
const live=formantLive(m=>fm.push(m),m=>cr.push(m));
const seed={pack:1,channel:4,preset:7,morph:32,attack:64};
// Encode the SDK layout 5 reply (little-endian struct words carried
// as five big-endian 7-bit digits on the wire).
const reply=Array(253).fill(0), b=Buffer.alloc(48);
reply.splice(0,11,...card,69,5,29);reply[151]=6;reply[154]=3;reply[241]=1;reply[252]=247;
b.write("EOP1");b[8]=1;b[9]=6;b[16]=1;b[17]=6;b.writeUInt32LE(0xe5973c87,12);b.writeUInt32LE(0xe5973c87,20);b.write("formant",40);
for(let i=0;i<12;i++){const w=b.readUInt32LE(4*i);for(let j=0;j<5;j++)reply[11+5*i+j]=(w>>>(28-7*j))&127;}
live.bind(seed);assert.equal(live.focus(3),false);
live.fm([...cb,106,1,247]);assert.deepEqual(cr.pop(),[...card,247]);
live.rhythm(reply);assert.ok(live.focus(3));
assert.deepEqual(fm.pop(),[...cb,104,0,7,32,64,1,247]);assert.equal(cr.length,0);
assert.deepEqual(fm.pop(),[...cb,104,4,0,0,0,0,0,0,0,247],"all unobserved macros are blank");
const delta=(i,d)=>[...cb,105,4+i,64+d,247];
live.fm(delta(0,3));
assert.equal(cr.length,0,"no FM-1 macro movement until Rhythm supplies a starting value");
for(let i=0;i<6;i++){
  live.rhythm([180,23+i,40+i]);
  assert.equal(fm.at(-1)[6],(1<<(i+1))-1);
  assert.equal(fm.at(-1)[7+i],40+i);
  const before=cr.length;
  live.fm(delta(i,3));
  assert.deepEqual(cr.slice(before),[[180,23+i,43+i]],"FM-1 knob routes to the same native macro");
  assert.equal(fm.at(-1)[7+i],43+i);
}
const beforeDuplicate=fm.length;
live.rhythm([180,28,48]);
assert.equal(fm.length,beforeDuplicate,"identical acknowledged feedback does not redraw");

assert.equal(live.rhythm([248]),false);
live.rhythm([175,96,68]);assert.deepEqual(cr.pop(),[180,21,36]);
assert.deepEqual(fm.pop(),[...cb,104,1,7,36,64,1,247]);
live.rhythm([180,8,9]);assert.deepEqual(fm.pop(),[...cb,104,1,9,36,64,0,247]);
live.rhythm([180,21,126]);live.fm([...cb,105,1,126,247]);assert.deepEqual(cr.pop(),[180,21,127]);
live.fm([158,60,80]);assert.deepEqual(cr.pop(),[148,60,80]);
live.rhythm([175,119,9]);assert.deepEqual(cr.pop(),[132,60,0]);assert.deepEqual(fm.pop(),[...cb,104,2,247]);
assert.equal(live.rhythm([175,96,66]),false);
for(const invalid of [reply.slice(0,-1),reply.with(151,1),reply.with(11,16),reply.with(61,1)]){
  live.bind(seed);live.rhythm(invalid);assert.equal(live.focus(3),false);
}
// A v5 frame can still name matching Formant binaries while the pack/voice
// publisher is in flight. Keep the lane silent until the same probe sees ready.
for(const [at,value] of [[10,24],[152,1],[153,5],[154,0],[155,1],[156,1],[221,1],[221,2],[241,0]]){
  live.bind(seed);
  live.rhythm(reply.with(at,value));
  const before=cr.length;
  assert.equal(live.focus(3),false,"in-flight engine must not open Formant at "+at);
  assert.equal(live.ownsTrack8(),false);
  live.note(60,80);
  live.fm(delta(0,3));
  assert.equal(cr.length,before,"unpublished Formant must not send keys or macros");
  live.rhythm(reply);
  assert.equal(live.focus(3),true,"the first stable reply completes the pending probe");
}
// Older layouts did not carry the v5 pack phase/health and can still pair.
live.bind(seed);
live.rhythm([...reply.slice(0,162),247].with(9,1));
assert.equal(live.focus(3),true,"legacy Formant status remains supported");
live.bind(null);live.rhythm(reply);assert.equal(live.focus(3),false);
live.bind(null,1);live.rhythm(reply);
assert.equal(live.track8Module(),"Formant","ownership does not need an unambiguous MIDI channel");
assert.equal(live.available(),false,"a reserved track is not itself a working Formant note route");
live.bind({...seed,pack:2});live.rhythm(reply);assert.equal(live.focus(3),false);assert.equal(live.track8Module(),null);
console.log("Formant focus, control routing, clock pass-through and session reset passed.");

// Run the normal connect/follow path with a saved track 8 on MIDI channel 5.
const project=new Uint8Array(0x29484);
project.set([82,85,83,69]); project[0x28cec+7]=9;
for(let i=0;i<8;i++)project[0x28d30+41*i]=40+10*i;
project[0x28d20+41*7]=20;project[0x28d21+41*7]=40;
mock.module("../../web/rhythm-sample.js",{exports:{...files,rhythmDirectory:async()=>[],fetchRhythmProject:async()=>project}});
const {connectBridge}=await import("../../web/fm1-bridge.js");
const port=name=>Object.assign(new EventTarget(),{name,state:"connected",open:async()=>{}});
const fi=port("CircuitBuddy FM-1"),ri=port("Circuit Rhythm"),toFM=[],toCR=[];
const emit=(port,data)=>port.dispatchEvent(new MessageEvent("midimessage",{data:Uint8Array.from(data)}));
const fo={...port(fi.name),send:d=>{toFM.push([...d]);if(d[4]===5)emit(fi,[...cb,106,1,247]);}};
const settings=new Uint8Array(27);
settings.set([240,0,32,41,1,99,9,0,1,2,3,7,5,6,4]);settings[25]=1;settings[26]=247;
const ro={...port(ri.name),send:d=>{
  toCR.push([...d]);if(d[6]===73)emit(ri,settings);
  if(d.length===9 && d[6]===16 && d[7]===11)emit(ri,reply);
}};
const access=Object.assign(new EventTarget(),{inputs:[fi,ri],outputs:[fo,ro]});
navigator.requestMIDIAccess=async()=>access;
const drafts=new Map();
globalThis.localStorage={getItem:k=>drafts.get(k)??null,setItem:(k,v)=>drafts.set(k,v),removeItem:k=>drafts.delete(k)};
let kit,arpReturn;
const disconnect=await connectBridge(()=>{},undefined,undefined,k=>{kit=k;},undefined,
    {onHostedArpReturn:api=>{arpReturn=api;}});
await new Promise(r=>setImmediate(r));
await kit.follow(1,0);
emit(ri,[250]);
const beforeMixer=toCR.length;
emit(fi,[...cb,107,4,1,247]);
for(let i=0;i<8;i++){
  emit(ri,[175,i===0?96:i===1?111:80+i,67]);
  assert.deepEqual(toFM.at(-1),[...cb,107,3,i,67,247]);
}
emit(fi,[...cb,107,4,0,247]);
emit(ri,[175,95,1]);assert.deepEqual(toFM.at(-1),[...cb,107,1,247]);
for(const packed of [0,27,28,63]){
  emit(ri,[175,94,packed]);
  assert.deepEqual(toFM.at(-1),[...cb,107,2,packed>>3,packed&7,247]);
}
const afterColours=toFM.length;
emit(ri,[175,94,64]);assert.equal(toFM.length,afterColours);
assert.equal(toCR.length,beforeMixer);
// A knob trims the strip. A numbered engine key dismisses Mixer once and opens its dashboard.
for(const fromNote of [false,true]){
  emit(fi,[...cb,107,4,1,247]);
  const begin=toFM.length;
  emit(ri,[175,93,fromNote?11:3]);
  if(!fromNote)emit(ri,[175,119,11]);
  const messages=toFM.slice(begin);
  assert.equal(messages.filter(m=>m[4]===107 && m[5]===1).length,1);
  assert.ok(messages.some(m=>m[4]===65 && m[5]===3));
}
emit(fi,[...cb,107,4,1,247]);emit(ri,[175,93,0]);emit(ri,[175,119,1]);
assert.ok(toFM.some(m=>m[4]===59 && m[5]===0));
emit(fi,[...cb,107,4,0,247]);
const closedLength=toFM.length;emit(ri,[175,93,11]);assert.equal(toFM.length,closedLength);
emit(ri,[175,119,15]);
assert.ok(!toFM.some(m=>m[4]===104 && m[5]===0),"publication must not auto-assign a Buddy slot");
emit(fi,[...cb,66,7,7,247]); // Track 8 belongs to the pack; no Organ assignment.
assert.equal(kit.rack.snapshot()[7],null);
emit(ri,[175,119,14]);
emit(fi,[...cb,66,6,7,247]); // Use Track 7 as the spare Organ.
emit(ri,[175,119,11]); // Slot 4 can explicitly address the native Formant.
emit(fi,[...cb,66,3,8,247]);
assert.deepEqual(toFM.at(-1),[...cb,104,0,9,20,40,1,247]);
const kitWrites=toCR.length;
emit(fi,[...cb,107,6,0,50,247]);
assert.deepEqual(toCR.slice(kitWrites),[0,1,2,3,7,5,6].map((ch,i)=>[176+ch,29,20+5*i]));
emit(fi,[...cb,107,6,3,50,247]);assert.deepEqual(toCR.at(-1),[180,29,55]);
emit(ri,[175,96,69]);assert.deepEqual(toCR.at(-1),[180,21,25]);
const beforeMissing=toCR.length;
emit(ri,[175,82,70]); // Decay has no trustworthy live value yet.
assert.equal(toCR.length,beforeMissing,"unknown Decay must not jump to an invented setting");
// Real native Track 8 is channel 5 here, not the selected Buddy slot or default MIDI channel 8.
emit(ri,[183,23,100]);
emit(ri,[175,82,70]);
assert.equal(toCR.length,beforeMissing,"another channel cannot seed Formant");
for(let knob=2;knob<8;knob++){
  const cc=21+knob;
  emit(ri,[180,cc,knob===2?0:70]);
  const beforeTurn=toCR.length;
  emit(ri,[175,80+knob,70]);
  assert.deepEqual(toCR.slice(beforeTurn),[[180,cc,knob===2?6:76]]);
}
emit(ri,[180,25,2]);emit(ri,[175,84,55]);
assert.deepEqual(toCR.at(-1),[180,25,0],"Release clamps at zero");
emit(ri,[180,26,126]);emit(ri,[175,85,72]);
assert.deepEqual(toCR.at(-1),[180,26,127],"Formant Shift clamps at 127");
emit(fi,[...cb,107,4,1,247]); // Mixer steals the physical knobs, even if Formant is active.
const mixing=toCR.length;emit(ri,[175,82,65]);
assert.equal(toCR.length,mixing);
assert.deepEqual(toFM.at(-1),[...cb,107,3,2,65,247]);
emit(fi,[...cb,107,4,0,247]);

emit(ri,[248]);assert.ok(toFM.some(m=>m.length===1 && m[0]===248));
emit(ri,[180,8,1]);assert.deepEqual(toFM.at(-1),[...cb,104,1,1,25,40,0,247]);
assert.ok(!toCR.some(m=>m[0]===250 || m[0]===252));
assert.equal(kit.rack.snapshot()[6].type,7);
const saved=kit.rack.snapshot();
assert.equal(saved[3].type,8);
emit(ri,[175,119,12]);emit(fi,[...cb,66,4,8,247]);
assert.equal(kit.rack.snapshot()[4],null,"one native Formant per pack");
kit.rack.restore(saved);
emit(ri,[175,119,11]);
assert.deepEqual(toFM.at(-1),[...cb,104,0,1,25,40,0,247]);
emit(ri,[165,24,88]);assert.deepEqual(toCR.at(-1),[148,29,88]);
emit(ri,[165,24,0]);assert.deepEqual(toCR.at(-1),[132,29,0]);
// A new FM-1 arpeggiates both keyboards. The raw upper keys still reach
// the phrase recorder, while only the addressed output sounds on track 8.
emit(fi,[...cb,109,127,1,247]);emit(ri,[175,92,3]);
assert.deepEqual(toFM.at(-1),[...cb,109,3,8,247]);
emit(fi,[...cb,109,3,8,2,247]);assert.equal(kit.rack.snapshot()[3].arp,2);
const prior=toCR.length;
emit(ri,[165,24,88]);assert.deepEqual(toFM.at(-1),[...cb,109,3,8,29,88,247]);
emit(fi,[158,60,88]);emit(fi,[...cb,109,4,8,60,88,247]);
assert.equal(toCR.length,prior);
emit(fi,[...cb,109,3,8,29,88,247]);emit(fi,[...cb,109,3,8,29,0,247]);
assert.deepEqual(toCR.slice(prior),[[148,29,88],[132,29,0]]);
emit(ri,[165,24,0]);emit(fi,[142,60,0]);
emit(fi,[...cb,109,3,8,60,88,247]);
emit(ri,[175,108,12]);emit(ri,[175,108,14]); // Hold slot 4, previous engine, release.
assert.deepEqual(toCR.at(-1),[132,60,0],"leave releases the last generated native note");
assert.equal(kit.rack.snapshot()[3].type,7);
emit(ri,[175,119,12]);emit(fi,[...cb,66,4,8,247]);
assert.equal(kit.rack.snapshot()[4].type,8,"move the assignment to slot 5");
assert.equal(kit.rack.snapshot()[6].type,7);
// The native knob and FM-1 encoder write only the armed Formant lane.
emit(ri,[252]);emit(ri,[175,109,1]);emit(ri,[250]);
for(let i=0;i<7;i++)emit(ri,[248]);
emit(ri,[180,21,77]);emit(fi,[...cb,105,2,69,247]);
emit(fi,[175,117,1]);emit(ri,[252]);
const recorded=kit.rack.snapshot(),moves=recorded[4].phrase.automation;
assert.equal(moves[6][21],77);
assert.equal(moves[6][24],45);
assert.deepEqual(recorded[6].phrase.automation,{});
kit.rack.restore(recorded);
emit(ri,[175,119,14]); // Audition Organ while the saved vowel plays on native track 8.
const replayStart=toCR.length;
emit(ri,[250]);for(let i=0;i<7;i++)emit(ri,[248]);
for(const [cc,value] of [[21,77],[22,45]])
  assert.equal(toCR.slice(replayStart).filter(d=>d[0]===180 && d[1]===cc && d[2]===value).length,1);
assert.deepEqual(kit.rack.snapshot()[4].phrase.automation,moves);
// A fresh native binding clears previous relative starting values.
await kit.follow(1,1);
emit(ri,[175,119,12]);emit(fi,[...cb,66,4,8,247]);
assert.deepEqual(toFM.at(-1),[...cb,104,0,9,20,40,1,247]);
const rebound=toCR.length;emit(ri,[175,83,70]);
assert.equal(toCR.length,rebound,"do not use Sustain from the old project");
emit(ri,[180,24,63]);
settings[14]=8;emit(ri,settings); // Native track 8 moves from MIDI channel 5 to channel 9.
const stale=toCR.length;emit(ri,[175,83,70]);
assert.equal(toCR.length,stale,"do not edit a former channel");
emit(ri,[175,119,12]);
emit(ri,[184,24,63]);emit(ri,[175,83,70]);
assert.deepEqual(toCR.at(-1),[184,24,69]);
const newRack=kit.rack.snapshot();
newRack[6]=saved[6]; // Follow selected a different project; give it a spare Organ.
kit.rack.restore(newRack);
emit(ri,[175,119,12]);
const nativeArp=[240,0,32,41,0,96,17];
const nativeReply=(sub,flags=3,mode=3,rate=4,oct=2,gate=1,status=1)=>
  [...nativeArp,sub,status,0,1,flags,mode,rate,oct,gate,0,0,0,0,247];
const ask=(op,slot,token,...tail)=>[...cb,112,op,1,slot,8,0,0,0,token,...tail,247];
const tick=()=>new Promise(resolve=>setImmediate(resolve));
const begin=toCR.length;
emit(fi,ask(0,3,1)); // The old focused Formant slot cannot query.
assert.equal(toCR.length,begin);
emit(fi,ask(0,4,2));
assert.deepEqual(toCR.at(-1),[...nativeArp,0,247]);
emit(fi,nativeReply(0)); // A byte-identical reply from the wrong port doesn't count.
emit(ri,nativeReply(0));await tick();
assert.deepEqual(toFM.at(-1),ask(0,4,2,1,3,3,4,2,1)); // Random, 1/16T, three octaves and latch.
emit(fi,ask(1,4,3,1,4)); // Change only order, preserving other fields.
assert.deepEqual(toCR.at(-1),[...nativeArp,0,247]);
emit(ri,nativeReply(0));await tick();
assert.deepEqual(toCR.at(-1),[...nativeArp,1,3,4,4,2,1,247]);
emit(ri,nativeReply(1,3,4));await tick();
assert.deepEqual(toFM.at(-1),ask(1,4,3,1,3,4,4,2,1));

assert(arpReturn);
const configured=arpReturn.enable(7); // The spare Organ lane; its phrase is empty.
assert.deepEqual(toCR.at(-1),[...nativeArp,0,247]);
emit(ri,nativeReply(0));assert.equal(await configured,true);
const routeAt=toFM.length, feedbackAt=toCR.length;
emit(ri,[152,60,112]); // Native channel 9, verified above.
emit(ri,[148,64,80]); // Old channel must not reach the dedicated lane.
emit(ri,[152,60,112]); // No duplicate attack while the pitch is held.
emit(ri,[152,60,0]);emit(ri,[152,64,113]); // Velocity-zero release and a new note.
emit(ri,[252]); // Release outstanding notes and disarm.
emit(ri,[152,67,100]);
assert.deepEqual(toFM.slice(routeAt).filter(m=>m[0]===156||m[0]===140),
  [[156,60,112],[140,60,0],[156,64,113],[140,64,0]]);
assert.equal(toCR.length,feedbackAt,"returned native notes must never echo to the Rhythm");
const armBeforeOff=arpReturn.enable(7);
assert.deepEqual(toCR.at(-1),[...nativeArp,0,247]);
emit(ri,nativeReply(0));assert.equal(await armBeforeOff,true);
const offAt=toFM.length;
const outputNotes=()=>toFM.slice(offAt).filter(m=>m[0]===156||m[0]===140);
emit(ri,[152,62,111]);
emit(fi,ask(1,4,6,0,0));
emit(ri,nativeReply(0));await tick();
assert.deepEqual(toCR.at(-1),[...nativeArp,1,0,3,4,2,1,247]);
emit(fi,nativeReply(1,0));await tick(); // The wrong MIDI source must not disarm the return.
assert.deepEqual(outputNotes(),[[156,62,111]]);
emit(ri,nativeReply(1,0));await tick();
assert.deepEqual(toFM.at(-1),ask(1,4,6,1,0,3,4,2,1));
emit(ri,[152,65,111]);
assert.deepEqual(outputNotes(),[[156,62,111],[140,62,0]],
  "confirmed Rhythm ARP Off releases the routed note and disarms return");
const blockedAfterOff=arpReturn.enable(7);
emit(ri,nativeReply(0,0));assert.equal(await blockedAfterOff,false);
const freshAfterOff=arpReturn.enable(7);
emit(ri,nativeReply(0));assert.equal(await freshAfterOff,true);
emit(ri,[152,67,100]);
emit(fi,ask(0,4,7)); // Reopening the settings can also observe an Off change made on Rhythm.
emit(ri,nativeReply(0,0));await tick();
emit(ri,[152,69,100]);
assert.deepEqual(outputNotes(),[[156,62,111],[140,62,0],[156,67,100],[140,67,0]],
  "confirmed Rhythm ARP Off status also retires the return");
emit(ri,[175,119,14]); // A focused FM-1 slot is not a safe return destination.
const beforeRefused=toCR.length;
assert.equal(await arpReturn.enable(7),false);
assert.equal(toCR.length,beforeRefused);
emit(ri,[175,119,12]);
const saveEngine=(kind,crc)=>{
  b[9]=b[17]=kind;reply[151]=kind;
  b.writeUInt32LE(crc,12);b.writeUInt32LE(crc,20);
  for(let i=0;i<12;i++){const w=b.readUInt32LE(4*i);for(let j=0;j<5;j++)reply[11+5*i+j]=(w>>>(28-7*j))&127;}
};
for(const [kind,crc] of [[3,0x1441440d],[5,0x763198ef],[1,0xc1aec46d]]){
  saveEngine(kind,crc);
  await kit.follow(1,2);
  const clean=kit.rack.snapshot();clean[6]=saved[6];kit.rack.restore(clean);
  const rejected=arpReturn.enable(7);
  emit(ri,nativeReply(0,0));assert.equal(await rejected,false); // Do not arm against a disabled ARP.
  const arm=arpReturn.enable(7);
  assert.deepEqual(toCR.at(-1),[...nativeArp,0,247]);
  emit(ri,nativeReply(0));assert.equal(await arm,true);
  const begin=toFM.length;
  emit(ri,[152,64,110]);
  if(kind===3)emit(ri,[175,119,14]); // Focusing the dedicated destination releases its note first.
  else arpReturn.disable();
  assert.deepEqual(toFM.slice(begin).filter(m=>m[0]===156||m[0]===140),[[156,64,110],[140,64,0]]);
}
saveEngine(6,0xe5973c87);
await kit.follow(1,1);
emit(ri,[175,119,12]);emit(fi,[...cb,66,4,8,247]);
emit(fi,ask(0,4,4));
assert.deepEqual(toCR.at(-1),[...nativeArp,0,247]);
const pendingQuery=toCR.length;
emit(ri,[175,119,14]); // Focus moves before the valid reply arrives.
emit(ri,nativeReply(0));await tick();
assert.equal(toCR.length,pendingQuery);
assert(!toFM.some(m=>m[4]===112 && m[12]===4),"no late native status redraws a different engine");
disconnect();

// No response is not proof of a sample-only pack. A retry starts a new wait
// and a reply can still resolve the active binding after the earlier timeout.
const slowCR=[];
const slow=formantLive(()=>{},m=>slowCR.push(m));
slow.bind(seed);
assert.equal(slow.track8State(),"checking","check does not depend on FM-1 playback capability");
await new Promise(resolve=>setTimeout(resolve,1250));
assert.equal(slow.track8State(),"unverified");
slow.retryTrack8Status();
assert.equal(slow.track8State(),"checking");
assert.deepEqual(slowCR,[ [...card,247], [...card,247] ]);
slow.rhythm(reply);
assert.equal(slow.track8State(),"owned");
assert.equal(slow.track8Module(),"Formant");
assert.equal(slow.available(),false);
slow.bind(null);
