import assert from "node:assert/strict";
import {blankPhrase,lineInputEdge} from "../../web/jacquard-take.js";
import {engineSlots} from "../../web/engine-slots.js";

const saved=new Map(),sent=[],drums=[];
const storage={getItem:k=>saved.get(k),setItem:(k,v)=>saved.set(k,v)};
const binding={pack:7,project:5};
const kit={binding:()=>binding,drumNote:(i,v)=>drums.push([i,v]),showKit:()=>{}};
const connect=()=>engineSlots({storage,kit,fm:{send:m=>sent.push(m)},report:()=>{}});
const choose=(rack,i,type)=>{
  rack.receiveCR([175,119,i+8]);
  assert.deepEqual(sent.at(-1),[240,125,67,66,65,i,0,247]);
  rack.receiveFM([240,125,67,66,66,i,type,247]);
};
let rack=connect();rack.project();
for(let i=2;i<8;i++)choose(rack,i,i%2?1:2);
rack.receiveCR([175,119,10]);rack.receiveCR([164,56,96]); // synth C on step 1
rack.receiveCR([175,119,11]);rack.receiveCR([164,56,96]); // drum 1 on step 1
rack.receiveCR([175,119,9]);rack.receiveCR([250]);rack.receiveCR([248]);
assert(sent.some(m=>m[0]===146 && m[1]===60 && m[2]===96));
assert.deepEqual(drums.at(-1),[0,96]);
rack.receiveCR([252]);rack.stop();
rack=connect();rack.project();rack.receiveCR([175,119,10]);
assert.deepEqual(sent.at(-1),[240,125,67,66,65,2,2,247]);
rack.receiveCR([250]);rack.receiveCR([248]);assert.deepEqual(drums.at(-1),[0,96]);
// Change an occupied WTS slot with the Rhythm arrows/encoder and commit on release.
rack.receiveCR([252]);
const phraseBefore=JSON.stringify(rack.snapshot()[2].phrase);
rack.receiveCR([175,108,9]);
assert.deepEqual(sent.at(-1),[240,125,67,66,67,2,3,247]);
assert.equal(rack.snapshot()[2].type,2);
rack.receiveCR([175,108,10]);
assert.equal(rack.snapshot()[2].type,3);
assert.equal(JSON.stringify(rack.snapshot()[2].phrase),phraseBefore);
rack.receiveCR([164,0,87]);
assert.deepEqual(sent.at(-1),[146,60,87]);
rack.receiveCR([164,0,0]);rack.stop();
rack=connect();rack.project();rack.receiveCR([175,119,10]);
assert.deepEqual(sent.at(-1),[240,125,67,66,65,2,3,247]);
rack.receiveCR([175,119,9]);rack.receiveCR([250]);rack.receiveCR([248]);
assert(sent.some(m=>m[0]===146 && m[1]===60 && m[2]===96));
console.log("Six assignable slots, concurrent loop playback and project recall passed.");

rack.receiveCR([252]);rack.receiveCR([175,119,10]);rack.receiveCR([175,108,9]);rack.receiveCR([175,108,10]);
assert.deepEqual(rack.snapshot()[2].patch,[62,38,0,0,80,52,96,24,0,64]); // mono, arp off, Classic Acid (docs/BASS_ENGINE.md)
rack.receiveFM([240,125,67,66,73,2,44,85,1,2,80,52,96,24,0,64,247]);
rack.receiveCR([164,1,105]);assert.deepEqual(sent.at(-1),[152,61,105]);
rack.receiveCR([164,1,0]);rack.stop();
rack=connect();rack.project();assert.deepEqual(rack.snapshot()[2].patch,[44,85,1,2,80,52,96,24,0,64]);
console.log("Bass slot routing and recall of poly, arp and filter settings passed.");
const commands=[],hits=[],messages=[],racks=[],drafts=new Map();
const seq=engineSlots({onRack:data=>racks.push(data),fm:{send:m=>messages.push(m)},kit:{...kit,drumNote:(row,v)=>{if(v)hits.push(row);}},
  report:()=>{},transport:v=>commands.push(v),storage:{getItem:k=>drafts.get(k),setItem:(k,v)=>drafts.set(k,v)}});
const beat=blankPhrase();beat.bars=2;
beat.notes={0:{pitch:48,gate:3,velocity:100},16:{pitch:49,gate:3,velocity:95}};
seq.restore([null,null,{type:1,phrase:beat},{type:2,phrase:blankPhrase()}]);
seq.receiveCR([175,119,11]);seq.receiveCR([173,104,60]);
const fmGesture=v=>seq.receiveFM([175,117,v]);
const clock=count=>{for(let i=0;i<count;i++)seq.receiveCR([248]);};
const phrase=()=>seq.snapshot()[3].phrase;
const note=(pitch,v)=>seq.receiveFM([v?158:142,pitch,v]);
seq.receiveCR([175,109,1]); // Rhythm Record, FM Play
note(70,100);assert.deepEqual(phrase().notes,{});
fmGesture(2);assert.deepEqual(commands,[true]);seq.receiveCR([250]);
for(let bar=0;bar<8;bar++){clock(1);note(60+bar,90);clock(12);note(60+bar,0);clock(83);}
seq.receiveCR([252]);assert.equal(phrase().bars,8);
assert.deepEqual(hits,[0,1,0,1,0,1,0,1]);
seq.receiveCR([175,110,2]);seq.primaryBars(3);
assert.deepEqual(racks.at(-1).slice(0,12),[1,2,1,2,3,1,1,2,1,2,8,2]);
const drumBefore=seq.snapshot()[2];
assert.deepEqual(Object.values(phrase().notes).map(n=>n.gate),Array(8).fill(12));
fmGesture(3);note(69,0);assert.equal(commands.length,1);
note(69,89);assert.deepEqual(commands,[true,true]);seq.receiveCR([250]);clock(7);note(69,0);
seq.receiveCR([252]);assert.equal(phrase().chords[0][0].pitch,69);
const beforeAudio=phrase();seq.receiveCR([175,109,3]);
const detect=lineInputEdge(()=>seq.inputTrigger());
detect([.005,-.005]);assert.equal(commands.length,2);
detect([.03,-.03]);detect([.04,-.04]);assert.deepEqual(commands,[true,true,true]);
seq.receiveCR([250]);clock(11);seq.receiveCR([252]);assert.deepEqual(phrase(),beforeAudio);
seq.receiveCR([250]);clock(8);seq.receiveFM([190,22,112]);seq.receiveCR([252]);
assert.deepEqual(phrase().automation,{});
seq.mode("replace");fmGesture(1);seq.receiveCR([250]);clock(1);note(72,110);clock(8);note(72,0);
seq.receiveCR([176,22,48]);seq.receiveCR([252]);
assert.equal(phrase().notes[0].pitch,72);assert.equal(phrase().chords[0],undefined);
assert.deepEqual(phrase().automation,{6:{22:48}});assert.equal(phrase().bars,8);
assert.deepEqual(seq.snapshot()[2],drumBefore);
for(const pitch of [60,62]){seq.receiveCR([170,pitch,2]);seq.receiveCR([171,pitch,2]);seq.receiveCR([172,pitch,2]);}
function length(pitch,delta){seq.receiveCR([170,pitch,2]);seq.receiveCR([168,pitch,64+delta]);}
length(62,8);assert.equal(phrase().notes[1].gate,5);
assert.equal(phrase().chords[1][0].gate,13);
length(60,6);length(62,6);assert.equal(phrase().notes[1].gate,11);
assert.equal(phrase().chords[1][0].gate,19);
const patch=seq.snapshot()[3].patch;
seq.receiveFM([240,125,67,66,85,3,1,62,104,247]);
assert.equal(phrase().chords[1][0].scan,104);assert.equal(phrase().notes[1].scan,undefined);
assert.deepEqual(seq.snapshot()[3].patch,patch);
seq.receiveFM([240,125,67,66,85,3,1,62,247]);assert.equal(phrase().chords[1][0].scan,undefined);
seq.receiveFM([240,125,67,66,85,3,1,62,104,247]);
seq.receiveCR([172,60,2]);seq.receiveCR([172,62,2]);seq.receiveCR([250]);clock(2);seq.receiveCR([173,107,1]);clock(101);
const roll=()=>messages.filter(m=>m[0]===240 && m[4]===57).at(-1);
const pressure=messages.findIndex(m=>m.join()==="163,62,104");assert(pressure>=0);
assert.deepEqual(messages[pressure+1],[147,62,96]);
assert.equal(roll()[7],0);assert.equal(roll()[10],127);
seq.receiveCR([173,107,0]);assert.equal(roll()[7],1);
// Hold bar two's first hit while bar three plays, then pin what is on screen.
seq.receiveCR([170,61,1]);
clock(96);
assert.equal(roll()[7],1);
assert.equal(roll()[10],127);
seq.receiveCR([173,107,1]);
seq.receiveCR([168,61,70]);
seq.receiveCR([172,61,1]);
assert.equal(roll()[7],1);
assert.equal(roll()[10],127);
assert.equal(phrase().notes[16].gate,18);
assert.equal(phrase().notes[32].gate,12);
seq.receiveCR([173,107,1]); // repeated host status must keep the same pin
assert.equal(roll()[7],1);
seq.receiveCR([173,107,0]);
assert.equal(roll()[7],2);
assert.notEqual(roll()[10],127);
seq.receiveCR([252]);
// Punch on bar eight. The new key lands on the second step of bar one.
const outsidePunch=structuredClone(phrase().notes[96]);
seq.receiveCR([250]);clock(7*96+1);
seq.receiveCR([175,109,1]);clock(96+6);
note(75,110);clock(4);note(75,0);
seq.receiveCR([252]);
assert.equal(phrase().notes[112],undefined);
assert.equal(phrase().notes[0],undefined);
assert.deepEqual(phrase().notes[1],{pitch:75,gate:4,velocity:110});
assert.equal(phrase().chords[1],undefined);
assert.deepEqual(phrase().notes[96],outsidePunch);
assert.equal(phrase().bars,8);
assert.deepEqual(seq.snapshot()[2],drumBefore);
// A dense recorded roll must fit the FM-1's 144-segment transaction. Each
// column retriggers the same chord, even though its four programmed gates are long.
const dense=blankPhrase();
dense.bars=5;
for(let s=0;s<80;s++){
  const voices=[60,64,67,72].map(pitch=>({pitch,velocity:96,gate:600}));
  dense.notes[s]=voices[0];dense.chords[s]=voices.slice(1);
}
seq.restore([null,null,{type:1,phrase:beat},{type:2,phrase:dense}]);
seq.receiveCR([175,119,11]);seq.receiveCR([173,104,60]);
seq.receiveCR([250]);clock(4*96+1);
seq.receiveCR([170,60,1]);
const chunks=messages.filter(m=>m[0]===240 && m[4]===64);
const parts=chunks.slice(-chunks.at(-1)[7]);
assert.equal(parts.length,2);
assert.deepEqual(parts.map(m=>m[6]),[0,1]);
assert.equal(parts[0][10]+128*parts[0][11],600); // selected gate readout
const geometry=parts.flatMap(m=>m.slice(12,-1));
assert.equal(geometry.length,64*4);
for(let i=0;i<geometry.length;i+=4)assert.deepEqual(geometry.slice(i+2,i+4),[6,1]);
seq.receiveCR([252]);
seq.stop();
console.log("Two clocked lanes, independent gates, Scan, pin, arm/play, key and audio starts passed.");

// Rhythm Mixer+Note only opens the live Bass slot. No change to its saved patch.
{
  const slot=2, framed=[240,125,67,66,109,slot,247], sentARP=[];
  const e=engineSlots({fm:{send:data=>sentARP.push(data)},kit,report:()=>{},storage});
  e.restore([null,null,{type:4,patch:[82,41,1,3],phrase:blankPhrase()},{type:7,patch:[1,47],phrase:blankPhrase()}]);
  e.receiveCR([175,119,slot+8]);sentARP.length=0;
  const before=e.snapshot();
  assert.equal(e.receiveCR([175,92,slot]),true);
  assert.deepEqual(sentARP,[framed]);
  assert.deepEqual(e.snapshot(),before);
  sentARP.length=0;e.receiveCR([175,92,3]);assert.deepEqual(sentARP,[]);
  e.receiveCR([175,119,11]);sentARP.length=0;
  e.receiveCR([175,92,slot]);e.receiveCR([175,92,3]);assert.deepEqual(sentARP,[]);
  e.stop();sentARP.length=0;
  e.receiveCR([175,92,slot]);assert.deepEqual(sentARP,[]);
}

// A capable FM-1 separates live split keys from sequence notes. ARP belongs
// to the wire slot, including primary WTS, across a fresh browser connection.
{
  const h=[240,125,67,66,109], messages=[], draft=new Map();
  const storage={getItem:k=>draft.get(k),setItem:(k,v)=>draft.set(k,v)};
  const connect=()=>engineSlots({kit,storage,fm:{send:m=>messages.push(m)},report(){}});
  let e=connect();
  const makeLane=type=>({type,phrase:blankPhrase()});
  const lanes=[null,{type:2,patch:[64,0,64]},...[2,5,6,7,3].map(makeLane)];
  e.restore(lanes);
  const arp=(...args)=>[...h,...args,247];
  e.receiveFM(arp(127,1));
  for(const [slot,type] of [[1,2],[2,2],[3,5],[4,6],[5,7]]){
    e.receiveCR([175,119,8+slot]);messages.length=0;
    e.receiveCR([175,92,slot]);assert.deepEqual(messages,[arp(slot,type)]);
    e.receiveFM(arp(slot,type,3));
    assert.equal(e.snapshot()[slot].arp,3);
    if(slot===1){e.primarySplit(48,91);e.primarySplit(48,0);}
    else{e.receiveCR([165,43,91]);e.receiveCR([165,43,0]);}
    assert.deepEqual(messages.slice(-2),[arp(slot,type,48,91),arp(slot,type,48,0)]);
  }
  e.receiveCR([175,119,14]);messages.length=0;
  e.receiveCR([175,92,6]);e.receiveFM(arp(5,7,1));e.receiveFM(arp(6,7,2));
  assert.deepEqual(messages,[]);assert.equal(e.snapshot()[5].arp,3);
  e.stop();messages.length=0;e=connect();e.project();
  const saved=e.snapshot();assert.equal(saved[1].arp,3);assert.equal(saved[5].arp,3);
  e.receiveFM(arp(127,1));assert(messages.some(m=>m.join()===arp(5,7,3).join()));
  messages.length=0;e.restore(lanes);
  assert.equal(e.snapshot()[1].arp,undefined);assert.equal(e.snapshot()[5].arp,undefined);
  assert(messages.some(m=>m.join()===arp(1,2,0).join()));
  assert(messages.some(m=>m.join()===arp(5,7,0).join()));
  for(const [slot,value] of [[1,4],[5,-1],[5,1.5],[6,2]]){
    const corrupt=structuredClone(lanes);corrupt[slot].arp=value;assert.throws(()=>e.restore(corrupt));
  }
  e.stop();
}

// Clear Project (keepEngines vs full clear), Undo Clear, and MIDI Panic (CC 123).
{
  const messages=[], reports=[], draft=new Map();
  const storage={getItem:k=>draft.get(k)??null,setItem:(k,v)=>draft.set(k,v)};
  const e=engineSlots({kit,storage,fm:{send:m=>messages.push(m)},report:s=>reports.push(s)});
  const p=blankPhrase();p.notes[0]={pitch:60,velocity:100,gate:12};
  e.restore([null,{type:2,patch:[64,0,64]},{type:4,patch:[50,20,0,0,80,52,96,24,0,64],phrase:p},null,{type:6,patch:[2,80,10,60],phrase:structuredClone(p)}]);
  assert.equal(Object.keys(e.snapshot()[2].phrase.notes).length,1);
  assert.equal(Object.keys(e.snapshot()[4].phrase.notes).length,1);

  // Clear patterns (keepEngines: true) clears notes while preserving engine types and patches.
  assert.equal(e.clearProject({keepEngines:true}),true);
  assert.equal(e.snapshot()[2].type,4);
  assert.equal(e.snapshot()[4].type,6);
  assert.deepEqual(e.snapshot()[2].phrase.notes,{});
  assert.deepEqual(e.snapshot()[4].phrase.notes,{});
  assert.equal(e.statusSummary().canUndoClear,true);

  // Undo clear restores the previous project state.
  assert.equal(e.undoClearProject(),true);
  assert.equal(Object.keys(e.snapshot()[2].phrase.notes).length,1);
  assert.equal(Object.keys(e.snapshot()[4].phrase.notes).length,1);
  assert.equal(e.statusSummary().canUndoClear,false);

  // Full clear (keepEngines: false) resets all slots to blank.
  assert.equal(e.clearProject({keepEngines:false}),true);
  assert.equal(e.snapshot()[2],null);
  assert.equal(e.snapshot()[4],null);
  assert.equal(e.undoClearProject(),true);
  assert.equal(e.snapshot()[4].type,6);

  // MIDI Panic via CC 123 on CR and FM stops all notes immediately.
  e.receiveCR([175,119,12]); // Track 5 (index 4)
  e.receiveCR([164,0,100]); // hold pad note
  messages.length=0;
  assert.equal(e.receiveCR([0xb0,123,0]),true);
  assert(messages.some(m=>m[0]===176 && m[1]===123 && m[2]===0));
  assert.match(reports.at(-1),/MIDI Panic/);

  messages.length=0;
  assert.equal(e.receiveFM([0xb5,123,0]),true);
  assert(messages.some(m=>m[0]===190 && m[1]===123 && m[2]===0));
  e.stop();
}

// Hold-a-note FM-1 Gate/Velocity edits (SysEx 89), SEL step selection (SysEx 90), and CR grid jump (SysEx 91 / 0xAD 108).
{
  const messages=[], reports=[], jumps=[], draft=new Map();
  const storage={getItem:k=>draft.get(k)??null,setItem:(k,v)=>draft.set(k,v)};
  const e=engineSlots({kit,storage,fm:{send:m=>messages.push(m)},report:s=>reports.push(s),onJumpCR:j=>jumps.push(j)});
  const p=blankPhrase();
  p.notes[10]={pitch:64,velocity:96,gate:18};
  e.restore([null,{type:2,patch:[64,0,64]},{type:4,patch:[50,20,0,0,80,52,96,24,0,64],phrase:p}]);
  e.receiveCR([175,119,10]); // Track 3 (slot 2, Bass)
  // FM-1 selects step 10 via SysEx 90
  assert.equal(e.receiveFM([240,125,67,66,90,2,10,247]),true);
  assert(messages.some(m=>m[0]===240 && m[4]===86 && m[5]===2 && m[6]===10 && m[7]===64 && m[10]===96));
  // FM-1 K1 Gate (+4) and K2 Velocity (-10) via SysEx 89
  assert.equal(e.receiveFM([240,125,67,66,89,2,10,64,1,68,247]),true);
  assert.equal(e.receiveFM([240,125,67,66,89,2,10,64,2,54,247]),true);
  assert.equal(e.snapshot()[2].phrase.notes[10].gate,22);
  assert.equal(e.snapshot()[2].phrase.notes[10].velocity,86);
  // CR BUTTON_NOTE in Note view (0xAD 108 1) jumps CR grid to step 10 (page 1, base 63)
  messages.length=0;
  assert.equal(e.receiveCR([173,108,1]),true);
  // #504: the jump goes to the Rhythm only, with the bar's notes for its pads.
  const jump=jumps.at(-1);
  assert.deepEqual([jump.slot,jump.step,jump.pitch,jump.base,jump.page],[2,10,64,63,1]);
  assert.deepEqual(jump.notes[10],{pitch:64,velocity:86,gate:22});
  assert.equal(jump.notes.filter(Boolean).length,1);
  assert(!messages.some(m=>m[0]===173 && (m[1]===104 || m[1]===105)));
  // FM-1 Go CR (SysEx 91) takes the same Rhythm-only route.
  messages.length=0;
  assert.equal(e.receiveFM([240,125,67,66,91,2,10,64,247]),true);
  assert.deepEqual(jumps.at(-1),jump);
  assert(!messages.some(m=>m[0]===173 && (m[1]===104 || m[1]===105)));
  assert(!messages.some(m=>m[0]===240 && m[4]===64),"the FM-1 roll is not republished");
  e.stop();
}

// FM-1 K1/K2 browsing (SysEx 90 with a pitch, 2026-12-23) focuses that note of a chord, so Go CR and
// the roll's detail follow the FM-1's pick; the 8-byte SELECT form keeps the step's first note.
{
  const messages=[], jumps=[], draft=new Map();
  const storage={getItem:k=>draft.get(k)??null,setItem:(k,v)=>draft.set(k,v)};
  const e=engineSlots({kit,storage,fm:{send:m=>messages.push(m)},report:()=>{},onJumpCR:j=>jumps.push(j)});
  const p=blankPhrase();
  p.notes[4]={pitch:60,velocity:96,gate:12};
  p.chords={4:[{pitch:67,velocity:80,gate:12}]};
  e.restore([null,{type:2,patch:[64,0,64]},{type:2,patch:[64,0,64],phrase:p}]);
  e.receiveCR([175,119,10]); // Track 3 (slot 2, WTS)
  assert.equal(e.receiveFM([240,125,67,66,90,2,4,67,247]),true);
  const detail=()=>messages.filter(m=>m[0]===240 && m[4]===86).at(-1);
  assert.deepEqual(detail().slice(5,12),[2,4,67,0,0,80,0],"the FM-1's pick: K1/K2 keep browsing");
  assert.equal(e.receiveFM([240,125,67,66,91,2,4,67,247]),true);
  assert.deepEqual([jumps.at(-1).step,jumps.at(-1).pitch],[4,67]);
  // The same note held on the Rhythm's Note grid: the detail says a pad holds it (K1 Gate, K2 Velocity).
  e.receiveCR([170,67,5]);
  assert.deepEqual(detail().slice(5,12),[2,4,67,0,0,80,1]);
  e.receiveCR([170,67,0]);
  e.receiveCR([175,119,11]);e.receiveCR([175,119,10]);   // away and back: the focus clears
  assert.equal(e.receiveFM([240,125,67,66,90,2,4,247]),true);
  assert(messages.some(m=>m[0]===240 && m[4]===86 && m[6]===4 && m[7]===60),"SELECT picks the step's first note");
  e.stop();
}

// The FM-1 can keep a selected bar on screen while the transport crosses its boundary.
// Its pitch-bearing browse and Go CR must resolve against those visible notes, not another bar.
for(const pin of [false,true]){
  const messages=[],jumps=[],draft=new Map();
  const e=engineSlots({kit,storage:{getItem:k=>draft.get(k)??null,setItem:(k,v)=>draft.set(k,v)},
    fm:{send:m=>messages.push(m)},report:()=>{},onJumpCR:j=>jumps.push(j)});
  const p=blankPhrase();p.bars=2;
  p.notes={10:{pitch:64,velocity:91,gate:17},26:{pitch:64,velocity:33,gate:5}};
  p.chords={10:[{pitch:66,velocity:88,gate:15}],26:[{pitch:66,velocity:44,gate:4}]};
  e.restore([null,null,{type:4,phrase:p}]);
  e.receiveCR([175,119,10]);e.receiveCR([173,104,60]);
  const sx=(op,...args)=>e.receiveFM([240,125,67,66,op,2,...args,247]);
  const roll=()=>messages.filter(m=>m[0]===240 && m[4]===57).at(-1);
  const detail=()=>messages.filter(m=>m[0]===240 && m[4]===86).at(-1);
  e.receiveCR([250]);e.receiveCR([248]);sx(90,10,64);
  if(pin)e.receiveCR([173,107,1]);
  for(let i=0;i<96;i++)e.receiveCR([248]);
  assert.equal(roll()[7],0,"visible bar one");assert.equal(roll()[10],127,"transport on another bar");
  sx(90,10,66);
  assert.equal(roll()[7],0,"K2 must not change the displayed bar");
  assert.deepEqual(detail().slice(5,12),[2,10,66,0,0,88,0]);
  sx(91,10,66);
  assert.deepEqual(jumps.at(-1).notes[10],{pitch:66,velocity:88,gate:15});
  const before=e.snapshot(),count=jumps.length;
  sx(90,10,67); // absent pitch: not a fallback to the first voice
  assert.equal(detail()[7],66);
  sx(91,10,67);
  assert.equal(jumps.length,count,"no Go CR for an absent pitch");
  assert.deepEqual(e.snapshot(),before,"browse/Go CR never edit phrase");
  sx(90,10); // legacy step-only SELECT means the first pitch on this displayed bar
  assert.equal(detail()[7],64);assert.equal(detail()[10],91);
  e.receiveCR([252]);e.stop();
}

// A Go CR request does not pin the Rhythm until the exact restart is acknowledged.
// A late completion cannot pin the same slot after a leave-and-return or a project reload.
for(const outcome of ["pending","confirmed","stale","restored"]){
  const messages=[],acks=[],reports=[],draft=new Map();
  const e=engineSlots({kit,storage:{getItem:k=>draft.get(k)??null,setItem:(k,v)=>draft.set(k,v)},
    fm:{send:m=>messages.push(m)},report:m=>reports.push(m),onJumpCR:(_,confirm)=>acks.push(confirm)});
  const p=blankPhrase();p.bars=2;
  p.notes={10:{pitch:66,velocity:88,gate:15},26:{pitch:66,velocity:44,gate:4}};
  const slots=[null,null,{type:4,phrase:p}];
  e.restore(slots);e.receiveCR([175,119,10]);e.receiveCR([173,104,60]);
  e.receiveCR([250]);e.receiveCR([248]);
  const sx=(op,...args)=>e.receiveFM([240,125,67,66,op,2,...args,247]);
  sx(90,10,66);for(let i=0;i<96;i++)e.receiveCR([248]);sx(91,10,66);
  assert.equal(acks.length,1);
  assert(!reports.some(m=>m.startsWith("CR grid -> Step")),"no success before the module ACK");
  if(outcome==="stale"){
    e.receiveCR([175,119,11]);e.receiveCR([175,119,10]);e.receiveCR([173,104,60]);
  }else if(outcome==="restored"){
    e.receiveCR([252]);e.restore(slots);e.receiveCR([175,119,10]);e.receiveCR([173,104,60]);
    e.receiveCR([250]);for(let i=0;i<97;i++)e.receiveCR([248]);
  }
  if(outcome!=="pending")acks[0]();
  assert.equal(reports.some(m=>m.startsWith("CR grid -> Step")),outcome==="confirmed");
  e.receiveCR([170,66,11]);
  const detail=messages.filter(m=>m[0]===240 && m[4]===86).at(-1);
  assert.equal(detail[10],outcome==="confirmed"?88:44,outcome);
  e.receiveCR([172,66,11]);e.receiveCR([252]);e.stop();
}

// A published module owns physical Track 8; other FM-1 lanes are still editable.
for(const name of ["Rings","303","FM","Formant"]){
  const packets=[],reports=[],drafts=new Map();
  let owner=name;
  const bridge=engineSlots({kit,storage:{getItem:k=>drafts.get(k),setItem:(k,v)=>drafts.set(k,v)},
    fm:{send:m=>packets.push(m)},report:m=>reports.push(m),
    hosted:{track8Module:()=>owner,available:()=>owner==="Formant",focus:()=>true,leave(){}}});
  bridge.project();
  bridge.receiveCR([175,119,15]);
  bridge.receiveFM([240,125,67,66,66,7,4,247]);
  assert.equal(bridge.snapshot()[7],null,"FM-1 cannot overwrite "+name);
  assert.match(reports.at(-1),new RegExp("Track 8.*"+name));
  const before=packets.length;
  bridge.receiveCR([175,108,31]); // slot 8 hold
  bridge.receiveCR([175,108,29]); // next engine
  const offers=packets.slice(before).filter(m=>m[4]===67);
  if(name==="Formant"){
    assert.ok(offers.length>0);
    assert.ok(offers.every(m=>m[6]===8));
    bridge.receiveCR([175,108,30]);
    assert.equal(bridge.snapshot()[7].type,8);
  }else{
    assert.deepEqual(offers,[],"never offer a fallback on "+name);
    bridge.receiveCR([175,108,30]);
    assert.equal(bridge.snapshot()[7],null);
  }
  bridge.receiveCR([175,119,10]);
  bridge.receiveFM([240,125,67,66,66,2,4,247]);
  assert.equal(bridge.snapshot()[2].type,4,"Track 3 stays editable");
  if(name!=="Formant"){
    owner=null; // no published engine on the new binding
    bridge.receiveCR([175,119,15]);
    bridge.receiveFM([240,125,67,66,66,7,4,247]);
    assert.equal(bridge.snapshot()[7].type,4,"unreserved Track 8 remains editable");
  }
  bridge.stop();
}

// A slow or absent reply must not create a Track 8 draft from either face.
{
  let status="checking",owner=null,retries=0;
  const drafts=new Map(),sent=[],reports=[];
  const bridge=engineSlots({kit,storage:{getItem:k=>drafts.get(k),setItem:(k,v)=>drafts.set(k,v)},
    fm:{send:m=>sent.push(m)},report:m=>reports.push(m),
    hosted:{track8State:()=>status,track8Module:()=>owner,available:()=>false,leave(){},
      retryTrack8Status(){retries++;}}});
  bridge.project();
  bridge.receiveCR([175,119,15]);
  const before=sent.length;
  bridge.receiveFM([240,125,67,66,66,7,4,247]);
  assert.equal(bridge.snapshot()[7],null,"FM-1 must not assign before status");
  assert.match(reports.at(-1),/Checking Track 8/);
  bridge.receiveCR([175,108,31]);bridge.receiveCR([175,108,29]);bridge.receiveCR([175,108,30]);
  assert.equal(bridge.snapshot()[7],null,"Rhythm must not assign before status");
  assert.equal(drafts.size,0,"no draft writes during the checking window");
  assert.ok(!sent.slice(before).some(m=>m[4]===67),"no candidate is offered while checking");
  bridge.receiveCR([175,119,10]);bridge.receiveFM([240,125,67,66,66,2,4,247]);
  assert.equal(bridge.snapshot()[2].type,4,"other tracks remain editable");
  bridge.receiveCR([175,119,15]);
  status="unverified";
  bridge.receiveFM([240,125,67,66,66,7,4,247]);
  assert.equal(bridge.snapshot()[7],null,"timeout is not sample-only evidence");
  assert.equal(retries,1,"a new assignment gesture can retry the read");
  status="owned";owner="Rings";
  bridge.receiveFM([240,125,67,66,66,7,4,247]);
  assert.equal(bridge.snapshot()[7],null);
  assert.match(reports.at(-1),/Rings/);
  owner=null;status="samples";
  bridge.receiveCR([175,108,30]);
  assert.equal(bridge.snapshot()[7],null,"late proof never applies the old choice");
  bridge.receiveFM([240,125,67,66,66,7,4,247]);
  assert.equal(bridge.snapshot()[7].type,4,"a new choice works after samples-only proof");
  bridge.stop();
}

// The bridge can see a new binding before the rack has attached to it.
// A clear mounted against A must not implicitly bind and clear B.
{
  let scope={pack:0,project:1};
  const sent=[],draft=new Map(),reports=[];
  const storage={getItem:k=>draft.get(k)??null,setItem:(k,v)=>draft.set(k,v)};
  const e=engineSlots({kit:{...kit,binding:()=>scope},storage,fm:{send:m=>sent.push(m)},report:s=>reports.push(s)});
  const p=blankPhrase();p.notes[0]={pitch:60,velocity:100,gate:12};
  e.restore([null,{type:2,patch:[64,0,64]},{type:4,patch:[50,20,0,0,80,52,96,24,0,64],phrase:p}]);
  assert.equal(e.clearProject(),true);
  const a=draft.get("CircuitBuddy.Slots.0.1");
  scope={pack:0,project:4};
  const n=sent.length;
  assert.equal(e.clearProject({keepEngines:false}),false,"stale action cannot attach to and edit B");
  assert.equal(e.undoClearProject(),false,"Undo is not offered across bindings");
  assert.equal(sent.length,n,"refusal sends no MIDI");
  assert.equal(draft.get("CircuitBuddy.Slots.0.1"),a);
  assert.equal(draft.has("CircuitBuddy.Slots.0.4"),false);
  assert.equal(e.statusSummary().canClear,false);
  scope=null;
  assert.equal(e.clearProject(),false,"unbound rack is not cleared");
  assert.equal(sent.length,n);
  scope={pack:0,project:4};e.project();
  assert.equal(e.statusSummary().canClear,true);
  assert.equal(e.clearProject(),true,"a freshly bound rack can be cleared");
}

// Reusing a pack and slot must not revive Undo from an earlier arrangement.
for(const transition of ["reconnect","restore"]){
  let scope={pack:0,project:1};
  const sent=[],draft=new Map();
  const storage={getItem:k=>draft.get(k)??null,setItem:(k,v)=>draft.set(k,v)};
  const e=engineSlots({kit:{...kit,binding:()=>scope},storage,fm:{send:m=>sent.push(m)},report:()=>{}});
  e.restore([null,{type:2,patch:[64,0,64]}]);
  assert.equal(e.clearProject({keepEngines:false}),true);
  assert.equal(e.statusSummary().canUndoClear,true);
  if(transition==="reconnect"){
    scope=null;e.project();
    scope={pack:0,project:1};e.project();
  }else{
    e.restore([null,{type:2,patch:[32,0,32]}]);
  }
  const before=new Map(draft),count=sent.length;
  assert.equal(e.statusSummary().canClear,true);
  assert.equal(e.statusSummary().canUndoClear,false,transition);
  assert.equal(e.undoClearProject(),false,transition);
  assert.deepEqual(draft,before);
  assert.equal(sent.length,count);
}

// Clear, Undo clear, and archive restore must reset the active SectionLauncher
// (cancelling any pending cue and clearing its FM-1 band), detach primary kit pads,
// and preserve saved Fill sections across Undo clear and archive restore.
{
  const scope={pack:0,project:2};
  const sent=[],draft=new Map();
  let primaryCleared=0;
  const storage={getItem:k=>draft.get(k)??null,setItem:(k,v)=>draft.set(k,v)};
  const e=engineSlots({
    kit:{...kit,binding:()=>scope,clearPrimaryPads(){primaryCleared++;}},
    storage,fm:{send:m=>sent.push(m)},report:()=>{},
  });
  const verse=blankPhrase();verse.notes[0]={pitch:60,velocity:100,gate:12};
  const fill=blankPhrase();fill.notes[0]={pitch:67,velocity:110,gate:12};
  const patch=[50,20,0,0,80,52,96,24,0,64];
  const bands=since=>sent.slice(since)
    .filter(m=>m[0]===240 && m[4]===108)
    .map(m=>({kind:m[5],text:String.fromCharCode(...m.slice(6,-1))}));
  const noteOns=since=>sent.slice(since).filter(m=>(m[0]&0xf0)===0x90 && m[2]>0).map(m=>m[1]);
  const clocks=n=>{for(let i=0;i<n;i++)e.receiveCR([248]);};

  // 1. Direct restore() preserves Fill (isolated from later mutation of the input)
  //    and detaches primary pads.
  const archive=[null,{type:2,patch:[64,0,64]},{type:4,patch,phrase:structuredClone(verse),fill:structuredClone(fill)}];
  e.restore(archive);
  assert.equal(primaryCleared,1);
  archive[2].fill.notes[0].pitch=99;
  assert.equal(e.snapshot()[2].fill.notes[0].pitch,67,"restore clones and preserves Fill");

  // 2. Pending Fill cue during playback is cancelled by Clear patterns; bar boundary
  //    must not launch stale Fill or play cleared notes.
  e.receiveCR([250]);clocks(24);
  e.receiveCR([175,120,2]); // cue Fill
  const afterCue=sent.length;
  assert.equal(e.clearProject({keepEngines:true}),true);
  assert.equal(primaryCleared,2);
  assert(bands(afterCue).some(b=>b.kind===0 && b.text===""),"Clear clears the FM-1 cue band");
  const clearedSnap=JSON.parse(draft.get("CircuitBuddy.Slots.0.2"));
  assert.deepEqual(clearedSnap[2].phrase.notes,{});
  assert.equal(clearedSnap[2].fill,undefined,"Clear drops Fill instead of reading stale launcher state");
  const afterClear=sent.length;
  clocks(96);
  assert.deepEqual(bands(afterClear),[],"no stale Fill launch banner after Clear");
  assert.deepEqual(noteOns(afterClear),[],"no cleared notes sound after Clear");

  // 3. Undo clear restores both Verse and Fill, and both play when transport restarts.
  assert.equal(e.undoClearProject(),true);
  assert.equal(primaryCleared,3);
  const restoredSnap=JSON.parse(draft.get("CircuitBuddy.Slots.0.2"));
  assert.equal(restoredSnap[2].phrase.notes[0].pitch,60);
  assert.equal(restoredSnap[2].fill.notes[0].pitch,67);

  // Launch Fill live, then Clear and Undo clear while Fill is live: both sections survive.
  e.receiveCR([252]);
  const beforeVerse=sent.length;
  e.receiveCR([250]);clocks(6);
  assert.deepEqual(noteOns(beforeVerse),[60],"restored Verse plays after Start");
  e.receiveCR([175,120,2]); // cue Fill
  clocks(90); // reach bar line (96 clocks total) -> Fill launches
  const beforeFill=sent.length;
  clocks(6);
  assert.deepEqual(noteOns(beforeFill),[67],"restored Fill plays after bar line");
  assert.equal(e.clearProject({keepEngines:false}),true);
  assert.equal(primaryCleared,4);
  assert.equal(e.undoClearProject(),true);
  const afterLiveUndo=JSON.parse(draft.get("CircuitBuddy.Slots.0.2"));
  assert.equal(afterLiveUndo[2].phrase.notes[0].pitch,60,"Verse survives Clear+Undo while Fill was live");
  assert.equal(afterLiveUndo[2].fill.notes[0].pitch,67,"Fill survives Clear+Undo while Fill was live");
}

